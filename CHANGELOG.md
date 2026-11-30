# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.5.1] - 2026-12-01

### Added
- **First-Class 3D Studio Subsystem (`molab 3d`, `src/molab_cli/studio3d.py`)**: Added `molab 3d init` (studio OPTIX project scaffold), `molab 3d doctor` (GPU/VRAM/disk/OPTIX/FFmpeg probe), `molab 3d setup` (headless Blender 5.0.1 + X11/GL + kernel warmup), `molab 3d inspect` (BVH bounds, Solidify spikes, non-manifold topology, degenerate faces, negative scale, missing UVs & black/unpacked textures), `molab 3d render` (`-p -e` modular sync or `-a` standalone asset auto-shoot with `--mode preflight|clay|draft|final|turntable`, `--sheet`, `--reference`), `molab 3d convert` (format conversion, decimation, Z=0 grounding & normal repair), `molab 3d turntable`, `molab 3d sheet` (multi-angle contact sheets + reference anchor), and `molab 3d video info|encode` (FFprobe telemetry + H.264/2-pass GIF).
- **End-to-End Runners & Live Streaming**: Added `molab run` (`sync -> detached launch -> unbuffered HTTP log tail -> pull`), `molab job wait`, `molab job logs -f`, `molab job list -r/--refresh`, and `molab exec -w/-d/--exit-code`.
- **SDK, Workloads & MCP Expansion**: Added `blender-render-optix`, `blender-turntable-360`, and `blender-convert-3d` workloads, `Pod` 3D methods (`probe_3d`, `setup_3d`, `inspect_3d`, `studio_render`, `convert_3d`, `wait_job`), and **53 typed MCP tools** (`molab_job_wait`, `molab_3d_doctor`, `molab_3d_inspect`, `molab_3d_render`, `molab_3d_convert`).

### Fixed
- **Eliminated `setsid`/`$!` Double-Fork False `137` Exits & Zombie Stalls**: Replaced double-forked shell backgrounding in `RemoteExecutor.execute_background` with `subprocess.Popen(..., start_new_session=True, close_fds=True)` and `PYTHONUNBUFFERED=1`; fixed Linux zombie (`Z` state) detection in `is_process_running`, process-group (`-pid`) cleanup in `kill_process`, HTTP-first `exit_code` reconciliation in `refresh_job_status`/`cancel_job`, and unbuffered `sys.stdout.flush()` log streaming.
- **Hardened Marimo File Overwrites & 10x Faster Delta Sync**: Pre-deleted destination files before `POST /api/files/create`, added `Authorization: Bearer` + `Origin` headers across transfers, pruned excluded directories on-pod inside `build_remote_manifest`, and batched multi-file `sync_dir` uploads into a single tarball stream.
- **Session Cache, Multiline Execution & Stale Pod Auto-Refresh**: Added short-lived sandbox token caching (`config.py`), transparent `WebSocketException` stale-pod retry (`sandbox.py`), modern `websockets.exceptions` import compatibility, and temp-script wrapping for multiline / `#` / trailing-`&` / long commands.

### Tested
- **230 unit and integration tests passing** (`pytest tests -q`, 100% pass rate across all **62 top-level CLI commands** and **141 subcommands**).

## [2.5.0] - 2026-11-29

### Added
- **Visual Rebrand & 3D Compute Showcase**: Rebuilt `README.md`, custom hero artwork (`assets/hero.png`), authentic Rich CLI & FastAPI Web Control Center screenshots, and `examples/3d_studio/` showcasing full-resolution Blender 5.0 Cycles OPTIX CAD models (*VIKTOR HS-070* rig & 15s `1080p` film, CNC torsion spring mechanism, Shakyamuni 3D character) built & rendered headless on MoLab Blackwell 96GB pods.
- **Modular Command Architecture**: Decomposed monolithic 3,348-line `cli.py` into 6 high-cohesion domain modules under `src/molab_cli/commands/`: `compute.py`, `gateway.py`, `files.py`, `jobs.py`, `agent.py`, and `system.py` with 100% backward compatibility (**60 top-level commands** / **48 MCP tools**).
- **AI Generation, URL Import & Blackwell Standalone CLI**: Added `molab generate`, `molab import`, `--prompt` / `--url` support on `molab create`, and `src/molab_cli/blackwell_cli.py`.
- **Direct HTTP Reverse Proxying & SSE Streaming**: Engineered `_async_stream_via_http` in `sandbox.py` using `httpx.AsyncClient` for line-rate SSE token streaming, bypassing bash PTY terminal scraping, VT100 ANSI sequences, and tempfile uploads.
- **In-Memory Multipart Upload Engine**: Replaced disk-based `/tmp` JSON uploads with in-memory HTTP multipart streaming uploads (`_upload_temp_json_payload`).
- **Resilience Engine & Exponential Backoff**: Implemented `retry.py` featuring Full Jitter backoff algorithms, transient HTTP status filters (429, 502, 503, 504), and seamless integration into `MoLabClient`.
- **Cross-Platform Compatibility Layer**: Implemented `compat.py` supporting Windows 11, Linux, macOS, and Termux on Android with platform-aware process discovery (`psutil` / CIM / `pgrep`) and graceful termination.
- **Enterprise SQLite WAL Session Management**: Implemented `db.py` context manager with `PRAGMA journal_mode=WAL;` and 15-second busy timeout to eliminate database locking across concurrent operations.
- **Structured Diagnostic Observability**: Integrated `logger.py` with `--debug` flag and `MOLAB_DEBUG=1` trace observability across networking, gateway, and sandbox daemons.
- **Smart Pod Auto-Resolution**: Enhanced 14 commands (`usage`, `cat`, `download`, `file`, `pkg`, `kernel`, `keys`, `vault`, `snapshot`, `job`, `keepalive`, `serve`) to automatically discover and target the active Blackwell pod when `notebook_id` is omitted.
- **Smart File Path Delegation**: Enhanced `molab cat` to automatically detect remote file paths (e.g. `molab cat /workspace/file.txt`) and delegate directly to `molab file cat`.

