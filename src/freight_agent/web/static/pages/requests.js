window.FreightRequestsPage = async function () {
  const {e, request, frame, run} = WorkspacePages;
  const offers = await request("/api/comparison/supplier-master");
  const date = new URLSearchParams(location.hash.split("?")[1]).get("arrival");
  const availableDates = [...new Set(offers.quotes.map(quote => quote.Quotation_Received_Date?.slice(0,10))
    .filter(value => /^\d{4}-\d{2}-\d{2}$/.test(value || "")))].sort().reverse();
  const selected = availableDates.includes(date) ? date : availableDates[0] || localDate();
  const decisionsPath = "/api/comparison/decisions?arrival_date=" + encodeURIComponent(selected);
  const result = await request(decisionsPath);
  const form = (name, content) => `<section class="card card-border"><div class="card-body">
    <h2 class="card-title">${name}</h2>${content}</div></section>`;
  const requestChoices = result.shipments.map(item => `<option value="${e(item.id)}">${e(item.label)}</option>`).join("");
  const replyOffers=new Map(offers.quotes.filter(q=>q.supplier_reply?.rfq).map(q=>[q.Quotation_ID,q]));
  const assignment = (offer, previous = "") => requestChoices ? `
      <form class="fieldset gap-3" data-link-proposal="${e(offer.proposal_id)}" data-previous="${e(previous)}">
        <label class="grid gap-2">Freight request<select class="select w-full" name="shipment_id" required>
          <option value="">Choose an open request</option>${requestChoices}</select></label>
        <button class="btn btn-outline" type="submit">${previous?"Move offer":"Confirm link"}</button>
      </form>` : "";
  const offerLabel = offer => [offer.supplier || "Unknown supplier", offer.reference || "Unreferenced offer"].join(" · ");
  const {icon,pill,header}=Operations;
  const shipments=result.shipments.map(s=>({...s,...result.request_details[s.id],
    group:result.groups.find(g=>g.shipment_id===s.id)}));
  const prefix="RFQ-"+localDate().slice(0,4)+"-";
  const references=new Set(shipments.map(s=>s.reference));
  const generate=()=>{
    let n=1;
    while(references.has(prefix+String(n).padStart(3,"0"))) n++;
    return prefix+String(n).padStart(3,"0");
  };
  const field=(key,label,placeholder,symbol)=>`<div class="op-field">
    <div class="op-between"><label for="rfq-${key}">${icon(symbol)}${label}</label>
    ${key==="reference"?'<button type="button" class="link" data-generate>Auto-generate</button>':""}</div>
    <input class="input" id="rfq-${key}" name="${key}" required maxlength="120" placeholder="${placeholder}" aria-describedby="${key}-error">
    <small id="${key}-error"></small></div>`;
  const count=shipments.length;
  frame(`<div class="ops op-requests">
    ${header("Logistics / Freight requests","Freight requests "+pill(count+(count===1?" request":" requests")),
      `<a class="btn btn-primary" href="#/commercial">${icon("mail")}Prepare supplier RFQs</a><button class="btn" data-help>${icon("book")}View documentation</button><button class="btn" data-export ${count?"":"disabled"}>${icon("download")}Export data</button>`,
      "<p>Group supplier offers using a shared request reference.</p>")}
    <dialog class="modal" id="rfq-help"><div class="modal-box"><h3>How to group offers</h3>
      <p>Create a request for each shipment. Copy its reference and ask each supplier to include a separate line in their reply, for example <code>RFQ: ${generate()}</code>.</p>
      <p>After import, check unmatched offers by arrival date below. Confirm the route and cargo before linking. Use Compare by request to review the offers.</p>
      <div class="modal-action"><form method="dialog"><button class="btn">Close</button></form></div></div></dialog>
    <div class="op-requests-grid">
    <section class="card op-card op-create">
      <h3>${icon("box")}Create freight request</h3>
      <p class="op-tip">Share the request reference with suppliers. Ask them to include it on its own line as <code>RFQ: reference</code>.</p>
      <form id="request-create" novalidate>
        ${field("reference","Request reference","RFQ reference","hash")}
        ${field("origin","Origin city","City or port, e.g. Shanghai","pin")}
        ${field("destination","Destination city","City or port, e.g. Rotterdam","pin")}
        <div class="op-field"><label for="rfq-cargo">${icon("box")}Cargo description</label>
          <textarea class="textarea" id="rfq-cargo" name="cargo_description" required maxlength="120" aria-describedby="cargo_description-error" placeholder="Describe goods, dimensions, weight and special handling…"></textarea>
          <small id="cargo_description-error"></small></div>
        <button class="btn btn-primary" type="submit">${icon("plus")}Create request</button>
      </form>
    </section>
    <section class="card op-card op-list">
      <h3>Requests ${pill(count)}</h3>
      ${count?`<ul>${shipments.map((s,i)=>`<li>
        <div class="op-between"><div class="op-line"><code>${e(s.reference)}</code><button class="btn" data-copy="${i}" aria-label="Copy reference ${e(s.reference)}">${icon("copy")}</button></div>
        ${pill(s.group?.assignment_locked?"Decision recorded":s.group?"Offers linked":"Open",s.group?"green":"")}</div>
        <strong>${e(s.origin)} → ${e(s.destination)}</strong><p>${e(s.cargo)}</p>
        <div class="op-between">${pill((s.group?.offers.length||0)+(s.group?.offers.length===1?" offer · ":" offers · ")+e(selected))}
        <a href="#/comparison?shipment=${encodeURIComponent(s.id)}&arrival=${encodeURIComponent(selected)}" class="link link-primary">Compare by request</a></div>
      </li>`).join("")}</ul>`:`<div class="op-empty">
        <svg viewBox="0 0 140 118" width="140" height="118" aria-hidden="true" fill="none" stroke="#948fb5" stroke-linejoin="round">
          <path fill="#f3f2fd" stroke="none" d="M12 82l51-29 66 33-49 30zM9 29l43-22 49 23-41 26L9 45Z"/>
          <path stroke-dasharray="3 3" d="M41 104C-3 104-8 83 37 70M105 54Q160 29 108 21"/>
          <circle cx="41" cy="104" r="3" fill="#dbd5fa"/><circle cx="108" cy="21" r="3" fill="#dbd5fa"/>
          <path fill="#fff" d="M30 36l39-24 39 21v46L70 104 30 80z"/><path fill="#e4e4f9" d="M70 57l38-24v46l-38 25z"/>
          <path d="M30 36l40 21v47M77 60v33m7-37v33m7-37v33m7-37v33M38 76l12 6m5-1v-9l-3 2m3-2 3 5"/>
          <path fill="#d2d4ea" d="M46 45l39-24 8 4-39 24v13l-8-4Z"/>
        </svg>
        <div><h3>No freight requests yet</h3><p>Create your first request to group supplier offers under one RFQ reference.</p>
        <button class="btn" data-start>${icon("plus")}Create request</button></div></div>`}
    </section></div>
    <div class="op-links">

    ${form("Offers needing a request", `<label class="grid gap-2">Quotation arrival date
      <select class="select w-full" id="request-arrival">${(availableDates.length?availableDates:[selected]).map(value =>
        `<option ${value===selected?"selected":""}>${e(value)}</option>`).join("")}</select></label>
      ${result.unlinked.length ? result.unlinked.map(offer => `<article class="card card-border"><div class="card-body">
        <strong>${e(offerLabel(offer))}</strong>
        ${replyOffers.has(offer.id)?`<p>${e(replyOffers.get(offer.id).supplier_reply.rfq)}</p>
        <button class="btn btn-sm btn-outline" type="button" data-use-reply="${e(offer.id)}">${({ru:'Заполнить из ответа',az:'Cavaba əsasən doldur'})[document.documentElement.lang]||'Fill from reply'}</button>`:''}
        ${offer.request_attention ? `<p>${e(offer.request_attention)}</p>` : ""}
        <a class="link" href="#/proposals/${encodeURIComponent(offer.proposal_id)}">Review source and fields</a>
        ${assignment(offer)}</div></article>`).join(""):"<p>There are no unlinked imported offers on this date.</p>"}`)}
    ${result.groups.length ? form("Assigned offers", result.groups.map(group => `
      <details class="collapse collapse-arrow border border-base-300">
        <summary class="collapse-title">${e(result.shipments.find(item=>item.id===group.shipment_id)?.label || group.route)}
          · ${group.offers.length} offer(s)</summary>
        <div class="collapse-content">
          ${group.assignment_locked ? '<p>A comparison decision has been recorded for these offers.</p>' : ""}
          <ul class="list">${group.offers.map(offer=>`<li class="list-row">
            <div class="list-col-grow">
              <a class="link" href="#/proposals/${encodeURIComponent(offer.proposal_id)}">${e(offerLabel(offer))}</a>
              ${group.assignment_locked ? "" : assignment(offer, group.shipment_id)}
            </div>
          </li>`).join("")}</ul>
        </div>
      </details>`).join("")) : ""}
    </div></div>`);
  document.getElementById("request-arrival").onchange = event => {
    location.hash = "#/requests?arrival=" + encodeURIComponent(event.target.value);
  };
  const create = document.getElementById("request-create");
  const root=create.closest(".ops");
  const ref=create.elements.reference;
  ref.defaultValue=ref.value=generate();
  root.querySelector("[data-generate]").onclick=()=>{
    ref.defaultValue=ref.value=generate();
    ref.dispatchEvent(new Event("input",{bubbles:true}));
    ref.select();
  };
  document.querySelectorAll("[data-use-reply]").forEach(button=>button.onclick=()=>{
    const q=replyOffers.get(button.dataset.useReply);
    const existing=shipments.find(s=>s.reference===q.supplier_reply.rfq);
    if(existing){
      const choice=button.closest("article").querySelector("[name=shipment_id]");
      if(choice){choice.value=existing.id;choice.focus();}
      return;
    }
    ref.value=q.supplier_reply.rfq;
    create.elements.origin.value=q.Origin_City||"";
    create.elements.destination.value=q.Destination_City||"";
    create.elements.cargo_description.value=q.Cargo_Type||"";
    ref.focus();
    ref.dispatchEvent(new Event("input",{bubbles:true}));
  });
  root.querySelector("[data-help]").onclick=()=>root.querySelector("dialog").showModal();
  root.querySelector("[data-start]")?.addEventListener("click",()=>create.elements.origin.focus());
  for (const button of root.querySelectorAll("[data-copy]")) button.onclick=async()=>{
    const text=shipments[button.dataset.copy].reference;
    try {
      await navigator.clipboard.writeText(text);
      button.textContent="Copied!";
      setTimeout(()=>button.innerHTML=icon("copy"),1500);
    } catch { window.prompt("Copy reference", text); }
  };
  root.querySelector("[data-export]").onclick=()=>{
    const rows=[["Reference","Origin","Destination","Cargo","Arrival filter","Linked offers on date"],
      ...shipments.map(s=>[s.reference,s.origin,s.destination,s.cargo,selected,s.group?.offers.length||0])];
    const csv=rows.map(row=>row.map(value=>{
      const raw=String(value??"");
      return '"'+(/^\s*[=+@-]/.test(raw)?"'":"")+raw.replaceAll('"','""')+'"';
    }).join(",")).join("\r\n");
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob(["\uFEFF",csv],{type:"text/csv;charset=utf-8"}));
    a.download="freight-requests-"+selected+".csv";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
  function error(field,text) {
    field.setAttribute("aria-invalid",String(Boolean(text)));
    document.getElementById(field.name+"-error").textContent=text;
  }
  create.oninput=event=>error(event.target,"");
  create.onsubmit = event => {
    event.preventDefault();
    for(const field of create.querySelectorAll("[required]")){
      const value=field.value.trim();
      error(field,!value?"This field is required.":field===ref&&references.has(value)?"Use a unique request reference.":"");
    }
    const invalid=create.querySelector('[aria-invalid="true"]');
    if(invalid){invalid.focus();return;}
    run(event.submitter, async () => {
      await request(decisionsPath, {action:"create_shipment", ...Object.fromEntries(new FormData(create))});
      await window.FreightRequestsPage();
    });
  };
  for (const link of document.querySelectorAll("[data-link-proposal]")) link.onsubmit = event => {
    event.preventDefault();
    run(event.submitter, async () => {
      const previous = link.dataset.previous;
      await request(decisionsPath, {action:previous?"reassign":"link", proposal_id:link.dataset.linkProposal,
        previous_shipment_id:previous || undefined, shipment_id:new FormData(link).get("shipment_id")});
      await window.FreightRequestsPage();
    });
  };

  function localDate() {
    return new Date().toLocaleDateString("sv-SE", {timeZone:window.freightSession?.timezone || "UTC"});
  }
};
