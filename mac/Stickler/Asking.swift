import AppKit
import SticklerCore
import UniformTypeIdentifiers

/// What the app asks the reader through AppKit's modal panels and alerts (task 117). The logic
/// around them (`Exports`, `Removal`, `Panels`) asks through `Ask.reader`: the app answers with
/// the real panels (`SystemAsking`), the tests with fixed answers, so that logic is tested.
@MainActor
protocol Asking {
    /// Where to save a file offered as `name`; nil when the reader cancels. With `endings`,
    /// the panel lets the name end only in one of them.
    func saveLocation(named name: String, endings: [String]) -> URL?
    /// A song to open; nil when cancelled.
    func song() -> URL?
    /// A program to open the MusicXML with; nil when cancelled.
    func application() -> URL?
    /// Whether to go on after reading what saving a track costs; `question` is the heading.
    func track(_ question: String, cost: String) -> Bool
    /// Whether to go on after reading what separating an instrument costs (M20); `question` is
    /// the heading and `action` names the button that goes on.
    func separation(_ question: String, cost: String, action: String) -> Bool
    /// nil: keep everything; false: remove the models; true: remove everything else too.
    func removal(_ sizes: RemovalSizes) -> Bool?
    /// nil: keep Stickler; false: uninstall, keeping the settings; true: uninstall everything.
    func uninstall(_ sizes: UninstallSizes) -> Bool?
    /// A message with only an OK button.
    func tell(_ text: String)
    /// A backup to restore; nil when cancelled.
    func backup() -> URL?
    /// Whether to restore after reading what the backup holds (`text`, the core's question).
    func restore(_ text: String) -> Bool
    /// Opens `file` with `application`.
    func open(_ file: URL, with application: URL)
}

/// Who answers the app's questions: the reader through AppKit, or a test.
@MainActor
enum Ask {
    static var reader: any Asking = SystemAsking()
}

/// The real panels and alerts: AppKit only, every decision is made by the callers.
@MainActor
struct SystemAsking: Asking {
    func saveLocation(named name: String, endings: [String]) -> URL? {
        let panel = NSSavePanel()
        panel.title = localized("Save As")
        panel.nameFieldStringValue = name
        let types = endings.compactMap { UTType(filenameExtension: $0) }
        if !types.isEmpty {
            panel.allowedContentTypes = types
            panel.allowsOtherFileTypes = false
        }
        panel.canCreateDirectories = true
        return panel.runModal() == .OK ? panel.url : nil
    }

    func song() -> URL? {
        let panel = NSOpenPanel()
        panel.title = String(localized: "Open a Song")
        panel.allowedContentTypes = [.audio]
        return panel.runModal() == .OK ? panel.url : nil
    }

    func application() -> URL? {
        let panel = NSOpenPanel()
        panel.title = localized("Open With…")
        panel.directoryURL = URL(fileURLWithPath: "/Applications")
        panel.allowedContentTypes = [.application]
        return panel.runModal() == .OK ? panel.url : nil
    }

    func uninstall(_ sizes: UninstallSizes) -> Bool? {
        let question = RemovalQuestion(
            heading: localized("Uninstall Stickler?"), action: localized("Uninstall"),
            box: localized("Also remove my settings, recent songs and corrections"),
            texts: (sizes.keepText, sizes.everythingText))
        return question.run() ? question.everything : nil
    }

    func tell(_ text: String) {
        let alert = NSAlert()
        alert.messageText = text
        alert.runModal()
    }

    func backup() -> URL? {
        let panel = NSOpenPanel()
        panel.title = localized("Restore Backup")
        panel.allowedContentTypes = [.zip]
        return panel.runModal() == .OK ? panel.url : nil
    }

    func restore(_ text: String) -> Bool {
        let alert = NSAlert()
        alert.messageText = localized("Restore Backup?")
        alert.informativeText = text
        alert.addButton(withTitle: localized("Restore"))
        alert.addButton(withTitle: localized("Cancel"))
        return alert.runModal() == .alertFirstButtonReturn
    }

    func track(_ question: String, cost: String) -> Bool {
        let alert = NSAlert()
        alert.messageText = question
        alert.informativeText = cost
        alert.addButton(withTitle: localized("Choose Where to Save…"))
        alert.addButton(withTitle: localized("Cancel"))
        return alert.runModal() == .alertFirstButtonReturn
    }

    func separation(_ question: String, cost: String, action: String) -> Bool {
        let alert = NSAlert()
        alert.messageText = question
        alert.informativeText = cost
        alert.addButton(withTitle: action)
        alert.addButton(withTitle: localized("Cancel"))
        return alert.runModal() == .alertFirstButtonReturn
    }

    func removal(_ sizes: RemovalSizes) -> Bool? {
        let question = RemovalQuestion(sizes: sizes)
        return question.run() ? question.everything : nil
    }

    func open(_ file: URL, with application: URL) {
        NSWorkspace.shared.open(
            [file], withApplicationAt: application, configuration: NSWorkspace.OpenConfiguration())
    }
}

/// Stickler › "Remove Downloaded Models…" and "Uninstall Stickler…": the question with the
/// checkbox for everything else; the body says what each choice frees.
@MainActor
final class RemovalQuestion: NSObject {
    let texts: (keep: String, all: String)
    let alert = NSAlert()
    let checkbox: NSButton

    convenience init(sizes: RemovalSizes) {
        self.init(
            heading: localized("Remove Downloaded Models?"), action: localized("Remove"),
            box: localized("Also remove settings, recent songs and corrections"),
            texts: (sizes.modelsText, sizes.everythingText))
    }

    /// The same question for "Uninstall Stickler…": its own heading, button and box.
    init(heading: String, action: String, box: String, texts: (keep: String, all: String)) {
        self.texts = texts
        checkbox = NSButton(checkboxWithTitle: box, target: nil, action: nil)
        super.init()
        alert.messageText = heading
        alert.informativeText = texts.keep
        alert.alertStyle = .warning
        alert.accessoryView = checkbox
        let button = alert.addButton(withTitle: action)
        button.hasDestructiveAction = true
        alert.addButton(withTitle: localized("Cancel"))
        checkbox.target = self
        checkbox.action = #selector(toggled)
    }

    var everything: Bool { checkbox.state == .on }

    /// The body for the choice as it stands.
    var body: String { everything ? texts.all : texts.keep }

    @objc func toggled() {
        alert.informativeText = body
    }

    /// Whether the reader chose Remove.
    func run() -> Bool {
        alert.runModal() == .alertFirstButtonReturn
    }
}
