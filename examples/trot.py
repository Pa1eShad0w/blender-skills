"""Ember crosses the stage on alternating diagonal supports."""

from itertools import combinations, product
from math import acos, cos, degrees, radians, sin, tau

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from blender_primitives import animation, gait, motion, skin
from . import ember


COUNT, FPS = 97, 24
FRAMES = range(1, COUNT + 1)
TIMES = tuple(1 + 0.5 * i for i in range(2 * COUNT - 1))
VIEWS = ((0.0, 0.20, 0.595), 3.36, (5.2, -4.15, 1.49))
FULL, ORIGINAL = "Ember.Trot", "Ember.Listen"
CYCLE = gait.Cycle(16, 0.36, duty=9 / 16, origin=(0.0, 1.08, 0.0))


def legs():
    for side, sign, phase in [(".L", 1, 0.0), (".R", -1, 0.5)]:
        yield gait.Leg(
            "front_lower" + side,
            "front_paw" + side,
            phase,
            (0.012 * sign, 1.0, -0.12),
            height=0.055,
            lateral=0.012 * sign,
            pitch=radians(15),
        )
        yield gait.Leg(
            "shin" + side,
            "rear_paw" + side,
            0.5 - phase,
            (0.021 * sign, -1.0, -0.11),
            height=0.046,
            lateral=0.010 * sign,
            pitch=radians(12),
            pastern="metatarsal" + side,
            rock=radians(14),
        )


def _body(r):
    def phase(t):
        return tau * (CYCLE.time(t) - 0.03)

    def glance(t):
        # One brief look toward the camera while the feet maintain their cadence.
        return sin(0.5 * tau * max(0.0, min(1.0, (t - 18.0) / 50.0))) ** 2

    def root(t):
        p = phase(t)
        return CYCLE.root(t) + Vector((0.012 * sin(p), 0.0, -0.011 + 0.012 * cos(2 * p)))

    def turn(name, angles):
        values = []
        for t in FRAMES:
            xyz = tuple(map(radians, angles(t, phase(t))))
            values.append((t, motion.rest_delta(r, name, xyz)))
        animation.track(r, name, "rotation", values)

    basis = r.data.bones["root"].matrix_local.to_3x3().inverted()
    animation.track(r, "root", "location", [(t, basis @ root(t)) for t in FRAMES])
    turn("back", lambda t, p: (1.18 + 0.78 * cos(2 * p - 0.75), 1.7 * sin(p - 0.2), -2.8 * cos(p)))
    turn(
        "neck",
        lambda t, p: (
            -2.0 + 1.75 * cos(2 * p - 1.3),
            -1.35 * sin(p - 0.45),
            2.0 * cos(p) + 5.0 * glance(t),
        ),
    )
    turn(
        "head",
        lambda t, p: (
            -4.0 + 2.0 * sin(2 * p - 0.9) - 4.0 * glance(t),
            -6.0 * glance(t - 3.0) + 1.4 * sin(p - 1.1),
            4.0 + 31.0 * glance(t + 2) + 1.9 * cos(p - 0.8),
        ),
    )
    for side, sign in ((".L", 1), (".R", -1)):

        def ear(t, p, sign=sign):
            twitch = max(0.0, 1.0 - abs(t - 41.0 - sign * 3.0) / 5.0) ** 2
            return (
                3.8 * sin(2 * p - 1.8) + 11.0 * twitch,
                sign * (3.0 + 3.0 * cos(2 * p - 1.8) + 9.0 * twitch),
                3.4 * sin(p),
            )

        turn("ear" + side, ear)
    for i in range(6):

        def brush(t, p, i=i):
            q = p - 0.46 * i
            return (
                2.7 * sin(q - 0.8) + 1.45 * cos(2 * q),
                2.2 * sin(q),
                4.3 * cos(q - 0.3) + 1.6 * sin(q * 0.5),
            )

        turn(f"tail.{i:02d}", brush)


def select(r, action):
    """Restore the selected action's matching object slot and play range."""
    if isinstance(action, str):
        action = bpy.data.actions[action]
    r.animation_data.action = action
    r.animation_data.action_slot = action.slots[0]
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = map(round, action.frame_range)
    scene.frame_set(scene.frame_start)


