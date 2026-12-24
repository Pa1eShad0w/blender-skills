"""Run with blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_rig.py."""

import sys
import tempfile
from math import cos, pi, sin
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import animation, rig, skin
from blender_primitives.rig import Bone


def close(a, b, tolerance=2e-5):
    if hasattr(a, "__len__"):
        assert len(a) == len(b)
        for x, y in zip(a, b):
            close(x, y, tolerance)
    else:
        assert abs(a - b) <= tolerance, (a, b)


def reject(f, *args, **kwargs):
    try:
        f(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError(f"{f.__name__} did not reject bad data")


def mesh(verts, edges=()):
    m = bpy.data.meshes.new("Points")
    m.from_pydata(verts, edges, [])
    obj = bpy.data.objects.new("Part", m)
    bpy.context.collection.objects.link(obj)
    return obj


def skeleton():
    before = bpy.context.active_object, tuple(bpy.context.selected_objects)
    count = len(bpy.data.armatures)
    root = Bone("base", (0, 0, 0), (0, 1, 0))
    for bad in (
        [],
        [root, root],
        [Bone("a", (0, 0, 0), (0, 0, 0))],
        [Bone("a", (0, 0, 0), (0, 1, 0), "unknown")],
        [Bone("a", (0, 0, 0), (0, 1, 0), "a")],
        [Bone("a", (0, 0, 0), (0, float("nan"), 0))],
        [root, Bone("b", (0, 2, 0), (0, 3, 0), "base", connected=True)],
    ):
        reject(rig.armature, "Invalid", bad)
    hidden = bpy.data.collections.new("Unlinked")
    reject(rig.armature, "Unlinked", [root], collection=hidden)
    bpy.data.collections.remove(hidden)
    assert len(bpy.data.armatures) == count
    r = rig.armature("Tree", [Bone("tip", (0, 1, 0), (1, 1, 0), "base", connected=True), root])
    assert r.data.bones["tip"].parent.name == "base" and r.data.bones["tip"].use_connect
    reject(rig.ik, r, "base", "tip", chain=1)
    reject(rig.twist, r, "base", count=1)
    assert before == (bpy.context.active_object, tuple(bpy.context.selected_objects))
    assert bpy.context.mode == "OBJECT"


def weights():
    r = rig.armature("Bind", [Bone(str(i), (0, i, 0), (0, i + 1, 0)) for i in range(6)])
    o = mesh([(0.0, 0.1 + i, 0.0) for i in range(6)])
    o.location = r.location = (3.0, -1.0, 0.0)
    bpy.context.view_layer.update()
    old_world = o.matrix_world.copy()
    mask = o.vertex_groups.new(name="Mask")
    mask.add([0], 0.75, "REPLACE")
    rows = skin.distance_weights(o, r, max_influences=1)
    assert rows == [{str(i): 1.0} for i in range(6)]
    v = {str(i): float(i + 1) for i in range(6)}
    expected = {"5": 6 / 18, "4": 5 / 18, "3": 4 / 18, "2": 3 / 18}
    for name, w in skin.normalize(v).items():
        close(w, expected[name])
    mod = skin.bind(o, r, [v] * 6, preserve_volume=False)
    bpy.context.view_layer.update()
    close(old_world, o.matrix_world)
    assert not mod.use_deform_preserve_volume and o.parent == r
    report = skin.audit(o, r)
    assert report["ok"] and report["max_influences"] == 4
    assert skin.audit(o, r, max_influences=2)["over_limit"] == 6
    before = o.vertex_groups.keys()
    for invalid in (
        [],
        rows[:-1],
        rows + [v],
        [{**v, "0": -1}] * 6,
        [{"0": float("nan")}] * 6,
        [{}] * 6,
        [{**v, "new": 0.1}] * 6,
        "missing",
    ):
        reject(skin.bind, o, r, invalid)
    assert o.vertex_groups.keys() == before and skin.audit(o, r) == report
    assert skin.bind(o, r, "1") == mod and len(o.modifiers) == 1
    assert set(o.vertex_groups.keys()) == {"Mask", "1"}
    close(o.vertex_groups["Mask"].weight(0), 0.75)
    o.vertex_groups["1"].lock_weight = True
    reject(skin.bind, o, r, "2")
    o.vertex_groups["1"].lock_weight = False
    o.vertex_groups["1"].remove([0])
    assert skin.audit(o, r)["unweighted"] == 1
    skin.bind(o, r, bones=["0", "1"])
    assert skin.audit(o, r)["ok"]
    probe = mesh([(i * 0.1, 2.3, 0.3) for i in range(24)])
    probe.location = r.location
    expected = skin.distance_weights(probe, r)
    skin.bind(probe, r)
    for v, row in zip(probe.data.vertices, expected):
        actual = {probe.vertex_groups[g.group].name: g.weight for g in v.groups}
        assert actual.keys() == row.keys()
        for key, weight in actual.items():
            close(weight, row[key], 1e-7)
    reject(skin.chain_weights, o, r, ["0", "2"])
    reject(skin.chain_weights, o, r, ["0", "1"], stations=(1, 0))


def batch_bind():
    r = rig.armature("Batch", [Bone("base", (0, 0, 0), (0, 1, 0))])
    r.location, r.rotation_euler, r.scale = (1, 2, 3), (0.2, -0.4, 0.8), (2.0, 0.75, 1.5)
    parts = [mesh([(0, 0, 0), (0, 1, 0)]) for _ in range(8)]
    for i, obj in enumerate(parts):
        obj.location = (0.1 * i, 0.2, -0.1)
    bpy.context.view_layer.update()
    inverse = r.matrix_world.inverted()
    worlds = [o.matrix_world.copy() for o in parts]
    for invalid in (Matrix.Identity(3), Matrix.Scale(0.0, 4), Matrix.Scale(float("nan"), 4)):
        reject(skin.bind, parts[0], r, "base", parent_inverse=invalid)
    assert parts[0].parent is None and not parts[0].vertex_groups and not parts[0].modifiers
    for i, obj in enumerate(parts):
        skin.bind(obj, r, "base" if i % 2 else [{"base": 1.0}] * 2, parent_inverse=inverse)
    bpy.context.view_layer.update()
    for world, obj in zip(worlds, parts):
        close(world, obj.matrix_world)
        close(inverse, obj.matrix_parent_inverse)
        assert skin.audit(obj, r)["ok"]
    r.location.x += 0.5
    bpy.context.view_layer.update()
    for world, obj in zip(worlds, parts):
        close(Matrix.Translation((0.5, 0.0, 0.0)) @ world, obj.matrix_world)


def harmonic_weights():
    # Coincident shells share no edges. No influence may leak between them.
    line = [(0.0, y, 0.0) for y in (0.0, 0.1, 0.3, 0.85, 1.0)]
    o = mesh(line * 2, [(i, i + 1) for i in range(9) if i != 4])
    pins = {0: "A", 4: "B", 5: {"C": 3.0, "D": 1.0}}
    rows = skin.harmonic_weights(o, pins)
    for x, row in zip(line, rows[:5]):
        close(row.get("B", 0.0), x[1])
        close(row.get("A", 0.0), 1.0 - x[1])
        assert not (row.keys() & {"C", "D"})
    for row in rows[5:]:
        assert set(row) == {"C", "D"}
        close(row["C"], 0.75)
    assert all(len(row) == 1 for row in skin.harmonic_weights(o, pins, max_influences=1))
    reject(skin.harmonic_weights, o, {0: "A", 4: "B"})
    reject(skin.harmonic_weights, o, pins, max_iterations=1)
    reject(skin.harmonic_weights, o, {0: "A", 10: "C"})
    reject(skin.harmonic_weights, mesh(line), {0: "A"})


def twist_deformation():
    # Half a float32 step at x=256 is longer than 1e-5, but the midpoint
    # rounds onto the head of the bone. Reject before touching the skeleton.
    far = rig.armature("FarArm", [Bone("arm", (256, 0, 0), (256 + 2**-15, 0, 0))])
    old = far.data.bones["arm"].matrix_local.copy()
    reject(rig.twist, far, "arm", count=2)
    assert list(far.data.bones.keys()) == ["arm"] and far.data.bones["arm"].use_deform
    assert far.data.bones["arm"].matrix_local == old and not far.animation_data
    assert rig.audit(far)["ok"] and bpy.context.mode == "OBJECT"

    r = rig.armature("Twist", [Bone("arm", (0, 0, 0), (0, 1, 0))])
    ts = rig.twist(r, "arm", count=3)
    reject(rig.twist, r, "arm", count=3)
    assert not r.data.bones["arm"].use_deform
    verts = [(1.0, i / 4, 0.0) for i in range(5)]
    o = mesh(verts)
    rows = skin.chain_weights(o, r, ts)
    assert rows[0] == {ts[0]: 1.0} and rows[-1] == {ts[-1]: 1.0}
    assert set(rows[1]) == {ts[0], ts[1]}
    skin.bind(o, r, rows)
    assert skin.audit(o, r)["ok"]
    animation.clip(r, "Pronation")
    reject(animation.key, r, ts[0], 1, quaternion=(1, 0, 0, 0))
    for t, angle in [(1, 0.0), (11, pi / 2), (21, -pi / 2)]:
        animation.key(r, "arm", t, rotation=(0.0, angle, 0.0))
    for t, sign in ((11, 1.0), (21, -1.0)):
        bpy.context.scene.frame_set(t)
        evaluated = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        for i, v in enumerate(evaluated.data.vertices):
            theta = sign * pi * i / 8
            close(v.co, (cos(theta), i / 4, -sin(theta)))
    assert all(f.driver.is_valid and f.driver.is_simple_expression for f in r.animation_data.drivers)
    # Library round trip, including driver targets and role assignment, without
    # replacing the live scene or persisting a test artifact in the repository.
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "twist.blend")
        bpy.data.libraries.write(path, {r})
        with bpy.data.libraries.load(path) as (_, data):
            data.objects = [r.name]
        restored = data.objects[0]
        bpy.context.collection.objects.link(restored)
        bpy.context.scene.frame_set(11)
        assert restored != r
        for f in restored.animation_data.drivers:
            assert f.driver.variables[0].targets[0].id == restored
        close(restored.pose.bones[ts[1]].matrix.to_quaternion().to_swing_twist("Y")[1], pi / 4)


