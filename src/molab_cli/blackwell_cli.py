"""
Blackwell CLI: High-Performance CLI for NVIDIA RTX PRO 6000 Blackwell (96GB VRAM) on MoLab.
Dedicated interface for cloud GPU compute, dataset ingestion, and model training.
"""

import sys
import os
import click
import base64
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from molab_cli.sdk import MoLabSDK, Pod

console = Console()

def get_sdk():
    try:
        return MoLabSDK()
    except Exception as e:
        console.print(f"[bold red]Failed to initialize MoLab SDK:[/bold red] {e}")
        sys.exit(1)

DEFAULT_ACTIVE_POD = os.environ.get("MOLAB_POD_ID", "")


def resolve_pod_id(sdk: MoLabSDK, notebook_id: str = None) -> str:
    if notebook_id:
        return notebook_id if notebook_id.startswith("nb_") else f"nb_{notebook_id}"

    try:
        pods = sdk.list_pods()
        blackwell_pods = [p for p in pods if "rtx" in str(p.get("gpu", "")).lower() or "6000" in str(p.get("gpu", "")).lower() or p.get("gpu") == "rtxp6000"]
        for p in blackwell_pods:
            if p.get("is_running"):
                return p["id"]
        if blackwell_pods:
            return blackwell_pods[0]["id"]
        if pods:
            return pods[0]["id"]
    except Exception as e:
        if DEFAULT_ACTIVE_POD:
            console.print(f"[yellow]Warning: list_pods failed ({e}), falling back to MOLAB_POD_ID={DEFAULT_ACTIVE_POD}[/yellow]")
            return DEFAULT_ACTIVE_POD
        raise click.ClickException(f"Failed to list pods ({e}); pass --pod <id> or set MOLAB_POD_ID.")

    if DEFAULT_ACTIVE_POD:
        return DEFAULT_ACTIVE_POD
    raise click.ClickException("No active pods found; run 'molab create --blackwell' or pass --pod <id>.")

def push_file_to_pod(pod_obj: Pod, local_path: str, remote_path: str) -> bool:
    """Directly pushes a file into the pod using reliable chunked base64 stream."""
    remote_path = remote_path.replace("\\", "/")
    CHUNK_SIZE = 64 * 1024 # 64 KB chunks
    
    with open(local_path, "rb") as f:
        file_bytes = f.read()
        
    # Clear / create destination
    init_cmd = f"python3 -c \"import pathlib; p = pathlib.Path('{remote_path}'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b'')\""
    pod_obj.execute(init_cmd)
    
    for i in range(0, len(file_bytes), CHUNK_SIZE):
        chunk = file_bytes[i:i + CHUNK_SIZE]
        b64_chunk = base64.b64encode(chunk).decode("ascii")
        append_cmd = f"python3 -c \"import base64, pathlib; p = pathlib.Path('{remote_path}'); p.open('ab').write(base64.b64decode('{b64_chunk}'))\""
        res = pod_obj.execute(append_cmd)
        if res.exit_code != 0:
            return False
            
    return True

@click.group()
@click.version_option(version="1.0.0", prog_name="blackwell")
def cli():
    """blackwell: High-Performance CLI for NVIDIA Blackwell 96GB Compute Fabric."""
    pass

@cli.command("status")
def status():
    """Audit MoLab session and all NVIDIA Blackwell 96GB compute pods."""
    sdk = get_sdk()
    pods = sdk.list_pods()
    
    table = Table(title="NVIDIA RTX PRO 6000 Blackwell (96GB VRAM) Pods", border_style="bright_blue")
    table.add_column("Status", justify="center")
    table.add_column("Notebook ID", style="cyan")
    table.add_column("Title", style="white")
    table.add_column("Hardware Architecture", style="green")
    table.add_column("VRAM Allocation", justify="right", style="magenta")
    
    for p in pods:
        is_run = p.get("is_running", False)
        st_icon = "[green]● ONLINE[/green]" if is_run else "[yellow]⚪ READY[/yellow]"
        gpu = p.get("gpu", "rtxp6000")
        vram = "96 GB (97,887 MiB)" if "6000" in gpu or "rtx" in gpu else "Standard"
        table.add_row(st_icon, p.get("id"), p.get("title", "Untitled"), "NVIDIA Blackwell Server Edition", vram)
        
    console.print(table)
    console.print("\n[dim]Commands: blackwell gpu | blackwell exec <cmd> | blackwell train <script>[/dim]")

@cli.command("gpu")
@click.argument("pod_id", required=False)
def gpu(pod_id: str = None):
    """Query live telemetry from the 96GB Blackwell GPU inside the pod."""
    sdk = get_sdk()
    target_id = resolve_pod_id(sdk, pod_id)
    console.print(f"[bold cyan]Connecting to Blackwell pod:[/bold cyan] {target_id}")
    
    pod = Pod(target_id, client=sdk.client)
    res = pod.execute("nvidia-smi")
    if res.exit_code == 0:
        console.print(Panel(res.stdout.strip(), title=f"NVIDIA RTX PRO 6000 Blackwell (96GB) Telemetry - {target_id}", border_style="green"))
    else:
        console.print(f"[bold red]Failed to retrieve GPU telemetry:[/bold red] {res.stderr}")

