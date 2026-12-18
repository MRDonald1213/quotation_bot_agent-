/* Canonical quotation pages; business decisions come from the service DTOs. */
window.WorkspacePages = (() => {
  const e = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const workDay = date => date ? new Intl.DateTimeFormat("sv-SE",{timeZone:window.freightSession?.timezone}).format(new Date(date)) : "";
  const label = value => String(value).replaceAll('_', ' ');
  const link = (id, text) => `<a class="btn btn-sm btn-outline" href="#/quotations/${e(id)}">${e(text)}</a>`;
  const request = async (path, body, {trackRoute = true} = {}) => {
    const epoch=window.freightRouteEpoch;
    const response=await fetch(path, body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    const text=await response.text();
    let data={};
    let invalidJson=false;
    if(text){try{data=JSON.parse(text);}catch{invalidJson=true;data={error:text.slice(0,400)};}}
    if(trackRoute&&epoch!==window.freightRouteEpoch)throw new DOMException('Navigation changed','AbortError');
    if(response.status===401){location.href='/login'+location.hash; throw Error('Please sign in');}
    if(!response.ok) throw Error(data.error || `Request failed (${response.status})`);
    if(invalidJson) throw Error('The server returned an unreadable response. Please reload and try again.');
    return data;
  };
  const root = () => document.getElementById('view');
  const notice = text => {const node=document.getElementById('workspace-notice'); if(node) node.textContent=text;};
  const run = async (button, action) => {button.disabled=true; try{await action();}catch(error){if(error.name!=='AbortError')notice(error.message);}finally{button.disabled=false;}};
  const heading = (title, guide) => {document.getElementById('page-title').textContent=title; document.getElementById('page-guide').textContent=guide;};
  const frame = html => {root().innerHTML=`<p id="workspace-notice" role="status" aria-live="polite"></p>${html}`;};
  const quoteFilters = new Map();
  const resetQuoteFilters = () => quoteFilters.delete(false);
  async function list(archived=false) {
    heading(archived?'Archived quotations':'Quotations',archived?'Preserved decisions, sources and correspondence.':'Review received quotations, resolve missing information, then approve and import.');
    const [rows, otherRows, messages, drafts, localDrafts] = await Promise.all([request(`/api/workspace/quotes?archived=${archived}&include_intake=true`),request(`/api/workspace/quotes?archived=${!archived}`),request('/api/gmail/inbox'),request('/api/supplier-email-drafts'),request('/api/drafts')]);
    const proposals=archived?[]:await request('/api/destination-proposals');
    const proposalStatus = status => ({ready_for_approval:'Awaiting approval',approved:'Approved · awaiting import',imported:'Imported successfully',rejected:'Rejected',needs_information:'Missing information'}[status] || label(status));
    const proposalTone = status => status==='imported'?'badge-success':status==='approved'?'badge-info':status==='ready_for_approval'?'badge-warning':status==='rejected'?'badge-ghost':'badge-error';
    const readyProposalCount=proposals.filter(p=>p.status==='ready_for_approval').length;
    const approvedProposalCount=proposals.filter(p=>p.status==='approved').length;
    const proposalHTML=proposals.length?`<details class="collapse collapse-arrow proposal-workspace" id="proposal-workspace">
      <summary class="collapse-title proposal-workspace-summary">
        <span class="proposal-summary-label"><strong id="proposal-heading">Supplier Directory records</strong><small>${proposals.length} quotation ${proposals.length===1?'record':'records'} prepared for one unified database</small></span>
        <span class="badge badge-warning">${readyProposalCount} awaiting approval</span><span class="badge badge-info">${approvedProposalCount} awaiting import</span>
      </summary>
      <div class="collapse-content"><div class="proposal-list">${[...new Set(proposals.map(p=>p.intake_id))].map(sourceId=>{const proposal=proposals.find(p=>p.intake_id===sourceId);return `<section class="proposal-source"><h3 title="${e(proposal.source_name||'')}">Quotation source <small>${e(proposal.source_name||'Original document')}</small></h3>${proposals.filter(p=>p.intake_id===sourceId).map(p=>{
        const fieldTone=status=>status==='high_confidence'?'badge-success':status==='uncertain'?'badge-warning':status==='missing'?'badge-error':status==='not_applicable'?'badge-ghost':status==='supplier_master'?'badge-info':'badge-neutral';
        const fieldLabel=f=>f.label||f.name.replaceAll('_',' ');
        const detailRows=p.schema.filter(f=>f.scope!=='system').map(f=>{
          const status=p.field_status?.[f.name]||((p.missing||[]).includes(f.name)?'missing':(p.values||{})[f.name]!=null?'high_confidence':'not_stated');
          const score=p.confidence?.[f.name];
          const statusText=status==='high_confidence'?'Green · high confidence':status==='uncertain'?'Yellow · confirm with supplier':status==='missing'?'Red · missing from quotation':status==='not_applicable'?'Not applicable':status==='supplier_master'?'Supplier directory record':'Not stated';
          const confidenceText=score==null?'—':`${Math.round(Number(score)*100)}%`;
          const raw=p.values?.[f.name];
          const value=status==='missing'?'Missing from quotation':status==='not_applicable'?'Not applicable':raw==null||raw===''?'Not stated':String(raw);
          const excerpt=p.evidence?.[f.name];
          const reason=p.explanations?.[f.name];
          return `<tr><td><strong>${e(fieldLabel(f))}</strong>${f.required?' <span class="badge badge-xs badge-warning">Required</span>':''}</td><td>${e(value)}${['high_confidence','uncertain'].includes(status)?` <span class="badge badge-sm ${fieldTone(status)}">${e(confidenceText)}</span>`:''}</td><td><span class="badge badge-sm ${fieldTone(status)}">${e(statusText)}</span>${reason?`<p class="meta">${e(reason)}</p>`:''}${excerpt?`<details><summary>Source evidence</summary><blockquote>${e(excerpt)}</blockquote></details>`:status==='missing'?'<span class="meta">Supplier clarification is required.</span>':''}</td></tr>`;
        }).join('');
        const attachedDrafts=drafts.filter(d=>d.destination_proposal_id===p.id&&d.status!=='cancelled'&&d.resolution_status!=='solved');
        return `<details class="proposal-item"><summary><span class="proposal-destination"><strong>${e(p.database_name||'Supplier Directory')}</strong><small>${Object.values(p.values||{}).filter(v=>v!==null&&v!==undefined&&v!=='').length} values · ${(p.uncertain||[]).length} uncertain · ${(p.missing||[]).length} missing</small></span><span class="badge badge-sm ${proposalTone(p.status)}">${e(proposalStatus(p.status))}</span><span class="proposal-expand">Review fields</span></summary><div class="proposal-content"><p class="meta">One quotation becomes a separate row in the unified supplier directory. Supplier-level values are labeled separately from quotation evidence.</p>${!p.schema_current && p.status!=='imported'?'<div class="alert alert-warning"><span>This extraction used an older database schema. Reanalyze it to check every current quotation field.</span></div>':''}<div class="row"><a class="btn btn-sm btn-outline" href="#/proposals/${e(p.id)}">Open extraction summary</a>${!p.schema_current && p.status!=='imported'?`<button class="btn btn-sm btn-warning" data-reanalyze="${e(p.id)}">Reanalyze with current fields</button>`:''}</div><div class="carousel"><table class="table table-sm"><thead><tr><th>Quotation field</th><th>Extracted value and confidence</th><th>Status, reason and evidence</th></tr></thead><tbody>${detailRows}</tbody></table></div>${p.issues?.length?p.issues.map(i=>`<p class="proposal-issues">${e(i)}</p>`).join(''):''}${attachedDrafts.length?`<section class="proposal-drafts"><h4>Supplier clarification drafts</h4>${attachedDrafts.map(d=>`<article class="workspace-gap row spread"><div><span class="badge badge-sm ${d.draft_type==='supplier_confirmation'?'badge-warning':'badge-error'}">${e(d.draft_type==='supplier_confirmation'?'Supplier confirmation':'Missing information')}</span><p>${e(d.subject)} · ${e(d.recipient)}</p></div><a class="btn btn-sm btn-outline" href="#/email-draft/${e(d.id)}">Review draft</a></article>`).join('')}<p class="meta">Drafts are saved locally. Sending requires your approval and explicit send action.</p></section>`:''}<div class="row">${p.status==='ready_for_approval'?`<button class="btn btn-sm btn-primary" data-proposal="${e(p.id)}" data-decision="approve">Approve record</button>`:''}${p.status==='approved'?`<button class="btn btn-sm btn-primary" data-proposal="${e(p.id)}" data-decision="import">Import approved record</button>`:''}${!['imported','rejected'].includes(p.status)?`<button class="btn btn-sm btn-ghost" data-proposal="${e(p.id)}" data-decision="reject">Reject quotation record</button>`:''}${p.status==='approved'?'<span class="meta">Approval is complete; import is still required.</span>':''}${p.status==='imported'?'<span class="meta">Imported into the single supplier directory.</span>':''}</div></div></details>`;
      }).join('')}</section>`}).join('')}</div></div>
    </details>`:'';
    const localPending=localDrafts.filter(d=>['draft','approved'].includes(d.status) && !drafts.some(t=>t.clarification_turn_id===d.id)).length;
    const draftCount=drafts.filter(d=>d.can_review&&['draft','approved'].includes(d.status)).length+localPending;
    const replyCount=messages.filter(m=>m.processing_status==='reply_needs_linking').length;
    const attentionRows=rows.filter(r=>r.can_approve||r.can_import||r.conflicts.length||r.missing.length||['Reading failed','Check email delivery','Needs review','Confirm document type'].includes(r.stage));
    const processingCount=rows.filter(r=>r.record_type==='intake'&&['Reading','Received'].includes(r.stage)).length;
    const reviewCount=rows.filter(r=>r.can_approve).length;
    const importedCount=rows.filter(r=>r.review_status==='imported').length;
    const attentionCount=attentionRows.length+draftCount+replyCount+proposals.filter(p=>['ready_for_approval','approved'].includes(p.status)).length;
    const saved = quoteFilters.get(archived);
    const query = new URLSearchParams(location.hash.split('?')[1] || '');
    let activeFilter = query.get('filter') === 'attention' ? 'attention' : saved?.active || 'all';
    let quickFilter = query.get('filter') === 'attention' ? 'attention' : saved?.quick || 'all';
    const lang=document.documentElement.lang;
    const copy=(en,az,ru)=>lang==='az'?az:lang==='ru'?ru:en;
    const paths={
      tray:'M12 2v13m-5-5 5 5 5-5M3 13v7h18v-7',
      file:'M14 2H5v20h14V7l-5-5v6h5',
      review:'M14 2H4v20h10M14 2v6h6l-6-6M17 16a4 4 0 1 1-8 0 4 4 0 0 1 8 0m-1 3 4 3',
      clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
      db:'M3 5a9 3 0 1 0 18 0 9 3 0 1 0-18 0v14a9 3 0 0 0 18 0V5M3 12a9 3 0 0 0 18 0',
      mail:'M2 4h20v16H2zM2 5l10 8L22 5',
      eye:'M2 12Q12-3 22 12 12 27 2 12M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
      search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6',
      tag:'M3 3h9l10 10-9 9L3 12ZM8 8h.1',
      sort:'M5 3v17m-3-3 3 3 3-3M10 5h12M10 10h9m-9 5h5',
      truck:'M2 5h12v12H2zM14 9h4l4 5v3h-8M8 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0m12 0a2 2 0 1 1-4 0 2 2 0 0 1 4 0'
    };
    const icon=k=>`<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[k]}"/></svg>`;
    const today=workDay(new Date());
    const fromDay=new Date(Date.parse(today)-6*86400000).toISOString().slice(0,10);
    const recent=rows.filter(r=>{const day=workDay(r.created_at);return day>=fromDay&&day<=today;});
    const metrics = [['Received',recent.length],['Ready for review',reviewCount],
      ['Awaiting reply',drafts.filter(d=>d.status==='sent'&&d.resolution_status==='awaiting_reply').length],
      ['Imported',importedCount]];
    const summary = archived ? '' : `<section class="workspace-metrics" aria-label="Quotation workload">${metrics.map(([label,value],i)=>`
      <div class="card card-border stat"><div class="stat-title">${icon(['tray','review','clock','db'][i])}<span>${label}</span>${i?'':`<small>${copy('Last 7 days','Son 7 gün','За 7 дней')}</small>`}</div><div class="stat-value">${value}</div></div>`).join('')}</section>`;
    const filterTab=(key,title,count,tone)=>`<button type="button" class="tab quote-filter-tab ${key==='all'?'tab-active':''}" role="tab" aria-selected="${key==='all'}" aria-controls="quote-table-panel" data-quote-filter="${key}"><span>${title}</span><span class="badge badge-sm ${key==='all'?'badge-primary':tone}">${count}</span></button>`;
    const actionItem=(key,title,count,description,filter,href,tone)=>count?`<button class="btn btn-sm attention-item ${tone}" data-quick-filter="${filter}" ${href?`data-action-href="${href}"`:''}><span class="attention-copy"><strong>${title}</strong><small>${description}</small></span><span class="badge badge-sm">${count}</span></button>`:'';
    frame(`${!archived?`<nav class="q-crumb"><a href="#/">Dashboard</a> / <span>${copy('Procurement','Satınalma','Закупки')}</span> / <b>Quotations</b></nav>
      <header class="quote-page-head"><div><div class="q-heading"><h1>Quotations</h1><span class="badge">${rows.length} ${copy(rows.length===1?'quote':'quotes','təklif','предл.')}</span></div><p>${e(document.getElementById('page-guide').textContent)}</p></div><div class="quote-page-actions"><a class="btn btn-outline" href="#/drafts" aria-label="Open clarification drafts">${icon("file")}<span>Drafts</span> <span class="badge badge-sm badge-ghost">${draftCount}</span></a><a class="btn btn-primary" href="#/inbox">${icon("mail")}<span>Open Mailbox</span> <span aria-hidden="true">→</span></a></div></header>
      ${summary}<section class="quote-filter-section" aria-label="Quotation status filters"><div class="tabs tabs-box quote-filter-tabs" role="tablist" aria-label="Filter quotations">${filterTab('all','All',rows.length,'badge-ghost')}${filterTab('attention','Needs Attention',attentionRows.length,'badge-warning')}${filterTab('processing','Processing',processingCount,'badge-info')}${filterTab('imported','Imported',importedCount,'badge-success')}</div></section>
      ${attentionCount?`<details class="collapse collapse-arrow action-summary"><summary class="collapse-title action-summary-title"><span><strong>Action required</strong><small>Only items that need your input</small></span><span class="badge badge-warning">${attentionCount}</span></summary><div class="collapse-content"><div class="attention-list">${actionItem('review','Ready for quotation review',reviewCount,'Check extracted details before approval','review',null,'primary')}${actionItem('gaps','Information or evidence to resolve',rows.filter(r=>r.conflicts.length||r.missing.length).length,'Some quotation details need attention','gaps',null,'warning')}${actionItem('proposals','Database records awaiting approval',readyProposalCount,'Review each matched destination','proposals',null,'info')}${actionItem('proposal-import','Approved records to import',approvedProposalCount,'Approval is complete; import is a separate step','proposals',null,'info')}${actionItem('drafts','Supplier replies or drafts',draftCount,'Review correspondence before sending','drafts','#/drafts','info')}${actionItem('replies','Replies to link',replyCount,'Match each supplier reply to its quotation','replies','#/inbox','warning')}</div></div></details>`:''}${proposalHTML}`:''}
      <section class="card card-border card-body quote-results"><div class="quote-list-head"><div><h3>${archived?'Archived quotations':copy('Received quotations','Alınan təkliflər','Полученные предложения')}</h3><p id="quote-result-count" role="status"></p><p>${archived?'Preserved sources, correspondence, and decisions.':'Search and filter your received freight offers.'}</p></div><div class="quote-controls"><input id="quote-search" class="input input-bordered input-sm" type="search" aria-label="Search quotations" placeholder="Search supplier, route or reference"><select id="stage-filter" class="select select-bordered select-sm" aria-label="Processing status"><option value="">All statuses</option>${[...new Set(rows.map(r=>r.stage))].map(s=>`<option value="${e(s)}">${e(s)}</option>`).join('')}</select><select id="quote-sort" class="select select-bordered select-sm" aria-label="Sort quotations"><option value="received">Newest received</option><option value="supplier">Supplier</option><option value="lane">Route</option></select></div></div>
      <div id="quote-table-panel" class="carousel quotation-table-wrap" role="region" aria-label="Quotation results" tabindex="0"><table class="table table-zebra quotation-table"><thead><tr><th scope="col">Supplier / reference</th><th scope="col">Freight route</th><th scope="col">Quotation price</th><th scope="col">Received</th><th scope="col">Completeness</th><th scope="col">Processing stage</th><th scope="col">Next action</th></tr></thead><tbody id="quote-rows"></tbody></table></div><div id="quote-mobile-list" class="quote-mobile-list" aria-label="Quotation cards"></div>
      <div id="quote-empty" class="alert alert-info" hidden><span>${rows.length?'No quotations match these filters.':archived?'No archived quotations.':'No quotations received yet.'}</span>
        ${rows.length?'<button type="button" class="btn btn-outline" id="clear-quote-filters" data-reviewer-allowed>Clear filters</button>':archived?'':'<a class="btn btn-outline" href="#/inbox">Open Mailbox</a>'}</div></section>
`);

    root().querySelectorAll('[data-proposal]').forEach(button=>button.onclick=()=>run(button,async()=>{
await request(`/api/destination-proposals/${encodeURIComponent(button.dataset.proposal)}/${button.dataset.decision}`,{});await list(archived);}));
    root().querySelectorAll('[data-reanalyze]').forEach(button=>button.onclick=()=>run(button,async()=>{
      const started=await request(`/api/destination-proposals/${encodeURIComponent(button.dataset.reanalyze)}/reanalyze`,{});
      let job=started.job;
      button.textContent='Reanalyzing…';
      while(job&&['queued','running'].includes(job.status)){
        await new Promise(resolve=>setTimeout(resolve,850));
        job=await request(`/api/jobs/${encodeURIComponent(job.id)}`);
        button.textContent=job.progress||'Reanalyzing…';
      }
      if(!job||job.status==='failed')throw Error(job?.error||'Reanalysis did not finish');
      const proposal=job.result?.proposals?.[0];
      if(!proposal?.id)throw Error('Analysis finished, but no supplier database matched this quotation.');
      location.hash=`#/proposals/${encodeURIComponent(proposal.id)}`;
    }));
    const searchField=document.getElementById('quote-search');
    const stageField=document.getElementById('stage-filter');
    const sortField=document.getElementById('quote-sort');
    const dayFilter=document.createElement("input");
    dayFilter.type="date";dayFilter.className="input";dayFilter.setAttribute("aria-label","Received date");
    dayFilter.value=saved?.day||"";
    const modeFilter=document.createElement("select");
    modeFilter.className="select";modeFilter.setAttribute("aria-label","Transport mode");
    const proposalMap=new Map(proposals.map(p=>[p.id,p.values||{}]));
    const mode=r=>proposalMap.get(r.proposal_id)?.Transport_Mode||r.mode||"";
    modeFilter.add(new Option("All modes",""));
    for(const value of new Set(rows.map(mode).filter(Boolean)))modeFilter.add(new Option(value,value));
    modeFilter.value=saved?.mode||"";
    const filters=document.createElement("div");filters.className="analytics-actions";
    filters.append(modeFilter,dayFilter);
    root().querySelector(".quote-list-head").after(filters);
    if(!archived){
      root().querySelector('.proposal-workspace-summary')?.insertAdjacentHTML('afterbegin',icon('db'));
      for(const [field,glyph] of [[searchField,'search'],[stageField,'tag'],[sortField,'sort'],[modeFilter,'truck']]){
        const wrap=document.createElement('div');wrap.className='q-field';
        field.before(wrap);wrap.innerHTML=icon(glyph);wrap.append(field);
      }
    }
    searchField.value=query.get('q') ?? saved?.search ?? '';
    stageField.value=saved?.stage || '';
    sortField.value=saved?.sort || 'received';
    const render=()=>{const search=searchField.value.toLowerCase(), stage=stageField.value;
      quoteFilters.set(archived,{search:searchField.value,stage,mode:modeFilter.value,day:dayFilter.value,sort:sortField.value,active:activeFilter,quick:quickFilter});

      const visible=rows.filter(r=>(!dayFilter.value||workDay(r.created_at)===dayFilter.value)&&(!modeFilter.value||mode(r)===modeFilter.value)&&(!stage||r.stage===stage)&&[r.supplier,r.origin,r.destination,r.quote_reference,r.currency,proposalMap.get(r.proposal_id)?.RFQ,proposalMap.get(r.proposal_id)?.Quotation_Reference,r.sender].join(' ').toLowerCase().includes(search)&&matchesQuickFilter(r,quickFilter));
      const sort=document.getElementById('quote-sort').value;visible.sort((a,b)=>sort==='received'?b.created_at.localeCompare(a.created_at):String(sort==='supplier'?a.supplier:a.origin+' '+a.destination).localeCompare(String(sort==='supplier'?b.supplier:b.origin+' '+b.destination)));
      const table=document.getElementById('quote-rows');table.innerHTML=visible.map(r=>quoteRow(r,archived)).join('');
      table.querySelectorAll('[data-open-quote]').forEach(row=>{row.addEventListener('click',event=>{if(event.target.closest('a,button'))return;location.hash=row.dataset.openQuote;});row.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();location.hash=row.dataset.openQuote;}});});
      document.getElementById('quote-mobile-list').innerHTML=visible.map(r=>quoteCard(r,archived)).join('');
      document.getElementById('quote-result-count').textContent=`${visible.length} of ${rows.length} quotations`;
      document.getElementById('quote-empty').hidden=!!visible.length;};
    function matchesQuickFilter(r,filter){if(filter==='all'||filter==='proposals'||filter==='drafts'||filter==='replies')return true;if(filter==='attention')return !!(r.can_approve||r.conflicts.length||r.missing.length||['Reading failed','Needs review','Confirm document type','Confirm supplier'].includes(r.stage));if(filter==='processing')return r.record_type==='intake'&&['Reading','Received'].includes(r.stage);if(filter==='imported')return r.review_status==='imported';if(filter==='review')return !!r.can_approve;if(filter==='gaps')return !!(r.conflicts.length||r.missing.length);return true;}
    function isParsing(r){return r.record_type==='intake'&&['Received','Reading'].includes(r.stage);}
    function pendingValue(r,label,fields=[]){if(r.record_type==='intake'&&r.proposal_id&&fields.some(name=>r.missing.includes(name)))return `<span class="badge badge-error badge-outline">Missing from quotation</span>`;if(r.record_type==='intake'&&r.stage==='Reading')return `<span class="badge badge-info badge-outline quote-parsing quote-pulse"><span class="loading loading-dots loading-xs" aria-hidden="true"></span><span>AI parsing in progress</span></span>`;if(r.record_type==='intake'&&r.stage==='Received')return `<span class="badge badge-info badge-outline quote-parsing">Queued for AI analysis</span>`;return `<span class="meta">${label}</span>`;}
    function prettyStage(r){if(r.stage==='Not selected')return [copy('Not selected','Seçilməyib','Не выбрано'),'badge-ghost'];if(r.stage==='Confirm supplier')return ['Confirm supplier','badge-warning'];if(r.stage==='Received')return ['Queued for AI analysis','badge-info badge-outline'];if(r.stage==='Reading')return ['AI parsing in progress','badge-info'];if(r.stage==='Reading failed')return ['Parsing needs attention','badge-error'];if(r.stage==='Ready for review')return ['Ready for review','badge-success'];if(r.stage==='Imported')return ['Imported','badge-success'];if(r.stage==='Approved')return ['Approved · awaiting import','badge-primary'];if(r.stage==='Missing information')return ['Required information missing','badge-error'];if(r.stage==='Resolve conflicts')return ['Supplier confirmation needed','badge-warning'];if(r.stage==='Needs review'||r.stage==='Confirm document type')return ['Needs review','badge-warning'];if(r.stage==='Analysis complete')return ['Analysis complete','badge-info'];if(r.stage==='Rejected')return ['Rejected','badge-ghost'];return [label(r.stage||'Status unavailable'),'badge-ghost'];}
    function money(r){return r.base_price==null?pendingValue(r,'Price not identified',['Quoted_Price']): `<span class="quote-money">${r.currency?`<span class="meta">${e(r.currency)}</span> `:''}<strong>${!archived&&/^\d+(\.\d{1,2})?$/.test(r.base_price)?e(String(r.base_price).split('.')[0].replace(/\B(?=(\d{3})+(?!\d))/g,','))+'.'+(String(r.base_price).split('.')[1]||'').padEnd(2,'0'):e(r.base_price)}</strong>${r.details?.pricing_unit?` <small>/ ${e(label(r.details.pricing_unit))}</small>`:''}</span>`;}
    function routeValue(r){return r.origin&&r.destination?`<span class="quote-route">${e(r.origin)} <span aria-hidden="true">→</span> ${e(r.destination)}</span>`:pendingValue(r,'Route not identified',['Origin_City','Origin_Country','Destination_City','Destination_Country']);}
    function reviewerAction(r,isArchived){return window.freightSession?.role==='reviewer'?'View details':isArchived?'Inspect':r.can_import?'Import':r.can_approve?'Review quotation':'View details';}
    function quoteRow(r,isArchived){
      const id=r.record_type==='intake'?null:r.id, sourceId=r.record_type==='intake'?r.id:null;
      const openTarget=r.proposal_id?`#/proposals/${e(r.proposal_id)}`:id?`#/quotations/${e(id)}`:null;
      const supplier=r.supplier||'Supplier not identified yet', ref=[proposalMap.get(r.proposal_id)?.Quotation_Reference||r.quote_reference,proposalMap.get(r.proposal_id)?.RFQ, r.sender].filter(Boolean).join(' · ')||'Quotation document';
      const [stage,tone]=prettyStage(r), reading=r.record_type==='intake'&&r.stage==='Reading';
      const complete=r.required===null?'<span class="meta">Completeness available after analysis</span>':`<div class="quote-complete"><progress class="progress progress-primary" max="${Math.max(1,r.required)}" value="${r.filled}" aria-label="Required quotation details identified"></progress><span class="quote-completeness">${r.filled} of ${r.required} details identified</span></div>`;
      const next=r.proposal_id?`<div class="quote-next-action"><a class="btn btn-sm btn-outline" href="#/proposals/${e(r.proposal_id)}">${isArchived?'':icon('eye')}<span>View extraction summary</span></a>${reading?'<span class="meta">AI is reading</span>':''}</div>`:sourceId?`<div class="quote-next-action"><span class="meta">${reading?'Analysis runs automatically':r.stage==='Received'?'Waiting for AI analysis':e(stage)}</span><a class="link link-primary" href="#/documents/${e(sourceId)}" aria-label="View parsed source for ${e(supplier)}">View parsed source</a></div>`:link(r.id,reviewerAction(r,isArchived));
      const received=e(mailTime(r.created_at));
      return `<tr ${openTarget?`tabindex="0" role="link" aria-label="Open extraction summary for ${e(supplier)}" data-open-quote="${openTarget}" class="quotation-row"`:''}><td>${isArchived?'':`<span class="q-avatar" aria-hidden="true">${e(supplier.slice(0,1).toUpperCase())}</span>`}<strong>${e(supplier)}</strong><div class="meta quote-ref" title="${e(r.quote_reference||'')}">${e(ref)}</div></td><td>${routeValue(r)}</td><td>${money(r)}</td><td>${received}</td><td>${complete}</td><td><span class="badge badge-sm ${tone} ${reading?'quote-pulse':''}">${reading?'<span class="loading loading-dots loading-xs" aria-hidden="true"></span>':''}${e(stage)}</span>${isArchived?`<div class="meta">${e(r.disposition_reason||r.review_notes||'')}</div>`:''}</td><td>${next}</td></tr>`;
    }
    function quoteCard(r,isArchived){
      const [stage,tone]=prettyStage(r),reading=r.record_type==='intake'&&r.stage==='Reading';
      const sourceId=r.record_type==='intake'?r.id:null;
      const action=r.proposal_id?`<a class="btn btn-sm btn-outline" href="#/proposals/${e(r.proposal_id)}">View extraction summary</a>`:sourceId?`<a class="link link-primary" href="#/documents/${e(sourceId)}">View parsed source</a>`:link(r.id,reviewerAction(r,isArchived));
      return `<article class="card quote-mobile-item"><div class="card-body"><div class="quote-mobile-heading"><div><strong>${e(r.supplier||'Supplier not identified yet')}</strong><div class="meta">${e(r.record_type==='intake'?'Quotation document':r.quote_reference||'Reference not available')}</div></div><span class="badge badge-sm ${tone} ${reading?'quote-pulse':''}">${reading?'<span class="loading loading-dots loading-xs" aria-hidden="true"></span>':''}${e(stage)}</span></div><p>${routeValue(r)}</p><div class="quote-mobile-meta"><span>${money(r)}</span><span>${r.created_at?e(new Date(r.created_at).toLocaleDateString()):'—'}</span></div><div class="quote-mobile-footer">${completeMobile(r)}${action}</div></div></article>`;
    }
    function completeMobile(r){return r.required===null?'<span class="meta">Completeness after analysis</span>':`<span class="meta">${r.filled} / ${r.required} details identified</span>`;}
    modeFilter.onchange=dayFilter.onchange=render;
    document.getElementById('quote-search').oninput=render; document.getElementById('stage-filter').onchange=render;document.getElementById('quote-sort').onchange=render;
    const filterTabs=[...root().querySelectorAll('[data-quote-filter]')];
    const tabTone={all:'badge-ghost',attention:'badge-warning',processing:'badge-info',imported:'badge-success'};
    const syncFilterTabs=filter=>filterTabs.forEach(tab=>{const selected=tab.dataset.quoteFilter===filter;tab.setAttribute('aria-selected',String(selected));tab.tabIndex=selected?0:-1;tab.classList.toggle('tab-active',selected);const badge=tab.querySelector('.badge');if(badge){badge.classList.remove('badge-primary','badge-warning','badge-info','badge-success','badge-ghost');badge.classList.add(selected?'badge-primary':tabTone[tab.dataset.quoteFilter]||'badge-ghost');}});
    const selectFilter=(filter,scroll=true)=>{activeFilter=filter;quickFilter=filter;syncFilterTabs(filter);render();if(scroll)document.querySelector('.quote-list-head')?.scrollIntoView({behavior:'smooth',block:'start'});};
    filterTabs.forEach(tab=>tab.addEventListener('click',()=>selectFilter(tab.dataset.quoteFilter,false)));
    root().querySelector('[role="tablist"]')?.addEventListener('keydown',event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const current=filterTabs.indexOf(document.activeElement);const index=event.key==='Home'?0:event.key==='End'?filterTabs.length-1:(current+(event.key==='ArrowRight'?1:-1)+filterTabs.length)%filterTabs.length;filterTabs[index].focus();selectFilter(filterTabs[index].dataset.quoteFilter,false);});
    root().querySelectorAll('[data-quick-filter]').forEach(button=>button.onclick=()=>{if(button.dataset.actionHref){location.hash=button.dataset.actionHref;return;}if(button.dataset.quickFilter==='proposals'){const box=document.getElementById('proposal-workspace');if(box){box.open=true;box.scrollIntoView({behavior:'smooth',block:'center'});}document.querySelector('.proposal-item:not([open])')?.setAttribute('open','');return;}const filter=button.dataset.quickFilter;activeFilter=['review','gaps'].includes(filter)?'attention':filter;quickFilter=filter;syncFilterTabs(activeFilter);render();document.querySelector('.quote-list-head')?.scrollIntoView({behavior:'smooth',block:'start'});});
    document.getElementById('clear-quote-filters')?.addEventListener('click',()=>{
      dayFilter.value=modeFilter.value=searchField.value='';
      stageField.value='';
      sortField.value='received';
      selectFilter('all',false);
      searchField.focus();
    });
    syncFilterTabs(activeFilter);
    render();
    if (saved?.scroll) window.scrollTo(0,saved.scroll);
    root().querySelector('.quote-results').addEventListener('click',event=>{
      if (event.target.closest('a,[data-open-quote]')) quoteFilters.get(archived).scroll=window.scrollY;
    },true);
  }
  async function proposal(id) {
    const [p, drafts] = await Promise.all([
      request(`/api/destination-proposals/${encodeURIComponent(id)}`),
      request('/api/supplier-email-drafts'),
    ]);
    const match=p.supplier_match;
    const values=p.values||{},missing=p.missing||[],uncertain=p.uncertain||[];
    const statusLabel=match?.status==='conflict' && p.status==='needs_information'?'Confirm supplier':({ready_for_approval:'Ready for your approval',approved:'Approved · awaiting import',imported:'Imported successfully',rejected:'Rejected',needs_information:'Information needed',failed:'Analysis failed'}[p.status]||label(p.status||'Status unavailable'));
    const statusTone=p.status==='imported'?'badge-success':p.status==='approved'?'badge-info':p.status==='ready_for_approval'?'badge-warning':p.status==='needs_information'?'badge-error':p.status==='failed'?'badge-error':'badge-ghost';
    const tone=(status,hasValue)=>status==='supplier_master'&&!hasValue?'badge-neutral':({high_confidence:'badge-success',uncertain:'badge-warning',missing:'badge-error',not_applicable:'badge-ghost',supplier_master:'badge-info',system_metadata:'badge-ghost'}[status]||'badge-neutral');
    const statusText=(status,hasValue)=>status==='supplier_master'?(hasValue?'Supplier directory · context only':'Supplier directory · not stated'):({high_confidence:'Green · found with evidence',uncertain:'Yellow · needs confirmation',missing:'Red · required information not stated',not_applicable:'Not applicable',system_metadata:'System generated',not_stated:'Not stated · optional'}[status]||'Not stated · optional');
    const evidenceByField = new Map();
    const fields=(p.schema||[]).filter(f=>f.scope!=='system').map(f=>{
      const name=f.name,raw=values[name],status=p.field_status?.[name]|| (missing.includes(name)?'missing':uncertain.includes(name)?'uncertain':raw!=null&&raw!==''?'high_confidence':'not_stated');
      const value=status==='missing'?'Not stated in quotation':status==='not_applicable'?'Not applicable':raw==null||raw===''?'Not stated':String(raw);
      const score=p.confidence?.[name],evidence=p.evidence?.[name],reason=p.explanations?.[name];
      const latestEvidence=p.evidence_history?.[name]?.at(-1);
      const evidenceLabel=latestEvidence?.source_type==='supplier_reply'&&latestEvidence.snippet===evidence
        ? 'Evidence from supplier reply' : 'Evidence from source';
      const hasValue=raw!=null&&raw!=='';
      if(evidence) evidenceByField.set(name,{evidence, label:f.label||name.replaceAll('_',' '), evidenceLabel});
      return `<tr><th scope="row"><strong>${e(f.label||name.replaceAll('_',' '))}</strong>${f.required?' <span class="badge badge-xs badge-error">Required</span>':''}</th><td>${e(value)}${score!=null&&['high_confidence','uncertain'].includes(status)?` <span class="badge badge-sm badge-outline">${Math.round(Number(score)*100)}% confidence</span>`:''}</td><td><span class="badge badge-sm ${tone(status,hasValue)}">${e(statusText(status,hasValue))}</span>${reason?`<p class="meta">${e(reason)}</p>`:''}${evidence?`<button class="btn btn-ghost btn-sm evidence-link" type="button" data-evidence-field="${e(name)}" data-reviewer-allowed aria-controls="proposal-evidence" aria-pressed="false">${evidenceLabel}</button>`:status==='missing'?'<p class="meta">A supplier clarification draft should be available below.</p>':''}</td></tr>`;
    }).join('');
    const attached=drafts.filter(d=>d.destination_proposal_id===p.id&&d.status!=='cancelled'&&d.resolution_status!=='solved');
    const fieldLabels=new Map((p.schema||[]).map(field=>[field.name,field.label||field.name.replaceAll('_',' ')]));
    const replies=(p.reply_history||[]).map(reply=>{
      const updated=(reply.updated_fields||[]).map(name=>fieldLabels.get(name)||name.replaceAll('_',' '));
      return `<details class=""><summary>${updated.length?`Updated ${e(updated.join(', '))}`:'Reply analyzed · no fields updated'}</summary><blockquote class="source-evidence">${e(reply.text||'')}</blockquote></details>`;
    }).join('');
    const title=values.Supplier_Name||values.Quotation_Reference||p.source_name||'Quotation extraction';
    const route=[values.Origin_City,values.Origin_Country].filter(Boolean).join(', ')+' → '+[values.Destination_City,values.Destination_Country].filter(Boolean).join(', ');
    const reanalyze=async button=>run(button,async()=>{
      const started=await request(`/api/destination-proposals/${encodeURIComponent(p.id)}/reanalyze`,{});let job=started.job;
      button.textContent='Reanalyzing…';
      while(job&&['queued','running'].includes(job.status)){await new Promise(resolve=>setTimeout(resolve,850));job=await request(`/api/jobs/${encodeURIComponent(job.id)}`);button.textContent=job.progress||'Reanalyzing…';}
      if(!job||job.status==='failed')throw Error(job?.error||'Reanalysis did not finish');
      const latest=job.result?.proposals?.[0];if(!latest?.id)throw Error('Analysis finished, but no supplier database matched this quotation.');
      location.hash=`#/proposals/${encodeURIComponent(latest.id)}`;
    });
    const source=p.source||{};
    const email=source.message_id && !window.freightSession.public_demo_mode ? await request('/api/gmail/messages/'+encodeURIComponent(source.message_id)).catch(()=>null) : null;
    const required=p.schema.filter(f=>f.required&&f.scope!=='system');
    const confirmed=f=>p.field_status?.[f.name]==='high_confidence' && !!p.evidence?.[f.name];
    const facts=p.schema.filter(f=>f.scope!=='system' && (f.required||values[f.name]!=null||missing.includes(f.name)||uncertain.includes(f.name)));
    const priority=['Supplier_Name','Quotation_Reference','Payment_Terms','Quotation_Valid_Until'];
    facts.sort((a,b)=>(priority.includes(a.name)?priority.indexOf(a.name):4)-(priority.includes(b.name)?priority.indexOf(b.name):4));
    const {icon}=Operations;
    const fact=f=>{
      const key=f.name, value=values[key], state=p.field_status?.[key];
      const absent=missing.includes(key)||state==='missing';
      const [tone,label]=absent?['bad','Missing']:uncertain.includes(key)||state==='uncertain'?['warn','Needs review']:
        confirmed(f)?['good','Verified']:state==='not_applicable'?['muted','Not applicable']:state==='supplier_master'?['info','Directory']:['muted','Unverified'];
      const display=e(value??'[Not stated]');
      return `<div class="vr-fact"><dt>${e(fieldLabels.get(key))}</dt>
         <dd>${evidenceByField.has(key)?`<button class="vr-value" type="button" data-reviewer-allowed data-evidence-field="${e(key)}" aria-pressed="false" aria-controls="proposal-evidence">${display}</button>`:display}</dd>
         <dd><span class="vr-tag ${tone}">${label}</span>
         ${key==='Supplier_Name'&&p.status==='needs_information'&&(absent||match?.status==='conflict')?`<button class="btn btn-outline" id="vr-confirm">Confirm supplier</button>`:''}</dd></div>`;
    };
    const costs=f=>/charge|fee|surcharge|total/i.test(f.name);
    const groups=[['Route',/origin|destination|port|mode/i],['Cargo',/cargo|weight|equipment|volume|quantity/i],['Price',/price|currency|basis/i],['Charges',/charge|surcharge|fee/i],['Terms',/payment|delivery|valid|transit/i]];
    const text=email?.body_text||source.text||'';
    const firstGap=[...missing,...uncertain][0];
    const supplierDraft=attached.find(d=>d.draft_type===(missing.includes('Supplier_Name')?'missing_information':'supplier_confirmation'));
    const reference=values.Quotation_Reference||p.source_name;
    heading(route.trim()==='→'?title:route, [title,reference].filter(Boolean).join(' · '));
    const verified=required.filter(confirmed).length;
    const percent=required.length?Math.round(100*verified/required.length):0;
    const issueGroups=reviewIssues(p.issues||[]);
    const download=`/api/documents/${encodeURIComponent(p.intake_id)}/source`;
    const decision=(top=false)=>{
      if(['imported','rejected','superseded'].includes(p.status))return `<span class="vr-tag muted">${e(statusLabel)}</span>`;
      const ready=p.schema_current&&['ready_for_approval','approved'].includes(p.status);
      const importing=p.status==='approved';
      return `<button type="button" class="btn vr-reject" data-proposal="${e(p.id)}" data-decision="reject">${top?'Reject record':'Reject quotation record'}</button>
        <button type="button" class="btn btn-primary" data-proposal="${e(p.id)}" data-decision="${importing?'import':'approve'}" ${ready?'':'disabled'}>${icon('check')}${importing?'Import approved record':'Approve &amp; Import'}</button>`;
    };
    const original=source.text||text;
    frame(`<div class="vr verification">
      <nav><a href="#/quotations">Quotations</a> / Received / ${e(reference)}</nav>
      <header><div><div class="vr-tags"><h1>${e(reference)}</h1><span class="vr-tag ${['failed','needs_information'].includes(p.status)?'bad':p.status==='imported'?'good':'info'}">${icon('info')}${e(statusLabel)}</span></div><p>${e(p.source_name)}</p></div>
      <div class="vr-actions">
        ${source.message_id?`<a class="btn btn-outline" href="#/gmail/${encodeURIComponent(source.message_id)}">${icon('mail')}Open thread</a>`:''}
        <a class="btn btn-outline" href="${download}" download>${icon('download')}Download source</a>
        ${decision(true)}</div></header>
      ${p.schema_current && p.status==='failed'?'<button class="btn btn-outline btn-sm" id="reanalyze-proposal">Reanalyze quotation</button>':''}
      ${!p.schema_current && p.status!=='imported'?'<div class="alert alert-warning">Updated extraction available<button class="btn" id="reanalyze-proposal">Reanalyze with current fields</button></div>':''}
      <div class="vr-columns">
        <div class="vr-stack">
          <section class="card"><h2>AI extraction health</h2>
            <div class="vr-gauge"><div class="vr-ring" style="--percent:${percent}%" role="progressbar" aria-valuenow="${percent}" aria-valuemin="0" aria-valuemax="100" aria-label="Verified fields">${percent}%</div>
            <strong>${verified} / ${required.length} fields verified</strong><p>Required fields with evidence</p></div>
            ${groups.map(([name,pattern])=>{
              const list=facts.filter(f=>pattern.test(f.name)&&p.field_status?.[f.name]!=='not_applicable');
              const n=list.filter(confirmed).length;
              return list.length?`<div class="vr-bar"><strong>${name}</strong><b>${n}/${list.length}</b><progress aria-label="${name}" class="progress progress-primary" value="${n}" max="${list.length}"></progress><small>${Math.round(n*100/list.length)}%</small></div>`:'';
            }).join('')}
          </section>
          <section class="card"><h2>Validation issues (${p.issues?.length||0})</h2>
            ${firstGap?`<div class="vr-tag warn">${icon('info')}Confirm ${e(fieldLabels.get(firstGap)||firstGap)} with the supplier.</div>`:''}
            ${issueGroups.map(g=>`<details class="vr-summary" open><summary>${g.items.length} ${e(g.title)}</summary><p>${e(g.items.join(', '))}</p></details>`).join('')}
            ${!firstGap&&!issueGroups.length?'<p>No open issues.</p>':''}
          </section>
       ${match?.status==='conflict' && p.status==='needs_information'?`<section class="card card-border card-body">
         <h2 class="card-title">Confirm supplier</h2>
         <p>The quotation names <strong>${e(values.Supplier_Name)}</strong>. Check the sender and source before linking it. Clarifications are paused.</p>
         <form id="resolve-supplier" class="grid gap-3">
          <select class="select w-full" name="supplier_id" aria-label="Supplier" required>
           <option value="">Choose a supplier</option>
           ${match.candidates.map(c=>`<option value="${e(c.id)}">${e(c.name)} · ${e(c.id)}</option>`).join('')}
           <option value="__new__">Create a separate supplier</option>
          </select>
          <label class="label"><input class="checkbox checkbox-sm" name="remember" type="checkbox">Remember this name as an alias</label>
          <button class="btn btn-primary">Confirm supplier</button>
         </form></section>`:match?.id?`<section class="card card-border card-body">
          <h2 class="card-title">${match.status==='created'?'New supplier added':'Supplier matched'}</h2>
          <a class="link link-primary" href="#/suppliers/${encodeURIComponent(match.id)}">${e(match.name)} · ${e(match.id)}</a>
          <p>${match.sender_matched?'Sender matches the directory contact.':source.message_id?'Sender is not a confirmed contact.':'Uploaded file · sender not verified.'}</p>
         </section>`:''}
       ${!attached.some(d=>['draft','approved','send_failed','sent'].includes(d.status))?(p.clarification_preview||[]).map(body=>`<details class="collapse collapse-arrow card-border"><summary class="collapse-title">Clarification draft · copy text</summary><div class="collapse-content"><textarea class="textarea w-full" rows="9" readonly aria-label="Clarification draft">${e(body)}</textarea></div></details>`).join(''):''}

        </div>
        <section class="card vr-sheet"><h2>Quotation details</h2><p>Review and verify extracted fields against source evidence.</p>
          <dl>${facts.filter(f=>!costs(f)).map(fact).join('')}</dl>
          <details open><summary>Cost breakdown</summary><dl>${facts.filter(costs).map(fact).join('')||'No breakdown stated'}</dl></details>
          <details><summary>Extraction and validation</summary><div class="vr-scroll"><table class="table"><tbody>${fields}</tbody></table></div></details>
        </section>
        <div class="vr-stack">
          <aside class="card" id="proposal-evidence" tabindex="-1">
            <h2>Source evidence</h2><strong>${icon('doc')} ${e(p.source_name)}</strong>
            <h3></h3><p id="proposal-evidence-origin"></p>
            <blockquote id="proposal-evidence-text" aria-live="polite">${e(FreightLocale.text('Select a linked value to inspect its source.'))}</blockquote>
            ${source.message_id?`<article class="vr-original"><strong>Original email</strong>
            <p>${e(source.sender)} ${email?.recipients?.length?'→ '+e(email.recipients.join(', ')):''} · ${e(mailTime(source.received))}</p>
            <p>${e(source.subject)}</p><div>${e(email?.body_text||'')}</div>
            ${(email?.attachments||[]).map(a=>`<a download href="/api/gmail/messages/${encodeURIComponent(email.id)}/attachments/${encodeURIComponent(a.id)}">${icon('download')}${e(a.filename)} (${(a.size_bytes/1024).toFixed(1)} KB)</a>`).join('')}</article>`:'<p>Manual upload · Unverified</p>'}
            <details id="vr-text"><summary>Original document text</summary><div id="original-content">${e(original)}</div></details>
          </aside>
          <section class="card" id="vr-drafts" tabindex="-1"><h2>Supplier communication</h2>
            <p>Drafts are saved locally. Review and approve before sending.</p><a class="vr-link" href="#/drafts">View all drafts (${attached.length})</a>
            ${attached.length?attached.map(d=>`<article class="vr-mail"><div><span class="badge badge-sm ${d.draft_type==='supplier_confirmation'?'badge-warning':'badge-error'}">${e(d.draft_type==='supplier_confirmation'?'Supplier confirmation':'Missing information')}</span><p><strong>${e(d.subject)}</strong></p><p class="meta">${emailDraftStatusMarkup(d,e)} · ${e(d.recipient)}</p></div><a class="btn btn-sm btn-outline" href="#/email-draft/${e(d.id)}">${d.status==='sent'?'View message':'Review draft'}</a></article>`).join(''):match?.status==='conflict'?'<p>Confirm the supplier to continue.</p>':p.clarification_preview?.length?'<p>Copy the clarification text from the summary above.</p>':p.clarification_preview?.length===0 && (missing.length||uncertain.length)?'<p>Review the remaining fields internally.</p>':missing.length||uncertain.length?'<div class="alert alert-warning"><span>No email draft is attached yet. Check that Gmail is connected and the source email has a valid sender address, then reopen or reanalyze this proposal.</span></div>':'<div class="alert alert-success"><span>No supplier follow-up is needed for the fields currently marked required.</span></div>'}
          </section>
          <section class="card"><h2>Record decision</h2>
            <p>${p.status==='imported'?'Included in comparison.':p.status==='rejected'?'Record rejected.':firstGap?'Resolve the outstanding fields before approval.':'Approve first, then confirm import to include this quotation in comparison.'}</p>
            <div class="vr-actions">${decision()}</div>
          </section>
          <details class="card"><summary>History</summary>${replies||'<p>No supplier replies yet.</p>'}
      ${p.previous_versions?.length?`<details class="panel"><summary>Earlier analysis versions (${p.previous_versions.length})</summary><ul class="list-disc">${p.previous_versions.map(v=>`<li>${e(v.created_at||'Earlier version')} · ${e(v.database_name||'Supplier database')} · ${e(v.status)}${v.schema_current?' · current schema':''}</li>`).join('')}</ul><p class="meta">Earlier versions are retained as history.</p></details>`:''}
          </details>
        </div>
      </div></div>`);
    const confirmSupplier=root().querySelector('#vr-confirm');
    if(confirmSupplier)confirmSupplier.onclick=()=>{
      const target=root().querySelector('#resolve-supplier select')||root().querySelector('#vr-drafts');
      if(target.id==='vr-drafts'&&supplierDraft){
        location.hash='#/email-draft/'+encodeURIComponent(supplierDraft.id);
        return;
      }
      target.scrollIntoView({block:'center'});target.focus();
    };
    root().querySelector('#resolve-supplier')?.addEventListener('submit',event=>{
      event.preventDefault();
      const data=new FormData(event.currentTarget);
      run(event.submitter,async()=>{
        await request(`/api/destination-proposals/${encodeURIComponent(id)}/supplier`,{supplier_id:data.get('supplier_id'),remember:data.has('remember')});
        await proposal(id);
      });
    });
    const evidencePanel=root().querySelector('#proposal-evidence');
    let evidenceTrigger;
    root().querySelectorAll('[data-evidence-field]').forEach(button=>{
      button.onclick=()=>{
        const entry=evidenceByField.get(button.dataset.evidenceField);
        if(!entry)return;
        evidenceTrigger?.setAttribute('aria-pressed','false');
        evidenceTrigger=button;
        button.setAttribute('aria-pressed','true');
        evidencePanel.querySelector('h3').textContent=entry.label;
        evidencePanel.querySelector('#proposal-evidence-origin').textContent=entry.evidenceLabel;
        evidencePanel.querySelector('blockquote').textContent=entry.evidence;
        const text=original;
        const at=text.indexOf(entry.evidence);
        document.getElementById("vr-text").open=at>=0;
        document.getElementById("original-content").innerHTML=at<0?e(text):e(text.slice(0,at))+"<mark>"+e(entry.evidence)+"</mark>"+e(text.slice(at+entry.evidence.length));
        evidencePanel.focus();
        evidencePanel.querySelector('mark')?.scrollIntoView({block:'nearest'});
      };
    });
    evidencePanel.onkeydown=event=>{
      if(event.key==='Escape'&&evidenceTrigger) evidenceTrigger.focus();
    };
    root().querySelector('#reanalyze-proposal')?.addEventListener('click',event=>reanalyze(event.currentTarget));
    root().querySelectorAll('[data-proposal]').forEach(button=>button.onclick=()=>run(button,async()=>{
      const action=button.dataset.decision;
      if(!await confirmDialog({title:action==='reject'?'Reject quotation record':action==='approve'?'Approve quotation':'Import approved quotation',
        body:`<p>${e(reference)} · ${action==='approve'?'Import requires a separate confirmation.':action==='reject'?'The source and history will be preserved.':'Include this quotation in comparison?'}</p>`,
        confirmLabel:action==='reject'?'Reject':action==='approve'?'Approve record':'Import record',danger:action==='reject'}))return;
      await request(`/api/destination-proposals/${encodeURIComponent(button.dataset.proposal)}/${button.dataset.decision}`,{});await proposal(id);}));
  }
  function archiveDecision(){return new Promise(resolve=>{const dialog=document.createElement('dialog');dialog.className='modal archive-dialog';dialog.innerHTML='<form method="dialog" class="supplier-form"><h2>Reject or archive quotation</h2><p>The original quotation, correspondence and history are preserved.</p><label>Decision<select name="disposition"><option value="rejected">Reject quotation</option><option value="invalid">Mark invalid or unusable</option><option value="archived">Archive closed quotation</option></select></label><label>Reason<select name="reason_code"><option value="price">Price</option><option value="terms">Unusable terms</option><option value="withdrawn">Supplier withdrew offer</option><option value="expired">Expired</option><option value="duplicate">Duplicate</option><option value="closed">Shipment closed</option><option value="other">Other</option></select></label><label>Explanation<textarea name="reason" rows="3" required autofocus></textarea></label><div class="row"><button type="button" class="btn neutral" id="cancel-archive">Cancel</button><button class="btn" type="submit">Preserve in archive</button></div></form>';document.body.append(dialog);dialog.querySelector('#cancel-archive').onclick=()=>dialog.close();dialog.querySelector('form').onsubmit=event=>{event.preventDefault();const data=Object.fromEntries(new FormData(event.target));dialog.close();resolve(data);};dialog.onclose=()=>{dialog.remove();resolve(null);};dialog.showModal();});}
  async function detail(id) {
    const data=await request(`/api/workspace/quotes/${encodeURIComponent(id)}`),q=data.quotation;
    heading(data.supplier || 'Quotation review',`${q.origin && q.destination?`${q.origin} → ${q.destination}`:'Route not extracted yet'} · ${q.quote_reference || 'Reference not available'}`);
    const archived=!!q.disposition||q.review_status==='rejected';
    const sourceHTML=s=>{let text=e(s.text);const snippets=data.fields.flatMap(f=>f.evidence).filter(v=>v.source_filename===s.filename&&v.validation_status==='accepted').map(v=>v.snippet).sort((a,b)=>b.length-a.length);for(const snippet of [...new Set(snippets)]){const escaped=e(snippet);if(escaped)text=text.replace(escaped,'<mark>'+escaped+'</mark>');}return text;};
    const fieldLabel=name=>({carrier_name:'Supplier',quote_reference:'Quotation reference',origin:'Origin',destination:'Destination',base_price:'Quoted price',currency:'Currency',pricing_unit:'Price basis',valid_until:'Valid until',total_known_cost:'Known total',transit_time_days_min:'Minimum transit time',transit_time_days_max:'Maximum transit time',delivery_scope:'Delivery scope',payment_terms:'Payment terms',included_services:'Included services',excluded_services:'Excluded services',insurance:'Insurance',customs:'Customs',transport_mode:'Transport mode'}[name]||label(name));
    const groupFields=(names)=>data.fields.filter(f=>names.includes(f.field));
    const fieldTable=fields=>`<div class="table-scroll"><table class="workspace-table quotation-fields"><thead><tr><th>Detail</th><th>Extracted value and confidence</th><th>Status and source evidence</th></tr></thead><tbody>${fields.map(f=>{
      const scores=f.evidence.map(v=>v.confidence).filter(v=>typeof v==='number');
      const score=scores.length?Math.min(...scores):null;
      const unresolved=f.evidence.some(v=>v.validation_status==='needs_review')||score!==null&&score<.70;
      const missing=f.value==null&&f.required;
      const notStated=f.value==null&&!f.required&&!f.not_applicable;
      const notApplicable=!!f.not_applicable;
      const tone=missing?'badge-error':unresolved?'badge-warning':score!==null?'badge-success':notApplicable?'badge-ghost':'badge-neutral';
      const status=missing?'Red · missing from quotation':unresolved?'Yellow · needs confirmation':score!==null?'Green · high confidence':notApplicable?'Not applicable':notStated?'Not stated':f.status;
      const confidence=score===null?'':` <span class="badge badge-sm ${tone}">${Math.round(score*100)}%</span>`;
      const displayValue=missing?'Missing from quotation':notApplicable?'Not applicable':notStated?'Not stated':e(f.value);
      return `<tr id="quote-field-${e(f.field)}" data-quote-field="${e(f.field)}" class="${missing?'field-not-found':''}"><td><strong>${e(fieldLabel(f.field))}</strong></td><td>${displayValue}${!missing&&!notStated&&!notApplicable?confidence:''}</td><td><span class="badge badge-sm ${tone}">${e(status)}</span>${missing?'<p class="meta">Supplier clarification is required.</p>':''}${f.evidence.length?`<details><summary>${f.evidence.length} source ${f.evidence.length===1?'excerpt':'excerpts'}</summary>${f.evidence.map(v=>`<blockquote>${e(v.snippet)}<footer>${e(v.source_filename)} ${e(v.page_or_sheet||'')}</footer>${v.explanation?`<small>${e(v.explanation)}</small>`:''}</blockquote>${v.validation_status==='needs_review'&&!archived?`<button class="btn neutral" data-resolve="${e(v.id)}" data-use="false">Keep existing value</button><button class="btn" data-resolve="${e(v.id)}" data-use="true">Use this value</button>`:''}`).join('')}</details>`:'<span class="meta">No supporting source excerpt</span>'}</td></tr>`;
    }).join('')}</tbody></table></div>`;
    const fieldGroups=[['Supplier information',['carrier_name','quote_reference']],['Freight route',['origin','destination']],['Pricing and payment terms',['base_price','currency','pricing_unit','total_known_cost','valid_until','payment_terms']],['Transport details',['transit_time_days_min','transit_time_days_max','delivery_scope','transport_mode','included_services','excluded_services','insurance','customs']]];
    const groupedNames=fieldGroups.flatMap(([,names])=>names); const otherFields=data.fields.filter(f=>!groupedNames.includes(f.field));
    const statusText=data.stage || q.disposition || ({extracted:'Awaiting review',approved:'Approved · awaiting import',imported:'Imported',rejected:'Rejected'}[q.review_status]||'Needs review');
    frame(`<div class="workspace-toolbar detail-toolbar"><a href="#/${archived?'archived':'quotations'}">← All quotations</a><span class="supplier-status">${e(statusText)}</span><span class="meta">Version ${q.version}</span>${!archived&&data.can_clarify?'<button class="supplier-btn supplier-btn-primary" id="clarify">Prepare clarification draft</button>':''}</div>
      ${data.shipment?.status==='needs_review'&&!archived?`<section class="note warn"><strong>Confirm the proposed shipment route</strong><p>${e(data.shipment.origin)} → ${e(data.shipment.destination)}</p><button class="btn" id="confirm-shipment">Confirm route</button><button class="btn neutral" id="correct-shipment">Correct route</button></section>`:''}<div class="workspace-tabs" role="tablist">${['Summary','Missing information','Correspondence','Source documents','History'].map((t,i)=>`<button role="tab" id="quote-tab-${i}" aria-controls="quote-panel-${i}" tabindex="${i?-1:0}" aria-selected="${!i}" data-tab="${i}">${t}</button>`).join('')}</div>
      <section data-section="0" class="panel quotation-summary"><div class="quotation-summary-head"><div><p class="quote-kicker">QUOTATION OVERVIEW</p><h2>Extracted details</h2><p>Values below come from the received quotation. Missing information stays clearly marked.</p></div><span class="supplier-status ${data.can_approve?'ok':'pending'}">${data.can_approve?'Ready for review':'Review in progress'}</span></div>${fieldGroups.map(([title,names])=>{const fields=groupFields(names);const groupId=title==='Pricing and payment terms'?'commercial-terms':title==='Transport details'?'transport-details':title==='Freight route'?'freight-route':'supplier-information';return fields.length?`<details id="quote-group-${groupId}" class="quote-detail-group" ${title==='Freight route'?'open':''}><summary><strong>${title}</strong><span>${fields.filter(f=>f.value!=null).length} of ${fields.length} identified</span></summary>${fieldTable(fields)}</details>`:''}).join('')}${otherFields.length?`<details id="quote-group-other" class="quote-detail-group"><summary><strong>Other extracted information</strong><span>${otherFields.length} fields</span></summary>${fieldTable(otherFields)}</details>`:''}<details class="quote-detail-group ai-analysis"><summary><strong>AI analysis and source evidence</strong><span>${data.conflicts.length?`${data.conflicts.length} items need review`:'Evidence checked'}</span></summary><div class="ai-analysis-body"><p>The quotation has been checked against its original source. Unverified or missing values are not treated as confirmed facts.</p>${data.conflicts.length?`<div class="note warn"><strong>Evidence needs review</strong><p>${e(data.conflicts.map(fieldLabel).join(', '))}</p></div>`:'<span class="supplier-status ok">No unresolved evidence conflicts</span>'}${data.destination?`<p>Matched Supplier Directory: <strong>${e(data.destination.database_name||'Destination selected')}</strong>. Supplier directory values stay separate from quotation evidence.</p>`:''}</div></details>${!archived&&q.review_status!=='imported'?`<details class="quote-detail-group destination-tools"><summary><strong>Supplier Directory match</strong><span>${data.destination?e(data.destination.database_name||'Matched'): 'Automatic match pending'}</span></summary><div class="destination-content">${data.destination?`<p>This proposal is linked to the canonical Supplier Directory. Existing supplier details provide context only; they do not count as quotation evidence.</p><dl>${Object.entries(data.destination.database_matches||{}).map(([k,v])=>`<dt>${e(fieldLabel(k))}</dt><dd>${e(v)} · existing supplier value</dd>`).join('')||'<p>No existing supplier profile fields matched.</p>'}</dl><form id="destination-form" class="supplier-form"><h3>Proposed supplier and quotation row</h3>${[...new Set([...Object.keys(data.destination.proposed_row||{}),...(data.destination.missing_fields||[]).map(f=>f.field)])].map(key=>`<label>${e(fieldLabel(key))}<input data-destination-field="${e(key)}" value="${e(data.destination.proposed_row?.[key]||'')}"></label>`).join('')}<button class="btn neutral">Save corrections</button></form>`:'<p>This quotation is matched automatically against the one canonical Supplier Directory. The proposal will appear here when matching completes.</p>'}<a href="#/supplier">Open Supplier Directory and Gmail connections</a></div></details>`:''}</section>
      <section data-section="1" class="panel" hidden><h2>Missing information</h2>${(data.blocking_reasons||[]).map(reason=>`<p class="note warn">${e(reason)}</p>`).join('')}<ul>${data.missing.map(f=>`<li id="missing-field-${e(f)}" tabindex="-1">${e(fieldLabel(f))} — not identified in the quotation ${!archived?`<button class="btn neutral" data-waive-field="${e(f)}">Waive with reason</button>`:''}</li>`).join('') || '<li>No required fields missing.</li>'}</ul><h3>Validation and conflicts</h3>${data.gaps.filter(g=>g.status==='open').map(g=>`<div class="workspace-gap"><p>${e(g.description)}</p>${!archived?`<button class="btn neutral" data-waive="${e(g.id)}">Waive with reason</button>`:''}</div>`).join('') || '<p>No open validation gaps.</p>'}</section>
      <section data-section="2" class="panel" hidden><h2>Correspondence</h2>${!archived?'<button class="btn neutral" id="record-manual-send">Record external sending confirmation</button>':''}<p>${e(data.subject || 'Original quotation')} · ${e(data.sender || 'Sender not available')}</p>${data.correspondence.map(t=>`<article class="workspace-gap">${(data.local_drafts||[]).find(d=>d.id===t.id)?`<details><summary>Saved clarification email</summary><pre class="source-text">${e(data.local_drafts.find(d=>d.id===t.id).body)}</pre></details>`:''}<ol>${t.questions.map(q=>`<li>${e(q.text)}</li>`).join('')}</ol>${t.reply?`<blockquote>${e(t.reply)}</blockquote>`:!archived?`<label>Supplier response<textarea data-answer="${e(t.id)}" rows="4" placeholder="Paste the supplier’s response, including short or numbered answers"></textarea></label><button class="btn" data-submit-answer="${e(t.id)}">Interpret response</button>`:''}</article>`).join('') || '<p>No clarification questions yet.</p>'}</section>
      <section data-section="3" class="panel" hidden><h2>Original documents</h2><p class="meta">Review the source text and evidence when you need more context.</p>${data.sources.map(s=>`<details><summary>${e(s.filename)} · ${e(s.kind)}</summary>${s.location?`<p class="meta">${e(s.location)}</p>`:''}${s.error?`<p class="note bad">Could not parse this source: ${e(s.error)}. Re-upload a readable copy or archive the unusable quotation.</p>`:''}<pre class="source-text">${sourceHTML(s)}</pre></details>`).join('')}</section>
      <section data-section="4" class="panel" hidden><h2>Processing and review history</h2>${data.history.length?`<ul class="timeline timeline-vertical quote-history">${data.history.map(a=>`<li><hr><div class="timeline-start quote-history-date">${e(new Date(a.created_at).toLocaleString())}</div><div class="timeline-middle"><span class="status status-primary"></span></div><div class="timeline-end"><details><summary>${e(label(a.action))}</summary><pre class="source-text">${e(a.details_json)}</pre></details></div><hr></li>`).join('')}</ul>`:'<p>No decisions recorded yet.</p>'}<details class="quote-detail-group"><summary><strong>Preserved quotation versions</strong><span>${data.versions.length} versions</span></summary>${data.versions.map(v=>`<details><summary>Version ${v.version}</summary><pre class="source-text">${e(v.snapshot_json)}</pre></details>`).join('')||'<p>No previous versions.</p>'}</details></section>
      ${!archived?`<footer class="workspace-footer"><div><strong>Review and import are separate</strong><p>Resolve missing information and conflicts before approval.</p></div><button id="approve-quote" class="btn" ${!data.can_approve||q.review_status!=='extracted'?'disabled':''}>Approve quotation</button><button id="import-quote" class="btn" title="Approve the quotation first" ${q.review_status!=='approved'?'disabled':''}>Import quotation</button><button id="archive-quote" class="btn neutral">Reject or archive</button></footer>`:`<div class="note">${e(q.disposition_reason || 'Archived')}</div>`}`);
    root().querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{root().querySelectorAll('[data-tab]').forEach(t=>{t.setAttribute('aria-selected',String(t===b));t.tabIndex=t===b?0:-1;});root().querySelectorAll('[data-section]').forEach(s=>s.hidden=s.dataset.section!==b.dataset.tab);});
    root().querySelectorAll('[data-section]').forEach(section=>{section.id='quote-panel-'+section.dataset.section;section.setAttribute('role','tabpanel');section.setAttribute('aria-labelledby','quote-tab-'+section.dataset.section);});
    root().querySelector('[role="tablist"]').onkeydown=event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const tabs=[...root().querySelectorAll('[data-tab]')];const current=tabs.indexOf(document.activeElement);const index=event.key==='Home'?0:event.key==='End'?tabs.length-1:(current+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;tabs[index].focus();tabs[index].click();};
    const deepLink=new URLSearchParams(location.hash.split('?')[1]||'').get('highlight');
    if(deepLink)requestAnimationFrame(()=>{
      if(deepLink==='missing'){
        root().querySelector('[data-tab="1"]')?.click();
        const items=[...root().querySelectorAll('[id^="missing-field-"]')];
        items.forEach(item=>item.classList.add('assistant-highlight'));
        (items[0]||root().querySelector('[data-section="1"]'))?.scrollIntoView({behavior:'smooth',block:'center'});
        items[0]?.focus({preventScroll:true});
        return;
      }
      root().querySelector('[data-tab="0"]')?.click();
      const row=document.getElementById(`quote-field-${deepLink}`);
      if(!row)return;
      const group=row.closest('details');if(group)group.open=true;
      row.classList.add('assistant-highlight');row.tabIndex=-1;
      row.scrollIntoView({behavior:'smooth',block:'center'});row.focus({preventScroll:true});
    });
    const op=(name,body={})=>request(`/api/workspace/quotes/${id}/${name}`,body);
    document.getElementById('destination-form')?.addEventListener('submit',event=>{event.preventDefault();run(event.submitter,async()=>{const proposed_row=Object.fromEntries([...event.target.querySelectorAll('[data-destination-field]')].map(input=>[input.dataset.destinationField,input.value]));const response=await fetch(`/api/supplier-actions/${data.destination.id}/proposal`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({proposed_row,notes:'Corrected in the quotation review workspace'})});const result=await response.json();if(!response.ok)throw Error(result.error);await detail(id);notice('Destination proposal updated; review approval is required again.');});});
    document.getElementById('confirm-shipment')?.addEventListener('click',event=>run(event.target,async()=>{await request('/api/action',{action:'shipment.approve',id:data.shipment.id,expected_updated_at:data.shipment.updated_at});await detail(id);}));
    document.getElementById('correct-shipment')?.addEventListener('click',event=>run(event.target,async()=>{const origin=prompt('Correct origin',data.shipment.origin);if(!origin)return;const destination=prompt('Correct destination',data.shipment.destination);if(!destination)return;await request('/api/action',{action:'shipment.edit',id:data.shipment.id,fields:{origin,destination}});await detail(id);}));
    document.getElementById('approve-quote')?.addEventListener('click',event=>run(event.target,async()=>{await op('approve');await detail(id);}));
    document.getElementById('import-quote')?.addEventListener('click',event=>run(event.target,async()=>{await op('import');await detail(id);}));
    document.getElementById('archive-quote')?.addEventListener('click',event=>run(event.target,async()=>{const decision=await archiveDecision();if(!decision)return;await op('archive',decision);location.hash='#/archived';}));
    document.getElementById('clarify')?.addEventListener('click',event=>run(event.target,async()=>{const turn=await op('questions');sessionStorage.setItem('quotation-turn-'+id,turn.id);location.hash='#/draft/'+id;}));
    root().querySelectorAll('[data-waive-field]').forEach(b=>b.onclick=()=>run(b,async()=>{const reason=prompt('Why can this required field be waived?');if(!reason)return;await op('waive-field',{field:b.dataset.waiveField,reason});await detail(id);}));
    root().querySelectorAll('[data-waive]').forEach(b=>b.onclick=()=>run(b,async()=>{const reason=prompt('Why can this gap be waived?');if(!reason)return;await request('/api/action',{action:'gap.waive',id:b.dataset.waive,reason});await detail(id);}));
    root().querySelectorAll('[data-resolve]').forEach(b=>b.onclick=()=>run(b,async()=>{const reason=prompt('Explain this conflict decision');if(!reason)return;await op('resolve',{evidence_id:b.dataset.resolve,use_candidate:b.dataset.use==='true',reason});await detail(id);}));
    document.getElementById('record-manual-send')?.addEventListener('click',event=>run(event.target,async()=>{await op('confirmation');await detail(id);root().querySelector('[data-tab="2"]').click();}));
    root().querySelectorAll('[data-submit-answer]').forEach(b=>b.onclick=()=>run(b,async()=>{const text=root().querySelector(`[data-answer="${b.dataset.submitAnswer}"]`).value;const result=await op('answer',{turn_id:b.dataset.submitAnswer,text});await detail(id);notice(result.message);}));
  }
  async function dashboard(){
    const publicDemo=!!window.freightSession?.public_demo_mode;
    const gmailRequest=publicDemo?Promise.resolve({accounts:[],error:null,running:false}):request('/api/gmail/status');
    const messageRequest=request('/api/gmail/inbox');
    const [rows,activity,gmail,messages,proposals]=await Promise.all([request('/api/workspace/quotes?include_intake=true'),request('/api/notifications'),gmailRequest,messageRequest,request('/api/destination-proposals')]);
    heading('Overview','A clear view of quotation work, supplier decisions and mailbox activity.');
    const completed=rows.filter(r=>r.review_status==='imported').length;
    const activeMail=messages.filter(m=>!['not_a_quotation','ignored'].includes(m.processing_status));
    const replyLinking=activeMail.filter(m=>m.processing_status==='reply_needs_linking').length;
    const needsImport=proposals.filter(p=>p.status==='approved').length;
    const tasks=[...rows.filter(r=>r.can_approve||r.missing.length||r.conflicts.length).map(r=>({title:r.supplier||'Quotation review',body: r.can_approve?'Quotation is ready for your review':r.conflicts.length?'Source evidence needs review':'Some quotation details were not found',href:r.proposal_id?`#/proposals/${e(r.proposal_id)}`:r.record_type==='intake'?'#/inbox':`#/quotations/${e(r.id)}`,label:r.proposal_id?'Review extraction summary':r.can_approve?'Review quotation':'Resolve details'})),...(replyLinking?[{title:`${replyLinking} supplier ${replyLinking===1?'reply':'replies'}`,body:'Choose the quotation each reply belongs to.',href:'#/inbox',label:'Link replies'}]:[]),...(needsImport?[{title:`${needsImport} approved database ${needsImport===1?'record':'records'}`,body:'Review approval is complete; import remains a separate action.',href:'#/quotations',label:'Open proposals'}]:[])];
    const today = new Date();
    const drafts=await request('/api/supplier-email-drafts');
    const open=drafts.filter(d=>d.can_review&&['draft','approved','send_failed'].includes(d.status));
    const queue=[...open.map(d=>({title:d.name||d.recipient,body:d.subject,href:'#/email-draft/'+encodeURIComponent(d.id),label:window.freightSession.can_review_email?'Review email':'View draft'})),...tasks];
    const symbols=[
      'M3 13h5l2 3h4l2-3h5M3 13l4-9h10l4 9v7H3z',
      'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0v12q0 3 8 3M20 6v6M4 12q2 3 9 2m1 4 2 2 5-5',
      'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
      'M12 2l8 3v7q0 6-8 10-8-4-8-10V5zM12 8v5m0 3v.1',
      'M4 5h16v16H4zM4 10h16M8 3v4M16 3v4',
      'M4 12l5 5L20 6'
    ];
    const symbol=i=>`<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${symbols[i]}"/></svg>`;
    const metrics=[['Received',rows.length],['Imported',completed],['Awaiting reply',drafts.filter(d=>d.resolution_status==='awaiting_reply').length],['Needs attention',queue.length]];
    heading('Overview','Company overview · Quotations and supplier decisions');
    frame(`<header class="dashboard-welcome"><div class="analytics-actions"><span class="badge badge-secondary">${'Company'}</span>
       <label class="period-choice">${symbol(4)}<select id="volume-period" class="select w-auto" aria-label="Activity period"><option value="3">Last 3 days</option><option value="7" selected>Last week</option><option value="30">Last month</option><option value="range">Date range</option></select></label>
       <div class="analytics-actions" id="range-fields" hidden><input class="input" type="date" aria-label="From date"><input class="input" type="date" aria-label="To date"></div></div>
       <a class="btn btn-primary" href="#/inbox">Open Mailbox →</a></header>
      <div class="overview-layout">
        <section class="card card-border card-body">
          <div class="analytics-between"><h2 class="card-title">Quotation readiness</h2><a class="link link-primary" href="#/comparison"><span>Open Comparison</span> ↗</a></div>
          <div id="volume-chart"></div>
        </section>
        <section class="card card-border card-body">
          <div class="analytics-between"><h2 class="card-title">${'Needs attention'}</h2><span class="badge badge-secondary">${queue.length}</span></div>
          ${queue.length?`<ul class="list">${queue.slice(0,5).map(t=>`<li class="py-3"><strong>${e(t.title)}</strong><p class="meta">${e(t.body)}</p><a class="link link-primary" href="${e(t.href)}">${e(t.label)}</a></li>`).join('')}</ul>`:`<div class="overview-empty"><span>${symbol(5)}</span><p>No pending actions.</p></div>`}
          <a class="btn btn-outline" href="#/quotations?filter=attention">View quotations needing attention</a>
        </section>
      </div>
      <section class="metric-grid">${metrics.map(([name,value],i)=>`<div class="card card-border stat"><div class="stat-title"><span>${name}</span><i>${symbol(i)}</i></div><div class="stat-value">${value}</div></div>`).join('')}</section>
      <section class="ops" id="activity-deadlines"></section>`);
    Operations.activityPanel(document.getElementById("activity-deadlines"),{proposals,gmail,activity},workDay,mailTime);
    const period=document.getElementById("volume-period");
    const range=root().querySelector('#range-fields');
    const [from,to]=range.querySelectorAll('input');
    from.value=workDay(today.getTime()-6*86400000);
    to.value=from.max=to.max=workDay(today);
    period.onchange=from.onchange=to.onchange=()=>{
      range.hidden=period.value!=='range';
      const end=range.hidden?Date.parse(workDay(today)):Date.parse(to.value);
      const n=range.hidden?Number(period.value):1+(end-Date.parse(from.value))/86400000;
      if(!Number.isFinite(n)||n<1||n>366||to.value>to.max){
        document.getElementById('volume-chart').textContent='Choose a valid period of up to one year ending today or earlier.';
        return;
      }
      const dates=Array.from({length:n},(_,i)=>new Date(end-(n-i-1)*86400000).toISOString().slice(0,10));
      const included=rows.filter(r=>dates.includes(workDay(r.created_at)));
      const counts=dates.map(day=>included.filter(r=>workDay(r.created_at)===day).length);
      const done=included.filter(r=>r.review_status==="imported").length;
      const imported={az:"idxal edildi",ru:"импортировано",en:"imported"}[document.documentElement.lang]||"imported";
      document.getElementById("volume-chart").innerHTML=`<p><strong class="stat-value">${done}</strong> / ${included.length} ${imported}</p>
        <progress aria-label="Imported" class="progress progress-primary" max="${included.length||1}" value="${done}"></progress>
        <h3><span>Received</span> · ${dates[0]} – ${dates.at(-1)}</h3>
        <div class="day-scroll"><div class="day-bars">
        ${counts.map((v,i)=>`<div title="${dates[i]} · ${v}" class="day-column"><strong>${v}</strong><i style="height:${v?Math.max(5,90*v/Math.max(...counts)):2}px"></i><span>${dates[i].slice(-2)}</span></div>`).join('')}</div></div>
        <details><summary>Daily totals</summary><table class="table">${dates.map((day,i)=>`<tr><th>${day}</th><td>${counts[i]}</td></tr>`).join('')}</table></details>`;
    };
    period.onchange();
  }
  return {list, detail, proposal, dashboard, resetQuoteFilters, e, request, frame, heading, run, notice};
})();
