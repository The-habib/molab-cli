import os
import sys
import math
import time
import bmesh
import bpy
from mathutils import Vector, Matrix

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

from char_utils import clear_scene, get_collection, make_mesh_obj, add_subsurf, loft_rings
from char_materials import create_character_materials
from char_anatomy_head import build_head_assembly
from char_garments_upper import build_upper_garments
from char_accessories import build_backpack_and_straps
from char_garments_lower import build_lower_garments
from char_footwear import build_footwear


def _aim_object_at(obj, target_pt):
    direction = Vector(target_pt) - obj.location
    rot_quat = direction.to_track_quat("-Z", "Y")
    obj.rotation_euler = rot_quat.to_euler()


def build_studio_stage(col, mats):
    """Build single seamless welded 360-degree studio cyclorama bowl (zero floor seam rings!)."""
    bm = bmesh.new()
    nu = 64
    nv = 24
    rings = []
    for j in range(1, nv):
        vn = j / float(nv - 1)
        if vn < 0.45:
            s = vn / 0.45
            r = 4.60 * s
            z = 0.0
        elif vn < 0.72:
            s = (vn - 0.45) / 0.27
            ang_c = s * math.pi * 0.5
            r = 4.60 + 0.90 * math.sin(ang_c)
            z = 0.90 * (1.0 - math.cos(ang_c))
        else:
            s = (vn - 0.72) / 0.28
            r = 5.50
            z = 0.90 + 5.00 * s
        ring = []
        for i in range(nu):
            th = 2.0 * math.pi * i / float(nu)
            ring.append(Vector((r * math.cos(th), r * math.sin(th), z)))
        rings.append(ring)

    b_rings = [[bm.verts.new(p) for p in r] for r in rings]
    center_v = bm.verts.new(Vector((0.0, 0.0, 0.0)))
    for i in range(nu):
        i2 = (i + 1) % nu
        bm.faces.new((center_v, b_rings[0][i], b_rings[0][i2]))
    for j in range(len(b_rings) - 1):
        r0, r1 = b_rings[j], b_rings[j + 1]
        for i in range(nu):
            i2 = (i + 1) % nu
            bm.faces.new((r0[i], r0[i2], r1[i2], r1[i]))

    stage_obj = make_mesh_obj("Studio_Cyclorama_Crimson", bm, col, mat=mats["backdrop_crimson"], smooth=True)
    add_subsurf(stage_obj, levels=1, render_levels=1)
    return [stage_obj]


def setup_studio_lighting(col):
    """Balanced studio 4-point lighting rig calibrated for rich saturated crimson, maroon & warm bronze tones."""
    lights = []

    def add_area(name, loc, target, energy, size_x, size_y, color=(1.0, 0.96, 0.92)):
        ld = bpy.data.lights.new(name=name + "_Data", type="AREA")
        ld.shape = "RECTANGLE"
        ld.size = size_x
        ld.size_y = size_y
        ld.energy = energy
        ld.color = color
        if hasattr(ld, "spread"):
            ld.spread = math.radians(100.0)
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        col.objects.link(lo)
        _aim_object_at(lo, target)
        lights.append(lo)
        return lo

    add_area("Key_Softbox_FrontLeft", (-1.75, -2.55, 2.55), (0.02, -0.02, 1.15), energy=155.0, size_x=1.40, size_y=1.70, color=(1.0, 0.95, 0.90))
    add_area("Fill_Card_FrontRight", (2.10, -2.35, 0.95), (0.0, 0.0, 0.92), energy=48.0, size_x=2.2, size_y=2.0, color=(0.94, 0.97, 1.0))
    add_area("Rim_Strip_BackRight", (1.90, 1.75, 2.15), (0.0, 0.02, 1.25), energy=145.0, size_x=0.45, size_y=2.3, color=(1.0, 0.96, 0.90))
    add_area("Rim_Strip_BackLeft", (-1.95, 1.55, 1.95), (0.0, 0.02, 1.10), energy=130.0, size_x=0.45, size_y=2.2, color=(0.98, 0.96, 1.0))
    add_area("Top_Hair_Kicker", (0.12, -0.35, 2.85), (0.0, 0.0, 1.66), energy=75.0, size_x=0.85, size_y=0.85, color=(1.0, 0.97, 0.92))
    add_area("Bounce_Low_Front", (-0.30, -1.95, 0.25), (0.0, -0.05, 0.22), energy=26.0, size_x=1.5, size_y=0.5, color=(1.0, 0.95, 0.92))

    return lights


