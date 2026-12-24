"""Independently compare original GLB, compact GLB and Blender's evaluated animation.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  -P tests/test_compact.py -- --out build --asset sleepy
"""

from pathlib import Path
import argparse
import json
import struct
import sys
import time

import bpy
from mathutils.kdtree import KDTree
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


class GLB:
    """Small independent decoder for the accessor formats present in these exports."""

    def __init__(self, path):
        raw = path.read_bytes()
        magic, version, total, size, tag = struct.unpack_from("<4sIII4s", raw)
        assert (magic, version, total, tag) == (b"glTF", 2, len(raw), b"JSON")
        self.doc = json.loads(raw[20 : 20 + size])
        length, tag = struct.unpack_from("<I4s", raw, 20 + size)
        assert tag == b"BIN\0" and length + size + 28 == total
        self.data = memoryview(raw)[28 + size :]
        self.parts = [p for m in self.doc["meshes"] for p in m["primitives"]]

    def accessor(self, index):
        meta = self.doc["accessors"][index]
        view = self.doc["bufferViews"][meta["bufferView"]]
        fmt = {5121: "B", 5123: "<H", 5125: "<I", 5126: "<f"}[meta["componentType"]]
        width = {"VEC2": 2, "VEC3": 3, "VEC4": 4, "SCALAR": 1, "MAT4": 16}[meta["type"]]
        assert not any(k in view for k in ("byteStride", "extensions")) and "sparse" not in meta
        begin = view.get("byteOffset", 0) + meta.get("byteOffset", 0)
        a = np.ndarray((meta["count"], width), dtype=fmt, buffer=self.data, offset=begin)
        assert np.isfinite(a).all()
        if meta.get("normalized"):
            return a.astype(np.float32) / np.iinfo(a.dtype).max
        return a

    def corners(self, materials):
        """Sort complete oriented triangles by atlas coordinates, ignoring primitive order."""
        chunks, vertices, painted, transparent = [], 0, 0, 0
        for p in self.parts:
            assert p.get("mode", 4) == 4 and "targets" not in p
            attrs = {k: self.accessor(i) for k, i in p["attributes"].items()}
            index = self.accessor(p["indices"]).ravel()
            assert len(index) % 3 == 0
            material = dict(self.doc["materials"][p["material"]])
            name = material.pop("name", "")
            material.pop("extras", None)
            pbr = dict(material["pbrMetallicRoughness"])
            rgba = pbr.pop("baseColorFactor", [1, 1, 1, 1])
            material["pbrMetallicRoughness"] = pbr
            material["alpha"] = rgba[3]
            if material.get("alphaMode") == "BLEND":
                transparent += 1
            key = json.dumps(material, sort_keys=True)
            physical = materials.setdefault(key, len(materials))
            n = len(attrs["POSITION"])
            assert index.max() < n and set(attrs) <= {
                "POSITION",
                "NORMAL",
                "TANGENT",
                "COLOR_0",
                "TEXCOORD_0",
                "JOINTS_0",
                "WEIGHTS_0",
            }
            vertices += n
            colours = np.tile(np.asarray(rgba, dtype=np.float32), (n, 1))
            if "COLOR_0" in attrs:
                rgb = attrs["COLOR_0"]
                colours[:, : rgb.shape[1]] *= rgb
            if "Patina" in name:
                assert "COLOR_0" in attrs and np.ptp(colours[:, :3], axis=0).max() > 0.05
                painted += n
            values = np.column_stack(
                (
                    attrs["TEXCOORD_0"],
                    attrs["POSITION"],
                    attrs["NORMAL"],
                    attrs["TANGENT"],
                    colours,
                    attrs["JOINTS_0"],
                    attrs["WEIGHTS_0"],
                    np.full(n, physical, dtype=np.float32),
                )
            )
            chunks.append(values[index])
        triangles = np.vstack(chunks).reshape(-1, 3, 25)
        uv = triangles[:, :, :2].reshape(-1, 6)
        order = np.lexsort(uv.T[::-1])
        sorted_uv = uv[order]
        assert not np.any(np.all(sorted_uv[1:] == sorted_uv[:-1], axis=1)), "ambiguous UV triangles"
        return triangles[order], vertices, painted, transparent


