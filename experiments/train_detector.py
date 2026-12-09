"""Train and evaluate the ResNet18-FPN double-finger-gap keypoint detector on MPDv2 PalmSet."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random
from tempfile import NamedTemporaryFile
import time

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
import scipy.io as sio
import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader, Dataset

from experiments.prepare_mpd import MANIFEST, ROOT, load_manifest
from palmverify.vision.dfg_detector import (
    DEFAULT_CONF_THRESHOLD,
    DFG_MODEL,
    HEATMAP_SIZE,
    INPUT_SIZE,
    DoubleFingerGapCropper,
    DoubleFingerGapNet,
    canvas_to_tensor,
    decode_heatmaps_local,
    dfg_corners_from_points,
    letterbox_image,
)

RAW_DIR = ROOT / "MPDv2" / "original palms" / "PalmSet" / "PalmSet"
CACHE_DIR = ROOT / "artifacts" / "dfg_cache"
DEFAULT_OUT = ROOT / "artifacts" / DFG_MODEL
DEFAULT_REPORT = ROOT / "artifacts" / "dfg_detector_report.json"
CACHE_EDGE = 384
SEED = 42


def load_mat_targets(mat_path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Return [p5, p6, pc] (3, 2) and exact official ROI corners (4, 2) in original image coords."""
    m = sio.loadmat(mat_path)
    slots = [int(x) - 1 for x in m["slots"].ravel()]
    marks = m["marks"].astype(np.float64) - 0.5
    p5 = 0.5 * (marks[slots[0]] + marks[slots[1]])
    p6 = 0.5 * (marks[slots[2]] + marks[slots[3]])
    vec = p6 - p5
    unit_len = float(np.linalg.norm(vec))
    x_axis = vec / unit_len
    y_axis = np.array([-x_axis[1], x_axis[0]], dtype=np.float64)
    mid = 0.5 * (p5 + p6)
    pc = mid + 1.75 * unit_len * y_axis
    half = 1.25 * unit_len
    corners = np.stack([
        pc - half * x_axis - half * y_axis,
        pc - half * x_axis + half * y_axis,
        pc + half * x_axis + half * y_axis,
        pc + half * x_axis - half * y_axis,
    ])
    return np.stack([p5, p6, pc]), corners


def _cache_one(job: tuple[str, str, str]) -> tuple[str, int, int, int, int]:
    stem, src_s, dst_s = job
    dst = Path(dst_s)
    with Image.open(src_s) as raw:
        w0, h0 = raw.size
        if dst.is_file():
            with Image.open(dst) as cached:
                cw, ch = cached.size
            return stem, w0, h0, cw, ch
        im = ImageOps.exif_transpose(raw).convert("RGB")
        w0, h0 = im.size
        im.thumbnail((CACHE_EDGE, CACHE_EDGE), Image.Resampling.BILINEAR)
        cw, ch = im.size
        im.save(dst, "JPEG", quality=92)
    return stem, w0, h0, cw, ch


def prepare_records(raw_dir: Path, manifest_path: Path, cache_dir: Path) -> dict[str, list[dict]]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    samples = load_manifest(manifest_path)
    raw_paths = {p.stem: p for p in raw_dir.glob("*.jpg")}
    mat_paths = {p.stem: p for p in raw_dir.glob("*.mat")}

    jobs = []
    meta_map = {}
    for s in samples:
        stem = s.filename.rsplit(".", 1)[0][:-4]
        if stem not in raw_paths or stem not in mat_paths:
            continue
        dst = cache_dir / f"{stem}.jpg"
        jobs.append((stem, str(raw_paths[stem]), str(dst)))
        meta_map[stem] = (s, raw_paths[stem], mat_paths[stem], dst)

    t0 = time.perf_counter()
    size_map = {}
    with ProcessPoolExecutor(max_workers=6) as pool:
        for stem, w0, h0, cw, ch in pool.map(_cache_one, jobs, chunksize=32):
            size_map[stem] = (w0, h0, cw, ch)
    print(f"Cached {len(size_map)} resized images in {time.perf_counter() - t0:.1f}s", flush=True)

    splits: dict[str, list[dict]] = {"train": [], "validation": [], "test": []}
    for stem, (s, raw_p, mat_p, cache_p) in sorted(meta_map.items()):
        w0, h0, cw, ch = size_map[stem]
        pts_orig, corners_orig = load_mat_targets(mat_p)
        scale_c = np.array([cw / w0, ch / h0], dtype=np.float64)
        splits[s.split].append({
            "stem": stem,
            "device": s.device,
            "side": s.side,
            "raw_path": raw_p,
            "cache_path": cache_p,
            "orig_size": (w0, h0),
            "cache_size": (cw, ch),
            "pts_orig": pts_orig,
            "corners_orig": corners_orig,
            "pts_cache": pts_orig * scale_c,
        })
    return splits


