/* Story flow: create a project in story mode, generate a storyboard, then edit
   the timeline normally. The story text is kept so it can be regenerated. */
"use strict";

function initStory() {
  el("story-regenerate").addEventListener("click", openStoryWizard);
}

function renderStoryButton() {
  const button = el("story-regenerate");
  if (!button) return;
  button.hidden = !(state.current && (state.current.story_text || "").trim());
}

async function loadStory(sessionId) {
  if (!sessionId) return;
  try {
    const value = await api("/sessions/" + sessionId + "/story");
    if (!state.current || state.current.id !== sessionId) return;
    state.current.mode = value.mode || "normal";
    state.current.story_text = value.story_text || "";
    state.current.story_spec = value.spec || null;
    state.current.story_style = value.style || "narration";
    state.llmConfig = value.llm || null;
    state.storyLoadedFor = sessionId;
  } catch (_) {
    state.storyLoadedFor = sessionId;
  }
  renderStoryButton();
}

async function ensureLlm(statusNode) {
  if (!state.llmConfig) {
    try { state.llmConfig = await api("/llm/config"); } catch (_) { /* ignore */ }
  }
  if (state.llmConfig && state.llmConfig.configured) return true;
  if (statusNode) statusNode.textContent = "请先在「设置 → AI 接口」配置 DeepSeek，再回来生成。";
  showToast("请先在「设置 → AI 接口」配置 DeepSeek");
  return false;
}

function bindStoryFile(prefix, textareaId, nameId) {
  const button = el(prefix + "-import");
  const input = el(prefix + "-file");
  if (!button || !input) return;
  button.addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      el(textareaId).value = String(reader.result || "");
      const name = el(nameId);
      if (name) name.textContent = file.name;
    };
    reader.readAsText(file, "utf-8");
  });
}

function openNewProjectDialog() {
  openModal(
    '<div class="modal-panel"><div class="modal-head"><h2>新建项目</h2>' +
    '<button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body">' +
    '<label class="field"><span>项目名称</span><input id="new-title" type="text" maxlength="100" placeholder="可留空，自动命名"></label>' +
    '<div class="mode-switch" id="new-mode">' +
    '<button class="mode-btn active" data-new-mode="normal">普通模式</button>' +
    '<button class="mode-btn" data-new-mode="story">剧情模式</button></div>' +
    '<p class="muted" id="new-hint">普通模式：进入时间轴手动添加文字、静音和导入音频。</p>' +
    '<div id="new-story" hidden>' +
    '<label class="field"><span>剧情文本</span><textarea id="new-story-text" rows="6" placeholder="粘贴小说、剧本或对白，也可以导入 txt/md 文件"></textarea></label>' +
    '<div class="story-file-row"><button class="btn small" id="new-import">导入文本文件</button>' +
    '<input id="new-file" type="file" accept=".txt,.md,text/plain" hidden>' +
    '<span id="new-file-name" class="muted"></span></div>' +
    '<div class="style-row"><span>分镜风格 ' +
    '<span class="info-tip" data-tip="有旁白：场景/环境描述由旁白朗读；无旁白：只读对白，AI 根据情绪在对话之间设计停顿。">!</span></span>' +
    '<div class="mode-switch" id="new-style">' +
    '<button class="mode-btn active" data-new-style="narration">有旁白</button>' +
    '<button class="mode-btn" data-new-style="dialogue">无旁白 · 情感停顿</button></div></div>' +
    '<label class="check inline"><input id="new-review" type="checkbox" checked><span>AI 复核（更慢）</span></label>' +
    '<p class="muted" id="new-story-status"></p>' +
    "</div>" +
    "</div>" +
    '<div class="modal-foot"><button class="btn" data-close>取消</button>' +
    '<button class="btn primary" id="new-create">创建</button></div></div>');

  let mode = "normal";
  let style = "narration";
  let createdId = null;
  const storyBox = el("new-story");
  const createButton = el("new-create");
  const setStyle = (next) => {
    style = next;
    el("new-style").querySelectorAll("[data-new-style]").forEach((button) => {
      button.classList.toggle("active", button.dataset.newStyle === next);
    });
  };
  const setMode = (next) => {
    mode = next;
    el("new-mode").querySelectorAll("[data-new-mode]").forEach((button) => {
      button.classList.toggle("active", button.dataset.newMode === next);
    });
    storyBox.hidden = next !== "story";
    el("new-hint").textContent = next === "story"
      ? "剧情模式：AI 生成分镜并自动进入时间轴，之后仍可「重新生成分镜」。"
      : "普通模式：进入时间轴手动添加文字、静音和导入音频。";
    createButton.textContent = next === "story" ? "创建并生成分镜" : "创建";
  };
  el("new-mode").addEventListener("click", (event) => {
    const button = event.target.closest("[data-new-mode]");
    if (button) setMode(button.dataset.newMode);
  });
  el("new-style").addEventListener("click", (event) => {
    const button = event.target.closest("[data-new-style]");
    if (button) setStyle(button.dataset.newStyle);
  });
  bindStoryFile("new", "new-story-text", "new-file-name");

  createButton.addEventListener("click", async () => {
    const title = el("new-title").value.trim();
    if (mode === "normal") {
      try {
        await createSession(title);
        closeModal();
        el("input").focus();
      } catch (error) {
        showToast(error.message);
      }
      return;
    }
    const text = el("new-story-text").value.trim();
    const status = el("new-story-status");
    if (text.length < 20) {
      status.textContent = "剧情文本至少 20 个字符。";
      return;
    }
    if (!(await ensureLlm(status))) return;
    createButton.disabled = true;
    try {
      if (!createdId) {
        await createSession(title);
        createdId = state.current.id;
        await api("/sessions/" + createdId + "/story", {
          method: "PUT", body: { story_text: text, mode: "story" },
        });
      }
      status.textContent = "AI 正在拆分镜…（可能需要十几秒）";
      const result = await api("/sessions/" + createdId + "/story/generate", {
        method: "POST",
        body: { story_text: text, review: el("new-review").checked, style },
      });
      state.current.story_text = text;
      state.current.story_style = result.style || style;
      openStoryPreview(result);
    } catch (error) {
      status.textContent = error.message;
      showToast(error.message);
      renderStoryButton();
    } finally {
      createButton.disabled = false;
      if (createdId) createButton.textContent = "重试生成分镜";
    }
  });
  setMode("normal");
}

