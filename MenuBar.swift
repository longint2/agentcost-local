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
    let demo = CommandLine.arguments.contains("--demo")
    #if AGENTCOST_APP
    let folder = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/AgentCost", isDirectory: true)
    #else
    let folder = URL(fileURLWithPath: FileManager.default.currentDirectoryPath, isDirectory: true)
    #endif
    var reports: URL { folder.appendingPathComponent("Reports", isDirectory: true) }
    var pending: Process?
    var message: String?
    let brain = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".gemini/antigravity/brain", isDirectory: true)

    func configure(_ process: Process, _ options: [String]) {
        process.currentDirectoryURL = folder
        #if AGENTCOST_APP
        process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        process.arguments = options
        #else
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = ["python3"] + options
        #endif
    }

    @objc func revealReports() {
        if FileManager.default.fileExists(atPath: reports.path) {
            NSWorkspace.shared.open(reports)
        } else {
            NSWorkspace.shared.open(folder)
        }
    }
    @objc func revealSettings() { NSWorkspace.shared.open(folder) }
    // With no source flags the report and monitor use the same Python discovery.
    @objc func openReport() { generate("AgentCost", []) }
    @objc func codexReport() { generate("Codex",["--codex-history"]) }
    @objc func antigravityReport() { generate("Antigravity", ["--antigravity",brain.path]) }
    @objc func claudeReport() { generate("Claude Code", ["--claude-history"]) }

    func generate(_ prefix:String, _ sources:[String]) {
        if pending != nil || demo { return }
        do {
            try FileManager.default.createDirectory(at: reports, withIntermediateDirectories: true,
                                                    attributes: [.posixPermissions: 0o700])
        } catch {
            show("AC !", [tr("Cannot create reports folder","无法创建报告目录")])
            return
        }
        let proc = Process()
        let df = DateFormatter()
        df.locale = Locale(identifier:"en_US_POSIX")
        df.dateFormat = "yyyyMMdd-HHmmss"
        let file = reports.appendingPathComponent(prefix+"-"+df.string(from:Date())+"-"+UUID().uuidString.prefix(4)+".html")
        var options = ["-B","agentcost.py","-o",file.path]
        options += sources
        for (flag,filename) in [("--rates","rates.json"),("--subscription","subscription.json")] {
            if flag == "--subscription" {
                guard !sources.isEmpty,
                      let json = try? Data(contentsOf:folder.appendingPathComponent(filename)),
                      let config = try? JSONDecoder().decode([String:String].self,from:json),
                      config["tool"] == prefix else { continue }
            }
            if FileManager.default.fileExists(atPath:folder.appendingPathComponent(filename).path) {
                options += [flag,filename]
            }
        }
        configure(proc, options)
        proc.standardOutput=FileHandle.nullDevice
        proc.terminationHandler = { task in
            let ok = task.terminationStatus==0
            DispatchQueue.main.async {
                self.pending=nil
                if ok {
                    self.message=tr("Report saved","报告已保存")
                    NSWorkspace.shared.open(file)
                } else {
                    self.message=tr("Check log paths and subscription settings.","请检查日志目录和套餐设置。")
                    let alert=NSAlert()
                    alert.messageText=tr("Could not generate report","无法生成报告")
                    alert.informativeText=self.message!
                    alert.runModal()
                }
            }
        }
        do {
            try proc.run()
            pending=proc
            message=tr("Generating report…","正在生成报告…")
        } catch {
            show("AC !",[tr("Cannot start Python","无法启动 Python")])
        }
    }

    func applicationShouldHandleReopen(_ sender:NSApplication, hasVisibleWindows flag:Bool)->Bool {
        openReport()
        return true
    }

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
        if !demo {
            if let message = message {
                menu.addItem(withTitle: message, action: nil, keyEquivalent: "")
            }
            menu.addItem(.separator())
            for (title, action) in [
                (tr("All detected tools…", "全部已检测工具…"), #selector(openReport)),
                (tr("Codex only…", "仅 Codex…"), #selector(codexReport)),
                (tr("Claude Code only…", "仅 Claude Code…"), #selector(claudeReport)),
                (tr("Antigravity only…", "仅 Antigravity…"), #selector(antigravityReport)),
                (tr("Show reports", "打开报告目录"), #selector(revealReports)),
                (tr("Settings folder", "打开设置目录"), #selector(revealSettings))
            ] {
                let entry = menu.addItem(withTitle: title, action: action, keyEquivalent: "")
                entry.target = self
            }
        }
        menu.addItem(.separator())
        menu.addItem(withTitle: tr("Quit AgentCost", "退出 AgentCost"),
                     action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.menu = menu
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        show("AC …", [tr("Reading local logs…", "正在读取本机日志…")])
        var args = ["-B", "agentcost.py", "--watch", "--json"]
        if demo {
            args.append("--demo")
        } else if FileManager.default.fileExists(atPath: folder.appendingPathComponent("rates.json").path) {
            args += ["--rates", "rates.json"]
        }
        configure(child, args)
        child.standardOutput = pipe
        do {
            try child.run()
        } catch {
            stopped()
            return
        }
        #if AGENTCOST_APP
        if !CommandLine.arguments.contains("--monitor-only") { openReport() }
        #endif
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
        if let p=pending, p.isRunning { p.terminate() }
    }
}

let app = NSApplication.shared
let delegate = MonitorMenu()
app.setActivationPolicy(.accessory)
app.delegate = delegate
app.run()
