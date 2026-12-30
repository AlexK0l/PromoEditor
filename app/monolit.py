"""Self-contained ZUBRtrail typography for editable SVG and raster exports."""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED

from PIL import Image, ImageDraw, ImageFont

NS = "{http://www.w3.org/2000/svg}"
DIRECTORY = Path(__file__).parent / "fonts" / "monolit"
BODY = "Merriweather"
DISPLAY = "Roboto Slab"
FACES = {
    BODY: ("Merriweather-Regular.ttf", "400", "Merriweather-OFL.txt"),
    DISPLAY: ("RobotoSlab-Black.ttf", "900", "RobotoSlab-LICENSE.txt"),
}
MARKER = "data-promo-typography"
NAME = "ZUBRtrail"
# Match a distinct trade name. Never rewrite a URL, address or filename.
_NAME = re.compile(r"(?<![\w@./\\])zubr[ \t\u00a0\u202f-]*trail(?=\d|[^\w@/\\]|$)(?!\.\w)", re.I)


def spelling(text):
    return _NAME.sub(NAME, text)


def branded(brief):
    return any(_NAME.search(str(brief.get(key) or "")) for key in ("brand", "model"))


def canonical_brief(brief):
    """Normalize public copy before review. Leave uploads and technical IDs intact."""
    if not branded(brief):
        return brief

    def normalize(value):
        if isinstance(value, str):
            return spelling(value)
        if isinstance(value, list):
            return [normalize(item) for item in value]
        return value

    result = dict(brief)
    for key in ("brand", "model", "category", "slogan", "hero_claims", "benefits",
                "proof_points", "specs", "dimensions", "design_notes", "design_actions"):
        if key in brief:
            result[key] = normalize(brief[key])
    return result


def select(scene, copy):
    """Keep the original font selection for other manufacturers."""
    if branded(copy):
        scene.root.set(MARKER, "monolit")


def enabled(scene):
    return scene.root.get(MARKER) == "monolit"


@lru_cache(maxsize=128)
def face(family, size):
    return ImageFont.truetype(str(DIRECTORY / FACES[family][0]), size)


@dataclass(frozen=True)
class Run:
    text: str
    family: str
    size: float
    tracking: float = 0
    heavy: bool = False

    def width(self):
        if not self.tracking:
            return face(self.family, self.size).getlength(self.text)
        # Match the site's fractional .9em and letter spacing at raster precision.
        font = face(self.family, round(self.size*3))
        return font.getlength(self.text)/3 + len(self.text)*self.tracking*self.size


def runs(text, family, size):
    """Monolit .zt-name uses a compact heading and a bold prefix in body copy."""
    cursor = 0
    for match in _NAME.finditer(text):
        if match.group() != NAME:
            continue
        yield from plain_runs(text[cursor:match.start()], family, size)
        heading = family == DISPLAY
        em = round(size*.9, 2) if heading else size
        yield Run("ZUBR", family, em, -.02, True)
        yield Run("trail", family, em, -.045 if heading else -.02)
        cursor = match.end()
    yield from plain_runs(text[cursor:], family, size)


def plain_runs(text, family, size):
    # Roboto Slab 2.002 lacks the ruble and tenge signs.
    for part in (re.split(r"([₽₸])", text) if family == DISPLAY else [text]):
        if part:
            yield Run(part, BODY if part in ("₽", "₸") else family, size)


class Measure:
    def __init__(self, size, bold):
        self.family = DISPLAY if bold else BODY
        self.size = size

    def getlength(self, text):
        return sum(run.width() for run in runs(text, self.family, self.size))


def field_text(node):
    """Spaces separate wrapped lines, never fragments of a single word."""
    return " ".join(" ".join("".join(line.itertext()) for line in node.findall(NS+"tspan")).split())


