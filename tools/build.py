"""Build .blend and .glb examples using a clean, separate Blender process."""

from importlib import import_module
from pathlib import Path
import argparse
import json
import math
import sys
import time

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from blender_primitives import animation, asset, exchange, rig, geometry
from examples import studio, common, ink


# Camera target, longer side of the orthographic image, and camera origin
VIEWS = {
    "beacon": ((0.02, 0.0, 0.77), 1.94, (2.0, -6.0, 2.54)),
    "piper": ((0.0, 0.0, 1.05), 2.54, (1.45, -6.0, 2.22)),
    "ember": ((0.0, 0.135, 0.61), 1.88, (4.3, -5.0, 2.48)),
    "team": ((0.0, 0.0, 1.00), 4.55, (1.15, -8.5, 3.32)),
}
RECIPES = (*VIEWS, "sleepy")


def make(name, palette, folder, individual):
    recipe = import_module("examples." + name)
    start = time.perf_counter()
    with asset.build(name.title()) as a:
        recipe.create(a, palette)
        # Use linear blending in these samples to match standard glTF players.
        for obj in a.meshes:
            for m in obj.modifiers:
                if m.type == "ARMATURE":
                    m.use_deform_preserve_volume = False
        built = time.perf_counter()
        result = a.finish(resolution=4096 if name == "sleepy" else 2048)
        result["seconds"] = dict(
            build=round(built - start, 4), pack_and_inspect=round(time.perf_counter() - built, 4)
        )
        result["motion"] = recipe.check(a)
        result["action"] = animation.audit(a.rig)
        result["skeleton"] = rig.audit(a.rig)
        if not all(result[k]["ok"] for k in ("motion", "action", "skeleton")):
            raise ValueError(result)
        flexible = [o for o in a.meshes if any(len(v.groups) > 1 for v in o.data.vertices)]
        if individual and flexible:
            result["deformation"] = geometry.audit_poses(flexible, range(1, 74))
            if not result["deformation"]["ok"]:
                raise ValueError(result["deformation"])
        result["bounds"] = exchange.sample_bounds(a.collection, (1, 13, 25, 37, 49, 61, 73))
        if individual:
            result["glb"] = exchange.export_glb(a.collection, folder / (name + ".glb"), overwrite=True)
        print("CHECK", name, result["seconds"], result["counts"], flush=True)
        return a, result


def build_one(name, options):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end, scene.render.fps = 1, 73, 24
    scene.unit_settings.system = "METRIC"
    scene.render.fps_base = 1
    palette = ink.palette() if name == "sleepy" else common.palette()
    report = {"blender": bpy.app.version_string, "assets": {}}
    if name == "team":
        for key, shift, yaw in [
            ("piper", (0.0, 0.15, 0.0), 0),
            ("ember", (-1.18, -0.28, 0.0), 36),
            ("beacon", (1.22, 0.02, 0.0), -5),
        ]:
            a, report["assets"][key] = make(key, palette, options.out, False)
            a.rig.location = shift
            a.rig.rotation_euler.z = math.radians(yaw)
    else:
        _, report["assets"][name] = make(name, palette, options.out, True)
    scene.frame_set(options.frame)
    aspect = 9 / 16 if name == "team" else 1.38 if name == "sleepy" else 1.14
    width, height = options.size, round(options.size * aspect)
    studio.configure(scene, gpu=options.gpu, width=width, height=height, samples=options.samples)
    if name == "sleepy":
        ink.stage((2440, 1185), 2000)
        ink.lines(scene)
    else:
        studio.stage(*VIEWS[name])
    scene.render.filepath = "//frames/" + name + "-"
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
    filename = options.out / (name + ".blend")
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(filename), compress=True, copy=True):
        raise RuntimeError(f"failed to save {filename}")
    if options.preview:
        scene.render.filepath = str(options.out / (name + ".png"))
        bpy.ops.render.render(write_still=True)
    (options.out / (name + ".json")).write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )


def main(args):
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("launch in a separate blender -b --factory-startup process")
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "build")
    parser.add_argument("--asset", choices=(*RECIPES, "all"), default="all")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--force", action="store_true", help="replace the named recipe output files")
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--size", type=int, default=960)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--frame", type=int, default=1)
    options = parser.parse_args(args)
    if options.samples < 1 or options.size < 64 or options.frame not in range(1, 74):
        parser.error("expected samples>=1, size>=64 and frame in 1..73")
    options.out = options.out.resolve()
    options.out.mkdir(parents=True, exist_ok=True)
    names = RECIPES if options.asset == "all" else [options.asset]
    if not options.force:
        for name in names:
            for suffix in (
                ["blend", "json"]
                + (["png"] if options.preview else [])
                + (["glb"] if name != "team" else [])
            ):
                path = options.out / f"{name}.{suffix}"
                if path.exists():
                    raise FileExistsError(f"{path} exists. Choose another --out or use --force.")
    for name in names:
        build_one(name, options)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
