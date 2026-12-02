/* Audio Studio: application state, rendering and interactions. */
"use strict";

const ICONS = {
  plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
  search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>',
  gear: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.11-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.56-1.11 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h.01a1.7 1.7 0 0 0 1.02-1.56V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v.01a1.7 1.7 0 0 0 1.56 1.02H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1.03z"/></svg>',
  help: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 2.4-3 4"/><circle cx="12" cy="17.5" r=".5"/></svg>',
  send: '<svg viewBox="0 0 24 24"><path d="M3.4 20.4l17.4-7.5a1 1 0 0 0 0-1.8L3.4 3.6a1 1 0 0 0-1.4 1.1L4 12l-2 7.3a1 1 0 0 0 1.4 1.1z"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M7 4.5v15l13-7.5z"/></svg>',
  pause: '<svg viewBox="0 0 24 24"><path d="M7 4h3.5v16H7zM13.5 4H17v16h-3.5z"/></svg>',
  download: '<svg viewBox="0 0 24 24"><path d="M12 3v12m0 0l-5-5m5 5l5-5M4 21h16"/></svg>',
  refresh: '<svg viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-2.6-6.4M21 3v5h-5"/></svg>',
  trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M9 7V4h6v3m-8.5 0l1 13h9l1-13"/></svg>',
  pencil: '<svg viewBox="0 0 24 24"><path d="M17 3l4 4L8 20l-5 1 1-5z"/></svg>',
  pin: '<svg viewBox="0 0 24 24"><path d="M12 17v5M7 9h10M9 3h6l-1 6h3l-5 8-5-8h3z"/></svg>',
  x: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  upload: '<svg viewBox="0 0 24 24"><path d="M12 16V4m0 0L7 9m5-5l5 5M4 20h16"/></svg>',
  chevron: '<svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>',
  wave: '<svg viewBox="0 0 24 24"><path d="M2 12h2m3-4v8m4-12v16m4-13v10m4-7v4m3-2h2"/></svg>',
  warn: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M12 7v6m0 4h.01"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="M4 12.5l5 5L20 6.5"/></svg>',
};

const state = {
  models: [],                 // [{id, name, languages, ...}]
  voices: [],                 // [{id, name, kind, model, ...}]
  samples: [],                // demo clips for option menus [{id, model, language, available}]
  settings: null,
  sessions: [],
  current: null,              // {id, title, model, pinned, segments: [], renders: []}
  voiceSel: {},               // model -> voice_id
  langSel: {},                // model -> language label
  speed: 1.0,
  search: "",
  selectedId: null,           // selected timeline block
  zoom: 80,                   // pixels per second; enough for one readable text line
  playhead: 0,                // seconds
  renderLatest: null,         // latest render row
  llmConfig: null,            // AI endpoint settings (public view)
  storyLoadedFor: null,       // project id whose story details are loaded
};

const el = (id) => document.getElementById(id);

/* ---------------------------------------------------------------- init --- */

async function init() {
  bindStaticEvents();
  await refreshModelsVoicesSettings();
  await loadSessions();
  subscribeEvents(handleEvent, {});
  const input = el("input");
  input.addEventListener("input", () => {
    autoGrow();
    updateSendState();
  });
  initTimeline();
  initStory();
  initVoiceprint();
  initTooltips();
  updateComposer();
  renderSession();
  renderTimeline();
  renderStoryButton();
  updateSendState();
}

let tooltipNode = null;

function setupInfoTips(root) {
  (root || document).querySelectorAll("[data-tip]").forEach((node) => {
    if (!node.hasAttribute("tabindex")) node.tabIndex = 0;
    if (!node.hasAttribute("role")) node.setAttribute("role", "img");
    if (!node.hasAttribute("aria-label")) node.setAttribute("aria-label", node.dataset.tip);
  });
}

function showTooltip(target) {
  if (!tooltipNode) return;
  tooltipNode.textContent = target.dataset.tip;
  tooltipNode.hidden = false;
  tooltipNode.style.left = "0px";
  tooltipNode.style.top = "0px";
  const rect = target.getBoundingClientRect();
  const width = tooltipNode.offsetWidth;
  const height = tooltipNode.offsetHeight;
  const left = Math.max(8, Math.min(window.innerWidth - width - 8,
    rect.left + rect.width / 2 - width / 2));
  let top = rect.bottom + 8;
  if (top + height > window.innerHeight - 8) top = rect.top - height - 8;
  tooltipNode.style.left = left + "px";
  tooltipNode.style.top = Math.max(8, top) + "px";
}

function hideTooltip() {
  if (tooltipNode) tooltipNode.hidden = true;
}

function initTooltips() {
  const tip = document.createElement("div");
  tip.className = "tooltip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  document.body.appendChild(tip);
  tooltipNode = tip;
  document.addEventListener("mouseover", (event) => {
    const target = event.target.closest("[data-tip]");
    if (target) showTooltip(target);
  });
  document.addEventListener("mouseout", (event) => {
    if (event.target.closest("[data-tip]")) hideTooltip();
  });
  document.addEventListener("focusin", (event) => {
    const target = event.target.closest("[data-tip]");
    if (target) showTooltip(target);
  });
  document.addEventListener("focusout", (event) => {
    if (event.target.closest("[data-tip]")) hideTooltip();
  });
  setupInfoTips(document);
}

async function refreshModelsVoicesSettings() {
  const [models, voices, settings, samples] = await Promise.all([
    api("/models"), api("/voices"), api("/settings"), api("/samples"),
  ]);
  state.models = models;
  state.voices = voices;
  state.settings = settings;
  state.samples = samples;
  for (const m of models) {
    if (!state.voiceSel[m.id]) {
      const saved = (settings.default_voice || {})[m.id];
      const voice = voices.find((v) => v.id === saved && v.model === m.id) ||
        voices.find((v) => v.model === m.id && v.kind === "builtin") ||
        voices.find((v) => v.model === m.id);
      state.voiceSel[m.id] = voice ? voice.id : "";
    }
    if (!state.langSel[m.id]) {
      state.langSel[m.id] = (settings.default_language || {})[m.id] || m.default_language;
    }
  }
  state.speed = settings.speed || 1.0;
}

