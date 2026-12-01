/* Voiceprint entry: record/upload a reference voice, save it, and test synthesis. */
"use strict";

function initVoiceprint() {
  const button = el("btn-voiceprint");
  if (button) button.addEventListener("click", openVoiceprint);
}

async function openVoiceprint() {
  try { await refreshModelsVoicesSettings(); } catch (_) { /* ignore */ }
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
    '<section class="pane-section"><h3>2. 测试声纹 ' +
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
    if (language === "英文") return "Hello, this is a voice test.";
    if (language === "日文") return "こんにちは、これは声紋テストです。";
    return "你好，这是声纹测试。";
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

  el("vp-test-voice").addEventListener("change", updateTestVoice);
  populateTestVoices();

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
      status.textContent = error.message;
      showToast(error.message);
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
    status.textContent = "正在合成测试…首次加载模型可能较慢";
    el("vp-test").disabled = true;
    try {
      const response = await fetch(apiFile("/voices/" + voiceId + "/test"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text,
          language: el("vp-test-language").value,
          speed: 1.0,
        }),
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
      status.textContent = error.message;
      showToast(error.message);
    } finally {
      el("vp-test").disabled = false;
    }
  });

  const observer = new MutationObserver(() => {
    if (!el("modal") || el("modal").hidden) {
      stopRecording();
      if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
      if (resultUrl) { URL.revokeObjectURL(resultUrl); resultUrl = null; }
      observer.disconnect();
    }
  });
  observer.observe(el("modal"), { attributes: true, attributeFilter: ["hidden"] });
}
