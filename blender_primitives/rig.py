"""Armatures, local joint limits, IK and swing/twist deformation helpers.

New armatures have identity transforms. Bone coordinates are in scene units
and angles in radians. Edit-mode transitions are isolated to the target rig.
"""

from contextlib import contextmanager
from dataclasses import dataclass, KW_ONLY
from graphlib import TopologicalSorter, CycleError
from math import isfinite, pi

import bpy
from bpy_extras import anim_utils
from mathutils import Quaternion, Vector


@dataclass(frozen=True)
class Bone:
    name: str
    head: tuple[float, float, float]
    tail: tuple[float, float, float]
    parent: str | None = None
    _: KW_ONLY
    deform: bool = True
    connected: bool = False
    roll: float = 0.0


def _name(name):
    if not isinstance(name, str) or not name.strip() or "\0" in name or len(name.encode()) > 63:
        raise ValueError("use a nonempty name of at most 63 UTF-8 bytes")
    return name


def _point(v):
    p = Vector(v)
    if len(p) != 3 or not all(map(isfinite, p)):
        raise ValueError("expected a finite 3D coordinate")
    return p


def _specs(bones):
    specs = {}
    graph = TopologicalSorter()
    for b in bones:
        if not isinstance(b, Bone):
            raise TypeError("expected rig.Bone instances")
        if _name(b.name) in specs:
            raise ValueError(f"duplicate bone {b.name!r}")
        a, z = _point(b.head), _point(b.tail)
        if (z - a).length < 1e-5 or not isfinite(b.roll):
            raise ValueError(f"invalid length or roll on {b.name!r}")
        if b.parent is not None:
            graph.add(b.name, _name(b.parent))
        elif b.connected:
            raise ValueError(f"connected bone {b.name!r} needs a parent")
        else:
            graph.add(b.name)
        specs[b.name] = b
    if not specs:
        raise ValueError("an armature needs at least one bone")
    try:
        order = tuple(graph.static_order())
    except CycleError as e:
        raise ValueError(f"cyclic skeleton {e.args[1]}") from e
    for name in order:
        if name not in specs:
            raise ValueError(f"unknown parent {name!r}")
        b = specs[name]
        if b.connected and (Vector(b.head) - Vector(specs[b.parent].tail)).length > 1e-6:
            raise ValueError(f"connected bone {name!r} must start at its parent's tail")
    return [specs[n] for n in order]


def _pose(r, name):
    if r.type != "ARMATURE" or r.mode == "EDIT":
        raise ValueError("expected an armature outside Edit mode")
    p = r.pose.bones.get(name)
    if p is None:
        raise ValueError(f"{r.name!r} has no bone {name!r}")
    return p


def _axis(axis):
    if axis not in ("X", "Y", "Z"):
        raise ValueError("expected local 'X', 'Y' or 'Z'")
    return "XYZ".index(axis)


@contextmanager
def _edit(r):
    ctx = bpy.context
    if ctx.mode != "OBJECT":
        raise RuntimeError("construct rigs in Object mode")
    layer = ctx.view_layer
    if layer.objects.get(r.name) != r or not r.visible_get() or r.hide_select:
        raise ValueError("armature must be visible and selectable in the active view layer")
    before, selected = layer.objects.active, tuple(ctx.selected_objects)
    try:
        for obj in selected:
            obj.select_set(False)
        r.select_set(True)
        layer.objects.active = r
        if "FINISHED" not in bpy.ops.object.mode_set(mode="EDIT"):
            raise RuntimeError("could not enter armature Edit mode")
        yield r.data.edit_bones
    finally:
        if r.mode == "EDIT":
            bpy.ops.object.mode_set(mode="OBJECT")
        r.select_set(False)
        for obj in selected:
            obj.select_set(True)
        layer.objects.active = before


def armature(name, bones, *, collection=None):
    """Make a skeleton from an unordered iterable. Control bones use deform=False."""
    specs = _specs(bones)
    data = bpy.data.armatures.new(_name(name))
    r = bpy.data.objects.new(name, data)
    try:
        (collection if collection is not None else bpy.context.collection).objects.link(r)
        r.show_in_front = True
        with _edit(r) as edit:
            for b in specs:
                e = edit.new(b.name)
                if e.name != b.name:
                    raise ValueError(f"Blender changed bone name {b.name!r}")
                e.head, e.tail, e.roll = b.head, b.tail, b.roll
                e.use_deform = b.deform
                if b.parent is not None:
                    e.parent = edit[b.parent]
                    e.use_connect = b.connected
        for b in specs:
            p = _pose(r, b.name)
            p.rotation_mode = "XYZ"
            if not b.deform:
                p.color.palette = "THEME04"
        return r
    except Exception:
        bpy.data.objects.remove(r, do_unlink=True)
        if data.users == 0:
            bpy.data.armatures.remove(data)
        raise