def make_gaussian_heatmaps(pts_norm: np.ndarray, hm_size: int = HEATMAP_SIZE, sigma: float = 2.0) -> np.ndarray:
    """pts_norm: (3, 2) in [0, 1]. Returns (3, H, W) float32."""
    xs = (np.arange(hm_size, dtype=np.float32) + 0.5) / hm_size
    ys = (np.arange(hm_size, dtype=np.float32) + 0.5) / hm_size
    gx, gy = np.meshgrid(xs, ys)
    sig_n = sigma / hm_size
    inv_2s2 = 1.0 / (2.0 * sig_n * sig_n)
    hms = np.zeros((3, hm_size, hm_size), dtype=np.float32)
    for k in range(3):
        cx, cy = float(pts_norm[k, 0]), float(pts_norm[k, 1])
        if 0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0:
            hms[k] = np.exp(-((gx - cx) ** 2 + (gy - cy) ** 2) * inv_2s2)
    return hms


def make_negative_canvas(rng: Random, source_image: Image.Image) -> Image.Image:
    """Generate a realistic non-palm negative image (background border strip, gradient, or noise)."""
    mode = rng.randrange(4)
    w, h = source_image.size
    if mode == 0:
        # Thin border strip stretched/cropped (background outside hand)
        edge = rng.choice(["top", "bottom", "left", "right"])
        if edge == "top":
            crop = source_image.crop((0, 0, w, max(16, int(h * 0.14))))
        elif edge == "bottom":
            crop = source_image.crop((0, int(h * 0.86), w, h))
        elif edge == "left":
            crop = source_image.crop((0, 0, max(16, int(w * 0.14)), h))
        else:
            crop = source_image.crop((int(w * 0.86), 0, w, h))
        return crop.resize((INPUT_SIZE, INPUT_SIZE), Image.Resampling.BILINEAR)
    if mode == 1:
        # Smooth lighting gradient / blank wall
        c1 = np.array([rng.uniform(0, 255) for _ in range(3)], dtype=np.float32)
        c2 = np.array([rng.uniform(0, 255) for _ in range(3)], dtype=np.float32)
        t = np.linspace(0, 1, INPUT_SIZE, dtype=np.float32)
        if rng.random() < 0.5:
            arr = c1[None, None, :] * (1 - t[:, None, None]) + c2[None, None, :] * t[:, None, None]
            arr = np.broadcast_to(arr, (INPUT_SIZE, INPUT_SIZE, 3)).copy()
        else:
            arr = c1[None, None, :] * (1 - t[None, :, None]) + c2[None, None, :] * t[None, :, None]
            arr = np.broadcast_to(arr, (INPUT_SIZE, INPUT_SIZE, 3)).copy()
        noise = np.random.default_rng(rng.randrange(1 << 30)).normal(0, rng.uniform(1, 12), arr.shape)
        arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
        return Image.fromarray(arr, mode="RGB")
    if mode == 2:
        # Random geometric shapes / high-contrast clutter (non-hand)
        arr = np.full((INPUT_SIZE, INPUT_SIZE, 3), rng.randrange(20, 235), dtype=np.uint8)
        for _ in range(rng.randint(4, 14)):
            x0 = rng.randrange(0, INPUT_SIZE - 8)
            y0 = rng.randrange(0, INPUT_SIZE - 8)
            x1 = min(INPUT_SIZE, x0 + rng.randrange(8, 120))
            y1 = min(INPUT_SIZE, y0 + rng.randrange(8, 120))
            col = [rng.randrange(0, 256) for _ in range(3)]
            arr[y0:y1, x0:x1] = col
        return Image.fromarray(arr, mode="RGB").filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.0, 2.0)))
    # Random colored noise
    arr = np.random.default_rng(rng.randrange(1 << 30)).integers(0, 256, size=(INPUT_SIZE, INPUT_SIZE, 3), dtype=np.uint8)
    return Image.fromarray(arr, mode="RGB")


