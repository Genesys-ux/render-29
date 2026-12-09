import sys
import os
import math
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import v12_config as cfg


# ==============================================================================
# SCENE RESET & PLACEHOLDER MATERIALS (UPGRADED IN PHASE 2)
# ==============================================================================
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1.0


def ensure_placeholder_materials():
    specs = {
        "Mat_Block_Gunmetal": (0.16, 0.19, 0.24, 1.0),
        "Mat_Machined_Cutaway": (0.85, 0.90, 0.96, 1.0),
        "Mat_ValveCover_Crimson": (0.78, 0.04, 0.09, 1.0),
        "Mat_Piston_Gold": (0.92, 0.62, 0.08, 1.0),
        "Mat_PistonRings_Graphite": (0.10, 0.11, 0.13, 1.0),
        "Mat_ConRod_Cobalt": (0.06, 0.28, 0.85, 1.0),
        "Mat_Crank_Chrome": (0.82, 0.86, 0.92, 1.0),
        "Mat_Intake_Cyan": (0.04, 0.68, 0.95, 1.0),
        "Mat_Intake_Carbon": (0.07, 0.08, 0.10, 1.0),
        "Mat_Exhaust_Titanium": (0.58, 0.34, 0.62, 1.0),
        "Mat_Hardware_Brass": (0.85, 0.64, 0.16, 1.0),
        "Mat_Rubber_Black": (0.07, 0.08, 0.09, 1.0),
        "Mat_Ceramic_White": (0.92, 0.94, 0.96, 1.0),
        "Mat_Ghost_Acrylic": (0.55, 0.88, 1.0, 0.25),
        "Mat_Flow_Intake": (0.05, 0.85, 1.0, 0.5),
        "Mat_Flow_Exhaust": (1.0, 0.28, 0.05, 0.5),
    }
    mats = {}
    for name, rgba in specs.items():
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        bsdf = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        bsdf.inputs["Base Color"].default_value = rgba
        mats[name] = m
    for i in range(1, 13):
        mg = bpy.data.materials.new(f"Mat_Gas_Cyl_{i:02d}")
        mg.use_nodes = True
        mats[mg.name] = mg
        ms = bpy.data.materials.new(f"Mat_Spark_Cyl_{i:02d}")
        ms.use_nodes = True
        mats[ms.name] = ms
    return mats


# ==============================================================================
# BMESH MECHANICAL PRIMITIVE BUILDERS
# ==============================================================================
def make_mesh_obj(name, bm, col, mats_list=None, bevel_w=0.0012, bevel_seg=2, uv_scale=3.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    cfg.box_uv_project(mesh, scale=uv_scale)
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    if mats_list:
        for m in mats_list:
            obj.data.materials.append(m)
    if bevel_w > 0:
        cfg.add_bevel_and_wn(obj, width=bevel_w, segments=bevel_seg, angle_deg=32.0)
    else:
        cfg.smooth_mesh(obj)
    return obj


def bm_add_cylinder_y(bm, radius, y0, y1, center_xz=(0.0, 0.0), segs=36, mat_idx=0, cap=True):
    cx, cz = center_xz
    ring0 = []
    ring1 = []
    for k in range(segs):
        a = 2.0 * math.pi * k / segs
        x = cx + radius * math.cos(a)
        z = cz + radius * math.sin(a)
        ring0.append(bm.verts.new((x, y0, z)))
        ring1.append(bm.verts.new((x, y1, z)))
    for k in range(segs):
        kn = (k + 1) % segs
        f = bm.faces.new((ring0[k], ring0[kn], ring1[kn], ring1[k]))
        f.material_index = mat_idx
    if cap:
        f0 = bm.faces.new(list(reversed(ring0)))
        f0.material_index = mat_idx
        f1 = bm.faces.new(ring1)
        f1.material_index = mat_idx


def bm_add_cylinder_z(bm, radius, z0, z1, center_xy=(0.0, 0.0), segs=36, mat_idx=0, cap=True):
    cx, cy = center_xy
    ring0 = []
    ring1 = []
    for k in range(segs):
        a = 2.0 * math.pi * k / segs
        x = cx + radius * math.cos(a)
        y = cy + radius * math.sin(a)
        ring0.append(bm.verts.new((x, y, z0)))
        ring1.append(bm.verts.new((x, y, z1)))
    for k in range(segs):
        kn = (k + 1) % segs
        f = bm.faces.new((ring0[k], ring0[kn], ring1[kn], ring1[k]))
        f.material_index = mat_idx
    if cap:
        f0 = bm.faces.new(list(reversed(ring0)))
        f0.material_index = mat_idx
        f1 = bm.faces.new(ring1)
        f1.material_index = mat_idx


def bm_add_tube_arc_z(bm, r_in, r_out, z0, z1, a0_deg, a1_deg, segs=28,
                      mat_wall=0, mat_cut=1, cap_ends=True):
    """Hollow cylindrical shell segment around Z axis (a=0 at +X, 90 at +Y)."""
    a0 = math.radians(a0_deg)
    a1 = math.radians(a1_deg)
    in0, in1, out0, out1 = [], [], [], []
    for k in range(segs + 1):
        t = k / segs
        a = a0 + (a1 - a0) * t
        ca, sa = math.cos(a), math.sin(a)
        in0.append(bm.verts.new((r_in * ca, r_in * sa, z0)))
        in1.append(bm.verts.new((r_in * ca, r_in * sa, z1)))
        out0.append(bm.verts.new((r_out * ca, r_out * sa, z0)))
        out1.append(bm.verts.new((r_out * ca, r_out * sa, z1)))
    for k in range(segs):
        # Outer wall
        f_out = bm.faces.new((out0[k], out0[k + 1], out1[k + 1], out1[k]))
        f_out.material_index = mat_wall
        # Inner honed bore
        f_in = bm.faces.new((in0[k + 1], in0[k], in1[k], in1[k + 1]))
        f_in.material_index = mat_cut
        # Bottom ring
        f_bot = bm.faces.new((in0[k], in0[k + 1], out0[k + 1], out0[k]))
        f_bot.material_index = mat_cut
        # Top deck ring
        f_top = bm.faces.new((out1[k], out1[k + 1], in1[k + 1], in1[k]))
        f_top.material_index = mat_cut
    if cap_ends and abs((a1_deg - a0_deg) % 360.0) > 1e-3:
        f_s = bm.faces.new((in0[0], out0[0], out1[0], in1[0]))
        f_s.material_index = mat_cut
        f_e = bm.faces.new((out0[-1], in0[-1], in1[-1], out1[-1]))
        f_e.material_index = mat_cut


def bm_add_hex_bolt(bm, center, axis_vec, radius=0.0055, head_h=0.0045, mat_idx=0):
    """Add chamfered 6-sided flange hex bolt oriented along axis_vec."""
    z_dir = Vector(axis_vec).normalized()
    up = Vector((0, 0, 1)) if abs(z_dir.z) < 0.9 else Vector((1, 0, 0))
    x_dir = up.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()
    rot = Matrix((x_dir, y_dir, z_dir)).transposed().to_4x4()
    rot.translation = Vector(center)

    # Washer flange
    fl_b, fl_t = [], []
    for k in range(12):
        a = 2.0 * math.pi * k / 12
        r = radius * 1.28
        fl_b.append(bm.verts.new(rot @ Vector((r * math.cos(a), r * math.sin(a), 0.0))))
        fl_t.append(bm.verts.new(rot @ Vector((r * math.cos(a), r * math.sin(a), head_h * 0.25))))
    for k in range(12):
        kn = (k + 1) % 12
        bm.faces.new((fl_b[k], fl_b[kn], fl_t[kn], fl_t[k])).material_index = mat_idx
    bm.faces.new(fl_t).material_index = mat_idx
    bm.faces.new(list(reversed(fl_b))).material_index = mat_idx

    # Hex head
    hb, ht = [], []
    for k in range(6):
        a = 2.0 * math.pi * k / 6
        hb.append(bm.verts.new(rot @ Vector((radius * math.cos(a), radius * math.sin(a), head_h * 0.25))))
        ht.append(bm.verts.new(rot @ Vector((radius * 0.92 * math.cos(a), radius * 0.92 * math.sin(a), head_h))))
    for k in range(6):
        kn = (k + 1) % 6
        bm.faces.new((hb[k], hb[kn], ht[kn], ht[k])).material_index = mat_idx
    bm.faces.new(ht).material_index = mat_idx


def bm_add_swept_tube(bm, points, radius, segs=16, mat_idx=0, cap=True):
    """Sweep a circular cross-section along a 3D polyline using parallel transport."""
    n_pts = len(points)
    if n_pts < 2:
        return
    tangents = []
    for i in range(n_pts):
        if i == 0:
            t = (points[1] - points[0]).normalized()
        elif i == n_pts - 1:
            t = (points[-1] - points[-2]).normalized()
        else:
            t = (points[i + 1] - points[i - 1]).normalized()
        tangents.append(t)

    t0 = tangents[0]
    ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
    nrm = t0.cross(ref).normalized()
    bnm = t0.cross(nrm).normalized()

    rings = []
    for i in range(n_pts):
        t = tangents[i]
        if i > 0:
            rot = tangents[i - 1].rotation_difference(t)
            nrm = (rot @ nrm).normalized()
            bnm = t.cross(nrm).normalized()
        ring = []
        p = points[i]
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            offset = (nrm * math.cos(a) + bnm * math.sin(a)) * radius
            ring.append(bm.verts.new(p + offset))
        rings.append(ring)

    for i in range(n_pts - 1):
        for k in range(segs):
            kn = (k + 1) % segs
            f = bm.faces.new((rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]))
            f.material_index = mat_idx
    if cap:
        bm.faces.new(list(reversed(rings[0]))).material_index = mat_idx
        bm.faces.new(rings[-1]).material_index = mat_idx


