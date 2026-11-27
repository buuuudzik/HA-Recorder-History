"use strict";

const $ = (id) => document.getElementById(id);
const form = $("query");
const config = fetch("./api/config").then((response) => response.json()).catch(() => ({}));
const num = new Intl.NumberFormat("pl-PL");
const pct = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 2 });
const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
let preview;
let busy = false;

$("time-info").textContent += ` Strefa czasowa przeglądarki (${timezone}).`;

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
  $("entities").required = operation !== "report";
  $("submit").textContent = operation === "report" ? "Generuj raport" : "Pokaż podgląd";
}

function dateValue(id) {
  const value = $(id).value;
  return value ? new Date(value).getTime() / 1000 : null;
}

function readForm() {
  return {
    operation: $("operation").value,
    entities: $("entities").value,
    start: dateValue("start"),
    end: dateValue("end"),
    delta: $("delta").value.trim().replace(",", "."),
    state: $("state").value,
  };
}

async function jsonResponse(response) {
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Błąd połączenia z aplikacją.");
  return body;
}

async function run(payload) {
  const { job } = await jsonResponse(await fetch("./api/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Recorder-Request": "1" },
    body: JSON.stringify(payload),
  }));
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
    for (const value of values) row.append(textElement("td", value));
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

async function render(payload, result) {
  const isReport = payload.operation === "report";
  $("result-title").textContent = isReport ? "Raport historii" : "Podgląd usuwania";
  $("result-note").textContent = isReport
    ? "Rozmiar logiczny liczy atrybuty przy każdym wpisie. Druga miara liczy każdy współdzielony rekord atrybutów raz w całym zakresie. Obie pomijają narzut stron i indeksów bazy."
    : "Rozmiar obejmuje wiersze stanów z ich atrybutami zapisanymi bezpośrednio. Współdzielone atrybuty rozlicza Recorder. Dwa ostatnio zapisane wpisy każdej encji są chronione.";
  $("sample").replaceChildren();
  if (isReport) {
    metrics([["Wpisy", num.format(result.entries)], ["Rozmiar logiczny", bytes(result.logical_bytes)],
      ["Rozmiar ze współdzieleniem", bytes(result.logical_bytes - result.shared_reference_bytes + result.shared_bytes)]]);
    table("table", ["Encja", "Wpisy", "Rozmiar logiczny"],
      result.entities.map((row) => [row.entity, num.format(row.entries), bytes(row.logical_bytes)]));
  } else {
    metrics([["Wpisy w zakresie", num.format(result.entries)], ["Do usunięcia", num.format(result.candidates)],
      ["Udział historii", `${pct.format(result.percent)}%`], ["Rozmiar wierszy", bytes(result.bytes)]]);
    table("table", ["Encja", "Wpisy", "Do usunięcia", "Udział historii", "Rozmiar wierszy"],
      result.entities.map((row) => [row.entity, num.format(row.entries), num.format(row.candidates),
        `${pct.format(row.entries ? 100 * row.candidates / row.entries : 0)}%`, bytes(row.bytes)]));
    if (result.sample.length) {
      table("sample", ["Przykładowa encja", "Stan", "Zapisano"],
        result.sample.map((row) => [row.entity, row.state,
          row.ts === null ? "—" : new Date(row.ts * 1000).toLocaleString("pl-PL")]));
    }
    const { cleanup } = await config;
    $("delete").hidden = !cleanup || !result.candidates;
    $("cleanup-note").textContent = cleanup
      ? "Przed usunięciem zrób kopię zapasową bazy Recorder."
      : "Usuwanie jest wyłączone. Można je włączyć opcją enable_cleanup w konfiguracji aplikacji.";
    preview = { payload, result };
  }
  $("cleanup").hidden = isReport;
  $("result").hidden = false;
}

function setBusy(value) {
  busy = value;
  for (const field of form.elements) field.disabled = value;
  $("delete").disabled = value;
}

function invalidate() {
  preview = undefined;
  $("result").hidden = true;
  $("status").textContent = "";
}

form.addEventListener("input", () => {
  invalidate();
  showOperation();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const payload = readForm();
  invalidate();
  setBusy(true);
  $("status").textContent = "Trwa odczyt historii…";
  try {
    await render(payload, await run(payload));
    $("status").textContent = "Wynik jest gotowy.";
  } catch (error) {
    $("status").textContent = error.message;
  } finally {
    setBusy(false);
  }
});

$("delete").addEventListener("click", () => {
  if (!preview || busy) return;
  $("confirm-note").textContent = `Liczba wpisów do trwałego usunięcia z bazy Recorder to ${num.format(preview.result.candidates)}.`;
  $("confirm").returnValue = "cancel";
  $("confirm").showModal();
});

$("confirm").addEventListener("close", async () => {
  if ($("confirm").returnValue !== "delete" || !preview || busy) return;
  const { payload, result } = preview;
  invalidate();
  setBusy(true);
  $("status").textContent = "Trwa ponowna weryfikacja i usuwanie…";
  try {
    const applied = await run({ ...payload, token: result.token });
    $("status").textContent = `Usunięto wpisy (${num.format(applied.deleted)}).`;
  } catch (error) {
    $("status").textContent = error.message;
  } finally {
    setBusy(false);
  }
});

showOperation();
