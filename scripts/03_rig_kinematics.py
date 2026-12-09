import sys
import os
import math
import bpy
from mathutils import Vector

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import v12_config as cfg


def clear_drivers_on(id_block):
    if id_block.animation_data and id_block.animation_data.drivers:
        for fc in list(id_block.animation_data.drivers):
            id_block.driver_remove(fc.data_path, fc.array_index)


def add_scripted_driver(id_block, data_path, index, expr, ctrl_obj):
    if index is None or index < 0:
        fcurve = id_block.driver_add(data_path)
    else:
        fcurve = id_block.driver_add(data_path, index)
    drv = fcurve.driver
    drv.type = 'SCRIPTED'
    drv.expression = expr
    var = drv.variables.new()
    var.name = "th"
    var.type = 'SINGLE_PROP'
    tgt = var.targets[0]
    tgt.id_type = 'OBJECT'
    tgt.id = ctrl_obj
    tgt.data_path = '["crank_angle"]'
    return fcurve


def get_or_create_master_ctrl():
    ctrl = bpy.data.objects.get("V12_Master_Ctrl")
    if ctrl is None:
        ctrl = bpy.data.objects.new("V12_Master_Ctrl", None)
        ctrl.empty_display_type = 'SPHERE'
        ctrl.empty_display_size = 0.05
        col = cfg.ensure_collection("02_Rotating_Assembly")
        col.objects.link(ctrl)
    ctrl["crank_angle"] = 0.0
    try:
        ui = ctrl.id_properties_ui("crank_angle")
        ui.update(min=-1e6, max=1e6, soft_min=-1e4, soft_max=1e4)
    except Exception:
        pass
    return ctrl


def stroke_expressions(fire_rad):
    """Return exact 720-deg periodic driver expressions for all 4 strokes + spark."""
    # Spark flash: centered at fire_rad + 2 deg
    sp = f"(max(0.0, (cos(0.5*(th - ({fire_rad + 0.035:.6f}))) - 0.994) / 0.006)**1.4)"
    # Power stroke: fire_rad + 75 deg (1.309 rad)
    pw = f"(max(0.0, (cos(0.5*(th - ({fire_rad + 1.309:.6f}))) - 0.74) / 0.26)**0.85)"
    # Exhaust stroke: fire_rad + 260 deg (4.538 rad)
    ex = f"(max(0.0, (cos(0.5*(th - ({fire_rad + 4.538:.6f}))) - 0.72) / 0.28)**0.9)"
    # Intake stroke: fire_rad + 455 deg (7.941 rad)
    in_ = f"(max(0.0, (cos(0.5*(th - ({fire_rad + 7.941:.6f}))) - 0.72) / 0.28)**0.9)"
    # Compression stroke: fire_rad + 635 deg (11.083 rad)
    co = f"(max(0.0, (cos(0.5*(th - ({fire_rad + 11.083:.6f}))) - 0.75) / 0.25)**0.9)"
    return in_, co, sp, pw, ex


