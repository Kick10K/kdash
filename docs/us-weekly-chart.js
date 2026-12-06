"use strict";

function createWeeklyChart(find, formatPrice) {
  const interactive = find("interactive"), fallback = find("static");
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

  function alignmentLabel(months, change) {
    const direction = change > 0 ? "상승" : change < 0 ? "하락" : "보합";
    return `${months.toFixed(1)}개월(${Math.abs(change).toFixed(1)}%${direction})`;
  }

  function attachAlignmentBands(fill, ink, fontFamily) {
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
          for (const [start, end, months, change] of alignmentBands) {
            const from = scale.logicalToCoordinate(start) - halfBar;
            const to = scale.logicalToCoordinate(end) + halfBar;
            const left = Math.max(0, from), right = Math.min(mediaSize.width, to);
            if (right <= left) continue;
            context.fillRect(left, 0, right - left, mediaSize.height);
            visible.push({from, to, left, right, months, change});
          }
          const laneEnds = [-Infinity, -Infinity];
          for (const {from, to, left, right, months, change} of visible) {
            if (right - left < 14) continue;
            const label = alignmentLabel(months, change);
            const halfLabel = context.measureText(label).width / 2 + 4;
            if (2 * halfLabel > mediaSize.width) continue;
            const center = Math.max(halfLabel, Math.min(mediaSize.width - halfLabel, (left + right) / 2));
            const lane = laneEnds.findIndex(end => end + 6 <= Math.min(left, center - halfLabel));
            if (lane < 0) continue;
            laneEnds[lane] = Math.max(right, center + halfLabel);
            const inline = Math.min(center - left, right - center) >= halfLabel + 10;
            const labelY = 15 + lane * 25;
            const y = labelY + (inline ? 0 : 10);
            context.beginPath();
            context.moveTo(left + 4, y);
            if (inline) {
              context.lineTo(center - halfLabel, y);
              context.moveTo(center + halfLabel, y);
            }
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
            context.fillStyle = fill;
            context.fillRect(center - halfLabel, labelY - 6, 2 * halfLabel, 12);
            context.fillStyle = ink;
            context.fillText(label, center, labelY);
          }
        });
      },
    };
    const view = {zOrder: () => "bottom", renderer: () => renderer};
    candle.attachPrimitive({paneViews: () => [view]});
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

  function inspect(time) {
    const date = time && typeof time === "object"
      ? [time.year, String(time.month).padStart(2, "0"), String(time.day).padStart(2, "0")].join("-") : time;
    const entry = byDate.get(date) || latest;
    if (entry === inspected) return;
    inspected = entry;
    const {point, previousClose, alignment} = entry;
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
    if (alignment) {
      const phase = document.createElement("span");
      phase.textContent = `정배열 ${alignmentLabel(alignment[2], alignment[3])}`;
      readout.append(phase);
    }
  }

  function initChart() {
    const {createChart, CandlestickSeries, LineSeries, CrosshairMode} = window.LightweightCharts;
    const theme = getComputedStyle(document.body);
    const color = name => theme.getPropertyValue(name).trim();
    chart = createChart(find("chart-canvas"), {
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
    attachAlignmentBands(color("--ok-soft"), color("--ok"), theme.fontFamily);
    averages = colors.map(color => chart.addSeries(LineSeries, {
      color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false,
    }));
    chart.subscribeCrosshairMove(event => inspect(event.time));
    chart.subscribeClick(event => { if (event.time) inspect(event.time); });
  }

  function fit() {
    if (chart) chart.timeScale().fitContent();
  }

  function zoom(factor) {
    const scale = chart?.timeScale();
    const range = scale?.getVisibleLogicalRange();
    if (!range) return;
    const width = Math.max(6, (range.to - range.from) * factor);
    if (width >= count - 1) return fit();
    const center = (range.from + range.to) / 2;
    const from = Math.max(0, Math.min(center - width / 2, count - 1 - width));
    scale.setVisibleLogicalRange({from, to: from + width});
  }

  find("zoom-in").addEventListener("click", () => zoom(0.65));
  find("zoom-out").addEventListener("click", () => zoom(1.5));
  find("fit").addEventListener("click", fit);
  expand.addEventListener("click", event => {
    if (interactive.hidden) return;
    event.preventDefault();
    find("chart-dialog-title").textContent = find("detail-title").textContent;
    find("chart-dialog-body").append(interactive);
    dialog.showModal();
  });
  dialog.addEventListener("close", () => {
    find("chart-home").append(interactive);
    expand.focus();
  });

  return async (dataPath, fund, date, version) => {
    const token = ++request;
    interactive.hidden = true;
    fallback.hidden = false;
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
      alignmentBands = (source.alignmentBands || []).filter(band => band.length === 4);
      count = points.length;
      byDate = new Map(points.map((point, i) => [point[0], {
        point, previousClose: i === 0 ? source.previousClose : points[i - 1][4],
        alignment: alignmentBands.find(([start, end]) => i >= start && i <= end),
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
