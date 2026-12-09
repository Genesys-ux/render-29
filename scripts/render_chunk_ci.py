import os
import sys
import argparse
import importlib
import bpy

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)


def parse_args():
    argv = sys.argv
    cli = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser(description="Render a chunk of the 60-deg V12 animation on CI.")
    p.add_argument("--chunk", type=int, default=0)
    p.add_argument("--total-chunks", type=int, default=30)
    p.add_argument("--res", type=str, default="720x1280")
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--motion-blur", type=str, default="true")
    p.add_argument("--out-dir", type=str, default="frames_out")
    p.add_argument("--single-frame", type=int, default=-1)
    return p.parse_args(cli)


def build_v12_scene():
    for mod_name in ("01_geometry", "02_materials_3dassets", "03_rig_kinematics", "04_camera_lighting"):
        mod = importlib.import_module(mod_name)
        mod.run()


def configure_cycles_cpu(width, height, samples, use_motion_blur):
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
    scene.render.fps = 30
    scene.render.use_motion_blur = use_motion_blur
    scene.render.motion_blur_shutter = 0.35

    scene.use_nodes = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'

    cam = bpy.data.objects.get("Cam_V12_Master")
    if cam is not None:
        scene.camera = cam


def main():
    args = parse_args()
    w_str, h_str = args.res.lower().split("x")
    width, height = int(w_str), int(h_str)
    use_mb = args.motion_blur.strip().lower() in ("1", "true", "yes", "on")

    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    build_v12_scene()
    configure_cycles_cpu(width, height, args.samples, use_mb)

    scene = bpy.context.scene
    if args.single_frame > 0:
        frames = [args.single_frame]
    else:
        total_frames = int(scene.frame_end) - int(scene.frame_start) + 1
        per_chunk = (total_frames + args.total_chunks - 1) // args.total_chunks
        f_start = int(scene.frame_start) + args.chunk * per_chunk
        f_end = min(int(scene.frame_end), f_start + per_chunk - 1)
        frames = list(range(f_start, f_end + 1))

    print(f"CI_CHUNK_START: chunk={args.chunk}/{args.total_chunks}, frames={frames[0]}..{frames[-1]} ({len(frames)} frames), res={width}x{height}, samples={args.samples}, mb={use_mb}", flush=True)
    for fr in frames:
        scene.frame_set(fr)
        out_path = os.path.join(out_dir, f"frame_{fr:04d}.png")
        scene.render.filepath = out_path
        bpy.ops.render.render(write_still=True)
        print(f"Rendered frame {fr:04d} -> {out_path}", flush=True)

    print(f"CI_CHUNK_DONE: chunk={args.chunk}, rendered={len(frames)}", flush=True)


if __name__ == "__main__":
    main()
