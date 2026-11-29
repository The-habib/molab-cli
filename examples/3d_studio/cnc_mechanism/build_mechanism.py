"""
AAA Micro-Detailed 3D Mechanical Linkage Assembly Generator v3 (Blender 5.3.0 / Cycles OptiX)
Refinements over v2:
- Deep satin anodized gunmetal steel shader + enlarged negative-fill light flags for true reference contrast
- 360-degree curved seamless white studio cyclorama dish (eliminates horizon seam in side profile)
- Unified continuous-spline top levers (zero S-curve seam/notch) nested into dark machined top U-hook slot pockets
- Re-framed macro cameras for springs/chassis and top J-hooks/hubs at f/8.0 tack-sharp DOF
- Exported at 128 samples Cycles OPTIX + OpenImageDenoise
"""

import json
import math
import os

import bmesh
import bpy
from mathutils import Matrix, Vector

# -----------------------------------------------------------------------------
# Coordinate & Scale System (Real-World Metric: 0.50 m total mechanism span)
# -----------------------------------------------------------------------------
IMG_ASPECT = 863.0 / 1024.0   # 0.8427734375
SPAN_X = 0.500                # 500 mm total width
SPAN_Y = SPAN_X * IMG_ASPECT  # 421.39 mm total height


def uv(u: float, v: float, z: float = 0.0) -> Vector:
    """Convert normalized image coordinates (u in [0..1] L->R, v in [0..1] T->B) to 3D world coords."""
    return Vector(((u - 0.5) * SPAN_X, (0.5 - v) * SPAN_Y, z))


def du(delta_u: float) -> float:
    return delta_u * SPAN_X


def dv(delta_v: float) -> float:
    return delta_v * SPAN_Y


