/* Timeline editor: blocks, playhead, preview playback, inspector and renders. */
"use strict";

const TIMELINE = {
  playing: false,
  token: 0,
  audio: null,
  timer: null,
  current: null,
  silence: null,
  dragId: null,
  dragMoved: false,
  resizing: null,
  scrub: null,
  laneHeadH: 0,
  laneWidths: [],
  laneKeys: [],
  laneResize: null,
};

const STATUS_TEXT = { queued: "排队", running: "生成中", empty: "待生成", failed: "失败", done: "" };
const KIND_TEXT = { tts: "文字", silence: "静音", audio: "音频" };
const KIND_ICON = {
  tts: '<svg viewBox="0 0 24 24"><path d="M4 5h16v11H8l-4 4z"/></svg>',
  silence: '<svg viewBox="0 0 24 24"><path d="M9 5v14M15 5v14"/></svg>',
  audio: '<svg viewBox="0 0 24 24"><path d="M2 12h2m3-4v8m4-12v16m4-13v10m4-7v4m3-2h2"/></svg>',
};
const RULER_STEPS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
const LANE_HEAD_H = 34;
const LANE_MIN_WIDTH = 160;
const LANE_DEFAULT_MAX = 480;
const LANE_COLORS = ["#3b7a68", "#4d6fa8", "#8a5f9e", "#a06a3c", "#2f7e8c", "#7c6b35"];

function segmentsNow() {
  return state.current && state.current.segments ? state.current.segments : [];
}

function segmentDuration(seg) {
  if (!seg) return 0;
  if (seg.kind === "silence") return Math.max(0, (seg.duration_ms || 0) / 1000);
  if (seg.kind === "audio") {
    const start = Number(seg.trim_start || 0);
    const end = seg.trim_end == null ? Number(seg.duration || 0) : Number(seg.trim_end);
    return Math.max(0, end - start);
  }
  return Math.max(0, Number(seg.duration || 0));
}

function segmentStarts(segments) {
  const starts = [];
  let cursor = 0;
  for (const seg of segments) {
    starts.push(cursor);
    cursor += segmentDuration(seg);
  }
  return starts;
}

function timelineTotal() {
  return segmentsNow().reduce((sum, seg) => sum + segmentDuration(seg), 0);
}

function laneKey(seg) {
  if (seg.kind === "silence") return "silence";
  if (seg.kind === "audio") return "audio";
  return "voice:" + (seg.voice_id || "unknown");
}

function storyCharacters() {
  const raw = state.current && state.current.story_spec;
  if (!raw) return [];
  try {
    const spec = typeof raw === "string" ? JSON.parse(raw) : raw;
    return Array.isArray(spec.characters) ? spec.characters : [];
  } catch (_) {
    return [];
  }
}

function characterNames(voiceId) {
  if (!voiceId) return [];
  return [...new Set(storyCharacters()
    .filter((character) => character && character.voice_id === voiceId && character.name)
    .map((character) => String(character.name)))];
}

function laneLabel(seg) {
  if (seg.kind === "silence") return "静音";
  if (seg.kind === "audio") return "导入音频";
  const names = characterNames(seg.voice_id);
  if (names.length) return names.join(" / ");
  const voice = (state.voices || []).find((item) => item.id === seg.voice_id);
  return voice ? voice.name : (seg.voice_id ? "已删除声音" : "未指定声音");
}

function laneTitle(seg) {
  const voice = (state.voices || []).find((item) => item.id === seg.voice_id);
  const names = characterNames(seg.voice_id);
  const detail = [names.join(" / "), voice ? voice.name : ""].filter(Boolean).join(" · ");
  return detail || laneLabel(seg);
}

function buildLanes(segments) {
  const map = new Map();
  for (const seg of segments) {
    const key = laneKey(seg);
    if (!map.has(key)) {
      map.set(key, {
        key,
        kind: seg.kind,
        label: laneLabel(seg),
        title: laneTitle(seg),
        characters: characterNames(seg.voice_id),
        count: 0,
        order: map.size,
      });
    }
    map.get(key).count += 1;
  }
  const characterOrder = new Map();
  storyCharacters().forEach((character, index) => {
    if (character && character.voice_id && !characterOrder.has(character.voice_id)) {
      characterOrder.set(character.voice_id, index);
    }
  });
  const voiceOrder = new Map((state.voices || []).map((voice, index) => [voice.id, index]));
  const rank = (lane) => lane.kind === "silence" ? 0 : lane.kind === "audio" ? 2 : 1;
  const voiceRank = (lane) => {
    const voiceId = lane.key.startsWith("voice:") ? lane.key.slice(6) : "";
    return characterOrder.has(voiceId) ? characterOrder.get(voiceId) :
      1000 + (voiceOrder.has(voiceId) ? voiceOrder.get(voiceId) : 500);
  };
  const lanes = [...map.values()].sort((a, b) => {
    const byKind = rank(a) - rank(b);
    if (byKind) return byKind;
    return rank(a) === 1 ? voiceRank(a) - voiceRank(b) || a.order - b.order : a.order - b.order;
  });
  let voiceIndex = 0;
  for (const lane of lanes) {
    lane.color = lane.kind === "silence" ? "var(--faint)" :
      lane.kind === "audio" ? "var(--audio-accent)" :
      LANE_COLORS[voiceIndex++ % LANE_COLORS.length];
  }
  return lanes;
}

function laneWidthStorageKey() {
  return "audio-studio-lane-widths:" + (state.current ? state.current.id : "");
}

function savedLaneWidths() {
  try {
    return JSON.parse(localStorage.getItem(laneWidthStorageKey()) || "{}") || {};
  } catch (_) {
    return {};
  }
}

function laneWidthsFor(lanes, available) {
  const saved = savedLaneWidths();
  const fallback = Math.min(LANE_DEFAULT_MAX,
    Math.max(LANE_MIN_WIDTH, Math.floor((available || 900) / Math.max(1, lanes.length))));
  return lanes.map((lane) => {
    const value = Number(saved[lane.key]);
    return Number.isFinite(value) ? Math.max(LANE_MIN_WIDTH, Math.round(value)) : fallback;
  });
}

function applyLaneWidths(widths) {
  const header = el("lane-header");
  const track = el("track");
  if (!header || !track) return;
  const template = widths.map((width) => Math.round(width) + "px").join(" ");
  header.style.gridTemplateColumns = template;
  track.style.gridTemplateColumns = template;
  const area = header.parentElement;
  if (area) area.style.minWidth = widths.reduce((sum, width) => sum + Math.round(width), 0) + "px";
  TIMELINE.laneWidths = widths.map((width) => Math.round(width));
}

