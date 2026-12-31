"""Compose approved text and photographic layers above text-free AI art."""
from __future__ import annotations

import base64
import re
from functools import lru_cache
from itertools import combinations
from math import ceil, floor
from xml.etree import ElementTree as ET

from PIL import Image, ImageColor, ImageFilter

from . import monolit
from .ai_exact_copy_render import _font_for, _wrap_exact
from .ai_layout import _intersection
from .editable_export import Scene, NS, XLINK, SIZES
from .protected_assets import digest, png
from .side_studio import backdrop, ground_shadow


ROI = {
    "additional_revenue_per_trip": "Доп. выручка за рейс",
    "trips_per_year": "Рейсов в год",
    "annual_additional_revenue": "Доп. выручка за год",
    "scenario_years": "Срок расчёта, лет",
    "total_additional_revenue": "Доп. выручка за весь срок",
    "difference_in_purchase_price": "Разница в цене покупки",
    "net_economic_effect": "Итоговый эффект",
    "payback_years": "Окупаемость, лет",
}
DARK = "#101C2B"
WHITE = "#FFFFFF"
FONT = "DejaVu Sans"


def _roomy_layout(fmt, left=False):
    """Reserve enough room for dense technical content before paying for art."""
    boxes = (
        [(0, 0, 1000, 124), (0, 124, 620, 405), (620, 124, 380, 405),
         (0, 532, 345, 231), (348, 532, 652, 231), (0, 766, 1000, 129),
         (0, 898, 1000, 102)]
        if fmt == "4x3" else
        [(0, 0, 1000, 101), (0, 101, 1000, 287), (0, 388, 540, 215),
         (544, 388, 456, 215), (0, 605, 1000, 170), (0, 777, 1000, 133),
         (0, 912, 1000, 88)]
    )
    return {name: {"x": 1000-x-w if left else x, "y": y, "w": w, "h": h}
            for name, (x, y, w, h) in zip(
                ("header", "hero", "specs", "dimensions", "benefits", "roi", "footer"), boxes)}


def _contrast(color, bg):
    def luminance(code):
        values = [v/255 for v in ImageColor.getrgb(code)]
        linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in values]
        return sum(a*b for a, b in zip(linear, (.2126, .7152, .0722)))
    a, b = luminance(color), luminance(bg)
    return (max(a, b)+.05)/(min(a, b)+.05)


def _box(scene, region):
    return tuple(region[k]*size/1000 for k, size in zip("xywh", (scene.w, scene.h)*2))


def _place_art(scene, art, box, audit):
    """Discard all pixels outside the approved scene, even in editable exports."""
    if art.size != (scene.w, scene.h):
        raise ValueError("Размер фона не соответствует формату плаката.")
    x, y, w, h = box
    bounds = (ceil(x), ceil(y), floor(x+w), floor(y+h))
    with art.crop(bounds) as tile:
        rect = (bounds[0], bounds[1], tile.width, tile.height)
        audit["artwork_box"] = list(rect)
        audit["artwork_layer"] = _bitmap(scene, "background", "artwork", png(tile), rect)


def _accent_edge(scene, box, accent, span):
    """Two diagonal cuts along the far edge of the title strip."""
    x, y, w, h = box
    right, bottom = x+w, y+h-5
    for a, b in ((.05, .50), (.57, .64)):
        scene.polygon("decor", [(right-span*a, y), (right-span*b, y),
                                (right-span*(b+.36), bottom), (right-span*(a+.36), bottom)],
                      accent, ident="header-stripe")


def _bitmap(scene, group, name, data, box):
    x, y, w, h = box
    attr = f"{{{XLINK}}}href"
    el = scene.el(group, "image", name, {
        "x": x, "y": y, "width": w, "height": h, "preserveAspectRatio": "xMidYMid meet",
        attr: "data:image/png;base64," + base64.b64encode(data).decode("ascii"),
    })
    return digest(base64.b64decode(el.get(attr).split(",", 1)[1], validate=True))


