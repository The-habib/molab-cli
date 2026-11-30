"""
3D Studio, Blender 5.0 OPTIX, Asset Integrity Audit, Conversion & Turnaround Engine.
Transforms ephemeral Blackwell 96GB pods into a headless production 3D render farm.
"""

from __future__ import annotations

import base64
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from molab_cli.exceptions import ValidationError
from molab_cli.jobs import JobManager
from molab_cli.sandbox import SandboxSession
from molab_cli.transfer import TransferManager

DEFAULT_BLENDER_VERSION = "5.0.1"
DEFAULT_BLENDER_BIN = "/workspace/blender/blender"

STUDIO_SYNC_EXCLUDES = [
    "__pycache__/*", "*/__pycache__/*", "*.pyc", "*.pyo",
    ".git/*", "*/.git/*", ".pytest_cache/*",
    "renders_*/*", "textures/*", "turntable_frames/*", "_turntable_frames/*",
    "*.png", "*.jpg", "*.jpeg", "*.mp4", "*.gif", "*.glb", "*.blend", "*.blend1",
    "_tmp_*", "probe_*", "diag_*",
]


def resolve_remote_blender_bin(session: SandboxSession) -> str:
    """Locate an executable headless Blender binary on the pod (prefers /workspace/blender/blender)."""
    probe_cmd = (
        "for p in /workspace/blender/blender \"$(command -v blender 2>/dev/null)\"; do "
        "if [ -n \"$p\" ] && [ -x \"$p\" ]; then echo \"$p\"; break; fi; "
        "done"
    )
    out = session.execute_command(probe_cmd, timeout=10.0).strip()
    if out:
        return out.splitlines()[-1].strip()
    return DEFAULT_BLENDER_BIN


def _blender_open_snippet(asset_var: str = "asset") -> str:
    """Shared Blender Python snippet to reset factory settings and open/import any major 3D format."""
    return f"""ext = os.path.splitext({asset_var})[1].lower()
bpy.ops.wm.read_factory_settings(use_empty=True)
if ext == ".blend":
    bpy.ops.wm.open_mainfile(filepath={asset_var})
elif ext in (".glb", ".gltf"):
    bpy.ops.import_scene.gltf(filepath={asset_var})
elif ext == ".obj":
    bpy.ops.wm.obj_import(filepath={asset_var})
elif ext == ".fbx":
    bpy.ops.import_scene.fbx(filepath={asset_var})
elif ext == ".stl":
    bpy.ops.wm.stl_import(filepath={asset_var})
elif ext == ".ply":
    bpy.ops.wm.ply_import(filepath={asset_var})
else:
    raise RuntimeError(f"Unsupported 3D asset extension: {{ext}}")"""


def probe_3d_environment(session: SandboxSession) -> Dict[str, Any]:
    """
    Inspect remote pod readiness for headless 3D/VFX production:
    GPU/VRAM/driver, free workspace disk GB, Blender binary & version,
    Cycles OPTIX/CUDA devices, warmed kernel cache, FFmpeg/FFprobe, and Python imaging libraries.
    """
    session.resolve()
    probe_py = r"""
import glob, json, os, shutil, subprocess

info = {
    "gpu": None,
    "vram_gb": None,
    "driver_version": None,
    "disk_free_gb": None,
    "blender_bin": None,
    "blender_version": None,
    "optix_devices": [],
    "cuda_devices": [],
    "cache_warmed": False,
    "ffmpeg": shutil.which("ffmpeg"),
    "ffprobe": shutil.which("ffprobe"),
    "python_packages": {},
    "headless_libs": {},
}

try:
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
        stderr=subprocess.DEVNULL, text=True, timeout=5
    ).strip()
    if out:
        line = out.splitlines()[0].split(",")
        info["gpu"] = line[0].strip()
        info["vram_gb"] = round(float(line[1].strip()) / 1024.0, 2)
        if len(line) >= 3:
            info["driver_version"] = line[2].strip()
except Exception:
    pass

try:
    target_fs = "/workspace" if os.path.isdir("/workspace") else "/"
    info["disk_free_gb"] = round(shutil.disk_usage(target_fs).free / (1024 ** 3), 1)
except Exception:
    pass

for pkg in ("numpy", "PIL"):
    try:
        __import__(pkg)
        info["python_packages"][pkg] = True
    except Exception:
        info["python_packages"][pkg] = False

for lib in ("libX11.so.6", "libXi.so.6", "libXrender.so.1", "libGL.so.1", "libxkbcommon.so.0"):
    try:
        rc = subprocess.call(["sh", "-c", f"ldconfig -p 2>/dev/null | grep -q '{lib}'"], timeout=3)
        info["headless_libs"][lib] = (rc == 0)
    except Exception:
        info["headless_libs"][lib] = False

for cand in ("/workspace/blender/blender", shutil.which("blender")):
    if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
        info["blender_bin"] = cand
        break

if info["blender_bin"]:
    try:
        ver = subprocess.check_output([info["blender_bin"], "--version"], stderr=subprocess.DEVNULL, text=True, timeout=10)
        info["blender_version"] = ver.splitlines()[0].strip() if ver else "unknown"
    except Exception:
        pass
    try:
        expr = (
            "import bpy, json; "
            "p = bpy.context.preferences.addons['cycles'].preferences; "
            "p.compute_device_type = 'OPTIX'; p.get_devices(); "
            "opt = [(d.name, d.type) for d in p.devices if d.type == 'OPTIX']; "
            "p.compute_device_type = 'CUDA'; p.get_devices(); "
            "cud = [(d.name, d.type) for d in p.devices if d.type == 'CUDA']; "
            "print('___CYCLES_DEVS___' + json.dumps({'OPTIX': opt, 'CUDA': cud}))"
        )
        cout = subprocess.check_output([info["blender_bin"], "-b", "--python-expr", expr], stderr=subprocess.STDOUT, text=True, timeout=25)
        for line in cout.splitlines():
            if "___CYCLES_DEVS___" in line:
                devs = json.loads(line.split("___CYCLES_DEVS___", 1)[1])
                info["optix_devices"] = devs.get("OPTIX", [])
                info["cuda_devices"] = devs.get("CUDA", [])
    except Exception:
        pass

cache_candidates = (
    glob.glob("/var/tmp/OptixCache*")
    + glob.glob("/tmp/OptixCache*")
    + [
        "/root/.cache/cycles",
        os.path.expanduser("~/.cache/cycles"),
        "/root/.cache/nvidia/OptixCache",
        "/root/.nv/OptixCache",
        os.path.expanduser("~/.nv/OptixCache"),
    ]
)
for cache_dir in cache_candidates:
    if os.path.isdir(cache_dir) and any(os.scandir(cache_dir)):
        info["cache_warmed"] = True
        break

info["ready"] = bool(info["blender_bin"] and (info["optix_devices"] or info["cuda_devices"]) and info["ffmpeg"])
print("___PROBE_3D___" + json.dumps(info))
"""
    b64 = base64.b64encode(probe_py.encode("utf-8")).decode("ascii")
    raw = session.execute_command(f"echo '{b64}' | base64 -d | python3", timeout=45.0)
    idx = raw.find("___PROBE_3D___")
    if idx != -1:
        line = raw[idx + len("___PROBE_3D___"):].splitlines()[0].strip()
        return json.loads(line)
    return {
        "ready": False,
        "error": "Failed to parse 3D environment telemetry",
        "raw_output": raw[-600:],
    }


