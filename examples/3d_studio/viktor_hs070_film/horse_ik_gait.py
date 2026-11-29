import math
import os
import sys
import random
import bmesh
import bpy
from mathutils import Vector, Matrix, Quaternion

FILM_DIR = os.path.dirname(os.path.abspath(__file__))
_PARENT_DIR = os.path.dirname(FILM_DIR)
HORSE_DIR = (
    os.path.join(_PARENT_DIR, "viktor_hs070")
    if os.path.isdir(os.path.join(_PARENT_DIR, "viktor_hs070"))
    else os.path.join(_PARENT_DIR, "blender_horse")
)
for p in (FILM_DIR, HORSE_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from horse_utils import (
    parent_to_bone,
    make_obj,
    add_bevel,
    loft_rings,
    loft_tube,
    catmull_rom,
    append_bolt,
    append_rotary_drum,
    append_hydraulic_cylinder,
    append_cabled_harness,
)
from horse_materials import build_horse_materials
from horse_chassis_and_drums import build_chassis_and_drums
from horse_neck_and_head import build_neck_and_head
from horse_legs_and_tail import (
    _append_sculpted_strut_plate,
    _append_orange_shin_shroud,
    _build_robotic_hoof,
)


# Symmetric Film Rig Dimensions (Right-Side = +X, Left-Side = -X, Forward = -Y)
# Athletic link lengths (Total Fore Reach = 0.710m, Total Hind Gaskin+Cannon = 0.639m)
# guarantees zero ground hover & smooth natural gallop flexure at all speeds!
SYM_FORE = {
    "sh": Vector((0.108, -0.18, 0.74)),
    "kn": Vector((0.108, -0.34, 0.36)),
    "ft": Vector((0.108, -0.15, 0.13)),
    "hf": Vector((0.108, -0.15, 0.00)),
}
SYM_HIND = {
    "hip": Vector((0.115, 0.52, 0.78)),
    "stf": Vector((0.115, 0.43, 0.57)),
    "hck": Vector((0.115, 0.75, 0.35)),
    "ft":  Vector((0.115, 0.63, 0.13)),
    "hf":  Vector((0.115, 0.63, 0.00)),
}


def build_symmetric_film_armature(col):
    """Build cleanly balanced symmetric quadruped armature (FL==FR, BL==BR) for natural locomotion."""
    arm_data = bpy.data.armatures.new("Horse_Armature_Data")
    arm_obj = bpy.data.objects.new("Horse_Armature", arm_data)
    col.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    eb = arm_data.edit_bones

    def add_bone(name, head, tail, parent=None, connect=False):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent:
            b.parent = parent
            b.use_connect = connect
        b.align_roll(Vector((1, 0, 0)))
        return b

    root = add_bone("Bone_Root", (0.0, 0.15, 0.0), (0.0, 0.15, 0.25))
    spine = add_bone("Bone_Spine", (0.0, 0.15, 1.05), (0.0, -0.15, 1.15), parent=root)

    # Neck & Head chain (exact world match with horse_neck_and_head.py)
    neck1 = add_bone("Bone_Neck_1", (0.0, -0.15, 1.28), (0.0, -0.44, 1.50), parent=spine)
    neck2 = add_bone("Bone_Neck_2", (0.0, -0.44, 1.50), (0.0, -0.71, 1.68), parent=neck1, connect=True)
    head = add_bone("Bone_Head", (0.0, -0.71, 1.68), (0.0, -0.82, 1.38), parent=neck2, connect=True)
    add_bone("Bone_Ear_L", (-0.072, -0.76, 1.76), (-0.102, -0.97, 2.00), parent=head)
    add_bone("Bone_Ear_R", (0.072, -0.76, 1.76), (0.102, -0.97, 2.00), parent=head)

    # Tail chain
    t1 = add_bone("Bone_Tail_1", (0.0, 0.84, 1.16), (0.0, 0.94, 1.02), parent=spine)
    t2 = add_bone("Bone_Tail_2", (0.0, 0.94, 1.02), (0.0, 0.98, 0.72), parent=t1, connect=True)
    add_bone("Bone_Tail_3", (0.0, 0.98, 0.72), (0.0, 0.98, 0.34), parent=t2, connect=True)

    # Symmetric Forelegs
    for label, s in [("FL", -1.0), ("FR", 1.0)]:
        p_sh = Vector((s * SYM_FORE["sh"].x, SYM_FORE["sh"].y, SYM_FORE["sh"].z))
        p_kn = Vector((s * SYM_FORE["kn"].x, SYM_FORE["kn"].y, SYM_FORE["kn"].z))
        p_ft = Vector((s * SYM_FORE["ft"].x, SYM_FORE["ft"].y, SYM_FORE["ft"].z))
        p_hf = Vector((s * SYM_FORE["hf"].x, SYM_FORE["hf"].y, SYM_FORE["hf"].z))
        f_up = add_bone(f"Bone_{label}_Upper", p_sh, p_kn, parent=spine)
        f_lo = add_bone(f"Bone_{label}_Lower", p_kn, p_ft, parent=f_up, connect=True)
        add_bone(f"Bone_{label}_Hoof", p_ft, p_hf, parent=f_lo, connect=True)

    # Symmetric Hindlegs
    for label, s in [("BL", -1.0), ("BR", 1.0)]:
        p_hip = Vector((s * SYM_HIND["hip"].x, SYM_HIND["hip"].y, SYM_HIND["hip"].z))
        p_stf = Vector((s * SYM_HIND["stf"].x, SYM_HIND["stf"].y, SYM_HIND["stf"].z))
        p_hck = Vector((s * SYM_HIND["hck"].x, SYM_HIND["hck"].y, SYM_HIND["hck"].z))
        p_ft  = Vector((s * SYM_HIND["ft"].x,  SYM_HIND["ft"].y,  SYM_HIND["ft"].z))
        p_hf  = Vector((s * SYM_HIND["hf"].x,  SYM_HIND["hf"].y,  SYM_HIND["hf"].z))
        h_up = add_bone(f"Bone_{label}_Upper", p_hip, p_stf, parent=spine)
        h_gk = add_bone(f"Bone_{label}_Gaskin", p_stf, p_hck, parent=h_up, connect=True)
        h_cn = add_bone(f"Bone_{label}_Cannon", p_hck, p_ft, parent=h_gk, connect=True)
        add_bone(f"Bone_{label}_Hoof", p_ft, p_hf, parent=h_cn, connect=True)

    bpy.ops.object.mode_set(mode="OBJECT")
    arm_obj.hide_viewport = True
    arm_obj.hide_render = True
    return arm_obj


def _build_symmetric_legs_and_tail(col, mats, arm_obj):
    """Build full AAA mechanical legs for symmetric rest armature with exact Z=0.0 grounded hooves."""
    objs = []

    # 1. Symmetric Forelegs
    for label, side in [("FL", -1.0), ("FR", 1.0)]:
        p_sh = Vector((side * SYM_FORE["sh"].x, SYM_FORE["sh"].y, SYM_FORE["sh"].z))
        p_kn = Vector((side * SYM_FORE["kn"].x, SYM_FORE["kn"].y, SYM_FORE["kn"].z))
        p_ft = Vector((side * SYM_FORE["ft"].x, SYM_FORE["ft"].y, SYM_FORE["ft"].z))
        p_hf_mesh = Vector((side * SYM_FORE["ft"].x, SYM_FORE["ft"].y, 0.048))

        b_up, b_lo, b_hf = f"Bone_{label}_Upper", f"Bone_{label}_Lower", f"Bone_{label}_Hoof"

        bm_up_dk, bm_up_gr, bm_up_ch, bm_up_cb = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
        _append_sculpted_strut_plate(bm_up_gr, p_sh, p_kn, 0.048, 0.034, 0.056, 0.036, dir_front=Vector((0, -1, 0)))
        _append_sculpted_strut_plate(bm_up_dk, p_sh + Vector((0, 0.025, 0)), p_kn + Vector((0, 0.022, 0)), 0.026, 0.022, 0.028, 0.022, dir_front=Vector((0, -1, 0)))
        append_hydraulic_cylinder(bm_up_dk, bm_up_ch, p_sh + Vector((0, 0.040, -0.02)), p_kn + Vector((0, 0.036, 0.02)), barrel_r=0.015, rod_r=0.0085)
        append_cabled_harness(bm_up_cb, bm_up_ch, [p_sh + Vector((side * 0.028, 0.042, 0.04)), p_sh.lerp(p_kn, 0.5) + Vector((side * 0.048, 0.064, 0.0)), p_kn + Vector((side * 0.032, 0.044, -0.01))], radius=0.0050, crimp_fracs=(0.12, 0.88))
        for frac in (0.28, 0.65):
            append_bolt(bm_up_ch, p_sh.lerp(p_kn, frac) + Vector((side * 0.044, -0.012, 0)), (side, 0, 0), radius=0.004, height=0.0025)
            append_bolt(bm_up_ch, p_sh.lerp(p_kn, frac) + Vector((side * 0.044, 0.014, 0)), (side, 0, 0), radius=0.004, height=0.0025)

        for pt, bm, mat, bv in [("UpDark", bm_up_dk, mats["frame_black"], 0.002), ("UpGray", bm_up_gr, mats["shell_gray"], 0.0025), ("UpChrome", bm_up_ch, mats["chrome"], 0.001), ("UpCable", bm_up_cb, mats["cable_red"], 0.0)]:
            o = make_obj(f"Leg_{label}_{pt}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_up)
            if bv > 0:
                add_bevel(o, width=bv, segments=2)
            objs.append(o)

        bm_lo_dk, bm_lo_or, bm_lo_ch, bm_lo_gn = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
        append_rotary_drum(bm_lo_dk, bm_lo_or, bm_lo_ch, center=p_kn, axis=(1, 0, 0), radius=0.040, width=0.068, ring_rad=0.025)
        append_rotary_drum(bm_lo_dk, bm_lo_or, bm_lo_ch, center=p_ft, axis=(1, 0, 0), radius=0.030, width=0.056, ring_rad=0.018)
        _append_sculpted_strut_plate(bm_lo_dk, p_kn, p_ft, 0.026, 0.020, 0.028, 0.022, dir_front=Vector((0, -1, 0)))
        _append_orange_shin_shroud(bm_lo_or, p_kn, p_ft, dir_front=Vector((0, -1, 0)), is_hind=False)
        for sf_b in (0.24, 0.72):
            append_bolt(bm_lo_ch, p_kn.lerp(p_ft, sf_b) + Vector((side * 0.024, -0.020, 0.0)), (side, -0.35, 0), radius=0.0032, height=0.0020)
        append_hydraulic_cylinder(bm_lo_gn, bm_lo_ch, p_kn + Vector((0, 0.030, -0.03)), p_ft + Vector((0, 0.026, 0.02)), barrel_r=0.010, rod_r=0.006)
        for pt, bm, mat, bv in [("LoDark", bm_lo_dk, mats["frame_black"], 0.002), ("LoOrange", bm_lo_or, mats["accent_orange"], 0.0022), ("LoGun", bm_lo_gn, mats["gunmetal"], 0.0018), ("LoChrome", bm_lo_ch, mats["chrome"], 0.001)]:
            o = make_obj(f"Leg_{label}_{pt}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_lo)
            add_bevel(o, width=bv, segments=2)
            objs.append(o)

        hoof_objs = _build_robotic_hoof(col, mats, arm_obj, b_hf, p_ft, p_hf_mesh, pitch_tilt=0.0)
        # Shift hoof geometry in local space so bottom rubber sole sits tangent to Z=0.0 in rest pose!
        bpy.context.view_layer.update()
        min_z = min((o.matrix_world @ v.co).z for o in hoof_objs for v in o.data.vertices)
        inv_l = hoof_objs[0].matrix_world.inverted().to_3x3()
        shift_loc = inv_l @ Vector((0.0, 0.0, -min_z))
        for o in hoof_objs:
            for v in o.data.vertices:
                v.co += shift_loc
            o.data.update()
        objs.extend(hoof_objs)

    # 2. Symmetric Hindlegs
    for label, side in [("BL", -1.0), ("BR", 1.0)]:
        p_hip = Vector((side * SYM_HIND["hip"].x, SYM_HIND["hip"].y, SYM_HIND["hip"].z))
        p_stf = Vector((side * SYM_HIND["stf"].x, SYM_HIND["stf"].y, SYM_HIND["stf"].z))
        p_hck = Vector((side * SYM_HIND["hck"].x, SYM_HIND["hck"].y, SYM_HIND["hck"].z))
        p_ft  = Vector((side * SYM_HIND["ft"].x,  SYM_HIND["ft"].y,  SYM_HIND["ft"].z))
        p_hf_mesh = Vector((side * SYM_HIND["ft"].x, SYM_HIND["ft"].y, 0.048))

        b_up, b_gk, b_cn, b_hf = f"Bone_{label}_Upper", f"Bone_{label}_Gaskin", f"Bone_{label}_Cannon", f"Bone_{label}_Hoof"

        bm_u = bmesh.new()
        _append_sculpted_strut_plate(bm_u, p_hip, p_stf, 0.048, 0.040, 0.056, 0.044, dir_front=Vector((0, -1, 0)))
        o_u = make_obj(f"Leg_{label}_UpperFemur", bm_u, col, mat=mats["frame_black"], smooth=True, parent=arm_obj, bone_name=b_up)
        add_bevel(o_u, width=0.0025, segments=2)
        objs.append(o_u)

        bm_g_dk, bm_g_gr, bm_g_or, bm_g_ch = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
        _append_sculpted_strut_plate(bm_g_gr, p_stf, p_hck, 0.040, 0.032, 0.048, 0.036, dir_front=Vector((0, -1, 0)))
        _append_orange_shin_shroud(bm_g_or, p_stf, p_hck, dir_front=Vector((0, -1, 0)), is_hind=True)
        append_hydraulic_cylinder(bm_g_dk, bm_g_ch, p_stf + Vector((0, 0.042, -0.02)), p_hck + Vector((0, 0.035, 0.02)), barrel_r=0.015, rod_r=0.0085)
        for pt, bm, mat, bv in [("GkDark", bm_g_dk, mats["frame_black"], 0.002), ("GkGray", bm_g_gr, mats["shell_gray"], 0.0025), ("GkOrange", bm_g_or, mats["accent_orange"], 0.0025), ("GkChrome", bm_g_ch, mats["chrome"], 0.001)]:
            o = make_obj(f"Leg_{label}_{pt}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_gk)
            add_bevel(o, width=bv, segments=2)
            objs.append(o)

        bm_c_dk, bm_c_or, bm_c_ch, bm_c_gn = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
        append_rotary_drum(bm_c_dk, bm_c_or, bm_c_ch, center=p_hck, axis=(1, 0, 0), radius=0.042, width=0.070, ring_rad=0.026)
        append_rotary_drum(bm_c_dk, bm_c_or, bm_c_ch, center=p_ft, axis=(1, 0, 0), radius=0.030, width=0.056, ring_rad=0.018)
        _append_sculpted_strut_plate(bm_c_dk, p_hck, p_ft, 0.026, 0.020, 0.030, 0.022, dir_front=Vector((0, -1, 0)))
        append_hydraulic_cylinder(bm_c_gn, bm_c_ch, p_hck + Vector((0, 0.034, -0.02)), p_ft + Vector((0, 0.028, 0.02)), barrel_r=0.011, rod_r=0.0065)
        for pt, bm, mat, bv in [("CnDark", bm_c_dk, mats["frame_black"], 0.002), ("CnOrange", bm_c_or, mats["accent_orange"], 0.002), ("CnGun", bm_c_gn, mats["gunmetal"], 0.0018), ("CnChrome", bm_c_ch, mats["chrome"], 0.001)]:
            o = make_obj(f"Leg_{label}_{pt}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_cn)
            add_bevel(o, width=bv, segments=2)
            objs.append(o)

        hoof_objs = _build_robotic_hoof(col, mats, arm_obj, b_hf, p_ft, p_hf_mesh, pitch_tilt=0.0)
        bpy.context.view_layer.update()
        min_z = min((o.matrix_world @ v.co).z for o in hoof_objs for v in o.data.vertices)
        inv_l = hoof_objs[0].matrix_world.inverted().to_3x3()
        shift_loc = inv_l @ Vector((0.0, 0.0, -min_z))
        for o in hoof_objs:
            for v in o.data.vertices:
                v.co += shift_loc
            o.data.update()
        objs.extend(hoof_objs)

    # 3. Braided Tail Whip
    for b_nm, pts, radii in [
        ("Bone_Tail_1", [(0, 0.80, 1.18), (0, 0.90, 1.11), (0, 0.96, 1.01)], [0.024, 0.020, 0.016]),
        ("Bone_Tail_2", [(0, 0.96, 1.01), (0, 0.985, 0.86), (0, 0.985, 0.71)], [0.016, 0.013, 0.010]),
        ("Bone_Tail_3", [(0, 0.985, 0.71), (0, 0.985, 0.52), (0, 0.980, 0.34)], [0.010, 0.0075, 0.005]),
    ]:
        bm_t = bmesh.new()
        sm = catmull_rom([Vector(p) for p in pts], samples_per_seg=6, closed=False)
        r_list = [radii[0] * (1.0 - (k / float(len(sm) - 1))) + radii[-1] * (k / float(len(sm) - 1)) for k in range(len(sm))]
        loft_tube(bm_t, sm, r_list, radial_segs=10, cap_ends=True)
        objs.append(make_obj(f"Tail_{b_nm}", bm_t, col, mat=mats["frame_black"], smooth=True, parent=arm_obj, bone_name=b_nm))

    return objs


def build_film_horse_and_rig(col_rig, col_mech, decal_dir):
    arm_obj = build_symmetric_film_armature(col_rig)
    mats = build_horse_materials(decal_dir)
    bsdf_gl = mats["optic_glass"].node_tree.nodes.get("Principled BSDF")
    if bsdf_gl:
        bsdf_gl.inputs["Base Color"].default_value = (0.94, 0.97, 1.0, 1.0)
        bsdf_gl.inputs["Roughness"].default_value = 0.012
        if "Transmission Weight" in bsdf_gl.inputs:
            bsdf_gl.inputs["Transmission Weight"].default_value = 0.98

    objs = []
    objs.extend(build_chassis_and_drums(col_mech, mats, arm_obj))
    objs.extend(build_neck_and_head(col_mech, mats, arm_obj))
    objs.extend(_build_symmetric_legs_and_tail(col_mech, mats, arm_obj))

    # Add sleek recessed amber visor slit accents & proud forward optic iris lens (`visible even at 3/4 angles!`)
    bm_visor = bmesh.new()
    for s in (-1.0, 1.0):
        bmesh.ops.create_cube(
            bm_visor, size=1.0,
            matrix=Matrix.Translation((s * 0.024, -0.822, 1.655)) @ Matrix.Diagonal((0.022, 0.008, 0.0045, 1.0)),
        )
    for z_cam, y_cam, rad in [(1.655, -0.842, 0.0135), (1.555, -0.845, 0.0105)]:
        bmesh.ops.create_icosphere(
            bm_visor, subdivisions=2, radius=rad,
            matrix=Matrix.Translation((0.0, y_cam, z_cam)) @ Matrix.Diagonal((1.15, 0.65, 1.15, 1.0)),
        )
    o_visor = make_obj("Head_OpticVisorSlits", bm_visor, col_mech, mat=mats["optic_glow"], smooth=True, parent=arm_obj, bone_name="Bone_Head")
    objs.append(o_visor)

    # Add synchronized Volumetric Amber Optic Spot Beam attached cleanly to Bone_Head!
    sp_eye_d = bpy.data.lights.new("Light_HeadOpticBeam", type="SPOT")
    sp_eye_d.energy = 0.0
    sp_eye_d.spot_size = math.radians(34.0)
    sp_eye_d.spot_blend = 0.55
    sp_eye_d.shadow_soft_size = 0.025
    sp_eye_d.color = (1.0, 0.44, 0.05)
    sp_eye_o = bpy.data.objects.new("Light_HeadOpticBeam", sp_eye_d)
    col_mech.objects.link(sp_eye_o)
    parent_to_bone(sp_eye_o, arm_obj, "Bone_Head")
    sp_eye_o.location = (0.0, -0.855, 1.63)
    sp_eye_o.rotation_euler = (math.radians(-90.0), 0.0, 0.0)

    arm_obj.hide_viewport = True
    arm_obj.hide_render = True
    return arm_obj, mats, objs + [sp_eye_o]


# ==============================================================================
# MOTION TRAJECTORY & ANALYTICAL 2-LINK EQUINE SAGITTAL IK + GAIT STATE MACHINE
# ==============================================================================
def _smoothstep(edge0, edge1, x):
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0))) if edge1 != edge0 else 0.0
    return t * t * (3.0 - 2.0 * t)


def _body_kinematics(f):
    """
    Precompute velocity v(f) (m/s going toward -Y), stride frequency hz(f), and gallop blend g_mix(f).
      - f 1..74   : Still inside hangar (ignition 16..34, coil weight transfer 68..84)
      - f 74..180 : Diagonal trot burst through blast doors (v: 0 -> 5.6 m/s)
      - f 180..282: Full 4-beat gallop down wet tarmac runway (v: 5.6 -> 8.6 m/s)
      - f 282..334: Heavy hydraulic slide brake to poised halt (v: 8.6 -> 0 m/s)
      - f 334..360: Poised athletic stand & breath (v = 0)
    """
    t = (f - 1.0) / 24.0
    if f <= 74.0:
        v = 0.0
        freq = 1.65
    elif f <= 180.0:
        s = _smoothstep(74.0, 180.0, f)
        v = 6.2 * (s ** 1.08)
        freq = 1.65 + 0.50 * s
    elif f <= 282.0:
        s = _smoothstep(180.0, 212.0, f)
        s_end = _smoothstep(262.0, 282.0, f)
        v = 6.2 + 2.4 * s - 0.4 * s_end
        freq = 2.15 + 0.15 * s
    elif f <= 334.0:
        s = _smoothstep(282.0, 334.0, f)
        # Rapid deceleration curve (strong initial bite, easing smoothly to 0)
        v = 8.2 * ((1.0 - s) ** 1.55)
        freq = 2.1 * (1.0 - 0.6 * s)
    else:
        v = 0.0
        freq = 1.2
    gallop_mix = _smoothstep(155.0, 200.0, f)
    brake_mix = _smoothstep(280.0, 294.0, f) * (1.0 - _smoothstep(326.0, 342.0, f))
    halt_mix = _smoothstep(322.0, 340.0, f)
    return v, freq, gallop_mix, brake_mix, halt_mix


def _solve_2link_yz(p_piv, p_tgt, L1, L2, bend_sign):
    """
    Solve analytical 2D Law-of-Cosines in sagittal (Y, Z) plane.
    bend_sign = -1 -> knee apex points FORWARD (-Y)
    bend_sign = +1 -> hock apex points BACKWARD (+Y)
    """
    dv = Vector((0.0, p_tgt.y - p_piv.y, p_tgt.z - p_piv.z))
    d = dv.length
    d_min = abs(L1 - L2) + 0.008
    d_max = (L1 + L2) - 0.004
    if d < 1e-6:
        dv = Vector((0.0, 0.0, -1.0))
        d = d_min
    e_d = dv.normalized()
    if d > d_max:
        d = d_max
    elif d < d_min:
        d = d_min
    a = (L1 * L1 - L2 * L2 + d * d) / (2.0 * d)
    h = math.sqrt(max(0.0, L1 * L1 - a * a))
    # Construct unit perp in YZ plane pointing strictly toward bend_sign * +Y
    n_p = Vector((0.0, -e_d.z, e_d.y))
    if n_p.y * bend_sign < 0.0:
        n_p = -n_p
    p_mid = p_piv + e_d * a + n_p * h
    p_end = p_piv + e_d * d
    return p_mid, p_end


def _angle_yz(v):
    return math.atan2(v.z, -v.y)


def _set_sagittal_chain_rotations(pb_list, target_angles_yz, parent_world_rx):
    """Apply exact world +X rotations down any sagittal chain (Head/Neck/Legs/Tail)."""
    cum_rx = parent_world_rx
    for pb, phi_tgt in zip(pb_list, target_angles_yz):
        v_rest = (pb.bone.tail_local - pb.bone.head_local).normalized()
        phi_rest = _angle_yz(v_rest)
        world_rx = -(phi_tgt - phi_rest)
        delta_rx = world_rx - cum_rx
        ax_local = (pb.bone.matrix_local.to_3x3().inverted() @ Vector((1.0, 0.0, 0.0))).normalized()
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion(ax_local, delta_rx)
        cum_rx = world_rx


def animate_viktor_film(arm_obj, mats, total_frames=360):
    """
    Drive 15-second (360f @ 24fps) quadruped film animation:
      - Zero foot sliding via world-anchored touchdown placement
      - Natural diagonal trot -> 4-beat right-lead transverse gallop -> planted slide brake
      - Optical iris ignition + counter-balancing equine head-nod + aerodynamic whip tail
    Returns: (body_positions_y, impact_events) for camera tracking & spark FX!
    """
    L1_f = (SYM_FORE["kn"] - SYM_FORE["sh"]).length
    L2_f = (SYM_FORE["ft"] - SYM_FORE["kn"]).length
    L1_h = (SYM_HIND["hck"] - SYM_HIND["stf"]).length
    L2_h = (SYM_HIND["ft"] - SYM_HIND["hck"]).length

    spine_head_rest = Vector((0.0, 0.15, 1.05))
    substeps = 4
    dt_sub = 1.0 / (24.0 * substeps)

    # Pass 1: Integrate smooth body displacement Y_body(t) & cumulative stride phase u(t)
    N_sub = (total_frames - 1) * substeps + 1
    body_y_sub = [0.0] * N_sub
    stride_u_sub = [0.0] * N_sub
    for idx in range(1, N_sub):
        f_cur = 1.0 + idx / float(substeps)
        v, freq, _, _, _ = _body_kinematics(f_cur)
        body_y_sub[idx] = body_y_sub[idx - 1] - v * dt_sub
        stride_u_sub[idx] = stride_u_sub[idx - 1] + (freq * dt_sub if v > 0.02 else 0.0)

    # Precompute spine kinematics per frame
    def eval_spine_pose(idx):
        f = 1.0 + idx / float(substeps)
        v, freq, g_mix, b_mix, h_mix = _body_kinematics(f)
        u = stride_u_sub[idx]
        # Bounce & pitch: quiet ignition crouch -> athletic running drop (-0.048m) -> rhythmic vaulting -> brake squat
        ig_coil = -0.055 * (1.0 - _smoothstep(18.0, 42.0, f))
        pre_launch_crouch = -0.052 * _smoothstep(64.0, 78.0, f) * (1.0 - _smoothstep(78.0, 96.0, f))
        trot_drop = -0.048 * _smoothstep(74.0, 95.0, f) * (1.0 - b_mix) * (1.0 - h_mix)
        gallop_bounce = (0.036 * math.sin(2.0 * math.pi * u - 0.55) * (0.4 + 0.6 * g_mix)) * _smoothstep(76.0, 95.0, f) * (1.0 - b_mix) * (1.0 - h_mix)
        brake_squat = -0.072 * b_mix
        halt_coil = -0.032 * h_mix
        breath = 0.005 * math.sin(2.0 * math.pi * (f - 335.0) / 36.0) * h_mix
        dz = ig_coil + pre_launch_crouch + trot_drop + gallop_bounce + brake_squat + halt_coil + breath

        # Sagittal pitch (rx > 0 pitches front DOWN; rx < 0 lifts front PROUD UP!)
        pitch_wake = math.radians(6.0) * (1.0 - _smoothstep(16.0, 40.0, f))
        pitch_coil = math.radians(5.0) * _smoothstep(64.0, 78.0, f) * (1.0 - _smoothstep(80.0, 100.0, f))
        pitch_gallop = (math.radians(-6.5) * math.cos(2.0 * math.pi * u + 0.25) * (0.25 + 0.75 * g_mix)) * _smoothstep(80.0, 105.0, f) * (1.0 - b_mix) * (1.0 - h_mix)
        pitch_brake = math.radians(-8.5) * b_mix + math.radians(-1.5) * h_mix
        spine_rx = pitch_wake + pitch_coil + pitch_gallop + pitch_brake
        return body_y_sub[idx], dz, spine_rx, u, v, g_mix, b_mix, h_mix

    # Pass 2: Simulate world-anchored foot targets & extract touchdown Spark Impact events
    legs_cfg = [
        ("FL", -1.0, True,  0.50, 0.46),
        ("FR",  1.0, True,  0.02, 0.66),
        ("BL", -1.0, False, 0.00, 0.00),
        ("BR",  1.0, False, 0.52, 0.21),
    ]
    foot_targets = {cfg[0]: [None] * N_sub for cfg in legs_cfg}
    impact_events = []

    for label, side, is_fore, ph_trot, ph_gal in legs_cfg:
        y_rest_ft = SYM_FORE["ft"].y if is_fore else SYM_HIND["ft"].y
        x_ft = side * (SYM_FORE["ft"].x if is_fore else SYM_HIND["ft"].x)
        # Initial standing position inside hangar
        cur_y = y_rest_ft
        cur_z = 0.130
        in_stance = True
        anchor_y = y_rest_ft
        swing_start_y = y_rest_ft
        swing_target_y = y_rest_ft
        swing_u0 = 0.0
        swing_dur = 0.65

        for idx in range(N_sub):
            f = 1.0 + idx / float(substeps)
            y_b, dz, s_rx, u, v, g_mix, b_mix, h_mix = eval_spine_pose(idx)
            ph_off = ph_trot * (1.0 - g_mix) + ph_gal * g_mix
            duty = (0.44 * (1.0 - g_mix) + 0.21 * g_mix)

            # Before locomotion (Shot 1): FL coils back slightly around f=68..84 for dramatic launch!
            if f <= 74.0:
                if label == "FL" and f >= 66.0:
                    s_c = _smoothstep(66.0, 74.0, f)
                    cur_y = y_rest_ft + 0.06 * s_c
                    cur_z = 0.130 + 0.11 * s_c
                    tilt = math.radians(-28.0) * s_c
                elif label == "FL" and f <= 48.0:
                    # Subtle dramatic poised front-left paw lift during Bay Ignition wake-up!
                    lift_w = _smoothstep(22.0, 34.0, f) * (1.0 - _smoothstep(48.0, 62.0, f))
                    cur_y = y_rest_ft - 0.11 * lift_w
                    cur_z = 0.130 + 0.08 * lift_w
                    tilt = math.radians(-24.0) * lift_w
                else:
                    cur_y = y_b + y_rest_ft
                    cur_z = 0.130
                    tilt = 0.0
                foot_targets[label][idx] = (Vector((x_ft, cur_y, cur_z)), tilt)
                anchor_y = cur_y
                continue

            # Final braking slide & coiled hero stand (Shot 4: f >= 286)
            if f >= 286.0:
                # Planted slide offsets: forelegs brace forward (-Y), hindlegs hunker back (+Y)
                slide_lead = -0.30 if (label == "FR") else (-0.18 if label == "FL" else (0.14 if label == "BL" else 0.24))
                hero_off = -0.14 if (label == "FL") else (0.04 if label == "FR" else (-0.03 if label == "BL" else 0.09))
                target_off = slide_lead * (1.0 - h_mix) + hero_off * h_mix

                if f < 292.0 and not in_stance:
                    # Finish closing landing swiftly into slide plant!
                    s_br = _smoothstep(286.0, 293.0, f)
                    cur_y = swing_start_y + ((y_b + y_rest_ft + slide_lead) - swing_start_y) * s_br
                    cur_z = max(0.130, cur_z * (1.0 - s_br) + 0.130 * s_br)
                    tilt = math.radians(14.0) * (1.0 - s_br)
                    if s_br > 0.88:
                        in_stance = True
                        impact_events.append((label, f, x_ft, cur_y, v, 1.35))
                else:
                    cur_y = y_b + y_rest_ft + target_off
                    # Subtle FL hero pose paw-lift in final settled frame!
                    if label == "FL":
                        fl_lift = _smoothstep(324.0, 342.0, f)
                        cur_z = 0.130 + 0.075 * fl_lift
                        tilt = math.radians(-22.0) * fl_lift
                    else:
                        cur_z = 0.130
                        tilt = math.radians(10.0) * b_mix
                    # Slide sparks along wet tarmac at 294..314!
                    if is_fore and abs(f - round(f)) < 0.01 and int(round(f)) in (293, 297, 302, 307):
                        impact_events.append((label, f, x_ft, cur_y, v * 0.8, 1.1))
                foot_targets[label][idx] = (Vector((x_ft, cur_y, cur_z)), tilt)
                continue

            # Locomotion Gait State Machine (Shot 2 Trot -> Shot 3 Gallop)
            local_p = (u - ph_off) % 1.0
            want_stance = local_p < duty

            if want_stance and not in_stance:
                # TOUCHDOWN EVENT: lock tarmac world point comfortably within zero-hover reach!
                in_stance = True
                lead = 0.20 + 0.05 * g_mix
                if label == "FR":
                    lead += 0.03 * g_mix
                anchor_y = y_b + y_rest_ft - lead
                cur_y = anchor_y
                cur_z = 0.130
                tilt = 0.0
                if v > 1.2:
                    impact_events.append((label, f, x_ft, cur_y, v, 0.75 + 0.55 * g_mix))
            elif (not want_stance) and in_stance:
                # LIFTOFF EVENT: compute exact smooth parabolic flight to next predicted landing spot!
                in_stance = False
                swing_start_y = cur_y
                swing_u0 = u
                swing_dur = max(0.35, 1.0 - duty)
                # Predict body displacement across swing duration using local speed & freq
                dt_swing = swing_dur / max(0.8, freq)
                v_pred = max(v, 3.0)
                lead_next = 0.20 + 0.05 * g_mix + (0.03 * g_mix if label == "FR" else 0.0)
                swing_target_y = (y_b - v_pred * dt_swing) + y_rest_ft - lead_next

            if in_stance:
                # Zero-foot-sliding anchor lock, plus reach safeguard against max extension
                piv_rest = SYM_FORE["sh"] if is_fore else SYM_HIND["stf"]
                p_piv_y = (Vector((0.0, y_b, dz)) + spine_head_rest + Matrix.Rotation(s_rx, 3, "X") @ (Vector((0.0, piv_rest.y, piv_rest.z)) - spine_head_rest)).y
                max_dx_behind = 0.27 if is_fore else 0.30
                if anchor_y > p_piv_y + max_dx_behind:
                    # Smooth heel peel at push-off instead of robotic snapping!
                    over = anchor_y - (p_piv_y + max_dx_behind)
                    cur_y = p_piv_y + max_dx_behind + over * 0.35
                    cur_z = 0.130 + min(0.05, over * 0.4)
                    tilt = math.radians(24.0) * min(1.0, over * 6.0)
                else:
                    cur_y = anchor_y
                    cur_z = 0.130
                    tilt = 0.0
            else:
                su = max(0.0, min(1.0, (u - swing_u0) / swing_dur))
                su_ease = su * su * (3.0 - 2.0 * su)
                cur_y = swing_start_y + (swing_target_y - swing_start_y) * su_ease
                h_arc = (0.14 + 0.10 * g_mix) * (math.sin(math.pi * su) ** 0.85)
                cur_z = 0.130 + h_arc
                # Natural thoroughbred wrist tuck & strike prep!
                tilt = math.radians(-52.0) * math.sin(math.pi * su) + math.radians(-16.0) * max(0.0, su - 0.72)

            foot_targets[label][idx] = (Vector((x_ft, cur_y, cur_z)), tilt)

    # Pass 3: Keyframe All Pose Bones at exact 24fps frames (with LINEAR interpolation for clean subframes!)
    arm_obj.hide_viewport = False
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    pb_map = arm_obj.pose.bones

    body_y_frames = []
    for frame in range(1, total_frames + 1):
        idx = (frame - 1) * substeps
        y_b, dz, s_rx, u, v, g_mix, b_mix, h_mix = eval_spine_pose(idx)
        body_y_frames.append(y_b)

        # 1. Root & Spine (Translate Object arm_obj strictly in WORLD Y/Z so ground contact is exact!)
        arm_obj.location = (0.0, y_b, dz)
        arm_obj.keyframe_insert(data_path="location", frame=frame)
        pb_map["Bone_Root"].location = (0.0, 0.0, 0.0)

        v_sp_rest = (pb_map["Bone_Spine"].bone.tail_local - pb_map["Bone_Spine"].bone.head_local).normalized()
        _set_sagittal_chain_rotations([pb_map["Bone_Spine"]], [_angle_yz(v_sp_rest) - s_rx], 0.0)
        pb_map["Bone_Spine"].keyframe_insert(data_path="rotation_quaternion", frame=frame)

        # World Spine Transform for child pivots
        M_sp = Matrix.Rotation(s_rx, 3, "X")
        body_org = Vector((0.0, y_b, dz))

        def world_from_spine_rest(p_local):
            return body_org + spine_head_rest + M_sp @ (p_local - spine_head_rest)

        # 2. Forelegs Analytical 2-Link IK
        for label, side in [("FL", -1.0), ("FR", 1.0)]:
            p_tgt, h_tilt = foot_targets[label][idx]
            p_sh_w = world_from_spine_rest(Vector((side * SYM_FORE["sh"].x, SYM_FORE["sh"].y, SYM_FORE["sh"].z)))
            p_kn_w, p_ft_w = _solve_2link_yz(p_sh_w, p_tgt, L1_f, L2_f, bend_sign=-1.0)
            a1 = _angle_yz(p_kn_w - p_sh_w)
            a2 = _angle_yz(p_ft_w - p_kn_w)
            a3 = -0.5 * math.pi - h_tilt
            b_list = [pb_map[f"Bone_{label}_Upper"], pb_map[f"Bone_{label}_Lower"], pb_map[f"Bone_{label}_Hoof"]]
            _set_sagittal_chain_rotations(b_list, [a1, a2, a3], s_rx)
            for b in b_list:
                b.keyframe_insert(data_path="rotation_quaternion", frame=frame)

        # 3. Hindlegs Analytical Hip-Lead + 2-Link Stifle-Hock-Fetlock IK
        for label, side in [("BL", -1.0), ("BR", 1.0)]:
            p_tgt, h_tilt = foot_targets[label][idx]
            p_hip_w = world_from_spine_rest(Vector((side * SYM_HIND["hip"].x, SYM_HIND["hip"].y, SYM_HIND["hip"].z)))
            p_stf_rest = Vector((side * SYM_HIND["stf"].x, SYM_HIND["stf"].y, SYM_HIND["stf"].z))
            v_fem_rest = (p_stf_rest - Vector((side * SYM_HIND["hip"].x, SYM_HIND["hip"].y, SYM_HIND["hip"].z)))
            # Natural dynamic hip sweep based on foot Y ahead/behind hip (keeps femur tucked inside hip drum!)
            rel_y = p_tgt.y - p_hip_w.y
            hip_swing_rx = max(math.radians(-16.0), min(math.radians(16.0), -0.45 * (rel_y - 0.11)))
            a0_fem = _angle_yz(v_fem_rest) - s_rx - hip_swing_rx
            p_stf_w = p_hip_w + Matrix.Rotation(s_rx + hip_swing_rx, 3, "X") @ v_fem_rest

            p_hck_w, p_ft_w = _solve_2link_yz(p_stf_w, p_tgt, L1_h, L2_h, bend_sign=1.0)
            a1 = _angle_yz(p_hck_w - p_stf_w)
            a2 = _angle_yz(p_ft_w - p_hck_w)
            a3 = -0.5 * math.pi - h_tilt
            b_list = [pb_map[f"Bone_{label}_Upper"], pb_map[f"Bone_{label}_Gaskin"], pb_map[f"Bone_{label}_Cannon"], pb_map[f"Bone_{label}_Hoof"]]
            _set_sagittal_chain_rotations(b_list, [a0_fem, a1, a2, a3], s_rx)
            for b in b_list:
                b.keyframe_insert(data_path="rotation_quaternion", frame=frame)

        # 4. Expressive Equine Neck, Head & Ears (Wake-up -> Door Focus -> Gallop Counter-Bob -> Brake Gaze!)
        n1_r = (pb_map["Bone_Neck_1"].bone.tail_local - pb_map["Bone_Neck_1"].bone.head_local).normalized()
        n2_r = (pb_map["Bone_Neck_2"].bone.tail_local - pb_map["Bone_Neck_2"].bone.head_local).normalized()
        hd_r = (pb_map["Bone_Head"].bone.tail_local - pb_map["Bone_Head"].bone.head_local).normalized()

        f_fl = float(frame)
        wake_t = _smoothstep(18.0, 44.0, f_fl)
        coil_t = _smoothstep(62.0, 84.0, f_fl) * (1.0 - _smoothstep(86.0, 115.0, f_fl))
        run_t = _smoothstep(80.0, 120.0, f_fl) * (1.0 - b_mix) * (1.0 - h_mix)

        # Pitch offsets (+ flips downward / - raises proudly up)
        dp_wake = math.radians(15.0) * (1.0 - wake_t)
        dp_coil = math.radians(8.0) * coil_t
        dp_gal_nod = (math.radians(7.0) * math.sin(2.0 * math.pi * u + 0.85) * (0.35 + 0.65 * g_mix)) * run_t
        dp_run_reach = math.radians(11.0) * g_mix * (1.0 - b_mix) * (1.0 - h_mix)
        dp_brake_lift = math.radians(-10.0) * b_mix + math.radians(-3.5) * h_mix

        ang_n1 = _angle_yz(n1_r) - (dp_wake + dp_coil + dp_run_reach + dp_gal_nod + dp_brake_lift)
        ang_n2 = _angle_yz(n2_r) - (dp_wake * 1.1 + dp_coil * 0.8 + dp_run_reach * 0.7 + dp_gal_nod * 0.9 + dp_brake_lift * 1.1)
        ang_hd = _angle_yz(hd_r) - (dp_wake * 0.6 - dp_coil * 0.5 - dp_run_reach * 0.4 + dp_gal_nod * 0.5 + dp_brake_lift * 0.6)
        _set_sagittal_chain_rotations([pb_map["Bone_Neck_1"], pb_map["Bone_Neck_2"], pb_map["Bone_Head"]], [ang_n1, ang_n2, ang_hd], s_rx)

        # Turn Nose & Gaze toward -X Camera (+ve around ax_z_loc swings snout left toward -X lens!)
        yaw_s1 = math.radians(15.0) * _smoothstep(20.0, 46.0, f_fl) * (1.0 - _smoothstep(58.0, 74.0, f_fl))
        yaw_s4 = math.radians(11.0) * h_mix
        tot_yaw = yaw_s1 + yaw_s4
        if abs(tot_yaw) > 1e-4:
            ax_z_loc = (pb_map["Bone_Head"].bone.matrix_local.to_3x3().inverted() @ Vector((0.0, 0.0, 1.0))).normalized()
            q_yaw = Quaternion(ax_z_loc, tot_yaw)
            q_roll = Quaternion((0.0, 1.0, 0.0), -0.18 * tot_yaw)
            pb_map["Bone_Head"].rotation_quaternion = pb_map["Bone_Head"].rotation_quaternion @ q_yaw @ q_roll

        for bnm in ("Bone_Neck_1", "Bone_Neck_2", "Bone_Head"):
            pb_map[bnm].keyframe_insert(data_path="rotation_quaternion", frame=frame)

        # Radar Antenna Ears (swept sleekly back during sleep -> alert forward snap -> subtle gallop breeze!)
        e_sleep = math.radians(-28.0) * (1.0 - _smoothstep(18.0, 32.0, f_fl))
        e_snap = math.radians(14.0) * _smoothstep(30.0, 38.0, f_fl) * (1.0 - _smoothstep(45.0, 56.0, f_fl))
        e_gal = (math.radians(-6.0) + math.radians(4.5) * math.sin(2.0 * math.pi * u)) * run_t
        for s_ear, bnm in [(-1.0, "Bone_Ear_L"), (1.0, "Bone_Ear_R")]:
            pb_e = pb_map[bnm]
            pb_e.rotation_mode = "XYZ"
            pb_e.rotation_euler = (e_sleep + e_snap + e_gal, s_ear * math.radians(4.0) * run_t, 0.0)
            pb_e.keyframe_insert(data_path="rotation_euler", frame=frame)

        # 5. Aerodynamic Whip Tail (hangs still -> streams horizontally in wind during gallop -> whips on halt!)
        stream = _smoothstep(84.0, 185.0, f_fl) * (1.0 - _smoothstep(295.0, 342.0, f_fl))
        whip = math.sin(2.0 * math.pi * u) * (0.4 + 0.6 * stream) * _smoothstep(80.0, 100.0, f_fl) * (1.0 - _smoothstep(315.0, 348.0, f_fl))
        t_br = math.radians(-18.0) * b_mix
        t1_rx = _angle_yz(pb_map["Bone_Tail_1"].bone.tail_local - pb_map["Bone_Tail_1"].bone.head_local) - math.radians(-38.0) * stream + math.radians(8.0) * whip - t_br
        t2_rx = _angle_yz(pb_map["Bone_Tail_2"].bone.tail_local - pb_map["Bone_Tail_2"].bone.head_local) - math.radians(-58.0) * stream + math.radians(14.0) * whip - t_br * 1.1
        t3_rx = _angle_yz(pb_map["Bone_Tail_3"].bone.tail_local - pb_map["Bone_Tail_3"].bone.head_local) - math.radians(-70.0) * stream + math.radians(20.0) * whip - t_br * 1.2
        _set_sagittal_chain_rotations([pb_map["Bone_Tail_1"], pb_map["Bone_Tail_2"], pb_map["Bone_Tail_3"]], [t1_rx, t2_rx, t3_rx], s_rx)
        for bnm in ("Bone_Tail_1", "Bone_Tail_2", "Bone_Tail_3"):
            pb_map[bnm].keyframe_insert(data_path="rotation_quaternion", frame=frame)

    bpy.ops.object.mode_set(mode="OBJECT")
    arm_obj.hide_viewport = True
    arm_obj.hide_render = True

    # Pass 4: Keyframe Optic Eye Ignition Curve + Volumetric Head Optic Spotlight!
    mat_glow = mats["optic_glow"]
    bsdf_g = mat_glow.node_tree.nodes.get("Principled BSDF")
    if bsdf_g and "Emission Strength" in bsdf_g.inputs:
        em_in = bsdf_g.inputs["Emission Strength"]
        for fr, val in [(1, 0.0), (14, 0.0), (22, 36.0), (38, 16.0), (282, 16.0), (315, 24.0), (360, 18.0)]:
            em_in.default_value = val
            em_in.keyframe_insert(data_path="default_value", frame=fr)

    eye_light = bpy.data.lights.get("Light_HeadOpticBeam")
    if eye_light:
        for fr, val in [(1, 0.0), (14, 0.0), (24, 240.0), (42, 120.0), (282, 120.0), (330, 160.0), (360, 130.0)]:
            eye_light.energy = val
            eye_light.keyframe_insert(data_path="energy", frame=fr)

    return body_y_frames, impact_events


def build_hoof_spark_fx(col_fx, impact_events):
    """Spawn crisp ember-orange metallic impact spark streaks synchronized to exact hoof touchdown events!"""
    mat_spark = bpy.data.materials.new("FX_ImpactSpark")
    mat_spark.use_nodes = True
    bsdf = mat_spark.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (1.0, 0.45, 0.06, 1.0)
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.52, 0.10, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 26.0

    # Filter & group impacts cleanly (max ~22 bursts across Shot 2..4 so render stays lightning fast!)
    filtered = []
    for ev in impact_events:
        if not filtered or abs(ev[1] - filtered[-1][1]) >= 2.2 or ev[0] != filtered[-1][0]:
            filtered.append(ev)

    rng = random.Random(707)
    spark_objs = []
    for idx, (label, f_hit, x_h, y_h, spd, inten) in enumerate(filtered[:26]):
        f0 = int(round(f_hit))
        n_shards = 6
        for k in range(n_shards):
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((0.0045, 0.055 * (0.7 + 0.5 * inten), 0.0045, 1.0)))
            mesh = bpy.data.meshes.new(f"Spark_{idx}_{k}")
            bm.to_mesh(mesh)
            bm.free()
            obj = bpy.data.objects.new(f"Spark_{idx}_{k}", mesh)
            obj.data.materials.append(mat_spark)
            col_fx.objects.link(obj)

            ang = rng.uniform(-0.85, 0.85)
            # Sparks shoot UP and BACKWARD (+Y) from moving hoof strike, or FORWARD (-Y) during Shot 4 braking skid!
            dir_y = -1.0 if f0 >= 286 else 1.0
            vx = math.sin(ang) * rng.uniform(0.9, 2.4) * inten
            vy = dir_y * math.cos(ang) * rng.uniform(1.4, 3.8) * inten
            vz = rng.uniform(0.8, 2.5) * inten
            dur = rng.randint(4, 7)

            # Hide completely outside [f0, f0+dur] using instant scale=0
            obj.scale = (0.0, 0.0, 0.0)
            obj.location = (x_h, y_h, 0.015)
            obj.keyframe_insert(data_path="scale", frame=max(1, f0 - 1))
            obj.keyframe_insert(data_path="location", frame=max(1, f0 - 1))

            for dt_f in range(0, dur + 1):
                tt = dt_f / 24.0
                px = x_h + vx * tt
                py = y_h + vy * tt
                pz = max(0.012, 0.015 + vz * tt - 4.9 * tt * tt)
                sc = max(0.15, 1.0 - (dt_f / float(dur + 1)))
                obj.location = (px, py, pz)
                obj.scale = (sc, sc, sc)
                vel = Vector((vx, vy, vz - 9.8 * tt))
                if vel.length > 1e-4:
                    obj.rotation_euler = vel.normalized().to_track_quat("Y", "Z").to_euler()
                obj.keyframe_insert(data_path="location", frame=f0 + dt_f)
                obj.keyframe_insert(data_path="scale", frame=f0 + dt_f)
                obj.keyframe_insert(data_path="rotation_euler", frame=f0 + dt_f)

            obj.scale = (0.0, 0.0, 0.0)
            obj.keyframe_insert(data_path="scale", frame=min(360, f0 + dur + 1))
            spark_objs.append(obj)

    return spark_objs
