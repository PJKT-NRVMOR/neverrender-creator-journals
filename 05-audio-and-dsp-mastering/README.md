# 05 // Audio & DSP Mastering Toolkit

Client-agnostic, 100% zero-phase audio mastering utilities built on `numpy` and `ffmpeg` for 4-stem separated mixes (`vocals`, `drums`, `bass`, `other`).

## `master_4stem_vocal_pocket.py` (v3.1)

Zero-phase STFT Wiener projection & dual-mode (`--light-master` / `--club-master`) mastering engine:
- **Lossless STFT Wiener Projection (`--lossless-ref`):** Computes soft STFT magnitude masks (`nperseg=4096, hop=1024, power=1.6`) from separated stems and projects them onto a lossless stereo WAV so sub-bass weight and `10-18 kHz` air are preserved with zero AAC comb loss.
- **Strictly Zero-Phase Filtering (`0.000 ms` stem arrival split):** All EQ bands and crossovers operate as strictly real, positive frequency-domain transfer functions (zero polarity flip, exact input sample count, `0-sample` lag).
- **Upright Stereo Pyramid (M/S):** Mono-anchors Side energy below `150 Hz`, locks `250-2000 Hz` center correlation (`>= +0.65`), and opens a gentle Side-only high-shelf halo above `6.5 kHz`.
- **Auto `--light-master` Mode (default when `--lossless-ref > -13.2 LUFS`):** Preserves warm body and transient punch on pre-glued masters via gentle Mid trims (`+1.0 dB` `48 Hz`, `-1.0 dB` `280 Hz`, `-1.2 dB` `590 Hz`, `-1.4 dB` `5.6 kHz`), `1.5:1` `30/80 ms` bus glue (`~0.9 dB` max GR), exact `0.50 dB` Newton-solved `tanh` peak shave, and `4x` FFT-oversampled centered zero-lag limiting (`-2.4 dBTP` / `-12.0 LUFS`).
- **Full `--club-master` Mode (for raw uncompressed sources `<= -13.2 LUFS`):** Deeper Mid de-box (`-2.0/-3.0 dB`), `+2.8 dB` `48 Hz` physical floor, `25/65 ms` bus comp (`~2.3 dB` GR), and `1.50 dB` `tanh` peak shave (`-2.3 dBTP` / `-11.8 LUFS`).

### Example

```bash
python master_4stem_vocal_pocket.py \
  --stems-dir "./track_stems" \
  --lossless-ref "./lossless_mix.wav" \
  --out "./track_master_v3_1.wav"
```
