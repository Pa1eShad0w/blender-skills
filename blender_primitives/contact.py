"""Check explicitly authored contact relationships on evaluated triangle surfaces."""

from itertools import chain
from math import floor

import bpy
from mathutils.bvhtree import BVHTree
import numpy as np

from .animation import _sampling, _frame


def _pairs(parts, pairs):
    unique = {}
    for first, second in pairs:
        if first == second:
            raise ValueError(f"self pair {first!r}: use geometry.audit_poses for self-intersection")
        for name in (first, second):
            if name not in parts or parts[name].type != "MESH":
                raise ValueError(f"missing mesh {name!r}")
        if parts[first] == parts[second]:
            raise ValueError("the pair must refer to two distinct objects")
        unique.setdefault(tuple(sorted((first, second))), (first, second))
    return unique


def _bounds(evaluated):
    """Conservative world AABBs from transformed evaluated bounding boxes."""
    bounds = np.asarray([obj.bound_box for obj in evaluated], dtype=np.float64)
    matrices = np.asarray([obj.matrix_world for obj in evaluated], dtype=np.float64)
    centers = (bounds.max(axis=1) + bounds.min(axis=1)) * 0.5
    radii = np.ptp(bounds, axis=1) * 0.5
    world = matrices[:, :3, :3]
    position = np.einsum("nij,nj->ni", world, centers) + matrices[:, :3, 3]
    half = np.einsum("nij,nj->ni", np.abs(world), radii)
    if not (np.isfinite(position).all() and np.isfinite(half).all()):
        raise ValueError("invalid bounds")
    # The BVH works in float32. Round outwards at broad phase, never to make a contact.
    pad = 8.0 * np.finfo(np.float32).eps * (1.0 + np.abs(position) + half)
    return position - half - pad, position + half + pad


def _tree(obj, graph):
    matrix = obj.matrix_world
    mesh = obj.data
    if not mesh.polygons:
        raise ValueError(f"mesh has no faces: {obj.name}")
    if np.array_equal(matrix, np.eye(4)):
        return BVHTree.FromObject(obj.original, graph)
    xyz = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", xyz.ravel())
    world = np.asarray(matrix)
    xyz = xyz @ world[:3, :3].T + world[:3, 3]
    tri = np.empty((len(mesh.loop_triangles), 3), dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", tri.ravel())
    return BVHTree.FromPolygons(xyz, tri, all_triangles=True)


def audit(parts, frames, *, touch=(), clear=(), max_examples=12):
    """Check *surface intersections* on sampled frames. Restore the current subframe.

    parts maps stable tags to Mesh objects. touch/clear contain pairs of tags.
    Slight interpenetration is intentional for attached pieces. A fully nested
    shell does not intersect the outer surface. No volume, distance, coplanar
    tangency or between-frame collision guarantee.
    """
    touch = _pairs(parts, touch)
    clear = _pairs(parts, clear)
    if set(touch) & set(clear):
        raise ValueError("a pair cannot be both touch and clear")
    times = tuple(dict.fromkeys(map(_frame, frames)))
    if not times or not (touch or clear) or type(max_examples) is not int or max_examples < 1:
        raise ValueError("supply frames, at least one pair, and a positive example limit")
    pairs = list(chain(touch.values(), clear.values()))
    names = list(dict.fromkeys(chain.from_iterable(pairs)))
    index = {k: i for i, k in enumerate(names)}
    source = [parts[k] for k in names]
    first, second = np.asarray([(index[a], index[b]) for a, b in pairs]).T
    expected = np.arange(len(pairs)) < len(touch)
    failures, candidates, examples = 0, 0, []
    with _sampling() as scene:
        for frame in times:
            scene.frame_set(floor(frame), subframe=frame - floor(frame))
            graph = bpy.context.evaluated_depsgraph_get()
            evaluated = [o.evaluated_get(graph) for o in source]
            if any(not o.data.polygons for o in evaluated):
                raise ValueError("empty evaluated surface")
            lo, hi = _bounds(evaluated)
            near = np.all((hi[first] >= lo[second]) & (hi[second] >= lo[first]), axis=1)
            actual = np.zeros(len(pairs), dtype=bool)
            trees = {}
            for i in np.flatnonzero(near):
                a, b = first[i], second[i]
                for j in (a, b):
                    if j not in trees:
                        trees[j] = _tree(evaluated[j], graph)
                actual[i] = bool(trees[a].overlap(trees[b]))
            candidates += int(near.sum())
            wrong = np.flatnonzero(actual != expected)
            failures += len(wrong)
            for i in wrong[: max_examples - len(examples)]:
                examples.append(
                    {"frame": frame, "pair": pairs[i], "expected": "touch" if expected[i] else "clear"}
                )
    return {
        "ok": failures == 0,
        "frames": len(times),
        "touch": len(touch),
        "clear": len(clear),
        "samples": len(pairs) * len(times),
        "candidates": candidates,
        "failed": failures,
        "errors": examples,
    }
