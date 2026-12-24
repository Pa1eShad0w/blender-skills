"""World-space, Z-up source meshes. No selection, mode or toolbar dependencies."""

from __future__ import annotations

import math
import operator

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from . import uv


def _vector(v):
    v = np.asarray(v, dtype=float)
    if v.shape != (3,) or not np.isfinite(v).all():
        raise ValueError("Expected a finite 3D vector")
    return v


def _unit(v):
    n = np.linalg.norm(v)
    if n < 1e-12 or not math.isfinite(n):
        raise ValueError("Expected a nonzero finite direction")
    return v / n


def _count(value, minimum=3):
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or value < minimum:
        raise ValueError(f"Expected an integer >= {minimum}")
    return int(value)


def build_mesh(name, vertices, faces, *, uv_faces=None, chart_ids=None, smooth=False, collection=None):
    """Construct a fresh object and a packed UVMap from indexed polygon data.

    uv_faces mirrors faces, with a (u, v) pair instead of each vertex index.
    Coordinates may be in arbitrary units, with positive UV triangle winding.
    chart_ids optionally separates touching charts. Omitting UVs uses one
    planar chart per polygon. smooth is a bool or one bool per face.
    """
    vertices = np.asarray(vertices, dtype=np.float32)
    if vertices.ndim != 2 or vertices.shape[1] != 3 or len(vertices) < 3 or not np.isfinite(vertices).all():
        raise ValueError("Expected at least three finite XYZ vertices")
    faces = [tuple(map(operator.index, face)) for face in faces]
    if not faces or any(
        len(f) < 3 or len(set(f)) != len(f) or min(f) < 0 or max(f) >= len(vertices) for f in faces
    ):
        raise ValueError("Invalid face indices or repeated corner")
    coords = None
    if uv_faces is not None:
        uv_faces = list(uv_faces)
        if len(uv_faces) != len(faces) or any(len(u) != len(f) for u, f in zip(uv_faces, faces)):
            raise ValueError("UV corner counts must match polygons")
        coords = np.asarray([xy for face in uv_faces for xy in face], dtype=float)
    shading = np.asarray(smooth, dtype=bool)
    if shading.ndim and shading.shape != (len(faces),):
        raise ValueError("Expected one smooth flag per polygon")
    mesh = bpy.data.meshes.new(name)
    obj = None
    try:
        mesh.from_pydata(vertices.tolist(), [], faces, shade_flat=False)
        if mesh.validate(clean_customdata=False):
            raise ValueError(f"{name}: Blender had to repair the supplied topology")
        mesh.polygons.foreach_set("use_smooth", np.broadcast_to(shading, (len(faces),)).copy())
        obj = bpy.data.objects.new(name, mesh)
        uv._install(obj, coords, chart_ids)
        target = collection if collection is not None else bpy.context.scene.collection
        target.objects.link(obj)
        return obj
    except BaseException:
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        raise


