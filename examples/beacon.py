"""A brass-and-enamel survey optic, assembled around five explicit pivot axes."""

from math import cos, sin, pi
from mathutils import Vector
from blender_primitives import animation, profiles, motion
from .common import Parts, pose

A = (0.0, 0.0, 0.29)
B = (0.31, 0.0, 0.80)
C = (-0.12, 0.0, 1.17)
PIVOTS = [
    profiles.Pivot("foot", (0.0, 0.0, 0.0), (0, 0, 1), limits=(0.0, 0.0)),
    profiles.Pivot("turntable", (0.0, 0.0, 0.12), (0, 0, 1), "foot", (-1.4, 1.4)),
    profiles.Pivot("lower", A, (0, 1, 0), "turntable", (-0.45, 0.45)),
    profiles.Pivot("upper", B, (0, 1, 0), "lower", (-0.90, 0.90)),
    profiles.Pivot("optic", C, (1, 0, 0), "upper", (-0.68, 0.68)),
]


def create(asset, materials):
    r = profiles.mechanism(asset, PIVOTS)
    p = Parts(asset, materials, rigid=True)
    z = (0.0, 0.0, 0.0)
    p.turned("sole", "rubber", "foot", z, [(0, 0.275), (0.014, 0.296), (0.044, 0.296), (0.05, 0.283)], n=48)
    p.turned(
        "base",
        "coat",
        "foot",
        z,
        [(0.04, 0.29), (0.055, 0.31), (0.085, 0.31), (0.093, 0.305), (0.125, 0.24), (0.13, 0.215)],
        n=48,
    )
    p.turned(
        "rim", "brass", "foot", z, [(0.062, 0.309), (0.066, 0.313), (0.08, 0.313), (0.081, 0.309)], n=48
    )
    p.turned("bearing", "rubber", "turntable", z, [(0.125, 0.205), (0.148, 0.205), (0.155, 0.18)])
    p.turned("cap", "milk", "turntable", z, [(0.15, 0.18), (0.156, 0.195), (0.18, 0.195), (0.195, 0.17)])
    for k in range(12):
        x, y = cos(k * pi / 6), sin(k * pi / 6)
        p.rod(
            f"scale.{k}",
            "brass" if k % 3 == 0 else "rubber",
            "foot",
            (x * 0.248, y * 0.248, 0.120),
            (x * 0.27, y * 0.27, 0.11),
            0.008 if k % 3 == 0 else 0.004,
            8,
        )
    p.plate(
        "fork",
        "coat",
        "turntable",
        (0, 0, 0.185),
        [(-0.14, 0), (0.14, 0), (0.085, 0.14), (0, 0.18), (-0.085, 0.14)],
        0.155,
    )
    for name, a, b, bone in [("boom", A, B, "lower"), ("jib", B, C, "upper")]:
        u, v = Vector(a), Vector(b)
        d = v - u
        for side in (-1, 1):
            delta = Vector((0, side * 0.052, 0))
            p.sweep(
                f"{name}.rail.{side}",
                "flame" if name == "boom" else "milk",
                bone,
                [u + delta + d * t for t in (0.04, 0.15, 0.83, 0.96)],
                [(0.028, 0.052), (0.028, 0.067), (0.028, 0.056), (0.028, 0.04)],
                up=(0, 1, 0),
            )
            p.rod(
                f"{name}.inlay.{side}",
                "brass",
                bone,
                u + d * 0.17 + delta * 1.51,
                u + d * 0.84 + delta * 1.51,
                0.008,
                12,
            )
        p.rod(name + ".piston", "chrome", bone, u, v, 0.029)
        p.rod(name + ".tube", "rubber", bone, u + d * 0.11, u + d * 0.58, 0.046)
        for j in range(3):
            t = 0.46 + 0.04 * j
            p.rod(f"{name}.coupler{j}", "brass", bone, u + d * t, u + d * (t + 0.02), 0.049)
    for j, ((x, _, h), bone) in enumerate([(A, "lower"), (B, "upper")]):
        p.rod(f"joint{j}", "rubber", bone, (x, -0.098, h), (x, 0.098, h), 0.098)
        for s in (-1, 1):
            a, b = (x, s * 0.091, h), (x, s * 0.111, h)
            p.band(f"washer{j}.{s}", "brass", bone, a, b, 0.084, 0.059)
            p.rod(f"nut{j}.{s}", "coat", bone, a, (x, s * 0.122, h), 0.052, 6)
            p.rod(f"pin{j}.{s}", "mint", bone, b, (x, s * 0.124, h), 0.022, 16)
    cx, _, h = C
    p.rod("tilt.pin", "copper", "upper", (cx - 0.207, 0, h), (cx + 0.207, 0, h), 0.066)
    for s in (-1, 1):
        p.rod(f"tilt.hub{s}", "brass", "optic", (cx + s * 0.174, 0, h), (cx + s * 0.2, 0, h), 0.08)
        p.rod(f"tilt.nut{s}", "blue", "optic", (cx + s * 0.192, 0, h), (cx + s * 0.216, 0, h), 0.048, 6)
    front = (0, -1, 0)
    p.turned(
        "case",
        "coat",
        "optic",
        C,
        [
            (-0.165, 0.092),
            (-0.145, 0.139),
            (-0.10, 0.166),
            (0.075, 0.166),
            (0.112, 0.175),
            (0.14, 0.197),
            (0.15, 0.20),
        ],
        front,
        48,
    )
    p.turned(
        "shroud",
        "flame",
        "optic",
        C,
        [(0.04, 0.166), (0.05, 0.172), (0.09, 0.174), (0.15, 0.206), (0.175, 0.209), (0.18, 0.201)],
        front,
        48,
    )
    for j, (material, start, end, radius, inner) in enumerate(
        [
            ("brass", 0.17, 0.2, 0.211, 0.185),
            ("rubber", 0.179, 0.215, 0.184, 0.152),
            ("mint", 0.181, 0.215, 0.151, 0.139),
            ("rubber", 0.18, 0.201, 0.138, 0.095),
        ]
    ):
        p.band(f"glass.ring{j}", material, "optic", (cx, -start, h), (cx, -end, h), radius, inner, 48)
    p.oval("lens", "glass", "optic", (cx, -0.187, h), (0.14, 0.055, 0.14), 32)
    p.oval("reticle", "lamp", "optic", (cx, -0.239, h), (0.056, 0.017, 0.056))
    p.oval("glint", "white", "optic", (cx - 0.064, -0.232, h + 0.062), (0.025, 0.009, 0.025), 12)
    p.rod("antenna", "chrome", "optic", (cx, 0.082, h + 0.13), (cx, 0.125, h + 0.319), 0.011)
    p.oval("tip", "gold", "optic", (cx, 0.125, h + 0.319), (0.038,) * 3)
    animation.clip(r, "Beacon.Scan")
    for bone, keys in [
        ("turntable", [(1, -18), (17, -18), (30, 34), (44, 26), (64, -18), (73, -18)]),
        ("lower", [(1, 0), (10, 9), (25, -12), (46, -8), (65, 2), (73, 0)]),
        ("upper", [(1, 0), (12, -19), (29, 24), (48, 20), (67, -4), (73, 0)]),
        ("optic", [(1, 6), (14, -16), (32, 24), (42, 12), (49, 19), (62, 2), (73, 6)]),
    ]:
        pose(r, bone, [(f, (0, deg, 0)) for f, deg in keys], local=True)
    animation.loop(r)


def check(asset):
    return motion.inspect_mechanism(asset.rig, PIVOTS, range(1, 74))
