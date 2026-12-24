"""Phase-based flat-ground locomotion. No contact constraints remain after authoring."""

from dataclasses import dataclass, KW_ONLY
from math import cos, floor, hypot, isfinite, pi, tau

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import animation, motion
from .rig import _name, _point, _pose


@dataclass(frozen=True)
class Cycle:
    """One complete stride, measured between two landings of the same foot."""

    period: float
    stride: float
    _: KW_ONLY
    duty: float = 0.55
    start: float = 1.0
    origin: tuple = (0.0, 0.0, 0.0)
    forward: tuple = (0.0, -1.0, 0.0)

    def __post_init__(self):
        if (
            not all(map(isfinite, (self.period, self.stride, self.start)))
            or self.period <= 0
            or self.stride < 0
        ):
            raise ValueError("expected a positive frame period, nonnegative stride and finite start")
        if not 0 < self.duty < 1:
            raise ValueError("duty must lie strictly between zero and one")
        direction = _point(self.forward)
        norm = hypot(*direction)
        if direction.z or not norm:
            raise ValueError("forward must be a nonzero horizontal vector")
        object.__setattr__(self, "forward", tuple(x / norm for x in direction))
        object.__setattr__(self, "origin", tuple(_point(self.origin)))

    def time(self, t):
        """Continuous cycle count, including before the first contact."""
        if not isfinite(t):
            raise ValueError("expected a finite frame")
        return (t - self.start) / self.period

    def root(self, t):
        """Nominal root translation, before adding lateral sway or vertical bounce."""
        return Vector(self.origin) + Vector(self.forward) * (self.stride * self.time(t))


@dataclass(frozen=True)
class Leg:
    """end is the second link. An optional pastern is a third, angle-driven link.

    Phase is the landing time in fractions of a cycle. Pole is an offset
    from the rest hip translated by Cycle.root. Pitch and rock are radians.
    """

    end: str
    foot: str
    phase: float
    pole: tuple
    _: KW_ONLY
    height: float = 0.05
    lateral: float = 0.0
    pitch: float = 0.0
    duty: float | None = None
    pastern: str | None = None
    rock: float = 0.0

    def __post_init__(self):
        _name(self.end)
        _name(self.foot)
        if self.pastern is not None:
            _name(self.pastern)
        if not 0 <= self.phase < 1 or (self.duty is not None and not 0 < self.duty < 1):
            raise ValueError("phase must be in [0,1) and duty in (0,1)")
        if not all(map(isfinite, (self.height, self.lateral, self.pitch, self.rock))) or self.height < 0:
            raise ValueError("expected nonnegative height and finite swing parameters")
        if self.rock and not self.pastern:
            raise ValueError("rock requires a pastern")
        pole = _point(self.pole)
        if not hypot(*pole):
            raise ValueError("expected a nonzero pole offset")
        object.__setattr__(self, "pole", tuple(pole))


@dataclass(frozen=True)
class Step:
    """A world-space displacement of the neutral ankle, with pitch in radians."""

    contact: bool
    index: int
    offset: tuple
    pitch: float
    rock: float


def sample(cycle, leg, t):
    """Sample a foot independently. A support interval uses one constant world anchor."""
    clock = cycle.time(t) - leg.phase
    index = floor(clock + 1e-10)
    phase = max(0.0, clock - index)
    duty = leg.duty if leg.duty is not None else cycle.duty
    contact = phase <= duty + 1e-10
    u = 0.0 if contact else (phase - duty) / (1.0 - duty)
    # The landing point lies beneath the moving body halfway through stance.
    station = index + leg.phase + 0.5 * duty + u * u * (3.0 - 2.0 * u)
    arch = 16.0 * u * u * (1.0 - u) * (1.0 - u)
    forward = Vector(cycle.forward)
    up = Vector((0.0, 0.0, 1.0))
    offset = Vector(cycle.origin) + forward * (cycle.stride * station)
    offset += arch * (leg.height * up + leg.lateral * up.cross(forward))
    return Step(contact, index, tuple(offset), leg.pitch * arch * cos(pi * u), -leg.rock * cos(tau * phase))


