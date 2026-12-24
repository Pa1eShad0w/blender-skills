"""Piper, an original field courier with hand-drawn hair strokes and a wave."""

from math import cos, sin, tau, sqrt, radians
from mathutils import Vector
from blender_primitives import animation, geometry, profiles, rig, skin, surface, motion
from .common import Parts, pose

SIDES = [(1, ".L"), (-1, ".R")]


def guides():
    return profiles.bilateral(
        {
            "pelvis": (0, 0, 0.75),
            "waist": (0, 0, 0.954),
            "chest": (0, 0, 1.13),
            "throat": (0, 0, 1.31),
            "jaw": (0, 0, 1.433),
            "crown": (0, 0, 1.981),
            "hip.L": (0.105, 0, 0.79),
            "knee.L": (0.125, -0.03, 0.465),
            "ankle.L": (0.144, 0, 0.143),
            "ball.L": (0.144, -0.128, 0.048),
            "toe.L": (0.144, -0.19, 0.0),
            "collar.L": (0.035, 0, 1.237),
            "shoulder.L": (0.205, 0, 1.244),
            "elbow.L": (0.337, -0.036, 1.007),
            "wrist.L": (0.418, -0.096, 0.765),
            "tip.L": (0.467, -0.135, 0.613),
        }
    )


