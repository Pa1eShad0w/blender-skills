"""Rounded shoulder yoke, folded pennant and three overlapping leaf hems."""

import numpy as np

from blender_primitives import drapery
from blender_primitives.illustration import Draft, spline


def _xyz(x, v, depth):
    return np.stack(np.broadcast_arrays(x - 2400, depth, 2070 - v), axis=-1) * 0.001


def _wave(x, v):
    # All hanging layers use the same bend so the lining remains attached
    # through both the outward billow and the curl at the very end.
    t = v - 1095.0
    phase = x - 2835.0 - 0.2 * t
    bow = 0.23 * t + 39.0 * np.sin(t / 62.0)
    cross = -16.0 * np.cos(phase / 38.0) + 4.0 * np.sin((phase + 31.0) / 17.0)
    return 155.0 + 0.18 * (x - 2840.0) + bow + cross * np.clip(t / 82.0, 0.0, 1.0)


def _shoulder(name, *, collection=None):
    # x, top, bottom, depth, edge roll, front bulge, full thickness (mm)
    stations = [
        (2470, 967, 1035, 37, 13, 9, 41),
        (2492, 951, 1048, 53, 15, 16, 54),
        (2514, 949, 1057, 64, 17, 21, 60),
        (2567, 966, 1058, 78, 18, 20, 54),
        (2612, 987, 1077, 92, 13, 20, 44),
        (2654, 996, 1090, 102, 10, 21, 37),
        (2680, 1011, 1092, 113, 9, 18, 32),
        (2706, 1012, 1092, 119, 7, 16, 29),
        (2746, 1022, 1093, 129, 5, 15, 25),
        (2786, 1033, 1097, 138, 5, 13, 21),
        (2832, 1047, 1094, 148, 5, 11, 19),
        (2876, 1064, 1102, 163, 6, 10, 17),
        (2908, 1083, 1116, 179, 8, 9, 15),
        (2930, 1105, 1135, 195, 8, 6, 12),
        (2946, 1133, 1146, 207, 3, 3, 7),
    ]
    x, top, bottom, depth, roll, bulge, thick = spline(stations, 3, tension=0.16).T
    t = np.linspace(0.0, 1.0, 15)[:, None]
    v = top + t * (bottom - top)
    d = depth + (t - 0.5) * roll - bulge * np.sin(np.pi * t)
    d += 4.0 * np.sin(2.0 * np.pi * t + x / 37.0) * np.sin(np.pi * t)
    join = np.clip((x - 2680.0) / 75.0, 0.0, 1.0) * t**3
    d += join * (_wave(x, v) - d - 4.0)
    return drapery.panel(name, _xyz(x, v, d), thick * 0.001, edge=0.38, collection=collection)


def _drape(name, rails, *, leaf=False, collection=None):
    # One section for each pair of left and right contour samples.
    v, left, right, thick = spline(rails, 3, tension=0.2).T[:, :, None]
    u = np.linspace(0.0, 1.0, 9 if leaf else 17)
    x = left + (right - left) * u
    d = _wave(x, v)
    if leaf:
        d += 12.0 + 5.0 * np.sin(u * np.pi) * np.minimum(1.0, (right - left) / 65.0)
    else:
        d += (
            3.0
            * np.cos(u * np.pi * 4.0)
            * np.sin((v - 1080.0) / 110.0)
            * np.minimum(1.0, (right - left) / 100.0)
        )
    return drapery.panel(name, _xyz(x, v, d), thick * 0.001, edge=0.42, collection=collection)


def _stitch(name, depth, path, *, back=False, collection=None):
    """Sample every ink edge on the actual fabric mesh, including the narrow tips."""
    longest = np.linalg.norm(np.diff(np.asarray(path)[:, :2], axis=0), axis=1).max()
    x, v, width = spline(path, max(4, int(np.ceil(longest / 10))), tension=0.38).T
    dx, dv = np.gradient(x), np.gradient(v)
    w = np.maximum(width, 0.48)
    side = (w / np.hypot(dx, dv))[:, None] * np.linspace(-0.5, 0.5, 5)
    x, v = x[:, None] + side * dv[:, None], v[:, None] - side * dx[:, None]
    sign = 1 if back else -1
    thick = np.minimum(2.4, 0.8 * w + 0.25)[:, None]
    d = np.vectorize(depth, otypes=[float])(x, v) + sign * np.minimum(0.32, 0.2 * thick)
    return drapery.panel(name, _xyz(x, v, d), thick * 0.001, edge=0.5, relax=False, collection=collection)