# -----------------------------------------------------------------------------
# Scene & Collection Helpers
# -----------------------------------------------------------------------------
def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_collection(name: str):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def link_obj(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


# -----------------------------------------------------------------------------
# Procedural AAA Hard-Surface Materials (Dark Satin Anodized Gunmetal + Studio)
# -----------------------------------------------------------------------------
def create_materials():
    mats = {}

    def build_metal(name, base_dark, base_edge, rough_min, rough_max, metallic=0.82, aniso=0.55, bump_strength=0.022, coat=0.14, scale_vec=(140.0, 20.0, 90.0)):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["IOR"].default_value = 2.6
        if "Anisotropic" in bsdf.inputs:
            bsdf.inputs["Anisotropic"].default_value = aniso
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.58
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = coat
            bsdf.inputs["Coat Roughness"].default_value = 0.24

        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = scale_vec

        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 7.0
        noise.inputs["Detail"].default_value = 10.0
        noise.inputs["Roughness"].default_value = 0.65

        micro_noise = nt.nodes.new("ShaderNodeTexNoise")
        micro_noise.inputs["Scale"].default_value = 55.0
        micro_noise.inputs["Detail"].default_value = 8.0
        micro_noise.inputs["Roughness"].default_value = 0.72

        geom = nt.nodes.new("ShaderNodeNewGeometry")
        pt_ramp = nt.nodes.new("ShaderNodeValToRGB")
        pt_ramp.color_ramp.elements[0].position = 0.495
        pt_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        pt_ramp.color_ramp.elements[1].position = 0.555
        pt_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 12
        ao.inputs["Distance"].default_value = 0.018

        ao_ramp = nt.nodes.new("ShaderNodeValToRGB")
        ao_ramp.color_ramp.elements[0].position = 0.15
        ao_ramp.color_ramp.elements[0].color = (0.20, 0.20, 0.22, 1.0)
        ao_ramp.color_ramp.elements[1].position = 0.90
        ao_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

        col_mix = nt.nodes.new("ShaderNodeMix")
        col_mix.data_type = "RGBA"
        col_mix.inputs["A"].default_value = (*base_dark, 1.0)
        col_mix.inputs["B"].default_value = (*base_edge, 1.0)

        ao_mult = nt.nodes.new("ShaderNodeMix")
        ao_mult.data_type = "RGBA"
        ao_mult.blend_type = "MULTIPLY"
        ao_mult.inputs["Factor"].default_value = 0.95

        rough_map = nt.nodes.new("ShaderNodeMapRange")
        rough_map.inputs["From Min"].default_value = 0.25
        rough_map.inputs["From Max"].default_value = 0.75
        rough_map.inputs["To Min"].default_value = rough_min
        rough_map.inputs["To Max"].default_value = rough_max

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_strength
        bump.inputs["Distance"].default_value = 0.0005

        nt.links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], micro_noise.inputs["Vector"])

        nt.links.new(geom.outputs["Pointiness"], pt_ramp.inputs["Fac"])
        nt.links.new(pt_ramp.outputs["Color"], col_mix.inputs["Factor"])
        nt.links.new(ao.outputs["AO"], ao_ramp.inputs["Fac"])
        nt.links.new(col_mix.outputs["Result"], ao_mult.inputs["A"])
        nt.links.new(ao_ramp.outputs["Color"], ao_mult.inputs["B"])
        nt.links.new(ao_mult.outputs["Result"], bsdf.inputs["Base Color"])

        nt.links.new(noise.outputs["Fac"], rough_map.inputs["Value"])
        nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

        nt.links.new(micro_noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    # Calibrated dark satin anodized gunmetal steel (rich charcoal with crisp edge highlights)
    mats["gunmetal"] = build_metal(
        "Gunmetal_Primary",
        base_dark=(0.019, 0.020, 0.023),
        base_edge=(0.072, 0.076, 0.084),
        rough_min=0.23,
        rough_max=0.34,
        metallic=0.78,
        aniso=0.55,
        bump_strength=0.020,
        coat=0.16,
    )
    mats["gunmetal_dark"] = build_metal(
        "Gunmetal_Recess",
        base_dark=(0.008, 0.008, 0.010),
        base_edge=(0.032, 0.034, 0.038),
        rough_min=0.32,
        rough_max=0.45,
        metallic=0.72,
        aniso=0.30,
        bump_strength=0.016,
        coat=0.08,
    )
    mats["spring_steel"] = build_metal(
        "Spring_Steel",
        base_dark=(0.035, 0.037, 0.042),
        base_edge=(0.125, 0.132, 0.144),
        rough_min=0.16,
        rough_max=0.26,
        metallic=0.88,
        aniso=0.65,
        bump_strength=0.012,
        coat=0.12,
        scale_vec=(180.0, 180.0, 40.0),
    )
    mats["pin_steel"] = build_metal(
        "Pin_Hardened_Steel",
        base_dark=(0.028, 0.030, 0.034),
        base_edge=(0.110, 0.116, 0.128),
        rough_min=0.18,
        rough_max=0.28,
        metallic=0.86,
        aniso=0.45,
        bump_strength=0.012,
        coat=0.14,
    )

    bg = bpy.data.materials.new("Studio_Backdrop")
    bg.use_nodes = True
    nt = bg.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.94, 0.945, 0.96, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.92
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.12
    mats["backdrop"] = bg

    flag = bpy.data.materials.new("Studio_BlackFlag")
    flag.use_nodes = True
    nt = flag.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.005, 0.005, 0.006, 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    mats["black_flag"] = flag

    return mats


# -----------------------------------------------------------------------------
# Precision Geometry Primitives (Booleans -> Bevel -> WeightedNormal)
# -----------------------------------------------------------------------------
def add_finish_modifiers(obj, bevel_width: float = 0.00035, bevel_segments: int = 2, smooth: bool = True):
    if smooth:
        for p in obj.data.polygons:
            p.use_smooth = True
    if bevel_width > 0.0:
        bev = obj.modifiers.new("Bevel", "BEVEL")
        bev.width = bevel_width
        bev.segments = bevel_segments
        bev.limit_method = "ANGLE"
        bev.angle_limit = math.radians(32.0)
        bev.harden_normals = False
        wn = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        wn.keep_sharp = True


def create_obj_from_bm(bm: bmesh.types.BMesh, name: str, mat, col, bevel_width: float = 0.00035, bevel_segments: int = 2, smooth: bool = True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    link_obj(obj, col)
    if mat:
        obj.data.materials.append(mat)
    add_finish_modifiers(obj, bevel_width=bevel_width, bevel_segments=bevel_segments, smooth=smooth)
    return obj


def make_swept_tube_points(name: str, points, radius: float, mat, col, ring_segs: int = 18, cap_ends: bool = True, closed: bool = False, bevel_ends_spheres: bool = True):
    bm = bmesh.new()
    pts = [Vector(p) for p in points]
    n = len(pts)
    if n < 2:
        bm.free()
        return None

    rings = []
    prev_normal = None
    for i, p in enumerate(pts):
        if closed:
            t = (pts[(i + 1) % n] - pts[(i - 1) % n]).normalized()
        elif i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == n - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t1 = (pts[i] - pts[i - 1]).normalized()
            t2 = (pts[i + 1] - pts[i]).normalized()
            t = t1 + t2
            t = t.normalized() if t.length > 1e-6 else t1

        if prev_normal is None:
            ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.9 else Vector((1.0, 0.0, 0.0))
            n_vec = t.cross(ref).normalized()
        else:
            n_vec = prev_normal - t * prev_normal.dot(t)
            if n_vec.length < 1e-6:
                ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.9 else Vector((1.0, 0.0, 0.0))
                n_vec = t.cross(ref).normalized()
            else:
                n_vec.normalize()
        prev_normal = n_vec
        b_vec = t.cross(n_vec).normalized()

        ring = []
        for s in range(ring_segs):
            ang = 2.0 * math.pi * s / ring_segs
            v_pos = p + (n_vec * math.cos(ang) + b_vec * math.sin(ang)) * radius
            ring.append(bm.verts.new(v_pos))
        rings.append(ring)

    ring_count = len(rings)
    for i in range(ring_count - (0 if closed else 1)):
        r0 = rings[i]
        r1 = rings[(i + 1) % ring_count]
        for s in range(ring_segs):
            s_next = (s + 1) % ring_segs
            bm.faces.new((r0[s], r0[s_next], r1[s_next], r1[s]))

    if not closed and cap_ends:
        if bevel_ends_spheres:
            t_start = (pts[0] - pts[1]).normalized()
            r_cur = rings[0]
            for k in range(1, 5):
                phi = (math.pi / 2.0) * (k / 5.0)
                rad_k = radius * math.cos(phi)
                off_k = radius * math.sin(phi)
                c_k = pts[0] + t_start * off_k
                new_r = []
                for v in r_cur:
                    radial = v.co - pts[0]
                    radial_ortho = (radial - t_start * radial.dot(t_start)).normalized()
                    new_r.append(bm.verts.new(c_k + radial_ortho * rad_k))
                for s in range(ring_segs):
                    sn = (s + 1) % ring_segs
                    bm.faces.new((r_cur[sn], r_cur[s], new_r[s], new_r[sn]))
                r_cur = new_r
            tip_s = bm.verts.new(pts[0] + t_start * radius)
            for s in range(ring_segs):
                sn = (s + 1) % ring_segs
                bm.faces.new((r_cur[sn], r_cur[s], tip_s))

            t_end = (pts[-1] - pts[-2]).normalized()
            r_cur = rings[-1]
            for k in range(1, 5):
                phi = (math.pi / 2.0) * (k / 5.0)
                rad_k = radius * math.cos(phi)
                off_k = radius * math.sin(phi)
                c_k = pts[-1] + t_end * off_k
                new_r = []
                for v in r_cur:
                    radial = v.co - pts[-1]
                    radial_ortho = (radial - t_end * radial.dot(t_end)).normalized()
                    new_r.append(bm.verts.new(c_k + radial_ortho * rad_k))
                for s in range(ring_segs):
                    sn = (s + 1) % ring_segs
                    bm.faces.new((r_cur[s], r_cur[sn], new_r[sn], new_r[s]))
                r_cur = new_r
            tip_e = bm.verts.new(pts[-1] + t_end * radius)
            for s in range(ring_segs):
                sn = (s + 1) % ring_segs
                bm.faces.new((r_cur[s], r_cur[sn], tip_e))
        else:
            bm.faces.new(list(reversed(rings[0])))
            bm.faces.new(rings[-1])

    return create_obj_from_bm(bm, name, mat, col, bevel_width=0.0, smooth=True)


def make_unified_lever_strip(name: str, points, width: float, thickness: float, mat, col,
                             hole_end: float = 0.0, round_end: bool = True, bevel_w: float = 0.00032):
    """
    Sweep one seamless chamfered rectangular-section strip along an entire 3D path
    (J-hook -> S-bend -> vertical stem) with optional rounded bottom nose & bore hole!
    """
    bm = bmesh.new()
    pts = [Vector(p) for p in points]
    n = len(pts)
    if n < 2:
        bm.free()
        return None

    hw = width * 0.5
    ht = thickness * 0.5
    c = 0.22
    prof = [
        (hw, ht * (1 - c)),
        (hw * (1 - c), ht),
        (-hw * (1 - c), ht),
        (-hw, ht * (1 - c)),
        (-hw, -ht * (1 - c)),
        (-hw * (1 - c), -ht),
        (hw * (1 - c), -ht),
        (hw, -ht * (1 - c)),
    ]
    n_prof = len(prof)

    rings = []
    for i, p in enumerate(pts):
        if i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == n - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t1 = (pts[i] - pts[i - 1]).normalized()
            t2 = (pts[i + 1] - pts[i]).normalized()
            t = (t1 + t2).normalized()

        nx = Vector((1.0, 0.0, 0.0))
        bz = t.cross(nx).normalized()
        nx = bz.cross(t).normalized()
        ring = [bm.verts.new(p + nx * px + bz * pz) for (px, pz) in prof]
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for s in range(n_prof):
            sn = (s + 1) % n_prof
            bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))

    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])

    obj = create_obj_from_bm(bm, name, mat, col, bevel_width=0.0, smooth=True)

    # Rounded end boss at bottom if requested (clean overlapping welded cylinder + bore!)
    if round_end:
        p_end = pts[-1]
        bm_cap = bmesh.new()
        bmesh.ops.create_cone(
            bm_cap, cap_ends=True, cap_tris=False, segments=24,
            radius1=hw, radius2=hw, depth=thickness,
            matrix=Matrix.Translation(p_end)
        )
        cap_obj = create_obj_from_bm(bm_cap, f"{name}_cap_tmp", None, col, bevel_width=0.0, smooth=False)
        mod_u = obj.modifiers.new("CapUnion", "BOOLEAN")
        mod_u.operation = "UNION"
        mod_u.object = cap_obj
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod_u.name)
        bpy.data.objects.remove(cap_obj, do_unlink=True)

    if hole_end > 0.0:
        p_end = pts[-1]
        bm_h = bmesh.new()
        bmesh.ops.create_cone(
            bm_h, cap_ends=True, cap_tris=False, segments=24,
            radius1=hole_end, radius2=hole_end, depth=thickness * 3.0,
            matrix=Matrix.Translation(p_end)
        )
        hole_obj = create_obj_from_bm(bm_h, f"{name}_hole_tmp", None, col, bevel_width=0.0, smooth=False)
        mod_d = obj.modifiers.new("HoleBool", "BOOLEAN")
        mod_d.operation = "DIFFERENCE"
        mod_d.object = hole_obj
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod_d.name)
        bpy.data.objects.remove(hole_obj, do_unlink=True)

    add_finish_modifiers(obj, bevel_width=bevel_w, bevel_segments=2, smooth=True)
    return obj


