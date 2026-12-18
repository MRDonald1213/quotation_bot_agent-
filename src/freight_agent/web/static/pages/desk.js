// Both views group the same backend diagnostics without changing their severity.
function reviewIssues(issues) {
  const groups=[
    {title:'Conflicting source values',short:'Conflicting values',tone:'warn',items:[]},
    {title:'Ungrounded or invalid values',short:'Ungrounded values',tone:'bad',items:[]},
    {title:'Additional fields to review',short:'Fields to review',tone:'info',items:[]}
  ];
  for(const raw of new Set(issues)){
    const index=raw.startsWith('Conflicting source values: ')?0:raw.startsWith('Ungrounded or invalid value: ')?1:2;
    groups[index].items.push((index===2?raw:raw.slice(raw.indexOf(':')+1)).trim().replaceAll('_',' '));
  }
  return groups.filter(g=>g.items.length);
}
function reviewGroups(groups){
  const {e}=WorkspacePages;
  return groups.map(g=>`<details class="vr-issues" ${g.tone==='info'?'':'open'}>
    <summary>${e(g.title)} (${g.items.length})</summary>
    <div class="vr-tags">${g.items.map(v=>`<span class="vr-tag ${g.tone}">${Operations.icon(g.tone==='bad'?'info':'doc')}${e(v)}</span>`).join('')}</div>
  </details>`).join('');
}
window.CompanyPages = (() => {
  const kit = () => window.WorkspacePages;
  const card = (title, body) => `<section class="card card-border"><div class="card-body [&_p]:flex-none"><h2 class="card-title">${kit().e(title)}</h2>${body}</div></section>`;
  const empty = message => `<p class="meta">${kit().e(message)}</p>`;
  const badge = value => `<span class="badge badge-soft badge-primary">${value==="simulated"?"Simulated · No email sent":kit().e(value.replaceAll("_"," "))}</span>`;
  const action = (name, value) => `<button type="submit" class="btn btn-primary btn-sm justify-self-start" value="${value}">${name}</button>`;
  async function desk() {
    const {frame, request, e, run} = kit();
    const {queue, drafts, level, can_override, commercial} = await request("/api/company/desk");
    const next = item => {
      if (item.stale || item.status === "failed") return '<p>Reanalyze with the current rules from the source.</p>';
      if (can_override && item.exceptions.length) return `<label class="grid gap-2">Permitted exception<select name="field" class="select">${item.exceptions.map(field=>`<option>${e(field)}</option>`).join("")}</select></label>
        <label class="grid gap-2">Reason<input class="input" name="reason" minlength="5" maxlength="500" required></label>
        <button class="btn btn-outline" value="override" data-reviewer-allowed>Record exception</button>`;
      if (item.review_required) return `<label class="grid gap-2">Source check<input class="input w-full" name="reason" required minlength="5" maxlength="500" placeholder="What did you verify?"></label>${action("Record check","check")}`;
      return item.status === "ready_for_approval" ? action("Approve record","approve") :
        item.status === "approved" ? action("Import record","import") : "";
    };
    const previews = queue.filter(item=>item.preview);
    const {icon}=Operations;
    const link=item=>`#/proposals/${encodeURIComponent(item.id)}`;
    const pill=(text,tone)=>`<span class="vr-tag ${tone}">${e(text)}</span>`;
    const count=status=>queue.filter(q=>q.status===status).length;
    const pending=queue.filter(q=>q.status==='ready_for_approval'&&!q.review_required&&!q.stale).length;
    const previewRow=item=>{
      const p=item.preview, groups=reviewIssues(item.issues);
      return `<tr><td>${icon('doc')}<strong>${e(item.source_name||item.supplier)}</strong>${item.source_name&&item.supplier!==item.source_name?`<small>${e(item.supplier)}</small>`:''}</td>
        <td>${e(p.Origin_City||"—")} → ${e(p.Destination_City||"—")}</td>
        <td>${e([p.Currency,p.Quoted_Price,p.Pricing_Basis].filter(v=>v!=null).join(" ")||"—")}</td>
        <td>${groups.map(g=>pill(g.items.length+' '+g.short,g.tone)).join('')}
        ${groups.length?`<details><summary>Show details</summary>${groups.map(g=>`<p>${e(g.items.join(', '))}</p>`).join('')}</details>`:''}
        <a class="btn btn-outline" href="${link(item)}">View quote</a></td></tr>`;
    };
    frame(`<div class="vr approvals">
      <nav><a href="#/quotations">Quotations</a> / Approvals</nav>
      <header><div><h1>Approvals</h1><p>Resolve exceptions, check sources and import approved quotations.</p></div>
        <div class="vr-tags">${pill(pending+' Pending approval','warn')}${pill(count('needs_information')+' Needs information','info')}${pill(queue.filter(q=>q.review_required).length+' Awaiting review','muted')}${count('approved')?pill(count('approved')+' Approved','good'):''}</div>
      </header>
      <div class="vr-columns">
      <div class="vr-stack">
        <section class="card"><h2>Provisional comparison · excluded from ranking <button type="button" data-reviewer-allowed class="vr-info" aria-label="Why excluded?" aria-expanded="false">${icon('info')}</button></h2>
          <p>These offers have unresolved exceptions.</p><p id="vr-help" hidden>Resolve missing or conflicting fields, then approve and import each quotation before ranking.</p>
          ${previews.length?`<div class="vr-scroll"><table class="table"><thead><tr><th>Supplier</th><th>Route</th><th>Quoted rate</th><th>Open items</th></tr></thead><tbody>${previews.map(previewRow).join('')}</tbody></table></div>`:empty("No provisional offers.")}
        </section>
        ${card("Supplier RFQs",(commercial.map(d=>`<a class="link" href="#/commercial?draft=${e(d.id)}">${e(d.subject)} · ${e(d.recipient)}</a> ${badge(d.status)}`).join("")||empty("No RFQ drafts yet."))+'<a class="vr-link" href="#/commercial">+ Create RFQ draft</a>')}
      </div>
      <section class="card"><h2>Quotation checks · ${e(level)}</h2><p>Validation rules and extracted field mismatches</p>
        ${queue.map(item=>`<article class="vr-check">
          <div class="vr-tags"><a href="${link(item)}">${icon('doc')} ${e(item.source_name||item.supplier)}</a>${pill(item.status.replaceAll('_',' '),'info')}</div>
          ${reviewGroups(reviewIssues(item.issues))}
          <form class="fieldset" data-reviewer-allowed data-record="${e(item.id)}">${next(item)}</form>
        </article>`).join('')||empty("No quotation checks pending.")}
      </section>
      <section class="card"><h2>Correspondence</h2><p>Clarifications and supplier communication</p>
        ${drafts.map(d=>`<article class="vr-check"><a href="#/email-draft/${e(d.id)}">${e(d.subject)}</a> ${emailDraftStatusMarkup(d,e)}</article>`).join("")||`<div class="vr-empty">${icon('mail')}<strong>No clarification drafts awaiting review.</strong><p>Drafts are automatically prepared when source discrepancies are found.</p>
          <a class="btn btn-outline" href="#/inbox?compose=clarification">+ Create clarification draft</a></div>`}
      </section></div></div>`);
    const info=document.querySelector('.vr-info');
    info.onclick=()=>{const help=document.getElementById('vr-help');help.hidden=!help.hidden;info.setAttribute('aria-expanded',String(!help.hidden));};
    for (const form of document.querySelectorAll("[data-record]")) form.onsubmit = event => {
      event.preventDefault();
      const button = event.submitter, id = form.dataset.record;
      run(button, async () => {
        await request(button.value==="override" ? "/api/company/exceptions/"+id : button.value==="check" ? "/api/company/reviews/"+id : "/api/destination-proposals/"+id+"/"+button.value, Object.fromEntries(new FormData(form)));
        await desk();
        document.getElementById("workspace-notice").textContent = "Review saved.";
      });
    };
  }
  return {desk,card,empty,badge,action};
})();

