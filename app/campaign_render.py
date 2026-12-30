"""Fit an AI campaign to the signed-off facts, then draw it as editable layers."""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from xml.etree import ElementTree as ET

from . import campaign, monolit
from .campaign_ground import ground
from .ai_layout import _intersection
from .editable_export import NS, SIZES, Scene
from .protected_assets import png
from .protected_render import (
    DARK, ROI, WHITE, _benefits, _bitmap, _box, _contrast, _economy,
    _corner_logo, _label, _place_art, _place_photo, _table,
)


def _subtitle(copy):
    return "   /   ".join(filter(None, (copy["brand"], copy["category"])))


def _check_copy(scene, copy):
    """Compare complete fields with multiplicity, including repeated numbers."""
    expected = [_subtitle(copy), copy["model"], copy["slogan"], copy["price"],
                "\n".join(copy["phone_numbers"]), *copy["selling_claims"],
                *copy["customer_benefits"], *copy["approved_proofs"]]
    for key, title in (("technical_specifications", "ХАРАКТЕРИСТИКИ"),
                       ("engineering_dimensions", "ГАБАРИТЫ")):
        if copy[key]:
            expected.append(title)
            expected.extend(v for pair in copy[key] for v in pair)
    if copy["verified_economic_scenario"]:
        for key, label in ROI.items():
            expected.extend((label, copy["verified_economic_scenario"][key] or "—"))
    nodes = list(scene.root.iter(f"{{{NS}}}text"))
    actual = Counter(monolit.field_text(el) for el in nodes)
    if actual != Counter(" ".join(s.split()) for s in expected if s):
        raise ValueError("Состав рекламного текста не совпадает с утверждёнными полями.")
    return {"text_fields": len(nodes), "copy_verified": True,
            "min_text_px": min(int(el.get("font-size")) for el in nodes)}


def _ribbons(scene, composition, surface, bounds, colors):
    x, y, w, h = bounds
    for band in composition["ribbons"]:
        if band["surface"] != surface:
            continue
        vertical = band["axis"] == "vertical"
        def point(u, v):
            u, v = (u, v) if vertical else (v, u)
            return x+w*u/1000, y+h*v/1000
        a, b = band["start"], band["end"]
        span = band["thickness"]
        a, b = min(a, 1000-span), min(b, 1000-span)
        # Restrict contrast behind dense copy. Higher contrast is safe on
        # the scenic layer, below the title scrim and the original product.
        alpha = band["opacity"] / 100 * (1 if surface == "scene" else .09)
        paint = colors[band["paint"]]
        if surface == "scene":
            # The graphic dissolves before the horizon instead of ending in
            # a sharp red object near the wheels or the landing legs.
            name = scene.id("ribbon-fade")
            gradient = ET.SubElement(scene.root.find(f"{{{NS}}}defs"), f"{{{NS}}}linearGradient",
                                     {"id": name, "x1": "0%", "y1": "0%", "x2": "0%", "y2": "100%"})
            for position, opacity in (("0%", "1"), ("48%", "1"), ("98%", "0")):
                ET.SubElement(gradient, f"{{{NS}}}stop", {"offset": position, "stop-color": paint,
                              "stop-opacity": opacity})
            paint = f"url(#{name})"
        scene.polygon("decor", [point(a, 0), point(a+span, 0), point(b+span, 1000),
                                point(b, 1000)], paint,
                      ident="campaign-"+surface, opacity=alpha)


def _scrim(scene, stage, header, wide, left, ink):
    # Keep lettering on a dark field and fade into the SAME scene.
    direction = (("0%", "0%", "100%", "0%") if left else
                 ("100%", "0%", "0%", "0%")) if wide else ("0%", "0%", "0%", "100%")
    gradient = ET.SubElement(scene.root.find(f"{{{NS}}}defs"), f"{{{NS}}}linearGradient",
                             {"id": "campaign-shade", **dict(zip(("x1","y1","x2","y2"), direction))})
    share = header[2]/stage[2] if wide else header[3]/stage[3]
    for pos, alpha in ((0, .99), (share-.02, .91), (share+.16, 0)):
        ET.SubElement(gradient, f"{{{NS}}}stop", {"offset": f"{pos*100:.2f}%",
                      "stop-color": ink, "stop-opacity": str(alpha)})
    scene.rect("decor", *stage, "url(#campaign-shade)", ident="title-shade")


