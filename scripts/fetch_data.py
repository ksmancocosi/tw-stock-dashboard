#!/usr/bin/env python3
"""
Taiwan Stock Monitoring Dashboard Data Fetcher
Zero third-party dependencies (pure Python 3 standard library).
Outputs docs/data/dashboard.json for the static GitHub Pages frontend.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

TZ_TW = dt.timezone(dt.timedelta(hours=8))
ROOT_DIR = Path(__file__).resolve().parent.parent
WATCHLIST_PATH = ROOT_DIR / "watchlist.json"
OUTPUT_PATH = ROOT_DIR / "docs" / "data" / "dashboard.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
}

SSL_CTX = ssl._create_unverified_context()


def safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val) if not math.isnan(val) else default
    s = str(val).strip().replace(",", "").replace("%", "").replace("+", "")
    if not s or s in ("--", "-", "N/A", "null", "None", "X"):
        return default
    try:
        return float(s)
    except ValueError:
        return default


def http_get(url: str, timeout: int = 20, retries: int = 2) -> str:
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                raw = resp.read()
                for enc in ("utf-8", "cp950", "big5"):
                    try:
                        return raw.decode(enc)
                    except UnicodeDecodeError:
                        continue
                return raw.decode("utf-8", errors="ignore")
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"GET failed for {url}: {last_err}")


def http_get_json(url: str, timeout: int = 20, retries: int = 2) -> Any:
    return json.loads(http_get(url, timeout=timeout, retries=retries))


def http_post_json(url: str, payload: dict[str, Any], timeout: int = 20) -> Any:
    body = json.dumps(payload).encode("utf-8")
    headers = {**HEADERS, "Content-Type": "application/json"}
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def roc_to_iso(roc_str: str) -> str | None:
    """Convert '115/12/15' or '1151215' to '2026-12-15'."""
    s = roc_str.strip()
    if "/" in s:
        parts = s.split("/")
        if len(parts) == 3 and parts[0].isdigit():
            y = int(parts[0]) + 1911
            return f"{y:04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    elif len(s) == 7 and s.isdigit():
        y = int(s[:3]) + 1911
        return f"{y:04d}-{s[3:5]}-{s[5:7]}"
    elif len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return None


def compute_rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains = []
    losses = []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def compute_ma(closes: list[float], window: int) -> float | None:
    if len(closes) < window:
        return None
    return round(sum(closes[-window:]) / window, 2)


def load_previous_dashboard() -> dict[str, Any]:
    if OUTPUT_PATH.exists():
        try:
            return json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


# ---------------------------------------------------------------------------
# 1. Market Indices: TAIEX, TPEx, TAIFEX Night TXF
# ---------------------------------------------------------------------------

def fetch_taiex() -> dict[str, Any]:
    now = dt.datetime.now(TZ_TW)
    rows_by_date: dict[str, dict[str, Any]] = {}
    # Pull last 4 calendar months so we get 60+ trading days for MA60 & RSI14
    year, month = now.year, now.month
    for _ in range(4):
        date_param = f"{year:04d}{month:02d}01"
        url = f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?response=json&date={date_param}"
        try:
            data = http_get_json(url)
            if data.get("stat") == "OK":
                for row in data.get("data", []):
                    iso = roc_to_iso(row[0])
                    close = safe_float(row[4])
                    change = safe_float(row[5], 0.0)
                    turnover = safe_float(row[2], 0.0)  # NTD
                    if iso and close is not None:
                        rows_by_date[iso] = {
                            "date": iso,
                            "close": round(close, 2),
                            "change": round(change or 0.0, 2),
                            "turnoverBillion": round((turnover or 0.0) / 1e8, 2),
                        }
        except Exception as exc:
            print(f"[WARN] FMTQIK {date_param} failed: {exc}", file=sys.stderr)
        month -= 1
        if month == 0:
            month = 12
            year -= 1
        time.sleep(0.35)

    history = [rows_by_date[d] for d in sorted(rows_by_date.keys())]
    if not history:
        return {"error": "無法取得加權指數資料", "history": []}

    latest = history[-1]
    prev_close = latest["close"] - latest["change"]
    change_pct = round((latest["change"] / prev_close) * 100.0, 2) if prev_close else 0.0
    closes = [h["close"] for h in history]
    ma5 = compute_ma(closes, 5)
    ma20 = compute_ma(closes, 20)
    ma60 = compute_ma(closes, 60)
    rsi14 = compute_rsi(closes, 14)
    bias20 = round((latest["close"] - ma20) / ma20 * 100.0, 2) if ma20 else None
    bias60 = round((latest["close"] - ma60) / ma60 * 100.0, 2) if ma60 else None

    return {
        "name": "加權指數",
        "symbol": "TAIEX",
        "date": latest["date"],
        "price": latest["close"],
        "change": latest["change"],
        "changePct": change_pct,
        "turnoverBillion": latest["turnoverBillion"],
        "ma5": ma5,
        "ma20": ma20,
        "ma60": ma60,
        "rsi14": rsi14,
        "bias20": bias20,
        "bias60": bias60,
        "history": history[-30:],
    }


def fetch_tpex() -> dict[str, Any]:
    url = "https://www.tpex.org.tw/openapi/v1/tpex_index"
    history = []
    try:
        items = http_get_json(url)
        for item in items:
            iso = roc_to_iso(item.get("Date", ""))
            close = safe_float(item.get("Close"))
            change = safe_float(item.get("Change"), 0.0)
            if iso and close is not None:
                history.append({
                    "date": iso,
                    "open": safe_float(item.get("Open")),
                    "high": safe_float(item.get("High")),
                    "low": safe_float(item.get("Low")),
                    "close": round(close, 2),
                    "change": round(change or 0.0, 2),
                })
        history.sort(key=lambda x: x["date"])
    except Exception as exc:
        print(f"[WARN] TPEx index failed: {exc}", file=sys.stderr)

    if not history:
        return {"name": "櫃買指數", "symbol": "TPEx", "error": "暫無當月資料", "history": []}

    latest = history[-1]
    prev_close = latest["close"] - latest["change"]
    change_pct = round((latest["change"] / prev_close) * 100.0, 2) if prev_close else 0.0
    return {
        "name": "櫃買指數",
        "symbol": "TPEx",
        "date": latest["date"],
        "price": latest["close"],
        "change": latest["change"],
        "changePct": change_pct,
        "history": history[-20:],
    }


def fetch_txf_night() -> dict[str, Any]:
    url = "https://mis.taifex.com.tw/futures/api/getQuoteList"
    for market_type, session_label in (("1", "台指夜盤"), ("0", "台指日盤")):
        payload = {
            "MarketType": market_type,
            "SymbolType": "F",
            "KindID": "1",
            "CID": "TXF",
            "ExpireMonth": "",
            "RowSize": "全部",
            "PageNo": "",
            "SortColumn": "",
            "AscDesc": "A",
        }
        try:
            data = http_post_json(url, payload)
            quotes = data.get("RtData", {}).get("QuoteList", [])
            for q in quotes:
                sym = q.get("SymbolID", "")
                if "/" in sym or sym.endswith("-P"):
                    continue
                last_price = safe_float(q.get("CLastPrice"))
                if last_price is not None and last_price > 0:
                    diff = safe_float(q.get("CDiff"), 0.0) or 0.0
                    diff_rate = safe_float(q.get("CDiffRate"), 0.0) or 0.0
                    cdate = roc_to_iso(q.get("CDate", "")) or q.get("CDate", "")
                    ctime_raw = q.get("CTime", "")
                    ctime = (
                        f"{ctime_raw[:2]}:{ctime_raw[2:4]}:{ctime_raw[4:6]}"
                        if len(ctime_raw) == 6
                        else ctime_raw
                    )
                    return {
                        "name": session_label,
                        "contract": q.get("DispCName") or sym,
                        "symbol": sym,
                        "session": "night" if market_type == "1" else "day",
                        "date": cdate,
                        "time": ctime,
                        "price": round(last_price, 2),
                        "change": round(diff, 2),
                        "changePct": round(diff_rate, 2),
                        "open": safe_float(q.get("COpenPrice")),
                        "high": safe_float(q.get("CHighPrice")),
                        "low": safe_float(q.get("CLowPrice")),
                        "refPrice": safe_float(q.get("CRefPrice")),
                        "volume": int(safe_float(q.get("CTotalVolume"), 0) or 0),
                    }
        except Exception as exc:
            print(f"[WARN] TAIFEX MarketType={market_type} failed: {exc}", file=sys.stderr)

    return {"name": "台指夜盤", "symbol": "TXF", "error": "暫無期交所報價"}


# ---------------------------------------------------------------------------
# 2. Margin Maintenance Ratio & Institutional Investors
# ---------------------------------------------------------------------------

def fetch_twse_stock_day_all() -> dict[str, dict[str, Any]]:
    url = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
    result: dict[str, dict[str, Any]] = {}
    try:
        items = http_get_json(url)
        for item in items:
            code = item.get("Code", "").strip()
            close = safe_float(item.get("ClosingPrice"))
            change = safe_float(item.get("Change"), 0.0)
            if code and close is not None:
                result[code] = {
                    "name": item.get("Name", "").strip(),
                    "close": close,
                    "change": change or 0.0,
                    "volume": int(safe_float(item.get("TradeVolume"), 0) or 0),
                }
    except Exception as exc:
        print(f"[WARN] STOCK_DAY_ALL failed: {exc}", file=sys.stderr)
    return result


def fetch_twse_bwibbu_all() -> dict[str, dict[str, float | None]]:
    url = "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"
    result: dict[str, dict[str, float | None]] = {}
    try:
        items = http_get_json(url)
        for item in items:
            code = item.get("Code", "").strip()
            if code:
                result[code] = {
                    "pe": safe_float(item.get("PEratio")),
                    "pb": safe_float(item.get("PBratio")),
                    "yieldPct": safe_float(item.get("DividendYield")),
                }
    except Exception as exc:
        print(f"[WARN] BWIBBU_ALL failed: {exc}", file=sys.stderr)
    return result


def fetch_margin_metrics(
    all_prices: dict[str, dict[str, Any]], prev_dashboard: dict[str, Any]
) -> dict[str, Any]:
    url = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=ALL"
    try:
        marg = http_get_json(url)
        date_iso = roc_to_iso(marg.get("date", "")) or ""
        t0 = marg["tables"][0]["data"]
        t1 = marg["tables"][1]["data"]

        # Table 0: [0]=融資(交易單位), [1]=融券(交易單位), [2]=融資金額(仟元)
        margin_lots_prev = safe_float(t0[0][4], 0.0) or 0.0
        margin_lots_today = safe_float(t0[0][5], 0.0) or 0.0
        short_lots_prev = safe_float(t0[1][4], 0.0) or 0.0
        short_lots_today = safe_float(t0[1][5], 0.0) or 0.0
        margin_money_prev_k = safe_float(t0[2][4], 0.0) or 0.0
        margin_money_today_k = safe_float(t0[2][5], 0.0) or 0.0

        collateral_today = 0.0
        collateral_prev = 0.0
        for row in t1:
            code = row[0].strip()
            info = all_prices.get(code)
            if not info:
                continue
            prev_bal = safe_float(row[5], 0.0) or 0.0
            today_bal = safe_float(row[6], 0.0) or 0.0
            close = info["close"]
            prev_close = max(close - info["change"], 0.01)
            if today_bal > 0:
                collateral_today += today_bal * 1000.0 * close
            if prev_bal > 0:
                collateral_prev += prev_bal * 1000.0 * prev_close

        money_today_ntd = margin_money_today_k * 1000.0
        money_prev_ntd = margin_money_prev_k * 1000.0
        ratio_today = round((collateral_today / money_today_ntd) * 100.0, 2) if money_today_ntd else None
        ratio_prev = round((collateral_prev / money_prev_ntd) * 100.0, 2) if money_prev_ntd else None
        ratio_change = (
            round(ratio_today - ratio_prev, 2)
            if ratio_today is not None and ratio_prev is not None
            else None
        )

        # Preserve rolling history from previous dashboard.json
        prev_hist = prev_dashboard.get("margin", {}).get("ratioHistory", [])
        hist_map = {h["date"]: h for h in prev_hist if isinstance(h, dict) and h.get("date")}
        if date_iso and ratio_today is not None:
            hist_map[date_iso] = {
                "date": date_iso,
                "ratio": ratio_today,
                "balanceBillion": round(money_today_ntd / 1e8, 2),
            }
        ratio_history = [hist_map[d] for d in sorted(hist_map.keys())[-30:]]

        # Also pull 15-day margin balance history from FinMind for sparkline
        balance_history = []
        try:
            start_d = (dt.datetime.now(TZ_TW) - dt.timedelta(days=30)).strftime("%Y-%m-%d")
            fm_url = (
                "https://api.finmindtrade.com/api/v4/data"
                f"?dataset=TaiwanStockTotalMarginPurchaseShortSale&start_date={start_d}"
            )
            fm = http_get_json(fm_url)
            for item in fm.get("data", []):
                if item.get("name") == "MarginPurchaseMoney":
                    bal = safe_float(item.get("TodayBalance"))
                    if bal is not None:
                        balance_history.append({
                            "date": item["date"],
                            "balanceBillion": round(bal / 1e8, 2),
                        })
        except Exception as exc:
            print(f"[WARN] FinMind TotalMargin failed: {exc}", file=sys.stderr)

        return {
            "date": date_iso,
            "maintenanceRatio": ratio_today,
            "maintenanceRatioChange": ratio_change,
            "marginBalanceBillion": round(money_today_ntd / 1e8, 2),
            "marginBalanceChangeBillion": round((money_today_ntd - money_prev_ntd) / 1e8, 2),
            "marginLots": int(margin_lots_today),
            "marginLotsChange": int(margin_lots_today - margin_lots_prev),
            "shortLots": int(short_lots_today),
            "shortLotsChange": int(short_lots_today - short_lots_prev),
            "note": "依證交所上市信用交易餘額與收盤價估算（非整戶擔保維持率）",
            "ratioHistory": ratio_history,
            "balanceHistory": balance_history[-15:],
        }
    except Exception as exc:
        print(f"[WARN] MI_MARGN failed: {exc}", file=sys.stderr)
        return {"error": "無法取得融資維持率資料"}


def fetch_institutional_investors() -> dict[str, Any]:
    start_d = (dt.datetime.now(TZ_TW) - dt.timedelta(days=28)).strftime("%Y-%m-%d")
    daily: dict[str, dict[str, float]] = {}

    try:
        fm_url = (
            "https://api.finmindtrade.com/api/v4/data"
            f"?dataset=TaiwanStockTotalInstitutionalInvestors&start_date={start_d}"
        )
        fm = http_get_json(fm_url)
        for item in fm.get("data", []):
            d = item.get("date")
            name = item.get("name")
            net = (safe_float(item.get("buy"), 0.0) or 0.0) - (safe_float(item.get("sell"), 0.0) or 0.0)
            if not d:
                continue
            bucket = daily.setdefault(d, {"foreign": 0.0, "trust": 0.0, "dealer": 0.0, "total": 0.0})
            if name in ("Foreign_Investor", "Foreign_Dealer_Self"):
                bucket["foreign"] += net
            elif name == "Investment_Trust":
                bucket["trust"] += net
            elif name in ("Dealer_self", "Dealer_Hedging"):
                bucket["dealer"] += net
            elif name == "total":
                bucket["total"] = net
    except Exception as exc:
        print(f"[WARN] FinMind TotalInsti failed: {exc}", file=sys.stderr)

    # Also cross-check today's official TWSE BFI82U so latest day is never delayed
    try:
        bfi = http_get_json("https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json")
        if bfi.get("stat") == "OK":
            d_iso = roc_to_iso(bfi.get("date", ""))
            if d_iso:
                f_net = t_net = dl_net = tot_net = 0.0
                for row in bfi.get("data", []):
                    label = row[0]
                    net_val = safe_float(row[3], 0.0) or 0.0
                    if "外資" in label:
                        f_net += net_val
                    elif "投信" in label:
                        t_net += net_val
                    elif "自營商" in label:
                        dl_net += net_val
                    elif "合計" in label:
                        tot_net = net_val
                daily[d_iso] = {
                    "foreign": f_net,
                    "trust": t_net,
                    "dealer": dl_net,
                    "total": tot_net or (f_net + t_net + dl_net),
                }
    except Exception as exc:
        print(f"[WARN] TWSE BFI82U failed: {exc}", file=sys.stderr)

    history = []
    for d in sorted(daily.keys())[-12:]:
        v = daily[d]
        total_val = v["total"] if v["total"] != 0 else (v["foreign"] + v["trust"] + v["dealer"])
        history.append({
            "date": d,
            "foreign": round(v["foreign"] / 1e8, 2),
            "trust": round(v["trust"] / 1e8, 2),
            "dealer": round(v["dealer"] / 1e8, 2),
            "total": round(total_val / 1e8, 2),
        })

    if not history:
        return {"error": "無法取得三大法人資料", "history": []}

    latest = history[-1]
    last5 = history[-5:]
    sum5 = {
        "foreign": round(sum(x["foreign"] for x in last5), 2),
        "trust": round(sum(x["trust"] for x in last5), 2),
        "dealer": round(sum(x["dealer"] for x in last5), 2),
        "total": round(sum(x["total"] for x in last5), 2),
    }

    return {
        "date": latest["date"],
        "latest": latest,
        "sum5d": sum5,
        "history": history,
    }


# ---------------------------------------------------------------------------
# 3. Transparent Market Risk Score (0 - 100)
# ---------------------------------------------------------------------------

def compute_market_risk(
    taiex: dict[str, Any], margin: dict[str, Any], insti: dict[str, Any]
) -> dict[str, Any]:
    factors = []

    # Factor 1: Bias vs 20D/60D MA (0=oversold low risk, 100=stretched high risk)
    bias20 = taiex.get("bias20")
    if bias20 is not None:
        # Map [-8%, +8%] -> [10, 90]
        s_bias = max(0.0, min(100.0, 50.0 + bias20 * 5.0))
        detail = f"20日乖離 {bias20:+.2f}%"
    else:
        s_bias = 50.0
        detail = "乖離資料不足"
    factors.append({"name": "位階乖離", "score": round(s_bias, 1), "weight": 0.25, "detail": detail})

    # Factor 2: RSI14 momentum heat
    rsi = taiex.get("rsi14")
    if rsi is not None:
        s_rsi = max(0.0, min(100.0, rsi))
        detail = f"14日 RSI {rsi:.1f}"
    else:
        s_rsi = 50.0
        detail = "RSI 資料不足"
    factors.append({"name": "技術動能", "score": round(s_rsi, 1), "weight": 0.25, "detail": detail})

    # Factor 3: Institutional 5D net flow (heavy selling = elevated short-term downside pressure)
    sum5_total = insti.get("sum5d", {}).get("total")
    if sum5_total is not None:
        # +1000億 -> 25 (supportive), 0 -> 50, -1000億 -> 80 (heavy foreign sell-off)
        s_insti = max(10.0, min(95.0, 50.0 - (sum5_total / 1000.0) * 30.0))
        detail = f"近5日法人 {sum5_total:+.1f} 億"
    else:
        s_insti = 50.0
        detail = "法人資料不足"
    factors.append({"name": "法人籌碼", "score": round(s_insti, 1), "weight": 0.25, "detail": detail})

    # Factor 4: Margin leverage stress
    # Healthy range: 155% ~ 168%. Below 148% = margin call pressure; above 175% = euphoria
    m_ratio = margin.get("maintenanceRatio")
    if m_ratio is not None:
        if m_ratio < 140:
            s_margin = 88.0
            m_desc = f"維持率 {m_ratio:.1f}%（追繳警戒）"
        elif m_ratio < 150:
            s_margin = 68.0 + (150 - m_ratio) * 2.0
            m_desc = f"維持率 {m_ratio:.1f}%（槓桿偏緊）"
        elif m_ratio <= 170:
            s_margin = 40.0 + (m_ratio - 150) * 0.8
            m_desc = f"維持率 {m_ratio:.1f}%（正常區間）"
        else:
            s_margin = min(90.0, 56.0 + (m_ratio - 170) * 2.5)
            m_desc = f"維持率 {m_ratio:.1f}%（追價過熱）"
    else:
        s_margin = 50.0
        m_desc = "維持率資料不足"
    factors.append({"name": "融資壓力", "score": round(s_margin, 1), "weight": 0.25, "detail": m_desc})

    total_score = round(sum(f["score"] * f["weight"] for f in factors))
    if total_score <= 35:
        level, label, tone = "low", "低檔安全", "safe"
        summary = "大盤位階與籌碼偏穩健，留意分批布局機會。"
    elif total_score <= 60:
        level, label, tone = "moderate", "中性觀望", "neutral"
        summary = "多空力道均衡，建議依個股基本面與籌碼篩選操作。"
    elif total_score <= 78:
        level, label, tone = "elevated", "警戒震盪", "warn"
        summary = "短線波動或融資壓力升溫，控制持股水位與槓桿。"
    else:
        level, label, tone = "high", "高風險警戒", "danger"
        summary = "籌碼失衡或追繳/過熱壓力偏高，優先控管風險。"

    return {
        "score": total_score,
        "level": level,
        "label": label,
        "tone": tone,
        "summary": summary,
        "factors": factors,
    }


# ---------------------------------------------------------------------------
# 4. Individual Stocks (Fundamentals, Chips, Technicals)
# ---------------------------------------------------------------------------

def fetch_finmind(dataset: str, data_id: str, start_date: str) -> list[dict[str, Any]]:
    url = (
        f"https://api.finmindtrade.com/api/v4/data"
        f"?dataset={urllib.parse.quote(dataset)}&data_id={urllib.parse.quote(data_id)}"
        f"&start_date={start_date}"
    )
    try:
        res = http_get_json(url, timeout=18)
        if res.get("status") == 200:
            return res.get("data", [])
    except Exception as exc:
        print(f"[WARN] FinMind {dataset} {data_id} failed: {exc}", file=sys.stderr)
    return []


def fetch_stock_detail(
    entry: dict[str, Any],
    all_prices: dict[str, dict[str, Any]],
    bwibbu: dict[str, dict[str, float | None]],
) -> dict[str, Any]:
    code = str(entry["code"]).strip()
    now = dt.datetime.now(TZ_TW)
    price_start = (now - dt.timedelta(days=140)).strftime("%Y-%m-%d")
    chip_start = (now - dt.timedelta(days=32)).strftime("%Y-%m-%d")
    rev_start = (now - dt.timedelta(days=520)).strftime("%Y-%m-%d")

    # 1. OHLCV History (Technicals)
    raw_prices = fetch_finmind("TaiwanStockPrice", code, price_start)
    candles = []
    for p in raw_prices:
        o, h, l, c = safe_float(p.get("open")), safe_float(p.get("max")), safe_float(p.get("min")), safe_float(p.get("close"))
        if None in (o, h, l, c):
            continue
        candles.append({
            "time": p["date"],
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(l, 2),
            "close": round(c, 2),
            "volume": int(safe_float(p.get("Trading_Volume"), 0) or 0),
        })

    # Fallback quote from TWSE STOCK_DAY_ALL
    twse_q = all_prices.get(code, {})
    name = entry.get("name") or twse_q.get("name") or code
    if candles:
        last_c = candles[-1]
        prev_c = candles[-2]["close"] if len(candles) >= 2 else last_c["open"]
        price = last_c["close"]
        change = round(price - prev_c, 2)
        change_pct = round((change / prev_c) * 100.0, 2) if prev_c else 0.0
        vol_lots = round(last_c["volume"] / 1000.0, 1)
        last_date = last_c["time"]
    else:
        price = twse_q.get("close")
        change = twse_q.get("change", 0.0)
        prev_c = (price - change) if price is not None else None
        change_pct = round((change / prev_c) * 100.0, 2) if prev_c else 0.0
        vol_lots = round((twse_q.get("volume", 0) or 0) / 1000.0, 1)
        last_date = ""

    closes = [c["close"] for c in candles]
    ma5 = compute_ma(closes, 5)
    ma20 = compute_ma(closes, 20)
    ma60 = compute_ma(closes, 60)
    rsi14 = compute_rsi(closes, 14)

    # 2. Fundamentals (PE, PB, Yield + Monthly Revenue YoY/MoM)
    val = bwibbu.get(code, {})
    pe, pb, yield_pct = val.get("pe"), val.get("pb"), val.get("yieldPct")
    if pe is None and pb is None:
        per_rows = fetch_finmind("TaiwanStockPER", code, chip_start)
        if per_rows:
            last_per = per_rows[-1]
            pe = safe_float(last_per.get("PER"))
            pb = safe_float(last_per.get("PBR"))
            yield_pct = safe_float(last_per.get("dividend_yield"))

    rev_rows = fetch_finmind("TaiwanStockMonthRevenue", code, rev_start)
    rev_map: dict[tuple[int, int], float] = {}
    for r in rev_rows:
        y = int(r.get("revenue_year", 0) or 0)
        m = int(r.get("revenue_month", 0) or 0)
        rv = safe_float(r.get("revenue"))
        if y and m and rv is not None:
            rev_map[(y, m)] = rv
    sorted_ym = sorted(rev_map.keys())
    recent_revs = []
    for y, m in sorted_ym[-6:]:
        rv = rev_map[(y, m)]
        prev_y_rv = rev_map.get((y - 1, m))
        prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
        prev_m_rv = rev_map.get(prev_m)
        yoy = round((rv - prev_y_rv) / prev_y_rv * 100.0, 2) if prev_y_rv else None
        mom = round((rv - prev_m_rv) / prev_m_rv * 100.0, 2) if prev_m_rv else None
        recent_revs.append({
            "ym": f"{y}/{m:02d}",
            "revenueBillion": round(rv / 1e8, 2),
            "yoy": yoy,
            "mom": mom,
        })

    # 3. Chips (Institutional Buy/Sell + Margin/Short)
    insti_rows = fetch_finmind("TaiwanStockInstitutionalInvestorsBuySell", code, chip_start)
    insti_by_day: dict[str, dict[str, float]] = {}
    for r in insti_rows:
        d = r.get("date")
        nm = r.get("name", "")
        net_lots = ((safe_float(r.get("buy"), 0.0) or 0.0) - (safe_float(r.get("sell"), 0.0) or 0.0)) / 1000.0
        if not d:
            continue
        b = insti_by_day.setdefault(d, {"foreign": 0.0, "trust": 0.0, "dealer": 0.0})
        if nm in ("Foreign_Investor", "Foreign_Dealer_Self"):
            b["foreign"] += net_lots
        elif nm == "Investment_Trust":
            b["trust"] += net_lots
        elif nm in ("Dealer_self", "Dealer_Hedging"):
            b["dealer"] += net_lots

    insti_days = []
    for d in sorted(insti_by_day.keys())[-10:]:
        b = insti_by_day[d]
        tot = b["foreign"] + b["trust"] + b["dealer"]
        insti_days.append({
            "date": d,
            "foreign": round(b["foreign"], 1),
            "trust": round(b["trust"], 1),
            "dealer": round(b["dealer"], 1),
            "total": round(tot, 1),
        })

    sum5_insti = {
        "foreign": round(sum(x["foreign"] for x in insti_days[-5:]), 1),
        "trust": round(sum(x["trust"] for x in insti_days[-5:]), 1),
        "dealer": round(sum(x["dealer"] for x in insti_days[-5:]), 1),
        "total": round(sum(x["total"] for x in insti_days[-5:]), 1),
    }

    margin_rows = fetch_finmind("TaiwanStockMarginPurchaseShortSale", code, chip_start)
    margin_info = None
    if margin_rows:
        lm = margin_rows[-1]
        m_today = int(safe_float(lm.get("MarginPurchaseTodayBalance"), 0) or 0)
        m_prev = int(safe_float(lm.get("MarginPurchaseYesterdayBalance"), 0) or 0)
        s_today = int(safe_float(lm.get("ShortSaleTodayBalance"), 0) or 0)
        s_prev = int(safe_float(lm.get("ShortSaleYesterdayBalance"), 0) or 0)
        short_ratio = round((s_today / m_today) * 100.0, 2) if m_today > 0 else 0.0
        margin_info = {
            "date": lm.get("date", ""),
            "marginBalance": m_today,
            "marginChange": m_today - m_prev,
            "shortBalance": s_today,
            "shortChange": s_today - s_prev,
            "shortMarginRatio": short_ratio,
        }

    time.sleep(0.25)
    return {
        "code": code,
        "name": name,
        "note": entry.get("note", ""),
        "date": last_date,
        "price": price,
        "change": change,
        "changePct": change_pct,
        "volumeLots": vol_lots,
        "fundamentals": {
            "pe": pe,
            "pb": pb,
            "yieldPct": yield_pct,
            "revenues": recent_revs,
        },
        "chips": {
            "sum5d": sum5_insti,
            "daily": insti_days[-7:],
            "margin": margin_info,
        },
        "technicals": {
            "ma5": ma5,
            "ma20": ma20,
            "ma60": ma60,
            "rsi14": rsi14,
            "candles": candles[-80:],
        },
    }


# ---------------------------------------------------------------------------
# 5. ETFs (Market Price vs NAV, Dividends, Top Holdings & Sector Weights)
# ---------------------------------------------------------------------------

def fetch_mis_etf_map() -> dict[str, dict[str, Any]]:
    url = "https://mis.twse.com.tw/stock/data/all_etf.txt"
    result: dict[str, dict[str, Any]] = {}
    try:
        data = http_get_json(url)
        for grp in data.get("a1", []):
            for item in grp.get("msgArray", []):
                code = str(item.get("a", "")).strip()
                if not code:
                    continue
                market_price = safe_float(item.get("e"))
                est_nav = safe_float(item.get("f"))
                premium_pct = safe_float(item.get("g"))
                prev_nav = safe_float(item.get("h"))
                if premium_pct is None and market_price and est_nav:
                    premium_pct = round((market_price - est_nav) / est_nav * 100.0, 2)
                result[code] = {
                    "officialName": str(item.get("b", "")).split("(")[0].strip(),
                    "marketPrice": market_price,
                    "estNav": est_nav,
                    "premiumDiscountPct": premium_pct,
                    "prevNav": prev_nav,
                    "navDate": roc_to_iso(str(item.get("i", ""))) or str(item.get("i", "")),
                    "navTime": str(item.get("j", "")),
                }
    except Exception as exc:
        print(f"[WARN] MIS ETF failed: {exc}", file=sys.stderr)
    return result


def strip_html(s: str) -> str:
    txt = re.sub(r"<[^>]+>", "", s)
    txt = html.unescape(txt).replace("\xa0", " ").strip()
    return re.sub(r"\s+", " ", txt)


def fetch_moneydj_etf_dividends(code: str) -> list[dict[str, Any]]:
    url = f"https://www.moneydj.com/ETF/X/Basic/Basic0005.xdjhtm?etfid={code}.TW"
    dividends = []
    try:
        page = http_get(url, timeout=18)
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S | re.I)
        in_table = False
        for r in rows:
            cells = [strip_html(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S | re.I)]
            if not cells:
                continue
            if "除息日" in cells and "配息總額" in cells:
                in_table = True
                continue
            if in_table and len(cells) >= 7:
                # Format: [基準日, 除息日, 登記日, 發放日, 幣別, 配息總額, 年化配息率(%)]
                ex_date = cells[1]
                if not re.match(r"^\d{4}/\d{2}/\d{2}$", ex_date):
                    continue
                amt = safe_float(cells[5])
                ann_yield = safe_float(cells[6])
                if amt is not None:
                    dividends.append({
                        "exDate": ex_date.replace("/", "-"),
                        "payDate": cells[3].replace("/", "-") if re.match(r"^\d{4}/\d{2}/\d{2}$", cells[3]) else "-",
                        "amount": round(amt, 4),
                        "annualizedYield": ann_yield,
                    })
                if len(dividends) >= 8:
                    break
    except Exception as exc:
        print(f"[WARN] MoneyDJ dividends {code} failed: {exc}", file=sys.stderr)
    return dividends


def fetch_moneydj_etf_holdings(code: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    url = f"https://www.moneydj.com/ETF/X/Basic/Basic0007A.xdjhtm?etfid={code}.TW"
    holdings: list[dict[str, Any]] = []
    sectors: list[dict[str, Any]] = []
    try:
        page = http_get(url, timeout=18)
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S | re.I)
        mode = None
        seen_names: set[str] = set()
        for r in rows:
            cells = [strip_html(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S | re.I)]
            if not cells:
                continue
            if len(cells) >= 4 and "產業" in cells[1] and "比例" in cells[3]:
                mode = "sector"
                continue
            if len(cells) >= 3 and "股票名稱" in cells[0] and "比例" in cells[2]:
                mode = "holding"
                continue
            if mode == "sector" and len(cells) >= 4:
                sec_name = cells[1]
                pct = safe_float(cells[3])
                if sec_name and pct is not None and not sec_name.startswith("("):
                    sectors.append({"name": sec_name, "weight": round(pct, 2)})
                else:
                    mode = None
            elif mode == "holding" and len(cells) >= 3:
                name = cells[0]
                if not name or name.startswith("(") or "股票名稱" in name:
                    continue
                pct = safe_float(cells[2])
                shares_k = safe_float(cells[1])
                chg = cells[3] if len(cells) >= 4 else ""
                if pct is not None and name not in seen_names:
                    seen_names.add(name)
                    holdings.append({
                        "name": name,
                        "sharesK": round(shares_k, 1) if shares_k is not None else None,
                        "weight": round(pct, 2),
                        "change": chg,
                    })
                if len(holdings) >= 12:
                    mode = None
    except Exception as exc:
        print(f"[WARN] MoneyDJ holdings {code} failed: {exc}", file=sys.stderr)
    return holdings[:10], sectors[:6]


def fetch_etf_detail(
    entry: dict[str, Any],
    mis_map: dict[str, dict[str, Any]],
    all_prices: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    code = str(entry["code"]).strip()
    mis = mis_map.get(code, {})
    twse_q = all_prices.get(code, {})

    market_price = mis.get("marketPrice") or twse_q.get("close")
    est_nav = mis.get("estNav")
    prev_nav = mis.get("prevNav")
    prem_pct = mis.get("premiumDiscountPct")
    if prem_pct is None and market_price and est_nav:
        prem_pct = round((market_price - est_nav) / est_nav * 100.0, 2)

    change = twse_q.get("change", 0.0)
    prev_close = (market_price - change) if (market_price is not None and change is not None) else None
    change_pct = round((change / prev_close) * 100.0, 2) if prev_close else 0.0

    dividends = fetch_moneydj_etf_dividends(code)
    holdings, sectors = fetch_moneydj_etf_holdings(code)

    # TTM dividend (strictly past 365 days so exact-anniversary ex-dates aren't double-counted)
    anchor_date = dt.datetime.now(TZ_TW).date()
    if dividends:
        try:
            latest_ex = dt.date.fromisoformat(dividends[0]["exDate"])
            if latest_ex > anchor_date:
                anchor_date = latest_ex
        except ValueError:
            pass
    cutoff = (anchor_date - dt.timedelta(days=365)).strftime("%Y-%m-%d")
    ttm_divs = [d["amount"] for d in dividends if d["exDate"] > cutoff]
    ttm_total = round(sum(ttm_divs), 4) if ttm_divs else None
    ttm_yield = (
        round((ttm_total / market_price) * 100.0, 2)
        if (ttm_total is not None and market_price)
        else None
    )

    time.sleep(0.25)
    return {
        "code": code,
        "name": entry.get("name") or mis.get("officialName") or twse_q.get("name") or code,
        "category": entry.get("category", "ETF"),
        "marketPrice": round(market_price, 2) if market_price is not None else None,
        "change": round(change, 2) if change is not None else 0.0,
        "changePct": change_pct,
        "estNav": round(est_nav, 2) if est_nav is not None else None,
        "prevNav": round(prev_nav, 2) if prev_nav is not None else None,
        "premiumDiscountPct": round(prem_pct, 2) if prem_pct is not None else None,
        "navDate": mis.get("navDate", ""),
        "navTime": mis.get("navTime", ""),
        "ttmDividend": ttm_total,
        "ttmYieldPct": ttm_yield,
        "dividends": dividends,
        "holdings": holdings,
        "sectors": sectors,
    }


def main() -> None:
    now_tw = dt.datetime.now(TZ_TW)
    print(f"[INFO] Starting fetch at {now_tw.strftime('%Y-%m-%d %H:%M:%S %Z')}")

    watchlist = json.loads(WATCHLIST_PATH.read_text(encoding="utf-8"))
    prev_dashboard = load_previous_dashboard()

    print("[1/6] Fetching TWSE batch tables (STOCK_DAY_ALL, BWIBBU_ALL, MIS ETF)...")
    all_prices = fetch_twse_stock_day_all()
    bwibbu = fetch_twse_bwibbu_all()
    mis_etf_map = fetch_mis_etf_map()

    print("[2/6] Fetching indices (TAIEX, TPEx, TAIFEX TXF Night)...")
    taiex = fetch_taiex()
    tpex = fetch_tpex()
    txf_night = fetch_txf_night()

    print("[3/6] Fetching margin maintenance ratio & institutional investors...")
    margin = fetch_margin_metrics(all_prices, prev_dashboard)
    insti = fetch_institutional_investors()
    risk = compute_market_risk(taiex, margin, insti)

    print("[4/6] Fetching watchlist stocks...")
    stocks = []
    for entry in watchlist.get("stocks", []):
        print(f"      -> Stock {entry['code']} {entry.get('name', '')}")
        stocks.append(fetch_stock_detail(entry, all_prices, bwibbu))

    print("[5/6] Fetching watchlist ETFs...")
    etfs = []
    for entry in watchlist.get("etfs", []):
        print(f"      -> ETF {entry['code']} {entry.get('name', '')}")
        etfs.append(fetch_etf_detail(entry, mis_etf_map, all_prices))

    payload = {
        "meta": {
            "title": watchlist.get("title", "台股監測儀表板"),
            "updatedAt": now_tw.strftime("%Y/%m/%d %H:%M"),
            "updatedAtIso": now_tw.isoformat(),
            "scheduleNote": watchlist.get("updateScheduleNote", "每日 22:00 自動更新"),
            "dataDate": taiex.get("date") or margin.get("date") or now_tw.strftime("%Y-%m-%d"),
        },
        "indices": {
            "taiex": taiex,
            "tpex": tpex,
            "txfNight": txf_night,
        },
        "margin": margin,
        "institutional": insti,
        "risk": risk,
        "stocks": stocks,
        "etfs": etfs,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[6/6] Done! Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
