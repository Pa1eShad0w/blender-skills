"""Material library and short names local to the three demonstration recipes."""

from math import radians
from blender_primitives import geometry as geo, drawing, surface, motion


def palette():
    # A common linear-light response; distinct specular and cel treatment per material.
    specs = {
        # sRGB     metal rough cel  rim   emission
        "ink": ("1e182b", 0, 0.70, 0.78, 0.02, 0),
        "rubber": ("172536", 0.06, 0.52, 0.29, 0.06, 0),
        "blue": ("244663", 0.08, 0.52, 0.56, 0.13, 0),
        "coat": ("146073", 0.12, 0.47, 0.54, 0.10, 0),
        "mint": ("6ccfc4", 0.14, 0.35, 0.5, 0.16, 0),
        "milk": ("fff1ce", 0.04, 0.48, 0.61, 0.15, 0),
        "paper": ("fff9ef", 0, 0.59, 0.72, 0.08, 0),
        "white": ("fffeee", 0, 0.25, 0.05, 0.04, 0.9),
        "brass": ("ffb451", 0.83, 0.30, 0.14, 0.06, 0),
        "copper": ("bb6339", 0.68, 0.35, 0.18, 0.06, 0),
        "chrome": ("aac4cf", 0.88, 0.25, 0.08, 0.04, 0),
        "flame": ("e84b25", 0.09, 0.43, 0.59, 0.10, 0),
        "vermilion": ("a72320", 0.10, 0.52, 0.58, 0.09, 0),
        "gold": ("ff982e", 0, 0.39, 0.59, 0.11, 0),
        "lamp": ("83fff1", 0.08, 0.24, 0.05, 0.10, 1.75),
        "glass": ("0b4357", 0.48, 0.17, 0.15, 0.14, 0),
        "skin": ("ffd2ab", 0, 0.65, 0.76, 0.07, 0),
        "blush": ("f48067", 0, 0.62, 0.80, 0.06, 0),
        "hair": ("3a2734", 0, 0.45, 0.67, 0.10, 0),
        "lock": ("633639", 0.03, 0.41, 0.67, 0.13, 0),
        "shine": ("b36650", 0.04, 0.44, 0.68, 0.11, 0),
        "fox": ("f5772d", 0, 0.67, 0.71, 0.14, 0),
        "fur": ("843531", 0, 0.65, 0.67, 0.13, 0),
    }
    return {
        k: surface.surface(
            "Field." + k,
            color,
            metallic=m,
            roughness=ro,
            cel=cel,
            rim=rim,
            emission=e,
            shadow=(0.75, 0.46, 0.45) if k == "skin" else (0.48, 0.55, 0.71),
        )
        for k, (color, m, ro, cel, rim, e) in specs.items()
    }


class Parts:
    def __init__(self, asset, materials, *, rigid=False):
        self.asset, self.mats, self.rigid = asset, materials, rigid

    def __call__(self, name, kind, material, bone, *args, **options):
        return self.asset.part(
            name, kind, *args, bone=bone, rigid=self.rigid, mat=self.mats[material], **options
        )

    def oval(self, name, material, bone, center, radii, n=20):
        return self(name, geo.ellipsoid, material, bone, center, radii, segments=n, rings=n // 2)

    def rod(self, name, material, bone, a, b, r, n=20):
        return self(name, geo.cylinder, material, bone, a, b, r, segments=n)

    def band(self, name, material, bone, a, b, radius, hole, n=32):
        return self(name, geo.bushing, material, bone, a, b, radius, hole, segments=n)

    def sweep(self, name, material, bone, points, radii, n=20, **kw):
        return self(name, geo.sweep, material, bone, points, radii, segments=n, **kw)

    def line(self, name, material, bone, controls, widths, **kw):
        return self(name, drawing.stroke, material, bone, controls, widths, **kw)

    def turned(self, name, material, bone, origin, profile, axis=(0, 0, 1), n=32):
        return self(name, drawing.lathe, material, bone, profile, origin=origin, axis=axis, segments=n)

    def plate(self, name, material, bone, center, contour, depth, **kw):
        return self(name, drawing.plate, material, bone, contour, depth, center=center, **kw)


def pose(r, name, keys, *, local=False):
    motion.beats(
        r, name, [(f, tuple(map(radians, xyz))) for f, xyz in keys], space="LOCAL" if local else "REST"
    )
