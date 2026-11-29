import math
import bmesh
import bpy
from mathutils import Vector, Matrix
from char_utils import (
    make_mesh_obj,
    add_subsurf,
    loft_tube,
    loft_rings,
    catmull_rom_chain,
    smooth_step,
    gauss2d,
)


def _head_sample(v_norm, theta):
    """Smooth C^2 continuous head + neck surface; cranium slightly recessed under hairline for clean hair seat."""
    ct = math.cos(theta)
    st = math.sin(theta)

    if v_norm <= 0.74:
        z_base = 1.425 + (0.281 / 0.74) * v_norm
        if ct < 0.2 and v_norm < 0.42:
            z_base += 0.010 * (1.0 - smooth_step(0.0, 0.42, v_norm)) * (0.2 - ct)
    else:
        t = (v_norm - 0.74) / 0.26
        ang = t * (math.pi * 0.5)
        z_base = 1.706 + 0.064 * math.sin(ang)  # keeps skin cranium ~6mm under outer hair cap!

    clav = 1.0 - smooth_step(0.0, 0.14, v_norm)
    z_base -= 0.012 * clav * (abs(st) ** 1.6)

    neck_to_head = smooth_step(0.24, 0.46, v_norm)
    cranium_close = 1.0 if v_norm <= 0.74 else math.cos(((v_norm - 0.74) / 0.26) * math.pi * 0.5)
    rx_neck = 0.052 + 0.036 * clav
    rx_head = 0.056 + 0.015 * smooth_step(0.32, 0.62, v_norm)
    rx = max(0.001, (rx_neck * (1.0 - neck_to_head) + rx_head * neck_to_head) * cranium_close)

    chin_ramp = smooth_step(0.21, 0.36, v_norm)
    ry_f_base = 0.050 + 0.014 * clav + 0.025 * chin_ramp
    # Slightly taper forehead above hairline so snail curls sit strictly OUTSIDE cranium!
    hair_recess = smooth_step(0.70, 0.85, v_norm)
    ry_f = max(0.001, (ry_f_base + 0.003 * smooth_step(0.45, 0.70, v_norm) - 0.008 * hair_recess) * cranium_close)
    occiput_ramp = smooth_step(0.24, 0.66, v_norm)
    ry_b = max(0.001, (0.054 + 0.010 * clav + 0.032 * occiput_ramp - 0.007 * hair_recess) * cranium_close)

    yc = 0.010 - 0.004 * smooth_step(0.20, 0.55, v_norm) + 0.006 * smooth_step(0.74, 1.0, v_norm)

    chin_narrow = smooth_step(0.25, 0.36, v_norm) * (1.0 - smooth_step(0.36, 0.55, v_norm))
    if ct > 0.35:
        rx -= 0.012 * chin_narrow * ((ct - 0.35) / 0.65)

    ry = ry_f if ct >= 0.0 else ry_b
    x = rx * st
    y = yc - ry * ct
    z = z_base

    if ct > -0.25 and 1.44 < z < 1.71:
        if z < 1.545:
            t_n = (1.545 - z) / 0.115
            scm_x = 0.042 - 0.024 * t_n
            scm = gauss2d(abs(x), z, scm_x, z, 0.010, 0.055)
            pit = gauss2d(x, z, 0.0, 1.472, 0.012, 0.015)
            y -= 0.0032 * scm
            y += 0.0045 * pit

        if 1.525 < z < 1.560 and ct > 0.15:
            submental = gauss2d(x, z, 0.0, 1.538, 0.034, 0.010)
            y += 0.0045 * submental * (1.0 - ct * 0.4)
        chin_bump = gauss2d(x, z, 0.0, 1.556, 0.020, 0.011)
        labio_dip = gauss2d(x, z, 0.0, 1.570, 0.016, 0.005)
        y -= 0.0055 * chin_bump
        y += 0.0028 * labio_dip

        gonial = gauss2d(abs(x), z, 0.056, 1.580, 0.014, 0.016) * (1.0 - ct * 0.45)
        if abs(x) > 0.012:
            x += math.copysign(0.0040 * gonial, x)

        malars = gauss2d(abs(x), z, 0.044, 1.622, 0.017, 0.014)
        sub_cheek = gauss2d(abs(x), z, 0.042, 1.594, 0.015, 0.014)
        y -= 0.0052 * malars
        y += 0.0025 * sub_cheek

        mouth_pad = gauss2d(x, z, 0.0, 1.583, 0.024, 0.011)
        philtrum = gauss2d(x, z, 0.0, 1.596, 0.0038, 0.008)
        y -= 0.0045 * mouth_pad
        y += 0.0028 * philtrum

        # Sharper defined nose bridge, rounded tip, alar wings & darker nostril apertures
        bridge_mask = smooth_step(1.604, 1.614, z) * (1.0 - smooth_step(1.648, 1.662, z))
        nose_ridge = math.exp(-0.5 * (x / (0.0058 + 0.0022 * smooth_step(1.615, 1.645, z))) ** 2)
        nose_proj = 0.0220 * nose_ridge * bridge_mask
        tip_ball = gauss2d(x, z, 0.0, 1.613, 0.0076, 0.0076)
        alar = gauss2d(abs(x), z, 0.0112, 1.608, 0.0046, 0.0052)
        nostril_pit = gauss2d(abs(x), z, 0.0066, 1.603, 0.0030, 0.0032)
        y -= (nose_proj + 0.0085 * tip_ball + 0.0055 * alar)
        z -= 0.0018 * tip_ball
        z += 0.0032 * nostril_pit
        y += 0.0055 * nostril_pit

        socket = gauss2d(abs(x), z, 0.0275, 1.646, 0.0150, 0.0105)
        brow = gauss2d(abs(x), z, 0.026, 1.666, 0.022, 0.0075)
        glabella = gauss2d(x, z, 0.0, 1.664, 0.010, 0.007)
        y += 0.0070 * socket
        y -= 0.0052 * brow
        y -= 0.0030 * glabella

    return Vector((x, y, z))


