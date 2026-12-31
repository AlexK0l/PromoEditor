"""Production UI smoke: only primary AI generation, no paid network calls.

Legacy experiments remain in source for compatibility but are NOT visible
to users. This test verifies the main button accepts the paid confirmation,
checks decal approval, polls through one 502 and handles older raster ZIPs.
"""
from __future__ import annotations

import io
import json
import os

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = os.getenv("PROMO_BROWSER_BASE", "http://127.0.0.1:18200")


def _product_png():
    stream = io.BytesIO()
    Image.new("RGB", (400, 250), "yellow").save(stream, "PNG")
    return stream.getvalue()


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, args=["--no-sandbox"]
        )
        page = browser.new_page(viewport={"width": 1320, "height": 850})
        errors = []
        posts = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.route("**/api/config", lambda route: route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps({"openai_ready": True, "auth_enabled": False}),
        ))

        completed = {
            "job_id": "a"*32,
            "generation_mode": "openai_full_poster",
            "export_geometry": {
                "4x3":{"target_size":[1440,1080],"content_box":[0,0,1440,1080],"outpaint":{"status":"not_needed"}},
                "9x16":{"target_size":[1080,1920],"content_box":[0,0,1080,1920],"outpaint":{"status":"not_needed"}},
            },
            "ai_used": True,
            "raster_only": True,
            "images": {"4x3": "/static/demo_4x3.svg",
                       "9x16": "/static/demo_9x16.svg"},
            "jpeg": {"4x3": "/static/demo_4x3.svg",
                     "9x16": "/static/demo_9x16.svg"},
            "zip": "/files/" + "a" * 32 + "/ai_posters.zip",
            "warnings": [],
            "poster_review": {"status":"issues_found","issues_count":3,
                              "human_review_required":True,
                              "formats":{"4x3":{"vehicle_check":{"issues":["Оси: ожидается 4, обнаружено 5."]}},
                                         "9x16":{"fields":[{"label":"Модель","expected":"TEST",
                                                             "observed":"","status":"missing"}],
                                                 "visuals":[{"id":"price_integrity","status":"issue",
                                                     "observation":"Дублирование НДС","region":[20,810,390,900]}]}}},
        }
        protected = {**completed, "generation_mode":"protected", "raster_only":False,
                     "corel":completed["images"], "protection":{"placement":{"points":[]}}}
        protected.pop("export_geometry")
        page.route("**/api/poster-archive/import", lambda route: route.fulfill(
            status=200,content_type="application/json",body=json.dumps(completed)))
        status_requests = []
        def begin_reply(route):
            posts.append(route.request.url)
            body=route.request.post_data_buffer or b""
            assert b'name="verify_posters"' in body
            if b"refine_posters" in body:
                assert b'name="source_job"' in body
                assert b'name="refine_attempt"' in body
                assert b'name="refine_action"' in body
            else:
                assert b'name="expand_posters"' not in body
                assert b"protected" in body and b"reviewed_assets" in body
                assert b"brand_placement" in body and b'"preview":' in body
            route.fulfill(status=202, content_type="application/json",
                          body=json.dumps({
                "task_id": "b" * 32, "status": "running",
                "status_url": "/api/generate/status/" + "b" * 32,
            }))
        def polling_reply(route):
            status_requests.append(route.request.url)
            # A one-off gateway failure must NOT cause a second paid POST.
            if len(status_requests) == 1:
                route.fulfill(status=502, body="Bad Gateway",
                              content_type="text/plain")
            elif len(status_requests)==2:
                ready={**protected,"review_pending":True,"poster_review":{
                    "status":"unavailable","human_review_required":True}}
                route.fulfill(status=200,content_type="application/json",body=json.dumps({
                    "status":"running","stage":"Плакаты доступны для скачивания; выполняется AI-сверка",
                    "stage_age_seconds":42,"result":ready,
                }))
            else:
                route.fulfill(status=200, content_type="application/json",
                              body=json.dumps({
                    "status": "complete", "result": protected,
                }))
        page.route("**/api/generate/start", begin_reply)
        page.route("**/api/generate/status/**", polling_reply)
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_function(
            "() => document.querySelector('#mode-hybrid').checked"
        )

        # No demo, sample preset, manual layout switcher, template designer,
        # duplicate paid poster entry or experimental concept creator visible.
        for selector in (
            "#topbar-menu", "#generation-mode",
            "#design-options", "#expert-prompt", "#ai-creative-settings",
            "#ai-concepts-workflow", "#openai-posters-workflow", "#use-demo",
        ):
            assert page.locator(selector).is_hidden(), selector
        assert page.locator(".preset-shortcut").is_visible()
        assert page.locator("#approved-preset-btn").is_visible()
        assert page.locator("#generate-btn").is_visible()
        assert page.locator("#quick-ai-toggle").is_checked()
        assert page.locator("#use-openai").is_checked()
        assert "Фото и логотип берём из ваших файлов" in page.locator("#quick-ai-description").inner_text()

        # The single public switch may still explicitly choose free creation.
        page.locator("#quick-ai-toggle").uncheck()
        assert page.locator("#mode-template").is_checked()
        page.locator("#approved-preset-btn").click()
        page.wait_for_function("document.getElementById('model').value === 'ZUBRtrail 500'")
        page.evaluate("() => document.fonts.ready")
        assert page.evaluate("""() => ['Roboto Slab','Merriweather'].every(
          name=>Array.from(document.fonts).some(f=>f.family===name&&f.status==='loaded'))""")
        assert page.locator("#brand").input_value() == "ZUBRtrail"
        page.locator("#model").fill("ZubrTrail 500")
        page.locator("#brand").fill("ZUBR TRAIL")
        page.locator("#brand").blur()
        assert page.locator("#model").input_value() == "ZUBRtrail 500"
        assert page.locator("#brand").input_value() == "ZUBRtrail"
        assert not page.locator("#quick-ai-toggle").is_checked()
        assert not page.locator("#use-openai").is_checked()
        page.locator("#quick-ai-toggle").check()
        assert page.locator("#mode-hybrid").is_checked()
        assert page.locator("#openai-posters-workflow").is_hidden()

        # PRO must permit a real product photo without any style exemplar.
        page.evaluate("document.querySelector('[data-style=reference_pro]').click()")
        assert page.locator("#style").input_value() == "reference_pro"
        assert page.locator("#reference_example").evaluate("(el)=>el.files.length") == 0
        assert page.locator("#references").evaluate("(el)=>el.files.length") == 0
        photo = _product_png()
        page.locator("#model").fill("TEST INDUSTRIAL TRAILER 500")
        page.locator("#hero").set_input_files({
            "name": "customer-product.png",
            "mimeType": "image/png", "buffer": photo,
        })

        mark = io.BytesIO()
        symbol = Image.new("RGBA", (240, 120))
        symbol.paste("navy", (12, 12, 228, 108))
        symbol.save(mark, "PNG")
        page.locator("#logo").set_input_files({
            "name": "customer-logo.png", "mimeType": "image/png", "buffer": mark.getvalue(),
        })
        # A local proof is mandatory, including after any change to the number.
        page.locator("#quick-ai-toggle").uncheck()
        page.locator("#side-a").check()
        page.locator("#generate-btn").click()
        page.locator("#brief-review").wait_for()
        assert "0 платных запросов" in page.locator("#review-cost").inner_text()
        assert page.locator("#side-number").input_value() == "500"
        assert page.locator("#confirm-generation").is_disabled()
        page.locator("#side-angle").select_option("front")
        page.locator("#decal-preview").click()
        page.locator(".decal-panel img").wait_for()
        assert page.locator("#confirm-generation").is_enabled()
        position = page.locator("#side-logo-position")
        # The approved brand remains ZUBRtrail even with a custom model.
        assert position.input_value() == "85"
        assert page.locator("#logo_box-0").input_value() == "85"
        position.select_option(label="Над осями")
        assert page.locator("#logo_box-0").input_value() == "74.1"
        assert page.locator("#number_box-0").input_value() == "16.4"
        assert page.locator("#confirm-generation").is_disabled()
        assert page.locator(".decal-panel img").is_hidden()
        page.locator(".side-a-adjust summary").click()
        page.get_by_role("button", name="Сбросить размеры и положение").click()
        assert position.input_value() == "85"
        page.locator(".side-a-adjust summary").click()
        page.locator("#decal-preview").click()
        page.locator(".decal-panel img").wait_for()
        assert page.locator("#confirm-generation").is_enabled()
        page.locator("#side-number").fill("515")
        assert page.locator("#confirm-generation").is_disabled()
        assert page.locator(".decal-panel img").is_hidden()
        page.locator("#review-back").click()
        page.locator("#side-a").uncheck()
        page.locator("#quick-ai-toggle").check()
        assert not posts
        assert not page.locator("#verify-posters").is_checked()
        page.locator("#verify-posters").check()
        confirmations = []
        def decline(dialog):
            confirmations.append(dialog.message)
            dialog.dismiss()
        page.locator("#generate-btn").click()
        page.locator("#brief-review").wait_for()
        preview = page.locator("#brief-review").inner_text()
        for expected in ("До 1 Responses и 2 Images для дизайна", "PNG, JPEG и SVG",
                         "кэша", "1 платный Responses-запрос", "4:3", "9:16",
                         "customer-product.png", "TEST INDUSTRIAL TRAILER 500", "Вручную"):
            assert expected in preview, preview
        assert "до 2 платных Images-запросов" not in preview
        page.locator("#review-back").click()
        assert not posts, "Cancelling must make ZERO generation requests"
        assert page.locator("#loading").is_hidden()

        page.locator("#generate-btn").click()
        page.locator("#decal-enable").check()
        assert page.locator("#confirm-generation").is_disabled()
        canvas = page.locator("#decal-canvas")
        canvas.wait_for()
        page.wait_for_function("() => document.querySelector('#decal-canvas').width === 400")
        for u,v in ((.3,.25),(.7,.3),(.72,.6),(.32,.65)):
            box=canvas.bounding_box()
            canvas.click(position={"x":u*box["width"],"y":v*box["height"]})
        page.locator("#decal-preview").click()
        page.locator(".decal-panel img").wait_for()
        assert page.locator("#confirm-generation").is_enabled()
        assert not posts
        page.locator("#confirm-generation").click()
        page.wait_for_function(
            "() => !document.getElementById('download-panel').hidden",
            timeout=30000,
        )
        assert len(posts) == 1, posts
        assert page.locator("#download-all").is_enabled()
        assert page.locator("#generate-btn").is_disabled()
        assert "сверка" in page.locator("#loading strong").inner_text().lower()
        assert "42 с" in page.locator("#loading small").inner_text()
        assert "сверка выполняется отдельно" in page.locator("#poster-review-status").inner_text()
        page.wait_for_function("() => document.getElementById('loading').hidden",timeout=15000)
        assert len(status_requests) == 3, status_requests
        assert page.locator("#generated-previews").is_visible()
        assert page.locator("#generated-preview-4x3").get_attribute("src") == "/static/demo_4x3.svg"
        assert page.locator("#generated-preview-9x16").get_attribute("src") == "/static/demo_9x16.svg"
        assert page.locator("#download-all").is_enabled()
        assert page.locator("#new-variation-btn").is_visible()
        assert page.locator("#new-variation-btn").is_enabled()
        assert page.locator("#download-svg-4x3").is_enabled()
        assert page.locator("#download-svg-9x16").is_enabled()
        assert page.locator("#refine-panel").is_hidden()
        assert "Наклейка размещена" in page.locator(".result-disclaimer").inner_text()
        assert "protection.json" in page.locator(".prompt-download-note").inner_text()
        assert "curves_*.svg" in page.locator(".prompt-download-note").inner_text()
        assert "НЕ ДЛЯ ПУБЛИКАЦИИ" in page.locator("#poster-review-status").inner_text()
        # The old AI edits are available only on a separately imported raster.
        page.locator("#refine-import-panel summary").click()
        page.locator("#refine-import-file").set_input_files({
            "name":"legacy.zip","mimeType":"application/zip","buffer":b"test",
        })
        page.locator("#refine-import").click()
        page.locator("#refine-panel").wait_for()
        assert page.locator("#download-svg-4x3").evaluate("(b)=>b.parentElement.hidden")
        assert page.locator("#download-svg-9x16").evaluate("(b)=>b.parentElement.hidden")
        assert page.locator("#download-svg-4x3").is_disabled()
        assert page.locator("#download-svg-9x16").is_disabled()
        assert "растр" in page.locator(".result-disclaimer").inner_text().lower()
        assert "approved_copy.json" in page.locator(".prompt-download-note").inner_text()
        assert "curves_*.svg" not in page.locator(".prompt-download-note").inner_text()
        assert "AI-черновики" in page.locator("#download-title").inner_text()
        assert page.locator("#poster-review-status").is_visible()
        assert "расхождения" in page.locator("#poster-review-status").inner_text()
        assert "3" in page.locator("#poster-review-status").inner_text()
        assert "НЕ ДЛЯ ПУБЛИКАЦИИ" in page.locator("#poster-review-status").inner_text()
        assert "ожидается 4, обнаружено 5" in page.locator("#poster-review-details").inner_text()
        for selector in ("#generation-mode",
                         "#ai-concepts-workflow", "#openai-posters-workflow"):
            assert page.locator(selector).is_hidden(), selector

        assert page.locator("#refine-panel").is_visible()
        assert page.locator("#refine-panel").evaluate("(p)=>p.open")
        assert "точные пропорции, дорисовка не нужна" in page.locator("#outpaint-status").inner_text()
        assert page.locator("#refine-expand").is_hidden()
        assert page.locator("#refine-expand").is_disabled()
        assert page.locator("#refine-repair").is_visible()
        assert page.locator("#refine-import-panel").is_visible()
        page.locator("#refine-issue").select_option(label="Цена / НДС: Дублирование НДС")
        assert "Убрать лишние" in page.locator("#refine-instruction").input_value()
        page.once("dialog",decline)
        page.locator("#refine-review-only").click()
        assert "0 Images-запросов" in confirmations[-1]
        assert "1 платного Responses-запроса" in confirmations[-1]
        assert len(posts)==1

        # Production interface remains usable on a phone.
        page.set_viewport_size({"width": 390, "height": 820})
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth + 2"
        ), "Mobile viewport overflow"
        assert not errors, errors

        # Reproduce the frozen 47-second stage: a status request remains open
        # indefinitely, not an HTTP 502. Use an accelerated clock for this
        # regression; actual code uses an eight-second timeout and six retries.
        page.evaluate("sessionStorage.setItem('promoeditor-ai-task','" + "b"*32 + "')")
        page.add_init_script("""
          window.__blockStatus=true;
          window.__abortedStatus=0;
          const originalFetch=window.fetch.bind(window);
          const originalTimeout=window.setTimeout.bind(window);
          window.setTimeout=(fn,delay,...args)=>
            originalTimeout(fn,delay===8000?300:delay===2400?25:delay,...args);
          window.fetch=(url,options={})=>{
            if(window.__blockStatus&&String(url).includes('/api/generate/status/')){
              return new Promise((resolve,reject)=>{
                options.signal.addEventListener('abort',()=>{
                  window.__abortedStatus++;
                  reject(new DOMException('aborted','AbortError'));
                },{once:true});
              });
            }
            return originalFetch(url,options);
          };
        """)
        page.reload(wait_until="domcontentloaded")
        page.locator("#resume-paid-task").wait_for(state="visible",timeout=12000)
        assert page.evaluate("window.__abortedStatus")==7
        assert page.locator("#generate-btn").is_disabled()
        assert page.evaluate("sessionStorage.getItem('promoeditor-ai-task')")=="b"*32
        assert len(posts)==1
        page.evaluate("window.__blockStatus=false")
        page.locator("#resume-paid-task").click()
        page.locator("#download-panel").wait_for(state="visible",timeout=12000)
        page.wait_for_function("() => document.getElementById('loading').hidden")
        assert page.locator("#download-all").is_enabled()
        assert page.locator("#generate-btn").is_enabled()
        assert page.evaluate("sessionStorage.getItem('promoeditor-ai-task')") is None
        assert len(posts)==1
        assert not errors, errors
        browser.close()
    print("Protected AI posters, decal approval and legacy raster import — PASS")


if __name__ == "__main__":
    main()
