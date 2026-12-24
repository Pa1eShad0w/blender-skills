"""Sleepy, a rigged interpretation of the supplied concept. No image plane or traced texture."""

from math import cos, sin, pi, tau
from mathutils import Vector
from blender_primitives import geometry, profiles, rig, skin, animation
from blender_primitives.illustration import Draft
from .ink import pt
from .common import Parts, pose

D = Draft((2400, 2070))
INK = "ink:38262A"
FLESH = "skin:E8C4A6"
YELLOW = "F5CF47"


class Detail(Parts):
    def ball(self, tag, color, bone, loc, rad, n=20):
        if isinstance(rad, (int, float)):
            rad = (rad,) * 3
        return self.oval(tag, color, bone, pt(*loc), tuple(d * 0.001 for d in rad), n)

    def disk(self, tag, color, bone, loc, radius, width, n=24):
        x, y, d = loc
        return self.rod(
            tag, color, bone, pt(x, y, d + width / 2), pt(x, y, d - width / 2), radius * 0.001, n
        )

    def slab(self, tag, color, bone, coords, depth, thick, bevel=0.12, **kw):
        return self(tag, D.cushion, color, bone, coords, depth, thick, bevel=bevel, **kw)

    def ribbon(self, tag, color, bone, knots, *, flatten=0.68, **kw):
        return self(tag, D.brush, color, bone, knots, flatten=flatten, **kw)

    def shell(self, tag, color, bone, levels, **kw):
        return self(tag, D.shell, color, bone, levels, **kw)

    def trace(self, tag, color, bone, path, depth, *, width=2.5, **kw):
        return self.ribbon(
            tag,
            color,
            bone,
            [
                (x, y, depth if not callable(depth) else depth(x, y), w[0] if w else width)
                for x, y, *w in path
            ],
            **kw,
        )


def skeleton(a, claws):
    g = {
        "pelvis": (2450, 1328, 17),
        "waist": (2446, 1189, 4),
        "chest": (2434, 1083, -7),
        "throat": (2402, 979, -22),
        "jaw": (2377, 939, -99),
        "crown": (2300, 640, -140),
        "collar.L": (2456, 1008, -41),
        "shoulder.L": (2549, 1001, -86),
        "elbow.L": (2603, 1175, -160),
        "wrist.L": (2640, 1281, -214),
        "tip.L": (2663, 1630, -336),
        "collar.R": (2368, 1010, 11),
        "shoulder.R": (2321, 1020, 44),
        "elbow.R": (2251, 1184, 7),
        "wrist.R": (2166, 1160, -54),
        "tip.R": (2060, 1096, -51),
        "hip.L": (2547, 1370, -54),
        "knee.L": (2598, 1622, -78),
        "ankle.L": (2635, 1896, -105),
        "ball.L": (2690, 2008, -242),
        "toe.L": (2732, 2070, -278),
        "hip.R": (2345, 1360, 80),
        "knee.R": (2346, 1574, 89),
        "ankle.R": (2348, 1881, 114),
        "ball.R": (2259, 2017, -10),
        "toe.R": (2199, 2070, -56),
    }
    points = {k: pt(*v) for k, v in g.items()}
    bones = profiles.biped(points)
    for name, start, end, parent in [
        ("staff", (2070, 1100, -50), (2755, 877, 300), "hand.R"),
        ("mouse", (2233, 620, -155), (2206, 488, -160), "head"),
        ("horn", (2203, 473, -160), (2243, 354, -102), "mouse"),
        ("bubble", (2292, 953, -286), (2090, 956, -370), "head"),
        ("drop", (2373, 990, -283), (2376, 1034, -299), "head"),
        ("scarf.0", (2514, 1009, 64), (2760, 1084, 110), "chest"),
        ("scarf.1", (2760, 1084, 110), (2910, 1195, 122), "scarf.0"),
        ("scarf.2", (2910, 1195, 122), (2864, 1452, 174), "scarf.1"),
        *[
            (f"claw.{i}", point, (point[0], point[1] + 105, point[2]), "hand.L")
            for i, point in enumerate(claws)
        ],
    ]:
        bones.append(rig.Bone(name, pt(*start), pt(*end), parent))
    r = a.skeleton(bones)
    rolls = {s: rig.twist(r, "forearm" + s, count=3) for s in (".L", ".R")}
    return points, rolls