def _build_head_and_neck(col, mats):
    bm = bmesh.new()
    nv = 60
    nu = 64
    rings = []
    for j in range(nv - 1):
        vn = j / float(nv - 1)
        ring = []
        for i in range(nu):
            th = -math.pi + 2.0 * math.pi * i / float(nu)
            ring.append(_head_sample(vn, th))
        rings.append(ring)

    b_rings = [[bm.verts.new(p) for p in r] for r in rings]
    pole = bm.verts.new(Vector((0.0, 0.012, 1.770)))

    for j in range(nv - 2):
        r0 = b_rings[j]
        r1 = b_rings[j + 1]
        for i in range(nu):
            i2 = (i + 1) % nu
            bm.faces.new((r0[i], r0[i2], r1[i2], r1[i]))
    top_r = b_rings[-1]
    for i in range(nu):
        i2 = (i + 1) % nu
        bm.faces.new((top_r[i], top_r[i2], pole))

    head_obj = make_mesh_obj("Char_Head_Neck", bm, col, mat=mats["skin"], smooth=True)
    add_subsurf(head_obj, levels=1, render_levels=2)
    return head_obj


def _build_eyes_and_brows(col, mats):
    objs = []
    for side in (-1, 1):
        sname = "L" if side > 0 else "R"
        cx = side * 0.0275
        cz = 1.645
        cy = -0.071

        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=0.0125)
        for v in bm.verts:
            v.co.x = cx + v.co.x * 1.12
            v.co.y = cy + v.co.y * 0.42
            v.co.z = cz + v.co.z * 0.54
        objs.append(make_mesh_obj(f"Face_Eyelid_{sname}", bm, col, mat=mats["skin"], smooth=True))

        pts_raw = []
        n_pts = 11
        for k in range(n_pts):
            t = k / float(n_pts - 1) - 0.5
            px = cx + t * 0.0255
            pz = cz - 0.0018 * math.cos(t * math.pi) - 0.0005 * side * t
            dx = px - cx
            py = cy - 0.0058 * math.sqrt(max(0.05, 1.0 - (dx / 0.0155) ** 2))
            pts_raw.append(Vector((px, py, pz)))
        pts_lash = catmull_rom_chain(pts_raw, samples_per_seg=3)
        radii_lash = [0.00055 + 0.00065 * math.sin(math.pi * i / (len(pts_lash) - 1)) for i in range(len(pts_lash))]
        bm_l = bmesh.new()
        loft_tube(bm_l, pts_lash, radii_lash, radial_segs=8, cap_ends=True)
        objs.append(make_mesh_obj(f"Face_LashLine_{sname}", bm_l, col, mat=mats["lash_brow"], smooth=True))

        brow_raw = [
            Vector((side * 0.010, -0.0825, 1.662)),
            Vector((side * 0.022, -0.0805, 1.665)),
            Vector((side * 0.035, -0.0748, 1.6655)),
            Vector((side * 0.047, -0.0645, 1.661)),
        ]
        brow_pts = catmull_rom_chain(brow_raw, samples_per_seg=4)
        radii_b = []
        for i in range(len(brow_pts)):
            u = i / float(len(brow_pts) - 1)
            tap = math.sin(math.pi * u) ** 0.45
            radii_b.append((0.0005 + 0.0011 * tap, 0.0009 + 0.0022 * tap))
        bm_b = bmesh.new()
        loft_tube(bm_b, brow_pts, radii_b, radial_segs=8, cap_ends=True)
        objs.append(make_mesh_obj(f"Face_Eyebrow_{sname}", bm_b, col, mat=mats["lash_brow"], smooth=True))

    bm_u = bmesh.new()
    bmesh.ops.create_uvsphere(bm_u, u_segments=20, v_segments=12, radius=0.0025)
    for v in bm_u.verts:
        v.co.y = -0.0840 + v.co.y * 0.45
        v.co.z = 1.6675 + v.co.z
    objs.append(make_mesh_obj("Face_Urna", bm_u, col, mat=mats["urna"], smooth=True))

    bm_lips = bmesh.new()
    n_x, n_p = 18, 10
    rings_up, rings_lo = [], []
    for ix in range(n_x):
        u = ix / float(n_x - 1) * 2.0 - 1.0
        px = u * 0.0195
        env = max(0.0, 1.0 - u * u)
        bow = 0.0016 * math.cos(u * math.pi * 1.4) * env
        seam_z = 1.5815 + 0.0008 * (u * u)
        front_y = -0.0825 + 0.0080 * (u * u)
        r_u, r_l = [], []
        for ip in range(n_p):
            ang = 2.0 * math.pi * ip / float(n_p)
            hu = (0.0029 * env + 0.0004) + 0.0009 * bow
            hl = 0.0034 * env + 0.0004
            du = 0.0034 * env + 0.0005
            r_u.append(Vector((px, front_y - du * math.sin(ang) * 0.5, seam_z + hu * (0.48 + 0.52 * math.cos(ang)))))
            r_l.append(Vector((px, front_y - du * math.sin(ang) * 0.55, seam_z - hl * (0.48 - 0.52 * math.cos(ang)))))
        rings_up.append(r_u)
        rings_lo.append(r_l)
    loft_rings(bm_lips, rings_up, closed_u=True, cap_ends=True)
    loft_rings(bm_lips, rings_lo, closed_u=True, cap_ends=True)
    lips_obj = make_mesh_obj("Face_Lips", bm_lips, col, mat=mats["lips"], smooth=True)
    add_subsurf(lips_obj, levels=1, render_levels=1)
    objs.append(lips_obj)

    bm_lc = bmesh.new()
    pts_mouth = [Vector((u * 0.019, -0.0842 + 0.0080 * u * u, 1.5815 + 0.0009 * u * u))
                 for u in [k / 14.0 * 2.0 - 1.0 for k in range(15)]]
    radii_m = [0.00034 + 0.00024 * (1.0 - (abs(k - 7) / 7.0) ** 2) for k in range(15)]
    loft_tube(bm_lc, pts_mouth, radii_m, radial_segs=6)
    objs.append(make_mesh_obj("Face_MouthCrease", bm_lc, col, mat=mats["lash_brow"], smooth=True))

    return objs


