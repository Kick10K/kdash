"use strict";

window.KDMemoryImport = (() => {
  const products = {
    "ddr4-8gb": ["DDR4 8Gb (1Gx8) 3200", "DRAM 현물", "#527ee0"],
    "ddr5-16gb": ["DDR5 16Gb (2Gx8) 4800/5600", "DRAM 현물", "#8b68d4"],
    "ddr4-16gb-sodimm": ["DDR4 16GB SO-DIMM", "DRAM 고정거래가", "#907341"],
    "ddr5-8gb-sodimm": ["DDR5 8GB SO-DIMM", "DRAM 고정거래가", "#b07244"],
    "mlc-64gb": ["MLC 64Gb 8GBx8", "NAND 칩 현물", "#258595"],
    "nand-128gb": ["NAND 128Gb 16Gx8 MLC", "NAND 고정거래가", "#32966f"],
    "ddr5-udimm": ["DDR5 UDIMM 16GB 4800/5600", "DRAM 모듈 현물", "#487bb2"],
    "ddr5-rdimm": ["DDR5 RDIMM 32GB 4800/5600", "DRAM 모듈 현물", "#9564a2"],
  };
  const storageKey = "kd_memory_weekly_csv_v1";
  let series = {};
  try { series = JSON.parse(localStorage.getItem(storageKey)) || {}; } catch {}
  function loadCsv(name, contents) {
    const match = /^(.+)-weekly-\d{4}-\d{2}-\d{2}\.csv$/i.exec(name);
    const key = match?.[1]?.toLowerCase();
    if (!Object.hasOwn(products, key)) throw new Error("지원 품목과 파일명이 일치하지 않습니다.");
    const lines = contents.replace(/^\uFEFF/, "").trim().split(/\r?\n/);
    const header = lines.shift().split(",").map(value => value.trim());
    const dateColumn = header.indexOf("date");
    const priceColumn = header.includes("price_usd") ? header.indexOf("price_usd") : header.indexOf("price_usd_anchor");
    if (dateColumn < 0 || priceColumn < 0) throw new Error("날짜 또는 가격 열이 없습니다.");
    const records = {};
    for (const line of lines) {
      if (!line.trim()) continue;
      const cells = line.split(",");
      const stamp = cells[dateColumn]?.trim();
      const price = cells[priceColumn]?.trim();
      const parsed = /^\d{4}-\d{2}-\d{2}$/.test(stamp) ? new Date(stamp + "T00:00:00Z") : null;
      if (!parsed || !Number.isFinite(+parsed) || parsed.toISOString().slice(0, 10) !== stamp ||
          !/^\d+(?:\.\d+)?$/.test(price) || !Number.isFinite(+price) || +price <= 0 || stamp in records) {
        throw new Error("날짜·가격 형식 또는 중복 날짜를 확인해 주세요.");
      }
      records[stamp] = {usd: Number(price)};
    }
    if (!Object.keys(records).length) throw new Error("가격 행이 없습니다.");
    return [key, records];
  }

  function summary() {
    const current = Object.values(series);
    return `CSV ${current.length}개 품목 · ${current.reduce((n, rows) => n + Object.keys(rows).length, 0)}개 가격 기록`;
  }

  function bind(onChange) {
    const input = document.querySelector("#memory-csv-files");
    if (!input) return;
    const status = document.querySelector("#memory-csv-status");
    const clear = document.querySelector("#memory-csv-clear");
    const refresh = message => {
      clear.hidden = !Object.keys(series).length;
      status.textContent = [Object.keys(series).length ? summary() : "", message].filter(Boolean).join(" · ");
    };
    refresh("");
    input.addEventListener("change", async () => {
      const files = [...input.files];
      input.value = "";
      const results = await Promise.allSettled(files.map(async file => loadCsv(file.name, await file.text())));
      let loaded = 0;
      const errors = [];
      results.forEach((result, i) => {
        if (result.status === "fulfilled") {
          const [key, records] = result.value;
          series[key] = records;
          loaded++;
        } else {
          errors.push(files[i].name + " " + result.reason.message);
        }
      });
      if (loaded) {
        try { localStorage.setItem(storageKey, JSON.stringify(series)); }
        catch { errors.push("브라우저 저장 공간을 사용할 수 없어 이 화면에만 표시합니다."); }
        onChange();
      }
      refresh(errors.join(" · "));
    });
    clear.addEventListener("click", () => {
      series = {};
      try { localStorage.removeItem(storageKey); } catch {}
      refresh("");
      onChange();
    });
  }

  // Local HTML previews can supply CSV text without writing it to browser storage.
  function preview(files) {
    for (const [name, contents] of Object.entries(files)) {
      const [key, records] = loadCsv(name, contents);
      series[key] = records;
    }
  }

  function entries() {
    return Object.entries(products).flatMap(([key, product]) => series[key] ? [[...product, series[key]]] : []);
  }

  return {bind, entries, preview};
})();
