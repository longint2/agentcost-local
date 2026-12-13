// Optional macOS view of the same local JSON stream as the terminal monitor.
// Run from the toolkit directory via AgentCostMenu.command [--demo].
import AppKit

struct Window: Decodable {
    let calls: Int
    let tokens: Int
    let usd: Decimal?
    let unpriced_tokens: Int
    let uncertain_tokens: Int
    let tokens_per_minute: Double?
}

struct Snapshot: Decodable {
    let as_of: String
    let demo: Bool
    let last_5m, last_60m, today: Window
    let skipped, future: Int
}

let chinese = Locale.preferredLanguages.first?.hasPrefix("zh") == true
func tr(_ en: String, _ zh: String) -> String { chinese ? zh : en }

func amount(_ value: Decimal?) -> String {
    guard var value = value else { return "—" }
    if value > 0 && value < 0.005 { return "<$0.01" }
    var rounded = Decimal()
    NSDecimalRound(&rounded, &value, 2, .plain)
    return String(format: "$%.2f", NSDecimalNumber(decimal: rounded).doubleValue)
}

func compact(_ tokens: Int) -> String {
    if tokens >= 1_000_000 { return String(format: "%.1fM", Double(tokens) / 1_000_000) }
    if tokens >= 1_000 { return String(format: "%.1fK", Double(tokens) / 1_000) }
    return String(tokens)
}

func labels(_ frame: Snapshot) -> (title: String, lines: [String]) {
    let day = frame.today
    let badge = day.calls == 0 ? "—" : day.usd == nil ? compact(day.tokens) : amount(day.usd)
    let windows = [frame.last_5m, frame.last_60m, day]
    let titles = [tr("Last 5 min", "近 5 分钟"), tr("Last hour", "近 1 小时"), tr("Today", "今天")]
    var lines = [frame.demo ? tr("AgentCost · Demo", "AgentCost · 演示") : "AgentCost Local"]
    for (name, w) in zip(titles, windows) {
        let detail = w.calls == 0 ? tr("No records", "暂无记录") :
            "\(compact(w.tokens)) tokens    \(amount(w.usd))"
        lines.append("\(name)    \(detail)")
    }
    if let speed = frame.last_5m.tokens_per_minute {
        lines.append(tr("5 min average", "近 5 分钟平均") + String(format: "    %.1f tokens/min", speed))
    }
    let missing = windows.contains { $0.unpriced_tokens > 0 }
    let incomplete = frame.skipped > 0 || frame.future > 0 ||
        windows.contains { $0.uncertain_tokens > 0 || ($0.calls > 0 && $0.unpriced_tokens == 0 && $0.usd == nil) }
    if missing { lines.append(tr("Missing rates · showing tokens", "费率不全 · 仅显示对应的 Token 数")) }
    if incomplete { lines.append(tr("Check logs · totals may be incomplete", "请检查日志 · 统计可能不完整")) }
    lines.append(tr("Estimate as of ", "估算时间 ") + frame.as_of)
    let prefix = frame.demo ? tr("Demo ", "演示 ") : "AC "
    return (prefix + badge + (incomplete ? " !" : ""), lines)
}

class MonitorMenu: NSObject, NSApplicationDelegate {
    let child = Process()
    let pipe = Pipe()
    var item: NSStatusItem!

    func show(_ title: String, _ lines: [String]) {
        item.button?.title = title
        item.button?.toolTip = lines.joined(separator: "\n")
        let menu = NSMenu()
        for line in lines {
            menu.addItem(withTitle: line, action: nil, keyEquivalent: "")
        }
        menu.addItem(.separator())
        menu.addItem(withTitle: tr("Quit AgentCost", "退出 AgentCost"),
                     action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.menu = menu
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        show("AC …", [tr("Reading local logs…", "正在读取本机日志…")])
        var args = ["python3", "-B", "agentcost.py", "--watch", "--json"]
        if CommandLine.arguments.contains("--demo") {
            args.append("--demo")
        } else if FileManager.default.fileExists(atPath: "rates.json") {
            args += ["--rates", "rates.json"]
        }
        child.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        child.arguments = args
        child.standardOutput = pipe
        do {
            try child.run()
        } catch {
            stopped()
            return
        }
        let reader = pipe.fileHandleForReading
        DispatchQueue.global(qos: .utility).async {
            // Pipe reads can split a JSON object or deliver several at once.
            var pending = Data()
            while true {
                let chunk = reader.availableData
                if chunk.isEmpty { break }
                pending.append(chunk)
                while let newline = pending.firstIndex(of: 10) {
                    let line = pending[..<newline]
                    pending.removeSubrange(...newline)
                    let frame = try? JSONDecoder().decode(Snapshot.self, from: line)
                    DispatchQueue.main.async {
                        if let frame = frame {
                            let result = labels(frame)
                            self.show(result.title, result.lines)
                        } else {
                            self.show("AC !", [tr("Invalid monitor data", "监控数据格式异常")])
                        }
                    }
                }
            }
            DispatchQueue.main.async { self.stopped() }
        }
    }

    func stopped() {
        show("AC !", [tr("Monitor stopped. Check Python and rates.json.",
                         "监控已停止，请检查 Python 和 rates.json。")])
    }

    func applicationWillTerminate(_ notification: Notification) {
        if child.isRunning { child.terminate() }
    }
}

let app = NSApplication.shared
let delegate = MonitorMenu()
app.setActivationPolicy(.accessory)
app.delegate = delegate
app.run()