def make_capsule_bar(name: str, p1: Vector, p2: Vector, width: float, thickness: float, mat, col,
                     round_top: bool = True, round_bot: bool = True,
                     groove: bool = False, hole_top: float = 0.0, hole_bot: float = 0.0,
                     bevel_w: float = 0.00036):
    p1 = Vector(p1)
    p2 = Vector(p2)
    z_mid = 0.5 * (p1.z + p2.z)
    v1 = Vector((p1.x, p1.y, 0.0))
    v2 = Vector((p2.x, p2.y, 0.0))
    axis = v2 - v1
    length = axis.length
    if length < 1e-6:
        return None
    dir_y = axis.normalized()
    dir_x = Vector((dir_y.y, -dir_y.x, 0.0)).normalized()
    center = 0.5 * (v1 + v2) + Vector((0.0, 0.0, z_mid))

    hw = width * 0.5
    hl = length * 0.5
    pts_2d = []
    if round_top:
        for i in range(11):
            ang = math.pi * (i / 10.0)
            pts_2d.append((hw * math.cos(ang), hl + hw * math.sin(ang)))
    else:
        pts_2d.extend([(hw, hl), (-hw, hl)])

    if round_bot:
        for i in range(11):
            ang = math.pi + math.pi * (i / 10.0)
            pts_2d.append((hw * math.cos(ang), -hl + hw * math.sin(ang)))
    else:
        pts_2d.extend([(-hw, -hl), (hw, -hl)])

    bm = bmesh.new()
    hz = thickness * 0.5
    front_verts = [bm.verts.new(center + dir_x * lx + dir_y * ly + Vector((0, 0, hz))) for lx, ly in pts_2d]
    back_verts = [bm.verts.new(center + dir_x * lx + dir_y * ly + Vector((0, 0, -hz))) for lx, ly in pts_2d]

    n = len(pts_2d)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((front_verts[i], front_verts[j], back_verts[j], back_verts[i]))
    bm.faces.new(front_verts)
    bm.faces.new(list(reversed(back_verts)))

    obj = create_obj_from_bm(bm, name, mat, col, bevel_width=0.0, smooth=True)

    for hole_r, ly_off in ((hole_top, hl), (hole_bot, -hl)):
        if hole_r > 0.0:
            bm_h = bmesh.new()
            h_pos = center + dir_y * ly_off
            bmesh.ops.create_cone(
                bm_h, cap_ends=True, cap_tris=False, segments=24,
                radius1=hole_r, radius2=hole_r, depth=thickness * 3.0,
                matrix=Matrix.Translation(h_pos)
            )
            hole_obj = create_obj_from_bm(bm_h, f"{name}_hole_tmp", None, col, bevel_width=0.0, smooth=False)
            mod = obj.modifiers.new("HoleBool", "BOOLEAN")
            mod.operation = "DIFFERENCE"
            mod.object = hole_obj
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.modifier_apply(modifier=mod.name)
            bpy.data.objects.remove(hole_obj, do_unlink=True)

    if groove and length > width * 2.2 and width > 0.0028:
        gw = width * 0.44
        gl = hl * 0.74
        g_depth = min(thickness * 0.34, 0.0009)
        bm_g = bmesh.new()
        g_pts = []
        ghw = gw * 0.5
        for i in range(9):
            ang = math.pi * (i / 8.0)
            g_pts.append((ghw * math.cos(ang), gl + ghw * math.sin(ang)))
        for i in range(9):
            ang = math.pi + math.pi * (i / 8.0)
            g_pts.append((ghw * math.cos(ang), -gl + ghw * math.sin(ang)))
        gv_f = [bm_g.verts.new(center + dir_x * lx + dir_y * ly + Vector((0, 0, hz + 0.0006))) for lx, ly in g_pts]
        gv_b = [bm_g.verts.new(center + dir_x * lx + dir_y * ly + Vector((0, 0, hz - g_depth))) for lx, ly in g_pts]
        ng = len(g_pts)
        for i in range(ng):
            j = (i + 1) % ng
            bm_g.faces.new((gv_f[i], gv_f[j], gv_b[j], gv_b[i]))
        bm_g.faces.new(gv_f)
        bm_g.faces.new(list(reversed(gv_b)))
        g_obj = create_obj_from_bm(bm_g, f"{name}_groove_tmp", None, col, bevel_width=0.0, smooth=False)
        mod = obj.modifiers.new("GrooveBool", "BOOLEAN")
        mod.operation = "DIFFERENCE"
        mod.object = g_obj
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
        bpy.data.objects.remove(g_obj, do_unlink=True)

    add_finish_modifiers(obj, bevel_width=bevel_w, bevel_segments=2, smooth=True)
    return obj


def make_cylinder(name: str, center: Vector, radius: float, depth: float, axis: str, mat, col,
                  segments: int = 36, bevel_w: float = 0.0003, bore_radius: float = 0.0):
    bm = bmesh.new()
    if axis == "Z":
        rot = Matrix.Identity(4)
    elif axis == "X":
        rot = Matrix.Rotation(math.radians(90.0), 4, "Y")
    elif axis == "Y":
        rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    else:
        rot = Matrix.Identity(4)

    if bore_radius <= 0.0:
        bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=segments,
            radius1=radius, radius2=radius, depth=depth,
            matrix=Matrix.Translation(center) @ rot
        )
    else:
        hd = depth * 0.5
        rings_f_out, rings_f_in, rings_b_out, rings_b_in = [], [], [], []
        for i in range(segments):
            ang = 2.0 * math.pi * i / segments
            ca, sa = math.cos(ang), math.sin(ang)
            rings_f_out.append(bm.verts.new(rot @ Vector((radius * ca, radius * sa, hd)) + center))
            rings_f_in.append(bm.verts.new(rot @ Vector((bore_radius * ca, bore_radius * sa, hd)) + center))
            rings_b_out.append(bm.verts.new(rot @ Vector((radius * ca, radius * sa, -hd)) + center))
            rings_b_in.append(bm.verts.new(rot @ Vector((bore_radius * ca, bore_radius * sa, -hd)) + center))
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((rings_f_out[i], rings_f_out[j], rings_b_out[j], rings_b_out[i]))
            bm.faces.new((rings_b_in[i], rings_b_in[j], rings_f_in[j], rings_f_in[i]))
            bm.faces.new((rings_f_in[i], rings_f_in[j], rings_f_out[j], rings_f_out[i]))
            bm.faces.new((rings_b_out[i], rings_b_out[j], rings_b_in[j], rings_b_in[i]))

    return create_obj_from_bm(bm, name, mat, col, bevel_width=bevel_w, bevel_segments=2, smooth=True)


