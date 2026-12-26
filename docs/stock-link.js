const naverMobile = navigator.userAgentData?.mobile ||
  /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent) ||
  (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
const naverDomesticPage = naverMobile ? "m.stock.naver.com/domestic/" : "stock.naver.com/domestic/";
const naverDomesticTab = naverMobile ? "total" : "price";

function stockLink(name, ticker, title) {
  const label = name || ticker;
  if (!label) return "–";
  const escape = value => String(value).replace(/[&<>"]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;"}[c]));
  const escaped = escape(label);
  const code = ticker || (/^[0-9A-Z]{6}$/.test(name) ? name : "");
  const url = code
    ? `https://${naverDomesticPage}stock/${encodeURIComponent(code)}/${naverDomesticTab}?domesticStockExchange=KRX`
    : `https://m.stock.naver.com/search?q=${encodeURIComponent(name)}`;
  return `<a class="stock-link" href="${url}" target="_blank" rel="noopener noreferrer" title="${title ? escape(title) : `네이버 증권에서 ${escaped} 보기`}">${escaped}</a>`;
}

function indexLink(name, code) {
  const url = `https://${naverDomesticPage}index/${encodeURIComponent(code)}/${naverDomesticTab}`;
  return `<a class="stock-link" href="${url}" target="_blank" rel="noopener noreferrer">${name}</a>`;
}