@cli.command("exec")
@click.argument("command", nargs=-1, required=True)
@click.option("--pod", "-p", help="Target notebook ID")
@click.option("--timeout", "-t", default=300.0, help="Execution timeout in seconds")
def execute(command, pod, timeout):
    """Execute a bash or python command directly inside the Blackwell container."""
    sdk = get_sdk()
    target_id = resolve_pod_id(sdk, pod)
    full_cmd = " ".join(command)
    
    console.print(f"[bold blue]Executing on Blackwell ({target_id}):[/bold blue] [white]{full_cmd}[/white]")
    pod_obj = Pod(target_id, client=sdk.client)
    
    res = pod_obj.execute(full_cmd, timeout=timeout)
    if res.stdout:
        console.print(res.stdout, end="")
    if res.stderr and res.exit_code != 0:
        console.print(f"[bold red]{res.stderr}[/bold red]", end="")
        
    sys.exit(res.exit_code)

@cli.command("create")
@click.option("--title", "-t", default="Mirakkel-Blackwell-Trainer", help="Title for the notebook")
@click.option("--cpu", default=4, help="CPU cores (default: 4)")
@click.option("--memory", default=32, help="RAM in GiB (default: 32)")
def create(title, cpu, memory):
    """Provision a new cloud sandbox with an NVIDIA RTX PRO 6000 Blackwell GPU."""
    sdk = get_sdk()
    with Progress(SpinnerColumn(), TextColumn("[bold green]Provisioning 96GB Blackwell GPU sandbox..."), console=console) as progress:
        task = progress.add_task("provision", total=None)
        res = sdk.client.create_notebook(gpu="rtxp6000", cpu=cpu, memory=memory, gpu_count=1)
        
    nb_id = res.get("id") if isinstance(res, dict) else (res if isinstance(res, str) else str(res))
    console.print(Panel(
        f"[bold green]Successfully provisioned 96GB Blackwell GPU Pod![/bold green]\n\n"
        f"• Notebook ID: [bold cyan]{nb_id}[/bold cyan]\n"
        f"• Accelerator: [bold green]NVIDIA RTX PRO 6000 Blackwell (96GB VRAM)[/bold green]\n"
        f"• CPU / RAM: {cpu} Cores / {memory} GiB\n"
        f"• Web URL: https://molab.marimo.io/notebooks/{nb_id}",
        title="Blackwell Pod Ready",
        border_style="bright_green"
    ))

@cli.command("sync")
@click.argument("local_path", type=click.Path(exists=True))
@click.argument("remote_path", default="/workspace/dataset")
@click.option("--pod", "-p", help="Target notebook ID")
def sync_data(local_path, remote_path, pod):
    """Synchronize local dataset or files to the remote Blackwell container."""
    sdk = get_sdk()
    target_id = resolve_pod_id(sdk, pod)
    console.print(f"[bold cyan]Syncing {local_path} -> {target_id}:{remote_path}[/bold cyan]")
    
    pod_obj = Pod(target_id, client=sdk.client)
    remote_path = remote_path.replace("\\", "/")
    
    if os.path.isfile(local_path):
        fname = os.path.basename(local_path)
        dest = f"{remote_path}/{fname}" if not remote_path.endswith(fname) else remote_path
        success = push_file_to_pod(pod_obj, local_path, dest)
        if success:
            console.print(f"[bold green]Synced file:[/bold green] {fname}")
        else:
            console.print(f"[bold red]Failed to sync:[/bold red] {fname}")
    else:
        # Walk directory
        count = 0
        for root, _, files in os.walk(local_path):
            for file in files:
                src_file = os.path.join(root, file)
                rel_path = os.path.relpath(src_file, local_path).replace("\\", "/")
                dest_file = f"{remote_path}/{rel_path}"
                console.print(f"  • Uploading {rel_path}...")
                ok = push_file_to_pod(pod_obj, src_file, dest_file)
                if ok:
                    count += 1
                else:
                    console.print(f"[bold red]Failed to sync:[/bold red] {rel_path}")
        console.print(f"[bold green]Successfully synced {count} files to Blackwell pod ({target_id}:{remote_path})![/bold green]")

@cli.command("train")
@click.argument("script_path", type=click.Path(exists=True))
@click.option("--pod", "-p", help="Target notebook ID")
@click.option("--timeout", "-t", default=86400.0, help="Training timeout in seconds (default: 24h)")
def train(script_path, pod, timeout):
    """Upload and launch a PyTorch / HuggingFace training script on the 96GB Blackwell GPU."""
    sdk = get_sdk()
    target_id = resolve_pod_id(sdk, pod)
    script_name = os.path.basename(script_path)
    remote_script = f"/workspace/{script_name}"
    
    console.print(f"[bold green]1. Uploading training script to Blackwell pod ({target_id})...[/bold green]")
    pod_obj = Pod(target_id, client=sdk.client)
    push_file_to_pod(pod_obj, script_path, remote_script)
    
    console.print(f"[bold green]2. Launching training on 96GB Blackwell GPU...[/bold green]")
    console.print(f"[dim]Executing: python3 {remote_script}[/dim]\n")
    
    res = pod_obj.execute(f"python3 {remote_script}", timeout=timeout)
    if res.stdout:
        console.print(res.stdout)
    if res.exit_code != 0:
        console.print(f"[bold red]Training exited with error:[/bold red]\n{res.stderr}")
    else:
        console.print("[bold green]Training successfully finished on Blackwell GPU![/bold green]")
    sys.exit(res.exit_code)

if __name__ == "__main__":
    cli()
