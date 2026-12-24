"""Deterministic single-tile UVs on Blender source meshes, without editor operators.

The coordinates live on face corners. Packing preserves chart shape and handedness.
Call before painting textures or baking normal maps. No evaluated mesh is modified.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


def _read(elements, attr, width=1, dtype=np.int32):
    data = np.empty(len(elements) * width, dtype=dtype)
    elements.foreach_get(attr, data)
    return data if width == 1 else data.reshape(-1, width)


def _cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def _signed_areas(triangles):
    a, b, c = triangles.transpose(1, 0, 2)
    return _cross(b - a, c - a) * 0.5


def _face_loops(mesh):
    starts = _read(mesh.polygons, "loop_start")
    ends = np.append(starts[1:], len(mesh.loops))
    face = np.repeat(np.arange(len(starts), dtype=np.int32), ends - starts)
    nxt = np.arange(1, len(mesh.loops) + 1, dtype=np.int32)
    nxt[ends - 1] = starts
    return face, nxt, starts


def _planar(mesh):
    """Face-local metric projection for arbitrary planar polygons."""
    points = _read(mesh.vertices, "co", 3, np.float32).astype(float)
    coords = points[_read(mesh.loops, "vertex_index")]
    face, nxt, starts = _face_loops(mesh)
    rel = coords - coords[starts][face]
    normals = np.add.reduceat(np.cross(rel, rel[nxt]), starts)
    lengths = np.linalg.norm(normals, axis=1)
    if np.any(lengths <= 0):
        raise ValueError("Cannot project a face with zero area")
    normals /= lengths[:, None]
    u = rel[starts + 1].copy()
    u -= normals * np.sum(normals * u, axis=1)[:, None]
    lengths = np.linalg.norm(u, axis=1)
    if np.any(lengths <= 0):
        raise ValueError("Cannot project a face with a collapsed first edge")
    u /= lengths[:, None]
    v = np.cross(normals, u)
    return np.column_stack([np.sum(rel * axis[face], axis=1) for axis in (u, v)])


def _components(count, left, right):
    """Deterministic union by index and pointer jumping on a face adjacency list."""
    parent = np.arange(count, dtype=np.int32)
    while len(left):
        a, b = parent[left], parent[right]
        changed = a != b
        if not changed.any():
            break
        a, b = a[changed], b[changed]
        np.minimum.at(parent, np.maximum(a, b), np.minimum(a, b))
        while not np.array_equal(parent, parent[parent]):
            parent = parent[parent]
        left, right = left[changed], right[changed]
    return np.unique(parent, return_inverse=True)[1]


def _islands(mesh, coords, face, nxt, groups=None):
    # Two faces are connected only across a shared mesh edge with equal UVs
    # at BOTH endpoints. A shared UV point alone does not weld islands.
    edges = _read(mesh.loops, "edge_index")
    verts = _read(mesh.loops, "vertex_index")
    counts = np.bincount(edges, minlength=len(mesh.edges))
    paired = counts == 2
    order = np.argsort(edges, kind="stable")
    last = np.cumsum(counts)[paired] - 1
    a, b = order[last - 1], order[last]
    same_direction = verts[a] == verts[b]
    p, q = np.where(same_direction, b, nxt[b]), np.where(same_direction, nxt[b], b)
    continuous = ((coords[a] == coords[p]) & (coords[nxt[a]] == coords[q])).all(axis=1)
    if groups is not None:
        groups = np.asarray(groups)
        if groups.shape != (len(mesh.polygons),):
            raise ValueError("Expected one chart group per polygon")
        continuous &= groups[face[a]] == groups[face[b]]
    seam = np.ones(len(mesh.edges), dtype=bool)
    seam[paired] = ~continuous
    island = _components(len(mesh.polygons), face[a[continuous]], face[b[continuous]])
    return island[face], seam


@dataclass
class _Surface:
    obj: object
    uv: np.ndarray
    loops: np.ndarray
    faces: np.ndarray
    xyz: np.ndarray
    area3d: np.ndarray
    island: np.ndarray
    seam: np.ndarray

    @classmethod
    def read(cls, obj, coords=None, groups=None):
        mesh = obj.data
        if not mesh.polygons:
            raise ValueError(f"{obj.name}: empty mesh")
        if mesh.is_editmode:
            raise ValueError(f"{obj.name}: leave Edit Mode before UV operations")
        if coords is None:
            if mesh.uv_layers.active is None:
                raise ValueError(f"{obj.name}: no active UV map")
            coords = _read(mesh.uv_layers.active.uv, "vector", 2, np.float32).astype(float)
        if coords.shape != (len(mesh.loops), 2) or not np.isfinite(coords).all():
            raise ValueError(f"{obj.name}: expected a finite UV pair per face corner")
        face, nxt, _ = _face_loops(mesh)
        island, seam = _islands(mesh, coords, face, nxt, groups)
        loops = _read(mesh.loop_triangles, "loops", 3)
        if not len(loops):
            raise ValueError(f"{obj.name}: no triangles")
        positions = _read(mesh.vertices, "co", 3, np.float32).astype(float)
        # Translation is irrelevant to area. Dropping it avoids cancellation.
        xyz = positions @ np.asarray(obj.matrix_world.to_3x3()).T
        tri = xyz[_read(mesh.loops, "vertex_index")[loops]]
        a, b, c = tri.transpose(1, 0, 2)
        area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
        if not np.isfinite(area).all():
            raise ValueError(f"{obj.name}: non-finite surface area")
        return cls(obj, coords, loops, face[loops[:, 0]], tri, area, island, seam)

    @property
    def count(self):
        return int(self.island.max()) + 1

    def bounds(self):
        lo = np.full((self.count, 2), np.inf)
        hi = np.full((self.count, 2), -np.inf)
        np.minimum.at(lo, self.island, self.uv)
        np.maximum.at(hi, self.island, self.uv)
        return lo, hi

    def normalized(self):
        areas = _signed_areas(self.uv[self.loops])
        if (self.area3d <= 0).any() or (areas <= 0).any():
            raise ValueError(f"{self.obj.name}: collapsed geometry or flipped/degenerate UV triangle")
        labels = self.island[self.loops[:, 0]]
        factor = np.sqrt(np.bincount(labels, self.area3d) / np.bincount(labels, areas))
        lo, hi = self.bounds()
        local = (self.uv - lo[self.island]) * factor[self.island, None]
        size = (hi - lo) * factor[:, None]
        if not np.isfinite(size).all() or (size <= 0).any():
            raise ValueError(f"{self.obj.name}: invalid chart dimensions")
        return local, size

    def write(self, points, *, seams=False):
        mesh = self.obj.data
        data = np.ascontiguousarray(points, dtype=np.float32)
        mesh.uv_layers.active.uv.foreach_set("vector", data.ravel())
        if seams:
            mesh.edges.foreach_set("use_seam", self.seam)
        mesh.update()


def _settings(resolution, padding_px):
    if isinstance(resolution, bool) or not isinstance(resolution, (int, np.integer)) or resolution < 1:
        raise ValueError("resolution must be a positive integer")
    if not math.isfinite(padding_px) or padding_px < 0 or padding_px * 2 >= resolution:
        raise ValueError("padding_px must be non-negative and below half the resolution")


def _objects(objects):
    items = [objects] if hasattr(objects, "type") else list(objects)
    if not items or any(getattr(o, "type", None) != "MESH" for o in items):
        raise ValueError("Expected one or more Blender mesh objects")
    return items


def _asset_layer_errors(objects):
    """Check the BP single-atlas contract without changing any UV selection."""
    errors = []
    for obj in objects:
        if obj.type != "MESH":
            continue
        layers = obj.data.uv_layers
        if len(layers) == 1 and layers.active == layers[0] and layers[0].active_render:
            continue
        edit = layers.active.name if layers.active else None
        render = next((layer.name for layer in layers if layer.active_render), None)
        errors.append(
            f"{obj.name}: expected exactly one UV map active for editing and rendering "
            f"(glTF TEXCOORD_0), found {len(layers)}, edit={edit!r}, render={render!r}"
        )
    return errors


def _layout(sizes, resolution, padding_px, rotate):
    """Try both shelf axes and retain the largest feasible shared density."""
    # Extra room for roundoff when the final coordinates are stored as float32.
    gap = padding_px + 2 * np.finfo(np.float32).eps.item() * resolution
    limit = resolution - gap
    upper = min((limit - gap) / sizes.max(), limit / math.sqrt((sizes[:, 0] * sizes[:, 1]).sum()))
    best = 0.0
    placement = None
    options = [(False, False), (True, False)]
    if rotate:
        options += [(False, True), (True, True)]
    for transpose, allow_turn in options:
        wh = sizes[:, ::-1].copy() if transpose else sizes.copy()
        turn = np.zeros(len(sizes), dtype=bool)
        if allow_turn:
            turn = wh[:, 1] > wh[:, 0]
            wh[turn] = wh[turn, ::-1]
        # Quantised sort keys avoid unstable ties for near-identical parts.
        keys = np.round(wh / wh.max(), 6)
        order = np.lexsort((-keys[:, 0], -keys[:, 1]))
        dims = wh[order].tolist()
        lo, hi = best, float(upper)
        for _ in range(22):
            scale = (lo + hi) * 0.5
            x = y = height = 0.0
            origins = []
            for w, h in dims:
                w, h = w * scale + gap, h * scale + gap
                if x + w > limit:
                    y += height
                    x = height = 0.0
                if y + h > limit or w > limit:
                    break
                origins.append((x + gap, y + gap))
                height = max(height, h)
                x += w
            if len(origins) < len(dims):
                hi = scale
            else:
                lo = best = scale
                offsets = np.empty_like(sizes)
                offsets[order] = origins
                placement = offsets[:, ::-1] if transpose else offsets, turn
    if placement is None or best <= 0:
        raise ValueError("Insufficient atlas space for the requested padding and islands")
    return best, *placement


def _spatial_pairs(lo, hi, batch):
    """Traverse a binary AABB hierarchy of Morton-ordered UV rectangles."""

    def spread(x):
        # Interleave the low 16 bits of each coordinate. Ties keep input order.
        for shift, mask in ((8, 0x00FF00FF), (4, 0x0F0F0F0F), (2, 0x33333333), (1, 0x55555555)):
            x = (x | (x << shift)) & mask
        return x

    center = (lo + hi) * 0.5
    span = np.maximum(np.ptp(center, axis=0), 1e-20)
    x, y = ((center - center.min(axis=0)) / span * 65535).astype(np.uint32).T
    order = np.argsort(spread(x) | (spread(y) << 1), kind="stable")
    levels = [(lo[order].T.copy(), hi[order].T.copy())]
    while levels[-1][0].shape[1] > 1:
        a, b = levels[-1]
        starts = np.arange(0, a.shape[1], 2)
        levels.append((np.minimum.reduceat(a, starts, axis=1), np.maximum.reduceat(b, starts, axis=1)))

    def visit(level, a, b):
        lower, upper = levels[level]
        x = np.repeat(a * 2, 4)
        y = np.repeat(b * 2, 4)
        x.reshape(-1, 4)[:, 2:] += 1
        y[1::2] += 1
        # Keep one half of the pair matrix and omit diagonal pairs at leaves.
        valid = (x <= y if level else x < y) & (y < lower.shape[1])
        x, y = x[valid], y[valid]
        for start, end in zip(lower, upper):
            hit = (start[x] < end[y]) & (start[y] < end[x])
            x, y = x[hit], y[hit]
        if not len(x):
            return
        if not level:
            yield order[x], order[y]
            return
        # Cap memory even for a malicious or accidental stack of identical UVs.
        for i in range(0, len(x), batch // 4):
            sl = slice(i, i + batch // 4)
            yield from visit(level - 1, x[sl], y[sl])

    root = np.zeros(1, dtype=np.int32)
    yield from visit(len(levels) - 2, root, root)


def _pairs(lo, hi, batch=65536):
    """Sweep small sets. Dense grids use a hierarchy for both axes."""
    if len(lo) < 2:
        return
    if len(lo) >= 2048:
        yield from _spatial_pairs(lo, hi, batch)
        return
    candidates = []
    for axis in (0, 1):
        order = np.argsort(lo[:, axis], kind="stable")
        end = np.searchsorted(lo[order, axis], hi[order, axis], side="left")
        counts = np.maximum(0, end - np.arange(len(lo)) - 1)
        candidates.append((int(counts.sum()), axis, order, counts))
    total, axis, order, counts = min(candidates, key=lambda entry: entry[0])
    offsets = np.cumsum(counts)
    other = 1 - axis
    for start in range(0, total, batch):
        ids = np.arange(start, min(start + batch, total))
        row = np.searchsorted(offsets, ids, side="right")
        col = row + 1 + ids - offsets[row] + counts[row]
        a, b = order[row], order[col]
        mask = (lo[a, other] < hi[b, other]) & (lo[b, other] < hi[a, other])
        if mask.any():
            yield a[mask], b[mask]


def _intersections(triangles, max_hits=16):
    """Separating-axis test. Boundary contact alone is allowed."""
    tri = triangles.copy()
    neg = _signed_areas(tri) < 0
    tri[neg] = tri[neg, ::-1]
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    hits = []
    for a, b in _pairs(lo, hi):
        for side in (0, 1):
            for edge in range(3):
                if not len(a):
                    break
                src, dst = (a, b) if side == 0 else (b, a)
                start = tri[src, edge]
                delta = tri[src, (edge + 1) % 3] - start
                d = _cross(delta[:, None, :], tri[dst] - start[:, None, :])
                # Compare the actual float32 corners in float64. An absolute
                # area epsilon would hide duplicate islands near the origin.
                inside = np.max(d, axis=1) > 0.0
                a, b = a[inside], b[inside]
        hits.extend(zip(a[:max_hits].tolist(), b[:max_hits].tolist()))
        if len(hits) >= max_hits:
            return hits[:max_hits]
    return hits


def relax_grid(points, initial, *, iterations=32, rigidity=0.4):
    """Relax a connected rectangular quad patch in metric UV coordinates.

    points and initial have shapes (rows, cols, 3) and (rows, cols, 2).
    Start with a nonfolding planar chart in the same units as points.
    Faces traverse column first, then row. Per-triangle fits use a blend
    of similarities (rigidity=0) and rotations (1). Boundaries can move.
    The input is unchanged. Ambiguous or overlapping results raise ValueError.
    """
    xyz = np.asarray(points, dtype=float)
    seed = np.asarray(initial, dtype=float)
    if (
        xyz.ndim != 3
        or xyz.shape[2] != 3
        or min(xyz.shape[:2]) < 2
        or seed.shape != (*xyz.shape[:2], 2)
        or not np.isfinite(xyz).all()
        or not np.isfinite(seed).all()
    ):
        raise ValueError("Expected finite matching XYZ and UV grids of at least 2x2")
    if (
        not 0 <= rigidity <= 1
        or isinstance(iterations, bool)
        or not isinstance(iterations, (int, np.integer))
        or iterations < 1
    ):
        raise ValueError("Expected rigidity in [0,1] and a positive iteration count")
    ids = np.arange(seed.size // 2).reshape(xyz.shape[:2])
    cells = np.stack((ids[:-1, :-1], ids[:-1, 1:], ids[1:, 1:], ids[1:, :-1]), axis=2).reshape(-1, 4)
    # Fit both diagonals so UVs also work with alternative quad triangulations.
    triangles = np.concatenate([np.roll(cells, i, axis=1)[:, :3] for i in (0, 2, 1, 3)])
    result = _relax_triangles(xyz.reshape(-1, 3), seed.reshape(-1, 2), triangles, iterations, rigidity)
    if _intersections(result[triangles[: 2 * len(cells)]], 1):
        raise ValueError("Relaxation overlapped the chart. Adjust the seed or split the grid")
    return result.reshape(seed.shape)


def _relax_triangles(xyz, seed, triangles, iterations, rigidity):
    """Local triangle fits on indexed metric coordinates. Caller checks global overlap."""
    abc = xyz[triangles]
    a, b = (abc[:, 1:] - abc[:, :1]).transpose(1, 0, 2)
    length = np.linalg.norm(a, axis=1)
    area2 = np.linalg.norm(np.cross(a, b), axis=1)
    if np.any(area2 <= 0) or np.any(_signed_areas(seed[triangles]) <= 0):
        raise ValueError("Collapsed or flipped input cell")
    # Complex coordinates make each best-fitting planar rotation a unit phase.
    third = (np.sum(a * b, axis=1) + 1j * area2) / length
    rest = np.column_stack((np.zeros_like(length), length, third))
    rest -= rest.mean(axis=1, keepdims=True)
    norm2 = np.sum(np.abs(rest) ** 2, axis=1)
    weights = 1 / area2
    indices = triangles.ravel()
    total = np.bincount(indices, np.repeat(weights, 3))
    z = seed[:, 0] + 1j * seed[:, 1]
    for _ in range(iterations):
        current = z[triangles]
        center = current.mean(axis=1, keepdims=True)
        phase = np.sum(rest.conj() * (current - center), axis=1)
        if np.any(phase == 0):
            raise ValueError("Ambiguous chart orientation")
        fit = rigidity * phase / np.abs(phase) + (1 - rigidity) * phase / norm2
        correction = ((center + rest * fit[:, None] - current) * weights[:, None]).ravel()
        # Simultaneous area-weighted local updates, no dense global matrix.
        du = np.bincount(indices, correction.real)
        dv = np.bincount(indices, correction.imag)
        z += 1.4 * (du + 1j * dv) / total
    result = np.column_stack((z.real, z.imag))
    if not np.isfinite(result).all() or np.any(_signed_areas(result[triangles]) <= 0):
        raise ValueError("Relaxation folded the chart. Adjust the seed or split the grid")
    return result


def _pack(surfaces, resolution, padding_px, rotate, *, seams=False):
    _settings(resolution, padding_px)
    normal = [s.normalized() for s in surfaces]
    sizes = np.vstack([entry[1] for entry in normal])
    scale, offsets, turn = _layout(sizes, resolution, padding_px, rotate)
    output = []
    i = 0
    # Preflight all writes. Collapsed coordinates and intrinsic UV folds cannot
    # be repaired by separating island rectangles.
    for surface, (points, dims) in zip(surfaces, normal):
        labels = surface.island + i
        mask = turn[labels]
        if mask.any():
            x, y = points[mask].T.copy()
            points[mask, 0] = dims[surface.island[mask], 1] - y
            points[mask, 1] = x
        result = (points * scale + offsets[labels]) / resolution
        stored = result.astype(np.float32).astype(float)[surface.loops]
        if (_signed_areas(stored) <= 0).any() or _intersections(stored, 1):
            raise ValueError(f"{surface.obj.name}: island folds, overlaps or collapses at atlas scale")
        output.append(result)
        i += surface.count
    for surface, points in zip(surfaces, output):
        surface.write(points, seams=seams)
    return {
        "objects": len(surfaces),
        "islands": i,
        "resolution": int(resolution),
        "padding_px": float(padding_px),
        "texels_per_unit": float(scale),
        "coverage": float(sum(s.area3d.sum() for s in surfaces) * (scale / resolution) ** 2),
    }


def _install(obj, coords=None, groups=None):
    """Initialize a fresh object. Explicit groups can separate coincident charts."""
    mesh = obj.data
    if coords is None:
        coords = _planar(mesh)
        groups = np.arange(len(mesh.polygons))
    surface = _Surface.read(obj, coords, groups)
    mesh.uv_layers.new(name="UVMap")
    _pack([surface], 2048, 4, False, seams=True)


def pack_atlas(objects, *, resolution=2048, padding_px=4, rotate=False):
    """Repack the active UV maps of source meshes into tile 1001.

    Groups are connected by shared edges with matching coordinates. Each chart
    gets the same average texels per world unit. The margin is the minimum
    distance both between chart rectangles and from the tile border. Optional
    quarter-turns preserve handedness. Run BEFORE texture painting and baking.
    """
    items = _objects(objects)
    if len({o.data.as_pointer() for o in items}) != len(items):
        raise ValueError("A shared mesh cannot hold two independent atlas placements")
    for obj in items:
        if not obj.data.is_editable or obj.data.users > 1:
            raise ValueError(f"{obj.name}: use an editable single-user mesh before packing")
    surfaces = [_Surface.read(o) for o in items]
    return _pack(surfaces, resolution, padding_px, rotate)


def _distortion(surface):
    """Singular-value ratio of the per-triangle UV to world Jacobian."""
    return _triangle_stretch(surface.xyz, surface.uv[surface.loops], surface.area3d)


def _triangle_stretch(xyz, coords, areas=None):
    a, b, c = coords.transpose(1, 0, 2)
    p, q, r = xyz.transpose(1, 0, 2)
    x, y = b - a, c - a
    e, f = q - p, r - p
    if areas is None:
        areas = np.linalg.norm(np.cross(e, f), axis=1) * 0.5
    # ||J||_F^2 / area_scale = k + 1/k for k = sigma_max / sigma_min.
    # Cancel a shared determinant before dividing to avoid per-triangle SVD.
    du = e * y[:, 1:2] - f * x[:, 1:2]
    dv = f * x[:, :1] - e * y[:, :1]
    with np.errstate(invalid="ignore", divide="ignore"):
        half = np.sum(du * du + dv * dv, axis=1) / (4 * areas * np.abs(_cross(x, y)))
    half = np.maximum(1.0, half)
    return half + np.sqrt(half - 1.0) * np.sqrt(half + 1.0)


def audit(objects, *, resolution=2048, padding_px=0):
    """Read-only UV checks over the entire object set, including cross-mesh hits.

    Padding verification uses chart bounding boxes, matching pack_atlas. Set it
    to zero to accept interlocking charts. Overlap examples are capped at 16.
    """
    _settings(resolution, padding_px)
    items = _objects(objects)
    errors, surfaces = [], []
    for obj in items:
        try:
            surfaces.append(_Surface.read(obj))
        except ValueError as exc:
            errors.append(str(exc))
    report = {
        "ok": False,
        "errors": errors,
        "objects": len(items),
        "islands": sum(s.count for s in surfaces),
        "triangles": 0,
        "out_of_bounds": 0,
        "degenerate": 0,
        "flipped": 0,
        "overlaps": [],
        "coverage": 0.0,
    }
    if not surfaces:
        return report
    triangles = np.vstack([s.uv[s.loops] for s in surfaces])
    areas = _signed_areas(triangles)
    world = np.concatenate([s.area3d for s in surfaces])
    report.update(
        triangles=len(triangles),
        out_of_bounds=int(np.count_nonzero(((triangles < 0) | (triangles > 1)).any(axis=(1, 2)))),
        degenerate=int(np.count_nonzero((areas == 0) | (world == 0))),
        flipped=int(np.count_nonzero(areas < 0)),
        coverage=float(np.abs(areas).sum()),
    )
    for key in ("out_of_bounds", "degenerate", "flipped"):
        if report[key]:
            errors.append(f"{key}: {report[key]} triangle(s)")
    ends = np.cumsum([len(s.loops) for s in surfaces])

    def location(i):
        index = int(np.searchsorted(ends, i, side="right"))
        s = surfaces[index]
        face = int(s.faces[i - (ends[index - 1] if index else 0)])
        return [s.obj.name, face]

    for a, b in _intersections(triangles):
        report["overlaps"].append([location(a), location(b)])
    if report["overlaps"]:
        errors.append(f"Overlapping UVs at {report['overlaps'][0]}")
    if padding_px > 0:
        boxes = [s.bounds() for s in surfaces]
        lo = np.vstack([pair[0] for pair in boxes])
        hi = np.vstack([pair[1] for pair in boxes])
        tolerance = 2.0 * float(np.finfo(np.float32).eps)
        gap = max(0.0, padding_px / resolution - tolerance)
        if lo.min() < gap or hi.max() > 1.0 - gap:
            errors.append("Insufficient padding from tile border")
        if next(_pairs(lo, hi + gap), None) is not None:
            errors.append("Insufficient padding between chart rectangles")
    if not report["degenerate"]:
        density = resolution * np.sqrt(np.abs(areas) / world)
        stretch = np.concatenate([_distortion(s) for s in surfaces])
        report.update(
            texels_per_unit_median=float(np.median(density)),
            stretch_p95=float(np.percentile(stretch, 95)),
            stretch_max=float(stretch.max()),
        )
    report["ok"] = not errors
    return report
