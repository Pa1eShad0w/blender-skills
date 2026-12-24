"""Reverse-side construction from the same volume landmarks as the front view.

The reference provides only a front projection. The seams and hardware below
are new design choices. Positive drawing depth points away from that view.
"""

from math import pi, sin, cos
from blender_primitives.illustration import Draft

D = Draft((2400, 2070))


def _pen(p, support, bone, *, side="BACK", lift=0.7):
    depth = D.project(p.asset.parts[support], side=side, lift=lift)

    def line(tag, color, path, **kw):
        return p(tag, D.line, color, bone, path, depth, **kw)

    return line


def hair(p):
    h = "head"
    # A cap under the leather band with a soft wave down to the neck.
    p.shell(
        "hair.nape",
        "DFAB28",
        h,
        [
            (2317, 730, -89, 162, 132, -0.16),
            (2323, 778, -100, 194, 172, -0.14),
            (2331, 816, -97, 193, 171, -0.145),
            (2334, 859, -72, 175, 150, -0.138),
            (2344, 895, -49, 151, 112, -0.118),
            (2363, 918, -45, 108, 87, -0.11),
            (2379, 931, -41, 53, 41, -0.11),
        ],
        samples=3,
        segments=48,
    )
    # Locks grow out of the cap. The free end curls back into the hair.
    for i, path in enumerate(
        [
            [(2194, 802, -15, 59), (2189, 845, -9, 74), (2214, 892, 0, 52), (2250, 924, -23, 4)],
            [(2243, 798, 38, 52), (2237, 853, 48, 94), (2279, 907, 50, 62), (2324, 941, 9, 5)],
            [(2310, 792, 52, 71), (2315, 861, 68, 113), (2364, 911, 73, 87), (2419, 947, 29, 5)],
            [(2393, 783, 47, 70), (2399, 846, 64, 100), (2441, 901, 60, 78), (2495, 927, 23, 4)],
            [(2456, 774, -2, 53), (2478, 828, 9, 82), (2511, 875, -9, 53), (2545, 883, -61, 5)],
        ]
    ):
        p.ribbon(
            "hair.wave." + str(i),
            ["CB8B20", "EAB032", "F2BF39", "E3A728", "CD9028"][i],
            h,
            path,
            flatten=0.43,
            samples=5,
            segments=16,
            tension=0.02,
        )
    for i, path in enumerate(
        [
            [(2187, 831, 0.6), (2186, 850, 2.7), (2199, 879, 0.4)],
            [(2229, 834, 0.5), (2234, 858, 5), (2266, 899, 1.0)],
            [(2310, 822, 0.6), (2308, 857, 3), (2346, 905, 0.7)],
            [(2396, 823, 0.3), (2397, 855, 4.8), (2423, 888, 0.7)],
            [(2477, 813, 0.9), (2486, 840, 2.8), (2504, 867, 0.4)],
        ]
    ):
        _pen(p, "hair.wave." + str(i), h)("hair.silk." + str(i), "ink:FED968", path)
    # The right ear is mostly under the visor in the front shot.
    p.ball("ear.R", "skin:D6A57F", h, (2166, 866, -153), (40, 54, 55), 28)
    p.ball("ear.hollow.R", "A96950", h, (2136, 865, -148), (13, 36, 35), 24)
    p.ribbon(
        "ear.helix.R",
        "skin:E3B58B",
        h,
        [(2130, 884, -132, 3), (2126, 858, -123, 11), (2124, 845, -148, 9), (2124, 860, -164, 5)],
        flatten=0.8,
    )
    p.ball("ear.stud.R", "metal:F9BD43", h, (2140, 900, -165), (10, 12, 12))
    p.ball("ear.stud.spark.R", "ink:FFF1A1", h, (2133, 896, -172), (3, 3, 3), 12)
    p.ball("ear.hollow.L", "AE704F", h, (2528, 796, -161), (15, 31, 40), 22)
    p.ribbon(
        "ear.helix.L",
        "skin:F2C398",
        h,
        [(2533, 819, -149, 4), (2540, 787, -144, 10), (2542, 776, -159, 8), (2540, 784, -179, 3)],
        flatten=0.8,
        segments=12,
    )
    p.ball("ear.stud.back.L", "metal:F9BD43", h, (2523, 839, -165), (10, 11, 10))
    p.ribbon(
        "hair.temple.R",
        "F5CF47",
        h,
        [(2165, 809, -243, 52), (2166, 854, -217, 43), (2171, 892, -221, 30), (2181, 920, -205, 3)],
        flatten=0.74,
        segments=16,
    )
    p.ribbon(
        "hair.temple.L",
        "E9B539",
        h,
        [(2487, 760, -181, 55), (2515, 791, -139, 30), (2519, 834, -112, 28), (2530, 854, -92, 2)],
        flatten=0.77,
        segments=16,
    )


