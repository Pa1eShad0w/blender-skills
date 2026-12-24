"""Shared cel/PBR shader, tangent-space texture sockets and glTF fallback.

All RGB floats are linear. A hex string is interpreted as sRGB. No bpy.ops.
"""

from contextlib import contextmanager
from math import isfinite
from pathlib import Path

import bpy

PROFILE = "BP.Hybrid.v1"
MAPS = {"base": "sRGB", "orm": "Non-Color", "normal": "Non-Color", "emission": "sRGB"}


def rgba(color):
    if isinstance(color, str):
        rgb = bytes.fromhex(color.removeprefix("#"))
        if len(rgb) != 3:
            raise ValueError("use a six-digit sRGB hex value")
        color = tuple(
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (i / 255 for i in rgb)
        )
    v = tuple(float(c) for c in color)
    if len(v) not in (3, 4) or not all(isfinite(c) and c >= 0 for c in v):
        raise ValueError("expected nonnegative finite RGB or RGBA")
    return (*v[:3], 1.0)  # v1 is explicitly opaque


def _node(tree, kind, name, x, y):
    n = tree.nodes.new(kind)
    n.name = n.label = name
    n.location = (x, y)
    return n


def _toon_group():
    for g in bpy.data.node_groups:
        if g.get("bp_profile") == PROFILE and g.bl_idname == "ShaderNodeTree":
            return g
    g = bpy.data.node_groups.new(PROFILE, "ShaderNodeTree")
    for name, kind, val in (
        ("Base", "Color", (1.0, 1.0, 1.0, 1.0)),
        ("Normal", "Vector", (0, 0, 1)),
        ("To Light", "Vector", (-0.46, -0.62, 0.68)),
        ("Shadow", "Color", (0.46, 0.53, 0.71, 1.0)),
        ("Cut", "Float", 0.18),
        ("Feather", "Float", 0.035),
        ("Rim", "Float", 0.12),
        ("AO", "Float", 1.0),
    ):
        s = g.interface.new_socket(name=name, in_out="INPUT", socket_type="NodeSocket" + kind)
        s.default_value = val
        if name in ("Cut", "Feather", "Rim", "AO"):
            s.min_value = {"Cut": -1.0, "Feather": 0.0001}.get(name, 0.0)
            s.max_value = 1.0
    g.interface.new_socket(name="Cel", in_out="OUTPUT", socket_type="NodeSocketShader")

    def create(kind, name, x, y):
        return _node(g, kind, name, x, y)

    inp = create("NodeGroupInput", "Controls", -1100, 140)
    out = create("NodeGroupOutput", "Output", 985, 100)
    link = g.links.new
    key = create("ShaderNodeVectorMath", "Unit key", -860, 390)
    key.operation = "NORMALIZE"
    link(inp.outputs["To Light"], key.inputs[0])
    dot = create("ShaderNodeVectorMath", "N dot L", -640, 390)
    dot.operation = "DOT_PRODUCT"
    link(inp.outputs["Normal"], dot.inputs[0])
    link(key.outputs[0], dot.inputs[1])
    band = create("ShaderNodeMapRange", "Band", -395, 420)
    band.interpolation_type = "SMOOTHSTEP"
    link(dot.outputs["Value"], band.inputs["Value"])
    for i, op in enumerate(("SUBTRACT", "ADD")):
        edge = create("ShaderNodeMath", op.title(), -640, 180 - i * 185)
        edge.operation = op
        link(inp.outputs["Cut"], edge.inputs[0])
        link(inp.outputs["Feather"], edge.inputs[1])
        link(edge.outputs[0], band.inputs[i + 1])
    tint = create("ShaderNodeMixRGB", "Shadow tint", -165, 325)
    link(band.outputs[0], tint.inputs[0])
    link(inp.outputs["Shadow"], tint.inputs[1])
    tint.inputs[2].default_value = (1.0, 1.0, 1.0, 1.0)
    color = create("ShaderNodeVectorMath", "Albedo", 45, 335)
    color.operation = "MULTIPLY"
    link(inp.outputs["Base"], color.inputs[0])
    link(tint.outputs[0], color.inputs[1])
    ao = create("ShaderNodeVectorMath", "Occlusion", 260, 325)
    ao.operation = "SCALE"
    link(color.outputs[0], ao.inputs[0])
    link(inp.outputs["AO"], ao.inputs["Scale"])
    # Suppress the emissive branch on secondary rays in the material graph.
    layer = create("ShaderNodeLayerWeight", "Grazing angle", -170, -95)
    link(inp.outputs["Normal"], layer.inputs["Normal"])
    power = create("ShaderNodeMath", "Narrow rim", 40, -90)
    power.operation = "POWER"
    power.inputs[1].default_value = 5.0
    link(layer.outputs["Facing"], power.inputs[0])
    gain = create("ShaderNodeMath", "Rim gain", 255, -95)
    gain.operation = "MULTIPLY"
    link(power.outputs[0], gain.inputs[0])
    link(inp.outputs["Rim"], gain.inputs[1])
    rim = create("ShaderNodeMixRGB", "Cool rim", 480, 205)
    rim.blend_type = "ADD"
    link(gain.outputs[0], rim.inputs[0])
    link(ao.outputs[0], rim.inputs[1])
    rim.inputs[2].default_value = (0.64, 0.86, 1.0, 1.0)
    emit = create("ShaderNodeEmission", "Cel color", 730, 155)
    link(rim.outputs[0], emit.inputs[0])
    link(emit.outputs[0], out.inputs[0])
    g["bp_profile"] = PROFILE
    return g


