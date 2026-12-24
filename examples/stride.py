"""Two travelling performances for Piper. Z up, forward -Y, distances in metres."""

from math import cos, pi, radians, sin

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

from blender_primitives import animation, motion, profiles, rig, skin
from . import piper
from .common import Parts


COUNT, CUT, FPS = 120, 57, 24
START = 0.80
VIEWS = ((0.0, 0.0, 1.065), 2.72, (6.3, -6.0, 2.23))
FULL, WALK, SKIP, ORIGINAL = "Piper.Stride", "Piper.Quickstep", "Piper.Skip", "Piper.Greeting"
FRAMES = range(1, COUNT + 1)
TIMES = tuple(1 + 0.5 * i for i in range(2 * COUNT - 1))

# Take-off and touchdown frames, landing station, clearance, peak toe pitch.
# Between intervals the entire contact patch stays in the same world transform.
STEPS = {
    ".L": (
        (7, 17, 0.30, 0.052, 14),
        (31, 41, 0.90, 0.070, 18),
        (67, 75, 1.28, 0.156, -10),
        (91, 101, 1.60, 0.061, 13),
    ),
    ".R": (
        (19, 29, 0.60, 0.068, 17),
        (43, 53, 0.90, 0.051, 12),
        (67, 76, 1.12, 0.163, 22),
        (79, 89, 1.60, 0.076, 17),
    ),
}


def _curve(t, keys):
    """Monotone cubic timing through (frame, value) beats, with quiet holds."""
    if t <= keys[0][0]:
        return keys[0][1]

    def slope(i):
        if not 0 < i < len(keys) - 1:
            return 0.0
        a, b, c = keys[i - 1 : i + 2]
        u = (b[1] - a[1]) / (b[0] - a[0])
        v = (c[1] - b[1]) / (c[0] - b[0])
        return 2.0 * u * v / (u + v) if u * v > 0.0 else 0.0

    for i, ((a, x), (b, y)) in enumerate(zip(keys, keys[1:])):
        if t <= b:
            s = (t - a) / (b - a)
            return (
                x
                + s * s * (3 - 2 * s) * (y - x)
                + s * (1 - s) * (b - a) * ((1 - s) * slope(i) - s * slope(i + 1))
            )
    return keys[-1][1]


def _wave(t):
    return _curve(
        t,
        [
            (1, 0),
            (7, 0),
            (17, 1),
            (29, -1),
            (41, 1),
            (53, -0.38),
            (57, 0),
            (64, -0.4),
            (74, 1),
            (89, -1),
            (101, 0.38),
            (110, 0),
        ],
    )


def _bob(t):
    return _curve(
        t,
        [
            (1, -0.015),
            (6, -0.045),
            (12, -0.022),
            (18, -0.050),
            (24, -0.021),
            (30, -0.052),
            (36, -0.021),
            (42, -0.050),
            (48, -0.024),
            (54, -0.041),
            (57, -0.023),
            (60, -0.013),
            (64, -0.099),
            (66, -0.068),
            (67, -0.025),
            (71, 0.111),
            (75, -0.028),
            (77, -0.088),
            (83, -0.024),
            (90, -0.055),
            (96, -0.023),
            (102, -0.049),
            (108, -0.012),
            (115, -0.028),
            (120, -0.019),
        ],
    )


def _travel(t):
    return _curve(
        t,
        [
            (1, 0.0),
            (6, 0.0),
            (12, 0.045),
            (18, 0.158),
            (30, 0.450),
            (42, 0.742),
            (49, 0.860),
            (55, 0.90),
            (60, 0.90),
            (65, 0.921),
            (67, 0.953),
            (75, 1.183),
            (79, 1.245),
            (90, 1.438),
            (97, 1.558),
            (103, 1.60),
        ],
    )


