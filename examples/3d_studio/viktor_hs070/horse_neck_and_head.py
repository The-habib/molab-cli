import math
import bmesh
import bpy
from mathutils import Vector, Matrix
from horse_utils import (
    parent_to_bone,
    make_obj,
    add_bevel,
    loft_rings,
    loft_tube,
    catmull_rom,
    append_bolt,
    append_hydraulic_cylinder,
    append_cabled_harness,
)


def _append_equine_neck_segment(bm, stations, nu=24, thick=0.012):
    rings = []
    for cy, cz, ty, tz, hw in stations:
        p_crest = Vector((0.0, cy, cz))
        p_throat = Vector((0.0, ty, tz))
        ring = []
        for i in range(nu):
            t = i / float(nu - 1)
            ang = t * math.pi
            sx = -hw * math.cos(ang) * (0.85 + 0.15 * math.sin(ang))
            blend = math.sin(ang) ** 0.72
            py = p_throat.lerp(p_crest, blend).y
            pz = p_throat.lerp(p_crest, blend).z
            ring.append(Vector((sx, py, pz)))
        rings.append(ring)

    b_out = loft_rings(bm, rings, closed_u=False, cap_ends=False)
    inner_rings = []
    for ring in rings:
        r_in = []
        mid = sum(ring, Vector((0, 0, 0))) / float(len(ring))
        for pt in ring:
            d = Vector((pt.x, pt.y - mid.y, pt.z - mid.z))
            if d.length > 1e-4:
                r_in.append(pt - d.normalized() * thick)
            else:
                r_in.append(pt)
        inner_rings.append(r_in)
    b_in = loft_rings(bm, inner_rings, closed_u=False, cap_ends=False)

    n = len(rings)
    for j in range(n - 1):
        bm.faces.new((b_out[j][0], b_in[j][0], b_in[j + 1][0], b_out[j + 1][0]))
        bm.faces.new((b_out[j][-1], b_out[j + 1][-1], b_in[j + 1][-1], b_in[j][-1]))
    for i in range(nu - 1):
        bm.faces.new((b_out[0][i], b_in[0][i], b_in[0][i + 1], b_out[0][i + 1]))
        bm.faces.new((b_out[-1][i], b_out[-1][i + 1], b_in[-1][i + 1], b_in[-1][i]))


