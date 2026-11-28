# 05 // Audio & DSP Mastering Toolkit

Client-agnostic audio mastering utilities built on `ffmpeg` (`libavfilter`) and `numpy` for 4-stem separated mixes (`vocals`, `drums`, `bass`, `other`).

## `master_4stem_vocal_pocket.py`

Rebuilds and masters a 4-stem mix with:
- Zero-phase raised-cosine FFT band splitting (`800 Hz - 4.8 kHz` on `other`, `1.2 kHz - 4.0 kHz` on `drums`).
- Real-time vocal-envelope follower (`15 ms` attack / `180 ms` release) that carves a dynamic spectral pocket out of competing instruments only while the lead vocal is active, snapping back to `100%` unity during intros, instrumental solos, and outros.
- Two-stage vocal leveling (fast transient catch + optical lift), infrasonic high-pass filtering (`24-28 Hz`), iterative ITU-R BS.1770-4 / EBU R128 loudness locking, strict lookahead true-peak ceiling verification, and optional Magma spectrogram export.

### Example

```bash
python master_4stem_vocal_pocket.py \
  --stems-dir "./track_stems" \
  --out "./track_master.wav" \
  --target-lufs -13.2 \
  --ceiling -1.0 \
  --vox-gain 1.8 \
  --duck-other-db -2.5 \
  --duck-drums-db -1.1 \
  --spectrogram "./track_magma.png"
```
