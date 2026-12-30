"""Network-free tests of the protected API path, including real SVG/PNG export."""
import base64
import io
import json
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import zipfile

from fastapi.testclient import TestClient
from PIL import Image, ImageChops, ImageDraw
import pytest

from app import ai_full_artwork_service, ai_layout, main, openai_service
from app import protected_assets as assets
from app import protected_poster as posters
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
            "layouts": {fmt: ai_layout._safe_layout(fmt, i) for fmt in SIZES},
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
    assert {d["size"] for d in designs} == {"1536x1024", "1024x1536"}
    for request in designs:
        assert set(request) == {"model", "prompt", "size", "quality", "output_format"}
        assert "Do not paint ANY product" in request["prompt"]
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
            info = audit["formats"][fmt]
            assert info["min_text_px"] >= 16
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
            layers = {el.get("id").rsplit("-", 1)[0]: base64.b64decode(el.get(f"{{{XLINK}}}href").split(",")[1])
                      for el in xml.iter(f"{{{NS}}}image")}
            assert "studio-ground" in layers and "contact-shadow" in layers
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
                "layouts": {fmt: ai_layout._safe_layout(fmt, 0) for fmt in SIZES}}

    def art(brief, plan, **kwargs):
        calls.append("backgrounds")
        return {fmt: Image.new("RGB", size, "#D6E4EC") for fmt, size in SIZES.items()}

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
