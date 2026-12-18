function mailTime(value) {
  if(!value || !Number.isFinite(Date.parse(value)))return "—";
  return FreightLocale.dateLabel(value,true);
}
function confirmationPending(d) {
  return d.status==="pending_confirmation" || (d.status==="sending" && Date.now()-Date.parse(d.updated_at)>90000);
}
function confirmedMail(d) {return d.status==="sent" && d.sent_message_id && d.sent_at;}
function emailDraftStatusMarkup(d, escape) {
  const [tone,label]=confirmedMail(d)?["success","✓ Sent via Gmail · "+mailTime(d.sent_at)]:({
    draft:["neutral","Draft"], approved:["info","Approved · not sent"],cancelled:["neutral","Draft discarded · not sent"],
    sending:["info","Sending…"],pending_confirmation:["warning","Confirmation pending"],
    send_failed:["error","Send failed"],simulated:["secondary","Simulated · No email sent"],
    sent_external:["warning","Marked sent by user · delivery unverified"]
  }[confirmationPending(d)?"pending_confirmation":d.status]||["warning","Confirmation pending"]);
  const resolution={reply_received:"Reply received",solved:"Solved",follow_up_required:"Reply received · details still needed",awaiting_reply:"Awaiting reply"}[d.resolution_status];
  return `<span class="badge badge-soft badge-${tone}">${escape(label)}</span> ${resolution?`<span class="badge badge-soft ${resolution==='Solved'?'badge-success':'badge-neutral'}">${escape(resolution)}</span>`:''}`;
}

window.QuotationDraftPage = async function(id) {
  const {e,request,frame,heading,run,notice}=WorkspacePages;
  const data=await request('/api/workspace/quotes/'+encodeURIComponent(id));
  const turn=data.correspondence.filter(t=>!t.reply&&!t.questions.some(q=>q.confirmation)).at(-1);
  heading('Clarification draft','Review the recipient and exact content. Sending requires approval and your Freight account password.');
  if(!turn){frame('<p>No outstanding clarification questions. Return to the quotation to create questions.</p>');return;}
  let draftId=null;
  const localDraft=(data.local_drafts||[]).find(d=>d.id===turn.id);
  const body=localDraft?.body || 'Hello,\n\nThank you for your quotation. Please clarify:\n\n'+turn.questions.map((q,i)=>`${i+1}. ${q.text}`).join('\n')+'\n\nKind regards';
  frame(`<a href="#/quotations/${e(id)}">← Quotation</a><form class="panel supplier-form" id="quotation-draft"><label>Recipient — verify before approval<input name="recipient" type="email" required value="${e(localDraft?.recipient || (data.sender||'').match(/[^<>\s]+@[^<>\s]+/)?.[0] || '')}"></label><label>Subject<input name="subject" required value="${e(localDraft?.subject || ('Clarification: '+(data.subject||data.quotation.quote_reference||'Freight quotation')))}"></label><label>Draft<textarea name="body" rows="14" required>${e(body)}</textarea></label><details open><summary>Outstanding questions</summary><ol>${turn.questions.map(q=>`<li>${e(q.text)}</li>`).join('')}</ol></details><div class="row"><button class="btn neutral" type="button" id="save-local-draft">Save draft locally</button><button class="btn" type="submit">Save and approve exact content</button><button type="button" class="btn neutral" id="copy-draft">Copy draft</button></div><label>Current Freight password<input class="input" type="password" id="send-confirmation" autocomplete="current-password"></label><button class="btn" type="button" id="send-quotation-draft" disabled>Send email</button><p class="meta">${window.freightSession?.gmail_send_enabled?'Gmail sending is enabled for this workspace; use only after verifying the recipient and exact message.':'Gmail sending is disabled. Save a local draft and use Copy, Open in mail, or Save .eml instead.'}</p></form>`);
  const form=document.getElementById('quotation-draft'), send=document.getElementById('send-quotation-draft');
  const canSend=!!window.freightSession?.gmail_send_enabled && (await request('/api/gmail/status')).send_enabled;
  let revision;
  if(!canSend){send.hidden=true;document.getElementById("send-confirmation").parentElement.hidden=true;}
  if(!canSend)send.title='Email sending is disabled for this deployment.';
  form.addEventListener('input',event=>{if(event.target.id!=='send-confirmation'){draftId=null;send.disabled=true;}else send.disabled=!canSend||!draftId||event.target.value==='';});
  document.getElementById('save-local-draft').onclick=event=>run(event.target,async()=>{await request(`/api/workspace/quotes/${id}/save-draft`,{turn_id:turn.id,recipient:form.recipient.value,subject:form.subject.value,body:form.body.value});notice('Draft saved locally. No email was sent.');});
  form.onsubmit=event=>{event.preventDefault();run(event.submitter,async()=>{const result=await request(`/api/workspace/quotes/${id}/draft`,{recipient:form.recipient.value,subject:form.subject.value,body:form.body.value,turn_id:turn.id});draftId=result.id;revision=result.revision;send.disabled=!canSend||document.getElementById('send-confirmation').value==='';notice(canSend?'Exact content approved. Enter your password and click Send email when ready.':'Draft saved and approved. Email delivery is disabled; use Copy or Save .eml.');});};
  document.getElementById('copy-draft').onclick=()=>navigator.clipboard.writeText(form.body.value).then(()=>notice('Draft copied. Nothing was sent.')).catch(()=>notice('Select the draft text and copy it manually.'));
  send.onclick=()=>run(send,async()=>{
    const field=document.getElementById('send-confirmation'),password=field.value;
    field.value='';
    notice("Sending…");
    try {
      await request(`/api/supplier-email-drafts/${draftId}/send`,{password,revision,idempotency_key:draftId});
    } finally {location.hash='#/email-draft/'+draftId;}
  });
};

