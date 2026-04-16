const SILENCE_LIMIT_MS = 10000;
const VOICE_THRESHOLD = 0.012;

const state = {
  sessionId: "",
  speakingVideoUrl: "/assets/speaking.mp4",
  silentVideoUrl: "/assets/silent.mp4",
  speakingVideoLoop: true,
  stream: null,
  audioContext: null,
  sourceNode: null,
  processorNode: null,
  monitorGainNode: null,
  chunks: [],
  isRecording: false,
  isSubmitting: false,
  hasTriggeredAutoStop: false,
  hasSpokenInCurrentTurn: false,
  silenceStartedAt: null,
  silenceTickerId: null,
  lastRecordedBlob: null,
  lastRecordedUrl: "",
  pendingInitialHistory: [],
  pendingSelfLastUtterance: "",
};

const dom = {
  stageVideo: document.getElementById("stageVideo"),
  stageBadge: document.getElementById("stageBadge"),
  stageHint: document.getElementById("stageHint"),
  aiAudioPlayer: document.getElementById("aiAudioPlayer"),
  topicInput: document.getElementById("topicInput"),
  sideSelect: document.getElementById("sideSelect"),
  sessionIdInput: document.getElementById("sessionIdInput"),
  voiceInput: document.getElementById("voiceInput"),
  newSessionBtn: document.getElementById("newSessionBtn"),
  generateOpeningBtn: document.getElementById("generateOpeningBtn"),
  startRecordBtn: document.getElementById("startRecordBtn"),
  stopRecordBtn: document.getElementById("stopRecordBtn"),
  recordedAudioPreview: document.getElementById("recordedAudioPreview"),
  recordStatus: document.getElementById("recordStatus"),
  silenceStatus: document.getElementById("silenceStatus"),
  chatFeed: document.getElementById("chatFeed"),
  emptyState: document.getElementById("emptyState"),
};

function generateSessionId() {
  const stamp = Date.now().toString(36);
  const random = Math.random().toString(36).slice(2, 8);
  return `debate_${stamp}_${random}`;
}

function syncSessionId() {
  if (!state.sessionId) {
    state.sessionId = generateSessionId();
  }
  dom.sessionIdInput.value = state.sessionId;
}

function resetVideoSource(videoUrl, loop) {
  if (!videoUrl) {
    return;
  }
  const current = dom.stageVideo.getAttribute("src") || "";
  if (current !== videoUrl) {
    dom.stageVideo.pause();
    dom.stageVideo.setAttribute("src", videoUrl);
    dom.stageVideo.load();
  } else if (dom.stageVideo.readyState > 0) {
    try {
      dom.stageVideo.currentTime = 0;
    } catch (error) {
      // Ignore seek errors while metadata loads.
    }
  }
  dom.stageVideo.loop = loop;
}

function setStage(mode, hint) {
  const speaking = mode === "speaking";
  const nextVideoUrl = speaking ? state.speakingVideoUrl : state.silentVideoUrl;
  const nextLoop = speaking ? state.speakingVideoLoop : true;
  const config = {
    idle: { text: "空闲", className: "badge badge-idle" },
    thinking: { text: "思考中", className: "badge badge-thinking" },
    speaking: { text: "发言中", className: "badge badge-speaking" },
  }[mode] || { text: "空闲", className: "badge badge-idle" };

  dom.stageBadge.textContent = config.text;
  dom.stageBadge.className = config.className;
  dom.stageHint.textContent = hint;
  resetVideoSource(nextVideoUrl, nextLoop);
  dom.stageVideo.play().catch(() => {});
}

function applyStageConfig(stage) {
  if (!stage) {
    return;
  }
  state.speakingVideoUrl = stage.speaking_video_url || state.speakingVideoUrl;
  state.silentVideoUrl = stage.silent_video_url || state.silentVideoUrl;
  state.speakingVideoLoop = stage.speaking_video_loop !== undefined ? stage.speaking_video_loop : true;
}

function setAudioSource(audioUrl) {
  if (!audioUrl) {
    return;
  }
  dom.aiAudioPlayer.src = audioUrl;
}

