import math
import bmesh
import bpy
from mathutils import Vector, Matrix
from char_utils import (
    make_mesh_obj,
    add_subsurf,
    add_bevel,
    loft_tube,
    loft_rings,
    catmull_rom_chain,
    frame_along_curve,
)


def build_backpack_and_straps(col, mats):
    objs = []

    bm_pack = bmesh.new()
    nz, nu = 16, 32
    pack_rings = []
    for j in range(nz):
        vn = j / float(nz - 1)
        z = 1.03 + vn * 0.415
        w_half = 0.142 * (0.86 + 0.14 * math.sin(vn * math.pi)) * (1.0 - 0.35 * (max(0.0, vn - 0.72) / 0.28) ** 2)
        d_front = 0.172
        d_back = d_front + 0.115 * (0.78 + 0.22 * math.sin(vn * math.pi * 0.85)) * (1.0 - 0.35 * (max(0.0, vn - 0.75) / 0.25) ** 2)
        ring = []
        for i in range(nu):
            ang = 2.0 * math.pi * i / float(nu)
            ca, sa = math.cos(ang), math.sin(ang)
            sx = math.copysign(abs(ca) ** 0.55, ca)
            sy = math.copysign(abs(sa) ** 0.55, sa)
            ring.append(Vector((w_half * sx, 0.5 * (d_front + d_back) + 0.5 * (d_back - d_front) * sy, z)))
        pack_rings.append(ring)
    loft_rings(bm_pack, pack_rings, closed_u=True, cap_ends=True)
    pack_obj = make_mesh_obj("Acc_Backpack_Main", bm_pack, col, mat=mats["backpack"], smooth=True)
    add_subsurf(pack_obj, levels=1, render_levels=2)
    objs.append(pack_obj)

    bm_pk = bmesh.new()
    bmesh.ops.create_cube(
        bm_pk,
        size=1.0,
        matrix=Matrix.Translation((0.0, 0.290, 1.165)) @ Matrix.Diagonal((0.215, 0.048, 0.21, 1.0)),
    )
    stash_obj = make_mesh_obj("Acc_Backpack_StashPocket", bm_pk, col, mat=mats["backpack"], smooth=True)
    add_bevel(stash_obj, width=0.014, segments=3)
    objs.append(stash_obj)

    bm_hd = bmesh.new()
    handle_pts = catmull_rom_chain([
        Vector((-0.055, 0.205, 1.438)),
        Vector((-0.045, 0.215, 1.474)),
        Vector((0.000, 0.220, 1.482)),
        Vector((0.045, 0.215, 1.474)),
        Vector((0.055, 0.205, 1.438)),
    ], samples_per_seg=4)
    loft_tube(bm_hd, handle_pts, (0.008, 0.011), radial_segs=8, cap_ends=True)
    objs.append(make_mesh_obj("Acc_Backpack_Handle", bm_hd, col, mat=mats["webbing"], smooth=True))

    for side in (-1, 1):
        sname = "L" if side > 0 else "R"
        strap_spine = catmull_rom_chain([
            Vector((side * 0.105, 0.192, 1.425)),
            Vector((side * 0.148, 0.102, 1.468)),
            Vector((side * 0.168, 0.010, 1.468)),
            Vector((side * 0.168, -0.095, 1.415)),
            Vector((side * 0.155, -0.145, 1.325)),
            Vector((side * 0.168, -0.132, 1.220)),
            Vector((side * 0.225, -0.010, 1.110)),
            Vector((side * 0.225, 0.168, 1.055)),   # STRICTLY OUTSIDE rear bomber wall (+Y~0.165)!!
            Vector((side * 0.142, 0.192, 1.045)),   # meets backpack bottom cleanly!
        ], samples_per_seg=6)

        frames = frame_along_curve(strap_spine)
        strap_rings = []
        n_sp = len(strap_spine)
        for k, pt in enumerate(strap_spine):
            u = k / float(n_sp - 1)
            tan, nrm, _ = frames[k]
            out_approx = Vector((pt.x * 0.85, pt.y * 0.75, max(0.0, pt.z - 1.32) * 2.5)).normalized()
            n_surf = (out_approx - tan * out_approx.dot(tan))
            if n_surf.length < 1e-4:
                n_surf = nrm
            n_surf.normalize()
            b_surf = tan.cross(n_surf).normalized()

            pad_t = 1.0 - max(0.0, (u - 0.58) / 0.42) ** 1.3
            half_w = 0.015 + 0.016 * pad_t
            half_h = 0.0045 + 0.0045 * pad_t
            ring = []
            for m in range(16):
                ang = 2.0 * math.pi * m / 16.0
                ca, sa = math.cos(ang), math.sin(ang)
                sx = math.copysign(abs(ca) ** 0.65, ca)
                sy = math.copysign(abs(sa) ** 0.75, sa)
                ring.append(pt + b_surf * (half_w * sx) + n_surf * (half_h * sy))
            strap_rings.append(ring)

        bm_st = bmesh.new()
        loft_rings(bm_st, strap_rings, closed_u=True, cap_ends=True)
        st_obj = make_mesh_obj(f"Acc_Backpack_Strap_{sname}", bm_st, col, mat=mats["backpack"], smooth=True)
        add_subsurf(st_obj, levels=1, render_levels=2)
        objs.append(st_obj)

        web_pts = strap_spine[8:32]
        bm_wb = bmesh.new()
        wb_rings = []
        w_frames = frame_along_curve(web_pts)
        for k, pt in enumerate(web_pts):
            tan, _, _ = w_frames[k]
            out_a = Vector((pt.x * 0.85, pt.y * 0.75, max(0.0, pt.z - 1.32) * 2.5)).normalized()
            n_s = (out_a - tan * out_a.dot(tan)).normalized()
            b_s = tan.cross(n_s).normalized()
            c_pt = pt + n_s * 0.0085
            ring = []
            for m in range(8):
                ang = 2.0 * math.pi * m / 8.0
                ring.append(c_pt + b_s * (0.011 * math.cos(ang)) + n_s * (0.0020 * math.sin(ang)))
            wb_rings.append(ring)
        loft_rings(bm_wb, wb_rings, closed_u=True, cap_ends=True)
        objs.append(make_mesh_obj(f"Acc_Backpack_Webbing_{sname}", bm_wb, col, mat=mats["webbing"], smooth=True))

        bk_pt = strap_spine[22]
        bk_tan, _, _ = frames[22]
        bk_n = Vector((bk_pt.x * 0.75, -0.75, 0.2)).normalized()
        bk_n = (bk_n - bk_tan * bk_n.dot(bk_tan)).normalized()
        bk_b = bk_tan.cross(bk_n).normalized()
        bk_mat = Matrix.Translation(bk_pt + bk_n * 0.009) @ Matrix((bk_b, bk_n, bk_tan)).transposed().to_4x4()
        bm_bk = bmesh.new()
        bmesh.ops.create_cube(bm_bk, size=1.0, matrix=bk_mat @ Matrix.Diagonal((0.032, 0.008, 0.022, 1.0)))
        bk_obj = make_mesh_obj(f"Acc_Backpack_Buckle_{sname}", bm_bk, col, mat=mats["buckle"], smooth=False)
        add_bevel(bk_obj, width=0.0016, segments=2)
        objs.append(bk_obj)

    # Dangling black strap end cleanly descending from under left waist pocket hem (-X)
    bm_tail = bmesh.new()
    d_pts = catmull_rom_chain([
        Vector((-0.200, -0.105, 0.860)),
        Vector((-0.215, -0.115, 0.800)),
        Vector((-0.230, -0.112, 0.740)),
    ], samples_per_seg=4)
    d_frames = frame_along_curve(d_pts)
    d_rings = []
    for k, pt in enumerate(d_pts):
        tan, _, _ = d_frames[k]
        n_s = Vector((-0.65, -0.75, 0.0)).normalized()
        b_s = tan.cross(n_s).normalized()
        ring = []
        for m in range(10):
            ang = 2.0 * math.pi * m / 10.0
            ca, sa = math.cos(ang), math.sin(ang)
            ring.append(pt + b_s * (0.011 * math.copysign(abs(ca) ** 0.5, ca)) + n_s * (0.0028 * sa))
        d_rings.append(ring)
    loft_rings(bm_tail, d_rings, closed_u=True, cap_ends=True)
    objs.append(make_mesh_obj("Acc_Backpack_DanglingTail_R", bm_tail, col, mat=mats["backpack"], smooth=True))

    return objs
