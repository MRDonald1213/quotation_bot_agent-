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
  panel.innerHTML = `
    <div class="modal-box assistant-panel">
      <header class="agent-drawer-header">
        <div class="agent-title">
          <span class="agent-mark" aria-hidden="true">✦</span>
          <div>
            <h2 id="assistant-title">Freight AI Assistant</h2>
            <p class="meta">Quotations, suppliers and source evidence</p>
          </div>
        </div>
        <button class="btn btn-ghost btn-circle" type="button" id="close-assistant" aria-label="Close Freight AI Assistant" data-reviewer-allowed>×</button>
      </header>

      <div class="agent-context">
        <label for="assistant-context">Ask about</label>
        <select class="select" id="assistant-context"><option value="intelligence">Supplier directory</option></select>
      </div>

      <div role="log" aria-label="Conversation" aria-live="polite" aria-relevant="additions text" tabindex="0" id="assistant-log" class="agent-conversation">
        <div class="assistant-suggestions" aria-label="Suggested questions">
          <button class="btn btn-outline" type="button" data-question="Show payment terms">Show payment terms</button>
          <button class="btn btn-outline" type="button" data-question="Compare matching suppliers">Compare matching suppliers</button>
          <button class="btn btn-outline" type="button" data-question="Find missing supplier information">Find missing information</button>
          <button class="btn btn-outline" type="button" data-question="Find suppliers operating between Shenzhen and Hamburg">Shenzhen → Hamburg suppliers</button>
          <button class="btn btn-outline" type="button" data-question="Which suppliers offer refrigerated transport?">Refrigerated services</button>
        </div>
      </div>

      <form id="assistant-form" class="agent-composer" data-reviewer-allowed>
        <label for="assistant-question">Your question</label>
        <textarea class="textarea" id="assistant-question" required rows="2" placeholder="Ask about a quotation or supplier…"></textarea>
        <div class="agent-composer-footer">
          <a class="link link-accent" href="#/comparison">Open Comparison</a>
          <button class="btn btn-primary" type="submit" data-reviewer-allowed><span class="loading loading-spinner loading-xs" hidden></span><span>Ask assistant</span></button>
        </div>
      </form>
    </div>`;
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
    panel.querySelector('#assistant-context').focus();
  });
  panel.addEventListener('click', event => {
    if (event.target === panel) close();
  });
  panel.querySelector('#close-assistant').onclick = close;
  const log=panel.querySelector('#assistant-log');
  const addMessage=(role,text,content=null)=>{const user=role==='user';const row=document.createElement('div');row.className=`chat agent-message-enter ${user?'chat-end user-message':'chat-start agent-message'}`;const header=document.createElement('div');header.className='chat-header';header.textContent=user?'You':'Freight AI';const bubble=document.createElement('div');bubble.className=`chat-bubble ${user?'chat-bubble-neutral user-bubble':'chat-bubble-primary agent-bubble'}`;bubble.textContent=text;row.append(header,bubble);if(content)row.append(content);log.append(row);log.scrollTop=log.scrollHeight;return {row,bubble};};
  const suggestions = log.querySelector('.assistant-suggestions');
  const greeting = addMessage('assistant', 'Choose a starting question or ask about a quotation, supplier, or shipment.');
  greeting.row.after(suggestions);
  log.scrollTop = 0;
  const context=panel.querySelector('#assistant-context');
  const loadContexts = async () => {
    const [shipments, databases, quotes] = await Promise.allSettled([
      request('/api/shipments'), request('/api/supplier-databases'),
      request('/api/workspace/quotes?include_intake=true'),
    ]);
    const options = result => result.status === 'fulfilled' && Array.isArray(result.value) ? result.value : [];
    const selected = context.value;
    context.innerHTML = '<option value="intelligence">Supplier directory</option>' +
      `<optgroup label="Quotations">${options(quotes).filter(q=>q.proposal_id||q.record_type!=='intake').map(q=>
        `<option value="${q.proposal_id?'proposal':'quotation'}:${e(q.proposal_id||q.id)}">${e(q.supplier||'Quotation')} · ${e(q.quote_reference||'Reference unavailable')}</option>`).join('')}</optgroup>
      <optgroup label="Shipment comparisons">${options(shipments).map(s=>`<option value="shipment:${e(s.id)}">${e(s.label||s.route||s.reference)}</option>`).join('')}</optgroup>
      <optgroup label="Supplier Master">${options(databases).map(d=>`<option value="database:${e(d.id)}">${e(d.name)}</option>`).join('')}</optgroup>`;
    context.value = selected;
  };
  const addFollowups=(parent,question,kind)=>{const lower=question.toLowerCase();const suggestions=kind==='intelligence'||kind==='database'?lower.includes('compare')?['Show payment terms','Find missing supplier information']:['Compare matching suppliers','Show payment terms','Find missing supplier information']:lower.includes('payment')?['Show missing quotation details','Compare this supplier with another quotation']:lower.includes('compare')?['Show the price evidence','Which quote has the shorter transit time?']:['Show payment terms','Compare this quotation','Find matching suppliers'];const bar=document.createElement('div');bar.className='assistant-suggestions';for(const item of suggestions){const b=document.createElement('button');b.type='button';b.className='btn btn-outline btn-xs';b.textContent=item;b.dataset.question=item;bar.append(b);}parent.append(bar);};
  const renderCompare=(result,shipmentId,question)=>{const box=document.createElement('div');box.className='assistant-answer-structured';const lead=document.createElement('p');lead.textContent=result.explanation||result.answer||'Comparison results';box.append(lead);if(result.rows?.length){const wrap=document.createElement('div');wrap.className='table-scroll';const table=document.createElement('table');table.className='table table-sm';table.innerHTML='<thead><tr><th>Quotation</th><th>Comparable total</th><th>Transit</th><th>Status</th></tr></thead>';const body=document.createElement('tbody');for(const r of result.rows){const tr=document.createElement('tr');if(result.selected_ids?.includes(r.quotation_id))tr.className='assistant-comparison-selected';const name=document.createElement('td'),link=document.createElement('a');link.href=`#/quotations/${encodeURIComponent(r.quotation_id)}`;link.textContent=r.carrier_name||r.quote_reference||'Quotation';name.append(link);const price=document.createElement('td');price.textContent=r.converted_subtotal==null?'Not comparable':`${r.converted_subtotal} ${result.currency||''} / ${r.pricing_unit||'basis unavailable'}`;const transit=document.createElement('td');transit.textContent=r.transit_time||'Not stated';const reason=document.createElement('td');reason.textContent=(r.exclusions||[]).join('; ')||'Comparable';tr.append(name,price,transit,reason);body.append(tr);}table.append(body);wrap.append(table);box.append(wrap);}const explore=document.createElement('a');explore.className='btn btn-sm btn-outline';explore.href=`#/comparison?shipment=${encodeURIComponent(shipmentId)}&question=${encodeURIComponent(question)}`;explore.textContent='Open full comparison';box.append(explore);return box;};
  const fieldIntent=question=>{const q=question.toLowerCase();if(/payment|credit|prepay|net \d/.test(q))return ['payment_terms','Payment terms'];if(/contact|email|phone|telephone/.test(q))return ['contact_email','Supplier contact'];if(/transit|delivery time|how long|fast/.test(q))return ['transit_days_max','Transit time'];if(/fuel|bunker/.test(q))return ['fuel_type','Fuel and surcharges'];if(/valid|expiry|expire/.test(q))return ['valid_until','Quotation validity'];if(/included|exclude|surcharge|additional charge/.test(q))return ['included_services','Included and excluded services'];if(/insurance/.test(q))return ['insurance_included','Cargo insurance'];if(/customs/.test(q))return ['customs_included','Customs service'];if(/origin|destination|route|lane/.test(q))return ['origin','Freight route'];if(/missing|not stated|unknown/.test(q))return ['missing','Missing information'];return null;};
  const answerQuotation=async(id,question)=>{const data=await request(`/api/workspace/quotes/${encodeURIComponent(id)}`);const ask=fieldIntent(question);if(ask?.[0]==='missing'){const gaps=[...data.missing,...data.conflicts].map(f=>data.fields.find(x=>x.field===f)).filter(Boolean);const content=document.createElement('div');content.className='assistant-answer-structured';const text=document.createElement('p');text.textContent=gaps.length?`The quotation has ${gaps.length} missing or unverified required detail(s): ${gaps.map(f=>f.field.replaceAll('_',' ')).join(', ')}.`:'No required fields are currently marked missing or conflicting.';content.append(text);location.hash=`#/quotations/${encodeURIComponent(id)}?highlight=missing`;return {text:`Reviewing ${data.supplier||'this quotation'}: ${text.text}`,content,html:`<p>${e(text.text)}</p>`};}const name=ask?.[0]||null;let field=name?data.fields.find(f=>f.field===name):null;if(name==='contact_email'&&!field?.value)field=data.fields.find(f=>f.field==='contact_phone');if(name==='transit_days_max'&&!field?.value)field=data.fields.find(f=>f.field==='transit_days_min');const content=document.createElement('div');content.className='assistant-answer-structured';if(field){const card=document.createElement('div');card.className='assistant-evidence';const value=field.value==null?'Not identified in the quotation':field.value;card.textContent=`${ask?.[1]||field.field.replaceAll('_',' ')}: ${value} · ${field.status}.`;const evidence=field.evidence?.[0];if(evidence){const source=document.createElement('blockquote');source.textContent=`“${evidence.snippet}” — ${evidence.source_filename}${evidence.page_or_sheet?`, ${evidence.page_or_sheet}`:''}`;card.append(source);}content.append(card);const link=document.createElement('a');link.className='btn btn-sm btn-outline assistant-source-link';link.href=`#/quotations/${encodeURIComponent(id)}?highlight=${encodeURIComponent(field.field)}`;link.textContent='Show this field in quotation details';content.append(link);location.hash=link.hash;return {text:`${data.supplier||'Quotation'} · ${card.textContent}`,content,html:`<div class="assistant-evidence">${e(card.textContent)}</div><a class="assistant-source-link" href="${e(link.href)}">Show this field in quotation details</a>`};}const text=`I could not find a dedicated extracted ${ask?.[1]?.toLowerCase()||'field'} in this quotation. I’ll open the quotation overview so you can inspect its extracted information and source evidence.`;const link=document.createElement('a');link.className='btn btn-sm btn-outline assistant-source-link';link.href=`#/quotations/${encodeURIComponent(id)}?highlight=additional_conditions`;link.textContent='Open quotation overview';content.append(link);location.hash=link.hash;return {text,content,html:`<a class="assistant-source-link" href="${e(link.href)}">Open quotation overview</a>`};};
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
  const answerProposal = async (id, question) => {
    const result = await request(`/api/destination-proposals/${encodeURIComponent(id)}`);
    const fieldsByIntent = {
      payment_terms: ['Payment_Terms'], contact_email: ['Supplier_Contact_Email', 'Primary_Contact_Email'],
      transit_days_max: ['Delivery_Time', 'Transit_Time_Min_Days', 'Transit_Time_Max_Days'],
      fuel_type: ['Fuel_Type', 'Fuel_Surcharge'], valid_until: ['Quotation_Valid_Until'],
      included_services: ['Included_Charges', 'Excluded_Charges', 'Additional_Charges'],
      insurance_included: ['Insurance_Included'], customs_included: ['Customs_Included'],
      origin: ['Origin_City', 'Origin_Port', 'Destination_City', 'Destination_Port'],
    };
    const intent = fieldIntent(question)?.[0];
    const labels = Object.fromEntries(result.schema.map(field=>[field.name, field.label||field.name.replaceAll('_',' ')]));
    const content = document.createElement('div');
    content.className = 'assistant-answer-structured';
    const link = document.createElement('a');
    link.href = `#/proposals/${encodeURIComponent(id)}`;
    link.textContent = 'Review extraction and evidence';
    if (/\bcompar(?:e|ison)\b/i.test(question)) {
      link.href = '#/comparison';
      link.textContent = 'Open comparable supplier quotations';
      content.append(link);
      return {text: 'Comparison groups reviewed and imported offers with matching routes and pricing terms.', content};
    }
    const fields = intent==='missing' ? [...new Set([...result.missing, ...result.uncertain])] : (fieldsByIntent[intent]||[]);
    for (const field of fields) {
      if (!(field in labels)) continue;
      const entry = document.createElement('div');
      entry.className = 'assistant-evidence';
      const missing = result.missing.includes(field);
      const uncertain = result.uncertain.includes(field);
      const value = result.values[field] || 'Not stated';
      entry.textContent = `${labels[field]}: ${missing ? 'Missing' : value}${uncertain ? ' · needs confirmation' : ''}`;
      if (result.evidence?.[field]) {
        const snippet = document.createElement('blockquote');
        snippet.textContent = result.evidence[field];
        entry.append(snippet);
      }
      content.append(entry);
    }
    const text = content.children.length ? `Here’s what is recorded for ${result.values.Quotation_Reference||'this quotation'}.`
      : intent==='missing' ? 'This quotation has no required fields marked missing or uncertain.'
      : 'I couldn’t identify a matching field. Open the quotation to see all recorded details.';
    content.append(link);
    return {text, content};
  };

  const form = panel.querySelector('#assistant-form');
  const send = form.querySelector('button[type="submit"]');
  const input = form.querySelector('textarea');
  const spinner = send.querySelector('.loading');
  let busy = false;
  const setBusy = busy => {
    send.disabled = busy;
    spinner.hidden = !busy;
    form.setAttribute('aria-busy', String(busy));
    for (const suggestion of panel.querySelectorAll('[data-question]')) suggestion.disabled = busy;
  };
  panel.addEventListener('click', event => {
    const suggestion = event.target.closest('[data-question]');
    if (suggestion) void ask(suggestion.dataset.question);
    if (event.target.closest('a[href^="#/"]')) close();
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    void ask(input.value);
  });
  async function ask(question) {
    question = question.trim();
    if (!question || busy) return;
    busy = true;
    const [kind, id] = context.value.split(':');
    addMessage('user', question);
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
      let response, structured = null;
      if(kind==='proposal'&&id){const result=await answerProposal(id,question);structured=result.content;response={answer:result.text};}else if(kind==='quotation'&&id&&!/compare|versus| vs\.? /.test(question.toLowerCase())){const result=await answerQuotation(id,question);structured=result.content;response={answer:result.text};}else if(kind==='quotation'&&id){const detail=await request(`/api/workspace/quotes/${encodeURIComponent(id)}`);response=await request('/api/workspace/comparison',{shipment_id:detail.quotation.shipment_id,question});structured=renderCompare(response,detail.quotation.shipment_id,question);}else if(kind==='shipment'&&id){response=await request('/api/workspace/comparison',{shipment_id:id,question});structured=renderCompare(response,id,question);}else if(kind==='database'&&id&&!/\b(?:payments?|missing|compare|comparison)\b/i.test(question)){response=await request('/api/supplier-agent/chat',{database_id:id,question});const cites=(response.citations||[]).map(c=>Object.values(c).filter(Boolean).join(' · ')).filter(Boolean);if(cites.length){structured=document.createElement('div');structured.className='assistant-answer-structured';const refs=document.createElement('div');refs.className='assistant-evidence';refs.textContent=`Supplier record references: ${cites.join(' | ')}`;structured.append(refs);}}else{response=await request('/api/supplier-intelligence/query',{question});structured=document.createElement('div');structured.className='assistant-answer-structured';if(response.details?.length) structured.append(renderDetails(response));
    if(response.data_note){const note=document.createElement('p');note.className='assistant-evidence';note.textContent=response.data_note;structured.append(note);}if(response.supplier_comparison?.length>1){const suppliers=response.supplier_comparison.map(item=>item.supplier);const dimensions=[['Services',s=>(s.services||[]).map(x=>`${x.Transport_Mode||'Mode unavailable'} · ${x.Service_Type||'Service unavailable'}`).join('; ')||'Not provided'],['Recorded lanes',s=>(s.lanes||[]).map(x=>`${x.Origin_City||x.Origin_Port||'?'} → ${x.Destination_City||x.Destination_Port||'?'} · ${x.Verification_Status||'verification unavailable'}`).join('; ')||s.Primary_Lanes_Regions||'Not provided'],['Payment terms',s=>(s.contracts||[]).map(x=>`${x.Payment_Terms||'Terms unavailable'} · ${x.Verification_Status||'unverified'}`).join('; ')||s.Payment_Terms||'Not provided'],['Quotation examples',s=>(s.quotations||[]).map(x=>`${x.Quotation_Reference||x.Quotation_ID}: ${x.Origin_City||'?'} → ${x.Destination_City||'?'} · ${x.Quoted_Price||'?'} ${x.Currency||''} / ${x.Pricing_Basis||'basis unknown'} · ${x.Record_Data_Status||'unverified'}`).join('; ')||'No quotation examples'],['Compliance',s=>(s.compliance||[]).map(x=>`${x.Certification_Name||x.Compliance_Type} · ${x.Verification_Status||'not verified'}`).join('; ')||'Not provided'],['Verification',s=>s.Verification_Status||'Not provided']];const wrap=document.createElement('div');wrap.className='table-scroll';const table=document.createElement('table');table.className='table table-sm';const head=document.createElement('thead'),headRow=document.createElement('tr'),blank=document.createElement('th');blank.textContent='Dimension';headRow.append(blank);suppliers.forEach(s=>{const th=document.createElement('th');th.textContent=s.Supplier_Name;headRow.append(th);});head.append(headRow);const body=document.createElement('tbody');dimensions.forEach(([title,get])=>{const tr=document.createElement('tr'),th=document.createElement('th');th.textContent=title;tr.append(th);suppliers.forEach(s=>{const td=document.createElement('td');td.textContent=get(s);tr.append(td);});body.append(tr);});table.append(head,body);wrap.append(table);structured.append(wrap);}if(response.exact_matches?.length||response.partial_matches?.length){const matches=[...response.exact_matches.map(s=>({...s,kind:'recorded'})),...response.partial_matches.map(s=>({...s,kind:'partial'}))];const shown=matches.slice(0,5);const list=document.createElement('div');list.className='assistant-match-list';list.innerHTML=shown.map(s=>`<article class="supplier-directory-card"><strong>${e(s.Supplier_Name)}</strong><span class="badge ${s.kind==='recorded'?'badge-success':'badge-warning'}">${e(s.kind==='partial'?'Partial fit':s.match_kind==='exact_lane'?'Exact lane':s.match_kind==='recorded_service'?'Recorded service fit':s.match_kind==='supplier_name'?'Name match':'Recorded fit')}</span><p>${e(s.match_reason||'A recorded supplier field matches')}</p>${s.source_references?.length?`<small class="meta">Sources: ${e(s.source_references.join(', '))}</small>`:''}<a class="btn btn-xs btn-outline" href="#/suppliers/${encodeURIComponent(s.Supplier_ID)}">Open supplier profile</a></article>`).join('');structured.append(list);if(matches.length>shown.length){const more=document.createElement('a');more.className='btn btn-sm btn-outline';more.href='#/suppliers';more.textContent=`View all ${matches.length} matching records`;structured.append(more);}}}
      if (response.wording === 'plain') {
        structured ||= document.createElement('div');
        structured.classList.add('assistant-answer-structured');
        const status = document.createElement('p');
        status.className = 'assistant-evidence';
        status.textContent = 'Showing the workspace result. GPT wording wasn’t available for this reply.';
        structured.prepend(status);
      }
      const answer = response.answer || response.explanation || response.plain_answer || 'No answer was returned. Try again.';
      pending.bubble.textContent = answer;
      if (structured) pending.row.append(structured);
      addFollowups(pending.row, question, kind);
    } catch (error) {
      pending.bubble.textContent = error.message || 'The assistant could not complete this request. Try again.';
      pending.bubble.classList.add('assistant-error');
    } finally {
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
  context.focus();
};