def uniform(p, g, r):
    def layers(tag, mat, bone, levels):
        return p.sweep(
            tag,
            mat,
            bone,
            [(0, 0, z) for z, x, y in levels],
            [(x, y) for z, x, y in levels],
            n=32,
            up=(1, 0, 0),
        )

    def body(obj):
        return skin.chain_weights(obj, r, ["hips", "spine", "chest"], smooth=True)

    layers(
        "coat",
        "coat",
        body,
        [
            (0.668, 0.255, 0.201),
            (0.70, 0.26, 0.20),
            (0.93, 0.175, 0.14),
            (1.01, 0.169, 0.137),
            (1.172, 0.218, 0.164),
            (1.23, 0.229, 0.151),
            (1.284, 0.158, 0.113),
            (1.291, 0.112, 0.096),
        ],
    )
    layers("lining", "blue", "hips", [(0.627, 0.222, 0.177), (0.659, 0.259, 0.199), (0.69, 0.25, 0.192)])
    layers("piping", "brass", "hips", [(0.676, 0.259, 0.205), (0.695, 0.262, 0.204)])
    layers("belt", "hair", "spine", [(0.915, 0.19, 0.151), (0.976, 0.183, 0.146)])
    p.plate(
        "buckle",
        "brass",
        "spine",
        (0, -0.157, 0.947),
        [(-0.051, 0), (0, -0.044), (0.051, 0), (0, 0.044)],
        0.022,
    )
    p.plate(
        "gem",
        "mint",
        "spine",
        (0, -0.171, 0.947),
        [(-0.027, 0), (0, -0.024), (0.027, 0), (0, 0.024)],
        0.012,
    )
    p.line(
        "zip",
        "brass",
        "chest",
        [(0, -0.14, 0.971), (0, -0.162, 1.065), (0, -0.175, 1.18), (0, -0.157, 1.272)],
        0.014,
    )
    for i in range(3):
        for side, label in SIDES:
            p.rod(
                f"stud{i}{label}",
                "brass",
                "chest",
                (0.054 * side, -0.13, 1.03 + i * 0.072),
                (0.054 * side, -0.164, 1.03 + i * 0.072),
                0.013,
                12,
            )
    p.rod("neck", "skin", "neck", g["throat"], (0, 0, 1.53), 0.094)
    layers(
        "cowl",
        "flame",
        "chest",
        [(1.22, 0.187, 0.156), (1.256, 0.254, 0.197), (1.302, 0.232, 0.178), (1.356, 0.17, 0.154)],
    )
    layers(
        "scarf", "vermilion", "chest", [(1.305, 0.197, 0.155), (1.342, 0.213, 0.173), (1.382, 0.19, 0.156)]
    )
    p.line(
        "scarf.tail",
        "flame",
        "chest",
        [(-0.11, 0.04, 1.29), (-0.35, 0.12, 1.33), (-0.458, 0.185, 1.10), (-0.619, 0.19, 1.19)],
        [0.134, 0.079],
        up=(0, 0, 1),
        thickness=0.28,
        twist=0.51,
    )
    p.line(
        "scarf.ribbon",
        "vermilion",
        "chest",
        [(-0.14, 0.048, 1.285), (-0.31, 0.17, 1.35), (-0.45, 0.178, 1.04), (-0.496, 0.10, 1.034)],
        [0.119, 0.045],
        up=(0, 0, 1),
        thickness=0.27,
        twist=0.23,
    )
    p.rod("brooch", "brass", "chest", (0, -0.166, 1.26), (0, -0.209, 1.26), 0.05, 8)
    p.rod("brooch.stone", "glass", "chest", (0, -0.207, 1.26), (0, -0.221, 1.26), 0.032, 8)
    p.oval("brooch.light", "lamp", "chest", (0, -0.22, 1.26), (0.016, 0.006, 0.016), 12)
    for sign, side in SIDES:

        def pt(x, y, z, sign=sign):
            return (x * sign, y, z)

        p.line(
            "seam" + side,
            "blue",
            "hips",
            [
                pt(0.069, -0.135, 0.924),
                pt(0.076, -0.151, 0.846),
                pt(0.104, -0.18, 0.75),
                pt(0.14, -0.168, 0.69),
            ],
            0.015,
        )
        foot = "foot" + side
        hip, knee, ankle = [Vector(g[k + side]) for k in ("hip", "knee", "ankle")]
        leg = [
            hip,
            hip.lerp(knee, 0.3),
            hip.lerp(knee, 0.69),
            hip.lerp(knee, 0.91),
            knee,
            knee.lerp(ankle, 0.14),
            knee.lerp(ankle, 0.33),
            knee.lerp(ankle, 0.65),
            ankle,
        ]
        p.sweep(
            "legging" + side,
            "rubber",
            lambda obj, side=side: skin.chain_weights(obj, r, ["thigh" + side, "shin" + side]),
            leg,
            [0.104, 0.1, 0.087, 0.079, 0.078, 0.079, 0.078, 0.063, 0.06],
        )
        p.sweep(
            "boot" + side,
            "hair",
            "shin" + side,
            [pt(0.144, 0, z) for z in (0.104, 0.175, 0.30, 0.344)],
            [0.093, 0.091, 0.099, 0.106],
        )
        for j, (color, z, h, rad) in enumerate(
            [("brass", 0.157, 0.019, 0.098), ("coat", 0.297, 0.063, 0.113), ("milk", 0.354, 0.024, 0.105)]
        ):
            p.rod(f"boot.band{j}" + side, color, "shin" + side, pt(0.144, 0, z), pt(0.144, 0, z + h), rad)
        p.sweep(
            "sole" + side,
            "rubber",
            foot,
            [pt(0.144, -0.043, z) for z in (0.0, 0.024, 0.057)],
            [(0.10, 0.151), (0.112, 0.161), (0.112, 0.157)],
            up=(1, 0, 0),
        )
        p.oval("shoe" + side, "hair", foot, pt(0.144, -0.047, 0.085), (0.11, 0.157, 0.084))
        p.oval("toecap" + side, "copper", foot, pt(0.144, -0.134, 0.077), (0.094, 0.078, 0.059))
        p.rod(
            "boot.stud" + side, "brass", "shin" + side, pt(0.198, 0, 0.331), pt(0.267, 0, 0.331), 0.028, 6
        )


