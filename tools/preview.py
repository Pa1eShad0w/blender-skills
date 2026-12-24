"""Render a source .blend loop as lossless numbered PNGs or encode a frame set with Blender VSE.

Use in a new factory-startup background process. The source file is never saved.
"""

from pathlib import Path
import argparse
import math
import sys
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples import studio


def fit(scene, margin, count):
    """Fit all visible asset vertices over the entire arc, using one fixed camera scale."""
    cam = scene.camera
    if cam.data.type != "ORTHO" or not 0 < margin < 0.5:
        raise ValueError("fit expects an orthographic camera and 0 < margin < .5")
    frame = np.asarray(cam.data.view_frame(scene=scene))
    half = (frame[:, :2].max(axis=0) - frame[:, :2].min(axis=0)) * (0.5 - margin)
    objects = [o for o in scene.objects if o.type == "MESH" and o.get("bp_part")]
    if not objects:
        raise ValueError("fit requires meshes with bp_part ids")
    extent = np.zeros(2)
    initial = scene.frame_current, scene.frame_subframe
    try:
        for f in range(1, count + 1):
            scene.frame_set(f)
            graph = bpy.context.evaluated_depsgraph_get()
            view = cam.matrix_world.inverted()
            for src in objects:
                obj = src.evaluated_get(graph)
                m = np.asarray(view @ obj.matrix_world)
                verts = obj.data.vertices
                loc = np.empty(len(verts) * 3, dtype=np.float32)
                verts.foreach_get("co", loc)
                points = loc.reshape(-1, 3) @ m[:2, :3].T + m[:2, 3]
                extent = np.maximum(extent, np.abs(points).max(axis=0))
        cam.data.ortho_scale *= max(1.0, float((extent / half).max()))
        print("FIT", len(objects), count, "half-extent", extent, "scale", cam.data.ortho_scale, flush=True)
    finally:
        scene.frame_set(initial[0], subframe=initial[1])


def render(opt):
    if not opt.source or not opt.source.is_file():
        raise ValueError("pass a source .blend")
    bpy.ops.wm.open_mainfile(filepath=str(opt.source.resolve()), use_scripts=False)
    scene = bpy.context.scene
    cam = scene.camera
    if not cam:
        raise ValueError("no active camera")
    render = scene.render
    height = 2 * round(opt.width * render.resolution_y / render.resolution_x / 2)
    view = (scene.view_settings.view_transform, scene.view_settings.look, scene.view_settings.exposure)
    studio.configure(scene, gpu=opt.gpu, width=opt.width, height=height, samples=opt.samples)
    scene.view_settings.view_transform, scene.view_settings.look, scene.view_settings.exposure = view
    render.use_persistent_data = True
    render.film_transparent = False
    render.use_file_extension = True
    render.image_settings.compression = 15
    if opt.no_lines:
        render.use_freestyle = False
    if opt.arc or opt.turntable:
        # Orbit around the intersection of the optical axis and Y=0. No 2D warp.
        forward = cam.matrix_world.to_quaternion() @ Vector((0, 0, -1))
        if abs(forward.y) < 1e-6 or cam.parent or cam.constraints:
            raise ValueError("orbit needs a free camera looking toward the XZ plane")
        center = cam.location - forward * (cam.location.y / forward.y)
        origin = cam.location - center
        from mathutils import Matrix

        for f in range(1, opt.count + 2):
            t = 2 * math.pi * (f - 1) / opt.count
            theta = (t - 0.46 * math.sin(t)) if opt.turntable else math.radians(opt.arc) * math.sin(t) ** 3
            delta = Matrix.Rotation(theta, 3, "Z") @ origin
            delta.z += (1.0 - math.cos(2 * t)) * (0.17 if opt.turntable else 0.34)
            cam.location = center + delta
            cam.rotation_euler = (-delta).to_track_quat("-Z", "Y").to_euler("XYZ", cam.rotation_euler)
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_euler", frame=f)
    if opt.margin:
        fit(scene, opt.margin, opt.count)
    render.filepath = str(opt.frames / "frame-####")
    render.use_overwrite = opt.overwrite
    scene.frame_start, scene.frame_end = opt.start, opt.end or opt.count
    scene.frame_step = opt.step
    bpy.ops.render.render(animation=True)


def encode(opt):
    from struct import unpack

    movie = opt.encode.resolve()
    if movie.exists() and not opt.overwrite:
        raise FileExistsError(movie)
    if movie.suffix.lower() != ".mp4":
        raise ValueError("choose a .mp4 filename")
    files = [opt.frames / f"frame-{i:04d}.png" for i in range(1, opt.count + 1)]
    size = None
    for path in files:
        with path.open("rb") as f:
            header = f.read(24)
        wh = unpack(">II", header[16:])
        if header[:8] != b"\x89PNG\r\n\x1a\n" or (size and wh != size):
            raise ValueError(f"inconsistent frame {path}")
        size = wh
    movie.parent.mkdir(exist_ok=True, parents=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    r = s.render
    r.resolution_x, r.resolution_y = size
    r.resolution_percentage = 100
    s.view_settings.view_transform = "Standard"
    s.view_settings.look = "None"
    r.fps = opt.fps
    s.frame_start, s.frame_end = 1, opt.count
    seq = s.sequence_editor_create()
    strip = seq.strips.new_image("Poses", str(files[0]), channel=1, frame_start=1)
    for path in files[1:]:
        strip.elements.append(path.name)
    strip.frame_final_duration = opt.count
    r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"
    r.ffmpeg.codec = "H264"
    r.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    r.ffmpeg.ffmpeg_preset = "GOOD"
    r.filepath = str(movie)
    r.use_file_extension = False
    bpy.ops.render.render(animation=True)
    if not movie.is_file() or movie.stat().st_size < 1024:
        raise ValueError("missing movie")


def main():
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("launch with blender -b --factory-startup")
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path)
    p.add_argument("--frames", type=Path, required=True)
    p.add_argument("--encode", type=Path)
    p.add_argument("--width", type=int, default=960)
    p.add_argument("--count", type=int, default=72)
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--end", type=int)
    p.add_argument("--step", type=int, default=1)
    camera = p.add_mutually_exclusive_group()
    camera.add_argument(
        "--arc", type=float, default=0, help="swing around the frontal shot by this many degrees"
    )
    camera.add_argument("--turntable", action="store_true", help="one continuous 360 degree orbit")
    p.add_argument(
        "--margin", type=float, default=0.0, help="fit the full sequence with a minimum margin fraction"
    )
    p.add_argument("--gpu", action="store_true")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--no-lines", action="store_true")
    opt = p.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if (
        not 1 <= opt.start <= (opt.end if opt.end is not None else opt.count) <= opt.count
        or opt.width < 4
        or opt.width % 2
        or opt.step <= 0
        or opt.samples < 1
        or opt.fps < 1
    ):
        p.error("use an even width, positive step and in-range start/end")
    opt.frames = opt.frames.resolve()
    if opt.encode:
        encode(opt)
    else:
        opt.frames.mkdir(exist_ok=True, parents=True)
        render(opt)


if __name__ == "__main__":
    main()
