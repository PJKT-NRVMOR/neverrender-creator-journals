"""NeverRender Labs // v5.0 Hybrid Forensic Stem-Repair & Silk-Analog Mastering Engine.

Client-agnostic, 100% zero-phase NumPy + FFmpeg 4-stem mastering utility combining
v3.2 Silk-Tape analog warmth with v4.1 forensic stem rescue and musical automation:

  1. Pre-Projection DC Clearance & Auto Lag Verification:
     Removes upstream DC bias before STFT Wiener projection (nperseg=4096, hop=1024, power=1.6)
     onto the lossless stereo reference WAV (0-sample lag, +1 polarity, ~-92 dB null fidelity).
  2. Context-Aware Stem Cleanup & Protection:
     - Drums (1024-pt STFT): gentle transient-vs-wash cymbal polish + industrial kick/snare contour.
     - Bass: tight sub carving around kick fundamental + upper-bass analog harmonic translation.
     - Other (4096-pt STFT): harmonic de-haze (dialed back in solos, bypassed in acoustic codas),
       automated low-end HPF that opens back to full-range during drums/bass breakdown windows,
       and Other-only chorus Side-haze stabilization (keeps wide stereo choir/vocals intact!).
     - Vocals: baritone chest preservation, metallic honk notch, presence pocket lift,
       zero-phase dynamic 6.8-10.5 kHz de-esser, vocal glue compression, and dynamic M/S pocket
       carved from Other/Drums strictly while vocals are active.
  3. Macro-Dynamic Arc:
     - Optional verse instrument pocket (lets choruses hit harder without crushing LRA).
     - Optional solo spotlight & Side width bloom.
     - Optional quiet outro vocal lift + verbatim acoustic/vinyl coda protection.
  4. Master Bus Upright Stereo Pyramid + SSL Glue + 4x Asymmetric Silk-Oxide Stage:
     - Mono-anchored Side (<135 Hz) + Side-only air halo (>7.5 kHz).
     - Auto-calibrated slow-attack bus glue (1.5:1, ~1.1 dB peak GR) + 4x oversampled
       asymmetric triode/2-inch oxide saturation + dynamic HF self-erasure + 18 Hz DC blocker.
  5. 4x FFT-Oversampled Centered Zero-Lag True-Peak Limiter (-1.00 dBTP default).
"""

import argparse
import glob
import json
import math
import os
import re
import subprocess
import numpy as np

SR = 48000


def db2lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def find_stem(stems_dir: str, role: str) -> str:
    for ext in ("wav", "flac", "m4a", "mp3", "ogg", "aiff"):
        matches = glob.glob(os.path.join(stems_dir, f"*{role}*.{ext}"))
        if matches:
            return matches[0]
    raise FileNotFoundError(f"Could not find '{role}' stem inside: {stems_dir}")


def load_stereo_raw(path: str, sr: int = SR) -> np.ndarray:
    raw = subprocess.check_output([
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", path, "-vn",
        "-f", "f32le", "-acodec", "pcm_f32le", "-ar", str(sr), "-ac", "2", "pipe:1",
    ])
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64).reshape(-1, 2)


def write_wav_24bit(path: str, stereo: np.ndarray, sr: int = SR) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "pipe:0",
        "-c:a", "pcm_s24le", "-ar", str(sr), path,
    ], input=stereo.astype(np.float32).tobytes(), check=True)


def pad_or_trim(arr: np.ndarray, n: int) -> np.ndarray:
    if len(arr) == n:
        return arr.copy()
    if len(arr) > n:
        return arr[:n].copy()
    out = np.zeros((n, arr.shape[1]), dtype=np.float64)
    out[:len(arr)] = arr
    return out


def shift_stereo(arr: np.ndarray, lag: int) -> np.ndarray:
    if lag == 0:
        return arr
    out = np.zeros_like(arr)
    if lag > 0:
        out[lag:] = arr[:-lag]
    else:
        out[:lag] = arr[-lag:]
    return out


