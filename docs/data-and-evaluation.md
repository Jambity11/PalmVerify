# Dataset and evaluation protocols

## MPD 2.0 files

Obtain [MPD 2.0](https://cslinzhang.github.io/MobilePalmPrint/) separately. The application runs with the released weights even when the dataset is absent.

| Local path | Contents and use |
| --- | --- |
| `MPDv2/original palms/PalmSet/PalmSet/` | Full JPG photographs and corresponding MATLAB annotations. Use pairs for detector training and geometric evaluation. A full photo alone suffices for recognition replay. |
| `MPDv2/generations/1-keypoint detection/` | Course-generated detection examples and VOC XML boxes, including transformed views. The released DFG model uses the original JPG/MAT pairs. |
| `MPDv2/generations/2-ROI verification/ROI/` | 16,000 official palm crops for encoder training and ROI benchmarks. |
| `artifacts/mpd_roi.csv` | Generated manifest with participant, session, device, hand, sample and partition. |

For example, `001_1_h_l_01.jpg` depicts the full hand, `001_1_h_l_01.mat` contains its annotations and `001_1_h_l_01_ROI.jpeg` is the corresponding crop. The fields identify participant 001, session 1, Huawei, left hand and sample 01. The alternative device code `m` denotes Xiaomi and `r` denotes the right hand.

## Split and training targets

Run `python -m experiments.prepare_mpd` to generate the manifest. Seed 42 partitions participants. Both hands, both devices and all sessions of one participant stay together.

| Split | People | Hands | Official ROIs | JPG/MAT pairs available for the original detector run |
| --- | ---: | ---: | ---: | ---: |
| Train | 120 | 240 | 9,600 | 2,234 |
| Validation | 40 | 80 | 3,200 | 640 |
| Test | 40 | 80 | 3,200 | 876 |

The detector run used an incomplete extraction with 3,768 JPGs and 3,756 MAT files. Matching basenames gave 3,750 pairs. Later runs used the full photo collection. Repeating detector training with all five archives changes the training set. Record the sample list and manifest fingerprint with the result.

- The [detector trainer](../experiments/train_detector.py) reads `slots` from the MAT file, takes the midpoint of each of two marker pairs and adds a palm reference point. The network learns three heatmaps. The geometric cropper uses these predictions at inference.
- The [encoder trainer](../experiments/train.py) uses the official ROIs with a separate class for each hand. Mirrored training hands have distinct labels, giving 480 training classes and 19,200 views from 9,600 original crops. The model learns an embedding with ArcFace. New users enroll without retraining.

## Pair verification

The standard Huawei protocol pairs session 1 with session 2. Each validation and test set has 8,000 genuine pairs and 8,000 sampled impostor pairs, using seeds 43 and 44 respectively. The false accept rate (FAR) counts accepted impostor pairs. The false reject rate (FRR) counts rejected genuine pairs. The validation threshold makes the two rates as close as possible. Apply it unchanged to the test set. Pair accuracy counts correct decisions across both groups.

For the full-photo protocol, `experiments.evaluate_capture` records failed crops separately. It matches successful photos across sessions and compares automatic and official crops on the same photo pairs. Each crop method uses its own validation calibration. See the [comparison](experiment-report.md#full-photo-evaluation).

## Enrollment consistency

Compute all three pairwise cosine similarities. Their minimum must reach the enrollment threshold. The verification threshold and this threshold serve different decisions. The calibration uses all distinct same-hand triples and mixtures containing two photos of one hand and a third photo of another hand, including a participant's opposite hand.

| Check on the recorded test subset | Mixed triples accepted | Genuine triples rejected |
| --- | ---: | ---: |
| Pair threshold applied to enrollment | 1.17% | 1.55% |
| Dedicated enrollment calibration | 644/207,900 (0.31%) | 59/2,640 (2.23%) |

These are rates over combinations. A live user's retake rate also depends on framing and capture quality. See the [enrollment report](../artifacts/mobilenetv2_gdc/capture_report.enrollment.json).

## Open-set identification

Enrollment uses three photos of each hand. The system ranks hands and may reject every candidate. Rank-1 measures how often the correct hand comes first. The detection and identification rate (DIR) counts enrolled queries that also reach the threshold. The open-set FAR counts unknown queries accepted as any enrolled hand. Report wrong accepted identities separately. The validation FAR target sets an operating point. Test FAR can differ.

The [official ROI comparison](experiment-report.md) uses a mean template. The [matching study](matching-study.md) replays full photos and evaluates the deployed best-of-three rule. Use the same detector, encoder, split and query protocol when comparing alternatives. Recalibrate after changing any scoring rule.

## Historical ten-person replay

The small gallery used the left hands of ten validation participants, three Huawei enrollment photos each and 100 Huawei plus 100 Xiaomi queries from the second session. Every query had an enrolled identity. The original MobileFaceNet mean template passed 160/200 queries. The selected MobileNetV2-GDC mean template passed 176/200. Replaying the calibrated best-of-three method on the latter features produced 179/200 correct accepts and zero wrong accepts. This subset only measures enrolled-user performance.

```powershell
uv run python -m experiments.compare_demo_matching --config demo.json --enrollment artifacts/runs/mv2gdc-integration/mpd-demo-10.json --report artifacts/runs/open-set-v1/demo-replay.json
```

This command expects the matching local demo manifest and image files. For a fresh evaluation use the [training guide](training.md) and the [matching scripts](matching-study.md#reproduction).
