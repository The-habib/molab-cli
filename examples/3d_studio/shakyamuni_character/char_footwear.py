import math
import bmesh
import bpy
from mathutils import Vector, Matrix, Euler
from char_utils import (
    make_mesh_obj,
    add_subsurf,
    add_solidify,
    add_bevel,
    loft_tube,
    loft_rings,
    catmull_rom_chain,
    smooth_step,
)


def _shoe_plan_halfwidth(t_y, side_sign):
    base_w = 0.036 + 0.017 * math.sin((t_y ** 0.72) * math.pi)
    if t_y > 0.65:
        t_toe = (t_y - 0.65) / 0.35
        base_w *= max(0.06, 1.0 - 0.66 * (t_toe ** 1.65))
    elif t_y < 0.25:
        t_heel = (0.25 - t_y) / 0.25
        base_w *= max(0.20, 1.0 - 0.28 * (t_heel ** 1.6))
    if 0.25 < t_y < 0.58 and side_sign < 0:
        base_w *= 0.89
    return max(0.006, base_w)


def _shoe_last_point(t_y, ang, is_left=True, radial_extra=0.0):
    y = 0.085 - t_y * 0.280
    ca = math.cos(ang)
    sa = math.sin(ang)
    lat_dir = 1.0 if is_left else -1.0
    side_s = ca * lat_dir
    hw = _shoe_plan_halfwidth(t_y, side_s) + radial_extra

    cap_scale = 1.0
    if t_y > 0.94:
        cap_scale = math.sin(((1.0 - t_y) / 0.06) * math.pi * 0.5) ** 0.55
    elif t_y < 0.06:
        cap_scale = math.sin((t_y / 0.06) * math.pi * 0.5) ** 0.55

    rock = 0.014 * max(0.0, (t_y - 0.78) / 0.22) ** 2
    z_floor = 0.020 + rock

    if t_y > 0.68:
        u_toe = (1.0 - t_y) / 0.32
        h_top = 0.026 + 0.038 * (u_toe ** 0.72) + rock
    elif t_y > 0.28:
        u_mid = (t_y - 0.28) / 0.40
        h_top = 0.095 - 0.032 * u_mid + rock
    else:
        h_top = 0.088 + 0.008 * (1.0 - t_y / 0.28) + rock

    if 0.06 < t_y < 0.34 and sa > 0.35:
        dip = math.sin(((t_y - 0.06) / 0.28) * math.pi) * ((sa - 0.35) / 0.65)
        h_top -= 0.016 * dip

    x = hw * ca * cap_scale
    if sa >= 0.0:
        z = z_floor + (h_top + radial_extra - z_floor) * (sa ** 0.78) * (0.25 + 0.75 * cap_scale)
    else:
        z = z_floor + 0.008 * sa * cap_scale
    return Vector((x, y, z))


