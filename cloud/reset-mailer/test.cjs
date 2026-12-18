/* Run with node test.cjs. Executes the production script with memory-only Google services. */
const assert = require("node:assert/strict");
const vm = require("node:vm");
const crypto = require("node:crypto");
const fs = require("node:fs");
const props = {SENDER:"reset@example.test", SIGNING_KEY:"1".repeat(64)};
const sent = [];
let now = 1800000000;
const script = {
  Date:{now:()=>now*1000},
  Session:{getEffectiveUser:()=>({getEmail:()=>props.SENDER})},
  PropertiesService:{getScriptProperties:()=>({
    getProperty:k=>props[k],setProperty:(k,v)=>{props[k]=v;}
  })},
  MailApp:{sendEmail:message=>sent.push(message),getRemainingDailyQuota:()=>100},
  LockService:{getScriptLock:()=>({tryLock:()=>true,releaseLock:()=>{}})},
  Utilities:{Charset:{UTF_8:"UTF-8"},computeHmacSha256Signature:(msg,key)=>
    Array.from(new Int8Array(crypto.createHmac("sha256",key).update(msg).digest()))},
  ContentService:{MimeType:{JSON:"json"},createTextOutput:s=>({setMimeType:()=>JSON.parse(s)})}
};
vm.runInNewContext(fs.readFileSync(__dirname+"/Code.gs","utf8"), script);
const hmac=s=>crypto.createHmac("sha256",props.SIGNING_KEY).update(s).digest("hex");
const request=(changes={})=>{
  const payload=JSON.stringify({action:"reset",timestamp:now,
    nonce:crypto.randomBytes(16).toString("hex"),sender:props.SENDER,to:"user@example.test",code:"01234567",...changes});
  return {payload,signature:hmac(payload)};
};
const post=req=>script.doPost({postData:{contents:JSON.stringify(req)}});
script.authorizeSender();
const probe=request({action:"check"});
assert.equal(post(probe).receipt,hmac("accepted:"+probe.signature));
const ok=request();
for (const bad of [request({timestamp:0}), request({code:"123"}), request({action:"custom"}),
  request({sender:"other@example.test"}),request({to:"a@example.com,b@example.com"}),
  {...ok,payload:ok.payload+" "}, {}, null]) assert.equal(post(bad).ok,false);
assert.equal(sent.length,0);
assert.equal(post(ok).receipt,hmac("accepted:"+ok.signature));
assert.equal(post(ok).ok,false);
assert.equal(sent.length,1);
assert.equal(sent[0].to,"user@example.test");
assert.match(sent[0].body,/01234567/);
script.MailApp.getRemainingDailyQuota=()=>0;
assert.equal(post(request()).ok,false);
assert.equal(sent.length,1);
assert.equal(post(request({action:"check"})).ok,false);
script.MailApp.getRemainingDailyQuota=()=>100;
for(let i=1;i<20;i++) {
  assert.ok(post(request({action:"check"})).receipt);
  assert.ok(post(request()).receipt);
}
assert.equal(post(request({action:"check"})).ok,false);
assert.equal(post(request()).ok,false);
assert.equal(sent.length,20);
now+=181;
assert.ok(post(request({action:"check"})).receipt);
assert.ok(post(request()).receipt);
assert.equal(sent.length,21);
console.log("Script checks passed");