function persistLaneWidths() {
  try {
    const value = {};
    TIMELINE.laneKeys.forEach((key, index) => {
      if (Number.isFinite(TIMELINE.laneWidths[index])) value[key] = Math.round(TIMELINE.laneWidths[index]);
    });
    localStorage.setItem(laneWidthStorageKey(), JSON.stringify(value));
  } catch (_) { /* ignore storage failures */ }
}

function resetLaneWidths(event) {
  if (!event.target.closest(".lane-resizer")) return;
  event.preventDefault();
  try { localStorage.removeItem(laneWidthStorageKey()); } catch (_) { /* ignore */ }
  renderTimeline();
}

function beginLaneResize(event) {
  if (event.button !== 0) return;
  const target = event.target.closest(".lane-resizer");
  if (!target) return;
  const index = Number(target.dataset.laneIndex);
  if (!Number.isInteger(index) || index < 0 || index >= TIMELINE.laneWidths.length) return;
  event.preventDefault();
  event.stopPropagation();
  TIMELINE.laneResize = { index, startX: event.clientX, widths: TIMELINE.laneWidths.slice() };
  try { target.setPointerCapture(event.pointerId); } catch (_) { /* ignore */ }
  document.addEventListener("pointermove", onLaneResizeMove);
  document.addEventListener("pointerup", endLaneResize, { once: true });
  document.addEventListener("pointercancel", endLaneResize, { once: true });
}

function onLaneResizeMove(event) {
  const resize = TIMELINE.laneResize;
  if (!resize) return;
  const delta = event.clientX - resize.startX;
  const widths = resize.widths.slice();
  const left = widths[resize.index];
  if (resize.index < widths.length - 1) {
    const right = widths[resize.index + 1];
    const total = left + right;
    const nextLeft = Math.max(LANE_MIN_WIDTH, Math.min(total - LANE_MIN_WIDTH, left + delta));
    widths[resize.index] = nextLeft;
    widths[resize.index + 1] = total - nextLeft;
  } else {
    widths[resize.index] = Math.max(LANE_MIN_WIDTH, Math.min(1200, left + delta));
  }
  applyLaneWidths(widths);
}

function endLaneResize() {
  if (!TIMELINE.laneResize) return;
  TIMELINE.laneResize = null;
  document.removeEventListener("pointermove", onLaneResizeMove);
  document.removeEventListener("pointerup", endLaneResize);
  document.removeEventListener("pointercancel", endLaneResize);
  persistLaneWidths();
}

