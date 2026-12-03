#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
单阳不破选股器 —— 筛选 A 股「单阳立桩 → 缩量不破 → 放量过顶」N 字接力形态。

形态三段（来源：单阳不破.txt）：
  1. 左竖（首阳）：实体涨幅 >= body_min% 的攻击性大阳线（或涨停），
     成交量较前 5 日均量放大 >= first_vol_ratio 倍（爆量降权，不硬排除）。
  2. 中间横笔（单阳不破段）：随后 3~9 根 K 线缩量横盘/浅回踩，
     全程最低价不破首阳最低价、收盘价不破首阳最低价（严格派），
     横盘均量缩至首阳量的一定比例以内。
  3. 右竖（确认笔）：放量中阳/涨停，收盘价同时站上横盘箱体上沿与首阳高点，
     量能 >= 首阳量 × break_vol_ratio（过前高不能缩量）。盘中假破不算。

强弱分级（按横盘最低价相对首阳的位置）：
  超强 N = 不破首阳收盘价；标准 N = 不破首阳实体 1/2；弱 N = 仅不破首阳最低价。

失效/证伪（硬过滤）：
  横盘期收盘跌破首阳最低价 → 作废；横盘超过 consol_hard 根仍不过顶 → 作废；
  过顶缩量或确认笔非阳线 → 不入选；
  突破幅度（确认笔收盘高于首阳高点）> break_pct_max%（默认 5）→ 不入选（追高过热）；
  确认笔距最新交易日 > confirm_offset_max 根（默认 1）→ 不入选（突破过时）；
  最新交易日收盘未站上 MA20 → 不入选（趋势未确认，两种模式均适用）。

运行模式：
  --stage both（默认）    ：同时运行以下两种模式并合并输出，用「运行模式」字段区分。
  --stage confirm        ：确认笔为最近交易日（可用 --confirm-offset 放宽到最近 1 个交易日），
                           筛「已完成 N 字右竖」的强势中继。
  --stage watch          ：最新交易日仍处于缩量横盘段内，筛「等待放量过顶」的潜伏票。

数据源：BaoStock（证券宝，默认）、AKShare（备用，--source akshare）、网页接口（新浪/东财/腾讯，--source web）。
所有数据源统一经 rate_limit 限速，请求间强制休息 --interval 秒，避免高频触发风控。
前置过滤（板块/ST/市值/股价）与 expma-pullback-screener 完全一致。依赖见 requirements.txt。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_CFG = {
    # —— 形态参数（单阳不破）——
    "stage": "both",          # both=过顶确认+潜伏待突破都输出（默认）/ confirm / watch
    "body_min": 5.0,          # 首阳实体涨幅下限 %（强势取 7）
    "first_vol_ratio": 1.5,   # 首阳量 / 前 5 日均量 下限
    "first_vol_max": 8.0,     # 首阳量 / 前 5 日均量 上限（超过降权，非硬排除）
    "consol_min": 3,          # 横盘最少根数
    "consol_max": 7,          # 横盘偏好上限（3~7 根最佳）
    "consol_hard": 9,         # 横盘硬上限（超过 9 根时间衰竭，作废）
    "consol_vol_ratio": 0.7,  # 横盘均量 / 首阳量 上限（缩量要求）
    "break_vol_ratio": 0.8,   # 确认笔量 / 首阳量 下限（过前高不能缩量）
    "break_body_min": 3.0,    # 确认笔实体涨幅下限 %（放量中阳/涨停）
    "break_pct_max": 5.0,     # 突破幅度上限 %：确认笔收盘高于首阳高点的幅度不得超标
    "confirm_offset": 0,      # 确认笔距最新交易日的根数（默认 0 = 今天过顶）
    "confirm_offset_max": 1,  # 硬上限：突破首阳后不超过 1 个交易日
    "ma20_latest_required": True,  # 硬条件：最新交易日收盘必须站上 MA20
    "loose_low": False,       # True=盘中最低价的严格不破放宽为只看收盘不破
    "min_rise": 0.0,          # 首阳前 20 日低点到首阳收盘的最小涨幅 %（0=不启用）
    "consol_adhesion_max": 3.0,        # 横盘末日三线粘合度硬上限 %（仅在硬开关开启时生效）
    "require_consol_adhesion": False,  # 硬过滤：横盘末日 MA5/10/20 粘合且 MA60 不下行（默认关）
    "consol_adhesion_bonus": True,     # 横盘粘合度纳入评分（用于排序与最终门槛，默认开）
    "min_score": 60.0,                 # 综合评分下限，低于该值的结果不输出（硬过滤）
    # —— 与参考项目一致的分析窗口与前置过滤 ——
    "lookback": 150,          # 分析窗口（交易日）
    "min_bars": 120,          # 最少 K 线根数
    "cache_hours": 20,        # K 线缓存有效小时数（web 源用）
    "max_mktcap": 3000000.0,  # 最大总市值（万元），300 亿 = 3,000,000 万元
    "max_price": 50.0,        # 最大当前股价（元）
}

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
}


# ---------------------------------------------------------------------------
# 网络与数据抓取（与参考项目一致）
# ---------------------------------------------------------------------------
# 三类数据源（BaoStock / AKShare / 网页接口）统一走 rate_limit.throttle()，
# 保证任意两次请求的间隔不低于 --interval（默认 0.3 秒），配合指数退避降低风控概率。
import rate_limit  # noqa: E402


def http_get(url: str, headers: dict | None = None, timeout: int = 20,
             retries: int = 3) -> str:
    last = None
    for attempt in range(retries + 1):
        rate_limit.throttle()
        try:
            req = urllib.request.Request(url, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "ignore")
        except Exception as exc:  # noqa: BLE001 - 网络重试
            last = exc
            if attempt < retries:
                time.sleep(1.5 * (2 ** attempt))  # 指数退避 1.5s/3s/6s
    raise last  # type: ignore[misc]


