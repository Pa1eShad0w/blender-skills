"""Solid fabric panels from paired rails or any regular, nonfolding surface grid."""

import numpy as np

from . import geometry, uv


def _round_edge(chart, perimeter, size, edge):
    """Limit bevel slope by distance to the nearest projected rim segment."""
    radius = size.reshape(-1) * 0.5
    if edge == 1:
        return radius.reshape(size.shape)
    rim = chart[np.concatenate([row[:-1] for row in perimeter])]
    direction = np.roll(rim, -1, axis=0) - rim
    length2 = np.sum(direction**2, axis=1)
    if (length2 == 0.0).any():
        raise ValueError("Collapsed rim edge")
    step = max(1, 65536 // len(rim))
    for begin in range(0, len(chart), step):
        rows = slice(begin, begin + step)
        relative = chart[rows, None, :] - rim
        t = np.sum(relative * direction, axis=2) / length2
        relative -= np.clip(t, 0, 1)[..., None] * direction
        distance = np.sqrt(np.min(np.sum(relative**2, axis=2), axis=1))
        radius[rows] = np.minimum(radius[rows], edge * radius[rows] + 0.65 * distance)
    return radius.reshape(size.shape)


def _face_chart(points, seed, turns):
    """Try a local metric fit. Preserve the projected chart on a fold or regression."""
    try:
        fitted = uv.relax_grid(points, seed, iterations=48, rigidity=0.2)
    except ValueError:
        return seed.reshape(-1, 2)
    seed = seed.reshape(-1, 2)
    fitted = fitted.reshape(-1, 2)
    xyz = points.reshape(-1, 3)[turns]
    before = uv._triangle_stretch(xyz, seed[turns])
    after = uv._triangle_stretch(xyz, fitted[turns])
    return fitted if after.max() < before.max() and after.mean() < before.mean() else seed


def panel(name, grid, thickness, *, axis=(0, 1, 0), edge=0.4, relax=True, collection=None):
    """Thicken an oriented grid along a fixed projection axis.

    grid has shape (rows, columns, 3). Column tangent cross row tangent
    must point towards axis. thickness is a positive scalar or a field
    broadcastable to (rows, columns). edge scales thickness at the rim.
    The first vertex block is the -axis skin, the second is the +axis skin.
    Set relax=False to keep a projected UV chart on each painted surface.
    """
    mid = np.asarray(grid, dtype=float)
    if (
        mid.ndim != 3
        or mid.shape[2] != 3
        or min(mid.shape[:2]) < 2
        or not np.isfinite(mid).all()
        or not 0 < edge <= 1
    ):
        raise ValueError("Expected a finite grid of at least 2x2 points and edge in (0,1]")
    size = np.broadcast_to(np.asarray(thickness, dtype=float), mid.shape[:2])
    if np.any(size <= 0) or not np.isfinite(size).all():
        raise ValueError("Panel thickness must be finite and positive")
    axis = geometry._unit(geometry._vector(axis))
    projection = mid @ np.stack(geometry._basis(axis, None)).T
    h, w = size.shape
    ids = np.arange(h * w).reshape(h, w)
    perimeter = [ids[0], ids[:, -1], ids[-1, ::-1], ids[::-1, 0]]
    chart = projection.reshape(-1, 2)
    radius = _round_edge(chart, perimeter, size, edge)
    delta = radius[..., None] * axis
    skins = np.stack((mid - delta, mid + delta)).reshape(-1, 3)
    # Keep the full continuous face for painting. A positive projection
    # on both triangulations prevents an alternative diagonal from folding.
    cells = np.stack((ids[:-1, :-1], ids[:-1, 1:], ids[1:, 1:], ids[1:, :-1]), axis=2).reshape(-1, 4)
    turns = cells[:, [[0, 1, 2], [1, 2, 3], [2, 3, 0], [3, 0, 1]]].reshape(-1, 3)
    if (uv._signed_areas(chart[turns]) <= 0).any():
        raise ValueError(f"{name}: cell folds or faces away from the projection axis")
    faces = [cells[:, ::-1], cells + h * w]
    front, back = chart, chart
    if relax:
        front, back = (_face_chart(points, projection, turns) for points in skins.reshape(2, h, w, 3))
    charts = [front[cells[:, ::-1]] * (1.0, -1.0), back[cells]]
    # Each wall is a ruled strip parallel to axis. Arc length in the
    # projection plus the actual axial height is an isometric development.
    depth = skins @ axis
    for side in perimeter:
        length = np.linalg.norm(np.diff(chart[side], axis=0), axis=1)
        u = np.insert(length.cumsum(), 0, 0.0)
        a, b = side[:-1], side[1:]
        wall = np.stack((a, b, b + h * w, a + h * w), axis=1)
        faces.append(wall)
        arc = np.stack((u[:-1], u[1:], u[1:], u[:-1]), axis=1)
        charts.append(np.stack((arc, depth[wall]), axis=2))
    groups = np.repeat(np.arange(len(faces)), [len(block) for block in faces])
    return geometry.build_mesh(
        name,
        skins,
        np.vstack(faces),
        uv_faces=np.vstack(charts),
        chart_ids=groups,
        smooth=True,
        collection=collection,
    )
