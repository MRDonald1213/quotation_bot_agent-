window.SettingsPage = async () => {
  const { e, request, frame, heading } = WorkspacePages;
  const publicDemo = !!window.freightSession?.public_demo_mode;
  heading(
    "Settings",
    publicDemo
      ? "Model and processing status for the synthetic reviewer workspace."
      : "Manage model processing and Gmail for the unified supplier quotation master.",
  );
  const gmailRequest = publicDemo ? Promise.resolve({ accounts: [] }) : request("/api/gmail/status");
  const [status, gmail, databases] = await Promise.all([
    request("/api/status"),
    gmailRequest,
    request("/api/supplier-databases"),
  ]);
  const gmailConnected = !publicDemo && gmail.accounts.some((account) => account.status === "connected");
  const gmailLabel = publicDemo ? "Disabled for public demo" : gmailConnected ? "Connected" : "Not connected";
  const gmailNote = publicDemo
    ? "Gmail access is disabled. This preview uses synthetic records only."
    : status.email_sending_enabled
      ? "Sending requires reviewed content and typed SEND."
      : "Email delivery is disabled in this demo.";
  const databaseNote = publicDemo
    ? "Only synthetic quotation records are available in this public preview."
    : "Gmail receives offers; sending is governed by this deployment setting.";
  const model = status.model || status.ollama || {};
  const providerLabel = model.provider === "openai_compatible" ? "OpenAI-compatible endpoint" : "Local Ollama";
  const modelLabel = model.model || "Not configured";
  const modelState = model.reachable
    ? "Available"
    : `Unavailable — ${model.detail || "check the server configuration"}`;
  const inferencePrivacy = model.provider === "openai_compatible"
    ? "A model API key is configured, so document text is sent from this server to the configured OpenAI-compatible provider for inference."
    : "No model API key is configured, so document inference uses the configured local Ollama endpoint.";
  const parserAvailability = Object.entries(status.parsers)
    .map(([name, available]) => `${e(name.toUpperCase())}: ${available ? "Available" : "Unavailable"}`)
    .join(" · ");

  frame(`<div class="cards">
    <article class="card"><div class="label">Model provider</div><h3>${e(providerLabel)}</h3><p>${e(modelLabel)} · ${e(modelState)}</p></article>
    <article class="card"><div class="label">Database</div><h3>${status.database.initialized ? "Ready" : "Needs initialization"}</h3><p>Schema ${e(status.database.schema_version)} · data directory configured</p></article>
    <article class="card"><div class="label">Gmail</div><h3>${e(gmailLabel)}</h3><p>${e(gmailNote)}</p></article>
  </div>
  <section class="panel"><h2>Supplier Master Database</h2>
    <p>${databases.length ? "One canonical CSV stores supplier profiles and separate quotation rows." : "The canonical Supplier_Master_Database.csv has not been connected yet."} ${e(databaseNote)}</p>
    <a class="btn neutral" href="#/supplier">Open connections</a>
  </section>
  <section class="panel"><h2>Document processing</h2>
    <p>Maximum file size: ${e(status.limits.max_file_size_mb)} MB</p>
    <p>Supported formats: ${e(status.limits.supported_extensions.join(", "))}</p>
    <p>Classification confidence threshold: ${e(status.limits.confidence_threshold)}</p>
    <p>Parser availability: ${parserAvailability}</p>
    <p>${e(inferencePrivacy)} Totals and rankings use deterministic Python rules.</p>
  </section>
  <details class="panel"><summary>Reset quotation workspace</summary>
    <p>This removes quotation review data. Archive individual quotations to preserve their history.</p>
    <button class="btn destructive" data-act="clear-quotation-data">Clear quotation review data</button>
  </details>`);
};
