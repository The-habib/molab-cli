import os
import math
import bpy
import numpy as np


# Exact 5x7 crisp geometric stroke glyphs for razor-sharp industrial stencils without font dependencies!
_GLYPHS = {
    "V": [((0.0, 0.0), (0.5, 1.0)), ((1.0, 0.0), (0.5, 1.0))],
    "I": [((0.5, 0.0), (0.5, 1.0)), ((0.2, 0.0), (0.8, 0.0)), ((0.2, 1.0), (0.8, 1.0))],
    "K": [((0.1, 0.0), (0.1, 1.0)), ((0.9, 0.0), (0.15, 0.55)), ((0.35, 0.42), (0.95, 1.0))],
    "T": [((0.0, 0.0), (1.0, 0.0)), ((0.5, 0.0), (0.5, 1.0))],
    "O": [((0.15, 0.1), (0.85, 0.1)), ((0.85, 0.1), (0.85, 0.9)), ((0.85, 0.9), (0.15, 0.9)), ((0.15, 0.9), (0.15, 0.1))],
    "R": [((0.1, 0.0), (0.1, 1.0)), ((0.1, 0.0), (0.8, 0.0)), ((0.8, 0.0), (0.8, 0.5)), ((0.8, 0.5), (0.1, 0.5)), ((0.45, 0.5), (0.9, 1.0))],
    "H": [((0.1, 0.0), (0.1, 1.0)), ((0.9, 0.0), (0.9, 1.0)), ((0.1, 0.5), (0.9, 0.5))],
    "S": [((0.9, 0.1), (0.15, 0.1)), ((0.15, 0.1), (0.15, 0.5)), ((0.15, 0.5), (0.85, 0.5)), ((0.85, 0.5), (0.85, 0.9)), ((0.85, 0.9), (0.1, 0.9))],
    "-": [((0.15, 0.5), (0.85, 0.5))],
    "0": [((0.15, 0.05), (0.85, 0.05)), ((0.85, 0.05), (0.85, 0.95)), ((0.85, 0.95), (0.15, 0.95)), ((0.15, 0.95), (0.15, 0.05)), ((0.2, 0.85), (0.8, 0.15))],
    "7": [((0.1, 0.05), (0.9, 0.05)), ((0.9, 0.05), (0.35, 1.0))],
    "G": [((0.88, 0.15), (0.88, 0.05)), ((0.88, 0.05), (0.12, 0.05)), ((0.12, 0.05), (0.12, 0.95)), ((0.12, 0.95), (0.88, 0.95)), ((0.88, 0.95), (0.88, 0.52)), ((0.88, 0.52), (0.48, 0.52))],
    " ": [],
}


def _draw_segment(img, p0, p1, color, thickness=3.0):
    H, W = img.shape[:2]
    x0, y0 = p0
    x1, y1 = p1
    xmin = max(0, int(math.floor(min(x0, x1) - thickness - 2)))
    xmax = min(W - 1, int(math.ceil(max(x0, x1) + thickness + 2)))
    ymin = max(0, int(math.floor(min(y0, y1) - thickness - 2)))
    ymax = min(H - 1, int(math.ceil(max(y0, y1) + thickness + 2)))
    if xmax <= xmin or ymax <= ymin:
        return
    yy, xx = np.mgrid[ymin:ymax + 1, xmin:xmax + 1]
    vx, vy = x1 - x0, y1 - y0
    l2 = vx * vx + vy * vy
    if l2 < 1e-6:
        dist = np.hypot(xx - x0, yy - y0)
    else:
        t = np.clip(((xx - x0) * vx + (yy - y0) * vy) / l2, 0.0, 1.0)
        dist = np.hypot(xx - (x0 + t * vx), yy - (y0 + t * vy))
    alpha = np.clip((thickness * 0.5 + 0.8 - dist) / 1.4, 0.0, 1.0)[..., None]
    col = np.array(color, dtype=np.float32)
    img[ymin:ymax + 1, xmin:xmax + 1] = img[ymin:ymax + 1, xmin:xmax + 1] * (1.0 - alpha) + col * alpha