function currentModel() {
  return state.current ? state.current.model : state.settings.default_model;
}

function modelSpec(id) {
  return state.models.find((m) => m.id === id);
}

function modelName(id) {
  const model = (state.models || []).find((item) => item.id === id);
  return model ? model.name : (id === "gpt" ? "GPT-SoVITS v2" : id === "qwen" ? "Qwen3-TTS" : id);
}

const SAMPLE_IDS = {
  gpt: { 英文: "gpt_en", 中文: "gpt_zh", 日文: "gpt_ja" },
  qwen: { 自动: "qwen_zh", 中文: "qwen_zh", 英文: "qwen_en" },
};

function sampleIdFor(model, language) {
  const id = (SAMPLE_IDS[model] || {})[language];
  const sample = state.samples.find((s) => s.id === id && s.available);
  return sample ? sample.id : "";
}

function playSample(sampleId, rate = 1) {
  if (!sampleId) return;
  const audio = new Audio(apiFile("/samples/" + sampleId + "/file"));
  audio.playbackRate = rate;
  audio.play().catch(() => showToast("试听失败"));
}

/* ------------------------------------------------------------ history --- */

async function loadSessions() {
  state.sessions = await api("/sessions" + (state.search ? "?q=" + encodeURIComponent(state.search) : ""));
  if (state.current) {
    const fresh = state.sessions.find((s) => s.id === state.current.id);
    if (fresh) state.current = { ...state.current, ...fresh };
  }
  renderHistory();
}

function renderHistory() {
  const box = el("history");
  const count = el("history-count");
  if (count) count.textContent = state.sessions.length ? String(state.sessions.length) : "";
  box.innerHTML = "";
  if (!state.sessions.length) {
    const empty = document.createElement("div");
    empty.className = "history-empty";
    empty.textContent = state.search ? "没有找到匹配的项目" : "还没有项目";
    box.appendChild(empty);
    return;
  }
  for (const session of state.sessions) {
    const item = document.createElement("div");
    item.className = "history-item" + (state.current && session.id === state.current.id ? " active" : "") +
      (session.pinned ? " pinned" : "");
    item.tabIndex = 0;
    item.setAttribute("role", "button");
    item.setAttribute("aria-current", state.current && session.id === state.current.id ? "true" : "false");
    item.title = session.title || "新项目";
    const label = document.createElement("span");
    label.className = "history-label";
    label.textContent = session.title || "新项目";
    const time = document.createElement("span");
    time.className = "history-time";
    time.textContent = fmtRelative(session.updated_at);

    const menuBtn = document.createElement("button");
    menuBtn.className = "icon-btn mini history-menu-btn";
    menuBtn.title = "更多";
    menuBtn.setAttribute("aria-label", "项目操作");
    menuBtn.innerHTML = '<svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/></svg>';
    menuBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      openHistoryMenu(item, session);
    });

    item.append(label, time, menuBtn);
    item.addEventListener("click", () => selectSession(session.id));
    item.addEventListener("keydown", (event) => {
      if (event.target.closest("button")) return;
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        event.stopPropagation();
        selectSession(session.id);
      }
    });
    box.appendChild(item);
  }
}

function openHistoryMenu(item, session) {
  document.querySelectorAll(".history-menu").forEach((m) => m.remove());
  const menu = document.createElement("div");
  menu.className = "history-menu";
  menu.innerHTML =
    '<button data-pin>' + (session.pinned ? "取消置顶" : "置顶") + "</button>" +
    '<button data-rename>重命名</button>' +
    '<button class="danger" data-del>删除</button>';
  item.appendChild(menu);
  menu.addEventListener("click", (event) => event.stopPropagation());
  menu.querySelector("[data-pin]").addEventListener("click", async () => {
    menu.remove();
    await togglePin(session.id);
  });
  menu.querySelector("[data-rename]").addEventListener("click", () => {
    menu.remove();
    const label = item.querySelector(".history-label");
    const input = document.createElement("input");
    input.className = "history-rename";
    input.value = session.title || "";
    label.replaceWith(input);
    input.focus();
    input.select();
    const commit = async () => {
      const value = input.value.trim();
      if (value && value !== session.title) {
        try { await api("/sessions/" + session.id, { method: "PATCH", body: { title: value.slice(0, 100) } }); } catch (_) {}
      }
      await loadSessions();
    };
    input.addEventListener("blur", commit);
    input.addEventListener("keydown", (e) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === "Enter") input.blur();
    });
  });
  const del = menu.querySelector("[data-del]");
  del.addEventListener("click", async () => {
    if (!del.dataset.confirmed) {
      del.dataset.confirmed = "1";
      del.textContent = "确认删除？";
      setTimeout(() => { if (del.isConnected) { delete del.dataset.confirmed; del.textContent = "删除"; } }, 3000);
      return;
    }
    menu.remove();
    try { await deleteSession(session.id); } catch (error) { showToast(error.message); }
  });
  setTimeout(() => {
    document.addEventListener("click", function closer() {
      menu.remove();
      document.removeEventListener("click", closer);
    }, { once: true });
  }, 0);
}

async function selectSession(id) {
  setSidebarOpen(false);
  if (state.current && state.current.id === id) return;
  const session = state.sessions.find((s) => s.id === id);
  const [segments, renders] = await Promise.all([
    api("/sessions/" + id + "/segments"),
    api("/sessions/" + id + "/renders"),
  ]);
  pausePlayback();
  state.current = { ...session, segments, renders };
  state.selectedId = null;
  state.playhead = 0;
  state.renderLatest = renders[0] || null;
  state.storyLoadedFor = null;
  renderHistory();
  renderSession();
  renderTimeline();
  const timelineScroll = el("timeline-scroll");
  if (timelineScroll) { timelineScroll.scrollTop = 0; timelineScroll.scrollLeft = 0; }
  await loadStory(id);
  renderStoryButton();
}

