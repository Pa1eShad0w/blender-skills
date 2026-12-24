"""Build only the travelling Piper demo in a new background Blender process."""

import argparse
import json
from pathlib import Path
import sys

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from blender_primitives import animation, asset, exchange, geometry, rig
from examples import common, stride, studio


def build(folder, *, force=False):
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("run in a new blender -b --factory-startup process")
    folder = Path(folder).resolve()
    folder.mkdir(exist_ok=True, parents=True)
    blend, glb, report = (folder / ("stride." + suffix) for suffix in ("blend", "glb", "json"))
    for path in (blend, glb, report):
        if path.is_symlink() or (not force and path.exists()):
            raise FileExistsError(f"{path} exists. Choose another --out or use --force for regular files.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = stride.FPS, 1.0
    scene.unit_settings.system = "METRIC"
    with asset.build("Stride") as a:
        stride.create(a, common.palette())
        result = a.finish(resolution=2048, padding_px=4)
        result["actions"] = {}
        for name in (stride.ORIGINAL, stride.WALK, stride.SKIP, stride.FULL):
            stride.select(a.rig, name)
            result["actions"][name] = dict(animation.audit(a.rig), frames=scene.frame_end)
            if not result["actions"][name]["ok"]:
                raise ValueError(result["actions"][name])
        result["skeleton"] = rig.audit(a.rig)
        flexible = [o for o in a.meshes if any(len(v.groups) > 1 for v in o.data.vertices)]
        result["deformation"] = geometry.audit_poses(flexible, stride.FRAMES)
        studio.configure(scene, width=960, height=960, samples=12)
        camera = studio.stage(*stride.VIEWS)
        result["motion"] = stride.check(a, camera)
        for field in ("skeleton", "deformation", "motion"):
            if not result[field]["ok"]:
                raise ValueError(result[field])
        result["glb"] = exchange.export_glb(
            a.collection, glb, overwrite=force, frames=(1, stride.COUNT), fps=stride.FPS
        )
    for frame, label in [
        (1, "Quickstep"),
        (17, "Left"),
        (29, "Right"),
        (41, "Left"),
        (53, "Close"),
        (stride.CUT, "Skip"),
        (64, "Anticipation"),
        (67, "Takeoff"),
        (71, "Apex"),
        (75, "Landing"),
        (81, "Wave"),
        (101, "Close"),
        (120, "Settle"),
    ]:
        scene.timeline_markers.new(label, frame=frame)
    scene.frame_set(77)
    scene.render.filepath = "//frames/stride-"
    prefs = bpy.context.preferences.filepaths
    prefs.save_version, prefs.file_preview_type = 0, "NONE"
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True, copy=True):
        raise RuntimeError(f"failed to save {blend}")
    data = dict(
        blender=bpy.app.version_string,
        fps=stride.FPS,
        frames=stride.COUNT,
        active=stride.FULL,
        assets={"stride": result},
    )
    report.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print("PASS stride", result["motion"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "build")
    parser.add_argument(
        "--force", action="store_true", help="replace stride.blend, stride.glb and stride.json only"
    )
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    build(args.out, force=args.force)