def _draw_text(img, text, x0, y0, char_w, char_h, spacing, color, thickness=3.5):
    cx = x0
    for ch in text:
        segs = _GLYPHS.get(ch.upper(), [])
        for (a0, b0), (a1, b1) in segs:
            _draw_segment(
                img,
                (cx + a0 * char_w, y0 - b0 * char_h),
                (cx + a1 * char_w, y0 - b1 * char_h),
                color,
                thickness=thickness,
            )
        cx += char_w + spacing


def _draw_rect(img, x0, y0, x1, y1, color, fill=True, thickness=3.0):
    H, W = img.shape[:2]
    xa, xb = max(0, int(min(x0, x1))), min(W, int(max(x0, x1)))
    ya, yb = max(0, int(min(y0, y1))), min(H, int(max(y0, y1)))
    if fill:
        if xb > xa and yb > ya:
            img[ya:yb, xa:xb] = np.array(color, dtype=np.float32)
    else:
        _draw_segment(img, (x0, y0), (x1, y0), color, thickness)
        _draw_segment(img, (x1, y0), (x1, y1), color, thickness)
        _draw_segment(img, (x1, y1), (x0, y1), color, thickness)
        _draw_segment(img, (x0, y1), (x0, y0), color, thickness)


def _save_np_image(name, arr_srgb, filepath):
    H, W = arr_srgb.shape[:2]
    img = bpy.data.images.new(name, width=W, height=H, alpha=False)
    img.colorspace_settings.name = "sRGB"
    rgba = np.ones((H, W, 4), dtype=np.float32)
    rgba[..., :3] = np.clip(arr_srgb, 0.0, 1.0)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = filepath
    img.file_format = "PNG"
    img.save()
    return img