def eval_catmull_rom(ctrl_pts, samples_per_seg=8):
    """Smooth cubic Catmull-Rom spline through control points."""
    pts = [Vector(p) for p in ctrl_pts]
    ext = [pts[0] + (pts[0] - pts[1])] + pts + [pts[-1] + (pts[-1] - pts[-2])]
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2 = t * t
            t3 = t2 * t
            val = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append(val)
    out.append(pts[-1])
    return out


def bm_add_box_aligned(bm, center, size_xyz, rot_euler=(0.0, 0.0, 0.0), mat_idx=0):
    m = Matrix.Translation(center) @ Euler(rot_euler, 'XYZ').to_matrix().to_4x4()
    ret = bmesh.ops.create_cube(bm, size=1.0)
    verts = ret["verts"]
    sx, sy, sz = size_xyz
    for v in verts:
        v.co = m @ Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
        for f in v.link_faces:
            f.material_index = mat_idx


def bm_add_gear_y(bm, r_root, r_tip, width, y_center, n_teeth=40, bore_r=0.015, mat_idx=0, spokes=5):
    """Build detailed toothed timing sprocket centered on Y axis."""
    y0 = y_center - width * 0.5
    y1 = y_center + width * 0.5
    n_pts = n_teeth * 4
    outer0, outer1, inner0, inner1 = [], [], [], []
    r_inner = max(bore_r + 0.007, r_root - 0.010)
    for k in range(n_pts):
        phase = k % 4
        a = 2.0 * math.pi * k / n_pts
        if phase in (1, 2):
            r = r_tip
        else:
            r = r_root
        ca, sa = math.cos(a), math.sin(a)
        outer0.append(bm.verts.new((r * ca, y0, r * sa)))
        outer1.append(bm.verts.new((r * ca, y1, r * sa)))
        inner0.append(bm.verts.new((r_inner * ca, y0, r_inner * sa)))
        inner1.append(bm.verts.new((r_inner * ca, y1, r_inner * sa)))

    for k in range(n_pts):
        kn = (k + 1) % n_pts
        bm.faces.new((outer0[k], outer0[kn], outer1[kn], outer1[k])).material_index = mat_idx
        bm.faces.new((inner0[kn], inner0[k], inner1[k], inner1[kn])).material_index = mat_idx
        bm.faces.new((inner0[k], inner0[kn], outer0[kn], outer0[k])).material_index = mat_idx
        bm.faces.new((outer1[k], outer1[kn], inner1[kn], inner1[k])).material_index = mat_idx

    # Hub + spokes
    bm_add_tube_arc_y(bm, bore_r, bore_r + 0.010, y0 - 0.002, y1 + 0.002, 0, 360, segs=24, mat_idx=mat_idx)
    if spokes > 0 and r_inner > bore_r + 0.014:
        for s in range(spokes):
            ang = 2.0 * math.pi * s / spokes
            mid_r = 0.5 * (bore_r + 0.008 + r_inner + 0.002)
            slen = (r_inner - bore_r - 0.005)
            cx = mid_r * math.cos(ang)
            cz = mid_r * math.sin(ang)
            bm_add_box_aligned(bm, (cx, y_center, cz), (slen, width * 0.72, 0.0085),
                               rot_euler=(0.0, -ang, 0.0), mat_idx=mat_idx)


def bm_add_tube_arc_y(bm, r_in, r_out, y0, y1, a0_deg, a1_deg, segs=28, mat_idx=0):
    a0 = math.radians(a0_deg)
    a1 = math.radians(a1_deg)
    in0, in1, out0, out1 = [], [], [], []
    for k in range(segs + 1):
        a = a0 + (a1 - a0) * (k / segs)
        ca, sa = math.cos(a), math.sin(a)
        in0.append(bm.verts.new((r_in * ca, y0, r_in * sa)))
        in1.append(bm.verts.new((r_in * ca, y1, r_in * sa)))
        out0.append(bm.verts.new((r_out * ca, y0, r_out * sa)))
        out1.append(bm.verts.new((r_out * ca, y1, r_out * sa)))
    for k in range(segs):
        bm.faces.new((out0[k], out0[k + 1], out1[k + 1], out1[k])).material_index = mat_idx
        bm.faces.new((in0[k + 1], in0[k], in1[k], in1[k + 1])).material_index = mat_idx
        bm.faces.new((in0[k], in0[k + 1], out0[k + 1], out0[k])).material_index = mat_idx
        bm.faces.new((out1[k], out1[k + 1], in1[k + 1], in1[k])).material_index = mat_idx


# ==============================================================================
# PHASE 1 BUILDERS
# ==============================================================================
def build_hierarchy(col_block):
    root = bpy.data.objects.new("V12_Engine_Root", None)
    root.empty_display_type = 'PLAIN_AXES'
    root.empty_display_size = 0.08
    col_block.objects.link(root)

    cyl_frames = {}
    for c in cfg.CYLINDERS:
        f = bpy.data.objects.new(f"Cyl_{c['num']:02d}_Frame", None)
        f.empty_display_type = 'ARROWS'
        f.empty_display_size = 0.04
        col_block.objects.link(f)
        f.parent = root
        f.location = (0.0, c["y"], 0.0)
        f.rotation_euler = (0.0, math.radians(c["alpha_deg"]), 0.0)
        cyl_frames[c["num"]] = f
    return root, cyl_frames


