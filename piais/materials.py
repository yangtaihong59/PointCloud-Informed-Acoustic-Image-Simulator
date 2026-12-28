"""Optional step: scale image brightness by the acoustic reflectivity of labelled materials."""

import numpy as np


def apply_materials(image, labels, densities, water=1025.0):
    """Multiply each pixel by 0.8 + R, with R = ((rho - water) / (rho + water))^2.

    labels: H x W integers. densities: {label: density in kg/m^3}; other labels get R = 0.
    R is the normal-incidence reflection coefficient if sound speed were the same in both media.
    """
    if labels.shape != image.shape[:2]:
        raise ValueError(f"labels are {labels.shape} but image is {image.shape[:2]}")
    gain = np.full(labels.shape, 0.8)
    for label, rho in densities.items():
        gain[labels == int(label)] += ((rho - water) / (rho + water)) ** 2
    return np.clip(image * gain[..., None], 0, 255).astype(np.uint8)