def set_line(span, text, family, size, color):
    last = None
    for run in runs(text, family, size):
        if run.tracking:
            last = ET.SubElement(span, NS+"tspan", {
                "font-size": str(run.size), "letter-spacing": f"{run.tracking}em",
                "font-weight": "900" if run.heavy else FACES[family][1]})
            last.text = run.text
        elif run.family != family:
            # Match the weight of the surrounding price without editing the font.
            last = ET.SubElement(span, NS+"tspan", {"font-family": run.family,
                                 "font-weight": FACES[run.family][1], "stroke": color,
                                 "stroke-width": str(round(size*.044, 2))})
            last.text = run.text
        elif last is None:
            span.text = run.text
        else:
            last.tail = run.text


def embed(scene):
    """Browsers can use the two faces without network or system installation."""
    defs = scene.root.find(NS+"defs")
    rules = []
    for family, (filename, weight, license_name) in FACES.items():
        encoded = base64.b64encode((DIRECTORY / filename).read_bytes()).decode("ascii")
        rules.append(f'@font-face{{font-family:"{family}";font-weight:{weight};'
                     f'src:url("data:font/ttf;base64,{encoded}") format("truetype")}}')
        ET.SubElement(defs, NS+"metadata", {"id": "license-"+family.replace(" ", "-")}).text = (
            DIRECTORY / license_name).read_text(encoding="utf-8")
    ET.SubElement(defs, NS+"style", {"type": "text/css", "id": "monolit-fonts"}).text = "\n".join(rules)


def bundle(archive):
    for filename, _, license_name in FACES.values():
        for name in (filename, license_name):
            archive.write(DIRECTORY / name, "fonts/"+name, compress_type=ZIP_DEFLATED)


def separate_text(path):
    """Only our protected SVG uses absolute, untransformed lines above the artwork.

    CairoSVG cannot resolve embedded @font-face consistently on all hosts.
    Keep the exported SVG intact and typeset the raster with the same TTFs
    used in preflight, without installing fonts or changing fontconfig.
    """
    if isinstance(path, bytes):
        header = path[:1024]
    else:
        with path.open("rb") as stream:
            header = stream.read(1024)
    if b'data-promo-typography="monolit"' not in header:
        return None, []
    root = ET.fromstring(path) if isinstance(path, bytes) else ET.parse(path).getroot()
    if root.get(MARKER) != "monolit":
        return None, []
    defs = root.find(NS+"defs")
    defs.remove(defs.find(NS+'style[@id="monolit-fonts"]'))
    labels = []
    for group in root.findall(NS+"g"):
        for node in group.findall(NS+"text"):
            labels.append(node)
            group.remove(node)
    return ET.tostring(root, encoding="utf-8"), labels


def paint_text(image, labels):
    """Supersample one line at a time to keep the worker's memory bounded."""
    scale = 3
    anchors = {"start": 0, "middle": .5, "end": 1}
    for label in labels:
        size = int(label.get("font-size"))
        family = label.get("font-family")
        for span in label.findall(NS+"tspan"):
            parts = list(runs("".join(span.itertext()), family, size))
            widths = [run.width() for run in parts]
            width = sum(widths)
            x = float(span.get("x"))-width*anchors[label.get("text-anchor", "start")]
            y = float(span.get("y"))
            pad = max(3, size//3)
            left, top = int(x)-pad, int(y)-size-pad
            bounds = (round(width)+2*pad+2, size+3*pad+2)
            layer = Image.new("RGBA", tuple(v*scale for v in bounds))
            draw = ImageDraw.Draw(layer)
            for run, advance in zip(parts, widths):
                font = face(run.family, round(run.size*scale))
                stroke = (run.family != family or (run.heavy and family == BODY))
                fragments = run.text if run.tracking else (run.text,)
                for i, fragment in enumerate(fragments):
                    dx = 0 if i == 0 else (font.getlength(run.text[:i+1])-font.getlength(fragment)
                                           + i*run.tracking*run.size*scale)
                    draw.text(((x-left)*scale+dx, (y-top)*scale), fragment, font=font,
                              fill=label.get("fill"), anchor="ls",
                              stroke_width=round(run.size*scale*.022) if stroke else 0)
                x += advance
            small = layer.resize(bounds, Image.Resampling.LANCZOS)
            image.paste(small, (left, top), small)
