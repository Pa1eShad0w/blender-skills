"""Export selected assets, sample evaluated motion and inspect binary glTF."""

from contextlib import contextmanager
from pathlib import Path
from math import isfinite
from shutil import copyfileobj
from uuid import uuid4
import json
import struct

import bpy
import bmesh
import numpy as np
from mathutils import Matrix

from . import uv
from .animation import curves
from .surface import pbr_only


@contextmanager
def _selection(objects):
    context = bpy.context
    layer = context.view_layer
    selected, active = list(context.selected_objects), layer.objects.active
    scene = context.scene
    frame, subframe = scene.frame_current, scene.frame_subframe
    if context.mode != "OBJECT":
        raise RuntimeError("export requires Object mode")
    try:
        for obj in selected:
            obj.select_set(False)
        for obj in objects:
            if not obj.visible_get() or obj.hide_select:
                raise ValueError(f"hidden or unselectable object {obj.name}")
            obj.select_set(True)
        layer.objects.active = objects[0]
        yield
    finally:
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        layer.objects.active = active
        scene.frame_set(frame, subframe=subframe)


@contextmanager
def _tangent_meshes(objects):
    """MikkTSpace needs triangles or quads. Preserve the source cages and their UVs."""
    copies = []
    try:
        for obj in objects:
            if obj.type != "MESH" or not any(f.loop_total > 4 for f in obj.data.polygons):
                continue
            if obj.data.has_custom_normals:
                raise ValueError(f"triangulate n-gons before authoring custom normals: {obj.name}")
            mesh = obj.data.copy()
            copies.append((obj, obj.data, mesh))
            bm = bmesh.new()
            try:
                bm.from_mesh(mesh)
                bmesh.ops.triangulate(
                    bm, faces=[f for f in bm.faces if len(f.verts) > 4], ngon_method="BEAUTY"
                )
                bm.to_mesh(mesh)
            finally:
                bm.free()
            mesh.update()
            obj.data = mesh
        yield
    finally:
        for obj, src, mesh in reversed(copies):
            obj.data = src
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)


def inspect_glb(path):
    """Read the JSON chunk. This is a pipeline check, not full glTF validation."""
    path = Path(path)
    with path.open("rb") as f:
        magic, version, length, size, chunk = struct.unpack("<4sIII4s", f.read(20))
        if (magic, version, length, chunk) != (
            b"glTF",
            2,
            path.stat().st_size,
            b"JSON",
        ) or size > length - 20:
            raise ValueError("not a GLB 2.0 file")
        return json.loads(f.read(size))


def _fixed_identity(rig):
    """Removing an animated or transformed armature can corrupt Y-up sampling."""
    if rig.parent or rig.constraints or rig.matrix_world != Matrix.Identity(4):
        return False
    data = rig.animation_data
    if not data:
        return True
    if data.nla_tracks or any(not c.data_path.startswith("pose.bones[") for c in data.drivers):
        return False
    if not data.action:
        return True
    try:
        return all(c.data_path.startswith("pose.bones[") for c in curves(rig))
    except ValueError:
        return False


def _root_skinned_leaves(path, doc):
    """glTF skins take their transforms from joints. Keep the armature on the
    joints, never as a second transform on an identity skinned mesh leaf.
    Preserve all node indices, animation channels, accessors and binary data.
    """
    if not doc.get("skins") or len(doc.get("scenes", [])) != 1:
        return
    roots = doc["scenes"][0]["nodes"]
    nodes = doc["nodes"]
    moved = []
    for index in roots:
        parent = nodes[index]
        children = parent.get("children", [])
        leaves = []
        for j in children:
            child = nodes[j]
            if "skin" in child and "mesh" in child:
                if {"translation", "rotation", "scale", "matrix", "children"} & child.keys():
                    raise ValueError("expected an identity leaf for each skinned mesh")
                moved.append(j)
            else:
                leaves.append(j)
        if children and len(leaves) != len(children):
            if leaves:
                parent["children"] = leaves
            else:
                del parent["children"]
    if not moved:
        return
    roots.extend(moved)
    payload = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    payload += b" " * (-len(payload) % 4)
    output = path.with_suffix(".repack")
    try:
        with path.open("rb") as src, output.open("xb") as dst:
            _, _, size, old, _ = struct.unpack("<4sIII4s", src.read(20))
            src.seek(old, 1)
            dst.write(struct.pack("<4sIII4s", b"glTF", 2, size - old + len(payload), len(payload), b"JSON"))
            dst.write(payload)
            copyfileobj(src, dst)
        output.replace(path)
    finally:
        output.unlink(missing_ok=True)