def face(p):
    head = "head"
    # Forehead, cheek and jaw are a continuous cage. Cross-sections shear toward the hat.
    levels = [
        (2314, 699, -109, 87, 81, -0.25),
        (2328, 751, -132, 161, 139, -0.22),
        (2338, 819, -154, 183, 163, -0.20),
        (2344, 883, -162, 172, 153, -0.19),
        (2346, 928, -171, 151, 133, -0.16),
        (2346, 968, -172, 115, 101, -0.12),
        (2342, 1000, -180, 73, 68, -0.065),
        (2334, 1014, -183, 34, 39, -0.028),
        (2331, 1017, -184, 11, 21, 0),
    ]
    skinmesh = p.shell("face", FLESH, head, levels, samples=3, segments=56, front_chart=True)
    # Raycast in the base mesh frame; facial accents move with the same skull bone.
    on_face = D.project(skinmesh)

    def mark(tag, color, path, *, depth=2.0, shade=0.24, samples=5):
        # A closed little ribbon, laid on shell depth at each station.
        return p(
            tag,
            D.line,
            color,
            head,
            path,
            lambda x, y: on_face(x, y) - (0.16 + depth * 0.43),
            flatten=shade,
            samples=samples,
            segments=12,
        )

    def patch(tag, color, outline, offset, thickness=2.0):
        # Several eyelid layers share a root just inside the face.
        height = 0.41 * offset + 0.25 * thickness
        return p(
            tag,
            D.applique,
            color,
            head,
            outline,
            lambda x, y: on_face(x, y) - height * 0.5 + 0.28,
            height + 0.56,
        )

    # Half-moon eyelid shapes, a dark tapered lash and a second lighter lid fold.
    patch(
        "lid.L",
        "BB856F",
        [(2326, 918), (2336, 902), (2368, 886), (2405, 874), (2392, 901), (2360, 919), (2337, 920)],
        2.5,
    )
    patch(
        "lid.L.shade",
        "885E55",
        [(2329, 917), (2367, 913), (2400, 888), (2393, 906), (2363, 925), (2339, 926)],
        5.0,
    )
    mark("lid.L.fold", "ink:80513F", [(2324, 916, 0.7), (2327, 896, 2), (2353, 875, 2.6), (2390, 862, 0.6)])
    mark("lid.L.light", "ink:F8D5AA", [(2334, 901, 1), (2352, 886, 4.5), (2372, 879, 0.6)], depth=5)
    patch(
        "lash.L",
        "ink:321F22",
        [
            (2327, 915),
            (2346, 912),
            (2380, 891),
            (2398, 873),
            (2414, 869),
            (2407, 879),
            (2389, 900),
            (2363, 915),
            (2341, 918),
        ],
        8.0,
    )
    mark("lash.wing.L", "ink:392127", [(2374, 904, 6), (2398, 888, 5), (2417, 878, 0.5)], depth=10.0)
    mark("lash.stray.L", "ink:38232A", [(2388, 887, 1), (2395, 877, 4), (2398, 865, 0.3)], depth=10.0)
    patch(
        "lid.R",
        "A37059",
        [(2197, 917), (2217, 918), (2255, 941), (2260, 951), (2237, 953), (2204, 935)],
        3.0,
    )
    mark(
        "lash.R", "ink:372127", [(2192, 923, 8), (2211, 941, 11), (2243, 951, 7), (2263, 949, 0.7)], depth=8
    )
    mark("lid.R.light", "ink:F3C6A8", [(2207, 924, 1.5), (2224, 928, 4), (2237, 937, 1)], depth=5)
    mark("brow.L", "ink:644433", [(2284, 881, 0.7), (2298, 864, 13), (2333, 849, 8), (2376, 835, 0.3)])
    mark("brow.R", "ink:644433", [(2198, 903, 1), (2216, 900, 10), (2241, 907, 8), (2256, 918, 0.6)])
    for i in range(4):
        x, y = 2377 + 6 * i, 926 + 3 * i
        mark(f"hatch{i}", "ink:945C48", [(x - 5, y + 6, 1.0), (x + 8, y - 8, 1.8), (x + 21, y - 19, 0.2)])
    mark("nose.shadow", "ink:965F45", [(2282, 944, 0.4), (2293, 953, 4.4), (2290, 963, 0.3)])
    mark("nose.light", "ink:FDD9B0", [(2281, 951, 0.3), (2286, 956, 3), (2286, 961, 1)], depth=4)
    for i, (x, y) in enumerate([(2307, 945), (2319, 957), (2410, 855)]):
        mark(f"freckle{i}", "ink:6B402E", [(x, y + 3, 0.5), (x + 3, y, 2.6), (x + 7, y - 2, 0.5)])
    mark("mouth", "ink:63332C", [(2338, 989, 0.6), (2350, 984, 6), (2366, 984, 5), (2375, 991, 0.7)])
    mark("lip", "ink:F3D1AD", [(2346, 990, 0.5), (2359, 989, 3), (2367, 993, 0.4)])
    # The drop is attached near the lower lip, independent of the bubble.
    lip = on_face(2370, 989)
    p.shell(
        "droplet",
        "glass:79C5C0",
        "drop",
        [
            (2369, 988, lip - 6, 3, 3),
            (2372, 998, lip - 6, 4, 4),
            (2373, 1015, lip - 7, 5, 5),
            (2375, 1025, lip - 10, 8, 7),
            (2375, 1031, lip - 11, 6, 5),
            (2374, 1034, lip - 11, 2, 2),
        ],
        samples=2,
        segments=16,
    )
    p.ball("droplet.glint", "glow:FCFFF3", "drop", (2373, 1026, lip - 18), (2, 1, 3), 12)
    p.ball("ear", "skin:D6A57F", head, (2494, 803, -158), (46, 46, 61), 24)
    p.trace(
        "ear.fold",
        "ink:865141",
        head,
        [(2475, 815, 5), (2497, 788, 15), (2522, 778, 5), (2516, 805, 11), (2492, 835, 4)],
        -201,
        flatten=0.64,
    )
    p.trace("ear.light", "skin:FFD7AC", head, [(2500, 768, 1), (2521, 765, 5), (2532, 783, 1)], -191)
    p.ball("ear.stud", "metal:F9BD43", head, (2506, 849, -175), (12, 10, 13))
    from .sleepy_back import hair

    hair(p)
    p.ribbon(
        "bang.0",
        "C89926",
        head,
        [(2441, 852, -80, 36), (2476, 867, -99, 42), (2510, 864, -113, 25), (2540, 846, -107, 3)],
        flatten=0.8,
        segments=14,
        tension=0.12,
    )
    p.ribbon(
        "bang.1",
        "DFAB28",
        head,
        [(2442, 850, -64, 51), (2478, 898, -85, 71), (2518, 919, -108, 36), (2553, 920, -85, 3)],
        flatten=0.7,
        segments=16,
        tension=0.08,
    )
    golden = p.ribbon(
        "bang.2",
        YELLOW,
        head,
        [
            (2440, 773, -235, 33),
            (2462, 805, -264, 44),
            (2479, 850, -268, 42),
            (2471, 897, -261, 33),
            (2446, 943, -238, 2),
        ],
        flatten=0.90,
        segments=20,
        samples=5,
        tension=0.18,
    )
    p.slab(
        "bang.3",
        YELLOW,
        head,
        [(2175, 828), (2220, 805), (2257, 817), (2264, 865), (2229, 871), (2198, 886)],
        -290,
        47,
        0.17,
        samples=4,
    )
    p.slab(
        "bang.4",
        YELLOW,
        head,
        [(2261, 802), (2327, 771), (2382, 785), (2413, 767), (2458, 793), (2370, 794), (2292, 842)],
        -307,
        41,
        0.17,
        samples=4,
    )
    p(
        "lock",
        D.line,
        "ink:BA8B23",
        head,
        [(2449, 796, 1), (2469, 829, 2), (2476, 868, 1)],
        D.project(golden, lift=0.45),
    )
    p.trace("fringe.glint", "ink:FFE97A", head, [(2226, 839, 0.4), (2229, 850, 3), (2233, 861, 0.5)], -315)
    return on_face


