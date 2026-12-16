import Foundation
import Testing

@testable import SticklerCore

func bridgeDocument() throws -> String { try BridgeLines.document() }

@Test func theClientSpeaksTheProtocolTheDocumentDescribes() throws {
    struct Hello: Decodable {
        let event: String
        let `protocol`: Int
    }
    let line = try #require(
        try bridgeDocument().split(separator: "\n").first { $0.contains(#""event": "hello""#) }
    )
    let hello = try JSONDecoder().decode(Hello.self, from: Data(line.utf8))
    #expect(hello.event == "hello")
    #expect(hello.protocol == BridgeProtocol.version)
    #expect(BridgeProtocol.speaks(hello.protocol))
}

@Test func anotherProtocolVersionIsRefused() {
    #expect(!BridgeProtocol.speaks(BridgeProtocol.version + 1))
    #expect(!BridgeProtocol.speaks(0))
}
