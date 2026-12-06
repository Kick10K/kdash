"use strict";

function createWeeklyChart(find, formatPrice) {
  const interactive = find("interactive"), fallback = find("static");
  const readout = find("price-readout"), dialog = find("chart-dialog");
  const expand = find("expand");
  const colors = ["#2181cc", "#159477", "#b47518", "#9262b3"];
  const periods = [4, 13, 26, 52];
  const requests = new Map();
  let chart, candle, averages, byDate, latest, inspected, count, request = 0;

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
    const point = byDate.get(date) || latest;
    if (point === inspected) return;
    inspected = point;
    const [day, open, high, low, close, ...means] = point;
    const price = value => value == null ? "–" : formatPrice(value);
    const fields = [["시", open], ["고", high], ["저", low], ["종", close],
      ...periods.map((period, i) => [`${period}주`, means[i]])];
    const heading = document.createElement("b");
    heading.textContent = `${day} ET`;
    readout.replaceChildren(heading, ...fields.map(([label, value]) => {
      const span = document.createElement("span");
      span.textContent = `${label} ${price(value)}`;
      return span;
    }));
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
      count = points.length;
      byDate = new Map(points.map(point => [point[0], point]));
      latest = points.at(-1);
      interactive.hidden = false;
      if (!chart) initChart();
      candle.setData(points.map(([time, open, high, low, close]) =>
        close == null ? {time} : {time, open, high, low, close}));
      averages.forEach((series, i) => series.setData(points.map(point => point[i+5] == null
        ? {time: point[0]} : {time: point[0], value: point[i+5]})));
      inspect(latest[0]);
      fallback.hidden = true;
      requestAnimationFrame(() => { if (token === request) fit(); });
    } catch {
      if (token === request) interactive.hidden = true;
    }
  };
}
