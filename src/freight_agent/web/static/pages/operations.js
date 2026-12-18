window.Operations = (() => {
  const paths = {
    edit:"M15 4L20 9M5 15L17 3l4 4-12 12-6 2z",chart:"M3 3v18h18M6 15l5-6 4 3 6-8",
    gear:"M9 3h6l1 3 3 1 3 5-2 2 0 4-5 3-3-2-3 2-5-3v-4l-2-2 3-5 3-1zM15 12a3 3 0 1 0-6 0 3 3 0 1 0 6 0",
    sparkle:"M10 3Q10 12 2 13Q10 13 10 22Q11 13 19 13Q11 12 10 3M19 1v7M15 5h8",
    globe:"M21 12a9 9 0 1 0-18 0 9 9 0 1 0 18 0M3 12h18M12 3q-8 9 0 18q8-9 0-18",
    info:"M21 12a9 9 0 1 0-18 0 9 9 0 1 0 18 0M12 11v6M12 7v1",
    box:"M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5M12 12v10M7 5l9 5v4",
    book:"M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
    pin:"M12 22S4 14 4 9a8 8 0 1 1 16 0c0 5-8 13-8 13ZM15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    hash:"M10 3L6 21M18 3l-4 18M4 9h17M3 15h17",plus:"M5 12h14M12 5v14",
    copy:"M8 8h12v13H8zM4 16H3V3h12v1",download:"M12 3v12m-5-5 5 5 5-5M3 15v5h18v-5",
    refresh:"M3 4v6h6M3 10a9 9 0 0 1 17-2M21 20v-6h-6m6 0a9 9 0 0 1-17 2",
    filter:"M2 4h20l-8 9v6l-4 2v-8z",clock:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l4 2",
    mail:"M2 5h20v14H2zM2 6l10 7L22 6",bell:"M5 10a7 7 0 0 1 14 0v4l2 4H3l2-4zM10 21h4",
    open:"M13 4H4v16h16v-9M15 2h7v7M22 2 11 13",doc:"M5 2h9l5 5v15H5zM14 2v6h5M9 12h6M9 16h6",
    check:"M21 12a9 9 0 1 1-5-8M8 11l4 4L22 4",calendar:"M3 5h18v16H3zM7 2v6M17 2v6M3 10h18",
    supplier:"M3 21V7l9-5 9 5v14M7 9h2m6 0h2M7 13h2m6 0h2M10 21v-4h4v4",
    database:"M3 6a9 4 0 1 0 18 0 9 4 0 1 0-18 0v12a9 4 0 0 0 18 0V6M3 12a9 4 0 0 0 18 0",
    arrow:"M3 12h18m-6-6 6 6-6 6", scan:"M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5M3 12h18"
  };
  const icon = key => `<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[key]}"/></svg>`;
  const pill = (text, tone="") => `<span class="badge op-pill ${tone}">${text}</span>`;
  const header = (trail,title,buttons,subtitle="") => `<header class="op-head"><div>
    <div class="op-crumb"><a href="#/">Dashboard</a> / ${trail}</div><h2>${title}</h2>${subtitle}</div>
    <div class="op-line">${buttons}</div></header>`;

  function activityPanel(target, initial, workDay, mailTime) {
    const {request,e} = WorkspacePages;
    let data = initial;
    const demo = !!window.freightSession?.public_demo_mode;
    target.innerHTML = header("Operations / Overview","Activity &amp; Deadlines",
      `<button class="btn" data-refresh>${icon("refresh")}Refresh</button>
       <button class="btn" data-filters aria-expanded="false" aria-controls="op-filters">${icon("filter")}Filters</button>`) +
      `<div id="op-filters" class="op-line" hidden>
        <label>Deadlines <select class="select"><option value="all">All active</option><option value="7">Within 7 days</option><option value="30">Within 30 days</option></select></label>
        <label>Recent activity <select class="select"><option value="">All events</option><option value="proposal-">Quotations</option><option value="mail-">Emails</option><option value="event-">Recorded actions</option></select></label>
       </div><p role="status" class="op-feedback"></p><div data-content></div>`;
    const filters=target.querySelector("#op-filters"), [limit,category]=filters.querySelectorAll("select");
    const notice=target.querySelector("[role=status]");
    target.querySelector("[data-filters]").onclick=event=>{
      filters.hidden=!filters.hidden;
      event.currentTarget.setAttribute("aria-expanded",String(!filters.hidden));
    };
    target.querySelector("[data-refresh]").onclick=async event=>{
      const button=event.currentTarget;
      button.disabled=true;
      notice.textContent="Refreshing…";
      try {
        const [proposals,gmail,activity]=await Promise.all([request("/api/destination-proposals"),demo?data.gmail:request("/api/gmail/status"),request("/api/notifications")]);
        data={proposals,gmail,activity};
        draw();
        notice.textContent="Updated "+mailTime(new Date().toISOString());
      } catch {notice.textContent="Refresh failed. Showing the previous results.";}
      finally {button.disabled=false;}
    };
    filters.onchange=draw;
    function draw() {
      const {gmail,proposals,activity}=data;
      const today=Date.parse(workDay(new Date()));
      const deadlines=proposals.filter(p=>!["archived","rejected","superseded"].includes(p.status))
        .map(p=>({p,date:Date.parse(p.values?.Quotation_Valid_Until?.slice(0,10))}))
        .map(item=>({...item,days:(item.date-today)/86400000}))
        .filter(item=>item.days>=0 && (limit.value==="all"||item.days<=Number(limit.value))).sort((a,b)=>a.days-b.days);
      const account=gmail.accounts?.find(a=>a.status==="connected");
      const problem=gmail.error||gmail.accounts?.some(a=>a.status==="needs_reconnect");
      const state=demo?"Demo":problem?"Needs attention":account?"Connected":"Disconnected";
      const synced=account?.last_synced_at||gmail.last_successful_sync_at;
      const events=activity.items.filter(item=>!category.value||item.id?.startsWith(category.value)).slice(0,6);
      target.querySelector("[data-content]").innerHTML=`<div class="op-pair">
        <section class="card op-card"><h3>${icon("clock")}Quotation deadlines ${pill(deadlines.length+" Active")}</h3>
        <div class="op-deadlines">${deadlines.map(({p,date,days})=>{
          const v=p.values, until=FreightLocale.dateLabel(date);
          return `<article class="op-inset"><div class="op-between">
            ${pill(icon("supplier")+e(v.Supplier_Name||p.source_name||"Quotation"),"purple")}
            <a class="op-line" href="#/proposals/${encodeURIComponent(p.id)}">View details ${icon("arrow")}</a></div>
            <strong class="op-line">${e(v.Origin_City||v.Origin_Port||"Unknown origin")} ${icon("arrow")} ${e(v.Destination_City||v.Destination_Port||"Unknown destination")} ${v.Transport_Mode?pill(e(v.Transport_Mode)):""}</strong>
            <div class="op-line">${icon("calendar")}Valid until ${e(until)} ${pill(icon("clock")+(days===0?"Expires today":days===1?"1 day left":days+" days left"),"amber")}</div></article>`;
        }).join("")||"<p>No upcoming quotation deadlines in this period.</p>"}</div></section>
        <section class="card op-card"><h3>${icon("mail")}Mailbox</h3><div class="op-inset">
        <div class="op-between"><strong class="op-line"><span class="status ${account&&!problem?"status-success":"status-neutral"}"></span>${demo?"Demo mailbox":problem?"Check connection":account?"Mailbox connected":"Mailbox disconnected"}</strong>${pill(state,account&&!problem?"green":"")}</div>
        <p>${demo?"Sample messages only.":account?e(account.email)+(synced?" · Last synced "+e(mailTime(synced)):" · No sync recorded"):problem?"Review your Gmail connection.":"Connect Gmail to receive supplier emails."}</p>
        <div class="op-line">${demo?"":'<a class="btn" href="#/supplier">Manage connection</a> or'} <a class="op-line" href="#/inbox">${icon("open")}View inbox</a></div></div></section></div>
        <section class="card op-card"><div class="op-between"><div><h3>Recent activity</h3><p>Latest email, analysis and approval events</p></div>
        <a class="btn" href="#/notifications">${icon("bell")}View notifications</a></div>
        <ol class="op-events">${events.map(item=>{
          const file=item.id?.startsWith("proposal-"),mail=item.id?.startsWith("mail-");
          const kind=file?"doc":mail?"mail":/supersed/i.test(item.title)?"refresh":/sync/i.test(item.title)?"database":/import/i.test(item.title)?"download":/extract/i.test(item.title)?"scan":"check";
          const context = ({
            "Import":"Quotation imported into the supplier directory.",
            "Approve":"Quotation approved for import.",
            "Supplier master synced":"Supplier records synchronized.",
            "Superseded after proposal reanalysis":"A newer analysis replaced this proposal.",
            "Extracted":"Quotation fields extracted from the source.",
            "Classified":"Document classification recorded.",
            "Canonical schema refreshed":"Supplier directory fields updated."
          })[item.title] || "View quotations";
          const tone=/fail|missing|attention|reject|review|could not/i.test(item.status+" "+item.title)?"amber":file||mail?"blue":kind==="refresh"?"":"green";
          return `<li><time>${e(mailTime(item.time))}</time><span class="op-marker ${tone}">${icon(kind)}</span>
          <a href="${e(item.href||"#/notifications")}"><div class="op-line"><strong translate="no">${e(FreightLocale.activityTitle(item))}</strong>${pill(e(item.status))}</div>
          <p>${e(item.diagnostic||(file?"Review extracted fields and source evidence":mail?"View supplier correspondence":context))}</p></a>
          ${file?`<a class="btn" href="${e(item.href)}">${icon("open")}Open</a>`:""}</li>`;
        }).join("")||"<li>No activity for this filter.</li>"}</ol></section>`;
    }
    draw();
  }
  return {icon,pill,header,activityPanel};
})();
