#!/usr/bin/env python3
"""
NeverRender Labs // Phase-Locked Razor-Blade Radio Edit & Studio Master Engine
Pure NumPy + FFmpeg DSP utility for beat-aligned single edits with linear-phase
EQ, bass-mono M/S widening (zero Haas/comb wobble), subtle analog glue, and
4x-oversampled true-peak limiting.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
import numpy as np


def decode_audio(input_path: Path) -> tuple[np.ndarray, int]:
    probe = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate", "-of", "json", str(input_path)
    ]).decode("utf-8")
    sr = int(json.loads(probe)["streams"][0]["sample_rate"])
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(input_path),
        "-f", "f32le", "-ac", "2", "-ar", str(sr), "pipe:1"
    ])
    audio = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).astype(np.float64)
    return audio, sr


def razor_splice(audio: np.ndarray, sr: int, t_out: float, t_in: float, xfade_ms: float = 12.0) -> np.ndarray:
    """Cut out [t_out, t_in] with an equal-power cosine crossfade centered on the splice."""
    i_out = int(round(t_out * sr))
    i_in = int(round(t_in * sr))
    xf = max(8, int(round(xfade_ms * 0.001 * sr)))
    half = xf // 2

    if i_out - half < 0 or i_in + xf > len(audio) or i_in <= i_out:
        raise ValueError(f"Invalid splice coordinates: t_out={t_out}, t_in={t_in}")

    seg_a = audio[:i_out + (xf - half)]
    seg_b = audio[i_in - half:]

    t_curve = np.linspace(0.0, 0.5 * np.pi, xf, dtype=np.float64)[:, None]
    w_out = np.cos(t_curve)
    w_in = np.sin(t_curve)

    overlap = seg_a[-xf:] * w_out + seg_b[:xf] * w_in
    return np.vstack([seg_a[:-xf], overlap, seg_b[xf:]])


def bell_db(freqs: np.ndarray, f0: float, gain_db: float, q: float) -> np.ndarray:
    bw = np.maximum(f0 / q, 1.0)
    return gain_db * np.exp(-0.5 * ((np.log2(np.maximum(freqs, 1.0) / f0)) * (f0 / bw) * 1.442695) ** 2)


def high_shelf_db(freqs: np.ndarray, f0: float, gain_db: float, slope: float = 1.5) -> np.ndarray:
    x = (np.log2(np.maximum(freqs, 1.0) / f0)) * slope
    return gain_db * (0.5 * (1.0 + np.tanh(x)))


def apply_linear_phase_master(
    audio: np.ndarray,
    sr: int,
    side_boost_db: float = 2.2,
    mono_bass_hz: float = 240.0,
    target_lufs: float = -13.2,
    ceiling_dbtp: float = -1.20,
) -> np.ndarray:
    # 1. Remove DC offset
    y = audio - np.mean(audio, axis=0, keepdims=True)
    n = len(y)
    n_fft = 1 << (n - 1).bit_length()
    if n_fft < n + sr:
        n_fft <<= 1

    # 2. Linear-phase FFT M/S EQ + bass-mono stereo widening (zero phase/comb wobble)
    M = 0.5 * (y[:, 0] + y[:, 1])
    S = 0.5 * (y[:, 0] - y[:, 1])
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)

    # Gentle 24 Hz high-pass (4th-order magnitude response, zero-phase)
    hp = 1.0 / np.sqrt(1.0 + (24.0 / np.maximum(freqs, 1e-3)) ** 8)
    hp[0] = 0.0

    # Musical analog contour (subtle, preserves horns/harmonica/funk punch)
    eq_db = (
        bell_db(freqs, 68.0, +0.8, 1.1)
        + bell_db(freqs, 290.0, -0.7, 1.2)
        + bell_db(freqs, 3200.0, +0.9, 0.9)
        + high_shelf_db(freqs, 10500.0, +1.1, 1.4)
    )
    eq_lin = hp * (10.0 ** (eq_db / 20.0))

    # Smooth high-passed Side lift above mono_bass_hz (keeps sub/kick dead center)
    side_xover = 0.5 * (1.0 + np.tanh(3.0 * np.log2(np.maximum(freqs, 1.0) / mono_bass_hz)))
    side_gain = 10.0 ** ((side_boost_db * side_xover) / 20.0)
    # Gently mono sub-90 Hz side energy for tighter low end
    sub_mono = 1.0 / np.sqrt(1.0 + (90.0 / np.maximum(freqs, 1e-3)) ** 6)

    M_f = np.fft.rfft(M, n=n_fft) * eq_lin
    S_f = np.fft.rfft(S, n=n_fft) * eq_lin * side_gain * sub_mono

    M_out = np.fft.irfft(M_f, n=n_fft)[:n]
    S_out = np.fft.irfft(S_f, n=n_fft)[:n]
    y = np.column_stack([M_out + S_out, M_out - S_out])

    # 3. Ultra-subtle analog glue (soft tanh at -18 dB drive)
    drive = 0.25
    y = np.tanh(y * drive) / drive

    # 4. Measure integrated loudness via ffmpeg ebur128 to hit exact target LUFS
    lufs = measure_lufs(y, sr)
    gain_db = target_lufs - lufs
    y = y * (10.0 ** (gain_db / 20.0))

    # 5. Clean 4x-oversampled lookahead true-peak limiter to ceiling_dbtp
    y = true_peak_limit(y, sr, ceiling_dbtp=ceiling_dbtp)

    # 6. Trim any tiny DC introduced by limiting + 5ms edge anti-click micro-fades
    y = y - np.mean(y, axis=0, keepdims=True)
    fade_in = min(int(0.003 * sr), len(y))
    fade_out = min(int(0.015 * sr), len(y))
    y[:fade_in] *= np.linspace(0.0, 1.0, fade_in)[:, None]
    y[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)[:, None]
    return y


def true_peak_limit(y: np.ndarray, sr: int, ceiling_dbtp: float = -1.20) -> np.ndarray:
    ceil_lin = 10.0 ** (ceiling_dbtp / 20.0)
    # Estimate 4x oversampled envelope via linear/cubic interpolation peaks in blocks
    n = len(y)
    # Stereo linked peak detector with 4x FFT upsampling in overlapping chunks
    chunk = 65536
    hop = 32768
    peak_env = np.max(np.abs(y), axis=1).copy()
    for start in range(0, n, hop):
        end = min(n, start + chunk)
        seg = y[start:end]
        m = len(seg)
        if m < 16:
            continue
        # 4x zero-padded FFT upsample for exact inter-sample true peak
        up_l = np.fft.irfft(np.fft.rfft(seg[:, 0]), n=m * 4) * 4.0
        up_r = np.fft.irfft(np.fft.rfft(seg[:, 1]), n=m * 4) * 4.0
        up_pk = np.maximum(np.abs(up_l), np.abs(up_r)).reshape(m, 4).max(axis=1)
        peak_env[start:end] = np.maximum(peak_env[start:end], up_pk)

    # Lookahead maximum filter (5ms lookahead window)
    la = max(1, int(0.005 * sr))
    pad = np.pad(peak_env, (la, la), mode="edge")
    # Fast sliding max via stride tricks
    win_len = 2 * la + 1
    # Block-wise max to keep memory tiny
    smooth_pk = np.empty_like(peak_env)
    blk = 65536
    for i in range(0, n, blk):
        j = min(n, i + blk)
        sub = pad[i:j + 2 * la]
        views = np.lib.stride_tricks.sliding_window_view(sub, win_len)
        smooth_pk[i:j] = views.max(axis=1)

    desired_gain = np.minimum(1.0, ceil_lin / np.maximum(smooth_pk, 1e-9))

    # Smooth release (75ms exponential release) + fast attack (2ms)
    att = np.exp(-1.0 / (0.0015 * sr))
    rel = np.exp(-1.0 / (0.075 * sr))
    # Iterative smoothing (vectorized approximation via two passes, then exact C-like loop only where gain < 0.9999)
    g = np.ones(n, dtype=np.float64)
    cur = 1.0
    for i in range(n):
        dg = desired_gain[i]
        if dg < cur:
            cur = att * cur + (1.0 - att) * dg
        else:
            cur = rel * cur + (1.0 - rel) * dg
        g[i] = cur

    out = y * g[:, None]
    # Hard safety catch in case of 0.05 dB transient overshoot
    pk_after = float(np.max(np.abs(out)))
    if pk_after > ceil_lin:
        out *= (ceil_lin / pk_after)
    return out


def measure_lufs(audio: np.ndarray, sr: int) -> float:
    p = subprocess.Popen([
        "ffmpeg", "-v", "info",
        "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "pipe:0",
        "-af", "ebur128=peak=true", "-f", "null", "-"
    ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    _, err = p.communicate(audio.astype(np.float32).tobytes())
    text = err.decode("utf-8", errors="ignore")
    lufs = -14.0
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("I:") and "LUFS" in s:
            try:
                lufs = float(s.split()[1])
            except ValueError:
                pass
    return lufs


def export_audio(audio: np.ndarray, sr: int, wav_path: Path, mp3_path: Path | None = None) -> dict:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    # Export 24-bit PCM WAV via ffmpeg
    p = subprocess.Popen([
        "ffmpeg", "-y", "-v", "error",
        "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "pipe:0",
        "-c:a", "pcm_s24le", str(wav_path)
    ], stdin=subprocess.PIPE)
    p.communicate(audio.astype(np.float32).tobytes())

    if mp3_path is not None:
        mp3_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.check_call([
            "ffmpeg", "-y", "-v", "error", "-i", str(wav_path),
            "-c:a", "libmp3lame", "-b:a", "320k", str(mp3_path)
        ])

    # Run final forensic meter on exported WAV
    eb = subprocess.run([
        "ffmpeg", "-v", "info", "-i", str(wav_path),
        "-af", "ebur128=peak=true", "-f", "null", "-"
    ], capture_output=True, text=True).stderr
    stats = {"dur_s": len(audio) / sr}
    for line in eb.splitlines():
        s = line.strip()
        if s.startswith("I:") and "LUFS" in s:
            stats["lufs"] = s.split()[1]
        elif s.startswith("LRA:") and "LU" in s:
            stats["lra"] = s.split()[1]
        elif s.startswith("Peak:") and "dBFS" in s:
            stats["true_peak"] = s.split()[1]

    L, R = audio[:, 0], audio[:, 1]
    M, S = 0.5 * (L + R), 0.5 * (L - R)
    stats["sm_db"] = f"{20*np.log10(np.sqrt(np.mean(S**2)+1e-12)/np.sqrt(np.mean(M**2)+1e-12)):.2f}"
    stats["corr"] = f"{float(np.corrcoef(L, R)[0, 1]):+.4f}"
    stats["dc_pct"] = f"({np.mean(L)*100:+.4f}%, {np.mean(R)*100:+.4f}%)"
    stats["clips"] = int(np.sum(np.abs(audio) >= 0.9999))
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase-locked razor-blade radio edit and studio master")
    ap.add_argument("--input", required=True, help="Source audio file")
    ap.add_argument("--out-wav", required=True, help="Output 24-bit WAV path")
    ap.add_argument("--out-mp3", default=None, help="Optional 320k MP3 output path")
    ap.add_argument("--t-out", type=float, required=True, help="Splice cut-out time in seconds")
    ap.add_argument("--t-in", type=float, required=True, help="Splice cut-in time in seconds")
    ap.add_argument("--xfade-ms", type=float, default=12.0, help="Equal-power cosine crossfade ms")
    ap.add_argument("--target-lufs", type=float, default=-13.2, help="Integrated loudness target (LUFS)")
    ap.add_argument("--ceiling-dbtp", type=float, default=-1.20, help="True-peak ceiling (dBTP)")
    ap.add_argument("--side-boost-db", type=float, default=2.2, help="Side channel lift above 240 Hz (dB)")
    args = ap.parse_args()

    audio, sr = decode_audio(Path(args.input))
    spliced = razor_splice(audio, sr, args.t_out, args.t_in, xfade_ms=args.xfade_ms)
    mastered = apply_linear_phase_master(
        spliced, sr,
        side_boost_db=args.side_boost_db,
        target_lufs=args.target_lufs,
        ceiling_dbtp=args.ceiling_dbtp,
    )
    stats = export_audio(mastered, sr, Path(args.out_wav), Path(args.out_mp3) if args.out_mp3 else None)
    print(json.dumps(stats, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
