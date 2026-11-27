"use strict";

const $ = (id) => document.getElementById(id);
const form = $("query");
const config = fetch("./api/config").then((response) => response.json()).catch(() => ({}));
const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
let language;
let num;
let pct;
let view;
let status;
let busy = false;

function t(key, values = {}) {
  const translations = messages[language];
  const template = Object.hasOwn(translations, key) ? translations[key] : translations.connectionError;
  return template.replace(/\{(\w+)\}/g, (placeholder, name) => {
    const value = values[name];
    if (value === undefined) return placeholder;
    return typeof value === "number" ? num.format(value) : value;
  });
}

function savedLanguage() {
  try {
    const saved = localStorage.getItem("recorderHistory.language");
    if (saved === "en" || saved === "pl") return saved;
  } catch {
    // The panel still works when the iframe cannot access browser storage.
  }
  const supported = navigator.languages.find((locale) => /^(en|pl)(-|$)/i.test(locale));
  return supported?.split("-")[0].toLowerCase() ?? "en";
}

function applyLanguage(selected) {
  language = selected;
  document.documentElement.lang = language;
  $("language").value = language;
  num = new Intl.NumberFormat(language);
  pct = new Intl.NumberFormat(language, { maximumFractionDigits: 2 });
  for (const element of document.querySelectorAll("[data-i18n]")) {
    element.textContent = t(element.dataset.i18n);
  }
  $("time-info").textContent = t("timeHint", { timezone });
  showOperation();
  if (view) render(view);
  renderActive();
  renderHistory();
  showStatus();
}

function showStatus() {
  $("status").textContent = status ? t(status.key, status.values) : "";
}

function setStatus(key, values) {
  status = key ? { key, values } : undefined;
  showStatus();
}

function showError(error) {
  setStatus(error.message, { detail: error.cause });
}

function bytes(value) {
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit++;
  }
  return `${pct.format(value)} ${units[unit]}`;
}

function showOperation() {
  const operation = $("operation").value;
  $("delta-settings").hidden = operation !== "simplify";
  $("state-settings").hidden = operation !== "remove";
  $("purge-settings").hidden = operation !== "purge";
  $("keep-days").required = operation === "purge";
  $("date-settings").hidden = operation === "purge";
  $("time-info").hidden = operation === "purge";
  $("entities").setAttribute("aria-required", String(operation !== "report"));
  $("expand-entities").disabled = busy || !/[*?]/.test($("entities").value);
  $("submit").textContent = operation === "report" ? t("generate") : t("preview");
}

function dateValue(id) {
  const value = $(id).value;
  return value ? new Date(value).getTime() / 1000 : null;
}

function readForm() {
  const operation = $("operation").value;
  if (operation === "purge") {
    return { operation, entities: $("entities").value, keep_days: $("keep-days").valueAsNumber };
  }
  return {
    operation,
    entities: $("entities").value,
    start: dateValue("start"),
    end: dateValue("end"),
    delta: $("delta").value.trim().replace(",", "."),
    state: $("state").value,
  };
}

async function jsonResponse(response) {
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "connectionError", { cause: body.detail });
  return body;
}

async function resolveEntities(value) {
  const { entities } = await jsonResponse(await fetch("./api/entities/expand", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Recorder-Request": "1" },
    body: JSON.stringify({ entities: value }),
  }));
  const list = entities.join("\n");
  $("entities").value = list;
  updateEntityHistory();
  return { list, count: entities.length };
}

$("expand-entities").addEventListener("click", async () => {
  if (busy) return;
  invalidate();
  setBusy(true);
  setStatus("expandingEntities");
  try {
    const { count } = await resolveEntities($("entities").value);
    setStatus("entitiesExpanded", { count });
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
  }
});

async function run(payload) {
  const { job } = await jsonResponse(await fetch("./api/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Recorder-Request": "1" },
    body: JSON.stringify(payload),
  }));
  refreshActive();
  for (;;) {
    const data = await jsonResponse(await fetch(`./api/jobs/${encodeURIComponent(job)}`));
    if (!data.pending) return data;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

function textElement(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

async function copyEntityId(entity) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(entity);
      return true;
    } catch {
      // An ingress iframe can restrict the Clipboard API even on HTTPS.
    }
  }
  const previousFocus = document.activeElement;
  const field = document.createElement("textarea");
  field.value = entity;
  field.readOnly = true;
  field.className = "clipboard-buffer";
  document.body.append(field);
  try {
    field.select();
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    field.remove();
    previousFocus?.focus({ preventScroll: true });
  }
}

