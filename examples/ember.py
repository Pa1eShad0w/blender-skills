"""Ember, a courier fox. A six-bone brush, mobile ears and planted paws."""

from mathutils import Vector
from blender_primitives import animation, profiles, skin, surface
from .common import Parts, pose


def create(asset, materials):
    g = profiles.bilateral(
        {
            "pelvis": (0, 0.22, 0.43),
            "chest": (0, -0.152, 0.47),
            "jaw": (0, -0.26, 0.65),
            "snout": (0, -0.56, 0.68),
            "ear.L": (0.158, -0.27, 0.88),
            "ear_tip.L": (0.245, -0.215, 1.17),
            "shoulder.L": (0.103, -0.165, 0.463),
            "elbow.L": (0.108, -0.105, 0.281),
            "carpus.L": (0.112, -0.184, 0.081),
            "foretip.L": (0.112, -0.303, 0),
            "hip.L": (0.111, 0.208, 0.43),
            "knee.L": (0.125, 0.145, 0.255),
            "hock.L": (0.134, 0.284, 0.164),
            "ankle.L": (0.136, 0.242, 0.076),
            "hindtip.L": (0.136, 0.123, 0),
        }
    )
    tail = [
        (0, 0.223, 0.43),
        (0.032, 0.406, 0.444),
        (0.065, 0.585, 0.50),
        (0.096, 0.73, 0.64),
        (0.11, 0.805, 0.85),
        (0.072, 0.776, 1.046),
        (-0.02, 0.667, 1.207),
    ]
    r = asset.skeleton(profiles.quadruped(g, tail))
    p = Parts(asset, materials)
    p.sweep(
        "barrel",
        "fox",
        "back",
        [
            (0, y, z)
            for y, z in [
                (-0.249, 0.46),
                (-0.188, 0.442),
                (-0.104, 0.42),
                (0.046, 0.426),
                (0.213, 0.41),
                (0.28, 0.42),
                (0.351, 0.409),
            ]
        ],
        [
            (0.112, 0.117),
            (0.18, 0.171),
            (0.187, 0.197),
            (0.167, 0.15),
            (0.192, 0.19),
            (0.175, 0.144),
            (0.085, 0.08),
        ],
        up=(1, 0, 0),
        n=28,
    )
    p.oval("ruff", "milk", "neck", (0, -0.217, 0.492), (0.169, 0.145, 0.214), 26)
    p.oval("collar", "coat", "neck", (0, -0.202, 0.569), (0.206, 0.189, 0.091))
    p.rod("tag", "brass", "neck", (0, -0.377, 0.499), (0, -0.399, 0.499), 0.059, 8)
    p.rod("tag.inlay", "mint", "neck", (0, -0.397, 0.499), (0, -0.403, 0.499), 0.031, 8)

    # Intermediate rings keep the painted tip independent of UVs.
    tail_path, widths = [], [0.043, 0.077, 0.126, 0.155, 0.157, 0.112, 0.006]
    radii = []
    for i in range(len(tail) - 1):
        a, b = Vector(tail[i]), Vector(tail[i + 1])
        tail_path.extend([a, (a + b) / 2])
        radii.extend([widths[i], (widths[i] + widths[i + 1]) * 0.525])
    obj = p.sweep(
        "brush",
        "fox",
        lambda o: skin.chain_weights(o, r, [f"tail.{i:02d}" for i in range(6)]),
        tail_path + [tail[-1]],
        radii + [widths[-1]],
        n=24,
        up=(1, 0, 0),
    )
    surface.assign(
        obj,
        materials["milk"],
        [i * 24 + j for i in range(8, 12) for j in range(24) if i > 8 or (j % 4 in (1, 2))] + [289],
    )
    for s, side in [(1, ".L"), (-1, ".R")]:

        def pt(x, y, z, s=s):
            return s * x, y, z

        for label, nodes, bones, widths, end, x, y in [
            (
                "fore",
                ("shoulder", "elbow", "carpus"),
                ("front_upper", "front_lower"),
                [0.075, 0.078, 0.056, 0.044, 0.042],
                "front_paw",
                0.112,
                -0.214,
            ),
            (
                "hind",
                ("hip", "knee", "hock", "ankle"),
                ("thigh", "shin", "metatarsal"),
                [0.099, 0.107, 0.079, 0.062, 0.049, 0.044, 0.041],
                "rear_paw",
                0.136,
                0.209,
            ),
        ]:
            pts = [Vector(g[n + side]) for n in nodes]
            pts = [v for a, b in zip(pts, pts[1:]) for v in (a, (a + b) / 2)] + [pts[-1]]
            leg = p.sweep(
                label + side,
                "fox",
                lambda o, side=side, bones=bones: skin.chain_weights(o, r, [b + side for b in bones]),
                pts,
                widths,
                n=16,
                up=(1, 0, 0),
            )
            surface.assign(
                leg,
                materials["hair"],
                list(range(16 * (len(pts) - 3), 16 * (len(pts) - 1))) + [16 * (len(pts) - 1) + 1],
            )
            p.oval(label + ".paw" + side, "hair", end + side, pt(x, y, 0.058), (0.072, 0.099, 0.058))
            p.oval(
                label + ".socks" + side, "milk", end + side, pt(x, y - 0.055, 0.044), (0.068, 0.071, 0.044)
            )
        ear = "ear" + side
        outer = p.sweep(
            "flag" + side,
            "fox",
            ear,
            [
                pt(0.144, -0.262, 0.857),
                pt(0.169, -0.26, 0.955),
                pt(0.214, -0.232, 1.088),
                pt(0.244, -0.218, 1.157),
                pt(0.245, -0.216, 1.167),
            ],
            [(0.125, 0.074), (0.125, 0.079), (0.068, 0.051), (0.022, 0.023), (0.008, 0.01)],
            up=(1, 0, 0),
        )
        surface.assign(outer, materials["hair"], list(range(40, 80)) + [81])
        p.sweep(
            "ear.inner" + side,
            "blush",
            ear,
            [pt(0.156, -0.322, 0.942), pt(0.179, -0.324, 0.993), pt(0.224, -0.278, 1.11)],
            [(0.081, 0.019), (0.075, 0.018), (0.004, 0.006)],
            up=(1, 0, 0),
        )
        p.oval("cheek" + side, "milk", "head", pt(0.138, -0.38, 0.688), (0.147, 0.141, 0.091))
        p.line(
            "tuft" + side,
            "milk",
            "head",
            [
                pt(0.157, -0.343, 0.685),
                pt(0.255, -0.345, 0.683),
                pt(0.28, -0.328, 0.694),
                pt(0.342, -0.30, 0.743),
            ],
            [0.145, 0.004],
            thickness=0.76,
            up=(0, 0, 1),
            segments=16,
        )
        p.oval("eye" + side, "ink", "head", pt(0.127, -0.525, 0.774), (0.041, 0.021, 0.051), 20)
        p.oval("iris" + side, "copper", "head", pt(0.125, -0.542, 0.756), (0.024, 0.006, 0.016), 16)
        p.oval("shine" + side, "white", "head", pt(0.118, -0.544, 0.793), (0.011, 0.005, 0.012), 12)
        p.line(
            "lash" + side,
            "ink",
            "head",
            [
                pt(0.138, -0.53, 0.8),
                pt(0.163, -0.52, 0.798),
                pt(0.18, -0.507, 0.81),
                pt(0.185, -0.501, 0.82),
            ],
            [0.023, 0.003],
            steps=6,
        )
        p.line(
            "brow" + side,
            "milk",
            "head",
            [
                pt(0.084, -0.522, 0.84),
                pt(0.103, -0.515, 0.859),
                pt(0.14, -0.497, 0.87),
                pt(0.153, -0.487, 0.859),
            ],
            [0.026, 0.012],
            steps=7,
        )
        p.oval("muzzle" + side, "milk", "head", pt(0.044, -0.537, 0.689), (0.092, 0.091, 0.064), 22)
        p.line(
            "smile" + side,
            "hair",
            "head",
            [
                (0, -0.627, 0.68),
                pt(0.011, -0.628, 0.664),
                pt(0.032, -0.632, 0.656),
                pt(0.061, -0.625, 0.676),
            ],
            [0.009, 0.003],
            steps=7,
            segments=8,
        )
    p.oval("head", "fox", "head", (0, -0.288, 0.773), (0.298, 0.263, 0.22), 36)
    p.oval("nose", "rubber", "head", (0, -0.626, 0.714), (0.053, 0.037, 0.035))
    p.oval("nose.spark", "chrome", "head", (-0.013, -0.658, 0.727), (0.013, 0.004, 0.005), 12)
    p.line(
        "blaze",
        "milk",
        "head",
        [(0, -0.523, 0.87), (0, -0.543, 0.83), (0, -0.547, 0.753), (0, -0.566, 0.72)],
        [0.008, 0.077],
        thickness=0.44,
        up=(1, 0, 0),
        segments=16,
    )

    animation.clip(r, "Ember.Listen")
    pose(
        r,
        "head",
        [
            (1, (-6, 4, 0)),
            (15, (-4, 0, -8)),
            (25, (-14, -12, 20)),
            (42, (-10, -8, 17)),
            (57, (-6, 8, -5)),
            (73, (-6, 4, 0)),
        ],
    )
    for i in range(6):
        pose(
            r,
            f"tail.{i:02d}",
            [
                (f, (2 * dx, dy, dx * 6))
                for f, dx, dy in [
                    (1, 0, 0),
                    (11 + i, 1, 4),
                    (29 + i, -1, -4),
                    (45 + i, 1, 4),
                    (61 + i, -0.6, -2),
                    (73, 0, 0),
                ]
            ],
        )
    for suffix, side in ((".L", 1), (".R", -1)):
        pose(
            r,
            "ear" + suffix,
            [
                (1, (0, 0, 0)),
                (13 + side * 2, (12, side * 13, 0)),
                (20, (-4, -side * 5, 0)),
                (30, (0, 0, 0)),
                (73, (0, 0, 0)),
            ],
        )
    animation.loop(r)


def check(asset):
    per_paw = {
        b + s: animation.contact(asset.rig, b + s, range(1, 74))
        for b in ("front_paw", "rear_paw")
        for s in (".L", ".R")
    }
    return {"ok": all(v["ok"] for v in per_paw.values()), "contacts": per_paw}