def find_exact_lag(ref_mono: np.ndarray, test_mono: np.ndarray, sr: int = SR, max_lag: int = 2400) -> int:
    s0 = min(len(ref_mono) // 4, 25 * sr)
    L = min(25 * sr, len(ref_mono) - s0 - max_lag, len(test_mono) - s0 - max_lag)
    if L < sr:
        return 0
    a = ref_mono[s0:s0 + L]
    b = test_mono[s0:s0 + L]
    nfft = 1 << (2 * L - 1).bit_length()
    cc = np.fft.irfft(np.fft.rfft(a, n=nfft) * np.conj(np.fft.rfft(b, n=nfft)), n=nfft)
    lags = np.arange(-max_lag, max_lag + 1)
    vals = np.array([cc[k % nfft] for k in lags])
    return int(lags[int(np.argmax(np.abs(vals)))])


def stft_1d(x: np.ndarray, nperseg: int = 4096, hop: int = 1024):
    pad = nperseg // 2
    xp = np.pad(x, (pad, pad + hop), mode="reflect")
    win = np.hanning(nperseg + 1)[:-1]
    n_frames = 1 + (len(xp) - nperseg) // hop
    strides = (xp.strides[0] * hop, xp.strides[0])
    frames = np.lib.stride_tricks.as_strided(xp, shape=(n_frames, nperseg), strides=strides)
    return np.fft.rfft(frames * win[None, :], axis=1), len(x)


def istft_1d(X: np.ndarray, orig_len: int, nperseg: int = 4096, hop: int = 1024) -> np.ndarray:
    win = np.hanning(nperseg + 1)[:-1]
    frames = np.fft.irfft(X, n=nperseg, axis=1) * win[None, :]
    n_frames = X.shape[0]
    out_len = (n_frames - 1) * hop + nperseg
    y = np.zeros(out_len, dtype=np.float64)
    wsum = np.zeros(out_len, dtype=np.float64)
    win2 = win * win
    for i in range(n_frames):
        s = i * hop
        y[s:s + nperseg] += frames[i]
        wsum[s:s + nperseg] += win2
    pad = nperseg // 2
    return (y / np.maximum(wsum, 1e-12))[pad:pad + orig_len]


def wiener_project_stems(lossless: np.ndarray, stem_dict: dict, nperseg: int = 4096, hop: int = 1024, power: float = 1.6) -> dict:
    n = len(lossless)
    keys = list(stem_dict.keys())
    proj = {k: np.zeros((n, 2), dtype=np.float64) for k in keys}
    for ch in range(2):
        X_ref, _ = stft_1d(lossless[:, ch], nperseg, hop)
        mags_p = [np.abs(stft_1d(stem_dict[k][:, ch], nperseg, hop)[0]) ** power for k in keys]
        denom = sum(mags_p) + 1e-12
        for idx, k in enumerate(keys):
            proj[k][:, ch] = istft_1d(X_ref * (mags_p[idx] / denom), n, nperseg, hop)
    return proj


def zero_phase_curve(freqs: np.ndarray, kind: str, f0: float, gain_db: float = 0.0, q: float = 1.0, order: int = 2) -> np.ndarray:
    f = np.maximum(freqs, 1e-6)
    if kind == "hp":
        return 1.0 / np.sqrt(1.0 + (f0 / f) ** (2 * order))
    if kind == "hp_filtfilt":
        return 1.0 / (1.0 + (f0 / f) ** (2 * order))
    if kind == "lp":
        return 1.0 / np.sqrt(1.0 + (f / f0) ** (2 * order))
    if kind == "bell":
        w = np.log2(f / f0)
        bw = 1.0 / max(q, 0.2)
        return 10.0 ** ((gain_db / (1.0 + (w / (0.5 * bw)) ** 2)) / 20.0)
    if kind == "highshelf":
        x = np.log2(f / f0) / max(0.45 / max(q, 0.3), 0.12)
        return 10.0 ** ((gain_db / (1.0 + np.exp(-np.clip(x * 3.0, -40.0, 40.0)))) / 20.0)
    if kind == "lowshelf":
        x = np.log2(f0 / f) / max(0.45 / max(q, 0.3), 0.12)
        return 10.0 ** ((gain_db / (1.0 + np.exp(-np.clip(x * 3.0, -40.0, 40.0)))) / 20.0)
    raise ValueError(f"Unsupported EQ curve kind: {kind}")


def apply_zero_phase_eq(stereo: np.ndarray, bands: list, sr: int = SR, zero_dc: bool = True) -> np.ndarray:
    n = len(stereo)
    nfft = 1 << (n - 1).bit_length()
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    G = np.ones_like(freqs)
    for b in bands:
        if b[0] in ("hp", "hp_filtfilt", "lp"):
            G *= zero_phase_curve(freqs, b[0], b[1], order=b[2])
        else:
            G *= zero_phase_curve(freqs, b[0], b[1], gain_db=b[2], q=b[3])
    if zero_dc:
        G[0] = 0.0
    out = np.empty_like(stereo)
    for ch in range(2):
        out[:, ch] = np.fft.irfft(np.fft.rfft(stereo[:, ch], n=nfft) * G, n=nfft)[:n]
    return out


def zero_phase_lowpass_1d(x: np.ndarray, cutoff_hz: float, order: int = 2, sr: int = SR) -> np.ndarray:
    n = len(x)
    nfft = 1 << (n - 1).bit_length()
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    G = 1.0 / (1.0 + (freqs / cutoff_hz) ** (2 * order))
    return np.fft.irfft(np.fft.rfft(x, n=nfft) * G, n=nfft)[:n]


def fft_bandpass(stereo: np.ndarray, f_low: float, f_high: float, sr: int = SR, trans_hz: float = 150.0) -> np.ndarray:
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
        out[:, ch] = np.fft.irfft(np.fft.rfft(stereo[:, ch], n=nfft) * mask, n=nfft)[:n]
    return out


def parse_windows(spec: str) -> list:
    out = []
    if not spec or not spec.strip():
        return out
    for part in spec.split(";"):
        part = part.strip()
        if not part:
            continue
        a, b = part.split(",")
        out.append((float(a), float(b)))
    return out


def raised_cosine_mask(n: int, windows: list, sr: int = SR, ramp_s: float = 0.35) -> np.ndarray:
    mask = np.zeros(n, dtype=np.float64)
    if not windows:
        return mask
    ramp = max(1, int(round(ramp_s * sr)))
    for t0, t1 in windows:
        i0 = max(0, int(round(t0 * sr)))
        i1 = min(n, int(round(t1 * sr)))
        if i1 <= i0:
            continue
        seg = np.ones(i1 - i0, dtype=np.float64)
        r = min(ramp, len(seg) // 2)
        if r > 0:
            w = 0.5 * (1.0 - np.cos(np.pi * np.arange(r) / r))
            if i0 > 0:
                seg[:r] *= w
            if i1 < n:
                seg[-r:] *= w[::-1]
        mask[i0:i1] = np.maximum(mask[i0:i1], seg)
    return mask


def running_median_1d(arr: np.ndarray, k: int, axis: int) -> np.ndarray:
    pad = k // 2
    if axis == 0:
        padded = np.pad(arr, ((pad, pad), (0, 0)), mode="edge")
        views = np.lib.stride_tricks.sliding_window_view(padded, k, axis=0)
        return np.median(views, axis=-1)
    padded = np.pad(arr, ((0, 0), (pad, pad)), mode="edge")
    views = np.lib.stride_tricks.sliding_window_view(padded, k, axis=1)
    return np.median(views, axis=-1)


def stft_transient_vs_wash_drums(drums: np.ndarray, sr: int = SR, min_hz: float = 1400.0, wash_cut_db: float = -3.0, attack_boost_db: float = 0.9) -> np.ndarray:
    """1024-pt stereo-linked STFT pass: tightens stationary cymbal/hi-hat haze while crisp-boosting hits."""
    nperseg, hop = 1024, 256
    XL, n = stft_1d(drums[:, 0], nperseg, hop)
    XR, _ = stft_1d(drums[:, 1], nperseg, hop)
    freqs = np.fft.rfftfreq(nperseg, 1.0 / sr)
    mag = np.sqrt(0.5 * (np.abs(XL) ** 2 + np.abs(XR) ** 2)) + 1e-12

    wash_floor = running_median_1d(mag, k=17, axis=0)
    trans_ratio = mag / (wash_floor + 1e-12)
    trans_mask = np.clip((trans_ratio - 1.15) / 1.85, 0.0, 1.0) ** 1.35

    hf_blend = np.clip((freqs - min_hz) / 800.0, 0.0, 1.0)[None, :]
    gain_wash = db2lin(wash_cut_db)
    gain_att = db2lin(attack_boost_db)
    gain_hf = gain_wash + (gain_att - gain_wash) * trans_mask
    gain = 1.0 + hf_blend * (gain_hf - 1.0)

    return np.stack([
        istft_1d(XL * gain, n, nperseg, hop),
        istft_1d(XR * gain, n, nperseg, hop),
    ], axis=1)


def stft_harmonic_dehaze_other(other: np.ndarray, sr: int = SR, min_hz: float = 1600.0, haze_cut_db: float = -3.8, solo_windows: list = None, solo_wet: float = 0.15, coda_windows: list = None) -> np.ndarray:
    """4096-pt stereo-linked STFT pass: preserves guitar/organ/synth overtones while ducking broadband fizz."""
    nperseg, hop = 4096, 1024
    XL, n = stft_1d(other[:, 0], nperseg, hop)
    XR, _ = stft_1d(other[:, 1], nperseg, hop)
    freqs = np.fft.rfftfreq(nperseg, 1.0 / sr)
    mag = np.sqrt(0.5 * (np.abs(XL) ** 2 + np.abs(XR) ** 2)) + 1e-12

    noise_floor = running_median_1d(mag, k=15, axis=1)
    harm_ratio = mag / (noise_floor + 1e-12)
    harm_mask = np.clip((harm_ratio - 1.25) / 1.75, 0.0, 1.0) ** 1.25

    hf_blend = np.clip((freqs - min_hz) / 900.0, 0.0, 1.0)[None, :]
    gain_floor = db2lin(haze_cut_db)
    gain = 1.0 + hf_blend * (gain_floor + (1.0 - gain_floor) * harm_mask - 1.0)

    clean = np.stack([
        istft_1d(XL * gain, n, nperseg, hop),
        istft_1d(XR * gain, n, nperseg, hop),
    ], axis=1)

    wet = np.ones((n, 1), dtype=np.float64)
    if solo_windows:
        s_mask = raised_cosine_mask(n, solo_windows, sr=sr, ramp_s=0.35)[:, None]
        wet = np.minimum(wet, 1.0 - s_mask * (1.0 - solo_wet))
    if coda_windows:
        c_mask = raised_cosine_mask(n, coda_windows, sr=sr, ramp_s=0.50)[:, None]
        wet = np.minimum(wet, 1.0 - c_mask)
    return wet * clean + (1.0 - wet) * other


def dynamic_deesser(vox: np.ndarray, sr: int = SR, f_lo: float = 6800.0, f_hi: float = 10500.0, max_cut_db: float = -2.4) -> np.ndarray:
    """Zero-phase relative-ratio dynamic de-esser: catches harsh sibilance spikes without dulling air."""
    sib = fft_bandpass(vox, f_lo, f_hi, sr=sr, trans_hz=450.0)
    body = fft_bandpass(vox, 250.0, 3500.0, sr=sr, trans_hz=120.0)
    sib_env = np.sqrt(np.maximum(zero_phase_lowpass_1d(0.5 * (sib[:, 0] ** 2 + sib[:, 1] ** 2), 45.0, order=2, sr=sr), 0.0))
    body_env = np.sqrt(np.maximum(zero_phase_lowpass_1d(0.5 * (body[:, 0] ** 2 + body[:, 1] ** 2), 30.0, order=2, sr=sr), 0.0))
    # Trigger only when sibilance is both loud and high relative to vocal body
    ratio = sib_env / (body_env + 0.015)
    abs_gate = np.clip((20.0 * np.log10(sib_env + 1e-12) - (-38.0)) / 14.0, 0.0, 1.0)
    act = np.clip((ratio - 0.16) / 0.28, 0.0, 1.0) * abs_gate
    gain = db2lin(max_cut_db * act)
    return (vox - sib) + sib * gain[:, None]


def smooth_envelope(sig_mono: np.ndarray, sr: int = SR, attack_ms: float = 14.0, release_ms: float = 160.0, step: int = 32) -> np.ndarray:
    n = len(sig_mono)
    n_blk = n // step
    rms_blk = np.sqrt(np.mean(sig_mono[:n_blk * step].reshape(n_blk, step) ** 2, axis=1) + 1e-12)
    dt = step / sr
    a_att, a_rel = math.exp(-dt / (attack_ms / 1000.0)), math.exp(-dt / (release_ms / 1000.0))
    env = np.empty(n_blk, dtype=np.float64)
    val = 0.0
    for i in range(n_blk):
        x = rms_blk[i]
        val = a_att * val + (1.0 - a_att) * x if x > val else a_rel * val + (1.0 - a_rel) * x
        env[i] = val
    return np.interp(np.arange(n), np.arange(n_blk) * step + step * 0.5, env)


def bus_compressor(stereo: np.ndarray, thresh_db: float, ratio: float = 1.5, attack_ms: float = 30.0, release_ms: float = 75.0, knee_db: float = 4.5, sr: int = SR):
    step = 16
    n = len(stereo)
    n_blk = n // step
    bL = stereo[:n_blk * step, 0].reshape(n_blk, step)
    bR = stereo[:n_blk * step, 1].reshape(n_blk, step)
    det = 0.65 * np.sqrt(0.5 * (np.mean(bL ** 2, axis=1) + np.mean(bR ** 2, axis=1)) + 1e-12) + 0.35 * np.maximum(np.max(np.abs(bL), axis=1), np.max(np.abs(bR), axis=1))
    det_db = 20.0 * np.log10(det + 1e-12)
    dt = step / sr
    a_att = math.exp(-dt / (attack_ms / 1000.0))
    a_rel_fast = math.exp(-dt / (release_ms / 1000.0))
    a_rel_slow = math.exp(-dt / ((release_ms * 2.2) / 1000.0))
    gr_db = np.zeros(n_blk, dtype=np.float64)
    cur = 0.0
    hk = knee_db / 2.0
    for i in range(n_blk):
        over = det_db[i] - thresh_db
        if over <= -hk:
            tgt = 0.0
        elif over >= hk:
            tgt = over * (1.0 - 1.0 / ratio)
        else:
            x = over + hk
            tgt = (1.0 - 1.0 / ratio) * (x * x) / (2.0 * knee_db)
        if tgt > cur:
            cur = a_att * cur + (1.0 - a_att) * tgt
        else:
            ar = a_rel_fast if (cur - tgt) > 0.8 else a_rel_slow
            cur = ar * cur + (1.0 - ar) * tgt
        gr_db[i] = cur
    gr_full = np.interp(np.arange(n), np.arange(n_blk) * step + step * 0.5, gr_db)
    active = det_db > -24.0
    avg_gr = float(np.mean(gr_db[active])) if np.any(active) else 0.0
    return stereo * (10.0 ** (-gr_full / 20.0))[:, None], avg_gr, float(np.max(gr_db))


def apply_silk_oxide_stage(stereo: np.ndarray, drive: float = 1.22, bias: float = -0.13, wet_mix: float = 0.40, hf_erasure_max: float = 0.12, sr: int = SR, os_factor: int = 4) -> np.ndarray:
    """Dynamic Oxide HF Self-Erasure (4.2-10.5 kHz) -> 4x OS Asymmetric Triode/2-Inch Oxide -> 18 Hz DC Blocker."""
    n = len(stereo)
    pk = float(np.max(np.abs(stereo))) + 1e-12
    x = stereo * (db2lin(-1.5) / pk)

    hf_band = fft_bandpass(x, 4200.0, 10500.0, sr=sr, trans_hz=350.0)
    hf_env = np.sqrt(np.maximum(zero_phase_lowpass_1d(0.5 * (hf_band[:, 0] ** 2 + hf_band[:, 1] ** 2), 35.0, order=2, sr=sr), 0.0))
    x_oxide = x - hf_band * (np.clip(hf_env / 0.060, 0.0, 1.0) * hf_erasure_max)[:, None]

    slope0 = drive * (1.0 - math.tanh(drive * bias) ** 2)
    tbias = math.tanh(drive * bias)
    chunk, ov = 1 << 18, 4096
    hop = chunk - 2 * ov
    y_out = np.zeros_like(x_oxide)

    def up(v):
        m = len(v)
        X = np.fft.rfft(v)
        Xo = np.zeros(m * os_factor // 2 + 1, dtype=np.complex128)
        Xo[:len(X)] = X
        return np.fft.irfft(Xo, n=m * os_factor) * os_factor

    def dn(vo):
        m = len(vo) // os_factor
        return np.fft.irfft(np.fft.rfft(vo)[:m // 2 + 1] / os_factor, n=m)

    pos = 0
    first = True
    while pos < n:
        s0, s1 = max(0, pos - ov), min(n, pos + hop + ov)
        seg = x_oxide[s0:s1]
        m = len(seg)
        pad_r = (8 - (m % 8)) % 8
        seg_p = np.pad(seg, ((0, pad_r), (0, 0)), mode="edge") if pad_r else seg
        chs = []
        for ch in range(2):
            xo = up(seg_p[:, ch])
            ys = (np.tanh(drive * (xo + bias)) - tbias) / slope0
            chs.append(dn(wet_mix * ys + (1.0 - wet_mix) * xo)[:m])
        seg_out = np.stack(chs, axis=1)
        v0, v1 = pos - s0, min(m, (pos - s0) + hop)
        d0, d1 = pos, pos + (v1 - v0)
        if first:
            y_out[d0:d1] = seg_out[v0:v1]
            first = False
        else:
            xf = min(ov // 2, d0, v0)
            if xf > 0:
                w = 0.5 * (1.0 - np.cos(np.pi * np.arange(xf) / xf))[:, None]
                y_out[d0 - xf:d0] = y_out[d0 - xf:d0] * (1.0 - w) + seg_out[v0 - xf:v0] * w
            y_out[d0:d1] = seg_out[v0:v1]
        pos += hop

    y_clean = apply_zero_phase_eq(y_out, [("hp_filtfilt", 18.0, 2), ("lp", 19500.0, 4)], sr=sr, zero_dc=True)
    return y_clean - np.mean(y_clean, axis=0, keepdims=True)


def oversampled_zero_lag_limiter(stereo: np.ndarray, ceiling_db: float = -1.00, sr: int = SR, os_factor: int = 4) -> np.ndarray:
    n = len(stereo)
    ceil_lin = db2lin(ceiling_db)
    chunk, ov = 1 << 18, 4096
    hop = chunk - 2 * ov
    out = np.zeros_like(stereo)
    hw_os = int(round(0.0025 * sr * os_factor))

    def up(x):
        m = len(x)
        X = np.fft.rfft(x)
        Xo = np.zeros(m * os_factor // 2 + 1, dtype=np.complex128)
        Xo[:len(X)] = X
        return np.fft.irfft(Xo, n=m * os_factor) * os_factor

    def dn(xo):
        m = len(xo) // os_factor
        return np.fft.irfft(np.fft.rfft(xo)[:m // 2 + 1] / os_factor, n=m)

    pos = 0
    first = True
    while pos < n:
        s0, s1 = max(0, pos - ov), min(n, pos + hop + ov)
        seg = stereo[s0:s1]
        m = len(seg)
        pad_r = (8 - (m % 8)) % 8
        seg_p = np.pad(seg, ((0, pad_r), (0, 0)), mode="edge") if pad_r else seg
        Lo, Ro = up(seg_p[:, 0]), up(seg_p[:, 1])
        pk_os = np.maximum(np.abs(Lo), np.abs(Ro))
        sb = 16
        nb = len(pk_os) // sb
        blk_pk = np.max(pk_os[:nb * sb].reshape(nb, sb), axis=1)
        rad = max(1, hw_os // sb)
        pad_b = np.pad(blk_pk, (rad, rad), mode="edge")
        env_blk = np.max(np.lib.stride_tricks.as_strided(pad_b, shape=(nb, 2 * rad + 1), strides=(pad_b.strides[0], pad_b.strides[0])), axis=1)
        req_g = np.minimum(1.0, (ceil_lin * db2lin(-0.04)) / np.maximum(env_blk, 1e-12))
        sm_rad = max(2, int(round(0.012 * sr * os_factor / sb)))
        sm_k = np.hanning(2 * sm_rad + 3)[1:-1]
        sm_k /= np.sum(sm_k)
        fk = np.hanning(2 * rad + 3)[1:-1]
        fk /= np.sum(fk)
        g_blk = np.minimum(
            np.convolve(np.pad(req_g, (sm_rad, sm_rad), mode="edge"), sm_k, mode="valid"),
            np.convolve(np.pad(req_g, (rad, rad), mode="edge"), fk, mode="valid"),
        )
        g_os = np.interp(np.arange(len(Lo)), np.arange(nb) * sb + sb * 0.5, g_blk)
        Lo *= g_os
        Ro *= g_os
        p_after = np.maximum(np.abs(Lo), np.abs(Ro))
        over = p_after > ceil_lin
        if np.any(over):
            sc = ceil_lin / p_after[over]
            Lo[over] *= sc
            Ro[over] *= sc
        seg_out = np.stack([dn(Lo)[:m], dn(Ro)[:m]], axis=1)
        v0, v1 = pos - s0, min(m, (pos - s0) + hop)
        d0, d1 = pos, pos + (v1 - v0)
        if first:
            out[d0:d1] = seg_out[v0:v1]
            first = False
        else:
            xf = min(ov // 2, d0, v0)
            if xf > 0:
                w = 0.5 * (1.0 - np.cos(np.pi * np.arange(xf) / xf))[:, None]
                out[d0 - xf:d0] = out[d0 - xf:d0] * (1.0 - w) + seg_out[v0 - xf:v0] * w
            out[d0:d1] = seg_out[v0:v1]
        pos += hop
    return out


def measure_ebur128(wav_path: str):
    proc = subprocess.run([
        "ffmpeg", "-hide_banner", "-i", wav_path,
        "-af", "ebur128=peak=true", "-f", "null", "-",
    ], capture_output=True, text=True)
    s = proc.stderr.split("Summary:")[-1] if "Summary:" in proc.stderr else proc.stderr
    return (
        float(re.findall(r"I:\s*([-\d.]+)\s*LUFS", s)[-1]),
        float(re.findall(r"LRA:\s*([-\d.]+)\s*LU", s)[-1]),
        float(re.findall(r"Peak:\s*([-\d.]+)\s*dBFS", s)[-1]),
    )


def bass_firm_and_pop(bass: np.ndarray, drums: np.ndarray, sr: int = SR, sub_xover_hz: float = 115.0, kick_duck_db: float = -3.4, attack_boost_db: float = 3.2, sustain_cut_db: float = -1.4, harm_wet: float = 0.28, os_factor: int = 4) -> tuple:
    """Zero-phase RMS-locked tight & firm bass sculptor (no extra bass loudness):
      1. Clean 32 Hz subsonic HPF + strict mono anchor (<180 Hz).
      2. Split-band sub (<115 Hz) firm 3.5:1 leveling + kick-triggered dynamic sub-ducking (3ms/58ms).
      3. Dual-envelope zero-phase transient shaper (+attack pop, tighter sustain tail).
      4. 4x FFT-oversampled asymmetric tube/transformer harmonic bark (160-1400 Hz only, zero sub bloat).
      5. Strict active-RMS unity gain lock to input bass so perceived firmness/pop rises with 0.0 dB loudness bloat.
    """
    n = len(bass)
    # Measure input active RMS (> -38 dBFS) so output stays strictly loudness-matched!
    step_m = 480
    nb_m = n // step_m
    in_blk = np.sqrt(np.mean(bass[:nb_m * step_m].reshape(nb_m, step_m, 2) ** 2, axis=(1, 2)) + 1e-12)
    act_mask = in_blk > db2lin(-38.0)
    in_rms = math.sqrt(float(np.mean(in_blk[act_mask] ** 2)) + 1e-12) if np.any(act_mask) else math.sqrt(float(np.mean(bass ** 2)) + 1e-12)

    # 1. Clean subsonic sag & anchor low bass dead-center mono
    b_clean = apply_zero_phase_eq(bass, [
        ("hp", 32.0, 3),
        ("bell", 56.0, -0.8, 1.5),
        ("bell", 92.0, +0.9, 1.1),
        ("bell", 195.0, +0.7, 1.1),
    ], sr=sr, zero_dc=True)
    bM = 0.5 * (b_clean[:, 0] + b_clean[:, 1])
    bS = 0.5 * (b_clean[:, 0] - b_clean[:, 1])
    bS_hi = apply_zero_phase_eq(np.stack([bS, bS], axis=1), [("hp", 180.0, 4)], sr=sr)[:, 0]
    b_mono = np.stack([bM + bS_hi, bM - bS_hi], axis=1)

    # 2. Zero-phase split into Sub (<sub_xover_hz) and Body (>=sub_xover_hz)
    nfft = 1 << (n - 1).bit_length()
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    w_lp = 1.0 / (1.0 + (freqs / sub_xover_hz) ** 8)
    w_hp = 1.0 - w_lp
    b_sub = np.empty_like(b_mono)
    b_body = np.empty_like(b_mono)
    for ch in range(2):
        X = np.fft.rfft(b_mono[:, ch], n=nfft)
        b_sub[:, ch] = np.fft.irfft(X * w_lp, n=nfft)[:n]
        b_body[:, ch] = np.fft.irfft(X * w_hp, n=nfft)[:n]

    # 2A. Firm 3.5:1 sub rail leveling (zero bloated notes, rock-solid floor)
    sub_rms_db = 20.0 * math.log10(math.sqrt(float(np.mean(b_sub ** 2)) + 1e-12))
    b_sub_firm, sub_avg_gr, sub_max_gr = bus_compressor(
        b_sub, thresh_db=sub_rms_db - 2.0, ratio=3.5, attack_ms=8.0, release_ms=65.0, knee_db=4.0, sr=sr
    )
    # Restore sub band average energy after firm leveling
    sub_scale = math.sqrt(float(np.mean(b_sub ** 2)) + 1e-12) / (math.sqrt(float(np.mean(b_sub_firm ** 2)) + 1e-12))
    b_sub_firm *= min(sub_scale, db2lin(2.5))

    # 2B. Kick-triggered dynamic sub-ducking (25-110 Hz kick hits carve a razor pocket in Bass_Sub!)
    kick_sig = fft_bandpass(drums, 28.0, 110.0, sr=sr, trans_hz=12.0)
    kick_mono = 0.5 * (kick_sig[:, 0] + kick_sig[:, 1])
    k_env = smooth_envelope(kick_mono, sr=sr, attack_ms=3.0, release_ms=58.0, step=16)
    k_db = 20.0 * np.log10(k_env + 1e-12)
    # Adaptive kick threshold based on 80th percentile of active kick hits
    k_act = k_db[k_db > -36.0]
    k_thr = float(np.percentile(k_act, 55)) if len(k_act) > 20 else -24.0
    k_trig = np.clip((k_db - k_thr) / 8.0, 0.0, 1.0) ** 1.15
    b_sub_ducked = b_sub_firm * db2lin(kick_duck_db * k_trig)[:, None]

    # 3. Dual-envelope zero-phase transient shaper on combined bass (+attack pop, -sustain overhang)
    b_recomb = b_sub_ducked + b_body
    b_det = 0.5 * (b_recomb[:, 0] + b_recomb[:, 1])
    env_fast = smooth_envelope(b_det, sr=sr, attack_ms=4.0, release_ms=24.0, step=16)
    env_slow = smooth_envelope(b_det, sr=sr, attack_ms=32.0, release_ms=140.0, step=16)
    # Positive ratio = crisp note onset/attack; negative = steady sustain tail
    diff_db = 20.0 * np.log10((env_fast + 1e-6) / (env_slow + 1e-6))
    att_act = np.clip(diff_db / 5.0, 0.0, 1.0)
    sus_act = np.clip(-diff_db / 4.5, 0.0, 1.0) * np.clip((20.0 * np.log10(env_slow + 1e-12) - (-38.0)) / 10.0, 0.0, 1.0)
    # Apply attack pop mostly to upper-bass/body + gentle punch to sub so sub stays phase-clean
    g_att_body = db2lin(attack_boost_db * att_act)
    g_att_sub = db2lin((0.45 * attack_boost_db) * att_act)
    g_sus = db2lin(sustain_cut_db * sus_act)
    b_shaped = b_sub_ducked * (g_att_sub * g_sus)[:, None] + b_body * (g_att_body * g_sus)[:, None]

    # 4. 4x Oversampled Asymmetric Tube / Transformer Harmonic Exciter (65-280 Hz -> 160-1400 Hz bark!)
    src_band = fft_bandpass(b_shaped, 65.0, 280.0, sr=sr, trans_hz=20.0)
    pk_s = float(np.max(np.abs(src_band))) + 1e-12
    x_norm = src_band / pk_s
    drive, bias = 2.8, -0.22
    slope0 = drive * (1.0 - math.tanh(drive * bias) ** 2)
    tbias = math.tanh(drive * bias)

    chunk, ov = 1 << 18, 4096
    hop = chunk - 2 * ov
    harm_raw = np.zeros_like(x_norm)

    def up(v):
        m = len(v)
        X = np.fft.rfft(v)
        Xo = np.zeros(m * os_factor // 2 + 1, dtype=np.complex128)
        Xo[:len(X)] = X
        return np.fft.irfft(Xo, n=m * os_factor) * os_factor

    def dn(vo):
        m = len(vo) // os_factor
        return np.fft.irfft(np.fft.rfft(vo)[:m // 2 + 1] / os_factor, n=m)

    pos = 0
    first = True
    while pos < n:
        s0, s1 = max(0, pos - ov), min(n, pos + hop + ov)
        seg = x_norm[s0:s1]
        m = len(seg)
        pad_r = (8 - (m % 8)) % 8
        seg_p = np.pad(seg, ((0, pad_r), (0, 0)), mode="edge") if pad_r else seg
        chs = []
        for ch in range(2):
            xo = up(seg_p[:, ch])
            ys = (np.tanh(drive * (xo + bias)) - tbias) / slope0
            chs.append(dn(ys - xo)[:m])  # Pure generated harmonics delta only!
        seg_out = np.stack(chs, axis=1)
        v0, v1 = pos - s0, min(m, (pos - s0) + hop)
        d0, d1 = pos, pos + (v1 - v0)
        if first:
            harm_raw[d0:d1] = seg_out[v0:v1]
            first = False
        else:
            xf = min(ov // 2, d0, v0)
            if xf > 0:
                w = 0.5 * (1.0 - np.cos(np.pi * np.arange(xf) / xf))[:, None]
                harm_raw[d0 - xf:d0] = harm_raw[d0 - xf:d0] * (1.0 - w) + seg_out[v0 - xf:v0] * w
            harm_raw[d0:d1] = seg_out[v0:v1]
        pos += hop

    # Band-limit harmonics strictly to 165-1400 Hz with presence bark around 420-750 Hz (ZERO sub bloat!)
    harm_clean = apply_zero_phase_eq(harm_raw * pk_s, [
        ("hp", 165.0, 3),
        ("lp", 1450.0, 3),
        ("bell", 480.0, +2.5, 0.9),
        ("bell", 820.0, +1.5, 1.1),
    ], sr=sr, zero_dc=True)
    # Emphasize harmonics even harder on note attacks so each bass note POPS cleanly
    b_out = b_shaped + harm_clean * (harm_wet * (0.75 + 0.65 * att_act))[:, None]
    b_out = apply_zero_phase_eq(b_out, [("hp", 30.0, 2)], sr=sr, zero_dc=True)

    # 5. Strict active-RMS unity gain lock (0.0 dB loudness bloat — purely tighter & firmer!)
    out_blk = np.sqrt(np.mean(b_out[:nb_m * step_m].reshape(nb_m, step_m, 2) ** 2, axis=(1, 2)) + 1e-12)
    out_rms = math.sqrt(float(np.mean(out_blk[act_mask] ** 2)) + 1e-12) if np.any(act_mask) else math.sqrt(float(np.mean(b_out ** 2)) + 1e-12)
    b_out *= (in_rms / (out_rms + 1e-12))

    return b_out, {"SubMaxGR_dB": round(sub_max_gr, 2), "KickDuckMax_dB": round(abs(kick_duck_db) * float(np.max(k_trig)), 2)}


def rbj_peaking_zero_phase_gain_sq(freqs: np.ndarray, f0: float, q: float, gain_db: float, sr: int = SR) -> np.ndarray:
    """Exact zero-phase |H(e^jw)|^2 of RBJ peaking biquad with half-dB A = 10**(gain_db/80.0),
    matching forward-backward scipy.signal.sosfiltfilt to machine precision at 0 deg phase."""
    A = 10.0 ** (gain_db / 80.0)
    w0 = 2.0 * math.pi * f0 / float(sr)
    alpha = math.sin(w0) / (2.0 * q)
    cos_w0 = math.cos(w0)
    b0 = 1.0 + alpha * A
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * A
    a0 = 1.0 + alpha / A
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / A
    w = 2.0 * math.pi * freqs / float(sr)
    z1 = np.exp(-1j * w)
    z2 = z1 * z1
    H = (b0 + b1 * z1 + b2 * z2) / (a0 + a1 * z1 + a2 * z2)
    return (np.abs(H) ** 2).astype(np.float64)


def butter2_bandpass_zero_phase_gain_sq(freqs: np.ndarray, f_lo: float, f_hi: float, sr: int = SR) -> np.ndarray:
    """Exact zero-phase |H(e^jw)|^2 of 2nd-order digital Butterworth bandpass (bilinear pre-warped),
    matching scipy.signal.sosfiltfilt(butter(2, [f_lo, f_hi], 'bandpass', fs=sr, output='sos'), x)."""
    om1 = 2.0 * math.tan(math.pi * f_lo / float(sr))
    om2 = 2.0 * math.tan(math.pi * f_hi / float(sr))
    om0_sq = om1 * om2
    bw = om2 - om1
    G = np.zeros_like(freqs, dtype=np.float64)
    # Interior frequencies strictly between DC and Nyquist
    m = (freqs > 0.0) & (freqs < 0.5 * sr)
    om = 2.0 * np.tan(np.pi * freqs[m] / float(sr))
    u = (om * om - om0_sq) / (bw * om)
    G[m] = 1.0 / (1.0 + u ** 4)
    return G


def kaiser_fir_lowpass_1d(x: np.ndarray, numtaps: int = 1025, cutoff_hz: float = 190.0, beta: float = 7.5, sr: int = SR) -> np.ndarray:
    """Exact numtaps-tap Kaiser-windowed FIR lowpass (identical to scipy.signal.firwin(1025, 190, window=('kaiser', 7.5), fs=48000))
    applied with reflect-padded linear FFT convolution at exact 0-sample lag."""
    n = len(x)
    pad = (numtaps - 1) // 2
    t = np.arange(numtaps, dtype=np.float64) - pad
    fc = cutoff_hz / (0.5 * float(sr))
    h = fc * np.sinc(fc * t) * np.kaiser(numtaps, beta)
    h /= np.sum(h)

    xp = np.pad(x, (pad, pad), mode="reflect")
    n_conv = len(xp) + numtaps - 1
    nfft = 1 << (n_conv - 1).bit_length()
    y_full = np.fft.irfft(np.fft.rfft(xp, n=nfft) * np.fft.rfft(h, n=nfft), n=nfft)[:n_conv]
    return y_full[numtaps - 1 : numtaps - 1 + n]


def apply_spark_blumlein_stage(
    stereo: np.ndarray,
    other_aligned: np.ndarray,
    sr: int = SR,
    unveil_hz: float = 385.0,
    unveil_q: float = 0.80,
    unveil_db: float = -1.20,
    air_hz: float = 6500.0,
    air_q: float = 0.70,
    air_db: float = 1.10,
    side_split_hz: float = 190.0,
    side_base_db: float = 2.15,
    side_bloom_coeff: float = 0.07,
    haas_d1_ms: float = 4.50,
    haas_d2_ms: float = 7.90,
    haas_g1: float = 0.145,
    haas_g2: float = 0.085,
) -> tuple:
    """Spark Blumlein 4.5ms + 7.9ms Mono-Safe Wide-Stage + Low-Mid Un-Veil Bus (v5.3):
      1. Zero-phase RBJ peaking bus EQ (-1.20 dB @ 385 Hz Q=0.80, +1.10 dB @ 6500 Hz Q=0.70).
      2. Exact complementary 1025-tap Kaiser (beta=7.5) FIR Side split at 190 Hz:
         <190 Hz Side stays 1.0x (0.0 dB); >190 Hz Side lifts +2.15 dB base and blooms dynamically
         via 250 ms Mid RMS wall_gate (p40..p85) up to +2.74 dB.
      3. Blumlein Figure-8 Mono-Safe Early-Reflection Stage keyed ONLY off aligned Other stem
         (310-11500 Hz 2nd-order Butterworth zero-phase bandpass, 4.50 ms + 7.90 ms taps summed
         strictly into Side -> algebraic mono fold-down 0.5*(L+R) - mid < -320 dB!).
    """
    n = len(stereo)
    # 1. Zero-phase Un-Veil & Top Air on stereo bus (reflect-padded FFT -> exact sosfiltfilt equivalence)
    pad_eq = min(n - 1, sr)
    n_eq = n + 2 * pad_eq
    nfft_eq = 1 << (n_eq - 1).bit_length()
    freqs_eq = np.fft.rfftfreq(nfft_eq, 1.0 / sr)
    G_bus = (
        rbj_peaking_zero_phase_gain_sq(freqs_eq, unveil_hz, unveil_q, unveil_db, sr=sr)
        * rbj_peaking_zero_phase_gain_sq(freqs_eq, air_hz, air_q, air_db, sr=sr)
    )
    bus = np.empty_like(stereo)
    for ch in range(2):
        xp = np.pad(stereo[:, ch], (pad_eq, pad_eq), mode="reflect")
        yp = np.fft.irfft(np.fft.rfft(xp, n=nfft_eq) * G_bus, n=nfft_eq)[:n_eq]
        bus[:, ch] = yp[pad_eq : pad_eq + n]

    # 2. Exact Complementary 1025-Tap Kaiser FIR Side Split at 190 Hz
    mid = 0.5 * (bus[:, 0] + bus[:, 1])
    side = 0.5 * (bus[:, 0] - bus[:, 1])
    s_low = kaiser_fir_lowpass_1d(side, numtaps=1025, cutoff_hz=side_split_hz, beta=7.5, sr=sr)
    s_hi = side - s_low

    # 250 ms centered RMS envelope on mid -> normalized linear wall_gate between p40 and p85
    win_len = int(round(0.250 * sr))
    w_left = win_len // 2
    w_right = win_len - 1 - w_left
    m2_pad = np.pad(mid * mid, (w_left, w_right), mode="reflect")
    cs = np.empty(len(m2_pad) + 1, dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(m2_pad, out=cs[1:])
    p_env = np.sqrt(np.maximum((cs[win_len:] - cs[:-win_len]) / float(win_len), 0.0))
    p40, p85 = np.percentile(p_env, [40.0, 85.0])
    wall_gate = np.clip((p_env - p40) / max(p85 - p40, 1e-12), 0.0, 1.0)
    side_gain = (10.0 ** (side_base_db / 20.0)) * (1.0 + side_bloom_coeff * wall_gate)

    # 3. 4.50 ms + 7.90 ms Blumlein Figure-8 Mono-Safe Early-Reflection Stage (Other stem ONLY)
    o_mid = 0.5 * (other_aligned[:, 0] + other_aligned[:, 1])
    G_bp = butter2_bandpass_zero_phase_gain_sq(freqs_eq, 310.0, 11500.0, sr=sr)
    o_pad = np.pad(o_mid, (pad_eq, pad_eq), mode="reflect")
    o_air = np.fft.irfft(np.fft.rfft(o_pad, n=nfft_eq) * G_bp, n=nfft_eq)[:n_eq][pad_eq : pad_eq + n]

    d1 = int(round((haas_d1_ms / 1000.0) * sr))
    d2 = int(round((haas_d2_ms / 1000.0) * sr))
    haas_1 = np.pad(o_air, (d1, 0))[:n]
    haas_2 = np.pad(o_air, (d2, 0))[:n]
    haas_side = (haas_g1 * haas_1 - haas_g2 * haas_2) * (0.65 + 0.35 * wall_gate)

    new_side = s_low + s_hi * side_gain + haas_side
    L_out = mid + new_side
    R_out = mid - new_side
    out = np.stack([L_out, R_out], axis=1)

    # Algebraic mono fold-down verification: 0.5*(L_out + R_out) - mid
    mono_err = 0.5 * (L_out + R_out) - mid
    err_rms = math.sqrt(float(np.mean(mono_err ** 2)))
    mid_rms = math.sqrt(float(np.mean(mid ** 2)) + 1e-30)
    mono_fold_db = 20.0 * math.log10(err_rms / mid_rms) if err_rms > 0.0 else -999.0
    meta = {
        "MonoFoldErr_dB": round(mono_fold_db, 1),
        "HaasTaps": (d1, d2),
        "WallGateMean": round(float(np.mean(wall_gate)), 3),
    }
    return out, meta


def master_v5(args):
    lossless_raw = load_stereo_raw(args.lossless_ref)
    N = len(lossless_raw)
    # Stage 0: Strip raw DC offset cleanly before STFT Wiener projection
    lossless = apply_zero_phase_eq(lossless_raw, [("hp_filtfilt", 20.0, 2)], sr=SR, zero_dc=True)
    lossless -= np.mean(lossless, axis=0, keepdims=True)

    raw_stems = {r: pad_or_trim(load_stereo_raw(find_stem(args.stems_dir, r)), N) for r in ("vocal", "drum", "bass", "other")}
    stem_sum = raw_stems["vocal"] + raw_stems["drum"] + raw_stems["bass"] + raw_stems["other"]
    lag = find_exact_lag(0.5 * (lossless[:, 0] + lossless[:, 1]), 0.5 * (stem_sum[:, 0] + stem_sum[:, 1]), sr=SR)
    if lag != 0:
        print(f"Auto-aligning separated stems by {lag} samples ({lag / SR * 1000:.3f} ms)")
        raw_stems = {k: shift_stereo(v, lag) for k, v in raw_stems.items()}
    stems = wiener_project_stems(lossless, raw_stems, nperseg=4096, hop=1024, power=1.6)

    verse_wins = parse_windows(args.verse_windows)
    chorus_wins = parse_windows(args.chorus_windows)
    solo_wins = parse_windows(args.solo_windows)
    open_low_wins = parse_windows(args.open_low_windows)
    coda_wins = parse_windows(args.coda_window)
    outro_vox_wins = parse_windows(args.outro_vox_window)

    # Stage 1A: Drums (1024-pt transient polish + tight stomp/snap contour)
    drums = stft_transient_vs_wash_drums(stems["drum"], sr=SR, min_hz=1400.0, wash_cut_db=args.drum_wash_cut_db, attack_boost_db=0.9)
    drums = apply_zero_phase_eq(drums, [
        ("hp", 26.0, 2),
        ("bell", 54.0, +0.8, 1.3),
        ("bell", 108.0, +1.1, 1.2),
        ("bell", 380.0, -0.7, 1.3),
        ("bell", 3100.0, +0.9, 1.2),
    ], sr=SR)
    if args.firm_bass_pop:
        # Tighten kick sub overhang slightly so kick hits dry & fast right into the ducked bass pocket
        d_lo = fft_bandpass(drums, 28.0, 125.0, sr=SR, trans_hz=15.0)
        d_det = 0.5 * (d_lo[:, 0] + d_lo[:, 1])
        df = smooth_envelope(d_det, sr=SR, attack_ms=2.5, release_ms=18.0, step=16)
        ds = smooth_envelope(d_det, sr=SR, attack_ms=24.0, release_ms=110.0, step=16)
        ddiff = 20.0 * np.log10((df + 1e-6) / (ds + 1e-6))
        d_att = np.clip(ddiff / 4.5, 0.0, 1.0)
        d_sus = np.clip(-ddiff / 4.0, 0.0, 1.0) * np.clip((20.0 * np.log10(ds + 1e-12) - (-38.0)) / 10.0, 0.0, 1.0)
        drums = (drums - d_lo) + d_lo * db2lin(1.2 * d_att - 0.8 * d_sus)[:, None]

    # Stage 1B: Bass (either classic analog shelf or v5.2 Firm Bass Pop zero-loudness-bloat chain)
    bass_meta = {}
    if args.firm_bass_pop:
        bass, bass_meta = bass_firm_and_pop(
            stems["bass"], drums, sr=SR,
            sub_xover_hz=115.0,
            kick_duck_db=args.bass_kick_duck_db,
            attack_boost_db=args.bass_attack_db,
            sustain_cut_db=args.bass_sustain_db,
            harm_wet=args.bass_harm_wet,
            os_factor=4,
        )
    else:
        bass = apply_zero_phase_eq(stems["bass"], [
            ("hp", 28.0, 2),
            ("bell", 56.0, -1.0, 1.4),
            ("bell", 92.0, +1.0, 1.1),
            ("bell", 215.0, +0.8, 1.1),
        ], sr=SR)
        b_mid = fft_bandpass(bass, 80.0, 600.0, sr=SR, trans_hz=35.0)
        b_pk = float(np.max(np.abs(b_mid))) + 1e-12
        b_sat = b_pk * np.tanh(1.6 * (b_mid / b_pk)) / 1.6
        bass = bass + 0.14 * (b_sat - b_mid)

    # Stage 1C: Other (4096-pt de-haze, breakdown-aware HPF, Chorus-only Side haze trim, Solo spotlight)
    other_clean = stft_harmonic_dehaze_other(
        stems["other"], sr=SR, min_hz=1600.0, haze_cut_db=args.other_haze_cut_db,
        solo_windows=solo_wins, solo_wet=args.solo_dehaze_wet, coda_windows=coda_wins
    )
    other_hpf = apply_zero_phase_eq(other_clean, [
        ("hp", args.other_hpf_hz, 2),
        ("bell", 330.0, -1.3, 1.1),
        ("bell", 520.0, -0.9, 1.3),
    ], sr=SR)
    other_full = apply_zero_phase_eq(other_clean, [
        ("hp", 28.0, 2),
        ("bell", 330.0, -0.6, 1.1),
    ], sr=SR)
    open_mask = raised_cosine_mask(N, open_low_wins, sr=SR, ramp_s=0.35)[:, None]
    other = (1.0 - open_mask) * other_hpf + open_mask * other_full

    # Preserve solo bite while subtly clearing 2.4k for vocals elsewhere
    other_vox_carve = apply_zero_phase_eq(other, [("bell", 2400.0, -0.7, 1.2)], sr=SR)
    solo_mask = raised_cosine_mask(N, solo_wins, sr=SR, ramp_s=0.30)[:, None]
    other = (1.0 - solo_mask) * other_vox_carve + solo_mask * (other * db2lin(args.solo_boost_db))

    # Other-only Chorus Side-haze stabilization (keeps wide stereo choir in Vocals 100% epic!)
    if chorus_wins and args.other_chorus_side_cut_db < 0.0:
        ch_mask = raised_cosine_mask(N, chorus_wins, sr=SR, ramp_s=0.35)
        oM = 0.5 * (other[:, 0] + other[:, 1])
        oS = 0.5 * (other[:, 0] - other[:, 1])
        oS_band = fft_bandpass(np.stack([oS, oS], axis=1), 1500.0, 7500.0, sr=SR, trans_hz=250.0)[:, 0]
        oS_gain = db2lin(args.other_chorus_side_cut_db * ch_mask)
        oS_mod = (oS - oS_band) + oS_band * oS_gain
        other = np.stack([oM + oS_mod, oM - oS_mod], axis=1)

    # Stage 1D: Vocals (chest intact, 630 Hz honk cut, 3.4 kHz presence fill, zero-phase de-esser, vocal glue)
    vox = apply_zero_phase_eq(stems["vocal"], [
        ("hp", 75.0, 2),
        ("bell", 210.0, +0.5, 1.1),
        ("bell", 630.0, -1.1, 1.6),
        ("bell", 1650.0, +0.9, 1.2),
        ("bell", 3400.0, +1.4, 1.1),
    ], sr=SR)
    vox = dynamic_deesser(vox, sr=SR, f_lo=6800.0, f_hi=10500.0, max_cut_db=args.deess_db)
    vox, vox_avg_gr, vox_max_gr = bus_compressor(vox, thresh_db=-16.5, ratio=1.7, attack_ms=14.0, release_ms=85.0, knee_db=5.0, sr=SR)
    vox *= db2lin(args.vox_gain_db)
    if outro_vox_wins and abs(args.outro_vox_lift_db) > 0.01:
        ov_mask = raised_cosine_mask(N, outro_vox_wins, sr=SR, ramp_s=0.45)[:, None]
        vox *= db2lin(args.outro_vox_lift_db * ov_mask)

    # Dynamic vocal pocket ducking on Other & Drums (strictly while vocal is singing)
    vox_env = smooth_envelope(0.5 * (vox[:, 0] + vox[:, 1]), sr=SR, attack_ms=14.0, release_ms=160.0)
    act = np.clip((20.0 * np.log10(vox_env + 1e-12) - (-34.0)) / 18.0, 0.0, 1.0) ** 1.15
    o_mid = fft_bandpass(other, 900.0, 4200.0, sr=SR, trans_hz=150.0)
    other = (other - o_mid) + o_mid * db2lin(args.duck_other_db * act)[:, None]
    d_mid = fft_bandpass(drums, 1400.0, 3800.0, sr=SR, trans_hz=160.0)
    drums = (drums - d_mid) + d_mid * db2lin(args.duck_drums_db * act)[:, None]

    # Stage 2: Macro-Dynamic Arc (gentle verse instrument pocket + chorus drop bloom -> bigger chorus slam)
    if verse_wins and abs(args.verse_pocket_db) > 0.01:
        v_mask = raised_cosine_mask(N, verse_wins, sr=SR, ramp_s=0.40)[:, None]
        inst_g = db2lin(args.verse_pocket_db * v_mask)
        drums *= inst_g
        bass *= inst_g
        other *= inst_g

    # Protect pure acoustic/vinyl coda verbatim (DC-cleaned lossless ref)
    coda_mask = raised_cosine_mask(N, coda_wins, sr=SR, ramp_s=0.60)[:, None] if coda_wins else np.zeros((N, 1))
    mix = vox + drums + bass + other
    if chorus_wins and abs(args.chorus_bloom_db) > 0.01:
        ch_bloom_mask = raised_cosine_mask(N, chorus_wins, sr=SR, ramp_s=0.35)[:, None]
        mix *= db2lin(args.chorus_bloom_db * ch_bloom_mask)
    if coda_wins:
        mix = (1.0 - coda_mask) * mix + coda_mask * lossless

    # Stage 3: Master Bus Upright Stereo Pyramid (M/S) + Solo Side Bloom
    M = 0.5 * (mix[:, 0] + mix[:, 1])
    S = 0.5 * (mix[:, 0] - mix[:, 1])
    M = apply_zero_phase_eq(np.stack([M, M], axis=1), [
        ("hp", 24.0, 3),
        ("bell", 42.0, +0.7, 0.9),
        ("bell", 58.0, -0.9, 1.5),
        ("bell", 175.0, +0.2, 0.8),
        ("bell", 265.0, -0.4, 1.1),
        ("bell", 580.0, -0.5, 1.2),
        ("highshelf", 10500.0, +0.5, 0.7),
    ], sr=SR)[:, 0]
    S = apply_zero_phase_eq(np.stack([S, S], axis=1), [
        ("hp", 135.0, 4),
        ("bell", 350.0, -0.4, 0.8),
        ("highshelf", 7500.0, +1.3, 0.75),
    ], sr=SR)[:, 0]

    if solo_wins and abs(args.solo_side_db) > 0.01:
        s_m = raised_cosine_mask(N, solo_wins, sr=SR, ramp_s=0.35)
        S_hi = apply_zero_phase_eq(np.stack([S, S], axis=1), [("hp", 380.0, 2)], sr=SR)[:, 0]
        S = S + S_hi * (db2lin(args.solo_side_db) - 1.0) * s_m

    mix_ms = np.stack([M + S, M - S], axis=1)
    if coda_wins:
        # Keep pure coda stereo character untouched except clean subsonic HPF
        coda_clean = apply_zero_phase_eq(lossless, [("hp", 24.0, 2)], sr=SR, zero_dc=True)
        mix_ms = (1.0 - coda_mask) * mix_ms + coda_mask * coda_clean

    # Stage 4: Auto-calibrated SSL Slow-Attack Bus Glue (~1.1 dB peak GR) + 4x Silk-Oxide Warmth
    pre_rms = 20.0 * math.log10(math.sqrt(float(np.mean(mix_ms ** 2))) + 1e-12)
    pre = mix_ms * db2lin(-16.0 - pre_rms)
    th = -11.0
    for _ in range(8):
        comped, bus_avg_gr, bus_max_gr = bus_compressor(pre, thresh_db=th, ratio=1.5, attack_ms=30.0, release_ms=75.0, knee_db=4.5, sr=SR)
        if abs(bus_max_gr - args.bus_max_gr) < 0.06:
            break
        th += (bus_max_gr - args.bus_max_gr) * 2.2

    stage2 = apply_silk_oxide_stage(
        comped, drive=args.oxide_drive, bias=args.oxide_bias, wet_mix=args.oxide_wet,
        hf_erasure_max=0.12, sr=SR, os_factor=4
    )

    blumlein_meta = {}
    if args.spark_blumlein:
        # Match raw aligned Other stem scale cleanly to stage2 operating RMS vs lossless_ref
        # (preserves exact other-to-bus proportion regardless of internal -1.5 dBFS oxide headroom normalization)
        bus_scale = math.sqrt(float(np.mean(stage2 ** 2)) + 1e-12) / (math.sqrt(float(np.mean(lossless_raw ** 2)) + 1e-12))
        other_key = raw_stems["other"] * bus_scale
        stage2, blumlein_meta = apply_spark_blumlein_stage(
            stage2, other_key, sr=SR,
            unveil_hz=385.0, unveil_q=0.80, unveil_db=-1.20,
            air_hz=6500.0, air_q=0.70, air_db=1.10,
            side_split_hz=190.0,
            side_base_db=args.blumlein_side_db,
            side_bloom_coeff=args.blumlein_bloom,
            haas_d1_ms=4.50, haas_d2_ms=7.90,
            haas_g1=args.blumlein_haas_g1,
            haas_g2=args.blumlein_haas_g2,
        )

    # Stage 5: Render one or more calibrated loudness targets through 4x Zero-Lag True-Peak Limiter
    targets = [(args.out, args.target_lufs)]
    if args.matched_out and args.matched_lufs is not None:
        targets.append((args.matched_out, args.matched_lufs))

    results = []
    stage2_rms = 20.0 * math.log10(math.sqrt(float(np.mean(stage2 ** 2))) + 1e-12)
    for out_path, tgt_lufs in targets:
        drive_db = (tgt_lufs - stage2_rms) + 0.8
        lufs = lra = tp = 0.0
        for _ in range(4):
            lim = oversampled_zero_lag_limiter(stage2 * db2lin(drive_db), ceiling_db=args.ceiling, sr=SR, os_factor=4)
            lim -= np.mean(lim, axis=0, keepdims=True)
            write_wav_24bit(out_path, lim, sr=SR)
            lufs, lra, tp = measure_ebur128(out_path)
            if abs(tgt_lufs - lufs) <= 0.10:
                break
            drive_db += (tgt_lufs - lufs) * 1.08
        dc_l = float(np.mean(lim[:, 0])) * 100.0
        dc_r = float(np.mean(lim[:, 1])) * 100.0
        pk_db = 20.0 * math.log10(float(np.max(np.abs(lim))) + 1e-12)
        rms_db = 20.0 * math.log10(math.sqrt(float(np.mean(lim ** 2))) + 1e-12)
        # Estimate limiter max gain reduction via pre-lim peak vs ceiling
        pre_pk_db = 20.0 * math.log10(float(np.max(np.abs(stage2 * db2lin(drive_db)))) + 1e-12)
        lim_gr_max = max(0.0, pre_pk_db - args.ceiling)
        info = {
            "path": out_path,
            "target_lufs": tgt_lufs,
            "I_LUFS": round(lufs, 2),
            "LRA_LU": round(lra, 2),
            "TruePeak_dBTP": round(tp, 2),
            "SamplePeak_dBFS": round(pk_db, 2),
            "RMS_dBFS": round(rms_db, 2),
            "Crest_dB": round(pk_db - rms_db, 2),
            "LimiterMaxGR_dB": round(lim_gr_max, 2),
            "BusMaxGR_dB": round(bus_max_gr, 2),
            "VoxMaxGR_dB": round(vox_max_gr, 2),
            "DC_pct": (round(dc_l, 6), round(dc_r, 6)),
            "Samples": len(lim),
            "LagDelta": len(lim) - N,
        }
        results.append(info)
        mode_tags = []
        if args.firm_bass_pop:
            mode_tags.append("FIRM-BASS-POP")
        if args.spark_blumlein:
            mode_tags.append("SPARK-BLUMLEIN-WIDE")
        tag_str = f" [{'+'.join(mode_tags)}]" if mode_tags else ""
        ver_str = "v5.3" if args.spark_blumlein else ("v5.2" if args.firm_bass_pop else "v5.0")
        print(f"Mastered {ver_str}{tag_str}: {out_path}")
        print(f"  EBU R128 : {lufs:.2f} LUFS (target {tgt_lufs:.2f}) | LRA {lra:.2f} LU | TP {tp:+.2f} dBTP | Crest {pk_db - rms_db:.2f} dB")
        print(f"  Dynamics : VoxMaxGR {vox_max_gr:.2f} dB | BusMaxGR {bus_max_gr:.2f} dB | LimiterMaxGR {lim_gr_max:.2f} dB" + (f" | BassSubGR {bass_meta.get('SubMaxGR_dB',0):.2f} dB | KickDuck {bass_meta.get('KickDuckMax_dB',0):.2f} dB" if bass_meta else ""))
        if blumlein_meta:
            print(f"  Blumlein : MonoFoldErr {blumlein_meta['MonoFoldErr_dB']:.1f} dB | HaasTaps {blumlein_meta['HaasTaps']} samp | WallGateMean {blumlein_meta['WallGateMean']:.3f}")
        print(f"  Integrity: N={len(lim)} (delta {len(lim)-N}) | DC=({dc_l:+.6f}%, {dc_r:+.6f}%)")

    if args.report_json:
        os.makedirs(os.path.dirname(os.path.abspath(args.report_json)), exist_ok=True)
        with open(args.report_json, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)


def main():
    p = argparse.ArgumentParser(description="NeverRender Labs v5.0 Hybrid Forensic & Silk-Analog Mastering Engine")
    p.add_argument("--stems-dir", required=True)
    p.add_argument("--lossless-ref", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--target-lufs", type=float, default=-12.0)
    p.add_argument("--matched-out", default="", help="Optional second output WAV loudness-matched for blind A/B")
    p.add_argument("--matched-lufs", type=float, default=None)
    p.add_argument("--ceiling", type=float, default=-1.00)
    p.add_argument("--verse-windows", default="")
    p.add_argument("--chorus-windows", default="")
    p.add_argument("--solo-windows", default="")
    p.add_argument("--open-low-windows", default="", help="Breakdown/intro/outro windows where Other keeps full low-end")
    p.add_argument("--coda-window", default="")
    p.add_argument("--outro-vox-window", default="")
    p.add_argument("--other-hpf-hz", type=float, default=145.0)
    p.add_argument("--drum-wash-cut-db", type=float, default=-3.0)
    p.add_argument("--other-haze-cut-db", type=float, default=-3.8)
    p.add_argument("--other-chorus-side-cut-db", type=float, default=-2.0)
    p.add_argument("--solo-dehaze-wet", type=float, default=0.15)
    p.add_argument("--solo-boost-db", type=float, default=0.6)
    p.add_argument("--solo-side-db", type=float, default=1.5)
    p.add_argument("--vox-gain-db", type=float, default=0.9)
    p.add_argument("--outro-vox-lift-db", type=float, default=0.8)
    p.add_argument("--deess-db", type=float, default=-2.4)
    p.add_argument("--duck-other-db", type=float, default=-1.8)
    p.add_argument("--duck-drums-db", type=float, default=-0.6)
    p.add_argument("--verse-pocket-db", type=float, default=-0.8)
    p.add_argument("--chorus-bloom-db", type=float, default=0.55)
    p.add_argument("--bus-max-gr", type=float, default=1.10)
    p.add_argument("--oxide-drive", type=float, default=1.22)
    p.add_argument("--oxide-bias", type=float, default=-0.13)
    p.add_argument("--oxide-wet", type=float, default=0.40)
    p.add_argument("--firm-bass-pop", action="store_true", help="Enable RMS-locked tight/firm bass pop chain (sub leveler, kick sub-duck, transient pop, 4x harmonics)")
    p.add_argument("--bass-kick-duck-db", type=float, default=-3.4)
    p.add_argument("--bass-attack-db", type=float, default=3.2)
    p.add_argument("--bass-sustain-db", type=float, default=-1.4)
    p.add_argument("--bass-harm-wet", type=float, default=0.28)
    p.add_argument("--spark-blumlein", action="store_true", help="Enable v5.3 Spark Blumlein 4.5ms+7.9ms Mono-Safe Wide-Stage + Low-Mid Un-Veil bus")
    p.add_argument("--blumlein-side-db", type=float, default=2.15)
    p.add_argument("--blumlein-bloom", type=float, default=0.07)
    p.add_argument("--blumlein-haas-g1", type=float, default=0.145)
    p.add_argument("--blumlein-haas-g2", type=float, default=0.085)
    p.add_argument("--report-json", default="")
    master_v5(p.parse_args())


if __name__ == "__main__":
    main()
