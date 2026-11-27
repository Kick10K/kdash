function stockLink(name, ticker) {
  const label = name || ticker;
  if (!label) return "–";
  const escaped = String(label).replace(/[&<>"]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;"}[c]));
  const code = ticker || (/^[0-9A-Z]{6}$/.test(name) ? name : "");
  const url = code
    ? `https://m.stock.naver.com/domestic/stock/${encodeURIComponent(code)}/total?domesticStockExchange=KRX`
    : `https://m.stock.naver.com/search?q=${encodeURIComponent(name)}`;
  return `<a class="stock-link" href="${url}" target="_blank" rel="noopener noreferrer" title="네이버 증권에서 ${escaped} 보기">${escaped}</a>`;
}
