"""Matrix-free Dirichlet solve on a mesh edge graph for skin.harmonic_weights."""

import bpy
import numpy as np


def _cg(apply, diagonal, rhs, tolerance, iterations):
    """Jacobi-preconditioned conjugate gradients on the free vertices."""
    x = np.zeros_like(rhs)
    residual = rhs.copy()
    direction = residual / diagonal
    norm = np.sum(residual * direction)
    if norm == 0.0:
        return x
    threshold = tolerance * tolerance * norm
    for _ in range(iterations):
        product = apply(direction)
        curvature = np.sum(direction * product)
        if not curvature > 0:
            raise ValueError("ill-conditioned edge graph, check degenerate edges")
        step = norm / curvature
        x += step * direction
        residual -= step * product
        pre = residual / diagonal
        new_norm = np.sum(residual * pre)
        if new_norm <= threshold:
            return x
        direction *= new_norm / norm
        direction += pre
        norm = new_norm
    raise ValueError("harmonic weights did not converge, add pins or increase max_iterations")


def solve(obj, pinned, limit, tolerance, iterations):
    if not 0.0 < tolerance < 1.0 or type(iterations) is not int or iterations < 1:
        raise ValueError("expected tolerance in (0,1) and a positive iteration count")
    mesh = obj.data
    n = len(mesh.vertices)
    if len(pinned) == n:
        return [pinned[i] for i in range(n)]

    # Edge lengths use the linear part only. Rigid translation cancels.
    bpy.context.view_layer.update()
    points = np.empty(n * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", points)
    co = points.reshape(n, 3) @ np.asarray(obj.matrix_world.to_3x3()).T
    edges = np.empty(2 * len(mesh.edges), dtype=np.int32)
    mesh.edges.foreach_get("vertices", edges)
    a, b = edges[::2], edges[1::2]
    length = np.linalg.norm(co[a] - co[b], axis=1)
    if np.any(length <= 1e-12) or not np.isfinite(length).all():
        raise ValueError("harmonic weights require finite, non-collapsed edges")

    # Inverse edge length gives linear interpolation on unevenly sampled paths.
    src, dst = np.r_[a, b], np.r_[b, a]
    conductance = np.tile(1.0 / length, 2)
    fixed = np.array(sorted(pinned), dtype=np.intp)
    mask = np.ones(n, dtype=bool)
    mask[fixed] = False
    free = np.flatnonzero(mask)
    m = len(free)
    local = np.full(n, -1, dtype=np.intp)
    local[free] = np.arange(m)
    diagonal = np.bincount(src, conductance, minlength=n)[free]
    if not np.all(diagonal > 0):
        raise ValueError("pin every isolated vertex")
    interior = mask[src] & mask[dst]
    boundary = mask[src] & ~mask[dst]
    i, j, w = local[src[interior]], local[dst[interior]], conductance[interior]
    u, v, g = local[src[boundary]], dst[boundary], conductance[boundary]

    def apply(x):
        return diagonal * x - np.bincount(i, w * x[j], minlength=m)

    # Stream one label at a time. The output table is O(vertices * limit).
    names = sorted({name for row in pinned.values() for name in row})
    k = min(len(names), limit)
    best = np.zeros((m, k), dtype=np.float64)
    ids = np.zeros((m, k), dtype=np.int32)
    mass = np.zeros(m)
    rows = np.arange(m)
    bc = np.zeros(n)
    for index, name in enumerate(names):
        bc[fixed] = [pinned[p].get(name, 0.0) for p in fixed]
        rhs = np.bincount(u, g * bc[v], minlength=m).astype(np.float64, copy=False)
        values = _cg(apply, diagonal, rhs, tolerance, iterations)
        mass += values
        minimum = best.argmin(axis=1)
        change = values > best[rows, minimum]
        best[change, minimum[change]] = values[change]
        ids[change, minimum[change]] = index
    # An unpinned component has zero right-hand side and remains exactly zero.
    if not np.isfinite(mass).all() or np.any(np.abs(mass - 1.0) > 0.001):
        raise ValueError("pin every connected component and check solver tolerance")
    best /= best.sum(axis=1, keepdims=True)
    result = [pinned.get(i) for i in range(n)]
    for vertex, indices, weights in zip(free, ids.tolist(), best.tolist()):
        result[vertex] = {names[i]: w for i, w in zip(indices, weights) if w > 0.0}
    return result
