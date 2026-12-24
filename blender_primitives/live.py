"""Convenience entry points for Blender's Python console and the local Blender MCP."""

from importlib import import_module
from math import isfinite

import bpy
from . import animation, asset, rig

RECIPES = ("beacon", "ember", "piper", "sleepy")


def generate(key, *, location=(0.0, 0.0, 0.0), name=None):
    """Build in an isolated collection. No file load, timeline reset, preferences or save."""
    if key not in RECIPES:
        raise ValueError(f"choose one of {RECIPES}")
    if len(location) != 3 or not all(map(isfinite, location)):
        raise ValueError("expected a finite 3D location")
    from examples import common, ink

    recipe = import_module("examples." + key)
    with asset.build(name or key.title()) as a:
        palette = (ink if key == "sleepy" else common).palette()
        recipe.create(a, palette)
        # The shared example palette also contains swatches used only by
        # other characters. Only dispose of this call's unused new materials.
        for mat in palette.values():
            if not mat.users:
                bpy.data.materials.remove(mat)
        for part in a.meshes:
            for mod in part.modifiers:
                if mod.type == "ARMATURE":
                    mod.use_deform_preserve_volume = False
        a.finish(resolution=4096 if key == "sleepy" else 2048)
        a.rig.location = location
        bpy.context.view_layer.update()
        for report in (rig.audit(a.rig), animation.audit(a.rig)):
            if not report["ok"]:
                raise ValueError(report["errors"])
        a.collection["bp_recipe"] = key
    return a


def find(collection_name):
    """Reconstruct handles from a saved or newly generated direct collection."""
    col = bpy.data.collections[collection_name]
    rigs = [o for o in col.objects if o.type == "ARMATURE"]
    if len(rigs) > 1 or "bp_asset" not in col:
        raise ValueError("expected a BP asset collection with at most one skeleton")
    parts = {}
    for obj in col.objects:
        if obj.type != "MESH":
            continue
        tag = obj.get("bp_part")
        if not tag or tag in parts:
            raise ValueError(f"missing or duplicate part id on {obj.name}")
        parts[tag] = obj
    return asset.Asset(col["bp_asset"], col, rigs[0] if rigs else None, parts)


def summary(a):
    """Small, serializable MCP response; query a.parts for the full detail."""
    return {
        "collection": a.collection.name,
        "meshes": len(a.parts),
        "rig": a.rig.name if a.rig else None,
        "bones": len(a.rig.data.bones) if a.rig else 0,
        "action": a.rig.animation_data.action.name
        if a.rig and a.rig.animation_data and a.rig.animation_data.action
        else None,
        "atlas": a.collection.get("bp_resolution"),
    }
