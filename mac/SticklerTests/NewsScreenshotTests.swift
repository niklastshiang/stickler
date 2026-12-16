import AppKit
import SticklerCore
import XCTest

@testable import Stickler

/// What's New (SPEC.md "What's New after an update", decision 9): the sheet over the empty
/// window, and the notice with its "Show" over a song, in light and dark.
extension ScreenshotTests {
    static let news = #"{"release": 20, "title": "What’s New in Stickler 20", "#
        + #""headline": "Stickler went on a diet.", "items": ["The models are about 180 MB "#
        + #"smaller to download.", "A bar shows how far the drums or the piano are taken out "#
        + #"of a song."], "checkbox": "Show what’s new after an update", "on": true, "#
        + #""button": "Continue", "notice": "What’s New in Stickler 20", "notice_button": "Show"}"#

    func testWhatsNewOpensItsSheetOverTheEmptyWindow() async throws {
        let line = #"{"event": "news", "seq": 4, "form": "window", "news": "# + Self.news + "}"
        let model = try await model([Self.empty, Self.recent, line])
        let shown = try XCTUnwrap(model.newsSheet)
        XCTAssertEqual(shown.items.count, 2)
        XCTAssertNil(model.notice)
        try await shoot(model, "news-mac-window")  // the empty window under the sheet
        try shootSheet("news-mac", NewsSheet(model: model, news: shown))
    }

    func testWhatsNewOverASongIsANoticeWithItsShowButton() async throws {
        let line = #"{"event": "news", "seq": 4, "form": "notice", "news": "# + Self.news + "}"
        let lines = [Self.empty, Self.recent, Self.result, line]
        let core = ScriptedCore(
            lines: lines, replies: ["pages": try Self.pagesReply(), "settings": Self.settings])
        let model = try await model(lines, core: core)
        XCTAssertNil(model.newsSheet)
        let shown = try XCTUnwrap(model.notice?.news)
        XCTAssertEqual(model.notice?.text, "What’s New in Stickler 20")
        XCTAssertEqual(shown.noticeButton, "Show")
        try await shoot(model, "news-mac-notice")
        model.showNews(shown)
        XCTAssertNotNil(model.newsSheet)
        XCTAssertNil(model.notice)
    }
}