def _goals(r, cycle, leg, times):
    lower = _pose(r, leg.end)
    foot = _pose(r, leg.foot)
    distal = _pose(r, leg.pastern) if leg.pastern else foot
    if not lower.parent:
        raise ValueError(f"expected an upper bone above {leg.end!r}")
    axis = Vector((0.0, 0.0, 1.0)).cross(Vector(cycle.forward))
    pole = lower.parent.bone.head_local + Vector(leg.pole)
    foot_rest = foot.bone.matrix_local.to_quaternion()
    ankle = foot.bone.head_local
    rows, rotations = [], []
    for t in times:
        step = sample(cycle, leg, t)
        point = ankle + Vector(step.offset)
        rotation = Quaternion(axis, step.pitch) @ foot_rest
        if leg.pastern:
            # Orient the final link first. Its world vector determines the hock
            # goal, so the two-bone solve never stretches any of the three links.
            swing = Quaternion(axis, step.rock)
            point -= swing @ (ankle - distal.bone.head_local)
            rotations.append((t, (swing @ foot_rest).inverted() @ rotation))
            rotation = swing @ distal.bone.matrix_local.to_quaternion()
        rows.append((t, point, pole + cycle.root(t), rotation))
    return rows, rotations


def _preflight(r, plans, times, replace):
    """Catch bad branches and unreachable steps before touching the first track."""
    used, parents, branches = set(), set(), []
    for leg, rows, _ in plans:
        chain, _ = motion._ik_inputs(r, leg.end, rows, leg.pastern or leg.foot, "LINEAR", replace)
        if leg.pastern:
            # Also check the final joint and foot channels of a three-link leg.
            extra, _ = motion._ik_inputs(r, leg.pastern, rows, leg.foot, "LINEAR", replace)
            chain.append(extra[-1])
        parents.update(p.name for p in chain[0].parent_recursive)
        for joint in chain:
            if joint.name in used:
                raise ValueError("leg chains must not share solved bones")
            used.add(joint.name)
        branches.append((chain, rows))
    if used & parents:
        raise ValueError("a leg cannot be another leg's ancestor")
    poses, worlds = animation.sample(r, times, bones=used, include_object=True)
    if any(m != Matrix.Identity(4) for m in worlds.values()):
        raise ValueError("expected a stationary armature at the world origin")
    for chain, rows in branches:
        a, b = (joint.bone.length for joint in chain[:2])
        for t, goal, *_ in rows:
            pose = poses[t]
            for joint in chain:
                motion._rigid(pose[joint.name], 1.0)
            for parent, child in zip(chain, chain[1:]):
                tail = pose[parent.name] @ Vector((0, parent.bone.length, 0))
                if (tail - pose[child.name].translation).length > 1e-5 * (a + b):
                    raise ValueError(f"disconnected joint {child.name!r} at frame {t}")
            distance = (goal - pose[chain[0].name].translation).length
            if max(abs(a - b) - distance, distance - a - b) > 1e-6 * (a + b):
                raise ValueError(f"unreachable goal for {chain[-1].name!r} at frame {t}")


def solve(r, cycle, legs, frames, *, replace=False):
    """Write sampled quaternion FK for independent feet on a moving body.

    Key the root with cycle.root(t) and author ancestors before calling.
    Coordinates assume a fixed identity rig, +Z up and toe-forward neutral feet.
    Reach violations raise an error rather than shortening a planted stride.
    """
    times, legs = tuple(frames), tuple(legs)
    if not legs or not times:
        raise ValueError("expected at least one leg and frame")
    plans = [(leg, *_goals(r, cycle, leg, times)) for leg in legs]
    _preflight(r, plans, times, replace)
    reports = {}
    for leg, rows, rotations in plans:
        reports[leg.foot] = motion.two_bone_ik(
            r, leg.end, rows, effector=leg.pastern or leg.foot, reach="ERROR", replace=replace
        )
        if rotations:
            animation.track(r, leg.foot, "quaternion", rotations, replace=replace)
    scene = bpy.context.scene
    scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)
    return reports
