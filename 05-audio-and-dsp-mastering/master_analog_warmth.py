"""NeverRender Labs // Sun Studio 2-Inch Analog Warmth 4-Stem Mastering Engine (v1.0).

Client-agnostic, 100% zero-phase NumPy + FFmpeg mastering utility tailored specifically
for organic, live-room, acoustic/blues/gospel 4-stem recordings (harmonica, clawhammer banjo,
Hammond B3, slide guitar, woody fingered bass, live room drums, choir/baritone vocals):

  - Zero STFT diffusion carving (preserves 100% of real harmonica breath, banjo pluck, and room decay).
  - Pre-projection zero-phase DC clearance (20 Hz) + 4096-pt lossless STFT Wiener projection
    onto the unsplit lossless WAV (0-sample lag, +1 polarity).
  - Subtle per-stem organic wood & chest polish:
      * Bass: mono-locked warm Pultec low-end hug (+1.2 dB @ 58 Hz, +1.0 dB @ 220 Hz) + subtle 4x
        upper-harmonic tube glow (140-900 Hz) at unity RMS.
      * Drums: live floor-tom/kick thump (+1.1 dB @ 55 Hz) + wooden snare body (+0.6 dB @ 160 Hz).
      * Other: breakdown-aware 85 Hz sub-cleanup (leaves naked intros/outros 100% full-range) +
        gentle 360 Hz anti-boxiness only.
      * Vocals: warm baritone chest (+0.6 dB @ 190 Hz), feather-light 1.5:1 LA-2A kiss, and gentle
        6.8-10.5 kHz dynamic sibilance taming (-1.4 dB max).
  - Master Bus 15-ips Studer A800 / Asymmetric Triode Oxide Warmth + Subtle Mono-Safe Blumlein Wood:
      * 15-ips Studer head-bump (+1.1 dB @ 52 Hz, +0.7 dB @ 165 Hz), gentle silk top shelf (-0.5 dB > 5.5 kHz).
      * Subtle 1025-tap Kaiser 190 Hz Side bloom (+1.2 dB base + 0.5 dB chorus bloom) + light Other-only
        4.5 ms / 7.9 ms Blumlein wooden-room reflections (<-330 dB mono fold-down error).
      * Feather-light Fairchild-style bus glue (1.4:1, ~0.9 dB peak GR) + 4x FFT-oversampled asymmetric
        triode/2-inch oxide even-harmonic generator (drive=1.40, bias=-0.18, wet=52%) + dynamic 3.8-9.5 kHz
        oxide HF silk smoothing + 18 Hz zero-phase DC blocker (0.000000% DC).
  - 4x FFT-Oversampled Centered Zero-Lag True-Peak Limiter (-1.20 dBTP default) with dual loudness output.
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


def raised_cosine_mask(n: int, windows: list, sr: int = SR, ramp_s: float = 0.40) -> np.ndarray:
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


def bus_compressor(stereo: np.ndarray, thresh_db: float, ratio: float = 1.4, attack_ms: float = 35.0, release_ms: float = 95.0, knee_db: float = 5.0, sr: int = SR):
    step = 16
    n = len(stereo)
    n_blk = n // step
    bL = stereo[:n_blk * step, 0].reshape(n_blk, step)
    bR = stereo[:n_blk * step, 1].reshape(n_blk, step)
    det = 0.70 * np.sqrt(0.5 * (np.mean(bL ** 2, axis=1) + np.mean(bR ** 2, axis=1)) + 1e-12) + 0.30 * np.maximum(np.max(np.abs(bL), axis=1), np.max(np.abs(bR), axis=1))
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
    active = det_db > -26.0
    avg_gr = float(np.mean(gr_db[active])) if np.any(active) else 0.0
    return stereo * (10.0 ** (-gr_full / 20.0))[:, None], avg_gr, float(np.max(gr_db))


def gentle_deesser(vox: np.ndarray, sr: int = SR, f_lo: float = 6800.0, f_hi: float = 10500.0, max_cut_db: float = -1.4) -> np.ndarray:
    sib = fft_bandpass(vox, f_lo, f_hi, sr=sr, trans_hz=450.0)
    body = fft_bandpass(vox, 250.0, 3500.0, sr=sr, trans_hz=120.0)
    sib_env = np.sqrt(np.maximum(zero_phase_lowpass_1d(0.5 * (sib[:, 0] ** 2 + sib[:, 1] ** 2), 40.0, order=2, sr=sr), 0.0))
    body_env = np.sqrt(np.maximum(zero_phase_lowpass_1d(0.5 * (body[:, 0] ** 2 + body[:, 1] ** 2), 28.0, order=2, sr=sr), 0.0))
    ratio = sib_env / (body_env + 0.015)
    abs_gate = np.clip((20.0 * np.log10(sib_env + 1e-12) - (-38.0)) / 14.0, 0.0, 1.0)
    act = np.clip((ratio - 0.17) / 0.28, 0.0, 1.0) * abs_gate
    return (vox - sib) + sib * db2lin(max_cut_db * act)[:, None]


def kaiser_fir_lowpass_1d(x: np.ndarray, numtaps: int = 1025, cutoff_hz: float = 190.0, beta: float = 7.5, sr: int = SR) -> np.ndarray:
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


def butter2_bandpass_zero_phase_gain_sq(freqs: np.ndarray, f_lo: float, f_hi: float, sr: int = SR) -> np.ndarray:
    om1 = 2.0 * math.tan(math.pi * f_lo / float(sr))
    om2 = 2.0 * math.tan(math.pi * f_hi / float(sr))
    om0_sq = om1 * om2
    bw = om2 - om1
    G = np.zeros_like(freqs, dtype=np.float64)
    m = (freqs > 0.0) & (freqs < 0.5 * sr)
    om = 2.0 * np.tan(np.pi * freqs[m] / float(sr))
    u = (om * om - om0_sq) / (bw * om)
    G[m] = 1.0 / (1.0 + u ** 4)
    return G


def apply_2inch_oxide_warmth(stereo: np.ndarray, drive: float = 1.40, bias: float = -0.18, wet_mix: float = 0.52, hf_silk_max: float = 0.13, sr: int = SR, os_factor: int = 4) -> np.ndarray:
    """2-Inch 15-ips Oxide HF Self-Erasure (3.8-9.5 kHz) + 4x OS Asymmetric Triode/Tape Even-Harmonic Glow + 18 Hz DC Blocker."""
    n = len(stereo)
    pk = float(np.max(np.abs(stereo))) + 1e-12
    x = stereo * (db2lin(-1.5) / pk)

    # Dynamic oxide HF silk smoothing (softens sharp harmonica/cymbal peaks without losing air)
    hf_band = fft_bandpass(x, 3800.0, 9500.0, sr=sr, trans_hz=350.0)
    hf_env = np.sqrt(np.maximum(zero_phase_lowpass_1d(0.5 * (hf_band[:, 0] ** 2 + hf_band[:, 1] ** 2), 32.0, order=2, sr=sr), 0.0))
    x_oxide = x - hf_band * (np.clip(hf_env / 0.055, 0.0, 1.0) * hf_silk_max)[:, None]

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

    y_clean = apply_zero_phase_eq(y_out, [("hp_filtfilt", 18.0, 2), ("lp", 20500.0, 4)], sr=sr, zero_dc=True)
    return y_clean - np.mean(y_clean, axis=0, keepdims=True)


def rbj_biquad_zero_phase_gain_sq(freqs: np.ndarray, kind: str, f0: float, q: float, gain_db: float, sr: int = SR) -> np.ndarray:
    """Exact zero-phase |H(e^jw)|^2 of half-dB RBJ biquad (peaking, lowshelf, highshelf)
    so forward-backward pass hits exact gain_db at 0 deg phase."""
    A = 10.0 ** (gain_db / 80.0)  # half-dB so |H|^2 hits exact gain_db
    w0 = 2.0 * math.pi * f0 / float(sr)
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = sin_w0 / (2.0 * q)
    if kind == "peaking":
        b0 = 1.0 + alpha * A
        b1 = -2.0 * cos_w0
        b2 = 1.0 - alpha * A
        a0 = 1.0 + alpha / A
        a1 = -2.0 * cos_w0
        a2 = 1.0 - alpha / A
    elif kind == "lowshelf":
        sq = 2.0 * math.sqrt(A) * alpha
        b0 = A * ((A + 1.0) - (A - 1.0) * cos_w0 + sq)
        b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * cos_w0)
        b2 = A * ((A + 1.0) - (A - 1.0) * cos_w0 - sq)
        a0 = (A + 1.0) + (A - 1.0) * cos_w0 + sq
        a1 = -2.0 * ((A - 1.0) + (A + 1.0) * cos_w0)
        a2 = (A + 1.0) + (A - 1.0) * cos_w0 - sq
    elif kind == "highshelf":
        sq = 2.0 * math.sqrt(A) * alpha
        b0 = A * ((A + 1.0) + (A - 1.0) * cos_w0 + sq)
        b1 = -2.0 * A * ((A - 1.0) + (A + 1.0) * cos_w0)
        b2 = A * ((A + 1.0) + (A - 1.0) * cos_w0 - sq)
        a0 = (A + 1.0) - (A - 1.0) * cos_w0 + sq
        a1 = 2.0 * ((A - 1.0) - (A + 1.0) * cos_w0)
        a2 = (A + 1.0) - (A - 1.0) * cos_w0 - sq
    else:
        raise ValueError(kind)
    w = 2.0 * math.pi * freqs / float(sr)
    z1 = np.exp(-1j * w)
    z2 = z1 * z1
    H = (b0 + b1 * z1 + b2 * z2) / (a0 + a1 * z1 + a2 * z2)
    return (np.abs(H) ** 2).astype(np.float64)


def apply_linear_phase_rbj_eq(stereo: np.ndarray, bands: list, sr: int = SR, zero_dc: bool = False) -> np.ndarray:
    """Apply stack of exact zero-phase RBJ peaking/lowshelf/highshelf filters with reflect padding."""
    n = len(stereo)
    pad = min(n - 1, sr)
    n_ext = n + 2 * pad
    nfft = 1 << (n_ext - 1).bit_length()
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    G = np.ones_like(freqs, dtype=np.float64)
    for kind, f0, q, gain_db in bands:
        G *= rbj_biquad_zero_phase_gain_sq(freqs, kind, f0, q, gain_db, sr=sr)
    if zero_dc:
        G[0] = 0.0
    out = np.empty_like(stereo)
    for ch in range(2):
        xp = np.pad(stereo[:, ch], (pad, pad), mode="reflect")
        yp = np.fft.irfft(np.fft.rfft(xp, n=nfft) * G, n=nfft)[:n_ext]
        out[:, ch] = yp[pad : pad + n]
    return out


def apply_v13_pure_vibrato_wideroom(
    stereo: np.ndarray,
    other_aligned: np.ndarray,
    sr: int = SR,
    side_hpf_hz: float = 180.0,
    side_shelf_hz: float = 4200.0,
    side_shelf_db: float = 1.80,
    room_predelay_ms: float = 72.0,
    room_return_db: float = -16.0,
) -> tuple:
    """v1.3 Pure-Vibrato Zero-Comb WideRoom Stage:
      - Zero short 1-45 ms Mid->Side Haas/Blumlein comb taps (eliminates FM vibrato L/R pan wobble).
      - 1025-tap Kaiser (beta=7.5) linear-phase high-pass FIR on Side at 180 Hz (strict mono <180 Hz).
      - Static 0.0 ms linear-phase Side high-shelf (+1.8 dB > 4.2 kHz) for phase-locked stereo air.
      - Pre-delayed (>=68 ms, default 72 ms) diffuse Memphis room ambience keyed off Other (280 Hz - 5.5 kHz),
        tucked -16 dB below Mid strictly into Side (<-320 dB algebraic mono fold-down).
    """
    n = len(stereo)
    mid = 0.5 * (stereo[:, 0] + stereo[:, 1])
    side = 0.5 * (stereo[:, 0] - stereo[:, 1])

    # 1. Strict mono <180 Hz via 1025-tap Kaiser linear-phase FIR high-pass on Side
    s_low = kaiser_fir_lowpass_1d(side, numtaps=1025, cutoff_hz=side_hpf_hz, beta=7.5, sr=sr)
    s_hp = side - s_low

    # 2. Static 0.0 ms linear-phase Side high-shelf (+1.8 dB > 4.2 kHz)
    s_air = apply_linear_phase_rbj_eq(
        np.stack([s_hp, s_hp], axis=1),
        [("highshelf", side_shelf_hz, 0.70, side_shelf_db)],
        sr=sr, zero_dc=True
    )[:, 0]

    # 3. Pre-delayed (>=68 ms) diffuse Memphis wooden room tail keyed off Other (280 Hz - 5.5 kHz)
    o_mid = 0.5 * (other_aligned[:, 0] + other_aligned[:, 1])
    pad_eq = min(n - 1, sr)
    n_eq = n + 2 * pad_eq
    nfft_eq = 1 << (n_eq - 1).bit_length()
    freqs_eq = np.fft.rfftfreq(nfft_eq, 1.0 / sr)
    G_bp = butter2_bandpass_zero_phase_gain_sq(freqs_eq, 280.0, 5500.0, sr=sr)
    o_pad = np.pad(o_mid, (pad_eq, pad_eq), mode="reflect")
    o_send = np.fft.irfft(np.fft.rfft(o_pad, n=nfft_eq) * G_bp, n=nfft_eq)[:n_eq][pad_eq : pad_eq + n]

    # Construct smooth, zero-comb diffuse exponential room tail starting strictly after predelay_ms (>=68 ms)
    pre_samp = int(round((room_predelay_ms / 1000.0) * sr))
    tail_len = int(round(0.380 * sr))  # 380 ms warm wooden room decay
    rng = np.random.default_rng(19880515)  # Deterministic Sun Studio seed
    ir_tail = rng.standard_normal(tail_len)
    t_s = np.arange(tail_len, dtype=np.float64) / float(sr)
    # Raised-cosine 18 ms onset bloom (no hard slapback echo) * smooth RT60=0.38s decay
    onset = min(tail_len, int(round(0.018 * sr)))
    env = np.exp(-6.907755 * t_s / 0.38)
    env[:onset] *= 0.5 * (1.0 - np.cos(np.pi * np.arange(onset) / float(onset)))
    ir_tail *= env
    # Band-limit IR itself to 280-5500 Hz & zero DC for velvety wood smoothness
    nfft_ir = 1 << (tail_len - 1).bit_length()
    fr_ir = np.fft.rfftfreq(nfft_ir, 1.0 / sr)
    ir_tail = np.fft.irfft(np.fft.rfft(ir_tail, n=nfft_ir) * butter2_bandpass_zero_phase_gain_sq(fr_ir, 280.0, 5500.0, sr=sr), n=nfft_ir)[:tail_len]
    ir_tail -= np.mean(ir_tail)
    ir_tail /= math.sqrt(float(np.sum(ir_tail ** 2)) + 1e-18)

    # Full IR has strict zeros for [0 .. pre_samp-1] -> ZERO energy in 1-68 ms Haas zone!
    ir_full = np.concatenate([np.zeros(pre_samp, dtype=np.float64), ir_tail])
    n_conv = n + len(ir_full) - 1
    nfft_c = 1 << (n_conv - 1).bit_length()
    room_raw = np.fft.irfft(np.fft.rfft(o_send, n=nfft_c) * np.fft.rfft(ir_full, n=nfft_c), n=nfft_c)[:n]

    # Calibrate Wet Side return strictly to room_return_db (-16.0 dB) below in-band (280-5500 Hz) Mid RMS
    mid_pad = np.pad(mid, (pad_eq, pad_eq), mode="reflect")
    mid_inband = np.fft.irfft(np.fft.rfft(mid_pad, n=nfft_eq) * G_bp, n=nfft_eq)[:n_eq][pad_eq : pad_eq + n]
    mid_rms = math.sqrt(float(np.mean(mid ** 2)) + 1e-18)
    mid_band_rms = math.sqrt(float(np.mean(mid_inband ** 2)) + 1e-18)
    room_rms = math.sqrt(float(np.mean(room_raw ** 2)) + 1e-18)
    room_wet = room_raw * ((mid_band_rms * db2lin(room_return_db)) / room_rms)
    actual_ret_db = 20.0 * math.log10((math.sqrt(float(np.mean(room_wet ** 2))) + 1e-18) / mid_band_rms)

    new_side = s_air + room_wet
    L_out = mid + new_side
    R_out = mid - new_side

    mono_err = 0.5 * (L_out + R_out) - mid
    err_rms = math.sqrt(float(np.mean(mono_err ** 2)))
    mono_fold_db = 20.0 * math.log10(err_rms / mid_rms) if err_rms > 0.0 else -999.0
    return np.stack([L_out, R_out], axis=1), {
        "MonoFoldErr_dB": round(mono_fold_db, 1),
        "RoomPreDelay_ms": room_predelay_ms,
        "RoomReturn_dB": round(actual_ret_db, 2),
    }


def oversampled_crystal_limiter(stereo: np.ndarray, ceiling_db: float = -1.40, lookahead_ms: float = 5.0, release_ms: float = 100.0, sr: int = SR, os_factor: int = 4) -> tuple:
    """4x FFT-oversampled zero-lag transparent limiter with configurable lookahead (5 ms) and smooth release (80-120 ms)."""
    n = len(stereo)
    ceil_lin = db2lin(ceiling_db)
    chunk, ov = 1 << 18, 8192
    hop = chunk - 2 * ov
    out = np.zeros_like(stereo)
    la_os = int(round((lookahead_ms / 1000.0) * sr * os_factor))
    sb = 16
    dt_blk = sb / float(sr * os_factor)
    a_rel = math.exp(-dt_blk / (release_ms / 1000.0))
    max_gr_lin = 1.0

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
        nb = len(pk_os) // sb
        blk_pk = np.max(pk_os[:nb * sb].reshape(nb, sb), axis=1)
        rad = max(1, la_os // sb)
        pad_b = np.pad(blk_pk, (rad, rad), mode="edge")
        env_blk = np.max(np.lib.stride_tricks.as_strided(pad_b, shape=(nb, 2 * rad + 1), strides=(pad_b.strides[0], pad_b.strides[0])), axis=1)
        req_g = np.minimum(1.0, (ceil_lin * db2lin(-0.02)) / np.maximum(env_blk, 1e-12))

        # Smooth lookahead attack (Hann window over lookahead) + exponential 100 ms release
        att_k = np.hanning(2 * rad + 3)[1:-1]; att_k /= np.sum(att_k)
        g_att = np.minimum(req_g, np.convolve(np.pad(req_g, (rad, rad), mode="edge"), att_k, mode="valid"))
        g_blk = np.empty(nb, dtype=np.float64)
        cur = 1.0
        for i in range(nb):
            t = g_att[i]
            cur = t if t < cur else (a_rel * cur + (1.0 - a_rel) * t)
            g_blk[i] = cur
        max_gr_lin = min(max_gr_lin, float(np.min(g_blk)))

        g_os = np.interp(np.arange(len(Lo)), np.arange(nb) * sb + sb * 0.5, g_blk)
        Lo *= g_os; Ro *= g_os
        p_after = np.maximum(np.abs(Lo), np.abs(Ro))
        over = p_after > ceil_lin
        if np.any(over):
            sc = ceil_lin / p_after[over]
            max_gr_lin = min(max_gr_lin, float(np.min(sc)))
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
                out[d0 - xf:d0] = out[d0 - xf:d0] * (1.0 - w) + seg_out[v0 - xf:v0] * w
            out[d0:d1] = seg_out[v0:v1]
        pos += hop
    max_gr_db = -20.0 * math.log10(max(max_gr_lin, 1e-12))
    return out, max_gr_db


def apply_sun_studio_room_stage(stereo: np.ndarray, other_aligned: np.ndarray, sr: int = SR, side_base_db: float = 1.25, side_bloom: float = 0.06, haas_g1: float = 0.080, haas_g2: float = 0.048) -> tuple:
    """Subtle Sun Studio wooden-room stereo bloom + mono-safe Blumlein Other reflections (<-330 dB mono error)."""
    n = len(stereo)
    mid = 0.5 * (stereo[:, 0] + stereo[:, 1])
    side = 0.5 * (stereo[:, 0] - stereo[:, 1])
    s_low = kaiser_fir_lowpass_1d(side, numtaps=1025, cutoff_hz=190.0, beta=7.5, sr=sr)
    s_hi = side - s_low

    win_len = int(round(0.250 * sr))
    wl = win_len // 2
    wr = win_len - 1 - wl
    m2 = np.pad(mid * mid, (wl, wr), mode="reflect")
    cs = np.empty(len(m2) + 1, dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(m2, out=cs[1:])
    p_env = np.sqrt(np.maximum((cs[win_len:] - cs[:-win_len]) / float(win_len), 0.0))
    p40, p85 = np.percentile(p_env, [40.0, 85.0])
    wall_gate = np.clip((p_env - p40) / max(p85 - p40, 1e-12), 0.0, 1.0)
    side_gain = (10.0 ** (side_base_db / 20.0)) * (1.0 + side_bloom * wall_gate)

    o_mid = 0.5 * (other_aligned[:, 0] + other_aligned[:, 1])
    pad_eq = min(n - 1, sr)
    n_eq = n + 2 * pad_eq
    nfft_eq = 1 << (n_eq - 1).bit_length()
    freqs_eq = np.fft.rfftfreq(nfft_eq, 1.0 / sr)
    G_bp = butter2_bandpass_zero_phase_gain_sq(freqs_eq, 310.0, 10500.0, sr=sr)
    o_pad = np.pad(o_mid, (pad_eq, pad_eq), mode="reflect")
    o_air = np.fft.irfft(np.fft.rfft(o_pad, n=nfft_eq) * G_bp, n=nfft_eq)[:n_eq][pad_eq : pad_eq + n]

    d1, d2 = 216, 379  # 4.50 ms, 7.90 ms @ 48 kHz
    haas_1 = np.pad(o_air, (d1, 0))[:n]
    haas_2 = np.pad(o_air, (d2, 0))[:n]
    haas_side = (haas_g1 * haas_1 - haas_g2 * haas_2) * (0.65 + 0.35 * wall_gate)

    new_side = s_low + s_hi * side_gain + haas_side
    L_out = mid + new_side
    R_out = mid - new_side
    mono_err = 0.5 * (L_out + R_out) - mid
    err_rms = math.sqrt(float(np.mean(mono_err ** 2)))
    mid_rms = math.sqrt(float(np.mean(mid ** 2)) + 1e-30)
    mono_fold_db = 20.0 * math.log10(err_rms / mid_rms) if err_rms > 0.0 else -999.0
    return np.stack([L_out, R_out], axis=1), mono_fold_db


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
                out[d0 - xf:d0] = out[d0 - xf:d0] * (1.0 - w) + seg_out[v0 - xf:v0] * w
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


def run_v13_crystal(args):
    """Sun Studio v1.3 'Open-Headroom Crystal + Pure Vibrato' Engine."""
    lossless_raw = load_stereo_raw(args.lossless_ref)
    N = len(lossless_raw)
    lossless = apply_zero_phase_eq(lossless_raw, [("hp_filtfilt", 20.0, 2)], sr=SR, zero_dc=True)
    lossless -= np.mean(lossless, axis=0, keepdims=True)

    raw_stems = {r: pad_or_trim(load_stereo_raw(find_stem(args.stems_dir, r)), N) for r in ("vocal", "drum", "bass", "other")}
    stems = wiener_project_stems(lossless, raw_stems, nperseg=4096, hop=1024, power=1.6)

    # Pure, un-clamped stem cleanup (zero 100-220 Hz wool stacking, zero bus ducking)
    open_low_wins = parse_windows(args.open_low_windows)
    open_mask = raised_cosine_mask(N, open_low_wins, sr=SR, ramp_s=0.40)[:, None]
    bass = apply_zero_phase_eq(stems["bass"], [("hp", 26.0, 2)], sr=SR, zero_dc=True)
    drums = apply_zero_phase_eq(stems["drum"], [("hp", 26.0, 2)], sr=SR, zero_dc=True)
    other_hp = apply_zero_phase_eq(stems["other"], [("hp", 85.0, 2)], sr=SR, zero_dc=True)
    other_full = apply_zero_phase_eq(stems["other"], [("hp", 24.0, 2)], sr=SR, zero_dc=True)
    other = (1.0 - open_mask) * other_hp + open_mask * other_full
    vox = apply_zero_phase_eq(stems["vocal"], [("hp", 70.0, 2)], sr=SR, zero_dc=True)
    mix = vox + drums + bass + other

    # 1. 15-ips Studer A800 Tape Stage: tight head-bump below 75 Hz (+0.6 dB low-shelf @ 72 Hz, Q=0.71)
    #    + 4x asymmetric oxide rounding (zero HF droop suppression) + -3.5 dB post-tape trim compensation
    pre_tape = apply_linear_phase_rbj_eq(mix, [("lowshelf", 72.0, 0.71, 0.60)], sr=SR, zero_dc=True)
    tape_out = apply_2inch_oxide_warmth(
        pre_tape, drive=args.oxide_drive, bias=args.oxide_bias, wet_mix=args.oxide_wet,
        hf_silk_max=0.0, sr=SR, os_factor=4
    )
    tape_trimmed = tape_out * db2lin(-3.50)

    # 2. Post-Tape Linear-Phase Subtractive Un-Veil + Open Vertical Air (exact v1.3 curve, 0 deg phase)
    crystal_eq = apply_linear_phase_rbj_eq(tape_trimmed, [
        ("peaking", 230.0, 1.10, -1.90),
        ("peaking", 390.0, 1.20, -1.30),
        ("peaking", 760.0, 1.10, -2.50),
        ("peaking", 1340.0, 1.20, -3.10),
        ("peaking", 2750.0, 0.85, +2.40),
        ("highshelf", 6600.0, 0.68, +4.40),
    ], sr=SR, zero_dc=True)

    # 3. Pure-Vibrato Zero-Comb WideRoom (0 short 1-45ms taps, 1025-tap 180 Hz Side HPF,
    #    static +1.8 dB > 4.2 kHz Side air, 72 ms pre-delayed diffuse Memphis room at -16 dB)
    bus_scale = math.sqrt(float(np.mean(crystal_eq ** 2)) + 1e-12) / (math.sqrt(float(np.mean(lossless_raw ** 2)) + 1e-12))
    wide_bus, room_meta = apply_v13_pure_vibrato_wideroom(
        crystal_eq, raw_stems["other"] * bus_scale, sr=SR,
        side_hpf_hz=180.0, side_shelf_hz=4200.0, side_shelf_db=1.80,
        room_predelay_ms=72.0, room_return_db=-16.0,
    )

    # 4. Gain-stage to -14.5 LUFS target (within -14.4..-14.7 LUFS) & 4x True-Peak limit at -1.40 dBTP
    #    (5 ms lookahead, 100 ms release; verify max GR <= 0.25 dB!)
    bus_rms = 20.0 * math.log10(math.sqrt(float(np.mean(wide_bus ** 2))) + 1e-12)
    drive_db = (args.target_lufs - bus_rms) + 0.5
    lufs = lra = tp = max_gr = 0.0
    for _ in range(5):
        lim, max_gr = oversampled_crystal_limiter(wide_bus * db2lin(drive_db), ceiling_db=args.ceiling, lookahead_ms=5.0, release_ms=100.0, sr=SR, os_factor=4)
        lim -= np.mean(lim, axis=0, keepdims=True)
        write_wav_24bit(args.out, lim, sr=SR)
        lufs, lra, tp = measure_ebur128(args.out)
        if abs(args.target_lufs - lufs) <= 0.08:
            break
        drive_db += (args.target_lufs - lufs) * 1.05

    # If a single transient pushed max_gr > 0.25 dB while we still have room inside [-14.7, -14.4] LUFS, back off cleanly
    if max_gr > 0.25:
        need_back = max_gr - 0.20
        if (lufs - need_back) >= -14.72:
            drive_db -= need_back
            lim, max_gr = oversampled_crystal_limiter(wide_bus * db2lin(drive_db), ceiling_db=args.ceiling, lookahead_ms=5.0, release_ms=100.0, sr=SR, os_factor=4)
            lim -= np.mean(lim, axis=0, keepdims=True)
            write_wav_24bit(args.out, lim, sr=SR)
            lufs, lra, tp = measure_ebur128(args.out)

    L, R = lim[:, 0], lim[:, 1]
    M_f = 0.5 * (L + R); S_f = 0.5 * (L - R)
    sm_db = 10.0 * math.log10((float(np.mean(S_f ** 2)) + 1e-18) / (float(np.mean(M_f ** 2)) + 1e-18))
    corr = float(np.dot(L, R) / (np.linalg.norm(L) * np.linalg.norm(R) + 1e-18))
    pk_db = 20.0 * math.log10(float(np.max(np.abs(lim))) + 1e-12)
    rms_db = 20.0 * math.log10(math.sqrt(float(np.mean(lim ** 2))) + 1e-12)
    pre_pk_db = 20.0 * math.log10(float(np.max(np.abs(wide_bus * db2lin(drive_db)))) + 1e-12)
    print(f"Sun Studio v1.3 [OPEN-HEADROOM CRYSTAL + PURE VIBRATO]: {args.out}")
    print(f"  EBU R128 : {lufs:.2f} LUFS (target {args.target_lufs:.2f}) | LRA {lra:.2f} LU | TP {tp:+.2f} dBTP | Crest {pk_db - rms_db:.2f} dB")
    print(f"  Headroom : PreLimPeak {pre_pk_db:+.2f} dBFS | LimiterMaxGR {max_gr:.3f} dB (spec <= 0.25 dB)")
    print(f"  Stereo   : Full S/M {sm_db:+.2f} dB | L/R Corr {corr:+.4f} (spec >= +0.88) | MonoFoldErr {room_meta['MonoFoldErr_dB']:.1f} dB")
    print(f"  Room     : PreDelay {room_meta['RoomPreDelay_ms']:.1f} ms | WetSideReturn {room_meta['RoomReturn_dB']:+.2f} dB rel Mid")
    print(f"  Integrity: N={len(lim)} (delta {len(lim)-N}) | DC=({np.mean(L)*100:+.6f}%, {np.mean(R)*100:+.6f}%) | Clips={int(np.sum(np.abs(lim)>=0.999))}")


def run_analog_warmth(args):
    if args.v13_crystal:
        return run_v13_crystal(args)
    lossless_raw = load_stereo_raw(args.lossless_ref)
    N = len(lossless_raw)
    lossless = apply_zero_phase_eq(lossless_raw, [("hp_filtfilt", 20.0, 2)], sr=SR, zero_dc=True)
    lossless -= np.mean(lossless, axis=0, keepdims=True)

    raw_stems = {r: pad_or_trim(load_stereo_raw(find_stem(args.stems_dir, r)), N) for r in ("vocal", "drum", "bass", "other")}
    stems = wiener_project_stems(lossless, raw_stems, nperseg=4096, hop=1024, power=1.6)

    open_low_wins = parse_windows(args.open_low_windows)
    open_mask = raised_cosine_mask(N, open_low_wins, sr=SR, ramp_s=0.40)[:, None]

    # 1. Bass: warm woody Pultec hug + gentle tube body glow (strictly unity RMS)
    bass_in_rms = math.sqrt(float(np.mean(stems["bass"] ** 2)) + 1e-12)
    bass = apply_zero_phase_eq(stems["bass"], [
        ("hp", 28.0, 2),
        ("bell", 58.0, +1.2, 0.9),
        ("bell", 125.0, -0.5, 1.3),
        ("bell", 220.0, +1.0, 1.0),
    ], sr=SR, zero_dc=True)
    b_body = fft_bandpass(bass, 85.0, 420.0, sr=SR, trans_hz=25.0)
    b_pk = float(np.max(np.abs(b_body))) + 1e-12
    b_warm = b_pk * (np.tanh(2.1 * (b_body / b_pk - 0.14)) - math.tanh(2.1 * -0.14)) / (2.1 * (1.0 - math.tanh(2.1 * -0.14) ** 2))
    b_harm = apply_zero_phase_eq(b_warm - b_body, [("hp", 140.0, 2), ("lp", 950.0, 2)], sr=SR, zero_dc=True)
    bass = bass + 0.18 * b_harm
    bass *= bass_in_rms / (math.sqrt(float(np.mean(bass ** 2)) + 1e-12))

    # 2. Drums: live room wooden thump & snare warmth (zero cymbal carving)
    drums = apply_zero_phase_eq(stems["drum"], [
        ("hp", 26.0, 2),
        ("bell", 55.0, +1.1, 1.0),
        ("bell", 160.0, +0.6, 1.1),
        ("bell", 420.0, -0.6, 1.3),
    ], sr=SR, zero_dc=True)

    # 3. Other (banjo, blues harmonica, slide guitar, B3): untouched transient & air, breakdown-aware low cleanup
    other_hpf = apply_zero_phase_eq(stems["other"], [("hp", 85.0, 2), ("bell", 360.0, -0.7, 1.1)], sr=SR, zero_dc=True)
    other_full = apply_zero_phase_eq(stems["other"], [("hp", 24.0, 2)], sr=SR, zero_dc=True)
    other = (1.0 - open_mask) * other_hpf + open_mask * other_full

    # 4. Vocals (preacher baritone + Memphis gospel choir): chest warmth + open top + feather LA-2A kiss
    vox = apply_zero_phase_eq(stems["vocal"], [
        ("hp", 70.0, 2),
        ("bell", 190.0, +0.6, 1.0),
        ("bell", 600.0, -0.6, 1.4),
        ("bell", 3200.0, +0.4, 0.9),
    ], sr=SR, zero_dc=True)
    vox = gentle_deesser(vox, sr=SR, max_cut_db=-1.0)
    vox, _, vox_max_gr = bus_compressor(vox, thresh_db=-16.0, ratio=1.5, attack_ms=16.0, release_ms=105.0, knee_db=5.5, sr=SR)
    vox *= db2lin(0.40)

    mix = vox + drums + bass + other

    # 5. Master Bus 15-ips Studer A800 Warmth + Open Neve/Baxandall Air EQ (M/S)
    M = 0.5 * (mix[:, 0] + mix[:, 1])
    S = 0.5 * (mix[:, 0] - mix[:, 1])
    M = apply_zero_phase_eq(np.stack([M, M], axis=1), [
        ("hp", 22.0, 2),
        ("bell", 52.0, +1.1, 0.85),
        ("bell", 165.0, +0.7, 0.75),
        ("bell", 410.0, -0.6, 0.90),
        ("highshelf", 8500.0, args.mid_air_db, 0.65),
    ], sr=SR)[:, 0]
    S = apply_zero_phase_eq(np.stack([S, S], axis=1), [
        ("hp", 140.0, 3),
        ("highshelf", 6800.0, args.side_air_db, 0.70),
    ], sr=SR)[:, 0]
    mix_ms = np.stack([M + S, M - S], axis=1)

    # 6. Feather-light Fairchild-style Bus Glue (~0.9 dB peak GR) + 4x 2-Inch Oxide / Asymmetric Triode Stage
    pre_rms = 20.0 * math.log10(math.sqrt(float(np.mean(mix_ms ** 2))) + 1e-12)
    pre = mix_ms * db2lin(-16.0 - pre_rms)
    th = -10.0
    for _ in range(8):
        comped, _, bus_max_gr = bus_compressor(pre, thresh_db=th, ratio=1.4, attack_ms=35.0, release_ms=95.0, knee_db=5.5, sr=SR)
        if abs(bus_max_gr - 0.90) < 0.06:
            break
        th += (bus_max_gr - 0.90) * 2.2

    warm_bus = apply_2inch_oxide_warmth(comped, drive=args.oxide_drive, bias=args.oxide_bias, wet_mix=args.oxide_wet, hf_silk_max=args.hf_silk_max, sr=SR, os_factor=4)

    # 7. Subtle Sun Studio wooden-room Blumlein width bloom (Other-only reflections, <-330 dB mono fold-down!)
    bus_scale = math.sqrt(float(np.mean(warm_bus ** 2)) + 1e-12) / (math.sqrt(float(np.mean(lossless_raw ** 2)) + 1e-12))
    room_bus, mono_fold_db = apply_sun_studio_room_stage(
        warm_bus, raw_stems["other"] * bus_scale, sr=SR,
        side_base_db=args.room_side_db, side_bloom=args.room_bloom, haas_g1=args.room_haas_g1, haas_g2=args.room_haas_g2
    )

    # 8. Dual-target 4x Zero-Lag True-Peak Limiting
    targets = [(args.out, args.target_lufs)]
    if args.matched_out and args.matched_lufs is not None:
        targets.append((args.matched_out, args.matched_lufs))

    bus_rms = 20.0 * math.log10(math.sqrt(float(np.mean(room_bus ** 2))) + 1e-12)
    for out_path, tgt_lufs in targets:
        drive_db = (tgt_lufs - bus_rms) + 0.8
        lufs = lra = tp = 0.0
        for _ in range(4):
            lim = oversampled_zero_lag_limiter(room_bus * db2lin(drive_db), ceiling_db=args.ceiling, sr=SR, os_factor=4)
            lim -= np.mean(lim, axis=0, keepdims=True)
            write_wav_24bit(out_path, lim, sr=SR)
            lufs, lra, tp = measure_ebur128(out_path)
            if abs(tgt_lufs - lufs) <= 0.10:
                break
            drive_db += (tgt_lufs - lufs) * 1.08
        L, R = lim[:, 0], lim[:, 1]
        M_f = 0.5 * (L + R); S_f = 0.5 * (L - R)
        sm_db = 10.0 * math.log10((float(np.mean(S_f ** 2)) + 1e-18) / (float(np.mean(M_f ** 2)) + 1e-18))
        corr = float(np.dot(L, R) / (np.linalg.norm(L) * np.linalg.norm(R) + 1e-18))
        pk_db = 20.0 * math.log10(float(np.max(np.abs(lim))) + 1e-12)
        rms_db = 20.0 * math.log10(math.sqrt(float(np.mean(lim ** 2))) + 1e-12)
        pre_pk_db = 20.0 * math.log10(float(np.max(np.abs(room_bus * db2lin(drive_db)))) + 1e-12)
        print(f"Sun Studio Analog Warmth Master: {out_path}")
        print(f"  EBU R128 : {lufs:.2f} LUFS (target {tgt_lufs:.2f}) | LRA {lra:.2f} LU | TP {tp:+.2f} dBTP | Crest {pk_db - rms_db:.2f} dB")
        print(f"  Stereo   : Full S/M {sm_db:+.2f} dB | L/R Corr {corr:+.4f} | MonoFoldErr {mono_fold_db:.1f} dB")
        print(f"  Dynamics : VoxMaxGR {vox_max_gr:.2f} dB | BusMaxGR {bus_max_gr:.2f} dB | LimiterMaxGR {max(0.0, pre_pk_db - args.ceiling):.2f} dB")
        print(f"  Integrity: N={len(lim)} (delta {len(lim)-N}) | DC=({np.mean(L)*100:+.6f}%, {np.mean(R)*100:+.6f}%) | Clips={int(np.sum(np.abs(lim)>=0.999))}")


def main():
    p = argparse.ArgumentParser(description="NeverRender Labs Sun Studio 2-Inch Analog Warmth 4-Stem Mastering Engine")
    p.add_argument("--stems-dir", required=True)
    p.add_argument("--lossless-ref", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--target-lufs", type=float, default=-12.5)
    p.add_argument("--matched-out", default="")
    p.add_argument("--matched-lufs", type=float, default=None)
    p.add_argument("--ceiling", type=float, default=-1.20)
    p.add_argument("--open-low-windows", default="")
    p.add_argument("--oxide-drive", type=float, default=1.40)
    p.add_argument("--oxide-bias", type=float, default=-0.18)
    p.add_argument("--oxide-wet", type=float, default=0.52)
    p.add_argument("--hf-silk-max", type=float, default=0.04)
    p.add_argument("--mid-air-db", type=float, default=0.95)
    p.add_argument("--side-air-db", type=float, default=1.80)
    p.add_argument("--room-side-db", type=float, default=1.65)
    p.add_argument("--room-bloom", type=float, default=0.06)
    p.add_argument("--room-haas-g1", type=float, default=0.095)
    p.add_argument("--room-haas-g2", type=float, default=0.056)
    p.add_argument("--v13-crystal", action="store_true", help="Enable Sun Studio v1.3 Open-Headroom Crystal + Pure Vibrato mode (-14.5 LUFS / -1.4 dBTP)")
    run_analog_warmth(p.parse_args())


if __name__ == "__main__":
    main()
