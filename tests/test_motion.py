"""blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_motion.py"""

from math import cos, pi, sin
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import animation, motion, profiles, rig
from blender_primitives.rig import Bone


def move_object(r):
    for frame, position, angles in [
        (1, (0, 0, 0), (0, 0, 0)),
        (21, (0.085, -0.05, 0.025), (0.04, -0.09, 0.18)),
        (41, (-0.04, 0.07, -0.02), (-0.07, 0.045, -0.10)),
        (61, (0, 0, 0), (0, 0, 0)),
    ]:
        r.location = position
        r.rotation_euler = angles
        r.keyframe_insert(data_path="location", frame=frame)
        r.keyframe_insert(data_path="rotation_euler", frame=frame)


def reject(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError(f"{fn.__name__} should reject these inputs")


def moving_mechanism():
    pivots = [
        profiles.Pivot("base", (1, 0, 0.5), (0, 0, 1)),
        profiles.Pivot("elbow", (2, 0, 1), (0, -1, 0), "base", (-1.0, 1.0)),
    ]
    r = rig.armature("Crane", [p.spec() for p in pivots])
    animation.clip(r, "Crane travel")
    move_object(r)
    for p in pivots:
        motion.beats(r, p.name, [(1, (0, 0, 0)), (61, (0, 0.6, 0))], space="LOCAL")
    scene = bpy.context.scene
    scene.frame_set(19, subframe=0.25)
    report = motion.inspect_mechanism(r, pivots, [1, 11.25, 20, 21.5, 36, 52, 61])
    assert report["ok"] and report["samples"] == 7, report
    assert (scene.frame_current, scene.frame_subframe) == (19, 0.25)
    print("PASS moving mechanism", report["max_error"])
    animation.key(r, "base", 30, location=(0.02, 0.0, 0.0))
    report = motion.inspect_mechanism(r, pivots, [30])
    assert not report["ok"] and report["max_error"]["origin"] > 0.019


def planted_foot():
    hip, knee, ankle, toe = (0, 0, 1.10), (0, -0.23, 0.56), (0.02, 0.015, 0.06), (0.02, -0.19, 0)
    r = rig.armature(
        "Step",
        [
            Bone("pelvis", (0, 0, 1), (0, 0, 1.2)),
            Bone("thigh", hip, knee, "pelvis", roll=0.57),
            Bone("shin", knee, ankle, "thigh", connected=True, roll=-0.31),
            Bone("foot", ankle, toe, "shin", connected=True, roll=0.16),
        ],
    )
    animation.clip(r, "Walk")
    move_object(r)
    for frame, x in [(1, 0.0), (20, 0.07), (40, -0.08), (61, 0.0)]:
        animation.key(r, "pelvis", frame, location=(x, -0.4 * x, 0.2 * x), rotation=(x, -2 * x, x))
    scene = bpy.context.scene
    scene.frame_set(13, subframe=0.5)
    times = [1 + i * 0.5 for i in range(121)]
    samples = [(t, ankle, (0.03 * sin(t * 0.08), -1.0, 0.4)) for t in times]
    result = motion.two_bone_ik(r, "shin", samples, effector="foot")
    assert not result["clamped"] and result["samples"] == 121, result
    assert (scene.frame_current, scene.frame_subframe) == (13, 0.5)
    poses = animation.sample(r, times)
    foot0 = poses[1]["foot"]
    drift = max((pose["foot"].translation - Vector(ankle)).length for pose in poses.values())
    error = max(abs(x) for p in poses.values() for row in (p["foot"] - foot0) for x in row)
    planted = animation.contact(r, "foot", times, tolerance=3e-6)
    assert drift < 3e-6 and error < 3e-6 and planted["ok"], (drift, error, planted)
    assert all(p["shin"].translation.y < -0.10 for p in poses.values())
    assert animation.audit(r)["ok"]
    for name in ("thigh", "shin", "foot"):
        qs = [p[name].to_quaternion() for p in poses.values()]
        assert min(abs(a.dot(b)) for a, b in zip(qs, qs[1:])) > 0.999
    print("PASS planted ankle:", drift, "foot matrix:", error, "sole:", planted)
    reject(motion.two_bone_ik, r, "shin", samples, effector="foot")
    new = [(*key, Quaternion((0, 0, 1), 0.004 * key[0])) for key in samples]
    motion.two_bone_ik(r, "shin", new, effector="foot", replace=True)
    for t, p in animation.sample(r, times, bones="foot").items():
        q = Quaternion((0, 0, 1), 0.004 * t)
        assert abs(p["foot"].to_quaternion().dot(q)) > 0.999999


def arm(a=1.0, b=1.0):
    r = rig.armature(
        "Robot",
        [
            Bone("upper", (0, 0, 0), (a, 0, 0), roll=0.61),
            Bone("lower", (a, 0, 0), (a + b, 0, 0), "upper", connected=True, roll=-0.33),
        ],
    )
    animation.clip(r, "Reach")
    return r


def straight_and_folded():
    r = arm()
    # Pass both straight and antiparallel to the rest axis. A collinear pole
    # for several keys should not cause a sudden wrist roll.
    rows = []
    for i in range(121):
        axis = Vector((cos(pi * i / 60), sin(pi * i / 60), 0))
        distance = 2.0 - 0.25 * sin(pi * i / 60) ** 2
        pole = axis if 58 <= i <= 62 else (0, 0, 1)
        rows.append((i, distance * axis, pole))
    report = motion.two_bone_ik(r, "lower", rows)
    assert not report["clamped"] and set(report["pole_fallback"]) == set(range(58, 63)), report
    actual = animation.trajectory(r, "lower", range(121))
    distance = max((pos - point).length for pos, (_, point, _) in zip(actual, rows))
    assert distance < 4e-6, distance
    curves = animation.curves(r)
    assert len(curves) == 8 and all(len(f.keyframe_points) == 121 for f in curves)
    minimum = 1.0
    for i in (0, 4):
        qs = [Quaternion(tuple(f.evaluate(t) for f in curves[i : i + 4])) for t in range(121)]
        minimum = min(minimum, *(a.dot(b) for a, b in zip(qs, qs[1:])))
    assert minimum > 0.999, minimum
    print("PASS straight reach:", distance, "minimum adjacent quaternion dot:", minimum)
    rows = [(1, (1, 0, 0), None), (2, (0, 0, 0), None), (3, (2, 0, 0), None)]
    motion.two_bone_ik(r, "lower", rows, replace=True)
    for pos, (_, goal, _) in zip(animation.trajectory(r, "lower", [1, 2, 3]), rows):
        assert (pos - Vector(goal)).length < 2e-6


def unreachable():
    for a, b in ((0.4, 0.8), (0.8, 0.4)):
        r = arm(a, b)
        paths = [(1, (0.8, 0, 0), None), (2, (0, 0.03, 0), None), (3, (0, 0, 2.0), None)]
        reject(motion.two_bone_ik, r, "lower", paths, reach="ERROR")
        assert not animation.curves(r)
        result = motion.two_bone_ik(r, "lower", paths)
        assert tuple(result["clamped"]) == (2, 3) and abs(result["max_reach_error"] - 0.8) < 2e-6
        for p, goal in zip(
            animation.trajectory(r, "lower", (1, 2, 3)), [(0.8, 0, 0), (0, 0.4, 0), (0, 0, 1.2)]
        ):
            assert (p - Vector(goal)).length < 3e-6, p
    print("PASS projected inner and outer reach", result)


def pole_crossing():
    r = arm()
    r.scale = (2.0, 2.0, 2.0)
    rows = [
        (i + 1, (distance, 0, 0), (0, 0, pole))
        for i, (distance, pole) in enumerate(
            [(3.996, 1.0), (3.999, 1.0), (4.0, 0.0), (3.999, -1.0), (3.996, -1.0)]
        )
    ]
    result = motion.two_bone_ik(r, "lower", rows, reach="ERROR")
    assert result["pole_fallback"] == (3.0,) and not result["clamped"]
    poses = animation.sample(r, range(1, 6))
    assert poses[1]["lower"].translation.z > 0.08 and poses[5]["lower"].translation.z < -0.08
    for bone in ("upper", "lower"):
        qs = [p[bone].to_quaternion() for p in poses.values()]
        assert min(abs(a.dot(b)) for a, b in zip(qs, qs[1:])) > 0.999
    goal = (1.0, 2.0, 3.0)
    motion.two_bone_ik(r, "lower", [(1, (0.0, 0.0, 0.0), goal)], replace=True)
    pose = animation.sample(r, [1])[1]
    assert (pose["lower"].translation - 2 * Vector(goal).normalized()).length < 2e-6
    assert animation.trajectory(r, "lower", [1])[0].length < 3e-6
    print("PASS pole reversal through full extension and scaled fold")


def preflight():
    keys = [(1, (1, 0, 0), (0, 0, 1))]
    r = arm()
    reject(motion.two_bone_ik, r, "upper", keys)
    reject(motion.two_bone_ik, r, "lower", keys * 2)
    reject(motion.two_bone_ik, r, "lower", keys + [(1.005, (0, 1, 0), None)])
    reject(motion.two_bone_ik, r, "lower", keys + [(2, (0, 1, 0), (0, float("nan"), 1))])
    reject(motion.beats, r, "lower", [(1, (0, 0, 0)), (1.005, (0, 0.3, 0))])
    assert not animation.curves(r)
    animation.key(r, "lower", 1, rotation=(0, 0, 0))
    reject(motion.beats, r, "lower", [(0, (0, 0, 0)), (0.995, (0, 0.3, 0))], space="LOCAL")
    assert animation.audit(r)["keys"] == 3
    reject(motion.two_bone_ik, r, "lower", keys)
    assert len(animation.curves(r)) == 3
    assert r.pose.bones["upper"].rotation_mode == "XYZ"
    r = arm()
    r.scale = (1.0, 2.0, 1.0)
    reject(motion.two_bone_ik, r, "lower", keys)
    r.scale = (1.0, 1.0, 1.0)
    rig.hinge(r, "lower")
    reject(motion.two_bone_ik, r, "lower", keys)
    assert not animation.curves(r)
    print("PASS bad data and channel conflicts")


if __name__ == "__main__":
    moving_mechanism()
    planted_foot()
    straight_and_folded()
    unreachable()
    pole_crossing()
    preflight()
    print("PASS motion", bpy.app.version_string)