def _heading(scene, bounds, design, copy, lead, sources, audit, left, wide, accent, render):
    x, y, w, h = bounds
    pad = 30 if wide else 34
    x, w = x+pad, w-2*pad
    align = "start" if left else "end"
    logo_h = min(98, h*(.23 if wide else .42))
    logo_w = 0
    if sources.logo is not None:
        logo_w = min(w*.35, max(logo_h, logo_h*sources.logo.width/sources.logo.height+12))
        lx = x if left else x+w-logo_w
        _corner_logo(scene, audit, sources.logo, (lx, 0, logo_w, logo_h+10),
                     (lx+6, 5, logo_w-12, logo_h), render)
        logo_w += 19
    top_x = x+logo_w if left else x
    top_w = w-logo_w
    main = design["emphasis"] == "model" or not lead
    if wide:
        sub = (top_x, y+7, top_w, h*.21)
        model_h = h*(.27 if main else .19)
        model = (x, y+h*.27, w, model_h)
        divider = model[1]+model_h+3
        pitch = (x, divider+7, w, h*.77-divider-7)
        caption = (x, y+h*.79, w, h*.18)
    else:
        sub = (top_x, y+6, top_w, h*.16)
        model = (top_x, y+h*.16, top_w, h*.32)
        divider = y+h*.49
        pitch = (x, divider+6, w, h*.29)
        caption = (x, y+h*.80, w, h*.18)
    if not lead:
        caption = (x, divider+10, w, h-divider-22)
    scene.rect("decor", x if left else x+w-84, divider, 84, 5, accent, ident="brand-rule")
    _label(scene, "heading", _subtitle(copy), sub, WHITE, 19, 16, True, align)
    _label(scene, "heading", copy["model"], model, WHITE, 90 if main else 54, 25, True, align)
    _label(scene, "claims", lead, pitch, WHITE, 36 if main else 58, 18, True, align, balance=True)
    _label(scene, "heading", copy["slogan"], caption, "#EBEFF4", 24, 16, False, align, balance=True)


def _strip(scene, box, claims, ink, accent):
    x, y, w, h = box
    scene.rect("decor", *box, ink, ident="claim-strip")
    cell = w/len(claims)
    for i, claim in enumerate(claims):
        left = x+i*cell
        if i:
            scene.polygon("decor", [(left+4, y+10), (left+8, y+10),
                                    (left-4, y+h-10), (left-8, y+h-10)], accent)
        _label(scene, "claims", claim, (left+12, y+3, cell-24, h-6),
               WHITE, 22, 16, True, "middle")


def _offer(scene, bounds, copy, design, accent):
    x, y, w, h = bounds
    price = copy["price"]
    phones = "\n".join(copy["phone_numbers"])
    split = w*.55 if phones and price else (w if price else 0)
    first = design["offer"] == "price" if price and phones else bool(price)
    color = WHITE if _contrast(WHITE, accent) >= 4.5 else "#000000"
    if w < scene.w:
        # A separate closing column. Keep every line clear of the angled edge.
        mid = h*.48 if price and phones else (h if price else 0)
        edge = 12 if price and phones else 0
        outer = y if first else y+h
        scene.polygon("cta_bg", [(x, outer), (x+w, outer), (x+w, y+mid-edge),
                                  (x, y+mid+edge)], accent, ident="offer-column")
        _label(scene, "price", price, (x+12, y, w-24, mid-edge),
               color if first else WHITE, 52, 22, True, "middle", single=True)
        _label(scene, "contacts", phones, (x+12, y+mid+edge, w-24, h-mid-edge),
               WHITE if first else color, 38, 18, True, "middle")
        return
    edge = 32 if price and phones else 0
    outside = 0 if first else w
    scene.polygon("cta_bg", [(outside, y), (split+edge, y), (split-edge, y+h),
                             (outside, y+h)], accent, ident="campaign-cta")
    _label(scene, "price", price, (x+24, y, split-edge-44, h),
           color if first else WHITE, 56, 22, True, single=True)
    _label(scene, "contacts", phones, (x+split+edge+16, y+4, w-split-edge-42, h-8),
           WHITE if first else color, 38, 18, True, "end")


