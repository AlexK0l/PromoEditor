"""Immutable photographic sources and an optional, explicitly approved decal."""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageOps

from .image_analysis import rendering_copy, validate_image_dimensions


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def png(image):
    out = io.BytesIO()
    image.save(out, format="PNG", compress_level=3)
    return out.getvalue()


def decode(raw):
    with Image.open(io.BytesIO(raw)) as im:
        validate_image_dimensions(*im.size)
        if getattr(im, "is_animated", False):
            raise ValueError("Для защищённой сборки нужен статичный снимок.")
        if im.width * im.height > 12_000_000:
            normalized = rendering_copy(raw)
        else:
            normalized = ImageOps.exif_transpose(im).convert("RGBA")
    if not normalized.getbbox():
        raise ValueError("Выбран полностью прозрачный файл.")
    return normalized


def parse_placement(value):
    if not value:
        return None
    if not isinstance(value, str) or len(value) > 1024:
        raise ValueError("Неверная разметка логотипа.")
    data = json.loads(value)
    if not isinstance(data, dict) or set(data) - {"points", "cover", "preview"}:
        raise ValueError("Выберите четыре угла области логотипа.")
    pts = data.get("points")
    if not isinstance(pts, list) or len(pts) != 4 or any(
        not isinstance(p, list) or len(p) != 2 or any(
            type(n) not in (int, float) or not 0 <= n <= 1 for n in p)
        for p in pts
    ):
        raise ValueError("Выберите четыре точки внутри фото.")
    for i, (x, y) in enumerate(pts):
        u, v = pts[(i+1) % 4]
        a, b = pts[(i+2) % 4]
        if (u-x)*(b-y) - (v-y)*(a-x) < .00004:
            raise ValueError("Отметьте выпуклую область по часовой стрелке, начиная слева вверху.")
    cover = data.get("cover")
    if cover is not None and (not isinstance(cover, str) or not re.fullmatch("#[0-9a-fA-F]{6}", cover)):
        raise ValueError("Укажите цвет подложки в формате #RRGGBB.")
    return {"points": pts, "cover": cover, "preview": data.get("preview")}


def _perspective(points, w, h):
    """Solve inverse homography from destination pixels to the flat sticker."""
    rows = []
    for (x, y), (u, v) in zip(points, ((0, 0), (w, 0), (w, h), (0, h))):
        rows.extend(([x, y, 1, 0, 0, 0, -x*u, -y*u, u],
                     [0, 0, 0, x, y, 1, -x*v, -y*v, v]))
    for i in range(8):
        pivot = max(range(i, 8), key=lambda k: abs(rows[k][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        scale = rows[i][i]
        if abs(scale) < 1e-10:
            raise ValueError("Углы наклейки расположены слишком близко.")
        rows[i] = [v / scale for v in rows[i]]
        for j in range(8):
            if i != j:
                rows[j] = [v - rows[j][i]*k for v, k in zip(rows[j], rows[i])]
    return tuple(row[-1] for row in rows)


def _sticker(photo, logo, placement):
    points = [(x*photo.width, y*photo.height) for x, y in placement["points"]]
    left, top = [math.floor(min(axis)) for axis in zip(*points)]
    right, bottom = [math.ceil(max(axis)) for axis in zip(*points)]
    corners = [(x-left, y-top) for x, y in points]
    size = (right-left, bottom-top)
    if min(size) < 8 or size[0]*size[1] > 4_000_000:
        raise ValueError("Уточните область наклейки на борту.")
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).polygon(corners, fill=255)
    alpha = photo.crop((left, top, right, bottom)).getchannel("A")
    if ImageChops.subtract(mask, alpha).getextrema()[1] > 8:
        raise ValueError("Область выходит за контур товара. Отметьте углы на сплошной части борта.")
    edges = [math.dist(corners[i-1], corners[i]) for i in range(4)]
    w, h = round((edges[1]+edges[3])/2), round((edges[0]+edges[2])/2)
    if min(w, h) < 8 or w*h > 8_000_000:
        raise ValueError("Выберите более ровную область для наклейки.")
    plane = Image.new("RGBA", (w, h), placement["cover"] or (0, 0, 0, 0))
    mark = ImageOps.contain(logo, plane.size, Image.Resampling.LANCZOS)
    plane.alpha_composite(mark, ((w-mark.width)//2, (h-mark.height)//2))
    layer = plane.transform(size, Image.Transform.PERSPECTIVE,
                            _perspective(corners, w, h), Image.Resampling.BICUBIC)
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
    if not layer.getbbox():
        raise ValueError("На наклейке не видно логотипа.")
    return (left, top), layer


@dataclass
class Sources:
    photo: Image.Image
    logo: Image.Image | None
    decal: tuple | None
    audit: dict

    def composite(self):
        image = self.photo.copy()
        if self.decal:
            xy, layer = self.decal
            image.alpha_composite(layer, xy)
        return image


def prepare(photo_raw, logo_raw, placement_json="", *, preview=False):
    placement = parse_placement(placement_json)
    photo = decode(photo_raw)
    logo = decode(logo_raw) if logo_raw else None
    audit = {"photo_sha256": digest(photo_raw), "photo_layer_size": list(photo.size),
             "logo_layer_size": list(logo.size) if logo else None,
             "logo_sha256": digest(logo_raw) if logo_raw else None,
             "placement": None}
    decal = None
    if placement:
        if logo is None:
            raise ValueError("Для наклейки нужен исходный файл логотипа.")
        token = placement.pop("preview")
        audit["placement"] = placement
        decal = _sticker(photo, logo, placement)
        audit["decal_sha256"] = digest(png(decal[1]))
        audit["preview"] = digest(json.dumps(audit, sort_keys=True).encode())
        if not preview and token != audit["preview"]:
            raise ValueError("Разметка или файлы изменились. Подтвердите новый предпросмотр.")
    return Sources(photo, logo, decal, audit)