async function createSession(title) {
  const body = { model: currentModel() };
  if (title && title.trim()) body.title = title.trim().slice(0, 100);
  const session = await api("/sessions", { method: "POST", body });
  await loadSessions();
  pausePlayback();
  state.current = { ...session, segments: [], renders: [] };
  state.selectedId = null;
  state.playhead = 0;
  state.renderLatest = null;
  state.storyLoadedFor = null;
  renderHistory();
  renderSession();
  renderTimeline();
  const timelineScroll = el("timeline-scroll");
  if (timelineScroll) { timelineScroll.scrollTop = 0; timelineScroll.scrollLeft = 0; }
  renderStoryButton();
  el("input").focus();
  return session;
}

async function deleteSession(id) {
  await api("/sessions/" + id, { method: "DELETE" });
  if (state.current && state.current.id === id) {
    pausePlayback();
    state.current = null;
    state.storyLoadedFor = null;
  }
  await loadSessions();
  if (!state.current) {
    renderSession();
    renderTimeline();
    const timelineScroll = el("timeline-scroll");
    if (timelineScroll) { timelineScroll.scrollTop = 0; timelineScroll.scrollLeft = 0; }
    renderStoryButton();
  }
}

async function togglePin(id) {
  const session = state.sessions.find((s) => s.id === id);
  const updated = await api("/sessions/" + id, { method: "PATCH", body: { pinned: !session.pinned } });
  Object.assign(session, updated);
  await loadSessions();
}

async function switchModel(modelId) {
  if (!state.current) return;
  const updated = await api("/sessions/" + state.current.id, { method: "PATCH", body: { model: modelId } });
  state.current.model = updated.model;
  await loadSessions();
  renderSession();
  updateComposer();
}

/* ------------------------------------------------------- main window --- */

function renderSession() {
  const title = el("session-title");
  const input = el("input");
  if (input) {
    input.placeholder = state.current
      ? "输入要合成的文本，Enter 添加为时间轴上的文字块…"
      : "输入文字，自动创建项目并生成语音…";
  }
  if (!state.current) {
    title.textContent = "";
    title.contentEditable = "false";
    title.removeAttribute("title");
    document.title = "Audio Studio";
    updateTopActions();
    return;
  }
  if (document.activeElement !== title) {
    title.textContent = state.current.title || "新项目";
    title.contentEditable = "true";
    title.title = "点击重命名";
    document.title = (state.current.title || "新项目") + " · Audio Studio";
  }
  updateTopActions();
}

function updateTopActions() {
  const synth = el("btn-synth-all");
  const render = el("btn-render");
  if (!synth || !render) return;
  const hasProject = !!state.current;
  const segments = segmentsNow();
  const speech = segments.filter((seg) => seg.kind === "tts");
  const pending = speech.some((seg) => seg.status !== "done");
  const rendering = state.renderLatest &&
    (state.renderLatest.status === "queued" || state.renderLatest.status === "running");
  synth.disabled = !hasProject || !speech.length || !pending;
  synth.title = !hasProject ? "请先选择或新建项目"
    : !speech.length ? "没有文字段需要生成"
    : !pending ? "所有文字段都已生成" : "只生成缺失或修改过的文字段";
  render.disabled = !hasProject || !segments.length || pending || !!rendering;
  render.title = !hasProject ? "请先选择或新建项目"
    : !segments.length ? "时间轴还没有内容"
    : pending ? "请先完成所有文字段生成"
    : rendering ? "正在合成成品…" : "将时间轴合成为完整音频";
}

/* ----------------------------------------------------------- composer --- */

function updateComposer() {
  const model = modelSpec(currentModel());
  el("chip-model").innerHTML = (model ? model.name : "") + " " + ICONS.chevron;
  const voice = state.voices.find((v) => v.id === state.voiceSel[currentModel()]);
  el("chip-voice").innerHTML = (voice ? voice.name : "声音") + " " + ICONS.chevron;
  el("chip-lang").innerHTML = (state.langSel[currentModel()] || "语言") + " " + ICONS.chevron;
  el("chip-speed").textContent = state.speed + "x";
}

function autoGrow() {
  const input = el("input");
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 180) + "px";
}

function updateSendState() {
  const input = el("input");
  const send = el("send");
  if (input && send) send.disabled = !input.value.trim();
}

async function send() {
  const input = el("input");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  autoGrow();
  updateSendState();
  if (!state.current) await createSession();
  await timelineAddText(text);
}

/* ------------------------------------------------------------ events --- */

function handleEvent(event) {
  if (handleTimelineEvent(event)) return;
  if (event.type === "session") {
    if (state.current && state.current.id === event.session.id) {
      Object.assign(state.current, event.session);
      renderSession();
      renderStoryButton();
    }
    loadSessions().catch(() => {});
  }
}

/* ----------------------------------------------------------- popovers --- */

function openPopover(html, anchor) {
  closePopover();
  const pop = el("dropdowns");
  pop.innerHTML = html;
  pop.hidden = false;
  pop.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", closePopover));
}

function closePopover() {
  el("dropdowns").hidden = true;
  el("dropdowns").innerHTML = "";
}

function popoverModel() {
  const items = state.models.map((m) => {
    const sampleId = sampleIdFor(m.id, (state.langSel[m.id] || m.default_language));
    return '<div class="pop-item" data-model="' + m.id + '" role="button" tabindex="0">' +
      (m.id === currentModel() ? '<span class="check">' + ICONS.check + "</span>" : '<span class="check"></span>') +
      "<span>" + m.name + "</span>" +
      '<span class="pop-sub">' + m.languages.join(" / ") + "</span>" +
      (sampleId ? '<span class="icon-btn mini preview" data-sample="' + sampleId + '" title="试听">' + ICONS.play + "</span>" : "") +
      "</div>";
  }).join("");
  openPopover(items);
  el("dropdowns").querySelectorAll("[data-model]").forEach((item) => {
    item.addEventListener("click", async (event) => {
      if (event.target.closest("[data-sample]")) return;
      closePopover();
      if (item.dataset.model === currentModel()) return;
      if (state.current) await switchModel(item.dataset.model);
      else {
        state.settings = await api("/settings", { method: "PUT", body: { values: { default_model: item.dataset.model } } });
      }
      updateComposer();
    });
  });
  bindSamplePreviews();
}

