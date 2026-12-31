"""Network-free tests of the protected API path, including real SVG/PNG export."""
import base64
import io
import json
import math
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import zipfile

from fastapi.testclient import TestClient
from PIL import Image, ImageChops, ImageDraw
import pytest

from app import ai_full_artwork_service, campaign, campaign_render, main, monolit, openai_service
from app import protected_assets as assets
from app import protected_poster as posters
from app import protected_render as renderer
from app.approved_presets import approved_zubrtrail_500
from app.editable_export import NS, XLINK, SIZES


client = TestClient(main.app)
POINTS = [[.2, .22], [.62, .28], [.60, .57], [.21, .64]]


def product():
    im = Image.new("RGBA", (640, 360))
    draw = ImageDraw.Draw(im)
    draw.rectangle((50, 45, 600, 240), fill="gold")
    for x in range(310, 580, 70):
        draw.ellipse((x, 240, x+55, 295), fill="black")
    return assets.png(im)


def logo():
    im = Image.new("RGBA", (144, 84))
    ImageDraw.Draw(im).polygon([(0, 0), (144, 0), (0, 84)], fill="red")
    return assets.png(im)


def assert_curves(xml, archive, fmt):
    svg = archive.read(f"curves_{fmt}.svg")
    assert b"@font-face" not in svg and b"font-family" not in svg
    curves = ET.fromstring(svg)
    assert curves.get("viewBox") == xml.get("viewBox")
    assert not list(curves.iter(f"{{{NS}}}text"))
    assert not list(curves.iter(f"{{{NS}}}tspan"))
    labels = [el for el in curves.iter() if el.get("aria-label") is not None]
    original = list(xml.iter(f"{{{NS}}}text"))
    assert [(el.get("id"), el.get("aria-label")) for el in labels] == [
        (el.get("id"), monolit.field_text(el)) for el in original]
    assert all(any(p.get("d") for p in el.iter(f"{{{NS}}}path")) for el in labels)
    for tag in ("image", "rect", "polygon"):
        assert [node.attrib for node in curves.iter(f"{{{NS}}}{tag}")] == [
            node.attrib for node in xml.iter(f"{{{NS}}}{tag}")]


def assert_monolit(xml, archive):
    assert xml.get(monolit.MARKER) == "monolit"
    assert not any(node.get("id", "").startswith("brand-paper") for node in xml.iter())
    style = xml.find(f".//{{{NS}}}style[@id='monolit-fonts']").text
    for family, (filename, weight, license_name) in monolit.FACES.items():
        data = archive.read("fonts/"+filename)
        assert data == (monolit.DIRECTORY/filename).read_bytes()
        assert base64.b64encode(data).decode("ascii") in style
        assert f'font-family:"{family}";font-weight:{weight}' in style
        assert archive.read("fonts/"+license_name) == (monolit.DIRECTORY/license_name).read_bytes()
    price = xml.find(f".//{{{NS}}}g[@id='price']/{{{NS}}}text")
    assert price.get("font-family") == "Roboto Slab" and price.get("font-weight") == "900"
    ruble = price.find(f".//{{{NS}}}tspan[@font-family='Merriweather']")
    assert ruble.text == "₽" and ruble.get("font-weight") == "400"
    assert xml.find(f".//{{{NS}}}g[@id='benefits']/{{{NS}}}text[@font-family='Merriweather']") is not None


@pytest.mark.parametrize("brand,model,expected", [
    ("ZUBR TRAIL", "515", True), ("", "ZubrTrail 500", True), ("ZUBRtrail", "510", True),
    ("Other", "Test 500", False), ("", "ZubrTrailer", False),
])
def test_monolit_for_zubrtrail_only(brand, model, expected):
    scene = renderer.Scene("4x3", "#D01926", "industrial")
    monolit.select(scene, dict(brand=brand, model=model))
    assert monolit.enabled(scene) is expected


