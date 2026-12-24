"""The brass-to-steel paw and a leather grip. Dimensions use the sheet's pixel scale."""

from math import copysign, cos, pi, radians, sin, sqrt, tau

import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from blender_primitives import drawing, geometry as geo, surface, uv
from .common import Parts
from .ink import pt


# Lean the heavy gauntlet toward the camera below the cuff. One affine map
# preserves the sheet silhouette and keeps its sockets clear of the knee.
_WRIST_V, _LEAN = 1281, 0.30
_KNUCKLES = [(2569, 1577, -186), (2672, 1637, -278), (2750, 1623, -212)]
CLAWS = [(x, v, d - _LEAN * (v - _WRIST_V)) for x, v, d in _KNUCKLES]
BIG, GRIP = "hand.L", "hand.R"


def _mm(values):
    return tuple(x * 0.001 for x in values)


def _round(x, exponent):
    return copysign(abs(x) ** exponent, x)


def _smooth(rows, sub=3):
    """Monotone cubic interpolation avoids folding tightly spaced sections."""

    def tangent(a, b):
        return 2 * a * b / (a + b) if a * b > 0 else 0.0

    result = []
    for i, (a, b) in enumerate(zip(rows, rows[1:])):
        prev, after = rows[max(0, i - 1)], rows[min(i + 2, len(rows) - 1)]
        before = [tangent(x - u, y - x) if i else y - x for u, x, y in zip(prev, a, b)]
        beyond = [tangent(y - x, z - y) if i + 2 < len(rows) else y - x for x, y, z in zip(a, b, after)]
        for j in range(sub):
            t = j / sub
            result.append(
                tuple(
                    x + t * t * (3 - 2 * t) * (y - x) + t * (1 - t) * ((1 - t) * m - t * n)
                    for x, y, m, n in zip(a, b, before, beyond)
                )
            )
    return [*result, rows[-1]]


def _finish(p, name, fallback, stops, *, weather=False):
    """Tint the cel pass in undeformed coordinates. Keep the PBR slot exportable."""
    key = "glove." + name
    if key in p.mats:
        return key
    mat = p.mats[fallback].copy()
    mat.name = "Ink." + key
    p.mats[key] = mat
    tree = mat.node_tree
    link = tree.links.new

    def node(kind, label, x, y):
        n = tree.nodes.new("ShaderNode" + kind)
        n.label = n.name = label
        n.location = (x - 1770, y)
        return n

    co = node("TexCoord", "Unposed space", -1640, 1010).outputs["Generated"]
    xyz = node("SeparateXYZ", "Height", -1400, 1010)
    link(co, xyz.inputs[0])
    grad = node("ValToRGB", "Oxidation", -1110, 1040)
    link(xyz.outputs["Z"], grad.inputs[0])
    colors = grad.color_ramp.elements
    colors[0].color = surface.rgba(stops[0][1])
    colors[1].color = surface.rgba(stops[-1][1])
    for z, color in stops[1:-1]:
        colors.new(z).color = surface.rgba(color)
    base = grad.outputs[0]
    if weather:
        # Brushed vertically, with darker iron flecks concentrated at the edge.
        scale = node("VectorMath", "Brushing direction", -1400, 730)
        scale.operation = "MULTIPLY"
        scale.inputs[1].default_value = (1.7, 1.7, 0.46)
        link(co, scale.inputs[0])
        marks = node("TexNoise", "Tool marks", -1150, 730)
        marks.inputs["Scale"].default_value = 19
        marks.inputs["Detail"].default_value = 4.5
        marks.inputs["Roughness"].default_value = 0.59
        link(scale.outputs[0], marks.inputs[0])
        brush = node("MixRGB", "Brushed steel", -720, 1010)
        brush.blend_type = "MULTIPLY"
        brush.inputs[0].default_value = 0.39
        link(base, brush.inputs[1])
        link(marks.outputs[0], brush.inputs[2])
        corrosion = node("TexNoise", "Oxide pits", -1400, 255)
        corrosion.inputs["Scale"].default_value = 64.0
        corrosion.inputs["Detail"].default_value = 3.0
        link(co, corrosion.inputs[0])
        wash = node("TexNoise", "Stain", -1400, -205)
        wash.inputs["Scale"].default_value = 12.0
        wash.inputs["Detail"].default_value = 2.8
        link(co, wash.inputs[0])
        flecks = node("MixRGB", "Mottling", -1150, 260)
        flecks.inputs[0].default_value = 0.56
        link(corrosion.outputs[0], flecks.inputs[1])
        link(wash.outputs[0], flecks.inputs[2])
        age = node("Math", "Edge wear", -875, 490)
        age.operation = "MULTIPLY_ADD"
        age.inputs[1].default_value = -0.56
        link(xyz.outputs["Z"], age.inputs[0])
        link(flecks.outputs[0], age.inputs[2])
        coverage = node("MapRange", "Pitting", -654, 490)
        coverage.interpolation_type = "SMOOTHSTEP"
        coverage.inputs[1].default_value, coverage.inputs[2].default_value = 0.52, 0.67
        coverage.inputs[4].default_value = 0.85
        link(age.outputs[0], coverage.inputs[0])
        mix = node("MixRGB", "Iron oxide", -419, 985)
        mix.inputs[2].default_value = surface.rgba("743F2D")
        link(coverage.outputs[0], mix.inputs[0])
        link(brush.outputs[0], mix.inputs[1])
        base = mix.outputs[0]
    link(base, tree.nodes["Cel"].inputs["Base"])
    return key


