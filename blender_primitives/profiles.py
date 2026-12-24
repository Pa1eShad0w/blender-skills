"""Landmark-driven rest skeletons. Z up, front -Y; .L is the model's positive X."""

from dataclasses import dataclass
from math import pi
from mathutils import Vector
from .rig import Bone, hinge


def bilateral(landmarks, *, scale=1.0, overrides=None):
    """Mirror positive-X keys ending in .L. Explicit .R keys win. Scale about origin."""
    if not 0 < scale < float("inf"):
        raise ValueError("positive finite scale required")
    source = {**landmarks, **(overrides or {})}
    result = {}
    for key, (x, y, z) in source.items():
        result[key] = (scale * x, scale * y, scale * z)
        if key.endswith(".L"):
            result.setdefault(key[:-1] + "R", (-scale * x, scale * y, scale * z))
    return result


def chains(points, paths):
    """paths: iterable of (parent, start_landmark, [(bone, end_landmark), ...])."""
    result = []
    for parent, start, segments in paths:
        for i, (name, end) in enumerate(segments):
            result.append(Bone(name, points[start], points[end], parent, connected=i > 0))
            start, parent = end, name
    return result


def biped(points):
    """Build the base body, with independent clavicles, toes and nondeforming root."""
    paths = [
        (
            "root",
            "pelvis",
            [
                ("hips", "waist"),
                ("spine", "chest"),
                ("chest", "throat"),
                ("neck", "jaw"),
                ("head", "crown"),
            ],
        )
    ]
    for s in (".L", ".R"):
        paths.extend(
            [
                (
                    "chest",
                    "collar" + s,
                    [
                        ("clavicle" + s, "shoulder" + s),
                        ("upper_arm" + s, "elbow" + s),
                        ("forearm" + s, "wrist" + s),
                        ("hand" + s, "tip" + s),
                    ],
                ),
                (
                    "hips",
                    "hip" + s,
                    [
                        ("thigh" + s, "knee" + s),
                        ("shin" + s, "ankle" + s),
                        ("foot" + s, "ball" + s),
                        ("toe" + s, "toe" + s),
                    ],
                ),
            ]
        )
    return [Bone("root", (0, 0, 0), (0, 0, 0.12), deform=False), *chains(points, paths)]


def quadruped(points, tail):
    """Digitigrade base. Supply a list of tail landmarks from base to tip."""
    paths = [("root", "pelvis", [("back", "chest"), ("neck", "jaw"), ("head", "snout")])]
    for s in (".L", ".R"):
        paths.extend(
            [
                (
                    "back",
                    "shoulder" + s,
                    [
                        ("front_upper" + s, "elbow" + s),
                        ("front_lower" + s, "carpus" + s),
                        ("front_paw" + s, "foretip" + s),
                    ],
                ),
                (
                    "back",
                    "hip" + s,
                    [
                        ("thigh" + s, "knee" + s),
                        ("shin" + s, "hock" + s),
                        ("metatarsal" + s, "ankle" + s),
                        ("rear_paw" + s, "hindtip" + s),
                    ],
                ),
                ("head", "ear" + s, [("ear" + s, "ear_tip" + s)]),
            ]
        )
    bones = [Bone("root", (0, 0, 0), (0, 0, 0.10), deform=False), *chains(points, paths)]
    parent = "back"
    for i, (a, b) in enumerate(zip(tail, tail[1:])):
        name = f"tail.{i:02d}"
        bones.append(Bone(name, a, b, parent, connected=i > 0))
        parent = name
    return bones


@dataclass(frozen=True)
class Pivot:
    name: str
    center: tuple
    axis: tuple
    parent: str | None = None
    limits: tuple = (-pi, pi)
    length: float = 0.12

    def spec(self):
        direction = Vector(self.axis)
        if not direction.length or self.length <= 0:
            raise ValueError("expected a nonzero axis and positive handle length")
        return Bone(
            self.name,
            self.center,
            tuple(Vector(self.center) + direction.normalized() * self.length),
            self.parent,
        )


def mechanism(asset, pivots):
    """Set up a tree of distinct local-Y revolute joints. Zero angles are rest."""
    pivots = list(pivots)
    r = asset.skeleton([p.spec() for p in pivots])
    for p in pivots:
        hinge(r, p.name, axis="Y", limits=p.limits)
    return r
