import Foundation
import Testing

@testable import SticklerCore

/// Every address of the About window opens in a browser (SPEC.md, module `about-links`).
@Test func everyAboutLinkIsAWebAddress() {
    let addresses = (About.links + About.models).map(\.address) + [About.issues]
    #expect(addresses.count == 10)
    #expect(addresses.allSatisfy { URL(string: $0)?.scheme == "https" })
}