def _cache_path(name: str) -> str:
    cache_dir = os.path.join(BASE_DIR, "output", ".cache")
    os.makedirs(cache_dir, exist_ok=True)
    return os.path.join(cache_dir, name)


def _fetch_list_eastmoney() -> list[dict]:
    scopes = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"
    stocks: list[dict] = []
    page = 1
    total = 0
    while True:
        url = (
            "https://push2.eastmoney.com/api/qt/clist/get"
            f"?pn={page}&pz=100&po=1&np=1&fltt=2&invt=2&fid=f12&fs={scopes}"
            "&fields=f2,f3,f12,f13,f14,f20,f21"
        )
        payload = json.loads(http_get(url, retries=3)).get("data") or {}
        diff = payload.get("diff") or []
        if not diff:
            break
        total = int(payload.get("total", 0))
        for row in diff:
            stocks.append({
                "code": str(row.get("f12", "")),
                "market": int(row.get("f13", 0)),
                "name": str(row.get("f14", "")).strip(),
                "price": row.get("f2"),
                "change": row.get("f3"),
                "mktcap": row.get("f20"),
            })
        if len(stocks) >= total:
            break
        page += 1
        if page > 80:
            break
    return stocks


def _fetch_list_sina() -> list[dict]:
    """新浪 A 股列表备份源（node=hs_a 覆盖沪深京全部 A 股）。"""
    stocks: list[dict] = []
    for page in range(1, 70):
        url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
               f"Market_Center.getHQNodeData?page={page}&num=80&sort=symbol&asc=1&node=hs_a")
        rows = None
        for attempt in range(4):  # 逐页重试，网络抖动时不要整体放弃
            try:
                rate_limit.throttle()
                req = urllib.request.Request(url, headers={**UA, "Referer": "https://finance.sina.com.cn/"})
                text = urllib.request.urlopen(req, timeout=25).read().decode("gbk", "ignore")
                rows = json.loads(text)
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5 * (attempt + 1))
        if not rows:
            continue  # 该页彻底失败则跳过，继续后续页
        for row in rows:
            symbol = str(row.get("symbol", ""))       # sh600000 / sz000001 / bj920000
            code = str(row.get("code", ""))
            market = 1 if symbol.startswith("sh") else 0
            stocks.append({
                "code": code, "market": market,
                "name": str(row.get("name", "")).strip(),
                "price": row.get("trade"), "change": row.get("changepercent"),
                "mktcap": None,
            })
        if len(rows) < 80:
            break
    return stocks


def fetch_stock_list() -> list[dict]:
    """拉取全部 A 股列表：优先新浪，失败回退东财；结果本地缓存当天有效。"""
    cache = _cache_path("stock_list.json")
    if os.path.exists(cache):
        try:
            age = datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache))
            if age < timedelta(hours=12):
                with open(cache, "r", encoding="utf-8") as fh:
                    cached = json.load(fh)
                if len(cached) > 3000:
                    return cached
        except Exception:  # noqa: BLE001
            pass

    stocks: list[dict] = []
    try:
        stocks = _fetch_list_sina()
    except Exception as exc:  # noqa: BLE001
        print(f"      新浪列表不可用({type(exc).__name__})，切换东财备份源 ...", flush=True)
    if len(stocks) < 3000:
        try:
            stocks = _fetch_list_eastmoney()
        except Exception as exc:  # noqa: BLE001
            print(f"      东财列表亦不可用({type(exc).__name__})", flush=True)
    if stocks:
        try:
            with open(cache, "w", encoding="utf-8") as fh:
                json.dump(stocks, fh, ensure_ascii=False)
        except OSError:
            pass
    return stocks


def excluded(code: str, name: str) -> bool:
    upper = name.upper().replace(" ", "")
    if "ST" in upper or "退" in name or "PT" in upper:
        return True
    if code.startswith(("688", "689")):                 # 科创板
        return True
    if code.startswith(("43", "83", "87", "92")) or code.startswith("8"):  # 北交所
        return True
    if not (code.startswith(("0", "3", "6"))):
        return True
    return False


def _parse_kline_lines(lines: list[str]) -> list[dict]:
    bars = []
    for line in lines:
        p = line.split(",")
        if len(p) < 11:
            continue
        def num(x):
            try:
                return float(x)
            except (ValueError, TypeError):
                return 0.0
        bars.append({
            "date": p[0], "open": num(p[1]), "close": num(p[2]),
            "high": num(p[3]), "low": num(p[4]), "volume": num(p[5]),
            "amount": num(p[6]), "pct": num(p[8]), "turn": num(p[10]),
        })
    return bars


def fetch_kline(market: int, code: str, limit: int, cfg: dict) -> list[dict] | None:
    """抓取前复权日 K；先查本地缓存，失败时回退腾讯数据源。"""
    cache_dir = os.path.join(BASE_DIR, "output", ".cache")
    os.makedirs(cache_dir, exist_ok=True)
    cache_file = os.path.join(cache_dir, f"{code}.json")
    if os.path.exists(cache_file):
        try:
            age = datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))
            if age < timedelta(hours=cfg["cache_hours"]):
                with open(cache_file, "r", encoding="utf-8") as fh:
                    return _parse_kline_lines(json.load(fh))
        except Exception:  # noqa: BLE001 - 缓存损坏则重新抓取
            pass

    lines: list[str] = []
    secid = f"{market}.{code}"
    try:
        url = (
            "https://63.push2his.eastmoney.com/api/qt/stock/kline/get"
            f"?secid={secid}&fields1=f1,f2,f3,f4,f5,f6"
            "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
            f"&klt=101&fqt=1&beg=0&end=20500101&lmt={limit}"
        )
        data = json.loads(http_get(url)).get("data") or {}
        lines = data.get("klines") or []
    except Exception:  # noqa: BLE001
        lines = []

    if not lines:
        try:  # 腾讯备用源（前复权）
            prefix = "sh" if market == 1 else "sz"
            url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
                   f"?param={prefix}{code},day,,,{limit},qfq")
            node = json.loads(http_get(url)).get("data", {}).get(prefix + code, {})
            rows = node.get("qfqday") or node.get("day") or []
            prev = None
            for row in rows:
                if len(row) < 6:
                    continue
                close = float(row[2])
                pct = 0.0 if prev in (None, 0) else (close / prev - 1) * 100
                prev = close
                lines.append(f"{row[0]},{row[1]},{row[2]},{row[3]},{row[4]},"
                             f"{row[5]},0,0,{pct:.2f},0,0")
        except Exception:  # noqa: BLE001
            return None

    if not lines:
        return None
    try:
        with open(cache_file, "w", encoding="utf-8") as fh:
            json.dump(lines, fh, ensure_ascii=False)
    except OSError:
        pass
    return _parse_kline_lines(lines)


