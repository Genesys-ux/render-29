import sys
import os
import math
import bpy
from mathutils import Vector

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import v12_config as cfg


def setup_cycles_cpu(samples=20, width=640, height=640):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    except Exception:
        pass
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 10
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.use_motion_blur = False


def make_temp_camera(loc, target, lens=38.0):
    cam_data = bpy.data.cameras.new("_PrevCamData")
    cam_data.lens = lens
    cam_data.clip_start = 0.005
    cam_data.clip_end = 100.0
    cam_obj = bpy.data.objects.new("_PrevCam", cam_data)
    bpy.context.scene.collection.objects.link(cam_obj)
    cam_obj.location = Vector(loc)
    direction = Vector(target) - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    bpy.context.scene.camera = cam_obj
    return cam_obj


def add_temp_studio_lights():
    lights = []
    specs = [
        ("_TmpKey", (1.2, -1.1, 0.9), (1.0, 0.92, 0.85), 220.0, 1.0),
        ("_TmpRim", (-1.3, 0.5, 0.6), (0.35, 0.78, 1.0), 180.0, 0.9),
        ("_TmpFill", (-0.8, -1.2, 0.3), (0.85, 0.92, 1.0), 110.0, 1.2),
        ("_TmpUnder", (0.0, -0.1, -0.9), (0.55, 0.78, 1.0), 80.0, 1.0),
    ]
    for name, loc, col, energy, size in specs:
        ldata = bpy.data.lights.new(name, type='AREA')
        ldata.color = col
        ldata.energy = energy
        ldata.size = size
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.scene.collection.objects.link(lobj)
        lobj.location = Vector(loc)
        lobj.rotation_euler = (Vector((0, 0, 0.1)) - lobj.location).to_track_quat('-Z', 'Y').to_euler()
        lights.append(lobj)
    world = bpy.context.scene.world
    if world is None:
        world = bpy.data.worlds.new("_TmpWorld")
        bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = next((n for n in nt.nodes if n.type == 'BACKGROUND'), None)
    if bg:
        bg.inputs[0].default_value = (0.08, 0.10, 0.14, 1.0)
        bg.inputs[1].default_value = 0.65
    return lights


