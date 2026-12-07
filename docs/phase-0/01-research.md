# 01 — Technical Research: Steganography & Steganalysis

Status: Phase 0 deliverable · Last updated: 2026-12-07

This document is the technical foundation for every later design decision. Each
section ends with **"Implications for the platform"**, which turns the research
into concrete engineering constraints.

---

## 1. What steganography is

Steganography is the practice of hiding the **existence** of a message, not just
its content. The standard formal model is Simmons' *Prisoners' Problem* (1983):

- Alice and Bob communicate through a channel watched by a **warden** (Wendy).
- Wendy passes innocent-looking messages (**covers**) and blocks anything suspicious.
- Alice embeds a secret **payload** into a cover, which produces a **stego object**.
  Bob extracts the payload, usually with a shared **stego key**.

Core vocabulary used throughout this project:

| Term | Meaning |
|---|---|
| Cover | The original carrier medium (image, audio, video) |
| Payload / message | The data being hidden |
| Stego object | Cover + embedded payload |
| Stego key | Secret that controls *where* and/or *how* bits are embedded |
| Embedding rate | Payload bits per available cover element (e.g. bpp = bits per pixel, bpc = bits per channel) |
| Capacity | Maximum payload a cover can carry under a given algorithm |
| Imperceptibility | A human cannot perceive the change (measured by PSNR/SSIM/SNR) |
| Undetectability (security) | A *statistical* detector cannot tell stego from cover (a much harder goal) |
| Robustness | Payload survives processing (compression, resizing, noise) |

The three competing goals of **capacity, undetectability and robustness** form a
trade-off triangle. Improving one costs at least one of the other two.

**Kerckhoffs' principle applies.** Security must rest on the key, not on the
secrecy of the algorithm. A warden is assumed to know every algorithm this
platform implements.

**Square-root law (Ker, Fridrich, Pevný et al., 2008–2009).** For imperfect
steganography, secure capacity grows only with the square root of the cover
size, not linearly. Practical consequence: low embedding rates are
disproportionately safer than high ones.

### Implications for the platform
- Report **imperceptibility** (PSNR/SSIM) and **detectability** (steganalysis
  scores) as separate metrics. A high PSNR does *not* mean undetectable.
- Report the embedding rate (bpc/bpp) with every operation. It is the main
  variable that drives detectability.

---

## 2. Steganography vs. cryptography vs. digital watermarking

| Property | Cryptography | Steganography | Digital watermarking |
|---|---|---|---|
| Goal | Hide message **content** | Hide message **existence** | Bind info (owner/ID) to media |
| Adversary sees | Ciphertext (obviously encrypted) | Innocent-looking media | Media; may know a mark exists |
| Primary requirement | Confidentiality, integrity | Undetectability | Robustness against removal |
| Payload size | Arbitrary | Small relative to cover | Very small (bits to ~100s of bits) |
| Relation to cover | N/A | Cover is incidental | Mark is *about* the cover |
| Failure mode | Key compromise | Detection (even without decryption) | Mark removed or forged |

The two are combined because they solve different problems:
**encrypt-then-embed** gives confidentiality even if the stego object is
detected. Good encryption also turns the payload into a near-uniform bitstream,
which avoids leaking structure (such as ASCII patterns in bit 7) into LSB
statistics.

### Implications for the platform
- Encryption is optional in Phase 1 but becomes the recommended default in Phase 2.
- Watermarking is **out of scope** as a feature. We mention it only where
  robust techniques (DCT/DWT with QIM) overlap with watermarking literature.

---

## 3. Image LSB steganography

An 8-bit channel value `v ∈ [0,255]` has bits `b7…b0`. Changing `b0` (the least
significant bit, LSB) changes the value by at most 1. This is about 0.4% of the
dynamic range and invisible to humans.

### 3.1 LSB replacement (classic)
`v' = (v & 0xFE) | m` where `m` is the message bit.

- If `m == b0` the value is unchanged. With a random payload, about **50%** of
  used channels change.
- Expected MSE at full capacity (1 bpc, every channel used) is about 0.5, so
  **PSNR ≈ 10·log10(255² / 0.5) ≈ 51.1 dB**.
- **Structural flaw:** even values can only go up (2k→2k+1) and odd values can
  only go down (2k+1→2k). This asymmetry is exactly what chi-square, RS and
  SPA analysis exploit (section 8).