# ---------------------------------------------------------------------------
# 指标与形态识别
# ---------------------------------------------------------------------------
def sma(values: list[float], period: int) -> list[float | None]:
    """简单移动平均；不足 period 根的位置返回 None。"""
    out: list[float | None] = []
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= period:
            s -= values[i - period]
        out.append(s / period if i >= period - 1 else None)
    return out


def limit_threshold(code: str) -> float:
    return 19.8 if code.startswith(("300", "301")) else 9.8


def analyze(stock: dict, bars: list[dict], cfg: dict) -> dict | None:
    """识别单阳立桩 → 缩量不破 → 放量过顶结构，返回命中结果或 None。"""
    n = len(bars)
    if n < cfg["min_bars"]:
        return None

    dates = [b["date"] for b in bars]
    op = [b["open"] for b in bars]
    close = [b["close"] for b in bars]
    high = [b["high"] for b in bars]
    low = [b["low"] for b in bars]
    volume = [b["volume"] for b in bars]
    pct = [b["pct"] for b in bars]

    ma5 = sma(close, 5)
    ma10 = sma(close, 10)
    ma20 = sma(close, 20)
    ma60 = sma(close, 60)
    th = limit_threshold(stock["code"])
    window_start = max(5, n - cfg["lookback"])   # 首阳前至少留 5 根算量比
    stage = cfg["stage"]

    # 硬条件：最近 1 个交易日收盘必须站上 MA20（confirm / watch 两种模式均适用）
    if cfg["ma20_latest_required"] and (ma20[-1] is None or close[-1] <= ma20[-1]):
        return None

    # 确认笔位置（confirm 模式）；watch 模式最新交易日即横盘末日
    # 突破首阳的交易日最多允许 confirm_offset_max 根（默认 1），更早的突破一律剔除
    offset = min(max(int(cfg.get("confirm_offset", 0)), 0), cfg["confirm_offset_max"])
    k_confirm = n - 1 - offset
    if stage == "confirm" and k_confirm < window_start + cfg["consol_min"]:
        return None

    best: dict | None = None
    best_score = -1e9

    lengths = range(cfg["consol_min"], cfg["consol_hard"] + 1)
    for L in lengths:
        if stage == "confirm":
            k = k_confirm
            i = k - L - 1                      # 首阳索引
            end_consol = k - 1                 # 横盘末日索引
        else:
            i = n - 1 - L                      # 横盘延续到最新交易日
            end_consol = n - 1
            k = None
        if i < window_start or i <= 0 or end_consol >= n:
            continue
        if op[i] <= 0 or volume[i] <= 0 or low[i] <= 0:
            continue

        # —— 1. 首阳（左竖）——
        body_pct = (close[i] - op[i]) / op[i] * 100
        first_limit = pct[i] >= th or body_pct >= th
        if body_pct < cfg["body_min"] and not first_limit:
            continue
        earlier_vol = volume[i - 5:i]
        if len(earlier_vol) < 5:
            continue
        avg5 = sum(earlier_vol) / 5.0
        if avg5 <= 0:
            continue
        vol_ratio = volume[i] / avg5
        if vol_ratio < cfg["first_vol_ratio"]:
            continue
        over_vol = vol_ratio > cfg["first_vol_max"]   # 爆量分歧过大，降权

        # 起涨位置：首阳前 20 日低点 → 首阳收盘的涨幅（可选硬条件，默认关闭）
        if cfg["min_rise"] > 0:
            prior = low[max(0, i - 20):i]
            if prior:
                base = min(prior)
                if base > 0 and (close[i] - base) / base * 100 < cfg["min_rise"]:
                    continue

        # —— 2. 中间横笔（单阳不破段）——
        consol = range(i + 1, end_consol + 1)
        lowest = min(low[j] for j in consol)
        closes_min = min(close[j] for j in consol)
        # 硬条件：横盘期收盘价不得高于首阳收盘价，且盘中不得越过首阳最高价。
        # 防止横盘中途假突破后回落，仍被误判为「尚未过顶」的潜伏形态。
        if any(close[j] > close[i] + 1e-9 for j in consol):
            continue
        if any(high[j] > high[i] + 1e-9 for j in consol):
            continue
        # 硬条件：收盘价不破首阳最低价；严格派额外要求盘中最低价也不破
        if closes_min < low[i]:
            continue
        if not cfg["loose_low"] and lowest < low[i]:
            continue

        # 强弱分级：看横盘最低价相对首阳的位置
        body_mid = op[i] + (close[i] - op[i]) / 2.0
        if lowest >= close[i] - 1e-9:
            grade, grade_pts = "超强N", 30.0
        elif lowest >= body_mid - 1e-9:
            grade, grade_pts = "标准N", 20.0
        else:
            grade, grade_pts = "弱N", 10.0

        # 横盘缩量：均量需缩至首阳量的一定比例以内
        consol_avg = sum(volume[j] for j in consol) / L
        shrink = consol_avg / volume[i]
        if shrink > cfg["consol_vol_ratio"]:
            continue
        up_days = sum(1 for j in consol if close[j] >= op[j])
        box_top = max(high[j] for j in consol)

        # —— 横盘末日均线粘合度（蓄势充分度，测量点 = end_consol）——
        # confirm 模式为确认笔前一根，watch 模式为最新交易日；不在确认笔之后测量。
        adh_idx = end_consol
        adh_vals = [m[adh_idx] for m in (ma5, ma10, ma20)
                    if m is not None and m[adh_idx] is not None and m[adh_idx] > 0]
        adh3 = ((max(adh_vals) - min(adh_vals)) / min(adh_vals) * 100
                if len(adh_vals) == 3 else None)
        adh4 = None
        if adh3 is not None and ma60 is not None:
            m60 = ma60[adh_idx]
            if m60 is not None and m60 > 0:
                all_vals = adh_vals + [m60]
                adh4 = (max(all_vals) - min(all_vals)) / min(all_vals) * 100
        if cfg.get("require_consol_adhesion"):
            if adh3 is None or adh3 > cfg["consol_adhesion_max"]:
                continue
            # 下跌趋势中的粘合多为下跌中继，要求 MA60 走平或上行
            if (adh_idx > 0 and ma60 is not None and ma60[adh_idx] is not None
                    and ma60[adh_idx - 1] is not None
                    and ma60[adh_idx] < ma60[adh_idx - 1]):
                continue

        # —— 3. 右竖（确认笔）——
        kb = None
        break_ratio = None
        break_pct = None
        if stage == "confirm":
            if k is None or k >= n:
                continue
            if close[k] <= op[k]:                       # 必须阳线
                continue
            kb = (close[k] - op[k]) / op[k] * 100
            if kb < cfg["break_body_min"] and pct[k] < th:
                continue
            break_ratio = volume[k] / volume[i] if volume[i] > 0 else 0.0
            if break_ratio < cfg["break_vol_ratio"]:     # 过前高不能缩量
                continue
            if high[i] <= 0 or close[k] <= high[i] or close[k] <= box_top:
                continue                                 # 收盘必须过首阳高点与箱体上沿
            break_pct = (close[k] - high[i]) / high[i] * 100
            if break_pct > cfg["break_pct_max"]:
                continue                                 # 突破幅度过大，追高过热，剔除
            # 突破后若已有回踩（offset>0），要求收盘不破首阳高点（转支撑）
            if offset > 0 and any(close[j] < high[i] for j in range(k + 1, n)):
                continue
        else:
            # 潜伏模式：最新交易日仍在横盘内，且当前价尚未过首阳高点
            if close[-1] >= high[i]:
                continue

        # —— 评分（用于排序，并作为最终门槛）——
        score = grade_pts
        score += min(body_pct, 15.0)
        if first_limit:
            score += 10
        score += min(vol_ratio * 2.0, 10.0)
        if over_vol:
            score -= 10
        score += max(0.0, (cfg["consol_vol_ratio"] - shrink)
                     / cfg["consol_vol_ratio"] * 12.0)
        if up_days > L - up_days:
            score += 5
        if L <= cfg["consol_max"]:
            score += 5
        else:
            score -= 8                                   # 8~9 根，时间偏长
        if cfg.get("consol_adhesion_bonus") and adh3 is not None:
            score += 8 if adh3 <= 2 else 5 if adh3 <= 3 else 2 if adh3 <= 5 else 0
        if ma20[i] is not None and close[i] > ma20[i]:
            score += 8
        if ma60[i] is not None and close[i] > ma60[i]:
            score += 4
        if (ma5[i] is not None and ma10[i] is not None and ma20[i] is not None
                and close[i] > ma5[i] and close[i] > ma10[i] and close[i] > ma20[i]):
            score += 5                                   # 一阳穿多线
        if ma20[-1] is not None and ma20[max(0, n - 6)] is not None:
            if ma20[-1] > ma20[max(0, n - 6)]:
                score += 8
        if stage == "confirm":
            score += min(15.0, (kb or 0.0) * 2.0)
            if break_ratio is not None and 0.8 <= break_ratio <= 1.5:
                score += 10                              # 放量过顶健康区间
        if grade == "弱N" and stage == "confirm":
            score -= 6
        if score < cfg["min_score"]:
            continue                                  # 综合评分不足，不作为最终结果
        if score > best_score:
            best_score = score
            status = ("命中" if (grade != "弱N" and L <= cfg["consol_max"])
                      else "备选(弱N/横盘偏长)")
            if stage == "watch":
                status = "潜伏(待过顶)"
            best = {
                "代码": stock["code"],
                "名称": stock["name"],
                "最新价": round(close[-1], 2),
                "最新涨幅%": round(pct[-1], 2),
                "总市值(亿)": (round(stock["mktcap"] / 10000, 1)
                               if stock.get("mktcap") else None),
                "状态": status,
                "形态分级": grade,
                "运行模式": "过顶确认" if stage == "confirm" else "潜伏待突破",
                "首阳日": dates[i],
                "首阳实体涨幅%": round(body_pct, 2),
                "首阳涨幅%": round(pct[i], 2),
                "首阳量比": round(vol_ratio, 2),
                "首阳涨停": "是" if first_limit else "否",
                "横盘起日": dates[i + 1],
                "横盘止日": dates[end_consol],
                "横盘根数": L,
                "横盘最低价": round(lowest, 2),
                "横盘缩量比": round(shrink, 2),
                "横盘粘合度%": round(adh3, 2) if adh3 is not None else None,
                "四线粘合度%": round(adh4, 2) if adh4 is not None else None,
                "粘合等级": (
                    "高度粘合" if adh3 is not None and adh3 <= 2 else
                    "粘合" if adh3 is not None and adh3 <= 3 else
                    "轻度粘合" if adh3 is not None and adh3 <= 5 else
                    "发散" if adh3 is not None else "数据不足"
                ),
                "横盘阳线数": up_days,
                "箱体上沿": round(box_top, 2),
                "防守位(首阳低点)": round(low[i], 2),
                "确认日": dates[k] if stage == "confirm" else None,
                "确认实体涨幅%": round(kb, 2) if kb is not None else None,
                "确认量比": round(break_ratio, 2) if break_ratio is not None else None,
                "突破幅度%": round(break_pct, 2) if break_pct is not None else None,
                "MA20向上": ("是" if ma20[-1] is not None
                             and ma20[max(0, n - 6)] is not None
                             and ma20[-1] > ma20[max(0, n - 6)] else "否"),
                "评分": round(score, 1),
                "_first_high": round(high[i], 2),
            }
    return best


