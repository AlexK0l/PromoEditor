"""Compose approved text and photographic layers above text-free AI art."""
from __future__ import annotations

import base64
from functools import lru_cache
from itertools import combinations
from xml.etree import ElementTree as ET

from PIL import Image, ImageColor, ImageFilter, ImageStat

from .ai_exact_copy_render import _font_for, _wrap_exact
from .ai_layout import _intersection, validate_concept, validate_renderability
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


def _surface(scene, art, box, fill, *, dark=False):
    """Keep the original art visible on quiet surfaces, increase tint on busy ones."""
    opacity = 1
    if art is not None:
        x, y, w, h = box
        area = art.crop((round(x), round(y), round(x+w), round(y+h))).convert("RGB")
        stats = ImageStat.Stat(area)
        if dark:
            # Preserve the art director's framing under white headline text.
            brightest = max(end for _, end in stats.extrema)
            channel = max(ImageColor.getrgb(fill))
            opacity = max(.45, (brightest-112)/max(1, brightest-channel)) if brightest > 112 else .45
        else:
            minimum = min(start for start, _ in stats.extrema)
            opacity = max(.16, (226-minimum)/max(1, min(ImageColor.getrgb(fill))-minimum))
        if max(stats.stddev) > 40:
            opacity = max(opacity, .83)
    scene.rect("decor", *box, fill, opacity=min(1, round(opacity, 2)))


def _bitmap(scene, group, name, data, box):
    x, y, w, h = box
    attr = f"{{{XLINK}}}href"
    el = scene.el(group, "image", name, {
        "x": x, "y": y, "width": w, "height": h, "preserveAspectRatio": "xMidYMid meet",
        attr: "data:image/png;base64," + base64.b64encode(data).decode("ascii"),
    })
    return digest(base64.b64decode(el.get(attr).split(",", 1)[1], validate=True))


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
def _font(size, bold):
    return _font_for(FONT, size, bold)


def _label(scene, group, value, box, color, ideal, minimum=16, bold=False, align="start", single=False):
    if not value:
        return
    x, y, w, h = box
    for size in range(min(ideal, int(h/1.2)), minimum-1, -1):
        lines = _wrap_exact(value, _font(size, bold), w*.94)
        if lines and (not single or len(lines) == 1) and len(lines)*size*1.2 <= h:
            break
    else:
        raise ValueError(f"В блоке «{value[:55]}» не хватает места. Сократите текст до оплаты.")
    if any(ord(c)<32 and c not in "\t\r\n" for c in value):
        raise ValueError("Удалите управляющие символы из текста.")
    if align == "end":
        x += w
    baseline = y+(h-len(lines)*size*1.2)/2 + size*.93
    node = scene.el(group, "text", "exact", {
        "font-family": FONT, "font-size": size, "font-weight": "bold" if bold else "normal",
        "fill": color, "text-anchor": align, "x": x, "y": baseline,
    })
    for i, line in enumerate(lines):
        ET.SubElement(node, f"{{{NS}}}tspan", {"x": str(round(x, 2)),
                      "y": str(round(baseline+i*size*1.2, 2))}).text = line
    if " ".join(" ".join(node.itertext()).split()) != " ".join(value.split()):
        raise ValueError("Ошибка проверки текста при сборке.")


def _table(scene, box, group, title, rows, ink, accent, art):
    if not rows:
        return
    x, y, w, h = box
    _surface(scene, art, box, WHITE)
    scene.rect("decor", x, y, 7, h, accent)
    x, w = x+21, w-38
    heading = min(53, h*.17)
    _label(scene, group, title, (x, y, w, heading), ink, 24, 16, True)
    for size in range(20, 15, -1):
        plan = []
        for key, value in rows:
            options = []
            for ratio in (.43, .32, .56, .65):
                a = _wrap_exact(key, _font(size, False), (w*ratio-6)*.94)
                b = _wrap_exact(value, _font(size, True), w*(1-ratio)*.94)
                if a and b:
                    options.append((max(len(a), len(b))*size*1.2+1, ratio))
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
        scene.rect("decor", x, top, w, 1, "#D6DFE7")
        _label(scene, group, key, (x, top, w*ratio-6, row_h), "#374A60", size, size)
        _label(scene, group, value, (x+w*ratio, top, w*(1-ratio), row_h),
               ink, size, size, True, "end")
        top += row_h


def _benefits(scene, box, copy, ink, accent, art):
    facts = [(group, value) for group, key in (
        ("claims", "selling_claims"), ("benefits", "customer_benefits"),
        ("benefits", "approved_proofs")) for value in copy[key]]
    if not facts:
        return
    x, y, w, h = box
    _surface(scene, art, box, "#F2F5F9")
    x, y, w, h = x+17, y+8, w-27, h-16
    for size in range(23, 15, -1):
        for count in (2, 3, 1, 4):
            if count > len(facts):
                continue
            cell = w/count
            columns = [[]]
            used = 0
            for group, value in facts:
                lines = _wrap_exact(value, _font(size, group == "claims"), (cell-25)*.94)
                if not lines or len(lines)*size*1.2 > h:
                    break
                height = len(lines)*size*1.2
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
                                   ink, size, size, group == "claims")
                            top += height+gap
                    return
    raise ValueError("Преимущества и тезисы не помещаются целиком. Сократите их до оплаты.")


