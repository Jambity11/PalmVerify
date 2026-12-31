# System architecture

One FastAPI process serves the desktop console at `/` and the camera page at `/scan`. A session connects one active scanner to the desktop. Both clients can start enrollment and manage people. The server sends different views of the same session to each client. See [pairing and the session API](phone-console.md).

## Visual pipeline

```mermaid
flowchart LR
  A["Camera and MediaPipe guide"] -->|JPEG| B["DFG landmarks and alignment"]
  B -->|224 x 224 ROI| C["MobileNetV2-GDC embedding"]
  C -->|Enroll| D["Check three pairs"]
  D -->|Consistent| E[("Templates")]
  D -->|Conflict| F["Retake a photo"]
  C -->|Identify| G["Compare samples and keep the best score"]
  E --> G
  G --> H{"Meets threshold?"}
  H -->|Yes| I["Person and hand"]
  H -->|No| J["No match"]
```

1. **Guide the capture.** MediaPipe Web predicts 21 hand landmarks locally. The page draws a rotating guide and checks position, scale, angle, light and sharpness. Video and preview landmarks stay on the capture device. The server receives one JPEG per selected frame.
2. **Locate and align the palm.** The DFG (double-finger-gap) detector uses a ResNet18-FPN backbone. It resizes and pads the image to 256 × 256 and estimates the centers of two pairs of finger-gap markers plus a palm reference point. Geometric checks reject unreliable detections. The cropper uses these points to align a 224 × 224 ROI. Diagnostics show the crop the server actually used.
3. **Extract features.** MobileNetV2-GDC maps the ROI to a normalized 512-dimensional vector. ArcFace supervises identity learning during training. Inference uses the embedding directly.
4. **Identify or reject.** Compare the query with enrolled samples from the same model version. Score each hand by its best sample and compare the highest score with the validation threshold.

The service checks model fingerprints and crop versions against calibration metadata. The normal configuration uses `artifacts/dfg_detector.pt`. The `--detector` option also supports a compatible MediaPipe setup. DINOv2 and LBP serve as experimental baselines.

## Enrollment and identification

The operator selects a name, avatar and hand. Each of the three slots opens a separate camera view. Tapping the shutter closes the view and starts the upload. The user can open the next slot immediately. Camera tracks are released between photos. The page can retain the tracking model for up to a minute.

The server associates each upload with a task and slot. Each model runs serially, but cropping one photo can overlap with encoding another. Once all features arrive, the server checks every pair for consistency. If two samples agree, it can keep the pair and request a retake. If all pairs disagree, it keeps the first slot. A single database transaction saves the three vectors and their normalized mean. Replacement leaves the old template intact until the new samples pass.

For automatic identification the phone selects a good frame during a stable interval of about 650 ms. After a result, the user removes the hand for about 650 ms to trigger a new scan. Turning off **Auto scan** enables manual capture. The console groups the top three candidates by person, keeping the best hand per person. The `sample_scores` array follows capture order. `best_sample` starts at 1 and breaks ties in favor of the earliest sample.

## Session and persistence

- A task change invalidates late uploads. Temporary disconnections can recover the in-memory enrollment state. Restarting the server requires pairing again.
- SQLite stores names, avatars, hand templates and model versions. Older rows without `samples` keep their mean vector. Re-enrolling creates three samples.
- With a PCA basis available, the server also records the projected sample points and basis fingerprint. The plot helps inspect matches. Scoring uses all 512 dimensions.
- Capture previews and diagnostic images stay in session memory. The scanner receives a limited result, while the desktop can inspect candidates and diagnostics.

The serving and evaluation paths share the [vision code](../src/palmverify/vision/) and [scoring functions](../src/palmverify/matching.py). See the [data guide](data-and-evaluation.md) before altering either pipeline.
