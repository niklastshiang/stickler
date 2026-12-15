import Foundation

// What's New

extension AppModel {
    /// Another sheet is up: the update dialog, the first start's setup (as `SetupSheet` calls
    /// for it), or the news themselves. Only one sheet is ever on the window.
    private var anotherSheetUp: Bool {
        update != nil || newsSheet != nil || setupSheetUp
    }

    /// A setup sheet is called for (`consent`, the models' download, a failure): it comes first.
    private var setupSheetUp: Bool {
        switch state.screen {
        case .consent, .setupFailed: true
        case .settingUp: state.openSong == nil
        default: false
        }
    }

    /// The window can open now: the core runs and no other sheet is up.
    private var canShowNews: Bool { phase == .running && !anotherSheetUp }

    /// Stickler › "What's New…" is on: the release has news and no sheet is up.
    public var canAskNews: Bool { hasNews && canShowNews }

    /// The `news` event. A window opens over the empty page unless a song is on its way (its
    /// result then carries the notice) or another sheet is up (the notice stands in); a notice
    /// is shown as it is.
    func came(_ news: News, as form: NewsForm) {
        switch form {
        case .notice:
            tellNews(news)
        case .window where songOnItsWay:
            heldNews = news
        case .window where canShowNews:
            present(news)
        case .window:
            tellNews(news)
        }
    }

    private func present(_ news: News) {
        newsSheet = news
        newsOn = news.isOn
    }

    private func tellNews(_ news: News) {
        tell(Notice(text: news.notice, opens: nil, news: news))
    }

    /// After a state: a song's outcome ends the wait; its result brings the held notice; a setup
    /// sheet takes the window's place.
    func stateChanged() {
        if state.screen != .empty {
            songOnItsWay = false
        }
        if setupSheetUp { newsSheet = nil }
        if let held = heldNews, case .result = state.screen {
            heldNews = nil
            tellNews(held)
        }
    }

    /// The core refused the `open`: nothing is on its way, so a held window opens now.
    func openRefused() {
        songOnItsWay = false
        if let held = heldNews {
            heldNews = nil
            came(held, as: .window)
        }
    }

    /// The notice's "Show": the window from the kept payload, asking nobody.
    public func showNews(_ news: News) {
        guard canShowNews else { return }
        dismissNotice()
        present(news)
    }

    /// Stickler › "What's New…": the window for the running release, whatever the box says.
    public func whatsNew() async {
        guard canAskNews, let reply = await ask(.whatsNew, NewsReply.self) else { return }
        if let news = reply.news, canShowNews {
            present(news)
        }
    }

    /// "Continue", Return, Escape.
    public func closeNews() {
        newsSheet = nil
    }

    /// The box "Show what's new after an update", saved at once.
    public func setWhatsNew(_ ticked: Bool) {
        newsOn = ticked
        send(.setWhatsNew(ticked))
    }
}