def _corner_logo(scene, audit, logo, panel, bounds, render):
    # ZUBRtrail's transparent artwork has its own white keyline. Preserve it
    # and keep the original backing for other brands and opaque artwork.
    if not monolit.enabled(scene) or logo.getextrema()[3][0] != 0:
        scene.rect("decor", *panel, WHITE, ident="brand-paper")
    if render:
        audit["logo_layer"] = _bitmap(scene, "logo", "original-logo", png(logo), bounds)


def _place_photo(scene, box, sources, audit, studio=False):
    x, y, w, h = box
    photo = sources.photo
    # The entire original remains embedded. Only empty alpha padding can
    # extend past the stage. Project both layers with this same transform.
    left, top, right, bottom = photo.getbbox()
    scale = min((w-26)/(right-left), (h-28)/(bottom-top), 2*w/photo.width, 2*h/photo.height)
    if sources.number:
        # Room below the contact patches, including at the short edge.
        scale = min(scale, h*.912/(bottom-top))
    pw, ph = photo.width*scale, photo.height*scale
    x += (w-(right-left)*scale)/2-left*scale
    y += (h-(bottom-top)*scale)/2-top*scale
    # A separate, inset contact shadow. Never recolour or warp the source.
    if sources.number:
        if studio:
            floor = backdrop((round(w), round(h)))
            _bitmap(scene, "background", "studio-ground", png(floor), box)
        ground = ground_shadow(photo, (round(pw), round(ph)))
        if ground:
            shadow, pad = ground
            # Crop to the hero slot, so a diffuse shadow cannot tint text.
            sx, sy = x-pad, y-pad
            crop = (max(0, round(box[0]-sx)), max(0, round(box[1]-sy)),
                    min(shadow.width, round(box[0]+w-sx)), min(shadow.height, round(box[1]+h-sy)))
            shadow = shadow.crop(crop)
            _bitmap(scene, "photos", "contact-shadow", png(shadow),
                    (sx+crop[0], sy+crop[1], shadow.width, shadow.height))
    elif photo.getchannel("A").getextrema()[0] == 0 and min(pw, ph) >= 1:
        alpha = photo.getchannel("A").resize((round(pw), round(ph)))
        shadow = Image.new("RGBA", alpha.size, (0, 0, 0, 0))
        shadow.putalpha(alpha.filter(ImageFilter.GaussianBlur(3)).point(lambda a: a*.46))
        _bitmap(scene, "photos", "shadow", png(shadow), (x, y+7, pw, ph))
    audit["photo_layer"] = _bitmap(scene, "photos", "original-photo", png(photo), (x, y, pw, ph))
    if sources.decal:
        (dx, dy), layer = sources.decal
        audit["decal_layer"] = _bitmap(scene, "logo", "approved-decal", png(layer),
                                       (x+dx*scale, y+dy*scale, layer.width*scale, layer.height*scale))
    if sources.number:
        (dx, dy), layer = sources.number
        audit["number_layer"] = _bitmap(scene, "logo", "approved-number", png(layer),
                                        (x+dx*scale, y+dy*scale, layer.width*scale, layer.height*scale))


@lru_cache(maxsize=128)
def _font(size, bold, branded=False):
    if branded:
        return monolit.Measure(size, bold)
    return _font_for(FONT, size, bold)


def _leading(scene, bold):
    # Account for the actual ascender and descender of each embedded face.
    if monolit.enabled(scene):
        return 1.33 if bold else 1.28
    return 1.2