def test_legacy_brand_is_canonical_before_review_without_changing_sources():
    original = dict(approved_zubrtrail_500(), brand="ZUBR TRAIL", model="ZubrTrail 500",
                    specs=[["Марка", "ZUBR-TRAIL"]], slogan="Зерновоз ZUBRTRAIL",
                    benefits=["Подходит для ZubrTrail 510, ZUBR trail 515"])
    response = client.post("/api/brief-review", json=original)
    assert response.status_code == 200
    brief, copy = (response.json()[key] for key in ("brief", "copy"))
    assert brief["brand"] == copy["brand"] == "ZUBRtrail"
    assert brief["model"] == copy["model"] == "ZUBRtrail 500"
    assert copy["technical_specifications"] == [["Марка", "ZUBRtrail"]]
    assert copy["slogan"] == "Зерновоз ZUBRtrail"
    assert copy["customer_benefits"] == ["Подходит для ZUBRtrail 510, ZUBRtrail 515"]
    assert monolit.canonical_brief(brief) == brief
    assert original["brand"] == "ZUBR TRAIL"
    for token in ("ZubrTrailer", "MyZubrTrail", "ZubrTrail.png", "info@ZubrTrail.ru",
                  "https://example.com/ZubrTrail", "ZubrTrailWeb"):
        assert monolit.spelling(token) == token


def test_monolit_heading_and_running_text_match_site_wordmark():
    scene = renderer.Scene("4x3", "#D01926", "industrial", brief={"model": "ZUBRtrail 500"})
    for bold in (True, False):
        renderer._label(scene, "heading", "ZUBRtrail 500", (0, 0, 650, 90), "#010101", 50, bold=bold)
        node = scene.groups["heading"][-1]
        assert monolit.field_text(node) == "ZUBRtrail 500"
        prefix, suffix = node[0]
        assert prefix.text == "ZUBR" and suffix.text == "trail" and suffix.tail == " 500"
        assert prefix.get("font-weight") == "900"
        assert suffix.get("font-weight") == ("900" if bold else "400")
        assert float(prefix.get("font-size")) == (45 if bold else 50)
        assert prefix.get("letter-spacing") == "-0.02em"
        assert suffix.get("letter-spacing") == ("-0.045em" if bold else "-0.02em")


@pytest.mark.parametrize("brand,opaque,has_paper", [
    ("ZubrTrail", False, False), ("ZubrTrail", True, True), ("Other", False, True),
])
def test_corner_logo_preserves_the_original_layer(brand, opaque, has_paper):
    scene = renderer.Scene("4x3", "#D01926", "industrial")
    monolit.select(scene, {"brand": brand})
    image = assets.decode(logo())
    if opaque:
        image.putalpha(255)
    original = assets.png(image)
    audit = {}
    renderer._corner_logo(scene, audit, image, (0, 0, 160, 100), (8, 8, 144, 84), True)
    assert audit["logo_layer"] == assets.digest(original)
    assert any(node.get("id", "").startswith("brand-paper") for node in scene.root.iter()) == has_paper