def _shift(t):
    return _curve(
        t,
        [
            (1, 0.0),
            (11, -0.053),
            (24, 0.055),
            (36, -0.055),
            (48, 0.052),
            (55, 0.007),
            (60, -0.016),
            (65, -0.008),
            (73, 0.029),
            (82, 0.050),
            (96, -0.055),
            (105, 0.021),
            (115, 0.010),
            (120, 0.013),
        ],
    )


def _launch(t):
    return _curve(t, [(1, 0.0), (59, 0.0), (64, -1.0), (70, 1.0), (77, -0.73), (83, 0.12), (88, 0.0)])


def _look(t):
    return _curve(
        t,
        [
            (1, 0.05),
            (8, 0.0),
            (44, 0.0),
            (54, 0.45),
            (60, 0.98),
            (65, 0.72),
            (74, 1.0),
            (92, 0.83),
            (104, 1.0),
            (114, 0.96),
            (120, 1.0),
        ],
    )


def _foot(t, sign, side, rest, soles):
    station, lift, pitch, width = 0.0, 0.0, 0.0, 0.131
    for start, end, goal, height, angle in STEPS[side]:
        if t <= start:
            break
        if t >= end:
            station = goal
            continue
        u = (t - start) / (end - start)
        station += (goal - station) * u * u * (3.0 - 2.0 * u)
        arc = sin(pi * u)
        if start == 67:
            lift, pitch = height * 4 * u * (1 - u), angle * arc
            width += 0.052 * arc
        else:
            lift = height * arc
            pitch = angle * arc * cos(pi * (u - 0.09))
            width += 0.013 * arc
        break
    rotation = Quaternion((0, 0, 1), radians(4.5 * sign)) @ Quaternion((1, 0, 0), radians(pitch))
    height = lift - min((rotation @ v).z for v in soles)
    ankle = (sign * width, START - station, height)
    pole = (sign * 0.139, START - _travel(t) - 1.1, 0.47)
    return t, ankle, pole, rotation @ rest


def _skeleton(a, materials):
    g = piper.guides()
    bones = profiles.biped(g)
    for sign, side in piper.SIDES:
        bones.extend(
            [
                rig.Bone("blink" + side, (sign * 0.124, -0.24, 1.56), (sign * 0.124, -0.18, 1.56), "head"),
                rig.Bone("lock" + side, (sign * 0.275, 0.04, 1.665), (sign * 0.39, -0.085, 1.35), "head"),
            ]
        )
    bones.extend(
        [
            rig.Bone("cap", (0.0, 0.0, 1.79), (0.0, 0.0, 2.06), "head"),
            rig.Bone("plume", (0.237, -0.24, 1.88), (0.418, -0.19, 2.08), "cap"),
            rig.Bone("streamer", (-0.17, 0.08, 1.29), (-0.60, 0.19, 1.19), "chest"),
            rig.Bone("hem", (0.0, 0.0, 0.66), (0.0, 0.15, 0.66), "hips"),
        ]
    )
    r = a.skeleton(bones)
    rolls = {side: rig.twist(r, "forearm" + side, count=3) for _, side in piper.SIDES}
    p = Parts(a, materials)
    with a.batch():
        piper.uniform(p, g, r)
        piper.arms(p, g, r, rolls)
        piper.face(p)
        piper.cap(p)
    inv = r.matrix_world.inverted()

    def attach(tag, bone, weight=None):
        obj = a.parts[tag]
        if weight is None:
            skin.bind(obj, r, bone, parent_inverse=inv)
            return
        groups = [g.name for g in obj.vertex_groups]
        rows = []
        for vertex in obj.data.vertices:
            fraction = min(1.0, max(0.0, weight(vertex.co)))
            row = {groups[g.group]: g.weight * (1 - fraction) for g in vertex.groups}
            row[bone] = fraction
            rows.append(row)
        skin.bind(obj, r, rows, parent_inverse=inv)

    for tag in ("cap", "band", "hat.piping", "button", "hat.medal", "hat.enamel", "compass"):
        attach(tag, "cap")
    for i in range(3):
        attach(f"feather{i}", "plume")
    for _, side in piper.SIDES:
        attach("flare" + side, "lock" + side, lambda v: (1.66 - v.z) / 0.21)
    for name in ("scarf.tail", "scarf.ribbon"):
        attach(name, "streamer", lambda v: (-v.x - 0.12) / 0.145)
    for tag in ("lining", "piping", "coat", "seam.L", "seam.R"):
        attach(tag, "hem", lambda v: (0.916 - v.z) / 0.20)
    for obj in a.meshes:
        for mod in obj.modifiers:
            if mod.type == "ARMATURE":
                mod.use_deform_preserve_volume = False
    piper.animate(r)
    return r


