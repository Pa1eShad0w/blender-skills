"""Scoped construction, stable part IDs, and validation for newly authored assets."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from math import isfinite

import bpy

from . import geometry, rig, skin, surface, uv

# Only main-thread bpy writes are supported. Keep transient ownership out of
# ID properties so saving/reopening a file never revives a stale session UID.
_action_scopes = []


def _remember_action(owner, action):
    """Record clips for all enclosing builds, including inactive fake-user clips."""
    for scope in _action_scopes:
        scope[action.session_uid] = owner.session_uid


@dataclass
class Asset:
    name: str
    collection: bpy.types.Collection
    rig: bpy.types.Object | None = None
    parts: dict = field(default_factory=dict)
    _parent_inverse: object = field(default=None, init=False, repr=False)

    @property
    def meshes(self):
        return list(self.parts.values())

    def skeleton(self, bones):
        if self.rig is not None:
            raise ValueError("one skeleton per asset")
        self.rig = rig.armature(self.name + ".Rig", bones, collection=self.collection)
        self.rig["bp_asset"] = self.name
        return self.rig

    @contextmanager
    def batch(self):
        """Cache the rig inverse only while its object transform stays constant."""
        if self.rig is None or self._parent_inverse is not None:
            raise RuntimeError("create a skeleton first and do not nest batches")
        layer = bpy.context.view_layer
        layer.update()
        world = self.rig.matrix_world.copy()
        self._parent_inverse = world.inverted()
        try:
            yield self
            layer.update()
            if self.rig.matrix_world != world:
                raise ValueError("armature object transform changed during a static bind batch")
        finally:
            self._parent_inverse = None

    def part(self, tag, op, *args, mat=None, bone=None, rigid=False, **kwargs):
        """op(name, *args, collection=..., **kwargs) must create a fresh Mesh object."""
        if not isinstance(tag, str) or not tag.strip() or tag in self.parts:
            raise ValueError(f"empty or duplicate part id {tag!r}")
        if rigid and not isinstance(bone, str):
            raise ValueError("rigid part requires one bone name")
        if bone is not None and self.rig is None:
            raise ValueError("create the skeleton before binding parts")
        obj = op(self.name + "." + tag, *args, collection=self.collection, **kwargs)
        if obj.type != "MESH" or obj.name not in self.collection.objects or obj.get("bp_part"):
            raise ValueError("part must return a new mesh in this asset")
        obj["bp_part"] = tag
        obj["bp_asset"] = self.name
        obj["bp_operation"] = getattr(op, "__name__", type(op).__name__)
        self.parts[tag] = obj
        if mat is not None:
            surface.assign(obj, mat)
        if bone is not None:
            if rigid:
                skin.rigid(obj, self.rig, bone)
            else:
                skin.bind(
                    obj,
                    self.rig,
                    bone(obj) if callable(bone) else bone,
                    parent_inverse=self._parent_inverse,
                )
        return obj

    def finish(self, *, resolution=2048, padding_px=4, require_skin=True):
        """Pack once, then independently check the resulting data."""
        meshes = self.meshes
        # Packing operates on registered parts, while audit inspects the collection.
        issues = uv._asset_layer_errors(dict.fromkeys([*meshes, *self.collection.objects]))
        if issues:
            raise ValueError(issues[0])
        uv.pack_atlas(meshes, resolution=resolution, padding_px=padding_px)
        self.collection["bp_resolution"] = resolution
        self.collection["bp_padding_px"] = padding_px
        result = audit(self.collection, require_skin=require_skin)
        if not result["ok"]:
            raise ValueError(f"{self.name}: " + "; ".join(result["errors"][:8]))
        return result


def _owned_tree(root, previous):
    """Only newly linked children without a surviving owner belong to this build."""
    owned = {root.session_uid: root}
    counts = {}
    pending = [root]
    while pending:
        for child in pending.pop().children:
            uid = child.session_uid
            if uid in previous or uid in owned:
                continue
            counts[uid] = counts.get(uid, 0) + 1
            # A child can be linked through several paths in the same failed
            # subtree. Preserve it if it also has a parent, instance or user outside.
            if counts[uid] == child.users:
                owned[uid] = child
                pending.append(child)
    return owned


def _rollback(col, old_cols, old_objects, pools, baseline, clips):
    owned = _owned_tree(col, old_cols)
    removed = set()
    for obj in list(col.all_objects):
        uid = obj.session_uid
        if uid in old_objects or any(c.session_uid not in owned for c in obj.users_collection):
            continue
        if obj.animation_data and obj.animation_data.action:
            clips.setdefault(obj.animation_data.action.session_uid, uid)
        removed.add(uid)
        bpy.data.objects.remove(obj, do_unlink=True)
    for sub in reversed(tuple(owned.values())):
        bpy.data.collections.remove(sub)
    for pool, old in zip(pools, baseline):
        for x in list(pool):
            if x.session_uid in old:
                continue
            if isinstance(x, bpy.types.Action):
                # A nested build can create a successful sibling. Its inactive
                # clips look like orphans but must survive our rollback.
                if clips.get(x.session_uid) not in removed:
                    continue
                if x.use_fake_user and x.users == 1:
                    x.use_fake_user = False
            if x.users == 0:
                pool.remove(x)


@contextmanager
def build(name, *, parent=None):
    """Create an isolated collection. On failure discard owned objects and orphan data.

    Operate in Object mode. Do not move existing objects into this collection.
    This is not an undo wrapper for edits to external data blocks.
    """
    ctx = bpy.context
    if ctx.mode != "OBJECT":
        raise RuntimeError("start a build in Object mode")
    if not isinstance(name, str) or not name.strip() or "\x00" in name or len(name.encode()) > 55:
        raise ValueError("asset names require 1..55 UTF-8 bytes without NUL")
    parent = ctx.scene.collection if parent is None else parent
    if not isinstance(parent, bpy.types.Collection) or not parent.is_editable:
        raise ValueError("parent must be an editable collection")
    old_cols = {c.session_uid for c in bpy.data.collections}
    col = bpy.data.collections.new(name)
    try:
        col["bp_asset"] = name
        parent.children.link(col)
    except BaseException:
        bpy.data.collections.remove(col)
        raise
    old_active, selected = ctx.view_layer.objects.active, tuple(ctx.selected_objects)
    frame, sub = ctx.scene.frame_current, ctx.scene.frame_subframe
    pools = (
        bpy.data.meshes,
        bpy.data.armatures,
        bpy.data.actions,
        bpy.data.materials,
        bpy.data.node_groups,
    )
    baseline = [{x.session_uid for x in pool} for pool in pools]
    old_objects = {o.session_uid for o in bpy.data.objects}
    clips = {}
    _action_scopes.append(clips)
    try:
        yield Asset(name, col)
    except BaseException:
        _rollback(col, old_cols, old_objects, pools, baseline, clips)
        raise
    finally:
        _action_scopes.pop()
        if (ctx.scene.frame_current, ctx.scene.frame_subframe) != (frame, sub):
            ctx.scene.frame_set(frame, subframe=sub)
        for obj in ctx.selected_objects:
            if obj not in selected:
                obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        ctx.view_layer.objects.active = old_active


def audit(collection, *, require_skin=True):
    """Verify the base cage, single UV atlas, material slots and bind data without edits."""
    objects = list(collection.objects)
    meshes = [o for o in objects if o.type == "MESH"]
    rigs = [o for o in objects if o.type == "ARMATURE"]
    errors = []
    if not meshes:
        errors.append("empty asset")
    if len(rigs) > 1 or (require_skin and not rigs):
        errors.append(f"expected one skeleton, found {len(rigs)}")
    ids = set()
    counts = dict(
        meshes=len(meshes),
        vertices=0,
        triangles=0,
        bones=sum(len(r.data.bones) for r in rigs),
        max_influences=0,
        max_sum_error=0.0,
        rigid_parts=0,
    )
    for obj in meshes:
        tag = obj.get("bp_part", obj.name)
        if tag in ids:
            errors.append(f"duplicate part {tag}")
        ids.add(tag)
        data = obj.data
        counts["vertices"] += len(data.vertices)
        counts["triangles"] += len(data.loop_triangles)
        shape = geometry.audit(obj, self_intersections=True)
        if not shape["ok"]:
            errors.append(f"{tag} geometry: {shape}")
        if not data.materials or any(
            not m or m.get("bp_profile") != surface.PROFILE for m in data.materials
        ):
            errors.append(f"{tag}: absent or incompatible material")
        if any(p.material_index >= len(data.materials) for p in data.polygons):
            errors.append(f"{tag}: bad material index")
        if not all(isfinite(f) for row in obj.matrix_world for f in row):
            errors.append(f"{tag}: invalid world transform")
        if len(rigs) == 1:
            r = rigs[0]
            if obj.parent_type == "BONE" and obj.parent == r and obj.parent_bone in r.data.bones:
                counts["rigid_parts"] += 1
            elif any(m.type == "ARMATURE" and m.object == r for m in obj.modifiers):
                weights = skin.audit(obj, r)
                for k in ("max_influences", "max_sum_error"):
                    counts[k] = max(counts[k], weights[k])
                if not weights["ok"]:
                    errors.append(f"{tag} skin: {weights}")
            elif require_skin:
                errors.append(f"{tag}: unbound")
    atlas = (
        uv.audit(
            meshes,
            resolution=collection.get("bp_resolution", 2048),
            padding_px=collection.get("bp_padding_px", 0),
        )
        if meshes
        else {}
    )
    issues = uv._asset_layer_errors(meshes)
    if issues:
        atlas["ok"] = False
        atlas["errors"][:0] = issues
    if atlas and not atlas["ok"]:
        errors.append("UV: " + str(atlas["errors"][:5]))
    return {"ok": not errors, "errors": errors, "counts": counts, "atlas": atlas}
