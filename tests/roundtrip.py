"""Reopen a built example, then compare its animated meshes with a fresh GLB import.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
    --python tests/roundtrip.py -- --out build --asset ember

The sample meshes have distinct positions within each part at frame one.
Freeze the GLB-to-source vertex map there, including seam and material splits.
Do not rematch later poses: that can hide sliding, swapping or incorrect weights.
"""

import argparse
from importlib import import_module
import json
from pathlib import Path
import sys

import bpy
from mathutils.kdtree import KDTree
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import animation, asset

POSITION_TOLERANCE = 2e-5  # metres
UV_TOLERANCE = 2e-6


def parts_and_rig(objects):
    rig, parts = None, {}
    for obj in objects:
        if obj.type == "ARMATURE":
            assert rig is None, "multiple skeletons"
            rig = obj
        if obj.type == "MESH":
            tag = obj.get("bp_part")
            assert tag and tag not in parts, f"missing or duplicate part: {obj.name}"
            parts[tag] = obj
    assert parts and rig and rig.animation_data and rig.animation_data.action, "missing meshes or action"
    return parts, rig


def positions(parts, frame):
    """Copy world coordinates after evaluating drivers, constraints and modifiers."""
    bpy.context.scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    result = {}
    for name, obj in parts.items():
        evaluated = obj.evaluated_get(graph)
        vertices = evaluated.data.vertices
        assert len(vertices) == len(obj.data.vertices), f"topology-changing modifier on {name}"
        xyz = np.empty(len(vertices) * 3, dtype=np.float32)
        vertices.foreach_get("co", xyz)
        world = np.asarray(evaluated.matrix_world)
        result[name] = xyz.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
        assert np.isfinite(result[name]).all(), f"invalid vertex on {name} at {frame}"
    return result


def corner_uvs(mesh, indices):
    """Collapse triangulated duplicate corners, preserving all UVs per source vertex."""
    assert mesh.uv_layers.active, f"missing UVs on {mesh.name}"
    values = {}
    uv = mesh.uv_layers.active.uv
    for loop in mesh.loops:
        key = int(indices[loop.vertex_index])
        values.setdefault(key, set()).add(tuple(uv[loop.index].vector))
    return values


def compare_uvs(source, imported):
    assert source.keys() == imported.keys(), "vertex without UV"
    worst = 0.0
    for i, a in source.items():
        b = imported[i]
        for src, dst in ((a, b), (b, a)):
            for u, v in src:
                err = min(max(abs(u - x), abs(v - y)) for x, y in dst)
                assert np.isfinite(err), f"invalid UV at vertex {i}"
                worst = max(worst, err)
    return worst


def correspondence(name, source, imported):
    tree = KDTree(len(source))
    for index, v in enumerate(source):
        tree.insert(v, index)
    tree.balance()
    indices = np.array([tree.find(v)[1] for v in imported], dtype=np.int32)
    count = len(np.unique(indices))
    assert count == len(source), f"{name}: only {count}/{len(source)} source vertices matched"
    return indices


def check(folder, name):
    stem = folder.resolve() / name
    result = bpy.ops.wm.open_mainfile(filepath=str(stem.with_suffix(".blend")), use_scripts=False)
    assert "FINISHED" in result, result
    collection = bpy.data.collections[name.title()]
    parts, rig = parts_and_rig(collection.objects)
    scene = bpy.context.scene
    fps = scene.render.fps, scene.render.fps_base
    frames = range(scene.frame_start, scene.frame_end + 1)
    assert len(frames) > 1
    expected_range = (frames[0], frames[-1])
    assert tuple(rig.animation_data.action.frame_range) == expected_range, "source action range mismatch"
    source = asset.Asset(name.title(), collection, rig, parts)
    motion = import_module("examples." + name).check(source)
    assert motion["ok"], motion
    audit = asset.audit(collection)
    assert audit["ok"], audit
    action = animation.audit(rig)
    assert action["ok"], action
    reference = {f: positions(parts, f) for f in frames}
    assert not bpy.app.autoexec_fail, bpy.app.autoexec_fail_message
    start = reference[frames[0]]
    uvs = {k: corner_uvs(o.data, range(len(o.data.vertices))) for k, o in parts.items()}
    triangles = {k: len(o.data.loop_triangles) for k, o in parts.items()}
    materials = {k: {m.name for m in o.data.materials} for k, o in parts.items()}
    summary = dict(
        asset=name,
        blender=bpy.app.version_string,
        counts=audit["counts"],
        action=action,
        clip=rig.animation_data.action.name,
        frames=len(frames),
        fps=fps[0] / fps[1],
        max_position_error_m=0.0,
        max_uv_error=0.0,
        position_tolerance_m=POSITION_TOLERANCE,
        uv_tolerance=UV_TOLERANCE,
    )

    # Discard all Blender data so similarly named objects or actions cannot mask a bad import.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = fps
    result = bpy.ops.import_scene.gltf(
        filepath=str(stem.with_suffix(".glb")), merge_vertices=False, disable_bone_shape=True
    )
    assert "FINISHED" in result, result
    parts, rig = parts_and_rig(scene.objects)
    assert parts.keys() == start.keys(), f"changed part identities: {set(parts) ^ set(start)}"
    imported_range = tuple(rig.animation_data.action.frame_range)
    assert np.allclose(imported_range, expected_range, atol=0.0001, rtol=0), imported_range
    initial = positions(parts, frames[0])
    maps = {}
    for k, obj in parts.items():
        maps[k] = correspondence(k, start[k], initial[k])
        assert len(obj.data.loop_triangles) == triangles[k], f"{k}: changed triangle count"
        assert {m.name for m in obj.data.materials} == materials[k], f"{k}: changed material slots"
        err = compare_uvs(uvs[k], corner_uvs(obj.data, maps[k]))
        summary["max_uv_error"] = max(summary["max_uv_error"], err)
        assert err <= UV_TOLERANCE, f"{k}: UV discrepancy {err}"

    total, squared, amplitude = 0, 0.0, 0.0
    for frame in frames:
        current = initial if frame == frames[0] else positions(parts, frame)
        for k, world in current.items():
            src = reference[frame][k]
            amplitude = max(amplitude, float(np.linalg.norm(src - start[k], axis=1).max()))
            delta = world - src[maps[k]]
            error = np.linalg.norm(delta, axis=1)
            maximum = float(error.max())
            if maximum > summary["max_position_error_m"]:
                summary.update(max_position_error_m=maximum, worst_part=k, worst_frame=frame)
            squared += float(error @ error)
            total += len(error)
    summary.update(
        glb_vertices=sum(map(len, maps.values())),
        vertex_samples=total,
        rms_position_error_m=(squared / total) ** 0.5,
        max_motion_m=amplitude,
    )
    print("ROUNDTRIP", json.dumps(summary, ensure_ascii=False, allow_nan=False), flush=True)
    assert amplitude > POSITION_TOLERANCE, "source action did not move any vertices"
    assert summary["max_position_error_m"] <= POSITION_TOLERANCE, summary


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("requires Python assertions enabled")
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("requires a clean background Blender process with --factory-startup")
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--asset", choices=("ember", "piper", "beacon", "sleepy"), required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    check(args.out, args.asset)
    print("PASS", args.asset, "reloaded .blend, imported .glb and verified animated vertices")