def arms(p, g, r, rolls):
    for sign, side in SIDES:
        shoulder, elbow, wrist, tip = [Vector(g[k + side]) for k in ("shoulder", "elbow", "wrist", "tip")]
        upper, hand = "upper_arm" + side, "hand" + side
        p.oval("shoulder" + side, "blue", upper, shoulder, (0.103, 0.103, 0.104))
        p.sweep(
            "puff" + side,
            "milk",
            upper,
            [shoulder.lerp(elbow, t) for t in (0.01, 0.21, 0.53, 0.76, 0.97, 1.04)],
            [0.091, 0.117, 0.114, 0.107, 0.084, 0.064],
            n=24,
        )
        p.rod(
            "puff.band" + side, "gold", upper, shoulder.lerp(elbow, 0.68), shoulder.lerp(elbow, 0.78), 0.112
        )
        p.rod(
            "puff.welt" + side, "coat", upper, shoulder.lerp(elbow, 0.78), shoulder.lerp(elbow, 0.9), 0.108
        )
        p.oval("elbow" + side, "blue", upper, elbow, (0.074,) * 3)
        # The sleeve stripe makes roll distribution observable, even with flat colors.
        obj = p.sweep(
            "sleeve" + side,
            "coat",
            lambda obj, side=side: skin.chain_weights(obj, r, rolls[side]),
            [elbow.lerp(wrist, t / 10) for t in range(11)],
            [0.073, 0.076, 0.077, 0.077, 0.076, 0.074, 0.071, 0.067, 0.064, 0.061, 0.06],
            n=20,
            up=(0, -1, 0),
        )
        surface.assign(obj, p.mats["mint"], [i * 20 + j for i in range(10) for j in (19, 0)])
        p.rod(
            "bracer" + side,
            "brass",
            rolls[side][-1],
            elbow.lerp(wrist, 0.81),
            elbow.lerp(wrist, 0.96),
            0.078,
        )
        p.rod("cuff" + side, "hair", hand, elbow.lerp(wrist, 0.95), wrist.lerp(tip, 0.19), 0.069)
        p.sweep(
            "glove" + side,
            "hair",
            hand,
            [wrist.lerp(tip, t) for t in (0, 0.32, 0.51, 0.65)],
            [(0.051, 0.043), (0.069, 0.046), (0.068, 0.043), (0.061, 0.036)],
            up=(1, 0, 0),
        )
        d = (tip - wrist).normalized()
        u = (Vector((1, 0, 0)) - d * d.x).normalized() * sign
        for i, length in enumerate((0.92, 1.0, 0.97, 0.858)):
            off = (i - 1.5) * 0.031
            a = wrist.lerp(tip, 0.53) + off * u
            b = wrist.lerp(tip, length) + off * u * 1.15
            p.sweep(
                f"finger{i}" + side,
                "hair",
                hand,
                [a, a.lerp(b, 0.6), a.lerp(b, 0.92), b],
                [0.018, 0.017, 0.013, 0.007],
                n=10,
            )
        p.sweep(
            "thumb" + side,
            "hair",
            hand,
            [
                wrist.lerp(tip, 0.24) - u * 0.042,
                wrist.lerp(tip, 0.48) - u * 0.083,
                wrist.lerp(tip, 0.653) - u * 0.093,
            ],
            [0.028, 0.024, 0.014],
            n=12,
        )
        p.oval(
            "patch" + side,
            "brass",
            hand,
            wrist.lerp(tip, 0.37) + Vector((0, -0.039, 0)),
            (0.026, 0.011, 0.026),
            12,
        )