def rig_all(ctrl):
    # 1. Crankshaft & Auxiliary Pulleys
    crank = bpy.data.objects["Crankshaft_Main"]
    clear_drivers_on(crank)
    add_scripted_driver(crank, "rotation_euler", 1, "th", ctrl)

    pulley_ratios = [
        ("Pulley_Alternator", 0.088 / 0.044),
        ("Pulley_WaterPump", 0.088 / 0.052),
        ("Pulley_Idler", -0.088 / 0.032),
    ]
    for pname, ratio in pulley_ratios:
        pobj = bpy.data.objects.get(pname)
        if pobj:
            clear_drivers_on(pobj)
            add_scripted_driver(pobj, "rotation_euler", 1, f"{ratio:.6f} * th", ctrl)

    # 2. Camshafts & Cam Sprockets (0.5x Crank RPM)
    for bank in ("L", "R"):
        for kind in ("In", "Ex"):
            for prefix in ("Cam", "Timing_Sprocket"):
                obj = bpy.data.objects.get(f"{prefix}_{bank}_{kind}")
                if obj:
                    clear_drivers_on(obj)
                    add_scripted_driver(obj, "rotation_euler", 1, "0.5 * th", ctrl)

    # 3. Timing Chain Links
    for bank in ("L", "R"):
        sgn = 1.0 if bank == "R" else -1.0
        for obj in bpy.data.objects:
            if obj.name.startswith(f"ChainLink_{bank}_") and "base_offset" in obj:
                clear_drivers_on(obj)
                base_off = float(obj["base_offset"])
                con = obj.constraints.get("Follow Path")
                if con:
                    speed = sgn * 0.031 / 0.88
                    add_scripted_driver(
                        obj,
                        'constraints["Follow Path"].offset_factor',
                        -1,
                        f"({base_off:.6f} + th * ({speed:.6f})) % 1.0",
                        ctrl,
                    )

    # 4. 12 Pistons, ConRods, Valves, Springs, Chamber Gas, Spark Arcs, Combustion Lights
    for c in cfg.CYLINDERS:
        num = c["num"]
        g_rad = math.radians(c["phase_offset_deg"])
        fire_rad = math.radians(c["fire_deg"])

        phi = f"(th + {g_rad:.8f})"
        s_expr = f"(0.039*cos({phi}) + sqrt(0.024336 - (0.039*sin({phi}))**2))"

        piston = bpy.data.objects[f"Piston_{num:02d}"]
        clear_drivers_on(piston)
        add_scripted_driver(piston, "location", 2, s_expr, ctrl)

        rod = bpy.data.objects[f"ConRod_{num:02d}"]
        clear_drivers_on(rod)
        add_scripted_driver(rod, "location", 2, s_expr, ctrl)
        add_scripted_driver(rod, "rotation_euler", 1, f"-asin(0.25*sin({phi}))", ctrl)

        gas = bpy.data.objects[f"Gas_Cyl_{num:02d}"]
        clear_drivers_on(gas)
        add_scripted_driver(gas, "scale", 2, f"max(0.002, 0.230 - ({s_expr} + 0.032))", ctrl)

        # Valves & Springs
        peak_in = fire_rad + math.radians(460.0)
        peak_ex = fire_rad + math.radians(260.0)
        lift_in = f"(0.0105 * (max(0.0, (cos(0.5*(th - {peak_in:.8f})) - 0.737277) / 0.262723))**1.6)"
        lift_ex = f"(0.0105 * (max(0.0, (cos(0.5*(th - {peak_ex:.8f})) - 0.737277) / 0.262723))**1.6)"

        for kind, lift_expr in (("In", lift_in), ("Ex", lift_ex)):
            for v_idx in (1, 2):
                val = bpy.data.objects[f"Valve_C{num:02d}_{kind}_{v_idx}"]
                clear_drivers_on(val)
                add_scripted_driver(val, "location", 2, f"-{lift_expr}", ctrl)

                spg = bpy.data.objects[f"Spring_C{num:02d}_{kind}_{v_idx}"]
                clear_drivers_on(spg)
                add_scripted_driver(spg, "scale", 2, f"1.0 - ({lift_expr} / 0.044)", ctrl)

        # 4-Stroke Shader Value Nodes + Spark Arc + Point Light
        in_e, co_e, sp_e, pw_e, ex_e = stroke_expressions(fire_rad)
        mg = bpy.data.materials[f"Mat_Gas_Cyl_{num:02d}"]
        clear_drivers_on(mg.node_tree)
        for vname, expr in (
            ("Intake_Fac", in_e),
            ("Comp_Fac", co_e),
            ("Spark_Fac", sp_e),
            ("Power_Fac", pw_e),
            ("Exhaust_Fac", ex_e),
            ("Noise_Scroll", "0.18 * th"),
        ):
            nd = mg.node_tree.nodes.get(vname)
            if nd:
                add_scripted_driver(nd.outputs[0], "default_value", -1, expr, ctrl)

        ms = bpy.data.materials[f"Mat_Spark_Cyl_{num:02d}"]
        clear_drivers_on(ms.node_tree)
        nd_sp = ms.node_tree.nodes.get("Spark_Fac")
        if nd_sp:
            add_scripted_driver(nd_sp.outputs[0], "default_value", -1, sp_e, ctrl)

        arc = bpy.data.objects[f"SparkArc_{num:02d}"]
        clear_drivers_on(arc)
        arc_sc = f"(1.0 if {sp_e} > 0.02 else 0.001)"
        for ax in (0, 1, 2):
            add_scripted_driver(arc, "scale", ax, arc_sc, ctrl)

        lobj = bpy.data.objects[f"Light_Combust_{num:02d}"]
        clear_drivers_on(lobj.data)
        # Read the 5 already-driven stroke factors from Mat_Gas_Cyl_{num:02d} (stays well under 255-char driver limit)
        mat_gas = bpy.data.materials[f"Mat_Gas_Cyl_{num:02d}"]

        def add_light_driver(prop, idx, expr):
            fc = lobj.data.driver_add(prop) if idx < 0 else lobj.data.driver_add(prop, idx)
            d = fc.driver
            d.type = 'SCRIPTED'
            d.expression = expr
            for vname, nname in (("i", "Intake_Fac"), ("c", "Comp_Fac"), ("s", "Spark_Fac"), ("p", "Power_Fac"), ("e", "Exhaust_Fac")):
                v = d.variables.new()
                v.name = vname
                v.type = 'SINGLE_PROP'
                v.targets[0].id_type = 'NODETREE'
                v.targets[0].id = mat_gas.node_tree
                v.targets[0].data_path = f'nodes["{nname}"].outputs[0].default_value'

        add_light_driver("energy", -1, "3.5*s + 1.8*p + 0.65*e + 0.45*i + 0.60*c")
        add_light_driver("color", 0, "(0.95*s + 1.0*p + 1.0*e + 0.04*i + 0.65*c) / max(0.001, s+p+e+i+c)")
        add_light_driver("color", 1, "(0.98*s + 0.45*p + 0.16*e + 0.88*i + 0.90*c) / max(0.001, s+p+e+i+c)")
        add_light_driver("color", 2, "(1.0*s + 0.03*p + 0.01*e + 1.0*i + 1.0*c) / max(0.001, s+p+e+i+c)")

    # Flow Ribbons on Cyl #1
    in_1, _, _, _, ex_1 = stroke_expressions(math.radians(cfg.CYLINDERS[0]["fire_deg"]))
    for mname, fexpr, s_dir in (("Mat_Flow_Intake", in_1, "-0.35*th"), ("Mat_Flow_Exhaust", ex_1, "0.45*th")):
        fm = bpy.data.materials.get(mname)
        if fm and fm.node_tree:
            clear_drivers_on(fm.node_tree)
            nf = fm.node_tree.nodes.get("Flow_Fac")
            ns = fm.node_tree.nodes.get("Noise_Scroll")
            if nf:
                add_scripted_driver(nf.outputs[0], "default_value", -1, f"min(0.88, {fexpr}*1.1)", ctrl)
            if ns:
                add_scripted_driver(ns.outputs[0], "default_value", -1, s_dir, ctrl)


