(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const fileIds = ['hero','documents','logo','detail','drawing','references','background','reference_example'];
  const briefIds = ['model','slogan','design-notes','design-actions','brand','category','claims','specs','benefits','proof-points','dimensions','price','currency','vat','phones','show-roi','extra-payload','distance','rate','trips','years','baseline-price','style','accent','use-openai','image-model','image-quality','use-demo','design-style','design-goal'];
  const placeholders = {documents:'Документы с характеристиками',logo:'Логотип для выбранного прицепа',detail:'Дополнительный ракурс',drawing:'PNG, JPG или PDF',references:'Референсы (необязательно)',background:'Свой фон (необязательно)',reference_example:'Пример оформления (необязательно)'};
  let latest = null;
  let apiReady = false;
  const briefReview=window.PromoBrief;
  let preparing=false;
  let reviewedTask='';
  let isBusy = false;
  let pollingPaidTask = false;
  let pendingPaidTask='';
  try{pendingPaidTask=window.sessionStorage.getItem('promoeditor-ai-task')||'';}catch{}
  if(!/^[a-f0-9]{32}$/.test(pendingPaidTask))pendingPaidTask='';

  function rememberPaidTask(id){
    pendingPaidTask=id;
    try{
      if(id)window.sessionStorage.setItem('promoeditor-ai-task',id);
      else window.sessionStorage.removeItem('promoeditor-ai-task');
    }catch{}
  }
  function updatePendingTaskControls(){
    if($('recover-paid-task'))$('recover-paid-task').hidden=!pendingPaidTask||isBusy;
    if($('resume-paid-task'))$('resume-paid-task').disabled=isBusy;
    if(pendingPaidTask){
      for(const id of ['generate-btn','new-variation-btn','generate-ai-posters-btn',
                       'generate-concepts-btn','refine-repair','refine-expand','refine-review-only'])
        if($(id))$(id).disabled=true;
    }
  }

  // Bound the entire status response, including reading its body. Only GET
  // status is retried; never repeat a POST that could spend money.
  async function readTaskStatus(endpoint){
    const controller=new AbortController();
    const timer=window.setTimeout(()=>controller.abort(),8000);
    try{
      const response=await fetch(endpoint,{cache:'no-store',signal:controller.signal});
      const state=response.ok?await response.json():null;
      return {response,state};
    }finally{window.clearTimeout(timer);}
  }
  let hasDemo = false;
  let isDemoLoading = false;
  let promptDirty = true;
  let aiConceptSet = null;
  let selectedAiConcept = null;
  let posterVariation='';
  try{posterVariation=window.sessionStorage.getItem('promoeditor-poster-variation')||'';}catch{}
  if(!/^[a-f0-9]{32}$/.test(posterVariation))posterVariation='';

  // Optional new fields should not disable the entire UI if an older HTML
  // document briefly remains in the browser cache after deployment.
  // A successful /static/*.css HTTP status alone does not guarantee
  // the customer's browser actually applied the styles. Guard the paid
  // workflow if the page looks like the reported unstyled screenshot.
  window.addEventListener('load',()=>{
    const grid=document.querySelector('.composer-grid');
    const icon=document.querySelector('.dropzone .drop-icon svg');
    // The main stylesheet hides the emergency notice. Font choice (including
    // an OS fallback while Monolit loads) is independent of layout health.
    const notice=$('stylesheet-error');
    const healthy=Boolean(grid&&icon&&notice
      &&window.getComputedStyle(grid).display==='grid'
      &&icon.getBoundingClientRect().width<=35
      &&window.getComputedStyle(notice).display==='none');
    if(!healthy){
      if(notice)notice.style.setProperty('display','block','important');
      const generate=$('generate-btn');
      if(generate)generate.disabled=true;
    }
  },{once:true});
  const get = id => $(id)?.value ?? '';
  const checked = id => Boolean($(id)?.checked);
  const set = (id,val) => {
    const field=$(id);
    if(field)field.value=briefReview.spelling(id,val)??'';
  };
  const lines = id => get(id).split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
  const asLines = values => (values||[]).map(x=>Array.isArray(x)?x.join(' | '):x).join('\n');
  const pairs = id => lines(id).map(line=>{
    const separator = line.includes('|')?'|':line.includes('\t')?'\t':line.includes(' = ')?' = ':' : ';
    const i=line.indexOf(separator);
    if(i<0)return null;
    const label=line.slice(0,i).trim(), value=line.slice(i+separator.length).trim();
    return label&&value?[label,value]:null;
  }).filter(Boolean);
  const number = id => Number(String(get(id)).replace(/\s/g,'').replace(',','.'))||0;
  const fmt = value => Number.isFinite(value)?new Intl.NumberFormat('ru-RU',{maximumFractionDigits:0}).format(value):'—';
  const money = value => `${fmt(value)} ${get('currency')}`;

  function formBrief(){
    return {
      brand:get('brand').trim(),model:get('model').trim(),category:get('category').trim(),
      slogan:get('slogan').trim(),design_notes:get('design-notes').trim(),design_actions:get('design-actions').trim(),
      style:get('style'),accent:get('accent'),
      hero_claims:lines('claims').slice(0,4),specs:pairs('specs'),benefits:lines('benefits'),proof_points:lines('proof-points').slice(0,4),dimensions:pairs('dimensions'),
      price:get('price').trim(),currency:get('currency'),vat:checked('vat'),phones:lines('phones').slice(0,2),
      show_roi:checked('show-roi'),roi:{extra_payload:get('extra-payload'),distance:get('distance'),rate:get('rate'),trips:get('trips'),years:get('years'),baseline_price:get('baseline-price')}
    };
  }
  const roiRequired=['price','extra-payload','distance','rate','trips','years','baseline-price'];
  function missingRoiInputs(){
    return roiRequired.some(id=>{
      const value=get(id).trim();
      if(!value)return true;
      const amount=Number(value.replace(/\s/g,'').replace(',','.'));
      return !Number.isFinite(amount)||amount<=0;
    });
  }
  function updateRoi(){
    $('roi-fields').hidden=!checked('show-roi');
    if(!checked('show-roi'))return;
    if(missingRoiInputs()){
      $('roi-preview').textContent='Для публикации расчёта заполните цену, цену аналога, массу, маршрут, ставку, число рейсов и срок. Неподтверждённые цифры не показываем.';
      return;
    }
    const value=number('extra-payload')*number('distance')*number('rate')*number('trips');
    const years=number('years');
    const delta=number('price')-number('baseline-price');
    $('roi-preview').textContent=`Дополнительная выручка за год: ${money(value)}. Условный баланс за ${fmt(years)} лет после разницы в цене: ${money(value*years-delta)}.`;
  }
  function setStatus(title,message,state=''){
    const banner=$('modebanner');
    banner.classList.toggle('is-working',state==='working');
    banner.classList.toggle('is-done',state==='done');
    briefReview.brandText(banner.querySelector('strong'),title);
    banner.querySelector('small').textContent=message;
    // The visible loading panel, not just the separate mode banner, must
    // report the real server stage and never mask it with a generic spinner.
    if(isBusy&&state==='working'){
      $('loading').querySelector('strong').textContent=title;
      $('loading').querySelector('small').textContent=message;
    }
  }
  function showError(message,focusId){
    $('error-box').hidden=false;
    $('error-box').textContent=message;
    $('error-box').scrollIntoView({behavior:'smooth',block:'start'});
    if(focusId) $(focusId).focus({preventScroll:true});
    else $('error-box').focus({preventScroll:true});
  }
  function clearError(){$('error-box').hidden=true;$('error-box').textContent='';}
  async function readError(response){
    try {
      const json=await response.json();
      return typeof json.detail==='string'?json.detail:`Ошибка HTTP ${response.status}.`;
    }catch{
      if(response.status===502||response.status===503||response.status===504)
        return `Сервер PromoEditor не ответил (HTTP ${response.status}). Это может быть перезапуск приложения, нехватка памяти или проблема обратного прокси. Проверьте systemctl status promoeditor и journalctl -u promoeditor. Не запускайте платную генерацию повторно до проверки.`;
      return `Ошибка HTTP ${response.status}. Проверьте доступность сервера PromoEditor.`;
    }
  }

  async function pollAiGeneration(taskId){
    if(!/^[a-f0-9]{32}$/.test(taskId||''))
      throw new Error('Сервер не вернул корректный номер AI-задачи.');
    const endpoint='/api/generate/status/'+taskId;
    let temporaryFailures=0;
    let shownReadyJob='';
    pollingPaidTask=true;
    try{
    for(;;){
      await new Promise(resolve=>window.setTimeout(resolve,2400));
      let response,state;
      try{({response,state}=await readTaskStatus(endpoint));}
      catch{
        temporaryFailures++;
        if(temporaryFailures<7){
          setStatus('Сервер временно недоступен',
            'Генерация могла продолжиться на VPS. Проверяем статус, не создавая повторный платный запрос.','working');
          continue;
        }
        throw new Error('Связь с сервером потеряна. Номер AI-задачи: '+taskId+'. Проверьте журнал promoeditor; повторную генерацию не запускайте.');
      }
      if(!response.ok){
        if([502,503,504].includes(response.status)&&temporaryFailures++<6){
          setStatus('Соединение с VPS прервалось',
            'Пытаемся получить статус уже созданной задачи, не оплачивая повторный запрос.','working');
          continue;
        }
        // No unbounded second read of a non-responding error body.
        throw new Error('Не удалось получить статус (HTTP '+response.status+'). Номер задачи: '+taskId+'. Повторно не запускайте.');
      }
      temporaryFailures=0;
      if(!state||typeof state!=='object')throw new Error('Некорректный статус задачи.');
      if(state.status==='complete'){
        rememberPaidTask('');
        if(!state.result||!state.result.images)
          throw new Error('Задача завершена без файлов. Номер: '+taskId);
        return state.result;
      }
      if(state.status==='failed'){
        rememberPaidTask('');
        const error=new Error((state.error||'Не удалось создать AI-макет.')+
          ' (задача '+taskId+'). Повторный запрос не запускался.');
        // Only allow the exact, private recovery archive route.
        if(typeof state.recovery_zip==='string'&&
           /^\/files\/[a-f0-9]{32}\/ai_failed_generation\.zip$/.test(state.recovery_zip))
          error.recoveryZip=state.recovery_zip;
        throw error;
      }
      if(state.status!=='running')
        throw new Error('Неизвестное состояние AI-задачи: '+taskId);
      if(state.result?.review_pending&&state.result?.images&&state.result?.zip&&
          state.result.job_id!==shownReadyJob){
        shownReadyJob=state.result.job_id;
        latest=state.result;
        if(reviewedTask===taskId){
          briefReview.snapshot(latest.job_id);
          reviewedTask='';
        }
        presentGeneratedResult();
      }
      const age=Number.isFinite(state.stage_age_seconds)?
        ' · На этом этапе: '+Math.floor(state.stage_age_seconds/60)+' мин '+(state.stage_age_seconds%60)+' с.':'';
      setStatus(state.result?.review_pending?'Плакаты готовы — AI-сверка отдельно':'AI-генерация выполняется',
        (state.stage||'OpenAI обрабатывает выбранный прицеп и два рекламных макета.')+age,
        'working');
    }
    }finally{pollingPaidTask=false;}
  }
  function invalidateResult(){
    if(isBusy||!latest)return;
    latest=null;
    $('download-panel').hidden=true;
    ['download-all','download-4x3','download-9x16','download-jpeg-4x3','download-jpeg-9x16','download-svg-4x3','download-svg-9x16'].forEach(id=>$(id).disabled=true);
    setStatus('Параметры изменены','Создайте новый комплект, чтобы применить изменения.');
  }
  function updateFileLabels(){
    const heroFiles=Array.from($('hero').files);
    const hero=heroFiles[0];
    $('hero-label').textContent=heroFiles.length>1?`${heroFiles.length} фотографий товара`:hero?(hero.name.length>45?hero.name.slice(0,42)+'…':hero.name):'Загрузите фото товара';
    $('hero-hint').textContent=hero?'Можно добавить ещё фотографии.':'Добавьте один или несколько ракурсов.';
    $('hero-drop').classList.toggle('has-file',Boolean(hero));
    $('clear-hero').hidden=!hero;
    for(const id of fileIds.filter(v=>v!=='hero')){
      const count=$(id).files.length;
      $('file-'+id).textContent=count===1?$(id).files[0].name:count>1?`${count} файла(ов)`:placeholders[id];
      $(id).closest('.mini-upload').classList.toggle('has-file',Boolean(count));
      const clear=$('clear-'+id)||document.querySelector(`[data-clear="${id}"]`);
      if(clear)clear.hidden=!count;
    }
    $('inspect-btn').disabled=isBusy||!$('documents').files.length;
    $('inspect-btn').hidden=!$('documents').files.length;
    const count=fileIds.reduce((total,id)=>total+$(id).files.length,0);
    $('file-feedback').textContent=count?`Загружено файлов: ${count}. Назначение каждого покажем до запуска.`:'Сначала добавьте фотографию товара.';
  }
  function refreshStyle(){
    document.querySelectorAll('[data-style]').forEach(button=>{
      const active=button.dataset.style===get('style');
      button.classList.toggle('is-active',active);
      button.setAttribute('aria-pressed',String(active));
    });
  }
  function updateAi(){
    $('ai-description').textContent=apiReady?
      'OpenAI Images создаёт фон для каждого формата.':
      'OpenAI недоступен. Бесплатная сборка по явному выбору.';
    $('use-openai').disabled=!apiReady;
    $('use-openai').closest('.ai-choice').classList.toggle('is-disabled',!apiReady);
    for(const id of ['mode-hybrid','mode-ai-pro']){
      $(id).disabled=!apiReady;
      $(id).closest('label').classList.toggle('is-disabled',!apiReady);
    }
    $('hybrid-mode-hint').textContent=apiReady?
      'ИИ выбирает главный акцент, композицию и графику для 4:3 и 9:16. Фото, логотип, маркировку и данные добавляет PromoEditor. PNG, JPEG и SVG.':
      'Недоступно: на сервере не подключён OpenAI. Выберите бесплатный вариант.';
    refreshGenerationMode();
  }

  function isAiPro(){return checked('mode-ai-pro');}
  function isHybrid(){return checked('mode-hybrid');}
  function sideA(){return checked('side-a')&&!isAiPro()&&(isHybrid()||!checked('use-openai'));}
  function isStudio(){return sideA()&&!isHybrid();}
  let fullAiPosterSet=null;
  function invalidateFullAiPosters(){
    fullAiPosterSet=null;
    $('openai-poster-results').hidden=true;
  }

  function refreshGenerationMode(){
    const ai=isAiPro();
    const hybrid=isHybrid();
    if(hybrid)$('use-openai').checked=true;
    $('use-openai').disabled=hybrid || !apiReady;
    $('use-openai').closest('.ai-choice').classList.toggle('is-disabled',!apiReady);
    const simple=$('quick-ai-toggle');
    const paidInTemplate=!hybrid&&!ai&&checked('use-openai');
    $('side-a-option').hidden=ai||paidInTemplate;
    $('design-actions').closest('label').hidden=!paidInTemplate;
    for(const option of document.querySelectorAll('[data-style=graphite],[data-style=minimal]'))
      option.hidden=hybrid;
    simple.checked=hybrid||paidInTemplate;
    simple.disabled=!apiReady||ai;
    if($('verify-posters'))$('verify-posters').disabled=!apiReady||!hybrid||isBusy;
    if($('verify-posters-option'))$('verify-posters-option').hidden=!hybrid;
    simple.closest('.one-ai-choice').classList.toggle('is-disabled',!apiReady||ai);
    $('quick-ai-description').textContent=apiReady
      ?(ai
        ?'Экспериментальные AI-концепции: параметры и стоимость указаны в разделе «Дополнительно».'
        :hybrid
          ?'ИИ оформляет весь плакат и выделяет один из ваших тезисов или модель. Фото и логотип берём из ваших файлов. Разметку борта можно проверить до оплаты.'
          :paidInTemplate
            ?'AI генерирует два фона по обычному шаблону — 2 платных запроса, без AI-арт-директора.'
            :'Без AI: бесплатная сборка по локальному шаблону.')
      :'OpenAI не подключён. Бесплатный макет можно создать без AI.';
    if(isStudio())$('quick-ai-description').textContent='Студийный фон и тени без OpenAI. Номер и логотип появятся на обоих плакатах.';
    // Retired expert, demo and duplicate AI actions are not part of the
    // production flow. Preserve their DOM for existing handlers, but NEVER
    // reveal additional paid buttons from an old mode switch.
    for(const id of ['ai-creative-settings','ai-concepts-workflow',
      'openai-posters-workflow','prompt-workflow','expert-prompt'])
      $(id).hidden=true;
    $('generate-btn').textContent=preparing?'Проверяем задание…':'Проверить задание →';
    $('generate-btn').disabled=preparing||isBusy||Boolean(pendingPaidTask)||(ai && selectedAiConcept===null);
    $('generate-concepts-btn').disabled=isBusy||!apiReady;
    $('generate-ai-posters-btn').disabled=isBusy||!apiReady;
    updatePendingTaskControls();
    if(!isBusy&&pendingPaidTask){
      setStatus('Статус оплаченной задачи неизвестен','Проверьте её статус бесплатно. Новая генерация заблокирована.');
    }else if(!isBusy){
      if(ai){
        setStatus(apiReady?'AI PRO · OpenAI':'AI PRO недоступен',
          apiReady?'Сначала выберите один из трёх AI-дизайнов. Эталон не обязателен.':
            'На сервере нет OPENAI_API_KEY. Доступен быстрый шаблон.');
      }else if(hybrid){
        setStatus('Два плаката с ИИ · 4:3 и 9:16',
          checked('verify-posters')?'До 2 запросов Images и 2 Responses с учётом сверки.':
            'До 2 запросов Images и 1 Responses. Оплата после подтверждения.');
      }else{
        setStatus(checked('use-openai')?'Шаблон с AI-фоном':'Без AI · бесплатно',
          checked('use-openai')?'Два платных запроса. Сохраним ваши фотографии и данные.':
            isStudio()?'Вариант A · 4:3 и 9:16. Без платных запросов.':'Два макета по шаблону · 4:3 и 9:16. Платных запросов нет.');
      }
    }
  }

  function invalidateAiConcepts(){
    invalidateFullAiPosters();
    aiConceptSet=null;
    selectedAiConcept=null;
    $('ai-concept-cards').replaceChildren();
    $('ai-concept-cards').hidden=true;
    $('ai-concepts-status').textContent=
      'Материалы или бриф изменились. Создайте новые AI-концепции для актуальных данных.';
    refreshGenerationMode();
  }

  function renderAiConcepts(){
    const panel=$('ai-concept-cards');
    panel.replaceChildren();
    if(!aiConceptSet?.concepts?.length){panel.hidden=true;return;}
    panel.hidden=false;
    for(const item of aiConceptSet.concepts){
      const card=document.createElement('article');
      card.className='ai-concept-card'+(item.index===selectedAiConcept?' is-selected':'');
      const gallery=document.createElement('div');
      gallery.className='ai-concept-previews';
      for(const [format,label,shape] of [
        ['4x3','Горизонтальный · 4:3','landscape'],
        ['9x16','Вертикальный · 9:16','portrait']
      ]){
        const preview=document.createElement('a');
        preview.href=item.previews[format];preview.target='_blank';preview.rel='noopener';
        preview.className='ai-concept-preview ai-concept-preview--'+shape;
        preview.setAttribute('aria-label','Открыть '+label+' концепции '+item.name);
        const image=document.createElement('img');
        image.src=item.previews[format];
        image.alt=label+' · концепция '+(item.index+1)+': '+item.name;
        image.loading='lazy';
        image.addEventListener('error',()=>{
          // Avoid a broken-image icon + huge alt text (seen on the 3rd 9:16
          // card). Keep the original URL so users can retry without
          // triggering another paid OpenAI request.
          const warning=document.createElement('span');
          warning.className='ai-preview-error';
          warning.textContent='Превью не загрузилось · открыть файл';
          image.replaceWith(warning);
        },{once:true});
        const name=document.createElement('span');name.textContent=label;
        preview.append(image,name);
        const repair=item.layout_repair?.[format];
        if(repair==='fallback' || repair==='repaired'){
          const notice=document.createElement('span');
          notice.className='ai-layout-repair ai-layout-repair--'+repair;
          notice.textContent=repair==='fallback'
            ?'Резервная сетка вместо AI-композиции'
            :'Геометрия AI-композиции исправлена';
          preview.appendChild(notice);
        }
        gallery.appendChild(preview);
      }
      card.appendChild(gallery);
      const heading=document.createElement('strong');
      heading.textContent=String.fromCharCode(65+item.index)+' · '+item.name;
      card.appendChild(heading);
      const caption=document.createElement('p');caption.textContent=item.rationale;
      card.appendChild(caption);
      const choose=document.createElement('button');choose.type='button';
      choose.textContent=item.index===selectedAiConcept?'✓ Концепция выбрана':'Выбрать эту концепцию';
      choose.setAttribute('aria-pressed',String(item.index===selectedAiConcept));
      choose.addEventListener('click',()=>{
        selectedAiConcept=item.index;
        renderAiConcepts();refreshGenerationMode();
        $('ai-concepts-status').textContent='Выбрана концепция '+String.fromCharCode(65+item.index)+
          '. Нажмите «Собрать выбранную AI-концепцию».';
      });
      card.appendChild(choose);panel.appendChild(card);
    }
  }

  async function generateFullAiPosters(){
    if(isBusy||pendingPaidTask)return;
    clearError();
    if(!apiReady){showError('Для генерации AI-постеров необходим OpenAI API.');return;}
    if(!get('model').trim()){showError('Укажите модель техники.','model');return;}
    const invalid=validateFiles();if(invalid){showError(invalid);return;}
    if(!$('hero').files.length&&!$('detail').files.length){
      showError('Для AI-постера загрузите фото рекламируемой техники.');return;
    }
    if(window.PromoAssets?.hasFiles()&&!window.PromoAssets.isReady()){
      showError('Сначала проанализируйте материалы и подтвердите выбор.');return;
    }
    if(!window.confirm('Создать два платных AI-постера? До 3 вызовов OpenAI Images, возможен платный выбор фото. Результат PNG/JPEG, не SVG.'))return;
    invalidateFullAiPosters();busy(true);
    $('openai-posters-status').textContent=
      'OpenAI создаёт два цельных растровых плаката с типографикой. До 3 Images, возможен платный выбор фото. Текст нужно сверить.';
    setStatus('Художественная генерация OpenAI',
      'Готовим два полностью AI-созданных растровых изображения 4:3 и 9:16.','working');
    try{
      const form=new FormData();
      form.append('payload',JSON.stringify(formBrief()));
      if(window.PromoAssets)window.PromoAssets.append(form);
      else fileIds.forEach(id=>appendFiles(form,id));
      form.append('model',get('image-model'));
      form.append('quality',get('image-quality'));
      const response=await fetch('/api/ai-posters',{method:'POST',body:form});
      if(!response.ok)throw new Error(await readError(response));
      const result=await response.json();
      if(!result.images?.['4x3']||!result.images?.['9x16']||!result.zip)
        throw new Error('OpenAI не вернул оба формата.');
      fullAiPosterSet=result;
      for(const fmt of ['4x3','9x16']){
        $('openai-poster-img-'+fmt).src=result.images[fmt];
        $('openai-poster-link-'+fmt).href=result.images[fmt];
      }
      $('openai-posters-download').href=result.zip;
      $('openai-poster-results').hidden=false;
      $('openai-posters-status').textContent=
        'Два AI-постера готовы. '+(result.reference_used
          ?'Эталон использован только как ориентир стиля. '
          :'Эталон не требовался. ')+
        'Проверьте все надписи, характеристики, цену, контакты и конструкцию техники.';
      setStatus('AI-постеры готовы',
        'Скачайте PNG/JPEG/ZIP. Это цельные растровые макеты, не редактируемый SVG.','done');
    }catch(error){
      $('openai-posters-status').textContent='Не удалось создать оба постера.';
      setStatus('Ошибка генерации OpenAI','Проверьте причину до следующей платной попытки.');
      showError(error.message||'Ошибка художественной AI-генерации.');
    }finally{busy(false);}
  }

  async function generateAiConcepts(){
    if(isBusy||pendingPaidTask)return;
    clearError();
    if(!apiReady){showError('Для AI PRO требуется OPENAI_API_KEY. Переключитесь на быстрый шаблон.');return;}
    if(!get('model').trim()){showError('Укажите модель товара.','model');return;}
    const invalid=validateFiles();if(invalid){showError(invalid);return;}
    if(window.PromoAssets?.hasFiles()&&!window.PromoAssets.isReady()){
      showError('Сначала проанализируйте материалы и подтвердите выбор.');return;
    }
    invalidateAiConcepts();busy(true);
    $('ai-concepts-status').textContent='OpenAI разрабатывает три композиции для 4:3 и 9:16…';
    setStatus('Создаём AI-концепции','Планирование дизайна — один платный запрос к OpenAI.','working');
    try {
      const form=new FormData();
      form.append('payload',JSON.stringify(formBrief()));
      if(window.PromoAssets)window.PromoAssets.append(form);
      else fileIds.forEach(id=>appendFiles(form,id));
      form.append('design_style',get('design-style'));
      form.append('design_goal',get('design-goal'));
      const response=await fetch('/api/concepts',{method:'POST',body:form});
      if(!response.ok)throw new Error(await readError(response));
      const result=await response.json();
      if(!result?.concept_set_id||result.concepts?.length!==3)
        throw new Error('Не удалось получить три полноценные концепции.');
      aiConceptSet=result;selectedAiConcept=null;
      renderAiConcepts();refreshGenerationMode();
      const fallbackCount=result.concepts.reduce((total,item)=>
        total+Object.values(item.layout_repair||{}).filter(v=>v==='fallback').length,0);
      const completeness=fallbackCount
        ?'Получены три варианта, но '+fallbackCount+
          ' из шести макетов используют резервную сетку вместо композиции AI. '
        :'Три концепции готовы. ';
      const referenceNote=result.reference_used
        ?'Загруженный эталон использован только как ориентир стиля. '
        :'Рекламный эталон не передавался — сходство с образцом не оценивалось. ';
      $('ai-concepts-status').textContent=completeness+referenceNote+
        'Сравните оба формата у каждой концепции.';
      $('ai-concepts-workflow').scrollIntoView({behavior:'smooth',block:'center'});
    }catch(error){
      $('ai-concepts-status').textContent='Не удалось создать концепции.';
      showError(error.message||'Ошибка AI-концепций.');
    }finally{busy(false);}
  }

  function validateFiles(){
    const all=fileIds.flatMap(id=>Array.from($(id).files));
    if(all.length>16)return 'Слишком много вложений: не более 16 файлов за один комплект.';
    // Можно загрузить несколько референсов: только два будут выбраны.
    if(all.some(file=>file.size>20*1024*1024))return 'Один из файлов больше 20 МБ. Уменьшите его размер.';
    if(all.reduce((sum,file)=>sum+file.size,0)>68*1024*1024)return 'Общий размер вложений не должен превышать 68 МБ.';
    return window.PromoAssets?.validate()||'';
  }
  function busy(on){
    isBusy=on;
    $('side-a').disabled=on;
    $('generate-btn').disabled=on;
    if($('new-variation-btn'))$('new-variation-btn').disabled=on;
    if($('verify-posters'))$('verify-posters').disabled=on||!apiReady||!isHybrid();
    refreshRefinementControls();
    $('generate-concepts-btn').disabled=on || !apiReady;
    $('generate-ai-posters-btn').disabled=on || !apiReady;
    $('build-prompt-btn').disabled=on;
    $('analyze-assets-btn').disabled=on;
    $('asset-rebuild').disabled=on;
    $('reset-btn').disabled=on;
    $('approved-preset-btn').disabled=on;
    $('inspect-btn').disabled=on||!$('documents').files.length;
    $('loading').hidden=!on;
    if(on){
      $('loading').querySelector('strong').textContent='Подготавливаем материалы…';
      $('loading').querySelector('small').textContent='Ожидаем текущий этап сервера.';
    }
    const button=$('generate-btn');
    if(on)button.textContent='Создаём изображения…';
    else refreshGenerationMode();
    updatePendingTaskControls();
  }
  function appendFiles(form,id){for(const file of $(id).files)form.append(id,file,file.name);}
  function download(path){
    if(!path)return;
    const link=document.createElement('a');
    link.href=path;link.download=path.split('/').pop();document.body.appendChild(link);link.click();link.remove();
  }
  function markPromptStale(){
    promptDirty=true;
    $('promo-prompt-status').classList.add('is-stale');
    $('promo-prompt-status').textContent='Поля изменились. Сформируйте промпт заново, чтобы учесть актуальные данные.';
  }
  async function buildPrompt(){
    if(!get('model').trim())throw new Error('Сначала укажите модель товара.');
    const response=await fetch('/api/prompt',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...formBrief(),asset_report:window.PromoAssets?.getReport()||null})
    });
    if(!response.ok)throw new Error(await readError(response));
    const result=await response.json();
    $('promo-prompt').value=result.prompt;
    promptDirty=false;
    $('promo-prompt-status').classList.remove('is-stale');
    $('promo-prompt-status').textContent='Промпт собран из формы бесплатно. Можно дополнить его своими словами.';
    return result.prompt;
  }

  // The same UI is used for a freshly completed task or a restored task
  // after the browser was refreshed mid-generation. Never pay twice.
  function presentGeneratedResult(){
    if(!latest?.images)return;
    briefReview.showSnapshot(latest.job_id);
      const gaps=(latest.warnings||[]).filter(w=>/ТТХ|Габариты|Цена не указана/.test(w)).slice(0,4);
      $('result-warnings').hidden=!gaps.length;
      $('result-warning-items').replaceChildren();
      for(const message of gaps){
        const item=document.createElement('li');item.textContent=message;
        $('result-warning-items').appendChild(item);
      }
      window.dispatchEvent(new CustomEvent('promoeditor:generated',{detail:latest}));
      // Show actual paid Image outputs (or SVG-derived previews in non-full-AI modes).
      // This preview performs NO additional model calls.
      for(const fmt of ['4x3','9x16']){
        const path=latest.images?.[fmt];
        if(path){
          $('generated-preview-'+fmt).src=path;
          $('generated-preview-link-'+fmt).href=path;
        }
      }
      const technical=latest.technical_sheet;
      const showTechnical=Boolean(technical?.png&&technical?.svg);
      $('generated-preview-link-technical').hidden=!showTechnical;
      $('technical-sheet-downloads').hidden=!showTechnical;
      if(showTechnical){
        $('generated-preview-technical').src=technical.png;
        $('generated-preview-link-technical').href=technical.png;
      }
      $('download-technical-png').disabled=!showTechnical;
      $('download-technical-svg').disabled=!showTechnical;
      $('generated-previews').hidden=false;
      $('download-panel').hidden=false;
      const rasterOnly=Boolean(latest.raster_only);
      const studio=latest.generation_mode==='protected_local';
      const protectedMode=studio||latest.generation_mode==='protected';
      const hasReview=rasterOnly||protectedMode;
      if($('new-variation-btn'))$('new-variation-btn').hidden=studio||!hasReview||Boolean(latest.refinement);
      if($('poster-review-status')){
        const review=latest.poster_review;
        $('poster-review-status').hidden=!hasReview||studio;
        if(!hasReview&&$('poster-review-details'))$('poster-review-details').hidden=true;
        if(hasReview){
          const messages={issues_found:'НЕ ДЛЯ ПУБЛИКАЦИИ: AI-сверка выявила расхождения или непроверенные данные: '+(review?.issues_count??'—')+'.',no_issues_detected:'AI-сверка не выявила расхождений в проверенных полях. Это не гарантия точности.',unavailable:'AI-сверка недоступна; изображения сохранены, требуется ручная сверка.',not_requested:'AI-сверка не запускалась; требуется ручная сверка.'};
          $('poster-review-status').textContent=(latest.review_pending?
            'Плакаты уже доступны. AI-сверка выполняется отдельно; в скачанном сейчас ZIP она отмечена как незавершённая. После окончания скачайте обновлённый ZIP.':
            (messages[review?.status]||messages.not_requested)+(review?.reason?' '+review.reason:''))+
            ' Подробности в poster_review.json. Не публикуйте без проверки.';
          const details=$('poster-review-details');
          if(details){
            details.replaceChildren();
            for(const fmt of ['4x3','9x16']){
              const report=review?.formats?.[fmt];
              if(!report)continue;
              const items=[
                ...(report.vehicle_check?.issues||[]),
                ...(report.visuals||[]).filter(x=>x.status!=='no_issue_detected').map(x=>x.observation||x.id),
                ...(report.fields||[]).filter(x=>x.status!=='match').map(x=>x.label+': ожидается «'+x.expected+'», обнаружено «'+(x.observed||'не подтверждено')+'»')
              ];
              for(const message of items.slice(0,8)){
                const item=document.createElement('li');
                item.textContent=fmt+' — '+message;
                details.appendChild(item);
              }
              if(items.length>8){
                const item=document.createElement('li');
                item.textContent=fmt+' — остальные замечания в poster_review.json';
                details.appendChild(item);
              }
            }
            details.hidden=!details.childElementCount;
          }
        }
      }
      $('download-title').textContent=protectedMode?'Готовы два плаката с исходным фото':rasterOnly?
        (latest.review_pending?'Плакаты доступны — сверка продолжается':'AI-черновики для проверки'):'Файлы готовы к скачиванию';
      for(const id of ['download-all','download-4x3','download-9x16','download-jpeg-4x3','download-jpeg-9x16'])
        $(id).disabled=false;
      for(const fmt of ['4x3','9x16']){
        const svgButton=$('download-svg-'+fmt);
        svgButton.disabled=rasterOnly||!latest.corel?.[fmt];
        svgButton.parentElement.hidden=rasterOnly;
      }
      $('individual-downloads').querySelector('summary').textContent=rasterOnly
        ?'Скачать отдельные PNG или JPEG'
        :'Скачать отдельные PNG, JPEG или SVG';
      const svgGuide='В ZIP по две версии каждого плаката. Откройте curves_*.svg для печати без установки шрифтов или corel_*.svg для правки текста. ';
      document.querySelector('.prompt-download-note').textContent=rasterOnly
        ?'ZIP содержит PNG/JPEG без обрезки, исходные AI-растры без полей, approved_copy.json, export_geometry.json, poster_review.json, оригинал чертежа при наличии и исходные фото. Текст растра не редактируется, SVG нет.'
        :svgGuide+(protectedMode
          ?'Также в архиве есть PNG, JPEG, исходники, проверенные данные и отчёт о слоях protection.json.'
          :showTechnical
            ?'Чертёж и характеристики сохранены в техническом листе. Версия без шрифтов — technical_sheet_curves.svg.'
            :'В архив также входят PNG, JPEG и исходные материалы.');
      document.querySelector('.result-disclaimer').textContent=protectedMode
        ?'Проверена целостность исходных слоёв в обоих SVG. '+
          (latest.protection?.placement?.variant==='A'?'Вариант A · номер '+latest.protection.placement.number+' и логотип из предпросмотра. ':latest.protection?.placement?'Наклейка размещена в подтверждённой области. ':'Маркировка на фото сохранена. ')+
          (latest.protection?.adjusted_layouts?.length?'Размещение адаптировано под объём текста. ':'')+
          (latest.protection?.formats?.['4x3']?.copy_verified&&latest.protection?.formats?.['9x16']?.copy_verified?'Текст обоих SVG совпадает с утверждёнными полями. ':'')+
          'Проверьте фон, контуры и читаемость обоих плакатов перед публикацией.'
        :rasterOnly
        ?'AI создал весь художественный дизайн и текст. Габариты — текстом, оригинал чертежа сохранён отдельно. ОБЯЗАТЕЛЬНО сверьте растр с approved_copy.json и оригиналами. Не публикуйте без ручного утверждения.'
        :'Текст и числа вставлены точно из вашей формы; AI лишь подбирал шрифт, цвет и масштаб. Проверьте читаемость, фотографию и логотип. SVG можно исправить в CorelDRAW.';
      setStatus(rasterOnly?'Требуется проверка':'Готово',rasterOnly
        ?('Сохранены два AI-черновика 4:3 и 9:16 без обрезки; ребрендирован только прицеп на фото «'+(latest.selected_photo?.name||'выбранное главное')+'». Проверьте все факты.')
        :(studio?'Вариант A без OpenAI':protectedMode?'Оформление ИИ с исходным фото':isAiPro()?'Выбранный AI-дизайн':'Шаблон')+': PNG, JPEG, CorelDRAW SVG и ZIP готовы.','done');
      presentRefinement();
      $('download-panel').scrollIntoView({behavior:'smooth',block:'start'});
  }

  let refineImage=null,refineDrag=null,refineLoad=0;
  const refineFormats=['4x3','9x16'];
  function canRefine(){
    return Boolean(latest?.raster_only&&/^[a-f0-9]{32}$/.test(latest?.job_id||'')&&latest.export_geometry);
  }
  function pendingBleeds(){
    if(!canRefine())return [];
    return refineFormats.filter(fmt=>{
      const g=latest.export_geometry[fmt];
      return g?.content_box&&g?.target_size&&
        !['complete','not_needed'].includes(g?.outpaint?.status)&&
        (g.content_box[0]!==0||g.content_box[1]!==0||
         g.content_box[2]!==g.target_size[0]||g.content_box[3]!==g.target_size[1]);
    });
  }
  function refreshRefinementControls(){
    if($('refine-import'))$('refine-import').disabled=isBusy;
    if($('refine-import-file'))$('refine-import-file').disabled=isBusy;
    if(!$('refine-panel'))return;
    const available=canRefine();
    const needsBleed=available&&pendingBleeds().length>0;
    $('refine-expand').hidden=!needsBleed;
    $('refine-expand').disabled=isBusy||Boolean(pendingPaidTask)||!apiReady||!needsBleed;
    $('refine-repair').disabled=isBusy||Boolean(pendingPaidTask)||!apiReady||!available||!refineImage;
    $('refine-review-only').disabled=isBusy||Boolean(pendingPaidTask)||!apiReady||!available;
    for(const id of ['refine-format','refine-issue','refine-region','refine-instruction','refine-review'])
      $(id).disabled=isBusy;
  }
  function regionValue(){
    const parts=get('refine-region').split(',').map(v=>v.trim());
    if(parts.length!==4||parts.some(v=>!/^\d+$/.test(v)))return null;
    const rect=parts.map(Number);
    if(!refineImage||!rect.every(Number.isSafeInteger)||
       !(0<=rect[0]&&rect[0]<rect[2]&&rect[2]<=refineImage.naturalWidth&&
         0<=rect[1]&&rect[1]<rect[3]&&rect[3]<=refineImage.naturalHeight))return null;
    return rect;
  }
  function drawRefineRegion(){
    const canvas=$('refine-canvas');
    if(!canvas||!refineImage)return;
    const ctx=canvas.getContext('2d');
    ctx.clearRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(refineImage,0,0,canvas.width,canvas.height);
    const rect=regionValue();
    if(rect){
      ctx.fillStyle='rgba(255,40,60,.15)';
      ctx.fillRect(rect[0],rect[1],rect[2]-rect[0],rect[3]-rect[1]);
      ctx.strokeStyle='#ed2648';ctx.lineWidth=Math.max(3,canvas.width/350);
      ctx.strokeRect(rect[0],rect[1],rect[2]-rect[0],rect[3]-rect[1]);
    }
  }
  function refillIssueOptions(){
    const select=$('refine-issue');
    if(!select)return;
    select.replaceChildren(new Option('Выбрать область вручную',''));
    const report=latest?.poster_review?.formats?.[get('refine-format')]||{};
    const fields=report.fields||[];
    const benefits=fields.filter(v=>v.id?.startsWith('benefit_'));
    const add=(label,field)=>{
      const option=new Option(label,'issue-'+select.options.length);
      option.dataset.field=JSON.stringify(field);
      select.appendChild(option);
    };
    if(benefits.some(v=>v.status!=='match')){
      add('Восстановить весь блок преимуществ ('+benefits.length+')',{
        region:null,instruction:'В выделенном блоке разместить все преимущества полностью, '
          +'читабельно, каждое отдельным пунктом, без изменения других блоков: '
          +benefits.map(v=>v.expected).join(' | ')+'. Без общих замен и выдуманных тезисов.'
      });
    }
    fields.filter(v=>v.status!=='match').forEach(v=>{
      add(v.label+': '+(v.observed||'не подтверждено'),v);
    });
    const visualLabels={price_integrity:'Цена / НДС',pictograms:'Пиктограммы',
      claim_integrity:'Рекламные утверждения',logo:'Логотип',product:'Техника',
      source_geometry:'Геометрия',drawing_consistency:'Чертёж и размеры',
      readability:'Читаемость',unwanted_blueprint:'Лишний чертёж'};
    for(const v of (report.visuals||[]).filter(v=>v.status!=='no_issue_detected')){
      let instruction='Исправить только замечание в выделенной области: '+(v.observation||visualLabels[v.id]||v.id)+'. ';
      if(v.id==='price_integrity'){
        const price=fields.find(f=>f.id==='price')?.expected;
        instruction+='Убрать лишние и искажённые дубли, сохранить единственный уже верный ценовой блок'
          +(price?' «'+price+'»':'')+'. Не добавлять новую цену или повторную отметку НДС.';
      }else if(v.id==='pictograms'){
        instruction+='Заменить только ошибочные значки подходящими по смыслу; если это невозможно, убрать их, сохранив подписи, значения, фон и читаемость.';
      }else{
        instruction+='Не менять верные числа, надписи, логотип и соседние элементы.';
      }
      add((visualLabels[v.id]||'Визуальная ошибка')+': '+(v.observation||'проверьте вручную'),
          {region:v.region,instruction});
    }
  }
  function loadRefinePreview(){
    const canvas=$('refine-canvas');
    if(!canvas)return;
    const stamp=++refineLoad;
    refineImage=null;refineDrag=null;canvas.hidden=true;
    $('refine-region').value='';$('refine-instruction').value='';
    refillIssueOptions();refreshRefinementControls();
    if(!canRefine())return;
    const image=new Image();
    image.onload=()=>{
      if(stamp!==refineLoad)return;
      refineImage=image;canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
      canvas.hidden=false;drawRefineRegion();refreshRefinementControls();
    };
    image.onerror=()=>{
      if(stamp===refineLoad)$('refine-status').textContent='Не удалось открыть PNG. Импортируйте сохранённый ZIP.';
    };
    image.src=latest.images[get('refine-format')];
  }
  function presentRefinement(){
    if(!$('refine-panel'))return;
    const available=canRefine();
    $('refine-panel').hidden=!available;
    $('outpaint-status').hidden=!available;
    if(!available){refineImage=null;return;}
    const notes=refineFormats.map(fmt=>{
      const g=latest.export_geometry[fmt]||{};
      const state=g.outpaint?.status;
      return fmt+': '+(state==='complete'?'AI-дорисовка выполнена; проверьте стыки':
        state==='not_needed'?'точные пропорции, дорисовка не нужна':state==='failed'?'дорисовка не завершена; сохранены поля':
        'исходный черновик; поля ещё не дорисованы');
    });
    $('outpaint-status').textContent=notes.join(' · ');
    const rev=latest.refinement;
    $('refine-status').textContent=rev?.status==='failed'?(rev.reason||'Операция не завершена; исходный ZIP сохранён.'):
      rev?.action==='review'?'Изображения не изменены. Состояние новой сверки указано в отчёте выше.':
      rev?.status==='complete'?'Новый ZIP создан. Изменены форматы: '+(rev.changed_formats||[]).join(', ')+'. Исходный ZIP не изменён.':
      rev?.status==='no_change'?'Новые пиксели не получены. Исходный комплект сохранён.':
      'Исходный ZIP не изменяется. Новая версия сохраняется отдельно.';
    loadRefinePreview();
  }
  function pickRefineIssue(){
    const selected=$('refine-issue').selectedOptions[0];
    if(!selected?.dataset.field)return;
    const field=JSON.parse(selected.dataset.field);
    $('refine-instruction').value=field.instruction||('Строка «'+field.label+'»: должно быть ровно «'+field.expected+
      '». Удалить ошибочные и дублирующиеся символы, не изменяя соседние строки и оформление.');
    const box=field.region;
    if(refineImage&&Array.isArray(box)&&box.length===4){
      const w=refineImage.naturalWidth,h=refineImage.naturalHeight;
      $('refine-region').value=[Math.floor(box[0]*w/1000),Math.floor(box[1]*h/1000),
        Math.ceil(box[2]*w/1000),Math.ceil(box[3]*h/1000)].join(', ');
    }else $('refine-region').value='';
    drawRefineRegion();
  }
  function refinePoint(event){
    const c=$('refine-canvas'),bounds=c.getBoundingClientRect();
    return [Math.max(0,Math.min(c.width,Math.round((event.clientX-bounds.left)*c.width/bounds.width))),
            Math.max(0,Math.min(c.height,Math.round((event.clientY-bounds.top)*c.height/bounds.height)))];
  }
  async function importExistingBundle(){
    if(isBusy)return;
    clearError();
    const file=$('refine-import-file')?.files[0];
    if(!file){showError('Выберите ранее скачанный ZIP PromoEditor.');return;}
    if(file.size>68*1024*1024){showError('ZIP превышает 68 МБ.');return;}
    busy(true);
    setStatus('Открываем сохранённый комплект','Это бесплатная операция без OpenAI.','working');
    try{
      const form=new FormData();form.append('archive',file,file.name);
      const response=await fetch('/api/poster-archive/import',{method:'POST',body:form});
      if(!response.ok)throw new Error(await readError(response));
      latest=await response.json();
      presentGeneratedResult();
      $('refine-panel').open=true;
    }catch(error){showError(error.message||'Не удалось открыть ZIP.');}
    finally{busy(false);}
  }
  async function runRefinement(action){
    if(isBusy||pendingPaidTask||!apiReady||!canRefine())return;
    clearError();
    const format=get('refine-format'),region=regionValue(),instruction=get('refine-instruction').trim();
    const reviewOnly=action==='review';
    const count=reviewOnly?0:action==='expand'?pendingBleeds().length:1;
    if(!reviewOnly&&!count)return;
    if(action==='repair'){
      if(!region||region[2]-region[0]<6||region[3]-region[1]<6||
         (region[2]-region[0])*(region[3]-region[1])>refineImage.naturalWidth*refineImage.naturalHeight/2){
        showError('Выделите локальную область от 6 пикселей, не более половины плаката.');return;
      }
      if(!instruction||instruction.length>2500){showError('Укажите точную правку.');return;}
    }
    const verify=reviewOnly||checked('refine-review');
    const confirmation=reviewOnly?
      'Проверить оба существующих плаката без изменения изображений. 0 Images-запросов, до 1 платного Responses-запроса при достаточной памяти. Исходный ZIP не меняется; автоматических повторов нет. Продолжить?':
      (action==='expand'?'Дорисовать только поля существующих плакатов. ':'Исправить только выбранную область '+format+'. ')+
      'До '+count+' платных Images-запросов.'+(verify?' При изменении изображений — ещё 1 платный Responses-запрос.':' Повторная AI-сверка отключена.')+
      ' Центральная защищённая область или остальные пиксели сохраняются. Исходный ZIP не изменяется. Автоповторов нет. Продолжить?';
    if(!window.confirm(confirmation))return;
    const form=new FormData();
    form.append('generation_mode','refine_posters');
    form.append('source_job',latest.job_id);
    form.append('refine_action',action);
    form.append('refine_format',format);
    form.append('refine_region',JSON.stringify(region));
    form.append('refine_instruction',instruction);
    form.append('refine_attempt',Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join(''));
    form.append('verify_posters',String(verify));
    form.append('model',get('image-model'));form.append('quality',get('image-quality'));
    busy(true);
    setStatus('Дорабатываем оплаченный комплект','Не создаём новые базовые плакаты.','working');
    try{
      const response=await fetch('/api/generate/start',{method:'POST',body:form});
      if(!response.ok)throw new Error(await readError(response));
      const result=await response.json();
      rememberPaidTask(result.task_id);
      latest=await pollAiGeneration(result.task_id);
      presentGeneratedResult();
      $('refine-panel').open=true;
    }catch(error){showError(error.message||'Не удалось доработать комплект. Исходный ZIP сохранён.');}
    finally{busy(false);}
  }

  function reviewState(){
    return JSON.stringify([formBrief(),isHybrid(),isAiPro(),sideA(),checked('use-openai'),
      checked('verify-posters'),checked('use-demo'),get('image-model'),get('image-quality'),
      window.PromoAssets.revision(),selectedAiConcept]);
  }

  async function prepareGeneration(newVariation,paid){
    const state=reviewState();
    const ensureCurrent=()=>{
      if(state!==reviewState()||isBusy||pendingPaidTask)
        throw new Error('Пока шла проверка, задание изменилось. Проверьте его ещё раз.');
    };
    if(window.PromoAssets.hasFiles()&&!window.PromoAssets.isReady()){
      setStatus('Проверяем материалы','Выбираем файлы без платных запросов.','working');
      const report=await window.PromoAssets.analyze(formBrief(),{freeOnly:true});
      if(!report)throw new Error('Дождитесь окончания анализа и повторите проверку.');
    }
    const selected=window.PromoAssets?.getReport?.();
    if(!selected?.selected_assets?.primary_photo&&!checked('use-demo'))
      throw new Error('Не выбрано главное фото. Нажмите на нужный ракурс под загруженными файлами.');
    ensureCurrent();
    const payload=formBrief();
    if(payload.show_roi){
      for(const key of Object.keys(payload.roi))payload.roi[key]=payload.roi[key].replace(/\s/g,'');
      payload.price=payload.price.replace(/\s/g,'');
    }
    const response=await fetch('/api/brief-review',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)
    });
    if(!response.ok)throw new Error(await readError(response));
    const {brief,copy}=await response.json();
    if(sideA()&&(!selected?.selected_assets?.primary_photo||!selected?.selected_assets?.logo))
      throw new Error('Для варианта A выберите основное фото и логотип PNG с прозрачным фоном.');
    const prompt=(isHybrid()||isStudio())?'':
      ((promptDirty||!get('promo-prompt').trim())?await buildPrompt():get('promo-prompt').trim());
    ensureCurrent();
    if(selected!==window.PromoAssets.getReport())throw new Error('Проверьте обновлённый выбор файлов.');
    const accepted=await briefReview.review({brief,copy,report:selected,hybrid:isHybrid(),paid,variantA:sideA(),
      verify:checked('verify-posters'),variation:isHybrid()&&newVariation,demo:checked('use-demo')});
    if(!accepted)return null;
    ensureCurrent();
    if(selected!==window.PromoAssets.getReport())throw new Error('Выбор файлов изменился. Проверьте задание.');
    return {brief,prompt,selected,placement:briefReview.placement()};
  }

  async function generate(newVariation=false){
    if(isBusy||pendingPaidTask)return;
    if(preparing||isDemoLoading)return;
    $('brief-validation-error')?.remove();
    clearError();
    if(!get('model').trim()){
      showError('Укажите название или модель товара — это нужно для заголовка промо-листа.','model');return;
    }
    const invalid=validateFiles();if(invalid){showError(invalid);return;}
    if(checked('show-roi')&&missingRoiInputs()){
      $('pro-workspace').open=true;
      $('advanced-settings').open=true;
      $('data-roi').open=true;
      showError('Экономика включена, но не заполнены все исходные параметры. Введите подтверждённые числа или отключите экономический расчёт.','price');
      return;
    }
    if(isHybrid()&&!apiReady){showError('Для полной AI-генерации требуется OpenAI API. Выберите бесплатный шаблон.');return;}
    if(isHybrid()&&!window.PromoAssets?.hasFiles()&&!$('hero').files.length&&!$('detail').files.length){
      showError('Для полного AI-постера загрузите исходное фото товара.');return;
    }
    if(isAiPro()&&(!aiConceptSet||selectedAiConcept===null)){
      showError('Сначала создайте три AI-концепции и выберите одну из них.');return;
    }
    if(checked('use-openai')&&!apiReady){showError('OpenAI не подключён на сервере. Используйте обычную сборку или настройте ключ в VPS.');return;}
    if(!checked('use-openai')&&!isHybrid()&&!$('hero').files.length&&!$('detail').files.length&&!checked('use-demo')){
      showError('Добавьте фотографию товара. Пример заполняет только данные.');return;
    }
    const paidRendering=isHybrid()||checked('use-openai');
    const issue=briefReview.validate(formBrief(),isHybrid());
    if(issue){
      const field=$(issue[0]);
      const notice=document.createElement('div');
      notice.id='brief-validation-error';
      notice.className='review-warning';
      notice.setAttribute('role','alert');
      notice.textContent=issue[1];
      field.closest('label').after(notice);
      field.addEventListener('input',()=>notice.remove(),{once:true});
      briefReview.jump(issue[0]);
      return;
    }
    let approved;
    preparing=true;
    refreshGenerationMode();
    try{
      approved=await prepareGeneration(newVariation,paidRendering);
      if(!approved)return;
    }catch(error){
      showError(error.message||'Не удалось проверить задание.');
      return;
    }finally{
      preparing=false;
      refreshGenerationMode();
    }
    if(isHybrid()&&newVariation){
      posterVariation=Array.from(crypto.getRandomValues(new Uint8Array(16)),
        n=>n.toString(16).padStart(2,'0')).join('');
      try{window.sessionStorage.setItem('promoeditor-poster-variation',posterVariation);}catch{}
    }
    invalidateResult();busy(true);
    setStatus('Подготавливаем материалы','Проверяем фотографии и создаём оба макета.','working');
    const loadingMessage=$('loading').querySelector('small');
    loadingMessage.textContent=paidRendering
      ?'Готовим оформление. Фото, логотип и текст добавим отдельными слоями в оба формата.'
      :'Формируем два SVG-исходника, PNG и JPEG. Не закрывайте вкладку.';
    const elapsed=$('generate-elapsed');
    const started=Date.now();
    const updateElapsed=()=>{
      const seconds=Math.floor((Date.now()-started)/1000);
      elapsed.textContent='Прошло: '+String(Math.floor(seconds/60)).padStart(2,'0')+':'+String(seconds%60).padStart(2,'0');
    };
    elapsed.hidden=false;
    updateElapsed();
    const elapsedClock=window.setInterval(updateElapsed,1000);
    const slowWarning=window.setTimeout(()=>{
      // A stalled HTTP request may still be rendering on the server. Avoid
      // pretending it was cancelled or encouraging costly duplicate jobs.
      if(!isBusy||pollingPaidTask)return;
      loadingMessage.textContent=paidRendering
        ?'OpenAI всё ещё выполняет запросы. Это может занимать несколько минут. Не запускайте генерацию повторно.'
        :'Создание макета затянулось. Не нажимайте повторно; проверьте нагрузку тестовой службы на VPS.';
      if(!paidRendering)
        setStatus('Бесплатная сборка затянулась',
          'Возможна нехватка оперативной памяти на VPS. Не запускайте второй раз.','working');
    },90000);
    try {
      setStatus(paidRendering?'Создаём AI-постеры':'Создаём оба макета',
        isHybrid()?'OpenAI подбирает композицию и создаёт оформление 4:3 и 9:16. Исходные файлы сохранятся в ZIP.':
          paidRendering?'Создаём макеты с OpenAI. Это платные вызовы.':
          'Горизонтальный 4:3 и вертикальный 9:16, включая редактируемые SVG.','working');
      const {brief,prompt}=approved;
      const form=new FormData();
      form.append('payload',JSON.stringify(brief));
      form.append('prompt',prompt);
      if(approved.selected)form.append('reviewed_assets','true');
      if(window.PromoAssets)window.PromoAssets.append(form);
      else fileIds.forEach(id=>appendFiles(form,id));
      form.append('use_openai',String(isHybrid()||checked('use-openai')));
      form.append('use_demo',String(checked('use-demo')));
      form.append('generation_mode',isStudio()?'protected_local':isAiPro()?'ai_pro':isHybrid()?'protected':'template');
      if((isHybrid()||isStudio())&&approved.placement)form.append('brand_placement',JSON.stringify(approved.placement));
      if(isHybrid()&&posterVariation)form.append('poster_variation',posterVariation);
      if(isHybrid()&&checked('verify-posters'))form.append('verify_posters','true');
      if(isAiPro()){
        form.append('concept_set_id',aiConceptSet.concept_set_id);
        form.append('concept_index',String(selectedAiConcept));
      }
      form.append('model',get('image-model'));
      form.append('quality',get('image-quality'));
      // A paid design workflow must NEVER depend on a single
      // long HTTP request. The server accepts one private task immediately,
      // and this page polls its status without repeating any paid API call.
      const endpoint=isHybrid()?'/api/generate/start':'/api/generate';
      const response=await fetch(endpoint,{method:'POST',body:form});
      if(!response.ok)throw new Error(await readError(response));
      const result=await response.json();
      if(isHybrid()){
        rememberPaidTask(result.task_id);
        reviewedTask=result.task_id;
        latest=await pollAiGeneration(result.task_id);
      }else latest=result;
      if(!isHybrid()||reviewedTask===result.task_id)briefReview.snapshot(latest.job_id);
      reviewedTask='';
      presentGeneratedResult();
    }catch(error){
      setStatus(latest?.review_pending?'Плакаты сохранены, статус сверки неизвестен':'Не удалось создать файлы',
        paidRendering?'Проверьте статус задания. Не повторяйте платную генерацию автоматически.':
          'Проверьте материалы и параметры задания.');
      if(/файл|фото|ракурс|материал/i.test(error.message||'')){
        $('pro-workspace').open=true;
        $('asset-review-details').open=true;
        $('asset-files-details').open=true;
      }
      showError(error.message||'Не удалось завершить генерацию.');
      if(error.recoveryZip){
        const note=document.createElement('p');
        const link=document.createElement('a');
        link.href=error.recoveryZip;
        link.download='ai_failed_generation.zip';
        link.textContent='Скачать сохранённые материалы неудачной генерации (ZIP)';
        note.appendChild(link);
        $('error-box').appendChild(note);
      }
    }finally{
      window.clearTimeout(slowWarning);
      window.clearInterval(elapsedClock);
      elapsed.hidden=true;
      busy(false);
    }
  }
  async function inspect(){
    clearError();
    if(!$('documents').files.length){showError('Сначала приложите документы с характеристиками.');return;}
    const invalid=validateFiles();if(invalid){showError(invalid);return;}
    if(checked('parse-ai')&&!apiReady){showError('OpenAI недоступен. Выключите платный анализ документов.');return;}
    if(checked('parse-ai')&&!window.confirm('Извлечь характеристики с помощью OpenAI? Это отдельный платный запрос.'))return;
    const revision=window.PromoAssets.revision();
    $('inspect-btn').disabled=true;$('inspect-btn').textContent='Извлекаем характеристики…';
    try {
      const form=new FormData();appendFiles(form,'documents');
      form.append('use_ai',String(checked('parse-ai')));
      form.append('requirements',get('design-notes'));
      const response=await fetch('/api/inspect',{method:'POST',body:form});
      if(!response.ok)throw new Error(await readError(response));
      const result=await response.json();
      const ai=result.ai_suggestions;
      const pairsFound=ai&&Array.isArray(ai.specs)?ai.specs.map(v=>[v.label,v.value]).filter(p=>p[0]&&p[1]):result.suggested_specs||[];
      if(revision!==window.PromoAssets.revision())throw new Error('Вложения изменились. Повторите извлечение из документов.');
      $('extract-result').value=asLines(pairsFound);
      briefReview.extracted(result,pairsFound);
      $('extract-summary').textContent=`Обработано: ${(result.files||[]).map(v=>v.file).join(', ')}. ${[...(result.warnings||[]),...(ai?.warnings||[])].join(' ')}`;
      $('pro-workspace').open=true;
      $('advanced-settings').open=true;
      $('data-facts').open=true;
      $('extract-box').hidden=false;
      $('extract-box').scrollIntoView({behavior:'smooth',block:'start'});
    }catch(error){showError(error.message||'Ошибка при извлечении данных.');}
    finally{$('inspect-btn').textContent='Извлечь характеристики из документов →';$('inspect-btn').disabled=isBusy||!$('documents').files.length;}
  }
  function fillBrief(data){
    for(const id of ['brand','model','category','slogan','price','currency','style','accent'])set(id,data[id]);
    set('claims',asLines(data.hero_claims));set('specs',asLines(data.specs));set('benefits',asLines(data.benefits));set('proof-points',asLines(data.proof_points));set('dimensions',asLines(data.dimensions));set('phones',asLines(data.phones));set('design-notes',data.design_notes);set('design-actions',data.design_actions);
    $('vat').checked=Boolean(data.vat);$('show-roi').checked=Boolean(data.show_roi);
    const roi=data.roi||{};
    for(const [id,key] of [['extra-payload','extra_payload'],['distance','distance'],['rate','rate'],['trips','trips'],['years','years'],['baseline-price','baseline_price']])set(id,roi[key]??'');
    $('color-label').textContent=get('accent').toUpperCase();
    markPromptStale();
    updateRoi();refreshStyle();
  }
  function clearForm(){
    for(const id of ['brand','model','category','slogan','design-notes','design-actions','claims','specs','benefits','proof-points','dimensions','price','phones','promo-prompt'])set(id,'');
    invalidateAiConcepts();
    $('side-a').checked=false;
    $('mode-hybrid').checked=apiReady;
    $('mode-ai-pro').checked=false;
    $('mode-template').checked=!apiReady;
    markPromptStale();
    set('currency','₽');set('style','industrial');set('accent','#e31b26');
    $('vat').checked=true;$('show-roi').checked=false;$('use-openai').checked=false;$('use-demo').checked=false;$('parse-ai').checked=false;
    for(const id of ['extra-payload','distance','rate','trips','years','baseline-price'])set(id,'');
    for(const id of fileIds)$(id).value='';
    window.PromoAssets?.reset();
    briefReview.reset();
    $('extract-box').hidden=true;
    $('advanced-settings').open=false;
    $('color-label').textContent='#E31B26';
    hasDemo=false;
    $('brief-data-hint').hidden=true;
    $('brief-data-hint').textContent='Данные для рекламы можно проверить в дополнительных настройках.';
    $('reset-btn').textContent='Старый тестовый пример (не для публикации)';
    latest=null;$('download-panel').hidden=true;
    ['download-all','download-4x3','download-9x16','download-jpeg-4x3','download-jpeg-9x16','download-svg-4x3','download-svg-9x16'].forEach(id=>$(id).disabled=true);
    clearError();updateRoi();refreshStyle();updateFileLabels();updateAi();
  }
  async function loadApprovedPreset(){
    if(isBusy||isDemoLoading)return;
    clearError();
    const button=$('approved-preset-btn');
    const before=JSON.stringify(formBrief());
    if(briefReview.hasEdits()&&!window.confirm('Заменить введённые данные примером ZUBRtrail 500? Файлы и выбранный режим сохранятся.'))return;
    button.disabled=true;
    isDemoLoading=true;
    try{
      const response=await fetch('/api/presets/zubrtrail-500',{cache:'no-store'});
      if(!response.ok)throw new Error(await readError(response));
      const {brief}=await response.json();
      if(!brief?.model)throw new Error('Утверждённый эталон недоступен.');
      if(before!==JSON.stringify(formBrief()))throw new Error('Данные изменились во время загрузки примера. Введённые значения сохранены.');
      // Keep visual preferences for the example independent of the legacy
      // raster engine's instructions about redrawing photography and type.
      brief.design_notes='Промышленная реклама, светлый фон, динамичные красные акценты. Согласовать свет и перспективу с фотографией. Выделить технику и расчёт выгоды.';
      fillBrief(brief);
      briefReview.reset(briefReview.preset,brief);
      invalidateAiConcepts();
      // Selecting the approved data must NEVER delete photographs, logo,
      // drawing or reference files that the customer uploaded first.
      // Recheck selected roles against the updated approved brief instead.
      window.PromoAssets?.invalidateSelection();
      $('use-demo').checked=false;
      $('advanced-settings').open=false;
      $('brief-data-hint').hidden=false;
      briefReview.brandText($('brief-data-hint'),'Поля заполнены из примера ZUBRtrail 500. Сверьте цену, условия рейсов и телефоны со своими данными.');
      hasDemo=false;
      latest=null;$('download-panel').hidden=true;
      markPromptStale();
      updateAi();updateFileLabels();updateRoi();refreshStyle();
      setStatus('Эталон ZUBRtrail 500 загружен',
        'Цена, ТТХ и контакты заполнены; ранее загруженные фото и чертёж сохранены.');
      $('model').scrollIntoView({behavior:'smooth',block:'center'});
    }catch(error){showError(error.message||'Не удалось загрузить утверждённый эталон.');}
    finally{button.disabled=false;isDemoLoading=false;}
  }

  async function resetDemo(){
    if(isBusy||isDemoLoading)return;
    if(hasDemo){clearForm();return;}
    // Sample content must never silently reset a deliberately chosen PRO style.
    const selectedStyle=get('style')||'industrial';
    const selectedAccent=get('accent')||'#E31B26';
    const button=$('reset-btn');
    isDemoLoading=true;button.disabled=true;button.textContent='Загружаем пример…';
    clearError();
    try {
      const response=await fetch('/api/demo',{cache:'no-store'});
      if(!response.ok)throw new Error(response.status===401?
        'Сессия истекла. Войдите заново и повторите загрузку примера.':
        'Пример временно недоступен.');
      const result=await response.json();
      if(!result?.brief?.model)throw new Error('Сервер вернул неполный пример.');
      fillBrief(result.brief);
      invalidateAiConcepts();
      set('style',selectedStyle);set('accent',selectedAccent);
      $('color-label').textContent=selectedAccent.toUpperCase();
      for(const id of fileIds)$(id).value='';
      window.PromoAssets?.reset();
      briefReview.reset('Старое демо');
      $('mode-template').checked=true;$('mode-hybrid').checked=false;
      $('mode-ai-pro').checked=false;
      $('use-openai').checked=false;$('use-demo').checked=true;$('parse-ai').checked=false;
      $('advanced-settings').open=false;
      $('brief-data-hint').hidden=false;
      $('brief-data-hint').textContent='ТЕСТОВЫЕ НЕАКТУАЛЬНЫЕ ДАННЫЕ. Не публикуйте без проверки цены и контактов.';
      $('extract-box').hidden=true;
      hasDemo=true;
      latest=null;$('download-panel').hidden=true;
      ['download-all','download-4x3','download-9x16','download-jpeg-4x3','download-jpeg-9x16','download-svg-4x3','download-svg-9x16'].forEach(id=>$(id).disabled=true);
      markPromptStale();
      updateAi();updateFileLabels();updateRoi();refreshStyle();
      setStatus('Пример заполнен','Создайте комплект без расходов на API.');
      $('model').focus({preventScroll:true});
      window.scrollTo({top:0,behavior:'smooth'});
    }catch(error){showError(error.message||'Не удалось загрузить пример.');}
    finally{
      isDemoLoading=false;
      button.disabled=isBusy;
      button.textContent=hasDemo?'Очистить форму':'Заполнить пример';
    }
  }
  async function init(){
    try {
      const {response,state:config}=await readTaskStatus('/api/config');
      if(!response.ok||!config)throw new Error('API недоступен');
      apiReady=Boolean(config.openai_ready)&&(!config.generation_modes||config.generation_modes.includes('protected'));
      window.PromoAssets?.setAiReady(apiReady);
      $('logout-form').hidden=!config.auth_enabled;
      $('logout-csrf').value=config.logout_csrf_token||'';
      $('api-dot').classList.toggle('good',apiReady);
      $('api-state').textContent=apiReady?'OpenAI подключён':'Без OpenAI';
    }catch{
      $('api-state').textContent='Сервер недоступен';
    }
    if(!apiReady && isHybrid())$('mode-template').checked=true;
    updateAi();refreshStyle();updateFileLabels();updateRoi();
    // A refresh or the free recovery button resumes the SAME task.
    if(pendingPaidTask)await resumePaidTask();
  }
  async function resumePaidTask(){
    if(isBusy||!pendingPaidTask)return;
    clearError();
    busy(true);
    setStatus('Восстанавливаем AI-генерацию',
      'Получаем статус ранее запущенного платного задания. Новые вызовы не создаём.','working');
    try{
      latest=await pollAiGeneration(pendingPaidTask);
      presentGeneratedResult();
    }catch(error){
      showError(error.message||'Не удалось восстановить статус AI-задачи.');
      if(error.recoveryZip){
        const link=document.createElement('a');
        link.href=error.recoveryZip;link.download='ai_failed_generation.zip';
        link.textContent=' Скачать сохранённые материалы (ZIP)';
        $('error-box').appendChild(link);
      }
    }finally{busy(false);}
  }

  for(const id of fileIds){
    $(id).addEventListener('change',()=>{updateFileLabels();markPromptStale();invalidateResult();invalidateAiConcepts();clearError();});
  }
  for(const id of ['hero','documents','logo']){
    $('clear-'+id).addEventListener('click',()=>{$(id).value='';$(id).dispatchEvent(new Event('change',{bubbles:true}));});
  }
  document.querySelectorAll('[data-clear]').forEach(button=>{
    button.addEventListener('click',()=>{const id=button.dataset.clear;$(id).value='';$(id).dispatchEvent(new Event('change',{bubbles:true}));});
  });
  for(const id of briefIds){
    const field=$(id);
    if(!field)continue; // tolerate a cached HTML/JS version mismatch
    field.addEventListener('input',()=>{
      if(id==='accent')$('color-label').textContent=get('accent').toUpperCase();
      if(['show-roi','price','currency','extra-payload','distance','rate','trips','years','baseline-price'].includes(id))updateRoi();
      markPromptStale();
      invalidateResult();invalidateAiConcepts();
    });
    field.addEventListener('change',()=>{markPromptStale();invalidateResult();invalidateAiConcepts();});
  }
  document.querySelectorAll('[data-style]').forEach(button=>button.addEventListener('click',()=>{
    set('style',button.dataset.style);
    const accents={industrial:'#e31b26',reference_pro:'#e31b26',graphite:'#344054',minimal:'#315ddc'};
    set('accent',accents[button.dataset.style]);$('color-label').textContent=get('accent').toUpperCase();
    briefReview.track('style','Вручную');briefReview.track('accent','Из стиля');
    refreshStyle();markPromptStale();invalidateResult();invalidateAiConcepts();
  }));
  $('use-openai').addEventListener('change',()=>{if(checked('use-openai')&&!apiReady){$('use-openai').checked=false;showError('OpenAI пока не подключён. Добавьте API-ключ на сервере.');}updateAi();invalidateResult();});
  $('show-roi').addEventListener('change',updateRoi);
  $('hero-drop').addEventListener('dragover',event=>{event.preventDefault();$('hero-drop').classList.add('is-dragging');});
  $('hero-drop').addEventListener('dragleave',event=>{if(!$('hero-drop').contains(event.relatedTarget))$('hero-drop').classList.remove('is-dragging');});
  $('hero-drop').addEventListener('drop',event=>{
    event.preventDefault();$('hero-drop').classList.remove('is-dragging');
    const files=Array.from(event.dataTransfer?.files||[]);
    if(!files.length||files.some(f=>!/\.(png|jpe?g|webp)$/i.test(f.name))){
      showError('Перетащите только PNG, JPG или WEBP. Документы загружайте отдельно.');return;
    }
    if(files.some(f=>f.size>20*1024*1024)){showError('Каждое фото должно быть не больше 20 МБ.');return;}
    const transfer=new DataTransfer();
    for(const file of files)transfer.items.add(file);
    $('hero').files=transfer.files;
    $('hero').dispatchEvent(new Event('change',{bubbles:true}));
  });
  $('analyze-assets-btn').addEventListener('click',async()=>{
    clearError();
    try {
      const report=await window.PromoAssets.analyze(formBrief());
      if(report){markPromptStale();invalidateResult();}
    }catch(error){showError(error.message||'Не удалось проверить материалы.');}
  });
  $('asset-rebuild').addEventListener('click',async()=>{
    clearError();
    try {
      // Content-matched earlier AI assessments can be reused without a paid call.
      const report=await window.PromoAssets.analyze(formBrief(),{freeOnly:true});
      if(report){markPromptStale();invalidateResult();}
    }catch(error){showError(error.message||'Не удалось пересобрать выбор.');}
  });
  $('asset-apply-specs').addEventListener('click',()=>{
    const entries=window.PromoAssets?.extractedSpecs()||[];
    if(!entries.length){showError('Нет предложенных характеристик.');return;}
    if(!window.confirm('Перенести данные из документов в поля ТТХ? Проверьте все значения и источники перед публикацией.'))return;
    const old=pairs('specs');
    const used=new Set(old.map(row=>row[0].toLowerCase()+'|'+row[1].toLowerCase()));
    if(old.length!==lines('specs').length){
      showError('Поправьте строки ТТХ перед добавлением. Формат строки — Название | Значение.','specs');return;
    }
    const combined=[...old],origins=briefReview.sources('specs');
    for(const entry of entries){
      const key=(entry.label+'|'+entry.value).toLowerCase();
      if(entry.label&&entry.value&&!used.has(key)&&combined.length<12){
        combined.push([entry.label,entry.value]);used.add(key);
        origins.push(briefReview.documentSource(entry.source_file));
      }
    }
    set('specs',asLines(combined));
    briefReview.track('specs',origins);
    $('pro-workspace').open=true;
    $('advanced-settings').open=true;
    $('data-facts').open=true;
    markPromptStale();invalidateResult();
    setStatus('ТТХ перенесены','Проверьте каждую характеристику по источникам перед публикацией.');
    $('specs').scrollIntoView({behavior:'smooth',block:'center'});
  });
  $('asset-apply-extra-facts').addEventListener('click',()=>{
    const facts=window.PromoAssets?.extraFacts();
    if(!facts){showError('Нет других предложений из документов.');return;}
    if(!window.confirm('Перенести предложенные модель, цену, телефоны и другие сведения? Данные AI не проверены; заполненные вручную поля не будут перезаписаны.'))return;
    const values={model:'model',category:'category',slogan:'slogan',price:'price'};
    let count=0;
    for(const [key,id] of Object.entries(values)){
      if(facts[key]&&!get(id).trim()){set(id,facts[key]);briefReview.track(id,briefReview.ai);count++;}
    }
    for(const [key,id] of [['phones','phones'],['benefits','benefits']]){
      if(Array.isArray(facts[key])&&facts[key].length&&!get(id).trim()){
        set(id,asLines(facts[key]));briefReview.track(id,briefReview.ai);count++;
      }
    }
    if(Array.isArray(facts.dimensions)&&facts.dimensions.length&&!get('dimensions').trim()){
      set('dimensions',asLines(facts.dimensions.map(row=>[row.label,row.value])));
      briefReview.track('dimensions',briefReview.ai);count++;
    }
    $('pro-workspace').open=true;
    $('advanced-settings').open=true;
    $('data-facts').open=true;
    $('data-contacts').open=true;
    markPromptStale();invalidateResult();
    setStatus('Предложения перенесены',count?
      'Перенесено незаполненных полей: '+count+'. Проверьте каждый факт.':
      'Заполненные поля не изменены. При необходимости отредактируйте их вручную.');
  });
  $('documents').addEventListener('change',()=>{
    $('extract-result').value='';
    $('extract-box').hidden=true;
    briefReview.track('extract-result');
  });
  window.addEventListener('promoeditor:assets-changed',()=>{
    markPromptStale();invalidateResult();invalidateAiConcepts();clearError();
  });
  $('build-prompt-btn').addEventListener('click',async()=>{
    clearError();
    $('build-prompt-btn').disabled=true;
    $('build-prompt-btn').textContent='Формируем промпт…';
    try{await buildPrompt();}
    catch(error){showError(error.message||'Не удалось сформировать промпт.');}
    finally{$('build-prompt-btn').disabled=isBusy;$('build-prompt-btn').textContent='Сформировать промпт ↻';}
  });
  $('promo-prompt').addEventListener('input',()=>{
    promptDirty=false;
    $('promo-prompt-status').classList.remove('is-stale');
    $('promo-prompt-status').textContent='Промпт изменён вручную. Он будет отправлен для AI-сцены и сохранён в ZIP.';
    invalidateResult();
  });
  $('side-a').addEventListener('change',()=>{
    invalidateResult();refreshGenerationMode();clearError();
  });
  $('verify-posters').addEventListener('change',refreshGenerationMode);
  $('quick-ai-toggle').addEventListener('change',()=>{
    if(!apiReady){
      $('quick-ai-toggle').checked=false;
      return;
    }
    if(checked('quick-ai-toggle')){
      $('mode-hybrid').checked=true;
      $('use-openai').checked=true;
    }else{
      $('mode-template').checked=true;
      $('use-openai').checked=false; // free means ZERO paid AI calls.
    }
    refreshGenerationMode();invalidateResult();clearError();
  });
  $('approved-preset-btn').addEventListener('click',loadApprovedPreset);
  $('reset-btn').addEventListener('click',resetDemo);
  $('generate-concepts-btn').addEventListener('click',generateAiConcepts);
  $('generate-ai-posters-btn').addEventListener('click',generateFullAiPosters);
  for(const id of ['mode-hybrid','mode-ai-pro','mode-template']){
    $(id).addEventListener('change',()=>{
      if(!isHybrid())$('use-openai').checked=false;
      refreshGenerationMode();invalidateResult();clearError();
    });
  }
  $('generate-btn').addEventListener('click',()=>generate(false));
  $('resume-paid-task')?.addEventListener('click',resumePaidTask);
  $('new-variation-btn')?.addEventListener('click',()=>generate(true));
  $('refine-import')?.addEventListener('click',importExistingBundle);
  $('refine-expand')?.addEventListener('click',()=>runRefinement('expand'));
  $('refine-review-only')?.addEventListener('click',()=>runRefinement('review'));
  $('refine-repair')?.addEventListener('click',()=>runRefinement('repair'));
  $('refine-format')?.addEventListener('change',loadRefinePreview);
  $('refine-issue')?.addEventListener('change',pickRefineIssue);
  $('refine-region')?.addEventListener('input',drawRefineRegion);
  $('refine-canvas')?.addEventListener('pointerdown',event=>{
    if(isBusy||!refineImage)return;
    refineDrag=refinePoint(event);event.currentTarget.setPointerCapture(event.pointerId);
    $('refine-region').value='';drawRefineRegion();
  });
  $('refine-canvas')?.addEventListener('pointermove',event=>{
    if(!refineDrag||isBusy)return;
    const [x,y]=refinePoint(event),[sx,sy]=refineDrag;
    $('refine-region').value=[Math.min(x,sx),Math.min(y,sy),Math.max(x,sx),Math.max(y,sy)].join(', ');
    drawRefineRegion();
  });
  $('refine-canvas')?.addEventListener('pointerup',()=>{refineDrag=null;});
  $('refine-canvas')?.addEventListener('pointercancel',()=>{refineDrag=null;});
  $('inspect-btn').addEventListener('click',inspect);
  $('apply-extracted').addEventListener('click',()=>{
    const values=$('extract-result').value.trim();
    if(!values){showError('Нет характеристик для переноса.');return;}
    if(get('specs').trim()&&!window.confirm('Заменить текущие характеристики данными из документа?'))return;
    set('specs',values);
    briefReview.track('specs',briefReview.sources('extract-result'));
    $('pro-workspace').open=true;$('advanced-settings').open=true;$('data-facts').open=true;$('extract-box').hidden=true;
    markPromptStale();invalidateResult();setStatus('ТТХ перенесены','Проверьте каждую характеристику до публикации.');
    $('specs').scrollIntoView({behavior:'smooth',block:'center'});
  });
  $('download-all').addEventListener('click',()=>download(latest?.zip));
  $('download-4x3').addEventListener('click',()=>download(latest?.images?.['4x3']));
  $('download-9x16').addEventListener('click',()=>download(latest?.images?.['9x16']));
  $('download-jpeg-4x3').addEventListener('click',()=>download(latest?.jpeg?.['4x3']));
  $('download-jpeg-9x16').addEventListener('click',()=>download(latest?.jpeg?.['9x16']));
  $('download-svg-4x3').addEventListener('click',()=>download(latest?.corel?.['4x3']));
  $('download-svg-9x16').addEventListener('click',()=>download(latest?.corel?.['9x16']));
  $('download-technical-png').addEventListener('click',()=>download(latest?.technical_sheet?.png));
  $('download-technical-svg').addEventListener('click',()=>download(latest?.technical_sheet?.svg));
  init();
})();