function onLaneResizeKey(event) {
  const target = event.target.closest(".lane-resizer");
  if (!target || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
  const index = Number(target.dataset.laneIndex);
  if (!Number.isInteger(index) || index < 0 || index >= TIMELINE.laneWidths.length) return;
  const delta = event.key === "ArrowRight" ? 10 : -10;
  const widths = TIMELINE.laneWidths.slice();
  if (index < widths.length - 1) {
    const total = widths[index] + widths[index + 1];
    const left = Math.max(LANE_MIN_WIDTH, Math.min(total - LANE_MIN_WIDTH, widths[index] + delta));
    widths[index] = left;
    widths[index + 1] = total - left;
  } else {
    widths[index] = Math.max(LANE_MIN_WIDTH, Math.min(1200, widths[index] + delta));
  }
  applyLaneWidths(widths);
  persistLaneWidths();
  event.preventDefault();
}

function selectedSegment() {
  return segmentsNow().find((seg) => seg.id === state.selectedId) || null;
}

function voicesForModel(model) {
  return state.voices.filter((voice) => voice.model === model &&
    (model !== "qwen" || (voice.transcript || "").trim()));
}

function preferredVoice(model) {
  const voices = voicesForModel(model);
  if (model === "qwen") {
    return voices.find((voice) => voice.kind === "builtin" && voice.name.includes("中")) ||
      voices.find((voice) => voice.kind === "builtin") || voices[0] || null;
  }
  return voices.find((voice) => voice.kind === "builtin" && voice.name.includes("LibriTTS")) ||
    voices.find((voice) => voice.kind === "builtin" && voice.name.includes("HiFiTTS")) ||
    voices.find((voice) => voice.kind === "builtin") || voices[0] || null;
}

function voiceOptionsFor(model, selected) {
  return voicesForModel(model).map((voice) =>
    '<option value="' + voice.id + '"' + (voice.id === selected ? " selected" : "") + ">" +
    esc(voice.name) + "</option>").join("");
}

function languageOptionsFor(model, selected) {
  const spec = modelSpec(model);
  return ((spec && spec.languages) || []).map((language) =>
    '<option value="' + esc(language) + '"' + (language === selected ? " selected" : "") + ">" +
    esc(language) + "</option>").join("");
}

function referenceLanguage(voice) {
  if (!voice) return "未知";
  const text = voice.transcript || "";
  if (/[぀-ヿ]/.test(text)) return "日文";
  if (/[一-鿿]/.test(text)) return "中文";
  if (/[가-힣]/.test(text)) return "韩文";
  if (/[А-Яа-я]/.test(text)) return "俄文";
  return "英文";
}

/* ------------------------------------------------------------- render --- */

function renderTimeline() {
  const track = el("track");
  if (!track) return;
  const focused = document.activeElement && document.activeElement.closest
    ? document.activeElement.closest(".tblock") : null;
  const focusedId = focused && track.contains(focused) ? focused.dataset.id : null;
  track.querySelectorAll(".tblock, .empty-track, .lane-col").forEach((node) => node.remove());

  const segments = segmentsNow();
  const lanes = buildLanes(segments);
  const total = timelineTotal();
  const zoom = Number(state.zoom) || 80;
  const scroll = el("timeline-scroll");
  const starts = segmentStarts(segments);
  const laneHeader = el("lane-header");
  const laneArea = laneHeader ? laneHeader.parentElement : null;
  const laneHeadH = lanes.length ? LANE_HEAD_H : 0;
  const ruler = el("ruler");
  const rulerWidth = ruler ? ruler.getBoundingClientRect().width : 62;
  const laneWidths = laneWidthsFor(lanes, Math.max(0, (scroll.clientWidth || 0) - rulerWidth - 24));
  TIMELINE.laneHeadH = laneHeadH;
  TIMELINE.laneWidths = laneWidths;
  TIMELINE.laneKeys = lanes.map((lane) => lane.key);

  const contentHeight = Math.max(total * zoom + 48, (scroll.clientHeight || 0) - laneHeadH);
  el("timeline-canvas").style.height = (laneHeadH + contentHeight) + "px";
  track.style.height = contentHeight + "px";

  renderRuler(total, zoom, laneHeadH);
  if (lanes.length) {
    const template = laneWidths.map((width) => width + "px").join(" ");
    laneHeader.hidden = false;
    laneHeader.style.gridTemplateColumns = template;
    laneHeader.innerHTML = lanes.map((lane, index) =>
      '<div class="lane-head" style="--lane-color:' + lane.color + '" title="' + esc(lane.title) + '">' +
      '<span class="lane-dot"></span><span class="lane-name">' + esc(lane.label) + "</span>" +
      '<span class="lane-count">' + lane.count + "</span>" +
      '<button type="button" class="lane-resizer" data-lane-index="' + index + '" aria-label="调整' +
      esc(lane.label) + '列宽" title="拖动调整列宽；双击恢复自动列宽"></button>' +
      "</div>").join("");
    track.style.gridTemplateColumns = template;
    if (laneArea) laneArea.style.minWidth = laneWidths.reduce((sum, width) => sum + width, 0) + "px";
    const laneMap = new Map(lanes.map((lane) => [lane.key, lane]));
    const columns = new Map();
    lanes.forEach((lane) => {
      const column = document.createElement("div");
      column.className = "lane-col lane-" + lane.kind;
      column.dataset.lane = lane.key;
      column.style.setProperty("--lane-color", lane.color);
      track.appendChild(column);
      columns.set(lane.key, column);
    });
    segments.forEach((seg, index) => {
      const key = laneKey(seg);
      const column = columns.get(key);
      if (column) column.appendChild(makeBlock(seg, index, starts[index], zoom, laneMap.get(key)));
    });
  } else {
    laneHeader.hidden = true;
    laneHeader.innerHTML = "";
    track.style.gridTemplateColumns = "1fr";
    if (laneArea) laneArea.style.minWidth = "";
  }

  const active = segments.filter((seg) => seg.kind === "tts" &&
    (seg.status === "queued" || seg.status === "running")).length;
  const failed = segments.filter((seg) => seg.kind === "tts" && seg.status === "failed").length;
  const empty = segments.filter((seg) => seg.kind === "tts" && seg.status === "empty").length;
  const bits = [];
  if (active) bits.push(active + " 段正在生成/排队");
  if (failed) bits.push(failed + " 段失败");
  if (empty) bits.push(empty + " 段待生成");
  el("timeline-status").textContent = bits.join(" · ");

  if (!segments.length) {
    const empty = document.createElement("div");
    empty.className = "empty-track";
    empty.innerHTML = '<div class="empty-track-icon">' + ICONS.wave + "</div>" +
      "<b>" + (state.current ? "时间轴还是空的" : "还没有项目") + "</b>" +
      "<span>" + (state.current
        ? "在下方输入文字，或添加静音 / 导入音频开始搭建。"
        : "直接在下方输入文字会自动创建项目，也可以新建一个空项目。") + "</span>";
    track.appendChild(empty);
  }
  if (focusedId) {
    const fresh = track.querySelector('.tblock[data-id="' + focusedId + '"]');
    if (fresh) fresh.focus({ preventScroll: true });
  }

  updatePlayhead();
  const inspector = el("inspector");
  const editingInspector = inspector && inspector.contains(document.activeElement);
  if (!editingInspector || !selectedSegment()) renderInspector();
  renderRenderBar();
  updateTopActions();
}

function renderRuler(total, zoom, laneHeadH) {
  const ruler = el("ruler");
  ruler.innerHTML = laneHeadH ? '<span class="ruler-head">时间</span>' : "";
  const step = RULER_STEPS.find((value) => value * zoom >= 70) || 600;
  const limit = Math.max(total, 1) + step;
  for (let time = 0; time <= limit; time += step) {
    const tick = document.createElement("span");
    tick.className = "tick";
    tick.style.top = (laneHeadH + time * zoom) + "px";
    tick.textContent = fmtDuration(time);
    ruler.appendChild(tick);
  }
}

function makeBlock(seg, index, start, zoom, lane) {
  const block = document.createElement("div");
  const selected = seg.id === state.selectedId ? " selected" : "";
  block.className = "tblock kind-" + seg.kind + " status-" + seg.status + selected;
  if (lane) block.style.setProperty("--lane-color", lane.color);
  const blockHeight = Math.max(segmentDuration(seg) * zoom, 20);
  if (blockHeight < 40) block.classList.add("tiny");
  else if (blockHeight < 76) block.classList.add("short");
  block.style.top = start * zoom + "px";
  block.style.height = blockHeight + "px";
  block.dataset.id = seg.id;
  block.draggable = true;
  block.tabIndex = 0;
  block.setAttribute("role", "button");
  block.setAttribute("aria-label",
    (KIND_TEXT[seg.kind] || "片段") + "：" +
    (seg.kind === "silence" ? "空白" : (seg.text || "")) +
    (lane && lane.kind === "tts" && lane.label
      ? (lane.characters && lane.characters.length
        ? "，角色 " + lane.characters.join(" / ")
        : "，声部 " + lane.label)
      : "") +
    "，时长 " + fmtDuration(segmentDuration(seg)));
  block.title = seg.kind === "tts" && seg.error ? seg.error : (seg.text || "");
  block.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    event.stopPropagation();
    selectSegment(seg.id);
    requestAnimationFrame(() => {
      const fresh = el("track").querySelector('.tblock[data-id="' + seg.id + '"]');
      if (fresh) fresh.focus();
    });
  });

  const head = document.createElement("div");
  head.className = "t-head";
  head.innerHTML = '<span class="t-index">' + (index + 1) + "</span>" +
    '<span class="t-dot ' + seg.status + '"></span>' +
    '<span class="t-kind">' + (KIND_ICON[seg.kind] || "") +
    "<span>" + (KIND_TEXT[seg.kind] || "") + "</span></span>";
  block.appendChild(head);

  const title = document.createElement("div");
  title.className = "t-title";
  if (seg.kind === "tts") title.textContent = seg.text || "（空文本）";
  else if (seg.kind === "silence") title.textContent = "空白";
  else title.textContent = seg.text || "导入音频";
  block.appendChild(title);

  const meta = document.createElement("div");
  meta.className = "t-meta";
  const status = STATUS_TEXT[seg.status] || "";
  meta.textContent = fmtDuration(segmentDuration(seg)) + (status ? " · " + status : "");
  block.appendChild(meta);

  if (seg.kind === "silence") {
    const handle = document.createElement("div");
    handle.className = "resize";
    handle.dataset.resize = "1";
    block.appendChild(handle);
  }
  return block;
}

