"""Check independent gait parameters, a six-leg rig and the round-tripped fox."""

import argparse
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

import bpy
from mathutils import Vector
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from blender_primitives import animation, asset, gait, rig
from examples import common, ember, trot
from roundtrip import check as roundtrip, parts_and_rig, positions


def check_trajectory():
    cycle = gait.Cycle(20, 0.24, forward=(5, 0, 0), origin=(1, 2, 0), start=-5)
    leg = gait.Leg("lower", "foot", 0.25, (-1, 0, 0), height=0.12, lateral=0.04, duty=0.60, pitch=0.2)
    assert cycle.time(-25) == -1 and tuple(cycle.root(-5)) == (1.0, 2.0, 0.0)
    first = gait.sample(cycle, leg, 0)
    assert first == gait.sample(cycle, leg, 12) and first.contact
    assert gait.sample(cycle, leg, -20).index == -1
    assert np.allclose(first.offset, (1.132, 2.0, 0.0))
    middle = gait.sample(cycle, leg, 16)
    assert not middle.contact and np.allclose(middle.offset, (1.252, 2.04, 0.12))
    assert gait.sample(cycle, leg, 14).pitch > 0 > gait.sample(cycle, leg, 18).pitch
    for boundary in (0, 12, 20):
        anchor = gait.sample(cycle, leg, boundary)
        for dt in (-1e-4, 1e-4):
            near = gait.sample(cycle, leg, boundary + dt)
            assert np.linalg.norm(np.subtract(near.offset, anchor.offset)) < 1e-6
    rejected = TestCase().assertRaises
    for bad in (
        dict(period=0),
        dict(stride=-1),
        dict(forward=(1, 0, 1)),
        dict(forward=(0, 0, 0)),
        dict(duty=1),
    ):
        rejected(ValueError, replace, cycle, **bad)
    for bad in (
        dict(phase=1),
        dict(height=-1),
        dict(pastern=""),
        dict(pole=(0, 0, 0)),
        dict(rock=0.4),
        dict(pitch=float("nan")),
    ):
        rejected(ValueError, replace, leg, **bad)
    print("PASS contact anchors, swing, negative time and parameter bounds", flush=True)


