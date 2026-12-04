#!/usr/bin/env python3
"""Remove the green key fringe left in a glowing halo: pixels clearly greener than red and blue become transparent, edge pixels are despilled.

    python docs/mahabharata-day1/fix_halo.py <library>/vasu/stand.png <library>/vasu/kneel.png
"""
import sys

import numpy as np
from PIL import Image

for name in sys.argv[1:]:
    rgba = np.asarray(Image.open(name).convert("RGBA")).astype(np.int32)
    red, green, blue, alpha = (rgba[..., i] for i in range(4))
    greenish = green - np.maximum(red, blue)
    rgba[..., 3] = np.where(greenish > 28, 0, alpha)
    rgba[..., 1] = np.where(greenish > 0, np.minimum(green, np.maximum(red, blue) + 6), green)
    Image.fromarray(rgba.clip(0, 255).astype(np.uint8), "RGBA").save(name)
    print(name, int((greenish > 28).sum()), "pixels cleared")
