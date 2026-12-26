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

## `master_v5_hybrid_analog.py` (v5.3 // Hybrid Forensic, Silk-Analog, Firm Bass Pop & Spark Blumlein Wide-Stage Engine)

Combines `v3.2` Silk-Oxide analog glue with `v4.1` forensic STFT stem repair, RMS-locked low-end firmness, and a mono-safe Blumlein wide-stage bus:
- **Pre-Projection DC Clearance & Auto-Lag Alignment:** Strips upstream DC bias (`20 Hz` zero-phase HPF + mean removal) and auto-verifies sample lag before `4096`-pt STFT Wiener projection (`-92 dB` null fidelity).
- **Breakdown-Aware Stem Cleanup & Choir-Safe Chorus Stabilization:** Opens `other` low-end HPF back to full-range during drums/bass breakdown windows (`--open-low-windows`), applies `1024`-pt drum transient-vs-wash and `4096`-pt `other` harmonic de-haze (dialed back in solos, bypassed in acoustic codas), and tightens `other` Side haze (`1.5-7.5 kHz`) during choruses while keeping wide stereo choir vocals untouched.
- **RMS-Locked Firm Bass Pop (`--firm-bass-pop`):** Splits bass at `115 Hz` (strictly mono below `180 Hz`, `32 Hz` subsonic HPF), clamps sub-band dynamics (`3.5:1`), carves a `3 ms / 58 ms` kick-triggered dynamic sub pocket (`-3.4 dB` default), applies a dual-envelope zero-phase transient shaper (`+3.2 dB` note onset pop / `-1.4 dB` sustain tail tightening), adds `4x` oversampled asymmetric tube/transformer harmonics strictly band-limited to `165-1450 Hz` (zero sub bloat), and locks active bass RMS to `0.0 dB` unity parity.
- **Spark Blumlein Mono-Safe Wide-Stage + Low-Mid Un-Veil (`--spark-blumlein`):** Zero-phase RBJ peaking bus EQ (`-1.20 dB @ 385 Hz Q=0.80`, `+1.10 dB @ 6500 Hz Q=0.70`), exact complementary `1025`-tap Kaiser (`beta=7.5`) FIR Side split at `190 Hz` (sub `<190 Hz` bolted `1.0x`, `>190 Hz` lifted `+2.15 dB` base blooming dynamically via `250 ms` Mid RMS `p40-p85` `wall_gate` to `+2.74 dB`), and `4.50 ms` (`216` samp) + `7.90 ms` (`379` samp) `Other`-only `310-11500 Hz` Butterworth Blumlein Side reflections (`<-330 dB` algebraic mono fold-down error, zero mono comb filtering).
- **Zero-Phase Dynamic De-Esser & Vocal Pocket:** Relative-ratio `6.8-10.5 kHz` zero-phase de-esser, gentle `1.7:1` vocal glue, dynamic sidechain pocket on `other`/`drums`, and optional `--chorus-bloom-db` + `--verse-pocket-db` macro-arc shaping.
- **Dual-Target Loudness Calibration (`--matched-out`):** Renders both a commercial release master (`-11.9 LUFS / -1.20 dBTP` with `--spark-blumlein`) and an optional loudness-matched A/B reference (`0.000000%` DC, `0-sample` lag) in a single pass.

### Example

```bash
python master_v5_hybrid_analog.py \
  --stems-dir "./track_stems" \
  --lossless-ref "./lossless_mix.wav" \
  --out "./track_master_v5_release.wav" \
  --target-lufs -12.0 \
  --matched-out "./track_master_v5_ab_matched.wav" \
  --matched-lufs -13.5 \
  --ceiling -1.00 \
  --verse-windows "11.2,33.5;78.5,100.5" \
  --chorus-windows "44.0,67.8;111.5,134.2" \
  --solo-windows "67.8,78.2" \
  --open-low-windows "0.0,10.8;33.8,44.0;134.2,159.93" \
  --coda-window "147.0,159.93"
```

## `master_analog_warmth.py` (v1.0 // Sun Studio 2-Inch Analog Warmth Engine)