def _loft(p, tag, mat, bone, profile, *, n=24, power=1.0, sub=3):
    """Horizontal profiles from bottom to top. v is measured down the sheet."""
    rings = [
        [
            pt(x + a * _round(cos(tau * j / n), power), v, d + b * _round(sin(tau * j / n), power))
            for j in range(n)
        ]
        for x, v, d, a, b in _smooth(profile, sub)
    ]
    return p("glove." + tag, geo.loft, mat, bone, rings)


def _closed(name, rings, cuts, *, walls=(), collection=None):
    """Stitch an annular section. Separate UV strips for bevels and the bore."""
    count, n = len(rings), len(rings[0])
    vertices = np.asarray(rings, dtype=float)
    # Treat the seam as two copies of the same edge while flattening the grid.
    grid = vertices[np.arange(count + 1) % count][:, np.arange(n + 1) % n]
    leaned = grid.copy()
    leaned[:, :, 1] += _LEAN * grid[:, :, 2]
    faces, coords, charts = [], [], []
    for group, (a, b) in enumerate(zip(cuts, cuts[1:])):
        xyz = leaned[a : b + 1]
        if a in walls:
            # Keep both notches in the initial cylindrical map. Flattening
            # their boundaries into straight rails stretches the side ports.
            width = np.linalg.norm(np.diff(grid[a : b + 1, :, :2], axis=1), axis=2)
            v = xyz[:, :, 2] * sqrt(1 + _LEAN**2) * np.sign(xyz[-1, 0, 2] - xyz[0, 0, 2])
        else:
            width = np.linalg.norm(np.diff(xyz, axis=1), axis=2)
            height = np.linalg.norm(np.diff(xyz, axis=0), axis=2)
            v = np.insert(height.mean(axis=1).cumsum(), 0, 0.0)[:, None]
        u = np.insert(width.mean(axis=0).cumsum(), 0, 0.0)
        seed = np.stack(np.broadcast_arrays(u, v), axis=2)
        chart = uv.relax_grid(xyz, seed, iterations=48, rigidity=0.1)
        for k in range(a, b):
            s, t = k * n, (k + 1) % count * n
            row, nxt = chart[k - a], chart[k - a + 1]
            for j in range(n):
                a1 = (j + 1) % n
                faces.append((s + j, s + a1, t + a1, t + j))
                coords.append((row[j], row[j + 1], nxt[j + 1], nxt[j]))
                charts.append(group)
    return geo.build_mesh(
        name,
        vertices.reshape(-1, 3),
        faces,
        uv_faces=coords,
        chart_ids=charts,
        smooth=True,
        collection=collection,
    )