function openStoryWizard() {
  if (!state.current) return;
  let style = state.current.story_style || "narration";
  const styleButton = (value, label) =>
    '<button class="mode-btn' + (style === value ? " active" : "") + '" data-wiz-style="' +
    value + '">' + label + "</button>";
  openModal(
    '<div class="modal-panel"><div class="modal-head"><h2>重新生成分镜</h2>' +
    '<button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body">' +
    '<label class="field"><span>剧情文本</span><textarea id="wiz-text" rows="8">' +
    esc(state.current.story_text || "") + "</textarea></label>" +
    '<div class="story-file-row"><button class="btn small" id="wiz-import">导入文本文件</button>' +
    '<input id="wiz-file" type="file" accept=".txt,.md,text/plain" hidden>' +
    '<span id="wiz-file-name" class="muted"></span></div>' +
    '<div class="style-row"><span>分镜风格 ' +
    '<span class="info-tip" data-tip="有旁白：场景/环境描述由旁白朗读；无旁白：只读对白，AI 根据情绪在对话之间设计停顿。">!</span></span>' +
    '<div class="mode-switch" id="wiz-style">' +
    styleButton("narration", "有旁白") + styleButton("dialogue", "无旁白 · 情感停顿") +
    "</div></div>" +
    '<label class="check inline"><input id="wiz-review" type="checkbox" checked><span>AI 复核（更慢）</span></label>' +
    '<p class="muted" id="wiz-status"></p>' +
    "</div>" +
    '<div class="modal-foot"><button class="btn" data-close>取消</button>' +
    '<button class="btn primary" id="wiz-go">生成分镜</button></div></div>');
  el("wiz-style").addEventListener("click", (event) => {
    const button = event.target.closest("[data-wiz-style]");
    if (!button) return;
    style = button.dataset.wizStyle;
    el("wiz-style").querySelectorAll("[data-wiz-style]").forEach((item) => {
      item.classList.toggle("active", item.dataset.wizStyle === style);
    });
  });
  bindStoryFile("wiz", "wiz-text", "wiz-file-name");
  el("wiz-go").addEventListener("click", async () => {
    const text = el("wiz-text").value.trim();
    const status = el("wiz-status");
    if (text.length < 20) {
      status.textContent = "剧情文本至少 20 个字符。";
      return;
    }
    if (!(await ensureLlm(status))) return;
    const button = el("wiz-go");
    button.disabled = true;
    status.textContent = "AI 正在拆分镜…（可能需要十几秒）";
    try {
      const result = await api("/sessions/" + state.current.id + "/story/generate", {
        method: "POST",
        body: { story_text: text, review: el("wiz-review").checked, style },
      });
      state.current.story_style = style;
      state.current.story_text = text;
      openStoryPreview(result);
    } catch (error) {
      status.textContent = error.message;
      showToast(error.message);
    } finally {
      button.disabled = false;
    }
  });
}

