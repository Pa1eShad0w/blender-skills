"""Editable Blender 5 actions and scene-space motion checks. No GUI needed."""

from array import array
from bisect import bisect_left
from contextlib import contextmanager
from math import floor, hypot, isfinite

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Euler, Matrix, Quaternion, Vector

from .rig import Bone, _name, _point, _pose, armature

_CHANNELS = {
    "rotation": "rotation_euler",
    "quaternion": "rotation_quaternion",
    "location": "location",
    "scale": "scale",
}
_KEY_PROPERTIES = bpy.types.Keyframe.bl_rna.properties
_INTERPOLATION = {item.identifier: item.value for item in _KEY_PROPERTIES["interpolation"].enum_items}
_CLAMPED = _KEY_PROPERTIES["handle_left_type"].enum_items["AUTO_CLAMPED"].value
# Blender 5.3 merges nearby keys on both keyframe_points.insert() and FCurve.update().
_KEY_EPSILON = 0.01


def clip(r, name, *, keep=True):
    """Create and activate a fresh action and object slot, retaining previous clips."""
    if r.type != "ARMATURE" or r.mode == "EDIT":
        raise ValueError("expected an armature outside Edit mode")
    _name(name)
    ad = r.animation_data_create()
    if ad.use_tweak_mode:
        raise ValueError("exit NLA tweak mode first")
    a = bpy.data.actions.new(name)
    a.use_fake_user = bool(keep)
    slot = a.slots.new(id_type="OBJECT", name=r.name)
    anim_utils.action_ensure_channelbag_for_slot(a, slot)
    ad.action = a
    ad.action_slot = slot
    from .asset import _remember_action

    _remember_action(r, a)
    return a


def _bag(r):
    ad = r.animation_data
    if not ad or not ad.action or not ad.action_slot:
        raise ValueError("call animation.clip or activate an action and object slot first")
    bag = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
    if bag is None:
        raise ValueError("the active action slot has no keyframe channelbag")
    return bag


def curves(r):
    """The active slot's actual F-Curves, including their editable handles."""
    return tuple(_bag(r).fcurves)


def _frame(frame):
    t = float(frame)
    if not -1048574.0 <= t <= 1048574.0:
        raise ValueError("frame must be finite and within Blender's playback range")
    return t


def _float32(x):
    return array("f", [x])[0]


def _collides(delta):
    # A difference just above the cutoff in double can round back onto it.
    return delta < 2 * _KEY_EPSILON and _float32(delta) <= _KEY_EPSILON


def _colliding_keys(times):
    """Bulk equivalent of _collides for float32 time buffers."""
    return len(times) > 1 and (np.diff(times) <= _KEY_EPSILON).any()


def _key_time(frame, previous=None):
    """Compare stored times and gaps in the same precision used by Blender."""
    t = _frame(frame)
    if not t.is_integer():  # The entire playback range fits the float32 integer mantissa.
        t = _float32(t)
    if previous is not None and _collides(t - previous):
        raise ValueError("stored key times must increase by more than 0.01 frames")
    return t


def _check_insert(curve, t):
    """A matching stored frame is an edit. Nearby, distinct frames must survive."""
    if curve is None:
        return
    points = curve.keyframe_points
    i = bisect_left(points, t, key=lambda k: k.co.x)
    for j in (i - 1, i):
        if 0 <= j < len(points):
            other = points[j].co.x
            if other != t and _collides(abs(t - other)):
                raise ValueError(f"key at {t} would overwrite a neighboring key at {other}")


def _vector(channel, value):
    if channel == "quaternion":
        q = tuple(float(c) for c in value)
        if len(q) != 4 or not all(isfinite(c) for c in q) or max(map(abs, q)) == 0.0:
            raise ValueError("expected a nonzero finite quaternion in WXYZ order")
        length = hypot(*q)
        if not isfinite(length):
            raise ValueError("quaternion length overflow")
        return tuple(c / length for c in q)
    return tuple(_point(value))