class DFGDataset(Dataset):
    def __init__(self, records: list[dict], augment: bool, neg_prob: float = 0.14, seed: int = SEED):
        self.records = records
        self.augment = augment
        self.neg_prob = neg_prob if augment else 0.0
        self.seed = seed
        self.epoch = 0

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, index: int):
        rec = self.records[index]
        rng = Random(self.seed + self.epoch * 100_003 + index * 97)
        with Image.open(rec["cache_path"]) as im:
            img = im.convert("RGB")

        if self.augment and rng.random() < self.neg_prob:
            canvas = make_negative_canvas(rng, img)
            return (
                canvas_to_tensor(canvas),
                torch.zeros((3, HEATMAP_SIZE, HEATMAP_SIZE), dtype=torch.float32),
                torch.zeros((3, 2), dtype=torch.float32),
                torch.tensor(0.0, dtype=torch.float32),
            )

        pts = rec["pts_cache"].copy()  # (3, 2) in cache_size coords
        canvas, scale, pad_x, pad_y = letterbox_image(img, INPUT_SIZE)
        pts_c = pts * scale + np.array([pad_x, pad_y], dtype=np.float64)

        if self.augment:
            # 1. Horizontal flip with exact p5 <-> p6 swap (preserves upright palm orientation!)
            if rng.random() < 0.5:
                canvas = ImageOps.mirror(canvas)
                pts_c[:, 0] = INPUT_SIZE - pts_c[:, 0]
                pts_c[[0, 1]] = pts_c[[1, 0]]

            # 2. Full 360° random rotation + random scale (0.65..1.35) + random shift
            angle = rng.uniform(-180.0, 180.0)
            sc = rng.uniform(0.65, 1.35)
            tx = rng.uniform(-0.14, 0.14) * INPUT_SIZE
            ty = rng.uniform(-0.14, 0.14) * INPUT_SIZE
            cx, cy = INPUT_SIZE / 2.0, INPUT_SIZE / 2.0
            rad = math.radians(angle)
            cos_a, sin_a = math.cos(rad), math.sin(rad)

            # Forward map (src -> dst): p_dst = sc * R(a) * (p_src - c) + c + t
            # PIL AFFINE expects inverse map (dst -> src): p_src = (1/sc) * R(-a) * (p_dst - c - t) + c
            inv_s = 1.0 / sc
            a = inv_s * cos_a
            b = inv_s * sin_a
            d = -inv_s * sin_a
            e = inv_s * cos_a
            dx_c = cx + tx
            dy_c = cy + ty
            c_off = cx - a * dx_c - b * dy_c
            f_off = cy - d * dx_c - e * dy_c

            rel = pts_c - np.array([cx, cy])
            new_x = sc * (rel[:, 0] * cos_a - rel[:, 1] * sin_a) + dx_c
            new_y = sc * (rel[:, 0] * sin_a + rel[:, 1] * cos_a) + dy_c
            cand = np.stack([new_x, new_y], axis=-1)

            # Only apply affine if all 3 keypoints remain comfortably inside the 256x256 canvas
            if np.all(cand >= 6.0) and np.all(cand <= INPUT_SIZE - 6.0):
                fill_val = rng.randrange(0, 256)
                canvas = canvas.transform(
                    (INPUT_SIZE, INPUT_SIZE), Image.Transform.AFFINE,
                    (a, b, c_off, d, e, f_off), resample=Image.Resampling.BILINEAR,
                    fillcolor=(fill_val, fill_val, fill_val),
                )
                pts_c = cand

            # 3. Photometric jitter (lighting, white balance, slight defocus)
            canvas = ImageEnhance.Brightness(canvas).enhance(rng.uniform(0.65, 1.35))
            canvas = ImageEnhance.Contrast(canvas).enhance(rng.uniform(0.65, 1.35))
            canvas = ImageEnhance.Color(canvas).enhance(rng.uniform(0.70, 1.30))
            if rng.random() < 0.15:
                canvas = canvas.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.4, 1.4)))

        pts_norm = pts_c / float(INPUT_SIZE)
        hms = make_gaussian_heatmaps(pts_norm, HEATMAP_SIZE, sigma=2.0)
        return (
            canvas_to_tensor(canvas),
            torch.from_numpy(hms),
            torch.from_numpy(pts_norm.astype(np.float32)),
            torch.tensor(1.0, dtype=torch.float32),
        )


