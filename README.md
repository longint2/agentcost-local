# AgentCost Local

[简体中文](README.zh-CN.md) · [Try in your browser](https://longint2.github.io/agentcost-local/) · [Download the demo](https://github.com/longint2/agentcost-local/releases/latest/download/demo.html) · [Download the toolkit](https://github.com/longint2/agentcost-local/releases/latest/download/agentcost-local.zip)

**What would your coding sessions cost at API rates?** AgentCost turns local usage logs into a single offline page. See token volume, estimated USD value, where it went and how it compares with a subscription.

Python 3.9+ · zstd for compressed Codex history · No account or API keys · English and Chinese

![Sample report comparing the API value of input, cache and output with daily totals by tool](docs/preview.png)

## Try it

Run it directly in one command with `uvx` or install with `pipx`:

~~~sh
uvx --from git+https://github.com/longint2/agentcost-local agentcost
# or install globally:
pipx install git+https://github.com/longint2/agentcost-local
~~~

Or clone the repository and run with the Python standard library (no install required). You can also open [demo.html](demo.html) directly—the sample uses fictional rates and synthetic logs, and scans no files. Select a day to see its breakdown, then select it again or press Escape to return to the whole period.

~~~sh
git clone https://github.com/longint2/agentcost-local.git
cd agentcost-local
python3 -B agentcost.py
~~~

Open **agentcost.html** in a modern browser. Windows users can run `py -3 agentcost.py`. On macOS, double-click `AgentCost.command` to generate and open a timestamped report. It picks up a local `rates.json` if present. The CLI refuses to overwrite existing files. Choose a new name with `-o`.

The default report and monitor discover the same three sources.

| Source | Log locations |
| --- | --- |
| Codex | `sessions` and `archived_sessions` under `$CODEX_HOME` or `~/.codex` |
| Claude Code | `~/.claude/projects` and `$XDG_CONFIG_HOME/claude/projects` (normally `~/.config/claude/projects`), including nested subagents. When set, [`CLAUDE_CONFIG_DIR`](https://code.claude.com/docs/en/settings) selects its own `projects` directory instead. |
| Antigravity | `~/.gemini/antigravity/brain` |

**Missing a tool?** Run `python3 -B agentcost.py --check`. This offline scan prints file counts, date coverage, deduplicated records, tokens and skipped counts by tool. It writes no report and prints no file paths or conversation content. Check **All** in the date picker for older records. An existing HTML file remains a snapshot.

Explicit sources replace defaults. Use `--codex-history` or `--claude-history` for automatic detection of one source. Repeat `--claude` to combine folders or files from several profiles. Codex and Claude Code support JSONL, gzip (`.jsonl.gz`) and Zstandard (`.jsonl.zst`, requires the `zstd` executable). Corrupt archives or missing decoders are reported. The scanner skips links and junctions. Point it directly at the target directory.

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

## Read the estimate

The default report uses the calendar month containing the latest log entry. The dates show the first and last recorded days in that period. A single tool shows a breakdown by model. With multiple tools, it shows each tool’s share. If rates are missing, the chart and shares use tokens. The full token count includes unpriced models. Dollar amounts then cover only the priced portion of each tool or model.

Click the date at the top right to choose **From** and **Through**, then **Apply**. Both dates count. Select the same day twice for a single-day total. The 7-day and 30-day shortcuts end on the latest log date and stop at the earliest available record. **All** includes all dates in the file. **This cycle** restores the initial view. Longer ranges group adjacent days in the chart while keeping the exact totals. The file is a snapshot. Generate another one to include new activity.

For a custom interval, compare against the amount paid for that entire period. The monthly fee returns when you return to the original dates.

**Compare monthly fee** divides the API estimate by a monthly amount in USD. For one tool, type a plan name to search offline monthly list prices per seat, or enter an amount directly. For multiple tools, use their combined fees. This optional calculation stays in the tab and resets on reload. For example, the December 1–12 sample is worth **$17.28** at fictional API rates. Compared with a hypothetical $20 monthly cost, that is **0.86×** so far. Zero fees have no multiple.

Only recorded activity counts. Logs cannot distinguish subscriptions from API charges or separate accounts using the same tool. Check the provider’s bill for actual charges and remaining allowance.

### Reuse a subscription

Run `python3 agentcost.py --detailed -o analysis.html`. Under **Plan settings**, choose a source, preset or custom price, renewal day and seat count. Save **subscription.json** beside the Mac launcher or pass `--subscription subscription.json` on the command line. The next default report uses that source and its most recent billing cycle. Annual costs are divided by 12. Unedited presets follow price updates. Custom amounts stay fixed. Use the detailed report for one-off charges, per-seat price adjustments or currency conversion.

### Price updates

A fresh install uses bundled offline prices. On macOS, double-click **UpdatePrices.command** once to enable automatic checks. Run these commands separately. They never scan logs.

~~~sh
python3 agentcost.py --updates on
python3 agentcost.py --updates now
python3 agentcost.py --updates off
~~~

Use `on` to refresh now and enable daily checks, `now` for one refresh, and `off` to stop checks. At report or monitor startup, enabled checks refresh sources older than 24 hours. No background service runs. Requests download public files without sending model names, logs or settings. Hosts can see your IP. Failed refreshes fall back to cached or bundled prices. The cache lives in `.agentcost-cache` beside the script. Generate a new report to see updated rates. The HTML, demo and reduced reports stay offline.

- [Sources and licenses](THIRD_PARTY.md) cover models.dev rates, GeekInData AI lists for ChatGPT, Claude, Gemini and Grok, plus GitHub Copilot and Kiro pricing pages. Prices can lag. Dates show source checks or local retrieval. Enter negotiated, unknown annual or unlisted prices yourself.
- Standard text rates use explicit context thresholds per observed input record. Longer requests get distinct rate rows. Cumulative deltas may span requests. Missing cache prices use regular input. Speed tiers, retention, tools and historical changes may affect actual prices. Local `--rates` overrides win. An override for the base model alone fixes its rate across context lengths.
- Codex, Antigravity and Claude Code have native readers. For other tools, supply UTF-8 JSONL with one request per line and an explicit time zone. Input excludes cache reads and writes. Repeated IDs per tool keep the largest token total. Repeat `--usage` for additional sources. Explicit inputs replace default paths. Prefer `provider/model` to match a specific provider.

~~~json
{"id":"sample-1","timestamp":"2026-12-14T08:00:00Z","model":"openai/gpt-6.3-astra","usage":{"input":20000,"read":80000,"write":0,"output":10000}}
~~~

~~~sh
python3 agentcost.py --usage Example usage.jsonl -o example.html
~~~

## Watch usage as logs change

Try a simulated stream first. Each refresh advances the sample clock one minute. Stop with **Ctrl+C**.

~~~sh
python3 -B agentcost.py --demo --watch --interval 2
~~~

The first frame shows 26,500 tokens in five minutes, an average of 5,300 tokens/minute. For your own logs, omit `--demo`. Add `--rates rates.json` to override bundled prices. Rates load at startup.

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

With Python and Apple's Command Line Tools for Swift installed, run `bash AgentCostMenu.command --demo` for a preview. Double-click **AgentCostMenu.command** for local logs or run it with Bash. It reads a sibling `rates.json` when present. The title shows today's estimated USD or token volume when rates are missing. Click the item for recent usage, an all-tools report, a separate report for one tool or **Quit AgentCost**. Reports created from the menu go into `Reports/`. A saved subscription applies only to a matching single-tool menu report. Keep its Terminal window open while using it. This launcher does not install a background service.

## Detailed analysis

For project filters, budgets and comparisons across all recorded dates, generate a separate report. The examples below use the full 30 days of synthetic data, including November. The December statement above uses 12 days.

~~~sh
python3 -B agentcost.py --demo --detailed -o analysis-demo.html
python3 -B agentcost.py --detailed -o analysis.html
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
| Default HTML | All available dates for the included sources, daily estimates and tokens by tool or model, category totals and any loaded monthly cost and public monthly price suggestions |
| `--detailed` or `--json` | All dates, tools, project hashes, model names, usage, scan counts, rates and any loaded settings |
| `--names` | Adds the last directory component to detailed or JSON reports |
| `--share` | Only daily token totals by tool for the latest log month in default HTML. Detailed and JSON exports cover all dates and include record counts. All reduced reports omit models, projects, scan details, settings and rates |

Selecting dates only changes the view. A default report still includes other dates. Detailed reports embed all rows in the file. Directory hashes are short and deterministic, so they can be guessed. Even a reduced report reveals activity dates and volume. Review the file before sharing. Keep personal reports and rate files out of version control.

### Counting rules

- **Codex** uses the last usage sample, deduplicated by session and cumulative token count. When only full cumulative counters are available, the first sample sets a baseline and later deltas count. Cached input is subtracted from ordinary input. Reasoning tokens already inside output are counted once.
- **Codex forks** keep the first session ID as the file owner. Later metadata can belong to copied history. The scanner checks recorded boundaries and compares candidate replays against the original session using turn IDs or matching event and context data. Two new turns can reach the same cumulative count independently. For example, if A used 220 tokens before a fork and A and B each use another 110, the expected split is A 330, B 110.
- **Nested forks** can copy more than one session header. In the [regression test](test_agentcost.py), A uses 220 tokens before B forks. A and B each add 110. C copies B and adds 110. The result is **550** across three projects. A replay of B's request in C needs evidence of the direct parent, the same source, counter epoch, position, turn ID and all four usage counts. Conflicting usage stays visible as uncertain. Thanks to [blucca’s two-session example](https://github.com/openai/codex/discussions/67419#discussioncomment-20337437) for inspiring this test.
- **Uncertain origin** includes samples the scanner cannot reliably attribute, for example when the parent log is missing. They remain in totals and can inflate estimates. Filter by this project to inspect them before sharing. In regular JSON reports, `stats.replayed` counts confirmed copies within `stats.duplicates`, and `stats.ambiguous` counts unresolved samples. Zero counters may be absent. Reduced reports omit these diagnostics.
- **Antigravity** uses only `<conversation>/.system_generated/logs/transcript.jsonl`. If the standard transcript is absent, the reader uses `transcript_full.jsonl` once. Numbered shards and database copies are excluded. For each model step with usage, input and cache reads are counted separately. Repeated step indices within one transcript keep the largest total. Failed steps with recorded usage are included. If an exact price is missing, recognized effort suffixes such as `-medium` and `-tiered-high` fall back to the base model's reference rate. These logs may omit background work.
- **Claude Code** keeps the largest token total for each assistant message ID. It falls back to the event UUID or file and line. Cache reads and writes have separate counters. The 5-minute and 1-hour write counts are added only when their combined count is absent.
- The default report separates regular input, cache reads, cache writes and output. In detailed analysis, **Cache read share** divides cache reads by all input categories. The ring shows shares of all tokens, including output. Usage records count deduplicated observations. They may differ from the number of prompts.
- Logs are parsed on device. Message bodies and session IDs are excluded from reports. Missing files, copied histories, format changes or incomplete counters may affect results. Use `--utc` to group timestamps by UTC instead of local dates.

## Contribute

[Report a counting issue with invented data](https://github.com/longint2/agentcost-local/issues/new?template=usage.yml). Small reproducible log-format cases are especially useful. Please use invented values only. Include the expected four token counts and a regression test. Never attach raw session logs or personal reports.

~~~sh
python3 -B -m unittest -v
node --test test_weekly.js test_budget.js test_spikes.js test_pricing.js test_subscription.js test_ranges.js
python3 -B agentcost.py --demo -o rebuilt.html
~~~

Node.js is needed for the JavaScript tests. The default report embeds `statement.css`, `ranges.js`, `statement.js` and a snapshot from `statement.py` in `statement.html`. The detailed version uses the separate `report.*` templates. Regenerate the checked-in `demo.html` using synthetic data after changing the default template. CI compares it to a fresh build. Test both languages, missing prices and reduced reports in the browser.

[Watch the terminal monitor](https://longint2.github.io/agentcost-local/watch/) · [Explore nested forks](https://longint2.github.io/agentcost-local/forks/)

[MIT](LICENSE)
