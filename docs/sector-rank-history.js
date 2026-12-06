"use strict";

function createSectorRankHistory({loadScript, mk, css, fP, esc}) {
  const get = id => document.getElementById("sectorRanks" + id);
  const root = get("");
  const colors = ["#bf4665", "#198577", "#7660bb", "#b5691c"];
  const dateLabel = day => day.slice(2).replaceAll("-", ".");
  const sizeLimit = {month: 37, week: 26, day: 25};
  const minSessions = [20, 5, 20, 0, 0, 0];
  const periods = {
    3: {index: 7, base: "m1", name: "월간 수익률"},
    4: {index: 8, base: "m3", name: "3개월 누적 수익률"},
    5: {index: 9, base: "m6", name: "6개월 누적 수익률"},
  };
  const selections = {middle: new Map(), major: new Map()};
  let level = "middle", selected = selections.middle;
  let history, downloaded, source, asOf, inspected, columns = [], displayed = false;
  let monthEnds = new Set(), leadershipMonths = [];
  const initializedLevels = new Set();
  const levelRows = snapshot => (level === "major" ? snapshot[3] : snapshot[2]) || [];

  function periodKey(day, interval) {
    if (interval === "day") return day;
    if (interval === "month") return day.slice(0, 7);
    const monday = new Date(day);
    monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
    return monday.toISOString().slice(0, 10);
  }

  function rankColumn(day, snapshot, mode) {
    const period = periods[mode];
    const values = levelRows(snapshot).map(row => {
      const [name, original, market, r5, ex5, r20, ex20] = row;
      return {name, original, market, periodReturn: period && row[period.index],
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
    const target = get("Detail");
    target.hidden = !row;
    if (!row) {
      target.textContent = "";
      return;
    }
    const prior = columns[columnIndex - 1]?.lookup.get(row.name);
    const mode = Number(get("Mode").value);
    const delta = prior ? " · 직전 " + prior.rank + "위 → " + row.rank + "위" : "";
    const period = periods[mode];
    const metric = period
      ? column.base + " → " + column.day + " · " + period.name + " " + fP(row.periodReturn)
      : (column.base ? column.base + " → " + column.day + " · " : "") +
        (mode === 1 ? "5" : "20") + "거래일 섹터 수익률 " + fP(row.absolute) +
        " · " + (row.market === "KOSPI" ? "코스피" : "코스닥") + " 대비 " +
        (row.excess == null ? "–" : fP(row.excess).replace("%", "%p"));
    target.textContent = column.day + " · " + row.name + " " + row.rank + "위 / " + column.ranked.length + "개" +
      delta + " · " + metric;
  }

  function renderSelection(summary = moves()) {
    const maxRank = Math.max(...columns.map(column => column.ranked.length));
    get("Selections").innerHTML = [...selected].map(([name]) =>
      '<button type="button" class="rank-tracked ib" style="--rank-color:' + selected.get(name) +
      '" data-remove="' + esc(name) + '" aria-label="' + esc(name + " 경로 제거") + '">' + esc(name) + " ×</button>"
    ).join("");
    get("ChartFrame").hidden = !window.Chart || !selected.size || columns.length < 2;
    if (window.Chart) {
      mk("sectorRanksChart", {type: "line", data: {
        labels: columns.map(column => dateLabel(column.day)),
        datasets: [...selected].map(([name, color]) => ({
          label: name, data: columns.map(column => column.lookup.get(name)?.rank ?? null),
          borderColor: color, backgroundColor: color, pointRadius: columns.length > 20 ? 2 : 3,
          borderWidth: 2, spanGaps: false,
        })),
      }, options: {responsive: true, maintainAspectRatio: false, animation: false,
        interaction: {mode: "index", intersect: false},
        plugins: {legend: {display: false}, tooltip: {callbacks: {label: item => item.dataset.label + " " + item.raw + "위"}}},
        scales: {x: {grid: {display: false}, ticks: {maxTicksLimit: 9, maxRotation: 0, color: css("--muted")}},
          y: {reverse: true, min: 1, max: Math.max(2, maxRank), grid: {color: css("--line")},
            ticks: {precision: 0, color: css("--muted"), callback: value => value + "위"}}},
      }});
    }
    const table = get("Table");
    const periodMode = Boolean(periods[get("Mode").value]);
    table.innerHTML = '<thead><tr><th scope="col">순위</th>' +
      columns.map(column => '<th scope="col" title="' + column.day + '">' + dateLabel(column.day) + '</th>').join("") +
      '</tr></thead><tbody>' + Array.from({length: maxRank}, (_, i) =>
        '<tr' + (i < 5 ? ' class="rank-top"' : '') + '><th scope="row">' + (i + 1) + '위</th>' +
        columns.map(column => {
          const row = column.ranked[i];
          if (!row) return "<td>–</td>";
          const active = inspected?.day === column.day && inspected.name === row.name;
          const rate = periodMode ? fP(row.periodReturn) : "";
          const value = rate ? '<small class="rank-monthly-rate">' + esc(rate) + '</small>' : "";
          return '<td' + colorStyle(row.name) + '><button type="button" data-sector="' + esc(row.name) +
            '" data-day="' + column.day + '" aria-pressed="' + active + '" aria-label="' +
            esc(column.day + " " + row.rank + "위 " + row.name + (rate ? " " + rate : "")) + '">' +
            esc(row.name) + value + '</button></td>';
        }).join("") + '</tr>'
      ).join("") + '</tbody>';
    summaries(summary);
    details();
  }

  function render() {
    if (!history || !asOf) return;
    const interval = get("Interval").value, mode = Number(get("Mode").value);
    const dateInput = get("Date");
    const period = periods[mode];
    const sortIndex = period?.index ?? (mode === 0 ? 1 : mode === 1 ? 4 : 6);
    const series = Object.entries(history).filter(([, snapshot]) =>
      snapshot[0] >= minSessions[mode] && levelRows(snapshot).some(row => Number.isFinite(row[sortIndex])));
    dateInput.min = series[0]?.[0] || "";
    dateInput.max = asOf;
    if (dateInput.value > asOf || dateInput.value < dateInput.min) dateInput.value = "";
    const cutoff = dateInput.value || asOf;
    const byPeriod = new Map();
    const available = series.filter(([day]) => day <= cutoff);
    for (const [day, snapshot] of available) byPeriod.set(periodKey(day, interval), [day, snapshot]);
    const included = [...byPeriod.values()].slice(-sizeLimit[interval]);
    columns = included.map(([day, snapshot]) => rankColumn(day, snapshot, mode));
    leadershipMonths = interval === "month" && period
      ? columns.filter(column => monthEnds.has(column.day)).slice(-3) : [];
    const first = columns[0], latest = columns.at(-1);
    get("Content").hidden = !latest;
    const mixed = new Set(included.map(([, snapshot]) => snapshot[1])).size > 1;
    get("Meta").textContent = latest
      ? first.day + " ~ " + latest.day + " · " + columns.length + "개 시점 · " + latest.ranked.length + "개 " + (level === "major" ? "대분류" : "중분류") + " · 기준일 " + cutoff +
        (source === "sample/" ? " · 샘플" : " · 기초 시총 가중") + (mixed ? " · 표시 구간에 분류 변경 포함" : "")
      : cutoff + "까지 순위 계산에 필요한 저장 거래일이 부족합니다.";
    if (!latest) return;
    const summary = moves();
    if (!initializedLevels.has(level)) {
      const {entries, leaders, exits} = leadershipSummary();
      const defaults = (interval === "month" && period
        ? [leaders[0], entries[0], exits[0]]
        : [summary.rose[0], latest.ranked[0], summary.fell[0]]).filter(Boolean);
      for (const row of latest.ranked) {
        if (defaults.length >= 2) break;
        if (!defaults.some(item => item.name === row.name)) defaults.push(row);
      }
      defaults.forEach(row => select(row.name));
      initializedLevels.add(level);
    }
    renderSelection(summary);
    get("Viewport").scrollLeft = get("Viewport").scrollWidth;
  }

  root.addEventListener("click", event => {
    const button = event.target.closest("button[data-sector],button[data-remove]");
    if (!button || !columns.length) return;
    const name = button.dataset.sector || button.dataset.remove;
    let day = button.dataset.day;
    if (!day) day = columns.at(-1).day;
    const viewport = get("Viewport"), scroll = [viewport.scrollLeft, viewport.scrollTop];
    const sameCell = inspected?.name === name && inspected.day === day;
    if (button.dataset.remove || sameCell) {
      select(name, true);
    } else {
      select(name);
      inspected = {day, name};
    }
    renderSelection();
    [viewport.scrollLeft, viewport.scrollTop] = scroll;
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
  for (const id of ["Interval", "Mode", "Date"]) get(id).addEventListener("change", render);
  get("Add").addEventListener("change", event => {
    if (!event.target.value || !columns.length) return;
    const name = event.target.value;
    select(name);
    inspected = {name, day: columns.at(-1).day};
    renderSelection();
    event.target.value = "";
  });

  async function show() {
    displayed = true;
    if (!asOf || history) return render();
    if (downloaded) return;
    const currentSource = source;
    get("Meta").textContent = "섹터 순위 이력을 불러오는 중…";
    downloaded = Promise.all([
      loadScript(currentSource + "sector-ranks.js"),
      currentSource === "data/" ? loadScript(currentSource + "sector-ranks-archive.js").catch(() => {}) : undefined,
    ]);
    try {
      await downloaded;
      const live = Object.entries(window.KD_SECTOR_RANKS || {});
      const archive = currentSource === "data/" ? window.KD_SECTOR_RANK_ARCHIVE || {} : {};
      const complete = live.filter(([, snapshot]) => snapshot[0] >= 20);
      history = Object.fromEntries(Object.entries({...Object.fromEntries(live), ...archive, ...Object.fromEntries(complete)})
        .sort(([a], [b]) => a.localeCompare(b)));
      get("Level").querySelector('[data-level="major"]').disabled =
        !Object.values(history).some(snapshot => snapshot[3]?.length);
      monthEnds = new Set(Object.values(history).map(snapshot => snapshot[4]).filter(Boolean));
      for (const [mode, period] of Object.entries(periods)) {
        get("Mode").querySelector('[value="' + mode + '"]').disabled = !Object.values(history).some(snapshot =>
          [snapshot[2], snapshot[3]].some(rows => rows?.some(row => Number.isFinite(row[period.index]))));
      }
      const modeSelect = get("Mode");
      if (modeSelect.selectedOptions[0].disabled) modeSelect.value = modeSelect.querySelector('[value="3"]').disabled ? "0" : "3";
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
  return (day, path) => {
    if (asOf !== day) get("Date").value = "";
    asOf = day;
    source = path;
    if (displayed || location.hash === "#sectorRanks") show();
  };
}
