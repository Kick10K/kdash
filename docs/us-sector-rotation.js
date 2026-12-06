"use strict";

(() => {
  const source = "data/us-weekly/";
  const version = Math.floor(Date.now() / 3600000);
  const requests = new Map();
  function loadScript(path) {
    if (!requests.has(path)) {
      requests.set(path, new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = path + "?v=" + version;
        script.onload = resolve;
        script.onerror = () => {
          requests.delete(path);
          script.remove();
          reject(new Error("Cannot load " + path));
        };
        document.head.appendChild(script);
      }));
    }
    return requests.get(path);
  }
  const esc = value => String(value ?? "").replace(/[&<>"']/g, char =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[char]);
  const fN = (value, digits = 0) => Number.isFinite(value) ? value.toLocaleString("ko-KR", {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  }) : "–";
  const fP = (value, digits = 2, sign = true) =>
    Number.isFinite(value) ? (sign && value > 0 ? "+" : "") + fN(value, digits) + "%" : "–";
  const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  function mk(id, config) {
    const canvas = document.getElementById(id);
    window.Chart.getChart(canvas)?.destroy();
    new window.Chart(canvas, config);
  }
  async function etfHoldings(ticker) {
    if (!window.KD_WEEKLY_HOLDINGS) await loadScript(source + "holdings.js");
    return window.KD_WEEKLY_HOLDINGS?.[ticker];
  }
  const rank = createSectorRankHistory({loadScript, mk, css, fP, fN, esc, etfHoldings});
  const turnover = createSectorTurnoverView({loadScript, fN, esc, etf: true});
  loadScript(source + "sector-ranks-series.js").then(() => {
    const date = Object.keys(window.KD_SECTOR_RANKS).at(-1);
    rank(date, source);
  }).catch(() => {
    document.getElementById("sectorRanksMeta").textContent = "미국 섹터 순위를 불러오지 못했습니다.";
  });
  loadScript(source + "sector-turnover-series.js").then(() => {
    const date = Object.keys(window.KD_SECTOR_TURNOVER.days).at(-1);
    turnover(date, source);
  }).catch(() => {
    document.getElementById("sectorTurnoverMeta").textContent = "대표 ETF 거래대금을 불러오지 못했습니다.";
  });
})();