def helmet(p):
    h = "head"
    seam = _pen(p, "cap.leather", h, lift=0.85)
    for i, path in enumerate(
        [
            [(2299, 596, 0.5), (2244, 634, 3), (2215, 699, 3.8), (2214, 768, 2)],
            [(2332, 600, 0.7), (2389, 640, 3), (2421, 681, 4), (2438, 747, 2)],
        ]
    ):
        seam("cap.panel." + str(i), "ink:604031", path, samples=8)
        seam("cap.welt." + str(i), "ink:C29671", [(x + 4, v, w * 0.63) for x, v, w in path], samples=8)
    for i in range(6):
        x = 2264 + i * 21
        y = 726 - 0.12 * (x - 2326)
        seam("cap.stitch.back." + str(i), "ink:CB9B6C", [(x, y, 2.0), (x + 10, y - 1, 2.0)])
    # A leather tongue and brass buckle following the sloped band.
    band = D.project(p.asset.parts["cap.band"], side="BACK", lift=2)

    def xy(x, v):
        return (2326 + x, 780 + v - 0.122 * x)

    p(
        "cap.tab",
        D.applique,
        "805039",
        h,
        [xy(x, v) for x, v in [(-83, -14), (40, -14), (53, 0), (40, 14), (-83, 14)]],
        band,
        7.0,
        samples=1,
        cuts=4,
    )
    p.ribbon(
        "cap.catch",
        "metal:C18D44",
        h,
        [
            (x, v, band(x, v) + 4, 5.5)
            for x, v in [
                xy(u, w) for u, w in [(-32, -7), (-30, -15), (6, -15), (8, 0), (6, 15), (-30, 15), (-32, 3)]
            ]
        ],
        tension=0.1,
        segments=10,
        samples=4,
    )
    p.ribbon(
        "cap.pin",
        "metal:F4B74A",
        h,
        [(x, v, band(x, v) + 6, w) for x, v, w in [(*xy(-33, 0), 5), (*xy(-9, 0), 6), (*xy(13, 0), 3)]],
    )
    for i, offset in enumerate((-65, -49, 23, 37)):
        x, v = xy(offset, 0)
        p.ball("cap.eyelet." + str(i), "402D24", h, (x, v, band(x, v) + 4), (3, 2, 3), 10)
    side = _pen(p, "cap.leather", h)
    # A small worn maker's mark on the rear crown, echoing the front star.
    emblem = [
        (
            2325 + sin(k * pi / 5 + 0.13) * (26 if k % 2 == 0 else 13),
            670 - cos(k * pi / 5 + 0.13) * (27 if k % 2 == 0 else 13),
        )
        for k in range(10)
    ]
    p(
        "cap.inlay",
        D.applique,
        "6C4B36",
        h,
        emblem,
        D.project(p.asset.parts["cap.leather"], side="BACK", lift=1.2),
        3.0,
        samples=1,
    )
    side("cap.wear", "ink:BA8B61", [(2345, 651, 0.5), (2351, 658, 2.0), (2356, 671, 0.4)])