def check_six_legs():
    """Use a sideways rig with two- and three-link legs, not Ember's guides."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bones = [rig.Bone("root", (0, 0, 0), (0, 0, 0.1), deform=False)]
    legs = []
    for i in range(6):
        x, y = (i // 2 - 1) * 0.4, 0.18 * (-1) ** i
        hip, knee, ankle = (x, y, 0.49), (x - 0.09, y, 0.29), (x, y, 0.07)
        hock = (x + 0.075, y, 0.14) if i % 2 else ankle
        upper, lower, foot = (name + str(i) for name in ("upper", "lower", "foot"))
        pastern = "ankle" + str(i) if i % 2 else None
        bones.append(rig.Bone(upper, hip, knee, "root"))
        bones.append(rig.Bone(lower, knee, hock, upper, connected=True))
        if pastern:
            bones.append(rig.Bone(pastern, hock, ankle, lower, connected=True))
        bones.append(rig.Bone(foot, ankle, (x + 0.10, y, 0), pastern or lower, connected=True))
        legs.append(
            gait.Leg(lower, foot, i / 6, (-1.0, 0.0, 0.0), pastern=pastern, rock=0.19 if pastern else 0.0)
        )
    r = rig.armature("Six", bones)
    animation.clip(r, "Ripple")
    cycle = gait.Cycle(24, 0.24, duty=2 / 3, forward=(1, 0, 0))
    frames = range(1, 50)
    inverse = r.data.bones["root"].matrix_local.to_3x3().inverted()
    animation.track(r, "root", "location", [(t, inverse @ cycle.root(t)) for t in frames])
    scene = bpy.context.scene
    scene.frame_set(7, subframe=0.25)
    for bad in (legs + [legs[0]], [*legs[:-1], replace(legs[-1], height=1.0)]):
        with TestCase().assertRaises(ValueError):
            gait.solve(r, cycle, bad, frames)
        assert len(animation.curves(r)) == 3
    reports = gait.solve(r, cycle, legs, frames)
    assert len(reports) == 6 and all(not v["clamped"] for v in reports.values())
    count = len(animation.curves(r))
    with TestCase().assertRaises(ValueError):
        gait.solve(r, cycle, legs[:2], frames)
    gait.solve(r, cycle, legs[:2], frames, replace=True)
    assert len(animation.curves(r)) == count
    assert (scene.frame_current, scene.frame_subframe) == (7, 0.25)
    poses = animation.sample(r, frames)
    worst = 0.0
    for t, pose in poses.items():
        for leg in legs:
            step = gait.sample(cycle, leg, t)
            bone = r.data.bones[leg.foot]
            matrix = pose[leg.foot]
            error = matrix.translation - bone.head_local - Vector(step.offset)
            worst = max(worst, error.length)
            if step.contact:
                tip = matrix @ Vector((0.0, bone.length, 0.0))
                worst = max(worst, (tip - bone.tail_local - Vector(step.offset)).length)
    assert worst < 3e-6, worst
    print("PASS six independent legs incl. hocks, max error", worst, flush=True)


def original_poses():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with asset.build("Original") as a:
        ember.create(a, common.palette())
        for obj in a.meshes:
            for mod in obj.modifiers:
                if mod.type == "ARMATURE":
                    mod.use_deform_preserve_volume = False
        return {t: positions(a.parts, t) for t in (1, 11, 15, 25, 42, 57, 73)}


def check_interpolation(parts, label, tolerance):
    """Measure all planted paw vertices between authored keys as well as at them."""
    scene = bpy.context.scene
    legs = list(trot.legs())
    anchors = {}
    slip, height, floor = 0.0, 0.0, 0.0
    for i in range(4 * (trot.COUNT - 1) + 1):
        t = 1 + 0.25 * i
        scene.frame_set(int(t), subframe=t - int(t))
        graph = bpy.context.evaluated_depsgraph_get()
        for leg in legs:
            step = gait.sample(trot.CYCLE, leg, t)
            kind = "fore." if leg.foot.startswith("front") else "hind."
            for part in ("paw", "socks"):
                name = kind + part + leg.foot[-2:]
                obj = parts[name].evaluated_get(graph)
                xyz = np.empty((len(obj.data.vertices), 3), np.float32)
                obj.data.vertices.foreach_get("co", xyz.ravel())
                world = np.asarray(obj.matrix_world)
                xyz = xyz @ world[:3, :3].T + world[:3, 3]
                lowest = float(xyz[:, 2].min())
                floor = min(floor, lowest)
                if step.contact:
                    anchor = anchors.setdefault((name, step.index), xyz)
                    slip = max(slip, float(np.linalg.norm(xyz[:, :2] - anchor[:, :2], axis=1).max()))
                    height = max(height, abs(lowest))
    assert max(slip, height, -floor) < tolerance, (label, slip, height, floor)
    print("PASS", label, "quarter-frame slip and height", slip, height, "lowest", floor, flush=True)


def check(folder):
    expected = original_poses()
    bpy.ops.wm.open_mainfile(filepath=str((folder / "trot.blend").resolve()), use_scripts=False)
    scene = bpy.context.scene
    collection = bpy.data.collections["Trot"]
    parts, r = parts_and_rig(collection.objects)
    assert r.animation_data.action.name == trot.FULL
    assert scene.render.fps == trot.FPS and scene.frame_end == trot.COUNT
    assert scene.camera and scene.camera.data.type == "ORTHO"
    assert (scene.render.resolution_x, scene.render.resolution_y) == (960, 540)
    assert parts.keys() == expected[1].keys()
    actor = asset.Asset("Trot", collection, r, parts)
    before = scene.frame_current
    report = trot.check(actor, scene.camera)
    assert scene.frame_current == before and report["ok"], report
    assert all(c["samples"] == 115 for c in report["contacts"].values())
    print("PASS Ember.Trot support, clearance and framing", report, flush=True)
    trot.select(r, trot.ORIGINAL)
    assert animation.audit(r)["ok"] and scene.frame_end == 73
    error = 0.0
    for t, control in expected.items():
        for key, pts in positions(parts, t).items():
            d = np.linalg.norm(pts - control[key], axis=1)
            error = max(error, float(d.max()))
            assert d.max() <= 3e-6, (t, key, d.max())
    print("PASS original Ember.Listen mesh error", error, flush=True)
    trot.select(r, trot.FULL)
    assert scene.frame_end == trot.COUNT
    check_interpolation(parts, "BLEND", 0.0002)
    roundtrip(folder, "trot")
    imported, _ = parts_and_rig(bpy.context.scene.objects)
    check_interpolation(imported, "GLB", 0.0006)
    print("PASS trot, Blender", bpy.app.version_string, flush=True)


def main():
    if not __debug__ or not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("requires a fresh blender -b --factory-startup with assertions")
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, help="check existing trot.blend and trot.glb")
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    check_trajectory()
    check_six_legs()
    if args.out:
        check(args.out)
    else:
        from tools.trot import build

        (ROOT / "work").mkdir(exist_ok=True)
        with TemporaryDirectory(prefix="gait-", dir=ROOT / "work") as tmp:
            build(tmp)
            check(Path(tmp))


if __name__ == "__main__":
    main()
