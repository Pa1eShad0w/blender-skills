"""Make a new editable action from dense, linearly baked pose channels.

All components of a rotation share knots. Protected intervals keep the original
linear spans on the named bone and every parent. Scope is local channels: an IK
target, driver or constraint outside that branch must be protected separately.
"""

from collections import defaultdict
from math import isfinite, pi, sin

import bpy
from bpy_extras import anim_utils
import numpy as np

from . import animation, asset

_PROPS = {
    "location": ("translation", 3),
    "rotation_euler": ("angle", 3),
    "rotation_quaternion": ("angle", 4),
    "scale": ("scale", 3),
}


def support(first, last, swings):
    """Complement of open lift intervals within [first,last], keeping both contact endpoints."""
    first, last = animation._frame(first), animation._frame(last)
    if last < first:
        raise ValueError("expected first <= last")
    start = first
    keep = []
    for a, b in swings:
        if not start <= a < b <= last:
            raise ValueError("expected ordered, disjoint swings inside the clip")
        keep.append((start, a))
        start = b
    return [*keep, (start, last)]


def _protected(r, protect):
    holds = defaultdict(list)
    for name, times in ({} if protect is None else protect).items():
        if name not in r.data.bones:
            raise ValueError(f"unknown protected bone: {name}")
        bone = r.data.bones[name]
        for a, b in times:
            a, b = animation._frame(a), animation._frame(b)
            if a > b:
                raise ValueError("reversed protection interval")
            for ancestor in (bone, *bone.parent_recursive):
                holds[ancestor.name].append((a, b))
    return holds


def _channels(group, width):
    if len(group) != width or [fc.array_index for fc in group] != list(range(width)):
        return None
    size = len(group[0].keyframe_points)
    if size < 3:
        return None
    data = np.empty((width, size, 2), dtype="f")
    for i, fc in enumerate(group):
        points = fc.keyframe_points
        if (
            fc.lock
            or fc.mute
            or fc.modifiers
            or len(points) != size
            or (fc.group and (fc.group.lock or fc.group.mute))
            or fc.extrapolation != "CONSTANT"
            or any(p.interpolation != "LINEAR" for p in points)
        ):
            return None
        points.foreach_get("co", data[i].ravel())
    if not (data[:, :, 0] == data[0, :, 0]).all():
        return None
    return data[0, :, 0].astype(float), data[:, :, 1].T.astype(float)


def _norm(v, euler):
    # A sum of absolute axis-angle changes bounds the change in XYZ orientation.
    return np.abs(v).sum(axis=-1) if euler else np.linalg.norm(v, axis=-1)


def _quat_radius(v, radians):
    """Conservative Euclidean budget before normalizing a linear quaternion curve."""
    a, b = v[:-1], v[1:]
    if (np.sum(a * b, axis=1) < -1e-7).any():
        raise ValueError("quaternion keys must have consistent signs")
    d = b - a
    t = np.clip(-np.sum(a * d, axis=1) / np.maximum(1e-30, np.sum(d * d, axis=1)), 0, 1)
    shortest = np.linalg.norm(a + t[:, None] * d, axis=1).min()
    if shortest < 1e-6:
        raise ValueError("quaternion interval approaches zero")
    return shortest * sin(radians / 2)


