"use strict";

(() => {
  const byId = id => document.getElementById(id);
  const dialog = byId("usStockFinder");
  const query = byId("usStockQuery");
  const results = byId("usStockResults");
  const status = byId("usStockStatus");
  const matches = byId("usStockMatches");
  const holdings = byId("weekly-holdings");
  const highlights = document.head.appendChild(document.createElement("style"));
  const aliases = {
    NVDA:"엔비디아", AAPL:"애플", MSFT:"마이크로소프트", TSLA:"테슬라",
    AMZN:"아마존", GOOGL:"구글 알파벳", GOOG:"구글 알파벳", META:"메타",
    AVGO:"브로드컴", AMD:"에이엠디", INTC:"인텔", MU:"마이크론",
    PLTR:"팔란티어", TSM:"티에스엠씨", ORCL:"오라클", NFLX:"넷플릭스"
  };
  let stocks;

  function indexStocks(books) {
    const index = new Map();
    for (const [fund, book] of Object.entries(books)) {
      for (const [name, ticker, weight] of book.positions) {
        const key = ticker || name;
        if (!index.has(key)) index.set(key, {name, ticker, funds:[]});
        index.get(key).funds.push({fund, weight, date:book.date});
      }
    }
    return [...index.values()];
  }

  function button(label, action) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "close";
    item.textContent = label;
    item.onclick = action;
    return item;
  }

  function clear() {
    highlights.textContent = "";
    matches.hidden = true;
    delete holdings.dataset.stock;
    holdings.querySelector(".us-stock-hit")?.classList.remove("us-stock-hit");
  }

  function choose(stock) {
    clear();
    dialog.close();
    holdings.dataset.stock = stock.ticker || stock.name;
    const funds = stock.funds.sort((a,b) => b.weight-a.weight);
    byId("usStockName").replaceChildren(usQuoteLink([stock.name, stock.ticker].filter(Boolean).join(" · "), stock.ticker),
      " · " + funds.length + "개 ETF");
    const selectors = funds.map(({fund}) => `[data-ticker="${CSS.escape(fund)}"]`);
    highlights.textContent = selectors.join(",") +
      "{background:#ffe27f!important;color:#392600!important;border-radius:4px}" +
      selectors.map(s=>s+" small").join(",") + "{color:#574200}";
    const names = new Map(window.KD_US_WEEKLY.funds.flatMap(f =>
      [f, ...f.alternatives || []].map(item => [item.ticker, item.name])));
    byId("usStockFunds").replaceChildren(...funds.map(({fund, weight, date}) => {
      const item = button(`${names.get(fund) || ""} ${fund} · ${weight.toFixed(2)}%`, () => {
        document.dispatchEvent(new CustomEvent("us-stock-fund", {detail:fund}));
      });
      const stamp = document.createElement("small");
      stamp.textContent = date;
      item.append(stamp);
      return item;
    }));
    matches.hidden = false;
    matches.scrollIntoView({block:"center"});
    byId("usStockFunds").firstElementChild.focus({preventScroll:true});
  }

  function search() {
    const term = query.value.trim().toUpperCase();
    results.replaceChildren();
    if (!stocks || !window.KD_US_WEEKLY || !term) {
      status.textContent = stocks && window.KD_US_WEEKLY ? "최근 공개된 ETF 구성종목에서 검색합니다." : "구성종목을 불러오는 중입니다.";
      return;
    }
    const hits = stocks.filter(({ticker, name}) =>
      ticker?.toUpperCase().includes(term) || name.toUpperCase().includes(term) || aliases[ticker]?.includes(term));
    const score = ({ticker}) => ticker === term ? 2 : ticker?.startsWith(term) ? 1 : 0;
    hits.sort((a,b) => score(b)-score(a) || b.funds.length-a.funds.length);
    status.textContent = hits.length ? `${hits.length}개 종목` : "검색 결과가 없습니다.";
    for (const stock of hits.slice(0,50)) {
      const row = document.createElement("div");
      const label = [stock.ticker, stock.name].filter(Boolean).join(" · ");
      row.append(usQuoteLink(label, stock.ticker), button(stock.funds.length+"개 ETF 보기", () => choose(stock)));
      results.append(row);
    }
  }

  function open() {
    if (dialog.open) return dialog.close();
    dialog.showModal();
    query.select();
    search();
    if (stocks) return;
    if (window.KD_WEEKLY_HOLDINGS) {
      stocks = indexStocks(window.KD_WEEKLY_HOLDINGS);
      search();
      return;
    }
    const script = document.createElement("script");
    script.src = "data/us-weekly/holdings.js?v=" + Date.now();
    script.onload = () => {
      stocks = indexStocks(window.KD_WEEKLY_HOLDINGS);
      search();
    };
    script.onerror = () => { status.textContent = "구성종목을 불러오지 못했습니다. 다시 열어 주세요."; };
    document.head.append(script);
  }

  byId("usStockFind").onclick = open;
  window.addEventListener("load", () => { if (dialog.open) search(); });
  byId("usStockClear").onclick = clear;
  query.oninput = search;
  query.onkeydown = event => {
    if (event.key === "Enter" && !event.isComposing) results.querySelector("button")?.click();
  };
  document.addEventListener("keydown", event => {
    if (event.ctrlKey && event.shiftKey && !event.metaKey && !event.altKey && event.code === "KeyF" && !event.repeat) {
      event.preventDefault();
      open();
    }
  });
})();
