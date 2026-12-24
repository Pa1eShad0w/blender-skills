"""blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_drapery.py"""

from pathlib import Path
import sys

import bpy
from mathutils.bvhtree import BVHTree
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import asset, drapery, geometry, skin, uv
from examples import ink, sleepy, sleepy_hands, sleepy_scarf


def panels():
    row, col = np.mgrid[0:9, 0:13]
    xyz = np.stack((0.025 * col, 0.08 * np.sin(row / 3) + 0.016 * col, -0.025 * row), axis=2)
    size = 0.006 + 0.0005 * row[:, :1]
    curved = drapery.panel("Curved", xyz, size)
    projected = drapery.panel("Projected", xyz, size, relax=False)
    flat = drapery.panel("XY", np.stack((col, row, row * 0), axis=2), 0.1, axis=(0, 0, 1), edge=1)
    assert abs(geometry.audit(flat)["signed_volume"] - 9.6) < 1e-5
    for obj in (curved, projected, flat):
        report = geometry.audit(obj, self_intersections=True)
        assert report["ok"] and report["components"] == 1, report
        charts = uv.audit(obj, padding_px=4)
        assert charts["ok"] and charts["islands"] == 6, charts
        assert len(obj.data.vertices) == 2 * row.size
    assert uv.audit(curved)["stretch_max"] < uv.audit(projected)["stretch_max"]
    front, back = np.array([v.co[:] for v in curved.data.vertices]).reshape(2, *xyz.shape)
    np.testing.assert_allclose((front + back) / 2, xyz, atol=1e-7)
    np.testing.assert_allclose((back - front)[:, 0, 1], size[:, 0] * 0.4, atol=1e-7)
    np.testing.assert_allclose((back - front)[1:-1, 6, 1], size[1:-1, 0], atol=1e-7)
    count = len(bpy.data.objects), len(bpy.data.meshes)
    for grid, depth, opts in [
        (xyz[:1], 0.01, {}),
        (xyz, 0, {}),
        (xyz, -1, {}),
        (xyz, 0.01, {"edge": 0}),
        (xyz, 0.01, {"axis": (0, 0, 0)}),
        (xyz[::-1], 0.01, {}),
        (xyz, np.nan, {}),
    ]:
        try:
            drapery.panel("Bad", grid, depth, **opts)
        except ValueError:
            assert count == (len(bpy.data.objects), len(bpy.data.meshes))
        else:
            raise AssertionError("invalid panel was accepted")


def scarf():
    with asset.build("DrapeTest") as a:
        sleepy.skeleton(a, sleepy_hands.CLAWS)
        p = sleepy.Detail(a, ink.palette())
        with a.batch():
            sleepy_scarf.create(
                p,
                lambda obj: skin.chain_weights(obj, a.rig, ["scarf.0", "scarf.1", "scarf.2"], smooth=True),
            )
        for obj in a.meshes:
            obj.modifiers[0].use_deform_preserve_volume = False
        sleepy.animate(a)
        atlas = a.finish(resolution=4096)["atlas"]
        assert atlas["ok"] and atlas["stretch_max"] < 3, atlas
        frames = range(1, 74)
        checks = geometry.audit_poses(a.meshes, frames)
        assert checks["ok"], checks
        links = {k: k.split(".")[0] for k in a.parts if "." in k}
        links.update(pennant="mantle", scallop0="pennant", scallop1="pennant", scallop2="pennant")
        links["pennant.piping"] = "scallop2"
        for frame in frames:
            bpy.context.scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            trees = {tag: BVHTree.FromObject(obj, graph) for tag, obj in a.parts.items()}
            for tag, other in links.items():
                assert trees[tag].overlap(trees[other]), (frame, tag, other)
        print("DRAPERY", checks, "contact pairs", len(links), "max stretch", atlas["stretch_max"])


if __name__ == "__main__":
    if not __debug__ or not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Run in a fresh background Blender with assertions enabled")
    panels()
    scarf()
