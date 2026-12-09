import os
import math
import glob
import bpy
import bmesh
from mathutils import Vector, Matrix

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPTS_DIR)
ASSETS_DIR = os.path.join(PROJECT_DIR, "assets")
PREVIEWS_DIR = os.path.join(PROJECT_DIR, "previews")
RENDERS_DIR = os.path.join(PROJECT_DIR, "renders")
BLEND_PATH = os.path.join(PROJECT_DIR, "v12_engine.blend")

# ==============================================================================
# 60-DEGREE V12 MECHANICAL DIMENSIONS (METERS) — ZERO-CLIPPING BUDGET
# ==============================================================================
# Crankshaft along Y axis (X=0, Z=0). Front (Pulley/Timing) = -Y, Rear (Flywheel) = +Y
# Left Bank (Cyl 1-6): -X side, alpha = -30 deg, axis = (-0.5, 0, +0.8660254)
# Right Bank (Cyl 7-12): +X side, alpha = +30 deg, axis = (+0.5, 0, +0.8660254)

BORE = 0.092
R_BORE = BORE * 0.5            # 0.046 m
R_SLEEVE_OUT = 0.0515          # 5.5 mm sleeve wall

STROKE = 0.078
CRANK_R = STROKE * 0.5         # 0.039 m
ROD_L = 0.156                  # 4 * CRANK_R (max rod swing = 14.48 deg)

PISTON_COMP_H = 0.032          # Wrist pin center -> piston crown top
PISTON_SKIRT_H = 0.024         # Wrist pin center -> piston skirt bottom

S_TDC = ROD_L + CRANK_R        # 0.195 m (pin at TDC)
S_BDC = ROD_L - CRANK_R        # 0.117 m (pin at BDC)
S_CROWN_TDC = S_TDC + PISTON_COMP_H  # 0.227 m
S_DECK = 0.230                 # 3 mm quench clearance at TDC
S_CHAMBER_ROOF = 0.246         # Pent-roof combustion dome apex
S_SLEEVE_BOT = 0.105           # Below BDC pin (0.117), skirt bottom at BDC is 0.093

R_MAIN = 0.031
R_PIN = 0.026
R_CW = 0.072                   # Clearance to piston skirt at BDC = 0.117-0.024-0.072 = 0.021 m (21 mm!)
R_BIGEND_OUT = 0.036

PITCH = 0.112                  # Longitudinal cylinder pitch
Y_THROW = [(k - 2.5) * PITCH for k in range(6)]   # -0.280 .. +0.280
Y_MAIN = [(j - 3.0) * PITCH for j in range(7)]    # -0.336 .. +0.336

CONROD_SIDE_OFFSET = 0.011     # Left rod at Y_THROW - 0.011, Right rod at Y_THROW + 0.011
CONROD_BIGEND_W = 0.019        # 3 mm gap between paired rods

Y_TIMING = -0.388
Y_PULLEY = -0.435
Y_FLYWHEEL = 0.395

# Valvetrain
VALVE_TILT_DEG = 18.0
VALVE_SEAT_S = 0.241           # Along cyl axis
VALVE_X_OFF_IN = -0.020        # Toward V-valley center (for Right bank; mirrored for Left)
VALVE_X_OFF_EX = 0.020         # Outward
VALVE_Y_OFF = 0.019            # Dual intake + dual exhaust per cylinder
R_VALVE_IN = 0.017
R_VALVE_EX = 0.015
VALVE_LIFT = 0.0105            # Non-interference clearance >= 4 mm even at TDC
CAM_S = 0.312                  # Along cyl axis
CAM_X_OFF = 0.042              # Transverse offset in bank frame

# ==============================================================================
# AUTHENTIC 60-DEG V12 FIRING ORDER & MIRROR-SYMMETRIC CRANKPIN PHASES
# ==============================================================================
# Firing order: 1 - 7 - 5 - 11 - 3 - 9 - 6 - 12 - 2 - 8 - 4 - 10 (every 60 deg over 720 deg)
FIRING_ORDER = [1, 7, 5, 11, 3, 9, 6, 12, 2, 8, 4, 10]
GAMMA_DEG = [330.0, 210.0, 90.0, 90.0, 210.0, 330.0]

