"use strict";

window.KDMemoryCharts = (() => {
  const dayMs = 86400000;
  const products = [
    ["DDR4 8Gb (1Gx8) 3200", "DRAM 현물", "#527ee0"],
    ["DDR5 16Gb (2Gx8) 4800/5600", "DRAM 현물", "#8b68d4"],
    ["512Gb TLC", "NAND 웨이퍼 현물", "#169590"],
    ["256Gb TLC", "NAND 웨이퍼 현물", "#bc7737"],
    ["DDR4 16GB SO-DIMM", "DRAM 고정거래가", "#907341"],
    ["DDR5 8GB SO-DIMM", "DRAM 고정거래가", "#b07244"],
    ["MLC 64Gb 8GBx8", "NAND 칩 현물", "#258595"],
    ["NAND 128Gb 16Gx8 MLC", "NAND 고정거래가", "#32966f"],
    ["DDR5 UDIMM 16GB 4800/5600", "DRAM 모듈 현물", "#487bb2"],
    ["DDR5 RDIMM 32GB 4800/5600", "DRAM 모듈 현물", "#9564a2"],
  ];
  const coin = usd => "$" + usd.toFixed(3);
  const percent = change => `${change > 0 ? "+" : ""}${change.toFixed(1)}%`;
  const iso = value => new Date(value).toISOString().slice(0, 10);
  const time = key => Date.parse(key.slice(0, 10) + "T00:00:00Z");
  let active, request, referenceRequest, charts = [];

  function monthsBefore(value, months) {
    const date = new Date(value);
    const first = Date.UTC(date.getUTCFullYear(), date.getUTCMonth() - months, 1);
    const target = new Date(first);
    const last = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
    return first + (Math.min(date.getUTCDate(), last) - 1) * dayMs;
  }

  function create(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function pointsFor(records, through, isReference = false) {
    const daily = new Map();
    for (const key of Object.keys(records).sort()) {
      const x = time(key);
      if (x <= through && Number.isFinite(records[key].usd)) {
        daily.set(x, {x, y: records[key].usd, change: records[key].change, isReference});
      }
    }
    return [...daily.values()];
  }

  function makeCard(label, group, color, verified, imported, through, region) {
    const merged = new Map(imported.map(point => [point.x, point]));
    for (const point of verified) merged.set(point.x, point);
    const points = [...merged.values()].sort((a, b) => a.x - b.x);
    const latest = points.at(-1);
    const card = create("article", "memory-card");
    const heading = create("div", "memory-card-heading");
    heading.append(create("p", "memory-category", group), create("h4", "", label));
    const headline = create("div", "memory-quote");
    headline.append(create("strong", "", coin(latest.y)));
    if (Number.isFinite(latest.change)) {
      const change = (latest.change > 0 ? "+" : "") + latest.change.toFixed(2) + "%";
      headline.append(create("span", latest.change < 0 ? "change-down" : "change-up", change));
    }
    headline.append(create("time", "memory-category", iso(latest.x)),
      create("span", "memory-category", latest.isReference ? "주간 참고값" : "공개 확인값"));
    heading.append(headline);
    const plot = create("div", "memory-plot");
    const canvas = create("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", label + " 가격. 미국 달러");
    plot.append(canvas);
    const context = create("p", "memory-chart-note");
    const stats = create("dl", "memory-stats");
    const lowHigh = create("p", "memory-chart-note");
    card.append(heading, plot, context);
    card.append(stats, lowHigh);
    region.append(card);

    for (const [name, target, tolerance] of [
      ["1주", latest.x - 7 * dayMs, 2], ["1개월", monthsBefore(latest.x, 1), 7],
      ["3개월", monthsBefore(latest.x, 3), 14], ["1년", monthsBefore(latest.x, 12), 14],
    ]) {
      const previous = points.filter(point => point.x <= target && target - point.x <= tolerance * dayMs).at(-1);
      const change = previous ? (latest.y / previous.y - 1) * 100 : null;
      const stat = create("div");
      stat.append(create("dt", "", previous && previous.x !== target ? "약 " + name : name), create("dd", change === null ? "" : change < 0 ? "change-down" : "change-up",
        change === null ? "—" : percent(change)));
      if (previous) stat.append(create("small", "", iso(previous.x) + (previous.isReference ? " 참고" : "")));
      stats.append(stat);
    }

    const recent = points.filter(point => point.x >= monthsBefore(through, 12));
    if (recent.length) {
      const low = Math.min(...recent.map(point => point.y));
      const high = Math.max(...recent.map(point => point.y));
      lowHigh.textContent = `1년 가격 범위 ${coin(low)}~${coin(high)} · 고점 대비 ${percent((latest.y / high - 1) * 100)}`;
    }

    const muted = getComputedStyle(region).getPropertyValue("--muted").trim();
    const line = getComputedStyle(region).getPropertyValue("--line").trim();
    let chart;
    return months => {
      const start = monthsBefore(through, months);
      const verifiedVisible = verified.filter(point => point.x >= start);
      const importedVisible = imported.filter(point => point.x >= start);
      context.textContent = `${iso(start)}~${iso(through)} · 공개 ${verifiedVisible.length}개` +
        (imported.length ? ` · 주간 참고 ${importedVisible.length}개` : "");
      const gapColor = ({p0, p1}) => p1.parsed.x - p0.parsed.x > 21 * dayMs ? "transparent" : color;
      const data = [];
      if (importedVisible.length) {
        data.push({label: "제공 주간 참고값", data: importedVisible, borderColor: color, backgroundColor: color,
          pointRadius: 1.4, pointHitRadius: 12, borderWidth: 2, borderDash: [5, 3], segment: {borderColor: gapColor}});
      }
      if (verifiedVisible.length) {
        data.push({label: "공개 확인값", data: verifiedVisible, borderColor: color, backgroundColor: color,
          pointRadius: 2.6, pointHitRadius: 14, borderWidth: 2,
          segment: {borderColor: segment => importedVisible.length && segment.p0.parsed.x < importedVisible.at(-1).x
            ? "transparent" : gapColor(segment)}});
      }
      if (chart) {
        chart.data.datasets = data;
        chart.options.scales.x.min = start;
        chart.update("none");
        return;
      }
      chart = new Chart(canvas, {
        type: "line", data: {datasets: data},
        options: {
          responsive: true, maintainAspectRatio: false, animation: false,
          interaction: {mode: "nearest", axis: "x", intersect: false},
          plugins: {legend: {display: false}, tooltip: {callbacks: {
            title: items => iso(items[0].parsed.x),
            label: item => item.dataset.label + " " + coin(item.parsed.y),
          }}},
          scales: {
            x: {type: "linear", min: start, max: through, grid: {display: false},
              ticks: {color: muted, maxTicksLimit: 5, callback: x => iso(x).slice(2, 10)}},
            y: {grid: {color: line}, ticks: {color: muted, maxTicksLimit: 5, callback: y => "$" + y}},
          },
        },
      });
      charts.push(chart);
    };
  }

  function clear() {
    active = null;
    charts.forEach(chart => chart.destroy());
    charts = [];
  }

  async function mount(panel, date, url, referenceUrl) {
    if (typeof Chart !== "function") return;
    const fallback = panel.querySelector(".chart-frame");
    if (!fallback) return;
    const target = {};
    active = target;
    try {
      request ??= window.KD_MEMORY_SPOT_HISTORY ? Promise.resolve(window.KD_MEMORY_SPOT_HISTORY) : fetch(url).then(response => {
        if (!response.ok) throw new Error("관측값 로딩 실패");
        return response.json();
      }).catch(error => { request = null; throw error; });
      referenceRequest ??= referenceUrl ? fetch(referenceUrl).then(response => {
        if (!response.ok) throw new Error("주간 참고값 로딩 실패");
        return response.json();
      }).catch(() => { referenceRequest = null; return {}; }) : Promise.resolve({});
      const [history, reference] = await Promise.all([request, referenceRequest]);
      if (active !== target || !fallback.isConnected) return;
      const through = time(date);
      const wrapper = create("div", "memory-chart-wrap");
      const toolbar = create("div", "memory-periods");
      toolbar.setAttribute("role", "group");
      toolbar.setAttribute("aria-label", "메모리 가격 차트 기간");
      const grid = create("div", "memory-chart-grid");
      wrapper.append(toolbar, grid);
      fallback.before(wrapper);
      target.wrapper = wrapper;
      const local = new Map((window.KDMemoryImport?.entries() || []).map(entry => [entry[0], entry]));
      const available = products.concat([...local.values()].filter(entry => !products.some(product => product[0] === entry[0])));
      const draw = available.flatMap(([label, group, color]) => {
        const verified = pointsFor(history[label] || {}, through);
        const imported = pointsFor(local.get(label)?.[3] || reference[label] || {}, through, true);
        return verified.length || imported.length ? [makeCard(label, group, color, verified, imported, through, grid)] : [];
      });
      if (!draw.length) { wrapper.remove(); return; }
      for (const [period, label] of [[3, "3개월"], [12, "1년"]]) {
        const button = create("button", "", label);
        button.type = "button";
        button.setAttribute("aria-pressed", String(period === 12));
        button.addEventListener("click", () => {
          for (const sibling of toolbar.children) sibling.setAttribute("aria-pressed", String(sibling === button));
          draw.forEach(render => render(period));
        });
        toolbar.append(button);
      }
      draw.forEach(render => render(12));
      wrapper.append(create("p", "memory-chart-note", "점선은 제공 주간 참고값입니다. 공개 가격이 추가되면 실선으로 이어지며, 같은 날짜의 등락률은 공개 확인값을 우선합니다. 21일을 넘는 공백은 선을 끊습니다."));
      const original = fallback.querySelector(".chart-caption a");
      if (original) wrapper.append(original.cloneNode(true));
      fallback.parentElement.querySelector(".section-title").textContent = "메모리 가격 추이";
      const sectionNote = fallback.parentElement.querySelector(".section-note");
      if (sectionNote) sectionNote.textContent = "미국 달러 · 품목별 공개 가격과 제공 주간 참고 이력";
      fallback.hidden = true;
    } catch {
      if (active === target) {
        target.wrapper?.remove();
        clear();
      }
    }
  }

  return {mount, clear};
})();