async function autoplayGeneratedMedia(hint, fallbackHint) {
  resetVideoSource(state.speakingVideoUrl, state.speakingVideoLoop);
  try {
    dom.aiAudioPlayer.pause();
    dom.aiAudioPlayer.currentTime = 0;
  } catch (error) {
    // Ignore media reset errors.
  }
  setStage("speaking", hint);

  try {
    await Promise.all([
      dom.stageVideo.play().catch(() => {}),
      dom.aiAudioPlayer.play(),
    ]);
  } catch (error) {
    setStage("idle", fallbackHint);
  }
}

function clearSilenceTicker() {
  if (state.silenceTickerId) {
    window.clearInterval(state.silenceTickerId);
    state.silenceTickerId = null;
  }
}

function startSilenceTicker() {
  clearSilenceTicker();
  state.silenceTickerId = window.setInterval(() => {
    if (!state.isRecording) {
      clearSilenceTicker();
      return;
    }
    if (!state.silenceStartedAt) {
      dom.silenceStatus.textContent = state.hasSpokenInCurrentTurn
        ? "正在收音。只要你继续说话，静音计时就会重置。"
        : "正在等待你开始发言。";
      return;
    }
    const elapsed = Date.now() - state.silenceStartedAt;
    const remainMs = Math.max(0, SILENCE_LIMIT_MS - elapsed);
    const remainSec = (remainMs / 1000).toFixed(1);
    dom.silenceStatus.textContent = `检测到静音，${remainSec} 秒后自动结束本轮发言。`;
  }, 120);
}

function setControlsDuringRecording(isRecording) {
  state.isRecording = isRecording;
  dom.startRecordBtn.disabled = isRecording || state.isSubmitting;
  dom.stopRecordBtn.disabled = !isRecording || state.isSubmitting;
  dom.generateOpeningBtn.disabled = isRecording || state.isSubmitting;
  dom.newSessionBtn.disabled = isRecording || state.isSubmitting;
}

function setControlsDuringSubmitting(isSubmitting) {
  state.isSubmitting = isSubmitting;
  dom.startRecordBtn.disabled = isSubmitting || state.isRecording;
  dom.stopRecordBtn.disabled = isSubmitting || !state.isRecording;
  dom.generateOpeningBtn.disabled = isSubmitting || state.isRecording;
  dom.newSessionBtn.disabled = isSubmitting || state.isRecording;
}

function appendMessage(role, text, meta = "") {
  if (!text) {
    return;
  }
  dom.emptyState.style.display = "none";

  const bubble = document.createElement("article");
  bubble.className = `chat-bubble ${role}`;

  const metaLine = document.createElement("div");
  metaLine.className = "bubble-meta";
  metaLine.textContent = meta;

  const content = document.createElement("p");
  content.textContent = text;

  bubble.appendChild(metaLine);
  bubble.appendChild(content);
  dom.chatFeed.appendChild(bubble);
  dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
}

function renderHistory(history, aiSide) {
  dom.chatFeed.innerHTML = "";
  if (!history || history.length === 0) {
    dom.emptyState.style.display = "";
    dom.chatFeed.appendChild(dom.emptyState);
    return;
  }

  const sideMap = { pro: "正方", con: "反方" };
  history.forEach((item) => {
    const isAI = item.speaker === aiSide;
    appendMessage(
      isAI ? "ai" : "user",
      item.text || "",
      isAI ? `AI · ${sideMap[item.speaker] || item.speaker}` : `你 · ${sideMap[item.speaker] || item.speaker}`,
    );
  });
}

function updateRecordingPreview(blob) {
  state.lastRecordedBlob = blob;
  if (state.lastRecordedUrl) {
    URL.revokeObjectURL(state.lastRecordedUrl);
  }
  state.lastRecordedUrl = URL.createObjectURL(blob);
  dom.recordedAudioPreview.src = state.lastRecordedUrl;
}

function mergeFloat32(chunks) {
  const totalLength = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  const merged = new Float32Array(totalLength);
  let offset = 0;
  chunks.forEach((chunk) => {
    merged.set(chunk, offset);
    offset += chunk.length;
  });
  return merged;
}

function downsampleBuffer(buffer, inputRate, outputRate) {
  if (outputRate === inputRate) {
    return buffer;
  }
  const ratio = inputRate / outputRate;
  const newLength = Math.round(buffer.length / ratio);
  const result = new Float32Array(newLength);
  let offsetResult = 0;
  let offsetBuffer = 0;
  while (offsetResult < result.length) {
    const nextOffsetBuffer = Math.round((offsetResult + 1) * ratio);
    let accum = 0;
    let count = 0;
    for (let i = offsetBuffer; i < nextOffsetBuffer && i < buffer.length; i += 1) {
      accum += buffer[i];
      count += 1;
    }
    result[offsetResult] = count > 0 ? accum / count : 0;
    offsetResult += 1;
    offsetBuffer = nextOffsetBuffer;
  }
  return result;
}