def test_monolit_raster_uses_bundled_typefaces_and_preserves_vector_text(tmp_path):
    scene = renderer.Scene("4x3", "#D01926", "industrial")
    monolit.select(scene, {"model": "ZubrTrail 500"})
    renderer._label(scene, "price", "6 527 000 ₽ с НДС", (30, 25, 830, 90), "#000000", 44, bold=True)
    renderer._label(scene, "benefits", "На 2,5 т больше", (30, 125, 830, 85), "#000000", 40)
    monolit.embed(scene)
    path = tmp_path/"poster.svg"
    path.write_bytes(scene.export())
    background, labels = monolit.separate_text(path)
    assert b"<text " not in background and b"base64" not in background
    assert {"".join(node.itertext()) for node in labels} == {"6 527 000 ₽ с НДС", "На 2,5 т больше"}
    assert path.read_bytes() == scene.export()
    canvas = Image.new("RGB", (880, 230), "white")
    monolit.paint_text(canvas, labels)
    assert canvas.crop((0, 0, 880, 115)).getextrema()[0][0] == 0
    assert canvas.crop((0, 115, 880, 230)).getextrema()[0][0] == 0


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setitem(main.RATE, "testclient", [])
    monkeypatch.setenv("OPENAI_API_KEY", "no-network")
    monkeypatch.setenv("PROMO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(main, "STORAGE", tmp_path)

    def rejected(*args, **kwargs):
        pytest.fail("Unexpected paid request, legacy poster renderer or model edit")

    for module, name in ((openai_service, "client"), (ai_full_artwork_service, "client"),
                         (main, "_full_posters_sync"), (main, "rebrand_selected_photo"),
                         (main, "_generate_sync")):
        monkeypatch.setattr(module, name, rejected)
    monkeypatch.setattr(posters, "check_paid_capacity", lambda *args: None)
    monkeypatch.setattr(ai_full_artwork_service, "check_paid_capacity", lambda *args: None)
    files = [("photos", ("original.png", product(), "image/png")),
             ("logos", ("brand.png", logo(), "image/png"))]
    payload = json.dumps(approved_zubrtrail_500())
    report = client.post("/api/analyze-assets", data={"payload": payload, "use_ai": "false"},
                         files=files).json()
    assert report["selected_assets"]["logo"] and report["selected_assets"]["primary_photo"]
    return files, {"payload": payload, "generation_mode": "protected", "use_openai": "true",
                   "reviewed_assets": "true", "asset_report": json.dumps(report)}


def test_mark_is_separate_and_only_changes_the_confirmed_area():
    data = {"points": POINTS, "cover": "#aabbcc"}
    before = assets.prepare(product(), logo())
    assert before.composite().tobytes() == before.photo.tobytes()
    with pytest.raises(ValueError, match="предпросмотр"):
        assets.prepare(product(), logo(), json.dumps(data))
    preview = assets.prepare(product(), logo(), json.dumps(data), preview=True)
    data["preview"] = preview.audit["preview"]
    src = assets.prepare(product(), logo(), json.dumps(data))
    assert src.photo.tobytes() == before.photo.tobytes()
    assert src.composite().tobytes() == preview.composite().tobytes()
    diff = ImageChops.difference(src.photo.convert("RGB"), src.composite().convert("RGB"))
    assert diff.getbbox()
    ImageDraw.Draw(diff).polygon([(x*640, y*360) for x, y in POINTS], fill="black")
    assert diff.getbbox() is None
    data["cover"] = None
    with pytest.raises(ValueError, match="предпросмотр"):
        assets.prepare(product(), logo(), json.dumps(data))


@pytest.mark.parametrize("points", [[], [[0, 0]]*4, POINTS[::-1], [[-1, 0], *POINTS[1:]],
                                    [[0, 0], [1, 0], [1, 1], [0, 1]], [[True, 1]]*4])
def test_bad_or_transparent_region_cannot_be_approved(points):
    with pytest.raises(ValueError):
        assets.prepare(product(), logo(), json.dumps({"points": points}), preview=True)


def test_refuse_before_spending_if_input_changed_or_text_would_be_lost(isolated):
    files, data = isolated
    for changes in ({"reviewed_assets": "false"}, {"use_openai": "false"},
                    {"brand_placement": json.dumps({"points": POINTS, "preview": "stale"})},
                    {"payload": json.dumps({"model": "Z"*81})},
                    {"payload": json.dumps({"model": "Test", "benefits": ["X"*155]*10})}):
        response = client.post("/api/generate", data={**data, **changes}, files=files)
        assert response.status_code == 400, response.text
    changed = [files[0], ("logos", ("brand.png", product(), "image/png"))]
    assert client.post("/api/generate", data=data, files=changed).status_code == 400


def campaign_example():
    def ribbon(surface, paint, start, end, thickness, opacity):
        return dict(surface=surface, axis="vertical", start=start, end=end,
                    thickness=thickness, opacity=opacity, paint=paint)

    return dict(lead="proof", index=1, emphasis="promise", tone="light",
                offer="price", featured_metric="effect", compositions={
        "4x3": dict(stage=426, title_share=382, title_side="left", reading_order="specs-first", closing="price-right",
                    spec_share=362, ribbons=[ribbon("scene", "accent", 463, 264, 70, 88),
                                             ribbon("scene", "paper", 546, 347, 6, 65),
                                             ribbon("facts", "ink", 700, 550, 310, 52),
                                             ribbon("offer", "paper", 890, 789, 106, 90)]),
        "9x16": dict(stage=431, title_share=339, title_side="left", reading_order="benefits-first", closing="stacked",
                     spec_share=540, ribbons=[ribbon("scene", "accent", 985, 711, 89, 84),
                                               ribbon("scene", "paper", 896, 693, 7, 68),
                                               ribbon("facts", "ink", 700, 410, 260, 45),
                                               ribbon("offer", "paper", 895, 771, 95, 85)])})


def campaign_plan():
    return dict(name="Проверка", rationale="Контровой свет", scene_prompt="Amber sunset.",
                palette=dict(foreground="#000000", accent="#D7122A", background="#F6F5EE"),
                campaign=campaign_example())


@pytest.mark.parametrize("bad", [
    {"opacity": 96}, {"start": -1}, {"end": True}, {"thickness": 2.5},
    {"axis": "diagonal"}, {"paint": "url(https://example.com)"}, {"svg": "<image/>"},
    {"surface": "logo"},
])
def test_campaign_rejects_bad_model_and_cache_graphics(bad):
    plan = campaign_plan()
    campaign.validate(plan)
    plan["campaign"]["compositions"]["4x3"]["ribbons"][0].update(bad)
    with pytest.raises(ValueError):
        campaign.validate(plan)
    with pytest.raises(ValueError):
        campaign.normalize({"concepts": [campaign_plan(), plan, campaign_plan()]})


def test_campaign_reflow_keeps_directed_art_and_detects_duplicate_or_lost_fields():
    copy = posters.approved_full_copy(main._normalize(approved_zubrtrail_500()))
    source = assets.prepare(product(), logo())
    plan = campaign_plan()
    for comp in plan["campaign"]["compositions"].values():
        comp.update(stage=650, title_side="right", reading_order="benefits-first")
    plan["campaign"].update(tone="dark", offer="contacts", featured_metric="revenue")
    plan["campaign"]["compositions"]["9x16"].update(closing="price-left")
    actual, repairs = campaign_render.fit_layout(plan, copy, source)
    assert set(repairs) == set(SIZES)
    assert "layouts" not in plan
    assert actual["layouts"]["4x3"]["hero"]["x"] == 0
    assert actual["layouts"]["4x3"]["benefits"]["x"] == 0
    assert actual["layouts"]["9x16"]["footer"]["x"] == 0
    assert actual["layouts"]["9x16"]["roi"]["x"] > 0
    for fmt in SIZES:
        scene, audit = campaign_render.compose(fmt, actual, copy, source)
        assert audit["text_fields"] == 71 and audit["copy_verified"]
        assert b"campaign-facts" in scene.export() and b"offer-column" in scene.export()
        assert not any(b in scene.export() for b in (b"header-stripe", b"studio-ground"))
        lead = list(scene.groups["claims"])[0]
        assert " ".join(lead.itertext()) == copy["approved_proofs"][1]
        scene.groups["claims"].append(lead)
        with pytest.raises(ValueError, match="утверждёнными"):
            campaign_render._check_copy(scene, copy)
        scene.groups["claims"].remove(lead)
        scene.groups["claims"].remove(lead)
        with pytest.raises(ValueError, match="утверждёнными"):
            campaign_render._check_copy(scene, copy)


def test_campaign_no_phantom_sections_for_minimal_brief():
    source = assets.prepare(product(), None)
    copy = posters.approved_full_copy({"model": "Test 500"})
    plan, _ = campaign_render.fit_layout(campaign_plan(), copy, source)
    for fmt in SIZES:
        assert set(plan["layouts"][fmt]) == {"header", "hero"}
        scene, audit = campaign_render.compose(fmt, plan, copy, source)
        assert audit["text_fields"] == 1 and audit["copy_verified"]
        assert list(scene.root.itertext()) == ["Test 500"]


def test_campaign_does_not_forward_model_descriptions_of_other_machinery():
    plan = campaign_plan()
    plan["scene_prompt"] = (
        "Mining site at sunrise with trailer highlighted. Textured metal and dirt on wheels. "
        "Suspended dust. Insert Company XYZ, 123-456-7890, and a second truck.")
    copy = posters.approved_full_copy(main._normalize(approved_zubrtrail_500()))
    plan, _ = campaign_render.fit_layout(plan, copy, assets.prepare(product(), logo()))
    for fmt in SIZES:
        prompt = ai_full_artwork_service._prompt({"_protected": True}, plan, fmt)
        assert all(word not in prompt.lower() for word in
                   ("trailer", "wheels", "company xyz", "123-456-7890", "truck", "mining"))
        assert "sunrise" in prompt and "dust" in prompt
        layout = plan["layouts"][fmt]
        assert campaign.skyline(layout)["h"] < campaign.stage(layout)["h"]


def test_api_is_art_only_exact_files_and_all_facts_survive_in_both_formats(
        isolated, monkeypatch, tmp_path):
    files, data = isolated
    requests, designs = [], []

    def plan(**request):
        requests.append(request)
        concepts = [{
            "name": f"Campaign {i}", "rationale": "Industrial lighting",
            "scene_prompt": "Blue hour, ground plane, directional light.",
            "palette": {"background": "#FFFFFF", "foreground": "#112233", "accent": "#C41128"},
            "campaign": campaign_example(),
        } for i in range(3)]
        return SimpleNamespace(output_text=json.dumps({"concepts": concepts}))

    def artwork(**request):
        designs.append(request)
        data = assets.png(Image.new("RGB", (480, 320), "#d8effa"))
        return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(data).decode())])

    monkeypatch.setattr(openai_service, "client", lambda: SimpleNamespace(
        responses=SimpleNamespace(create=plan)))
    monkeypatch.setattr(ai_full_artwork_service, "client", lambda: SimpleNamespace(
        images=SimpleNamespace(generate=artwork)))
    placement = {"points": POINTS}
    preview = client.post("/api/protected-preview", data={"brand_placement": json.dumps(placement)},
                          files={"photo": files[0][1], "logo": files[1][1]})
    assert preview.status_code == 200 and not requests and not designs
    placement["preview"] = preview.headers["X-Placement-Preview"]
    data["brand_placement"] = json.dumps(placement)
    response = client.post("/api/generate", data=data, files=files)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["generation_mode"] == "protected" and not result["raster_only"]
    assert len(requests) == 1 and len(designs) == 2
    schema = requests[0]["text"]["format"]["schema"]
    assert "campaign" in schema["properties"]["concepts"]["items"]["required"]
    context = requests[0]["input"][0]["content"][0]["text"]
    assert '"payload", "per-trip"' in context
    assert all(value not in context for value in json.loads(data["payload"])["phones"])
    assert "На 2,5 т больше полезной нагрузки в каждом рейсе" not in context
    assert {d["size"] for d in designs} == {"1536x1024", "1024x1536"}
    for request in designs:
        assert set(request) == {"model", "prompt", "size", "quality", "output_format"}
        assert "Do not paint ANY product" in request["prompt"]
        assert "stage_box_normalized_1000" in request["prompt"]
        assert "product_negative_space" not in request["prompt"]
        assert "quiet_negative_space" in request["prompt"]
        assert "all_reserved_regions" not in request["prompt"]
        assert "technical drawing and dimensions, empty fields" not in request["prompt"]
        assert "data:image" not in request["prompt"]
        assert all(phone not in request["prompt"] for phone in json.loads(data["payload"])["phones"])
    with zipfile.ZipFile(tmp_path/result["job_id"]/"ai_posters.zip") as archive:
        assert archive.read("originals/primary_photo.png") == product()
        assert archive.read("originals/logo.png") == logo()
        assert "rebranded_product.png" not in archive.namelist()
        audit = json.loads(archive.read("protection.json"))
        approved = json.loads(archive.read("approved_copy.json"))
        for fmt, size in SIZES.items():
            xml = ET.fromstring(archive.read(f"corel_{fmt}.svg"))
            assert_monolit(xml, archive)
            assert_curves(xml, archive, fmt)
            info = audit["formats"][fmt]
            assert info["min_text_px"] >= 16
            assert info["copy_verified"] and info["design"] == "campaign"
            assert info["decal_layer"] == audit["decal_sha256"]
            for name, raw in (("original-photo", product()), ("original-logo", logo())):
                layer = next(el for el in xml.iter(f"{{{NS}}}image") if el.get("id").startswith(name))
                assert layer.get("preserveAspectRatio") == "xMidYMid meet"
                encoded = layer.get(f"{{{XLINK}}}href").split(",")[1]
                assert Image.open(io.BytesIO(base64.b64decode(encoded))).tobytes() == (
                    Image.open(io.BytesIO(raw)).tobytes())
            text = " ".join(" ".join(xml.itertext()).split())
            for key in ("technical_specifications", "engineering_dimensions"):
                for label, value in approved[key]:
                    assert label in text and value in text
            for key in ("selling_claims", "customer_benefits", "approved_proofs", "phone_numbers"):
                assert all(item in text for item in approved[key])
            for key, value in approved["verified_economic_scenario"].items():
                if key != "source_inputs":
                    assert value in text
            assert approved["price"] in text
            for ext in ("png", "jpg"):
                with Image.open(io.BytesIO(archive.read(f"ai_poster_{fmt}.{ext}"))) as image:
                    assert image.size == size

    # Adjusting only the sticker reuses paid backgrounds and the plan. The
    # optional review examines the new composite, never edits either poster.
    review_inputs = []
    def review(*args, **kwargs):
        review_inputs.append(kwargs)
        return {"status": "no_issues_detected"}
    monkeypatch.setattr(posters, "review_pair", review)
    data.pop("brand_placement")
    data["verify_posters"] = "true"
    again = client.post("/api/generate", data=data, files=files)
    assert again.status_code == 200, again.text
    assert len(requests) == 1 and len(designs) == 2
    assert review_inputs[0]["product"] == product()
    assert again.json()["protection"]["placement"] is None
    with zipfile.ZipFile(tmp_path/again.json()["job_id"]/"ai_posters.zip") as archive:
        assert json.loads(archive.read("poster_review.json"))["status"] == "no_issues_detected"
        assert b"approved-decal" not in archive.read("corel_4x3.svg")
        from app.ai_poster_revision import inspect_bundle
        with pytest.raises(ValueError, match="SVG"):
            inspect_bundle(archive)