def analyze_all(stock: dict, bars: list[dict], cfg: dict) -> list[dict]:
    """按 cfg['stage'] 运行一种或两种模式，返回全部命中结果。

    both 模式分别以 confirm / watch 运行 analyze 并合并；两种模式互斥
    （confirm 要求已过顶，watch 要求尚未过顶），同一只个股最多各命中一次，
    结果用「运行模式」字段区分。
    """
    if cfg["stage"] != "both":
        item = analyze(stock, bars, cfg)
        return [item] if item else []
    out: list[dict] = []
    for sub_stage in ("confirm", "watch"):
        sub_cfg = dict(cfg)
        sub_cfg["stage"] = sub_stage
        item = analyze(stock, bars, sub_cfg)
        if item:
            out.append(item)
    return out


# ---------------------------------------------------------------------------
# 结果保存与展示
# ---------------------------------------------------------------------------
def _write_xlsx(path: str, results: list[dict], fields: list[str]) -> bool:
    """写 Excel/WPS 友好版：代码列强制为文本，避免前导 0 被表格软件吃掉。"""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("      未安装 openpyxl，跳过 xlsx 输出（pip install openpyxl）", flush=True)
        return False

    wb = Workbook()
    ws = wb.active
    ws.title = "单阳不破筛选结果"
    ws.append(fields)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")
    for row in results:
        ws.append([row.get(f) for f in fields])

    if "代码" in fields and results:
        col = fields.index("代码") + 1
        for r in range(2, ws.max_row + 1):
            cell = ws.cell(row=r, column=col)
            cell.value = str(cell.value or "").zfill(6)
            cell.number_format = "@"          # 文本格式，保留 002187 这类前导 0

    for i, field in enumerate(fields, 1):
        sample = [len(str(r.get(field, ""))) for r in results[:200]]
        width = max([len(field) * 2] + sample) + 2
        ws.column_dimensions[get_column_letter(i)].width = min(max(width, 10), 30)
    ws.freeze_panes = "A2"
    wb.save(path)
    return True


