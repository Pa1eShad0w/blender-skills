"""blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_geometry.py"""

from itertools import combinations
import json
import math
from pathlib import Path
import sys
import time

import bpy
from mathutils import Vector
from mathutils.geometry import intersect_tri_tri_2d
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import geometry as g, uv


def reject(fn, *args, **kwargs):
    before = len(bpy.data.objects), len(bpy.data.meshes)
    try:
        fn(*args, **kwargs)
    except ValueError:
        assert before == (len(bpy.data.objects), len(bpy.data.meshes))
        return
    raise AssertionError(f"{fn.__name__}: accepted invalid input")


def check(result):
    assert result["ok"], result
    json.dumps(result, allow_nan=False)
    return result


def coords(obj):
    return np.array([v.vector[:] for v in obj.data.uv_layers.active.uv])


def shapes():
    start, end = (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
    cube = g.box("Box", (0, 0, 0), (0.3, 0.4, 0.5))
    rod = g.cylinder("Rod", start, end, 0.1, segments=12)
    sleeve = g.bushing("Sleeve", (0.1, -0.2, 0.3), (1, 1, 1), 0.1, 0.04, segments=20)
    face = g.ellipsoid("Face", (0, -1, 0), (0.3, 0.18, 0.35), rings=11, segments=21)
    lens = g.ellipsoid("Lens", (0, 0, 0), (0.056, 0.017, 0.056))
    path = [(0, 0, 0), (0, 0, 0.2), (0.01, 0.02, 0.4), (0.08, 0.05, 0.65), (0.2, 0.1, 1.0)]
    elbow = g.sweep("Elbow", path, [(0.05, 0.04)] * 5, segments=16, up=(1, 0, 0), twist=0.25)
    for obj, charts in [(cube, 6), (rod, 3), (sleeve, 4), (face, 2), (elbow, 3), (lens, 2)]:
        check(g.audit(obj, self_intersections=True))
        report = check(uv.audit(obj, padding_px=4))
        assert report["islands"] == charts
        assert all(
            abs(x - y) < 1e-7 for row, ident in zip(obj.matrix_world, np.eye(4)) for x, y in zip(row, ident)
        )
        assert obj.data.uv_layers.active.name == "UVMap"
        assert sum(e.use_seam for e in obj.data.edges) > 0
    assert abs(g.audit(cube)["signed_volume"] - 0.06) < 1e-7
    assert uv.audit(lens)["stretch_max"] < 1.25
    assert len(elbow.data.vertices) == 16 * len(path)
    for i, pt in enumerate(path):
        ring = np.array([v.co[:] for v in elbow.data.vertices][i * 16 : (i + 1) * 16])
        np.testing.assert_allclose(ring.mean(axis=0), pt, atol=1e-7)
    np.testing.assert_allclose(elbow.data.vertices[0].co, (0.05, 0.0, 0.0), atol=1e-7)
    uncapped = g.sweep("Pipe", [start, end], 0.2, caps=False)
    assert not g.audit(uncapped)["ok"]
    assert check(g.audit(uncapped, closed=False))["boundary_edges"] == 32
    # Sharp shoulders where an ordinary cylindrical chart shears by over 10x.
    profile = [(0, 0.29), (0.015, 0.31), (0.045, 0.31), (0.053, 0.305), (0.085, 0.24), (0.09, 0.215)]
    turned = g.sweep("Turned", [(0, 0, z) for z, r in profile], [r for z, r in profile], segments=48)
    assert check(uv.audit(turned))["stretch_max"] < 1.30
    taper = g.sweep(
        "Ear",
        [(0, 0, z) for z in (0, 0.1, 0.25, 0.32, 0.33)],
        [(0.125, 0.074), (0.125, 0.079), (0.068, 0.051), (0.022, 0.023), (0.008, 0.01)],
        segments=20,
    )
    assert check(uv.audit(taper))["stretch_max"] < 3
    # An explicit right angle twist about +Z rotates the first corner onto +Y.
    twisted = g.sweep("Twist", [start, end], 0.3, twist=(0.0, math.pi / 2), up=(1, 0, 0))
    np.testing.assert_allclose(twisted.data.vertices[16].co, (0.0, 0.3, 1.0), atol=1e-7)
    root = g.sweep_sections([(0, 0, 0), (0, 0, 0.45)], 0.2, segments=16, up=(1, 0, 0))
    kids = [
        g.sweep_sections([(0, d * 0.12, 0.6), (0, d * 0.22, 0.86)], 0.09, segments=12, up=(1, 0, 0))
        for d in (1, -1)
    ]
    y = g.fork("Y", root, *kids)
    result = check(g.audit(y, self_intersections=True))
    assert result["vertices"] == 16 * 2 + 3 + 12 * 4
    assert result["vertices"] - result["edges"] + result["faces"] == 2
    assert sum(len(f.vertices) != 4 for f in y.data.polygons) == 3
    assert check(uv.audit(y, padding_px=4))["islands"] == 6
    reject(g.fork, "Odd", root, kids[0], kids[1][:, :-1, :])
    reject(g.fork, "Broken", root, *kids, bridge=[(0, 0, 0)])
    head = g.sweep_sections(
        [(0, 0, z) for z in (-0.9, -0.5, 0, 0.5, 0.9)],
        [0.43, 0.87, 1, 0.87, 0.43],
        segments=24,
        up=(1, 0, 0),
    )
    head_obj = g.loft("Head", head, front_chart=True)
    head_report = check(uv.audit(head_obj))
    assert head_report["islands"] == 4
    assert head_report["stretch_max"] < 1.5
    for edge in head_obj.data.edges:
        a, b = edge.vertices
        if a // 24 != b // 24:
            assert edge.use_seam == (a % 24 in (0, 12))
    reject(g.loft, "Odd", head[:, :-1, :], front_chart=True)
    return [cube, rod, sleeve, face, elbow, lens, turned, taper]


def packing(objects):
    combined = uv.audit(objects)
    assert not combined["ok"] and combined["overlaps"]
    summary = uv.pack_atlas(objects, resolution=1024, padding_px=6)
    report = check(uv.audit(objects, resolution=1024, padding_px=6))
    assert abs(summary["coverage"] - report["coverage"]) < 1e-6
    # Closed-form distortion agrees with the direct Jacobian/SVD oracle.
    surface = uv._Surface.read(objects[5])
    a, b, c = surface.uv[surface.loops].transpose(1, 0, 2)
    p, q, r = surface.xyz.transpose(1, 0, 2)
    jac = np.linalg.solve(np.stack((b - a, c - a), axis=1), np.stack((q - p, r - p), axis=1))
    singular = np.linalg.svd(jac, compute_uv=False)
    np.testing.assert_allclose(uv._distortion(surface), singular[:, 0] / singular[:, 1], atol=1e-7)
    assert not uv.audit(objects, resolution=1024, padding_px=7)["ok"]
    for obj in objects:
        footprint = uv.audit(obj, resolution=1024)["coverage"]
        density = math.sqrt(footprint / g.audit(obj)["area"]) * 1024
        assert abs(density - summary["texels_per_unit"]) < 0.05
    # Repacking without edits must not visibly move the charts.
    original = [coords(o) for o in objects]
    uv.pack_atlas(objects, resolution=1024, padding_px=6)
    for obj, saved in zip(objects, original):
        np.testing.assert_allclose(coords(obj), saved, atol=2e-6)
    rotated = uv.pack_atlas(objects, resolution=2048, padding_px=8, rotate=True)
    assert rotated["coverage"] >= summary["coverage"] - 1e-6
    check(uv.audit(objects, resolution=2048, padding_px=8))
    reject(uv.pack_atlas, [objects[0], objects[0]])
    reject(uv.pack_atlas, objects, resolution=16, padding_px=7)
    reject(uv.pack_atlas, objects, resolution=0)
    # Duplicated UVs on two distinct objects at different positions overlap.
    left = g.box("Left", (-1, 0, 0), (1, 1, 1))
    right = g.box("Right", (1, 0, 0), (1, 1, 1))
    hits = uv.audit([left, right])["overlaps"]
    assert len(hits) == 12 and all(a[0] != b[0] for a, b in hits)
    right.scale = (2, 2, 2)
    bpy.context.view_layer.update()
    uv.pack_atlas([left, right])
    ratio = uv.audit(right)["coverage"] / uv.audit(left)["coverage"]
    assert abs(ratio - 4) < 0.0001
    # Shared data block writes would move the other object's UVs as well.
    instance = bpy.data.objects.new("Linked", left.data)
    reject(uv.pack_atlas, [left])
    bpy.data.objects.remove(instance, do_unlink=True)


def errors():
    p, q = (0, 0, 0), (0, 0, 1)
    reject(g.box, "Bad", p, (1, 0, 1))
    reject(g.cylinder, "Bad", p, p, 1)
    reject(g.sweep, "Bad", [p, q, p], 1)
    reject(g.sweep, "Bad", [p, q], [0, 1])
    reject(g.sweep, "Bad", [p, q], 1, segments=2)
    reject(g.sweep, "Bad", [p, q], 1, up=q)
    reject(g.sweep, "Bad", [p, q], 1, twist=float("nan"))
    reject(g.ellipsoid, "Bad", p, (1, 1, float("inf")))
    reject(g.bushing, "Bad", p, q, 0.1, 0.1)
    points = [p, (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    faces = [(0, 1, 2), (0, 2, 3)]
    reject(g.build_mesh, "Bad", points, [(0, 1, 4)])
    reject(g.build_mesh, "Bad", points, [(0, 1, 0)])
    reject(g.build_mesh, "Bad", points, [(0, 1, 2)] * 2)
    reject(g.build_mesh, "Bad", points, faces, uv_faces=[[(0, 0)] * 3] * 2)
    uv_faces = [[points[i][:2] for i in f] for f in faces]
    flat = g.build_mesh("Sheet", points, faces, uv_faces=uv_faces)
    assert check(uv.audit(flat))["islands"] == 1
    check(g.audit(flat, closed=False))
    layer = flat.data.uv_layers.active.uv
    layer[0].vector = (-0.1, 0)
    assert uv.audit(flat)["out_of_bounds"]
    layer[0].vector = layer[1].vector
    assert uv.audit(flat)["degenerate"]
    valid = g.box("Valid", p, (1, 2, 3))
    saved = coords(valid)
    reject(uv.pack_atlas, [valid, flat])
    np.testing.assert_array_equal(saved, coords(valid))
    layer[0].vector = (1, 1)
    assert uv.audit(flat)["flipped"]
    flat.data.uv_layers.remove(flat.data.uv_layers.active)
    assert not uv.audit(flat)["ok"]
    crossed = g.build_mesh(
        "Crossed",
        [(-1, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0.2, -1), (0, 0.2, 1), (0, -0.2, 0)],
        [(0, 1, 2), (3, 4, 5)],
    )
    hit = g.audit(crossed, closed=False, connected=False, self_intersections=True)
    assert hit["intersection_examples"] and not hit["ok"]
    points = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
    faces = [(2, 1, 0), (0, 1, 3), (1, 2, 3), (2, 0, 3)]
    points += [(2 + x * 0.25, y * 0.25, z * 0.25) for x, y, z in points]
    inward = [tuple(i + 4 for i in reversed(f)) for f in faces]
    mixed = g.build_mesh("Mixed", points, faces + inward)
    result = g.audit(mixed, connected=False)
    assert not result["ok"] and result["signed_volume"] > 0
    separate = g.build_mesh("Two", points, faces + [f[::-1] for f in inward])
    check(g.audit(separate, connected=False))


def overlap_oracle():
    # Independently compare generic-position triangles to Blender's 2D test.
    rng = np.random.default_rng(781)
    triangles = rng.random((64, 3, 2))
    native = [[Vector(v) for v in row] for row in triangles]
    expected = {
        (a, b)
        for a, b in combinations(range(len(native)), 2)
        if intersect_tri_tri_2d(*native[a], *native[b])
    }
    found = {tuple(sorted(pair)) for pair in uv._intersections(triangles, max_hits=4096)}
    assert found == expected, (len(found), len(expected), found ^ expected)
    # A diagonal seam is allowed. A triangle in the interior is not.
    xy = np.array([[(0, 0), (1, 0), (0, 1)], [(0, 1), (1, 0), (1, 1)]], dtype=float)
    assert not uv._intersections(xy)
    assert len(uv._intersections(np.vstack([xy, xy[:1] * 0.2 + 0.1]))) == 1
    assert len(uv._intersections(np.repeat(xy[:1] * 1e-10, 2, axis=0))) == 1
    # Hierarchical path, odd node counts and collisions spanning distant leaves.
    lo = rng.random((2051, 2))
    hi = lo + rng.random(lo.shape) * 0.04
    actual = set()
    for left, right in uv._pairs(lo, hi, batch=1024):
        actual.update(tuple(sorted(pair)) for pair in zip(left, right))
    expected = set()
    for i in range(len(lo)):
        hits = np.all((lo[i] < hi) & (lo < hi[i]), axis=1)
        expected.update((i, j) for j in np.flatnonzero(hits) if i < j)
    assert actual == expected, (len(actual), len(expected))
    assert len(uv._intersections(np.repeat(xy[:1], 3000, axis=0))) == 16


def pose_checks():
    obj = g.box("Fold", (0, 0, 0), (1, 1, 1))
    obj.shape_key_add(name="Basis")
    key = obj.shape_key_add(name="Collapse")
    for v in key.data:
        v.co.z = 0
    key.value = 0.0
    key.keyframe_insert(data_path="value", frame=1)
    key.value = 1.0
    key.keyframe_insert(data_path="value", frame=5)
    scene = bpy.context.scene
    previous = scene.frame_current, scene.frame_subframe
    try:
        scene.frame_set(8, subframe=0.25)
        result = check(g.audit_poses(obj, [1, 3.0, 3.5]))
        assert 0 < result["volume_ratio_min"] < 0.5
        collapsed = g.audit_poses(obj, [1, 3, 5])
        assert not collapsed["ok"] and collapsed["failed"] == 1
        assert "Fold at 5" in collapsed["errors"][0]
        assert scene.frame_current == 8 and scene.frame_subframe == 0.25
        reject(g.audit_poses, obj, [])
        reject(g.audit_poses, obj, [math.nan])
    finally:
        scene.frame_set(previous[0], subframe=previous[1])


def grid_checks():
    y, x = np.mgrid[:6, :9]
    xyz = np.stack([x, y, np.zeros_like(x)], axis=2)
    seed = np.stack([x, y], axis=2).astype(float)
    np.testing.assert_allclose(uv.relax_grid(xyz, seed), seed, atol=1e-9)
    bent = seed.copy()
    bent[2:4, 3:7, 0] += 0.4
    original = bent.copy()
    output = uv.relax_grid(xyz, bent, rigidity=1.0)
    np.testing.assert_array_equal(original, bent)
    assert np.max(abs(output - seed)) < 0.1
    reject(uv.relax_grid, xyz, seed[:, ::-1])
    reject(uv.relax_grid, xyz, seed, iterations=0)
    reject(uv.relax_grid, xyz, seed, rigidity=1.1)
    reject(uv.relax_grid, xyz, seed[:-1])


def steep_strips():
    from blender_primitives.illustration import Draft

    # A thin bevel around two pointed tips. An unsplit straight strip gives
    # ~37:1 peak distortion, and relaxing across both tips folds the chart.
    outline = [(0, 0), (38, -24), (120, -30), (220, -14), (110, -4), (56, 17)]
    leaf = Draft().cushion("Leaf", outline, 0, 12, samples=4, bevel=0.17)
    # An off-axis loft, e.g. a hooked claw. No sharp corners to cut here.
    angles = np.arange(20) * math.tau / 20
    rings = []
    for t in np.linspace(0, 1, 22):
        x = 0.12 * math.sin(t * 3.1)
        r = 0.004 + 0.03 * math.sin(t * math.pi * 0.75)
        rings.append([(x + r * math.cos(a), 0.9 * r * math.sin(a), t * 0.12) for a in angles])
    claw = g.loft("Claw", rings)
    for obj, charts in [(leaf, 5), (claw, 3)]:
        check(g.audit(obj, self_intersections=True))
        report = check(uv.audit(obj, padding_px=4))
        assert report["islands"] == charts and report["stretch_max"] < 2.0, report
    settings = dict(resolution=4096, padding_px=4)
    uv.pack_atlas([leaf, claw], **settings)
    assert check(uv.audit([leaf, claw], **settings))["stretch_max"] < 2.0


def curved_plates():
    from blender_primitives.illustration import Draft

    # Badge draped over a sphere near the silhouette. Projected UVs give
    # >11x shear at the outer wall. Use both odd and even subdivision counts.
    shape = [
        (r * math.cos(i * math.pi / 5), r * math.sin(i * math.pi / 5)) for i, r in enumerate([40, 21] * 5)
    ]

    def depth(x, y):
        return -math.sqrt(116**2 - (x + 74) ** 2 - y**2)

    for cuts in (0, 2, 3):
        obj = Draft().applique("Badge", shape, depth, 4, samples=1, cuts=cuts)
        check(g.audit(obj, self_intersections=True))
        report = check(uv.audit(obj, padding_px=4))
        assert report["islands"] == 3 and report["stretch_max"] < 1.3, report
        s = uv._Surface.read(obj)
        walls = uv._read(obj.data.polygons, "loop_total")[s.faces] == 4
        assert uv._distortion(s)[walls].max() < 1.001
    # Shared AABBs and identical planes do not imply a collision. Real
    # crossings and exact contact must remain candidates after refinement.
    tri = np.array([(0, 0, 0), (2, 0, 0), (0, 2, 0)], dtype=float)
    assert g._triangles_separated(tri, tri + (1.1, 1.1, 0))
    assert not g._triangles_separated(tri, tri + (1, 1, 0))
    assert not g._triangles_separated(tri, tri + (0.2, 0.1, 0))


def benchmark():
    """Fixed workload, observed median times. No machine-specific pass threshold."""
    for segments, rings in ((128, 192), (256, 384)):
        durations = []
        for _ in range(3):
            start = time.perf_counter()
            item = g.ellipsoid("Benchmark", (0, 0, 0), (0.2, 0.1, 0.25), segments=segments, rings=rings)
            built = time.perf_counter()
            shape = check(g.audit(item))
            inspected = time.perf_counter()
            report = check(uv.audit(item, padding_px=4))
            end = time.perf_counter()
            assert shape["triangles"] == report["triangles"] == segments * (rings - 1) * 2
            durations.append([built - start, inspected - built, end - inspected])
            mesh = item.data
            bpy.data.objects.remove(item, do_unlink=True)
            bpy.data.meshes.remove(mesh)
        metrics = dict(
            zip(
                ("build_including_uv", "geometry_audit", "uv_audit"),
                np.round(1000 * np.median(durations, axis=0), 2).tolist(),
            )
        )
        print(
            "BENCH_GEOMETRY",
            json.dumps(
                {
                    "version": bpy.app.version_string,
                    "triangles": report["triangles"],
                    "repeat": 3,
                    "median_ms": metrics,
                }
            ),
            flush=True,
        )


def main():
    start = time.perf_counter()
    context = bpy.context
    state = (context.active_object, tuple(context.selected_objects), context.mode)
    objects = shapes()
    packing(objects)
    errors()
    overlap_oracle()
    pose_checks()
    grid_checks()
    steep_strips()
    curved_plates()
    assert state == (context.active_object, tuple(context.selected_objects), context.mode)
    print(f"geometry + UV tests passed in {time.perf_counter() - start:.3f}s")
    if "--" in sys.argv and "--benchmark" in sys.argv[sys.argv.index("--") + 1 :]:
        benchmark()


if __name__ == "__main__":
    main()
