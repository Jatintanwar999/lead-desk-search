"use strict";

const form = document.getElementById("search-form");
const controls = document.getElementById("search-controls");
const queryInput = document.getElementById("query");
const cityInput = document.getElementById("city");
const limitInput = document.getElementById("limit");
const modeInput = document.getElementById("mode");
const sourceNote = document.getElementById("source-note");
const searchButton = document.getElementById("search-button");
const previewButton = document.getElementById("preview-button");
const preview = document.getElementById("preview");
const previewText = document.getElementById("preview-text");
const previewDetail = document.getElementById("preview-detail");
const previewEmpty = document.getElementById("preview-empty");
const previewLocation = document.getElementById("preview-location");
const previewCount = document.getElementById("preview-count");
const previewSource = document.getElementById("preview-source");
const headerStatus = document.getElementById("header-status-text");
const errorBox = document.getElementById("error");
const status = document.getElementById("status");
const results = document.getElementById("results");
const description = document.getElementById("results-description");
const tbody = document.getElementById("results-body");
const tableWrap = document.getElementById("table-wrap");
const emptyState = document.getElementById("empty-state");
const download = document.getElementById("download");
const limitLabel = document.getElementById("result-limit");
let busy = false;
let maxResults = 25;

function updateSource() {
  const live = modeInput.value === "live";
  sourceNote.textContent = live
    ? "Live search uses your own provider configuration and may incur Apify charges. The result limit does not guarantee a spending limit. See the README for setup."
    : "Demo uses fictional businesses. No credentials or network requests are needed.";
  searchButton.textContent = live ? "Run live search" : "Load demo results";
}

function clearError() {
  errorBox.hidden = true;
  errorBox.textContent = "";
  for (const input of [queryInput, cityInput, limitInput]) {
    input.removeAttribute("aria-invalid");
    input.setCustomValidity("");
  }
}

function showError(message) {
  errorBox.textContent = String(message).slice(0, 500);
  errorBox.hidden = false;
}

function searchRequest() {
  clearError();
  queryInput.value = queryInput.value.trim();
  cityInput.value = cityInput.value.trim();
  for (const input of [queryInput, cityInput]) {
    if (input.value.length < 2) {
      input.setCustomValidity("Enter at least two characters.");
    }
  }
  const limitText = limitInput.value.trim();
  const limit = Number(limitText);
  if (!limitText || !Number.isInteger(limit) || limit < 1 || limit > maxResults) {
    limitInput.setCustomValidity(`Choose a whole number from 1 to ${maxResults}.`);
  }
  if (!form.checkValidity()) {
    for (const input of [queryInput, cityInput, limitInput]) {
      if (!input.validity.valid) input.setAttribute("aria-invalid", "true");
    }
    form.reportValidity();
    return null;
  }
  return { query: queryInput.value, city: cityInput.value, limit, mode: modeInput.value };
}

function setBusy(value, action) {
  busy = value;
  controls.disabled = value;
  form.setAttribute("aria-busy", String(value));
  results.setAttribute("aria-busy", String(value && action === "search"));
  headerStatus.textContent = value ? (action === "search" ? "Search in progress" : "Preparing preview") : "Workspace ready";
  if (value) {
    status.textContent = action === "search" ? "Searching. Keep this page open…" : "Preparing the preview…";
  }
}

async function post(path, payload) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new Error("Cannot reach the local server. Check that the dashboard is still running.");
  }
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error("The server returned an unreadable response. Restart the dashboard and try again.");
  }
  if (!response.ok) throw new Error(data.error || "The search could not be completed. Try again.");
  return data;
}

function websiteLink(value) {
  if (typeof value !== "string" || !value.trim()) return null;
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
    const link = document.createElement("a");
    link.href = url.href;
    link.textContent = url.hostname.replace(/^www\./, "");
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  } catch {
    return null;
  }
}