def build_crankshaft_and_flywheel(col_rot, root, mats):
    """Build 6-throw mirror-symmetric crankshaft + 12 counterweights + flywheel + pulleys."""
    bm = bmesh.new()
    # Slot 0: Mat_Crank_Chrome, Slot 1: Mat_Hardware_Brass (oil holes/accents)
    # 7 Main Journals
    for j, ym in enumerate(cfg.Y_MAIN):
        y0 = ym - 0.015 if j > 0 else ym - 0.018
        y1 = ym + 0.015 if j < 6 else ym + 0.018
        bm_add_cylinder_y(bm, cfg.R_MAIN, y0, y1, (0.0, 0.0), segs=36, mat_idx=0)
        # Main journal fillets
        bm_add_cylinder_y(bm, cfg.R_MAIN + 0.003, y0 - 0.002, y0, (0.0, 0.0), segs=32, mat_idx=0)
        bm_add_cylinder_y(bm, cfg.R_MAIN + 0.003, y1, y1 + 0.002, (0.0, 0.0), segs=32, mat_idx=0)

    # Front nose snout & rear flywheel flange
    bm_add_cylinder_y(bm, 0.022, cfg.Y_PULLEY - 0.020, cfg.Y_MAIN[0] - 0.016, (0.0, 0.0), segs=32, mat_idx=0)
    bm_add_cylinder_y(bm, 0.044, cfg.Y_MAIN[-1] + 0.016, cfg.Y_FLYWHEEL - 0.008, (0.0, 0.0), segs=36, mat_idx=0)

    # 6 Crankpins + 12 Teardrop Counterweights
    for k, yt in enumerate(cfg.Y_THROW):
        g = math.radians(cfg.GAMMA_DEG[k])
        px = cfg.CRANK_R * math.sin(g)
        pz = cfg.CRANK_R * math.cos(g)
        # Crankpin span across paired con-rods (Y_THROW - 0.021 to Y_THROW + 0.021)
        bm_add_cylinder_y(bm, cfg.R_PIN, yt - 0.022, yt + 0.022, (px, pz), segs=32, mat_idx=0)

        # Two counterweights flanking this throw: web spans from main journal to pin + opposite counterweight lobe
        for side in (-1, 1):
            y_in = yt + side * 0.022
            y_out = yt + side * 0.038
            y0, y1 = min(y_in, y_out), max(y_in, y_out)
            # Build sculpted teardrop counterweight profile in X-Z plane
            # Pin direction is u_pin = (sin(g), cos(g)); counterweight fans opposite (-u_pin) with R_CW=0.072
            u_pin = Vector((math.sin(g), 0.0, math.cos(g)))
            u_perp = Vector((math.cos(g), 0.0, -math.sin(g)))
            pts_xz = []
            # Pin boss arc (radius 0.032 around crankpin)
            for s in range(13):
                a = math.radians(-75 + 150 * s / 12)
                p = u_pin * cfg.CRANK_R + (u_pin * math.cos(a) + u_perp * math.sin(a)) * 0.031
                pts_xz.append((p.x, p.z))
            # Fan out to opposite counterweight arc (radius R_CW = 0.072 around origin)
            for s in range(17):
                a = math.radians(115 + 130 * s / 16)
                p = (u_pin * math.cos(a) + u_perp * math.sin(a)) * cfg.R_CW
                pts_xz.append((p.x, p.z))

            r0 = [bm.verts.new((pxz[0], y0, pxz[1])) for pxz in pts_xz]
            r1 = [bm.verts.new((pxz[0], y1, pxz[1])) for pxz in pts_xz]
            n_p = len(pts_xz)
            for idx in range(n_p):
                inext = (idx + 1) % n_p
                bm.faces.new((r0[idx], r0[inext], r1[inext], r1[idx])).material_index = 0
            bm.faces.new(list(reversed(r0))).material_index = 0
            bm.faces.new(r1).material_index = 0

    crank = make_mesh_obj("Crankshaft_Main", bm, col_rot,
                          [mats["Mat_Crank_Chrome"], mats["Mat_Hardware_Brass"]],
                          bevel_w=0.0012, bevel_seg=2, uv_scale=4.0)
    crank.parent = root

    # Flywheel parented to Crankshaft
    bm_fw = bmesh.new()
    bm_add_cylinder_y(bm_fw, 0.160, cfg.Y_FLYWHEEL - 0.012, cfg.Y_FLYWHEEL + 0.012, (0, 0), segs=64, mat_idx=0)
    bm_add_cylinder_y(bm_fw, 0.125, cfg.Y_FLYWHEEL - 0.015, cfg.Y_FLYWHEEL + 0.015, (0, 0), segs=48, mat_idx=1)
    bm_add_gear_y(bm_fw, 0.160, 0.168, 0.014, cfg.Y_FLYWHEEL + 0.003, n_teeth=72, bore_r=0.145, mat_idx=0, spokes=0)
    for b in range(8):
        a = 2.0 * math.pi * b / 8
        bm_add_hex_bolt(bm_fw, (0.032 * math.cos(a), cfg.Y_FLYWHEEL + 0.015, 0.032 * math.sin(a)),
                        (0, 1, 0), radius=0.0055, head_h=0.005, mat_idx=2)
    fw = make_mesh_obj("Flywheel_Main", bm_fw, col_rot,
                       [mats["Mat_Crank_Chrome"], mats["Mat_Block_Gunmetal"], mats["Mat_Hardware_Brass"]],
                       bevel_w=0.0010, bevel_seg=2, uv_scale=4.0)
    fw.parent = crank

    # Crank Harmonic Balancer Pulley (parented to Crankshaft)
    bm_cp = bmesh.new()
    bm_add_tube_arc_y(bm_cp, 0.022, 0.088, cfg.Y_PULLEY - 0.014, cfg.Y_PULLEY + 0.014, 0, 360, segs=48, mat_idx=0)
    bm_add_cylinder_y(bm_cp, 0.072, cfg.Y_PULLEY - 0.010, cfg.Y_PULLEY + 0.010, (0, 0), segs=36, mat_idx=1)
    for k in range(6):
        a = 2.0 * math.pi * k / 6
        bm_add_hex_bolt(bm_cp, (0.042 * math.cos(a), cfg.Y_PULLEY - 0.010, 0.042 * math.sin(a)),
                        (0, -1, 0), radius=0.005, head_h=0.005, mat_idx=2)
    # Timing markers on crank pulley face so spin reads clearly!
    for k in range(4):
        a = 2.0 * math.pi * k / 4
        bm_add_box_aligned(bm_cp, (0.080 * math.cos(a), cfg.Y_PULLEY - 0.015, 0.080 * math.sin(a)),
                           (0.014, 0.004, 0.005), rot_euler=(0, -a, 0), mat_idx=3)
    cp = make_mesh_obj("Pulley_Crank", bm_cp, col_rot,
                       [mats["Mat_Crank_Chrome"], mats["Mat_Block_Gunmetal"],
                        mats["Mat_Hardware_Brass"], mats["Mat_Intake_Cyan"]],
                       bevel_w=0.0010, bevel_seg=2, uv_scale=5.0)
    cp.parent = crank

    # Auxiliary Pulleys + Ribbed Serpentine Belt (Hook Beat 1 hero!)
    aux_specs = [
        ("Pulley_Alternator", (0.175, cfg.Y_PULLEY, -0.015), 0.044, mats["Mat_Intake_Cyan"]),
        ("Pulley_WaterPump", (-0.165, cfg.Y_PULLEY, 0.045), 0.052, mats["Mat_ValveCover_Crimson"]),
        ("Pulley_Idler", (0.055, cfg.Y_PULLEY, 0.115), 0.032, mats["Mat_Hardware_Brass"]),
    ]
    for name, loc, rad, accent_mat in aux_specs:
        bm_ap = bmesh.new()
        bm_add_tube_arc_y(bm_ap, rad - 0.008, rad, -0.013, 0.013, 0, 360, segs=36, mat_idx=0)
        bm_add_cylinder_y(bm_ap, rad - 0.007, -0.009, 0.009, (0, 0), segs=28, mat_idx=1)
        bm_add_hex_bolt(bm_ap, (0.0, -0.010, 0.0), (0, -1, 0), radius=0.006, head_h=0.006, mat_idx=2)
        for s in range(3):
            a = 2.0 * math.pi * s / 3
            bm_add_box_aligned(bm_ap, ((rad * 0.55) * math.cos(a), -0.010, (rad * 0.55) * math.sin(a)),
                               (rad * 0.45, 0.004, 0.006), rot_euler=(0, -a, 0), mat_idx=0)
        ap = make_mesh_obj(name, bm_ap, col_rot,
                           [mats["Mat_Crank_Chrome"], accent_mat, mats["Mat_Hardware_Brass"]],
                           bevel_w=0.0008, bevel_seg=2, uv_scale=6.0)
        ap.parent = root
        ap.location = Vector(loc)

    # Continuous Ribbed Serpentine Belt wrapping all 4 pulleys
    belt_pts = [
        (0.0, cfg.Y_PULLEY, -0.092),
        (0.088, cfg.Y_PULLEY, -0.068),
        (0.185, cfg.Y_PULLEY, -0.058),
        (0.220, cfg.Y_PULLEY, -0.015),
        (0.185, cfg.Y_PULLEY, 0.030),
        (0.085, cfg.Y_PULLEY, 0.125),
        (0.055, cfg.Y_PULLEY, 0.150),
        (-0.025, cfg.Y_PULLEY, 0.115),
        (-0.155, cfg.Y_PULLEY, 0.100),
        (-0.220, cfg.Y_PULLEY, 0.045),
        (-0.185, cfg.Y_PULLEY, -0.010),
        (-0.088, cfg.Y_PULLEY, -0.068),
    ]
    smooth_belt = eval_catmull_rom(belt_pts + [belt_pts[0]], samples_per_seg=6)
    bm_belt = bmesh.new()
    n_b = len(smooth_belt) - 1
    w_half = 0.011
    thick = 0.0045
    r_in, r_out = [], []
    for i in range(n_b):
        p = smooth_belt[i]
        t = (smooth_belt[(i + 1) % n_b] - smooth_belt[(i - 1) % n_b]).normalized()
        n_xz = Vector((-t.z, 0.0, t.x)).normalized()  # outward normal in X-Z
        # Ensure outward from centroid (0, Y_PULLEY, 0.02)
        if n_xz.dot(p - Vector((0, cfg.Y_PULLEY, 0.02))) < 0:
            n_xz = -n_xz
        p_in = p
        p_out = p + n_xz * thick
        r_in.append((bm_belt.verts.new((p_in.x, cfg.Y_PULLEY - w_half, p_in.z)),
                     bm_belt.verts.new((p_in.x, cfg.Y_PULLEY + w_half, p_in.z))))
        r_out.append((bm_belt.verts.new((p_out.x, cfg.Y_PULLEY - w_half, p_out.z)),
                      bm_belt.verts.new((p_out.x, cfg.Y_PULLEY + w_half, p_out.z))))
    for i in range(n_b):
        inext = (i + 1) % n_b
        bm_belt.faces.new((r_out[i][0], r_out[inext][0], r_out[inext][1], r_out[i][1])).material_index = 0
        bm_belt.faces.new((r_in[inext][0], r_in[i][0], r_in[i][1], r_in[inext][1])).material_index = 0
        bm_belt.faces.new((r_in[i][0], r_in[inext][0], r_out[inext][0], r_out[i][0])).material_index = 0
        bm_belt.faces.new((r_out[i][1], r_out[inext][1], r_in[inext][1], r_in[i][1])).material_index = 0
    sb = make_mesh_obj("Serpentine_Belt", bm_belt, col_rot, [mats["Mat_Rubber_Black"]],
                       bevel_w=0.0005, bevel_seg=1, uv_scale=8.0)
    sb.parent = root
    return crank