def dsnt_coords(logits: torch.Tensor, temp: float = 4.0) -> torch.Tensor:
    """Differentiable global spatial soft-argmax on (B, 3, H, W) -> (B, 3, 2) in [0, 1]."""
    b, k, h, w = logits.shape
    weights = F.softmax((logits * temp).reshape(b, k, -1), dim=-1).reshape(b, k, h, w)
    xs = (torch.arange(w, device=logits.device, dtype=logits.dtype) + 0.5) / w
    ys = (torch.arange(h, device=logits.device, dtype=logits.dtype) + 0.5) / h
    cx = (weights.sum(dim=2) * xs).sum(dim=-1)
    cy = (weights.sum(dim=3) * ys).sum(dim=-1)
    return torch.stack([cx, cy], dim=-1)


def clip_polygon(subject: np.ndarray, clip: np.ndarray) -> np.ndarray:
    def area_signed(poly: np.ndarray) -> float:
        x, y = poly[:, 0], poly[:, 1]
        return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

    if area_signed(clip) < 0:
        clip = clip[::-1]
    output = subject.copy()
    if area_signed(output) < 0:
        output = output[::-1]
    for i in range(len(clip)):
        a, b = clip[i], clip[(i + 1) % len(clip)]
        edge = b - a
        if len(output) == 0:
            break
        inp, new_pts = output, []
        for j in range(len(inp)):
            curr, prev = inp[j], inp[j - 1]
            curr_in = edge[0] * (curr[1] - a[1]) - edge[1] * (curr[0] - a[0]) >= 0
            prev_in = edge[0] * (prev[1] - a[1]) - edge[1] * (prev[0] - a[0]) >= 0
            if curr_in:
                if not prev_in:
                    d1 = curr - prev
                    denom = d1[0] * edge[1] - d1[1] * edge[0]
                    if abs(denom) > 1e-12:
                        t = ((a[0] - prev[0]) * edge[1] - (a[1] - prev[1]) * edge[0]) / denom
                        new_pts.append(prev + t * d1)
                new_pts.append(curr)
            elif prev_in:
                d1 = curr - prev
                denom = d1[0] * edge[1] - d1[1] * edge[0]
                if abs(denom) > 1e-12:
                    t = ((a[0] - prev[0]) * edge[1] - (a[1] - prev[1]) * edge[0]) / denom
                    new_pts.append(prev + t * d1)
        output = np.array(new_pts, dtype=np.float64) if new_pts else np.empty((0, 2))
    return output


def quad_iou(q1: np.ndarray, q2: np.ndarray) -> float:
    def area(poly: np.ndarray) -> float:
        if len(poly) < 3:
            return 0.0
        x, y = poly[:, 0], poly[:, 1]
        return 0.5 * abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))
    inter = area(clip_polygon(q1, q2))
    union = area(q1) + area(q2) - inter
    return inter / union if union > 1e-9 else 0.0


