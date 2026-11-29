import math
import bmesh
import bpy
from mathutils import Vector, Matrix
from horse_utils import (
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


def _append_sculpted_strut_plate(bm, p_top, p_bot, half_w_top, half_w_bot, depth_top, depth_bot, dir_front=Vector((0, -1, 0))):
    """Create faceted aerodynamic armor limb strut lofted from p_top to p_bot."""
    pt, pb = Vector(p_top), Vector(p_bot)
    ax = (pb - pt).normalized()
    fwd = (dir_front - ax * dir_front.dot(ax)).normalized()
    side = ax.cross(fwd).normalized()
    rings = []
    for t_s, hw, dp in [(0.04, half_w_top, depth_top), (0.35, half_w_top * 1.08, depth_top * 1.08), (0.70, half_w_bot * 1.10, depth_bot * 1.05), (0.96, half_w_bot, depth_bot)]:
        pc = pt.lerp(pb, t_s)
        ring = []
        for k in range(12):
            a = 2.0 * math.pi * k / 12.0
            ca, sa = math.cos(a), math.sin(a)
            sx = hw * math.copysign(abs(ca) ** 0.55, ca)
            sy = dp * math.copysign(abs(sa) ** 0.55, sa)
            ring.append(pc + side * sx + fwd * sy)
        rings.append(ring)
    loft_rings(bm, rings, closed_u=True, cap_ends=True)


def _append_orange_shin_shroud(bm, p_top, p_bot, dir_front=Vector((0, -1, 0)), is_hind=False):
    """Build vibrant orange front cannon / gaskin shroud plate matching LEG / JOINT DETAIL!"""
    pt, pb = Vector(p_top), Vector(p_bot)
    ax = (pb - pt).normalized()
    fwd = (dir_front - ax * dir_front.dot(ax)).normalized()
    side = ax.cross(fwd).normalized()
    rings = []
    span = [(0.08, 0.025, 0.018), (0.35, 0.032, 0.026), (0.68, 0.026, 0.022), (0.90, 0.018, 0.014)]
    if is_hind:
        span = [(0.12, 0.036, 0.026), (0.45, 0.044, 0.034), (0.78, 0.032, 0.024), (0.94, 0.022, 0.016)]
    for t_s, hw, dp in span:
        pc = pt.lerp(pb, t_s) + fwd * 0.014
        ring = []
        # Half-C wrap covering front + outer sides cleanly over dark cannon frame
        for k in range(10):
            ang = -0.58 * math.pi + (k / 9.0) * (1.16 * math.pi)
            ring.append(pc + side * (hw * math.sin(ang)) + fwd * (dp * math.cos(ang)))
        # Inner thickness curve closing C shell cleanly
        for k in range(9, -1, -1):
            ang = -0.58 * math.pi + (k / 9.0) * (1.16 * math.pi)
            ring.append(pc + side * (hw * 0.72 * math.sin(ang)) + fwd * (dp * 0.62 * math.cos(ang)))
        rings.append(ring)
    loft_rings(bm, rings, closed_u=True, cap_ends=True)


def _build_robotic_hoof(col, mats, arm_obj, bone_nm, p_fetlock, p_hoof_bot, pitch_tilt=0.0):
    """Slotted matte-black equine hoof with visible internal shock pin & treaded rubber sole."""
    bm_bk = bmesh.new()
    bm_ch = bmesh.new()
    bm_rb = bmesh.new()

    pf, pb = Vector(p_fetlock), Vector(p_hoof_bot)
    # Build hoof base cone along floor-aligned frame (or tilted slightly on lifted foreleg!)
    rot_h = Matrix.Rotation(math.radians(pitch_tilt), 4, (1, 0, 0))
    c_mid = pb.lerp(pf, 0.45)

    # Outer tapered equine hoof body (broader rounded toe front, dual rear heel buttresses!)
    rings = []
    for rn, zz_off, rx, ry, y_off in [
        (0.0, -0.042, 0.052, 0.064, -0.008),
        (0.45, -0.010, 0.044, 0.054, -0.004),
        (0.85, 0.026, 0.036, 0.044, 0.0),
        (1.0, 0.040, 0.030, 0.038, 0.0),
    ]:
        ring = []
        for i in range(20):
            a = 2.0 * math.pi * i / 20.0
            # Flat rear heel cutoff (+Y), smooth broad arched toe (-Y)
            ca, sa = math.cos(a), math.sin(a)
            px = rx * math.copysign(abs(ca) ** 0.75, ca)
            py = ry * (0.72 if sa > 0 else 1.05) * sa + y_off
            lp = rot_h @ Vector((px, py, zz_off))
            ring.append(c_mid + lp)
        rings.append(ring)
    loft_rings(bm_bk, rings, closed_u=True, cap_ends=True)

    # Molded rubber traction sole base
    bmesh.ops.create_cone(
        bm_rb, cap_ends=True, cap_tris=False, segments=20,
        radius1=0.052, radius2=0.050, depth=0.012,
        matrix=Matrix.Translation(c_mid + rot_h @ Vector((0, -0.006, -0.046))) @ rot_h,
    )
    # Internal vertical steel shock absorber pin & clean suspension bracket (no silver jagged overlap!)
    for s in (-1.0, 1.0):
        # Matte-black recessed bracket shoulder
        bmesh.ops.create_cube(
            bm_bk, size=1.0,
            matrix=Matrix.Translation(c_mid + rot_h @ Vector((s * 0.036, 0.006, -0.004))) @ rot_h @ Matrix.Diagonal((0.012, 0.014, 0.032, 1.0)),
        )
        append_bolt(
            bm_ch,
            c_mid + rot_h @ Vector((s * 0.044, 0.008, 0.002)),
            rot_h @ Vector((s, 0.0, 0.0)),
            radius=0.0056, height=0.0032, segs=6,
        )
    # Front hoof vertical central expansion seam trim
    bmesh.ops.create_cube(
        bm_rb, size=1.0,
        matrix=Matrix.Translation(c_mid + rot_h @ Vector((0.0, -0.056, -0.012))) @ rot_h @ Matrix.Diagonal((0.007, 0.010, 0.048, 1.0)),
    )
    # Rear heel shock damper bridge cylinder
    append_hydraulic_cylinder(
        bm_bk, bm_ch,
        pf + Vector((0, 0.022, -0.01)), c_mid + rot_h @ Vector((0, 0.035, -0.02)),
        barrel_r=0.010, rod_r=0.0055,
    )

    objs = []
    for part, bm, mat, bv in [
        ("HoofShell", bm_bk, mats["frame_black"], 0.002),
        ("HoofSole", bm_rb, mats["rubber"], 0.001),
        ("HoofShockPins", bm_ch, mats["chrome"], 0.001),
    ]:
        o = make_obj(f"{bone_nm}_{part}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=bone_nm)
        add_bevel(o, width=bv, segments=2)
        objs.append(o)
    return objs


def build_legs_and_tail(col, mats, arm_obj):
    objs = []

    # === 1. FORELEG PAIRS (Left Lifted Prance vs Right Planted) ===
    fore_specs = [
        ("FL", -1.0, Vector((-0.108, -0.18, 0.74)), Vector((-0.108, -0.45, 0.43)), Vector((-0.108, -0.31, 0.16)), Vector((-0.108, -0.26, 0.085)), 32.0),
        ("FR", 1.0, Vector((0.108, -0.18, 0.74)), Vector((0.108, -0.09, 0.39)), Vector((0.108, -0.10, 0.14)), Vector((0.108, -0.10, 0.048)), 0.0),
    ]
    for label, side, p_sh, p_kn, p_ft, p_hf, h_tilt in fore_specs:
        b_up = f"Bone_{label}_Upper"
        b_lo = f"Bone_{label}_Lower"
        b_hf = f"Bone_{label}_Hoof"

        # A) Upper Arm Strut + Rear Bypass Actuator + Exposed Hydraulic Damper + Shoulder Y-Clevis
        bm_up_dk = bmesh.new()
        bm_up_gr = bmesh.new()
        bm_up_or = bmesh.new()
        bm_up_ch = bmesh.new()
        bm_up_cb = bmesh.new()

        _append_sculpted_strut_plate(bm_up_gr, p_sh, p_kn, 0.048, 0.034, 0.056, 0.036, dir_front=Vector((0, -1, 0)))
        # Inner & outer dark anodized mechanical flank ribs + shoulder damper collar
        _append_sculpted_strut_plate(bm_up_dk, p_sh + Vector((0, 0.025, 0)), p_kn + Vector((0, 0.022, 0)), 0.026, 0.022, 0.028, 0.022, dir_front=Vector((0, -1, 0)))
        append_hydraulic_cylinder(
            bm_up_dk, bm_up_ch,
            p_sh + Vector((0, 0.040, -0.02)), p_kn + Vector((0, 0.036, 0.02)),
            barrel_r=0.015, rod_r=0.0085,
        )
        # Signature braided hydraulic hose looping neatly behind upper arm (clears thigh cleanly!)
        append_cabled_harness(
            bm_up_cb, bm_up_ch,
            [p_sh + Vector((side * 0.028, 0.042, 0.04)), p_sh.lerp(p_kn, 0.5) + Vector((side * 0.048, 0.064, 0.0)), p_kn + Vector((side * 0.032, 0.044, -0.01))],
            radius=0.0050, crimp_fracs=(0.12, 0.88),
        )
        # Upper forearm panel bolts & lower clevis pin boss
        for frac in (0.28, 0.65):
            append_bolt(bm_up_ch, p_sh.lerp(p_kn, frac) + Vector((side * 0.044, -0.012, 0)), (side, 0, 0), radius=0.004, height=0.0025)
            append_bolt(bm_up_ch, p_sh.lerp(p_kn, frac) + Vector((side * 0.044, 0.014, 0)), (side, 0, 0), radius=0.004, height=0.0025)

        for pt, bm, mat, bv in [
            ("UpDark", bm_up_dk, mats["frame_black"], 0.002),
            ("UpGray", bm_up_gr, mats["shell_gray"], 0.0025),
            ("UpChrome", bm_up_ch, mats["chrome"], 0.001),
            ("UpCable", bm_up_cb, mats["cable_red"], 0.0),
        ]:
            if len(bm.verts) > 0:
                o = make_obj(f"Leg_{label}_{pt}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_up)
                if bv > 0:
                    add_bevel(o, width=bv, segments=2)
                objs.append(o)
            else:
                bm.free()
        bm_up_or.free()

        # B) Lower Cannon + Signature Knee Rotary Encoder Drum + Orange Front Shin Shroud + Fetlock Drum + Chrome Piston!
        bm_lo_dk = bmesh.new()
        bm_lo_or = bmesh.new()
        bm_lo_ch = bmesh.new()
        bm_lo_gn = bmesh.new()

        # Knee Rotary Drum (with orange outer encoder collars + 8 Allen bolts!)
        append_rotary_drum(bm_lo_dk, bm_lo_or, bm_lo_ch, center=p_kn, axis=(1, 0, 0), radius=0.040, width=0.068, ring_rad=0.025)
        # Fetlock Ankle Rotary Drum
        append_rotary_drum(bm_lo_dk, bm_lo_or, bm_lo_ch, center=p_ft, axis=(1, 0, 0), radius=0.030, width=0.056, ring_rad=0.018)

        # Dark Rear Structural Cannon Frame + Orange Molded Front Shin Armor Shield!
        _append_sculpted_strut_plate(bm_lo_dk, p_kn, p_ft, 0.026, 0.020, 0.028, 0.022, dir_front=Vector((0, -1, 0)))
        _append_orange_shin_shroud(bm_lo_or, p_kn, p_ft, dir_front=Vector((0, -1, 0)), is_hind=False)
        for sf_b in (0.24, 0.72):
            append_bolt(bm_lo_ch, p_kn.lerp(p_ft, sf_b) + Vector((side * 0.024, -0.020, 0.0)), (side, -0.35, 0), radius=0.0032, height=0.0020)
        # Parallel rear chrome shock piston behind shin
        append_hydraulic_cylinder(
            bm_lo_gn, bm_lo_ch,
            p_kn + Vector((0, 0.030, -0.03)), p_ft + Vector((0, 0.026, 0.02)),
            barrel_r=0.010, rod_r=0.006,
        )

        for pt, bm, mat, bv in [
            ("LoDark", bm_lo_dk, mats["frame_black"], 0.002),
            ("LoOrange", bm_lo_or, mats["accent_orange"], 0.0022),
            ("LoGun", bm_lo_gn, mats["gunmetal"], 0.0018),
            ("LoChrome", bm_lo_ch, mats["chrome"], 0.001),
        ]:
            o = make_obj(f"Leg_{label}_{pt}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_lo)
            if bv > 0:
                add_bevel(o, width=bv, segments=2)
            objs.append(o)

        objs.extend(_build_robotic_hoof(col, mats, arm_obj, b_hf, p_ft, p_hf, pitch_tilt=h_tilt))

    # === 2. HINDLEG PAIRS (Left Forward Stance vs Right Trailing Stance) ===
    hind_specs = [
        ("BL", -1.0, Vector((-0.115, 0.52, 0.78)), Vector((-0.115, 0.47, 0.60)), Vector((-0.115, 0.71, 0.36)), Vector((-0.115, 0.62, 0.13)), Vector((-0.115, 0.61, 0.048))),
        ("BR", 1.0, Vector((0.115, 0.52, 0.78)), Vector((0.115, 0.48, 0.60)), Vector((0.115, 0.77, 0.36)), Vector((0.115, 0.70, 0.13)), Vector((0.115, 0.69, 0.048))),
    ]
    for label, side, p_hip, p_stf, p_hck, p_ft, p_hf in hind_specs:
        b_up = f"Bone_{label}_Upper"
        b_gk = f"Bone_{label}_Gaskin"
        b_cn = f"Bone_{label}_Cannon"
        b_hf = f"Bone_{label}_Hoof"

        # A) Femur Upper Link (hip -> stifle inside lower drum arc)
        bm_u = bmesh.new()
        _append_sculpted_strut_plate(bm_u, p_hip, p_stf, 0.048, 0.040, 0.056, 0.044, dir_front=Vector((0, -1, 0)))
        o_u = make_obj(f"Leg_{label}_UpperFemur", bm_u, col, mat=mats["frame_black"], smooth=True, parent=arm_obj, bone_name=b_up)
        add_bevel(o_u, width=0.0025, segments=2)
        objs.append(o_u)

        # B) Gaskin Tibia Strut (stifle -> hock) with Vibrant Orange Outer Shield + Rear Chrome Damper!
        bm_g_dk = bmesh.new()
        bm_g_gr = bmesh.new()
        bm_g_or = bmesh.new()
        bm_g_ch = bmesh.new()
        _append_sculpted_strut_plate(bm_g_gr, p_stf, p_hck, 0.040, 0.032, 0.048, 0.036, dir_front=Vector((0, -1, 0)))
        _append_orange_shin_shroud(bm_g_or, p_stf, p_hck, dir_front=Vector((0, -1, 0)), is_hind=True)
        append_hydraulic_cylinder(
            bm_g_dk, bm_g_ch,
            p_stf + Vector((0, 0.042, -0.02)), p_hck + Vector((0, 0.035, 0.02)),
            barrel_r=0.015, rod_r=0.0085,
        )
        for pt, bm, mat, bv in [
            ("GkDark", bm_g_dk, mats["frame_black"], 0.002),
            ("GkGray", bm_g_gr, mats["shell_gray"], 0.0025),
            ("GkOrange", bm_g_or, mats["accent_orange"], 0.0025),
            ("GkChrome", bm_g_ch, mats["chrome"], 0.001),
        ]:
            o = make_obj(f"Leg_{label}_{pt}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_gk)
            add_bevel(o, width=bv, segments=2)
            objs.append(o)

        # C) Hind Cannon (hock -> fetlock) with Hock Drum + Fetlock Drum + Gunmetal/Chrome Damper + Subtle Side Orange Trim
        bm_c_dk = bmesh.new()
        bm_c_or = bmesh.new()
        bm_c_ch = bmesh.new()
        bm_c_gn = bmesh.new()

        append_rotary_drum(bm_c_dk, bm_c_or, bm_c_ch, center=p_hck, axis=(1, 0, 0), radius=0.042, width=0.070, ring_rad=0.026)
        append_rotary_drum(bm_c_dk, bm_c_or, bm_c_ch, center=p_ft, axis=(1, 0, 0), radius=0.030, width=0.056, ring_rad=0.018)
        _append_sculpted_strut_plate(bm_c_dk, p_hck, p_ft, 0.026, 0.020, 0.030, 0.022, dir_front=Vector((0, -1, 0)))
        append_hydraulic_cylinder(
            bm_c_gn, bm_c_ch,
            p_hck + Vector((0, 0.034, -0.02)), p_ft + Vector((0, 0.028, 0.02)),
            barrel_r=0.011, rod_r=0.0065,
        )
        for pt, bm, mat, bv in [
            ("CnDark", bm_c_dk, mats["frame_black"], 0.002),
            ("CnOrange", bm_c_or, mats["accent_orange"], 0.002),
            ("CnGun", bm_c_gn, mats["gunmetal"], 0.0018),
            ("CnChrome", bm_c_ch, mats["chrome"], 0.001),
        ]:
            o = make_obj(f"Leg_{label}_{pt}", bm, col, mat=mat, smooth=True, parent=arm_obj, bone_name=b_cn)
            add_bevel(o, width=bv, segments=2)
            objs.append(o)

        objs.extend(_build_robotic_hoof(col, mats, arm_obj, b_hf, p_ft, p_hf, pitch_tilt=0.0))

    # === 3. SEGMENTED BRAIDED WHIP TAIL (`Bone_Tail_1 .. Bone_Tail_3`) ===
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
