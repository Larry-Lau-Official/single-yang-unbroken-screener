---
name: single-yang-unbroken-screener
version: 1.0.0
display_name: 胡诌单阳不破选股器
display_name_en: HuZhou Single-Yang-Unbroken Screener
description: 基于「单阳不破」N 字接力形态筛选 A 股个股——先出一根放量攻击性大阳线（左竖立桩），随后 3–8 根 K 线缩量横盘/浅回踩且全程不破该大阳线最低价（中间横笔），待放量阳线收盘突破横盘箱体上沿及首阳高点时形成 N 字右竖（放量过顶）。默认同时输出「放量过顶确认」与「缩量横盘潜伏」两类结果，结果中以「运行模式」字段区分；可用 --stage confirm/watch 单独筛选。硬性要求：突破幅度 ≤ 5%、突破首阳不超过 1 个交易日、最近 1 个交易日收盘站上 MA20。自动排除科创板、北交所、ST 股；总市值 < 300 亿、股价 < 50 元；综合评分 ≥ 60。当用户要求选股、筛选股票、找单阳不破形态或 N 字接力个股时使用本技能。仅供学习研究与娱乐，不构成投资建议。
description_zh: 基于「单阳不破」N 字接力形态筛选 A 股个股——先出一根放量攻击性大阳线（左竖立桩），随后 3–8 根 K 线缩量横盘/浅回踩且全程不破该大阳线最低价（中间横笔），待放量阳线收盘突破横盘箱体上沿及首阳高点时形成 N 字右竖（放量过顶）。默认同时输出「放量过顶确认」与「缩量横盘潜伏」两类结果，结果中以「运行模式」字段区分；可用 --stage confirm/watch 单独筛选。硬性要求：突破幅度 ≤ 5%、突破首阳不超过 1 个交易日、最近 1 个交易日收盘站上 MA20。自动排除科创板、北交所、ST 股；总市值 < 300 亿、股价 < 50 元；综合评分 ≥ 60。当用户要求选股、筛选股票、找单阳不破形态或 N 字接力个股时使用本技能。仅供学习研究与娱乐，不构成投资建议。
description_en: Screen A-shares for the "Single Yang Unbroken" N-shaped continuation pattern, which comprises a heavy-volume bullish spike (the left pillar), followed by 3 to 8 sessions of contracted-volume sideways action whose intraday lows never break the spike's low (the middle bar), and finally a volume-backed bullish close above both the consolidation ceiling and the spike high (the right pillar). By default both modes run and are merged in the output with a run-mode column; use --stage confirm or --stage watch for a single mode. Hard filters: breakout <= 5% above the spike high, breakout within 1 trading day, latest close above MA20. Excludes STAR Market, Beijing Stock Exchange, and ST stocks. Market cap below CNY 30 billion, price below CNY 50, and composite score at least 60. Use when the user asks for single-yang-unbroken or N-shape stock screening. For learning, research, and entertainment only, not investment advice.
agent_created: true
---

# 胡诌单阳不破选股

## 用途

从全 A 股中筛出符合「单阳立桩 → 缩量不破 → 放量过顶」三段结构的 N 字接力个股。默认模式 `--stage both` **同时输出两类结果**：**已放量过顶、N 字右竖确认成立**的强势中继（`过顶确认`），以及**仍在缩量横盘、等待放量过顶**的潜伏票（`潜伏待突破`），结果中以「运行模式」字段注明。可用 `--stage confirm` 或 `--stage watch` 只筛其中一类。输出 CSV、JSON 与 Excel 友好版 XLSX，按评分排序，附强弱分级与首阳低点防守位。

这与「大阳线后已经连续拉升、远离起涨点」的票不同——本策略关注的是横盘不破、刚完成或即将完成二波过顶的状态。

> **免责声明**：本技能仅供学习、研究与娱乐，输出的是技术形态筛选结果，**不构成任何投资建议或买卖依据**。行情数据来自第三方，不保证准确完整；使用者须自行遵守数据提供方条款，禁止分发或泄露缓存数据与结果文件，风险自负。