def surface(
    name,
    base,
    *,
    metallic=0.0,
    roughness=0.48,
    cel=0.48,
    rim=0.10,
    shadow=(0.46, 0.53, 0.71),
    cut=0.18,
    feather=0.035,
    key=(-0.46, -0.62, 0.68),
    emission=0.0,
):
    """Create one editable material. Reuse the result across pieces of an asset."""
    for s in metallic, roughness, cel, rim:
        if not 0 <= s <= 1:
            raise ValueError("expected metallic, roughness, cel, rim in [0,1]")
    if not (-1 <= cut <= 1 and 0.0001 <= feather <= 1 and 0 <= emission < float("inf")):
        raise ValueError("bad cut, feather or emission")
    if len(key) != 3 or not all(map(isfinite, key)) or not any(key):
        raise ValueError("key must point toward the light")
    col, tint = rgba(base), rgba(shadow)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = col
    mat.metallic, mat.roughness = metallic, roughness
    tree = mat.node_tree
    tree.nodes.clear()

    def create(kind, name, x, y):
        return _node(tree, kind, name, x, y)

    link = tree.links.new
    pbr = create("ShaderNodeBsdfPrincipled", "PBR", -30, 70)
    for slot, value in (
        ("Base Color", col),
        ("Metallic", metallic),
        ("Roughness", roughness),
        ("Emission Color", col),
        ("Emission Strength", emission),
    ):
        pbr.inputs[slot].default_value = value
    ng = create("ShaderNodeGroup", "Cel", -20, 475)
    ng.node_tree = _toon_group()
    ng.width = 225
    for slot, value in (
        ("Base", col),
        ("To Light", key),
        ("Shadow", tint),
        ("Cut", cut),
        ("Feather", feather),
        ("Rim", rim),
    ):
        ng.inputs[slot].default_value = value
    geom = create("ShaderNodeNewGeometry", "Surface normal", -355, 445)
    link(geom.outputs["Normal"], ng.inputs["Normal"])
    lp = create("ShaderNodeLightPath", "Camera only", -315, 875)
    strength = create("ShaderNodeMath", "Cel amount", 15, 820)
    strength.operation = "MULTIPLY"
    link(lp.outputs["Is Camera Ray"], strength.inputs[0])
    strength.inputs[1].default_value = cel
    mix = create("ShaderNodeMixShader", "Hybrid", 355, 355)
    link(strength.outputs[0], mix.inputs[0])
    link(pbr.outputs[0], mix.inputs[1])
    link(ng.outputs[0], mix.inputs[2])
    out = create("ShaderNodeOutputMaterial", "Output", 610, 340)
    link(mix.outputs[0], out.inputs["Surface"])
    mat["bp_profile"] = PROFILE
    return mat