### 3.2 LSB matching (±1 embedding)
If `b0 ≠ m`, randomly add or subtract 1 (respecting 0/255 bounds). The LSB comes
out the same, but the even/odd asymmetry disappears. Chi-square, RS and SPA then
become largely ineffective. Detection needs histogram-smoothing features (HCF
centre of mass, Harmsen & Pearlman 2003; Ker 2005) or machine learning.

### 3.3 Variants we will implement
| Variant | Description | Weakness |
|---|---|---|
| Sequential LSB | Embed in raster order from pixel 0 | Changes concentrated at the top of the image; trivially detected by sequential chi-square |
| Pseudorandom LSB | Key-seeded permutation of channel positions | Still LSB replacement, so RS/SPA still estimate the rate; hides *location*, not *existence* |
| Adaptive LSB | Embed only where local complexity (variance/edges) is high; optionally ±1 | Selection rule must be reproducible by the receiver from data *unchanged by embedding* (e.g. computed on the 7 MSBs) |
| k-bit LSB | Use 2+ low bits per channel | Higher capacity, visibly lower PSNR, much easier to detect |

**Selection-channel pitfall (adaptive).** If the receiver computes "busy regions"
from the stego image and embedding changed those values, sender and receiver
disagree about positions. The standard fix is to compute the texture measure on
`v >> 1` (bits 7..1), which LSB embedding never alters.

**State of the art, for context.** Modern adaptive schemes (HUGO 2010,
WOW 2012, S-UNIWARD 2014, HILL 2014) minimise a distortion function with
**Syndrome-Trellis Codes** (Filler, Judas & Fridrich 2011). STC implementation
is a stretch goal. Our "adaptive LSB" is an educational approximation, and the
docs must say so.

### 3.4 Format constraints
- **Lossless formats only** (PNG, BMP, lossless WebP/TIFF later). JPEG
  re-encoding destroys spatial LSBs.
- **Palette (indexed) images** (PNG mode `P`, GIF): pixel values are palette
  indices, so flipping an index LSB can change the colour drastically. These are
  either converted to RGB (with a warning) or rejected.
- **Alpha channel:** embedding in alpha is possible but is a strong anomaly
  (e.g. fully opaque images suddenly have alpha=254). The default is RGB only.
- **16-bit PNGs:** the "LSB" is then 1/65536 of the range. They are supported
  later; Phase 1 normalises or rejects them explicitly.
- **Metadata:** re-encoding drops or changes ancillary chunks (`tEXt`, `iCCP`,
  `eXIf`). The platform must state what it preserves.

### Implications for the platform
- Phase 1 implements sequential LSB replacement, because it is the reference and
  the easiest target for the Phase 6 detectors.
- Phase 4 adds pseudorandom, adaptive and LSB matching so steganalysis can be
  tested against progressively harder targets.

---

## 4. Audio LSB steganography

Uncompressed PCM WAV stores samples as signed integers (commonly 16-bit, 44.1 kHz).
LSB embedding of a 16-bit sample changes amplitude by 1/32768, which is about
−90 dBFS of added noise and generally inaudible.

- **Capacity** (1 LSB/sample): `samples × channels` bits. One minute of 44.1 kHz
  stereo gives about 5.3 Mbit (≈ 661 KB) of raw capacity.
- **Weaknesses:** silent passages (runs of digital zeros) become noisy, which is a
  strong anomaly. Embedding should skip or limit near-silent frames (adaptive
  selection on `sample >> 1`, as in images). Chi-square/RS-style analysis carries
  over to 1-D signals.
- **Formats:** WAV PCM 8/16/24-bit and float32. Float WAV has no meaningful
  integer LSB, so Phase 5 is PCM integer only. FLAC is lossless, so it is
  feasible later. MP3/AAC destroy LSBs.

**Alternative audio techniques** (Bender et al., *Techniques for Data Hiding*, 1996):

| Technique | Principle | Robustness | Capacity |
|---|---|---|---|
| Echo hiding | Add faint echoes with delay d0/d1 encoding 0/1; decode via cepstrum | Moderate (survives some compression) | Very low (~10s of bps) |
| Phase coding | Encode bits in the phase of the first segment's spectrum | Moderate | Low |
| Spread spectrum | Spread each bit over a wide band with a PN sequence | High | Very low |
| Tone insertion / FFT-domain QIM | Quantise selected spectral magnitudes | Moderate | Low |