def make_beveled_box(name: str, center: Vector, size_xyz: tuple, mat, col, bevel_w: float = 0.00042):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size_xyz, verts=bm.verts)
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    return create_obj_from_bm(bm, name, mat, col, bevel_width=bevel_w, bevel_segments=2, smooth=True)


# -----------------------------------------------------------------------------
# Mechanism Sub-Assemblies
# -----------------------------------------------------------------------------
def make_hub_unit(name: str, u: float, v: float, z_plane: float, mode: str, mats: dict, col,
                  stem_down: bool = False):
    R_DISC = du(0.0195)
    THK_DISC = 0.0038
    R_RING = du(0.0388)
    R_ARC_WIRE = du(0.00275)
    Z_ARC = z_plane + 0.0038

    c_disc = uv(u, v, z_plane)
    make_cylinder(f"{name}_disc", c_disc, R_DISC, THK_DISC, "Z", mats["gunmetal"], col, segments=48, bevel_w=0.00038)
    make_cylinder(f"{name}_rear_boss", uv(u, v, z_plane - 0.0032), R_DISC * 0.52, 0.0034, "Z", mats["gunmetal_dark"], col, segments=32, bevel_w=0.00025)

    stem_w = du(0.0066)
    stem_t = 0.0034
    z_stem = z_plane + THK_DISC * 0.5 + stem_t * 0.48
    v_top_tip = v - 0.0035
    v_bot_tip = v + (0.042 if stem_down else 0.016)
    make_capsule_bar(
        f"{name}_front_tongue",
        uv(u, v_top_tip, z_stem),
        uv(u, v_bot_tip, z_stem),
        width=stem_w, thickness=stem_t, mat=mats["gunmetal"], col=col,
        round_top=True, round_bot=True, bevel_w=0.00030
    )

    c_arc = uv(u, v, Z_ARC)

    def build_arc(suffix: str, deg_start: float, deg_end: float, n_pts: int = 32):
        pts = []
        for k in range(n_pts + 1):
            ang = math.radians(deg_start + (deg_end - deg_start) * (k / n_pts))
            pts.append(c_arc + Vector((R_RING * math.cos(ang), R_RING * math.sin(ang), 0.0)))
        make_swept_tube_points(f"{name}_{suffix}", pts, R_ARC_WIRE, mats["gunmetal"], col, ring_segs=16, cap_ends=True, bevel_ends_spheres=True)

    def build_vertical_rear_mount(suffix: str, deg_angle: float):
        ang = math.radians(deg_angle)
        p_in = uv(u, v, z_plane - 0.0030) + Vector((R_DISC * 0.35 * math.cos(ang), R_DISC * 0.35 * math.sin(ang), 0.0))
        p_out_back = uv(u, v, z_plane - 0.0030) + Vector((R_RING * math.cos(ang), R_RING * math.sin(ang), 0.0))
        p_out_front = c_arc + Vector((R_RING * math.cos(ang), R_RING * math.sin(ang), 0.0))
        make_swept_tube_points(f"{name}_mount_{suffix}", [p_in, p_out_back, p_out_front], R_ARC_WIRE * 0.55, mats["gunmetal_dark"], col, ring_segs=10, cap_ends=False)

    if mode == "dual":
        build_arc("arc_top", 38.0, 142.0)
        build_arc("arc_bot", -142.0, -38.0)
        build_vertical_rear_mount("top", 90.0)
        build_vertical_rear_mount("bot", -90.0)
    elif mode == "c_left":
        build_arc("arc_c_left", 42.0, 318.0, n_pts=48)
        build_vertical_rear_mount("top", 90.0)
        build_vertical_rear_mount("bot", -90.0)
    elif mode == "c_right":
        build_arc("arc_c_right", -138.0, 138.0, n_pts=48)
        build_vertical_rear_mount("top", 90.0)
        build_vertical_rear_mount("bot", -90.0)


def make_clevis_axle(name: str, u: float, v: float, z_plane: float, span_u: float, mats: dict, col,
                     num_washers: int = 3, hollow_ends: bool = False):
    half_w = du(span_u * 0.5)
    c = uv(u, v, z_plane)
    make_cylinder(f"{name}_pin", c, du(0.0040), half_w * 2.30, "X", mats["pin_steel"], col, segments=24, bevel_w=0.00024,
                  bore_radius=du(0.0018) if hollow_ends else 0.0)
    if not hollow_ends:
        for side_s, sx in (("L", -1.0), ("R", 1.0)):
            make_cylinder(f"{name}_cap_{side_s}", c + Vector((sx * half_w * 1.15, 0.0, 0.0)),
                          du(0.0024), 0.0008, "X", mats["gunmetal_dark"], col, segments=16, bevel_w=0.00012)
    for i in range(num_washers):
        frac = 0.0 if num_washers == 1 else (-0.68 + 1.36 * (i / (num_washers - 1)))
        pos = c + Vector((half_w * frac, 0.0, 0.0))
        rad = du(0.0070 if (i == 0 or i == num_washers - 1) else 0.0063)
        w_thk = du(0.0040)
        make_cylinder(f"{name}_collar_{i}", pos, rad, w_thk, "X", mats["gunmetal"], col, segments=28, bevel_w=0.00028)


