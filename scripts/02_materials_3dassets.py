import sys
import os
import math
import bpy

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import v12_config as cfg

_IMG_CACHE = {}


def load_image(path, colorspace="sRGB"):
    if not path or not os.path.exists(path):
        return None
    key = (os.path.abspath(path), colorspace)
    if key in _IMG_CACHE:
        return _IMG_CACHE[key]
    img = bpy.data.images.load(path, check_existing=True)
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    _IMG_CACHE[key] = img
    return img


def set_socket(node, names, value):
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return True
    return False


def clear_and_init_mat(mat_name):
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (550, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf, out


def build_stylized_pbr_material(
    mat_name,
    asset_folder,
    c_dark,
    c_light,
    metallic=0.90,
    rough_range=(0.20, 0.42),
    normal_strength=0.45,
    uv_scale=2.5,
    ao_distance=0.06,
    ao_dark=(0.08, 0.10, 0.14, 1.0),
    rim_tint=(0.85, 0.94, 1.0, 1.0),
    rim_strength=0.14,
    coat_weight=0.0,
    coat_rough=0.10,
    emission_color=None,
    emission_strength=0.0,
):
    """Build Stylized Realistic-Cartoon PBR shader driven by real 3d-assets maps + AO + Rim."""
    mat, nt, bsdf, out = clear_and_init_mat(mat_name)
    maps = cfg.find_pbr_maps(asset_folder)

    # UV + Mapping
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-950, 0)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.location = (-750, 0)
    mapping.inputs["Scale"].default_value = (uv_scale, uv_scale, uv_scale)
    nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])

    # Base Color pipeline: Image -> HSV -> ColorRamp (Stylized 2-stop palette)
    base_source = None
    if "color" in maps:
        tex_col = nt.nodes.new("ShaderNodeTexImage")
        tex_col.location = (-500, 320)
        tex_col.image = load_image(maps["color"], "sRGB")
        nt.links.new(mapping.outputs["Vector"], tex_col.inputs["Vector"])

        hsv = nt.nodes.new("ShaderNodeHueSaturation")
        hsv.location = (-250, 320)
        hsv.inputs["Saturation"].default_value = 0.25
        hsv.inputs["Value"].default_value = 1.05
        nt.links.new(tex_col.outputs["Color"], hsv.inputs["Color"])

        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.location = (-40, 320)
        ramp.color_ramp.elements[0].position = 0.22
        ramp.color_ramp.elements[0].color = c_dark
        ramp.color_ramp.elements[1].position = 0.80
        ramp.color_ramp.elements[1].color = c_light
        nt.links.new(hsv.outputs["Color"], ramp.inputs["Fac"])
        base_source = ramp.outputs["Color"]
    else:
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.location = (-40, 320)
        rgb.outputs[0].default_value = c_light
        base_source = rgb.outputs[0]

    # Ambient Occlusion Cavity Darkening (comic-mechanical readability)
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (-250, 560)
    ao.samples = 8
    ao.inputs["Distance"].default_value = ao_distance

    ao_ramp = nt.nodes.new("ShaderNodeValToRGB")
    ao_ramp.location = (-40, 560)
    ao_ramp.color_ramp.elements[0].position = 0.15
    ao_ramp.color_ramp.elements[0].color = ao_dark
    ao_ramp.color_ramp.elements[1].position = 0.88
    ao_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(ao.outputs["AO"], ao_ramp.inputs["Fac"])

    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = 'RGBA'
    mix_ao.blend_type = 'MULTIPLY'
    mix_ao.location = (200, 380)
    mix_ao.inputs["Factor"].default_value = 0.85
    nt.links.new(base_source, mix_ao.inputs[6])
    nt.links.new(ao_ramp.outputs["Color"], mix_ao.inputs[7])

    # Crisp Stylized Fresnel Edge Highlight + Grazing Ink Contour
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-40, 740)
    lw.inputs["Blend"].default_value = 0.24

    mix_rim = nt.nodes.new("ShaderNodeMix")
    mix_rim.data_type = 'RGBA'
    mix_rim.blend_type = 'ADD'
    mix_rim.location = (360, 380)
    nt.links.new(lw.outputs["Fresnel"], mix_rim.inputs["Factor"])
    nt.links.new(mix_ao.outputs[2], mix_rim.inputs[6])
    mix_rim.inputs[7].default_value = (
        rim_tint[0] * rim_strength,
        rim_tint[1] * rim_strength,
        rim_tint[2] * rim_strength,
        1.0,
    )
    nt.links.new(mix_rim.outputs[2], bsdf.inputs["Base Color"])

    # Roughness Map -> Map Range
    if "roughness" in maps:
        tex_r = nt.nodes.new("ShaderNodeTexImage")
        tex_r.location = (-500, 20)
        tex_r.image = load_image(maps["roughness"], "Non-Color")
        nt.links.new(mapping.outputs["Vector"], tex_r.inputs["Vector"])

        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.location = (-180, 20)
        mr.inputs["To Min"].default_value = rough_range[0]
        mr.inputs["To Max"].default_value = rough_range[1]
        nt.links.new(tex_r.outputs["Color"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = 0.5 * (rough_range[0] + rough_range[1])

    # Metallic Map blended with target metallic
    if "metalness" in maps and metallic > 0.5:
        tex_m = nt.nodes.new("ShaderNodeTexImage")
        tex_m.location = (-500, -240)
        tex_m.image = load_image(maps["metalness"], "Non-Color")
        nt.links.new(mapping.outputs["Vector"], tex_m.inputs["Vector"])

        mr_m = nt.nodes.new("ShaderNodeMapRange")
        mr_m.location = (-180, -240)
        mr_m.inputs["To Min"].default_value = max(0.0, metallic - 0.14)
        mr_m.inputs["To Max"].default_value = metallic
        nt.links.new(tex_m.outputs["Color"], mr_m.inputs["Value"])
        nt.links.new(mr_m.outputs["Result"], bsdf.inputs["Metallic"])
    else:
        bsdf.inputs["Metallic"].default_value = metallic

    # NormalGL Map
    if "normal" in maps:
        tex_n = nt.nodes.new("ShaderNodeTexImage")
        tex_n.location = (-500, -500)
        tex_n.image = load_image(maps["normal"], "Non-Color")
        nt.links.new(mapping.outputs["Vector"], tex_n.inputs["Vector"])

        nrm = nt.nodes.new("ShaderNodeNormalMap")
        nrm.location = (-180, -500)
        nrm.inputs["Strength"].default_value = normal_strength
        nt.links.new(tex_n.outputs["Color"], nrm.inputs["Color"])
        nt.links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])

    set_socket(bsdf, ["Specular IOR Level", "Specular"], 0.65)
    set_socket(bsdf, ["Coat Weight", "Clearcoat"], coat_weight)
    set_socket(bsdf, ["Coat Roughness", "Clearcoat Roughness"], coat_rough)
    if emission_color and emission_strength > 0:
        set_socket(bsdf, ["Emission Color", "Emission"], emission_color)
        set_socket(bsdf, ["Emission Strength"], emission_strength)

    return mat