function bindSamplePreviews() {
  el("dropdowns").querySelectorAll("[data-sample]").forEach((btn) => {
    btn.addEventListener("click", (event) => {
      event.stopPropagation();
      playSample(btn.dataset.sample);
    });
  });
}

function popoverVoice() {
  const model = currentModel();
  const voices = state.voices.filter((v) => v.model === model);
  const items = voices.map((v) =>
    '<div class="pop-item" data-voice="' + v.id + '" role="button" tabindex="0">' +
    (v.id === state.voiceSel[model] ? '<span class="check">' + ICONS.check + "</span>" : '<span class="check"></span>') +
    "<span>" + v.name + "</span>" +
    '<span class="pop-sub">' + (v.kind === "builtin" ? "内置" : "个人") + "</span>" +
    '<span class="icon-btn mini preview" data-preview="' + v.id + '" title="试听">' + ICONS.play + "</span></div>").join("");
  openPopover(items + '<button class="pop-item accent" data-upload>'+ICONS.upload+'<span>添加我的声纹…</span></button>');
  el("dropdowns").querySelectorAll("[data-voice]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.voiceSel[model] = btn.dataset.voice;
      closePopover();
      updateComposer();
      await saveVoiceDefault();
    });
  });
  el("dropdowns").querySelectorAll("[data-preview]").forEach((btn) => {
    btn.addEventListener("click", (event) => {
      event.stopPropagation();
      const audio = new Audio(apiFile("/voices/" + btn.dataset.preview + "/file"));
      audio.play().catch(() => showToast("试听失败"));
    });
  });
  const upload = el("dropdowns").querySelector("[data-upload]");
  if (upload) upload.addEventListener("click", () => { closePopover(); openUploadModal(); });
}

async function saveVoiceDefault() {
  const defaults = { ...(state.settings.default_voice || {}) };
  defaults[currentModel()] = state.voiceSel[currentModel()];
  state.settings = await api("/settings", { method: "PUT", body: { values: { default_voice: defaults } } });
}

function popoverLanguage() {
  const model = currentModel();
  const spec = modelSpec(model);
  const items = spec.languages.map((lang) => {
    const sampleId = sampleIdFor(model, lang);
    return '<div class="pop-item" data-lang="' + lang + '" role="button" tabindex="0">' +
      (lang === state.langSel[model] ? '<span class="check">' + ICONS.check + "</span>" : '<span class="check"></span>') +
      "<span>" + lang + "</span>" +
      (sampleId ? '<span class="pop-sub"></span><span class="icon-btn mini preview" data-sample="' + sampleId + '" title="试听">' + ICONS.play + "</span>" : "") +
      "</div>";
  }).join("");
  openPopover(items);
  el("dropdowns").querySelectorAll("[data-lang]").forEach((item) => {
    item.addEventListener("click", async (event) => {
      if (event.target.closest("[data-sample]")) return;
      state.langSel[model] = item.dataset.lang;
      closePopover();
      updateComposer();
      const langs = { ...(state.settings.default_language || {}) };
      langs[model] = item.dataset.lang;
      state.settings = await api("/settings", { method: "PUT", body: { values: { default_language: langs } } });
    });
  });
  bindSamplePreviews();
}

function popoverSpeed() {
  const html =
    '<div class="speed-pop"><div class="speed-value">' + state.speed.toFixed(2) + "x</div>" +
    '<input type="range" min="0.5" max="2" step="0.05" value="' + state.speed + '">' +
    '<div class="speed-actions"><button class="btn" id="speed-audition">' + ICONS.play + " 试听</button>" +
    '<button class="btn primary" data-close>确定</button></div></div>';
  openPopover(html);
  const range = el("dropdowns").querySelector("input");
  range.addEventListener("input", () => {
    el("dropdowns").querySelector(".speed-value").textContent = parseFloat(range.value).toFixed(2) + "x";
  });
  el("dropdowns").querySelector("#speed-audition").addEventListener("click", () => {
    const model = currentModel();
    const sampleId = sampleIdFor(model, state.langSel[model] || "");
    if (sampleId) {
      playSample(sampleId, parseFloat(range.value));
    } else {
      const voice = state.voices.find((v) => v.id === state.voiceSel[model]);
      if (!voice) return showToast("没有可试听的示例");
      const audio = new Audio(apiFile("/voices/" + voice.id + "/file"));
      audio.playbackRate = parseFloat(range.value);
      audio.play().catch(() => showToast("试听失败"));
    }
  });
  el("dropdowns").querySelector("[data-close]").addEventListener("click", async () => {
    state.speed = parseFloat(range.value);
    closePopover();
    updateComposer();
    state.settings = await api("/settings", { method: "PUT", body: { values: { speed: state.speed } } });
  });
}

/* ------------------------------------------------------------ modals --- */

let modalReturnFocus = null;

function openModal(html) {
  if (!el("dropdowns").hidden) closePopover();
  const modal = el("modal");
  modalReturnFocus = document.activeElement;
  setSidebarOpen(false);
  modal.innerHTML = html;
  modal.hidden = false;
  modal.removeAttribute("aria-labelledby");
  const panel = modal.querySelector(".modal-panel");
  const heading = panel && panel.querySelector(".modal-head h2");
  if (heading) {
    if (!heading.id) heading.id = "modal-title";
    modal.setAttribute("aria-labelledby", heading.id);
  }
  modal.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", closeModal));
  setupInfoTips(modal);
  const visible = (node) => node.offsetParent !== null;
  const fields = [...modal.querySelectorAll(
    "input:not([type='hidden']):not([disabled]), textarea:not([disabled]), select:not([disabled])")]
    .filter(visible);
  const actions = [...modal.querySelectorAll(
    ".modal-foot .btn.primary:not([disabled]), .modal-foot .btn:not([disabled]), " +
    ".btn.primary:not([disabled]), .modal-head .icon-btn:not([disabled])")].filter(visible);
  const focusTarget = fields[0] || actions[0];
  if (focusTarget) requestAnimationFrame(() => focusTarget.focus());
}