def make_top_jhook_bar(name: str, u_slot: float, u_bar: float, v_top: float, v_bot: float, z_bar: float,
                       side_bias: float, mats: dict, col, end_eye: bool = True):
    """
    Build one seamless continuous lever from folded dark top comb pocket -> curved J-hook ->
    smooth S-curve -> straight vertical stem down to v_bot (zero seams/notches!).
    Also builds the dark recessed vertical guide pocket block tucked behind the J-bend.
    """
    bar_w = du(0.0094)
    bar_t = 0.0038

    # 1. Dark recessed comb pocket housing behind the top J-bend (gives exact reference dark pill look!)
    u_pocket = u_slot + side_bias * 0.0022
    make_capsule_bar(
        f"{name}_comb_pocket",
        uv(u_pocket, v_top + 0.003, z_bar - 0.0062),
        uv(u_pocket, v_top + 0.036, z_bar - 0.0062),
        width=du(0.0135), thickness=0.0075, mat=mats["gunmetal_dark"], col=col,
        round_top=True, round_bot=True, bevel_w=0.00035
    )

    # 2. ONE seamless continuous spline from rear J-hook tail -> top loop -> S-curve -> vertical stem!
    r_bend = 0.0056
    pts = []
    # Rear hook leg rising up behind pocket
    pts.append(uv(u_slot - side_bias * 0.0020, v_top + 0.032, z_bar - 2.0 * r_bend))
    pts.append(uv(u_slot - side_bias * 0.0020, v_top + 0.010, z_bar - 2.0 * r_bend))
    # 180-deg top curve forward to z_bar
    for k in range(13):
        ang = math.pi * (1.0 - k / 12.0)  # pi (back) -> pi/2 (apex) -> 0 (front)
        z_pt = z_bar - r_bend + r_bend * math.cos(ang)
        y_off = r_bend * math.sin(ang) * 0.72
        u_cur = (u_slot - side_bias * 0.0020) + (side_bias * 0.0020) * (k / 12.0)
        pts.append(uv(u_cur, v_top, 0.0) + Vector((0.0, y_off, z_pt)))

    # Smooth S-bend down from u_slot to u_bar
    v_s0 = v_top + 0.012
    v_s1 = v_top + 0.056
    if abs(u_slot - u_bar) > 0.0006:
        for k in range(1, 11):
            t = k / 10.0
            st = t * t * (3.0 - 2.0 * t)
            uk = u_slot + (u_bar - u_slot) * st
            vk = v_s0 + (v_s1 - v_s0) * t
            pts.append(uv(uk, vk, z_bar))
    else:
        pts.append(uv(u_bar, v_s0, z_bar))
        pts.append(uv(u_bar, v_s1, z_bar))

    # Straight vertical stem down to v_bot
    pts.append(uv(u_bar, 0.5 * (v_s1 + v_bot), z_bar))
    pts.append(uv(u_bar, v_bot, z_bar))

    make_unified_lever_strip(
        f"{name}_lever", pts, bar_w, bar_t, mats["gunmetal"], col,
        hole_end=(du(0.0028) if end_eye else 0.0), round_end=True, bevel_w=0.00032
    )


def make_helical_spring(name: str, u: float, v_top: float, v_bot: float, z_plane: float,
                        turns: int, coil_r: float, wire_r: float, mats: dict, col,
                        v_anchor_top: float, v_anchor_bot: float):
    p_top = uv(u, v_top, z_plane)
    p_bot = uv(u, v_bot, z_plane)
    p_anc_top = uv(u, v_anchor_top, z_plane)
    p_anc_bot = uv(u, v_anchor_bot, z_plane)

    pts = [p_anc_top]
    pts.append(p_anc_top + Vector((coil_r * 0.35, -0.002, 0.001)))
    pts.append(p_top + Vector((coil_r * 0.60, 0.0025, coil_r * 0.45)))

    total_steps = turns * 20
    dy = p_bot.y - p_top.y
    for i in range(total_steps + 1):
        t = i / total_steps
        ang = 2.0 * math.pi * turns * t
        x = p_top.x + coil_r * math.cos(ang)
        z = z_plane + coil_r * math.sin(ang)
        y = p_top.y + dy * t
        pts.append(Vector((x, y, z)))

    pts.append(p_bot + Vector((coil_r * 0.45, -0.002, -coil_r * 0.35)))
    pts.append(p_bot - Vector((0.0, 0.004, 0.0)))
    pts.append(p_anc_bot)

    make_swept_tube_points(name, pts, wire_r, mats["spring_steel"], col, ring_segs=14, cap_ends=True)


def make_torsion_coil_x(name: str, u_start: float, u_end: float, v: float, z_plane: float,
                        turns: float, coil_r: float, wire_r: float, mats: dict, col):
    p0 = uv(u_start, v, z_plane)
    p1 = uv(u_end, v, z_plane)
    pts = []
    steps = int(turns * 22)
    dx = p1.x - p0.x
    for i in range(steps + 1):
        t = i / steps
        ang = 2.0 * math.pi * turns * t
        x = p0.x + dx * t
        y = p0.y + coil_r * math.cos(ang)
        z = z_plane + coil_r * math.sin(ang)
        pts.append(Vector((x, y, z)))
    make_swept_tube_points(name, pts, wire_r, mats["spring_steel"], col, ring_segs=14, cap_ends=True)


def make_slider_housing_left(u: float, z_plane: float, mats: dict, col):
    make_beveled_box("LeftHousing_UpperBlock", uv(u, 0.578, z_plane + 0.001), (du(0.036), dv(0.056), 0.0115), mats["gunmetal"], col, bevel_w=0.0005)
    make_beveled_box("LeftHousing_UpperCap", uv(u, 0.548, z_plane + 0.0015), (du(0.044), dv(0.008), 0.0135), mats["gunmetal"], col, bevel_w=0.0004)
    make_cylinder("LeftHousing_UpperPin", uv(u, 0.594, z_plane + 0.0072), du(0.0042), 0.0028, "Z", mats["pin_steel"], col, segments=24, bevel_w=0.00025, bore_radius=du(0.0018))

    make_capsule_bar("LeftHousing_Neck", uv(u, 0.595, z_plane), uv(u, 0.665, z_plane), du(0.009), 0.005, mats["gunmetal"], col)
    make_beveled_box("LeftHousing_MidFlange", uv(u, 0.630, z_plane + 0.001), (du(0.042), dv(0.0075), 0.0115), mats["gunmetal"], col, bevel_w=0.00038)

    make_beveled_box("LeftHousing_LowerBlock", uv(u, 0.696, z_plane + 0.001), (du(0.038), dv(0.056), 0.0115), mats["gunmetal"], col, bevel_w=0.0005)
    make_beveled_box("LeftHousing_LowerCap", uv(u, 0.668, z_plane + 0.0015), (du(0.045), dv(0.008), 0.0135), mats["gunmetal"], col, bevel_w=0.0004)
    make_cylinder("LeftHousing_LowerPin", uv(u, 0.714, z_plane + 0.0072), du(0.0042), 0.0028, "Z", mats["pin_steel"], col, segments=24, bevel_w=0.00025, bore_radius=du(0.0018))

    make_capsule_bar("LeftHousing_FootNeck", uv(u, 0.720, z_plane), uv(u, 0.766, z_plane), du(0.013), 0.006, mats["gunmetal"], col, round_top=False, round_bot=False)
    make_beveled_box("LeftHousing_TFoot", uv(u, 0.768, z_plane + 0.001), (du(0.042), dv(0.009), 0.012), mats["gunmetal"], col, bevel_w=0.0004)