def assign(obj, material, faces=None):
    """Set a slot for the whole mesh or selected polygon indices."""
    mesh = obj.data
    if faces is not None:
        faces = tuple(faces)
        if any(i < 0 or i >= len(mesh.polygons) for i in faces):
            raise IndexError("face outside mesh")
    index = mesh.materials.find(material.name)
    if index == -1:
        index = len(mesh.materials)
        mesh.materials.append(material)
    if faces is None:
        mesh.polygons.foreach_set("material_index", [index] * len(mesh.polygons))
    else:
        for i in faces:
            mesh.polygons[i].material_index = index
    return obj


def _ao_input(tree):
    name = "glTF Material Output"
    g = bpy.data.node_groups.get(name)
    if not g:
        g = bpy.data.node_groups.new(name, "ShaderNodeTree")
        g.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    n = _node(tree, "ShaderNodeGroup", name, -320, -650)
    n.node_tree = g
    return n.inputs["Occlusion"]


def connect_maps(mat, **paths):
    """Bind base, normal (+Y), orm (R/G/B) and/or emission PNGs. Maps replace values."""
    if mat.get("bp_profile") != PROFILE or set(paths) - MAPS.keys():
        raise ValueError("expected BP material and base/normal/orm/emission maps")
    files = {k: str(Path(v).resolve(strict=True)) for k, v in paths.items()}
    tree = mat.node_tree
    nodes, link = tree.nodes, tree.links.new
    pbr, ng = nodes["PBR"], nodes["Cel"]
    for k, path in files.items():
        img = bpy.data.images.load(path, check_existing=True)
        if img.colorspace_settings.name != MAPS[k]:
            if img.users:
                img = img.copy()
            img.colorspace_settings.name = MAPS[k]
        tex = nodes.get("Map." + k) or _node(
            tree, "ShaderNodeTexImage", "Map." + k, -980, 400 - list(MAPS).index(k) * 345
        )
        tex.image = img
        c = tex.outputs["Color"]
        if k == "orm":
            split = nodes.get("ORM") or _node(tree, "ShaderNodeSeparateColor", "ORM", -590, 30)
            link(c, split.inputs[0])
            if "glTF Material Output" not in nodes:
                _ao_input(tree)
            link(split.outputs[0], nodes["glTF Material Output"].inputs["Occlusion"])
            link(split.outputs[0], ng.inputs["AO"])
            link(split.outputs[1], pbr.inputs["Roughness"])
            link(split.outputs[2], pbr.inputs["Metallic"])
        elif k == "normal":
            normal = nodes.get("Tangent +Y") or _node(tree, "ShaderNodeNormalMap", "Tangent +Y", -545, -315)
            link(c, normal.inputs["Color"])
            for node in pbr, ng:
                link(normal.outputs[0], node.inputs["Normal"])
        elif k == "base":
            link(c, pbr.inputs["Base Color"])
            link(c, ng.inputs["Base"])
        else:
            link(c, pbr.inputs["Emission Color"])
            if pbr.inputs["Emission Strength"].default_value == 0:
                pbr.inputs["Emission Strength"].default_value = 1.0
    return mat


@contextmanager
def pbr_only(materials):
    """Temporarily expose the standard Principled graph to Blender's glTF exporter."""
    restore = []
    try:
        for mat in dict.fromkeys(materials):
            if mat and mat.get("bp_profile") == PROFILE:
                tree = mat.node_tree
                dest = tree.nodes["Output"].inputs["Surface"]
                pbr = tree.nodes["PBR"].outputs[0]
                # Some exporter versions follow just the first outgoing link.
                other = [edge.to_socket for edge in pbr.links if edge.to_socket != dest]
                restore.append((tree, dest, dest.links[0].from_socket if dest.links else None, pbr, other))
                for edge in list(pbr.links):
                    tree.links.remove(edge)
                tree.links.new(pbr, dest)
        yield
    finally:
        for tree, dest, src, pbr, other in reversed(restore):
            if src is not None:
                tree.links.new(src, dest)
            elif dest.links:
                tree.links.remove(dest.links[0])
            for socket in other:
                tree.links.new(pbr, socket)