Dedicated organic / live-room / blues-gospel 4-stem mastering utility with zero STFT diffusion carving so acoustic harmonica breath, clawhammer banjo transients, Hammond B3, and live choir stay 100% intact:
- **Lossless Wiener Projection & Zero DC:** Strips upstream DC (`20 Hz` zero-phase HPF) before `4096`-pt lossless Wiener stem projection (`0-sample` lag, `0.000000%` DC).
- **15-ips Studer A800 & Asymmetric Triode Oxide Glow:** Gentle wooden Pultec bass/drum hug (`+1.1 dB @ 52-58 Hz`), breakdown-aware `other` low-end cleanup (`--open-low-windows`), feather-light `1.4:1` Fairchild bus glue (`~0.9 dB` peak GR), `4x` FFT-oversampled asymmetric triode/2-inch oxide even-harmonic warmth (`drive=1.40, bias=-0.18, wet=52%`), and dynamic `3.8-9.5 kHz` oxide HF silk smoothing.
- **Subtle Mono-Safe Sun Studio Wood Room:** Light `1025`-tap Kaiser `190 Hz` Side bloom + `Other`-only `4.5 ms / 7.9 ms` Blumlein wooden-room reflections (`<-330 dB` mono fold-down error), finished through a `4x` zero-lag `-1.20 dBTP` limiter (`-12.5 LUFS` default + optional `--matched-out` A/B reference).
- **`--v13-crystal` (Open-Headroom Crystal + Pure Vibrato Mode):** Stops brickwall crushing (`-14.5 LUFS`, `-1.40 dBTP` `5 ms` lookahead / `100 ms` release limiter at `0.000 dB` max GR, `LRA ~11.5+ LU`), tight-anchors the Studer head-bump below `75 Hz` (`+0.6 dB @ 72 Hz` + `-3.5 dB` post-tape trim), applies exact linear-phase subtractive un-veil + air recovery (`-1.9 @ 230`, `-1.3 @ 390`, `-2.5 @ 760`, `-3.1 @ 1340`, `+2.4 @ 2750`, `+4.4 @ 6600`), eliminates all short `1-45 ms` comb taps so FM pitch vibrato on harmonica/organ stays 100% pan-wobble-free, locks Side mono `<180 Hz` (`1025`-tap Kaiser FIR), adds static `0.0 ms` `+1.8 dB > 4.2 kHz` Side air, and tucks a `72 ms` pre-delayed diffuse Memphis wooden room (`280-5500 Hz`) `-16 dB` below in-band Mid strictly into Side (`<-330 dB` mono fold-down).

## `razor_blade_radio_edit.py` (Phase-Locked Radio Single Splice & Studio Master)

Pure NumPy + FFmpeg phase-locked single-edit and mastering utility for surgical beat-aligned radio cuts:
- **Equal-Power Cosine Splice (`--t-out`, `--t-in`, `--xfade-ms`):** Removes dead setup bars cleanly on exact bar/beat boundaries with a centered equal-power cosine crossfade (zero clicks, zero beat-phase drift).
- **Zero-Phase Linear EQ & Bass-Mono Stereo Widening:** Strips upstream DC bias (`0.0000%` DC) and `24 Hz` subsonic rumble, applies gentle linear-phase spectral shaping (`+0.8 dB @ 68 Hz`, `-0.7 dB @ 290 Hz`, `+0.9 dB @ 3.2 kHz`, `+1.1 dB > 10.5 kHz`), and lifts Side stereo width strictly above `240 Hz` (`--side-boost-db`) while locking sub-`90 Hz` low end mono (zero Haas delay or comb wobble).
- **4x FFT-Oversampled True-Peak Limiting:** Calibrates integrated loudness via `ebur128` (`--target-lufs`, default `-13.2 LUFS`) and finishes cleanly to `--ceiling-dbtp` (`-1.20 dBTP`, `0` clips) in `24-bit PCM WAV` plus optional `320 kbps MP3`.

### Example

```bash
python razor_blade_radio_edit.py \
  --input "./source_mix.mp3" \
  --out-wav "./single_radio_edit.wav" \
  --out-mp3 "./single_radio_edit.mp3" \
  --t-out 11.000 \
  --t-in 66.384615 \
  --xfade-ms 12.0 \
  --target-lufs -13.2 \
  --ceiling-dbtp -1.20 \
  --side-boost-db 2.2
```

## `master_5stem_residual_engine.py` (v1.0 // Zero-Phase 5-Stem Lossless Residual & Wide-Stage Engine)