function downloadRows(filename,rows){
  const cell=value=>{
    const text=String(value??'');
    return '"'+(/^\s*[=+@-]/.test(text)?"'":"")+text.replaceAll('"','""')+'"';
  };
  const url=URL.createObjectURL(new Blob(['\ufeff'+rows.map(row=>row.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
  const a=document.createElement('a');
  a.href=url;a.download=filename;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}

CompanyPages.performance = async function () {
  const t = FreightLocale.text;
  const {e, frame, request, run} = WorkspacePages, {card,empty} = CompanyPages;
  const query = new URLSearchParams(location.hash.split("?")[1]);
  const data = await request("/api/company/performance?"+query);
  const {header,icon,pill}=Operations;
  const filter = (field,values) => `<label class="grid gap-2"><span class="op-line">${icon(field==="route"?"pin":"globe")}${field==="route"?"Route":"Country"}</span> <select class="select w-full" name="${field}"><option value="">All</option>
    ${values.map(v=>`<option ${v===query.get(field)?"selected":""}>${e(v)}</option>`).join("")}</select></label>`;
  const metrics = ["Completeness","Relative price","Reply speed","Consistency","Clarification efficiency"];
  const suppliers = data.suppliers.map(s=>`<details class="collapse collapse-arrow card-border">
    <summary class="collapse-title">${icon('supplier')} ${e(s.name)} ${s.score===null?pill(t("Insufficient data"),"amber"):pill(e(s.score)+" / 100 · "+e(s.coverage)+"% "+t("coverage"))}<p>${t("quotation count")} ${s.history.length}</p></summary>
    <div class="collapse-content">
      ${s.score===null?"":`<button class="btn btn-sm btn-outline" data-reviewer-allowed data-explain="${e(s.supplier_id)}">Explain score</button><div role="status"></div>`}
      <ul class="list">${Object.values(s.metrics).map((m,index)=>`<li class="list-row">${t(metrics[index])} · ${e(m.value??"—")} · ${m.samples} ${t("observations")}</li>`).join("")}</ul>
      ${Object.entries(s.omissions).map(([k,n])=>`<p>${e(k.replaceAll("_"," "))} missing in ${n} of ${s.history.length} quotations.</p>`).join("")}
      <ul class="list">${s.history.map(q=>`<li class="list-row"><div class="list-col-grow"><a href="#/proposals/${e(q.id)}" class="link">${e(q.reference||q.date)} · ${e(q.route)}</a>
      <p>${e(q.date)} · ${e([q.currency,q.amount,q.basis].filter(Boolean).join(" "))} · ${t("Replies")} ${q.rounds}</p>
      ${q.omitted.length?empty("Missing · "+q.omitted.join(", ").replaceAll("_"," ")):""}</div></li>`).join("")}</ul>
    </div></details>`).join("");
  frame(`<div class="ops procurement">
    ${header("Suppliers / Supplier history","Supplier history "+icon("info"),
      `<button class="btn btn-outline" id="report">${icon('download')}Export report</button><button class="btn btn-outline" id="score-settings">${icon('gear')}Score settings</button>`,
      "<p>Quotation quality and pricing across comparable requests.</p>")}
    <div class="proc-columns history-columns">
    <section class="card op-card"><h3 class="proc-title">${icon("calendar")}Last 365 days ${pill('Active filter')}</h3>
      <form class="fieldset gap-3" id="scope" data-reviewer-allowed>${filter("country",data.countries)}${filter("route",data.routes)}</form>
      <div class="proc-info">${icon('info')}<span>Only imported offers from verified suppliers count. Each metric needs three observations. Scores use available weights with at least 80% coverage. Select a supplier to inspect the evidence.</span></div>
      ${suppliers||empty("No quotation history in this scope.")}</section>
    <section class="card op-card"><div class="op-between proc-title"><h3>${icon('chart')}How scores work</h3>${pill("Weight distribution: 100% total")}</div>
    <p>We measure complete fields at intake, lowest confirmed cost divided by offer cost, reply speed over 48 hours, conflict-free extraction and the number of clarification rounds. These scores describe quotations only.</p>
    <form id="weights" class="proc-form">${data.weights.map((w,i)=>`<div><label for="metric-${i}">${metrics[i]} (%)</label>
      <div class="weight-pair"><input class="input" id="metric-${i}" name="weight" value="${w}" required type="number" min="0" max="100">
      <input type="range" aria-label="${metrics[i]} slider" min="0" max="100" value="${w}"><output>${w}%</output></div></div>`).join("")}
      <div class="op-between proc-wide op-inset" id="weight-total" aria-live="polite"></div>
      <button class="btn btn-primary proc-wide">${icon('check')}Save weights</button></form></section></div></div>`);
  const weightsForm=document.querySelector('#weights');
  const update=()=>{
    const sum=new FormData(weightsForm).getAll("weight").reduce((a,b)=>a+Number(b),0);
    document.querySelector('#weight-total').innerHTML=`<strong>Total Weight: ${sum}%</strong>${pill(sum===100?"100% allocated":"Allocate exactly 100%",sum===100?"":"amber")}`;
    weightsForm.querySelector("button").disabled=sum!==100||!weightsForm.checkValidity();
  };
  weightsForm.oninput=({target})=>{
    const pair=target.closest('.weight-pair');
    pair.querySelectorAll('input').forEach(el=>{if(el!==target)el.value=target.value});
    pair.querySelector('output').textContent=target.value+'%';update();
  };
  update();
  document.querySelector('#score-settings').onclick=()=>weightsForm.querySelector('input').focus();
  document.querySelector('#report').onclick=()=>downloadRows("supplier-history.csv",[
    ["Supplier","Score","Coverage",...metrics,"Reference","Route","Date","Currency","Amount","Basis","Replies","Missing"],
    ...data.suppliers.flatMap(s=>s.history.map(q=>[s.name,s.score,s.coverage,...Object.values(s.metrics).map(m=>m.value),q.reference,q.route,q.date,q.currency,q.amount,q.basis,q.rounds,q.omitted.join(", ")]))]);
  for(const button of document.querySelectorAll("[data-explain]")){
    button.onclick=()=>run(button, async()=>{
      const output=button.nextElementSibling;
      output.textContent=t("Preparing explanation…");
      const response=await request("/api/company/performance/explain",{
        supplier_id:button.dataset.explain, country:query.get("country")||"", route:query.get("route")||""});
      output.textContent=[response.source,...response.lines].join(" · ");
    });
  }
  document.querySelector("#scope").onchange = event => {location.hash="#/performance?"+new URLSearchParams(new FormData(event.currentTarget));};
  document.querySelector("#weights").onsubmit = event => {
    event.preventDefault();
    const weights = new FormData(event.currentTarget).getAll("weight").map(Number);
    run(event.submitter, async () => {await request("/api/company/performance",{weights}); await CompanyPages.performance();});
  };
};

CompanyPages.commercial = async function () {
  const t = FreightLocale.text;
  const {e,frame,request,run} = WorkspacePages, {card,empty,badge} = CompanyPages;
  const path = "/api/company/commercial";
  const data = await request(path);
  const button = (name,key) => `<button data-reviewer-allowed class="btn btn-sm ${key==="approve"?"btn-primary":"btn-outline"}" value="${key}">${name}</button>`;
  const {header,icon,pill}=Operations;
  const field=(name,label,symbol,optional=false)=>`<div class="op-field ${optional?'proc-wide':''}"><label for="brief-${name}">${icon(symbol)}${label}</label>
    <input class="input" id="brief-${name}" name="${name}" maxlength="120" ${optional?"":"required"} ${name==="mode"?'list="modes"':''}></div>`;
  const draft = d => `<details class="collapse collapse-arrow card-border">
    <summary class="collapse-title">${badge(d.status)} ${e(d.subject)} · ${e(d.recipient)}</summary>
    <div class="collapse-content">
      ${d.generation?badge(d.generation):""}
      <form class="fieldset gap-3" data-reviewer-allowed data-document="${e(d.id)}">
        <label class="grid gap-2">Message<textarea class="textarea w-full" name="body" rows="8" required>${e(d.body)}</textarea></label>
        ${!data.simulate || ["simulated","rejected"].includes(d.status)?"":`<div class="card-actions">
        ${button("Save changes","edit")}${button("Reject","reject")}
        ${data.simulate?(d.status==="approved"?button("Simulate delivery","simulate"):button("Approve","approve")):""}</div>`}
      </form></div></details>`;
  frame(`<div class="ops procurement">
    ${header('Operations / <a href="#/requests">Freight requests</a> / Supplier RFQs','Supplier RFQs '+pill('Drafting','purple'),
      `<button class="btn btn-outline" id="rfq-history">${icon('clock')}View History</button><button class="btn btn-outline" id="export-rfq" ${data.drafts.length?'':'disabled'}>${icon('download')}Export Drafts</button>`,
      "<p>Prepare individual drafts for human review.</p>")}
    <div class="proc-columns">
    <section class="card op-card"><h3>${icon('edit')}Request for quotation</h3>
      <form id="extract" class="op-field" data-reviewer-allowed>
      <label for="brief">${icon('sparkle')}Describe a shipment</label><textarea id="brief" name="text" class="textarea" rows="3" required placeholder="Describe the route, cargo, quantity and transport mode"></textarea>
      <button class="btn btn-outline proc-soft" value="extract">${icon('sparkle')}Extract shipment details</button></form>
      <form class="proc-form" id="rfq" data-reviewer-allowed>
      ${field("reference","RFQ reference","hash")}${field("origin","Origin city","pin")}${field("destination","Destination city","pin")}
      ${field("mode","Transport mode","box")}<datalist id="modes">${['Air','Ocean','Rail','Road'].map(m=>`<option value="${m}"></option>`).join('')}</datalist>
      ${field("quantity","Quantity with units","hash")}${field("cargo","Cargo","box")}${field("deadline","Delivery requirement (optional)","calendar",true)}
      <p class="proc-wide">Creates a request and separate drafts for approved or preferred contacts matching the route and mode. No messages leave this workspace.</p>
      <button class="btn btn-primary proc-wide" value="rfq">${icon('doc')}Prepare RFQ drafts</button></form></section>
    <section class="card op-card"><h3>${icon('mail')}Supplier draft preview</h3>
      <div id="rfq-preview" class="op-inset"></div>
      <h3 class="proc-title" id="rfq-log" tabindex="-1">${icon("clock")}Draft history ${pill(data.drafts.length)}</h3>
      ${data.drafts.map(draft).join("")||empty("No RFQ drafts yet.")}</section></div></div>`);
  const rfq=document.querySelector("#rfq");
  function preview(){
    const v=Object.fromEntries(new FormData(rfq));
    const lang=document.documentElement.lang;
    if(lang==='az'||lang==='ru'){
      const az=lang==='az';
      document.querySelector('#rfq-preview').textContent=[
        `RFQ: ${v.reference||'…'}`,'',
        az?'Daşıma üçün qiymət təklifi göndərin.':'Просим рассчитать стоимость перевозки.',
        `${v.origin||'…'} → ${v.destination||'…'} · ${v.mode||'…'} · ${v.quantity||'…'} · ${v.cargo||'…'}`,
        v.deadline?(az?'Çatdırılma tələbi: ':'Требования к доставке: ')+v.deadline:'',
        az?'Valyutanı, tarif vahidini, yanacaq və digər əlavələri, müddəti, ödəniş şərtlərini və son tarixi qeyd edin. Cavabda RFQ sətrini təkrarlayın.':'Укажите валюту, единицу тарификации, топливный и прочие сборы, срок перевозки, условия оплаты и срок действия ставки. В ответе повторите строку RFQ.'
      ].join('\n');
      return;
    }
    document.querySelector('#rfq-preview').textContent=`RFQ: ${v.reference||'…'}\n\nPlease quote ${v.mode||'…'} freight from ${v.origin||'…'} to ${v.destination||'…'} for ${v.quantity||'…'} of ${v.cargo||'…'}.${v.deadline?'\nDelivery requirement: '+v.deadline:''}\n\nInclude currency, rate basis, fuel and additional charges, transit time, payment terms and validity. Please repeat the RFQ reference in your reply.`;
  }
  preview();rfq.oninput=preview;
  document.querySelector('#rfq-history').onclick=()=>document.querySelector('#rfq-log').focus();
  document.querySelector('#export-rfq').onclick=()=>downloadRows("supplier-rfqs.csv",[
    ["Subject","Recipient","Status","Revision","Message"],...data.drafts.map(d=>[d.subject,d.recipient,d.status,d.revision,d.body])]);
  const requested = new URLSearchParams(location.hash.split("?")[1]).get("draft");
  const active = [...document.querySelectorAll("[data-document]")].find(form=>form.dataset.document===requested);
  if(active){
    active.closest("details").open=true;
    active.closest("details").scrollIntoView({block:"center"});
  }
  for (const form of document.querySelectorAll("#view form")) form.onsubmit = event => {
    event.preventDefault();
    const submit = event.submitter, action = submit.value;
    const values = Object.fromEntries(new FormData(form));
    run(submit,async()=>{
      const notice = message=>document.getElementById("workspace-notice").textContent=message;
      notice("Preparing…");
      if(action==="extract"){
        const result = await request(path+"/extract",values);
        for(const input of document.querySelectorAll("#rfq input:not([name=reference])")) if(result.fields[input.name]) input.value=result.fields[input.name];
        preview();
        notice(result.unavailable?"Model unavailable. Enter the shipment manually.":result.missing.length?"Please provide "+result.missing.join(", "):"Check the extracted details and add a reference.");
        return;
      }
      if(form.dataset.document){
        const d=data.drafts.find(row=>row.id===form.dataset.document);
        if(action!=="edit" && values.body!==d.body) throw Error("Save the edited message before continuing.");
        await request(path+"/"+d.id,{action,revision:d.revision,body:values.body});
      } else await request(path+"/rfq",values);
      await CompanyPages.commercial();
      notice(action==="simulate"?"Simulated locally. No email was sent.":"Saved. Review the drafts below.");
      document.querySelector("[data-document]")?.closest("details")?.scrollIntoView({block:"center"});
    });
  };
};
