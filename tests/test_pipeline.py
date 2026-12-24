"""Blender integration tests for cross-module contracts and failed operations."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import (
    animation,
    asset,
    contact,
    drawing,
    exchange,
    geometry,
    motion,
    rig,
    skin,
    surface,
)
from blender_primitives.illustration import Draft, spline


def invalid(fn, kind=ValueError):
    try:
        fn()
    except kind:
        return
    raise AssertionError("accepted invalid input")


def snapshot():
    d = bpy.data
    return tuple(
        tuple(x.session_uid for x in pool)
        for pool in (d.objects, d.collections, d.meshes, d.armatures, d.materials, d.node_groups, d.actions)
    )


def state():
    return (
        bpy.context.active_object,
        tuple(bpy.context.selected_objects),
        bpy.context.mode,
        bpy.context.scene.frame_current,
        bpy.context.scene.frame_subframe,
    )


def rollback():
    bpy.context.scene.frame_set(7, subframe=0.25)
    before, pose = snapshot(), state()
    try:
        with asset.build("No leftovers") as a:
            r = a.skeleton([rig.Bone("pin", (0, 0, 0), (0, 0, 1))])
            mat = surface.surface("copper", "ff8855")
            a.part("handle", geometry.cylinder, (0, 0, 0), (0, 0, 1), 0.05, bone="pin", mat=mat)
            animation.clip(r, "test")
            animation.key(r, "pin", 1, rotation=(0.3, 0, 0))
            bpy.context.scene.frame_set(32)
            a.part("handle", geometry.box, (0, 0, 0), (1, 1, 1))
    except ValueError as e:
        assert "duplicate" in str(e), e
    else:
        raise AssertionError("duplicate stable id")
    assert snapshot() == before, (snapshot(), before)
    assert state() == pose
    try:
        with asset.build("moved") as a:
            a.skeleton([rig.Bone("a", (0, 0, 0), (0, 0, 1))])
            with a.batch():
                a.rig.location.x = 0.4
    except ValueError as e:
        assert "transform changed" in str(e)
    else:
        raise AssertionError("accepted moved rig in batch")
    assert snapshot() == before and state() == pose


def nested_builds():
    before, pose = snapshot(), state()
    specs = [rig.Bone("joint", (0, 0, 0), (0, 0, 0.1))]

    def add(asset_, tag):
        r = asset_.skeleton(specs)
        animation.clip(r, tag + ".first")
        animation.key(r, "joint", 1, rotation=(0.1, 0, 0))
        animation.clip(r, tag + ".last")
        animation.key(r, "joint", 1, rotation=(0.2, 0, 0))

    def empty(name="NoParent", parent=None):
        with asset.build(name, parent=parent):
            raise AssertionError("accepted bad name or parent")

    invalid(lambda: empty("  "))
    invalid(lambda: empty("a\x00b"))
    invalid(lambda: empty(parent=bpy.context.scene))
    for attached in (False, True):
        try:
            with asset.build("outer") as host:
                add(host, "outer")
                if attached:
                    with asset.build("nested", parent=host.collection) as inner:
                        add(inner, "nested")
                        with asset.build("leaf", parent=inner.collection) as leaf:
                            add(leaf, "leaf")
                            host.collection.children.link(leaf.collection)
                raise ArithmeticError
        except ArithmeticError:
            pass
        assert snapshot() == before and state() == pose

    try:
        with asset.build("outer") as host:
            add(host, "outer")
            with asset.build("saved_sibling") as sibling:
                add(sibling, "saved_sibling")
            with asset.build("shared_child", parent=host.collection) as shared:
                add(shared, "shared_child")
                bpy.context.scene.collection.children.link(shared.collection)
            raise ArithmeticError
    except ArithmeticError:
        pass
    assert not asset._action_scopes and state() == pose
    assert "outer" not in bpy.data.collections and "outer.first" not in bpy.data.actions
    for a in (sibling, shared):
        assert a.collection.name in bpy.context.scene.collection.children
        assert a.rig.animation_data.action.name == a.name + ".last"
        assert bpy.data.actions[a.name + ".first"].use_fake_user
        assert animation.audit(a.rig)["ok"]


def drawing_cases():
    branch = [
        (0, 0, 0),
        (0.1, 0, 0.1),
        (0.3, 0, 0.3),
        (0.32, 0, 0.5),
        (0.34, 0, 0.7),
        (0.55, 0, 0.77),
        (0.61, 0, 0.86),
    ]
    assert len(drawing.bezier_points(branch, 4)) == 9
    invalid(lambda: drawing.bezier_points(branch[:-1]))
    invalid(lambda: drawing.plate("cross", [(0, 0), (1, 2), (0.5, 0), (-1, 1)], 0.1))
    invalid(lambda: drawing.lathe("bad", [(0, 1), (-1, 2)]))
    invalid(lambda: drawing.stroke("bad", branch, [0.1]))
    invalid(lambda: spline([(0, 0), (1, 1)], closed=True))
    draft = Draft((400, 510), 0.002)
    assert (Vector((310, 422, -53)) - Vector(draft.inverse(draft.point(310, 422, -53)))).length < 0.0001
    with asset.build("Drawing") as a:
        mat = surface.surface("A", "4b8486")
        a.part("tube", drawing.stroke, branch, [0.08, 0.13, 0.02], thickness=0.55, twist=0.2, mat=mat)
        a.part(
            "profile",
            drawing.lathe,
            [(0, 0.1), (0.15, 0.14), (0.15, 0.21), (0.26, 0.21)],
            axis=(1, 1, -1),
            mat=mat,
        )
        a.part(
            "shield",
            drawing.plate,
            [(-1, 1), (0, 0.7), (1, 1), (0.7, 0), (0, -0.4), (-0.7, 0)],
            0.2,
            mat=mat,
        )
        a.part("dab", draft.brush, [(2, 1, 0, 1), (9, 12, 4, 4), (7, 32, 6, 1)], mat=mat)
        a.part(
            "patch",
            draft.applique,
            [(5, 0), (10, 5), (5, 10), (0, 5)],
            lambda x, y: 0.02 * x * x,
            1,
            mat=mat,
        )
        a.part("bonnet", draft.shell, [(0, 5, 0, 3, 3), (0, 10, 0, 8, 6), (0, 14, 0, 6, 4)], mat=mat)
        result = a.finish(require_skin=False)
        assert result["atlas"]["ok"] and result["counts"]["meshes"] == 6
        obj = a.parts["profile"]
        depth = len(bpy.data.meshes)
        source = obj.data
        try:
            with exchange._tangent_meshes([obj]):
                assert obj.data != source and all(f.loop_total <= 4 for f in obj.data.polygons)
                raise ArithmeticError
        except ArithmeticError:
            assert obj.data == source and len(bpy.data.meshes) == depth
        with TemporaryDirectory() as td:
            path = Path(td) / "drawing.glb"
            status = exchange.export_glb(a.collection, path, animation=False)
            assert status["meshes"] == 6 and obj.data == source
            assert not any(f.suffix == ".tmp" for f in path.parent.iterdir())


def curved_projection():
    from mathutils import Matrix

    d = Draft((120, 150))
    with asset.build("Helmet") as a:
        m = surface.surface("Clay", "955933")
        shell = a.part(
            "cap",
            geometry.ellipsoid,
            d.point(120, 150, 6),
            (0.12, 0.13, 0.15),
            mat=m,
            segments=32,
            rings=16,
        )
        front = d.project(shell, lift=1.5)
        back = d.project(shell, side="BACK", lift=1.5)
        moved = d.project(shell, transform=Matrix.Translation((0.2, 0.3, 0)))
        assert abs(front(120, 150) + 125.5) < 0.001
        assert abs(back(120, 150) - 137.5) < 0.001
        assert abs(moved(320, 150) - 176) < 0.001
        frame = d.mount(front, 175, 158, radius=5)
        assert abs(frame.to_3x3().determinant() - 1) < 1e-5
        assert (frame.translation - Vector(d.point(175, 158, front(175, 158)))).length < 1e-6
        assert frame.col[1].y > 0.7 and frame.col[1].x < -0.25 and frame.col[2].z > 0.9
        invalid(lambda: d.mount(front, 120, 150, radius=0))
        invalid(lambda: front(800, 800))
        invalid(lambda: d.project(shell, side="LEFT"))
        invalid(lambda: d.line("zero", [(1, 2, 0), (3, 4, 1)], 0))
        knots = [(41, 144, 0.9), (96, 134, 4), (158, 182, 3), (201, 166, 0.5)]
        line = a.part("seam", d.line, knots, back, mat=m)
        assert a.finish(require_skin=False)["ok"]
        for i in range(0, len(line.data.vertices), 8):
            center = sum((v.co for v in line.data.vertices[i : i + 8]), Vector()) / 8
            u, v, y = d.inverse(center)
            assert abs(y - back(u, v)) < 0.001


def world_contacts():
    with asset.build("Hinges") as a:
        m = surface.surface("Bronze", "a98952")
        left = a.part("fixed", geometry.box, (0, 0, 0), (0.2, 0.2, 0.2), mat=m)
        right = a.part("moving", geometry.ellipsoid, (0, 0, 0), (0.061, 0.05, 0.048), mat=m)
        left.location = (2.0, 0.3, 1.0)
        right.rotation_euler.z = 0.27
        right.scale = (1.04, 1.1, 0.97)
        for frame, x in ((10, 2.12), (14, 2.36)):
            right.location = (x, 0.32, 0.99)
            right.keyframe_insert(data_path="location", frame=frame)
        pair = [("fixed", "moving")]
        before = state()
        assert contact.audit(a.parts, [10, 10.25], touch=pair)["ok"]
        assert contact.audit(a.parts, [13.75, 14], clear=pair)["ok"]
        report = contact.audit(a.parts, [10, 14], clear=pair + [("moving", "fixed")])
        assert report["failed"] == 1 and report["clear"] == 1
        assert report["errors"][0]["frame"] == 10 and report["candidates"] == 1
        invalid(lambda: contact.audit(a.parts, [10], clear=pair, touch=pair))
        invalid(lambda: contact.audit(a.parts, [10], touch=[("unknown", "fixed")]))
        invalid(lambda: contact.audit(a.parts, [10], touch=[("moving", "moving")]))
        invalid(lambda: contact.audit(a.parts, [], touch=pair))
        assert state() == before


def acting():
    with asset.build("Pulse") as a:
        r = a.skeleton(
            [
                rig.Bone("base", (0, 0, 0), (0, 0, 0.5)),
                rig.Bone("boom", (0, 0, 0.5), (0.71, 0.03, 0.94), "base", roll=0.39),
            ]
        )
        with a.batch():
            a.part(
                "rod",
                geometry.cylinder,
                (0, 0, 0.5),
                (0.71, 0.03, 0.94),
                0.061,
                mat=surface.surface("Arm", "93a755"),
                bone="boom",
            )
        animation.clip(r, "lift")
        animation.track(
            r, "base", "rotation", [(1, (0, 0, -0.4)), (13, (0.25, 0.6, 1.02)), (25, (0, 0, -0.4))]
        )
        track = [(1, (1, 0.1, 0.1), 0.2), (13, (0.4, 0.1, 1.0), -0.33), (25, (1, 0.1, 0.1), 0.2)]
        pose = state()
        motion.aim(r, "boom", track)
        assert state() == pose
        for f, direction, _ in track:
            actual = animation.sample(r, [f], bones=["boom"])[f]["boom"].col[1].to_3d().normalized()
            assert (actual - Vector(direction).normalized()).length < 1.0e-5
        assert state() == pose and a.finish()["ok"]
        invalid(lambda: motion.aim(r, "boom", [(2, (0, 0, 0), 0)]))
        assert state() == pose
        bounds = exchange.sample_bounds(a.collection, (1, 13, 25))
        assert bounds["1"] == bounds["25"] and bounds["1"] != bounds["13"]
        obj = a.parts["rod"]
        obj.vertex_groups["boom"].remove([1])
        audit = asset.audit(a.collection)
        assert not audit["ok"] and any("skin" in e for e in audit["errors"])
        skin.bind(obj, r, "boom")
        assert asset.audit(a.collection)["ok"]


if __name__ == "__main__":
    for test in (rollback, nested_builds, drawing_cases, curved_projection, world_contacts, acting):
        test()
        print("PASS", test.__name__)