function copyEntityButton(entity) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy-entity";
  button.title = t("copyEntity", { entity });
  button.setAttribute("aria-label", button.title);
  button.append(textElement("span", ""));
  let reset;
  button.addEventListener("click", async () => {
    const copied = await copyEntityId(entity);
    const message = t(copied ? "entityCopied" : "entityCopyFailed", { entity });
    $("clipboard-status").textContent = message;
    button.dataset.feedback = copied ? "✓" : "!";
    button.title = message;
    clearTimeout(reset);
    reset = setTimeout(() => {
      delete button.dataset.feedback;
      button.title = t("copyEntity", { entity });
    }, 1800);
  });
  return button;
}

function entityCell(entity) {
  const cell = textElement("span", entity);
  cell.append(copyEntityButton(entity));
  return cell;
}

function table(id, labels, rows) {
  const node = document.createElement("table");
  const heading = node.createTHead().insertRow();
  for (const label of labels) {
    const column = textElement("th", label);
    column.scope = "col";
    heading.append(column);
  }
  const body = node.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) {
      const cell = row.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
  }
  $(id).replaceChildren(node);
}

function metrics(items) {
  $("metrics").replaceChildren(...items.map(([label, value]) => {
    const box = document.createElement("div");
    box.append(textElement("strong", value), textElement("span", label));
    return box;
  }));
}

function durationLabel(seconds) {
  if (seconds < 60) return t("durationSeconds", { seconds: pct.format(seconds) });
  const minutes = Math.floor(seconds / 60);
  return t("durationMinutes", { minutes, seconds: Math.floor(seconds % 60) });
}

function renderDuration(id, duration, queued = false) {
  $(id).hidden = duration == null;
  if (duration != null) {
    $(id).textContent = t(queued ? "submissionDuration" : "resultDuration", {
      duration: durationLabel(duration),
    });
  }
}

function render({ payload, result, cleanup, archived = false }) {
  const isReport = payload.operation === "report";
  $("result-title").textContent = isReport ? t("historyReport") : t("deletePreview");
  renderDuration("result-duration", archived ? payload.duration : result.duration);
  $("result-note").textContent = isReport
    ? t("reportNote")
    : t(payload.operation === "purge" ? "purgePreviewNote" : "previewNote");
  $("sample").replaceChildren();
  if (isReport) {
    metrics([[t("entries"), num.format(result.entries)], [t("logicalSize"), bytes(result.logical_bytes)],
      [t("sharedSize"), bytes(result.logical_bytes - result.shared_reference_bytes + result.shared_bytes)]]);
    table("table", [t("entity"), t("entries"), t("logicalSize")],
      result.entities.map((row) => [entityCell(row.entity), num.format(row.entries), bytes(row.logical_bytes)]));
  } else {
    metrics([[t("entriesInRange"), num.format(result.entries)], [t("toDelete"), num.format(result.candidates)],
      [t("historyShare"), `${pct.format(result.percent)}%`], [t("rowSize"), bytes(result.bytes)]]);
    table("table", [t("entity"), t("entries"), t("toDelete"), t("historyShare"), t("rowSize")],
      result.entities.map((row) => [entityCell(row.entity), num.format(row.entries), num.format(row.candidates),
        `${pct.format(row.entries ? 100 * row.candidates / row.entries : 0)}%`, bytes(row.bytes)]));
    if (result.sample.length) {
      table("sample", [t("sampleEntity"), t("state"), t("recordedAt")],
        result.sample.map((row) => [entityCell(row.entity), row.state,
          row.ts === null ? "—" : new Date(row.ts * 1000).toLocaleString(language)]));
    }
    $("delete").hidden = !cleanup || !result.candidates;
    $("cleanup-note").textContent = cleanup
      ? t("backupNote")
      : t("cleanupDisabled");
  }
  $("cleanup").hidden = isReport || archived;
  if (archived) $("history-detail").after($("result"));
  else $("history-section").before($("result"));
  $("result").hidden = false;
}

