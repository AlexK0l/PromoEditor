"""Paid art direction and backgrounds. Local, reversible product/brand composition."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import secrets
import shutil
import zipfile

from PIL import Image

from . import campaign_render, monolit, protected_render as renderer, svg_outlines
from .ai_exact_copy_template import _rasterize_in_worker
from .ai_full_artwork_service import generate_complete_artworks
from .ai_native_art_direction import approved_full_copy
from .ai_poster_review import pending_review, review_pair, skipped_review
from .ai_quota import check_paid_capacity
from .ai_review_archive import attach_review
from .hybrid_art_director import art_directed_layout
from .openai_service import _default_visual_cache
from .protected_assets import digest, png, prepare


def _json(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def generate(storage: Path, brief, photo, logo, drawing, reference, report, originals,
             *, model, quality, variation="", placement="", verify=False,
             progress=None, on_ready=None, studio=False):
    def stage(text):
        if progress:
            progress(text)

    stage("Проверяем исходники, область логотипа и вместимость обоих форматов")
    if not photo or not brief.get("model"):
        raise ValueError("Укажите модель и выберите исходное фото.")
    brief = monolit.canonical_brief(brief)
    copy = approved_full_copy(brief)
    if brief["show_roi"] and not copy["verified_economic_scenario"]:
        raise ValueError("Проверьте параметры расчёта выгоды.")
    sources = prepare(photo, logo, placement)
    if studio:
        renderer.preflight(copy, sources)
        if not sources.number or verify:
            raise ValueError("Для локального варианта A подтвердите маркировку и отключите AI-сверку.")
        stage("Собираем студийное оформление без OpenAI")
        plan = {"name": "Студия · Вариант A",
                "palette": {"foreground": renderer.DARK, "background": "#FFFFFF",
                            "accent": brief.get("accent") or "#D7122A"},
                "layouts": {fmt: renderer._roomy_layout(fmt) for fmt in renderer.SIZES}}
        adjusted = []
        plan = renderer.arrange_panels(plan, copy, sources)
        artwork = {fmt: Image.new("RGB", size, "#D6E4EC") for fmt, size in renderer.SIZES.items()}
    else:
        campaign_render.preflight(copy, sources)
        plan_input = {**brief, "_protected": "campaign-v3", "_variation": variation,
                      "_logo_ratio": sources.logo.width/sources.logo.height if sources.logo else None}
        stage("OpenAI проектирует оба плаката и выбирает главный акцент из ваших тезисов")
        def repairs(candidate):
            try:
                return len(campaign_render.fit_layout(candidate, copy, sources)[1])
            except ValueError:
                return 3

        proposal = art_directed_layout(plan_input, photo, reference,
                                       before_request=lambda: check_paid_capacity("image", 2),
                                       assess_layout=repairs)
        plan, adjusted = campaign_render.fit_layout(proposal, copy, sources)
        if monolit.branded(brief):
            plan = {key: monolit.spelling(value) if isinstance(value, str) else value
                    for key, value in plan.items()}
        # No user files or free-form user directions go to Images. The only image
        # endpoint in this flow is images.generate with a text-only art brief.
        art_input = {**brief, "_protected": True, "design_actions": "", "design_notes": ""}
        cache = _default_visual_cache(
            plan_input, True, [raw for raw in (photo, reference) if raw], model, quality,
            "protected-landscape-v4", json.dumps(plan, ensure_ascii=False, sort_keys=True))
        stage("OpenAI Images создаёт оформление 4:3 и 9:16 без техники, надписей и логотипов")
        artwork = generate_complete_artworks(art_input, plan, model=model, quality=quality,
                                             cache_dir=cache, consume_cache=False)
    mode = "protected_local" if studio else "protected"
    job = secrets.token_hex(16)
    folder = storage/job
    folder.mkdir(mode=0o700, parents=True)
    prefix = f"/files/{job}/"
    images, jpeg, corel = {}, {}, {}
    audit = {**sources.audit, "formats": {}, "adjusted_layouts": adjusted,
             "generation_mode": mode, "image_edit_calls": 0}
    selected = next(item for item in report["project_assets"]
                    if item["id"] == report["selected_assets"]["primary_photo"])
    review = pending_review() if verify else skipped_review()
    try:
        for fmt, size in renderer.SIZES.items():
            stage(f"Накладываем оригиналы, проверяем текст и слои {fmt}")
            svg, info = renderer.render(fmt, plan, copy, sources, artwork.pop(fmt), studio=studio)
            vector = folder/f"corel_{fmt}.svg"
            raster = folder/f"ai_poster_{fmt}.png"
            jpg = raster.with_suffix(".jpg")
            vector.write_bytes(svg)
            del svg
            _rasterize_in_worker(vector, raster, jpg)
            for path in (raster, jpg):
                with Image.open(path) as output:
                    if output.size != size:
                        raise ValueError("Итоговый размер плаката не совпадает с заданным.")
                    output.verify()
            images[fmt], jpeg[fmt], corel[fmt] = (prefix+p.name for p in (raster, jpg, vector))
            audit["formats"][fmt] = {**info, "png_sha256": digest(raster.read_bytes())}
        stage("Упаковываем оба плаката, исходные файлы и отчёт о слоях")
        for name, value in (("brief", brief), ("approved_copy", copy), ("layout_spec", plan),
                            ("asset_selection", report), ("protection", audit), ("poster_review", review)):
            (folder/f"{name}.json").write_text(_json(value), encoding="utf-8")
        if sources.number:
            (folder/"marked_product.png").write_bytes(png(sources.composite()))
        files = list(folder.iterdir())
        with zipfile.ZipFile(folder/"ai_posters.zip", "w") as archive:
            svg_outlines.add_to_zip(archive, folder)
            if any(info.get("typography") == "monolit" for info in audit["formats"].values()):
                monolit.bundle(archive)
            for path in files:
                archive.write(path, path.name, compress_type=(
                    zipfile.ZIP_DEFLATED if path.suffix == ".svg" else zipfile.ZIP_STORED))
            for name, raw in originals.items():
                archive.writestr("originals/"+name, raw)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    def result(pending=False):
        return {
            "job_id": job, "images": images, "jpeg": jpeg, "corel": corel,
            "zip": prefix+"ai_posters.zip", "brief": prefix+"brief.json",
            "generation_mode": mode, "raster_only": False, "ai_used": not studio,
            "reference_used": bool(reference) and not studio, "selected_photo": selected,
            "selected_assets": report["selected_assets"], "protection": audit,
            "publication_status": "human_review_required", "review_pending": pending,
            "poster_review": review, "review_gate": (
                "blocked" if review["status"] == "issues_found" else "human_review_required"),
            "warnings": ["Проверьте оформление, надписи и маркировку на обоих плакатах перед публикацией."],
        }

    if verify:
        if on_ready:
            on_ready(result(True))
        stage("Плакаты доступны для скачивания. Выполняется дополнительная AI-сверка")
        try:
            checked = review_pair(copy, folder, cache, logo=logo, drawing=drawing,
                                  product=png(sources.composite()) if sources.decal else photo,
                                  original_product=photo)
            if attach_review(folder, checked):
                review = checked
                (folder/"poster_review.json").write_text(_json(review), encoding="utf-8")
        except Exception:
            logging.getLogger("uvicorn.error").warning("Protected poster review unavailable")
    return result()