def create(asset, materials):
    ember.create(asset, materials)
    r = asset.rig
    listen = r.animation_data.action
    # The two folds of Ember's compact hind leg come very close in swing.
    # Smooth over the existing seven rings instead of projecting individual
    # vertices across either crease, which reverses the inside of the hock.
    rings = [
        (1, 0, 0),
        (0.75, 0.25, 0),
        (0.5, 0.5, 0),
        (0.25, 0.50, 0.25),
        (0, 0.5, 0.5),
        (0, 0.25, 0.75),
        (0, 0, 1),
    ]
    for side in (".L", ".R"):
        bones = [name + side for name in ("thigh", "shin", "metatarsal")]
        rows = [dict(zip(bones, row)) for row in rings for _ in range(16)]
        skin.bind(asset.parts["hind" + side], r, rows, preserve_volume=False)
        # Stabilise the shoulder where the upper ring sits under the collar.
        fore = asset.parts["fore" + side]
        rows = skin.chain_weights(fore, r, ["front_upper" + side, "front_lower" + side])
        rows[:16] = [{"back": 1.0}] * 16
        skin.bind(fore, r, rows, preserve_volume=False)
    for obj in asset.meshes:
        for mod in obj.modifiers:
            if mod.type == "ARMATURE":
                mod.use_deform_preserve_volume = False
    active = animation.clip(r, FULL)
    for p in r.pose.bones:
        p.matrix_basis = Matrix.Identity(4)
    _body(r)
    gait.solve(r, CYCLE, legs(), TIMES)
    select(r, listen)
    # Switching back should release every leg and restore the centered root.
    animation.key(r, "root", 1, location=(0.0, 0.0, 0.0))
    for name in ("back", "neck"):
        animation.key(r, name, 1, rotation=(0.0, 0.0, 0.0))
    for p in r.pose.bones:
        if p.rotation_mode == "QUATERNION":
            animation.key(r, p.name, 1, quaternion=(1.0, 0.0, 0.0, 0.0))
    select(r, active)


def _clear_pairs():
    # Legs join the barrel, and the two paw meshes meet each other by design.
    limbs = [
        [kind + s, kind + ".paw" + s, kind + ".socks" + s]
        for kind in ("fore", "hind")
        for s in (".L", ".R")
    ]
    pairs = []
    for left, right in combinations(limbs, 2):
        pairs.extend(product(left, right))
    for limb in limbs:
        pairs.extend(product(limb[1:], ("barrel", "ruff")))
        pairs.extend(product(limb, ("head", "collar", "brush")))
    pairs.extend(product(("brush",), ("head", "collar", "ruff", "flag.L", "flag.R")))
    return pairs


