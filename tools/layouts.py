"""Read saved examples and write UV inspection sheets alongside them."""

from pathlib import Path
import argparse
import sys
import json
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_primitives import layout, live

if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("start a new background Blender")
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("build"))
    parser.add_argument("--force", action="store_true")
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    for key in live.RECIPES:
        stem = options.out.resolve() / key
        bpy.ops.wm.open_mainfile(filepath=str(stem.with_suffix(".blend")), use_scripts=False)
        a = live.find(key.title())
        islands = layout.write_svg(a.collection, stem.with_suffix(".uv.svg"), overwrite=options.force)
        result = json.loads(stem.with_suffix(".json").read_text(encoding="utf8"))["assets"][key]
        assert islands == result["atlas"]["islands"]
        print("PASS", key, islands)
