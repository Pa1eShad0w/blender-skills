"""Build an independent, reduced-key edit of the Stride performance."""

from argparse import ArgumentParser
from pathlib import Path
import json
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import animation, geometry, live, reduction
from examples import stride


EDIT = "Piper.Stride.Edit"


def simplify(a):
    contacts = {
        "foot" + side: reduction.support(1, stride.COUNT, ((i, j) for i, j, *_ in steps))
        for side, steps in stride.STEPS.items()
    }
    # Shoulders and torso amplify angular errors at fingertips and feather tips.
    precision = {"spine": 5, "chest": 5, "hips": 5, "head": 3}
    for side in stride.STEPS:
        for bone, divisor in (("upper_arm", 4), ("forearm", 2), ("thigh", 4), ("shin", 3)):
            precision[bone + side] = divisor
    start = time.perf_counter()
    edit, report = reduction.simplify(
        a.rig,
        name=EDIT,
        protect=contacts,
        precision=precision,
        angle=0.0035,
        scale=0.003,
        translation=0.00025,
    )
    report["seconds"] = round(time.perf_counter() - start, 5)
    if edit.name != EDIT or a.rig.animation_data.action.name != stride.FULL:
        raise ValueError("expected an untouched stride.blend with the original performance selected")
    stride.select(a.rig, edit)
    return report


def _world(a, t, layout):
    scene = bpy.context.scene
    scene.frame_set(int(t), subframe=t - int(t))
    graph = bpy.context.evaluated_depsgraph_get()
    result = np.empty((layout[-1][2], 3))
    for key, start, end in layout:
        obj = a.parts[key].evaluated_get(graph)
        points = np.empty((end - start, 3), dtype="f")
        obj.data.vertices.foreach_get("co", points.ravel())
        transform = np.asarray(obj.matrix_world)
        result[start:end] = points @ transform[:3, :3].T + transform[:3, 3]
    if not np.isfinite(result).all():
        raise ValueError("nonfinite evaluated mesh")
    return result


def compare(a):
    """Measure every evaluated vertex, not just the endpoints of the bone chains."""
    scene = bpy.context.scene
    previous = scene.frame_current, scene.frame_subframe
    if a.rig.animation_data.action.name != EDIT or not bpy.data.actions[stride.FULL].use_fake_user:
        raise ValueError("both the original and reduced clips are required")
    n, layout = 0, []
    for tag, part in a.parts.items():
        size = len(part.data.vertices)
        layout.append((tag, n, n + size))
        n += size
    try:
        stride.select(a.rig, stride.FULL)
        reference = {f: _world(a, f, layout) for f in stride.TIMES}
        stride.select(a.rig, EDIT)
        worst, total, where, when = 0.0, 0.0, None, None
        for f, expected in reference.items():
            delta = _world(a, f, layout) - expected
            distance = np.sum(delta * delta, axis=1)
            total += float(distance.sum())
            k = int(distance.argmax())
            if distance[k] > worst:
                worst, when = float(distance[k]), f
                where = next(key for key, start, end in layout if start <= k < end)
        count = n * len(reference)
        return dict(
            vertex_samples=count,
            frames=len(reference),
            worst_part=where,
            worst_frame=when,
            max_position_error_m=worst**0.5,
            rms_position_error_m=(total / count) ** 0.5,
        )
    finally:
        stride.select(a.rig, EDIT)
        scene.frame_set(previous[0], subframe=previous[1])


def check(a):
    motion = stride.check(a, bpy.context.scene.camera, clip=EDIT)
    action = animation.audit(a.rig)
    world = compare(a)
    flexible = [o for o in a.meshes if any(len(v.groups) > 1 for v in o.data.vertices)]
    deformation = geometry.audit_poses(flexible, stride.FRAMES)
    result = dict(world=world, action=action, motion=motion, deformation=deformation)
    if (
        not all(d["ok"] for d in (motion, action, deformation))
        or world["max_position_error_m"] > 0.002
        or world["rms_position_error_m"] > 0.0003
    ):
        raise ValueError(result)
    return result


def build(folder):
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("use a clean Blender background process")
    folder = Path(folder).resolve()
    out, path = folder / "stride-edit.blend", folder / "stride-edit.json"
    if any(p.exists() or p.is_symlink() for p in (out, path)):
        raise FileExistsError("choose another directory with stride.blend and no existing edit")
    bpy.ops.wm.open_mainfile(filepath=str(folder / "stride.blend"), use_scripts=False)
    if EDIT in bpy.data.actions:
        raise ValueError("the edit already exists in this file")
    actor = live.find("Stride")
    report = dict(blender=bpy.app.version_string, reduction=simplify(actor))
    report.update(check(actor))
    bpy.context.scene.frame_set(71)
    bpy.context.scene.render.filepath = "//frames/stride-edit-"
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True, copy=True):
        raise RuntimeError("could not save edited performance")
    with path.open("x", encoding="utf8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2, allow_nan=False)
    print("PASS", report["reduction"], report["world"], flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("build"))
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    build(args.out)