## 触发条件

用户提出以下任一诉求时立即使用：

- 用「单阳不破」「N 字接力」「一阳穿多线后横盘」选股、筛股
- 找「放量长阳后缩量横盘不破、等待放量过顶」的个股
- 找「刚放量突破首阳高点」的强势中继票

## 筛选条件（默认值）

| 条件 | 默认值 | 说明 |
|------|--------|------|
| 首阳（左竖） | 实体涨幅 ≥ 5% 或涨停 | 攻击性大阳线，允许上下影；强势可取 `--body-min 7` |
| 首阳量能 | ≥ 前 5 日均量 × 1.5 | 爆量 > 8 倍降权（分歧过大），不硬排除 |
| 横盘根数 | 3 ~ 7 根，8 ~ 9 根备选，> 9 根作废 | 极限不超 9 根，时间衰竭剔除 |
| 横盘不破 | 最低价与收盘价均 ≥ 首阳最低价；每根收盘价 ≤ 首阳收盘价且盘中最高价 ≤ 首阳最高价 | 严格派口径；`--loose-low` 仅放宽最低价，不放宽首阳收盘/最高价上限 |
| 横盘缩量 | 横盘均量 ≤ 首阳量 × 0.7 | 逐日缩量、阳多阴少为佳 |
| 横盘均线粘合 | 横盘末日 MA5/10/20 极差 ≤ 3%（默认仅加分） | 测量点为确认笔前一根或 watch 模式最新交易日；`--require-consol-adhesion` 开启后变为硬过滤，并要求 MA60 不下行 |
| 综合评分 | ≥ 60 | 低于该值不作为最终结果；`--min-score` 可调，设为 0 可关闭门槛 |
| 确认笔（右竖） | 放量阳线，收盘 > 首阳高点且 > 横盘箱体上沿 | 盘中假破不算，只看收盘价 |
| 确认笔量能 | ≥ 首阳量 × 0.8 | 过前高不能缩量 |
| 确认笔实体 | ≥ 3% 或涨停 | 中阳/涨停确认 |
| 确认笔位置 | 默认=最新交易日，最多前 1 日 | `--confirm-offset` 硬上限 1；超过 1 个交易日的突破一律剔除，并要求回踩不破首阳高点 |
| 突破幅度 | ≤ 5% | 确认笔收盘高于首阳高点的幅度；超过即剔除（追高过热），`--break-pct-max` 可调整 |
| 最新交易日 MA20 | 收盘 > MA20 | 最近 1 根收盘必须站上 20 日均线；两种模式均适用，硬条件不可关闭 |
| 总市值 | < 300 亿 | 前置过滤，可用 `--max-mktcap` 调整（单位：万元） |
| 当前股价 | < 50 元 | 前置过滤，可用 `--max-price` 调整 |
| 排除 | 科创板(688/689)、北交所、ST/*ST/退市 | 板块与风险过滤 |
| 分析窗口 | 最近 150 个交易日，最少 120 根 K 线 | 保证形态识别有足够历史 |

市值与股价在拉 K 线前先行过滤（新浪列表一次拉取全市场，缓存按最新交易日判断），可显著缩小扫描范围并提速。

**强弱分级**（按横盘最低价相对首阳的位置）：超强 N = 不破首阳收盘价（新硬过滤下极罕见）；标准 N = 不破首阳实体 1/2；弱 N = 仅不破首阳最低价（备选、扣分）。

评分排序依据：分级、首阳实体涨幅与涨停、首阳量能适中、横盘缩量充分、阳多阴少、横盘末日均线粘合度、首阳站上 MA20/MA60 并一阳穿多线、MA20 向上、放量过顶量能落在健康区间。评分用于排序，并作为最终门槛：低于 `--min-score`（默认 60）的结果不输出；其余过滤条件仍是硬性的。

## 执行方式

在 skill 根目录（本文件所在目录）执行。首次运行或换到新环境时先用 requirements.txt 安装依赖，无需随包携带平台相关的二进制依赖：

```bash
python -m pip install -r requirements.txt
python scripts/screen.py
```

默认使用 **BaoStock（证券宝）** 数据源，稳定且免费。输出到 `output/single_yang_<时间戳>.csv`、`.json` 和 `.xlsx`；Excel/WPS 用户请打开 `.xlsx`，其代码列保留 `002187` 这类前导 0。首次运行会拉取并缓存全市场 K 线；此后缓存**按最新交易日判断新鲜度**：只要缓存里的数据日期落后于最新交易日，就自动重新拉取。后台串行执行、资源占用低，可随时中断后重跑续传。

常用参数：

```bash
python scripts/screen.py --stage both         # 默认：过顶确认 + 潜伏待突破 一起输出
python scripts/screen.py --stage confirm      # 仅筛放量过顶确认
python scripts/screen.py --stage watch        # 仅筛缩量横盘潜伏
python scripts/screen.py --body-min 7         # 首阳实体涨幅至少 7%（更强势）
python scripts/screen.py --first-vol-ratio 2  # 首阳量比提高到 2 倍
python scripts/screen.py --consol-vol-ratio 0.5 # 横盘需缩至首阳量一半以下
python scripts/screen.py --break-vol-ratio 1.0 # 过顶量至少与首阳持平
python scripts/screen.py --break-pct-max 3     # 突破幅度上限收紧到 3%（默认 5%）
python scripts/screen.py --confirm-offset 1    # 允许最近 1 日内过顶（硬上限 1），检查回踩不破前高
python scripts/screen.py --loose-low          # 放宽盘中不破，只看收盘不破首阳低点
python scripts/screen.py --min-rise 20        # 首阳前 20 日低点到首阳收盘涨幅至少 20%
python scripts/screen.py --require-consol-adhesion # 硬过滤：横盘末日三线粘合且 MA60 不下行（默认仅加分）
python scripts/screen.py --consol-adhesion-max 2  # 粘合度硬阈值收紧到 2%（默认 3%）
python scripts/screen.py --min-score 70         # 评分门槛提高到 70（默认 60，0 关闭）
python scripts/screen.py --max-mktcap 2000000 # 市值上限改为 200 亿（万元）
python scripts/screen.py --max-price 30       # 股价上限改为 30 元
python scripts/screen.py --no-cache           # 强制刷新 K 线缓存
python scripts/screen.py --offline            # 离线模式：只用本地已缓存数据筛选
python scripts/screen.py --limit 500          # 只扫前 500 只（调试用）
python scripts/screen.py --source akshare     # 改用 AKShare 备用源（BaoStock 不可用时）
python scripts/screen.py --source web         # 改用网页接口（最后手段，易被风控）
python scripts/screen.py --interval 1         # 请求间隔调为 1 秒（更保守，防风控）
```

完整参数说明见 `scripts/screen.py` 的 `--help`。

## 数据源与容错

**主源：BaoStock（证券宝）** —— 免费、免注册、服务端协议（非网页爬虫），不受财经网站 WAF 风控影响。公开发布版用 `requirements.txt` 声明依赖（`baostock==0.9.4`、`openpyxl==3.1.5`）；本地若存在 `vendor/` 目录，脚本会优先使用它，可离线运行。

- 股票列表：`bs.query_all_stock`，一次性返回全部沪深 A 股，自带 ST 标记；自动排除科创板、北交所、指数与基金
- K 线：`bs.query_history_k_data_plus`，前复权日线（adjustflag=2），含涨跌幅字段
- 更新节奏：BaoStock 数据 T+1，交易日 17:30 后入库当天日线；盘前/盘中运行时最新为上一交易日
- 已规避 BaoStock 0.9.4 在 Python 3.13 + 新 pandas 下 `rs.next()` 死循环的兼容问题（K 线直接读 `rs.data`）
- **性能保护**：串行抓取（单连接协议）、每 300 只重连、每 1000 只落盘一次、按交易日判断缓存。全市场约 4600 只，单只约 0.3 秒，首次约 20-25 分钟，后续同交易日走缓存仅需数秒

**缓存新鲜度规则**（K 线）：不存在固定小时数计时，每次联网运行先用 BaoStock 确认最新交易日，再逐只比对缓存——

| 情况 | 行为 |
|------|------|
| 缓存数据末日 = 最新交易日 | 直接用缓存，不重新下载 |
| 缓存数据末日 < 最新交易日 | 自动重新拉取该股 K 线 |
| 停牌股数据末日落后，但缓存是在最新交易日**之后**抓的 | 视为已检查过，跳过，避免每次重复请求 |

市值/股价缓存（新浪快照）同样按交易日判断；`--no-cache` 可强制忽略所有缓存重拉，`--offline` 则完全不用网络、只看本地已有数据（不考虑新鲜度）。

**备用源：AKShare**（`--source akshare`）—— 开源免费、免注册，接口与 BaoStock 源完全一致（同一套扫描流程与前置过滤）。列表/市值取东侧 spot 快照，K 线为前复权日线。当 BaoStock 登录失败或服务端不可用时优先切换。需安装 `akshare>=1.14.0`（见 requirements.txt）。缓存用 `ak_` 前缀，与 BaoStock 互不干扰。

**备源：网页接口**（`--source web`）—— 新浪/东财列表 + 东财/腾讯 K 线，仅在 BaoStock、AKShare 都不可用时用。这些接口对高频请求有风控（腾讯 WAF 501、东财断连），内置限速与指数退避，但仍可能失败。

**请求休息间隔（防拉黑）** —— 三类数据源（BaoStock / AKShare / 网页）的每次真实请求都统一经 `rate_limit.throttle()`，相邻请求强制间隔 `--interval` 秒（默认 0.3 秒），失败另走指数退避。可用 `--interval 1` 调大间隔，或设环境变量 `SCREENER_REQUEST_INTERVAL=0.5`。间隔越大越安全但扫描越慢；不要设为 0。

**离线模式**（`--offline`）—— 不发任何网络请求，自动合并 BaoStock 缓存（`bs_<代码>.json`）、AKShare 缓存（`ak_<代码>.json`）与早期网页缓存（`<代码>.json`），适合随时基于已累积数据出结果。全市场扫描每 1000 只落盘一次，中断后重跑会从缓存续传。

## 结果解读

- **状态=命中**：所有硬条件满足且为超强/标准 N、横盘在 3–7 根内，是主要关注对象；`备选(弱N/横盘偏长)` 为弱 N 或横盘 8–9 根的边缘情况；`潜伏(待过顶)` 为 watch 模式下仍在缩量横盘的票
- **形态分级**：`超强N`（横盘不破首阳收盘价，新硬过滤下极罕见）、`标准N`（不破首阳实体 1/2）、`弱N`（仅不破首阳最低价）
- **首阳日 / 首阳实体涨幅% / 首阳量比 / 首阳涨停**：左竖立桩的量价特征
- **横盘起日 / 横盘止日 / 横盘根数 / 横盘缩量比 / 横盘阳线数**：中间横笔的缩量与重心表现
- **防守位(首阳低点)**：形态失效线，收盘跌破即 N 字作废
- **横盘粘合度% / 四线粘合度% / 粘合等级**：横盘末日 MA5/10/20（及 MA60）极差相对最小线的比值，衡量蓄势充分度；默认通过评分加分（≤2% +8 / ≤3% +5 / ≤5% +2）影响排序与评分门槛，不单独设硬条件
- **确认日 / 确认实体涨幅% / 确认量比 / 突破幅度%**：右竖放量过顶的确认信息（潜伏模式为空）；突破幅度须 ≤ 5%，超出即不入选
- **MA20向上** / **评分**：趋势配合与排序分数；低于门槛的结果已不输出，分数不代表投资价值

详细策略原理与调参建议见 `references/strategy.md`。
