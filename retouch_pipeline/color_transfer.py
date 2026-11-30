"""Gaussian optimal transport in OKLab. SPDX-License-Identifier: MIT."""
from dataclasses import dataclass

import numpy as np

from .color import from_oklab, to_oklab


@dataclass(frozen=True)
class Distribution:
    mean: np.ndarray
    covariance: np.ndarray


def measure(linear):
    # Sampling stride limits covariance work on large reference photographs.
    stride = max(1, int(np.ceil(max(linear.shape[:2])/512)))
    lab = to_oklab(linear[::stride, ::stride]).reshape(-1, 3).astype(np.float64)
    mean = lab.mean(axis=0)
    centered = lab - mean
    return Distribution(mean, centered.T @ centered / max(1, len(lab)-1) + np.eye(3)*1e-5)


def symmetric_power(matrix, power):
    values, vectors = np.linalg.eigh((matrix + matrix.T)*.5)
    return (vectors * np.maximum(values, 1e-12)**power) @ vectors.T


def transport(source, target):
    root = symmetric_power(source.covariance, .5)
    inverse = symmetric_power(source.covariance, -.5)
    mapping = inverse @ symmetric_power(root @ target.covariance @ root, .5) @ inverse
    return mapping.astype(np.float32), (target.mean-source.mean @ mapping).astype(np.float32)


def match(linear, mapping, strength, skin=None):
    if strength == 0:
        return linear
    lab = to_oklab(linear)
    matrix, offset = mapping
    delta = (lab @ matrix + offset - lab)*(strength/100)
    if skin is not None:
        # A sealed skin pixel retains its chromaticity and most of its lightness.
        delta[..., 1:] *= (1-skin)[..., None]
        delta[..., 0] *= 1-.85*skin
    return np.clip(from_oklab(lab+delta), 0, 1)