def _fit(x, y, tol, euler, cubic):
    """Try an affine fit, then two free Bézier controls at 1/3 and 2/3 of the span.

    Subtract each source linear interval from the corresponding cubic segment.
    Its four control vectors bound interpolation error by convexity, including
    between samples. Blender's actual float-storage result is rechecked below.
    """
    s = ((x - x[0]) / (x[-1] - x[0]))[:, None]
    t = 1.0 - s
    line = t * y[0] + s * y[-1]
    error = _norm(line - y, euler)
    split = int(np.argmax(error))
    if error[split] <= tol:
        return None, None
    if not cubic:
        return split, None
    basis = np.concatenate((3 * s * t * t, 3 * s * s * t), axis=1)
    # Fit offsets from the chord. The minimum-norm fit is well defined even
    # with a single interior sample (two underdetermined handle ordinates).
    delta = np.linalg.lstsq(basis, y - line, rcond=None)[0]
    res = line + basis @ delta - y
    deriv = (y[-1] - y[0]) + 3 * t * (1 - 3 * s) * delta[0] + 3 * s * (2 - 3 * s) * delta[1]
    dt = np.diff(s, axis=0)
    dy = np.diff(y, axis=0)
    left = res[:-1] + (dt * deriv[:-1] - dy) / 3
    right = res[1:] - (dt * deriv[1:] - dy) / 3
    # A single subdivision tightens the convex hull where the derivative
    # changes quickly. Prefer the original chord's most pronounced bend for
    # splitting so a poor endpoint slope doesn't peel off one knot at a time.
    if _norm(res, euler).max() > tol:
        return split, None
    u, v, w = (res[:-1] + left) / 2, (left + right) / 2, (right + res[1:]) / 2
    inner = np.concatenate((u, (u + v) / 2, (v + w) / 2, w))
    if _norm(inner, euler).max() > tol:
        return split, None
    a, b = (y[-1] - y[0]) / 3, (x[-1] - x[0]) / 3
    return None, ((x[0] + b, y[0] + a + delta[0]), (x[-1] - b, y[-1] - a + delta[1]))


def _plan(x, y, tol, euler, cubic, holds):
    mask = np.zeros(len(x), dtype=bool)
    mask[0] = mask[-1] = True
    for a, b in holds:
        if a <= x[-1] and b >= x[0]:
            i = max(0, int(np.searchsorted(x, a, side="right")) - 1)
            j = int(np.searchsorted(x, b, side="left"))
            mask[i : j + 1] = True  # also keep both knots bracketing a subframe
    fixed = np.flatnonzero(mask)
    stack = list(zip(fixed[:-1], fixed[1:]))
    handles = {}
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        k, pair = _fit(x[i : j + 1], y[i : j + 1], tol, euler, cubic)
        if k is not None:
            mask[i + k] = True
            stack.extend(((i, i + k), (i + k, j)))
        elif pair:
            handles[i] = pair
    return np.flatnonzero(mask), handles


def _write(group, x, y, indices, handles):
    for c, fc in enumerate(group):
        pts = fc.keyframe_points
        pts.clear()
        pts.add(len(indices))
        co = np.column_stack((x[indices], y[indices, c])).astype("f")
        pts.foreach_set("co", co.ravel())
        for k, i in enumerate(indices):
            p = pts[k]
            p.interpolation = "LINEAR"
            p.handle_left_type = p.handle_right_type = "FREE"
            p.handle_left = p.handle_right = p.co
            if i in handles:
                (a, b), _ = handles[i]
                p.interpolation = "BEZIER"
                p.handle_right = (a, b[c])
            if k and indices[k - 1] in handles:
                _, (a, b) = handles[indices[k - 1]]
                p.handle_left = (a, b[c])
        fc.update()
        if len(pts) != len(indices):
            raise ValueError("Blender merged time samples while reducing curves")


def _measure(group, original, x, prop):
    # Include the actual stored interpolation at knots and quarter-intervals.
    times = x[:-1, None] + np.diff(x)[:, None] * (np.arange(4) / 4)
    samples = np.append(times.ravel(), x[-1])

    def read(curves):
        return np.array([[fc.evaluate(float(t)) for t in samples] for fc in curves]).T

    a, b = read(original), read(group)
    if prop == "rotation_quaternion":
        a /= np.linalg.norm(a, axis=1)[:, None]
        b /= np.linalg.norm(b, axis=1)[:, None]
        err = 4 * np.arctan2(_norm(a - b, False), _norm(a + b, False))
    else:
        err = _norm(a - b, prop == "rotation_euler")
    return float(err.max())


