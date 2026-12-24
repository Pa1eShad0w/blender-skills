"""Optional procedural cel finishes. Preserve the physical export branch."""

from .surface import _node, rgba, PROFILE


def _ramp(tree, name, stops, x, y):
    ramp = _node(tree, "ShaderNodeValToRGB", name, x, y)
    r = ramp.color_ramp
    r.interpolation = "EASE"
    r.elements.remove(r.elements[1])
    for i, (t, color) in enumerate(stops):
        e = r.elements.new(t) if i else r.elements[0]
        e.position, e.color = t, rgba(color)
    return ramp


def _socket(mat):
    if mat.get("bp_profile") != PROFILE:
        raise ValueError("expected hybrid material")
    return mat.node_tree.nodes["Cel"].inputs["Base"]


def pigment(mat, *, strength=0.32, scale=31.0, grain=(1.0, 1.0, 1.0)):
    """Object-locked scumble and value breakup, no texture files or per-frame randomness."""
    base = _socket(mat)
    if not 0 <= strength <= 1 or scale <= 0:
        raise ValueError("invalid scumble parameters")
    tree = mat.node_tree
    if "Pigment" in tree.nodes:
        raise ValueError("pigment already present")
    link = tree.links.new
    coord = _node(tree, "ShaderNodeTexCoord", "Grain coordinates", -1920, 1120)
    stretch = _node(tree, "ShaderNodeVectorMath", "Brush aspect", -1670, 1120)
    stretch.operation = "MULTIPLY"
    stretch.inputs[1].default_value = grain
    link(coord.outputs["Generated"], stretch.inputs[0])
    n = _node(tree, "ShaderNodeTexNoise", "Pigment noise", -1440, 1120)
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = 3.4
    n.inputs["Roughness"].default_value = 0.69
    n.inputs["Distortion"].default_value = 0.31
    link(stretch.outputs[0], n.inputs[0])
    ramp = _ramp(
        tree,
        "Wash",
        [(0.23, (0.54, 0.45, 0.43)), (0.49, (1.0, 1.0, 1.0)), (0.84, (1.38, 1.32, 1.24))],
        -1190,
        1120,
    )
    link(n.outputs[0], ramp.inputs[0])
    mix = _node(tree, "ShaderNodeMixRGB", "Pigment", -845, 1100)
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = strength
    if base.links:
        link(base.links[0].from_socket, mix.inputs[1])
    else:
        mix.inputs[1].default_value = base.default_value
    link(ramp.outputs[0], mix.inputs[2])
    link(mix.outputs[0], base)
    return mat


def blush(mat, center, spread, *, tone="DF7851", strength=0.45, index=0):
    """A soft ellipsoidal tint at a normalized Generated-coordinate landmark."""
    base = _socket(mat)
    if not 0 <= strength <= 1 or len(spread) != 3 or min(spread) <= 0:
        raise ValueError("bad tint radius or strength")
    tree = mat.node_tree
    link = tree.links.new

    def add(kind, name, x):
        return _node(tree, kind, name + "." + str(index), x, 1660 + index * 410)

    coords = add("ShaderNodeTexCoord", "Base cage", -1930)
    offset = add("ShaderNodeVectorMath", "Landmark", -1690)
    offset.operation = "SUBTRACT"
    offset.inputs[1].default_value = center
    link(coords.outputs["Generated"], offset.inputs[0])
    size = add("ShaderNodeVectorMath", "Radius", -1450)
    size.operation = "DIVIDE"
    link(offset.outputs[0], size.inputs[0])
    size.inputs[1].default_value = spread
    dist = add("ShaderNodeVectorMath", "Falloff", -1220)
    dist.operation = "LENGTH"
    link(size.outputs[0], dist.inputs[0])
    falloff = add("ShaderNodeMapRange", "Soft edge", -1000)
    falloff.interpolation_type = "SMOOTHSTEP"
    link(dist.outputs["Value"], falloff.inputs[0])
    falloff.inputs[3].default_value = strength
    falloff.inputs[4].default_value = 0.0
    mix = add("ShaderNodeMixRGB", "Spot tint", -780)
    link(falloff.outputs[0], mix.inputs[0])
    if base.links:
        link(base.links[0].from_socket, mix.inputs[1])
    else:
        mix.inputs[1].default_value = base.default_value
    mix.inputs[2].default_value = rgba(tone)
    link(mix.outputs[0], base)
    return mat


