"use strict";

const $ = selector => document.querySelector(selector);
const filters = {level: "sector", status: "all"};
const cacheVersion = Date.now();
let snapshot, selected = null, trigger = null;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function statusLabel(fund) {
  if (fund.score == null) return "자료 부족";
  return fund.score === 8 ? "충족" : `${fund.score}/8`;
}

function fundButton(fund, highlight = false) {
  const button = element("button", null, "fund-link");
  button.type = "button";
  button.dataset.ticker = fund.ticker;
  button.setAttribute("aria-controls", "detail");
  button.setAttribute("aria-pressed", String(fund.ticker === selected));
  button.append(element("b", fund.name, "fund-name"), " ", element("span", fund.ticker, "ticker"));
  if (highlight) button.append(" · ", element("span", `RS ${fund.rs.toFixed(1)}`, "ticker"));
  button.addEventListener("click", () => showFund(fund, button));
  return button;
}

function renderLists() {
  const funds = snapshot.funds.filter(fund => fund.level === filters.level);
  const passing = snapshot.funds.filter(fund => fund.score === 8).sort((a, b) => b.rs - a.rs);
  const group = filters.level === "sector" ? "대분류" : "중분류";
  $("#list-title").textContent = `${group} ETF`;
  $("#passing-count").textContent = `대·중분류 전체 ${snapshot.funds.length}개 중 ${passing.length}개`;
  const passList = element("div", null, "pass-list");
  for (const fund of passing) passList.append(fundButton(fund, true));
  $("#passing-funds").replaceChildren(passing.length ? passList : element("p",
    snapshot.funds.some(fund => fund.score == null) ? "아직 전체 ETF를 판정할 수 없습니다." : "8개 조건을 모두 충족한 ETF가 없습니다.", "muted"));

  const visible = filters.status === "pass" ? passing.filter(fund => fund.level === filters.level) : funds;
  $("#list-count").textContent = `${visible.length}개`;
  $("#empty-list").hidden = visible.length !== 0;
  $(".table-wrap").hidden = visible.length === 0;
  $("#fund-rows").replaceChildren(...visible.map(fund => {
    const row = element("tr");
    const label = element("td");
    label.append(fundButton(fund));
    if (fund.level === "industry") label.append(element("div", fund.sector, "muted"));
    const mmt = element("td");
    mmt.append(element("span", statusLabel(fund), fund.score === 8 ? "badge good" : "badge"));
    const relative = element("td", fund.rs == null ? "–" : fund.rs.toFixed(1));
    row.append(label, mmt, relative);
    return row;
  }));
}

function markSelected() {
  for (const button of document.querySelectorAll(".fund-link")) {
    button.setAttribute("aria-pressed", String(button.dataset.ticker === selected));
  }
}

function showFund(fund, button) {
  trigger = button;
  selected = fund.ticker;
  markSelected();
  const detail = $("#detail"), title = $("#detail-title");
  detail.hidden = false;
  title.textContent = `${fund.name} · ${fund.ticker}`;
  $("#detail-meta").textContent = fund.from
    ? `${fund.from} ~ ${snapshot.date} · 미국 정규장 · USD`
    : `${snapshot.date} 미국 장 마감 · 자료 부족`;
  $("#chart-block").hidden = !fund.chart;
  $("#chart-empty").hidden = Boolean(fund.chart);
  const image = $("#fund-chart");
  if (fund.chart) {
    const mobile = $("#mobile-chart");
    if (fund.mobileChart) mobile.srcset = `data/us-mmt/${fund.mobileChart}?v=${cacheVersion}`;
    else mobile.removeAttribute("srcset");
    image.src = `data/us-mmt/${fund.chart}?v=${cacheVersion}`;
    image.alt = `${fund.ticker} 미국 정규장 일봉과 50·150·200거래일 이동평균선`;
  }
  $("#checks").replaceChildren(...snapshot.rules.map((rule, i) => {
    const [pass, value] = fund.checks?.[i] ?? [null, "–"];
    const item = element("li");
    const line = element("div", null, "check-row");
    line.append(element("b", rule), element("span", pass == null ? "자료 부족" : pass ? "통과" : "미충족",
      pass == null ? "badge" : pass ? "badge good" : "badge bad"));
    item.append(line, element("div", value, "muted"));
    return item;
  }));
  history.replaceState(null, "", `#${fund.ticker}`);
  title.focus({preventScroll: true});
  if (detail.getBoundingClientRect().top < 65 || detail.getBoundingClientRect().top > window.innerHeight - 110) {
    detail.scrollIntoView({block: "start"});
  }
}

function closeDetail(restoreFocus = false) {
  selected = null;
  $("#detail").hidden = true;
  markSelected();
  history.replaceState(null, "", location.pathname + location.search);
  if (restoreFocus) trigger?.focus();
  trigger = null;
}

$("#close-chart").addEventListener("click", () => closeDetail(true));
for (const filter of Object.keys(filters)) {
  const control = $("#" + filter);
  control.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button || !snapshot) return;
    filters[filter] = button.dataset.value;
    for (const item of control.querySelectorAll("button")) item.setAttribute("aria-pressed", String(item === button));
    if (selected) closeDetail();
    renderLists();
  });
}

const script = element("script");
script.src = `data/us-mmt/snapshot.js?v=${cacheVersion}`;
script.onload = () => {
  snapshot = window.KD_US_MMT;
  if (!snapshot) return script.onerror();
  $("#snapshot-date").textContent = `${snapshot.date} 미국 장 마감(ET) · ETF ${snapshot.rankCount}/${snapshot.funds.length}개 일봉 확인`;
  const ticker = location.hash.slice(1).toUpperCase();
  const fund = snapshot.funds.find(item => item.ticker === ticker);
  if (fund) {
    filters.level = fund.level;
    for (const item of $("#level").querySelectorAll("button")) item.setAttribute("aria-pressed", String(item.dataset.value === fund.level));
  }
  renderLists();
  if (fund) showFund(fund, document.querySelector(`#fund-rows [data-ticker="${fund.ticker}"]`));
};
script.onerror = () => {
  $("#snapshot-date").textContent = "미국 ETF 자료를 불러오지 못했습니다.";
};
document.head.append(script);
