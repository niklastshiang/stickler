import AppKit
import SticklerCore
import SwiftUI

/// The dialog of "Check for Updates…" (SPEC.md "Check for updates"): the check running, with a
/// spinner and Cancel; then the core's heading and body, with "Open Download Page" for a newer
/// release or "Try Again" after a failure, and "Close"; "Check at every start" in each.
struct UpdateSheet: View {
    let model: AppModel

    var body: some View {
        VStack(spacing: 16) {
            switch model.update {
            case .result(let result):
                Text(verbatim: result.heading)
                    .font(.headline)
                Text(verbatim: result.body)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            default:
                Text("Checking for Updates…")
                    .font(.headline)
                ProgressView()
            }
            Toggle(
                "Check at every start",
                isOn: Binding(get: { model.checkUpdates }, set: { model.setCheckUpdates($0) })
            )
            HStack {
                buttons
            }
        }
        .padding(24)
        .frame(width: 380)
    }

    @ViewBuilder private var buttons: some View {
        switch model.update {
        case .result(let result):
            Button("Close") { model.closeUpdate() }
                .keyboardShortcut(result.status == "current" ? .defaultAction : .cancelAction)
            if result.status == "newer" {
                Button("Open Download Page") {
                    if let page = URL(string: result.url) {
                        NSWorkspace.shared.open(page)
                    }
                    model.closeUpdate()
                }
                .keyboardShortcut(.defaultAction)
            } else if result.status == "failed" {
                Button("Try Again") { Task { await model.checkForUpdates() } }
                    .keyboardShortcut(.defaultAction)
            }
        default:
            Button("Cancel") { model.closeUpdate() }
                .keyboardShortcut(.cancelAction)
        }
    }
}
