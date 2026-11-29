import json
import math
import os
import wave
import numpy as np


def generate_film_soundtrack(impact_json_path, out_wav_path, duration=15.0, sr=48000):
    """
    Synthesize 48kHz stereo cinematic SFX & industrial atmosphere track synced to exact physics impact timestamps.
    """
    n_samp = int(round(duration * sr))
    t = np.arange(n_samp, dtype=np.float64) / float(sr)
    rng = np.random.default_rng(707)

    L = np.zeros(n_samp, dtype=np.float64)
    R = np.zeros(n_samp, dtype=np.float64)

    def add_mono_stereo(sig_l, sig_r, start_sec):
        i0 = int(round(start_sec * sr))
        if i0 >= n_samp or i0 + len(sig_l) <= 0:
            return
        s0 = max(0, -i0)
        d0 = max(0, i0)
        cnt = min(len(sig_l) - s0, n_samp - d0)
        if cnt > 0:
            L[d0:d0 + cnt] += sig_l[s0:s0 + cnt]
            R[d0:d0 + cnt] += sig_r[s0:s0 + cnt]

    # 1. Atmospheric Hangar Hum -> Open Dawn Runway Wind Bed
    white = rng.standard_normal(n_samp)
    # Simple 1-pole lowpass shaping for deep airy wind & hangar sub
    wind_low = np.zeros(n_samp, dtype=np.float64)
    a_lp = 0.025
    acc = 0.0
    for i in range(n_samp):
        acc = acc * (1.0 - a_lp) + white[i] * a_lp
        wind_low[i] = acc
    open_env = np.clip((t - 2.3) / 2.6, 0.0, 1.0)
    drone = 0.055 * np.sin(2.0 * math.pi * 44.0 * t) + 0.032 * np.sin(2.0 * math.pi * 66.0 * t + 0.4)
    air = (0.04 + 0.16 * open_env) * wind_low
    L += drone + air * (1.0 + 0.08 * np.sin(2.0 * math.pi * 0.25 * t))
    R += drone + air * (1.0 - 0.08 * np.sin(2.0 * math.pi * 0.25 * t))

    # 2. Shot 1 Optical Eye Ignition & Hydraulic Wake-Up (t = 0.62s .. 1.9s)
    tt_ig = np.arange(int(1.25 * sr)) / float(sr)
    f_sweep = 160.0 + 920.0 * (1.0 - np.exp(-tt_ig * 3.8))
    phase_ig = 2.0 * math.pi * np.cumsum(f_sweep) / float(sr)
    env_ig = np.exp(-tt_ig * 2.2) * np.clip(tt_ig / 0.06, 0.0, 1.0)
    chirp = 0.14 * np.sin(phase_ig) * env_ig
    # Mechanical optical aperture snap + neck hydraulic hiss at t=0.80s
    hiss_t = np.arange(int(0.85 * sr)) / float(sr)
    hiss = 0.11 * rng.standard_normal(len(hiss_t)) * np.exp(-hiss_t * 5.0) * np.clip(hiss_t / 0.03, 0.0, 1.0)
    add_mono_stereo(chirp, chirp * 0.85, 0.62)
    add_mono_stereo(hiss * 0.7, hiss * 1.1, 0.82)

    # 3. Heavy Twin Blast Door Lock Release & Hydraulic Parting (t = 2.35s .. 5.45s)
    tt_dr = np.arange(int(3.1 * sr)) / float(sr)
    clunk = 0.36 * np.sin(2.0 * math.pi * 68.0 * tt_dr * np.exp(-tt_dr * 1.2)) * np.exp(-tt_dr * 9.0)
    grind_noise = np.convolve(rng.standard_normal(len(tt_dr)), np.ones(24) / 24.0, mode="same")
    grind_env = np.clip(tt_dr / 0.15, 0.0, 1.0) * np.clip((3.1 - tt_dr) / 0.5, 0.0, 1.0)
    grind = 0.18 * grind_noise * grind_env + clunk
    add_mono_stereo(grind * 1.05, grind * 0.92, 2.38)

    # 4. Exact Physics-Synced Metallic/Rubber Hoof Impacts + Hydraulic Servo Actuations
    if os.path.exists(impact_json_path):
        with open(impact_json_path, "r") as f:
            events = json.load(f)
    else:
        events = []

    for ev in events:
        label, f_hit, x_h, y_h, spd, inten = ev
        t_hit = (f_hit - 1.0) / 24.0
        if t_hit < 0.05 or t_hit >= duration - 0.15:
            continue
        dur_h = 0.24
        nh = int(dur_h * sr)
        th = np.arange(nh, dtype=np.float64) / float(sr)
        # Heavy tarmac thump (85 -> 38 Hz punch) + Titanium cleat metallic transient (680 Hz + crackle)
        thump = 0.42 * inten * np.sin(2.0 * math.pi * (82.0 * np.exp(-th * 16.0) + 34.0) * th) * np.exp(-th * 22.0)
        clack = 0.24 * inten * np.sin(2.0 * math.pi * (620.0 + (45.0 if "F" in label else -35.0)) * th) * np.exp(-th * 58.0)
        spark_grit = 0.14 * inten * rng.standard_normal(nh) * np.exp(-th * 38.0)
        # Quick pre-strike pneumatic cylinder compression puff
        pulse = thump + clack + spark_grit
        pan_l = 1.0 if x_h < 0 else 0.72
        pan_r = 0.72 if x_h < 0 else 1.0
        add_mono_stereo(pulse * pan_l, pulse * pan_r, t_hit)

    # 5. Shot 4 Braking Skid + Hydraulic Decompression + Final Chassis Lock (t = 11.75s .. 14.3s)
    tt_sk = np.arange(int(1.85 * sr)) / float(sr)
    sk_raw = rng.standard_normal(len(tt_sk))
    sk_filt = np.convolve(sk_raw, np.array([1.0, -0.85, 0.25]), mode="same")
    sk_env = np.clip(tt_sk / 0.08, 0.0, 1.0) * np.exp(-tt_sk * 1.45)
    sk_tone = 0.11 * np.sin(2.0 * math.pi * (340.0 - 110.0 * tt_sk / 1.85) * tt_sk) * sk_env
    skid = 0.22 * sk_filt * sk_env + sk_tone
    add_mono_stereo(skid * 0.95, skid * 1.05, 11.82)

    # Final servo vent & heavy stance lock at t = 13.85s
    tt_end = np.arange(int(0.95 * sr)) / float(sr)
    lock_thud = 0.34 * np.sin(2.0 * math.pi * 54.0 * tt_end) * np.exp(-tt_end * 8.5)
    vent = 0.09 * rng.standard_normal(len(tt_end)) * np.exp(-tt_end * 4.5) * np.clip(tt_end / 0.04, 0.0, 1.0)
    add_mono_stereo(lock_thud + vent, lock_thud + vent * 0.9, 13.82)

    # Master Fade & Soft Limiter (-1.2 dB headroom)
    fade_out = np.clip((duration - t) / 0.22, 0.0, 1.0)
    L = np.tanh(L * 1.15) * 0.84 * fade_out
    R = np.tanh(R * 1.15) * 0.84 * fade_out

    stereo = np.stack([L, R], axis=1)
    pcm = np.clip(stereo * 32767.0, -32767.0, 32767.0).astype("<i2")

    os.makedirs(os.path.dirname(os.path.abspath(out_wav_path)), exist_ok=True)
    with wave.open(out_wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    print("AUDIO_BUILT:", out_wav_path, "duration:", duration)
