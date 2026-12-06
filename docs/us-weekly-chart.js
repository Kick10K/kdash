"use strict";

function createWeeklyChart(find, formatPrice) {
  const interactive = find("interactive"), fallback = find("static-area");
  const plot = find("chart-canvas");
  const staticViewport = find("static-viewport"), staticPlot = find("static-plot");
  const readout = find("price-readout"), dialog = find("chart-dialog");
  const expand = find("expand");
  const colors = ["#2181cc", "#159477", "#b47518", "#9262b3"];
  const periods = [4, 13, 26, 52];
  const formatChange = new Intl.NumberFormat("ko-KR", {
    style: "percent", signDisplay: "exceptZero", minimumFractionDigits: 2, maximumFractionDigits: 2,
  });
  const requests = new Map();
  let chart, candle, averages, byDate, latest, inspected, count, request = 0;
  let alignmentBands = [];
  const tooltip = document.createElement("div");
  tooltip.className = "weekly-phase-tooltip";
  tooltip.setAttribute("role", "tooltip");
  tooltip.id = "weekly-phase-tooltip";
  tooltip.hidden = true;
  let shownPhase;

  function hidePhase() {
    shownPhase = undefined;
    tooltip.hidden = true;
  }

  function showPhase(phase, host, x, y) {
    if (!phase) return hidePhase();
    if (tooltip.parentNode !== host) host.append(tooltip);
    if (shownPhase !== phase) {
      shownPhase = phase;
      const pct = value => formatChange.format(value / 100);
      const title = document.createElement("strong");
      title.textContent = `공세 ${alignmentLabel(phase.months, phase.return)}`;
      const dates = document.createElement("div");
      dates.className = "muted";
      dates.textContent = `${phase.start} ~ ${phase.end} ET`;
      const rows = document.createElement("dl");
      const add = (label, value) => {
        const row = document.createElement("div");
        const key = document.createElement("dt"), detail = document.createElement("dd");
        key.textContent = label;
        detail.textContent = value;
        row.append(key, detail);
        rows.append(row);
      };
      const basis = phase.priceBasis === "daily" ? "일봉" : "주봉";
      add(`시작 종가 → 최고가 · ${basis}`,
        `${pct(phase.peak.return)} · ${formatPrice(phase.peak.price)} (${phase.peak.date})`);
      add(`최대낙폭 · ${basis} 종가`, `${pct(phase.mdd.return)}${phase.mdd.return < 0
        ? ` (${phase.mdd.from} → ${phase.mdd.to})` : ""}`);
      if (phase.warnings?.length) add("4·13 데드크로스 · 공세 유지",
        phase.warnings.map(mark => mark.date).join(" · "));
      if (phase.exitReason === "cross") add("4·26 데드크로스 · 공세 종료",
        `${phase.end} · 종료 종가 수익률 ${pct(phase.return)}`);
      else if (phase.exitReason === "gap") add("공세 확인 범위", "이력 공백 전까지");
      else add("공세 상태", "진행 중");
      const mmt = phase.mmt;
      if (mmt.state === "missing") {
        add("일봉 MMT", "판정에 필요한 일봉 이력 부족");
      } else {
        const entryLabels = {entry: "일봉 MMT 달성", already: "일봉 MMT 시작일 충족", observed: "일봉 MMT 최초 확인"};
        if (mmt.entry) add(entryLabels[mmt.entryKind], `${mmt.entry} · ${formatPrice(mmt.entryClose)}`);
        else add("일봉 MMT 달성", mmt.complete ? "구간 내 미충족" : "확인 가능 기간에 미충족");
        if (!mmt.complete) add("일봉 MMT 확인 범위", `${mmt.from} ~ ${mmt.through}`);
      }
      tooltip.replaceChildren(title, dates, rows);
    }
    tooltip.hidden = false;
    const width = tooltip.offsetWidth, height = tooltip.offsetHeight;
    const left = Math.max(4, Math.min(x + 12, host.clientWidth - width - 4));
    const top = y + height + 12 <= host.clientHeight ? y + 12 : Math.max(4, y - height - 10);
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  function alignmentLabel(months, change) {
    const direction = change > 0 ? "상승" : change < 0 ? "하락" : "보합";
    return `${months.toFixed(1)}개월(${Math.abs(change).toFixed(1)}%${direction})`;
  }

  function attachAlignmentBands(fill, ink, warningColor, fontFamily) {
    const scale = chart.timeScale();
    const renderer = {
      draw(target) {
        if (!alignmentBands.length) return;
        const halfBar = (scale.logicalToCoordinate(1) - scale.logicalToCoordinate(0)) / 2;
        target.useMediaCoordinateSpace(({context, mediaSize}) => {
          context.font = `600 11px ${fontFamily}`;
          context.textAlign = "center";
          context.textBaseline = "middle";
          context.strokeStyle = ink;
          context.fillStyle = fill;
          const visible = [];
          for (const {range: [start, end], months, peak} of alignmentBands) {
            const from = scale.logicalToCoordinate(start) - halfBar;
            const to = scale.logicalToCoordinate(end) + halfBar;
            const left = Math.max(0, from), right = Math.min(mediaSize.width, to);
            if (right <= left) continue;
            context.fillRect(left, 0, right - left, mediaSize.height);
            visible.push({from, to, left, right, months, peak});
          }
          for (const {from, to, left, right, months, peak} of visible) {
            const label = `${months.toFixed(1)}개월`;
            const gain = peakLabel(peak.return);
            const halfLabel = context.measureText(label).width / 2 + 4;
            const width = Math.max(2 * halfLabel + 26, context.measureText(gain).width + 8);
            if (width > right - left) continue;
            const center = (left + right) / 2;
            const y = 14;
            context.beginPath();
            context.moveTo(left + 4, y);
            context.lineTo(center - halfLabel, y);
            context.moveTo(center + halfLabel, y);
            context.lineTo(right - 4, y);
            if (from >= 0) {
              context.moveTo(left + 8, y - 3);
              context.lineTo(left + 4, y);
              context.lineTo(left + 8, y + 3);
            }
            if (to <= mediaSize.width) {
              context.moveTo(right - 8, y - 3);
              context.lineTo(right - 4, y);
              context.lineTo(right - 8, y + 3);
            }
            context.stroke();
            context.fillStyle = ink;
            context.fillText(label, center, y);
            context.fillText(gain, center, y + 14);
          }
          context.strokeStyle = warningColor;
          context.setLineDash([4, 4]);
          context.beginPath();
          for (const phase of alignmentBands) {
            for (const mark of phase.warnings || []) {
              const x = scale.logicalToCoordinate(mark.index);
              if (Number.isFinite(x) && x >= 0 && x <= mediaSize.width) {
                context.moveTo(x, 0);
                context.lineTo(x, mediaSize.height);
              }
            }
          }
          context.stroke();
          context.setLineDash([]);
        });
      },
    };
    const view = {zOrder: () => "bottom", renderer: () => renderer};
    candle.attachPrimitive({paneViews: () => [view]});
  }

  function peakLabel(value) {
    return `(${formatChange.format(value / 100)})`;
  }

  function loadScript(path) {
    if (!requests.has(path)) {
      requests.set(path, new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = path;
        script.onload = () => { script.remove(); resolve(); };
        script.onerror = () => { script.remove(); reject(new Error(path)); };
        document.head.append(script);
      }).catch(error => {
        requests.delete(path);
        throw error;
      }));
    }
    return requests.get(path);
  }

  function dateKey(time) {
    return time && typeof time === "object"
      ? [time.year, String(time.month).padStart(2, "0"), String(time.day).padStart(2, "0")].join("-") : time;
  }

  function inspect(time) {
    const entry = byDate.get(dateKey(time)) || latest;
    if (entry === inspected) return;
    inspected = entry;
    const {point, previousClose} = entry;
    const [day, open, high, low, close, ...means] = point;
    const price = value => value == null ? "–" : formatPrice(value);
    const heading = document.createElement("b");
    heading.textContent = `${day} ET`;
    const priceField = (label, value) => {
      const span = document.createElement("span");
      span.textContent = `${label} ${price(value)}`;
      return span;
    };
    const change = Number.isFinite(close) && Number.isFinite(previousClose) && previousClose > 0
      ? (close - previousClose) / previousClose : null;
    const changeField = document.createElement("span");
    changeField.className = "weekly-price-change";
    if (change) changeField.dataset.direction = change > 0 ? "up" : "down";
    changeField.textContent = `전주 대비 ${change == null ? "–" : formatChange.format(change)}`;
    changeField.title = "선택한 주 종가의 직전 거래주 종가 대비 등락률";
    readout.replaceChildren(heading, priceField("시", open), priceField("고", high),
      priceField("저", low), priceField("종", close), changeField,
      ...periods.map((period, i) => priceField(`${period}주`, means[i])));
  }

  function initChart() {
    const {createChart, CandlestickSeries, LineSeries, CrosshairMode} = window.LightweightCharts;
    const theme = getComputedStyle(document.body);
    const color = name => theme.getPropertyValue(name).trim();
    chart = createChart(plot, {
      autoSize: true,
      layout: {background: {color: color("--panel")}, textColor: color("--fg"), attributionLogo: false},
      grid: {vertLines: {color: color("--line")}, horzLines: {color: color("--line")}},
      rightPriceScale: {borderColor: color("--line")},
      timeScale: {borderColor: color("--line"), minBarSpacing: 0.2, fixLeftEdge: true, fixRightEdge: true},
      crosshair: {mode: CrosshairMode.Normal},
      handleScroll: {vertTouchDrag: false},
      localization: {priceFormatter: formatPrice},
    });
    candle = chart.addSeries(CandlestickSeries, {
      upColor: "#17836c", wickUpColor: "#17836c", downColor: "#c34758", wickDownColor: "#c34758",
      borderVisible: false, priceLineVisible: false, lastValueVisible: false,
    });
    attachAlignmentBands(color("--ok-soft"), color("--ok"), color("--weekly-warning"), theme.fontFamily);
    averages = colors.map(color => chart.addSeries(LineSeries, {
      color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false,
    }));
    const inspectPoint = event => {
      inspect(event.time);
      const point = event.point;
      if (!point) return hidePhase();
      showPhase(byDate.get(dateKey(event.time))?.phase, plot, point.x, point.y);
    };
    chart.subscribeCrosshairMove(inspectPoint);
    chart.subscribeClick(inspectPoint);
  }

  const compactChart = matchMedia("(max-width:550px)");
  let staticFund, staticZoom = 1, staticAnchor;

  function zoomStatic(next) {
    hidePhase();
    const middle = (staticViewport.scrollLeft + staticViewport.clientWidth / 2) / staticPlot.clientWidth;
    staticZoom = Math.max(1, Math.min(128, next));
    staticPlot.style.width = `${staticZoom * 100}%`;
    staticViewport.scrollLeft = staticZoom === 1 ? 0 :
      (staticAnchor ?? middle) * staticPlot.clientWidth - staticViewport.clientWidth / 2;
    find("static-zoom-out").disabled = staticZoom === 1;
    find("static-zoom-in").disabled = staticZoom === 128;
  }

  function renderStaticPhases() {
    const {chartWeeks, alignmentPhases} = staticFund || {};
    const image = find("static-phases");
    image.replaceChildren();
    if (!chartWeeks || !alignmentPhases) return;
    const axisWidth = (compactChart.matches ? .83 : .9) - .035;
    const position = index => 100 * (.035 + (index + 2) / (chartWeeks + 3) * axisWidth);
    for (const phase of alignmentPhases) {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("aria-label", `공세 ${phase.start}부터 ${phase.end}까지 상세`);
      button.setAttribute("aria-describedby", tooltip.id);
      const from = position(Math.max(0, phase.range[0]) - .5);
      const to = position(phase.range[1] + .5);
      button.style.left = `${from}%`;
      button.style.width = `${to - from}%`;
      const label = document.createElement("span");
      label.className = "weekly-static-phase-caption";
      label.setAttribute("aria-hidden", "true");
      const duration = document.createElement("span");
      duration.className = "weekly-static-phase-duration";
      duration.textContent = `${phase.months.toFixed(1)}개월`;
      const gain = document.createElement("span");
      gain.textContent = peakLabel(phase.peak.return);
      label.append(duration, gain);
      button.append(label);
      const reveal = event => {
        const bounds = fallback.getBoundingClientRect(), area = button.getBoundingClientRect();
        const usePointer = event.type === "pointerenter" || (event.type === "click" && event.detail !== 0);
        const x = usePointer ? event.clientX - bounds.left : area.left + area.width / 2 - bounds.left;
        const y = usePointer ? event.clientY - bounds.top : area.top - bounds.top + 8;
        if (event.type === "click") staticAnchor = (from + to) / 200;
        showPhase(phase, fallback, x, y);
      };
      for (const type of ["pointerenter", "focus", "click"]) button.addEventListener(type, reveal);
      for (const type of ["pointerleave", "blur"]) button.addEventListener(type, hidePhase);
      image.append(button);
    }
  }
  compactChart.addEventListener("change", () => {
    hidePhase();
    renderStaticPhases();
  });
  for (const host of [plot, fallback]) host.addEventListener("keydown", event => {
    if (event.key === "Escape") hidePhase();
  });
  find("static-zoom-in").addEventListener("click", () => zoomStatic(staticZoom * 1.55));
  find("static-zoom-out").addEventListener("click", () => zoomStatic(staticZoom / 1.55));
  find("static-fit").addEventListener("click", () => { staticAnchor = undefined; zoomStatic(1); });
  staticViewport.addEventListener("scroll", hidePhase, {passive: true});

  function fit() {
    if (chart) chart.timeScale().fitContent();
  }

  function zoom(factor) {
    const scale = chart?.timeScale();
    const range = scale?.getVisibleLogicalRange();
    if (!range) return;
    const width = Math.max(2, (range.to - range.from) * factor);
    if (width >= count - 1) return fit();
    const center = (range.from + range.to) / 2;
    const from = Math.max(0, Math.min(center - width / 2, count - 1 - width));
    scale.setVisibleLogicalRange({from, to: from + width});
  }

  find("zoom-in").addEventListener("click", () => zoom(0.65));
  find("zoom-out").addEventListener("click", () => zoom(1.5));
  find("fit").addEventListener("click", fit);
  expand.addEventListener("click", event => {
    event.preventDefault();
    hidePhase();
    find("chart-dialog-title").textContent = find("detail-title").textContent;
    find("chart-dialog-body").append(interactive.hidden ? fallback : interactive);
    dialog.showModal();
  });
  dialog.addEventListener("close", () => {
    hidePhase();
    find("chart-home").append(...find("chart-dialog-body").children);
    expand.focus();
  });

  return async (dataPath, fund, date, version) => {
    const token = ++request;
    hidePhase();
    staticFund = fund;
    renderStaticPhases();
    interactive.hidden = true;
    fallback.hidden = false;
    staticAnchor = undefined;
    zoomStatic(1);
    if (!fund.series) return;
    try {
      await Promise.all([
        loadScript("vendor/lightweight-charts/lightweight-charts.standalone.production.js"),
        loadScript(`${dataPath}${fund.series}?v=${version}`),
      ]);
      if (token !== request) return;
      const source = window.KD_WEEKLY_SERIES?.[fund.ticker];
      if (source?.date !== date || !source.points.length) return;
      const points = source.points;
      alignmentBands = fund.alignmentPhases || [];
      count = points.length;
      byDate = new Map(points.map((point, i) => [point[0], {
        point, previousClose: i === 0 ? source.previousClose : points[i - 1][4],
        phase: fund.alignmentPhases?.find(({range: [start, end]}) => i >= start && i <= end),
      }]));
      const latestDate = points.at(-1)[0];
      latest = byDate.get(latestDate);
      interactive.hidden = false;
      if (!chart) initChart();
      candle.setData(points.map(([time, open, high, low, close]) =>
        close == null ? {time} : {time, open, high, low, close}));
      averages.forEach((series, i) => series.setData(points.map(point => point[i+5] == null
        ? {time: point[0]} : {time: point[0], value: point[i+5]})));
      inspect(latestDate);
      fallback.hidden = true;
      requestAnimationFrame(() => { if (token === request) fit(); });
    } catch {
      if (token === request) interactive.hidden = true;
    }
  };
}
