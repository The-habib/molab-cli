"""
Reproducible Cloud 3D Rendering Example using MoLab SDK (`MoLabSDK` / `Pod`).
Probes Blender OPTIX readiness, delta-syncs modular scripts cleanly,
runs Cycles OPTIX with unbuffered HTTP log streaming, and pulls finished renders & GLBs.
"""

from pathlib import Path
from molab_cli.sdk import MoLabSDK


def render_on_blackwell(local_project_dir: str, remote_dir: str, entry_script: str, out_local_dir: str):
    sdk = MoLabSDK()
    pod = sdk.get_free_pod()
    if not pod:
        raise RuntimeError("No idle Blackwell 96GB pod available. Launch one with: molab create --blackwell")

    print(f"Target Blackwell Pod: {pod.notebook_id}")
    env = pod.probe_3d()
    if not env.get("ready"):
        pod.setup_3d()

    result = pod.studio_render(
        local_dir=local_project_dir,
        remote_dir=remote_dir,
        entry_script=entry_script,
        mode="final",
        out_local_dir=out_local_dir,
        auto_sheet=True,
        on_log=lambda chunk: print(chunk, end="", flush=True),
    )
    print(f"\nCompleted job {result['job']['id']} | Pulled {len(result['pulled'])} file(s)")
    if result.get("sheet"):
        print(f"Studio contact sheet -> {result['sheet']}")
    return result


if __name__ == "__main__":
    # Example: render the precision CNC mechanism still frames or VIKTOR HS-070 studio asset
    render_on_blackwell(
        local_project_dir="./cnc_mechanism",
        remote_dir="/workspace/showcase/cnc_mechanism",
        entry_script="build_mechanism.py",
        out_local_dir="./renders_cnc_final",
    )
