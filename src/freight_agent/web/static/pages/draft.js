function emailDraftStatusMarkup(draft, escape) {
  const resolution = {
    solved: ['badge-success', 'Solved'],
    follow_up_required: ['badge-warning', 'Reply received · details still needed'],
    awaiting_reply: ['badge-info', 'Sent · awaiting supplier reply'],
  }[draft.resolution_status];
  if (resolution) return `<span class="badge ${resolution[0]}">${escape(resolution[1])}</span>`;
  const label = {
    draft: 'Draft · needs review', approved: 'Approved to send', sent: 'Sent',
    sent_external: 'Marked sent by user · delivery unverified',
    sending: 'Delivery confirmation needed', cancelled: 'Cancelled',
  }[draft.status] || 'Status unavailable';
  const tone = draft.status === 'approved' ? 'badge-info' : draft.status === 'cancelled' ? 'badge-ghost' : 'badge-outline';
  return `<span class="badge ${tone}">${escape(label)}</span>`;
}

window.QuotationDraftPage = async function(id) {
  const {e,request,frame,heading,run,notice}=WorkspacePages;
  const data=await request('/api/workspace/quotes/'+encodeURIComponent(id));
  const turn=data.correspondence.filter(t=>!t.reply&&!t.questions.some(q=>q.confirmation)).at(-1);
  heading('Clarification draft','Review the recipient and exact content. Sending requires approval and typing SEND.');
  if(!turn){frame('<p>No outstanding clarification questions. Return to the quotation to create questions.</p>');return;}
  let draftId=null;
  const localDraft=(data.local_drafts||[]).find(d=>d.id===turn.id);
  const body=localDraft?.body || 'Hello,\n\nThank you for your quotation. Please clarify:\n\n'+turn.questions.map((q,i)=>`${i+1}. ${q.text}`).join('\n')+'\n\nKind regards';
  frame(`<a href="#/quotations/${e(id)}">← Quotation</a><form class="panel supplier-form" id="quotation-draft"><label>Recipient — verify before approval<input name="recipient" type="email" required value="${e(localDraft?.recipient || (data.sender||'').match(/[^<>\s]+@[^<>\s]+/)?.[0] || '')}"></label><label>Subject<input name="subject" required value="${e(localDraft?.subject || ('Clarification: '+(data.subject||data.quotation.quote_reference||'Freight quotation')))}"></label><label>Draft<textarea name="body" rows="14" required>${e(body)}</textarea></label><details open><summary>Outstanding questions</summary><ol>${turn.questions.map(q=>`<li>${e(q.text)}</li>`).join('')}</ol></details><div class="row"><button class="btn neutral" type="button" id="save-local-draft">Save draft locally</button><button class="btn" type="submit">Save and approve exact content</button><button type="button" class="btn neutral" id="copy-draft">Copy draft</button></div><label>Type SEND to confirm<input id="send-confirmation" autocomplete="off"></label><button class="btn" type="button" id="send-quotation-draft" disabled>Send email</button><p class="meta">${window.freightSession?.gmail_send_enabled?'Gmail sending is enabled for this workspace; use only after verifying the recipient and exact message.':'Gmail sending is disabled. Save a local draft and use Copy, Open in mail, or Save .eml instead.'}</p></form>`);
  const form=document.getElementById('quotation-draft'), send=document.getElementById('send-quotation-draft');
  const canSend=!!window.freightSession?.gmail_send_enabled;
  if(!canSend)send.title='Email sending is disabled for this deployment.';
  form.addEventListener('input',event=>{if(event.target.id!=='send-confirmation'){draftId=null;send.disabled=true;}else send.disabled=!canSend||!draftId||event.target.value!=='SEND';});
  document.getElementById('save-local-draft').onclick=event=>run(event.target,async()=>{await request(`/api/workspace/quotes/${id}/save-draft`,{turn_id:turn.id,recipient:form.recipient.value,subject:form.subject.value,body:form.body.value});notice('Draft saved locally. No email was sent.');});
  form.onsubmit=event=>{event.preventDefault();run(event.submitter,async()=>{const result=await request(`/api/workspace/quotes/${id}/draft`,{recipient:form.recipient.value,subject:form.subject.value,body:form.body.value,turn_id:turn.id});draftId=result.id;send.disabled=!canSend||document.getElementById('send-confirmation').value!=='SEND';notice(canSend?'Exact content approved. Type SEND and click Send email when ready.':'Draft saved and approved. Email delivery is disabled; use Copy or Save .eml.');});};
  document.getElementById('copy-draft').onclick=()=>navigator.clipboard.writeText(form.body.value).then(()=>notice('Draft copied. Nothing was sent.')).catch(()=>notice('Select the draft text and copy it manually.'));
  send.onclick=()=>run(send,async()=>{const result=await request(`/api/supplier-email-drafts/${draftId}/send`,{confirmation:document.getElementById('send-confirmation').value,idempotency_key:draftId});notice(result.status==='sent'?'Email sent. Awaiting supplier response.':result.status);draftId=null;});
};