@torch.inference_mode()
def evaluate_cached(
    model: DoubleFingerGapNet, records: list[dict], device: torch.device,
    conf_threshold: float = DEFAULT_CONF_THRESHOLD, batch_size: int = 64,
) -> dict:
    model.eval()
    tensors, metas = [], []
    for rec in records:
        with Image.open(rec["cache_path"]) as im:
            canvas, scale, pad_x, pad_y = letterbox_image(im.convert("RGB"), INPUT_SIZE)
        tensors.append(canvas_to_tensor(canvas))
        cw, ch = rec["cache_size"]
        w0, h0 = rec["orig_size"]
        metas.append((scale, pad_x, pad_y, w0 / cw, h0 / ch, rec))

    ious = []
    fails = 0
    min_confs = []
    for start in range(0, len(tensors), batch_size):
        batch = torch.stack(tensors[start:start + batch_size]).to(device)
        logits = model(batch)
        coords_b, confs_b = decode_heatmaps_local(logits)
        for j in range(len(coords_b)):
            scale, pad_x, pad_y, sx, sy, rec = metas[start + j]
            pts_c = (coords_b[j] * float(INPUT_SIZE) - np.array([pad_x, pad_y])) / scale
            pts_orig = pts_c * np.array([sx, sy])
            min_confs.append(float(np.min(confs_b[j])))
            try:
                corners = dfg_corners_from_points(
                    pts_orig[0], pts_orig[1], pts_orig[2], confs_b[j], rec["orig_size"],
                    conf_threshold=conf_threshold,
                )
                ious.append(quad_iou(corners, rec["corners_orig"]))
            except ValueError:
                fails += 1

    # Negative rejection test on 120 synthetic non-hand images
    rng = Random(SEED + 999)
    neg_tensors = []
    for i in range(120):
        rec = records[i % len(records)]
        with Image.open(rec["cache_path"]) as im:
            neg_canvas = make_negative_canvas(rng, im.convert("RGB"))
        neg_tensors.append(canvas_to_tensor(neg_canvas))
    neg_rejected = 0
    neg_max_confs = []
    for start in range(0, len(neg_tensors), batch_size):
        batch = torch.stack(neg_tensors[start:start + batch_size]).to(device)
        coords_b, confs_b = decode_heatmaps_local(model(batch))
        for j in range(len(coords_b)):
            neg_max_confs.append(float(np.min(confs_b[j])))
            pts_orig = coords_b[j] * 1000.0
            try:
                dfg_corners_from_points(
                    pts_orig[0], pts_orig[1], pts_orig[2], confs_b[j], (1000, 1000),
                    conf_threshold=conf_threshold,
                )
            except ValueError:
                neg_rejected += 1

    return {
        "total": len(records),
        "failures": fails,
        "failure_rate": fails / len(records),
        "iou_mean": float(np.mean(ious)) if ious else 0.0,
        "iou_median": float(np.median(ious)) if ious else 0.0,
        "iou_p10": float(np.percentile(ious, 10)) if ious else 0.0,
        "iou_min": float(np.min(ious)) if ious else 0.0,
        "pos_min_conf_p05": float(np.percentile(min_confs, 5)),
        "neg_rejection_rate": neg_rejected / len(neg_tensors),
        "neg_min_conf_p95": float(np.percentile(neg_max_confs, 95)),
    }


def evaluate_fullres_originals(model_path: Path, records: list[dict], device: str) -> dict:
    """Evaluate actual production DoubleFingerGapCropper directly on full-resolution original JPGs."""
    cropper = DoubleFingerGapCropper(model_path, device=device)
    ious = []
    fails = 0
    failed_stems = []
    for rec in records:
        with Image.open(rec["raw_path"]) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
        try:
            _, _, corners = cropper.crop_details(im)
            ious.append(quad_iou(corners, rec["corners_orig"]))
        except ValueError:
            fails += 1
            failed_stems.append(rec["stem"])
    return {
        "total": len(records),
        "failures": fails,
        "failure_rate": fails / len(records) if records else 0.0,
        "iou_mean": float(np.mean(ious)) if ious else 0.0,
        "iou_median": float(np.median(ious)) if ious else 0.0,
        "iou_p10": float(np.percentile(ious, 10)) if ious else 0.0,
        "iou_min": float(np.min(ious)) if ious else 0.0,
        "below_080": int(sum(x < 0.80 for x in ious)),
        "below_070": int(sum(x < 0.70 for x in ious)),
        "failed_stems": failed_stems[:20],
    }