def box(name, center, size, *, collection=None):
    """Axis-aligned box, specified by full XYZ dimensions."""
    size = _vector(size)
    if (size <= 0).any():
        raise ValueError("Box dimensions must be positive")
    corners = np.array(
        [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    )
    faces = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return build_mesh(name, _vector(center) + corners * size * 0.5, faces, collection=collection)


def _basis(tangent, up):
    if up is None:
        up = np.eye(3)[np.argmin(np.abs(tangent))]
    else:
        up = _unit(_vector(up))
    u = _unit(up - np.dot(tangent, up) * tangent)
    return u, np.cross(tangent, u)


def _frames(points, up, twist):
    """Rotation-minimizing frames by the double-reflection construction."""
    edges = np.diff(points, axis=0)
    lengths = np.linalg.norm(edges, axis=1)
    if (lengths < 1e-12).any():
        raise ValueError("Consecutive spine samples must be distinct")
    axes = edges / lengths[:, None]
    tangent = np.vstack([axes[0], axes[:-1] + axes[1:], axes[-1]])
    norms = np.linalg.norm(tangent, axis=1)
    if (norms < 1e-8).any():
        raise ValueError("An exact reversal has no unique tangent")
    tangent /= norms[:, None]
    u = np.empty_like(points)
    u[0], _ = _basis(tangent[0], up)
    for i, e in enumerate(axes):
        a = u[i] - 2 * np.dot(e, u[i]) * e
        t = tangent[i] - 2 * np.dot(e, tangent[i]) * e
        b = _unit(tangent[i + 1] - t)
        u[i + 1] = _unit(a - 2 * np.dot(b, a) * b)
    v = np.cross(tangent, u)
    angles = np.asarray(twist, dtype=float)
    if not angles.ndim:
        angles = np.insert(np.cumsum(lengths), 0, 0.0) * (float(angles) / lengths.sum())
    if angles.shape != (len(points),) or not np.isfinite(angles).all():
        raise ValueError("Expected total twist or one angle per ring, in radians")
    c, s = np.cos(angles)[:, None], np.sin(angles)[:, None]
    return c * u + s * v, -s * u + c * v


def _cap_coords(section):
    rel = section - section[0]
    normal = _unit(np.cross(rel, np.roll(rel, -1, axis=0)).sum(axis=0))
    u, v = _basis(normal, rel[1])
    return np.stack([rel @ u, rel @ v], axis=1)


def _sections(sections, minimum=2):
    rings = np.asarray(sections, dtype=float)
    if (
        rings.ndim != 3
        or rings.shape[2] != 3
        or rings.shape[1] < 3
        or len(rings) < minimum
        or not np.isfinite(rings).all()
    ):
        raise ValueError(f"Expected at least {minimum} finite equal-size rings of XYZ vertices")
    return rings


def _front_uv(rings):
    """Two stereographic charts for horizontal head rings with ±X poles."""
    n = rings.shape[1]
    if n % 2:
        raise ValueError("front_chart needs even rings beginning at +X")
    centers = rings[:, (0, n // 2)].mean(axis=1)
    mid = 0.5 * (centers[0] + centers[-1])
    delta = rings - mid
    delta[:, :, 1] = rings[:, :, 1] - centers[:, 1, None]
    distance = np.linalg.norm(delta, axis=2)
    if (distance <= 0).any():
        raise ValueError("front_chart cannot project a point at the center")
    xy = delta[:, :, [0, 2]] / (distance + np.abs(delta[:, :, 1]))[:, :, None]
    left, right = xy.copy(), np.roll(xy, -1, axis=1)
    left[:, : n // 2, 0] *= -1
    right[:, : n // 2, 0] *= -1
    return left, right, np.arange(n) // (n // 2)


def _strip_uv(width, height):
    count, n = width.shape
    # A change of radius at identical height (a lathe shoulder) contributes
    # to v distance. Under moderate taper a constant u interval prevents
    # severe shear at the seam. The geometric midrange minimises the worst
    # multiplicative scale error of each chord along that rail.
    step = height.mean(axis=1)
    v = np.insert(step.cumsum(), 0, 0.0)
    low, high = width.min(axis=0), width.max(axis=0)
    bounds = (0, n)
    if (high <= low * 3.0).all():
        width = np.broadcast_to(np.sqrt(low * high), width.shape)
    else:
        # For a highly tapered tip, fixed u would give the last ring far
        # too much area. Split a steep profile into up to four narrower
        # continuous strips to bound the lateral shear near the cut.
        slope = np.max(np.abs(np.diff(width.sum(axis=1))) / (2 * step))
        strips = min(n, 4, max(1, math.ceil(slope)))
        bounds = np.linspace(0, n, strips + 1, dtype=int)
    left = np.empty((count, n, 2))
    right = np.empty_like(left)
    chart = np.empty(n, dtype=int)
    for group, (begin, end) in enumerate(zip(bounds, bounds[1:])):
        u = np.pad(width[:, begin:end].cumsum(axis=1), ((0, 0), (1, 0)))
        u -= u[:, -1:] * 0.5
        left[:, begin:end, 0], right[:, begin:end, 0] = u[:, :-1], u[:, 1:]
        chart[begin:end] = group
    left[:, :, 1] = right[:, :, 1] = v[:, None]
    return left, right, chart


def _fit_strips(rings, width, left, right, chart):
    """Relax high-shear strips only. Test both triangulations of each quad."""

    def triangles(a, b):
        quad = np.stack((a[:-1], b[:-1], b[1:], a[1:]), axis=2)
        return quad[:, :, [[0, 1, 2], [2, 3, 0], [1, 2, 3], [3, 0, 1]]].reshape(-1, 3, a.shape[-1])

    xyz = triangles(rings, np.roll(rings, -1, axis=1))
    before = uv._triangle_stretch(xyz, triangles(left, right))
    if not np.isfinite(before).all() or before.max() <= 3.5:
        return left, right, chart
    # At acute silhouette corners the two sides of a bevel can approach
    # opposite tangent directions. Allow a cut there if the strip folds.
    chord = (np.roll(rings, -1, axis=1) - rings) / width[:, :, None]
    sharp = np.sum(chord * np.roll(chord, 1, axis=1), axis=2).min(axis=0) < 0.5
    variants = [chart]
    if np.any(sharp[1:] & (chart[1:] == chart[:-1])):
        variants.append(chart + np.cumsum(sharp))
    for groups in variants:
        fitted_left, fitted_right = left.copy(), right.copy()
        cuts = np.flatnonzero(np.diff(groups)) + 1
        try:
            for ids in np.split(np.arange(len(groups)), cuts):
                end = ids[-1] + 1
                points = rings[:, np.append(ids, end % len(groups))]
                seed = np.concatenate((left[:, ids], right[:, end - 1 : end]), axis=1)
                fit = uv.relax_grid(points, seed, iterations=48, rigidity=0.1)
                fitted_left[:, ids], fitted_right[:, ids] = fit[:, :-1], fit[:, 1:]
        except ValueError:
            continue
        after = uv._triangle_stretch(xyz, triangles(fitted_left, fitted_right))
        if after.max() < before.max() and after.mean() < before.mean():
            return fitted_left, fitted_right, groups
    return left, right, chart


def _loft_data(rings, smooth, cap_start, cap_end, front_chart=False):
    count, n, _ = rings.shape
    width = np.linalg.norm(np.roll(rings, -1, axis=1) - rings, axis=2)
    height = np.linalg.norm(np.diff(rings, axis=0), axis=2)
    if (width <= 0).any() or (height <= 0).any():
        raise ValueError("A ring or rail edge has collapsed")
    if front_chart:
        left, right, chart = _front_uv(rings)
    else:
        left, right, chart = _fit_strips(rings, width, *_strip_uv(width, height))
    faces, uv_faces = [], []
    for i in range(count - 1):
        for j in range(n):
            a, b = i * n + j, i * n + (j + 1) % n
            faces.append((a, b, b + n, a + n))
            uv_faces.append((left[i, j], right[i, j], right[i + 1, j], left[i + 1, j]))
    groups = chart.tolist() * (count - 1)
    shading = [smooth] * len(faces)
    if cap_start:
        faces.append(tuple(reversed(range(n))))
        uv_faces.append(_cap_coords(rings[0, ::-1]))
        groups.append(-1)
        shading.append(False)
    if cap_end:
        faces.append(tuple(range((count - 1) * n, count * n)))
        uv_faces.append(_cap_coords(rings[-1]))
        groups.append(-2)
        shading.append(False)
    return faces, uv_faces, groups, shading


def loft(name, sections, *, caps=True, smooth=True, front_chart=False, collection=None):
    """Join corresponding ring vertices with quads. Winding follows the spine.

    Supply rings of equal size, counterclockwise when seen from the far end.
    Do not repeat a vertex to close a section. Ends use flat n-gons. For
    horizontal head rings progressing up +Z from +X, front_chart keeps the
    whole -Y hemisphere in one piece. Use even ring sizes for this option.
    """
    rings = _sections(sections)
    faces, uv_faces, groups, shading = _loft_data(rings, smooth, caps, caps, front_chart)
    return build_mesh(
        name,
        rings.reshape(-1, 3),
        faces,
        uv_faces=uv_faces,
        chart_ids=groups,
        smooth=shading,
        collection=collection,
    )


def sweep(name, points, radii, *, segments=16, up=None, twist=0.0, caps=True, smooth=True, collection=None):
    """Sweep circles or ellipses along a 3D polyline with minimal incidental twist.

    radii may be one scalar, one scalar per ring, or one (u, v) pair per ring.
    up is the first ring's U direction projected onto its normal plane. twist
    is a total rotation in radians by arc length or one absolute angle per ring.
    Vertex i * segments + j is corner j of ring i, including when capped.
    """
    sections = sweep_sections(points, radii, segments=segments, up=up, twist=twist)
    return loft(name, sections, caps=caps, smooth=smooth, collection=collection)


def sweep_sections(points, radii, *, segments=16, up=None, twist=0.0):
    """Pure array version of sweep. Returns (rings, segments, 3) for loft/fork."""
    n = _count(segments)
    path = np.asarray(points, dtype=float)
    if path.ndim != 2 or path.shape[1] != 3 or len(path) < 2 or not np.isfinite(path).all():
        raise ValueError("Expected at least two finite spine points")
    r = np.asarray(radii, dtype=float)
    if not r.ndim:
        r = np.full((len(path), 2), float(r))
    elif r.shape == (len(path),):
        r = np.repeat(r[:, None], 2, axis=1)
    if r.shape != (len(path), 2) or (r <= 0).any() or not np.isfinite(r).all():
        raise ValueError("Expected positive radii matching spine sample count")
    u, v = _frames(path, up, twist)
    a = (math.tau / n) * np.arange(n)
    sections = path[:, None, :] + (u * r[:, 0:1])[:, None, :] * np.cos(a)[None, :, None]
    sections += (v * r[:, 1:2])[:, None, :] * np.sin(a)[None, :, None]
    return sections


def fork(name, stem, first, second, *, split=0, bridge=None, smooth=True, collection=None):
    """Join three ring arrays to form a single Y-junction with quad sides.

    The stem ends at the split. Both children start one ring beyond it, in
    outward direction. 'split' is the first stem corner of the first child.
    The shared bridge runs from the other end of that arc back to 'split'.
    For ring sizes n, m, p it contains k = (m+p-n)/2 edges. Supply its k-1
    interior points, or use a straight chord. Mesh vertex order is stem,
    bridge interior, first, second. No vertices are duplicated at the joint.
    """
    root = _sections(stem)
    children = [_sections(first, 1), _sections(second, 1)]
    n = root.shape[1]
    m, p = (c.shape[1] for c in children)
    k, parity = divmod(m + p - n, 2)
    if parity or k < 1 or min(m, p) - k < 2:
        raise ValueError("Incompatible ring sizes: choose integer k >= 1 with two or more arc edges")
    start = operator.index(split)
    if not 0 <= start < n:
        raise ValueError("split must index a corner of the stem")
    vertices = root.reshape(-1, 3)
    arc = ((np.arange(n + 1) + start) % n + len(vertices) - n).tolist()
    if bridge is None:
        ridge = np.linspace(vertices[arc[m - k]], vertices[arc[0]], k + 1)[1:-1]
    else:
        ridge = np.asarray(bridge, dtype=float).reshape(-1, 3)
        if ridge.shape != (k - 1, 3) or not np.isfinite(ridge).all():
            raise ValueError(f"Expected {k - 1} finite interior bridge vertices")
    ids = list(range(len(vertices), len(vertices) + len(ridge)))
    bases = [arc[: m - k + 1] + ids, arc[m - k :] + ids[::-1]]
    vertices = np.vstack((vertices, ridge))
    faces, uv_faces, groups, shading = _loft_data(root, smooth, True, False)
    for child, base in zip(children, bases):
        # Align each cycle by least squared rail length while preserving the
        # user's child vertex indices. Never reverse the face winding.
        cycle = np.asarray(base)
        shift = min(range(len(base)), key=lambda i: np.square(vertices[np.roll(cycle, i)] - child[0]).sum())
        cycle = np.roll(cycle, shift)
        sections = np.concatenate((vertices[cycle][None], child))
        f, tex, channels, sh = _loft_data(sections, smooth, False, True)
        new_points = child.reshape(-1, 3)
        lookup = cycle.tolist() + list(range(len(vertices), len(vertices) + len(new_points)))
        vertices = np.vstack((vertices, new_points))
        faces.extend([tuple(lookup[i] for i in face) for face in f])
        uv_faces.extend(tex)
        offset = max(groups) - min(channels) + 1
        groups.extend(offset + channel for channel in channels)
        shading.extend(sh)
    return build_mesh(
        name, vertices, faces, uv_faces=uv_faces, chart_ids=groups, smooth=shading, collection=collection
    )


def cylinder(name, start, end, radius, *, segments=24, collection=None):
    """Cylinder between end centers."""
    return sweep(name, [start, end], float(radius), segments=segments, collection=collection)


def bushing(name, start, end, outer_radius, inner_radius, *, segments=24, collection=None):
    """Closed bearing sleeve with an actual bore, flat shoulders and four UV charts."""
    n = _count(segments)
    if not 0 < inner_radius < outer_radius < float("inf"):
        raise ValueError("Expected 0 < inner_radius < outer_radius")
    p, q = _vector(start), _vector(end)
    height = float(np.linalg.norm(q - p))
    u, v = _basis(_unit(q - p), None)
    a = np.arange(n) * (math.tau / n)
    radial = np.stack((np.cos(a), np.sin(a)), axis=1)
    directions = radial @ np.stack((u, v))
    ro, ri = outer_radius, inner_radius
    rings = [p + ro * directions, q + ro * directions, q + ri * directions, p + ri * directions]
    outer, inner = radial * ro, radial * ri
    chord = 2 * math.sin(math.pi / n)
    faces, groups, uv_faces, smooth = [], [], [], []
    for i in range(4):
        k = (i + 1) % 4
        for j in range(n):
            nxt = (j + 1) % n
            faces.append((i * n + j, i * n + nxt, k * n + nxt, k * n + j))
            groups.append(i)
            smooth.append(i % 2 == 0)
            if i % 2 == 0:
                step = (ro if i == 0 else ri) * chord
                a0, a1 = j * step, (j + 1) * step
                uv_faces.append(((a0, 0), (a1, 0), (a1, height), (a0, height)))
            else:
                if i == 1:
                    uv_faces.append((outer[j], outer[nxt], inner[nxt], inner[j]))
                else:
                    points = np.asarray([inner[j], inner[nxt], outer[nxt], outer[j]])
                    uv_faces.append(points * (-1, 1))
    return build_mesh(
        name,
        np.vstack(rings),
        faces,
        uv_faces=uv_faces,
        chart_ids=groups,
        smooth=smooth,
        collection=collection,
    )


def ellipsoid(name, center, radii, *, segments=24, rings=12, collection=None):
    """Z-up ellipsoid with front (-Y) and back hemispheres as separate charts."""
    n, m = _count(segments), _count(rings, 4)
    r = _vector(radii)
    if (r <= 0).any():
        raise ValueError("Ellipsoid radii must be positive")
    longitude = np.arange(n) * (math.tau / n)
    latitude = np.arange(1, m) * (math.pi / m)
    radial = np.stack((np.cos(longitude), -np.sin(longitude)), axis=1)
    grid = np.empty((m - 1, n, 3))
    grid[:, :, 0] = np.sin(latitude)[:, None] * radial[None, :, 0]
    grid[:, :, 1] = -np.cos(latitude)[:, None]
    grid[:, :, 2] = np.sin(latitude)[:, None] * radial[None, :, 1]
    verts = np.vstack([grid.reshape(-1, 3), (0, -1, 0), (0, 1, 0)])
    front, back = len(verts) - 2, len(verts) - 1
    # Accumulate the actual meridian distances. The azimuthal projection
    # keeps a flat lens near-isometric and the entire face on one chart.
    around = radial * (r[0], r[2])
    direction = around / np.linalg.norm(around, axis=1)[:, None]
    front_dist = np.linalg.norm(
        np.diff(
            np.concatenate((np.full_like(grid[:1], (0, -1, 0)), grid, np.full_like(grid[:1], (0, 1, 0))))
            * r,
            axis=0,
        ),
        axis=2,
    )
    charts = []
    for distance, sign in (
        (front_dist.cumsum(axis=0)[:-1], 1),
        (front_dist[::-1].cumsum(axis=0)[-2::-1], -1),
    ):
        coords = distance[:, :, None] * direction[None, :, :] * (sign, 1)
        charts.append(np.vstack([coords.reshape(-1, 2), (0, 0), (0, 0)]))
    faces, uv_faces, groups = [], [], []
    for i in range(m):
        group = int(i >= m // 2)
        for j in range(n):
            a, b = (i - 1) * n + j, (i - 1) * n + (j + 1) % n
            if i == 0:
                face = (front, b + n, a + n)
            elif i == m - 1:
                face = (a, b, back)
            else:
                face = (a, b, b + n, a + n)
            faces.append(face)
            uv_faces.append(charts[group][list(face)])
            groups.append(group)
    return build_mesh(
        name,
        _vector(center) + verts * r,
        faces,
        uv_faces=uv_faces,
        chart_ids=groups,
        smooth=True,
        collection=collection,
    )


def _triangles_separated(p, q):
    """Conservative double-precision rejection of spurious single-precision BVH hits."""
    q = q - p[0]
    p = p - p[0]
    a, b = np.roll(p, -1, axis=0) - p, np.roll(q, -1, axis=0) - q
    n, m = np.cross(a[0], a[1]), np.cross(b[0], b[1])
    # Include the in-plane edge normals: face normals and edge-edge
    # products alone cannot distinguish two disjoint coplanar triangles.
    axes = np.vstack((n, m, np.cross(a[:, None], b).reshape(-1, 3), np.cross(a, n), np.cross(b, m)))
    u, v = p @ axes.T, q @ axes.T
    extent = max(np.abs(p).max(), np.abs(q).max())
    tol = 64 * np.finfo(float).eps * extent * np.linalg.norm(axes, axis=1)
    return bool(np.any((v.min(axis=0) - u.max(axis=0) > tol) | (u.min(axis=0) - v.max(axis=0) > tol)))


def audit(obj, *, closed=True, connected=True, self_intersections=False):
    """Read-only topology and winding checks on the base cage in local space.

    Optional BVH checks concern non-adjacent triangles only. Intersecting parts,
    evaluated modifiers and skinning are outside this test.
    """
    if getattr(obj, "type", None) != "MESH" or obj.data.is_editmode:
        raise ValueError("Expected a Blender mesh object outside Edit Mode")
    mesh = obj.data
    errors = []
    result = {
        "ok": False,
        "errors": errors,
        "vertices": len(mesh.vertices),
        "faces": len(mesh.polygons),
        "triangles": len(mesh.loop_triangles),
    }
    if not mesh.polygons:
        errors.append("Empty mesh")
        return result
    coords = uv._read(mesh.vertices, "co", 3, np.float32).astype(float)
    if not np.isfinite(coords).all():
        errors.append("Non-finite vertex coordinates")
        return result
    indices = uv._read(mesh.loop_triangles, "vertices", 3)
    a, b, c = coords[indices].transpose(1, 0, 2)
    cross = np.cross(b - a, c - a)
    areas = np.linalg.norm(cross, axis=1) * 0.5
    volume = float(np.sum((a - coords[0]) * cross) / 6.0)
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        boundary = sum(e.is_boundary for e in bm.edges)
        result.update(
            edges=len(bm.edges),
            boundary_edges=boundary,
            loose_vertices=sum(not v.link_faces for v in bm.verts),
            bad_edges=sum(not (e.is_manifold or e.is_boundary) for e in bm.edges),
            bad_vertices=sum(not v.is_manifold for v in bm.verts),
            inconsistent_winding=sum(e.is_manifold and not e.is_contiguous for e in bm.edges),
            degenerate_triangles=int((areas <= 0).sum()),
            area=float(areas.sum()),
            signed_volume=volume if boundary == 0 else None,
        )
    finally:
        bm.free()
    edges = uv._read(mesh.edges, "vertices", 2)
    components = uv._components(len(coords), edges[:, 0], edges[:, 1])
    result["components"] = int(components.max()) + 1
    for key in (
        "loose_vertices",
        "bad_edges",
        "bad_vertices",
        "inconsistent_winding",
        "degenerate_triangles",
    ):
        if result[key]:
            errors.append(f"{key}: {result[key]}")
    if closed and boundary:
        errors.append(f"Open boundary edges: {boundary}")
    if connected and result["components"] != 1:
        errors.append(f"Disconnected pieces: {result['components']}")
    if not boundary:
        if result["components"] == 1:
            volumes = [volume]
        else:
            # Oppositely wound closed parts can otherwise hide in the total.
            first = np.unique(components, return_index=True)[1]
            labels = components[indices[:, 0]]
            reference = coords[first[labels]]
            local = np.sum((a - reference) * cross, axis=1) / 6.0
            volumes = np.bincount(labels, weights=local, minlength=len(first))
            result["signed_volume"] = float(volumes.sum())
        if min(volumes) <= 0:
            errors.append("Expected a positive signed volume for each closed component")
    if self_intersections and not result["degenerate_triangles"]:
        tree = BVHTree.FromPolygons(coords.tolist(), indices.tolist(), all_triangles=True)
        hits = []
        for i, j in tree.overlap(tree):
            if (
                i < j
                and not set(indices[i]).intersection(indices[j])
                and not _triangles_separated(coords[indices[i]], coords[indices[j]])
            ):
                hits.append([i, j])
                if len(hits) >= 16:
                    break
        result["intersection_examples"] = hits
        if hits:
            errors.append(f"Non-adjacent triangle intersection: {hits[0]}")
    result["ok"] = not errors
    return result


def audit_poses(objects, frames, *, closed=True, connected=True, self_intersections=True):
    """Check evaluated local geometry after deformation, restoring the time cursor.

    Accepts subframes. Reports up to 16 failures with object names and times.
    Volume ratios compare local-space meshes to the first requested sample.
    This does not test collisions between separate objects.
    """
    items = uv._objects(objects)
    times = [float(f) for f in frames]
    limits = bpy.types.Scene.bl_rna.functions["frame_set"].parameters["frame"]
    if not times or not all(limits.hard_min <= f <= limits.hard_max for f in times):
        raise ValueError("Expected finite Blender frame numbers")
    context = bpy.context
    for obj in items:
        if obj.data.is_editmode or obj.name not in context.view_layer.objects:
            raise ValueError(f"{obj.name}: expected a mesh in the current view layer outside Edit Mode")
    scene = context.scene
    previous = scene.frame_current, scene.frame_subframe
    errors, failed = [], 0
    reference, ratios = {}, []
    try:
        for time in times:
            whole = math.floor(time)
            scene.frame_set(whole, subframe=time - whole)
            graph = context.evaluated_depsgraph_get()
            for obj in items:
                current = obj.evaluated_get(graph)
                report = audit(
                    current, closed=closed, connected=connected, self_intersections=self_intersections
                )
                if not report["ok"]:
                    failed += 1
                    if len(errors) < 16:
                        errors.append(f"{obj.name} at {time:g}: " + ", ".join(report["errors"]))
                volume = report.get("signed_volume")
                first = reference.setdefault(obj.name, volume)
                if volume is not None and first is not None and first > 0:
                    ratios.append(volume / first)
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
    return {
        "ok": failed == 0,
        "errors": errors,
        "failed": failed,
        "samples": len(times) * len(items),
        "objects": len(items),
        "frames": len(times),
        "volume_ratio_min": min(ratios, default=None),
        "volume_ratio_max": max(ratios, default=None),
    }
