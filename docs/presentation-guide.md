# Presentation guide

## Ten-slide outline

| Slide | Focus | Point to explain |
| ---: | --- | --- |
| 1 | Contactless palmprint recognition | Can a phone photo identify a person and hand, including when the person is absent from the gallery? |
| 2 | Background | Palm lines and texture carry identity information. Pose, lighting and distance change their appearance. |
| 3 | System architecture | Train the detector and encoder offline. Enrollment stores vectors and identification searches them. |
| 4 | Key algorithms | Three predicted reference points align the palm. MobileNetV2-GDC maps the crop to 512 features. |
| 5 | Dataset | MPD 2.0 provides full images with annotations and aligned ROIs. Split by participant, keeping both hands together. |
| 6 | Training strategies | Compare random initialization, ImageNet initialization and further training on fixed-detector crops. |
| 7 | Matching | Explain three stored features, cosine similarity, the best score and a calibrated rejection threshold. |
| 8 | Results | Report encoder validation separately from full-photo matching tests. Distinguish correct identifications, wrong hands and unknown accepts. |
| 9 | Demonstration | Pair a phone, add a profile, take three photos, wait for confirmation and try both an enrolled and an unknown hand. |
| 10 | Conclusions and references | Discuss the difference between offline pair scores and live identification, and the need to test additional devices and participants. |

## Questions to prepare for

**Why three landmarks?** Two finger-gap centers determine alignment and scale. The palm reference resolves the direction of the crop. See the [visual pipeline](architecture.md#visual-pipeline).

**Why pretraining?** With strong augmentation held fixed, official ROI validation DIR at the 2% false accept target rose from 87.50% to 93.00%. Further training on DFG crops yielded 90.00%. The [encoder study](experiment-report.md#encoder-training) also reports pairwise results.

**Can the right hand rank first and still be rejected?** Yes. At the 1% validation operating point the early MobileFaceNet model ranked 400/400 correctly on the official test ROIs but accepted only 314. Ranking picks a candidate. The threshold determines whether to accept it.

**Why three thresholds?** One verifies a pair, one checks whether the three enrollment photos agree, and one rejects unknown queries against the whole gallery. Each operates on a different score distribution.

**How did we choose M1?** M8 won on validation, but produced 39 unknown accepts on test. M1 produced 12 with the same number of correct accepts. The team considered test outcomes when choosing which method to deploy. Explain why that calls for independent validation. See the [full results](matching-study.md#complete-results).

## Demonstration checklist

Use consenting participants and a temporary profile. Confirm the active model and connected scanner. Show the aligned crop and the winning sample in **Diagnostics**. If a query fails, check the crop, candidate order and score before retaking it. The optional plot shows a two-dimensional projection. Scoring uses the original features. Remove the demonstration profile when finished.