def build_exhaust_titanium_material():
    """Burnt Titanium Purple-to-Copper Heat Gradient backed by Metal048C Normal & Roughness."""
    mat, nt, bsdf, out = clear_and_init_mat("Mat_Exhaust_Titanium")
    maps = cfg.find_pbr_maps("ambientcg-Metal048C")

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-950, 150)
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.location = (-750, 150)
    mp.inputs["Scale"].default_value = (3.5, 3.5, 3.5)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])

    # Object-space heat gradient along Y/X
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-720, 420)
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])

    mr_heat = nt.nodes.new("ShaderNodeMapRange")
    mr_heat.location = (-500, 420)
    mr_heat.inputs["From Min"].default_value = -0.32
    mr_heat.inputs["From Max"].default_value = 0.42
    nt.links.new(sep.outputs["Y"], mr_heat.inputs["Value"])

    # 4-stop Burnt Titanium Heat Gradient: Brushed Steel -> Copper -> Violet Purple -> Burnt Blue
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-260, 420)
    el0 = ramp.color_ramp.elements[0]
    el0.position = 0.0
    el0.color = (0.78, 0.36, 0.11, 1.0)  # Hot Copper Gold near ports
    el1 = ramp.color_ramp.elements[1]
    el1.position = 0.95
    el1.color = (0.62, 0.68, 0.76, 1.0)  # Brushed Titanium tail
    e_purp = ramp.color_ramp.elements.new(0.42)
    e_purp.color = (0.46, 0.14, 0.88, 1.0)  # Heat Violet Purple
    e_blue = ramp.color_ramp.elements.new(0.72)
    e_blue.color = (0.12, 0.48, 0.98, 1.0)  # Burnt Cobalt Blue
    nt.links.new(mr_heat.outputs["Result"], ramp.inputs["Fac"])

    # AO cavity darkening
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (-260, 620)
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.05
    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = 'RGBA'
    mix_ao.blend_type = 'MULTIPLY'
    mix_ao.location = (120, 420)
    mix_ao.inputs["Factor"].default_value = 0.75
    nt.links.new(ramp.outputs["Color"], mix_ao.inputs[6])
    nt.links.new(ao.outputs["Color"], mix_ao.inputs[7])
    nt.links.new(mix_ao.outputs[2], bsdf.inputs["Base Color"])

    if "roughness" in maps:
        tr = nt.nodes.new("ShaderNodeTexImage")
        tr.location = (-500, 0)
        tr.image = load_image(maps["roughness"], "Non-Color")
        nt.links.new(mp.outputs["Vector"], tr.inputs["Vector"])
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.location = (-180, 0)
        mr.inputs["To Min"].default_value = 0.16
        mr.inputs["To Max"].default_value = 0.32
        nt.links.new(tr.outputs["Color"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

    if "normal" in maps:
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.location = (-500, -260)
        tn.image = load_image(maps["normal"], "Non-Color")
        nt.links.new(mp.outputs["Vector"], tn.inputs["Vector"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (-180, -260)
        nm.inputs["Strength"].default_value = 0.35
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Metallic"].default_value = 0.96
    set_socket(bsdf, ["Coat Weight", "Clearcoat"], 0.45)
    set_socket(bsdf, ["Emission Color", "Emission"], (0.55, 0.22, 0.06, 1.0))
    set_socket(bsdf, ["Emission Strength"], 0.06)
    return mat


def build_ghost_acrylic_material():
    """Crystal-clear translucent acrylic cutaway shell with crisp cyan Fresnel rim."""
    mat = bpy.data.materials.get("Mat_Ghost_Acrylic") or bpy.data.materials.new("Mat_Ghost_Acrylic")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (340, 0)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.location = (80, 120)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (80, -120)
    bsdf.inputs["Base Color"].default_value = (0.45, 0.90, 1.0, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.04
    set_socket(bsdf, ["Coat Weight", "Clearcoat"], 0.85)
    set_socket(bsdf, ["Emission Color", "Emission"], (0.15, 0.78, 1.0, 1.0))
    set_socket(bsdf, ["Emission Strength"], 0.04)

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-360, 160)
    lw.inputs["Blend"].default_value = 0.20
    cr = nt.nodes.new("ShaderNodeValToRGB")
    cr.location = (-120, 160)
    cr.color_ramp.elements[0].position = 0.45
    cr.color_ramp.elements[0].color = (0.015, 0.015, 0.015, 1.0)
    cr.color_ramp.elements[1].position = 0.96
    cr.color_ramp.elements[1].color = (0.42, 0.42, 0.42, 1.0)

    nt.links.new(lw.outputs["Facing"], cr.inputs["Fac"])
    nt.links.new(cr.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    if hasattr(mat, "use_raytrace_refraction"):
        mat.use_raytrace_refraction = False
    return mat


def build_gas_material(cyl_num):
    """Per-cylinder 4-stroke plasma/swirl shader driven by 5 Value nodes."""
    mat = bpy.data.materials.get(f"Mat_Gas_Cyl_{cyl_num:02d}")
    if mat is None:
        mat = bpy.data.materials.new(f"Mat_Gas_Cyl_{cyl_num:02d}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1150, 0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (920, 0)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.location = (650, 120)
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (650, -80)
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    # 5 Stroke Factor Value nodes + Noise Scroll
    def val_node(name, x, y, default=0.0):
        n = nt.nodes.new("ShaderNodeValue")
        n.name = name
        n.label = name
        n.location = (x, y)
        n.outputs[0].default_value = default
        return n

    v_in = val_node("Intake_Fac", -900, 420, 0.0)
    v_co = val_node("Comp_Fac", -900, 260, 0.0)
    v_sp = val_node("Spark_Fac", -900, 100, 0.0)
    v_pw = val_node("Power_Fac", -900, -60, 0.0)
    v_ex = val_node("Exhaust_Fac", -900, -220, 0.0)
    v_sc = val_node("Noise_Scroll", -900, -420, 0.0)

    # Animated 3D Turbulence Noise
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, -600)
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    comb.location = (-680, -450)
    nt.links.new(v_sc.outputs[0], comb.inputs["Z"])
    vec_add = nt.nodes.new("ShaderNodeVectorMath")
    vec_add.operation = 'ADD'
    vec_add.location = (-480, -540)
    nt.links.new(tc.outputs["Object"], vec_add.inputs[0])
    nt.links.new(comb.outputs["Vector"], vec_add.inputs[1])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-280, -540)
    noise.inputs["Scale"].default_value = 18.0
    noise.inputs["Detail"].default_value = 5.0
    nt.links.new(vec_add.outputs["Vector"], noise.inputs["Vector"])

    # Color + Emission Accumulator via weighted Color Mixing
    stroke_defs = [
        (v_in, (0.00, 0.86, 1.0, 1.0), 2.4),    # Saturated Cyan Intake
        (v_co, (0.28, 0.76, 1.0, 1.0), 3.6),    # Dense Electric Blue Compression
        (v_sp, (0.85, 0.95, 1.0, 1.0), 8.5),    # Blinding White-Blue Spark
        (v_pw, (1.00, 0.34, 0.01, 1.0), 6.5),   # Neon Orange-Gold Power
        (v_ex, (1.00, 0.11, 0.005, 1.0), 3.8),  # Hot Red-Orange Exhaust
    ]

    # Sum weighted colors and scalar intensity
    col_accum = None
    str_accum = None
    fac_accum = None
    for idx, (vn, col, power) in enumerate(stroke_defs):
        # Multiply factor * power
        m_pow = nt.nodes.new("ShaderNodeMath")
        m_pow.operation = 'MULTIPLY'
        m_pow.location = (-540, 420 - idx * 130)
        m_pow.inputs[1].default_value = power
        nt.links.new(vn.outputs[0], m_pow.inputs[0])

        # Weighted color = col * factor
        mix_c = nt.nodes.new("ShaderNodeMix")
        mix_c.data_type = 'RGBA'
        mix_c.blend_type = 'MIX'
        mix_c.location = (-320, 420 - idx * 130)
        nt.links.new(vn.outputs[0], mix_c.inputs["Factor"])
        mix_c.inputs[6].default_value = (0, 0, 0, 1)
        mix_c.inputs[7].default_value = col

        if col_accum is None:
            col_accum = mix_c.outputs[2]
            str_accum = m_pow.outputs["Value"]
            fac_accum = vn.outputs[0]
        else:
            add_c = nt.nodes.new("ShaderNodeMix")
            add_c.data_type = 'RGBA'
            add_c.blend_type = 'ADD'
            add_c.inputs["Factor"].default_value = 1.0
            add_c.location = (-80 + idx * 120, 320)
            nt.links.new(col_accum, add_c.inputs[6])
            nt.links.new(mix_c.outputs[2], add_c.inputs[7])
            col_accum = add_c.outputs[2]

            add_s = nt.nodes.new("ShaderNodeMath")
            add_s.operation = 'ADD'
            add_s.location = (-80 + idx * 120, 80)
            nt.links.new(str_accum, add_s.inputs[0])
            nt.links.new(m_pow.outputs["Value"], add_s.inputs[1])
            str_accum = add_s.outputs["Value"]

            add_f = nt.nodes.new("ShaderNodeMath")
            add_f.operation = 'ADD'
            add_f.location = (-80 + idx * 120, -140)
            nt.links.new(fac_accum, add_f.inputs[0])
            nt.links.new(vn.outputs[0], add_f.inputs[1])
            fac_accum = add_f.outputs["Value"]

    nt.links.new(col_accum, em.inputs["Color"])

    # Modulate emission strength & opacity with high-contrast 3D swirl noise
    mr_n = nt.nodes.new("ShaderNodeMapRange")
    mr_n.location = (0, -540)
    mr_n.inputs["From Min"].default_value = 0.28
    mr_n.inputs["From Max"].default_value = 0.74
    mr_n.inputs["To Min"].default_value = 0.18
    mr_n.inputs["To Max"].default_value = 1.45
    nt.links.new(noise.outputs["Fac"], mr_n.inputs["Value"])

    mul_em = nt.nodes.new("ShaderNodeMath")
    mul_em.operation = 'MULTIPLY'
    mul_em.location = (420, -80)
    nt.links.new(str_accum, mul_em.inputs[0])
    nt.links.new(mr_n.outputs["Result"], mul_em.inputs[1])
    nt.links.new(mul_em.outputs["Value"], em.inputs["Strength"])

    mul_op = nt.nodes.new("ShaderNodeMath")
    mul_op.operation = 'MULTIPLY'
    mul_op.use_clamp = True
    mul_op.location = (420, -260)
    nt.links.new(fac_accum, mul_op.inputs[0])
    nt.links.new(mr_n.outputs["Result"], mul_op.inputs[1])

    # Cap max opacity at 0.46 so piston crown, valves & spark arc shine right through swirling plasma!
    mul_cap = nt.nodes.new("ShaderNodeMath")
    mul_cap.operation = 'MULTIPLY'
    mul_cap.use_clamp = True
    mul_cap.location = (640, -260)
    mul_cap.inputs[1].default_value = 0.46
    nt.links.new(mul_op.outputs["Value"], mul_cap.inputs[0])
    nt.links.new(mul_cap.outputs["Value"], mix.inputs["Fac"])

    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    if hasattr(mat, "use_raytrace_refraction"):
        mat.use_raytrace_refraction = False
    return mat


def build_spark_material(cyl_num):
    mat = bpy.data.materials.get(f"Mat_Spark_Cyl_{cyl_num:02d}")
    if mat is None:
        mat = bpy.data.materials.new(f"Mat_Spark_Cyl_{cyl_num:02d}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (550, 0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (320, 0)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.location = (80, 100)
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (80, -80)
    em.inputs["Color"].default_value = (0.85, 0.96, 1.0, 1.0)

    v_sp = nt.nodes.new("ShaderNodeValue")
    v_sp.name = "Spark_Fac"
    v_sp.label = "Spark_Fac"
    v_sp.location = (-360, 0)
    v_sp.outputs[0].default_value = 0.0

    m_str = nt.nodes.new("ShaderNodeMath")
    m_str.operation = 'MULTIPLY'
    m_str.location = (-120, -80)
    m_str.inputs[1].default_value = 18.0
    nt.links.new(v_sp.outputs[0], m_str.inputs[0])
    nt.links.new(m_str.outputs["Value"], em.inputs["Strength"])

    m_op = nt.nodes.new("ShaderNodeMath")
    m_op.operation = 'MULTIPLY'
    m_op.use_clamp = True
    m_op.location = (-120, 100)
    m_op.inputs[1].default_value = 4.0
    nt.links.new(v_sp.outputs[0], m_op.inputs[0])
    nt.links.new(m_op.outputs["Value"], mix.inputs["Fac"])

    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    return mat


def build_flow_ribbon_material(name, color, base_strength):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (680, 0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (450, 0)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.location = (200, 100)
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (200, -80)
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = base_strength

    v_fl = nt.nodes.new("ShaderNodeValue")
    v_fl.name = "Flow_Fac"
    v_fl.label = "Flow_Fac"
    v_fl.location = (-300, 140)
    v_fl.outputs[0].default_value = 0.0

    v_sc = nt.nodes.new("ShaderNodeValue")
    v_sc.name = "Noise_Scroll"
    v_sc.label = "Noise_Scroll"
    v_sc.location = (-520, -140)

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-520, -320)
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    comb.location = (-300, -160)
    nt.links.new(v_sc.outputs[0], comb.inputs["Y"])
    va = nt.nodes.new("ShaderNodeVectorMath")
    va.operation = 'ADD'
    va.location = (-120, -240)
    nt.links.new(tc.outputs["UV"], va.inputs[0])
    nt.links.new(comb.outputs["Vector"], va.inputs[1])

    wv = nt.nodes.new("ShaderNodeTexWave")
    wv.location = (40, -240)
    wv.inputs["Scale"].default_value = 8.0
    nt.links.new(va.outputs["Vector"], wv.inputs["Vector"])

    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = 'MULTIPLY'
    mul.use_clamp = True
    mul.location = (240, 220)
    nt.links.new(v_fl.outputs[0], mul.inputs[0])
    nt.links.new(wv.outputs["Fac"], mul.inputs[1])

    nt.links.new(mul.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    return mat


def setup_world_hdri():
    maps = cfg.find_pbr_maps("polyhaven-studio_small_09")
    world = bpy.context.scene.world
    if world is None:
        world = bpy.data.worlds.new("V12_Studio_World")
        bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (600, 0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (360, 0)
    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (80, 260)

    bg_hdri = nt.nodes.new("ShaderNodeBackground")
    bg_hdri.location = (80, 40)
    bg_hdri.inputs["Strength"].default_value = 0.55

    if "hdri" in maps:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.location = (-240, 40)
        env.image = load_image(maps["hdri"], "Linear")
        nt.links.new(env.outputs["Color"], bg_hdri.inputs["Color"])
    else:
        bg_hdri.inputs["Color"].default_value = (0.25, 0.28, 0.34, 1.0)

    # Dark sleek stylized studio void for camera rays
    bg_void = nt.nodes.new("ShaderNodeBackground")
    bg_void.location = (80, -140)
    bg_void.inputs["Color"].default_value = (0.015, 0.020, 0.032, 1.0)
    bg_void.inputs["Strength"].default_value = 1.0

    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
    nt.links.new(bg_hdri.outputs["Background"], mix.inputs[1])
    nt.links.new(bg_void.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


def setup_grease_pencil_lineart():
    """Remove any GP Line Art (which requires active OpenGL) and keep shader AO/Fresnel edge clarity."""
    gp = bpy.data.objects.get("GP_V12_LineArt")
    if gp is not None:
        bpy.data.objects.remove(gp, do_unlink=True)
    for gdata in list(bpy.data.grease_pencils):
        bpy.data.grease_pencils.remove(gdata)
    print("SHADER_AO_RIM_OUTLINES_ACTIVE")


def run():
    # 1. Mechanical PBR Stylized Materials
    build_stylized_pbr_material(
        "Mat_Block_Gunmetal", "ambientcg-Metal052C",
        c_dark=(0.05, 0.065, 0.09, 1.0), c_light=(0.13, 0.16, 0.22, 1.0),
        metallic=0.84, rough_range=(0.38, 0.58), normal_strength=0.55, uv_scale=2.2,
        ao_dark=(0.02, 0.03, 0.05, 1.0), rim_tint=(0.40, 0.80, 1.0, 1.0), rim_strength=0.10
    )
    build_stylized_pbr_material(
        "Mat_Machined_Cutaway", "ambientcg-Metal051A",
        c_dark=(0.68, 0.75, 0.84, 1.0), c_light=(0.94, 0.97, 1.0, 1.0),
        metallic=0.98, rough_range=(0.14, 0.26), normal_strength=0.30, uv_scale=3.0,
        ao_dark=(0.25, 0.30, 0.38, 1.0), rim_strength=0.18,
        emission_color=(0.75, 0.88, 1.0, 1.0), emission_strength=0.05
    )
    build_stylized_pbr_material(
        "Mat_ValveCover_Crimson", "ambientcg-Metal009",
        c_dark=(0.48, 0.015, 0.04, 1.0), c_light=(0.95, 0.06, 0.12, 1.0),
        metallic=0.86, rough_range=(0.16, 0.30), normal_strength=0.28, uv_scale=2.6,
        ao_dark=(0.18, 0.01, 0.02, 1.0), rim_tint=(1.0, 0.45, 0.45, 1.0), rim_strength=0.18,
        coat_weight=0.80, coat_rough=0.07
    )
    build_stylized_pbr_material(
        "Mat_Piston_Gold", "ambientcg-Metal051A",
        c_dark=(0.72, 0.38, 0.03, 1.0), c_light=(1.0, 0.82, 0.18, 1.0),
        metallic=0.96, rough_range=(0.18, 0.32), normal_strength=0.35, uv_scale=3.8,
        ao_dark=(0.24, 0.11, 0.01, 1.0), rim_tint=(1.0, 0.90, 0.55, 1.0), rim_strength=0.18
    )
    build_stylized_pbr_material(
        "Mat_PistonRings_Graphite", "ambientcg-Metal052C",
        c_dark=(0.04, 0.045, 0.055, 1.0), c_light=(0.12, 0.14, 0.17, 1.0),
        metallic=0.78, rough_range=(0.28, 0.42), normal_strength=0.30, uv_scale=4.0
    )
    build_stylized_pbr_material(
        "Mat_ConRod_Cobalt", "ambientcg-Metal009",
        c_dark=(0.03, 0.14, 0.58, 1.0), c_light=(0.12, 0.46, 1.0, 1.0),
        metallic=0.92, rough_range=(0.20, 0.34), normal_strength=0.32, uv_scale=3.2,
        ao_dark=(0.01, 0.04, 0.18, 1.0), rim_tint=(0.40, 0.78, 1.0, 1.0), rim_strength=0.18,
        coat_weight=0.35, coat_rough=0.12
    )
    build_stylized_pbr_material(
        "Mat_Crank_Chrome", "ambientcg-Metal049A",
        c_dark=(0.64, 0.70, 0.78, 1.0), c_light=(0.94, 0.97, 1.0, 1.0),
        metallic=1.0, rough_range=(0.08, 0.18), normal_strength=0.22, uv_scale=3.0,
        ao_dark=(0.08, 0.10, 0.14, 1.0), rim_strength=0.20
    )
    build_stylized_pbr_material(
        "Mat_Intake_Cyan", "ambientcg-Metal009",
        c_dark=(0.01, 0.42, 0.72, 1.0), c_light=(0.12, 0.88, 1.0, 1.0),
        metallic=0.84, rough_range=(0.18, 0.30), normal_strength=0.24, uv_scale=3.0,
        ao_dark=(0.01, 0.12, 0.24, 1.0), rim_tint=(0.45, 0.95, 1.0, 1.0), rim_strength=0.20,
        coat_weight=0.55, coat_rough=0.08
    )
    build_stylized_pbr_material(
        "Mat_Intake_Carbon", "ambientcg-Fabric004",
        c_dark=(0.04, 0.05, 0.07, 1.0), c_light=(0.13, 0.16, 0.21, 1.0),
        metallic=0.22, rough_range=(0.18, 0.32), normal_strength=0.65, uv_scale=6.0,
        ao_dark=(0.02, 0.02, 0.03, 1.0), coat_weight=0.88, coat_rough=0.06
    )
    build_stylized_pbr_material(
        "Mat_Hardware_Brass", "ambientcg-Metal048C",
        c_dark=(0.55, 0.36, 0.06, 1.0), c_light=(0.96, 0.76, 0.24, 1.0),
        metallic=0.95, rough_range=(0.18, 0.32), normal_strength=0.35, uv_scale=4.5
    )
    build_stylized_pbr_material(
        "Mat_Rubber_Black", "ambientcg-Rubber004",
        c_dark=(0.02, 0.025, 0.03, 1.0), c_light=(0.065, 0.075, 0.09, 1.0),
        metallic=0.0, rough_range=(0.58, 0.80), normal_strength=0.45, uv_scale=5.0,
        rim_strength=0.03
    )
    build_stylized_pbr_material(
        "Mat_Ceramic_White", "ambientcg-Metal049A",
        c_dark=(0.82, 0.85, 0.90, 1.0), c_light=(0.98, 0.99, 1.0, 1.0),
        metallic=0.0, rough_range=(0.12, 0.20), normal_strength=0.05, uv_scale=2.0,
        coat_weight=0.85, coat_rough=0.05
    )

    build_exhaust_titanium_material()
    build_ghost_acrylic_material()

    for i in range(1, 13):
        build_gas_material(i)
        build_spark_material(i)

    build_flow_ribbon_material("Mat_Flow_Intake", (0.04, 0.90, 1.0, 1.0), 3.2)
    build_flow_ribbon_material("Mat_Flow_Exhaust", (1.0, 0.24, 0.02, 1.0), 4.5)

    setup_world_hdri()
    setup_grease_pencil_lineart()

    bpy.ops.wm.save_as_mainfile(filepath=cfg.BLEND_PATH)
    print(f"PHASE2_DONE: Materials={len(bpy.data.materials)}, Images={len(bpy.data.images)}")


if __name__ == "__main__":
    run()
