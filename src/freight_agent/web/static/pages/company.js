"use strict";

function companyView(view, embedded = false) {
const standalone = location.pathname === "/login";

const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[char]);
const e = escapeHtml;
const supported = ["en", "az", "ru"];
const displayLanguage = new URLSearchParams(location.search).get("lang");
const browserLanguage = embedded ? document.documentElement.lang : navigator.language.split("-")[0];
let locale = supported.includes(displayLanguage) ? displayLanguage :
  supported.includes(browserLanguage) ? browserLanguage : "en";
let identity = null;
let step = null;
let registerValues = {};
let setupStrictness = null;
const pendingImports = {};
let viewRevision = 0;

const fieldClasses = "input input-primary input-lg border w-full";
const formClasses = "fieldset gap-5";
const actionRow = "card-actions gap-3";
const glyphs = {
  eye: '<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z"/><circle cx="12" cy="12" r="2.5"/>',
  hidden: '<path d="m3 3 18 18M10 6a13 13 0 0 1 12 6 13 13 0 0 1-3 3.5M6 6.5A14 14 0 0 0 2 12s3.5 6 10 6c1.4 0 2.6-.3 3.7-.7"/>',
  play: '<path d="m8 5 12 7-12 7Z"/>',
  back: '<path d="m12 19-7-7 7-7m-7 7h14"/>',
  arrow: '<path d="M5 12h14m-7-7 7 7-7 7"/>',
};
const icon = name => `<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${glyphs[name]}</svg>`;
const presets = [
  ["flexible", "Flexible", "Show a partial estimate when a fee is unknown."],
  ["standard", "Standard", "Mark the total unconfirmed until all fees are known."],
  ["strict", "Strict", "Review conflicting evidence before recommending an offer."],
];
const steps = ["Company", "AI setup"];
const countryCodes = "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split(" ");

function urlFor(mode) {
  const url = new URL(location.href);
  url.hash = "";
  if (["register","signin","forgot"].includes(mode)) url.searchParams.set("view", mode);
  else url.searchParams.delete("view");
  return url.pathname + url.search;
}

function languageNames(lang) {
  return new Intl.DisplayNames([lang], {type: "region", fallback: "none"});
}

function matchCountry(value) {
  const term = value.trim().toLocaleLowerCase(locale);
  const translated = languageNames(locale);
  const english = languageNames("en");
  return countryCodes.find(code => [code, translated.of(code), english.of(code)]
    .some(name => name?.toLocaleLowerCase(locale) === term));
}

function input(name, label, attributes = "", value = "") {
  return `<label class="grid gap-2" for="company-${name}"><span class="font-semibold">${t(label)}</span>
    <input id="company-${name}" class="${fieldClasses}" name="${name}" value="${e(value)}"
      aria-describedby="company-form-error" ${attributes}></label>`;
}

function workEmail(value = "") {
  return input("email", "Work email", 'type="email" autocomplete="username" placeholder="name@company.com" maxlength="254" required', value);
}

function password(existing) {
  return `<div class="grid gap-2"><label class="font-semibold" for="company-password">${t(existing ? "Password" : "New password")}</label>
    <div class="${fieldClasses}">
      <input id="company-password" class="w-full min-w-0" name="password" type="password"
        autocomplete="${existing ? "current-password" : "new-password"}" required ${existing ? "" : 'minlength="12"'} maxlength="128"
        aria-describedby="company-form-error${existing ? "" : " company-password-hint"}">
      <button type="button" class="btn btn-lg btn-ghost btn-square" id="company-password-toggle"
        aria-label="${t("Show password")}" aria-controls="company-password" aria-pressed="false">${icon("eye")}</button>
    </div>
    ${existing ? "" : `<small id="company-password-hint">${t("Use at least 12 characters.")}</small>`}
  </div>`;
}

function select(name, label, choices, value) {
  return `<div class="grid gap-2"><label class="font-semibold" for="company-${name}">${t(label)}</label>
    <select id="company-${name}" class="select select-primary select-lg border w-full" name="${name}" aria-describedby="company-form-error">
      ${choices.map(([key, label]) => `<option value="${e(key)}" ${key === value ? "selected" : ""}>${t(label)}</option>`).join("")}
    </select></div>`;
}

const errorMarkup = (id = "company-form-error") => `<p class="alert alert-error" id="${id}" role="alert" hidden></p>`;
const action = (label, primary = true, attributes = "") =>
  `<button class="btn btn-lg ${primary ? "btn-primary" : "btn-outline"}" type="submit" ${attributes}>
    <span class="loading loading-spinner loading-sm" aria-hidden="true" hidden></span><span>${t(label)}</span></button>`;
