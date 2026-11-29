import math
import bmesh
import bpy
from mathutils import Vector, Matrix
from char_utils import (
    make_mesh_obj,
    add_subsurf,
    add_solidify,
    add_bevel,
    loft_tube,
    loft_rings,
    catmull_rom_chain,
    frame_along_curve,
    add_topstitch_curve,
    smooth_step,
)
from char_proportions import torso_surface_point


def _pinch_wave(phase):
    """Realistic fabric fold profile: tight sharp shadow troughs separated by broad taut cloth planes."""
    s = math.sin(phase)
    return math.copysign(abs(s) ** 0.55, s)


def _build_hoodie(col, mats):
    objs = []

    bm_body = bmesh.new()
    nz, nu = 22, 48
    rings = []
    for j in range(nz):
        vn = j / float(nz - 1)
        z = 0.94 + vn * 0.49
        ring = []
        for i in range(nu):
            th = -math.pi + 2.0 * math.pi * i / float(nu)
            p = torso_surface_point(z, th, rx_extra=0.007, ry_extra=0.007)
            ripple = 0.0025 * _pinch_wave(th * 4.5 + vn * 5.0) * (1.0 - vn)
            p.y -= ripple * math.cos(th)
            ring.append(p)
        rings.append(ring)
    loft_rings(bm_body, rings, closed_u=True, cap_ends=False)
    hoodie_body = make_mesh_obj("Garment_Hoodie_Body", bm_body, col, mat=mats["hoodie"], smooth=True)
    add_solidify(hoodie_body, thickness=0.0032, offset=1.0)
    add_subsurf(hoodie_body, levels=1, render_levels=2)
    objs.append(hoodie_body)

    bm_hood = bmesh.new()
    nu_h, nv_h = 56, 20
    hood_rings = []
    for j in range(nv_h):
        vn = j / float(nv_h - 1)
        ring = []
        for i in range(nu_h):
            th = -math.pi + 2.0 * math.pi * i / float(nu_h)
            ct = math.cos(th)
            st = math.sin(th)
            front_drop = smooth_step(-0.25, 1.0, ct)
            side_swell = math.sin(abs(st) * math.pi * 0.85) ** 1.1

            r_inner = 0.064 + 0.008 * (1.0 - front_drop)
            r_outer = 0.118 + 0.036 * side_swell - 0.026 * front_drop

            if vn <= 0.45:
                s = vn / 0.45
                r = r_inner + (r_outer - r_inner) * (s ** 0.78)
                arc = math.sin(s * math.pi)
                z_base = 1.434 + 0.044 * (1.0 - front_drop) + 0.015 * side_swell
                z = z_base + 0.024 * arc - 0.020 * s * (1.0 - 0.3 * (1.0 - front_drop))
            else:
                s = (vn - 0.45) / 0.55
                r = r_outer + 0.014 * math.sin(s * math.pi * 0.7) - 0.022 * (s ** 1.4)
                z_rim = (1.434 + 0.044 * (1.0 - front_drop) + 0.015 * side_swell) - 0.020 * (1.0 - 0.3 * (1.0 - front_drop))
                z = z_rim - 0.052 * (s ** 1.1)

            fold = 0.005 * _pinch_wave(th * 6.0 + vn * 4.5) * math.sin(vn * math.pi)
            r_eff = r + fold
            y_shift = 0.014 * (1.0 - front_drop)
            x = r_eff * st * (1.05 if abs(st) > 0.3 else 1.0)
            y = 0.008 + y_shift - r_eff * 0.85 * ct
            if ct > 0.72:
                v_tuck = ((ct - 0.72) / 0.28) ** 2
                z -= 0.018 * v_tuck
                y += 0.012 * v_tuck
            ring.append(Vector((x, y, z)))
        hood_rings.append(ring)

    loft_rings(bm_hood, hood_rings, closed_u=True, cap_ends=False)
    hood_obj = make_mesh_obj("Garment_Hoodie_Cowl", bm_hood, col, mat=mats["hoodie"], smooth=True)
    add_solidify(hood_obj, thickness=0.0040, offset=0.0)
    add_subsurf(hood_obj, levels=1, render_levels=2)
    objs.append(hood_obj)

    rim_pts = hood_rings[8]
    objs.append(add_topstitch_curve("Garment_Hoodie_CowlStitch", rim_pts[::2], col, mats["stitch"], radius=0.00065, closed=True))
    return objs


