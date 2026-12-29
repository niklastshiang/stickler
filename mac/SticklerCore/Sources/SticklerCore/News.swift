/// Where the core wants What's New: the window over the empty page, or a notice because a song's
/// result is on screen (`docs/bridge.md`, event `news`).
public enum NewsForm: String, Sendable {
    case window, notice
}

/// The running release's news, every text translated by the core (`docs/bridge.md`, event
/// `news`); the app keeps it, so the notice's "Show" needs no second request.
public struct News: Decodable, Equatable, Sendable, Identifiable {
    public var release: ReleaseNumber
    public var title: String
    public var headline: String
    public var items: [String]
    public var checkbox: String
    /// The box's state when the core made this.
    public var isOn: Bool
    public var button: String
    public var notice: String
    public var noticeButton: String

    public var id: ReleaseNumber { release }

    private enum CodingKeys: String, CodingKey {
        case release, title, headline, items, checkbox, isOn = "on", button, notice, noticeButton
    }

    public init(
        release: ReleaseNumber, title: String, headline: String, items: [String], checkbox: String,
        isOn: Bool, button: String, notice: String, noticeButton: String
    ) {
        self.release = release
        self.title = title
        self.headline = headline
        self.items = items
        self.checkbox = checkbox
        self.isOn = isOn
        self.button = button
        self.notice = notice
        self.noticeButton = noticeButton
    }
}

/// The reply to `whats_new`: `news` is null when the release has none.
struct NewsReply: Decodable {
    let news: News?
}
