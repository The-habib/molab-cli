# 3D Studio & Cloud Rendering Examples (NVIDIA RTX PRO 6000 Blackwell)

Every script in this directory builds and renders directly inside a headless **MoLab 96GB Blackwell pod** using **Blender 5.0.0 (`OPTIX` GPU)** with zero local GPU hardware or local checkpoint storage.

## Included Production Projects

| Directory | Showcase Asset | Entry Script | Verified Output |
| :--- | :--- | :--- | :--- |
| [`viktor_hs070_film/`](viktor_hs070_film/) | **VIKTOR HS-070 — 15s Studio Animated Film** | `build_horse_film.py` | 360 frames @ `1920x1080` (`~6.3s/f`), analytical 2-link IK, volumetric fog, `48 kHz` SFX WAV |
| [`viktor_hs070/`](viktor_hs070/) | **VIKTOR HS-070 — Articulated Robotic Horse CAD** | `build_horse_master.py` | 9 `128`-sample OPTIX stills, packed `.blend`, `.glb`, 120-frame turntable |
| [`cnc_mechanism/`](cnc_mechanism/) | **Precision CNC Springs & Actuators** | `build_mechanism.py` / `animate_film.py` | Macro stainless steel assembly + animated kinetic loop |
| [`shakyamuni_character/`](shakyamuni_character/) | **Stylized Character Sculpt (`Hunyuan3D-2` + Procedural PBR)** | `build_hy3d_master_v4.py` | 96GB Blackwell AI base sculpt + custom procedural hair, drapery, mala beads, sneakers |

## Running Any Project via `molab-cli`

```bash
# 1. Provision or locate an idle Blackwell 96GB pod
molab free

# 2. Sync the modular scripts (zero binary bloat uploaded)
molab sync ./examples/3d_studio/cnc_mechanism /workspace/cnc_mechanism

# 3. Execute headless Cycles OPTIX render on the pod (and optionally pull the output)
molab exec <pod_id> "/workspace/blender/blender -b -P /workspace/cnc_mechanism/build_mechanism.py"
```

See [`run_blender_on_molab.py`](run_blender_on_molab.py) for an end-to-end Python `MoLabSDK` automation script.