function setBusy(value) {
  busy = value;
  for (const field of form.elements) field.disabled = value;
  $("delete").disabled = value;
  $("repeat-purge").disabled = value;
  $("expand-entities").disabled = value || !/[*?]/.test($("entities").value);
}

function invalidate() {
  view = undefined;
  $("history-section").before($("result"));
  $("result").hidden = true;
  setStatus();
}

form.addEventListener("input", () => {
  invalidate();
  showOperation();
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  submitPreview(readForm());
});

async function submitPreview(payload, focusResult = false) {
  if (busy) return;
  invalidate();
  if (payload.operation !== "report" && !payload.entities.trim()) {
    setStatus("entitiesRequired");
    $("entities").focus();
    return;
  }
  setBusy(true);
  try {
    if (/[*?]/.test(payload.entities)) {
      setStatus("expandingEntities");
      const { list, count } = await resolveEntities(payload.entities);
      payload = { ...payload, entities: list };
      if (payload.operation === "purge" && count !== 1) {
        setStatus("purgeOneEntity");
        return;
      }
    }
    setStatus("reading");
    const [result, { cleanup }] = await Promise.all([run(payload), config]);
    view = { payload, result, cleanup };
    render(view);
    setStatus("ready");
    if (focusResult) $("result-title").focus();
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
    refreshHistory();
  }
}

$("delete").addEventListener("click", () => {
  if (!view?.result.token || busy) return;
  const { payload, result } = view;
  $("confirm-note").textContent = payload.operation === "purge"
    ? t(payload.keep_days === 0 ? "confirmPurgeAll" : "confirmPurgeDays",
      { entity: result.entity, days: payload.keep_days })
    : t("confirmCount", { count: result.candidates });
  $("confirm").returnValue = "cancel";
  $("confirm").showModal();
});

$("confirm").addEventListener("close", async () => {
  if ($("confirm").returnValue !== "delete" || !view?.result.token || busy) return;
  const { payload, result } = view;
  invalidate();
  setBusy(true);
  setStatus("deleting");
  try {
    const applied = await run({ ...payload, token: result.token });
    if (applied.queued) setStatus("purgeQueued");
    else setStatus("deleted", { count: applied.deleted });
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
    refreshHistory();
  }
});

$("language").addEventListener("change", (event) => {
  const selected = event.target.value;
  applyLanguage(selected);
  try {
    localStorage.setItem("recorderHistory.language", selected);
  } catch {
    // The language change applies for this visit even without browser storage.
  }
});

const operationKeys = { report: "sizeReport", simplify: "simplify", remove: "removeState", purge: "purgeEntity" };
const statusKeys = { running: "historyRunning", completed: "historyCompleted", failed: "historyFailed",
  queued: "purgeQueuedShort", cancelled: "jobCancelled", interrupted: "historyInterrupted" };
let active;
let activeError;
let history = [];
let historyOffset = 0;
let enteredEntity;
let showAllHistory = false;
let historyFilterTimer;
let historyMore = false;
let historyError;
let historyLoaded = false;
let historyRequest = 0;
let selectedHistory;
let refreshingActive = false;
let cancelling = false;

function operationLabel(entry) {
  return entry.applying ? t("applyOperation", { operation: t(operationKeys[entry.operation]) })
    : t(operationKeys[entry.operation]);
}

function localDate(timestamp) {
  return new Date(timestamp * 1000).toLocaleString(language);
}

function renderActive() {
  $("active-section").hidden = !active && !activeError;
  $("active-error").textContent = activeError ? t(activeError) : "";
  $("cancel-job").hidden = !active;
  if (!active) {
    $("active-description").textContent = "";
    $("active-time").textContent = "";
    return;
  }
  $("active-description").textContent = t("activeDescription", {
    operation: operationLabel(active), backend: active.backend,
    stage: t(active.cancelling ? "jobCancelling" : active.stage),
  });
  $("active-time").textContent = t("activeTime", {
    started: localDate(active.started), seconds: Math.max(0, Math.floor(Date.now() / 1000 - active.started)),
  });
  $("cancel-job").disabled = !active.cancellable || cancelling;
}