function closeModal() {
  const modal = el("modal");
  const returnFocus = modalReturnFocus;
  hideTooltip();
  modal.hidden = true;
  modal.innerHTML = "";
  modal.removeAttribute("aria-labelledby");
  modalReturnFocus = null;
  const targetVisible = returnFocus && document.contains(returnFocus) &&
    returnFocus.getClientRects().length > 0 &&
    getComputedStyle(returnFocus).visibility !== "hidden";
  if (targetVisible) {
    try { returnFocus.focus(); } catch (_) { /* ignore */ }
  } else {
    const toggle = el("btn-sidebar");
    if (toggle && toggle.getClientRects().length) {
      try { toggle.focus(); } catch (_) { /* ignore */ }
    }
  }
}

function trapModalFocus(event) {
  const modal = el("modal");
  const focusables = [...modal.querySelectorAll(
    "button:not([disabled]), [href], input:not([disabled]):not([type='hidden']), " +
    "select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])")]
    .filter((node) => node.offsetParent !== null);
  if (!focusables.length) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (!modal.contains(document.activeElement)) {
    event.preventDefault();
    first.focus();
    return;
  }
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function setSidebarOpen(open) {
  document.body.classList.toggle("sidebar-open", !!open);
  const toggle = el("btn-sidebar");
  if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
}

function openSettings(activeTab = "params") {
  const tabs = [["params", "模型参数"], ["voices", "声音管理"], ["data", "数据管理"], ["ai", "AI 接口"]];
  if (!tabs.some(([id]) => id === activeTab)) activeTab = "params";
  openModal(
    '<div class="modal-panel wide">' +
    '<div class="modal-head"><h2>设置</h2><button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body tabs">' +
    '<nav class="tab-nav" role="tablist" aria-label="设置分类">' + tabs.map(([id, name]) =>
      '<button class="tab" role="tab" id="tab-' + id + '" data-tab="' + id + '" aria-controls="pane-' + id +
      '" aria-selected="false">' + name + "</button>").join("") + "</nav>" +
    '<div class="tab-content" id="pane-params" role="tabpanel" aria-labelledby="tab-params" data-content="params">' + paramsPane() + "</div>" +
    '<div class="tab-content" id="pane-voices" role="tabpanel" aria-labelledby="tab-voices" data-content="voices" hidden>' + voicesPane() + "</div>" +
    '<div class="tab-content" id="pane-data" role="tabpanel" aria-labelledby="tab-data" data-content="data" hidden>' + dataPane() + "</div>" +
    '<div class="tab-content" id="pane-ai" role="tabpanel" aria-labelledby="tab-ai" data-content="ai" hidden>' + aiPane() + "</div>" +
    "</div></div>");
  el("modal").querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      el("modal").querySelectorAll(".tab").forEach((t) => {
        t.classList.toggle("active", t === tab);
        t.setAttribute("aria-selected", t === tab ? "true" : "false");
      });
      el("modal").querySelectorAll(".tab-content").forEach((c) => { c.hidden = c.dataset.content !== tab.dataset.tab; });
    });
  });
  el("modal").querySelectorAll(".tab").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.tab === activeTab);
    tab.setAttribute("aria-selected", tab.dataset.tab === activeTab ? "true" : "false");
  });
  el("modal").querySelectorAll(".tab-content").forEach((c) => { c.hidden = c.dataset.content !== activeTab; });
  const tabNav = el("modal").querySelector(".tab-nav");
  if (tabNav) {
    tabNav.addEventListener("keydown", (event) => {
      if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      const tabs = [...tabNav.querySelectorAll(".tab")];
      const current = tabs.indexOf(document.activeElement);
      const step = event.key === "ArrowUp" || event.key === "ArrowLeft" ? -1 : 1;
      const next = tabs[(current + step + tabs.length) % tabs.length];
      if (next) { next.focus(); next.click(); }
    });
  }
  bindSettingsPanes();
}

function aiPane() {
  return '<section class="pane-section"><h3>DeepSeek / OpenAI 兼容接口 ' +
    '<span class="info-tip" data-tip="API Key 使用 Windows 当前用户 DPAPI 加密，只保存在本机；' +
    '只有点击「AI 生成分镜」时，剧情文本才会发送到这个接口。">!</span></h3>' +
    '<label class="field"><span>接口地址</span><input id="llm-base" type="text" placeholder="https://api.deepseek.com"></label>' +
    '<label class="field"><span>模型</span><input id="llm-model" type="text" placeholder="deepseek-flash"></label>' +
    '<label class="field"><span>API Key</span><input id="llm-key" type="password" autocomplete="new-password" placeholder="输入 API Key"></label>' +
    '<p class="muted" id="llm-status">尚未配置 API Key。</p>' +
    '<div class="field"><span>导入</span><button class="btn small" id="llm-import">从其他项目的 model-config.json 导入</button>' +
    '<input id="llm-file" type="file" accept=".json,application/json" hidden></div></section>' +
    '<div class="modal-foot"><button class="btn danger" id="llm-clear">清除密钥</button>' +
    '<button class="btn" id="llm-save">保存</button>' +
    '<button class="btn primary" id="llm-test">保存并测试</button></div>';
}

const NUMERIC_PARAMS = {
  top_k: "top_k", top_p: "top_p", temperature: "温度", seed: "种子",
  repetition_penalty: "重复惩罚", max_new_tokens: "最大 token",
};

