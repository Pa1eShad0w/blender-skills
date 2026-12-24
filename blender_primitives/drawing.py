"""Continuous strokes and editable silhouettes, converted directly to UV meshes."""

from math import cos, pi, sin, isfinite
from mathutils import Vector
from mathutils.geometry import tessellate_polygon

from . import geometry


def bezier_points(controls, steps=12):
    """Piecewise cubic Bézier, 3n+1 controls. Shared endpoints occur once."""
    p = [Vector(x) for x in controls]
    if len(p) < 4 or (len(p) - 1) % 3 or not isinstance(steps, int) or steps < 1:
        raise ValueError("expected 3n+1 Bezier controls and positive integer steps")
    if any(len(v) != len(p[0]) or not all(map(isfinite, v)) for v in p):
        raise ValueError("inconsistent or nonfinite coordinates")
    result = [p[0]]
    for i in range(0, len(p) - 1, 3):
        a, b, c, d = p[i : i + 4]
        for j in range(1, steps + 1):
            t = j / steps
            s = 1 - t
            result.append(a * (s**3) + b * (3 * s * s * t) + c * (3 * s * t * t) + d * (t**3))
    return result


def stroke(
    name, controls, widths, *, thickness=1.0, steps=12, segments=10, up=None, twist=0.0, collection=None
):
    """Stroke the cubic with full diameters. One width per knot, interpolated by t."""
    path = bezier_points(controls, steps)
    if isinstance(widths, (float, int)):
        widths = [widths] * ((len(path) - 1) // steps + 1)
    if len(widths) != (len(path) - 1) // steps + 1 or not 0 < thickness:
        raise ValueError("one positive width per knot and positive thickness required")
    radii = []
    for i in range(len(path)):
        k = min(i // steps, len(widths) - 2)
        t = i / steps - k
        r = 0.5 * (widths[k] * (1 - t) + widths[k + 1] * t)
        radii.append((r, r * thickness))
    return geometry.sweep(name, path, radii, segments=segments, up=up, twist=twist, collection=collection)


def _frame(x, y):
    u, v = Vector(x), Vector(y)
    if len(u) != 3 or len(v) != 3 or not all(map(isfinite, (*u, *v))) or u.cross(v).length < 1e-8:
        raise ValueError("two independent 3D basis vectors required")
    n = u.cross(v).normalized()
    u.normalize()
    return u, n.cross(u), n


def plate(name, contour, depth, *, center=(0, 0, 0), x=(1, 0, 0), y=(0, 0, 1), collection=None):
    """Extrude a simple 2D silhouette along x cross y. Two cap islands and side strip."""
    pts = [Vector(p) for p in contour]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    count = len(pts)
    if count < 3 or any(len(p) != 2 or not all(map(isfinite, p)) for p in pts):
        raise ValueError("expected a finite 2D polygon")
    if not 0 < depth < float("inf"):
        raise ValueError("invalid depth")
    area2 = sum(p.cross(pts[(i + 1) % count]) for i, p in enumerate(pts))
    if abs(area2) < 1e-10:
        raise ValueError("degenerate contour")
    if area2 < 0:
        pts.reverse()

    def intersects(a, b, c, d):
        for axis in range(2):
            if max(a[axis], b[axis]) < min(c[axis], d[axis]) or max(c[axis], d[axis]) < min(
                a[axis], b[axis]
            ):
                return False

        def opposite(p, q, r, s):
            return (q - p).cross(r - p) * (q - p).cross(s - p) <= 0

        return opposite(a, b, c, d) and opposite(c, d, a, b)

    for i, p in enumerate(pts):
        if abs((p - pts[i - 1]).cross(pts[(i + 1) % count] - p)) < 1e-10:
            raise ValueError("duplicate or collinear contour vertices")
        for j in range(i + 2, count):
            if (j + 1) % count != i and intersects(p, pts[i + 1], pts[j], pts[(j + 1) % count]):
                raise ValueError("self-intersecting contour")
    u, v, n = _frame(x, y)
    o = Vector(center)
    verts = [o + u * p.x + v * p.y + n * h for h in (-depth / 2, depth / 2) for p in pts]
    faces, uv = [], []
    tris = tessellate_polygon([[p.to_3d() for p in pts]])
    if len(tris) != count - 2:
        raise ValueError("silhouette cannot be triangulated")
    for tri in tris:
        a, b, c = (pts[i] for i in tri)
        if (b - a).cross(c - a) < 0:
            tri = tri[::-1]
        faces.extend([tuple(reversed(tri)), tuple(i + count for i in tri)])
        uv.extend([[(-pts[i].x, pts[i].y) for i in reversed(tri)], [tuple(pts[i]) for i in tri]])
    start = 2 * max(abs(p.x) for p in pts) + 1.0
    for i, a in enumerate(pts):
        j = (i + 1) % count
        end = start + (a - pts[j]).length
        faces.append((i, j, count + j, count + i))
        uv.append([(start, 0.0), (end, 0.0), (end, depth), (start, depth)])
        start = end
    return geometry.build_mesh(name, verts, faces, uv_faces=uv, collection=collection)


def lathe(name, profile, *, origin=(0, 0, 0), axis=(0, 0, 1), segments=32, smooth=True, collection=None):
    """Revolve a list of (axial distance, radius) pairs, preserving sharp shoulders."""
    axis = Vector(axis)
    if len(axis) != 3 or axis.length < 1e-8 or segments < 3 or len(profile) < 2:
        raise ValueError("invalid lathe axis, profile or segment count")
    if any(not isfinite(h) or not 0 < r < float("inf") for h, r in profile):
        raise ValueError("profile requires finite heights and positive radii")
    if any(h > k or (h == k and r == s) for (h, r), (k, s) in zip(profile, profile[1:])):
        raise ValueError("axial order must increase without duplicate rings")
    if profile[0][0] >= profile[-1][0]:
        raise ValueError("lathe needs nonzero height")
    axis.normalize()
    u = axis.orthogonal().normalized()
    v = axis.cross(u)
    dirs = [cos(2 * pi * i / segments) * u + sin(2 * pi * i / segments) * v for i in range(segments)]
    rings = [[Vector(origin) + axis * h + r * d for d in dirs] for h, r in profile]
    return geometry.loft(name, rings, smooth=smooth, collection=collection)