def helmet(p):
    h = "head"
    dome = p.shell(
        "cap.leather",
        "916E53",
        h,
        [
            (2309, 584, -113, 36, 63, -0.115),
            (2313, 598, -119, 99, 122, -0.115),
            (2319, 624, -122, 140, 153, -0.124),
            (2325, 670, -129, 170, 187, -0.126),
            (2326, 732, -130, 187, 199, -0.126),
            (2326, 780, -126, 189, 197, -0.123),
            (2326, 797, -126, 186, 193, -0.118),
        ],
        samples=3,
        segments=48,
    )
    p.shell(
        "cap.band",
        "624331",
        h,
        [
            (2326, 754, -128, 188, 198, -0.122),
            (2326, 761, -128, 192, 201, -0.122),
            (2326, 797, -128, 190, 197, -0.122),
            (2326, 801, -128, 187, 195, -0.122),
        ],
        segments=48,
    )
    p.shell(
        "cap.rim",
        "482D25",
        h,
        [
            (2326, 750, -126, 189, 201, -0.122),
            (2326, 755, -126, 193, 204, -0.122),
            (2326, 762, -126, 193, 204, -0.122),
        ],
        segments=48,
    )

    def cap_depth(x, y):
        hit, loc, _, _ = dome.ray_cast(pt(x, y, -700), (0, 1, 0))
        if not hit:
            raise ValueError("cap detail outside surface")
        return loc.y * 1000 - 1

    p.trace("cap.seam", "ink:674334", h, [(2230, 636, 1), (2227, 652, 2.3), (2220, 703, 2)], cap_depth)
    p.trace("cap.stitch", "ink:C69662", h, [(2235, 636, 1), (2232, 647, 2), (2229, 669, 0.6)], cap_depth)
    star = [
        (
            2211 + sin(i * pi / 5 + 0.16) * (46 if i % 2 == 0 else 22),
            685 - cos(i * pi / 5 + 0.16) * (41 if i % 2 == 0 else 23),
        )
        for i in range(10)
    ]
    p(
        "cap.star",
        D.applique,
        "metal:EDA537",
        h,
        star,
        lambda x, y: cap_depth(x, y) - 3,
        10,
        samples=1,
        tension=0.9,
    )
    p.trace(
        "cap.star.wear",
        "ink:FFF196",
        h,
        [(2189, 681, 0.5), (2200, 678, 2.5), (2207, 664, 0.4)],
        lambda x, y: cap_depth(x, y) - 10,
    )
    p.trace(
        "cap.star.dent",
        "ink:C58229",
        h,
        [(2212, 684, 0.5), (2232, 706, 1.5)],
        lambda x, y: cap_depth(x, y) - 10,
    )
    # The scalloped leather brim spans the visor and curls upward at both ends.
    from . import sleepy_visor

    sleepy_visor.create(p)
    for i, (x, y) in enumerate([(2184, 761), (2280, 744)]):
        p.ball(f"mask.hinge{i}", "553A2A", h, (x, y, -338), (30, 12, 32), 20)
    for tag, color, xhalf, vhalf, d in [
        ("seal", "3A2925", 78, 34, -353),
        ("casing", "metal:353B3F", 73, 31, -367),
        ("lens", "glass:537679", 65, 24, -378),
    ]:
        points = []
        for i in range(40):
            c, s = cos(i * tau / 40), sin(i * tau / 40)
            u = xhalf * (1 if c >= 0 else -1) * abs(c) ** 0.34
            v = vhalf * (1 if s >= 0 else -1) * abs(s) ** 0.34
            points.append((2235 + u + 0.174 * v, 768 + v - 0.174 * u))
        p.slab("visor." + tag, color, h, points, d, 18, 0.072, samples=1)
    p.slab("visor.shadow", "ink:304B50", h, [(2201, 790), (2227, 747), (2242, 744)], -389, 1, 0, samples=1)
    p.slab("visor.glint", "ink:A5C1AC", h, [(2272, 739), (2284, 738), (2289, 773)], -389, 1, 0, samples=1)
    p.trace("visor.dash", "ink:9CB5AD", h, [(2175, 764, 1), (2179, 792, 3)], -389)
    p.trace("visor.slash", "ink:84A4A0", h, [(2221, 785, 1), (2251, 744, 2)], -389)


