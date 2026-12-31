# Identifying enrolled hands and rejecting unknown hands

The application keeps three 512-dimensional samples per hand. **M1, best of three**, takes the highest cosine similarity for each hand and compares the winning score with its calibrated threshold. All methods in this study use the same frozen DFG detector, MobileNetV2-GDC encoder and enrollment checks.

| Test outcome | Original mean template (T0) | Per-hand calibration (M8) | Best of three (M1) |
| --- | ---: | ---: | ---: |
| Correct hand accepted | 753/800 | 763/800 | 763/800 |
| Wrong enrolled hand accepted | 2/800 | 3/800 | 0/800 |
| Unknown hand accepted | 17/800 | 39/800 | 12/800 |

**Selection history.** M8 won the initial validation ranking. Its unknown accepts rose from 15 on validation to 39 on test. After inspecting those results we chose M1 with its original validation threshold. Test outcomes therefore influenced the deployment choice. A fresh group of participants is needed to estimate performance independently.

## Experimental design

- **Input.** Resize full photographs to a maximum long side of 1,280 pixels, re-encode at JPEG quality 91, then run DFG and the epoch 38 encoder. Each method reuses the same cached features. The experiment excludes live preview, network latency and camera exposure changes.
- **Classifier training.** The first 28 training participants by ID supplied 14 enrolled and 14 unknown participants. The first three second-session photos per hand and device produced 336 queries. The binary target was whether the top candidate was the correct hand. These people contributed to embedding training, which may make classifier training results optimistic.
- **Validation and test.** Each partition has 40 distinct people. Enroll both hands of the first 20 people by ID. Reserve the other 20 as unknown. Use the first three consistent Huawei photos from session 1, filling failed slots in order. If the sequence runs out, restart one position later. For example, participant 023's right hand used photos 2–4. Query with ten photos per hand per device from session 2.
- **Ranking.** On validation, require at most 2% unknown accepts, then maximize correct accepts. Break ties by fewer wrong hands, fewer unknown accepts and finally table order. Freeze each operating point before test replay.
- **Denominators.** Each split has 800 enrolled and 800 unknown attempts. All enrolled probes cropped successfully. Unknown crop failures numbered 21 on validation and 60 on test. Live capture requests a retake in this case. M1 accepted 12/800 unknown attempts (1.50%), or 12/740 successful unknown crops (1.62%).

## Threshold methods

All T methods use a normalized mean of the three enrollment features. T0 keeps the official ROI threshold. T1 calibrates on the highest scores for unknown validation probes, placing the cutoff between neighboring scores and rejecting ties at the boundary. T2 minimizes balanced error and T3 maximizes accuracy. The two objectives coincide here because the query groups have equal size.

T4 clusters validation top scores into two groups with one-dimensional K-means and takes the midpoint of the centers. T5 uses the crossing of two weighted Gaussian densities between their means. T6 applies Otsu's method with 256 bins. T4–T6 fit scores without identity labels. T7 brings the unknown accept rate and the enrolled miss rate as close as possible.

![Score distribution for enrolled and unknown hands](assets/matching/distribution.svg)

[Threshold trade-off](assets/matching/tradeoff.svg) · [Eight threshold rules](assets/matching/thresholds.svg)

## Matching methods

Each M method uses the T1 calibration rule on its own scores. The feature space has 512 dimensions. Raw score scales differ across methods.

- M0 repeats T1. M1 keeps the highest of three scores, M2 averages the top two, M6 averages all three and M7 weights enrollment features by image sharpness.
- M3 adds half the gap between the best and second scores to the winning score. M4 standardizes the winner against the other candidates. M8 subtracts each hand's average similarity to other hands and twice its standard deviation, penalizing templates that resemble many other hands.
- M5, M9 and M10 train logistic regression, a support vector machine and a random forest to accept or reject the mean-template winner. Inputs include the best two scores, their gap, background statistics, enrollment consistency, query sharpness and the three sample scores.
- M11 uses three-neighbor voting with a highest-score tiebreak. M12 initializes K-means from enrolled templates and maps clusters to hands by one-to-one voting. M13 updates centers only for label-consistent DBSCAN clusters with cosine distance 0.5 and at least two points.

![Comparison of the fourteen matching methods](assets/matching/matchers.svg)

## Complete results

Each count has a denominator of 800. **Correct** and **wrong** count accepted enrolled queries. **Unknown** counts accepted queries from unenrolled people. A wrong hand on the correct person counts as wrong.

