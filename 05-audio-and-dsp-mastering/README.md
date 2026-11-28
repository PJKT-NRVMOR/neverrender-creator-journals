# 05 // Audio & DSP Mastering Toolkit

Client-agnostic, 100% zero-phase audio mastering utilities built on `numpy` and `ffmpeg` for 4-stem separated mixes (`vocals`, `drums`, `bass`, `other`).

## `master_4stem_vocal_pocket.py` (v3)

Zero-phase STFT Wiener projection & 2-stage pressurized mastering engine:
- **Lossless STFT Wiener Projection (`--lossless-ref`):** Computes soft STFT magnitude masks (`nperseg=4096, hop=1024, power=1.6`) from separated stems and projects them onto a lossless stereo WAV so sub-bass weight and `10-18 kHz` air are preserved with zero AAC comb loss.
- **Strictly Zero-Phase Filtering (`0.000 ms` stem arrival split):** All EQ bands and crossovers operate as strictly real, positive frequency-domain transfer functions (zero polarity flip, exact input sample count, `0-sample` lag).
- **Upright Stereo Pyramid (M/S):** Mono-anchors Side energy below `150 Hz`, locks `250-2000 Hz` center correlation (`>= +0.65`), and opens a gentle Side-only high-shelf halo above `6.5 kHz`.
- **2-Stage Pressurized Master Bus:** Slow-attack (`25 ms`) / fast-auto-release (`65 ms`) stereo-linked bus compressor -> exact Newton-calibrated symmetric `tanh` soft-clipper (`1.5 dB` peak shave) -> `4x` FFT-oversampled centered zero-lag true-peak limiter.

### Example

```bash
python master_4stem_vocal_pocket.py \
  --stems-dir "./track_stems" \
  --lossless-ref "./lossless_mix.wav" \
  --out "./track_master_v3.wav" \
  --target-lufs -11.8 \
  --ceiling -2.3 \
  --vox-gain 2.2 \
  --duck-other-db -2.4 \
  --duck-drums-db -1.0
```