def audit_zero_clipping(ctrl):
    """Evaluate depsgraph across full 720-deg cycle and verify zero mechanical clipping."""
    scene = bpy.context.scene
    max_pin_err = 0.0
    min_valve_clear = 999.0
    min_cw_clear = 999.0
    min_rod_wall_clear = 999.0
    peak_power_angles = {}

    for deg in range(0, 720, 20):
        th = math.radians(deg)
        ctrl["crank_angle"] = th
        ctrl.update_tag()
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()

        crank_eval = bpy.data.objects["Crankshaft_Main"].evaluated_get(deps)
        for c in cfg.CYLINDERS:
            num = c["num"]
            cf = bpy.data.objects[f"Cyl_{num:02d}_Frame"].evaluated_get(deps)
            piston = bpy.data.objects[f"Piston_{num:02d}"].evaluated_get(deps)
            rod = bpy.data.objects[f"ConRod_{num:02d}"].evaluated_get(deps)

            # 1. Big-end world position vs Crankpin world center
            bigend_world = rod.matrix_world @ Vector((0.0, 0.0, -cfg.ROD_L))
            g = math.radians(c["gamma_deg"])
            pin_local = Vector((cfg.CRANK_R * math.sin(g), c["y"], cfg.CRANK_R * math.cos(g)))
            pin_world = crank_eval.matrix_world @ pin_local
            pin_err = (bigend_world - pin_world).length
            max_pin_err = max(max_pin_err, pin_err)

            # 2. Piston crown vs all 4 valves clearance along cylinder Z
            s_crown = piston.location.z + cfg.PISTON_COMP_H
            for kind in ("In", "Ex"):
                for v_idx in (1, 2):
                    val = bpy.data.objects[f"Valve_C{num:02d}_{kind}_{v_idx}"].evaluated_get(deps)
                    # Valve head center in Cyl_Frame local Z
                    vh_local = cf.matrix_world.inverted() @ val.matrix_world.translation
                    clear_v = vh_local.z - s_crown
                    min_valve_clear = min(min_valve_clear, clear_v)

            # 3. Piston skirt BDC vs counterweight outer radius
            s_skirt = piston.location.z - cfg.PISTON_SKIRT_H
            min_cw_clear = min(min_cw_clear, s_skirt - cfg.R_CW)

            # 4. Con-rod shaft vs sleeve wall at max swing (s=0.105 sleeve bottom)
            rod_ang = abs(rod.rotation_euler.y)
            # At sleeve bottom s=0.105, distance below pin is s_pin - 0.105
            if piston.location.z > cfg.S_SLEEVE_BOT:
                dx_rod = (piston.location.z - cfg.S_SLEEVE_BOT) * math.sin(rod_ang) + 0.011
                min_rod_wall_clear = min(min_rod_wall_clear, cfg.R_BORE - dx_rod)

            # 5. Track peak Power_Fac angle
            mg = bpy.data.materials[f"Mat_Gas_Cyl_{num:02d}"]
            pw_val = mg.node_tree.nodes["Power_Fac"].outputs[0].default_value
            if num not in peak_power_angles or pw_val > peak_power_angles[num][0]:
                peak_power_angles[num] = (pw_val, deg)

    # Power peaks ~75 deg after TDC, so unwrap relative to 75 deg before sorting
    ordered_by_angle = [
        k for k, _ in sorted(peak_power_angles.items(), key=lambda kv: (kv[1][1] - 60) % 720)
    ]
    print("=== V12 ZERO-CLIPPING & KINEMATIC AUDIT ===")
    print(f"Max Big-End <-> Crankpin Error : {max_pin_err*1000:.4f} mm (limit < 0.50 mm)")
    print(f"Min Piston Crown <-> Valve Gap : {min_valve_clear*1000:.2f} mm (limit > 3.00 mm)")
    print(f"Min Piston Skirt <-> CW Gap    : {min_cw_clear*1000:.2f} mm (limit > 15.00 mm)")
    print(f"Min ConRod <-> Sleeve Wall Gap : {min_rod_wall_clear*1000:.2f} mm (limit > 15.00 mm)")
    print(f"Verified Peak Power Order      : {ordered_by_angle}")

    assert max_pin_err < 0.0005, f"Big-end error too large: {max_pin_err}"
    assert min_valve_clear > 0.003, f"Valve-piston interference: {min_valve_clear}"
    assert min_cw_clear > 0.015, f"Skirt-counterweight clearance too tight: {min_cw_clear}"
    assert min_rod_wall_clear > 0.015, f"Rod-sleeve clearance too tight: {min_rod_wall_clear}"
    assert ordered_by_angle == cfg.FIRING_ORDER, f"Firing order mismatch: {ordered_by_angle}"
    print("AUDIT_ALL_PASS")


