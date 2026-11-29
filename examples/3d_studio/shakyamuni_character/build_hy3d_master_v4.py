import os
import math
import time
import bmesh
import bpy
import numpy as np
from mathutils import Vector, Matrix


def _aim_object_at(obj, target_pt):
    direction = Vector(target_pt) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _world_bbox(objs):
    pts = []
    for o in objs:
        if o.type == "MESH":
            pts.extend([o.matrix_world @ Vector(c) for c in o.bound_box])
    return (
        Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
        Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))),
    )


def _smoothstep_np(edge0, edge1, x):
    t = np.clip((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _catmull_rom(pts, samples_per_seg=8, closed=False):
    n = len(pts)
    if n < 3:
        return list(pts)
    out = []
    segs = n if closed else n - 1
    for i in range(segs):
        p0 = pts[(i - 1) % n] if closed else pts[max(0, i - 1)]
        p1 = pts[i % n]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed else pts[min(n - 1, i + 2)]
        count = samples_per_seg if (closed or i < segs - 1) else samples_per_seg + 1
        for k in range(count):
            t = k / float(samples_per_seg)
            t2 = t * t
            t3 = t2 * t
            v = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append(v)
    return out


def _loft_tube(bm, spine, radii, radial_segs=8, closed=False, cap_ends=True):
    n = len(spine)
    if n < 2:
        return
    rings = []
    for i in range(n):
        if closed:
            tan = (spine[(i + 1) % n] - spine[(i - 1) % n]).normalized()
        elif i == 0:
            tan = (spine[1] - spine[0]).normalized()
        elif i == n - 1:
            tan = (spine[-1] - spine[-2]).normalized()
        else:
            tan = (spine[i + 1] - spine[i - 1]).normalized()
        if tan.length < 1e-6:
            tan = Vector((0, 0, 1))
        up = Vector((0, 0, 1)) if abs(tan.z) < 0.92 else Vector((1, 0, 0))
        u_ax = up.cross(tan).normalized()
        v_ax = tan.cross(u_ax).normalized()
        r = radii[i] if isinstance(radii, (list, tuple)) else radii
        ring = []
        for m in range(radial_segs):
            a = 2.0 * math.pi * m / float(radial_segs)
            pt = spine[i] + (u_ax * math.cos(a) + v_ax * math.sin(a)) * r
            ring.append(bm.verts.new(pt))
        rings.append(ring)

    segs = n if closed else n - 1
    for i in range(segs):
        r0 = rings[i]
        r1 = rings[(i + 1) % n]
        for m in range(radial_segs):
            m2 = (m + 1) % radial_segs
            bm.faces.new((r0[m], r0[m2], r1[m2], r1[m]))

    if cap_ends and not closed:
        bm.faces.new(tuple(reversed(rings[0])))
        bm.faces.new(tuple(rings[-1]))


def _loft_rings(bm, rings, closed_u=True, cap_ends=True):
    nz = len(rings)
    nu = len(rings[0])
    b_rings = [[bm.verts.new(p) for p in r] for r in rings]
    for j in range(nz - 1):
        r0, r1 = b_rings[j], b_rings[j + 1]
        end_i = nu if closed_u else nu - 1
        for i in range(end_i):
            i2 = (i + 1) % nu
            bm.faces.new((r0[i], r0[i2], r1[i2], r1[i]))
    if cap_ends:
        bm.faces.new(tuple(reversed(b_rings[0])))
        bm.faces.new(tuple(b_rings[-1]))


def _make_hero_obj(name, bm, col, mat, smooth=True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def _make_pbr_mat(name, color, roughness=0.5, metallic=0.0, coat=0.0, coat_rough=0.2, sss=0.0, sheen=0.0, sheen_tint=(0.8, 0.1, 0.08)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Coat Weight" in bsdf.inputs and coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_rough
    if "Subsurface Weight" in bsdf.inputs and sss > 0.0:
        bsdf.inputs["Subsurface Weight"].default_value = sss
        bsdf.inputs["Subsurface Scale"].default_value = 0.008
    if "Sheen Weight" in bsdf.inputs and sheen > 0.0:
        bsdf.inputs["Sheen Weight"].default_value = sheen
        bsdf.inputs["Sheen Roughness"].default_value = 0.65
        if "Sheen Tint" in bsdf.inputs:
            bsdf.inputs["Sheen Tint"].default_value = (*sheen_tint, 1.0)
    return mat


def _box_blur_3x3(arr, mask=None, iters=1):
    out = arr.copy()
    is_2d = (out.ndim == 2)
    if is_2d:
        out = out[..., None]
    for _ in range(iters):
        acc = np.zeros_like(out)
        w = np.zeros(out.shape[:2] + (1,), dtype=np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                shifted = np.roll(np.roll(out, dy, axis=0), dx, axis=1)
                if mask is not None:
                    sm = np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
                    acc += shifted * sm[..., None]
                    w += sm[..., None]
                else:
                    acc += shifted
                    w += 1.0
        upd = acc / np.maximum(w, 1e-6)
        if mask is not None:
            valid = w[..., 0] > 0.5
            out[valid] = upd[valid]
            mask[valid] = 1.0
        else:
            out = upd
    return out[..., 0] if is_2d else out


def _bilinear_2x(img):
    """Smooth bilinear 2x upsample along H, W axes (zero blocky nearest-neighbor stairsteps!)."""
    h, w = img.shape[:2]
    is_2d = (img.ndim == 2)
    a = img[..., None] if is_2d else img
    out = np.empty((h * 2, w * 2, a.shape[2]), dtype=np.float32)
    a_r = np.roll(a, -1, axis=1)
    a_d = np.roll(a, -1, axis=0)
    a_rd = np.roll(a_d, -1, axis=1)
    out[0::2, 0::2] = a
    out[0::2, 1::2] = 0.5 * (a + a_r)
    out[1::2, 0::2] = 0.5 * (a + a_d)
    out[1::2, 1::2] = 0.25 * (a + a_r + a_d + a_rd)
    return out[..., 0] if is_2d else out


def _enhance_textures_and_regions(char_obj, out_dir, head_cx, face_landmarks):
    """
    Smooth continuous multi-region lookdev pipeline (ZERO binary pixel stairsteps!):
      - Bilinearly upsampled 1024->2048 UV->XYZ grid so region masks have sub-texel smooth edges
      - Smooth continuous skin weight in head/neck box (zero cheek/nose/neck red stairsteps!)
      - Heals blurred painted brows/forehead smudge/mala tube seamlessly from neighboring clean skin/fabric
      - Smooth continuous sneaker white detox vs Air-Max crimson panels
      - Distinct deep wine-burgundy Kasaya vs fiery vermilion-orange Parka/Hoodie/Cargo Pants
    """
    mat = char_obj.material_slots[0].material
    nt = mat.node_tree
    tex_albedo = None
    for n in nt.nodes:
        if n.type == "TEX_IMAGE" and n.image is not None:
            iname = n.image.name.lower()
            if "rough" not in iname and "metal" not in iname:
                tex_albedo = n.image
                break
    w, h = tex_albedo.size
    px_raw = np.array(tex_albedo.pixels[:], dtype=np.float32).reshape((h, w, 4))[:, :, :3].copy()

    # Build 1024x1024 world XYZ lookup over UV space using all 360k quads, then bilinearly upsample to 2048!
    G = 1024
    mw = char_obj.matrix_world
    mw_np = np.array(mw, dtype=np.float32)
    uv_layer = char_obj.data.uv_layers.active.data
    xyz_g = np.zeros((G, G, 3), dtype=np.float32)
    cnt_g = np.zeros((G, G), dtype=np.float32)

    mesh = char_obj.data
    verts_co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", verts_co)
    verts_co = verts_co.reshape((-1, 3))
    verts_w = (verts_co @ mw_np[:3, :3].T) + mw_np[:3, 3]

    loop_vi = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", loop_vi)
    uvs = np.empty(len(mesh.loops) * 2, dtype=np.float32)
    uv_layer.foreach_get("uv", uvs)
    uvs = uvs.reshape((-1, 2))

    p_u = np.clip((uvs[:, 0] * (G - 1)).astype(np.int32), 0, G - 1)
    p_v = np.clip((uvs[:, 1] * (G - 1)).astype(np.int32), 0, G - 1)
    loop_wpos = verts_w[loop_vi]
    np.add.at(xyz_g[..., 0], (p_v, p_u), loop_wpos[:, 0])
    np.add.at(xyz_g[..., 1], (p_v, p_u), loop_wpos[:, 1])
    np.add.at(xyz_g[..., 2], (p_v, p_u), loop_wpos[:, 2])
    np.add.at(cnt_g, (p_v, p_u), 1.0)

    nz_mask = cnt_g > 0
    for c in range(3):
        xyz_g[..., c][nz_mask] /= cnt_g[nz_mask]
    xyz_g = _box_blur_3x3(xyz_g, mask=nz_mask.astype(np.float32), iters=14)
    # Bilinear upsample 1024 -> 2048 smoothly!
    xyz_full = _bilinear_2x(xyz_g)[:h, :w, :]

    x = xyz_full[..., 0]
    y = xyz_full[..., 1]
    z = xyz_full[..., 2]

    r = px_raw[..., 0].copy()
    g = px_raw[..., 1].copy()
    b = px_raw[..., 2].copy()
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b

    # === 1. Smooth Continuous Weights [0..1] (NO binary switches anywhere!) ===
    # Hair mask: strictly inside cranium dark hair shell
    w_hair = (
        _smoothstep_np(1.575, 1.595, z)
        * _smoothstep_np(-0.145, -0.115, -np.abs(x - head_cx))
        * _smoothstep_np(-0.06, -0.02, -y)
        * (1.0 - _smoothstep_np(0.14, 0.30, lum))
        * (1.0 - _smoothstep_np(0.14, 0.26, r - b))
    )

    # Skin weight: geometric head+neck envelope + smooth skin-vs-collar blend on neck bottom!
    # Inside face (z >= 1.555, y <= -0.14): 100% skin except hair, regardless of dark brow/cheek shadow!
    w_face_geo = (
        _smoothstep_np(1.540, 1.568, z)
        * (1.0 - _smoothstep_np(1.712, 1.728, z))
        * (1.0 - _smoothstep_np(0.095, 0.125, np.abs(x - head_cx)))
        * (1.0 - _smoothstep_np(-0.12, -0.07, y))
    )
    # Neck/throat V-opening below chin (z=1.45..1.56): smooth color gate separates neck skin from red collar
    w_neck_geo = (
        _smoothstep_np(1.445, 1.485, z)
        * (1.0 - _smoothstep_np(1.545, 1.570, z))
        * (1.0 - _smoothstep_np(0.048, 0.075, np.abs(x - head_cx)))
        * _smoothstep_np(-0.27, -0.21, y) * (1.0 - _smoothstep_np(-0.15, -0.10, y))
        * _smoothstep_np(0.32, 0.44, g / np.maximum(r, 1e-4))
        * _smoothstep_np(0.10, 0.17, b)
    )
    w_skin = np.clip(np.maximum(w_face_geo, w_neck_geo) * (1.0 - w_hair), 0.0, 1.0)
    w_skin = _box_blur_3x3(w_skin, iters=3)

    # Mala paint heal mask (narrow U-arc on chest/collar)
    t_mala = np.clip((z - 1.265) / 0.21, 0.0, 1.0)
    x_arm = 0.015 + 0.058 * (t_mala ** 0.58)
    dist_u = np.minimum(np.abs(np.abs(x - head_cx) - x_arm), np.where(z < 1.295, np.hypot(x - head_cx, (z - 1.275) * 1.4), 9.9))
    mala_paint_mask = (
        (z >= 1.245) & (z <= 1.495) & (y <= -0.17) & (np.abs(x - head_cx) <= 0.095)
        & (dist_u < 0.022) & (lum < 0.30) & ((r - g) < 0.26)
    )

    # Face painted smudge heal mask: clean blurry brow/tilak double-lines so our crisp 3D geometry owns them!
    z_brow = face_landmarks["z_brow"]
    z_eye = face_landmarks["z_eye"]
    tx, tz = face_landmarks["tilak"]
    # Narrow patches directly around painted brows, tilak, and double mouth lines
    brow_heal = (
        (np.abs(z - z_brow) < 0.012) & (np.abs(x - head_cx) > 0.011) & (np.abs(x - head_cx) < 0.048) & (y < -0.22)
        & (lum < 0.50)
    )
    tilak_heal = (
        (np.hypot(x - tx, z - tz) < 0.011) & (y < -0.22) & ((lum < 0.52) | (r - g > 0.48))
    )
    eye_heal = (
        (np.abs(z - z_eye) < 0.008) & (np.abs(x - head_cx) > 0.013) & (np.abs(x - head_cx) < 0.044) & (y < -0.22)
        & (lum < 0.44)
    )
    face_heal_mask = brow_heal | tilak_heal | eye_heal

    # Heal Mala tube + face painted smudge cleanly BEFORE grading!
    out_rgb = px_raw.copy()
    if np.any(mala_paint_mask):
        m_dil = (_box_blur_3x3(mala_paint_mask.astype(np.float32), iters=3) > 0.04) & (y <= -0.16) & (np.abs(x - head_cx) <= 0.098)
        keep = (~m_dil).astype(np.float32)
        filled = _box_blur_3x3(out_rgb * keep[..., None], mask=keep.copy(), iters=28)
        out_rgb[m_dil] = filled[m_dil]

    if np.any(face_heal_mask):
        f_dil = (_box_blur_3x3(face_heal_mask.astype(np.float32), iters=2) > 0.08) & (y <= -0.21) & (np.abs(x - head_cx) < 0.052)
        keep_f = (~f_dil).astype(np.float32)
        filled_f = _box_blur_3x3(out_rgb * keep_f[..., None], mask=keep_f.copy(), iters=18)
        out_rgb[f_dil] = filled_f[f_dil]

    r = out_rgb[..., 0]
    g = out_rgb[..., 1]
    b = out_rgb[..., 2]
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b

    # Tactical straps & hip webbing (smooth continuous weight!)
    w_strap = (
        _smoothstep_np(0.64, 0.70, z)
        * (1.0 - _smoothstep_np(1.52, 1.56, z))
        * (1.0 - w_skin) * (1.0 - w_hair)
        * (1.0 - _smoothstep_np(0.16, 0.30, lum))
        * (1.0 - _smoothstep_np(0.14, 0.25, r - g))
    )
    w_strap = _box_blur_3x3(w_strap, iters=2)

    # Sneakers & socks region (z <= 0.275) with SMOOTH anti-aliased white-vs-red blend!
    w_shoe_zone = 1.0 - _smoothstep_np(0.245, 0.285, z)
    gb_mean = 0.5 * (g + b)
    # Smooth whiteness metric: high G/B or low (R - G)
    w_shoe_white_raw = np.maximum(_smoothstep_np(0.30, 0.44, gb_mean), 1.0 - _smoothstep_np(0.16, 0.32, r - g)) * _smoothstep_np(0.28, 0.45, lum)
    w_shoe_white = _box_blur_3x3(w_shoe_zone * w_shoe_white_raw, iters=2)
    w_shoe_red = _box_blur_3x3(w_shoe_zone * (1.0 - w_shoe_white_raw), iters=2)

    # Kasaya plum-burgundy weight (smooth 3D geometric + hue envelope!)
    w_k_torso = (
        _smoothstep_np(0.76, 0.84, z)
        * (1.0 - _smoothstep_np(1.42, 1.48, z))
        * (1.0 - _smoothstep_np(-0.15, -0.10, y))
        * _smoothstep_np(-0.185, -0.145, x - head_cx)
        * (1.0 - _smoothstep_np(0.085, 0.130, x - head_cx))
        # Soft cutout leaving upper orange hoodie bib (z > 1.37, |x| < 0.04)
        * (1.0 - _smoothstep_np(1.36, 1.41, z) * (1.0 - _smoothstep_np(0.025, 0.065, np.abs(x - head_cx))))
    )
    w_k_tail = (
        _smoothstep_np(0.64, 0.72, z)
        * (1.0 - _smoothstep_np(1.12, 1.22, z))
        * _smoothstep_np(0.055, 0.095, x - head_cx)
    )
    w_kasaya = np.clip(np.maximum(w_k_torso, w_k_tail) * (1.0 - w_skin) * (1.0 - w_strap) * (1.0 - w_shoe_zone), 0.0, 1.0)
    w_kasaya = _box_blur_3x3(w_kasaya, iters=5)

    w_cloth = np.clip(1.0 - w_skin - w_hair - w_strap - w_shoe_zone, 0.0, 1.0)
    w_parka = np.clip(w_cloth * (1.0 - w_kasaya), 0.0, 1.0)

    # === 2. Smooth Continuous Grading Per Material Family ===
    # A) Vivid Vermilion-Orange Parka / Hoodie / Cargo Pants (smooth power compression eliminates pre-baked white glare!)
    r_pk = np.power(np.clip(r, 0.0, 1.0), 1.12) * 0.84
    g_pk = np.clip(r_pk * 0.20 + np.maximum(0.0, g - r * 0.24) * 0.30, 0.014, 0.25)
    b_pk = np.clip(r_pk * 0.10 + np.maximum(0.0, b - r * 0.16) * 0.25, 0.010, 0.16)
    rgb_parka = np.stack([r_pk, g_pk, b_pk], axis=-1)

    # B) Deep Wine-Burgundy Kasaya (rich dark plum-crimson matching ref kasaya [147,33,38]!)
    r_ks = np.power(np.clip(r, 0.0, 1.0), 1.18) * 0.74
    g_ks = np.clip(r_ks * 0.145, 0.012, 0.12)
    b_ks = np.clip(r_ks * 0.195, 0.018, 0.155)
    rgb_kasaya = np.stack([r_ks, g_ks, b_ks], axis=-1)

    # C) Warm Honey-Bronze Skin (smooth hue lock avoiding muddy grey, NO shadow flips!)
    target_skin = np.array([0.75, 0.445, 0.268], dtype=np.float32)
    cur_lum = np.clip((0.299 * r + 0.587 * g + 0.114 * b) / 0.50, 0.52, 1.15)
    rgb_skin = out_rgb * 0.42 + (target_skin[None, None, :] * cur_lum[..., None]) * 0.58
    rgb_skin = np.clip(rgb_skin, 0.0, 0.90)

    # D) Sneaker Pure White & Red Panels
    w_val = np.clip(0.28 * r + 0.42 * g + 0.30 * b, 0.42, 0.92)
    w_cln = np.clip(w_val * 1.26, 0.52, 0.94)
    rgb_shoe_w = np.stack([w_cln, w_cln * 0.98, w_cln * 0.975], axis=-1)
    rgb_shoe_r = np.stack([np.clip(r * 0.85, 0.14, 0.74), np.clip(g * 0.48, 0.012, 0.16), np.clip(b * 0.48, 0.012, 0.16)], axis=-1)

    # E) Jet-Black Hair Dome & Matte Cordura Backpack Straps
    rgb_hair = np.clip(out_rgb * 0.32, 0.010, 0.048)
    rgb_strap = np.clip(out_rgb * 0.34, 0.016, 0.065)

    # Smooth additive weighted composite across ALL 7 materials (guaranteed sum ~ 1.0, ZERO hard edges!)
    w_sum = np.maximum(1e-6, w_parka + w_kasaya + w_skin + w_shoe_w_eff(w_shoe_white) + w_shoe_red + w_hair + w_strap) if False else None
    final_rgb = (
        w_parka[..., None] * rgb_parka
        + w_kasaya[..., None] * rgb_kasaya
        + w_skin[..., None] * rgb_skin
        + w_shoe_white[..., None] * rgb_shoe_w
        + w_shoe_red[..., None] * rgb_shoe_r
        + w_hair[..., None] * rgb_hair
        + w_strap[..., None] * rgb_strap
    )
    total_w = np.clip(w_parka + w_kasaya + w_skin + w_shoe_white + w_shoe_red + w_hair + w_strap, 0.0, 1.0)
    final_rgb = final_rgb + (1.0 - total_w[..., None]) * rgb_parka

    # Subtle crisp unsharp contrast & smooth bilinear 2x upscale -> 4096x4096
    blurred = _box_blur_3x3(final_rgb, iters=2)
    sharp = np.clip(final_rgb + 0.36 * (final_rgb - blurred), 0.0, 0.98)
    hi_4k = _bilinear_2x(sharp)

    albedo_path = os.path.join(out_dir, "shakyamuni_albedo_v4_4k.png")
    img_4k = bpy.data.images.new("Shakyamuni_Albedo_V4_4K", width=w * 2, height=h * 2, alpha=False)
    img_4k.colorspace_settings.name = "sRGB"
    rgba_4k = np.ones((h * 2, w * 2, 4), dtype=np.float32)
    rgba_4k[..., :3] = hi_4k
    img_4k.pixels.foreach_set(rgba_4k.ravel())
    img_4k.filepath_raw = albedo_path
    img_4k.file_format = "PNG"
    img_4k.save()

    # Smooth 2K Region Mask (R=Skin, G=Kasaya+Pants Cotton, B=Sneakers)
    reg = np.zeros((h, w, 4), dtype=np.float32)
    reg[..., 0] = w_skin
    cotton_w = np.clip(w_kasaya + np.where(z < 0.88, w_parka * 0.85, 0.0), 0.0, 1.0)
    reg[..., 1] = _box_blur_3x3(cotton_w, iters=2)
    reg[..., 2] = w_shoe_zone
    reg[..., 3] = 1.0

    reg_path = os.path.join(out_dir, "shakyamuni_region_v4.png")
    img_reg = bpy.data.images.new("Shakyamuni_Region_V4_2K", width=w, height=h, alpha=False)
    img_reg.colorspace_settings.name = "Non-Color"
    img_reg.pixels.foreach_set(reg.ravel())
    img_reg.filepath_raw = reg_path
    img_reg.file_format = "PNG"
    img_reg.save()

    print("TEX_V4_OK: zero-stairstep smooth 4K albedo + 2K region maps saved")
    return img_4k, img_reg, px_raw


def _upgrade_character_shader_v4(char_obj, img_albedo_4k, img_region_2k):
    for slot in char_obj.material_slots:
        mat = slot.material
        if not mat or not mat.use_nodes:
            continue
        nt = mat.node_tree
        bsdf = None
        tex_rough = None
        tex_metal = None
        tex_albedo_node = None
        for n in nt.nodes:
            if n.type == "BSDF_PRINCIPLED":
                bsdf = n
            elif n.type == "TEX_IMAGE" and n.image is not None:
                iname = n.image.name.lower()
                if "rough" in iname:
                    tex_rough = n
                    n.image.colorspace_settings.name = "Non-Color"
                elif "metal" in iname:
                    tex_metal = n
                    n.image.colorspace_settings.name = "Non-Color"
                else:
                    tex_albedo_node = n

        if not bsdf:
            continue
        for l in list(nt.links):
            if l.to_node == bsdf and l.to_socket.name in ("Metallic", "Roughness", "Normal", "Base Color", "Subsurface Weight", "Sheen Weight", "Sheen Tint"):
                nt.links.remove(l)

        if tex_albedo_node:
            tex_albedo_node.image = img_albedo_4k
            tex_albedo_node.image.colorspace_settings.name = "sRGB"
            nt.links.new(tex_albedo_node.outputs["Color"], bsdf.inputs["Base Color"])

        reg_node = nt.nodes.new("ShaderNodeTexImage")
        reg_node.image = img_region_2k
        reg_node.image.colorspace_settings.name = "Non-Color"
        reg_node.location = (-600, 120)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        sep.location = (-400, 120)
        nt.links.new(reg_node.outputs["Color"], sep.inputs["Color"])

        if "Subsurface Weight" in bsdf.inputs:
            m_sss = nt.nodes.new("ShaderNodeMath")
            m_sss.operation = "MULTIPLY"
            m_sss.inputs[1].default_value = 0.08
            m_sss.location = (-200, 200)
            nt.links.new(sep.outputs["Red"], m_sss.inputs[0])
            nt.links.new(m_sss.outputs["Value"], bsdf.inputs["Subsurface Weight"])
            bsdf.inputs["Subsurface Scale"].default_value = 0.008

        # Subtle warm crimson cloth sheen (NO white dusty fuzz!)
        if "Sheen Weight" in bsdf.inputs:
            m_sh = nt.nodes.new("ShaderNodeMath")
            m_sh.operation = "MULTIPLY_ADD"
            m_sh.inputs[1].default_value = 0.14
            m_sh.inputs[2].default_value = 0.04
            m_sh.location = (-200, 100)
            nt.links.new(sep.outputs["Green"], m_sh.inputs[0])
            nt.links.new(m_sh.outputs["Value"], bsdf.inputs["Sheen Weight"])
            bsdf.inputs["Sheen Roughness"].default_value = 0.68
            if "Sheen Tint" in bsdf.inputs:
                bsdf.inputs["Sheen Tint"].default_value = (0.78, 0.08, 0.08, 1.0)

        if tex_rough:
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.inputs["From Min"].default_value = 0.25
            mr.inputs["From Max"].default_value = 0.85
            mr.inputs["To Min"].default_value = 0.48
            mr.inputs["To Max"].default_value = 0.72
            mr.location = (-400, -40)
            nt.links.new(tex_rough.outputs["Color"], mr.inputs["Value"])
            r_base_out = mr.outputs["Result"]
        else:
            v_r = nt.nodes.new("ShaderNodeValue")
            v_r.outputs[0].default_value = 0.58
            r_base_out = v_r.outputs[0]

        add_cot = nt.nodes.new("ShaderNodeMath")
        add_cot.operation = "MULTIPLY_ADD"
        add_cot.inputs[1].default_value = 0.16
        add_cot.location = (-240, -40)
        nt.links.new(sep.outputs["Green"], add_cot.inputs[0])
        nt.links.new(r_base_out, add_cot.inputs[2])

        sub_skin = nt.nodes.new("ShaderNodeMath")
        sub_skin.operation = "MULTIPLY_ADD"
        sub_skin.inputs[1].default_value = -0.14
        sub_skin.location = (-100, -40)
        nt.links.new(sep.outputs["Red"], sub_skin.inputs[0])
        nt.links.new(add_cot.outputs["Value"], sub_skin.inputs[2])

        sub_shoe = nt.nodes.new("ShaderNodeMath")
        sub_shoe.operation = "MULTIPLY_ADD"
        sub_shoe.inputs[1].default_value = -0.16
        sub_shoe.use_clamp = True
        sub_shoe.location = (40, -40)
        nt.links.new(sep.outputs["Blue"], sub_shoe.inputs[0])
        nt.links.new(sub_skin.outputs["Value"], sub_shoe.inputs[2])
        nt.links.new(sub_shoe.outputs["Value"], bsdf.inputs["Roughness"])

        if tex_metal:
            mm = nt.nodes.new("ShaderNodeMath")
            mm.operation = "MULTIPLY"
            mm.inputs[1].default_value = 0.02
            mm.location = (-120, 40)
            nt.links.new(tex_metal.outputs["Color"], mm.inputs[0])
            nt.links.new(mm.outputs["Value"], bsdf.inputs["Metallic"])
        else:
            bsdf.inputs["Metallic"].default_value = 0.0

        tc = nt.nodes.new("ShaderNodeTexCoord")
        tc.location = (-600, -240)
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 340.0
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.62
        noise.location = (-400, -240)
        nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.11
        bump.inputs["Distance"].default_value = 0.0004
        bump.location = (-180, -240)
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.38


def _append_curl_smooth(bm, center, normal, scale_r=0.0082, height=0.0062, spin=0.0):
    """Smooth bead-coil snail curl: higher radial segs + fuller rounded crown sphere."""
    n = normal.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.85 else Vector((1.0, 0.0, 0.0))
    t1 = ref.cross(n).normalized()
    t2 = n.cross(t1).normalized()
    cs, ss = math.cos(spin), math.sin(spin)
    u_v = t1 * cs + t2 * ss
    v_v = -t1 * ss + t2 * cs
    steps = 16
    spine, radii = [], []
    for k in range(steps):
        s = k / float(steps - 1)
        ang = s * 2.15 * 2.0 * math.pi
        rr = scale_r * (1.0 - 0.82 * (s ** 0.90))
        zz = height * (s ** 1.05)
        spine.append(center + (u_v * math.cos(ang) + v_v * math.sin(ang)) * rr + n * zz)
        radii.append(max(0.0008, scale_r * (0.31 - 0.12 * s)))
    _loft_tube(bm, spine, radii, radial_segs=8, closed=False, cap_ends=True)
    bmesh.ops.create_icosphere(
        bm,
        subdivisions=2,
        radius=scale_r * 0.84,
        matrix=Matrix.Translation(center + n * (height * 0.22)) @ Matrix.Scale(0.80, 4),
    )


def _raycast_char(deps, char_obj, origin, direction):
    ok, loc, norm, idx, hit_obj, _ = bpy.context.scene.ray_cast(deps, Vector(origin), Vector(direction))
    if ok and hit_obj == char_obj:
        return loc, norm, idx
    return None


def _detect_face_landmarks(deps, char_obj, px_raw, head_cx):
    w, h = px_raw.shape[1], px_raw.shape[0]
    uv_layer = char_obj.data.uv_layers.active.data

    def sample_front(x, z):
        hit = _raycast_char(deps, char_obj, (x, -1.0, z), (0, 1, 0))
        if not hit or hit[0].y > -0.15:
            return None
        loc, norm, idx = hit
        uv = uv_layer[char_obj.data.polygons[idx].loop_indices[0]].uv
        ix = min(w - 1, max(0, int(uv.x * w)))
        iy = min(h - 1, max(0, int(uv.y * h)))
        r, g, b = px_raw[iy, ix, :3]
        return loc, norm, float(0.2126 * r + 0.7152 * g + 0.0722 * b), (r, g, b)

    def find_z_peak(x_rng, z_rng):
        best_z, best_score = 0.5 * (z_rng[0] + z_rng[1]), 999.0
        for z in np.linspace(z_rng[0], z_rng[1], 19):
            lums = []
            for x in np.linspace(x_rng[0], x_rng[1], 11):
                s = sample_front(float(x), float(z))
                if s:
                    lums.append(s[2])
            if lums:
                sc = float(np.min(lums)) + 0.35 * float(np.mean(lums))
                if sc < best_score:
                    best_score = sc
                    best_z = float(z)
        return best_z

    z_brow = 0.5 * (find_z_peak((head_cx - 0.042, head_cx - 0.015), (1.678, 1.702)) + find_z_peak((head_cx + 0.015, head_cx + 0.042), (1.678, 1.702)))
    z_eye = 0.5 * (find_z_peak((head_cx - 0.042, head_cx - 0.016), (1.652, 1.676)) + find_z_peak((head_cx + 0.016, head_cx + 0.042), (1.652, 1.676)))

    best_tilak = (head_cx, z_brow + 0.005)
    best_red = -1.0
    for z in np.linspace(z_brow - 0.003, z_brow + 0.018, 13):
        for x in np.linspace(head_cx - 0.008, head_cx + 0.008, 9):
            s = sample_front(float(x), float(z))
            if s:
                r, g, b = s[3]
                sc = (r - g) + (1.0 - s[2]) * 0.45
                if sc > best_red:
                    best_red = sc
                    best_tilak = (float(x), float(z))

    mouth_z = 1.605
    for z_test in np.linspace(1.592, 1.616, 13):
        s = sample_front(head_cx, float(z_test))
        if s and s[2] < 0.36:
            mouth_z = float(z_test)
            break

    lm = {"z_brow": z_brow, "z_eye": z_eye, "tilak": best_tilak, "mouth_z": mouth_z}
    print("DETECTED_FACE_LANDMARKS:", lm)
    return lm


def _build_hero_hair_curls(char_obj, px_raw, col_hero, head_cx):
    w, h = px_raw.shape[1], px_raw.shape[0]
    mw = char_obj.matrix_world
    mwi = mw.inverted()
    norm_mat = mw.to_3x3().inverted().transposed()
    uv_layer = char_obj.data.uv_layers.active.data

    hair_samples = []
    hair_vert_indices = set()
    for p in char_obj.data.polygons:
        wc = mw @ p.center
        if not (1.590 <= wc.z <= 1.845 and abs(wc.x - head_cx) <= 0.125 and wc.y <= 0.04):
            continue
        # Guard front forehead hairline cleanly so no stray curl overhangs brows!
        if wc.y < -0.25 and abs(wc.x - head_cx) < 0.052 and wc.z < 1.714:
            continue
        uv = uv_layer[p.loop_indices[0]].uv
        ix = min(w - 1, max(0, int(uv.x * w)))
        iy = min(h - 1, max(0, int(uv.y * h)))
        r, g, b = px_raw[iy, ix, :3]
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        if lum < 0.24 and (r - b) < 0.18:
            wn = (norm_mat @ p.normal).normalized()
            if wn.length > 0.5:
                hair_samples.append((wc, wn))
                for vi in p.vertices:
                    hair_vert_indices.add(vi)

    for vi in hair_vert_indices:
        v = char_obj.data.vertices[vi]
        wn = (norm_mat @ v.normal).normalized()
        v.co = mwi @ ((mw @ v.co) - wn * 0.0026)
    char_obj.data.update()

    hair_samples.sort(key=lambda t: (-round(t[0].z, 3), round(t[0].y, 3), round(t[0].x, 3)))
    placed = []
    bm = bmesh.new()
    for pt, wn in hair_samples:
        is_ush = pt.z >= 1.765
        is_border = pt.z <= 1.715 and pt.y < -0.22
        min_d = 0.0110 if (is_ush or is_border) else 0.0124
        if any((pt - q).length < min_d for q in placed):
            continue
        placed.append(pt)
        sr = 0.0074 if is_border else (0.0078 if is_ush else 0.0084)
        ht = 0.0056 if is_border else 0.0064
        _append_curl_smooth(bm, pt - wn * 0.0014, wn, scale_r=sr, height=ht, spin=(len(placed) * 0.75))

    mat_hair = _make_pbr_mat(
        "Hero_SnailHair_Mat",
        color=(0.012, 0.011, 0.017),
        roughness=0.28,
        coat=0.32,
        coat_rough=0.18,
    )
    curls_obj = _make_hero_obj("Char_Hero_SnailCurls", bm, col_hero, mat_hair, smooth=True)
    print(f"HERO_SNAIL_CURLS: count={len(placed)}")
    return curls_obj


def _build_hero_face_details(deps, char_obj, lm, col_hero, head_cx):
    z_brow = lm["z_brow"]
    z_eye = lm["z_eye"]
    best_tilak = lm["tilak"]
    mouth_z = lm["mouth_z"]

    def snap_pt(x, z, offset=0.0006):
        hit = _raycast_char(deps, char_obj, (x, -1.0, z), (0, 1, 0))
        if hit and hit[0].y < -0.15:
            return hit[0] + hit[1] * offset
        return Vector((x, -0.295, z))

    mat_ink = _make_pbr_mat("Hero_FaceInk_Mat", (0.014, 0.010, 0.010), roughness=0.45)
    mat_tilak = _make_pbr_mat("Hero_Tilak_Mat", (0.55, 0.008, 0.010), roughness=0.20, coat=0.45)
    mat_mouth = _make_pbr_mat("Hero_MouthLine_Mat", (0.14, 0.045, 0.025), roughness=0.55)
    mat_lobe = _make_pbr_mat("Hero_EarPierceShadow_Mat", (0.08, 0.025, 0.015), roughness=0.72)

    bm_ink = bmesh.new()
    for side in (-1.0, 1.0):
        brow_pts, brow_r = [], []
        for k in range(11):
            u = k / 10.0
            bx = head_cx + side * (0.013 + u * 0.031)
            bz = z_brow - 0.003 + 0.0072 * math.sin(u * math.pi * 0.88) - 0.002 * (u ** 2)
            brow_pts.append(snap_pt(bx, bz, 0.0005))
            brow_r.append(0.0017 * (1.0 - 0.58 * (u ** 1.3)))
        _loft_tube(bm_ink, brow_pts, brow_r, radial_segs=6, cap_ends=True)

        eye_pts, eye_r, lid_pts = [], [], []
        for k in range(11):
            u = k / 10.0
            ex = head_cx + side * (0.015 + u * 0.026)
            ez = z_eye - 0.0032 * math.sin(u * math.pi)
            eye_pts.append(snap_pt(ex, ez, 0.00055))
            eye_r.append(0.00125 * math.sin(max(0.12, u) * math.pi * 0.85))
            lid_pts.append(snap_pt(ex, ez + 0.0052 + 0.0020 * math.sin(u * math.pi), 0.00025))
        _loft_tube(bm_ink, eye_pts, eye_r, radial_segs=6, cap_ends=True)
        _loft_tube(bm_ink, lid_pts, 0.00046, radial_segs=5, cap_ends=True)

    _make_hero_obj("Char_Hero_BrowsAndLashes", bm_ink, col_hero, mat_ink, smooth=True)

    bm_tl = bmesh.new()
    tl_hit = _raycast_char(deps, char_obj, (best_tilak[0], -1.0, best_tilak[1]), (0, 1, 0))
    if tl_hit:
        tl_p = tl_hit[0] + tl_hit[1] * 0.0008
        bmesh.ops.create_icosphere(bm_tl, subdivisions=2, radius=0.0025, matrix=Matrix.Translation(tl_p))
        _make_hero_obj("Char_Hero_ForeheadTilak", bm_tl, col_hero, mat_tilak, smooth=True)
    else:
        bm_tl.free()

    bm_mp = bmesh.new()
    m_pts, m_r = [], []
    for k in range(11):
        u = -1.0 + 2.0 * k / 10.0
        mx = head_cx + u * 0.0155
        mz = mouth_z + 0.0012 * (u ** 2)
        m_pts.append(snap_pt(mx, mz, 0.00035))
        m_r.append(0.00075 * (1.0 - 0.5 * abs(u)))
    _loft_tube(bm_mp, m_pts, m_r, radial_segs=6, cap_ends=True)
    _make_hero_obj("Char_Hero_LipLine", bm_mp, col_hero, mat_mouth, smooth=True)

    # Dark stretched earlobe pierce-slit accents STRICTLY on true earlobe height z=1.600..1.622, y=-0.205..-0.155
    bm_ear = bmesh.new()
    for side in (-1.0, 1.0):
        # Scan outwards from earlobe at z=1.608, y=-0.178 to find true fleshy lobe surface
        best_p = None
        for y_t in (-0.182, -0.172, -0.164):
            hit = _raycast_char(deps, char_obj, (head_cx + side * 0.25, y_t, 1.606), (-side, 0, 0))
            if hit and 0.075 <= abs(hit[0].x - head_cx) <= 0.118:
                if best_p is None or abs(hit[0].x - head_cx) > abs(best_p.x - head_cx):
                    best_p = hit[0]
        if best_p:
            # Tiny vertical dark stretched piercing recess flush against front/outer earlobe
            print("EAR_PIERCE_SNAP:", side, [round(float(v), 4) for v in best_p])
            slit = [best_p + Vector((side * 0.0003, -0.003, 0.0035)), best_p + Vector((side * 0.0004, -0.004, -0.0025))]
            _loft_tube(bm_ear, slit, 0.0014, radial_segs=6, cap_ends=True)
    _make_hero_obj("Char_Hero_EarPierceSlits", bm_ear, col_hero, mat_lobe, smooth=True)


def _build_hero_mala_and_drawstrings(deps, char_obj, col_hero, head_cx):
    u_ctrl = [
        Vector((head_cx - 0.056, -0.145, 1.508)),
        Vector((head_cx - 0.076, -0.220, 1.462)),
        Vector((head_cx - 0.072, -0.258, 1.385)),
        Vector((head_cx - 0.056, -0.286, 1.318)),
        Vector((head_cx - 0.032, -0.298, 1.280)),
        Vector((head_cx - 0.004, -0.302, 1.268)),
        Vector((head_cx + 0.028, -0.298, 1.282)),
        Vector((head_cx + 0.056, -0.285, 1.320)),
        Vector((head_cx + 0.072, -0.262, 1.385)),
        Vector((head_cx + 0.075, -0.222, 1.462)),
        Vector((head_cx + 0.056, -0.145, 1.508)),
        Vector((head_cx, -0.115, 1.518)),
    ]

    snapped_ctrl = []
    for pt in u_ctrl:
        if pt.y < -0.175:
            hit = _raycast_char(deps, char_obj, (pt.x, -1.0, pt.z), (0, 1, 0))
            if hit:
                snapped_ctrl.append(hit[0] + hit[1] * 0.0074)
                continue
        snapped_ctrl.append(pt)

    chain = _catmull_rom(snapped_ctrl, samples_per_seg=12, closed=True)
    final_pts = []
    for pt in chain:
        if pt.y < -0.185 and pt.z < 1.47:
            hit = _raycast_char(deps, char_obj, (pt.x, -1.0, pt.z), (0, 1, 0))
            if hit:
                final_pts.append(pt.lerp(hit[0] + hit[1] * 0.0074, 0.85))
                continue
        final_pts.append(pt)

    cum = [0.0]
    for i in range(1, len(final_pts)):
        cum.append(cum[-1] + (final_pts[i] - final_pts[i - 1]).length)
    total_len = cum[-1] + (final_pts[0] - final_pts[-1]).length

    def eval_s(s):
        s = s % total_len
        for idx in range(len(cum) - 1):
            if cum[idx] <= s <= cum[idx + 1]:
                u = (s - cum[idx]) / max(1e-6, cum[idx + 1] - cum[idx])
                return final_pts[idx].lerp(final_pts[idx + 1], u)
        return final_pts[-1].lerp(final_pts[0], (s - cum[-1]) / max(1e-6, total_len - cum[-1]))

    mat_cord = _make_pbr_mat("Hero_MalaCord_Mat", (0.015, 0.014, 0.015), roughness=0.72)
    mat_ebony = _make_pbr_mat("Hero_EbonyBead_Mat", (0.016, 0.011, 0.010), roughness=0.22, coat=0.45, coat_rough=0.14)

    bm_c = bmesh.new()
    _loft_tube(bm_c, final_pts, 0.0018, radial_segs=6, closed=True, cap_ends=False)
    _make_hero_obj("Char_Hero_MalaCord", bm_c, col_hero, mat_cord, smooth=True)

    bm_b = bmesh.new()
    n_beads = 44
    for i in range(n_beads):
        p_b = eval_s((i + 0.5) / float(n_beads) * total_len)
        bmesh.ops.create_icosphere(bm_b, subdivisions=2, radius=0.0073, matrix=Matrix.Translation(p_b))
    _make_hero_obj("Char_Hero_MalaBeads", bm_b, col_hero, mat_ebony, smooth=True)

    mat_draw = _make_pbr_mat("Hero_Drawstring_Mat", (0.58, 0.032, 0.020), roughness=0.66, sheen=0.12)
    mat_aglet = _make_pbr_mat("Hero_Aglet_Mat", (0.12, 0.12, 0.13), roughness=0.28, metallic=0.85)
    bm_d = bmesh.new()
    bm_a = bmesh.new()
    for side in (-1.0, 1.0):
        x_d = head_cx + side * 0.038
        d_pts = []
        for k in range(10):
            u = k / 9.0
            zd = 1.465 - u * 0.145
            xd = x_d + side * 0.006 * math.sin(u * math.pi)
            hit = _raycast_char(deps, char_obj, (xd, -1.0, zd), (0, 1, 0))
            d_pts.append(hit[0] + hit[1] * 0.0036 if hit else Vector((xd, -0.265, zd)))
        _loft_tube(bm_d, d_pts, 0.0021, radial_segs=7, cap_ends=True)
        tip = d_pts[-1]
        _loft_tube(bm_a, [tip, tip + Vector((0, 0, -0.011))], 0.0023, radial_segs=8, cap_ends=True)
    _make_hero_obj("Char_Hero_HoodDrawstrings", bm_d, col_hero, mat_draw, smooth=True)
    _make_hero_obj("Char_Hero_DrawstringAglets", bm_a, col_hero, mat_aglet, smooth=True)


def _build_hero_backpack_and_zippers(deps, char_obj, col_hero, head_cx):
    """High-detail Cordura tactical backpack with shoulder harness + beveled front zip pocket + zippers."""
    mat_pack = _make_pbr_mat("Hero_Backpack_Mat", (0.013, 0.013, 0.016), roughness=0.68)
    mat_web = _make_pbr_mat("Hero_Webbing_Mat", (0.011, 0.011, 0.014), roughness=0.78)
    mat_metal = _make_pbr_mat("Hero_ZipMetal_Mat", (0.36, 0.37, 0.40), roughness=0.25, metallic=0.92)
    mat_tag = _make_pbr_mat("Hero_MA1Tag_Mat", (0.58, 0.030, 0.022), roughness=0.65, sheen=0.12)

    # 1. Tactical Cordura Backpack conforming strictly to probed back torso surface
    bm_pk = bmesh.new()
    nz, nu = 18, 32
    rings = []
    for j in range(nz):
        vn = j / float(nz - 1)
        z = 0.990 + vn * 0.415
        w_half = 0.140 * (0.86 + 0.14 * math.sin(vn * math.pi)) * (1.0 - 0.32 * (max(0.0, vn - 0.72) / 0.28) ** 2)
        depth_back = 0.105 * (0.82 + 0.18 * math.sin(vn * math.pi * 0.85)) * (1.0 - 0.35 * (max(0.0, vn - 0.75) / 0.25) ** 2)
        ring = []
        for i in range(nu):
            ang = 2.0 * math.pi * i / float(nu)
            ca, sa = math.cos(ang), math.sin(ang)
            sx = math.copysign(abs(ca) ** 0.50, ca)
            sy = math.copysign(abs(sa) ** 0.50, sa)
            px = head_cx + w_half * sx
            hit = _raycast_char(deps, char_obj, (px, 1.0, z), (0, -1, 0))
            y_surf = hit[0].y if hit else 0.05
            y_front = y_surf - 0.010
            y_back = y_surf + depth_back
            py = 0.5 * (y_front + y_back) + 0.5 * (y_back - y_front) * sy
            ring.append(Vector((px, py, z)))
        rings.append(ring)
    _loft_rings(bm_pk, rings, closed_u=True, cap_ends=True)

    # Smooth beveled lower rear stash pocket (clean rectangular lofted pocket, NOT a sphere-cube lump!)
    pk2_rings = []
    for j in range(8):
        vn = j / 7.0
        z = 1.015 + vn * 0.175
        w_h = 0.102 * (0.94 + 0.06 * math.sin(vn * math.pi))
        ring = []
        for i in range(24):
            ang = 2.0 * math.pi * i / 24.0
            ca, sa = math.cos(ang), math.sin(ang)
            sx = math.copysign(abs(ca) ** 0.42, ca)
            sy = math.copysign(abs(sa) ** 0.42, sa)
            px = head_cx + w_h * sx
            hit = _raycast_char(deps, char_obj, (px, 1.0, z), (0, -1, 0))
            y_base = (hit[0].y if hit else 0.05) + 0.088
            py = y_base + 0.022 * (1.0 + sy) * (0.88 + 0.12 * math.sin(vn * math.pi))
            ring.append(Vector((px, py, z)))
        pk2_rings.append(ring)
    _loft_rings(bm_pk, pk2_rings, closed_u=True, cap_ends=True)

    pk_obj = _make_hero_obj("Acc_Hero_Backpack", bm_pk, col_hero, mat_pack, smooth=True)
    sub = pk_obj.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = 1
    sub.render_levels = 1

    # Wide padded over-shoulder harness straps curving forward to join front backpack straps + MOLLE webbing
    bm_wb = bmesh.new()
    hit_top = _raycast_char(deps, char_obj, (head_cx, 1.0, 1.38), (0, -1, 0))
    yt = (hit_top[0].y if hit_top else 0.05) + 0.045
    h_pts = _catmull_rom([
        Vector((head_cx - 0.048, yt, 1.385)),
        Vector((head_cx - 0.036, yt + 0.010, 1.425)),
        Vector((head_cx, yt + 0.015, 1.432)),
        Vector((head_cx + 0.036, yt + 0.010, 1.425)),
        Vector((head_cx + 0.048, yt, 1.385)),
    ], samples_per_seg=4)
    _loft_tube(bm_wb, h_pts, 0.0085, radial_segs=8, cap_ends=True)

    # Rear horizontal MOLLE webbing bands + pocket zip trim on backpack back face
    for z_m in (1.23, 1.27, 1.31):
        m_pts = []
        for k in range(11):
            u = -1.0 + 2.0 * k / 10.0
            mx = head_cx + u * 0.105
            hit = _raycast_char(deps, char_obj, (mx, 1.0, z_m), (0, -1, 0))
            yb = (hit[0].y if hit else 0.05) + 0.106 - 0.015 * (u ** 2)
            m_pts.append(Vector((mx, yb, z_m)))
        _loft_tube(bm_wb, m_pts, 0.0055, radial_segs=4, cap_ends=True)

    # Wide padded shoulder harness straps emerging from upper backpack and raycasting around top/side shoulders!
    for side in (-1.0, 1.0):
        sh_ctrl = [
            Vector((head_cx + side * 0.095, 0.075, 1.36)),
            Vector((head_cx + side * 0.125, 0.045, 1.43)),
            Vector((head_cx + side * 0.145, -0.025, 1.475)),
            Vector((head_cx + side * 0.155, -0.105, 1.460)),
            Vector((head_cx + side * 0.155, -0.165, 1.420)),
        ]
        sh_pts = _catmull_rom(sh_ctrl, samples_per_seg=6)
        sh_rings = []
        for k, pt in enumerate(sh_pts):
            if pt.z > 1.41:
                # Raycast slightly from outside inward so strap hugs upper coat surface cleanly
                ray_o = pt + Vector((side * 0.18, 0.05 if pt.y > 0 else -0.05, 0.25))
                ray_d = (pt - ray_o).normalized()
                hit = _raycast_char(deps, char_obj, ray_o, ray_d)
                p_sn = hit[0] + hit[1] * 0.0045 if hit else pt
            else:
                p_sn = pt
            tan = (sh_pts[min(len(sh_pts) - 1, k + 1)] - sh_pts[max(0, k - 1)]).normalized()
            out_n = Vector((side * 0.45, 0.5 if p_sn.y > 0 else -0.5, 0.7)).normalized()
            n_surf = (out_n - tan * out_n.dot(tan)).normalized()
            b_surf = tan.cross(n_surf).normalized()
            ring = []
            for m in range(12):
                a = 2.0 * math.pi * m / 12.0
                ca, sa = math.cos(a), math.sin(a)
                ring.append(p_sn + b_surf * (0.021 * math.copysign(abs(ca) ** 0.55, ca)) + n_surf * (0.005 * math.copysign(abs(sa) ** 0.55, sa)))
            sh_rings.append(ring)
        _loft_rings(bm_wb, sh_rings, closed_u=True, cap_ends=True)

    _make_hero_obj("Acc_Hero_BackpackWebbing", bm_wb, col_hero, mat_web, smooth=True)

    # 2. Front Placket Metal Zipper Teeth (detect inner lapel fold edge automatically via Y-step scan!)
    bm_zip = bmesh.new()
    for side, x_lo, x_hi in [(-1, -0.145, -0.072), (1, 0.072, 0.155)]:
        placket_pts = []
        for pz in np.linspace(1.02, 1.43, 10):
            # Scan across x_lo..x_hi to find maximum forward-edge drop between jacket lapel and recessed kasaya
            hits = []
            for px in np.linspace(head_cx + x_lo, head_cx + x_hi, 25):
                h_res = _raycast_char(deps, char_obj, (float(px), -1.0, float(pz)), (0, 1, 0))
                if h_res:
                    hits.append((float(px), float(h_res[0].y), h_res[0], h_res[1]))
            if len(hits) >= 4:
                # Choose point near center of lapel slope facing slightly inward toward chest
                best_i = max(range(1, len(hits) - 1), key=lambda i: abs(hits[i + 1][1] - hits[i - 1][1]))
                _, _, pt, nm = hits[best_i]
                placket_pts.append(pt + nm * 0.0018)
        for a_i in range(len(placket_pts) - 1):
            p0, p1 = placket_pts[a_i], placket_pts[a_i + 1]
            segs = max(5, int((p1 - p0).length / 0.0055))
            for s in range(segs):
                pt = p0.lerp(p1, s / float(segs))
                bmesh.ops.create_cube(bm_zip, size=1.0, matrix=Matrix.Translation(pt) @ Matrix.Diagonal((0.0034, 0.0022, 0.0026, 1.0)))

    # Left Bicep MA-1 Utility Zip Pocket + pull ribbon
    arm_pts = []
    for k in range(16):
        u = k / 15.0
        az = 1.215 + u * 0.082
        ay = -0.155 + (u - 0.5) * 0.020
        hit = _raycast_char(deps, char_obj, (0.65, ay, az), (-1, 0, 0))
        if hit:
            pt = hit[0] + hit[1] * 0.0020
            bmesh.ops.create_cube(bm_zip, size=1.0, matrix=Matrix.Translation(pt) @ Matrix.Diagonal((0.0022, 0.0038, 0.0026, 1.0)))
            arm_pts.append(pt)
    if arm_pts:
        p_sl = arm_pts[-3]
        bmesh.ops.create_cube(bm_zip, size=1.0, matrix=Matrix.Translation(p_sl + Vector((0.003, 0, 0))) @ Matrix.Diagonal((0.005, 0.007, 0.011, 1.0)))
        bm_tag = bmesh.new()
        t_pts = [p_sl + Vector((0.004, 0, -0.004)), p_sl + Vector((0.010, 0.002, -0.025)), p_sl + Vector((0.012, 0.006, -0.048))]
        _loft_tube(bm_tag, t_pts, 0.0032, radial_segs=6, cap_ends=True)
        _make_hero_obj("Char_Hero_MA1PullTag", bm_tag, col_hero, mat_tag, smooth=True)

    _make_hero_obj("Char_Hero_ZipperTeeth", bm_zip, col_hero, mat_metal, smooth=False)


def _build_hero_sneaker_laces(deps, char_obj, col_hero):
    mat_lace = _make_pbr_mat("Hero_Shoelace_Mat", (0.91, 0.89, 0.88), roughness=0.70, sheen=0.10)
    bm = bmesh.new()

    def snap_front_shoe(x, y):
        hit = _raycast_char(deps, char_obj, (x, y - 0.14, 0.28), (0.0, 0.55, -0.835))
        if hit and 0.018 <= hit[0].z <= 0.14 and -0.35 <= hit[0].y <= -0.18:
            return hit[0] + hit[1] * 0.0022
        return None

    cx_f, y0_f, y1_f, wh_f = 0.044, -0.308, -0.238, 0.017
    for k in range(5):
        u0 = k / 5.0
        u1 = (k + 0.65) / 5.0
        ya = y0_f + (y1_f - y0_f) * u0
        yb = y0_f + (y1_f - y0_f) * u1
        for s1, s2 in [(-1.0, 1.0), (1.0, -1.0)]:
            pa = snap_front_shoe(cx_f + s1 * wh_f, ya)
            pb = snap_front_shoe(cx_f + s2 * wh_f, yb)
            if pa and pb and (pa - pb).length < 0.06:
                pm = snap_front_shoe(cx_f, 0.5 * (ya + yb))
                pts = [pa, pm + Vector((0, -0.002, 0.002)) if pm else 0.5 * (pa + pb), pb]
                _loft_tube(bm, pts, 0.0020, radial_segs=6, cap_ends=True)

    def snap_back_shoe(x, z):
        hit = _raycast_char(deps, char_obj, (x, -0.30, z), (0.0, 1.0, 0.0))
        if hit and 0.14 <= hit[0].y <= 0.32 and 0.04 <= hit[0].z <= 0.21:
            return hit[0] + hit[1] * 0.0022
        return None

    cx_b, z0_b, z1_b, wh_b = -0.076, 0.078, 0.165, 0.016
    for k in range(5):
        u0 = k / 5.0
        u1 = (k + 0.65) / 5.0
        za = z0_b + (z1_b - z0_b) * u0
        zb = z0_b + (z1_b - z0_b) * u1
        for s1, s2 in [(-1.0, 1.0), (1.0, -1.0)]:
            pa = snap_back_shoe(cx_b + s1 * wh_b, za)
            pb = snap_back_shoe(cx_b + s2 * wh_b, zb)
            if pa and pb and (pa - pb).length < 0.06:
                pm = snap_back_shoe(cx_b, 0.5 * (za + zb))
                pts = [pa, pm + Vector((0, -0.002, 0.0)) if pm else 0.5 * (pa + pb), pb]
                _loft_tube(bm, pts, 0.0019, radial_segs=6, cap_ends=True)

    _make_hero_obj("Char_Hero_Shoelaces", bm, col_hero, mat_lace, smooth=True)


def _make_backdrop_v4(col):
    """Expanded 8.5m radius crimson cyclorama so even long 96mm front cameras stay strictly inside the stage!"""
    mat = bpy.data.materials.new("Backdrop_Crimson_Studio")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (650, 0)
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.location = (430, 0)
    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (120, 260)

    bsdf_indirect = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf_indirect.location = (120, 40)
    bsdf_indirect.inputs["Base Color"].default_value = (0.20, 0.18, 0.18, 1.0)
    bsdf_indirect.inputs["Roughness"].default_value = 0.94

    bsdf_cam = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf_cam.location = (120, -240)
    bsdf_cam.inputs["Base Color"].default_value = (0.58, 0.0036, 0.0050, 1.0)
    bsdf_cam.inputs["Roughness"].default_value = 0.96
    if "Specular IOR Level" in bsdf_cam.inputs:
        bsdf_cam.inputs["Specular IOR Level"].default_value = 0.02

    nt.links.new(lp.outputs["Is Camera Ray"], mix_sh.inputs["Fac"])
    nt.links.new(bsdf_indirect.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(bsdf_cam.outputs["BSDF"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    bm = bmesh.new()
    nu, nv = 64, 24
    rings = []
    for j in range(1, nv):
        vn = j / float(nv - 1)
        if vn < 0.48:
            r = 7.40 * (vn / 0.48)
            z = 0.0
        elif vn < 0.72:
            ang_c = ((vn - 0.48) / 0.24) * math.pi * 0.5
            r = 7.40 + 1.10 * math.sin(ang_c)
            z = 1.10 * (1.0 - math.cos(ang_c))
        else:
            r = 8.50
            z = 1.10 + 6.50 * ((vn - 0.72) / 0.28)
        rings.append([Vector((r * math.cos(2.0 * math.pi * i / nu), r * math.sin(2.0 * math.pi * i / nu), z)) for i in range(nu)])

    b_rings = [[bm.verts.new(p) for p in r] for r in rings]
    c_v = bm.verts.new(Vector((0.0, 0.0, 0.0)))
    for i in range(nu):
        i2 = (i + 1) % nu
        bm.faces.new((c_v, b_rings[0][i], b_rings[0][i2]))
    for j in range(len(b_rings) - 1):
        r0, r1 = b_rings[j], b_rings[j + 1]
        for i in range(nu):
            i2 = (i + 1) % nu
            bm.faces.new((r0[i], r0[i2], r1[i2], r1[i]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Studio_Cyclorama_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new("Studio_Cyclorama", mesh)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    mod = obj.modifiers.new("Subsurf", "SUBSURF")
    mod.levels = 1
    mod.render_levels = 1
    return obj


def _setup_lighting_v4(col, head_y=-0.18):
    def add_area(name, loc, target, energy, sx, sy, col_rgb=(1.0, 1.0, 1.0)):
        ld = bpy.data.lights.new(name + "_Light", type="AREA")
        ld.shape = "RECTANGLE"
        ld.size = sx
        ld.size_y = sy
        ld.energy = energy
        ld.color = col_rgb
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        col.objects.link(lo)
        _aim_object_at(lo, target)
        return lo

    add_area("Key_TopFrontLeft", (-1.85, head_y - 2.45, 2.55), (0.0, head_y, 1.15), 86.0, 1.15, 1.55, (1.0, 0.96, 0.92))
    add_area("Fill_FrontRight", (2.25, head_y - 2.35, 1.00), (0.0, head_y, 0.90), 22.0, 2.4, 2.4, (0.94, 0.97, 1.0))
    add_area("Rim_BackRight", (1.65, head_y + 1.80, 2.15), (0.0, head_y, 1.25), 95.0, 0.35, 2.3, (1.0, 0.95, 0.90))
    add_area("Rim_BackLeft", (-1.65, head_y + 1.75, 1.95), (0.0, head_y, 1.15), 82.0, 0.35, 2.2, (0.97, 0.96, 1.0))
    add_area("Hair_Kicker_Top", (0.12, head_y - 0.30, 2.80), (0.0, head_y, 1.70), 65.0, 0.65, 0.65, (1.0, 0.97, 0.93))
    add_area("Backdrop_Wash", (0.0, 1.20, 3.00), (0.0, 7.60, 1.80), 220.0, 5.5, 4.0, (1.0, 0.92, 0.90))


def _setup_cameras_v4(col, head_cx=0.0, head_y=-0.18):
    cams = {}

    def add_cam(name, loc, target, lens=80.0, res=(1200, 1600)):
        cd = bpy.data.cameras.new(name + "_Data")
        cd.lens = lens
        cd.clip_start = 0.05
        cd.clip_end = 40.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        col.objects.link(co)
        _aim_object_at(co, target)
        cams[name] = (co, res)
        return co

    # Placed at y = head_y - 5.15 = -5.33 (well inside the r=8.50m cyclorama!) at 96mm lens matching flat poster!
    add_cam("cam_front_match", (head_cx, head_y - 5.15, 0.915), (head_cx, head_y, 0.915), lens=96.0, res=(1080, 1920))
    add_cam("cam_three_quarter", (-2.25, head_y - 2.85, 1.08), (0.02, head_y, 0.92), lens=72.0, res=(1320, 1600))
    add_cam("cam_macro_head", (head_cx - 0.24, head_y - 0.86, 1.65), (head_cx, head_y, 1.645), lens=105.0, res=(1350, 1350))
    add_cam("cam_macro_upper", (0.76, head_y - 1.48, 1.22), (0.02, head_y, 1.15), lens=75.0, res=(1400, 1200))
    add_cam("cam_macro_shoes", (-0.65, head_y - 1.32, 0.34), (-0.02, head_y, 0.20), lens=75.0, res=(1400, 1150))
    add_cam("cam_rear_three_quarter", (2.05, head_y + 2.80, 1.22), (0.0, head_y, 0.96), lens=70.0, res=(1200, 1600))
    return cams


def main():
    t0 = time.time()
    pbr_obj_path = "/workspace/ai3d_out/shakyamuni_pbr.obj"
    raw_glb_path = "/workspace/ai3d_out/shakyamuni_raw_shape.glb"
    out_dir = os.environ.get("CHAR_OUT_DIR", "/tmp/hy3d_insp_v4")
    samples = int(os.environ.get("CHAR_SAMPLES", "48"))
    res_scale = float(os.environ.get("CHAR_SCALE", "0.70"))
    export_glb = os.environ.get("CHAR_EXPORT_GLB", "0") == "1"
    os.makedirs(out_dir, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    bpy.ops.wm.obj_import(filepath=pbr_obj_path)
    obj_pbr = [o for o in scene.objects if o.type == "MESH"][0]
    obj_pbr.name = "Shakyamuni_Character"

    bpy.ops.import_scene.gltf(filepath=raw_glb_path)
    obj_raw = [o for o in scene.objects if o.type == "MESH" and o != obj_pbr][0]
    obj_raw.name = "Shakyamuni_HighResTarget"

    bm = bmesh.new()
    bm.from_mesh(obj_pbr.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bm.normal_update()
    bm.to_mesh(obj_pbr.data)
    bm.free()
    for p in obj_pbr.data.polygons:
        p.use_smooth = True

    pmin, pmax = _world_bbox([obj_pbr])
    scale_f = 1.83 / max(1e-4, pmax.z - pmin.z)
    for o in (obj_pbr, obj_raw):
        o.scale = (scale_f, scale_f, scale_f)
    bpy.context.view_layer.update()

    pmin2, pmax2 = _world_bbox([obj_pbr])
    z_off = -pmin2.z
    head_xs = [(obj_pbr.matrix_world @ v.co).x for v in obj_pbr.data.vertices if 1.56 <= ((obj_pbr.matrix_world @ v.co).z + z_off) <= 1.72]
    head_cx = 0.5 * (min(head_xs) + max(head_xs))
    cy = 0.5 * (pmin2.y + pmax2.y)
    obj_pbr.location = Vector((-head_cx, -cy, z_off))

    rmin2, rmax2 = _world_bbox([obj_raw])
    r_z_off = -rmin2.z
    r_xs = [(obj_raw.matrix_world @ v.co).x for v in obj_raw.data.vertices if 1.56 <= ((obj_raw.matrix_world @ v.co).z + r_z_off) <= 1.72]
    r_head_cx = 0.5 * (min(r_xs) + max(r_xs))
    r_cy = 0.5 * (rmin2.y + rmax2.y)
    obj_raw.location = Vector((-r_head_cx, -r_cy, r_z_off))
    bpy.context.view_layer.update()

    sub = obj_pbr.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = 1
    sub.render_levels = 1
    sh = obj_pbr.modifiers.new("Shrinkwrap", "SHRINKWRAP")
    sh.target = obj_raw
    sh.wrap_method = "NEAREST_SURFACEPOINT"
    cs = obj_pbr.modifiers.new("CorrectiveSmooth", "CORRECTIVE_SMOOTH")
    cs.factor = 0.25
    cs.iterations = 2

    bpy.context.view_layer.objects.active = obj_pbr
    for m in ("Subsurf", "Shrinkwrap", "CorrectiveSmooth"):
        bpy.ops.object.modifier_apply(modifier=m)
    bpy.data.objects.remove(obj_raw, do_unlink=True)
    bpy.ops.object.select_all(action="DESELECT")
    obj_pbr.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.context.view_layer.update()

    head_pts = [v.co for v in obj_pbr.data.vertices if 1.59 <= v.co.z <= 1.71 and v.co.y < -0.04]
    cx_head = 0.5 * (min(p.x for p in head_pts) + max(p.x for p in head_pts))
    cy_head = 0.5 * (min(p.y for p in head_pts) + max(p.y for p in head_pts))
    print(f"HEAD_CENTER: X={cx_head:.4f} Y={cy_head:.4f}")

    # Grab raw albedo numpy pixel buffer cleanly BEFORE enhancing so landmark detection & texture healer share exact raw coords
    mat0 = obj_pbr.material_slots[0].material
    tex0 = [n.image for n in mat0.node_tree.nodes if n.type == "TEX_IMAGE" and "rough" not in n.image.name.lower() and "metal" not in n.image.name.lower()][0]
    px_raw0 = np.array(tex0.pixels[:], dtype=np.float32).reshape((tex0.size[1], tex0.size[0], 4))[:, :, :3].copy()

    deps0 = bpy.context.evaluated_depsgraph_get()
    face_lm = _detect_face_landmarks(deps0, obj_pbr, px_raw0, cx_head)

    img_4k, img_reg, px_raw = _enhance_textures_and_regions(obj_pbr, out_dir, cx_head, face_lm)
    _upgrade_character_shader_v4(obj_pbr, img_4k, img_reg)

    col_hero = bpy.data.collections.new("Hero_MicroDetails")
    scene.collection.children.link(col_hero)
    _build_hero_hair_curls(obj_pbr, px_raw, col_hero, cx_head)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    _build_hero_face_details(deps, obj_pbr, face_lm, col_hero, cx_head)
    _build_hero_mala_and_drawstrings(deps, obj_pbr, col_hero, cx_head)
    _build_hero_backpack_and_zippers(deps, obj_pbr, col_hero, cx_head)
    _build_hero_sneaker_laces(deps, obj_pbr, col_hero)

    col_studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(col_studio)
    _make_backdrop_v4(col_studio)
    _setup_lighting_v4(col_studio, head_y=cy_head)
    cams = _setup_cameras_v4(col_studio, head_cx=cx_head, head_y=cy_head)

    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")
    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 8
    scene.render.use_persistent_data = False

    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.16, 0.14, 0.14, 1.0)
        bg.inputs["Strength"].default_value = 0.22

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.26

    if export_glb:
        bpy.ops.object.select_all(action="DESELECT")
        for o in [obj_pbr] + list(col_hero.objects):
            o.select_set(True)
        bpy.ops.export_scene.gltf(
            filepath=os.path.join(out_dir, "shakyamuni_final.glb"),
            use_selection=True,
            export_format="GLB",
        )
        print("GLB_EXPORT_OK")

    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "shakyamuni_hy3d_v4.blend"))
    for name, (co, (rw, rh)) in cams.items():
        scene.camera = co
        scene.render.resolution_x = max(128, int(rw * res_scale))
        scene.render.resolution_y = max(128, int(rh * res_scale))
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = os.path.join(out_dir, f"{name}.png")
        bpy.ops.render.render(write_still=True)
        print("RENDER_OK:", name)
    print(f"DONE in {time.time() - t0:.2f}s")


if __name__ == "__main__":
    main()