function updatePlayhead() {
  const playhead = el("playhead");
  if (!playhead) return;
  const total = timelineTotal();
  if (!state.current || total <= 0 || !Number.isFinite(state.playhead)) {
    playhead.classList.remove("on");
  } else {
    playhead.classList.add("on");
    const y = Math.max(0, state.playhead) * Number(state.zoom);
    playhead.style.transform = "translateY(" + y + "px)";
  }
  const label = fmtDuration(Math.min(state.playhead, total)) + " / " + fmtDuration(total);
  if (playhead.dataset.label !== label) {
    playhead.dataset.label = label;
    el("time-display").innerHTML = "<b>" + fmtDuration(Math.min(state.playhead, total)) +
      "</b><span> / " + fmtDuration(total) + "</span>";
  }
}

function renderRenderBar() {
  const bar = el("render-bar");
  if (!bar) return;
  const render = state.renderLatest;
  if (!render) {
    bar.hidden = true;
    bar.innerHTML = "";
    bar.dataset.key = "";
    updateTopActions();
    return;
  }
  const key = [render.id, render.status, render.format, render.sample_rate,
    render.duration, render.error || ""].join("|");
  if (bar.dataset.key === key) {
    updateTopActions();
    return;
  }
  bar.dataset.key = key;
  bar.hidden = false;
  if (render.status === "queued" || render.status === "running") {
    bar.innerHTML = '<span class="render-meta">正在合成成品… ' +
      (render.status === "queued" ? "排队中" : "处理中") + "</span>";
    updateTopActions();
    return;
  }
  if (render.status === "failed") {
    bar.innerHTML = '<span class="render-meta err">合成失败：' + esc(render.error || "未知错误") + "</span>";
    updateTopActions();
    return;
  }
  const src = apiFile("/renders/" + render.id + "/file");
  bar.innerHTML =
    '<span class="render-meta">成品 <b>' + fmtDuration(render.duration) + "</b> · " +
    render.format.toUpperCase() + " · " + render.sample_rate / 1000 + " kHz</span>" +
    '<audio controls preload="none" src="' + src + '" aria-label="试听成品"></audio>' +
    '<a class="btn small" href="' + src + '" download>下载</a>' +
    '<button class="btn small" id="render-again">重新合成</button>';
  const again = el("render-again");
  if (again) again.addEventListener("click", renderProject);
  updateTopActions();
}

/* ---------------------------------------------------------- inspector --- */

function renderInspector() {
  const box = el("inspector");
  if (!box) return;
  const seg = selectedSegment();
  if (!seg) {
    box.hidden = true;
    box.innerHTML = "";
    return;
  }
  box.hidden = false;

  if (seg.kind === "tts") {
    const modelOptions = ["gpt", "qwen"].map((model) =>
      '<option value="' + model + '"' + (model === seg.model ? " selected" : "") + ">" +
      modelName(model) + "</option>").join("");
    box.innerHTML =
      '<label class="grow">文本<textarea id="insp-text">' + esc(seg.text || "") + "</textarea></label>" +
      '<label>模型<select id="insp-model">' + modelOptions + "</select></label>" +
      "<label>声音<select id=\"insp-voice\">" + voiceOptionsFor(seg.model, seg.voice_id) + "</select></label>" +
      "<label>语言<select id=\"insp-lang\">" + languageOptionsFor(seg.model, seg.language) + "</select></label>" +
      '<label>语速<input id="insp-speed" type="number" min="0.5" max="2" step="0.05" value="' + seg.speed + '"></label>' +
      '<div class="actions">' +
      '<button class="btn primary small" id="insp-save">保存并重新生成</button>' +
      '<button class="btn small" id="insp-regen">重新生成</button>' +
      '<button class="btn small danger" id="insp-delete">删除</button></div>';
    el("insp-model").addEventListener("change", () => {
      const model = el("insp-model").value;
      const preferred = preferredVoice(model);
      el("insp-voice").innerHTML = voiceOptionsFor(model, preferred ? preferred.id : "");
      const spec = modelSpec(model);
      const languages = (spec && spec.languages) || [];
      const current = el("insp-lang").value;
      const language = languages.includes(current) ? current :
        ((spec && spec.default_language) || languages[0] || "");
      el("insp-lang").innerHTML = languageOptionsFor(model, language);
    });
    el("insp-save").addEventListener("click", () => saveTtsSegment(seg));
    el("insp-regen").addEventListener("click", () => regenerateSegment(seg.id));
    el("insp-delete").addEventListener("click", () => requestDeleteSegment(el("insp-delete"), seg.id));
    return;
  }

  if (seg.kind === "silence") {
    box.innerHTML =
      "<label>静音时长（秒）<input id=\"insp-seconds\" type=\"number\" min=\"0.01\" max=\"600\" step=\"0.1\" value=\"" +
      (seg.duration_ms / 1000).toFixed(2) + '"></label>' +
      '<div class="actions"><button class="btn primary small" id="insp-save">保存</button>' +
      '<button class="btn small danger" id="insp-delete">删除</button></div>';
    el("insp-save").addEventListener("click", () => saveSilence(seg));
    el("insp-delete").addEventListener("click", () => requestDeleteSegment(el("insp-delete"), seg.id));
    return;
  }

  box.innerHTML =
    '<label class="grow">文件：' + esc(seg.text || "导入音频") + "</label>" +
    '<label>开始裁剪（秒）<input id="insp-trim-start" type="number" min="0" step="0.1" value="' +
    Number(seg.trim_start || 0).toFixed(2) + '"></label>' +
    '<label>结束裁剪（秒）<input id="insp-trim-end" type="number" min="0" step="0.1" value="' +
    Number(seg.trim_end == null ? seg.duration : seg.trim_end).toFixed(2) + '"></label>' +
    '<div class="actions"><button class="btn primary small" id="insp-save">保存</button>' +
    '<button class="btn small" id="insp-audition">试听</button>' +
    '<button class="btn small danger" id="insp-delete">删除</button></div>';
  el("insp-save").addEventListener("click", () => saveAudioTrim(seg));
  el("insp-audition").addEventListener("click", () => auditionSegment(seg));
  el("insp-delete").addEventListener("click", () => requestDeleteSegment(el("insp-delete"), seg.id));
}

