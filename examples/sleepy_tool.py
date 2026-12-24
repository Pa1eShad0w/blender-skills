"""Sleepy's two-ended staff. Screen measurements define the rest pose, not a billboard."""

from math import cos, sin, tau

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from blender_primitives import drawing, geometry as geo, surface, uv
from .common import Parts
from .ink import pt


def _axis(x):
    # The grip, back of the neck and iron tail lie at depths -50, 130, 308.
    return 130 + (x - 2400) * (180 / 330 if x < 2400 else 178 / 360)


def _pow(a, exponent):
    return (1 if a >= 0 else -1) * abs(a) ** exponent


def _section(x, top, bottom, radius, n=24, exponent=0.74, rake=0.0, lift=0.0):
    mid, high = (top + bottom) * 0.5, (bottom - top) * 0.5
    result = []
    for j in range(n):
        angle = tau * j / n
        vertical = _pow(sin(angle), exponent)
        xx = x - vertical * rake
        result.append(pt(xx, mid - high * vertical, _axis(xx) + lift + radius * _pow(cos(angle), exponent)))
    return result


def _shade_scales(obj):
    """Bind a hand-coloured point attribute to both the cel and glTF base."""
    material = obj.data.materials[0].copy()
    material.name = "Ink.Dragon.Patina"
    obj.data.materials[0] = material
    layer = obj.data.color_attributes.new(name="Patina", type="FLOAT_COLOR", domain="POINT")
    top = Vector(surface.rgba("60957D")[:3])
    low = Vector(surface.rgba("365262")[:3])
    for i, v in enumerate(obj.data.vertices):
        x, _, z = v.co
        u, h = (x - 0.14) / 0.54, (z - 1.25) / 0.28
        amount = min(1.0, max(0.02, 0.55 * u + 0.83 * h - 0.12))
        wash = 1.0 + 0.027 * sin(x * 154 + z * 95) + 0.022 * cos(z * 231 - x * 72)
        layer.data[i].color = (*((low.lerp(top, amount)) * wash), 1.0)
    tree = material.node_tree
    node = tree.nodes.new("ShaderNodeVertexColor")
    node.layer_name = layer.name
    node.label = "Patina"
    node.location = (-640, 200)
    for dest, port in (("PBR", "Base Color"), ("Cel", "Base")):
        tree.links.new(node.outputs["Color"], tree.nodes[dest].inputs[port])


