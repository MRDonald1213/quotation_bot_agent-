"use strict";

window.FreightLocale.start("en");
const root = document.getElementById("demo-view");
const notice = document.getElementById("demo-error");
const e = value => String(value ?? "").replace(/[&<>"']/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const t = FreightLocale.text;
const money = value => value===null ? t("Unconfirmed") : "USD "+new Intl.NumberFormat("en-US").format(value);
const steps = ["review","approved","simulated_sent","reply_received","accepted"];
const instructions = {
  review:"Supplier B has the lowest quoted rate. Before it can be ranked by total cost, review the draft asking about destination fees.",
  approved:"You approved the draft. Simulate sending it to the supplier.",
  simulated_sent:"The draft was sent in the simulation. Apply the sample supplier reply.",
  reply_received:"Supplier C has the lowest confirmed total. Review the revised prices and confirm your choice.",
  accepted:"Your simulated choice is recorded. Download the internal report or reset the walkthrough.",
};
const actions = {
  review:["approve","Approve draft"],approved:["send","Simulate sending"],simulated_sent:["reply","Apply simulated reply"],
};

async function request(body, path="") {
  const response=await fetch("/api/guided-demo"+path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
  const data=await response.json();
  if(!response.ok)throw Error(data.error || data.detail || "The demo could not load. Refresh to retry.");
  return data;
}

function render(data) {
  const current=steps.indexOf(data.stage);
  const choice=data.rows.find(row=>row.id===data.selected);
  const recommended=data.rows.find(row=>row.id===data.recommended);
  root.innerHTML=`
    <div class="stats stats-horizontal my-4 w-full border border-base-300 bg-base-100" aria-label="Demo quotation figures">
      ${[["Offers",data.metrics.offers],["Confirmed totals",data.metrics.confirmed_totals],
        ["Awaiting reply",data.metrics.needs_clarification]].map(([label,value])=>`
        <div class="stat min-w-0 px-3 sm:px-6"><div class="stat-title whitespace-normal">${e(label)}</div><div class="stat-value">${e(value)}</div></div>`).join("")}
    </div>
    <section class="card card-border my-4 bg-base-100"><div class="card-body">
      <h2 class="card-title">${e(data.route)}</h2><p>${e(data.reference)} · ${e(data.basis)}</p>
      <ul class="steps steps-vertical sm:steps-horizontal w-full" aria-label="Demo progress">${["Review","Approve","Send","Reply","Select"].map((label,index)=>
        `<li class="step min-w-0 ${index<=current?"step-primary":""}" ${index===current?'aria-current="step"':""}>${label}</li>`).join("")}</ul>
      <p role="status">${instructions[data.stage]}</p>
      <details class="collapse collapse-arrow"><summary class="collapse-title">Source quotations · simulated inbox</summary>
      <div class="collapse-content">${data.rows.map(r=>`<article class="card card-border"><div class="card-body">
        <strong>${e(r.supplier)} · ${e(r.id)}-${e(r.rate)}</strong>
        <p>Guangzhou → Baku · ${t("Ocean")} · ${money(r.rate)} / 40HC · ${e(r.days)} ${t("days")} · Net 30.</p>
        <p>${r.id==="B"?"Destination handling to be advised.":"Destination handling included."}</p></div></article>`).join("")}</div></details>
      <ul class="list sm:hidden" aria-label="Supplier offers">
        ${data.rows.map(row=>`<li class="list-row"><div class="list-col-grow">
          <strong>${e(row.supplier)}</strong>
          <p>${t("Quoted rate")} · ${money(row.rate)}</p>
          <p>${t("Destination fee")} · ${row.fee===null?t("Unknown"):money(row.fee)}</p>
          <p>${t("Confirmed total")} · <strong>${money(row.total)}</strong></p>
        </div></li>`).join("")}
      </ul>
      <div class="hidden overflow-x-auto sm:block" tabindex="0" role="region" aria-label="Supplier offers">
        <table class="table"><thead><tr><th>Supplier</th><th>Quoted rate</th><th>Destination fee</th><th>Confirmed total</th></tr></thead>
        <tbody>${data.rows.map(row=>`<tr><th scope="row">${e(row.supplier)}</th>
          <td>${money(row.rate)}</td><td>${row.fee===null?t("Unknown"):money(row.fee)}</td><td>${money(row.total)}</td></tr>`).join("")}</tbody></table>
      </div>
      <p class="alert alert-vertical sm:alert-horizontal alert-soft alert-info"><strong>Lowest confirmed total</strong><span>${e(recommended.supplier)} · ${money(recommended.total)}</span></p>
      <details class="collapse collapse-arrow"><summary class="collapse-title">Supplier profiles</summary>
        <div class="collapse-content">
          <ul class="list">${data.history.map(row=>`<li class="list-row"><div class="list-col-grow">
            <strong>${e(row.supplier)} · ${e(row.score)} / 100</strong>
            <p>Three fictional earlier requests · Guangzhou to Baku · per 40HC</p>
            ${row.rows.map(r=>`<p>${e(r.reference)} · ${money(r.amount)} · ${t("Reply in")} ${e(r.hours)} ${t("hours")} · ${r.completeness===100?t("Complete"):t("Destination fee missing")}</p>`).join("")}
          </div></li>`).join("")}</ul>
        </div></details>
    </div></section>
    <section class="card card-border my-4 bg-base-100"><div class="card-body">
      <h2 class="card-title">${current<3?"Clarification draft":current===3?"Supplier reply and recommendation":"Decision recorded"}</h2>
      ${current<3?`<p>${t("To")} · rates@silk-road.example.test</p><p>${t("Subject")} · Destination handling on quotation B-2200</p><blockquote>${e(data.draft)}</blockquote>`:
        `<blockquote>${e(data.reply)}</blockquote><p>${t("Supplier C costs less than supplier B by")} ${money(data.difference)}.</p>`}
      ${actions[data.stage]?`<button type="button" class="btn btn-primary" data-action="${actions[data.stage][0]}">${actions[data.stage][1]}</button>`:""}
      ${data.stage==="reply_received"?`<form id="demo-selection" class="fieldset gap-3 [&_label]:grid [&_label]:gap-2"><label>Supplier to select
        <select class="select select-bordered w-full" name="offer" required><option value="">Choose an offer</option>
        ${data.rows.map(row=>`<option value="${e(row.id)}">${e(row.supplier)} · ${money(row.total)}</option>`).join("")}</select></label>
        <button class="btn btn-primary" type="submit">Confirm simulated selection</button></form>`:""}
      ${choice?`<p><strong>${e(choice.supplier)}</strong> · ${money(choice.total)}</p><div class="card-actions gap-2">
        <a class="btn btn-primary" href="/api/guided-demo/export/pdf">Download PDF</a>
        <a class="btn btn-outline" href="/api/guided-demo/export/xlsx">Download Excel</a></div>`:""}
      <div class="card-actions gap-2"><button class="btn btn-ghost" type="button" data-action="reset">Reset Demo</button></div>
    </div></section>`;
}

async function advance(button, action, offer) {
  if(button.disabled)return;
  button.disabled=true;
  notice.hidden=true;
  try {
    render(await request({action,offer}));
    const status=root.querySelector('[role="status"]');
    status.tabIndex=-1;
    status.focus();
  } catch(error) {
    notice.textContent=error.message;
    notice.hidden=false;
    button.disabled=false;
  }
}

root.addEventListener("click",event=>{
  const button=event.target.closest("[data-action]");
  if(button)void advance(button,button.dataset.action);
});
root.addEventListener("submit",async event=>{
  event.preventDefault();
  const form=event.target;
  if(form.id==="demo-selection"){
    await advance(event.submitter,"accept",new FormData(form).get("offer"));
  }
});
request().then(render).catch(error=>{ notice.textContent=error.message;notice.hidden=false; });

// The archive loads independently and cannot advance the guided decision.
const archive = document.getElementById("demo-archive");
document.getElementById("archive-toggle").addEventListener("toggle", async event => {
  if (!event.target.open || archive.querySelector("select")) return;
  archive.textContent=t("Loading…");
  try {
    const {requests}=await request(null,"/archive");
    archive.innerHTML=`<label class="fieldset">${t("Freight requests")}
      <select class="select w-full">${requests.map(r=>`<option value="${e(r.reference)}">${e(r.reference)} · ${e(r.route)} · ${e(r.received)}</option>`).join("")}</select>
      </label><div class="grid gap-3"></div>`;
    const picker=archive.querySelector("select");
    const reasons={expired:"Expired",duplicate:"Duplicate",unknown_supplier:"Unknown supplier",currency:"Other currency",conflict:"Conflicting information"};
    picker.onchange=()=>{
      const item=requests.find(r=>r.reference===picker.value);
      const label=item.recommended?t("Lowest confirmed total")+" · "+e(item.recommended):t("Awaiting clarification");
      archive.querySelector("div").innerHTML=`<p>${t(item.mode)} · ${e(item.currency)} / ${e(item.basis)}</p>
        <strong>${label}</strong>${item.offers.map(o=>`<article class="card card-border">
          <div class="card-body gap-2"><strong>${e(o.supplier)}</strong>
          <p>${t("Quoted rate")} · ${e(o.currency)} ${o.previous?`<del>${e(o.previous)}</del> `:""}${e(o.rate)}</p>
          <p>${t("Destination fee")} · ${o.fee===null?t("Unknown"):e(o.currency)+" "+e(o.fee)}</p>
          ${o.question?`<blockquote>${e(o.question)}</blockquote><p>${e(o.reply||t("Awaiting clarification"))}</p>`:""}
          <strong>${o.issue?t(reasons[o.issue]):o.total===null?t("Unconfirmed"):t("Confirmed total")+" · "+e(o.currency)+" "+e(o.total)}</strong></div>
          </article>`).join("")}`;
    };
    picker.onchange();
  } catch {
    archive.textContent=t("Close and reopen to retry.");
  }
});
