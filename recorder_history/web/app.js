"use strict";

void fetch('./api/version').then(async response => {
  if (!response.ok) return
  const {version} = await response.json()
  if (typeof version !== 'string' || !version) return
  for (const field of document.querySelectorAll('[data-app-version]')) field.textContent = version
}).catch(() => {})

const $ = (id) => document.getElementById(id);
const form = $("query");
const config = fetch("./api/config").then((response) => response.json()).catch(() => ({}));
const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
let language;
let num;
let pct;
let compactSize;
const iconPaths = {
  calendarPlus: "M4 7h16v13H4z M4 10h16 M8 4v5 M16 4v5 M9 15h6 M12 12v6",
  calendarCheck: "M4 7h16v13H4z M4 10h16 M8 4v5 M16 4v5 M8 15l3 3 5-5",
  question: "M9 8a3 3 0 1 1 5 2l-1.6 1.4a2 2 0 0 0-.4 1.6 M12 17h.01",
  calendar: "M4 7h16v13H4z M4 10h16 M8 4v5 M16 4v5 M8 14h2 M14 14h2 M8 17h2",
  disk: "M5 6a7 3 0 1 0 14 0A7 3 0 1 0 5 6z M5 6v12a7 3 0 0 0 14 0V6 M5 12a7 3 0 0 0 14 0",
  layers: "M12 4l8 5-8 5-8-5z M4 13l8 5 8-5 M4 17l8 5 8-5",
  list: "M9 6h11 M9 12h11 M9 18h11 M4 6h1 M4 12h1 M4 18h1",
  clock: "M12 7v5l3 2 M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z",
  chart: "M4 4v16h16 M7 14l4-4 3 2 5-6",
  check: "M5 12l4 4L19 6",
  edit: "M4 20l1-5L16 4l4 4L9 19z M14 6l4 4",
  save: "M4 4h13l3 3v13H4z M8 4v6h8V4 M8 20v-6h8v6",
  plus: "M12 5v14 M5 12h14",
  search: "M21 21l-4.4-4.4 M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z",
  refresh: "M20 7v5h-5 M4 17v-5h5 M5.6 8a7 7 0 0 1 11.8-2L20 9 M4 15l2.6 3A7 7 0 0 0 18.4 16",
  filter: "M3 5h18l-7 8v5l-4 2v-7L3 5Z",
  expandList: "M5 4v9a3 3 0 0 0 3 3h11 M15 12l4 4-4 4",
  close: "M6 6l12 12 M18 6 6 18",
  play: "M8 5l12 7-12 7V5Z",
  pause: "M9 5H6v14h3z M18 5h-3v14h3z",
  left: "M15 5l-7 7 7 7",
  right: "M9 5l7 7-7 7",
  open: "M13 5h6v6 M19 5l-8 8 M19 13v5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5",
  trash: "M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13 M10 10v7 M14 10v7",
  target: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z M12 11v2",
  copy: "M8 8h12v12H8z M4 15V4h11",
};

const sizeIconLevels = { size1: 1, size2: 2, size3: 3 };
const inventorySizes = {
  none: "question",
  small: "size1",
  medium: "size2",
  large: "size3",
};

function drawIcon(name) {
  const namespace = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(namespace, "svg");
  svg.classList.add("action-icon");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.8");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  const filled = sizeIconLevels[name];
  if (filled) {
    for (const [index, height] of [6, 11, 16].entries()) {
      const bar = document.createElementNS(namespace, "rect");
      bar.setAttribute("x", 3 + index * 7);
      bar.setAttribute("y", 20 - height);
      bar.setAttribute("width", 4);
      bar.setAttribute("height", height);
      bar.setAttribute("rx", 1);
      bar.setAttribute("fill", index < filled ? "currentColor" : "none");
      svg.append(bar);
    }
  } else {
    const path = document.createElementNS(namespace, "path");
    path.setAttribute("d", iconPaths[name]);
    svg.append(path);
  }
  return svg;
}

function setButtonIcon(button, name) {
  if (button.dataset.renderedIcon === name) return;
  const existing = button.querySelector(".action-icon");
  if (existing) existing.remove();
  button.prepend(drawIcon(name));
  button.dataset.renderedIcon = name;
}

let view;
let currentTab = "easy";
let status;
let busy = false;

function t(key, values = {}) {
  if (key === "databaseError" && /^MariaDB: (2006|2013|2055)$/.test(values.detail)) {
    key = "databaseConnectionLost";
  } else if (key === "databaseError" && values.detail === "MariaDB: 1206") {
    key = "databaseLockLimit";
  }
  const translations = messages[language];
  const template = Object.hasOwn(translations, key) ? translations[key]
    : Object.hasOwn(messages.en, key) ? messages.en[key] : (translations.connectionError ?? messages.en.connectionError);
  return template.replace(/\{(\w+)\}/g, (placeholder, name) => {
    const value = values[name];
    if (value === undefined) return placeholder;
    return typeof value === "number" ? num.format(value) : value;
  });
}

function homeAssistantLanguage() {
  if (window.parent === window) return undefined;
  try {
    const parent = window.parent;
    const host = parent.document.querySelector("home-assistant");
    if (!host) return undefined;
    let locale = host.hass?.locale?.language ?? host.hass?.language;
    if (!locale) {
      const saved = parent.localStorage.getItem("selectedLanguage");
      if (saved) locale = JSON.parse(saved);
    }
    const code = typeof locale === "string" ? locale.toLowerCase().split(/[-_]/)[0] : "";
    return Object.hasOwn(messages, code) ? code : undefined;
  } catch {
    // Ingress proxies can isolate the frame from the Home Assistant frontend.
    return undefined;
  }
}

function applyLanguage(selected) {
  language = selected;
  document.documentElement.lang = language;
  $("language").value = language;
  num = new Intl.NumberFormat(language);
  pct = new Intl.NumberFormat(language, { maximumFractionDigits: 2 });
  compactSize = new Intl.NumberFormat(language, { maximumFractionDigits: 0 });
  for (const element of document.querySelectorAll("[data-i18n]")) {
    element.textContent = t(element.dataset.i18n);
  }
  for (const button of document.querySelectorAll("[data-tooltip]")) labelIcon(button, t(button.dataset.tooltip));
  for (const element of document.querySelectorAll("[data-aria-label]")) {
    element.setAttribute("aria-label", t(element.dataset.ariaLabel));
  }
  for (const field of document.querySelectorAll("[data-placeholder]")) field.placeholder = t(field.dataset.placeholder);
  syncChoiceButtons("inventory-order");
  renderInventory();
  renderSummary();
  renderRepack();
  renderEasyMode();
  renderSchedules();
  $("time-info").textContent = t("timeHint", { timezone });
  renderDatePresets();
  showOperation();
  renderCurrentResult();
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

function confirmAction(message, danger = false) {
  const dialog = $("action-confirm");
  if (dialog.open) return Promise.resolve(false);
  $("action-confirm-message").textContent = message;
  $("action-confirm-submit").classList.toggle("danger", danger);
  dialog.returnValue = "cancel";
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
    // Close requests from Escape keep the cancel button as the default action.
    dialog.showModal();
  });
}

function showError(error) {
  setStatus(error.message, { detail: error.cause });
}

function bytes(value, formatter = pct) {
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit++;
  }
  return `${formatter.format(value)} ${units[unit]}`;
}

function showOperation() {
  syncChoiceButtons("operation");
  const operation = $("operation").value;
  $("delta-settings").hidden = operation !== "simplify";
  $("state-settings").hidden = operation !== "remove";
  $("purge-settings").hidden = operation !== "purge";
  $("sample-settings").hidden = !["simplify", "remove"].includes(operation);
  $("sample-size").required = !$("sample-settings").hidden;
  $("sample-size").disabled = busy || $("sample-settings").hidden;
  $("direct-cleanup").hidden = operation === "report" || !cleanupAllowed;
  $("keep-days").required = operation === "purge";
  $("date-settings").hidden = operation === "purge";
  $("date-presets").hidden = operation === "purge";
  $("time-info").hidden = operation === "purge";
  $("entities").setAttribute("aria-required", String(operation !== "report"));
  $("expand-entities").disabled = busy || !/[*?]/.test($("entities").value);
  $("submit").textContent = operation === "report" ? t("generate") : t("preview");
}

function renderDatePresets() {
  const year = new Date().getFullYear();
  const ranges = [
    ...[year, year - 1, year - 2].map((value) => ({
      label: String(value), start: `${value}-01-01T00:00`, end: `${value + 1}-01-01T00:00`,
    })),
    { label: t("allDates"), start: "", end: "" },
  ];
  $("date-presets").replaceChildren(...ranges.map(({ label, start, end }) => {
    const button = textElement("button", label);
    button.type = "button";
    button.dataset.start = start;
    button.dataset.end = end;
    button.addEventListener("click", () => {
      $("start").value = start;
      $("end").value = end;
      invalidate();
      updateDatePresets();
    });
    return button;
  }));
  updateDatePresets();
}

function updateDatePresets() {
  for (const button of $("date-presets").children) {
    button.disabled = busy;
    button.setAttribute("aria-pressed", String(button.dataset.start === $("start").value
      && button.dataset.end === $("end").value));
  }
}

function dateValue(id) {
  const value = $(id).value;
  return value ? new Date(value).getTime() / 1000 : null;
}

function enteredStates(field) {
  return $(field).value.split("\n").filter((value) => value.length);
}

function savedStates(scope, extra = false) {
  const legacy = extra ? scope.extra_state : scope.state;
  return (extra ? scope.extra_states : scope.states) ?? (legacy ? [legacy] : []);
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
    states: enteredStates("state"),
    extra_states: enteredStates("extra-state"),
    protected_values: $("protected-values").value,
    sample_size: $("sample-size").valueAsNumber,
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

function postJson(url, payload) {
  return fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Recorder-Request": "1" },
    body: JSON.stringify(payload),
  }).then(jsonResponse);
}

async function run(payload, onSubmitted) {
  const { job } = await postJson("./api/jobs", payload);
  onSubmitted?.(job);
  refreshActive();
  return waitForJob(job);
}