def _build_elongated_ears(col, mats):
    objs = []
    for side in (-1, 1):
        sname = "L" if side > 0 else "R"
        ex = side * 0.0675
        ey = 0.008

        bm = bmesh.new()
        helix_pts = catmull_rom_chain([
            Vector((ex - side * 0.004, ey - 0.008, 1.648)),
            Vector((ex + side * 0.004, ey - 0.002, 1.662)),
            Vector((ex + side * 0.008, ey + 0.009, 1.654)),
            Vector((ex + side * 0.008, ey + 0.015, 1.630)),
            Vector((ex + side * 0.005, ey + 0.011, 1.606)),
            Vector((ex + side * 0.002, ey + 0.005, 1.588)),
            Vector((ex - side * 0.001, ey - 0.002, 1.584)),
        ], samples_per_seg=4)
        loft_tube(bm, helix_pts, (0.0032, 0.0030), radial_segs=10, cap_ends=True)

        concha_pts = catmull_rom_chain([
            Vector((ex - side * 0.003, ey - 0.005, 1.645)),
            Vector((ex + side * 0.003, ey + 0.004, 1.652)),
            Vector((ex + side * 0.004, ey + 0.010, 1.630)),
            Vector((ex + side * 0.002, ey + 0.006, 1.605)),
        ], samples_per_seg=4)
        loft_tube(bm, concha_pts, (0.0042, 0.0052), radial_segs=10, cap_ends=True)

        tragus_pts = catmull_rom_chain([
            Vector((ex - side * 0.003, ey - 0.008, 1.633)),
            Vector((ex + side * 0.001, ey - 0.005, 1.622)),
            Vector((ex - side * 0.002, ey - 0.006, 1.610)),
        ], samples_per_seg=3)
        loft_tube(bm, tragus_pts, (0.0028, 0.0030), radial_segs=8, cap_ends=True)

        lobe_loop = catmull_rom_chain([
            Vector((ex + side * 0.000, ey - 0.002, 1.604)),
            Vector((ex + side * 0.003, ey + 0.005, 1.594)),
            Vector((ex + side * 0.002, ey + 0.004, 1.580)),
            Vector((ex + side * 0.000, ey - 0.001, 1.576)),
            Vector((ex - side * 0.003, ey - 0.004, 1.584)),
            Vector((ex - side * 0.003, ey - 0.004, 1.596)),
        ], samples_per_seg=3, closed=True)
        loft_tube(bm, lobe_loop, (0.0035, 0.0028), radial_segs=10, closed=True, cap_ends=False)

        ear_obj = make_mesh_obj(f"Char_Ear_{sname}", bm, col, mat=mats["skin"], smooth=True)
        add_subsurf(ear_obj, levels=1, render_levels=2)
        objs.append(ear_obj)

    return objs


