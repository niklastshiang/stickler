import AppKit
import SticklerCore
import XCTest

@testable import Stickler

/// The About panel's text carries every link (SPEC.md, module `about-links`).
@MainActor
final class AboutTests: XCTestCase {
    func testTheCreditsLinkEveryPlaceAndModel() {
        let credits = AboutPanel.credits()
        var linked: [String: String] = [:]
        credits.enumerateAttribute(.link, in: NSRange(location: 0, length: credits.length)) {
            value, range, _ in
            if let url = value as? URL {
                linked[credits.attributedSubstring(from: range).string] = url.absoluteString
            }
        }
        for entry in About.links + About.models {
            XCTAssertEqual(linked[entry.name], entry.address)
        }
        XCTAssertTrue(linked.values.contains(About.issues))
        XCTAssertEqual(linked.count, 10)
    }
}