def keyframe_speed_ramp(ctrl):
    """Animate crank_angle across 1-1800 frames matching all 6 speed-ramped beats."""
    if ctrl.animation_data and ctrl.animation_data.action:
        bpy.data.actions.remove(ctrl.animation_data.action)

    # Beat 1 (1-120): Fast Hook rev (0 -> 1790 deg) easing smoothly into Cyl #1 Intake
    # Beat 2 (120-420): 0.15x Slow-Mo across full 4-stroke cycle of Cyl #1 (1790 -> 2530 deg)
    #   Cyl #1 fire_deg=0 -> Cycle starts at 2160 deg (6 rev):
    #     1800+360=2160 -> Wait! 1800 % 720 == 360 (Exhaust TDC = start of Intake)!
    #     Let's align precisely: 1800 deg = 2*720 + 360 = exact start of Cyl #1 Intake!
    #     Then: 1800..1980 = Intake (Cyan), 1980..2160 = Compression (Blue-White),
    #           2160 = Spark Ignition! 2160..2340 = Power (Neon Orange-Gold),
    #           2340..2520 = Exhaust (Red-Orange)!
    # Beat 3 (420-780): Under-crank 12-rod wave harmony (2520 -> 6120 deg)
    # Beat 4 (780-1140): DOHC Valvetrain ripple dance (6120 -> 9000 deg)
    # Beat 5 (1140-1500): Vertigo Redline crescendo (9000 -> 15480 deg)
    # Beat 6 (1500-1800): Hero 360 spin + dramatic ease-out freeze (15480 -> 20880 deg)
    keys_deg = [
        (1, 0.0),
        (120, 1785.0),
        (195, 1935.0),   # Beat 2: Intake mid (f155 ~1860 deg)
        (240, 2060.0),   # Beat 2: Compression (f240 ~2060 deg)
        (272, 2162.0),   # Beat 2: SPARK IGNITION! (2160 deg = 3*720 exact!)
        (345, 2340.0),   # Beat 2: Power end / Exhaust start
        (420, 2520.0),   # Beat 2: Exhaust end
        (780, 6120.0),   # Beat 3 end
        (1140, 9000.0),  # Beat 4 end
        (1500, 15480.0), # Beat 5 Redline end
        (1750, 20520.0), # Beat 6 decelerate
        (1800, 20880.0), # Beat 6 hero freeze
    ]
    for fr, deg in keys_deg:
        ctrl["crank_angle"] = math.radians(deg)
        ctrl.keyframe_insert(data_path='["crank_angle"]', frame=fr)

    # Smooth BEZIER interpolation with natural speed-ramp flow
    if ctrl.animation_data and ctrl.animation_data.action:
        for fc in ctrl.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = 'BEZIER'
                kp.handle_left_type = 'AUTO_CLAMPED'
                kp.handle_right_type = 'AUTO_CLAMPED'


def run():
    ctrl = get_or_create_master_ctrl()
    rig_all(ctrl)
    audit_zero_clipping(ctrl)
    keyframe_speed_ramp(ctrl)

    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 1800
    scene.render.fps = 30
    scene.frame_set(272)

    bpy.ops.wm.save_as_mainfile(filepath=cfg.BLEND_PATH)
    print("PHASE3_DONE: Kinematics, Drivers, Speed-Ramp & Zero-Clipping Audit Verified!")


if __name__ == "__main__":
    run()