function requestDeleteSegment(button, id) {
  if (!button.dataset.confirmed) {
    button.dataset.confirmed = "1";
    button.classList.add("confirm");
    button.textContent = "确认删除？";
    button.title = "再次点击确认删除";
    setTimeout(() => {
      if (!button.isConnected) return;
      delete button.dataset.confirmed;
      button.classList.remove("confirm");
      button.textContent = "删除";
      button.title = "";
    }, 3000);
    return;
  }
  deleteSegment(id);
}

function selectSegment(id) {
  state.selectedId = id;
  renderTimeline();
}

/* ------------------------------------------------------------- actions --- */

async function timelineAddText(text) {
  if (!state.current) return;
  const model = currentModel();
  try {
    const segment = await api("/sessions/" + state.current.id + "/segments", {
      method: "POST",
      body: {
        text,
        speed: state.speed,
        voice_id: state.voiceSel[model] || undefined,
        language: state.langSel[model] || undefined,
      },
    });
    replaceSegment(segment);
    state.selectedId = segment.id;
    renderTimeline();
    scrollToSegment(segment.id);
  } catch (error) {
    showToast(error.message);
  }
}

async function addSilenceDialog() {
  if (!state.current) return;
  openModal(
    '<div class="modal-panel small"><div class="modal-head"><h2>插入静音</h2>' +
    '<button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body"><label class="field"><span>时长（秒）</span>' +
    '<input id="silence-seconds" type="number" min="0.01" max="600" step="0.1" value="1.0"></label>' +
    '<div class="speed-actions" style="justify-content:flex-start">' +
    ["0.5", "1", "2", "5"].map((v) => '<button class="btn small" data-quick="' + v + '">' + v + "s</button>").join("") +
    "</div></div>" +
    '<div class="modal-foot"><button class="btn" data-close>取消</button>' +
    '<button class="btn primary" id="silence-add">插入</button></div></div>');
  const input = el("silence-seconds");
  el("modal").querySelectorAll("[data-quick]").forEach((btn) => {
    btn.addEventListener("click", () => { input.value = btn.dataset.quick; });
  });
  el("silence-add").addEventListener("click", async () => {
    const seconds = parseFloat(input.value);
    if (!isFinite(seconds) || seconds <= 0) return showToast("请输入有效的静音秒数");
    try {
      const segment = await api("/sessions/" + state.current.id + "/segments", {
        method: "POST", body: { kind: "silence", duration_ms: Math.round(seconds * 1000) },
      });
      replaceSegment(segment);
      state.selectedId = segment.id;
      closeModal();
      renderTimeline();
      scrollToSegment(segment.id);
    } catch (error) {
      showToast(error.message);
    }
  });
}

async function uploadAudioFile(file) {
  if (!state.current || !file) return;
  const form = new FormData();
  form.append("file", file);
  try {
    const segment = await api("/sessions/" + state.current.id + "/segments/upload", {
      method: "POST", body: form,
    });
    replaceSegment(segment);
    state.selectedId = segment.id;
    renderTimeline();
    scrollToSegment(segment.id);
    showToast("已导入音频");
  } catch (error) {
    showToast(error.message);
  }
}

async function synthesizeAll() {
  if (!state.current) return;
  try {
    const result = await api("/sessions/" + state.current.id + "/synthesize-all", { method: "POST" });
    const parts = [];
    if (result.queued) parts.push("新排队 " + result.queued + " 段");
    if (result.requeued) parts.push("恢复 " + result.requeued + " 段丢失的生成任务");
    if (result.active) parts.push(result.active + " 段正在生成/排队");
    if (!parts.length) {
      showToast("没有待生成的文字段");
    } else if (result.active && !result.queued && !result.requeued) {
      showToast(parts.join("；") + "，请等待完成");
    } else {
      showToast(parts.join("；"));
    }
  } catch (error) {
    showToast(error.message);
  }
}

async function renderProject() {
  if (!state.current) return;
  try {
    const render = await api("/sessions/" + state.current.id + "/render", {
      method: "POST",
      body: {
        format: el("out-format").value,
        sample_rate: Number(el("out-rate").value),
        normalize: el("out-normalize").checked,
      },
    });
    state.renderLatest = render;
    if (!state.current.renders) state.current.renders = [];
    state.current.renders.unshift(render);
    renderRenderBar();
  } catch (error) {
    showToast(error.message);
  }
}

async function regenerateSegment(id) {
  try {
    const segment = await api("/segments/" + id + "/synthesize", { method: "POST" });
    replaceSegment(segment);
    renderTimeline();
  } catch (error) {
    showToast(error.message);
  }
}

async function saveTtsSegment(seg) {
  const body = {
    text: el("insp-text").value.trim(),
    model: el("insp-model").value,
    voice_id: el("insp-voice").value,
    language: el("insp-lang").value,
    speed: parseFloat(el("insp-speed").value),
  };
  if (!body.text) return showToast("文本不能为空");
  if (!isFinite(body.speed)) return showToast("语速无效");
  try {
    const updated = await api("/segments/" + seg.id, { method: "PATCH", body });
    replaceSegment(updated);
    await regenerateSegment(seg.id);
  } catch (error) {
    showToast(error.message);
  }
}

async function saveSilence(seg) {
  const seconds = parseFloat(el("insp-seconds").value);
  if (!isFinite(seconds) || seconds <= 0) return showToast("请输入有效的静音秒数");
  try {
    const updated = await api("/segments/" + seg.id, {
      method: "PATCH", body: { duration_ms: Math.round(seconds * 1000) },
    });
    replaceSegment(updated);
    renderTimeline();
  } catch (error) {
    showToast(error.message);
  }
}

async function saveAudioTrim(seg) {
  const start = parseFloat(el("insp-trim-start").value);
  const end = parseFloat(el("insp-trim-end").value);
  if (!isFinite(start) || !isFinite(end) || end <= start) return showToast("裁剪时间无效");
  try {
    const updated = await api("/segments/" + seg.id, {
      method: "PATCH", body: { trim_start: start, trim_end: end },
    });
    replaceSegment(updated);
    renderTimeline();
  } catch (error) {
    showToast(error.message);
  }
}

async function deleteSegment(id) {
  try {
    await api("/segments/" + id, { method: "DELETE" });
    state.current.segments = state.current.segments.filter((seg) => seg.id !== id);
    if (state.selectedId === id) state.selectedId = null;
    renderTimeline();
  } catch (error) {
    showToast(error.message);
  }
}

const STATUS_RANK = { empty: 0, queued: 1, running: 2, done: 3, failed: 3 };

