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
