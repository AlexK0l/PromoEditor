"""Reproducible foreground for an outdoor campaign, behind the protected photo."""
from __future__ import annotations

from random import Random

from PIL import Image, ImageChops


def ground(sky, height):
    """Make a textured contact plane. Only coarse sky lighting influences it."""
    w, h = sky.size
    size = (w, height)
    colors = sky.crop((0, h-max(1, h//8), w, h)).convert("RGB")
    edge = colors.resize((12, 1), Image.Resampling.BOX).resize(size, Image.Resampling.BILINEAR)
    # Atmospheric perspective and a faint reflection of the directional light.
    ramp = Image.new("L", (1, height))
    ramp.putdata([round(95*(1-y/height)**1.5+25) for y in range(height)])
    base = Image.composite(edge, Image.new("RGB", size, (48, 48, 51)), ramp.resize(size))
    rng = Random(2601)
    # Multiple horizontal spatial frequencies, with detail fading into the distance.
    for scale, vertical, strength in ((1, 1, .065), (4, 2, .055), (22, 3, .06),
                                      (64, 2, .05), (110, 13, .065)):
        fine = (max(1, w//scale), max(1, height//vertical))
        noise = Image.frombytes("L", fine, rng.randbytes(fine[0]*fine[1]))
        detail = noise.resize(size, Image.Resampling.BILINEAR).point(
            lambda v: 128+(v-128)*strength)
        base = ImageChops.add(base, detail.convert("RGB"), offset=-128)
    mist = Image.new("L", (1, height))
    mist.putdata([round(190*(1-y/height)**8+58*(1-y/height)**2) for y in range(height)])
    return Image.composite(edge, base, mist.resize(size))
