"""NeverRender Labs // 4-Stem Vocal-Pocket Mastering Engine.

Client-agnostic, zero-phase dynamic vocal-pocket carving and ITU-R BS.1770-4 /
EBU R128 mastering utility for 4-stem separated mixes (vocals, drums, bass, other).

Usage:
    python master_4stem_vocal_pocket.py --stems-dir <dir> --out <master.wav> \
        [--target-lufs -13.2] [--ceiling -1.0] [--vox-gain 1.8] \
        [--duck-other-db -2.5] [--duck-drums-db -1.1] \
        [--chorus-boost "45.5:75.5:1.2,119.5:151.0:1.3"] [--spectrogram <out.png>]
"""

import argparse
import glob
import math
import os
import re
import subprocess
import sys
import numpy as np

SR = 48000


def db2lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def find_stem(stems_dir: str, role: str) -> str:
    exts = ("wav", "flac", "m4a", "mp3", "ogg", "aiff")
    for ext in exts:
        matches = glob.glob(os.path.join(stems_dir, f"*{role}*.{ext}"))
        if matches:
            return matches[0]
    raise FileNotFoundError(f"Could not find '{role}' stem inside: {stems_dir}")


def run_ffmpeg_filter_to_f32(in_path: str, af_chain: str, sr: int = SR) -> np.ndarray:
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", in_path, "-vn",
        "-af", af_chain,
        "-f", "f32le", "-acodec", "pcm_f32le", "-ar", str(sr), "-ac", "2", "pipe:1",
    ]
    raw = subprocess.check_output(cmd)
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64).reshape(-1, 2)


def measure_ebur128(wav_path: str):
    cmd = [
        "ffmpeg", "-hide_banner", "-i", wav_path,
        "-af", "ebur128=peak=true", "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    txt = proc.stderr
    summary = txt.split("Summary:")[-1] if "Summary:" in txt else txt
    m_i = re.findall(r"I:\s*([-\d.]+)\s*LUFS", summary)
    m_lra = re.findall(r"LRA:\s*([-\d.]+)\s*LU", summary)
    m_tp = re.findall(r"Peak:\s*([-\d.]+)\s*dBFS", summary)
    return (
        float(m_i[-1]) if m_i else None,
        float(m_lra[-1]) if m_lra else None,
        float(m_tp[-1]) if m_tp else None,
    )


def fft_bandpass(stereo: np.ndarray, f_low: float, f_high: float, sr: int = SR, trans_hz: float = 150.0) -> np.ndarray:
    """Zero-phase raised-cosine band splitter (band + complement == original)."""
    n = len(stereo)
    nfft = 1 << (n - 1).bit_length()
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    mask = np.zeros_like(freqs)
    lo0, lo1 = max(0.0, f_low - trans_hz), f_low + trans_hz
    hi0, hi1 = f_high - trans_hz, min(sr / 2.0, f_high + trans_hz)
    mask[(freqs >= lo1) & (freqs <= hi0)] = 1.0
    r_lo = (freqs >= lo0) & (freqs < lo1)
    mask[r_lo] = 0.5 * (1.0 - np.cos(np.pi * (freqs[r_lo] - lo0) / (lo1 - lo0)))
    r_hi = (freqs > hi0) & (freqs <= hi1)
    mask[r_hi] = 0.5 * (1.0 + np.cos(np.pi * (freqs[r_hi] - hi0) / (hi1 - hi0)))

    out = np.empty_like(stereo)
    for ch in range(2):
        X = np.fft.rfft(stereo[:, ch], n=nfft)
        out[:, ch] = np.fft.irfft(X * mask, n=nfft)[:n]
    return out


def smooth_envelope(sig_mono: np.ndarray, sr: int = SR, attack_ms: float = 15.0, release_ms: float = 180.0) -> np.ndarray:
    step = 64
    n = len(sig_mono)
    n_blk = n // step
    blocks = sig_mono[: n_blk * step].reshape(n_blk, step)
    rms_blk = np.sqrt(np.mean(blocks ** 2, axis=1) + 1e-12)
    dt = step / sr
    a_att = math.exp(-dt / (attack_ms / 1000.0))
    a_rel = math.exp(-dt / (release_ms / 1000.0))
    env = np.empty(n_blk, dtype=np.float64)
    val = 0.0
    for i in range(n_blk):
        x = rms_blk[i]
        val = a_att * val + (1.0 - a_att) * x if x > val else a_rel * val + (1.0 - a_rel) * x
        env[i] = val
    xp = np.arange(n_blk) * step + step * 0.5
    return np.interp(np.arange(n), xp, env)


def make_automation_curve(n: int, sr: int, segments) -> np.ndarray:
    gain_db = np.zeros(n, dtype=np.float64)
    t = np.arange(n, dtype=np.float64) / sr
    for t0, t1, db, ramp in segments:
        w = np.zeros(n, dtype=np.float64)
        w[(t >= t0) & (t <= t1)] = 1.0
        up = (t >= t0 - ramp) & (t < t0)
        w[up] = 0.5 * (1.0 - np.cos(np.pi * (t[up] - (t0 - ramp)) / ramp))
        dn = (t > t1) & (t <= t1 + ramp)
        w[dn] = 0.5 * (1.0 + np.cos(np.pi * (t[dn] - t1) / ramp))
        gain_db += w * db
    return db2lin(gain_db)


def parse_boost_segments(spec: str):
    if not spec:
        return []
    segs = []
    for item in spec.split(","):
        parts = [p.strip() for p in item.split(":") if p.strip()]
        if len(parts) == 3:
            segs.append((float(parts[0]), float(parts[1]), float(parts[2]), 0.8))
        elif len(parts) == 4:
            segs.append((float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3])))
    return segs


