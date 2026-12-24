"""Local fit invariants and optional reloaded Stride edit, in independent Blender."""

from argparse import ArgumentParser
from math import sin
from pathlib import Path
import sys

import bpy
from bpy_extras import anim_utils
from mathutils import Quaternion
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import animation, asset, live, reduction, rig
from tools import editable


def expect_error(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("accepted invalid clip or protected interval")


def points(action):
    c = anim_utils.action_get_channelbag_for_slot(action, action.slots[0]).fcurves
    return {
        (f.data_path, f.array_index): tuple((tuple(k.co), k.interpolation) for k in f.keyframe_points)
        for f in c
    }


def local():
    intervals = reduction.support(1, 40, [(3, 9), (13, 17), (25, 40)])
    assert intervals == [(1, 3), (9, 13), (17, 25), (40, 40)]
    expect_error(lambda: reduction.support(1, 10, [(4, 8), (7, 10)]))
    expect_error(lambda: reduction.support(1, 10, [(2, 11)]))
    with asset.build("Testing") as a:
        r = a.skeleton(
            [
                rig.Bone("root", (0, 0, 0), (0, 0, 1)),
                rig.Bone("tip", (0, 0, 1), (0, 0, 1.5), "root"),
                rig.Bone("knob", (0, 0, 2), (0.5, 0, 2)),
            ]
        )
        source = animation.clip(r, "Testing.source")
        ts = [1 + i * 0.5 for i in range(81)]
        animation.track(
            r, "root", "location", ((t, (t * 0.0002, 0.00002 * t * t, 0.003 * sin(t / 5))) for t in ts)
        )
        animation.track(r, "tip", "quaternion", ((t, Quaternion((1, 0, 0), 0.015 * t)) for t in ts))
        animation.track(r, "tip", "scale", ((t, (1, 1 + 0.03 * t, 1)) for t in ts))
        animation.track(r, "knob", "rotation", ((t, (t * 0.2, 0.01, t * 0.4)) for t in ts))
        # A single non-linear component protects the complete vector group.
        m = next(f for f in animation.curves(r) if f.data_path.endswith("scale"))
        m.keyframe_points[3].interpolation = "BEZIER"
        original = points(source)
        before = set(bpy.data.actions)
        for args in (
            dict(angle=0),
            dict(scale=float("inf")),
            dict(translation=-1),
            dict(bones=[]),
            dict(bones="missing"),
            dict(precision={"foo": 2}),
            dict(precision={"tip": 0.5}),
            dict(protect={"tip": [(15, 14)]}),
            dict(protect={"unknown": [(10, 15)]}),
        ):
            expect_error(lambda args=args: reduction.simplify(r, **args))
        assert before == set(bpy.data.actions)
        protected = {"tip": [(10.25, 14.5), (18, 21)]}
        for cubic in [True, False]:
            reduced, result = reduction.simplify(
                r, protect=protected, cubic=cubic, angle=0.001, precision={"root": 2}
            )
            assert points(source) == original and r.animation_data.action == source
            assert reduced.use_fake_user and result["after"] < 0.45 * result["before"], result
            assert bool(result["bezier_segments"]) == cubic
            data = points(reduced)
            for k, curve in data.items():
                if k[0].endswith("scale"):
                    assert curve == original[k]
                elif k[0].endswith("rotation_euler"):
                    assert len(curve) == 2 and curve[-1][0][1] == original[k][-1][0][1]
                else:
                    assert [v[0] for v in curve if 10 <= v[0][0] <= 14.5] == [
                        v[0] for v in original[k] if 10 <= v[0][0] <= 14.5
                    ]
            # Supersample stored handles, including protected times inside spans.
            deduced = anim_utils.action_get_channelbag_for_slot(reduced, reduced.slots[0])
            for original_fc in animation.curves(r):
                fc = deduced.fcurves.find(original_fc.data_path, index=original_fc.array_index)
                delta = [
                    abs(original_fc.evaluate(t) - fc.evaluate(t)) for t in np.linspace(10.25, 14.5, 201)
                ]
                tolerance = 2e-6 if fc.data_path.endswith("rotation_euler") else 1e-7
                assert max(delta) < tolerance, (fc.data_path, max(delta))
            bpy.data.actions.remove(reduced)
        limited, _ = reduction.simplify(r, bones="knob")
        for k, v in points(limited).items():
            if not k[0].endswith("rotation_euler"):
                assert v == original[k]
        bpy.data.actions.remove(limited)
        # Reject antipodal manual edits, without changing the source.
        q = r.pose.bones["tip"].path_from_id("rotation_quaternion")
        for fc in animation.curves(r):
            if fc.data_path == q:
                fc.keyframe_points[1].co.y *= -1
        expect_error(lambda: reduction.simplify(r))
        assert before == set(bpy.data.actions)
    print("PASS synchronized reduction, protected ancestors, quaternion safety and source isolation")


def check_edit(path):
    import json
    from examples import stride

    bpy.ops.wm.open_mainfile(filepath=str(path / "stride-edit.blend"), use_scripts=False)
    a = live.find("Stride")
    state = bpy.context.scene.frame_current, bpy.context.scene.frame_subframe
    report = editable.check(a)
    assert state == (bpy.context.scene.frame_current, bpy.context.scene.frame_subframe)
    assert a.rig.animation_data.action.name == editable.EDIT
    meta = json.loads((path / "stride-edit.json").read_text(encoding="utf8"))
    stride.select(a.rig, stride.FULL)
    full = animation.audit(a.rig)
    assert full["ok"] and full["keys"] == meta["reduction"]["before"]
    assert report["action"]["keys"] == meta["reduction"]["after"] < 0.7 * full["keys"]
    assert report["world"]["vertex_samples"] == 15350 * 239
    assert abs(report["world"]["max_position_error_m"] - meta["world"]["max_position_error_m"]) < 2e-6
    print("REDUCTION", json.dumps(report, allow_nan=False))
    print("PASS saved edit", report["action"]["keys"], "of", full["keys"])


if __name__ == "__main__":
    if not __debug__ or not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("use a clean background process with assertions")
    p = ArgumentParser()
    p.add_argument("--out", type=Path)
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    local()
    if args.out:
        check_edit(args.out.resolve())