async function refreshActive() {
  if (refreshingActive) return;
  refreshingActive = true;
  try {
    const previous = active?.id;
    ({ active } = await jsonResponse(await fetch("./api/active")));
    if (previous !== active?.id) refreshHistory();
  } catch {
    // Poll again after a transient disconnect.
  } finally {
    refreshingActive = false;
    renderActive();
  }
}

$("cancel-job").addEventListener("click", async () => {
  if (!active?.cancellable || cancelling) return;
  cancelling = true;
  activeError = undefined;
  renderActive();
  try {
    await changeJob(`./api/jobs/${encodeURIComponent(active.id)}/cancel`, "POST");
  } catch (error) {
    activeError = error.message;
  } finally {
    cancelling = false;
    await refreshActive();
  }
});

function changeJob(url, method) {
  return fetch(url, { method, headers: { "X-Recorder-Request": "1" } }).then(jsonResponse);
}

function historyButton(key, action, className) {
  const button = textElement("button", t(key));
  button.type = "button";
  if (className) button.className = className;
  button.addEventListener("click", () => action(button));
  return button;
}

function renderHistory() {
  const entity = showAllHistory ? undefined : enteredEntity;
  $("history-title").textContent = entity ? t("entityHistoryTitle", { entity }) : t("historyTitle");
  if (entity) $("history-title").append(copyEntityButton(entity));
  $("toggle-history-filter").hidden = !enteredEntity;
  $("toggle-history-filter").textContent = t(showAllHistory ? "showEntityHistory" : "showAllHistory");
  $("history-status").textContent = historyError ? t(historyError)
    : !historyLoaded ? t("historyLoading") : history.length ? ""
      : t(entity ? "entityHistoryEmpty" : "historyEmpty");
  $("newer-history").hidden = historyOffset === 0;
  $("older-history").hidden = !historyMore;
  $("history-table").replaceChildren();
  if (history.length) {
    table("history-table", ["historyStarted", "operation", "historyStatus", "historyDuration", "historyActions"].map((key) => t(key)),
      history.map((entry) => {
        const actions = document.createElement("div");
        actions.className = "history-actions";
        actions.append(historyButton("historyOpen", () => openHistory(entry.id)));
        if (entry.status !== "running") {
          actions.append(historyButton("historyDelete", (button) => removeHistory(entry.id, button), "danger"));
        }
        const state = document.createElement("div");
        state.append(textElement("div", t(statusKeys[entry.status])));
        if (entry.stale) state.append(textElement("small", t("possiblyStale")));
        return [localDate(entry.started), operationLabel(entry), state,
          entry.duration == null ? "—" : durationLabel(entry.duration), actions];
      }));
  }
  renderHistoryDetail();
}

function renderHistoryDetail() {
  const entry = selectedHistory;
  $("history-detail").hidden = !entry;
  if (!entry) return;
  const scope = entry.scope;
  $("history-detail-title").textContent = operationLabel(entry);
  renderDuration("history-duration", entry.duration, entry.status === "queued");
  $("history-stale").hidden = !entry.stale;
  $("repeat-purge").hidden = entry.operation !== "purge" || !scope.entities
    || !Number.isInteger(scope.keep_days) || !["completed", "queued"].includes(entry.status);
  const scopeItems = [
    t("historyEntityScope", { entities: scope.entities?.trim() || t("historyAllEntities") }),
    t("historyDateScope", { start: scope.start == null ? "—" : localDate(scope.start),
      end: scope.end == null ? "—" : localDate(scope.end) }),
  ];
  if (entry.operation === "simplify") scopeItems.push(t("historyDelta", { delta: scope.delta ?? "—" }));
  if (entry.operation === "remove") scopeItems.push(t("historyState", { state: scope.state ?? "—" }));
  if (entry.operation === "purge") {
    scopeItems.splice(1, 1, t(scope.keep_days === 0 ? "purgeAll" : "historyKeepDays", { days: scope.keep_days ?? "—" }));
  }
  $("history-scope").textContent = scopeItems.join(" · ");
  $("history-outcome").textContent = entry.error ? t(entry.error, { detail: entry.detail })
    : entry.result?.queued ? t("purgeQueued")
      : entry.applying && entry.result ? t("deleted", { count: entry.result.deleted })
      : t(statusKeys[entry.status]);
}