def _act(r):
    animation.clip(r, FULL)
    for p in r.pose.bones:
        p.matrix_basis = Matrix.Identity(4)

    def track(name, prop, fn):
        animation.track(r, name, prop, [(t, fn(t)) for t in FRAMES])

    def turn(name, fn):
        track(name, "rotation", lambda t: motion.rest_delta(r, name, tuple(map(radians, fn(t)))))

    inv = r.data.bones["root"].matrix_local.to_3x3().inverted()
    track("root", "location", lambda t: inv @ Vector((_shift(t), START - _travel(t), _bob(t))))
    turn("hips", lambda t: (1.1 * _wave(t), -42 * _shift(t), -4.8 * _wave(t)))
    turn("spine", lambda t: (2.0 - 3 * _launch(t), 15 * _shift(t), 2.5 * _wave(t) + 2 * _look(t)))
    turn("chest", lambda t: (1.0 - 3 * _launch(t), 51 * _shift(t), 7.8 * _wave(t) + 6 * _look(t)))
    turn(
        "head",
        lambda t: (
            -1.0 - 2 * _wave(t - 2) - 4 * _launch(t - 1),
            -3.1 * _wave(t - 2) - 6 * _look(t) + 5 * _launch(t - 3),
            4.0 - 4.6 * _wave(t) + 21 * _look(t + 3),
        ),
    )
    for sign, side in piper.SIDES:
        blink = [
            (1, 1.0),
            (5, 1.0),
            (7, 0.085),
            (8, 0.085),
            (11, 1.0),
            (44, 1.0),
            (46, 0.08),
            (49, 1.0),
            (61, 1.0),
            (64, 0.065),
            (66, 0.065),
            (69, 1.0),
            (101, 1.0),
            (103, 0.095),
            (106, 1.0),
        ]
        track("blink" + side, "scale", lambda t, blink=blink: (1.0, 1.0, _curve(t, blink)))
        turn(
            "lock" + side,
            lambda t, sign=sign: (
                -4 * _wave(t - 3) + 9 * _launch(t - 3),
                -sign * (2 + 6 * _launch(t - 2)),
                3 * _wave(t - 4),
            ),
        )

    def lag(t):
        return 94 * (_bob(t - 3) - _bob(t))

    turn("cap", lambda t: (0.62 * lag(t), 2.3 * (_wave(t - 3) - _wave(t)), 3 * (_look(t - 3) - _look(t))))
    turn("plume", lambda t: (lag(t - 1), -1.4 * lag(t - 2), 5 * _wave(t - 1)))
    turn("streamer", lambda t: (6 * _wave(t - 3), 1.1 * lag(t - 2), -15 + 6 * _wave(t - 4)))
    local = r.data.bones["streamer"].matrix_local.to_3x3().inverted()
    track("streamer", "location", lambda t: local @ Vector((0.0, 0.108, 0.052)))

    def swing(t):
        return max(
            (
                sin(pi * (t - a) / (b + 1.5 - a))
                for steps in STEPS.values()
                for a, b, *_ in steps
                if a < t < b + 1.5
            ),
            default=0.0,
        )

    track("hem", "scale", lambda t: (1.14 + 0.062 * swing(t), 1.33 + 0.1 * swing(t), 1.0))
    track("hem", "location", lambda t: (0.0, -0.054 - 0.011 * swing(t), 0.029 + 0.014 * swing(t)))
    turn("upper_arm.R", lambda t: (-23 * _wave(t - 1) + 6 * _launch(t), 6, 3 * _wave(t - 2)))
    turn("forearm.R", lambda t: (-8 - 5 * _wave(t - 2), 1, 1.0))
    turn("hand.R", lambda t: (6 * _wave(t - 3), 3 * _wave(t - 3), 4 * _wave(t - 2)))

    # The near hand rises from the last backswing before the landing. Independent
    # elbow, wrist and fingertip timing keeps the wave from moving as a paddle.
    def wave_arm(name, lift, walking, greeting, arc):
        def sample(t):
            swing = _wave(t - 1)
            mix = _curve(t, lift)
            a, b = walking(swing, t), greeting(t)
            raised = Quaternion((0, 0, 1), radians(39)) @ Vector(b[:3])
            v = Vector(a[:3]).lerp(raised, mix) + Vector(arc) * sin(pi * mix)
            return t, v, radians(a[3] + mix * (b[3] - a[3]))

        motion.aim(r, name + ".L", [sample(t) for t in FRAMES], interpolation="LINEAR")

    def hello(t):
        return _curve(
            t, [(60, 0.0), (73, -1.0), (81, 1.0), (88, -1.0), (96, 0.92), (104, -0.58), (114, 0.0)]
        )

    wave_arm(
        "upper_arm",
        [(1, 0.0), (61, 0.0), (67, 0.36), (73, 1.0), (101, 0.96), (112, 0.22), (120, 0.0)],
        lambda s, t: (0.127, -0.045 + 0.098 * s, -0.235, -4 * s),
        lambda t: (0.245, -0.084, -0.047 - 0.022 * hello(t + 2), -4.0),
        (0.04, -0.04, 0.0),
    )
    wave_arm(
        "forearm",
        [(1, 0.0), (62, 0.0), (67, 0.48), (74, 1.0), (102, 1.0), (114, 0.12), (120, 0.0)],
        lambda s, t: (0.073, -0.10 + 0.109 * _wave(t - 2), -0.225, 8 * s),
        lambda t: (0.060 + 0.058 * hello(t), -0.083, 0.245, 19 * hello(t) - 9),
        (0.138, -0.06, 0.0),
    )
    wave_arm(
        "hand",
        [(1, 0.0), (65, 0.0), (69, 0.48), (76, 1.0), (103, 1.0), (115, 0.25), (120, 0.0)],
        lambda s, t: (0.042, -0.043 + 0.067 * _wave(t - 3), -0.15, -3 * s),
        lambda t: (0.017 + 0.119 * hello(t - 1), -0.047, 0.132, 6 * hello(t - 1)),
        (0.125, -0.022, 0.0),
    )