### Fixed
- **Marimo `access_token` Protocol & Windows Path Normalization**: Updated all sandbox & transfer HTTP endpoints (`sandbox.py`, `transfer.py`, `client.py`) to pass both `access_token` and `token`, and normalized Windows `\` separators during multipart uploads and delta syncs.
- **Windows Process Crash**: Replaced hardcoded POSIX `pkill` calls in `cmd_bridge_stop` and `cmd_share` with cross-platform Win32 PowerShell CIM / `taskkill` routines, resolving `FileNotFoundError: [WinError 2]`.
- **Model Server Probe Fast-Fail**: Fixed bash shell syntax error (`& ||`) in `ensure_model_server_running` and added upfront file checks, reducing offline model probe latency from 60+ seconds to 14 seconds.
- **Vault Exclusions**: Configured smart directory and extension filters in `vault.py` to prevent multi-gigabyte `.venv`, `node_modules`, and binary model caches from blowing past the 25MB notebook cell limit.
- **Virtual API Key Governance**: Added `--name` option support to `molab keys create` and added `molab keys delete` alias for `revoke`.

### Tested
- **Exhaustive Test Suite**: 214 unit and integration tests passing (`pytest tests -q`, 100% pass rate).

## [2.3.1] - 2026-10-20

### Added
- **Local Web Control Center (`molab web` / `molab dashboard`)**: Responsive dark-slate FastAPI SPA (`src/molab_cli/web.py`) with live pod telemetry, VRAM allocation bars, Community Gallery search, background SQLite jobs, and 1-click Permanence & Vault actions.
- **Native Marimo Backend Operations**: Direct REST & WebSocket integration for `molab usage`, `molab export`, `molab file`, `molab kernel`, `molab pkg`, `molab env`, `molab thumbnail`, and `molab connections`.

## [2.3.0] - 2026-10-14

### Added
- **100% On-MoLab Vault & Permanence**: Added `molab vault` (`pack`/`unpack`/`inspect`), `molab keepalive` supervisor daemon, `molab permanent`, workspace `snapshot` manager, and `molab storage` (`rclone`, Hugging Face Hub, `git`).
- **Multi-Pod DAG Batch Engine**: Added `molab batch` (`validate`, `submit`, `run`, `status`, `logs`) and webhook notifications (`molab notify`).

## [1.0.0] - 2026-10-07

### Added
- **Interactive TUI Control Center**: Zero-typing dashboard accessible via `molab` or `molab ui`.
- **First-time Onboarding Wizard**: Automated 30-second guided setup with Clerk auto-discovery.
- **NVIDIA Blackwell GPU Support**: 1-click provisioning and switching to **NVIDIA RTX PRO 6000 Blackwell Server Edition (96 GB VRAM)**.
- **AI Model Studio**:
  - Interactive terminal chat with uncompressed 27B LLMs (`gemma-3-27b-it-abliterated`).
  - Native localhost OpenAI bridge (`molab forward <id> --port 8000`) for Open WebUI, SillyTavern, and Python SDKs.
- **Interactive Root Terminal**: Bidirectional WebSocket PTY connection directly into CoreWeave cloud containers.
- **Real-time GPU Telemetry**: Live VRAM metrics, SM counts, CUDA 13.0, and PyTorch telemetry.
- **Cloud File Transfer**: Bidirectional `push` and `pull` commands.
- **Remote Package Management**: Remote `install` via `uv pip`.
- **Dual CLI Aliases**: Global `molab` and `molabctl` commands.
