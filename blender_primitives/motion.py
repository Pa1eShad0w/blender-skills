"""Rest-axis acting, sampled IK and mechanical motion checks."""

import bpy
from math import isfinite, sqrt
from mathutils import Euler, Matrix, Quaternion, Vector
from . import animation
from .rig import _point, _pose


def rest_delta(r, bone, angles, *, previous=None):
    """Conjugate an XYZ delta from rest armature space into a bone's local axes.

    A moving parent carries the delta. Use previous (XYZ radians) for Euler compatibility.
    """
    basis = r.data.bones[bone].matrix_local.to_3x3()
    delta = basis.transposed() @ Euler(angles, "XYZ").to_matrix() @ basis
    if previous is None:
        return tuple(delta.to_euler("XYZ"))
    return tuple(delta.to_euler("XYZ", Euler(previous, "XYZ")))


def beats(r, bone, keys, *, space="REST", interpolation="BEZIER"):
    """Ordered (frame, xyz radians) pairs. LOCAL for hinges, REST for FK acting."""
    if space not in {"REST", "LOCAL"}:
        raise ValueError("expected LOCAL or REST")

    def rows():
        previous = None
        for frame, angles in keys:
            value = angles if space == "LOCAL" else rest_delta(r, bone, angles, previous=previous)
            yield frame, {bone: {"rotation": value}}
            previous = value

    animation._insert_poses(r, rows(), interpolation)


def aim(r, bone, keys, *, interpolation="BEZIER"):
    """FK track of (frame, world direction, roll in radians). Key the parent first.

    Uses the shortest rotation from the inherited rest direction, then local Y roll.
    Intended for unconstrained bones with default inheritance, no parent shear.
    """
    p = r.pose.bones[bone]
    if p.constraints or not p.bone.use_inherit_rotation or p.bone.inherit_scale != "FULL":
        raise ValueError("aim expects default inherited transform and no local constraints")
    scene = bpy.context.scene
    initial = scene.frame_current, scene.frame_subframe
    local_rest = p.bone.matrix_local.copy()
    if p.parent:
        local_rest = p.parent.bone.matrix_local.inverted() @ local_rest
    values = []
    y = Vector((0.0, 1.0, 0.0))
    try:
        for f, direction, roll in keys:
            d = Vector(direction)
            if not isinstance(f, int) or len(d) != 3 or not d.length or not all(map(isfinite, (*d, roll))):
                raise ValueError("aim expects integer frames, nonzero direction and finite roll")
            scene.frame_set(f)
            inherited = r.matrix_world @ (p.parent.matrix if p.parent else Matrix.Identity(4)) @ local_rest
            target = (inherited.to_3x3().inverted() @ d).normalized()
            swing = y.rotation_difference(target)
            values.append((f, swing @ Quaternion(y, roll)))
        return animation.track(r, bone, "quaternion", values, interpolation=interpolation)
    finally:
        scene.frame_set(initial[0], subframe=initial[1])


def _carry(v, old, new):
    """Parallel transport a transverse axis, keeping it at exact reversal."""
    mid = old + new
    if mid.length_squared > 1e-8:
        v = v - mid * (2.0 * v.dot(mid) / mid.length_squared)
    return new.cross(v).cross(new).normalized()


def _bend_frame(y, normal):
    return Matrix((y.cross(normal), y, normal)).transposed().to_quaternion()


def _rigid(m, scale):
    if scale > 0.0 and isfinite(scale):
        rot = m.to_3x3() * (1.0 / scale)
        gram = rot.transposed() @ rot - Matrix.Identity(3)
        if rot.determinant() > 0.0 and all(abs(x) < 1e-4 for row in gram for x in row):
            return rot.to_quaternion()
    raise ValueError("two-bone IK requires rigid bones and positive uniform inherited scale")


def _triangle(a, b, distance):
    """Coordinates of the elbow along the goal ray and the projected pole."""
    if distance == 0.0:
        return 0.0, a
    along = 0.5 * (distance + (a - b) * (a + b) / distance)
    return along, sqrt(max(0.0, (a - along) * (a + along)))


