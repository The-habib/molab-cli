import bpy


def _ensure_mat(name):
    if name in bpy.data.materials:
        bpy.data.materials.remove(bpy.data.materials[name], do_unlink=True)
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (700, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (380, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf, out


def _set_input(node, name, value):
    if name in node.inputs:
        node.inputs[name].default_value = value


def _add_ao_cavity(nt, bsdf, base_col, cavity_col, ao_dist=0.06, ao_fac=0.55, gamma=1.6, x0=-500, y0=200):
    """
    Universal Blender 4/5 safe RGB cavity shading using ShaderNodeValToRGB (ColorRamp).
    Never suffers from multi-socket name collisions!
    """
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 6
    ao.inputs["Distance"].default_value = ao_dist
    ao.location = (x0, y0)

    pwr = nt.nodes.new("ShaderNodeMath")
    pwr.operation = "POWER"
    pwr.location = (x0 + 200, y0)
    pwr.inputs[1].default_value = gamma
    nt.links.new(ao.outputs["AO"], pwr.inputs[0])

    # Interpolate cavity_col at AO=0 (scaled by ao_fac) -> base_col at AO=1 using ColorRamp
    effective_low = tuple(
        cavity_col[k] * ao_fac + base_col[k] * (1.0 - ao_fac) for k in range(3)
    )
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (x0 + 400, y0)
    ramp.color_ramp.interpolation = "LINEAR"
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (*effective_low, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (*base_col, 1.0)

    nt.links.new(pwr.outputs["Value"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return ramp


def _add_weave_bump(nt, bsdf, scale_u=140.0, scale_v=140.0, wave_type="BANDS",
                    bump_dist=0.0012, bump_str=0.25, noise_scale=85.0, x0=-520, y0=-240):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (x0 - 280, y0)

    w1 = nt.nodes.new("ShaderNodeTexWave")
    w1.wave_type = wave_type
    w1.bands_direction = "X"
    w1.wave_profile = "SIN"
    w1.inputs["Scale"].default_value = scale_u
    w1.inputs["Distortion"].default_value = 0.6
    w1.location = (x0, y0)
    nt.links.new(tc.outputs["Object"], w1.inputs["Vector"])

    w2 = nt.nodes.new("ShaderNodeTexWave")
    w2.wave_type = wave_type
    w2.bands_direction = "Y"
    w2.wave_profile = "SIN"
    w2.inputs["Scale"].default_value = scale_v
    w2.inputs["Distortion"].default_value = 0.6
    w2.location = (x0, y0 - 180)
    nt.links.new(tc.outputs["Object"], w2.inputs["Vector"])

    add_w = nt.nodes.new("ShaderNodeMath")
    add_w.operation = "ADD"
    add_w.location = (x0 + 200, y0 - 80)
    nt.links.new(w1.outputs["Fac"], add_w.inputs[0])
    nt.links.new(w2.outputs["Fac"], add_w.inputs[1])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = noise_scale
    noise.inputs["Detail"].default_value = 5.0
    noise.inputs["Roughness"].default_value = 0.6
    noise.location = (x0, y0 - 360)
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    mix_h = nt.nodes.new("ShaderNodeMath")
    mix_h.operation = "MULTIPLY_ADD"
    mix_h.location = (x0 + 360, y0 - 160)
    mix_h.inputs[1].default_value = 0.65
    nt.links.new(noise.outputs["Fac"], mix_h.inputs[0])
    nt.links.new(add_w.outputs["Value"], mix_h.inputs[2])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_str
    bump.inputs["Distance"].default_value = bump_dist
    bump.location = (x0 + 540, y0 - 160)
    nt.links.new(mix_h.outputs["Value"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return bump, noise


def create_character_materials():
    mats = {}

    # 1. Warm Golden-Tan Honey-Bronze Skin with SSS + Pore Micro-Bump (matches artwork!)
    m, nt, bsdf, _ = _ensure_mat("Skin_Shakyamuni")
    _add_ao_cavity(nt, bsdf, base_col=(0.44, 0.215, 0.112), cavity_col=(0.21, 0.088, 0.042),
                   ao_dist=0.055, ao_fac=0.65, gamma=1.5)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-680, -240)
    pores = nt.nodes.new("ShaderNodeTexNoise")
    pores.inputs["Scale"].default_value = 260.0
    pores.inputs["Detail"].default_value = 6.0
    pores.inputs["Roughness"].default_value = 0.65
    pores.location = (-440, -240)
    nt.links.new(tc.outputs["Object"], pores.inputs["Vector"])
    r_map = nt.nodes.new("ShaderNodeMapRange")
    r_map.inputs["To Min"].default_value = 0.36
    r_map.inputs["To Max"].default_value = 0.48
    r_map.location = (-220, -140)
    nt.links.new(pores.outputs["Fac"], r_map.inputs["Value"])
    nt.links.new(r_map.outputs["Result"], bsdf.inputs["Roughness"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.05
    bump.inputs["Distance"].default_value = 0.0006
    bump.location = (60, -260)
    nt.links.new(pores.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    _set_input(bsdf, "Subsurface Weight", 0.24)
    _set_input(bsdf, "Subsurface Scale", 0.012)
    _set_input(bsdf, "Subsurface Radius", (1.0, 0.42, 0.20))
    _set_input(bsdf, "Specular IOR Level", 0.42)
    mats["skin"] = m

    # 2. Serene Natural Lips
    m, nt, bsdf, _ = _ensure_mat("Skin_Lips")
    _add_ao_cavity(nt, bsdf, base_col=(0.28, 0.105, 0.068), cavity_col=(0.13, 0.042, 0.025),
                   ao_dist=0.025, ao_fac=0.55, gamma=1.5)
    _set_input(bsdf, "Roughness", 0.38)
    _set_input(bsdf, "Subsurface Weight", 0.18)
    _set_input(bsdf, "Subsurface Scale", 0.010)
    mats["lips"] = m

    # 3. Lash Line / Brows (deep charcoal-ebony)
    m, nt, bsdf, _ = _ensure_mat("Hair_Charcoal_Lash")
    _set_input(bsdf, "Base Color", (0.012, 0.011, 0.014, 1.0))
    _set_input(bsdf, "Roughness", 0.45)
    _set_input(bsdf, "Specular IOR Level", 0.28)
    mats["lash_brow"] = m

    # 4. Sculpted Snail-Shell Hair Curls (deep jet-black keratin with crisp blue-black rim highlight)
    m, nt, bsdf, _ = _ensure_mat("Hair_SnailCurls")
    _add_ao_cavity(nt, bsdf, base_col=(0.018, 0.020, 0.026), cavity_col=(0.004, 0.004, 0.006),
                   ao_dist=0.020, ao_fac=0.82, gamma=1.35)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-680, -240)
    strands = nt.nodes.new("ShaderNodeTexWave")
    strands.wave_type = "RINGS"
    strands.inputs["Scale"].default_value = 95.0
    strands.inputs["Distortion"].default_value = 2.4
    strands.inputs["Detail"].default_value = 4.0
    strands.location = (-440, -240)
    nt.links.new(tc.outputs["Object"], strands.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.24
    bump.inputs["Distance"].default_value = 0.0014
    bump.location = (40, -240)
    nt.links.new(strands.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    _set_input(bsdf, "Roughness", 0.32)
    _set_input(bsdf, "Coat Weight", 0.22)
    _set_input(bsdf, "Coat Roughness", 0.24)
    _set_input(bsdf, "Specular IOR Level", 0.50)
    mats["hair"] = m

    # 5. Forehead Urna (crimson-gold cabochon)
    m, nt, bsdf, _ = _ensure_mat("Urna_Cabochon")
    _set_input(bsdf, "Base Color", (0.58, 0.14, 0.05, 1.0))
    _set_input(bsdf, "Metallic", 0.40)
    _set_input(bsdf, "Roughness", 0.16)
    _set_input(bsdf, "Coat Weight", 0.65)
    _set_input(bsdf, "Coat Roughness", 0.08)
    mats["urna"] = m

    # 6. Dark Ebony / Rosewood Mala Beads
    m, nt, bsdf, _ = _ensure_mat("Mala_EbonyWood")
    _add_ao_cavity(nt, bsdf, base_col=(0.035, 0.018, 0.014), cavity_col=(0.007, 0.003, 0.002),
                   ao_dist=0.025, ao_fac=0.78, gamma=1.5)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-680, -240)
    wood = nt.nodes.new("ShaderNodeTexWave")
    wood.wave_type = "RINGS"
    wood.inputs["Scale"].default_value = 48.0
    wood.inputs["Distortion"].default_value = 3.2
    wood.location = (-440, -240)
    nt.links.new(tc.outputs["Object"], wood.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.08
    bump.inputs["Distance"].default_value = 0.0008
    bump.location = (40, -240)
    nt.links.new(wood.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    _set_input(bsdf, "Roughness", 0.22)
    _set_input(bsdf, "Coat Weight", 0.42)
    _set_input(bsdf, "Coat Roughness", 0.14)
    mats["mala_bead"] = m

    # 7. Bomber / Parka Technical Nylon (Vibrant Coral-Orange / Vermilion Coated Nylon!)
    m, nt, bsdf, _ = _ensure_mat("Bomber_Nylon_Red")
    _add_ao_cavity(nt, bsdf, base_col=(0.82, 0.115, 0.038), cavity_col=(0.30, 0.022, 0.008),
                   ao_dist=0.10, ao_fac=0.72, gamma=1.45)
    _, noise = _add_weave_bump(nt, bsdf, scale_u=210.0, scale_v=210.0, bump_dist=0.0009,
                               bump_str=0.15, noise_scale=35.0)
    r_map = nt.nodes.new("ShaderNodeMapRange")
    r_map.inputs["To Min"].default_value = 0.34
    r_map.inputs["To Max"].default_value = 0.46
    r_map.location = (-200, -140)
    nt.links.new(noise.outputs["Fac"], r_map.inputs["Value"])
    nt.links.new(r_map.outputs["Result"], bsdf.inputs["Roughness"])
    _set_input(bsdf, "Sheen Weight", 0.22)
    _set_input(bsdf, "Sheen Roughness", 0.45)
    _set_input(bsdf, "Sheen Tint", (1.0, 0.32, 0.16, 1.0))
    _set_input(bsdf, "Coat Weight", 0.12)
    _set_input(bsdf, "Coat Roughness", 0.36)
    mats["bomber"] = m

    # 8. Hoodie Heavyweight French-Terry Fleece (Warm Vermilion-Red Matte Fleece)
    m, nt, bsdf, _ = _ensure_mat("Hoodie_Fleece_Red")
    _add_ao_cavity(nt, bsdf, base_col=(0.68, 0.082, 0.032), cavity_col=(0.22, 0.018, 0.008),
                   ao_dist=0.08, ao_fac=0.75, gamma=1.45)
    _add_weave_bump(nt, bsdf, scale_u=260.0, scale_v=180.0, bump_dist=0.0014,
                    bump_str=0.34, noise_scale=95.0)
    _set_input(bsdf, "Roughness", 0.80)
    _set_input(bsdf, "Sheen Weight", 0.45)
    _set_input(bsdf, "Sheen Roughness", 0.65)
    _set_input(bsdf, "Sheen Tint", (0.95, 0.22, 0.15, 1.0))
    mats["hoodie"] = m

    # 9. Kasaya / Monk Robe Wrap (Deep Wine Burgundy-Maroon Woven Cotton!)
    m, nt, bsdf, _ = _ensure_mat("Robe_Kasaya_Maroon")
    _add_ao_cavity(nt, bsdf, base_col=(0.24, 0.022, 0.042), cavity_col=(0.065, 0.005, 0.012),
                   ao_dist=0.11, ao_fac=0.80, gamma=1.5)
    _add_weave_bump(nt, bsdf, scale_u=240.0, scale_v=240.0, bump_dist=0.0013,
                    bump_str=0.38, noise_scale=70.0)
    _set_input(bsdf, "Roughness", 0.84)
    _set_input(bsdf, "Sheen Weight", 0.35)
    _set_input(bsdf, "Sheen Roughness", 0.62)
    _set_input(bsdf, "Sheen Tint", (0.60, 0.12, 0.16, 1.0))
    mats["kasaya"] = m

    # 10. Cargo Joggers Heavy Cotton Twill (Deep Brick-Crimson Twill!)
    m, nt, bsdf, _ = _ensure_mat("Cargo_Twill_Crimson")
    _add_ao_cavity(nt, bsdf, base_col=(0.40, 0.042, 0.032), cavity_col=(0.12, 0.012, 0.009),
                   ao_dist=0.11, ao_fac=0.78, gamma=1.5)
    _add_weave_bump(nt, bsdf, scale_u=280.0, scale_v=280.0, bump_dist=0.0012,
                    bump_str=0.35, noise_scale=60.0)
    _set_input(bsdf, "Roughness", 0.76)
    _set_input(bsdf, "Sheen Weight", 0.30)
    _set_input(bsdf, "Sheen Roughness", 0.58)
    _set_input(bsdf, "Sheen Tint", (0.85, 0.18, 0.12, 1.0))
    mats["cargo"] = m

    # 11. Rib-Knit Ankle Cuffs
    m, nt, bsdf, _ = _ensure_mat("Knit_Cuff_Crimson")
    _add_ao_cavity(nt, bsdf, base_col=(0.30, 0.032, 0.025), cavity_col=(0.10, 0.010, 0.008),
                   ao_dist=0.05, ao_fac=0.70, gamma=1.4)
    _add_weave_bump(nt, bsdf, scale_u=95.0, scale_v=260.0, bump_dist=0.0022,
                    bump_str=0.50, noise_scale=110.0)
    _set_input(bsdf, "Roughness", 0.85)
    _set_input(bsdf, "Sheen Weight", 0.40)
    mats["knit_cuff"] = m

    # 12. White Crew Socks
    m, nt, bsdf, _ = _ensure_mat("Sock_White_Rib")
    _add_ao_cavity(nt, bsdf, base_col=(0.86, 0.84, 0.81), cavity_col=(0.52, 0.50, 0.48),
                   ao_dist=0.04, ao_fac=0.58, gamma=1.4)
    _add_weave_bump(nt, bsdf, scale_u=110.0, scale_v=260.0, bump_dist=0.0018,
                    bump_str=0.45, noise_scale=120.0)
    _set_input(bsdf, "Roughness", 0.86)
    _set_input(bsdf, "Sheen Weight", 0.42)
    mats["sock"] = m

    # 13. Backpack Cordura / Ballistic Nylon (True Matte Charcoal Black!)
    m, nt, bsdf, _ = _ensure_mat("Backpack_Cordura_Black")
    _add_ao_cavity(nt, bsdf, base_col=(0.026, 0.028, 0.032), cavity_col=(0.006, 0.006, 0.008),
                   ao_dist=0.06, ao_fac=0.80, gamma=1.4)
    _add_weave_bump(nt, bsdf, scale_u=190.0, scale_v=190.0, bump_dist=0.0014,
                    bump_str=0.38, noise_scale=90.0)
    _set_input(bsdf, "Roughness", 0.56)
    _set_input(bsdf, "Sheen Weight", 0.14)
    mats["backpack"] = m

    # 14. Backpack Charcoal Webbing
    m, nt, bsdf, _ = _ensure_mat("Backpack_Webbing")
    _add_ao_cavity(nt, bsdf, base_col=(0.068, 0.072, 0.078), cavity_col=(0.018, 0.020, 0.024),
                   ao_dist=0.04, ao_fac=0.70, gamma=1.4)
    _add_weave_bump(nt, bsdf, scale_u=260.0, scale_v=110.0, bump_dist=0.0015,
                    bump_str=0.44, noise_scale=80.0)
    _set_input(bsdf, "Roughness", 0.52)
    mats["webbing"] = m

    # 15. Molded Matte Tactical Plastic Buckles
    m, nt, bsdf, _ = _ensure_mat("Plastic_Buckle_Dark")
    _set_input(bsdf, "Base Color", (0.022, 0.023, 0.026, 1.0))
    _set_input(bsdf, "Roughness", 0.34)
    _set_input(bsdf, "Specular IOR Level", 0.55)
    mats["buckle"] = m

    # 16. Satin Gunmetal Zipper Teeth
    m, nt, bsdf, _ = _ensure_mat("Metal_Zipper_Gunmetal")
    _set_input(bsdf, "Base Color", (0.18, 0.16, 0.15, 1.0))
    _set_input(bsdf, "Metallic", 0.94)
    _set_input(bsdf, "Roughness", 0.28)
    mats["zipper_metal"] = m

    # 17. Silver Sleeve Utility Zipper
    m, nt, bsdf, _ = _ensure_mat("Metal_Zipper_Silver")
    _set_input(bsdf, "Base Color", (0.72, 0.74, 0.76, 1.0))
    _set_input(bsdf, "Metallic", 0.96)
    _set_input(bsdf, "Roughness", 0.22)
    mats["zipper_silver"] = m

    # 18. Top-stitch Thread
    m, nt, bsdf, _ = _ensure_mat("Stitch_Thread_Accent")
    _set_input(bsdf, "Base Color", (0.85, 0.32, 0.18, 1.0))
    _set_input(bsdf, "Roughness", 0.58)
    _set_input(bsdf, "Sheen Weight", 0.35)
    mats["stitch"] = m

    # 19. Sneakers
    m, nt, bsdf, _ = _ensure_mat("Shoe_SuedeLeather_Red")
    _add_ao_cavity(nt, bsdf, base_col=(0.64, 0.058, 0.038), cavity_col=(0.22, 0.015, 0.012),
                   ao_dist=0.04, ao_fac=0.68, gamma=1.45)
    _add_weave_bump(nt, bsdf, scale_u=320.0, scale_v=320.0, bump_dist=0.0007,
                    bump_str=0.22, noise_scale=180.0)
    _set_input(bsdf, "Roughness", 0.54)
    _set_input(bsdf, "Sheen Weight", 0.22)
    mats["shoe_red"] = m

    m, nt, bsdf, _ = _ensure_mat("Shoe_Mesh_White")
    _add_ao_cavity(nt, bsdf, base_col=(0.88, 0.86, 0.82), cavity_col=(0.54, 0.52, 0.50),
                   ao_dist=0.035, ao_fac=0.58, gamma=1.4)
    _add_weave_bump(nt, bsdf, scale_u=340.0, scale_v=340.0, bump_dist=0.0014,
                    bump_str=0.45, noise_scale=140.0)
    _set_input(bsdf, "Roughness", 0.72)
    _set_input(bsdf, "Sheen Weight", 0.28)
    mats["shoe_white_mesh"] = m

    m, nt, bsdf, _ = _ensure_mat("Shoe_Midsole_Foam")
    _add_ao_cavity(nt, bsdf, base_col=(0.91, 0.89, 0.85), cavity_col=(0.62, 0.59, 0.56),
                   ao_dist=0.03, ao_fac=0.50, gamma=1.4)
    _set_input(bsdf, "Roughness", 0.42)
    _set_input(bsdf, "Specular IOR Level", 0.48)
    mats["shoe_midsole"] = m

    m, nt, bsdf, _ = _ensure_mat("Shoe_Laces_White")
    _add_ao_cavity(nt, bsdf, base_col=(0.93, 0.91, 0.89), cavity_col=(0.60, 0.58, 0.56),
                   ao_dist=0.02, ao_fac=0.55, gamma=1.5)
    _add_weave_bump(nt, bsdf, scale_u=280.0, scale_v=140.0, bump_dist=0.0012,
                    bump_str=0.40, noise_scale=90.0)
    _set_input(bsdf, "Roughness", 0.68)
    mats["shoe_laces"] = m

    m, nt, bsdf, _ = _ensure_mat("Shoe_Outsole_Rubber")
    _add_ao_cavity(nt, bsdf, base_col=(0.56, 0.055, 0.038), cavity_col=(0.20, 0.018, 0.012),
                   ao_dist=0.025, ao_fac=0.65, gamma=1.4)
    _set_input(bsdf, "Roughness", 0.60)
    mats["shoe_outsole"] = m

    m, nt, bsdf, _ = _ensure_mat("Shoe_AirWindow_Glass")
    _set_input(bsdf, "Base Color", (0.86, 0.90, 0.94, 1.0))
    _set_input(bsdf, "Roughness", 0.08)
    _set_input(bsdf, "Transmission Weight", 0.85)
    _set_input(bsdf, "IOR", 1.49)
    mats["shoe_air"] = m

    m, nt, bsdf, _ = _ensure_mat("Shoe_Tag_Orange")
    _set_input(bsdf, "Base Color", (0.86, 0.24, 0.07, 1.0))
    _set_input(bsdf, "Roughness", 0.58)
    _set_input(bsdf, "Sheen Weight", 0.30)
    mats["shoe_tag"] = m

    # 20. Deep Matte Scarlet Backdrop
    m, nt, bsdf, _ = _ensure_mat("Studio_Backdrop_Crimson")
    _set_input(bsdf, "Base Color", (0.52, 0.022, 0.020, 1.0))
    _set_input(bsdf, "Roughness", 0.92)
    _set_input(bsdf, "Specular IOR Level", 0.06)
    mats["backdrop_crimson"] = m

    return mats