def compare_exports(original, compact):
    a, b = GLB(original), GLB(compact)
    source, dest = a.doc, b.doc
    assert len(dest["meshes"]) == len(dest["skins"]) == len(dest["animations"]) == 1
    assert len(source["meshes"]) > 1 and len(b.parts) < len(a.parts)
    assert len(dest["materials"]) < len(source["materials"])
    assert all("COLOR_0" in p["attributes"] for p in b.parts)
    assert [n.get("skin") for n in dest["nodes"] if "mesh" in n] == [0]
    assert len(source["skins"]) == len(source["animations"]) == 1
    assert [n for n in source["nodes"] if "mesh" not in n] == [n for n in dest["nodes"] if "mesh" not in n]
    sk1, sk2 = (dict(d["skins"][0]) for d in (source, dest))
    np.testing.assert_array_equal(
        a.accessor(sk1.pop("inverseBindMatrices")), b.accessor(sk2.pop("inverseBindMatrices"))
    )
    assert sk1 == sk2
    first, second = source["animations"][0], dest["animations"][0]
    assert first["name"] == second["name"] and first["channels"] == second["channels"]
    assert len(first["samplers"]) == len(second["samplers"])
    for x, y in zip(first["samplers"], second["samplers"]):
        assert x.get("interpolation", "LINEAR") == y.get("interpolation", "LINEAR")
        for port in ("input", "output"):
            np.testing.assert_array_equal(a.accessor(x[port]), b.accessor(y[port]))
    keys = {}
    src, ns, painted, transparent = a.corners(keys)
    dst, nd, _, trans_new = b.corners(keys)
    assert ns == nd and transparent == trans_new and src.shape == dst.shape
    assert len(keys) == len(dest["materials"])
    fields = [
        ("uv", 2),
        ("position", 3),
        ("normal", 3),
        ("tangent", 4),
        ("linear_rgba", 4),
        ("joint", 4),
        ("weight", 4),
        ("material", 1),
    ]
    errors = {}
    offset = 0
    for name, width in fields:
        section = slice(offset, offset + width)
        errors[name] = float(np.max(abs(src[..., section] - dst[..., section])))
        offset += width
    assert not any(errors.values()), errors
    if original.stem == "sleepy":
        assert painted > 0 and transparent == 1
        assert {b.doc["accessors"][p["attributes"]["WEIGHTS_0"]]["componentType"] for p in b.parts} == {
            5121,
            5126,
        }
    return dict(
        meshes=[len(source["meshes"]), 1],
        primitives=[len(a.parts), len(b.parts)],
        materials=[len(source["materials"]), len(dest["materials"])],
        bytes=[original.stat().st_size, compact.stat().st_size],
        vertices=nd,
        triangles=len(src),
        bones=len(sk1["joints"]),
        channels=len(first["channels"]),
        patina_vertices=painted,
        transparent_primitives=transparent,
        max_corner_error=errors,
    )


def read_values(seq, field, width, dtype=np.float32):
    result = np.empty(len(seq) * width, dtype=dtype)
    seq.foreach_get(field, result)
    return result.reshape(len(seq), width)


def positions(parts, frame):
    bpy.context.scene.frame_set(frame)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    result = []
    for original in parts:
        obj = original.evaluated_get(depsgraph)
        assert len(obj.data.vertices) == len(original.data.vertices)
        coords = read_values(obj.data.vertices, "co", 3)
        transform = np.asarray(obj.matrix_world)
        result.append(coords @ transform[:3, :3].T + transform[:3, 3])
    return np.concatenate(result)


def vertex_uvs(parts):
    """Retain every UV seam; return corner UVs and flattened source vertex ids."""
    coords, ids, offset = [], [], 0
    for obj in parts:
        mesh = obj.data
        coords.append(read_values(mesh.uv_layers.active.uv, "vector", 2))
        ids.append(read_values(mesh.loops, "vertex_index", 1, np.int32).ravel() + offset)
        offset += len(mesh.vertices)
    return np.vstack(coords), np.concatenate(ids)


def rejected_inputs(collection, obj):
    """Exercise rejection paths in the disposable in-memory scene before discarding it."""
    sys.path.insert(0, str(ROOT))
    from tools import compact as api

    def rejects(message):
        try:
            api.check_source(collection)
        except ValueError as exc:
            assert message in str(exc), exc
        else:
            raise AssertionError(f"accepted unsupported input: {message}")

    obj.modifiers[0].use_deform_preserve_volume = True
    rejects("linear vertex-group")
    obj.modifiers[0].use_deform_preserve_volume = False
    mod = obj.modifiers.new("Extra", "SUBSURF")
    rejects("no other modifiers")
    obj.modifiers.remove(mod)
    layer = obj.data.uv_layers.new(name="Unexpected UV")
    rejects("one render UV map")
    obj.data.uv_layers.remove(layer)
    obj.shape_key_add(name="Basis")
    rejects("shape keys")
    for key, value in (
        ("alphaMode", "MASK"),
        ("normalTexture", {"index": 0}),
        ("extensions", {"KHR_materials_volume": {}}),
    ):
        try:
            api.material_key({key: value, "pbrMetallicRoughness": {}})
        except ValueError:
            continue
        raise AssertionError(f"accepted unsupported material: {key}")