def make_slider_housing_right(u: float, z_plane: float, mats: dict, col):
    make_beveled_box("RightHousing_UpperBlock", uv(u, 0.580, z_plane + 0.001), (du(0.036), dv(0.054), 0.0115), mats["gunmetal"], col, bevel_w=0.0005)
    make_beveled_box("RightHousing_UpperCap", uv(u, 0.552, z_plane + 0.0015), (du(0.044), dv(0.008), 0.0135), mats["gunmetal"], col, bevel_w=0.0004)
    make_cylinder("RightHousing_UpperPin", uv(u, 0.596, z_plane + 0.0072), du(0.0042), 0.0028, "Z", mats["pin_steel"], col, segments=24, bevel_w=0.00025, bore_radius=du(0.0018))

    make_capsule_bar("RightHousing_Stem", uv(u, 0.598, z_plane), uv(u, 0.706, z_plane), du(0.0095), 0.005, mats["gunmetal"], col)
    make_beveled_box("RightHousing_MidFlange", uv(u, 0.648, z_plane + 0.001), (du(0.042), dv(0.0075), 0.0115), mats["gunmetal"], col, bevel_w=0.00038)

    make_beveled_box("OvalSaddle_TopBar", uv(0.863, 0.718, z_plane + 0.0018), (du(0.072), dv(0.038), 0.0115), mats["gunmetal"], col, bevel_w=0.00055)
    make_beveled_box("OvalSaddle_UpperLip", uv(0.863, 0.697, z_plane + 0.0022), (du(0.078), dv(0.007), 0.0130), mats["gunmetal"], col, bevel_w=0.00035)
    make_beveled_box("OvalSaddle_FootStem", uv(0.863, 0.750, z_plane + 0.0018), (du(0.022), dv(0.038), 0.0115), mats["gunmetal"], col, bevel_w=0.00045)
    make_beveled_box("OvalSaddle_FootLip", uv(0.863, 0.768, z_plane + 0.0022), (du(0.034), dv(0.008), 0.0125), mats["gunmetal"], col, bevel_w=0.00035)


def make_oval_handle(u_center: float, v_center: float, z_plane: float, mats: dict, col):
    r_arc = dv(0.0505)
    half_straight = du(0.0625)
    wire_r = du(0.0052)
    c = uv(u_center, v_center, z_plane)

    pts = []
    for k in range(25):
        ang = math.radians(-90.0 + 180.0 * (k / 24.0))
        pts.append(c + Vector((half_straight + r_arc * math.cos(ang), r_arc * math.sin(ang), 0.0)))
    for k in range(1, 10):
        t = k / 10.0
        pts.append(c + Vector((half_straight * (1.0 - 2.0 * t), r_arc, 0.0)))
    for k in range(25):
        ang = math.radians(90.0 + 180.0 * (k / 24.0))
        pts.append(c + Vector((-half_straight + r_arc * math.cos(ang), r_arc * math.sin(ang), 0.0)))
    for k in range(1, 10):
        t = k / 10.0
        pts.append(c + Vector((-half_straight * (1.0 - 2.0 * t), -r_arc, 0.0)))

    make_swept_tube_points("Oval_Handle_Loop", pts, wire_r, mats["gunmetal"], col, ring_segs=22, closed=True)


def make_lower_chassis_frame(z_plane: float, mats: dict, col):
    make_capsule_bar(
        "Chassis_UpperGuideBar",
        uv(0.400, 0.698, z_plane + 0.0052),
        uv(0.616, 0.698, z_plane + 0.0052),
        width=du(0.011), thickness=0.0052, mat=mats["gunmetal"], col=col,
        round_top=True, round_bot=True, bevel_w=0.00035
    )

    pts_cross = [
        uv(0.326, 0.785, z_plane + 0.003),
        uv(0.348, 0.785, z_plane + 0.003),
        uv(0.370, 0.788, z_plane + 0.006),
        uv(0.382, 0.780, z_plane + 0.007),
        uv(0.610, 0.780, z_plane + 0.007),
        uv(0.622, 0.788, z_plane + 0.006),
        uv(0.644, 0.785, z_plane + 0.003),
        uv(0.666, 0.785, z_plane + 0.003),
    ]
    make_swept_tube_points("Chassis_FrontCrossbar", pts_cross, du(0.0058), mats["gunmetal"], col, ring_segs=18, cap_ends=True)

    for side, sgn in (("Left", -1.0), ("Right", 1.0)):
        u_vert = 0.498 + sgn * 0.184
        u_ear  = 0.498 + sgn * 0.207
        u_in   = 0.498 + sgn * 0.140

        make_capsule_bar(
            f"Chassis_SideLeg_{side}",
            uv(u_vert, 0.685, z_plane),
            uv(u_vert, 0.856, z_plane),
            width=du(0.0115), thickness=0.0055, mat=mats["gunmetal"], col=col,
            round_top=True, round_bot=True, hole_bot=du(0.0034), bevel_w=0.0004
        )

        ear_c = uv(u_ear, 0.750, z_plane)
        make_cylinder(f"Chassis_EarLug_{side}", ear_c, du(0.0175), 0.0055, "Z", mats["gunmetal"], col,
                      segments=36, bevel_w=0.0004, bore_radius=du(0.0078))
        # Connect web strictly from side leg to outer rim of ear lug without encroaching on the bore hole
        u_web_center = u_vert + sgn * 0.0065
        make_beveled_box(
            f"Chassis_EarWeb_{side}",
            uv(u_web_center, 0.750, z_plane),
            (du(0.013), dv(0.030), 0.0052),
            mats["gunmetal"], col, bevel_w=0.00035
        )

        pts_arm = [
            uv(u_vert, 0.715, z_plane + 0.002),
            uv(u_vert, 0.774, z_plane + 0.002),
            uv(u_vert - sgn * 0.008, 0.784, z_plane + 0.002),
            uv(u_in + sgn * 0.014, 0.784, z_plane + 0.002),
            uv(u_in + sgn * 0.006, 0.793, z_plane - 0.001),
        ]
        make_swept_tube_points(f"Chassis_BentBracket_{side}", pts_arm, du(0.0056), mats["gunmetal"], col, ring_segs=18, cap_ends=True)

        u_t0 = min(u_in + sgn * 0.002, u_in + sgn * 0.028)
        u_t1 = max(u_in + sgn * 0.002, u_in + sgn * 0.028)
        make_torsion_coil_x(f"Chassis_TorsionCoil_{side}", u_t0, u_t1, 0.790, z_plane + 0.002,
                            turns=4.0, coil_r=du(0.0082), wire_r=du(0.0022), mats=mats, col=col)


# -----------------------------------------------------------------------------
# 360-Degree Seamless White Studio Cyclorama Bowl + Contrast Flags
# -----------------------------------------------------------------------------
def build_studio_cyclorama_bowl(z_wall: float, mats: dict, col):
    """360-degree radial cyclorama bowl so EVERY azimuth (front, 3/4, side) has an unbroken white studio sweep."""
    bm = bmesh.new()
    n_ang = 64
    n_rad = 24
    r_flat = 0.65
    r_curve = 0.75
    r_max = r_flat + r_curve + 1.10

    rings = []
    # Center vertex
    v_center = bm.verts.new((0.0, 0.0, z_wall))
    for ir in range(1, n_rad + 1):
        r_param = r_max * (ir / n_rad)
        if r_param <= r_flat:
            rr = r_param
            zz = z_wall
        elif r_param <= r_flat + (math.pi / 2.0) * r_curve:
            arc = r_param - r_flat
            ang_c = arc / r_curve
            rr = r_flat + r_curve * math.sin(ang_c)
            zz = z_wall + r_curve * (1.0 - math.cos(ang_c))
        else:
            extra = r_param - (r_flat + (math.pi / 2.0) * r_curve)
            rr = r_flat + r_curve
            zz = z_wall + r_curve + extra

        ring = []
        for ia in range(n_ang):
            th = 2.0 * math.pi * ia / n_ang
            ring.append(bm.verts.new((rr * math.cos(th), rr * math.sin(th), zz)))
        rings.append(ring)

    # Center fan
    for ia in range(n_ang):
        ib = (ia + 1) % n_ang
        bm.faces.new((v_center, rings[0][ia], rings[0][ib]))
    # Radial quad bands
    for ir in range(len(rings) - 1):
        r0 = rings[ir]
        r1 = rings[ir + 1]
        for ia in range(n_ang):
            ib = (ia + 1) % n_ang
            bm.faces.new((r0[ia], r1[ia], r1[ib], r0[ib]))

    return create_obj_from_bm(bm, "Studio_Cyclorama_Bowl", mats["backdrop"], col, bevel_width=0.0, smooth=True)


