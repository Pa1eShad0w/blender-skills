"""The helmet conductor. All dimensions here are in the concept sheet's draft frame."""

from math import cos, sin, tau

from blender_primitives import geometry, surface
from blender_primitives.illustration import Draft
from .common import Parts
from .ink import pt


D = Draft((2400, 2070))
FUR = "777782"
INK = "ink:37252B"
WOOL = "cloth:473F50"
BRASS = "metal:EDA934"


class Mouse(Parts):
    def ball(self, name, color, position, shape, n=16):
        return self.oval("mouse." + name, color, "mouse", pt(*position), tuple(v * 0.001 for v in shape), n)

    def relief(self, name, color, contour, d, thick, bevel=0.15):
        return self("mouse." + name, D.cushion, color, "mouse", contour, d, thick, bevel=bevel, samples=3)

    def stroke(self, name, color, knots, *, bone="mouse", flat=0.8, samples=3, n=10):
        return self("mouse." + name, D.brush, color, bone, knots, samples=samples, flatten=flat, segments=n)

    def shell(self, name, color, levels, *, bone="mouse", n=24):
        return self("mouse." + name, D.shell, color, bone, levels, segments=n, samples=2)


def _bell(p):
    # A continuous wall rolls over the lip and returns down the inside to the throat.
    # Tilt the bell away from the camera so that its extended lower edge is visible.
    n = 72

    def section(t, radius, offset=0):
        x = 2203 + 17 * t + 23 * t * t
        y = 472 - 118 * t - offset
        d = -160 + 58 * t
        return [
            pt(
                x + radius * (0.991 * cos(a) - 0.063 * sin(a)),
                y + radius * (0.133 * cos(a) + 0.466 * sin(a)),
                d + radius * 0.882 * sin(a),
            )
            for a in (tau * i / n for i in range(n))
        ]

    shaft = [(i / 12, 17 + 13 * i / 12 + 78 * (i / 12) ** 3) for i in range(13)]
    rings = [section(t, r) for t, r in shaft]
    rings += [
        section(1, 111, 0),
        section(1, 112.5, 2),
        section(1, 112, 4),
        section(1, 109, 5),
        section(1, 106, 4),
    ]
    rings += [section(t, r - 4, 2) for t, r in reversed(shaft[:-1])]
    horn = p("mouse.horn.bell", geometry.loft, BRASS, "horn", rings)
    # Art-directed reflection bands follow the surface around both sides of the bell.
    groups = {}
    for i in range(len(rings) - 1):
        for j in range(n):
            angle = (j + 0.5) * 360 / n % 180
            if i >= 17:
                color = "metal:975025" if i < 24 else "metal:5B3421"
            elif i >= 12:
                color = ("metal:9F5C21", "metal:FFCE4A", "ink:FFE783", "metal:E7A035", "metal:A05D2A")[
                    i - 12
                ]
            elif angle < 38:
                color = "metal:C78D38"
            elif angle < 83:
                color = "FFCE54"
            elif angle < 90:
                color = "FFDF71"
            elif angle < 112:
                color = "ink:FFF180"
            elif angle < 136:
                color = "D78F39"
            else:
                color = "metal:BD7D26"
            groups.setdefault(color, []).append(i * n + j)
    for color, faces in groups.items():
        surface.assign(horn, p.mats[color], faces)
    p.shell(
        "horn.ferrule",
        "metal:795239",
        [
            (2204, 461, -155, 18, 17, 0.11),
            (2204, 467, -158, 20, 19, 0.11),
            (2202, 476, -160, 21, 20, 0.11),
            (2201, 481, -161, 18, 18, 0.11),
        ],
        bone="horn",
    )
    p.shell(
        "horn.ring",
        BRASS,
        [(2204, 462, -155, 20, 19, 0.11), (2204, 464, -156, 21, 20, 0.11), (2204, 467, -158, 20, 19, 0.11)],
        bone="horn",
    )
    p.shell(
        "cap",
        "4A3329",
        [
            (2206, 469, -161, 18, 16, -0.10),
            (2205, 473, -164, 24, 21, -0.10),
            (2205, 482, -170, 27, 25, -0.10),
            (2204, 490, -173, 24, 26, -0.10),
        ],
    )
    p.stroke(
        "peak",
        "30212B",
        [
            (2169, 506, -201, 2),
            (2176, 493, -198, 9),
            (2199, 485, -195, 12),
            (2218, 483, -196, 11),
            (2233, 490, -188, 4),
        ],
        n=14,
        flat=1.65,
    )
    p.stroke(
        "peak.trim",
        "ink:866052",
        [(2173, 497, -205, 1), (2184, 487, -202, 2), (2202, 481, -203, 1), (2225, 482, -201, 0.4)],
    )


