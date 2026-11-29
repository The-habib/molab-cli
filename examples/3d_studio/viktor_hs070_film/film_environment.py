import math
import bmesh
import bpy
from mathutils import Vector, Matrix, Euler


def _make_wet_tarmac_mat():
    """
    Studio AAA wet asphalt/concrete runway material:
      - Layered Voronoi + Noise puddle mask blending specular rain-slick pools (Roughness 0.03)
        with weathered damp aggregate asphalt/concrete (Roughness 0.68..0.84) + fine micro-bump.
    """
    mat = bpy.data.materials.new("Env_WetBasaltRunway")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (800, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (520, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["Specular IOR Level"].default_value = 0.58

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 0)

    # Macro puddle noise (large 3.5m specular water sheets)
    n_puddle = nt.nodes.new("ShaderNodeTexNoise")
    n_puddle.inputs["Scale"].default_value = 0.55
    n_puddle.inputs["Detail"].default_value = 4.0
    n_puddle.inputs["Roughness"].default_value = 0.52
    n_puddle.location = (-660, 180)
    nt.links.new(tc.outputs["Object"], n_puddle.inputs["Vector"])

    ramp_p = nt.nodes.new("ShaderNodeMapRange")
    ramp_p.inputs["From Min"].default_value = 0.43
    ramp_p.inputs["From Max"].default_value = 0.55
    ramp_p.inputs["To Min"].default_value = 0.025  # Mirror-wet water puddle!
    ramp_p.inputs["To Max"].default_value = 0.74   # Damp matte concrete/asphalt
    ramp_p.clamp = True
    ramp_p.location = (-360, 180)
    nt.links.new(n_puddle.outputs["Fac"], ramp_p.inputs["Value"])

    # Fine tarmac aggregate grain + subtle dark puddle darkening
    n_grain = nt.nodes.new("ShaderNodeTexNoise")
    n_grain.inputs["Scale"].default_value = 48.0
    n_grain.inputs["Detail"].default_value = 10.0
    n_grain.inputs["Roughness"].default_value = 0.70
    n_grain.location = (-660, -140)
    nt.links.new(tc.outputs["Object"], n_grain.inputs["Vector"])

    # Dark basalt wet puddle vs warm concrete-slate dry tone
    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.inputs[6].default_value = (0.015, 0.017, 0.022, 1.0)
    mix_col.inputs[7].default_value = (0.048, 0.052, 0.060, 1.0)
    mix_col.location = (180, 200)
    nt.links.new(ramp_p.outputs["Result"], mix_col.inputs[0])
    nt.links.new(mix_col.outputs[2], bsdf.inputs["Base Color"])

    # Modulate grain bump strictly to 0 inside mirror water puddles!
    mult_bump = nt.nodes.new("ShaderNodeMath")
    mult_bump.operation = "MULTIPLY"
    mult_bump.location = (-100, -140)
    nt.links.new(ramp_p.outputs["Result"], mult_bump.inputs[0])
    nt.links.new(n_grain.outputs["Fac"], mult_bump.inputs[1])

    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = 0.24
    bmp.inputs["Distance"].default_value = 0.0025
    bmp.location = (180, -160)
    nt.links.new(mult_bump.outputs["Value"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])

    # Blend micro-variation into roughness
    nt.links.new(ramp_p.outputs["Result"], bsdf.inputs["Roughness"])
    return mat


def _make_simple_mat(name, color, roughness=0.5, metallic=0.1, emit_color=None, emit_str=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emit_color is not None and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (*emit_color, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_str
    return mat


def _add_box(bm, center, dims, rot_euler=(0, 0, 0)):
    rot = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.create_cube(
        bm, size=1.0,
        matrix=Matrix.Translation(Vector(center)) @ rot @ Matrix.Diagonal((dims[0], dims[1], dims[2], 1.0)),
    )


def _make_weathered_concrete_mat():
    """Procedural weathered architectural concrete with subtle grime & aggregate micro-bump."""
    mat = bpy.data.materials.new("Env_ConcreteWall")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.80
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 1.8
    n1.inputs["Detail"].default_value = 8.0
    n1.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], n1.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (0.048, 0.052, 0.058, 1.0)
    mix.inputs[7].default_value = (0.115, 0.120, 0.128, 1.0)
    nt.links.new(n1.outputs["Fac"], mix.inputs[0])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])

    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = 0.22
    bmp.inputs["Distance"].default_value = 0.004
    nt.links.new(n1.outputs["Fac"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _append_jersey_barrier(bm, cx, cy, length_y):
    """Build sloped real Jersey highway concrete crash barrier (stepped base + tapered upper wall!)."""
    y0, y1 = cy - 0.5 * length_y, cy + 0.5 * length_y
    sx = 1.0 if cx >= 0 else -1.0
    # Cross-section profile in (X, Z) from inner runway edge toward outer barrier back
    prof = [
        (cx - sx * 0.30, 0.00),
        (cx - sx * 0.27, 0.08),
        (cx - sx * 0.14, 0.30),
        (cx - sx * 0.09, 0.86),
        (cx + sx * 0.09, 0.86),
        (cx + sx * 0.28, 0.00),
    ]
    v_a = [bm.verts.new(Vector((px, y0, pz))) for px, pz in prof]
    v_b = [bm.verts.new(Vector((px, y1, pz))) for px, pz in prof]
    if sx < 0:
        v_a.reverse()
        v_b.reverse()
    n = len(prof)
    for k in range(n):
        k2 = (k + 1) % n
        bm.faces.new((v_a[k], v_a[k2], v_b[k2], v_b[k]))
    bm.faces.new(tuple(reversed(v_a)))
    bm.faces.new(tuple(v_b))


def _mesh_from_bm(name, bm, col, mat, bevel_w=0.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = False
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    if bevel_w > 0:
        b = obj.modifiers.new("Bevel", "BEVEL")
        b.width = bevel_w
        b.segments = 2
    return obj


def build_film_environment(scene):
    """
    Build unified 60m Cinematic Industrial Testing Bay + Wet Dawn Proving Runway:
      - Hangar Bay (Y = +6m .. -3.2m) with I-beams, gantry trusses, drainage grates, cyan floor LED strips
      - Twin Animated Blast Doors at Y = -3.0m parting smoothly across Shot 2
      - 50m Outdoor Wet Basalt Runway (Y = -3.2m .. -54m) with Jersey barriers & floodlight gantries
      - Volumetric haze domain + cinematic lighting rig (warm sodium hangar + cool dawn exterior backlight)
      - Blender native Compositor Glare + Lens Dispersion
    """
    col = bpy.data.collections.new("Environment")
    scene.collection.children.link(col)

    mat_runway = _make_wet_tarmac_mat()
    mat_steel_dk = _make_simple_mat("Env_SteelDark", (0.045, 0.048, 0.055), roughness=0.45, metallic=0.82)
    mat_concrete = _make_weathered_concrete_mat()
    mat_orange_warn = _make_simple_mat("Env_SafetyOrange", (0.62, 0.12, 0.01), roughness=0.44, metallic=0.15)
    mat_galv_rail = _make_simple_mat("Env_GalvRail", (0.24, 0.26, 0.29), roughness=0.32, metallic=0.88)
    mat_led_cyan = _make_simple_mat("Env_StripCyan", (0.06, 0.55, 0.85), roughness=0.2, metallic=0.0, emit_color=(0.08, 0.72, 1.0), emit_str=3.5)
    mat_led_amber = _make_simple_mat("Env_BeaconAmber", (0.95, 0.36, 0.04), roughness=0.2, metallic=0.0, emit_color=(1.0, 0.40, 0.03), emit_str=7.5)

    # === 1. UNIFIED 100m WET BASALT RUNWAY & HANGAR SLAB (Z=0.0 continuous!) ===
    bm_floor = bmesh.new()
    _add_box(bm_floor, (0.0, -40.0, -0.15), (30.0, 96.0, 0.30))
    _mesh_from_bm("Env_GroundRunway", bm_floor, col, mat_runway)

    # Flush Runway Center Guide Stripes & Hangar Trench Grates (Z=0.002 flush plates)
    bm_strips = bmesh.new()
    for y_s in range(2, -82, -2):
        _add_box(bm_strips, (0.0, float(y_s), 0.002), (0.12, 1.15, 0.004))
    _mesh_from_bm("Env_RunwayStripes", bm_strips, col, mat_orange_warn)

    # Subtle Recessed Side Floor Cyan Guide Light Trenches inside Hangar + Approach
    bm_led_c = bmesh.new()
    for s in (-1.0, 1.0):
        _add_box(bm_led_c, (s * 2.15, 0.2, 0.004), (0.04, 6.2, 0.008))
    _mesh_from_bm("Env_HangarFloorLED", bm_led_c, col, mat_led_cyan)

    # === 2. HANGAR BAY ARCHITECTURE (Y = +5.5m .. -3.0m, X = ±4.2m, Roof Z = 5.4m) ===
    bm_st = bmesh.new()
    bm_conc = bmesh.new()
    # Rear hangar bulkhead wall at Y=+5.2m + side walls X=±4.4m + overhead ribbed roof panels (with 2 skylight vents!)
    _add_box(bm_conc, (0.0, 5.2, 2.7), (9.2, 0.4, 5.6))
    for s in (-1.0, 1.0):
        _add_box(bm_conc, (s * 4.4, 1.1, 2.7), (0.4, 8.6, 5.6))
        # Base hazard concrete plinth along lower hangar wall
        _add_box(bm_conc, (s * 4.05, 1.1, 0.22), (0.35, 8.4, 0.44))
        # Structural steel vertical I-beam ribs & diagonal roof braces inside bay
        for y_c in (3.8, 1.4, -0.8, -2.85):
            _add_box(bm_st, (s * 3.95, y_c, 2.7), (0.36, 0.42, 5.4))
            _add_box(bm_st, (s * 3.55, y_c, 4.6), (0.95, 0.28, 0.28), rot_euler=(0, s * math.radians(32), 0))
    # Overhead Steel Gantry Trusses + Partial Roof Ceiling Slabs (carves moody hangar shadows & shaft openings!)
    for y_c in (4.0, 2.0, 0.0, -1.8, -2.9):
        _add_box(bm_st, (0.0, y_c, 5.15), (8.8, 0.34, 0.44))
    for ry, rl in [(3.5, 3.2), (-0.4, 1.8), (-2.3, 1.4)]:
        _add_box(bm_st, (0.0, ry, 5.42), (9.0, rl, 0.22))
    # Front Portal Frame enclosing Blast Doors at Y = -3.0m
    _add_box(bm_st, (0.0, -3.0, 4.85), (9.0, 0.55, 1.3))
    for s in (-1.0, 1.0):
        _add_box(bm_st, (s * 3.55, -3.0, 2.2), (1.8, 0.55, 4.4))

    _mesh_from_bm("Env_HangarSteel", bm_st, col, mat_steel_dk, bevel_w=0.015)
    _mesh_from_bm("Env_HangarWalls", bm_conc, col, mat_concrete)

    # === 3. ANIMATED HYDRAULIC BLAST DOORS (`Door_L` & `Door_R` at Y = -3.0m!) ===
    # Parting smoothly across f42..106 so Shot 2 (f85) shows crisp sunlit/dawn threshold gap & horse breach!
    doors = []
    for s, dname in [(-1.0, "Env_BlastDoor_L"), (1.0, "Env_BlastDoor_R")]:
        bm_d = bmesh.new()
        _add_box(bm_d, (s * 1.35, -3.0, 2.15), (2.68, 0.26, 4.30))
        for rz in (0.55, 1.45, 2.35, 3.25):
            _add_box(bm_d, (s * 1.35, -3.0, rz), (2.60, 0.34, 0.14))
        # Structural X-truss diagonal bracing ribs on door leaf
        _add_box(bm_d, (s * 1.35, -3.0, 1.90), (2.55, 0.30, 0.11), rot_euler=(0, math.radians(32), 0))
        _add_box(bm_d, (s * 1.35, -3.0, 1.90), (2.55, 0.30, 0.11), rot_euler=(0, math.radians(-32), 0))
        d_obj = _mesh_from_bm(dname, bm_d, col, mat_steel_dk, bevel_w=0.012)

        # Orange chevron accent bars + amber warning beacons parented onto door!
        bm_do = bmesh.new()
        for hz_off in (-0.35, 0.15, 0.65):
            _add_box(bm_do, (s * 0.22, -3.0, 1.80 + hz_off), (0.34, 0.36, 0.18))
        d_or = _mesh_from_bm(dname + "_Trim", bm_do, col, mat_orange_warn, bevel_w=0.008)
        d_or.parent = d_obj

        bm_db = bmesh.new()
        _add_box(bm_db, (s * 0.20, -2.82, 3.55), (0.14, 0.10, 0.14))
        _add_box(bm_db, (s * 0.20, -3.18, 3.55), (0.14, 0.10, 0.14))
        d_bc = _mesh_from_bm(dname + "_Beacon", bm_db, col, mat_led_amber)
        d_bc.parent = d_obj

        # Animate Blast Door parting (stops at ±1.85m so orange-striped armored leaves visibly frame Shot 2!)
        for fr, dx in [(1, 0.0), (42, 0.0), (68, s * 0.55), (105, s * 1.85), (360, s * 1.85)]:
            d_obj.location = (dx, 0.0, 0.0)
            d_obj.keyframe_insert(data_path="location", frame=fr)
        doors.append(d_obj)

    # === 4. OUTDOOR TEST RUNWAY: REAL SLOPED JERSEY BARRIERS, STEEL GUARDRAILS, GANTRY BRIDGES ===
    bm_bar = bmesh.new()
    bm_rail = bmesh.new()
    bm_gant = bmesh.new()
    bm_beac = bmesh.new()
    bm_lens_glow = bmesh.new()
    mat_flood_lens = _make_simple_mat("Env_FloodLens", (1.0, 0.85, 0.65), roughness=0.1, metallic=0.0, emit_color=(1.0, 0.72, 0.36), emit_str=14.0)
    for y_pos in range(-5, -85, -4):
        for s in (-1.0, 1.0):
            # Sloped trapezoidal concrete Jersey barrier with steel guardrail top & orange reflectors!
            _append_jersey_barrier(bm_bar, s * 4.35, float(y_pos), 3.72)
            _add_box(bm_rail, (s * 4.22, float(y_pos), 1.06), (0.06, 3.98, 0.10))
            _add_box(bm_rail, (s * 4.22, float(y_pos), 0.96), (0.05, 0.08, 0.24))
            _add_box(bm_beac, (s * 4.02, float(y_pos), 0.72), (0.04, 0.22, 0.06))
        # Tall floodlight pylons every 8m AND anchored vertical steel towers under every overhead gantry bridge!
        is_gantry = y_pos in (-13, -25, -37, -49, -61, -73)
        is_pylon = y_pos in (-9, -17, -21, -29, -33, -41, -45, -53, -57, -65, -69)
        if is_pylon or is_gantry:
            for s in (-1.0, 1.0):
                _add_box(bm_rail, (s * 5.05, float(y_pos), 2.85), (0.30, 0.30, 5.75))
                _add_box(bm_rail, (s * 4.30, float(y_pos), 5.55), (1.75, 0.22, 0.22))
                _add_box(bm_lens_glow, (s * 3.60, float(y_pos), 5.42), (0.48, 0.24, 0.08))
                _add_box(bm_beac, (s * 5.05, float(y_pos), 2.40), (0.32, 0.12, 0.65))
                _add_box(bm_beac, (s * 3.60, float(y_pos), 0.28), (0.08, 0.08, 0.24))
        # Full-span overhead instrumentation gantry trusses anchored solidly onto left & right towers!
        if is_gantry:
            _add_box(bm_rail, (0.0, float(y_pos), 5.65), (10.4, 0.38, 0.36))
            _add_box(bm_beac, (0.0, float(y_pos), 5.44), (1.8, 0.16, 0.10))

    # Distant Industrial Skyline Silos / Wind-Tunnel Towers behind far horizon (Y = -92m)
    for dx, dz, w, d in [(-14.0, 12.0, 6.5, 6.5), (-4.5, 18.5, 7.5, 5.5), (6.5, 14.5, 5.8, 6.2), (16.0, 11.0, 7.0, 6.5)]:
        _add_box(bm_bar, (dx, -90.0, dz * 0.5), (w, d, dz))

    _mesh_from_bm("Env_RunwayBarriers", bm_bar, col, mat_concrete, bevel_w=0.015)
    _mesh_from_bm("Env_RunwayGuardrails", bm_rail, col, mat_galv_rail, bevel_w=0.008)
    _mesh_from_bm("Env_RunwayGantries", bm_gant, col, mat_steel_dk, bevel_w=0.015)
    _mesh_from_bm("Env_RunwayBeacons", bm_beac, col, mat_led_amber)
    _mesh_from_bm("Env_RunwayFloodLenses", bm_lens_glow, col, mat_flood_lens)

    # === 5. VOLUMETRIC DAWN ATMOSPHERE BOX (crisp cinema density 0.0045 -> sharp silhouettes + volumetric beams!) ===
    bm_vol = bmesh.new()
    _add_box(bm_vol, (0.0, -40.0, 5.0), (26.0, 98.0, 11.0))
    mat_vol = bpy.data.materials.new("Env_AtmosphericFog")
    mat_vol.use_nodes = True
    nt_v = mat_vol.node_tree
    nt_v.nodes.clear()
    out_v = nt_v.nodes.new("ShaderNodeOutputMaterial")
    pv = nt_v.nodes.new("ShaderNodeVolumePrincipled")
    pv.inputs["Color"].default_value = (0.62, 0.72, 0.86, 1.0)
    pv.inputs["Density"].default_value = 0.0045
    pv.inputs["Anisotropy"].default_value = 0.72
    nt_v.links.new(pv.outputs["Volume"], out_v.inputs["Volume"])
    vol_obj = _mesh_from_bm("Env_AtmosphereVolume", bm_vol, col, mat_vol)
    vol_obj.display_type = "WIRE"

    # === 6. CINEMATIC STUDIO LIGHTING (Warm Hangar Key + Cold Dawn Exterior Sky + Rim Streaks!) ===
    def add_area(name, loc, tgt, energy, sx, sy, color):
        ld = bpy.data.lights.new(name + "_L", type="AREA")
        ld.shape = "RECTANGLE"
        ld.size = sx
        ld.size_y = sy
        ld.energy = energy
        ld.color = color
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        col.objects.link(lo)
        d = Vector(tgt) - lo.location
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    # Warm overhead industrial bay spotlight casting volumetric beam onto VIKTOR HS-070 inside bay!
    sp_d = bpy.data.lights.new("Light_HangarBaySpot", type="SPOT")
    sp_d.energy = 1400.0
    sp_d.spot_size = math.radians(48)
    sp_d.spot_blend = 0.45
    sp_d.shadow_soft_size = 0.35
    sp_d.color = (1.0, 0.78, 0.56)
    sp_o = bpy.data.objects.new("Light_HangarBaySpot", sp_d)
    sp_o.location = (-1.1, 0.4, 4.4)
    col.objects.link(sp_o)
    sp_o.rotation_euler = (Vector((0.0, 0.0, 1.1)) - sp_o.location).to_track_quat("-Z", "Y").to_euler()

    # Exterior Golden Dawn Sun casting low-angle wet puddle highlights & long shadows!
    sun_d = bpy.data.lights.new("Light_DawnSun", type="SUN")
    sun_d.energy = 4.6
    sun_d.angle = math.radians(2.2)
    sun_d.color = (1.0, 0.76, 0.52)
    sun_o = bpy.data.objects.new("Light_DawnSun", sun_d)
    sun_o.location = (0.0, -30.0, 10.0)
    col.objects.link(sun_o)
    sun_o.rotation_euler = (Vector((0.0, 0.0, 0.0)) - Vector((-14.0, -35.0, 6.2))).to_track_quat("-Z", "Y").to_euler()

    # Hangar cool steel top fill + outdoor runway directional sodium flood spotlights casting volumetric cones!
    add_area("Light_HangarRimFill", (1.6, 1.5, 2.8), (0.0, 0.0, 1.1), 160.0, 1.4, 1.8, (0.55, 0.72, 1.0))
    for k_y in (-6.0, -14.0, -22.0, -30.0, -38.0, -46.0, -54.0, -62.0, -70.0):
        # Overhead volumetric warm sodium spotlight cone per gantry
        sp_r_d = bpy.data.lights.new(f"Light_PylonCone_{-k_y}", type="SPOT")
        sp_r_d.energy = 2400.0
        sp_r_d.spot_size = math.radians(48)
        sp_r_d.spot_blend = 0.45
        sp_r_d.shadow_soft_size = 0.25
        sp_r_d.color = (1.0, 0.65, 0.30)
        sp_r_o = bpy.data.objects.new(f"Light_PylonCone_{-k_y}", sp_r_d)
        sp_r_o.location = (3.4, k_y, 5.2)
        col.objects.link(sp_r_o)
        sp_r_o.rotation_euler = (Vector((0.0, k_y, 0.5)) - sp_r_o.location).to_track_quat("-Z", "Y").to_euler()
        # Subtle cool twilight rim counterbalance
        add_area(f"Light_RunwayCool_{-k_y}", (-3.6, k_y - 2.0, 4.4), (0.0, k_y - 2.0, 0.8), 260.0, 1.4, 2.4, (0.45, 0.68, 1.0))

    # Procedural Pre-Dawn Sunrise Horizon Sky Gradient (warm horizon amber band -> deep cobalt zenith!)
    world = bpy.data.worlds.new("World_Film")
    scene.world = world
    world.use_nodes = True
    nt_w = world.node_tree
    bg = nt_w.nodes.get("Background")
    if bg:
        bg.inputs["Strength"].default_value = 0.48
        tc_w = nt_w.nodes.new("ShaderNodeTexCoord")
        sep_w = nt_w.nodes.new("ShaderNodeSeparateXYZ")
        ramp_w = nt_w.nodes.new("ShaderNodeValToRGB")
        ramp_w.color_ramp.elements[0].position = 0.0
        ramp_w.color_ramp.elements[0].color = (0.34, 0.18, 0.10, 1.0)
        e_mid = ramp_w.color_ramp.elements.new(0.11)
        e_mid.color = (0.11, 0.14, 0.24, 1.0)
        ramp_w.color_ramp.elements[-1].position = 0.36
        ramp_w.color_ramp.elements[-1].color = (0.025, 0.042, 0.082, 1.0)
        nt_w.links.new(tc_w.outputs["Generated"], sep_w.inputs["Vector"])
        nt_w.links.new(sep_w.outputs["Z"], ramp_w.inputs["Fac"])
        nt_w.links.new(ramp_w.outputs["Color"], bg.inputs["Color"])

    # === 7. BLENDER 5.0 COMPOSITOR ("AFTER EFFECTS" BLOOM + ANAMORPHIC GLARE + SUBTLE DISPERSION) ===
    scene.use_nodes = True
    c_tree = bpy.data.node_groups.new("Film_Compositor_FX", "CompositorNodeTree")
    scene.compositing_node_group = c_tree
    c_tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")

    rl = c_tree.nodes.new("CompositorNodeRLayers")
    rl.location = (-400, 0)

    # Fog Glow Glare for optical lenses, warning beacons & sparks!
    glare = c_tree.nodes.new("CompositorNodeGlare")
    glare.inputs["Type"].default_value = "Fog Glow"
    glare.inputs["Quality"].default_value = "High"
    glare.inputs["Threshold"].default_value = 1.15
    glare.inputs["Size"].default_value = 0.72
    glare.inputs["Strength"].default_value = 0.58
    glare.location = (-120, 0)
    c_tree.links.new(rl.outputs["Image"], glare.inputs["Image"])

    # Subtle cinematic lens chromatic fringe
    lens = c_tree.nodes.new("CompositorNodeLensdist")
    lens.inputs["Distortion"].default_value = -0.008
    lens.inputs["Dispersion"].default_value = 0.005
    lens.inputs["Fit"].default_value = True
    lens.location = (160, 0)
    c_tree.links.new(glare.outputs["Image"], lens.inputs["Image"])

    comp = c_tree.nodes.new("NodeGroupOutput")
    comp.location = (440, 0)
    c_tree.links.new(lens.outputs["Image"], comp.inputs["Image"])

    return col
