# AgentCost Local

[简体中文](README.zh-CN.md) · [Try in your browser](https://longint2.github.io/agentcost-local/) · [Download the demo](https://github.com/longint2/agentcost-local/releases/latest/download/demo.html) · [Download the toolkit](https://github.com/longint2/agentcost-local/releases/latest/download/agentcost-local.zip)

**Which project used the most tokens this week? What would that usage cost at your rates?** Watch local Codex and Claude Code usage in a terminal or the macOS menu bar, then explore it in one offline HTML report. Spot daily cost spikes, compare weekly spending, try other model rates and check a budget before sharing a reduced report.

Python 3.9+ · Standard library for CLI and reports · No account or API keys · English and Chinese

![Offline dashboard with a daily cost spike, a weekly cost comparison and a $50 budget at fictional rates](docs/preview.png)

## Start with sample data

[Watch the 30-second walkthrough](https://longint2.github.io/agentcost-local/watch/) with English subtitles, or [step through the nested-fork example](https://longint2.github.io/agentcost-local/forks/) in Chinese. Toggle the three counting methods to see how 10 log entries represent five requests.

Open [demo.html](demo.html) after downloading the repository. The sample contains synthetic events and fictional prices. It never scans your machine.

## Watch usage as logs change

Try a simulated stream first. Each refresh advances the sample clock one minute. Stop with **Ctrl+C**.

~~~sh
python3 -B agentcost.py --demo --watch --interval 2
~~~

The first frame shows 26,500 tokens in five minutes, an average of 5,300 tokens/minute. For your own logs, omit `--demo`. Add `--rates rates.json` for USD estimates. Rates load at startup.

~~~sh
python3 -B agentcost.py --watch
python3 -B agentcost.py --watch --claude ~/.claude/projects --rates rates.json
python3 -B agentcost.py --watch --once --json
~~~

- The monitor covers all selected files. To narrow the view, pass one file or directory with `--codex` or `--claude`. It uses the current clock. The last five and sixty minutes can cross midnight. Today starts at local midnight unless you specify `--utc`. The demo uses UTC.
- The pace divides recorded tokens by the full five minutes, including idle time. No matching events means no pace. A missing rate hides the dollar amount for that window. Log delays, skipped records and uncertain origins can affect totals. Estimates do not track your provider bill.
- By default the monitor waits ten seconds between scans. Set `--interval` to 1–3600 seconds. It caches parsed usage in memory, rereads changed files in full and reconciles duplicates across files. A file still changing during a retry is skipped until the next scan.
- `--once` prints one snapshot. `--json` emits one object per line with timestamps, totals and coverage flags. Monitor output omits paths, projects, models, messages and session IDs. Activity times and volumes remain visible. Watch mode writes no report and cannot be combined with `--share`, `--names` or `-o`.

### Optional macOS menu bar

With Python and Apple's Command Line Tools for Swift installed, run `bash AgentCostMenu.command --demo` for a preview. Double-click **AgentCostMenu.command** for local logs or run it with Bash. It reads a sibling `rates.json` when present. The title shows today's estimated USD or token volume when rates are missing. Click the item for recent usage and **Quit AgentCost**. Keep its Terminal window open while using it. This launcher does not install a background service.

## Generate your own report

~~~sh
git clone https://github.com/longint2/agentcost-local.git
cd agentcost-local
python3 -B agentcost.py
~~~

Open **agentcost.html** in a modern browser. Windows users can run `py -3 agentcost.py`. On macOS, double-click `AgentCost.command` to generate and open a timestamped report. It picks up a local `rates.json` if present. The CLI refuses to overwrite existing files. Choose a new name with `-o`.

By default, the CLI scans JSONL files under `~/.codex/sessions` (or `$CODEX_HOME/sessions`) and `~/.claude/projects`. Pass one or both source options to restrict the scan. Each accepts a directory or a single file.

~~~sh
python3 agentcost.py --codex ~/.codex/sessions --utc -o codex-utc.html
python3 agentcost.py --claude ~/.claude/projects --names -o claude.html
python3 agentcost.py --rates rates.json --json -o daily.json
python3 agentcost.py --share -o team.html
~~~

### Check a USD budget

Select **Set budget**, enter an amount such as `50.00` and apply it. The demo estimates **$45.50** at its fictional rates, so a $50 budget shows **91% used** and **$4.50 remaining**. A warning appears at 80%. At 100% the panel marks the limit reached. Above it you see the estimated overage.

- One amount follows the selected dates, tool, project, model and current rates. Try a different filter to recalculate against that same amount. Totals are rounded to cents after summing the selected records.
- If rates are missing, the panel shows only the priced subtotal when available. A positive balance is withheld for incomplete pricing, days without matches, uncertain origins, or skipped samples or files in the scan. Inactivity and missing logs can look alike. An observed subtotal can still trigger a warning.
- Choose **Edit budget** to adjust or clear it. Resetting filters retains it. Reloading the page clears it. The amount stays in memory and is excluded from saved rates. Reduced reports hide the feature.

The report checks an offline snapshot. It cannot query your bill, predict future costs, send alerts or stop spending.

### Which days cost more than usual?

An orange marker identifies a chart bar with a daily cost spike. Select a date below the chart to inspect the bar. In the demo, **December 2 costs $4.30**, up $2.38 from the preceding seven-day median of $1.92. The highest-cost project is `atlas` and the highest-cost model is `demo-large`. The two rankings are independent and do not establish the cause of the increase.

- A day qualifies when it costs at least twice the median of the seven preceding calendar days and at least $1 more. With a zero median, the threshold is $1. Daily totals are rounded to cents first. The same rule applies even when the chart groups multiple days per bar.
- The check uses your current filters and rates. It can look back before the displayed dates. A missing day, unknown price, out-of-range total or uncertain origin in the eight-day window skips that comparison. The demo has 30 active days and enough history for 23 checks. The panel appears once rates are configured.
- Spikes are local review prompts. Unreadable files, skipped samples and changes in your work schedule can affect the result.

### What changed over the last seven days?

The comparison below the trend chart uses the last date in the log and the six preceding calendar days. The previous period is the seven days immediately before that. Both periods stay fixed as you filter by tool, project or model, even if the chart shows only seven days. Dates follow the report’s local or UTC setting.

Select **Project**, **Model** or **Tool** to see the three largest changes by absolute token count. In the sample, the latest seven days have 4,074,532 fewer recorded tokens (−44.8%). The largest drop comes from `atlas`, down 1,814,261. The token view includes unpriced models. Reduced reports show tools only.

Select **USD** on the chart to compare weekly estimates and rank the breakdown by spending. In the demo, the estimate fell from **$13.37 to $6.93** (−48.2%). The largest change was `atlas` (−$3.11). A week with any unpriced records or an out-of-range estimate has no USD total or comparison. The report rounds each week and each source independently to cents before comparing.

- Both periods need records for a difference. A missing day could mean inactivity or a gap in the logs. The report shows the percentage only when all 14 dates have matching records and the previous total is positive.
- A source seen in only one period is labeled. Its recorded tokens contribute to the difference. The top three changes may not add up to the total.
- In regular reports, possible repeated usage is flagged separately for each period. The final day may still be in progress.

### What would a different rate cost?

1. Choose a project or model. Periods end on the latest date in the logs. Focus or tap any bar for detail.
2. Select **Edit rates**. Enter USD per million tokens for each model, then **Apply**. Select **USD** to see the daily estimate. The dashboard uses the same rates for all dates.
3. Save **rates.json** from the editor to reuse your inputs with `--rates`. Changes otherwise last until reload. Reset clears filters and restores token view.

Expand **Cache price effect** under Token mix to compare cache read and write charges against regular input pricing for each model. The demo costs $45.50 compared with $80.52 at regular input prices, a difference of −$35.02. Cache writes can also push costs up. The comparison needs cache usage and full pricing. It holds token counts fixed and cannot predict actual savings.

Expand **Compare rates on the same tokens** under Breakdown. Each row applies one configured model’s rates to the same input, cache read, cache write and output counts for the entire selection. For example, at the fictional `demo-fast` rates the sample would cost **$13.51** versus $45.50 at its original mix. No prices or budget settings change. An incomplete current estimate hides the differences. This exercise cannot predict changes in token counts, cache behavior, compatibility or quality.

An unpriced model leaves the total blank. Known amounts appear separately. A fully priced model needs four nonnegative values, including explicit zeroes for free categories. The following example is fictional.

~~~json
{
  "example-model": {"input": 2, "read": 0.2, "write": 3, "output": 10}
}
~~~

The estimate is the sum of each token category times its rate, divided by one million. A subscription, tiered rates, cache duration, discounts and tool charges can all change your actual bill. Use the provider's billing records for reconciliation.

### Before sharing

| Output | Included |
| --- | --- |
| Default | Dates, tools, project hashes, model names, usage, scan counts, configured rates for matching models |
| `--names` | Also includes the last directory component |
| `--share` | Daily usage and record counts by tool. Omits model names, project identifiers, scan details and rates |

Reports embed all rows in the file. Filtering only changes the view. Directory hashes are short and deterministic, so they can be guessed. Even a reduced report reveals activity dates and volume. Review the file before sharing. Keep personal reports and rate files out of version control.

### Counting rules

- **Codex** uses the last usage sample, deduplicated by session and cumulative token count. When only full cumulative counters are available, the first sample sets a baseline and later deltas count. Cached input is subtracted from ordinary input. Reasoning tokens already inside output are counted once.
- **Codex forks** keep the first session ID as the file owner. Later metadata can belong to copied history. The scanner checks recorded boundaries and compares candidate replays against the original session using turn IDs or matching event and context data. Two new turns can reach the same cumulative count independently. For example, if A used 220 tokens before a fork and A and B each use another 110, the expected split is A 330, B 110.
- **Nested forks** can copy more than one session header. In the [regression test](test_agentcost.py), A uses 220 tokens before B forks. A and B each add 110. C copies B and adds 110. The result is **550** across three projects. A replay of B's request in C needs evidence of the direct parent, the same source, counter epoch, position, turn ID and all four usage counts. Conflicting usage stays visible as uncertain. Thanks to [blucca’s two-session example](https://github.com/openai/codex/discussions/67419#discussioncomment-20337437) for inspiring this test.
- **Uncertain origin** includes samples the scanner cannot reliably attribute, for example when the parent log is missing. They remain in totals and can inflate estimates. Filter by this project to inspect them before sharing. In regular JSON reports, `stats.replayed` counts confirmed copies within `stats.duplicates`, and `stats.ambiguous` counts unresolved samples. Zero counters may be absent. Reduced reports omit these diagnostics.
- **Claude Code** keeps the largest token total for each assistant message ID. It falls back to the event UUID or file and line. Cache reads and writes have separate counters.
- **Cache read share** divides cache reads by all input categories. The ring shows shares of all tokens, including output. Usage records count deduplicated observations. They may differ from the number of prompts.
- Logs are parsed on device. Message bodies and session IDs are excluded from reports. Missing files, copied histories, format changes or incomplete counters may affect results. Use `--utc` to group timestamps by UTC instead of local dates.

## Contribute

[Report a counting issue with invented data](https://github.com/longint2/agentcost-local/issues/new?template=usage.yml). Small reproducible log-format cases are especially useful. Please use invented values only. Include the expected four token counts and a regression test. Never attach raw session logs or personal reports.

~~~sh
python3 -B -m unittest -v
node --test test_weekly.js test_budget.js test_spikes.js test_pricing.js
python3 -B agentcost.py --demo -o rebuilt.html
~~~

Node.js is only needed for the JavaScript tests. The full synthetic demo also uses `demo-nav.html`. The CLI embeds `report.css`, `budget.js`, `pricing.js`, `spikes.js`, `weekly.js` and `report.js` into `report.html`. When editing these files, regenerate the checked-in demo with synthetic data. CI checks it against a fresh build. Test both languages, missing prices and reduced reports in the browser.

[MIT](LICENSE)