def _ear(p, side, center, wide, tall, tilt):
    # A rolled fur edge encloses a recessed, warm inner cup.
    u, v, d = center
    n = 24
    rings = []
    for z, radius in [
        (11, 0.16),
        (10, 0.54),
        (5, 0.88),
        (0, 1.0),
        (-6, 0.96),
        (-9, 0.84),
        (-8, 0.75),
        (-3, 0.61),
        (0, 0.37),
        (1, 0.14),
    ]:
        loop = []
        for j in range(n):
            angle = tau * j / n
            x, y = wide * radius * cos(angle), tall * radius * sin(angle)
            loop.append(pt(u + x * cos(tilt) + y * sin(tilt), v + x * sin(tilt) - y * cos(tilt), d + z))
        rings.append(loop)
    ear = p("mouse.ear." + side, geometry.loft, FUR, "mouse", rings)
    surface.assign(ear, p.mats["skin:B77C6C"], range(6 * n, 9 * n))
    surface.assign(ear, p.mats["skin:965C53"], [9 * n + 1])


def _face(p):
    _ear(p, "far", (2174, 494, -148), 11, 21, -0.38)
    p.ball("ear.stem", FUR, (2185, 502, -158), (13, 11, 12))
    _ear(p, "near", (2263, 499, -175), 29, 39, 0.73)
    # Snout to nape. Move the nose toward the viewer and stretch out the cheeks.
    rings = []
    for x, v, d, h, r in [
        (2165, 520, -198, 4, 5),
        (2171, 518, -193, 10, 13),
        (2178, 516, -187, 18, 21),
        (2189, 515, -182, 26, 32),
        (2206, 515, -177, 34, 39),
        (2221, 515, -175, 33, 37),
        (2236, 515, -171, 25, 29),
        (2243, 516, -169, 15, 18),
        (2246, 517, -169, 5, 6),
    ]:
        rings.append([pt(x, v - h * sin(tau * j / 24), d + r * cos(tau * j / 24)) for j in range(24)])
    p("mouse.skull", geometry.loft, FUR, "mouse", rings)
    p.ball("jaw", "656472", (2197, 543, -187), (24, 24, 11), 22)
    p.ball("muzzle", "8E8990", (2183, 524, -197), (19, 18, 10), 20)
    p.ball("nose", "B7322C", (2168, 513, -208), (10, 9, 7.5), 20)
    p.ball("nose.shine", "ink:F6A174", (2165, 511, -216), (3.6, 1, 1.8), 12)
    p.stroke(
        "snout.light",
        "ink:BAB5AC",
        [(2173, 520, -211, 0.8), (2184, 518, -215, 3), (2193, 520, -216, 2), (2198, 524, -217, 0.4)],
    )
    for side, d in [("near", -214), ("far", -144)]:
        front = -1 if side == "near" else 1
        p.ball("eye." + side, "F9E9CF", (2206, 503, d), (13.3, 6.5, 10.4), 22)
        p.ball("pupil." + side, "ink:2B2026", (2201, 503, d + 4.4 * front), (8.1, 4.8, 8.7), 18)
        p.ball("glint." + side, "ink:FFFEEF", (2198, 500, d + 8.5 * front), (2.5, 1.5, 2.4), 12)
        p.stroke(
            "lash." + side,
            INK,
            [
                (2188, 504, d - 2 * front, 1),
                (2198, 495, d + 3 * front, 5),
                (2210, 493, d + 3 * front, 4.7),
                (2220, 499, d - 2 * front, 3),
                (2221, 507, d - 3 * front, 0.7),
            ],
        )
    p.stroke(
        "smile",
        INK,
        [(2177, 534, -210, 2), (2196, 536, -211, 3), (2215, 533, -211, 2), (2229, 524, -208, 0.6)],
    )
    p.relief("tooth", "FFF1D6", [(2179, 535), (2194, 534), (2197, 550), (2181, 552)], -214, 11, 0.14)
    p.stroke("tooth.notch", "ink:AA8170", [(2186, 536, -220, 1.5), (2189, 544, -220, 0.6)])
    for side, d in (("near", -201), ("far", -150)):
        p.stroke(
            "tuft.top." + side,
            "D4C2A8",
            [(2233, 509, d, 11), (2243, 503, d + 4, 12), (2251, 490, d + 11, 1.2)],
            n=12,
        )
        p.stroke(
            "tuft.bottom." + side,
            "E7D2AE",
            [(2236, 511, d, 10), (2245, 512, d + 3, 12), (2261, 514, d + 11, 1.5)],
            n=12,
        )
    p.stroke(
        "cheek",
        "ink:C2B8AA",
        [(2212, 523, -213.1, 0.7), (2226, 516, -208.7, 2.8), (2232, 510, -202.3, 0.5)],
    )
    # Pipe and its gilded bowl are held at the far corner of the mouth.
    p.stroke(
        "pipe",
        "824A36",
        [(2184, 540, -201, 9), (2157, 543, -201, 16), (2136, 541, -201, 17), (2122, 535, -202, 14)],
        n=16,
        flat=1.0,
    )
    p.stroke(
        "pipe.bowl",
        BRASS,
        [(2129, 539, -202, 14), (2116, 531, -203, 21), (2106, 520, -204, 10)],
        n=18,
        flat=1.0,
    )
    p.ball("pipe.spark", "ink:FFFCE0", (2113, 525, -212), (2.5, 1.6, 3.2), 12)
    for i, path in enumerate(
        [
            [(2187, 524, -214, 1.9), (2158, 524, -218, 1.5), (2140, 517, -207, 0.5)],
            [(2185, 526, -214, 1.6), (2169, 531, -219, 1.4), (2150, 536, -217, 0.35)],
            [(2199, 526, -212, 1.8), (2220, 533, -221, 1.7), (2247, 535, -218, 0.55)],
            [(2201, 531, -210, 1.4), (2219, 538, -222, 1.1), (2238, 541, -220, 0.45)],
        ]
    ):
        p.stroke(f"whisker.{i}", INK, path, n=8, flat=1.0, samples=5)


