#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AKShare 数据源封装 —— 开源、免费、免注册的备用行情源。

为什么作为备用：
  - 当 BaoStock 服务端不可用 / 登录失败时，可无缝切换（--source akshare）
  - 接口与 baostock_source.py 完全一致，screen.py 用同一套扫描流程
  - 列表与市值一次拉取（东财 spot_em），K 线走 stock_zh_a_hist（前复权）

风控友好：
  - 每次真实网络请求前统一调用 rate_limit.throttle()，强制休息间隔，
    避免高频请求触发上游限流或被拉入黑名单。

兼容性处理：
  - AKShare 依赖通过 requirements.txt 安装；本地若存在 skill 根目录的 vendor/ 则优先使用。
  - AKShare 为可选依赖，仅在真正选择该源时导入，不影响 BaoStock 用户。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR_DIR = os.path.join(BASE_DIR, "vendor")
if VENDOR_DIR not in sys.path:
    sys.path.insert(0, VENDOR_DIR)

import rate_limit  # noqa: E402

_ak = None
_session_active = False
_cached_trade_day: str | None = None   # 最近交易日只算一次
_quotes: dict[str, dict] = {}          # 代码 -> {mktcap(万元), price}


def _akshare():
    """延迟导入 AKShare，缺失时给出清晰安装提示。"""
    global _ak
    if _ak is None:
        try:
            import akshare as ak
        except ImportError as exc:  # pragma: no cover - 取决于用户环境
            raise RuntimeError(
                "未安装 AKShare，请先执行：python -m pip install -r requirements.txt"
            ) from exc
        _ak = ak
    return _ak


def login() -> bool:
    """AKShare 无会话概念，保留接口以对齐 BaoStock。"""
    global _session_active
    _session_active = True
    return True


def logout() -> None:
    global _session_active
    _session_active = False


def _bs_code(code: str, market: int | None = None) -> str:
    """保留接口：AKShare 用纯 6 位代码，无需转换。"""
    return code.split(".")[-1]


def _latest_trade_day(max_lookback: int = 7) -> str:
    """
    获取最近交易日（优先 AKShare 交易日历，失败回退到工作日推断）。结果缓存。
    用于缓存新鲜度判断，避免节假日误判为需要全量重拉。
    """
    global _cached_trade_day
    if _cached_trade_day:
        return _cached_trade_day
    try:
        rate_limit.throttle()
        cal = _akshare().tool_trade_date_hist_sina()
        dates = [str(d)[:10] for d in cal["trade_date"].tolist()]
        today = datetime.now().strftime("%Y-%m-%d")
        past = [d for d in dates if d <= today]
        if past:
            _cached_trade_day = past[-1]
            return _cached_trade_day
    except Exception:  # noqa: BLE001 - 日历接口失败则回退
        pass
    day = datetime.now()
    while max_lookback > 0 and day.weekday() >= 5:
        day -= timedelta(days=1)
        max_lookback -= 1
    _cached_trade_day = day.strftime("%Y-%m-%d")
    return _cached_trade_day


def fetch_all_stocks(day: str | None = None) -> list[dict]:
    """
    获取沪深 A 股列表（含 ST 标记、总市值、当前价），板块过滤与 BaoStock 源一致。
    市值单位为万元，与 BaoStock/新浪快照口径保持一致，供前置过滤直接复用。
    """
    global _cached_trade_day, _quotes
    day = day or _latest_trade_day()
    _cached_trade_day = day
    rate_limit.throttle()
    try:
        df = _akshare().stock_zh_a_spot_em()
    except Exception as exc:  # noqa: BLE001
        print(f"      AKShare 股票列表拉取失败：{exc}", flush=True)
        return []

    if df is None or df.empty:
        return []

    def col(row, *names, default=0.0):
        for name in names:
            if name in df.columns:
                try:
                    return row[name]
                except (KeyError, TypeError):
                    pass
        return default

    out: list[dict] = []
    quotes: dict[str, dict] = {}
    for _, row in df.iterrows():
        code = str(col(row, "代码", default="")).strip()
        if len(code) != 6 or not code.isdigit():
            continue
        name = str(col(row, "名称", default="")).strip()
        market = 1 if code.startswith(("5", "6", "9")) else 0
        valid = (code.startswith(("600", "601", "603", "605")) if market == 1
                 else code.startswith(("000", "001", "002", "003", "300", "301")))
        if not valid:
            continue
        try:
            price = float(col(row, "最新价", default=0.0))
        except (TypeError, ValueError):
            price = 0.0
        # AKShare 总市值单位为元，换算为万元（与新浪 mktcap 口径一致）
        try:
            mktcap = float(col(row, "总市值", default=0.0)) / 10000.0
        except (TypeError, ValueError):
            mktcap = 0.0
        quotes[code] = {"mktcap": mktcap, "price": price}
        out.append({"code": code, "market": market, "name": name,
                    "is_st": "ST" in name.upper() or "退" in name,
                    "mktcap": mktcap, "price": price})
    _quotes = quotes
    try:  # 缓存快照供 enrich 复用 / 离线复核
        with open(_cache_path("akshare_quotes.json"), "w", encoding="utf-8") as fh:
            json.dump(quotes, fh)
    except OSError:
        pass
    return out