def setup_blender_runtime(
    session: SandboxSession,
    blender_version: str = DEFAULT_BLENDER_VERSION,
    install_ffmpeg: bool = True,
    warm_optix: bool = True,
) -> Dict[str, Any]:
    """
    Idempotently install headless Blender Linux x64, X11/OpenGL runtime libraries,
    FFmpeg, and warm the Cycles OPTIX GPU kernel cache inside the cloud pod.
    """
    session.resolve()
    parts = blender_version.strip().split(".")
    if len(parts) < 2:
        raise ValidationError(f"Invalid Blender version string: {blender_version}", hint="Use e.g. '5.0.1' or '4.3.2'.")
    series = f"{parts[0]}.{parts[1]}"
    tar_name = f"blender-{blender_version}-linux-x64.tar.xz"
    url = f"https://download.blender.org/release/Blender{series}/{tar_name}"

    apt_pkgs = "libxi6 libxrender1 libgl1 libxkbcommon0 libsm6 libice6 libxfixes3 libxext6 xz-utils"
    if install_ffmpeg:
        apt_pkgs += " ffmpeg"

    warm_block = ""
    if warm_optix:
        warm_expr = (
            "import bpy; "
            "bpy.ops.wm.read_factory_settings(use_home=False, use_empty=False); "
            "s = bpy.context.scene; s.render.engine = 'CYCLES'; "
            "p = bpy.context.preferences.addons['cycles'].preferences; "
            "p.compute_device_type = 'OPTIX'; p.get_devices(); "
            "[setattr(d, 'use', d.type == 'OPTIX') for d in p.devices]; "
            "s.cycles.device = 'GPU'; s.cycles.samples = 2; "
            "s.render.resolution_x = 128; s.render.resolution_y = 128; "
            "s.render.filepath = '/tmp/_optix_warmup.png'; "
            "bpy.ops.render.render(write_still=True)"
        )
        warm_block = f"/workspace/blender/blender -b --python-expr {shlex.quote(warm_expr)} && rm -f /tmp/_optix_warmup.png\n"

    need_ff = " || ! command -v ffmpeg >/dev/null 2>&1" if install_ffmpeg else ""
    setup_sh = f"""set -e
export DEBIAN_FRONTEND=noninteractive
if ! command -v xz >/dev/null 2>&1 || ! (ldconfig -p 2>/dev/null | grep -q libXi.so.6 && ldconfig -p 2>/dev/null | grep -q libxkbcommon.so.0){need_ff}; then
    apt-get update -qq
    apt-get install -y -qq {apt_pkgs}
fi
if [ ! -x /workspace/blender/blender ] || ! /workspace/blender/blender --version | grep -q "{blender_version}"; then
    mkdir -p /workspace/blender
    curl -fL "{url}" -o "/tmp/{tar_name}"
    rm -rf /workspace/blender_tmp && mkdir -p /workspace/blender_tmp
    tar -xf "/tmp/{tar_name}" -C /workspace/blender_tmp --strip-components=1
    rm -rf /workspace/blender && mv /workspace/blender_tmp /workspace/blender
    rm -f "/tmp/{tar_name}"
fi
{warm_block}
echo "___SETUP_3D_OK___"
"""
    out = session.execute_command(setup_sh, timeout=420.0)
    if "___SETUP_3D_OK___" not in out:
        raise RuntimeError(f"3D runtime setup failed on pod {session.notebook_id}:\n{out[-1200:]}")
    return probe_3d_environment(session)


def build_asset_audit_script(asset_path: str, spike_threshold: float = 1.8) -> str:
    """
    Build a headless Blender Python script that inspects geometry counts,
    bounding dimensions, Solidify/modifier vertex spikes, topology issues
    (non-manifold edges, degenerate faces, negative scales, missing UVs),
    packed textures (including zero-black check), and camera/material bindings.
    """
    loader = _blender_open_snippet("asset")
    return f"""
import bpy, bmesh, json, os, sys
from mathutils import Vector

asset = {json.dumps(asset_path)}
spike_limit = {float(spike_threshold)}
{loader}

deps = bpy.context.evaluated_depsgraph_get()
meshes = []
total_verts = 0
total_faces = 0
total_tris = 0
spikes = []
non_manifold_total = 0
degenerate_total = 0
negative_scale_objs = []
missing_uv_objs = []
unapplied_modifiers = 0
bbox_min = [1e9, 1e9, 1e9]
bbox_max = [-1e9, -1e9, -1e9]

for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue
    if "Cyclorama" in obj.name or "Backdrop" in obj.name or "Floor" in obj.name:
        continue
    unapplied_modifiers += len(obj.modifiers)
    if any(float(s) < 0.0 for s in obj.scale):
        negative_scale_objs.append(obj.name)

    eval_obj = obj.evaluated_get(deps)
    mesh = eval_obj.to_mesh()
    nv = len(mesh.vertices)
    nf = len(mesh.polygons)
    nt = sum(max(1, len(p.vertices) - 2) for p in mesh.polygons)
    total_verts += nv
    total_faces += nf
    total_tris += nt

    if nf > 12 and len(mesh.uv_layers) == 0:
        missing_uv_objs.append(obj.name)

    # Lightweight bmesh topology audit (non-manifold edges + degenerate zero-area faces)
    if 0 < nf <= 120000:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        nm = sum(1 for e in bm.edges if not e.is_manifold and not e.is_boundary)
        deg = sum(1 for f in bm.faces if f.calc_area() < 1e-10)
        non_manifold_total += nm
        degenerate_total += deg
        bm.free()

    dims = [round(float(x), 4) for x in obj.dimensions]
    max_d = max(dims) if dims else 0.0
    if max_d > spike_limit:
        spikes.append({{"object": obj.name, "max_dimension_m": max_d, "dims_m": dims}})
    if nv > 0:
        for b in obj.bound_box:
            wb = obj.matrix_world @ Vector(b)
            for k in range(3):
                bbox_min[k] = min(bbox_min[k], float(wb[k]))
                bbox_max[k] = max(bbox_max[k], float(wb[k]))
    meshes.append({{"name": obj.name, "verts": nv, "faces": nf, "tris": nt, "dims_m": dims}})
    eval_obj.to_mesh_clear()

textures = []
black_textures = []
unpacked_textures = []
for img in bpy.data.images:
    if img.type in ("RENDER_RESULT", "COMPOSITING"):
        continue
    w, h = int(img.size[0]), int(img.size[1])
    packed = bool(img.packed_file)
    if not packed and img.filepath:
        unpacked_textures.append(img.name)
    mean_lum = None
    try:
        px = img.pixels
        n_px = len(px)
        if n_px > 0:
            step = max(4, (n_px // 2000) * 4)
            sample_vals = [px[i] for i in range(0, n_px, step)]
            mean_lum = round((sum(sample_vals) / max(1, len(sample_vals))) * 255.0, 2)
            if mean_lum < 1.5:
                black_textures.append(img.name)
    except Exception:
        pass
    textures.append({{"name": img.name, "size": [w, h], "packed": packed, "mean_u8": mean_lum}})

cameras = [o.name for o in bpy.data.objects if o.type == "CAMERA"]
materials = [m.name for m in bpy.data.materials]
scene_dims = [round(bbox_max[i] - bbox_min[i], 4) for i in range(3)] if bbox_min[0] < 1e8 else [0.0, 0.0, 0.0]

audit = {{
    "asset_path": asset,
    "mesh_objects": len(meshes),
    "total_vertices": total_verts,
    "total_faces": total_faces,
    "total_triangles": total_tris,
    "scene_dimensions_m": scene_dims,
    "geometry_spikes": spikes,
    "topology": {{
        "non_manifold_edges": non_manifold_total,
        "degenerate_faces": degenerate_total,
        "negative_scale_objects": negative_scale_objs,
        "missing_uv_objects": missing_uv_objs[:20],
        "unapplied_modifiers": unapplied_modifiers,
    }},
    "materials_count": len(materials),
    "textures_count": len(textures),
    "black_textures": black_textures,
    "unpacked_textures": unpacked_textures,
    "cameras": cameras,
    "meshes_top": sorted(meshes, key=lambda x: x["tris"], reverse=True)[:15],
    "textures": textures[:30],
    "healthy": (len(spikes) == 0 and len(black_textures) == 0 and len(negative_scale_objs) == 0),
}}
print("___3D_AUDIT___" + json.dumps(audit))
"""