def setup_cameras(col):
    cams = {}

    def make_cam(name, loc, target, lens=75.0, res=(1200, 1600), dof_target=None, fstop=5.6):
        cd = bpy.data.cameras.new(name + "_Data")
        cd.lens = lens
        cd.clip_start = 0.05
        cd.clip_end = 40.0
        if dof_target is not None:
            cd.dof.use_dof = True
            cd.dof.focus_distance = (Vector(loc) - Vector(dof_target)).length
            cd.dof.aperture_fstop = fstop
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        col.objects.link(co)
        _aim_object_at(co, target)
        cams[name] = (co, res)
        return co

    make_cam("cam_front_match", (0.0, -4.35, 0.92), (0.0, 0.0, 0.91), lens=82.0, res=(1080, 1920))
    make_cam("cam_three_quarter", (-2.35, -2.85, 1.12), (0.02, 0.02, 0.92), lens=72.0, res=(1320, 1600))
    make_cam("cam_macro_head", (-0.34, -1.04, 1.63), (0.0, -0.02, 1.62), lens=105.0, res=(1350, 1350), dof_target=(0.0, -0.075, 1.62), fstop=6.3)
    make_cam("cam_macro_upper", (0.95, -1.58, 1.24), (0.04, -0.04, 1.12), lens=75.0, res=(1400, 1200))
    make_cam("cam_macro_shoes", (-0.75, -1.35, 0.42), (0.0, -0.04, 0.25), lens=75.0, res=(1400, 1150))
    make_cam("cam_rear_three_quarter", (2.15, 2.75, 1.25), (0.0, 0.04, 0.96), lens=72.0, res=(1200, 1600))

    return cams


def configure_render(samples=96):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    optix_found = False
    for d in prefs.devices:
        if d.type == "OPTIX":
            d.use = True
            optix_found = True
        else:
            d.use = False
    if not optix_found:
        prefs.compute_device_type = "CUDA"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = (d.type == "CUDA")

    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 4
    scene.render.use_persistent_data = False

    world = bpy.data.worlds.new("Shakyamuni_StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.07, 0.012, 0.011, 1.0)
        bg.inputs["Strength"].default_value = 0.35

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.05


def build_and_render():
    t0 = time.time()
    out_dir = os.environ.get("CHAR_OUT_DIR", "/tmp/shakyamuni_v3")
    os.makedirs(out_dir, exist_ok=True)
    samples = int(os.environ.get("CHAR_SAMPLES", "64"))
    res_scale = float(os.environ.get("CHAR_SCALE", "0.65"))

    clear_scene()
    mats = create_character_materials()

    col_char = get_collection("Shakyamuni_Character")
    col_head = get_collection("01_Head_Hair_Mala", col_char)
    col_upper = get_collection("02_Hoodie_Kasaya_Bomber", col_char)
    col_acc = get_collection("03_Backpack_Harness", col_char)
    col_lower = get_collection("04_Cargos_Socks", col_char)
    col_shoes = get_collection("05_Sneakers", col_char)
    col_studio = get_collection("Studio_Stage_Cameras")

    build_head_assembly(col_head, mats)
    build_upper_garments(col_upper, mats)
    build_backpack_and_straps(col_acc, mats)
    build_lower_garments(col_lower, mats)
    build_footwear(col_shoes, mats)
    build_studio_stage(col_studio, mats)
    setup_studio_lighting(col_studio)
    cams = setup_cameras(col_studio)
    configure_render(samples=samples)

    scene = bpy.context.scene
    scene.camera = cams["cam_front_match"][0]
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "shakyamuni.blend"))
    print(f"BUILD_OK in {time.time() - t0:.2f}s | Objects: {len(bpy.data.objects)}")

    only_cam = os.environ.get("CHAR_ONLY_CAM", "").strip()
    for name, (cam_obj, (rw, rh)) in cams.items():
        if only_cam and name != only_cam:
            continue
        t_r = time.time()
        scene.camera = cam_obj
        scene.render.resolution_x = max(128, int(rw * res_scale))
        scene.render.resolution_y = max(128, int(rh * res_scale))
        scene.render.image_settings.file_format = "PNG"
        out_path = os.path.join(out_dir, f"{name}.png")
        scene.render.filepath = out_path
        bpy.ops.render.render(write_still=True)
        print(f"RENDER_OK {name} ({scene.render.resolution_x}x{scene.render.resolution_y}) in {time.time() - t_r:.2f}s")

    if os.environ.get("CHAR_EXPORT_GLB", "0") == "1":
        bpy.ops.object.select_all(action="DESELECT")
        for col_sub in (col_head, col_upper, col_acc, col_lower, col_shoes):
            for o in col_sub.objects:
                if o.type == "MESH":
                    o.select_set(True)
        bpy.ops.export_scene.gltf(
            filepath=os.path.join(out_dir, "shakyamuni.glb"),
            use_selection=True,
            export_apply=True,
        )
        print("GLB_EXPORT_OK")

    print(f"ALL_DONE in {time.time() - t0:.2f}s")


if __name__ == "__main__":
    build_and_render()
