"""The Sleepy concept sheet is measured in px. All resulting geometry is in meters."""

import bpy
from blender_primitives import surface
from . import studio


def pt(x, v, d=0):
    return ((x - 2400) * 0.001, d * 0.001, (2070 - v) * 0.001)


class Paint(dict):
    """One material per finish and swatch. Material instances are shared across parts."""

    def __missing__(self, value):
        kind, _, rgb = value.rpartition(":")
        metal, rough, cel, rim, emit = {
            "": (0.02, 0.82, 0.77, 0.006, 0),
            "ink": (0.0, 0.94, 1.0, 0.0, 0.0),
            "skin": (0.0, 0.77, 0.78, 0.008, 0),
            "metal": (0.62, 0.51, 0.60, 0.026, 0),
            "glow": (0.0, 0.5, 0.0, 0.0, 1.15),
            "cloth": (0.0, 0.9, 0.78, 0.001, 0),
            "glass": (0.38, 0.29, 0.5, 0.016, 0),
        }[kind]
        shade = {"ink": (1.0, 1.0, 1.0), "skin": (0.79, 0.62, 0.55), "metal": (0.55, 0.53, 0.56)}.get(
            kind, (0.69, 0.68, 0.72)
        )
        m = surface.surface(
            "Ink." + value,
            rgb,
            metallic=metal,
            roughness=rough,
            cel=cel,
            rim=rim,
            emission=emit,
            shadow=shade,
            cut=0.11,
            feather=0.044,
            key=(-0.49, -0.48, 0.73),
        )
        m["bp_finish"] = kind
        self[value] = m
        return m


def palette():
    return Paint()


def stage(center=(2400, 1190), span=1960):
    scene = bpy.context.scene
    aim = pt(*center)
    cam = studio.stage(aim, span * 0.001, (aim[0], -8.0, aim[2] + 0.37), ground=False)
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    w = scene.world.node_tree
    bg = w.nodes["Background"]
    bg.inputs[0].default_value = (0.76, 0.73, 0.81, 1.0)
    bg.inputs[1].default_value = 0.37
    ray = w.nodes.new("ShaderNodeLightPath")
    mix = w.nodes.new("ShaderNodeMixShader")
    back = w.nodes.new("ShaderNodeBackground")
    back.inputs[0].default_value = surface.rgba("EBEBDB")
    w.links.new(ray.outputs["Is Camera Ray"], mix.inputs[0])
    w.links.new(bg.outputs[0], mix.inputs[1])
    w.links.new(back.outputs[0], mix.inputs[2])
    w.links.new(mix.outputs[0], w.nodes["World Output"].inputs[0])
    for light in cam.users_collection[0].objects:
        if light.type == "LIGHT":
            light.data.energy *= 0.56
    if center == (2440, 1185):
        _paper(cam.users_collection[0])
    return cam


def _paper(collection):
    """Warm cyclorama with only contact occlusion visible from the camera."""
    mesh = bpy.data.meshes.new("Paper")
    mesh.from_pydata(
        [(-2.0, -2.0, -0.0004), (2.0, -2.0, -0.0004), (2.0, 2.0, -0.0004), (-2.0, 2.0, -0.0004)],
        [],
        [(0, 1, 2, 3)],
    )
    ground = bpy.data.objects.new("Contact shadows", mesh)
    collection.objects.link(ground)
    mat = bpy.data.materials.new("Paper")
    mat["bp_finish"] = "ink"
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    ao = tree.nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = 0.20
    ao.samples = 12
    mix = tree.nodes.new("ShaderNodeMixRGB")
    mix.location = 250, 0
    mix.inputs[1].default_value = surface.rgba("BCB6A3")
    mix.inputs[2].default_value = surface.rgba("EBEBDB")
    tree.links.new(ao.outputs["AO"], mix.inputs[0])
    paper = tree.nodes.new("ShaderNodeEmission")
    paper.location = 500, 0
    tree.links.new(mix.outputs[0], paper.inputs["Color"])
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    out.location = 735, 0
    tree.links.new(paper.outputs[0], out.inputs["Surface"])
    mesh.materials.append(mat)
    ground.visible_diffuse = ground.visible_glossy = False


def lines(scene):
    """Separate exterior drawing from tiny glints and intentional brushwork."""
    scene.render.use_freestyle = True
    scene.render.line_thickness_mode = "RELATIVE"
    fs = scene.view_layers[0].freestyle_settings
    group = bpy.data.collections.new("Visible pen contours")
    scene.collection.children.link(group)
    for ob in list(scene.objects):
        if ob.type != "MESH" or not ob.active_material:
            continue
        if ob.active_material.get("bp_finish", "") in ("ink", "soap", "glow"):
            continue
        if sorted(ob.dimensions)[1] < 0.018:
            continue
        group.objects.link(ob)
    line = fs.linesets[0] if fs.linesets else fs.linesets.new("Sepia")
    line.select_by_collection = True
    line.collection = group
    line.select_silhouette = line.select_contour = True
    line.select_border = line.select_crease = False
    if not line.linestyle:
        line.linestyle = bpy.data.linestyles.new("Sepia")
    style = line.linestyle
    style.caps = "ROUND"
    style.color = surface.rgba("321F20")[:3]
    style.alpha = 0.83
    style.thickness = (
        2.5
        * 0.48
        / scene.camera.data.ortho_scale
        * max(1, scene.render.resolution_x / scene.render.resolution_y)
    )
    return group


def finish(mats):
    from blender_primitives import finish as fx

    for mat in mats.values():
        kind = mat.get("bp_finish")
        if kind in {"ink", "soap", "glow"}:
            continue
        fx.pigment(
            mat,
            strength=0.29 if kind == "skin" else 0.39,
            scale=24 if kind == "skin" else 18,
            grain=(1.3, 0.85, 0.72),
        )
    if "skin:E8C4A6" in mats:
        face = mats["skin:E8C4A6"]
        face.node_tree.nodes["Cel"].inputs["Feather"].default_value = 0.35
        for i, (pos, sz, tone, amount) in enumerate(
            [
                ((0.679, 0.105, 0.224), (0.181, 0.19, 0.14), "EC8565", 0.53),
                ((0.211, 0.118, 0.164), (0.141, 0.22, 0.155), "E48366", 0.49),
                ((0.57, 0.045, 0.293), (0.155, 0.21, 0.124), "7B5557", 0.63),
                ((0.22, 0.133, 0.229), (0.13, 0.23, 0.115), "9E6358", 0.4),
            ]
        ):
            fx.blush(face, pos, sz, tone=tone, strength=amount, index=i)
