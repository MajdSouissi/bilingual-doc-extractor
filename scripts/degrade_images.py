from __future__ import annotations

import random
from pathlib import Path

import cv2
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
CLEAN_DIR = ROOT_DIR / "data" / "clean"
DEGRADED_DIR = ROOT_DIR / "data" / "degraded"


def _rotate_slight(image: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image slightly (-3 to +3 deg) while keeping document corners intact."""
    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_deg, 0.97)
    return cv2.warpAffine(
        image,
        matrix,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(236, 234, 229),
    )


def _apply_shadow_gradient(image: np.ndarray, rng: random.Random, np_rng: np.random.Generator) -> np.ndarray:
    """Simulate uneven desk lighting or smartphone shadow across the invoice."""
    h, w = image.shape[:2]
    y_grid, x_grid = np.mgrid[0:h, 0:w].astype(np.float32)
    x_norm = x_grid / max(w - 1, 1)
    y_norm = y_grid / max(h - 1, 1)

    angle = rng.uniform(0, 2 * np.pi)
    directional = np.cos(angle) * (x_norm - 0.5) + np.sin(angle) * (y_norm - 0.5)
    strength = rng.uniform(0.14, 0.28)
    lighting = 1.0 - strength * (directional + 0.5)

    # Optional soft localized shadow blob
    if rng.random() < 0.7:
        cx, cy = rng.uniform(0.15, 0.85), rng.uniform(0.15, 0.85)
        sigma = rng.uniform(0.25, 0.45)
        dist2 = ((x_norm - cx) ** 2 + (y_norm - cy) ** 2) / (2 * sigma**2)
        blob = 1.0 - rng.uniform(0.12, 0.24) * np.exp(-dist2)
        lighting = lighting * blob

    # Subtle warm/cool white-balance shift
    channel_tint = np_rng.uniform(0.95, 1.04, size=(1, 1, 3)).astype(np.float32)
    out = image.astype(np.float32) * lighting[:, :, None] * channel_tint
    return np.clip(out, 0, 255).astype(np.uint8)


def _apply_blur_and_noise(image: np.ndarray, rng: random.Random, np_rng: np.random.Generator) -> np.ndarray:
    """Apply mild focus softness and subtle camera sensor noise."""
    out = image
    if rng.random() < 0.85:
        ksize = rng.choice([3, 3, 5])
        sigma = rng.uniform(0.45, 0.95)
        out = cv2.GaussianBlur(out, (ksize, ksize), sigmaX=sigma)

    noise_sigma = rng.uniform(3.0, 8.0)
    noise = np_rng.normal(0.0, noise_sigma, size=out.shape).astype(np.float32)
    return np.clip(out.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def _apply_jpeg_artifacts(image: np.ndarray, quality: int) -> np.ndarray:
    """Round-trip through JPEG encoding to introduce realistic compression artifacts."""
    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("Failed to encode temporary JPEG buffer")
    decoded = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if decoded is None:
        raise RuntimeError("Failed to decode temporary JPEG buffer")
    return decoded


def degrade_image(image: np.ndarray, rng: random.Random, np_rng: np.random.Generator) -> np.ndarray:
    """Apply a randomized smartphone-photo degradation pipeline while preserving readability."""
    angle = rng.uniform(-3.0, 3.0)
    if abs(angle) < 0.4:
        angle = 1.2 if angle >= 0 else -1.2

    degraded = _rotate_slight(image, angle)
    degraded = _apply_shadow_gradient(degraded, rng, np_rng)
    degraded = _apply_blur_and_noise(degraded, rng, np_rng)
    jpeg_quality = rng.randint(48, 72)
    return _apply_jpeg_artifacts(degraded, jpeg_quality)


def main(seed: int = 42) -> None:
    if not CLEAN_DIR.exists():
        raise FileNotFoundError(f"Clean image directory not found: {CLEAN_DIR}")

    DEGRADED_DIR.mkdir(parents=True, exist_ok=True)
    png_files = sorted(CLEAN_DIR.glob("*.png"))
    if not png_files:
        raise RuntimeError(f"No PNG images found in {CLEAN_DIR}")

    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)

    for idx, src_path in enumerate(png_files):
        img = cv2.imread(str(src_path), cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"Could not read image: {src_path}")

        degraded = degrade_image(img, rng, np_rng)
        dst_path = DEGRADED_DIR / src_path.name
        if not cv2.imwrite(str(dst_path), degraded):
            raise RuntimeError(f"Could not write degraded image: {dst_path}")
        print(f"[{idx + 1}/{len(png_files)}] Degraded {src_path.name} -> {dst_path.relative_to(ROOT_DIR)}")


if __name__ == "__main__":
    main()