def twist_wrist_and_corrective():
    r = rig.armature(
        "Wrist",
        [Bone("arm", (0, 0, 0), (0, 1, 0)), Bone("hand", (0, 1, 0), (0, 2, 0), "arm", connected=True)],
    )
    ts = rig.twist(r, "arm", count=3, driver="hand")
    o = mesh([(1.0, 0.0, 0.0)])
    skin.bind(o, r, ts[0])
    k = skin.corrective(o, r, "hand", "Flex", {0: (0.0, 0.0, 0.25)}, axis="Y", start=0.0, end=-1.0)
    p = r.pose.bones["hand"]
    p.rotation_mode = "QUATERNION"
    q = Quaternion((1, 0, 0), 0.7) @ Quaternion((0, 1, 0), -0.5)
    p.rotation_quaternion = q
    bpy.context.view_layer.update()
    for i, name in enumerate(ts):
        close(r.pose.bones[name].matrix.to_quaternion().to_swing_twist("Y")[1], -0.25 * i)
    close(k.value, 0.5)
    evaluated = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    close(evaluated.data.vertices[0].co, (1.0, 0.0, 0.125))
    reject(skin.corrective, o, r, "hand", "Flex", {0: (1.0, 0.0, 0.0)})


def mechanical():
    r = rig.armature(
        "Machine",
        [
            Bone("shaft", (0, 0, 0), (0, 0, 1)),
            Bone("gear", (1, 0, 0), (1, 0, 1)),
            Bone("stop", (0, 2, 0), (0, 2, 1)),
        ],
    )
    rig.gear(r, "gear", "shaft", -0.5, offset=0.125)
    reject(rig.gear, r, "shaft", "gear", 0.5)
    rig.hinge(r, "stop", "Y", (-0.4, 0.6))
    reject(rig.hinge, r, "stop", "X", (1, -1))
    r.location = (1, -2, 3)
    part = mesh([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
    part.location = (1, -2, 3)
    part.scale = (2.0, 1.0, 0.5)
    bpy.context.view_layer.update()
    before = part.matrix_world.copy()
    skin.rigid(part, r, "shaft")
    bpy.context.view_layer.update()
    close(before, part.matrix_world)
    reject(skin.bind, part, r, "shaft")
    animation.clip(r, "Rotate")
    for t, radians in ((1, 0.0), (2, pi / 2), (3, 5 * pi)):
        animation.key(r, "shaft", t, rotation=(0.0, radians, 0.0))
        animation.key(r, "stop", t, rotation=(0.0, t - 2.0, 0.0))
    for t, angle in ((1, -0.4), (2, 0.0), (3, 0.6)):
        bpy.context.scene.frame_set(t)
        b = r.pose.bones["stop"]
        close((b.bone.matrix_local.inverted() @ b.matrix).to_quaternion().to_swing_twist("Y")[1], angle)
        if t == 2:
            close(part.matrix_world @ Vector((1.0, 0.0, 0.0)), (1.0, 0.0, 3.0))
    close(r.pose.bones["gear"].rotation_euler.y, -2.5 * pi + 0.125)


def mechanical_channels():
    r = rig.armature(
        "Coupling",
        [Bone(name, (i, 0, 0), (i, 1, 0)) for i, name in enumerate(("motor", "wheel", "door"))],
    )
    animation.clip(r, "Door")
    turns = [(1, (1, 0, 0, 0)), (10, Quaternion((0, 1, 0), 0.8))]
    animation.track(r, "door", "quaternion", turns)
    bpy.context.scene.frame_set(10)
    rig.hinge(r, "door", "Y", (-0.5, 0.5))
    assert r.pose.bones["door"].rotation_mode == "QUATERNION"
    sample = animation.sample(r, [1, 5.5, 10], bones="door")
    close([p["door"].to_quaternion().to_swing_twist("Y")[1] for p in sample.values()], [0, 0.4, 0.5])

    animation.track(r, "motor", "quaternion", turns)
    reject(rig.gear, r, "wheel", "motor", -0.5)
    # Manually changing the mode does not remove the quaternion curves from this slot.
    r.pose.bones["motor"].rotation_mode = "XYZ"
    assert not animation.audit(r)["ok"]
    reject(rig.gear, r, "wheel", "motor", -0.5)
    reject(rig.gear, r, "motor", "wheel", -0.5)
    animation.clip(r, "Already keyed")
    animation.key(r, "wheel", 1, rotation=(0, 0, 0))
    reject(rig.gear, r, "wheel", "motor", -0.5)
    assert not r.animation_data.drivers

    animation.clip(r, "Drive")
    rig.gear(r, "wheel", "motor", -0.5)
    reject(animation.track, r, "motor", "quaternion", turns)
    reject(animation.key, r, "wheel", 1, quaternion=turns[0][1])
    reject(animation.track, r, "wheel", "rotation", [(1, (0, 0, 0))], replace=True)
    reject(animation.pose, r, 1, {"motor": {"location": (0, 0, 0)}, "wheel": {"rotation": (0, 0, 0)}})
    assert not animation.curves(r)
    animation.key(r, "wheel", 1, scale=(1, 1, 1))
    animation.track(r, "motor", "rotation", [(1, (0, 0, 0)), (10, (0, 0.8, 0))])
    bpy.context.scene.frame_set(10)
    close(r.pose.bones["wheel"].rotation_euler.y, -0.4)
    assert rig.audit(r)["ok"] and animation.audit(r)["ok"]
    for name in ("motor", "wheel"):
        r.pose.bones[name].rotation_mode = "QUATERNION"
        assert not rig.audit(r)["ok"]
        r.pose.bones[name].rotation_mode = "XYZ"


def actions():
    n = 'control."L"'
    r = rig.armature("Animation", [Bone(n, (0, 0, 0), (0, 1, 0))])
    first = animation.clip(r, "Walk")
    for t, x in [(1, 0.0), (6, 2.0), (11, 0.0), (6, 1.0)]:
        animation.key(r, n, t, location=(x, 0, 0), interpolation="LINEAR")
    assert len(animation.loop(r)) == 3
    animation.loop(r)
    assert len(animation.curves(r)[0].modifiers) == 1
    report = animation.audit(r)
    assert report["ok"] and report["keys"] == 9
    bpy.context.scene.frame_set(4, subframe=0.25)
    points = animation.trajectory(r, n, [1, 3.5, 6, 11, 16])
    close([v.x for v in points], [0.0, 0.5, 1.0, 0.0, 1.0])
    assert bpy.context.scene.frame_current == 4 and bpy.context.scene.frame_subframe == 0.25
    assert animation.contact(r, n, [1, 11])["ok"]
    assert not animation.contact(r, n, [1, 6, 11])["ok"]
    animation.retime(r, scale=2.0, offset=1.0, pivot=1.0, bones=[n])
    close([v.x for v in animation.trajectory(r, n, [2, 7, 12, 22, 32])], [0.0, 0.5, 1.0, 0.0, 1.0])
    animation.clip(r, "Turn")
    assert first.use_fake_user and len(animation.curves(r)) == 0
    rows = [(1, (1, 0, 0, 0)), (3, (-1, 0, 0, -1))]
    animation.track(r, n, "quaternion", rows)
    reject(animation.track, r, n, "quaternion", rows)
    reject(animation.track, r, n, "quaternion", rows[::-1], replace=True)
    reject(animation.key, r, n, 2, rotation=(0.0, 0.0, 0.0))
    close(animation.sample(r, [2])[2][n].to_quaternion().to_swing_twist("Z")[1], pi / 4)
    assert animation.audit(r)["ok"]


def stored_key_times():
    r = rig.armature("Timing", [Bone("p", (0, 0, 0), (0, 1, 0))])
    animation.clip(r, "Subframes")
    zero, one = (0, 0, 0), (1, 0, 0)
    reject(animation.track, r, "p", "rotation", [(1, zero), (1.001, one)])
    reject(animation.track, r, "p", "rotation", [(1_000_000, zero), (1_000_000.02, one)])
    assert not animation.curves(r)
    # Just above Blender's merge threshold. Writing at the same stored time is an edit.
    fs = animation.track(r, "p", "location", [(0, zero), (0.010000001, zero), (1.1, zero)])
    animation.key(r, "p", 1.1, location=one)
    assert len(fs[0].keyframe_points) == 3 and fs[0].keyframe_points[-1].co.y == 1
    reject(animation.key, r, "p", 1.095, location=zero)
    reject(animation.pose, r, 1.105, {"p": {"rotation": zero, "location": zero}})
    reject(animation.track, r, "p", "location", [(1, zero), (1.01, one)], replace=True)
    assert animation.audit(r)["keys"] == 9 and fs[0].keyframe_points[-1].co.y == 1
    reject(animation.bake, r, [1, 1.001])

    animation.clip(r, "Retime")
    animation.track(r, "p", "scale", [(1, one), (5, one)])
    animation.track(r, "p", "location", [(1, zero), (2, one), (3, zero)])

    def snapshot():
        return [
            (*k.co, *k.handle_left, *k.handle_right)
            for fc in animation.curves(r)
            for k in fc.keyframe_points
        ]

    original = snapshot()
    reject(animation.retime, r, scale=0.001)
    # The second and third keys round to the same time, though separated by 0.05 in double.
    reject(animation.retime, r, scale=0.05, offset=1_000_000)
    assert snapshot() == original
    animation.retime(r, scale=0.0625, offset=1_000_000)
    assert animation.audit(r)["keys"] == 15
    assert [k.co.x for k in animation.curves(r)[3].keyframe_points] == [
        1_000_000.0625,
        1_000_000.125,
        1_000_000.1875,
    ]
    animation.clip(r, "Edited by hand")
    curve = animation.track(r, "p", "location", [(1, zero), (2, one)])[0]
    left, right = curve.keyframe_points
    left.handle_left_type = "FREE"
    left.handle_left.x = -1e38
    reject(animation.retime, r, scale=20)
    assert left.co.x == 1 and animation.audit(r)["ok"]
    right.co.x = 1.001
    assert not animation.audit(r)["ok"]
    right.co.x = 2
    left.handle_left.x = float("nan")
    assert not animation.audit(r)["ok"]
    left.handle_left.x = 0.75
    assert animation.audit(r)["ok"]


def mirror_pose():
    r = rig.armature(
        "Symmetric",
        [
            Bone("center", (0, 0, 0), (0, 0, 1)),
            Bone("arm.L", (0.1, 0, 1), (0.8, 0.2, 0.6), "center", roll=0.4),
            Bone("arm.R", (-0.1, 0, 1), (-0.8, 0.2, 0.6), "center", roll=-0.8),
        ],
    )
    animation.clip(r, "LeftRight")
    reject(animation.pose, r, 1, {"center": {"scale": (1.0, 1.0, 1.0)}, "missing": {"rotation": (0, 0, 0)}})
    assert len(animation.curves(r)) == 0
    original = {
        "center": {"rotation": (0.1, 0.2, -0.5)},
        "arm.L": {"quaternion": (1.0, 0.5, -0.2, 0.1), "location": (0.3, -0.3, 0.1)},
    }
    animation.pose(r, 1, original)
    captured = animation.capture(r, ["center", "arm.L"], frame=1)
    animation.pose(r, 5, animation.mirror(r, captured))
    samples = animation.sample(r, [1, 5])
    reflection = Vector((-1, 1, 1))
    left, right = samples[1]["arm.L"], samples[5]["arm.R"]
    close(reflection * left.translation, right.translation)
    close(reflection * left.col[1].to_3d(), right.col[1].to_3d())
    turns = animation.mirror(r, {"center": {"rotation": (0.0, 6 * pi, 0.0)}})
    close(turns["center"]["rotation"], (0.0, -6 * pi, 0.0))
    reject(animation.mirror, r, {"arm.L": {"scale": (1.0, 2.0, 3.0)}})
    reject(animation.mirror, r, original, pairs={"arm.L": "arm.L"})


def ik_and_bake():
    r = rig.armature(
        "Limb",
        [
            Bone("upper", (0, 0, 0), (0, 1, 0)),
            Bone("lower", (0, 1, 0), (0, 2, 0), "upper", connected=True),
            Bone("goal", (1, 1, 0), (1, 1.1, 0), deform=False),
            Bone("pole", (0, 1, 3), (0, 1.1, 3), deform=False),
        ],
    )
    r.location = (3.0, 2.0, -2.0)
    ts = rig.twist(r, "lower", count=3)
    rig.ik(r, "lower", "goal", pole="pole")
    animation.clip(r, "Reach")
    for t, xyz in ((1, (0.0, 0.0, 0.0)), (5, (-0.5, 0.3, 0.0)), (9, (-0.25, -0.2, 0.3))):
        animation.key(r, "goal", t, location=xyz)
    poses = animation.sample(r, range(1, 10))
    for pose in poses.values():
        close(pose["lower"] @ Vector((0, 1, 0)), pose["goal"].translation, 0.00025)
        assert pose["lower"].translation.z > pose["upper"].translation.z
    baked = animation.bake(r, range(1, 10), deform_only=True)
    assert baked["bp_bake_error"] < 1e-5
    assert set(baked.pose.bones.keys()) == {"upper", *ts}
    assert not baked.animation_data.drivers and not any(p.constraints for p in baked.pose.bones)
    assert animation.audit(baked)["keys"] == 4 * 10 * 9
    for t, pose in animation.sample(baked, range(1, 10)).items():
        for n, m in pose.items():
            close(m, poses[t][n])
    print("IK bake maximum matrix error", baked["bp_bake_error"])

    # Straight chains along world X have different parent-relative bone frames.
    side = rig.armature(
        "Side",
        [
            Bone("root", (0, 0, 0), (1, 0, 0), roll=0.3),
            Bone("arm.L", (1, 0, 0), (2, 0, 0), "root", connected=True, roll=0.1),
            Bone("target", (1, 1, 0), (1, 1.1, 0), deform=False),
            Bone("pole", (0, 1, 3), (0, 1.1, 3), deform=False),
        ],
    )
    names = rig.twist(side, "arm.L", count=3)
    assert all(n.endswith(".L") for n in names)
    rig.ik(side, "arm.L", "target", pole="pole")
    reject(rig.ik, side, "arm.L", "target", pole="pole")
    bpy.context.view_layer.update()
    close(side.pose.bones["arm.L"].tail, side.pose.bones["target"].head, 0.00025)
    report = rig.audit(side, ik_tolerance=0.00025)
    assert report["ok"] and report["drivers"] == 2 and report["constraints"] == 1, report
    side.pose.bones["target"].location.x = 12.0
    assert not rig.audit(side, ik_tolerance=0.001)["ok"]
    assert rig.audit(side)["max_ik_error"] > 10.0


def example_bakes():
    from blender_primitives import asset
    from examples import piper, beacon, ember, common

    palette = common.palette()
    for recipe in (piper, beacon, ember):
        with asset.build("Probe." + recipe.__name__) as a:
            recipe.create(a, palette)
            for t in (1, 11, 24, 53, 73):
                bpy.context.scene.frame_set(t)
                report = rig.audit(a.rig)
                assert report["ok"], report
            baked = animation.bake(a.rig, range(1, 74), deform_only=True)
            assert animation.audit(baked)["ok"] and baked["bp_bake_error"] < 0.00002
            print("PASS", recipe.__name__, "73-frame bake error", baked["bp_bake_error"])


def sleepy_contacts():
    """Probe the evaluated triangles, including the diagonal across concave quads."""
    from blender_primitives import contact as surfaces
    from blender_primitives import asset, geometry, uv
    from examples import ink, sleepy

    # Use the same linear armature settings as the .blend and glTF samples.
    with asset.build("Probe.Sleepy") as a:
        sleepy.create(a, ink.palette())
        for obj in a.meshes:
            for mod in obj.modifiers:
                if mod.type == "ARMATURE":
                    mod.use_deform_preserve_volume = False
        report = sleepy.check(a)
        assert report["ok"], report
        hands = [k for k in a.parts if k.startswith("glove.")]
        grip = {k for k in hands if a.parts[k].vertex_groups[0].name == "hand.R"}
        paw = set(hands) - grip
        lower = [
            k
            for k in a.parts
            if k.startswith(
                ("gaiter.L", "knee", "trouser.seam.L", "boot.", "skirt", "belt", "pouch", "chisel")
            )
        ]
        assert "knee.L" in lower and "glove.guard" in paw and "glove.palm" in grip
        for key in hands:
            obj = a.parts[key]
            assert geometry.audit(obj, self_intersections=True)["ok"], key
            assert skin.audit(obj, a.rig)["ok"], key
        guard = uv.audit(a.parts["glove.guard"])
        assert guard["ok"] and guard["stretch_p95"] <= 2 and guard["stretch_max"] <= 5, guard
        contact = [
            ("glove.body", "cuff.3"),
            ("glove.collar", "arm.L"),
            ("glove.cuff", "forearm.R"),
            ("glove.palm", "tool.grip.wrap4"),
        ]
        contact.extend((f"glove.finger{i}", f"tool.grip.wrap{i + 1}") for i in range(4))
        clear = [(k, "tool.grip.core") for k in grip]
        clear.extend((k, part) for k in paw for part in lower)
        clear.extend((k, "glove.guard") for k in paw if k.startswith("glove.talon"))
        for i in range(3):
            claw = f"glove.talon{i}"
            contact.append((claw, claw + ".pivot"))
            contact.append((claw + ".pivot", "glove.knuckle" if i == 1 else "glove.body"))
            clear.extend((claw, f"glove.talon{j}") for j in range(i + 1, 3))
        contact.extend(
            [
                ("mantle", "vest"),
                ("pennant", "mantle"),
                ("scallop0", "pennant"),
                ("scallop1", "pennant"),
                ("scallop2", "pennant"),
                ("cap.brim", "washer0"),
                ("cap.brim", "washer1"),
                ("washer0", "bolt0"),
                ("washer1", "bolt1"),
                ("mouse.rein.far", "washer0"),
                ("mouse.rein.near", "washer1"),
                ("mouse.rein.far", "mouse.palm.far"),
                ("mouse.rein.near", "mouse.palm.near"),
                ("cap.pin", "cap.catch"),
                ("cap.tab", "cap.catch"),
                ("lid.L", "face"),
                ("lid.R", "face"),
                ("cap.star", "cap.leather"),
                ("ear", "face"),
                ("ear.R", "face"),
                ("skirt.pocket", "skirt"),
            ]
        )
        report = surfaces.audit(a.parts, range(1, 74), touch=contact, clear=clear)
        assert report["ok"], report
        print("PASS Sleepy", report["touch"], "contacts and", report["clear"], "clear pairs x 73 frames")


def main():
    for check in (
        skeleton,
        weights,
        batch_bind,
        harmonic_weights,
        twist_deformation,
        twist_wrist_and_corrective,
        mechanical,
        mechanical_channels,
        actions,
        stored_key_times,
        mirror_pose,
        ik_and_bake,
    ):
        check()
        print("PASS", check.__name__)
    if "--recipes" in sys.argv:
        example_bakes()
    if "--sleepy" in sys.argv:
        sleepy_contacts()
    print("PASS rig, skin and animation", bpy.app.version_string)


if __name__ == "__main__":
    main()