function applySegment(segment) {
  if (!state.current) return;
  const list = state.current.segments;
  const index = list.findIndex((item) => item.id === segment.id);
  if (index >= 0) list[index] = segment;
  else list.push(segment);
  list.sort((a, b) => a.position - b.position);
}

function replaceSegment(segment) {
  if (!state.current) return;
  const list = state.current.segments;
  const index = list.findIndex((item) => item.id === segment.id);
  if (index < 0) {
    list.push(segment);
  } else {
    const existing = list[index];
    const incomingRevision = Number(segment.revision || 0);
    const existingRevision = Number(existing.revision || 0);
    if (incomingRevision > existingRevision ||
        (incomingRevision === existingRevision &&
         (STATUS_RANK[segment.status] || 0) >= (STATUS_RANK[existing.status] || 0))) {
      list[index] = segment;
    }
  }
  list.sort((a, b) => a.position - b.position);
}

function auditionSegment(seg) {
  const start = Number(seg.trim_start || 0);
  const end = seg.trim_end == null ? Number(seg.duration || 0) : Number(seg.trim_end);
  const audio = new Audio(apiFile("/segments/" + seg.id + "/audio"));
  audio.currentTime = start;
  audio.addEventListener("timeupdate", () => {
    if (audio.currentTime >= end) { audio.pause(); }
  });
  audio.play().catch(() => showToast("试听失败"));
}

function scrollTimelineTo(value) {
  const scroll = el("timeline-scroll");
  if (scroll) scroll.scrollTop = Math.max(0, value);
}

function locatePlayhead() {
  const scroll = el("timeline-scroll");
  if (!scroll) return;
  const y = (TIMELINE.laneHeadH || 0) + Math.max(0, state.playhead) * Number(state.zoom);
  scroll.scrollTop = Math.max(0, y - scroll.clientHeight / 2);
}

function scrollToSegment(id) {
  const segment = segmentsNow().find((seg) => seg.id === id);
  if (!segment) return;
  const starts = segmentStarts(segmentsNow());
  const index = segmentsNow().indexOf(segment);
  const scroll = el("timeline-scroll");
  const top = (TIMELINE.laneHeadH || 0) + starts[index] * Number(state.zoom);
  if (top < scroll.scrollTop || top > scroll.scrollTop + scroll.clientHeight - 80) {
    scrollTimelineTo(top - 60);
  }
  requestAnimationFrame(() => {
    const block = el("track").querySelector('.tblock[data-id="' + id + '"]');
    if (!block) return;
    const view = scroll.getBoundingClientRect();
    const rect = block.getBoundingClientRect();
    const ruler = el("ruler").getBoundingClientRect();
    const left = view.left + ruler.width;
    if (rect.left < left + 8) scroll.scrollLeft -= left + 8 - rect.left;
    else if (rect.right > view.right - 12) scroll.scrollLeft += rect.right - view.right + 12;
  });
}

/* ------------------------------------------------------------- playback --- */

const PLAY_GLYPH = '<svg class="play-glyph" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>';
const PAUSE_GLYPH = '<svg class="play-glyph" viewBox="0 0 24 24"><path d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>';

function setPlayingUI(playing) {
  TIMELINE.playing = playing;
  const button = el("btn-play");
  if (button) {
    button.innerHTML = playing ? PAUSE_GLYPH : PLAY_GLYPH;
    button.title = playing ? "暂停" : "播放";
    button.setAttribute("aria-label", playing ? "暂停" : "播放");
  }
}

function pausePlayback() {
  TIMELINE.token += 1;
  setPlayingUI(false);
  if (TIMELINE.audio) {
    try { TIMELINE.audio.pause(); } catch (_) { /* ignore */ }
    TIMELINE.audio = null;
  }
  if (TIMELINE.timer) { clearTimeout(TIMELINE.timer); TIMELINE.timer = null; }
  if (TIMELINE.silence && TIMELINE.silence.resolve) {
    const release = TIMELINE.silence.resolve;
    TIMELINE.silence = null;
    release();
  }
  TIMELINE.current = null;
  TIMELINE.silence = null;
}

function playbackTick(token) {
  if (!TIMELINE.playing || token !== TIMELINE.token) return;
  const total = timelineTotal();
  if (TIMELINE.current) {
    const audio = TIMELINE.audio;
    if (audio) state.playhead = TIMELINE.current.start + Math.max(0, audio.currentTime - TIMELINE.current.sourceStart);
  } else if (TIMELINE.silence) {
    state.playhead = TIMELINE.silence.start + TIMELINE.silence.offset +
      (performance.now() - TIMELINE.silence.wall) / 1000;
  }
  state.playhead = Math.min(state.playhead, total);
  updatePlayhead();
  requestAnimationFrame(() => playbackTick(token));
}

function playSilence(start, duration, offset, token) {
  return new Promise((resolve) => {
    TIMELINE.silence = { start, offset, wall: performance.now(), resolve };
    state.playhead = start + offset;
    TIMELINE.timer = setTimeout(() => {
      TIMELINE.silence = null;
      resolve();
    }, Math.max(0, duration - offset) * 1000);
  });
}

function playAudioSegment(seg, start, duration, offset, token) {
  return new Promise((resolve) => {
    const trimStart = seg.kind === "audio" ? Number(seg.trim_start || 0) : 0;
    const trimEnd = seg.kind === "audio" ? Number(seg.trim_end == null ? seg.duration : seg.trim_end) : null;
    const sourceStart = trimStart + offset;
    const audio = new Audio(apiFile("/segments/" + seg.id + "/audio"));
    audio.preload = "auto";
    TIMELINE.audio = audio;
    TIMELINE.current = { start, sourceStart };
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearInterval(watch);
      audio.onended = null;
      audio.onerror = null;
      audio.onloadedmetadata = null;
      audio.ontimeupdate = null;
      if (TIMELINE.audio === audio) { try { audio.pause(); } catch (_) {} TIMELINE.audio = null; }
      if (TIMELINE.current && TIMELINE.current.start === start) TIMELINE.current = null;
      resolve();
    };
    const watch = setInterval(() => {
      if (!TIMELINE.playing || token !== TIMELINE.token || TIMELINE.audio !== audio) finish();
    }, 150);
    audio.onloadedmetadata = () => {
      try { if (sourceStart > 0) audio.currentTime = sourceStart; } catch (_) { /* ignore */ }
      audio.play().catch(() => finish());
    };
    audio.onended = finish;
    audio.onerror = () => { showToast("音频无法播放，已跳过"); finish(); };
    if (trimEnd != null) {
      audio.ontimeupdate = () => {
        if (audio.currentTime >= trimEnd - 0.005) finish();
      };
    }
  });
}