def enrich_market_cap(stocks: list[dict], refresh: bool = False,
                      trade_day: str | None = None) -> list[dict]:
    """
    用 fetch_all_stocks 已拉取的 spot_em 快照补充市值/价格，不再额外发请求。
    若内存快照为空（例如单独调用本函数），则从磁盘缓存读取；仍失败则保留原值。
    """
    global _quotes
    if not _quotes:
        cache_file = _cache_path("akshare_quotes.json")
        if os.path.exists(cache_file):
            try:
                with open(cache_file, "r", encoding="utf-8") as fh:
                    _quotes = json.load(fh)
            except Exception:  # noqa: BLE001
                _quotes = {}
    for s in stocks:
        q = _quotes.get(s["code"])
        if q:
            s["mktcap"] = q["mktcap"]
            s["price"] = q["price"]
        else:
            s.setdefault("mktcap", None)
            s.setdefault("price", None)
    return stocks


def _cache_dir() -> str:
    return os.path.join(BASE_DIR, "output", ".cache")


def _cache_path(name: str) -> str:
    cache_dir = _cache_dir()
    os.makedirs(cache_dir, exist_ok=True)
    return os.path.join(cache_dir, name)


def fetch_stock_name(full_code: str) -> str:
    """按代码查名称（批量查询时一般不需要）。"""
    code = full_code.split(".")[-1]
    if code in _quotes:
        return ""
    rate_limit.throttle()
    try:
        df = _akshare().stock_individual_info_em(symbol=code)
        for _, row in df.iterrows():
            if str(row.iloc[0]).strip() == "股票简称":
                return str(row.iloc[1]).strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


# ---------------------------------------------------------------------------
# 日 K 线（前复权）
# ---------------------------------------------------------------------------
def fetch_kline(code: str, market: int, bars: int = 180,
                end_date: str | None = None, trade_day: str | None = None) -> list[dict] | None:
    """
    获取前复权日 K，返回与 screen.analyze 兼容的 dict 列表。
    AKShare 数据 T+0（盘后更新），end_date 缺省取最近交易日。
    """
    global _cached_trade_day
    if not end_date:
        end_date = trade_day or _cached_trade_day or _latest_trade_day()
    start = (datetime.now() - timedelta(days=int(bars * 1.45) + 20)).strftime("%Y%m%d")
    end = str(end_date).replace("-", "")[:8]
    rate_limit.throttle()
    try:
        df = _akshare().stock_zh_a_hist(
            symbol=code, period="daily", start_date=start, end_date=end, adjust="qfq")
    except Exception:  # noqa: BLE001
        return None
    if df is None or df.empty:
        return None
    out: list[dict] = []
    for _, row in df.iterrows():
        try:
            date = str(row.get("日期", ""))[:10]
            out.append({
                "date": date,
                "open": float(row.get("开盘", 0) or 0),
                "high": float(row.get("最高", 0) or 0),
                "low": float(row.get("最低", 0) or 0),
                "close": float(row.get("收盘", 0) or 0),
                "volume": float(row.get("成交量", 0) or 0),
                "amount": float(row.get("成交额", 0) or 0),
                "pct": float(row.get("涨跌幅", 0) or 0),
                "turn": float(row.get("换手率", 0) or 0),
            })
        except (ValueError, TypeError):
            continue
    if not out:
        return None
    # 用真实 K 线末日修正交易日，供缓存新鲜度判断
    last = out[-1].get("date")
    if last and (not _cached_trade_day or last > _cached_trade_day):
        _cached_trade_day = last
    return out


if __name__ == "__main__":
    login()
    stocks = fetch_all_stocks()
    print(f"A股股票: {len(stocks)} 只, ST: {sum(1 for s in stocks if s['is_st'])} 只")
    print("样例:", stocks[:3])
    sample = stocks[0] if stocks else None
    bars = fetch_kline(sample["code"], sample["market"], 180) if sample else None
    print("K线样例:", bars[-2:] if bars else None)
    logout()