def _append_curl_to_bmesh(bm, center, normal, scale_r=0.010, height=0.0085, spin=0.0):
    n = normal.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.85 else Vector((1.0, 0.0, 0.0))
    t1 = ref.cross(n).normalized()
    t2 = n.cross(t1).normalized()
    cs, ss = math.cos(spin), math.sin(spin)
    u_v = t1 * cs + t2 * ss
    v_v = -t1 * ss + t2 * cs

    steps = 22
    spine = []
    radii = []
    for k in range(steps):
        s = k / float(steps - 1)
        ang = s * 2.5 * 2.0 * math.pi
        r_ring = scale_r * (1.0 - 0.85 * (s ** 0.90))
        z_off = height * (s ** 1.1)
        spine.append(center + (u_v * math.cos(ang) + v_v * math.sin(ang)) * r_ring + n * z_off)
        radii.append(max(0.0009, scale_r * (0.30 - 0.14 * s)))
    loft_tube(bm, spine, radii, radial_segs=6, closed=False, cap_ends=True)
    bmesh.ops.create_icosphere(
        bm,
        subdivisions=1,
        radius=scale_r * 0.82,
        matrix=Matrix.Translation(center + n * (height * 0.20)) @ Matrix.Scale(0.75, 4),
    )


def _hair_surface_point(phi, theta):
    """
    Cranial hair shell generously outside Char_Head_Neck (rx=0.078, ry_f=0.086, ry_b=0.097)
    so zero skin forehead protrudes through hair cap or snail-shell curls!
    """
    ct = math.cos(theta)
    st = math.sin(theta)
    cx, cy, cz = 0.0, 0.011, 1.668
    rx, ry_f, ry_b, rz = 0.0785, 0.0865, 0.0975, 0.112

    abs_t = abs(theta)
    if abs_t < 0.72:
        z_line = 1.690 - 0.004 * (abs_t / 0.72) ** 2
    elif abs_t < 1.18:
        k = smooth_step(0.72, 1.12, abs_t)
        z_line = 1.686 - 0.032 * k
    elif abs_t < 1.85:
        k = smooth_step(1.18, 1.75, abs_t)
        z_line = 1.654 + 0.010 * math.sin(k * math.pi) - 0.024 * k
    else:
        k = smooth_step(1.85, math.pi, abs_t)
        z_line = 1.630 - 0.045 * k

    phi_min = math.asin(max(-0.5, min(0.95, (z_line - cz) / rz)))
    phi_eff = phi_min + phi * (math.pi * 0.5 - phi_min)
    cp = math.cos(phi_eff)
    sp = math.sin(phi_eff)
    ry = ry_f if ct >= 0.0 else ry_b
    p = Vector((cx + rx * cp * st, cy - ry * cp * ct, cz + rz * sp))

    dist_top = (Vector((p.x, p.y - 0.010, 0.0))).length
    ush_lift = 0.046 * math.exp(-0.5 * (dist_top / 0.034) ** 2) * smooth_step(0.55, 0.92, sp)
    p.z += ush_lift

    n = Vector((cp * st / rx, -cp * ct / ry, sp / rz + (0.4 * ush_lift / 0.046))).normalized()
    return p, n