def generate_decal_textures(out_dir):
    """
    Create crisp 1024x1024 industrial decal textures directly matching VIKTOR HS-070 concept sheet:
      1) front_drum_decal.png  (Orange body + White stripe + VIKTOR / HS-070 + wireframe icon + hairlines)
      2) rear_drum_decal.png   (Tilted White top / Orange bottom + staggered perforated vent slots + G module)
      3) head_dial_decal.png   (White circular cheek dial + forward orange arrow + radial compass ticks)
    """
    os.makedirs(out_dir, exist_ok=True)
    orange_srgb = np.array([224 / 255.0, 102 / 255.0, 32 / 255.0], dtype=np.float32)
    white_srgb = np.array([234 / 255.0, 231 / 255.0, 224 / 255.0], dtype=np.float32)
    dark_srgb = np.array([26 / 255.0, 26 / 255.0, 28 / 255.0], dtype=np.float32)
    mid_srgb = np.array([92 / 255.0, 92 / 255.0, 96 / 255.0], dtype=np.float32)

    S = 1024
    yy, xx = np.mgrid[0:S, 0:S]

    # === 1. FRONT SHOULDER DRUM DECAL ("VIKTOR HS-070") ===
    # Note: row 0 = bottom (v=0) in Blender Image pixels!
    front = np.empty((S, S, 3), dtype=np.float32)
    front[:] = orange_srgb
    # Horizontal Cream-White stripe across slight below center (v ~ 0.42..0.52)
    front[int(S * 0.415):int(S * 0.515), :] = white_srgb
    # Minimal dark schematic box icon left of title + bold VIKTOR + HS-070 (centered nicely above stripe)
    _draw_rect(front, S * 0.25, S * 0.57, S * 0.36, S * 0.69, dark_srgb, fill=False, thickness=2.2)
    _draw_segment(front, (S * 0.27, S * 0.61), (S * 0.34, S * 0.65), dark_srgb, thickness=2.2)
    _draw_segment(front, (S * 0.27, S * 0.66), (S * 0.31, S * 0.66), dark_srgb, thickness=2.0)
    _draw_segment(front, (S * 0.31, S * 0.66), (S * 0.34, S * 0.59), dark_srgb, thickness=2.0)
    # Bold VIKTOR + HS-070 above white stripe (note top=high row in Blender image!)
    _draw_text(front, "VIKTOR", S * 0.39, S * 0.695, char_w=34, char_h=48, spacing=14, color=dark_srgb, thickness=8.0)
    _draw_text(front, "HS-070", S * 0.40, S * 0.615, char_w=17, char_h=24, spacing=8, color=dark_srgb, thickness=4.2)
    # Lower subtle schematic hairlines & micro-dots (matching SADDLE DETAIL lower panel!)
    _draw_segment(front, (S * 0.22, S * 0.27), (S * 0.72, S * 0.27), dark_srgb, thickness=2.2)
    _draw_segment(front, (S * 0.26, S * 0.245), (S * 0.54, S * 0.245), dark_srgb, thickness=1.6)
    _draw_rect(front, S * 0.62, S * 0.255, S * 0.65, S * 0.285, dark_srgb, fill=False, thickness=2.2)
    # Subtle faint alignment marks on left of white band
    _draw_text(front, "HS-070", S * 0.16, S * 0.478, char_w=10, char_h=14, spacing=4, color=dark_srgb, thickness=2.6)
    # Perimeter rim ticks along R=0.455*S
    rc_d = np.hypot(xx - S * 0.5, yy - S * 0.5)
    for k in range(24):
        ang = 2.0 * math.pi * k / 24.0
        _draw_segment(
            front,
            (S * 0.5 + math.cos(ang) * S * 0.435, S * 0.5 + math.sin(ang) * S * 0.435),
            (S * 0.5 + math.cos(ang) * S * 0.455, S * 0.5 + math.sin(ang) * S * 0.455),
            dark_srgb, thickness=2.0,
        )
    img_front = _save_np_image("Horse_FrontDrum_Decal", front, os.path.join(out_dir, "front_drum_decal.png"))

    # === 2. REAR HAUNCH DRUM DECAL (White Top / Orange Bottom + Dot-Matrix Vent Grid + G Stencil) ===
    rear = np.empty((S, S, 3), dtype=np.float32)
    # Seam slopes gently upward from front-left (v=0.40) to back-right (v=0.58)
    seam_v = S * (0.39 + 0.18 * (xx / float(S)))
    is_top = yy > seam_v
    rear[is_top] = white_srgb
    rear[~is_top] = orange_srgb
    # Thin dark seam border line + crisp accent parallel hairline above seam
    seam_mask = np.abs(yy - seam_v) < 2.2
    rear[seam_mask] = mid_srgb
    _draw_segment(rear, (0, S * 0.425), (S, S * 0.605), dark_srgb, thickness=2.0)

    # Staggered diagonal rectangular cooling grid holes left-center (tilted parallel to seam!)
    slope_ang = math.atan(0.18)
    ca, sa = math.cos(slope_ang), math.sin(slope_ang)
    for row_i, h_box in [(0, 12.0), (1, 10.0), (2, 5.5), (3, 4.5)]:
        for col_i in range(9):
            u_g = S * (0.21 + col_i * 0.032)
            v_g = S * (0.50 + row_i * 0.034) + (u_g - S * 0.35) * 0.18
            _draw_rect(rear, u_g - 7, v_g - h_box * 0.5, u_g + 7, v_g + h_box * 0.5, dark_srgb, fill=True)

    # Crisp G technical module frame right-of-grid on upper white zone
    _draw_rect(rear, S * 0.56, S * 0.59, S * 0.69, S * 0.75, dark_srgb, fill=False, thickness=3.5)
    _draw_rect(rear, S * 0.575, S * 0.605, S * 0.675, S * 0.735, dark_srgb, fill=False, thickness=1.8)
    _draw_text(rear, "G", S * 0.595, S * 0.715, char_w=54, char_h=68, spacing=8, color=dark_srgb, thickness=8.0)
    # Two small orange square status tabs beside G box
    _draw_rect(rear, S * 0.72, S * 0.68, S * 0.75, S * 0.71, orange_srgb, fill=True)
    _draw_rect(rear, S * 0.72, S * 0.62, S * 0.75, S * 0.65, orange_srgb, fill=True)
    img_rear = _save_np_image("Horse_RearDrum_Decal", rear, os.path.join(out_dir, "rear_drum_decal.png"))

    # === 3. HEAD TEMPLE DIAL DECAL ===
    D = 512
    dial = np.empty((D, D, 3), dtype=np.float32)
    dial[:] = white_srgb
    dc = D * 0.5
    for k in range(12):
        ang = 2.0 * math.pi * k / 12.0
        r0 = D * (0.28 if k % 3 == 0 else 0.36)
        r1 = D * 0.45
        _draw_segment(dial, (dc + math.cos(ang) * r0, dc + math.sin(ang) * r0), (dc + math.cos(ang) * r1, dc + math.sin(ang) * r1), dark_srgb, thickness=4.5 if k % 3 == 0 else 2.5)
    # Forward V-chevron & crisp orange calibration hand matching HEAD DETAIL!
    _draw_segment(dial, (dc - 36, dc + 88), (dc - 8, dc + 32), dark_srgb, thickness=7.0)
    _draw_segment(dial, (dc - 8, dc + 32), (dc + 22, dc + 84), dark_srgb, thickness=7.0)
    _draw_segment(dial, (dc - 72, dc - 12), (dc + 62, dc + 28), orange_srgb, thickness=7.5)
    _draw_segment(dial, (dc + 22, dc - 78), (dc - 14, dc + 8), dark_srgb, thickness=4.2)
    img_dial = _save_np_image("Horse_HeadDial_Decal", dial, os.path.join(out_dir, "head_dial_decal.png"))

    print("HORSE_DECALS_OK")
    return {"front_drum": img_front, "rear_drum": img_rear, "head_dial": img_dial}