def _validate_channel(p, bag, channel, interpolation):
    if channel not in _CHANNELS or interpolation not in _INTERPOLATION:
        raise ValueError("invalid animation channel or interpolation type")
    if channel in ("rotation", "quaternion"):
        if p.get("bp_gear_source"):
            raise ValueError(f"{p.name!r} is a driven gear, key its source instead")
        r = p.id_data
        if (
            channel == "quaternion"
            and r.animation_data.drivers
            and any(other.get("bp_gear_source") == p.name for other in r.pose.bones)
        ):
            raise ValueError(f"gear source {p.name!r} requires XYZ Euler rotation")
        if p.bone.get("bp_twist_source") and r.animation_data.drivers.find(
            p.path_from_id("rotation_euler"), index=1
        ):
            raise ValueError(f"{p.name!r} is a driven twist helper, key its control instead")
        other = "rotation_euler" if channel == "quaternion" else "rotation_quaternion"
        path = p.path_from_id(other)
        if any(bag.fcurves.find(path, index=i) for i in range(3 if channel == "quaternion" else 4)):
            raise ValueError("do not mix Euler and quaternion channels on one bone")
    return p.path_from_id(_CHANNELS[channel])


def _rotation_mode(p, channel):
    if channel == "rotation":
        p.rotation_mode = "XYZ"
    elif channel == "quaternion":
        p.rotation_mode = "QUATERNION"


def key(
    r, bone, frame, *, rotation=None, location=None, scale=None, quaternion=None, interpolation="BEZIER"
):
    """Insert or replace a local pose key. Call scene.frame_set to evaluate.

    Angles use XYZ radians. For quaternion input use WXYZ and provide consistent
    signs, or use track() to align an entire quaternion sequence automatically.
    """
    fields = {"rotation": rotation, "quaternion": quaternion, "location": location, "scale": scale}
    return pose(
        r, frame, {bone: {k: v for k, v in fields.items() if v is not None}}, interpolation=interpolation
    )


def _fields(fields):
    if (
        not fields
        or not hasattr(fields, "items")
        or not set(fields) <= _CHANNELS.keys()
        or ("rotation" in fields and "quaternion" in fields)
    ):
        raise ValueError("provide known pose channels and at most one rotation format")
    return {k: _vector(k, v) for k, v in fields.items()}


def pose(r, frame, values, *, interpolation="BEZIER"):
    """Insert a sparse pose mapping {bone: {channel: vector}} after preflight."""
    return _insert_poses(r, [(frame, values)], interpolation)


def _insert_poses(r, rows, interpolation):
    """Check every supplied pose and its existing neighbors before the first edit."""
    bag = _bag(r)
    plan = []
    t = None
    for frame, values in rows:
        t = _key_time(frame, t)
        if not values:
            raise ValueError("expected at least one bone")
        for bone, fields in values.items():
            p = _pose(r, bone)
            for channel, vec in _fields(fields).items():
                path = _validate_channel(p, bag, channel, interpolation)
                for i in range(len(vec)):
                    _check_insert(bag.fcurves.find(path, index=i), t)
                plan.append((t, p, channel, path, vec))
    written = []
    for t, p, channel, path, xyz in plan:
        _rotation_mode(p, channel)
        for i, x in enumerate(xyz):
            fc = bag.fcurves.ensure(path, index=i, group_name=p.name)
            point = fc.keyframe_points.insert(t, x)
            point.interpolation = interpolation
            fc.update()
            written.append(fc)
    return tuple(written)


def capture(r, bones=None, *, frame=None):
    """Read local channels before constraints. Skip generated twist/gear outputs by default."""
    if bones is None:
        bones = [
            p.name
            for p in r.pose.bones
            if not p.bone.get("bp_twist_source") and not p.get("bp_gear_source")
        ]
    names = (bones,) if isinstance(bones, str) else tuple(bones)

    def read(src):
        values = {}
        for n in names:
            p = _pose(src, n)
            if p.rotation_mode not in ("XYZ", "QUATERNION"):
                raise ValueError(f"use XYZ or quaternion controls: {n}")
            channel = "rotation" if p.rotation_mode == "XYZ" else "quaternion"
            values[n] = {
                "location": tuple(p.location),
                "scale": tuple(p.scale),
                channel: tuple(getattr(p, _CHANNELS[channel])),
            }
        return values

    if frame is None:
        return read(r)
    t = _frame(frame)
    with _sampling() as scene:
        scene.frame_set(floor(t), subframe=t - floor(t))
        return read(r.evaluated_get(bpy.context.evaluated_depsgraph_get()))


