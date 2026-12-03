# HuZhou Single-Yang-Unbroken Screener (胡诌单阳不破选股器)

[简体中文](README.md) | English

> ## Disclaimer — read before use
>
> - This project is **for personal learning, technical research and entertainment only**. It is **not investment advice, a recommendation, a solicitation, or a basis for any buy/sell decision**.
> - The program outputs **technical pattern screening results**, not buy or sell signals. The stock market involves risk; make your own independent judgment and consult a qualified professional when needed.
> - The authors and contributors **do not warrant the accuracy, completeness, timeliness or suitability** of the data, and **assume no liability** for any direct or indirect loss arising from the use or inability to use this project.
> - Market data comes from third-party services and **the copyright belongs to the respective providers**. This project does not bundle, distribute, resell, or publicly disclose any market data. Users must comply with the terms of service of the relevant providers.
> - Do not use this project for any unlawful purpose. Do not redistribute, resell, leak or publicly disclose cached market data or result files.

A command-line tool that screens A-share stocks for the **"Single Yang Unbroken" (单阳不破) N-shaped continuation pattern** using daily K-lines. It can also be installed as a WorkBuddy skill. It looks for a three-stage structure: **a heavy-volume bullish spike that plants the pillar (left leg) → 3 to 8 sessions of contracted-volume sideways action that never breaks the spike's low (middle bar) → a volume-backed bullish close above both the consolidation ceiling and the spike high (right leg confirmation)**. By default (`--stage both`) it outputs both breakout-confirmed and pre-breakout consolidating stocks, distinguished by the Run Mode column; use `--stage confirm` or `--stage watch` for only one category. Hard filters: every consolidation close must not exceed the spike close and every consolidation intraday high must not exceed the spike high, breakout ≤ 5% above the spike high, breakout no more than 1 trading day ago, and the latest close above MA20.