def inspect_3d_asset(
    asset_path: str,
    session: Optional[SandboxSession] = None,
    spike_threshold: float = 1.8,
) -> Dict[str, Any]:
    """
    Run geometry, topology, UV, texture, and integrity audit on a 3D asset (.blend/.glb/.obj/.fbx/.stl/.ply).
    Uses local Blender if installed and path is local; otherwise runs remotely on the cloud pod.
    """
    is_local = os.path.exists(asset_path)
    local_blender = shutil.which("blender")

    if is_local and local_blender:
        script_src = build_asset_audit_script(os.path.abspath(asset_path), spike_threshold=spike_threshold)
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
            tf.write(script_src)
            tf_path = tf.name
        try:
            proc = subprocess.run([local_blender, "-b", "-P", tf_path], capture_output=True, text=True, timeout=90)
            for line in (proc.stdout or "").splitlines():
                if "___3D_AUDIT___" in line:
                    return json.loads(line.split("___3D_AUDIT___", 1)[1])
            raise RuntimeError(f"Local Blender audit failed:\n{(proc.stderr or proc.stdout)[-800:]}")
        finally:
            if os.path.exists(tf_path):
                os.remove(tf_path)

    if session is None:
        raise ValidationError(
            "Local Blender binary not found and no active pod session provided.",
            hint="Pass notebook_id (e.g. molab 3d inspect <pod_id> <asset>) or install Blender locally.",
        )

    session.resolve()
    remote_target = asset_path
    cleanup_target = False
    if is_local:
        tm = TransferManager(session)
        remote_target = f"/tmp/_audit_{uuid.uuid4().hex[:8]}_{os.path.basename(asset_path)}"
        tm.upload_file(asset_path, remote_target, verify_checksum=False)
        cleanup_target = True

    script_src = build_asset_audit_script(remote_target, spike_threshold=spike_threshold)
    remote_py = session._upload_temp_text_sync(script_src, prefix="_audit3d", suffix=".py")
    blender_bin = resolve_remote_blender_bin(session)
    try:
        out = session.execute_command(
            f"{shlex.quote(blender_bin)} -b -P {shlex.quote(remote_py)}",
            timeout=120.0,
        )
        for line in out.splitlines():
            if "___3D_AUDIT___" in line:
                return json.loads(line.split("___3D_AUDIT___", 1)[1])
        raise RuntimeError(f"Remote Blender audit failed:\n{out[-1000:]}")
    finally:
        cleanup_cmd = f"rm -f {shlex.quote(remote_py)}"
        if cleanup_target:
            cleanup_cmd += f" {shlex.quote(remote_target)}"
        try:
            session.execute_command(cleanup_cmd, timeout=15.0)
        except Exception:
            pass


def build_studio_render_script(
    asset_path: str,
    out_dir: str,
    mode: str = "draft",
    samples: int = 32,
    res_scale: float = 0.75,
    views: Optional[str] = None,
    frames: int = 96,
    fps: int = 24,
    clay: bool = False,
) -> str:
    """
    Generate a universal headless Cycles OPTIX studio photoshoot script for ANY .blend/.glb/.obj/.fbx/.stl/.ply asset.
    Automatically computes bounding-box hero cameras, sets up a neutral studio cyclorama & 3-point + rim
    lighting, supports Matte Clay geometry-inspection override (--mode clay), exports .glb in final mode,
    or renders a 360-degree linear orbital turntable + H.264 MP4 encode.
    """
    loader = _blender_open_snippet("asset")
    return f"""
import os, math, shutil, subprocess, bpy
from mathutils import Vector

asset = {json.dumps(asset_path)}
out_dir = {json.dumps(out_dir)}
mode = {json.dumps(mode)}
samples = {int(samples)}
res_scale = {float(res_scale)}
only_views = [x.strip().lower() for x in {json.dumps(views or "")}.split(",") if x.strip()]
n_frames = {int(frames)}
fps = {int(fps)}
clay_mode = {bool(clay or mode == "clay")}

os.makedirs(out_dir, exist_ok=True)
{loader}

scene = bpy.context.scene
col = bpy.data.collections.get("Studio")
if col is None:
    col = bpy.data.collections.new("Studio")
    scene.collection.children.link(col)

# Measure hero subject bounds (excluding existing studio backdrops)
pts = []
subject_meshes = []
for o in bpy.data.objects:
    if o.type == "MESH" and not any(k in o.name for k in ("Cyclorama", "Backdrop", "Floor")):
        subject_meshes.append(o)
        pts.extend([o.matrix_world @ Vector(b) for b in o.bound_box])

if pts:
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    center = (mn + mx) * 0.5
    span = max((mx - mn).length, 0.35)
else:
    mn = Vector((-0.5, -0.5, 0.0))
    mx = Vector((0.5, 0.5, 1.0))
    center = Vector((0.0, 0.0, 0.5))
    span = 1.4

# Optional Matte Clay + subtle cavity shading override for instant silhouette/normal QA
if clay_mode:
    clay_mat = bpy.data.materials.new("Studio_Clay_LookDev")
    clay_mat.use_nodes = True
    nt = clay_mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.62, 0.59, 0.54, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.52
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.42
        ramp.color_ramp.elements[0].color = (0.34, 0.32, 0.29, 1.0)
        ramp.color_ramp.elements[1].position = 0.58
        ramp.color_ramp.elements[1].color = (0.70, 0.67, 0.62, 1.0)
        nt.links.new(geom.outputs["Pointiness"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    for o in subject_meshes:
        o.data.materials.clear()
        o.data.materials.append(clay_mat)

# Build neutral cyclorama floor if absent
if not any(k in o.name for o in bpy.data.objects for k in ("Cyclorama", "Backdrop", "Floor")):
    bpy.ops.mesh.primitive_plane_add(size=max(6.0, span * 9.0), location=(center.x, center.y, mn.z - 0.002))
    fl = bpy.context.active_object
    fl.name = "Studio_Floor"
    mat_fl = bpy.data.materials.new("Studio_Floor_Mat")
    mat_fl.use_nodes = True
    bsdf = mat_fl.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.74, 0.72, 0.69, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.85
    fl.data.materials.append(mat_fl)

# Ensure 3-point + rim studio lights
if not any(o.type == "LIGHT" for o in bpy.data.objects):
    for nm, loc_off, eng in [
        ("Key_Light", (-1.8, -1.9, 1.8), 220.0 * max(1.0, span * span)),
        ("Fill_Light", (2.1, -1.6, 1.3), 85.0 * max(1.0, span * span)),
        ("Rim_Light", (0.2, 2.2, 1.9), 155.0 * max(1.0, span * span)),
    ]:
        ld = bpy.data.lights.new(nm, type="AREA")
        ld.size = max(0.8, span * 1.1)
        ld.energy = eng
        lo = bpy.data.objects.new(nm, ld)
        lo.location = center + Vector(loc_off) * span
        col.objects.link(lo)
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()

def _make_cam(name, pos, lens=54.0, w=1200, h=1500):
    cd = bpy.data.cameras.new(name + "_Data")
    cd.lens = lens
    cd.sensor_width = 36.0
    cd.clip_start = 0.02
    cd.clip_end = max(50.0, span * 25.0)
    co = bpy.data.objects.new(name, cd)
    co.location = pos
    col.objects.link(co)
    co.rotation_euler = (center - pos).to_track_quat("-Z", "Y").to_euler()
    return co, (w, h)

dist = span * 1.65
cams = {{
    "cam_front": _make_cam("Cam_Front", center + Vector((0.0, -dist, span * 0.06))),
    "cam_back": _make_cam("Cam_Back", center + Vector((0.0, dist, span * 0.06))),
    "cam_left": _make_cam("Cam_Left", center + Vector((-dist, 0.0, span * 0.06))),
    "cam_right": _make_cam("Cam_Right", center + Vector((dist, 0.0, span * 0.06))),
    "cam_34_hero": _make_cam("Cam_34_Hero", center + Vector((-dist * 0.62, -dist * 0.78, span * 0.16))),
}}

# Preserve pre-authored named cameras when present inside .blend
for existing_cam in list(bpy.data.objects):
    if existing_cam.type == "CAMERA" and existing_cam.name.startswith(("Cam_", "CloseUp_")):
        slug = existing_cam.name.lower()
        sz = (1200, 1200) if slug.startswith("closeup") else (1200, 1500)
        cams[slug] = (existing_cam, sz)

# Cycles OPTIX + OpenImageDenoise + AgX
scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
for d in prefs.devices:
    d.use = (d.type == "OPTIX")
scene.cycles.device = "GPU"
scene.cycles.samples = samples
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.015
scene.cycles.use_denoising = True
scene.cycles.denoiser = "OPENIMAGEDENOISE"
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except Exception:
    pass

if scene.world is None:
    world = bpy.data.worlds.new("Studio_World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.55, 0.53, 0.50, 1.0)
        bg.inputs["Strength"].default_value = 0.25

if mode == "final":
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "studio_master.blend"))
    bpy.ops.object.select_all(action="DESELECT")
    for o in subject_meshes:
        o.select_set(True)
    bpy.ops.export_scene.gltf(
        filepath=os.path.join(out_dir, "studio_model.glb"),
        use_selection=bool(subject_meshes),
        export_format="GLB",
        export_apply=True,
    )
    print("GLB_EXPORT_OK", flush=True)

if mode == "turntable":
    frames_dir = os.path.join(out_dir, "turntable_frames")
    os.makedirs(frames_dir, exist_ok=True)
    pivot = bpy.data.objects.new("Studio_Turn_Pivot", None)
    pivot.location = Vector((center.x, center.y, 0.0))
    col.objects.link(pivot)
    cam_t = bpy.data.objects.get("Cam_Turntable") or cams["cam_front"][0]
    cam_t.parent = pivot
    pivot.rotation_euler = (0.0, 0.0, 0.0)
    pivot.keyframe_insert(data_path="rotation_euler", frame=1)
    pivot.rotation_euler = (0.0, 0.0, 2.0 * math.pi)
    pivot.keyframe_insert(data_path="rotation_euler", frame=n_frames + 1)
    if pivot.animation_data and pivot.animation_data.action:
        act = pivot.animation_data.action
        fcs = [act.fcurves] if hasattr(act, "fcurves") else [
            cb.fcurves for lyr in getattr(act, "layers", [])
            for st in getattr(lyr, "strips", [])
            for cb in getattr(st, "channelbags", [])
        ]
        for lst in fcs:
            for fc in lst:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
    scene.camera = cam_t
    scene.render.resolution_x = max(320, int(1080 * res_scale))
    scene.render.resolution_y = max(320, int(1350 * res_scale))
    scene.render.image_settings.file_format = "PNG"
    scene.frame_start = 1
    scene.frame_end = n_frames
    for fr in range(1, n_frames + 1):
        scene.frame_set(fr)
        scene.render.filepath = os.path.join(frames_dir, f"frame_{{fr:04d}}.png")
        bpy.ops.render.render(write_still=True)
        if fr % 12 == 0 or fr == 1 or fr == n_frames:
            print(f"TURNTABLE_FRAME_OK: {{fr}}/{{n_frames}}", flush=True)
    ff = shutil.which("ffmpeg")
    if ff:
        mp4_path = os.path.join(out_dir, "turntable_360.mp4")
        subprocess.run([
            ff, "-y", "-framerate", str(fps),
            "-i", os.path.join(frames_dir, "frame_%04d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "medium", "-movflags", "+faststart",
            mp4_path,
        ], check=True)
        print("TURNTABLE_MP4_OK:", mp4_path, flush=True)
else:
    for name, (co, (rw, rh)) in cams.items():
        if name == "cam_turntable":
            continue
        if only_views and name not in only_views:
            continue
        scene.camera = co
        scene.render.resolution_x = max(240, int(rw * res_scale))
        scene.render.resolution_y = max(240, int(rh * res_scale))
        scene.render.image_settings.file_format = "PNG"
        out_png = os.path.join(out_dir, f"{{name}}.png")
        scene.render.filepath = out_png
        bpy.ops.render.render(write_still=True)
        print("RENDER_OK:", out_png, flush=True)

print("STUDIO_RENDER_DONE", flush=True)
"""


