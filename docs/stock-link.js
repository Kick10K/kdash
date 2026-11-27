function stockLink(name, ticker) {
  const label = name || ticker;
  if (!label) return "–";
  const escaped = String(label).replace(/[&<>"]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;"}[c]));
  const query = encodeURIComponent(ticker || name);
  return `<a class="stock-link" href="https://m.stock.naver.com/search?q=${query}" target="_blank" rel="noopener noreferrer" title="네이버 증권에서 ${escaped} 검색">${escaped}</a>`;
}
