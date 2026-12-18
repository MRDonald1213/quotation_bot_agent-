document.getElementById('open-assistant').onclick = async () => {
  const old = document.getElementById('assistant-drawer');
  if (old) { old.dispatchEvent(new Event('assistant-open')); return; }
  const { e } = WorkspacePages;
  const request = (path, body) => WorkspacePages.request(path, body, {trackRoute: false});
  const toggle=document.getElementById('open-assistant');toggle.setAttribute('aria-expanded','true');
  const panel = document.createElement('dialog');
  panel.id='assistant-drawer';
  panel.className='modal modal-end assistant-dialog';
  panel.setAttribute('role','dialog'); panel.setAttribute('aria-modal','true'); panel.setAttribute('aria-labelledby','assistant-title');
  const t = key=>FreightLocale.text(key);
  const glyphs={
    sparkle:'M10 4Q11 12 19 13Q11 14 10 22Q9 14 1 13Q9 12 10 4ZM19 1Q19 5 23 6Q19 7 19 11Q18 7 14 6Q18 5 19 1Z',
    pulse:'M2 12h5l3-8 4 16 3-8h5',close:'M6 6l12 12M18 6L6 18',
    compare:'M3 7h17l-4-4M21 17H4l4 4',
    price:'M14 2H5v20h14V7l-5-5v5h5M14.5 11H11a1.5 1.5 0 0 0 0 3h2a1.5 1.5 0 0 1 0 3H9.5M12 9.5V11m0 6v1.5',
    search:'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M16 16l6 6M10 6v4m0 3v.1',
    snow:'M12 2v20M9 4l3 3 3-3M9 20l3-3 3 3M3 7l18 10M3 17L21 7M3 10l4-1-1-4M18 19l-1-4 4-1M3 14l4 1-1 4M18 5l-1 4 4 1',
    route:'M3 19a2 2 0 1 0 4 0 2 2 0 1 0-4 0M5 17V9a4 4 0 1 1 8 0v5a4 4 0 0 0 8 0V4m-3 3 3-3 2 3',
    mic:'M7 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zM3 11a7 7 0 0 0 14 0M10 18v4m-4 0h8M19 2l1 3 3 1-3 1-1 3-1-3-3-1 3-1z',
    stop:'M6 6h12v12H6z',send:'M22 2 9 15M22 2l-8 20-5-7-7-5z'
  };
  const icon=(key,size=17)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${glyphs[key]}"/></svg>`;
  panel.innerHTML = `
    <div class="modal-box assistant-panel">
      <header class="agent-drawer-header">
        <div class="agent-grip" aria-hidden="true"></div>
        <div class="agent-mark">${icon('sparkle',23)}</div>
        <div class="agent-title">
          <div class="agent-heading">
            <h2 id="assistant-title">Freight AI Assistant</h2>
            <span id="agent-connection" class="badge" role="status">${icon('pulse',14)}<span></span></span>
          </div>
          <p>Quotations, suppliers and source evidence</p>
        </div>
        <button type="button" class="btn btn-ghost btn-circle" id="close-assistant" aria-label="Close Freight AI Assistant" data-reviewer-allowed>${icon('close',18)}</button>
      </header>

      <div role="log" aria-label="Conversation" aria-live="polite" aria-relevant="additions text" tabindex="0" id="assistant-log" class="agent-conversation">
        <div class="assistant-suggestions" aria-label="Suggested questions">
        </div>
      </div>

      <form id="assistant-form" class="agent-composer" data-reviewer-allowed>
        <div class="agent-question-head"><label for="assistant-question">Your question</label>
          <button type="button" id="clear-history" class="btn btn-ghost btn-xs" hidden>Clear history</button></div>
        <div class="agent-input">
          <textarea class="textarea" id="assistant-question" maxlength="1800" required rows="2" placeholder="Ask about a quotation or supplier…"></textarea>
          <button type="button" class="btn btn-ghost btn-circle" id="voice" data-reviewer-allowed aria-pressed="false" aria-label="Dictate">${icon('mic',19)}</button>
        </div>
        <small id="voice-status" role="status"></small>
        <div class="agent-composer-footer">
          <a class="link" href="#/comparison">${icon('compare')}<span>Open Comparison</span></a>
          <button class="btn btn-primary" type="submit" data-reviewer-allowed><span class="loading loading-spinner loading-xs" hidden></span>${icon('send')}<span>Ask assistant</span></button>
        </div>
      </form>
    </div>`;
  const connection=panel.querySelector('#agent-connection');
  const setConnection=state=>{
    connection.dataset.state=state;
    connection.querySelector('span').textContent=t(state);
    connection.title=t('Workspace connection');
  };
  setConnection('Connecting…');
  window.addEventListener('offline',()=>setConnection('Offline'));
  window.addEventListener('online',()=>{if(panel.open)void loadContexts();});
  const grip=panel.querySelector('.agent-grip');
  let startY;
  grip.onpointerdown=event=>{startY=event.clientY;grip.setPointerCapture(event.pointerId);};
  grip.onpointerup=event=>{if(event.clientY-startY>60)panel.close();};
  document.body.append(panel);
  panel.showModal();

  const close = () => panel.close();
  panel.addEventListener('close', () => {
    toggle.setAttribute('aria-expanded','false');
    toggle.focus();
  });
  panel.addEventListener('assistant-open', () => {
    if (!panel.open) panel.showModal();
    toggle.setAttribute('aria-expanded','true');
    input.focus();void loadContexts();
  });
  panel.addEventListener('click', event => {
    if (event.target === panel) close();
  });
  panel.querySelector('#close-assistant').onclick = close;
  const log=panel.querySelector('#assistant-log');
  const addMessage=(role,text,content=null)=>{const user=role==='user';const row=document.createElement('div');row.className=`chat agent-message-enter ${user?'chat-end user-message':'chat-start agent-message'}`;const header=document.createElement('div');header.className='chat-header';if(!user)header.innerHTML=icon('sparkle',14);header.append(user?t('You'):'Freight AI');const bubble=document.createElement('div');bubble.className=`chat-bubble ${user?'chat-bubble-neutral user-bubble':'chat-bubble-primary agent-bubble'}`;bubble.textContent=text;row.append(header,bubble);if(content)row.append(content);log.append(row);log.scrollTop=log.scrollHeight;return {row,bubble};};
  const suggestions = log.querySelector('.assistant-suggestions');
  const greeting = addMessage('assistant', 'Choose a starting question or ask about a quotation, supplier, or shipment.');
  greeting.bubble.classList.add('agent-welcome');
  greeting.bubble.insertAdjacentHTML('afterbegin',icon('sparkle',19));
  greeting.row.after(suggestions);
  log.scrollTop = 0;
  const clearHistory=panel.querySelector('#clear-history');
  let turns=[],restored=false;
  const languages=['en','ru','az'];
  const local=(en,ru,az)=>[en,ru,az][Math.max(0,languages.indexOf(document.documentElement.lang))];
  clearHistory.textContent=local('Clear history','Очистить историю','Tarixçəni sil');
  clearHistory.onclick=async()=>{
    if(busy||!confirm(local('Delete this chat and reset suggestions?','Удалить переписку и сбросить подсказки?','Söhbəti silib təklifləri sıfırlamaq istəyirsiniz?')))return;
    try{
      await request('/api/assistant/clear',{});
      turns=[];
      log.replaceChildren(greeting.row,suggestions);
      await loadContexts();
    }catch{addMessage('assistant',local('Could not clear history.','Не удалось очистить историю.','Tarixçə silinmədi.'));}
  };
  let quotes=[],shipments=[],questions=[],generation=0;
  const quoteContext=q=>(q.proposal_id?'proposal:':'quotation:')+(q.proposal_id||q.id);
  const current=()=>location.hash.split('?')[0].split('/').pop();
  const norm=value=>String(value||'').trim().toLowerCase();
  const buttons=(parent,items)=>{
    parent.replaceChildren();
    for(const [question,context,glyph,caption] of items){
      const b=document.createElement('button');
      b.className='btn btn-outline btn-sm';b.type='button';
      b.dataset.question=question;
      b.dataset.context=context;
      b.innerHTML=icon(glyph||'sparkle');
      const label=document.createElement('span');
      label.textContent=caption||t(question);
      b.append(label);
      b.setAttribute('data-reviewer-allowed','');parent.append(b);
    }
  };
  async function loadContexts(){
    const ticket=++generation;
    const responses=await Promise.allSettled(['/api/workspace/quotes?include_intake=true','/api/shipments','/api/supplier-intelligence','/api/assistant/history'].map(path=>request(path)));
    if(ticket!==generation)return;
    setConnection(responses.every(r=>r.status==='fulfilled')?'Online':
      responses.some(r=>r.status==='fulfilled')?'Limited':'Offline');
    const [rows,requests,directory,history]=responses.map(r=>r.status==='fulfilled'?r.value:null);
    quotes=(rows||[]).filter(q=>(q.proposal_id||q.record_type!=='intake')&&q.review_status!=='rejected');
    shipments=requests||[];
    if(history&&!busy){
      clearHistory.hidden=!history.persistent;
      if(!restored&&history.persistent){
        restored=true;
        turns=history.turns;
        for(const turn of turns){
          addMessage('user',turn.question);
          display(addMessage('assistant',turn.answer),turn);
        }
      }
    }
    questions=[];
    const focus=quotes.find(q=>(q.proposal_id||q.id)===current());
    const ordered=[...new Set([focus,...quotes.filter(q=>q.missing?.length||q.conflicts?.length),...quotes].filter(Boolean))];
    const caption=(key,ref)=>ordered.length===1?t(key):`${t(key)} · ${ref}`;
    for(const q of ordered.slice(0,3)){
      const label=q.quote_reference||q.supplier||'this quotation';
      const route=q.origin&&q.destination?` (${q.origin} → ${q.destination})`:'';
      const gaps=q.missing?.length||q.conflicts?.length;
      questions.push([gaps?`Which details are missing or uncertain for ${label}${route}?`:`What is the quoted price for ${label}${route}?`,quoteContext(q),gaps?'search':'price',
        caption(gaps?'Find missing information':'Show quoted price',label)]);
    }
    if(ordered.length){
      const q=ordered[0],ref=q.quote_reference||q.supplier||'this quotation';
      questions.push([`What are the payment terms for ${ref}?`,quoteContext(q),'price',caption('Show payment terms',ref)],
        [`How long is transit for ${ref}?`,quoteContext(q),'route',caption('Show transit time',ref)]);
    }
    if(quotes.filter(q=>q.review_status==='imported').length>1)questions.unshift(['Compare matching suppliers','intelligence','compare']);
    const lane=ordered.find(q=>q.origin&&q.destination);
    if(lane)questions.push([`Which suppliers cover the route from ${lane.origin} to ${lane.destination}?`,
      'intelligence','route',`${lane.origin} → ${lane.destination} · ${t('Suppliers')}`]);
    if(/reefer|refrigerat|temperature-controlled|cold chain/i.test(JSON.stringify(directory?.suppliers||[])))
      questions.push(['Which suppliers offer refrigerated services?','intelligence','snow',t('Refrigerated services')]);
    if(!questions.length&&directory?.suppliers?.length)questions.push(['Find missing supplier information','intelligence','search']);
    if(!questions.length&&shipments.length)questions.push([`Compare offers for ${shipments[0].reference||shipments[0].label}`,'shipment:'+shipments[0].id,'compare']);
    if(!questions.length)questions.push(['How do I start reviewing quotations?','help']);
    personalize();
    buttons(suggestions,questions.slice(0,5));
    suggestions.hidden=busy;
    if(!busy){log.append(suggestions);if(turns.length)log.scrollTop=log.scrollHeight;}
  }
  function personalize(){
    const counts={};
    for(const turn of turns)counts[turn.topic]=(counts[turn.topic]||0)+1;
    const extras={
      mail:local('What mail arrived?','Какие письма пришли?','Hansı məktublar gəlib?'),
      compare:local('Which offer should I choose?','Какое предложение выбрать?','Hansı təklifi seçim?'),
      write:local('How do I send a draft?','Как отправить черновик?','Qaralamanı necə göndərim?'),
      help:local('How does this page work?','Как работает эта страница?','Bu səhifə necə işləyir?')
    };
    for(const [key,label] of Object.entries(extras)){
      if((counts[key]||key==='mail'||key==='help')&&!questions.some(item=>item[0]===label))
        questions.push([label,'',key==='compare'?'compare':'sparkle',label,key]);
    }
    const score=item=>counts[item[4]||(/payment/i.test(item[0])?'payment':/transit/i.test(item[0])?'transit':
      /missing/i.test(item[0])?'missing':/price/i.test(item[0])?'price':/compare/i.test(item[0])?'compare':'directory')]||0;
    questions.sort((a,b)=>score(b)-score(a));
  }
  const renderDetails = response => {
    const list = document.createElement('ul');
    list.className = 'assistant-match-list';
    list.setAttribute('aria-label', response.details_title || 'Supporting records');
    for (const entry of response.details) {
      const item = document.createElement('li');
      item.className = 'supplier-directory-card';
      const title = document.createElement('strong');
      title.textContent = entry.supplier;
      const reference = document.createElement('small');
      reference.textContent = entry.reference;
      const value = document.createElement('p');
      value.textContent = entry.value;
      item.append(title, reference, value);
      if (entry.proposal_id) {
        const source = document.createElement('a');
        source.href = `#/proposals/${encodeURIComponent(entry.proposal_id)}`;
        source.textContent = 'Review extraction and evidence';
        item.append(source);
      }
      list.append(item);
    }
    return list;
  };
  function display(message,data){
    message.bubble.textContent=data.answer;
    message.bubble.translate=false;
    let structured=document.createElement('div');
    structured.className='assistant-answer-structured';
    if(data.report){
      for(const item of data.report.rows){
        const line=document.createElement('a');
        line.href='#/quotations/'+encodeURIComponent(item.quotation_id);
        line.textContent=[item.carrier_name||item.quote_reference,item.converted_subtotal,data.report.currency,item.transit_time,...(item.exclusions||[])].filter(Boolean).join(' · ');
        structured.append(line);
      }
    }
    if(data.directory){
      const response=data.directory;
      structured=document.createElement('div');structured.className='assistant-answer-structured';if(response.details?.length) structured.append(renderDetails(response));
    if(response.data_note && !response.details_title && (response.exact_matches?.length || response.partial_matches?.length)){const note=document.createElement('p');note.className='assistant-evidence';note.textContent=response.data_note;structured.append(note);}if(response.supplier_comparison?.length>1){const suppliers=response.supplier_comparison.map(item=>item.supplier);const dimensions=[['Services',s=>(s.services||[]).map(x=>`${x.Transport_Mode||'Mode unavailable'} · ${x.Service_Type||'Service unavailable'}`).join('; ')||'Not provided'],['Recorded lanes',s=>(s.lanes||[]).map(x=>`${x.Origin_City||x.Origin_Port||'?'} → ${x.Destination_City||x.Destination_Port||'?'} · ${x.Verification_Status||'verification unavailable'}`).join('; ')||s.Primary_Lanes_Regions||'Not provided'],['Payment terms',s=>(s.contracts||[]).map(x=>`${x.Payment_Terms||'Terms unavailable'} · ${x.Verification_Status||'unverified'}`).join('; ')||s.Payment_Terms||'Not provided'],['Quotation examples',s=>(s.quotations||[]).map(x=>`${x.Quotation_Reference||x.Quotation_ID}: ${x.Origin_City||'?'} → ${x.Destination_City||'?'} · ${x.Quoted_Price||'?'} ${x.Currency||''} / ${x.Pricing_Basis||'basis unknown'} · ${x.Record_Data_Status||'unverified'}`).join('; ')||'No quotation examples'],['Compliance',s=>(s.compliance||[]).map(x=>`${x.Certification_Name||x.Compliance_Type} · ${x.Verification_Status||'not verified'}`).join('; ')||'Not provided'],['Verification',s=>s.Verification_Status||'Not provided']];const wrap=document.createElement('div');wrap.className='table-scroll';const table=document.createElement('table');table.className='table table-sm';const head=document.createElement('thead'),headRow=document.createElement('tr'),blank=document.createElement('th');blank.textContent='Dimension';headRow.append(blank);suppliers.forEach(s=>{const th=document.createElement('th');th.textContent=s.Supplier_Name;headRow.append(th);});head.append(headRow);const body=document.createElement('tbody');dimensions.forEach(([title,get])=>{const tr=document.createElement('tr'),th=document.createElement('th');th.textContent=title;tr.append(th);suppliers.forEach(s=>{const td=document.createElement('td');td.textContent=get(s);tr.append(td);});body.append(tr);});table.append(head,body);wrap.append(table);structured.append(wrap);}if(!response.details_title && (response.exact_matches?.length||response.partial_matches?.length)){const matches=[...response.exact_matches.map(s=>({...s,kind:'recorded'})),...response.partial_matches.map(s=>({...s,kind:'partial'}))];const shown=matches.slice(0,5);const list=document.createElement('div');list.className='assistant-match-list';list.innerHTML=shown.map(s=>`<article class="supplier-directory-card"><strong>${e(s.Supplier_Name)}</strong><span class="badge ${s.kind==='recorded'?'badge-success':'badge-warning'}">${e(s.kind==='partial'?'Partial fit':s.match_kind==='exact_lane'?'Exact lane':s.match_kind==='recorded_service'?'Recorded service fit':s.match_kind==='supplier_name'?'Name match':'Recorded fit')}</span><p>${e(s.match_reason||'A recorded supplier field matches')}</p>${s.source_references?.length?`<small class="meta">Sources: ${e(s.source_references.join(', '))}</small>`:''}<a class="btn btn-xs btn-outline" href="#/suppliers/${encodeURIComponent(s.Supplier_ID)}">Open supplier profile</a></article>`).join('');structured.append(list);if(matches.length>shown.length){const more=document.createElement('a');more.className='btn btn-sm btn-outline';more.href='#/suppliers';more.textContent=`View all ${matches.length} matching records`;structured.append(more);}}
    }
    for(const item of data.fields||[]){
      const entry=document.createElement('div');
      entry.className='assistant-evidence';
      entry.textContent=t(item.label)+': '+(item.value??t('Missing'))+(item.uncertain?' · '+t('needs confirmation'):'');
      if(item.evidence && typeof item.evidence==='string'){
        const source=document.createElement('blockquote');
        source.textContent=item.evidence;entry.append(source);
      }
      structured.append(entry);
    }
    if(data.draft){
      const d=data.draft;
      const local=(en,ru,az)=>({en,ru,az}[data.language]||en);
      const card=document.createElement('section');
      card.className='assistant-evidence agent-letter';
      const address=document.createElement('strong');
      address.textContent=local('To','Кому','Kimə')+': '+(d.recipient||local('Specify one address','Укажите один адрес','Bir ünvan göstərin'));
      const subject=document.createElement('div');
      subject.textContent=local('Subject','Тема','Mövzu')+': '+d.subject;
      const body=document.createElement('div');
      body.textContent=d.body;
      const copy=document.createElement('button');
      copy.type='button';copy.className='btn btn-sm btn-outline';copy.dataset.reviewerAllowed='';
      copy.textContent=local('Copy text','Скопировать текст','Mətni köçür');
      copy.onclick=async()=>{
        try{await navigator.clipboard.writeText(d.body);copy.textContent=local('Copied','Скопировано','Köçürüldü');}
        catch{copy.textContent=local('Select text manually','Выделите текст вручную','Mətni əl ilə seçin');}
      };
      card.append(address,subject,body,copy);structured.append(card);
    }
    if(data.link?.startsWith('#/')){
      const link=document.createElement('a');
      link.href=data.link;
      link.textContent=data.fields?t('Review extraction and evidence'):local('Open section','Открыть раздел','Bölməni aç');
      structured.append(link);
    }
    if(structured.childElementCount)message.row.append(structured);
  }

  const form = panel.querySelector('#assistant-form');
  const send = form.querySelector('button[type="submit"]');
  const input = form.querySelector('textarea');
  for(const eventName of ['paste','drop'])input.addEventListener(eventName,event=>{
    const transfer=event.clipboardData||event.dataTransfer;
    if(transfer?.files.length||transfer?.types.includes('Files')){
      event.preventDefault();
      info.textContent=local('Text only.','Можно вставить только текст.','Yalnız mətn qəbul edilir.');
    }
  });
  const spinner = send.querySelector('.loading');
  let busy = false;
  const setBusy = busy => {
    send.disabled = busy;mic.disabled=busy || !Speech;
    spinner.hidden = !busy;
    form.setAttribute('aria-busy', String(busy));
    for (const suggestion of panel.querySelectorAll('[data-question]')) suggestion.disabled = busy;
  };
  panel.addEventListener('click', event => {
    const suggestion = event.target.closest('[data-question]');
    if (suggestion) void ask(suggestion.dataset.question,suggestion.dataset.context,suggestion.textContent);
    if (event.target.closest('a[href^="#/"]')) close();
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    void ask(input.value);
  });
  async function ask(question,scope,caption) {
    question = question.trim();
    if (!question || busy) return;
    busy = true;
    const asked=addMessage('user',caption||question);
    clearHistory.disabled=true;
    input.value = '';
    setBusy(true);
    suggestions.hidden = true;
    const pending = addMessage('assistant', '');
    const dots = document.createElement('span');
    dots.className = 'loading loading-dots loading-sm';
    dots.setAttribute('aria-hidden', 'true');
    pending.bubble.classList.add('assistant-pending');
    pending.bubble.append(dots, 'Thinking…');
    try {
      const data=await request('/api/assistant/ask',{
        question,language:local('en','ru','az'),context:scope||'',page:location.hash.split('?')[0].slice(0,150)
      });
      if(data.topic==='blocked'){
        pending.row.remove();asked.row.remove();
        info.textContent=local('Only appropriate work questions are supported.','Только рабочие вопросы без ненормативной лексики.','Yalnız etik iş sualları qəbul olunur.');
        return;
      }
      info.textContent='';
      display(pending,data);
      if(data.topic==='unavailable'){
        pending.bubble.classList.add('assistant-error');
        const retry=document.createElement('button');
        retry.type='button';
        retry.className='btn btn-sm btn-outline';
        retry.dataset.reviewerAllowed='';
        retry.textContent=local('Try again','Повторить','Yenidən cəhd et');
        retry.onclick=()=>{
          if(busy)return;
          asked.row.remove();
          pending.row.remove();
          const unsent=input.value;
          void ask(question,scope,caption);
          input.value=unsent;
        };
        pending.row.append(retry);
        return;
      }
      turns.push({question,topic:data.topic});turns=turns.slice(-50);
      personalize();
      if(data.open && data.link?.startsWith('#/') && panel.open){ close();location.hash=data.link; }
    } catch (error) {
      pending.bubble.textContent = error.message || 'The assistant could not complete this request. Try again.';
      pending.bubble.classList.add('assistant-error');
    } finally {
      clearHistory.disabled=false;
      buttons(suggestions,questions.filter(([q])=>q!==question).slice(0,3));
      suggestions.hidden=false;log.append(suggestions);
      busy = false;
      pending.bubble.classList.remove('assistant-pending');
      setBusy(false);
      if (panel.open) {
        input.focus();
        const answer = pending.row.querySelector('.assistant-answer-structured');
        if (answer && answer.scrollHeight > log.clientHeight * .45) {
          log.scrollTop = log.scrollTop + pending.row.getBoundingClientRect().top - log.getBoundingClientRect().top;
        } else {
          log.scrollTop = log.scrollHeight;
        }
      }
    }
  }
  void loadContexts();
  input.focus();
  const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
  const mic=panel.querySelector('#voice'),info=panel.querySelector('#voice-status');
  if(!Speech){
    mic.disabled=true;
    mic.title=t('Dictation unavailable in this browser');
    mic.setAttribute('aria-label',mic.title);
  }else{
    mic.hidden=false;
    mic.title=t('Browser dictation may use an online speech service. Review the text before submitting.');
    const voice=new Speech();
    let listening=false,keep=false;
    const reset=()=>{listening=false;mic.innerHTML=icon('mic',19);mic.setAttribute('aria-label',t('Dictate'));mic.setAttribute('aria-pressed','false');};
    mic.onclick=()=>{
      if(listening){voice.stop();return;}
      voice.lang=({az:'az-AZ',ru:'ru-RU',en:'en-US'})[document.documentElement.lang]||document.documentElement.lang||'en-US';
      try{
        listening=keep=true;
        mic.innerHTML=icon('stop',19);mic.setAttribute('aria-label',t('Stop'));mic.setAttribute('aria-pressed','true');
        info.textContent='Listening… Review your question before sending.';voice.start();
      }catch{keep=false;reset();info.textContent='Dictation could not start. Type your question instead.';}
    };
    voice.onresult=event=>{
      if(keep&&panel.open)input.value=[input.value.trim(),event.results[0][0].transcript].filter(Boolean).join(' ');
      info.textContent='';input.focus();
    };
    voice.onerror=event=>{info.textContent=event.error==='not-allowed'?'Allow microphone access in your browser to dictate.':'Dictation unavailable. You can type instead.';};
    voice.onend=()=>{reset();if(info.textContent===FreightLocale.text('Listening… Review your question before sending.'))info.textContent='';};
    panel.addEventListener('close',()=>{keep=false;if(listening)voice.abort();});
  }
  window.addEventListener('hashchange',()=>{lastContext='';if(panel.open)void loadContexts();});
  const refresh=setInterval(()=>{
    if(!panel.isConnected){clearInterval(refresh);return;}
    if(panel.open&&!busy&&!document.hidden)void loadContexts();
  },60000);
};