def _keep_units(lines, font, width, *, unit_width=None):
    """Keep thousands and short prepositions together without adding a line."""
    for i in range(len(lines)-1):
        first, second = lines[i:i+2]
        if not first or not second:
            continue
        # A short unit can use a little of the wrapping margin. Keep the
        # punctuation with it and leave the line count and type size intact.
        unit, _, tail = second.partition(" ")
        if (tail and first[-1].isdigit()
                and re.fullmatch(r"(?:[₽₸%]|т|мм|кг|бар)[,.;:!?]?", unit)
                and font.getlength(first+" "+unit) <= (unit_width or width)):
            lines[i:i+2] = [first+" "+unit, tail]
            continue
        if re.match(r"(?:\d{3}\b|₽|₸|%|т\b|мм\b|кг\b|бар\b)", second):
            suffix = re.search(r" ([-+]?\d+(?: \d{3})*(?:[.,]\d+)?)$", first)
        else:
            suffix = re.search(r" (в|с|и|на|по|за|для|до|к|от|из)$", first)
        if suffix:
            joined = suffix[1]+" "+second
            if font.getlength(joined) <= width:
                lines[i:i+2] = [first[:suffix.start()], joined]
            elif i+2 < len(lines) and suffix[1][-1].isdigit():
                # The amount may fit if the words after it flow onto the
                # next line. Do not spend any additional vertical space.
                rest = _wrap_exact(" ".join([joined, *lines[i+2:]]), font, width)
                if rest and len(rest) == len(lines)-i-1 and rest[0].startswith(
                        suffix[1]+" "+second.split()[0]):
                    lines[i:] = [first[:suffix.start()], *rest]


def _label(scene, group, value, box, color, ideal, minimum=16, bold=False, align="start",
           single=False, balance=False):
    if not value:
        return
    x, y, w, h = box
    branded = monolit.enabled(scene)
    leading = _leading(scene, bold)
    for size in range(min(ideal, int(h/leading)), minimum-1, -1):
        font = _font(size, bold, branded)
        lines = _wrap_exact(value, font, w*.94)
        if lines and (not single or len(lines) == 1) and len(lines)*size*leading <= h:
            break
    else:
        raise ValueError(f"В блоке «{value[:55]}» не хватает места. Сократите текст до оплаты.")
    if any(ord(c)<32 and c not in "\t\r\n" for c in value):
        raise ValueError("Удалите управляющие символы из текста.")
    if "\n" not in value and len(lines) > 1:
        if balance:
            # Tighten the measure without increasing the number of lines.
            for percent in range(90, 39, -5):
                compact = _wrap_exact(value, font, w*percent/100)
                if not compact or len(compact) > len(lines):
                    break
                lines = compact
        _keep_units(lines, font, w*.94, unit_width=w*.98)
    if align == "end":
        x += w
    elif align == "middle":
        x += w/2
    baseline = y+(h-(len(lines)-1)*size*leading)/2 + size*.33
    node = scene.el(group, "text", "exact", {
        "font-family": font.family if branded else FONT, "font-size": size,
        "font-weight": monolit.FACES[font.family][1] if branded else ("bold" if bold else "normal"),
        "fill": color, "text-anchor": align, "x": x, "y": baseline,
    })
    for i, line in enumerate(lines):
        span = ET.SubElement(node, f"{{{NS}}}tspan", {"x": str(round(x, 2)),
                             "y": str(round(baseline+i*size*leading, 2))})
        if branded:
            monolit.set_line(span, line, font.family, size, color)
        else:
            span.text = line
    if monolit.field_text(node) != " ".join(value.split()):
        raise ValueError("Ошибка проверки текста при сборке.")


def _table(scene, box, group, title, rows, ink, accent, *, editorial=False):
    if not rows:
        return
    x, y, w, h = box
    if not editorial:
        scene.rect("decor", *box, WHITE, ident="table-paper")
    x, w = x+20, w-40
    heading = min(53, h*.17)
    branded = monolit.enabled(scene)
    scene.rect("decor", x, y+heading*.27, 6, heading*.46, accent)
    _label(scene, group, title, (x+16, y, w-16, heading), ink, 23, 16, True)
    for size in range(20, 15, -1):
        plan = []
        for key, value in rows:
            options = []
            for ratio in (.43, .32, .56, .65):
                a = _wrap_exact(key, _font(size, False, branded), (w*ratio-6)*.94)
                b = _wrap_exact(value, _font(size, not branded, branded), w*(1-ratio)*.94)
                if a and b:
                    options.append((max(len(a), len(b))*size*_leading(scene, False)+1, ratio))
            if not options:
                break
            plan.append(min(options, key=lambda a: a[0]))
        spare = h-heading-8-sum(a[0] for a in plan)
        if len(plan) == len(rows) and spare >= 0:
            break
    else:
        raise ValueError(f"В разделе «{title}» недостаточно места. Сократите текст до оплаты.")
    top = y+heading
    for (key, value), (height, ratio) in zip(rows, plan):
        row_h = height+spare/len(rows)
        scene.rect("decor", x, top, w, 1, ink if editorial else "#D6DFE7",
                   opacity=.18 if editorial else None)
        _label(scene, group, key, (x, top, w*ratio-6, row_h), ink if editorial else "#374A60", size, size)
        _label(scene, group, value, (x+w*ratio, top, w*(1-ratio), row_h),
               ink, size, size, not branded, "end")
        top += row_h