def build_asset_convert_script(
    input_asset: str,
    output_asset: str,
    decimate_ratio: Optional[float] = None,
    center_ground: bool = False,
    recalc_normals: bool = False,
    pack_textures: bool = True,
    apply_modifiers: bool = True,
) -> str:
    """
    Generate a Blender Python conversion/optimization pipeline script for .blend/.glb/.gltf/.obj/.fbx/.stl.
    """
    loader = _blender_open_snippet("src")
    return f"""
import os, json, bpy
from mathutils import Vector

src = {json.dumps(input_asset)}
dst = {json.dumps(output_asset)}
decimate_ratio = {repr(decimate_ratio)}
center_ground = {bool(center_ground)}
recalc_normals = {bool(recalc_normals)}
pack_textures = {bool(pack_textures)}
apply_modifiers = {bool(apply_modifiers)}

{loader.replace('asset', 'src')}
os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
mesh_objs = [o for o in bpy.data.objects if o.type == "MESH" and not any(k in o.name for k in ("Cyclorama", "Backdrop", "Floor"))]

if apply_modifiers:
    bpy.context.view_layer.update()
    for o in mesh_objs:
        if o.modifiers:
            bpy.context.view_layer.objects.active = o
            for m in list(o.modifiers):
                try:
                    bpy.ops.object.modifier_apply(modifier=m.name)
                except Exception:
                    pass

if decimate_ratio is not None and 0.01 <= float(decimate_ratio) < 0.999:
    for o in mesh_objs:
        bpy.context.view_layer.objects.active = o
        mod = o.modifiers.new("AutoDecimate", "DECIMATE")
        mod.ratio = float(decimate_ratio)
        mod.use_collapse_triangulate = True
        try:
            bpy.ops.object.modifier_apply(modifier=mod.name)
        except Exception:
            pass

if recalc_normals:
    for o in mesh_objs:
        bpy.context.view_layer.objects.active = o
        try:
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.mesh.normals_make_consistent(inside=False)
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass

if center_ground and mesh_objs:
    pts = [o.matrix_world @ Vector(b) for o in mesh_objs for b in o.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    shift = Vector((-(mn.x + mx.x) * 0.5, -(mn.y + mx.y) * 0.5, -mn.z))
    for o in mesh_objs:
        if o.parent is None:
            o.location += shift

if pack_textures:
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass

out_ext = os.path.splitext(dst)[1].lower()
if out_ext == ".blend":
    bpy.ops.wm.save_as_mainfile(filepath=dst)
elif out_ext in (".glb", ".gltf"):
    bpy.ops.object.select_all(action="DESELECT")
    for o in mesh_objs:
        o.select_set(True)
    bpy.ops.export_scene.gltf(
        filepath=dst,
        use_selection=bool(mesh_objs),
        export_format="GLB" if out_ext == ".glb" else "GLTF_SEPARATE",
        export_apply=True,
    )
elif out_ext == ".obj":
    bpy.ops.wm.obj_export(filepath=dst)
elif out_ext == ".fbx":
    bpy.ops.export_scene.fbx(filepath=dst, use_selection=False)
elif out_ext == ".stl":
    bpy.ops.wm.stl_export(filepath=dst)
else:
    raise RuntimeError(f"Unsupported output extension: {{out_ext}}")

total_tris = sum(sum(max(1, len(p.vertices) - 2) for p in o.data.polygons) for o in mesh_objs)
print("___3D_CONVERT___" + json.dumps({{"output": dst, "meshes": len(mesh_objs), "triangles": total_tris, "size_bytes": os.path.getsize(dst)}}))
"""


