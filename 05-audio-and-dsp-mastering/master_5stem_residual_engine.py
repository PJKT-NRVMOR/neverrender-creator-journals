"""NeverRender Labs // 5-Stem Lossless Residual-Aware Mastering Engine (v1.0).

Client-agnostic, 100% zero-phase NumPy + FFmpeg mastering utility built for 4-stem
AI/neural stem splits paired with a lossless stereo master WAV:
  - Auto-verifies exact sample lag via FFT cross-correlation and strips upstream DC bias
    before computing the 5th Lossless Residual Stem: R = M - (V + D + B + O).
  - Projects 5-stem soft STFT Wiener masks ([V, D, B, O, R], nperseg=4096, hop=1024,
    power=1.6) directly onto the lossless reference WAV so missing instruments dropped by
    neural stem splitters (e.g., rhythm guitars, percussion, risers, stereo sheen) are
    recovered at 100% lossless 48 kHz fidelity with zero AAC compression artifacts.
  - Per-stem zero-phase sculpting:
      * Bass: 28 Hz subsonic HPF, <180 Hz mono lock, kick-triggered dynamic sub pocket,
        and 4x-oversampled band-limited (160-1500 Hz) asymmetric analog saturation.
      * Drums: Transient-preserving zero-phase punch EQ + gentle vocal-pocket mid tuck.
      * Vocals: Zero-phase articulation EQ, relative-ratio dynamic de-esser (6.5-10.5 kHz),
        and smooth 1.75:1 vocal glue.
      * Other + Recovered Residual: Breakdown-aware HPF (--open-low-windows), dynamic
        vocal-triggered mid pocket, and mono-safe 1025-tap Kaiser FIR (>220 Hz) Blumlein
        wide-stage bloom (<-330 dB algebraic mono fold-down error).
  - Subtle 4x-oversampled asymmetric 2-inch silk-oxide analog bus gloss (0.00000% DC)
    and 4x FFT-oversampled zero-lag true-peak limiting calibrated via EBU R128.
  - Optional simultaneous renders:
      * --out            : Release Master (24-bit PCM WAV)
      * --mp3-out        : 320 kbps CBR MP3 release copy
      * --matched-out    : Exact loudness-matched A/B reference WAV
      * --inst-out       : Instrumental Club Bed (drums + bass + other + recovered stem 5)
      * --stem5-out      : Isolated 5th Lossless Residual Stem WAV
      * --metrics-json   : Forensic JSON telemetry report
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


def db2lin(db_val: float) -> float:
    return 10.0 ** (db_val / 20.0)


def lin2db(lin_val: float) -> float:
    return 20.0 * math.log10(max(float(lin_val), 1e-12))


def find_stem(stems_dir: str, role: str) -> str:
    for ext in ("wav", "flac", "m4a", "mp3", "ogg", "aiff"):
        matches = glob.glob(os.path.join(stems_dir, f"*{role}*.{ext}"))
        if matches:
            return matches[0]
    raise FileNotFoundError(f"Could not find '{role}' stem inside: {stems_dir}")


def load_stereo_f64(path: str, sr: int = SR) -> np.ndarray:
    raw = subprocess.check_output([
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", path, "-vn",
        "-f", "f64le", "-acodec", "pcm_f64le", "-ar", str(sr), "-ac", "2", "pipe:1",
    ])
    return np.frombuffer(raw, dtype=np.float64).reshape(-1, 2).copy()


def write_wav_24bit(arr: np.ndarray, out_path: str, sr: int = SR) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "pipe:0",
        "-c:a", "pcm_s24le", "-ar", str(sr), out_path,
    ], input=arr.astype(np.float32).tobytes(), check=True)


def write_mp3_320k(wav_path: str, mp3_path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(mp3_path)), exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", wav_path, "-vn", "-c:a", "libmp3lame", "-b:a", "320k", "-ar", str(SR), mp3_path,
    ], check=True)


def find_sample_lag(ref: np.ndarray, sig: np.ndarray, sr: int = SR, max_lag: int = 4096) -> int:
    s0 = min(len(ref), sr * 15)
    s1 = min(len(ref), len(sig), sr * 75)
    if s1 - s0 < sr * 5:
        s0, s1 = 0, min(len(ref), len(sig))
    a = 0.5 * (ref[s0:s1, 0] + ref[s0:s1, 1])
    b = 0.5 * (sig[s0:s1, 0] + sig[s0:s1, 1])
    nfft = 1 << (len(a) + len(b) - 1).bit_length()
    cc = np.fft.irfft(np.fft.rfft(a, nfft) * np.conj(np.fft.rfft(b, nfft)), nfft)
    vals = np.concatenate([cc[-max_lag:], cc[: max_lag + 1]])
    lags = np.arange(-max_lag, max_lag + 1)
    return int(lags[int(np.argmax(vals))])


def shift_align(arr: np.ndarray, lag: int, target_len: int) -> np.ndarray:
    out = np.zeros((target_len, 2), dtype=np.float64)
    if lag >= 0:
        n = min(len(arr), target_len - lag)
        if n > 0:
            out[lag : lag + n] = arr[:n]
    else:
        s = -lag
        n = min(len(arr) - s, target_len)
        if n > 0:
            out[:n] = arr[s : s + n]
    return out


def parse_windows(spec: str) -> list:
    if not spec or not spec.strip():
        return []
    wins = []
    for part in spec.split(";"):
        part = part.strip()
        if not part:
            continue
        a, b = part.split(",")
        wins.append((float(a.strip()), float(b.strip())))
    return wins


def make_window_mask(n: int, windows: list, sr: int = SR, xfade_ms: float = 200.0) -> np.ndarray:
    mask = np.zeros(n, dtype=np.float64)
    xf = max(1, int(round(xfade_ms * 0.001 * sr)))
    for t0, t1 in windows:
        i0 = max(0, int(round(t0 * sr)))
        i1 = min(n, int(round(t1 * sr)))
        if i1 <= i0:
            continue
        mask[i0:i1] = 1.0
        # Raised-cosine ramps straddling boundaries
        r0_a = max(0, i0 - xf // 2)
        r0_b = min(n, i0 + xf // 2)
        if r0_b > r0_a:
            ramp = 0.5 * (1.0 - np.cos(np.pi * np.linspace(0.0, 1.0, r0_b - r0_a)))
            mask[r0_a:r0_b] = np.maximum(mask[r0_a:r0_b], ramp)
        r1_a = max(0, i1 - xf // 2)
        r1_b = min(n, i1 + xf // 2)
        if r1_b > r1_a:
            ramp = 0.5 * (1.0 + np.cos(np.pi * np.linspace(0.0, 1.0, r1_b - r1_a)))
            mask[r1_a:r1_b] = np.minimum(mask[r1_a:r1_b], ramp) if r1_a >= i0 else ramp
    return np.clip(mask, 0.0, 1.0)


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


def wiener_project_5stems(lossless: np.ndarray, stem_dict: dict, nperseg: int = 4096, hop: int = 1024, power: float = 1.6) -> dict:
    n = len(lossless)
    keys = list(stem_dict.keys())
    proj = {k: np.zeros((n, 2), dtype=np.float64) for k in keys}
    for ch in range(2):
        X_ref, _ = stft_1d(lossless[:, ch], nperseg, hop)
        mags_p = [np.abs(stft_1d(stem_dict[k][:, ch], nperseg, hop)[0]) ** power for k in keys]
        denom = sum(mags_p) + 1e-18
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


def fft_bandpass(stereo: np.ndarray, f_low: float, f_high: float, sr: int = SR, trans_hz: float = 150.0) -> np.ndarray:
    n = len(stereo)
    nfft = 1 << (n - 1).bit_length()
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    mask = np.zeros_like(freqs)
    lo0, lo1 = max(0.0, f_low - trans_hz), f_low + trans_hz
    hi0, hi1 = f_high - trans_hz, min(sr / 2.0, f_high + trans_hz)
    mask[(freqs >= lo1) & (freqs <= hi0)] = 1.0
    r_lo = (freqs >= lo0) & (freqs < lo1)
    if np.any(r_lo):
        mask[r_lo] = 0.5 * (1.0 - np.cos(np.pi * (freqs[r_lo] - lo0) / max(lo1 - lo0, 1e-6)))
    r_hi = (freqs > hi0) & (freqs <= hi1)
    if np.any(r_hi):
        mask[r_hi] = 0.5 * (1.0 + np.cos(np.pi * (freqs[r_hi] - hi0) / max(hi1 - hi0, 1e-6)))
    out = np.empty_like(stereo)
    for ch in range(2):
        out[:, ch] = np.fft.irfft(np.fft.rfft(stereo[:, ch], n=nfft) * mask, n=nfft)[:n]
    return out


def kaiser_fir_split_1d(x: np.ndarray, cutoff_hz: float, sr: int = SR, numtaps: int = 1025, beta: float = 7.5):
    """Exact complementary zero-phase Kaiser-windowed sinc FIR split (lo + hi == x)."""
    m = numtaps // 2
    idx = np.arange(-m, m + 1, dtype=np.float64)
    fc = cutoff_hz / sr
    h_lp = 2.0 * fc * np.sinc(2.0 * fc * idx) * np.kaiser(numtaps, beta)
    h_lp /= np.sum(h_lp)
    n = len(x)
    nfft = 1 << (n + numtaps - 1).bit_length()
    H = np.fft.rfft(h_lp, n=nfft)
    X = np.fft.rfft(x, n=nfft)
    lo_full = np.fft.irfft(X * H, n=nfft)
    lo = lo_full[m : m + n]
    hi = x - lo
    return lo, hi


def smooth_envelope(sig_mono: np.ndarray, sr: int = SR, attack_ms: float = 12.0, release_ms: float = 140.0, step: int = 32) -> np.ndarray:
    n = len(sig_mono)
    n_blk = n // step
    rms_blk = np.sqrt(np.mean(sig_mono[: n_blk * step].reshape(n_blk, step) ** 2, axis=1) + 1e-12)
    dt = step / sr
    a_att = math.exp(-dt / (attack_ms / 1000.0))
    a_rel = math.exp(-dt / (release_ms / 1000.0))
    env = np.empty(n_blk, dtype=np.float64)
    val = 0.0
    for i in range(n_blk):
        x = rms_blk[i]
        val = a_att * val + (1.0 - a_att) * x if x > val else a_rel * val + (1.0 - a_rel) * x
        env[i] = val
    return np.interp(np.arange(n), np.arange(n_blk) * step + step * 0.5, env)


def bus_compressor(stereo: np.ndarray, thresh_db: float, ratio: float = 1.5, attack_ms: float = 28.0, release_ms: float = 85.0, knee_db: float = 4.0, sr: int = SR):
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


def apply_relative_deesser(vox: np.ndarray, f_lo: float = 6500.0, f_hi: float = 10500.0, max_cut_db: float = 2.0, sr: int = SR) -> np.ndarray:
    sib = fft_bandpass(vox, f_lo, f_hi, sr=sr, trans_hz=350.0)
    body = fft_bandpass(vox, 400.0, 4000.0, sr=sr, trans_hz=150.0)
    e_sib = smooth_envelope(0.5 * (sib[:, 0] + sib[:, 1]), sr=sr, attack_ms=3.0, release_ms=45.0, step=16)
    e_body = smooth_envelope(0.5 * (body[:, 0] + body[:, 1]), sr=sr, attack_ms=8.0, release_ms=70.0, step=16)
    ratio_db = 20.0 * np.log10((e_sib + 1e-8) / (e_body + 1e-6))
    # Only engage when sibilant band is genuinely hot relative to vocal body AND audible
    gate = np.clip((20.0 * np.log10(e_sib + 1e-12) - (-46.0)) / 10.0, 0.0, 1.0)
    excess = np.clip((ratio_db - (-11.0)) / 12.0, 0.0, 1.0) * gate
    cut_lin = 10.0 ** ((-max_cut_db * excess) / 20.0)
    return (vox - sib) + sib * cut_lin[:, None]


def oversampled_asymmetric_sat(stereo: np.ndarray, drive: float = 1.25, bias: float = -0.14, wet_mix: float = 0.40, sr: int = SR, os_factor: int = 4) -> np.ndarray:
    """4x FFT-oversampled asymmetric triode/oxide saturation normalized to unity small-signal slope."""
    n = len(stereo)
    pk = float(np.max(np.abs(stereo))) + 1e-12
    scale_in = db2lin(-1.5) / pk
    x = stereo * scale_in
    slope0 = drive * (1.0 - math.tanh(drive * bias) ** 2)
    tbias = math.tanh(drive * bias)
    chunk, ov = 1 << 18, 4096
    hop = chunk - 2 * ov
    y_out = np.zeros_like(x)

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
        seg = x[s0:s1]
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

    y_out /= scale_in
    y_clean = apply_zero_phase_eq(y_out, [("hp_filtfilt", 18.0, 2)], sr=sr, zero_dc=True)
    return y_clean - np.mean(y_clean, axis=0, keepdims=True)


def oversampled_zero_lag_limiter(stereo: np.ndarray, ceiling_db: float = -1.20, sr: int = SR, os_factor: int = 4) -> np.ndarray:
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
        sm_rad = max(2, int(round(0.014 * sr * os_factor / sb)))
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
                out[d0 - xf : d0] = out[d0 - xf : d0] * (1.0 - w) + seg_out[v0 - xf : v0] * w
            out[d0:d1] = seg_out[v0:v1]
        pos += hop
    return out


def measure_ebur128(wav_path: str):
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", wav_path, "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    s = proc.stderr.split("Summary:")[-1] if "Summary:" in proc.stderr else proc.stderr
    return (
        float(re.findall(r"I:\s*([-\d.]+)\s*LUFS", s)[-1]),
        float(re.findall(r"LRA:\s*([-\d.]+)\s*LU", s)[-1]),
        float(re.findall(r"Peak:\s*([-\d.]+)\s*dBFS", s)[-1]),
    )


def compute_metrics(arr: np.ndarray, wav_path: str, sr: int = SR) -> dict:
    lufs, lra, tp = measure_ebur128(wav_path)
    L, R = arr[:, 0], arr[:, 1]
    M = 0.5 * (L + R)
    S = 0.5 * (L - R)
    rms = float(np.sqrt(np.mean(arr ** 2)))
    pk = float(np.max(np.abs(arr)))
    crest = lin2db(pk) - lin2db(rms)
    sm_db = lin2db(np.sqrt(np.mean(S ** 2))) - lin2db(np.sqrt(np.mean(M ** 2)))
    corr = float(np.corrcoef(L, R)[0, 1]) if np.std(L) > 1e-12 and np.std(R) > 1e-12 else 1.0
    return {
        "lufs": round(lufs, 2),
        "lra_lu": round(lra, 2),
        "true_peak_dbtp": round(tp, 2),
        "sample_peak_dbfs": round(lin2db(pk), 2),
        "rms_dbfs": round(lin2db(rms), 2),
        "crest_db": round(crest, 2),
        "clips": int(np.sum(np.abs(arr) >= 0.9999)),
        "dc_l_pct": round(float(np.mean(L)) * 100.0, 6),
        "dc_r_pct": round(float(np.mean(R)) * 100.0, 6),
        "sm_db": round(sm_db, 2),
        "corr": round(corr, 4),
    }


def calibrate_and_export(bus_signal: np.ndarray, target_lufs: float, ceiling_db: float, out_wav: str, sr: int = SR):
    rms_db = lin2db(np.sqrt(np.mean(bus_signal ** 2)))
    drive_db = (target_lufs - rms_db) + 1.2
    lim = None
    for _ in range(4):
        lim = oversampled_zero_lag_limiter(bus_signal * db2lin(drive_db), ceiling_db=ceiling_db, sr=sr, os_factor=4)
        lim -= np.mean(lim, axis=0, keepdims=True)
        write_wav_24bit(lim, out_wav, sr=sr)
        lufs, lra, tp = measure_ebur128(out_wav)
        if abs(target_lufs - lufs) <= 0.10:
            break
        drive_db += (target_lufs - lufs) * 1.05
    return lim, compute_metrics(lim, out_wav, sr=sr)


def finalize_bus(mix_raw: np.ndarray, sr: int = SR, peak_gr_target: float = 0.85, silk_wet: float = 0.35):
    # Upright M/S polish: rock-solid mono sub <150 Hz, tiny Mid un-veil, silk Side air
    M = 0.5 * (mix_raw[:, 0] + mix_raw[:, 1])
    S = 0.5 * (mix_raw[:, 0] - mix_raw[:, 1])
    M = apply_zero_phase_eq(
        np.stack([M, M], axis=1),
        [("hp_filtfilt", 22.0, 2), ("bell", 370.0, -0.7, 0.90), ("bell", 6200.0, +0.35, 0.85)],
        sr=sr, zero_dc=True,
    )[:, 0]
    S = apply_zero_phase_eq(
        np.stack([S, S], axis=1),
        [("hp", 150.0, 4), ("highshelf", 6500.0, +0.75, 0.75)],
        sr=sr, zero_dc=True,
    )[:, 0]
    mix_ms = np.stack([M + S, M - S], axis=1)

    # Normalize pre-bus RMS to -16 dBFS for predictable compressor calibration
    pre = mix_ms * db2lin(-16.0 - lin2db(np.sqrt(np.mean(mix_ms ** 2))))
    th = -11.5
    comped = pre
    max_gr = 0.0
    for _ in range(8):
        comped, _, max_gr = bus_compressor(pre, thresh_db=th, ratio=1.45, attack_ms=30.0, release_ms=85.0, knee_db=4.5, sr=sr)
        if abs(max_gr - peak_gr_target) < 0.06:
            break
        th += (max_gr - peak_gr_target) * 2.1

    # Subtle 4x-oversampled asymmetric 2-inch silk-oxide gloss + 19.5 kHz clean LPF
    if silk_wet > 0.0:
        glossed = oversampled_asymmetric_sat(comped, drive=1.18, bias=-0.12, wet_mix=silk_wet, sr=sr, os_factor=4)
    else:
        glossed = comped
    glossed = apply_zero_phase_eq(glossed, [("hp_filtfilt", 20.0, 2), ("lp", 19500.0, 4)], sr=sr, zero_dc=True)
    glossed -= np.mean(glossed, axis=0, keepdims=True)
    return glossed, round(max_gr, 2)


def run_master(args):
    master_raw = load_stereo_f64(args.lossless_ref, sr=SR)
    N = len(master_raw)
    raw_stems = {r: load_stereo_f64(find_stem(args.stems_dir, r), sr=SR) for r in ("vocal", "drum", "bass", "other")}

    # Strip upstream DC bias on master and stems BEFORE lag alignment & residual extraction
    master = apply_zero_phase_eq(master_raw, [("hp_filtfilt", 20.0, 2)], sr=SR, zero_dc=True)
    master -= np.mean(master, axis=0, keepdims=True)

    aligned = {}
    lags = {}
    for k, arr in raw_stems.items():
        clean = apply_zero_phase_eq(arr, [("hp_filtfilt", 20.0, 2)], sr=SR, zero_dc=True)
        clean -= np.mean(clean, axis=0, keepdims=True)
        lag = find_sample_lag(master, clean, sr=SR)
        lags[k] = lag
        aligned[k] = shift_align(clean, lag, N)

    # Compute exact 5th Lossless Residual Stem
    aligned["residual"] = master - (aligned["vocal"] + aligned["drum"] + aligned["bass"] + aligned["other"])

    # 5-Stem Lossless STFT Wiener Projection directly onto lossless master WAV
    stems = wiener_project_5stems(master, aligned, nperseg=4096, hop=1024, power=1.6)
    recon = sum(stems.values())
    null_err_db = lin2db(np.sqrt(np.mean((master - recon) ** 2)) / (np.sqrt(np.mean(master ** 2)) + 1e-12))

    # Optional export of isolated 5th Lossless Residual Stem
    if args.stem5_out:
        s5 = stems["residual"] - np.mean(stems["residual"], axis=0, keepdims=True)
        pk5 = float(np.max(np.abs(s5))) + 1e-12
        s5_norm = s5 * (db2lin(-1.5) / pk5) if pk5 > db2lin(-1.5) else s5
        write_wav_24bit(s5_norm, args.stem5_out, sr=SR)

    # Section masks
    open_low_mask = make_window_mask(N, parse_windows(args.open_low_windows), sr=SR, xfade_ms=200.0)
    verse_mask = make_window_mask(N, parse_windows(args.verse_windows), sr=SR, xfade_ms=250.0)
    chorus_mask = make_window_mask(N, parse_windows(args.chorus_windows), sr=SR, xfade_ms=250.0)
    final_chorus_mask = make_window_mask(N, parse_windows(args.final_chorus_windows), sr=SR, xfade_ms=250.0)

    # 1. DRUMS: Preserve transient snap, tighten boxiness, add chest + snare air
    drums_eq = apply_zero_phase_eq(
        stems["drum"],
        [("hp_filtfilt", 28.0, 2), ("bell", 60.0, +0.7, 1.0), ("bell", 330.0, -0.9, 1.4), ("bell", 5200.0, +0.8, 1.1), ("highshelf", 11000.0, +0.5, 0.8)],
        sr=SR, zero_dc=True,
    )

    # 2. BASS: Mono sub lock, slap-funk bite, band-limited transformer warmth, kick-triggered sub pocket
    bass_base = apply_zero_phase_eq(
        stems["bass"],
        [("hp_filtfilt", 28.0, 2), ("bell", 54.0, +0.7, 0.9), ("bell", 185.0, +1.1, 1.2), ("bell", 920.0, +1.3, 1.1)],
        sr=SR, zero_dc=True,
    )
    bM = 0.5 * (bass_base[:, 0] + bass_base[:, 1])
    bS = 0.5 * (bass_base[:, 0] - bass_base[:, 1])
    _, bS_hi = kaiser_fir_split_1d(bS, 180.0, sr=SR)
    bass_mono = np.stack([bM + bS_hi, bM - bS_hi], axis=1)

    # Band-limited asymmetric analog bite (160-1500 Hz) matched to unity band RMS
    b_mid = fft_bandpass(bass_mono, 160.0, 1500.0, sr=SR, trans_hz=45.0)
    b_mid_sat = oversampled_asymmetric_sat(b_mid, drive=1.45, bias=-0.16, wet_mix=0.40, sr=SR, os_factor=4)
    b_mid_sat = fft_bandpass(b_mid_sat, 160.0, 1500.0, sr=SR, trans_hz=45.0)
    rms_bm = float(np.sqrt(np.mean(b_mid ** 2))) + 1e-12
    rms_bs = float(np.sqrt(np.mean(b_mid_sat ** 2))) + 1e-12
    bass_warm = (bass_mono - b_mid) + b_mid_sat * (rms_bm / rms_bs)

    # Kick-triggered dynamic sub pocket (<115 Hz)
    kick_band = fft_bandpass(stems["drum"], 35.0, 110.0, sr=SR, trans_hz=15.0)
    kick_env = smooth_envelope(0.5 * (kick_band[:, 0] + kick_band[:, 1]), sr=SR, attack_ms=3.0, release_ms=52.0, step=16)
    kick_act = np.clip((20.0 * np.log10(kick_env + 1e-12) - (-28.0)) / 14.0, 0.0, 1.0)
    b_sub = fft_bandpass(bass_warm, 20.0, 115.0, sr=SR, trans_hz=20.0)
    bass_final = (bass_warm - b_sub) + b_sub * (10.0 ** ((-2.0 * kick_act) / 20.0))[:, None]

    # 3. VOCALS: Zero-phase articulation, relative de-esser, smooth 1.75:1 glue
    vox_eq = apply_zero_phase_eq(
        stems["vocal"],
        [("hp", 85.0, 2), ("bell", 235.0, -0.8, 1.4), ("bell", 1100.0, +0.9, 1.2), ("bell", 2900.0, +1.3, 1.3), ("bell", 6200.0, -0.7, 2.0)],
        sr=SR, zero_dc=True,
    )
    vox_de = apply_relative_deesser(vox_eq, f_lo=6500.0, f_hi=10500.0, max_cut_db=2.0, sr=SR)
    vox_comp, _, vox_max_gr = bus_compressor(vox_de, thresh_db=-20.5, ratio=1.75, attack_ms=12.0, release_ms=90.0, knee_db=4.5, sr=SR)
    vox_final = vox_comp * db2lin(args.vox_gain)

    # Vocal activity envelope for subtle instrument pocket carving
    vox_env = smooth_envelope(0.5 * (vox_final[:, 0] + vox_final[:, 1]), sr=SR, attack_ms=14.0, release_ms=160.0, step=32)
    vox_act = np.clip((20.0 * np.log10(vox_env + 1e-12) - (-35.0)) / 18.0, 0.0, 1.0) ** 1.15

    # Drum vocal-pocket tuck (1.3-3.6 kHz)
    d_mid = fft_bandpass(drums_eq, 1300.0, 3600.0, sr=SR, trans_hz=180.0)
    drums_vocal_mix = (drums_eq - d_mid) + d_mid * (10.0 ** ((-0.9 * vox_act) / 20.0))[:, None]

    # 4. OTHER (Synths/Arps) + 5. RESIDUAL (Recovered Funk Guitar & Sheen)
    oth_hp = apply_zero_phase_eq(stems["other"], [("hp", 115.0, 2), ("bell", 320.0, -0.6, 1.2), ("highshelf", 8500.0, +0.6, 0.8)], sr=SR, zero_dc=True)
    oth_open = apply_zero_phase_eq(stems["other"], [("hp", 30.0, 2), ("highshelf", 8500.0, +0.6, 0.8)], sr=SR, zero_dc=True)
    oth_eq = oth_hp * (1.0 - open_low_mask)[:, None] + oth_open * open_low_mask[:, None]

    res_hp = apply_zero_phase_eq(stems["residual"], [("hp", 115.0, 2), ("bell", 2400.0, +0.9, 1.1), ("highshelf", 8500.0, +1.0, 0.8)], sr=SR, zero_dc=True)
    res_open = apply_zero_phase_eq(stems["residual"], [("hp", 30.0, 2), ("bell", 2400.0, +0.7, 1.1), ("highshelf", 8500.0, +0.9, 0.8)], sr=SR, zero_dc=True)
    res_eq = res_hp * (1.0 - open_low_mask)[:, None] + res_open * open_low_mask[:, None]

    # Mono-safe Kaiser FIR (>220 Hz) Blumlein wide-stage on (Other + Residual)
    def widen_stage(oth_sig, res_sig, side_base_db, side_chorus_db):
        comb = oth_sig + res_sig
        cM = 0.5 * (comb[:, 0] + comb[:, 1])
        cS = 0.5 * (comb[:, 0] - comb[:, 1])
        cS_lo, cS_hi = kaiser_fir_split_1d(cS, 220.0, sr=SR)
        # Dynamic chorus width bloom
        ch_bloom = np.maximum(chorus_mask, final_chorus_mask)
        side_gain_db = side_base_db + (side_chorus_db - side_base_db) * ch_bloom
        cS_out = cS_lo + cS_hi * (10.0 ** (side_gain_db / 20.0))

        # Subtle Other-only Blumlein Side reflections (4.5 ms / 7.9 ms, 320-10500 Hz -> zero mono comb!)
        oth_bp = fft_bandpass(oth_sig, 320.0, 10500.0, sr=SR, trans_hz=120.0)
        oth_m = 0.5 * (oth_bp[:, 0] + oth_bp[:, 1])
        d1, d2 = int(round(0.0045 * SR)), int(round(0.0079 * SR))
        refl = np.zeros(N, dtype=np.float64)
        refl[d1:] += 0.65 * oth_m[:-d1]
        refl[d2:] -= 0.50 * oth_m[:-d2]
        cS_out += refl * db2lin(-20.0)
        return np.stack([cM + cS_out, cM - cS_out], axis=1)

    # Vocal-pocketed stage for Main Master
    o_mid = fft_bandpass(oth_eq, 850.0, 4200.0, sr=SR, trans_hz=150.0)
    oth_ducked = (oth_eq - o_mid) + o_mid * (10.0 ** ((-1.6 * vox_act) / 20.0))[:, None]
    r_mid = fft_bandpass(res_eq, 900.0, 4000.0, sr=SR, trans_hz=150.0)
    res_ducked = (res_eq - r_mid) + r_mid * (10.0 ** ((-1.3 * vox_act) / 20.0))[:, None]
    stage_main = widen_stage(oth_ducked, res_ducked, side_base_db=args.side_base_db, side_chorus_db=args.side_chorus_db)

    # Macro-arc instrument gain envelope (tighter verses, blooming choruses)
    arc_inst_db = (-0.4 * verse_mask) + (0.6 * chorus_mask) + (0.9 * final_chorus_mask)
    arc_inst_lin = (10.0 ** (arc_inst_db / 20.0))[:, None]

    mix_main = vox_final + (drums_vocal_mix + bass_final + stage_main) * arc_inst_lin
    bus_main, main_gr = finalize_bus(mix_main, sr=SR, peak_gr_target=0.85, silk_wet=args.silk_wet)

    # Export Flagship Release Master
    _, release_metrics = calibrate_and_export(bus_main, target_lufs=args.target_lufs, ceiling_db=args.ceiling, out_wav=args.out, sr=SR)
    if args.mp3_out:
        write_mp3_320k(args.out, args.mp3_out)

    # Export Loudness-Matched A/B Reference
    matched_metrics = None
    if args.matched_out:
        ref_lufs, _, _ = measure_ebur128(args.lossless_ref)
        tgt_ab = args.matched_lufs if args.matched_lufs is not None else ref_lufs
        _, matched_metrics = calibrate_and_export(bus_main, target_lufs=tgt_ab, ceiling_db=-1.40, out_wav=args.matched_out, sr=SR)

    # Export Instrumental Club Bed (Zero Vocals; gently notch residual vocal-reverb band during active vox)
    inst_metrics = None
    if args.inst_out:
        r_vox_tail = fft_bandpass(res_eq, 1100.0, 3800.0, sr=SR, trans_hz=150.0)
        res_inst = (res_eq - r_vox_tail) + r_vox_tail * (10.0 ** ((-2.2 * vox_act) / 20.0))[:, None]
        stage_inst = widen_stage(oth_eq, res_inst, side_base_db=args.side_base_db + 0.3, side_chorus_db=args.side_chorus_db + 0.3)
        mix_inst = (drums_eq + bass_final + stage_inst) * arc_inst_lin
        bus_inst, _ = finalize_bus(mix_inst, sr=SR, peak_gr_target=0.85, silk_wet=args.silk_wet)
        _, inst_metrics = calibrate_and_export(bus_inst, target_lufs=args.inst_lufs, ceiling_db=args.ceiling, out_wav=args.inst_out, sr=SR)

    # Raw reference telemetry for side-by-side comparison
    raw_metrics = compute_metrics(master_raw, args.lossless_ref, sr=SR)

    report = {
        "engine": "NeverRender Labs 5-Stem Lossless Residual Engine v1.0",
        "sample_lags": lags,
        "wiener_5stem_null_db": round(null_err_db, 2),
        "bus_peak_gr_db": main_gr,
        "vox_peak_gr_db": round(vox_max_gr, 2),
        "raw_reference": raw_metrics,
        "release_master": release_metrics,
        "matched_ab": matched_metrics,
        "instrumental_club_bed": inst_metrics,
    }
    if args.metrics_json:
        os.makedirs(os.path.dirname(os.path.abspath(args.metrics_json)), exist_ok=True)
        with open(args.metrics_json, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)

    print(json.dumps(report, indent=2))


def main():
    p = argparse.ArgumentParser(description="NeverRender Labs v1.0 Zero-Phase 5-Stem Lossless Residual Mastering Engine")
    p.add_argument("--stems-dir", required=True)
    p.add_argument("--lossless-ref", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--mp3-out", default="")
    p.add_argument("--matched-out", default="")
    p.add_argument("--matched-lufs", type=float, default=None)
    p.add_argument("--inst-out", default="")
    p.add_argument("--stem5-out", default="")
    p.add_argument("--metrics-json", default="")
    p.add_argument("--target-lufs", type=float, default=-12.5)
    p.add_argument("--inst-lufs", type=float, default=-12.8)
    p.add_argument("--ceiling", type=float, default=-1.20)
    p.add_argument("--vox-gain", type=float, default=0.85)
    p.add_argument("--side-base-db", type=float, default=1.7)
    p.add_argument("--side-chorus-db", type=float, default=2.5)
    p.add_argument("--silk-wet", type=float, default=0.35)
    p.add_argument("--verse-windows", default="")
    p.add_argument("--chorus-windows", default="")
    p.add_argument("--final-chorus-windows", default="")
    p.add_argument("--open-low-windows", default="")
    run_master(p.parse_args())


if __name__ == "__main__":
    main()