| ID | Method | Val. correct | Val. wrong | Val. unknown | Test correct | Test wrong | Test unknown |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T0 | Fixed threshold | 694 | 1 | 16 | 753 | 2 | 17 |
| T1 | FAR calibration | 685 | 0 | 15 | 748 | 2 | 13 |
| T2 | Minimum balanced error | 742 | 4 | 42 | 762 | 3 | 60 |
| T3 | Maximum accuracy | 742 | 4 | 42 | 762 | 3 | 60 |
| T4 | K-means on scores | 653 | 0 | 3 | 734 | 2 | 6 |
| T5 | Gaussian mixture | 693 | 1 | 16 | 753 | 2 | 16 |
| T6 | Otsu | 652 | 0 | 3 | 731 | 2 | 6 |
| T7 | Equalized errors | 748 | 4 | 52 | 765 | 3 | 72 |
| M0 | Mean template | 685 | 0 | 15 | 748 | 2 | 13 |
| M1 | Best of three | 695 | 0 | 15 | 763 | 0 | 12 |
| M2 | Mean of top two | 680 | 0 | 15 | 755 | 0 | 12 |
| M3 | Score and margin | 708 | 0 | 15 | 760 | 3 | 31 |
| M4 | Background z-score | 689 | 1 | 15 | 751 | 2 | 51 |
| M5 | Logistic regression | 658 | 1 | 15 | 736 | 2 | 13 |
| M6 | Mean of scores | 670 | 1 | 15 | 742 | 2 | 14 |
| M7 | Sharpness weights | 687 | 0 | 15 | 754 | 2 | 14 |
| M8 | Per-hand calibration | 716 | 6 | 15 | 763 | 3 | 39 |
| M9 | Support vector machine | 572 | 0 | 15 | 621 | 3 | 42 |
| M10 | Random forest | 605 | 0 | 9 | 688 | 0 | 7 |
| M11 | Three-neighbor vote | 704 | 0 | 15 | 755 | 0 | 34 |
| M12 | K-means centers | 685 | 0 | 15 | 748 | 2 | 13 |
| M13 | DBSCAN centers | 685 | 0 | 15 | 748 | 2 | 13 |

## Gallery size and enrollment device

All rows use the same M1 threshold. Changing gallery size also changes the enrolled queries. The Xiaomi comparison keeps the same query set and replaces only the enrollment photos.

| Gallery | Validation correct | Validation unknown | Test correct | Test unknown |
| --- | ---: | ---: | ---: | ---: |
| 10 hands, Huawei | 200/200 | 3/800 | 190/200 | 6/800 |
| 20 hands, Huawei | 342/400 | 4/800 | 389/400 | 7/800 |
| 40 hands, Huawei | 695/800 | 15/800 | 763/800 | 12/800 |
| 40 hands, Xiaomi | 713/800 | 22/800 | 771/800 | 16/800 |

The Xiaomi validation FAR reached 2.75%, exceeding the 2% target. Test any deployment across the intended devices and gallery sizes.

## Deployment

The [matching report](../artifacts/mobilenetv2_gdc/capture_report.matching.json) binds the method to the visual models. The server saves three features and a normalized mean in one transaction. Historical templates with the same model version remain usable as single vectors. Re-enroll to enable sample-level scores. A manual `identify_threshold` or `--identify-threshold` override selects the mean-template path. Remove the override for M1.

## Reproduction

Install [matching dependencies](../experiments/requirements-matching.txt) in the active application environment. Use the original photo directory, or run `python -m experiments.matching_features --list-missing` and put the listed images directly under the run's `raw/` directory. Add `--xiaomi-enrollment` to get the supplementary list. Pass the same new `--run artifacts/runs/<name>` across commands to isolate a new experiment.

```powershell
python -m experiments.matching_features
python -m experiments.evaluate_matching
python -m experiments.evaluate_matching --include-test --export-m1
python -m experiments.matching_features --xiaomi-enrollment
python -m experiments.evaluate_matching --include-test --xiaomi-enrollment
python -m experiments.plot_matching
```

The first pass prepares features. The next selects on validation and saves `selection.json`. The test pass checks this selection before replay and exports M1 metadata to the run directory. Review fingerprints before deploying the report. The plotter uses per-query validation predictions and accepts `--font`.

[Huawei results](assets/matching/results.csv) · [Xiaomi results](assets/matching/xiaomi-results.csv) · [Validation curve](assets/matching/validation-curve.csv) · [Test curve](assets/matching/test-curve.csv) · [Selection](assets/matching/selection.json) · [Application parity](assets/matching/app-parity.json)

In the tables, `h`, `m` and `both` refer to Huawei, Xiaomi and the combined probe set. `hits`, `wrong`, `missed` and `false_accepts` count correct accepts, wrong enrolled accepts, remaining enrolled attempts including crop failures, and accepted unknown probes. Feature caches, per-photo predictions and personal databases stay local.
