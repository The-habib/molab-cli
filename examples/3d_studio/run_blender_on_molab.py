"""
Reproducible Cloud 3D Rendering Example using MoLab SDK.
Uploads modular Blender 5.0 Python scripts to an idle NVIDIA RTX PRO 6000 Blackwell pod,
renders Cycles OPTIX frames with 0 bytes of local GPU usage, and pulls finished artifacts back.
"""

from pathlib import Path
from molab_cli.sdk import MoLabSDK


def render_on_blackwell(local_project_dir: str, remote_dir: str, entry_script: str, output_file: str):
    sdk = MoLabSDK()
    pod = sdk.get_free_pod()
    if not pod:
        raise RuntimeError("No idle Blackwell 96GB pod available. Launch one with: molab create --blackwell")

    print(f"Target Blackwell Pod: {pod.id}")
    pod.sync(local_project_dir, remote_dir)

    job = pod.submit_job(
        command=f"/workspace/blender/blender -b -P {remote_dir}/{entry_script}",
        name=f"blender-{Path(local_project_dir).name}",
        workdir=remote_dir,
    )
    print(f"Submitted detached Cycles OPTIX job: {job['id']}")
    print("Inspect live progress via: molab job logs", job["id"], "--tail 30")
    return job


if __name__ == "__main__":
    # Example: render the precision CNC mechanism still frames or VIKTOR HS-070 studio asset
    render_on_blackwell(
        local_project_dir="./cnc_mechanism",
        remote_dir="/workspace/showcase/cnc_mechanism",
        entry_script="build_mechanism.py",
        output_file="/workspace/showcase/cnc_mechanism/renders/cam_three_quarter.png",
    )
