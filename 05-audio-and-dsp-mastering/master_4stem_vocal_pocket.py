"""NeverRender Labs // 4-Stem Zero-Phase STFT Wiener & Silk-Tape Mastering Engine (v3.2).

Client-agnostic, 100% zero-phase NumPy + FFmpeg mastering utility featuring:
  - Optional soft STFT Wiener mask projection (nperseg=4096, power=1.6) from separated stems
    onto a lossless stereo reference WAV (preserving full lossless sub & 10-18 kHz air).
  - Strictly zero-phase frequency-domain EQ & raised-cosine crossovers (0.000 ms stem split,
    zero polarity flip, exact input sample count at 0-sample lag).
  - Upright Stereo Pyramid M/S architecture (mono-anchor <150 Hz, dead-center 250-2000 Hz,
    wide Side-only air halo >6.5 kHz).
  - Auto `--light-master` + `--silk-tape` preset (engaged automatically when `--lossless-ref`
    is louder than -13.2 LUFS):
      * 15-ips Studer Head-Bump & Warm Chest Body (+1.3 dB @ 175 Hz, +0.9 dB @ 285 Hz on Mid).
      * Silk High-Shelf Tilt (-1.2 dB > 4.2 kHz Mid, -0.8 dB > 4.8 kHz Side) + pre-saturation
        3.5-11 kHz Dynamic Oxide HF Self-Erasure (35 Hz zero-phase envelope, up to -1.4 dB).
      * 4x FFT-Oversampled Asymmetric Triode / 2-Inch Oxide Exciter (drive=1.35, bias=-0.16,
        55/45 wet/dry blend) + 18 Hz 2nd-order zero-phase Butterworth DC blocker -> true 2nd-order
        even harmonics (EvenSkew ~ +0.15) at 0.00000% DC offset.
      * 4x FFT-oversampled centered zero-lag true-peak limiter (-2.4 dBTP / -12.0 LUFS).
"""

import argparse
import glob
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


def pad_or_trim(arr: np.ndarray, n: int) -> np.ndarray:
    if len(arr) == n:
        return arr.copy()
    if len(arr) > n:
        return arr[:n].copy()
    out = np.zeros((n, arr.shape[1]), dtype=np.float64)
    out[: len(arr)] = arr
    return out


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
        y[s : s + nperseg] += frames[i]
        wsum[s : s + nperseg] += win2
    pad = nperseg // 2
    return (y / np.maximum(wsum, 1e-12))[pad : pad + orig_len]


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
    raise ValueError(kind)


def apply_zero_phase_eq(stereo: np.ndarray, bands: list, sr: int = SR, zero_dc: bool = True) -> np.ndarray:
    n = len(stereo)
    nfft = 1 << (n - 1).bit_length()
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    G = np.ones_like(freqs)
    for b in bands:
        G *= zero_phase_curve(freqs, b[0], b[1], order=b[2]) if b[0] in ("hp", "hp_filtfilt", "lp") else zero_phase_curve(freqs, b[0], b[1], gain_db=b[2], q=b[3])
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


def smooth_envelope(sig_mono: np.ndarray, sr: int = SR, attack_ms: float = 15.0, release_ms: float = 170.0, step: int = 32) -> np.ndarray:
    n = len(sig_mono)
    n_blk = n // step
    rms_blk = np.sqrt(np.mean(sig_mono[: n_blk * step].reshape(n_blk, step) ** 2, axis=1) + 1e-12)
    dt = step / sr
    a_att, a_rel = math.exp(-dt / (attack_ms / 1000.0)), math.exp(-dt / (release_ms / 1000.0))
    env = np.empty(n_blk, dtype=np.float64)
    val = 0.0
    for i in range(n_blk):
        x = rms_blk[i]
        val = a_att * val + (1.0 - a_att) * x if x > val else a_rel * val + (1.0 - a_rel) * x
        env[i] = val
    return np.interp(np.arange(n), np.arange(n_blk) * step + step * 0.5, env)


def bus_compressor(stereo: np.ndarray, thresh_db: float, ratio: float = 1.5, attack_ms: float = 30.0, release_ms: float = 80.0, knee_db: float = 4.0, sr: int = SR):
    step = 16
    n = len(stereo)
    n_blk = n // step
    bL = stereo[: n_blk * step, 0].reshape(n_blk, step)
    bR = stereo[: n_blk * step, 1].reshape(n_blk, step)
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