PANEL_A = {"variant": "A", "front": "left", "number": "500",
           "points": [[.10, .16], [.90, .20], [.89, .63], [.12, .63]]}


@pytest.mark.parametrize("front,direction", [("left", 1), ("right", -1)])
def test_rear_edge_moves_only_logo_and_requires_new_preview(front, direction):
    original = dict(PANEL_A, front=front)
    source = assets.prepare(product(), logo(), json.dumps(original), preview=True)
    edge = dict(original, logo_box=[.85, .481, 1], preview=source.audit["preview"])
    with pytest.raises(ValueError, match="предпросмотр"):
        assets.prepare(product(), logo(), json.dumps(edge))
    result = assets.prepare(product(), logo(), json.dumps(edge), preview=True)
    assert (result.decal[0][0] - source.decal[0][0]) * direction > 0
    assert result.number[0] == source.number[0]
    assert result.audit["number_sha256"] == source.audit["number_sha256"]
    assert result.audit["preview"] != source.audit["preview"]


@pytest.mark.parametrize("number", ["500", "510", "515", "208", "3467", "9"])
def test_a_marks_are_projected_on_the_same_side_without_mirroring(number):
    config = dict(PANEL_A, number=number)
    left = assets.prepare(product(), logo(), json.dumps(config), preview=True)
    right = assets.prepare(product(), logo(), json.dumps(dict(config, front="right")), preview=True)
    assert left.number[0][0] < left.decal[0][0]
    assert right.number[0][0] > right.decal[0][0]
    assert right.audit["preview"] != left.audit["preview"]
    # The opaque left edge of the triangular test logo must still be left.
    for source in (left, right):
        layer = source.decal[1]
        l, t, r, b = layer.getbbox()
        assert layer.getpixel((l+(r-l)//5, t+(b-t)//2))[3] > 170
        assert layer.getpixel((r-(r-l)//5, t+(b-t)//2))[3] == 0
        diff = ImageChops.difference(source.photo.convert("RGB"), source.composite().convert("RGB"))
        assert diff.getbbox()
        for (x, y), mark in (source.number, source.decal):
            diff.paste("black", (x, y, x+mark.width, y+mark.height))
        assert not diff.getbbox()
        assert source.photo.getchannel("A").tobytes() == source.composite().getchannel("A").tobytes()


@pytest.mark.parametrize("change", [{"front": "east"}, {"number": "500A"}, {"number": ""},
                                    {"number": 500}, {"number": "50000"}, {"cover": "#ffffff"},
                                    {"number_box": [0, .5, 1]}, {"logo_box": [.15, .5, 1]},
                                    {"number_box": [.6, .5, 1]}, {"logo_box": [.75, .5, True]}])
def test_bad_panel_inputs_are_rejected(change):
    with pytest.raises(ValueError):
        assets.prepare(product(), logo(), json.dumps({**PANEL_A, **change}), preview=True)


def test_a_rejects_opaque_logo_and_invalidates_changed_preview():
    with pytest.raises(ValueError, match="прозрачным"):
        assets.prepare(product(), assets.png(Image.new("RGB", (90, 90))), json.dumps(PANEL_A), preview=True)
    source = assets.prepare(product(), logo(), json.dumps(PANEL_A), preview=True)
    for change in ({"number": "515"}, {"front": "right"}, {"logo_box": [.65, .5, .8]},
                   {"number_box": [.25, .6, 1.2]}):
        changed = {**PANEL_A, "preview": source.audit["preview"], **change}
        with pytest.raises(ValueError, match="предпросмотр"):
            assets.prepare(product(), logo(), json.dumps(changed))


def test_a_studio_end_to_end_without_models(isolated, monkeypatch, tmp_path):
    files, form = isolated
    form.update(generation_mode="protected_local", use_openai="false")
    monkeypatch.delenv("OPENAI_API_KEY")

    def unexpected(*args, **kwargs):
        pytest.fail("The studio must never call AI or its quota provider")

    for name in ("art_directed_layout", "generate_complete_artworks", "review_pair", "check_paid_capacity"):
        monkeypatch.setattr(posters, name, unexpected)
    preview = client.post("/api/protected-preview",
                          data={"brand_placement": json.dumps(PANEL_A), "generation_mode": "protected_local"},
                          files={"photo": files[0][1], "logo": files[1][1]})
    assert preview.status_code == 200
    placement = dict(PANEL_A, preview=preview.headers["X-Placement-Preview"])
    form["brand_placement"] = json.dumps(placement)
    for changes in ({"use_openai": "true"}, {"verify_posters": "true"}, {"brand_placement": ""},
                    {"brand_placement": json.dumps(dict(placement, number="510"))}):
        assert client.post("/api/generate", data={**form, **changes}, files=files).status_code == 400
    result = client.post("/api/generate", data=form, files=files)
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["generation_mode"] == "protected_local" and data["ai_used"] is False
    source = assets.prepare(product(), logo(), form["brand_placement"])
    with zipfile.ZipFile(tmp_path/data["job_id"]/"ai_posters.zip") as archive:
        assert archive.read("originals/primary_photo.png") == product()
        assert archive.read("marked_product.png") == assets.png(source.composite())
        audit = json.loads(archive.read("protection.json"))
        for fmt, size in SIZES.items():
            assert Image.open(io.BytesIO(archive.read("ai_poster_"+fmt+".png"))).size == size
            xml = ET.fromstring(archive.read("corel_"+fmt+".svg"))
            assert_curves(xml, archive, fmt)
            assert_monolit(xml, archive)
            layers = {el.get("id").rsplit("-", 1)[0]: base64.b64decode(el.get(f"{{{XLINK}}}href").split(",")[1])
                      for el in xml.iter(f"{{{NS}}}image")}
            assert "studio-ground" in layers and "contact-shadow" in layers
            assert "artwork" not in layers
            assert layers["approved-number"] == assets.png(source.number[1])
            assert layers["approved-decal"] == assets.png(source.decal[1])
            assert audit["formats"][fmt]["number_layer"] == source.audit["number_sha256"]
            assert audit["formats"][fmt]["decal_layer"] == source.audit["decal_sha256"]


def test_a_protected_path_preserves_both_marks_over_mock_art(isolated, monkeypatch, tmp_path):
    files, form = isolated
    preview = assets.prepare(product(), logo(), json.dumps(PANEL_A), preview=True)
    form["brand_placement"] = json.dumps(dict(PANEL_A, preview=preview.audit["preview"]))
    calls = []

    def layout(brief, photo, *args, **kwargs):
        assert photo == product()
        calls.append("layout")
        return {"name": "Test", "rationale": "Neutral industrial studio",
                "scene_prompt": "Empty matte studio floor in daylight.",
                "palette": {"accent": "#D7122A", "background": "#FFFFFF", "foreground": "#111D2A"},
                "campaign": campaign_example()}

    def art(brief, plan, **kwargs):
        calls.append("backgrounds")
        result = {}
        for fmt, (w, h) in SIZES.items():
            # Simulate unwanted symbols anywhere outside the spread. Even
            # a single extra row/column must not enter the editable file.
            frame = Image.new("RGB", (w, h), "magenta")
            hero = campaign.skyline(plan["layouts"][fmt])
            frame.paste("#D6E4EC", (
                math.ceil(hero["x"]*w/1000), math.ceil(hero["y"]*h/1000),
                (hero["x"]+hero["w"])*w//1000, (hero["y"]+hero["h"])*h//1000))
            result[fmt] = frame
        return result

    monkeypatch.setattr(posters, "art_directed_layout", layout)
    monkeypatch.setattr(posters, "generate_complete_artworks", art)
    response = client.post("/api/generate", data=form, files=files)
    assert response.status_code == 200, response.text
    assert calls == ["layout", "backgrounds"]
    result = response.json()
    with zipfile.ZipFile(tmp_path/result["job_id"]/"ai_posters.zip") as archive:
        for fmt in SIZES:
            svg = archive.read("corel_"+fmt+".svg")
            assert b"studio-ground" not in svg and b"contact-shadow" in svg
            info = result["protection"]["formats"][fmt]
            assert info["decal_layer"] == preview.audit["decal_sha256"]
            assert info["number_layer"] == preview.audit["number_sha256"]
            xml = ET.fromstring(svg)
            art, = (el for el in xml.iter(f"{{{NS}}}image") if el.get("id").startswith("artwork-"))
            raw = base64.b64decode(art.get(f"{{{XLINK}}}href").split(",")[1])
            assert assets.digest(raw) == info["artwork_layer"]
            box = [int(art.get(k)) for k in ("x", "y", "width", "height")]
            assert box == info["artwork_box"]
            with Image.open(io.BytesIO(raw)) as crop:
                assert crop.size == tuple(box[2:])
                assert crop.convert("RGB").getextrema() == ((214, 214), (228, 228), (236, 236))
            assert box[2] == SIZES[fmt][0]
            floor, = (el for el in xml.iter(f"{{{NS}}}image") if el.get("id").startswith("campaign-ground-"))
            assert int(floor.get("y")) == box[3]
            assert box[3] < info["photo_box"][1]+info["photo_box"][3]*.61
            plane = base64.b64decode(floor.get(f"{{{XLINK}}}href").split(",")[1])
            assert assets.digest(plane) == info["ground_layer"]
            with Image.open(io.BytesIO(plane)) as ground:
                assert (255, 0, 255) not in ground.getdata()
            assert b"campaign-shade" in svg and b"campaign-scene" in svg
            assert b"header-paper" not in svg


@pytest.mark.parametrize("left", [False, True])
def test_dense_poster_groups_facts_without_changing_the_art_slot_or_original_plan(left):
    copy = posters.approved_full_copy(main._normalize(approved_zubrtrail_500()))
    source = assets.prepare(product(), logo())
    plan = {"layouts": {fmt: renderer._roomy_layout(fmt, left) for fmt in SIZES},
            "palette": {"foreground": "#111D2A", "accent": "#D7122A"}}
    arranged = renderer.arrange_panels(plan, copy, source)
    wide, tall = arranged["layouts"]["4x3"], arranged["layouts"]["9x16"]
    assert wide["dimensions"]["x"] == wide["specs"]["x"]
    assert wide["benefits"]["x"] == wide["hero"]["x"]
    assert tall["benefits"]["y"] < tall["specs"]["y"] == tall["dimensions"]["y"]
    for fmt, layout in arranged["layouts"].items():
        assert plan["layouts"][fmt] == renderer._roomy_layout(fmt, left)
        assert layout["hero"] == plan["layouts"][fmt]["hero"]
        scene, audit = renderer._compose(fmt, layout, plan["palette"], copy, source)
        assert audit["text_fields"] == 71 and audit["min_text_px"] >= 16
        assert b"claim-strip" in scene.export()
        text = " ".join(" ".join(scene.root.itertext()).split())
        assert all(v in text for key in ("selling_claims", "customer_benefits", "approved_proofs")
                   for v in copy[key])


def test_highlights_fall_back_without_partial_text_and_keep_amounts_together():
    scene = renderer.Scene("4x3", "#D01926", "industrial")
    copy = {"selling_claims": ["A"*43, "Second"], "customer_benefits": ["Benefit"],
            "approved_proofs": ["Proof"]}
    renderer._benefits(scene, (0, 0, 900, 245), copy, renderer.DARK, "#D01926")
    assert b"claim-strip" not in scene.export()
    assert list(scene.root.itertext()) == ["A"*43, "Second", "Benefit", "Proof"]
    lines = ["Выручка за 5 лет 5", "400 000 ₽"]
    renderer._keep_units(lines, renderer._font(18, False), 260)
    assert lines == ["Выручка за 5 лет", "5 400 000 ₽"]
    lines = ["Итоговый эффект: +3 115", "550 ₽; окупаемость ≈ 2,12", "года"]
    font = renderer._font(20, False)
    renderer._keep_units(lines, font, font.getlength("550 ₽; окупаемость ≈ 2,12")+1)
    assert lines[1].startswith("+3 115 550 ₽")


def test_monolit_benefit_keeps_currency_and_punctuation_with_amount():
    scene = renderer.Scene("9x16", "#D01926", "industrial")
    monolit.select(scene, {"brand": "ZUBRtrail"})
    value = "Итоговый эффект: +3 115 550 ₽; окупаемость ≈ 2,12 года"
    renderer._label(scene, "benefits", value, (733, 1100, 326, 52),
                    renderer.DARK, 20, 20, balance=True)
    node, = scene.root.iter(f"{{{NS}}}text")
    lines = ["".join(span.itertext()) for span in node]
    assert lines == ["Итоговый эффект: +3 115 550 ₽;", "окупаемость ≈ 2,12 года"]
    assert monolit.field_text(node) == value
    font = renderer._font(20, False, True)
    assert all(font.getlength(line) <= 326 for line in lines)
    # With no spare room, the unit must not overflow the column.
    narrow = ["Эффект 500", "₽; срок"]
    renderer._keep_units(narrow, font, font.getlength(narrow[0]))
    assert narrow == ["Эффект", "500 ₽; срок"]
