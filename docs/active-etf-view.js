"use strict";

function activeEtfChanges(baskets) {
  const tickers = new Set(baskets.flatMap(basket => Object.keys(basket)));
  const rows = [];
  for (const ticker of tickers) {
    const values = baskets.map(basket => basket[ticker] ?? 0);
    const first = values[0], last = values.at(-1);
    let up = 0, down = 0;
    for (let i = 1; i < values.length; i++) {
      up += Number(values[i] > values[i-1]);
      down += Number(values[i] < values[i-1]);
    }
    if (!up && !down) continue;
    const kind = !first && last ? "add" : first && !last ? "drop" :
      last > first ? "increase" : last < first ? "decrease" : "unchanged";
    rows.push({ticker, values, first, last, delta: last-first, up, down, kind});
  }
  return rows.sort((a,b) => (b.up+b.down)-(a.up+a.down) || Math.abs(b.delta)-Math.abs(a.delta)
    || a.ticker.localeCompare(b.ticker));
}

function createActiveEtfView({loadScript, stockLink, fN, esc}) {
  const panel = document.querySelector("#activeEtf");
  const find = selector => panel.querySelector(selector);
  const fundSelect = find("#activeEtfFund"), typeSelect = find("#activeEtfType");
  const periodGroup = find("#activeEtfPeriod"), meta = find("#activeEtfMeta");
  const table = find("#activeEtfRows"), empty = find("#activeEtfEmpty"), frame = find("#activeEtfTable");
  const kinds = {
    add: ["신규 편입", "c-up"], drop: ["제외", "etf-reverse"], increase: ["수량 확대", "c-up"],
    decrease: ["수량 축소", "etf-reverse"], unchanged: ["변동 후 동일", ""],
  };
  let period = 1, context, loading = null;
  function status(message) {
    meta.textContent = message;
    frame.hidden = true;
    empty.hidden = true;
  }
  function sparkline(values, label) {
    const low = Math.min(...values), spread = Math.max(...values) - low || 1;
    const points = values.map((value, i) => `${(2+86*i/(values.length-1)).toFixed(2)},${(23-20*(value-low)/spread).toFixed(2)}`);
    return `<svg class="sparkline" viewBox="0 0 90 26" role="img" aria-label="${label}"><title>${label}</title><polyline points="${points.join(" ")}" fill="none" stroke="currentColor" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>`;
  }
  function draw() {
    if (!context) return;
    const {date, dates, src} = context;
    if (src !== "data/") {
      status("샘플 화면에서는 ETF 구성내역을 표시하지 않습니다.");
      return;
    }
    const data = window.KD_ACTIVE_ETF;
    if (!data) {
      status("ETF 구성내역을 불러오는 중입니다.");
      if (!loading) {
        loading = loadScript(src+"active-etf.js").then(() => {
          if (!window.KD_ACTIVE_ETF) throw new Error("ETF 구성내역 없음");
          draw();
        }).catch(() => {
          loading = null;
          status("ETF 구성내역을 불러오지 못했습니다.");
        });
      }
      return;
    }
    if (!fundSelect.options.length) {
      for (const fund of data.funds) fundSelect.add(new Option(fund.name, fund.code));
      fundSelect.disabled = false;
    }
    const fund = data.funds.find(item => item.code === fundSelect.value);
    const selectedEnd = dates.indexOf(date);
    const sources = [
      {name: fund.issuer, days: data.issuerDays || {}},
      {name: "한국거래소", days: data.days},
    ];
    const basket = (source, day) => source.days[day]?.[fund.code];
    const sourceAt = end => end >= period && sources.find(source =>
      dates.slice(end-period, end+1).every(day => basket(source, day)));
    let end = selectedEnd;
    let source = sourceAt(end);
    if (!source && !dates.slice(selectedEnd+1).some(day => sources.some(item => basket(item, day)))) {
      while (end >= period && !source) source = sourceAt(--end);
    }
    if (!source) {
      status(`${date} 기준 ${fund.name}의 ${period}거래일 비교에 필요한 구성내역이 부족합니다.`);
      return;
    }
    const sessions = dates.slice(end-period, end+1);
    const baskets = sessions.map(day => basket(source, day));
    const all = activeEtfChanges(baskets);
    const rows = typeSelect.value === "all" ? all : all.filter(row => row.kind === typeSelect.value);
    const stale = end === selectedEnd ? "" : `${date} 기준 비교 자료 부족 · `;
    meta.textContent = `${stale}${period}거래일 · 비교 기준 ${sessions[0]} → ${dates[end]} · 변동 ${all.length}종목 · ${source.name}`;
    frame.hidden = !rows.length;
    empty.hidden = Boolean(rows.length);
    empty.textContent = all.length ? "이 유형의 변화가 없습니다." : "이 기간에 국내 주식의 편입 수량 변화가 없습니다.";
    table.innerHTML = rows.map(row => {
      const [label, tone] = kinds[row.kind];
      const direction = row.delta > 0 ? "up" : row.delta < 0 ? "dn" : "mut";
      const delta = (row.delta > 0 ? "+" : "")+fN(row.delta);
      const trace = `${period}거래일 편입 수량 추이 · ${row.values.map(value => fN(value)+"주").join(" → ")}`;
      return `<tr>
        <td class="l"><span class="nm">${stockLink(data.names[row.ticker],row.ticker)}</span><div class="code">${esc(row.ticker)}</div></td>
        <td class="l"><span class="chip ${tone}">${label}</span></td>
        <td><span>${row.first ? fN(row.first) : "–"} → ${row.last ? fN(row.last) : "–"}</span><div class="${direction}">${delta}주</div></td>
        <td class="${direction}"><span class="active-etf-days"><span class="up">↑ ${row.up}일</span><span class="dn">↓ ${row.down}일</span></span>${sparkline(row.values,trace)}</td>
      </tr>`;
    }).join("");
    frame.scrollTop = 0;
  }
  periodGroup.addEventListener("click", event => {
    const button = event.target.closest("button[data-value]");
    if (!button) return;
    period = Number(button.dataset.value);
    for (const item of periodGroup.querySelectorAll("button")) {
      item.classList.toggle("on", item === button);
      item.setAttribute("aria-pressed", String(item === button));
    }
    draw();
  });
  fundSelect.addEventListener("change", draw);
  typeSelect.addEventListener("change", draw);
  return (date, dates, src) => {
    context = {date, dates, src};
    draw();
  };
}
