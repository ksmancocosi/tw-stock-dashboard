/* ==========================================================================
   Taiwan Stock Monitoring Dashboard — Frontend Logic
   ========================================================================== */

(() => {
  "use strict";

  const state = {
    data: null,
    selectedStockIdx: 0,
    selectedEtfIdx: 0,
    activeStockTab: "panel-stock-fund",
    activeEtfTab: "panel-etf-holdings",
    chart: null,
    chartResizeObserver: null,
  };

  // ---------- Formatters & Helpers ----------

  const esc = (str) =>
    String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const fmtNum = (n, digits = 2) => {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "--";
    return Number(n).toLocaleString("zh-TW", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
  };

  const fmtInt = (n) => {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "--";
    return Math.round(Number(n)).toLocaleString("zh-TW");
  };

  const fmtSigned = (n, digits = 2, suffix = "") => {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "--";
    const num = Number(n);
    const sign = num > 0 ? "+" : "";
    return `${sign}${fmtNum(num, digits)}${suffix}`;
  };

  const dirClass = (n) => {
    if (n === null || n === undefined || Number(n) === 0) return "flat";
    return Number(n) > 0 ? "up" : "down";
  };

  const chipDirClass = (n) => {
    if (n === null || n === undefined || Number(n) === 0) return "is-flat";
    return Number(n) > 0 ? "is-up" : "is-down";
  };

  const shortDate = (iso) => {
    if (!iso || iso.length < 10) return iso || "--";
    return iso.slice(5).replace("-", "/");
  };

  // ---------- Theme Toggle (Modern Web Guidance 2-state pattern) ----------

  const themeMeta = document.querySelector('meta[name="color-scheme"]');
  const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");

  function getResolvedTheme() {
    let stored = null;
    try {
      stored = localStorage.getItem("color-scheme");
    } catch (_) {}
    if (stored === "dark" || stored === "light") return stored;
    return darkQuery.matches ? "dark" : "light";
  }

  function applyTheme(storedVal) {
    themeMeta.content = storedVal || "light dark";
    if (state.data && state.activeStockTab === "panel-stock-tech") {
      renderKlineChart(state.data.stocks[state.selectedStockIdx]);
    }
  }

  function initThemeToggle() {
    const btn = document.getElementById("theme-toggle");
    if (!btn) return;
    btn.addEventListener("click", () => {
      const current = getResolvedTheme();
      const target = current === "dark" ? "light" : "dark";
      const system = darkQuery.matches ? "dark" : "light";
      try {
        if (target === system) {
          localStorage.removeItem("color-scheme");
          applyTheme(null);
        } else {
          localStorage.setItem("color-scheme", target);
          applyTheme(target);
        }
      } catch (_) {
        applyTheme(target);
      }
    });

    window.addEventListener("storage", (ev) => {
      if (ev.key === "color-scheme") {
        applyTheme(ev.newValue);
      }
    });

    darkQuery.addEventListener("change", () => {
      if (state.data && state.activeStockTab === "panel-stock-tech") {
        renderKlineChart(state.data.stocks[state.selectedStockIdx]);
      }
    });
  }

  // ---------- SVG Sparkline Builder ----------

  function buildSparkline(values, strokeColor, height = 36, width = 92) {
    const clean = values.filter((v) => typeof v === "number" && !Number.isNaN(v));
    if (clean.length < 2) return "";
    const min = Math.min(...clean);
    const max = Math.max(...clean);
    const span = max - min || 1;
    const pad = 3;
    const pts = clean.map((v, i) => {
      const x = pad + (i / (clean.length - 1)) * (width - pad * 2);
      const y = height - pad - ((v - min) / span) * (height - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const lastPt = pts[pts.length - 1].split(",");
    return `
      <svg viewBox="0 0 ${width} ${height}" width="100%" height="100%" preserveAspectRatio="none" aria-hidden="true">
        <polyline fill="none" stroke="${strokeColor}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" points="${pts.join(" ")}"/>
        <circle cx="${lastPt[0]}" cy="${lastPt[1]}" r="2.6" fill="${strokeColor}"/>
      </svg>
    `;
  }

  // ---------- Section 1: Indices & Risk Gauge ----------

  function renderIndices(indices) {
    const grid = document.getElementById("indices-grid");
    const cards = [];

    // 1. TAIEX
    const tw = indices?.taiex || {};
    const twDir = dirClass(tw.change);
    const twStroke = twDir === "up" ? "var(--up)" : twDir === "down" ? "var(--down)" : "var(--flat)";
    cards.push(`
      <article class="index-card">
        <div class="index-top">
          <div class="index-title"><span>${esc(tw.name || "加權指數")}</span><span class="index-code mono">TAIEX</span></div>
          <span class="badge-muted mono">${esc(shortDate(tw.date))}</span>
        </div>
        <div class="index-body">
          <div>
            <div class="index-price mono">${fmtNum(tw.price, 2)}</div>
            <div class="index-change mono ${twDir}">
              <span>${tw.change > 0 ? "▲" : tw.change < 0 ? "▼" : "—"} ${fmtSigned(tw.change, 2)}</span>
              <span>(${fmtSigned(tw.changePct, 2, "%")})</span>
            </div>
          </div>
          <div class="index-spark">${buildSparkline((tw.history || []).map((x) => x.close), twStroke)}</div>
        </div>
        <div class="index-foot mono">
          <span>成交 ${fmtNum(tw.turnoverBillion, 0)} 億</span>
          <span>MA20 ${fmtNum(tw.ma20, 0)}</span>
        </div>
      </article>
    `);

    // 2. TPEx
    const otc = indices?.tpex || {};
    const otcDir = dirClass(otc.change);
    const otcStroke = otcDir === "up" ? "var(--up)" : otcDir === "down" ? "var(--down)" : "var(--flat)";
    cards.push(`
      <article class="index-card">
        <div class="index-top">
          <div class="index-title"><span>${esc(otc.name || "櫃買指數")}</span><span class="index-code mono">TPEx</span></div>
          <span class="badge-muted mono">${esc(shortDate(otc.date))}</span>
        </div>
        <div class="index-body">
          <div>
            <div class="index-price mono">${fmtNum(otc.price, 2)}</div>
            <div class="index-change mono ${otcDir}">
              <span>${otc.change > 0 ? "▲" : otc.change < 0 ? "▼" : "—"} ${fmtSigned(otc.change, 2)}</span>
              <span>(${fmtSigned(otc.changePct, 2, "%")})</span>
            </div>
          </div>
          <div class="index-spark">${buildSparkline((otc.history || []).map((x) => x.close), otcStroke)}</div>
        </div>
        <div class="index-foot mono">
          <span>中小型股指標</span>
          <span>當月樣本 ${(otc.history || []).length} 日</span>
        </div>
      </article>
    `);

    // 3. TAIFEX Night TXF
    const txf = indices?.txfNight || {};
    const txfDir = dirClass(txf.change);
    const txfMeta = txf.error
      ? `<span>${esc(txf.error)}</span>`
      : `<span>量 ${fmtInt(txf.volume)} 口</span><span>高 ${fmtNum(txf.high, 0)} / 低 ${fmtNum(txf.low, 0)}</span>`;
    cards.push(`
      <article class="index-card">
        <div class="index-top">
          <div class="index-title"><span>${esc(txf.name || "台指夜盤")}</span><span class="index-code mono">${esc(txf.contract || "TXF")}</span></div>
          <span class="badge-muted mono">${esc(txf.time ? txf.time.slice(0, 5) : shortDate(txf.date))}</span>
        </div>
        <div class="index-body">
          <div>
            <div class="index-price mono">${fmtNum(txf.price, 0)}</div>
            <div class="index-change mono ${txfDir}">
              <span>${txf.change > 0 ? "▲" : txf.change < 0 ? "▼" : "—"} ${fmtSigned(txf.change, 0)}</span>
              <span>(${fmtSigned(txf.changePct, 2, "%")})</span>
            </div>
          </div>
          <div class="badge-muted mono">${txf.session === "night" ? "盤後夜盤" : "一般日盤"}</div>
        </div>
        <div class="index-foot mono">${txfMeta}</div>
      </article>
    `);

    grid.innerHTML = cards.join("");
  }

  function renderRisk(risk) {
    if (!risk) return;
    const score = Math.max(0, Math.min(100, Number(risk.score ?? 50)));
    document.getElementById("risk-score").textContent = String(score);
    document.getElementById("risk-summary").textContent = risk.summary || "";

    const pill = document.getElementById("risk-pill");
    pill.textContent = risk.label || "--";
    pill.className = `risk-pill tone-${risk.tone || "neutral"}`;

    const arcLen = 276.46;
    const offset = arcLen * (1 - score / 100);
    const angle = -90 + (score / 100) * 180;
    requestAnimationFrame(() => {
      document.getElementById("gauge-arc").setAttribute("stroke-dashoffset", offset.toFixed(2));
      document.getElementById("gauge-needle").setAttribute("transform", `rotate(${angle.toFixed(1)} 110 116)`);
    });

    const list = document.getElementById("risk-factors");
    list.innerHTML = (risk.factors || [])
      .map((f) => {
        const s = Math.max(0, Math.min(100, Number(f.score ?? 50)));
        const barColor = s >= 75 ? "var(--up)" : s >= 55 ? "var(--warn)" : s <= 35 ? "var(--down)" : "var(--accent)";
        return `
          <div class="factor-row">
            <div class="factor-head">
              <span class="factor-name">${esc(f.name)}</span>
              <span class="factor-detail mono">${esc(f.detail)} (${Math.round(s)})</span>
            </div>
            <div class="factor-bar">
              <div class="factor-fill" style="width:${s}%;background:${barColor}"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  // ---------- Section 2: Margin & Institutional ----------

  function renderMargin(margin) {
    if (!margin || margin.error) {
      document.getElementById("margin-ratio").textContent = "--%";
      document.getElementById("margin-note").textContent = margin?.error || "暫無資料";
      return;
    }

    document.getElementById("margin-date").textContent = shortDate(margin.date);
    document.getElementById("margin-note").textContent = margin.note || "";
    document.getElementById("margin-ratio").textContent =
      margin.maintenanceRatio !== null ? `${fmtNum(margin.maintenanceRatio, 2)}%` : "--%";

    const chgEl = document.getElementById("margin-ratio-chg");
    if (margin.maintenanceRatioChange !== null && margin.maintenanceRatioChange !== undefined) {
      chgEl.textContent = `較前日 ${fmtSigned(margin.maintenanceRatioChange, 2, "%")}`;
      chgEl.className = `delta-chip mono ${chipDirClass(margin.maintenanceRatioChange)}`;
    } else {
      chgEl.textContent = "首日基準";
      chgEl.className = "delta-chip mono is-flat";
    }

    // Position marker along [120%, 185%]
    if (margin.maintenanceRatio !== null) {
      const pct = Math.max(2, Math.min(98, ((margin.maintenanceRatio - 120) / 65) * 100));
      document.getElementById("margin-marker").style.left = `${pct.toFixed(1)}%`;
    }

    document.getElementById("margin-stats").innerHTML = `
      <div class="mini-stat">
        <div class="mini-stat-label">上市融資餘額</div>
        <div class="mini-stat-val mono">${fmtNum(margin.marginBalanceBillion, 2)} 億</div>
        <div class="mini-stat-sub mono ${dirClass(margin.marginBalanceChangeBillion)}">
          ${fmtSigned(margin.marginBalanceChangeBillion, 2, " 億")}
        </div>
      </div>
      <div class="mini-stat">
        <div class="mini-stat-label">上市融券餘額</div>
        <div class="mini-stat-val mono">${fmtInt(margin.shortLots)} 張</div>
        <div class="mini-stat-sub mono ${dirClass(margin.shortLotsChange)}">
          ${fmtSigned(margin.shortLotsChange, 0, " 張")}
        </div>
      </div>
    `;

    const bh = margin.balanceHistory || [];
    if (bh.length >= 2) {
      const vals = bh.map((x) => x.balanceBillion);
      const minV = Math.min(...vals);
      const maxV = Math.max(...vals);
      document.getElementById("margin-bal-range").textContent = `${fmtNum(minV, 0)} ~ ${fmtNum(maxV, 0)} 億`;
      document.getElementById("margin-sparkline").innerHTML = buildSparkline(vals, "var(--accent)", 52, 320);
    }
  }

  function renderInstitutional(insti) {
    if (!insti || !insti.latest) return;
    document.getElementById("insti-date").textContent = shortDate(insti.date);

    const lt = insti.latest;
    const cells = [
      { label: "外資", val: lt.foreign },
      { label: "投信", val: lt.trust },
      { label: "自營商", val: lt.dealer },
      { label: "合計", val: lt.total },
    ];
    document.getElementById("insti-today").innerHTML = cells
      .map(
        (c) => `
        <div class="insti-cell">
          <div class="insti-cell-label">${c.label}</div>
          <div class="insti-cell-val mono ${dirClass(c.val)}">${fmtSigned(c.val, 1)}</div>
        </div>`
      )
      .join("");

    const s5 = insti.sum5d || {};
    document.getElementById("insti-5d").innerHTML = `
      <span>近 5 日累計：</span>
      <span>外資<strong class="${dirClass(s5.foreign)}">${fmtSigned(s5.foreign, 1)}</strong></span>
      <span>投信<strong class="${dirClass(s5.trust)}">${fmtSigned(s5.trust, 1)}</strong></span>
      <span>自營<strong class="${dirClass(s5.dealer)}">${fmtSigned(s5.dealer, 1)}</strong></span>
      <span>合計<strong class="${dirClass(s5.total)}">${fmtSigned(s5.total, 1)} 億</strong></span>
    `;

    const hist = (insti.history || []).slice(-10);
    const maxAbs = Math.max(...hist.map((x) => Math.abs(x.total)), 1);
    document.getElementById("insti-bars").innerHTML = hist
      .map((item) => {
        const hPct = Math.max(8, Math.round((Math.abs(item.total) / maxAbs) * 100));
        const cls = item.total >= 0 ? "is-up" : "is-down";
        return `
          <div class="bar-col" title="${item.date}: ${fmtSigned(item.total, 1)} 億">
            <span class="bar-val mono ${dirClass(item.total)}">${item.total >= 0 ? "+" : ""}${Math.round(item.total)}</span>
            <div class="bar-track">
              <div class="bar-fill ${cls}" style="height:${hPct}%"></div>
            </div>
            <span class="bar-date mono">${item.date.slice(5).replace("-", "/")}</span>
          </div>
        `;
      })
      .join("");
  }

  // ---------- Section 3: Watchlist Stocks ----------

  function renderStockSelector(stocks) {
    document.getElementById("stock-count-badge").textContent = `${stocks.length} 檔`;
    const container = document.getElementById("stock-selector");
    container.innerHTML = stocks
      .map((s, idx) => {
        const sel = idx === state.selectedStockIdx;
        const dc = dirClass(s.change);
        return `
          <button type="button" class="stock-chip" role="option" aria-selected="${sel}" data-idx="${idx}">
            <div class="stock-chip-top">
              <span class="stock-chip-name">${esc(s.name)}</span>
              <span class="stock-chip-code mono">${esc(s.code)}</span>
            </div>
            <div class="stock-chip-price mono">
              <span>${fmtNum(s.price, s.price >= 100 ? 1 : 2)}</span>
              <span class="${dc}">${fmtSigned(s.changePct, 2, "%")}</span>
            </div>
          </button>
        `;
      })
      .join("");

    container.querySelectorAll(".stock-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedStockIdx = Number(btn.dataset.idx);
        renderStockSelector(stocks);
        renderStockDetail(stocks[state.selectedStockIdx]);
        btn.scrollIntoView({ block: "nearest", inline: "nearest" });
      });
    });
  }

  function renderStockDetail(stock) {
    if (!stock) return;
    const dc = dirClass(stock.change);

    document.getElementById("stock-detail-header").innerHTML = `
      <div class="detail-identity">
        <span class="detail-name">${esc(stock.name)}</span>
        <span class="detail-code mono">${esc(stock.code)}</span>
        ${stock.note ? `<span class="badge-muted">${esc(stock.note)}</span>` : ""}
      </div>
      <div class="detail-quote">
        <span class="detail-price mono">${fmtNum(stock.price, 2)}</span>
        <span class="delta-chip mono ${chipDirClass(stock.change)}">
          ${fmtSigned(stock.change, 2)} (${fmtSigned(stock.changePct, 2, "%")})
        </span>
      </div>
    `;

    // 1. Fundamentals Panel
    const f = stock.fundamentals || {};
    const revs = [...(f.revenues || [])].reverse();
    const revRows = revs.length
      ? revs
          .map(
            (r) => `
            <tr>
              <th scope="row" class="mono">${esc(r.ym)}</th>
              <td class="mono">${fmtNum(r.revenueBillion, 2)} 億</td>
              <td class="mono ${dirClass(r.yoy)}">${fmtSigned(r.yoy, 2, "%")}</td>
              <td class="mono ${dirClass(r.mom)}">${fmtSigned(r.mom, 2, "%")}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="4" class="empty-note">暫無月營收資料</td></tr>`;

    document.getElementById("stock-fund-content").innerHTML = `
      <div class="kpi-strip">
        <div class="kpi-box">
          <div class="kpi-label">本益比 PER</div>
          <div class="kpi-value mono">${f.pe !== null && f.pe !== undefined ? fmtNum(f.pe, 2) : "--"}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">股價淨值比 PBR</div>
          <div class="kpi-value mono">${f.pb !== null && f.pb !== undefined ? fmtNum(f.pb, 2) : "--"}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">現金殖利率</div>
          <div class="kpi-value mono">${f.yieldPct !== null && f.yieldPct !== undefined ? fmtNum(f.yieldPct, 2) + "%" : "--"}</div>
        </div>
      </div>
      <h4 class="sub-heading">近 6 個月營收表現</h4>
      <div class="table-wrapper" tabindex="0" role="region" aria-label="${esc(stock.name)} 月營收表格">
        <table class="data-table">
          <thead>
            <tr>
              <th>月份</th>
              <th>單月營收</th>
              <th>年增 YoY</th>
              <th>月增 MoM</th>
            </tr>
          </thead>
          <tbody>${revRows}</tbody>
        </table>
      </div>
    `;

    // 2. Chips Panel
    const ch = stock.chips || {};
    const s5 = ch.sum5d || {};
    const mg = ch.margin;
    const dailyRows = [...(ch.daily || [])]
      .reverse()
      .map(
        (d) => `
        <tr>
          <th scope="row" class="mono">${esc(shortDate(d.date))}</th>
          <td class="mono ${dirClass(d.foreign)}">${fmtSigned(d.foreign, 0)}</td>
          <td class="mono ${dirClass(d.trust)}">${fmtSigned(d.trust, 0)}</td>
          <td class="mono ${dirClass(d.dealer)}">${fmtSigned(d.dealer, 0)}</td>
          <td class="mono ${dirClass(d.total)}"><strong>${fmtSigned(d.total, 0)}</strong></td>
        </tr>`
      )
      .join("");

    const marginHtml = mg
      ? `
        <div class="mini-stats-grid" style="margin-top: 12px;">
          <div class="mini-stat">
            <div class="mini-stat-label">融資餘額（${esc(shortDate(mg.date))}）</div>
            <div class="mini-stat-val mono">${fmtInt(mg.marginBalance)} 張</div>
            <div class="mini-stat-sub mono ${dirClass(mg.marginChange)}">${fmtSigned(mg.marginChange, 0, " 張")}</div>
          </div>
          <div class="mini-stat">
            <div class="mini-stat-label">融券餘額 / 券資比</div>
            <div class="mini-stat-val mono">${fmtInt(mg.shortBalance)} 張</div>
            <div class="mini-stat-sub mono">券資比 ${fmtNum(mg.shortMarginRatio, 2)}%</div>
          </div>
        </div>`
      : "";

    document.getElementById("stock-chips-content").innerHTML = `
      <div class="insti-today">
        <div class="insti-cell">
          <div class="insti-cell-label">5日外資</div>
          <div class="insti-cell-val mono ${dirClass(s5.foreign)}">${fmtSigned(s5.foreign, 0)} 張</div>
        </div>
        <div class="insti-cell">
          <div class="insti-cell-label">5日投信</div>
          <div class="insti-cell-val mono ${dirClass(s5.trust)}">${fmtSigned(s5.trust, 0)} 張</div>
        </div>
        <div class="insti-cell">
          <div class="insti-cell-label">5日自營</div>
          <div class="insti-cell-val mono ${dirClass(s5.dealer)}">${fmtSigned(s5.dealer, 0)} 張</div>
        </div>
        <div class="insti-cell">
          <div class="insti-cell-label">5日合計</div>
          <div class="insti-cell-val mono ${dirClass(s5.total)}">${fmtSigned(s5.total, 0)} 張</div>
        </div>
      </div>
      <h4 class="sub-heading">近 7 日三大法人買賣超（單位：張）</h4>
      <div class="table-wrapper" tabindex="0" role="region" aria-label="${esc(stock.name)} 法人籌碼表格">
        <table class="data-table">
          <thead>
            <tr>
              <th>日期</th>
              <th>外資</th>
              <th>投信</th>
              <th>自營商</th>
              <th>合計</th>
            </tr>
          </thead>
          <tbody>${dailyRows || '<tr><td colspan="5" class="empty-note">暫無法人資料</td></tr>'}</tbody>
        </table>
      </div>
      ${marginHtml}
    `;

    // 3. Technicals KPIs + Chart
    const tech = stock.technicals || {};
    document.getElementById("stock-tech-kpis").innerHTML = `
      <div class="kpi-box">
        <div class="kpi-label">5 日線 MA5</div>
        <div class="kpi-value mono">${fmtNum(tech.ma5, 2)}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-label">月線 MA20</div>
        <div class="kpi-value mono">${fmtNum(tech.ma20, 2)}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-label">季線 MA60</div>
        <div class="kpi-value mono">${fmtNum(tech.ma60, 2)}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-label">14 日 RSI</div>
        <div class="kpi-value mono">${fmtNum(tech.rsi14, 1)}</div>
      </div>
    `;

    if (state.activeStockTab === "panel-stock-tech") {
      renderKlineChart(stock);
    }
  }

  function calcSMA(candles, period) {
    const out = [];
    let sum = 0;
    for (let i = 0; i < candles.length; i++) {
      sum += candles[i].close;
      if (i >= period) sum -= candles[i - period].close;
      if (i >= period - 1) {
        out.push({ time: candles[i].time, value: Number((sum / period).toFixed(2)) });
      }
    }
    return out;
  }

  function renderKlineChart(stock) {
    const el = document.getElementById("stock-kline-chart");
    if (!el || !stock) return;
    const candles = stock.technicals?.candles || [];

    if (state.chartResizeObserver) {
      state.chartResizeObserver.disconnect();
      state.chartResizeObserver = null;
    }
    if (state.chart) {
      state.chart.remove();
      state.chart = null;
    }
    el.innerHTML = "";

    if (!candles.length) {
      el.innerHTML = `<p class="empty-note" style="padding:16px">暫無 K 線資料</p>`;
      return;
    }

    if (typeof window.LightweightCharts === "undefined") {
      el.innerHTML = `<p class="empty-note" style="padding:16px">圖表套件載入中，請稍候重新整理。</p>`;
      return;
    }

    const isDark = getResolvedTheme() === "dark";
    const bg = isDark ? "#141a23" : "#ffffff";
    const textColor = isDark ? "#9ca8ba" : "#4b5563";
    const gridColor = isDark ? "rgba(148,163,184,0.10)" : "rgba(15,23,42,0.07)";
    const upColor = isDark ? "#ff6369" : "#d92d20";
    const downColor = isDark ? "#2dd4a0" : "#08875d";

    const chart = window.LightweightCharts.createChart(el, {
      width: el.clientWidth || 340,
      height: 290,
      layout: {
        background: { type: "solid", color: bg },
        textColor,
        fontFamily: "JetBrains Mono, Noto Sans TC, sans-serif",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      rightPriceScale: {
        borderColor: gridColor,
      },
      timeScale: {
        borderColor: gridColor,
        timeVisible: false,
      },
      crosshair: {
        mode: window.LightweightCharts.CrosshairMode.Normal,
      },
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor,
      downColor,
      borderUpColor: upColor,
      borderDownColor: downColor,
      wickUpColor: upColor,
      wickDownColor: downColor,
    });
    candleSeries.setData(
      candles.map((c) => ({
        time: c.time,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      }))
    );

    const ma5Series = chart.addLineSeries({
      color: "#f59e0b",
      lineWidth: 1.6,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    ma5Series.setData(calcSMA(candles, 5));

    const ma20Series = chart.addLineSeries({
      color: "#38bdf8",
      lineWidth: 1.6,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    ma20Series.setData(calcSMA(candles, 20));

    const volSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "vol",
    });
    chart.priceScale("vol").applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });
    volSeries.setData(
      candles.map((c) => ({
        time: c.time,
        value: Math.round(c.volume / 1000),
        color:
          c.close >= c.open
            ? isDark
              ? "rgba(255,99,105,0.32)"
              : "rgba(217,45,32,0.28)"
            : isDark
              ? "rgba(45,212,160,0.32)"
              : "rgba(8,135,93,0.28)",
      }))
    );

    chart.timeScale().fitContent();
    state.chart = chart;

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.floor(entry.contentRect.width);
        if (w > 0 && state.chart) {
          state.chart.applyOptions({ width: w });
        }
      }
    });
    ro.observe(el);
    state.chartResizeObserver = ro;
  }

  // ---------- Section 4: ETFs ----------

  function premBadge(pct) {
    if (pct === null || pct === undefined) return { text: "無淨值", cls: "prem-fair" };
    if (pct >= 0.5) return { text: `溢價 +${fmtNum(pct, 2)}%`, cls: "prem-high" };
    if (pct <= -0.2) return { text: `折價 ${fmtNum(pct, 2)}%`, cls: "prem-disc" };
    return { text: `${pct >= 0 ? "溢" : "折"} ${fmtSigned(pct, 2, "%")}`, cls: "prem-fair" };
  }

  function renderEtfOverview(etfs) {
    document.getElementById("etf-count-badge").textContent = `${etfs.length} 檔`;
    const grid = document.getElementById("etf-overview-grid");
    grid.innerHTML = etfs
      .map((e, idx) => {
        const sel = idx === state.selectedEtfIdx;
        const badge = premBadge(e.premiumDiscountPct);
        return `
          <button type="button" class="etf-mini-card" role="option" aria-selected="${sel}" data-idx="${idx}">
            <div class="etf-mini-top">
              <strong class="mono">${esc(e.code)}</strong>
              <span class="etf-prem-badge mono ${badge.cls}">${badge.text}</span>
            </div>
            <div class="stock-chip-name">${esc(e.name)}</div>
            <div class="etf-mini-prices">
              <span>市價 <strong>${fmtNum(e.marketPrice, 2)}</strong></span>
              <span>淨值 <strong>${fmtNum(e.estNav, 2)}</strong></span>
            </div>
          </button>
        `;
      })
      .join("");

    grid.querySelectorAll(".etf-mini-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedEtfIdx = Number(btn.dataset.idx);
        renderEtfOverview(etfs);
        renderEtfDetail(etfs[state.selectedEtfIdx]);
      });
    });
  }

  function renderEtfDetail(etf) {
    if (!etf) return;
    const badge = premBadge(etf.premiumDiscountPct);
    const diffNtd =
      etf.marketPrice !== null && etf.estNav !== null
        ? etf.marketPrice - etf.estNav
        : null;

    document.getElementById("etf-detail-header").innerHTML = `
      <div class="detail-identity">
        <span class="detail-name">${esc(etf.name)}</span>
        <span class="detail-code mono">${esc(etf.code)}</span>
        <span class="badge-muted">${esc(etf.category || "ETF")}</span>
      </div>
      <span class="etf-prem-badge mono ${badge.cls}">${badge.text}</span>
    `;

    document.getElementById("etf-nav-compare").innerHTML = `
      <div class="kpi-box">
        <div class="kpi-label">市價（收盤/即時）</div>
        <div class="kpi-value mono">${fmtNum(etf.marketPrice, 2)}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-label">預估淨值 NAV</div>
        <div class="kpi-value mono">${fmtNum(etf.estNav, 2)}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-label">市價減淨值</div>
        <div class="kpi-value mono ${dirClass(diffNtd)}">${fmtSigned(diffNtd, 2, " 元")}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-label">近一年殖利率</div>
        <div class="kpi-value mono">${etf.ttmYieldPct !== null ? fmtNum(etf.ttmYieldPct, 2) + "%" : "--"}</div>
      </div>
    `;

    // Holdings & Sector Breakdown
    const holdings = etf.holdings || [];
    const maxW = Math.max(...holdings.map((h) => h.weight || 0), 1);
    const holdingsHtml = holdings.length
      ? `
        <div class="holdings-list">
          ${holdings
            .map((h, i) => {
              const barW = Math.max(4, Math.round(((h.weight || 0) / maxW) * 100));
              return `
                <div class="holding-row">
                  <div class="holding-head">
                    <div>
                      <span class="holding-rank mono">#${i + 1}</span>
                      <span class="holding-name">${esc(h.name)}</span>
                    </div>
                    <div class="holding-meta mono">
                      ${h.change ? `<span class="${h.change.startsWith("+") ? "up" : h.change.startsWith("-") ? "down" : "flat"}">${esc(h.change)}</span>` : ""}
                      <strong>${fmtNum(h.weight, 2)}%</strong>
                    </div>
                  </div>
                  <div class="holding-bar">
                    <div class="holding-bar-fill" style="width:${barW}%"></div>
                  </div>
                </div>
              `;
            })
            .join("")}
        </div>
      `
      : `<p class="empty-note">暫無成分股明細資料</p>`;

    const sectors = etf.sectors || [];
    const sectorsHtml = sectors.length
      ? `
        <div class="sector-pills">
          ${sectors
            .map(
              (s) => `<span class="sector-pill">${esc(s.name)}<strong>${fmtNum(s.weight, 1)}%</strong></span>`
            )
            .join("")}
        </div>`
      : "";

    document.getElementById("etf-holdings-content").innerHTML = `
      <h4 class="sub-heading">前十大成分股權重（合計 ${fmtNum(holdings.reduce((a, b) => a + (b.weight || 0), 0), 1)}%）</h4>
      ${holdingsHtml}
      ${sectorsHtml}
    `;

    // Dividend History
    const divs = etf.dividends || [];
    const divRows = divs.length
      ? divs
          .map(
            (d) => `
            <tr>
              <th scope="row" class="mono">${esc(d.exDate)}</th>
              <td class="mono">${esc(d.payDate)}</td>
              <td class="mono"><strong>${fmtNum(d.amount, 3)} 元</strong></td>
              <td class="mono">${d.annualizedYield !== null ? fmtNum(d.annualizedYield, 2) + "%" : "--"}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="4" class="empty-note">暫無配息紀錄</td></tr>`;

    document.getElementById("etf-div-content").innerHTML = `
      <h4 class="sub-heading">近一年累計配息 ${etf.ttmDividend !== null ? fmtNum(etf.ttmDividend, 3) + " 元" : "--"}（近期除息紀錄）</h4>
      <div class="table-wrapper" tabindex="0" role="region" aria-label="${esc(etf.name)} 配息紀錄表格">
        <table class="data-table">
          <thead>
            <tr>
              <th>除息日</th>
              <th>發放日</th>
              <th>配息金額</th>
              <th>單次年化率</th>
            </tr>
          </thead>
          <tbody>${divRows}</tbody>
        </table>
      </div>
    `;
  }

  // ---------- Accessible Tab Controller (Modern Web Guidance) ----------

  function bindTabs(tablistId, onSelect) {
    const tablist = document.getElementById(tablistId);
    if (!tablist) return;
    const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));

    function activate(tab, moveFocus = false) {
      const targetId = tab.dataset.panel;
      for (const t of tabs) {
        const isSel = t === tab;
        t.setAttribute("aria-selected", String(isSel));
        t.tabIndex = isSel ? 0 : -1;
        const panel = document.getElementById(t.dataset.panel);
        if (panel) {
          if (isSel) {
            panel.removeAttribute("hidden");
            panel.tabIndex = 0;
          } else {
            panel.setAttribute("hidden", "until-found");
            panel.removeAttribute("tabindex");
          }
        }
      }
      if (moveFocus) tab.focus();
      tab.scrollIntoView({ block: "nearest", inline: "nearest" });
      if (onSelect) onSelect(targetId);
    }

    tabs.forEach((tab, idx) => {
      tab.tabIndex = tab.getAttribute("aria-selected") === "true" ? 0 : -1;
      tab.addEventListener("click", () => activate(tab));
      tab.addEventListener("keydown", (ev) => {
        let next = null;
        if (ev.key === "ArrowRight") next = tabs[(idx + 1) % tabs.length];
        else if (ev.key === "ArrowLeft") next = tabs[(idx - 1 + tabs.length) % tabs.length];
        else if (ev.key === "Home") next = tabs[0];
        else if (ev.key === "End") next = tabs[tabs.length - 1];
        if (next) {
          ev.preventDefault();
          activate(next, true);
        }
      });

      const panel = document.getElementById(tab.dataset.panel);
      if (panel) {
        panel.addEventListener("beforematch", () => activate(tab));
      }
    });
  }

  // ---------- Scroll-Spy for Section Nav ----------

  function initScrollSpy() {
    const pills = Array.from(document.querySelectorAll(".section-nav .nav-pill"));
    const sections = pills
      .map((p) => document.getElementById(p.dataset.section))
      .filter(Boolean);

    if (!("IntersectionObserver" in window)) return;
    const obs = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            const id = entry.target.id;
            pills.forEach((p) => p.classList.toggle("is-active", p.dataset.section === id));
          }
        }
      },
      { rootMargin: "-25% 0px -65% 0px", threshold: 0 }
    );
    sections.forEach((s) => obs.observe(s));
  }

  // ---------- Bootstrap ----------

  async function init() {
    initThemeToggle();
    initScrollSpy();

    bindTabs("stock-tablist", (panelId) => {
      state.activeStockTab = panelId;
      if (panelId === "panel-stock-tech" && state.data) {
        requestAnimationFrame(() => renderKlineChart(state.data.stocks[state.selectedStockIdx]));
      }
    });

    bindTabs("etf-tablist", (panelId) => {
      state.activeEtfTab = panelId;
    });

    try {
      const resp = await fetch(`./data/dashboard.json?v=${Date.now()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.data = data;

      document.getElementById("app-title").textContent = data.meta?.title || "台股監測儀表板";
      document.title = data.meta?.title || "台股監測儀表板";
      const shortUpdated = (data.meta?.updatedAt || "--").replace(/^\d{4}\//, "");
      document.getElementById("update-meta").textContent =
        `更新 ${shortUpdated} · 每晚 22:00`;
      document.getElementById("data-date-badge").textContent =
        `交易日 ${data.meta?.dataDate || "--"}`;

      renderIndices(data.indices);
      renderRisk(data.risk);
      renderMargin(data.margin);
      renderInstitutional(data.institutional);

      const stocks = data.stocks || [];
      if (stocks.length) {
        renderStockSelector(stocks);
        renderStockDetail(stocks[0]);
      }

      const etfs = data.etfs || [];
      if (etfs.length) {
        renderEtfOverview(etfs);
        renderEtfDetail(etfs[0]);
      }
    } catch (err) {
      const banner = document.getElementById("status-banner");
      banner.hidden = false;
      banner.textContent = `讀取儀表板資料失敗（${err.message}）。請確認 GitHub Actions 是否已完成首次更新。`;
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