def compare_animation(source, compact):
    assert "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
    scene = bpy.context.scene
    fps = scene.render.fps, scene.render.fps_base
    frames = range(scene.frame_start, scene.frame_end + 1)
    parts = [o for o in bpy.data.collections[source.stem.title()].objects if o.type == "MESH"]
    original_uv, original_ids = vertex_uvs(parts)
    # Atlas corners identify the same surface even when several separate
    # objects occupy the same world point. Reject ambiguous source data.
    uv, first, inverse = np.unique(original_uv, axis=0, return_index=True, return_inverse=True)
    ids = original_ids[first]
    assert np.array_equal(ids[inverse.ravel()], original_ids), "different vertices share an atlas point"
    tree = KDTree(len(uv))
    for pair, index in zip(uv, ids):
        tree.insert((pair[0], pair[1], 0.0), int(index))
    tree.balance()
    reference = [positions(parts, f) for f in frames]
    assert not bpy.app.autoexec_fail, bpy.app.autoexec_fail_message
    rejected_inputs(bpy.data.collections[source.stem.title()], parts[0])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = fps
    result = bpy.ops.import_scene.gltf(filepath=str(compact), merge_vertices=False, disable_bone_shape=True)
    assert "FINISHED" in result
    meshes = [o for o in scene.objects if o.type == "MESH"]
    rigs = [o for o in scene.objects if o.type == "ARMATURE"]
    assert len(meshes) == len(rigs) == 1 and rigs[0].animation_data.action
    np.testing.assert_allclose(
        rigs[0].animation_data.action.frame_range, [frames[0], frames[-1]], rtol=0, atol=1e-4
    )
    uv, imported_ids = vertex_uvs(meshes)
    # Freeze the map once for the entire animation. Never rematch a moving vertex.
    vertices = len(meshes[0].data.vertices)
    first = np.unique(imported_ids, return_index=True)[1]
    assert len(first) == vertices
    matches = [tree.find((pair[0], pair[1], 0.0)) for pair in uv[first]]
    mapping = np.asarray([m[1] for m in matches], dtype=np.int32)
    worst_uv = float(max(m[2] for m in matches))
    assert worst_uv < 2e-6 and len(np.unique(mapping)) == len(reference[0])
    assert np.max(abs(uv - uv[first][imported_ids])) < 2e-6
    peak = rms = amplitude = 0.0
    worst_frame = frames[0]
    for f, original in zip(frames, reference):
        imported = positions(meshes, f)
        delta = imported - original[mapping]
        norm2 = np.sum(delta**2, axis=1)
        assert np.isfinite(norm2).all()
        if norm2.max() > peak:
            peak, worst_frame = float(norm2.max()), f
        rms += float(norm2.sum())
        amplitude = max(amplitude, float(np.linalg.norm(original - reference[0], axis=1).max()))
    samples = vertices * len(frames)
    result = dict(
        frames=len(frames),
        original_vertices=len(reference[0]),
        imported_vertices=vertices,
        vertex_samples=samples,
        max_position_error_m=peak**0.5,
        worst_frame=worst_frame,
        rms_position_error_m=(rms / samples) ** 0.5,
        max_motion_m=amplitude,
        max_uv_error=worst_uv,
    )
    assert amplitude > 2e-5 and peak**0.5 <= 2e-5, result
    return result


def benchmark(original, compact):
    """Time only the Blender importer, alternating files and clearing data each time."""
    timings = {"original": [], "compact": []}
    for _ in range(3):
        for key, path in (("original", original), ("compact", compact)):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            start = time.perf_counter()
            result = bpy.ops.import_scene.gltf(
                filepath=str(path), merge_vertices=False, disable_bone_shape=True
            )
            timings[key].append(time.perf_counter() - start)
            assert "FINISHED" in result
    return {k: dict(seconds=v, median_s=float(np.median(v))) for k, v in timings.items()}


if __name__ == "__main__":
    if (
        not __debug__
        or not bpy.app.background
        or bpy.data.filepath
        or "--factory-startup" not in sys.argv
        or "--disable-autoexec" not in sys.argv
    ):
        raise RuntimeError("requires a clean background process with assertions on and scripts disabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "build")
    parser.add_argument("--asset", default="sleepy")
    parser.add_argument("--benchmark", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    stem = args.out.resolve() / args.asset
    compact = stem.with_suffix(".compact.glb")
    report = compare_exports(stem.with_suffix(".glb"), compact)
    print("COMPACT_BUFFERS", json.dumps(report, allow_nan=False), flush=True)
    motion = compare_animation(stem.with_suffix(".blend"), compact)
    print("COMPACT_MOTION", json.dumps(motion, allow_nan=False), flush=True)
    if args.benchmark:
        print("COMPACT_IMPORT", json.dumps(benchmark(stem.with_suffix(".glb"), compact)), flush=True)