def _build_kasaya_robe(col, mats):
    objs = []

    bm_wrap = bmesh.new()
    nu, nv = 64, 34
    rings = []
    for j in range(nv):
        vn = j / float(nv - 1)
        ring = []
        for i in range(nu):
            th = -math.pi + 2.0 * math.pi * i / float(nu)
            ct = math.cos(th)
            st = math.sin(th)

            z_top = 1.320 + 0.105 * smooth_step(-0.15, 0.85, st) - 0.120 * smooth_step(-0.85, -0.15, -st)
            if ct < 0.0:
                z_top = z_top * (1.0 + 0.03 * (-ct))

            z_bot = 0.78 - 0.12 * st + 0.040 * math.cos(th * 2.0)
            if ct < 0.0:
                z_bot = max(z_bot, 0.84 - 0.05 * st)
            z = z_top + (z_bot - z_top) * vn

            skirt_flare = 0.0
            if z < 1.05:
                t_sk = (1.05 - z) / 0.42
                skirt_flare = 0.038 * (t_sk ** 1.15)
            rx_ex = 0.015 + 0.008 * (1.0 - vn) + skirt_flare
            ry_ex = 0.015 + 0.009 * math.sin(vn * math.pi * 0.75) + skirt_flare * 0.85

            p = torso_surface_point(max(0.88, z), th, rx_extra=rx_ex, ry_extra=ry_ex)
            p.z = z

            if ct > -0.3:
                diag = st * 4.2 + vn * 6.5
                pleat_env = (math.sin(vn * math.pi) ** 0.7) * smooth_step(-0.3, 0.4, ct)
                disp = (
                    0.0110 * _pinch_wave(diag * 2.1)
                    + 0.0045 * math.sin(diag * 4.7 + 0.8)
                ) * pleat_env
                if vn < 0.10:
                    disp += 0.0065 * math.sin((vn / 0.10) * math.pi)
                out_dir = Vector((st, -ct, 0.0)).normalized()
                p += out_dir * disp
            ring.append(p)
        rings.append(ring)

    loft_rings(bm_wrap, rings, closed_u=True, cap_ends=False)
    wrap_obj = make_mesh_obj("Garment_Kasaya_Wrap", bm_wrap, col, mat=mats["kasaya"], smooth=True)
    add_solidify(wrap_obj, thickness=0.0035, offset=0.0)
    add_subsurf(wrap_obj, levels=1, render_levels=2)
    objs.append(wrap_obj)

    # Wide flat pleated shoulder sash band + seam transition into flying sash
    bm_sh = bmesh.new()
    sh_spine = catmull_rom_chain([
        Vector((0.088, 0.118, 1.335)),
        Vector((0.102, 0.055, 1.438)),
        Vector((0.100, -0.025, 1.454)),
        Vector((0.095, -0.100, 1.402)),
        Vector((0.084, -0.145, 1.325)),
        Vector((0.088, -0.162, 1.255)),
    ], samples_per_seg=4)
    sh_grid = []
    for k, pt in enumerate(sh_spine):
        u = k / float(len(sh_spine) - 1)
        tan = (sh_spine[min(len(sh_spine) - 1, k + 1)] - sh_spine[max(0, k - 1)]).normalized()
        out_n = Vector((0.35, -0.75 * (1.0 - 2.0 * (u < 0.2)), 0.55)).normalized()
        n_v = (out_n - tan * out_n.dot(tan)).normalized()
        b_v = tan.cross(n_v).normalized()
        half_w = 0.042 + 0.010 * math.sin(u * math.pi)
        row = []
        for iw in range(14):
            s = iw / 13.0 * 2.0 - 1.0
            pleat = 0.0035 * math.cos(s * math.pi * 3.0)
            row.append(pt + b_v * (half_w * s) + n_v * pleat)
        sh_grid.append(row)
    loft_rings(bm_sh, sh_grid, closed_u=False, cap_ends=False)
    sh_obj = make_mesh_obj("Garment_Kasaya_ShoulderFold", bm_sh, col, mat=mats["kasaya"], smooth=True)
    add_solidify(sh_obj, thickness=0.0032, offset=0.0)
    add_subsurf(sh_obj, levels=1, render_levels=2)
    objs.append(sh_obj)

    # Flying sash routed strictly IN FRONT OF bomber opening & left pocket/cuff (Y ~ -0.180..-0.165)!
    bm_tail = bmesh.new()
    tail_spine = catmull_rom_chain([
        Vector((0.086, -0.148, 1.310)),
        Vector((0.120, -0.168, 1.185)),
        Vector((0.172, -0.184, 1.050)),
        Vector((0.242, -0.185, 0.915)),
        Vector((0.315, -0.168, 0.805)),
        Vector((0.368, -0.145, 0.728)),
    ], samples_per_seg=5)
    nt = len(tail_spine)
    nw = 16
    tail_grid = []
    for k, pt in enumerate(tail_spine):
        u = k / float(nt - 1)
        half_w = 0.036 + 0.046 * (u ** 0.85)
        tan = (tail_spine[min(nt - 1, k + 1)] - tail_spine[max(0, k - 1)]).normalized()
        norm = Vector((0.32 * u, -0.94, 0.15 * u)).normalized()
        across = tan.cross(norm).normalized()
        row = []
        for iw in range(nw):
            s = iw / float(nw - 1) * 2.0 - 1.0
            drape_z = 0.0065 * _pinch_wave(s * math.pi * 2.5) * math.sin(u * math.pi * 0.9)
            border_curl = 0.0045 * (s * s) * u
            row.append(pt + across * (half_w * s) + norm * (drape_z + border_curl))
        tail_grid.append(row)

    loft_rings(bm_tail, tail_grid, closed_u=False, cap_ends=False)
    tail_obj = make_mesh_obj("Garment_Kasaya_FlyingSash", bm_tail, col, mat=mats["kasaya"], smooth=True)
    add_solidify(tail_obj, thickness=0.0034, offset=0.0)
    add_subsurf(tail_obj, levels=1, render_levels=2)
    objs.append(tail_obj)

    right_border = [row[-1] + Vector((0.0, -0.001, 0.0)) for row in tail_grid[::2]]
    objs.append(add_topstitch_curve("Garment_Kasaya_SashStitch", right_border, col, mats["stitch"], radius=0.00060))
    return objs