def convert_3d_asset(
    session: SandboxSession,
    input_asset: str,
    output_asset: str,
    decimate_ratio: Optional[float] = None,
    center_ground: bool = False,
    recalc_normals: bool = False,
    pack_textures: bool = True,
) -> Dict[str, Any]:
    """Convert and optimize any local or remote 3D asset cleanly on the cloud Blender pod."""
    session.resolve()
    tm = TransferManager(session)
    local_in = os.path.exists(input_asset)
    local_out_dir = os.path.dirname(os.path.abspath(output_asset))
    want_local_pull = local_in or bool(os.path.splitext(output_asset)[1] and (os.path.sep in output_asset or not output_asset.startswith("/")))

    remote_in = input_asset
    cleanup_in = False
    if local_in:
        remote_in = f"/tmp/_conv_in_{uuid.uuid4().hex[:8]}_{os.path.basename(input_asset)}"
        tm.upload_file(input_asset, remote_in, verify_checksum=False)
        cleanup_in = True

    remote_out = f"/tmp/_conv_out_{uuid.uuid4().hex[:8]}_{os.path.basename(output_asset)}" if want_local_pull else output_asset
    cleanup_out = want_local_pull

    script_src = build_asset_convert_script(
        remote_in,
        remote_out,
        decimate_ratio=decimate_ratio,
        center_ground=center_ground,
        recalc_normals=recalc_normals,
        pack_textures=pack_textures,
    )
    remote_py = session._upload_temp_text_sync(script_src, prefix="_conv3d", suffix=".py")
    blender_bin = resolve_remote_blender_bin(session)

    try:
        out = session.execute_command(f"{shlex.quote(blender_bin)} -b -P {shlex.quote(remote_py)}", timeout=180.0)
        idx = out.find("___3D_CONVERT___")
        if idx == -1:
            raise RuntimeError(f"3D asset conversion failed:\n{out[-1200:]}")
        info = json.loads(out[idx + len("___3D_CONVERT___"):].splitlines()[0].strip())
        if want_local_pull:
            if local_out_dir:
                os.makedirs(local_out_dir, exist_ok=True)
            tm.download_file(remote_out, os.path.abspath(output_asset), verify_checksum=False)
            info["local_output"] = os.path.abspath(output_asset)
        return info
    finally:
        to_rm = [remote_py]
        if cleanup_in:
            to_rm.append(remote_in)
        if cleanup_out:
            to_rm.append(remote_out)
        try:
            session.execute_command("rm -f " + " ".join(shlex.quote(p) for p in to_rm), timeout=15.0)
        except Exception:
            pass


def generate_turntable_script(
    asset_path: str,
    output_mp4: str,
    frames: int = 96,
    samples: int = 56,
    width: int = 1080,
    height: int = 1350,
    fps: int = 24,
    crf: int = 16,
    engine: str = "OPTIX",
) -> str:
    """
    Generate a standalone headless Blender script to render a 360-degree linear orbital turntable
    of any .blend/.glb/.obj/.fbx asset on OPTIX GPUs and encode MP4 via FFmpeg.
    """
    loader = _blender_open_snippet("asset")
    return f"""
import os, math, subprocess, bpy
from mathutils import Vector

asset = {json.dumps(asset_path)}
out_mp4 = {json.dumps(output_mp4)}
out_dir = os.path.dirname(os.path.abspath(out_mp4))
frames_dir = os.path.join(out_dir, "_turntable_frames")
os.makedirs(frames_dir, exist_ok=True)

{loader}

scene = bpy.context.scene
col = bpy.data.collections.get("Studio") or scene.collection

cam_turn = bpy.data.objects.get("Cam_Turntable")
if cam_turn is None:
    pts = []
    for o in bpy.data.objects:
        if o.type == "MESH" and not any(k in o.name for k in ("Cyclorama", "Backdrop", "Floor")):
            pts.extend([o.matrix_world @ Vector(b) for b in o.bound_box])
    if pts:
        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        center = (mn + mx) * 0.5
        span = max((mx - mn).length, 0.5)
    else:
        center = Vector((0.0, 0.0, 0.5))
        span = 1.2

    if not any(o.type == "LIGHT" for o in bpy.data.objects):
        for nm, loc, eng in [("Key", (-2.2, -2.2, 2.4), 220.0), ("Fill", (2.4, -1.8, 1.8), 85.0), ("Rim", (0.0, 2.5, 2.3), 160.0)]:
            ld = bpy.data.lights.new(nm + "_Turn", type="AREA")
            ld.size = 1.6
            ld.energy = eng
            lo = bpy.data.objects.new(nm + "_Turn", ld)
            lo.location = center + Vector(loc) * max(1.0, span * 0.7)
            col.objects.link(lo)
            lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()

    pivot = bpy.data.objects.new("Studio3D_Turntable_Pivot", None)
    pivot.location = Vector((center.x, center.y, 0.0))
    col.objects.link(pivot)

    cd = bpy.data.cameras.new("Cam_Turntable_Data")
    cd.lens = 54.0
    cd.clip_start = 0.02
    cd.clip_end = 100.0
    cam_turn = bpy.data.objects.new("Cam_Turntable", cd)
    dist = span * 1.45
    cam_turn.location = Vector((center.x, center.y - dist, center.z + span * 0.08))
    col.objects.link(cam_turn)
    cam_turn.rotation_euler = (center - cam_turn.location).to_track_quat("-Z", "Y").to_euler()
    cam_turn.parent = pivot

    pivot.rotation_euler = (0.0, 0.0, 0.0)
    pivot.keyframe_insert(data_path="rotation_euler", frame=1)
    pivot.rotation_euler = (0.0, 0.0, 2.0 * math.pi)
    pivot.keyframe_insert(data_path="rotation_euler", frame={frames} + 1)

    if pivot.animation_data and pivot.animation_data.action:
        act = pivot.animation_data.action
        fc_lists = [act.fcurves] if hasattr(act, "fcurves") else [
            cb.fcurves
            for lyr in getattr(act, "layers", [])
            for st in getattr(lyr, "strips", [])
            for cb in getattr(st, "channelbags", [])
        ]
        for fcs in fc_lists:
            for fc in fcs:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

scene.camera = cam_turn
scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = {json.dumps(engine)}
prefs.get_devices()
for d in prefs.devices:
    d.use = (d.type == {json.dumps(engine)})
scene.cycles.device = "GPU"
scene.cycles.samples = {int(samples)}
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.015
scene.cycles.use_denoising = True
scene.cycles.denoiser = "OPENIMAGEDENOISE"
scene.render.resolution_x = {int(width)}
scene.render.resolution_y = {int(height)}
scene.render.image_settings.file_format = "PNG"
scene.frame_start = 1
scene.frame_end = {int(frames)}

for fr in range(1, {int(frames)} + 1):
    scene.frame_set(fr)
    scene.render.filepath = os.path.join(frames_dir, f"frame_{{fr:04d}}.png")
    bpy.ops.render.render(write_still=True)
    if fr % 12 == 0 or fr == 1 or fr == {int(frames)}:
        print(f"TURNTABLE_FRAME_OK: {{fr}}/{int(frames)}", flush=True)

subprocess.run([
    "ffmpeg", "-y", "-framerate", "{int(fps)}",
    "-i", os.path.join(frames_dir, "frame_%04d.png"),
    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "{int(crf)}", "-preset", "medium", "-movflags", "+faststart",
    out_mp4
], check=True)
print("___TURNTABLE_MP4_OK___:" + out_mp4, flush=True)
"""