function paramsPane() {
  const s = state.settings;
  const speed = s.speed || 1.0;
  const rows = state.models.map((m) => {
    const p = (s.params || {})[m.id] || {};
    const inputs = Object.keys(m.params).filter((key) => key in NUMERIC_PARAMS).map((key) =>
      '<label class="field"><span>' + NUMERIC_PARAMS[key] + "</span>" +
      '<input type="number" step="any" data-model="' + m.id + '" data-param="' + key + '" value="' + p[key] + '"></label>'
    ).join("");
    return '<section class="pane-section"><h3>' + m.name + "</h3>" + inputs + "</section>";
  }).join("");
  return rows +
    '<section class="pane-section"><h3>通用</h3>' +
    '<label class="field"><span>语速</span><input type="range" id="set-speed" min="0.5" max="2" step="0.05" value="' + speed + '"><b id="set-speed-val">' + parseFloat(speed).toFixed(2) + "x</b></label>" +
    '<label class="field check"><input type="checkbox" id="set-autoplay"' + (s.autoplay ? " checked" : "") + "><span>生成完成后自动播放</span></label>" +
    "</section>" +
    '<div class="modal-foot"><button class="btn primary" id="save-settings">保存</button></div>';
}

function voicesPane() {
  const rows = state.voices.map((v) =>
    '<div class="voice-row" data-voice="' + v.id + '">' +
    '<button class="icon-btn preview" data-preview="' + v.id + '" title="试听">' + ICONS.play + "</button>" +
    '<span class="voice-name">' + v.name + "</span>" +
    '<span class="badge ghost">' + modelName(v.model) + "</span>" +
    '<span class="badge ghost">' + (v.kind === "builtin" ? "示例" : "我的") + "</span>" +
    (v.kind === "personal" ? '<button class="icon-btn" data-rename title="改名">' + ICONS.pencil + "</button>" : "") +
    (v.kind === "personal" ? '<button class="icon-btn danger" data-delvoice title="删除">' + ICONS.trash + "</button>" : "") +
    "</div>").join("");
  return '<section class="pane-section"><h3>添加我的声纹</h3>' +
    '<div class="dropzone" id="voice-drop">' + ICONS.upload +
    "<span>拖入 WAV，或点击选择录音</span>" +
    '<small>3–30 秒 · 单人清晰 · 附逐字文本 · 仅本机使用</small></div></section>' +
    '<section class="pane-section"><h3>参考声音（点击 ▶ 试听）</h3>' + (rows || "<p class=muted>暂无声音</p>") +
    "</section>";
}

function dataPane() {
  return '<section class="pane-section"><h3>存储</h3>' +
    '<p class="muted">数据库与音频保存在：<code id="data-dir"></code></p>' +
    '<p class="muted">每日自动备份一次，保留最近 30 份；可在「立即备份」或「导出数据」后复制压缩包保存到其他位置。</p>' +
    "</section><div class=modal-foot>" +
    '<button class="btn" id="backup-btn">立即备份</button> ' +
    '<a class="btn" href="' + apiFile("/backup/zip") + '">导出数据 (zip)</a></div>';
}

function bindSettingsPanes() {
  const speedRange = el("set-speed");
  if (speedRange) speedRange.addEventListener("input", () => { el("set-speed-val").textContent = parseFloat(speedRange.value).toFixed(2) + "x"; });
  const save = el("save-settings");
  if (save) save.addEventListener("click", async () => {
    const params = {};
    el("modal").querySelectorAll("[data-param]").forEach((input) => {
      const value = parseFloat(input.value);
      if (!isFinite(value)) return;
      const model = input.dataset.model;
      params[model] = params[model] || {};
      params[model][input.dataset.param] = value;
    });
    const values = { params };
    if (speedRange) values.speed = parseFloat(speedRange.value);
    const autoplay = el("set-autoplay");
    if (autoplay) values.autoplay = autoplay.checked;
    try {
      state.settings = await api("/settings", { method: "PUT", body: { values } });
      showToast("已保存");
      closeModal();
    } catch (error) { showToast(error.message); }
  });
  el("modal").querySelectorAll("[data-preview]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const audio = new Audio(apiFile("/voices/" + btn.dataset.preview + "/file"));
      audio.play().catch(() => showToast("试听失败"));
    });
  });
  el("modal").querySelectorAll("[data-rename]").forEach((btn) => {
    btn.addEventListener("click", () => renameVoice(btn.closest(".voice-row")));
  });
  el("modal").querySelectorAll("[data-delvoice]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!btn.classList.contains("confirm")) {
        btn.classList.add("confirm");
        btn.title = "再次点击确认删除";
        setTimeout(() => { btn.classList.remove("confirm"); btn.title = "删除"; }, 3000);
        return;
      }
      try {
        await api("/voices/" + btn.closest(".voice-row").dataset.voice, { method: "DELETE" });
        await refreshModelsVoicesSettings();
        el("modal").querySelector('[data-content="voices"]').innerHTML = voicesPane();
        bindSettingsPanes();
        updateComposer();
      } catch (error) { showToast(error.message); }
    });
  });
  const dropzone = el("voice-drop");
  if (dropzone) {
    dropzone.addEventListener("click", () => { closeModal(); openUploadModal(); });
    dropzone.addEventListener("dragover", (event) => { event.preventDefault(); dropzone.classList.add("over"); });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("over"));
    dropzone.addEventListener("drop", (event) => {
      event.preventDefault();
      dropzone.classList.remove("over");
      const file = event.dataTransfer.files && event.dataTransfer.files[0];
      closeModal();
      openUploadModal(file || null);
    });
  }
  const backupBtn = el("backup-btn");
  if (backupBtn) backupBtn.addEventListener("click", async () => {
    try { const r = await api("/backup", { method: "POST" }); showToast("已备份：" + r.file); } catch (error) { showToast(error.message); }
  });
  bindAiPane();
  api("/health").then((h) => {
    const dir = el("data-dir");
    if (dir) dir.textContent = h.data_dir;
  }).catch(() => {});
}

