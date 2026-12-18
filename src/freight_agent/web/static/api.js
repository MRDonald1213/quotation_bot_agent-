// Shared API client for the local Freight AI Agent backend.
// Every call goes to this same-origin server; the browser never talks to Ollama.
(function (global) {
  "use strict";

  class ApiError extends Error {
    constructor(message, status, type) {
      super(message);
      this.status = status;
      this.type = type || "";
    }
  }

  async function request(path, options) {
    const epoch = window.freightRouteEpoch;
    let response;
    try {
      response = await fetch(path, options);
    } catch (exc) {
      throw new ApiError("backend unreachable: " + exc.message, 0, "NetworkError");
    }
    let payload = null;
    const text = await response.text();
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch (exc) {
        payload = { error: text.slice(0, 400) };
      }
    }
    if (!response.ok) {
      throw new ApiError((payload && payload.error) || ("request failed with status " + response.status),
                         response.status, payload && payload.type);
    }
    if (epoch !== window.freightRouteEpoch) throw new DOMException("Navigation changed", "AbortError");
    return payload;
  }

  function get(path) {
    return request(path, { headers: { Accept: "application/json" } });
  }

  function post(path, body) {
    return request(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body || {}),
    });
  }

  function remove(path) {
    return request(path, { method: "DELETE", headers: { Accept: "application/json" } });
  }

  // One verb for every console action so the backend stays the authority.
  function action(kind, payload) {
    return post("/api/action", Object.assign({ action: kind }, payload || {}));
  }

  async function multipart(path, fields, file, fieldName) {
    const form = new FormData();
    Object.entries(fields || {}).forEach(([key, value]) => {
      if (value !== undefined && value !== null) form.append(key, value);
    });
    if (file) form.append(fieldName || "file", file);
    return request(path, { method: "POST", body: form });
  }

  async function downloadBlob(path, body, filename) {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/octet-stream" },
      body: JSON.stringify(body || {}),
    });
    if (!response.ok) {
      let message = "download failed with status " + response.status;
      try {
        message = (await response.json()).error || message;
      } catch (exc) { /* keep the generic message */ }
      throw new ApiError(message, response.status);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename || "download";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  // One live page at a time. Background Gmail synchronization belongs to the server.
  let stopPolling;
  function stopPagePoll() {
    stopPolling?.();
    stopPolling = undefined;
  }

  function pollPage(refresh, delay) {
    stopPagePoll();
    let timer;
    let pending = false;
    let stopped = false;
    function schedule() {
      if (!stopped && !document.hidden && !pending) timer = setTimeout(tick, delay);
    }
    async function tick() {
      if (pending || stopped || document.hidden) return;
      pending = true;
      try {
        await refresh();
      } catch {
        // A transient failure is retried on the next tick.
      } finally {
        pending = false;
        schedule();
      }
    }
    function visibilityChanged() {
      clearTimeout(timer);
      if (!document.hidden) void tick();
    }
    document.addEventListener("visibilitychange", visibilityChanged);
    stopPolling = () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", visibilityChanged);
    };
    schedule();
  }

  global.api = { ApiError, get, post, remove, multipart, action, downloadBlob, pollPage, stopPagePoll };
})(window);