def _make_industrial_mat(name, base_color, roughness=0.45, metallic=0.10, coat=0.08, bump_scale=280.0, bump_str=0.06, tex_img=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Coat Weight" in bsdf.inputs and coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.25

    if tex_img is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = tex_img
        tex.image.colorspace_settings.name = "sRGB"
        tex.location = (-360, 200)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)

    # Fine powdercoat / anodized bead-blast micro-grain
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-600, -180)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = bump_scale
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.62
    noise.location = (-400, -180)
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_str
    bump.inputs["Distance"].default_value = 0.0004
    bump.location = (-180, -180)
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def build_horse_materials(decal_dir):
    decals = generate_decal_textures(decal_dir)
    mats = {}

    # 1. Matte industrial slate-gray structural shell (deeper titanium composite slate matching concept sheet!)
    mats["shell_gray"] = _make_industrial_mat(
        "Mat_Shell_Gray", base_color=(0.105, 0.110, 0.120), roughness=0.46, metallic=0.22, coat=0.06, bump_scale=320.0, bump_str=0.05
    )
    # Dark cranial cap / deep grey frame plates
    mats["shell_dark_gray"] = _make_industrial_mat(
        "Mat_Shell_DarkGray", base_color=(0.065, 0.068, 0.075), roughness=0.44, metallic=0.25, coat=0.08, bump_scale=340.0, bump_str=0.05
    )
    # 2. Matte industrial accent orange (#D15F1A -> linear ~ (0.645, 0.114, 0.007))
    mats["accent_orange"] = _make_industrial_mat(
        "Mat_Accent_Orange", base_color=(0.645, 0.114, 0.007), roughness=0.40, metallic=0.08, coat=0.14, bump_scale=280.0, bump_str=0.04
    )
    # Warm burnt copper-orange inner ear comms groove
    mats["copper_ear"] = _make_industrial_mat(
        "Mat_Ear_Copper", base_color=(0.36, 0.055, 0.012), roughness=0.32, metallic=0.72, coat=0.18, bump_scale=420.0, bump_str=0.04
    )
    # 3. Matte cream-white utility panel
    mats["utility_white"] = _make_industrial_mat(
        "Mat_Utility_White", base_color=(0.76, 0.74, 0.70), roughness=0.42, metallic=0.04, coat=0.08, bump_scale=280.0, bump_str=0.04
    )
    # 4. Anodized matte-black metal frame & joints
    mats["frame_black"] = _make_industrial_mat(
        "Mat_Frame_Black", base_color=(0.020, 0.021, 0.025), roughness=0.34, metallic=0.86, coat=0.05, bump_scale=450.0, bump_str=0.05
    )
    # Brushed gunmetal steel (hydraulic barrels, inner chassis plates, clevises)
    mats["gunmetal"] = _make_industrial_mat(
        "Mat_Gunmetal_Steel", base_color=(0.095, 0.100, 0.112), roughness=0.30, metallic=0.92, coat=0.0, bump_scale=500.0, bump_str=0.04
    )
    # 5. Chrome stainless steel (piston rods, hex socket cap screws, pins)
    mats["chrome"] = _make_industrial_mat(
        "Mat_Chrome_Steel", base_color=(0.80, 0.82, 0.85), roughness=0.13, metallic=0.98, coat=0.0, bump_scale=700.0, bump_str=0.01
    )
    # Red anodized quick-disconnect umbilical plug
    mats["red_anodized"] = _make_industrial_mat(
        "Mat_Red_Anodized", base_color=(0.48, 0.022, 0.015), roughness=0.26, metallic=0.88, coat=0.12, bump_scale=400.0, bump_str=0.03
    )
    # 6. Vulcanized rubber hoof sole & bumper
    mats["rubber"] = _make_industrial_mat(
        "Mat_Hoof_Rubber", base_color=(0.012, 0.012, 0.014), roughness=0.84, metallic=0.0, coat=0.0, bump_scale=600.0, bump_str=0.10
    )

    # 7. Decal-mapped Hero Drum & Head Dial Materials
    mats["front_drum_decal"] = _make_industrial_mat(
        "Mat_FrontDrum_Decal", (1, 1, 1), roughness=0.40, metallic=0.08, coat=0.14, bump_scale=280.0, bump_str=0.04, tex_img=decals["front_drum"]
    )
    mats["rear_drum_decal"] = _make_industrial_mat(
        "Mat_RearDrum_Decal", (1, 1, 1), roughness=0.42, metallic=0.06, coat=0.10, bump_scale=280.0, bump_str=0.04, tex_img=decals["rear_drum"]
    )
    mats["head_dial_decal"] = _make_industrial_mat(
        "Mat_HeadDial_Decal", (1, 1, 1), roughness=0.38, metallic=0.04, coat=0.12, bump_scale=300.0, bump_str=0.03, tex_img=decals["head_dial"]
    )

    # 8. Braided Reinforced Orange/Red Harness Sheathing (3D helical weave bump + bi-color strands!)
    mat_cab = bpy.data.materials.new("Mat_Braided_Cable")
    mat_cab.use_nodes = True
    nt = mat_cab.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = 0.48
    bsdf.inputs["Metallic"].default_value = 0.08
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = 0.20
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-720, 0)
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "DIAGONAL"
    wave.wave_profile = "SIN"
    wave.inputs["Scale"].default_value = 38.0
    wave.inputs["Distortion"].default_value = 1.6
    wave.inputs["Detail"].default_value = 3.0
    wave.location = (-500, 100)
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    mix_c = nt.nodes.new("ShaderNodeMix")
    mix_c.data_type = "RGBA"
    mix_c.inputs[6].default_value = (0.34, 0.016, 0.010, 1.0)
    mix_c.inputs[7].default_value = (0.68, 0.095, 0.015, 1.0)
    mix_c.location = (-260, 120)
    nt.links.new(wave.outputs["Fac"], mix_c.inputs[0])
    nt.links.new(mix_c.outputs[2], bsdf.inputs["Base Color"])
    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = 0.28
    bmp.inputs["Distance"].default_value = 0.0012
    bmp.location = (-260, -140)
    nt.links.new(wave.outputs["Fac"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    mats["cable_red"] = mat_cab

    # 9. Coated Optical Sensor Glass & Warm Optic Glow Core
    mat_lens = bpy.data.materials.new("Mat_Optic_Lens")
    mat_lens.use_nodes = True
    bsdf_l = mat_lens.node_tree.nodes.get("Principled BSDF")
    bsdf_l.inputs["Base Color"].default_value = (0.04, 0.08, 0.11, 1.0)
    bsdf_l.inputs["Roughness"].default_value = 0.03
    bsdf_l.inputs["IOR"].default_value = 1.62
    if "Transmission Weight" in bsdf_l.inputs:
        bsdf_l.inputs["Transmission Weight"].default_value = 0.85
    if "Coat Weight" in bsdf_l.inputs:
        bsdf_l.inputs["Coat Weight"].default_value = 0.65
    mats["optic_glass"] = mat_lens

    mat_led = bpy.data.materials.new("Mat_Sensor_OpticGlow")
    mat_led.use_nodes = True
    bsdf_e = mat_led.node_tree.nodes.get("Principled BSDF")
    bsdf_e.inputs["Base Color"].default_value = (0.95, 0.38, 0.06, 1.0)
    if "Emission Color" in bsdf_e.inputs:
        bsdf_e.inputs["Emission Color"].default_value = (1.0, 0.42, 0.05, 1.0)
        bsdf_e.inputs["Emission Strength"].default_value = 3.2
    mats["optic_glow"] = mat_led

    return mats