def _legs(a):
    r, goals = a.rig, {}
    for sign, side in piper.SIDES:
        foot = r.data.bones["foot" + side]
        offsets = [v.co - foot.head_local for v in a.parts["sole" + side].data.vertices]
        goals[side] = [_foot(t, sign, side, foot.matrix_local.to_quaternion(), offsets) for t in TIMES]
        motion.two_bone_ik(r, "shin" + side, goals[side], effector="foot" + side, reach="ERROR")
    # Cancel residual bias from Blender's single precision rest transforms on
    # this nearly straight chain. Correct the goals, never the pose locations.
    poses = animation.sample(r, TIMES, bones=["foot" + s for s in goals])
    for side, keys in goals.items():
        adjusted = []
        for t, goal, pole, rotation in keys:
            pose = poses[t]["foot" + side]
            adjusted.append(
                (
                    t,
                    2 * Vector(goal) - pose.translation,
                    pole,
                    rotation @ pose.to_quaternion().inverted() @ rotation,
                )
            )
        motion.two_bone_ik(r, "shin" + side, adjusted, effector="foot" + side, reach="ERROR", replace=True)


def _clips(r, greeting):
    """Keep whole-shot coordinates in the two shorter edits and neutralize unused controls."""
    full = r.animation_data.action
    tracks = []
    for p in r.pose.bones:
        for channel, prop in (
            ("rotation", "rotation_euler"),
            ("quaternion", "rotation_quaternion"),
            ("location", "location"),
            ("scale", "scale"),
        ):
            path = p.path_from_id(prop)
            curves = sorted(
                (fc for fc in animation.curves(r) if fc.data_path == path), key=lambda fc: fc.array_index
            )
            if curves:
                rows = [
                    (v[0].co.x, tuple(k.co.y for k in v))
                    for v in zip(*(fc.keyframe_points for fc in curves))
                ]
                tracks.append((p.name, channel, path, rows))
    for name, start, end in [(WALK, 1, CUT), (SKIP, CUT, COUNT)]:
        animation.clip(r, name)
        for bone, channel, _path, rows in tracks:
            animation.track(r, bone, channel, [(t - start + 1, v) for t, v in rows if start <= t <= end])
    select(r, greeting)
    original_paths = {fc.data_path for fc in animation.curves(r)}
    identity = {
        "rotation": (0.0, 0.0, 0.0),
        "location": (0.0, 0.0, 0.0),
        "scale": (1.0, 1.0, 1.0),
        "quaternion": (1.0, 0.0, 0.0, 0.0),
    }
    for bone, channel, path, _rows in tracks:
        if path not in original_paths:
            animation.key(r, bone, 1, **{channel: identity[channel]})
    select(r, full)


