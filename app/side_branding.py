"""Panel coordinates for variant A. The uploaded photo is never resampled in place."""
from __future__ import annotations

import io
import math
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter

# A condensed, slanted marking. Only these paths (never uploaded SVG) enter Cairo.
_DIGITS = (
    "M27 0C9 0 0 10 0 28V74Q0 102 27 102C45 102 54 92 54 74V28Q54 0 27 0Z"
    "M27 17Q34 17 34 26V76Q34 85 27 85Q20 85 20 76V26Q20 17 27 17Z",
    "M9 15Q22 12 27 1H43V101H22V28L9 32Z",
    "M1 34V26Q1 0 27 0Q53 0 53 24Q53 42 39 57L21 84H53V101H1V84L24 51"
    "Q34 37 34 26Q34 17 27 17Q20 17 20 27V34Z",
    "M1 32V24Q1 0 27 0Q53 0 53 23V32Q53 44 43 50Q54 54 54 67V78"
    "Q54 102 27 102Q0 102 0 79V69H20V78Q20 86 27 86Q34 86 34 76V66"
    "Q34 58 26 58H20V42H26Q34 42 34 34V25Q34 17 27 17Q20 17 20 25V32Z",
    "M24 1H48V64H55V81H48V101H29V81H0V64ZM29 30L16 64H29Z",
    "M5 1H52L51 18H21L19 36Q24 31 34 31C49 31 54 40 54 54V76"
    "C54 94 45 102 26 102S0 94 0 77V68H19V78C19 84 21 86 26 86S34 83 34 77"
    "V55C34 49 32 47 27 47Q20 47 19 56H1Z",
    "M53 30H34V25Q34 17 27 17Q20 17 20 27V43Q25 37 35 37Q54 37 54 61"
    "V76Q54 102 27 102Q0 102 0 76V28Q0 0 27 0Q53 0 53 24Z"
    "M20 61V77Q20 86 27 86Q34 86 34 77V61Q34 53 27 53Q20 53 20 61Z",
    "M1 1H54V17L30 101H9L34 18H1Z",
    "M1 25Q1 0 27 0Q53 0 53 25V32Q53 43 44 49Q54 55 54 68V77"
    "Q54 102 27 102Q0 102 0 77V68Q0 55 10 49Q1 43 1 32Z"
    "M20 25V33Q20 41 27 41Q34 41 34 33V25Q34 16 27 16Q20 16 20 25Z"
    "M20 66V77Q20 86 27 86Q34 86 34 77V66Q34 58 27 58Q20 58 20 66Z",
    "M1 72H20V77Q20 85 27 85Q34 85 34 75V59Q29 65 19 65Q0 65 0 41"
    "V26Q0 0 27 0Q54 0 54 26V74Q54 102 27 102Q1 102 1 78Z"
    "M34 41V25Q34 16 27 16Q20 16 20 25V41Q20 49 27 49Q34 49 34 41Z",
)


def number_image(number):
    import cairosvg
    width = 103 + 60 * len(number)
    paths = "".join(f'<path transform="translate({96+60*i} 0)" d="{_DIGITS[int(d)]}"/>'
                    for i, d in enumerate(number))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width*5}" height="695" '
           f'viewBox="0 0 {width} 139"><g fill="#FCFCFB" stroke="#262524" '
           f'stroke-linejoin="round" stroke-width="2.4" fill-rule="evenodd" '
           f'transform="translate(0 6) skewX(-11)">{paths}</g>'
           f'<path fill="#fff010" d="M7 132 55 116H{width-26}L{width-29} 132Z"/></svg>')
    return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).convert("RGBA")


def validate_panel(data):
    if set(data) - {"variant", "points", "number", "front", "logo_box", "number_box", "preview"}:
        raise ValueError("Недопустимые параметры варианта A.")
    number = data.get("number")
    if not isinstance(number, str) or not re.fullmatch("[0-9]{1,4}", number):
        raise ValueError("Укажите номер на борту от 1 до 4 цифр.")
    if data.get("front") not in ("left", "right"):
        raise ValueError("Укажите сторону передней площадки.")
    result = dict(data)
    for field, default in (("logo_box", [.741, .481, 1]), ("number_box", [.164, .513, 1])):
        box = data.get(field, default)
        if (not isinstance(box, list) or len(box) != 3 or
                any(type(v) not in (int, float) or not 0 <= v <= 1.4 for v in box)
                or not (.5 <= box[2] <= 1.4)):
            raise ValueError("Проверьте положение и масштаб маркировки.")
        result[field] = box
    if not result["number_box"][0] < result["logo_box"][0]:
        raise ValueError("В варианте A номер находится ближе к передней площадке.")
    return result


