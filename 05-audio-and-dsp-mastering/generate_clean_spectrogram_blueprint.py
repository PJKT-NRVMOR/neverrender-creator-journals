#!/usr/bin/env python3
"""
Area 33 Zero-Drift Synthetic Target Spectrogram Blueprint Generator (v1.0)
NeverRender Labs // 05-audio-and-dsp-mastering

Synthesizes a mathematically pure, zero-cold-start-drift stereo acoustic skeleton
at an exact BPM, musical key, and macro-arrangement, computes its true 2048-point
Hann STFT, and renders a 3200x1800 Adobe Audition-style Spectral Frequency Display
with numbered visual steering callouts ([1]..[7]) for multimodal generative audio
producers (e.g., Flow Music Producer) to prevent Bar 1-12 cold-start haze, pitch
wobble, and arrangement drift on brand-new tracks.

Zero external Python dependencies beyond numpy + Pillow (PIL).
"""

import argparse
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SR = 48000


def midi_to_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def synthesize_zero_drift_skeleton(bpm: float = 90.0, duration: float = 135.0, preset: str = "coastal-soul") -> np.ndarray:
    """
    Synthesize a physically authentic, zero-haze, sample-locked stereo audio skeleton
    strictly for clean STFT spectrogram visualization (exact transient pillars, crisp
    harmonic overtone ladders, zero vibrato wobble, dark-purple -78 dB inter-beat floor).
    """
    n = int(duration * SR)
    L = np.zeros(n, dtype=np.float64)
    R = np.zeros(n, dtype=np.float64)
    rng = np.random.default_rng(3301)

    beat = 60.0 / bpm
    bar = beat * 4.0

    # Preset musical palettes (MIDI chord stacks + bass roots + tempo dynamics)
    if preset == "darksynth":
        # D minor / Phrygian gothic synthwave (And From The Cup / Outpost lineage)
        chords = [
            (38, [50, 53, 57, 62, 64]),  # Dm9
            (34, [46, 50, 53, 57, 60]),  # Bbmaj9
            (36, [48, 52, 55, 60, 62]),  # C(add9)
            (33, [45, 49, 52, 55, 60]),  # A7#9
        ]
        # Section boundaries in seconds
        t_drop1, t_vox1, t_bridge, t_drop2, t_climax, t_outro = 10.67, 42.67, 64.0, 74.67, 96.0, 120.0
    else:
        # Coastal Neo-Soul / Finn Twilight (E major / C# minor, 90 BPM -> 2.667s/bar)
        chords = [
            (37, [49, 52, 56, 59, 63]),  # C#m9
            (40, [52, 56, 59, 63, 66]),  # Emaj9
            (33, [45, 49, 52, 56, 59]),  # Amaj9
            (32, [44, 47, 51, 54, 59]),  # G#m7
        ]
        t_drop1, t_vox1, t_bridge, t_drop2, t_climax, t_outro = 10.67, 42.67, 64.0, 74.67, 96.0, 120.0

    # 1. Whisper-quiet clean analog room floor (-76 dB -> pure deep obsidian-indigo on spectrogram)
    L += rng.normal(0.0, 1.5e-4, n)
    R += rng.normal(0.0, 1.5e-4, n)

    def add_kick(t0: float, amp: float = 0.72):
        idx = int(t0 * SR)
        ln = int(0.16 * SR)
        if idx + ln >= n:
            return
        tt = np.arange(ln) / SR
        f_inst = 48.0 + 95.0 * np.exp(-tt / 0.018)
        ph = 2.0 * np.pi * np.cumsum(f_inst) / SR
        env = np.exp(-tt / 0.065) * (1.0 - np.exp(-tt / 0.0015))
        # Subtle click attack at 2.2 kHz for crisp vertical onset
        click = 0.16 * np.sin(2.0 * np.pi * 2200.0 * tt) * np.exp(-tt / 0.004)
        sig = amp * (np.sin(ph) * env + click)
        L[idx : idx + ln] += sig
        R[idx : idx + ln] += sig

    def add_snare(t0: float, amp: float = 0.56):
        idx = int(t0 * SR)
        ln = int(0.11 * SR)
        if idx + ln >= n:
            return
        tt = np.arange(ln) / SR
        body = 0.55 * np.sin(2.0 * np.pi * 195.0 * tt) * np.exp(-tt / 0.028)
        # Clean band-shaped dry snare wire burst (zero long reverb tail!)
        nz_l = rng.normal(0.0, 1.0, ln)
        nz_r = rng.normal(0.0, 1.0, ln)
        # Quick high-pass via diff to keep wire crisp above 1.2 kHz
        nz_l = np.diff(nz_l, prepend=0.0)
        nz_r = np.diff(nz_r, prepend=0.0)
        env = np.exp(-tt / 0.024) * (1.0 - np.exp(-tt / 0.0008))
        L[idx : idx + ln] += amp * (body + 0.68 * nz_l * env)
        R[idx : idx + ln] += amp * (body + 0.68 * nz_r * env)

    def add_hihat(t0: float, amp: float = 0.38, open_hat: bool = False):
        idx = int(t0 * SR)
        dur = 0.085 if open_hat else 0.024
        ln = int(dur * SR)
        if idx + ln >= n:
            return
        tt = np.arange(ln) / SR
        nz = rng.normal(0.0, 1.0, ln)
        # Double-diff emphasizes 6-14 kHz crisp hat shimmer with razor-clean air gaps between hits!
        hp = np.diff(np.diff(nz, prepend=0.0), prepend=0.0)
        hp /= np.std(hp) + 1e-9
        env = np.exp(-tt / (0.028 if open_hat else 0.008)) * (1.0 - np.exp(-tt / 0.0005))
        sig = amp * 0.42 * hp * env
        # Slight natural stereo pan
        L[idx : idx + ln] += sig * 0.85
        R[idx : idx + ln] += sig * 1.15

    def add_bass_note(t0: float, dur: float, midi_note: int, amp: float = 0.38):
        idx = int(t0 * SR)
        ln = min(int(dur * SR), n - idx)
        if ln <= 64:
            return
        tt = np.arange(ln) / SR
        f0 = midi_to_hz(midi_note)
        # Warm flatwound bass: fundamental + 2nd + light 3rd harmonic (zero 200-400 Hz mud)
        sig = (
            1.00 * np.sin(2.0 * np.pi * f0 * tt)
            + 0.36 * np.sin(2.0 * np.pi * 2.0 * f0 * tt)
            + 0.10 * np.sin(2.0 * np.pi * 3.0 * f0 * tt)
        )
        env = (1.0 - np.exp(-tt / 0.012)) * np.exp(-tt / (dur * 0.9))
        fade_out = np.minimum(1.0, np.arange(ln)[::-1] / (0.025 * SR))
        sig *= amp * env * fade_out
        L[idx : idx + ln] += sig
        R[idx : idx + ln] += sig

    def add_chord_stack(t0: float, dur: float, notes: list[int], amp: float = 0.14, bright: float = 0.45):
        idx = int(t0 * SR)
        ln = min(int(dur * SR), n - idx)
        if ln <= 64:
            return
        tt = np.arange(ln) / SR
        env = (1.0 - np.exp(-tt / 0.008)) * np.exp(-tt / (dur * 0.65))
        fade_out = np.minimum(1.0, np.arange(ln)[::-1] / (0.04 * SR))
        env *= fade_out
        acc_l = np.zeros(ln, dtype=np.float64)
        acc_r = np.zeros(ln, dtype=np.float64)
        for k, mn in enumerate(notes):
            f0 = midi_to_hz(mn)
            # Razor-straight pitch (zero vibrato drift!) with realistic harmonic decay
            pan_l = 0.72 + 0.28 * (k % 2)
            pan_r = 1.28 - 0.28 * (k % 2)
            voice = np.zeros(ln, dtype=np.float64)
            for h in range(1, 7):
                fh = f0 * h
                if fh > 14000.0:
                    break
                h_amp = (bright ** (h - 1)) / h
                voice += h_amp * np.sin(2.0 * np.pi * fh * tt) * np.exp(-tt * (0.4 * h))
            acc_l += voice * pan_l
            acc_r += voice * pan_r
        L[idx : idx + ln] += amp * acc_l * env
        R[idx : idx + ln] += amp * acc_r * env

    def add_vocal_formant_phrase(t0: float, dur: float, midi_notes: list[int], amp: float = 0.15, wide: bool = False):
        """Crisp, straight, zero-wobble close-mic vocal formant lines (300 Hz - 4.5 kHz, zero 100-250 Hz mud)."""
        seg_dur = dur / len(midi_notes)
        for j, mn in enumerate(midi_notes):
            ts = t0 + j * seg_dur
            idx = int(ts * SR)
            ln = min(int(seg_dur * 0.92 * SR), n - idx)
            if ln <= 64:
                continue
            tt = np.arange(ln) / SR
            f0 = midi_to_hz(mn)
            # Zero pitch wobble: pure centered intonation with realistic formant envelope (F1~550, F2~1650, F3~3100)
            sig = np.zeros(ln, dtype=np.float64)
            for h in range(1, 16):
                fh = f0 * h
                if fh < 260.0 or fh > 7500.0:
                    continue
                # Gaussian formant weighting for clean condenser presence
                w_f = (
                    0.95 * np.exp(-0.5 * ((fh - 580.0) / 220.0) ** 2)
                    + 0.75 * np.exp(-0.5 * ((fh - 1650.0) / 480.0) ** 2)
                    + 0.55 * np.exp(-0.5 * ((fh - 3200.0) / 700.0) ** 2)
                    + 0.18 * np.exp(-0.5 * ((fh - 6000.0) / 1100.0) ** 2)
                )
                sig += (w_f / (h ** 0.55)) * np.sin(2.0 * np.pi * fh * tt)
            env = (1.0 - np.exp(-tt / 0.045)) * np.minimum(1.0, np.arange(ln)[::-1] / (0.06 * SR))
            sig *= amp * env
            if wide:
                # Subtle micro-offset stereo wrap for Climax Duet harmonies
                shift = int(0.004 * SR)
                L[idx : idx + ln] += sig * 0.95
                if idx + shift + ln < n:
                    R[idx + shift : idx + shift + ln] += sig * 0.95
            else:
                L[idx : idx + ln] += sig
                R[idx : idx + ln] += sig

    # Walk bar by bar across the entire arrangement
    n_bars = int(duration // bar) + 1
    for b_idx in range(n_bars):
        tb = b_idx * bar
        if tb >= duration - 0.5:
            break
        root_m, chord_m = chords[b_idx % len(chords)]

        in_intro = tb < t_drop1 - 0.1
        in_bridge = (t_bridge - 0.1) <= tb < (t_drop2 - 0.1)
        in_outro = tb >= (t_outro - 0.1)
        in_vox1 = (t_vox1 - 0.1) <= tb < (t_bridge - 0.1)
        in_climax = (t_climax - 0.1) <= tb < (t_outro - 0.1)
        in_lead = ((t_drop1 - 0.1) <= tb < (t_vox1 - 0.1)) or ((t_drop2 - 0.1) <= tb < (t_climax - 0.1))

        # Chords (Rhodes / clean guitar)
        if in_intro:
            add_chord_stack(tb, bar * 0.92, chord_m, amp=0.11, bright=0.38)
            add_vocal_formant_phrase(tb + beat * 0.5, bar * 0.72, [68, 71, 68], amp=0.10, wide=False)
        elif in_bridge:
            # Open airy suspension — zero drums, zero sub!
            add_chord_stack(tb, bar * 0.98, [m + 12 for m in chord_m[:4]], amp=0.12, bright=0.52)
            add_vocal_formant_phrase(tb + beat * 0.25, bar * 0.85, [71, 73, 76], amp=0.11, wide=True)
        elif in_outro:
            fade = max(0.15, 1.0 - (tb - t_outro) / max(1.0, duration - t_outro))
            add_chord_stack(tb, bar * 0.95, chord_m, amp=0.11 * fade, bright=0.34)
            if tb < t_outro + 9.0:
                add_vocal_formant_phrase(tb + beat * 0.5, bar * 0.75, [68, 66], amp=0.10 * fade, wide=False)
        else:
            # LOCKED 90 BPM POCKET (Zero cold-start haze from 0:10.7 onward!)
            add_kick(tb + 0.0 * beat, 0.72)
            add_kick(tb + 2.5 * beat, 0.64)
            add_snare(tb + 1.0 * beat, 0.58)
            add_snare(tb + 3.0 * beat, 0.58)
            for s8 in range(8):
                swing = 0.025 if (s8 % 2 == 1) else 0.0
                add_hihat(tb + (s8 * 0.5 + swing) * beat, amp=0.38 if s8 % 2 == 0 else 0.26, open_hat=(s8 == 7))

            # Bassline
            add_bass_note(tb + 0.0 * beat, beat * 1.4, root_m, 0.40)
            add_bass_note(tb + 1.5 * beat, beat * 0.9, root_m + 7, 0.32)
            add_bass_note(tb + 2.5 * beat, beat * 1.3, root_m, 0.38)

            # Muted off-beat guitar skanks + Rhodes bed
            add_chord_stack(tb + 0.0 * beat, bar * 0.85, chord_m, amp=0.10, bright=0.40)
            add_chord_stack(tb + 1.5 * beat, beat * 0.32, [m + 12 for m in chord_m[1:4]], amp=0.11, bright=0.65)
            add_chord_stack(tb + 3.5 * beat, beat * 0.32, [m + 12 for m in chord_m[1:4]], amp=0.10, bright=0.65)

            if in_lead:
                # Singing clean electric guitar melody line (640-2600 Hz)
                add_vocal_formant_phrase(tb + 0.5 * beat, bar * 0.78, [64, 68, 71, 68], amp=0.11, wide=False)
            elif in_vox1:
                add_vocal_formant_phrase(tb + 0.25 * beat, bar * 0.82, [68, 71, 73, 71], amp=0.16, wide=False)
            elif in_climax:
                # Wide stereo duet harmonies + lead brightness
                add_vocal_formant_phrase(tb + 0.15 * beat, bar * 0.88, [71, 75, 76, 73], amp=0.18, wide=True)
                add_chord_stack(tb + 0.0 * beat, bar * 0.90, [m + 12 for m in chord_m], amp=0.09, bright=0.60)

    # Normalize neatly to -1.5 dBFS peak
    stereo = np.stack([L, R], axis=1)
    pk = np.max(np.abs(stereo)) + 1e-12
    stereo *= (10.0 ** (-1.5 / 20.0)) / pk
    return stereo


def inferno_lut():
    pts = np.array([
        [0.00,   4,   2,  10],
        [0.16,  32,   8,  64],
        [0.34,  98,  16, 108],
        [0.52, 180,  32,  76],
        [0.68, 232,  82,  26],
        [0.85, 250, 168,  20],
        [1.00, 255, 245, 148],
    ])
    x = np.linspace(0.0, 1.0, 256)
    lut = np.zeros((256, 3), dtype=np.uint8)
    for c in range(3):
        lut[:, c] = np.clip(np.interp(x, pts[:, 0], pts[:, c + 1]), 0, 255).astype(np.uint8)
    return lut


def render_channel_spec(sig: np.ndarray, width: int, height: int, f_max: float = 18000.0) -> Image.Image:
    n_fft = 2048
    hop = max(1, (len(sig) - n_fft) // width)
    win = np.hanning(n_fft)
    n_frames = 1 + (len(sig) - n_fft) // hop
    frames = np.lib.stride_tricks.as_strided(
        sig, shape=(n_frames, n_fft), strides=(sig.strides[0] * hop, sig.strides[0])
    )
    spec = np.abs(np.fft.rfft(frames * win[None, :], axis=1)) / (n_fft * 0.25)
    db = 20.0 * np.log10(spec + 1e-7).T  # (freq, time)

    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    # Hybrid psychoacoustic vertical warp (log-ish bottom for bass/mid clarity, linear-ish upper air — just like Audition!)
    y_norm = np.linspace(0.0, 1.0, height)
    # Power warp: f = f_max * (y_norm ** 1.65) gives generous visual space to 50 Hz - 4 kHz while showing crisp 4-18 kHz air!
    target_f = f_max * (y_norm ** 1.65)
    target_bins = np.clip(target_f / (SR / n_fft), 0, db.shape[0] - 1.001)
    b0 = target_bins.astype(np.int32)
    frac = (target_bins - b0)[:, None]
    warped = db[b0] * (1.0 - frac) + db[b0 + 1] * frac
    warped = warped[::-1, :]  # high freq at top

    norm = np.clip((warped - (-86.0)) / (-10.0 - (-86.0)), 0.0, 1.0)
    lut = inferno_lut()
    rgb = lut[(norm * 255).astype(np.uint8)]
    return Image.fromarray(rgb).resize((width, height), Image.Resampling.BILINEAR)


def draw_waveform_strip(draw: ImageDraw.ImageDraw, sig: np.ndarray, x0: int, y0: int, w: int, h: int):
    draw.rectangle([x0, y0, x0 + w, y0 + h], fill=(10, 13, 16), outline=(55, 62, 74), width=1)
    mid = y0 + h // 2
    draw.line([(x0, mid), (x0 + w, mid)], fill=(36, 44, 52), width=1)
    chunk = max(1, len(sig) // w)
    for px in range(w):
        s = px * chunk
        e = min(len(sig), s + chunk)
        if e <= s:
            break
        lo = float(np.min(sig[s:e]))
        hi = float(np.max(sig[s:e]))
        y1 = int(mid - hi * (h * 0.44))
        y2 = int(mid - lo * (h * 0.44))
        draw.line([(x0 + px, y1), (x0 + px, y2)], fill=(78, 226, 152), width=1)


def render_blueprint_png(
    stereo: np.ndarray,
    out_png: str,
    title: str = "AREA 33 // ZERO-DRIFT TARGET SPECTROGRAM BLUEPRINT",
    bpm: float = 90.0,
    key_label: str = "E Major / C# Minor",
    duration: float = 135.0,
):
    W, H = 3200, 1800
    canvas = Image.new("RGB", (W, H), (16, 17, 22))
    draw = ImageDraw.Draw(canvas)

    try:
        f_title = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 36)
        f_sub = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 22)
        f_lbl = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 21)
        f_tag = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 19)
        f_txt = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 18)
        f_ax = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 18)
    except Exception:
        f_title = f_sub = f_lbl = f_tag = f_txt = f_ax = ImageFont.load_default()

    # Header bar
    draw.rectangle([0, 0, W, 94], fill=(24, 26, 34))
    draw.text((40, 16), title, fill=(242, 246, 252), font=f_title)
    draw.text(
        (40, 58),
        f"BPM: {bpm:.1f} LOCKED   |   KEY: {key_label}   |   TARGET: -14.6 LUFS / -1.2 dBTP   |   ZERO COLD-START DRIFT (BAR 1 LOCK)   |   0 - 18 kHz",
        fill=(124, 220, 255),
        font=f_sub,
    )

    # Layout coordinates
    x0 = 70
    spec_w = 2960
    wf_y, wf_h = 148, 124
    sp_l_y, sp_h = 286, 515
    sp_r_y = 818

    # Time ruler
    draw.rectangle([x0, 108, x0 + spec_w, 144], fill=(26, 28, 36), outline=(60, 66, 80), width=1)
    for sec in range(0, int(duration) + 1, 5):
        xx = int(x0 + spec_w * (sec / duration))
        major = (sec % 15 == 0)
        draw.line([(xx, 132 if not major else 116), (xx, 144)], fill=(195, 204, 220) if major else (105, 112, 128), width=2 if major else 1)
        if sec % 10 == 0:
            mm, ss = divmod(sec, 60)
            draw.text((xx + 4, 112), f"{mm}:{ss:02d}", fill=(224, 232, 244), font=f_ax)

    # Top green stereo waveform strip
    draw_waveform_strip(draw, stereo[:, 0], x0, wf_y, spec_w, wf_h // 2 - 2)
    draw_waveform_strip(draw, stereo[:, 1], x0, wf_y + wf_h // 2 + 2, spec_w, wf_h // 2 - 2)
    draw.text((x0 + spec_w + 16, wf_y + 18), "L", fill=(100, 232, 165), font=f_lbl)
    draw.text((x0 + spec_w + 16, wf_y + wf_h // 2 + 20), "R", fill=(100, 232, 165), font=f_lbl)

    # Dual L + R Audition Spectrograms
    im_l = render_channel_spec(stereo[:, 0], spec_w, sp_h, 18000.0)
    im_r = render_channel_spec(stereo[:, 1], spec_w, sp_h, 18000.0)
    canvas.paste(im_l, (x0, sp_l_y))
    canvas.paste(im_r, (x0, sp_r_y))

    # Frequency axis ticks (matching 1.65 warp; cleanly spaced with zero label collision)
    f_ticks = [0.06, 0.25, 0.6, 1.2, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 15.0, 18.0]
    for y_top, ch_lbl in ((sp_l_y, "L CH"), (sp_r_y, "R CH")):
        draw.rectangle([x0, y_top, x0 + spec_w, y_top + sp_h], outline=(82, 90, 108), width=2)
        draw.text((12, y_top + 14), ch_lbl, fill=(190, 198, 214), font=f_lbl)
        for fk in f_ticks:
            yn = (fk / 18.0) ** (1.0 / 1.65)
            yy = int(y_top + sp_h * (1.0 - yn))
            draw.line([(x0 + spec_w, yy), (x0 + spec_w + 10, yy)], fill=(170, 178, 194), width=2)
            lbl = f"{int(fk*1000)} Hz" if fk < 1.0 else (f"{fk:.1f} kHz" if fk % 1 else f"{int(fk)} kHz")
            draw.text((x0 + spec_w + 16, yy - 9), lbl, fill=(185, 194, 210), font=f_ax)

    # Subtle vertical section dividers
    sections = [
        (0.0, 10.67, "INTRO"),
        (10.67, 42.67, "LOCKED POCKET + LEAD"),
        (42.67, 64.0, "CLOSE-MIC VOCAL HOOK"),
        (64.0, 74.67, "BRIDGE DROPOUT"),
        (74.67, 96.0, "FULL GROOVE + SOLO"),
        (96.0, 120.0, "WIDE CLIMAX DUET"),
        (120.0, 135.0, "CLEAN OUTRO"),
    ]
    for s0, s1, name in sections:
        xx = int(x0 + spec_w * (s0 / duration))
        if s0 > 0.1:
            draw.line([(xx, wf_y), (xx, sp_r_y + sp_h)], fill=(90, 220, 255), width=2)
        xc = int(x0 + spec_w * (0.5 * (s0 + s1) / duration))
        draw.text((max(x0 + 8, xc - len(name) * 5), sp_l_y + 8), name, fill=(240, 248, 255), font=f_tag)

    # Highlighted visual ROI callout boxes directly on the L spectrogram + numbered badges [1]..[7]
    def t_to_x(sec):
        return int(x0 + spec_w * (sec / duration))

    def f_to_y(y_top, khz):
        yn = (khz / 18.0) ** (1.0 / 1.65)
        return int(y_top + sp_h * (1.0 - yn))

    callouts = [
        ("1", 0.5, 10.4, 0.35, 14.0, (66, 234, 255),
         "[1] 0:00-0:11 ZERO-DRIFT INTRO",
         "Razor-straight pitch lines; ZERO vibrato wobble & ZERO 4-16 kHz reverb fog."),
        ("2", 11.0, 32.0, 4.0, 14.5, (112, 245, 152),
         "[2] 0:11-0:32 NO COLD-START HAZE",
         "Dark-purple -75 dB inter-beat air gaps from Bar 1; crisp vertical hi-hat/snare pillars."),
        ("3", 11.5, 41.0, 0.04, 0.25, (255, 206, 78),
         "[3] 48-120 Hz MONO SUB & BASS",
         "Tight round kick + flatwound bass anchor; clean 150-300 Hz carve (zero mud bleed)."),
        ("4", 43.0, 63.5, 0.30, 5.5, (255, 134, 204),
         "[4] 0:43-1:05 DRY CONDENSER VOCALS",
         "Intimate dead-booth close-mic formants (300 Hz-4 kHz); zero spring reverb wash."),
        ("5", 64.2, 74.4, 0.04, 0.35, (124, 184, 255),
         "[5] 1:05-1:15 BRIDGE SUB BLACKOUT",
         "Total 20-160 Hz drum & sub dropout; open suspended Rhodes/strings air."),
        ("6", 96.5, 119.5, 1.4, 13.5, (255, 166, 84),
         "[6] 1:36-2:00 WIDE CLIMAX POCKET",
         "Stereo vocal harmonies wrap AROUND center lead guitar; zero 2-8 kHz cymbal smear."),
        ("7", 120.2, 134.5, 0.04, 14.0, (194, 152, 255),
         "[7] 2:00-2:15 CLEAN CUTOUT OUTRO",
         "Hard drum/sub exit at 2:00; dry intimate chord decay into dark room floor."),
    ]

    for num, t1, t2, f1, f2, col, _, _ in callouts:
        bx1, bx2 = t_to_x(t1), t_to_x(t2)
        by1, by2 = f_to_y(sp_l_y, f2), f_to_y(sp_l_y, f1)
        draw.rectangle([bx1, by1, bx2, by2], outline=col, width=3)
        # Number badge
        draw.rectangle([bx1 + 4, by1 + 4, bx1 + 44, by1 + 36], fill=col)
        draw.text((bx1 + 14, by1 + 8), f"[{num}]", fill=(10, 12, 16), font=f_tag)

    # Bottom HUD Legend Strip (Producer multimodal steering instructions!)
    leg_y = 1358
    draw.rectangle([x0, leg_y, x0 + spec_w, H - 30], fill=(22, 24, 32), outline=(74, 82, 98), width=2)
    draw.text(
        (x0 + 24, leg_y + 14),
        "PRODUCER MULTIMODAL STEERING LEGEND // MATCH THIS EXACT SPECTRAL CLEANLINESS FROM 0:00.0 (ZERO COLD-START DRIFT)",
        fill=(255, 224, 120),
        font=f_lbl,
    )

    # 2-column clean legend grid
    for idx, (num, _, _, _, _, col, head, body) in enumerate(callouts):
        col_i = idx % 2
        row_i = idx // 2
        lx = x0 + 28 + col_i * 1475
        ly = leg_y + 58 + row_i * 84
        draw.rectangle([lx, ly + 4, lx + 12, ly + 64], fill=col)
        draw.text((lx + 24, ly + 4), head, fill=col, font=f_lbl)
        draw.text((lx + 24, ly + 34), body, fill=(220, 226, 236), font=f_txt)

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    canvas.save(out_png)
    print(f"Generated Clean Spectrogram Blueprint ({W}x{H}): {out_png}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="NeverRender Labs Area 33 Zero-Drift Synthetic Target Spectrogram Blueprint Generator"
    )
    parser.add_argument("--out-png", required=True, help="Output 3200x1800 annotated spectrogram blueprint PNG")
    parser.add_argument("--out-wav", default="", help="Optional output path to save the raw synthetic reference WAV")
    parser.add_argument("--bpm", type=float, default=90.0, help="Locked tempo in BPM (default: 90.0)")
    parser.add_argument("--duration", type=float, default=135.0, help="Track length in seconds (default: 135.0)")
    parser.add_argument("--preset", choices=["coastal-soul", "darksynth"], default="coastal-soul", help="Harmonic/arrangement preset")
    parser.add_argument("--title", default="AREA 33 // ZERO-DRIFT TARGET SPECTROGRAM BLUEPRINT", help="Top banner title")
    parser.add_argument("--key", default="E Major / C# Minor", help="Key label displayed in header")
    args = parser.parse_args()

    stereo = synthesize_zero_drift_skeleton(bpm=args.bpm, duration=args.duration, preset=args.preset)
    render_blueprint_png(stereo, args.out_png, title=args.title, bpm=args.bpm, key_label=args.key, duration=args.duration)

    if args.out_wav:
        import wave
        os.makedirs(os.path.dirname(os.path.abspath(args.out_wav)), exist_ok=True)
        pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)
        with wave.open(args.out_wav, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(pcm.tobytes())
        print(f"Saved optional synthetic skeleton WAV: {args.out_wav}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
