#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
统一请求节流器 —— BaoStock / AKShare / 网页接口 三类数据源共用。

目的：任意两次行情请求之间强制保留最小休息间隔，避免高频请求触发风控
（腾讯 WAF 501 / 东财 RemoteDisconnected / AKShare 上游限流）或被拉入黑名单。

用法：
  - 在每次真正发起网络请求之前调用 throttle()。
  - 间隔默认 0.3 秒，可用命令行 --interval 或环境变量 SCREENER_REQUEST_INTERVAL 覆盖。
  - 线程安全：网页源使用线程池并发，节流器用一把全局锁统一排队。
"""
from __future__ import annotations

import os
import threading
import time

DEFAULT_INTERVAL = 0.30  # 秒；相邻两次请求的最小间隔
_lock = threading.Lock()
_last_request = [0.0]


def get_interval() -> float:
    """返回当前生效的请求间隔（秒）。命令行设置优先于环境变量。"""
    return DEFAULT_INTERVAL


def set_interval(seconds: float) -> None:
    """设置全局请求间隔（秒），负数按 0 处理。"""
    global DEFAULT_INTERVAL
    try:
        DEFAULT_INTERVAL = max(0.0, float(seconds))
    except (TypeError, ValueError):
        DEFAULT_INTERVAL = 0.30


def _load_from_env() -> None:
    raw = os.environ.get("SCREENER_REQUEST_INTERVAL")
    if raw is None:
        return
    try:
        set_interval(float(raw))
    except (TypeError, ValueError):
        pass


_load_from_env()


def throttle() -> None:
    """请求前调用：保证与上一次请求间隔 >= 配置的休息间隔。"""
    interval = get_interval()
    if interval <= 0:
        return
    with _lock:
        wait = interval - (time.monotonic() - _last_request[0])
        if wait > 0:
            time.sleep(wait)
        _last_request[0] = time.monotonic()
