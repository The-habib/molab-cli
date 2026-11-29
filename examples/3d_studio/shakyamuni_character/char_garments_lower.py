import math
import bmesh
import bpy
from mathutils import Vector, Matrix
from char_utils import (
    make_mesh_obj,
    add_subsurf,
    add_solidify,
    add_bevel,
    loft_rings,
    catmull_rom_chain,
    frame_along_curve,
    add_topstitch_curve,
    smooth_step,
)


def _leg_axis_point(side, v_norm):
    if side > 0:
        pts = [
            Vector((0.095, 0.005, 0.960)),
            Vector((0.118, -0.015, 0.780)),
            Vector((0.125, -0.042, 0.560)),
            Vector((0.122, -0.048, 0.450)),
            Vector((0.118, -0.045, 0.300)),
            Vector((0.112, -0.042, 0.195)),
        ]
    else:
        pts = [
            Vector((-0.095, 0.008, 0.960)),
            Vector((-0.118, -0.008, 0.780)),
            Vector((-0.125, -0.025, 0.575)),
            Vector((-0.118, -0.022, 0.475)),
            Vector((-0.105, 0.002, 0.340)),
            Vector((-0.094, 0.018, 0.245)),
        ]
    chain = catmull_rom_chain(pts, samples_per_seg=6)
    idx = min(len(chain) - 1, int(v_norm * (len(chain) - 1)))
    u = v_norm * (len(chain) - 1) - idx
    if idx >= len(chain) - 1:
        return chain[-1].copy()
    return chain[idx].lerp(chain[idx + 1], u)