def _ik_inputs(r, end, keys, effector, interpolation, replace):
    lower = _pose(r, end)
    if lower.parent is None:
        raise ValueError("expected an end bone with a parent")
    chain = [lower.parent, lower]
    if effector is not None:
        chain.append(_pose(r, effector))
    for parent, child in zip(chain, chain[1:]):
        if child.parent != parent or (parent.bone.tail_local - child.bone.head_local).length > 1e-6:
            raise ValueError("each joint must start at its parent's tail")
    for p in chain:
        animation._track_target(r, p.name, "quaternion", interpolation, replace)
        prefix = p.path_from_id() + ".rotation"
        if (
            p.constraints
            or p.is_in_ik_chain
            or not p.bone.use_inherit_rotation
            or p.bone.inherit_scale != "FULL"
            or any(d.data_path.startswith(prefix) for d in r.animation_data.drivers)
        ):
            raise ValueError(f"expected free FK rotations and default inheritance on {p.name!r}")
    rows = []
    previous = None
    for frame, position, pole, *rotation in keys:
        if len(rotation) > int(effector is not None):
            raise ValueError("only an effector can take one optional world rotation")
        q = Quaternion(animation._vector("quaternion", rotation[0])) if rotation else None
        previous = animation._key_time(frame, previous)
        rows.append((animation._frame(frame), _point(position), None if pole is None else _point(pole), q))
    if not rows:
        raise ValueError("provide at least one sample")
    return chain, rows


def two_bone_ik(r, end, keys, *, effector=None, reach="CLAMP", interpolation="LINEAR", replace=False):
    """Write local FK quaternion curves solving the tail of end and its parent.

    Keys are (frame, world_position, world_pole_or_None). An optional connected
    child effector holds its initial world rotation, or takes a fourth WXYZ
    field per key. Key the moving ancestors first. Only sampled frames are
    solved. CLAMP projects outside goals to the reach interval; ERROR rejects.
    """
    if reach not in {"CLAMP", "ERROR"}:
        raise ValueError("reach must be CLAMP or ERROR")
    chain, rows = _ik_inputs(r, end, keys, effector, interpolation, replace)
    upper, lower = chain[:2]
    tracks = {p.name: [] for p in chain}
    parent = upper.parent
    if parent:
        inv_parent = parent.bone.matrix_local.inverted()
    names = [*tracks, parent.name] if parent else tracks
    poses, worlds = animation.sample(r, (row[0] for row in rows), bones=names, include_object=True)
    rest = [p.bone.matrix_local.to_quaternion() for p in chain]
    local = [rest[0], *(u.inverted() @ v for u, v in zip(rest, rest[1:]))]
    if effector is not None:
        initial = poses[rows[0][0]][effector].to_quaternion()
    y = Vector((0.0, 1.0, 0.0))
    a, b = upper.bone.length, lower.bone.length
    near, far = abs(a - b), a + b
    eps = far * 1e-6
    first, second = rest[0] @ y, rest[1] @ y
    span = a * first + b * second
    axis = span.normalized() if span.length > eps else first
    normal = first.cross(second)
    if normal.length > 1e-5:
        normal.normalize()
        bend = axis.cross(normal).normalized()
    else:
        normal, bend = None, rest[0] @ Vector((1.0, 0.0, 0.0))
    offsets = None
    clamped, fallback, error = [], [], 0.0
    for t, target, pole, orientation in rows:
        pose = poses[t]
        base = pose[parent.name] @ inv_parent if parent else worlds[t]
        scale = base.col[0].to_3d().length
        inherited = _rigid(base, scale)
        for p in chain:
            _rigid(pose[p.name], scale)
        for prev, child in zip(chain, chain[1:]):
            tail = pose[prev.name] @ (y * prev.bone.length)
            if (tail - pose[child.name].translation).length > 1e-5 * scale * far:
                raise ValueError(f"disconnected pose joint {child.name!r} at frame {t}")

        # Remove the animated object's and parent's transform before solving.
        origin = pose[upper.name].translation
        delta = inherited.inverted() @ (target - origin) / scale
        d = delta.length
        miss = max(near - d, d - far, 0.0)
        if miss > eps:
            if reach == "ERROR":
                raise ValueError(f"unreachable goal at frame {t}, outside by {miss * scale:g}")
            clamped.append(t)
        # Snap the tangencies before the square root magnifies float noise.
        distance = far if d >= far - eps else near if d <= near + eps else d
        error = max(error, abs(distance - d) * scale)
        direction = delta.normalized() if d > eps else axis
        hint = inherited.inverted() @ (pole - origin) if pole is not None else Vector()
        # At an equal-length fold the elbow is free to follow the pole itself.
        folded = distance <= eps
        side = hint if folded else direction.cross(hint).cross(direction)
        if side.length <= 1e-6 * max(hint.length, far * scale):
            side = _carry(bend, axis, direction)
            fallback.append(t)
        else:
            side.normalize()
            if folded:
                direction = _carry(axis, bend, side)
        plane = side.cross(direction).normalized()
        if normal is None:
            normal = _carry(plane, direction, axis)
        if offsets is None:
            # Bind the bend plane once, retaining the artist's rest rolls.
            offsets = [_bend_frame(v, normal).inverted() @ q for v, q in zip((first, second), rest)]
        # A pole crossing can reverse the bend without flipping both bone rolls.
        if plane.dot(_carry(normal, axis, direction)) < 0.0:
            plane.negate()
        axis, bend, normal = direction, side, plane
        if folded:
            distance = 0.0
        along, height = _triangle(a, b, distance)
        upper_dir = (axis * along + bend * height).normalized()
        lower_dir = (axis * (distance - along) - bend * height).normalized()
        q1 = _bend_frame(upper_dir, plane) @ offsets[0]
        q2 = _bend_frame(lower_dir, plane) @ offsets[1]
        tracks[upper.name].append((t, local[0].inverted() @ q1))
        tracks[end].append((t, (q1 @ local[1]).inverted() @ q2))
        if effector is not None:
            basis = inherited @ q2 @ local[2]
            tracks[effector].append((t, basis.inverted() @ (orientation or initial)))
    for name, track in tracks.items():
        animation.track(r, name, "quaternion", track, interpolation=interpolation, replace=replace)
    scene = bpy.context.scene
    scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)
    return dict(
        samples=len(rows), clamped=tuple(clamped), pole_fallback=tuple(fallback), max_reach_error=error
    )


