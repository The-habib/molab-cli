import math
import bmesh
import bpy
from mathutils import Vector, Matrix
from horse_utils import (
    parent_to_bone,
    make_obj,
    add_bevel,
    add_subsurf,
    loft_rings,
    loft_tube,
    catmull_rom,
    append_bolt,
    append_rotary_drum,
    append_hydraulic_cylinder,
    append_cabled_harness,
)


def _create_convex_drum_shell(name, center, side_sign, radius, crown_depth, back_depth, col, mat_decal, mat_dark, parent_arm):
    """
    Build sleek aerospace circular mission/power drum pod:
      - Gently convex composite dome with clean bevel rim lip
      - Planar UV with U = 0.5 + side_sign * (y - cy) / (2*R) so VIKTOR HS-070 & G read strictly upright & forward on BOTH Left and Right views!
      - Compact tapered inner mounting flange (no bulky inner black donut!)
    """
    cx, cy, cz = center
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    n_rad = 10
    n_ang = 56
    rings = []
    for j in range(1, n_rad + 1):
        rn = j / float(n_rad)
        r = radius * rn
        x_bulge = crown_depth * math.sqrt(max(0.0, 1.0 - 0.85 * (rn ** 2)))
        if rn > 0.94:
            x_bulge -= 0.006 * ((rn - 0.94) / 0.06)
        ring = []
        for i in range(n_ang):
            a = 2.0 * math.pi * i / float(n_ang)
            y = cy + r * math.cos(a)
            z = cz + r * math.sin(a)
            ring.append(Vector((cx + side_sign * x_bulge, y, z)))
        rings.append(ring)

    # Compact chamfered mounting rim returning inward seamlessly toward chassis!
    for r_scale, x_back in [(0.996, -0.008), (0.945, -back_depth)]:
        ring = []
        r = radius * r_scale
        for i in range(n_ang):
            a = 2.0 * math.pi * i / float(n_ang)
            ring.append(Vector((cx + side_sign * x_back, cy + r * math.cos(a), cz + r * math.sin(a))))
        rings.append(ring)

    b_rings = loft_rings(bm, rings, closed_u=True, cap_ends=False)
    c_vert = bm.verts.new(Vector((cx + side_sign * crown_depth, cy, cz)))
    for i in range(n_ang):
        i2 = (i + 1) % n_ang
        bm.faces.new((c_vert, b_rings[0][i], b_rings[0][i2]))

    back_c = bm.verts.new(Vector((cx - side_sign * back_depth, cy, cz)))
    for i in range(n_ang):
        i2 = (i + 1) % n_ang
        bm.faces.new((back_c, b_rings[-1][i2], b_rings[-1][i]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    for f in bm.faces:
        fc = f.calc_center_median()
        fn = f.normal
        if (fn.x * side_sign > 0.35) and (abs(fc.x - cx) < crown_depth + 0.01):
            f.material_index = 0
        else:
            f.material_index = 1
        for lp in f.loops:
            co = lp.vert.co
            # Fixed U sign (+side_sign) so text reads strictly LEFT-TO-RIGHT on both Left & Right cameras!
            u = 0.5 + side_sign * ((co.y - cy) / (2.0 * radius))
            v = 0.5 + ((co.z - cz) / (2.0 * radius))
            lp[uv_layer].uv = (max(0.01, min(0.99, u)), max(0.01, min(0.99, v)))

    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mat_decal)
    obj.data.materials.append(mat_dark)
    parent_to_bone(obj, parent_arm, "Bone_Spine")
    add_subsurf(obj, levels=1, render_levels=2)

    bm_hw = bmesh.new()
    for kb in range(16):
        a = 2.0 * math.pi * kb / 16.0
        rb = radius * 0.925
        xb = crown_depth * math.sqrt(max(0.0, 1.0 - 0.85 * (0.925 ** 2)))
        append_bolt(
            bm_hw,
            Vector((cx + side_sign * (xb + 0.0008), cy + rb * math.cos(a), cz + rb * math.sin(a))),
            Vector((side_sign, 0.1 * math.cos(a), 0.1 * math.sin(a))).normalized(),
            radius=0.0042, height=0.0022, segs=6,
        )
    # Recessed narrow anodized chassis collar coupling drum cleanly into internal frame
    bmesh.ops.create_cone(
        bm_hw, cap_ends=True, cap_tris=False, segments=32,
        radius1=radius * 0.72, radius2=radius * 0.64, depth=0.042,
        matrix=Matrix.Translation((cx - side_sign * (back_depth + 0.018), cy, cz)) @ Matrix.Rotation(math.pi * 0.5, 4, (0, 1, 0)),
    )
    make_obj(name + "_RimHardware", bm_hw, col, mat=mat_dark, smooth=True, parent=parent_arm, bone_name="Bone_Spine")
    return obj


def _append_sculpted_thorax_hull(bm_frame, bm_gray):
    """Build sleek lofted tapered equine chassis hull + contoured pelvic armor (NO blocky raw cubes!)."""
    # Main internal anodized structural core hull sweeping gracefully from tucked chest prow (Y=-0.38) to rear turbine cowl (Y=+0.82)
    sections = [
        (-0.36, 1.03, 0.075, 0.155, 0.65),   # recessed chest prow keel (fits inside front drum span!)
        (-0.22, 1.05, 0.115, 0.215, 0.58),   # shoulder bay
        (0.06, 1.06, 0.105, 0.205, 0.52),    # waist core engine bay (inset so planetary hub & fins sit outside cleanly!)
        (0.36, 1.05, 0.115, 0.210, 0.55),    # flank engine core
        (0.64, 1.05, 0.115, 0.205, 0.60),    # rear hip bay
        (0.82, 1.03, 0.088, 0.145, 0.70),    # tapered rear pelvis ring housing radial fan!
    ]
    rings = []
    for sy, sz, wx, hz, sq in sections:
        ring = []
        for i in range(24):
            a = 2.0 * math.pi * i / 24.0
            ca, sa = math.cos(a), math.sin(a)
            ring.append(Vector((wx * math.copysign(abs(ca) ** sq, ca), sy, sz + hz * math.copysign(abs(sa) ** sq, sa))))
        rings.append(ring)
    loft_rings(bm_frame, rings, closed_u=True, cap_ends=True)

    # Sculpted Curved Rear Pelvic / Haunch Cowl Armor (wraps seamlessly around upper fan housing matching BACK VIEW!)
    p_rings = []
    for sy, sz_top, hw, thick in [
        (0.46, 1.29, 0.135, 0.06),
        (0.60, 1.28, 0.155, 0.07),
        (0.74, 1.24, 0.142, 0.08),
        (0.84, 1.17, 0.105, 0.06),
    ]:
        ring = []
        for i in range(18):
            t = i / 17.0
            ang = -0.15 * math.pi + t * 1.30 * math.pi
            ring.append(Vector((hw * math.cos(ang), sy, sz_top - thick * (1.0 - math.sin(ang)))))
        # Close curved dorsal plate thickness downward
        for i in range(17, -1, -1):
            t = i / 17.0
            ang = -0.15 * math.pi + t * 1.30 * math.pi
            ring.append(Vector((hw * 0.78 * math.cos(ang), sy, sz_top - 0.025 - thick * (1.0 - math.sin(ang)))))
        p_rings.append(ring)
    loft_rings(bm_gray, p_rings, closed_u=True, cap_ends=True)


def build_chassis_and_drums(col, mats, arm_obj):
    objs = []

    bm_frame = bmesh.new()
    bm_gun = bmesh.new()
    bm_chrome = bmesh.new()
    bm_gray = bmesh.new()
    bm_orange = bmesh.new()
    bm_red_plug = bmesh.new()

    _append_sculpted_thorax_hull(bm_frame, bm_gray)

    # Sleek tapered top saddle console bridge (Y=-0.04..+0.44, Z=1.24..1.31)
    s_rings = []
    for sy, wx, hz in [(-0.04, 0.095, 1.305), (0.18, 0.085, 1.285), (0.44, 0.095, 1.295)]:
        ring = []
        for k in range(12):
            a = 2.0 * math.pi * k / 12.0
            ring.append(Vector((wx * math.cos(a), sy, hz + 0.025 * math.sin(a))))
        s_rings.append(ring)
    loft_rings(bm_frame, s_rings, closed_u=True, cap_ends=True)
    bmesh.ops.create_cube(
        bm_orange, size=1.0,
        matrix=Matrix.Translation((0.0, 0.18, 1.308)) @ Matrix.Diagonal((0.082, 0.14, 0.014, 1.0)),
    )

    # Exposed Lateral Waist Engine Bays (planetary drums, cooling fins, pressurized canisters, diagonal pistons, bolts!)
    for s in (-1.0, 1.0):
        # 1. Central Planetary Rotary Hub (SADDLE DETAIL center!)
        append_rotary_drum(
            bm_gun, bm_orange, bm_chrome,
            center=(s * 0.125, 0.22, 1.02), axis=(s, 0, 0),
            radius=0.056, width=0.048, ring_rad=0.032,
        )
        # 2. Horizontal Ribbed Heatsink Cooling Fins + End Frame Brackets with Bolts
        for k_fin in range(9):
            fz = 1.125 + k_fin * 0.0125
            bmesh.ops.create_cube(
                bm_gun, size=1.0,
                matrix=Matrix.Translation((s * 0.124, 0.22, fz)) @ Matrix.Diagonal((0.044, 0.195, 0.005, 1.0)),
            )
        # Vertical end tie bars clamping heatsink pack
        for ey in (0.125, 0.315):
            bmesh.ops.create_cube(
                bm_frame, size=1.0,
                matrix=Matrix.Translation((s * 0.140, ey, 1.175)) @ Matrix.Diagonal((0.014, 0.016, 0.115, 1.0)),
            )
            append_bolt(bm_chrome, (s * 0.148, ey, 1.215), (s, 0, 0), radius=0.0036, height=0.002)
            append_bolt(bm_chrome, (s * 0.148, ey, 1.135), (s, 0, 0), radius=0.0036, height=0.002)

        # 3. Vertical Pressurized Servo Canister + Red Valve Cap
        bmesh.ops.create_cone(
            bm_frame, cap_ends=True, cap_tris=False, segments=20,
            radius1=0.028, radius2=0.028, depth=0.145,
            matrix=Matrix.Translation((s * 0.136, 0.30, 1.04)),
        )
        bmesh.ops.create_cone(
            bm_red_plug, cap_ends=True, cap_tris=False, segments=16,
            radius1=0.017, radius2=0.015, depth=0.020,
            matrix=Matrix.Translation((s * 0.136, 0.30, 1.122)),
        )
        # 4. Angled Diagonal Waist Hydraulic Dampers
        append_hydraulic_cylinder(
            bm_gun, bm_chrome,
            (s * 0.132, 0.09, 1.14), (s * 0.138, 0.30, 0.88),
            barrel_r=0.0135, rod_r=0.0080,
        )
        # 5. Recessed Sculpted Front Breastplate Louvers & Chest Pistons (clean tucked profile in FRONT VIEW!)
        for k_rib in range(7):
            rz = 0.90 + k_rib * 0.026
            bmesh.ops.create_cube(
                bm_gun, size=1.0,
                matrix=Matrix.Translation((0.0, -0.375, rz)) @ Matrix.Diagonal((0.095, 0.028, 0.009, 1.0)),
            )
        append_hydraulic_cylinder(
            bm_gun, bm_chrome,
            (s * 0.068, -0.34, 1.16), (s * 0.078, -0.25, 0.84),
            barrel_r=0.012, rod_r=0.0072,
        )

    # Under-Belly Skid Spine & Finned Battery Module
    bmesh.ops.create_cube(
        bm_frame, size=1.0,
        matrix=Matrix.Translation((0.0, 0.18, 0.84)) @ Matrix.Diagonal((0.15, 0.56, 0.08, 1.0)),
    )
    for k_bat in range(8):
        by = -0.05 + k_bat * 0.062
        bmesh.ops.create_cube(
            bm_gun, size=1.0,
            matrix=Matrix.Translation((0.0, by, 0.79)) @ Matrix.Diagonal((0.115, 0.040, 0.036, 1.0)),
        )

    # Open Recessed Rear Turbine Cooling Fan Core (Ring Shroud + Visible Angled Blades + Spinner Cap!)
    fan_y, fan_z = 0.815, 1.01
    rot_y = Matrix.Rotation(math.pi * 0.5, 4, (1, 0, 0))
    # Outer open shroud torus ring (leaving open dark fan cavity inside!)
    for i in range(32):
        a = 2.0 * math.pi * i / 32.0
        bmesh.ops.create_cube(
            bm_frame, size=1.0,
            matrix=Matrix.Translation((math.cos(a) * 0.102, fan_y, fan_z + math.sin(a) * 0.102))
            @ Matrix.Rotation(-a, 4, (0, 1, 0))
            @ Matrix.Diagonal((0.024, 0.052, 0.024, 1.0)),
        )
    # Recessed backplate behind blades + chrome center spinner + 16 angled steel impeller blades
    bmesh.ops.create_cone(
        bm_frame, cap_ends=True, cap_tris=False, segments=28,
        radius1=0.095, radius2=0.095, depth=0.015,
        matrix=Matrix.Translation((0.0, fan_y - 0.022, fan_z)) @ rot_y,
    )
    bmesh.ops.create_cone(
        bm_chrome, cap_ends=True, cap_tris=False, segments=20,
        radius1=0.028, radius2=0.024, depth=0.042,
        matrix=Matrix.Translation((0.0, fan_y + 0.005, fan_z)) @ rot_y,
    )
    for k_blade in range(16):
        ang = 2.0 * math.pi * k_blade / 16.0
        bx = math.cos(ang) * 0.058
        bz = fan_z + math.sin(ang) * 0.058
        bmesh.ops.create_cube(
            bm_gun, size=1.0,
            matrix=Matrix.Translation((bx, fan_y - 0.004, bz))
            @ Matrix.Rotation(-ang, 4, (0, 1, 0))
            @ Matrix.Rotation(math.radians(38), 4, (1, 0, 0))
            @ Matrix.Diagonal((0.062, 0.016, 0.004, 1.0)),
        )

    # Shoulder & Hip Clevis Gimbal Brackets connecting spine to leg roots cleanly
    for s in (-1.0, 1.0):
        append_rotary_drum(
            bm_frame, bm_orange, bm_chrome,
            center=(s * 0.108, -0.18, 0.74), axis=(s, 0, 0),
            radius=0.056, width=0.088, ring_rad=0.032,
        )
        append_rotary_drum(
            bm_frame, bm_orange, bm_chrome,
            center=(s * 0.115, 0.52, 0.78), axis=(s, 0, 0),
            radius=0.060, width=0.092, ring_rad=0.034,
        )

    for name, bm, mat, bv_w in [
        ("Chassis_MainFrame", bm_frame, mats["frame_black"], 0.003),
        ("Chassis_GunmetalCore", bm_gun, mats["gunmetal"], 0.0020),
        ("Chassis_ChromeHardware", bm_chrome, mats["chrome"], 0.0010),
        ("Chassis_GrayArmor", bm_gray, mats["shell_gray"], 0.003),
        ("Chassis_OrangeAccents", bm_orange, mats["accent_orange"], 0.0020),
        ("Chassis_RedPlugs", bm_red_plug, mats["red_anodized"], 0.0015),
    ]:
        o = make_obj(name, bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name="Bone_Spine")
        add_bevel(o, width=bv_w, segments=2)
        objs.append(o)

    # === 2. 4 AEROSPACE DRUM PODS + 3D PADDLE LATCHES & BRAIDED UMBILICALS ===
    bm_latches = bmesh.new()
    bm_cables = bmesh.new()
    bm_ferrules = bmesh.new()
    bm_plugs = bmesh.new()

    for s, sname in [(-1.0, "L"), (1.0, "R")]:
        cx_f, cy_f, cz_f = s * 0.236, -0.14, 1.00
        objs.append(
            _create_convex_drum_shell(
                f"Drum_Front_{sname}",
                (cx_f, cy_f, cz_f), s, radius=0.278, crown_depth=0.052, back_depth=0.048,
                col=col, mat_decal=mats["front_drum_decal"], mat_dark=mats["frame_black"], parent_arm=arm_obj,
            )
        )
        lx = cx_f + s * 0.050
        bmesh.ops.create_cube(
            bm_latches, size=1.0,
            matrix=Matrix.Translation((lx, cy_f + 0.015, cz_f - 0.02)) @ Matrix.Diagonal((0.020, 0.044, 0.068, 1.0)),
        )
        bmesh.ops.create_cube(
            bm_latches, size=1.0,
            matrix=Matrix.Translation((lx + s * 0.008, cy_f + 0.015, cz_f - 0.015)) @ Matrix.Diagonal((0.014, 0.028, 0.036, 1.0)),
        )

        cx_r, cy_r, cz_r = s * 0.228, 0.58, 1.03
        objs.append(
            _create_convex_drum_shell(
                f"Drum_Rear_{sname}",
                (cx_r, cy_r, cz_r), s, radius=0.272, crown_depth=0.048, back_depth=0.046,
                col=col, mat_decal=mats["rear_drum_decal"], mat_dark=mats["frame_black"], parent_arm=arm_obj,
            )
        )

        plug_pos = Vector((cx_r + s * 0.038, 0.445, 1.155))
        bmesh.ops.create_cone(
            bm_plugs, cap_ends=True, cap_tris=False, segments=16,
            radius1=0.012, radius2=0.011, depth=0.048,
            matrix=Matrix.Translation(plug_pos) @ Matrix.Rotation(math.radians(-16), 4, (1, 0, 0)),
        )
        append_cabled_harness(
            bm_cables, bm_ferrules,
            [
                (s * 0.095, -0.22, 1.32),
                (s * 0.135, -0.05, 1.29),
                (s * 0.130, 0.18, 1.26),
                (s * 0.165, 0.34, 1.27),
                (cx_r + s * 0.040, 0.425, 1.24),
                (plug_pos.x, plug_pos.y, plug_pos.z + 0.022),
            ],
            radius=0.0082, crimp_fracs=(0.12, 0.72, 0.92),
        )
        append_cabled_harness(
            bm_cables, bm_ferrules,
            [
                (s * 0.088, -0.34, 1.21),
                (s * 0.155, -0.22, 1.21),
                (s * 0.145, 0.04, 1.22),
                (s * 0.130, 0.25, 1.19),
                (s * 0.115, 0.38, 1.11),
            ],
            radius=0.0064, crimp_fracs=(0.15, 0.85),
        )
        append_cabled_harness(
            bm_cables, bm_ferrules,
            [
                (s * 0.085, -0.32, 0.92),
                (s * 0.165, -0.20, 0.82),
                (s * 0.148, 0.08, 0.86),
                (s * 0.128, 0.24, 0.96),
            ],
            radius=0.0055, crimp_fracs=(0.1, 0.9),
        )

    for nm, bm, mat in [
        ("Drum_Latches_Black", bm_latches, mats["frame_black"]),
        ("Chassis_BraidedCables", bm_cables, mats["cable_red"]),
        ("Chassis_CableFerrules", bm_ferrules, mats["chrome"]),
        ("Drum_RedUmbilicalPlugs", bm_plugs, mats["red_anodized"]),
    ]:
        objs.append(make_obj(nm, bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name="Bone_Spine"))

    return objs