def mirror(r, values, *, pairs=None, tolerance=1e-5):
    """Mirror local pose channels across the armature X plane, respecting rest roll.

    Target names use Blender's flip_name, with an optional source->target map.
    Require symmetric rest landmarks. Shear cannot be represented by scale keys.
    """
    if not isfinite(tolerance) or tolerance < 0:
        raise ValueError("invalid mirror tolerance")
    reflection = Matrix.Diagonal(Vector((-1.0, 1.0, 1.0)))
    pairs = pairs or {}
    out = {}
    for n, values_for_bone in values.items():
        dest = pairs.get(n, bpy.utils.flip_name(n))
        src, dst = _pose(r, n).bone, _pose(r, dest).bone
        if dest in out:
            raise ValueError(f"multiple channels targeting {dest}")
        if (reflection @ src.head_local - dst.head_local).length > tolerance or (
            reflection @ src.tail_local - dst.tail_local
        ).length > tolerance:
            raise ValueError(f"asymmetric rest landmarks: {n!r}, {dest!r}")
        # C is an improper orthogonal basis change. Polar vectors use C and
        # axial vectors (the imaginary part of a quaternion) use -C.
        c = dst.matrix_local.to_3x3().transposed() @ reflection @ src.matrix_local.to_3x3()
        fields = _fields(values_for_bone)
        result = {}
        if "location" in fields:
            if not src.use_local_location or not dst.use_local_location:
                raise ValueError("mirroring translations requires local bone locations")
            result["location"] = tuple(c @ Vector(fields["location"]))
        if "quaternion" in fields:
            w, *xyz = fields["quaternion"]
            result["quaternion"] = (w, *(-1.0 * (c @ Vector(xyz))))
        if "rotation" in fields:
            if all(abs(c[i][j]) < 1e-6 for i in range(3) for j in range(3) if i != j):
                # A sign change in the same axes can retain full, unwrapped turns.
                result["rotation"] = tuple(
                    -x if c[i][i] > 0 else x for i, x in enumerate(fields["rotation"])
                )
            else:
                rot = Euler(fields["rotation"], "XYZ").to_matrix()
                result["rotation"] = tuple((c @ rot @ c.transposed()).to_euler("XYZ"))
        if "scale" in fields:
            scale = c @ Matrix.Diagonal(Vector(fields["scale"])) @ c.transposed()
            if any(abs(scale[i][j]) > 1e-5 for i in range(3) for j in range(i)):
                raise ValueError(f"mirrored scale introduces shear on {dest!r}")
            result["scale"] = tuple(scale[i][i] for i in range(3))
        out[dest] = result
    return out


def _track_target(r, bone, channel, interpolation, replace):
    """Validate one destination before a multi-bone solve commits any curves."""
    p, bag = _pose(r, bone), _bag(r)
    path = _validate_channel(p, bag, channel, interpolation)
    width = 4 if channel == "quaternion" else 3
    if not replace and any(bag.fcurves.find(path, index=i) for i in range(width)):
        raise ValueError("channel already exists, use replace=True to rewrite its keys")
    return p, bag, path


def track(r, bone, channel, samples, *, interpolation="LINEAR", replace=False):
    """Bulk-write a sorted [(frame, vector), ...] track via foreach_set."""
    p, bag, path = _track_target(r, bone, channel, interpolation, replace)
    ts, values = array("f"), []
    for t, v in samples:
        ts.append(_frame(t))
        v = _vector(channel, v)
        if channel == "quaternion" and values and Quaternion(values[-1]).dot(Quaternion(v)) < 0:
            v = tuple(-x for x in v)
        values.append(v)
    if not values:
        raise ValueError("expected at least one sample")
    if _colliding_keys(ts):
        raise ValueError("stored key times must increase by more than 0.01 frames")
    indices = range(len(values[0]))
    _rotation_mode(p, channel)
    co = array("f", [0.0]) * (2 * len(ts))
    co[::2] = ts
    modes = array("b", [_INTERPOLATION[interpolation]]) * len(ts)
    handles = array("b", [_CLAMPED]) * len(ts)
    written = []
    for i in indices:
        fc = bag.fcurves.ensure(path, index=i, group_name=bone)
        pts = fc.keyframe_points
        pts.clear()
        pts.add(len(ts))
        co[1::2] = array("f", (v[i] for v in values))
        pts.foreach_set("co", co)
        pts.foreach_set("interpolation", modes)
        pts.foreach_set("handle_left_type", handles)
        pts.foreach_set("handle_right_type", handles)
        fc.update()
        written.append(fc)
    return tuple(written)