function openStoryPreview(result) {
  const spec = result.spec || {};
  const errors = result.errors || [];
  const warnings = result.warnings || [];
  const characters = (spec.characters || []).map((character, index) =>
    '<div class="char-edit"><b>' + esc(character.name) + "</b>" +
    '<select class="mini-select" title="模型" data-char-model="' + index + '">' +
    ["gpt", "qwen"].map((model) =>
      '<option value="' + model + '"' + (model === character.model ? " selected" : "") + ">" +
      modelName(model) + "</option>").join("") + "</select>" +
    '<select class="mini-select" title="声音" data-char-voice="' + index + '">' +
    voiceOptionsFor(character.model, character.voice_id) + "</select>" +
    '<select class="mini-select" title="语言" data-char-lang="' + index + '">' +
    languageOptionsFor(character.model, character.language) + "</select>" +
    '<input class="mini-input" type="number" min="0.5" max="2" step="0.05" title="语速" data-char-speed="' +
    index + '" value="' + character.speed + '">' +
    '<span class="char-ref" title="参考音语言">' +
    esc(referenceLanguage(state.voices.find((voice) => voice.id === character.voice_id))) +
    "参考</span></div>").join("");
  const blocks = (spec.blocks || []).map((block, index) => {
    const number = '<span class="num">' + (index + 1) + "</span>";
    if (block.type === "silence") {
      return '<div class="row">' + number +
        '<span class="silence">静音 ' + (block.duration_ms / 1000).toFixed(2) + "s</span></div>";
    }
    return '<div class="row">' + number +
      '<span class="speaker">' + esc(block.speaker || "") + "</span>" +
      "<span>" + esc(block.text || "") + "</span></div>";
  }).join("");

  const styleLabel = result.style === "dialogue" ? "无旁白 · 情感停顿" : "有旁白";
  openModal(
    '<div class="modal-panel wide story-preview"><div class="modal-head"><h2>分镜预览 ' +
    '<span class="badge">' + styleLabel + "</span></h2>" +
    '<button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body">' +
    '<p class="char-head">角色与声音 ' +
    '<span class="info-tip" data-tip="中文使用 GPT 英文参考可能带口音/噪声；可改用其他声音，' +
    '或先到「设置 → 声音管理」上传中文参考音后再选择。">!</span></p>' +
    '<div class="chars">' +
    (characters
      ? '<div class="char-edit char-grid-head"><span>角色</span><span>模型</span>' +
        "<span>声音</span><span>语言</span><span>语速</span><span>参考</span></div>" + characters
      : '<div class="char-empty">这份分镜还没有角色。</div>') +
    "</div>" +
    (errors.length ? '<div class="notice error"><b>需要修正</b><ul>' +
      errors.map((item) => "<li>" + esc(item) + "</li>").join("") + "</ul></div>" : "") +
    (warnings.length ? '<div class="notice warn"><b>提醒</b><ul>' +
      warnings.map((item) => "<li>" + esc(item) + "</li>").join("") + "</ul></div>" : "") +
    (blocks || '<p class="muted">没有分镜块</p>') +
    "</div>" +
    '<div class="modal-foot"><button class="btn" id="story-download">下载 JSON</button>' +
    '<button class="btn" data-close>取消</button>' +
    (errors.length
      ? '<button class="btn primary" disabled>请先修正错误</button>'
      : '<button class="btn primary" id="story-apply">应用到时间轴</button>') +
    "</div></div>");

  const download = el("story-download");
  if (download) {
    download.addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(spec, null, 2)], { type: "application/json" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = (spec.title || "storyboard") + ".json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 4000);
    });
  }
  bindStoryCharacters(spec);
  const apply = el("story-apply");
  if (apply) apply.addEventListener("click", () => applyStorySpec(result.spec, apply));
}

