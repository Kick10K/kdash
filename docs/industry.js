"use strict";

const memoryData = "data/industry/memory/";
const freshness = `?check=${Date.now()}`;
let dates = [];
const datePicker = document.querySelector("#report-date");
const report = document.querySelector("#report");
const status = document.querySelector("#report-status");
const tabs = [...report.querySelectorAll('[role="tab"]')];
const panels = tabs.map(tab => document.getElementById(tab.getAttribute("aria-controls")));
let request = 0;
let chartData;

function selectTab(index) {
  tabs.forEach((tab, i) => {
    const selected = i === index;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    panels[i].hidden = !selected;
  });
}

tabs.forEach((tab, index) => {
  tab.addEventListener("click", () => selectTab(index));
  tab.addEventListener("keydown", event => {
    const keys = {ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1};
    const next = keys[event.key];
    if (next === undefined) return;
    event.preventDefault();
    selectTab(next);
    tabs[next].focus();
  });
});

function loadMemoryScript(name) {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = memoryData + name + freshness;
    script.onload = () => { script.remove(); resolve(); };
    script.onerror = () => { script.remove(); reject(new Error("자료 파일 로딩 실패")); };
    document.head.append(script);
  });
}

async function loadReport(date) {
  if (!window.KD_MEMORY_REPORTS?.[date]) await loadMemoryScript(date + ".js");
  return window.KD_MEMORY_REPORTS?.[date];
}

function loadChartData() {
  // Classic scripts load beside the report even when it is opened from disk.
  chartData ??= loadMemoryScript("chart-data.js").then(() => {
    const data = window.KD_MEMORY_CHART_DATA;
    if (!data?.history || !data.reference) throw new Error("차트 자료 누락");
    return data;
  }).catch(error => {
    chartData = undefined;
    throw error;
  });
  return chartData;
}

function renderPanel(panel, content) {
  const template = document.createElement("template");
  template.innerHTML = content;
  for (const item of template.content.querySelectorAll(".chart-frame img, .chart-frame a")) {
    const attr = item.matches("img") ? "src" : "href";
    const url = item.getAttribute(attr);
    if (url?.startsWith(memoryData) && url.endsWith(".png")) item.setAttribute(attr, url + freshness);
  }
  panel.replaceChildren(template.content);
}

async function showReport(date) {
  const pending = ++request;
  datePicker.value = date;
  window.KDMemoryCharts?.clear();
  report.hidden = true;
  status.textContent = "저장된 보고서를 불러오는 중입니다.";
  try {
    const entry = await loadReport(date);
    if (pending !== request) return;
    if (entry?.date !== date) throw new Error("보고서 기준일 불일치");
    document.querySelector("#report-headline").textContent = entry.headline;
    document.querySelector("#report-asof").textContent = entry.asof;
    // Markup is part of the checked-in reports shipped with this site.
    document.querySelector("#report-summary").innerHTML = entry.summary;
    const scores = document.querySelector("#report-scores");
    scores.innerHTML = entry.scores;
    scores.hidden = !entry.scores;
    document.querySelector("#report-footer").innerHTML = entry.footer;
    for (const panel of panels) renderPanel(panel, entry.panels[panel.id]);
    selectTab(0);
    report.hidden = false;
    status.textContent = "";
    if (!entry.scores && window.KDMemoryCharts) {
      window.KDMemoryCharts.mount(panels[0], date, loadChartData);
    }
  } catch {
    if (pending === request) status.textContent = "이 기준일의 보고서를 열 수 없습니다.";
  }
}

function showFromUrl() {
  const date = new URL(location.href).searchParams.get("date");
  showReport(dates.includes(date) ? date : dates[0]);
}

async function initReports() {
  try {
    if (!window.KD_MEMORY_REPORT_DATES) await loadMemoryScript("dates.js");
    dates = [...new Set(window.KD_MEMORY_REPORT_DATES || [])].sort().reverse();
    if (!dates.length) {
      status.textContent = "저장된 보고서가 없습니다.";
      return;
    }
    for (const date of dates) datePicker.add(new Option(date, date));
    datePicker.disabled = false;
    datePicker.addEventListener("change", () => {
      const url = new URL(location.href);
      url.searchParams.set("date", datePicker.value);
      history.pushState(null, "", url);
      showReport(datePicker.value);
    });
    window.addEventListener("popstate", showFromUrl);
    showFromUrl();
  } catch {
    status.textContent = "보고서 날짜 목록을 불러오지 못했습니다.";
  }
}

window.KDMemoryImport?.bind(() => {
  const date = datePicker.value;
  if (dates.includes(date)) showReport(date);
});
initReports();