async function playFrom(position) {
  const segments = segmentsNow();
  if (!segments.length) return;
  const speech = segments.filter((seg) => seg.kind === "tts");
  const done = speech.filter((seg) => seg.status === "done").length;
  if (!done) {
    pausePlayback();
    const active = speech.filter((seg) =>
      seg.status === "queued" || seg.status === "running").length;
    showToast(active
      ? "还没有可播放的语音段，" + active + " 段正在生成/排队"
      : "还没有可播放的语音段，请先点「生成全部」");
    return;
  }
  const pending = speech.length - done;
  if (pending) showToast("已跳过 " + pending + " 段未生成的文字，只播放已完成部分");
  pausePlayback();
  const total = timelineTotal();
  if (position >= total - 0.01) position = 0;
  state.playhead = Math.max(0, Math.min(position, total));
  locatePlayhead();
  const token = ++TIMELINE.token;
  setPlayingUI(true);
  requestAnimationFrame(() => playbackTick(token));

  const starts = segmentStarts(segments);
  let index = segments.findIndex((seg, i) => state.playhead < starts[i] + segmentDuration(seg));
  if (index < 0) index = segments.length - 1;

  for (let i = index; i < segments.length; i++) {
    if (!TIMELINE.playing || token !== TIMELINE.token) return;
    const seg = segments[i];
    const duration = segmentDuration(seg);
    const offset = i === index ? Math.max(0, state.playhead - starts[i]) : 0;
    if (duration <= offset) continue;
    if (seg.kind === "silence") {
      await playSilence(starts[i], duration, offset, token);
    } else if (seg.kind === "tts" && seg.status !== "done") {
      // Skip pending speech without spending its (possibly stale) duration.
      continue;
    } else {
      await playAudioSegment(seg, starts[i], duration, offset, token);
    }
  }
  if (token === TIMELINE.token) {
    state.playhead = total;
    updatePlayhead();
    setPlayingUI(false);
  }
}

function togglePlayback() {
  if (TIMELINE.playing) {
    pausePlayback();
  } else {
    playFrom(state.playhead);
  }
}

/* --------------------------------------------------------------- events --- */

function initTimeline() {
  el("btn-play").addEventListener("click", togglePlayback);
  el("zoom").addEventListener("input", () => {
    const oldZoom = Number(state.zoom);
    const scroll = el("timeline-scroll");
    const anchor = (TIMELINE.laneHeadH || 0) + state.playhead * oldZoom - scroll.scrollTop;
    state.zoom = Number(el("zoom").value);
    renderTimeline();
    scrollTimelineTo((TIMELINE.laneHeadH || 0) + state.playhead * state.zoom - anchor);
  });
  el("btn-locate").addEventListener("click", locatePlayhead);
  el("btn-synth-all").addEventListener("click", synthesizeAll);
  el("btn-render").addEventListener("click", renderProject);
  el("btn-add-silence").addEventListener("click", addSilenceDialog);
  el("btn-import").addEventListener("click", () => el("import-file").click());
  el("import-file").addEventListener("change", () => {
    const file = el("import-file").files[0];
    el("import-file").value = "";
    if (file) uploadAudioFile(file);
  });

  const laneHeader = el("lane-header");
  if (laneHeader) {
    laneHeader.addEventListener("pointerdown", beginLaneResize);
    laneHeader.addEventListener("dblclick", resetLaneWidths);
    laneHeader.addEventListener("keydown", onLaneResizeKey);
  }

  const track = el("track");
  track.addEventListener("click", (event) => {
    const block = event.target.closest(".tblock");
    if (block && !TIMELINE.dragMoved) selectSegment(block.dataset.id);
  });
  track.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    if (event.target.closest(".tblock")) return;
    beginScrub(event);
  });
  el("ruler").addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    beginScrub(event);
  });
  const playheadHandle = el("playhead").querySelector(".playhead-handle");
  if (playheadHandle) {
    playheadHandle.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.stopPropagation();
      beginScrub(event);
    });
  }

  track.addEventListener("dragstart", (event) => {
    const block = event.target.closest(".tblock");
    if (!block) return;
    TIMELINE.dragId = block.dataset.id;
    TIMELINE.dragMoved = true;
    block.classList.add("dragging");
    try { event.dataTransfer.setData("text/plain", block.dataset.id); } catch (_) {}
    event.dataTransfer.effectAllowed = "move";
  });
  track.addEventListener("dragend", (event) => {
    const block = event.target.closest(".tblock");
    if (block) block.classList.remove("dragging");
    TIMELINE.dragId = null;
    setTimeout(() => { TIMELINE.dragMoved = false; }, 50);
  });
  track.addEventListener("dragover", (event) => { event.preventDefault(); });
  track.addEventListener("drop", (event) => {
    event.preventDefault();
    const id = TIMELINE.dragId || event.dataTransfer.getData("text/plain");
    TIMELINE.dragId = null;
    if (!id) return;
    const rect = track.getBoundingClientRect();
    const seconds = Math.max(0, (event.clientY - rect.top) / Number(state.zoom));
    const order = segmentsNow().map((seg) => seg.id).filter((sid) => sid !== id);
    const segments = segmentsNow();
    let index = order.length;
    const starts = segmentStarts(segments);
    for (let i = 0; i < segments.length; i++) {
      if (segments[i].id === id) continue;
      const mid = starts[i] + segmentDuration(segments[i]) / 2;
      if (seconds < mid) { index = order.indexOf(segments[i].id); break; }
    }
    order.splice(index, 0, id);
    reorderTimeline(order);
  });

  track.addEventListener("pointerdown", (event) => {
    const handle = event.target.closest(".resize");
    if (!handle) return;
    const block = handle.closest(".tblock");
    const segment = segmentsNow().find((seg) => seg.id === block.dataset.id);
    if (!segment) return;
    event.preventDefault();
    event.stopPropagation();
    state.selectedId = segment.id;
    TIMELINE.resizing = {
      id: segment.id,
      startY: event.clientY,
      startSeconds: segment.duration_ms / 1000,
      zoom: Number(state.zoom),
      block,
    };
    block.classList.add("selected");
    document.addEventListener("pointermove", onResizeMove);
    document.addEventListener("pointerup", onResizeEnd, { once: true });
  });

  document.addEventListener("keydown", (event) => {
    if (!el("modal").hidden) return;
    if (!state.selectedId) return;
    const tag = (event.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    if (event.key === "Delete" || event.key === "Backspace") {
      event.preventDefault();
      deleteSegment(state.selectedId);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (!el("modal").hidden) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const target = event.target;
    const tag = (target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select" || tag === "button" ||
        target.isContentEditable) return;
    if (!state.current || timelineTotal() <= 0) return;
    if (event.code === "Space") {
      event.preventDefault();
      togglePlayback();
      return;
    }
    if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      seekTo(event.key === "Home" ? 0 : timelineTotal());
      return;
    }
    if (event.key === "ArrowUp" || event.key === "ArrowDown" ||
        event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      const direction = (event.key === "ArrowUp" || event.key === "ArrowLeft") ? -1 : 1;
      const step = event.shiftKey ? 5 : 0.5;
      seekTo(state.playhead + direction * step);
    }
  });

  window.addEventListener("resize", renderTimeline);
}