### Implications for the platform
- Phase 5 covers PCM WAV LSB with silence-aware selection, plus SNR/segmental SNR
  metrics.
- Echo hiding is the recommended second audio technique (well documented and
  easy to evaluate).
- `librosa` is **not needed** for LSB. `soundfile` + NumPy is enough. `librosa`
  (heavy: numba/llvmlite) is deferred until spectral features are actually
  required, and SciPy's STFT may be enough even then.

---

## 5. Frequency-domain steganography (general)

Frequency-domain methods transform the cover into a basis where coefficients
represent spatial frequencies. They then embed by modifying coefficients and
inverse-transform.

Why bother:
1. **Native format compatibility.** JPEG *stores* DCT coefficients, so embedding
   there is the only way to hide data in JPEG without decompress/recompress
   artefacts.
2. **Robustness.** Embedding in mid/low-frequency coefficients with
   quantisation-based methods can survive mild recompression.
3. **Perceptual shaping.** Changes spread over a whole block instead of single
   pixels.

They are **not** automatically robust or undetectable. JSteg (DCT LSB
replacement) is detected by chi-square just like spatial LSB. Robustness must be
measured per transformation (Phase 8 robustness matrix).

---

## 6. DCT and DWT techniques

### 6.1 DCT (Discrete Cosine Transform)
JPEG splits each channel (in YCbCr) into 8×8 blocks and applies a 2-D DCT-II:

```
F(u,v) = ¼·C(u)C(v)·Σx Σy f(x,y)·cos[(2x+1)uπ/16]·cos[(2y+1)vπ/16]
```

It then quantises with a quality-dependent table: `Fq = round(F / Q)`. The DC
coefficient (0,0) is the block mean, and higher (u,v) are higher frequencies.

| Method | Embedding | Notes |
|---|---|---|
| JSteg (1990s) | LSB replacement of quantised AC coeffs ∉ {0,1} | Detected by chi-square |
| OutGuess (Provos 2001) | Random positions + histogram correction | Defeated by blockiness calibration (Fridrich 2002) |
| F5 (Westfeld 2001) | Decrement \|coef\| + **matrix encoding** (fewer changes per bit) | Shrinkage; detected by calibration; nsF5 fixes shrinkage |
| QIM (Chen & Wornell 2001) | Quantise a coefficient to one of two interleaved lattices (bit 0/1) with step Δ | Robustness tunable via Δ; the basis for robust embedding |

**Engineering reality check.** Pillow and OpenCV do **not** expose JPEG quantised
coefficients. True JPEG-domain embedding needs libjpeg coefficient access, for
example the `jpeglib` Python package (Butora et al.). We therefore split DCT work
in two:

- **DCT-QIM on lossless output (Phase 4, primary):** block-DCT the luminance
  channel with SciPy, embed by QIM in selected mid-frequency coefficients,
  inverse-DCT, round to uint8 and save as PNG. Then *measure* survival under
  JPEG recompression at Q = 95/90/75/50. This is honest, testable and
  demonstrates robustness trade-offs.
- **JPEG-native coefficient embedding (stretch):** JSteg/F5-style via `jpeglib`,
  only if the library is verified as maintained and installable in our container.

**Rounding loss.** After the inverse DCT, values are rounded and clipped to
[0,255], which perturbs coefficients. QIM's step Δ must leave enough margin,
otherwise extraction fails even with no attack. ECC (Phase 8) absorbs residual
errors.

### 6.2 DWT (Discrete Wavelet Transform)
A one-level 2-D DWT splits an image into four sub-bands: **LL**
(approximation), **LH**, **HL** (horizontal/vertical detail) and **HH**
(diagonal detail). Multi-level decomposition recurses on LL.

- Embedding in HH/LH/HL is perceptually cheap (texture/edges). Embedding in LL
  is robust but visible.
- **Haar** is the simplest. **CDF 5/3 / LeGall** has an **integer-to-integer
  lifting** form, which is essential: floating-point DWT + rounding back to
  uint8 does not round-trip exactly, so naive LSB-of-coefficient embedding breaks.
- Two viable designs:
  1. **Integer wavelet (lifting) + LSB of detail coefficients.** Exact and
     reversible, but fragile (no robustness).
  2. **Float DWT + QIM on detail coefficients.** Tolerates rounding and mild
     attacks; capacity is lower.
