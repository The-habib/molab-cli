# 3D Studio & Cloud Rendering Examples (NVIDIA RTX PRO 6000 Blackwell)

Every script in this directory builds and renders directly inside a headless **MoLab 96GB Blackwell pod** using **Blender 5.0.1 (`OPTIX` GPU)** with zero local GPU hardware or local checkpoint storage.

## Included Production Projects

| Directory | Showcase Asset | Entry Script | Verified Output |
| :--- | :--- | :--- | :--- |
| [`viktor_hs070_film/`](viktor_hs070_film/) | **VIKTOR HS-070 — 15s Studio Animated Film** | `build_horse_film.py` | 360 frames @ `1920x1080` (`~6.3s/f`), analytical 2-link IK, volumetric fog, `48 kHz` SFX WAV |
| [`viktor_hs070/`](viktor_hs070/) | **VIKTOR HS-070 — Articulated Robotic Horse CAD** | `build_horse_master.py` | 9 `128`-sample OPTIX stills, packed `.blend`, `.glb`, 120-frame turntable |
| [`cnc_mechanism/`](cnc_mechanism/) | **Precision CNC Springs & Actuators** | `build_mechanism.py` / `animate_film.py` | Macro stainless steel assembly + animated kinetic loop |
| [`shakyamuni_character/`](shakyamuni_character/) | **Stylized Character Sculpt (`Hunyuan3D-2` + Procedural PBR)** | `build_hy3d_master_v4.py` | 96GB Blackwell AI base sculpt + custom procedural hair, drapery, mala beads, sneakers |

## Running Any 3D Workflow via First-Class `molab 3d` Commands

```bash
# 1. Verify pod GPU/OPTIX/FFmpeg readiness (auto-provisions Blender 5.0.1 if missing)
molab 3d doctor
molab 3d setup

# 2. Scaffold a brand-new studio project wired to MOLAB_3D_* env vars
molab 3d init ./my_prop

# 3. Run a fast 2-second Matte Clay LookDev or Draft render with unbuffered HTTP log streaming & contact sheet
molab 3d render -p ./cnc_mechanism -e build_mechanism.py --mode clay -o ./renders_clay --sheet
molab 3d render -p ./cnc_mechanism -e build_mechanism.py --mode final -o ./renders_final --sheet

# 4. Auto-shoot ANY standalone .glb/.blend/.obj/.fbx asset without writing Blender scripts
molab 3d render -a ./model.glb --mode final -o ./renders_auto --sheet --reference ./concept.jpg

# 5. Audit geometry spikes, non-manifold topology, negative scales, missing UVs & textures
molab 3d inspect /workspace/model.blend --json

# 6. Convert, decimate & ground assets cleanly, render 360° turntables & encode H.264/GIF
molab 3d convert ./highpoly.blend -o ./game_ready.glb --decimate 0.25 --center-ground --recalc-normals
molab 3d turntable /workspace/model.blend --frames 96 --samples 56 --pull ./turntable_360.mp4
molab 3d video info ./turntable_360.mp4 --json
molab 3d video encode ./turntable_360.mp4 -o ./preview.gif --fps 20 --width 640 --gif
```

See [`run_blender_on_molab.py`](run_blender_on_molab.py) for an end-to-end Python `MoLabSDK` automation script.
