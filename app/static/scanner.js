"use strict";

const byId = id => document.getElementById(id);
const form = byId("scanner");
const maxBytes = Number(form.dataset.limit);
const text = byId("email-text");
const picker = byId("file-input");
const dropZone = byId("drop-zone");
const submit = byId("submit");
const clear = byId("clear");
const report = byId("report");
const results = byId("results");
const errorBox = byId("error");
const health = byId("health");
const encoder = new TextEncoder();
const modes = [byId("upload-mode"), byId("paste-mode")];
let uploading = true;
let file = null;
let busy = false;
let inputError = "";

function showHealth(online) {
  health.className = online ? "online" : "offline";
  health.textContent = online ? "Engine online" : "Engine unavailable";
}

async function checkHealth() {
  try {
    const response = await fetch(health.dataset.url, { cache: "no-store", redirect: "error" });
    showHealth(response.ok && (await response.json()).status === "ok");
  } catch {
    showHealth(false);
  }
}

byId("open-help").addEventListener("click", () => byId("guide").showModal());
byId("close-help").addEventListener("click", () => byId("guide").close());

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = !message;
}

function updateControls() {
  const hasInput = uploading ? Boolean(file) : Boolean(text.value.trim());
  submit.disabled = busy || !hasInput || Boolean(inputError);
  submit.querySelector("span").textContent = busy ? "Scanning…" : "Scan email";
  clear.hidden = !file && !text.value && !inputError;
  for (const control of [...modes, picker, byId("browse"), text, clear]) {
    control.disabled = busy;
  }
  form.setAttribute("aria-busy", String(busy));
  results.setAttribute("aria-busy", String(busy));
}

function showPending(scanning) {
  report.hidden = true;
  byId("timing").hidden = true;
  byId("empty-state").hidden = false;
  byId("state-title").textContent = scanning ? "Scanning email…" : "Awaiting scan";
  byId("state-description").textContent = scanning
    ? "Checking the message for phishing indicators."
    : "Your risk score and detected indicators will appear here after a scan.";
  byId("announcement").textContent = scanning ? "Scanning email." : "";
}

function inputChanged(message = "") {
  inputError = message;
  showError(message);
  showPending(false);
  updateControls();
}

function updateText() {
  const count = Array.from(text.value).length;
  byId("text-count").textContent = count.toLocaleString("en-US") + (count === 1 ? " character" : " characters");
  const tooLarge = encoder.encode(text.value).length > maxBytes;
  inputChanged(tooLarge ? "Pasted text exceeds 1 MiB. Shorten the message before scanning." : "");
}

function selectMode(useFile) {
  if (busy || uploading === useFile) return;
  uploading = useFile;
  modes[0].setAttribute("aria-pressed", String(uploading));
  modes[1].setAttribute("aria-pressed", String(!uploading));
  byId("file-panel").hidden = !uploading;
  byId("paste-panel").hidden = uploading;
  if (uploading) {
    inputChanged();
  } else {
    updateText();
    text.focus();
  }
}

function formatBytes(size) {
  if (size < 1024) return size + (size === 1 ? " byte" : " bytes");
  return (size / 1024).toFixed(1) + " KiB";
}

function displayFile(selected) {
  file = selected;
  picker.value = "";
  byId("drop-hint").hidden = Boolean(file);
  byId("selection").hidden = !file;
  byId("file-name").textContent = file ? file.name : "";
  byId("file-size").textContent = file ? formatBytes(file.size) : "";
  byId("browse").textContent = file ? "Change file" : "Browse files";
}

function chooseFiles(files) {
  if (busy) return;
  const candidate = files[0];
  let message = "";
  if (files.length !== 1) message = "Select one TXT or EML file at a time.";
  else if (!/^.+\.(txt|eml)$/i.test(candidate.name)) message = "Choose a TXT or EML file.";
  else if (!candidate.size) message = "The file is empty. Choose another email.";
  else if (candidate.size > maxBytes) message = "This file exceeds 1 MiB. Choose a smaller email.";

  displayFile(message ? null : candidate);
  inputChanged(message);
  if (file) byId("announcement").textContent = "File selected. Ready to scan.";
}

modes[0].addEventListener("click", () => selectMode(true));
modes[1].addEventListener("click", () => selectMode(false));
text.addEventListener("input", updateText);
byId("browse").addEventListener("click", () => picker.click());
picker.addEventListener("change", () => {
  if (picker.files.length) chooseFiles(picker.files);
});

