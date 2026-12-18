window.ConnectionsPage = async function() {
  view.className = "supplier-work";
  skeleton();
  const publicDemo = !!window.freightSession?.public_demo_mode;
  const gmailRequest = publicDemo
    ? Promise.resolve({accounts: [], automatic_status: "disabled for public demo", stored_authorisation: false})
    : WorkspacePages.request("/api/gmail/status");
  const [databases, gmailStatus] = await Promise.all([
    WorkspacePages.request("/api/supplier-databases"),
    gmailRequest,
  ]);
  WorkspacePages.heading("Connections", publicDemo ? "Synthetic supplier data for the public reviewer workspace." : "One supplier master stores supplier profiles and every quotation. Gmail receives offers and sends drafts only after your approval.");
  if (databases === null) {
    view.innerHTML = '<div class="alert alert-error">The supplier master service is not available.</div>';
    return;
  }
  const database = databases[0];
  const connected = gmailStatus.accounts?.filter(account => account.status === "connected") || [];
  const gmailActions = publicDemo ? "" : `
    ${connected.map(account => `<button class="btn btn-outline" data-disconnect-gmail="${esc(account.id)}">Disconnect ${esc(account.email)}</button>`).join("")}
    ${!connected.length && gmailStatus.stored_authorisation ? '<button class="btn btn-outline" id="reconnect-gmail">Reconnect Gmail</button>' : ''}
    <button class="btn ${connected.length ? 'btn-outline' : 'btn-primary'}" id="authorize-gmail">${gmailStatus.stored_authorisation || connected.length ? 'Sign in to Google again' : 'Connect Gmail'}</button>
    <a class="btn btn-ghost" href="#/inbox">Open mailbox</a>`;
  const masterCard = database ? `
    <article class="card">
      <div class="card-body">
        <div class="card-actions"><div><p class="uppercase tracking-wide">Canonical database</p><h2 class="card-title">Supplier Master Database</h2></div><span class="badge badge-success">${esc(database.status)}</span></div>
        <p>Supplier attributes and quotation rows share this one CSV. New quotations append as separate rows keyed by Supplier_ID and Quotation_ID.</p>
        <dl class="card-body"><div><dt class="">File</dt><dd><code>${esc(database.csv_filename)}</code></dd></div><div><dt class="">Records</dt><dd>${esc(database.record_count)}</dd></div><div><dt class="">Fields</dt><dd>${esc(database.schema.length)}</dd></div></dl>
        <details class="collapse collapse-arrow"><summary class="collapse-title">View master fields</summary><div class="collapse-content"><div class="card-body">${database.schema.map(field=>`<div class="card-actions"><strong>${esc(field.label||field.name)}</strong><code>${esc(field.name)}</code></div>`).join("")}</div></div></details>
        <div class="card-actions"><button class="btn btn-outline" id="reanalyze-master">Re-analyze master</button></div>
      </div>
    </article>` : `
    <div class="alert alert-error"><span>Supplier_Master_Database.csv is missing. Restore the canonical master file before processing quotations.</span></div>`;
  view.innerHTML = `<p id="workspace-notice" role="status" aria-live="polite"></p>
    <div class="card-body">${masterCard}
      <section class="card"><div class="card-body">
        <div class="card-actions"><div><p class="uppercase tracking-wide">Communication channel</p><h2 class="card-title">Gmail</h2></div><span class="badge ${publicDemo?'badge-ghost':connected.length?'badge-success':'badge-ghost'}">${publicDemo?'Disabled in public demo':connected.length?'Connected':'Disconnected'}</span></div>
        <p>${publicDemo?'Live mailbox access is disabled. Judges can safely review the synthetic quotation workspace.':'Incoming quotation messages are classified, parsed, and extracted automatically. Supplier messages remain local drafts until you explicitly approve and send them.'}</p>
        <p>Synchronization: ${esc(gmailStatus.automatic_status||"stopped")}${gmailStatus.last_successful_sync_at?` · Last sync ${esc(when(gmailStatus.last_successful_sync_at))}`:""}</p>
        <div class="card-actions">${gmailActions}</div>
      </div></section>
    </div>`;
  document.getElementById("reconnect-gmail")?.addEventListener("click", event => WorkspacePages.run(event.target, async () => {
    await WorkspacePages.request("/api/gmail/reconnect", {});
    await route();
  }));
  document.getElementById("authorize-gmail")?.addEventListener("click", event => WorkspacePages.run(event.target, async () => {
    const result = await WorkspacePages.request("/api/gmail/authorize", {});
    location.href = result.authorization_url;
  }));
  document.querySelectorAll("[data-disconnect-gmail]").forEach(button => button.onclick = () => WorkspacePages.run(button, async () => {
    if (!await confirmDialog({title:"Disconnect Gmail?",body:"<p>Existing quotations and correspondence are retained.</p>",confirmLabel:"Disconnect"})) return;
    await api.remove("/api/gmail/accounts/" + button.dataset.disconnectGmail);
    await route();
  }));
  document.getElementById("reanalyze-master")?.addEventListener("click", event => WorkspacePages.run(event.target, async () => {
    await api.post(`/api/supplier-databases/${encodeURIComponent(database.id)}/reanalyze`);
    toast("Supplier master schema refreshed", "ok");
    await route();
  }));
};