def face(p):
    def ring(z, rx, ry, y):
        return [(rx * cos(i * tau / 48), y + ry * sin(i * tau / 48), z) for i in range(48)]

    sections = [
        (1.365, 0.035, 0.04, -0.119),
        (1.385, 0.123, 0.11, -0.091),
        (1.424, 0.216, 0.191, -0.042),
        (1.487, 0.279, 0.241, -0.015),
        (1.557, 0.308, 0.27, 0),
        (1.656, 0.311, 0.272, 0),
        (1.742, 0.292, 0.263, 0),
        (1.829, 0.25, 0.218, 0),
        (1.906, 0.154, 0.14, 0),
        (1.934, 0.04, 0.048, 0),
    ]
    p("face", geometry.loft, "skin", "head", [ring(*row) for row in sections], front_chart=True)

    def conform(obj, offset, center=None, depth=None):
        # Lay eye graphics over the head profile instead of floating flat disks.
        for v in obj.data.vertices:
            x, y, z = v.co
            a, b = next((a, b) for a, b in zip(sections, sections[1:]) if a[0] <= z <= b[0])
            t = (z - a[0]) / (b[0] - a[0])
            rx, ry, cy = [u * (1 - t) + w * t for u, w in zip(a[1:], b[1:])]
            relief = ((y - center) / depth) * 0.0026 if center is not None else 0.0
            v.co.y = cy - ry * sqrt(max(0.001, 1 - (x / rx) ** 2)) - offset + relief
        obj.data.update()

    p.oval("hair.back", "hair", "head", (0, 0.079, 1.671), (0.35, 0.302, 0.334), 36)
    p.oval("hair.lower", "hair", "head", (0, 0.139, 1.493), (0.307, 0.197, 0.2), 28)
    for sign, side in SIDES:

        def t(x, y, z, sign=sign):
            return sign * x, y, z

        def eye(name, color, x, y, z, rx, ry, rz, n=20, *, side=side, t=t):
            layer = ["sclera", "iris", "turquoise", "iris.light", "pupil", "eye.star", "eye.spark"].index(
                name
            )
            obj = p.oval(name + side, color, "blink" + side, t(x, y, z), (rx, 0.0026, rz), n)
            conform(obj, 0.004 + layer * 0.0026, y, 0.0026)
            return obj

        eye("sclera", "paper", 0.124, -0.243, 1.561, 0.085, 0.031, 0.076, 28)
        eye("iris", "ink", 0.118, -0.265, 1.562, 0.056, 0.026, 0.076, 28)
        eye("turquoise", "coat", 0.118, -0.28, 1.553, 0.048, 0.016, 0.064, 24)
        eye("iris.light", "mint", 0.118, -0.291, 1.526, 0.037, 0.01, 0.028)
        eye("pupil", "ink", 0.116, -0.296, 1.57, 0.024, 0.009, 0.047)
        eye("eye.star", "white", 0.118 - sign * 0.017, -0.304, 1.598, 0.016, 0.007, 0.017, 16)
        eye("eye.spark", "white", 0.118 + sign * 0.024, -0.302, 1.536, 0.008, 0.005, 0.008, 12)

        def path(name, color, points, width, *, side=side, t=t, **kw):
            return p.line(
                name + side,
                color,
                ("blink" + side if name in ("lashes", "wing") else "head"),
                [t(*pt) for pt in points],
                width,
                **kw,
            )

        path(
            "lashes",
            "ink",
            [(0.04, -0.272, 1.573), (0.064, -0.296, 1.678), (0.174, -0.289, 1.649), (0.221, -0.223, 1.612)],
            [0.007, 0.031],
            steps=15,
        )
        path(
            "wing",
            "ink",
            [(0.188, -0.254, 1.627), (0.22, -0.23, 1.617), (0.229, -0.23, 1.627), (0.239, -0.202, 1.647)],
            [0.036, 0.0015],
            steps=7,
        )
        path(
            "brow",
            "hair",
            [(0.061, -0.274, 1.681), (0.12, -0.256, 1.715), (0.175, -0.227, 1.712), (0.196, -0.215, 1.686)],
            [0.015, 0.006],
            steps=9,
        )
        path(
            "blush",
            "blush",
            [(0.16, -0.218, 1.486), (0.184, -0.212, 1.49), (0.192, -0.202, 1.49), (0.209, -0.188, 1.492)],
            [0.015, 0.008],
            steps=6,
        )
        # Tapered elliptical locks, each still a separate editable cage.
        path(
            "bang",
            "hair",
            [(0.041, -0.156, 1.91), (0.173, -0.235, 1.86), (0.166, -0.268, 1.719), (0.243, -0.22, 1.609)],
            [0.189, 0.006],
            up=(1, 0, 0),
            thickness=0.46,
            segments=16,
            steps=16,
        )
        path(
            "sidelock",
            "lock",
            [(0.19, -0.134, 1.842), (0.323, -0.184, 1.757), (0.258, -0.184, 1.50), (0.255, -0.192, 1.36)],
            [0.156, 0.012],
            up=(1, 0, 0),
            thickness=0.76,
            steps=15,
            segments=16,
        )
        path(
            "side.highlight",
            "shine",
            [(0.27, -0.237, 1.726), (0.284, -0.23, 1.67), (0.282, -0.228, 1.615), (0.28, -0.222, 1.563)],
            [0.017, 0.003],
            steps=8,
        )
        path(
            "flare",
            "hair",
            [(0.275, 0.04, 1.687), (0.335, 0.03, 1.496), (0.289, -0.06, 1.4), (0.406, -0.08, 1.349)],
            [0.217, 0.012],
            up=(1, 0, 0),
            thickness=0.85,
            steps=16,
            segments=16,
        )
        for j, (material, x, end, rad) in enumerate(
            [("brass", 0.266, 0.351, 0.103), ("blue", 0.34, 0.375, 0.088), ("mint", 0.372, 0.383, 0.059)]
        ):
            p.rod(
                f"headset{j}" + side, material, "head", t(x, -0.048, 1.575), t(end, -0.048, 1.575), rad, 28
            )
    p.line(
        "fringe",
        "lock",
        "head",
        [(0.101, -0.201, 1.896), (0.035, -0.288, 1.875), (-0.098, -0.321, 1.779), (-0.129, -0.272, 1.661)],
        [0.14, 0.003],
        thickness=0.6,
        up=(1, 0, 0),
        steps=20,
        segments=16,
    )
    p.line(
        "curl",
        "hair",
        "head",
        [(0.126, -0.213, 1.891), (0.038, -0.301, 1.837), (-0.024, -0.282, 1.712), (0.024, -0.286, 1.632)],
        [0.109, 0.005],
        thickness=0.49,
        up=(1, 0, 0),
        steps=18,
        segments=16,
    )
    p.line(
        "smile",
        "hair",
        "head",
        [(-0.047, -0.244, 1.448), (-0.019, -0.254, 1.424), (0.027, -0.252, 1.429), (0.055, -0.242, 1.453)],
        [0.008, 0.005],
        steps=12,
    )
    p.oval("nose", "skin", "head", (0, -0.263, 1.498), (0.016, 0.012, 0.009), 12)