def _highlights(scene, box, copy, ink, accent):
    """Give short claims a separate strip when two complete lists fit below it."""
    claims = copy["selling_claims"]
    lists = (copy["customer_benefits"], copy["approved_proofs"])
    x, y, w, h = box
    if not (2 <= len(claims) <= 4 and all(lists) and w >= 760 and h >= 185):
        return False
    cell = w/len(claims)
    # Reserve room for Merriweather's taller line box in the two lists.
    strip = min(76, h*(.23 if monolit.enabled(scene) else .245))
    for title_size in range(23, 15, -1):
        lines = [_wrap_exact(s, _font(title_size, True, monolit.enabled(scene)), (cell-28)*.94) for s in claims]
        if all(r and len(r)*title_size*_leading(scene, True) <= strip-6 for r in lines):
            break
    else:
        return False
    # Measure every line before adding even the first SVG element. A dense
    # brief can still use the original continuous column layout.
    room = h-strip-14
    for size in range(21, 15, -1):
        for split in (.50, .54, .46, .57):
            widths = (w*split, w*(1-split))
            heights = []
            for items, width in zip(lists, widths):
                rows = [_wrap_exact(s, _font(size, False, monolit.enabled(scene)), (width-43)*.94) for s in items]
                if not all(rows):
                    break
                heights.append([len(r)*size*_leading(scene, False) for r in rows])
            if len(heights) == 2 and all(sum(v)+2*len(v) <= room for v in heights):
                break
        else:
            continue
        break
    else:
        return False

    scene.rect("decor", x, y, w, strip, ink, ident="claim-strip")
    for i, claim in enumerate(claims):
        left = x+i*cell
        if i:
            scene.polygon("decor", [(left+4, y+10), (left+8, y+10),
                                    (left-4, y+strip-10), (left-8, y+strip-10)], accent)
        _label(scene, "claims", claim, (left+14, y, cell-28, strip),
               WHITE, title_size, title_size, True, "middle")
    scene.rect("decor", x+widths[0], y+strip+12, 1, room-10, "#CCD5DF")
    for items, width, heights_col in zip(lists, widths, heights):
        gap = (room-sum(heights_col))/len(items)
        top = y+strip+7+gap/2
        for value, height in zip(items, heights_col):
            scene.rect("decor", x+15, top+size*.43, 6, 6, accent)
            _label(scene, "benefits", value, (x+29, top, width-43, height+.01), ink, size, size)
            top += height+gap
        x += width
    return True