def save_results(results: list[dict], cfg: dict, out_dir: str,
                 scope: str = "") -> tuple[str, str]:
    results.sort(key=lambda x: (x["状态"] != "命中", -x["评分"]))
    n_confirm = sum(1 for r in results
                    if r.get("运行模式") == "过顶确认" and r["状态"] == "命中")
    n_watch = sum(1 for r in results if r.get("运行模式") == "潜伏待突破")
    n_watchlist = sum(1 for r in results if r["状态"].startswith("备选"))
    print(f"[2/3] 扫描完成：过顶确认命中 {n_confirm} 只，备选 {n_watchlist} 只，"
          f"潜伏待突破 {n_watch} 只", flush=True)

    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    csv_path = os.path.join(out_dir, f"single_yang_{stamp}.csv")
    json_path = os.path.join(out_dir, f"single_yang_{stamp}.json")
    xlsx_path = os.path.join(out_dir, f"single_yang_{stamp}.xlsx")
    fields = [k for k in results[0].keys() if not k.startswith("_")] if results else []

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in results:
            writer.writerow(row)
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump({"generated_at": datetime.now().isoformat(timespec="seconds"),
                   "config": cfg, "scope": scope, "count": len(results),
                   "results": results}, fh, ensure_ascii=False, indent=2)
    xlsx_ok = _write_xlsx(xlsx_path, results, fields) if results else False

    saved = f"      {csv_path}\n      {json_path}"
    if xlsx_ok:
        saved += f"\n      {xlsx_path}（Excel/WPS 用这个，代码保留前导 0）"
    print(f"[3/3] 结果已保存：\n{saved}", flush=True)
    if results:
        show = ["代码", "名称", "最新价", "总市值(亿)", "状态", "运行模式", "形态分级",
                "首阳日", "首阳实体涨幅%", "横盘根数", "横盘缩量比", "横盘粘合度%",
                "突破幅度%", "防守位(首阳低点)", "评分"]
        cols = [c for c in show if c in fields]
        widths = {c: max(len(c), *(len(str(r[c])) for r in results[:50])) for c in cols}
        print("\n" + " | ".join(c.ljust(widths[c]) for c in cols))
        print("-" * sum(widths[c] + 3 for c in cols))
        for row in results[:50]:
            print(" | ".join(str(row[c]).ljust(widths[c]) for c in cols))
        if len(results) > 50:
            print(f"... 其余 {len(results) - 50} 只见结果文件")
    return csv_path, json_path


