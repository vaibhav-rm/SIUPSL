const $ = (id) => document.getElementById(id);

const el = {
  dot: $("conn-dot"),
  modelBadge: $("model-badge"),
  sourceBadge: $("source-badge"),
  udpBadge: $("udp-badge"),
  policy: $("policy"),
  dropRate: $("drop-rate"),
  dropRateLabel: $("drop-rate-label"),
  reconstruct: $("reconstruct"),
  colorFix: $("color-fix"),
  classifyClean: $("classify-clean"),
  apply: $("apply"),
  reset: $("reset"),
  reconImage: $("recon-image"),
  cleanImage: $("clean-image"),
  predLabel: $("pred-main").querySelector(".pred-label"),
  predConf: $("pred-main").querySelector(".pred-conf"),
  top5: $("top5"),
  cleanPred: $("clean-pred"),
  statFrames: $("stat-frames"),
  statFps: $("stat-fps"),
  statDrop: $("stat-drop"),
  statLatency: $("stat-latency"),
  statPackets: $("stat-packets"),
  statDropped: $("stat-dropped"),
  frameSeq: $("frame-seq"),
  frameSize: $("frame-size"),
  frameProc: $("frame-proc"),
  historyBody: $("history-body"),
  spark: $("spark"),
  notice: $("notice"),
  diag: $("diag"),
};

let settings = {
  policy: "importance",
  drop_rate: 0.15,
  reconstruct: "blend",
  classify_clean: true,
  color_fix: "swap",
};
let controlsDirty = false;
let historyCount = 0;
const sparkValues = [];
const MAX_SPARK = 80;

function reflectSettings() {
  if (controlsDirty) return;
  el.policy.value = settings.policy;
  el.dropRate.value = Math.round(settings.drop_rate * 100);
  el.dropRateLabel.textContent = `${Math.round(settings.drop_rate * 100)}%`;
  el.reconstruct.value = settings.reconstruct;
  if (settings.color_fix) el.colorFix.value = settings.color_fix;
  el.classifyClean.checked = !!settings.classify_clean;
}

function setModelBadge(model) {
  if (!model) return;
  if (model.available) {
    el.modelBadge.textContent = `model: ${model.name}`;
    el.modelBadge.className = "badge good";
  } else {
    el.modelBadge.textContent = "model: unavailable";
    el.modelBadge.className = "badge bad";
    el.modelBadge.title = model.error || "";
  }
}

function setUdpBadge(port) {
  if (port !== undefined && port !== null) {
    el.udpBadge.textContent = `UDP: :${port}`;
  }
}

function showNotice(message, warn = false) {
  if (!message) {
    el.notice.classList.add("hidden");
    el.notice.textContent = "";
    return;
  }
  el.notice.textContent = message;
  el.notice.className = `notice${warn ? " warn" : ""}`;
}

function renderDiagnostics(data) {
  const pkts = data.packets_in ?? 0;
  const bad = data.bad_datagrams ?? 0;
  const frames = data.completed_frames ?? 0;
  const errs = data.processing_errors ?? 0;
  const partial = data.partial_frames ?? 0;
  el.diag.textContent =
    `udp: ${pkts} pkts · bad: ${bad} · complete frames: ${frames} · ` +
    `partial: ${partial} · errors: ${errs}`;
  if (pkts > 0 || bad > 0) {
    el.udpBadge.textContent = `UDP: ${pkts} pkts`;
  }
  if (errs > 0 && data.last_error) {
    showNotice(`Server error: ${data.last_error}`);
  } else if (bad > 0 && pkts === 0) {
    showNotice(
      "Datagrams are arriving but rejected. The Pi is running an old edge client — " +
        "re-copy edge/ to the Pi and restart edge_node.py (protocol v2)."
    );
  } else if (pkts === 0) {
    showNotice(
      "No UDP datagrams yet. Check the Pi's --server IP, that the laptop firewall " +
        "allows UDP " + (data.udp_port ?? 5005) + ", and WSL networking."
    , true);
  } else if (frames > 0) {
    showNotice("");
  }
}

function renderPrediction(msg) {
  const pred = msg.prediction;
  if (!pred) {
    el.predLabel.textContent = "—";
    el.predConf.textContent = msg.model && msg.model.available
      ? "waiting for frames…"
      : "classifier unavailable (run without --model none and install torch)";
    el.top5.innerHTML = "";
    return;
  }
  el.predLabel.textContent = pred.label;
  el.predConf.textContent = `${(pred.confidence * 100).toFixed(1)}% confidence · reconstructed frame`;
  el.top5.innerHTML = "";
  (pred.top5 || []).forEach((entry) => {
    const row = document.createElement("div");
    row.className = "bar";
    const pct = (entry.confidence * 100).toFixed(1);
    row.innerHTML = `
      <div class="bar-head"><span>${entry.label}</span><span>${pct}%</span></div>
      <div class="track"><div class="fill" style="width:${Math.max(1, entry.confidence * 100)}%"></div></div>`;
    el.top5.appendChild(row);
  });
}

function renderCleanPrediction(msg) {
  if (msg.clean_prediction) {
    const p = msg.clean_prediction;
    el.cleanPred.classList.remove("hidden");
    el.cleanPred.textContent =
      `clean-frame prediction: ${p.label} (${(p.confidence * 100).toFixed(1)}%)`;
  } else {
    el.cleanPred.classList.add("hidden");
  }
}