def loop(r):
    """Make each keyed channel repeat over its own first-to-last key interval."""
    fs = [f for f in curves(r) if len(f.keyframe_points) > 1]
    if any(f.modifiers and f.modifiers[0].type != "CYCLES" for f in fs):
        raise ValueError("the Cycles modifier must come before any other curve modifier")
    for f in fs:
        if not f.modifiers:
            f.modifiers.new("CYCLES")
    return tuple(fs)


def retime(r, *, scale=1.0, offset=0.0, pivot=0.0, bones=None):
    """Retime keys and Bézier handles in place. pivot is the time scale origin."""
    if not all(map(isfinite, (scale, offset, pivot))) or scale <= 0:
        raise ValueError("use a positive time scale and finite parameters")
    fs = curves(r)
    if bones is not None:
        names = (bones,) if isinstance(bones, str) else bones
        prefix = tuple(_pose(r, name).path_from_id() for name in names)
        fs = tuple(f for f in fs if f.data_path.startswith(prefix))

    def move(x):
        return pivot + (x - pivot) * scale + offset

    for fc in fs:
        previous = None
        for k in fc.keyframe_points:
            previous = _key_time(move(k.co.x), previous)
            if not all(isfinite(_float32(move(h.x))) for h in (k.handle_left, k.handle_right)):
                raise ValueError("time scale would overflow a keyframe handle")
    for fc in fs:
        for k in fc.keyframe_points:
            left, right = move(k.handle_left.x), move(k.handle_right.x)
            k.co.x = move(k.co.x)
            k.handle_left.x, k.handle_right.x = left, right
        fc.update()
    r.animation_data.action.update_tag()
    return fs


def audit(r):
    """Find missing targets, invalid keys, duplicate times and broken drivers."""
    errors, count = [], 0
    checked_modes = set()
    fs = curves(r)
    for fc in fs:
        path = fc.data_path
        try:
            value = r.path_resolve(path)
            size = len(value) if hasattr(value, "__len__") else 1
            if not 0 <= fc.array_index < size:
                errors.append(f"bad channel index: {path}[{fc.array_index}]")
            if path not in checked_modes and path.endswith(
                (".rotation_quaternion", ".rotation_euler", ".rotation_axis_angle")
            ):
                checked_modes.add(path)
                owner, _, field = path.rpartition(".")
                target = r.path_resolve(owner)
                if isinstance(target, bpy.types.PoseBone):
                    mode = target.rotation_mode
                    active = {
                        "QUATERNION": "rotation_quaternion",
                        "AXIS_ANGLE": "rotation_axis_angle",
                    }.get(mode, "rotation_euler")
                    if field != active:
                        errors.append(f"inactive rotation channel: {path} in {mode} mode")
        except ValueError:
            errors.append(f"unresolved: {path}")
        points = fc.keyframe_points
        if not points:
            continue
        count += len(points)
        data = np.empty(2 * len(points), dtype=np.float32)
        for prop in ("co", "handle_left", "handle_right"):
            points.foreach_get(prop, data)
            if not np.isfinite(data).all():
                errors.append(f"nonfinite key on {path}")
                break
            if prop == "co" and _colliding_keys(data[::2]):
                errors.append(f"unordered or colliding keys on {path}")
    for fc in r.animation_data.drivers:
        if not fc.driver.is_valid:
            errors.append(f"invalid driver on {fc.data_path}")
    return dict(ok=bool(count) and not errors, curves=len(fs), keys=count, errors=errors)


@contextmanager
def _sampling():
    scene = bpy.context.scene
    old, sub = scene.frame_current, scene.frame_subframe
    try:
        yield scene
    finally:
        scene.frame_set(old, subframe=sub)


def sample(r, frames, *, bones=None, include_object=False):
    """Sample constrained bone world matrices and restore scene time.

    Returns {frame: {name: world_matrix}}. With include_object=True return a
    pair (poses, {frame: rig_world_matrix}) from the same evaluations.
    """
    if bones is None:
        bones = r.pose.bones.keys()
    names = (bones,) if isinstance(bones, str) else tuple(bones)
    for n in names:
        _pose(r, n)
    out, worlds = {}, {}
    with _sampling() as scene:
        for t in map(_frame, frames):
            scene.frame_set(floor(t), subframe=t - floor(t))
            rig = r.evaluated_get(bpy.context.evaluated_depsgraph_get())
            out[t] = {n: rig.matrix_world @ rig.pose.bones[n].matrix for n in names}
            if include_object:
                worlds[t] = rig.matrix_world.copy()
    return (out, worlds) if include_object else out