def _shell(name, levels, *, collection=None):
    """Keep each entire cheek paintable without a seam through the iris."""
    n = 32
    grid = np.asarray([_section(*row, n=n, exponent=0.81) for row in levels])
    ids = np.arange(len(levels) * n).reshape(-1, n)
    faces, coords, groups = [], [], []
    for side in (0, 1):
        columns = (np.arange(n // 2 + 1) + n // 4 + side * n // 2) % n
        cheek = grid[:, columns]
        edge = np.linalg.norm(np.diff(cheek, axis=1), axis=2)
        distance = np.pad(edge.cumsum(axis=1), ((0, 0), (1, 0)))
        distance -= distance[:, n // 4 : n // 4 + 1]
        axis = cheek[:, n // 4]
        length = np.linalg.norm(np.diff(axis[:, :2], axis=0), axis=1)
        u = np.broadcast_to(np.insert(length.cumsum(), 0, 0.0)[:, None], distance.shape)
        v = (1 - 2 * side) * axis[:, 2:3] - distance
        chart = uv.relax_grid(cheek, np.stack((u, v), axis=2))
        indices = ids[:, columns]
        for i in range(len(levels) - 1):
            for j in range(n // 2):
                corners = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]
                faces.append(tuple(indices[ij] for ij in corners))
                coords.append([chart[ij] for ij in corners])
                groups.append(side)
    faces.extend([ids[0, ::-1], ids[-1]])
    coords.extend([grid[0, ::-1, 1:] * (-1, 1), grid[-1, :, 1:]])
    groups.extend([2, 3])
    return geo.build_mesh(
        name,
        grid.reshape(-1, 3),
        faces,
        uv_faces=coords,
        chart_ids=groups,
        smooth=True,
        collection=collection,
    )


class _Tool:
    def __init__(self, asset, materials):
        self.parts = Parts(asset, materials)
        self.trees = {}

    def piece(self, tag, op, color, *args, **options):
        return self.parts("tool." + tag, op, color, "staff", *args, **options)

    def oval(self, tag, color, location, radii, n=16):
        return self.parts.oval(
            "tool." + tag, color, "staff", pt(*location), tuple(r * 0.001 for r in radii), n
        )

    def inlay(self, tag, color, contour, depth, radius, bevel):
        """Solid with an offset bevel along a clockwise side elevation."""
        points = [Vector(p) for p in contour]
        edge = [(p - points[i - 1]).normalized() for i, p in enumerate(points)]
        rings = []
        for offset, height in ((1, -1), (0.26, -0.85), (0, -0.54), (0, 0.54), (0.26, 0.85), (1, 1)):
            ring = []
            for i, p in enumerate(points):
                a, b = edge[i], edge[(i + 1) % len(points)]
                direction = (a + b) / max(0.6, 1.0 + a.dot(b))
                x, v = p + Vector((-direction.y, direction.x)) * bevel * offset
                ring.append(pt(x, v, depth(x, v) + radius * height))
            rings.append(ring)
        return self.piece(tag, geo.loft, color, rings)

    def depth(self, obj, x, v, side):
        key = obj.name
        if key not in self.trees:
            data = obj.data
            self.trees[key] = BVHTree.FromPolygons(
                [p.co[:] for p in data.vertices], [f.vertices[:] for f in data.polygons]
            )
        hit = self.trees[key].ray_cast(pt(x, v, side * 3000), (0, -side, 0))[0]
        if hit is None:
            raise ValueError(f"Stroke falls off {key} at {(x, v)}")
        return 1000 * hit.y

    def mark(self, obj, tag, color, controls, widths, *, side=-1, steps=8, n=6, relief=0.12):
        """A tapered 3D brush stroke laid on the target mesh before animation."""
        points = drawing.bezier_points(controls, steps)
        path, radii = [], []
        for i, (x, v) in enumerate(points):
            u = i * (len(widths) - 1) / (len(points) - 1)
            j = min(int(u), len(widths) - 2)
            width = widths[j] + (widths[j + 1] - widths[j]) * (u - j)
            path.append(pt(x, v, self.depth(obj, x, v, side) + side * relief))
            radii.append(0.0005 * width)
        suffix = ".front" if side < 0 else ".back"
        return self.piece(tag + suffix, geo.sweep, color, path, radii, segments=n)

    def wood(self):
        # Upper and lower profiles diverge as the spar broadens into the iron shoe.
        sections = [
            (2200, 1039, 1079, 18),
            (2218, 1031, 1075, 20),
            (2240, 1016, 1066, 25),
            (2325, 978, 1035, 27),
            (2400, 943, 1010, 29),
            (2480, 900, 975, 30),
            (2550, 867, 947, 31),
            (2630, 833, 917, 32),
            (2705, 808, 890, 31),
            (2720, 809, 886, 26),
        ]
        shaft = self.piece(
            "shaft", geo.loft, "69584F", [_section(*row, exponent=0.49, rake=7) for row in sections]
        )
        blade = self.inlay(
            "adze",
            "69584F",
            [
                (1805, 1099),
                (1809, 1094),
                (1839, 1081),
                (1846, 1080),
                (1852, 1087),
                (1858, 1099),
                (1876, 1115),
                (1896, 1123),
                (1912, 1125),
                (1932, 1123),
                (1960, 1115),
                (1983, 1106),
                (1992, 1105),
                (2007, 1150),
                (1992, 1160),
                (1987, 1174),
                (1988, 1191),
                (1993, 1208),
                (2001, 1220),
                (2000, 1230),
                (1983, 1233),
                (1954, 1231),
                (1927, 1226),
                (1899, 1214),
                (1879, 1202),
                (1851, 1181),
                (1832, 1162),
                (1818, 1142),
                (1806, 1119),
            ],
            lambda x, v: _axis(x),
            21,
            4.2,
        )
        for side in (-1, 1):
            self.mark(
                blade,
                "adze.groove",
                "ink:4A332F",
                [
                    (1823, 1099),
                    (1832, 1122),
                    (1866, 1150),
                    (1887, 1146),
                    (1908, 1143),
                    (1930, 1129),
                    (1957, 1120),
                ],
                [0.4, 2.9, 1.8, 0.5],
                side=side,
            )
            self.mark(
                blade,
                "adze.edge",
                "ink:9F7863",
                [(1818, 1122), (1856, 1197), (1917, 1213), (1975, 1223)],
                [0.35, 2.4, 3.8, 0.25],
                side=side,
                steps=16,
            )
            for i in range(3):
                y = 1169 + 10 * i
                self.mark(
                    blade,
                    f"adze.notch{i}",
                    "ink:473631",
                    [(1952, y), (1955, y + 4), (1966, y + 7), (1978, y + 6)],
                    [0.2, 1.25, 0.25],
                    side=side,
                    steps=5,
                )
            self.mark(
                shaft,
                "shaft.burnished",
                "ink:896F5F",
                [(2505, 895), (2540, 887), (2601, 849), (2647, 838)],
                [0.28, 3.7, 2.1, 0.28],
                side=side,
            )

        # Rolled leather grip. Round shoulders leave a dark seam at each turn.
        def grip(x):
            return pt(x, 1100 - 0.318 * (x - 2070), _axis(x))

        # Recess both core caps to avoid sharing the wrap end planes.
        self.piece("grip.core", geo.cylinder, "4E3934", grip(1997), grip(2219), 0.0268)
        turns = (1994, 2013, 2045, 2070, 2097, 2131, 2163, 2190, 2222)
        for i, (a, b) in enumerate(zip(turns, turns[1:])):
            r = 28 + (0.9 if i in (0, 7) else 0.25 * sin(i * 2))
            self.piece(
                f"grip.wrap{i}",
                geo.sweep,
                ("927D70", "897369", "857366")[i % 3],
                [grip(x) for x in (a, a + 1.8, b - 1.9, b - 0.6)],
                [r * 0.00093, r * 0.001, r * 0.001, r * 0.00093],
                segments=20,
            )
        # The counterweight has an orange inset on each cheek.
        shoe = self.inlay(
            "shoe",
            "5E4E48",
            [
                (2660, 862),
                (2761, 823),
                (2794, 811),
                (2805, 810),
                (2813, 815),
                (2819, 832),
                (2820, 849),
                (2815, 871),
                (2805, 885),
                (2794, 899),
                (2774, 916),
                (2744, 926),
                (2728, 927),
                (2709, 922),
                (2670, 905),
            ],
            lambda x, v: _axis(x),
            24,
            4.0,
        )
        for side in (-1, 1):
            tip = self.inlay(
                "shoe.amber" + (".front" if side < 0 else ".back"),
                "F58C42",
                [
                    (2723, 855),
                    (2786, 831),
                    (2799, 827),
                    (2803, 834),
                    (2796, 852),
                    (2787, 857),
                    (2769, 855),
                    (2756, 877),
                    (2747, 879),
                    (2741, 876),
                    (2734, 863),
                ],
                lambda x, v, side=side: _axis(x) + side * 24,
                2.2,
                0.85,
            )
            self.mark(
                tip,
                "shoe.edge",
                "ink:FFD080",
                [(2731, 854), (2747, 847), (2777, 837), (2798, 829)],
                [0.25, 2.8, 0.5],
                side=side,
            )
            self.mark(
                shoe,
                "shoe.score",
                "ink:44322F",
                [(2807, 823), (2812, 832), (2814, 845), (2811, 862)],
                [0.2, 1.4, 0.2],
                side=side,
            )

    def carriage(self):
        # The checkered iron key runs through the shaft and the spring mount.
        lever = self.inlay(
            "lever",
            "897F6E",
            [
                (2605, 842),
                (2642, 796),
                (2709, 775),
                (2735, 878),
                (2728, 897),
                (2743, 931),
                (2759, 969),
                (2761, 979),
                (2757, 985),
                (2727, 993),
                (2719, 990),
                (2685, 918),
                (2680, 914),
                (2663, 919),
                (2631, 923),
                (2606, 922),
            ],
            lambda x, v: _axis(x) + 37,
            19,
            3.0,
        )
        for side in (-1, 1):
            for i in range(4):
                x, y = 2726 + 4.8 * i, 929 + 13 * i
                self.mark(
                    lever,
                    f"lever.tick{i}",
                    "ink:473832",
                    [(x, y), (x + 4, y - 1.5), (x + 10, y - 3), (x + 13, y - 5)],
                    [0.5, 1.7, 1.6],
                    side=side,
                    steps=4,
                )
        # A slotted axle end and its washer are visible when viewed from behind.
        for i, (r, lo, hi, mat) in enumerate(((26, 52, 60, "5F5045"), (19, 58, 66, "metal:9F998B"))):
            rings = []
            for h, factor in ((lo, 0.92), (lo + 2, 1.0), (hi - 2, 1.0), (hi, 0.92)):
                ring = []
                for j in range(24):
                    x, v = 2678 + r * factor * cos(j * tau / 24), 860 + r * factor * sin(j * tau / 24)
                    ring.append(pt(x, v, _axis(x) + h))
                rings.append(ring)
            cap = self.piece(f"lever.axle{i}", geo.loft, mat, rings)
        self.mark(
            cap,
            "lever.slot",
            "ink:403A35",
            [(2666, 867), (2675, 862), (2681, 858), (2690, 853)],
            [2.7, 3.3, 2.7],
            side=1,
            steps=4,
        )
        self.inlay(
            "spring.frame",
            "58473D",
            [(2630, 815), (2677, 785), (2717, 784), (2734, 877), (2728, 886), (2674, 904), (2665, 898)],
            lambda x, v: _axis(x) - 29,
            13,
            4.0,
        )
        a = Vector(pt(2677, 824, _axis(2677) - 48))
        b = Vector(pt(2698, 887, _axis(2698) - 48))
        delta = b - a
        axis = delta.normalized()
        left = axis.cross(Vector((0, 1, 0))).normalized()
        front = axis.cross(left)
        self.piece("spring.spindle", geo.cylinder, "metal:74736A", a, b, 0.0205, segments=20)
        for i, t in enumerate((0.0, 1.0)):
            self.piece(
                f"spring.stop{i}",
                geo.sweep,
                "5B4A40",
                [a + delta * t + axis * u for u in (-0.005, -0.002, 0.003, 0.005)],
                [0.028, 0.031, 0.031, 0.028],
                segments=24,
            )
        coil = []
        for i in range(101):
            t = i / 100
            theta = 5 * t * tau + 0.2
            coil.append(a + delta * (0.045 + 0.91 * t) + 0.0212 * (left * cos(theta) + front * sin(theta)))
        self.piece("spring.coil", geo.sweep, "metal:969C92", coil, 0.00575, segments=8)

    def fang(self, index, start, end, width):
        a, b = Vector(start), Vector(end)
        sections = []
        for t, ratio in ((0, 0.65), (0.22, 1.0), (0.55, 0.94), (0.8, 0.70), (0.95, 0.38), (1, 0.12)):
            x, v = a.lerp(b, t)
            sections.append((pt(x, v, _axis(x) - 8), (0.001 * width * ratio, 0.00084 * width * ratio)))
        path, radii = zip(*sections)
        obj = self.piece(f"fang{index}", geo.sweep, "C16969", path, radii, segments=16, up=(1, 0, 0))
        for side in (-1, 1):
            x, y = a.lerp(b, 0.45)
            u, v = a.lerp(b, 0.84)
            self.mark(
                obj,
                f"fang{index}.glint",
                "ink:E89A77",
                [(x, y), (x + 0.33 * width, y + 4), (u + 0.4 * width, v - 8), (u + 0.29 * width, v)],
                [0.2, 2.8, 1.8, 0.3],
                side=side,
                steps=7,
            )

    def iris(self, head, side):
        # A relief lens follows the local tangent. The engraved spiral follows
        # the finished lens rather than floating on a camera-aligned plane.
        suffix = ".front" if side < 0 else ".back"
        x, y = 2744, 707
        center = self.depth(head, x, y, side)
        dx = (self.depth(head, x + 15, y, side) - self.depth(head, x - 15, y, side)) / 30.0
        dy = (self.depth(head, x, y + 15, side) - self.depth(head, x, y - 15, side)) / 30.0
        for label, color, radius, depth, lift in (
            ("bezel", "283438", 36.0, 10.0, 1.0),
            ("eye", "ink:162423", 33.5, 12.0, 6.0),
        ):
            obj = self.oval(
                label + suffix, color, (x, y, center + side * lift), (radius, depth, radius), n=32
            )
            for vert in obj.data.vertices:
                xx, _, zz = vert.co
                vert.co.y += dx * (xx - (x - 2400) * 0.001) - dy * (zz - (2070 - y) * 0.001)
            obj.data.update()
        curve = [
            (2734, 686),
            (2748, 679),
            (2766, 687),
            (2766, 704),
            (2766, 720),
            (2755, 729),
            (2743, 727),
            (2732, 725),
            (2728, 713),
            (2735, 704),
            (2741, 696),
            (2752, 699),
            (2753, 707),
            (2754, 713),
            (2749, 716),
            (2745, 713),
            (2742, 711),
            (2742, 708),
            (2745, 707),
        ]
        color = "ink:FFFBD2"
        self.mark(
            obj,
            "eye.spiral",
            color,
            curve,
            [11.7, 11.0, 9.6, 8.5, 7.4, 5.7, 3.4, 1.5],
            side=side,
            steps=7,
            n=9,
            relief=0.24,
        )
        self.oval(
            "eye.terminal" + suffix,
            color,
            (2734, 686, self.depth(obj, 2734, 686, side) + side * 0.24),
            (5.9, 5.9, 5.9),
            n=12,
        )

    def dragon(self):
        # A full, rounded wooden shell runs from the counter-hook to the snout.
        levels = [
            (2544, 776, 794, 5),
            (2547, 755, 801, 13),
            (2551, 740, 803, 18),
            (2556, 724, 797, 21),
            (2560, 714, 788, 24),
            (2570, 689, 766, 28),
            (2579, 666, 755, 35),
            (2585, 655, 754, 37),
            (2591, 648, 758, 41),
            (2599, 642, 770, 44),
            (2605, 639, 784, 47),
            (2610, 638, 797, 51),
            (2615, 637, 808, 55),
            (2620, 635, 816, 58),
            (2630, 631, 823, 63),
            (2643, 629, 825, 68),
            (2657, 628, 823, 71),
            (2670, 628, 820, 74),
            (2687, 628, 813, 75),
            (2707, 628, 805, 76),
            (2722, 625, 798, 76),
            (2734, 621, 790, 75),
            (2751, 612, 781, 72),
            (2766, 605, 770, 69),
            (2781, 600, 752, 66),
            (2799, 596, 737, 64),
            (2815, 593, 722, 61),
            (2839, 589, 703, 58),
            (2857, 588, 688, 55),
            (2878, 586, 676, 52),
            (2899, 584, 671, 49),
            (2922, 583, 666, 48),
            (2940, 581, 663, 48),
            (2947, 578, 662, 49),
            (2952, 570, 661, 50),
            (2959, 558, 660, 51),
            (2967, 551, 659, 51),
            (2978, 549, 657, 51),
            (2997, 548, 656, 51),
            (3015, 551, 653, 48),
            (3028, 555, 648, 44),
            (3041, 560, 638, 40),
            (3050, 565, 630, 34),
            (3060, 575, 620, 27),
            (3071, 587, 608, 19),
            (3076, 593, 603, 10),
            (3077, 596, 600, 4),
        ]
        head = self.piece("dragon", _shell, "52816E", levels)
        _shade_scales(head)
        self.parts.mats["tool.patina"] = head.active_material
        self.inlay(
            "beak.hook",
            "21333B",
            [
                (2550, 795),
                (2559, 766),
                (2568, 751),
                (2583, 745),
                (2598, 752),
                (2605, 765),
                (2608, 786),
                (2593, 781),
                (2582, 773),
                (2568, 783),
                (2555, 801),
            ],
            lambda x, v: _axis(x) + 3,
            16,
            2.0,
        )
        self.piece(
            "lip",
            geo.sweep,
            "643C3D",
            [pt(x, v, _axis(x) + 2) for x, v in ((2750, 749), (2800, 727), (2862, 686), (2910, 670))],
            [(0.012, 0.019), (0.022, 0.025), (0.02, 0.021), (0.008, 0.01)],
            up=(0, 0, 1),
        )
        for i, (a, b, w) in enumerate(
            (((2771, 725), (2795, 786), 17), ((2810, 695), (2838, 767), 20), ((2850, 666), (2880, 751), 20))
        ):
            self.fang(i, a, b, w)
        for side in (-1, 1):
            self.iris(head, side)
            for label, color, path, widths in (
                (
                    "beak",
                    "ink:213C42",
                    [(2549, 770), (2569, 706), (2600, 750), (2634, 788)],
                    [0.45, 2.8, 1.2, 0.25],
                ),
                (
                    "beak.lip",
                    "ink:2C434E",
                    [(2634, 785), (2649, 795), (2666, 798), (2691, 787)],
                    [0.2, 1.9, 0.25],
                ),
                (
                    "temple",
                    "ink:243D40",
                    [
                        (2590, 717),
                        (2594, 709),
                        (2597, 707),
                        (2605, 699),
                        (2620, 680),
                        (2652, 641),
                        (2678, 631),
                    ],
                    [0.5, 9.0, 4.0, 0.7, 4.9, 6.1, 0.8],
                ),
                (
                    "temple.fold",
                    "ink:304D50",
                    [(2640, 744), (2641, 715), (2658, 688), (2689, 658)],
                    [0.35, 4.9, 3.4, 0.2],
                ),
                (
                    "temple.hairline",
                    "ink:466967",
                    [(2662, 657), (2702, 657), (2721, 667), (2737, 672)],
                    [0.35, 2.2, 0.3],
                ),
                (
                    "bezel.glint",
                    "ink:8CA890",
                    [(2702, 702), (2707, 680), (2730, 666), (2750, 671)],
                    [0.25, 2.9, 1.6, 0.3],
                ),
                (
                    "crest.fold",
                    "ink:42695C",
                    [
                        (2733, 630),
                        (2756, 608),
                        (2769, 610),
                        (2795, 620),
                        (2837, 632),
                        (2836, 647),
                        (2818, 709),
                    ],
                    [0.25, 2.2, 2.2, 2.4, 0.2],
                ),
                (
                    "crest.light",
                    "ink:7FA18A",
                    [(2759, 639), (2806, 629), (2899, 596), (2950, 607)],
                    [0.22, 2.2, 4.2, 0.2],
                ),
                (
                    "crest.ear",
                    "ink:325949",
                    [(2894, 587), (2910, 587), (2922, 592), (2933, 603)],
                    [0.4, 2.6, 0.25],
                ),
                (
                    "snout",
                    "ink:264A44",
                    [
                        (2897, 630),
                        (2926, 621),
                        (2958, 617),
                        (2975, 613),
                        (2992, 609),
                        (2994, 600),
                        (3002, 581),
                    ],
                    [0.24, 2.3, 3.9, 3.0, 1.7, 0.25],
                ),
                (
                    "snout.nick",
                    "ink:264A44",
                    [(2936, 620), (2942, 615), (2946, 607), (2952, 596)],
                    [2.3, 2.8, 0.3],
                ),
                (
                    "snout.lip",
                    "ink:376156",
                    [(2972, 642), (2984, 642), (2996, 642), (3002, 634)],
                    [0.3, 2.2, 0.3],
                ),
                (
                    "nostril.glint",
                    "ink:87A282",
                    [(3025, 608), (3013, 594), (3018, 590), (3029, 578)],
                    [0.3, 2.5, 0.4],
                ),
                (
                    "nostril",
                    "ink:182F2E",
                    [
                        (3047, 578),
                        (3032, 581),
                        (3027, 596),
                        (3037, 601),
                        (3044, 604),
                        (3049, 603),
                        (3055, 598),
                    ],
                    [0.6, 9.0, 10.0, 7.0, 5.0, 0.4],
                ),
                (
                    "nostril.ridge",
                    "ink:30514D",
                    [(3046, 579), (3051, 581), (3055, 585), (3058, 594)],
                    [1.0, 2.0, 0.4],
                ),
            ):
                self.mark(head, "carving." + label, color, path, widths, side=side, steps=10)


def create(asset, materials):
    tool = _Tool(asset, materials)
    tool.wood()
    tool.carriage()
    tool.dragon()