const brand = `<div class="flex items-center gap-3 font-semibold"><span class="btn btn-square btn-secondary" aria-hidden="true">F</span> Freight AI Agent</div>`;

function progress(current) {
  return `<p class="font-semibold">${e(format("Step {step} of 2 · {name}", {step: current, name: steps[current-1]}))}</p>
    <ol class="steps w-full" aria-label="${t("Setup progress")}">
      ${steps.map((name, index) => `<li class="step ${index < current ? "step-primary" : ""}"
        ${index + 1 === current ? 'aria-current="step"' : ""} ${index + 1 < current ? 'data-content="✓"' : ""}>${t(name)}</li>`).join("")}
    </ol>`;
}

function shell(title, description, content, {compact = false, current, back = "", login = false} = {}) {
  view.classList.toggle("workspace-signin", login);
  if (embedded) {
    view.innerHTML = content;
    return;
  }
  document.documentElement.lang = locale;
  document.title = `${message(title)} | Freight AI Agent`;
  view.parentElement.classList.toggle("entry-wide",!compact);
  view.parentElement.querySelector(".entry-art")?.remove();
  view.parentElement.insertAdjacentHTML("beforeend",window.entryPreview(locale,current));
  view.innerHTML = `<div class="card ${compact ? "entry-panel" : "w-full"} mx-auto"><div class="card card-lg bg-base-100">
    <div class="card-body">
      ${login ? `<div class="navbar"><a class="entry-brand" href="/">Freight AI Agent</a>
        <a class="btn btn-ghost ms-auto" href="/welcome#how-it-works">${t("How it works")}</a></div>` : brand}
      <div class="join" role="group" aria-label="Language">${supported.map(lang=>{
        const url = new URL(location.href);
        url.searchParams.set("lang",lang);
        return `<a class="btn btn-sm join-item ${locale===lang?"btn-primary":"btn-ghost"}" href="${e(url.pathname+url.search+url.hash)}">${lang.toUpperCase()}</a>`;
      }).join("")}</div>
      ${back}
      ${current ? progress(current) : ""}
      <header class="grid gap-2 my-3">
        <h1 id="company-title" class="text-3xl font-semibold" tabindex="-1">${t(title)}</h1>
        ${description ? `<p>${t(description)}</p>` : ""}
      </header>
      ${content}
    </div></div></div>`;
}

class CompanyError extends Error {
  constructor(text, fields = []) {
    super(text);
    this.fields = fields;
  }
}