window.DraftListPage=async()=>{
 const {e,request,frame,heading}=WorkspacePages;
 const [drafts,legacy]=await Promise.all([request('/api/supplier-email-drafts'),request('/api/drafts')]);
 const standalone=legacy.filter(d=>!drafts.some(t=>t.clarification_turn_id===d.id));
 const canonical=standalone.filter(d=>['draft','approved','exported'].includes(d.status));
 const earlier=standalone.filter(d=>!canonical.includes(d));
 const pending=drafts.filter(d=>d.can_review&&['draft','approved','send_failed'].includes(d.status));
 const correspondence=drafts.filter(d=>['sent','sending','pending_confirmation'].includes(d.status));
 const emailCard=d=>`<article class="workspace-gap row spread"><div>
   ${['draft','approved','send_failed'].includes(d.status)?`<span class="badge badge-sm ${d.draft_type==='supplier_confirmation'?'badge-warning':'badge-error'}">${e(d.draft_type==='supplier_confirmation'?'Supplier confirmation':d.draft_type==='correspondence'?'Supplier mail':'Missing information')}</span>`:''}
   <strong class="ml-2">${e(d.name||d.subject)}</strong><p>${emailDraftStatusMarkup(d,e)} · ${e(d.recipient)} · ${e(d.subject)}</p>
   ${d.destination_proposal_id?`<a class="link link-primary" href="#/proposals/${e(d.destination_proposal_id)}">Open quotation summary and evidence</a>`:''}
   </div><a class="btn neutral" href="#/email-draft/${e(d.id)}">${d.status==='sent'?'View message':d.status==='sending'?'Check delivery':'Review email'}</a></article>`;
 const {icon,pill,header}=Operations;
 const count=canonical.length+pending.length;
 const latest=correspondence.filter(confirmedMail).map(d=>d.sent_at).sort().pop();
 frame(`<div class="ops procurement">
 ${header('Operations / Clarification drafts','Clarification drafts '+pill(count+' drafts','purple'),
 `<button class="btn btn-primary" id="new-question">${icon('plus')}New clarification</button>
 <button class="btn btn-outline" id="delivery">${icon('clock')}View Delivery History</button>`,
 '<p>Review unsent questions and inspect delivery history. Sending remains an explicit action.</p>')}
 <section class="card op-card"><h3 class="proc-title">${icon('edit')}Drafts awaiting review ${pill(count)}</h3>${canonical.map(d=>{const approved=['approved','exported','sent_external'].includes(d.status);const mailto=`mailto:${encodeURIComponent(d.recipient||'')}?subject=${encodeURIComponent(d.subject||'')}&body=${encodeURIComponent(d.body||'')}`;return `<article class="workspace-gap"><div class="row spread"><div><strong>${e(d.subject)}</strong><p>${e(d.status==='sent_external'?'Marked sent by you · delivery not verified':'Saved locally')} · ${e(d.recipient || "Recipient needs verification")}</p></div><a class="btn btn-sm btn-outline" href="#/quotations/${e(d.quotation_id)}">Open quotation</a></div><details class=""><summary>View draft message</summary><pre class="source-text">${e(d.body||'')}</pre></details><div class="row"><button class="btn btn-sm btn-outline" data-copy-legacy="${e(d.id)}">Copy</button><a class="btn btn-sm btn-outline" href="${e(mailto)}">Open in mail</a><button class="btn btn-sm btn-outline" data-legacy-export="${e(d.id)}" data-format="eml" ${approved?'':'disabled'}>Save .eml</button>${approved&&d.status!=='sent_external'?`<button class="btn btn-sm btn-primary" data-mark-sent="${e(d.id)}">Mark as sent</button>`:''}${d.status==='draft'?`<button class="btn btn-sm btn-outline" data-legacy-approve="${e(d.id)}">Approve current draft</button>`:''}</div>${approved?'':'<p class="meta">Approve the current wording before exporting or recording that it was sent.</p>'}</article>`;}).join('')}${pending.map(emailCard).join('')}${count?'':`<div class="proc-empty">
 <svg width="150" height="108" viewBox="0 0 150 108" aria-hidden="true" stroke="#8586bc" stroke-linejoin="round" fill="#ebeaff">
 <path d="M8 66 79 23 141 57 70 100Z" opacity=".45"/><path fill="#fafaff" d="M8 60 79 17 141 52 70 94Z"/>
 <path d="m27 61 44-27 24 13-44 28zM39 22l26-15v19L47 37l-6 9-2-6z"/>
 <path d="m45 25 14-8M45 31l9-6M39 60l24-14m-18 18 30-18M62 77l15-9"/>
 <path stroke-width="6" stroke-linecap="round" d="m108 65 28 24"/><ellipse cx="95" cy="57" rx="22" ry="16" fill="#c9c8fc"/><ellipse cx="95" cy="56" rx="17" ry="12" fill="#f2f2ff"/></svg>
 <h3>No clarification drafts are waiting</h3><p>Drafts appear here when a quotation has uncertain or missing information.</p>
 <a class="btn btn-outline" href="#/quotations">${icon('arrow')}Check recent quotations</a></div>`}</section>
 <details class="card op-card" id="delivery-history" open><summary>Sent correspondence and delivery checks ${pill(correspondence.length,'purple')}</summary>
 <div class="op-inset op-between"><span>${latest?'Last sent: '+e(mailTime(latest)):'No confirmed sends'} · ${correspondence.filter(d=>d.resolution_status==='awaiting_reply').length} awaiting reply</span>
 <button id="show-mail" class="btn btn-ghost">View correspondence</button></div>
 <div id="history-list" hidden>${correspondence.map(emailCard).join('')||'<p>No delivery history yet.</p>'}</div></details>
 <details class="card op-card"><summary>Earlier local clarification drafts ${pill(earlier.length)}</summary>${earlier.map(d=>`<details class="workspace-gap"><summary>${e(d.subject||'Clarification')} · ${e(d.status)}</summary><pre class="source-text">${e(d.body||'')}</pre>${d.quotation_id?`<a href="#/quotations/${e(d.quotation_id)}">Open quotation</a>`:''}<div class="row">${d.status==='draft'?`<button class="btn neutral" data-legacy-approve="${e(d.id)}">Approve local draft</button>`:''}<button class="btn neutral" data-legacy-export="${e(d.id)}" data-format="txt">Save TXT</button><button class="btn neutral" data-legacy-export="${e(d.id)}" data-format="eml">Save EML</button></div></details>`).join('')}</details></div>`);
 const history=document.querySelector('#delivery-history');
 const show=()=>{history.open=true;document.querySelector('#history-list').hidden=false;history.scrollIntoView({block:'center'})};
 document.querySelector('#delivery').onclick=show;
 document.querySelector('#show-mail').onclick=show;
 document.querySelector('#new-question').onclick=()=>{location.hash='#/inbox?compose=clarification'};
 document.getElementById('view').querySelectorAll('[data-copy-legacy]').forEach(button=>button.onclick=()=>WorkspacePages.run(button,async()=>{const item=legacy.find(d=>d.id===button.dataset.copyLegacy);await navigator.clipboard.writeText(item?.body||'');WorkspacePages.notice('Draft copied. Nothing was sent.');}));
 document.getElementById('view').querySelectorAll('[data-mark-sent]').forEach(button=>button.onclick=()=>WorkspacePages.run(button,async()=>{if(!confirm('Confirm that you sent this message yourself? The app will only record your confirmation; it will not send or verify delivery.'))return;await request('/api/drafts/'+button.dataset.markSent+'/mark-sent',{});await DraftListPage();WorkspacePages.notice('Your confirmation was recorded. Delivery was not verified.');}));
 document.getElementById('view').querySelectorAll('[data-legacy-approve]').forEach(button=>button.onclick=()=>WorkspacePages.run(button,async()=>{await request('/api/drafts/'+button.dataset.legacyApprove+'/approve',{});await DraftListPage();}));
 document.getElementById('view').querySelectorAll('[data-legacy-export]').forEach(button=>button.onclick=()=>WorkspacePages.run(button,async()=>{const recipient=button.dataset.format==='eml'?prompt('Verified recipient for this local EML export'):null;if(button.dataset.format==='eml'&&!recipient)return;await api.downloadBlob('/api/drafts/'+button.dataset.legacyExport+'/export',{format:button.dataset.format,recipient},'clarification.'+button.dataset.format);}));
};
window.EmailDraftPage=async(id)=>{
 const {e,request,frame,heading,run,notice}=WorkspacePages;
 const session=window.freightSession;
 const url='/api/supplier-email-drafts/'+encodeURIComponent(id);
 const [d,mailbox]=await Promise.all([request(url),session.public_demo_mode?null:request('/api/gmail/status')]);
 const account=mailbox?.accounts?.find(a=>a.status==='connected');
 const review=session.company_pilot?session.can_review_email:session.role==='admin';
 const failureText={
   parent_lookup:"Gmail could not open the original message. No reply was submitted.",
   connection:"The last attempt stopped before submission to Gmail. Review and approve the draft again to retry.",
   rejected:"Gmail rejected this message. Check the recipient and sending permissions before approving again."
 }[d.failure_stage] || "The last send attempt failed. Review the draft before approving again.";
 const pending=confirmationPending(d);
 const editable=d.can_review && review && ['draft','send_failed','approved'].includes(d.status);
 const approved=d.status==='approved';
 const canSend=editable && approved && session.gmail_send_enabled && mailbox?.send_enabled && account;
 heading(d.subject,d.recipient);
 frame(`<div class="analytics-between"><a class="link" href="#/inbox">← Supplier mail</a><a class="link" href="#/drafts">All drafts</a>
 ${d.destination_proposal_id?`<a class="link link-primary" href="#/proposals/${e(d.destination_proposal_id)}">Open quotation</a>`:''}</div>
 <form data-reviewer-allowed id="email-editor" class="card card-border card-body grid gap-4">
 <div role="status" aria-live="polite" id="send-state">${emailDraftStatusMarkup(pending?{...d,status:"pending_confirmation"}:d,e)}</div>
 ${pending&&session.gmail_send_enabled?'<button type="button" id="check-receipt" class="btn btn-outline">Check status</button>':''}
 ${confirmedMail(d)?`<p>Gmail ID · ${e(d.sent_message_id)}</p>`:''}
 ${pending?'<div class="alert alert-warning">We couldn’t confirm whether Gmail sent this. Check Gmail Sent. Resending is locked.</div>':''}
 ${d.status==='send_failed'?`<div class="alert alert-soft alert-error">${e(failureText)}</div>`:''}
 <p>${e(account?.email||"No connected mailbox")}</p>
 ${[['recipient','Recipient'],['cc','Cc'],['subject','Subject']].map(([key,name])=>`<label class="fieldset">${name}<input class="input w-full" name="${key}" value="${e(d[key])}" ${key==='cc'?'':'required'} ${!editable||(key==='recipient'&&d.recipient_locked)?'readonly':''}></label>`).join('')}
 <label class="fieldset">Message<textarea class="textarea w-full" rows="6" name="body" required ${editable?'':'readonly'}>${e(d.body)}</textarea></label>
 ${editable?`<div class="card-actions"><button class="btn btn-outline" type="submit">Save draft</button>
 <button class="btn btn-ghost" type="button" id="discard-email">Discard draft</button>
 ${approved?'':'<button class="btn btn-primary" type="button" id="approve-email">Approve exact content</button>'}</div>`:''}
 ${canSend?'<div class="fieldset"><label for="email-confirmation">Current Freight password</label><input class="input w-full" type="password" id="email-confirmation" autocomplete="current-password"><button class="btn btn-primary" type="button" id="email-send" disabled>Send now</button></div>':editable&&!mailbox?.send_enabled?'<div class="alert alert-warning">Sending unavailable. Check Gmail permissions in Connections.</div>':''}
 <p id="mail-error" role="alert" class="text-error"></p></form>`);
 const form=document.getElementById('email-editor'),send=form.querySelector('#email-send'),approve=form.querySelector('#approve-email'),secret=form.querySelector('#email-confirmation');
 form.querySelectorAll('button').forEach(button=>button.dataset.reviewerAllowed='');
 form.querySelector('#check-receipt')?.addEventListener('click',ev=>run(ev.currentTarget,async()=>{
   await request(url+'/reconcile',{});await EmailDraftPage(id);
 }));
 if(d.status==="sending"&&!pending)setTimeout(()=>{if(form.isConnected)EmailDraftPage(id).catch(err=>notice(err.message));},3000);
 let dirty=false,busy=false;
 form.oninput=event=>{
   if(event.target!==secret){dirty=true;if(approve)approve.disabled=true;if(secret)secret.value='';}
   if(send)send.disabled=dirty||busy||!secret.value;
 };
 form.onsubmit=event=>{
   event.preventDefault();
   if(!editable||busy||!event.submitter)return;
   if(!dirty){notice('No unsaved changes.');return;}
   run(event.submitter,async()=>{
     const response=await fetch(url,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(form)))});
     if(!response.ok)throw Error((await response.json()).error);
     await EmailDraftPage(id);notice('Draft saved. Review it and approve when it is ready.');
   });
 };
 approve?.addEventListener('click',()=>run(approve,async()=>{await request(url+'/approve',{revision:d.revision});await EmailDraftPage(id);}));
 if(send)send.onclick=async()=>{
   if(busy||dirty||!secret.value)return;
   busy=true;
   const password=secret.value;secret.value='';
   for(const control of form.elements)control.disabled=true;
   document.getElementById('send-state').innerHTML='<span class="loading loading-spinner"></span> Sending…';
   let failure;
   try{await request(url+'/send',{password,revision:d.revision,idempotency_key:d.id});}
   catch(err){if(err.name==='AbortError')return;failure=err.message;}
   try{
     await EmailDraftPage(id);
     void refreshDraftCount();
     if(failure)document.getElementById('mail-error').textContent=FreightLocale.text(failure);
     else {
       notice('Sent via Gmail. The receipt is recorded below.');
       const receipt=document.createElement('div');
       receipt.className='toast toast-top toast-end';
       receipt.innerHTML=`<a href="#/email-draft/${e(d.id)}" class="alert alert-success">Sent via Gmail · View message</a>`;
       receipt.onclick=()=>{document.getElementById('send-state')?.scrollIntoView();receipt.remove();};
       document.getElementById("view").append(receipt);
       setTimeout(()=>receipt.remove(),4000);
     }
   }catch(err){if(form.isConnected)form.querySelector('#send-state').textContent='Confirmation pending. Reload to check the receipt.';}
 };
 document.getElementById('discard-email')?.addEventListener('click',event=>run(event.target,async()=>{await request(url+'/discard',{});location.hash='#/drafts';}));
};