def _rider(p):
    p.shell(
        "coat",
        WOOL,
        [
            (2219, 531, -166, 17, 21),
            (2225, 544, -164, 34, 33),
            (2230, 568, -168, 46, 42),
            (2239, 594, -187, 48, 45),
            (2242, 619, -214, 43, 44),
            (2241, 634, -234, 22, 26),
        ],
        n=28,
    )
    p.ball("coattail", "403442", (2272, 575, -128), (43, 25, 32), 22)
    p.stroke(
        "tail",
        "AD7770",
        [
            (2271, 564, -109, 8),
            (2292, 571, -72, 7),
            (2303, 578, -45, 6),
            (2291, 585, -26, 5),
            (2261, 582, -35, 3),
            (2254, 576, -52, 1),
        ],
        samples=5,
        flat=1,
    )
    p.stroke(
        "braid",
        "cloth:514878",
        [(2220, 553, -134, 13), (2231, 549, -129, 13), (2252, 549, -140, 10), (2261, 552, -154, 7)],
        flat=1.0,
    )
    p.ball("coat.stud", BRASS, (2254, 559, -108), (3.5, 3, 3.5), 12)
    p.relief(
        "lapel",
        "cloth:404379",
        [(2191, 567), (2210, 556), (2250, 551), (2263, 578), (2242, 601), (2227, 605), (2206, 593)],
        -222,
        30,
    )
    p.relief("shirt", "cloth:373043", [(2202, 567), (2254, 556), (2231, 591)], -233, 14)
    for i, (x, v, d) in enumerate([(2232, 611, -250), (2240, 624, -260)]):
        p.ball(f"button.{i}", BRASS, (x, v, d), (3, 2.4, 3), 12)
    # Knees bend over the curved crown. The nearer foot sits farther forward.
    for side, x, sign, depth in [("far", 2187, -1, -232), ("near", 2273, 1, -316)]:
        p.stroke(
            "thigh." + side,
            WOOL,
            [
                (x - 24 * sign, 598, -213, 38),
                (x - 11 * sign, 607, -217 if sign < 0 else -246, 35),
                (x, 619, depth + 11 if sign < 0 else depth + 44, 28),
            ],
            n=16,
        )
        ankle = x + (-3 if sign < 0 else 18)
        p.stroke(
            "calf." + side,
            "40383D",
            [
                (x, 610, depth + 22 if sign < 0 else depth + 53, 23),
                (x, 627, depth + 12 if sign < 0 else depth + 35, 24),
                (ankle, 655, depth, 13),
            ],
            n=14,
        )
        p.stroke(
            "shoe." + side,
            "36272A",
            [
                (ankle - 3 * sign, 652, depth, 11),
                (ankle + 6 * sign, 656, depth - 3, 16),
                (ankle + 16 * sign, 661, depth - 4, 9),
                (ankle + 19 * sign, 661, depth - 3, 3),
            ],
            n=14,
            flat=1.35,
        )
    # The reins vanish under the screw heads. The hand wraps around the free end.
    from .sleepy_visor import hook

    peak = p.asset.parts.get("cap.brim")
    far = hook(peak, 0) if peak else (2036, 744, -267)
    near = hook(peak, 1) if peak else (2424, 634, -286)
    p.stroke(
        "rein.far",
        "72583E",
        [(*far, 10), (2055, 681, -286, 11), (2096, 627, -261, 11), (2148, 592, -210, 11)],
        bone="head",
        samples=7,
        n=12,
        flat=1,
    )
    p.stroke(
        "rein.near",
        "795C3D",
        [(2308, 594, -245, 13), (2357, 592, -341, 12), (2391, 604, -368, 12), (*near, 11)],
        bone="head",
        samples=7,
        n=12,
        flat=1,
    )
    for side, sign, x, v in [("far", -1, 2148, 595), ("near", 1, 2311, 592)]:
        start = (2206, 566) if sign < 0 else (2245, 557)
        d = -209 if sign < 0 else -254
        p.stroke(
            "sleeve." + side,
            "615D69",
            [
                (*start, -175, 27),
                (x - sign * 39, v - 20, (-175 + d) * 0.5, 24),
                (x - sign * 21, v - 9, d + 14, 20),
                (x - sign * 7, v - 1, d + 4, 17),
            ],
            n=16,
        )
        p.stroke(
            "cuff." + side,
            "39313B",
            [(x - sign * 16, v - 5, d + 9, 20), (x - sign * 7, v - 1, d + 3, 20)],
            n=14,
        )
        p.ball("palm." + side, "565260", (x, v, d), (12, 11, 11), 16)
        for j in range(3):
            p.ball(
                f"digit.{side}.{j}",
                "736F77",
                (x + sign * (j * 5 - 4), v - 3 + j * 0.7, d - 9),
                (3.5, 4.8, 6.5 - j * 0.5),
                12,
            )
        p.ball("thumb." + side, "655C65", (x - sign * 6, v + 3, d - 9), (6, 5, 4.7), 12)
    # The bow is a pair of asymmetric, puffed silk loops under the jaw.
    p.relief(
        "bow.far",
        "cloth:C83231",
        [(2208, 565), (2185, 559), (2165, 566), (2160, 577), (2166, 593), (2185, 594), (2206, 577)],
        -241,
        26,
        0.24,
    )
    p.relief(
        "bow.near",
        "cloth:DF3932",
        [(2209, 564), (2236, 545), (2248, 547), (2255, 570), (2247, 578), (2229, 575), (2211, 578)],
        -243,
        26,
        0.25,
    )
    p.stroke("fold.far", "ink:89292F", [(2180, 583, -254, 0.4), (2190, 577, -254, 2), (2203, 575, -254, 3)])
    p.stroke(
        "fold.near", "ink:99282C", [(2210, 567, -256, 3), (2225, 563, -256, 1.7), (2235, 562, -256, 0.3)]
    )
    p.ball("knot.edge", "ink:80212A", (2208, 570, -253), (12.7, 8.4, 11.7), 20)
    p.ball("knot", "C93131", (2208, 570, -255), (10.7, 11, 9.7), 20)
    p.stroke(
        "knot.shine", "ink:F39068", [(2204, 564, -262, 0.6), (2210, 563, -263, 2), (2215, 566, -261, 0.5)]
    )


def create(asset, materials):
    p = Mouse(asset, materials)
    _rider(p)
    _face(p)
    _bell(p)
