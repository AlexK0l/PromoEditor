/* Show the submitted brief, not a prediction of the generated artwork. */
(() => {
  'use strict';
  const $=id=>document.getElementById(id);
  // Match the wordmark in Monolit without treating submitted text as HTML.
  const namePattern=/(?<![\p{L}\p{N}_@./\\])zubr[ \t\u00a0\u202f-]*trail(?=\d|[^\p{L}\p{N}_@/\\]|$)(?!\.[\p{L}\p{N}_])/giu;
  const copyFields=new Set(['brand','model','category','slogan','specs','dimensions','claims','benefits','proof-points','design-notes','design-actions']);
  const spelling=(id,value)=>copyFields.has(id)&&typeof value==='string'?value.replace(namePattern,'ZUBRtrail'):value;
  function brandText(node,text){
    node.textContent='';
    String(text).split('ZUBRtrail').forEach((part,index)=>{
      if(index){
        const name=document.createElement('span'),prefix=document.createElement('b');
        name.className='zt-name';
        prefix.textContent='ZUBR';
        name.append(prefix,'trail');
        node.append(name);
      }
      node.append(part);
    });
  }
  const presetButton=$('approved-preset-btn');
  brandText(presetButton,presetButton.textContent);
  const el=(tag,cls='',text='')=>{
    const node=document.createElement(tag);
    if(cls)node.className=cls;
    if(typeof text==='string'&&text.includes('ZUBRtrail'))brandText(node,text);
    else node.textContent=text;
    return node;
  };
  const button=(label,action)=>{
    const node=el('button','review-link',label);
    node.type='button';
    node.addEventListener('click',action);
    return node;
  };
  function jump(id){
    const target=$(id);
    for(let n=target;n;n=n.parentElement)if(n.tagName==='DETAILS')n.open=true;
    const field=target.tagName==='DETAILS'?target.querySelector('summary'):target;
    field.focus({preventScroll:true});
    field.scrollIntoView({block:'center'});
  }
  document.querySelectorAll('[data-jump]').forEach(node=>
    node.addEventListener('click',()=>jump(node.dataset.jump)));

  const preset='Пример ZUBRtrail 500', manual='Вручную', initial='По умолчанию';
  const ai='Предложение ИИ · проверьте', calculated='Рассчитано';
  const economics=['extra-payload','distance','rate','trips','years','baseline-price'];
  const lists=['claims','benefits','phones','proof-points','specs','dimensions','extract-result'];
  const ids=['brand','model','slogan','category','price','vat','currency','style','accent',
    'design-notes','design-actions','show-roi',...economics,...lists];
  const values=id=>{
    const field=$(id);
    if(field.type==='checkbox')return [String(field.checked)];
    const value=field.value.trim();
    return lists.includes(id)?value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean):value?[value]:[];
  };
  // Match each retained line once, even after reordering or adding a duplicate.
  const history=new Map();
  function track(id,source){
    const old=(history.get(id)||[]).slice();
    const rows=values(id).map((text,index)=>{
      const match=old.findIndex(row=>row.text===text);
      const previous=match<0?null:old.splice(match,1)[0].source;
      return {text,source:(Array.isArray(source)?source[index]:source)||previous||manual};
    });
    history.set(id,rows);
    if(id==='extract-result')return;
    const label=$(id).closest('label')?.querySelector(':scope > span');
    if(!label)return;
    let badge=label.querySelector('.field-source');
    if(!badge){badge=el('small','field-source');label.append(badge);}
    const origins=[...new Set(rows.map(row=>row.source))];
    badge.hidden=!rows.length||origins[0]===initial;
    badge.title=origins.join(' • ');
    badge.textContent=origins.length>1?'Разные источники':
      origins[0]===preset?'Из примера':origins[0]===manual?manual:
      origins[0]?.startsWith('Документ')?'Из документа':origins[0]||'';
    badge.classList.toggle('needs-check',origins.some(x=>x!==manual&&x!==initial));
  }
  const sources=id=>(history.get(id)||[]).map(row=>row.source);
  const source=(id,index=0)=>sources(id)[index]||manual;
  function documentSource(name){
    return name&&name!=='AI-предложение'?'Документ · '+name+' · проверьте':ai;
  }
  function extracted(result,rows){
    track('extract-result',rows.map(([key,value])=>{
      if(result.ai_suggestions?.specs)return ai;
      const matches=result.files.filter(file=>file.specs?.some(([k,v])=>k===key&&v===value));
      return matches.length?documentSource(matches.map(file=>file.file).join(', ')):
        'Документы · уточните источник';
    }));
  }
  let example=null;
  function reset(origin=initial,data=null){
    example=origin===preset?data:null;
    // Applying a product preset leaves any pending document suggestions
    // intact, including their provenance.
    for(const id of ids)if(id!=='extract-result')track(id,origin);
    refreshEconomics();
    showFiles();
  }
  function hasEdits(){
    return ids.some(id=>id!=='extract-result'&&sources(id).some(x=>x!==initial&&x!==preset));
  }

  // Preset copy contains two literal financial statements. When inputs
  // change, keep user edits and request a decision on stale example text.
  function staleProofs(){
    if(!example)return [];
    const amount=x=>Number(String(x).replace(/\s/g,'').replace(',','.'));
    const changed=id=>amount($(id).value)!==amount(example.roi[id.replace('-','_')]);
    const expired=!$('show-roi').checked||$('currency').value!==example.currency||
      amount($('price').value)!==amount(example.price)||economics.some(changed);
    return values('proof-points').filter((text,i)=>source('proof-points',i)===preset&&(
      (expired&&example.proof_points.slice(2).includes(text))||
      ($('show-roi').checked&&changed('extra-payload')&&text===example.proof_points[1])));
  }
  const warning=el('div','review-warning');
  let warningKey='';
  warning.id='proof-warning';
  $('proof-points').closest('label').after(warning);
  function refreshEconomics(){
    $('jump-roi').textContent=$('show-roi').checked?'Расчёт выгоды включён':'Добавить расчёт выгоды';
    const stale=staleProofs();
    // A blur/change event fires before a click on the remove button.
    // Keep the click target when the message hasn't changed.
    const key=JSON.stringify(stale);
    if(key===warningKey)return;
    warningKey=key;
    warning.hidden=!stale.length;
    warning.replaceChildren();
    if(!stale.length)return;
    warning.append(el('strong','','Условия изменились. В тексте остались данные примера.'),
      ...stale.map(text=>el('div','',text)),
      button('Убрать устаревшие строки',()=>{
        $('proof-points').value=values('proof-points').filter((text,i)=>
          source('proof-points',i)!==preset||!stale.includes(text)).join('\n');
        $('proof-points').dispatchEvent(new Event('input',{bubbles:true}));
      }));
  }
  ids.forEach(id=>{
    const edited=()=>{track(id);refreshEconomics();};
    $(id).addEventListener('input',edited);
    $(id).addEventListener('change',()=>{
      if(copyFields.has(id))$(id).value=spelling(id,$(id).value);
      edited();
    });
  });
  function validate(brief,hybrid){
    for(const id of ['model','brand','category','slogan']){
      const max=$(id).maxLength;
      if(max>0&&[...$(id).value.trim()].length>max)
        return [id,'Сократите текст до '+max+' символов.'];
    }
    for(const [id,max,limit] of [['phones',2,48],['specs',12],['dimensions',8],
      ['claims',4,120],['benefits',12,160],['proof-points',4,160]]){
      const lines=values(id);
      if(lines.length>max)return [id,'В поле «'+$(id).labels[0].firstElementChild.firstChild.textContent.trim()+
        '» максимум '+max+' строк. Сейчас '+lines.length+'.'];
      if(limit&&lines.some(line=>[...line].length>limit))return [id,'Сократите строку до '+limit+' символов.'];
      if(!limit&&(brief[id].length!==lines.length||brief[id].some(([k,v])=>[...k].length>90||[...v].length>160)))
        return [id,'В каждой строке укажите название (до 90 символов) и значение (до 160) через |.'];
    }
    if(hybrid&&[...brief.design_notes].length>800)
      return ['design-notes','Сократите пожелания до 800 символов. Столько помещается в задание для ИИ.'];
    if(staleProofs().length)return ['proof-points','Обновите или уберите устаревшие строки примера под полем «Подтверждённые факты».'];
    for(const id of ['price',...(brief.show_roi?economics:[])]){
      if($(id).value.trim().length>30)return [id,'В числовом поле допускается до 30 символов.'];
    }
    return null;
  }

  const assets=window.PromoAssets;
  const thumbnailURLs=[],reviewURLs=[];
  function clearURLs(urls){
    const old=urls.splice(0);
    if(old.length)setTimeout(()=>old.forEach(url=>URL.revokeObjectURL(url)),200);
  }
  function image(file,urls){
    const node=el('img');
    node.alt=file.name;
    node.src=URL.createObjectURL(file);
    urls.push(node.src);
    return node;
  }
  function showFiles(){
    const area=$('brief-photos');
    clearURLs(thumbnailURLs);
    area.replaceChildren();
    const rows=assets.rows(),selected=assets.getReport()?.selected_assets;
    $('manage-materials').hidden=!rows.length;
    $('manage-materials').textContent='Все файлы ('+rows.length+')';
    const photos=rows.filter(row=>row.kind==='photo'&&assets.preference(row.id)!=='drawing');
    $('hero-drop').querySelector('img')?.remove();
    const logoBox=$('logo').closest('label');
    logoBox.querySelector('img')?.remove();
    const logos=rows.filter(row=>row.kind==='logo'&&assets.preference(row.id)!=='exclude');
    const logo=selected?logos.find(row=>row.id===selected.logo):logos.find(row=>assets.preference(row.id)==='include')||logos[0];
    if(logo)logoBox.prepend(image(logo.file,thumbnailURLs));
    area.hidden=!photos.length;
    if(!photos.length)return;
    const main=selected?.primary_photo||photos.find(row=>assets.preference(row.id)==='include')?.id;
    const preview=photos.find(row=>row.id===main)||photos.find(row=>assets.preference(row.id)!=='exclude');
    if(preview){
      $('hero-drop').prepend(image(preview.file,thumbnailURLs));
      if(main)$('hero-label').textContent=preview.file.name;
    }
    if(photos.length===1&&preview&&(!selected||main)){
      area.hidden=true;
      return;
    }
    const strip=el('div','photo-choices');
    for(const row of photos){
      const active=main===row.id;
      const tile=button('',()=>assets.choosePrimary(row.id));
      tile.setAttribute('aria-pressed',String(active));
      tile.setAttribute('aria-label','Главное фото — '+row.file.name);
      tile.title=row.file.name;
      const label=active?'✓ Главное':assets.preference(row.id)==='exclude'?'Исключено':row.file.name;
      tile.append(image(row.file,thumbnailURLs),el('span','',label));
      strip.append(tile);
    }
    area.append(el('strong','',main?'Главный ракурс':'Нажмите на фото, чтобы выбрать ракурс'),strip);
  }
  window.addEventListener('promoeditor:assets-changed',showFiles);
  window.addEventListener('promoeditor:assets-analyzed',showFiles);

  const dialog=$('brief-review'),body=$('review-content');
  function edit(id){dialog.close('edit');jump(id);}
  function section(title,id){
    const block=el('section','review-block');
    block.dataset.field=id;
    const heading=el('div','review-heading');
    heading.append(el('h3','',title));
    if(id){
      const change=button('Изменить',()=>edit(id));
      change.setAttribute('aria-label','Изменить — '+title);
      heading.append(change);
    }
    block.append(heading);body.append(block);
    return block;
  }
  function line(block,label,value,origin){
    const row=el('div','review-line');
    const valueNode=el('span','review-value',value);
    if(label==='Модель')valueNode.classList.add('review-model');
    if(label)valueNode.prepend(el('small','',label));
    const badge=el('small','review-origin',origin);
    if(origin===calculated)badge.classList.add('is-calc');
    if(origin.includes('проверьте')||origin===preset)badge.classList.add('needs-check');
    row.append(valueNode,badge);
    block.append(row);
  }
  let approvedPlacement=null,lastDecal=null;
  function placementEditor(block,photo,logo,brief,variantA,studio){
    const confirm=$('confirm-generation');
    const panel=el('div','decal-panel');
    const enabled=el('input');
    enabled.type='checkbox';
    enabled.id='decal-enable';
    const title=el('label','decal-choice');
    title.append(enabled,el('strong','','Добавить логотип на борт в обоих форматах'));
    if(variantA){
      enabled.checked=true;
      panel.append(el('strong','','Вариант A · номер у передней площадки, логотип на борту'));
    }else panel.append(title,el('p','review-note','Без наклейки логотип будет только в шапке, исходные надписи на фото сохранятся. Если в файле логотипа есть фон, он попадёт на наклейку.'));
    const controls=el('div','decal-controls');
    const canvas=el('canvas');
    canvas.id='decal-canvas';
    canvas.setAttribute('aria-label','Разметка области наклейки на выбранном фото');
    const status=el('p','review-note');
    status.setAttribute('role','status');
    const cover=el('input'),color=el('input'),label=el('label','decal-choice');
    cover.type='checkbox';
    color.type='color';
    color.value='#ffffff';
    color.setAttribute('aria-label','Цвет подложки');
    label.append(cover,el('span','','Закрыть прежнюю надпись сплошным цветом только внутри рамки'),color);
    // The presets define only the four corners of the bare panel. Both
    // markings are projected from the same panel by the protected renderer.
    const options=el('div','side-a-options');
    const number=el('input'),front=el('select'),angle=el('select');
    const fromModel=(brief.model.match(/(?:^|[^0-9])([0-9]{1,4})\s*$/)||[])[1]||'';
    number.id='side-number';number.inputMode='numeric';number.maxLength=4;
    number.value=fromModel;
    front.id='side-front';angle.id='side-angle';
    const angles={
      front:[[660,106],[1220.5,248],[1222,440],[717,510]],
      rear:[[90,235],[801,105],[801,469],[108,425]]
    };
    const field=(title,input)=>{
      const group=el('label','side-a-field');
      group.append(el('span','',title),input);
      return group;
    };
    angle.append(new Option('Отметить вручную','manual'),new Option('ZUBRtrail · спереди','front'),
      new Option('ZUBRtrail · сзади','rear'));
    front.append(new Option('Слева','left'),new Option('Справа','right'));
    const numberHint=el('small');
    const numberField=field('Номер на борту',number);
    numberField.append(numberHint);
    const boxControls={};
    // Measured along the physical panel from the front platform. The server
    // projects this same position for either camera side.
    const axleX=74.1,rearX=85;
    const defaultX=[brief.brand,brief.model].some(text=>text?.match(namePattern))?rearX:axleX;
    const adjustments=el('details','side-a-adjust');
    adjustments.append(el('summary','','Положение и размер маркировки'));
    for(const [key,name,defaults] of [['number_box','Номер',[.164,.513,1]],['logo_box','Логотип',[defaultX/100,.481,1]]]){
      const group=el('div','side-a-options');
      boxControls[key]=defaults.map((initial,i)=>{
        const input=el('input');
        input.type='range';input.min=i===2?'50':'0';input.max=i===2?'140':'100';
        input.step='0.1';input.value=String(initial*100);input.id=key+'-'+i;
        const caption=['От переднего края','От верха','Размер'][i];
        input.setAttribute('aria-label',name+' · '+caption);
        const label=field(caption,input),value=el('output');
        input.oninput=()=>{value.textContent=Number(input.value)+' %';invalidate();};
        label.append(value);group.append(label);
        return {input,value,initial};
      });
      adjustments.append(el('strong','',name),group);
    }
    const box=key=>boxControls[key].map(({input})=>Number(input.value)/100);
    function setBoxes(data){
      for(const [key,controls] of Object.entries(boxControls))controls.forEach(({input,value,initial},i)=>{
        input.value=String((data?.[key]?.[i]??initial)*100);
        value.textContent=Number(input.value)+' %';
      });
    }
    setBoxes();
    const position=el('select');
    position.id='side-logo-position';
    const customPosition=new Option('Вручную','manual');
    customPosition.disabled=true;
    position.append(new Option('Над осями',String(axleX)),new Option('У заднего края',String(rearX)),customPosition);
    position.onchange=()=>{
      const {input}=boxControls.logo_box[0];
      input.value=position.value;
      input.oninput();
    };
    adjustments.append(button('Сбросить размеры и положение',()=>{setBoxes();invalidate();}));
    options.append(numberField,field('Передняя площадка',front),field('Разметка борта',angle));
    const guide=el('p','review-note',variantA?
      'Для двух исходных фото ZUBRtrail выберите готовую разметку. Для другого снимка отметьте углы всего борта от верхнего левого по часовой стрелке. Углы можно перетаскивать.':
      'Отметьте четыре угла по часовой стрелке, начиная с левого верхнего. Выбирайте ровную панель без рёбер, петель и колёс. Затем проверьте наклейку.');
    const preview=el('img');
    preview.alt='Наклейка на исходном фото, одинаковая для обоих форматов';
    const check=button(variantA?'Показать маркировку бесплатно':'Проверить наклейку бесплатно',async()=>{
      if(points.length!==4||busy)return;
      const ticket=++version;
      busy=true;
      refresh();
      const request=variantA?{variant:'A',points:points.slice(),number:number.value,front:front.value,
        number_box:box('number_box'),logo_box:box('logo_box')}:{points,cover:cover.checked?color.value:null};
      const data=new FormData();
      data.append('photo',photo);
      data.append('logo',logo);
      data.append('brand_placement',JSON.stringify(request));
      if(studio)data.append('generation_mode','protected_local');
      try{
        const response=await fetch('/api/protected-preview',{method:'POST',body:data});
        if(!response.ok)throw new Error((await response.json()).detail||'Не удалось проверить область.');
        const previewId=response.headers.get('X-Placement-Preview');
        if(!previewId)throw new Error('Сервер не подтвердил предпросмотр.');
        const blob=await response.blob();
        if(ticket!==version||!dialog.open||!panel.isConnected)return;
        const url=URL.createObjectURL(blob);
        reviewURLs.push(url);
        preview.src=url;
        await preview.decode();
        if(ticket!==version||!dialog.open||!panel.isConnected)return;
        approvedPlacement={...request,preview:previewId};
        lastDecal={photo,logo,...request,points:points.slice(),model:brief.model,angle:angle.value,defaultX};
        busy=false;
        refresh();
        preview.scrollIntoView({block:'center'});
      }catch(error){
        if(ticket!==version||!panel.isConnected)return;
        busy=false;
        refresh();
        status.textContent=error.message;
      }
    });
    check.id='decal-preview';
    const undo=button('Отменить точку',()=>{points.pop();angle.value='manual';invalidate();});
    const reset=button('Заново',()=>{points=[];angle.value='manual';invalidate();});
    const toolbar=el('div','decal-toolbar');
    toolbar.append(undo,reset,check);
    if(variantA)controls.append(options,guide,canvas,field('Логотип на борту',position),adjustments);
    else controls.append(guide,canvas,label);
    controls.append(toolbar,status,preview);
    panel.append(controls);
    block.append(panel);
    let version=0,points=[],busy=false;
    const source=image(photo,reviewURLs);
    function draw(){
      if(!source.naturalWidth)return;
      canvas.width=Math.min(1600,source.naturalWidth);
      canvas.height=Math.round(source.naturalHeight*canvas.width/source.naturalWidth);
      const ctx=canvas.getContext('2d');
      ctx.drawImage(source,0,0,canvas.width,canvas.height);
      const size=canvas.width/150;
      ctx.lineWidth=size*.7;
      ctx.strokeStyle='#095ec0';
      ctx.fillStyle='rgba(12,104,219,.26)';
      ctx.beginPath();
      for(const [x,y] of points)ctx.lineTo(x*canvas.width,y*canvas.height);
      if(points.length===4){ctx.closePath();ctx.fill();}
      ctx.stroke();
      for(const [x,y] of points){
        ctx.fillStyle='white';
        ctx.beginPath();
        ctx.arc(x*canvas.width,y*canvas.height,size,0,Math.PI*2);
        ctx.fill();ctx.stroke();
      }
    }
    function refresh(){
      controls.hidden=!enabled.checked;
      if(variantA){
        const x=boxControls.logo_box[0].input.value;
        position.value=[axleX,rearX].includes(Number(x))?x:'manual';
        position.disabled=busy;
      }
      confirm.disabled=enabled.checked&&!approvedPlacement;
      undo.disabled=reset.disabled=busy||!points.length;
      color.disabled=busy||!cover.checked;
      cover.disabled=busy;
      const validNumber=!variantA||/^[0-9]{1,4}$/.test(number.value);
      numberHint.textContent=!validNumber?'Введите от 1 до 4 цифр':number.value===fromModel?
        'Из поля «Модель»':fromModel?'Вручную · в названии модели указано '+fromModel:'Вручную';
      numberHint.classList.toggle('review-warning',!validNumber||!!fromModel&&fromModel!==number.value);
      check.disabled=busy||points.length!==4||!!approvedPlacement||!validNumber;
      preview.hidden=!approvedPlacement;
      status.textContent=busy?'Готовим бесплатный просмотр…':approvedPlacement?
        (variantA?'Проверьте номер и логотип. Они должны быть на сплошной части борта и не закрывать фурнитуру.':
          'Проверьте результат ниже. При запуске наклейка попадёт на оба плаката.'):
        !validNumber?'Проверьте номер на борту.':points.length===4?'Нажмите «'+check.textContent+'».':'Выбрано углов — '+points.length+' из 4';
      draw();
    }
    function invalidate(){
      version++;
      approvedPlacement=null;
      lastDecal=null;
      busy=false;
      refresh();
    }
    if(variantA){
      angle.onchange=()=>{
        points=(angles[angle.value]||[]).map(([x,y])=>[x/1310,y/818.75]);
        if(points.length)front.value='left';
        invalidate();
      };
      number.oninput=front.onchange=invalidate;
      let drag=-1;
      const coords=event=>{
        const r=canvas.getBoundingClientRect();
        return [(event.clientX-r.left)/r.width,(event.clientY-r.top)/r.height].map(v=>Math.max(0,Math.min(1,v)));
      };
      canvas.onpointerdown=event=>{
        if(!source.naturalWidth||busy||points.length!==4||!event.isPrimary)return;
        const [x,y]=coords(event);
        drag=points.findIndex(([u,v])=>Math.hypot((u-x)*canvas.clientWidth,(v-y)*canvas.clientHeight)<18);
        if(drag<0)return;
        canvas.setPointerCapture(event.pointerId);
      };
      canvas.onpointermove=event=>{
        if(drag<0||!event.isPrimary||busy)return;
        points[drag]=coords(event);
        angle.value='manual';invalidate();
      };
      canvas.onlostpointercapture=()=>{drag=-1;};
      canvas.classList.add('side-a-canvas');
    }
    canvas.addEventListener('click',event=>{
      if(!source.naturalWidth||busy||points.length===4)return;
      const rect=canvas.getBoundingClientRect();
      points.push([(event.clientX-rect.left)/rect.width,(event.clientY-rect.top)/rect.height]);
      invalidate();
    });
    enabled.onchange=cover.onchange=color.onchange=invalidate;
    source.onload=draw;
    if(lastDecal?.photo===photo&&lastDecal.logo===logo&&variantA===(lastDecal.variant==='A')){
      if(variantA){
        front.value=lastDecal.front;angle.value=lastDecal.angle;
        if(lastDecal.model===brief.model)number.value=lastDecal.number;
        if(lastDecal.defaultX===defaultX)setBoxes(lastDecal);
      }
      enabled.checked=true;
      points=lastDecal.points.slice();
      cover.checked=!!lastDecal.cover;
      if(cover.checked)color.value=lastDecal.cover;
    }else lastDecal=null;
    refresh();
    dialog.addEventListener('close',()=>{
      version++;
      if(dialog.returnValue==='generate'){
        if(!approvedPlacement)panel.remove();
        else panel.replaceChildren(el('strong','',variantA?'Вариант A · номер '+number.value+' и логотип':'Одобренная наклейка на борту'),preview);
      }
    },{once:true});
  }
  function materials(hybrid,report,demo,brief,variantA,studio){
    const block=section('Фото и материалы',report?'asset-files-details':'hero');
    const selected=report?.selected_assets||{};
    const rows=assets.rows();
    const cards=el('div','review-gallery');
    const roles=[
      [selected.primary_photo,'Главный ракурс',hybrid?'Один ракурс для обоих плакатов':'Основное фото товара'],
      [selected.logo,'Логотип',hybrid?'Оригинал в шапке и по желанию на борту':'Файл для размещения в макете']
    ];
    if(!hybrid&&selected.secondary_photo)roles.push([selected.secondary_photo,'Второй ракурс','Для шаблона']);
    for(const [id,label,description] of roles){
      const row=rows.find(item=>item.id===id);
      const card=el('div','review-material');
      card.append(el('strong','',label));
      if(row){
        const reason=assets.preference(id)==='include'?'Ваш выбор':
          report.analysis_method==='ai'?'Выбор ИИ':'Автовыбор';
        card.append(image(row.file,reviewURLs),el('b','',row.file.name),el('small','',reason+' · '+description));
      }else card.append(el('span','',demo&&label==='Главный ракурс'?'Демонстрационная иллюстрация':'Файл не выбран'));
      cards.append(card);
    }
    block.append(cards);
    const photo=rows.find(item=>item.id===selected.primary_photo)?.file;
    const logo=rows.find(item=>item.id===selected.logo)?.file;
    if(hybrid&&photo&&logo)placementEditor(block,photo,logo,brief,variantA,studio);
    else if(hybrid)block.append(el('p','review-note','Без файла логотипа сохраняется исходная маркировка фотографии.'));
    const files=report?.project_assets||[];
    if(hybrid&&files.find(item=>item.id===selected.primary_photo)?.alpha===false)
      block.append(el('p','review-note','Фон исходного снимка останется на плакате. Для размещения в новой сцене лучше загрузить PNG с прозрачным фоном.'));
    const references=['reference_example','reference'].flatMap(kind=>files
      .filter(item=>item.kind===kind&&item.preference!=='exclude').map(item=>item.id)).slice(0,2);
    for(const file of files){
      if(roles.some(([id])=>id===file.id))continue;
      let role='Не используется в оформлении';
      if(file.preference==='exclude')role='Исключён';
      else if(file.id===selected.drawing)role=hybrid?'Габариты из формы, оригинал чертежа в ZIP':'Чертёж для технического листа';
      else if(file.kind==='document')role='Документ · только перенесённые в форму данные';
      else if(studio)role='Не используется в студийной сборке';
      else if(hybrid&&references.includes(file.id))role='Образец стиля, без заимствования цифр';
      else if(!hybrid&&file.selected)role='Дополнительный материал шаблона';
      else if(hybrid&&file.kind==='photo')role='Этот ракурс в ИИ не отправляется';
      line(block,'',file.name,role);
    }
  }
  function copySections(brief,copy,hybrid,studio){
    const base=section('Товар и контакты','model');
    for(const [id,title] of [['model','Модель'],['brand','Бренд'],['category','Тип товара'],['slogan','Заголовок']]){
      if(brief[id])line(base,title,brief[id],source(id));
    }
    if(brief.price){
      line(base,'Цена',copy.price,source('price'));
      line(base,'Валюта',brief.currency,source('currency'));
      line(base,'Подпись к цене',brief.vat?'С НДС':'Без отметки о НДС',source('vat'));
    }else line(base,'Цена','Не указана','');
    brief.phones.forEach((value,i)=>line(base,'Телефон',value,source('phones',i)));
    if(!brief.phones.length)line(base,'Телефоны','Не указаны','');
    const design=section('Оформление','creative-notes');
    const style=studio?'Студийный фон · Вариант A':hybrid&&brief.style!=='reference_pro'?'Обычное оформление ИИ':$('style').selectedOptions[0].textContent;
    line(design,'Стиль',style,source('style'));
    line(design,'Акцент',brief.accent,source('accent'));
    if(brief.design_notes)line(design,studio?'Пожелания сохранены, студийный фон задан программой':hybrid?'Пожелания для ИИ':'Пожелания в описании проекта',brief.design_notes,source('design-notes'));
    if(brief.design_actions)line(design,$('design-actions').closest('label').hidden?
      'Инструкции для фона · в этом режиме не применяются':'Инструкции для фона',brief.design_actions,source('design-actions'));
    for(const [id,title,items] of [['claims','Короткие преимущества',brief.hero_claims],
      ['specs','Характеристики',brief.specs],['dimensions','Габариты',brief.dimensions],
      ['benefits','Другие преимущества',brief.benefits],['proof-points','Подтверждённые факты',brief.proof_points]]){
      if(!items.length)continue;
      const block=section(title+' · '+items.length,id);
      items.forEach((item,i)=>line(block,...(Array.isArray(item)?item:['',item]),source(id,i)));
    }
    const roi=section('Расчёт выгоды','data-roi');
    const result=copy.verified_economic_scenario;
    if(!result){line(roi,'','Расчёт выключен',source('show-roi'));return;}
    const labels=['Доп. загрузка, т','Маршрут, км','Ставка за т·км, '+brief.currency,
      'Рейсов в год','Срок, лет','Цена аналога, '+brief.currency];
    economics.forEach((id,i)=>line(roi,labels[i],result.source_inputs[id.replace('-','_')],source(id)));
    const {extra_payload:payload,distance,rate,trips,years,baseline_price:other}=result.source_inputs;
    const perTrip=result.additional_revenue_per_trip,annual=result.annual_additional_revenue;
    const difference=result.difference_in_purchase_price,total=result.total_additional_revenue;
    line(roi,'За рейс · '+[payload,distance,rate].map(x=>x.replace('.',',')).join(' × '),perTrip,calculated);
    line(roi,'За год · '+perTrip+' × '+trips,annual,calculated);
    line(roi,'За весь срок · '+annual+' × '+years,total,calculated);
    line(roi,'Разница в цене · '+brief.price+' − '+other,difference,calculated);
    line(roi,'Итоговый эффект · '+total+' − ('+difference+')',result.net_economic_effect,calculated);
    line(roi,result.payback_years?'Окупаемость, лет · '+difference+' ÷ '+annual:'Окупаемость',
      result.payback_years||'Доплаты за покупку нет',calculated);
    roi.append(el('p','review-note','Расчёт по вашим условиям. Расходы на эксплуатацию в него не входят.'));
  }

  function review({brief,copy,report,hybrid,paid,verify,variation,demo,variantA=false}){
    const studio=variantA&&!paid;
    body.replaceChildren();
    approvedPlacement=null;
    $('confirm-generation').disabled=false;
    clearURLs(reviewURLs);
    const formats=el('div','review-formats');
    for(const [ratio,title] of [['4:3','Горизонтальный'],['9:16','Вертикальный']]){
      const format=el('div');
      format.append(el('b','',ratio),el('span','',title));
      formats.append(format);
    }
    body.append(formats);
    const description=el('div','review-about');
    description.append(el('strong','',studio?'Вариант A · студия без OpenAI':hybrid?'OpenAI · исходное фото и логотип · PNG, JPEG и SVG':paid?'Шаблон с ИИ-фоном':'Бесплатный шаблон · SVG, PNG и JPEG'),
      el('p','',studio?'Оба плаката используют выбранный ракурс, исходный логотип в шапке и маркировку на борту. Нейтральный фон и тени формируются локально.':
        hybrid?'OpenAI выберет композицию, главный тезис, графику, расположение цены и расчётов. Для этого ИИ увидит уменьшенное фото, примеры стиля, название модели, пожелания и объём текста. Генератор изображений получит только описание сцены. PromoEditor добавит исходное фото, логотип, подтверждённую маркировку и проверит текст обоих SVG.':
        'Программа разместит фото и текст по шаблону. В каждом формате поместится часть данных. Проверьте также технический лист.'));
    if(hybrid)description.append(el('p','',variation?
      'Новый вариант запустит новые платные запросы.':'При повторе того же задания возможна экономия за счёт кэша.'));
    if(ids.some(id=>sources(id).includes(preset)))description.append(el('p','review-warning',
      'В задании есть данные примера ZUBRtrail 500. Сверьте цену, телефоны и характеристики со своими документами.'));
    body.append(description);
    materials(hybrid||studio,report,demo,brief,variantA,studio);
    copySections(brief,copy,hybrid||studio,studio);
    const links=$('review-jumps');
    links.replaceChildren();
    for(const [field,name] of [['asset-files-details','Фото'],['model','Цена и контакты'],
      ['creative-notes','Стиль'],['specs','ТТХ'],['dimensions','Размеры'],['data-roi','Выгода']]){
      const target=body.querySelector('[data-field="'+field+'"]');
      if(!target)continue;
      links.append(button(name,()=>{
        target.scrollIntoView({block:'start'});
        target.querySelector('button').focus({preventScroll:true});
      }));
    }
    const cost=$('review-cost');
    cost.replaceChildren(el('strong','',hybrid?'До 1 Responses и 2 Images для дизайна':
      paid?'2 платных запроса для фонов':'Бесплатно · 0 платных запросов'),
      el('small','',hybrid?'Сборка и просмотр наклейки бесплатны.'+(verify?' Ещё 1 платный Responses-запрос для сверки плакатов и исходников.':' AI-сверка выключена.'):
        paid?'Два фона для шаблонов.':'Без отправки данных в OpenAI.'));
    $('confirm-generation').textContent=paid?
      (variation?'Создать новый вариант платно':'Создать 2 плаката платно'):'Создать 2 плаката бесплатно';
    return new Promise(resolve=>{
      dialog.returnValue='';
      dialog.addEventListener('close',()=>{
        const confirmed=dialog.returnValue==='generate';
        if(!confirmed){body.replaceChildren();clearURLs(reviewURLs);}
        resolve(confirmed);
      },{once:true});
      dialog.showModal();
      body.scrollTop=0;
    });
  }
  $('review-back').addEventListener('click',()=>dialog.close('cancel'));
  $('review-close').addEventListener('click',()=>dialog.close('cancel'));
  $('confirm-generation').addEventListener('click',()=>dialog.close('generate'));

  // Bind the comparison to the exact submitted job, including while QA
  // polling refreshes the same result. Never reuse it for a ZIP import.
  const snapshotURLs=[];
  let submittedJob=null;
  function snapshot(job){
    const panel=$('review-snapshot');
    clearURLs(snapshotURLs);
    snapshotURLs.push(...reviewURLs.splice(0));
    panel.replaceChildren(...body.children);
    panel.querySelectorAll('button').forEach(node=>node.remove());
    submittedJob=job;
    $('review-originals').open=false;
  }
  function showSnapshot(job){
    $('review-originals').hidden=!job||submittedJob!==job;
  }
  reset();
  window.PromoBrief={reset,track,sources,ai,preset,hasEdits,extracted,documentSource,spelling,brandText,
    validate,review,jump,snapshot,showSnapshot,placement:()=>approvedPlacement};
})();
