/* Voiceprint entry: record/upload a reference voice, generate one with Qwen,
   save it, and test synthesis. */
"use strict";

const VOICE_REQUEST_TIMEOUT = 10 * 60 * 1000;
const QWEN_GENERATED_LANGUAGES = ["中文", "英文", "日文", "韩文", "德文", "法文", "俄文",
                                  "葡萄牙文", "西班牙文", "意大利文"];
const QWEN_SAMPLE_TEXT = {
  中文: "你好，这是新的参考音色，希望你喜欢这个声音。",
  英文: "Hello, this is a new reference voice for the studio.",
  日文: "こんにちは、これは新しい参考音色のテストです。",
  韩文: "안녕하세요. 이것은 새로운 참고 음성 테스트입니다.",
  德文: "Hallo, dies ist ein neuer Referenzstimmentest.",
  法文: "Bonjour, ceci est un test de nouvelle voix de référence.",
  俄文: "Здравствуйте, это тест нового эталонного голоса.",
  葡萄牙文: "Olá, este é um teste de uma nova voz de referência.",
  西班牙文: "Hola, esta es una prueba de una nueva voz de referencia.",
  意大利文: "Ciao, questo è un test di una nuova voce di riferimento.",
};
function withTimeout(promise, ms) {
  return Promise.race([
    promise,
    new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), ms)),
  ]);
}

const QWEN_SPEAKER_FALLBACK = [
  { id: "vivian", name: "Vivian", language: "中文", note: "明亮年轻女声" },
  { id: "serena", name: "Serena", language: "中文", note: "温暖柔和女声" },
  { id: "uncle_fu", name: "Uncle_Fu", language: "中文", note: "低沉醇厚男声" },
  { id: "dylan", name: "Dylan", language: "中文", note: "北京青年男声" },
  { id: "eric", name: "Eric", language: "中文", note: "成都男声，略带沙哑" },
  { id: "ryan", name: "Ryan", language: "英文", note: "节奏感强的男声" },
  { id: "aiden", name: "Aiden", language: "英文", note: "阳光美式男声" },
  { id: "ono_anna", name: "Ono_Anna", language: "日文", note: "轻快日语女声" },
  { id: "sohee", name: "Sohee", language: "韩文", note: "温暖韩语女声" },
];

function initVoiceprint() {
  const button = el("btn-voiceprint");
  if (button) button.addEventListener("click", openVoiceprint);
}

