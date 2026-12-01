/* REST/SSE wrapper. The app is served by the backend itself, so calls are
   same-origin; the legacy standalone static server on 5301 talks to 5302. */
"use strict";

const API = location.port === "5301" ? "http://127.0.0.1:5302/api" : "/api";

async function api(path, options = {}) {
  const init = { headers: {}, ...options };
  if (init.body && !(init.body instanceof FormData)) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(init.body);
  }
  const res = await fetch(API + path, init);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      if (data.detail) detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch (_) { /* keep statusText */ }
    throw new Error(detail);
  }
  return res.json();
}

function apiFile(path) {
  return API + path;
}

/* Subscribe to backend events; falls back to polling through onFallback(). */
function subscribeEvents(onEvent, onFallback) {
  let source = null;
  let closed = false;

  function fallback() {
    if (closed || onFallback.active) return;
    onFallback.active = true;
    if (source) { source.close(); source = null; }
    const timer = setInterval(onFallback.tick, 1500);
    onFallback.stop = () => { clearInterval(timer); onFallback.active = false; };
  }

  function connect() {
    if (closed) return;
    source = new EventSource(API + "/events");
    source.onmessage = (event) => {
      if (event.data.startsWith("{")) {
        try { onEvent(JSON.parse(event.data)); } catch (_) { /* ignore */ }
      }
    };
    source.onerror = () => {
      if (source) { source.close(); source = null; }
      fallback();
      setTimeout(connect, 5000);
    };
    source.onopen = () => {
      if (onFallback.stop) { onFallback.stop(); onFallback.stop = null; }
    };
  }

  onFallback.tick = () => onEvent({ type: "poll" });
  connect();
  return () => {
    closed = true;
    if (source) source.close();
    if (onFallback.stop) onFallback.stop();
  };
}

function fmtRelative(iso) {
  if (!iso) return "";
  const then = new Date(iso);
  const diff = (Date.now() - then.getTime()) / 1000;
  if (diff < 60) return "刚刚";
  if (diff < 3600) return Math.floor(diff / 60) + " 分钟前";
  if (diff < 86400) return Math.floor(diff / 3600) + " 小时前";
  if (diff < 7 * 86400) return Math.floor(diff / 86400) + " 天前";
  return then.toLocaleDateString("zh-CN", { month: "numeric", day: "numeric" });
}

function fmtDuration(seconds) {
  if (!isFinite(seconds)) return "--:--";
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return m + ":" + String(s).padStart(2, "0");
}
