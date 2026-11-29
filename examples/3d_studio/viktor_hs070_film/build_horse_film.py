import json
import math
import os
import sys
import time
import bpy
from mathutils import Vector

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

from film_environment import build_film_environment
from horse_ik_gait import (
    build_film_horse_and_rig,
    animate_viktor_film,
    build_hoof_spark_fx,
)


def _enable_cycles_gpu(scene):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            matched = [d for d in prefs.devices if d.type == backend]
            if matched:
                for d in prefs.devices:
                    d.use = (d.type == backend)
                scene.cycles.device = "GPU"
                return backend
        except Exception:
            pass
    scene.cycles.device = "CPU"
    return "CPU"


def _clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _setup_cinema_cameras(scene, col_cam, body_y_frames, total_frames=360):
    """
    Build 4 studio cinema cameras with tracked Empty target + shallow DOF:
      - Cam_Shot1_Ignition (f 1..84): low dolly inside shadowed hangar bay
      - Cam_Shot2_Breach   (f 85..180): exterior wet runway crane looking back through parting blast doors
      - Cam_Shot3_Gallop   (f 181..282): low 50mm high-speed side tracking dolly
      - Cam_Shot4_HaltHero (f 283..360): anticipation push-in catching braking slide into hero stare
    Bound to Blender timeline markers at [1, 85, 181, 283].
    """
    tgt = bpy.data.objects.new("Cam_FocusTarget", None)
    tgt.empty_display_type = "PLAIN_AXES"
    tgt.empty_display_size = 0.25
    col_cam.objects.link(tgt)

    # Keyframe focus target smoothly on Horse Center/Chest along entire 360f timeline so ears + hooves NEVER crop!
    for f in range(1, total_frames + 1):
        yb = body_y_frames[f - 1]
        if f <= 84:
            tgt.location = (0.0, yb - 0.25, 1.08)
        elif f <= 180:
            tgt.location = (0.0, yb - 0.05, 0.96)
        elif f <= 282:
            tgt.location = (0.0, yb + 0.05, 0.96)
        else:
            tgt.location = (0.0, yb - 0.08, 1.06)
        tgt.keyframe_insert(data_path="location", frame=f)

    def make_cam(name, lens, fstop):
        cd = bpy.data.cameras.new(name + "_Data")
        cd.lens = lens
        cd.sensor_width = 36.0
        cd.clip_start = 0.05
        cd.clip_end = 250.0
        cd.dof.use_dof = True
        cd.dof.focus_object = tgt
        cd.dof.aperture_fstop = fstop
        co = bpy.data.objects.new(name, cd)
        col_cam.objects.link(co)
        con = co.constraints.new("TRACK_TO")
        con.target = tgt
        con.track_axis = "TRACK_NEGATIVE_Z"
        con.up_axis = "UP_Y"
        return co

    cam1 = make_cam("Cam_Shot1_Ignition", lens=26.0, fstop=2.8)
    cam2 = make_cam("Cam_Shot2_Breach", lens=30.0, fstop=4.0)
    cam3 = make_cam("Cam_Shot3_GallopTrack", lens=32.0, fstop=3.2)
    cam4 = make_cam("Cam_Shot4_HaltHero", lens=32.0, fstop=2.8)

    # Shot 1 (1..84): STRICTLY INSIDE Hangar Bay (Y >= -2.55m, inside closed BlastDoor at -3.0m!) 28mm hero dolly!
    for f in range(1, 85):
        u = (f - 1.0) / 83.0
        cam1.location = (-1.62 + 0.20 * u, -2.52 + 0.26 * u, 1.04 + 0.14 * math.sin(u * math.pi * 0.65))
        cam1.keyframe_insert(data_path="location", frame=f)

    # Shot 2 (85..180): 30mm wide low portal tracking capturing parting Blast Doors framing full breach & tarmac sparks!
    for f in range(85, 181):
        u = (f - 85.0) / 95.0
        yb = body_y_frames[f - 1]
        cam2.location = (-1.05 - 1.25 * u, min(-6.4, yb - 4.9), 0.56 + 0.34 * u)
        cam2.keyframe_insert(data_path="location", frame=f)

    # Shot 3 (181..282): 32mm low thoroughbred side tracking dolly inside left lane capturing FULL gallop + gantries + puddles!
    for f in range(181, 283):
        u = (f - 181.0) / 101.0
        yb = body_y_frames[f - 1]
        cx = -3.65 + 0.25 * math.sin(u * math.pi)
        cy = yb - (1.85 - 0.30 * math.sin(u * math.pi * 0.5))
        cz = 0.72 + 0.16 * math.sin(u * math.pi)
        cam3.location = (cx, cy, cz)
        cam3.keyframe_insert(data_path="location", frame=f)

    # Shot 4 (283..360): 32mm hero anticipation push-in with clean top ear headroom & full puddle reflections!
    y_final = body_y_frames[-1]
    for f in range(283, total_frames + 1):
        u = (f - 283.0) / float(total_frames - 283)
        u_ease = 1.0 - (1.0 - u) ** 2.2
        yb = body_y_frames[f - 1]
        cx = -2.65 + 0.45 * u_ease
        cy = (yb - 3.70) * (1.0 - u_ease) + (y_final - 3.85) * u_ease
        cz = 0.64 + 0.44 * u_ease
        cam4.location = (cx, cy, cz)
        cam4.keyframe_insert(data_path="location", frame=f)

    # Bind cameras to exact cut markers!
    cuts = [(1, cam1), (85, cam2), (181, cam3), (283, cam4)]
    for fr_cut, c_obj in cuts:
        mk = scene.timeline_markers.new(c_obj.name, frame=fr_cut)
        mk.camera = c_obj

    scene.camera = cam1
    return {"cam1": cam1, "cam2": cam2, "cam3": cam3, "cam4": cam4, "cuts": cuts}


