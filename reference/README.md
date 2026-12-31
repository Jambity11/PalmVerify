# Course reference material

The course provides these scripts for understanding annotation, alignment and the original pipeline. Our implementation lives in [src/palmverify](../src/palmverify/) and [experiments](../experiments/). Running or training PalmVerify requires Python. MATLAB is optional for studying the course utilities.

| Reference | Purpose |
| --- | --- |
| [DeepMPV+.py](DeepMPV%2B.py) | Original detection, cropping and feature inference |
| [Annotation tool](MarkingPointAndGenerateDataset%20V2/MarkToolForPalmprintPoint/README.md) | Mark reference points and save MAT annotations |
| [generateROI.m](MarkingPointAndGenerateDataset%20V2/generateROI.m) | Generate the aligned crop from a photo and annotated points |
| [generateAnnoationsLabels.m](MarkingPointAndGenerateDataset%20V2/generateAnnoationsLabels.m) | Generate augmented detector inputs and XML labels. This copy uses a relative VOCdevkit output path. |

See [dataset layout](../docs/data-and-evaluation.md) for the connection between the original photos, labels and official crops.