- Library: **PyWavelets** (`pywt`). It is missing from the proposed stack and
  must be added.

### Implications for the platform
- Add `PyWavelets` to the stack. `scipy.fft.dctn` covers DCT.
- Treat robustness as an *experimental result*, never an assumption.

---

## 7. Video steganography

A video is a sequence of frames plus an audio stream, in a **container**
(MP4, MKV, AVI) using a **codec** (H.264, H.265, VP9, FFV1).

| Approach | Where bits go | Survives lossy re-encode? |
|---|---|---|
| Frame-wise spatial LSB on a **lossless** codec (FFV1, lossless H.264 `-qp 0`, raw/PNG frames) | Pixels of selected frames | **No.** Any lossy transcode destroys it |
| DCT/QIM in I-frames (decoded domain) | Mid-frequency coefficients | Partially, at strong Δ and modest compression |
| Compressed-domain: motion vectors, intra-prediction modes, quantised coefficients of H.264 | Encoder decisions | Survives *storage* but not transcode; needs a custom encoder |
| Audio track | Reuse the audio module | Only if audio stays lossless |

Key practical issues:
- Lossy codecs (H.264/H.265) with default settings **completely destroy**
  pixel-LSB payloads. Even "decode then re-encode identically" is not
  bit-exact.
- Frame selection should be key-seeded, and the payload spread across frames
  with a per-frame header and sequence number, so loss of a frame is detectable.
- Changing chroma subsampling (yuv444 → yuv420) destroys chroma LSBs; the
  pipeline must pin the pixel format.
- Processing cost is large. Video jobs must run in Celery with time and memory
  limits.

### Implications for the platform
- Phase 9 uses FFmpeg to decode to raw RGB frames, embeds via the image engine,
  and re-encodes with **FFV1 in MKV** (or `libx264rgb -qp 0`). Compressed-domain
  embedding is research/stretch only.
- **OpenCV is optional.** FFmpeg via subprocess (pinned pix_fmt, rawvideo pipe)
  + NumPy is enough, and OpenCV's FFmpeg build can silently change pixel
  formats. We add `opencv-python-headless` only if a concrete need appears
  (e.g. frame-difference analytics).

---

## 8. Statistical steganalysis

Steganalysis decides whether an object contains hidden data (detection). In
advanced forms it estimates the payload size (quantitative steganalysis) or
locates or extracts it (forensic steganalysis).

### 8.1 Visual and first-order attacks
- **LSB plane visualisation.** Render `v & 1` as black/white. Natural images show
  structure in the LSB plane; sequential embedding appears as a noise band at
  the top. This is cheap and very persuasive in reports.
- **Histogram and pairs-of-values.** LSB replacement equalises the frequencies
  of each pair `(2k, 2k+1)`, which produces a "staircase" histogram.

### 8.2 Chi-square attack (Westfeld & Pfitzmann, 1999)
For each pair of values, the expected frequency under full embedding is
`E_k = (h[2k] + h[2k+1]) / 2`. The statistic is

```
χ² = Σk (h[2k] − E_k)² / E_k      (degrees of freedom = number of pairs used − 1)
p = 1 − CDF_χ²(χ², dof)
```

A **high p** (close to 1) means the pairs are suspiciously equal, which points to
embedding. Running it on growing prefixes (1%, 2%, … of the pixels in embedding
order) yields the characteristic curve: p≈1 over the embedded region, dropping
to ≈0 after it. This **locates and sizes sequential payloads**.
Limitations: weak for randomly spread payloads at low rates; blind to LSB matching.

### 8.3 RS analysis (Fridrich, Goljan & Du, 2001)
- Partition the pixels into small groups (e.g. 4 adjacent pixels). Define a
  discrimination (smoothness) function `f(G) = Σ |x_{i+1} − x_i|`.
- Apply flipping masks: `F1` (0↔1, 2↔3, …), `F−1` (−1↔0, 1↔2, …), and `F0`
  (identity). Classify each group as **Regular** (f increases), **Singular**
  (f decreases) or Unusable.
- In natural images `R_M ≈ R_−M` and `S_M ≈ S_−M`. LSB replacement drives
  `R_M` and `S_M` together while `R_−M` and `S_−M` diverge.