function encodeWav(samples, sampleRate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  function writeString(offset, value) {
    for (let i = 0; i < value.length; i += 1) {
      view.setUint8(offset + i, value.charCodeAt(i));
    }
  }

  writeString(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeString(36, "data");
  view.setUint32(40, samples.length * 2, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
    offset += 2;
  }

  return new Blob([buffer], { type: "audio/wav" });
}

async function startRecording() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    throw new Error("当前浏览器不支持录音。");
  }
  if (!dom.topicInput.value.trim()) {
    throw new Error("请先填写辩题。");
  }

  syncSessionId();
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const audioContext = new (window.AudioContext || window.webkitAudioContext)();
  const sourceNode = audioContext.createMediaStreamSource(stream);
  const processorNode = audioContext.createScriptProcessor(4096, 1, 1);
  const monitorGainNode = audioContext.createGain();
  monitorGainNode.gain.value = 0;

  state.stream = stream;
  state.audioContext = audioContext;
  state.sourceNode = sourceNode;
  state.processorNode = processorNode;
  state.monitorGainNode = monitorGainNode;
  state.chunks = [];
  state.hasTriggeredAutoStop = false;
  state.hasSpokenInCurrentTurn = false;
  state.silenceStartedAt = Date.now();

  processorNode.onaudioprocess = (event) => {
    const input = event.inputBuffer.getChannelData(0);
    const chunk = new Float32Array(input);
    state.chunks.push(chunk);

    let sumSquares = 0;
    for (let i = 0; i < chunk.length; i += 1) {
      sumSquares += chunk[i] * chunk[i];
    }
    const rms = Math.sqrt(sumSquares / chunk.length);
    const now = Date.now();

    if (rms >= VOICE_THRESHOLD) {
      state.hasSpokenInCurrentTurn = true;
      state.silenceStartedAt = null;
      dom.recordStatus.textContent = "正在识别你的发言，继续说即可。";
      dom.silenceStatus.textContent = "检测到语音输入，静音计时已重置。";
      return;
    }

    if (state.silenceStartedAt === null) {
      state.silenceStartedAt = now;
    }

    if (!state.hasTriggeredAutoStop && now - state.silenceStartedAt >= SILENCE_LIMIT_MS) {
      state.hasTriggeredAutoStop = true;
      window.setTimeout(() => {
        finalizeTurn("silence");
      }, 0);
    }
  };

  sourceNode.connect(processorNode);
  processorNode.connect(monitorGainNode);
  monitorGainNode.connect(audioContext.destination);

  setControlsDuringRecording(true);
  startSilenceTicker();
  setStage("idle", "你正在发言，连续静音 10 秒会自动结束。");
  dom.recordStatus.textContent = "已开始录音，请直接发言。";
  dom.silenceStatus.textContent = "开始发言后，连续静音 10 秒会自动结束。";
}

async function stopRecording() {
  if (!state.audioContext) {
    return null;
  }

  clearSilenceTicker();

  state.processorNode.disconnect();
  state.sourceNode.disconnect();
  state.monitorGainNode.disconnect();
  state.stream.getTracks().forEach((track) => track.stop());

  const merged = mergeFloat32(state.chunks);
  const outputRate = 16000;
  const downsampled = downsampleBuffer(merged, state.audioContext.sampleRate, outputRate);
  const wavBlob = encodeWav(downsampled, outputRate);

  await state.audioContext.close();

  state.audioContext = null;
  state.sourceNode = null;
  state.processorNode = null;
  state.monitorGainNode = null;
  state.stream = null;
  state.chunks = [];
  state.silenceStartedAt = null;

  setControlsDuringRecording(false);
  return wavBlob;
}

