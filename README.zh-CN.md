# AgentCost Local

[English](README.md) · [在线体验](https://longint2.github.io/agentcost-local/) · [下载离线演示](https://github.com/longint2/agentcost-local/releases/latest/download/demo.html) · [下载完整工具](https://github.com/longint2/agentcost-local/releases/latest/download/agentcost-local.zip)

**写代码用掉的 Token，按 API 单价算值多少钱？** AgentCost 把本地日志整理成一页离线报告，列出用量、估值和主要消耗来源，也能和订阅月费对比。

支持中英文，只需 Python 3.9 或更高版本，无需账号或 API 密钥。读取 Codex 压缩历史需要本机有 `zstd` 命令。

<img src="docs/mobile-zh.png" alt="示例报告展示各类 Token 的估值、每日变化和各工具占比" width="390">

## 快速上手

可以用 `uvx` 一行命令直接运行，或用 `pipx` 全局安装：

~~~sh
uvx --from git+https://github.com/longint2/agentcost-local agentcost
# 或全局安装：
pipx install git+https://github.com/longint2/agentcost-local
~~~

也可以直接下载仓库、用 Python 标准库零依赖运行。打开 [demo.html](demo.html) 即可在线/离线体验（演示使用虚构用量和单价，不会扫描本机；点选某一天的柱形查看当天明细，再点一次或按 Esc 回到整期）。

macOS 上双击 **AgentCost.command**，即可在工具目录生成带时间戳的本地报告并打开。如果系统限制脚本运行，在终端进入项目目录执行以下命令。Windows 可用 `py -3` 代替 `python3`。

~~~sh
python3 -B agentcost.py
~~~

打开生成的 **agentcost.html**。命令行默认拒绝覆盖已有文件，生成新报告时用 `-o` 指定新文件名。

默认报告与实时监控使用相同的来源。

| 工具 | 日志目录 |
| --- | --- |
| Codex | `$CODEX_HOME` 或 `~/.codex` 下的 `sessions` 和 `archived_sessions` |
| Claude Code | `~/.claude/projects` 和 `$XDG_CONFIG_HOME/claude/projects`（一般为 `~/.config/claude/projects`），包含子代理日志。设置了 [`CLAUDE_CONFIG_DIR`](https://code.claude.com/docs/en/settings) 时，改用该目录下的 `projects`。 |
| Antigravity | `~/.gemini/antigravity/brain` |

**工具没有出现？** 运行 `python3 -B agentcost.py --check`。它会离线列出每个工具的文件数、日期范围、去重后记录数、Token 数量和跳过的记录数，不写报告，不输出文件路径或对话内容。可在右上角选择「全部」查看更早的记录。旧 HTML 是生成时的快照，新数据需重新生成报告。

指定来源后只扫描所选范围。使用 `--codex-history` 或 `--claude-history` 单独发现对应工具的历史记录。可以重复指定 `--claude` 合并多个配置的目录或文件。Codex 和 Claude Code 支持 JSONL、gzip（`.jsonl.gz`）和 Zstandard（`.jsonl.zst`，需要 `zstd` 命令）。损坏的压缩文件或缺少解压程序时会提示。扫描会跳过符号链接和目录联接，请直接指定实际目录。

~~~sh
python3 -B agentcost.py --check
python3 -B agentcost.py --claude-history -o claude-only.html
python3 -B agentcost.py --claude ~/.claude/projects --claude ~/work-profile/projects -o profiles.html
python3 agentcost.py --codex-history --antigravity ~/.gemini/antigravity/brain -o combined.html
python3 agentcost.py --codex ~/.codex/sessions --utc -o codex-utc.html
python3 agentcost.py --claude ~/.claude/projects --detailed --names -o claude.html
python3 agentcost.py --rates rates.json --json -o daily.json
python3 agentcost.py --share -o team.html
~~~

## 怎么读这份报告

默认统计最新一条日志所在的自然月，右上角标出当月首条和末条记录的日期。一个工具按模型列出占比，多个工具按工具列出占比。遇到缺价模型，趋势图和占比按 Token 展示，所有用量都计入总量。金额只包含各工具或模型有单价的部分。

点击右上角日期，选好**开始日期**和**结束日期**后点击**应用**。首尾两天都计入，选同一天即可查看单日总量。**近 7 天**和**近 30 天**以日志最后一天为截止日，最早到首条记录。**全部**统计文件内所有日期，**本账期**恢复默认范围。跨度较长时，趋势图会把相邻日期合并显示，总量仍按所选区间计算。新用量需要重新生成报告才能看到。

自定义区间可直接对比该时段的实付总额，返回本账期会恢复原来的月费设置。

点击**对比月费**可以用 API 估值除以月费，单个工具可输入套餐名离线查找每席公开月价，也可直接输入金额。多个工具请使用合计月费。金额以美元计，只在当前页面生效，刷新即重置。例如，演示中 12 月 1 日至 12 日的用量按虚构单价估算为 **17.28 美元**。假设合计月费为 20 美元，这段时间的估值相当于月费的 **0.86 倍**。月费为零时不计算倍数。

报告仅统计有记录的用量。工具无法区分混在同一份日志里的订阅用量、API 调用和其他账号。实际扣费和剩余额度请查看服务商账单。

### 复用套餐设置

运行 `python3 agentcost.py --detailed -o analysis.html`，在**套餐设置**中选择用量来源、套餐或自定义单价、续费日和席位数。保存 **subscription.json** 放到 Mac 启动脚本旁，或在命令行加上 `--subscription subscription.json`。下次生成默认报告时会按所选来源及其最近账期计算，年费按 12 个月分摊。预设价可跟随价表更新，手动修改的金额会保留。一次性支出、席位调整和人民币换算可在详细报告中设置。

### 更新单价

新安装默认使用内置离线价表。macOS 双击一次 **UpdatePrices.command** 即可开启自动更新。以下命令单独运行，不扫描日志。

~~~sh
python3 agentcost.py --updates on
python3 agentcost.py --updates now
python3 agentcost.py --updates off
~~~

依次为开启自动检查并立即更新、仅更新一次、停止检查。开启后每次启动普通报告或监控时检查超过 24 小时的价表。不会安装后台服务。只请求公开价格文件，不发送模型名、日志或配置。请求会向数据源暴露网络地址。缓存位于工具目录的 `.agentcost-cache`。更新失败时继续使用最近可用数据。报告是离线快照，更新后请生成新报告。演示和精简版始终不联网。

- [数据来源和授权](THIRD_PARTY.md)包含 models.dev 的模型价格、GeekInData AI 汇总的 ChatGPT、Claude、Gemini、Grok 套餐，以及 GitHub Copilot 和 Kiro 的定价页。预设仅供参考，企业议价、未公开年费和其他套餐需手填。源数据可能延迟。日期表示套餐数据源的检查日期或本地获取日期。
- 自动单价采用标准文本价。支持的模型按单条记录的输入总量匹配明确的阶梯，长上下文会显示为独立费率行。累计计数的增量未必对应单次调用。缓存单价未公布时按普通输入价估算。加速模式、缓存保留时长、工具费和历史调价均可能影响实际价格。手动 `--rates` 优先，单独覆盖基础型号时对该型号使用固定价。
- Codex、Antigravity 和 Claude Code 可直接读取原生日志。其他工具可按下面格式导入 UTF-8 JSONL，每行一条请求，时间需带时区。四类 Token 互不重叠，已缓存输入不能重复计入普通输入。相同工具中的相同 id 仅保留 Token 最多的记录。支持重复使用 `--usage`，显式指定来源后只扫描指定文件或目录。优先使用 `供应商/模型` 匹配价表。

~~~json
{"id":"sample-1","timestamp":"2026-12-14T08:00:00Z","model":"openai/gpt-6.3-astra","usage":{"input":20000,"read":80000,"write":0,"output":10000}}
~~~

~~~sh
python3 agentcost.py --usage Example usage.jsonl -o example.html
~~~

## 持续查看最近用量

先试试模拟用量。每次刷新推进一分钟虚拟时间，按 **Ctrl+C** 退出。首次刷新显示最近 5 分钟用了 26,500 个 Token，平均每分钟 5,300 个。

~~~sh
python3 -B agentcost.py --demo --watch --interval 2 --lang zh
~~~

去掉 `--demo` 就会读取本地日志。需要覆盖默认价表时，加上 `--rates rates.json`，费率在启动时读取。

~~~sh
python3 -B agentcost.py --watch --lang zh
python3 -B agentcost.py --watch --claude ~/.claude/projects --rates rates.json --lang zh
python3 -B agentcost.py --watch --once --json
~~~

- 默认汇总所选路径下的全部记录。要单看一个会话，可用 `--codex` 或 `--claude` 指向对应日志文件。时间以当前时钟为准，最近 5 分钟和 1 小时均可跨午夜，今天从本地零点起算。可加 `--utc` 改按 UTC 统计，监控演示使用 UTC。
- 速率为最近 5 分钟的 Token 总量除以 5，包含空闲时间。无记录时不显示速率。某时段缺少任一模型费率时，该时段隐藏美元合计。日志写入延迟、跳过的样本和来源未确定的用量均可能影响统计。
- 每轮扫描后默认等待 10 秒，可用 `--interval` 设为 1 至 3600 秒。进程在内存中缓存已解析的记录，完整重读发生变化的文件，再进行跨文件去重。读取期间有变化的文件会重试一次，仍不稳定则跳过，下一轮再读。
- `--once` 只输出一帧。搭配 `--json` 可每帧输出一行 JSON，包含时间、合计和数据完整性提示。监控输出省略路径、项目、模型、消息正文和会话 ID，仍能看出活动时间与用量。监控不写报告，不能与 `--share`、`--names` 或 `-o` 搭配。

### 可选的 macOS 菜单栏

安装 Python 和提供 Swift 的 Apple 命令行工具后，在工具目录运行 `bash AgentCostMenu.command --demo` 可预览。双击 **AgentCostMenu.command** 或用 Bash 运行同名脚本，可查看本机用量。启动时自动读取同目录下的 `rates.json`。菜单栏显示今日估算费用，费率不全时显示 Token 数。点击可查看近期用量、生成全部工具或单个工具的报告，也可退出。菜单生成的报告存放在 `Reports/`。只有与已保存套餐匹配的单工具报告才会套用该配置。使用时请保留启动脚本的终端窗口。脚本不会安装后台服务。

## 详细分析

需要按项目筛选、看预算或跨月对比时，可以生成独立的详细报告。下方示例使用含 11 月在内的 30 天模拟数据，首页示例只统计 12 月的 12 天。

~~~sh
python3 -B agentcost.py --demo --detailed -o analysis-demo.html
python3 -B agentcost.py --detailed -o analysis.html
~~~

### 对照预算看估算费用

点击“设置预算”，输入美元金额并应用。以合成演示为例，输入 `50.00`，按虚构费率估算的费用是 **45.50 美元**，预算使用率为 **91%**，剩余 **4.50 美元**。达到 80% 时页面会提醒，达到 100% 会标明已达上限，超出后会列出超出金额。

- 同一笔预算随日期、工具、项目、模型和费率重新计算。切换到某个项目，即可用相同的金额对照该项目的估算费用。先合计，再四舍五入到美分。
- 缺少费率时，只列出可以估算的部分。选区内有未定价模型、无匹配记录的日期或来源未确定的用量，或扫描时有样本或文件被跳过，面板都不会显示正数余额。无记录也可能是当天没有使用。若已计价小计达到提醒线，仍会提示。
- 点击“调整预算”可以修改或清除金额。重置筛选不会清除预算，刷新页面后预算自动清除。金额只保留在当前页面内存，不写入费率文件。精简分享版隐藏预算功能。

预算仅用于核对离线快照。报告不会联网查询真实账单、预测费用、发送通知或阻止继续消费。

### 哪些天的费用明显偏高？

图表中的橙色标记表示该柱对应的日期中存在费用突增。点击下方的日期，可以跳转到对应柱形。演示中，**12 月 2 日的估算费用为 4.30 美元**，比前 7 天的中位数 1.92 美元多了 2.38 美元。当天费用最高的项目是 `atlas`，费用最高的模型是 `demo-large`。两者独立排名，仅供排查，无法直接判定突增原因。

- 当天费用至少是前 7 个自然日费用中位数的两倍，并且至少多出 1 美元，才会标记。中位数为零时，门槛为 1 美元。每日先合计再四舍五入到美分。多天合并为一根柱形时，仍按单日判断。
- 按当前筛选条件和费率计算，可回看图表范围之前的记录。连续 8 天中，若有一天没有匹配记录、费率不全、合计超出范围或来源未确定，则跳过该次比较。演示共 30 天有记录，其中 23 天可检查。配置费率后显示此面板。
- 提醒仅在离线报告中显示。无法读取的文件、被跳过的样本和工作节奏变化都可能影响结果。

### 最近 7 天的用量为什么变了？

趋势图下方的对比面板以日志最后一天为截止日，往前数 7 个自然日，再与紧邻的前 7 天比较。按工具、项目或模型筛选时，两个时段保持固定。即使上方图表只显示最近 7 天，面板仍会对照前 7 天。日期沿用报告的本地或 UTC 设置。

点击“项目”“模型”或“工具”，查看按变化绝对值排序的前三项。演示中，最近 7 天少用了 4,074,532 个 Token（下降 44.8%），其中 `atlas` 减少了 1,814,261 个。Token 视图包含未定价模型。精简版只按工具比较。

在图表上切换到 **USD**，周报会改为对比估算费用，用量明细也会按费用排序并显示费用占比。演示中，估算费用从 **13.37 美元降至 6.93 美元**，下降 48.2%，其中 `atlas` 减少了 3.11 美元。如果某周存在未定价记录或合计超出范围，该周不显示美元总额，也不计算差值。每周合计与各来源小计分别四舍五入到美分再比较。

- 两段都有匹配记录才显示差值。无记录可能是当天未使用，也可能是日志缺失。只有 14 天都有匹配记录，且前 7 天合计大于零，才显示百分比。
- 只在某个时段出现的来源会单独标明，其记录量计入差值。只展示变化最大的三项，因此三项相加可能与总差值不同。
- 普通报告会分别提示两个时段中来源未确定、可能重复的用量。日志最后一天可能还没有结束。

### 怎么看费用

1. 按工具、项目和模型筛选，点击柱形查看明细。区间以最后一条日志的日期为准。默认使用本地日期，也可用 `--utc` 按 UTC 汇总。
2. 点击“调整费率”，填写普通输入、缓存读取、缓存写入和输出的每百万 Token 美元单价。免费项目明确填 0，未知费率整行留空。应用后可切换到 USD 视图。存在未定价模型时，只显示已知部分的小计。
3. 在费率窗口保存 rates.json，后续用 `--rates rates.json` 生成报告。也可将文件放在脚本旁，由 Mac 双击入口自动加载。网页上的修改只在刷新前有效。

展开 Token 构成下的“缓存费率影响”，可将缓存读取和写入改按各模型的普通输入单价试算。演示中的当前估算为 45.50 美元，按普通输入单价试算为 80.52 美元，相差 −35.02 美元。若写入加价高于读取折扣，费用也可能上升。仅在有缓存用量且费率完整时显示。试算保持 Token 数量不变，实际节省金额可能不同。

展开用量明细下的“用同一批 Token 试算模型费用”。工具保持当前筛选范围内四类 Token 数量不变，逐个套用已配置的模型费率。例如演示按原组合估算为 45.50 美元，若全部按 `demo-fast` 的虚构费率试算，结果为 **13.51 美元**。试算不会修改费率和预算。当前估算不完整时隐藏差额。实际换模型后，Token 数量、缓存行为、兼容性和生成质量均可能变化。

每个模型严格按日志名称匹配。各类 Token 乘对应单价后求和，再除以一百万。历史记录统一按当前输入的单价估算，未计入订阅、未公开的阶梯价格、不同缓存时长、工具费或折扣。实际费用请以服务商账单为准。

## 统计与分享

- Codex 优先读取单次用量，按会话与累计数去重。只有累计计数时，第一条作为基线，后续计算有效增量。缓存从普通输入中扣除，输出已含推理时不重复累计。
- Codex 分支日志以首条会话元数据识别当前会话。后面的元数据可能来自复制的历史。工具结合日志标明的分界、轮次 ID 或事件及上下文信息核对重复记录。假设分支前 A 用了 220 个 Token，之后 A 和 B 各新增 110 个，两边的累计值虽然都到 330，实际应计 A 330、B 110。
- 分支还可以继续产生分支。受 [blucca 的双会话案例](https://github.com/openai/codex/discussions/67419#discussioncomment-20337437)启发，我们增加了三层测试。A 先使用 220 个 Token，B 从 A 分出后两边各新增 110 个，C 再复制 B 并新增 110 个。总计应为 **550**。识别 C 复制的 B 请求时，会核对直接父会话、来源、计数周期、累计位置、轮次 ID 和四类用量。用量冲突时保留记录并提示来源未确定。
- 缺少父日志等情况可能导致部分记录无法可靠归属。这些记录仍计入总量，可能导致估算偏高。分享前可在项目筛选框选“来源未确定”查看。普通 JSON 报告中的 `stats.replayed` 表示重复记录中已确认的分支副本数，已包含在 `stats.duplicates` 内。`stats.ambiguous` 是来源未确定的记录数。零值字段可能省略，精简分享版不包含这些诊断信息。
- Antigravity 每个会话只读取 `.system_generated/logs/transcript.jsonl`，标准日志缺失时才读取 `transcript_full.jsonl`，跳过分片与数据库副本。普通输入和缓存读取分开统计，同一会话重复的步骤只保留用量最大的一条。失败但有用量的步骤仍计入。精确型号缺价时，对 `-medium`、`-tiered-high` 等强度后缀按基础型号单价估算。未写入此日志的后台请求无法统计。
- Claude Code 按助手消息 ID 合并流式记录，取 Token 总数最大的片段。只有缺少缓存写入合计时才累加 5 分钟和 1 小时的分项。缺少 ID 时用事件 UUID 或文件和行号。详细报告中的输入缓存读取占比以全部输入为分母，环形图以含输出的所有 Token 为分母。
- “用量记录”是去重后的有效记录数。日志缺失、格式变更或会话分支复制都可能影响统计。
- 默认 HTML 包含所选来源全部日期的每日工具或模型汇总、分类用量、估值、已加载的月费和公开月价建议。详细报告和 JSON 含全部日期、项目路径摘要、模型、用量、扫描统计、匹配单价和加载的设置。路径摘要可能被猜出，`--names` 会在详细报告和 JSON 中额外显示末级目录名。报告不含消息正文和会话 ID。
- 选日期只改变页面显示，文件仍含其他日期的数据。分享前请用 `--share` 重新生成。默认分享页仅按日期和工具显示最近日志所在自然月的 Token 总量。详细分享版和分享 JSON 仍包含全部日期和记录数。分享版均移除项目、模型、单价、套餐设置和扫描统计，仍会暴露工具名称、活动日期与规模。请勿在 GitHub 上传原始日志或个人报告。

## 开发与反馈

~~~sh
python3 -B -m unittest -v
node --test test_weekly.js test_budget.js test_spikes.js test_pricing.js test_subscription.js test_ranges.js
python3 -B agentcost.py --demo -o rebuilt.html
~~~

仅运行 JavaScript 测试时需要 Node.js。可通过[计数问题反馈表](https://github.com/longint2/agentcost-local/issues/new?template=usage.yml)提交虚构的最小日志、预期的四类 Token 计数和测试。模板修改后请重新生成合成演示，CI 会检查内容一致性。

[30 秒看监控演示](https://longint2.github.io/agentcost-local/watch/) · [Codex 分支日志的计数示例](https://longint2.github.io/agentcost-local/forks/)

[MIT 许可证](LICENSE)