Client-agnostic, 100% zero-phase 5-stem mastering utility built specifically for AI/neural 4-stem splits paired with a lossless stereo master WAV where the separator drops unmodeled instruments (such as rhythm guitars, percussion, risers, or stereo sheen) out of `other`:
- **Auto-Lag & 5th Lossless Residual Extraction:** Strips upstream DC bias (`20 Hz` zero-phase HPF + sample mean removal), auto-verifies sample lag via FFT cross-correlation (`0-sample` alignment), computes `R = M - (V + D + B + O)`, and projects 5-stem soft STFT Wiener masks (`nperseg=4096, hop=1024, power=1.6`) directly onto the lossless stereo WAV (exact lossless reconstruction with zero AAC compression artifacts).
- **Per-Stem Zero-Phase Sculpting:** Sub-`180 Hz` mono bass lock with kick-triggered dynamic sub pocket (`3 ms / 52 ms`) and `4x`-oversampled band-limited (`160-1500 Hz`) analog saturation; transient-preserving drum punch; zero-phase relative-ratio vocal de-esser (`6.5-10.5 kHz`) + `1.75:1` vocal glue; breakdown-aware HPF (`--open-low-windows`) and vocal-triggered mid pocket on `other + residual`.
- **Mono-Safe Blumlein Wide-Stage & Silk-Oxide Gloss:** `1025`-tap Kaiser FIR complementary split (`220 Hz`) with chorus-blooming Side width and `Other`-only `4.5 ms / 7.9 ms` Blumlein Side reflections (`<-330 dB` algebraic mono fold-down error), finished through `1.45:1` bus glue, `4x`-oversampled asymmetric silk-oxide gloss (`0.00000%` DC), and `4x` zero-lag true-peak limiting (`-12.5 LUFS / -1.20 dBTP`).
- **Single-Pass Studio Suite Exports:** Simultaneously renders the Release Master (`--out` + `--mp3-out`), exact loudness-matched A/B reference (`--matched-out`), vocal-free Instrumental Club Bed (`--inst-out`), isolated 5th Lossless Residual Stem (`--stem5-out`), and forensic JSON telemetry (`--metrics-json`).

### Example

```bash
python master_5stem_residual_engine.py \
  --stems-dir "./track_stems" \
  --lossless-ref "./lossless_mix.wav" \
  --out "./track_5stem_master.wav" \
  --mp3-out "./track_5stem_master.mp3" \
  --matched-out "./track_ab_matched.wav" \
  --inst-out "./track_instrumental_club_bed.wav" \
  --stem5-out "./track_stem5_residual.wav" \
  --metrics-json "./forensic_master_report.json" \
  --target-lufs -12.5 \
  --ceiling -1.20 \
  --verse-windows "14.0,38.0;63.0,89.0" \
  --chorus-windows "46.5,63.0;91.5,109.5" \
  --final-chorus-windows "132.0,157.0" \
  --open-low-windows "109.5,131.5"
```

## `master_hybrid_lossless_spine.py` (v1.0 // Hybrid Lossless-Spine + Zero-Latency Parallel Stem Polish)

Zero-dependency (`numpy` + `ffmpeg` only) fast hybrid mastering CLI designed for lossless 48 kHz WAV tracks accompanied by 0-sample-aligned lossy AI stem splits (`vocals`, `other`, `bass`, `drums`) where full stem summation loses high-frequency air or vocal fidelity:
- **Lossless Stereo Spine Preservation:** Keeps 100% of the lossless WAV as the core mix, repairing inter-sample drum overs (`adeclip`), cleaning sub-28 Hz rumble, warming low-end body (`+0.8 dB @ 72 Hz`), and carving low-mid mud (`-1.4 dB @ 280 Hz`).
- **Band-Limited Parallel Stem Carry:** Auto-detects `vocals` (`600 Hz - 9.5 kHz` presence bloom at `-12 dB` parallel blend) and `other` (`2.2 kHz - 13.5 kHz` 12-string/chorus shimmer at `-14 dB` parallel blend) to lift vocal clarity and top-end sparkle with zero AAC artifact leakage or comb filtering.
- **Transparent Glue & Two-Pass EBU R128 Calibration:** Opens stereo sides `+8%` (`stereotools`), adds gentle `9.5 kHz` air (`+0.9 dB`), glues lightly with slow-attack `1.5:1` compression (`40 ms` attack / `180 ms` release), tames stray spikes before two-pass `loudnorm`, and resamples via 28-bit `soxr` to **24-bit / 48 kHz WAV** and optional **320 kbps CBR MP3** (`-14.6 LUFS / -1.2 dBTP` default) with automated before/after metering verification.

### Example

```bash
python master_hybrid_lossless_spine.py \
  --mix "./track_mix.wav" \
  --stems-dir "./track_stems" \
  --out-wav "./track-nrl-master-24bit-48k.wav" \
  --out-mp3 "./track-nrl-master-320k.mp3" \
  --target-lufs -14.6 \
  --ceiling-dbtp -1.2
```