def hinge(r, bone, axis="X", limits=(-pi, pi)):
    """Constrain a local, single-axis joint without changing its animation channels."""
    p = _pose(r, bone)
    i = _axis(axis)
    lo, hi = map(float, limits)
    if not -pi <= lo <= hi <= pi:
        raise ValueError("hinge range must be ordered and within [-pi, pi]")
    if p.constraints.get("BP.Hinge"):
        raise ValueError(f"{bone!r} already has a BP hinge")
    c = p.constraints.new("LIMIT_ROTATION")
    c.name = "BP.Hinge"
    c.owner_space = "LOCAL"
    c.euler_order = "XYZ"
    c.use_transform_limit = True
    for j, a in enumerate("xyz"):
        setattr(c, "use_limit_" + a, True)
        setattr(c, "min_" + a, lo if i == j else 0.0)
        setattr(c, "max_" + a, hi if i == j else 0.0)
    p.lock_rotation = tuple(j != i for j in range(3))
    p.lock_location = p.lock_scale = (True, True, True)
    return c


def ik(r, end, target, *, chain=2, pole=None, pole_angle=0.0, seed=True):
    """Solve the tail of end to the head of a separate control on the same rig.

    An exactly straight two-link chain is singular for Blender's solver. For an
    unposed XYZ joint seed a small bend toward the upper bone's X axis. Disable
    this with seed=False if supplying an explicit preferred bend yourself.
    """
    p = _pose(r, end)
    if type(chain) is not int or not 1 <= chain <= min(255, 1 + len(p.parent_recursive)):
        raise ValueError("chain must fit the available parent chain (1..255)")
    if not -pi <= pole_angle <= pi:
        raise ValueError("pole_angle must be within [-pi, pi]")
    if target == pole:
        raise ValueError("use different target and pole bones")
    solved = {b.name for b in [p, *p.parent_recursive][:chain]}
    for name in [target] if pole is None else [target, pole]:
        ctrl = _pose(r, name)
        if not solved.isdisjoint([name, *(b.name for b in ctrl.parent_recursive)]):
            raise ValueError(f"IK control {name!r} depends on the chain it would drive")
    if p.constraints.get("BP.IK"):
        raise ValueError(f"{end!r} already has a BP IK solver")
    if (
        seed
        and chain == 2
        and p.rotation_mode == "XYZ"
        and not any(p.rotation_euler)
        and (p.bone.head_local - p.parent.bone.tail_local).length < 1e-6
        and p.bone.y_axis.y > 0.999999
    ):
        # Bone.matrix, unlike matrix_local, is relative to its parent.
        axis = p.bone.matrix.transposed() @ Vector((0.0, 0.0, 1.0))
        p.rotation_euler = Quaternion(axis, 0.01).to_euler("XYZ")
    c = p.constraints.new("IK")
    c.name = "BP.IK"
    c.target = r
    c.subtarget = target
    c.chain_count = chain
    c.use_stretch = False
    c.use_tail = True
    if pole is not None:
        c.pole_target, c.pole_subtarget, c.pole_angle = r, pole, pole_angle
    return c


def _twist_driver(fc, r, bone, axis, expression):
    """Read signed twist from evaluated local transforms, including constraints."""
    drv = fc.driver
    drv.type = "SCRIPTED"
    var = drv.variables.new()
    var.name = "angle"
    var.type = "TRANSFORMS"
    t = var.targets[0]
    t.id = r
    t.bone_target = bone
    t.transform_type = "ROT_" + axis
    t.transform_space = "LOCAL_SPACE"
    t.rotation_mode = "SWING_TWIST_" + axis
    drv.expression = expression
    return fc


def twist(r, source, *, count=2, driver=None):
    """Split twist into helper bones. Call before binding and keep animating source.

    For the source's own twist, each parallel child already inherits the full
    twist. Counter-rotate it by (fraction - 1) * twist. With a separate wrist
    driver, add fraction * wrist twist to the source instead.
    """
    _pose(r, source)
    driver = source if driver is None else driver
    _pose(r, driver)
    if type(count) is not int or not 2 <= count <= 256:
        raise ValueError("twist count must be an integer in [2, 256]")
    side = source[-2:] if source[-2:].upper() in (".L", ".R", "_L", "_R") else ""
    stem = source[:-2] if side else source
    names = tuple(_name(f"{stem}.twist.{i + 1:03d}{side}") for i in range(count))
    if any(n in r.data.bones for n in names):
        raise ValueError(f"twist names already in use for {source!r}")
    if r.data.users != 1:
        raise ValueError("make the armature data single-user before editing")
    segment = r.data.bones[source]
    if segment.length / count < 1e-5:
        raise ValueError("twist segments too short")
    # At large armature-local coordinates the nominal length can pass even
    # though two distinct division points round onto the same float32 vector.
    points = [segment.head_local.lerp(segment.tail_local, i / count) for i in range(count + 1)]
    lengths = [(b - a).length for a, b in zip(points, points[1:])]
    if any(not isfinite(d) or d < 1e-5 for d in lengths):
        raise ValueError("twist segments too short at stored bone coordinates")
    with _edit(r) as edit:
        s = edit[source]
        for i, name in enumerate(names):
            b = edit.new(name)
            b.head, b.tail = points[i], points[i + 1]
            b.roll = s.roll
            b.parent = s
            b.use_deform = True
        s.use_deform = False
    for i, name in enumerate(names):
        p = _pose(r, name)
        p.rotation_mode = "XYZ"
        p.color.palette = "THEME03"
        fraction = i / (count - 1)
        p.bone["bp_twist_source"] = source
        p.bone["bp_twist_fraction"] = fraction
        factor = fraction - float(source == driver)
        if factor:
            _twist_driver(p.driver_add("rotation_euler", 1), r, driver, "Y", f"angle*{factor!r}")
    return names