def cap(p):
    def ring(z, rx, ry, offset):
        return [
            (offset + rx * cos(i * tau / 48), 0.003 + ry * sin(i * tau / 48), z - 0.036 * cos(i * tau / 48))
            for i in range(48)
        ]

    p(
        "cap",
        geometry.loft,
        "flame",
        "head",
        [
            ring(*row)
            for row in [
                (1.797, 0.327, 0.309, 0),
                (1.834, 0.357, 0.327, 0),
                (1.889, 0.397, 0.356, -0.013),
                (1.955, 0.388, 0.349, -0.029),
                (2.018, 0.302, 0.282, -0.057),
                (2.056, 0.16, 0.164, -0.063),
                (2.061, 0.063, 0.061, -0.068),
            ]
        ],
    )
    p(
        "band",
        geometry.loft,
        "vermilion",
        "head",
        [
            ring(*row)
            for row in [(1.785, 0.333, 0.31, 0), (1.799, 0.352, 0.321, 0), (1.841, 0.365, 0.338, 0)]
        ],
    )
    p(
        "hat.piping",
        geometry.loft,
        "brass",
        "head",
        [ring(*row) for row in [(1.794, 0.352, 0.323, 0), (1.807, 0.36, 0.329, 0)]],
    )
    p.oval("button", "brass", "head", (-0.077, 0, 2.069), (0.046, 0.046, 0.027))
    p.rod("hat.medal", "brass", "head", (0.103, -0.289, 1.866), (0.103, -0.364, 1.866), 0.081, 12)
    p.rod("hat.enamel", "coat", "head", (0.103, -0.351, 1.866), (0.103, -0.369, 1.866), 0.067, 24)
    p.plate(
        "compass",
        "milk",
        "head",
        (0.103, -0.377, 1.866),
        [
            (0, 0.062),
            (0.014, 0.013),
            (0.052, 0),
            (0.014, -0.013),
            (0, -0.062),
            (-0.014, -0.013),
            (-0.052, 0),
            (-0.014, 0.013),
        ],
        0.01,
    )
    for i in range(3):
        x, y, z = 0.199 + 0.039 * i, -0.268 + 0.038 * i, 1.897 - 0.029 * i
        p.line(
            f"feather{i}",
            "milk" if i != 1 else "gold",
            "head",
            [
                (x, y, z),
                (x + 0.106, y, 0.029 + z),
                (x + 0.177, y + 0.035, z + 0.122 - i * 0.025),
                (x + 0.2, y + 0.058, z + 0.21 - i * 0.056),
            ],
            [0.087, 0.004],
            up=(0, 0, 1),
            thickness=0.43,
            segments=12,
        )