@contextmanager
def _timing(frames, fps):
    """A live scene can be on another shot or use a different time base."""
    scene = bpy.context.scene
    render = scene.render
    start, end = scene.frame_start, scene.frame_end
    rate, base = render.fps, render.fps_base
    if frames is not None:
        first, last = frames
        if not (type(first) is type(last) is int and 0 <= first <= last <= 1048574):
            raise ValueError("expected an inclusive pair of nonnegative integer frames")
    if fps is not None and not (type(fps) is int and 1 <= fps <= 32767):
        raise ValueError("expected an integer frame rate")
    try:
        if frames is not None:
            scene.frame_start, scene.frame_end = first, last
        if fps is not None:
            render.fps, render.fps_base = fps, 1.0
        yield
    finally:
        if frames is not None:
            scene.frame_start, scene.frame_end = start, end
        if fps is not None:
            render.fps, render.fps_base = rate, base


def export_glb(
    collection, path, *, overwrite=False, animation=True, deform_only=False, frames=None, fps=None
):
    """Sample active actions over the scene range or explicit (first, last) and fps.
    Only objects directly in the asset collection are exported. Exclude the stage.
    Each mesh must have one UV map shared by editing, rendering and TEXCOORD_0.
    """
    path = Path(path).resolve()
    if path.suffix.lower() != ".glb":
        raise ValueError("expected .glb")
    if path.exists() and not overwrite:
        raise FileExistsError(path)
    objects = [o for o in collection.objects if o.type in {"ARMATURE", "MESH", "EMPTY"}]
    if not any(o.type == "MESH" for o in objects):
        raise ValueError("nothing to export")
    issues = uv._asset_layer_errors(objects)
    if issues:
        raise ValueError(issues[0])
    mats = [m for o in objects if o.type == "MESH" for m in o.data.materials]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".bp-{uuid4().hex}.glb")
    try:
        with _selection(objects), _timing(frames, fps), pbr_only(mats), _tangent_meshes(objects):
            bpy.context.view_layer.update()
            remove = all(_fixed_identity(o) for o in objects if o.type == "ARMATURE")
            result = bpy.ops.export_scene.gltf(
                filepath=str(tmp),
                export_format="GLB",
                check_existing=False,
                use_selection=True,
                export_animations=animation,
                export_animation_mode="ACTIVE_ACTIONS",
                export_force_sampling=True,
                export_frame_range=True,
                export_frame_step=1,
                export_def_bones=deform_only,
                export_armature_object_remove=remove,
                export_skins=True,
                export_influence_nb=4,
                export_rest_position_armature=True,
                export_texcoords=True,
                export_normals=True,
                export_tangents=True,
                export_yup=True,
                export_materials="EXPORT",
                export_extras=True,
                export_cameras=False,
                export_lights=False,
                export_morph=True,
            )
            if "FINISHED" not in result:
                raise RuntimeError(f"glTF export failed: {result}")
        doc = inspect_glb(tmp)
        if not remove:
            _root_skinned_leaves(tmp, doc)
        if not doc.get("meshes") or any(
            "TEXCOORD_0" not in p["attributes"] for m in doc["meshes"] for p in m["primitives"]
        ):
            raise ValueError("missing meshes or UVs in GLB")
        if any("TANGENT" not in p["attributes"] for m in doc["meshes"] for p in m["primitives"]):
            raise ValueError("missing tangents in GLB")
        if any(
            o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers) for o in objects
        ) and not doc.get("skins"):
            raise ValueError("lost skinning in GLB")
        if (
            animation
            and any(o.animation_data and o.animation_data.action for o in objects)
            and not doc.get("animations")
        ):
            raise ValueError("lost animation in GLB")
        tmp.replace(path)
        return {k: len(doc.get(k, [])) for k in ("meshes", "skins", "animations", "materials")}
    finally:
        tmp.unlink(missing_ok=True)


def sample_bounds(collection, frames):
    """Bounds of actual evaluated vertices, including constraints and modifiers."""
    scene = bpy.context.scene
    original = scene.frame_current, scene.frame_subframe
    samples = {}
    try:
        for frame in frames:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
            for o in collection.objects:
                obj = o.evaluated_get(graph)
                if obj.type == "ARMATURE":
                    for b in obj.pose.bones:
                        if not all(isfinite(f) for row in b.matrix for f in row):
                            raise ValueError(f"invalid pose: {b.name} at {frame}")
                    continue
                if obj.type != "MESH":
                    continue
                verts = obj.data.vertices
                xyz = np.empty(len(verts) * 3, dtype=np.float32)
                verts.foreach_get("co", xyz)
                transform = np.asarray(obj.matrix_world)
                world = xyz.reshape(-1, 3) @ transform[:3, :3].T + transform[:3, 3]
                if not len(world) or not np.isfinite(world).all():
                    raise ValueError(f"empty or invalid mesh: {o.name} at {frame}")
                lo = np.minimum(lo, world.min(axis=0))
                hi = np.maximum(hi, world.max(axis=0))
            if not np.isfinite(lo).all():
                raise ValueError("empty collection")
            samples[str(frame)] = [lo.tolist(), hi.tolist()]
        return samples
    finally:
        scene.frame_set(original[0], subframe=original[1])