function resetHistoryFilter() {
  historyRequest++;
  history = [];
  historyOffset = 0;
  historyMore = false;
  historyLoaded = false;
  historyError = undefined;
  selectedHistory = undefined;
  if (view?.archived) invalidate();
  renderHistory();
}

function updateEntityHistory() {
  const entities = [...new Set($("entities").value.trim().split(/[\s,]+/))];
  const entity = entities.length === 1 && /^[a-z0-9_]+\.[a-z0-9_]+$/.test(entities[0])
    ? entities[0] : undefined;
  if (entity === enteredEntity) return;
  enteredEntity = entity;
  showAllHistory = false;
  resetHistoryFilter();
  clearTimeout(historyFilterTimer);
  historyFilterTimer = setTimeout(() => refreshHistory(), 250);
}

async function refreshHistory(offset = historyOffset) {
  const request = ++historyRequest;
  try {
    const params = new URLSearchParams({ offset });
    if (enteredEntity && !showAllHistory) params.set("entity", enteredEntity);
    const page = await jsonResponse(await fetch(`./api/history?${params}`));
    if (request !== historyRequest) return;
    if (!page.entries.length && offset) {
      return refreshHistory(Math.max(0, offset - 50));
    }
    history = page.entries;
    const selectedSummary = history.find((entry) => entry.id === selectedHistory?.id);
    if (selectedSummary) selectedHistory.stale = selectedSummary.stale;
    historyOffset = offset;
    historyMore = page.more;
    historyLoaded = true;
    historyError = undefined;
  } catch (error) {
    if (request !== historyRequest) return;
    historyError = error.message;
  }
  renderHistory();
}

async function openHistory(id) {
  const entity = enteredEntity;
  const all = showAllHistory;
  try {
    const entry = await jsonResponse(await fetch(`./api/history/${encodeURIComponent(id)}`));
    if (entity !== enteredEntity || all !== showAllHistory) return;
    selectedHistory = entry;
    historyError = undefined;
    if (!busy) {
      setStatus();
      view = entry.result && !entry.applying ? { payload: entry, result: entry.result, archived: true } : undefined;
      if (view) render(view);
      else $("result").hidden = true;
    }
    renderHistory();
    $("history-detail-title").focus();
  } catch (error) {
    historyError = error.message;
    renderHistory();
  }
}

async function removeHistory(id, button) {
  button.disabled = true;
  try {
    await changeJob(`./api/history/${encodeURIComponent(id)}`, "DELETE");
    if (selectedHistory?.id === id) {
      selectedHistory = undefined;
      if (view?.payload.id === id) invalidate();
    }
    await refreshHistory();
  } catch (error) {
    historyError = error.message;
    renderHistory();
  }
}

$("repeat-purge").addEventListener("click", () => {
  if (busy || selectedHistory?.operation !== "purge") return;
  const { entities, keep_days } = selectedHistory.scope;
  if (!entities || !Number.isInteger(keep_days)) return;
  $("entities").value = entities;
  $("operation").value = "purge";
  $("keep-days").value = keep_days;
  updateEntityHistory();
  showOperation();
  submitPreview({ operation: "purge", entities, keep_days }, true);
});

$("entities").addEventListener("input", updateEntityHistory);
$("toggle-history-filter").addEventListener("click", () => {
  showAllHistory = !showAllHistory;
  clearTimeout(historyFilterTimer);
  resetHistoryFilter();
  refreshHistory();
});

$("refresh-history").addEventListener("click", () => refreshHistory());
$("newer-history").addEventListener("click", () => refreshHistory(Math.max(0, historyOffset - 50)));
$("older-history").addEventListener("click", () => refreshHistory(historyOffset + 50));

applyLanguage(savedLanguage());
updateEntityHistory();
if (!enteredEntity) refreshHistory();
refreshActive();
setInterval(refreshActive, 2000);