def compose(fmt, plan, copy, sources, art=None):
    layout, palette, design = plan["layouts"][fmt], plan["palette"], plan["campaign"]
    for box in layout.values():
        if (min(box["x"], box["y"]) < 0 or min(box["w"], box["h"]) <= 0
                or box["x"]+box["w"] > 1000 or box["y"]+box["h"] > 1000):
            raise ValueError("Зона выходит за границы плаката.")
    if any(_intersection(a, b) for a, b in combinations(layout.values(), 2)):
        raise ValueError("Зоны оформления перекрываются.")
    composition = design["compositions"][fmt]
    accent, ink, paper = (palette[k] for k in ("accent", "foreground", "background"))
    if _contrast(ink, WHITE) < 9:
        ink = DARK
    if _contrast(ink, paper) < 8:
        paper = WHITE
    colors = dict(ink=ink, paper=paper, accent=accent)
    scene = Scene(fmt, accent, "industrial")
    monolit.select(scene, copy)
    del scene.groups["decor"][:]
    boxes = {k: _box(scene, region) for k, region in layout.items()}
    stage = _box(scene, campaign.stage(layout))
    audit = {"design": "campaign", "photo_box": list(boxes["hero"])}
    sky = _box(scene, campaign.skyline(layout))
    if art is not None:
        # Crop before embedding. A rejected foreground must not reappear
        # when a user moves or hides layers in an SVG editor.
        _place_art(scene, art, sky, audit)
        width, horizon = audit["artwork_box"][2:]
        height = round(stage[3])-horizon
        with art.crop((0, 0, width, horizon)) as tile:
            floor = ground(tile, height)
        audit["ground_layer"] = _bitmap(scene, "background", "campaign-ground", png(floor),
                                         (0, horizon, width, height))
        _place_photo(scene, boxes["hero"], sources, audit)
    lead, rest = campaign.split_copy(design, copy)
    left = composition["title_side"] == "left"
    wide = fmt == "4x3"
    _ribbons(scene, composition, "scene", sky, colors)
    _scrim(scene, stage, boxes["header"], wide, left, ink)
    _heading(scene, boxes["header"], design, copy, lead, sources, audit, left, wide, accent,
             art is not None)
    y = stage[3]
    if "strip" in boxes:
        _strip(scene, boxes["strip"], rest["selling_claims"], ink, accent)
        rest = {**rest, "selling_claims": []}
        y += boxes["strip"][3]
    offer_y = min([boxes[k][1] for k in ("roi", "footer") if k in boxes] + [scene.h])
    body, text = (ink, paper) if design["tone"] == "dark" else (paper, ink)
    if offer_y > y+.1:
        facts = (0, y, scene.w, offer_y-y)
        scene.rect("decor", *facts, body, ident="facts-paper")
        _ribbons(scene, composition, "facts", facts, colors)
    for key, title, field in (("specs", "ХАРАКТЕРИСТИКИ", "technical_specifications"),
                              ("dimensions", "ГАБАРИТЫ", "engineering_dimensions")):
        if key in boxes:
            _table(scene, boxes[key], key, title, rest[field], text, accent, editorial=True)
    if "benefits" in boxes:
        _benefits(scene, boxes["benefits"], rest, text, accent, editorial=True)
    if offer_y < scene.h:
        offer = (0, offer_y, scene.w, scene.h-offer_y)
        scene.rect("decor", *offer, ink, ident="offer-paper")
        _ribbons(scene, composition, "offer", offer, colors)
    if "roi" in boxes:
        key = {"effect": "net_economic_effect", "payback": "payback_years",
               "revenue": "annual_additional_revenue"}[design["featured_metric"]]
        _economy(scene, boxes["roi"], copy["verified_economic_scenario"], ink, accent, highlight=key)
    if "footer" in boxes:
        _offer(scene, boxes["footer"], copy, design, accent)
    audit.update(_check_copy(scene, copy))
    return scene, audit


def preflight(copy, sources):
    """Measure a dense campaign before even the first Responses request.

    This capacity probe is discarded. It cannot be selected as paid art.
    """
    compositions = {
        fmt: dict(stage=395 if fmt == "4x3" else 410, title_side="left", closing="stacked",
                  title_share=390 if fmt == "4x3" else 345, spec_share=362 if fmt == "4x3" else 540,
                  reading_order="specs-first", ribbons=[])
        for fmt in SIZES
    }
    design = dict(compositions=compositions, emphasis="model", tone="light", offer="price",
                  featured_metric="effect", lead="model", index=0)
    probe = dict(palette=dict(accent="#D01926", foreground=DARK, background=WHITE), campaign=design)
    try:
        fit_layout(probe, copy, sources)
    except ValueError:
        # A long list of proofs can still fit by putting one in the headline.
        if not copy["approved_proofs"]:
            raise
        design.update(lead="proof", index=max(range(len(copy["approved_proofs"])),
                                              key=lambda i: len(copy["approved_proofs"][i])))
        fit_layout(probe, copy, sources)


def fit_layout(plan, copy, sources):
    """Measure exact typography before requesting artwork. Keep AI styling on reflow."""
    design = plan["campaign"]
    _, rest = campaign.split_copy(design, copy)
    layouts, adjusted = {}, []
    for fmt in SIZES:
        original = design["compositions"][fmt]
        wide = fmt == "4x3"
        dense = dict(original, stage=395 if wide else 410, title_share=390 if wide else 345,
                     spec_share=362 if wide else 540)
        variants = [(original, True), (dict(original, stage=min(original["stage"], 395)), True),
                    (dense, True), (dict(dense, stage=365), True),
                    (dense, False), (dict(dense, stage=365), False)]
        tried = []
        if original["closing"] != "stacked":
            variants += [(dict(comp, closing="stacked"), strip) for comp, strip in variants]
        for comp, strip in variants:
            layout = campaign.layout(fmt, comp, rest, strip=strip)
            if layout in tried:
                continue
            tried.append(layout)
            try:
                compose(fmt, {**plan, "layouts": {fmt: layout}}, copy, sources)
            except ValueError as exc:
                last_error = exc
                continue
            layouts[fmt] = layout
            if len(tried) > 1:
                adjusted.append(fmt)
            break
        else:
            raise last_error
    return {**plan, "layouts": layouts}, adjusted
