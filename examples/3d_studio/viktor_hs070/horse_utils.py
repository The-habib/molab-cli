import math
import bmesh
import bpy
from mathutils import Vector, Matrix


def aim_at(obj, target_pt):
    direction = Vector(target_pt) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def smooth_step(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / max(1e-6, e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def catmull_rom(pts, samples_per_seg=8, closed=False):
    pts = [Vector(p) for p in pts]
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


def parent_to_bone(obj, arm_obj, bone_name):
    obj.parent = arm_obj
    if bone_name and arm_obj.type == "ARMATURE":
        obj.parent_type = "BONE"
        obj.parent_bone = bone_name
        bpy.context.view_layer.update()
        pb = arm_obj.pose.bones.get(bone_name)
        if pb:
            # Blender BONE parenting attaches object origin at pose-bone tail in world space!
            bone_tail_world = arm_obj.matrix_world @ (pb.matrix @ Matrix.Translation((0.0, pb.bone.length, 0.0)))
            obj.matrix_parent_inverse = bone_tail_world.inverted()


def make_obj(name, bm, col, mat=None, smooth=True, parent=None, bone_name=None):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    if mat is not None:
        obj.data.materials.append(mat)
    if parent is not None:
        parent_to_bone(obj, parent, bone_name)
    return obj


def add_bevel(obj, width=0.0025, segments=2, angle_deg=32.0):
    m = obj.modifiers.new("Bevel", "BEVEL")
    m.width = width
    m.segments = segments
    m.limit_method = "ANGLE"
    m.angle_limit = math.radians(angle_deg)
    m.harden_normals = False
    return m


def add_subsurf(obj, levels=1, render_levels=2):
    m = obj.modifiers.new("Subsurf", "SUBSURF")
    m.levels = levels
    m.render_levels = render_levels
    return m


def loft_rings(bm, rings, closed_u=True, cap_ends=True):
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
    return b_rings


def loft_tube(bm, spine, radii, radial_segs=10, closed=False, cap_ends=True):
    n = len(spine)
    if n < 2:
        return []
    rings = []
    prev_u = None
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
        if prev_u is None:
            up = Vector((0, 0, 1)) if abs(tan.z) < 0.90 else Vector((1, 0, 0))
            u_ax = up.cross(tan).normalized()
        else:
            u_ax = prev_u - tan * prev_u.dot(tan)
            if u_ax.length < 1e-4:
                up = Vector((0, 0, 1)) if abs(tan.z) < 0.90 else Vector((1, 0, 0))
                u_ax = up.cross(tan)
            u_ax.normalize()
        prev_u = u_ax
        v_ax = tan.cross(u_ax).normalized()
        r = radii[i] if isinstance(radii, (list, tuple)) else radii
        ring = []
        for m in range(radial_segs):
            a = 2.0 * math.pi * m / float(radial_segs)
            ring.append(spine[i] + (u_ax * math.cos(a) + v_ax * math.sin(a)) * r)
        rings.append(ring)
    return loft_rings(bm, rings, closed_u=True, cap_ends=(cap_ends and not closed))


def append_bolt(bm, pos, normal, radius=0.0045, height=0.0028, segs=6):
    """Add precision countersunk Allen/hex socket bolt flush at pos aligned along normal."""
    n = Vector(normal).normalized()
    up = Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((1, 0, 0))
    t1 = up.cross(n).normalized()
    t2 = n.cross(t1).normalized()
    rot = Matrix((t1, t2, n)).transposed().to_4x4()
    mat_t = Matrix.Translation(Vector(pos) + n * (height * 0.35)) @ rot
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segs,
        radius1=radius,
        radius2=radius * 0.92,
        depth=height,
        matrix=mat_t,
    )


def append_rotary_drum(bm_housing, bm_ring, bm_bolts, center, axis, radius=0.044, width=0.068, ring_rad=0.026):
    """
    Build machined Transformer rotary joint encoder drum along arbitrary axis:
      - Outer black anodized housing w/ stepped chamfers & side caps
      - Inner vibrant orange accent bearing collar rings on BOTH outer faces
      - 8 circumferential stainless socket cap screws per end cap!
    """
    ax = Vector(axis).normalized()
    up = Vector((0, 0, 1)) if abs(ax.z) < 0.9 else Vector((1, 0, 0))
    t1 = up.cross(ax).normalized()
    t2 = ax.cross(t1).normalized()
    rot = Matrix((t1, t2, ax)).transposed().to_4x4()
    c = Vector(center)

    # Outer main stepped drum housing
    bmesh.ops.create_cone(
        bm_housing, cap_ends=True, cap_tris=False, segments=32,
        radius1=radius, radius2=radius, depth=width * 0.72,
        matrix=Matrix.Translation(c) @ rot,
    )
    # Recessed inner hub caps extending cleanly left & right
    for s in (-1.0, 1.0):
        cap_c = c + ax * (s * width * 0.42)
        bmesh.ops.create_cone(
            bm_housing, cap_ends=True, cap_tris=False, segments=28,
            radius1=radius * 0.80, radius2=radius * 0.76, depth=width * 0.18,
            matrix=Matrix.Translation(cap_c) @ rot,
        )
        # Signature orange anodized encoder ring on side face!
        face_c = c + ax * (s * width * 0.515)
        n_seg = 28
        r_in, r_out = ring_rad * 0.76, ring_rad * 1.02
        t_off = ax * (s * 0.0022)
        ring_a = [bm_ring.verts.new(face_c + (t1 * math.cos(2 * math.pi * k / n_seg) + t2 * math.sin(2 * math.pi * k / n_seg)) * r_in) for k in range(n_seg)]
        ring_b = [bm_ring.verts.new(face_c + (t1 * math.cos(2 * math.pi * k / n_seg) + t2 * math.sin(2 * math.pi * k / n_seg)) * r_out) for k in range(n_seg)]
        ring_c = [bm_ring.verts.new(face_c + t_off + (t1 * math.cos(2 * math.pi * k / n_seg) + t2 * math.sin(2 * math.pi * k / n_seg)) * r_out) for k in range(n_seg)]
        ring_d = [bm_ring.verts.new(face_c + t_off + (t1 * math.cos(2 * math.pi * k / n_seg) + t2 * math.sin(2 * math.pi * k / n_seg)) * r_in) for k in range(n_seg)]
        for k in range(n_seg):
            k2 = (k + 1) % n_seg
            bm_ring.faces.new((ring_a[k], ring_b[k], ring_b[k2], ring_a[k2]))
            bm_ring.faces.new((ring_b[k], ring_c[k], ring_c[k2], ring_b[k2]))
            bm_ring.faces.new((ring_c[k], ring_d[k], ring_d[k2], ring_c[k2]))
            bm_ring.faces.new((ring_d[k], ring_a[k], ring_a[k2], ring_d[k2]))

        # Inner dark center cap button + 8 perimeter socket bolts
        bmesh.ops.create_cone(
            bm_housing, cap_ends=True, cap_tris=False, segments=20,
            radius1=ring_rad * 0.65, radius2=ring_rad * 0.60, depth=0.005,
            matrix=Matrix.Translation(face_c + t_off * 0.5) @ rot,
        )
        for kb in range(8):
            ang = 2.0 * math.pi * kb / 8.0
            bp = face_c + (t1 * math.cos(ang) + t2 * math.sin(ang)) * (radius * 0.89) - ax * (s * width * 0.06)
            append_bolt(bm_bolts, bp, ax * s, radius=radius * 0.062, height=0.0028, segs=6)


def append_hydraulic_cylinder(bm_barrel, bm_rod, p_a, p_b, barrel_r=0.013, rod_r=0.0075, barrel_frac=0.58):
    """Build two-stage hydraulic actuator from p_a (barrel clevis) to p_b (rod clevis)."""
    pa, pb = Vector(p_a), Vector(p_b)
    d = pb - pa
    L = d.length
    if L < 1e-4:
        return
    ax = d / L
    up = Vector((0, 0, 1)) if abs(ax.z) < 0.9 else Vector((1, 0, 0))
    t1 = up.cross(ax).normalized()
    t2 = ax.cross(t1).normalized()
    rot = Matrix((t1, t2, ax)).transposed().to_4x4()

    b_len = L * barrel_frac
    # Barrel cylinder + collared seal ring
    bmesh.ops.create_cone(
        bm_barrel, cap_ends=True, cap_tris=False, segments=16,
        radius1=barrel_r, radius2=barrel_r, depth=b_len,
        matrix=Matrix.Translation(pa + ax * (b_len * 0.5)) @ rot,
    )
    bmesh.ops.create_cone(
        bm_barrel, cap_ends=True, cap_tris=False, segments=16,
        radius1=barrel_r * 1.18, radius2=barrel_r * 1.18, depth=b_len * 0.14,
        matrix=Matrix.Translation(pa + ax * (b_len * 0.94)) @ rot,
    )
    # Eyelets on both ends
    for ep in (pa, pb):
        bmesh.ops.create_cone(
            bm_barrel, cap_ends=True, cap_tris=False, segments=14,
            radius1=barrel_r * 1.05, radius2=barrel_r * 1.05, depth=barrel_r * 1.9,
            matrix=Matrix.Translation(ep) @ Matrix.Rotation(math.pi * 0.5, 4, t2),
        )
    # Gleaming chrome piston rod overlapping inside barrel cleanly
    r_len = L * (1.0 - barrel_frac + 0.14)
    bmesh.ops.create_cone(
        bm_rod, cap_ends=True, cap_tris=False, segments=14,
        radius1=rod_r, radius2=rod_r, depth=r_len,
        matrix=Matrix.Translation(pb - ax * (r_len * 0.5)) @ rot,
    )


def append_cabled_harness(bm_cable, bm_ferrules, ctrl_pts, radius=0.0072, crimp_fracs=(0.06, 0.94), segs=10):
    """Swept braided cable spine with stainless/anodized crimp ferrules near endpoints."""
    pts = catmull_rom([Vector(p) for p in ctrl_pts], samples_per_seg=8, closed=False)
    loft_tube(bm_cable, pts, radius, radial_segs=segs, cap_ends=True)
    n = len(pts)
    for cf in crimp_fracs:
        idx = max(1, min(n - 2, int(cf * (n - 1))))
        tan = (pts[idx + 1] - pts[idx - 1]).normalized()
        up = Vector((0, 0, 1)) if abs(tan.z) < 0.9 else Vector((1, 0, 0))
        t1 = up.cross(tan).normalized()
        t2 = tan.cross(t1).normalized()
        rot = Matrix((t1, t2, tan)).transposed().to_4x4()
        bmesh.ops.create_cone(
            bm_ferrules, cap_ends=True, cap_tris=False, segments=12,
            radius1=radius * 1.38, radius2=radius * 1.38, depth=radius * 3.4,
            matrix=Matrix.Translation(pts[idx]) @ rot,
        )