def check(a, camera=None):
    """Measure evaluated paw patches, body clearance and loop continuity."""
    if a.rig.animation_data.action.name != FULL:
        raise ValueError("activate Ember.Trot before checking the full shot")
    scene = bpy.context.scene
    previous = scene.frame_current, scene.frame_subframe
    pairs, hits = _clear_pairs(), []
    ids = {k for pair in pairs for k in pair}
    feet = tuple(legs())
    palms, patches = {}, {}
    for leg in feet:
        name = leg.foot
        limb = "fore" if name.startswith("front") else "hind"
        for part in ("paw", "socks"):
            tag = limb + "." + part + name[-2:]
            palms[tag] = name
            patches[tag] = [v.index for v in a.parts[tag].data.vertices if abs(v.co.z) < 1e-6]
            if not patches[tag]:
                raise ValueError(f"{tag} lacks a rest contact patch")
    contacts = {
        leg.foot: dict(samples=0, max_slip_m=0.0, max_height_error_m=0.0, peak_lift_m=0.0) for leg in feet
    }
    first, anchors, rotations = {}, {}, {}
    floor, extent, spin, length_error, seam = 0.0, 0.0, 0.0, 0.0, 0.0
    target_error = 0.0
    flexion = {"elbow": [180.0, 0.0], "knee": [180.0, 0.0], "hock": [180.0, 0.0]}
    support = len(feet)
    joins = 0
    if camera:
        bpy.context.view_layer.update()
        view = np.asarray(camera.matrix_world.inverted())
        half = np.abs(np.asarray(camera.data.view_frame(scene=scene))[:, :2]).max(axis=0)
    try:
        for t in TIMES:
            scene.frame_set(int(t), subframe=t - int(t))
            graph = bpy.context.evaluated_depsgraph_get()
            rig = a.rig.evaluated_get(graph)
            if rig.matrix_world != Matrix.Identity(4):
                raise ValueError("Trot expects a stationary rig with an identity transform")
            root = rig.pose.bones["root"].head.copy()
            if t == TIMES[0]:
                start = root
            for bone in rig.pose.bones:
                q = bone.matrix.to_quaternion()
                if bone.name in rotations:
                    angle = 2 * acos(min(1.0, abs(q.dot(rotations[bone.name]))))
                    spin = max(spin, degrees(angle))
                rotations[bone.name] = q
                length_error = max(length_error, abs((bone.tail - bone.head).length - bone.bone.length))
            steps = {leg.foot: gait.sample(CYCLE, leg, t) for leg in feet}
            support = min(support, sum(s.contact for s in steps.values()))
            for leg in feet:
                paw = rig.pose.bones[leg.foot]
                goal = paw.bone.head_local + Vector(steps[leg.foot].offset)
                target_error = max(target_error, (paw.head - goal).length)
                # Signed flexion in Ember's sagittal plane. A reversed knee
                # could hit the right goal while bending on the wrong side.
                joints = (
                    (("knee", leg.end, 1), ("hock", leg.pastern, -1))
                    if leg.pastern
                    else (("elbow", leg.end, -1),)
                )
                for kind, name, sign in joints:
                    lower = rig.pose.bones[name]
                    first_link, second_link = lower.parent.vector, lower.vector
                    angle = degrees(first_link.angle(second_link))
                    if first_link.cross(second_link).x * sign < 0:
                        angle = -angle
                    lo, hi = flexion[kind]
                    flexion[kind] = [min(lo, angle), max(hi, angle)]
            trees, lowest = {}, {}
            for tag, source in a.parts.items():
                obj = source.evaluated_get(graph)
                if obj.matrix_world != Matrix.Identity(4):
                    raise ValueError("Trot expects all meshes in common world coordinates")
                verts = obj.data.vertices
                xyz = np.empty((len(verts), 3), dtype=np.float32)
                verts.foreach_get("co", xyz.ravel())
                floor = min(floor, float(xyz[:, 2].min()))
                if t == TIMES[0]:
                    first[tag] = xyz
                elif t == TIMES[-1]:
                    delta = xyz - first[tag] - np.asarray(root - start)
                    seam = max(seam, float(np.linalg.norm(delta, axis=1).max()))
                if camera:
                    screen = xyz @ view[:2, :3].T + view[:2, 3]
                    extent = max(extent, float((np.abs(screen) / half).max()))
                if tag in ids:
                    trees[tag] = BVHTree.FromObject(source, graph)
                if tag in palms:
                    name = palms[tag]
                    lowest[name] = min(lowest.get(name, 1.0), float(xyz[:, 2].min()))
                    step = steps[name]
                    if step.contact:
                        points = xyz[patches[tag]]
                        delta = points - anchors.setdefault((tag, step.index), points)
                        c = contacts[name]
                        c["max_slip_m"] = max(
                            c["max_slip_m"], float(np.linalg.norm(delta[:, :2], axis=1).max())
                        )
                        c["max_height_error_m"] = max(
                            c["max_height_error_m"], float(np.abs(points[:, 2]).max())
                        )
            for name, c in contacts.items():
                c["samples"] += int(steps[name].contact)
                c["peak_lift_m"] = max(c["peak_lift_m"], lowest[name])
            for x, y in pairs:
                overlaps = trees[x].overlap(trees[y])
                if not overlaps:
                    continue
                # In Ember's original rest mesh both hips and the brush share
                # the pelvis. Permit only their first strips and starting caps.
                if (
                    x in ("hind.L", "hind.R")
                    and y == "brush"
                    and all((i < 16 or i == 96) and (j < 24 or j == 288) for i, j in overlaps)
                ):
                    joins += 1
                else:
                    hits.append((t, x, y))
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
    slip = max(max(c["max_slip_m"], c["max_height_error_m"]) for c in contacts.values())
    lift = min(c["peak_lift_m"] for c in contacts.values())
    travel = (root - start).dot(Vector(CYCLE.forward))
    ok = (
        not hits
        and support >= 2
        and max(slip, -floor, length_error, seam, target_error) < 1e-5
        and all(3.0 < low < high < 145.0 for low, high in flexion.values())
        and abs(travel - 2.16) < 1e-5
        and spin < 12.0
        and lift > 0.04
    )
    result = dict(
        ok=ok,
        contacts=contacts,
        sampled_frames=len(TIMES),
        min_support=support,
        travel_m=travel,
        penetration_m=-floor,
        max_length_error_m=length_error,
        max_target_error_m=target_error,
        flexion_deg=flexion,
        max_half_frame_deg=spin,
        loop_error_m=seam,
        pairs_per_sample=len(pairs),
        pelvis_joins=joins,
        intersections=len(hits),
        examples=hits[:8],
    )
    if camera:
        result["camera_margin"] = (1.0 - extent) * 0.5
        result["ok"] = ok and result["camera_margin"] >= 0.035
    return result
