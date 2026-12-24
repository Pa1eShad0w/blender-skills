"""From a measured front view to 3D. No camera dependency or background planes.

A drafting frame maps (u, v, depth) into world space. Increasing v goes down;
positive depth recedes from the viewer. Thickness and cross sections are explicit.
"""

from dataclasses import dataclass
from math import cos, sin, tau, isfinite
import numpy as np
import bmesh
from mathutils.bvhtree import BVHTree
from mathutils import Matrix, Vector

from . import geometry, drawing, uv


def _applique_uv(obj):
    """Unroll the extruded walls and relax the two curved face charts."""
    mesh = obj.data
    surface = uv._Surface.read(obj)
    # drawing.plate triangulates both caps and keeps its side walls as
    # quads. Grid subdivision preserves that distinction and the U seam.
    wall = uv._read(mesh.polygons, "loop_total")[surface.faces] == 4
    sides = surface.loops[wall]
    positions = surface.xyz[wall]
    # U is already the accumulated perimeter in the XZ plane. Recover its
    # metric scale from projected edge lengths, then V is exactly -Y even
    # where the support curves sharply away from the drawing plane.
    projected = positions[:, :, [0, 2]]
    length = np.linalg.norm(projected[:, 1:] - projected[:, :1], axis=2).sum()
    u = surface.uv[sides, 0]
    scale = length / np.abs(u[:, 1:] - u[:, :1]).sum()
    surface.uv *= scale
    surface.uv[sides, 1] = -positions[:, :, 1]
    labels = surface.island[surface.loops[:, 0]]
    vertices = uv._read(mesh.loops, "vertex_index")
    for label in np.unique(labels[~wall]):
        mask = labels == label
        loops = surface.loops[mask]
        xyz = surface.xyz[mask]
        before = uv._triangle_stretch(xyz, surface.uv[loops])
        if before.max() < 1.5:
            continue
        _, first, ids = np.unique(vertices[loops], return_index=True, return_inverse=True)
        ids = ids.reshape(loops.shape)
        seed = surface.uv[loops.ravel()[first]]
        points = xyz.reshape(-1, 3)[first]
        try:
            fit = uv._relax_triangles(points, seed, ids, 64, 0.2)[ids]
        except ValueError:
            continue
        after = uv._triangle_stretch(xyz, fit)
        if after.max() < before.max() and after.mean() < before.mean() and not uv._intersections(fit, 1):
            surface.uv[loops] = fit
    uv._pack([surface], 2048, 4, False, seams=True)


def spline(knots, samples=4, *, closed=False, tension=0.25):
    """Uniform cardinal spline through any number of vector-valued keys."""
    points = np.asarray(knots, dtype=float)
    if points.ndim != 2 or len(points) < (3 if closed else 2) or not np.isfinite(points).all():
        raise ValueError("finite knots required")
    if not 0 <= tension <= 1 or not isinstance(samples, int) or samples < 1:
        raise ValueError("invalid tension or sampling")
    n = len(points) if closed else len(points) - 1

    def shifted(offset):
        indices = np.arange(n) + offset
        return points[indices % len(points) if closed else np.clip(indices, 0, len(points) - 1)]

    a, b, c, d = map(shifted, (-1, 0, 1, 2))
    m, k = (c - a) * 0.5 * (1 - tension), (d - b) * 0.5 * (1 - tension)
    t = np.arange(samples)[None, :, None] / samples
    curve = b[:, None] + t * (
        m[:, None] + t * ((3 * (c - b) - 2 * m - k)[:, None] + t * (2 * (b - c) + m + k)[:, None])
    )
    flat = curve.reshape(-1, points.shape[1])
    return flat if closed else np.vstack((flat, points[-1]))