def _fresh_by_trade_day(cache_file: str, trade_day: str | None,
                        bars: list[dict] | None = None) -> bool:
    """按最新交易日判断 K 线缓存是否新鲜（替代固定小时数计时）。

    满足任一条件即视为新鲜：
      1. 缓存最后一根 K 线的日期 == 最新交易日；
      2. 缓存文件的修改日期严格晚于最新交易日 —— 停牌股数据虽旧，但已在新
         交易日后重新抓过，重拉也拿不到新数据，避免每次运行重复请求。
         注意不能用 >=：新交易日当天的缓存可能是盘中抓的，数据尚未更新。
    trade_day 为空时返回 False，由调用方决定回退策略。
    """
    if not trade_day:
        return False
    try:
        if bars is None:
            with open(cache_file, "r", encoding="utf-8") as fh:
                bars = json.load(fh)
        if not bars:
            return False
        last = bars[-1].get("date") if isinstance(bars[-1], dict) else None
        if last == trade_day:
            return True
        cached_on = datetime.fromtimestamp(os.path.getmtime(cache_file)).date()
        return cached_on > datetime.strptime(trade_day, "%Y-%m-%d").date()
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False


# ---------------------------------------------------------------------------
# 服务端数据源主流程（BaoStock / AKShare 共用：稳定、免费、服务端协议）
# ---------------------------------------------------------------------------
def _load_server_source(source: str):
    """延迟导入数据源模块，返回 (模块, 缓存前缀, 显示名)。"""
    if source == "akshare":
        import akshare_source as ssrc
        return ssrc, "ak", "AKShare"
    import baostock_source as ssrc
    return ssrc, "bs", "BaoStock"


def run_server_source(cfg: dict, limit: int, out_dir: str,
                      source: str = "baostock", refresh: bool = False) -> list[dict]:
    """串行 + 缓存 + 每 300 只重连，资源占用低，可随时中断续跑。两源共用。"""
    ssrc, prefix, label = _load_server_source(source)

    print(f"[1/3] {label} 登录并拉取 A 股列表 ...", flush=True)
    if not ssrc.login():
        print(f"      {label} 登录失败，请检查网络或改用 --source akshare", flush=True)
        return []
    stocks = ssrc.fetch_all_stocks()
    trade_day = ssrc._cached_trade_day   # 本轮最新交易日，用于判断缓存是否过期
    print(f"      最新交易日：{trade_day}", flush=True)
    # 补充总市值与当前价（BaoStock 走新浪快照，AKShare 复用 spot_em 快照，均按交易日判断缓存）
    print("      补充市值与股价数据 ...", flush=True)
    stocks = ssrc.enrich_market_cap(stocks, refresh=refresh, trade_day=trade_day)
    try:  # 缓存完整列表供离线模式使用
        with open(_cache_path(f"{prefix}_stock_list.json"), "w", encoding="utf-8") as fh:
            json.dump(stocks, fh, ensure_ascii=False)
    except OSError:
        pass
    # 前置过滤：ST、市值、股价（与参考项目一致）
    max_cap, max_px = cfg["max_mktcap"], cfg["max_price"]
    filtered = []
    for s in stocks:
        if s.get("is_st"):
            continue
        cap, px = s.get("mktcap"), s.get("price")
        if cap is not None and cap > max_cap:   # 市值超限直接排除
            continue
        if px is not None and px > max_px:      # 股价超限直接排除
            continue
        filtered.append(s)
    stocks = filtered
    if limit > 0:
        stocks = stocks[:limit]
    print(f"      过滤 ST/板块/市值>{max_cap/10000:.0f}亿/股价>{max_px}元后待扫描 {len(stocks)} 只",
          flush=True)

    results: list[dict] = []
    errors = 0
    cache_hits = 0
    for i, stock in enumerate(stocks, 1):
        code = stock["code"]
        cache_file = _cache_path(f"{prefix}_{code}.json")
        bars = None
        if not refresh and os.path.exists(cache_file):
            try:
                # 按最新交易日判断，而非固定小时数：出现新交易日即自动重拉
                if _fresh_by_trade_day(cache_file, trade_day):
                    with open(cache_file, "r", encoding="utf-8") as fh:
                        bars = json.load(fh)
                    cache_hits += 1
            except Exception:  # noqa: BLE001
                bars = None
        if not bars:
            bars = ssrc.fetch_kline(code, stock["market"], cfg["lookback"] + 30,
                                    trade_day=ssrc._cached_trade_day)
            if bars:
                try:
                    with open(cache_file, "w", encoding="utf-8") as fh:
                        json.dump(bars, fh, ensure_ascii=False)
                except OSError:
                    pass
        if not bars:
            errors += 1
        else:
            try:
                for item in analyze_all(stock, bars, cfg):
                    results.append(item)
            except Exception:  # noqa: BLE001
                errors += 1

        if i % 300 == 0:
            print(f"      已处理 {i}/{len(stocks)}（缓存 {cache_hits}，异常 {errors}）...",
                  flush=True)
            ssrc.logout()      # 定期重连，避免长连接超时（AKShare 为空操作）
            ssrc.login()
        if i % 1000 == 0:      # 每千只落盘一次，中断也能保留结果
            save_results(list(results), cfg, out_dir, scope=f"{label} 前 {i} 只")
    ssrc.logout()
    print(f"      缓存命中 {cache_hits} 只，数据异常 {errors} 只", flush=True)
    save_results(results, cfg, out_dir, scope=f"{label} 全市场")
    return results


def run_baostock(cfg: dict, limit: int, out_dir: str,
                 refresh: bool = False) -> list[dict]:
    """BaoStock 主流程（兼容旧调用）。"""
    return run_server_source(cfg, limit, out_dir, source="baostock", refresh=refresh)


def run_akshare(cfg: dict, limit: int, out_dir: str,
                refresh: bool = False) -> list[dict]:
    """AKShare 备用源主流程；接口与 BaoStock 完全一致。"""
    return run_server_source(cfg, limit, out_dir, source="akshare", refresh=refresh)


