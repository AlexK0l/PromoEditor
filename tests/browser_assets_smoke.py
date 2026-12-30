"""Chromium smoke: cumulative file uploads -> reviewed selection -> PNG/JPEG/SVG ZIP."""
import io, json, os, zipfile
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright

BASE=os.environ.get('PROMO_BROWSER_BASE','http://127.0.0.1:18200')

def png(color,size,step):
    im=Image.new('RGB',size,color)
    draw=ImageDraw.Draw(im)
    for x in range(0,size[0],step):
        draw.line((x,0,min(x+70,size[0]-1),size[1]),fill='white',width=3)
    b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()

def upload(page,field,name,data,mime):
    page.locator('#'+field).set_input_files({'name':name,'mimeType':mime,'buffer':data})

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
        page=browser.new_page(accept_downloads=True,viewport={'width':1380,'height':900})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(BASE,wait_until='domcontentloaded')
        # Without an API key the default hybrid option falls back to the free template.
        page.wait_for_function("document.getElementById('mode-template').checked")
        assert page.locator('#mode-template').is_checked()
        assert page.locator('#mode-hybrid').is_disabled()
        assert page.locator('#reference_example').count()==1
        assert page.locator('#file-reference_example').is_hidden()
        page.locator('#pro-workspace > summary').click()
        page.locator('#optional-materials > summary').click()
        assert page.locator('#file-reference_example').is_visible()
        # CI deliberately has no API key: the explicit low-cost fallback
        # must still support the complete existing browser workflow.
        assert page.locator('#quick-ai-toggle').is_disabled()
        assert page.locator('#ai-concepts-workflow').is_hidden()
        assert page.locator('.media-column label[for="drawing"]').count()==1
        assert page.locator('#advanced-settings label[for="drawing"]').count()==0
        # Retired controls are NOT exposed to customers, but the legacy
        # in-memory reset path remains testable without making it visible.
        assert page.locator('#design-options').is_hidden()
        assert page.locator('#topbar-menu').is_hidden()
        page.evaluate("document.getElementById('design-options').open=true")
        page.evaluate("document.querySelector('[data-style=reference_pro]').click()")
        assert page.locator('#style').input_value()=='reference_pro'
        page.locator('#advanced-settings > summary').click()
        assert page.locator('#advanced-settings').evaluate('(el)=>el.open')
        assert page.locator('#data-facts').evaluate('(el)=>el.open')
        assert page.locator('#specs').is_visible()
        assert page.locator('#dimensions').is_visible()
        page.locator('#proof-points').fill('Старый факт из другого проекта')
        page.evaluate("document.getElementById('topbar-menu').open=true")
        page.evaluate("document.getElementById('reset-btn').click()")
        page.wait_for_function(
            "document.getElementById('reset-btn').textContent==='Очистить форму'")
        assert page.locator('#model').input_value()=='ZubrTrail 500'
        assert page.locator('#style').input_value()=='reference_pro'
        assert page.locator('#proof-points').input_value()==''
        assert page.locator('#use-demo').is_checked()
        assert not page.locator('#reset-btn').is_disabled()
        assert 'Пример заполнен' in page.locator('#modebanner').inner_text()
        page.evaluate("document.getElementById('reset-btn').click()")
        assert page.locator('#model').input_value()==''
        assert page.locator('#reset-btn').inner_text()=='Старый тестовый пример (не для публикации)'
        assert not errors,errors
        # Reset stays in safe free mode without API credentials.
        assert page.locator('#quick-ai-toggle').is_disabled()
        page.locator('#model').fill('Промышленный подъёмник A1')
        upload(page,'hero','small.png',png('yellow',(360,240),15),'image/png')
        upload(page,'hero','large.png',png('red',(1320,840),10),'image/png')
        assert page.locator('#hero').evaluate('(e)=>e.files.length')==2
        page.locator('#brief-photos button').nth(1).click()
        upload(page,'logo','brand-a.png',png('blue',(310,190),11),'image/png')
        upload(page,'logo','brand-b.png',png('green',(340,190),17),'image/png')
        assert page.locator('#logo').evaluate('(e)=>e.files.length')==2
        upload(page,'documents','facts.csv','Нагрузка;44 т\nОбъём;55 м³'.encode('utf-8'),'text/csv')
        upload(page,'references','reference.png',png('cyan',(480,315),12),'image/png')
        assert page.locator('#brief-photos [aria-pressed=true]').get_attribute('title')=='large.png'
        page.locator('#asset-files-details > summary').click()
        assert page.locator('[data-asset-id]').count()==6
        assert page.locator('#asset-files-list img.asset-thumb').count()==5
        assert page.locator('#assets-use-ai').is_disabled()  # CI uses no paid key
        page.locator('#asset-review-details > summary').click()
        page.locator('#analyze-assets-btn').click()
        page.wait_for_function('!document.getElementById("asset-selection").hidden')
        assert 'Технический отбор' in page.locator('#asset-analysis-method').inner_text()
        assert 'large.png' in page.locator('#asset-picked').inner_text()
        assert '55 м³' in page.locator('#asset-specs-list').inner_text()
        # A reviewer can FORCE an inferior photo and exclude the preferred one.
        page.locator('[data-asset-id="photo_1"] .asset-pref').select_option('include')
        page.locator('[data-asset-id="photo_2"] .asset-pref').select_option('exclude')
        page.locator('#asset-rebuild').click()
        page.wait_for_function(
            'document.getElementById("assets-analysis-status").textContent.includes("Анализ выполнен")')
        assert 'small.png' in page.locator('#asset-picked').inner_text()
        assert 'large.png' in page.locator('#asset-unused').inner_text()
        # Prompt now includes chosen and excluded filenames without inventing specs.
        assert page.locator('#expert-prompt').is_hidden()
        page.evaluate("document.getElementById('expert-prompt').open=true")
        page.evaluate("document.getElementById('build-prompt-btn').click()")
        page.wait_for_function('document.getElementById("promo-prompt").value.includes("small.png")')
        prompt=page.locator('#promo-prompt').input_value()
        assert 'НЕ ИСПОЛЬЗОВАТЬ' in prompt and 'large.png' in prompt
        assert '44 т' not in page.locator('#specs').input_value()
        page.locator('#generate-btn').click()
        page.locator('#brief-review').wait_for()
        assert 'small.png' in page.locator('.review-gallery').inner_text()
        assert 'large.png' not in page.locator('.review-gallery').inner_text()
        page.locator('#confirm-generation').click()
        page.wait_for_function('!document.getElementById("download-panel").hidden',timeout=60000)
        with page.expect_download() as download_event:
            page.locator('#download-all').click()
        archive=zipfile.ZipFile(download_event.value.path())
        assert 'asset_selection.json' in archive.namelist()
        report=json.loads(archive.read('asset_selection.json'))
        assert report['selected_assets']['primary_photo']=='photo_1'
        assert report['selected_assets']['logo'] in ('logo_1','logo_2')
        assert set(report['selected_assets']['references'])=={'reference_1'}
        for key in ('4x3','9x16'):
            assert 'poster_'+key+'.png' in archive.namelist()
            assert 'poster_'+key+'.jpg' in archive.namelist()
            assert 'corel_'+key+'.svg' in archive.namelist()
        # The photographed engineering drawing can be reassigned in-place:
        # the report must show it in the DRAWING slot rather than as a photo.
        page.locator('[data-asset-id="photo_2"] .asset-pref').select_option('drawing')
        page.locator('#asset-rebuild').click()
        page.wait_for_function(
            'document.getElementById("assets-analysis-status").textContent.includes("Анализ выполнен")')
        picked=page.locator('#asset-picked').inner_text()
        assert 'Чертёж' in picked and 'large.png' in picked
        assert page.locator('[data-asset-id="photo_2"] .asset-pref').input_value()=='drawing'
        # Remove an individual logo; current report becomes stale, preventing
        # silent generation with old IDs.
        page.locator('[data-asset-id="logo_1"] .asset-remove').click()
        assert page.locator('#logo').evaluate('(e)=>e.files.length')==1
        assert 'пересоберите' in page.locator('#assets-analysis-status').inner_text().lower() or (
            'повторите анализ' in page.locator('#assets-analysis-status').inner_text().lower())
        page.set_viewport_size({'width':390,'height':820})
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth+2')
        assert not errors,errors

        # Second browser scenario: the first uploaded "photo" actually is a
        # black-and-white side/rear engineering sheet. Without a paid AI key
        # it must be placed in the drawing role automatically.
        other=browser.new_page(viewport={'width':1380,'height':900})
        other.goto(BASE,wait_until='domcontentloaded')
        other.locator('#model').fill('ZubrTrail drawing selection')
        sheet=Image.new('RGB',(1200,900),'white')
        pen=ImageDraw.Draw(sheet)
        pen.rectangle((42,22,1140,340),outline='#292929',width=3)
        for x in range(65,1125,28):
            pen.line((x,40,x,338),fill='#313131',width=2)
        for y in (123,173,223,273):
            pen.line((42,y,1140,y),fill='#373737',width=2)
        pen.rectangle((490,550,715,845),outline='#333333',width=3)
        for x in range(510,700,24):
            pen.line((x,560,x,825),fill='#333333',width=2)
        buf=io.BytesIO()
        sheet.save(buf,format='JPEG',quality=92)
        upload(other,'hero','technical-sheet.jpg',buf.getvalue(),'image/jpeg')
        upload(other,'hero','product.png',png('yellow',(950,560),16),'image/png')
        other.locator('#pro-workspace > summary').click()
        other.locator('#asset-files-details > summary').click()
        other.locator('#asset-review-details > summary').click()
        other.locator('#analyze-assets-btn').click()
        other.wait_for_function(
            'document.getElementById("assets-analysis-status").textContent.includes("Анализ выполнен")')
        drawing_card=other.locator('[data-asset-id="photo_1"]')
        assert 'Чертёж (распознан автоматически)' in drawing_card.inner_text()
        drawing_slot=other.locator('#asset-picked .asset-pick').filter(has_text='Чертёж')
        assert 'technical-sheet.jpg' in drawing_slot.inner_text()
        assert drawing_card.locator('.asset-pref').input_value()=='auto'
        # An override immediately removes OLD summary values from the screen
        # until the server has recomputed the actual roles.
        drawing_card.locator('.asset-pref').select_option('include')
        assert 'Предыдущий выбор устарел' in other.locator('#asset-picked').inner_text()
        other.locator('#asset-rebuild').click()
        other.wait_for_function(
            'document.getElementById("assets-analysis-status").textContent.includes("Анализ выполнен")')
        assert 'Не выбран' in drawing_slot.inner_text()
        other.close()

        # The normal route must NOT require the old manual Analyze button:
        # inspect the choice before confirming a free render.
        quick=browser.new_page(viewport={'width':1024,'height':780})
        quick.goto(BASE,wait_until='domcontentloaded')
        quick.locator('#model').fill('Простой тестовый товар')
        upload(quick,'hero','product.png',png('orange',(800,500),17),'image/png')
        assert 'Анализ выполнен' not in quick.locator('#assets-analysis-status').inner_text()
        quick.locator('#generate-btn').click()
        quick.locator('#brief-review').wait_for()
        assert '0 платных' in quick.locator('#review-cost').inner_text()
        quick.locator('#confirm-generation').click()
        quick.wait_for_function('!document.getElementById("download-panel").hidden',timeout=60000)
        assert quick.evaluate('window.PromoAssets.isReady()')
        assert quick.locator('#review-originals').is_visible()
        assert 'product.png' in quick.locator('#review-snapshot').text_content()
        assert quick.locator('#asset-selection').count()==1
        assert quick.locator('#generated-previews').is_visible()
        assert quick.locator('#generated-preview-4x3').get_attribute('src').endswith('poster_4x3.png')
        assert quick.locator('#generated-preview-9x16').get_attribute('src').endswith('poster_9x16.png')
        assert quick.locator('#individual-downloads').evaluate('(el)=>!el.open')
        assert quick.locator('#download-all').is_enabled()
        assert not errors,errors
        quick.close()

        # Applying the approved ZubrTrail brief AFTER uploading source photos
        # must not erase the user's artwork or make them re-upload it.
        preset=browser.new_page(viewport={'width':1024,'height':780})
        preset.goto(BASE,wait_until='domcontentloaded')
        upload(preset,'hero','owned-product.png',png('yellow',(780,430),13),'image/png')
        upload(preset,'logo','owned-logo.png',png('black',(280,160),9),'image/png')
        assert preset.locator('.preset-shortcut').is_visible()
        preset.locator('#approved-preset-btn').click()
        preset.wait_for_function(
            'document.getElementById("model").value==="ZubrTrail 500"')
        assert preset.locator('#hero').evaluate('(el)=>el.files.length')==1
        assert preset.locator('#hero').evaluate('(el)=>el.files[0].name')=='owned-product.png'
        assert preset.locator('#logo').evaluate('(el)=>el.files[0].name')=='owned-logo.png'
        assert preset.locator('#price').input_value()=='6527000'
        assert preset.locator('#phones').input_value().startswith('+7 (951)')
        assert preset.evaluate('window.PromoAssets.hasFiles()')
        assert not preset.evaluate('window.PromoAssets.isReady()')
        preset.locator('#generate-btn').click()
        preset.locator('#brief-review').wait_for()
        assert '3 115 550 ₽' in preset.locator('#review-content').inner_text()
        assert 'Пример ZubrTrail 500' in preset.locator('[data-field=model]').inner_text()
        preset.keyboard.press('Escape')
        preset.locator('#price').fill('6200000')
        preset.locator('#proof-warning button').click()
        assert '3 115 550' not in preset.locator('#proof-points').input_value()
        assert 'полезной нагрузки' in preset.locator('#proof-points').input_value()
        preset.locator('#generate-btn').click()
        preset.locator('#brief-review').wait_for()
        assert '3 442 550 ₽' in preset.locator('#review-content').inner_text()
        assert 'Вручную' in preset.locator('[data-field=model]').inner_text()
        preset.locator('#review-back').click()
        assert not errors,errors
        preset.close()

        # Inspect is just a suggestion. The copy used for generation must
        # retain the source of each unchanged row after a partial edit.
        docs=browser.new_page(viewport={'width':390,'height':820})
        docs.goto(BASE,wait_until='domcontentloaded')
        docs.locator('#model').fill('Тест документов')
        upload(docs,'hero','product.png',png('orange',(800,500),17),'image/png')
        upload(docs,'documents','capacity.txt','Объём: 55 м³'.encode(),'text/plain')
        upload(docs,'documents','weight.txt','Вес: 8 т'.encode(),'text/plain')
        docs.locator('#inspect-btn').click()
        docs.locator('#apply-extracted').click()
        assert '55 м³' in docs.locator('#specs').input_value()
        docs.locator('#specs').fill('Объём | 55 м³\nВес | 9 т')
        docs.locator('#generate-btn').click()
        docs.locator('#brief-review').wait_for()
        rows=docs.locator('[data-field=specs] .review-line')
        assert 'capacity.txt' in rows.nth(0).inner_text()
        assert 'Вручную' in rows.nth(1).inner_text()
        assert 'weight.txt' not in rows.nth(1).inner_text()
        assert docs.locator('#review-content').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        docs.locator('#review-back').click()
        docs.close()
        browser.close()
    print('Browser multi-asset review: add, analyze, override, prompt, ZIP, remove, mobile — PASS')

if __name__=='__main__':
    main()