window.DraftListPage=async()=>{
 const {e,request,frame,heading}=WorkspacePages;
 const [drafts,legacy]=await Promise.all([request('/api/supplier-email-drafts'),request('/api/drafts')]);
 const standalone=legacy.filter(d=>!drafts.some(t=>t.clarification_turn_id===d.id));
 const canonical=standalone.filter(d=>['draft','approved','exported'].includes(d.status));
 const earlier=standalone.filter(d=>!canonical.includes(d));
 const pending=drafts.filter(d=>d.can_review&&['draft','approved'].includes(d.status));
 const correspondence=drafts.filter(d=>['sent','sending'].includes(d.status));
 const emailCard=d=>`<article class="workspace-gap row spread"><div>
   ${['draft','approved'].includes(d.status)?`<span class="badge badge-sm ${d.draft_type==='supplier_confirmation'?'badge-warning':'badge-error'}">${e(d.draft_type==='supplier_confirmation'?'Supplier confirmation':'Missing information')}</span>`:''}
   <strong class="ml-2">${e(d.name||d.subject)}</strong><p>${emailDraftStatusMarkup(d,e)} · ${e(d.recipient)} · ${e(d.subject)}</p>
   ${d.destination_proposal_id?`<a class="link link-primary" href="#/proposals/${e(d.destination_proposal_id)}">Open quotation summary and evidence</a>`:''}
   </div><a class="btn neutral" href="#/email-draft/${e(d.id)}">${d.status==='sent'?'View message':d.status==='sending'?'Check delivery':'Review email'}</a></article>`;
 heading('Clarification drafts','Review unsent questions and inspect delivery history. Sending remains an explicit action.');
 frame(`<section class="panel"><h2>Drafts awaiting review</h2>${canonical.map(d=>{const approved=['approved','exported','sent_external'].includes(d.status);const mailto=`mailto:${encodeURIComponent(d.recipient||'')}?subject=${encodeURIComponent(d.subject||'')}&body=${encodeURIComponent(d.body||'')}`;return `<article class="workspace-gap"><div class="row spread"><div><strong>${e(d.subject)}</strong><p>${e(d.status==='sent_external'?'Marked sent by you · delivery not verified':'Saved locally')} · ${e(d.recipient || "Recipient needs verification")}</p></div><a class="btn btn-sm btn-outline" href="#/quotations/${e(d.quotation_id)}">Open quotation</a></div><details class=""><summary>View draft message</summary><pre class="source-text">${e(d.body||'')}</pre></details><div class="row"><button class="btn btn-sm btn-outline" data-copy-legacy="${e(d.id)}">Copy</button><a class="btn btn-sm btn-outline" href="${e(mailto)}">Open in mail</a><button class="btn btn-sm btn-outline" data-legacy-export="${e(d.id)}" data-format="eml" ${approved?'':'disabled'}>Save .eml</button>${approved&&d.status!=='sent_external'?`<button class="btn btn-sm btn-primary" data-mark-sent="${e(d.id)}">Mark as sent</button>`:''}${d.status==='draft'?`<button class="btn btn-sm btn-outline" data-legacy-approve="${e(d.id)}">Approve current draft</button>`:''}</div>${approved?'':'<p class="meta">Approve the current wording before exporting or recording that it was sent.</p>'}</article>`;}).join('')}${pending.map(emailCard).join('')}${!canonical.length&&!pending.length?'<p>No clarification drafts are waiting. Drafts appear here when a quotation has uncertain or missing information.</p>':''}</section>${correspondence.length?`<details class="panel"><summary>Sent correspondence and delivery checks (${correspondence.length})</summary>${correspondence.map(emailCard).join('')}</details>`:''}<details class="panel"><summary>Earlier local clarification drafts (${earlier.length})</summary>${earlier.map(d=>`<details class="workspace-gap"><summary>${e(d.subject||'Clarification')} · ${e(d.status)}</summary><pre class="source-text">${e(d.body||'')}</pre>${d.quotation_id?`<a href="#/quotations/${e(d.quotation_id)}">Open quotation</a>`:''}<div class="row">${d.status==='draft'?`<button class="btn neutral" data-legacy-approve="${e(d.id)}">Approve local draft</button>`:''}<button class="btn neutral" data-legacy-export="${e(d.id)}" data-format="txt">Save TXT</button><button class="btn neutral" data-legacy-export="${e(d.id)}" data-format="eml">Save EML</button></div></details>`).join('')}</details>`);
 document.getElementById('view').querySelectorAll('[data-copy-legacy]').forEach(button=>button.onclick=()=>WorkspacePages.run(button,async()=>{const item=legacy.find(d=>d.id===button.dataset.copyLegacy);await navigator.clipboard.writeText(item?.body||'');WorkspacePages.notice('Draft copied. Nothing was sent.');}));
 document.getElementById('view').querySelectorAll('[data-mark-sent]').forEach(button=>button.onclick=()=>WorkspacePages.run(button,async()=>{if(!confirm('Confirm that you sent this message yourself? The app will only record your confirmation; it will not send or verify delivery.'))return;await request('/api/drafts/'+button.dataset.markSent+'/mark-sent',{});await DraftListPage();WorkspacePages.notice('Your confirmation was recorded. Delivery was not verified.');}));
 document.getElementById('view').querySelectorAll('[data-legacy-approve]').forEach(button=>button.onclick=()=>WorkspacePages.run(button,async()=>{await request('/api/drafts/'+button.dataset.legacyApprove+'/approve',{});await DraftListPage();}));
 document.getElementById('view').querySelectorAll('[data-legacy-export]').forEach(button=>button.onclick=()=>WorkspacePages.run(button,async()=>{const recipient=button.dataset.format==='eml'?prompt('Verified recipient for this local EML export'):null;if(button.dataset.format==='eml'&&!recipient)return;await api.downloadBlob('/api/drafts/'+button.dataset.legacyExport+'/export',{format:button.dataset.format,recipient},'clarification.'+button.dataset.format);}));
};
window.EmailDraftPage=async(id)=>{
 const {e,request,frame,heading,run,notice}=WorkspacePages;
 const canSend=!!window.freightSession?.gmail_send_enabled;
 let draft=await request('/api/supplier-email-drafts/'+id),dirty=false;
 const historical=['sent','sending'].includes(draft.status);
 if(!historical&&(!draft.can_review||draft.status==='cancelled')){
   heading('Clarification draft closed','This quotation has no outstanding questions for this draft.');
   frame('<a href="#/drafts">← All drafts</a><section class="panel"><p>This message is no longer available for review.</p></section>');
   return;
 }
 heading(draft.resolution_status==='solved'?'Solved clarification message':draft.resolution_status==='follow_up_required'?'Follow-up information needed':draft.draft_type==='supplier_confirmation'?'Review supplier confirmation':'Review missing information request','Check this message status, the current quotation gaps, and the exact content before taking action.');
 const locked=historical;
 frame(`<a href="#/drafts">← All drafts</a><form id="email-editor" class="panel supplier-form"><p>${emailDraftStatusMarkup(draft,e)} · <span class="badge badge-sm ${draft.draft_type==='supplier_confirmation'?'badge-warning':'badge-error'}">${e(draft.draft_type==='supplier_confirmation'?'Supplier confirmation':'Missing information')}</span></p>${draft.status==='sending'?'<button class="btn neutral" type="button" id="reconcile-email">Record Gmail Sent check</button>':''}<label>Recipient<input type="email" name="recipient" required value="${e(draft.recipient)}" ${locked?'disabled':''}></label><label>Subject<input name="subject" required value="${e(draft.subject)}" ${locked?'disabled':''}></label><label>Email<textarea name="body" rows="14" ${locked?'disabled':''}>${e(draft.body)}</textarea></label>${!locked?'<div class="row"><button class="btn btn-outline" type="submit">Save draft</button><button class="btn btn-primary" type="button" id="approve-email" '+(['approved','cancelled'].includes(draft.status)?'disabled':'')+'>Approve exact content</button><button class="btn btn-ghost" type="button" id="discard-email">Discard draft</button></div><label>Type SEND to confirm<input id="email-confirmation" autocomplete="off"></label><button class="btn" type="button" id="email-send" disabled>Send email</button><p class="meta">'+(canSend?'Save changes, approve the exact recipient and message, then type SEND to enable delivery.':'Email delivery is disabled for this deployment. Save the message locally or copy it for manual handling.')+'</p>':''}</form>`);
 const form=document.getElementById('email-editor'),send=document.getElementById('email-send'),approve=document.getElementById('approve-email');
 document.getElementById('reconcile-email')?.addEventListener('click',event=>run(event.target,async()=>{const status=prompt('After checking Gmail Sent, enter sent or not sent');if(!['sent','not sent'].includes(status))return;const message_id=status==='sent'?prompt('Verified Gmail message ID'):'';const reason=prompt('Describe the verification');if(!reason)return;await request('/api/supplier-email-drafts/'+id+'/reconcile',{delivered:status==='sent',message_id:message_id||'',reason});await EmailDraftPage(id);}));
 form.oninput=event=>{if(!send)return;if(event.target.id==='email-confirmation'){send.disabled=!canSend||dirty||draft.status!=='approved'||event.target.value!=='SEND';}else{dirty=true;send.disabled=true;if(approve)approve.disabled=true;}};
 form.onsubmit=event=>{event.preventDefault();run(event.submitter,async()=>{const response=await fetch('/api/supplier-email-drafts/'+id,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({recipient:form.recipient.value,cc:draft.cc||'',subject:form.subject.value,body:form.body.value})});const saved=await response.json();if(!response.ok)throw Error(saved.error);await EmailDraftPage(id);notice('Draft saved. Review it and approve when it is ready.');});};
 approve?.addEventListener('click',event=>run(event.target,async()=>{await request('/api/supplier-email-drafts/'+id+'/approve',{});await EmailDraftPage(id);notice('Exact message approved. Type SEND to enable the final send action.');}));
 if(send&&canSend)send.onclick=()=>run(send,async()=>{await request('/api/supplier-email-drafts/'+id+'/send',{confirmation:document.getElementById('email-confirmation').value,idempotency_key:id});await EmailDraftPage(id);notice('Email sent.');});
 document.getElementById('discard-email')?.addEventListener('click',event=>run(event.target,async()=>{await request('/api/supplier-email-drafts/'+id+'/discard',{});location.hash='#/drafts';}));
};
