import AppKit
import SticklerCore

/// "About Stickler": the system's own panel with the icon, the name and the version, and below
/// them the links and the thanks to the models (SPEC.md, module `about-links`).
@MainActor
enum AboutPanel {
    static func show() {
        NSApplication.shared.activate()
        NSApplication.shared.orderFrontStandardAboutPanel(options: [.credits: credits()])
    }

    static func credits() -> NSAttributedString {
        let centred = NSMutableParagraphStyle()
        centred.alignment = .center
        centred.paragraphSpacing = 6
        let plain: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: NSFont.smallSystemFontSize),
            .foregroundColor: NSColor.labelColor,
            .paragraphStyle: centred,
        ]
        let text = NSMutableAttributedString()

        func add(_ words: String, link: String? = nil) {
            var look = plain
            look[.link] = link.flatMap { URL(string: $0) }
            text.append(NSAttributedString(string: words, attributes: look))
        }

        func add(row: [(name: String, address: String)]) {
            for (index, entry) in row.enumerated() {
                if index > 0 {
                    add(" · ")
                }
                add(entry.name, link: entry.address)
            }
        }

        add(localized("Sheet music from your songs") + "\n")
        add(row: About.links)
        add("\n")
        add(localized(About.report), link: About.issues)
        add("\n" + localized(About.thanks) + "\n")
        add(row: About.models)
        add("\nGPL-3.0-or-later")
        return text
    }
}
