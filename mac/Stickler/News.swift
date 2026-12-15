import SticklerCore
import SwiftUI

/// What's New after an update (SPEC.md "What's New after an update", decision 9; design
/// `docs/design/whats-new.html`): the dialog family of "Check for Updates…". The core's title,
/// headline, items, box and button, drawn as they come; the box is saved at once; "Continue" is
/// Return, and Escape closes the sheet as for any sheet.
struct NewsSheet: View {
    let model: AppModel
    let news: News

    var body: some View {
        VStack(spacing: 16) {
            Text(verbatim: news.title)
                .font(.headline)
            Text(verbatim: news.headline)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            VStack(alignment: .leading, spacing: 6) {
                ForEach(Array(news.items.enumerated()), id: \.offset) { _, item in
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text(verbatim: "•")
                            .accessibilityHidden(true)  // decoration: VoiceOver reads the items
                        Text(verbatim: item)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityElement(children: .contain)
            Toggle(
                isOn: Binding(get: { model.newsOn }, set: { model.setWhatsNew($0) }),
                label: { Text(verbatim: news.checkbox) })
            Button {
                model.closeNews()
            } label: {
                Text(verbatim: news.button)
            }
            .keyboardShortcut(.defaultAction)
        }
        .padding(24)
        .frame(width: 380)
        .onExitCommand { model.closeNews() }
    }
}