def select(r, action):
    """Activate the matching object slot and play range of a stored performance."""
    if isinstance(action, str):
        action = bpy.data.actions[action]
    r.animation_data.action = action
    r.animation_data.action_slot = action.slots[0]
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = map(round, action.frame_range)
    scene.frame_set(scene.frame_start)


def create(asset, materials):
    r = _skeleton(asset, materials)
    greeting = r.animation_data.action
    _act(r)
    _legs(asset)
    _clips(r, greeting)


def _clear_pairs():
    """Separated surfaces only. The sleeve caps join the cowl and coat by design."""
    arms, legs, sleeves = {}, {}, {}
    for _, side in piper.SIDES:
        arms[side] = [
            tag + side
            for tag in (
                "sleeve",
                "bracer",
                "cuff",
                "glove",
                "thumb",
                "patch",
                "finger0",
                "finger1",
                "finger2",
                "finger3",
            )
        ]
        legs[side] = [
            tag + side
            for tag in (
                "legging",
                "boot",
                "boot.band0",
                "boot.band1",
                "boot.band2",
                "boot.stud",
                "shoe",
                "sole",
                "toecap",
            )
        ]
        sleeves[side] = [tag + side for tag in ("puff", "puff.band", "puff.welt", "elbow")]
    trunk = [
        "coat",
        "lining",
        "piping",
        "belt",
        "scarf.ribbon",
        "scarf.tail",
        "scarf",
        "cowl",
        "face",
        "hair.back",
        "hair.lower",
        "cap",
        "flare.R",
        "flare.L",
        "sidelock.L",
        "sidelock.R",
    ]
    pairs = [(left, right) for parts in (arms, legs) for left in parts[".L"] for right in parts[".R"]]
    for side in arms:
        pairs.extend((x, y) for x in arms[side] for y in trunk + legs[".L"] + legs[".R"])
        pairs.extend(
            (x, y) for x in sleeves[side] for y in trunk if x != "puff" + side or y not in ("coat", "cowl")
        )
        pairs.extend((x, y) for x in legs[side] for y in ("coat", "lining", "piping"))
    return pairs


