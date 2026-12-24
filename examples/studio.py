"""A compact, texture-free Cycles light stage for preview files."""

from mathutils import Vector
import bpy


def configure(scene, *, gpu=False, samples=12, width=900, height=1024):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    if gpu:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                prefs.compute_device_type = backend
                prefs.refresh_devices()
            except (TypeError, RuntimeError):
                continue
            if not any(d.type == backend for d in prefs.devices):
                continue
            for d in prefs.devices:
                d.use = d.type == backend
            scene.cycles.device = "GPU"
            break
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.sample_clamp_indirect = 3.0
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.12


def stage(center, span, eye, *, ground=True):
    scene = bpy.context.scene
    col = bpy.data.collections.new("Studio")
    scene.collection.children.link(col)
    scene.world = bpy.data.worlds.new("Skylight")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.6, 0.77, 1.0, 1.0)
    bg.inputs["Strength"].default_value = 0.48

    def aim(data, origin):
        obj = bpy.data.objects.new(data.name, data)
        col.objects.link(obj)
        obj.location = origin
        obj.rotation_euler = (Vector(center) - Vector(origin)).to_track_quat("-Z", "Y").to_euler()
        return obj

    cam = bpy.data.cameras.new("Portrait")
    cam.type = "ORTHO"
    cam.ortho_scale = span
    scene.camera = aim(cam, eye)
    for name, position, power, size, color in (
        ("Softbox", (-3.0, -4.0, 6.4), 570.0, 4.0, (1.0, 0.86, 0.72)),
        ("Bounce", (3.6, -2.0, 3.0), 210.0, 3.8, (0.65, 0.85, 1.0)),
        ("Edge", (1.0, 2.7, 4.6), 690.0, 2.3, (1.0, 0.82, 0.57)),
    ):
        light = bpy.data.lights.new(name, "AREA")
        light.shape = "DISK"
        light.energy, light.size, light.color = power, size, color
        aim(light, position)
    if ground:
        mesh = bpy.data.meshes.new("Studio.Floor")
        mesh.from_pydata(
            [(-100, -100, -0.002), (100, -100, -0.002), (100, 100, -0.002), (-100, 100, -0.002)],
            [],
            [[0, 1, 2, 3]],
        )
        floor = bpy.data.objects.new("Floor", mesh)
        col.objects.link(floor)
        mat = bpy.data.materials.new("Warm porcelain")
        mat.diffuse_color = (0.65, 0.63, 0.58, 1.0)
        mat.roughness = 0.92
        mesh.materials.append(mat)
    # Keep light and camera widgets out of the opening viewport.
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.region_3d.view_perspective = "CAMERA"
                space.overlay.show_overlays = False
                space.shading.color_type = "MATERIAL"
                space.shading.show_cavity = True
                space.shading.cavity_type = "WORLD"
    return scene.camera