function bindAiPane() {
  const saveButton = el("llm-save");
  if (!saveButton) return;
  api("/llm/config").then((config) => {
    state.llmConfig = config;
    if (document.activeElement !== el("llm-base")) el("llm-base").value = config.base_url || "";
    if (document.activeElement !== el("llm-model")) el("llm-model").value = config.model || "";
    el("llm-key").placeholder = config.has_key ? "已保存；留空保持不变" : "输入 API Key";
    el("llm-status").textContent = config.configured
      ? "已配置：" + config.model + " · 密钥已保存"
      : (config.has_key ? "已保存密钥，但配置不完整" : "尚未配置 API Key。");
  }).catch(() => {});

  const save = async (test) => {
    const base = el("llm-base").value.trim();
    const model = el("llm-model").value.trim();
    const key = el("llm-key").value.trim();
    try {
      const config = await api("/llm/config", {
        method: "PUT", body: { base_url: base, model, api_key: key },
      });
      state.llmConfig = config;
      el("llm-key").value = "";
      el("llm-key").placeholder = config.has_key ? "已保存；留空保持不变" : "输入 API Key";
        if (!test) {
        el("llm-status").textContent = "已保存。";
        showToast("AI 接口已保存");
        return;
      }
      el("llm-status").textContent = "正在测试连接…";
      try {
        const result = await api("/llm/test", { method: "POST" });
        el("llm-status").textContent = "连接成功：" + result.model + "（" + result.latency_ms + " ms）";
        showToast("连接成功");
      } catch (error) {
        el("llm-status").textContent = error.message;
        showToast(error.message);
      }
    } catch (error) {
      el("llm-status").textContent = error.message;
      showToast(error.message);
    }
  };
  saveButton.addEventListener("click", () => save(false));
  const testButton = el("llm-test");
  if (testButton) testButton.addEventListener("click", () => save(true));
  const clearButton = el("llm-clear");
  if (clearButton) clearButton.addEventListener("click", async () => {
    if (!clearButton.dataset.confirmed) {
      clearButton.dataset.confirmed = "1";
      clearButton.classList.add("confirm");
      clearButton.textContent = "确认清除？";
      clearButton.title = "再次点击确认清除 API Key";
      setTimeout(() => {
        if (!clearButton.isConnected) return;
        delete clearButton.dataset.confirmed;
        clearButton.classList.remove("confirm");
        clearButton.textContent = "清除密钥";
        clearButton.title = "";
      }, 3000);
      return;
    }
    delete clearButton.dataset.confirmed;
    clearButton.classList.remove("confirm");
    clearButton.textContent = "清除密钥";
    clearButton.title = "";
    try {
      const config = await api("/llm/config", {
        method: "PUT",
        body: {
          base_url: el("llm-base").value.trim() || "https://api.deepseek.com",
          model: el("llm-model").value.trim() || "deepseek-flash",
          api_key: "", clear_key: true,
        },
      });
      state.llmConfig = config;
      el("llm-key").value = "";
      el("llm-key").placeholder = "输入 API Key";
      el("llm-status").textContent = "密钥已清除。";
      } catch (error) {
      showToast(error.message);
    }
  });
  const importButton = el("llm-import");
  const importFile = el("llm-file");
  if (importButton && importFile) {
    importButton.addEventListener("click", () => importFile.click());
    importFile.addEventListener("change", async () => {
      const file = importFile.files[0];
      importFile.value = "";
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      try {
        const config = await api("/llm/import", { method: "POST", body: form });
        state.llmConfig = config;
        el("llm-base").value = config.base_url || "";
        el("llm-model").value = config.model || "";
        el("llm-key").value = "";
        el("llm-key").placeholder = config.has_key ? "已保存；留空保持不变" : "输入 API Key";
        el("llm-status").textContent = "已导入：" + config.model + (config.has_key ? " · 密钥已保存" : " · 无密钥");
            showToast("已导入 AI 接口配置");
      } catch (error) {
        el("llm-status").textContent = error.message;
        showToast(error.message);
      }
    });
  }
}

