"""Repeatable CPU benchmark, run in a disposable Blender background process."""

import argparse
import json
import sys
from math import sin
from pathlib import Path
from statistics import median
from time import perf_counter

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import animation, rig, skin


def run(n, k, frames):
    times = {}

    def timed(name, op, *args, **kwargs):
        t = perf_counter()
        result = op(*args, **kwargs)
        times[name] = (perf_counter() - t) * 1000
        return result

    # A fixed point cloud with non-repeating weights, avoiding idealized batches.
    rng = np.random.default_rng(42)
    data = bpy.data.meshes.new("Benchmark")
    data.vertices.add(n)
    points = (rng.random((n, 3)) - (0.5, 0.0, 0.5)) * (1.0, k, 1.0)
    data.vertices.foreach_set("co", points.astype("f").ravel())
    data.update()
    obj = bpy.data.objects.new("Benchmark", data)
    bpy.context.collection.objects.link(obj)
    specs = [
        rig.Bone(f"b{i}", (0, i, 0), (0, i + 1, 0), f"b{i - 1}" if i else None, connected=i > 0)
        for i in range(k)
    ]
    r = timed("armature", rig.armature, "Benchmark", specs)
    rows = timed("distance", skin.distance_weights, obj, r)
    timed("bind", skin.bind, obj, r, rows)
    del rows
    result = timed("skin_audit", skin.audit, obj, r)
    assert result["ok"]
    # A separate mesh avoids timing the replacement of old groups.
    clone_data = bpy.data.meshes.new("Auto")
    clone_data.vertices.add(n)
    clone_data.vertices.foreach_set("co", points.astype("f").ravel())
    clone_data.update()
    clone = bpy.data.objects.new("Auto", clone_data)
    bpy.context.collection.objects.link(clone)
    timed("auto_bind_including_distance", skin.bind, clone, r)
    assert skin.audit(clone, r)["ok"]
    bpy.data.objects.remove(clone, do_unlink=True)
    bpy.data.meshes.remove(clone_data)

    action = animation.clip(r, "Benchmark", keep=False)
    keys = [(i, (0.0, 0.08 * sin(0.03 * i), 0.0)) for i in range(frames)]
    t = perf_counter()
    for b in specs:
        animation.track(r, b.name, "rotation", keys)
    times["track"] = (perf_counter() - t) * 1000
    action_report = timed("animation_audit", animation.audit, r)
    assert action_report["ok"] and action_report["keys"] == 3 * k * frames
    t = perf_counter()
    for i in range(10):
        bpy.context.scene.frame_set(i)
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        assert len(evaluated.data.vertices) == n
    times["eval_10_frames"] = (perf_counter() - t) * 1000
    bones = r.data
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.objects.remove(r, do_unlink=True)
    bpy.data.meshes.remove(data)
    bpy.data.actions.remove(action)
    bpy.data.armatures.remove(bones)
    return times


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--vertices", type=int, default=20000)
    args.add_argument("--bones", type=int, default=32)
    args.add_argument("--frames", type=int, default=600)
    args.add_argument("--repeat", type=int, default=3)
    p = args.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    if min(vars(p).values()) < 1:
        args.error("all counts must be positive")
    runs = [run(p.vertices, p.bones, p.frames) for _ in range(p.repeat)]
    ms = {name: round(median(t[name] for t in runs), 3) for name in runs[0]}
    print("BENCH_RIG", json.dumps(dict(**vars(p), version=bpy.app.version_string, median_ms=ms)))


if __name__ == "__main__":
    main()