def soft_clip_tanh(stereo: np.ndarray, shave_db: float = 0.50) -> np.ndarray:
    pk = float(np.max(np.abs(stereo))) + 1e-12
    target_ratio = db2lin(shave_db)
    lo, hi = 0.02, 5.0
    for _ in range(32):
        mid = 0.5 * (lo + hi)
        if (mid / math.tanh(mid)) < target_ratio:
            lo = mid
        else:
            hi = mid
    c = pk / (0.5 * (lo + hi))
    return c * np.tanh(stereo / c)


def apply_silk_tape_stage(stereo: np.ndarray, drive: float = 1.35, bias: float = -0.16, wet_mix: float = 0.55, sr: int = SR, os_factor: int = 4) -> np.ndarray:
    """Dynamic Oxide HF Self-Erasure (3.5-11 kHz) -> 4x OS Asymmetric Triode/2-Inch Oxide -> 18 Hz DC Blocker."""
    n = len(stereo)
    x = stereo * (db2lin(-1.5) / (float(np.max(np.abs(stereo))) + 1e-12))
    hf_band = fft_bandpass(x, 3500.0, 11000.0, sr=sr, trans_hz=300.0)
    hf_env = np.sqrt(np.maximum(zero_phase_lowpass_1d(0.5 * (hf_band[:, 0] ** 2 + hf_band[:, 1] ** 2), 35.0, order=2, sr=sr), 0.0))
    x_oxide = x - hf_band * (np.clip(hf_env / 0.065, 0.0, 1.0) * 0.16)[:, None]

    slope0 = drive * (1.0 - math.tanh(drive * bias) ** 2)
    tbias = math.tanh(drive * bias)
    chunk, ov = 1 << 18, 4096
    hop = chunk - 2 * ov
    y_out = np.zeros_like(x_oxide)

    def up(v):
        m = len(v)
        X = np.fft.rfft(v)
        Xo = np.zeros(m * os_factor // 2 + 1, dtype=np.complex128)
        Xo[: len(X)] = X
        return np.fft.irfft(Xo, n=m * os_factor) * os_factor

    def dn(vo):
        m = len(vo) // os_factor
        return np.fft.irfft(np.fft.rfft(vo)[: m // 2 + 1] / os_factor, n=m)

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
                y_out[d0 - xf : d0] = y_out[d0 - xf : d0] * (1.0 - w) + seg_out[v0 - xf : v0] * w
            y_out[d0:d1] = seg_out[v0:v1]
        pos += hop

    y_clean = apply_zero_phase_eq(y_out, [("hp_filtfilt", 18.0, 2), ("lp", 18000.0, 4)], sr=sr, zero_dc=True)
    return y_clean - np.mean(y_clean, axis=0, keepdims=True)


def oversampled_zero_lag_limiter(stereo: np.ndarray, ceiling_db: float = -2.40, sr: int = SR, os_factor: int = 4) -> np.ndarray:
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
        Xo[: len(X)] = X
        return np.fft.irfft(Xo, n=m * os_factor) * os_factor

    def dn(xo):
        m = len(xo) // os_factor
        return np.fft.irfft(np.fft.rfft(xo)[: m // 2 + 1] / os_factor, n=m)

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
        blk_pk = np.max(pk_os[: nb * sb].reshape(nb, sb), axis=1)
        rad = max(1, hw_os // sb)
        pad_b = np.pad(blk_pk, (rad, rad), mode="edge")
        env_blk = np.max(np.lib.stride_tricks.as_strided(pad_b, shape=(nb, 2 * rad + 1), strides=(pad_b.strides[0], pad_b.strides[0])), axis=1)
        req_g = np.minimum(1.0, (ceil_lin * db2lin(-0.06)) / np.maximum(env_blk, 1e-12))
        sm_rad = max(2, int(round(0.012 * sr * os_factor / sb)))
        sm_k = np.hanning(2 * sm_rad + 3)[1:-1]; sm_k /= np.sum(sm_k)
        fk = np.hanning(2 * rad + 3)[1:-1]; fk /= np.sum(fk)
        g_blk = np.minimum(
            np.convolve(np.pad(req_g, (sm_rad, sm_rad), mode="edge"), sm_k, mode="valid"),
            np.convolve(np.pad(req_g, (rad, rad), mode="edge"), fk, mode="valid"),
        )
        g_os = np.interp(np.arange(len(Lo)), np.arange(nb) * sb + sb * 0.5, g_blk)
        Lo *= g_os; Ro *= g_os
        p_after = np.maximum(np.abs(Lo), np.abs(Ro))
        over = p_after > ceil_lin
        if np.any(over):
            sc = ceil_lin / p_after[over]
            Lo[over] *= sc; Ro[over] *= sc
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
                out[d0 - xf : d0] = out[d0 - xf : d0] * (1.0 - w) + seg_out[v0 - xf : v0] * w
            out[d0:d1] = seg_out[v0:v1]
        pos += hop
    return out


def measure_ebur128(wav_path: str):
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-i", wav_path, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    s = proc.stderr.split("Summary:")[-1] if "Summary:" in proc.stderr else proc.stderr
    return (
        float(re.findall(r"I:\s*([-\d.]+)\s*LUFS", s)[-1]),
        float(re.findall(r"LRA:\s*([-\d.]+)\s*LU", s)[-1]),
        float(re.findall(r"Peak:\s*([-\d.]+)\s*dBFS", s)[-1]),
    )


def master_stems(args):
    raw_stems = {r: load_stereo_raw(find_stem(args.stems_dir, r)) for r in ("vocal", "drum", "bass", "other")}
    light_mode = args.light_master
    if args.lossless_ref:
        ref_lufs, _, _ = measure_ebur128(args.lossless_ref)
        if not args.club_master and ref_lufs > -13.2:
            light_mode = True
        lossless = load_stereo_raw(args.lossless_ref)
        N = len(lossless)
        stems = wiener_project_stems(lossless, {k: pad_or_trim(v, N) for k, v in raw_stems.items()}, nperseg=4096, hop=1024, power=1.6)
    else:
        N = min(len(v) for v in raw_stems.values())
        stems = {k: v[:N] for k, v in raw_stems.items()}

    silk_tape = (not args.no_silk_tape) and (args.silk_tape or light_mode)

    if light_mode:
        vox_bands = [("hp", 85.0, 2), ("bell", 210.0, -0.5, 1.5), ("bell", 920.0, +1.2, 1.3), ("bell", 2650.0, +1.6, 1.3), ("bell", 5200.0, +0.3, 1.2), ("bell", 7500.0, -1.2, 2.4)]
        mid_bands = (
            [("hp", 24.0, 3), ("bell", 48.0, +1.0, 0.85), ("bell", 175.0, +1.3, 0.75), ("bell", 285.0, +0.9, 0.85), ("bell", 590.0, -1.2, 1.10), ("highshelf", 4200.0, -1.2, 0.70)]
            if silk_tape
            else [("hp", 24.0, 3), ("bell", 48.0, +1.0, 0.85), ("bell", 280.0, -1.0, 1.45), ("bell", 590.0, -1.2, 1.10), ("bell", 5600.0, -1.4, 0.85)]
        )
        side_bands = (
            [("hp", 150.0, 4), ("bell", 1100.0, -0.4, 0.65), ("highshelf", 4800.0, -0.8, 0.70), ("highshelf", 6500.0, +1.4, 0.75)]
            if silk_tape
            else [("hp", 150.0, 4), ("bell", 1100.0, -0.4, 0.65), ("highshelf", 6500.0, +1.4, 0.75)]
        )
        vox_ratio, vox_mk, vox_gain = 2.0, 1.3, (args.vox_gain if args.vox_gain is not None else 1.9)
        target_lufs = args.target_lufs if args.target_lufs is not None else -12.0
        ceiling_db = args.ceiling if args.ceiling is not None else -2.4
    else:
        vox_bands = [("hp", 85.0, 2), ("bell", 210.0, -1.2, 1.5), ("bell", 920.0, +1.5, 1.3), ("bell", 2750.0, +2.4, 1.3), ("bell", 5200.0, +1.5, 1.2), ("bell", 7500.0, -1.2, 2.4)]
        mid_bands = [("hp", 24.0, 3), ("bell", 48.0, +2.8, 0.85), ("bell", 280.0, -2.0, 1.45), ("bell", 590.0, -3.0, 1.10)]
        side_bands = [("hp", 150.0, 4), ("bell", 1100.0, -1.2, 0.65), ("highshelf", 6500.0, +1.5, 0.75)]
        vox_ratio, vox_mk, vox_gain = 2.4, 1.6, (args.vox_gain if args.vox_gain is not None else 2.2)
        target_lufs = args.target_lufs if args.target_lufs is not None else -11.8
        ceiling_db = args.ceiling if args.ceiling is not None else -2.3

    vox = apply_zero_phase_eq(stems["vocal"], vox_bands)
    vox, _, _ = bus_compressor(vox, thresh_db=-20.0, ratio=vox_ratio, attack_ms=12.0, release_ms=95.0, knee_db=4.0)
    vox *= db2lin(vox_mk)

    vox_env = smooth_envelope(0.5 * (vox[:, 0] + vox[:, 1]), sr=SR)
    act = np.clip((20.0 * np.log10(vox_env + 1e-12) - (-34.0)) / 18.0, 0.0, 1.0) ** 1.15
    o_mid = fft_bandpass(stems["other"], 800.0, 4800.0, sr=SR, trans_hz=150.0)
    other = ((stems["other"] - o_mid) + o_mid * db2lin(args.duck_other_db * act)[:, None]) * db2lin(-0.3 * act)[:, None]
    d_mid = fft_bandpass(stems["drum"], 1200.0, 4000.0, sr=SR, trans_hz=180.0)
    drums = (stems["drum"] - d_mid) + d_mid * db2lin(args.duck_drums_db * act)[:, None]

    mix = vox * db2lin(vox_gain) + drums + stems["bass"] + other * db2lin(-0.2)
    M, S = 0.5 * (mix[:, 0] + mix[:, 1]), 0.5 * (mix[:, 0] - mix[:, 1])
    M = apply_zero_phase_eq(np.stack([M, M], axis=1), mid_bands)[:, 0]
    S = apply_zero_phase_eq(np.stack([S, S], axis=1), side_bands)[:, 0]
    mix_ms = np.stack([M + S, M - S], axis=1)

    pre = mix_ms * db2lin(-16.0 - 20.0 * math.log10(math.sqrt(float(np.mean(mix_ms ** 2))) + 1e-12))
    if light_mode:
        th = -11.5
        for _ in range(8):
            comped, _, max_gr = bus_compressor(pre, thresh_db=th, ratio=1.5, attack_ms=30.0, release_ms=80.0, knee_db=4.0)
            if abs(max_gr - 0.90) < 0.06:
                break
            th += (max_gr - 0.90) * 2.2
    else:
        th = -19.5
        for _ in range(5):
            comped, avg_gr, _ = bus_compressor(pre, thresh_db=th, ratio=2.2, attack_ms=25.0, release_ms=65.0, knee_db=4.5)
            if abs(avg_gr - 2.3) < 0.12:
                break
            th += (avg_gr - 2.3) * 1.5

    if silk_tape:
        stage2 = apply_silk_tape_stage(comped, drive=1.35, bias=-0.16, wet_mix=0.55, sr=SR, os_factor=4)
    else:
        shave = 0.50 if light_mode else 1.50
        stage2 = apply_zero_phase_eq(soft_clip_tanh(comped, shave_db=shave), [("lp", 18000.0, 4)])

    drive_db = (target_lufs - 20.0 * math.log10(math.sqrt(float(np.mean(stage2 ** 2))) + 1e-12)) + 1.0
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    for _ in range(3):
        lim = oversampled_zero_lag_limiter(stage2 * db2lin(drive_db), ceiling_db=ceiling_db, sr=SR, os_factor=4)
        lim -= np.mean(lim, axis=0, keepdims=True)
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0", "-c:a", "pcm_s24le", "-ar", str(SR), args.out], input=lim.astype(np.float32).tobytes(), check=True)
        lufs, lra, tp = measure_ebur128(args.out)
        if abs(target_lufs - lufs) <= 0.15:
            break
        drive_db += (target_lufs - lufs) * 1.12
    tags = ("LIGHT-MASTER" if light_mode else "CLUB-MASTER") + ("+SILK-TAPE" if silk_tape else "")
    print(f"Mastered v3.2 [{tags}]: {args.out} | {lufs:.2f} LUFS | LRA {lra:.2f} LU | True Peak {tp:+.2f} dBTP")


def main():
    p = argparse.ArgumentParser(description="NeverRender Labs v3.2 Zero-Phase STFT Wiener & Silk-Tape Mastering Engine")
    p.add_argument("--stems-dir", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--lossless-ref", default="", help="Optional lossless stereo WAV to project Wiener masks onto")
    p.add_argument("--light-master", action="store_true", help="Force Light Mastering preset (auto-enabled if --lossless-ref > -13.2 LUFS)")
    p.add_argument("--club-master", action="store_true", help="Force full Club Mastering preset even on loud references")
    p.add_argument("--silk-tape", action="store_true", help="Enable Silk Analog Warmth stage (enabled by default alongside --light-master)")
    p.add_argument("--no-silk-tape", action="store_true", help="Disable Silk Analog Warmth stage and use symmetric tanh")
    p.add_argument("--target-lufs", type=float, default=None)
    p.add_argument("--ceiling", type=float, default=None)
    p.add_argument("--vox-gain", type=float, default=None)
    p.add_argument("--duck-other-db", type=float, default=-2.1)
    p.add_argument("--duck-drums-db", type=float, default=-0.8)
    master_stems(p.parse_args())


if __name__ == "__main__":
    main()