def bubble(p):
    from blender_primitives.finish import iridescent_film

    # Cross-sections run horizontally from the inflated lobe to the nostril.
    stations = [
        (2078, 969, -378, 5, 4),
        (2080, 966, -378, 24, 22),
        (2092, 963, -378, 52, 51),
        (2116, 963, -378, 75, 69),
        (2148, 964, -377, 86, 82),
        (2181, 974, -371, 79, 75),
        (2211, 984, -364, 63, 59),
        (2241, 987, -352, 45, 42),
        (2261, 982, -341, 34, 31),
        (2277, 971, -329, 21, 18),
        (2286, 960, -310, 12, 10),
        (2292, 953, -281, 5, 4),
    ]
    from blender_primitives.illustration import spline

    rings = [
        [pt(x, y - ry * sin(i * tau / 40), d + rd * cos(i * tau / 40)) for i in range(40)]
        for x, y, d, ry, rd in spline(stations, 3)
    ]
    m = p("bubble", geometry.loft, "glass:CCEAF8", "bubble", rings)
    iridescent_film(m.active_material, opacity=0.73)

    def where(x, y):
        hit, co, _, _ = m.ray_cast(pt(x, y, -900), (0, 1, 0))
        return co.y * 1000 - 1 if hit else -398

    for i, (x, y, r) in enumerate([(2141, 938, 16), (2161, 914, 5), (2233, 1030, 2.6)]):
        p.ball("spark." + str(i), "glow:FFFFFF", "bubble", (x, y, where(x, y) - 2), (r, 2, r), 20)
    for i, path in enumerate(
        [
            [(2111, 918, 1), (2119, 906, 3), (2136, 897, 4), (2150, 894, 0.7)],
            [(2187, 907, 1), (2211, 934, 4), (2248, 952, 2), (2264, 957, 0.5)],
            [(2119, 1035, 0.8), (2140, 1042, 4), (2170, 1048, 2), (2204, 1040, 1)],
        ]
    ):
        p.trace("arc." + str(i), "glow:F9FEFF", "bubble", path, lambda x, y: where(x, y) - 2, flatten=1.0)


