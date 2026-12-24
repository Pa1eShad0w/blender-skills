"""Regression tests for the live API, sampling time base and GLB armature root.

Run in a clean factory background Blender. This script opens a file and resets scenes.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from blender_primitives import animation, asset, exchange, geometry, live, rig, surface
from roundtrip import correspondence, positions


def playback(scene):
    return (
        scene.frame_start,
        scene.frame_end,
        scene.frame_current,
        scene.frame_subframe,
        scene.render.fps,
        scene.render.fps_base,
        scene.camera,
        bpy.context.active_object,
        tuple(bpy.context.selected_objects),
    )


def another_shot(scene):
    scene.frame_start, scene.frame_end = 1001, 1061
    scene.render.fps = 30
    scene.render.fps_base = 1.001
    scene.frame_set(1038, subframe=0.75)


def persistence(folder):
    scene = bpy.context.scene
    another_shot(scene)
    before = playback(scene)
    original = bpy.data.collections.new("Ember")
    scene.collection.children.link(original)
    prior_materials = {mat.session_uid for mat in bpy.data.materials}
    a = live.generate("ember", location=(2, 0, 0))
    assert all(mat.users for mat in bpy.data.materials if mat.session_uid not in prior_materials)
    info = live.summary(a)
    assert info["collection"] != original.name and info["atlas"] == 2048
    assert a.rig == live.find(info["collection"]).rig
    assert "brush" in a.parts and "head" in a.rig.pose.bones
    assert playback(scene) == before
    path = str(folder / "reopen.blend")
    assert "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
    restored = live.find(info["collection"])
    assert live.summary(restored) == info and asset.audit(restored.collection)["ok"]
    assert tuple(restored.rig.location) == (2.0, 0.0, 0.0)
    print("PASS live generation, unique collection, playback state and file reload")


def world_actions(folder):
    """Both bone-parented and skinned objects must follow static and animated placements."""
    for mode in ("identity", "offset", "object"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        with asset.build("Placer") as a:
            r = a.skeleton([rig.Bone("hinge", (0.0, 0.0, 0.0), (0.0, 0.0, 0.3))])
            m = surface.surface("copper", "#c48554")
            a.part("plate", geometry.box, (0.12, 0, 0.3), (0.2, 0.1, 0.1), mat=m, bone="hinge", rigid=True)
            a.part("pin", geometry.cylinder, (0, 0, 0), (0, 0, 0.31), 0.07, mat=m, bone="hinge")
            animation.clip(r, "turn")
            for f in (1, 5):
                animation.key(r, "hinge", f, rotation=(0.018 * f, 0.1 * f, 0))
                if mode == "object":
                    r.location.z = 0.025 * (f - 1)
                    r.rotation_euler.z = 0.11 * (f - 1)
                    r.keyframe_insert(data_path="location", frame=f)
                    r.keyframe_insert(data_path="rotation_euler", frame=f)
            if mode == "offset":
                r.location = (-0.6, 0.77, 0.24)
                r.rotation_euler.z = 0.67
            assert a.finish()["ok"]
        reference = {f: positions(a.parts, f) for f in range(1, 6)}
        another_shot(scene)
        if mode == "object":
            # Current object matrix is identity even though its later keys move.
            scene.frame_set(1)
        path = folder / f"{mode}.glb"
        before = playback(scene)
        exchange.export_glb(a.collection, path, frames=(1, 5), fps=24)
        assert playback(scene) == before
        doc = exchange.inspect_glb(path)
        assert doc.get("animations") and doc.get("skins")
        assert all(i in doc["scenes"][0]["nodes"] for i, node in enumerate(doc["nodes"]) if "skin" in node)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.render.fps = 24
        bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=False, disable_bone_shape=True)
        parts = {o["bp_part"]: o for o in bpy.context.scene.objects if o.type == "MESH"}
        assert set(parts) == {"plate", "pin"}
        initial = positions(parts, 1)
        indices = {k: correspondence(k, reference[1][k], initial[k]) for k in parts}
        error = 0.0
        for frame, source in reference.items():
            current = positions(parts, frame)
            for key in parts:
                delta = current[key] - source[key][indices[key]]
                error = max(error, float(np.linalg.norm(delta, axis=1).max()))
        assert error < 2.0e-5, (mode, error)
        print(f"PASS mixed rigid/skin {mode} maximum error {error:.3g} m over 5 frames")


if __name__ == "__main__":
    if not __debug__ or not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("use a clean factory background process with Python assertions")
    with TemporaryDirectory() as temp:
        persistence(Path(temp))
        world_actions(Path(temp))