The **data source, market/board filters, market-cap and price pre-filters, cache strategy, and output format** are kept identical to [`expma-pullback-screener`](https://github.com/). The main difference is that **no EXPMA trend filter is used** — screening is based on the three-stage single-yang-unbroken pattern. Moving averages are only used for consolidation-end adhesion scoring (with an optional hard filter); they are not the primary selection criterion.

## 1. Strategy

### 1.1 Pattern illustration

```
                              ▉/   Right leg: volume-backed bullish close
                             ▉▉/   above spike high and consolidation ceiling
      ── ── ── ── ── ── ── ▉▉▉    Middle bar: 3-9 sessions, contracting volume,
             ▉             ▉       lows never break the spike's low; closes/highs
             ▉             ▉       never exceed the spike close/high; more up bars
             ▉             ▉
   ──────────▉─────────────▉──   Left leg: body gain >= 5%, volume ratio >= 1.5
             Spike (pillar)        Stop line = spike low; a close below invalidates it
```

### 1.2 Pre-filters (same as the reference project)

| Condition | Default | Description |
|-----------|---------|-------------|
| Market segment | Exclude STAR Market and Beijing Stock Exchange | Code-prefix filter |
| Risk stocks | Exclude ST / *ST / delisting | Name and data-source ST flags |
| Market cap | < CNY 30 billion (300 亿元) | Applied before any K-line fetch |
| Latest price | < CNY 50 | Applied before any K-line fetch |

The two thresholds can be changed with `--max-mktcap` (unit: CNY 10,000 / `万元`) and `--max-price`. Pre-filtering greatly reduces the number of K-lines that need to be downloaded. Note: `1 亿元 = CNY 100 million`, so `300 亿元 = CNY 30 billion`.

### 1.3 Pattern conditions

1. **Spike (left pillar)**: body gain ≥ 5% (7% or a limit-up for stronger candidates), upper/lower shadows allowed, ideally closing above several moving averages; volume ≥ 1.5× the average of the previous 5 sessions. Extreme volume (> 8×) is treated as disagreement and penalized but not hard-excluded.
2. **Middle bar (unbroken consolidation)**: 3–7 sessions is ideal, 8–9 is a fallback, and more than 9 is excluded as time decay. During consolidation **both the intraday low and the close must stay at or above the spike's low** (strict interpretation), **every close must stay at or below the spike close, and every intraday high must stay at or below the spike high** (no false breakout then fade), and the average volume must contract to within 70% of the spike's volume. More up bars than down bars is preferred. Moving-average adhesion is measured on the **last consolidation bar** (the bar before the confirmation bar, or the latest bar in watch mode) using MA5/10/20; by default it only adds score and is not a hard filter.
3. **Right leg (breakout confirmation)**: the confirmation bar must be bullish with a body gain ≥ 3% or a limit-up, volume ≥ 0.8× the spike's volume, and a **closing price** above both the spike high and the consolidation ceiling (intraday false breaks do not count), while staying ≤ 5% above the spike high (`--break-pct-max`). By default the confirmation bar is the latest trading day; `--confirm-offset` allows at most 1 previous trading day (hard cap) and requires the subsequent pullback to hold the spike high. In addition, the latest trading day's close must be above MA20 in both modes.

### 1.4 Strength grading

Graded by where the consolidation low sits relative to the spike:

| Grade | Rule | Status |
|-------|------|--------|
| Super N | Consolidation low ≥ spike close (extremely rare under the new hard filter; requires consolidation to hug the spike close) | Hit |
| Standard N | Consolidation low ≥ midpoint of the spike body | Hit |
| Weak N | Consolidation low ≥ spike low | Watchlist, penalized |

### 1.5 Invalidation conditions (hard filters)

- A **close below the spike low** during consolidation → pattern broken, N-shape invalidated
- An intraday low below the spike low (strict mode; `--loose-low` relaxes this)
- Any consolidation **close above the spike close**, or **intraday high above the spike high** → treated as a false breakout and hard-excluded
- More than **9** consolidation bars without a volume-backed breakout → time decay
- A confirmation bar that is non-bullish, low-volume, or fails to close above the spike high / consolidation ceiling → not a genuine N
- A breakout more than 5% above the spike high → excluded as chasing (tunable via `--break-pct-max`)
- A breakout older than 1 trading day → excluded as stale (`--confirm-offset` capped at 1)
- The latest close at or below MA20 → excluded as unconfirmed trend (both modes)
- Optional hard filter (off by default): with `--require-consol-adhesion`, a consolidation-end MA5/10/20 adhesion above the threshold, or a declining MA60, excludes the stock to avoid mistaking a downtrend continuation for accumulation
- **A composite score below 60 → dropped from the final results** (default threshold; tune with `--min-score`, set `0` to disable)

### 1.6 Scoring (ordering and final threshold)

Once all hard conditions are met, a score is assigned using: strength grade, spike body gain and limit-up, moderate spike volume, sufficient volume contraction during consolidation, more up bars than down, **consolidation-end MA adhesion (MA5/10/20 range: ≤2% +8 / ≤3% +5 / ≤5% +2)**, spike closing above MA20/MA60 and through multiple averages, rising MA20, and a healthy breakout volume ratio. **The score determines result order and also acts as a final threshold: results below 60 are dropped** (tunable via `--min-score`; set `0` to disable the threshold).

### 1.7 Two run modes

By default `--stage both` runs **both modes and merges the output**; each result is labelled in the Run Mode column. Use a single-mode option when only one category is needed.

| Mode | Option | Target |
|------|--------|--------|
| Both modes (default) | `--stage both` | Output both breakout-confirmed and pre-breakout stocks, labelled by mode |
| Breakout confirmation | `--stage confirm` | Breakout already happened, right leg confirmed |
| Pre-breakout watch | `--stage watch` | Still consolidating on contracting volume, awaiting the second leg |

## 2. Data source and compliance

- **Primary source: BaoStock (证券宝)**. Free, no registration, server protocol (not a web scraper), and unaffected by financial-site WAF controls. The stock list includes ST flags; K-lines are forward-adjusted daily bars with percentage-change fields.
- **Backup source: AKShare**. Switch with `--source akshare`; open-source, free and registration-free, with an interface identical to the BaoStock source (same scanning flow and pre-filters). The list and market cap come from an Eastmoney spot snapshot, and K-lines are forward-adjusted daily bars. Prefer it when BaoStock login fails or its server is unavailable.
- **Supplementary data**: for the BaoStock source, market cap and latest price come from a Sina snapshot; the AKShare source reuses its own list snapshot. Both fetch the whole market once for pre-filtering.
- **Web fallback**: `--source web` switches to Sina/Eastmoney lists plus Eastmoney/Tencent K-lines. These web endpoints have rate controls for frequent requests and are only a last resort.
- **Request spacing (anti-blacklist)**: every real request — BaoStock, AKShare or web — goes through the shared throttle `rate_limit.throttle()`, enforcing a minimum gap of `--interval` seconds between consecutive requests (default **0.3s**), with exponential backoff on failures still in place. Use `--interval 1` for a wider gap, or set environment variable `SCREENER_REQUEST_INTERVAL=0.5`. A larger interval is safer but makes a full-market scan slower. Do not set it to 0.
- **Update cadence**: BaoStock daily bars are T+1; the current trading day's data is usually available after about 17:30 China time. AKShare updates faster after market close. Running during market hours normally returns the previous trading day as the latest.
- **Cache**: K-lines are cached under `output/.cache/`. Freshness is decided by comparing the last cached date with the latest trading day; once a new trading day appears, only stale stocks are re-fetched. BaoStock uses the `bs_` prefix and AKShare the `ak_` prefix, so they never collide; offline mode merges both caches with the web cache. Cache files are excluded by `.gitignore`.
- **Data compliance**: market data belongs to its providers. This project ships no market data with the code. Users must obtain data themselves and comply with the terms of BaoStock, AKShare, Sina, Eastmoney, Tencent and other providers. Do not resell, distribute, leak or publicly disclose cached data or result files.

Compatibility note: BaoStock 0.9.4 can loop indefinitely on `rs.next()` under Python 3.13 with newer pandas. The code reads `rs.data` directly to avoid this issue.

## 3. Installation

Python 3.10 or newer is required (development and validation used Python 3.13).

```bash
git clone <repository-url> single-yang-unbroken-screener
cd single-yang-unbroken-screener
python -m pip install -r requirements.txt
```

`requirements.txt` declares `baostock==0.9.4`, `openpyxl==3.1.5` and `akshare>=1.14.0` (backup source); pandas, numpy and other dependencies are installed automatically by pip. The `vendor/` binary directory is **not committed**, avoiding compatibility issues across Python versions and operating systems. AKShare is optional: it is not needed if you only use the default BaoStock source, but it is required for `--source akshare`.

### Install as a WorkBuddy skill

Clone the repository into your WorkBuddy skills directory, then restart WorkBuddy:

```bash
# Windows
git clone <repository-url> "%USERPROFILE%\.workbuddy\skills\single-yang-unbroken-screener"

# macOS / Linux
git clone <repository-url> ~/.workbuddy/skills/single-yang-unbroken-screener
```

The skill display name is "胡诌单阳不破选股器" and its icon is `_icon.svg` in the directory. `_user_meta.json` contains no absolute paths, so no changes are needed on a new device.

You can also skip the skill installation and use the script directly from the command line.

## 4. Usage

From the repository root:

```bash
python scripts/screen.py
```

The program serially scans the filtered universe and writes results to `output/single_yang_<timestamp>.csv`, a matching `.json`, and an Excel-friendly `.xlsx`. A first full-market scan takes about **20–40 minutes** depending on the network; reruns on the same trading day use the cache and usually finish in seconds to tens of seconds.

> **Excel / WPS users: open the `.xlsx` file.** Its code column is stored as text, so leading zeros in codes such as `002187` are preserved. The CSV/JSON keep the raw code strings, but spreadsheet apps may strip leading zeros if you open the CSV and save it.

### Common options

```bash
python scripts/screen.py --stage both          # default: both breakout and watch modes
python scripts/screen.py --stage confirm       # breakout confirmation only
python scripts/screen.py --stage watch         # pre-breakout consolidation only
python scripts/screen.py --body-min 7          # spike body gain at least 7%
python scripts/screen.py --first-vol-ratio 2   # spike volume ratio at least 2x
python scripts/screen.py --first-vol-max 6     # extreme-volume cap down to 6x
python scripts/screen.py --consol-min 4        # at least 4 consolidation bars
python scripts/screen.py --consol-max 5        # preferred consolidation cap 5 bars
python scripts/screen.py --consol-hard 8       # hard consolidation cap 8 bars
python scripts/screen.py --consol-vol-ratio 0.5  # consolidate below half the spike volume
python scripts/screen.py --break-vol-ratio 1.0 # breakout volume at least the spike's
python scripts/screen.py --break-body-min 5    # confirmation body gain at least 5%
python scripts/screen.py --break-pct-max 3     # tighten breakout ceiling to 3% (default 5%)
python scripts/screen.py --confirm-offset 1    # allow a breakout within the last 1 day (hard cap)
python scripts/screen.py --loose-low           # relax strict low rule, only check closes
python scripts/screen.py --min-rise 20         # at least 20% run-up before the spike
python scripts/screen.py --require-consol-adhesion  # hard filter: consolidation-end adhesion + non-declining MA60 (score-only by default)
python scripts/screen.py --consol-adhesion-max 2   # tighten adhesion ceiling to 2% (default 3%)
python scripts/screen.py --min-score 70            # raise score floor to 70 (default 60, 0 disables)
python scripts/screen.py --max-mktcap 2000000  # market cap ceiling to CNY 20 billion
python scripts/screen.py --max-price 30        # price ceiling to CNY 30
python scripts/screen.py --no-cache            # ignore cache and force re-fetch
python scripts/screen.py --offline             # offline mode: use only existing local cache
python scripts/screen.py --limit 500           # scan only the first 500 stocks (debugging)
python scripts/screen.py --source akshare      # switch to the AKShare backup source (when BaoStock is unavailable)
python scripts/screen.py --source web          # switch to the web fallback (last resort, not recommended)
python scripts/screen.py --interval 1          # widen the request gap to 1 second (more conservative)
python scripts/screen.py --help                # show all options
```

### Offline mode

`--offline` makes no network requests. It merges BaoStock cache with older web-source cache, which is useful for reviewing accumulated data without connectivity. It does not check cache freshness; it simply uses whatever local data exists.

## 5. Output fields

The raw CSV/JSON headers are Chinese. The table below maps them to English.

| Raw column | Meaning |
|------------|---------|
| 代码 | Stock code |
| 名称 | Stock name |
| 最新价 / 最新涨幅% | Latest close price (CNY) and daily change (%) |
| 总市值(亿) | Market cap in units of CNY 100 million, from the Sina snapshot |
| 状态 | `命中` = Hit; `备选(弱N/横盘偏长)` = Watchlist (weak N or long consolidation); `潜伏(待过顶)` = watch-mode result |
| 形态分级 | `超强N` = Super N; `标准N` = Standard N; `弱N` = Weak N |
| 运行模式 | `过顶确认` = breakout confirmation; `潜伏待突破` = pre-breakout watch. Both categories are emitted by default and distinguished by this column |
| 首阳日 / 首阳实体涨幅% / 首阳涨幅% / 首阳量比 / 首阳涨停 | Spike date, body gain, daily change, volume ratio, limit-up flag |
| 横盘起日 / 横盘止日 / 横盘根数 / 横盘最低价 / 横盘缩量比 / 横盘阳线数 / 箱体上沿 | Consolidation window, length, lowest low, volume contraction, up-bar count, ceiling |
| 横盘粘合度% / 四线粘合度% / 粘合等级 | MA5/10/20 (and MA60) range divided by the lowest average at consolidation end, measuring readiness; affects score and thus the threshold by default, with no separate hard rule |
| 防守位(首阳低点) | Invalidation line; a close below invalidates the N-shape |
| 确认日 / 确认实体涨幅% / 确认量比 / 突破幅度% | Breakout confirmation details (empty in watch mode); breakout must be ≤ 5% |
| MA20向上 / 评分 | Trend confirmation and ordering score; results below the score floor are dropped; not an investment value |

Again: these fields only describe technical patterns and **do not constitute any operating recommendation**.

## 6. Project structure

```text
.
├── SKILL.md                 # WorkBuddy skill definition
├── README.md                # Chinese documentation
├── README_EN.md             # English documentation
├── LICENSE                  # MIT license and third-party notice
├── requirements.txt         # Python dependencies
├── _icon.svg                # Skill icon
├── _user_meta.json          # Skill display name (no absolute paths)
├── scripts/
│   ├── screen.py            # Main screening logic and CLI entry point
│   ├── baostock_source.py   # BaoStock data source + Sina market-cap enrichment
│   ├── akshare_source.py    # AKShare backup data source + market-cap enrichment
│   └── rate_limit.py        # Shared request throttle for all sources (anti-blacklist)
├── references/
│   └── strategy.md          # Strategy rationale and tuning notes
├── docs/                    # Documentation and pattern illustration assets
└── output/                  # Results and cache (cache not committed)
```

## 7. License and final notice

The project code is released under the [MIT License](LICENSE). Third-party dependencies (BaoStock, AKShare, pandas, numpy, openpyxl, etc.) carry their own licenses and are installed via pip.

> **Final reminder**: this project is a technical-pattern learning tool, not an investment advisory product. Any trading based on its output is entirely at the user's own risk. Do not distribute, resell, or leak market-data caches, result files, or third-party data.

---

*Once more: for learning and entertainment only. Not investment advice.*
