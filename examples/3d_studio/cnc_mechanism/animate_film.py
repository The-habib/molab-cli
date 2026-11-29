"""
Pro 3D Mechanical Showcase Film Generator v2 (1920x1080 @ 30fps, 12.0s / 360 frames)
Fixes over v1:
- Exact local-pivot parenting via explicit Matrix.Translation(-pos) inverse (zero double-offset!)
- 5 dedicated shot cameras (Cam_Shot1..5) bound to timeline markers so NO camera ever teleports,
  eliminating cross-cut shutter blur completely on cut frames (f72, f144, f216, f288)!
- Fast keyframe baking without calling scene.frame_set() 360 times (builds & bakes in seconds!)
- Improved Shot 1 & Shot 3 framing so J-hooks, Row A/B/C hubs, springs, and oval handle shine cleanly
"""

import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
if "/tmp" not in sys.path:
    sys.path.insert(0, "/tmp")

try:
    import build_mechanism_v4c as bm_mod
except ImportError:
    import build_mechanism as bm_mod


# -----------------------------------------------------------------------------
# Motionmaxxing Measured Eases (t in [0..1])
# -----------------------------------------------------------------------------
def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def ease_cruise(t: float) -> float:
    return clamp01(t)


def ease_glide(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 1.7


def ease_soft_land(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3.2


def ease_soft_in_out(t: float) -> float:
    t = clamp01(t)
    return t * t * (3.0 - 2.0 * t)


def ease_accel_exit(t: float) -> float:
    t = clamp01(t)
    return t ** 2.6


def ease_snap_settle(t: float) -> float:
    t = clamp01(t)
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    raw = 1.0 - math.exp(-7.2 * t)
    norm = 1.0 - math.exp(-7.2)
    return raw / norm


def pulse_actuation(f: float, f_start: float, f_hold: float = 10.0, f_down: float = 5.0, f_up: float = 12.0, overshoot: float = 0.0) -> float:
    if f < f_start:
        return 0.0
    dt = f - f_start
    if dt < f_down:
        return ease_snap_settle(dt / f_down)
    dt -= f_down
    if dt < f_hold:
        return 1.0
    dt -= f_hold
    if dt < f_up:
        u = dt / f_up
        base = 1.0 - ease_soft_land(u)
        if overshoot > 0.0:
            base += overshoot * math.exp(-5.0 * u) * math.sin(2.0 * math.pi * u)
        return base
    return 0.0


# -----------------------------------------------------------------------------
# Rigging Helpers (Exact Matrix.Translation(-pos) parent inverse!)
# -----------------------------------------------------------------------------
def make_pivot(name: str, pos: Vector, col) -> bpy.types.Object:
    emp = bpy.data.objects.new(name, None)
    emp.empty_display_type = "PLAIN_AXES"
    emp.empty_display_size = 0.008
    p = Vector(pos)
    emp.location = p
    emp.matrix_world = Matrix.Translation(p)
    bm_mod.link_obj(emp, col)
    return emp


def parent_keep_world(child: bpy.types.Object, parent: bpy.types.Object):
    """Parent a world-space bmesh object to a pivot Empty at parent.location cleanly."""
    if child is None or parent is None:
        return
    p_world = Matrix.Translation(parent.location)
    child.parent = parent
    child.matrix_parent_inverse = p_world.inverted()
    child.matrix_basis = Matrix.Identity(4)


def add_spring_stretch_shapekey(spring_name: str, u: float, v_top: float, v_bot_rest: float, v_bot_stretched: float,
                                z_plane: float, turns: int, coil_r: float, wire_r: float, mats: dict, col,
                                v_anchor_top: float, v_anchor_bot_rest: float, v_anchor_bot_stretched: float):
    obj_rest = bm_mod.make_helical_spring(
        spring_name, u, v_top, v_bot_rest, z_plane, turns, coil_r, wire_r, mats, col,
        v_anchor_top=v_anchor_top, v_anchor_bot=v_anchor_bot_rest
    ) or bpy.data.objects.get(spring_name)
    obj_tmp = bm_mod.make_helical_spring(
        f"{spring_name}_stretched_tmp", u, v_top, v_bot_stretched, z_plane, turns, coil_r, wire_r, mats, col,
        v_anchor_top=v_anchor_top, v_anchor_bot=v_anchor_bot_stretched
    ) or bpy.data.objects.get(f"{spring_name}_stretched_tmp")

    obj_rest.shape_key_add(name="Basis", from_mix=False)
    sk_stretch = obj_rest.shape_key_add(name="Stretched", from_mix=False)
    assert len(obj_rest.data.vertices) == len(obj_tmp.data.vertices), "Spring vertex count mismatch"
    for idx, v in enumerate(obj_tmp.data.vertices):
        sk_stretch.data[idx].co = v.co.copy()
    bpy.data.objects.remove(obj_tmp, do_unlink=True)
    return obj_rest


# -----------------------------------------------------------------------------
# Build & Rig Full Assembly
# -----------------------------------------------------------------------------
def build_rigged_mechanism():
    bm_mod.clear_scene()
    mats = bm_mod.create_materials()

    col_hubs = bm_mod.get_collection("01_Gimbal_Hubs")
    col_bars = bm_mod.get_collection("02_Top_Levers_And_Links")
    col_hinges = bm_mod.get_collection("03_Clevis_Pins_And_Collars")
    col_housings = bm_mod.get_collection("04_Sliders_And_OvalHandle")
    col_chassis = bm_mod.get_collection("05_Springs_And_Chassis")
    col_studio = bm_mod.get_collection("00_Studio_Stage")
    col_rig = bm_mod.get_collection("06_Animation_Rig")

    Z_BACK_BAR = -0.0075
    Z_MID_BAR  = -0.0025
    Z_HUB      = 0.0025
    Z_FRONT    = 0.0065
    Z_WALL     = -0.0240

    uv, du, dv = bm_mod.uv, bm_mod.du, bm_mod.dv

    bm_mod.build_studio_cyclorama_bowl(Z_WALL, mats, col_studio)
    # Disable Anisotropic on all metals (prevents Ngon pole dark artifacts at oblique 3/4 angles)
    # and tune rich satin dark gunmetal contrast against the white cyclorama.
    for m_key, b_dark, b_edge, met in (
        ("gunmetal", (0.016, 0.017, 0.020), (0.058, 0.062, 0.068), 0.74),
        ("gunmetal_dark", (0.007, 0.007, 0.009), (0.028, 0.030, 0.034), 0.70),
        ("spring_steel", (0.028, 0.030, 0.034), (0.105, 0.112, 0.122), 0.84),
        ("pin_steel", (0.022, 0.024, 0.028), (0.092, 0.098, 0.108), 0.82),
    ):
        nt = mats[m_key].node_tree
        for n in nt.nodes:
            if n.type == "BSDF_PRINCIPLED":
                n.inputs["Metallic"].default_value = met
                if "Anisotropic" in n.inputs:
                    n.inputs["Anisotropic"].default_value = 0.0
            elif n.type == "MIX" and n.data_type == "RGBA" and n.blend_type == "MIX":
                n.inputs["A"].default_value = (*b_dark, 1.0)
                n.inputs["B"].default_value = (*b_edge, 1.0)

    # --- 1. Hubs + Pivot Controllers ---
    u_A = [0.0737 + i * 0.0945 for i in range(10)]
    v_A = 0.335
    u_B = [0.5 * (u_A[i] + u_A[i + 1]) for i in range(9)]
    v_B = 0.464
    u_C = u_B[1:8]
    v_C = 0.597

    hub_pivots = {"A": [], "B": [], "C": []}

    for i, ux in enumerate(u_A):
        nm = f"Hub_A{i:02d}"
        bm_mod.make_hub_unit(nm, ux, v_A, Z_HUB, "dual", mats, col_hubs, stem_down=(i in (0, 1, 8, 9)))
        piv = make_pivot(f"Rig_{nm}", uv(ux, v_A, Z_HUB), col_rig)
        for suffix in ("disc", "front_tongue", "rear_boss"):
            parent_keep_world(bpy.data.objects.get(f"{nm}_{suffix}"), piv)
        hub_pivots["A"].append(piv)

    for j, ux in enumerate(u_B):
        nm = f"Hub_B{j:02d}"
        bm_mod.make_hub_unit(nm, ux, v_B, Z_HUB, "dual", mats, col_hubs, stem_down=(j in (0, 8)))
        piv = make_pivot(f"Rig_{nm}", uv(ux, v_B, Z_HUB), col_rig)
        for suffix in ("disc", "front_tongue", "rear_boss"):
            parent_keep_world(bpy.data.objects.get(f"{nm}_{suffix}"), piv)
        hub_pivots["B"].append(piv)

    c_modes = ["c_left", "c_right", "c_left", "dual", "dual", "c_left", "dual"]
    for k, (ux, mode) in enumerate(zip(u_C, c_modes)):
        nm = f"Hub_C{k:02d}"
        bm_mod.make_hub_unit(nm, ux, v_C, Z_HUB, mode, mats, col_hubs, stem_down=False)
        piv = make_pivot(f"Rig_{nm}", uv(ux, v_C, Z_HUB), col_rig)
        for suffix in ("disc", "front_tongue", "rear_boss"):
            parent_keep_world(bpy.data.objects.get(f"{nm}_{suffix}"), piv)
        hub_pivots["C"].append(piv)

    # --- 2. 17 Top Levers + Pivot Controllers ---
    top_specs = [
        (0.2100, 0.2055, 0.655, Z_MID_BAR,  1.0, False),
        (0.2461, 0.2461, 0.450, Z_MID_BAR,  1.0, True),
        (0.2827, 0.2780, 0.450, Z_MID_BAR, -1.0, True),
        (0.3184, 0.3140, 0.655, Z_BACK_BAR, 1.0, False),
        (0.3545, 0.3545, 0.676, Z_MID_BAR,  1.0, True),
        (0.3911, 0.3911, 0.665, Z_BACK_BAR, 1.0, False),
        (0.4268, 0.4255, 0.844, Z_MID_BAR,  1.0, True),
        (0.4624, 0.4520, 0.450, Z_MID_BAR,  1.0, True),
        (0.4966, 0.4982, 0.680, Z_BACK_BAR, 1.0, False),
        (0.5303, 0.5455, 0.450, Z_MID_BAR, -1.0, True),
        (0.5654, 0.5654, 0.665, Z_BACK_BAR, 1.0, False),
        (0.6016, 0.6040, 0.858, Z_MID_BAR,  1.0, True),
        (0.6372, 0.6382, 0.676, Z_MID_BAR, -1.0, True),
        (0.6738, 0.6740, 0.655, Z_BACK_BAR, 1.0, False),
        (0.7095, 0.7160, 0.450, Z_MID_BAR,  1.0, True),
        (0.7456, 0.7495, 0.450, Z_MID_BAR, -1.0, True),
        (0.7827, 0.7830, 0.672, Z_MID_BAR, -1.0, False),
    ]
    lever_pivots = []
    for idx, (us, ub, vb, zb, bias, eye) in enumerate(top_specs):
        nm = f"TopLever_{idx+1:02d}"
        bm_mod.make_top_jhook_bar(nm, us, ub, 0.184, vb, zb, bias, mats, col_bars, end_eye=eye)
        piv = make_pivot(f"Rig_{nm}", uv(us, 0.184, zb), col_rig)
        parent_keep_world(bpy.data.objects.get(f"{nm}_lever"), piv)
        lever_pivots.append(piv)

    # --- 3. Side Linkages, Clevis Hinges & Dumbbell ---
    bm_mod.make_capsule_bar("Link_A0_Upper", uv(u_A[0], 0.338, Z_MID_BAR), uv(u_A[0], 0.450, Z_MID_BAR), du(0.0085), 0.0038, mats["gunmetal"], col_bars)
    bm_mod.make_clevis_axle("Clevis_A0", u_A[0] - 0.004, 0.450, Z_MID_BAR, 0.032, mats, col_hinges, num_washers=3)
    hang_a0 = bm_mod.make_capsule_bar("Link_A0_Hang", uv(u_A[0] - 0.008, 0.450, Z_FRONT - 0.002), uv(u_A[0] - 0.008, 0.730, Z_FRONT - 0.002),
                                      du(0.0098), 0.0042, mats["gunmetal"], col_bars, groove=True, hole_top=du(0.0028), hole_bot=du(0.0026))
    piv_hang_a0 = make_pivot("Rig_Link_A0_Hang", uv(u_A[0] - 0.008, 0.450, Z_FRONT - 0.002), col_rig)
    parent_keep_world(hang_a0, piv_hang_a0)

    bm_mod.make_capsule_bar("Link_A1_Upper", uv(u_A[1], 0.338, Z_MID_BAR), uv(u_A[1], 0.515, Z_MID_BAR), du(0.0085), 0.0038, mats["gunmetal"], col_bars)
    bm_mod.make_clevis_axle("Clevis_A1_Top", u_A[1], 0.450, Z_MID_BAR, 0.022, mats, col_hinges, num_washers=2)
    bm_mod.make_clevis_axle("Clevis_A1_Mid", u_A[1], 0.515, Z_MID_BAR, 0.022, mats, col_hinges, num_washers=2)
    hang_a1 = bm_mod.make_capsule_bar("Link_A1_Hang", uv(u_A[1] - 0.003, 0.515, Z_FRONT - 0.003), uv(u_A[1] - 0.003, 0.728, Z_FRONT - 0.003),
                                      du(0.0098), 0.0042, mats["gunmetal"], col_bars, groove=True, hole_top=du(0.0028), hole_bot=du(0.0032))
    piv_hang_a1 = make_pivot("Rig_Link_A1_Hang", uv(u_A[1] - 0.003, 0.515, Z_FRONT - 0.003), col_rig)
    parent_keep_world(hang_a1, piv_hang_a1)

    bm_mod.make_capsule_bar("Link_C0_UpperStem", uv(u_B[1], 0.600, Z_MID_BAR), uv(u_B[1], 0.675, Z_MID_BAR), du(0.0085), 0.004, mats["gunmetal"], col_bars)
    c0_flange_t = bm_mod.make_beveled_box("Link_C0_TopFlange", uv(u_B[1], 0.676, Z_MID_BAR + 0.001), (du(0.044), dv(0.008), 0.008), mats["gunmetal"], col_bars, bevel_w=0.00035)
    c0_waist = bm_mod.make_capsule_bar("Link_C0_Waist", uv(u_B[1], 0.676, Z_MID_BAR), uv(u_B[1], 0.768, Z_MID_BAR), du(0.0095), 0.0045, mats["gunmetal"], col_bars)
    c0_knuckle = bm_mod.make_cylinder("Link_C0_Knuckle", uv(u_B[1], 0.720, Z_MID_BAR + 0.001), du(0.0092), 0.0065, "Z", mats["pin_steel"], col_hinges, segments=32, bevel_w=0.0004, bore_radius=du(0.0032))
    c0_flange_b = bm_mod.make_beveled_box("Link_C0_BotTFoot", uv(u_B[1], 0.768, Z_MID_BAR + 0.001), (du(0.044), dv(0.0085), 0.009), mats["gunmetal"], col_bars, bevel_w=0.00038)
    piv_c0_foot = make_pivot("Rig_Link_C0_Foot", uv(u_B[1], 0.676, Z_MID_BAR), col_rig)
    for o in (c0_flange_t, c0_waist, c0_knuckle, c0_flange_b):
        parent_keep_world(o, piv_c0_foot)

    bm_mod.make_clevis_axle("Clevis_A2", u_A[2], 0.450, Z_MID_BAR, 0.044, mats, col_hinges, num_washers=4)
    bm_mod.make_clevis_axle("Clevis_A4", u_A[4], 0.450, Z_MID_BAR, 0.024, mats, col_hinges, num_washers=2, hollow_ends=True)
    bm_mod.make_clevis_axle("Clevis_A5", u_A[5], 0.450, Z_MID_BAR, 0.032, mats, col_hinges, num_washers=3)
    bm_mod.make_clevis_axle("Clevis_A7", u_A[7], 0.450, Z_MID_BAR, 0.044, mats, col_hinges, num_washers=4)

    bm_mod.make_capsule_bar("Link_A8_Upper", uv(u_A[8], 0.340, Z_MID_BAR), uv(u_A[8], 0.708, Z_MID_BAR), du(0.0095), 0.0042, mats["gunmetal"], col_bars, groove=True)
    bm_mod.make_clevis_axle("Clevis_A8_Top", u_A[8], 0.450, Z_MID_BAR, 0.022, mats, col_hinges, num_washers=2)
    bm_mod.make_clevis_axle("Clevis_A8_Mid", u_A[8], 0.515, Z_MID_BAR, 0.022, mats, col_hinges, num_washers=2)

    bm_mod.make_capsule_bar("Link_A9_Upper", uv(u_A[9], 0.340, Z_MID_BAR), uv(u_A[9], 0.450, Z_MID_BAR), du(0.0088), 0.004, mats["gunmetal"], col_bars)
    bm_mod.make_clevis_axle("Clevis_A9", u_A[9], 0.450, Z_MID_BAR, 0.028, mats, col_hinges, num_washers=2, hollow_ends=True)

    for j in range(1, 8):
        bm_mod.make_capsule_bar(f"Link_B{j}_Guide", uv(u_B[j], 0.465, Z_BACK_BAR - 0.001), uv(u_B[j], 0.630, Z_BACK_BAR - 0.001),
                                du(0.0085), 0.0036, mats["gunmetal_dark"], col_bars)
        bm_mod.make_clevis_axle(f"Clevis_B{j}_Mid", u_B[j], 0.525, Z_BACK_BAR, 0.018, mats, col_hinges, num_washers=2)

    bm_mod.make_capsule_bar("Link_B0_Arm", uv(u_B[0], 0.470, Z_MID_BAR), uv(u_B[0] + 0.014, 0.592, Z_MID_BAR), du(0.0082), 0.0038, mats["gunmetal"], col_bars)
    bm_mod.make_clevis_axle("Clevis_B0_Pivot", u_B[0] + 0.012, 0.592, Z_MID_BAR, 0.024, mats, col_hinges, num_washers=2)

    bm_mod.make_capsule_bar("Link_B8_Arm", uv(u_B[8], 0.470, Z_MID_BAR), uv(u_B[8] - 0.014, 0.592, Z_MID_BAR), du(0.0082), 0.0038, mats["gunmetal"], col_bars)
    bm_mod.make_clevis_axle("Clevis_B8_Pivot", u_B[8] - 0.012, 0.592, Z_MID_BAR, 0.024, mats, col_hinges, num_washers=2)

    # --- 4. Left & Right Sliders + Oval Stadium Carriage Rig ---
    bm_mod.make_slider_housing_left(0.104, Z_MID_BAR, mats, col_housings)
    piv_left_slider = make_pivot("Rig_LeftSlider", uv(0.104, 0.650, Z_MID_BAR), col_rig)
    for o_name in ("LeftHousing_LowerBlock", "LeftHousing_LowerCap", "LeftHousing_LowerPin", "LeftHousing_FootNeck", "LeftHousing_TFoot"):
        parent_keep_world(bpy.data.objects.get(o_name), piv_left_slider)

    bm_mod.make_slider_housing_right(0.896, Z_MID_BAR, mats, col_housings)
    bm_mod.make_oval_handle(0.8589, 0.720, Z_MID_BAR + 0.0015, mats, col_housings)
    piv_oval_carriage = make_pivot("Rig_OvalCarriage", uv(0.8589, 0.720, Z_MID_BAR + 0.0015), col_rig)
    for o_name in ("Oval_Handle_Loop", "OvalSaddle_TopBar", "OvalSaddle_UpperLip", "OvalSaddle_FootStem", "OvalSaddle_FootLip", "RightHousing_Stem", "Link_A8_Upper"):
        parent_keep_world(bpy.data.objects.get(o_name), piv_oval_carriage)

    # --- 5. Shape-Keyed Helical Springs + Lower Chassis Yoke Rig ---
    spring_l = add_spring_stretch_shapekey(
        "Spring_Left", 0.3525, 0.678, 0.745, 0.765, Z_MID_BAR + 0.0015, 10,
        du(0.0074), du(0.00165), mats, col_chassis,
        v_anchor_top=0.665, v_anchor_bot_rest=0.790, v_anchor_bot_stretched=0.810
    )
    spring_r = add_spring_stretch_shapekey(
        "Spring_Right", 0.6385, 0.678, 0.745, 0.765, Z_MID_BAR + 0.0015, 10,
        du(0.0074), du(0.00165), mats, col_chassis,
        v_anchor_top=0.665, v_anchor_bot_rest=0.790, v_anchor_bot_stretched=0.810
    )

    bm_mod.make_lower_chassis_frame(Z_MID_BAR, mats, col_chassis)
    piv_yoke = make_pivot("Rig_LowerYoke", uv(0.498, 0.785, Z_MID_BAR + 0.003), col_rig)
    for o_name in ("Chassis_FrontCrossbar", "Chassis_TorsionCoil_Left", "Chassis_TorsionCoil_Right"):
        parent_keep_world(bpy.data.objects.get(o_name), piv_yoke)

    # --- 6. Studio Lighting Rig ---
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")
    scene.cycles.device = "GPU"
    scene.cycles.samples = int(os.environ.get("FILM_SAMPLES", "40"))
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.render.use_persistent_data = False

    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.50

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -0.15

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg_node = world.node_tree.nodes.get("Background")
    bg_node.inputs["Color"].default_value = (0.35, 0.37, 0.40, 1.0)
    bg_node.inputs["Strength"].default_value = 0.22

    def add_area_light(name, loc, target, energy, size, size_y, color=(1.0, 1.0, 1.0)):
        ldata = bpy.data.lights.new(name, type="AREA")
        ldata.energy = energy
        ldata.shape = "RECTANGLE"
        ldata.size = size
        ldata.size_y = size_y
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        bm_mod.link_obj(lobj, col_studio)
        lobj.location = Vector(loc)
        lobj.rotation_euler = (Vector(target) - lobj.location).to_track_quat("-Z", "Y").to_euler()
        return lobj

    key_light = add_area_light("Key_Softbox_TopLeft", (-0.42, 0.36, 0.68), (0.0, 0.0, 0.0), energy=68.0, size=0.62, size_y=0.48, color=(1.0, 0.99, 0.98))
    add_area_light("Fill_Softbox_Front", (0.26, -0.32, 0.72), (0.0, 0.0, 0.0), energy=34.0, size=0.80, size_y=0.65, color=(0.95, 0.97, 1.0))
    rim_light = add_area_light("Rim_Grazing_Top", (0.04, 0.60, 0.16), (0.0, 0.0, 0.0), energy=28.0, size=0.85, size_y=0.20, color=(0.98, 0.99, 1.0))

    # --- 7. Five Dedicated Shot Cameras (Zero Camera Teleport = Zero Cut-Frame Smear!) ---
    FPS = 30
    TOTAL_FRAMES = 360
    scene.frame_start = 0
    scene.frame_end = TOTAL_FRAMES - 1
    scene.render.fps = FPS

    CUT_FRAMES = [72, 144, 216, 288]

    shot_ranges = [
        (0, 71),
        (72, 143),
        (144, 215),
        (216, 287),
        (288, 359),
    ]
    shot_cams = []
    shot_targets = []
    for si in range(5):
        tgt = make_pivot(f"CamTarget_Shot{si+1}", Vector((0.0, 0.0, 0.0)), col_studio)
        cdata = bpy.data.cameras.new(f"Cam_Shot{si+1}")
        cdata.dof.use_dof = True
        cdata.dof.focus_object = tgt
        cobj = bpy.data.objects.new(f"Cam_Shot{si+1}", cdata)
        bm_mod.link_obj(cobj, col_studio)
        con = cobj.constraints.new("TRACK_TO")
        con.target = tgt
        con.track_axis = "TRACK_NEGATIVE_Z"
        con.up_axis = "UP_Y"
        shot_cams.append((cobj, cdata))
        shot_targets.append(tgt)

        # Bind timeline marker for GUI Scrubbing / .blend usability
        marker = scene.timeline_markers.new(f"Shot_{si+1}", frame=shot_ranges[si][0])
        marker.camera = cobj

    scene.camera = shot_cams[0][0]

    def lerp_vec(a, b, t):
        return Vector(a).lerp(Vector(b), t)

    def eval_shot_pose(shot_idx: int, f_float: float):
        """Evaluate camera pose smoothly even 1 frame before/after shot boundary so motion blur never glitches."""
        if shot_idx == 0:
            u = f_float / 71.0
            p = 0.65 * ease_glide(u) + 0.35 * ease_accel_exit(u)
            c_loc = lerp_vec((-0.145, -0.055, 0.245), (0.095, -0.065, 0.265), p)
            t_loc = lerp_vec((-0.095, 0.082, 0.0), (0.075, 0.062, 0.0), p)
            return c_loc, t_loc, 68.0 - 5.0 * p, 5.6
        elif shot_idx == 1:
            u = (f_float - 72.0) / 71.0
            p_settle = ease_soft_land(clamp01(u / 0.45))
            p_drift = u
            c_base = lerp_vec((0.025, -0.255, 0.180), (-0.010, -0.232, 0.158), p_settle)
            c_loc = c_base + Vector((-0.020 * p_drift, 0.008 * p_drift, -0.010 * p_drift))
            t_loc = lerp_vec((-0.055, -0.102, 0.0), (-0.064, -0.106, 0.0), p_settle)
            return c_loc, t_loc, 74.0, 5.6
        elif shot_idx == 2:
            u = (f_float - 144.0) / 71.0
            p = 0.55 * ease_glide(u) + 0.45 * ease_accel_exit(u)
            c_loc = lerp_vec((0.275, -0.295, 0.235), (0.130, -0.220, 0.310), p)
            t_loc = lerp_vec((0.155, -0.082, 0.0), (0.025, -0.015, 0.0), p)
            return c_loc, t_loc, 52.0 - 3.0 * p, 6.8
        elif shot_idx == 3:
            u = (f_float - 216.0) / 71.0
            p = 0.78 * ease_soft_land(u) + 0.22 * u
            c_loc = lerp_vec((0.175, -0.245, 0.295), (0.355, -0.385, 0.480), p)
            t_loc = lerp_vec((0.025, -0.010, 0.0), (0.0, -0.012, 0.0), p)
            return c_loc, t_loc, 50.0 - 2.0 * p, 8.0
        else:
            if f_float <= 326.0:
                p = ease_soft_land((f_float - 288.0) / 38.0)
                c_loc = lerp_vec((0.0, -0.030, 1.50), (0.0, 0.0, 1.38), p)
            else:
                u_hold = (f_float - 326.0) / 33.0
                c_loc = Vector((0.0, 0.0, 1.38 - 0.006 * u_hold))
            return c_loc, Vector((0.0, 0.0, 0.0)), 82.0, 8.0

    # Bake each dedicated shot camera over [f_start - 1 .. f_end + 1] with smooth velocity across boundaries!
    for si, (f_s, f_e) in enumerate(shot_ranges):
        cobj, cdata = shot_cams[si]
        tgt = shot_targets[si]
        for f in range(f_s - 1, f_e + 2):
            c_loc, t_loc, lens, fstop = eval_shot_pose(si, float(f))
            cobj.location = c_loc
            cobj.keyframe_insert("location", frame=f)
            tgt.location = t_loc
            tgt.keyframe_insert("location", frame=f)
            cdata.lens = lens
            cdata.keyframe_insert("lens", frame=f)
            cdata.dof.aperture_fstop = fstop
            cdata.dof.keyframe_insert("aperture_fstop", frame=f)

    # --- 8. Mechanical Wave Schedule & Events ---
    events = []
    for cf in CUT_FRAMES:
        events.append({"t": round(cf / FPS, 4), "frame": cf, "type": "cut", "label": f"cut_{cf}"})

    lever_waves = []
    f_cur = 2
    for idx in range(17):
        lever_waves.append((idx, f_cur, 1.0))
        events.append({"t": round((f_cur + 2) / FPS, 4), "frame": f_cur + 2, "type": "lever_click", "idx": idx})
        f_cur += 2 if (idx % 2 == 0) else 3
    f_cur = 222
    for idx in range(16, -1, -1):
        lever_waves.append((idx, f_cur, 0.95))
        if idx % 2 == 0:
            events.append({"t": round((f_cur + 2) / FPS, 4), "frame": f_cur + 2, "type": "lever_click", "idx": idx})
        f_cur += 2 if (idx % 3 != 0) else 3
    for idx in range(6):
        fc = 292 + idx * 3
        lever_waves.append((5 + idx, fc, 0.55))
        if idx in (0, 3, 5):
            events.append({"t": round((fc + 2) / FPS, 4), "frame": fc + 2, "type": "lever_click_soft", "idx": 5 + idx})

    events.append({"t": round(84 / FPS, 4), "frame": 84, "type": "spring_pull", "label": "shot2_spring_extend"})
    events.append({"t": round(116 / FPS, 4), "frame": 116, "type": "spring_recoil", "label": "shot2_spring_snap"})
    events.append({"t": round(162 / FPS, 4), "frame": 162, "type": "carriage_stroke", "label": "shot3_oval_pull"})
    events.append({"t": round(216 / FPS, 4), "frame": 216, "type": "climax_hit", "label": "shot4_hero_reveal"})
    events.append({"t": round(324 / FPS, 4), "frame": 324, "type": "settle_breath", "label": "shot5_settle"})

    # Bake Mechanism & Lights (WITHOUT calling scene.frame_set inside the loop -> ~30x faster!)
    base_y_levers = [uv(top_specs[i][0], 0.184, 0.0).y for i in range(17)]
    base_y_left_slider = uv(0.104, 0.650, 0.0).y
    base_y_c0_foot = uv(u_B[1], 0.676, 0.0).y
    base_y_oval = uv(0.8589, 0.720, 0.0).y
    base_y_yoke = uv(0.498, 0.785, 0.0).y

    for f in range(TOTAL_FRAMES):
        u_global = f / (TOTAL_FRAMES - 1)
        # Smooth sweeping studio lights across entire film
        if f < 72:
            u = f / 71.0
            k_loc = lerp_vec((-0.48, 0.34, 0.66), (-0.28, 0.40, 0.64), ease_soft_in_out(u))
            r_loc = Vector((0.04, 0.60, 0.16))
        elif f >= 326:
            u_hold = (f - 326) / 33.0
            k_loc = Vector((-0.40, 0.37, 0.68))
            r_loc = Vector((0.04 + 0.09 * math.sin(u_hold * math.pi), 0.60, 0.16))
        else:
            k_loc = lerp_vec((-0.38, 0.35, 0.68), (-0.42, 0.37, 0.68), u_global)
            r_loc = Vector((0.04 + 0.04 * math.sin(u_global * 4.0 * math.pi), 0.60, 0.16))

        key_light.location = k_loc
        key_light.rotation_euler = (Vector((0, 0, 0)) - k_loc).to_track_quat("-Z", "Y").to_euler()
        key_light.keyframe_insert("location", frame=f)
        key_light.keyframe_insert("rotation_euler", frame=f)

        rim_light.location = r_loc
        rim_light.rotation_euler = (Vector((0, 0, 0)) - r_loc).to_track_quat("-Z", "Y").to_euler()
        rim_light.keyframe_insert("location", frame=f)
        rim_light.keyframe_insert("rotation_euler", frame=f)

        lever_vals = [0.0] * 17
        for idx, fs, amp in lever_waves:
            val = amp * pulse_actuation(f, fs, f_hold=8.0, f_down=4.0, f_up=12.0, overshoot=0.06)
            lever_vals[idx] = max(lever_vals[idx], val)
        for idx, piv in enumerate(lever_pivots):
            v = lever_vals[idx]
            piv.location.y = base_y_levers[idx] - 0.0046 * v
            piv.rotation_euler.x = -0.018 * v
            piv.keyframe_insert("location", frame=f)
            piv.keyframe_insert("rotation_euler", frame=f)

        env_all = 1.0 if f < 290 else (1.0 - ease_soft_land((f - 290) / 34.0) if f <= 324 else 0.0)
        for row_k, piv_list in hub_pivots.items():
            for idx, piv in enumerate(piv_list):
                phase = idx * 0.45 + (0.0 if row_k == "A" else (1.1 if row_k == "B" else 2.2))
                base_osc = 0.075 * math.sin(2.0 * math.pi * (f / 72.0) + phase)
                near_lever = lever_vals[min(16, max(0, int(idx * 1.7)))]
                piv.rotation_euler.z = (base_osc + (0.18 if idx % 2 == 0 else -0.18) * near_lever) * env_all
                piv.keyframe_insert("rotation_euler", frame=f)

        piv_hang_a0.rotation_euler.z = 0.045 * math.sin(2.0 * math.pi * (f / 48.0)) * env_all
        piv_hang_a0.keyframe_insert("rotation_euler", frame=f)

        piv_hang_a1.rotation_euler.z = -0.052 * math.sin(2.0 * math.pi * (f / 48.0) + 0.8) * env_all
        piv_hang_a1.keyframe_insert("rotation_euler", frame=f)

        slider_stroke = pulse_actuation(f, 22, 12, 6, 14) + 0.8 * pulse_actuation(f, 232, 14, 6, 16)
        piv_left_slider.location.y = base_y_left_slider - 0.0038 * slider_stroke
        piv_left_slider.keyframe_insert("location", frame=f)
        piv_c0_foot.location.y = base_y_c0_foot - 0.0032 * slider_stroke
        piv_c0_foot.keyframe_insert("location", frame=f)

        oval_pull = min(1.05, 0.95 * pulse_actuation(f, 154, 18.0, 8.0, 18.0, 0.08) + 0.75 * pulse_actuation(f, 236, 14.0, 7.0, 18.0, 0.05))
        piv_oval_carriage.location.y = base_y_oval - 0.0078 * oval_pull
        piv_oval_carriage.keyframe_insert("location", frame=f)

        spring_ext = max(0.0, min(1.08,
            1.00 * pulse_actuation(f, 80, 18.0, 10.0, 22.0, 0.14)
            + 0.82 * pulse_actuation(f, 224, 16.0, 8.0, 20.0, 0.10)
            + 0.35 * pulse_actuation(f, 294, 6.0, 5.0, 16.0, 0.0)
        ))
        spring_l.data.shape_keys.key_blocks["Stretched"].value = spring_ext
        spring_l.data.shape_keys.key_blocks["Stretched"].keyframe_insert("value", frame=f)
        spring_r.data.shape_keys.key_blocks["Stretched"].value = spring_ext
        spring_r.data.shape_keys.key_blocks["Stretched"].keyframe_insert("value", frame=f)

        yoke_drop = dv(0.020) * spring_ext
        piv_yoke.location.y = base_y_yoke - yoke_drop
        piv_yoke.rotation_euler.x = -0.10 * spring_ext
        piv_yoke.keyframe_insert("location", frame=f)
        piv_yoke.keyframe_insert("rotation_euler", frame=f)

    out_dir = os.environ.get("FILM_OUT_DIR", "/tmp/film_out")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "film_events.json"), "w") as ef:
        json.dump(events, ef, indent=2)

    blend_path = os.path.join(out_dir, "mechanism_film.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print("SAVED_RIGGED_BLEND:", blend_path)

    mode = os.environ.get("RENDER_MODE", "stills")
    res_x = int(os.environ.get("FILM_RES_X", "1920"))
    res_y = int(os.environ.get("FILM_RES_Y", "1080"))
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"

    def cam_for_frame(fr: int):
        for si, (fs, fe) in enumerate(shot_ranges):
            if fs <= fr <= fe:
                return shot_cams[si][0]
        return shot_cams[-1][0]

    if mode == "stills":
        for tf in [18, 71, 72, 96, 168, 240, 330]:
            scene.camera = cam_for_frame(tf)
            scene.frame_set(tf)
            scene.render.filepath = os.path.join(out_dir, f"still_{tf:04d}.png")
            bpy.ops.render.render(write_still=True)
            print("STILL_OK:", scene.render.filepath)
    elif mode == "frames":
        f_start = int(os.environ.get("FRAME_START", "0"))
        f_end = int(os.environ.get("FRAME_END", str(TOTAL_FRAMES - 1)))
        for si, (fs, fe) in enumerate(shot_ranges):
            rs = max(f_start, fs)
            re_ = min(f_end, fe)
            if rs <= re_:
                scene.camera = shot_cams[si][0]
                scene.frame_start = rs
                scene.frame_end = re_
                scene.render.filepath = os.path.join(out_dir, "frame_")
                bpy.ops.render.render(animation=True)
                print("SHOT_OK:", si + 1, rs, re_)


if __name__ == "__main__":
    build_rigged_mechanism()
