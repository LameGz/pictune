"""Paired sRGB classifier and signed basis fusion adapted from Hui Zeng et al.
https://github.com/HuiZeng/Image-Adaptive-3DLUT (Apache License 2.0).
Full upstream license: assets/Image-Adaptive-3DLUT-LICENSE.txt.
Changes: inference only, lazy CPU loading, standard red-fastest LUT output.
"""
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .color import CubeLUT

MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "adaptive_3dlut"


def classifier(nn):
    def block(in_channels, out_channels, normalize=True):
        layers = [nn.Conv2d(in_channels, out_channels, 3, stride=2, padding=1),
                  nn.LeakyReLU(.2)]
        if normalize:
            layers.append(nn.InstanceNorm2d(out_channels, affine=True))
        return layers

    class Classifier(nn.Module):
        def __init__(self):
            super().__init__()
            self.model = nn.Sequential(
                nn.Upsample(size=(256, 256), mode="bilinear", align_corners=False),
                *block(3, 16), *block(16, 32), *block(32, 64), *block(64, 128),
                *block(128, 128, False), nn.Dropout(.5), nn.Conv2d(128, 3, 8),
            )

        def forward(self, image):
            return self.model(image)

    return Classifier()


@lru_cache(maxsize=1)
def _weights(directory):
    import torch
    torch.set_num_threads(min(4, torch.get_num_threads()))
    network = classifier(torch.nn)
    network.load_state_dict(torch.load(directory / "classifier.pth", map_location="cpu", weights_only=True))
    bases = torch.load(directory / "LUTs.pth", map_location="cpu", weights_only=True)
    return network.eval(), torch.stack([bases[str(i)]["LUT"] for i in range(3)])


def predict(srgb, directory=None):
    directory = MODEL_DIR if directory is None else Path(directory)
    if not all((directory / name).is_file() for name in ("classifier.pth", "LUTs.pth")):
        return None
    try:
        import torch
        network, bases = _weights(directory)
    except (ImportError, OSError):
        return None
    thumbnail = cv2.resize(srgb, (256, 256), interpolation=cv2.INTER_LINEAR)
    image = torch.from_numpy(np.ascontiguousarray(thumbnail.transpose(2, 0, 1)))[None]
    with torch.inference_mode():
        coefficients = network(image).reshape(3, 1, 1, 1, 1)
        fused = (bases * coefficients).sum(dim=0).permute(1, 2, 3, 0)
    return CubeLUT.from_table(fused.numpy())