async function submitRecordedTurn(blob) {
  const formData = new FormData();
  formData.append("session_id", state.sessionId);
  formData.append("topic", dom.topicInput.value.trim());
  formData.append("side", dom.sideSelect.value);
  formData.append("voice", dom.voiceInput.value.trim() || "Cherry");
  formData.append("tone", "firm");
  formData.append("debate_format", "free_debate");
  formData.append("target_length", "180");
  formData.append("constraints_json", JSON.stringify({
    max_focus_points: 2,
    tone: "firm",
    max_time_sec: 20,
  }));
  formData.append("audio", blob, "debate_turn.wav");
  if (state.pendingInitialHistory.length > 0) {
    formData.append("history_json", JSON.stringify(state.pendingInitialHistory));
  }
  if (state.pendingSelfLastUtterance) {
    formData.append("self_last_utterance", state.pendingSelfLastUtterance);
  }

  setControlsDuringSubmitting(true);
  dom.recordStatus.textContent = "本轮发言已结束，正在转写并提交给 AI。";
  dom.silenceStatus.textContent = "AI 正在思考。";
  setStage("thinking", "正在将你的发言转写并交给 AI 思考。");

  const response = await fetch("/api/free-debate", {
    method: "POST",
    body: formData,
  });
  const data = await response.json();
  if (!response.ok || !data.ok) {
    throw new Error(data.error || "自由辩论请求失败");
  }

  applyStageConfig(data.media.stage);
  renderHistory(data.history || [], dom.sideSelect.value);
  state.pendingInitialHistory = [];
  state.pendingSelfLastUtterance = "";

  if (data.media.audio && data.media.audio.available) {
    setAudioSource(data.media.audio.wav_url);
    await autoplayGeneratedMedia(
      `AI 已生成回复，正在自动播放语音。`,
      "AI 回复已生成，可手动播放语音。",
    );
  } else {
    setStage("idle", "AI 回复文本已生成，但语音不可用。");
  }

  dom.recordStatus.textContent = "这一轮已完成，你可以开始下一轮发言。";
  dom.silenceStatus.textContent = "再次点击“开始发言”，继续与 AI 辩论。";
  setControlsDuringSubmitting(false);
}

async function finalizeTurn(reason) {
  if (!state.isRecording || state.isSubmitting) {
    return;
  }

  const blob = await stopRecording();
  if (!blob) {
    return;
  }
  updateRecordingPreview(blob);

  if (reason === "manual") {
    dom.recordStatus.textContent = "你已手动结束本轮发言，正在提交给 AI。";
  } else {
    dom.recordStatus.textContent = "检测到连续静音 10 秒，已自动结束本轮发言。";
  }

  try {
    await submitRecordedTurn(blob);
  } catch (error) {
    setControlsDuringSubmitting(false);
    setStage("idle", "提交失败。");
    dom.recordStatus.textContent = `提交失败：${error.message}`;
    dom.silenceStatus.textContent = "请检查网络、模型配置或重试。";
  }
}

async function requestJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok || !data.ok) {
    throw new Error(data.error || "请求失败");
  }
  return data;
}

async function generateOpening() {
  const motion = dom.topicInput.value.trim();
  if (!motion) {
    dom.recordStatus.textContent = "请先填写辩题，再让 AI 开篇。";
    return;
  }

  syncSessionId();
  setControlsDuringSubmitting(true);
  dom.recordStatus.textContent = "AI 正在准备开篇立论。";
  dom.silenceStatus.textContent = "生成完成后会自动播放语音与视频。";
  setStage("thinking", "AI 正在生成开篇立论。");

  try {
    const data = await requestJson("/api/opening", {
      motion,
      side: dom.sideSelect.value,
      voice: dom.voiceInput.value.trim() || "Cherry",
    });

    applyStageConfig(data.media.stage);
    const openingText = data.speech_text || "";
    state.pendingInitialHistory = openingText
      ? [{ speaker: dom.sideSelect.value, text: openingText }]
      : [];
    state.pendingSelfLastUtterance = openingText;
    renderHistory(state.pendingInitialHistory, dom.sideSelect.value);

    if (data.media.audio && data.media.audio.available) {
      setAudioSource(data.media.audio.wav_url);
      await autoplayGeneratedMedia(
        "AI 开篇立论已生成，正在自动播放。",
        "AI 开篇立论已生成，可手动播放语音。",
      );
    } else {
      setStage("idle", "AI 开篇立论已生成，但语音不可用。");
    }

    dom.recordStatus.textContent = "AI 开篇完成，现在可以开始与你辩论。";
    dom.silenceStatus.textContent = "点击“开始发言”，进入你的回合。";
  } catch (error) {
    setStage("idle", "AI 开篇失败。");
    dom.recordStatus.textContent = `AI 开篇失败：${error.message}`;
    dom.silenceStatus.textContent = "请检查模型配置后重试。";
  } finally {
    setControlsDuringSubmitting(false);
  }
}