function renderStats(msg) {
  const s = msg.stats || {};
  el.statFrames.textContent = s.frames ?? 0;
  el.statFps.textContent = (s.fps ?? 0).toFixed(1);
  el.statDrop.textContent = `${((s.packet_drop_rate ?? 0) * 100).toFixed(1)}%`;
  el.statLatency.textContent = `${Math.round(s.last_latency_ms ?? 0)} ms`;
  el.statPackets.textContent = s.packets ?? 0;
  el.statDropped.textContent = s.dropped ?? 0;

  const f = msg.frame || {};
  el.frameSeq.textContent = msg.seq ?? "—";
  el.frameSize.textContent = `${f.width ?? "?"}×${f.height ?? "?"}`;
  el.frameProc.textContent = `${Math.round(msg.processing_ms ?? 0)} ms`;
}

function addHistory(msg) {
  historyCount += 1;
  const tr = document.createElement("tr");
  const pred = msg.prediction ? `${msg.prediction.label} (${(msg.prediction.confidence * 100).toFixed(0)}%)` : "—";
  tr.innerHTML = `
    <td class="num">${historyCount}</td>
    <td class="num">${msg.seq}</td>
    <td>${msg.settings.policy}</td>
    <td class="num">${(msg.settings.drop_rate * 100).toFixed(0)}%</td>
    <td class="num">${msg.packets.dropped}/${msg.packets.total}</td>
    <td class="num">${Math.round(msg.latency_ms)} ms</td>
    <td>${pred}</td>`;
  el.historyBody.prepend(tr);
  while (el.historyBody.children.length > 25) {
    el.historyBody.removeChild(el.historyBody.lastChild);
  }
}

function drawSpark() {
  const canvas = el.spark;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  ctx.strokeStyle = "#1f2b39";
  ctx.lineWidth = 1;
  for (let i = 1; i < 4; i++) {
    ctx.beginPath();
    ctx.moveTo(0, (h / 4) * i);
    ctx.lineTo(w, (h / 4) * i);
    ctx.stroke();
  }
  if (sparkValues.length < 2) return;
  const maxVal = 1;
  ctx.beginPath();
  sparkValues.forEach((v, i) => {
    const x = (i / (MAX_SPARK - 1)) * w;
    const y = h - (v / maxVal) * (h - 6) - 3;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  const grad = ctx.createLinearGradient(0, 0, w, 0);
  grad.addColorStop(0, "#38bdf8");
  grad.addColorStop(1, "#a78bfa");
  ctx.strokeStyle = grad;
  ctx.lineWidth = 2;
  ctx.stroke();
}

function handleFrame(msg) {
  if (msg.source) {
    el.sourceBadge.textContent = `source: ${msg.source.host}`;
  }
  if (msg.recon_image) el.reconImage.src = msg.recon_image;
  if (msg.clean_image) el.cleanImage.src = msg.clean_image;
  if (msg.settings) {
    settings = msg.settings;
    reflectSettings();
  }
  setModelBadge(msg.model);
  renderPrediction(msg);
  renderCleanPrediction(msg);
  renderStats(msg);
  addHistory(msg);
  sparkValues.push(msg.packets.drop_rate || 0);
  if (sparkValues.length > MAX_SPARK) sparkValues.shift();
  drawSpark();
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => {
    el.dot.classList.add("on");
  };
  ws.onmessage = (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch {
      return;
    }
    if (msg.type === "frame") handleFrame(msg);
    else if (msg.type === "hello" || msg.type === "settings") {
      if (msg.settings) {
        settings = msg.settings;
        reflectSettings();
      }
      if (msg.model) setModelBadge(msg.model);
      if (msg.stats) renderStats({ stats: msg.stats });
    } else if (msg.type === "error") {
      console.warn(msg.message);
      showNotice(msg.message);
    }
  };
  ws.onclose = () => {
    el.dot.classList.remove("on");
    setTimeout(connect, 1500);
  };
  ws.onerror = () => ws.close();
}

async function loadStatus() {
  try {
    const res = await fetch("/api/status");
    const data = await res.json();
    if (data.settings) {
      settings = data.settings;
      reflectSettings();
    }
    setModelBadge(data.model);
    setUdpBadge(data.udp_port);
    if (data.stats) renderStats({ stats: data.stats });
    renderDiagnostics(data);
  } catch (err) {
    console.warn("status failed", err);
  }
}

async function applySettings() {
  const payload = {
    policy: el.policy.value,
    drop_rate: Number(el.dropRate.value) / 100,
    reconstruct: el.reconstruct.value,
    classify_clean: el.classifyClean.checked,
    color_fix: el.colorFix.value,
  };
  try {
    const res = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (data.settings) {
      controlsDirty = false;
      settings = data.settings;
      reflectSettings();
    }
  } catch (err) {
    console.warn("settings failed", err);
    showNotice("Could not apply settings", true);
  }
}

async function resetMetrics() {
  await fetch("/api/reset", { method: "POST" });
  el.historyBody.innerHTML = "";
  historyCount = 0;
  sparkValues.length = 0;
  drawSpark();
  loadStatus();
}

el.dropRate.addEventListener("input", () => {
  el.dropRateLabel.textContent = `${el.dropRate.value}%`;
  controlsDirty = true;
});
[el.policy, el.reconstruct, el.colorFix, el.classifyClean].forEach((node) => {
  node.addEventListener("change", () => {
    controlsDirty = true;
  });
});
el.apply.addEventListener("click", applySettings);
el.reset.addEventListener("click", resetMetrics);

loadStatus();
setInterval(loadStatus, 3000);
reflectSettings();
drawSpark();
connect();
