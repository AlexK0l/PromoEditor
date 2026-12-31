"""Regression for lost drawing and 10+7 facts in a paid customer ZIP.

The source ZIP had all specs in brief/verified_copy but EMPTY poster_copy
and no drawing SVG layer. These tests use synthetic artwork, never paid AI.
"""
import base64
import io
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw

from app.ai_exact_copy_render import poster_copy, verified_copy
from app.ai_technical_sheet import render_technical_sheet
from app import ai_exact_copy_template as pipeline


def _brief():
    return {
        "brand":"ZUBR TRAIL",
        "model":"ZubrTrail 500",
        "category":"ПОЛУПРИЦЕП-ЗЕРНОВОЗ",
        "slogan":"Алюминиевый зерновоз, который везёт больше в каждом рейсе",
        "price":"6527000","currency":"₽","vat":True,
        "specs":[
            ["Грузоподъёмность","44 т"],
            ["Полная масса","52,5 т"],
            ["Собственный вес","8,3 т"],
            ["Объём кузова","55 м³"],
            ["Кузов","Высокопрочный алюминиевый сплав"],
            ["Оси","4 оси SAF Intra CD, нагрузка 9 т"],
            ["Тормоза","Дисковые"],
            ["Тормозная система","WABCO TEBS-E"],
            ["Колёса","Легкосплавные литые диски"],
            ["Гидроцилиндр","ATLANT, до 250 бар"],
        ],
        "dimensions":[
            ["Длина","12 360 мм"],
            ["Ширина","2 550 мм"],
            ["Высота","до 3 650 мм"],
            ["Высота задней части","3 500 мм"],
            ["Высота ССУ","1 150 мм"],
            ["Межосевое расстояние","1 310 × 3 мм"],
            ["Колея задней тележки","2 040 мм"],
        ],
        "hero_claims":["Легче на 2,5 т","Больше полезной нагрузки"],
        "phones":["+7 (951) 704-30-42","+7 (951) 704-29-95"],
        "benefits":[],"proof_points":[],"show_roi":False,
        "accent":"#E31B26","style":"industrial",
    }


def _drawing():
    im=Image.new("RGB",(800,580),"white")
    artist=ImageDraw.Draw(im)
    artist.rectangle((50,80,720,430),outline="black",width=4)
    artist.line((55,477,725,477),fill="black",width=3)
    artist.text((70,500),"12360",fill="black")
    buffer=io.BytesIO()
    im.save(buffer,format="PNG")
    return buffer.getvalue()


def test_customer_sources_always_keep_approved_key_technical_facts():
    copy=poster_copy(_brief())
    full=verified_copy(_brief())
    assert len(full["specs"])==10
    assert len(full["dimensions"])==7
    assert len(copy["specs"])==3
    assert len(copy["dimensions"])==2
    assert "Грузоподъёмность: 44 т" in copy["specs"]
    assert "Объём кузова: 55 м³" in copy["specs"]
    assert "Длина: 12 360 мм" in copy["dimensions"]
    assert "Ширина: 2 550 мм" in copy["dimensions"]


def test_full_technical_page_contains_original_drawing_and_17_exact_fact_layers():
    drawing=_drawing()
    svg=render_technical_sheet(_brief(),drawing)
    root=ET.fromstring(svg)
    facts=[el for el in root.iter()
           if el.get("data-verified-role") in ("specs","dimensions")]
    assert len(facts)==17
    actual=[el.get("data-exact-copy") for el in facts]
    expected=verified_copy(_brief())
    assert actual[:10]==expected["specs"]
    assert actual[10:]==expected["dimensions"]
    assert all(el.tag.endswith("text") for el in facts)
    assert all(not value.endswith("…") for value in actual)
    sources=[el for el in root.iter()
             if el.get("data-source")=="original-customer-drawing"]
    assert len(sources)==1
    assert any("data:image/jpeg;base64," in value
               for value in sources[0].attrib.values())
    assert svg.startswith(b"<?xml")
    # Exported technical sheet must be rasterizable as a real user image.
    import cairosvg
    preview=cairosvg.svg2png(bytestring=svg,output_width=540)
    with Image.open(io.BytesIO(preview)) as image:
        assert image.size==(540,960)
        assert image.getbbox() is not None


def test_paid_image_creation_uses_uploaded_drawing_as_reference(monkeypatch,tmp_path):
    """The original source image is actually passed to Images, not only ZIP."""
    drawing=_drawing()
    image_buffer=io.BytesIO()
    Image.new("RGB",(1536,1024),"white").save(image_buffer,format="PNG")
    from types import SimpleNamespace
    seen=[]
    class Images:
        def edit(self,**kwargs):
            seen.append(kwargs)
            assert len(kwargs["image"])==2
            assert kwargs["image"][0].name=="01_selected_rebranded_trailer.png"
            assert kwargs["image"][1].name=="02_customer_engineering_drawing.png"
            assert "engineering drawing" in kwargs["prompt"]
            dims=(1536,1024) if kwargs["size"]=="1536x1024" else (1024,1536)
            buf=io.BytesIO()
            Image.new("RGB",dims,"white").save(buf,format="PNG")
            return SimpleNamespace(data=[
                SimpleNamespace(b64_json=base64.b64encode(buf.getvalue()).decode())
            ])
    monkeypatch.setattr(
        pipeline,"client",
        lambda:SimpleNamespace(images=Images()),
    )
    result=pipeline.generate_templates(
        _brief(),_drawing(),drawing=drawing,reference=None,
        model="gpt-image-2.5-flare",quality="medium",folder=tmp_path,
    )
    assert len(seen)==2
    for image in result.values():
        image.close()


