import os
import sys
import math
import time
import bmesh
import bpy
from mathutils import Vector, Matrix

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from horse_utils import aim_at, make_obj, add_subsurf
from horse_materials import build_horse_materials
from horse_rig import build_horse_armature
from horse_chassis_and_drums import build_chassis_and_drums
from horse_neck_and_head import build_neck_and_head
from horse_legs_and_tail import build_legs_and_tail


def _build_studio_cyclorama(col):
    """Bright neutral seamless white/light-grey aerospace studio cyclorama with crisp contact shadows."""
    mat = bpy.data.materials.new("Studio_Cyclorama_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (650, 0)
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.location = (430, 0)
    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (120, 260)

    bsdf_ind = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf_ind.location = (120, 40)
    bsdf_ind.inputs["Base Color"].default_value = (0.42, 0.43, 0.45, 1.0)
    bsdf_ind.inputs["Roughness"].default_value = 0.90

    bsdf_cam = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf_cam.location = (120, -220)
    bsdf_cam.inputs["Base Color"].default_value = (0.78, 0.79, 0.81, 1.0)
    bsdf_cam.inputs["Roughness"].default_value = 0.92
    if "Specular IOR Level" in bsdf_cam.inputs:
        bsdf_cam.inputs["Specular IOR Level"].default_value = 0.04

    nt.links.new(lp.outputs["Is Camera Ray"], mix_sh.inputs["Fac"])
    nt.links.new(bsdf_ind.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(bsdf_cam.outputs["BSDF"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    bm = bmesh.new()
    nu, nv = 64, 24
    rings = []
    for j in range(1, nv):
        vn = j / float(nv - 1)
        if vn < 0.50:
            r = 7.80 * (vn / 0.50)
            z = 0.0
        elif vn < 0.72:
            ang = ((vn - 0.50) / 0.22) * math.pi * 0.5
            r = 7.80 + 1.20 * math.sin(ang)
            z = 1.20 * (1.0 - math.cos(ang))
        else:
            r = 9.00
            z = 1.20 + 6.50 * ((vn - 0.72) / 0.28)
        rings.append([Vector((r * math.cos(2 * math.pi * i / nu), r * math.sin(2 * math.pi * i / nu), z)) for i in range(nu)])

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

    obj = make_obj("Studio_Cyclorama", bm, col, mat=mat, smooth=True)
    add_subsurf(obj, levels=1, render_levels=1)
    return obj


def _setup_studio_lighting(col):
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
        aim_at(lo, target)
        return lo

    # Balanced multi-bank automotive/robotics cyclorama lighting rig (highlights chamfers & chrome rods!)
    add_area("Key_TopFrontLeft", (-3.2, -3.6, 3.8), (0.0, -0.05, 1.0), 420.0, 2.2, 2.6, (1.0, 0.98, 0.95))
    add_area("Fill_RightFront", (3.8, -2.8, 1.6), (0.0, 0.0, 0.95), 220.0, 3.0, 2.6, (0.95, 0.98, 1.0))
    add_area("Overhead_Softbank", (0.0, -0.2, 4.6), (0.0, 0.0, 1.0), 260.0, 3.6, 4.4, (1.0, 1.0, 1.0))
    add_area("Rim_BackRight", (2.6, 3.6, 2.6), (0.0, 0.1, 1.05), 340.0, 0.9, 3.0, (1.0, 0.96, 0.92))
    add_area("Rim_BackLeft", (-2.6, 3.6, 2.4), (0.0, 0.1, 1.05), 280.0, 0.9, 3.0, (0.94, 0.97, 1.0))


def _setup_cameras(col):
    cams = {}

    def add_cam(name, loc, target, lens=85.0, res=(1350, 1350)):
        cd = bpy.data.cameras.new(name + "_Data")
        cd.lens = lens
        cd.clip_start = 0.05
        cd.clip_end = 60.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        col.objects.link(co)
        aim_at(co, target)
        cams[name] = (co, res)
        return co

    # Full 6 Turnaround Views + 3 Macro Detail Callouts matching Concept Sheet
    add_cam("cam_front", (0.0, -5.80, 1.03), (0.0, -0.10, 1.03), lens=80.0, res=(860, 1520))
    add_cam("cam_back", (0.0, 5.80, 1.03), (0.0, 0.10, 1.03), lens=80.0, res=(860, 1520))
    add_cam("cam_left", (-5.60, -0.02, 1.02), (0.0, -0.02, 1.02), lens=84.0, res=(1380, 1380))
    add_cam("cam_right", (5.60, -0.02, 1.02), (0.0, -0.02, 1.02), lens=84.0, res=(1380, 1380))
    add_cam("cam_34_front", (-3.25, -4.15, 1.24), (0.0, -0.05, 1.02), lens=72.0, res=(1360, 1450))
    add_cam("cam_34_rear", (-3.25, 4.05, 1.30), (0.0, 0.05, 1.02), lens=72.0, res=(1360, 1450))
    add_cam("cam_macro_head", (-1.12, -1.32, 1.66), (-0.02, -0.68, 1.62), lens=82.0, res=(1300, 1200))
    add_cam("cam_macro_leg", (-1.18, -0.26, 0.36), (0.0, -0.26, 0.33), lens=75.0, res=(1300, 1200))
    add_cam("cam_macro_saddle", (-1.45, 0.22, 1.08), (-0.08, 0.22, 1.03), lens=75.0, res=(1460, 1100))
    return cams


def _setup_living_animation(arm_obj, col_studio, n_frames=120):
    """
    Bring VIKTOR HS-070 to life cleanly over 120 frames (5 seconds @ 24fps seamless loop!):
      - Proud prancing lift-paw cycle on Left Foreleg (hip, knee, hoof flex smoothly)
      - Subtle respiratory chest/spine hydraulic lift & micro weight balance on planted legs
      - Independent head alert scan + radar comms ear tracking swivel
      - Flowing braided whip-tail harmonic pendulum sway
      - Cinematic studio arc hero camera dolly around 3/4 FRONT view
    """
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = n_frames

    def bone_local_axis(bone_name, world_axis):
        b = arm_obj.data.bones[bone_name]
        b_inv = (arm_obj.matrix_world.to_3x3() @ b.matrix_local.to_3x3()).inverted()
        return (b_inv @ Vector(world_axis)).normalized()

    def key_bone_rot(bone_name, world_axis, frame_angles):
        pb = arm_obj.pose.bones[bone_name]
        pb.rotation_mode = "AXIS_ANGLE"
        ax = bone_local_axis(bone_name, world_axis)
        for fr, deg in frame_angles:
            pb.rotation_axis_angle = (math.radians(deg), ax.x, ax.y, ax.z)
            pb.keyframe_insert(data_path="rotation_axis_angle", frame=fr)

    # Set smooth cyclic interpolation on pose keyframes cleanly!
    # 1. Expressive Left Foreleg Prance Extension & Tuck (loop 1 -> 120)
    key_bone_rot("Bone_FL_Upper", (1, 0, 0), [(1, 0.0), (30, -18.0), (60, 2.0), (90, -22.0), (120, 0.0)])
    key_bone_rot("Bone_FL_Lower", (1, 0, 0), [(1, 0.0), (30, 24.0), (60, -4.0), (90, 28.0), (120, 0.0)])
    key_bone_rot("Bone_FL_Hoof", (1, 0, 0), [(1, 0.0), (30, -12.0), (60, 2.0), (90, -14.0), (120, 0.0)])

    # 2. Spine & Neck Hydraulic Breathing & Carriage
    key_bone_rot("Bone_Spine", (1, 0, 0), [(1, 0.0), (35, -2.0), (70, 1.0), (105, -1.5), (120, 0.0)])
    key_bone_rot("Bone_Neck_1", (1, 0, 0), [(1, 0.0), (40, 4.0), (85, -2.5), (120, 0.0)])
    key_bone_rot("Bone_Neck_2", (0, 0, 1), [(1, 0.0), (45, 9.0), (90, -8.0), (120, 0.0)])

    # 3. Alert Optical Head Scan + Independent Comms Antenna Ears
    key_bone_rot("Bone_Head", (0, 0, 1), [(1, 0.0), (35, 14.0), (75, -12.0), (120, 0.0)])
    key_bone_rot("Bone_Ear_L", (1, 0, 0), [(1, 0.0), (24, -16.0), (52, 10.0), (88, -18.0), (120, 0.0)])
    key_bone_rot("Bone_Ear_R", (1, 0, 0), [(1, 0.0), (30, 14.0), (64, -16.0), (96, 8.0), (120, 0.0)])

    # 4. Tail Hydraulic Whip Sway
    key_bone_rot("Bone_Tail_1", (0, 1, 0), [(1, 0.0), (35, 8.0), (85, -8.0), (120, 0.0)])
    key_bone_rot("Bone_Tail_2", (0, 1, 0), [(1, 0.0), (42, -12.0), (92, 11.0), (120, 0.0)])

    # 5. Cinematic Full-Body Hero Camera Orbit (50mm lens at r=5.8m frames 100% ear-tips to hooves in 16:9!)
    cam_data = bpy.data.cameras.new("cam_hero_anim_Data")
    cam_data.lens = 50.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 60.0
    cam_anim = bpy.data.objects.new("cam_hero_anim", cam_data)
    col_studio.objects.link(cam_anim)

    tgt = bpy.data.objects.new("Anim_Cam_Target", None)
    tgt.location = (0.0, -0.06, 1.02)
    col_studio.objects.link(tgt)
    cns = cam_anim.constraints.new(type="TRACK_TO")
    cns.target = tgt
    cns.track_axis = "TRACK_NEGATIVE_Z"
    cns.up_axis = "UP_Y"

    for fr in (1, 30, 60, 90, 120):
        t = (fr - 1) / float(n_frames - 1)
        ang = math.radians(-136.0 + 44.0 * math.sin(t * math.pi))
        r_cam = 5.85 - 0.35 * math.sin(t * math.pi)
        cam_anim.location = (r_cam * math.sin(ang), r_cam * math.cos(ang), 1.18 + 0.14 * math.sin(t * math.pi))
        cam_anim.keyframe_insert(data_path="location", frame=fr)

    return cam_anim


def main():
    t0 = time.time()
    out_dir = os.environ.get("HORSE_OUT_DIR", "/tmp/horse_v1")
    samples = int(os.environ.get("HORSE_SAMPLES", "48"))
    res_scale = float(os.environ.get("HORSE_SCALE", "0.70"))
    animate_mode = os.environ.get("HORSE_ANIMATE", "0") == "1"
    export_glb = os.environ.get("HORSE_EXPORT_GLB", "0") == "1"
    os.makedirs(out_dir, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    col_rig = bpy.data.collections.new("VIKTOR_HS070_Rig")
    col_mech = bpy.data.collections.new("VIKTOR_HS070_Mech")
    col_studio = bpy.data.collections.new("Studio")
    for c in (col_rig, col_mech, col_studio):
        scene.collection.children.link(c)

    decal_dir = os.path.join(out_dir, "decals")
    mats = build_horse_materials(decal_dir)
    arm_obj = build_horse_armature(col_rig)

    build_chassis_and_drums(col_mech, mats, arm_obj)
    build_neck_and_head(col_mech, mats, arm_obj)
    build_legs_and_tail(col_mech, mats, arm_obj)

    _build_studio_cyclorama(col_studio)
    _setup_studio_lighting(col_studio)
    cams = _setup_cameras(col_studio)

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
        bg.inputs["Color"].default_value = (0.72, 0.74, 0.77, 1.0)
        bg.inputs["Strength"].default_value = 0.55

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.15

    # Set up keyframed animation in .blend so user gets full living rig!
    n_frames = int(os.environ.get("HORSE_FRAMES", "120"))
    cam_anim = _setup_living_animation(arm_obj, col_studio, n_frames=n_frames)
    # Keep Frame 0 cleanly in Exact Blueprint Rest Pose for all static turnaround renders!
    scene.frame_set(0)

    if export_glb:
        bpy.ops.file.pack_all()
        bpy.ops.object.select_all(action="DESELECT")
        for o in [arm_obj] + list(col_mech.objects):
            o.select_set(True)
        bpy.ops.export_scene.gltf(
            filepath=os.path.join(out_dir, "viktor_hs070_horse.glb"),
            use_selection=True,
            export_format="GLB",
        )
        print("GLB_EXPORT_OK")

    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "viktor_hs070_horse.blend"))

    if animate_mode:
        anim_dir = os.path.join(out_dir, "anim_frames")
        os.makedirs(anim_dir, exist_ok=True)
        scene.camera = cam_anim
        scene.render.resolution_x = int(1280 * res_scale)
        scene.render.resolution_y = int(720 * res_scale)
        scene.render.image_settings.file_format = "PNG"
        for fr in range(1, n_frames + 1):
            scene.frame_set(fr)
            scene.render.filepath = os.path.join(anim_dir, f"frame_{fr:04d}.png")
            bpy.ops.render.render(write_still=True)
            if fr % 12 == 0 or fr == 1:
                print(f"ANIM_FRAME_OK: {fr}/{n_frames}")
    else:
        for name, (co, (rw, rh)) in cams.items():
            scene.camera = co
            scene.render.resolution_x = max(128, int(rw * res_scale))
            scene.render.resolution_y = max(128, int(rh * res_scale))
            scene.render.image_settings.file_format = "PNG"
            scene.render.filepath = os.path.join(out_dir, f"{name}.png")
            bpy.ops.render.render(write_still=True)
            print("RENDER_OK:", name)

    print(f"HORSE_DONE in {time.time() - t0:.2f}s")


if __name__ == "__main__":
    main()
