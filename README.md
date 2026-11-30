<div align="center">

<img src="assets/hero.png" alt="MoLab CLI — Autonomous NVIDIA Blackwell 96GB Cloud Studio" width="100%" />

<br />

# ⚡ MoLab CLI

**Autonomous Cloud Blackwell GPU Orchestrator, Zero-Storage 3D Render Studio & AI Agent Runtime**

[![Version](https://img.shields.io/badge/Release-v2.5.0-06B6D4?style=for-the-badge&logo=python&logoColor=white)](CHANGELOG.md)
[![Blackwell GPU](https://img.shields.io/badge/NVIDIA-RTX_PRO_6000_Blackwell_96GB-76B900?style=for-the-badge&logo=nvidia&logoColor=white)](#-hardware-specifications)
[![CLI Commands](https://img.shields.io/badge/CLI-62_Commands-0EA5E9?style=for-the-badge&logo=gnubash&logoColor=white)](#-command-line-reference)
[![MCP Server](https://img.shields.io/badge/MCP_Server-53_Typed_Tools-8B5CF6?style=for-the-badge&logo=anthropic&logoColor=white)](#-model-context-protocol-mcp)
[![Tests](https://img.shields.io/badge/Tests-230_Passed_(100%25)-22C55E?style=for-the-badge&logo=pytest&logoColor=white)](docs/TESTING.md)
[![License](https://img.shields.io/badge/License-MIT-F59E0B?style=for-the-badge)](LICENSE)

<br />

[**🎬 3D & Film Showcase**](#-built-with-molab-cli--96gb-blackwell-studio) &nbsp;&bull;&nbsp;
[**🖥️ Live UI Screenshots**](#-see-it-in-action--tui--web-control-center) &nbsp;&bull;&nbsp;
[**🚀 Quick Start**](#-quick-start) &nbsp;&bull;&nbsp;
[**🏛️ Architecture**](#%EF%B8%8F-system-architecture) &nbsp;&bull;&nbsp;
[**📖 Commands (62)**](#-command-line-reference) &nbsp;&bull;&nbsp;
[**🤖 MCP & SDK**](#-model-context-protocol-mcp) &nbsp;&bull;&nbsp;
[**📚 Docs**](#-documentation-suite)

</div>

---

## 🔥 Why MoLab CLI?

Stop fighting browser timeouts, fragile WebSocket shells, false process hangs, and 0-byte local flash limits. **`molab-cli`** (`molab` / `molabctl`) turns ephemeral **NVIDIA RTX PRO 6000 Blackwell (96 GB GDDR7 VRAM)** pods into a permanent, agent-ready supercomputer you control from **Windows, macOS, Linux, Termux, or AI IDEs** — with **0 bytes of checkpoints or render caches stored locally**.

| What Old Notebooks Break | How MoLab CLI Solves It |
| :--- | :--- |
| **30-minute idle timeout kills long renders/training** | `molab permanent <id>` arms a dual-loop anti-idle keepalive + **100% on-MoLab Vault persistence** inside `/marimo/notebook.py`. |
| **Background `nohup`/`setsid` jobs hang or false-exit 137** | `start_new_session=True` Popen spawning + HTTP `exit_code` polling + zombie/PGID cleanup + unbuffered `molab run` & `molab job wait`. |
| **Terminal PTY crashes over 4KB & overwrites stall** | Pre-delete safe overwrites, Bearer-authenticated HTTP multipart **tar-batch `sync`** (10x faster with remote dir pruning), and chunked HTTP pulls. |
| **Hard to operate headless 3D/VFX or AI pipelines** | **62 top-level CLI commands (141 subcommands)**, dedicated **`molab 3d`** Cycles OPTIX suite, Web Dashboard, **`MoLabSDK`**, and **53-tool MCP Server**. |

---

## 🎬 Built With MoLab CLI — 96GB Blackwell Studio

> **Every 3D model, procedural material, physics animation, and 1080p film below was built and rendered remotely inside a headless MoLab RTX PRO 6000 Blackwell container controlled through this CLI — zero local GPU required.**  
> 📂 Browse full reproducible scene code & render scripts in [`examples/3d_studio/`](examples/3d_studio/README.md).

### 1. *VIKTOR HS-070* — 15-Second Full HD Animated Short Film (`1920x1080` · 24 fps)

A 4-shot studio narrative (`360 frames`, `48` Cycles OPTIX samples + OpenImageDenoise + physical 3D motion blur + Blender 5.0 `Fog Glow` & lens dispersion + synthesized `48 kHz` stereo SFX):

<table>
  <tr>
    <td width="46%" align="center">
      <img src="assets/showcase/viktor_film_reel.gif" alt="VIKTOR HS-070 15s Animated Film Highlights" width="100%" />
      <br /><sub><b>Live Film Montage</b> &mdash; Ignition &rarr; Breach &rarr; 4-Beat Gallop &rarr; Brake Skid</sub>
    </td>
    <td width="54%">
      <img src="assets/showcase/viktor_film_storyboard.jpg" alt="VIKTOR HS-070 1080p 4-Shot Storyboard" width="100%" />
      <br /><sub><b>Production Stills (1920&times;1080)</b> &mdash; Shots 1&ndash;4 across wet runway puddles &amp; dawn shafts</sub>
    </td>
  </tr>
</table>

<details>
<summary><b>🔍 Technical Breakdown &mdash; Inverse Kinematics, Wet Asphalt Shaders & Render Benchmarks</b></summary>

- **Zero-Foot-Sliding Equine IK ([`horse_ik_gait.py`](examples/3d_studio/viktor_hs070_film/horse_ik_gait.py)):** Analytical 2-link sagittal Law-of-Cosines IK solver with world-locked touchdown anchors transitioning from a **2-beat diagonal trot** through parting steel blast doors into a **4-beat transverse gallop** and a planted **hydraulic braking slide**.
- **Environment & Shaders ([`film_environment.py`](examples/3d_studio/viktor_hs070_film/film_environment.py)):** Procedural mirrored rain-puddle basalt tarmac, sloped Jersey crash barriers, illuminated floodlight gantries, volumetric fog box, and pre-dawn horizon gradient.
- **Synced Audio & FX ([`film_audio.py`](examples/3d_studio/viktor_hs070_film/film_audio.py)):** `76` world-coordinate hoof touchdown spark bursts synchronized millisecond-for-millisecond with a `48 kHz` stereo sound design track.
- **Blackwell OPTIX Throughput:** Rendered `360` Full HD frames at `~6.3 s/frame` (`build_s=1.77s`).

</details>

---

### 2. *VIKTOR HS-070* — Rigged Quadruped Hard-Surface CAD Robot

<table>
  <tr>
    <td width="42%" align="center">
      <img src="assets/showcase/viktor_turntable.gif" alt="VIKTOR HS-070 Studio Turntable" width="100%" />
      <br /><sub><b>120-Frame Articulated Turntable</b> &mdash; Cycles OPTIX (`~3.1s/f`)</sub>
    </td>
    <td width="58%">
      <img src="assets/showcase/viktor_cad_studio.jpg" alt="VIKTOR HS-070 Studio CAD Detail Renders" width="100%" />
      <br /><sub><b>128-Sample Production Sheet</b> &mdash; Clean UV Decals, Braided Cables, Rotary Encoders &amp; Hex Bolts</sub>
    </td>
  </tr>
</table>

<details>
<summary><b>🔧 Inspect Asset Modules (`examples/3d_studio/viktor_hs070/`)</b></summary>

- Built procedurally from modular Blender 5.0 scripts: [`horse_chassis_and_drums.py`](examples/3d_studio/viktor_hs070/horse_chassis_and_drums.py), [`horse_neck_and_head.py`](examples/3d_studio/viktor_hs070/horse_neck_and_head.py), [`horse_legs_and_tail.py`](examples/3d_studio/viktor_hs070/horse_legs_and_tail.py), and [`horse_materials.py`](examples/3d_studio/viktor_hs070/horse_materials.py) (NumPy procedural crisp vector glyphs for `VIKTOR HS-070` decals).
- Outputs packed `.blend`, `.glb` (draco-clean hierarchy), 9 camera angles (`Front`, `Left`, `Right`, `Back`, `3/4`, and `Macro` closeups), plus 120-frame turntable MP4.

</details>

---

### 3. Precision CNC Mechanism & Torsion Spring Assembly + Stylized 3D Character

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/showcase/mechanism_reel.gif" alt="Precision CNC Robotic Mechanism Kinetic Render" width="100%" />
      <br /><sub><b>Precision Spring &amp; Link Kinematics</b> &mdash; Dynamic Motion Preview</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/showcase/shakyamuni_studio.jpg" alt="Stylized Hoodie Shakyamuni 3D Character Render" width="100%" />
      <br /><sub><b>Hunyuan3D-2 + Procedural PBR Character</b> &mdash; Sculpted &amp; Shaded on 96GB Blackwell</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="assets/showcase/mechanism_studio.jpg" alt="CNC Mechanism Studio Macro Sheet" width="100%" />
      <br /><sub><b>Machined Brushed Steel CAD Suite</b> &mdash; Orthographic Front, 3/4 Perspective, and Sub-Millimeter Helical Spring Macro (<a href="examples/3d_studio/cnc_mechanism/"><code>cnc_mechanism/</code></a> &bull; <a href="examples/3d_studio/shakyamuni_character/"><code>shakyamuni_character/</code></a>)</sub>
    </td>
  </tr>
</table>

---

## 🖥️ See It In Action — TUI & Web Control Center

<table>
  <tr>
    <td width="46%" align="center">
      <img src="assets/screenshots/cli_showcase.png" alt="MoLab CLI Rich OLED Terminal Interface" width="100%" />
      <br /><sub><b>Terminal Control Center &amp; Live GPU Inventory</b> (<code>molab</code> / <code>molab ps</code> / <code>molab gpu</code>)</sub>
    </td>
    <td width="54%" align="center">
      <img src="assets/screenshots/web_dashboard.png" alt="MoLab Local FastAPI Web Control Center" width="100%" />
      <br /><sub><b>Browser Dashboard</b> (<code>molab web</code> &mdash; Live VRAM Allocation, 1-Click Permanence, Vault &amp; Gallery)</sub>
    </td>
  </tr>
</table>

---

## 🚀 Quick Start

### 1. Install Globally (`molab` & `molabctl`)

```bash
git clone https://github.com/The-habib/molab-cli.git
cd molab-cli
pip install -e .
```

### 2. Authenticate & Run Diagnostics

```bash
molab login                  # Guided authentication wizard (or pass --client "<cookie>")
molab doctor                 # Verify auth session, API endpoints, and SQLite state
molab capabilities --json    # Inspect platform, GPU SKUs, and runtime capabilities
```

### 3. Pick a Workflow (Interactive Guides)

<details open>
<summary><b>🎬 Workflow A: Headless Blender 5.0 OPTIX 3D Studio (`molab 3d`)</b></summary>

```bash
# Audit pod OPTIX/FFmpeg/disk & auto-provision headless Blender 5.0.1
molab 3d doctor
molab 3d setup

# Scaffold a new modular OPTIX project, or render any project/raw .glb asset directly
molab 3d init ./my_prop
molab 3d render -p ./examples/3d_studio/cnc_mechanism -e build_mechanism.py --mode clay -o ./renders_clay --sheet
molab 3d render -p ./examples/3d_studio/cnc_mechanism -e build_mechanism.py --mode final -o ./renders_final --sheet
molab 3d render -a ./model.glb --mode turntable --frames 96 -o ./renders_turn

# Audit geometry spikes, topology/UVs & packed textures, convert formats & encode GIFs/MP4s
molab 3d inspect /workspace/model.blend --json
molab 3d convert ./highpoly.blend -o ./game_ready.glb --decimate 0.25 --center-ground --recalc-normals
molab 3d video encode ./renders_turn/turntable_360.mp4 -o ./preview.gif --fps 20 --width 640 --gif
```

</details>

<details>
<summary><b>🤖 Workflow B: Deploy Uncompressed 27B+ LLMs & Bridge to localhost:8000</b></summary>

```bash
# Deploy a tuned Blackwell inference server and bridge it locally for Cursor / Open WebUI
molab deploy <pod_id> --model google/gemma-3-27b-it
molab forward <pod_id> --port 8000

# Profile Prefix Cache Hit & latency, or share an encrypted public URL
molab perf <pod_id>
molab share <pod_id> --port 8000
```

</details>

<details>
<summary><b>⚡ Workflow C: Autonomous Multi-Pod DAG Batch Pipelines</b></summary>

```bash
# Validate, schedule across idle pods, and monitor DAG dependencies in SQLite
molab batch validate examples/pipeline_manifest.json
molab batch submit examples/pipeline_manifest.json --max-parallel 2
molab batch run examples/pipeline_manifest.json --poll 2.0
molab batch status <batch_id> --json
```

</details>

<details>
<summary><b>🛡️ Workflow D: 1-Click Infinite Pod Permanence & Cloud Vault</b></summary>

```bash
# Defeat 30-min idle timeouts & container resets with zero third-party S3 buckets
molab permanent <pod_id>          # Arms keepalive daemon + in-pod guard + vault auto-pack

# Manual Vault / Snapshot / 10Gbps Storage controls
molab vault pack <pod_id>         # Stores workspace tarball inside MoLab cloud notebook state
molab vault unpack <pod_id>       # Restores workspace in seconds after any pod reset
molab snapshot create <pod_id> --name "pre-finetune"
molab storage hf-pull <pod_id> meta-llama/Llama-3-8b --dest /workspace/llama3
```

</details>

---

## 🏛️ System Architecture

```mermaid
flowchart LR
    subgraph Client["Local Client · Termux / Windows / Linux / macOS"]
        CLI["molab / molabctl CLI & Rich TUI<br/>(62 Commands · 141 Subcommands)"]
        WEB["FastAPI Web Dashboard<br/>(molab web :8080)"]
        MCP["MCP JSON-RPC 2.0 Server<br/>(53 Typed Tools)"]
        SDK["MoLabSDK + SQLite WAL<br/>(jobs.db, DAG Batch, Snapshots)"]
        CLI & WEB & MCP --> SDK
    end

    subgraph Pod["Remote CoreWeave Pod · NVIDIA RTX PRO 6000 Blackwell (94.97 GB VRAM)"]
        MARIMO["Marimo Gateway :8080<br/>/api/files/create & download<br/>/terminal/ws (PTY)"]
        WORK["/workspace Compute Runtime<br/>Blender 5 OPTIX · Natron 2.5 OFX<br/>CUDA 13.x · PyTorch · FFmpeg"]
        VLLM["Model Gateway :8000<br/>vLLM / SGLang<br/>/v1/chat/completions"]
        VAULT[("On-MoLab Notebook Vault<br/>Zero Local Storage")]
        MARIMO --> WORK
        MARIMO --> VLLM
        WORK --> VAULT
    end

    SDK -- "HTTPS REST & HTTP/2 Streaming" --> MARIMO
    SDK -- "WebSocket PTY & Port Forward" --> VLLM
```

---

## 📖 Command Line Reference

`molab-cli` exposes **62 top-level commands** (`141` total subcommands) across 7 modular command packages (every query command accepts `--json` for CI and agent pipelines):

<details>
<summary><b>1️⃣ Pod Lifecycle, AI Generation & Telemetry (15 Commands)</b></summary>

| Command | Description |
| :--- | :--- |
| `molab free` | Audit active pods and pinpoint free **Blackwell 96GB** GPUs safely without interrupting jobs |
| `molab list` / `ps` | List cloud notebooks or running container sandboxes |
| `molab create --blackwell` | 1-click launch a new **NVIDIA RTX PRO 6000 Blackwell** pod (`--prompt` / `--url` supported) |
| `molab generate / import` | Generate reactive notebooks from natural language or import GitHub, Gist & Colab URLs |
| `molab compute <id>` | Hot-swap compute SKU (`Blackwell` / CPU) on an existing notebook |
| `molab inspect <id>` | Detailed hardware, sandbox ID, and session metadata |
| `molab gpu <id>` | Live `nvidia-smi` telemetry, GDDR7 VRAM allocation, driver & CUDA specs |
| `molab usage <id>` | Host cgroup memory, server RAM, kernel RAM, and GPU breakdown |
| `molab env <id>` | Inspect remote OS, Python, Node, `uv`, and package runtime |
| `molab stop / delete / clone / rename` | Container shutdown and notebook lifecycle operations |

</details>

<details>
<summary><b>2️⃣ High-Speed Streaming, Direct Kernel Eval & Sync (9 Commands)</b></summary>

| Command | Description |
| :--- | :--- |
| `molab push / pull` | Native HTTP/2 streaming file & folder transfers (`-r`) bypassing PTY 4KB limits |
| `molab sync` | SHA-256 delta synchronization (transfers modified files only; `--dry-run`) |
| `molab exec / run / shell` | One-shot execution (`-w/-d`), end-to-end `sync->run->HTTP stream->pull` (`run`), or interactive root PTY (`shell`) |
| `molab kernel` | Direct `eval`, `status`, `restart`, and `interrupt` inside remote Marimo kernel |
| `molab file` | Native remote `ls`, `cat`, `info`, `cp`, `mv`, `rm`, `search` |
| `molab export / cat / download` | Export notebooks to HTML, Markdown, `.ipynb`, Python script, or PDF |
| `molab pkg / install` | Manage remote pod Python packages via native `uv` / Marimo backend |

</details>

<details>
<summary><b>3️⃣ Permanence Vault, Snapshots, Keepalive & Cloud Storage (5 Command Groups)</b></summary>

```bash
molab permanent <id>                      # 1-click infinite uptime + in-pod guard + vault auto-pack
molab keepalive start <id> --auto-restore # Dual-loop supervisor defeating 30m idle reaper
molab vault pack|unpack|inspect <id>      # Zero-cost persistence inside notebook cloud state
molab snapshot create|restore|list <id>   # Local compressed SHA-256 workspace checkpoints
molab storage rclone-backup|hf-pull|git-clone <id>
```

</details>

<details>
<summary><b>4️⃣ 3D Studio, Batch DAG Queues, Workloads, Gallery, AI Serving & Agents</b></summary>

- **3D Studio (`molab 3d`):** `init`, `doctor`, `setup`, `inspect` (BVH/topology/UVs/textures), `render` (`-p -e` or `-a --mode clay|draft|final|turntable --sheet`), `convert` (`--decimate --center-ground --recalc-normals`), `turntable`, `sheet`, `video info|encode`
- **Jobs & DAG Orchestration:** `molab job` (`submit`/`list -r`/`status`/`logs -f`/`wait`/`cancel`/`artifacts`), `molab batch` (`validate`/`submit`/`run`/`status`/`logs`), `molab workload`, `molab notify`
- **AI Gateway & Telemetry:** `molab deploy`, `molab serve`, `molab forward`, `molab share` / `public`, `molab chat`, `molab stats` / `analytics`, `molab perf`, `molab keys`, `molab bridge`
- **Gallery & Introspection:** `molab gallery` (`110+` community templates), `molab thumbnail`, `molab connections`
- **Visual & Agent Entrypoints:** `molab ui`, `molab web` / `dashboard`, `molab mcp`, `molab credentials` / `creds`, `molab login`, `molab doctor`, `molab capabilities`

</details>

---

## 🤖 Model Context Protocol (MCP)

Expose **53 typed GPU, 3D Studio, transfer, job, vault, and batch tools** directly to **Claude Desktop**, **Cursor**, or **Antigravity**:

```json
{
  "mcpServers": {
    "molab": {
      "command": "molab",
      "args": ["mcp"]
    }
  }
}
```

<details>
<summary><b>📋 Full List of All 53 MCP Tools (`src/molab_cli/mcp.py`)</b></summary>

| Domain | Exposed MCP Tools |
| :--- | :--- |
| **Diagnostics & Discovery** | `molab_doctor`, `molab_capabilities`, `molab_list_pods`, `molab_get_free_pod`, `molab_gpu_telemetry`, `molab_usage`, `molab_remote_environment`, `molab_get_connections`, `molab_get_thumbnail`, `molab_service_status` |
| **3D Studio & Blender OPTIX** | `molab_3d_doctor`, `molab_3d_inspect`, `molab_3d_render`, `molab_3d_convert` |
| **Execution & Kernel** | `molab_execute`, `molab_kernel_eval`, `molab_kernel_status`, `molab_kernel_restart`, `molab_kernel_interrupt`, `molab_pkg_list`, `molab_run_workload`, `molab_export_notebook` |
| **Files & Cloud Storage** | `molab_push_file`, `molab_pull_file`, `molab_sync_directory`, `molab_file_list`, `molab_file_details`, `molab_file_search`, `molab_storage_backup`, `molab_storage_restore`, `molab_storage_hf_pull` |
| **Jobs & Batch DAGs** | `molab_job_submit`, `molab_job_status`, `molab_job_logs`, `molab_job_wait`, `molab_job_cancel`, `molab_batch_validate`, `molab_batch_submit`, `molab_batch_status`, `molab_batch_cancel` |
| **Permanence & Snapshots** | `molab_make_permanent`, `molab_keepalive_start`, `molab_keepalive_stop`, `molab_keepalive_status`, `molab_vault_pack`, `molab_vault_unpack`, `molab_vault_inspect`, `molab_snapshot_create`, `molab_snapshot_restore`, `molab_snapshot_list` |
| **Community Gallery** | `molab_gallery_list`, `molab_gallery_search`, `molab_gallery_info` |

</details>

---

## 🐍 Typed Python SDK

```python
from molab_cli.sdk import MoLabSDK

sdk = MoLabSDK()
pod = sdk.get_free_pod()
if not pod:
    raise RuntimeError("No idle Blackwell pod available")

# Arm anti-idle permanence + vault protection
pod.make_permanent(interval=120, auto_pack=True)

# Probe Blender 5.0 OPTIX readiness, sync via HTTP tar-batch, render & pull outputs
if not pod.probe_3d().get("ready"):
    pod.setup_3d()

result = pod.studio_render(
    local_dir="./examples/3d_studio/cnc_mechanism",
    remote_dir="/workspace/cnc_mechanism",
    entry_script="build_mechanism.py",
    mode="final",
    out_local_dir="./renders_final",
    auto_sheet=True,
)
```

---

## 🔬 Hardware Specifications

| Spec | Provisioned CoreWeave Cloud Pod |
| :--- | :--- |
| **GPU Accelerator** | **NVIDIA RTX PRO 6000 Blackwell Server Edition** |
| **Memory** | **94.97 GB GDDR7 VRAM** (`97,251 MB`, `sm_120`, Architecture 12.0) |
| **Compute Units** | `188` Streaming Multiprocessors (SMs) |
| **Host Compute** | `160.0 GiB` RAM &bull; `20` vCPUs (`x86_64`) |
| **GPU Software Stack** | CUDA `13.x`, PyTorch `2.11+`, Blender `5.0.0` (OPTIX), Natron `2.5.0` (`580` OFX nodes), FFmpeg `7.x` |
| **Client Footprint** | **0 Bytes** local storage used for models, caches, or heavy checkpoints |

---

## 📁 Repository Layout

```text
molab-cli/
├── .github/workflows/              # CI matrix (Python 3.10–3.13) & Sentinel tunnel workflow
├── assets/
│   ├── hero.png                    # Custom rebranded Blackwell studio hero banner
│   ├── screenshots/                # Real CLI Rich OLED & Web Control Center screenshots
│   └── showcase/                   # 3D animated reels, storyboards & CAD renders from Blackwell
├── docs/                           # 23 engineering manuals, ADRs, MCP & workload guides
├── examples/
│   ├── pipeline_manifest.json      # Multi-pod DAG batch manifest
│   └── 3d_studio/                  # Reproducible Blender 5.0 OPTIX 3D & 15s film scripts
├── src/molab_cli/
│   ├── commands/                   # 7 modular CLI packages (compute, files, jobs, gateway, agent, system, studio)
│   ├── client.py / backend.py      # Next-Action & Marimo REST/HTTP2/SSE clients + retry backoff
│   ├── studio3d.py / execution.py  # Blender 5 OPTIX Studio, asset audit/convert, detached session runner
│   ├── compat.py / db.py / retry.py# Cross-platform process/SQLite WAL/exponential backoff layers
│   └── web.py / mcp.py / sdk.py    # FastAPI Web Dashboard, 53-tool MCP Server & Python SDK
└── tests/                          # 230 unit & integration tests (pytest)
```

---

## 📚 Documentation Suite

<details>
<summary><b>📖 Explore All 23 Engineering & Operational Guides (`docs/`)</b></summary>

- **Core Architecture & UX:** [USER_GUIDE.md](docs/USER_GUIDE.md) &bull; [CLI_REFERENCE.md](docs/CLI_REFERENCE.md) &bull; [UI_AND_UX.md](docs/UI_AND_UX.md) &bull; [ARCHITECTURE.md](docs/ARCHITECTURE.md) &bull; [STATE_MANAGEMENT.md](docs/STATE_MANAGEMENT.md) &bull; [ERROR_HANDLING.md](docs/ERROR_HANDLING.md) &bull; [TESTING.md](docs/TESTING.md) &bull; [DECISIONS.md](docs/DECISIONS.md)
- **Inference, Gateways & Security:** [QUICKSTART_NON_TECH.md](docs/QUICKSTART_NON_TECH.md) &bull; [MODEL_CATALOG_CONFIGS.md](docs/MODEL_CATALOG_CONFIGS.md) &bull; [INFERENCE_ENGINE_OPTIMIZATION.md](docs/INFERENCE_ENGINE_OPTIMIZATION.md) &bull; [TUNNELING_AND_INGRESS.md](docs/TUNNELING_AND_INGRESS.md) &bull; [GATEWAY_AND_SECURITY.md](docs/GATEWAY_AND_SECURITY.md)
- **SDK, MCP & Automation:** [API_REFERENCE.md](docs/API_REFERENCE.md) &bull; [MCP_GUIDE.md](docs/MCP_GUIDE.md) &bull; [PERMANENCE_GUIDE.md](docs/PERMANENCE_GUIDE.md) &bull; [BATCH_ORCHESTRATION.md](docs/BATCH_ORCHESTRATION.md) &bull; [WORKLOAD_COOKBOOK.md](docs/WORKLOAD_COOKBOOK.md) &bull; [AGENT_GUIDE.md](docs/AGENT_GUIDE.md) &bull; [SESSION_HANDOFF.md](docs/SESSION_HANDOFF.md) &bull; [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) &bull; [BUG_AUDIT.md](docs/BUG_AUDIT.md)

</details>

---

## 📄 License

MIT License &mdash; Copyright &copy; 2026 [TG Habib](https://github.com/The-habib). See [LICENSE](LICENSE).