def test_repair_using_customer_zip_actual_failed_geometry_never_drops_all_tth():
    """Real 4:3 / 9:16 geometry extracted from the uploaded failed promo ZIP."""
    from app.ai_exact_copy_render import ALL_SLOTS, FORMATS, validate_slots
    empty={"x":20,"y":20,"w":40,"h":30}
    boxes={
        "4x3":{
            "brand":(170,25,180,60),"model":(370,25,230,72),
            "category":(70,90,290,60),"slogan":(36,880,762,60),
            "specs":(310,790,260,145),"claims":(20,790,270,145),
            "price":(610,40,180,110),"phones":(808,788,158,196),
            "roi":(20,950,760,35),"product":(75,180,700,550),
        },
        "9x16":{
            "brand":(320,20,280,55),"model":(640,20,310,55),
            "category":(20,20,291,55),"slogan":(20,106,900,60),
            "specs":(20,600,960,90),"claims":(20,840,390,135),
            "price":(740,840,220,110),"phones":(430,840,280,135),
            "roi":(20,735,650,55),"product":(0,195,950,400),
        },
    }
    raw={}
    for fmt in FORMATS:
        raw[fmt]={role:dict(empty) for role in ALL_SLOTS}
        for role,rect in boxes[fmt].items():
            raw[fmt][role]=dict(zip(("x","y","w","h"),rect))
    planned=poster_copy(_brief())
    fixed,chosen=pipeline._fit_layout_with_adaptive_copy(
        raw,planned,protect_product=True)
    # The exact uploaded paid layout MUST be recoverable locally, without
    # buying another image. Merely failing loudly is insufficient here.
    assert chosen["specs"], "Customer ZIP previously printed zero specs"
    assert chosen["dimensions"], "Customer ZIP printed zero dimensions"
    assert validate_slots(fixed,chosen)==fixed


def test_main_paid_zip_includes_user_drawing_and_full_technical_sheet(
        monkeypatch,tmp_path):
    """Test ZIP integration with mocked paid artwork and actual SVG raster."""
    import json
    import zipfile
    from app import main
    monkeypatch.setenv("PROMO_DATA_DIR",str(tmp_path))
    monkeypatch.setattr(main,"STORAGE",tmp_path)
    monkeypatch.setattr(main,"cached_rebrand_photo",lambda folder:None)
    monkeypatch.setattr(main,"check_paid_capacity",lambda *args:None)
    changed=_drawing()
    source=_drawing()
    def rebrand(brief,raw,**kwargs):
        assert raw==source
        return changed
    monkeypatch.setattr(main,"rebrand_selected_photo",rebrand)
    def mock_render(brief,raw,*,logo,drawing,reference,
                    model,quality,output_dir=None,**kwargs):
        assert drawing==source
        artworks={
            fmt:Image.new("RGB",(1440,1080) if fmt=="4x3"
                          else (1080,1920),"white")
            for fmt in ("4x3","9x16")
        }
        return {
            "artwork":artworks,
            "svg":{fmt:b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
                   for fmt in artworks},
            "png":{fmt:_drawing() for fmt in artworks},
            "jpeg":{fmt:b"MOCK_JPEG" for fmt in artworks},
            "layout":{},"typography":{},
            "verified_copy":verified_copy(brief),
            "poster_copy":poster_copy(brief),
            "cache_dir":tmp_path/"none",
        }
    monkeypatch.setattr(main,"generate_exact_typography_posters",mock_render)
    result=main._exact_typography_posters_sync(
        _brief(),source,None,source,None,
        "gpt-image-2.5-flare","medium")
    assert result["drawing_used"] is True
    assert result["technical_sheet"]["drawing_used"] is True
    assert result["technical_sheet"]["png"].endswith("/technical_sheet.png")
    assert result["technical_sheet"]["svg"].endswith("/technical_sheet.svg")
    folder=tmp_path/result["job_id"]
    with zipfile.ZipFile(folder/"ai_typographic_posters.zip") as z:
        required={"technical_sheet.svg","technical_sheet_curves.svg","technical_sheet.png",
                  "technical_sheet.jpg","originals/drawing_preview.png"}
        assert required.issubset(z.namelist())
        assert z.read("originals/drawing_preview.png")==source
        assert z.read("technical_sheet.png").startswith(bytes([137,80,78,71]))
        root=ET.fromstring(z.read("technical_sheet.svg"))
        facts=[el for el in root.iter()
               if el.get("data-verified-role") in ("specs","dimensions")]
        assert len(facts)==17
        curved=ET.fromstring(z.read("technical_sheet_curves.svg"))
        assert not curved.findall(".//{*}text")
        for field in facts:
            group=curved.find(f".//{{*}}g[@id='{field.get('id')}']")
            assert group is not None and group.findall(".//{*}path")
            assert group.get("data-exact-copy")==field.get("data-exact-copy")
        assert len(json.loads(z.read("verified_copy.json"))["specs"])==10
        assert len(json.loads(z.read("verified_copy.json"))["dimensions"])==7


def test_paid_artwork_cache_is_not_deleted_when_paid_zip_finishes(tmp_path):
    """Successful paid completion must not discard images the user paid for."""
    cache=tmp_path/"paid"
    cache.mkdir()
    (cache/"4x3.png").write_bytes(_drawing())
    (cache/"9x16.png").write_bytes(_drawing())
    pipeline.consume_paid_template_cache(cache)
    assert (cache/"4x3.png").is_file()
    assert (cache/"9x16.png").is_file()
    assert cache.is_dir()
