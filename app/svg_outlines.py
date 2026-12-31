"""Font-independent copies of PromoEditor's own SVGs, one format at a time."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import uharfbuzz as hb

from . import monolit
from .ai_exact_copy_render import _font_for
from .monolit import NS


@lru_cache(maxsize=16)
def _font(family, bold, italic):
    # Only resolve the app's own font choices. Never load a URL or a file
    # named in the document, or require the recipient's system fonts.
    if family in monolit.FACES:
        path = monolit.DIRECTORY / monolit.FACES[family][0]
    else:
        path = Path(_font_for(family, 20, bold).path)
        if italic:
            oblique = path.with_name(path.stem + ("Oblique" if bold else "-Oblique") + ".ttf")
            if oblique.is_file():
                path, italic = oblique, False
    font = hb.Font(hb.Face(path.read_bytes()))
    if italic:
        font.synthetic_slant = .2
    if bold and family == monolit.BODY:
        font.synthetic_bold = (.044, .044, True)
    return font


class _Pen:
    """Write all glyphs of one styled run into a single SVG path."""

    def __init__(self, scale):
        self.scale = scale
        self.parts = []

    def point(self, xy):
        # Font coordinates point up, SVG coordinates point down.
        return f"{self.x + xy[0]*self.scale:.3f} {self.y - xy[1]*self.scale:.3f}"

    def moveTo(self, p):
        self.parts.append("M"+self.point(p))

    def lineTo(self, p):
        self.parts.append("L"+self.point(p))

    def qCurveTo(self, control, end):
        self.parts.append("Q"+self.point(control)+" "+self.point(end))

    def curveTo(self, a, b, end):
        self.parts.append("C"+self.point(a)+" "+self.point(b)+" "+self.point(end))

    def closePath(self):
        self.parts.append("Z")


def _fragments(span, inherited):
    """Preserve nested wordmark runs, currency strokes and following text."""
    attrs = {**inherited, **span.attrib}
    if span.text:
        yield span.text, attrs
    for child in span:
        yield from _fragments(child, attrs)
        if child.tail:
            yield child.tail, attrs


def _draw_run(group, text, attrs, x, y):
    family = attrs["font-family"].split(",")[0].strip()
    font = _font(family, attrs.get("font-weight") in ("700", "900", "bold"),
                 attrs.get("font-style") == "italic")
    size = float(attrs["font-size"])
    scale = size / font.face.upem
    spacing = attrs.get("letter-spacing", "0")
    tracking = float(spacing[:-2])*size if spacing.endswith("em") else float(spacing)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf)
    pen = _Pen(scale)
    for glyph, pos in zip(buf.glyph_infos, buf.glyph_positions):
        pen.x = x + pos.x_offset*scale
        pen.y = y - pos.y_offset*scale
        font.draw_glyph_with_pen(glyph.codepoint, pen)
        x += pos.x_advance*scale + tracking
    if pen.parts:
        style = {k: attrs[k] for k in ("fill", "stroke", "stroke-width") if k in attrs}
        ET.SubElement(group, NS+"path", {"d": "".join(pen.parts), **style})
    return x


def _outline_label(node):
    attrs = node.attrib
    group = ET.Element(NS+"g", {k: v for k, v in attrs.items()
                               if k in ("id", "transform", "opacity") or k.startswith("data-")})
    group.set("aria-label", monolit.field_text(node))
    anchor = {"start": 0, "middle": .5, "end": 1}[attrs.get("text-anchor", "start")]
    y = float(attrs["y"])
    for span in node.findall(NS+"tspan"):
        x = float(span.get("x", attrs["x"]))
        y = float(span.get("y", y)) + float(span.get("dy", 0))
        line = ET.SubElement(group, NS+"g")
        end = x
        for text, run in _fragments(span, attrs):
            end = _draw_run(line, text, run, end, y)
        if anchor:
            line.set("transform", f"translate({(x-end)*anchor:.4f} 0)")
    return group


def outline(source):
    """Convert generated label nodes in place in a fresh tree, retaining layer order."""
    tree = ET.parse(source)
    root = tree.getroot()
    root.attrib.pop(monolit.MARKER, None)
    defs = root.find(NS+"defs")
    if defs is not None:
        for style in defs.findall(NS+'style[@id="monolit-fonts"]'):
            defs.remove(style)
    for layer in root.iter(NS+"g"):
        for i, node in enumerate(layer):
            if node.tag == NS+"text":
                layer[i] = _outline_label(node)
    return tree


def add_to_zip(archive: ZipFile, folder: Path, *, technical_sheet=False):
    pairs = [("corel_"+fmt, "curves_"+fmt) for fmt in ("4x3", "9x16")]
    if technical_sheet:
        pairs.append(("technical_sheet", "technical_sheet_curves"))
    for source, target in pairs:
        entry = ZipInfo(target+".svg")
        entry.compress_type = ZIP_DEFLATED
        with archive.open(entry, "w") as stream:
            outline(folder/(source+".svg")).write(stream, encoding="utf-8", xml_declaration=True)
