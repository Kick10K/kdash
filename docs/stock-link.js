const naverMobile = navigator.userAgentData?.mobile ||
  /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent) ||
  (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
const naverStockPage = naverMobile ? "m.stock.naver.com/domestic/stock/" : "stock.naver.com/domestic/stock/";
const naverStockTab = naverMobile ? "total" : "price";

function stockLink(name, ticker) {
  const label = name || ticker;
  if (!label) return "–";
  const escaped = String(label).replace(/[&<>"]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;"}[c]));
  const code = ticker || (/^[0-9A-Z]{6}$/.test(name) ? name : "");
  const url = code
    ? `https://${naverStockPage}${encodeURIComponent(code)}/${naverStockTab}?domesticStockExchange=KRX`
    : `https://m.stock.naver.com/search?q=${encodeURIComponent(name)}`;
  return `<a class="stock-link" href="${url}" target="_blank" rel="noopener noreferrer" title="네이버 증권에서 ${escaped} 보기">${escaped}</a>`;
}