- Solving a quadratic from the four counts, measured on the image and on the
  image with all LSBs flipped, **estimates the embedding rate p**.
- Typical accuracy is a few percent of capacity on natural images. Noisy,
  scanned or previously processed images give a non-zero baseline (false
  positives around 0.02–0.05 are common).

### 8.4 Sample Pair Analysis (Dumitrescu, Wu & Wang, 2003)
SPA analyses pairs of adjacent samples `(u,v)` partitioned by trace sets, and
uses closed-form relationships between the counts that hold for natural signals
and are broken predictably by LSB replacement. It solves a quadratic for the
rate `p`. It is generally more accurate than RS at low rates, and it applies to
both images and audio.

### 8.5 Other indicators
| Indicator | What it captures | Caveat |
|---|---|---|
| LSB-plane entropy / runs test | Randomness of the LSB plane | Natural noisy images also have random LSBs |
| Neighbour correlation (horizontal/vertical) | Embedding adds noise, so correlation drops slightly | Small effect; content-dependent |
| HCF-COM (Harmsen & Pearlman) | LSB matching acts as a low-pass filter on the histogram, so the HCF centre of mass shifts | Needs a calibration reference |
| Pairs analysis (Fridrich, Goljan & Soukal) | Colour-pair structure | Mainly palette images |
| Calibration (JPEG) | Crop 4 px + recompress to estimate cover statistics | JPEG only |
| Container anomalies | Trailing data after IEND/EOF, odd chunks, size mismatches | Catches "appended file" tools, not true stego |

### 8.6 Interpreting results
All of these give **evidence, not proof**. Natural sources of false positives
include previously LSB-modified images, synthetic or computer-generated
graphics, heavily processed or denoised images, scanned images and
low-bit-depth sources.

### Implications for the platform
- Every detector returns `{statistic, estimated_rate?, p_value?, threshold,
  indicator_level, evidence, limitations}`.
- Aggregate into a four-level verdict, **No significant indicators /
  Suspicious / Strong evidence of <pattern> / Inconclusive**, with an explicit,
  documented decision rule (see requirements FR-SA-12).
- Calibrate thresholds empirically on our own clean dataset. Literature
  thresholds are a starting point, not a guarantee.

---

## 9. Machine learning for steganalysis

### 9.1 Feature-based (classical)
- **SPAM** (Subtractive Pixel Adjacency Matrix, Pevný, Bas & Fridrich 2010):
  Markov transition probabilities of truncated pixel differences. 686 features
  (2nd order). Good against LSB matching.
- **SRM** (Spatial Rich Model, Fridrich & Kodovský 2012): ~34,671 features from
  many high-pass residual filters, quantised and co-occurrence counted. It is the
  classic standard and is paired with an **FLD ensemble classifier**.
- Practical choice for this project: SPAM-686 plus a reduced SRM subset (a few
  residual types), with **Random Forest, linear SVM and logistic regression**
  from scikit-learn. This is feasible on CPU and explainable via feature
  importance.

### 9.2 Deep learning
- Xu-Net (2016), Ye-Net (2017), **SRNet** (Boroumand, Chen & Fridrich 2019).
  SRNet learns the residuals end-to-end without a fixed high-pass layer.
- Training needs thousands of image pairs and GPU hours. On CPU only, use small
  crops (e.g. 256×256), a compact CNN, and accept limited results.

### 9.3 Methodological traps
| Trap | Mitigation |
|---|---|
| **Data leakage**: cover and stego versions of the same image in train *and* test | Split by **source image ID** (group k-fold) |
| **Cover-source mismatch**: train on camera A, test on camera B, and accuracy collapses | Report per-source results; test on a held-out source |
| Payload-rate mismatch | Train/test across a grid of rates (0.05–1.0 bpc); report per-rate curves |
| Misleading accuracy on imbalanced data | Report precision/recall/F1/ROC-AUC + confusion matrix; fix class balance |
| Over-claiming | Present outputs as probabilities with a model card stating training distribution and known blind spots |

**Datasets.** BOSSbase 1.01 (10,000 grayscale 512×512 images) is the academic
standard, and ALASKA2 is a larger, more diverse benchmark. Licences must be
checked before redistribution, so the platform ships **download scripts, not the
datasets**. A small self-generated demo set uses public-domain images or
procedurally generated covers.

