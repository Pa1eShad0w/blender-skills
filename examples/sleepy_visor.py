"""Bent peak with curved stitching and rigid tangent-mounted hardware."""

import numpy as np
from mathutils import Matrix, Vector
from blender_primitives import drapery
from blender_primitives.illustration import Draft, spline
from .ink import pt

D = Draft((2400, 2070))
SCREWS = ((2036, 744), (2424, 634))


def _peak(name, *, collection):
    # Horizontal stations specify two flow lines. The edges thicken away from the tip.
    rails = [
        (2011, 739, 764),
        (2015, 719, 786),
        (2026, 699, 807),
        (2036, 695, 818),
        (2052, 703, 834),
        (2085, 731, 860),
        (2110, 752, 871),
        (2140, 769, 879),
        (2164, 780, 874),
        (2184, 784, 867),
        (2206, 785, 851),
        (2229, 786, 831),
        (2258, 775, 811),
        (2280, 761, 804),
        (2302, 748, 800),
        (2331, 710, 803),
        (2350, 656, 806),
        (2360, 624, 809),
        (2378, 596, 808),
        (2400, 591, 806),
        (2418, 598, 799),
        (2438, 620, 781),
        (2451, 641, 758),
        (2459, 661, 735),
        (2463, 682, 709),
        (2463.9, 691, 698),
    ]
    x, top, bottom = spline(rails, 3, tension=0.36).T
    t = np.linspace(0.0, 1.0, 17)[:, None]
    v = top * (1 - t) + bottom * t
    u = np.broadcast_to(x, v.shape)
    # Curvature puts the corners well behind the central visor from the side.
    # The leather dome is offset from the visor. Its forward surface reaches
    # -330 mm at x=2326. Keep the entire upper wing visible over that dome.
    y = np.where(x < 2240, -323.0 + 0.00212 * (x - 2240.0) ** 2, -335.0 + 0.00165 * (x - 2325.0) ** 2)
    y = y + 0.00031 * (v - 743.0) ** 2 + 0.027 * (v - 760.0)
    grid = np.stack((u - 2400.0, y, 2070.0 - v), axis=2) * 0.001
    return drapery.panel(name, grid, 0.056, edge=0.32, collection=collection)


def hook(peak, which):
    """Point just under the corresponding washer, for the end of a rein."""
    frame = D.mount(D.project(peak), *SCREWS[which], radius=12)
    return D.inverse(frame @ Vector((0, -0.009, 0)))


def create(p):
    h = "head"
    peak = p("cap.brim", _peak, "DC7731", h)
    line = D.project(peak, lift=0.7)
    for tag, color, path in [
        (
            "piping",
            "823B24",
            [(2023, 776, 1), (2056, 827, 2.6), (2114, 857, 3), (2163, 862, 3), (2215, 837, 0.7)],
        ),
        (
            "lip",
            "713923",
            [(2280, 782, 1), (2354, 780, 2.6), (2385, 759, 2.5), (2401, 691, 1.4), (2394, 632, 0.5)],
        ),
        ("sheen", "F8B968", [(2067, 762, 1), (2102, 791, 4), (2143, 807, 0.8)]),
        ("nick", "FFC779", [(2375, 730, 0.7), (2382, 722, 3), (2387, 709, 0.6)]),
        ("nick2", "FFC779", [(2386, 728, 1), (2390, 719, 1.4), (2391, 710, 0.3)]),
    ]:
        p("brim." + tag, D.line, "ink:" + color, h, path, line, samples=6)
    inner = D.project(peak, side="BACK", lift=0.8)
    p(
        "brim.back",
        D.line,
        "ink:AD5029",
        h,
        [(2022, 758, 0.9), (2052, 807, 3.5), (2114, 850, 4), (2167, 857, 2), (2192, 844, 0.9)],
        inner,
        samples=6,
    )
    for i, (x, y) in enumerate(SCREWS):
        # Transform all four meshes together without changing the rigid parts' UVs.
        flat = Matrix.Translation(Vector(pt(x, y, -349)))
        mount = D.mount(D.project(peak), x, y, radius=12) @ flat.inverted()
        pieces = [
            p.disk(f"washer{i}", "50372D", h, (x, y, -353), 26, 14, 32),
            p.disk(f"bolt{i}", "metal:8F9390", h, (x, y, -365), 23, 13, 32),
            p.trace(f"slot{i}", "ink:403635", h, [(x - 16, y - 10, 2.7), (x + 16, y + 9, 4)], -372),
            p.trace(
                f"bolt.rim{i}",
                "ink:CAC5A8",
                h,
                [(x - 11, y - 9, 0.5), (x + 3, y - 14, 4), (x + 12, y - 8, 0.7)],
                -372,
            ),
        ]
        for piece in pieces:
            piece.data.transform(mount)
            piece.data.update()
