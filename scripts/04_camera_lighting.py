import sys
import os
import math
import bpy
from mathutils import Vector

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import v12_config as cfg


def set_bezier_autoclamped(id_block):
    if id_block and id_block.animation_data and id_block.animation_data.action:
        for fc in id_block.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = 'BEZIER'
                kp.handle_left_type = 'AUTO_CLAMPED'
                kp.handle_right_type = 'AUTO_CLAMPED'


def setup_eevee_next_and_compositor():
    scene = bpy.context.scene

    # Set EEVEE Next defensively (read valid enum items on TypeError if needed)
    try:
        scene.render.engine = 'BLENDER_EEVEE_NEXT'
    except TypeError:
        valid = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
        print("Valid engines:", valid)
        if 'BLENDER_EEVEE_NEXT' in valid:
            scene.render.engine = 'BLENDER_EEVEE_NEXT'
        elif 'BLENDER_EEVEE' in valid:
            scene.render.engine = 'BLENDER_EEVEE'

    # 9:16 Vertical 30 FPS, 1800 frames (60 seconds)
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1920
    scene.render.resolution_percentage = 100
    scene.render.fps = 30
    scene.frame_start = 1
    scene.frame_end = 1800

    # Motion blur & EEVEE Next raytracing
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.35
    if hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "use_raytracing"):
            scene.eevee.use_raytracing = True
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = 32

    # AgX Color Management
    try:
        scene.view_settings.view_transform = 'AgX'
        scene.view_settings.look = 'AgX - Medium High Contrast'
    except Exception:
        pass
    scene.view_settings.exposure = -0.35

    # Compositor Glare/Bloom
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    rl.location = (-300, 0)
    glare = nt.nodes.new("CompositorNodeGlare")
    glare.location = (60, 0)
    valid_glare = [i.identifier for i in glare.bl_rna.properties["glare_type"].enum_items]
    glare.glare_type = 'BLOOM' if 'BLOOM' in valid_glare else 'FOG_GLOW'
    glare.quality = 'HIGH'
    glare.threshold = 3.20
    glare.mix = -0.78
    glare.size = 6
    comp = nt.nodes.new("CompositorNodeComposite")
    comp.location = (400, 0)
    nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
    nt.links.new(glare.outputs["Image"], comp.inputs["Image"])

    # Output path (MP4 H264 if available, fallback PNG)
    os.makedirs(cfg.RENDERS_DIR, exist_ok=True)
    scene.render.filepath = os.path.join(cfg.RENDERS_DIR, "v12_engine_60s.mp4")
    try:
        scene.render.image_settings.file_format = 'FFMPEG'
        scene.render.ffmpeg.format = 'MPEG4'
        scene.render.ffmpeg.codec = 'H264'
        scene.render.ffmpeg.constant_rate_factor = 'HIGH'
    except Exception:
        scene.render.image_settings.file_format = 'PNG'
        scene.render.filepath = os.path.join(cfg.RENDERS_DIR, "frame_")


def setup_studio_lighting():
    # Remove any old Studio_ or _Tmp lights
    for obj in list(bpy.data.objects):
        if obj.type == 'LIGHT' and (obj.name.startswith("Studio_") or obj.name.startswith("_Tmp")):
            bpy.data.objects.remove(obj, do_unlink=True)

    col_lights = cfg.ensure_collection("05_Lighting_Camera")
    aim_pt = Vector((0.0, 0.0, 0.12))

    specs = [
        ("Studio_Rim_Left_Cyan", (-1.35, 0.45, 0.65), (0.14, 0.78, 1.0), 115.0, 'SQUARE', 0.90, 0.90),
        ("Studio_Key_Right_Amber", (1.25, -1.05, 0.85), (1.0, 0.72, 0.42), 150.0, 'SQUARE', 1.10, 1.10),
        ("Studio_Overhead_Softbox", (0.0, -0.05, 1.45), (0.88, 0.94, 1.0), 75.0, 'RECTANGLE', 0.45, 1.35),
        ("Studio_UnderCrank_Bounce", (0.0, -0.12, -0.88), (0.35, 0.68, 1.0), 55.0, 'SQUARE', 0.90, 0.90),
        ("Studio_Front_Fill_Soft", (-0.65, -1.35, 0.25), (0.86, 0.92, 1.0), 35.0, 'SQUARE', 1.15, 1.15),
    ]
    for name, loc, col, energy, shape, sx, sy in specs:
        ldata = bpy.data.lights.new(name, type='AREA')
        ldata.color = col
        ldata.energy = energy
        ldata.shape = shape
        ldata.size = sx
        if shape == 'RECTANGLE':
            ldata.size_y = sy
        lobj = bpy.data.objects.new(name, ldata)
        col_lights.objects.link(lobj)
        lobj.location = Vector(loc)
        lobj.rotation_euler = (aim_pt - lobj.location).to_track_quat('-Z', 'Y').to_euler()