def build_pistons_and_conrods(col_rot, cyl_frames, mats):
    """Build 12 forged pistons with 3 rings + wrist pins, and 12 recessed I-beam con-rods."""
    for c in cfg.CYLINDERS:
        num = c["num"]
        cf = cyl_frames[num]

        # --- PISTON (origin at wrist-pin center (0,0,0)) ---
        bm_p = bmesh.new()
        # Slots: 0=Mat_Piston_Gold, 1=Mat_PistonRings_Graphite, 2=Mat_Crank_Chrome (wrist pin)
        r_p = cfg.R_BORE - 0.0008  # 0.0452 m (45.2 mm)
        # Crown land + ring belt (z = +0.011 .. +0.032)
        bm_add_cylinder_z(bm_p, r_p, 0.011, cfg.PISTON_COMP_H, (0, 0), segs=40, mat_idx=0)
        # Domed crown center step + 4 valve relief cutouts simulated via raised central dome
        bm_add_cylinder_z(bm_p, r_p * 0.68, cfg.PISTON_COMP_H, cfg.PISTON_COMP_H + 0.0025,
                          (0, 0), segs=32, mat_idx=0)
        # 3 Dark Graphite Piston Rings protruding slightly in grooves
        for rz in (0.0285, 0.0235, 0.0185):
            bm_add_tube_arc_z(bm_p, r_p - 0.0022, r_p + 0.0004, rz - 0.0010, rz + 0.0010,
                              0, 360, segs=40, mat_wall=1, mat_cut=1, cap_ends=False)
        # Scalloped slipper skirt (front/back thrust faces along X, pin bosses along Y)
        bm_add_tube_arc_z(bm_p, r_p - 0.005, r_p, -cfg.PISTON_SKIRT_H, 0.011, -55, 55, segs=18, mat_wall=0, mat_cut=0)
        bm_add_tube_arc_z(bm_p, r_p - 0.005, r_p, -cfg.PISTON_SKIRT_H, 0.011, 125, 235, segs=18, mat_wall=0, mat_cut=0)
        # Wrist pin bosses along Y
        bm_add_cylinder_y(bm_p, 0.0155, -0.028, -0.011, (0, 0), segs=24, mat_idx=0)
        bm_add_cylinder_y(bm_p, 0.0155, 0.011, 0.028, (0, 0), segs=24, mat_idx=0)
        # Hollow Chrome Wrist Pin
        bm_add_tube_arc_y(bm_p, 0.0065, 0.0115, -0.037, 0.037, 0, 360, segs=24, mat_idx=2)

        piston = make_mesh_obj(f"Piston_{num:02d}", bm_p, col_rot,
                               [mats["Mat_Piston_Gold"], mats["Mat_PistonRings_Graphite"], mats["Mat_Crank_Chrome"]],
                               bevel_w=0.0007, bevel_seg=2, uv_scale=6.0)
        piston.parent = cf
        piston.location = (0.0, 0.0, cfg.S_TDC)

        # --- CONNECTING ROD (origin at small end (0,0,0), big end at z = -ROD_L = -0.156) ---
        bm_r = bmesh.new()
        # Slots: 0=Mat_ConRod_Cobalt, 1=Mat_Hardware_Brass (bushings/bolts), 2=Mat_Crank_Chrome
        L = cfg.ROD_L
        w_half = cfg.CONROD_BIGEND_W * 0.5  # 0.0095 m
        # Small-end eye + bronze bushing
        bm_add_tube_arc_y(bm_r, 0.0125, 0.0185, -0.010, 0.010, 0, 360, segs=28, mat_idx=0)
        bm_add_tube_arc_y(bm_r, 0.0114, 0.0126, -0.0105, 0.0105, 0, 360, segs=24, mat_idx=1)

        # Tapered I-Beam Shaft (central web + front/rear flanges along Z)
        # Web
        bm_add_box_aligned(bm_r, (0.0, 0.0, -L * 0.5), (0.013, 0.006, L - 0.044), mat_idx=0)
        # Left/Right I-beam flanges along X = ±0.0085
        for sx in (-0.0085, 0.0085):
            bm_add_box_aligned(bm_r, (sx, 0.0, -L * 0.5), (0.0055, 0.0155, L - 0.044), mat_idx=0)

        # Big-end housing + split bearing cap at z = -L
        bm_add_tube_arc_y(bm_r, cfg.R_PIN + 0.0012, cfg.R_BIGEND_OUT, -w_half, w_half,
                          0, 360, segs=32, mat_idx=0)
        # Bronze bearing shell inside big end
        bm_add_tube_arc_y(bm_r, cfg.R_PIN, cfg.R_PIN + 0.0014, -w_half - 0.0003, w_half + 0.0003,
                          0, 360, segs=32, mat_idx=1)
        # Split cap bolt bosses + hex bolts
        for bx in (-0.032, 0.032):
            bm_add_box_aligned(bm_r, (bx, 0.0, -L), (0.012, 0.017, 0.022), mat_idx=0)
            bm_add_hex_bolt(bm_r, (bx, 0.0, -L - 0.011), (0, 0, -1), radius=0.0045, head_h=0.005, mat_idx=2)

        rod = make_mesh_obj(f"ConRod_{num:02d}", bm_r, col_rot,
                            [mats["Mat_ConRod_Cobalt"], mats["Mat_Hardware_Brass"], mats["Mat_Crank_Chrome"]],
                            bevel_w=0.0008, bevel_seg=2, uv_scale=6.0)
        rod.parent = cf
        rod.location = (0.0, 0.0, cfg.S_TDC)


def build_block_sleeves_and_pan(col_block, cyl_frames, mats):
    """Build 60° V12 Block Cutaway, 12 Honed Sleeves (Left Bank Ghost Cutaway), and Open Sump Pan."""
    # 1. 12 Honed Cylinder Sleeves inside each Cyl_Frame
    for c in cfg.CYLINDERS:
        num = c["num"]
        cf = cyl_frames[num]
        if c["bank"] == "R":
            bm_s = bmesh.new()
            bm_add_tube_arc_z(bm_s, cfg.R_BORE, cfg.R_SLEEVE_OUT, cfg.S_SLEEVE_BOT, cfg.S_DECK,
                              0, 360, segs=40, mat_wall=0, mat_cut=1, cap_ends=False)
            slv = make_mesh_obj(f"Sleeve_{num:02d}", bm_s, col_block,
                                [mats["Mat_Block_Gunmetal"], mats["Mat_Machined_Cutaway"]],
                                bevel_w=0.0006, bevel_seg=1, uv_scale=4.0)
            slv.parent = cf
        else:
            # Left Bank Cutaway: solid metal liner on +X/+Y rear-inner arc (-55 to +135 deg)
            bm_s = bmesh.new()
            bm_add_tube_arc_z(bm_s, cfg.R_BORE, cfg.R_SLEEVE_OUT, cfg.S_SLEEVE_BOT, cfg.S_DECK,
                              -55.0, 135.0, segs=26, mat_wall=0, mat_cut=1, cap_ends=True)
            slv = make_mesh_obj(f"Sleeve_{num:02d}", bm_s, col_block,
                                [mats["Mat_Block_Gunmetal"], mats["Mat_Machined_Cutaway"]],
                                bevel_w=0.0006, bevel_seg=1, uv_scale=4.0)
            slv.parent = cf

            # Matching Ghost Translucent Acrylic Shell on front/outer arc (+135 to +305 deg)
            bm_g = bmesh.new()
            bm_add_tube_arc_z(bm_g, cfg.R_BORE + 0.0004, cfg.R_SLEEVE_OUT - 0.0004,
                              cfg.S_SLEEVE_BOT + 0.002, cfg.S_DECK - 0.002,
                              135.0, 305.0, segs=24, mat_wall=0, mat_cut=0, cap_ends=True)
            ghost = make_mesh_obj(f"Sleeve_Ghost_{num:02d}", bm_g, col_block,
                                  [mats["Mat_Ghost_Acrylic"]],
                                  bevel_w=0.0005, bevel_seg=1, uv_scale=3.0)
            ghost.parent = cf
            ghost.visible_shadow = False

    # 2. Main Engine Block Cutaway & Crankcase Webs (in World/Root space)
    bm_blk = bmesh.new()
    # Slots: 0=Mat_Block_Gunmetal, 1=Mat_Machined_Cutaway, 2=Mat_Hardware_Brass
    # 7 Main Bearing Bulkhead Webs + Bearing Caps with Hex Bolts
    for j, ym in enumerate(cfg.Y_MAIN):
        # Upper bulkhead bridge connecting V-banks
        bm_add_box_aligned(bm_blk, (0.0, ym, 0.068), (0.195, 0.020, 0.075), mat_idx=0)
        # Main bearing lower cap (clean & compact so Beat 3 under-crank has wide visibility)
        bm_add_box_aligned(bm_blk, (0.0, ym, -0.042), (0.115, 0.020, 0.032), mat_idx=0)
        for bx in (-0.044, 0.044):
            bm_add_hex_bolt(bm_blk, (bx, ym, -0.058), (0, 0, -1), radius=0.0055, head_h=0.006, mat_idx=2)

    # Right Bank Outer Cast Block Jacket (Cyl 7-12, full solid exterior)
    m_r = Matrix.Rotation(math.radians(30.0), 4, 'Y')
    # Right bank outer wall + cooling ribs + deck plate
    # Build in right-bank frame then transform vertices
    bm_rb = bmesh.new()
    y_min = cfg.Y_MAIN[0] - 0.015
    y_max = cfg.Y_MAIN[-1] + 0.015
    y_len = y_max - y_min
    y_mid = 0.5 * (y_min + y_max)
    # Deck plate (with cylinder bores stepped around R_SLEEVE_OUT)
    bm_add_box_aligned(bm_rb, (0.0, y_mid, cfg.S_DECK - 0.006), (0.128, y_len, 0.014), mat_idx=1)
    # Outer Right Bank Wall (X = +0.056)
    bm_add_box_aligned(bm_rb, (0.058, y_mid, 0.160), (0.016, y_len, 0.135), mat_idx=0)
    # Inner V-valley wall (X = -0.055)
    bm_add_box_aligned(bm_rb, (-0.055, y_mid, 0.168), (0.012, y_len, 0.120), mat_idx=0)
    # Front/Rear bulkheads on Right Bank
    for ye in (y_min + 0.008, y_max - 0.008):
        bm_add_box_aligned(bm_rb, (0.0, ye, 0.160), (0.122, 0.016, 0.135), mat_idx=0)
    # Cast stiffening ribs on Right Bank outer wall
    for r_y in cfg.Y_MAIN:
        bm_add_box_aligned(bm_rb, (0.068, r_y, 0.155), (0.008, 0.012, 0.115), mat_idx=0)
    for r_z in (0.120, 0.160, 0.200):
        bm_add_box_aligned(bm_rb, (0.067, y_mid, r_z), (0.007, y_len - 0.02, 0.009), mat_idx=0)
    # Transform Right Bank vertices into V12 world
    for v in bm_rb.verts:
        v.co = m_r @ v.co
    # Merge into bm_blk
    mesh_tmp = bpy.data.meshes.new("_tmp_rb")
    bm_rb.to_mesh(mesh_tmp)
    bm_rb.free()
    bm_blk.from_mesh(mesh_tmp)
    bpy.data.meshes.remove(mesh_tmp)

    # Left Bank Cutaway Block Structure (open front & outer side so Cyl 1-6 are 100% visible!)
    m_l = Matrix.Rotation(math.radians(-30.0), 4, 'Y')
    bm_lb = bmesh.new()
    # Inner V-valley spine wall (X = +0.055 in Left bank frame -> toward V center)
    bm_add_box_aligned(bm_lb, (0.055, y_mid, 0.168), (0.012, y_len, 0.122), mat_idx=0)
    # Rear end bulkhead (Y = y_max)
    bm_add_box_aligned(bm_lb, (0.0, y_max - 0.008, 0.160), (0.116, 0.016, 0.135), mat_idx=0)
    # Machined cutaway top deck flange (rear/inner strip only, leaving outer front open!)
    bm_add_box_aligned(bm_lb, (0.044, y_mid, cfg.S_DECK - 0.005), (0.036, y_len, 0.012), mat_idx=1)
    # Front machined cutaway frame flange (thin vertical lip at Y = y_min)
    bm_add_box_aligned(bm_lb, (0.038, y_min + 0.006, 0.160), (0.044, 0.012, 0.135), mat_idx=1)
    for v in bm_lb.verts:
        v.co = m_l @ v.co
    mesh_tmp = bpy.data.meshes.new("_tmp_lb")
    bm_lb.to_mesh(mesh_tmp)
    bm_lb.free()
    bm_blk.from_mesh(mesh_tmp)
    bpy.data.meshes.remove(mesh_tmp)

    # Right-side lower crankcase skirt + open-cutaway Left skirt rim
    bm_add_box_aligned(bm_blk, (0.105, y_mid, -0.025), (0.016, y_len, 0.105), mat_idx=0)
    bm_add_box_aligned(bm_blk, (-0.105, y_max - 0.014, -0.025), (0.016, 0.028, 0.105), mat_idx=1)
    # Rear bellhousing mounting flange + minimalist side cradle brackets
    bm_add_box_aligned(bm_blk, (0.0, y_max + 0.015, 0.015), (0.280, 0.018, 0.175), mat_idx=0)
    for sx in (-0.185, 0.185):
        bm_add_box_aligned(bm_blk, (sx, y_max + 0.015, -0.055), (0.085, 0.028, 0.022), mat_idx=1)
        bm_add_hex_bolt(bm_blk, (sx, y_max + 0.015, -0.044), (0, 0, 1), radius=0.007, head_h=0.007, mat_idx=2)

    blk = make_mesh_obj("Engine_Block_Cutaway", bm_blk, col_block,
                        [mats["Mat_Block_Gunmetal"], mats["Mat_Machined_Cutaway"], mats["Mat_Hardware_Brass"]],
                        bevel_w=0.0014, bevel_seg=2, uv_scale=2.5)
    blk.parent = bpy.data.objects["V12_Engine_Root"]

    # 3. Cutaway Oil Pan Sump (Right & Rear walled, Bottom/Left-Front open for Beat 3!)
    bm_pan = bmesh.new()
    y_pan0, y_pan1 = cfg.Y_MAIN[0] - 0.025, cfg.Y_MAIN[-1] + 0.025
    y_p_len = y_pan1 - y_pan0
    y_p_mid = 0.5 * (y_pan0 + y_pan1)
    # Right rail flange + perimeter bolts
    bm_add_box_aligned(bm_pan, (0.112, y_p_mid, -0.080), (0.028, y_p_len, 0.010), mat_idx=1)
    # Rear sump deep pocket (Y > +0.18)
    bm_add_box_aligned(bm_pan, (0.0, y_pan1 - 0.075, -0.140), (0.220, 0.150, 0.012), mat_idx=0)
    bm_add_box_aligned(bm_pan, (0.0, y_pan1 - 0.006, -0.110), (0.220, 0.012, 0.070), mat_idx=0)
    # Right-side sculpted pan wall with cooling fins
    bm_add_box_aligned(bm_pan, (0.112, y_p_mid, -0.112), (0.012, y_p_len, 0.065), mat_idx=0)
    for fy in cfg.Y_MAIN:
        bm_add_hex_bolt(bm_pan, (0.116, fy, -0.085), (0, 0, -1), radius=0.0045, head_h=0.005, mat_idx=2)
    # Left rail cutaway flange (open below so Beat 3 sees crank!)
    bm_add_box_aligned(bm_pan, (-0.112, y_p_mid, -0.080), (0.024, y_p_len, 0.010), mat_idx=1)
    for fy in cfg.Y_MAIN:
        bm_add_hex_bolt(bm_pan, (-0.114, fy, -0.085), (0, 0, -1), radius=0.0045, head_h=0.005, mat_idx=2)
    pan = make_mesh_obj("Oil_Pan_Cutaway", bm_pan, col_block,
                        [mats["Mat_Block_Gunmetal"], mats["Mat_Machined_Cutaway"], mats["Mat_Hardware_Brass"]],
                        bevel_w=0.0012, bevel_seg=2, uv_scale=3.0)
    pan.parent = bpy.data.objects["V12_Engine_Root"]


