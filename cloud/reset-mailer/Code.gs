// The owner runs this once in the editor. This check never sends a message.
function authorizeSender() {
  const sender = Session.getEffectiveUser().getEmail().toLowerCase();
  const properties = PropertiesService.getScriptProperties();
  if (properties.getProperty("SENDER") !== sender ||
      !/^[a-f0-9]{64}$/.test(properties.getProperty("SIGNING_KEY") || "")) {
    throw new Error("Configure SENDER and SIGNING_KEY in Script Properties first.");
  }
  if (MailApp.getRemainingDailyQuota() < 1) throw new Error("No mail quota available.");
  properties.setProperty("READY", sender);
}

function sign_(value, key) {
  return Utilities.computeHmacSha256Signature(value, key, Utilities.Charset.UTF_8)
    .map(b => ("0" + (b & 255).toString(16)).slice(-2)).join("");
}

function validMac_(value, signature, key) {
  if (typeof signature !== "string" || !/^[a-f0-9]{64}$/.test(signature)) return false;
  const expected = sign_(value, key);
  let diff = 0;
  for (let i = 0; i < 64; i++) diff |= signature.charCodeAt(i) ^ expected.charCodeAt(i);
  return diff === 0;
}

// The lock makes a send reservation atomic. Probes only observe capacity.
function hasCapacity_(props, now, nonce) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(3000)) return false;
  try {
    const recent = JSON.parse(props.getProperty("RECENT") || "[]")
      .filter(item => now - item[0] <= 180);
    if (recent.length >= 20 || recent.some(item => item[1] === nonce)) return false;
    if (nonce === undefined) return true;
    recent.push([now, nonce]);
    props.setProperty("RECENT", JSON.stringify(recent));
    return true;
  } finally {
    lock.releaseLock();
  }
}

function handle_(raw) {
  if (!raw || raw.length > 2048) return null;
  const {payload, signature} = JSON.parse(raw);
  if (typeof payload !== "string") return null;
  const props = PropertiesService.getScriptProperties();
  const key = props.getProperty("SIGNING_KEY");
  if (!key || !validMac_(payload, signature, key)) return null;
  const {action, sender, to, code, timestamp, nonce} = JSON.parse(payload);
  const now = Math.floor(Date.now() / 1000);
  if (!Number.isSafeInteger(timestamp) || Math.abs(now - timestamp) > 75 ||
      typeof nonce !== "string" || !/^[0-9a-f]{32}$/.test(nonce) ||
      !sender || sender !== props.getProperty("SENDER") || sender !== props.getProperty("READY") ||
      sender !== Session.getEffectiveUser().getEmail().toLowerCase()) return null;
  if (action === "reset") {
    if (typeof code !== "string" || !/^[0-9]{8}$/.test(code) ||
        typeof to !== "string" || to.length > 254 ||
        !/^[^\s@,;<>:"]+@[^\s@,;<>:"]+\.[^\s@,;<>:"]+$/.test(to)) return null;
    if (MailApp.getRemainingDailyQuota() < 1 || !hasCapacity_(props, now, nonce)) return null;
    MailApp.sendEmail({
      to: to, name: "Freight AI", subject: "Freight AI Agent password reset code",
      body: "Your Freight AI Agent password reset code is " + code + ".\n\n" +
        "This code expires in 10 minutes. Never share it. If you did not request a reset, " +
        "ignore this email. Your password has not changed."
    });
  } else if (action !== "check" || MailApp.getRemainingDailyQuota() < 1 || !hasCapacity_(props, now)) {
    return null;
  }
  return {receipt: sign_("accepted:" + signature, key)};
}

function doPost(e) {
  let result;
  try {
    result = handle_(e.postData.contents);
  } catch (_) {
    // Neither reset data nor provider exception text belongs in logs.
  }
  return ContentService.createTextOutput(JSON.stringify(result || {ok: false}))
    .setMimeType(ContentService.MimeType.JSON);
}
