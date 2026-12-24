"""Rebuild the demo in work/ or check existing files with -- --out build."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from blender_primitives import animation, asset
from examples import common, piper, stride
from roundtrip import check as roundtrip, parts_and_rig, positions


def original_poses():
    """Use the unmodified recipe as the control, with the same GLB skinning mode."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with asset.build("Original") as a:
        piper.create(a, common.palette())
        for obj in a.meshes:
            for mod in obj.modifiers:
                if mod.type == "ARMATURE":
                    mod.use_deform_preserve_volume = False
        return {t: positions(a.parts, t) for t in (1, 10, 24, 35, 49, 57, 73)}


def check(folder):
    expected = original_poses()
    bpy.ops.wm.open_mainfile(filepath=str((folder / "stride.blend").resolve()), use_scripts=False)
    scene = bpy.context.scene
    collection = bpy.data.collections["Stride"]
    parts, r = parts_and_rig(collection.objects)
    assert r.animation_data.action.name == stride.FULL
    assert scene.render.fps == stride.FPS and scene.frame_end == stride.COUNT
    assert scene.camera and scene.camera.data.type == "ORTHO"
    assert scene.render.resolution_x == scene.render.resolution_y == 960
    assert set(parts) == set(expected[1])
    actor = asset.Asset("Stride", collection, r, parts)
    before = scene.frame_current
    report = stride.check(actor, scene.camera)
    assert scene.frame_current == before and report["ok"], report
    print("PASS contact, clearance and framing", report, flush=True)
    shot = animation.sample(r, stride.FRAMES)
    for clip, offset, length in [
        (stride.WALK, 0, stride.CUT),
        (stride.SKIP, stride.CUT - 1, stride.COUNT - stride.CUT + 1),
    ]:
        stride.select(r, clip)
        assert animation.audit(r)["ok"] and scene.frame_end == length
        poses = animation.sample(r, range(1, length + 1))
        drift = max(
            abs(x)
            for t, pose in poses.items()
            for name, m in pose.items()
            for row in (m - shot[t + offset][name])
            for x in row
        )
        travel = (poses[1]["root"].translation - poses[length]["root"].translation).y
        assert drift < 3e-6 and travel > 0.65, (clip, drift, travel)
        print("PASS", clip, "root travel", travel, "full shot deviation", drift, flush=True)
    stride.select(r, stride.ORIGINAL)
    error = 0.0
    for t, control in expected.items():
        for key, pts in positions(parts, t).items():
            d = np.linalg.norm(pts - control[key], axis=1)
            error = max(error, float(d.max()))
            assert d.max() <= 3e-6, (t, key, d.max())
    print("PASS original greeting mesh error", error, flush=True)
    stride.select(r, stride.FULL)
    assert scene.frame_end == stride.COUNT
    roundtrip(folder, "stride")
    print("PASS stride, Blender", bpy.app.version_string)


def main():
    if not __debug__ or not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("requires a fresh blender -b --factory-startup with assertions")
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, help="check existing stride.blend and stride.glb")
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    if args.out:
        check(args.out)
    else:
        from tools.stride import build

        (ROOT / "work").mkdir(exist_ok=True)
        with TemporaryDirectory(prefix="stride-", dir=ROOT / "work") as tmp:
            build(tmp)
            check(Path(tmp))


if __name__ == "__main__":
    main()