def _economy(scene, box, roi, ink, accent, art):
    if not roi:
        return
    x, y, w, h = box
    _surface(scene, art, box, WHITE)
    scene.rect("decor", x, y, w, 4, accent)
    cols = 4 if w >= 900 else 2
    cell, row = w/cols, (h-6)/(8//cols)
    for i, (key, title) in enumerate(ROI.items()):
        left, top = x+cell*(i % cols), y+5+row*(i//cols)
        scene.rect("decor", left, top+6, 2, row-11, "#DFE5EB")
        _label(scene, "roi", title, (left+14, top, cell-22, row*.45), "#374A60", 18)
        color = accent if key == "net_economic_effect" and _contrast(accent, "#E0E0E0") >= 4.5 else ink
        _label(scene, "roi", roi[key] or "—", (left+14, top+row*.43, cell-22, row*.53),
               color, 29, 18, True)


def _compose(fmt, layout, palette, copy, sources, art=None, *, studio=False):
    if any(_intersection(a, b) for a, b in combinations(layout.values(), 2)):
        raise ValueError("Зоны оформления перекрываются.")
    accent = palette["accent"]
    ink = palette["foreground"]
    if _contrast(ink, "#E2E6ED") < 5.5:
        ink = DARK
    scene = Scene(fmt, accent, "industrial")
    for child in list(scene.groups["decor"]):
        scene.groups["decor"].remove(child)
    boxes = {k: _box(scene, region) for k, region in layout.items()}
    audit = {}
    if art is not None:
        _bitmap(scene, "background", "artwork", png(art), (0, 0, scene.w, scene.h))
        _place_photo(scene, boxes["hero"], sources, audit, studio)

    x, y, w, h = boxes["header"]
    _surface(scene, art, boxes["header"], ink, dark=True)
    scene.rect("decor", x, y+h-5, w, 5, accent)
    start = x+24
    if sources.logo is not None:
        logo_w = min(w*.29, max(h*.84, (h-24)*sources.logo.width/sources.logo.height+20))
        scene.rect("decor", x, y, logo_w, h-5, WHITE)
        if art is not None:
            audit["logo_layer"] = _bitmap(scene, "logo", "original-logo", png(sources.logo),
                                           (x+10, y+9, logo_w-20, h-23))
        start += logo_w
    width = x+w-start-20
    subtitle = "   /   ".join(filter(None, (copy["brand"], copy["category"])))
    _label(scene, "heading", subtitle, (start, y+4, width, h*.23), WHITE, 23, 16, True)
    _label(scene, "heading", copy["model"], (start, y+h*.27, width, h*.40), WHITE, 63, 26, True)
    _label(scene, "heading", copy["slogan"], (start, y+h*.67, width, h*.26), WHITE, 25, 16)
    _table(scene, boxes["specs"], "specs", "ХАРАКТЕРИСТИКИ",
           copy["technical_specifications"], ink, accent, art)
    _table(scene, boxes["dimensions"], "dimensions", "ГАБАРИТЫ",
           copy["engineering_dimensions"], ink, accent, art)
    _benefits(scene, boxes["benefits"], copy, ink, accent, art)
    _economy(scene, boxes["roi"], copy["verified_economic_scenario"], ink, accent, art)

    x, y, w, h = boxes["footer"]
    _surface(scene, art, boxes["footer"], ink, dark=True)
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


def fit_layout(concept, brief, copy, sources):
    result = {**concept, "layouts": dict(concept["layouts"])}
    adjusted = []
    for fmt, layout in concept["layouts"].items():
        try:
            _compose(fmt, layout, concept["palette"], copy, sources)
        except ValueError:
            layout = _roomy_layout(fmt, left=layout["specs"]["x"] < layout["hero"]["x"])
            _compose(fmt, layout, concept["palette"], copy, sources)
            result["layouts"][fmt] = layout
            adjusted.append(fmt)
        if fmt not in adjusted and concept.get("layout_repair", {}).get(fmt, "original") != "original":
            adjusted.append(fmt)
        validate_renderability(result, brief, fmt)
    validate_concept({k: v for k, v in result.items() if k not in ("id", "layout_repair")})
    return result, adjusted


def render(fmt, plan, copy, sources, art, *, studio=False):
    scene, audit = _compose(fmt, plan["layouts"][fmt], plan["palette"], copy, sources, art, studio=studio)
    for name, image in (("photo_layer", sources.photo), ("logo_layer", sources.logo)):
        if image is not None and audit.get(name) != digest(png(image)):
            raise ValueError("Нарушена целостность исходного слоя.")
    if audit.get("decal_layer") != sources.audit.get("decal_sha256"):
        raise ValueError("Слой наклейки отличается от предпросмотра.")
    if audit.get("number_layer") != sources.audit.get("number_sha256"):
        raise ValueError("Номер на борту отличается от предпросмотра.")
    return scene.export(), audit