def iridescent_film(mat, *, opacity=0.52):
    """Stylized RGB bands over a transparent core. glTF fallback uses alpha blending."""
    _socket(mat)
    if not 0 < opacity < 1:
        raise ValueError("expected partial opacity")
    tree = mat.node_tree
    link = tree.links.new

    def add(kind, name, x, y):
        return _node(tree, kind, name, x, y)

    coords = add("ShaderNodeTexCoord", "Film position", -1600, 1460)
    xyz = add("ShaderNodeSeparateXYZ", "Height", -1390, 1460)
    link(coords.outputs["Generated"], xyz.inputs[0])
    wave = add("ShaderNodeMath", "Arc", -1170, 1510)
    wave.operation = "MULTIPLY"
    wave.inputs[1].default_value = 7.0
    link(xyz.outputs[0], wave.inputs[0])
    phase = add("ShaderNodeMath", "Phase", -941, 1510)
    phase.operation = "SINE"
    link(wave.outputs[0], phase.inputs[0])
    band = add("ShaderNodeMath", "Film thickness", -712, 1460)
    band.operation = "MULTIPLY_ADD"
    link(phase.outputs[0], band.inputs[0])
    band.inputs[1].default_value = -0.109
    link(xyz.outputs[2], band.inputs[2])
    color = _ramp(
        tree,
        "Iridescence",
        [
            (0.0, "F4E5FC"),
            (0.15, "9AADCF"),
            (0.31, "B4CBDE"),
            (0.36, "B7F4D5"),
            (0.48, "F4F9C8"),
            (0.59, "FFDDDE"),
            (0.68, "D8DCF9"),
            (0.8, "C8EBFD"),
            (1.0, "FFFCE4"),
        ],
        -515,
        1560,
    )
    link(band.outputs[0], color.inputs[0])
    layer = add("ShaderNodeLayerWeight", "Film Fresnel", -419, 1180)
    power = add("ShaderNodeMath", "White rim", -173, 1180)
    power.operation = "POWER"
    power.inputs[1].default_value = 4.5
    link(layer.outputs["Facing"], power.inputs[0])
    edge = add("ShaderNodeMixRGB", "Pearl", 8, 1530)
    edge.inputs[2].default_value = (2.0, 1.97, 1.97, 1.0)
    link(power.outputs[0], edge.inputs[0])
    link(color.outputs[0], edge.inputs[1])
    emission = add("ShaderNodeEmission", "Film", 231, 1520)
    link(edge.outputs[0], emission.inputs[0])
    transparency = add("ShaderNodeBsdfTransparent", "Transmittance", 207, 1220)
    factor = add("ShaderNodeMath", "Opacity", 63, 1110)
    factor.operation = "ADD"
    factor.inputs[1].default_value = opacity
    factor.use_clamp = True
    link(power.outputs[0], factor.inputs[0])
    mask = add("ShaderNodeMath", "Camera surface only", 317, 1060)
    mask.operation = "MULTIPLY"
    link(tree.nodes["Camera only"].outputs["Is Camera Ray"], mask.inputs[0])
    link(factor.outputs[0], mask.inputs[1])
    front = add("ShaderNodeMath", "Ignore back layer", 548, 1070)
    front.operation = "SUBTRACT"
    link(mask.outputs[0], front.inputs[0])
    link(tree.nodes["Surface normal"].outputs["Backfacing"], front.inputs[1])
    front.use_clamp = True
    mix = add("ShaderNodeMixShader", "Thin film", 787, 1360)
    link(front.outputs[0], mix.inputs[0])
    link(transparency.outputs[0], mix.inputs[1])
    link(emission.outputs[0], mix.inputs[2])
    link(mix.outputs[0], tree.nodes["Output"].inputs["Surface"])
    mat.surface_render_method = "BLENDED"
    mat.node_tree.nodes["PBR"].inputs["Alpha"].default_value = opacity
    mat["bp_finish"] = "soap"
    return mat
