"""
3D Studio, Blender OPTIX, Asset Integrity Audit, Conversion, Video & Turntable CLI (`molab 3d ...`).
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

import click
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from molab_cli.client import MoLabClient
from molab_cli.exceptions import ValidationError
from molab_cli.jobs import JobManager
from molab_cli.sandbox import SandboxSession, resolve_target_notebook
from molab_cli.studio3d import (
    DEFAULT_BLENDER_VERSION,
    Studio3DManager,
    compose_showcase_sheet,
    convert_3d_asset,
    encode_video_or_gif,
    generate_turntable_script,
    init_3d_project,
    inspect_3d_asset,
    inspect_video_telemetry,
    probe_3d_environment,
    resolve_remote_blender_bin,
    setup_blender_runtime,
)
from molab_cli.theme import handle_cli_error

console = Console()


def _emit_stream(chunk: str) -> None:
    """Write live remote log output immediately without 80-column wrapping or pipe buffering."""
    sys.stdout.write(chunk)
    sys.stdout.flush()


def _emit_stage(msg: str) -> None:
    """Print flushed phase milestone line."""
    sys.stdout.write(msg.rstrip("\n") + "\n")
    sys.stdout.flush()


@click.group("3d")
def studio3d_group():
    """Headless Blackwell 3D Studio: Blender OPTIX setup, inspect, clay/final renders, convert & video."""
    pass


@studio3d_group.command("init")
@click.argument("directory", default=".")
@click.option("--name", default=None, help="Project title")
def cmd_3d_init(directory: str, name: Optional[str]):
    """Scaffold a production Blender 5.0 OPTIX project wired to `molab 3d render`."""
    try:
        res = init_3d_project(directory, project_name=name)
        console.print(Panel(
            f"[bold green]✔ Initialized MoLab 3D Studio project![/bold green]\n"
            f"• Directory: [bold cyan]{res['project_dir']}[/bold cyan]\n"
            f"• Files:     {', '.join(res['files'])}\n\n"
            f"Run fast clay check: [bold]molab 3d render -p {directory} -e build_scene.py --mode clay -o ./renders[/bold]\n"
            f"Run 128-spp final:   [bold]molab 3d render -p {directory} -e build_scene.py --mode final -o ./renders --sheet[/bold]",
            title="3D Studio Template Ready",
            border_style="green",
        ))
    except Exception as e:
        handle_cli_error(e, title="3D Project Init Failed")


@studio3d_group.command("doctor")
@click.argument("notebook_id", required=False)
@click.option("-j", "--json", "as_json", is_flag=True, help="Output 3D runtime telemetry as JSON")
def cmd_3d_doctor(notebook_id: Optional[str], as_json: bool):
    """Audit remote pod GPU/VRAM/disk, Blender OPTIX devices, PTX cache, and FFmpeg."""
    client = MoLabClient()
    try:
        target_nb = resolve_target_notebook(client, notebook_id, require_running=True)
    except Exception as e:
        handle_cli_error(e, title="3D Doctor Target Failed", as_json=as_json)
        return

    session = SandboxSession(target_nb, client=client)
    try:
        report = probe_3d_environment(session)
    except Exception as e:
        handle_cli_error(e, title="3D Probe Failed", as_json=as_json)
        return

    if as_json:
        print(json.dumps(report, indent=2))
        return

    table = Table(title=f"[bold cyan]MoLab 3D Studio Doctor ({target_nb})[/bold cyan]", box=box.ROUNDED)
    table.add_column("Component", style="cyan")
    table.add_column("Status", style="white")
    drv = f" (Driver {report.get('driver_version')})" if report.get("driver_version") else ""
    table.add_row("GPU / VRAM", f"{report.get('gpu') or 'None'} ({report.get('vram_gb') or '?'} GB){drv}")
    table.add_row("Workspace Free Disk", f"{report.get('disk_free_gb') or '?'} GB")
    table.add_row("Blender Binary", f"{report.get('blender_bin') or '[red]Not installed[/red]'} ({report.get('blender_version') or '-'})")
    table.add_row("OPTIX Devices", ", ".join(d[0] for d in report.get("optix_devices", [])) or "[yellow]None[/yellow]")
    table.add_row("CUDA Devices", ", ".join(d[0] for d in report.get("cuda_devices", [])) or "[yellow]None[/yellow]")
    table.add_row("OPTIX Kernel Cache", "[green]Warmed[/green]" if report.get("cache_warmed") else "[yellow]Cold[/yellow]")
    table.add_row("FFmpeg / FFprobe", f"{report.get('ffmpeg') or '[red]Missing[/red]'} | {report.get('ffprobe') or 'Missing'}")
    ready = "[bold green]READY[/bold green]" if report.get("ready") else "[bold yellow]SETUP NEEDED (run: molab 3d setup)[/bold yellow]"
    table.add_row("3D Render Readiness", ready)
    console.print(table)


@studio3d_group.command("setup")
@click.argument("notebook_id", required=False)
@click.option("--blender-version", default=DEFAULT_BLENDER_VERSION, help="Blender version to install (default: 5.0.1)")
@click.option("--no-ffmpeg", is_flag=True, help="Skip FFmpeg installation")
@click.option("--no-warmup", is_flag=True, help="Skip 1-sample OPTIX kernel warmup")
@click.option("-j", "--json", "as_json", is_flag=True, help="Output result as JSON")
def cmd_3d_setup(notebook_id: Optional[str], blender_version: str, no_ffmpeg: bool, no_warmup: bool, as_json: bool):
    """Install headless Blender OPTIX, X11/GL libs & FFmpeg cleanly on the cloud pod."""
    client = MoLabClient()
    try:
        target_nb = resolve_target_notebook(client, notebook_id, require_running=True)
    except Exception as e:
        handle_cli_error(e, title="3D Setup Target Failed", as_json=as_json)
        return

    session = SandboxSession(target_nb, client=client)
    try:
        if as_json:
            rep = setup_blender_runtime(session, blender_version=blender_version, install_ffmpeg=not no_ffmpeg, warm_optix=not no_warmup)
            print(json.dumps(rep, indent=2))
            return
        with console.status(f"[bold cyan]Provisioning Blender {blender_version} OPTIX + FFmpeg on {target_nb}...[/bold cyan]"):
            rep = setup_blender_runtime(session, blender_version=blender_version, install_ffmpeg=not no_ffmpeg, warm_optix=not no_warmup)
        console.print(Panel(
            f"[bold green]✔ 3D Studio Runtime Provisioned![/bold green]\n"
            f"• Blender: [bold white]{rep.get('blender_version')}[/bold white] ({rep.get('blender_bin')})\n"
            f"• OPTIX:   [bold #76b900]{', '.join(d[0] for d in rep.get('optix_devices', [])) or 'N/A'}[/bold #76b900]\n"
            f"• FFmpeg:  {rep.get('ffmpeg')}\n"
            f"• Cache:   {'Warmed' if rep.get('cache_warmed') else 'Ready'}",
            title="Blackwell 3D Studio Ready",
            border_style="green",
        ))
    except Exception as e:
        handle_cli_error(e, title="3D Setup Failed", as_json=as_json)


@studio3d_group.command("inspect")
@click.argument("arg1", metavar="[NOTEBOOK_ID|ASSET_PATH]")
@click.argument("arg2", required=False, metavar="[ASSET_PATH]")
@click.option("--spike-threshold", default=1.8, type=float, help="Flag any mesh dimension larger than this many meters")
@click.option("-j", "--json", "as_json", is_flag=True, help="Output structured audit JSON")
def cmd_3d_inspect(arg1: str, arg2: Optional[str], spike_threshold: float, as_json: bool):
    """Inspect .blend/.glb/.obj/.fbx/.stl geometry, topology, UVs, Solidify spikes & textures."""
    client = MoLabClient()
    session: Optional[SandboxSession] = None
    if arg2 is not None:
        try:
            nb_id = resolve_target_notebook(client, arg1, require_running=True)
            session = SandboxSession(nb_id, client=client)
        except Exception as e:
            handle_cli_error(e, title="3D Inspect Target Failed", as_json=as_json)
            return
        asset = arg2
    else:
        asset = arg1
        if not os.path.exists(asset) or not os.path.isfile(asset):
            try:
                nb_id = resolve_target_notebook(client, None, require_running=True)
                session = SandboxSession(nb_id, client=client)
            except Exception as e:
                handle_cli_error(e, title="3D Inspect Target Failed", as_json=as_json)
                return
        else:
            try:
                nb_id = resolve_target_notebook(client, None, require_running=True)
                session = SandboxSession(nb_id, client=client)
            except Exception:
                session = None

    try:
        audit = inspect_3d_asset(asset, session=session, spike_threshold=spike_threshold)
    except Exception as e:
        handle_cli_error(e, title="3D Asset Audit Failed", as_json=as_json)
        return

    if as_json:
        print(json.dumps(audit, indent=2))
        return

    topo = audit.get("topology", {})
    health = "[bold green]HEALTHY[/bold green]" if audit.get("healthy") else "[bold red]ISSUES DETECTED[/bold red]"
    console.print(Panel(
        f"• Asset:       [bold white]{audit.get('asset_path')}[/bold white]\n"
        f"• Health:      {health}\n"
        f"• Objects:     {audit.get('mesh_objects')} meshes | {audit.get('total_vertices'):,} verts | {audit.get('total_triangles'):,} tris\n"
        f"• Dimensions:  {audit.get('scene_dimensions_m')} m\n"
        f"• Topology:    non-manifold={topo.get('non_manifold_edges', 0)}, degen={topo.get('degenerate_faces', 0)}, "
        f"neg-scale={len(topo.get('negative_scale_objects', []))}, no-UV={len(topo.get('missing_uv_objects', []))}\n"
        f"• Textures:    {audit.get('textures_count')} (black: {len(audit.get('black_textures', []))}, unpacked: {len(audit.get('unpacked_textures', []))})\n"
        f"• Cameras:     {', '.join(audit.get('cameras', [])) or 'None'}\n"
        f"• Spikes:      {len(audit.get('geometry_spikes', []))}",
        title="3D Asset Pre-Render Audit",
        border_style="green" if audit.get("healthy") else "red",
    ))


@studio3d_group.command("render")
@click.argument("notebook_id", required=False)
@click.option("-p", "--project", "project_dir", default=None, type=click.Path(exists=True, file_okay=False), help="Local 3D scripts/project folder")
@click.option("-e", "--entry", "entry_script", default=None, help="Entry Python script inside project folder (with -p)")
@click.option("-a", "--asset", "asset_path", default=None, help="Standalone .blend/.glb/.obj/.fbx/.stl asset for calibrated studio auto-shoot")
@click.option("--remote-dir", default=None, help="Remote pod working directory (default: /workspace/<project>)")
@click.option("--mode", type=click.Choice(["preflight", "clay", "draft", "final", "turntable"]), default="draft", help="Pipeline stage")
@click.option("--samples", type=int, default=None, help="Override Cycles OPTIX samples")
@click.option("--res-scale", type=float, default=None, help="Resolution scale factor (e.g. 0.55 for fast draft, 1.0 for final)")
@click.option("--views", default=None, help="Comma-separated camera subset (e.g. cam_front,cam_34_hero)")
@click.option("--frames", type=int, default=96, help="Frame count when --mode turntable")
@click.option("--fps", type=int, default=24, help="FPS when --mode turntable")
@click.option("--env", "env_pairs", multiple=True, help="Extra environment KEY=VAL passed to script")
@click.option("--out-remote", default=None, help="Remote output directory override")
@click.option("-o", "--out", "out_local", default=None, help="Local output directory to pull renders & GLBs into")
@click.option("-s", "--sheet", "auto_sheet", is_flag=True, help="Auto-compose studio_design_sheet.jpg locally after pull")
@click.option("--reference", "ref_img", default=None, type=click.Path(exists=True, dir_okay=False), help="Reference image anchored left on --sheet")
@click.option("--detach", is_flag=True, help="Return immediately after submitting detached render job")
@click.option("--timeout", type=float, default=900.0, help="Max wait timeout in seconds")
def cmd_3d_render(
    notebook_id: Optional[str],
    project_dir: Optional[str],
    entry_script: Optional[str],
    asset_path: Optional[str],
    remote_dir: Optional[str],
    mode: str,
    samples: Optional[int],
    res_scale: Optional[float],
    views: Optional[str],
    frames: int,
    fps: int,
    env_pairs: Tuple[str, ...],
    out_remote: Optional[str],
    out_local: Optional[str],
    auto_sheet: bool,
    ref_img: Optional[str],
    detach: bool,
    timeout: float,
):
    """Delta-sync 3D project OR auto-shoot any 3D asset on Cycles OPTIX with unbuffered HTTP logs."""
    if not asset_path and not (project_dir and entry_script):
        handle_cli_error(
            ValidationError(
                "Provide either (-p/--project DIR and -e/--entry SCRIPT) OR -a/--asset FILE.",
                hint="Example: molab 3d render -a model.glb --mode clay -o ./renders",
            ),
            title="Missing 3D Target",
        )
        return

    extra_env: Dict[str, str] = {}
    for item in env_pairs:
        if "=" in item:
            k, v = item.split("=", 1)
            extra_env[k.strip()] = v.strip()

    client = MoLabClient()
    try:
        target_nb = resolve_target_notebook(client, notebook_id, require_running=True)
    except Exception as e:
        handle_cli_error(e, title="3D Render Target Failed")
        return

    session = SandboxSession(target_nb, client=client)
    mgr = Studio3DManager(session)

    try:
        if asset_path:
            res = mgr.run_asset(
                asset_path=asset_path,
                mode=mode,
                samples=samples,
                res_scale=res_scale,
                views=views,
                frames=frames,
                fps=fps,
                out_remote_dir=out_remote,
                out_local_dir=out_local,
                auto_sheet=auto_sheet,
                reference_image=ref_img,
                wait=not detach,
                timeout=timeout,
                on_log=_emit_stream if not detach else None,
                on_stage=_emit_stage if not detach else None,
            )
        else:
            assert project_dir and entry_script
            proj_name = Path(project_dir).resolve().name
            r_dir = remote_dir or f"/workspace/{proj_name}"
            res = mgr.run_project(
                local_dir=project_dir,
                remote_dir=r_dir,
                entry_script=entry_script,
                mode=mode,
                samples=samples,
                res_scale=res_scale,
                views=views,
                frames=frames,
                fps=fps,
                extra_env=extra_env or None,
                out_remote_dir=out_remote,
                out_local_dir=out_local,
                auto_sheet=auto_sheet,
                reference_image=ref_img,
                wait=not detach,
                timeout=timeout,
                on_log=_emit_stream if not detach else None,
                on_stage=_emit_stage if not detach else None,
            )
    except Exception as e:
        handle_cli_error(e, title="3D Studio Render Failed")
        raise SystemExit(1)

    job = res["job"]
    if detach:
        console.print(f"[bold green]✔ Submitted 3D {mode} job:[/bold green] {job['id']} (follow: [bold]molab job logs {job['id']} -f[/bold])")
        return

    st = job.get("status")
    pulled_cnt = len(res.get("pulled", []))
    if st == "COMPLETED":
        extra = f" | Sheet -> {res['sheet']}" if res.get("sheet") else ""
        console.print(f"\n[bold green]✔ 3D Render Completed![/bold green] (Job {job['id']} | Pulled {pulled_cnt} files{extra})")
    else:
        console.print(f"\n[bold red]✘ 3D Render ended with status {st}[/bold red] (exit {job.get('exit_code')})")
        raise SystemExit(int(job.get("exit_code") or 1))


@studio3d_group.command("convert")
@click.argument("arg1", metavar="[NOTEBOOK_ID|INPUT_ASSET]")
@click.argument("arg2", required=False, metavar="[OUTPUT_OR_INPUT]")
@click.option("-o", "--out", "out_flag", default=None, help="Output asset path (.blend/.glb/.gltf/.obj/.fbx/.stl)")
@click.option("--decimate", default=None, type=float, help="Optional polygon decimate ratio (0.05 to 0.99)")
@click.option("--center-ground", is_flag=True, help="Center asset at X=0, Y=0 and sit bottom cleanly on Z=0")
@click.option("--recalc-normals", is_flag=True, help="Recalculate consistent outward face normals across all meshes")
@click.option("--no-pack", is_flag=True, help="Do not embed/pack textures into output")
@click.option("-j", "--json", "as_json", is_flag=True, help="Output result as JSON")
def cmd_3d_convert(
    arg1: str,
    arg2: Optional[str],
    out_flag: Optional[str],
    decimate: Optional[float],
    center_ground: bool,
    recalc_normals: bool,
    no_pack: bool,
    as_json: bool,
):
    """Convert/optimize between .blend, .glb, .obj, .fbx, .stl with decimation & normal repair."""
    client = MoLabClient()
    if arg2 is not None:
        nb_arg, in_asset = arg1, arg2
    else:
        nb_arg, in_asset = None, arg1

    if not out_flag:
        handle_cli_error(ValidationError("Missing -o/--out destination path.", hint="Example: molab 3d convert model.blend -o model.glb --center-ground"), title="Missing Output Path", as_json=as_json)
        return

    try:
        target_nb = resolve_target_notebook(client, nb_arg, require_running=True)
    except Exception as e:
        handle_cli_error(e, title="3D Convert Target Failed", as_json=as_json)
        return

    session = SandboxSession(target_nb, client=client)
    try:
        info = convert_3d_asset(
            session,
            input_asset=in_asset,
            output_asset=out_flag,
            decimate_ratio=decimate,
            center_ground=center_ground,
            recalc_normals=recalc_normals,
            pack_textures=not no_pack,
        )
    except Exception as e:
        handle_cli_error(e, title="3D Asset Conversion Failed", as_json=as_json)
        return

    if as_json:
        print(json.dumps(info, indent=2))
        return
    console.print(Panel(
        f"[bold green]✔ Converted 3D Asset![/bold green]\n"
        f"• Output:    [bold white]{info.get('local_output') or info.get('output')}[/bold white]\n"
        f"• Meshes:    {info.get('meshes')} | {info.get('triangles'):,} triangles\n"
        f"• File Size: {round(info.get('size_bytes', 0) / (1024 * 1024), 2)} MB",
        title="3D Format Conversion Complete",
        border_style="green",
    ))


@studio3d_group.command("turntable")
@click.argument("arg1", metavar="[NOTEBOOK_ID|REMOTE_ASSET]")
@click.argument("arg2", required=False, metavar="[REMOTE_ASSET]")
@click.option("--frames", default=96, type=int, help="Number of 360-deg orbital frames")
@click.option("--samples", default=56, type=int, help="OPTIX samples per frame")
@click.option("--fps", default=24, type=int, help="MP4 framerate")
@click.option("--width", default=1080, type=int, help="Video width")
@click.option("--height", default=1350, type=int, help="Video height")
@click.option("--out-mp4", default=None, help="Remote MP4 output path")
@click.option("--pull", "local_mp4", default=None, help="Local destination MP4 path to download")
@click.option("--detach", is_flag=True, help="Submit without waiting")
def cmd_3d_turntable(
    arg1: str,
    arg2: Optional[str],
    frames: int,
    samples: int,
    fps: int,
    width: int,
    height: int,
    out_mp4: Optional[str],
    local_mp4: Optional[str],
    detach: bool,
):
    """Render a 360° OPTIX turntable MP4 from any remote .blend/.glb/.obj/.fbx file."""
    client = MoLabClient()
    if arg2 is None:
        nb_arg, remote_asset = None, arg1
    else:
        nb_arg, remote_asset = arg1, arg2

    try:
        target_nb = resolve_target_notebook(client, nb_arg, require_running=True)
    except Exception as e:
        handle_cli_error(e, title="3D Turntable Target Failed")
        return

    session = SandboxSession(target_nb, client=client)
    session.resolve()
    out_remote = out_mp4 or str(Path(remote_asset).with_suffix("")).replace("\\", "/") + "_turntable_360.mp4"
    script_src = generate_turntable_script(
        asset_path=remote_asset,
        output_mp4=out_remote,
        frames=frames,
        samples=samples,
        width=width,
        height=height,
        fps=fps,
    )
    remote_py = session._upload_temp_text_sync(script_src, prefix="_turn360", suffix=".py")
    blender_bin = resolve_remote_blender_bin(session)
    jm = JobManager()
    job = jm.submit_job(
        notebook_id=target_nb,
        command=f"{shlex.quote(blender_bin)} -b -P {shlex.quote(remote_py)} && rm -f {shlex.quote(remote_py)}",
        name=f"turntable-{Path(remote_asset).stem}",
        workload_type="blender-turntable-360",
    )
    if detach:
        console.print(f"[bold green]✔ Turntable job submitted:[/bold green] {job['id']}")
        return

    _emit_stage(f"[job] Submitted turntable {job['id']} (PID {job['remote_pid']}) — streaming HTTP logs...")
    final_job = jm.wait_job(job["id"], poll_interval=3.5, follow_logs=True, on_log=_emit_stream)
    if final_job.get("status") != "COMPLETED":
        console.print(f"[bold red]✘ Turntable failed (status {final_job.get('status')})[/bold red]")
        raise SystemExit(int(final_job.get("exit_code") or 1))

    if local_mp4:
        from molab_cli.transfer import TransferManager
        tm = TransferManager(session)
        tm.download_file(out_remote, local_mp4, verify_checksum=False)
        console.print(f"[bold green]✔ Downloaded 360° turntable MP4 -> {local_mp4}[/bold green]")


@studio3d_group.command("sheet")
@click.option("-d", "--dir", "renders_dir", required=True, type=click.Path(exists=True, file_okay=False), help="Directory containing rendered PNGs/JPGs")
@click.option("-o", "--out", "out_path", required=True, help="Output contact sheet path (.jpg or .png)")
@click.option("--reference", "ref_img", default=None, type=click.Path(exists=True, dir_okay=False), help="Optional reference photo placed first on top row")
@click.option("--title", default="3D STUDIO DESIGN SHEET", help="Top header title")
@click.option("--subtitle", default="CYCLES OPTIX  |  NVIDIA BLACKWELL GPU", help="Subtitle caption")
def cmd_3d_sheet(renders_dir: str, out_path: str, ref_img: Optional[str], title: str, subtitle: str):
    """Stitch multi-angle renders & macro close-ups into a studio showcase sheet."""
    try:
        res_path = compose_showcase_sheet(renders_dir, out_path, title=title, subtitle=subtitle, reference_image=ref_img)
        console.print(f"[bold green]✔ Showcase sheet saved -> {res_path}[/bold green]")
    except Exception as e:
        handle_cli_error(e, title="Showcase Sheet Composition Failed")


@studio3d_group.group("video")
def studio3d_video_group():
    """FFprobe video inspection & crisp H.264 MP4 / 2-pass palette GIF encoding (local or pod)."""
    pass


@studio3d_video_group.command("info")
@click.argument("target")
@click.option("--pod", "notebook_id", default=None, help="Pod ID if reading a remote video path")
@click.option("-j", "--json", "as_json", is_flag=True, help="Output stream & format metadata as JSON")
def cmd_3d_video_info(target: str, notebook_id: Optional[str], as_json: bool):
    """Inspect exact video resolution, FPS, frame count, codec, and duration via ffprobe."""
    sess: Optional[SandboxSession] = None
    if notebook_id or not os.path.isfile(target):
        client = MoLabClient()
        try:
            nb_id = resolve_target_notebook(client, notebook_id, require_running=True)
            sess = SandboxSession(nb_id, client=client)
        except Exception as e:
            if not os.path.isfile(target):
                handle_cli_error(e, title="Video Info Target Failed", as_json=as_json)
                return
    try:
        data = inspect_video_telemetry(target, session=sess)
        if as_json:
            print(json.dumps(data, indent=2))
            return
        st = (data.get("streams") or [{}])[0]
        fmt = data.get("format") or {}
        console.print(Panel(
            f"• Codec:      {st.get('codec_name')}\n"
            f"• Resolution: {st.get('width')}x{st.get('height')}\n"
            f"• Frame Rate: {st.get('r_frame_rate')} | Frames: {st.get('nb_frames')}\n"
            f"• Duration:   {fmt.get('duration')}s | Size: {round(int(fmt.get('size') or 0) / (1024 * 1024), 2)} MB",
            title=f"Video Telemetry ({target})",
            border_style="cyan",
        ))
    except Exception as e:
        handle_cli_error(e, title="Video Inspection Failed", as_json=as_json)


@studio3d_video_group.command("encode")
@click.argument("input_pattern")
@click.option("-o", "--out", "output_path", required=True, help="Output .mp4 or .gif file path")
@click.option("--fps", default=24, type=int, help="Target framerate (default: 24)")
@click.option("--crf", default=16, type=int, help="H.264 CRF quality (default: 16)")
@click.option("--width", default=None, type=int, help="Optional resize width (preserves aspect)")
@click.option("--gif", is_flag=True, help="Force 2-pass palettegen/paletteuse animated GIF")
@click.option("--pod", "notebook_id", default=None, help="Run FFmpeg encoding on cloud pod")
def cmd_3d_video_encode(input_pattern: str, output_path: str, fps: int, crf: int, width: Optional[int], gif: bool, notebook_id: Optional[str]):
    """Encode an image sequence (`frame_%04d.png`) or MP4 to crisp H.264 MP4 or showcase GIF."""
    sess: Optional[SandboxSession] = None
    if notebook_id:
        client = MoLabClient()
        try:
            nb_id = resolve_target_notebook(client, notebook_id, require_running=True)
            sess = SandboxSession(nb_id, client=client)
        except Exception as e:
            handle_cli_error(e, title="Video Encode Target Failed")
            return
    try:
        res = encode_video_or_gif(input_pattern, output_path, fps=fps, crf=crf, gif=gif, width=width, session=sess)
        console.print(f"[bold green]✔ Encoded video -> {res['output']}[/bold green] ({res['size_bytes']:,} bytes)")
    except Exception as e:
        handle_cli_error(e, title="Video Encode Failed")


STUDIO_COMMANDS = [
    studio3d_group,
]