async function api(path, {method = "GET", body} = {}) {
  const file = body instanceof FormData;
  const response = await fetch(standalone ? "/api/login" : `/api/company${path}`, {
    method, headers: body && !file ? {"Content-Type":"application/json"} : {},
    body: body ? (file ? body : JSON.stringify(body)) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.error || data.detail;
    const fields = Array.isArray(detail) ? detail.map(issue => issue.loc.at(-1)) : [];
    let text = typeof detail === "string" ? detail : message("Check the highlighted fields and try again.");
    if (typeof detail === "string" && detail.startsWith("invalid request:")) {
      fields.push(...[...detail.matchAll(/\bbody\.(\w+):/g)].map(match => match[1]));
    }
    if (fields.includes("timezone") || /IANA time zone/.test(text)) {
      text = message("Enter an IANA time zone such as Asia/Baku.");
      fields.push("timezone");
    } else if (fields.includes("email") && /valid email address/.test(text)) {
      text = message("Enter a valid email address.");
    }
    if (/incorrect email or password/i.test(text)) {
      text = message("Incorrect email or password.");
      fields.push("email", "password");
    }
    throw new CompanyError(message(text), fields);
  }
  return data;
}

function showError(error, form, id = "company-form-error") {
  const target = document.getElementById(id);
  if (!target) return;
  target.textContent = error instanceof CompanyError ? error.message : message("Could not complete this request. Try again.");
  target.hidden = false;
  for (const name of error.fields || []) {
    const field = form?.elements.namedItem(name);
    if (!(field instanceof HTMLElement)) continue;
    field.setAttribute("aria-invalid", "true");
    field.closest(".input")?.classList.add("input-error");
  }
}

function setBusy(button, busy) {
  button.disabled = busy;
  button.querySelector(".loading")?.toggleAttribute("hidden", !busy);
}

function bindForm(id, handler, errorId = "company-form-error") {
  const form = document.getElementById(id);
  if (!form) return;
  form.addEventListener("input", event => {
    event.target.removeAttribute("aria-invalid");
    event.target.closest(".input")?.classList.remove("input-error");
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const button = event.submitter || form.querySelector('button[type="submit"]');
    if (form.getAttribute("aria-busy") === "true") return;
    const data = new FormData(form);
    form.setAttribute("aria-busy", "true");
    setBusy(button, true);
    document.getElementById(errorId)?.setAttribute("hidden", "");
    try {
      await handler(data, form);
    } catch (error) {
      showError(error, form, errorId);
    } finally {
      form.removeAttribute("aria-busy");
      setBusy(button, false);
    }
  });
}

function bindPassword() {
  const field = document.getElementById("company-password");
  const toggle = document.getElementById("company-password-toggle");
  if (!field || !toggle) return;
  toggle.addEventListener("click", () => {
    const show = field.type === "password";
    field.type = show ? "text" : "password";
    toggle.setAttribute("aria-pressed", String(show));
    toggle.setAttribute("aria-label", message(show ? "Hide password" : "Show password"));
    toggle.innerHTML = icon(show ? "hidden" : "eye");
  });
}

async function loadIdentity() {
  const next = (await api("/status")).identity;
  if (next?.id !== identity?.id) {
    setupStrictness = null;
    registerValues = {};
    for (const kind of Object.keys(pendingImports)) delete pendingImports[kind];
  }
  identity = next;
  if (!supported.includes(displayLanguage) && supported.includes(identity?.profile.language)) locale = identity.profile.language;
}

function navigate(mode) {
  history.pushState(null, "", urlFor(mode));
  void render(true);
}

const backLink = () => `<a class="btn btn-lg btn-ghost" data-company-route="signin" href="${e(urlFor("signin"))}">${icon("back")}${t("Back to sign in")}</a>`;
function renderRecovery() {
  shell("Forgot password?", "Enter the email you used to register.", `
    <form id="company-recovery" class="${formClasses}">
      ${workEmail()}${errorMarkup()}${action("Send code")}
    </form>`, {compact:true, back:backLink()});
  bindForm("company-recovery", async (data, form) => {
    const email = data.get("email").trim();
    await api("/password/request", {method:"POST", body:{email}});
    if (!form.isConnected) return;
    shell("Check your email", "If the address is registered, check your inbox and spam for an 8-digit code. It expires in 10 minutes.", `
      <form id="company-reset" class="${formClasses}">
        ${input("email", "Work email", 'type="email" autocomplete="username" readonly', email)}
        ${input("code", "Email code", 'inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{8}" maxlength="8" required')}
        ${password(false)}
        ${input("confirmation", "Confirm new password", 'type="password" autocomplete="new-password" maxlength="128" required')}
        ${errorMarkup()}${action("Reset password")}
      </form>
      <p class="my-3"><a class="link link-primary" data-company-route="forgot" href="${e(urlFor("forgot"))}">${t("Request another code after 60 seconds")}</a></p>`,
      {compact:true, back:backLink()});
    bindPassword();
    document.getElementById("company-code").focus();
    bindForm("company-reset", async (values, resetForm) => {
      const password = values.get("password");
      if (password !== values.get("confirmation")) {
        throw new CompanyError(message("Passwords do not match."), ["confirmation"]);
      }
      await api("/password/reset", {method:"POST", body:{email, code:values.get("code"), password}});
      identity = null;
      if (resetForm.isConnected) {
        shell("Password updated", "Sign in with your new password.", backLink(), {compact:true});
        document.getElementById("company-title")?.focus();
      }
    });
  });
}

function renderLogin() {
  shell("Welcome back", standalone ? "Sign in" : "Sign in with your email and Freight AI password.", `
    <form id="company-login" class="${formClasses}">
      ${standalone ? input("username", "Username", 'autocomplete="username" required') : workEmail()}
      ${input("password", "Password", 'type="password" autocomplete="current-password" maxlength="128" required')}
      <label class="label entry-password-option">
        <input class="checkbox checkbox-sm" type="checkbox" id="show-password" aria-controls="company-password">
        ${t("Show password")}
      </label>
      ${errorMarkup()}${action("Sign in", true, 'id="company-signin-submit"')}
    </form>
    ${standalone ? "" : `<nav aria-label="Workspace">
      <a class="link link-hover" data-company-route="register" href="${e(urlFor("register"))}">${t("Create workspace")}</a>
      <a class="link link-hover" data-company-route="forgot" href="${e(urlFor("forgot"))}">${t("Forgot password?")}</a>
    </nav>`}
    ${identity ? `<p><a class="link" href="${e(urlFor("setup"))}">${t("Resume company setup")}</a></p>` : ""}
    <a class="btn btn-ghost entry-demo" href="/demo?lang=${locale}">${icon("play")}${t("Explore demo")}</a>`,
    {compact:true, login:true});
  document.getElementById("show-password").addEventListener("change", event => {
    document.getElementById("company-password").type = event.target.checked ? "text" : "password";
  });
  bindForm("company-login", async data => {
    const result = await api("/login", {method:"POST", body:Object.fromEntries(data)});
    if (standalone) {
      location.replace("/app" + (location.hash.startsWith("#/") ? location.hash : ""));
      return;
    }
    if (result.companies) {
      renderCompanySelection(result.companies, data.get("email"));
      return;
    }
    await openCompany();
  });
}

async function openCompany() {
  await loadIdentity();
  if (identity.step === 4) return location.assign("/app");
  step = null;
  navigate("setup");
}

function renderCompanySelection(companies, email) {
  shell("Choose a workspace", "Choose a company and confirm your password.", `
    <form id="company-choice" class="${formClasses}">
      ${workEmail(email)}
      ${select("company_id", "Company", companies.map(({id,name}) => [id,name]))}
      ${password(true)}${errorMarkup()}${action("Open workspace")}
    </form>`, {compact:true, back:backLink()});
  bindPassword();
  document.getElementById("company-title")?.focus();
  bindForm("company-choice", async data => {
    await api("/login", {method:"POST", body:Object.fromEntries(data)});
    await openCompany();
  });
}

function renderRegistration() {
  const values = registerValues;
  const countries = languageNames(locale);
  const options = countryCodes.map(code => countries.of(code)).filter(Boolean).sort((a,b) => a.localeCompare(b, locale));
  shell("About your company", "Set up your workspace and its owner account.", `
    <form id="company-register" class="${formClasses}">
      ${input("name", "Company name", 'required minlength="2" maxlength="120" autocomplete="organization"', values.name)}
      <input type="hidden" name="business_type" value="procurement">
      ${input("administrator", "Administrator name", 'required minlength="2" maxlength="120" autocomplete="name"', values.administrator)}
      ${workEmail(values.email)}${password(false)}
      <div class="grid gap-4 sm:grid-cols-2">${input("country", "Country", 'required maxlength="80" list="company-countries" autocomplete="country-name"', values.country ?? countries.of("AZ"))}
      <datalist id="company-countries">${options.map(country => `<option value="${e(country)}"></option>`).join("")}</datalist>
      ${input("timezone", "Time zone", 'required maxlength="80"', values.timezone ?? "Asia/Baku")}
      ${select("language", "Preferred language", [["en","English"],["az","Azərbaycan dili"],["ru","Русский"]], values.language ?? locale)}
      ${input("currency", "Default currency", 'required pattern="[A-Z]{3}" maxlength="3"', values.currency ?? "AZN")}</div>
      <details class="collapse collapse-arrow border border-base-300"><summary class="collapse-title">${t("Optional company contact")}</summary>
        <div class="collapse-content">${input("contact", "Company contact", 'maxlength="300"', values.contact)}</div></details>
      ${errorMarkup()}
      <div class="${actionRow}">${action("Continue")}</div>
    </form>`, {current:1, back: `<div class="${actionRow}">${backLink()}</div>`});
  const form = document.getElementById("company-register");
  form.addEventListener("input", () => {
    const {password: ignored, ...safe} = Object.fromEntries(new FormData(form));
    registerValues = safe;
  });
  bindForm(form.id, async data => {
    const values = Object.fromEntries(data);
    const country = matchCountry(values.country);
    if (!country) throw new CompanyError(message("Choose a valid country from the suggestions."), ["country"]);
    values.country = languageNames("en").of(country);
    await api("/register", {method:"POST", body:values});
    registerValues = {};
    await loadIdentity();
    step = 2;
    navigate("setup");
  });
}

function section(title, content) {
  return `<section class="card card-sm card-border border border-base-300"><div class="card-body">
    <h2 class="card-title">${t(title)}</h2>${content}</div></section>`;
}

function recap(profile) {
  const fields = [
    ["Company name", profile.name], ["Administrator name", profile.administrator], ["Work email", profile.email],
    ["Preferred language", profile.language.toUpperCase()], ["Country", profile.country], ["Time zone", profile.timezone], ["Default currency", profile.currency],
  ];
  if (embedded) return `<dl class="grid gap-4 sm:grid-cols-2">${fields.map(([name, value]) =>
    `<div class="wrap-anywhere"><dt class="text-sm">${t(name)}</dt><dd class="font-semibold">${e(value)}</dd></div>`).join("")}</dl>`;
  return `<dl class="list">${fields.map(([name, value]) =>
    `<div class="list-row wrap-anywhere"><dt>${t(name)}</dt><dd>${e(value)}</dd></div>`).join("")}</dl>`;
}

function stepButton(step, label, primary = false) {
  return `<button class="btn btn-lg ${primary ? "btn-primary" : "btn-ghost"}" type="button" data-step="${step}">${t(label)}</button>`;
}

const importKinds = {suppliers: "Supplier directory", requirements: "Quotation requirements"};
function importForm(kind) {
  return section(importKinds[kind], `<form id="import-${kind}" class="${formClasses}">
    <a class="link link-primary" href="/api/company/imports/${kind}/template">${t("Download CSV template")}</a>
    <label class="grid gap-2" for="file-${kind}">${t("Choose CSV or Excel")}
      <input id="file-${kind}" class="file-input file-input-primary file-input-lg border w-full" type="file" name="file"
        accept=".csv,.xlsx" required aria-describedby="preview-${kind} import-error-${kind}"></label>
    ${errorMarkup("import-error-" + kind)}
    <pre id="preview-${kind}" class="wrap-anywhere whitespace-pre-wrap" aria-live="polite" hidden></pre>
    <div class="${actionRow}">${action("Preview", false)}
      <button class="btn btn-lg btn-outline" type="button" data-apply-import="${kind}" disabled>
        <span class="loading loading-spinner loading-sm" aria-hidden="true" hidden></span>${t("Apply reviewed import")}</button>
    </div></form>`);
}

function bindImport(kind) {
  const form = document.getElementById("import-" + kind);
  const file = form.elements.namedItem("file");
  const apply = form.querySelector("[data-apply-import]");
  const output = document.getElementById("preview-" + kind);
  const errorId = "import-error-" + kind;

  function display(result) {
    output.classList.toggle("text-error", Boolean(result.errors.length));
    output.textContent = result.errors.length ? result.errors.join("\n") :
      [format("{count} valid rows", {count:result.count}), ...result.rows.map(row => Object.values(row).join(" · "))].join("\n");
    output.hidden = false;
    apply.disabled = Boolean(result.errors.length);
  }
  const previous = pendingImports[kind];
  if (previous) {
    const transfer = new DataTransfer();
    transfer.items.add(previous.file);
    file.files = transfer.files;
    if (previous.result) display(previous.result);
  }
  file.addEventListener("change", () => {
    pendingImports[kind] = file.files.length ? {file:file.files[0]} : undefined;
    apply.disabled = true;
    output.hidden = true;
    document.getElementById(errorId).hidden = true;
  });
  bindForm(form.id, async data => {
    const submittedFile = file.files[0];
    apply.disabled = true;
    const result = await api("/imports/" + kind, {method:"POST", body:data});
    if (file.files[0] !== submittedFile) return;
    pendingImports[kind] = {file:submittedFile, result};
    display(result);
  }, errorId);
  apply.onclick = async () => {
    setBusy(apply, true);
    document.getElementById(errorId).hidden = true;
    try {
      await api(`/imports/${kind}?apply=true`, {method:"POST", body:new FormData(form)});
      delete pendingImports[kind];
      if (!view.isConnected) return;
      await render();
      document.getElementById("setup-status").textContent = format("Saved {name}.", {name:importKinds[kind]});
    } catch (error) {
      showError(error, form, errorId);
      setBusy(apply, false);
    }
  };
}

async function renderAI(revision) {
  const history = await api("/imports");
  if (!view.isConnected || revision !== viewRevision) return;
  const preset = setupStrictness ?? identity.strictness;
  shell("AI setup", "Choose how to review quotations and upload your workspace data.", `
    ${embedded ? section("Company information", recap(identity.profile)) : ""}
    <fieldset class="fieldset gap-3"><legend class="fieldset-legend">${t("Strictness")}</legend>
      ${presets.map(([key, label, detail]) => `<label class="card card-sm card-border border border-base-300">
        <span class="card-body"><span class="flex items-center gap-3">
          <input class="radio radio-primary border" type="radio" name="strictness" value="${key}" form="company-setup" ${key === preset ? "checked" : ""}>
          <strong>${t(label)}</strong></span>${t(detail)}</span></label>`).join("")}
      <p>${t("The workspace saves your strictness preference. Sending and acceptance require separate approval.")}</p>
    </fieldset>
    ${embedded ? `<form id="company-setup" class="${formClasses}">${errorMarkup()}
      <div class="${actionRow}">${action("Save preferences")}</div></form>` : ""}
    <p id="setup-status" role="status"></p>
    ${Object.keys(importKinds).map(importForm).join("")}
    <details class="collapse collapse-arrow border border-base-300">
      <summary class="collapse-title">${t("Import history")}</summary>
      <div class="collapse-content">${history.length ? history.map(record =>
        `<p>${t(importKinds[record.kind] || record.kind)} · ${e(record.filename)} · ${e(new Date(typeof record.time==="number"?record.time*1000:record.time).toLocaleString(locale))}</p>`).join("") :
        `<p>${t("No imports recorded yet.")}</p>`}</div></details>
    ${embedded ? "" : `    <form id="company-setup" class="${formClasses}">${errorMarkup()}
      <div class="${actionRow}">${stepButton(1, "Back")}${action(identity.step === 4 ? "Open workspace" : "Finish setup")}</div>
    </form>`}`, {current:2});
  document.querySelectorAll('[name="strictness"]').forEach(control => {
    control.onchange = () => { setupStrictness = control.value;
      document.getElementById("setup-status").textContent = ""; };
  });
  bindForm("company-setup", async data => {
    await api("/setup", {method:"PUT", body:{...Object.fromEntries(data),complete:true}});
    if (embedded) {
      if (view.isConnected) view.querySelector("#setup-status").textContent = message("Preferences saved.");
    } else location.assign("/app");
  });
  Object.keys(importKinds).forEach(bindImport);
}

async function render(focus = false) {
  const revision = ++viewRevision;
  try {
    const mode = new URLSearchParams(location.search).get("view");
    if (embedded) return await renderAI(revision);
    if (standalone) renderLogin();
    else if (mode === "forgot") renderRecovery();
    else if (mode === "signin" || (!identity && mode !== "register")) renderLogin();
    else if (!identity) renderRegistration();
    else if (identity.step === 4) return location.replace("/app#/settings/workspace");
    else {
      step ??= Math.min(identity.step, 2);
      if (step === 1) {
        shell("Company information", "", `
          ${recap(identity.profile)}
          <div class="${actionRow}"><a class="btn btn-lg btn-ghost" href="/app">${t("Open workspace")}</a>
          ${stepButton(2, "Continue", true)}</div>`, {current:1});
      } else if (step === 2) await renderAI(revision);
    }
    if (revision !== viewRevision) return;
    bindPassword();
    if (focus) {
      document.getElementById("company-title")?.focus({preventScroll:true});
      window.scrollTo(0, 0);
    }
  } catch (error) {
    if (revision !== viewRevision) return;
    shell("Company setup unavailable", "", errorMarkup(), {compact:true, back:backLink()});
    showError(error);
  }
}

if (!embedded) {
view.addEventListener("click", event => {
  const link = event.target.closest("[data-company-route]");
  if (link && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    navigate(link.dataset.companyRoute);
  }
  const button = event.target.closest("[data-step]");
  if (button) {
    step = Number(button.dataset.step);
    void render(true);
  }
});
window.addEventListener("popstate", () => { void render(true); });

}
async function start() {
  try {
    if (!standalone) await loadIdentity();
    if (!view.isConnected) return;
    if (embedded && !identity) return location.replace("/company?view=signin");
    await render();
  } catch (error) {
    shell("Company setup unavailable", "", `${errorMarkup()}<a class="btn btn-lg btn-outline" href="/login">${t("Back to sign in")}</a>`, {compact:true});
    showError(error);
  }
}

function message(key) {
  return window.companyCopy[locale]?.[key] || key;
}

function t(key) {
  return e(message(key));
}

function format(key, values) {
  return message(key).replace(/\{(\w+)\}/g, (_, name) =>
    name === "name" && typeof values[name] === "string" ? message(values[name]) : values[name]);
}

return start();
}

window.mountWorkspacePreferences = view => companyView(view, true);
if (document.getElementById("company-view")) void companyView(document.getElementById("company-view"));