def inspect_mechanism(r, pivots, frames, *, tolerance=1e-5):
    """Check pivot origins, signed axis, orthonormality and link lengths on evaluated poses."""
    if not isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("mechanism tolerance must be finite and nonnegative")
    pivots = list(pivots)
    names = {p.name for p in pivots} | {p.parent for p in pivots if p.parent}
    samples, worlds = animation.sample(r, frames, bones=names, include_object=True)
    if not samples or not pivots:
        raise ValueError("need poses and pivots")
    errors = dict(origin=0.0, axis=0.0, link=0.0, rigidity=0.0, limits=0.0)

    def record(key, err):
        errors[key] = max(errors[key], abs(err))

    for t, pose in samples.items():
        for p in pivots:
            m = pose[p.name]
            if p.parent:
                parent = pose[p.parent]
                basis = parent @ r.data.bones[p.parent].matrix_local.inverted()
                a = r.data.bones[p.parent].head_local
                record("link", (m.translation - parent.translation).length - (a - Vector(p.center)).length)
            else:
                basis = worlds[t]
            record("origin", (m.translation - basis @ Vector(p.center)).length)
            record("axis", (m.col[1].to_3d() - basis.to_3x3() @ Vector(p.axis).normalized()).length)
            rot = m.to_3x3()
            error = rot.transposed() @ rot - Matrix.Identity(3)
            record("rigidity", max(abs(x) for row in error for x in row))
            record("rigidity", rot.determinant() - 1)
            delta = (basis @ r.data.bones[p.name].matrix_local).inverted() @ m
            angle = delta.to_quaternion().to_swing_twist("Y")[1]
            record("limits", max(0.0, p.limits[0] - angle, angle - p.limits[1]))
    return {"ok": max(errors.values()) <= tolerance, "max_error": errors, "samples": len(samples)}