def _build_jacket_sleeves_and_body(col, mats):
    objs = []

    bm_j = bmesh.new()
    nz, nu = 32, 46
    rings_j = []
    for j in range(nz):
        vn = j / float(nz - 1)
        z = 0.72 + vn * (1.445 - 0.72)
        gap_half = math.radians(24.0 + 32.0 * (1.0 - vn) ** 0.85)
        ring = []
        for i in range(nu):
            s = i / float(nu - 1)
            th = gap_half + s * (2.0 * math.pi - 2.0 * gap_half)
            ct = math.cos(th)
            st = math.sin(th)

            flare = 0.052 * ((1.0 - vn) ** 1.25)
            if ct < 0.0 and vn < 0.45:
                flare += 0.022 * (1.0 - vn / 0.45) * (-ct)
            rx_ex = 0.036 + flare
            ry_ex = 0.038 + flare * 0.85

            p = torso_surface_point(max(0.88, z), th, rx_extra=rx_ex, ry_extra=ry_ex)
            p.z = z

            if vn > 0.78:
                t_sh = (vn - 0.78) / 0.22
                p.z -= 0.015 * (abs(st) ** 1.5) * t_sh

            baffle = (
                0.0065 * _pinch_wave(vn * 15.0 + abs(st) * 3.0)
                + 0.0040 * math.sin(th * 7.0 + vn * 5.0)
            ) * math.sin(vn * math.pi * 0.92)
            edge_dist = min(s, 1.0 - s)
            if edge_dist < 0.08:
                baffle += 0.006 * math.sin((edge_dist / 0.08) * math.pi)
            out_dir = Vector((st, -ct, 0.0)).normalized()
            p += out_dir * baffle
            ring.append(p)
        rings_j.append(ring)

    loft_rings(bm_j, rings_j, closed_u=False, cap_ends=False)
    j_obj = make_mesh_obj("Garment_Jacket_Body", bm_j, col, mat=mats["bomber"], smooth=True)
    add_solidify(j_obj, thickness=0.0055, offset=0.0)
    add_subsurf(j_obj, levels=1, render_levels=2)
    objs.append(j_obj)

    bm_col = bmesh.new()
    col_rings = []
    for k in range(6):
        s_k = k / 5.0
        z_c = 1.415 + s_k * 0.048
        ring = []
        for i in range(36):
            s = i / 35.0
            th = math.radians(34.0) + s * (2.0 * math.pi - math.radians(68.0))
            ct, st = math.cos(th), math.sin(th)
            rad_x = 0.138 + 0.010 * math.sin(s_k * math.pi)
            rad_y = 0.118 + 0.008 * math.sin(s_k * math.pi)
            ring.append(Vector((rad_x * st, 0.025 - rad_y * ct, z_c)))
        col_rings.append(ring)
    loft_rings(bm_col, col_rings, closed_u=False, cap_ends=False)
    col_obj = make_mesh_obj("Garment_Jacket_Collar", bm_col, col, mat=mats["bomber"], smooth=True)
    add_solidify(col_obj, thickness=0.0055, offset=0.0)
    add_subsurf(col_obj, levels=1, render_levels=1)
    objs.append(col_obj)

    for side_idx, edge_label in ((0, "L"), (-1, "R")):
        edge_pts = [ring[side_idx] for ring in rings_j]
        t_pts = [pt + Vector((-math.copysign(0.003, pt.x), -0.0025, 0.0)) for pt in edge_pts]
        smooth_edge = catmull_rom_chain(t_pts, samples_per_seg=3)
        frames = frame_along_curve(smooth_edge)

        bm_z = bmesh.new()
        n_teeth = 88
        for it in range(n_teeth):
            idx = int(it / float(n_teeth - 1) * (len(smooth_edge) - 1))
            pt = smooth_edge[idx]
            tan, nrm, binrm = frames[idx]
            mat_t = Matrix.Translation(pt) @ Matrix((nrm, binrm, tan)).transposed().to_4x4()
            bmesh.ops.create_cube(bm_z, size=1.0, matrix=mat_t @ Matrix.Diagonal((0.0028, 0.0032, 0.0030, 1.0)))
        s_pt = smooth_edge[3]
        s_tan, s_nrm, s_bin = frames[3]
        mat_pull = Matrix.Translation(s_pt + Vector((0, -0.003, -0.009))) @ Matrix((s_nrm, s_bin, s_tan)).transposed().to_4x4()
        bmesh.ops.create_cube(bm_z, size=1.0, matrix=mat_pull @ Matrix.Diagonal((0.006, 0.004, 0.015, 1.0)))
        zip_obj = make_mesh_obj(f"Garment_Jacket_Zipper_{edge_label}", bm_z, col, mat=mats["zipper_metal"], smooth=False)
        add_bevel(zip_obj, width=0.0004, segments=1)
        objs.append(zip_obj)

        stitch_pts = [p + Vector((math.copysign(0.012, p.x), -0.003, 0.0)) for p in edge_pts[::2]]
        objs.append(add_topstitch_curve(f"Garment_Jacket_PlacketStitch_{edge_label}", stitch_pts, col, mats["stitch"], radius=0.00065))

    # Tailored Streetwear Sleeves with pinched creases tucking smoothly BEHIND pocket/sash plane!
    for side in (-1, 1):
        sname = "L" if side > 0 else "R"
        arm_raw = [
            Vector((side * 0.165, 0.012, 1.402)),
            Vector((side * 0.215, 0.008, 1.325)),
            Vector((side * 0.242, 0.012, 1.225)),
            Vector((side * 0.246, 0.016, 1.120)),
            Vector((side * 0.228, -0.036, 1.010)),
            Vector((side * 0.195, -0.088, 0.925)),
            Vector((side * 0.172, -0.105, 0.880)),  # safely inside jacket pocket behind sash (-0.185)!
        ]
        arm_pts = catmull_rom_chain(arm_raw, samples_per_seg=6)
        arm_frames = frame_along_curve(arm_pts)
        na = len(arm_pts)
        nu_s = 28
        sleeve_rings = []

        for k, pt in enumerate(arm_pts):
            u = k / float(na - 1)
            _, n_v, b_v = arm_frames[k]
            r_base = 0.066 + 0.013 * math.sin(u * math.pi * 0.80) - 0.028 * (u ** 2.6)
            # Crisp pinched nylon crease ridges (replacing puffy Michelin tubes!)
            crease = (
                0.0068 * _pinch_wave(u * 24.0 + 0.4) * smooth_step(0.22, 0.50, u) * (1.0 - smooth_step(0.84, 1.0, u))
                + 0.0045 * _pinch_wave(u * 40.0 + 1.3) * smooth_step(0.45, 0.85, u)
            )
            ring = []
            for m in range(nu_s):
                ang = 2.0 * math.pi * m / float(nu_s)
                ca, sa = math.cos(ang), math.sin(ang)
                circ_fold = 0.0038 * math.cos(ang * 3.0 + u * 11.0) * math.sin(u * math.pi)
                r = r_base + crease * (0.65 + 0.35 * ca) + circ_fold
                ring.append(pt + n_v * (r * ca) + b_v * (r * 0.94 * sa))
            sleeve_rings.append(ring)

        bm_sl = bmesh.new()
        loft_rings(bm_sl, sleeve_rings, closed_u=True, cap_ends=True)
        sl_obj = make_mesh_obj(f"Garment_Jacket_Sleeve_{sname}", bm_sl, col, mat=mats["bomber"], smooth=True)
        add_solidify(sl_obj, thickness=0.0046, offset=0.0)
        add_subsurf(sl_obj, levels=1, render_levels=2)
        objs.append(sl_obj)

        welt_pts = catmull_rom_chain([
            Vector((side * 0.155, -0.132, 0.935)),
            Vector((side * 0.180, -0.122, 0.892)),
            Vector((side * 0.202, -0.105, 0.852)),
        ], samples_per_seg=4)
        bm_wk = bmesh.new()
        loft_tube(bm_wk, welt_pts, (0.0075, 0.011), radial_segs=10, cap_ends=True)
        welt_obj = make_mesh_obj(f"Garment_Jacket_PocketWelt_{sname}", bm_wk, col, mat=mats["bomber"], smooth=True)
        add_subsurf(welt_obj, levels=1, render_levels=1)
        objs.append(welt_obj)

    pock_center = Vector((0.302, -0.006, 1.240))
    pock_mat = Matrix.Translation(pock_center) @ Matrix.Rotation(math.radians(-4.0), 4, "Y") @ Matrix.Rotation(math.radians(8.0), 4, "Z")
    bm_pk = bmesh.new()
    bmesh.ops.create_cube(bm_pk, size=1.0, matrix=pock_mat @ Matrix.Diagonal((0.020, 0.054, 0.105, 1.0)))
    pk_obj = make_mesh_obj("Garment_Bomber_SleevePocket", bm_pk, col, mat=mats["bomber"], smooth=True)
    add_bevel(pk_obj, width=0.004, segments=3)
    add_subsurf(pk_obj, levels=1, render_levels=1)
    objs.append(pk_obj)

    bm_sz = bmesh.new()
    for iz in range(24):
        z_off = -0.042 + (iz / 23.0) * 0.084
        t_pos = pock_mat @ Vector((0.0105, -0.012, z_off))
        bmesh.ops.create_cube(bm_sz, size=1.0, matrix=Matrix.Translation(t_pos) @ Matrix.Diagonal((0.0024, 0.0040, 0.0020, 1.0)))
    pull_p = pock_mat @ Vector((0.0125, -0.013, 0.026))
    bmesh.ops.create_cube(bm_sz, size=1.0, matrix=Matrix.Translation(pull_p) @ Matrix.Diagonal((0.0038, 0.0065, 0.009, 1.0)))
    pull_tab = pock_mat @ Vector((0.0155, -0.015, 0.010))
    bmesh.ops.create_cube(
        bm_sz,
        size=1.0,
        matrix=Matrix.Translation(pull_tab) @ Matrix.Rotation(math.radians(15.0), 4, "X") @ Matrix.Diagonal((0.0022, 0.007, 0.020, 1.0)),
    )
    sz_obj = make_mesh_obj("Garment_Bomber_SleeveZip", bm_sz, col, mat=mats["zipper_silver"], smooth=True)
    add_bevel(sz_obj, width=0.0005, segments=1)
    objs.append(sz_obj)

    return objs


def build_upper_garments(col, mats):
    objs = []
    objs.extend(_build_hoodie(col, mats))
    objs.extend(_build_kasaya_robe(col, mats))
    objs.extend(_build_jacket_sleeves_and_body(col, mats))
    return objs