def outfit(p, g, twist):
    r = p.asset.rig

    def fit(*bones):
        return lambda o: skin.chain_weights(o, r, bones, smooth=True)

    b = "chest"
    skinmat = "skin:E2BCA0"
    p.rod("neck", skinmat, "neck", g["throat"], g["jaw"], 0.065)
    p.shell(
        "torso",
        skinmat,
        fit("hips", "spine", "chest"),
        [
            (2418, 995, -15, 93, 58),
            (2431, 1088, -17, 91, 62),
            (2440, 1133, -15, 85, 63),
            (2444, 1163, 0, 87, 67),
            (2449, 1214, 11, 84, 73),
            (2454, 1288, 16, 126, 91),
        ],
        samples=2,
    )
    p.trace("navel", "ink:936451", "spine", [(2420, 1216, 1), (2423, 1224, 3), (2427, 1227, 0.5)], -63)
    p.trace(
        "side.crease", "ink:B98262", "spine", [(2469, 1160, 1), (2484, 1170, 3), (2494, 1199, 0.6)], -62
    )
    p.shell(
        "vest",
        "cloth:344F54",
        fit("spine", "chest"),
        [
            (2406, 958, 0, 86, 68, 0),
            (2413, 981, -7, 160, 84, -0.18),
            (2421, 1025, -15, 142, 98, -0.18),
            (2421, 1077, -18, 124, 97, -0.097),
            (2431, 1122, -21, 97, 80, -0.084),
            (2438, 1151, -17, 111, 83, -0.06),
        ],
        samples=2,
    )
    p.shell(
        "vest.hem",
        "24393E",
        "spine",
        [
            (2437, 1138, -16, 108, 83, -0.07),
            (2439, 1144, -17, 115, 87, -0.07),
            (2439, 1157, -17, 115, 87, -0.07),
        ],
        segments=32,
    )
    p.slab(
        "hem.tag",
        "27333C",
        "spine",
        [(2451, 1134), (2487, 1127), (2490, 1145), (2454, 1151)],
        -107,
        13,
        samples=2,
    )
    p.trace(
        "drape",
        "cloth:466368",
        b,
        [(2479, 994, 4), (2445, 1058, 39), (2396, 1110, 18), (2374, 1132, 2)],
        -109,
        flatten=0.35,
    )
    p.trace("crease", "ink:233A42", b, [(2384, 1069, 0.6), (2412, 1092, 4), (2479, 1029, 0.5)], -116)
    p.trace("seam", "ink:69847F", b, [(2514, 983, 1), (2492, 1013, 4), (2505, 1066, 0.6)], -101)
    p.shell(
        "collar",
        "233138",
        b,
        [
            (2401, 922, -26, 94, 81),
            (2409, 957, -40, 117, 96),
            (2398, 998, -47, 99, 102),
            (2389, 1042, -54, 66, 66),
            (2391, 1060, -59, 28, 55),
        ],
        segments=28,
    )
    p.trace(
        "collar.edge",
        "ink:668782",
        b,
        [(2317, 1000, 1), (2350, 1056, 3), (2390, 1071, 3), (2426, 1045, 3), (2462, 992, 1)],
        -144,
    )
    p.slab(
        "amulet",
        "metal:91867A",
        b,
        [(2368, 1059), (2381, 1051), (2394, 1058), (2389, 1094), (2383, 1111), (2369, 1090)],
        -147,
        14,
        0.24,
    )
    p.trace("amulet.shine", "ink:E4D9B3", b, [(2380, 1067, 1), (2386, 1075, 4), (2387, 1096, 0.6)], -155)
    # Arm sections wrap continuously through the elbow. The last three sites control twist.
    for s in (".L", ".R"):
        sh, el, wr = (Vector(g[k + s]) for k in ("shoulder", "elbow", "wrist"))
        # Keep the elbow gently rounded where the hand returns toward the shaft.
        samples = [sh.lerp(el, t) for t in (-0.12, -0.04, 0.10, 0.38, 0.68, 0.85)]
        samples += [
            el + (sh - el) * 0.15 * (1 - t) ** 2 + (wr - el) * 0.25 * t * t for t in (0.25, 0.5, 0.75, 1.0)
        ]
        samples += [el.lerp(wr, t) for t in (0.48, 0.68, 0.83, 1.0)]
        profile = [31, 47, 53, 47, 41, 38, 37, 36, 36, 37, 40, 40, 38, 33]
        if s == ".R":
            # Replace the sharply folded elbow by two overlapping, capped muscle volumes.
            p.sweep(
                "arm" + s,
                skinmat,
                "upper_arm" + s,
                [sh.lerp(el, t) for t in (-0.07, 0.1, 0.38, 0.77, 1.0)],
                [0.035, 0.048, 0.047, 0.039, 0.035],
            )
            p.ball("olecranon" + s, skinmat, "upper_arm" + s, (2251, 1184, 7), (36, 36, 37))
            p.sweep(
                "forearm" + s,
                skinmat,
                fit(*twist[s]),
                [el.lerp(wr, t) for t in (0, 0.23, 0.55, 0.76, 1.0)],
                [0.034, 0.039, 0.042, 0.04, 0.036],
            )
        else:
            p.sweep(
                "arm" + s,
                skinmat,
                fit("upper_arm" + s, *twist[s]),
                samples,
                [x * 0.001 for x in profile],
                n=28,
            )
    p.trace(
        "elbow.crease",
        "ink:AC715A",
        "upper_arm.L",
        [(2569, 1175, 0.5), (2584, 1166, 2), (2607, 1158, 0.5)],
        -194,
    )
    # Sleeveless dark lining and distressed shoulder chevrons.
    p.trace(
        "armhole",
        "cloth:2C3746",
        "upper_arm.L",
        [(2569, 960, 16), (2524, 963, 24), (2497, 998, 22), (2507, 1038, 18), (2528, 1069, 3)],
        -117,
    )
    emblem = [
        (2528, 992),
        (2544, 1002),
        (2540, 987),
        (2551, 1007),
        (2566, 999),
        (2558, 1018),
        (2586, 1031),
        (2560, 1030),
        (2548, 1059),
        (2548, 1033),
        (2528, 1020),
    ]
    arm = p.asset.parts["arm.L"]

    def arm_d(x, y):
        hit, loc, _, _ = arm.ray_cast(pt(x, y, -700), (0, 1, 0))
        if not hit:
            raise ValueError(f"tattoo outside arm at {x} {y}")
        return loc.y * 1000 - 1.8

    p("brand", D.applique, "ink:986E54", "upper_arm.L", emblem, arm_d, 2.0, samples=2, tension=0.75)
    p.trace(
        "brand.arc",
        "ink:A67C60",
        "upper_arm.L",
        [(2544, 999, 0.4), (2564, 994, 3), (2582, 1006, 2), (2588, 1023, 0.3)],
        arm_d,
    )
    p.trace(
        "brand.tail",
        "ink:996B52",
        "upper_arm.L",
        [(2571, 1052, 0.4), (2582, 1046, 3), (2586, 1033, 0.4)],
        arm_d,
    )
    a, bw = (Vector(g[k + ".L"]) for k in ("elbow", "wrist"))
    for i, (start, end, rad, col) in enumerate(
        [
            (0.26, 0.54, 0.045, "6F503A"),
            (0.49, 0.68, 0.046, "78573B"),
            (0.65, 0.82, 0.044, "584233"),
            (0.79, 1.13, 0.043, "664631"),
        ]
    ):
        p.rod("cuff." + str(i), col, twist[".L"][min(i, 2)], a.lerp(bw, start), a.lerp(bw, end), rad)

    # Long fabric panels, all driven by the same three consecutive joints.
    scarf = fit("scarf.0", "scarf.1", "scarf.2")
    from . import sleepy_scarf

    sleepy_scarf.create(p, scarf)


def boots(p):
    for side, sign, ax, ay, fx, fy in [(".R", -1, 2347, 99, 2271, 27), (".L", 1, 2631, -107, 2685, -186)]:
        _boot(p, side, sign, ax, ay, fx, fy)