def _build_hair_and_ushnisha(col, mats):
    bm_cap = bmesh.new()
    nv, nu = 20, 56
    cap_rings = []
    for j in range(nv - 1):
        pn = j / float(nv - 1)
        ring = []
        for i in range(nu):
            th = -math.pi + 2.0 * math.pi * i / float(nu)
            p, n = _hair_surface_point(pn, th)
            # Tuck cap cleanly 1mm inside curl centers
            ring.append(p - n * 0.001)
        cap_rings.append(ring)

    b_rings = [[bm_cap.verts.new(v) for v in r] for r in cap_rings]
    pole = bm_cap.verts.new(Vector((0.0, 0.011, 1.824)))
    for j in range(nv - 2):
        r0, r1 = b_rings[j], b_rings[j + 1]
        for i in range(nu):
            i2 = (i + 1) % nu
            bm_cap.faces.new((r0[i], r0[i2], r1[i2], r1[i]))
    for i in range(nu):
        i2 = (i + 1) % nu
        bm_cap.faces.new((b_rings[-1][i], b_rings[-1][i2], pole))
    cap_obj = make_mesh_obj("Char_Hair_ScalpBase", bm_cap, col, mat=mats["hair"], smooth=True)

    bm_curls = bmesh.new()
    placed = []
    min_dist = 0.0135

    # Crisp aligned hairline fringe row
    n_border = 42
    for i in range(n_border):
        th = -math.pi + 2.0 * math.pi * i / float(n_border)
        p, n = _hair_surface_point(0.02, th)
        if any((p - q).length < 0.0115 for q in placed):
            continue
        placed.append(p)
        _append_curl_to_bmesh(bm_curls, p, n, scale_r=0.0088, height=0.0078, spin=i * 0.65)

    n_bands = 18
    for jb in range(1, n_bands):
        pn = jb / float(n_bands)
        ring_samples = 64
        for i in range(ring_samples):
            th = -math.pi + 2.0 * math.pi * (i + 0.5 * (jb % 2)) / float(ring_samples)
            p, n = _hair_surface_point(pn, th)
            if any((p - q).length < min_dist for q in placed):
                continue
            placed.append(p)
            _append_curl_to_bmesh(
                bm_curls,
                p,
                n,
                scale_r=0.0102 + 0.0008 * ((jb + i) % 3 - 1),
                height=0.0088,
                spin=(jb * 1.1 + i * 0.7),
            )

    p_top, _ = _hair_surface_point(1.0, 0.0)
    _append_curl_to_bmesh(bm_curls, p_top, Vector((0, 0, 1)), scale_r=0.0105, height=0.0092, spin=0.5)

    curls_obj = make_mesh_obj("Char_Hair_SnailCurls", bm_curls, col, mat=mats["hair"], smooth=True)
    return [cap_obj, curls_obj]