def build_heads_valvecovers_and_sparkplugs(col_block, col_vt, cyl_frames, mats):
    """Build Dual DOHC Heads (Left Cutaway), Candy Crimson Valve Covers, 12 Spark Plugs, 48 Valves & Springs, 4 Cams."""
    root = bpy.data.objects["V12_Engine_Root"]
    y_min = cfg.Y_MAIN[0] - 0.015
    y_max = cfg.Y_MAIN[-1] + 0.015
    y_len = y_max - y_min
    y_mid = 0.5 * (y_min + y_max)

    for bank, alpha_deg in (("R", 30.0), ("L", -30.0)):
        rot_bank = Matrix.Rotation(math.radians(alpha_deg), 4, 'Y')
        sgn = 1.0 if bank == "R" else -1.0

        # --- Cylinder Head ---
        bm_hd = bmesh.new()
        if bank == "R":
            # Full solid machined cylinder head + cooling fins
            bm_add_box_aligned(bm_hd, (0.0, y_mid, 0.275), (0.145, y_len, 0.088), mat_idx=0)
            for ry in cfg.Y_MAIN:
                bm_add_box_aligned(bm_hd, (0.075, ry, 0.275), (0.010, 0.012, 0.075), mat_idx=0)
        else:
            # Left Head Cutaway: inner V-valley half + rear bulkhead + machined cutaway edges
            bm_add_box_aligned(bm_hd, (0.048, y_mid, 0.275), (0.042, y_len, 0.088), mat_idx=0)
            bm_add_box_aligned(bm_hd, (0.0, y_max - 0.010, 0.275), (0.140, 0.020, 0.088), mat_idx=0)
            bm_add_box_aligned(bm_hd, (0.027, y_mid, 0.275), (0.006, y_len, 0.088), mat_idx=1)
            # Overhead cam carrier bridges at main journals
            for ym in cfg.Y_MAIN:
                bm_add_box_aligned(bm_hd, (0.0, ym, 0.312), (0.125, 0.014, 0.024), mat_idx=1)

        for v in bm_hd.verts:
            v.co = rot_bank @ v.co
        hd = make_mesh_obj(f"CylHead_{bank}", bm_hd, col_block,
                           [mats["Mat_Block_Gunmetal"], mats["Mat_Machined_Cutaway"]],
                           bevel_w=0.0012, bevel_seg=2, uv_scale=3.0)
        hd.parent = root

        # --- Candy Crimson Valve Cover ---
        bm_vc = bmesh.new()
        # Slots: 0=Mat_ValveCover_Crimson, 1=Mat_Machined_Cutaway, 2=Mat_Hardware_Brass
        if bank == "R":
            # Sculpted ribbed full valve cover
            bm_add_box_aligned(bm_vc, (0.0, y_mid, 0.348), (0.148, y_len, 0.042), mat_idx=0)
            for rx in (-0.046, 0.0, 0.046):
                bm_add_box_aligned(bm_vc, (rx, y_mid, 0.371), (0.028, y_len - 0.03, 0.009), mat_idx=0)
            # Machined silver rib strips on top
            for rx in (-0.046, 0.046):
                bm_add_box_aligned(bm_vc, (rx, y_mid, 0.376), (0.008, y_len - 0.05, 0.002), mat_idx=1)
            # Oil filler cap
            bm_add_cylinder_z(bm_vc, 0.022, 0.372, 0.392, (0.0, y_min + 0.075), segs=24, mat_idx=2)
            for by in cfg.Y_MAIN:
                for bx in (-0.066, 0.066):
                    bm_add_hex_bolt(bm_vc, (bx, by, 0.370), (0, 0, 1), radius=0.004, head_h=0.005, mat_idx=2)
        else:
            # Left Bank Cutaway Half-Shell Valve Cover (keeps inner half + rear cap so cams dance in full view!)
            bm_add_box_aligned(bm_vc, (0.044, y_mid, 0.350), (0.056, y_len, 0.040), mat_idx=0)
            bm_add_box_aligned(bm_vc, (0.0, y_max - 0.012, 0.350), (0.144, 0.024, 0.040), mat_idx=0)
            bm_add_box_aligned(bm_vc, (0.046, y_mid, 0.372), (0.026, y_len - 0.03, 0.008), mat_idx=0)
            bm_add_box_aligned(bm_vc, (0.016, y_mid, 0.350), (0.005, y_len, 0.040), mat_idx=1)
            for by in cfg.Y_MAIN:
                bm_add_hex_bolt(bm_vc, (0.066, by, 0.370), (0, 0, 1), radius=0.004, head_h=0.005, mat_idx=2)

        for v in bm_vc.verts:
            v.co = rot_bank @ v.co
        vc = make_mesh_obj(f"ValveCover_{bank}", bm_vc, col_block,
                           [mats["Mat_ValveCover_Crimson"], mats["Mat_Machined_Cutaway"], mats["Mat_Hardware_Brass"]],
                           bevel_w=0.0012, bevel_seg=2, uv_scale=3.5)
        vc.parent = root

    # --- 12 Multi-Part Spark Plugs + 48 Valves + 48 Helical Springs ---
    for c in cfg.CYLINDERS:
        num = c["num"]
        cf = cyl_frames[num]
        sgn = 1.0 if c["bank"] == "R" else -1.0

        # Spark Plug centered at (0, 0, S_CHAMBER_ROOF = 0.246)
        bm_sp = bmesh.new()
        # Slots: 0=Mat_Crank_Chrome (shell/electrode), 1=Mat_Ceramic_White (insulator), 2=Mat_Hardware_Brass (terminal)
        bm_add_cylinder_z(bm_sp, 0.0068, 0.246, 0.278, (0, 0), segs=18, mat_idx=0)
        bm_add_hex_bolt(bm_sp, (0, 0, 0.278), (0, 0, 1), radius=0.0095, head_h=0.009, mat_idx=0)
        bm_add_cylinder_z(bm_sp, 0.0058, 0.287, 0.326, (0, 0), segs=20, mat_idx=1)
        # Ceramic ribs
        for rz in (0.296, 0.304, 0.312):
            bm_add_cylinder_z(bm_sp, 0.0068, rz, rz + 0.003, (0, 0), segs=20, mat_idx=1)
        bm_add_cylinder_z(bm_sp, 0.0032, 0.326, 0.338, (0, 0), segs=14, mat_idx=2)
        # Center & ground electrodes protruding into pent-roof chamber
        bm_add_cylinder_z(bm_sp, 0.0018, 0.2425, 0.247, (0, 0), segs=10, mat_idx=0)
        bm_add_box_aligned(bm_sp, (0.0022, 0.0, 0.2400), (0.0055, 0.0016, 0.0015), mat_idx=0)
        sp = make_mesh_obj(f"SparkPlug_{num:02d}", bm_sp, col_block,
                           [mats["Mat_Crank_Chrome"], mats["Mat_Ceramic_White"], mats["Mat_Hardware_Brass"]],
                           bevel_w=0.0004, bevel_seg=1, uv_scale=8.0)
        sp.parent = cf

        # 4 Valves (2 Intake toward V-valley, 2 Exhaust outward)
        # In Right Bank (sgn=+1): Intake is X < 0 (-0.020), tilt = -18 deg; Exhaust is X > 0 (+0.020), tilt = +18 deg.
        # In Left Bank (sgn=-1): Intake is X > 0 (+0.020), tilt = +18 deg; Exhaust is X < 0 (-0.020), tilt = -18 deg.
        for kind, x_base, tilt_deg, r_head in (
            ("In", -sgn * 0.020, -sgn * cfg.VALVE_TILT_DEG, cfg.R_VALVE_IN),
            ("Ex", +sgn * 0.020, +sgn * cfg.VALVE_TILT_DEG, cfg.R_VALVE_EX),
        ):
            for v_idx, y_off in ((1, -cfg.VALVE_Y_OFF), (2, cfg.VALVE_Y_OFF)):
                vf = bpy.data.objects.new(f"ValveFrame_C{num:02d}_{kind}_{v_idx}", None)
                vf.empty_display_type = 'PLAIN_AXES'
                vf.empty_display_size = 0.015
                col_vt.objects.link(vf)
                vf.parent = cf
                vf.location = (x_base, y_off, cfg.VALVE_SEAT_S)
                vf.rotation_euler = (0.0, math.radians(tilt_deg), 0.0)

                # Poppet Valve + Tappet Bucket
                bm_v = bmesh.new()
                # Tulip head (z = 0.0 to +0.0045)
                bm_add_cylinder_z(bm_v, r_head, 0.0, 0.0022, (0, 0), segs=24, mat_idx=0)
                bm_add_cylinder_z(bm_v, r_head * 0.55, 0.0022, 0.0055, (0, 0), segs=20, mat_idx=0)
                # Stem
                bm_add_cylinder_z(bm_v, 0.0030, 0.0055, 0.072, (0, 0), segs=14, mat_idx=0)
                # Retainer & Bucket Tappet
                bm_add_cylinder_z(bm_v, 0.0105, 0.062, 0.066, (0, 0), segs=20, mat_idx=1)
                bm_add_cylinder_z(bm_v, 0.0115, 0.066, 0.074, (0, 0), segs=20, mat_idx=2)
                accent = mats["Mat_Intake_Cyan"] if kind == "In" else mats["Mat_Exhaust_Titanium"]
                val = make_mesh_obj(f"Valve_C{num:02d}_{kind}_{v_idx}", bm_v, col_vt,
                                    [mats["Mat_Crank_Chrome"], mats["Mat_Hardware_Brass"], accent],
                                    bevel_w=0.0004, bevel_seg=1, uv_scale=8.0)
                val.parent = vf

                # Real 3D Helical Coil Spring (anchored at z_seat = 0.020, free height = 0.044 up to 0.064)
                bm_spg = bmesh.new()
                free_h = 0.044
                turns = 7.0
                pts_helix = []
                n_h = 84
                for s in range(n_h + 1):
                    t = s / n_h
                    ang = 2.0 * math.pi * turns * t
                    pts_helix.append(Vector((0.0082 * math.cos(ang), 0.0082 * math.sin(ang), free_h * t)))
                bm_add_swept_tube(bm_spg, pts_helix, radius=0.00145, segs=8, mat_idx=0, cap=True)
                spg = make_mesh_obj(f"Spring_C{num:02d}_{kind}_{v_idx}", bm_spg, col_vt,
                                    [mats["Mat_Crank_Chrome"]], bevel_w=0.0, uv_scale=10.0)
                spg.parent = vf
                spg.location = (0.0, 0.0, 0.020)

    # --- 4 Overhead Camshafts + 48 Phased Egg-Shaped Cam Lobes ---
    for bank, alpha_deg in (("R", 30.0), ("L", -30.0)):
        rot_bank = Matrix.Rotation(math.radians(alpha_deg), 4, 'Y')
        sgn = 1.0 if bank == "R" else -1.0
        for kind, x_base, tilt_deg in (
            ("In", -sgn * 0.020, -sgn * cfg.VALVE_TILT_DEG),
            ("Ex", +sgn * 0.020, +sgn * cfg.VALVE_TILT_DEG),
        ):
            # Cam center sits 0.0845 m above valve seat along tilted valve axis
            tilt_r = math.radians(tilt_deg)
            x_cam_b = x_base + 0.0845 * math.sin(tilt_r)
            s_cam_b = cfg.VALVE_SEAT_S + 0.0845 * math.cos(tilt_r)
            cam_world_xz = rot_bank @ Vector((x_cam_b, 0.0, s_cam_b))

            bm_cam = bmesh.new()
            # Main shaft from timing sprocket (Y_TIMING) to rear journal
            bm_add_cylinder_y(bm_cam, 0.0095, cfg.Y_TIMING - 0.006, cfg.Y_MAIN[-1] + 0.008, (0, 0), segs=24, mat_idx=0)
            for ym in cfg.Y_MAIN:
                bm_add_cylinder_y(bm_cam, 0.013, ym - 0.006, ym + 0.006, (0, 0), segs=24, mat_idx=1)

            # 12 Cam Lobes (2 valves per cylinder on this bank)
            bank_cyls = [c for c in cfg.CYLINDERS if c["bank"] == bank]
            for c in bank_cyls:
                fire_deg = c["fire_deg"]
                peak_deg = fire_deg + (455.0 if kind == "In" else 265.0)
                # Nose points along 180 + tilt_deg - 0.5*peak_deg at th=0
                psi0 = math.radians(180.0 + tilt_deg - 0.5 * peak_deg)
                for y_off in (-cfg.VALVE_Y_OFF, cfg.VALVE_Y_OFF):
                    yc = c["y"] + y_off
                    y0, y1 = yc - 0.0055, yc + 0.0055
                    ring0, ring1 = [], []
                    for s in range(28):
                        a = 2.0 * math.pi * s / 28
                        # Base radius 0.011, lift nose +0.0105 along psi0
                        diff = math.cos(a - psi0)
                        lobe_bump = 0.0105 * (max(0.0, (diff - 0.35) / 0.65) ** 1.5)
                        rad = 0.011 + lobe_bump
                        # Note: in local X-Z plane, angle measured from +Z toward +X: x = r*sin(a), z = r*cos(a)
                        ring0.append(bm_cam.verts.new((rad * math.sin(a), y0, rad * math.cos(a))))
                        ring1.append(bm_cam.verts.new((rad * math.sin(a), y1, rad * math.cos(a))))
                    for s in range(28):
                        sn = (s + 1) % 28
                        bm_cam.faces.new((ring0[s], ring0[sn], ring1[sn], ring1[s])).material_index = 1
                    bm_cam.faces.new(list(reversed(ring0))).material_index = 1
                    bm_cam.faces.new(ring1).material_index = 1

            cam_obj = make_mesh_obj(f"Cam_{bank}_{kind}", bm_cam, col_vt,
                                    [mats["Mat_Block_Gunmetal"], mats["Mat_Crank_Chrome"]],
                                    bevel_w=0.0006, bevel_seg=1, uv_scale=6.0)
            cam_obj.parent = root
            cam_obj.location = (cam_world_xz.x, 0.0, cam_world_xz.z)
            # Store cam center for timing sprocket placement!
            cam_obj["cam_x"] = cam_world_xz.x
            cam_obj["cam_z"] = cam_world_xz.z


