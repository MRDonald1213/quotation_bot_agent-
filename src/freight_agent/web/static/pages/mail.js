/* Conversation and transport are independent. Only a provider receipt sets Last sent. */
window.SupplierMail=(()=>{
 const {e,request}=WorkspacePages;
 const filters={tab:'All',search:'',from:'',to:'',supplier:'',page:0};
 const labels=['All','Drafts','Awaiting approval','Sent','Replied','Needs attention','Closed','Discarded'];
 const day=date=>date?new Date(date).toLocaleDateString('sv-SE',{timeZone:window.freightSession.timezone}):'';
 const order=(a,b)=>String(a.time||'').localeCompare(String(b.time||''));
 function conversations({messages,quotes,drafts}){
   const groups=new Map();
   function add(item,kind){
     const key=item.gmail_thread_id||kind+item.id;
     if(!groups.has(key))groups.set(key,[]);
     groups.get(key).push({...item,kind,time:item.sent_at||item.updated_at||item.created_at});
   }
   messages.forEach(m=>add(m,'in'));
   drafts.forEach(d=>add(d,'out'));
   return Array.from(groups.values(),items=>{
     items.sort(order);
     // A discarded draft is history. It cannot cancel an earlier Gmail receipt.
     const out=items.filter(i=>i.kind==='out' && i.status!=='cancelled');
     const discarded=items.filter(i=>i.kind==='out' && i.status==='cancelled').at(-1);
     const latest=out.at(-1);
     const last=items.filter(i=>i.kind==='in'||i.status!=='cancelled').at(-1)||discarded;
     const receipt=out.filter(confirmedMail).at(-1);
     const incoming=items.filter(i=>i.kind==='in');
     const source=incoming.find(m=>m.intake_id);
     const offer=source&&quotes.find(q=>q.intake_item_id===source.intake_id);
     const proposal=(latest||discarded)?.destination_proposal_id||offer?.proposal_id;
     const unresolved=incoming.some(m=>['reply_needs_linking','reply_needs_review','reply_failed','attachment_unreadable','extraction_failed'].includes(m.processing_status));
     const replied=incoming.some(m=>m.classification==='SUPPLIER_QUOTATION_REPLY'&&['reply_merged','draft_ready','reply_processed'].includes(m.processing_status)&&(!receipt||m.time>receipt.time))||latest?.resolution_status==='follow_up_required';
     const archivedDraft=!!discarded && !latest && !unresolved && !replied &&
       !incoming.some(m=>m.time>discarded.time || m.classification==='SUPPLIER_QUOTATION_REPLY');
     const closed=!unresolved && !out.some(d=>d.can_review&&['approved','draft','send_failed'].includes(d.status)) &&
       latest?.resolution_status==='solved';
     const state=archivedDraft?'Closed':unresolved?'Needs attention':closed?'Closed':replied?'Replied':receipt?'Awaiting reply':'New';
     const supplier=(latest||discarded)?.supplier||offer?.supplier||(latest||discarded)?.recipient||last.sender;
     const route=[offer?.origin,offer?.destination].filter(Boolean).join(' → ')||offer?.quote_reference||'—';
     const tags=archivedDraft?['Discarded']:['All'];
     if(out.some(d=>d.can_review&&['draft','approved','send_failed'].includes(d.status)))tags.push('Drafts');
     if(out.some(d=>d.can_review&&d.status==='draft'))tags.push('Awaiting approval');
     if(receipt)tags.push('Sent');
     if(replied)tags.push('Replied');
     if(closed)tags.push('Closed');
     if(unresolved||out.some(d=>['sending','send_failed','pending_confirmation'].includes(d.status)))tags.push('Needs attention');
     return {items,last:archivedDraft?discarded:last,latest:archivedDraft?discarded:latest,receipt,supplier,state,tags,route,proposal};
   }).sort((a,b)=>order(b.last,a.last));
 }
 function mount(){
   const host=document.getElementById('mail-center');
   host.innerHTML=`<div class="analytics-between"><p id="mail-health" role="status"></p><button data-reviewer-allowed id="compose-mail" class="btn btn-primary" hidden>Compose email</button></div>
   <section class="card card-border card-body min-w-0">
   <div id="mail-tabs" class="tabs tabs-border"></div>
   <div class="analytics-actions"><strong id="mail-total"></strong>
    <input class="input" type="search" name="search" aria-label="Search mail" placeholder="Subject, supplier or RFQ">
    <select class="select" name="supplier" aria-label="Supplier"></select>
    <label class="fieldset">From<input class="input" type="date" name="from"></label>
    <label class="fieldset">To<input class="input" type="date" name="to"></label></div>
   <div id="mail-results"></div><div class="analytics-between" id="mail-pagination"></div></section>
   <dialog class="modal" id="mail-dialog"><section class="modal-box w-11/12 max-w-3xl"></section></dialog>`;
   const get=id=>host.querySelector('#'+id);
   const dialog=get('mail-dialog');
   let rows=[],account,previous='';
   const close=`<button class="btn btn-ghost" type="button" data-reviewer-allowed id="close-mail">Close</button>`;
   function show(html){
     dialog.firstChild.innerHTML=html;
     get('close-mail').onclick=()=>dialog.close();
     dialog.showModal();
   }
   function compose(){
     show(`<form data-reviewer-allowed class="grid gap-4"><h2 class="card-title">Compose email</h2><p>${e(account.email)}</p>
     <label class="fieldset">Recipient<input class="input w-full" required type="email" name="recipient"></label>
     <label class="fieldset">Subject<input class="input w-full" required name="subject"></label>
     <label class="fieldset">Message<textarea class="textarea w-full" required rows="9" name="body"></textarea></label>
     <p role="alert" class="text-error"></p><div class="modal-action sticky bottom-0 bg-base-100 py-2">${close}<button class="btn btn-primary" data-reviewer-allowed>Save draft</button></div></form>`);
     dialog.querySelector('form').onsubmit=async ev=>{
       ev.preventDefault(); const form=ev.currentTarget;
       ev.submitter.disabled=true;
       try{
         const result=await request('/api/supplier-email-drafts',{...Object.fromEntries(new FormData(form)),gmail_account_id:account.id});
         dialog.close();location.hash='#/email-draft/'+encodeURIComponent(result.id);
       } catch(err){form.querySelector('[role=alert]').textContent=err.message;ev.submitter.disabled=false;}
     };
   }
   function thread(row){
     show(`<div class="analytics-between"><h2 class="card-title">${e(row.supplier)}</h2>${close}</div>
     ${row.proposal?`<a class="link link-primary" href="#/proposals/${e(row.proposal)}">Open quotation</a>`:''}
     ${row.items.map(m=>`<article class="card card-border card-body my-3 wrap-anywhere">
       <a class="link link-primary" href="#/${m.kind==='in'?'gmail':'email-draft'}/${e(m.id)}" translate="no">${e(m.subject||m.attachment_names?.join(', ')||'No subject')}</a>
       <p>${e(m.sender||m.recipient)} · ${e(mailTime(m.time))}</p>
       ${m.kind==='out'?emailDraftStatusMarkup(m,e):''}
       <p class="whitespace-pre-wrap">${e(m.body??m.body_preview)}</p>
       ${(m.attachment_names||[]).map(e).join(' · ')}</article>`).join('')}`);
   }
   function draw(){
     const matches=rows.filter(r=>(!filters.supplier||r.supplier===filters.supplier)&&
       r.items.some(i=>(!filters.from||day(i.time)>=filters.from)&&(!filters.to||day(i.time)<=filters.to))&&
       [r.supplier,r.route,...r.items.flatMap(m=>[m.subject,...(m.attachment_names||[])])].join(' ').toLowerCase().includes(filters.search.toLowerCase()));
     get('mail-tabs').innerHTML=labels.map((name,i)=>`<button class="tab ${name===filters.tab?'tab-active text-primary':''}" data-reviewer-allowed aria-pressed="${name===filters.tab}" data-index="${i}">${name} <span class="badge badge-secondary">${matches.filter(r=>r.tags.includes(name)).length}</span></button>`).join('');
     get('mail-tabs').querySelectorAll('button').forEach(b=>b.onclick=()=>{filters.tab=labels[b.dataset.index];filters.page=0;draw();});
     const found=matches.filter(r=>r.tags.includes(filters.tab));
     const pages=Math.max(1,Math.ceil(found.length/10));
     filters.page=Math.min(filters.page,pages-1);
     const slice=found.slice(filters.page*10,filters.page*10+10);
     get('mail-total').textContent=String(found.length)+(found.length===1?' conversation':' conversations');
     const columns=['Subject','Supplier','RFQ / Route','Last sent','Send status','Conversation'];
     get('mail-results').innerHTML=slice.length?`<div class="overflow-x-auto"><table class="table mail-table"><thead><tr>${columns.map(c=>`<th>${c}</th>`).join('')}</tr></thead><tbody>
       ${slice.map((r,i)=>`<tr>${[`<button class="link link-primary text-left" data-reviewer-allowed translate="no" data-thread="${i}">${e(r.last.subject||r.last.attachment_names?.join(', ')||'No subject')}</button>`,e(r.supplier),e(r.route),e(mailTime(r.receipt?.sent_at)),r.latest?emailDraftStatusMarkup({...r.latest,resolution_status:null},e):'—',e(r.state)].map((v,j)=>`<td data-label="${columns[j]}">${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:
       `<div class="alert alert-soft">${rows.length?'No matching conversations.':'No supplier messages yet.'}</div>`;
     host.querySelectorAll('[data-thread]').forEach(b=>b.onclick=()=>thread(slice[b.dataset.thread]));
     get('mail-pagination').innerHTML=`<button class="btn btn-outline" data-reviewer-allowed ${filters.page?'':'disabled'}>Previous</button>${filters.page+1} / ${pages}<button class="btn btn-outline" data-reviewer-allowed ${filters.page+1>=pages?'disabled':''}>Next</button>`;
     get('mail-pagination').firstChild.onclick=()=>{filters.page--;draw();};
     get('mail-pagination').lastChild.onclick=()=>{filters.page++;draw();};
   }
   host.querySelectorAll('[name]').forEach(input=>{
     input.value=filters[input.name];input.oninput=()=>{filters[input.name]=input.value;filters.page=0;draw();};
   });
   return state=>{
     const snapshot=JSON.stringify(state);
     if(snapshot===previous&&!state.drafts.some(confirmationPending))return;
     previous=snapshot;
     const session=window.freightSession;
     const status=state.status;
     account=status.accounts?.find(a=>a.status==='connected');
     const mode=session.public_demo_mode?'Demo':status.accounts?.some(a=>a.status==='needs_reconnect')?'Reconnect required':!account?'Disconnected':status.send_enabled?'Sending enabled':'Read-only';
     const monitoring=account && status.automatic_status==='running';
     const syncLabel=status.error?'Sync failed':status.running?'Syncing…':monitoring?'Auto-sync on':'Manual sync';
     get('mail-health').innerHTML=`<span class="badge badge-soft ${mode==='Sending enabled'?'badge-success':'badge-neutral'}">${mode}</span> ${e(account?.email)} ${account?`· <strong class="${status.error?'text-error':''}">${syncLabel}</strong>`:''} · Last sync ${e(mailTime(status.last_successful_sync_at))}
      ${mode==='Read-only'?' · Gmail is connected for reading only. Check sending access in Connections.':''}
      ${session.role==='admin'&&!session.public_demo_mode?'<a class="link link-primary" href="#/supplier">Connections</a>':''}`;
     get('compose-mail').hidden=!account||session.public_demo_mode||!(session.company_pilot?session.can_review_email:session.role==='admin');
     get('compose-mail').onclick=compose;
     if(location.hash.endsWith('?compose=clarification')){
       window.history.replaceState(null,'','#/inbox');
       if(get('compose-mail').hidden) WorkspacePages.notice('Connect a mailbox with drafting permission to prepare a clarification.');
       else {
         compose();
         dialog.querySelector('h2').textContent='New clarification';
         dialog.querySelector('[name=subject]').placeholder='Quotation reference and question';
       }
     }
     rows=conversations(state);
     const select=host.querySelector('[name=supplier]');
     select.replaceChildren(new Option('All suppliers',''));
     for(const supplier of new Set(rows.map(r=>r.supplier).filter(Boolean)))select.add(new Option(supplier,supplier));
     if(!rows.some(r=>r.supplier===filters.supplier))filters.supplier='';
     select.value=filters.supplier;
     draw();
   };
 }
 return {mount};
})();