@dataclass(frozen=True)
class Draft:
    origin: tuple = (0, 0)
    scale: float = 0.001

    def __post_init__(self):
        if (
            not 0 < self.scale < float("inf")
            or len(self.origin) != 2
            or not all(map(isfinite, self.origin))
        ):
            raise ValueError("expected a finite 2D origin and positive scale")

    def point(self, u, v, depth=0):
        return ((u - self.origin[0]) * self.scale, depth * self.scale, (self.origin[1] - v) * self.scale)

    def inverse(self, point):
        x, y, z = point
        return (x / self.scale + self.origin[0], self.origin[1] - z / self.scale, y / self.scale)

    def project(self, obj, *, side="FRONT", lift=0.0, transform=None):
        """Return a reusable depth(u,v) sampler over a snapshot of the base cage.

        Local coordinates by default. Pass transform=obj.matrix_world.copy()
        for a positioned object. Positive lift is outwards along the view axis
        on both sides and uses drawing units. Misses are explicit errors.
        """
        if side not in {"FRONT", "BACK"} or not isfinite(lift):
            raise ValueError("expected FRONT or BACK and a finite lift")
        mesh = obj.data
        if not mesh.polygons:
            raise ValueError("cannot project onto an empty mesh")
        vertices = [v.co.copy() if transform is None else transform @ v.co for v in mesh.vertices]
        triangles = [tuple(f.vertices) for f in mesh.loop_triangles]
        tree = BVHTree.FromPolygons(vertices, triangles, all_triangles=True)
        sign = -1 if side == "FRONT" else 1
        y = max(sign * v.y for v in vertices) * sign + sign * max(0.001, self.scale)
        ray = (0.0, -sign, 0.0)
        label = obj.name

        def depth(u, v):
            if not isfinite(u) or not isfinite(v):
                raise ValueError("projection requires finite drawing coordinates")
            x, _, z = self.point(u, v)
            point = tree.ray_cast((x, y, z), ray)[0]
            if point is None:
                raise ValueError(f"{label}: {side} projection missed ({u:.2f}, {v:.2f})")
            return point.y / self.scale + lift * sign

        return depth

    def mount(self, depth, u, v, *, radius=1.0):
        """Tangent frame for rigid fittings. Local X goes right, Z goes up.

        'depth' is a depth(u,v) sampler. The local negative Y axis faces
        the front. Radius is the centered finite-difference step in draft
        units. Large values smooth the frame over several mesh faces.
        """
        if not isfinite(radius) or radius <= 0:
            raise ValueError("mount radius must be positive and finite")
        center = self.point(u, v, depth(u, v))
        dx = (depth(u + radius, v) - depth(u - radius, v)) / (2 * radius)
        dv = (depth(u, v + radius) - depth(u, v - radius)) / (2 * radius)
        if not all(map(isfinite, (*center, dx, dv))):
            raise ValueError("expected finite mounting coordinates")
        right = Vector((1, dx, 0)).normalized()
        back = Vector((-dx, 1, dv)).normalized()
        frame = Matrix((right, back, right.cross(back))).transposed().to_4x4()
        frame.translation = center
        return frame

    def line(
        self, name, knots, depth, *, samples=4, tension=0.36, segments=8, flatten=0.55, collection=None
    ):
        """Project each sampled (u,v,width) along a curve. Width is the full diameter."""
        points = spline(knots, samples, tension=tension)
        if points.shape[1] != 3 or min(k[2] for k in knots) <= 0:
            raise ValueError("expected (u, v, positive width) knots")
        lo = min(k[2] for k in knots)
        keys = [(u, v, depth(u, v) if callable(depth) else depth, max(lo, w)) for u, v, w in points]
        return self.brush(name, keys, samples=1, segments=segments, flatten=flatten, collection=collection)

    def shell(
        self, name, levels, *, segments=32, samples=1, tension=0.35, front_chart=False, collection=None
    ):
        """Horizontal elliptical sections (u,v,depth,rx,rd[,slope]) in top-down order.

        Slope changes the height across the width as dv/du. Avoid crossing rings.
        """
        if samples > 1:
            levels = spline(levels, samples, tension=tension)
        rings = []
        for u, v, d, rx, rd, *slope in reversed(levels):
            if rx <= 0 or rd <= 0 or len(slope) > 1:
                raise ValueError("invalid shell section")
            tilt = slope[0] if slope else 0.0
            rings.append(
                [
                    self.point(
                        u + rx * cos(tau * i / segments),
                        v + tilt * rx * cos(tau * i / segments),
                        d + rd * sin(tau * i / segments),
                    )
                    for i in range(segments)
                ]
            )
        return geometry.loft(name, rings, front_chart=front_chart, collection=collection)

    def cushion(
        self, name, contour, depth, thickness, *, bevel=0.12, samples=3, tension=0.35, collection=None
    ):
        """Rounded silhouette relief. Depth is the center plane, thickness is total."""
        if not 0 < thickness or not 0 <= bevel < 0.5:
            raise ValueError("positive thickness and bevel in [0,.5) required")
        xy = spline(contour, samples, closed=True, tension=tension)
        if xy.shape[1] != 2:
            raise ValueError("expected a simple 2D outline")
        if (xy[:, 0] * np.roll(xy[:, 1], -1) - xy[:, 1] * np.roll(xy[:, 0], -1)).sum() > 0:
            xy = xy[::-1]
        center = (xy.min(axis=0) + xy.max(axis=0)) * 0.5
        profile = [
            (0.50, 1.0),
            (0.45, 0.35),
            (0.29, 0.03),
            (0.0, 0.0),
            (-0.29, 0.03),
            (-0.45, 0.35),
            (-0.50, 1.0),
        ]
        if bevel == 0:
            profile = [(0.5, 0.0), (-0.5, 0.0)]
        rings = [
            [self.point(x, y, depth + thickness * z) for x, y in center + (xy - center) * (1 - bevel * k)]
            for z, k in profile
        ]
        return geometry.loft(name, rings, collection=collection)

    def applique(
        self, name, contour, depth_fn, thickness, *, samples=3, tension=0.35, cuts=3, collection=None
    ):
        """Match a curved support. Identical cap triangulation prevents crossing thin sheets."""
        xy = spline(contour, samples, closed=True, tension=tension)
        if not isinstance(cuts, int) or not 0 <= cuts <= 64:
            raise ValueError("cuts must be an integer in [0,64]")
        obj = drawing.plate(
            name,
            [(x * self.scale, -y * self.scale) for x, y in xy],
            thickness * self.scale,
            center=self.point(0, 0),
            collection=collection,
        )
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            if cuts:
                bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=cuts, use_grid_fill=True)
            for v in bm.verts:
                x, y, d = self.inverse(v.co)
                depth = depth_fn(x, y)
                if not isfinite(depth):
                    raise ValueError("non-finite surface depth")
                v.co.y += depth * self.scale
            bm.to_mesh(obj.data)
            obj.data.update()
            _applique_uv(obj)
        except BaseException:
            import bpy

            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)
            raise
        finally:
            bm.free()
        return obj

    def brush(
        self, name, keys, *, samples=4, segments=10, flatten=0.75, tension=0.36, twist=0.0, collection=None
    ):
        """A tapered 3D brush with (u,v,depth,full width) per knot."""
        path = spline(keys, samples, tension=tension)
        u, v, d, w = path.T
        tangent = np.array([u[1] - u[0], v[1] - v[0]])
        up = (tangent[1], 0.0, tangent[0]) if np.linalg.norm(tangent) > 1e-8 else (1, 0, 0)
        if min(row[3] for row in keys) <= 0 or flatten <= 0:
            raise ValueError("brush width and flatten must be positive")
        # Reduce tiny overshoots near tapered ends, without silently accepting zero widths.
        w = np.maximum(w, min(row[3] for row in keys)) * self.scale / 2
        return geometry.sweep(
            name,
            [self.point(*p) for p in zip(u, v, d)],
            np.column_stack([w, w * flatten]),
            segments=segments,
            up=up,
            twist=twist,
            collection=collection,
        )