# ---------------------------------------------------------------------------
# 离线筛选：合并 BaoStock 缓存与网页缓存，不发任何网络请求
# ---------------------------------------------------------------------------
def run_offline(cfg: dict, limit: int, out_dir: str) -> list[dict]:
    # 股票列表：优先 BaoStock 缓存（板块更干净），回退新浪缓存
    stocks: list[dict] = []
    bs_list_cache = _cache_path("bs_stock_list.json")
    if os.path.exists(bs_list_cache):
        try:
            with open(bs_list_cache, "r", encoding="utf-8") as fh:
                stocks = json.load(fh)
        except Exception:  # noqa: BLE001
            pass
    if not stocks:
        ak_list_cache = _cache_path("ak_stock_list.json")
        if os.path.exists(ak_list_cache):
            try:
                with open(ak_list_cache, "r", encoding="utf-8") as fh:
                    stocks = json.load(fh)
            except Exception:  # noqa: BLE001
                pass
    if not stocks:
        cache = _cache_path("stock_list.json")
        if not os.path.exists(cache):
            print("离线模式缺少股票列表缓存，请先联网运行一次", flush=True)
            return []
        with open(cache, "r", encoding="utf-8") as fh:
            stocks = json.load(fh)
    max_cap, max_px = cfg["max_mktcap"], cfg["max_price"]
    filtered = []
    for s in stocks:
        if s.get("is_st") or excluded(s["code"], s.get("name", "")):
            continue
        cap, px = s.get("mktcap"), s.get("price")
        if cap is not None and cap > max_cap:
            continue
        if px is not None and px > max_px:
            continue
        filtered.append(s)
    stocks = filtered
    if limit > 0:
        stocks = stocks[:limit]

    results: list[dict] = []
    scanned = 0
    for stock in stocks:
        code = stock["code"]
        bars = None
        bs_cache = _cache_path(f"bs_{code}.json")     # BaoStock dict 列表
        ak_cache = _cache_path(f"ak_{code}.json")     # AKShare dict 列表
        web_cache = _cache_path(f"{code}.json")      # 网页 klines 字符串列表
        if os.path.exists(bs_cache):
            try:
                with open(bs_cache, "r", encoding="utf-8") as fh:
                    bars = json.load(fh)
            except Exception:  # noqa: BLE001
                pass
        elif os.path.exists(ak_cache):
            try:
                with open(ak_cache, "r", encoding="utf-8") as fh:
                    bars = json.load(fh)
            except Exception:  # noqa: BLE001
                pass
        elif os.path.exists(web_cache):
            try:
                with open(web_cache, "r", encoding="utf-8") as fh:
                    bars = _parse_kline_lines(json.load(fh))
            except Exception:  # noqa: BLE001
                pass
        if not bars:
            continue
        scanned += 1
        try:
            for item in analyze_all(stock, bars, cfg):
                results.append(item)
        except Exception:  # noqa: BLE001
            pass
    print(f"离线模式：扫描 {scanned} 只缓存股票", flush=True)
    save_results(results, cfg, out_dir, scope=f"离线缓存 {scanned} 只")
    return results