def build_timing_drive_and_cover(col_block, col_vt, mats):
    """Build Crank Timing Sprocket, 4 Cam Sprockets, Roller Timing Chains, Guides & Ghost Cover."""
    root = bpy.data.objects["V12_Engine_Root"]
    crank = bpy.data.objects["Crankshaft_Main"]

    # Crank timing sprocket (20 teeth, R=0.032) parented to Crankshaft
    bm_cs = bmesh.new()
    bm_add_gear_y(bm_cs, 0.028, 0.034, 0.014, cfg.Y_TIMING, n_teeth=20, bore_r=0.018, mat_idx=0, spokes=0)
    cs = make_mesh_obj("Timing_Sprocket_Crank", bm_cs, col_vt, [mats["Mat_Crank_Chrome"]],
                       bevel_w=0.0005, bevel_seg=1, uv_scale=8.0)
    cs.parent = crank

    # 4 Cam timing sprockets (40 teeth, R=0.056) + Timing chain paths
    for bank in ("L", "R"):
        c_in = bpy.data.objects[f"Cam_{bank}_In"]
        c_ex = bpy.data.objects[f"Cam_{bank}_Ex"]
        for label, c_obj, accent in (("In", c_in, mats["Mat_Intake_Cyan"]), ("Ex", c_ex, mats["Mat_ValveCover_Crimson"])):
            bm_g = bmesh.new()
            bm_add_gear_y(bm_g, 0.044, 0.050, 0.012, cfg.Y_TIMING, n_teeth=40, bore_r=0.012, mat_idx=0, spokes=5)
            bm_add_hex_bolt(bm_g, (0, cfg.Y_TIMING - 0.007, 0), (0, -1, 0), radius=0.007, head_h=0.005, mat_idx=1)
            sp = make_mesh_obj(f"Timing_Sprocket_{bank}_{label}", bm_g, col_vt,
                               [mats["Mat_Crank_Chrome"], accent],
                               bevel_w=0.0005, bevel_seg=1, uv_scale=6.0)
            sp.parent = root
            sp.location = (c_obj["cam_x"], 0.0, c_obj["cam_z"])

        # Closed timing chain path wrapping crank sprocket -> outer exhaust cam -> inner intake cam -> back to crank
        px_in, pz_in = c_in["cam_x"], c_in["cam_z"]
        px_ex, pz_ex = c_ex["cam_x"], c_ex["cam_z"]
        sgn = -1.0 if bank == "L" else 1.0
        # Build smooth closed curve in X-Z plane at Y_TIMING
        loop_pts = [
            Vector((sgn * 0.015, cfg.Y_TIMING, -0.028)),
            Vector((px_ex + sgn * 0.045, cfg.Y_TIMING, pz_ex - 0.010)),
            Vector((px_ex, cfg.Y_TIMING, pz_ex + 0.046)),
            Vector((px_in, cfg.Y_TIMING, pz_in + 0.046)),
            Vector((px_in - sgn * 0.040, cfg.Y_TIMING, pz_in - 0.015)),
            Vector((-sgn * 0.005, cfg.Y_TIMING, 0.032)),
        ]
        curve_data = bpy.data.curves.new(f"TimingChain_Path_{bank}", type='CURVE')
        curve_data.dimensions = '3D'
        spline = curve_data.splines.new('NURBS')
        spline.points.add(len(loop_pts) - 1)
        for idx, pt in enumerate(loop_pts):
            spline.points[idx].co = (pt.x, pt.y, pt.z, 1.0)
        spline.use_cyclic_u = True
        spline.order_u = 3
        path_obj = bpy.data.objects.new(f"TimingChain_Path_{bank}", curve_data)
        col_vt.objects.link(path_obj)
        path_obj.parent = root

        # Shared Chain Link Mesh + 46 Follow-Path Links per bank
        bm_lk = bmesh.new()
        bm_add_box_aligned(bm_lk, (0.0, 0.0, 0.0), (0.014, 0.012, 0.008), mat_idx=0)
        bm_add_cylinder_y(bm_lk, 0.0028, -0.007, 0.007, (-0.004, 0), segs=10, mat_idx=1)
        bm_add_cylinder_y(bm_lk, 0.0028, -0.007, 0.007, (0.004, 0), segs=10, mat_idx=1)
        lk_mesh = bpy.data.meshes.new(f"ChainLink_{bank}_Mesh")
        bm_lk.to_mesh(lk_mesh)
        bm_lk.free()
        cfg.box_uv_project(lk_mesh, scale=10.0)
        lk_mesh.materials.append(mats["Mat_Hardware_Brass"])
        lk_mesh.materials.append(mats["Mat_Crank_Chrome"])

        n_links = 44
        for li in range(n_links):
            lo = bpy.data.objects.new(f"ChainLink_{bank}_{li:02d}", lk_mesh)
            col_vt.objects.link(lo)
            lo.parent = root
            con = lo.constraints.new('FOLLOW_PATH')
            con.target = path_obj
            con.use_fixed_location = True
            con.use_curve_follow = True
            con.forward_axis = 'FORWARD_X'
            con.up_axis = 'UP_Y'
            con.offset_factor = li / n_links
            lo["base_offset"] = li / n_links

    # Ghost Translucent Front Timing Cover + Sculpted Aluminum Frame Rim
    bm_tc = bmesh.new()
    # Aluminum perimeter frame around Y = -0.372 (clear of Cylinder #1!)
    bm_add_box_aligned(bm_tc, (0.0, cfg.Y_TIMING + 0.016, -0.015), (0.135, 0.010, 0.095), mat_idx=0)
    for sx in (-1.0, 1.0):
        # Angled side timing rails hugging the V-banks cleanly
        bm_add_box_aligned(bm_tc, (sx * 0.132, cfg.Y_TIMING + 0.014, 0.145), (0.014, 0.020, 0.215),
                           rot_euler=(0, math.radians(30.0 * sx), 0), mat_idx=1)
        bm_add_hex_bolt(bm_tc, (sx * 0.132, cfg.Y_TIMING + 0.002, 0.145), (0, -1, 0), radius=0.0045, head_h=0.005, mat_idx=2)
    tc = make_mesh_obj("Timing_Frame_Front", bm_tc, col_block,
                       [mats["Mat_Block_Gunmetal"], mats["Mat_Machined_Cutaway"], mats["Mat_Hardware_Brass"]],
                       bevel_w=0.0010, bevel_seg=1, uv_scale=3.0)
    tc.parent = root

    # Contoured Ghost Acrylic Timing Cover Shield (rounded V-profile hugging sprockets)
    bm_tcg = bmesh.new()
    pts_shield = [
        (-0.055, cfg.Y_TIMING - 0.014, -0.048),
        (0.055, cfg.Y_TIMING - 0.014, -0.048),
        (0.115, cfg.Y_TIMING - 0.014, 0.030),
        (0.205, cfg.Y_TIMING - 0.014, 0.215),
        (0.185, cfg.Y_TIMING - 0.014, 0.295),
        (0.095, cfg.Y_TIMING - 0.014, 0.305),
        (0.035, cfg.Y_TIMING - 0.014, 0.220),
        (0.000, cfg.Y_TIMING - 0.014, 0.065),
        (-0.035, cfg.Y_TIMING - 0.014, 0.220),
        (-0.095, cfg.Y_TIMING - 0.014, 0.305),
        (-0.185, cfg.Y_TIMING - 0.014, 0.295),
        (-0.205, cfg.Y_TIMING - 0.014, 0.215),
        (-0.115, cfg.Y_TIMING - 0.014, 0.030),
    ]
    n_sh = len(pts_shield)
    v0 = [bm_tcg.verts.new(p) for p in pts_shield]
    v1 = [bm_tcg.verts.new((p[0], p[1] - 0.0045, p[2])) for p in pts_shield]
    for i in range(n_sh):
        inext = (i + 1) % n_sh
        bm_tcg.faces.new((v0[i], v0[inext], v1[inext], v1[i])).material_index = 0
    bm_tcg.faces.new(list(reversed(v0))).material_index = 0
    bm_tcg.faces.new(v1).material_index = 0
    tcg = make_mesh_obj("Timing_Cover_Ghost", bm_tcg, col_block, [mats["Mat_Ghost_Acrylic"]],
                        bevel_w=0.0008, bevel_seg=2, uv_scale=2.0)
    tcg.parent = root
    tcg.visible_shadow = False


