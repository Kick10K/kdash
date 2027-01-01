"use strict";

function createSectorRankHistory({loadScript, mk, css, fP, fN, esc, stockLink, etfHoldings, weeklyPoints = 52, extendedFrom, maxSelections = 4, defaultToTopFive = false}) {
  const get = id => document.getElementById("sectorRanks" + id);
  const root = get("");
  const colors = ["#bf4665", "#198577", "#7660bb", "#b5691c", "#347ac9"].slice(0, maxSelections);
  const dateLabel = day => day.slice(2).replaceAll("-", ".");
  const sizeLimit = {month: 37, week: weeklyPoints, day: 25};
  const minSessions = [20, 5, 20, 0, 0, 0, 0];
  const periods = {
    3: {index: 7, base: "m1", name: "월간 수익률"},
    4: {index: 8, base: "m3", name: "3개월 누적 수익률"},
    6: {index: 10, base: "m2", name: "2개월 누적 수익률"},
  };
  const selections = {middle: new Map(), major: new Map(), industry: new Map()};
  let level = "middle", selected = selections.middle;
  let history, downloaded, source, asOf, provisional, inspected, columns = [], displayed = false;
  let monthEnds = new Set(), leadershipMonths = [];
  let momentumColumns = [], momentumCandidates = [];
  let renderedRevision;
  let pinnedPoint, hoverPoint, highlightedPoint, rankChart;
  const initializedLevels = new Set();
  const memberFiles = new Map();
  let memberSelection, memberRequest;
  const memberDialog = get("MembersDialog");
  const yearControl = get("Year");
  let extendedLoading, dateRequest = 0;
  const sortedHistory = data => Object.fromEntries(Object.entries(data).sort(([a], [b]) => a.localeCompare(b)));
  const canExtend = () => extendedFrom && source === "data/";

  function loadMemberFile(file) {
    if (!memberFiles.has(file)) memberFiles.set(file, loadScript(source + "rank-members/" + file).catch(error => {
      memberFiles.delete(file);
      throw error;
    }));
    return memberFiles.get(file);
  }

  async function showMembers(selection = memberSelection) {
    if (!selection) return;
    const {column, name, mode, group, ticker} = selection;
    const {base, day, revision} = column;
    const request = memberRequest = {};
    const meta = get("MembersMeta"), body = get("MembersBody");
    get("MembersTitle").textContent = name + " 구성 종목·비중";
    get("MembersNote").textContent = etfHoldings ? "선택한 ETF의 최근 공개 비중입니다." : mode === 0
      ? "종합 순위에는 여러 기간이 반영됩니다. 아래 비중은 20거래일 수익률 기준입니다."
      : "기간 시작일의 시가총액을 비중으로 사용합니다.";
    meta.textContent = "구성 종목을 불러오는 중입니다.";
    body.replaceChildren();
    memberDialog.showModal();

    try {
      if (etfHoldings) {
        get("MembersTitle").textContent = name + " · " + ticker + " 구성 종목";
        const fund = await etfHoldings(ticker);
        if (memberRequest !== request || !memberDialog.open) return;
        if (!fund?.positions?.length) throw new Error("Missing ETF holdings");
        meta.textContent = [fund.date, fund.source, fund.positions.length + "개 공개 보유 항목"].filter(Boolean).join(" · ");
        body.innerHTML = [...fund.positions].sort((a, b) => b[2] - a[2]).map(([label, code, weight], i) =>
          '<tr><td class="c">' + (i + 1) + '</td><td class="l">' + stockLink(label, code) +
          (code ? '<div class="code">' + stockLink(code, code) + '</div>' : '') +
          '</td><td><strong>' + fP(weight, 2, false) + '</strong></td></tr>'
        ).join("");
        return;
      }
      const startMonth = base.slice(0, 7), endMonth = day.slice(0, 7);
      await Promise.all([...new Set(["catalog-" + revision, startMonth, endMonth])].map(
        key => loadMemberFile(key + ".js")
      ));
      if (memberRequest !== request || !memberDialog.open) return;
      const catalog = window.KD_RANK_MEMBER_CATALOGS?.[revision];
      const months = window.KD_RANK_MEMBER_MONTHS;
      const start = months?.[startMonth]?.[base]?.[revision];
      const end = months?.[endMonth]?.[day]?.[revision];
      const indices = catalog?.groups?.[group]?.[name];
      if (!indices || !start || !end) throw new Error("Missing rank member history");
      const rows = indices.filter(i => start[i] > 0 && Number.isFinite(end[i]))
        .sort((a, b) => start[b] - start[a] || a - b);
      if (rows.length < 2) throw new Error("Insufficient ranked members");
      const total = rows.reduce((sum, i) => sum + start[i], 0);
      meta.textContent = base + " → " + day + " · " + rows.length + "종목 · 시작일 시총 합계 " + fN(total, 1) + "억원";
      body.innerHTML = rows.map((i, rank) => {
        const [ticker, name] = catalog.stocks[i];
        return '<tr><td class="c">' + (rank + 1) +
          '</td><td class="l"><div class="nm">' + stockLink(name, ticker) + '</div><div class="code">' + esc(ticker) +
          '</div></td><td>' + fN(start[i], 1) + '</td><td><strong>' + fP(start[i] / total * 100, 2, false) +
          '</strong></td></tr>';
      }).join("");
    } catch {
      if (memberRequest === request && memberDialog.open) meta.textContent = etfHoldings ? "이 ETF의 공개 구성 종목 자료가 없습니다." : "선택한 구간의 구성 종목 자료를 불러오지 못했습니다.";
    }
  }

  get("MembersOpen").addEventListener("click", () => showMembers());
  const levelRows = snapshot => (level === "major" ? snapshot[3] : level === "industry" ? snapshot[6] : snapshot[2]) || [];

  function periodKey(day, interval) {
    if (interval === "day") return day;
    if (interval === "month") return day.slice(0, 7);
    const monday = new Date(day);
    monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
    return monday.toISOString().slice(0, 10);
  }

  function labelWeekColumns() {
    const last = columns.at(-1);
    if (!last) return;
    const key = periodKey(last.day, "week");
    const scheduledEnd = window.KD_CFG?.rank_week_end;
    const currentWeek = scheduledEnd && periodKey(scheduledEnd, "week") === key;
    const observedEnd = Object.keys(history).findLast(day => periodKey(day, "week") === key);
    const weekEnd = currentWeek ? scheduledEnd : observedEnd;
    const liveProvisional = provisional && last.day === asOf;
    const isFinal = last.day === weekEnd && !liveProvisional;
    const weekday = "일월화수목금토"[new Date(last.day).getUTCDay()];
    last.weekLabel = isFinal ? (currentWeek ? "이번 주 확정" : "주간 확정")
      : currentWeek ? "이번 주 · " + weekday : weekday + "요일 기준";
    last.weekNote = isFinal ? last.weekLabel
      : (currentWeek ? "이번 주 " : "") + weekday + "요일 " + (liveProvisional ? "잠정치" : "기준");
  }

  function rankColumn(day, snapshot, mode) {
    const period = periods[mode];
    const values = levelRows(snapshot).map(row => {
      const [name, original, market, r5, ex5, r20, ex20] = row;
      return {name, original, market, ticker: row[11], periodReturn: period && row[period.index],
        absolute: mode === 1 ? r5 : r20, excess: mode === 1 ? ex5 : ex20};
    });
    const sortValue = period ? "periodReturn" : mode === 0 ? "original" : "excess";
    const order = mode === 0 ? 1 : -1;
    const ranked = values.filter(row => Number.isFinite(row[sortValue]))
      .sort((a, b) => order * (a[sortValue] - b[sortValue]) || a.name.localeCompare(b.name, "ko"));
    ranked.forEach((row, i) => { row.rank = i + 1; });
    const base = period ? snapshot[5]?.[period.base] || (mode === 3 ? snapshot[4] : undefined)
      : snapshot[5]?.[mode === 1 ? "5" : "20"];
    return {day, base, previousMonthClose: snapshot[4], revision: snapshot[1],
      ranked, lookup: new Map(ranked.map(row => [row.name, row]))};
  }

  function select(name, toggle = false) {
    if (toggle && selected.has(name)) {
      selected.delete(name);
      if (inspected?.name === name) inspected = undefined;
    } else if (!selected.has(name)) {
      if (selected.size === colors.length) {
        const removed = selected.keys().next().value;
        selected.delete(removed);
        if (inspected?.name === removed) inspected = undefined;
      }
      selected.set(name, colors.find(color => ![...selected.values()].includes(color)));
    }
  }

  function colorStyle(name) {
    const color = selected.get(name);
    return color ? ' class="rank-tracked" style="--rank-color:' + color + '"' : "";
  }

  function moves() {
    const latest = columns.at(-1), recent = columns.slice(-5);
    const previous = columns.at(-3);
    const earlier = previous?.revision === latest.revision ? previous : undefined;
    const top = latest.ranked.slice(0, 5).map(row => ({
      ...row, label: row.rank + "위 · " + recent.filter(column => column.lookup.get(row.name)?.rank <= 5).length + "/" + recent.length + "회",
    }));
    const across = earlier ? latest.ranked.flatMap(row => {
      const previous = earlier.lookup.get(row.name);
      return previous ? [{...row, prev: previous.rank, delta: previous.rank - row.rank,
        label: previous.rank + "위 → " + row.rank + "위"}] : [];
    }) : [];
    const rose = across.filter(row => row.prev > earlier.ranked.length * .75 && row.delta >= 5)
      .sort((a, b) => b.delta - a.delta).slice(0, 5);
    const fell = across.filter(row => row.prev <= 5 && row.rank > 5)
      .sort((a, b) => a.delta - b.delta).slice(0, 5);
    return {latest, recent, earlier, top, rose, fell};
  }

  function renderMomentum() {
    const control = get("MomentumWeeks");
    if (!control) return;
    const lengths = control.value === "auto" ? [3, 4, 5, 6] : [Number(control.value)];
    const latest = momentumColumns.at(-1);
    const candidates = new Map();
    const windows = lengths.map(weeks => momentumColumns.slice(-weeks - 1))
      .filter((path, i) => path.length === lengths[i] + 1 &&
        path.every(column => column.revision === latest.revision) &&
        (Date.parse(periodKey(latest.day, "week")) - Date.parse(periodKey(path[0].day, "week"))) === lengths[i] * 604800000);
    for (const path of windows) {
      const first = path[0], count = latest.ranked.length;
      for (const row of latest.ranked) {
        const ranks = path.map(column => column.lookup.get(row.name)?.rank);
        if (ranks.some(rank => rank === undefined)) continue;
        const start = ranks[0], gain = start - row.rank;
        const up = ranks.slice(1).filter((rank, index) => rank < ranks[index]).length;
        const down = ranks.slice(1).filter((rank, index) => rank > ranks[index]).length;
        if (start <= first.ranked.length / 3 || gain < Math.max(2, Math.ceil(count * .2)) ||
            up < 2 || up <= down || row.rank - Math.min(...ranks) > Math.max(1, Math.floor(count * .1))) continue;
        const previous = candidates.get(row.name);
        if (!previous || gain > previous.gain) {
          candidates.set(row.name, {name: row.name, startDay: first.day, ranks, gain, up, rank: row.rank});
        }
      }
    }
    momentumCandidates = [...candidates.values()].sort((a, b) => a.rank - b.rank || b.gain - a.gain);
    get("MomentumMeta").textContent = latest
      ? latest.day + " 기준 · " + (periods[get("Mode").value]?.name || get("Mode").selectedOptions[0].textContent) + " · " + momentumCandidates.length + "개 섹터 추적"
      : "주간 순위 자료 부족";
    get("MomentumRows").innerHTML = momentumCandidates.length ? momentumCandidates.map(row => {
      const canOpen = source === "data/" && latest.base && /^[a-f0-9]{64}$/.test(latest.revision);
      return '<tr><td><button type="button" data-sector="' + esc(row.name) + '"' + colorStyle(row.name) + '>' +
      esc(row.name) + '</button> <button type="button" class="rank-momentum-members" data-momentum-members="' +
      esc(row.name) + '" aria-haspopup="dialog" aria-controls="sectorRanksMembersDialog"' +
      (canOpen ? '' : ' disabled') + '>구성 종목</button></td><td>' + dateLabel(row.startDay) + '</td><td>' +
      row.ranks.join(" → ") + '위</td><td><strong>+' + row.gain + '계단</strong></td><td>' +
      row.up + '/' + (row.ranks.length - 1) + '주</td><td><strong>' + row.rank + '위</strong></td></tr>';
    }).join("") : '<tr><td colspan="6" class="sub">' +
      (windows.length ? "조건에 해당하는 섹터 없음" : "같은 분류 기준의 연속 주간 자료 부족") + '</td></tr>';
    get("MomentumChart").disabled = !momentumCandidates.length;
  }

  function leadershipSummary() {
    const [first, previous, last] = leadershipMonths;
    const empty = {entries: [], leaders: [], exits: []};
    if (!last || last.previousMonthClose !== previous.day || previous.previousMonthClose !== first.day ||
        leadershipMonths.some(column => column.revision !== last.revision)) return empty;

    const thresholds = leadershipMonths.map(column => Math.ceil(column.ranked.length / 4));
    const paths = last.ranked.flatMap(row => {
      const ranks = leadershipMonths.map(column => column.lookup.get(row.name)?.rank);
      if (ranks.some(rank => rank === undefined)) return [];
      const inTop = ranks.map((rank, index) => rank <= thresholds[index]);
      return [{...row, day: last.day, inTop, label: ranks.join(" → ") + "위"}];
    });
    const leaders = paths.filter(({inTop}) => inTop[1] && inTop[2])
      .sort((a, b) => Number(b.inTop[0]) - Number(a.inTop[0]) || a.rank - b.rank);
    const entries = paths.filter(({inTop}) => !inTop[1] && inTop[2]);
    const exits = paths.filter(({inTop}) => inTop[0] && inTop[1] && !inTop[2])
      .sort((a, b) => b.rank - a.rank);
    return {entries, leaders, exits,
      note: leadershipMonths.map(column => column.day.slice(0, 7)).join(" → ") +
        " · 월말 상위 25% 기준 · 각 섹터의 월별 순위"};
  }

  function summaries({latest, recent, earlier, top, rose, fell}) {
    const monthly = get("Interval").value === "month" && Boolean(periods[get("Mode").value]);
    let groups;
    if (monthly) {
      const {entries, leaders, exits, note} = leadershipSummary();
      const insufficient = "같은 분류로 계산한 완료 월 3개가 필요합니다.";
      get("Comparison").textContent = note || insufficient;
      groups = [
        ["Rise", "상위권 진입", entries, "이번 달 상위 25%에 진입한 섹터 없음"],
        ["Top", "주도 지속", leaders, "2개월 연속 상위 25% 섹터 없음"],
        ["Fall", "상위권 이탈", exits, "2개월 연속 상위권에 있다가 벗어난 섹터 없음"],
      ];
      if (!note) groups = groups.map(([id, title, rows]) => [id, title, rows, "비교할 월 부족"]);
    } else {
      get("Comparison").textContent = earlier
        ? dateLabel(earlier.day) + " → " + dateLabel(latest.day) + " · 상위 5위 빈도는 최근 " + recent.length + "개 시점"
        : "";
      groups = [
        ["Rise", "하위권 반등", rose, earlier ? "하위 25%에서 5계단 이상 오른 섹터 없음" : "비교할 시점 부족"],
        ["Top", "상위 5위 점유", top, "순위 자료 없음"],
        ["Fall", "상위권 이탈", fell, earlier ? "5위권을 벗어난 섹터 없음" : "비교할 시점 부족"],
      ];
    }
    for (const [id, title, rows, empty] of groups) {
      get(id + "Title").textContent = title;
      get(id).innerHTML = rows.length ? rows.slice(0, 5).map(row =>
        '<li><button type="button" data-sector="' + esc(row.name) + '"' +
        (row.day ? ' data-day="' + row.day + '"' : "") + colorStyle(row.name) +
        '><strong>' + esc(row.name) + '</strong><span>' + esc(row.label) + '</span></button></li>'
      ).join("") : '<li class="sub">' + esc(empty) + '</li>';
    }
  }

  function details() {
    const columnIndex = columns.findIndex(column => column.day === inspected?.day);
    const column = columns[columnIndex] || columns.at(-1);
    const row = column?.lookup.get(inspected?.name);
    const table = get("Table");
    const previousButton = table.querySelector('[aria-pressed="true"]');
    const activeButton = row && columnIndex >= 0
      ? table.rows[row.rank]?.cells[columnIndex + 1]?.querySelector("button") : undefined;
    if (previousButton && previousButton !== activeButton) previousButton.setAttribute("aria-pressed", "false");
    activeButton?.setAttribute("aria-pressed", "true");
    const target = get("Detail");
    const detailRow = get("DetailRow"), membersOpen = get("MembersOpen");
    const mode = Number(get("Mode").value);
    memberSelection = row && (etfHoldings ? row.ticker : source === "data/" && column.base && /^[a-f0-9]{64}$/.test(column.revision))
      ? {column, name: row.name, mode, group: level, ticker: row.ticker} : undefined;
    detailRow.hidden = !row;
    membersOpen.hidden = !memberSelection;
    if (!row) {
      target.textContent = "";
      return;
    }
    const prior = columns[columnIndex - 1]?.lookup.get(row.name);
    const delta = prior ? " · 직전 " + prior.rank + "위 → " + row.rank + "위" : "";
    const period = periods[mode];
    const metric = period
      ? column.base + " → " + column.day + " · " + period.name + " " + fP(row.periodReturn)
      : (column.base ? column.base + " → " + column.day + " · " : "") +
        (mode === 1 ? "5" : "20") + "거래일 섹터 수익률 " + fP(row.absolute) +
        " · " + (row.market === "SPY" ? "SPY" : row.market === "KOSPI" ? "코스피" : "코스닥") + " 대비 " +
        (row.excess == null ? "–" : fP(row.excess).replace("%", "%p"));
    target.textContent = column.day + " · " + row.name + (row.ticker ? " · " + row.ticker : "") + " " + row.rank + "위 / " + column.ranked.length + "개" +
      delta + " · " + metric;
  }

  function visiblePoint() {
    return hoverPoint || pinnedPoint;
  }

  function revealTable(index, rowIndex) {
    const viewport = get("Viewport"), table = get("Table");
    const head = table.rows[0].cells[index + 1];
    const viewportRect = viewport.getBoundingClientRect();
    const cellRect = head.getBoundingClientRect();
    const visibleLeft = viewportRect.left + table.rows[0].cells[0].offsetWidth;
    const visibleRight = viewportRect.left + viewport.clientWidth;
    if (cellRect.left < visibleLeft) viewport.scrollLeft -= visibleLeft - cellRect.left;
    else if (cellRect.right > visibleRight) viewport.scrollLeft += cellRect.right - visibleRight;
    if (rowIndex === undefined) return;
    const row = table.rows[rowIndex];
    const rowRect = row?.getBoundingClientRect();
    if (!rowRect) return;
    const visibleTop = viewportRect.top + head.offsetHeight;
    const visibleBottom = viewportRect.top + viewport.clientHeight;
    if (rowRect.top < visibleTop) viewport.scrollTop -= visibleTop - rowRect.top;
    else if (rowRect.bottom > visibleBottom) viewport.scrollTop += rowRect.bottom - visibleBottom;
  }

  function syncPoint(reveal = false, revealRank = false) {
    const point = visiblePoint();
    const index = columns.findIndex(column => column.day === point?.day);
    const table = get("Table");
    const column = columns[index];
    const row = column?.lookup.get(point?.name);
    const key = index < 0 ? "" : index + ":" + (row?.rank || "");
    if (key !== highlightedPoint) {
      for (const cell of table.querySelectorAll(".rank-active-date,.rank-active-cell,.rank-active-series"))
        cell.classList.remove("rank-active-date", "rank-active-cell", "rank-active-series");
      if (column) {
        for (const line of table.rows) line.cells[index + 1]?.classList.add("rank-active-date");
        for (const name of selected.keys()) {
          const rank = column.lookup.get(name)?.rank;
          if (rank) table.rows[rank]?.cells[index + 1]?.classList.add("rank-active-series");
        }
        if (row) table.rows[row.rank]?.cells[index + 1]?.classList.add("rank-active-cell");
      }
      highlightedPoint = key;
      const sync = get("SyncDate");
      sync.textContent = column ? column.day + (row ? " · " + row.name + " " + row.rank + "위" : "") : "";
      rankChart?.draw();
    }
    if (column && reveal) revealTable(index, revealRank ? row?.rank : undefined);
  }

  function chartPoint(event, chart, name) {
    const index = chart.scales.x.getValueForPixel(event.x);
    return columns[index] ? {day: columns[index].day, name} : undefined;
  }

  const tableViewport = get("Viewport");
  const chartViewport = get("ChartViewport");
  const chartContent = get("ChartContent");
  const rankWidth = () => get("Table").rows[0]?.cells[0].offsetWidth || 42;

  function fitChart() {
    if (!columns.length || !tableViewport.clientWidth) return;
    chartViewport.style.width = tableViewport.clientWidth + "px";
    chartContent.style.width = get("Table").offsetWidth + "px";
    chartViewport.scrollLeft = tableViewport.scrollLeft;
  }

  function syncHorizontal(source, target) {
    if (target.clientWidth && Math.abs(target.scrollLeft - source.scrollLeft) >= 1)
      target.scrollLeft = source.scrollLeft;
  }
  tableViewport.addEventListener("scroll", () => syncHorizontal(tableViewport, chartViewport), {passive:true});
  chartViewport.addEventListener("scroll", () => syncHorizontal(chartViewport, tableViewport), {passive:true});
  new ResizeObserver(fitChart).observe(tableViewport);

  const rankCursor = {
    id: "sectorRankCursor",
    afterLayout(chart) {
      const axis = get("ChartAxis"), scale = chart.scales.y;
      axis.style.width = rankWidth() + "px";
      axis.replaceChildren(...scale.ticks.map(({value}) => {
        const label = document.createElement("span");
        label.textContent = value + "위";
        label.style.top = scale.getPixelForValue(value) + "px";
        return label;
      }));
    },
    afterDatasetsDraw(chart) {
      const point = visiblePoint();
      const index = columns.findIndex(column => column.day === point?.day);
      if (index < 0) return;
      const {ctx, chartArea, scales} = chart;
      const x = scales.x.getPixelForValue(index);
      ctx.save();
      ctx.strokeStyle = css("--accent");
      ctx.lineWidth = 1.5;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(x, chartArea.top);
      ctx.lineTo(x, chartArea.bottom);
      ctx.stroke();
      ctx.setLineDash([]);
      chart.data.datasets.forEach(dataset => {
        if (point.name && point.name !== dataset.label) return;
        const y = scales.y.getPixelForValue(dataset.data[index]);
        if (dataset.data[index] == null || !Number.isFinite(y)) return;
        ctx.beginPath();
        ctx.arc(x, y, 5, 0, 2 * Math.PI);
        ctx.fillStyle = dataset.borderColor;
        ctx.fill();
        ctx.strokeStyle = css("--panel");
        ctx.stroke();
      });
      ctx.restore();
    },
    afterEvent(_chart, args) {
      if (args.event.type !== "mouseout" && args.inChartArea) return;
      if (!hoverPoint || args.replay) return;
      hoverPoint = undefined;
      syncPoint();
    },
  };

  function rateChange(current, previous) {
    if (!Number.isFinite(current) || !Number.isFinite(previous)) return "";
    const delta = Number((current - previous).toFixed(2));
    const direction = delta > 0 ? "rise" : delta < 0 ? "fall" : "flat";
    const label = "(" + fP(delta).replace("%", "%p") + ")";
    return '<small class="rank-monthly-rate rank-change-' + direction +
      '" aria-label="직전 열 대비 ' + esc(label) + '">' + esc(label) + '</small>';
  }

  function renderSelection(summary = moves()) {
    const maxRank = Math.max(...columns.map(column => column.ranked.length));
    get("Selections").innerHTML = [...selected].map(([name]) =>
      '<button type="button" class="rank-tracked ib" style="--rank-color:' + selected.get(name) +
      '" data-remove="' + esc(name) + '" aria-label="' + esc(name + " 경로 제거") + '">' + esc(name) + " ×</button>"
    ).join("");
    const table = get("Table");
    const periodMode = Boolean(periods[get("Mode").value]);
    table.style.width = "calc(var(--rank-index-width) + " + columns.length + " * var(--rank-date-width))";
    table.innerHTML = '<colgroup><col class="rank-fixed-col">' + '<col>'.repeat(columns.length) +
      '</colgroup><thead><tr><th scope="col">순위</th>' +
      columns.map(column => {
        const note = column.weekNote ? ' · ' + column.weekNote : "";
        const label = column.weekLabel ? '<small class="rank-week-label">' + column.weekLabel + '</small>' : "";
        return '<th scope="col"><button type="button" data-rank-day="' + column.day +
          '" aria-label="차트에서 ' + column.day + ' 표시' + note + '" title="' + column.day + note + '">' +
          dateLabel(column.day) + label + '</button></th>';
      }).join("") +
      '</tr></thead><tbody>' + Array.from({length: maxRank}, (_, i) =>
        '<tr' + (i < 5 ? ' class="rank-top"' : '') + '><th scope="row">' + (i + 1) + '위</th>' +
        columns.map((column, index) => {
          const row = column.ranked[i];
          if (!row) return "<td>–</td>";
          const active = inspected?.day === column.day && inspected.name === row.name;
          const rate = periodMode ? fP(row.periodReturn) : etfHoldings ? fP(row.excess).replace("%", "%p") : "";
          const ticker = row.ticker ? '<small class="rank-monthly-rate">' + esc(row.ticker) + '</small>' : "";
          const value = rate ? '<small class="rank-monthly-rate">' + esc(rate) + '</small>' : "";
          const previous = columns[index - 1]?.lookup.get(row.name);
          const change = periodMode ? rateChange(row.periodReturn, previous?.periodReturn)
            : etfHoldings ? rateChange(row.excess, previous?.excess) : "";
          return '<td' + colorStyle(row.name) + '><button type="button" data-sector="' + esc(row.name) +
            '" data-ticker="' + esc(row.ticker || "") + '" data-day="' + column.day + '" aria-pressed="' + active + '" aria-label="' +
            esc(column.day + " " + row.rank + "위 " + row.name + (rate ? " " + rate : "")) + '">' +
            esc(row.name) + ticker + value + change + '</button></td>';
        }).join("") + '</tr>'
      ).join("") + '</tbody>';
    get("ChartFrame").hidden = !window.Chart || !selected.size || columns.length < 2;
    fitChart();
    if (window.Chart) {
      const lastRank = Math.max(2, maxRank);
      const rankPadding = (lastRank - 1) * 0.06;
      mk("sectorRanksChart", {type: "line", plugins: [rankCursor], data: {
        labels: columns.map(column => dateLabel(column.day)),
        datasets: [...selected].map(([name, color]) => ({
          label: name, data: columns.map(column => column.lookup.get(name)?.rank ?? null),
          borderColor: color, backgroundColor: color, pointRadius: columns.length > 20 ? 2 : 3,
          borderWidth: 2, pointHitRadius: 7, spanGaps: false,
        })),
      }, options: {responsive: true, maintainAspectRatio: false, animation: false,
        devicePixelRatio: Math.min(2, window.devicePixelRatio || 1, 16000 / Math.max(1, table.offsetWidth)),
        interaction: {mode: "index", intersect: false},
        layout: {autoPadding: false, padding: {top: 9}},
        onHover(event, _active, chart) {
          const point = chartPoint(event, chart);
          if (!point || (point.day === hoverPoint?.day && !hoverPoint.name)) return;
          hoverPoint = point;
          syncPoint();
        },
        onClick(event, _active, chart) {
          const hits = chart.getElementsAtEventForMode(event, "nearest", {intersect: true}, false);
          const name = hits.length ? chart.data.datasets[hits[0].datasetIndex].label : undefined;
          const point = chartPoint(event, chart, name);
          if (!point) return;
          pinnedPoint = point;
          hoverPoint = undefined;
          inspected = name ? point : undefined;
          syncPoint(true, true);
          details();
        },
        plugins: {legend: {display: false}, tooltip: {callbacks: {label: item => item.dataset.label + " " + item.raw + "위"}}},
        scales: {x: {offset: true, grid: {display: false}, ticks: {autoSkip: false, maxRotation: 0, color: css("--muted")}},
          y: {reverse: true, min: 1 - rankPadding, max: lastRank + rankPadding,
            grid: {color: css("--line"), drawTicks: false},
            afterBuildTicks(scale) {
              scale.ticks = [{value: lastRank},
                ...scale.ticks.filter(tick => tick.value > 1 && tick.value < lastRank), {value: 1}]
                .sort((a, b) => b.value - a.value);
            },
            afterFit: scale => { scale.width = rankWidth(); },
            ticks: {display: false, precision: 0, maxTicksLimit: 10}}},
      }});
      rankChart = window.Chart.getChart(get("Chart"));
    }
    highlightedPoint = undefined;
    syncPoint();
    summaries(summary);
    renderMomentum();
    details();
  }

  function render() {
    if (!history || !asOf) return;
    const interval = get("Interval").value, mode = Number(get("Mode").value);
    const industryButton = get("Level").querySelector('[data-level="industry"]');
    if (industryButton) {
      const cutoff = get("Date").value || asOf;
      const snapshot = Object.entries(history).findLast(([day]) => day <= cutoff)?.[1];
      industryButton.disabled = !snapshot?.[6]?.length;
      if (industryButton.disabled && level === "industry") {
        level = "middle";
        selected = selections.middle;
        for (const button of get("Level").children) {
          const active = button.dataset.level === level;
          button.classList.toggle("on",active);
          button.setAttribute("aria-pressed",String(active));
        }
      }
    }
    const dateInput = get("Date");
    const period = periods[mode];
    const sortIndex = period?.index ?? (mode === 0 ? 1 : mode === 1 ? 4 : 6);
    const series = Object.entries(history).filter(([, snapshot]) =>
      snapshot[0] >= minSessions[mode] && levelRows(snapshot).some(row => Number.isFinite(row[sortIndex])));
    dateInput.min = canExtend() ? extendedFrom : series[0]?.[0] || "";
    dateInput.max = asOf;
    if (dateInput.value > asOf || dateInput.value < dateInput.min) dateInput.value = "";
    if (yearControl) {
      const years = [];
      const startYear = Number(dateInput.min.slice(0, 4));
      for (let year = Number(asOf.slice(0, 4)) - 1; startYear && year >= startYear; year--)
        years.push(new Option(year + "년", String(year)));
      yearControl.replaceChildren(new Option("연말로 이동", ""), new Option("최신 기준일", "latest"), ...years);
      yearControl.disabled = !years.length;
    }
    const cutoff = dateInput.value || asOf;
    const byPeriod = new Map();
    let available = series.filter(([day]) => day <= cutoff);
    // A changed industry universe changes the denominator and sector identity.
    // Keep the older rank archive accessible by date but never join its paths
    // to rankings calculated with a different classification.
    const revisionAtCutoff = !etfHoldings && source === "data/"
      ? Object.entries(history).findLast(([day]) => day <= cutoff)?.[1]?.[1]
      : undefined;
    const currentRevision = !etfHoldings && source === "data/"
      ? Object.values(history).at(-1)?.[1] : undefined;
    if (revisionAtCutoff) {
      available = available.filter(([, snapshot]) => snapshot[1] === revisionAtCutoff);
      if (renderedRevision !== revisionAtCutoff) {
        for (const map of Object.values(selections)) map.clear();
        initializedLevels.clear();
        inspected = pinnedPoint = undefined;
        renderedRevision = revisionAtCutoff;
      }
    }
    if (get("MomentumWeeks")) {
      const byWeek = new Map();
      for (const [day, snapshot] of available) byWeek.set(periodKey(day, "week"), [day, snapshot]);
      momentumColumns = [...byWeek.values()].slice(-9).map(([day, snapshot]) => rankColumn(day, snapshot, mode));
    }
    for (const [day, snapshot] of available) byPeriod.set(periodKey(day, interval), [day, snapshot]);
    const included = [...byPeriod.values()].slice(-sizeLimit[interval]);
    columns = included.map(([day, snapshot]) => rankColumn(day, snapshot, mode));
    if (interval === "week" && source === "data/") labelWeekColumns();
    hoverPoint = undefined;
    if (!columns.some(column => column.day === pinnedPoint?.day)) pinnedPoint = undefined;
    leadershipMonths = interval === "month" && period
      ? columns.filter(column => monthEnds.has(column.day)).slice(-3) : [];
    const first = columns[0], latest = columns.at(-1);
    const previousClassification = revisionAtCutoff && revisionAtCutoff !== currentRevision;
    get("Content").hidden = !latest;
    const mixed = new Set(included.map(([, snapshot]) => snapshot[1])).size > 1;
    const classificationNote = revisionAtCutoff ? (previousClassification ? " · 이전 산업분류 (현재와 직접 비교 불가)" : " · KDASH 신규 산업분류") : "";
    get("Meta").textContent = latest
      ? first.day + " ~ " + latest.day + " · " + columns.length + "개 시점 · " + latest.ranked.length + "개 " + (level === "major" ? "대분류" : level === "industry" || etfHoldings ? "중분류" : "소분류") + " · 기준일 " + cutoff +
        (latest.weekNote ? " · " + latest.weekNote : "") +
        (etfHoldings ? " ET · 대표 ETF 종가 기준" : source === "sample/" ? " · 샘플" : " · 기초 시총 가중") + classificationNote + (mixed ? " · 표시 구간에 분류 변경 포함" : "")
      : cutoff + "까지 순위 계산에 필요한 저장 거래일이 부족합니다." + classificationNote;
    if (!latest) return;
    if (revisionAtCutoff) {
      const names = [...new Set(available.flatMap(([, snapshot]) => levelRows(snapshot).map(row => row[0])))];
      get("Add").replaceChildren(new Option("섹터 경로 추가", ""), ...names.sort((a,b)=>a.localeCompare(b,"ko")).map(name=>new Option(name,name)));
    }
    const summary = moves();
    if (!initializedLevels.has(level)) {
      if (defaultToTopFive) {
        summary.top.slice(0, maxSelections).forEach(row => select(row.name));
      } else {
        const {entries, leaders, exits} = leadershipSummary();
        const defaults = (interval === "month" && period
          ? [leaders[0], entries[0], exits[0]]
          : [summary.rose[0], latest.ranked[0], summary.fell[0]]).filter(Boolean);
        for (const row of latest.ranked) {
          if (defaults.length >= 2) break;
          if (!defaults.some(item => item.name === row.name)) defaults.push(row);
        }
        defaults.forEach(row => select(row.name));
      }
      initializedLevels.add(level);
    }
    renderSelection(summary);
    if (pinnedPoint) syncPoint(true);
    else tableViewport.scrollLeft = tableViewport.scrollWidth;
    syncHorizontal(tableViewport, chartViewport);
  }

  root.addEventListener("click", event => {
    const momentumMembers = event.target.closest("button[data-momentum-members]");
    if (momentumMembers) {
      const column = momentumColumns.at(-1);
      const row = column?.lookup.get(momentumMembers.dataset.momentumMembers);
      if (row && !momentumMembers.disabled) {
        showMembers({column, name: row.name, mode: Number(get("Mode").value), group: level, ticker: row.ticker});
      }
      return;
    }
    const dateButton = event.target.closest("button[data-rank-day]");
    if (dateButton) {
      pinnedPoint = {day: dateButton.dataset.rankDay};
      hoverPoint = undefined;
      inspected = undefined;
      syncPoint(true);
      details();
      return;
    }
    const button = event.target.closest("button[data-sector],button[data-remove]");
    if (!button || !columns.length) return;
    const name = button.dataset.sector || button.dataset.remove;
    let day = button.dataset.day;
    if (!day) day = columns.at(-1).day;
    const viewport = get("Viewport"), scroll = [viewport.scrollLeft, viewport.scrollTop];
    const sameCell = inspected?.name === name && inspected.day === day;
    hoverPoint = undefined;
    if (!button.dataset.remove) pinnedPoint = {day, name};
    if (button.dataset.remove || sameCell) {
      select(name, true);
    } else {
      select(name);
      inspected = {day, name};
    }
    renderSelection();
    [viewport.scrollLeft, viewport.scrollTop] = scroll;
    if (!button.dataset.remove) syncPoint(true);
    const exact = [...root.querySelectorAll("button[data-sector]")].find(item =>
      item.dataset.sector === name && item.dataset.day === button.dataset.day);
    (exact || get("Add")).focus({preventScroll: true});
  });
  function refreshChoices() {
    const names = [...new Set(Object.values(history).flatMap(snapshot => levelRows(snapshot).map(row => row[0])))];
    get("Add").innerHTML = '<option value="">섹터 경로 추가</option>' +
      names.sort((a, b) => a.localeCompare(b, "ko")).map(name =>
        '<option value="' + esc(name) + '">' + esc(name) + '</option>').join("");
  }

  get("Level").addEventListener("click", event => {
    const button = event.target.closest("button[data-level]");
    if (!button || level === button.dataset.level) return;
    level = button.dataset.level;
    selected = selections[level];
    inspected = undefined;
    for (const item of get("Level").children) {
      item.classList.toggle("on", item === button);
      item.setAttribute("aria-pressed", String(item === button));
    }
    if (history) refreshChoices();
    render();
  });
  async function moveToDate(day, endOfYear = false) {
    if (!history) return;
    const request = ++dateRequest;
    if (day && canExtend() && !window.KD_SECTOR_RANK_EXTENDED) {
      get("Meta").textContent = "과거 섹터 순위를 불러오는 중…";
      try {
        extendedLoading ??= loadScript(source + "sector-ranks-extended.js");
        await extendedLoading;
        history = sortedHistory({...window.KD_SECTOR_RANK_EXTENDED, ...history});
        monthEnds = new Set(Object.values(history).map(snapshot => snapshot[4]).filter(Boolean));
      } catch {
        extendedLoading = null;
        if (request === dateRequest) get("Meta").textContent = "과거 섹터 순위를 불러오지 못했습니다.";
        return;
      }
    }
    if (request !== dateRequest) return;
    get("Date").value = endOfYear
      ? Object.keys(history).findLast(date => date <= day && date.startsWith(day.slice(0, 4))) || day
      : day;
    pinnedPoint = undefined;
    render();
  }

  get("MomentumWeeks")?.addEventListener("change", renderMomentum);
  get("MomentumChart")?.addEventListener("click", () => {
    selected.clear();
    momentumCandidates.slice(0, maxSelections).forEach(row => select(row.name));
    inspected = undefined;
    renderSelection();
  });
  for (const id of ["Interval", "Mode"]) get(id).addEventListener("change", render);
  get("Date").addEventListener("change", event => moveToDate(event.target.value));
  yearControl?.addEventListener("change", () => {
    if (yearControl.value === "latest") moveToDate("");
    else if (yearControl.value) moveToDate(yearControl.value + "-12-31", true);
  });
  get("Add").addEventListener("change", event => {
    if (!event.target.value || !columns.length) return;
    const name = event.target.value;
    select(name);
    inspected = pinnedPoint = {name, day: columns.at(-1).day};
    hoverPoint = undefined;
    renderSelection();
    syncPoint(true);
    event.target.value = "";
  });

  async function show() {
    displayed = true;
    if (!asOf || history) return render();
    if (downloaded) return;
    const currentSource = source;
    get("Meta").textContent = "섹터 순위 이력을 불러오는 중…";
    downloaded = Promise.all([
      loadScript(currentSource + (etfHoldings ? "sector-ranks-series.js" : "sector-ranks.js")),
      currentSource === "data/" ? loadScript(currentSource + "sector-ranks-archive.js").catch(() => {}) : undefined,
    ]);
    try {
      await downloaded;
      const live = Object.entries(window.KD_SECTOR_RANKS || {});
      const archive = currentSource === "data/" ? window.KD_SECTOR_RANK_ARCHIVE || {} : {};
      const complete = live.filter(([, snapshot]) => snapshot[0] >= 20);
      history = sortedHistory({...Object.fromEntries(live), ...archive, ...Object.fromEntries(complete)});
      get("Level").querySelector('[data-level="major"]').disabled =
        !Object.values(history).some(snapshot => snapshot[3]?.length);
      monthEnds = new Set(Object.values(history).map(snapshot => snapshot[4]).filter(Boolean));
      for (const [mode, period] of Object.entries(periods)) {
        get("Mode").querySelector('[value="' + mode + '"]').disabled = !Object.values(history).some(snapshot =>
          [snapshot[2], snapshot[3]].some(rows => rows?.some(row => Number.isFinite(row[period.index]))));
      }
      const modeSelect = get("Mode");
      if (modeSelect.selectedOptions[0].disabled) {
        const fallback = Array.from(modeSelect.options).find(option => !option.disabled);
        if (fallback) modeSelect.value = fallback.value;
      }
      refreshChoices();
      render();
    } catch {
      downloaded = null;
      get("Meta").textContent = "섹터 순위 이력을 불러오지 못했습니다. 최신 데이터로 다시 열어 주세요.";
    }
  }

  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) show();
    });
    observer.observe(root);
  } else {
    displayed = true;
  }
  return (day, path, isProvisional = false) => {
    if (asOf !== day) {
      dateRequest++;
      get("Date").value = "";
      hoverPoint = pinnedPoint = undefined;
    }
    asOf = day;
    source = path;
    provisional = isProvisional;
    if (displayed || location.hash === "#sectorRanks") show();
  };
}
