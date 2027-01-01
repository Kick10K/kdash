"use strict";

(() => {
  const find = id => document.getElementById("weekly-" + id);
  const levels = find("level");
  const parent = find("parent");
  const status = find("status");
  const direction = find("direction");
  const statuses = {up: ["정배열", "good"], mixed: ["혼조", ""], down: ["역배열", "bad"]};
  const directions = {improving: ["개선", "good"], steady: ["유지", ""], weakening: ["악화", "bad"]};
  const usd = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
  const showInteractive = createWeeklyChart(find, value => usd.format(value));
  const version = Date.now();
  let snapshot, selected, level = "sector";
  const collapsed = new Set();
  const dataPath = "data/us-weekly/";
  const holdingsPanel = find("holdings");
  const holdingsTable = find("holdings-table");
  const holdingsMore = find("holdings-more");
  const holdingsSource = find("holdings-source");
  const holdingsEtfiq = find("holdings-etfiq");
  const weightFormat = new Intl.NumberFormat("ko-KR", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const holdingsLimit = 10;
  let holdingsLoad, holdingsBook, holdingsTicker;
  let allHoldings = false;

  function node(tag, content, className) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (content != null) el.textContent = content;
    return el;
  }

  function badge(mapping, key, fallback) {
    const [label, color] = mapping[key] || [fallback, ""];
    return node("span", label, `badge ${color}`);
  }

  const signed = (value, digits = 0) => (value > 0 ? "+" : "") + value.toFixed(digits);
  const ageLabel = age => `${age.lowerBound ? "최소 " : ""}${age.days}거래일차`;

  function loadHoldings() {
    if (window.KD_WEEKLY_HOLDINGS) return Promise.resolve(window.KD_WEEKLY_HOLDINGS);
    if (!holdingsLoad) {
      holdingsLoad = new Promise((resolve, reject) => {
        const script = node("script");
        script.src = `${dataPath}holdings.js?v=${version}`;
        script.onload = () => { script.remove(); resolve(window.KD_WEEKLY_HOLDINGS); };
        script.onerror = () => { script.remove(); reject(); };
        document.head.append(script);
      }).catch(() => {
        holdingsLoad = undefined;
        return null;
      });
    }
    return holdingsLoad;
  }

  function renderHoldings() {
    const {positions} = holdingsBook;
    const match = positions.findIndex(isStockMatch);
    const shown = allHoldings ? positions : positions.slice(0, holdingsLimit);
    const rows = shown.map(([name, ticker, weight]) => {
      const row = node("tr"), security = node("td");
      security.append(usQuoteLink(name, ticker));
      if (ticker) {
        const code = node("div", null, "muted");
        code.append(usQuoteLink(ticker, ticker));
        security.append(code);
      }
      row.append(security, node("td", `${weightFormat.format(weight)}%`));
      return row;
    });
    find("holdings-rows").replaceChildren(...rows);
    holdingsTable.scrollTop = 0;
    holdingsTable.hidden = false;
    if (match >= 0 && rows[match]) {
      rows[match].classList.add("us-stock-hit");
      holdingsTable.scrollTop = rows[match].getBoundingClientRect().top - holdingsTable.getBoundingClientRect().top - 32;
    }
    holdingsMore.hidden = positions.length <= holdingsLimit;
    holdingsMore.textContent = allHoldings ? "상위 10개만" : `전체 ${positions.length}개 보기`;
    holdingsMore.setAttribute("aria-expanded", String(allHoldings));
  }

  async function showHoldings(fund) {
    holdingsTicker = fund.ticker;
    const title = find("holdings-title");
    title.textContent = `${fund.ticker} 구성종목`;
    const meta = find("holdings-meta");
    meta.textContent = "구성종목을 불러오는 중입니다.";
    allHoldings = false;
    holdingsTable.hidden = holdingsMore.hidden = holdingsSource.hidden = holdingsEtfiq.hidden = true;
    holdingsPanel.hidden = false;
    const books = await loadHoldings();
    if (holdingsTicker !== fund.ticker || holdingsPanel.hidden) return;
    holdingsBook = books?.[fund.ticker];
    if (!holdingsBook) {
      meta.textContent = "이 ETF의 구성종목 자료를 불러오지 못했습니다.";
      return;
    }
    const {date, positions, source, url, basis, etfiq} = holdingsBook;
    const basisLabel = {derived: "공시 보유자료로 비중 추정", filing: "SEC 정기 공시"}[basis];
    meta.textContent = [`보유 기준일 ${date}`, `${positions.length}개`, basisLabel].filter(Boolean).join(" · ");
    if (url) {
      holdingsSource.href = url;
      holdingsSource.textContent = source || "원자료";
      holdingsSource.hidden = false;
    }
    if (etfiq) {
      holdingsEtfiq.href = etfiq;
      holdingsEtfiq.hidden = false;
    }
    allHoldings = positions.findIndex(isStockMatch) >= holdingsLimit;
    renderHoldings();
  }

  function isStockMatch([name, ticker]) {
    return (ticker || name) === holdingsPanel.dataset.stock;
  }

  function openStockFund(ticker) {
    if (!snapshot) return;
    const representative = snapshot.funds.find(f => f.ticker === ticker || f.alternatives?.some(a => a.ticker === ticker));
    if (!representative) return;
    const fund = representative.ticker === ticker ? representative : representative.alternatives.find(a => a.ticker === ticker);
    parent.value = "";
    collapsed.clear();
    for (const input of find("screen").querySelectorAll("fieldset input")) input.checked = false;
    setLevel(["sector", "benchmark"].includes(representative.level) ? "sector" : "industry");
    showFund(representative, fund);
    showHoldings(fund);
    const button = find("rows").querySelector(`[data-ticker="${CSS.escape(representative.ticker)}"]`);
    button?.scrollIntoView({block:"center"});
    button?.focus({preventScroll:true});
  }
  document.addEventListener("us-stock-fund", event => openStockFund(event.detail));

  holdingsMore.addEventListener("click", () => {
    allHoldings = !allHoldings;
    renderHoldings();
  });
  find("holdings-close").addEventListener("click", () => {
    holdingsPanel.hidden = true;
    find("rows").querySelector('[aria-pressed="true"]')?.focus({preventScroll: true});
  });

  function showFund(representative, fund = representative) {
    selected = representative.ticker;
    for (const button of find("rows").querySelectorAll("button[data-ticker]")) {
      button.setAttribute("aria-pressed", String(button.dataset.ticker === selected));
    }
    const title = find("detail-title");
    title.textContent = `${fund.name} · ${fund.ticker}`;
    const exposure = [fund.issuer, fund.exposure];
    if (fund.related?.length) exposure.push(`관련 분야 ${fund.related.join(" · ")}`);
    find("exposure").textContent = exposure.filter(Boolean).join(" · ");
    find("exposure").hidden = !fund.exposure;
    const variants = find("variants");
    variants.hidden = !representative.alternatives?.length;
    if (!variants.hidden) {
      variants.replaceChildren(...[representative, ...representative.alternatives].map(item => {
        const label = item === representative ? `대표 ${item.ticker}` : `비교 ${item.ticker}`;
        const button = node("button", label);
        button.type = "button";
        button.setAttribute("aria-pressed", String(item === fund));
        button.addEventListener("click", () => {
          showFund(representative, item);
          showHoldings(item);
          variants.querySelector('[aria-pressed="true"]').focus({preventScroll: true});
        });
        return button;
      }));
    }
    const available = Boolean(fund.chart);
    find("chart-block").hidden = !available;
    find("unavailable").hidden = available;
    find("expand").hidden = !available;
    find("age").hidden = !fund.age;
    showInteractive(dataPath, fund, snapshot.date, version);
    if (fund.age) {
      const start = fund.age.lowerBound ? "확인 가능한 공세 시작" : "공세 시작";
      find("age").textContent = `${start} ${fund.age.start} ET · ${ageLabel(fund.age)}`;
    }
    find("detail-badges").replaceChildren(badge(statuses, fund.status, "자료 부족"),
      badge(directions, fund.direction, "비교 자료 부족"));
    find("detail-meta").textContent = available
      ? `${fund.from} ~ ${snapshot.date} ET · ${fund.chartWeeks}주 · USD`
      : `기준 주 ${snapshot.date} ET`;
    if (available) {
      const chart = find("chart");
      chart.alt = `${fund.ticker} 주간 캔들과 4·13·26·52주 단순이동평균선`;
      find("mobile-chart").srcset = `${dataPath}${fund.mobileChart}?v=${version}`;
      chart.src = `${dataPath}${fund.chart}?v=${version}`;
      find("expand").href = chart.src;
      const values = [["주간 종가", fund.close],
        ...snapshot.periods.map((period, i) => [`${period}주선`, fund.averages[i]])];
      find("means").replaceChildren(...values.map(([label, value]) => {
        const figure = node("div");
        figure.append(node("dt", label), node("dd", usd.format(value)));
        return figure;
      }));
      find("change").textContent = fund.direction
        ? `4주 전 대비 · 정배열 쌍 ${signed(fund.scoreChange)}개 · 4주선과 52주선 괴리율 ${signed(fund.gapChange, 2)}%p`
        : "4주 전 배열과 비교할 자료가 충분하지 않습니다.";
    } else {
      find("unavailable").textContent = fund.lastWeek
        ? `이 ETF의 마지막 완료 주는 ${fund.lastWeek}입니다. 기준 주 또는 52주 이력을 확인해야 차트를 표시합니다.`
        : "확인된 주봉 자료가 없습니다.";
    }
  }

  const isDetailed = fund => fund.level === "industry" || fund.level === "theme";
  const matchesSector = (fund, sector) => fund.sector === sector || fund.related?.includes(sector);

  function fundRow(fund, selectedSector) {
    const row = node("tr");
    row.className = "weekly-fund-row";
    const symbol = node("td"), alignment = node("td"), trend = node("td");
    const button = node("button", null, "fund-link weekly-fund");
    button.type = "button";
    button.dataset.ticker = fund.ticker;
    button.setAttribute("aria-controls", "weekly-detail weekly-holdings");
    button.setAttribute("aria-pressed", String(fund.ticker === selected));
    button.append(node("b", fund.name, "fund-name"), " ", node("span", fund.ticker, "ticker"));
    symbol.append(button);
    if (fund.level === "theme") {
      const info = [fund.exposure];
      if (selectedSector && fund.sector !== selectedSector) info.push(`주 분류 ${fund.sector}`);
      symbol.append(node("div", info.filter(Boolean).join(" · "), "muted"));
    }
    if (fund.level === "sector" && snapshot.funds.some(item => isDetailed(item) && matchesSector(item, fund.sector))) {
      const expand = node("button", "세부 업종·테마 ▸", "weekly-drill");
      expand.type = "button";
      expand.setAttribute("aria-label", `${fund.name} 세부 업종·테마 보기`);
      expand.addEventListener("click", event => {
        event.stopPropagation();
        parent.value = fund.sector;
        collapsed.delete(fund.sector);
        setLevel("industry");
        parent.focus();
      });
      symbol.append(expand);
    }
    alignment.append(badge(statuses, fund.status, "자료 부족"));
    if (fund.age) alignment.append(node("div", `공세 ${ageLabel(fund.age)}`, "muted"));
    else if (fund.score != null) alignment.append(node("div", `${fund.score}/6쌍`, "muted"));
    trend.append(badge(directions, fund.direction, "–"));
    if (fund.direction) trend.append(node("div", fund.scoreChange
      ? `${signed(fund.scoreChange)}쌍` : `${signed(fund.gapChange, 2)}%p`, "muted"));
    row.append(symbol, alignment, trend);
    row.addEventListener("click", () => {
      showFund(fund);
      showHoldings(fund);
    });
    return row;
  }

  function groupRows(sector, visible, gaps) {
    const closed = collapsed.has(sector);
    const header = node("tr", null, "weekly-group");
    const cell = node("td");
    cell.colSpan = 3;
    const toggle = node("button", `${closed ? "▸" : "▾"} ${sector}`, "weekly-group-toggle");
    toggle.type = "button";
    toggle.dataset.sector = sector;
    toggle.setAttribute("aria-expanded", String(!closed));
    toggle.addEventListener("click", () => {
      if (closed) collapsed.delete(sector);
      else collapsed.add(sector);
      render();
      [...find("rows").querySelectorAll("[data-sector]")].find(item => item.dataset.sector === sector)?.focus();
    });
    cell.append(toggle);
    header.append(cell);
    if (closed) return [header];
    return [header, ...visible.map(fund => fundRow(fund, parent.value)), ...gaps.map(([, name]) => {
      const row = node("tr", null, "weekly-gap");
      const cell = node("td");
      cell.colSpan = 3;
      cell.append(node("span", name), node("span", "전용 ETF 미확인", "muted"));
      row.append(cell);
      return row;
    })];
  }

  function render() {
    const checked = root => new Set([...root.querySelectorAll("input:checked")].map(input => input.value));
    const arrays = checked(status), directionsSelected = checked(direction);
    const detailed = level === "industry";
    const visible = snapshot.funds.filter(fund =>
      (detailed ? isDetailed(fund) : ["sector", "benchmark"].includes(fund.level)) &&
      (!detailed || !parent.value || matchesSector(fund, parent.value)) &&
      (!arrays.size || arrays.has(fund.status)) &&
      (!directionsSelected.size || directionsSelected.has(fund.direction)));
    const gaps = detailed && !arrays.size && !directionsSelected.size ? snapshot.coverageGaps || [] : [];
    const rows = detailed
      ? Array.from(parent.options).filter(option => option.value && (!parent.value || parent.value === option.value))
        .flatMap(({value}) => {
          const funds = parent.value ? visible : visible.filter(fund => fund.sector === value);
          const missing = gaps.filter(([sector]) => sector === value);
          return funds.length || missing.length ? groupRows(value, funds, missing) : [];
        })
      : visible.map(fund => fundRow(fund));
    find("count").textContent = `${visible.length}개 · 정배열 ${visible.filter(f => f.status === "up").length} · 개선 ${visible.filter(f => f.direction === "improving").length}`;
    find("table").hidden = !rows.length;
    find("empty").hidden = Boolean(rows.length);
    find("rows").replaceChildren(...rows);
  }

  function setLevel(value) {
    level = value;
    parent.hidden = level !== "industry";
    for (const item of levels.children) item.setAttribute("aria-pressed", String(item.dataset.value === level));
    render();
  }
  levels.addEventListener("click", event => {
    const button = event.target.closest("button[data-value]");
    if (snapshot && button) setLevel(button.dataset.value);
  });
  parent.addEventListener("change", () => {
    if (snapshot) {
      collapsed.delete(parent.value);
      render();
    }
  });
  for (const select of [status, direction]) {
    select.addEventListener("change", () => { if (snapshot) render(); });
  }
  function loadSnapshot() {
    const script = node("script");
    script.src = `${dataPath}snapshot.js?v=${version}`;
    script.onerror = () => {
      find("date").textContent = "미국 업종 ETF 주봉 자료를 불러오지 못했습니다.";
    };
    script.onload = () => {
      snapshot = window.KD_US_WEEKLY;
      if (!snapshot?.funds.length) return script.onerror();
      const industryParents = new Set(snapshot.funds.filter(isDetailed).flatMap(f => [f.sector, ...(f.related || [])]));
      for (const [sector] of snapshot.coverageGaps || []) industryParents.add(sector);
      for (const fund of snapshot.funds) {
        if (fund.level === "sector" && industryParents.has(fund.sector)) parent.add(new Option(fund.sector, fund.sector));
      }
      const waiting = snapshot.date !== snapshot.lastCompletedWeek
        ? ` · ${snapshot.lastCompletedWeek} 주봉 수신 대기` : "";
      const available = snapshot.funds.filter(f => f.status).length;
      find("date").textContent = `${snapshot.date} 미국 주간 마감(ET) · ${available}/${snapshot.funds.length}개 배열 판정${waiting}`;
      showFund(snapshot.funds.find(f => f.ticker === "SPY") || snapshot.funds[0]);
      render();
      find("screen").hidden = false;
    };
    document.head.append(script);
  }
  loadSnapshot();
})();