async function openVoiceprint() {
  try { await withTimeout(refreshModelsVoicesSettings(), 5000); } catch (_) { /* open with current state */ }
  let voiceCatalog = { speakers: QWEN_SPEAKER_FALLBACK, languages: QWEN_GENERATED_LANGUAGES };
  try {
    const data = await withTimeout(api("/voices/qwen/speakers"), 3000);
    if (Array.isArray(data.speakers) && data.speakers.length) voiceCatalog = data;
  } catch (_) { /* use built-in fallback */ }
  const models = state.models.map((model) =>
    '<option value="' + model.id + '"' + (model.id === currentModel() ? " selected" : "") + ">" +
    model.name + "</option>").join("");
  openModal(
    '<div class="modal-panel wide voiceprint-panel">' +
    '<div class="modal-head"><h2>声纹录入与测试</h2>' +
    '<button class="icon-btn" data-close title="关闭">' + ICONS.x + "</button></div>" +
    '<div class="modal-body">' +
    '<section class="pane-section"><h3>1. 录入新声纹 ' +
    '<span class="info-tip" data-tip="要求：3–30 秒、单人、安静。可直接录音，或上传 WAV/MP3/M4A/OGG/WEBM。">!</span></h3>' +
    '<div class="record-row">' +
    '<button class="btn" id="vp-record"><span class="record-dot">●</span> 录音</button>' +
    '<button class="btn" id="vp-stop" disabled>■ 停止</button>' +
    '<button class="btn" id="vp-upload">上传音频</button>' +
    '<input id="vp-file" type="file" accept=".wav,.mp3,.m4a,.ogg,.webm,.flac,.aac,audio/*" hidden>' +
    '<span id="vp-timer" class="muted"></span><span id="vp-status" class="muted"></span>' +
    "</div>" +
    '<audio id="vp-preview" controls hidden aria-label="录音预览"></audio>' +
    '<label class="field"><span>名称</span><input id="vp-name" type="text" maxlength="60" placeholder="我的声纹"></label>' +
    '<label class="field"><span>模型</span><select id="vp-model">' + models + "</select></label>" +
    '<label class="field"><span>逐字转写 ' +
    '<span class="info-tip" data-tip="录音里说的每个字。Qwen 必须填写；GPT 建议填写以提高相似度。">!</span></span>' +
    '<textarea id="vp-transcript" rows="3" placeholder="录音里说的每个字"></textarea></label>' +
    '<div class="record-row"><button class="btn primary" id="vp-save">保存声纹</button>' +
    '<span id="vp-save-status" class="muted"></span></div></section>' +
    '<section class="pane-section"><h3>2. 生成参考音色（Qwen 1.7B） ' +
    '<span class="info-tip" data-tip="预设音色使用 CustomVoice，文字设计使用 VoiceDesign。生成后可试听；保存为声纹后，时间轴会用 Base 克隆这一声音。">!</span></h3>' +
    '<div class="vp-mode-tabs" role="group" aria-label="生成方式">' +
    '<button class="btn small primary" id="vp-mode-custom" aria-pressed="true">预设音色</button>' +
    '<button class="btn small" id="vp-mode-design" aria-pressed="false">文字设计</button></div>' +
    '<div id="vp-custom-fields">' +
    '<label class="field"><span>预设音色</span><select id="vp-speaker"></select></label>' +
    '<label class="field"><span>风格指令</span><input id="vp-instruct" type="text" maxlength="240" placeholder="可选，如：温柔、慢一点"></label>' +
    '</div>' +
    '<div id="vp-design-fields" hidden>' +
    '<label class="field"><span>声音描述</span><textarea id="vp-design" rows="3" maxlength="500" placeholder="例如：低沉、克制、略带沙哑的中年男声"></textarea></label>' +
    '</div>' +
    '<label class="field"><span>语言</span><select id="vp-gen-language"></select></label>' +
    '<label class="field"><span>试听文本</span><textarea id="vp-gen-text" rows="3" maxlength="500"></textarea></label>' +
    '<div class="record-row"><button class="btn primary" id="vp-generate">生成试听</button>' +
    '<span id="vp-gen-status" class="muted"></span></div>' +
    '<audio id="vp-gen-audio" controls hidden aria-label="生成音色试听"></audio>' +
    '<label class="field"><span>保存名称</span><input id="vp-gen-name" type="text" maxlength="60" placeholder="例如：旁白·温柔男声"></label>' +
    '<div class="record-row"><button class="btn small" id="vp-gen-play" disabled>播放试听</button>' +
    '<button class="btn" id="vp-gen-save" disabled>保存为声纹</button>' +
    '<span id="vp-gen-save-status" class="muted"></span></div></section>' +
    '<section class="pane-section"><h3>3. 测试声纹 ' +
    '<span class="info-tip" data-tip="选择声音后试听参考，或输入文本测试合成。首次加载模型可能较慢。">!</span></h3>' +
    '<label class="field"><span>声音</span><select id="vp-test-voice"></select></label>' +
    '<label class="field"><span>语言</span><select id="vp-test-language"></select></label>' +
    '<label class="field"><span>测试文本</span><textarea id="vp-test-text" rows="2"></textarea></label>' +
    '<div class="record-row"><button class="btn" id="vp-test-ref">试听参考</button>' +
    '<button class="btn primary" id="vp-test">测试合成</button>' +
    '<span id="vp-test-status" class="muted"></span></div>' +
    '<audio id="vp-test-result" controls hidden aria-label="测试合成结果"></audio></section>' +
    "</div></div>");

  let stream = null;
  let recorder = null;
  let chunks = [];
  let recordTimer = null;
  let recordStart = 0;
  let recorded = null;
  let uploaded = null;
  let previewUrl = null;
  let resultUrl = null;
  let generatedUrl = null;
  let generatedFile = null;
  let generatedText = "";
  let generatedMode = "custom";
  let generateController = null;
  let testController = null;

  function stopRecording() {
    if (recorder && recorder.state !== "inactive") {
      try { recorder.stop(); } catch (_) { /* ignore */ }
    }
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
      stream = null;
    }
    clearInterval(recordTimer);
    recordTimer = null;
    const recordButton = el("vp-record");
    const stopButton = el("vp-stop");
    if (recordButton) recordButton.disabled = false;
    if (stopButton) stopButton.disabled = true;
  }

  function releaseResources() {
    stopRecording();
    if (generateController) { generateController.abort(); generateController = null; }
    if (testController) { testController.abort(); testController = null; }
    for (const id of ["vp-preview", "vp-gen-audio", "vp-test-result"]) {
      const audio = el(id);
      if (!audio) continue;
      try { audio.pause(); } catch (_) { /* ignore */ }
      audio.hidden = true;
      audio.removeAttribute("src");
      if (audio.load) audio.load();
    }
    if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
    if (resultUrl) { URL.revokeObjectURL(resultUrl); resultUrl = null; }
    if (generatedUrl) { URL.revokeObjectURL(generatedUrl); generatedUrl = null; }
  }

  function showPreview(file) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(file);
    const audio = el("vp-preview");
    if (audio) {
      audio.hidden = false;
      audio.src = previewUrl;
      audio.play().catch(() => { /* ignore autoplay */ });
    }
  }

  function defaultTestText(language) {
    return QWEN_SAMPLE_TEXT[language] || (language === "英文"
      ? "Hello, this is a voice test." : "你好，这是声纹测试。");
  }

  function friendlyError(error) {
    const message = error && error.message ? error.message : String(error);
    if (error instanceof TypeError && /fetch|network/i.test(message)) {
      return "无法连接本地服务，请刷新页面后重试";
    }
    return message;
  }

  function updateTestVoice() {
    const voice = state.voices.find((item) => item.id === el("vp-test-voice").value);
    const languageSelect = el("vp-test-language");
    if (!voice) {
      languageSelect.innerHTML = "";
      el("vp-test-text").value = "";
      return;
    }
    const spec = modelSpec(voice.model);
    const languages = (spec && spec.languages) || [];
    const reference = referenceLanguage(voice);
    const preferred = languages.includes(reference) ? reference :
      ((spec && spec.default_language) || languages[0] || "");
    languageSelect.innerHTML = languages.map((language) =>
      '<option value="' + esc(language) + '"' + (language === preferred ? " selected" : "") + ">" +
      esc(language) + "</option>").join("");
    el("vp-test-text").value = defaultTestText(preferred);
  }

  function populateTestVoices(selectedId) {
    const select = el("vp-test-voice");
    if (!select) return;
    if (!state.voices.length) {
      select.innerHTML = '<option value="">暂无可用声纹</option>';
      updateTestVoice();
      return;
    }
    select.innerHTML = state.voices.map((voice) =>
      '<option value="' + voice.id + '">' + esc(voice.name) + " · " +
      modelName(voice.model) + (voice.kind === "builtin" ? " · 内置" : "") + "</option>").join("");
    const target = state.voices.find((voice) => voice.id === selectedId);
    if (target) select.value = target.id;
    updateTestVoice();
  }

  function generatedLanguage() {
    return el("vp-gen-language").value || "中文";
  }

  function fillGeneratedText() {
    const text = QWEN_SAMPLE_TEXT[generatedLanguage()] || QWEN_SAMPLE_TEXT["中文"];
    const target = el("vp-gen-text");
    if (target) target.value = text;
  }

  function invalidateGenerated() {
    generatedFile = null;
    generatedText = "";
    if (generatedUrl) { URL.revokeObjectURL(generatedUrl); generatedUrl = null; }
    const audio = el("vp-gen-audio");
    if (audio) { audio.pause(); audio.hidden = true; audio.removeAttribute("src"); }
    const save = el("vp-gen-save");
    if (save) save.disabled = true;
    const play = el("vp-gen-play");
    if (play) play.disabled = true;
  }

  function selectedSpeaker() {
    const id = el("vp-speaker").value;
    return (voiceCatalog.speakers || []).find((item) => item.id === id) || null;
  }

  function setGeneratedMode(mode) {
    generatedMode = mode;
    const custom = mode === "custom";
    el("vp-mode-custom").classList.toggle("primary", custom);
    el("vp-mode-design").classList.toggle("primary", !custom);
    el("vp-mode-custom").setAttribute("aria-pressed", String(custom));
    el("vp-mode-design").setAttribute("aria-pressed", String(!custom));
    el("vp-custom-fields").hidden = !custom;
    el("vp-design-fields").hidden = custom;
    const name = el("vp-gen-name");
    if (name && !name.value.trim()) name.value = custom ? "预设音色声纹" : "设计音色声纹";
    invalidateGenerated();
  }

  function populateGeneratedOptions() {
    const speakers = voiceCatalog.speakers && voiceCatalog.speakers.length
      ? voiceCatalog.speakers : QWEN_SPEAKER_FALLBACK;
    const languages = voiceCatalog.languages && voiceCatalog.languages.length
      ? voiceCatalog.languages : QWEN_GENERATED_LANGUAGES;
    el("vp-speaker").innerHTML = speakers.map((item) =>
      '<option value="' + esc(item.id) + '">' + esc(item.name) + " · " + esc(item.note || item.language || "") +
      "</option>").join("");
    el("vp-gen-language").innerHTML = languages.map((language) =>
      '<option value="' + esc(language) + '">' + esc(language) + "</option>").join("");
    if (speakers[0]) {
      el("vp-speaker").value = speakers[0].id;
      if (languages.includes(speakers[0].language)) el("vp-gen-language").value = speakers[0].language;
    }
    fillGeneratedText();
    setGeneratedMode("custom");
  }

  el("vp-mode-custom").addEventListener("click", () => setGeneratedMode("custom"));
  el("vp-mode-design").addEventListener("click", () => setGeneratedMode("design"));
  el("vp-speaker").addEventListener("change", () => {
    const speaker = selectedSpeaker();
    if (speaker && speaker.language && [...el("vp-gen-language").options].some((o) => o.value === speaker.language)) {
      el("vp-gen-language").value = speaker.language;
    }
    fillGeneratedText();
    invalidateGenerated();
    const name = el("vp-gen-name");
    if (name) name.value = speaker ? speaker.name + " 声纹" : "预设音色声纹";
  });
  el("vp-gen-language").addEventListener("change", () => {
    fillGeneratedText();
    invalidateGenerated();
  });

  el("vp-generate").addEventListener("click", async () => {
    if (generateController) { generateController.abort(); return; }
    const text = el("vp-gen-text").value.trim();
    if (!text) return showToast("请填写试听文本");
    const language = generatedLanguage();
    const payload = { mode: generatedMode, text, language };
    if (generatedMode === "custom") {
      payload.speaker = el("vp-speaker").value;
      payload.instruct = el("vp-instruct").value.trim();
    } else {
      payload.instruct = el("vp-design").value.trim();
      if (!payload.instruct) return showToast("请填写声音描述");
    }
    const status = el("vp-gen-status");
    const button = el("vp-generate");
    const controller = new AbortController();
    let timedOut = false;
    generateController = controller;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, VOICE_REQUEST_TIMEOUT);
    status.textContent = "正在生成试听；首次加载或切换 1.7B 模型可能较慢，可点按钮取消等待…";
    button.textContent = "取消生成";
    button.disabled = false;
    try {
      const response = await fetch(apiFile("/voices/qwen/preview"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (!response.ok) {
        let detail = response.statusText;
        try {
          const data = await response.json();
          if (data.detail) detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
        } catch (_) { /* ignore */ }
        throw new Error(detail);
      }
      const blob = await response.blob();
      if (generatedUrl) URL.revokeObjectURL(generatedUrl);
      generatedUrl = URL.createObjectURL(blob);
      generatedFile = new File([blob], "qwen-reference.wav", { type: "audio/wav" });
      generatedText = text;
      const audio = el("vp-gen-audio");
      audio.hidden = false;
      audio.src = generatedUrl;
      audio.play().catch(() => { /* ignore autoplay */ });
      el("vp-gen-save").disabled = false;
      el("vp-gen-play").disabled = false;
      status.textContent = "已生成；如未自动播放，请点「播放试听」；保存后会由 Base 克隆这一声音";
    } catch (error) {
      if (error && error.name === "AbortError") {
        status.textContent = timedOut
          ? "生成等待超过 10 分钟，已停止等待；后台可能仍在完成当前任务"
          : "已停止等待生成";
        if (timedOut) showToast("生成超时，已停止等待");
        return;
      }
      const message = friendlyError(error);
      status.textContent = message;
      showToast(message);
    } finally {
      clearTimeout(timer);
      if (generateController === controller) generateController = null;
      button.textContent = "生成试听";
      button.disabled = false;
    }
  });

  el("vp-gen-play").addEventListener("click", () => {
    const audio = el("vp-gen-audio");
    if (!audio || !audio.src) return;
    audio.play().catch(() => showToast("播放失败，请再点一次"));
  });

  el("vp-gen-save").addEventListener("click", async () => {
    if (!generatedFile) return showToast("请先生成试听音频");
    const text = el("vp-gen-text").value.trim();
    if (text !== generatedText) return showToast("试听文本已修改，请重新生成");
    const name = el("vp-gen-name").value.trim() || "Qwen 参考音色";
    const form = new FormData();
    form.append("file", generatedFile, name + ".wav");
    form.append("name", name.slice(0, 60));
    form.append("model", "qwen");
    form.append("transcript", generatedText);
    const status = el("vp-gen-save-status");
    const button = el("vp-gen-save");
    status.textContent = "正在保存为声纹…";
    button.disabled = true;
    try {
      const voice = await api("/voices", { method: "POST", body: form });
      await refreshModelsVoicesSettings();
      populateTestVoices(voice.id);
      status.textContent = "已保存：" + voice.name;
      showToast("参考音色已保存，可在下方测试");
    } catch (error) {
      const message = friendlyError(error);
      status.textContent = message;
      showToast(message);
    } finally {
      button.disabled = false;
    }
  });

  el("vp-test-voice").addEventListener("change", updateTestVoice);
  populateTestVoices();
  populateGeneratedOptions();

  el("vp-record").addEventListener("click", async () => {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("当前浏览器不支持录音");
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      el("vp-status").textContent = "无法访问麦克风：" + error.message;
      return;
    }
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
    const mime = types.find((type) => window.MediaRecorder &&
      MediaRecorder.isTypeSupported(type)) || "";
    recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    chunks = [];
    recorder.ondataavailable = (event) => { if (event.data && event.data.size) chunks.push(event.data); };
    recorder.onstop = () => {
      const type = recorder.mimeType || "audio/webm";
      const extension = type.includes("ogg") ? "ogg" : type.includes("mp4") ? "m4a" : "webm";
      recorded = new File([new Blob(chunks, { type })], "recording." + extension, { type });
      uploaded = null;
      showPreview(recorded);
      el("vp-status").textContent = "录音完成，可保存";
    };
    recorder.start();
    recordStart = Date.now();
    el("vp-record").disabled = true;
    el("vp-stop").disabled = false;
    el("vp-status").textContent = "录音中…";
    recordTimer = setInterval(() => {
      if (!el("vp-record")) { stopRecording(); return; }
      const seconds = (Date.now() - recordStart) / 1000;
      el("vp-timer").textContent = seconds.toFixed(1) + "s / 30s";
      if (seconds >= 30) stopRecording();
    }, 200);
  });

  el("vp-stop").addEventListener("click", stopRecording);
  el("vp-upload").addEventListener("click", () => el("vp-file").click());
  el("vp-file").addEventListener("change", () => {
    const file = el("vp-file").files[0];
    el("vp-file").value = "";
    if (!file) return;
    stopRecording();
    recorded = null;
    uploaded = file;
    if (!el("vp-name").value.trim()) {
      el("vp-name").value = file.name.replace(/\.[^.]+$/, "").slice(0, 60);
    }
    showPreview(file);
    el("vp-status").textContent = file.name;
  });

  el("vp-save").addEventListener("click", async () => {
    const file = recorded || uploaded;
    if (!file) {
      showToast("请先录音或选择音频");
      return;
    }
    const model = el("vp-model").value;
    const transcript = el("vp-transcript").value.trim();
    if (model === "qwen" && !transcript) {
      showToast("Qwen 声纹必须填写逐字转写");
      return;
    }
    const form = new FormData();
    form.append("file", file, file.name || "recording.webm");
    form.append("name", el("vp-name").value.trim() || "我的声纹");
    form.append("model", model);
    form.append("transcript", transcript);
    const status = el("vp-save-status");
    status.textContent = "正在保存并转换为 WAV…";
    el("vp-save").disabled = true;
    try {
      const voice = await api("/voices", { method: "POST", body: form });
      await refreshModelsVoicesSettings();
      populateTestVoices(voice.id);
      status.textContent = "已保存：" + voice.name;
      showToast("声纹已保存，可在下方测试");
      recorded = null;
      uploaded = null;
    } catch (error) {
      const message = friendlyError(error);
      status.textContent = message;
      showToast(message);
    } finally {
      el("vp-save").disabled = false;
    }
  });

  el("vp-test-ref").addEventListener("click", () => {
    const id = el("vp-test-voice").value;
    if (!id) return;
    const audio = new Audio(apiFile("/voices/" + id + "/file"));
    audio.play().catch(() => showToast("试听失败"));
  });

  el("vp-test").addEventListener("click", async () => {
    if (testController) { testController.abort(); return; }
    const voiceId = el("vp-test-voice").value;
    if (!voiceId) {
      showToast("没有可测试的声纹");
      return;
    }
    const text = el("vp-test-text").value.trim();
    if (!text) {
      showToast("请输入测试文本");
      return;
    }
    const status = el("vp-test-status");
    const button = el("vp-test");
    const controller = new AbortController();
    let timedOut = false;
    testController = controller;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, VOICE_REQUEST_TIMEOUT);
    status.textContent = "正在合成测试…首次加载模型可能较慢，可点按钮取消等待…";
    button.textContent = "取消测试";
    button.disabled = false;
    try {
      const response = await fetch(apiFile("/voices/" + voiceId + "/test"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text,
          language: el("vp-test-language").value,
          speed: 1.0,
        }),
        signal: controller.signal,
      });
      if (!response.ok) {
        let detail = response.statusText;
        try {
          const data = await response.json();
          if (data.detail) detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
        } catch (_) { /* ignore */ }
        throw new Error(detail);
      }
      const blob = await response.blob();
      if (resultUrl) URL.revokeObjectURL(resultUrl);
      resultUrl = URL.createObjectURL(blob);
      const audio = el("vp-test-result");
      audio.hidden = false;
      audio.src = resultUrl;
      status.textContent = "测试完成，可试听";
      audio.play().catch(() => { /* ignore autoplay */ });
    } catch (error) {
      if (error && error.name === "AbortError") {
        status.textContent = timedOut
          ? "测试等待超过 10 分钟，已停止等待；后台可能仍在完成当前任务"
          : "已停止等待测试";
        if (timedOut) showToast("测试超时，已停止等待");
        return;
      }
      const message = friendlyError(error);
      status.textContent = message;
      showToast(message);
    } finally {
      clearTimeout(timer);
      if (testController === controller) testController = null;
      button.textContent = "测试合成";
      button.disabled = false;
    }
  });

  window.addEventListener("pagehide", releaseResources, { once: true });
  window.addEventListener("beforeunload", releaseResources, { once: true });

  const observer = new MutationObserver(() => {
    if (!el("modal") || el("modal").hidden) {
      releaseResources();
      observer.disconnect();
    }
  });
  observer.observe(el("modal"), { attributes: true, attributeFilter: ["hidden"] });
}
