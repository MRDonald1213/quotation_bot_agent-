window.IntakePages=(()=>{
 const {e,request,frame,heading}=WorkspacePages;
 const state={messages:[],status:null,quotes:[]};
 const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
 async function pollJob(id,onProgress){let job;do{await wait(850);job=await request(`/api/jobs/${encodeURIComponent(id)}`);onProgress?.(job);}while(['queued','running'].includes(job.status));if(job.status==='failed')throw Error(job.error||'The task could not be completed.');return job;}
 async function list(){
  const publicDemo=!!window.freightSession?.public_demo_mode;
  const companyPilot=!!window.freightSession?.company_pilot;
  const companyGmail=companyPilot && !!window.freightSession.company_gmail_enabled;
  heading('Supplier mail',companyPilot&&!companyGmail?'Upload quotation documents. Live Gmail is disabled in the company pilot.':publicDemo?'Synthetic sample email and reply records. Live Gmail is disabled in this public preview.':'Review incoming quotation email and replies. Opening this workspace does not synchronize Gmail.');
  frame(`<section class="grid gap-4 min-w-0" id="mail-center"></section><details class="collapse collapse-arrow bg-base-100"><summary class="collapse-title">Sync, upload and review incoming messages</summary><div class="collapse-content"><header class="mailbox-header"><div><p class="quote-kicker">EMAIL OPERATIONS</p><h2>Mailbox</h2><p>Open the mailbox, synchronize new email when you choose, and review document processing.</p></div><button class="btn btn-outline mailbox-sync" id="sync-inbox"><span aria-hidden="true">↻</span> Sync inbox</button></header>
    <section class="mailbox-overview workspace-metrics" id="mailbox-overview" aria-live="polite"><div class="skeleton"></div></section>
    <section class="mailbox-live panel"><div class="mailbox-live-head"><div><h2>Reading queue</h2><p id="mailbox-live" aria-live="polite">Checking processing status…</p></div><span id="mailbox-queue-status" class="supplier-status info"></span></div><div id="mailbox-status"></div></section>
    <section class="mailbox-import panel"><div class="mailbox-messages-head"><div><h2>Import quotation documents</h2><p>Choose a supported file. Imported documents are classified and analyzed in the background.</p></div></div><form id="mailbox-import-form" class="mailbox-import-form"><label class="mailbox-file-label">Quotation files<input id="mailbox-files" type="file" multiple accept=".jpg,.jpeg,.png,.webp,.heic,.tif,.tiff,.pdf,.doc,.docx,.xls,.xlsx,.csv,.txt,.eml,.odt,.rtf,.pages"></label><button class="btn btn-outline" type="submit">Import documents</button></form><div id="mailbox-import-results" aria-live="polite"></div></section>
    <section class="mailbox-messages panel"><div class="mailbox-messages-head"><div><h2>Quotation emails and supplier replies</h2><p>Quotation offers are analyzed automatically after synchronization. Unlinked replies can be connected to a quotation here.</p></div><a class="btn btn-outline" href="#/notifications">Open notifications</a></div><div class="mailbox-review-layout"><div id="mailbox-message-list"></div><aside class="card card-border card-body" id="mailbox-message-preview" aria-live="polite"><h3 class="card-title">Message overview</h3><p>Choose an email to see its sender, attachments and linked quotation.</p></aside></div></section></div></details>`);
  if(companyPilot&&!companyGmail){
    document.getElementById("sync-inbox").hidden=true;
    const intro=document.querySelector(".mailbox-header p:last-child");
    if(intro)intro.textContent="Choose files below to import quotations for analysis.";
  }
  if(publicDemo){const kicker=document.querySelector('.mailbox-header .quote-kicker');if(kicker)kicker.textContent='SYNTHETIC DEMO MAILBOX';const intro=document.querySelector('.mailbox-header p:last-child');if(intro)intro.textContent='These fictional messages show quotation intake and reply linking. No live Gmail account is connected.';}
  const renderMail=SupplierMail.mount();
  let selectedMessage;
  const render=()=>{
   const messages=state.messages,status=state.status;if(!document.getElementById('mailbox-live'))return;
   if(companyGmail) document.getElementById("sync-inbox").hidden=!status.accounts?.some(account=>account.status==="connected");
   const active=messages.filter(m=>!['not_a_quotation','ignored'].includes(m.processing_status));
   const quoteEmails=active.filter(m=>m.classification==='NEW_QUOTATION');
   const attachmentCount=quoteEmails.reduce((sum,m)=>sum+(m.attachment_count||0),0);
   const replies=active.filter(m=>m.processing_status==='reply_needs_linking');
   const live=document.getElementById('mailbox-live');live.textContent=status.queue.reading_message_id?'AI is reading a quotation now.':status.queue.queued?`${status.queue.queued} message(s) waiting for analysis.`:'No messages waiting for analysis.';
   const q=document.getElementById('mailbox-queue-status');q.className=`supplier-status ${status.queue.error?'bad':status.queue.reading_message_id||status.queue.queued?'info':'ok'}`;q.textContent=status.queue.error?'Needs attention':status.queue.reading_message_id?'AI reading':status.queue.queued?'Queued':'Queue clear';
   document.getElementById('mailbox-overview').innerHTML=`<div class="card card-border stat mailbox-metric"><span class="stat-title">Active messages</span><strong>${active.length}</strong><small>Received, queued or under review</small></div><div class="card card-border stat mailbox-metric"><span class="stat-title">Quotation attachments</span><strong>${attachmentCount}</strong><small>Across ${quoteEmails.length} quotation emails</small></div><div class="card card-border stat mailbox-metric"><span class="stat-title">Replies to link</span><strong>${replies.length}</strong><small>Need a quotation association</small></div><div class="card card-border stat mailbox-metric"><span class="stat-title">Last synchronization</span><strong class="mailbox-sync-time">${status.last_successful_sync_at?e(new Date(status.last_successful_sync_at).toLocaleString()):'Not synchronized yet'}</strong><small>${status.running?'Synchronization in progress':status.automatic_status==='running'?'Automatic synchronization is on':'Manual synchronization available'}</small></div>`;
   document.getElementById('mailbox-status').innerHTML=status.error?`<div class="alert alert-warning">${e(status.error)}${companyPilot?' <a class="link" href="#/supplier">Open connections</a>':""}</div>`:status.queue.error?`<div class="alert alert-warning">${e(status.queue.error)}</div>`:status.queue.reading_message_id?'<div class="mailbox-progress"><span class="loading loading-dots loading-sm" aria-hidden="true"></span><span>Reading and classifying the current message…</span></div>':status.queue.queued?`<progress class="progress progress-primary" max="${status.queue.queued}" value="0" aria-label="Messages waiting for analysis"></progress>`:'<p class="meta">Quotation documents are processed in the background after they are synchronized.</p>';
   const replyAction = message => {
    const options = message.reply_link_options || [];
    if (publicDemo) return '<span class="meta">Manual linking in the live workspace</span>';
    if (!options.length) return '<span class="meta">No current quotation from this mailbox is available to link.</span>';
    const labels = options.map(target => {
      const type = target.proposal_id ? 'proposal_id' : 'quotation_id';
      const id = target.proposal_id || target.quotation_id;
      return `<option value="${e(type+':'+id)}">${e(target.supplier||'Supplier unknown')} · ${e(target.quote_reference||'No quote reference')}${target.route?` · ${e(target.route)}`:''}</option>`;
    }).join('');
    return `<div class="mailbox-link-reply"><select aria-label="Choose quotation for this reply" data-reply-quotation="${e(message.id)}"><option value="">Choose quotation to link</option>${labels}</select><button class="btn btn-sm btn-primary" data-link-reply="${e(message.id)}">Link and analyze reply</button></div>`;
   };
   document.getElementById('mailbox-message-list').innerHTML=active.map(m=>{const proposal=state.quotes.find(q=>q.proposal_id&&q.intake_item_id===m.intake_id);const statusLabel=proposal?({"Ready for review":"Record ready for approval","Approved":"Approved · awaiting import","Imported":"Imported successfully","Missing information":"Required quotation information missing","Resolve conflicts":"Supplier confirmation needed","Reading failed":"Analysis failed"}[proposal.stage]||proposal.stage):({queued:'Waiting for analysis',analyzing:'AI is reading',reply_needs_linking:'Reply needs linking',needs_review:'Needs your review',ready_for_approval:'Record ready for approval',needs_information:'Required quotation information missing',processed:'Analysis complete',received:'Received',extraction_failed:'Analysis failed'}[m.processing_status]||String(m.processing_status).replaceAll('_',' '));const action=proposal?`<a class="btn btn-sm btn-primary" href="#/proposals/${e(proposal.proposal_id)}">View extraction summary</a>`:m.quotation_id?`<a class="btn btn-sm btn-outline" href="#/quotations/${e(m.quotation_id)}">Review quotation</a>`:m.processing_status==='reply_needs_linking'?replyAction(m):m.intake_id?`<button class="btn btn-sm btn-outline" data-analyze-mail="${e(m.id)}">Analyze again</button>`:'<span class="meta">Analysis is automatic</span>';const statusTone=proposal?(proposal.stage==='Imported'?'ok':proposal.stage==='Missing information'?'bad':proposal.stage==='Resolve conflicts'?'warn':'info'):m.processing_status==='reply_needs_linking'?'warn':m.processing_status==='extraction_failed'?'bad':m.processing_status==='ready_for_approval'?'ok':'info';return `<article class="mailbox-message card card-border"><div class="mailbox-message-main"><button type="button" class="btn btn-ghost mailbox-preview-trigger" data-preview-message="${e(m.id)}" data-reviewer-allowed aria-pressed="false">${e(m.subject||m.name||'Incoming email')}</button><small>${e(m.sender||'Sender unavailable')} · ${e(m.sent_at?new Date(m.sent_at).toLocaleDateString():'Received date unavailable')}</small>${m.attachment_names?.length?`<span class="mailbox-attachments">${m.attachment_names.map(n=>`<span class="badge badge-sm badge-outline" title="${e(n)}">${e(n)}</span>`).join('')}</span>`:''}<span class="meta">${e(m.diagnostic||'')}</span></div><div class="mailbox-message-actions"><span class="supplier-status ${statusTone}">${e(statusLabel)}</span>${action}</div></article>`;}).join('')||'<div class="alert alert-info">No quotation emails or supplier replies have been synchronized yet.</div>';

   const writePreview=()=>{
    const message=active.find(item=>item.id===selectedMessage);
    if(!message)return;
    const proposal=state.quotes.find(q=>q.proposal_id&&q.intake_item_id===message.intake_id);
    const href=proposal?`#/proposals/${e(proposal.proposal_id)}`:message.quotation_id?`#/quotations/${e(message.quotation_id)}`:'';
    document.getElementById('mailbox-message-preview').innerHTML=`<h3 class="card-title">${e(message.subject||message.name||'Incoming email')}</h3>
      <p>${e(message.sender||'Sender unavailable')}</p>
      <p class="meta">${e(message.sent_at?new Date(message.sent_at).toLocaleString():'Received date unavailable')}</p>
      <div class="divider">Attachments</div>
      ${message.attachment_names?.length?`<ul class="list">${message.attachment_names.map(name=>`<li>${e(name)}</li>`).join('')}</ul>`:'<p>No attachments recorded.</p>'}
      ${message.diagnostic?`<p>${e(message.diagnostic)}</p>`:''}
      ${href?`<div class="card-actions"><a class="btn btn-outline" href="${href}">Open linked quotation</a></div>`:''}`;
    for(const button of document.querySelectorAll('[data-preview-message]')){
      button.setAttribute('aria-pressed',String(button.dataset.previewMessage===selectedMessage));
    }
   };
   writePreview();
   for(const button of document.querySelectorAll('[data-preview-message]')){
    button.onclick=()=>{
      selectedMessage=button.dataset.previewMessage;
      writePreview();
      if(window.innerWidth<1024)document.getElementById('mailbox-message-preview').scrollIntoView({block:'nearest'});
    };
   }
   document.querySelectorAll('[data-link-reply]').forEach(button=>button.onclick=async()=>{const id=button.dataset.linkReply;const quotation= document.querySelector(`[data-reply-quotation="${CSS.escape(id)}"]`)?.value;if(!quotation){const select=document.querySelector(`[data-reply-quotation="${CSS.escape(id)}"]`);select?.focus();return;}button.disabled=true;button.textContent='Linking reply…';try{const [type,targetId]=quotation.split(':');const res=await request(`/api/gmail/messages/${encodeURIComponent(id)}/process-reply`,{[type]:targetId});if(res.job?.id)await pollJob(res.job.id,j=>{button.textContent=j.progress||'Analyzing reply…';});await refresh();}catch(error){button.disabled=false;button.textContent='Link and analyze reply';WorkspacePages.notice(error.message);}});
   document.querySelectorAll('[data-analyze-mail]').forEach(button=>button.onclick=async()=>{button.disabled=true;try{const res=await request(`/api/gmail/messages/${encodeURIComponent(button.dataset.analyzeMail)}/analyze`,{});if(res.job?.id)await pollJob(res.job.id,j=>button.textContent=j.progress||'Analyzing…');await refresh();}catch(error){button.disabled=false;WorkspacePages.notice(error.message);}});
  };
  const refresh=async()=>{
    const statusRequest=publicDemo ? Promise.resolve({
      queue:{reading_message_id:null,queued:0,error:null},last_successful_sync_at:null,
      running:false,automatic_status:'synthetic demo mailbox',error:null
    }) : request('/api/gmail/status');
    const [messages,status,drafts,quotes]=await Promise.all([
      request('/api/gmail/inbox'),statusRequest,request('/api/supplier-email-drafts'),
      request('/api/workspace/quotes?include_intake=true')
    ]);
    Object.assign(state,{messages,status,quotes,drafts});
    renderMail(state);
    render();
    if(!publicDemo && (!companyPilot || companyGmail)) await updateMailRevision(status.queue);
  };
  await refresh();
  if(!state.messages.length||state.messages.some(m=>m.processing_status==='reply_needs_linking'))document.querySelector('.mailbox-header').closest('details').open=true;
  if(!publicDemo) api.pollPage(refresh, 3000);
  if(publicDemo){const importer=document.querySelector('.mailbox-import');if(importer)importer.hidden=true;const syncNote=document.querySelector('.mailbox-metric:last-child small');if(syncNote)syncNote.textContent='Live Gmail sync is disabled';}
  document.getElementById('sync-inbox').onclick=async event=>{const button=event.currentTarget;button.disabled=true;button.innerHTML='<span class="loading loading-spinner loading-xs" aria-hidden="true"></span> Syncing inbox…';try{const started=await request('/api/gmail/sync',{limit:25});if(started.job?.id)await pollJob(started.job.id,j=>{button.innerHTML=`<span class="loading loading-spinner loading-xs" aria-hidden="true"></span> ${e(j.progress||'Syncing inbox…')}`;});await refresh();}catch(error){WorkspacePages.notice(error.message);}finally{button.disabled=false;button.innerHTML='<span aria-hidden="true">↻</span> Sync inbox';}};
  document.getElementById('mailbox-import-form').onsubmit=async event=>{event.preventDefault();const files=[...document.getElementById('mailbox-files').files];if(!files.length)return;const button=event.submitter;button.disabled=true;button.textContent='Importing…';const payload=new FormData();files.forEach(file=>payload.append('files',file));payload.append('on_duplicate','skip');try{const response=await fetch('/api/documents',{method:'POST',body:payload});const result=await response.json();if(!response.ok)throw Error(result.error||'Document import failed');const results=result.results||[];document.getElementById('mailbox-import-results').innerHTML=results.map(item=>`<div class="mailbox-import-result"><div><strong>${e(item.file)}</strong><p class="meta">${e(item.message||item.error||item.status)}</p></div>${item.status==='registered'?`<button class="btn btn-sm btn-primary" data-process-document="${e(item.intake_id)}">Analyze quotation</button>`:item.status==='duplicate'?`<span class="supplier-status pending">Already received</span>`:`<span class="supplier-status bad">Could not import</span>`}</div>`).join('');document.getElementById('mailbox-files').value='';document.querySelectorAll('[data-process-document]').forEach(button=>button.onclick=async()=>{button.disabled=true;try{const started=await request(`/api/documents/${encodeURIComponent(button.dataset.processDocument)}/process`,{});if(started.job?.id)await pollJob(started.job.id,j=>button.textContent=j.progress||'Analyzing…');button.textContent='Analysis complete';await refresh();}catch(error){button.disabled=false;WorkspacePages.notice(error.message);}});}catch(error){WorkspacePages.notice(error.message);}finally{button.disabled=false;button.textContent='Import documents';}};
 }
 async function documentPage(id){
  const doc=await request(`/api/documents/${encodeURIComponent(id)}`);
  const state=doc.processing==='processing'?'AI is reading this document':doc.processing==='processed'?'Analysis complete':doc.processing==='failed'?'Analysis needs attention':doc.classification==='pending'?'Checking whether this is a quotation':'Source document';
  const stateTone=doc.processing==='failed'?'badge-error':doc.processing==='processed'?'badge-success':'badge-info';
  const isPdf=String(doc.file||'').toLowerCase().endsWith('.pdf');
  const parsedText=doc.text||'No readable text was extracted from this source.';
  heading('Source document',`${doc.name||doc.file} · read-only preview`);
  frame(`<div class="workspace-toolbar source-toolbar"><a class="btn btn-ghost btn-sm" href="#/quotations">← Back to quotations</a><span class="badge ${stateTone}">${e(state)}</span></div>
   <section class="card source-reader"><div class="card-body">
    <header class="source-reader-head"><div><p class="quote-kicker">READ-ONLY SOURCE</p><h2 class="card-title">${e(doc.name||doc.file||'Quotation document')}</h2><p class="meta">${e(doc.file||'Source file')} · ${doc.size_bytes?`${e((doc.size_bytes/1024).toFixed(0))} KB`:''}</p></div><a class="link link-primary" href="#/inbox">Open Mailbox</a></header>
    <div class="alert alert-info source-reader-note"><span>Read-only preview of text parsed locally from the source. Embedded scripts and macros are not opened; quotation analysis continues automatically.</span></div>
    <div class="source-text-panel"><div><strong>${isPdf?'Text extracted from the PDF':'Parsed source text'}</strong><span class="meta">Original formatting may differ</span></div><pre class="text source-text">${e(parsedText)}</pre></div>
    ${doc.reason?`<p class="meta source-classification-note">Classification note: ${e(doc.reason)}</p>`:''}${doc.text_truncated?'<p class="meta">The text preview is limited to the first 20,000 characters.</p>':''}
   </div></section>`);
 }
 async function mail(id){
   if(window.freightSession.public_demo_mode){location.hash='#/inbox';return;}
   const [original,inbox,drafts]=await Promise.all([request('/api/gmail/messages/'+encodeURIComponent(id)),request('/api/gmail/inbox'),request('/api/supplier-email-drafts')]);
   const same=m=>original.gmail_thread_id&&original.gmail_thread_id===m.gmail_thread_id;
   const messages=[original,...await Promise.all(inbox.filter(m=>m.id!==id&&same(m)).map(m=>request('/api/gmail/messages/'+encodeURIComponent(m.id))))];
   const timeline=[...messages,...drafts.filter(same)].sort((a,b)=>String(a.sent_at||a.updated_at||a.created_at).localeCompare(String(b.sent_at||b.updated_at||b.created_at)));
   heading(original.subject,'Supplier mail');
   frame(`<a class="link link-primary" href="#/inbox">← Supplier mail</a>${timeline.map(m=>`<article class="card card-body card-border wrap-anywhere">
    <h2 class="card-title">${e(m.sender||m.recipient)}</h2><p>${e(mailTime(m.sent_at||m.updated_at||m.created_at))}</p>
    ${m.status?`<a href="#/email-draft/${e(m.id)}" class="link">${emailDraftStatusMarkup(m,e)}</a>`:''}
    <p class="whitespace-pre-wrap">${e(m.body_text??m.body)}</p>
    ${(m.attachments||[]).map(a=>`<a class="link link-primary" download href="/api/gmail/messages/${e(m.id)}/attachments/${e(a.id)}">${e(a.filename)} · ${e(a.size_bytes)} B</a>`).join('')}
   </article>`).join('')}`);
 }
 return {list,document:documentPage,mail};
})();