def build_intake_and_exhaust(col_block, mats):
    """Build Twin Carbon Intake Plenums (V-valley sightline open), 12 Cyan Runners, and 6-into-1 Burnt Titanium Headers."""
    root = bpy.data.objects["V12_Engine_Root"]

    # 1. Twin Carbon Fiber Plenums straddling V-valley (at X=±0.058, Z=0.395 — leaves central V-valley gap!)
    bm_in = bmesh.new()
    # Slots: 0=Mat_Intake_Carbon, 1=Mat_Intake_Cyan, 2=Mat_Crank_Chrome, 3=Mat_Hardware_Brass
    y0, y1 = cfg.Y_MAIN[0] - 0.02, cfg.Y_MAIN[-1] + 0.01
    for sx in (-0.068, 0.068):
        # Tapered carbon plenum tube
        bm_add_cylinder_y(bm_in, 0.038, y0, y1, (sx, 0.405), segs=28, mat_idx=0)
        # Cyan trim collar rings
        bm_add_cylinder_y(bm_in, 0.041, y0, y0 + 0.012, (sx, 0.405), segs=28, mat_idx=1)
        bm_add_cylinder_y(bm_in, 0.041, y1 - 0.012, y1, (sx, 0.405), segs=28, mat_idx=1)
        # Front Throttle Body + Brass Butterfly Valve
        bm_add_cylinder_y(bm_in, 0.032, y0 - 0.042, y0, (sx, 0.405), segs=24, mat_idx=2)
        bm_add_cylinder_y(bm_in, 0.027, y0 - 0.030, y0 - 0.025, (sx, 0.405), segs=20, mat_idx=3)

    # Central crossover balance tube at rear + fuel rails
    bm_add_cylinder_z(bm_in, 0.016, 0.395, 0.415, (0.0, y1 - 0.03), segs=16, mat_idx=1)
    for sx in (-0.038, 0.038):
        bm_add_cylinder_y(bm_in, 0.008, y0 + 0.01, y1 - 0.01, (sx, 0.328), segs=14, mat_idx=1)

    # 12 Swept Intake Runners (Right bank full cyan-carbon, Left bank sleek curved runners)
    for c in cfg.CYLINDERS:
        rot_b = Matrix.Rotation(math.radians(c["alpha_deg"]), 4, 'Y')
        sgn = 1.0 if c["bank"] == "R" else -1.0
        # Intake port inside bank frame: (-sgn * 0.062, y_port, 0.255)
        p_port = rot_b @ Vector((-sgn * 0.062, 0.0, 0.255))
        p_port.y = c["y"]
        p_plenum = Vector((sgn * 0.068, c["y"], 0.405))
        p_mid = Vector((sgn * 0.024, c["y"], 0.355))
        pts = eval_catmull_rom([p_port, p_mid, p_plenum], samples_per_seg=8)
        bm_add_swept_tube(bm_in, pts, radius=0.019, segs=16, mat_idx=1, cap=True)

    intake = make_mesh_obj("Intake_Manifold_V12", bm_in, col_block,
                           [mats["Mat_Intake_Carbon"], mats["Mat_Intake_Cyan"],
                            mats["Mat_Crank_Chrome"], mats["Mat_Hardware_Brass"]],
                           bevel_w=0.0008, bevel_seg=1, uv_scale=4.0)
    intake.parent = root

    # 2. 6-into-1 Swept Burnt Titanium Exhaust Headers (Left & Right)
    bm_ex = bmesh.new()
    # Slots: 0=Mat_Exhaust_Titanium, 1=Mat_Machined_Cutaway (flanges), 2=Mat_Hardware_Brass
    for bank, alpha_deg in (("R", 30.0), ("L", -30.0)):
        rot_b = Matrix.Rotation(math.radians(alpha_deg), 4, 'Y')
        sgn = 1.0 if bank == "R" else -1.0
        if bank == "R":
            collector = Vector((0.295, 0.285, 0.075))
        else:
            # Left cutaway collector sits low & aft so ALL 6 Left cutaway pistons remain 100% open!
            collector = Vector((-0.265, 0.335, 0.015))
        bank_cyls = [c for c in cfg.CYLINDERS if c["bank"] == bank]
        for c in bank_cyls:
            p_port = rot_b @ Vector((sgn * 0.072, 0.0, 0.256))
            p_port.y = c["y"]
            if bank == "R":
                bm_add_box_aligned(bm_ex, p_port, (0.010, 0.056, 0.036),
                                   rot_euler=(0, math.radians(alpha_deg), 0), mat_idx=1)
                p_out = p_port + Vector((0.095, 0.025, -0.010))
                p_drop = Vector((0.265, c["y"] * 0.45 + 0.14, 0.105))
                pts = eval_catmull_rom([p_port, p_out, p_drop, collector], samples_per_seg=8)
                bm_add_swept_tube(bm_ex, pts, radius=0.0165, segs=16, mat_idx=0, cap=True)
            else:
                # On Left Cutaway Bank: shift port stub behind cyl #1 & sweep steeply down to Z=-0.015 rail
                # so Beat 2 macro (Cyl #1) and Left Side Cutaway (Cyl 1-6) are completely unobstructed!
                if c["num"] == 1:
                    # Cutaway rear-offset exhaust stub so Cyl #1 piston/valves/spark are 100% unobstructed
                    p_start = p_port + Vector((-0.028, 0.052, -0.012))
                    bm_add_box_aligned(bm_ex, p_start, (0.008, 0.024, 0.024),
                                       rot_euler=(0, math.radians(alpha_deg), 0), mat_idx=1)
                else:
                    p_start = p_port
                    bm_add_box_aligned(bm_ex, p_port, (0.009, 0.046, 0.030),
                                       rot_euler=(0, math.radians(alpha_deg), 0), mat_idx=1)
                p_out = p_start + Vector((-0.072, 0.022, -0.075))
                p_drop = Vector((-0.245, max(-0.22, c["y"] * 0.65 + 0.06), -0.010))
                pts = eval_catmull_rom([p_start, p_out, p_drop, collector], samples_per_seg=8)
                bm_add_swept_tube(bm_ex, pts, radius=0.0145, segs=16, mat_idx=0, cap=True)

        # 6-into-1 Merge Collector Cone + Tailpipe stub
        bm_add_swept_tube(bm_ex, [collector, collector + Vector((0, 0.15, -0.012))],
                          radius=0.032, segs=24, mat_idx=0, cap=True)

    ex = make_mesh_obj("Exhaust_Headers_6into1", bm_ex, col_block,
                       [mats["Mat_Exhaust_Titanium"], mats["Mat_Machined_Cutaway"], mats["Mat_Hardware_Brass"]],
                       bevel_w=0.0008, bevel_seg=1, uv_scale=3.0)
    ex.parent = root