/* Click or drag the ruler, empty track or the playhead knob to scrub. */
function beginScrub(event) {
  if (event.button !== 0) return;
  if (!state.current || timelineTotal() <= 0) return;
  event.preventDefault();
  TIMELINE.scrub = { wasPlaying: TIMELINE.playing };
  if (TIMELINE.playing) pausePlayback();
  el("timeline-scroll").classList.add("scrubbing");
  try { event.target.setPointerCapture(event.pointerId); } catch (_) { /* ignore */ }
  updateScrub(event);
  document.addEventListener("pointermove", updateScrub);
  document.addEventListener("pointerup", endScrub);
  document.addEventListener("pointercancel", endScrub);
}

function updateScrub(event) {
  if (!TIMELINE.scrub) return;
  const total = timelineTotal();
  if (total <= 0) return;
  const rect = el("track").getBoundingClientRect();
  const seconds = Math.max(0, Math.min(total, (event.clientY - rect.top) / Number(state.zoom)));
  state.playhead = seconds;
  updatePlayhead();
  const tip = el("scrub-tip");
  if (!tip) return;
  tip.hidden = false;
  tip.textContent = fmtScrub(seconds);
  tip.style.left = Math.min(window.innerWidth - 76, Math.max(8, event.clientX + 14)) + "px";
  let top = event.clientY - 34;
  if (top < 8) top = event.clientY + 22;
  tip.style.top = top + "px";
}

function endScrub() {
  const scrub = TIMELINE.scrub;
  if (!scrub) return;
  TIMELINE.scrub = null;
  document.removeEventListener("pointermove", updateScrub);
  document.removeEventListener("pointerup", endScrub);
  document.removeEventListener("pointercancel", endScrub);
  el("timeline-scroll").classList.remove("scrubbing");
  const tip = el("scrub-tip");
  if (tip) tip.hidden = true;
  if (scrub.wasPlaying && state.playhead < timelineTotal() - 0.01) {
    playFrom(state.playhead);
  } else {
    if (scrub.wasPlaying) pausePlayback();
    updatePlayhead();
  }
}

function seekTo(seconds) {
  const total = timelineTotal();
  if (!state.current || total <= 0) return;
  state.playhead = Math.max(0, Math.min(total, seconds));
  if (TIMELINE.playing && state.playhead < total - 0.01) playFrom(state.playhead);
  else {
    if (TIMELINE.playing) pausePlayback();
    updatePlayhead();
  }
}

function fmtScrub(seconds) {
  const value = Math.max(0, seconds);
  const minutes = Math.floor(value / 60);
  const rest = value - minutes * 60;
  return minutes + ":" + (rest < 10 ? "0" : "") + rest.toFixed(1);
}

function onResizeMove(event) {
  const resize = TIMELINE.resizing;
  if (!resize) return;
  const delta = (event.clientY - resize.startY) / resize.zoom;
  const seconds = Math.max(0.01, Math.min(600, resize.startSeconds + delta));
  resize.seconds = seconds;
  const height = Math.max(seconds * resize.zoom, 20);
  resize.block.style.height = height + "px";
  resize.block.classList.toggle("short", height < 56);
  const meta = resize.block.querySelector(".t-meta");
  if (meta) meta.textContent = fmtDuration(seconds) + " · 静音";
}

async function onResizeEnd() {
  document.removeEventListener("pointermove", onResizeMove);
  const resize = TIMELINE.resizing;
  TIMELINE.resizing = null;
  if (!resize || !resize.seconds) return;
  try {
    const updated = await api("/segments/" + resize.id, {
      method: "PATCH", body: { duration_ms: Math.round(resize.seconds * 1000) },
    });
    replaceSegment(updated);
  } catch (error) {
    showToast(error.message);
  }
  renderTimeline();
}

async function reorderTimeline(order) {
  if (!state.current) return;
  try {
    const segments = await api("/sessions/" + state.current.id + "/segments/order", {
      method: "PUT", body: { ids: order },
    });
    state.current.segments = segments;
    renderTimeline();
  } catch (error) {
    showToast(error.message);
    renderTimeline();
  }
}

/* ------------------------------------------------------- server events --- */

function handleTimelineEvent(event) {
  if (!state.current) return false;
  if (event.type === "segment") {
    if (!event.segment || event.segment.session_id !== state.current.id) return true;
    applySegment(event.segment);
    renderTimeline();
    return true;
  }
  if (event.type === "render") {
    if (!event.render || event.render.session_id !== state.current.id) return true;
    state.renderLatest = event.render;
    if (state.current.renders) {
      const index = state.current.renders.findIndex((item) => item.id === event.render.id);
      if (index >= 0) state.current.renders[index] = event.render;
      else state.current.renders.unshift(event.render);
    }
    renderRenderBar();
    if (event.render.status === "done") showToast("成品合成完成");
    if (event.render.status === "failed") showToast("合成失败：" + (event.render.error || "未知错误"));
    return true;
  }
  if (event.type === "poll") {
    const active = segmentsNow().some((seg) =>
      seg.kind === "tts" && (seg.status === "queued" || seg.status === "running"));
    if (active) {
      api("/sessions/" + state.current.id + "/segments").then((segments) => {
        state.current.segments = segments;
        renderTimeline();
      }).catch(() => {});
    }
    const render = state.renderLatest;
    if (render && (render.status === "queued" || render.status === "running")) {
      api("/renders/" + render.id).then((fresh) => {
        state.renderLatest = fresh;
        if (fresh.status === "done" || fresh.status === "failed") renderRenderBar();
      }).catch(() => {});
    }
    return true;
  }
  return false;
}
