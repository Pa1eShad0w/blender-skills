"""Compact the repository's single-rig, flat-colour PBR export in a fresh Blender.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  -P tools/compact.py -- --out build --asset sleepy

Operate on a fresh temporary GLB. Joining Blender meshes before export could
change triangulation, split normals, tangents, transforms and skin bindings.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import struct
import sys

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from blender_primitives import asset, exchange, surface


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_source(collection):
    """Validate Blender features the intermediate GLB might otherwise flatten silently."""
    require(not collection.children, "nested asset collections are unsupported")
    objects = list(collection.objects)
    rigs = [o for o in objects if o.type == "ARMATURE"]
    require(len(rigs) == 1, "expected one armature")
    rig = rigs[0]
    require(
        rig.animation_data and rig.animation_data.action and not rig.animation_data.nla_tracks,
        "expected a single active action without NLA",
    )
    scene = bpy.context.scene
    require(
        tuple(rig.animation_data.action.frame_range) == (scene.frame_start, scene.frame_end),
        "scene range must cover exactly one complete action",
    )
    require(
        rig.parent is None
        and not rig.constraints
        and rig.data.pose_position == "POSE"
        and np.array_equal(rig.matrix_world, np.eye(4)),
        "armature must be a stationary root",
    )
    parts = {}
    for obj in objects:
        if obj == rig:
            continue
        name = obj.name
        require(
            obj.type == "MESH" and obj.get("bp_part") and obj["bp_part"] not in parts,
            f"{name}: missing or duplicate tagged mesh",
        )
        require(
            len(obj.modifiers) == 1 and obj.modifiers[0].type == "ARMATURE",
            f"{name}: expected one Armature modifier and no other modifiers",
        )
        mod = obj.modifiers[0]
        require(
            mod.object == rig
            and mod.show_viewport
            and mod.show_render
            and mod.use_vertex_groups
            and not (
                mod.use_deform_preserve_volume
                or mod.use_bone_envelopes
                or mod.vertex_group
                or mod.use_multi_modifier
            ),
            f"{name}: expected linear vertex-group skinning",
        )
        mesh = obj.data
        require(
            obj.parent == rig
            and obj.parent_type == "OBJECT"
            and not obj.constraints
            and not obj.animation_data
            and not mesh.animation_data
            and not mesh.shape_keys
            and mesh.users == 1
            and np.array_equal(obj.matrix_world, np.eye(4)),
            f"{name}: expected identity bind, no instancing, mesh animation or shape keys",
        )
        require(
            len(mesh.uv_layers) == 1 and mesh.uv_layers.active.active_render,
            f"{name}: expected one render UV map",
        )
        colours = tuple(layer.name for layer in mesh.color_attributes)
        require(colours in ((), ("Patina",)), f"{name}: unsupported colour layers")
        for slot in obj.material_slots:
            mat = slot.material
            require(
                slot.link == "DATA"
                and mat
                and mat.get("bp_profile") == surface.PROFILE
                and mat.node_tree
                and not mat.animation_data
                and not mat.node_tree.animation_data,
                f"{name}: expected a static BP.Hybrid PBR material",
            )
            pbr = mat.node_tree.nodes.get("PBR")
            require(pbr and pbr.type == "BSDF_PRINCIPLED", f"{mat.name}: missing PBR output")
            links = [i for i in pbr.inputs if i.is_linked]
            if links or colours:
                require(
                    len(links) == 1
                    and links[0].name == "Base Color"
                    and colours
                    and links[0].links[0].from_node.type == "VERTEX_COLOR"
                    and links[0].links[0].from_node.layer_name == "Patina",
                    f"{mat.name}: only constant factors or Patina vertex colours are supported",
                )
        parts[obj["bp_part"]] = bool(colours)
    require(len(parts) > 1, "expected multiple skinned parts")
    audit = asset.audit(collection)
    require(audit["ok"], f"invalid source asset: {audit['errors'][:2]}")
    require(audit["counts"]["max_influences"] <= 4, "at most four bone weights per vertex")
    return audit["counts"], parts


TYPES = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
BASE = {"POSITION": 3, "NORMAL": 3, "TEXCOORD_0": 2, "TANGENT": 4, "JOINTS_0": 4, "WEIGHTS_0": 4}


class Export:
    """Reader for the uncompressed, tightly packed accessors from exchange.export_glb."""

    def __init__(self, path):
        self.doc = exchange.inspect_glb(path)
        raw = path.read_bytes()
        start = 20 + struct.unpack_from("<I", raw, 12)[0]
        length, tag = struct.unpack_from("<I4s", raw, start)
        require(
            tag == b"BIN\0"
            and start + 8 + length == len(raw)
            and len(self.doc["buffers"]) == 1
            and "uri" not in self.doc["buffers"][0],
            "expected one embedded binary buffer",
        )
        self.data = memoryview(raw)[start + 8 :]

    def read(self, index):
        a = self.doc["accessors"][index]
        v = self.doc["bufferViews"][a["bufferView"]]
        require(
            a["componentType"] in TYPES
            and a["type"] in WIDTH
            and not a.get("normalized")
            and "sparse" not in a
            and "byteStride" not in v
            and v["buffer"] == 0,
            f"unsupported source accessor {index}",
        )
        offset = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        width = WIDTH[a["type"]]
        values = np.frombuffer(self.data, TYPES[a["componentType"]], a["count"] * width, offset)
        require(np.isfinite(values).all(), f"nonfinite source accessor {index}")
        return values.reshape(-1, width)


class Buffer:
    def __init__(self):
        self.data = bytearray()
        self.accessors, self.views = [], []

    def add(self, values, *, target=None, normalized=False, bounds=False):
        count, width = values.shape
        component = next(i for i, dtype in TYPES.items() if values.dtype == np.dtype(dtype))
        kind = next(k for k, n in WIDTH.items() if n == width)
        view = dict(buffer=0, byteLength=values.nbytes, byteOffset=len(self.data))
        if target:
            view["target"] = target
        a = dict(bufferView=len(self.views), componentType=component, count=count, type=kind)
        if bounds:
            a.update(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())
        if normalized:
            a["normalized"] = True
        self.views.append(view)
        self.accessors.append(a)
        self.data.extend(values.tobytes())
        self.data.extend(b"\0" * (-len(self.data) % 4))
        return len(self.accessors) - 1

    def save(self, doc, path):
        doc.update(
            buffers=[dict(byteLength=len(self.data))], accessors=self.accessors, bufferViews=self.views
        )
        encoded = json.dumps(doc, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        encoded += b" " * (-len(encoded) % 4)
        with path.open("xb") as f:
            f.write(
                struct.pack(
                    "<4sIII4s", b"glTF", 2, 28 + len(encoded) + len(self.data), len(encoded), b"JSON"
                )
            )
            f.write(encoded)
            f.write(struct.pack("<I4s", len(self.data), b"BIN\0"))
            f.write(self.data)


def material_key(m):
    """Move only RGB into linear COLOR_0. Preserve alpha and all PBR parameters."""
    require(
        set(m)
        <= {
            "name",
            "extras",
            "pbrMetallicRoughness",
            "emissiveFactor",
            "extensions",
            "alphaMode",
            "doubleSided",
        }
        and m.get("alphaMode", "OPAQUE") in ("BLEND", "OPAQUE")
        and set(m.get("extensions", {})) <= {"KHR_materials_emissive_strength"},
        f"unsupported material: {m.get('name')}",
    )
    pbr = dict(m["pbrMetallicRoughness"])
    require(
        set(pbr) <= {"baseColorFactor", "metallicFactor", "roughnessFactor"},
        "only untextured PBR colours are supported",
    )
    r, g, b, alpha = pbr.get("baseColorFactor", [1, 1, 1, 1])
    pbr["baseColorFactor"] = [1, 1, 1, alpha]
    key = {k: v for k, v in m.items() if k not in ("name", "extras")}
    key["pbrMetallicRoughness"] = pbr
    return json.dumps(key, sort_keys=True, allow_nan=False), np.asarray([r, g, b], dtype=np.float32)


def groups(src, nodes, joints):
    doc = src.doc
    result, materials = {}, {}
    transparent = 0
    for node in nodes:
        mesh = doc["meshes"][node["mesh"]]
        require(set(mesh) <= {"name", "primitives", "extras"}, "morph targets or mesh extensions")
        for p in mesh["primitives"]:
            require(
                set(p) <= {"indices", "material", "attributes", "mode"} and p.get("mode", 4) == 4,
                "expected indexed triangles without morphs or extensions",
            )
            mat = doc["materials"][p["material"]]
            if mat.get("alphaMode") == "BLEND":
                transparent += 1
                require(
                    transparent == 1 and mat.get("extras", {}).get("bp_finish") == "soap",
                    "only one separate translucent soap primitive is supported",
                )
            key, rgb = material_key(mat)
            slot = materials.setdefault(key, len(materials))
            attrs = {k: src.read(i) for k, i in p["attributes"].items()}
            require(set(attrs) - {"COLOR_0"} == set(BASE), "unexpected vertex attribute layout")
            n = len(attrs["POSITION"])
            for k, size in BASE.items():
                kind = np.uint8 if k == "JOINTS_0" else np.float32
                require(attrs[k].shape == (n, size) and attrs[k].dtype == kind, f"unsupported {k} type")
            require(attrs["JOINTS_0"].max() < joints, "invalid joint index")
            colours = np.broadcast_to(rgb, (n, 3))
            if "COLOR_0" in attrs:
                layer = attrs["COLOR_0"]
                require(layer.shape == (n, 3) and layer.dtype == np.float32, "expected RGB float colours")
                colours = layer * colours
            require(colours.min() >= 0 and colours.max() <= 1, "linear vertex colours out of range")
            attrs["COLOR_0"] = colours
            weights = attrs["WEIGHTS_0"]
            require(
                weights.min() >= 0 and np.allclose(weights.sum(axis=1), 1, atol=1e-6, rtol=0),
                "invalid skin weights",
            )
            # A single bone with weight 1 has an exact representation in
            # normalized bytes. Keep every blended vertex at full precision.
            rigid = bool(((weights == 0) | (weights == 1)).all())
            if rigid:
                attrs["WEIGHTS_0"] = (weights * 255).astype(np.uint8)
            indices = src.read(p["indices"])
            require(
                indices.dtype.kind == "u"
                and indices.shape[1] == 1
                and not len(indices) % 3
                and indices.max() < n,
                "invalid triangle indices",
            )
            result.setdefault((slot, rigid), []).append((attrs, indices))
    out = [dict(json.loads(k), name=f"PBR.{i:02d}") for k, i in materials.items()]
    return out, result


def combine(buffer, batches):
    primitives = []
    for (slot, rigid), parts in batches.items():
        vertices = {}
        for k in (*BASE, "COLOR_0"):
            data = np.concatenate([attrs[k] for attrs, _ in parts])
            vertices[k] = buffer.add(
                data, target=34962, bounds=k == "POSITION", normalized=rigid and k == "WEIGHTS_0"
            )
        offset, indices = 0, []
        for attrs, idx in parts:
            indices.append(idx.astype(np.uint32) + offset)
            offset += len(attrs["POSITION"])
        elements = np.concatenate(indices)
        if offset <= 65535:
            elements = elements.astype(np.uint16)
        accessor = buffer.add(elements, target=34963)
        primitives.append(dict(attributes=vertices, indices=accessor, material=slot))
    return primitives


def compact(src, output, name, counts, parts):
    doc = src.doc
    require(
        len(doc["scenes"]) == len(doc["skins"]) == len(doc["animations"]) == 1
        and not doc.get("extensions")
        and not doc.get("extensionsRequired")
        and set(doc.get("extensionsUsed", [])) <= {"KHR_materials_emissive_strength"}
        and not any(doc.get(k) for k in ("cameras", "images", "textures", "samplers")),
        "only single-scene, single-skin, single-action untextured assets are supported",
    )
    skin, clip, scene = doc["skins"][0], doc["animations"][0], doc["scenes"][0]
    nj = len(skin["joints"])
    require(
        nj == counts["bones"] and 0 < nj <= 255 and sorted(skin["joints"]) == list(range(nj)),
        "expected all joint nodes first, no extra transform nodes",
    )
    joints, meshes = doc["nodes"][:nj], doc["nodes"][nj:]
    require(
        len(meshes) == len(doc["meshes"]) == counts["meshes"]
        and sorted(m["mesh"] for m in meshes) == list(range(len(meshes))),
        "lost or instanced parts",
    )
    require(
        all(set(m) <= {"extras", "mesh", "name", "skin"} and m.get("skin") == 0 for m in meshes)
        and all("mesh" not in b and all(i < nj for i in b.get("children", [])) for b in joints)
        and sorted(i for i in scene["nodes"] if i >= nj) == list(range(nj, len(doc["nodes"]))),
        "expected root-level skinned meshes with identity transforms",
    )
    require(
        {n.get("extras", {}).get("bp_part") for n in meshes} == set(parts),
        "part tags were lost during export",
    )
    for n in meshes:
        coloured = parts[n["extras"]["bp_part"]]
        require(
            all(("COLOR_0" in p["attributes"]) == coloured for p in doc["meshes"][n["mesh"]]["primitives"]),
            f"{n['name']}: exported vertex colours do not match the source",
        )
    require(
        all(
            c["target"]["node"] < nj and c["target"]["path"] in ("translation", "rotation", "scale")
            for c in clip["channels"]
        ),
        "animation may target only bones",
    )
    materials, batches = groups(src, meshes, nj)
    buffer = Buffer()
    primitives = combine(buffer, batches)
    triangles = sum(buffer.accessors[p["indices"]]["count"] for p in primitives) // 3
    require(triangles == counts["triangles"], "triangle count changed")
    # Joint nodes keep their indices. Copy inverse binds and animation
    # samples verbatim, including input times shared across channels.
    refs = {}

    def copy_accessor(index):
        if index not in refs:
            refs[index] = buffer.add(src.read(index), bounds="min" in doc["accessors"][index])
        return refs[index]

    skin["inverseBindMatrices"] = copy_accessor(skin["inverseBindMatrices"])
    for sampler in clip["samplers"]:
        for field in ("input", "output"):
            sampler[field] = copy_accessor(sampler[field])
    roots = [i for i in scene["nodes"] if i < nj]
    scene["nodes"] = roots + [nj]
    doc.update(
        nodes=joints + [dict(name=name, mesh=0, skin=0)],
        meshes=[dict(name=name, primitives=primitives)],
        materials=materials,
    )
    buffer.save(doc, output)
    return dict(
        meshes=1,
        materials=len(materials),
        primitives=len(primitives),
        triangles=triangles,
        bones=nj,
        vertices=sum(buffer.accessors[p["attributes"]["POSITION"]]["count"] for p in primitives),
        bytes=output.stat().st_size,
    )


def run(folder, name, force=False):
    require(
        bpy.app.background
        and not bpy.data.filepath
        and "--factory-startup" in sys.argv
        and "--disable-autoexec" in sys.argv,
        "requires a fresh background Blender with scripts disabled",
    )
    require(name.isidentifier(), "use a plain asset name from tools/build.py")
    source = folder / f"{name}.blend"
    target = folder / f"{name}.compact.glb"
    require(not target.is_symlink(), "refusing symlink target")
    if target.exists() and not force:
        raise FileExistsError(f"{target} exists. Use --force to replace only the compact export.")
    require(
        "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False),
        f"could not open {source}",
    )
    collections = [c for c in bpy.data.collections if c.get("bp_asset")]
    require(
        len(collections) == 1 and collections[0].get("bp_asset") == name.title(),
        "expected exactly one named BP asset, not a team scene",
    )
    collection = collections[0]
    counts, parts = check_source(collection)
    with TemporaryDirectory(dir=folder, prefix=".compact-") as tmp:
        fresh = Path(tmp) / "source.glb"
        exchange.export_glb(collection, fresh)
        require(not bpy.app.autoexec_fail, "driver evaluation blocked with scripts disabled")
        src = Export(fresh)
        before = dict(
            meshes=len(src.doc["meshes"]),
            materials=len(src.doc["materials"]),
            primitives=sum(len(m["primitives"]) for m in src.doc["meshes"]),
            bytes=fresh.stat().st_size,
        )
        candidate = Path(tmp) / "compact.glb"
        after = compact(src, candidate, name.title(), counts, parts)
        if target.exists() and not force:
            raise FileExistsError(target)
        candidate.replace(target)
    print("COMPACT", json.dumps(dict(source=before, compact=after, output=str(target))), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=ROOT / "build")
    cli.add_argument("--asset", default="sleepy")
    cli.add_argument("--force", action="store_true")
    args = cli.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    run(args.out.resolve(), args.asset, args.force)
