"use strict";

function createSectorTurnoverView({loadScript, fN, esc, stockLink, etf = false}) {
  const baselineSessions = 20;
  const get = suffix => document.getElementById("sectorTurnover" + suffix);
  const table = get("Table"), viewport = get("Viewport"), meta = get("Meta");
  const levelControl = get("Level"), windowControl = get("Window");
  const dateLabel = day => day.slice(5).replace("-", ".");
  let date, source, level = "middle", pending;
  const mean = values => values.every(Number.isFinite)
    ? values.reduce((sum, value) => sum + value, 0) / values.length : null;

  function money(value) {
    if (value == null) return "–";
    if (etf) return value >= 1e6 ? "$" + fN(value / 1e6, 2) + "M" : "$" + fN(value / 1e3, 1) + "K";
    if (value >= 1e6) return fN(value / 1e6, 2) + "조";
    return fN(value / 100, 1) + "억";
  }

  const industryCache = new WeakMap();
  function breakdown(snapshot, grouping) {
    if (!snapshot) return undefined;
    if (grouping === "major") return snapshot[2];
    if (grouping !== "industry") return snapshot[1];
    if (industryCache.has(snapshot)) return industryCache.get(snapshot);
    const mapped = {};
    for (const [leaf, values] of Object.entries(snapshot[1])) {
      const name = window.KD_INDUSTRY_GROUPS?.parents?.[leaf] || "기타 업종";
      const total = mapped[name] ||= [0,0];
      total[0] += values[0];
      total[1] += values[1];
    }
    industryCache.set(snapshot,mapped);
    return mapped;
  }

  function turnoverPoint(current, prior, name, grouping) {
    const amount = breakdown(current, grouping)?.[name]?.[0] ?? null;
    if (amount === null || prior.length !== baselineSessions) return {amount, average: null, ratio: null};
    const average = mean(prior.map(day => breakdown(day, grouping)?.[name]?.[0]));
    const ratio = average > 0 ? amount / average : null;
    return {amount, average, ratio};
  }

  function ratioLabel(ratio) {
    if (ratio === null) return "–";
    const label = fN(ratio, 2);
    if (label === "1.00" && ratio !== 1) return ratio > 1 ? ">1.00" : "<1.00";
    return label;
  }

  function ratioCell(point, day) {
    const {amount, average, ratio} = point;
    if (ratio === null) return '<td class="mut" title="비교할 거래대금 자료 부족">–</td>';
    const tone = ratio > 1 ? "up" : ratio < 1 ? "down" : "";
    const tint = Math.min(43, 8 + 44 * Math.abs(ratio - 1));
    const style = tone ? ' style="--turnover-color:var(--' + tone + ');--turnover-tint:' + tint + '%"' : "";
    const unit = etf ? "" : "원";
    const title = day + " 거래대금 " + money(amount) + unit + " · 직전 20거래일 평균 " + money(average) + unit;
    return '<td class="turnover-ratio"' + style + ' title="' + esc(title) + '">' + esc(ratioLabel(ratio)) + '</td>';
  }

  const membersDialog = get("Members");
  let membersRequest;

  async function showMembers(button) {
    const name = button.dataset.turnoverSector;
    const day = date, grouping = level;
    const payload = window.KD_SECTOR_TURNOVER;
    const [amount, count] = breakdown(payload.days[day],grouping)[name];
    const request = membersRequest = {};
    const summary = get("MembersMeta"), results = get("MembersResults"), rows = get("MembersRows");
    get("MembersTitle").textContent = name + " 구성종목";
    results.hidden = true;
    rows.replaceChildren();
    summary.textContent = day + " · 구성종목을 불러오는 중입니다.";
    membersDialog.showModal();
    try {
      if (!window.KD_SECTOR_TURNOVER_MEMBERS?.[day])
        await loadScript(source + "sector-turnover-members/" + day + ".js");
      if (request !== membersRequest || !membersDialog.open) return;
      const [loadedDay, revision, groups] = window.KD_SECTOR_TURNOVER_MEMBERS?.[day] || [];
      if (loadedDay !== day || revision !== payload.revision) throw new Error("Mismatched turnover data");
      const members = grouping === "major"
        ? Object.values(groups).filter(([parent]) => parent === name).flatMap(([, stocks]) => stocks)
        : grouping === "industry"
          ? Object.entries(groups).filter(([leaf]) => (window.KD_INDUSTRY_GROUPS?.parents?.[leaf] || "기타 업종") === name).flatMap(([, [, stocks]]) => stocks)
          : groups[name]?.[1];
      if (members?.length !== count) throw new Error("Mismatched turnover constituents");
      const sorted = [...members].sort((a, b) => b[2] - a[2] || a[0].localeCompare(b[0]));
      const total = sorted.reduce((sum, stock) => sum + stock[2], 0);
      summary.textContent = day + " · " + fN(count) + "종목 · 합계 " + money(amount) + "원 · 거래대금 큰 순";
      rows.innerHTML = sorted.map(([ticker, label, turnover]) =>
        '<tr><th scope="row" class="l">' + stockLink(label, ticker) + '<div class="code">' + esc(ticker) +
        '</div></th><td>' + fN(turnover, 1) + '</td><td>' +
        (total > 0 ? fN(turnover / total * 100, 2) + "%" : "–") + '</td></tr>').join("");
      results.hidden = false;
    } catch {
      if (request === membersRequest && membersDialog.open)
        summary.textContent = day + " · 구성종목을 불러오지 못했습니다.";
    }
  }

  if (membersDialog) table.addEventListener("click", event => {
    const button = event.target.closest("button[data-turnover-sector]");
    if (button) showMembers(button);
  });

  function render() {
    const data = window.KD_SECTOR_TURNOVER?.days;
    const current = data?.[date];
    viewport.hidden = !current || (!etf && source !== "data/");
    if (viewport.hidden) {
      meta.textContent = date + " 기준 섹터 거래대금 자료가 없습니다.";
      return;
    }
    const entries = Object.entries(data).filter(([day]) => day <= date).sort(([a], [b]) => a.localeCompare(b));
    const limit = Number(windowControl.value);
    const first = Math.max(0, entries.length - limit);
    const dates = entries.slice(first).map(([day]) => day);
    const grouping = level;
    const windows = entries.slice(first).map(([, snapshot], offset) => {
      const end = first + offset;
      return {snapshot, prior: entries.slice(Math.max(0, end - baselineSessions), end).map(([, day]) => day)};
    });
    const rows = Object.entries(breakdown(current, grouping)).map(([name, [, count]]) => {
      const points = windows.map(({snapshot, prior}) => turnoverPoint(snapshot, prior, name, grouping));
      const latest = points.at(-1), previous = windows.at(-1).prior;
      const share = !etf ? latest.amount / current[0] * 100 : null;
      const pastShare = !etf && previous.length === baselineSessions ? mean(previous.map(day => {
        const amount = breakdown(day, grouping)?.[name]?.[0];
        return Number.isFinite(amount) && day[0] > 0 ? amount / day[0] * 100 : null;
      })) : null;
      return {name, count, points, latest, share, pastShare};
    }).sort((a, b) => (b.latest.ratio ?? -1) - (a.latest.ratio ?? -1) ||
      b.latest.amount - a.latest.amount || a.name.localeCompare(b.name, "ko"));
    const above = rows.filter(row => row.latest.ratio > 1).length;
    const comparable = rows.filter(row => row.latest.ratio !== null).length;
    meta.textContent = dates[0] + " ~ " + date + (etf ? " ET" : "") + " · " + dates.length + "거래일 · 기준일 평균 초과 " +
      above + "/" + comparable + "개 섹터 · 기준일 배율순";
    table.innerHTML = '<thead><tr><th scope="col" class="l">' + (etf ? "섹터 · ETF" : "섹터 · 종목 수") + '</th>' +
      dates.map(day => '<th scope="col" title="' + day + '">' + dateLabel(day) + '</th>').join("") +
      '<th scope="col">기준일 대금</th><th scope="col">직전 20일 평균</th><th scope="col">기준일 배율</th>' +
      (etf ? "" : '<th scope="col">시장 비중 <small>직전 20일 평균</small></th>') + '</tr></thead><tbody>' +
      rows.map(({name, count, points, latest, share, pastShare}) =>
        '<tr><th scope="row" class="l"' + (etf ? ' data-ticker="' + esc(name.split(" · ").at(-1)) + '"' : "") + '>' + (membersDialog
          ? '<button type="button" class="turnover-members-link" data-turnover-sector="' + esc(name) +
            '" aria-haspopup="dialog" aria-controls="sectorTurnoverMembers">' + esc(name) + '</button>'
          : esc(name)) + (etf ? "" : ' <small>' + fN(count) + '</small>') + '</th>' +
        points.map((point, i) => ratioCell(point, dates[i])).join("") +
        '<td>' + money(latest.amount) + '</td><td>' + money(latest.average) + '</td>' +
        ratioCell(latest, date) + (etf ? "" : '<td>' + fN(share, 1) + '% <small>' +
        (pastShare === null ? "–" : fN(pastShare, 1) + "%") + '</small></td>') + '</tr>'
      ).join("") + '</tbody>';
    viewport.scrollLeft = Math.max(0, viewport.scrollWidth - viewport.clientWidth);
  }

  levelControl.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button || button.dataset.level === level) return;
    level = button.dataset.level;
    for (const choice of levelControl.children) {
      choice.classList.toggle("on", choice === button);
      choice.setAttribute("aria-pressed", String(choice === button));
    }
    render();
  });
  windowControl.addEventListener("change", render);

  return (asOf, path) => {
    date = asOf;
    source = path;
    if ((!etf && source !== "data/") || window.KD_SECTOR_TURNOVER) return render();
    meta.textContent = "섹터 거래대금을 불러오는 중입니다.";
    if (!pending) pending = loadScript(source + (etf ? "sector-turnover-series.js" : "sector-turnover.js"))
      .then(render).catch(() => { pending = null; render(); });
  };
}