def _configure_render(scene, width=1600, height=900, samples=44, total_frames=360):
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.render.fps = 24

    scene.render.engine = "CYCLES"
    backend = _enable_cycles_gpu(scene)
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.018
    scene.cycles.use_denoising = True
    if hasattr(scene.cycles, "denoiser"):
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.volume_bounces = 1
    if hasattr(scene.cycles, "volume_step_rate"):
        scene.cycles.volume_step_rate = 2.0
    scene.cycles.sample_clamp_indirect = 8.0

    # Real Cycles 3D Motion Blur!
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.40

    # Color Management
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.15

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    return backend


def main():
    t0 = time.time()
    out_dir = os.environ.get("FILM_OUT_DIR", os.path.join(FILM_DIR, "out"))
    decal_dir = os.path.join(out_dir, "decals")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(decal_dir, exist_ok=True)

    mode = os.environ.get("FILM_MODE", "verify_keyframes")
    shot_id = int(os.environ.get("FILM_SHOT", "0"))
    samples = int(os.environ.get("FILM_SAMPLES", "32" if mode == "verify_keyframes" else "44"))
    width = int(os.environ.get("FILM_W", "960" if mode == "verify_keyframes" else "1600"))
    height = int(os.environ.get("FILM_H", "540" if mode == "verify_keyframes" else "900"))
    total_frames = 360

    _clear_scene()
    scene = bpy.context.scene
    scene.frame_set(1)

    build_film_environment(scene)

    col_rig = bpy.data.collections.new("Horse_Rig")
    col_mech = bpy.data.collections.new("Horse_Mesh")
    col_fx = bpy.data.collections.new("Sparks_FX")
    col_cam = bpy.data.collections.new("Cinema_Cameras")
    for c in (col_rig, col_mech, col_fx, col_cam):
        scene.collection.children.link(c)

    arm_obj, mats, _ = build_film_horse_and_rig(col_rig, col_mech, decal_dir)
    body_y_frames, impact_events = animate_viktor_film(arm_obj, mats, total_frames=total_frames)
    build_hoof_spark_fx(col_fx, impact_events)
    cams = _setup_cinema_cameras(scene, col_cam, body_y_frames, total_frames=total_frames)

    imp_path = os.path.join(out_dir, "impact_events.json")
    with open(imp_path, "w") as fj:
        json.dump(impact_events, fj)

    backend = _configure_render(scene, width=width, height=height, samples=samples, total_frames=total_frames)
    print(f"FILM_SCENE_READY backend={backend} impacts={len(impact_events)} y_end={body_y_frames[-1]:.2f}m build_s={time.time()-t0:.2f}")

    if mode == "save_blend":
        bp = os.path.join(out_dir, "viktor_hs070_film.blend")
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=bp)
        print("SAVED_BLEND:", bp)
        return

    if mode == "verify_keyframes":
        kf_dir = os.path.join(out_dir, "keyframes")
        os.makedirs(kf_dir, exist_ok=True)
        # 8 representative frames covering all 4 shots & gait phases!
        test_frames = [
            (5,   cams["cam1"]),  # Shot 1 dark sleeping silhouette
            (32,  cams["cam1"]),  # Shot 1 optic flare wake-up + paw pose
            (92,  cams["cam2"]),  # Shot 2 blast doors opening, diagonal trot launch
            (138, cams["cam2"]),  # Shot 2 charging out doorway into dawn mist
            (204, cams["cam3"]),  # Shot 3 full gallop strike
            (212, cams["cam3"]),  # Shot 3 airborne gathered suspension under gantry
            (300, cams["cam4"]),  # Shot 4 heavy brake slide + sparks
            (352, cams["cam4"]),  # Shot 4 hero coiled alert end stare
        ]
        for fr, cam_obj in test_frames:
            scene.camera = cam_obj
            scene.frame_set(fr)
            fp = os.path.join(kf_dir, f"kf_{fr:04d}.png")
            scene.render.filepath = fp
            bpy.ops.render.render(write_still=True)
            print("KF_RENDERED:", fr, fp)
        return

    if mode == "render_shot":
        shot_ranges = {
            1: (1, 84, cams["cam1"]),
            2: (85, 180, cams["cam2"]),
            3: (181, 282, cams["cam3"]),
            4: (283, 360, cams["cam4"]),
        }
        if shot_id not in shot_ranges:
            raise ValueError(f"Invalid FILM_SHOT={shot_id}; expected 1..4")
        f_a, f_b, cam_obj = shot_ranges[shot_id]
        scene.camera = cam_obj
        fr_dir = os.path.join(out_dir, f"shot_{shot_id}")
        os.makedirs(fr_dir, exist_ok=True)
        t_ren = time.time()
        for fr in range(f_a, f_b + 1):
            scene.frame_set(fr)
            scene.render.filepath = os.path.join(fr_dir, f"frame_{fr:04d}.png")
            bpy.ops.render.render(write_still=True)
        print(f"SHOT_{shot_id}_DONE frames={f_a}..{f_b} total_s={time.time()-t_ren:.1f}")


if __name__ == "__main__":
    main()