async function waitForJob(job) {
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
  setButtonIcon(button, "copy");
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

let entityNames = new Map();
let numericEntities = new Map();
let entitySearchIndex = [];

function foldEntitySearch(value) {
  return value.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replaceAll("ł", "l");
}

function indexEntitySearch(entities) {
  const ids = new Set([...entityNames.keys(), ...entities]);
  entitySearchIndex = [...ids].sort().map((id) => {
    const name = entityNames.get(id) ?? "";
    return { id, name, searchId: foldEntitySearch(id), searchName: foldEntitySearch(name) };
  });
}

function entitySuggestions(query) {
  const needle = foldEntitySearch(query);
  const scored = [];
  for (const item of entitySearchIndex) {
    const { searchId, searchName } = item;
    const rank = searchId === needle || searchName === needle ? 0
      : searchId.startsWith(needle) || searchName.startsWith(needle) ? 1
      : searchId.includes(needle) || searchName.includes(needle) ? 2 : -1;
    if (rank !== -1) scored.push({ ...item, rank });
  }
  return scored.sort((left, right) => left.rank - right.rank).slice(0, 8);
}

function entityInputRange(field, multiple) {
  const value = field.value;
  if (!multiple) return { start: 0, end: value.length, query: value.trim() };

  const cursor = field.selectionStart ?? value.length;
  const before = value.slice(0, cursor);
  const start = Math.max(before.lastIndexOf(","), before.lastIndexOf("\n")) + 1;
  const nextDelimiter = value.slice(cursor).search(/[,\n]/);
  const end = nextDelimiter === -1 ? value.length : cursor + nextDelimiter;
  const token = value.slice(start, end);
  const content = token.trim();
  const first = start + token.length - token.trimStart().length;
  return { start: first, end: first + content.length, query: content };
}

function enableEntitySearch(field, multiple = false) {
  const wrapper = document.createElement("span");
  wrapper.className = "entity-search";
  const list = document.createElement("span");
  list.id = `${field.id}-suggestions`;
  list.className = "entity-search-results";
  list.setAttribute("role", "listbox");
  list.dataset.ariaLabel = "entitySuggestions";
  list.hidden = true;
  field.before(wrapper);
  wrapper.append(field, list);
  field.setAttribute("role", "combobox");
  field.setAttribute("aria-autocomplete", "list");
  field.setAttribute("aria-controls", list.id);
  field.setAttribute("aria-expanded", "false");
  field.setAttribute("autocomplete", "off");

  let matches = [];
  let activeIndex = -1;
  function close() {
    list.hidden = true;
    activeIndex = -1;
    field.setAttribute("aria-expanded", "false");
    field.removeAttribute("aria-activedescendant");
  }
  function highlight(index) {
    activeIndex = index;
    for (const [i, option] of [...list.children].entries()) {
      option.setAttribute("aria-selected", String(i === index));
    }
    const current = list.children[index];
    field.setAttribute("aria-activedescendant", current.id);
    current.scrollIntoView({ block: "nearest" });
  }
  function select(item) {
    const { start, end } = entityInputRange(field, multiple);
    field.setRangeText(item.id, start, end, "end");
    field.blur();
    field.dispatchEvent(new Event("input", { bubbles: true }));
    close();
  }
  function update() {
    const { query } = entityInputRange(field, multiple);
    matches = document.activeElement === field && query.length >= 3 && !/[*?]/.test(query)
      ? entitySuggestions(query) : [];
    close();
    list.replaceChildren();
    for (const [index, item] of matches.entries()) {
      const option = document.createElement("span");
      option.id = `${list.id}-${index}`;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", "false");
      if (item.name && item.name !== item.id) option.append(textElement("strong", item.name));
      option.append(textElement("span", item.id));
      option.addEventListener("pointerdown", (event) => event.preventDefault());
      option.addEventListener("click", () => select(item));
      list.append(option);
    }
    if (matches.length) {
      list.hidden = false;
      field.setAttribute("aria-expanded", "true");
    }
  }
  field.addEventListener("focus", update);
  field.addEventListener("click", update);
  field.addEventListener("input", (event) => { if (!event.isComposing) update(); });
  field.addEventListener("compositionend", update);
  field.addEventListener("blur", close);
  field.addEventListener("keyup", (event) => {
    if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) update();
  });
  field.addEventListener("keydown", (event) => {
    if (event.isComposing || list.hidden) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const next = activeIndex < 0 ? (event.key === "ArrowDown" ? 0 : matches.length - 1)
        : (activeIndex + (event.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length;
      highlight(next);
    } else if (event.key === "Enter" && activeIndex >= 0) {
      event.preventDefault();
      select(matches[activeIndex]);
    } else if (event.key === "Escape") {
      event.preventDefault();
      close();
    }
  });
  return () => { if (document.activeElement === field) update(); };
}

const entitySearchInputs = [
  enableEntitySearch($("entities"), true),
  enableEntitySearch($("schedule-entity")),
  enableEntitySearch($("inventory-search")),
];

function showEntityName(element) {
  const name = entityNames.get(element.dataset.entityName);
  element.textContent = name ?? "";
  element.hidden = !name;
}

function entityName(entity) {
  const element = document.createElement("span");
  element.className = "entity-name";
  element.dataset.entityName = entity;
  showEntityName(element);
  return element;
}

async function loadEntityNames() {
  try {
    const { names, entities = [], numeric = {} } = await jsonResponse(await fetch("./api/entity-names"));
    entityNames = new Map(Object.entries(names));
    numericEntities = new Map(Object.entries(numeric));
    renderInventory();
    indexEntitySearch(entities);
    for (const update of entitySearchInputs) update();
    for (const element of document.querySelectorAll("[data-entity-name]")) showEntityName(element);
    if (isTab("schedules")) renderSchedules();
    renderHistory();
    renderActive();
  } catch {
    // Recorded IDs remain available when Home Assistant cannot supply names.
  }
}

function entityCell(entity) {
  const cell = document.createElement("span");
  cell.className = "entity-reference";
  const identity = textElement("span", entity);
  identity.className = "entity-identity";
  identity.append(copyEntityButton(entity));
  cell.append(entityName(entity), identity);
  return cell;
}

function table(id, labels, rows) {
  const container = $(id);
  const { scrollTop, scrollLeft } = container;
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
    for (const [index, value] of values.entries()) {
      const cell = row.insertCell();
      cell.dataset.label = labels[index];
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
  }
  container.replaceChildren(node);
  container.scrollTop = scrollTop;
  container.scrollLeft = scrollLeft;
}

function metrics(items, id = "metrics") {
  $(id).replaceChildren(...items.map(([label, value]) => {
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

function renderSampleTable(id, sample, operation) {
  table(id, [t("sampleEntity"), t("state"), t("recordedAt"), t("sampleDecision")],
    sample.map((row) => {
      // Older saved previews include only rows selected for deletion.
      const candidate = row.candidate ?? true;
      const label = candidate ? (operation === "simplify" && row.reason !== "state" ? "sampleDuplicate" : "toDelete") : "sampleKeep";
      const decision = textElement("span", t(label));
      decision.className = candidate ? "sample-decision sample-candidate" : "sample-decision";
      return [entityCell(row.entity), row.state,
        row.ts === null ? "—" : new Date(row.ts * 1000).toLocaleString(language), decision];
    }));
}

let chartRows = [];
let chartResult;

function chartPoints(sample) {
  if (new Set(sample.map((row) => row.entity)).size !== 1) return [];
  return sample.map((row, index) => {
    const value = row.state != null && /^[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?$/i.test(row.state)
      ? Number(row.state) : NaN;
    return { value: Number.isFinite(value) ? value : null, index, candidate: row.candidate ?? true };
  });
}

function chartSample(canvas = $("sample-chart"), rows = chartRows, comparison = false) {
  const context = canvas.getContext("2d");
  const theme = getComputedStyle(document.documentElement);
  const numeric = rows.filter((point) => point.value !== null);
  const values = numeric.map((point) => point.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const left = 106, right = canvas.width - 20, top = 20, bottom = canvas.height - 30;
  const x = (row) => left + (right - left) * (row.index / Math.max(1, rows.at(-1).index));
  const scale = Math.max(Math.abs(min), Math.abs(max), Number.MIN_VALUE);
  const spread = max / scale - min / scale;
  const y = (row) => spread ? bottom - (bottom - top) * ((row.value / scale - min / scale) / spread)
    : (bottom + top) / 2;
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.font = "14px system-ui";
  context.strokeStyle = theme.getPropertyValue("--line");
  context.strokeRect(left, top, right - left, bottom - top);
  context.fillStyle = theme.getPropertyValue("--ink");
  const format = new Intl.NumberFormat(language, { notation: "compact", maximumFractionDigits: 4 });
  context.fillText(format.format(max), 6, top + 12);
  if (min !== max) context.fillText(format.format(min), 6, bottom);
  context.fillText(t("sampleOrder"), left, bottom + 22);
  if (comparison) {
    const original = theme.getPropertyValue("--muted");
    const simplified = theme.getPropertyValue("--danger");
    const line = (color, retained) => {
      context.strokeStyle = color;
      context.lineWidth = retained ? 2.8 : 1.4;
      context.beginPath();
      let previous;
      for (const point of rows) {
        if (retained && point.candidate) {
          if (previous) context.lineTo(x(point), y(previous));
          continue;
        }
        if (point.value === null) {
          previous = undefined;
          continue;
        }
        if (previous) {
          if (retained) context.lineTo(x(point), y(previous));
          context.lineTo(x(point), y(point));
        } else context.moveTo(x(point), y(point));
        previous = point;
      }
      context.stroke();
    };
    const dots = (color, candidates, radius) => {
      context.fillStyle = color;
      for (const point of numeric) {
        if (point.candidate !== candidates) continue;
        context.beginPath();
        context.arc(x(point), y(point), radius, 0, Math.PI * 2);
        context.fill();
      }
    };
    line(original, false);
    dots(original, true, 2);
    line(simplified, true);
    dots(simplified, false, 3.2);
    return;
  }
  for (const point of numeric) {
    context.fillStyle = theme.getPropertyValue(point.candidate ? "--danger" : "--accent-ink");
    context.beginPath();
    context.arc(x(point), y(point), 3.5, 0, Math.PI * 2);
    context.fill();
  }
}

$("sample-chart-toggle").addEventListener("click", () => {
  const canvas = $("sample-chart");
  canvas.hidden = !canvas.hidden;
  $("sample-chart-toggle").setAttribute("aria-expanded", String(!canvas.hidden));
  $("sample-chart-legend").hidden = canvas.hidden;
  if (!canvas.hidden) chartSample();
});

function sampleExtras(result, sample, showSuggestions) {
  const unusual = Object.entries(result.unusual_states ?? {});
  $("unusual-states").hidden = !unusual.length;
  $("unusual-states").textContent = unusual.length ? t("unusualStates", {
    states: unusual.map(([state, count]) => `${state} (${num.format(count)})`).join(", "),
  }) : "";
  if (showSuggestions && result.unusual_states) {
    const suggestions = $("unusual-state-options");
    suggestions.hidden = !unusual.length;
    suggestions.replaceChildren(...unusual.map(([state]) => {
      const button = textElement("button", `+ ${state}`);
      button.type = "button";
      button.addEventListener("click", () => {
        const field = $("extra-state");
        field.value = [...new Set([...enteredStates("extra-state"), state])].join("\n");
        field.dispatchEvent(new Event("input", { bubbles: true }));
      });
      return button;
    }));
  }
  chartRows = chartPoints(sample);
  const toggle = $("sample-chart-toggle");
  const canvas = $("sample-chart");
  toggle.hidden = chartRows.filter((point) => point.value !== null).length < 2;
  if (toggle.hidden || chartResult !== result) {
    canvas.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
  }
  chartResult = result;
  canvas.setAttribute("aria-label", t("sampleChartLegend"));
  $("sample-chart-legend").hidden = canvas.hidden;
  if (!canvas.hidden) chartSample();
}

function render({ payload, result, cleanup, archived = false }) {
  const isReport = payload.operation === "report";
  $("result-title").textContent = isReport ? t("historyReport") : t("deletePreview");
  renderDuration("result-duration", archived ? payload.duration : result.duration);
  $("result-note").textContent = isReport
    ? t("reportNote")
    : t(payload.operation === "purge" ? "purgePreviewNote" : "previewNote");
  const sample = result.sample ?? [];
  sampleExtras(result, sample, !archived);
  $("sample").hidden = isReport || !sample.length;
  $("sample-title").hidden = $("sample").hidden;
  if ($("sample").hidden) $("sample").replaceChildren();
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
    if (sample.length) {
      $("sample-title").textContent = t("sampleTitle", { entries: sample.length });
      renderSampleTable("sample", sample, payload.operation);
    }
    $("delete").hidden = !cleanup || !result.candidates;
    $("cleanup-note").textContent = cleanup
      ? t("backupNote")
      : t("cleanupDisabled");
  }
  $("cleanup").hidden = isReport || archived;
  if (archived) $("history-detail").after($("result"));
  else $("analysis-results").append($("result"));
  $("result").hidden = false;
}

function setBusy(value) {
  busy = value;
  for (const field of form.elements) field.disabled = value;
  syncChoiceButtons("operation");
  if (!value) showOperation();
  updateDatePresets();
  $("delete").disabled = value;
  $("direct-cleanup").disabled = value;
  $("repeat-purge").disabled = value;
  $("expand-entities").disabled = value || !/[*?]/.test($("entities").value);
  updateInventoryControls();
  updateRepackControls();
  renderEasyCoverage();
}

function renderCurrentResult() {
  if (isTab("history") && selectedHistory?.result && !selectedHistory.applying
      && selectedHistory.operation !== "inventory") {
    render({ payload: selectedHistory, result: selectedHistory.result, archived: true });
  } else if (isTab("analysis") && view) {
    render(view);
  } else {
    $("result").hidden = true;
  }
}

function invalidate() {
  view = undefined;
  if (isTab("analysis")) $("result").hidden = true;
  setStatus();
}

const tabs = ["easy", "inventory", "summary", "analysis", "schedules", "repack", "history", "settings"];

function isTab(tab) {
  return currentTab === tab || (currentTab === "easy" && easyEmbeddedTab === tab);
}

function activateTab(tab, focus = false) {
  if (tab !== "easy") mountEasyTool(null);
  currentTab = tab;
  for (const name of tabs) {
    const selected = name === tab;
    const button = $(`tab-${name}`);
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
    $(`panel-${name}`).hidden = !selected;
  }
  try {
    sessionStorage.setItem("recorderHistory.tab", tab);
  } catch {
    // Tabs remain usable when session storage is disabled.
  }
  renderCurrentResult();
  if (tab === "repack") checkRepack();
  if (tab === "inventory") loadSchedules();
  if (tab === "easy") refreshEasyDashboard();
  if (tab === "summary") refreshSummary();
  if (tab === "history") refreshHistory();
  if (tab === "schedules") {
    loadSchedules();
    requestScheduleReadings();
  }
  if (focus) $(`tab-${tab}`).focus();
}

for (const [index, name] of tabs.entries()) {
  const button = $(`tab-${name}`);
  button.addEventListener("click", () => activateTab(name));
  button.addEventListener("keydown", (event) => {
    const targets = { ArrowLeft: (index + tabs.length - 1) % tabs.length,
      ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1 };
    if (!Object.hasOwn(targets, event.key)) return;
    event.preventDefault();
    activateTab(tabs[targets[event.key]], true);
  });
}

form.addEventListener("input", () => {
  updateDatePresets();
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
    renderCurrentResult();
    setStatus("ready");
    if (focusResult && isTab("analysis")) $("result-title").focus();
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
    refreshHistory();
    if (currentTab === "easy") loadEasyCandidates();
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

let cleanupAllowed = false;
config.then(({ cleanup, language: configuredLanguage }) => {
  cleanupAllowed = Boolean(cleanup);
  const forced = Object.hasOwn(messages, configuredLanguage) ? configuredLanguage : undefined;
  $("language-picker").hidden = Boolean(forced || detectedLanguage);
  if (forced && forced !== language) applyLanguage(forced);
  showOperation();
  renderSchedules();
  updateRepackControls();
  renderEasyCandidates();
});

$("direct-cleanup").addEventListener("click", async () => {
  if (busy || !form.reportValidity()) return;
  let payload = readForm();
  if (!payload.entities.trim()) {
    setStatus("entitiesRequired");
    return;
  }
  if (!await confirmAction(t("directConfirm"), true)) return;
  invalidate();
  setBusy(true);
  try {
    if (/[*?]/.test(payload.entities)) {
      const { list, count } = await resolveEntities(payload.entities);
      if (payload.operation === "purge" && count !== 1) throw new Error("purgeOneEntity");
      payload = { ...payload, entities: list };
    }
    setStatus("directRunning");
    const result = await run({ ...payload, direct: true });
    if (result.queued) setStatus("purgeQueued");
    else if (result.cleanup_error) setStatus("cleanupPartial", cleanupOutcome(result));
    else setStatus("deleted", { count: result.deleted });
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
    refreshHistory();
    refreshActive();
  }
});

let pendingCleanup;

$("confirm").addEventListener("close", async () => {
  if ($("confirm").returnValue !== "delete" || !view?.result.token || busy) return;
  const { payload, result } = view;
  invalidate();
  setBusy(true);
  setStatus("deleting");
  if (payload.operation !== "purge" && result.candidates > 0) {
    pendingCleanup = { total: result.candidates, deleted: 0 };
    renderActive();
  }
  try {
    const applied = await run({ ...payload, token: result.token }, (job) => {
      if (pendingCleanup) pendingCleanup.job = job;
    });
    if (applied.queued) setStatus("purgeQueued");
    else if (applied.cleanup_error) setStatus("cleanupPartial", cleanupOutcome(applied));
    else setStatus("deleted", { count: applied.deleted });
  } catch (error) {
    showError(error);
  } finally {
    pendingCleanup = undefined;
    setBusy(false);
    renderActive();
    refreshActive();
    refreshHistory();
  }
});

$("language").addEventListener("change", (event) => applyLanguage(event.target.value));

function cleanupOutcome(result) {
  const reason = t(result.cleanup_error, { detail: result.detail });
  return { ...result, reason: result.commit_unknown ? `${reason} ${t("cleanupCommitUnknown")}` : reason };
}

const operationKeys = { report: "sizeReport", simplify: "simplify", remove: "removeState", purge: "purgeEntity", inventory: "inventoryTitle", repack: "repackTitle" };
const statusKeys = { running: "historyRunning", completed: "historyCompleted", failed: "historyFailed",
  queued: "purgeQueuedShort", partial: "historyPartial", cancelled: "jobCancelled", interrupted: "historyInterrupted" };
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
let changingPause = false;

function scheduleDisplayName(name, scope, operation = scope.operation) {
  if (name?.trim()) return name;
  const entity = entityNames.get(scope.entities) || scope.entities;
  const days = scope.keep_days;
  const delta = Number(scope.delta);
  const all = scope.all_history || days === 0;
  const key = operation === "purge"
    ? (all ? "scheduleNamePurgeAll" : "scheduleNamePurgeDays")
    : (all ? "scheduleNameDedupAll" : "scheduleNameDedup");
  return t(key, { entity, days, delta: Number.isFinite(delta) ? num.format(delta) : scope.delta });
}

function previewScheduleName() {
  const name = $("schedule-name");
  const entities = $("schedule-entity").value.trim();
  const operation = $("schedule-operation").value;
  const keep_days = $("schedule-days").valueAsNumber;
  const all_history = operation === "simplify" && $("schedule-all-history").checked;
  const delta = $("schedule-delta").value.trim().replace(",", ".");
  const valid = entities && (all_history || Number.isInteger(keep_days)) && (operation === "purge" || delta);
  name.placeholder = valid ? scheduleDisplayName("", { entities, operation, keep_days, all_history, delta })
    : t("scheduleNameAutomatic");
  const notice = $("schedule-copy-notice");
  notice.hidden = !duplicatingSchedule;
  if (duplicatingSchedule) {
    const source = editingSchedule.scope.entities;
    const entity = entityNames.get(source) || source;
    notice.textContent = t(entities === source ? "scheduleEntityTaken" : "scheduleDuplicateHint", { entity });
  }
}

function operationLabel(entry) {
  if (entry.operation === "repack") return t("repackTitle");
  if (entry.operation === "inventory" && entry.scope?.mode) return t(inventoryModeKeys[entry.scope.mode]);
  const operation = t(operationKeys[entry.operation]);
  const schedule = entry.schedule_name ?? entry.scope?.schedule_name;
  const label = entry.applying ? t("applyOperation", { operation })
    : schedule != null ? t("scheduleTestOperation", { operation }) : operation;
  const details = entry.schedule_scope ?? entry.scope;
  if (schedule == null) return label;
  if (!schedule && details?.entities) return `${label} · ${scheduleDisplayName("", details, entry.operation)}`;
  return `${label} · ${schedule}${details?.all_history ? ` · ${t("allDates")}` : ""}`;
}

function localDate(timestamp) {
  return new Date(timestamp * 1000).toLocaleString(language);
}

let liveSampleKey;

function renderActive() {
  updateInventoryScheduleStatus();
  $("schedule-test-draft").disabled = draftTestRunning || Boolean(active) || scheduleBusy;
  const analysisActive = active && !["inventory", "repack"].includes(active.operation);
  $("active-section").hidden = !activeError && !analysisActive && !pendingCleanup;
  $("active-error").textContent = activeError ? t(activeError) : "";
  $("cancel-job").hidden = !analysisActive;
  renderInventoryProgress();
  updateInventoryControls();
  updateRepackControls();
  renderEasyCoverage();
  for (const [tab, running] of [["analysis", analysisActive], ["inventory", active?.operation === "inventory"],
    ["repack", active?.operation === "repack"]]) {
    $(`tab-${tab}`).classList.toggle("tab-running", Boolean(running));
  }
  const cleanup = pendingCleanup && pendingCleanup.job !== active?.id
    ? pendingCleanup : (active?.cleanup_progress ?? pendingCleanup);
  const scan = active?.analysis_progress;
  const scanLine = $("active-analysis-progress");
  scanLine.hidden = !cleanup && (!analysisActive || !scan);
  const cleanupBar = $("cleanup-progress-bar");
  const batchLine = $("cleanup-batch");
  cleanupBar.hidden = !cleanup;
  batchLine.hidden = !cleanup?.batch || active?.cancelling;
  if (cleanup) {
    scanLine.textContent = t("cleanupProgress", {
      ...cleanup, remaining: cleanup.total - cleanup.deleted,
      percent: pct.format(100 * cleanup.deleted / cleanup.total),
    });
    cleanupBar.max = cleanup.total;
    cleanupBar.value = cleanup.deleted;
    if (!batchLine.hidden) batchLine.textContent = t("cleanupCurrentBatch", { count: cleanup.batch });
  } else if (!scanLine.hidden) {
    scanLine.textContent = t(active.operation === "simplify" ? "duplicateScanProgress" : "stateScanProgress", {
      ...scan, size: bytes(scan.bytes),
      share: pct.format(scan.entries ? 100 * scan.candidates / scan.entries : 0),
    });
  }
  const sample = active?.analysis_sample;
  $("live-sample").hidden = !sample?.length || active.cancelling;
  if ($("live-sample").hidden) {
    liveSampleKey = undefined;
    $("live-sample-table").replaceChildren();
  } else {
    const key = `${active.id}:${sample.length}:${language}`;
    if (key !== liveSampleKey) {
      liveSampleKey = key;
      $("live-sample-title").textContent = t("liveSampleTitle", { entries: sample.length });
      renderSampleTable("live-sample-table", sample, active.operation);
      const points = chartPoints(sample);
      const chart = $("live-sample-chart");
      $("live-sample-figure").hidden = points.filter((point) => point.value !== null).length < 2
        || !points.some((point) => point.value !== null && !point.candidate);
      if (!$("live-sample-figure").hidden) chartSample(chart, points, true);
    }
  }
  if (!active) {
    $("active-description").textContent = pendingCleanup ? t("starting") : "";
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
    const previous = active;
    const status = await jsonResponse(await fetch("./api/active"));
    active = status.active;
    scheduledByEntity = status.scheduled_queue ?? {};
    if (previous?.id !== active?.id) {
      refreshHistory();
      if (isTab("schedules")) loadSchedules();
      if (currentTab === "easy") {
        loadEasyCandidates();
        if (previous?.applying) {
          drawDiskHistory(true);
          checkEasyReclaimable();
        }
      }
    }
    if ((previous?.operation === "inventory" || active?.operation === "inventory")
        && (previous?.id !== active?.id || previous?.progress?.done !== active?.progress?.done)) {
      refreshInventory();
      summaryDirty = true;
    }
    if (isTab("summary") && summaryDirty && !summaryLoading
        && (active?.operation !== "inventory" || Date.now() - summaryLastRefresh >= 5000)) {
      refreshSummary();
    }
  } catch {
    // Poll again after a transient disconnect.
  } finally {
    refreshingActive = false;
    renderActive();
  }
}

async function cancelActive() {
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
}

$("cancel-job").addEventListener("click", cancelActive);
$("inventory-cancel").addEventListener("click", cancelActive);
$("repack-cancel").addEventListener("click", cancelActive);

function changeJob(url, method) {
  return fetch(url, { method, headers: { "X-Recorder-Request": "1" } }).then(jsonResponse);
}

function labelIcon(button, label) {
  button.title = label;
  button.setAttribute("aria-label", label);
}

function iconButton(icon, key, action, danger = false) {
  const button = document.createElement("button");
  setButtonIcon(button, icon);
  button.type = "button";
  button.className = danger ? "icon-button danger" : "icon-button";
  labelIcon(button, t(key));
  button.addEventListener("click", () => action(button));
  return button;
}

function runningBadge() {
  const badge = textElement("span", t("historyRunning"));
  badge.className = "running-badge";
  return badge;
}

function renderHistory() {
  const entity = showAllHistory ? undefined : enteredEntity;
  $("history-title").textContent = entity ? t("entityHistoryTitle", { entity }) : t("historyTitle");
  if (entity) $("history-title").append(copyEntityButton(entity), entityName(entity));
  $("toggle-history-filter").hidden = !enteredEntity;
  $("toggle-history-filter").textContent = t(showAllHistory ? "showEntityHistory" : "showAllHistory");
  $("history-status").textContent = historyError ? t(historyError)
    : !historyLoaded ? t("historyLoading") : history.length ? ""
      : t(entity ? "entityHistoryEmpty" : "historyEmpty");
  $("newer-history").hidden = historyOffset === 0;
  $("older-history").hidden = !historyMore;
  if (!history.length) $("history-table").replaceChildren();
  if (history.length) {
    table("history-table", ["historyStarted", "operation", "historyStatus", "historyDuration", "historyActions"].map((key) => t(key)),
      history.map((entry) => {
        const actions = document.createElement("div");
        actions.className = "history-actions";
        actions.append(iconButton("open", "historyOpen", () => openHistory(entry.id)));
        if (entry.status !== "running") {
          actions.append(iconButton("trash", "historyDelete", (button) => removeHistory(entry.id, button), true));
        }
        const state = document.createElement("div");
        state.append(entry.status === "running" ? runningBadge() : textElement("div", t(statusKeys[entry.status])));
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
  if (scope.current_year) scopeItems.push(t("scheduleCurrentMode"));
  if (entry.operation === "simplify") {
    scopeItems.push(t("historyDelta", { delta: scope.delta ?? "—" }));
    if (scope.previous_delta != null) scopeItems.push(`${t("schedulePreviousDelta")} · ${scope.previous_delta}`);
    if (scope.protected_values) scopeItems.push(`${t("protectedValues")} · ${scope.protected_values}`);
  }
  const removedStates = savedStates(scope, entry.operation === "simplify");
  if (["simplify", "remove"].includes(entry.operation) && removedStates.length) {
    scopeItems.push(t("historyStates", { states: removedStates.join(", ") }));
  }
  if (entry.operation === "purge") {
    scopeItems.splice(1, 1, t(scope.keep_days === 0 ? "purgeAll" : "historyKeepDays", { days: scope.keep_days ?? "—" }));
  }
  if (entry.operation === "repack") {
    const retention = scope.sequence ? t("maintenanceSequence") : scope.table ? t("repackTableScope", { table: scope.table })
      : scope.keep_days === 365000 ? t("repackKeepAll")
      : t("historyKeepDays", { days: scope.keep_days ?? "—" });
    $("history-scope").textContent = scope.override_space_check ? `${retention} · ${t("repackOverride")}` : retention;
  } else {
    $("history-scope").textContent = (entry.operation === "inventory" ? scopeItems.slice(0, 1) : scopeItems).join(" · ");
  }
  $("history-outcome").textContent = entry.error ? t(entry.error, { detail: entry.detail })
    : entry.operation === "inventory" && entry.result ? t("inventoryFinished", entry.result)
      : entry.result?.optimized_tables ? t(maintenanceResult(entry.result).key, maintenanceResult(entry.result).values)
      : entry.result?.optimized_table ? t("repackTableDone", { table: entry.result.optimized_table })
      : entry.result?.queued ? t(entry.result.repack ? "repackQueued" : "purgeQueued")
      : entry.result?.cleanup_error ? t("cleanupPartial", cleanupOutcome(entry.result))
      : entry.applying && entry.result ? t("deleted", { count: entry.result.deleted })
      : t(statusKeys[entry.status]);
}

function resetHistoryFilter() {
  historyRequest++;
  history = [];
  historyOffset = 0;
  $("history-table").scrollTop = 0;
  historyMore = false;
  historyLoaded = false;
  historyError = undefined;
  selectedHistory = undefined;
  renderCurrentResult();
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
    if (offset !== historyOffset) $("history-table").scrollTop = 0;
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
  const revision = historyClearRevision;
  const entity = enteredEntity;
  const all = showAllHistory;
  try {
    const entry = await jsonResponse(await fetch(`./api/history/${encodeURIComponent(id)}`));
    if (revision !== historyClearRevision || entity !== enteredEntity || all !== showAllHistory) return;
    selectedHistory = entry;
    historyError = undefined;
    renderCurrentResult();
    renderHistory();
    $("history-detail-title").focus();
  } catch (error) {
    if (revision !== historyClearRevision) return;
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
      renderCurrentResult();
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
  activateTab("analysis");
  submitPreview({ operation: "purge", entities, keep_days }, true);
});

$("entities").addEventListener("input", updateEntityHistory);
$("toggle-history-filter").addEventListener("click", () => {
  showAllHistory = !showAllHistory;
  clearTimeout(historyFilterTimer);
  resetHistoryFilter();
  refreshHistory();
});

let historyClearRevision = 0;
$("clear-history").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  if (!await confirmAction(t("clearHistoryConfirm"), true)) return;
  button.disabled = true;
  try {
    await postJson("./api/history/clear", { confirmed: true });
    historyClearRevision++;
    resetHistoryFilter();
    await refreshHistory(0);
  } catch (error) {
    historyError = error.message;
    renderHistory();
  } finally {
    button.disabled = false;
  }
});

$("refresh-history").addEventListener("click", () => refreshHistory());
$("newer-history").addEventListener("click", () => refreshHistory(Math.max(0, historyOffset - 50)));
$("older-history").addEventListener("click", () => refreshHistory(historyOffset + 50));

const inventoryModeKeys = { all: "inventoryScanAll", discover: "inventoryDiscover",
  missing: "inventoryScanMissing", single: "inventoryScanOne", filtered: "inventoryScanFiltered" };
const inventoryPageSize = 30;
let inventory;
let inventoryOffset = 0;
let inventoryRequest = 0;
let inventoryError;
let inventoryLoadError;
let inventorySummary;
let inventorySearchTimer;
const refreshingEntities = new Set();
const updatingMarkedEntities = new Set();

function updateInventoryControls() {
  const disabled = busy || Boolean(active) || refreshingEntities.size > 0;
  for (const id of ["discover-entities", "scan-missing", "scan-filtered", "scan-all"]) $(id).disabled = disabled;
  for (const button of $("inventory-table").querySelectorAll("[data-scan-entity]")) {
    const { scanEntity, unmeasured } = button.dataset;
    button.disabled = refreshingEntities.has(scanEntity)
      || (active ? !active.accepts_entities || active.progress?.entity === scanEntity : busy);
    labelIcon(button, t(active?.accepts_entities ? "inventoryPrioritize"
      : unmeasured ? "inventoryFetchOne" : "inventoryScanOne"));
  }
}

function renderInventoryProgress() {
  const job = active?.operation === "inventory" ? active : undefined;
  $("inventory-progress").hidden = !job;
  if (!job) return;
  const { progress, measurement } = job;
  const pause = $("inventory-pause");
  const resume = job.pause_state === "paused" || job.pause_state === "requested";
  const progressText = progress ? t("inventoryProgress", { ...progress, entity: progress.entity ?? "—" }) : t(job.stage);
  const state = job.cancelling ? "jobCancelling"
    : job.pause_state === "paused" ? "inventoryPaused"
      : job.pause_state === "requested" ? "inventoryPauseRequested" : undefined;
  $("inventory-progress-label").textContent = state ? `${t(state)} · ${progressText}` : progressText;
  const detail = $("inventory-measurement");
  detail.hidden = !measurement || !progress?.entity || job.cancelling;
  if (!detail.hidden) {
    const values = {
      ...measurement, size: bytes(measurement.stored_bytes),
      seconds: Math.max(0, Math.floor(Date.now() / 1000 - measurement.started)),
    };
    const parts = [t("inventoryMeasurementTotals", values), t(measurement.stage, values)];
    if (measurement.attempt > 1) parts.push(t("inventoryMeasurementAttempt", values));
    detail.textContent = parts.join(" · ");
  }
  const next = $("inventory-next-entity");
  next.hidden = !job.next_entity || job.cancelling;
  next.textContent = job.next_entity ? t("inventoryNextEntity", { entity: job.next_entity }) : "";
  pause.hidden = !job.pausable;
  pause.disabled = changingPause || cancelling;
  setButtonIcon(pause, resume ? "play" : "pause");
  labelIcon(pause, t(resume ? "resumeInventory" : "pauseInventory"));
  $("inventory-cancel").disabled = !job.cancellable || cancelling;
  const bar = $("inventory-progress-bar");
  if (progress) {
    bar.max = progress.total;
    bar.value = progress.done;
  } else bar.removeAttribute("value");
}

function inventoryPalette(id, vertical = false) {
  const panel = $(id);
  let anchor;

  function close(restoreFocus = false) {
    if (panel.matches(":popover-open")) panel.hidePopover();
    if (restoreFocus) anchor?.focus({ preventScroll: true });
  }

  panel.addEventListener("toggle", () => {
    if (!panel.matches(":popover-open")) {
      anchor?.setAttribute("aria-expanded", "false");
      anchor = undefined;
    }
  });
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
      return;
    }
    const buttons = [...panel.children];
    const index = buttons.indexOf(document.activeElement);
    const previous = vertical ? "ArrowUp" : "ArrowLeft";
    const following = vertical ? "ArrowDown" : "ArrowRight";
    const next = { [previous]: (index + buttons.length - 1) % buttons.length,
      [following]: (index + 1) % buttons.length, Home: 0, End: buttons.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    buttons[next].focus({ preventScroll: true });
  });
  for (const event of ["resize", "scroll"]) window.addEventListener(event, () => close(), true);

  return {
    close,
    closeWithin(container) {
      if (anchor && container.contains(anchor)) close();
    },
    toggle(button, label, choices) {
      if (panel.matches(":popover-open") && anchor === button) {
        close(true);
        return;
      }
      anchor?.setAttribute("aria-expanded", "false");
      anchor = button;
      panel.setAttribute("aria-label", t(label));
      panel.replaceChildren(...choices);
      if (!panel.matches(":popover-open")) panel.showPopover();
      const rect = button.getBoundingClientRect();
      const width = panel.offsetWidth, height = panel.offsetHeight;
      const below = rect.bottom + 6;
      panel.style.left = `${Math.max(8, Math.min(innerWidth - width - 8, rect.right - width))}px`;
      panel.style.top = `${below + height <= innerHeight - 8 ? below : Math.max(8, rect.top - height - 6)}px`;
      button.setAttribute("aria-expanded", "true");
      (panel.querySelector('[aria-pressed="true"]') ?? panel.firstElementChild).focus({ preventScroll: true });
    },
    bind(button) {
      button.setAttribute("aria-controls", panel.id);
      button.setAttribute("aria-expanded", "false");
    },
  };
}

const sizePalette = inventoryPalette("inventory-size-palette");
const runPalette = inventoryPalette("inventory-run-palette", true);

function inventorySizeLabel(mark) {
  return mark === "none" ? "inventorySizeUnknown" : `${mark}SizeBadge`;
}

function inventorySizePicker(row) {
  const button = iconButton(inventorySizes[row.mark], "inventorySizeLabel", (anchor) => {
    sizePalette.toggle(anchor, "inventorySizeLabel", Object.entries(inventorySizes).map(([mark, icon]) => {
      const choice = iconButton(icon, inventorySizeLabel(mark), () => {
        sizePalette.close(true);
        if (mark !== row.mark) setSizeMark(row.entity, mark, anchor);
      });
      choice.dataset.sizeMark = mark;
      choice.setAttribute("aria-pressed", String(row.mark === mark));
      return choice;
    }));
  });
  button.classList.add("inventory-size-picker");
  button.dataset.sizeMark = row.mark;
  labelIcon(button, `${t("inventorySizeLabel")} · ${t(inventorySizeLabel(row.mark))}`);
  sizePalette.bind(button);
  button.disabled = updatingMarkedEntities.has(row.entity);
  return button;
}

function scheduleUsesAllHistory(scope) {
  return scope.operation === "simplify" && (scope.all_history || scope.keep_days === 0);
}

function scheduleRunModes(schedule) {
  const scope = schedule.scope;
  const simplify = scope.operation === "simplify";
  const allHistory = scheduleUsesAllHistory(scope);
  const states = savedStates(scope, true);
  const extra = states.length ? ` ${t("scheduleAllStates", { states: states.join(", ") })}` : "";
  const values = { entity: scope.entities };
  const entireHistory = { key: "scheduleRunAll", icon: "chart", confirm: t("scheduleAllConfirm", values) + extra };
  const configured = { key: "scheduleRun", icon: "play", confirm: !simplify && scope.keep_days === 0
    ? t("schedulePurgeAllConfirm", values) : t("directConfirm") };
  const modes = [{ ...(allHistory ? entireHistory : configured), action: "run" }];
  if (simplify) {
    modes.push({ key: "scheduleRunCurrent", icon: "calendar", action: "run_current",
      confirm: t("scheduleRunCurrentConfirm", values) });
    if (!allHistory) modes.push({ ...entireHistory, action: "run_all" });
  }
  return modes;
}

async function runScheduleMode(schedule, mode) {
  if (scheduleBusy || !await confirmAction(mode.confirm, true) || scheduleBusy) return false;
  await scheduleAction({ action: mode.action, id: schedule.id });
  return true;
}

function scheduleCalendar(linked, action) {
  const button = iconButton(linked.length ? "calendarCheck" : "calendarPlus",
    linked.length ? "inventoryEditSchedule" : "inventoryCreateSchedule", action);
  button.classList.add(linked.length ? "inventory-has-schedule" : "inventory-no-schedule");
  return button;
}

function scheduleRunButton(schedule, feedbackId) {
  const modes = scheduleRunModes(schedule);
  const run = async (mode) => {
    const feedback = feedbackId ? $(feedbackId) : null;
    if (!await runScheduleMode(schedule, mode)) return;
    if (feedback) {
      feedback.hidden = !scheduleStatus;
      if (scheduleStatus) feedback.textContent = t(scheduleStatus.key, scheduleStatus.values);
    }
  };
  const button = iconButton("play", "scheduleRun", (anchor) => {
    if (modes.length === 1) return run(modes[0]);
    runPalette.toggle(anchor, "scheduleRun", modes.map((mode) => {
      const label = mode.key === "scheduleRun" ? "scheduleRunConfigured" : mode.key;
      const choice = iconButton(mode.icon, label, () => {
        runPalette.close(true);
        run(mode);
      });
      choice.append(textElement("span", t(label)));
      return choice;
    }));
  });
  button.dataset.scheduleRun = "";
  button.disabled = !cleanupAllowed || scheduleBusy;
  if (modes.length > 1) runPalette.bind(button);
  return button;
}

let extremaAnchor;
let extremaRequest = 0;

function closeExtrema() {
  if (!extremaAnchor) return;
  extremaRequest++;
  extremaAnchor.removeAttribute("aria-describedby");
  extremaAnchor = undefined;
  $("inventory-extrema-tooltip").hidden = true;
}

function positionExtrema() {
  const tooltip = $("inventory-extrema-tooltip");
  const bounds = extremaAnchor.getBoundingClientRect();
  const width = tooltip.offsetWidth, height = tooltip.offsetHeight;
  const left = Math.min(innerWidth - width - 8, Math.max(8, bounds.left));
  const below = bounds.bottom + 6;
  tooltip.style.left = `${Math.max(8, left)}px`;
  tooltip.style.top = `${below + height + 8 <= innerHeight ? below : Math.max(8, bounds.top - height - 6)}px`;
}

function todayEntityRange(entity) {
  const today = new Date();
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const end = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  return new URLSearchParams({ entity, start: start.getTime() / 1000, end: end.getTime() / 1000 });
}

async function toggleExtrema(entity, button) {
  if (extremaAnchor === button) {
    closeExtrema();
    return;
  }
  closeExtrema();
  const request = ++extremaRequest;
  extremaAnchor = button;
  const tooltip = $("inventory-extrema-tooltip");
  button.setAttribute("aria-describedby", tooltip.id);
  tooltip.textContent = t("inventoryExtremaLoading");
  tooltip.hidden = false;
  positionExtrema();
  const params = todayEntityRange(entity);
  try {
    const result = await jsonResponse(await fetch(`./api/inventory/extrema?${params}`));
    if (request !== extremaRequest) return;
    tooltip.textContent = result.min == null ? t("inventoryExtremaEmpty") : t("inventoryExtremaResult", result);
  } catch (error) {
    if (request !== extremaRequest) return;
    tooltip.textContent = t(error.message, { detail: error.cause });
  }
  positionExtrema();
}

document.addEventListener("click", (event) => {
  if (extremaAnchor && !extremaAnchor.contains(event.target)
      && !$("inventory-extrema-tooltip").contains(event.target)) closeExtrema();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeExtrema();
});
window.addEventListener("resize", closeExtrema);
window.addEventListener("scroll", closeExtrema, true);

function updateInventoryScheduleStatus() {
  const runningEntity = active?.schedule_id && active.applying ? active.schedule_scope?.entities : undefined;
  for (const status of $("inventory-table").querySelectorAll("[data-schedule-status-entity]")) {
    const entity = status.dataset.scheduleStatusEntity;
    const queued = Object.hasOwn(scheduledByEntity, entity) ? scheduledByEntity[entity] : 0;
    const running = entity === runningEntity;
    const cleanup = running ? active.cleanup_progress : undefined;
    const stage = running ? active.cancelling ? "jobCancelling" : active.stage : "";
    const key = JSON.stringify([queued, stage, cleanup?.deleted, cleanup?.total, language]);
    if (status.dataset.renderedStatus === key) continue;
    status.dataset.renderedStatus = key;
    status.hidden = !queued && !running;
    status.replaceChildren();
    const badges = document.createElement("span");
    badges.className = "inventory-schedule-badges";
    if (running) badges.append(runningBadge());
    if (queued) badges.append(queueBadge(t("scheduleQueuedCount", { count: queued })));
    status.append(badges);
    if (cleanup?.total > 0) {
      const remaining = Math.max(0, cleanup.total - cleanup.deleted);
      const label = t("scheduleRemaining", { count: num.format(remaining) });
      const bar = document.createElement("progress");
      bar.max = cleanup.total;
      bar.value = cleanup.deleted;
      bar.setAttribute("aria-label", label);
      status.append(bar, textElement("small", label));
    } else if (running && stage) {
      status.append(textElement("small", t(stage)));
    }
  }
}

function renderInventory() {
  sizePalette.close();
  runPalette.close();
  renderInventorySizeFilters();
  closeExtrema();
  $("inventory-status").textContent = inventoryError ? t(inventoryError.key, inventoryError.values)
    : inventoryLoadError ? t(inventoryLoadError.key, inventoryLoadError.values)
      : inventorySummary ? t("inventoryFinished", inventorySummary)
      : !inventory ? t("historyLoading")
        : inventory.total ? t("inventoryTotals", inventory) : t("inventoryEmpty");
  $("inventory-previous").hidden = inventoryOffset === 0;
  $("inventory-next").hidden = !inventory?.more;
  if (!inventory?.entities.length) $("inventory-table").replaceChildren();
  if (inventory?.entities.length) {
    table("inventory-table", ["entity", "entries", "logicalSize", "sharedSize", "inventoryMeasured", "historyActions"]
      .map((key) => t(key)), inventory.entities.map((row) => {
      const actions = document.createElement("div");
      actions.className = "history-actions";
      const scan = iconButton("refresh", "inventoryScanOne", () => refreshInventoryEntity(row.entity));
      scan.dataset.scanEntity = row.entity;
      if (row.measured == null) scan.dataset.unmeasured = "true";
      const entity = entityCell(row.entity);
      const numeric = numericEntities.get(row.entity) ?? /^(sensor|number|input_number|counter)\./.test(row.entity);
      if (numeric) {
        const extrema = iconButton("chart", "inventoryExtrema", (button) => toggleExtrema(row.entity, button));
        extrema.classList.add("inventory-extrema-button");
        entity.append(extrema);
      }
      const scheduleStatus = document.createElement("div");
      scheduleStatus.className = "inventory-schedule-status";
      scheduleStatus.dataset.scheduleStatusEntity = row.entity;
      scheduleStatus.hidden = true;
      entity.append(scheduleStatus);
      const linked = schedules.filter((item) => item.scope.entities === row.entity);
      for (const item of linked) {
        const caption = textElement("small", scheduleDisplayName(item.name, item.scope));
        caption.className = "inventory-linked-schedule";
        entity.append(caption);
      }
      const calendar = scheduleCalendar(linked, () => openInventorySchedule(row.entity, linked));
      actions.append(calendar, scan);
      if (linked.length === 1 && cleanupAllowed) actions.append(scheduleRunButton(linked[0], "inventory-schedule-feedback"));
      actions.append(inventorySizePicker(row));
      return [entity, row.entries == null ? "—" : compactEntryLabel(row.entries),
        compactInventorySize(row.logical_bytes), compactInventorySize(row.stored_bytes),
        row.measured == null ? t("inventoryPending") : localDate(row.measured), actions];
    }));
  } else if (inventory?.total && !inventoryError && !inventoryLoadError && !inventorySummary) {
    $("inventory-status").textContent = t("inventoryNoResults");
  }
  updateInventoryScheduleStatus();
  renderInventoryProgress();
  updateInventoryControls();
}

function inventoryFilters() {
  return { search: $("inventory-search").value.trim(), order: $("inventory-order").value || "size",
    size: [...$("inventory-size-filter").querySelectorAll('[aria-pressed="true"]')]
      .map((button) => button.dataset.sizeMark).join(",") || "empty", pending: $("only-missing").checked };
}

async function refreshInventory(offset = inventoryOffset) {
  const request = ++inventoryRequest;
  const filters = inventoryFilters();
  const params = new URLSearchParams({ ...filters, offset, pending: filters.pending ? "1" : "0" });
  try {
    const page = await jsonResponse(await fetch(`./api/inventory?${params}`));
    if (request !== inventoryRequest) return;
    if (!page.entities.length && offset) return refreshInventory(Math.max(0, offset - inventoryPageSize));
    inventory = page;
    if (offset !== inventoryOffset) $("inventory-table").scrollTop = 0;
    inventoryOffset = offset;
    inventoryLoadError = undefined;
  } catch (error) {
    if (request !== inventoryRequest) return;
    inventoryLoadError = { key: error.message, values: { detail: error.cause } };
  }
  renderInventory();
}

async function scanInventory(mode) {
  if (busy || active) return;
  inventoryError = undefined;
  inventorySummary = undefined;
  setBusy(true);
  try {
    const payload = { operation: "inventory", mode };
    if (mode === "filtered") payload.filters = inventoryFilters();
    inventorySummary = await run(payload);
    if (mode === "discover" && inventorySummary.discovered) {
      $("only-missing").checked = true;
      $("inventory-search").value = "";
      inventoryOffset = 0;
    } else if ((mode === "all" || mode === "missing") && inventorySummary.scanned) {
      $("only-missing").checked = false;
      inventoryOffset = 0;
    }
  } catch (error) {
    inventoryError = { key: error.message, values: { detail: error.cause } };
  } finally {
    setBusy(false);
    refreshInventory();
    refreshActive();
    refreshHistory();
    if (currentTab === "easy") loadEasyCandidates();
  }
}

async function setSizeMark(entity, mark, anchor) {
  if (updatingMarkedEntities.has(entity)) return;
  updatingMarkedEntities.add(entity);
  inventoryError = undefined;
  inventorySummary = undefined;
  try {
    anchor.disabled = true;
    await postJson("./api/inventory/mark", { entity, mark });
  } catch (error) {
    inventoryError = { key: error.message };
  } finally {
    updatingMarkedEntities.delete(entity);
    await refreshInventory();
  }
}

async function refreshInventoryEntity(entity) {
  if (refreshingEntities.has(entity) || (active ? !active.accepts_entities : busy)) return;
  refreshingEntities.add(entity);
  inventoryError = undefined;
  inventorySummary = undefined;
  updateInventoryControls();
  try {
    const response = await postJson("./api/inventory/refresh", { entity });
    active = response.active;
    renderActive();
    if (!response.queued) inventorySummary = await waitForJob(response.job);
  } catch (error) {
    inventoryError = { key: error.message, values: { detail: error.cause } };
  } finally {
    refreshingEntities.delete(entity);
    if (!active?.accepts_entities || inventorySummary) refreshInventory();
    renderInventory();
    refreshActive();
    refreshHistory();
  }
}

function openInventorySchedule(entity, linked) {
  if (linked.length > 1) {
    if (currentTab === "easy") mountEasyTool("schedules");
    else activateTab("schedules");
    $("schedule-search").value = entity;
    renderScheduleList();
    $("schedule-search").focus();
    return;
  }
  editSchedule(linked[0], false, entity);
}

function useInventoryEntity(entity) {
  if (busy) return;
  $("entities").value = entity;
  invalidate();
  showOperation();
  updateEntityHistory();
  if (currentTab === "easy") mountEasyTool("analysis");
  else activateTab("analysis");
  $("entities").focus();
}

function inventoryFilterChanged() {
  inventoryRequest++;
  inventoryOffset = 0;
  $("inventory-table").scrollTop = 0;
  inventorySummary = undefined;
  inventoryError = undefined;
  clearTimeout(inventorySearchTimer);
  inventorySearchTimer = setTimeout(() => refreshInventory(0), 180);
}

$("inventory-pause").addEventListener("click", async () => {
  if (!active?.pausable || changingPause || cancelling) return;
  const { id, pause_state: state } = active;
  const action = state === "running" ? "pause" : "resume";
  changingPause = true;
  renderInventoryProgress();
  try {
    const updated = await changeJob(`./api/jobs/${encodeURIComponent(id)}/${action}`, "POST");
    if (active?.id === id) active = updated;
  } catch (error) {
    inventoryError = { key: error.message };
  } finally {
    changingPause = false;
    renderInventory();
  }
});
$("discover-entities").addEventListener("click", () => scanInventory("discover"));
$("scan-missing").addEventListener("click", () => scanInventory("missing"));
$("scan-filtered").addEventListener("click", () => scanInventory("filtered"));
$("scan-all").addEventListener("click", () => scanInventory("all"));
$("inventory-search").addEventListener("input", inventoryFilterChanged);
$("inventory-order").addEventListener("change", inventoryFilterChanged);
function renderInventorySizeFilters() {
  const group = $("inventory-size-filter");
  for (const [mark, icon] of Object.entries(inventorySizes)) {
    const key = inventorySizeLabel(mark);
    const existing = group.querySelector(`[data-size-mark="${mark}"]`);
    if (existing) {
      labelIcon(existing, t(key));
      continue;
    }
    const button = iconButton(icon, key, (control) => {
      control.setAttribute("aria-pressed", String(control.getAttribute("aria-pressed") !== "true"));
      inventoryFilterChanged();
    });
    button.dataset.sizeMark = mark;
    button.setAttribute("aria-pressed", String(mark !== "small"));
    group.append(button);
  }
}
$("only-missing").addEventListener("change", inventoryFilterChanged);
$("inventory-previous").addEventListener("click", () => refreshInventory(Math.max(0, inventoryOffset - inventoryPageSize)));
$("inventory-next").addEventListener("click", () => refreshInventory(inventoryOffset + inventoryPageSize));

let summaryResult;
let databaseFootprint;
let summaryFeedback;
let summaryLoading = false;
let summaryLastRefresh = 0;
let summaryDirty = false;
let summaryRequest = 0;
let summaryNeedsInventory = false;

function updateSummaryControls() {
  $("summary-refresh").disabled = summaryLoading;
  $("summary-inventory").hidden = !summaryNeedsInventory;
  $("summary-status").textContent = summaryLoading ? t("summaryLoading")
    : summaryFeedback ? t(summaryFeedback.key, summaryFeedback.values) : "";
}

function renderSummary() {
  syncChoiceButtons("summary-measure");
  updateSummaryControls();
  $("summary-database").hidden = !databaseFootprint;
  if (databaseFootprint) {
    const { backend, database_bytes: size } = databaseFootprint;
    $("summary-database-label").textContent = t(backend === "SQLite" ? "summaryDatabaseFiles" : "summaryDatabaseTables");
    $("summary-database-bytes").textContent = size == null ? t("summaryDatabaseUnavailable") : bytes(size);
  }
  $("summary-result").hidden = !summaryResult;
  if (!summaryResult) return;
  const result = summaryResult;
  $("summary-measured").hidden = result.oldest == null;
  if (result.oldest != null) {
    $("summary-measured").textContent = t("summaryMeasuredRange", {
      oldest: localDate(result.oldest), newest: localDate(result.newest),
    });
  }
  metrics([[t("summaryEntities"), num.format(result.entities.length)], [t("entries"), num.format(result.entries)],
    [t("logicalSize"), bytes(result.logical_bytes)], [t("sharedSize"), bytes(result.stored_bytes)]],
  "summary-metrics");

  const field = $("summary-measure").value;
  const sorted = field === "logical_bytes" ? result.entities
    : [...result.entities].sort((a, b) => b[field] - a[field] || a.entity.localeCompare(b.entity));
  if (sorted.length) {
    table("summary-table", [t("entity"), t("entries"), t("logicalSize"), t("sharedSize"), t("inventoryMeasured")],
      sorted.map((row) => [entityCell(row.entity), num.format(row.entries),
        bytes(row.logical_bytes), bytes(row.stored_bytes), localDate(row.measured)]));
  } else $("summary-table").replaceChildren();

  $("summary-chart-section").hidden = !result.total || Boolean(result.pending);
  $("summary-missing").hidden = !result.pending;
  const missingList = $("summary-missing-list");
  if (result.pending) {
    const scroller = missingList.parentElement;
    const scrollTop = scroller.scrollTop;
    const items = document.createDocumentFragment();
    for (const entity of result.missing) {
      const item = document.createElement("li");
      item.append(entityCell(entity));
      items.append(item);
    }
    missingList.replaceChildren(items);
    scroller.scrollTop = scrollTop;
    return;
  }
  missingList.replaceChildren();
  const slices = summarySlices(result.entities, field);
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  const chart = $("summary-chart");
  const legend = $("summary-legend");
  chart.replaceChildren();
  legend.replaceChildren();
  chart.hidden = !slices.length;
  $("summary-empty").hidden = Boolean(slices.length);
  let angle = -Math.PI / 2;
  const ns = "http://www.w3.org/2000/svg";
  for (const [index, slice] of slices.entries()) {
    const fraction = slice.value / total;
    const end = angle + fraction * 2 * Math.PI;
    const color = slice.entity === null ? "#879797" : `hsl(${(index * 137.508) % 360} 65% 48%)`;
    const fullCircle = fraction >= 1 - 1e-12;
    const shape = document.createElementNS(ns, fullCircle ? "circle" : "path");
    if (fullCircle) {
      shape.setAttribute("cx", "100");
      shape.setAttribute("cy", "100");
      shape.setAttribute("r", "95");
    } else {
      const point = (a) => `${100 + 95 * Math.cos(a)} ${100 + 95 * Math.sin(a)}`;
      shape.setAttribute("d", `M 100 100 L ${point(angle)} A 95 95 0 ${fraction > 0.5 ? 1 : 0} 1 ${point(end)} Z`);
    }
    shape.setAttribute("fill", color);
    chart.append(shape);
    const item = document.createElement("li");
    const swatch = document.createElementNS(ns, "svg");
    swatch.setAttribute("viewBox", "0 0 12 12");
    swatch.setAttribute("aria-hidden", "true");
    const marker = document.createElementNS(ns, "rect");
    marker.setAttribute("width", "12");
    marker.setAttribute("height", "12");
    marker.setAttribute("fill", color);
    swatch.append(marker);
    item.append(swatch, textElement("span",
      `${slice.entity ?? t("summaryOther")} — ${bytes(slice.value)} (${pct.format(fraction * 100)}%)`));
    legend.append(item);
    angle = end;
  }

}

$("summary-measure").addEventListener("change", renderSummary);
$("summary-refresh").addEventListener("click", refreshSummary);
$("summary-inventory").addEventListener("click", () => activateTab("inventory", true));

async function refreshSummary() {
  const request = ++summaryRequest;
  summaryLastRefresh = Date.now();
  summaryDirty = false;
  summaryLoading = true;
  summaryFeedback = undefined;
  renderSummary();
  try {
    const result = await jsonResponse(await fetch("./api/inventory/summary"));
    if (request !== summaryRequest) return;
    databaseFootprint = result;
    summaryResult = result;
    summaryNeedsInventory = !result.total || Boolean(result.pending);
    if (summaryNeedsInventory) {
      summaryFeedback = result.total
        ? { key: "summaryIncomplete", values: { pending: result.pending, total: result.total } }
        : { key: "summaryNoInventory" };
    }
  } catch (error) {
    if (request !== summaryRequest) return;
    summaryFeedback = { key: error.message, values: { detail: error.cause } };
  } finally {
    if (request === summaryRequest) {
      summaryLoading = false;
      renderSummary();
    }
  }
}

let repackCheck;
let repackChecking = false;
let repackRequest = 0;
let repackFeedback;
let repackTables = [];

function updateRepackControls() {
  const allowOverride = cleanupAllowed && Boolean(repackCheck) && !repackCheck.ready
    && repackCheck.reason !== "cleanupForbidden";
  $("repack-override-field").hidden = !allowOverride;
  $("repack-override").disabled = !allowOverride || busy || repackChecking;
  $("start-repack").disabled = !cleanupAllowed || busy || Boolean(active) || repackChecking
    || !(repackCheck?.ready || (allowOverride && $("repack-override").checked)) || !$("repack-confirmed").checked;
  $("check-repack").disabled = repackChecking;
  $("repack-target").disabled = busy || Boolean(active) || repackChecking;
  $("repack-sequence").hidden = !repackTables.length;
  $("repack-sequence").disabled = !cleanupAllowed || busy || Boolean(active) || repackChecking
    || !$("repack-confirmed").checked;
  const job = active?.operation === "repack" ? active : undefined;
  $("repack-active").hidden = !job;
  if (job) {
    const phase = t(job.cancelling ? "jobCancelling" : job.stage);
    const progress = job.maintenance_progress;
    $("repack-phase").textContent = progress ? `${phase} · ${t("maintenanceProgress", progress)}` : phase;
    $("repack-cancel").disabled = !job.cancellable || cancelling;
  }
}

function renderRepack() {
  const check = repackCheck;
  $("repack-disk-history").hidden = !check?.allocated;
  const target = $("repack-target");
  const selected = target.value;
  target.replaceChildren(new Option(t("repackWholeDatabase"), ""), ...repackTables.map((name) => new Option(name, name)));
  target.value = selected;
  const tableSelected = Boolean(target.value);
  $("repack-target-field").hidden = !repackTables.length;
  $("repack-retention").hidden = tableSelected;
  $("repack-days").disabled = tableSelected;
  $("repack-space-hint").textContent = t(tableSelected ? "repackTableSpaceHint" : "repackSpaceHint");
  $("repack-acknowledge").textContent = t(tableSelected ? "repackTableAcknowledge" : "repackAcknowledge");
  $("start-repack").textContent = t(tableSelected ? "repackOptimizeTable" : "repackStart");
  $("repack-check-status").textContent = repackChecking ? t("repackChecking")
    : check?.reason ? t(check.reason, { detail: check.detail }) : check?.ready ? t("repackReady") : "";
  $("repack-status").textContent = repackFeedback ? t(repackFeedback.key, repackFeedback.values) : "";
  $("repack-space").hidden = check?.allocated == null;
  if (check?.allocated != null) {
    const values = [[t(tableSelected ? "repackTableSize" : "repackDatabaseSize"), bytes(check.allocated)], [t("repackRequired"), bytes(check.required)]];
    for (const volume of check.volumes) {
      const label = volume.sensor ? `${t(volume.label)} (${volume.sensor})` : t(volume.label);
      values.push([label, volume.free == null ? "—" : bytes(volume.free)]);
    }
    metrics(values, "repack-space");
  }
  const tables = check?.tables ?? [];
  $("repack-preview").hidden = tableSelected || !tables.length;
  if (tables.length) {
    table("repack-tables", [t("repackTable"), t("repackDatabaseSize")],
      tables.map((row) => [row.name, bytes(row.allocated)]));
  }
  updateRepackControls();
}

async function checkRepack() {
  const request = ++repackRequest;
  const table = $("repack-target").value;
  $("repack-override").checked = false;
  repackChecking = true;
  renderRepack();
  try {
    const query = table ? `?${new URLSearchParams({ table })}` : "";
    const result = await jsonResponse(await fetch(`./api/repack${query}`));
    if (request === repackRequest) {
      repackCheck = result;
      repackTables = result.table_options ?? [];
    }
  } catch (error) {
    if (request === repackRequest) repackCheck = { reason: error.message, detail: error.cause };
  } finally {
    if (request === repackRequest) {
      repackChecking = false;
      renderRepack();
      if ($("repack-disk-history").open) drawDiskHistory();
    }
  }
}

const diskHistoryRequests = { easy: 0, repack: 0 };

async function drawDiskHistory(easy = false) {
  const target = easy ? "easy" : "repack";
  const request = ++diskHistoryRequests[target];
  const chart = $(`${target}-disk-chart`);
  const note = $(`${target}-disk-note`);
  const period = todayEntityRange("");
  if (easy) period.set("data", "1");
  note.textContent = t("reading");
  chart.hidden = true;
  try {
    const { series } = await jsonResponse(await fetch(`./api/repack-disk-history?${period}`));
    if (request !== diskHistoryRequests[target]) return;
    if (!series.length) {
      note.textContent = t("maintenanceDiskEmpty");
      return;
    }
    const points = series.flatMap((line) => line.points);
    const min = Math.min(...points.map((point) => point.free));
    const max = Math.max(...points.map((point) => point.free));
    const context = chart.getContext("2d");
    const theme = getComputedStyle(document.documentElement);
    const start = Number(period.get("start")), end = Number(period.get("end"));
    const x = (ts) => 95 + (chart.width - 116) * (ts - start) / (end - start);
    const y = (free) => 180 - 150 * (max === min ? .5 : (free - min) / (max - min));
    context.clearRect(0, 0, chart.width, chart.height);
    context.strokeStyle = theme.getPropertyValue("--line");
    context.strokeRect(95, 20, chart.width - 116, 165);
    context.fillStyle = theme.getPropertyValue("--ink");
    context.font = "14px system-ui";
    context.fillText(bytes(max), 4, 32);
    if (min !== max) context.fillText(bytes(min), 4, 180);
    const clock = new Intl.DateTimeFormat(language, { hour: "2-digit", minute: "2-digit" });
    for (let hour = 0; hour < 24; hour += 6) {
      const instant = new Date(start * 1000);
      instant.setHours(hour);
      context.fillText(clock.format(instant), x(instant.getTime() / 1000), 205);
    }
    series.forEach((line, index) => {
      context.strokeStyle = theme.getPropertyValue(index ? "--danger" : "--accent-ink");
      context.fillStyle = context.strokeStyle;
      context.lineWidth = 2;
      context.beginPath();
      for (const [i, point] of line.points.entries()) {
        if (i) context.lineTo(x(point.ts), y(point.free));
        else context.moveTo(x(point.ts), y(point.free));
      }
      context.stroke();
      for (const point of line.points) {
        context.beginPath();
        context.arc(x(point.ts), y(point.free), 2, 0, Math.PI * 2);
        context.fill();
      }
    });
    note.replaceChildren(...series.map((line, index) => {
      const label = textElement("span", `${t(line.label)} (${line.entity})`);
      label.className = index ? "live-chart-retained" : "maintenance-disk-primary";
      return label;
    }));
    chart.hidden = false;
  } catch {
    if (request === diskHistoryRequests[target]) note.textContent = t("repackSpaceUnavailable");
  }
}

$("clear-measurements").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  if (!await confirmAction(t("clearMeasurementsConfirm"), true)) return;
  const status = $("clear-measurements-status");
  button.disabled = true;
  status.hidden = true;
  try {
    const { cleared } = await postJson("./api/inventory/clear", { confirmed: true });
    inventorySummary = undefined;
    inventoryError = undefined;
    summaryDirty = true;
    await Promise.all([refreshInventory(0), loadEasyCandidates(), loadSchedules()]);
    status.textContent = t("clearMeasurementsDone", { count: cleared });
  } catch (error) {
    status.textContent = t(error.message);
  } finally {
    status.hidden = false;
    button.disabled = false;
  }
});

$("repack-disk-history").addEventListener("toggle", () => {
  if ($("repack-disk-history").open) drawDiskHistory();
});

function maintenanceResult(result) {
  if (!result.optimized_tables) return { key: "repackQueued" };
  const values = { count: result.optimized_tables.length, table: result.stopped_at,
    reason: result.maintenance_error ? t(result.maintenance_error, { detail: result.detail }) : "" };
  return { key: result.maintenance_error ? "maintenancePartial" : "maintenanceDone", values };
}

$("repack-sequence").addEventListener("click", async () => {
  if ($("repack-sequence").disabled || !await confirmAction(t("maintenanceSequenceConfirm"))) return;
  $("repack-confirmed").checked = false;
  $("repack-override").checked = false;
  repackFeedback = { key: "repackChecking" };
  setBusy(true);
  renderRepack();
  try {
    repackFeedback = maintenanceResult(await run({ operation: "repack", sequence: true, confirmed: true }));
  } catch (error) {
    repackFeedback = { key: error.message, values: { detail: error.cause } };
  } finally {
    setBusy(false);
    refreshHistory();
    refreshActive();
    checkRepack();
  }
});

$("check-repack").addEventListener("click", checkRepack);
$("repack-target").addEventListener("change", () => {
  $("repack-confirmed").checked = false;
  repackCheck = undefined;
  repackFeedback = undefined;
  checkRepack();
});
$("repack-confirmed").addEventListener("change", updateRepackControls);
$("repack-override").addEventListener("change", updateRepackControls);
$("repack-days").addEventListener("input", () => {
  $("repack-confirmed").checked = false;
  updateRepackControls();
});
$("repack-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if ($("start-repack").disabled) return;
  const days = $("repack-days").value;
  const table = $("repack-target").value;
  const override = !repackCheck?.ready && $("repack-override").checked;
  if (override && !await confirmAction(t("repackOverrideConfirm"), true)) return;
  $("repack-confirmed").checked = false;
  $("repack-override").checked = false;
  repackFeedback = { key: "repackChecking" };
  setBusy(true);
  renderRepack();
  try {
    const target = table ? { table } : { keep_days: days ? Number(days) : 365000 };
    await run({ operation: "repack", ...target, confirmed: true, override_space_check: override });
    repackFeedback = table ? { key: "repackTableDone", values: { table } } : { key: "repackQueued" };
  } catch (error) {
    repackFeedback = { key: error.message, values: { detail: error.cause } };
  } finally {
    setBusy(false);
    renderRepack();
    refreshHistory();
    refreshActive();
    checkRepack();
  }
});

let schedules = [];
let scheduleQueue = [];
let scheduledByEntity = {};
let editingSchedule;
let duplicatingSchedule = false;
let scheduleBusy = false;
let schedulesPaused;
let scheduleStatus;
let scheduleRequest = 0;
const scheduleForm = $("schedule-form");
const scheduleDialog = $("schedule-dialog");
let scheduleEditorError;
let scheduleEditorTrigger;
let draftTestRunning = false;
let scheduleEditorRevision = 0;

const scheduleMeasurementExamples = [
  [/temperature|temperatur|(?:^|_)temp(?:_|$)/, "scheduleTypeTemperature", "°C", [20, 20, 20.2, 20.2, 21.5, 21.5, 21.5, 22]],
  [/humidity|wilgotn/, "scheduleTypeHumidity", "%", [46, 46, 47, 47, 50, 50, 51, 52]],
  [/energy|energi|kwh/, "scheduleTypeEnergy", "kWh", [320.4, 320.4, 320.6, 320.6, 322, 322, 323.2, 323.2]],
  [/power|moc|watt/, "scheduleTypePower", "W", [140, 140, 143, 143, 172, 172, 180, 186]],
  [/voltage|napieci|napięci|volt/, "scheduleTypeVoltage", "V", [229, 229, 229.3, 229.3, 231, 231, 231.5, 232]],
  [/current|amper|(?:^|_)(prad|prąd)(?:_|$)/, "scheduleTypeCurrent", "A", [0.8, 0.8, 0.9, 0.9, 1.1, 1.1, 1.2, 1.3]],
  [/battery|bateri|akumulator/, "scheduleTypeBattery", "%", [94, 94, 93, 93, 91, 91, 89, 88]],
  [/rssi|signal_strength|sila_sygnalu/, "scheduleTypeSignal", "dBm", [-64, -64, -63, -63, -60, -60, -59, -58]],
  [/illuminance|lux|oswietleni|oświetleni/, "scheduleTypeLight", "lx", [45, 45, 48, 48, 72, 72, 78, 80]],
];

function scheduleExampleSeries(entity) {
  const [domain, id = ""] = entity.trim().toLowerCase().split(".");
  if (["binary_sensor", "switch", "light", "input_boolean", "automation", "fan"].includes(domain)) {
    return { type: "scheduleTypeBinary", values: ["off", "off", "on", "on", "off", "off", "on", "on"] };
  }
  if (["device_tracker", "person"].includes(domain)) {
    return { type: "scheduleTypePresence", values: ["home", "home", "not_home", "not_home", "home", "home", "not_home", "home"] };
  }
  if (["input_select", "select", "input_text", "text"].includes(domain)) {
    return { type: "scheduleTypeText", values: ["A", "A", "B", "B", "A", "A", "B", "C"] };
  }
  const measurement = scheduleMeasurementExamples.find(([pattern]) => pattern.test(id));
  if (measurement) {
    const [, type, unit, values] = measurement;
    return { type, unit, values };
  }
  return { type: "scheduleTypeGeneric", values: [10, 10, 10.2, 10.2, 11.5, 11.5, 11.5, 12] };
}

function renderScheduleExample() {
  const simplify = $("schedule-operation").value === "simplify";
  const days = $("schedule-days").valueAsNumber;
  const all = simplify && $("schedule-all-history").checked;
  const rawDelta = $("schedule-delta").value.trim().replace(",", ".");
  const delta = Number(rawDelta);
  const states = simplify ? enteredStates("schedule-state") : [];
  const protectedValues = $("schedule-protected-values").value.split(/[,;\n]/).map((value) => value.trim()).filter(Boolean);
  const chart = $("schedule-example-chart");
  const description = $("schedule-example-description");
  const valid = (all || (Number.isInteger(days) && days >= (simplify ? 1 : 0) && days <= 365000))
    && (!simplify || (rawDelta && Number.isFinite(delta) && delta >= 0));
  chart.hidden = !valid;
  const legend = $("schedule-example-legend");
  legend.hidden = true;
  chart.replaceChildren();
  if (!valid) {
    $("schedule-example-type").textContent = "";
    description.textContent = t("scheduleExampleInvalid");
    return;
  }
  const { type, unit, values } = scheduleExampleSeries($("schedule-entity").value);
  const ages = [60, 55, 45, 40, 31, 14, 7, 1];
  const sample = ages.map((age, index) => [age, (index === 3 ? states[0] : index === 4 ? states[1] : undefined) ?? values[index]]);
  $("schedule-example-type").textContent = t(type);
  const eligible = sample.map(([age]) => all || age > days);
  const lastInScope = eligible.lastIndexOf(true);
  const previousInput = $("schedule-previous-delta").value.trim().replace(",", ".");
  const previousDelta = Number(previousInput);
  const separate = simplify && previousInput && Number.isFinite(previousDelta) && previousDelta >= 0 && previousDelta !== delta;
  const examples = separate ? [
    { label: "scheduleCurrentDelta", threshold: delta },
    { label: "schedulePreviousDelta", threshold: previousDelta },
  ] : [{ threshold: delta }];
  for (const { label, threshold } of examples) {
    let anchor;
    const rows = sample.map(([age, value], index) => {
      const protectedRow = index >= sample.length - 2;
      const protectedValue = protectedValues.some((item) => item === String(value)
        || (typeof value === "number" && Number(item) === value));
      const previous = eligible[index - 1] ? sample[index - 1][1] : undefined;
      const candidate = eligible[index] && (!simplify || (!protectedRow && (protectedValue
        ? index !== lastInScope && String(previous) === String(value)
        : states.includes(String(value)) ||
        (index !== lastInScope && anchor !== undefined && (
          value === anchor || (typeof value === "number" && typeof anchor === "number"
            && Math.abs(value * 10 - anchor * 10) <= threshold * 10)
        ))
      )));
      if (simplify && eligible[index] && !candidate) anchor = value;
      return { index, age, value, candidate };
    });
    const count = rows.filter((row) => row.candidate).length;
    const overview = t(simplify ? "scheduleExampleSimplify" : "scheduleExamplePurge", {
      count, kept: sample.length - count,
    });
    if (label) chart.append(textElement("h3", `${t(label)} · ${pct.format(threshold)}`));
    const points = rows.map(({ index, value, candidate }) => ({ index, candidate,
      value: typeof value === "number" ? value : null }));
    if (points.some((point) => point.value !== null)) {
      legend.hidden = false;
      const canvas = document.createElement("canvas");
      canvas.width = 850;
      canvas.height = 205;
      canvas.setAttribute("role", "img");
      canvas.setAttribute("aria-label", `${label ? t(label) + " · " : ""}${overview}`);
      chart.append(canvas);
      chartSample(canvas, points, true);
    } else {
      const list = document.createElement("ul");
      list.className = "schedule-example-states";
      for (const { age, value, candidate } of rows) {
        const item = textElement("li", `${value} · ${t("scheduleExampleAge", { age })} · ${t(candidate ? "toDelete" : "sampleKeep")}`);
        if (candidate) item.className = "example-remove";
        list.append(item);
      }
      chart.append(list);
    }
    chart.append(textElement("p", overview));
  }
  description.textContent = unit ?? "";

}

function scheduleEntityCell(item) {
  const cell = document.createElement("div");
  const measurement = item.measurement;
  const estimate = measurement ? t("scheduleEntityEstimate", {
    entries: measurement.entries, size: bytes(measurement.stored_bytes),
  }) : t("scheduleEntityNotMeasured");
  const details = textElement("small", estimate);
  details.className = "schedule-entity-estimate";
  cell.append(entityCell(item.scope.entities), details);
  if (measurement) {
    const date = textElement("small", t("scheduleEntityMeasuredAt", { date: localDate(measurement.measured) }));
    date.className = "schedule-entity-estimate";
    cell.append(date);
  }
  return cell;
}

function queueBadge(label, priority = false) {
  const badge = textElement("span", label);
  badge.className = priority ? "queue-badge queue-priority" : "queue-badge";
  return badge;
}

function renderScheduleQueue() {
  $("schedule-queue-empty").hidden = Boolean(scheduleQueue.length);
  if (!scheduleQueue.length) {
    $("schedule-queue-table").replaceChildren();
    return;
  }
  const byId = new Map(schedules.map((item) => [item.id, item]));
  table("schedule-queue-table",
    ["scheduleQueuePosition", "scheduleName", "scheduleQueueRequested", "historyStatus", "historyActions"].map((key) => t(key)),
    scheduleQueue.map((entry, index) => {
      const schedule = byId.get(entry.schedule_id);
      const scope = entry.all_history ? { ...schedule.scope, all_history: true } : schedule.scope;
      const label = scheduleDisplayName(schedule.name, scope);
      const name = document.createElement("div");
      name.className = "schedule-row-name";
      name.append(textElement("span", label));
      if (entry.current_year) name.append(textElement("small", t("scheduleCurrentMode")));
      else if (entry.all_history && schedule.name) name.append(textElement("small", t("scheduleAllDedupe")));
      const actions = document.createElement("div");
      actions.className = "history-actions";
      const prioritize = iconButton(entry.priority ? "target" : "plus",
        entry.priority ? "scheduleQueueNormalize" : "scheduleQueuePrioritize",
        () => scheduleAction({ action: entry.priority ? "queue_normal" : "queue_prioritize", queue_id: entry.id }));
      prioritize.disabled = scheduleBusy;
      const remove = iconButton("trash", "scheduleQueueRemove", async () => {
        if (await confirmAction(t("scheduleQueueRemoveConfirm", { name: label }))) {
          scheduleAction({ action: "queue_remove", queue_id: entry.id });
        }
      }, true);
      remove.disabled = scheduleBusy;
      actions.append(prioritize, remove);
      return [num.format(index + 1), name, localDate(entry.requested),
        queueBadge(t(entry.priority ? "scheduleQueuePriority" : "scheduleQueueWaiting"), entry.priority), actions];
    }));
}

function renderSchedules(updateList = true) {
  renderScheduleQueue();
  const globalToggle = $("schedule-global-toggle");
  const pauseKey = schedulesPaused ? "scheduleResumeAll" : "schedulePauseAll";
  setButtonIcon(globalToggle, schedulesPaused ? "play" : "pause");
  $("schedule-global-label").textContent = t(pauseKey);
  globalToggle.disabled = schedulesPaused === undefined || scheduleBusy || !cleanupAllowed;
  $("schedule-global-state").textContent = t(schedulesPaused === undefined ? "reading"
    : schedulesPaused ? "scheduleGlobalPaused" : "scheduleGlobalRunning");
  $("schedule-global").classList.toggle("schedule-global-paused", Boolean(schedulesPaused));
  const weekday = $("schedule-weekday");
  const format = new Intl.DateTimeFormat(language, { weekday: "long", timeZone: "UTC" });
  for (const field of [weekday, $("schedule-current-weekday")]) {
    const selected = field.value;
    field.replaceChildren(...Array.from({ length: 7 }, (_, index) =>
      new Option(format.format(new Date(Date.UTC(2024, 0, 1 + index))), index)));
    field.value = selected || "0";
  }
  $("schedule-zone").textContent = t("scheduleZone", { timezone: editingSchedule?.rule.timezone ?? timezone });
  $("schedule-status").textContent = scheduleStatus ? t(scheduleStatus.key, scheduleStatus.values)
    : cleanupAllowed ? "" : t("cleanupDisabled");
  for (const field of scheduleForm.elements) field.disabled = !cleanupAllowed || scheduleBusy;
  const simplify = $("schedule-operation").value === "simplify";
  const allHistory = $("schedule-all-history");
  $("schedule-all-field").hidden = !simplify;
  allHistory.disabled = !simplify || !cleanupAllowed || scheduleBusy;
  $("schedule-days").disabled = !cleanupAllowed || scheduleBusy || (simplify && allHistory.checked);
  $("schedule-days").min = simplify && !allHistory.checked ? "1" : "0";
  const fullScope = simplify && allHistory.checked;
  $("schedule-limited-choice").setAttribute("aria-pressed", String(!fullScope));
  $("schedule-full-choice").setAttribute("aria-pressed", String(fullScope));
  $("schedule-full-hint").hidden = !fullScope;
  for (const field of ["delta", "previous-delta", "state", "protected-values"]) {
    $(`schedule-${field}-field`).hidden = !simplify;
    $(`schedule-${field}`).disabled = !simplify || !cleanupAllowed || scheduleBusy;
  }
  $("schedule-delta-field").querySelector("span").textContent = t("scheduleCurrentDelta");
  renderScheduleExample();
  previewScheduleName();
  const currentMode = simplify && $("schedule-current-mode").checked;
  $("schedule-current-mode-field").hidden = !simplify;
  $("schedule-current-mode").disabled = !simplify || !cleanupAllowed || scheduleBusy;
  $("schedule-current-fields").hidden = !currentMode;
  for (const [prefix, enabled] of [["schedule", true], ["schedule-current", currentMode]]) {
    const repeat = $(`${prefix}-repeat`).value;
    $(`${prefix}-repeat`).disabled = !enabled || !cleanupAllowed || scheduleBusy;
    $(`${prefix}-time`).disabled = !enabled || !cleanupAllowed || scheduleBusy;
    $(`${prefix}-time`).required = enabled;
    for (const [field, mode] of [["date", "once"], ["weekday", "weekly"], ["monthday", "monthly"]]) {
      const visible = enabled && repeat === mode;
      $(`${prefix}-${field}-field`).hidden = !visible;
      $(`${prefix}-${field}`).required = visible;
      $(`${prefix}-${field}`).disabled = !cleanupAllowed || scheduleBusy || !visible;
    }
  }
  for (const id of ["schedule-operation", "schedule-repeat", "schedule-current-repeat", "schedule-overlap"]) {
    syncChoiceButtons(id);
  }
  $("schedule-overlap-hint").textContent = t({
    skip: "scheduleOverlapSkipHint", coalesce: "scheduleOverlapCoalesceHint", queue: "scheduleOverlapQueueHint",
  }[$("schedule-overlap").value]);
  $("schedule-add").disabled = !cleanupAllowed || scheduleBusy;
  $("schedule-test-draft").disabled = draftTestRunning || Boolean(active) || scheduleBusy;
  const mode = duplicatingSchedule ? "scheduleCopyMode" : "scheduleEditMode";
  $("schedule-edit-title").textContent = editingSchedule ? t(mode, {
    name: scheduleDisplayName(editingSchedule.name, editingSchedule.scope),
  }) : t("scheduleNew");
  $("schedule-reset-label").textContent = t(!editingSchedule ? "cancel"
    : duplicatingSchedule ? "scheduleCancelCopy" : "scheduleCancelEdit");
  $("schedule-form-status").hidden = !scheduleEditorError;
  if (scheduleEditorError) $("schedule-form-status").textContent = t(scheduleEditorError.key, scheduleEditorError.values);
  $("schedule-submit-label").textContent = t(editingSchedule && !duplicatingSchedule ? "scheduleSaveChanges" : "scheduleSave");
  if (updateList) renderScheduleList();
}

function renderScheduleList() {
  runPalette.closeWithin($("schedule-table"));
  const weekday = $("schedule-weekday");
  const terms = foldEntitySearch($("schedule-search").value.trim()).split(/\s+/).filter(Boolean);
  syncChoiceButtons("schedule-sort");
  const visible = schedules.filter((item) => {
    const entity = item.scope.entities;
    const haystack = foldEntitySearch([scheduleDisplayName(item.name, item.scope), entity,
      entityNames.get(entity) ?? ""].join(" "));
    return terms.every((term) => haystack.includes(term));
  });
  $("schedule-no-results").hidden = !terms.length || Boolean(visible.length);
  if (!visible.length) {
    $("schedule-table").replaceChildren();
    return;
  }
  const compareNames = (a, b) => scheduleDisplayName(a.name, a.scope)
    .localeCompare(scheduleDisplayName(b.name, b.scope), language, { numeric: true, sensitivity: "base" });
  const sort = $("schedule-sort").value;
  visible.sort((a, b) => {
    const difference = sort === "next" ? (a.due ?? Infinity) - (b.due ?? Infinity)
      : sort === "created" ? (b.created ?? -Infinity) - (a.created ?? -Infinity) : 0;
    return difference || compareNames(a, b);
  });
  const recurrenceKeys = { once: "scheduleOnce", daily: "scheduleDaily", weekly: "scheduleWeekly", monthly: "scheduleMonthly" };
  table("schedule-table", ["scheduleName", "entity", "operation", "scheduleRepeat", "scheduleNext", "scheduleCreated", "historyActions"].map((key) => t(key)),
    visible.map((item) => {
      const actions = document.createElement("div");
      actions.className = "history-actions";
      const add = (label, callback, disabled = false) => {
        const icons = { scheduleEdit: "edit", scheduleDuplicate: "copy", scheduleTest: "search", scheduleTestCurrent: "target",
          schedulePause: "pause", scheduleResume: "refresh", cancelJob: "close", scheduleDelete: "trash", scheduleClearQueue: "close" };
        const button = iconButton(icons[label], label, callback, label === "scheduleDelete" || label === "cancelJob");
        button.disabled = disabled || scheduleBusy;
        actions.append(button);
      };
      add("scheduleEdit", () => editSchedule(item), !cleanupAllowed);
      add("scheduleDuplicate", () => editSchedule(item, true), !cleanupAllowed);
      const simplify = item.scope.operation === "simplify";
      actions.append(scheduleRunButton(item));
      add("scheduleTest", () => scheduleAction({ action: "test", id: item.id }));
      if (simplify) add("scheduleTestCurrent", () => scheduleAction({ action: "test_current", id: item.id }));
      add(item.enabled ? "schedulePause" : "scheduleResume", () =>
        scheduleAction({ action: item.enabled ? "pause" : "resume", id: item.id }), !item.enabled && !cleanupAllowed);
      if (active?.schedule_id === item.id && active.cancellable) {
        add("cancelJob", () => scheduleAction({ action: "cancel", id: item.id }));
      }
      if (item.queued) {
        add("scheduleClearQueue", async () => {
          if (await confirmAction(t("scheduleClearConfirm", { count: item.queued }))) {
            scheduleAction({ action: "clear", id: item.id });
          }
        });
      }
      add("scheduleDelete", async () => {
        if (await confirmAction(t("scheduleDeleteConfirm"), true)) scheduleAction({ action: "delete", id: item.id });
      });
      const recurrence = document.createElement("div");
      const ruleLabel = (rule) => {
        const day = rule.repeat === "weekly" ? weekday.options[rule.weekday].textContent
          : rule.repeat === "monthly" ? num.format(rule.monthday) : (rule.date ?? "");
        return [t(recurrenceKeys[rule.repeat]), day, rule.time, rule.timezone].filter(Boolean).join(" · ");
      };
      recurrence.append(textElement("div", ruleLabel(item.rule)));
      if (item.current_rule) recurrence.append(textElement("small",
        `${t("scheduleCurrentMode")} · ${ruleLabel(item.current_rule)}`));
      const scope = scheduleUsesAllHistory(item.scope) ? t("scheduleAllDedupe") : t("historyKeepDays", { days: item.scope.keep_days });
      const name = document.createElement("div");
      name.className = "schedule-row-name";
      name.append(textElement("span", scheduleDisplayName(item.name, item.scope)));
      if (active?.schedule_id === item.id) name.prepend(runningBadge());
      const next = document.createElement("div");
      next.className = "schedule-row-name";
      next.append(textElement("span", item.enabled && item.due ? localDate(item.due) : t("scheduleInactive")));
      if (item.queued) next.append(queueBadge(t("scheduleQueuedCount", { count: item.queued })));
      return [name, scheduleEntityCell(item), `${t(operationKeys[item.scope.operation])} · ${scope}`,
        recurrence, next, item.created == null ? "—" : localDate(item.created), actions];
    }));
}

let scheduleReadingTimer;
let scheduleReadingRequest;

function requestScheduleReadings(delay = 0) {
  clearTimeout(scheduleReadingTimer);
  scheduleReadingRequest?.abort();
  const entity = $("schedule-entity").value.trim();
  const valid = /^[a-z0-9_]+\.[a-z0-9_]+$/.test(entity);
  $("schedule-readings").hidden = !valid;
  if (!valid) return;
  for (const value of ["current", "min", "max"]) $(`schedule-reading-${value}`).textContent = "…";
  const request = new AbortController();
  scheduleReadingRequest = request;
  scheduleReadingTimer = setTimeout(() => {
    const options = { signal: request.signal };
    const update = (field, value) => {
      if (!request.signal.aborted) $(`schedule-reading-${field}`).textContent = value ?? "—";
    };
    const current = new URLSearchParams({ entity });
    fetch(`./api/entity-state?${current}`, options).then(jsonResponse).then(({ state, unit }) => {
      update("current", state == null ? null : [state, unit].filter(Boolean).join(" "));
    }).catch(() => update("current", null));
    fetch(`./api/inventory/extrema?${todayEntityRange(entity)}`, options).then(jsonResponse).then(({ min, max }) => {
      update("min", min);
      update("max", max);
    }).catch(() => {
      update("min", null);
      update("max", null);
    });
  }, delay);
}

function editSchedule(item, duplicate = false, entity = "") {
  if (!scheduleDialog.open) scheduleEditorTrigger = document.activeElement;
  $("schedule-draft-result").hidden = true;
  scheduleEditorError = undefined;
  editingSchedule = item;
  duplicatingSchedule = duplicate;
  scheduleForm.reset();
  if (item) {
    const { scope, rule } = item;
    $("schedule-overlap").value = item.overlap;
    $("schedule-current-mode").checked = Boolean(item.current_rule);
    if (item.current_rule) {
      for (const field of ["repeat", "time", "date", "weekday", "monthday"]) {
        if (item.current_rule[field] != null) $(`schedule-current-${field}`).value = item.current_rule[field];
      }
    }
    $("schedule-all-history").checked = scheduleUsesAllHistory(scope);
    for (const [name, value] of Object.entries({ name: duplicate ? "" : item.name, entity: scope.entities, operation: scope.operation,
      days: scope.keep_days, delta: scope.delta ?? "0", "previous-delta": scope.previous_delta ?? "", state: savedStates(scope, true).join("\n"),
      "protected-values": scope.protected_values ?? "0", repeat: rule.repeat,
      date: rule.date ?? "", weekday: rule.weekday ?? "0", monthday: rule.monthday ?? 1, time: rule.time })) {
      $(`schedule-${name}`).value = value;
    }
  }
  if (!item) $("schedule-entity").value = entity;
  renderSchedules(false);
  if (!scheduleDialog.open) scheduleDialog.showModal();
  scheduleDialog.querySelector(".schedule-dialog-body").scrollTop = 0;
  requestScheduleReadings();
  $(duplicate ? "schedule-entity" : "schedule-name").focus();
}

async function loadSchedules() {
  const request = ++scheduleRequest;
  try {
    const result = await jsonResponse(await fetch("./api/schedules"));
    if (request !== scheduleRequest) return;
    schedules = result.schedules;
    scheduleQueue = result.queue ?? [];
    schedulesPaused = result.paused === true;
    if (isTab("inventory")) renderInventory();
    if (currentTab === "easy") renderEasyCandidates();
  } catch (error) {
    if (request !== scheduleRequest) return;
    scheduleStatus = { key: error.message, values: { detail: error.cause } };
  }
  renderSchedules();
}

async function scheduleAction(payload) {
  scheduleBusy = true;
  const runButtons = () => document.querySelectorAll("[data-schedule-run]");
  for (const button of runButtons()) button.disabled = true;
  scheduleStatus = undefined;
  if (payload.action === "save") scheduleEditorError = undefined;
  renderSchedules();
  try {
    const response = await postJson("./api/schedules", payload);
    if (typeof response.paused === "boolean") schedulesPaused = response.paused;
    if (payload.action === "save") scheduleDialog.close();
    if (["test", "test_current"].includes(payload.action)) {
      scheduleStatus = { key: "scheduleTestStarted" };
      waitForJob(response.job).then(async () => {
        scheduleStatus = { key: "scheduleTestReady" };
        if (isTab("schedules")) {
          if (currentTab === "easy") mountEasyTool("history");
          else activateTab("history");
          await openHistory(response.job);
        }
      }).catch((error) => {
        scheduleStatus = { key: error.message, values: { detail: error.cause } };
      }).finally(() => {
        refreshHistory();
        refreshActive();
        renderSchedules();
      });
    }
    if (payload.action === "save" && payload.run_now && response.run_error) {
      scheduleStatus = { key: "scheduleSaveRunError", values: { reason: t(response.run_error) } };
    } else if (payload.run_now || ["run", "run_all", "run_current"].includes(payload.action)) {
      scheduleStatus = { key: response.skipped ? "scheduleRunSkipped" : response.queued ? (response.paused ? "scheduleRunHeld" : "scheduleRunQueued") : "scheduleStarted" };
      if (response.job) waitForJob(response.job).catch(() => {}).finally(() => {
        if (currentTab === "easy") {
          checkEasyReclaimable();
          drawDiskHistory(true);
        }
        refreshHistory();
        refreshActive();
        loadSchedules();
      });
    }
    if (payload.action === "save" && payload.run_now && scheduleStatus && !isTab("schedules")) {
      const feedback = $(currentTab === "easy" ? "easy-schedule-feedback" : "inventory-schedule-feedback");
      feedback.textContent = t(scheduleStatus.key, scheduleStatus.values);
      feedback.hidden = false;
    }
    await loadSchedules();
    refreshActive();
  } catch (error) {
    const message = { key: error.message, values: { detail: error.cause } };
    if (payload.action === "save" && scheduleDialog.open) scheduleEditorError = message;
    else scheduleStatus = message;
  } finally {
    scheduleBusy = false;
    for (const button of runButtons()) button.disabled = !cleanupAllowed;
    renderSchedules();
  }
}

$("schedule-global-toggle").addEventListener("click", () =>
  scheduleAction({ action: schedulesPaused ? "resume_all" : "pause_all" }));

$("schedule-operation").addEventListener("change", () => {
  if ($("schedule-operation").value === "purge" && $("schedule-days").valueAsNumber === 0) {
    $("schedule-days").value = "30";
  }
  renderSchedules();
});
for (const [id, full] of [["schedule-limited-choice", false], ["schedule-full-choice", true]]) {
  $(id).addEventListener("click", async () => {
    const scope = $("schedule-all-history");
    if (scope.checked === full) return;
    if (full && !await confirmAction(t("scheduleConfirmFullScope"))) return;
    scope.checked = full;
    renderSchedules(false);
  });
}
$("schedule-entity").addEventListener("input", () => requestScheduleReadings(350));
$("schedule-refresh-readings").addEventListener("click", () => requestScheduleReadings());
for (const field of ["schedule-entity", "schedule-days", "schedule-delta", "schedule-previous-delta", "schedule-state", "schedule-protected-values"]) {
  $(field).addEventListener("input", () => {
    renderScheduleExample();
    previewScheduleName();
  });
}
$("schedule-repeat").addEventListener("change", renderSchedules);
$("schedule-current-repeat").addEventListener("change", renderSchedules);
$("schedule-current-mode").addEventListener("change", renderSchedules);
$("schedule-overlap").addEventListener("change", renderSchedules);
$("schedule-search").addEventListener("input", renderScheduleList);
$("schedule-add").addEventListener("click", () => editSchedule());
$("schedule-sort").addEventListener("change", renderScheduleList);
for (const id of ["schedule-reset", "schedule-cancel-top"]) {
  $(id).addEventListener("click", () => scheduleDialog.close());
}
scheduleDialog.addEventListener("cancel", (event) => {
  if (scheduleBusy) event.preventDefault();
});
scheduleDialog.addEventListener("close", () => {
  scheduleEditorRevision++;
  clearTimeout(scheduleReadingTimer);
  scheduleReadingRequest?.abort();
  editingSchedule = undefined;
  duplicatingSchedule = false;
  scheduleEditorError = undefined;
  renderSchedules(false);
  if (scheduleEditorTrigger?.isConnected) scheduleEditorTrigger.focus({ preventScroll: true });
  else if (isTab("schedules")) $("schedule-add").focus({ preventScroll: true });
});
function readScheduleScope() {
  const operation = $("schedule-operation").value;
  const allHistory = operation === "simplify" && $("schedule-all-history").checked;
  const days = $("schedule-days").valueAsNumber;
  return {
    entities: $("schedule-entity").value.trim(), operation, all_history: allHistory,
    keep_days: allHistory && (!Number.isInteger(days) || days < 0 || days > 365000) ? 30 : days,
    delta: $("schedule-delta").value.trim().replace(",", "."),
    previous_delta: $("schedule-previous-delta").value.trim().replace(",", "."),
    extra_states: enteredStates("schedule-state"), protected_values: $("schedule-protected-values").value,
  };
}

$("schedule-test-draft").addEventListener("click", async () => {
  if (draftTestRunning || active || scheduleBusy || !$("schedule-entity").reportValidity()
      || !$("schedule-days").reportValidity()) return;
  const revision = scheduleEditorRevision;
  const scope = readScheduleScope();
  const resultPanel = $("schedule-draft-result");
  const status = $("schedule-draft-status");
  const chart = $("schedule-draft-chart");
  resultPanel.hidden = false;
  chart.hidden = true;
  status.textContent = t("scheduleTestStarted");
  resultPanel.scrollIntoView({ block: "nearest" });
  draftTestRunning = true;
  renderSchedules(false);
  try {
    const { job } = await postJson("./api/schedules", { action: "test_draft", scope,
      timezone: editingSchedule?.rule.timezone ?? timezone });
    refreshActive();
    const result = await waitForJob(job);
    if (revision !== scheduleEditorRevision) return;
    const delta = scope.operation === "simplify"
      ? [scope.delta, scope.previous_delta].filter(Boolean).join(" / ") : "";
    status.textContent = [delta && `Δ ${delta}`, t("scheduleDraftOutcome", {
      entries: result.entries, candidates: result.candidates,
    })].filter(Boolean).join(" · ");
    const points = chartPoints(result.sample ?? []);
    chart.hidden = !points.some((point) => point.value !== null);
    if (!chart.hidden) chartSample(chart, points, true);
  } catch (error) {
    if (revision === scheduleEditorRevision) status.textContent = t(error.message, { detail: error.cause });
  } finally {
    draftTestRunning = false;
    refreshActive();
    refreshHistory();
    renderSchedules(false);
  }
});

scheduleForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const scope = readScheduleScope();
  const runNow = event.submitter?.id === "schedule-save-and-run";
  const { operation, keep_days: days, all_history: allHistory, entities: entity } = scope;
  const confirmation = allHistory ? "scheduleSaveFullScope"
    : operation === "purge" && days === 0 ? "scheduleSavePurgeAllConfirm" : "scheduleSaveConfirm";
  const duplicateFrom = duplicatingSchedule ? editingSchedule.id : undefined;
  const sameEntity = duplicatingSchedule && editingSchedule.scope.entities === entity;
  if (sameEntity) { $("schedule-entity").focus(); return; }
  const message = [t(confirmation, { entity }), runNow ? t("scheduleSaveRunConfirm") : ""].filter(Boolean).join("\n\n");
  if (!await confirmAction(message, runNow || allHistory || (operation === "purge" && days === 0))) return;
  scheduleAction({
    action: "save", run_now: runNow, id: duplicatingSchedule ? undefined : editingSchedule?.id,
    duplicate_from: duplicateFrom,
    name: $("schedule-name").value, overlap: $("schedule-overlap").value,
    scope,
    current_rule: operation === "simplify" && $("schedule-current-mode").checked ? {
      repeat: $("schedule-current-repeat").value, time: $("schedule-current-time").value,
      date: $("schedule-current-date").value, weekday: Number($("schedule-current-weekday").value),
      monthday: $("schedule-current-monthday").valueAsNumber,
    } : null,
    rule: { timezone: editingSchedule?.rule.timezone ?? timezone, repeat: $("schedule-repeat").value,
      date: $("schedule-date").value, weekday: Number($("schedule-weekday").value),
      monthday: $("schedule-monthday").valueAsNumber, time: $("schedule-time").value },
  });
});

let easyEmbeddedTab = null;
let easyCandidates;
let easyCandidatesRequest = 0;

function mountEasyTool(tab) {
  const host = $("easy-tool");
  if (easyEmbeddedTab && easyEmbeddedTab !== tab) {
    const previous = $(`panel-${easyEmbeddedTab}`);
    previous.hidden = true;
    previous.setAttribute("role", "tabpanel");
    $("panel-easy").parentElement.append(previous);
  }
  easyEmbeddedTab = tab;
  host.hidden = !tab;
  if (!tab) return;
  const panel = $(`panel-${tab}`);
  host.append(panel);
  panel.setAttribute("role", "region");
  panel.hidden = false;
  renderCurrentResult();
  if (tab === "summary") refreshSummary();
  if (tab === "inventory") { refreshInventory(); loadSchedules(); }
  if (tab === "repack") checkRepack();
  if (tab === "history") refreshHistory();
  if (tab === "schedules") {
    loadSchedules();
    requestScheduleReadings();
  }
}

async function loadEasyCandidates() {
  const request = ++easyCandidatesRequest;
  try {
    const result = await jsonResponse(await fetch("./api/easy-candidates"));
    if (request !== easyCandidatesRequest) return;
    easyCandidates = result;
  } catch {
    if (request !== easyCandidatesRequest) return;
    easyCandidates = { error: true };
  }
  renderEasyMode();
}

function shortEntryCount(count) {
  if (count < 1000) return num.format(count);
  const [unit, suffix] = count >= 1e9 ? [1e9, "B"] : count >= 1e6 ? [1e6, "M"] : [1e3, "k"];
  const scaled = count / unit;
  const step = scaled >= 100 ? 10 : scaled >= 10 ? 1 : 0.1;
  const floor = Math.floor(count / (unit * step)) * step;
  return `${count > Math.round(floor * unit) ? ">" : ""}${num.format(floor)}${suffix}`;
}

function compactValue(short, exact) {
  const wrapper = document.createElement("span");
  const visible = textElement("span", short);
  visible.title = exact;
  visible.setAttribute("aria-hidden", "true");
  const accessible = textElement("span", exact);
  accessible.className = "visually-hidden";
  wrapper.append(visible, accessible);
  return wrapper;
}

function compactInventorySize(size) {
  if (size == null) return "—";
  return compactValue(bytes(size, compactSize), `${num.format(size)} B`);
}

function compactEntryLabel(count) {
  return compactValue(shortEntryCount(count), t("easyEntryCount", { count: num.format(count) }));
}

function renderEasyCandidates() {
  const container = $("easy-candidates");
  if (!easyCandidates) {
    container.textContent = t("reading");
    return;
  }
  if (easyCandidates.error) {
    container.textContent = t("historyError");
    return;
  }
  container.replaceChildren();
  if (!easyCandidates.largest.length) {
    container.textContent = t("easyNoCandidates");
    return;
  }
  const list = document.createElement("ul");
  container.append(list);
  for (const row of easyCandidates.largest) {
    const item = document.createElement("li");
    const entity = textElement("span", entityNames.get(row.entity) || row.entity);
    entity.className = "easy-entity";
    entity.title = row.entity;
    const measurement = textElement("small", bytes(row.stored_bytes));
    if (Number.isSafeInteger(row.entries) && row.entries >= 0) {
      measurement.append(" · ", compactEntryLabel(row.entries));
    }
    const linked = schedules.filter((schedule) => schedule.scope.entities === row.entity);
    const actions = document.createElement("div");
    actions.className = "history-actions";
    const calendar = scheduleCalendar(linked, () => openInventorySchedule(row.entity, linked));
    calendar.disabled = !cleanupAllowed;
    actions.append(calendar);
    if (linked.length === 1 && cleanupAllowed) actions.append(scheduleRunButton(linked[0], "easy-schedule-feedback"));
    item.append(entity, measurement, actions);
    list.append(item);
  }
}

function renderEasyCoverage() {
  const coverage = easyCandidates?.coverage;
  const status = $("easy-coverage");
  const progress = $("easy-scan-progress");
  const scan = active?.operation === "inventory" ? active : undefined;
  progress.hidden = !scan;
  if (scan?.progress?.total) {
    progress.max = scan.progress.total;
    progress.value = scan.progress.done;
  } else progress.removeAttribute("value");
  $("easy-scan-label").textContent = t(coverage?.measured ? "easyScanRefresh" : "easyScanAll");
  $("easy-scan-all").disabled = busy || Boolean(active);
  $("easy-scan-missing").hidden = !coverage?.measured;
  $("easy-scan-missing").disabled = busy || Boolean(active);
  if (scan) {
    const stage = scan.pause_state === "paused" ? "inventoryPaused" : scan.stage;
    status.textContent = scan.progress?.entity
      ? `${t(stage)} · ${t("inventoryProgress", scan.progress)}` : t(stage);
  } else if (inventoryError) status.textContent = t(inventoryError.key, inventoryError.values);
  else if (!coverage?.total) status.textContent = t(easyCandidates?.error ? "historyError"
    : easyCandidates ? "easyNoMeasurements" : "reading");
  else {
    const { measured, total, latest, old } = coverage;
    const parts = [t(measured === total ? "easyCoverageComplete" : "easyCoveragePartial",
      { measured: num.format(measured), total: num.format(total) })];
    if (old) parts.push(t("easyCoverageOld", { count: num.format(old) }));
    if (latest != null) parts.push(t("easyLatestMeasurement", { date: localDate(latest) }));
    status.textContent = parts.join(" · ");
  }
}

let easyEstimate;
let easyEstimatePending = false;
let easyEstimateRequest = 0;

function renderEasyEstimate() {
  const status = $("easy-reclaimable");
  $("easy-check-reclaimable").disabled = easyEstimatePending;
  const value = easyEstimate?.bytes;
  const message = easyEstimatePending ? "reading" : easyEstimate?.error ? "easyEstimateError"
    : value == null ? "easyEstimateUnavailable" : value === 0 ? "easyEstimateNone" : "easyEstimateValue";
  status.textContent = t(message, { size: bytes(value ?? 0) });
}

async function checkEasyReclaimable() {
  const request = ++easyEstimateRequest;
  easyEstimatePending = true;
  renderEasyEstimate();
  try {
    const result = await jsonResponse(await fetch("./api/repack-reclaimable"));
    if (request === easyEstimateRequest) easyEstimate = result;
  } catch {
    if (request === easyEstimateRequest) easyEstimate = { error: true };
  } finally {
    if (request === easyEstimateRequest) {
      easyEstimatePending = false;
      renderEasyEstimate();
    }
  }
}

function renderEasyMode() {
  renderEasyCoverage();
  renderEasyCandidates();
  renderEasyEstimate();
}

function refreshEasyDashboard() {
  loadEasyCandidates();
  loadSchedules();
  drawDiskHistory(true);
  checkEasyReclaimable();
}

$("easy-close-tool").addEventListener("click", () => mountEasyTool(null));
$("easy-scan-all").addEventListener("click", () => scanInventory("all"));
$("easy-scan-missing").addEventListener("click", () => scanInventory("missing"));
$("easy-check-reclaimable").addEventListener("click", checkEasyReclaimable);
for (const button of document.querySelectorAll("[data-easy-tab]")) {
  button.addEventListener("click", () => {
    mountEasyTool(button.dataset.easyTab);
    $("easy-tool").scrollIntoView({ block: "start" });
  });
}

const choiceButtons = new Map();

function addChoiceButtons(id, label, icons, compact = false) {
  const field = $(id);
  const group = document.createElement("div");
  group.className = compact ? "choice-buttons choice-buttons-compact" : "choice-buttons";
  group.setAttribute("role", "group");
  if (field.hasAttribute("aria-describedby")) group.setAttribute("aria-describedby", field.getAttribute("aria-describedby"));
  for (const option of field.options) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "icon-button";
    const icon = icons[option.value];
    if (icon) setButtonIcon(button, icon);
    if (!compact) {
      const caption = document.createElement("span");
      caption.dataset.i18n = option.dataset.i18n;
      button.append(caption);
    }
    button.addEventListener("click", () => {
      if (field.value !== option.value) {
        field.value = option.value;
        syncChoiceButtons(id);
        field.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
    group.append(button);
  }
  field.hidden = true;
  field.after(group);
  choiceButtons.set(id, { group, label });
}

function syncChoiceButtons(id) {
  const { group, label } = choiceButtons.get(id);
  const field = $(id);
  group.setAttribute("aria-label", t(label));
  for (const [index, button] of [...group.children].entries()) {
    const option = field.options[index];
    labelIcon(button, t(option.dataset.i18n));
    button.setAttribute("aria-pressed", String(field.value === option.value));
    button.disabled = field.disabled || option.disabled;
  }
}

addChoiceButtons("operation", "selectOperation", { report: "disk", simplify: "chart", remove: "filter", purge: "trash" });
addChoiceButtons("summary-measure", "summaryMeasure", { logical_bytes: "disk", stored_bytes: "layers" });
addChoiceButtons("inventory-order", "inventorySort", { entity: "list", entries: "size3", size: "disk" }, true);
addChoiceButtons("schedule-sort", "inventorySort", { name: "list", next: "calendar", created: "clock" });
addChoiceButtons("schedule-operation", "operation", { simplify: "chart", purge: "trash" });
for (const id of ["schedule-repeat", "schedule-current-repeat"]) {
  addChoiceButtons(id, "scheduleRepeat", { once: "calendarCheck", daily: "clock", weekly: "calendar", monthly: "calendar" });
}
addChoiceButtons("schedule-overlap", "scheduleOverlap", { skip: "close", coalesce: "check", queue: "list" });

for (const button of document.querySelectorAll("[data-icon]")) setButtonIcon(button, button.dataset.icon);
const detectedLanguage = homeAssistantLanguage();
applyLanguage(detectedLanguage ?? "en");
try {
  const lastTab = sessionStorage.getItem("recorderHistory.tab");
  if (tabs.includes(lastTab)) activateTab(lastTab);
} catch {
  // The Easy Mode tab is already selected.
}
if (currentTab === "easy" && !easyCandidatesRequest) refreshEasyDashboard();
loadEntityNames();
refreshInventory();
updateEntityHistory();
if (!enteredEntity) refreshHistory();
refreshActive();
setInterval(refreshActive, 2000);
setInterval(() => { if (isTab("schedules") && !scheduleBusy) loadSchedules(); }, 10_000);