def tailor(p):
    helmet(p)
    # Printed pieces receive the same station weights as the cloth underneath.
    from blender_primitives import skin

    r = p.asset.rig

    def cloth(obj):
        return skin.chain_weights(obj, r, ["spine", "chest"], smooth=True)

    line = _pen(p, "vest", cloth, lift=0.75)
    line(
        "vest.drape",
        "ink:24393E",
        [(2311, 1023, 0.4), (2366, 1068, 8), (2401, 1102, 2), (2430, 1144, 0.4)],
        samples=6,
    )
    line(
        "vest.drape.light", "ink:50716F", [(2317, 1039, 0.4), (2353, 1067, 4), (2386, 1096, 0.6)], samples=6
    )
    line("vest.drape.side", "ink:253941", [(2459, 1129, 0.3), (2491, 1098, 5), (2514, 1051, 1)], samples=6)
    edge = _pen(p, "skirt", "hips", lift=0.7)
    for i, curve in enumerate(
        [
            [(2292, 1361, 0.3), (2311, 1398, 3), (2363, 1438, 4), (2397, 1447, 0.5)],
            [(2584, 1346, 0.6), (2579, 1390, 4), (2593, 1436, 0.5)],
            [(2397, 1318, 1), (2402, 1346, 6), (2400, 1380, 0.4)],
            [(2320, 1433, 0.3), (2392, 1450, 2.2), (2485, 1455, 2.4), (2578, 1454, 0.5)],
        ]
    ):
        edge("skirt.back.fold." + str(i), "ink:273E43", curve, samples=7)
    # Pocket with a warm welt and a single brass stud.
    pocket = [(2452, 1346), (2531, 1354), (2516, 1414), (2483, 1426), (2449, 1403)]
    p(
        "skirt.pocket",
        D.applique,
        "cloth:436266",
        "hips",
        pocket,
        D.project(p.asset.parts["skirt"], side="BACK", lift=2.0),
        6.0,
        samples=2,
    )
    lining = _pen(p, "skirt.pocket", "hips", lift=0.9)
    lining("skirt.welt", "ink:20343C", [(2453, 1359, 0.5), (2490, 1366, 5), (2526, 1367, 1.0)])
    lining("skirt.stitch", "ink:C2955F", [(2457, 1385, 0.4), (2458, 1401, 2), (2481, 1416, 0.4)])
    d = D.project(p.asset.parts["skirt.pocket"], side="BACK")
    p.ball("skirt.rivet", "metal:DCA44B", "hips", (2490, 1374, d(2490, 1374)), (6, 5, 6), 14)
    # A leather keeper over the centre of the belt, made to fit its surface.
    depth = D.project(p.asset.parts["belt"], side="BACK", lift=3.0)
    p(
        "belt.keeper",
        D.applique,
        "78503A",
        "hips",
        [(2435, 1248), (2461, 1249), (2461, 1308), (2434, 1305)],
        depth,
        10.0,
        samples=1,
    )
    p.ball("belt.stud", "metal:DCA44B", "hips", (2448, 1266, depth(2448, 1266) + 5), (6, 6, 6), 12)
    for suffix, x in [(".L", 2631), (".R", 2347)]:
        welt = _pen(p, "leather" + suffix, "foot" + suffix, lift=1.1)
        welt(
            "heel.seam" + suffix,
            "ink:322A24",
            [(x, 1878, 0.7), (x, 1922, 3.0), (x, 1967, 3.0), (x, 2020, 1)],
            samples=6,
        )
        welt(
            "heel.ridge" + suffix,
            "ink:76614D",
            [(x + 6, 1910, 0.4), (x + 6, 1942, 2.3), (x + 5, 1999, 1)],
            samples=6,
        )
        mark = _pen(p, "boot.fold" + suffix, "foot" + suffix, lift=1.0)
        mark("heel.glint" + suffix, "ink:867058", [(x - 25, 1779, 0.6), (x, 1777, 3), (x + 42, 1778, 0.4)])
