import bpy
import bmesh
import math
from mathutils import Vector, Matrix


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_collection(name, parent=None):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def link_obj(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def make_mesh_obj(name, bm, col, mat=None, smooth=True):
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    link_obj(obj, col)
    if mat is not None:
        obj.data.materials.append(mat)
    return obj


def add_subsurf(obj, levels=2, render_levels=2):
    mod = obj.modifiers.new("Subsurf", "SUBSURF")
    mod.levels = levels
    mod.render_levels = render_levels
    mod.boundary_smooth = "PRESERVE_CORNERS"
    return mod


def add_solidify(obj, thickness=0.003, offset=0.0, rim=True, rim_only=False):
    mod = obj.modifiers.new("Solidify", "SOLIDIFY")
    mod.thickness = thickness
    mod.offset = offset
    mod.use_rim = rim
    mod.use_rim_only = rim_only
    mod.use_even_offset = True
    return mod


def add_bevel(obj, width=0.0012, segments=2, angle_limit_deg=35.0):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(angle_limit_deg)
    mod.harden_normals = False
    return mod


def add_weighted_normal(obj):
    mod = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    mod.keep_sharp = True
    return mod


def catmull_rom_chain(pts, samples_per_seg=8, closed=False):
    """Evaluate smooth Catmull-Rom spline through 3D points."""
    n = len(pts)
    if n < 2:
        return [Vector(p) for p in pts]
    vpts = [Vector(p) for p in pts]
    out = []
    segs = n if closed else n - 1
    for i in range(segs):
        p0 = vpts[(i - 1) % n] if closed else (vpts[0] + (vpts[0] - vpts[1]) if i == 0 else vpts[i - 1])
        p1 = vpts[i % n]
        p2 = vpts[(i + 1) % n]
        p3 = vpts[(i + 2) % n] if closed else (vpts[-1] + (vpts[-1] - vpts[-2]) if i + 2 >= n else vpts[i + 2])
        for s in range(samples_per_seg):
            t = s / float(samples_per_seg)
            t2 = t * t
            t3 = t2 * t
            pos = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append(pos)
    if not closed:
        out.append(vpts[-1].copy())
    return out


def frame_along_curve(pts, closed=False):
    """Return parallel-transported (T, N, B) orthonormal frames along 3D curve."""
    n = len(pts)
    frames = []
    prev_n = None
    for i in range(n):
        if closed:
            t_vec = (pts[(i + 1) % n] - pts[(i - 1) % n])
        elif i == 0:
            t_vec = pts[1] - pts[0]
        elif i == n - 1:
            t_vec = pts[-1] - pts[-2]
        else:
            t_vec = pts[i + 1] - pts[i - 1]
        if t_vec.length < 1e-8:
            t_vec = Vector((0, 0, 1))
        t_vec.normalize()
        if prev_n is None:
            ref = Vector((0, 0, 1)) if abs(t_vec.z) < 0.85 else Vector((1, 0, 0))
            n_vec = (ref - t_vec * ref.dot(t_vec)).normalized()
        else:
            n_vec = (prev_n - t_vec * prev_n.dot(t_vec))
            if n_vec.length < 1e-6:
                ref = Vector((1, 0, 0)) if abs(t_vec.x) < 0.85 else Vector((0, 1, 0))
                n_vec = ref - t_vec * ref.dot(ref)
            n_vec.normalize()
        b_vec = t_vec.cross(n_vec).normalized()
        frames.append((t_vec, n_vec, b_vec))
        prev_n = n_vec
    return frames


def loft_tube(bm, pts, radii, radial_segs=10, closed=False, cap_ends=True):
    """Sweep a circular/elliptical tube along pts in an existing bmesh."""
    n = len(pts)
    frames = frame_along_curve(pts, closed=closed)
    rings = []
    is_per_point = isinstance(radii, list) or (
        isinstance(radii, tuple)
        and len(radii) == n
        and not (len(radii) == 2 and all(isinstance(v, (int, float)) for v in radii))
    )
    for i, p in enumerate(pts):
        _, n_vec, b_vec = frames[i]
        r = radii[i] if is_per_point else radii
        rx, ry = r if isinstance(r, tuple) else (r, r)
        ring = []
        for k in range(radial_segs):
            ang = 2.0 * math.pi * k / radial_segs
            pos = p + n_vec * (rx * math.cos(ang)) + b_vec * (ry * math.sin(ang))
            ring.append(bm.verts.new(pos))
        rings.append(ring)

    seg_count = n if closed else n - 1
    for i in range(seg_count):
        r0 = rings[i]
        r1 = rings[(i + 1) % n]
        for k in range(radial_segs):
            k2 = (k + 1) % radial_segs
            bm.faces.new((r0[k], r0[k2], r1[k2], r1[k]))

    if cap_ends and not closed:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    return rings


def loft_rings(bm, rings_pts, closed_u=False, cap_ends=False, mat_index=0):
    """Loft a grid of 3D point rings [v_ring][u_pt] into clean quad faces."""
    rings = []
    for ring_p in rings_pts:
        rings.append([bm.verts.new(p) for p in ring_p])
    nv = len(rings)
    nu = len(rings[0])
    for j in range(nv - 1):
        r0 = rings[j]
        r1 = rings[j + 1]
        u_lim = nu if closed_u else nu - 1
        for i in range(u_lim):
            i2 = (i + 1) % nu
            f = bm.faces.new((r0[i], r0[i2], r1[i2], r1[i]))
            f.material_index = mat_index
    if cap_ends and closed_u:
        f0 = bm.faces.new(list(reversed(rings[0])))
        f0.material_index = mat_index
        f1 = bm.faces.new(rings[-1])
        f1.material_index = mat_index
    return rings


def add_topstitch_curve(name, pts, col, mat, radius=0.00075, closed=False, dash_ratio=0.70):
    """Create crisp double-row dashed 3D topstitching along a surface curve."""
    bm = bmesh.new()
    n = len(pts)
    seg_lim = n if closed else n - 1
    for i in range(seg_lim):
        p0 = Vector(pts[i])
        p1 = Vector(pts[(i + 1) % n])
        seg = p1 - p0
        if seg.length < 1e-6:
            continue
        p_a = p0 + seg * ((1.0 - dash_ratio) * 0.5)
        p_b = p1 - seg * ((1.0 - dash_ratio) * 0.5)
        loft_tube(bm, [p_a, p_b], radius, radial_segs=5, closed=False, cap_ends=True)
    return make_mesh_obj(name, bm, col, mat=mat, smooth=True)


def smooth_step(edge0, edge1, x):
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0))) if abs(edge1 - edge0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def gauss2d(x, y, cx, cy, sx, sy):
    dx = (x - cx) / sx
    dy = (y - cy) / sy
    return math.exp(-0.5 * (dx * dx + dy * dy))