function bindStoryCharacters(spec) {
  const modal = el("modal");
  modal.querySelectorAll("[data-char-model]").forEach((select) => {
    select.addEventListener("change", () => {
      const index = Number(select.dataset.charModel);
      const character = spec.characters[index];
      character.model = select.value;
      const preferred = preferredVoice(character.model);
      character.voice_id = preferred ? preferred.id : "";
      const model = modelSpec(character.model);
      const languages = (model && model.languages) || [];
      if (!languages.includes(character.language)) {
        character.language = (model && model.default_language) || languages[0] || character.language;
      }
      const row = select.closest(".char-edit");
      row.querySelector("[data-char-voice]").innerHTML =
        voiceOptionsFor(character.model, character.voice_id);
      row.querySelector("[data-char-lang]").innerHTML =
        languageOptionsFor(character.model, character.language);
      updateCharacterRef(row, character);
    });
  });
  modal.querySelectorAll("[data-char-voice]").forEach((select) => {
    select.addEventListener("change", () => {
      const character = spec.characters[Number(select.dataset.charVoice)];
      character.voice_id = select.value;
      updateCharacterRef(select.closest(".char-edit"), character);
    });
  });
  modal.querySelectorAll("[data-char-lang]").forEach((select) => {
    select.addEventListener("change", () => {
      spec.characters[Number(select.dataset.charLang)].language = select.value;
    });
  });
  modal.querySelectorAll("[data-char-speed]").forEach((input) => {
    input.addEventListener("change", () => {
      const value = parseFloat(input.value);
      if (!isFinite(value)) return;
      const character = spec.characters[Number(input.dataset.charSpeed)];
      character.speed = Math.min(2, Math.max(0.5, value));
      input.value = character.speed;
    });
  });
}

function updateCharacterRef(row, character) {
  const node = row.querySelector(".char-ref");
  if (!node) return;
  const voice = state.voices.find((item) => item.id === character.voice_id);
  node.textContent = referenceLanguage(voice) + "参考";
}

async function applyStorySpec(spec, button) {
  if (!state.current) return;
  const existing = state.current.segments ? state.current.segments.length : 0;
  if (existing && !button.dataset.confirmed) {
    button.dataset.confirmed = "1";
    button.textContent = "确认替换当前时间轴（" + existing + " 块）";
    return;
  }
  button.disabled = true;
  button.textContent = "正在应用…";
  try {
    const result = await api("/sessions/" + state.current.id + "/story/apply", {
      method: "POST",
      body: { spec, replace: true, auto_synthesize: true },
    });
    state.current.segments = result.segments || [];
    state.current.story_spec = spec;
    try {
      const updated = await api("/sessions/" + state.current.id, {
        method: "PATCH", body: { mode: "normal" },
      });
      state.current.mode = updated.mode;
    } catch (_) { /* ignore */ }
    state.selectedId = null;
    state.playhead = 0;
    closeModal();
    renderTimeline();
    const timelineScroll = el("timeline-scroll");
    if (timelineScroll) { timelineScroll.scrollTop = 0; timelineScroll.scrollLeft = 0; }
    renderStoryButton();
    loadSessions().catch(() => {});
    showToast("已生成 " + state.current.segments.length + " 个时间轴块，正在合成语音");
  } catch (error) {
    button.disabled = false;
    button.textContent = "应用到时间轴";
    showToast(error.message);
  }
}