def save_checkpoint(data: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        torch.save(data, tmp)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=CACHE_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    parser.add_argument("--epochs", type=int, default=45)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-3)
    args = parser.parse_args()

    device = torch.device("cuda" if args.device == "cuda" and torch.cuda.is_available() else "cpu")
    torch.manual_seed(SEED)
    np.random.seed(SEED)

    splits = prepare_records(args.raw_dir, args.manifest, args.cache_dir)
    print(
        f"Split counts: train={len(splits['train'])}, "
        f"val={len(splits['validation'])}, test={len(splits['test'])}",
        flush=True,
    )

    model = DoubleFingerGapNet(fpn_channels=128)
    loaded_imagenet = model.load_imagenet_backbone()
    print(f"Device={device}, ImageNet pretrained ResNet18 loaded={loaded_imagenet}", flush=True)
    model.to(device)

    train_ds = DFGDataset(splits["train"], augment=True, neg_prob=0.14, seed=SEED)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs, eta_min=1e-5)
    pos_weight = torch.tensor([15.0], device=device)

    best_score = -1.0
    best_epoch = 0
    best_val: dict = {}
    manifest_hash = sha256(args.manifest.read_bytes()).hexdigest()

    for epoch in range(1, args.epochs + 1):
        t0 = time.perf_counter()
        train_ds.epoch = epoch
        loader = DataLoader(
            train_ds, batch_size=args.batch_size, shuffle=True,
            num_workers=0, pin_memory=device.type == "cuda",
        )
        model.train()
        running_loss = 0.0
        n_seen = 0
        for imgs, hms, pts_gt, is_pos in loader:
            imgs = imgs.to(device, non_blocking=True)
            hms = hms.to(device, non_blocking=True)
            pts_gt = pts_gt.to(device, non_blocking=True)
            is_pos = is_pos.to(device, non_blocking=True)

            optimizer.zero_grad(set_to_none=True)
            logits = model(imgs)
            hm_loss = F.binary_cross_entropy_with_logits(logits, hms, pos_weight=pos_weight)

            pos_mask = is_pos > 0.5
            if pos_mask.any():
                pred_pts = dsnt_coords(logits[pos_mask])
                coord_loss = F.smooth_l1_loss(pred_pts, pts_gt[pos_mask], beta=0.02)
            else:
                coord_loss = torch.tensor(0.0, device=device)

            loss = hm_loss + 10.0 * coord_loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            optimizer.step()
            running_loss += float(loss.item()) * len(imgs)
            n_seen += len(imgs)
        scheduler.step()

        val = evaluate_cached(model, splits["validation"], device, conf_threshold=DEFAULT_CONF_THRESHOLD)
        score = (1.0 - val["failure_rate"]) * val["iou_mean"] - max(0.0, 0.98 - val["neg_rejection_rate"])
        dt = time.perf_counter() - t0
        if epoch == 1 or epoch % 5 == 0 or score > best_score:
            marker = " *" if score > best_score else ""
            print(
                f"epoch {epoch:02d}/{args.epochs} ({dt:.1f}s) loss={running_loss/n_seen:.4f} | "
                f"val fail={val['failure_rate']:.2%} ({val['failures']}/{val['total']}) "
                f"IoU={val['iou_mean']:.4f} (med={val['iou_median']:.4f}, min={val['iou_min']:.4f}) "
                f"neg_rej={val['neg_rejection_rate']:.2%}{marker}",
                flush=True,
            )
        if score > best_score:
            best_score = score
            best_epoch = epoch
            best_val = val
            save_checkpoint({
                "model": {k: v.cpu() for k, v in model.state_dict().items()},
                "fpn_channels": 128,
                "input_size": INPUT_SIZE,
                "heatmap_size": HEATMAP_SIZE,
                "conf_threshold": DEFAULT_CONF_THRESHOLD,
                "epoch": epoch,
                "manifest_sha256": manifest_hash,
                "validation_cached": val,
            }, args.output)

    print(f"\nBest epoch={best_epoch}, running full-resolution original evaluation...", flush=True)
    val_h = [r for r in splits["validation"] if r["device"] == "h"]
    test_h = [r for r in splits["test"] if r["device"] == "h"]
    report = {
        "model": str(args.output),
        "best_epoch": best_epoch,
        "conf_threshold": DEFAULT_CONF_THRESHOLD,
        "manifest_sha256": manifest_hash,
        "validation_cached": best_val,
        "validation_fullres_huawei": evaluate_fullres_originals(args.output, val_h, args.device),
        "validation_fullres_all": evaluate_fullres_originals(args.output, splits["validation"], args.device),
        "test_fullres_huawei": evaluate_fullres_originals(args.output, test_h, args.device),
        "test_fullres_all": evaluate_fullres_originals(args.output, splits["test"], args.device),
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