def build_lower_garments(col, mats):
    """Build baggy crimson streetwear cargo joggers, 3D bellows pockets, rib cuffs & white socks."""
    objs = []

    # 1. Pelvis / Crotch Shorts Bridge tucked cleanly inside thighs/kasaya (no rectangular front bump!)
    bm_pel = bmesh.new()
    pel_rings = []
    for j in range(10):
        vn = j / 9.0
        z = 0.85 + vn * 0.19  # 0.85 .. 1.04
        ring = []
        for i in range(36):
            th = -math.pi + 2.0 * math.pi * i / 36.0
            rx = 0.195 - 0.022 * smooth_step(0.0, 1.0, vn)
            ry = 0.122 - 0.012 * vn
            z_eff = z
            if vn < 0.35:
                saddle = max(0.0, 1.0 - abs(math.sin(th)) * 3.0)
                z_eff += 0.040 * saddle * (1.0 - vn / 0.35)
            ring.append(Vector((rx * math.sin(th), 0.008 - ry * math.cos(th), z_eff)))
        pel_rings.append(ring)
    loft_rings(bm_pel, pel_rings, closed_u=True, cap_ends=True)
    pel_obj = make_mesh_obj("Garment_Cargo_Pelvis", bm_pel, col, mat=mats["cargo"], smooth=True)
    add_subsurf(pel_obj, levels=1, render_levels=2)
    objs.append(pel_obj)

    # 2. Left & Right Baggy Cargo Pant Legs + Gusseted Thigh Pockets + Rib Cuffs + White Socks
    for side in (-1, 1):
        sname = "L" if side > 0 else "R"
        nv = 34
        nu = 36
        spine = [_leg_axis_point(side, j / float(nv - 1)) for j in range(nv)]
        frames = frame_along_curve(spine)
        rings = []

        for j, pt in enumerate(spine):
            vn = j / float(nv - 1)
            tan, _, _ = frames[j]
            fwd = Vector((0.0, -1.0, 0.0))
            lat = Vector((1.0, 0.0, 0.0))
            fwd = (fwd - tan * fwd.dot(tan)).normalized()
            lat = fwd.cross(tan).normalized()

            r_x = 0.114 - 0.014 * smooth_step(0.0, 0.55, vn)
            r_y = 0.110 - 0.012 * smooth_step(0.0, 0.55, vn)
            if vn > 0.72:
                s = (vn - 0.72) / 0.28
                puff = 0.020 * math.sin(s * math.pi * 0.85)
                cinch = 0.048 * (s ** 3.5)
                r_x += puff - cinch
                r_y += puff * 0.9 - cinch

            ring = []
            for i in range(nu):
                ang = 2.0 * math.pi * i / float(nu)
                ca, sa = math.cos(ang), math.sin(ang)
                diag_wave = 0.011 * math.sin(ang * 2.0 + vn * 16.0 * side) * math.sin(vn * math.pi * 0.95)
                knee_crease = 0.009 * math.sin(vn * 24.0 + ca * 2.0) * smooth_step(0.28, 0.75, vn)
                stack_fold = 0.011 * math.sin(vn * 42.0) * smooth_step(0.66, 0.94, vn) * (1.0 - smooth_step(0.94, 1.0, vn))
                drape = (diag_wave + knee_crease + stack_fold)
                pos = pt + lat * ((r_x + drape) * ca) + fwd * ((r_y + drape * 0.9) * sa)
                if vn > 0.86:
                    s = (vn - 0.86) / 0.14
                    pos.z -= 0.014 * math.sin(s * math.pi)
                ring.append(pos)
            rings.append(ring)

        bm_leg = bmesh.new()
        loft_rings(bm_leg, rings, closed_u=True, cap_ends=False)
        leg_obj = make_mesh_obj(f"Garment_Cargo_Leg_{sname}", bm_leg, col, mat=mats["cargo"], smooth=True)
        add_solidify(leg_obj, thickness=0.0038, offset=0.0)
        add_subsurf(leg_obj, levels=1, render_levels=2)
        objs.append(leg_obj)

        # 3D Gusseted Bellows Outer-Thigh Cargo Pocket + Overhanging Flap
        p_top = _leg_axis_point(side, 0.30)
        p_bot = _leg_axis_point(side, 0.56)
        p_mid = (p_top + p_bot) * 0.5
        pocket_dir = (p_bot - p_top).normalized()
        out_vec = Vector((side * 0.94, -0.34, 0.0)).normalized()
        fwd_vec = pocket_dir.cross(out_vec).normalized()
        pock_mat = Matrix.Translation(p_mid + out_vec * 0.102) @ Matrix((out_vec, fwd_vec, -pocket_dir)).transposed().to_4x4()

        bm_pk = bmesh.new()
        pw, ph, pd = 0.034, 0.118, 0.215
        verts_f, verts_b = [], []
        for iz in range(5):
            vz = (iz / 4.0) - 0.5
            row_f, row_b = [], []
            for iy in range(5):
                vy = (iy / 4.0) - 0.5
                pleat_d = -0.008 if iy == 2 else 0.0
                flare_d = 0.007 * (0.5 - vz)
                d_out = pw * 0.5 + flare_d + pleat_d
                row_f.append(bm_pk.verts.new(pock_mat @ Vector((d_out, vy * ph, vz * pd))))
                row_b.append(bm_pk.verts.new(pock_mat @ Vector((-pw * 0.55, vy * ph * 0.92, vz * pd))))
            verts_f.append(row_f)
            verts_b.append(row_b)
        for iz in range(4):
            for iy in range(4):
                bm_pk.faces.new((verts_f[iz][iy], verts_f[iz][iy + 1], verts_f[iz + 1][iy + 1], verts_f[iz + 1][iy]))
                bm_pk.faces.new((verts_b[iz][iy], verts_b[iz + 1][iy], verts_b[iz + 1][iy + 1], verts_b[iz][iy + 1]))
        for iz in range(4):
            bm_pk.faces.new((verts_b[iz][0], verts_f[iz][0], verts_f[iz + 1][0], verts_b[iz + 1][0]))
            bm_pk.faces.new((verts_f[iz][-1], verts_b[iz][-1], verts_b[iz + 1][-1], verts_f[iz + 1][-1]))
        for iy in range(4):
            bm_pk.faces.new((verts_b[0][iy], verts_b[0][iy + 1], verts_f[0][iy + 1], verts_f[0][iy]))
            bm_pk.faces.new((verts_f[-1][iy], verts_f[-1][iy + 1], verts_b[-1][iy + 1], verts_b[-1][iy]))

        pk_obj = make_mesh_obj(f"Garment_Cargo_Pocket_{sname}", bm_pk, col, mat=mats["cargo"], smooth=True)
        add_bevel(pk_obj, width=0.0035, segments=2)
        add_subsurf(pk_obj, levels=1, render_levels=2)
        objs.append(pk_obj)

        bm_fl = bmesh.new()
        flap_mat = pock_mat @ Matrix.Translation((0.008, 0.0, pd * 0.42)) @ Matrix.Rotation(math.radians(-6.0), 4, "Y")
        bmesh.ops.create_cube(bm_fl, size=1.0, matrix=flap_mat @ Matrix.Diagonal((0.042, ph * 1.06, 0.052, 1.0)))
        fl_obj = make_mesh_obj(f"Garment_Cargo_PocketFlap_{sname}", bm_fl, col, mat=mats["cargo"], smooth=True)
        add_bevel(fl_obj, width=0.005, segments=3)
        add_subsurf(fl_obj, levels=1, render_levels=1)
        objs.append(fl_obj)

        flap_st = [
            flap_mat @ Vector((0.022, -ph * 0.48, -0.019)),
            flap_mat @ Vector((0.022, 0.0, -0.021)),
            flap_mat @ Vector((0.022, ph * 0.48, -0.019)),
        ]
        objs.append(add_topstitch_curve(f"Garment_Cargo_FlapStitch_{sname}", flap_st, col, mats["stitch"], radius=0.00070))

        # 3. Rib-Knit Ankle Cuff
        cuff_top = spine[-1] + Vector((0.0, 0.0, 0.006))
        cuff_bot = Vector((0.112, -0.042, 0.148)) if side > 0 else Vector((-0.092, 0.020, 0.195))
        cuff_dir = (cuff_bot - cuff_top).normalized()
        c_fwd = (Vector((0, -1, 0)) - cuff_dir * cuff_dir.y).normalized()
        c_lat = c_fwd.cross(cuff_dir).normalized()

        bm_cf = bmesh.new()
        cf_rings = []
        nu_rib = 64
        for j in range(6):
            s_c = j / 5.0
            c_pt = cuff_top.lerp(cuff_bot, s_c)
            rc = 0.059 - 0.005 * math.sin(s_c * math.pi)
            ring = []
            for i in range(nu_rib):
                ang = 2.0 * math.pi * i / float(nu_rib)
                rib = 0.0018 * math.cos(ang * 32.0) * math.sin(s_c * math.pi)
                r = rc + rib
                ring.append(c_pt + c_lat * (r * math.cos(ang)) + c_fwd * (r * math.sin(ang)))
            cf_rings.append(ring)
        loft_rings(bm_cf, cf_rings, closed_u=True, cap_ends=False)
        cf_obj = make_mesh_obj(f"Garment_Cargo_Cuff_{sname}", bm_cf, col, mat=mats["knit_cuff"], smooth=True)
        add_solidify(cf_obj, thickness=0.0032, offset=0.0)
        objs.append(cf_obj)

        # 4. Crisp White Ribbed Crew Sock seated cleanly inside Sneaker Collar!
        sock_top = cuff_top.lerp(cuff_bot, 0.72)
        sock_bot = Vector((0.112, -0.042, 0.068)) if side > 0 else Vector((-0.092, 0.022, 0.112))
        bm_sk = bmesh.new()
        sk_rings = []
        for j in range(8):
            s_k = j / 7.0
            s_pt = sock_top.lerp(sock_bot, s_k)
            rs = 0.049 + 0.002 * s_k
            ring = []
            for i in range(48):
                ang = 2.0 * math.pi * i / 48.0
                rib = 0.0012 * math.cos(ang * 24.0)
                r = rs + rib
                ring.append(s_pt + c_lat * (r * math.cos(ang)) + c_fwd * (r * math.sin(ang)))
            sk_rings.append(ring)
        loft_rings(bm_sk, sk_rings, closed_u=True, cap_ends=True)
        objs.append(make_mesh_obj(f"Garment_Sock_{sname}", bm_sk, col, mat=mats["sock"], smooth=True))

    return objs