### Implications for the platform
- PyTorch lives in a **separate, optional ML worker image**, so the API image is
  not bloated by about 2 GB.
- scikit-learn models are the default deliverable. A CNN is an experiment with
  documented results, not a dependency of core features.

---

## 10. Limitations of the techniques (summary)

| Technique | Capacity | Imperceptibility | Undetectability | Robustness | Main limitation |
|---|---|---|---|---|---|
| Sequential LSB | Very high (≤ 3 bpp RGB) | Excellent (~51 dB at full) | Very poor | None | Chi-square locates it |
| Pseudorandom LSB | Very high | Excellent | Poor | None | RS/SPA estimate the rate |
| LSB matching | Very high | Excellent | Moderate | None | ML/HCF detects it at moderate rates |
| Adaptive LSB (ours) | Medium | Excellent | Moderate | None | Simplified; not STC-optimal |
| DCT-QIM | Low–medium | Good (Δ-dependent) | Moderate–poor | Mild JPEG | Rounding errors; needs ECC |
| DWT (integer, LSB) | Medium | Very good | Moderate | None | Fragile |
| DWT-QIM | Low | Good | Moderate | Mild noise/JPEG | Low capacity |
| Audio LSB | Very high | Excellent | Poor in silence | None | Silence and lossy codecs |
| Echo hiding | Very low | Good | Moderate | Some | Tiny capacity |
| Video frame LSB (lossless) | Huge | Excellent | Poor per frame | None | Any lossy transcode destroys it |

**General limitations the platform must state openly:**
1. No technique survives arbitrary transformations. Robustness is per attack and
   per strength.
2. Steganalysis cannot prove *absence* of hidden data. "No indicators" means "no
   indicators *for the methods tested*".
3. Statistical detectors are calibrated for specific embedding families
   (mostly LSB replacement).
4. ML detectors generalise poorly outside their training distribution.
5. Encryption protects content, not existence. A detected stego object with
   strong encryption still reveals that communication occurred.

---

## References (primary literature)

- G. J. Simmons, "The Prisoners' Problem and the Subliminal Channel," CRYPTO 1983.
- W. Bender, D. Gruhl, N. Morimoto, A. Lu, "Techniques for Data Hiding," IBM Systems Journal 35(3–4), 1996.
- A. Westfeld, A. Pfitzmann, "Attacks on Steganographic Systems," Information Hiding 1999.
- J. Fridrich, M. Goljan, R. Du, "Reliable Detection of LSB Steganography in Color and Grayscale Images," ACM MM&Sec 2001.
- A. Westfeld, "F5 — A Steganographic Algorithm," Information Hiding 2001.
- N. Provos, "Defending Against Statistical Steganalysis," USENIX Security 2001.
- B. Chen, G. Wornell, "Quantization Index Modulation," IEEE Trans. Inf. Theory 47(4), 2001.
- S. Dumitrescu, X. Wu, Z. Wang, "Detection of LSB Steganography via Sample Pair Analysis," IEEE TSP 51(7), 2003.
- J. Harmsen, W. Pearlman, "Steganalysis of Additive Noise Modelable Information Hiding," SPIE 2003.
- A. Ker, "Steganalysis of LSB Matching in Grayscale Images," IEEE SPL 12(6), 2005.
- T. Pevný, P. Bas, J. Fridrich, "Steganalysis by Subtractive Pixel Adjacency Matrix," IEEE TIFS 5(2), 2010.
- T. Filler, J. Judas, J. Fridrich, "Minimizing Additive Distortion in Steganography Using Syndrome-Trellis Codes," IEEE TIFS 6(3), 2011.
- J. Fridrich, J. Kodovský, "Rich Models for Steganalysis of Digital Images," IEEE TIFS 7(3), 2012.
- V. Holub, J. Fridrich, T. Denemark, "Universal Distortion Function for Steganography in an Arbitrary Domain," EURASIP JIS 2014.
- M. Boroumand, M. Chen, J. Fridrich, "Deep Residual Network for Steganalysis of Digital Images," IEEE TIFS 14(5), 2019.
- A. Biryukov, D. Dinu, D. Khovratovich, S. Josefsson, "Argon2 Memory-Hard Function," RFC 9106, 2021.
- NIST SP 800-38D, "Recommendation for Block Cipher Modes of Operation: GCM and GMAC," 2007.