def _targets(config, logo):
    # Unit coordinates run from platform to rear, regardless of camera side.
    # Preserve the logo proportions on the panel, before perspective projection.
    rects = []
    for key, w, h in (
        ("logo_box", .204, .577),
        ("number_box", .167*(103+60*len(config["number"]))/283, .335)
    ):
        x, y, scale = config[key]
        if key == "logo_box":
            ratio = (logo.width/logo.height)/(250/194)
            w *= min(1, ratio)
            h /= max(1, ratio)
        dx, dy = w*scale/2, h*scale/2
        if not (.048*(y+dy) <= x-dx < x+dx <= 1 and 0 <= y-dy < y+dy <= 1):
            raise ValueError("Маркировка выходит за кромку борта. Сместите её или уменьшите масштаб.")
        rects.append((x-dx, y-dy, x+dx, y+dy))
    if rects[1][2] >= rects[0][0]:
        raise ValueError("Раздвиньте номер и логотип по длине борта.")
    return rects


def project(points, rect, reverse):
    # Homography from the four panel corners. The front post leans in by
    # approximately 4.8% of the body length at the lower rail.
    a, b, c, d = points
    dx, dy = b[0]-c[0], b[1]-c[1]
    ex, ey = d[0]-c[0], d[1]-c[1]
    ux, uy = a[0]-b[0]+c[0]-d[0], a[1]-b[1]+c[1]-d[1]
    den = dx*ey-ex*dy
    g, h = (ux*ey-ex*uy)/den, (dx*uy-ux*dy)/den

    def point(x, y):
        u, v = (x-.048*y)/(1-.048*y), y*.952/(1-.048*y)
        if reverse:
            u = 1-u
        return [(p+(b[i]-p+g*b[i])*u+(d[i]-p+h*d[i])*v)/(g*u+h*v+1)
                for i, p in enumerate(a)]

    left, top, right, bottom = rect
    if reverse:
        left, right = right, left
    return [point(left, top), point(right, top), point(right, bottom), point(left, bottom)]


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


def _lit_layer(photo, ink, polygon):
    """Match vinyl to local panel luminance without changing the source or the header."""
    xs, ys = zip(*polygon)
    left, top = math.floor(min(xs)), math.floor(min(ys))
    bounds = (left, top, math.ceil(max(xs)), math.ceil(max(ys)))
    w, h = bounds[2]-left, bounds[3]-top
    if min(w, h) < 8 or w*h > 2_000_000:
        raise ValueError("Уточните размер маркировки на борту.")
    corners = [(x-left, y-top) for x, y in polygon]
    area = photo.crop(bounds)
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).polygon(corners, fill=255)
    if ImageChops.subtract(mask, area.getchannel("A")).getextrema()[1] > 0:
        raise ValueError("Маркировка выходит за контур товара. Отметьте сплошную панель.")
    coeff = _perspective(corners, ink.width, ink.height)
    layer = ink.transform((w, h), Image.Transform.PERSPECTIVE, coeff, Image.Resampling.BICUBIC)
    # Premultiply before softening to avoid a dark rim around white ink.
    blur = ImageFilter.GaussianBlur(max(.45, min(w, h)/370))
    layer = layer.convert("RGBa").filter(blur).convert("RGBA")
    alpha = ImageChops.multiply(mask, layer.getchannel("A"))
    if not alpha.getbbox():
        raise ValueError("Не видно маркировки. Проверьте разметку.")
    # Keep white markings readable on dark paint. Limit illumination to
    # a small range and retain panel seams and subtle reflected light.
    light = area.convert("RGB").convert("L", (.48, .39, .13, 0))
    mean = sum(i*n for i, n in enumerate(light.histogram()))/(w*h)
    shade = light.point(lambda v: max(172, min(255, 213 + .12*mean + .78*(v-mean))))
    channels = [ImageChops.multiply(band.point(lambda v: 33 + .85*v), shade)
                for band in layer.split()[:3]]
    return (left, top), Image.merge("RGBA", (*channels, alpha))


def markings(photo, logo, placement):
    if logo.getchannel("A").getextrema()[0] != 0:
        raise ValueError("Для варианта A выберите логотип PNG с прозрачным фоном.")
    rectangles = _targets(placement, logo)
    points = [(x*photo.width, y*photo.height) for x, y in placement["points"]]
    shapes = [project(points, rect, placement["front"] == "right") for rect in rectangles]
    return (_lit_layer(photo, logo, shapes[0]),
            _lit_layer(photo, number_image(placement["number"]), shapes[1]))