def _load_font(size: int, bold: bool = False):
    """Load clean sans-serif TrueType font across Windows, Linux, and Termux."""
    from PIL import ImageFont
    cands = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold else
        ["arial.ttf", "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for c in cands:
        try:
            return ImageFont.truetype(c, size)
        except Exception:
            pass
    return ImageFont.load_default()


def compose_showcase_sheet(
    renders_dir: str,
    out_path: str,
    title: str = "3D STUDIO DESIGN SHEET",
    subtitle: str = "CYCLES OPTIX  |  NVIDIA BLACKWELL GPU",
    reference_image: Optional[str] = None,
) -> str:
    """
    Composite multi-angle PNG/JPG renders into a clean 2400px studio contact showcase sheet.
    Top row frames primary/orthographic angles (optionally anchored by --reference);
    bottom row frames macro close-ups.
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError as e:
        raise ValidationError(
            "Pillow is required locally to compose showcase sheets.",
            hint="Install Pillow via: pip install pillow",
        ) from e

    rdir = Path(renders_dir)
    if not rdir.is_dir():
        raise ValidationError(f"Renders directory does not exist: {renders_dir}")

    imgs = sorted([p for p in rdir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg") and "sheet" not in p.name.lower()])
    if not imgs:
        raise ValidationError(f"No render images found in {renders_dir}")

    top_row = [p for p in imgs if "closeup" not in p.stem.lower() and "macro" not in p.stem.lower()]
    bot_row = [p for p in imgs if p not in top_row]
    if not top_row:
        mid = max(1, len(imgs) // 2)
        top_row, bot_row = imgs[:mid], imgs[mid:]

    tagged_top: List[Tuple[Path, str]] = []
    if reference_image and os.path.isfile(reference_image):
        tagged_top.append((Path(reference_image), "REFERENCE"))
    tagged_top.extend((p, p.stem.replace("_", " ").upper()) for p in top_row)
    tagged_bot: List[Tuple[Path, str]] = [(p, p.stem.replace("_", " ").upper()) for p in bot_row]

    W = 2400
    pad = 24
    header_h = 110
    bg = (232, 230, 226)
    canvas_rows: List[Tuple[List[Tuple[Path, str]], int]] = []
    if tagged_top:
        canvas_rows.append((tagged_top, 700))
    if tagged_bot:
        canvas_rows.append((tagged_bot, 480))

    total_h = header_h + pad + sum(rh + 54 + pad for _, rh in canvas_rows)
    sheet = Image.new("RGB", (W, total_h), bg)
    draw = ImageDraw.Draw(sheet)

    f_title = _load_font(36, bold=True)
    f_sub = _load_font(20, bold=False)
    f_lbl = _load_font(18, bold=True)

    draw.text((pad, 26), title, fill=(32, 28, 25), font=f_title)
    draw.text((pad, 74), subtitle, fill=(102, 96, 90), font=f_sub)
    draw.line([(pad, header_h - 6), (W - pad, header_h - 6)], fill=(196, 191, 184), width=2)

    y_cur = header_h + pad
    for row_items, target_h in canvas_rows:
        n = len(row_items)
        cell_w = (W - pad * (n + 1)) // max(1, n)
        x_cur = pad
        for p, label in row_items:
            with Image.open(p) as im:
                im_rgb = im.convert("RGB")
                scale = min(cell_w / im_rgb.width, target_h / im_rgb.height)
                nw, nh = max(1, int(im_rgb.width * scale)), max(1, int(im_rgb.height * scale))
                resized = im_rgb.resize((nw, nh), Image.Resampling.LANCZOS)
            ox = x_cur + (cell_w - nw) // 2
            oy = y_cur + (target_h - nh) // 2
            sheet.paste(resized, (ox, oy))
            if label == "REFERENCE":
                draw.rectangle([(ox - 2, oy - 2), (ox + nw + 1, oy + nh + 1)], outline=(140, 88, 42), width=3)
            draw.text((x_cur + 8, y_cur + target_h + 12), label, fill=(52, 48, 44), font=f_lbl)
            x_cur += cell_w + pad
        y_cur += target_h + 54 + pad

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out), quality=95)
    return str(out)


def init_3d_project(target_dir: str, project_name: Optional[str] = None) -> Dict[str, Any]:
    """
    Scaffold a production-ready Blender 5.0 OPTIX studio project pre-wired to
    MOLAB_3D_* environment variables, AgX color management, 3-point + rim lighting,
    multi-angle + turntable cameras, and GLB/blend export.
    """
    tdir = Path(target_dir).resolve()
    tdir.mkdir(parents=True, exist_ok=True)
    name = project_name or tdir.name

    build_py = '''"""
Modular Blender 5.0 OPTIX 3D Studio Template (Auto-wired for `molab 3d render`).
Supports MOLAB_3D_MODE = preflight | clay | draft | final | turntable.
"""

import math
import os
import shutil
import subprocess
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def build_hero_subject(col):
    """Replace this sample beveled precision assembly with your custom geometry."""
    mat = bpy.data.materials.new("Brushed_Alloy")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.38, 0.41, 0.46, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.85
        bsdf.inputs["Roughness"].default_value = 0.28

    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.22, depth=0.68, location=(0.0, 0.0, 0.34))
    obj = bpy.context.active_object
    obj.name = "Hero_Core"
    bev = obj.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.015
    bev.segments = 3
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    return [obj]


def preflight_validate(objs):
    bpy.context.view_layer.update()
    spikes = []
    for o in objs:
        dims = [round(float(d), 4) for d in o.dimensions]
        if max(dims) > 2.5:
            spikes.append((o.name, dims))
    print("PREFLIGHT_OK:", {"objects": len(objs), "spikes": spikes}, flush=True)


def setup_studio(objs):
    scene = bpy.context.scene
    col = scene.collection
    pts = [o.matrix_world @ Vector(b) for o in objs for b in o.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    center = (mn + mx) * 0.5
    span = max((mx - mn).length, 0.4)

    bpy.ops.mesh.primitive_plane_add(size=8.0, location=(0.0, 0.0, mn.z - 0.002))
    floor = bpy.context.active_object
    floor.name = "Studio_Cyclorama_Floor"

    for nm, loc_off, energy in [
        ("Key", (-1.8, -1.9, 1.8), 240.0),
        ("Fill", (2.1, -1.6, 1.3), 90.0),
        ("Rim", (0.2, 2.2, 1.9), 170.0),
    ]:
        ld = bpy.data.lights.new(nm, type="AREA")
        ld.size = max(0.8, span * 1.1)
        ld.energy = energy
        lo = bpy.data.objects.new(nm, ld)
        lo.location = center + Vector(loc_off) * span
        col.objects.link(lo)
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()

    def add_cam(name, pos):
        cd = bpy.data.cameras.new(name + "_Data")
        cd.lens = 54.0
        co = bpy.data.objects.new(name, cd)
        co.location = pos
        col.objects.link(co)
        co.rotation_euler = (center - pos).to_track_quat("-Z", "Y").to_euler()
        return co

    d = span * 1.65
    cams = {
        "cam_front": add_cam("Cam_Front", center + Vector((0.0, -d, 0.05 * span))),
        "cam_back": add_cam("Cam_Back", center + Vector((0.0, d, 0.05 * span))),
        "cam_left": add_cam("Cam_Left", center + Vector((-d, 0.0, 0.05 * span))),
        "cam_right": add_cam("Cam_Right", center + Vector((d, 0.0, 0.05 * span))),
        "cam_34_hero": add_cam("Cam_34_Hero", center + Vector((-0.62 * d, -0.78 * d, 0.16 * span))),
    }
    return center, cams


def main():
    mode = os.environ.get("MOLAB_3D_MODE", "draft")
    samples = int(os.environ.get("MOLAB_3D_SAMPLES", "32" if mode in ("draft", "clay") else "128"))
    res_scale = float(os.environ.get("MOLAB_3D_RES_SCALE", "0.65" if mode in ("draft", "clay") else "1.0"))
    only_views = [v.strip().lower() for v in os.environ.get("MOLAB_3D_VIEWS", "").split(",") if v.strip()]
    out_dir = os.environ.get("MOLAB_3D_OUT_DIR", "/workspace/out")
    n_frames = int(os.environ.get("MOLAB_3D_FRAMES", "96"))
    os.makedirs(out_dir, exist_ok=True)

    clear_scene()
    scene = bpy.context.scene
    objs = build_hero_subject(scene.collection)
    preflight_validate(objs)
    if mode == "preflight":
        return

    center, cams = setup_studio(objs)
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for dev in prefs.devices:
        dev.use = (dev.type == "OPTIX")
    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.view_settings.view_transform = "AgX"

    if mode == "final":
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "scene_master.blend"))
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.ops.export_scene.gltf(
            filepath=os.path.join(out_dir, "model.glb"),
            use_selection=True,
            export_format="GLB",
            export_apply=True,
        )

    if mode == "turntable":
        fdir = os.path.join(out_dir, "turntable_frames")
        os.makedirs(fdir, exist_ok=True)
        piv = bpy.data.objects.new("TurnPivot", None)
        piv.location = Vector((center.x, center.y, 0.0))
        scene.collection.objects.link(piv)
        cams["cam_front"].parent = piv
        piv.rotation_euler = (0.0, 0.0, 0.0)
        piv.keyframe_insert(data_path="rotation_euler", frame=1)
        piv.rotation_euler = (0.0, 0.0, 2.0 * math.pi)
        piv.keyframe_insert(data_path="rotation_euler", frame=n_frames + 1)
        scene.camera = cams["cam_front"]
        scene.render.resolution_x = int(1080 * res_scale)
        scene.render.resolution_y = int(1350 * res_scale)
        for fr in range(1, n_frames + 1):
            scene.frame_set(fr)
            scene.render.filepath = os.path.join(fdir, f"frame_{fr:04d}.png")
            bpy.ops.render.render(write_still=True)
        ff = shutil.which("ffmpeg")
        if ff:
            subprocess.run([
                ff, "-y", "-framerate", "24", "-i", os.path.join(fdir, "frame_%04d.png"),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                os.path.join(out_dir, "turntable_360.mp4"),
            ], check=True)
    else:
        for nm, co in cams.items():
            if only_views and nm not in only_views:
                continue
            scene.camera = co
            scene.render.resolution_x = int(1200 * res_scale)
            scene.render.resolution_y = int(1500 * res_scale)
            scene.render.filepath = os.path.join(out_dir, f"{nm}.png")
            bpy.ops.render.render(write_still=True)
            print("RENDER_OK:", nm, flush=True)


if __name__ == "__main__":
    main()
'''
    (tdir / "build_scene.py").write_text(build_py, encoding="utf-8")
    readme = (
        f"# {name} — MoLab 3D Studio Project\n\n"
        "Run cleanly on your 96GB Blackwell pod:\n\n"
        "```bash\n"
        f"molab 3d render -p {tdir} -e build_scene.py --mode draft -o ./renders_draft --sheet\n"
        f"molab 3d render -p {tdir} -e build_scene.py --mode final -o ./renders_final --sheet\n"
        f"molab 3d render -p {tdir} -e build_scene.py --mode turntable -o ./renders_final\n"
        "```\n"
    )
    (tdir / "README.md").write_text(readme, encoding="utf-8")
    return {"project_dir": str(tdir), "files": ["build_scene.py", "README.md"]}


def inspect_video_telemetry(video_path: str, session: Optional[SandboxSession] = None) -> Dict[str, Any]:
    """Return exact stream codec, dimensions, FPS, frame count, and duration via ffprobe (local or remote)."""
    cmd_args = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height,r_frame_rate,nb_frames,duration",
        "-show_entries", "format=size,duration",
        "-of", "json",
    ]
    if os.path.isfile(video_path) and shutil.which("ffprobe"):
        raw = subprocess.check_output(cmd_args + [os.path.abspath(video_path)], text=True, timeout=20)
        return json.loads(raw)

    if session is None:
        raise ValidationError("Local ffprobe/file unavailable and no pod ID supplied.")
    session.resolve()
    quoted = " ".join(shlex.quote(a) for a in cmd_args) + f" {shlex.quote(video_path)}"
    out = session.execute_command(quoted, timeout=25.0)
    return json.loads(out)


def encode_video_or_gif(
    input_pattern: str,
    output_path: str,
    fps: int = 24,
    crf: int = 16,
    gif: bool = False,
    width: Optional[int] = None,
    session: Optional[SandboxSession] = None,
) -> Dict[str, Any]:
    """Encode a frame sequence or video into lossless-grade H.264 MP4 or 2-pass palette GIF (local or remote)."""
    scale_f = f"scale={int(width)}:-1:flags=lanczos," if width else ""
    if gif or output_path.lower().endswith(".gif"):
        vf = f"fps={int(fps)},{scale_f}split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer"
        args = ["ffmpeg", "-y"]
        if "%" in input_pattern:
            args += ["-framerate", str(int(fps))]
        args += ["-i", input_pattern, "-vf", vf, output_path]
    else:
        args = ["ffmpeg", "-y"]
        if "%" in input_pattern:
            args += ["-framerate", str(int(fps))]
        if width:
            args += ["-vf", f"scale={int(width)}:-2"]
        args += [
            "-i", input_pattern,
            "-c:v", "libx264", "-preset", "medium", "-crf", str(int(crf)),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_path,
        ]

    if session is None:
        if not shutil.which("ffmpeg"):
            raise ValidationError("Local ffmpeg not found on PATH. Supply a running pod ID to encode remotely.")
        subprocess.run(args, check=True)
        return {"output": os.path.abspath(output_path), "size_bytes": os.path.getsize(output_path), "remote": False}

    session.resolve()
    cmd_str = " ".join(shlex.quote(a) for a in args)
    session.execute_command(cmd_str, timeout=300.0)
    sz = session.execute_command(f"stat -c '%s' {shlex.quote(output_path)} 2>/dev/null || echo 0", timeout=10.0).strip()
    return {"output": output_path, "size_bytes": int(sz) if sz.isdigit() else 0, "remote": True}


class Studio3DManager:
    """High-level cloud Blender OPTIX job coordinator for MoLab pods."""

    def __init__(self, session: SandboxSession, job_manager: Optional[JobManager] = None):
        self.session = session
        self.transfer = TransferManager(session)
        self.job_manager = job_manager or JobManager()

    def _pull_render_outputs(
        self,
        target_remote: str,
        out_local_dir: str,
        only_extensions: Tuple[str, ...] = (".png", ".jpg", ".jpeg", ".glb", ".blend", ".mp4", ".gif"),
    ) -> List[Dict[str, Any]]:
        """Download rendered outputs while excluding frame bursts and bypassing remote SHA-256 hashing."""
        try:
            manifest = self.transfer.build_remote_manifest(
                target_remote,
                exclude=["turntable_frames/*", "_turntable_frames/*"],
                hash_files=False,
            )
        except TypeError:
            manifest = self.transfer.build_remote_manifest(target_remote)

        os.makedirs(out_local_dir, exist_ok=True)
        pulled: List[Dict[str, Any]] = []
        for rel_p in sorted(manifest.keys()):
            if "turntable_frames" in rel_p:
                continue
            if rel_p.lower().endswith(only_extensions):
                r_file = f"{target_remote}/{rel_p}".replace("\\", "/")
                l_file = os.path.join(out_local_dir, os.path.basename(rel_p))
                pulled.append(self.transfer.download_file(r_file, l_file, verify_checksum=False))
        return pulled

    def run_project(
        self,
        local_dir: str,
        remote_dir: str,
        entry_script: str,
        mode: str = "draft",
        samples: Optional[int] = None,
        res_scale: Optional[float] = None,
        views: Optional[str] = None,
        frames: Optional[int] = None,
        fps: Optional[int] = None,
        extra_env: Optional[Dict[str, str]] = None,
        out_remote_dir: Optional[str] = None,
        out_local_dir: Optional[str] = None,
        auto_sheet: bool = False,
        reference_image: Optional[str] = None,
        wait: bool = True,
        poll_interval: float = 2.5,
        timeout: Optional[float] = 900.0,
        on_log: Optional[Callable[[str], None]] = None,
        on_stage: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Delta-sync a modular 3D project to pod, execute detached Blender OPTIX job, tail HTTP logs, and pull renders."""
        self.session.resolve()
        if on_stage:
            on_stage(f"[1/3] Delta-syncing {local_dir} -> {remote_dir}...")
        sync_summary = self.transfer.sync_dir(
            local_dir,
            remote_dir,
            exclude=STUDIO_SYNC_EXCLUDES,
        )
        if on_stage:
            on_stage(f"[sync] Uploaded {sync_summary['to_upload_count']} file(s) ({sync_summary['unchanged_count']} unchanged)")

        eff_samples = samples or (28 if mode in ("draft", "clay") else (56 if mode == "turntable" else 160))
        eff_scale = res_scale or (0.55 if mode in ("draft", "clay") else 1.0)
        eff_out_remote = out_remote_dir or f"{remote_dir}/renders_{mode}"
        eff_frames = frames or 96
        eff_fps = fps or 24

        # Set standard MOLAB_3D_* vars alongside PONCHO_* legacy compatibility
        env: Dict[str, str] = {
            "MOLAB_3D_MODE": mode,
            "MOLAB_3D_SAMPLES": str(eff_samples),
            "MOLAB_3D_RES_SCALE": str(eff_scale),
            "MOLAB_3D_OUT_DIR": eff_out_remote,
            "MOLAB_3D_FRAMES": str(eff_frames),
            "MOLAB_3D_FPS": str(eff_fps),
            "PONCHO_OUT_DIR": eff_out_remote,
            "PONCHO_FRAMES": str(eff_frames),
            "PONCHO_FPS": str(eff_fps),
        }
        if mode == "preflight":
            env["MOLAB_3D_PREFLIGHT"] = "1"
            env["PONCHO_PREFLIGHT_ONLY"] = "1"
        elif mode in ("draft", "clay"):
            env["PONCHO_DRAFT"] = "1"
            env["PONCHO_SAMPLES"] = str(eff_samples)
            env["PONCHO_RES_SCALE"] = str(eff_scale)
        elif mode == "final":
            env["PONCHO_DRAFT"] = "0"
            env["PONCHO_SAMPLES"] = str(eff_samples)
            env["PONCHO_RES_SCALE"] = str(eff_scale)
            env["PONCHO_EXPORT_GLB"] = "1"
        elif mode == "turntable":
            env["PONCHO_DRAFT"] = "0"
            env["PONCHO_TURNTABLE"] = "1"
            env["PONCHO_ANIM_SAMPLES"] = str(eff_samples)
            env["PONCHO_RES_SCALE"] = str(eff_scale)

        if views:
            env["MOLAB_3D_VIEWS"] = views
            env["PONCHO_VIEWS"] = views
        if extra_env:
            env.update(extra_env)

        blender_bin = resolve_remote_blender_bin(self.session)
        cmd = f"{shlex.quote(blender_bin)} -b -P {shlex.quote(entry_script)}"
        job = self.job_manager.submit_job(
            notebook_id=self.session.notebook_id,
            command=cmd,
            name=f"3d-{mode}-{Path(local_dir).name}",
            workload_type=f"blender-{mode}",
            workdir=remote_dir,
            env=env,
        )
        if on_stage:
            on_stage(f"[2/3] Submitted {job['id']} (PID {job['remote_pid']}) — streaming HTTP logs...")

        if not wait:
            return {"sync": sync_summary, "job": job, "pulled": []}

        final_job = self.job_manager.wait_job(
            job["id"],
            poll_interval=poll_interval,
            timeout=timeout,
            follow_logs=True,
            on_log=on_log,
        )

        pulled: List[Dict[str, Any]] = []
        sheet_path: Optional[str] = None
        if out_local_dir and final_job.get("status") == "COMPLETED":
            if on_stage:
                on_stage(f"[3/3] Pulling renders from {eff_out_remote} -> {out_local_dir}...")
            pulled = self._pull_render_outputs(eff_out_remote, out_local_dir)
            if auto_sheet and mode != "turntable":
                sheet_out = os.path.join(out_local_dir, "studio_design_sheet.jpg")
                try:
                    sheet_path = compose_showcase_sheet(
                        out_local_dir,
                        sheet_out,
                        title=f"{Path(local_dir).name.upper()} — 3D STUDIO SHEET",
                        subtitle=f"MODE: {mode.upper()}  |  {eff_samples} CYCLES OPTIX SAMPLES  |  BLACKWELL 96GB",
                        reference_image=reference_image,
                    )
                except Exception:
                    sheet_path = None

        return {"sync": sync_summary, "job": final_job, "pulled": pulled, "sheet": sheet_path}

    def run_asset(
        self,
        asset_path: str,
        mode: str = "draft",
        samples: Optional[int] = None,
        res_scale: Optional[float] = None,
        views: Optional[str] = None,
        frames: int = 96,
        fps: int = 24,
        out_remote_dir: Optional[str] = None,
        out_local_dir: Optional[str] = None,
        auto_sheet: bool = False,
        reference_image: Optional[str] = None,
        wait: bool = True,
        poll_interval: float = 2.5,
        timeout: Optional[float] = 900.0,
        on_log: Optional[Callable[[str], None]] = None,
        on_stage: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Auto-shoot any raw .blend/.glb/.obj/.fbx/.stl asset in a calibrated OPTIX or Clay studio."""
        self.session.resolve()
        is_local = os.path.exists(asset_path)
        remote_dir = f"/workspace/_studio_{Path(asset_path).stem}"
        remote_asset = f"{remote_dir}/{os.path.basename(asset_path)}" if is_local else asset_path
        if is_local:
            if on_stage:
                on_stage(f"[1/3] Uploading 3D asset {asset_path} -> {remote_asset}...")
            self.transfer.upload_file(asset_path, remote_asset, verify_checksum=False)

        eff_samples = samples or (24 if mode in ("draft", "clay") else (56 if mode == "turntable" else 128))
        eff_scale = res_scale or (0.65 if mode in ("draft", "clay") else 1.0)
        eff_out_remote = out_remote_dir or f"{remote_dir}/renders_{mode}"
        script_src = build_studio_render_script(
            asset_path=remote_asset,
            out_dir=eff_out_remote,
            mode=mode,
            samples=eff_samples,
            res_scale=eff_scale,
            views=views,
            frames=frames,
            fps=fps,
            clay=(mode == "clay"),
        )
        remote_py = self.session._upload_temp_text_sync(script_src, prefix="_studio_render", suffix=".py")
        blender_bin = resolve_remote_blender_bin(self.session)
        job = self.job_manager.submit_job(
            notebook_id=self.session.notebook_id,
            command=f"{shlex.quote(blender_bin)} -b -P {shlex.quote(remote_py)} && rm -f {shlex.quote(remote_py)}",
            name=f"asset-{mode}-{Path(asset_path).stem}",
            workload_type=f"blender-{mode}",
            workdir=remote_dir,
        )
        if on_stage:
            on_stage(f"[2/3] Submitted {job['id']} (PID {job['remote_pid']}) — streaming HTTP logs...")
        if not wait:
            return {"job": job, "pulled": []}

        final_job = self.job_manager.wait_job(
            job["id"], poll_interval=poll_interval, timeout=timeout, follow_logs=True, on_log=on_log
        )
        pulled: List[Dict[str, Any]] = []
        sheet_path: Optional[str] = None
        if out_local_dir and final_job.get("status") == "COMPLETED":
            if on_stage:
                on_stage(f"[3/3] Pulling renders -> {out_local_dir}...")
            pulled = self._pull_render_outputs(eff_out_remote, out_local_dir)
            if auto_sheet and mode != "turntable":
                try:
                    sheet_path = compose_showcase_sheet(
                        out_local_dir,
                        os.path.join(out_local_dir, "studio_design_sheet.jpg"),
                        title=f"{Path(asset_path).stem.upper()} — AUTO STUDIO SHEET",
                        subtitle=f"MODE: {mode.upper()}  |  {eff_samples} CYCLES OPTIX SAMPLES",
                        reference_image=reference_image,
                    )
                except Exception:
                    sheet_path = None
        return {"job": final_job, "pulled": pulled, "sheet": sheet_path}
