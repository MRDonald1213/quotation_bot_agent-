window.SettingsPage = async (section) => {
  const { e, request, frame, heading } = WorkspacePages;
  const publicDemo = !!window.freightSession?.public_demo_mode;
  const companyPilot = !!window.freightSession?.company_pilot;
  const preferences = companyPilot && section === "workspace";
  const label = key => window.companyCopy[document.documentElement.lang]?.[key] || key;
  const workspaceLabel = label("Workspace preferences");
  const menu = `<nav class="card card-border" aria-label="Settings sections"><ul class="menu">
    ${companyPilot ? `<li><a href="#/settings/workspace" ${preferences?'class="menu-active" aria-current="page"':""}>${e(workspaceLabel)}</a></li>` : ""}
    ${[["status","System status"],["connections","Connections"],["processing","Document processing"]].map(([id,name]) =>
      `<li><a href="#/settings/${id}" data-settings-section="settings-${id}">${e(label(name))}</a></li>`).join("")}
  </ul></nav>`;
  heading(
    "Settings",
    preferences ? workspaceLabel : companyPilot
      ? "Manage supplier data and check document processing."
      : publicDemo
      ? "Model and processing status for the synthetic reviewer workspace."
      : "Manage model processing and Gmail for the unified supplier quotation master.",
  );
  if (preferences) {
    frame(`<div class="settings-layout">
      ${menu}
      <div class="settings-sections" id="workspace-preferences"></div>
    </div>`);
    await window.mountWorkspacePreferences(document.getElementById("workspace-preferences"));
    if(location.hash.includes("focus=suppliers")){
      document.getElementById("import-suppliers")?.scrollIntoView({block:"center"});
      document.getElementById("file-suppliers")?.focus({preventScroll:true});
    }
    return;
  }
  const gmailRequest = publicDemo ? Promise.resolve({ accounts: [] }) : request("/api/gmail/status");
  const [status, gmail, databases] = await Promise.all([
    request("/api/status"),
    gmailRequest,
    request("/api/supplier-databases"),
  ]);
  const gmailConnected = !publicDemo && gmail.accounts.some((account) => account.status === "connected");
  const companyGmail = companyPilot && !!window.freightSession.company_gmail_enabled;
  const gmailLabel = publicDemo ? "Disabled for public demo"
    : companyPilot && !companyGmail ? "Disabled for this workspace"
    : gmail.accounts.some(account => account.status === "needs_reconnect") ? "Reconnect required"
    : gmailConnected ? "Connected" : "Not connected";
  const gmailNote = companyGmail ? (gmail.send_enabled ? "Authorized staff can send approved supplier drafts." : gmail.send_requested ? "The owner must reconnect Gmail to enable sending." : "Company mailbox access is read-only.")
    : companyPilot ? "Upload documents from Mailbox." : publicDemo
    ? "Gmail access is disabled. This preview uses synthetic records only."
    : status.email_sending_enabled
      ? "Sending requires reviewed content and your Freight account password."
      : "Email delivery is disabled in this demo.";
  const databaseNote = companyPilot ? "Manage import files in Workspace preferences." : publicDemo
    ? "Only synthetic quotation records are available in this public preview."
    : "Gmail receives offers; sending is governed by this deployment setting.";
  const model = status.model || status.ollama || {};
  const providerLabel = model.provider === "openai_compatible" ? "OpenAI-compatible endpoint" : "Local Ollama";
  const modelLabel = model.model || "Not configured";
  const modelState = model.reachable
    ? model.provider === "openai_compatible" ? "Endpoint reachable" : "Available"
    : `Unavailable — ${model.detail || "check the server configuration"}`;
  const inferencePrivacy = model.provider === "openai_compatible"
    ? "A model API key is configured, so document text is sent from this server to the configured OpenAI-compatible provider for inference."
    : "No model API key is configured, so document inference uses the configured local Ollama endpoint.";
  const parserAvailability = Object.entries(status.parsers)
    .map(([name, available]) => `${e(name.toUpperCase())}: ${available ? "Available" : "Unavailable"}`)
    .join(" · ");

  frame(`<div class="settings-layout">
  ${menu}
  <div class="settings-sections">
  <div class="cards workspace-metrics" id="settings-status" tabindex="-1">
    <article class="card card-border"><div class="label">Model provider</div><h3>${e(providerLabel)}</h3><p>${e(modelLabel)} · ${e(modelState)}</p></article>
    <article class="card card-border"><div class="label">Database</div><h3>${status.database.initialized ? "Ready" : "Needs initialization"}</h3><p>Schema ${e(status.database.schema_version)} · data directory configured</p></article>
    <article class="card card-border"><div class="label">Gmail</div><h3>${e(gmailLabel)}</h3><p>${e(gmailNote)}</p></article>
  </div>
  <section class="panel" id="settings-connections" tabindex="-1"><h2>Supplier Directory</h2>
    <p>${databases.length ? "One canonical CSV stores supplier profiles and separate quotation rows." : "The canonical Supplier_Master_Database.csv has not been connected yet."} ${e(databaseNote)}</p>
    <a class="btn neutral" href="#/supplier">Open connections</a>
  </section>
  <section class="panel" id="settings-processing" tabindex="-1"><h2>Document processing</h2>
    <p>Maximum file size: ${e(status.limits.max_file_size_mb)} MB</p>
    <p>Supported formats: ${e(status.limits.supported_extensions.join(", "))}</p>
    <p>Classification confidence threshold: ${e(status.limits.confidence_threshold)}</p>
    <p>Parser availability: ${parserAvailability}</p>
    <p>${e(inferencePrivacy)} Totals and rankings use deterministic Python rules.</p>
  </section>
  ${companyPilot?"":`<details class="panel"><summary>Reset quotation workspace</summary>
    <p>This removes quotation review data. Archive individual quotations to preserve their history.</p>
    <button class="btn destructive" data-act="clear-quotation-data">Clear quotation review data</button>
  </details>`}</div></div>`);
  if (section) document.getElementById("settings-" + section)?.focus();
  document.querySelectorAll('[data-settings-section]').forEach(link=>{
    link.addEventListener('click',event=>{
      event.preventDefault();
      document.getElementById(link.dataset.settingsSection)?.focus();
    });
  });
};