def build_mala_necklace(col, mats):
    anchors = [
        Vector((0.000, 0.075, 1.505)),
        Vector((0.050, 0.058, 1.498)),
        Vector((0.075, 0.005, 1.482)),
        Vector((0.072, -0.078, 1.435)),
        Vector((0.062, -0.142, 1.352)),
        Vector((0.036, -0.158, 1.262)),
        Vector((0.000, -0.162, 1.218)),
        Vector((-0.036, -0.158, 1.262)),
        Vector((-0.062, -0.142, 1.352)),
        Vector((-0.072, -0.078, 1.435)),
        Vector((-0.075, 0.005, 1.482)),
        Vector((-0.050, 0.058, 1.498)),
    ]
    smooth_pts = catmull_rom_chain(anchors, samples_per_seg=14, closed=True)
    cum = [0.0]
    for i in range(1, len(smooth_pts)):
        cum.append(cum[-1] + (smooth_pts[i] - smooth_pts[i - 1]).length)
    total_len = cum[-1] + (smooth_pts[0] - smooth_pts[-1]).length

    def eval_arc(s):
        s = s % total_len
        for idx in range(len(cum) - 1):
            if cum[idx] <= s <= cum[idx + 1]:
                u = (s - cum[idx]) / max(1e-6, cum[idx + 1] - cum[idx])
                return smooth_pts[idx].lerp(smooth_pts[idx + 1], u)
        return smooth_pts[-1].lerp(smooth_pts[0], (s - cum[-1]) / max(1e-6, total_len - cum[-1]))

    bm_cord = bmesh.new()
    loft_tube(bm_cord, smooth_pts, 0.0022, radial_segs=8, closed=True, cap_ends=False)
    cord_obj = make_mesh_obj("Acc_Mala_Cord", bm_cord, col, mat=mats["backpack"], smooth=True)

    bm_beads = bmesh.new()
    n_beads = 42
    for i in range(n_beads):
        s_pos = (i / float(n_beads)) * total_len
        p = eval_arc(s_pos)
        p_next = eval_arc(s_pos + 0.004)
        tan = (p_next - p).normalized()
        q = tan.to_track_quat("Z", "Y").to_matrix().to_4x4()
        r_b = 0.0098 if i == 0 else 0.0076 * (0.96 + 0.06 * ((i * 7) % 3) / 2.0)
        mat_xform = Matrix.Translation(p) @ q @ Matrix.Diagonal((1.0, 1.0, 0.86, 1.0))
        bmesh.ops.create_uvsphere(bm_beads, u_segments=18, v_segments=12, radius=r_b, matrix=mat_xform)

    beads_obj = make_mesh_obj("Acc_Mala_Beads", bm_beads, col, mat=mats["mala_bead"], smooth=True)
    return [cord_obj, beads_obj]


def build_head_assembly(col, mats):
    objs = []
    objs.append(_build_head_and_neck(col, mats))
    objs.extend(_build_eyes_and_brows(col, mats))
    objs.extend(_build_elongated_ears(col, mats))
    objs.extend(_build_hair_and_ushnisha(col, mats))
    objs.extend(build_mala_necklace(col, mats))
    return objs