async function renameVoice(row) {
  const nameEl = row.querySelector(".voice-name");
  const input = document.createElement("input");
  input.className = "rename-input";
  input.value = nameEl.textContent;
  nameEl.replaceWith(input);
  input.focus();
  input.select();
  const commit = async () => {
    try {
      await api("/voices/" + row.dataset.voice, { method: "PATCH", body: { name: input.value.trim() || "我的声音" } });
      await refreshModelsVoicesSettings();
      el("modal").querySelector('[data-content="voices"]').innerHTML = voicesPane();
      bindSettingsPanes();
      updateComposer();
    } catch (error) { showToast(error.message); }
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", (event) => { if (event.key === "Enter") input.blur(); });
}

function openUploadModal(initialFile) {
  openModal(
    '<div class="modal-panel"><div class="modal-head"><h2>添加我的声纹</h2>' +
    '<button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body"><form id="upload-form">' +
    '<label class="field"><span>录音 WAV *</span><input type="file" name="file" id="voice-file" accept=".wav,audio/wav" required></label>' +
    '<div id="voice-preview" class="voice-preview muted">选择录音后可在此试听</div>' +
    '<label class="field"><span>名称</span><input type="text" name="name" placeholder="我的声音"></label>' +
    '<label class="field"><span>模型</span><select name="model">' +
    state.models.map((m) => '<option value="' + m.id + '"' + (m.id === currentModel() ? " selected" : "") + ">" + m.name + "</option>").join("") +
    "</select></label>" +
    '<label class="field"><span>逐字转写（Qwen 必需）</span><textarea name="transcript" rows="3" placeholder="录音里说的每个字，例如：今天天气很好。"></textarea></label>' +
    '<p class="muted">要求：3–30 秒、单个说话人、环境安静。仅保存在本机，不会上传到任何外部服务。</p>' +
    "</form></div><div class=modal-foot>" +
    '<button class="btn" data-close>取消</button> <button class="btn primary" id="do-upload">添加</button></div></div>');
  const fileInput = el("voice-file");
  if (initialFile) {
    const transfer = new DataTransfer();
    transfer.items.add(initialFile);
    fileInput.files = transfer.files;
  }
  const showPreview = () => {
    const box = el("voice-preview");
    box.innerHTML = "";
    const file = fileInput.files[0];
    if (!file) { box.textContent = "选择录音后可在此试听"; return; }
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.src = URL.createObjectURL(file);
    box.appendChild(audio);
  };
  fileInput.addEventListener("change", showPreview);
  showPreview();
  el("do-upload").addEventListener("click", async () => {
    const form = el("upload-form");
    if (!form.reportValidity()) return;
    const data = new FormData(form);
    try {
      await api("/voices", { method: "POST", body: data });
      await refreshModelsVoicesSettings();
      closeModal();
      updateComposer();
      showToast("已添加声纹");
    } catch (error) { showToast(error.message); }
  });
}

function openHelp() {
  openModal('<div class="modal-panel wide"><div class="modal-head"><h2>帮助</h2>' +
    '<button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body tabs"><nav class="tab-nav" id="help-nav" role="tablist" aria-label="帮助分类"></nav>' +
    '<div class="tab-content doc" id="help-body" role="tabpanel"></div></div></div>');
  api("/help").then((data) => {
    const nav = el("help-nav");
    const names = { quickstart: "快速开始", models: "模型与参数", voices: "录制参考声音", settings: "设置说明", backup: "数据备份与恢复", faq: "常见问题" };
    const order = ["quickstart", "models", "voices", "settings", "backup", "faq"];
    const pages = [...data.pages].sort((a, b) => {
      const left = order.indexOf(a);
      const right = order.indexOf(b);
      return (left < 0 ? 99 : left) - (right < 0 ? 99 : right);
    });
    pages.forEach((page) => {
      const btn = document.createElement("button");
      btn.className = "tab";
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", "false");
      btn.textContent = names[page] || page;
      btn.addEventListener("click", () => loadHelpPage(page, btn));
      nav.appendChild(btn);
    });
    nav.addEventListener("keydown", (event) => {
      if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
      const tabs = [...nav.querySelectorAll(".tab")];
      if (!tabs.length) return;
      event.preventDefault();
      const current = tabs.indexOf(document.activeElement);
      const step = event.key === "ArrowUp" || event.key === "ArrowLeft" ? -1 : 1;
      const next = tabs[(current + step + tabs.length) % tabs.length];
      if (next) { next.focus(); next.click(); }
    });
    if (pages.length) loadHelpPage(pages[0], nav.firstChild);
    else el("help-body").innerHTML = "<p class=muted>暂无文档</p>";
  }).catch((error) => showToast(error.message));
}

function loadHelpPage(page, btn) {
  el("help-nav").querySelectorAll(".tab").forEach((t) => {
    t.classList.toggle("active", t === btn);
    t.setAttribute("aria-selected", t === btn ? "true" : "false");
  });
  api("/help/" + page).then((data) => {
    el("help-body").innerHTML = renderMarkdown(data.content);
  }).catch((error) => { el("help-body").textContent = error.message; });
}

/* ------------------------------------------------------------- misc --- */

function openExitConfirm() {
  openModal(
    '<div class="modal-panel small"><div class="modal-head"><h2>退出 Audio Studio</h2>' +
    '<button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body"><p class="muted">将停止后端与模型进程。正在生成的任务会中断。</p></div>' +
    '<div class="modal-foot"><button class="btn" data-close>取消</button>' +
    '<button class="btn danger" id="confirm-exit">退出</button></div></div>');
  el("confirm-exit").addEventListener("click", exitApp);
}

async function exitApp() {
  const button = el("confirm-exit");
  if (button) { button.disabled = true; button.textContent = "正在退出…"; }
  const bridge = window.pywebview && window.pywebview.api;
  if (bridge && typeof bridge.quit === "function") {
    try { await bridge.quit(); return; } catch (_) { /* fall through */ }
  }
  try { await api("/shutdown", { method: "POST" }); } catch (_) { /* already down */ }
  try { window.close(); } catch (_) { /* ignore */ }
  showExitScreen();
}

function showExitScreen() {
  closeModal();
  const screen = document.createElement("div");
  screen.className = "exit-screen";
  screen.innerHTML =
    '<div class="exit-card"><div class="logo"></div>' +
    "<h2>已退出</h2><p>后台服务已停止，可以关闭此窗口。</p></div>";
  document.body.appendChild(screen);
}

function showToast(message) {
  const toast = el("toast");
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => { toast.hidden = true; }, 3500);
}

function bindStaticEvents() {
  el("new-session").addEventListener("click", openNewProjectDialog);
  el("send").addEventListener("click", send);
  el("input").addEventListener("keydown", (event) => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  });
  el("search").addEventListener("input", (event) => { state.search = event.target.value.trim(); loadSessions(); });
  el("chip-model").addEventListener("click", popoverModel);
  el("chip-voice").addEventListener("click", popoverVoice);
  el("chip-lang").addEventListener("click", popoverLanguage);
  el("chip-speed").addEventListener("click", popoverSpeed);
  el("btn-settings").addEventListener("click", () => openSettings());
  el("btn-help").addEventListener("click", openHelp);
  el("btn-exit").addEventListener("click", openExitConfirm);
  el("session-title").addEventListener("blur", () => {
    if (!state.current) return;
    const value = el("session-title").textContent.trim();
    if (value && value !== state.current.title) {
      api("/sessions/" + state.current.id, { method: "PATCH", body: { title: value.slice(0, 100) } })
        .then((updated) => { state.current.title = updated.title; loadSessions(); })
        .catch(() => {});
    }
    renderSession();
  });
  el("session-title").addEventListener("keydown", (event) => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "Enter") { event.preventDefault(); el("session-title").blur(); }
  });
  el("modal").addEventListener("click", (event) => { if (event.target === el("modal")) closeModal(); });
  el("btn-sidebar").addEventListener("click", () => {
    setSidebarOpen(!document.body.classList.contains("sidebar-open"));
  });
  el("sidebar-backdrop").addEventListener("click", () => setSidebarOpen(false));
  el("sidebar-close").addEventListener("click", () => setSidebarOpen(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (!el("dropdowns").hidden) closePopover();
      else if (!el("modal").hidden) closeModal();
      else setSidebarOpen(false);
      return;
    }
    if (event.key === "Tab" && !el("modal").hidden) trapModalFocus(event);
  });
  document.addEventListener("click", (event) => {
    if (!el("dropdowns").hidden && !event.target.closest("#dropdowns") &&
        !event.target.closest(".chip")) closePopover();
  });
}

init();
