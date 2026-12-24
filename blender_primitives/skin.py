"""Deterministic rest-space skin weights and non-destructive deformation setup."""

from collections import defaultdict
from math import isfinite, pi

import bpy
import numpy as np
from mathutils import Matrix

from .rig import _axis, _name, _point, _pose, _twist_driver


def _mesh(obj, r, *, edit=False):
    if obj.type != "MESH" or not obj.data.vertices or obj.mode != "OBJECT":
        raise ValueError("expected a non-empty mesh in Object mode")
    if r.type != "ARMATURE" or r.mode == "EDIT":
        raise ValueError("expected an armature outside Edit mode")
    if edit and (obj.data.users != 1 or not obj.data.is_editable or not obj.is_editable):
        raise ValueError("make the mesh editable and single-user before writing weights")


def _limit(n):
    if type(n) is not int or n < 1:
        raise ValueError("max_influences must be a positive integer")
    return n


def _bones(r, names):
    if names is None:
        return tuple(b.name for b in r.data.bones if b.use_deform)
    out = (names,) if isinstance(names, str) else tuple(names)
    if not out or len(out) != len(set(out)):
        raise ValueError("expected nonempty unique deform bone names")
    for name in out:
        if not _pose(r, name).bone.use_deform:
            raise ValueError(f"{name!r} is a control, use a deform bone for skinning")
    return out


def _rest(obj, r, names):
    # Use world-space distances even if rig and mesh have different transforms.
    bpy.context.view_layer.update()
    vs = obj.data.vertices
    co = np.empty(3 * len(vs), dtype=np.float32)
    vs.foreach_get("co", co)
    m = np.asarray(obj.matrix_world, dtype=np.float64)
    vertices = co.reshape((-1, 3)) @ m[:3, :3].T + m[:3, 3]
    bones = [r.data.bones[n] for n in names]
    a = np.array([r.matrix_world @ b.head_local for b in bones], dtype=np.float64)
    b = np.array([r.matrix_world @ b.tail_local for b in bones], dtype=np.float64)
    if not np.isfinite(vertices).all() or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("mesh and skeleton must have finite world coordinates")
    d = b - a
    lengths = np.linalg.norm(d, axis=1)
    if np.any(lengths < 1e-9):
        raise ValueError("collapsed bone in world coordinates")
    return vertices, a, d, lengths