def add_negative_fill_flag(name: str, loc: tuple, rot_deg: tuple, size_xy: tuple, mats: dict, col):
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
    bmesh.ops.scale(bm, vec=(size_xy[0], size_xy[1], 1.0), verts=bm.verts)
    obj = create_obj_from_bm(bm, name, mats["black_flag"], col, bevel_width=0.0, smooth=False)
    obj.location = Vector(loc)
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    obj.visible_camera = False
    obj.visible_shadow = False
    return obj


# -----------------------------------------------------------------------------
# Master Assembly
# -----------------------------------------------------------------------------
def build_mechanism():
    clear_scene()
    mats = create_materials()

    col_hubs = get_collection("01_Gimbal_Hubs")
    col_bars = get_collection("02_Top_Levers_And_Links")
    col_hinges = get_collection("03_Clevis_Pins_And_Collars")
    col_housings = get_collection("04_Sliders_And_OvalHandle")
    col_chassis = get_collection("05_Springs_And_Chassis")
    col_studio = get_collection("00_Studio_Stage")

    Z_BACK_BAR = -0.0075
    Z_MID_BAR  = -0.0025
    Z_HUB      = 0.0025
    Z_FRONT    = 0.0065
    Z_WALL     = -0.0240

    build_studio_cyclorama_bowl(Z_WALL, mats, col_studio)

    # Large dark negative-fill studio flags (invisible to camera!) to create deep gunmetal tone vs white sweep!
    add_negative_fill_flag("Flag_Overhead_Wide", (0.0, 0.0, 0.78), (0, 0, 0), (1.60, 1.30), mats, col_studio)
    add_negative_fill_flag("Flag_Left_Wall", (-0.82, 0.0, 0.30), (0, 72, 0), (0.90, 1.40), mats, col_studio)
    add_negative_fill_flag("Flag_Right_Wall", (0.82, 0.0, 0.30), (0, -72, 0), (0.90, 1.40), mats, col_studio)
    add_negative_fill_flag("Flag_Lower_Contrast", (0.0, -0.78, 0.25), (72, 0, 0), (1.40, 0.80), mats, col_studio)

    # --- Gimbal Split-Arc Hub Matrix ---
    u_A = [0.0737 + i * 0.0945 for i in range(10)]
    v_A = 0.335
    u_B = [0.5 * (u_A[i] + u_A[i + 1]) for i in range(9)]
    v_B = 0.464
    u_C = u_B[1:8]
    v_C = 0.597

    for i, ux in enumerate(u_A):
        make_hub_unit(f"Hub_A{i:02d}", ux, v_A, Z_HUB, "dual", mats, col_hubs, stem_down=(i in (0, 1, 8, 9)))

    for j, ux in enumerate(u_B):
        make_hub_unit(f"Hub_B{j:02d}", ux, v_B, Z_HUB, "dual", mats, col_hubs, stem_down=(j in (0, 8)))

    c_modes = ["c_left", "c_right", "c_left", "dual", "dual", "c_left", "dual"]
    for k, (ux, mode) in enumerate(zip(u_C, c_modes)):
        make_hub_unit(f"Hub_C{k:02d}", ux, v_C, Z_HUB, mode, mats, col_hubs, stem_down=False)

    # --- 17 Top Folded J-Hook Levers (Seamless single-piece splines + dark comb slot pockets!) ---
    # (u_slot, u_bar, v_bot, z_bar, side_bias, end_eye)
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
    for idx, (us, ub, vb, zb, bias, eye) in enumerate(top_specs):
        make_top_jhook_bar(f"TopLever_{idx+1:02d}", us, ub, 0.184, vb, zb, bias, mats, col_bars, end_eye=eye)

    # --- Vertical Linkages, Clevis Hinges & Side Columns ---
    make_capsule_bar("Link_A0_Upper", uv(u_A[0], 0.338, Z_MID_BAR), uv(u_A[0], 0.450, Z_MID_BAR), du(0.0085), 0.0038, mats["gunmetal"], col_bars)
    make_clevis_axle("Clevis_A0", u_A[0] - 0.004, 0.450, Z_MID_BAR, 0.032, mats, col_hinges, num_washers=3)
    make_capsule_bar("Link_A0_Hang", uv(u_A[0] - 0.008, 0.450, Z_FRONT - 0.002), uv(u_A[0] - 0.008, 0.730, Z_FRONT - 0.002),
                     du(0.0098), 0.0042, mats["gunmetal"], col_bars, groove=True, hole_top=du(0.0028), hole_bot=du(0.0026))

    make_capsule_bar("Link_A1_Upper", uv(u_A[1], 0.338, Z_MID_BAR), uv(u_A[1], 0.515, Z_MID_BAR), du(0.0085), 0.0038, mats["gunmetal"], col_bars)
    make_clevis_axle("Clevis_A1_Top", u_A[1], 0.450, Z_MID_BAR, 0.022, mats, col_hinges, num_washers=2)
    make_clevis_axle("Clevis_A1_Mid", u_A[1], 0.515, Z_MID_BAR, 0.022, mats, col_hinges, num_washers=2)
    make_capsule_bar("Link_A1_Hang", uv(u_A[1] - 0.003, 0.515, Z_FRONT - 0.003), uv(u_A[1] - 0.003, 0.728, Z_FRONT - 0.003),
                     du(0.0098), 0.0042, mats["gunmetal"], col_bars, groove=True, hole_top=du(0.0028), hole_bot=du(0.0032))

    # Jointed Dumbbell / T-foot link below C0
    make_capsule_bar("Link_C0_UpperStem", uv(u_B[1], 0.600, Z_MID_BAR), uv(u_B[1], 0.675, Z_MID_BAR), du(0.0085), 0.004, mats["gunmetal"], col_bars)
    make_beveled_box("Link_C0_TopFlange", uv(u_B[1], 0.676, Z_MID_BAR + 0.001), (du(0.044), dv(0.008), 0.008), mats["gunmetal"], col_bars, bevel_w=0.00035)
    make_capsule_bar("Link_C0_Waist", uv(u_B[1], 0.676, Z_MID_BAR), uv(u_B[1], 0.768, Z_MID_BAR), du(0.0095), 0.0045, mats["gunmetal"], col_bars)
    make_cylinder("Link_C0_Knuckle", uv(u_B[1], 0.720, Z_MID_BAR + 0.001), du(0.0092), 0.0065, "Z", mats["pin_steel"], col_hinges, segments=32, bevel_w=0.0004, bore_radius=du(0.0032))
    make_beveled_box("Link_C0_BotTFoot", uv(u_B[1], 0.768, Z_MID_BAR + 0.001), (du(0.044), dv(0.0085), 0.009), mats["gunmetal"], col_bars, bevel_w=0.00038)

    make_clevis_axle("Clevis_A2", u_A[2], 0.450, Z_MID_BAR, 0.044, mats, col_hinges, num_washers=4)
    make_clevis_axle("Clevis_A4", u_A[4], 0.450, Z_MID_BAR, 0.024, mats, col_hinges, num_washers=2, hollow_ends=True)
    make_clevis_axle("Clevis_A5", u_A[5], 0.450, Z_MID_BAR, 0.032, mats, col_hinges, num_washers=3)
    make_clevis_axle("Clevis_A7", u_A[7], 0.450, Z_MID_BAR, 0.044, mats, col_hinges, num_washers=4)

    make_capsule_bar("Link_A8_Upper", uv(u_A[8], 0.340, Z_MID_BAR), uv(u_A[8], 0.708, Z_MID_BAR), du(0.0095), 0.0042, mats["gunmetal"], col_bars, groove=True)
    make_clevis_axle("Clevis_A8_Top", u_A[8], 0.450, Z_MID_BAR, 0.022, mats, col_hinges, num_washers=2)
    make_clevis_axle("Clevis_A8_Mid", u_A[8], 0.515, Z_MID_BAR, 0.022, mats, col_hinges, num_washers=2)

    make_capsule_bar("Link_A9_Upper", uv(u_A[9], 0.340, Z_MID_BAR), uv(u_A[9], 0.450, Z_MID_BAR), du(0.0088), 0.004, mats["gunmetal"], col_bars)
    make_clevis_axle("Clevis_A9", u_A[9], 0.450, Z_MID_BAR, 0.028, mats, col_hinges, num_washers=2, hollow_ends=True)

    for j in range(1, 8):
        make_capsule_bar(f"Link_B{j}_Guide", uv(u_B[j], 0.465, Z_BACK_BAR - 0.001), uv(u_B[j], 0.630, Z_BACK_BAR - 0.001),
                         du(0.0085), 0.0036, mats["gunmetal_dark"], col_bars)
        make_clevis_axle(f"Clevis_B{j}_Mid", u_B[j], 0.525, Z_BACK_BAR, 0.018, mats, col_hinges, num_washers=2)

    make_capsule_bar("Link_B0_Arm", uv(u_B[0], 0.470, Z_MID_BAR), uv(u_B[0] + 0.014, 0.592, Z_MID_BAR), du(0.0082), 0.0038, mats["gunmetal"], col_bars)
    make_clevis_axle("Clevis_B0_Pivot", u_B[0] + 0.012, 0.592, Z_MID_BAR, 0.024, mats, col_hinges, num_washers=2)

    make_capsule_bar("Link_B8_Arm", uv(u_B[8], 0.470, Z_MID_BAR), uv(u_B[8] - 0.014, 0.592, Z_MID_BAR), du(0.0082), 0.0038, mats["gunmetal"], col_bars)
    make_clevis_axle("Clevis_B8_Pivot", u_B[8] - 0.012, 0.592, Z_MID_BAR, 0.024, mats, col_hinges, num_washers=2)

    make_slider_housing_left(0.104, Z_MID_BAR, mats, col_housings)
    make_slider_housing_right(0.896, Z_MID_BAR, mats, col_housings)
    make_oval_handle(0.8589, 0.720, Z_MID_BAR + 0.0015, mats, col_housings)

    make_helical_spring("Spring_Left", 0.3525, 0.678, 0.745, Z_MID_BAR + 0.0015, turns=10,
                        coil_r=du(0.0074), wire_r=du(0.00165), mats=mats, col=col_chassis,
                        v_anchor_top=0.665, v_anchor_bot=0.790)
    make_helical_spring("Spring_Right", 0.6385, 0.678, 0.745, Z_MID_BAR + 0.0015, turns=10,
                        coil_r=du(0.0074), wire_r=du(0.00165), mats=mats, col=col_chassis,
                        v_anchor_top=0.665, v_anchor_bot=0.790)

    make_lower_chassis_frame(Z_MID_BAR, mats, col_chassis)

    # --- Studio Lighting & Final High-Sample Cycles OPTIX Settings ---
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")
    scene.cycles.device = "GPU"
    scene.cycles.samples = int(os.environ.get("RENDER_SAMPLES", "128"))
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -0.15

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    w_nt = world.node_tree
    bg_node = w_nt.nodes.get("Background")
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
        link_obj(lobj, col_studio)
        lobj.location = Vector(loc)
        direction = Vector(target) - lobj.location
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    add_area_light("Key_Softbox_TopLeft", (-0.42, 0.36, 0.68), (0.0, 0.0, 0.0), energy=68.0, size=0.62, size_y=0.48, color=(1.0, 0.99, 0.98))
    add_area_light("Fill_Softbox_Front", (0.26, -0.32, 0.72), (0.0, 0.0, 0.0), energy=34.0, size=0.80, size_y=0.65, color=(0.95, 0.97, 1.0))
    add_area_light("Rim_Grazing_Top", (0.04, 0.60, 0.16), (0.0, 0.0, 0.0), energy=28.0, size=0.85, size_y=0.20, color=(0.98, 0.99, 1.0))

    out_dir = os.environ.get("RENDER_OUT_DIR", "/tmp/renders_v3")
    os.makedirs(out_dir, exist_ok=True)

    cameras = [
        ("cam_front_match", (0.0, 0.0, 1.15), (0.0, 0.0, 0.0), 82.0, 1280, 1079, False, 8.0),
        ("cam_three_quarter", (0.32, -0.34, 0.42), (0.0, -0.01, 0.0), 50.0, 1600, 1120, True, 9.0),
        ("cam_macro_springs", (-0.010, -0.235, 0.165), (-0.062, -0.105, 0.0), 72.0, 1400, 1000, True, 8.0),
        ("cam_macro_hooks_hubs", (0.035, -0.045, 0.195), (-0.045, 0.088, 0.0), 68.0, 1400, 1000, True, 8.0),
        ("cam_side_profile", (0.42, -0.12, 0.10), (0.0, -0.02, 0.0), 48.0, 1400, 920, False, 8.0),
    ]

    blend_path = os.path.join(out_dir, "mechanism.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    glb_path = os.path.join(out_dir, "mechanism.glb")
    try:
        bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB")
    except Exception as e:
        print("GLB export warning:", e)

    for cname, loc, tgt, lens, rx, ry, use_dof, fstop in cameras:
        cdata = bpy.data.cameras.new(cname)
        cdata.lens = lens
        if use_dof:
            cdata.dof.use_dof = True
            cdata.dof.focus_distance = (Vector(tgt) - Vector(loc)).length
            cdata.dof.aperture_fstop = fstop
        cobj = bpy.data.objects.new(cname, cdata)
        link_obj(cobj, col_studio)
        cobj.location = Vector(loc)
        cobj.rotation_euler = (Vector(tgt) - cobj.location).to_track_quat("-Z", "Y").to_euler()

        scene.camera = cobj
        scene.render.resolution_x = rx
        scene.render.resolution_y = ry
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = os.path.join(out_dir, f"{cname}.png")
        bpy.ops.render.render(write_still=True)
        print("RENDERED:", scene.render.filepath)


if __name__ == "__main__":
    build_mechanism()