def gear(r, driven, source, ratio, *, axis="Y", source_axis="Y", offset=0.0):
    """Couple local Euler channels, preserving multiple turns without angle wrapping.

    Uses the input channel before constraints. Place limits on the driven joint
    itself if it needs to stop at a mechanical end point.
    """
    p, s = _pose(r, driven), _pose(r, source)
    i, j = _axis(axis), _axis(source_axis)
    if not all(map(isfinite, (ratio, offset))) or p.rotation_mode != "XYZ" or s.rotation_mode != "XYZ":
        raise ValueError("gear requires finite ratio/offset and local XYZ Euler channels")
    visited = {driven}
    ancestor = source
    while ancestor:
        if ancestor in visited:
            raise ValueError("cyclic gear train")
        visited.add(ancestor)
        ancestor = _pose(r, ancestor).get("bp_gear_source")
    path = p.path_from_id("rotation_euler")
    ad = r.animation_data
    if p.get("bp_gear_source") or (ad and ad.drivers.find(path, index=i)):
        raise ValueError(f"{driven!r} already driven")
    if ad and ad.action and ad.action_slot:
        bag = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
        if bag:
            quaternions = {bone.path_from_id("rotation_quaternion") for bone in (s, p)}
            if any(fc.data_path in quaternions for fc in bag.fcurves):
                raise ValueError("gear conflicts with quaternion curves in the active action")
            if bag.fcurves.find(path, index=i):
                raise ValueError(f"{driven!r} already has keys on the driven axis")
    fc = p.driver_add("rotation_euler", i)
    var = fc.driver.variables.new()
    var.name, var.type = "angle", "SINGLE_PROP"
    t = var.targets[0]
    t.id = r
    t.data_path = f"{s.path_from_id('rotation_euler')}[{j}]"
    fc.driver.expression = f"angle*{float(ratio)!r}+({float(offset)!r})"
    p["bp_gear_source"] = source
    return fc


def audit(r, *, ik_tolerance=None):
    """Check the evaluated skeleton at the current frame and report BP.IK reach."""
    if r.type != "ARMATURE" or r.mode == "EDIT":
        raise ValueError("expected an armature outside Edit mode")
    if ik_tolerance is not None and (not isfinite(ik_tolerance) or ik_tolerance < 0.0):
        raise ValueError("IK tolerance must be finite and nonnegative")
    bpy.context.view_layer.update()
    ev = r.evaluated_get(bpy.context.evaluated_depsgraph_get())
    errors = []
    bones = ev.pose.bones
    if not bones:
        errors.append("empty armature")
    deform = constraints = 0
    maximum = 0.0
    for p in bones:
        b = p.bone
        deform += int(b.use_deform)
        world = ev.matrix_world @ p.matrix
        if (
            b.length < 1e-5
            or not all(isfinite(x) for row in world for x in row)
            or world.to_3x3().determinant() == 0.0
        ):
            errors.append(f"degenerate bone or pose: {p.name}")
        if b.use_connect and (not p.parent or (b.head_local - p.parent.bone.tail_local).length > 1e-5):
            errors.append(f"broken connection: {p.name}")
        source = b.get("bp_twist_source")
        if source and (not p.parent or p.parent.name != source or not b.use_deform):
            errors.append(f"invalid twist helper: {p.name}")
        motor = p.get("bp_gear_source")
        if motor and (
            motor not in bones or p.rotation_mode != "XYZ" or bones[motor].rotation_mode != "XYZ"
        ):
            errors.append(f"invalid gear source or rotation mode: {motor} -> {p.name}")
        for c in p.constraints:
            constraints += 1
            if c.mute:
                continue
            if not c.is_valid:
                errors.append(f"invalid constraint: {p.name}/{c.name}")
            if c.type != "IK" or c.name != "BP.IK":
                continue
            if (
                c.target != ev
                or c.subtarget not in bones
                or (c.pole_target and (c.pole_target != ev or c.pole_subtarget not in bones))
            ):
                errors.append(f"broken IK target: {p.name}")
                continue
            delta = p.tail - bones[c.subtarget].head
            error = (ev.matrix_world.to_3x3() @ delta).length
            maximum = max(maximum, error)
            if ik_tolerance is not None and error > ik_tolerance:
                errors.append(f"IK error on {p.name}: {error}")
    drivers = r.animation_data.drivers if r.animation_data else ()
    for fc in drivers:
        if not fc.driver.is_valid or not fc.is_valid:
            errors.append(f"invalid driver: {fc.data_path}")
    return dict(
        ok=not errors,
        errors=errors,
        bones=len(bones),
        deform=deform,
        controls=len(bones) - deform,
        constraints=constraints,
        drivers=len(drivers),
        max_ik_error=maximum,
    )