def _benefits(scene, box, copy, ink, accent, *, editorial=False):
    facts = [(group, value) for group, key in (
        ("claims", "selling_claims"), ("benefits", "customer_benefits"),
        ("benefits", "approved_proofs")) for value in copy[key]]
    if not facts:
        return
    x, y, w, h = box
    if not editorial:
        scene.rect("decor", *box, "#F3F6F9", ident="benefits-paper")
    if not editorial and _highlights(scene, box, copy, ink, accent):
        return
    x, y, w, h = x+17, y+8, w-27, h-16
    for size in range(23, 15, -1):
        for count in ((1,) if editorial and w < 640 else (2, 3, 1, 4)):
            if count > len(facts):
                continue
            cell = w/count
            columns = [[]]
            used = 0
            for group, value in facts:
                lines = _wrap_exact(value, _font(size, group == "claims", monolit.enabled(scene)), (cell-25)*.94)
                leading = _leading(scene, group == "claims")
                if not lines or len(lines)*size*leading > h:
                    break
                height = len(lines)*size*leading
                if used + height > h:
                    columns.append([])
                    used = 0
                columns[-1].append((group, value, height))
                used += height+3
            else:
                if len(columns) == count:
                    for col, entries in enumerate(columns):
                        gap = (h-sum(row[2] for row in entries))/len(entries)
                        left, top = x+col*cell, y+gap/2
                        for group, value, height in entries:
                            scene.rect("decor", left, top+size*.43, 7, 7, accent)
                            _label(scene, group, value, (left+14, top, cell-25, height+.01),
                                   ink, size, size, group == "claims", balance=monolit.enabled(scene))
                            top += height+gap
                    return
    raise ValueError("Преимущества и тезисы не помещаются целиком. Сократите их до оплаты.")