def simplify(
    r,
    *,
    name=None,
    bones=None,
    protect=None,
    precision=None,
    translation=0.0002,
    angle=0.001,
    scale=0.001,
    cubic=True,
):
    """Return a fake-user action copy and a report. Never change the active action.

    Budget is local distance, radians and scale-vector length per bone channel.
    Only complete synchronized LINEAR pose vectors with constant extrapolation
    are candidates. Skip other curves as a group. 'protect' maps bone names to
    iterables of inclusive frame pairs. 'precision' maps sensitive bones to
    tolerance divisors >= 1. The result still requires an evaluated
    world-space contact and displacement check for the intended asset.
    """
    if r.type != "ARMATURE" or r.mode == "EDIT":
        raise ValueError("expected an armature outside Edit mode")
    ad = r.animation_data
    src = ad.action if ad else None
    if (
        not src
        or not ad.action_slot
        or ad.use_tweak_mode
        or len(src.slots) != 1
        or len(src.layers) != 1
        or len(src.layers[0].strips) != 1
    ):
        raise ValueError("expected an active single-slot, single-strip pose action")
    budgets = dict(translation=translation, angle=angle, scale=scale)
    if not all(isfinite(t) and t > 0 for t in budgets.values()) or angle >= pi:
        raise ValueError("use finite positive tolerances and angle < pi radians")
    if isinstance(bones, str):
        bones = [bones]
    chosen = set(r.pose.bones.keys() if bones is None else bones)
    if not chosen or not chosen <= set(r.pose.bones.keys()):
        raise ValueError("provide one or more existing bones")
    precision = {} if precision is None else dict(precision)
    if any(n not in chosen or not isfinite(v) or v < 1 for n, v in precision.items()):
        raise ValueError("precision requires selected bone names and finite divisors >= 1")
    holds = _protected(r, protect)
    audit = animation.audit(r)
    if not audit["ok"]:
        raise ValueError(audit["errors"] or "source action has no keys")
    groups = defaultdict(list)
    for fc in animation.curves(r):
        groups[fc.data_path].append(fc)
    plans = {}
    before = audit["keys"]
    saved, beziers = 0, 0
    for bone in r.pose.bones:
        if bone.name not in chosen:
            continue
        for prop, (unit, width) in _PROPS.items():
            path = bone.path_from_id(prop)
            if path not in groups:
                continue
            group = sorted(groups[path], key=lambda fc: fc.array_index)
            data = _channels(group, width)
            if data is None:
                continue
            x, y = data
            budget = tol = budgets[unit] / precision.get(bone.name, 1.0)
            if prop == "rotation_quaternion":
                tol = _quat_radius(y, tol)
            # Leave headroom for Blender single precision handle storage.
            indices, handles = _plan(x, y, 0.97 * tol, prop == "rotation_euler", cubic, holds[bone.name])
            if len(indices) < len(x):
                plans[path] = (group, prop, unit, budget, x, y, indices, handles)
                saved += width * (len(x) - len(indices))
                beziers += len(handles)
    out = src.copy()
    try:
        out.name = name or (src.name + ".Edit")
        out.use_fake_user = True
        bag = anim_utils.action_get_channelbag_for_slot(out, out.slots[0])
        maxima = dict.fromkeys(budgets, 0.0)
        for path, (group, prop, unit, budget, x, y, indices, handles) in plans.items():
            dest = [bag.fcurves.find(path, index=c) for c in range(len(group))]
            _write(dest, x, y, indices, handles)
            err = _measure(dest, group, x, prop)
            if not isfinite(err) or err > budget:
                raise ValueError(f"stored curve exceeded {unit} tolerance on {path}: {err}")
            maxima[unit] = max(maxima[unit], err)
        out.update_tag()
        asset._remember_action(r, out)
        return out, dict(
            source=src.name,
            action=out.name,
            before=before,
            after=before - saved,
            vector_tracks=len(plans),
            bezier_segments=beziers,
            tolerances=budgets,
            precision=precision,
            max_sampled_error=maxima,
        )
    except BaseException:
        bpy.data.actions.remove(out)
        raise