def check(a, camera=None, *, clip=FULL):
    """Measure actual deformed shoe vertices, prop clearances and optional framing."""
    if a.rig.animation_data.action.name != clip:
        raise ValueError(f"activate {clip} before checking the full shot")
    scene = bpy.context.scene
    previous = scene.frame_current, scene.frame_subframe
    pairs, hits = _clear_pairs(), []
    ids = {k for pair in pairs for k in pair}
    # These closed garment solids enclose the legs. Test their sidewalls and
    # exclude the modelling caps at the openings that the legs pass through.
    sides = {
        k: [p.vertices[:] for p in a.parts[k].data.polygons if p.loop_total == 4]
        for k in ("lining", "coat", "piping")
    }
    patches = {s: [v.index for v in a.parts["sole" + s].data.vertices if abs(v.co.z) < 1e-6] for s in STEPS}
    previous_patch = {}
    contacts = {s: dict(samples=0, max_slip_m=0.0, max_height_error_m=0.0) for s in STEPS}
    floor, peak, extent, roots = 0.0, 0.0, 0.0, []
    if camera:
        bpy.context.view_layer.update()
        view = np.asarray(camera.matrix_world.inverted())
        half = np.abs(np.asarray(camera.data.view_frame(scene=scene))[:, :2]).max(axis=0)
    try:
        for t in TIMES:
            scene.frame_set(int(t), subframe=t - int(t))
            graph = bpy.context.evaluated_depsgraph_get()
            pose = a.rig.evaluated_get(graph)
            roots.append(pose.matrix_world @ pose.pose.bones["root"].head)
            trees, lowest = {}, {}
            for tag, source in a.parts.items():
                obj = source.evaluated_get(graph)
                if obj.matrix_world != Matrix.Identity(4):
                    raise ValueError("Stride expects all base cages in common world coordinates")
                verts = obj.data.vertices
                xyz = np.empty((len(verts), 3), dtype=np.float32)
                verts.foreach_get("co", xyz.ravel())
                floor = min(floor, float(xyz[:, 2].min()))
                if camera:
                    screen = xyz @ view[:2, :3].T + view[:2, 3]
                    extent = max(extent, float((np.abs(screen) / half).max()))
                if tag in ids:
                    trees[tag] = (
                        BVHTree.FromPolygons(xyz, sides[tag])
                        if tag in sides
                        else BVHTree.FromObject(source, graph)
                    )
                if tag.startswith("sole."):
                    side = tag[-2:]
                    lowest[side] = float(xyz[:, 2].min())
                    if any(start < t < end for start, end, *_ in STEPS[side]):
                        previous_patch.pop(side, None)
                        continue
                    footprint = xyz[patches[side]]
                    delta = footprint - previous_patch.setdefault(side, footprint)
                    c = contacts[side]
                    c["samples"] += 1
                    c["max_slip_m"] = max(
                        c["max_slip_m"], float(np.linalg.norm(delta[:, :2], axis=1).max())
                    )
                    c["max_height_error_m"] = max(
                        c["max_height_error_m"], float(np.abs(footprint[:, 2]).max())
                    )
            peak = max(peak, min(lowest.values()))
            for x, y in pairs:
                if trees[x].overlap(trees[y]):
                    hits.append((t, x, y))
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
    slip = max(max(c["max_slip_m"], c["max_height_error_m"]) for c in contacts.values())
    travel = (roots[0] - roots[-1]).y
    ok = not hits and max(slip, -floor) < 1e-5 and peak > 0.12 and travel > 1.59
    report = dict(
        ok=ok,
        contacts=contacts,
        sampled_frames=len(TIMES),
        travel_m=travel,
        takeoff_clearance_m=peak,
        penetration_m=-floor,
        pairs_per_sample=len(pairs),
        intersections=len(hits),
        examples=hits[:8],
    )
    if camera:
        report["camera_margin"] = (1.0 - extent) * 0.5
        report["ok"] = ok and report["camera_margin"] >= 0.035
    return report