def _project(vertices, a, d, lengths):
    # Keep temporary point x bone arrays bounded, even for production meshes.
    step = max(1, 131072 // len(a))
    for k in range(0, len(vertices), step):
        v = vertices[k : k + step, None, :] - a
        t = np.einsum("nbi,bi->nb", v, d) / (lengths * lengths)
        np.clip(t, 0.0, 1.0, out=t)
        v -= t[:, :, None] * d
        yield np.einsum("nbi,nbi->nb", v, v), t


def _distance_chunks(obj, r, names, max_influences, falloff):
    if not names or not isfinite(falloff) or falloff <= 0:
        raise ValueError("expected deform bones and a positive finite falloff")
    limit = min(_limit(max_influences), len(names))
    for d2, _ in _project(*_rest(obj, r, names)):
        # Stable order on ties also gives predictable weights at joints.
        ids = d2.argsort(axis=1, kind="stable")[:, :limit]
        near = np.maximum(np.take_along_axis(d2, ids, axis=1), 1e-20)
        w = (near[:, :1] / near) ** (falloff * 0.5)
        w[w < 1e-7] = 0.0
        w /= w.sum(axis=1, keepdims=True)
        yield ids, w


def distance_weights(obj, r, *, bones=None, max_influences=4, falloff=4.0):
    """Inverse-distance weights to the nearest rest bone segments, in vertex order."""
    _mesh(obj, r)
    names = _bones(r, bones)
    chunks = _distance_chunks(obj, r, names, max_influences, falloff)
    return [
        {names[i]: x for i, x in zip(row, weights) if x}
        for ids, w in chunks
        for row, weights in zip(ids.tolist(), w.tolist())
    ]


def _runs(indices, values):
    """Coalesce repeated float32 weights, avoiding tiny slices for noisy data."""
    splits = np.flatnonzero(values[1:] != values[:-1]) + 1
    if 2 * len(splits) >= len(values):
        for v, w in zip(indices.tolist(), values.tolist()):
            yield w, [v]
    else:
        ends = np.r_[0, splits, len(values)]
        for lo, hi in zip(ends, ends[1:]):
            yield float(values[lo]), indices[lo:hi].tolist()


def _distance_batches(obj, r, names, limit, falloff):
    # Stay in compact arrays instead of allocating a Python dict per vertex and
    # a list per weight. Sort by group and stored float32 value once.
    shape = len(obj.data.vertices), min(len(names), limit)
    bones = np.empty(shape, dtype=np.int32)
    weights = np.empty(shape, dtype=np.float32)
    start = 0
    for ids, w in _distance_chunks(obj, r, names, limit, falloff):
        bones[start : start + len(w)] = ids
        weights[start : start + len(w)] = w
        start += len(w)
    rows, cols = np.nonzero(weights)
    groups, values = bones[rows, cols], weights[rows, cols]
    order = np.lexsort((values, groups))
    groups, rows, values = groups[order], rows[order], values[order]
    ends = np.r_[0, np.flatnonzero(groups[1:] != groups[:-1]) + 1, len(rows)]
    return {names[groups[lo]]: _runs(rows[lo:hi], values[lo:hi]) for lo, hi in zip(ends, ends[1:])}


def chain_weights(obj, r, bones, *, stations=None, smooth=False):
    """Project along a continuous rest chain and blend adjacent bones only.

    Stations are increasing fractions of the chain length at which a bone owns
    100% of the weight. Defaults to segment centers, or 0..1 for a twist chain.
    """
    _mesh(obj, r)
    names = _bones(r, bones)
    vertices, a, d, lengths = _rest(obj, r, names)
    if np.any(np.linalg.norm(a[1:] - (a + d)[:-1], axis=1) > 1e-5):
        raise ValueError("chain bones must be contiguous and in proximal-to-distal order")
    starts = lengths.cumsum() - lengths
    total = lengths.sum()
    if stations is None:
        sources = {r.data.bones[n].get("bp_twist_source") for n in names}
        if len(sources) == 1 and None not in sources:
            stations = np.linspace(0.0, 1.0, len(names))
        else:
            stations = (starts + 0.5 * lengths) / total
    stations = np.asarray(stations, dtype=np.float64)
    if (
        stations.shape != (len(names),)
        or not np.isfinite(stations).all()
        or stations[0] < 0
        or stations[-1] > 1
        or np.any(np.diff(stations) <= 0)
    ):
        raise ValueError("use one strictly increasing station per bone in [0,1]")
    out = []
    for d2, t in _project(vertices, a, d, lengths):
        i = d2.argmin(axis=1)
        s = (starts[i] + lengths[i] * t[np.arange(len(i)), i]) / total
        blend = np.interp(s, stations, np.arange(len(names)))
        for u in blend.tolist():
            j = int(u)
            f = u - j
            if smooth:
                f = f * f * (3.0 - 2.0 * f)
            if f <= 1e-7:
                out.append({names[j]: 1.0})
            elif f >= 1.0 - 1e-7:
                out.append({names[j + 1]: 1.0})
            else:
                out.append({names[j]: 1.0 - f, names[j + 1]: f})
    return out


def normalize(row, *, max_influences=4):
    """Validate, keep strongest influences and normalize without overflow."""
    _limit(max_influences)
    if not hasattr(row, "items"):
        raise ValueError("each vertex needs a mapping of bone names to weights")
    pairs = []
    for n, w in row.items():
        w = float(w)
        if not isfinite(w) or w < 0:
            raise ValueError("weights must be finite and nonnegative")
        if w:
            pairs.append((_name(n), w))
    if not pairs:
        raise ValueError("every vertex must have a positive weight")
    pairs.sort(key=lambda x: (-x[1], x[0]))
    pairs = pairs[:max_influences]
    maximum = pairs[0][1]
    scaled = [(n, w / maximum) for n, w in pairs if w / maximum >= 1e-38]
    total = sum(w for _, w in scaled)
    return {n: w / total for n, w in scaled}


def harmonic_weights(obj, seeds, *, max_influences=4, tolerance=1e-7, max_iterations=512):
    """Spread pinned weights along mesh edges without leaking between separate shells.

    seeds maps vertex indices to bone names or explicit weight mappings. Pin at
    least one vertex on each connected component. Returns rows for bind().
    """
    from .skin_harmonic import solve

    if obj.type != "MESH" or not obj.data.vertices or obj.mode != "OBJECT":
        raise ValueError("expected a nonempty mesh in Object mode")
    n = len(obj.data.vertices)
    if not seeds or any(type(i) is not int or not 0 <= i < n for i in seeds):
        raise ValueError("expected pinned mesh vertex indices")
    limit = _limit(max_influences)
    pinned = {
        i: normalize({v: 1.0} if isinstance(v, str) else v, max_influences=limit) for i, v in seeds.items()
    }
    return solve(obj, pinned, limit, tolerance, max_iterations)


def _batches(weights, count, names, limit):
    """Validate all rows before touching Blender. Group identical weights per bone."""
    if isinstance(weights, str):
        if weights not in names:
            raise ValueError(f"unknown or excluded deform bone {weights!r}")
        return {weights: [(1.0, list(range(count)))]}
    groups = defaultdict(lambda: defaultdict(list))
    allowed = set(names)
    size = 0
    for i, row in enumerate(weights):
        if i >= count:
            raise ValueError("more weight rows than mesh vertices")
        normalized = normalize(row, max_influences=limit)
        if not allowed.issuperset(row):
            raise ValueError(f"vertex {i} has unknown or excluded bones {set(row) - allowed}")
        for name, w in normalized.items():
            groups[name][w].append(i)
        size += 1
    if size != count:
        raise ValueError(f"expected {count} weight rows, got {size}")
    return {name: bucket.items() for name, bucket in groups.items()}


def _check_parent(obj, r):
    ancestor = r
    while ancestor:
        if ancestor == obj:
            raise ValueError("cyclic object parenting")
        ancestor = ancestor.parent


def bind(
    obj,
    r,
    weights=None,
    *,
    bones=None,
    max_influences=4,
    preserve_volume=True,
    parent=True,
    falloff=4.0,
    parent_inverse=None,
):
    """Bind to r, replacing only deform groups for r and reusing its modifier.

    weights can be a bone name, rows of {bone: value}, or None for distance
    weights. Set parent=False to leave an unparented object unparented.
    For a batch on a stationary rig, update the view layer once and pass
    r.matrix_world.inverted() as parent_inverse to reuse it for new parents.
    Distance weights still evaluate the world transforms of both objects.
    """
    _mesh(obj, r, edit=True)
    limit = _limit(max_influences)
    names = _bones(r, bones)
    mods = [m for m in obj.modifiers if m.type == "ARMATURE"]
    if len(mods) > 1 or (mods and mods[0].object != r):
        raise ValueError("expected at most one armature modifier targeting this rig")
    if obj.parent == r and obj.parent_type == "BONE":
        raise ValueError("a bone-parented mesh would be transformed twice")
    deform = {b.name for b in r.data.bones if b.use_deform}
    existing = [g for g in obj.vertex_groups if g.name in deform]
    if any(g.lock_weight for g in existing):
        raise ValueError("unlock the affected vertex groups before rebinding")
    n = len(obj.data.vertices)
    groups = (
        _distance_batches(obj, r, names, limit, falloff)
        if weights is None
        else _batches(weights, n, names, limit)
    )
    if parent and obj.parent is None:
        _check_parent(obj, r)
        if parent_inverse is None:
            bpy.context.view_layer.update()
            inverse = r.matrix_world.inverted()
        else:
            inverse = parent_inverse
            if (
                not isinstance(inverse, Matrix)
                or len(inverse) != 4
                or len(inverse[0]) != 4
                or not all(isfinite(x) for row in inverse for x in row)
                or inverse.determinant() == 0.0
            ):
                raise ValueError("parent_inverse must be an invertible, finite 4x4 Matrix")
        obj.parent = r
        obj.matrix_parent_inverse = inverse
    clear = list(range(n)) if existing else ()
    for g in existing:
        if g.name in groups:
            g.remove(clear)
        else:
            obj.vertex_groups.remove(g)
    for name, batches in groups.items():
        vg = obj.vertex_groups.get(name) or obj.vertex_groups.new(name=name)
        add = vg.add
        for w, indices in batches:
            add(indices, w, "REPLACE")
    mod = mods[0] if mods else obj.modifiers.new("BP.Skin", "ARMATURE")
    mod.object = r
    mod.use_vertex_groups = True
    mod.use_bone_envelopes = False
    mod.use_deform_preserve_volume = bool(preserve_volume)
    return mod


def rigid(obj, r, bone):
    """Attach an unparented rigid part to a posed joint, keeping world coordinates."""
    p = _pose(r, bone)
    _check_parent(obj, r)
    if obj.parent is not None or any(m.type == "ARMATURE" for m in obj.modifiers):
        raise ValueError("expected a free part without an armature modifier")
    if p.bone.use_relative_parent:
        raise ValueError("relative bone parenting is not supported")
    bpy.context.view_layer.update()
    # Blender's ordinary bone-parent transform is located at the bone tail.
    parent_world = r.matrix_world @ p.matrix @ Matrix.Translation((0.0, p.bone.length, 0.0))
    inverse = parent_world.inverted()
    obj.parent, obj.parent_type, obj.parent_bone = r, "BONE", bone
    obj.matrix_parent_inverse = inverse
    return obj


def corrective(obj, r, bone, name, deltas, *, axis="X", start=0.0, end=pi / 2):
    """Add a relative shape key using sparse mesh-local pre-skin deltas.

    Activation is linear between two signed twist angles about a local axis.
    """
    _mesh(obj, r, edit=True)
    _pose(r, bone)
    _axis(axis)
    _name(name)
    if not (-pi <= start <= pi and -pi <= end <= pi) or abs(end - start) < 1e-6:
        raise ValueError("choose distinct start and end angles within [-pi, pi]")
    if not deltas or any(type(i) is not int or not 0 <= i < len(obj.data.vertices) for i in deltas):
        raise ValueError("expected a nonempty mapping of mesh vertex indices to offsets")
    offsets = {i: _point(delta) for i, delta in deltas.items()}
    keys = obj.data.shape_keys
    if name == "Basis" or (keys and (not keys.use_relative or name in keys.key_blocks)):
        raise ValueError("use a new name and relative shape keys")
    if not keys:
        obj.shape_key_add(name="Basis", from_mix=False)
    key = obj.shape_key_add(name=name, from_mix=False)
    for i, delta in offsets.items():
        key.data[i].co += delta
    expr = f"min(max((angle-({float(start)!r}))/({float(end - start)!r}),0.0),1.0)"
    _twist_driver(key.driver_add("value"), r, bone, axis, expr)
    return key


def audit(obj, r, *, max_influences=4, tolerance=1e-5):
    """Inspect actual deform weights, ignoring unrelated mask groups."""
    _mesh(obj, r)
    limit = _limit(max_influences)
    if not isfinite(tolerance) or not 0 <= tolerance < 1:
        raise ValueError("expected a finite weight tolerance in [0,1)")
    names = set(_bones(r, None))
    indices = {g.index for g in obj.vertex_groups if g.name in names}
    missing = excessive = invalid = highest = 0
    error = 0.0
    for v in obj.data.vertices:
        values = [g.weight for g in v.groups if g.group in indices and g.weight != 0.0]
        invalid += int(any(not 0.0 < w <= 1.0 for w in values))
        missing += int(not values)
        excessive += int(len(values) > limit)
        highest = max(highest, len(values))
        error = max(error, abs(sum(values) - 1.0))
    active = any(
        m.type == "ARMATURE" and m.object == r and m.show_viewport and m.use_vertex_groups
        for m in obj.modifiers
    )
    return dict(
        ok=active and not (invalid or missing or excessive) and error <= tolerance,
        vertices=len(obj.data.vertices),
        unweighted=missing,
        over_limit=excessive,
        invalid=invalid,
        max_influences=highest,
        max_sum_error=error,
        active=active,
    )
