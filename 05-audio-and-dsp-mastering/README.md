# 05 // Audio & DSP Mastering Toolkit

Client-agnostic, 100% zero-phase audio mastering utilities built on `numpy` and `ffmpeg` for 4-stem separated mixes (`vocals`, `drums`, `bass`, `other`).

## `master_4stem_vocal_pocket.py` (v3.2 // Silk Analog Warmth)

Zero-phase STFT Wiener projection, Upright Stereo Pyramid, and Silk-Tape mastering engine:
- **Lossless STFT Wiener Projection (`--lossless-ref`):** Computes soft STFT magnitude masks (`nperseg=4096, hop=1024, power=1.6`) from separated stems and projects them onto a lossless stereo WAV so sub-bass weight and `10-18 kHz` air are preserved with zero AAC comb loss.
- **Strictly Zero-Phase Filtering (`0.000 ms` stem arrival split):** All EQ bands, crossovers, and DC blockers operate strictly zero-phase (zero polarity flip, exact input sample count, `0-sample` lag).
- **Upright Stereo Pyramid (M/S):** Mono-anchors Side energy below `150 Hz`, locks `250-2000 Hz` center correlation (`>= +0.65`), and opens a gentle Side-only high-shelf air halo above `6.5 kHz`.
- **Auto `--light-master` + `--silk-tape` Mode (default when `--lossless-ref > -13.2 LUFS`):**
  - **15-ips Studer Head-Bump & Warm Chest Body (Mid):** `+1.3 dB @ 175 Hz` (`Q=0.75`), `+0.9 dB @ 285 Hz` (`Q=0.85`), `+1.0 dB @ 48 Hz`, `-1.2 dB @ 590 Hz` anti-boxiness guard.
  - **Dynamic Oxide HF Self-Erasure + Silk Shelf (`3.5-11 kHz`):** `-1.2 dB` high-shelf above `4.2 kHz` (Mid) and `-0.8 dB` above `4.8 kHz` (Side), paired with pre-saturation `3.5-11 kHz` zero-phase RMS envelope damping (`35 Hz` zero-phase LPF, up to `-1.4 dB` on glassy spikes).
  - **Asymmetric Triode / 2-Inch Oxide Exciter (`4x` Oversampled):** DC-normalized negative-bias saturation (`drive=1.35, bias=-0.16`, `55/45` wet/dry blend) generating true 2nd-order even harmonics (`EvenSkew ~ +0.15`), followed by an `18 Hz` 2nd-order zero-phase Butterworth DC blocker (`0.00000%` DC offset).
  - **Zero-Lag `4x` True-Peak Limiting:** `-2.4 dBTP` ceiling targeting `-12.0 LUFS` integrated.

### Example

```bash
python master_4stem_vocal_pocket.py \
  --stems-dir "./track_stems" \
  --lossless-ref "./lossless_mix.wav" \
  --out "./track_master_v3_2_silk.wav"
```

## `stft_forensic_stem_repair.py` (v4.1 // Neon xHigh STFT Stem Rescue)

Zero-phase dual-resolution STFT diffusion de-smear and macro-arc rescue utility built for Area 33 Episode 05:
- **Lossless Beauty-Pass Wiener Projection:** Projects separated 4-stem masks onto the unsplit lossless WAV (`0-sample` lag, positive `+1` polarity).
- **Dual-Resolution Diffusion Scrub:** `1024`-pt transient-vs-wash suppressor on `drums` (`>1.2 kHz`) + `4096`-pt harmonic-peak vs. broadband-fizz de-hazer on `other` (`>1.5 kHz`, crossfaded to `25%` wet inside solo windows).
- **Windowed `2-8 kHz` Coherence Guard & Macro-Arc Envelopes:** Locks dense chorus collisions (`>= 0.62` coherence) without flattening verse or solo stereo width, carves `-2.1 dB` verse instrument pockets, preserves acoustic codas verbatim, and finishes through a `4x` FFT-oversampled zero-lag `-1.20 dBTP` limiter (`-14.0 LUFS`).

### Example

```bash
python stft_forensic_stem_repair.py \
  --stems-dir "./track_stems" \
  --lossless-ref "./raw_beauty_pass.wav" \
  --out "./track_repaired_v4_1.wav" \
  --verse-windows "12,30;86,104" \
  --solo-windows "66,86" \
  --smear-windows "54,66;130,142" \
  --coda-window "151,165.4" \
  --micro-pocket "132.2,135.8"
```
