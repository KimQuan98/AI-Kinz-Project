"""Real photographs (scikit-image's bundled samples) and controlled
degradations used by the Image Studio tests."""
import cv2
import numpy as np


def photo(name: str) -> np.ndarray:
    from skimage import data
    im = getattr(data, name)()
    if im.ndim == 2:
        im = np.dstack([im] * 3)
    return np.ascontiguousarray(im[..., :3])


def ev(im, stops):
    lin = (im / 255.0) ** 2.2 * 2 ** stops
    return (np.clip(lin, 0, 1) ** (1 / 2.2) * 255).round().astype(np.uint8)


def cast(im, gains):
    return np.clip(im.astype(np.float64) * gains, 0, 255).round().astype(np.uint8)


def flat(im, k=0.45):
    return np.clip(128 + (im.astype(np.float64) - 128) * k, 0, 255).astype(np.uint8)


def blur(im, sigma):
    return cv2.GaussianBlur(im, (0, 0), sigma)


def noise(im, sigma, seed=0):
    rng = np.random.default_rng(seed)
    return np.clip(im + rng.normal(0, sigma, im.shape), 0, 255).astype(np.uint8)


def mute(im, k=0.35):
    hsv = cv2.cvtColor(im, cv2.COLOR_RGB2HSV).astype(np.float64)
    hsv[..., 1] *= k
    return cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB)


BLUE = (0.82, 1.0, 1.25)
WARM = (1.15, 1.0, 0.78)
GREEN = (0.88, 1.1, 0.88)

DEGRADATIONS = {
    "blue_cast": lambda im: cast(im, BLUE),
    "warm_cast": lambda im: cast(im, WARM),
    "green_cast": lambda im: cast(im, GREEN),
    "under": lambda im: ev(im, -1.5),
    "over": lambda im: ev(im, 1.2),
    "flat": flat,
    "blur": lambda im: blur(im, 3),
    "soft": lambda im: blur(im, 1.5),
    "noise": lambda im: noise(im, 12),
    "muted": mute,
}


def save(arr, path, **kw):
    from PIL import Image
    Image.fromarray(arr).save(path, **kw)
    return path