def build_master_camera_choreography():
    col_cam = cfg.ensure_collection("05_Lighting_Camera")

    for name in ("Cam_V12_Master", "Cam_Target_Empty"):
        old = bpy.data.objects.get(name)
        if old:
            bpy.data.objects.remove(old, do_unlink=True)

    tgt = bpy.data.objects.new("Cam_Target_Empty", None)
    tgt.empty_display_type = 'PLAIN_AXES'
    tgt.empty_display_size = 0.06
    col_cam.objects.link(tgt)
    tgt.location = (0.0, 0.0, 0.12)

    cam_data = bpy.data.cameras.new("Cam_V12_Master_Data")
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.005
    cam_data.clip_end = 100.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = tgt
    cam_data.dof.aperture_fstop = 4.0

    cam = bpy.data.objects.new("Cam_V12_Master", cam_data)
    col_cam.objects.link(cam)
    bpy.context.scene.camera = cam

    tr = cam.constraints.new('TRACK_TO')
    tr.target = tgt
    tr.track_axis = 'TRACK_NEGATIVE_Z'
    tr.up_axis = 'UP_Y'

    # Continuous 6-Beat Keyframes: (frame, cam_loc, target_loc, lens_mm, fstop)
    beats = [
        # Beat 1 (0-4s | f1-120): High-Speed Hook & Crash Zoom around spinning pulley into Cutaway
        (1,    (0.48, -1.78, 0.28),  (0.00,  0.00, 0.12), 24.0, 5.6),
        (55,   (-0.24, -0.94, -0.02),(0.02, -0.43, 0.02), 32.0, 4.0),
        (95,   (-0.56, -0.58, 0.22), (-0.08, -0.20, 0.16),44.0, 3.2),
        (120,  (-0.42, -0.36, 0.21), (-0.10, -0.29, 0.17),50.0, 2.8),

        # Beat 2 (4-14s | f120-420): Macro Zoom into Cylinder #1 (4-Stroke Anatomy)
        (165,  (-0.44, -0.38, 0.21), (-0.09, -0.29, 0.17), 48.0, 3.5),
        (240,  (-0.42, -0.37, 0.21), (-0.09, -0.29, 0.18), 58.0, 3.5),
        (272,  (-0.40, -0.36, 0.22), (-0.08, -0.29, 0.19), 62.0, 3.5),
        (365,  (-0.44, -0.38, 0.20), (-0.09, -0.29, 0.16), 54.0, 3.5),
        (420,  (-0.44, -0.38, 0.14), (-0.05, -0.28, 0.06), 44.0, 3.8),

        # Beat 3 (14-26s | f420-780): Whip-tilt down + 270-deg Under-Crank Orbital Tracking
        (465,  (-0.26, -0.24, -0.24),(0.00, -0.10, 0.02), 28.0, 4.0),
        (545,  (-0.30,  0.04, -0.27),(0.00,  0.02, 0.02), 28.0, 4.0),
        (625,  (-0.14,  0.28, -0.26),(0.00,  0.00, 0.02), 28.0, 4.0),
        (705,  ( 0.22,  0.24, -0.25),(0.00,  0.00, 0.02), 28.0, 4.0),
        (780,  ( 0.26, -0.26, -0.22),(0.00, -0.15, 0.02), 28.0, 4.0),

        # Beat 4 (26-38s | f780-1140): Vertical Crane & Timing-Chain + DOHC Cam/Valve Follow-Cam
        (835,  (-0.22, -0.74, 0.00), (0.00, -0.38, 0.08), 32.0, 4.0),
        (900,  (-0.34, -0.68, 0.30), (-0.08, -0.35, 0.24),42.0, 3.8),
        (980,  (-0.56, -0.28, 0.46), (-0.12, -0.14, 0.27),48.0, 3.8),
        (1060, (-0.58,  0.14, 0.50), (-0.12,  0.06, 0.27),54.0, 3.8),
        (1140, (-0.48,  0.48, 0.56), (0.00,  0.04, 0.24), 45.0, 4.5),

        # Beat 5 (38-50s | f1140-1500): True Vertigo Dolly-Zoom Firing-Order Showcase
        (1190, (-0.34, -0.38, 0.54), (-0.03, -0.02, 0.14), 28.0, 5.6),
        (1340, (-0.58, -0.68, 0.98), (-0.03, -0.02, 0.14), 55.0, 5.6),
        (1495, (-0.82, -0.98, 1.42), (-0.03, -0.02, 0.14), 82.0, 5.6),

        # Beat 6 (50-60s | f1500-1800): Hero 360-deg Power Spin & Snap Zoom-Out
        (1575, ( 0.95, -0.65, 0.92), (0.00,  0.00, 0.14), 64.0, 5.6),
        (1650, ( 0.92,  0.85, 0.64), (0.00,  0.00, 0.14), 48.0, 5.6),
        (1720, (-0.98,  0.72, 0.52), (0.00,  0.00, 0.14), 38.0, 5.6),
        (1770, (-1.05, -0.95, 0.44), (0.00, -0.02, 0.12), 35.0, 5.6),
        (1800, (-0.96, -1.08, 0.42), (0.00, -0.02, 0.12), 35.0, 5.6),
    ]

    for fr, cloc, tloc, lens, fstop in beats:
        cam.location = Vector(cloc)
        cam.keyframe_insert(data_path="location", frame=fr)
        tgt.location = Vector(tloc)
        tgt.keyframe_insert(data_path="location", frame=fr)
        cam_data.lens = lens
        cam_data.keyframe_insert(data_path="lens", frame=fr)
        cam_data.dof.aperture_fstop = fstop
        cam_data.keyframe_insert(data_path="dof.aperture_fstop", frame=fr)

    set_bezier_autoclamped(cam)
    set_bezier_autoclamped(tgt)
    set_bezier_autoclamped(cam_data)


def run():
    setup_eevee_next_and_compositor()
    setup_studio_lighting()
    build_master_camera_choreography()

    bpy.context.scene.frame_set(272)
    bpy.ops.wm.save_as_mainfile(filepath=cfg.BLEND_PATH)
    print(f"PHASE4_DONE: Engine={bpy.context.scene.render.engine}, Res=1080x1920, Frames=1-1800, Saved={cfg.BLEND_PATH}")


if __name__ == "__main__":
    run()