def master_stems(args):
    p_vox = find_stem(args.stems_dir, "vocal")
    p_drums = find_stem(args.stems_dir, "drum")
    p_bass = find_stem(args.stems_dir, "bass")
    p_other = find_stem(args.stems_dir, "other")

    af_drums = (
        "highpass=f=28:p=2,"
        "equalizer=f=58:t=q:w=1.2:g=1.5,"
        "equalizer=f=250:t=q:w=1.5:g=-2.2,"
        "equalizer=f=2800:t=q:w=1.3:g=-1.2,"
        "equalizer=f=7500:t=q:w=1.0:g=1.6,"
        "acompressor=threshold=-14dB:ratio=2.2:attack=15:release=90:knee=3:makeup=1.15"
    )
    af_bass = (
        "highpass=f=26:p=2,"
        "equalizer=f=54:t=q:w=1.3:g=2.0,"
        "equalizer=f=185:t=q:w=1.5:g=-2.4,"
        "equalizer=f=750:t=q:w=1.6:g=1.0,"
        "acompressor=threshold=-18dB:ratio=3.0:attack=8:release=75:knee=3:makeup=1.15"
    )
    af_other = (
        "highpass=f=110:p=2,"
        "equalizer=f=320:t=q:w=1.4:g=-2.0,"
        "equalizer=f=5500:t=q:w=1.1:g=1.4,"
        "stereotools=mlev=0.90:slev=1.18"
    )
    af_vox = (
        "highpass=f=85:p=2,"
        "equalizer=f=210:t=q:w=1.5:g=-1.6,"
        "equalizer=f=900:t=q:w=1.3:g=1.8,"
        "equalizer=f=2700:t=q:w=1.3:g=2.8,"
        "equalizer=f=5200:t=q:w=1.2:g=1.8,"
        "equalizer=f=7400:t=q:w=2.4:g=-1.2,"
        "acompressor=threshold=-16dB:ratio=3.8:attack=4:release=45:knee=3:makeup=1.25,"
        "acompressor=threshold=-23dB:ratio=2.2:attack=18:release=140:knee=4:makeup=1.25"
    )

    drums = run_ffmpeg_filter_to_f32(p_drums, af_drums)
    bass = run_ffmpeg_filter_to_f32(p_bass, af_bass)
    other = run_ffmpeg_filter_to_f32(p_other, af_other)
    vox = run_ffmpeg_filter_to_f32(p_vox, af_vox)

    n = min(len(drums), len(bass), len(other), len(vox))
    drums, bass, other, vox = drums[:n], bass[:n], other[:n], vox[:n]

    vox_mono = 0.5 * (vox[:, 0] + vox[:, 1])
    vox_env = smooth_envelope(vox_mono, sr=SR)
    env_db = 20.0 * np.log10(vox_env + 1e-12)
    activity = np.clip((env_db - (-34.0)) / 18.0, 0.0, 1.0) ** 1.15

    other_mid = fft_bandpass(other, 800.0, 4800.0, sr=SR, trans_hz=150.0)
    other_carved = ((other - other_mid) + other_mid * db2lin(args.duck_other_db * activity)[:, None]) * db2lin(-0.5 * activity)[:, None]

    drums_mid = fft_bandpass(drums, 1200.0, 4000.0, sr=SR, trans_hz=180.0)
    drums_carved = (drums - drums_mid) + drums_mid * db2lin(args.duck_drums_db * activity)[:, None]

    segs = parse_boost_segments(args.chorus_boost)
    vox_auto = make_automation_curve(n, SR, segs)[:, None] if segs else 1.0

    mix = (
        vox * (db2lin(args.vox_gain) * vox_auto)
        + drums_carved * db2lin(-0.5)
        + bass * db2lin(-0.4)
        + other_carved * db2lin(-0.3)
    )
    mix -= np.mean(mix, axis=0, keepdims=True)
    mix_norm = mix * (db2lin(-3.0) / (np.max(np.abs(mix)) + 1e-12))
    raw_bytes = mix_norm.astype(np.float32).tobytes()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    limit_lin = db2lin(args.ceiling)
    drive_db = 3.0
    lufs = lra = tp = None
    for _ in range(3):
        drive_db = float(np.clip(drive_db, -6.0, 12.0))
        af_master = (
            "highpass=f=24:p=2,"
            f"lowpass=f={int(args.lowpass_hz)}:p=2,"
            "acompressor=threshold=-11dB:ratio=1.75:attack=22:release=100:knee=4:makeup=1,"
            f"volume={db2lin(drive_db):.6f},"
            f"alimiter=level_in=1:level_out=1:limit={limit_lin:.6f}:attack=5:release=50:asc=1:level=disabled"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0",
                "-af", af_master, "-c:a", "pcm_s24le", "-ar", str(SR), args.out,
            ],
            input=raw_bytes,
            check=True,
        )
        lufs, lra, tp = measure_ebur128(args.out)
        if lufs is not None:
            err = args.target_lufs - lufs
            if abs(err) < 0.15:
                break
            drive_db += err * 1.05

    if tp is not None and tp > args.ceiling + 0.05:
        trim = args.ceiling - tp
        tmp_wav = args.out + ".tmp.wav"
        os.replace(args.out, tmp_wav)
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", tmp_wav, "-af", f"volume={db2lin(trim):.6f}",
                "-c:a", "pcm_s24le", "-ar", str(SR), args.out,
            ],
            check=True,
        )
        os.remove(tmp_wav)
        lufs, lra, tp = measure_ebur128(args.out)

    if args.spectrogram:
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", args.out,
                "-lavfi", "showspectrumpic=s=1600x700:mode=combined:color=magma:scale=log:fscale=lin:legend=1:gain=1",
                args.spectrogram,
            ],
            check=True,
        )

    print(f"Mastered: {args.out}")
    print(f"Telemetry: {lufs:.2f} LUFS | LRA {lra:.2f} LU | True Peak {tp:+.2f} dBTP")


def main():
    p = argparse.ArgumentParser(description="NeverRender Labs 4-Stem Vocal-Pocket Mastering Engine")
    p.add_argument("--stems-dir", required=True, help="Directory containing vocals/drums/bass/other stems")
    p.add_argument("--out", required=True, help="Output 48 kHz 24-bit WAV path")
    p.add_argument("--target-lufs", type=float, default=-13.2)
    p.add_argument("--ceiling", type=float, default=-1.0)
    p.add_argument("--vox-gain", type=float, default=1.8)
    p.add_argument("--duck-other-db", type=float, default=-2.5)
    p.add_argument("--duck-drums-db", type=float, default=-1.1)
    p.add_argument("--lowpass-hz", type=float, default=16200.0)
    p.add_argument("--chorus-boost", default="", help="Comma-separated start:end:db[:ramp] segments in seconds")
    p.add_argument("--spectrogram", default="", help="Optional Magma spectrogram PNG output path")
    master_stems(p.parse_args())


if __name__ == "__main__":
    main()