def build_vfx_anatomy(col_vfx, cyl_frames, mats):
    """Build 12 normalized chamber gas volumes, 12 spark arcs, 12 combustion point lights, and flow ribbons."""
    root = bpy.data.objects["V12_Engine_Root"]

    for c in cfg.CYLINDERS:
        num = c["num"]
        cf = cyl_frames[num]

        # Normalized chamber gas cylinder: top at z=0 (placed at S_DECK), bottom at z=-1.0
        # Driven scale.z = S_DECK - (s_pin + PISTON_COMP_H) seals gas cleanly to piston crown!
        bm_gas = bmesh.new()
        bm_add_cylinder_z(bm_gas, cfg.R_BORE - 0.0025, -1.0, 0.0, (0, 0), segs=32, mat_idx=0)
        gas = make_mesh_obj(f"Gas_Cyl_{num:02d}", bm_gas, col_vfx,
                            [mats[f"Mat_Gas_Cyl_{num:02d}"]], bevel_w=0.0, uv_scale=4.0)
        gas.parent = cf
        gas.location = (0.0, 0.0, cfg.S_DECK)
        gas.scale = (1.0, 1.0, cfg.S_DECK - cfg.S_CROWN_TDC)
        gas.visible_shadow = False

        # Spark Arc Lightning Bolt across electrode gap (s = 0.241)
        bm_arc = bmesh.new()
        bolt_pts = [
            Vector((0.0, 0.0, 0.003)),
            Vector((-0.002, 0.001, 0.001)),
            Vector((0.0025, -0.001, -0.001)),
            Vector((0.0005, 0.0, -0.003)),
        ]
        bm_add_swept_tube(bm_arc, bolt_pts, radius=0.0011, segs=8, mat_idx=0, cap=True)
        arc = make_mesh_obj(f"SparkArc_{num:02d}", bm_arc, col_vfx,
                            [mats[f"Mat_Spark_Cyl_{num:02d}"]], bevel_w=0.0, uv_scale=10.0)
        arc.parent = cf
        arc.location = (0.0, 0.0, 0.241)
        arc.visible_shadow = False

        # Dynamic Internal Combustion Point Light per Cylinder
        ldata = bpy.data.lights.new(f"Light_Combust_{num:02d}", type='POINT')
        ldata.energy = 0.0
        ldata.shadow_soft_size = 0.022
        ldata.color = (1.0, 0.55, 0.12)
        lobj = bpy.data.objects.new(f"Light_Combust_{num:02d}", ldata)
        col_vfx.objects.link(lobj)
        lobj.parent = cf
        lobj.location = (0.0, 0.0, 0.236)

    # Twisted Intake Cyan Swirl Ribbon & Exhaust Orange Pulse Ribbon inside Cyl #1 for Beat 2 visual clarity!
    cf1 = cyl_frames[1]
    bm_fi = bmesh.new()
    pts_in = [Vector((0.048, 0.0, 0.290)), Vector((0.032, 0.008, 0.262)),
              Vector((0.015, -0.008, 0.238)), Vector((0.0, 0.006, 0.215))]
    bm_add_swept_tube(bm_fi, eval_catmull_rom(pts_in, 6), radius=0.0045, segs=10, mat_idx=0)
    fi = make_mesh_obj("Flow_Intake_Cyl01", bm_fi, col_vfx, [mats["Mat_Flow_Intake"]], bevel_w=0.0, uv_scale=6.0)
    fi.parent = cf1
    fi.visible_shadow = False

    bm_fe = bmesh.new()
    pts_ex = [Vector((-0.012, 0.0, 0.238)), Vector((-0.036, 0.012, 0.252)),
              Vector((-0.068, 0.045, 0.256)), Vector((-0.115, 0.105, 0.240))]
    bm_add_swept_tube(bm_fe, eval_catmull_rom(pts_ex, 6), radius=0.0045, segs=10, mat_idx=0)
    fe = make_mesh_obj("Flow_Exhaust_Cyl01", bm_fe, col_vfx, [mats["Mat_Flow_Exhaust"]], bevel_w=0.0, uv_scale=6.0)
    fe.parent = cf1
    fe.visible_shadow = False


def run():
    reset_scene()
    mats = ensure_placeholder_materials()
    col_block = cfg.ensure_collection("01_Block_Cutaway")
    col_rot = cfg.ensure_collection("02_Rotating_Assembly")
    col_vt = cfg.ensure_collection("03_Valvetrain_DOHC")
    col_vfx = cfg.ensure_collection("04_4Stroke_VFX_Anatomy")

    root, cyl_frames = build_hierarchy(col_block)
    build_crankshaft_and_flywheel(col_rot, root, mats)
    build_pistons_and_conrods(col_rot, cyl_frames, mats)
    build_block_sleeves_and_pan(col_block, cyl_frames, mats)
    build_heads_valvecovers_and_sparkplugs(col_block, col_vt, cyl_frames, mats)
    build_timing_drive_and_cover(col_block, col_vt, mats)
    build_intake_and_exhaust(col_block, mats)
    build_vfx_anatomy(col_vfx, cyl_frames, mats)

    bpy.ops.wm.save_as_mainfile(filepath=cfg.BLEND_PATH)
    print(f"PHASE1_DONE: Objects={len(bpy.data.objects)}, Meshes={len(bpy.data.meshes)}, Saved={cfg.BLEND_PATH}")


if __name__ == "__main__":
    run()
