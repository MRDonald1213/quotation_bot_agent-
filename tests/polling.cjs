// Run with node tests/polling.cjs. No browser, network or real timers needed.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const document = new EventTarget();
const timers = new Set();
const window = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../src/freight_agent/web/static/api.js"), "utf8"), {
  window, document,
  setTimeout(callback) { timers.add(callback); return callback; },
  clearTimeout(id) { timers.delete(id); },
});
function hide(hidden) {
  document.hidden = hidden;
  document.dispatchEvent(new Event("visibilitychange"));
}
async function test() {
  let calls = 0;
  let finish;
  const api = window.api;
  api.pollPage(() => {
    calls++;
    return new Promise(resolve => { finish = resolve; });
  }, 3000);
  assert.equal(timers.size, 1);
  hide(true);
  assert.equal(timers.size, 0);
  hide(false);
  hide(true);
  hide(false);
  assert.equal(calls, 1);
  assert.equal(timers.size, 0);
  api.stopPagePoll();
  finish();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(timers.size, 0);
  api.pollPage(async () => { throw Error("temporary failure"); }, 2500);
  hide(true);
  hide(false);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(timers.size, 1);
  api.stopPagePoll();
  hide(false);
  assert.equal(timers.size, 0);
  assert.equal(calls, 1);
  console.log("Polling checks passed");
}
test().catch(error => { console.error(error); process.exitCode = 1; });