def _band(p, obj, n, first, end, mat):
    surface.assign(obj, p.mats[mat], range(n * first, n * end))


def _curve(p, tag, mat, bone, controls, widths, *, steps=8, n=8):
    return p.line(
        "glove." + tag, mat, bone, [pt(*v) for v in controls], _mm(widths), steps=steps, segments=n
    )


def _etcher(p, obj, tag, bone):
    """Follow the actual curved face with tiny, tapered physical inlays."""
    mesh = obj.data
    bvh = BVHTree.FromPolygons([v.co for v in mesh.vertices], [f.vertices[:] for f in mesh.polygons])

    def trace(key, mat, controls, width, steps=9):
        center = drawing.bezier_points(controls, steps)
        path, radii = [], []
        for i, (x, v) in enumerate(center):
            contact = bvh.ray_cast(pt(x, v, -900), (0, 1, 0))[0]
            if contact is None:
                raise ValueError(f"{tag}.{key}: missed surface at {x}, {v}")
            rad = 0.0005 * width * (0.14 + 0.86 * sin(pi * i / (len(center) - 1)))
            path.append((contact.x, contact.y - rad * 0.2, contact.z))
            radii.append(rad)
        return p.sweep("glove." + tag + "." + key, mat, bone, path, radii, n=6)

    return trace


def _interpolate(rows, x):
    """Cubic Hermite interpolation of a meridian, clamped at the outline."""
    for i, ((a, y), (b, z)) in enumerate(zip(rows, rows[1:])):
        if x <= b:
            prev, after = rows[max(i - 1, 0)], rows[min(i + 2, len(rows) - 1)]
            m0 = (z - prev[1]) / (b - prev[0]) if i else 0.0
            m1 = (after[1] - y) / (after[0] - a) if i < len(rows) - 2 else 0.0
            s = max(0.0, (x - a) / (b - a))
            return (
                y + s * s * (3.0 - 2.0 * s) * (z - y) + s * (1.0 - s) * (b - a) * ((1.0 - s) * m0 - s * m1)
            )
    return rows[-1][1]