def trajectory(r, bone, frames, *, point="TAIL"):
    """Sample head, tail or a local offset, returning a list of world positions."""
    p = _pose(r, bone)
    if isinstance(point, str):
        if point not in ("HEAD", "TAIL"):
            raise ValueError("point should be HEAD, TAIL or a local offset")
        q = Vector((0.0, p.bone.length if point == "TAIL" else 0.0, 0.0))
    else:
        q = _point(point)
    ts = tuple(map(_frame, frames))
    poses = sample(r, ts, bones=[bone])
    return [poses[t][bone] @ q for t in ts]


def contact(r, bone, frames, *, point="TAIL", floor_z=0.0, tolerance=0.001):
    """Measure horizontal slip and height error in a known planted interval."""
    if tolerance < 0 or not isfinite(tolerance) or not isfinite(floor_z):
        raise ValueError("invalid ground plane or tolerance")
    positions = trajectory(r, bone, frames, point=point)
    if not positions:
        raise ValueError("a contact interval requires samples")
    a = positions[0]
    slip = max(hypot(p.x - a.x, p.y - a.y) for p in positions)
    heights = [p.z - floor_z for p in positions]
    error = max(abs(z) for z in heights)
    return dict(
        ok=max(slip, error) <= tolerance,
        max_slip=slip,
        max_height_error=error,
        penetration=max(0.0, -min(heights)),
        samples=len(positions),
    )


def bake(r, frames, *, name=None, collection=None, deform_only=False, tolerance=0.0002):
    """Bake evaluated transforms onto a new constraint-free rig and verify every sample.

    Retains rest axes. Removed controls are bypassed in the parent hierarchy.
    Does not copy meshes, shape keys, custom properties, controls or B-Bone curves.
    Unrepresentable transforms such as local shear raise instead of silently drifting.
    """
    times = []
    for t in frames:
        times.append(_key_time(t, times[-1] if times else None))
    if not times:
        raise ValueError("provide at least one bake time")
    if not isfinite(tolerance) or tolerance <= 0:
        raise ValueError("expected a finite positive matrix tolerance")
    keep = {b.name: b for b in r.data.bones if b.use_deform or not deform_only}
    if not keep:
        raise ValueError("no bones to bake")
    specs = []
    for n, b in keep.items():
        parent = next((p.name for p in b.parent_recursive if p.name in keep), None)
        roll = b.AxisRollFromMatrix(b.matrix_local.to_3x3())[1]
        specs.append(
            Bone(n, tuple(b.head_local), tuple(b.tail_local), parent, deform=b.use_deform, roll=roll)
        )
    source = sample(r, times, bones=keep)
    bpy.context.view_layer.update()
    anchor = r.matrix_world.copy()
    inv = anchor.inverted()
    out = armature(name or r.name + ".Baked", specs, collection=collection)
    action = None
    try:
        out.matrix_world = anchor
        action = clip(out, name or "Bake")
        for b in out.data.bones:
            rows = []
            for t, world in source.items():
                args = {}
                if b.parent:
                    args = dict(
                        parent_matrix=inv @ world[b.parent.name], parent_matrix_local=b.parent.matrix_local
                    )
                local = b.convert_local_to_pose(inv @ world[b.name], b.matrix_local, invert=True, **args)
                rows.append((t, local.decompose()))
            for i, channel in enumerate(("location", "quaternion", "scale")):
                track(out, b.name, channel, ((t, parts[i]) for t, parts in rows))
        result = sample(out, times)
        maximum = 0.0
        for t, pose in source.items():
            for n, m in pose.items():
                delta = m - result[t][n]
                error = max(abs(x) for row in delta for x in row)
                if not isfinite(error) or error > tolerance:
                    raise ValueError(f"bake error on {n!r} at {t}: {error}, check shear/scale")
                maximum = max(maximum, error)
        out["bp_bake_error"] = maximum
        return out
    except Exception:
        data = out.data
        bpy.data.objects.remove(out, do_unlink=True)
        bpy.data.armatures.remove(data)
        if action is not None:
            bpy.data.actions.remove(action)
        raise
