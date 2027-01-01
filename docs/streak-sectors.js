"use strict";

function groupStreakSectors(streaks, snapshots) {
  const sectors = new Map();
  const stocks = new Map();
  const count = snapshots.length;
  snapshots.forEach((snapshot, day) => {
    for (const [ticker, , name, , , net] of [...snapshot.KS, ...snapshot.KQ]) {
      if (!Number.isFinite(net)) throw Error("기관 순매수 누락");
      if (!sectors.has(name)) {
        sectors.set(name, {name, daily:Array(count).fill(0), early:[], confirm:[]});
      }
      const sector = sectors.get(name);
      sector.daily[day] += net;
      if (!stocks.has(ticker)) stocks.set(ticker, {net:0});
      const stock = stocks.get(ticker);
      stock.net += net;
      if (day === count - 1) stock.sector = sector;
    }
  });
  for (const key of ["early","confirm"]) {
    for (const row of streaks[key]) {
      const stock = stocks.get(row.t);
      if (!stock?.sector) throw Error("종목 분류 누락");
      stock.sector[key].push({...row, net:stock.net});
    }
  }
  const sum = values => values.reduce((a,b) => a+b, 0);
  const groups = [...sectors.values()].filter(s => s.early.length || s.confirm.length);
  for (const group of groups) {
    group.positive = group.daily.filter(net => net > 0).length;
    group.total = sum(group.daily);
    group.four = group.early.filter(row => row.days === 4).length;
    group.earlyNet = sum(group.early.map(row => row.net));
    group.confirmNet = sum(group.confirm.map(row => row.net));
  }
  return {
    early:groups.filter(s => s.early.length).sort((a,b) =>
      b.positive-a.positive || b.four-a.four || b.confirm.length-a.confirm.length || b.total-a.total),
    confirm:groups.filter(s => s.confirm.length).sort((a,b) =>
      b.confirm.length-a.confirm.length || b.confirmNet-a.confirmNet),
  };
}

function createStreakSectors({loadScript,loadRotationStocks,stockLink,esc,fN,fP}) {
  const meta = document.getElementById("streakSectorMeta");
  const container = document.getElementById("streakSectorGroups");
  const panel = document.getElementById("streakSectors");
  let active, sources;
  const money = value => {
    const rounded = Number((value/100).toFixed(2));
    const tone = rounded > 0 ? "up" : rounded < 0 ? "dn" : "mut";
    return '<span class="'+tone+'">'+(rounded > 0 ? "+" : "")+fN(rounded,2)+'</span>';
  };
  container.addEventListener("click", event => {
    const button = event.target.closest("button[aria-expanded]");
    if (!button) return;
    const detail = button.closest("tr").nextElementSibling;
    detail.hidden = !detail.hidden;
    button.setAttribute("aria-expanded",String(!detail.hidden));
  });

  function table(groups, key, dates) {
    const early = key === "early";
    const title = early ? "3~4일 → 5일 진입 후보" : "5일 이상 연속 순매수";
    const count = groups.reduce((n,s) => n+s[key].length,0);
    const rows = groups.map(group => {
      const stocks = group[key];
      const detail = stocks.map(row =>
        '<div class="streak-stock"><span>'+stockLink(row.n,row.t)+' · '+row.days+'일 · 강도 '+fP(row.s,2,false)+'</span>'+
        '<span>기간 순매수 '+money(row.net)+'억원</span></div>').join("");
      const daily = group.daily.map((net,i) => dates[i].slice(5)+' '+money(net)).join(" · ");
      return '<tr><td class="l"><button type="button" aria-expanded="false">'+esc(group.name)+'</button></td>'+
        (early ? '<td>'+group.four+' / '+(stocks.length-group.four)+'</td><td>'+group.confirm.length+'</td>'
          : '<td>'+stocks.length+'</td>')+
        '<td>'+group.positive+'/'+dates.length+'</td><td>'+money(group.total)+'</td>'+
        '<td>'+money(early?group.earlyNet:group.confirmNet)+'</td></tr>'+
        '<tr hidden class="streak-detail"><td colspan="'+(early?6:5)+'"><div class="sub">업종 일별 순매수(억원) · '+daily+'</div>'+detail+'</td></tr>';
    }).join("");
    return '<section><div class="sh"><h3>'+title+'</h3><span class="meta">'+groups.length+'개 섹터 · '+count+'종목</span></div>'+
      '<div class="tw"><table data-fixed-order aria-label="'+title+'"><thead><tr><th class="l">소분류</th>'+
      (early?'<th>4일 / 3일</th><th>5일+</th>':'<th>종목 수</th>')+
      '<th>업종 매수일</th><th>업종 전체</th><th>선별 종목</th></tr></thead><tbody>'+rows+'</tbody></table></div></section>';
  }

  return async function render({D, dates, src}) {
    panel.hidden = src !== "data/";
    if (panel.hidden || active === D) return;
    active = D;
    container.replaceChildren();
    meta.textContent = "소분류별 기관 수급을 불러오는 중…";
    try {
      // The market series distinguishes Kiwoom net values from KRX buy/sell pairs.
      if (!window.KD_MARKET_FLOWS) {
        sources ??= loadScript(src+"market-flow-trends.js").catch(error => {sources=undefined;throw error;});
        await sources;
      }
      const selected = [];
      const combined = Boolean(D.flowSource);
      for (let i=dates.indexOf(D.date); i>=0 && selected.length<4; i--) {
        const market = window.KD_MARKET_FLOWS?.[dates[i]]?.KS;
        if (!market || Number.isFinite(market.institutionNet) !== combined) break;
        selected.unshift(dates[i]);
      }
      if (!selected.length) throw Error("수급 기준일 누락");
      const snapshots = await Promise.all(selected.map(loadRotationStocks));
      if (active !== D) return;
      const groups = groupStreakSectors(D.streaks,snapshots);
      meta.textContent = selected[0]+" ~ "+D.date+" · "+selected.length+"거래일 · "+
        (D.flowSource || "KRX")+" · 순매수 억원 · 소분류 클릭 시 종목 보기";
      container.innerHTML = table(groups.early,"early",selected)+table(groups.confirm,"confirm",selected);
    } catch {
      if (active !== D) return;
      active = undefined;
      meta.textContent = D.date+" 기준 소분류별 수급 자료를 불러오지 못했습니다.";
    }
  };
}
