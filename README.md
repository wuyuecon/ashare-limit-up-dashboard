# 每日涨停板分析

用本机网页复盘 A 股主板的涨停、炸板、连板梯队与题材联动。交易日可以按需打开实时看板，也可以在 10:30 留一份盘中快照，15:00 保存一份可离线打开的收盘看板。

项目能独立运行。仓库只提供源码、测试和休市日历，行情从公开接口获取。首次使用需要联网。

## 快速启动

建议使用 Python 3.11 或更高版本和近期的 Chrome 或 Edge。先下载并解压仓库，在项目根目录打开终端。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 workspace\scripts\launch.py
```

后续双击 `启动涨停板看板.cmd` 即可。启动器优先使用项目内的 `.venv`，随后尝试系统的 `python` 和 `py -3`。若系统只提供 `py`，首行可改用 `py -3 -m venv .venv`。

**macOS / Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -X utf8 workspace/scripts/launch.py
```

启动后访问 [本机看板](http://127.0.0.1:8766/)。根目录的 `index.html` 是入口提示页。服务只监听本机回环地址，默认端口为 8766。若要在终端直接查看运行状态，用当前环境的 Python 运行 `workspace/scripts/server.py`，按 Ctrl+C 结束。两种启动方式选一种即可。

## 看板内容

| 区域 | 观察内容 |
| --- | --- |
| 大盘环境 | 近 30 个交易日沪深 A 股涨跌家数、五个指数的分时曲线、沪深成交额 |
| 连板梯队与行业 | 最高连板数、各梯队名单、行业封板和炸板家数、行业涨幅 |
| 题材主线 | 题材涨幅、上涨占比、封板率和高度，可联动个股名单 |
| 涨停全名单 | 首封和最后封板时间、炸板次数、换手率、封单及流通市值 |
| 首板专题 | 昨日首板反馈、今日首板准备池和开盘条件筛选，可导出筛选结果 |

页面可见时约每 60 秒检查行情，采集中每 3 秒查询完成状态。标签页隐藏后暂停定时检查，重新可见时检查一次。浏览器中的关注和筛选设置仅保存在本地。首板模板的初始阈值只是示例，未经策略回测。

**开盘留档和 10:30 快照有不同用途。** 如果要看 09:25–09:35 的开盘环境，请在该窗口保持页面可见。服务只留存实际取得的数据，10:30 和收盘快照都无法补回当时未采集的行业、题材和宽度。

## 每日两次自动采集

命令行可独立执行，无须预先打开网页。有本机服务时脚本复用服务，没有服务时直接采集一次。下载项目不会自动创建系统任务。下列命令示例使用 Windows 项目虚拟环境。

```powershell
.\.venv\Scripts\python.exe -X utf8 workspace\scripts\scheduled_capture.py --phase morning
.\.venv\Scripts\python.exe -X utf8 workspace\scripts\scheduled_capture.py --phase close
```

| 阶段 | 北京时间及允许补触发的时段 | 输出 |
| --- | --- | --- |
| `morning` | 10:30，允许 10:30 至 11:29 启动 | `盘中数据/YYYY-MM-DD/10点30快照.json` |
| `close` | 15:00，允许 15:00 后在当天启动 | `收盘数据/YYYY-MM-DD/收盘看板.html` |

**Windows 任务计划程序**中创建两个任务，分别在周一至周五 10:30 和 15:00 启动。若电脑使用其他时区，请换算为对应的系统本地时间。每个任务的操作选择“启动程序”。

| 字段 | 设置 |
| --- | --- |
| 程序或脚本 | 浏览选择项目内 `.venv\Scripts\python.exe` |
| 添加参数 | `-X utf8 workspace\scripts\scheduled_capture.py --phase morning` 或 `-X utf8 workspace\scripts\scheduled_capture.py --phase close` |
| 起始于 | 项目根目录的完整路径 |

电脑须开机、可联网，任务账户须有项目写入权限。脚本按北京时间和交易所休市日历检查时段。迟到触发时保留实际采集时间。已有归档会直接回读校验，重复运行不会覆盖、补写或重新抓取该时段。收盘 HTML 内嵌数据、脚本及样式，保留筛选功能，打开后不自动联网刷新。

命令最后一行输出 JSON，含 `status`、`date`、`path` 和 `details`。保存后立即核验交易日、数据时点、关键区块，以及收盘 HTML 依赖与涨停家数。程序退出码为 0 时仍需看 `status`。

| 状态 | 含义 |
| --- | --- |
| `complete` | 本次校验通过 |
| `partial` | 已保存，部分行情延迟、缺测或历史窗口未满，具体原因见 `details` |
| `skipped` | 休市或未处于指定时段 |
| `error` | 执行失败，退出码非零。检查交易日、连接、目录权限及完整报错 |

## 数据来源和限制

- [东方财富涨停专题](https://quote.eastmoney.com/ztb/detail#type=ztgc)提供涨停、跌停和触板未封股池。主板筛选代码前缀为 600、601、603、605、000、001、002、003，剔除 ST、退市及 N/C 等新股标记。股池仅有抓取时间，无法据此确定秒级行情时点。
- 昨日首板池用上一交易日历史涨停池与当天“昨日涨停池”交叉核验。历史响应缺行或代码重复时，按首封时间逆序重取一次，仍要求总量、唯一性、代码和连板数通过核对。核验失败时不计算晋级率，今日独立涨停梯队仍可用。
- 暂封二板比例用确认封二板的昨日首板股数除以昨日首板全集。炸板率用当前触板未封家数除以涨停池和炸板池的去重总数。盘中封板状态可能随时变化。
- [东方财富行业目录](https://data.eastmoney.com/bkzj/hy.html)、[概念目录](https://data.eastmoney.com/bkzj/gn.html)和公开 F10 数据提供行业、概念及个股题材归属。题材可重叠，家数不可跨题材相加。题材归属也不能单独证明上涨原因。行业名截断时仅采用唯一前缀匹配。
- [腾讯行情](https://gu.qq.com/)提供指数、分时和个股报价，[乐咕乐股](https://legulegu.com/stockdata/market-activity)提供沪深 A 股市场宽度。宽度和指数覆盖范围大于主板非 ST 股池。首装没有完整的 30 日历史，按实际记录逐步积累。
- 仓库附[上交所 2026 年休市安排](https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml)及[2027 年休市安排](https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml)对应的日历。以后年度尝试从[休市安排](https://www.sse.com.cn/disclosure/dealinstruc/closed/)更新，无法核验时暂停相应统计。遇到源站改版，可依据交易所公告按现有格式新增 `workspace/data/exchange_holidays_年份.json`，单日休市的起止日期相同。
- 公开接口可能限流、中断或变更。盘中超过 180 秒的动态行情按过期处理。空白、缺测和旧报价要结合原时间看，缺失值不填零。看板不接入证券账户，不自动交易，展示内容仅供研究参考。

## 可选联动与本地文件

本项目无需其他仓库。若同级已有可信的 `日内行业看板` 项目，可通过右上角入口启动其本机服务（8765），并只读复用同口径宽度和年历。没有安装时可忽略该入口。

| 路径 | 用途 |
| --- | --- |
| `workspace/scripts/` | 行情采集、开盘记录、归档、服务入口与测试 |
| `workspace/web/` | HTML、CSS 与浏览器脚本 |
| `workspace/cache/` | 运行时自动建立，保存快照、已核验股池、指数分时、题材归属及服务日志 |
| `workspace/data/` | 公开休市日历和运行时生成的本机市场宽度历史 |
| `盘中数据/`、`收盘数据/` | 定时采集生成的本机归档 |

不要公开上传缓存、日志、交易记录或自动生成的行情快照。分发前请核实各数据提供方的使用和再分发要求。服务无法启动时先检查 Python 环境、8766 端口和 `workspace/cache/service.log`。

## 测试

在项目根目录使用安装过依赖的 Python 运行。第二条命令另需 Node.js，仅用于筛选规则测试。

```sh
python -B -X utf8 -m unittest discover -s workspace/scripts -p "test_*.py"
node workspace/scripts/test_opening_rules.cjs
```
