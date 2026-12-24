"""Run in a factory Blender background process; no external textures or global setup."""

from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import asset, exchange, geometry, surface, uv


def exported_uvs(path):
    """Read the actual TEXCOORD_0 values rather than relying on an attribute name."""
    doc = exchange.inspect_glb(path)
    raw = path.read_bytes()
    binary = 28 + struct.unpack_from("<I", raw, 12)[0]
    for material in doc["materials"]:
        base = material["pbrMetallicRoughness"]["baseColorTexture"]
        assert base.get("texCoord", 0) == 0
    result = set()
    for mesh in doc["meshes"]:
        for primitive in mesh["primitives"]:
            attrs = primitive["attributes"]
            assert {k for k in attrs if k.startswith("TEXCOORD_")} == {"TEXCOORD_0"}
            acc = doc["accessors"][attrs["TEXCOORD_0"]]
            assert acc["type"] == "VEC2" and acc["componentType"] == 5126
            view = doc["bufferViews"][acc["bufferView"]]
            start = binary + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
            for i in range(acc["count"]):
                u, v = struct.unpack_from("<ff", raw, start + i * view.get("byteStride", 8))
                result.add((u, 1 - v))
    return result


def rejected_layers(a, obj, path):
    """All three BP entry points must reject before a UV or export write."""

    def snapshot():
        return (
            [
                (layer.name, layer.active, layer.active_render, [tuple(x.vector) for x in layer.uv])
                for o in a.collection.objects
                if o.type == "MESH"
                for layer in o.data.uv_layers
            ],
            a.collection.get("bp_resolution"),
            a.collection.get("bp_padding_px"),
            path.read_bytes(),
            set(bpy.context.selected_objects),
            bpy.context.active_object,
        )

    before = snapshot()
    report = asset.audit(a.collection, require_skin=False)
    assert not report["ok"] and not report["atlas"]["ok"]
    assert obj.name in report["atlas"]["errors"][0] and "TEXCOORD_0" in report["atlas"]["errors"][0]
    for op in (
        lambda: a.finish(resolution=512, padding_px=12, require_skin=False),
        lambda: exchange.export_glb(a.collection, path, animation=False, overwrite=True),
    ):
        try:
            op()
        except ValueError as exc:
            assert obj.name in str(exc) and "TEXCOORD_0" in str(exc), exc
        else:
            raise AssertionError("accepted ambiguous or missing asset UVs")
        assert snapshot() == before, "rejected preflight changed state or the previous export"


def layer_preflight(folder, base):
    path = folder / "atlas.glb"
    with asset.build("UVCheck") as a:
        mat = surface.surface("UVPaint", "E6823B")
        surface.connect_maps(mat, base=base)
        a.part("first", geometry.box, (0, 0, 0), (1, 1, 1), mat=mat)
        obj = a.part("last", geometry.box, (2, 0, 0), (1, 1, 1), mat=mat)
        layers = obj.data.uv_layers
        layers[0].name = "Albedo"
        assert a.finish(require_skin=False)["ok"]
        exchange.export_glb(a.collection, path, animation=False)
        actual = exported_uvs(path)
        expected = {tuple(v.vector) for o in a.meshes for v in o.data.uv_layers.active.uv}
        assert len(expected) == len(actual) == 48
        assert all(any(abs(u - x) < 1e-6 and abs(v - y) < 1e-6 for x, y in actual) for u, v in expected)
        valid = [tuple(x.vector) for x in layers[0].uv]
        layers.new(name="Secondary", do_init=True)
        # Even two currently identical maps could diverge after packing.
        rejected_layers(a, obj, path)
        for edit, render in ((0, 0), (0, 1), (1, 0), (1, 1)):
            layers.active_index = edit
            layers[render].active_render = True
            for i, coords in enumerate(valid):
                layers[edit].uv[i].vector = coords
                layers[1 - edit].uv[i].vector = (0.25, 0.25)
            obj.data.update()
            assert uv.audit(a.meshes)["ok"], (edit, render)
            rejected_layers(a, obj, path)
            layers.active_index = 1 - edit
            assert uv.audit(obj)["degenerate"] == 12
        # The low-level atlas operation remains available for multi-layer editing.
        layers.active_index = 1
        uv.pack_atlas(a.meshes)
        assert uv.audit(a.meshes)["ok"]
        assert all(tuple(v.vector) == (0.25, 0.25) for v in layers[0].uv)
        layers.remove(layers[0])
        assert a.finish(require_skin=False)["ok"]
        layers.remove(layers[0])
        rejected_layers(a, obj, path)
        # Direct collection members are exported even if not registered as parts.
        del a.parts["last"]
        rejected_layers(a, obj, path)
    print("PASS single-map preflight, active UV semantics and textured TEXCOORD_0")


def main():
    scene = bpy.context.scene
    cube = bpy.data.objects["Cube"]
    cube.data.materials.clear()
    mat = surface.surface("Paint", "#c44748", cel=0.6)
    other = surface.surface("Metal", "#f0ae50", metallic=0.8)
    assert mat.node_tree.nodes["Cel"].node_tree == other.node_tree.nodes["Cel"].node_tree
    surface.assign(cube, mat)
    surface.assign(cube, other, [1, 3])
    assert cube.data.polygons[3].material_index == 1
    assert abs(surface.rgba("#808080")[0] - 0.21586) < 1e-4

    def output():
        return mat.node_tree.nodes["Output"].inputs[0].links[0].from_node.name

    try:
        with surface.pbr_only([mat, mat, None]):
            assert output() == "PBR"
            raise ArithmeticError
    except ArithmeticError:
        assert output() == "Hybrid"

    with TemporaryDirectory() as temp:
        path = Path(temp) / "material.glb"
        maps = {}
        for i, key in enumerate(surface.MAPS):
            image = bpy.data.images.new("test." + key, width=4, height=4)
            image.generated_color = (0.5, 0.5, 1.0 if key == "normal" else i * 0.2, 1.0)
            file = Path(temp) / (key + ".png")
            image.filepath_raw, image.file_format = str(file), "PNG"
            image.save()
            maps[key] = file
        surface.connect_maps(mat, **maps)
        n = len(mat.node_tree.nodes)
        surface.connect_maps(mat, **maps)
        assert n == len(mat.node_tree.nodes)
        for key, cs in surface.MAPS.items():
            assert mat.node_tree.nodes["Map." + key].image.colorspace_settings.name == cs
        scene.frame_set(11, subframe=0.25)
        before = set(bpy.context.selected_objects)
        exchange.export_glb(cube.users_collection[0], path, animation=False)
        doc = exchange.inspect_glb(path)
        assert scene.frame_current == 11 and scene.frame_subframe == 0.25
        assert before == set(bpy.context.selected_objects)
        assert output() == "Hybrid"
        paint = next(x for x in doc["materials"] if x["name"] == mat.name)
        pbr = paint["pbrMetallicRoughness"]
        assert pbr["metallicRoughnessTexture"]["index"] == paint["occlusionTexture"]["index"], paint
        assert "baseColorTexture" in pbr and "emissiveTexture" in paint and "normalTexture" in paint
        assert all("TANGENT" in p["attributes"] for p in doc["meshes"][0]["primitives"])
        try:
            exchange.export_glb(cube.users_collection[0], path)
        except FileExistsError:
            pass
        else:
            raise AssertionError("overwrote a previous export")
        layer_preflight(Path(temp), maps["base"])
    print("PASS material graphs, ORM/normal/emission export, tangent and state checks")


if __name__ == "__main__":
    main()