CYLINDERS = []
for c in range(1, 13):
    if c <= 6:
        bank = "L"
        throw = c - 1
        alpha_deg = -30.0
        y_pos = Y_THROW[throw] - CONROD_SIDE_OFFSET
    else:
        bank = "R"
        throw = c - 7
        alpha_deg = 30.0
        y_pos = Y_THROW[throw] + CONROD_SIDE_OFFSET
    gamma_deg = GAMMA_DEG[throw]
    fire_deg = FIRING_ORDER.index(c) * 60.0
    # TDC condition in Crankshaft rotation_euler.y = theta:
    # Local crankpin vector in X-Z plane rotated by +theta around +Y:
    # Wait: in Blender right-handed coords, +rotation_euler.y rotates +X toward -Z and +Z toward +X.
    # If crankpin rest angle at theta=0 is placed at angle GAMMA from +Z toward -X (so x = -r*sin(G), z = r*cos(G)),
    # then rotating by +theta around +Y changes angle to (theta + G) from +Z toward -X? Let's verify:
    # R_y(th) * [x, z] = [x*cos(th) + z*sin(th), -x*sin(th) + z*cos(th)]
    # With x = -r*sin(G), z = r*cos(G):
    # x' = -r*sin(G)*cos(th) + r*cos(G)*sin(th) = r*sin(th - G) -> wait!
    # Let's define crankpin rest angle cleanly!
    # If pin at theta=0 is at (x = r*sin(G), z = r*cos(G)) (angle G from +Z toward +X, i.e., clockwise looking from -Y/+Y?):
    # Actually R_y(th) * [r*sin(G), r*cos(G)]:
    # x' = r*sin(G)*cos(th) + r*cos(G)*sin(th) = r*sin(G + th)
    # z' = -r*sin(G)*sin(th) + r*cos(G)*cos(th) = r*cos(G + th)
    # Cylinder bank axis (tilted by alpha around +Y):
    # axis = R_y(alpha) * [0, 1] = [sin(alpha), cos(alpha)]
    # Pin aligned with cylinder axis (TDC!) when G + th == alpha (mod 360)!
    #Wait: at firing TDC theta = fire_deg, we want (G + fire_deg - alpha) % 360 == 0!
    # Let's check for Cyl 1: fire_deg=0, alpha=-30, G=330 -> (330 + 0 - (-30)) = 360 % 360 == 0!!
    # Check Cyl 7: fire_deg=60, alpha=+30, G=330 -> (330 + 60 - 30) = 360 % 360 == 0!!
    # Check Cyl 5: fire_deg=120, alpha=-30, G=210 -> (210 + 120 + 30) = 360 % 360 == 0!!
    # Check Cyl 11: fire_deg=180, alpha=+30, G=210 -> (210 + 180 - 30) = 360 % 360 == 0!!
    # Check Cyl 3: fire_deg=240, alpha=-30, G=90 -> (90 + 240 + 30) = 360 % 360 == 0!!
    # Check Cyl 9: fire_deg=300, alpha=+30, G=90 -> (90 + 300 - 30) = 360 % 360 == 0!!
    # Check Cyl 6: fire_deg=360, alpha=-30, G=330 -> (330 + 360 + 30) = 720 % 360 == 0!!
    # Check Cyl 12: fire_deg=420, alpha=+30, G=330 -> (330 + 420 - 30) = 720 % 360 == 0!!
    # Check Cyl 2: fire_deg=480, alpha=-30, G=210 -> (210 + 480 + 30) = 720 % 360 == 0!!
    # Check Cyl 8: fire_deg=540, alpha=+30, G=210 -> (210 + 540 - 30) = 720 % 360 == 0!!
    # Check Cyl 4: fire_deg=600, alpha=-30, G=90 -> (90 + 600 + 30) = 720 % 360 == 0!!
    # Check Cyl 10: fire_deg=660, alpha=+30, G=90 -> (90 + 660 - 30) = 720 % 360 == 0!!
    assert abs((fire_deg + gamma_deg - alpha_deg) % 360.0) < 1e-6, (
        f"TDC mismatch on Cyl {c}: fire={fire_deg}, G={gamma_deg}, alpha={alpha_deg}"
    )
    CYLINDERS.append({
        "num": c,
        "bank": bank,
        "throw": throw,
        "alpha_deg": alpha_deg,
        "gamma_deg": gamma_deg,
        "fire_deg": fire_deg,
        "phase_offset_deg": gamma_deg - alpha_deg,
        "y": y_pos,
    })

# Verify all 12 firing angles are unique 0..660 step 60
assert sorted(c["fire_deg"] for c in CYLINDERS) == [i * 60.0 for i in range(12)]


def find_pbr_maps(asset_folder_name):
    """Locate PBR texture maps inside ASSETS_DIR/<asset_folder_name> safely."""
    base = os.path.join(ASSETS_DIR, asset_folder_name)
    all_files = glob.glob(os.path.join(base, "**", "*.*"), recursive=True)
    maps = {}
    for f in all_files:
        low = os.path.basename(f).lower()
        if not low.endswith((".jpg", ".png", ".exr", ".hdr")):
            continue
        if "_color" in low or "_diff" in low:
            maps["color"] = f
        elif "_normalgl" in low or "_nor_gl" in low:
            maps["normal"] = f
        elif "_roughness" in low or "_rough" in low:
            maps["roughness"] = f
        elif "_metalness" in low or "_metallic" in low:
            maps["metalness"] = f
        elif "_ambientocclusion" in low or "_ao" in low:
            maps["ao"] = f
        elif low.endswith((".hdr", ".exr")) and "hdri" not in maps:
            maps["hdri"] = f
    return maps


def box_uv_project(mesh, scale=3.0):
    """Pure bmesh tri-planar box UV unwrap (zero stretching, headless-safe)."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * scale, co.y * scale
            elif ax >= ay and ax >= az:
                u, v = co.y * scale, co.z * scale
            else:
                u, v = co.x * scale, co.z * scale
            loop[uv_layer].uv = (u + 0.5, v + 0.5)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def smooth_mesh(obj):
    """Blender 4.2 safe smooth shading (never touches deprecated mesh.use_auto_smooth)."""
    mesh = obj.data
    n_polys = len(mesh.polygons)
    if n_polys > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * n_polys)
        mesh.update()


def add_bevel_and_wn(obj, width=0.0014, segments=2, angle_deg=32.0):
    """Add crisp bevel + weighted normal modifier stack for realistic mechanical highlights."""
    smooth_mesh(obj)
    bev = obj.modifiers.new(name="Bevel", type='BEVEL')
    bev.width = width
    bev.segments = segments
    bev.limit_method = 'ANGLE'
    bev.angle_limit = math.radians(angle_deg)
    bev.use_clamp_overlap = True
    bev.harden_normals = False

    wn = obj.modifiers.new(name="WeightedNormal", type='WEIGHTED_NORMAL')
    wn.keep_sharp = True
    wn.weight = 50


def ensure_collection(name, parent=None):
    """Get or create a collection and link it under parent (or scene root)."""
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    target_parent = parent if parent is not None else bpy.context.scene.collection
    if col.name not in [c.name for c in target_parent.children]:
        target_parent.children.link(col)
    return col


def link_to_collection(obj, col):
    """Move object cleanly into target collection."""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