// Prevent the browser from opening a dropped email or navigating to a dropped URL.
for (const type of ["dragover", "drop"]) {
  document.addEventListener(type, event => event.preventDefault());
}
dropZone.addEventListener("dragover", () => {
  if (!busy) dropZone.classList.add("dragging");
});
dropZone.addEventListener("dragleave", event => {
  if (!dropZone.contains(event.relatedTarget)) dropZone.classList.remove("dragging");
});
dropZone.addEventListener("drop", event => {
  dropZone.classList.remove("dragging");
  chooseFiles(event.dataTransfer.files);
});

clear.addEventListener("click", () => {
  text.value = "";
  displayFile(null);
  for (const id of ["warnings", "findings", "performed", "unavailable", "score", "risk-level", "duration", "indicator-count"]) {
    byId(id).replaceChildren();
  }
  updateText();
  (uploading ? byId("browse") : text).focus();
});

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

function findingRow(item) {
  const row = element("li");
  const heading = element("div", undefined, "finding-heading");
  heading.append(element("strong", item.rule), element("span", "+" + item.points + " pts", "points"));
  row.append(heading, element("p", item.explanation));
  return row;
}

function validReport(data) {
  const strings = list => Array.isArray(list) && list.every(item => typeof item === "string");
  return data && Number.isSafeInteger(data.scan_id) && data.scan_id > 0
    && Number.isInteger(data.risk_score) && data.risk_score >= 0 && data.risk_score <= 100
    && ["Low", "Medium", "High", "Critical"].includes(data.risk_level)
    && Number.isFinite(data.duration_ms) && data.duration_ms >= 0
    && Array.isArray(data.indicators) && data.indicators.every(item => item
      && typeof item.rule === "string" && typeof item.explanation === "string"
      && Number.isInteger(item.points))
    && strings(data.checks_performed) && strings(data.warnings)
    && data.checks_unavailable && typeof data.checks_unavailable === "object"
    && !Array.isArray(data.checks_unavailable) && strings(Object.values(data.checks_unavailable));
}

function renderReport(data) {
  const { risk_score: score, risk_level: level, indicators, warnings } = data;
  report.dataset.level = level;
  byId("score").textContent = score;
  byId("risk-level").textContent = level + " risk";
  byId("arc").setAttribute("stroke-dasharray", score + " 100");
  byId("duration").textContent = data.duration_ms + " ms";
  byId("saved-scan").textContent = "Saved to history · Scan #" + data.scan_id;

  byId("warning-box").hidden = !warnings.length;
  byId("warnings").replaceChildren(...warnings.map(warning => element("li", warning)));
  byId("indicator-count").textContent = indicators.length;
  byId("findings").replaceChildren(...indicators.map(findingRow));
  byId("no-findings").hidden = Boolean(indicators.length);
  byId("performed").replaceChildren(...data.checks_performed.map(check => element("li", check)));
  const unavailable = Object.entries(data.checks_unavailable);
  byId("all-available").hidden = Boolean(unavailable.length);
  byId("unavailable").replaceChildren(...unavailable.map(([check, reason]) => {
    const row = element("li", check);
    row.append(element("p", reason));
    return row;
  }));

  byId("empty-state").hidden = true;
  report.hidden = false;
  byId("timing").hidden = false;
  byId("announcement").textContent = "Scan complete. " + level + " risk, " + score + " out of 100.";
  document.dispatchEvent(new Event("scan-saved"));
  if (byId("scan-view").hidden) return;
  results.focus({ preventScroll: true });
  if (results.getBoundingClientRect().top > window.innerHeight / 2) {
    results.scrollIntoView({ block: "start" });
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (busy || submit.disabled) return;
  const options = { method: "POST", mode: "same-origin", redirect: "error", cache: "no-store" };
  if (uploading) {
    options.body = new FormData();
    options.body.append("file", file);
  } else {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify({ text: text.value });
  }

  busy = true;
  showError("");
  showPending(true);
  updateControls();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 30000);
  try {
    const response = await fetch(form.action, { ...options, signal: controller.signal });
    const data = await response.json().catch(() => null);
    if (!response.ok || !validReport(data)) {
      showPending(false);
      const message = data?.error?.message;
      showError(typeof message === "string" && message ? message : "The scan failed. Please try again.");
      return;
    }
    showHealth(true);
    renderReport(data);
  } catch (error) {
    showPending(false);
    showError(error.name === "AbortError"
      ? "The scan timed out. Please try again."
      : "Unable to reach the scanner. Check your connection and try again.");
    checkHealth();
  } finally {
    clearTimeout(timer);
    busy = false;
    updateControls();
  }
});

checkHealth();
updateControls();