function renderResults(data) {
  const leads = Array.isArray(data.leads) ? data.leads.slice(0, maxResults) : [];
  const fragment = document.createDocumentFragment();
  for (const lead of leads) {
    const row = document.createElement("tr");
    for (const key of ["name", "phone", "website", "address", "rating", "reviews"]) {
      const cell = document.createElement("td");
      const value = lead[key];
      const link = key === "website" && data.mode !== "demo" ? websiteLink(value) : null;
      if (link) cell.append(link);
      else cell.textContent = value === undefined || value === null || value === "" ? "—" : String(value);
      row.append(cell);
    }
    fragment.append(row);
  }
  tbody.replaceChildren(fragment);
  tableWrap.hidden = leads.length === 0;
  emptyState.hidden = leads.length > 0;
  if (leads.length === 0) {
    emptyState.firstElementChild.textContent = "No businesses returned.";
    emptyState.lastElementChild.textContent = "Try a different business type or city.";
  }
  description.textContent = `${leads.length} ${leads.length === 1 ? "business" : "businesses"}${data.mode === "demo" ? " · Fictional demo data" : " · Live search"}`;
  download.hidden = true;
  download.removeAttribute("href");
  if (leads.length > 0 && typeof data.download_url === "string") {
    const url = new URL(data.download_url, window.location.origin);
    if (url.origin === window.location.origin && url.pathname === "/api/export.csv") {
      download.href = url.href;
      download.hidden = false;
    }
  }
  status.textContent = data.mode === "demo"
    ? "Demo complete. These businesses and contact details are fictional."
    : "Search complete. Review the returned details before using your list.";
}

async function run(action) {
  if (busy) return;
  const payload = searchRequest();
  if (!payload) return;
  if (action === "search") {
    preview.hidden = true;
    previewEmpty.hidden = false;
    download.hidden = true;
    download.removeAttribute("href");
    tbody.replaceChildren();
    tableWrap.hidden = true;
    emptyState.hidden = false;
    emptyState.firstElementChild.textContent = "Searching for businesses…";
    emptyState.lastElementChild.textContent = "Results will appear here when this search finishes.";
    description.textContent = "Search in progress.";
  }
  setBusy(true, action);
  try {
    const data = await post(action === "search" ? "/api/search" : "/api/preview", payload);
    if (action === "search") {
      renderResults(data);
    } else {
      previewText.textContent = data.search_text;
      previewLocation.textContent = data.city;
      previewCount.textContent = String(data.limit);
      previewSource.textContent = data.mode === "demo" ? "Fictional demo" : "Live search";
      previewDetail.textContent = "Preview does not run a provider search or incur provider charges.";
      preview.hidden = false;
      previewEmpty.hidden = true;
      status.textContent = "Preview ready. No provider request was made.";
    }
  } catch (error) {
    showError(error.message);
    status.textContent = "The request could not be completed.";
    if (action === "search") {
      description.textContent = "No results for this request.";
      emptyState.firstElementChild.textContent = "Search did not finish.";
      emptyState.lastElementChild.textContent = "Check the message above, update your search or configuration, and try again.";
    }
  } finally {
    setBusy(false, action);
  }
}

form.addEventListener("submit", (event) => { event.preventDefault(); run("search"); });
previewButton.addEventListener("click", () => run("preview"));
modeInput.addEventListener("change", updateSource);
form.addEventListener("input", () => {
  clearError();
  preview.hidden = true;
  previewEmpty.hidden = false;
});

updateSource();
fetch("/api/config")
  .then((response) => { if (!response.ok) throw new Error("Unavailable"); return response.json(); })
  .then((data) => {
    if (Number.isInteger(data.max_results) && data.max_results > 0 && data.max_results <= 25) {
      maxResults = data.max_results;
      limitInput.max = String(maxResults);
      limitLabel.textContent = String(maxResults);
      if (Number(limitInput.value) > maxResults) limitInput.value = String(maxResults);
    }
  })
  .catch(() => {
    showError("Cannot load the local server settings. Check that the dashboard is running, then reload this page.");
  });