def _boot(p, side, sign, ax, ay, fx, fy):
    foot = "foot" + side
    # A rotated footprint, rounded toe in front of a higher instep.
    a = sign * 0.79

    def last(tag, mat, levels):
        rings = []
        for z, t, rx, ry in reversed(levels):
            ring = []
            for i in range(36):
                u, v = cos(tau * i / 36), sin(tau * i / 36)
                x = rx * u * (1 - v * 0.22)
                d = v * ry
                # Keep the contact patch flat; curl the toe and cant the strap.
                lift = 0.0
                if tag in {"sole", "tread", "leather", "boot.toe"} and z > 1900:
                    lift = 13 * max(0, -v - 0.22) ** 2 + 4 * max(0, v - 0.5) ** 2
                if tag == "boot.strap":
                    lift = 24 * v
                ring.append(
                    pt(
                        ax + (fx - ax) * t + x * cos(a) - d * sin(a),
                        z - lift,
                        ay + (fy - ay) * t + x * sin(a) + d * cos(a),
                    )
                )
            rings.append(ring)
        return p(tag + side, geometry.loft, mat, foot, rings)

    last(
        "tread",
        "332C28",
        [(2015, 1, 119, 188), (2030, 1, 126, 196), (2064, 1, 123, 195), (2070, 1, 117, 189)],
    )
    wall = last(
        "sole",
        "9D8C78",
        [(2024, 1, 123, 197), (2031, 1, 129, 198), (2057, 1, 127, 198), (2064, 1, 125, 194)],
    )
    last(
        "leather",
        "494032",
        [
            (1793, 0, 81, 85),
            (1819, 0, 91, 91),
            (1884, 0, 94, 98),
            (1921, 0.17, 106, 121),
            (1965, 0.52, 117, 146),
            (2004, 0.82, 123, 171),
            (2036, 0.99, 119, 187),
        ],
    )
    last(
        "boot.strap",
        "6F4836",
        [
            (1880, 0.1, 94, 130),
            (1887, 0.15, 108, 143),
            (1920, 0.30, 117, 159),
            (1932, 0.38, 118, 161),
            (1938, 0.43, 115, 156),
        ],
    )
    toe = last(
        "boot.toe",
        "58513C",
        [
            (1914, 1.48, 17, 18),
            (1918, 1.49, 49, 49),
            (1930, 1.50, 77, 81),
            (1946, 1.53, 98, 96),
            (1975, 1.55, 117, 114),
            (2002, 1.56, 125, 128),
            (2019, 1.56, 123, 130),
            (2026, 1.56, 117, 127),
        ],
    )
    p.shell(
        "boot.band" + side,
        "332F2B",
        foot,
        [
            (ax, 1835, ay, 96, 100, -sign * 0.11),
            (ax, 1847, ay, 104, 107, -sign * 0.11),
            (ax, 1885, ay, 103, 106, -sign * 0.11),
            (ax, 1893, ay, 97, 101, -sign * 0.11),
        ],
        segments=32,
    )
    p.shell(
        "boot.fold" + side,
        "4F4635",
        foot,
        [
            (ax, 1761, ay, 110, 116, -sign * 0.20),
            (ax, 1769, ay, 115, 118, -sign * 0.20),
            (ax, 1791, ay, 108, 112, -sign * 0.20),
            (ax, 1824, ay, 94, 94, -sign * 0.18),
        ],
        segments=32,
    )
    p.shell(
        "boot.rim" + side,
        "302B22",
        foot,
        [
            (ax, 1755, ay, 109, 117, -sign * 0.20),
            (ax, 1761, ay, 115, 120, -sign * 0.20),
            (ax, 1767, ay, 114, 118, -sign * 0.20),
        ],
        segments=32,
    )
    studx = ax - 74 * sign
    p.disk("boot.lock" + side, "metal:666069", foot, (studx, 1858, ay - 83), 30, 28)
    p.disk("boot.pin" + side, "metal:7D7880", foot, (studx, 1858, ay - 100), 22, 10)
    p.trace(
        "boot.nick" + side,
        "ink:A9A098",
        foot,
        [(studx - 16, 1853, 0.6), (studx - 8, 1844, 3), (studx + 7, 1842, 0.6)],
        ay - 106,
    )

    # Place scuffs and tread seams directly on curved, rotated toe and sole.
    def mark(o, name, mat, xz):
        def depth(x, y):
            hit, loc, _, _ = o.ray_cast(pt(x, y, -900), (0, 1, 0))
            if not hit:
                raise ValueError(f"boot detail misses {o.name} {x},{y}")
            return loc.y * 1000 - 1

        p.trace(name + side, mat, foot, xz, depth, flatten=0.33, segments=8, samples=3)

    tx = ax + (fx - ax) * 1.58
    mark(
        toe,
        "toe.highlight",
        "ink:9C8C63",
        [(tx - 36, 1959, 0.3), (tx - 24, 1953, 5), (tx - 3, 1949, 0.3)],
    )
    mark(toe, "toe.scar", "ink:413926", [(tx - 3, 1997, 0.5), (tx + 11, 1994, 2.3), (tx + 25, 1987, 0.5)])
    mark(toe, "toe.scuff", "ink:827758", [(tx + 22, 2001, 0.2), (tx + 43, 1993, 2.3)])
    for i in range(-5, 6):
        x = fx + 22 * i
        mark(wall, "sole.groove." + str(i), "ink:6E6156", [(x, 2033, 1.1), (x + 3, 2058, 2.1)])


SIDES = [(".R", -1), (".L", 1)]


