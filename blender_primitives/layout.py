"""Offline, inspectable SVG boundaries of actual active UVs, including seams and holes."""

from collections import defaultdict
from html import escape
from pathlib import Path
import numpy as np
from . import uv


def _paths(chart, size):
    # Every exposed edge belongs to one oriented cycle. Coincident vertices may
    # meet at a point; even-odd fill still represents their disjoint interiors.
    edges = defaultdict(list)
    for a, b in chart:
        edges[a].append(b)
    paths = []
    while edges:
        start = p = next(iter(edges))
        points = []
        while True:
            if p not in edges:
                raise ValueError("open UV boundary")
            points.append(f"{p[0] * size:.3f},{(1.0 - p[1]) * size:.3f}")
            q = edges[p].pop()
            if not edges[p]:
                del edges[p]
            p = q
            if p == start:
                break
        paths.append("M" + " ".join(points) + "Z")
    return "".join(paths)


def write_svg(collection, path, *, overwrite=False):
    """Color each island by its 95th percentile stretch; hover for the part and exact ratios."""
    path = Path(path)
    if path.suffix.lower() != ".svg":
        raise ValueError("expected .svg")
    size = collection.get("bp_resolution", 2048)
    objects = [o for o in collection.objects if o.type == "MESH"]
    if not objects:
        raise ValueError("missing meshes")
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">',
        "<title>" + escape(collection.name) + " · UV 1001</title>",
        "<style>path:hover{fill:#fff;stroke:#1c1628;stroke-width:1.5}</style>",
        '<rect width="100%" height="100%" fill="#17242c"/>',
        '<g fill-rule="evenodd" stroke="#192531" stroke-width=".33">',
    ]
    count = 0
    for obj in sorted(objects, key=lambda o: o.name):
        s = uv._Surface.read(obj)
        label = escape(obj.get("bp_part", obj.name))
        _, nxt, _ = uv._face_loops(obj.data)
        exposed = np.flatnonzero(s.seam[uv._read(obj.data.loops, "edge_index")])
        charts = defaultdict(list)
        for i in exposed:
            charts[s.island[i]].append((tuple(s.uv[i]), tuple(s.uv[nxt[i]])))
        distortion = uv._distortion(s)
        tri_chart = s.island[s.loops[:, 0]]
        for j in range(s.count):
            ratios = distortion[tri_chart == j]
            p95 = float(np.percentile(ratios, 95))
            fill = (
                "#65c3b2"
                if p95 <= 1.5
                else "#83abe0"
                if p95 <= 2.0
                else "#efb559"
                if p95 <= 3.0
                else "#ed7357"
            )
            shape = _paths(charts[j], size)
            if not shape:
                raise ValueError(f"island without boundary on {label}")
            lines.append(
                f'<path fill="{fill}" d="{shape}"><title>{label} · {j + 1}/{s.count} · '
                f"P95 {p95:.3f} · max {max(ratios):.3f}</title></path>"
            )
            count += 1
    lines.append("</g></svg>")
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("w" if overwrite else "x", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return count