def _build_single_sneaker(col, mats, name_prefix, world_mat, is_left=True):
    objs = []

    # 1. Waffle Rubber Outsole matched 1:1 to last cap scale (no flat duckbill overhang!)
    bm_out = bmesh.new()
    nu_s, nv_s = 32, 18
    out_rings = []
    for j in range(1, nv_s - 1):
        vy = j / float(nv_s - 1)
        y = 0.085 - vy * 0.278
        rock = 0.014 * max(0.0, (vy - 0.76) / 0.24) ** 2
        cap = 1.0
        if vy > 0.92:
            cap = math.sin(((1.0 - vy) / 0.08) * math.pi * 0.5) ** 0.5
        elif vy < 0.08:
            cap = math.sin((vy / 0.08) * math.pi * 0.5) ** 0.5
        z_bot = rock
        z_top = 0.008 + rock + (0.010 if vy > 0.90 else 0.0)
        z_m = 0.5 * (z_bot + z_top)
        hz = 0.5 * (z_top - z_bot)
        ring = []
        for i in range(nu_s):
            ang = 2.0 * math.pi * i / float(nu_s)
            ca, sa = math.cos(ang), math.sin(ang)
            hw = (_shoe_plan_halfwidth(vy, ca * (1.0 if is_left else -1.0)) + 0.0028) * cap
            ring.append(Vector((hw * ca, y, z_m + hz * sa)))
        out_rings.append(ring)
    loft_rings(bm_out, out_rings, closed_u=True, cap_ends=True)

    for vy_lug in (0.14, 0.26, 0.46, 0.60, 0.74, 0.85):
        y_l = 0.085 - vy_lug * 0.278
        rock = 0.014 * max(0.0, (vy_lug - 0.76) / 0.24) ** 2
        hw_l = _shoe_plan_halfwidth(vy_lug, 0.0) * 0.70
        for side_x in (-0.56, 0.0, 0.56):
            bmesh.ops.create_cube(
                bm_out,
                size=1.0,
                matrix=Matrix.Translation((side_x * hw_l, y_l, rock - 0.0014))
                @ Matrix.Diagonal((hw_l * 0.38, 0.014, 0.0038, 1.0)),
            )

    out_obj = make_mesh_obj(f"{name_prefix}_Outsole", bm_out, col, mat=mats["shoe_outsole"], smooth=True)
    add_bevel(out_obj, width=0.0010, segments=2)
    out_obj.matrix_world = world_mat
    objs.append(out_obj)

    # 2. Cushioned Midsole aligned tightly under upper last
    bm_mid = bmesh.new()
    mid_rings = []
    for j in range(1, nv_s - 1):
        vy = j / float(nv_s - 1)
        y = 0.085 - vy * 0.278
        rock = 0.014 * max(0.0, (vy - 0.76) / 0.24) ** 2
        cap = 1.0
        if vy > 0.92:
            cap = math.sin(((1.0 - vy) / 0.08) * math.pi * 0.5) ** 0.5
        elif vy < 0.08:
            cap = math.sin((vy / 0.08) * math.pi * 0.5) ** 0.5
        z_bot = 0.007 + rock
        z_top = 0.041 - 0.018 * smooth_step(0.15, 0.85, vy) + rock
        z_m = 0.5 * (z_bot + z_top)
        hz = 0.5 * (z_top - z_bot)
        ring = []
        for i in range(nu_s):
            ang = 2.0 * math.pi * i / float(nu_s)
            ca, sa = math.cos(ang), math.sin(ang)
            hw = (_shoe_plan_halfwidth(vy, ca * (1.0 if is_left else -1.0)) + 0.0025) * cap
            air_notch = 0.0
            if 0.12 < vy < 0.36 and abs(ca) > 0.78 and abs(sa) < 0.65:
                air_notch = -0.0055 * math.sin(((vy - 0.12) / 0.24) * math.pi)
            ring.append(Vector(((hw + air_notch) * ca, y, z_m + hz * sa)))
        mid_rings.append(ring)
    loft_rings(bm_mid, mid_rings, closed_u=True, cap_ends=True)
    mid_obj = make_mesh_obj(f"{name_prefix}_Midsole", bm_mid, col, mat=mats["shoe_midsole"], smooth=True)
    add_subsurf(mid_obj, levels=1, render_levels=1)
    mid_obj.matrix_world = world_mat
    objs.append(mid_obj)

    bm_air = bmesh.new()
    bmesh.ops.create_cube(
        bm_air,
        size=1.0,
        matrix=Matrix.Translation((0.0, 0.022, 0.023)) @ Matrix.Diagonal((0.084, 0.050, 0.014, 1.0)),
    )
    air_obj = make_mesh_obj(f"{name_prefix}_AirWindow", bm_air, col, mat=mats["shoe_air"], smooth=True)
    add_bevel(air_obj, width=0.003, segments=2)
    air_obj.matrix_world = world_mat
    objs.append(air_obj)

    # 3. Watertight Closed White Mesh Upper + Snug Sock Collar Cushion
    bm_up = bmesh.new()
    nv_u, nu_u = 26, 32
    up_rings = []
    for j in range(1, nv_u - 1):
        vy = j / float(nv_u - 1)
        ring = [_shoe_last_point(vy, 2.0 * math.pi * i / float(nu_u), is_left=is_left) for i in range(nu_u)]
        up_rings.append(ring)

    b_up = [[bm_up.verts.new(p) for p in r] for r in up_rings]
    pole_heel = bm_up.verts.new(Vector((0.0, 0.085, 0.038)))
    pole_toe = bm_up.verts.new(Vector((0.0, -0.195, 0.024)))
    for j in range(len(b_up) - 1):
        r0, r1 = b_up[j], b_up[j + 1]
        for i in range(nu_u):
            i2 = (i + 1) % nu_u
            bm_up.faces.new((r0[i], r0[i2], r1[i2], r1[i]))
    for i in range(nu_u):
        i2 = (i + 1) % nu_u
        bm_up.faces.new((b_up[0][i2], b_up[0][i], pole_heel))
        bm_up.faces.new((b_up[-1][i], b_up[-1][i2], pole_toe))

    # Snug Collar Cushion hugging white sock (y_back = 0.056, never hanging past heel!)
    collar_pts = catmull_rom_chain([
        Vector((-0.034, 0.054, 0.088)),
        Vector((-0.044, 0.012, 0.084)),
        Vector((-0.032, -0.024, 0.085)),
        Vector((0.032, -0.024, 0.085)),
        Vector((0.044, 0.012, 0.084)),
        Vector((0.034, 0.054, 0.088)),
        Vector((0.000, 0.058, 0.092)),
    ], samples_per_seg=4, closed=True)
    loft_tube(bm_up, collar_pts, (0.0095, 0.0105), radial_segs=10, closed=True, cap_ends=False)
    up_obj = make_mesh_obj(f"{name_prefix}_UpperMesh", bm_up, col, mat=mats["shoe_white_mesh"], smooth=True)
    add_subsurf(up_obj, levels=1, render_levels=2)
    up_obj.matrix_world = world_mat
    objs.append(up_obj)

    # 4. Conforming Red Suede Mudguard + Heel Wrap + Seated Eyestays
    bm_red = bmesh.new()
    mg_rings = []
    for k in range(5):
        s_h = k / 4.0
        ring = []
        for i in range(44):
            ang_p = 2.0 * math.pi * i / 44.0
            vy = 0.50 - 0.48 * math.cos(ang_p)
            sa_p = math.sin(ang_p)
            cap = 1.0
            if vy > 0.90:
                cap = math.sin(((1.0 - vy) / 0.10) * math.pi * 0.5) ** 0.5
            elif vy < 0.08:
                cap = math.sin((vy / 0.08) * math.pi * 0.5) ** 0.5
            side_s = sa_p * (1.0 if is_left else -1.0)
            hw = (_shoe_plan_halfwidth(vy, side_s) + 0.0030) * cap
            x = hw * sa_p
            y = 0.084 - vy * 0.277
            rock = 0.014 * max(0.0, (vy - 0.76) / 0.24) ** 2
            z0 = 0.034 - 0.014 * smooth_step(0.15, 0.85, vy) + rock
            h_band = 0.020 + 0.034 * (1.0 - smooth_step(0.0, 0.28, vy)) + 0.012 * math.sin(vy * math.pi)
            z = z0 + s_h * h_band
            inset = 1.0 - 0.16 * s_h
            ring.append(Vector((x * inset, y * (0.992 if vy > 0.85 else 1.0), z)))
        mg_rings.append(ring)
    loft_rings(bm_red, mg_rings, closed_u=True, cap_ends=False)

    # Flush Red Eyestay Panels hugging instep slope neatly
    for side in (-1, 1):
        ey_pts = catmull_rom_chain([
            Vector((side * 0.022, -0.094, 0.056)),
            Vector((side * 0.028, -0.066, 0.072)),
            Vector((side * 0.032, -0.036, 0.086)),
            Vector((side * 0.031, -0.014, 0.093)),
        ], samples_per_seg=3)
        loft_tube(bm_red, ey_pts, (0.0085, 0.0028), radial_segs=8, cap_ends=True)

    bmesh.ops.create_cube(
        bm_red,
        size=1.0,
        matrix=Matrix.Translation((0.0, 0.068, 0.062)) @ Matrix.Diagonal((0.040, 0.012, 0.038, 1.0)),
    )

    red_obj = make_mesh_obj(f"{name_prefix}_RedLeather", bm_red, col, mat=mats["shoe_red"], smooth=True)
    add_solidify(red_obj, thickness=0.0018, offset=1.0)
    add_subsurf(red_obj, levels=1, render_levels=1)
    red_obj.matrix_world = world_mat
    objs.append(red_obj)

    # 5. Padded Tongue + Orange Woven Label
    bm_tg = bmesh.new()
    tg_spine = catmull_rom_chain([
        Vector((0.0, -0.095, 0.062)),
        Vector((0.0, -0.064, 0.078)),
        Vector((0.0, -0.034, 0.094)),
        Vector((0.0, -0.014, 0.106)),
    ], samples_per_seg=4)
    tg_rings = []
    for k, pt in enumerate(tg_spine):
        u = k / float(len(tg_spine) - 1)
        w = 0.022 + 0.006 * u
        ring = []
        for m in range(12):
            ang = 2.0 * math.pi * m / 12.0
            ring.append(pt + Vector((w * math.cos(ang), -0.004 * math.sin(ang), 0.005 * math.sin(ang))))
        tg_rings.append(ring)
    loft_rings(bm_tg, tg_rings, closed_u=True, cap_ends=True)
    tg_obj = make_mesh_obj(f"{name_prefix}_Tongue", bm_tg, col, mat=mats["shoe_white_mesh"], smooth=True)
    add_subsurf(tg_obj, levels=1, render_levels=1)
    tg_obj.matrix_world = world_mat
    objs.append(tg_obj)

    bm_tag = bmesh.new()
    tag_mat = Matrix.Translation((0.0, -0.020, 0.104)) @ Matrix.Rotation(math.radians(-42.0), 4, "X")
    bmesh.ops.create_cube(bm_tag, size=1.0, matrix=tag_mat @ Matrix.Diagonal((0.020, 0.014, 0.0032, 1.0)))
    tag_obj = make_mesh_obj(f"{name_prefix}_TongueTag", bm_tag, col, mat=mats["shoe_tag"], smooth=False)
    add_bevel(tag_obj, width=0.0008, segments=2)
    tag_obj.matrix_world = world_mat
    objs.append(tag_obj)

    # 6. Criss-Cross White Shoelaces & Compact Bow Loops
    bm_lace = bmesh.new()
    eyelets_L = [
        Vector((-0.020, -0.090, 0.062)),
        Vector((-0.022, -0.072, 0.072)),
        Vector((-0.024, -0.055, 0.080)),
        Vector((-0.025, -0.038, 0.088)),
        Vector((-0.024, -0.022, 0.095)),
    ]
    eyelets_R = [Vector((-p.x, p.y, p.z)) for p in eyelets_L]

    pairs = [(eyelets_L[0], eyelets_R[0])]
    for k in range(4):
        pairs.append((eyelets_L[k], eyelets_R[k + 1]))
        pairs.append((eyelets_R[k], eyelets_L[k + 1]))

    for idx, (pa, pb) in enumerate(pairs):
        mid = (pa + pb) * 0.5 + Vector((0.0, -0.0015, 0.0038 + (idx % 2) * 0.0016))
        pts = catmull_rom_chain([pa, mid, pb], samples_per_seg=4)
        loft_tube(bm_lace, pts, (0.0028, 0.0012), radial_segs=6, cap_ends=True)

    top_c = Vector((0.0, -0.022, 0.099))
    for s in (-1, 1):
        loop_pts = catmull_rom_chain([
            top_c,
            top_c + Vector((s * 0.010, -0.003, 0.008)),
            top_c + Vector((s * 0.015, -0.002, 0.002)),
            top_c + Vector((s * 0.008, 0.001, -0.001)),
            top_c,
        ], samples_per_seg=4)
        loft_tube(bm_lace, loop_pts, (0.0023, 0.0011), radial_segs=6, cap_ends=True)
        tip_pts = catmull_rom_chain([
            top_c,
            top_c + Vector((s * 0.007, -0.006, -0.007)),
            top_c + Vector((s * 0.012, -0.008, -0.014)),
        ], samples_per_seg=3)
        loft_tube(bm_lace, tip_pts, (0.0019, 0.0010), radial_segs=6, cap_ends=True)

    bmesh.ops.create_icosphere(bm_lace, subdivisions=2, radius=0.0045, matrix=Matrix.Translation(top_c))

    lace_obj = make_mesh_obj(f"{name_prefix}_Laces", bm_lace, col, mat=mats["shoe_laces"], smooth=True)
    lace_obj.matrix_world = world_mat
    objs.append(lace_obj)

    return objs


def build_footwear(col, mats):
    objs = []
    mat_L = Matrix.Translation((0.112, -0.042, 0.002)) @ Euler((0.0, 0.0, math.radians(-5.0))).to_matrix().to_4x4()
    objs.extend(_build_single_sneaker(col, mats, "Shoe_L", mat_L, is_left=True))

    mat_R = (
        Matrix.Translation((-0.092, 0.022, 0.068))
        @ Euler((math.radians(-26.0), math.radians(-4.0), math.radians(6.0))).to_matrix().to_4x4()
    )
    objs.extend(_build_single_sneaker(col, mats, "Shoe_R", mat_R, is_left=False))
    return objs