def cargo(p):
    for side, sign in SIDES:
        path = (
            [
                (2527, 1364, -12, 52, 49),
                (2553, 1484, -29, 63, 58),
                (2597, 1611, -76, 59, 61),
                (2607, 1683, -87, 60, 64),
                (2623, 1764, -100, 75, 73),
                (2631, 1818, -107, 76, 73),
            ]
            if sign == 1
            else [
                (2355, 1343, 60, 51, 50),
                (2347, 1485, 73, 63, 65),
                (2346, 1573, 86, 58, 62),
                (2344, 1693, 90, 62, 65),
                (2347, 1779, 97, 73, 72),
                (2347, 1817, 101, 74, 75),
            ]
        )
        p.shell(
            "gaiter" + side,
            "635145",
            lambda o, side=side: skin.chain_weights(o, p.asset.rig, ["thigh" + side, "shin" + side]),
            path,
            samples=2,
            segments=24,
        )
        shin = "shin" + side
        x, v, d = path[2][:3]
        p.shell(
            "knee.strap" + side,
            "483328",
            shin,
            [(x, v - 25, d, 67, 67), (x, v + 23, d, 67, 68)],
            segments=24,
        )
        p.disk("knee.guard" + side, "metal:434049", shin, (x, v, d - 66), 57, 23)
        p.ball("knee" + side, "metal:726E79", shin, (x, v, d - 83), (52, 18, 52))
        p.trace(
            "knee.glint" + side,
            "ink:ADB0AC",
            shin,
            [(x - 30, v + 1, 0.4), (x - 9, v - 18, 6), (x + 14, v - 30, 0.5)],
            d - 102,
        )
        p.trace(
            "knee.nick" + side,
            "ink:3E3644",
            shin,
            [(x - 21, v + 13, 1), (x + 10, v + 3, 4), (x + 25, v - 4, 0.5)],
            d - 103,
        )
        p.trace(
            "trouser.seam" + side,
            "ink:453933",
            shin,
            [(x + 15, v + 63, 1), (x + 22, v + 123, 2.6), (x + 20, v + 188, 0.4)],
            d - 64,
        )
    h = "hips"
    p.shell(
        "skirt.lining",
        "EFE0C8",
        h,
        [
            (2454, 1417, 39, 166, 142, 0.06),
            (2453, 1472, 44, 181, 155, 0.068),
            (2450, 1494, 44, 147, 146, 0.059),
        ],
        segments=40,
    )
    p.shell(
        "skirt",
        "cloth:385458",
        h,
        [
            (2451, 1274, 16, 117, 107, 0.07),
            (2451, 1333, 31, 169, 139, 0.06),
            (2454, 1422, 47, 190, 168, 0.069),
            (2453, 1453, 45, 185, 169, 0.07),
            (2453, 1471, 38, 139, 156, 0.03),
        ],
        samples=3,
        segments=48,
    )
    p.trace(
        "skirt.crease",
        "ink:263A3C",
        h,
        [(2351, 1420, 1), (2382, 1432, 2), (2433, 1451, 1.6), (2473, 1448, 0.4)],
        -124,
    )
    p.trace("skirt.fold", "ink:2B4041", h, [(2507, 1392, 0.3), (2531, 1373, 2.4), (2543, 1358, 0.5)], -110)
    for i in range(4):
        p.trace(
            "stitch." + str(i),
            "ink:C2955F",
            h,
            [(2372, 1369 + i * 16, 1.1), (2371, 1376 + i * 16, 1.6)],
            -101 - i * 2,
        )
    p.shell(
        "belt",
        "52392F",
        h,
        [
            (2451, 1241, 10, 132, 99, 0.082),
            (2451, 1249, 10, 136, 109, 0.082),
            (2451, 1300, 10, 149, 118, 0.066),
            (2451, 1313, 10, 151, 116, 0.066),
        ],
        segments=36,
    )
    p.shell(
        "belt.edge",
        "35251F",
        h,
        [(2452, 1258, 9, 140, 113, 0.06), (2452, 1266, 9, 142, 114, 0.06)],
        segments=36,
    )
    for i in range(4):
        p.disk("belt.hole" + str(i), INK, h, (2444 + i * 16, 1283 + i, -108), 3.5, 4, 10)
    p.slab(
        "pouch",
        "693B2E",
        h,
        [(2471, 1304), (2517, 1281), (2541, 1276), (2550, 1318), (2525, 1353), (2497, 1355)],
        -123,
        44,
        0.11,
        samples=2,
    )
    p.slab(
        "chisel",
        "metal:595569",
        h,
        [(2462, 1223), (2493, 1210), (2520, 1282), (2492, 1296)],
        -121,
        23,
        0.06,
        samples=1,
    )
    p.trace("chisel.glint", "ink:DFD5AD", h, [(2473, 1224, 2), (2481, 1225, 3), (2492, 1219, 0.3)], -134)
    p.trace("chisel.edge", "ink:969693", h, [(2476, 1231, 0.5), (2487, 1251, 3), (2500, 1280, 0.4)], -134)
    p.band("buckle", "metal:DCA44B", h, pt(2429, 1347, -115), pt(2429, 1347, -132), 0.044, 0.028, 32)
    p.slab(
        "hanger",
        "5A3828",
        h,
        [(2379, 1257), (2413, 1250), (2439, 1333), (2412, 1347)],
        -117,
        35,
        0.08,
        samples=2,
    )
    p.ball("rivet", "metal:FABD4E", h, (2420, 1337, -140), (14, 10, 14))
    p.ball("rivet.glint", "ink:FFF1A1", h, (2417, 1331, -148), (5, 2, 3), 12)
    p.slab(
        "tool.flap",
        "cloth:414863",
        h,
        [
            (2277, 1330),
            (2337, 1348),
            (2320, 1487),
            (2323, 1569),
            (2287, 1641),
            (2259, 1637),
            (2264, 1563),
            (2273, 1472),
        ],
        -42,
        40,
        0.13,
        samples=3,
    )
    p.trace("tool.flap.fold", "ink:2C3042", h, [(2282, 1395, 0.5), (2292, 1500, 5), (2281, 1619, 0.4)], -63)
    p.ball("holster", "553727", h, (2314, 1325, -43), (86, 79, 82), 24)
    p.turned(
        "drill.casing",
        "555878",
        h,
        pt(2328, 1311, -53),
        [(0, 0.065), (0.025, 0.074), (0.08, 0.071), (0.1, 0.064)],
        (-0.75, -0.52, -0.41),
    )
    p.turned(
        "drill.rim",
        "342728",
        h,
        pt(2328, 1311, -53),
        [(0.071, 0.071), (0.08, 0.076), (0.097, 0.074), (0.108, 0.063)],
        (-0.75, -0.52, -0.41),
    )
    p.turned(
        "drill.bit",
        "metal:7395AE",
        h,
        pt(2328, 1311, -53),
        [(0.1, 0.051), (0.113, 0.052), (0.123, 0.036), (0.223, 0.002)],
        (-0.75, -0.52, -0.41),
    )
    p.trace("bit.line", "ink:A9D0D9", h, [(2230, 1376, 1), (2181, 1394, 2.4)], -166)


