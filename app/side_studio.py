"""Neutral studio cyclorama and contact shadows derived from the product silhouette."""
from __future__ import annotations

from PIL import Image, ImageChops, ImageDraw, ImageFilter


def backdrop(size):
    # A continuous sweep avoids introducing a horizon across the product.
    ramp = Image.new("RGB", (1, 256))
    stops = [(0, (205, 214, 223)), (142, (239, 244, 249)),
             (182, (235, 238, 241)), (255, (201, 203, 206))]
    for (a, start), (b, end) in zip(stops, stops[1:]):
        for y in range(a, b+1):
            ramp.putpixel((0, y), tuple(round(l+(r-l)*(y-a)/(b-a)) for l, r in zip(start, end)))
    return ramp.resize(size, Image.Resampling.BILINEAR)


def _ground_edges(alpha):
    """Trace shallow lower edges of feet and tyres, ignoring the upper silhouette."""
    left, top, right, bottom = alpha.getbbox()
    height = bottom-top
    floor = bottom-round(height*.202)
    pixels = alpha.load()
    edges, span = [], []
    for x in range(left, right):
        y = next((y for y in range(bottom-1, floor-1, -1) if pixels[x, y] > 170), None)
        if span and (y is None or abs(y-span[-1][1]) > max(2, height*.006)):
            edges.append(span)
            span = []
        if y is not None:
            span.append((x, y))
    if span:
        edges.append(span)
    for edge in edges:
        if len(edge) < max(3, height*.026):
            continue
        # The lower envelope may contain a full wheel train. Split it at
        # upward gaps and draw only the short nearly horizontal contact runs.
        step = max(2, round(height*.008))
        run = []
        for i, (x, y) in enumerate(edge):
            a = edge[max(0, i-step)][1]
            b = edge[min(i+step, len(edge)-1)][1]
            if abs(a-b) <= max(1, step*.6) and y >= max(a, b)-1:
                run.append((x, y))
            else:
                if len(run) >= step*2:
                    yield run
                run = []
        if len(run) >= step*2:
            yield run


def ground_shadow(photo, size):
    """Shadow only under transparent cut-outs. Never stamp a silhouette on a wall."""
    alpha = photo.getchannel("A")
    if alpha.getextrema()[0] != 0:
        return None
    alpha = alpha.resize(size, Image.Resampling.BILINEAR)
    alpha = alpha.point(lambda a: 255 if a > 130 else 0)
    if not alpha.getbbox():
        return None
    _, top, _, bottom = alpha.getbbox()
    height = bottom-top
    runs = list(_ground_edges(alpha))
    if not runs:
        return None
    # Envelope follows perspective, even if the front of the vehicle is on the right.
    pad = round(height*.16)
    canvas = (size[0]+2*pad, size[1]+2*pad)
    mask = Image.new("L", canvas)
    for radius, strength, spread in ((.052, 121, .14), (.019, 104, .026), (.005, 184, .002)):
        band = Image.new("L", canvas)
        draw = ImageDraw.Draw(band)
        for run in runs:
            x0, y0 = run[0]
            x1, y1 = run[-1]
            expand = min(height*spread, (x1-x0)*3)
            if spread > .1:
                extent = max(expand, height*.105)
                draw.ellipse((pad+x0-extent, pad+y0-height*.103, pad+x1+extent,
                              pad+y0+height*.035), fill=strength)
            else:
                draw.line((pad+x0-expand, pad+y0, pad+x1+expand, pad+y1),
                          fill=strength, width=max(2, round(height*radius*2.35)))
        mask = ImageChops.screen(mask, band.filter(ImageFilter.GaussianBlur(max(.7, height*radius))))
    shadow = Image.new("RGBA", canvas, (18, 22, 27, 0))
    shadow.putalpha(mask)
    return shadow, pad


def studio_view(composite):
    """A small proof in source coordinates for the local workflow."""
    composite.thumbnail((1440, 1080), Image.Resampling.LANCZOS)
    view = backdrop(composite.size).convert("RGBA")
    shadow = ground_shadow(composite, composite.size)
    if shadow:
        layer, pad = shadow
        view.alpha_composite(layer, (-pad, -pad))
    view.alpha_composite(composite)
    return view