## `master_spectrogram_vocal_swap.py` (v1.0 // Zero-Lag Spectrogram Vocal-Swap & Climax Duet-Bus Engine)

Zero-dependency (`numpy` + `ffmpeg` only) algebraic vocal-replacement and dynamic duet mastering CLI built for multimodal spectrogram-steered vocal re-tracking (when an AI music producer re-tracks crystal-clean close-mic vocals on the exact `0.00 ms` rhythm/chord grid of a lossless original take):
- **Auto-Lag Lock & Algebraic Lossless Instrumental Isolation:** Verifies sample-level alignment via FFT cross-correlation (`--repaired-ref`), auto-aligns to `0.00 ms`, and computes `Lossless_Inst = Orig_Mix - Orig_Vocals` so instrumental lead guitars, strings, and wide stereo choruses remain 100% bit-for-bit lossless with zero ghost residue.
- **Dual Raised-Cosine Vocal Automation Buses:**
  - `--main-windows`: Clean close-mic vocal bus (`120 Hz` HPF, `-1.0 dB @ 360 Hz`, `+1.8 dB @ 3.2 kHz`, `+1.2 dB @ 8.5 kHz`) for intros, verses, tucked whisper bridges, and outros.
  - `--duet-windows`: Dedicated Climax Duet vocal bus carving a `-2.0 dB @ 1.9 kHz` (`Q=1.2`) center pocket and opening M/S width (`mlev=0.95, slev=1.18`) so stacked harmonies bloom wide around center-panned lead guitars and snare hits instead of competing in the upper-mids.
- **28-bit SOXR True-Peak Delivery:** Finishes through optional parallel `other` sparkle (`2.2-13.5 kHz`), slow-attack `1.5:1` bus glue, lookahead peak tamer, and two-pass EBU R128 calibration (`-14.6 LUFS / -1.2 dBTP`) to **24-bit / 48 kHz WAV** and **320 kbps CBR MP3**.

### Example

```bash
python master_spectrogram_vocal_swap.py \
  --orig-mix "./original_mix.wav" \
  --orig-vocals "./orig_stems/vocals.m4a" \
  --repaired-vocals "./repaired_stems/vocals.m4a" \
  --repaired-ref "./repaired_mix.wav" \
  --orig-other "./orig_stems/other.m4a" \
  --main-windows "0,9.75:1.0;43.6,65.5:1.05;65.5,76.0:0.55;119.9,999:1.0" \
  --duet-windows "97.5,107.2:0.89;107.2,119.9:0.785" \
  --out-wav "./track-god-mode-hybrid-24bit-48k.wav" \
  --out-mp3 "./track-god-mode-hybrid-320k.mp3" \
  --target-lufs -14.6 \
  --ceiling-dbtp -1.2
```

## `generate_clean_spectrogram_blueprint.py` (v1.0 // Area 33 Zero-Drift Synthetic Target Spectrogram Blueprint Generator)

Zero-dependency (`numpy` + `Pillow` only) synthetic acoustic skeleton & multimodal visual-steering blueprint generator designed for fresh generative audio sessions (preventing Bar 1 to Bar 12 cold-start diffusion haze, intro vibrato wobble, and arrangement drift):
- **Mathematically Pure Zero-Drift STFT Physics:** Synthesizes a sample-locked stereo acoustic skeleton at any `--bpm`, `--duration`, and harmonic `--preset` (`coastal-soul` or `darksynth`) with razor-sharp vertical kick/snare/hi-hat transient pillars, centered zero-wobble vocal formant stacks, clean harmonic chord ladders, and pure `-76 dB` dark-purple inter-beat air gaps from Bar 1 (`0:00.0`).
- **3200x1800 Adobe Audition-Style Steering HUD:** Renders dual `L` / `R` Inferno-palette spectrograms (`0 - 18 kHz`, psychoacoustic power-warped frequency axis), green stereo waveform strip, exact timeline ruler, vertical section dividers, and seven color-coded callout boxes (`[1]` through `[7]`) with a Producer Multimodal Steering Legend strip.
- **Optional Reference Skeleton WAV (`--out-wav`):** Optionally exports the synthesized 16-bit/48 kHz skeleton alongside the annotated PNG blueprint.

### Example

```bash
python generate_clean_spectrogram_blueprint.py \
  --out-png "./Area33-Zero-Drift-Target-Spectrogram-Blueprint-90BPM.png" \
  --bpm 90.0 \
  --duration 135.0 \
  --preset coastal-soul \
  --key "E Major / C# Minor"
```
