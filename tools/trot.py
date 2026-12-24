"""Construct a traveling Ember shot in a clean background Blender process."""

import argparse
import json
from pathlib import Path
import sys

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from blender_primitives import animation, asset, exchange, geometry, rig
from examples import common, studio, trot


def build(folder, *, force=False):
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("run in a new blender -b --factory-startup process")
    folder = Path(folder).resolve()
    folder.mkdir(exist_ok=True, parents=True)
    blend, glb, report = (folder / ("trot." + suffix) for suffix in ("blend", "glb", "json"))
    for path in (blend, glb, report):
        if path.is_symlink() or path.exists() and (not path.is_file() or not force):
            raise FileExistsError(f"{path} exists. Choose another --out or use --force for regular files.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = trot.FPS, 1.0
    scene.unit_settings.system = "METRIC"
    with asset.build("Trot") as a:
        trot.create(a, common.palette())
        result = a.finish(resolution=2048, padding_px=4)
        result["actions"] = {}
        for name in (trot.ORIGINAL, trot.FULL):
            trot.select(a.rig, name)
            result["actions"][name] = dict(animation.audit(a.rig), frames=scene.frame_end)
            if not result["actions"][name]["ok"]:
                raise ValueError(result["actions"][name])
        result["skeleton"] = rig.audit(a.rig)
        flexible = [o for o in a.meshes if any(len(v.groups) > 1 for v in o.data.vertices)]
        result["deformation"] = geometry.audit_poses(flexible, trot.TIMES)
        studio.configure(scene, width=960, height=540, samples=12)
        camera = studio.stage(*trot.VIEWS)
        result["motion"] = trot.check(a, camera)
        for field in ("skeleton", "deformation", "motion"):
            if not result[field]["ok"]:
                raise ValueError(result[field])
        result["glb"] = exchange.export_glb(
            a.collection, glb, overwrite=force, frames=(1, trot.COUNT), fps=trot.FPS
        )
    for leg in list(trot.legs())[:2]:
        name = "L fore + R hind" if leg.foot.startswith("front") else "R fore + L hind"
        t = trot.CYCLE.start + trot.CYCLE.period * leg.phase
        while t < trot.COUNT:
            scene.timeline_markers.new(name, frame=round(t))
            t += trot.CYCLE.period
    for t, name in ((18, "Turn"), (43, "Glance"), (68, "Look ahead"), (trot.COUNT, "Loop +2.16 m")):
        scene.timeline_markers.new(name, frame=t)
    scene.frame_set(43)
    scene.render.filepath = "//frames/trot-"
    prefs = bpy.context.preferences.filepaths
    prefs.save_version, prefs.file_preview_type = 0, "NONE"
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True, copy=True):
        raise RuntimeError(f"failed to save {blend}")
    data = dict(
        blender=bpy.app.version_string,
        fps=trot.FPS,
        frames=trot.COUNT,
        active=trot.FULL,
        assets={"trot": result},
    )
    report.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print("PASS trot", result["motion"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--force", action="store_true", help="replace trot.blend, trot.glb and trot.json only"
    )
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    build(args.out, force=args.force)