def _shell(p):
    # The outer shell is a continuous solid sleeve. Its upper edge rolls over
    # a knuckle while the lower arch clears the moving central blade.
    crown = [
        (-1, 1407),
        (-0.89, 1402),
        (-0.55, 1390),
        (-0.29, 1396),
        (0.05, 1417),
        (0.36, 1435),
        (0.56, 1437),
        (0.8, 1421),
        (0.94, 1397),
        (1, 1369),
    ]
    arch = [
        (-1, 1672),
        (-0.84, 1681),
        (-0.55, 1692),
        (-0.31, 1679),
        (0.075, 1631),
        (0.45, 1685),
        (0.65, 1686),
        (0.86, 1681),
        (1, 1680),
    ]
    # Clearance for the side claws, indexed by front/back around the shell.
    ports = [
        [
            (-0.81, 1690),
            (-0.66, 1580),
            (-0.57, 1553),
            (-0.30, 1544),
            (-0.09, 1550),
            (0.035, 1565),
            (0.13, 1638),
            (0.25, 1693),
        ],
        [
            (-0.67, 1690),
            (-0.47, 1629),
            (-0.30, 1599),
            (-0.05, 1597),
            (0.16, 1598),
            (0.33, 1616),
            (0.43, 1676),
            (0.55, 1690),
        ],
    ]
    # edge fraction, edge offset, horizontal radius, depth radius
    rows = [
        (0, 0, 102, 93),
        (0, -3, 105, 97),
        (0.07, 0, 109, 101),
        (0.16, 0, 115, 108),
        (0.24, 0, 118, 113),
        (0.32, 0, 121, 116),
        (0.4, 0, 123, 119),
        (0.53, 0, 125, 121),
        (0.71, 0, 126, 121),
        (0.89, 0, 124, 118),
        (1, 3, 121, 114),
        (1, 0, 119, 112),
        (1, 0, 114, 107),
        (1, 3, 112, 105),
        (0.7, 0, 117, 112),
        (0.4, 0, 114, 110),
        (0.16, 0, 106, 99),
        (0, -4, 96, 88),
        (0, -1, 98, 90),
    ]
    n = 64
    sections = [[] for _ in rows]
    for j in range(n):
        angle = tau * j / n - pi
        u, f = sin(angle), cos(angle)
        back = max(0.0, -f) ** 2
        top = (1 - back) * _interpolate(crown, u) + back * (1360 - 18 * u)
        end = (1 - back) * _interpolate(arch, u) + back * (1640 + 15 * u)
        end = min(end, _interpolate(ports[int(u > 0)], f))
        for ring, (t, offset, rx, ry) in zip(sections, rows):
            ring.append(pt(2666 - 4 * t + rx * u, end + t * (top - end) + offset, -215 - ry * f))
    mat = _finish(
        p,
        "Guard",
        "metal:ADA897",
        [
            (0, "DEC393"),
            (0.12, "D0B384"),
            (0.26, "C4AF8D"),
            (0.39, "B6B0A4"),
            (0.56, "AAB7BC"),
            (0.84, "A9BBC0"),
            (1, "C0D1C9"),
        ],
        weather=True,
    )
    obj = p("glove.guard", _closed, mat, BIG, sections, [0, 1, 11, 13, 17, 19], walls=(1, 13))
    _band(p, obj, n, 0, 1, "metal:584337")
    _band(p, obj, n, 11, 13, "metal:635344")
    _band(p, obj, n, 13, 18, "metal:514844")
    _band(p, obj, n, 18, 19, "metal:46362F")
    p.sweep("glove.guard.crown", "ink:42342C", BIG, sections[11][n // 4 : 3 * n // 4 + 1], 0.0014, n=8)
    etch = _etcher(p, obj, "guard", BIG)
    etch("shine", "ink:D7DECA", [(2582, 1412), (2598, 1409), (2611, 1411), (2631, 1420)], 4.8)
    etch("shine2", "ink:BFCABF", [(2616, 1421), (2613, 1432), (2613, 1444), (2616, 1454)], 2.7)
    etch("glint", "ink:CAD3BF", [(2563, 1494), (2570, 1494), (2575, 1489), (2581, 1482)], 2.5)
    etch("nick", "ink:5D5751", [(2582, 1480), (2588, 1492), (2588, 1504), (2586, 1523)], 1.0)
    etch("brow", "ink:5F5851", [(2694, 1460), (2703, 1458), (2710, 1455), (2716, 1449)], 1.15)
    etch("scar", "ink:755443", [(2560, 1583), (2565, 1606), (2575, 1621), (2585, 1636)], 1.8)
    etch("scar2", "ink:955C43", [(2592, 1602), (2595, 1617), (2591, 1627), (2599, 1636)], 2.2)
    etch("scar3", "ink:8B5C42", [(2710, 1564), (2717, 1579), (2724, 1597), (2725, 1617)], 1.6)
    etch("frown", "ink:5D4037", [(2664, 1618), (2677, 1613), (2689, 1607), (2697, 1614)], 2.0)
    return obj


def _wrist(p):
    upper = _finish(
        p,
        "Upper",
        "metal:909899",
        [(0, "72736F"), (0.66, "A4B0B0"), (0.94, "A5AFB2"), (1, "B5BFBA")],
        weather=True,
    )
    _loft(
        p,
        "body",
        upper,
        BIG,
        [
            (2661, 1605, -215, 87, 81),
            (2660, 1588, -215, 99, 89),
            (2656, 1474, -215, 105, 98),
            (2650, 1374, -215, 101, 94),
            (2646, 1324, -215, 94, 87),
            (2644, 1303, -215, 88, 82),
            (2643, 1291, -215, 74, 72),
            (2642, 1285, -215, 60, 62),
        ],
        n=40,
        power=0.72,
    )
    # Angled wrist flange and a contrasting inner gasket.
    axis = Vector((-0.18, -0.16, 1.0)).normalized()
    collar = p.turned(
        "glove.collar",
        "metal:979E9E",
        BIG,
        pt(2637, 1277, -214),
        [
            _mm(row)
            for row in [(-28, 56), (-15, 62), (-8, 63), (-5, 63), (-1, 61), (0, 59), (1, 55), (2, 54)]
        ],
        axis,
        36,
    )
    _band(p, collar, 36, 2, 5, "metal:453C37")
    _band(p, collar, 36, 5, 7, "metal:ACB6B0")
    for i, (x, v) in enumerate([(2596, 1285), (2676, 1272)]):
        p.turned(
            "glove.collar.rivet" + str(i),
            "metal:94A0A2",
            BIG,
            pt(x, v, -250),
            [_mm(row) for row in [(-6, 13), (1, 12), (4, 10)]],
            axis,
            20,
        )

    horn = _loft(
        p,
        "fang",
        "C9B58D",
        BIG,
        [
            (2741, 1454, -247, 18, 26),
            (2742, 1420, -260, 24, 34),
            (2745, 1371, -283, 25, 32),
            (2743, 1336, -282, 23, 29),
            (2739, 1311, -281, 19, 24),
            (2733, 1290, -278, 13, 17),
            (2726, 1275, -276, 8, 10),
            (2721, 1269, -274, 2, 3),
        ],
        n=24,
    )
    mark = _etcher(p, horn, "fang", BIG)
    mark("groove", "ink:715740", [(2726, 1289), (2746, 1327), (2723, 1347), (2731, 1395)], 2.6)
    mark("shine", "ink:E8D29D", [(2732, 1298), (2746, 1320), (2753, 1344), (2759, 1375)], 5.5)
    mark("edge", "ink:E6D5A6", [(2722, 1366), (2723, 1387), (2731, 1393), (2736, 1406)], 2.5)
    tooth = _loft(
        p,
        "tooth",
        "metal:373639",
        BIG,
        [
            (2679, 1423, -296, 21, 22),
            (2680, 1413, -300, 18, 19),
            (2684, 1364, -305, 7, 10),
            (2681, 1357, -306, 2, 3),
        ],
        n=10,
        power=1.35,
    )
    etch = _etcher(p, tooth, "tooth", BIG)
    etch("light", "ink:D4D6BB", [(2685, 1367), (2688, 1369), (2689, 1372), (2690, 1378)], 3.4)
    etch("dark", "ink:19191B", [(2684, 1365), (2679, 1380), (2674, 1394), (2668, 1409)], 5.7)


def _eye(p, i, center, yaw):
    tag = "socket" + str(i)
    axis = Vector((sin(yaw), -cos(yaw), 0))
    side = Vector((cos(yaw), sin(yaw), 0))
    up = Vector((0, 0, 1))
    base = Vector(pt(*center))

    def local(x, z, h):
        return base + (axis * h + side * x + up * z) * 0.001

    n = 40
    profile = [
        (-44, 42),
        (-39, 46),
        (-16, 49),
        (-7, 49),
        (-2, 47),
        (0, 43),
        (0, 32),
        (-3, 29),
        (-9, 28),
        (-44, 28),
    ]
    rings = [[local(r * cos(tau * j / n), r * sin(tau * j / n), h) for j in range(n)] for h, r in profile]
    bezel = p("glove." + tag, _closed, "metal:9FA9AA", BIG, rings, [0, 5, 7, 9, 10])
    _band(p, bezel, n, 0, 2, "metal:817E79")
    _band(p, bezel, n, 2, 3, "metal:69645F")
    _band(p, bezel, n, 7, 10, "metal:433335")
    p.turned(
        "glove." + tag + ".cup",
        "metal:3B2929",
        BIG,
        base,
        [_mm(row) for row in [(-45, 28.2), (-11, 28.2), (-8, 26)]],
        axis,
        32,
    )
    lens = p.turned(
        "glove." + tag + ".lens",
        "glow:C34B17",
        BIG,
        base,
        [_mm(row) for row in [(-10, 19), (-7, 21), (-3, 19), (0, 15), (2, 10), (3, 6)]],
        axis,
        32,
    )
    _band(p, lens, 32, 2, 3, "glow:F36B13")
    surface.assign(lens, p.mats["glow:FA8624"], range(3 * 32, len(lens.data.polygons)))
    p.oval("glove." + tag + ".spark", "glow:FFC65F", BIG, local(-5, 2, 4), _mm((3.7, 2.7, 4.5)), 12)
    p.line(
        "glove." + tag + ".shine",
        "ink:DFE6CB",
        BIG,
        [local(-34, 9, 0.8), local(-33, 25, 0.8), local(-20, 33, 0.8), local(-7, 37, 0.8)],
        _mm((0.8, 1.2)),
        steps=10,
        segments=6,
    )
    path = [local(-35, 8, 1.0), local(-34, 23, 1.0), local(-22, 34, 1.0), local(-8, 37, 1.0)]
    p.sweep(
        "glove." + tag + ".shine.inner",
        "ink:D3E2D7",
        BIG,
        drawing.bezier_points(path, 8),
        _mm((0.3, 1.4, 2.1, 2.6, 2.8, 2.1, 1.6, 1.0, 0.3)),
        n=8,
    )


def _lamps(p):
    _eye(p, 0, (2648, 1539, -364), -0.12)
    _eye(p, 1, (2793, 1514, -268), 1.08)
    drip = _loft(
        p,
        "drip",
        "glow:EE6F26",
        BIG,
        [
            (2656, 1615, -365, 0.7, 1.0),
            (2656, 1608, -365, 2.4, 2.9),
            (2655, 1589, -366, 3.5, 4.2),
            (2652, 1571, -368, 5.5, 5.8),
            (2652, 1558, -368, 5.7, 5.7),
            (2651, 1554, -365, 2.2, 2.3),
        ],
        n=12,
    )
    _etcher(p, drip, "drip", BIG)(
        "shine", "glow:F7A23A", [(2649, 1558), (2647, 1567), (2649, 1576), (2651, 1582)], 1.9
    )
    _loft(
        p,
        "drip.side",
        "glow:E86724",
        BIG,
        [
            (2778, 1600, -260, 0.7, 1.0),
            (2781, 1575, -272, 2.5, 3.7),
            (2794, 1558, -279, 4.2, 5.0),
            (2799, 1546, -281, 4.6, 6.4),
            (2796, 1536, -282, 6, 7.0),
            (2790, 1531, -276, 4.0, 5.0),
            (2788, 1528, -271, 3.4, 3.8),
        ],
        n=12,
    )
    _curve(
        p,
        "drip.trace",
        "ink:B46239",
        BIG,
        [(2665, 1582, -351), (2668, 1591, -333), (2669, 1607, -330), (2669, 1617, -326)],
        [2.7, 0.7],
    )
    for i, (x, v, d, a) in enumerate([(2574, 1429, -299, -0.65), (2756, 1442, -291, 0.89)]):
        axis = Vector((sin(a), -cos(a), 0))
        pivot = Vector(pt(x, v, d))
        p.turned(
            "glove.rivet" + str(i),
            "metal:625B53",
            BIG,
            pivot,
            [_mm(row) for row in [(-18, 10), (-4, 11), (-1, 10), (0, 8)]],
            axis,
            18,
        )
        along = Vector((cos(a), sin(a), -0.52)) * 0.0078
        p.rod("glove.slot" + str(i), "ink:3A2F2D", BIG, pivot - along, pivot + along, 0.00085, 6)


def _blades(p):
    # Each blade curves in both plan and elevation, seated on an independent knuckle.
    blades = [
        [
            (2553, 1749, -225, 2, 3),
            (2546, 1741, -222, 9, 11),
            (2535, 1720, -209, 21, 25),
            (2530, 1692, -192, 29, 34),
            (2533, 1664, -179, 31, 35),
            (2543, 1629, -178, 31, 35),
            (2559, 1600, -182, 29, 32),
            (2569, 1574, -186, 18, 22),
        ],
        [
            (2626, 1781, -327, 2, 3),
            (2638, 1775, -326, 13, 16),
            (2653, 1763, -323, 23, 27),
            (2668, 1741, -311, 30, 34),
            (2676, 1715, -298, 31, 36),
            (2677, 1683, -278, 32, 32),
            (2672, 1648, -267, 32, 22),
            (2672, 1615, -265, 21, 15),
        ],
        [
            (2696, 1752, -250, 3, 3),
            (2717, 1747, -248, 20, 18),
            (2734, 1738, -242, 37, 28),
            (2752, 1720, -226, 36, 32),
            (2764, 1698, -210, 30, 34),
            (2764, 1676, -204, 29, 37),
            (2756, 1644, -208, 27, 32),
            (2750, 1617, -212, 19, 24),
        ],
    ]
    accents = [
        (
            [(2528, 1633), (2514, 1673), (2512, 1690), (2533, 1729)],
            [(2549, 1641), (2538, 1673), (2539, 1687), (2554, 1725)],
            [(2520, 1679), (2529, 1686), (2535, 1688), (2546, 1693)],
        ),
        (
            [(2663, 1671), (2663, 1734), (2653, 1730), (2630, 1766)],
            [(2686, 1666), (2694, 1728), (2671, 1746), (2635, 1775)],
            [(2657, 1723), (2666, 1728), (2674, 1733), (2685, 1736)],
        ),
        (
            [(2748, 1687), (2750, 1714), (2738, 1716), (2701, 1748)],
            [(2773, 1684), (2779, 1721), (2731, 1730), (2702, 1750)],
            [(2747, 1703), (2758, 1710), (2764, 1715), (2774, 1717)],
        ),
    ]
    claw_mat = _finish(
        p, "Enamel", "A9695B", [(0, "C17662"), (0.35, "A76455"), (0.65, "874D46"), (1, "48272A")]
    )
    p.rod("glove.knuckle", "metal:453537", BIG, pt(2672, 1583, -253), pt(2672, 1631, -268), 0.032, 24)
    for i, (rows, marks) in enumerate(zip(blades, accents)):
        bone, tag = f"claw.{i}", f"talon{i}"
        part = _loft(p, tag, claw_mat, bone, rows, n=20, power=1.13)
        trace = _etcher(p, part, tag, bone)
        for j, (c, w) in enumerate(zip(("ink:D58659", "ink:623633", "ink:6A3A33"), (2.3, 2.0, 1.45))):
            trace("cut" + str(j), c, marks[j], w)
        p.oval(
            "glove." + tag + ".pivot",
            "metal:4C3A39",
            bone,
            pt(*_KNUCKLES[i]),
            _mm((28, 20 if i == 1 else 26, 26)),
            16,
        )


def _leather(p):
    cuffrows = _smooth(
        [
            (2146, 35, 39),
            (2154, 47, 50),
            (2173, 52, 55),
            (2196, 52, 57),
            (2215, 45, 50),
            (2228, 34, 35),
            (2235, 20, 20),
        ]
    )
    cuff = p.sweep(
        "glove.cuff",
        "59535E",
        GRIP,
        [pt(x, 1138 + 0.62 * (x - 2146), -56) for x, _, _ in cuffrows],
        [_mm((a, b)) for _, a, b in cuffrows],
        n=28,
        up=(0, 1, 0),
    )
    cuffline = _etcher(p, cuff, "cuff", GRIP)
    cuffline("seam", "ink:37313B", [(2170, 1178), (2207, 1179), (2226, 1142), (2209, 1127)], 2.4)
    cuffline("welt", "ink:8C7771", [(2170, 1183), (2201, 1185), (2221, 1162), (2225, 1140)], 2.0)
    # The palm has a concave contact patch fitted to the wrapped shaft. The four
    # digits wind around the same axis, so the grip holds in a side view too.
    origin = Vector(pt(2070, 1100, -50))
    axis = Vector((1, 180 / 330, 0.318)).normalized()
    top = Vector((0.0, 0.0, 1.0))
    u = (top - axis * axis.dot(top)).normalized()
    v = axis.cross(u)
    palmrows = _smooth(
        [
            (2046, 17, 10),
            (2060, 29, 23),
            (2092, 38, 37),
            (2126, 48, 43),
            (2153, 51, 41),
            (2176, 42, 30),
            (2188, 23, 17),
        ]
    )
    cage = geo.sweep_sections(
        [pt(x, 1140 + 0.05 * (x - 2046), -31 - 0.21 * (x - 2046)) for x, _, _ in palmrows],
        [_mm((a, b)) for _, a, b in palmrows],
        segments=32,
        up=(0, 1, 0),
    )
    for ring in cage:
        for point in ring:
            d = Vector(point) - origin
            # Allow for the chord of each triangle across the concave patch.
            reach = 0.0289**2 - v.dot(d) ** 2
            if reach > 0.0:
                point[:] = Vector(point) - u * max(0.0, u.dot(d) + sqrt(reach))
    palm = p("glove.palm", geo.loft, "564F58", GRIP, cage)
    _etcher(p, palm, "palm", GRIP)(
        "fold", "ink:39313B", [(2072, 1155), (2085, 1118), (2094, 1146), (2129, 1124)], 2.2
    )

    for i, x in enumerate((2021, 2050, 2079, 2108)):
        c = Vector(pt(x, 1100 - (x - 2070) * 0.318, -50 + (x - 2070) * (180 / 330)))
        angles = (-154, -133, -111, -93, -73, -54, -36, -18, 0, 17, 34, 50, 62, 71, 78, 83)
        radius = [14, 17, 18, 18, 17, 17, 17, 17, 17, 17, 17, 17, 16, 13, 8, 3]
        arc = _smooth(list(zip(angles, radius)), 2)
        path = [
            c
            + (cos(radians(a)) * u + sin(radians(a)) * v) * (0.0446 + 0.001 * max(0.0, w - 17))
            + axis * (0.04 - 0.008 * i) * max(0.0, (-a - 75) / 79) ** 1.5
            for a, w in arc
        ]
        finger = p.sweep(f"glove.finger{i}", "5B545F", GRIP, path, _mm(w for _, w in arc), n=16, up=axis)
        _band(p, finger, 16, 18, 30, "554E58")
        crest = [c + (cos(radians(a)) * u + sin(radians(a)) * v) * 0.0614 for a in (1, 8, 15, 22, 29, 36)]
        p.sweep(
            f"glove.finger{i}.glint",
            "ink:8D7C78",
            GRIP,
            crest,
            _mm((0.28, 0.7, 0.96, 0.92, 0.65, 0.2)),
            n=6,
        )

    path = drawing.bezier_points(
        [pt(*v) for v in [(2171, 1162, -96), (2165, 1116, -110), (2113, 1070, -117), (2074, 1075, -104)]],
        14,
    )
    thumb = p.sweep(
        "glove.thumb",
        "5E5861",
        GRIP,
        path,
        _mm((12, 21, 26, 27, 26, 24, 22, 20, 19, 17, 16, 15, 13, 10, 3)),
        n=20,
    )
    mark = _etcher(p, thumb, "thumb", GRIP)
    mark("sheen", "ink:958683", [(2084, 1072), (2118, 1070), (2142, 1092), (2156, 1123)], 2.2)
    mark("joint", "ink:38303A", [(2090, 1080), (2097, 1084), (2108, 1085), (2112, 1085)], 1.7)
    mark("scar", "ink:40343C", [(2149, 1119), (2153, 1116), (2157, 1114), (2161, 1113)], 1.3)
    mark("fold", "ink:39313B", [(2117, 1109), (2127, 1114), (2132, 1115), (2139, 1110)], 1.9)


def create(asset, materials):
    p = Parts(asset, materials)
    _wrist(p)
    _shell(p)
    _lamps(p)
    _blades(p)
    lean = Matrix.Identity(4)
    lean[1][2], lean[1][3] = _LEAN, -_LEAN * pt(0, _WRIST_V, 0)[2]
    for tag, obj in asset.parts.items():
        if tag.startswith("glove."):
            obj.data.transform(lean)
            obj.data.update()
    _leather(p)
