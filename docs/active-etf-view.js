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

function activeEtfComparison(fund, data, dates, end, period) {
  if (end < period) return null;
  const sessions = dates.slice(end-period, end+1);
  const sources = [
    {name: fund.issuer, days: data.issuerDays || {}},
    {name: "한국거래소", days: data.days || {}},
  ];
  for (const source of sources) {
    const baskets = sessions.map(day => source.days[day]?.[fund.code]);
    if (baskets.every(Boolean)) return {sessions, source: source.name, rows: activeEtfChanges(baskets)};
  }
  return null;
}

function activeEtfStockChanges(comparisons) {
  const stocks = new Map();
  for (const {fund, rows, source} of comparisons) {
    for (const row of rows) {
      if (!stocks.has(row.ticker)) stocks.set(row.ticker, {ticker: row.ticker, up: 0, down: 0, changes: []});
      const stock = stocks.get(row.ticker);
      if (row.delta > 0) stock.up++;
      if (row.delta < 0) stock.down++;
      stock.changes.push({row, fund, source});
    }
  }
  return [...stocks.values()];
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
  const stockFrame = find("#activeEtfStockTable"), stockRows = find("#activeEtfStockRows");
  const detail = find("#activeEtfStockDetail"), detailTitle = find("#activeEtfStockTitle");
  const detailMeta = find("#activeEtfStockDetailMeta");
  const coverage = find("#activeEtfCoverage"), single = find("#activeEtfIncludeSingle");
  let period = 5, view = "stocks", direction = "up", context, loading = null;
  let displayed = [], selectedButton = null;

  const changeLabels = {up: "신규·확대 ETF", down: "제외·축소 ETF"};
  const signedQuantity = value => (value > 0 ? "+" : "") + fN(value);
  function changesInDirection(stock, side) {
    const sign = side === "up" ? 1 : -1;
    return stock.changes.filter(({row}) => sign * row.delta > 0)
      .sort((a,b) => sign * (b.row.delta - a.row.delta));
  }
  function changeCount(stock, name, index, side) {
    const tone = side === "up" ? "up" : "dn";
    const count = stock[side];
    if (!count) return "<td>0개</td>";
    const preview = changesInDirection(stock, side).map(({fund,row}) =>
      `${fund.name} · ${fN(row.first)} → ${fN(row.last)}주 (${signedQuantity(row.delta)}주)`).join("\n");
    return `<td><button type="button" class="rotation-link ${tone}" data-stock-index="${index}" data-side="${side}"
      title="${esc(preview)}" aria-label="${esc(`${name} ${changeLabels[side]} ${count}개 · 상세 보기`)}"
      aria-expanded="false" aria-controls="activeEtfStockDetail">${count}개</button></td>`;
  }

  function closeStock() {
    selectedButton?.setAttribute("aria-expanded", "false");
    selectedButton = null;
    detail.hidden = true;
  }
  function status(message) {
    closeStock();
    meta.textContent = message;
    frame.hidden = true;
    stockFrame.hidden = true;
    coverage.hidden = true;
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
    closeStock();
    const showStocks = view === "stocks";
    find("#activeEtfStockControls").hidden = !showStocks;
    find("#activeEtfFundControls").hidden = showStocks;
    stockFrame.hidden = frame.hidden = coverage.hidden = empty.hidden = true;
    const selectedEnd = dates.indexOf(date);
    if (showStocks) drawStocks(data, dates, selectedEnd);
    else drawFund(data, dates, selectedEnd);
  }

  function drawStocks(data, dates, end) {
    const comparisons = [], missing = [];
    const samePeriod = end >= period ? dates.slice(end-period, end+1) : [];
    for (const fund of data.funds) {
      const result = activeEtfComparison(fund, data, dates, end, period);
      if (result) comparisons.push({fund, ...result});
      else missing.push(fund);
    }
    if (missing.length) {
      find("#activeEtfCoverageRows").innerHTML = missing.map(fund => {
        const latest = Object.keys(data.issuerDays || {}).concat(Object.keys(data.days || {})).filter(day =>
          day <= context.date && (data.issuerDays?.[day]?.[fund.code] || data.days?.[day]?.[fund.code])).sort().at(-1);
        return `<li>${esc(fund.name)} · ${latest ? `마지막 공시 ${latest}` : "확인된 공시 없음"}</li>`;
      }).join("");
      coverage.hidden = false;
    }
    if (!samePeriod.length) {
      meta.textContent = `${context.date} · ${period}거래일 비교 자료 부족`;
      return;
    }
    const minimum = single.checked ? 1 : 2;
    displayed = activeEtfStockChanges(comparisons).filter(stock => stock[direction] >= minimum)
      .sort((a,b) => b[direction]-a[direction] || a.ticker.localeCompare(b.ticker));
    meta.textContent = `${period}거래일 · ${samePeriod[0]} → ${samePeriod.at(-1)} · 비교 가능 ETF ${comparisons.length}/${data.funds.length}개`;
    stockRows.innerHTML = displayed.map((stock,index) => {
      const name = data.names[stock.ticker] || stock.ticker;
      return `<tr><th scope="row" class="l"><button type="button" class="rotation-link" data-stock-index="${index}" aria-expanded="false" aria-controls="activeEtfStockDetail">${esc(name)}</button>
        <div class="code">${esc(stock.ticker)}</div></th>${changeCount(stock,name,index,"up")}${changeCount(stock,name,index,"down")}</tr>`;
    }).join("");
    stockFrame.hidden = !displayed.length;
    empty.hidden = Boolean(displayed.length);
    const label = direction === "up" ? "확대한" : "축소한";
    empty.textContent = comparisons.length < minimum ? "선택한 기간에 비교 가능한 ETF 자료가 부족합니다."
      : single.checked ? `수량을 ${label} 종목이 없습니다.`
      : `같은 종목의 수량을 ${label} ETF가 두 개 이상인 사례가 없습니다.`;
  }

  function movementCells(row) {
    const [label, tone] = kinds[row.kind];
    const color = row.delta > 0 ? "up" : row.delta < 0 ? "dn" : "mut";
    const delta = signedQuantity(row.delta);
    const trace = `${period}거래일 편입 수량 추이 · ${row.values.map(value => fN(value)+"주").join(" → ")}`;
    return `<td class="l"><span class="chip ${tone}">${label}</span></td>
      <td><span>${row.first ? fN(row.first) : "–"} → ${row.last ? fN(row.last) : "–"}</span><div class="${color}">${delta}주</div></td>
      <td class="${color}"><span class="active-etf-days"><span class="up">↑ ${row.up}일</span><span class="dn">↓ ${row.down}일</span></span>${sparkline(row.values,trace)}</td>`;
  }

  function drawFund(data, dates, selectedEnd) {
    const fund = data.funds.find(item => item.code === fundSelect.value);
    if (!fund) return;
    let end = selectedEnd, comparison = activeEtfComparison(fund, data, dates, end, period);
    const hasFuture = dates.slice(selectedEnd+1).some(day => data.issuerDays?.[day]?.[fund.code] || data.days?.[day]?.[fund.code]);
    while (!comparison && !hasFuture && end > period) comparison = activeEtfComparison(fund, data, dates, --end, period);
    if (!comparison) {
      status(`${context.date} 기준 ${fund.name}의 ${period}거래일 비교에 필요한 구성내역이 부족합니다.`);
      return;
    }
    const {sessions, source, rows: all} = comparison;
    const rows = typeSelect.value === "all" ? all : all.filter(row => row.kind === typeSelect.value);
    const stale = end === selectedEnd ? "" : `${context.date} 기준 비교 자료 부족 · `;
    meta.textContent = `${stale}${period}거래일 · ${sessions[0]} → ${sessions.at(-1)} · 변동 ${all.length}종목 · ${source}`;
    frame.hidden = !rows.length;
    empty.hidden = Boolean(rows.length);
    empty.textContent = all.length ? "이 유형의 변화가 없습니다." : "이 기간에 국내 주식의 편입 수량 변화가 없습니다.";
    table.innerHTML = rows.map(row => `<tr>
      <td class="l"><span class="nm">${stockLink(data.names[row.ticker],row.ticker)}</span><div class="code">${esc(row.ticker)}</div></td>
      ${movementCells(row)}</tr>`).join("");
    frame.scrollTop = 0;
  }

  stockRows.addEventListener("click", event => {
    const button = event.target.closest("button[data-stock-index]");
    if (!button) return;
    const reopening = button === selectedButton;
    closeStock();
    if (reopening) return;
    const stock = displayed[Number(button.dataset.stockIndex)];
    const side = button.dataset.side;
    const changes = side ? changesInDirection(stock, side) : stock.changes;
    const end = context.dates.indexOf(context.date);
    selectedButton = button;
    button.setAttribute("aria-expanded", "true");
    detailTitle.innerHTML = stockLink(window.KD_ACTIVE_ETF.names[stock.ticker],stock.ticker)
      + " · " + (side ? changeLabels[side] : "ETF별 편입 변화");
    detailMeta.textContent = `${context.dates[end-period]} → ${context.date} · ETF 1설정단위당`;
    find("#activeEtfStockDetailRows").innerHTML = changes.map(({row,fund,source}) =>
      `<tr><th scope="row" class="l">${esc(fund.name)}<div class="code">${esc(source)}</div></th>${movementCells(row)}</tr>`).join("");
    detail.hidden = false;
    detailTitle.focus({preventScroll:true});
    detail.scrollIntoView({block:"nearest"});
  });
  find("#activeEtfStockClose").addEventListener("click", () => {
    const button = selectedButton;
    closeStock();
    button?.focus();
  });
  single.addEventListener("change", draw);
  function bindChoice(group, setValue) {
    group.addEventListener("click", event => {
      const button = event.target.closest("button[data-value]");
      if (!button) return;
      setValue(button.dataset.value);
      for (const item of group.children) {
        item.classList.toggle("on", item === button);
        item.setAttribute("aria-pressed", String(item === button));
      }
      draw();
    });
  }
  bindChoice(find("#activeEtfView"), value => { view = value; });
  bindChoice(periodGroup, value => { period = Number(value); });
  bindChoice(find("#activeEtfDirection"), value => { direction = value; });
  fundSelect.addEventListener("change", draw);
  typeSelect.addEventListener("change", draw);
  return (date, dates, src) => {
    context = {date, dates, src};
    draw();
  };
}