async function generateOpening() {
  const motion = dom.topicInput.value.trim();
  if (!motion) {
    dom.recordStatus.textContent = "请先填写辩题，再让 AI 开篇。";
    return;
  }

  syncSessionId();
  setControlsDuringSubmitting(true);
  dom.recordStatus.textContent = "AI 正在准备开篇立论。";
  dom.silenceStatus.textContent = "生成完成后会自动播放语音与视频。";
  setStage("thinking", "AI 正在生成开篇立论。");

  try {
    const data = await requestJson("/api/opening", {
      motion,
      side: dom.sideSelect.value,
      voice: dom.voiceInput.value.trim() || "Cherry",
    });

    applyStageConfig(data.media.stage);
    const openingText = data.speech_text || "";
    const warnings = Array.isArray(data.warnings) ? data.warnings : [];
    const firstWarning = warnings.length > 0 ? warnings[0] : "";
    const savedHint = data.artifacts && data.artifacts.attempt_dir
      ? `本次开篇结果已保存到：${data.artifacts.attempt_dir}`
      : "点击“开始发言”，进入你的回合。";

    state.pendingInitialHistory = openingText
      ? [{ speaker: dom.sideSelect.value, text: openingText }]
      : [];
    state.pendingSelfLastUtterance = openingText;
    renderHistory(state.pendingInitialHistory, dom.sideSelect.value);

    if (data.media.audio && data.media.audio.available) {
      setAudioSource(data.media.audio.wav_url);
      await autoplayGeneratedMedia(
        "AI 开篇立论已生成，正在自动播放。",
        "AI 开篇立论已生成，可手动播放语音。",
      );
    } else {
      setStage("idle", firstWarning || "AI 开篇立论已生成，但语音不可用。");
    }

    dom.recordStatus.textContent = firstWarning
      ? `AI 开篇完成，但有一项提醒：${firstWarning}`
      : "AI 开篇完成，现在可以开始与你辩论。";
    dom.silenceStatus.textContent = savedHint;
  } catch (error) {
    setStage("idle", "AI 开篇失败。");
    dom.recordStatus.textContent = `AI 开篇失败：${error.message}`;
    dom.silenceStatus.textContent = "请检查模型配置后重试。";
  } finally {
    setControlsDuringSubmitting(false);
  }
}

function resetConversationUi() {
  state.sessionId = generateSessionId();
  state.pendingInitialHistory = [];
  state.pendingSelfLastUtterance = "";
  syncSessionId();
  dom.chatFeed.innerHTML = "";
  dom.emptyState.style.display = "";
  dom.chatFeed.appendChild(dom.emptyState);
  dom.recordStatus.textContent = "已创建新会话，可以开始发言。";
  dom.silenceStatus.textContent = "连续静音 10 秒会自动结束当前发言。";
}

dom.newSessionBtn.addEventListener("click", () => {
  resetConversationUi();
});

dom.generateOpeningBtn.addEventListener("click", () => {
  generateOpening();
});

dom.startRecordBtn.addEventListener("click", async () => {
  try {
    await startRecording();
  } catch (error) {
    dom.recordStatus.textContent = `无法开始录音：${error.message}`;
    dom.silenceStatus.textContent = "请检查麦克风权限后再试。";
  }
});

dom.stopRecordBtn.addEventListener("click", () => {
  finalizeTurn("manual");
});

dom.aiAudioPlayer.addEventListener("play", () => {
  resetVideoSource(state.speakingVideoUrl, state.speakingVideoLoop);
  dom.stageVideo.play().catch(() => {});
  dom.stageBadge.textContent = "发言中";
  dom.stageBadge.className = "badge badge-speaking";
  dom.stageHint.textContent = "AI 语音正在播放。";
});

dom.aiAudioPlayer.addEventListener("pause", () => {
  if (!dom.aiAudioPlayer.ended) {
    dom.stageVideo.pause();
    setStage("idle", "AI 语音已暂停。");
  }
});

dom.aiAudioPlayer.addEventListener("ended", () => {
  dom.stageVideo.pause();
  setStage("idle", "AI 语音播放结束，等待你的下一轮发言。");
});

syncSessionId();
setStage("idle", "等待开始本轮辩论");
resetConversationUi();
