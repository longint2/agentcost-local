# AgentCost Local

[English](README.md) · [下载离线演示](https://github.com/longint2/agentcost-local/releases/latest/download/demo.html) · [下载完整工具](https://github.com/longint2/agentcost-local/releases/latest/download/agentcost-local.zip)

想知道这周哪个项目用的 Token 最多，换一套费率又要多少钱？AgentCost Local 把 Codex 和 Claude Code 的本地用量整理成一个独立 HTML 文件，支持离线分析、调整单价和生成精简分享版。

只需 Python 3.9 或更高版本，无需安装依赖、登录或填写 API 密钥。

## 快速上手

下载工具并解压。直接打开 **demo.html** 即可体验，演示用量与价格均为虚构。打开演示不会扫描本机日志。

macOS 上双击 **AgentCost.command**，即可在工具目录生成带时间戳的本地报告并打开。如果系统限制脚本运行，在终端进入项目目录执行以下命令。Windows 可用 `py -3` 代替 `python3`。

~~~sh
python3 -B agentcost.py
~~~

打开生成的 **agentcost.html**。命令行默认拒绝覆盖已有文件，生成新报告时用 `-o` 指定新文件名。

默认扫描 `~/.codex/sessions` 和 `~/.claude/projects` 下的 JSONL。若配置了 `CODEX_HOME`，则使用其下的 sessions。可用以下选项限定一个或两个输入源，路径可指向单个文件或文件夹。

~~~sh
python3 agentcost.py --codex ~/.codex/sessions --utc -o codex-utc.html
python3 agentcost.py --claude ~/.claude/projects --names -o claude.html
python3 agentcost.py --rates rates.json --json -o daily.json
python3 agentcost.py --share -o team.html
~~~

## 最近 7 天的用量为什么变了？

趋势图下方的对比面板以日志最后一天为截止日，往前数 7 个自然日，再与紧邻的前 7 天比较。按工具、项目或模型筛选时，两个时段保持固定。即使上方图表只显示最近 7 天，面板仍会对照前 7 天。日期沿用报告的本地或 UTC 设置。

点击“项目”“模型”或“工具”，查看按变化绝对值排序的前三项。演示中，最近 7 天少用了 4,074,532 个 Token（下降 44.8%），其中 `atlas` 减少了 1,814,261 个。对比始终按 Token 统计，包含未定价模型，不随上方图表的美元开关改变。精简版只按工具比较。

- 两段都有匹配记录才显示差值。无记录可能是当天未使用，也可能是日志缺失。只有 14 天都有匹配记录，且前 7 天合计大于零，才显示百分比。
- 只在某个时段出现的来源会单独标明，其记录量计入差值。只展示变化最大的三项，因此三项相加可能与总差值不同。
- 普通报告会分别提示两个时段中来源未确定、可能重复的用量。日志最后一天可能还没有结束。

## 怎么看费用

1. 按工具、项目和模型筛选，点击柱形查看明细。区间以最后一条日志的日期为准。默认使用本地日期，也可用 `--utc` 按 UTC 汇总。
2. 点击“调整费率”，填写普通输入、缓存读取、缓存写入和输出的每百万 Token 美元单价。免费项目明确填 0，未知费率整行留空。应用后可切换到 USD 视图。存在未定价模型时，只显示已知部分的小计。
3. 在费率窗口保存 rates.json，后续用 `--rates rates.json` 生成报告。也可将文件放在脚本旁，由 Mac 双击入口自动加载。网页上的修改只在刷新前有效。

每个模型严格按日志名称匹配。各类 Token 乘对应单价后求和，再除以一百万。历史记录统一按当前输入的单价估算，未计入订阅、阶梯价格、不同缓存时长、工具费或折扣。实际费用请以服务商账单为准。

## 统计与分享

- Codex 优先读取单次用量，按会话与累计数去重。只有累计计数时，第一条作为基线，后续计算有效增量。缓存从普通输入中扣除，输出已含推理时不重复累计。
- Codex 分支日志以首条会话元数据识别当前会话。后面的元数据可能来自复制的历史。工具结合日志标明的分界、轮次 ID 或事件及上下文信息核对重复记录。假设分支前 A 用了 220 个 Token，之后 A 和 B 各新增 110 个，两边的累计值虽然都到 330，实际应计 A 330、B 110。
- 缺少父日志等情况可能导致部分记录无法可靠归属。这些记录仍计入总量，可能导致估算偏高。分享前可在项目筛选框选“来源未确定”查看。普通 JSON 报告中的 `stats.replayed` 表示重复记录中已确认的分支副本数，已包含在 `stats.duplicates` 内。`stats.ambiguous` 是来源未确定的记录数。零值字段可能省略，精简分享版不包含这些诊断信息。
- Claude Code 按助手消息 ID 合并流式记录，取 Token 总数最大的片段。缺少 ID 时用事件 UUID 或文件和行号。输入缓存读取占比以全部输入为分母，环形图以含输出的所有 Token 为分母。
- “用量记录”是去重后的有效记录数。日志缺失、格式变更或会话分支复制都可能影响统计。
- 普通报告包含日期、工具、项目路径摘要、模型、用量、扫描统计和匹配的单价。路径摘要可能被猜出。`--names` 会额外显示末级目录名。数据在本机解析，报告不包含消息正文和会话 ID。
- 筛选只改变显示。分享前请用 `--share` 重新生成报告。精简版按日期和工具汇总，移除项目、模型、单价和扫描统计，仍会暴露活动日期、记录数与规模。请勿在 GitHub 上传原始日志或个人报告。

## 开发与反馈

~~~sh
python3 -B -m unittest -v
node --test test_weekly.js
python3 -B agentcost.py --demo -o rebuilt.html
~~~

仅运行 JavaScript 测试时需要 Node.js。欢迎提供虚构的最小日志、预期的四类 Token 计数和测试。模板修改后请重新生成合成演示，CI 会检查内容一致性。

[MIT 许可证](LICENSE)