def animate(a):
    r = a.rig
    animation.clip(r, "Sleepy.Drift")

    # Breath is carried through the chest. The hand and staff share the same pivot.
    def keys(bone, triples):
        pose(r, bone, [(1, (0, 0, 0)), *triples, (73, (0, 0, 0))])

    keys("chest", [(19, (-1.3, 0.9, 0.8)), (41, (1.2, -1.1, -0.9)), (56, (0.1, 0.5, 0))])
    keys(
        "head",
        [(16, (-1.0, 1.2, 0.4)), (36, (3.0, -2.0, -1.0)), (42, (3.3, -2.9, -0.9)), (63, (-0.3, 0.4, 0.2))],
    )
    keys("upper_arm.L", [(23, (-2.5, 0.8, 1.0)), (48, (1.2, -1.4, -0.3))])
    pose(r, "forearm.L", [(1, (0, 0, 0)), (24, (0, 5, 0)), (47, (0, -4, 0)), (73, (0, 0, 0))], local=True)
    keys("hand.L", [(20, (0, -3, 0)), (44, (0, 2, 0.5)), (63, (0, -1, 0.1))])
    for i in range(3):
        keys(f"claw.{i}", [(38 + 2 * i, (0, (-1 if i == 0 else 1) * 4, 0)), (53 + 2 * i, (0, -2, 0))])
    for i in range(3):
        keys(
            f"scarf.{i}",
            [(14 + 4 * i, (2, -2, 1.5)), (36 + 4 * i, (-1, 3, -2.0)), (58 + 3 * i, (1, -1, 0))],
        )
    keys("horn", [(29, (0, -2, 0.5)), (43, (0, 4, 0.5)), (49, (0, -2, 0)), (54, (0, 1, 0))])
    for f, value in [
        (1, 1.0),
        (9, 0.91),
        (22, 0.56),
        (30, 0.62),
        (42, 1.05),
        (51, 0.93),
        (63, 1.0),
        (73, 1.0),
    ]:
        animation.key(r, "bubble", f, scale=(value,) * 3)
    for f, value in [(1, 1.0), (18, 0.83), (41, 1.13), (63, 1.03), (73, 1.0)]:
        animation.key(r, "drop", f, scale=(1, value, 1))
    animation.loop(r)


def create(asset, materials):
    from . import sleepy_mouse, sleepy_hands, sleepy_tool, sleepy_back, ink

    g, twist = skeleton(asset, sleepy_hands.CLAWS)
    p = Detail(asset, materials)
    with asset.batch():
        face(p)
        helmet(p)
        bubble(p)
        outfit(p, g, twist)
        cargo(p)
        boots(p)
        sleepy_back.tailor(p)
        sleepy_hands.create(asset, materials)
        sleepy_tool.create(asset, materials)
        sleepy_mouse.create(asset, materials)
    ink.finish(materials)
    animate(asset)


def check(asset):
    r = asset.rig
    frames = range(1, 74)
    poses = animation.sample(r, frames, bones=("hand.R", "staff", "foot.R", "foot.L"))
    errors = {"grip_slip_m": 0.0, "sole_slip_m": 0.0, "loop_seam": 0.0}
    for part in ("foot.L", "foot.R"):
        local = r.data.bones[part].matrix_local.inverted() @ Vector(pt(2460, 2070, 0))
        errors["sole_slip_m"] = max(
            errors["sole_slip_m"],
            max((p[part] @ local - poses[1][part] @ local).length for p in poses.values()),
        )
    for p in poses.values():
        o = p["staff"].translation
        hand = (
            p["hand.R"] @ r.data.bones["hand.R"].matrix_local.inverted() @ r.data.bones["staff"].head_local
        )
        errors["grip_slip_m"] = max(errors["grip_slip_m"], (o - hand).length)
    loop = animation.sample(r, [1, 73])
    errors["loop_seam"] = max(
        abs(n) for bone, m in loop[1].items() for row in (m - loop[73][bone]) for n in row
    )
    return {"ok": max(errors.values()) < 1e-5, "samples": len(poses), **errors}