def create(p, scarf):
    draft, projections = Draft((2400, 2070)), {}

    def stitch(tag, support, colour, path, back=False):
        key = support.name, back
        if key not in projections:
            projections[key] = draft.project(support, side="BACK" if back else "FRONT")
        return p(tag, _stitch, "ink:" + colour, scarf, projections[key], path, back=back)

    yoke = p("mantle", _shoulder, "cloth:405868", scarf)
    orange = p(
        "pennant",
        _drape,
        "cloth:F5862E",
        scarf,
        [
            (1072, 2739, 2845, 15),
            (1087, 2750, 2892, 18),
            (1114, 2757, 2921, 19),
            (1140, 2762, 2940, 20),
            (1198, 2776, 2955, 21),
            (1265, 2800, 2958, 20),
            (1308, 2815, 2948, 19),
            (1353, 2830, 2929, 18),
            (1388, 2841, 2910, 17),
            (1411, 2850, 2886, 14),
            (1424, 2858, 2865, 8),
        ],
    )
    leaf = []
    for i, rails in enumerate(
        [
            [
                (1117, 2904, 2913, 10),
                (1130, 2907, 2949, 15),
                (1152, 2916, 2974, 16),
                (1178, 2927, 2995, 16),
                (1213, 2934, 3009, 14),
                (1237, 2933, 3011, 12),
                (1245, 2932, 2997, 11),
                (1248, 2932, 2962, 9),
            ],
            [
                (1238, 2932, 2943, 10),
                (1257, 2927, 2969, 14),
                (1291, 2917, 2987, 16),
                (1330, 2904, 2986, 16),
                (1356, 2900, 2979, 14),
                (1369, 2928, 2967, 10),
            ],
            [
                (1366, 2864, 2901, 10),
                (1386, 2849, 2927, 15),
                (1412, 2851, 2925, 16),
                (1436, 2856, 2914, 14),
                (1468, 2865, 2890, 11),
                (1485, 2870, 2875, 6),
            ],
        ]
    ):
        leaf.append(p(f"scallop{i}", _drape, "cloth:487A69", scarf, rails, leaf=True))

    for i, (colour, path) in enumerate(
        [
            ("819398", [(2585, 997, 0.7), (2622, 1007, 8), (2659, 1019, 0.7)]),
            ("293744", [(2617, 1060, 0.7), (2641, 1041, 5), (2670, 1028, 8), (2693, 1037, 0.5)]),
            ("20303F", [(2667, 1071, 0.5), (2701, 1060, 6), (2720, 1069, 6), (2735, 1085, 0.5)]),
            ("738991", [(2750, 1037, 0.6), (2790, 1046, 3), (2833, 1062, 2), (2860, 1075, 0.6)]),
        ]
    ):
        stitch(f"mantle.mark{i}", yoke, colour, path)
    stitch(
        "mantle.pinch",
        yoke,
        "263542",
        [(2748, 1047, 0.6), (2770, 1047, 5), (2789, 1057, 7), (2804, 1074, 0.5)],
    )
    stitch(
        "mantle.back.hem",
        yoke,
        "6E8586",
        [(2511, 1048, 0.6), (2568, 1051, 2.6), (2617, 1071, 3), (2665, 1085, 2.4), (2724, 1086, 0.6)],
        True,
    )
    stitch(
        "mantle.back.dart",
        yoke,
        "273D4C",
        [(2535, 970, 0.5), (2595, 1000, 9), (2640, 1021, 7), (2669, 1039, 0.5)],
        True,
    )
    stitch(
        "mantle.back.light", yoke, "708994", [(2647, 1051, 0.7), (2682, 1040, 5), (2717, 1040, 0.6)], True
    )

    for i, (colour, path) in enumerate(
        [
            ("DC6F29", [(2759, 1097, 1), (2788, 1146, 19), (2833, 1262, 9), (2862, 1340, 0.6)]),
            ("FFA349", [(2816, 1103, 0.6), (2857, 1157, 5), (2897, 1229, 0.6)]),
            ("FFBC69", [(2846, 1388, 0.7), (2859, 1410, 3), (2870, 1411, 2.5), (2891, 1400, 0.6)]),
        ]
    ):
        stitch(f"pennant.fold{i}", orange, colour, path)
    stitch(
        "pennant.dart",
        orange,
        "D16625",
        [(2912, 1131, 0.6), (2933, 1173, 5), (2946, 1213, 3), (2948, 1247, 0.6)],
    )
    stitch(
        "pennant.back.hem",
        orange,
        "FEAF59",
        [(2769, 1136, 0.6), (2784, 1198, 2.5), (2807, 1263, 3), (2832, 1340, 2.5), (2846, 1380, 0.5)],
        True,
    )
    stitch(
        "pennant.back.dart",
        orange,
        "CE6427",
        [(2826, 1102, 1), (2862, 1142, 14), (2891, 1219, 12), (2898, 1281, 0.6)],
        True,
    )
    stitch(
        "pennant.back.light",
        orange,
        "FFB659",
        [(2830, 1187, 0.5), (2865, 1280, 5), (2872, 1353, 0.6)],
        True,
    )
    stitch(
        "pennant.piping",
        leaf[2],
        "C6BB85",
        [(2862, 1441, 0.6), (2873, 1474, 2.5), (2897, 1451, 2.8), (2910, 1430, 0.6)],
    )
    for i, path in enumerate(
        [
            [(2960, 1156, 0.6), (2988, 1180, 2.3), (3004, 1227, 3), (2999, 1236, 2.5), (2971, 1242, 0.5)],
            [(2967, 1266, 0.7), (2980, 1299, 2.5), (2971, 1357, 2.5), (2948, 1358, 0.7)],
            [(2858, 1400, 0.5), (2863, 1440, 2.6), (2874, 1470, 2.5), (2890, 1453, 0.6)],
        ]
    ):
        stitch(f"scallop{i}.hem", leaf[i], "94AA84", path, i == 2)