def _economy(scene, box, roi, ink, accent, *, highlight=None):
    if not roi:
        return
    x, y, w, h = box
    if not highlight:
        scene.rect("decor", *box, ink, ident="roi-paper")
    cols = 4 if w >= 900 else 2
    cell, row = w/cols, (h-6)/(8//cols)
    for i, (key, title) in enumerate(ROI.items()):
        left, top = x+cell*(i % cols), y+3+row*(i//cols)
        featured = key == highlight if highlight else key in ("net_economic_effect", "payback_years")
        if highlight and featured:
            scene.rect("decor", left, top, cell, row, accent, ident="featured-metric")
        scene.rect("decor", left, top+6, 5 if featured else 1, row-11, accent if featured else "#667381")
        height = min(105, row)
        top += (row-height)/2
        color = ("#000000" if highlight and featured and _contrast(WHITE, accent) < 4.5 else WHITE)
        _label(scene, "roi", title, (left+14, top, cell-22, height*.45), color if highlight else "#DFE6EF", 18)
        _label(scene, "roi", roi[key] or "—", (left+14, top+height*.45, cell-22, height*.53),
               color, 32 if featured else 27, 18, True)


def _compose(fmt, layout, palette, copy, sources, art=None, *, studio=False):
    if any(_intersection(a, b) for a, b in combinations(layout.values(), 2)):
        raise ValueError("Зоны оформления перекрываются.")
    accent = palette["accent"]
    ink = palette["foreground"]
    if _contrast(ink, "#E2E6ED") < 5.5:
        ink = DARK
    scene = Scene(fmt, accent, "industrial")
    monolit.select(scene, copy)
    del scene.groups["decor"][:]
    boxes = {k: _box(scene, region) for k, region in layout.items()}
    audit = {}
    if art is not None:
        if not studio:
            _place_art(scene, art, boxes["hero"], audit)
        _place_photo(scene, boxes["hero"], sources, audit, studio)

    x, y, w, h = boxes["header"]
    scene.rect("decor", *boxes["header"], ink, ident="header-paper")
    scene.rect("decor", x, y+h-5, w, 5, accent)
    start = x+24
    if sources.logo is not None:
        logo_w = min(w*.29, max(h*.84, (h-24)*sources.logo.width/sources.logo.height+20))
        _corner_logo(scene, audit, sources.logo, (x, y, logo_w, h-5),
                     (x+10, y+9, logo_w-20, h-23), art is not None)
        start += logo_w
    width = x+w-start-20
    subtitle = "   /   ".join(filter(None, (copy["brand"], copy["category"])))
    span = min(w*.14, h*1.35)
    titles = [(subtitle, y+3, h*.21, 21, 16, True),
              (copy["model"], y+h*.24, h*.43, 69, 26, True),
              (copy["slogan"], y+h*.67, h*.26, 25, 16, False)]
    if all(not text or _font(minimum, bold, monolit.enabled(scene)).getlength(text) <= (width-span)*.94
           for text, _, _, _, minimum, bold in titles):
        _accent_edge(scene, boxes["header"], accent, span)
        width -= span
    for text, top, height, ideal, minimum, bold in titles:
        _label(scene, "heading", text, (start, top, width, height), WHITE, ideal, minimum, bold)
    _table(scene, boxes["specs"], "specs", "ХАРАКТЕРИСТИКИ",
           copy["technical_specifications"], ink, accent)
    _table(scene, boxes["dimensions"], "dimensions", "ГАБАРИТЫ",
           copy["engineering_dimensions"], ink, accent)
    _benefits(scene, boxes["benefits"], copy, ink, accent)
    _economy(scene, boxes["roi"], copy["verified_economic_scenario"], ink, accent)

    x, y, w, h = boxes["footer"]
    scene.rect("decor", *boxes["footer"], ink, ident="footer-paper")
    width = w*(.56 if copy["phone_numbers"] else 1)
    if copy["price"]:
        scene.polygon("decor", [(x, y), (x+width, y), (x+width-36, y+h), (x, y+h)], accent)
        price_color = WHITE if _contrast(WHITE, accent) >= 4.5 else "#000000"
        _label(scene, "price", copy["price"], (x+24, y, width-70, h), price_color, 54, 22, True, single=True)
    else:
        width = 0
    _label(scene, "contacts", "\n".join(copy["phone_numbers"]),
           (x+width, y+5, w-width-25, h-10), WHITE, 35, 18, True, "end")
    sizes = [int(el.get("font-size")) for el in scene.root.iter(f"{{{NS}}}text")]
    audit["min_text_px"] = min(sizes) if sizes else None
    audit["text_fields"] = len(sizes)
    return scene, audit


def preflight(copy, sources):
    for fmt in SIZES:
        _compose(fmt, _roomy_layout(fmt), {"accent": "#D01926", "foreground": DARK}, copy, sources)


def arrange_panels(plan, copy, sources):
    """Reflow the dense fallback around its unchanged, possibly cached photo slot."""
    layouts = dict(plan["layouts"])
    for fmt, layout in layouts.items():
        if layout not in (_roomy_layout(fmt), _roomy_layout(fmt, left=True)):
            continue
        # Wide posters read as two columns. On a phone the claims follow
        # the photo directly, with both technical tables on the next row.
        candidate = {key: dict(box) for key, box in layout.items()}
        if fmt == "4x3":
            for block, above in (("dimensions", "specs"), ("benefits", "hero")):
                for key in ("x", "w"):
                    candidate[block][key] = layout[above][key]
        else:
            candidate["benefits"]["y"] = layout["specs"]["y"]
            top = layout["benefits"]["y"] + layout["benefits"]["h"] - layout["specs"]["h"]
            candidate["specs"]["y"] = candidate["dimensions"]["y"] = top
        try:
            _compose(fmt, candidate, plan["palette"], copy, sources)
        except ValueError:
            # The original layout already passed preflight. Keep its extra
            # line width when a long brief requires it.
            continue
        layouts[fmt] = candidate
    return {**plan, "layouts": layouts}


def render(fmt, plan, copy, sources, art, *, studio=False):
    if studio:
        scene, audit = _compose(fmt, plan["layouts"][fmt], plan["palette"], copy, sources, art, studio=True)
    else:
        from .campaign_render import compose
        scene, audit = compose(fmt, plan, copy, sources, art)
    for name, image in (("photo_layer", sources.photo), ("logo_layer", sources.logo)):
        if image is not None and audit.get(name) != digest(png(image)):
            raise ValueError("Нарушена целостность исходного слоя.")
    if audit.get("decal_layer") != sources.audit.get("decal_sha256"):
        raise ValueError("Слой наклейки отличается от предпросмотра.")
    if audit.get("number_layer") != sources.audit.get("number_sha256"):
        raise ValueError("Номер на борту отличается от предпросмотра.")
    if monolit.enabled(scene):
        audit["typography"] = "monolit"
    return scene.export(), audit