def render_clay():
    setup_cycles_cpu(samples=18, width=640, height=640)
    add_temp_studio_lights()

    clay_mat = bpy.data.materials.new("_ClayMat")
    clay_mat.use_nodes = True
    nt = clay_mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    bsdf.inputs["Base Color"].default_value = (0.62, 0.66, 0.72, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.42
    bsdf.inputs["Metallic"].default_value = 0.15

    ghost_mat = bpy.data.materials.new("_ClayGhost")
    ghost_mat.use_nodes = True
    nt_g = ghost_mat.node_tree
    nt_g.nodes.clear()
    out = nt_g.nodes.new("ShaderNodeOutputMaterial")
    mix = nt_g.nodes.new("ShaderNodeMixShader")
    tr = nt_g.nodes.new("ShaderNodeBsdfTransparent")
    gl = nt_g.nodes.new("ShaderNodeBsdfPrincipled")
    gl.inputs["Base Color"].default_value = (0.55, 0.85, 1.0, 1.0)
    gl.inputs["Roughness"].default_value = 0.1
    lw = nt_g.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    cr = nt_g.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.0
    cr.color_ramp.elements[0].color = (0.05, 0.05, 0.05, 1.0)
    cr.color_ramp.elements[1].position = 1.0
    cr.color_ramp.elements[1].color = (0.45, 0.45, 0.45, 1.0)
    nt_g.links.new(lw.outputs["Fresnel"], cr.inputs["Fac"])
    nt_g.links.new(cr.outputs["Color"], mix.inputs["Fac"])
    nt_g.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt_g.links.new(gl.outputs["BSDF"], mix.inputs[2])
    nt_g.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        if "Gas_Cyl_" in obj.name or "SparkArc_" in obj.name or "Flow_" in obj.name:
            obj.hide_render = True
            continue
        obj.data.materials.clear()
        if "Ghost" in obj.name:
            obj.data.materials.append(ghost_mat)
            obj.visible_shadow = False
        else:
            obj.data.materials.append(clay_mat)

    views = [
        ("phase1_front.png", (0.0, -1.25, 0.14), (0.0, -0.05, 0.10), 42.0),
        ("phase1_left.png", (-1.15, -0.05, 0.22), (0.0, 0.0, 0.12), 40.0),
        ("phase1_three_quarter.png", (-0.98, -1.12, 0.45), (0.0, 0.0, 0.12), 38.0),
        ("phase1_cyl1_macro.png", (-0.42, -0.34, 0.23), (-0.10, -0.29, 0.17), 55.0),
    ]
    for fname, loc, tgt, lens in views:
        cam = make_temp_camera(loc, tgt, lens)
        bpy.context.scene.render.filepath = os.path.join(cfg.PREVIEWS_DIR, fname)
        bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(cam, do_unlink=True)


def render_shaded():
    setup_cycles_cpu(samples=22, width=640, height=640)
    # Add temporary studio fill lights if Phase 4 lights aren't built yet
    if not any(o.type == 'LIGHT' and o.name.startswith("Studio_") for o in bpy.data.objects):
        add_temp_studio_lights()

    # Temporarily show a sample 4-stroke glow in Cyl 1 and 3 for visual check if no drivers yet
    views = [
        ("phase2_three_quarter.png", (-0.98, -1.12, 0.45), (0.0, 0.0, 0.12), 38.0),
        ("phase2_left_cutaway.png", (-1.08, -0.08, 0.20), (-0.04, 0.0, 0.12), 42.0),
        ("phase2_front_timing.png", (-0.28, -1.05, 0.16), (0.0, -0.35, 0.10), 45.0),
        ("phase2_cyl1_macro.png", (-0.40, -0.34, 0.22), (-0.10, -0.29, 0.17), 58.0),
    ]
    for fname, loc, tgt, lens in views:
        cam = make_temp_camera(loc, tgt, lens)
        bpy.context.scene.render.filepath = os.path.join(cfg.PREVIEWS_DIR, fname)
        bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(cam, do_unlink=True)


def render_strokes():
    setup_cycles_cpu(samples=22, width=512, height=512)
    if not any(o.type == 'LIGHT' and o.name.startswith("Studio_") for o in bpy.data.objects):
        add_temp_studio_lights()

    cam = make_temp_camera((-0.36, -0.36, 0.21), (-0.09, -0.29, 0.17), 62.0)
    frames = [
        (155, "phase3_stroke_1_intake.png"),
        (240, "phase3_stroke_2_compression.png"),
        (272, "phase3_stroke_3_power.png"),
        (365, "phase3_stroke_4_exhaust.png"),
    ]
    for fr, fname in frames:
        bpy.context.scene.frame_set(fr)
        bpy.context.scene.render.filepath = os.path.join(cfg.PREVIEWS_DIR, fname)
        bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)


def render_beats(extra_frames=None):
    # Use scene's actual camera, lighting, compositor, and 9:16 aspect!
    setup_cycles_cpu(samples=26, width=432, height=768)
    scene = bpy.context.scene
    cam = bpy.data.objects.get("Cam_V12_Master")
    if cam is not None:
        scene.camera = cam
    scene.use_nodes = True

    if extra_frames:
        frames = [int(x) for x in extra_frames]
    else:
        frames = [20, 65, 175, 272, 560, 880, 1020, 1230, 1485, 1780]

    for fr in frames:
        scene.frame_set(fr)
        scene.render.filepath = os.path.join(cfg.PREVIEWS_DIR, f"phase4_beat_f{fr:04d}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else ["clay"]
    mode = args[0]
    if mode == "clay":
        render_clay()
    elif mode == "shaded":
        render_shaded()
    elif mode == "strokes":
        render_strokes()
    elif mode == "beats":
        render_beats(args[1:] if len(args) > 1 else None)
    else:
        raise ValueError(f"Unknown preview mode: {mode}")
    print(f"PREVIEW_DONE:{mode}")