# ---------------------------------------------------------------------------
# 网页接口主流程（备用：BaoStock 不可用时使用）
# ---------------------------------------------------------------------------
def run(cfg: dict, workers: int, limit: int, out_dir: str,
        offline: bool = False) -> list[dict]:
    print("[1/3] 拉取 A 股股票列表 ...", flush=True)
    if offline:
        cache = _cache_path("stock_list.json")
        if not os.path.exists(cache):
            print("      离线模式缺少股票列表缓存，请先联网运行一次", flush=True)
            return []
        with open(cache, "r", encoding="utf-8") as fh:
            stocks = json.load(fh)
        print("      离线模式：使用本地缓存股票列表", flush=True)
    else:
        stocks = fetch_stock_list()
    print(f"      共 {len(stocks)} 只，开始过滤板块与 ST ...", flush=True)
    stocks = [s for s in stocks if not excluded(s["code"], s["name"])]
    if limit > 0:
        stocks = stocks[:limit]
    print(f"      待扫描 {len(stocks)} 只", flush=True)

    results: list[dict] = []
    errors = 0
    done = 0
    with ThreadPoolExecutor(max_workers=1 if offline else workers) as pool:
        futures = {}
        for s in stocks:
            if offline:
                cache_file = _cache_path(f"{s['code']}.json")
                if not os.path.exists(cache_file):
                    continue
                try:
                    with open(cache_file, "r", encoding="utf-8") as fh:
                        futures[pool.submit(lambda lines=fh.read(): lines)] = s
                except OSError:
                    continue
            else:
                futures[pool.submit(fetch_kline, s["market"], s["code"],
                                    cfg["lookback"] + 30, cfg)] = s
        total = len(futures)
        print(f"      有数据 {total} 只，开始筛选 ...", flush=True)
        for future in as_completed(futures):
            stock = futures[future]
            done += 1
            if done % 500 == 0:
                print(f"      已处理 {done}/{total} ...", flush=True)
            try:
                raw = future.result()
                bars = _parse_kline_lines(json.loads(raw)) if offline else raw
                if not bars:
                    errors += 1
                    continue
                for item in analyze_all(stock, bars, cfg):
                    results.append(item)
            except Exception:  # noqa: BLE001 - 单只失败不影响整体
                errors += 1

    print(f"      网页源扫描完成，数据异常 {errors} 只", flush=True)
    save_results(results, cfg, out_dir, scope="网页接口")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="单阳不破选股器：筛选『放量立桩—缩量不破—放量过顶』N 字接力形态")
    parser.add_argument("--stage", choices=["both", "confirm", "watch"],
                        default=DEFAULT_CFG["stage"],
                        help="both=过顶确认+潜伏待突破都输出（默认）/ confirm=仅过顶确认 / watch=仅潜伏")
    parser.add_argument("--body-min", type=float, default=DEFAULT_CFG["body_min"],
                        help="首阳实体涨幅下限%%，默认 5.0（强势取 7）")
    parser.add_argument("--first-vol-ratio", type=float,
                        default=DEFAULT_CFG["first_vol_ratio"],
                        help="首阳量 / 前5日均量下限，默认 1.5")
    parser.add_argument("--first-vol-max", type=float,
                        default=DEFAULT_CFG["first_vol_max"],
                        help="首阳量 / 前5日均量上限（超过降权），默认 8.0")
    parser.add_argument("--consol-min", type=int, default=DEFAULT_CFG["consol_min"],
                        help="横盘最少根数，默认 3")
    parser.add_argument("--consol-max", type=int, default=DEFAULT_CFG["consol_max"],
                        help="横盘偏好上限（3~7 最佳），默认 7")
    parser.add_argument("--consol-hard", type=int, default=DEFAULT_CFG["consol_hard"],
                        help="横盘硬上限（超过作废），默认 9")
    parser.add_argument("--consol-vol-ratio", type=float,
                        default=DEFAULT_CFG["consol_vol_ratio"],
                        help="横盘均量 / 首阳量上限（缩量），默认 0.7")
    parser.add_argument("--break-vol-ratio", type=float,
                        default=DEFAULT_CFG["break_vol_ratio"],
                        help="确认笔量 / 首阳量下限，默认 0.8")
    parser.add_argument("--break-body-min", type=float,
                        default=DEFAULT_CFG["break_body_min"],
                        help="确认笔实体涨幅下限%%，默认 3.0")
    parser.add_argument("--break-pct-max", type=float,
                        default=DEFAULT_CFG["break_pct_max"],
                        help="突破幅度上限%%（确认笔收盘高于首阳高点），默认 5.0")
    parser.add_argument("--confirm-offset", type=int,
                        default=DEFAULT_CFG["confirm_offset"],
                        help="确认笔距最新交易日根数，默认 0（今天过顶），硬上限 1")
    parser.add_argument("--loose-low", action="store_true",
                        help="放宽盘中最低不破为只看收盘不破（弱N也可入选）")
    parser.add_argument("--min-rise", type=float, default=DEFAULT_CFG["min_rise"],
                        help="首阳前20日低点到首阳收盘最小涨幅%%，默认 0（不启用）")
    parser.add_argument("--require-consol-adhesion", action="store_true",
                        help="硬过滤：横盘末日 MA5/10/20 粘合且 MA60 不下行（默认关，仅加分）")
    parser.add_argument("--consol-adhesion-max", type=float,
                        default=DEFAULT_CFG["consol_adhesion_max"],
                        help="横盘粘合度硬过滤上限%%（配合 --require-consol-adhesion，默认 3.0）")
    parser.add_argument("--min-score", type=float, default=DEFAULT_CFG["min_score"],
                        help="综合评分下限，低于该值的结果不输出（默认 60）")
    parser.add_argument("--limit", type=int, default=0, help="只扫描前 N 只（调试用）")
    parser.add_argument("--workers", type=int, default=16, help="并发线程数，默认 16（web 源）")
    parser.add_argument("--out", default=os.path.join(BASE_DIR, "output"),
                        help="结果输出目录")
    parser.add_argument("--no-cache", action="store_true", help="忽略 K 线缓存")
    parser.add_argument("--offline", action="store_true",
                        help="离线模式：只用本地已缓存数据筛选，不发起任何网络请求")
    parser.add_argument("--source", choices=["baostock", "akshare", "web"], default="baostock",
                        help="数据源：baostock（默认，稳定）/ akshare（备用，开源免费）/ web（网页接口，易被风控）")
    parser.add_argument("--interval", type=float, default=None,
                        help="相邻两次行情请求的最小休息间隔（秒），默认 0.3；"
                             "也可设环境变量 SCREENER_REQUEST_INTERVAL。调大更安全但更慢")
    parser.add_argument("--max-mktcap", type=float, default=DEFAULT_CFG["max_mktcap"],
                        help="最大总市值（万元），默认 3000000（300 亿）")
    parser.add_argument("--max-price", type=float, default=DEFAULT_CFG["max_price"],
                        help="最大当前股价（元），默认 50")
    args = parser.parse_args()

    if args.interval is not None:
        rate_limit.set_interval(args.interval)
    print(f"请求休息间隔：{rate_limit.get_interval():.2f} 秒/次（防风控）", flush=True)

    cfg = dict(DEFAULT_CFG)
    cfg.update({
        "stage": args.stage,
        "body_min": args.body_min,
        "first_vol_ratio": args.first_vol_ratio,
        "first_vol_max": args.first_vol_max,
        "consol_min": args.consol_min,
        "consol_max": args.consol_max,
        "consol_hard": args.consol_hard,
        "consol_vol_ratio": args.consol_vol_ratio,
        "break_vol_ratio": args.break_vol_ratio,
        "break_body_min": args.break_body_min,
        "break_pct_max": args.break_pct_max,
        "confirm_offset": args.confirm_offset,
        "loose_low": args.loose_low,
        "min_rise": args.min_rise,
        "require_consol_adhesion": args.require_consol_adhesion,
        "consol_adhesion_max": args.consol_adhesion_max,
        "min_score": args.min_score,
        "max_mktcap": args.max_mktcap,
        "max_price": args.max_price,
        "cache_hours": 0 if args.no_cache else DEFAULT_CFG["cache_hours"],
    })
    try:
        if args.offline:
            run_offline(cfg, args.limit, args.out)
        elif args.source in ("baostock", "akshare"):
            run_server_source(cfg, args.limit, args.out,
                              source=args.source, refresh=args.no_cache)
        else:
            run(cfg, args.workers, args.limit, args.out, offline=False)
    except KeyboardInterrupt:
        print("\n已中断（已处理的数据均已缓存，可直接重跑续传）", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