def build_neck_and_head(col, mats, arm_obj):
    objs = []

    # === 1. DEEP SEAMLESS EQUINE NECK ARMOR (tucks cleanly behind shoulder drums + 5mm seam gap!) ===
    lower_stations = [
        (0.02, 1.32, -0.22, 1.08, 0.138),   # tucks gracefully behind Front Shoulder Drum top rim!
        (-0.14, 1.44, -0.32, 1.18, 0.125),
        (-0.34, 1.60, -0.45, 1.31, 0.106),
    ]
    upper_stations = [
        (-0.346, 1.605, -0.456, 1.316, 0.104),  # crisp 6mm precision industrial panel gap!
        (-0.50, 1.705, -0.56, 1.42, 0.092),
        (-0.66, 1.785, -0.64, 1.52, 0.082),
    ]
    for nm, b_nm, st in [("Neck_LowerArmor", "Bone_Neck_1", lower_stations), ("Neck_UpperArmor", "Bone_Neck_2", upper_stations)]:
        bm_s = bmesh.new()
        _append_equine_neck_segment(bm_s, st, nu=24, thick=0.012)
        o_s = make_obj(nm, bm_s, col, mat=mats["shell_gray"], smooth=True, parent=arm_obj, bone_name=b_nm)
        add_bevel(o_s, width=0.0026, segments=2)
        objs.append(o_s)

    # Flush Articulated Dorsal Neck Crest Spine (7 low-profile overlapping fins!) + Vents + Throat Hydraulics
    bm_n_dark = bmesh.new()
    bm_n_gun = bmesh.new()
    bm_n_chrome = bmesh.new()
    bm_n_cab = bmesh.new()
    bm_n_fer = bmesh.new()

    for idx, (cy, cz, pitch) in enumerate([
        (-0.08, 1.38, -42), (-0.18, 1.47, -40), (-0.28, 1.55, -38),
        (-0.39, 1.63, -34), (-0.49, 1.69, -29), (-0.58, 1.74, -24), (-0.65, 1.78, -16),
    ]):
        bmesh.ops.create_cube(
            bm_n_dark, size=1.0,
            matrix=Matrix.Translation((0.0, cy, cz)) @ Matrix.Rotation(math.radians(pitch), 4, (1, 0, 0)) @ Matrix.Diagonal((0.028, 0.068, 0.014, 1.0)),
        )
        for s in (-1.0, 1.0):
            if idx % 2 == 1:
                append_bolt(bm_n_chrome, (s * 0.094, cy - 0.04, cz - 0.075), (s, 0.1, 0.2), radius=0.0034, height=0.0020)
            if idx == 4:
                bmesh.ops.create_cube(
                    bm_n_dark, size=1.0,
                    matrix=Matrix.Translation((s * 0.088, cy - 0.02, cz - 0.105)) @ Matrix.Rotation(math.radians(-30), 4, (1, 0, 0)) @ Matrix.Diagonal((0.014, 0.068, 0.011, 1.0)),
                )

    sp_pts = catmull_rom([(0, -0.26, 1.16), (0, -0.44, 1.30), (0, -0.58, 1.44), (0, -0.66, 1.56)], samples_per_seg=6)
    loft_tube(bm_n_dark, sp_pts, 0.022, radial_segs=12, cap_ends=True)
    for k_v in range(6):
        vp = sp_pts[min(len(sp_pts) - 1, k_v * 3 + 1)]
        bmesh.ops.create_cube(
            bm_n_gun, size=1.0,
            matrix=Matrix.Translation(vp) @ Matrix.Rotation(math.radians(-38), 4, (1, 0, 0)) @ Matrix.Diagonal((0.062, 0.040, 0.020, 1.0)),
        )
    for s in (-1.0, 1.0):
        append_hydraulic_cylinder(
            bm_n_gun, bm_n_chrome,
            (s * 0.052, -0.38, 1.21), (s * 0.044, -0.62, 1.52),
            barrel_r=0.013, rod_r=0.0080,
        )
        append_cabled_harness(
            bm_n_cab, bm_n_fer,
            [
                (s * 0.042, -0.74, 1.36),
                (s * 0.055, -0.68, 1.21),
                (s * 0.072, -0.55, 1.14),
                (s * 0.086, -0.40, 1.21),
                (s * 0.105, -0.24, 1.30),
            ],
            radius=0.0064, crimp_fracs=(0.08, 0.92),
        )
        append_cabled_harness(
            bm_n_cab, bm_n_fer,
            [
                (s * 0.026, -0.73, 1.38),
                (s * 0.040, -0.64, 1.26),
                (s * 0.058, -0.48, 1.21),
                (s * 0.088, -0.32, 1.26),
            ],
            radius=0.0048, crimp_fracs=(0.12, 0.88),
        )

    for nm, bm, mat, bv_w in [
        ("Neck_SpineDark", bm_n_dark, mats["frame_black"], 0.002),
        ("Neck_HydraulicsGunmetal", bm_n_gun, mats["gunmetal"], 0.0018),
        ("Neck_ChromeHardware", bm_n_chrome, mats["chrome"], 0.001),
        ("Neck_BraidedCables", bm_n_cab, mats["cable_red"], 0.0),
        ("Neck_CableFerrules", bm_n_fer, mats["chrome"], 0.001),
    ]:
        o = make_obj(nm, bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name="Bone_Neck_1")
        if bv_w > 0:
            add_bevel(o, width=bv_w, segments=2)
        objs.append(o)

    # === 2. TRANSFORMER SENSOR HEAD (`Bone_Head` — Zero Muzzle Z-Fighting!) ===
    bm_hd_dark = bmesh.new()
    bm_hd_white = bmesh.new()
    bm_hd_orange = bmesh.new()
    bm_hd_chrome = bmesh.new()
    bm_hd_glass = bmesh.new()
    bm_hd_glow = bmesh.new()

    # A. Dark Charcoal Cranial Crown Dome
    cr_spine = [
        (Vector((0, -0.62, 1.65)), 0.080, 0.082),
        (Vector((0, -0.68, 1.72)), 0.078, 0.076),
        (Vector((0, -0.75, 1.74)), 0.070, 0.064),
        (Vector((0, -0.80, 1.72)), 0.060, 0.046),
    ]
    cr_rings = []
    for c_pt, hw, hz in cr_spine:
        ring = []
        for i in range(20):
            a = 2.0 * math.pi * i / 20.0
            ca, sa = math.cos(a), math.sin(a)
            ring.append(c_pt + Vector((hw * math.copysign(abs(ca) ** 0.72, ca), 0.0, hz * math.copysign(abs(sa) ** 0.72, sa))))
        cr_rings.append(ring)
    loft_rings(bm_hd_dark, cr_rings, closed_u=True, cap_ends=True)

    # Recessed Central Vision Core Spine (strictly tucked +18mm inward behind outer White Visor faceplates -> ZERO clipping!)
    muzzle_rings = []
    for my, mz, hx, hy in [
        (-0.758, 1.72, 0.036, 0.048),
        (-0.785, 1.56, 0.036, 0.046),
        (-0.768, 1.41, 0.028, 0.038),
        (-0.745, 1.34, 0.022, 0.030),
    ]:
        ring = []
        for i in range(16):
            a = 2.0 * math.pi * i / 16.0
            ca, sa = math.cos(a), math.sin(a)
            ring.append(Vector((hx * math.copysign(abs(ca) ** 0.55, ca), my + hy * math.copysign(abs(sa) ** 0.55, sa), mz)))
        muzzle_rings.append(ring)
    loft_rings(bm_hd_dark, muzzle_rings, closed_u=True, cap_ends=True)

    # Separate narrow central matte-black vision bridge fin visible strictly within Z=1.36..1.71 (zero poking!)
    for my, mz, hx, hy, hz in [
        (-0.818, 1.675, 0.011, 0.016, 0.095),
        (-0.824, 1.565, 0.012, 0.018, 0.125),
        (-0.806, 1.445, 0.010, 0.016, 0.105),
        (-0.786, 1.375, 0.008, 0.013, 0.065),
    ]:
        bmesh.ops.create_cube(
            bm_hd_dark, size=1.0,
            matrix=Matrix.Translation((0.0, my, mz)) @ Matrix.Diagonal((hx * 2.0, hy * 2.0, hz, 1.0)),
        )

    # B. Split Sculpted Cream-White Faceplates (L & R) + Continuous Orange Cheek Shrouds tucked under dials!
    face_stations = [
        # (z, y_front, y_mid_seam, y_back, x_in, x_mid, x_outer)
        (1.735, -0.838, -0.805, -0.735, 0.013, 0.056, 0.068),
        (1.690, -0.844, -0.808, -0.718, 0.014, 0.058, 0.072),
        (1.600, -0.846, -0.804, -0.692, 0.015, 0.058, 0.076),
        (1.500, -0.830, -0.785, -0.672, 0.014, 0.049, 0.074),
        (1.400, -0.808, -0.762, -0.680, 0.012, 0.038, 0.060),
        (1.335, -0.790, -0.748, -0.710, 0.010, 0.029, 0.042),
    ]
    for s in (-1.0, 1.0):
        wh_rings = []
        for z, yf, ym, yb, xi, xm, xo in face_stations:
            ring = [
                Vector((s * xi, yf + 0.002, z)),
                Vector((s * (0.5 * (xi + xm)), yf - 0.004, z)),
                Vector((s * xm, ym + 0.002, z)),
                Vector((s * (xm - 0.010), ym + 0.024, z)),
                Vector((s * (0.5 * (xi + xm)), yf + 0.024, z)),
                Vector((s * xi, yf + 0.020, z)),
            ]
            wh_rings.append(ring)
        loft_rings(bm_hd_white, wh_rings, closed_u=True, cap_ends=True)

        # Orange cheek plate starts at z=1.690 so it slides seamlessly underneath the circular clock dial!
        or_rings = []
        for z, yf, ym, yb, xi, xm, xo in face_stations[1:]:
            ring = [
                Vector((s * (xm - 0.002), ym + 0.003, z)),
                Vector((s * xo, 0.5 * (ym + yb), z)),
                Vector((s * (xo * 0.90), yb, z)),
                Vector((s * (xm * 0.72), yb + 0.012, z)),
                Vector((s * (xm - 0.012), ym + 0.020, z)),
            ]
            or_rings.append(ring)
        loft_rings(bm_hd_orange, or_rings, closed_u=True, cap_ends=True)

        append_bolt(bm_hd_chrome, (s * 0.068, -0.735, 1.48), (s * 0.9, -0.3, 0.0), radius=0.0035, height=0.0020)
        append_hydraulic_cylinder(
            bm_hd_dark, bm_hd_chrome,
            (s * 0.036, -0.74, 1.36), (s * 0.044, -0.65, 1.49),
            barrel_r=0.010, rod_r=0.0060,
        )

    # C. Dual Coated Optical Vision Camera Lenses
    for z_cam, y_cam, rad in [(1.655, -0.840, 0.0145), (1.555, -0.844, 0.0115)]:
        rot_f = Matrix.Rotation(math.radians(90), 4, (1, 0, 0))
        bmesh.ops.create_cone(
            bm_hd_dark, cap_ends=True, cap_tris=False, segments=20,
            radius1=rad * 1.18, radius2=rad * 1.18, depth=0.022,
            matrix=Matrix.Translation((0.0, y_cam + 0.008, z_cam)) @ rot_f,
        )
        bmesh.ops.create_cone(
            bm_hd_glow, cap_ends=True, cap_tris=False, segments=18,
            radius1=rad * 0.62, radius2=rad * 0.62, depth=0.006,
            matrix=Matrix.Translation((0.0, y_cam + 0.002, z_cam)) @ rot_f,
        )
        bmesh.ops.create_icosphere(
            bm_hd_glass, subdivisions=2, radius=rad * 0.92,
            matrix=Matrix.Translation((0.0, y_cam - 0.001, z_cam)) @ Matrix.Diagonal((1.0, 0.45, 1.0, 1.0)),
        )

    for nm, bm, mat, bv_w in [
        ("Head_DarkCore", bm_hd_dark, mats["shell_dark_gray"], 0.0022),
        ("Head_WhiteVisor", bm_hd_white, mats["utility_white"], 0.0024),
        ("Head_OrangeCheeks", bm_hd_orange, mats["accent_orange"], 0.0024),
        ("Head_ChromeHW", bm_hd_chrome, mats["chrome"], 0.001),
        ("Head_OpticGlass", bm_hd_glass, mats["optic_glass"], 0.0),
        ("Head_OpticGlow", bm_hd_glow, mats["optic_glow"], 0.0),
    ]:
        o = make_obj(nm, bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name="Bone_Head")
        if bv_w > 0:
            add_bevel(o, width=bv_w, segments=2)
        objs.append(o)

    # D. Flush Temple Clock Encoder Dials
    for s, sname in [(-1.0, "L"), (1.0, "R")]:
        bm_d = bmesh.new()
        uv_l = bm_d.loops.layers.uv.new("UVMap")
        dc = Vector((s * 0.080, -0.700, 1.675))
        rad = 0.065
        n_seg = 36
        r_out = [bm_d.verts.new(dc + Vector((s * 0.011, rad * math.cos(2 * math.pi * i / n_seg), rad * math.sin(2 * math.pi * i / n_seg)))) for i in range(n_seg)]
        r_bk = [bm_d.verts.new(dc + Vector((-s * 0.014, rad * 0.96 * math.cos(2 * math.pi * i / n_seg), rad * 0.96 * math.sin(2 * math.pi * i / n_seg)))) for i in range(n_seg)]
        v_ctr = bm_d.verts.new(dc + Vector((s * 0.015, 0, 0)))
        for i in range(n_seg):
            i2 = (i + 1) % n_seg
            bm_d.faces.new((v_ctr, r_out[i], r_out[i2]))
            bm_d.faces.new((r_out[i], r_bk[i], r_bk[i2], r_out[i2]))
        bmesh.ops.recalc_face_normals(bm_d, faces=bm_d.faces)
        for f in bm_d.faces:
            f.material_index = 0 if (f.normal.x * s > 0.4) else 1
            for lp in f.loops:
                co = lp.vert.co
                u = 0.5 + s * ((co.y - dc.y) / (2.0 * rad))
                v = 0.5 + ((co.z - dc.z) / (2.0 * rad))
                lp[uv_l].uv = (max(0.01, min(0.99, u)), max(0.01, min(0.99, v)))
        d_mesh = bpy.data.meshes.new(f"Head_Dial_{sname}_Mesh")
        bm_d.to_mesh(d_mesh)
        bm_d.free()
        for p in d_mesh.polygons:
            p.use_smooth = True
        d_obj = bpy.data.objects.new(f"Head_Dial_{sname}", d_mesh)
        col.objects.link(d_obj)
        d_obj.data.materials.append(mats["head_dial_decal"])
        d_obj.data.materials.append(mats["frame_black"])
        parent_to_bone(d_obj, arm_obj, "Bone_Head")
        objs.append(d_obj)

    # E. Sleek Knife-Edge Comms Blade Antenna Ears
    for s, sname, b_nm in [(-1.0, "L", "Bone_Ear_L"), (1.0, "R", "Bone_Ear_R")]:
        bm_ed = bmesh.new()
        bm_ew = bmesh.new()
        bm_ec = bmesh.new()
        p_base = Vector((s * 0.066, -0.76, 1.77))
        p_tip = Vector((s * 0.094, -0.92, 1.99))
        ax_up = (p_tip - p_base).normalized()
        ax_side = Vector((s, 0.0, 0.0)).normalized()
        ax_fwd = ax_up.cross(ax_side).normalized()
        if ax_fwd.y > 0:
            ax_fwd = -ax_fwd

        rings_outer = []
        for sf in (0.0, 0.16, 0.45, 0.78, 0.96, 1.0):
            pc = p_base.lerp(p_tip, sf)
            w_depth = 0.038 * (0.68 + 0.32 * math.sin(sf * math.pi * 0.88)) * (1.0 - 0.75 * (sf ** 2.2))
            w_thick = 0.012 * (1.0 - 0.62 * (sf ** 1.6))
            ring = []
            for k in range(12):
                a = 2.0 * math.pi * k / 12.0
                ring.append(pc + ax_side * (w_thick * math.cos(a)) + ax_fwd * (w_depth * math.sin(a)))
            rings_outer.append(ring)
        loft_rings(bm_ed, rings_outer, closed_u=True, cap_ends=True)

        cu_pts = [p_base.lerp(p_tip, t) + ax_fwd * (0.014 * (1.0 - 0.45 * t)) - ax_side * (s * 0.004) for t in (0.10, 0.45, 0.84)]
        loft_tube(bm_ec, cu_pts, [0.009, 0.008, 0.0035], radial_segs=8, cap_ends=True)
        wh_pts = [p_base.lerp(p_tip, t) - ax_fwd * (0.015 * (1.0 - 0.50 * t)) + ax_side * (s * 0.006) for t in (0.08, 0.50, 0.90)]
        loft_tube(bm_ew, wh_pts, [0.007, 0.0065, 0.003], radial_segs=8, cap_ends=True)

        for part, bm, mat in [("Frame", bm_ed, mats["frame_black"]), ("Copper", bm_ec, mats["copper_ear"]), ("Vane", bm_ew, mats["utility_white"])]:
            eo = make_obj(f"Ear_{sname}_{part}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_nm)
            add_bevel(eo, width=0.0014, segments=2)
            objs.append(eo)

    return objs