def animate(r):
    animation.clip(r, "Piper.Greeting")
    pose(
        r,
        "chest",
        [
            (1, (0, 0, 0)),
            (11, (5, 3, 0)),
            (24, (-3, -4, 5)),
            (46, (-2, -2, 3)),
            (61, (2, 1, -2)),
            (73, (0, 0, 0)),
        ],
    )
    pose(
        r,
        "head",
        [
            (1, (-2, -4, 7)),
            (12, (6, 0, 3)),
            (24, (-6, -8, 4)),
            (37, (-1, -5, 3)),
            (53, (-3, 6, 7)),
            (64, (1, 2, 8)),
            (73, (-2, -4, 7)),
        ],
    )
    for _, side in SIDES:
        for f, s in [
            (1, 1),
            (8, 1),
            (10, 0.07),
            (11, 0.07),
            (14, 1),
            (55, 1),
            (57, 0.08),
            (60, 1),
            (73, 1),
        ]:
            animation.key(r, "blink" + side, f, scale=(1, 1, s))

    def point(bone, keys):
        motion.aim(r, bone, [(f, d, radians(roll)) for f, d, roll in keys])

    point(
        "upper_arm.L",
        [
            (1, (0.15, -0.03, -0.24), 0),
            (10, (0.11, -0.08, -0.24), 0),
            (23, (0.24, -0.094, 0.035), -4),
            (35, (0.24, -0.1, -0.005), -1),
            (48, (0.24, -0.09, 0.02), -4),
            (65, (0.11, -0.04, -0.24), 0),
            (73, (0.15, -0.03, -0.24), 0),
        ],
    )
    point(
        "forearm.L",
        [
            (1, (0.10, -0.058, -0.24), 0),
            (10, (0.09, -0.18, -0.17), -10),
            (17, (0.21, -0.15, 0.015), -17),
            (24, (-0.009, -0.06, 0.245), -28),
            (32, (0.112, -0.05, 0.23), 14),
            (41, (0.001, -0.04, 0.26), -25),
            (49, (0.088, -0.065, 0.245), 12),
            (57, (0.187, -0.15, 0.02), -8),
            (66, (0.074, -0.066, -0.24), 1),
            (73, (0.10, -0.058, -0.24), 0),
        ],
    )
    point(
        "hand.L",
        [
            (1, (0.052, -0.036, -0.15), 0),
            (12, (0.07, -0.062, -0.15), -6),
            (18, (0.146, -0.08, -0.021), -7),
            (25, (-0.09, -0.01, 0.13), -5),
            (33, (0.143, -0.023, 0.084), 6),
            (42, (-0.087, -0.018, 0.146), -5),
            (50, (0.125, -0.028, 0.113), 3),
            (58, (0.133, -0.075, -0.04), 0),
            (73, (0.052, -0.036, -0.15), 0),
        ],
    )
    pose(
        r,
        "upper_arm.R",
        [(1, (0, 0, 0)), (12, (-4, 5, 0)), (26, (8, 11, 0)), (52, (4, 8, 0)), (73, (0, 0, 0))],
    )
    animation.loop(r)


def create(asset, materials):
    g = guides()
    bones = profiles.biped(g)
    for sign, side in SIDES:
        bones.append(
            rig.Bone("blink" + side, (sign * 0.124, -0.24, 1.56), (sign * 0.124, -0.18, 1.56), "head")
        )
    r = asset.skeleton(bones)
    rolls = {side: rig.twist(r, "forearm" + side, count=3) for _, side in SIDES}
    p = Parts(asset, materials)
    uniform(p, g, r)
    arms(p, g, r, rolls)
    face(p)
    cap(p)
    animate(r)


def check(asset):
    r = asset.rig
    contacts = {s: animation.contact(r, "toe" + s, range(1, 74)) for _, s in SIDES}
    return {"ok": all(c["ok"] for c in contacts.values()), "contacts": contacts}
