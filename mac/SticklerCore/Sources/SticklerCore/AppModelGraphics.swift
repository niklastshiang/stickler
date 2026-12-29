import Foundation

/// The choice of the graphics card (SPEC.md, module `graphics-card`) in the core's words: `label`
/// for the box and the menu entry, `detail` under the box.
public struct GraphicsChoice: Decodable, Equatable, Sendable {
    public var label: String
    public var detail: String
    /// As the core stores it.
    public var isOn: Bool

    private enum CodingKeys: String, CodingKey {
        case label, detail, isOn = "on"
    }

    public init(label: String, detail: String, isOn: Bool) {
        self.label = label
        self.detail = detail
        self.isOn = isOn
    }
}

/// `set_graphics`: the choice as it is now stored (the old one when it could not be saved).
public struct GraphicsSetting: Decodable, Equatable, Sendable {
    public var graphics: GraphicsChoice?
}

extension AppModel {
    /// The box on the consent sheets and the menu entry: shown at once; the core replies with
    /// what it stored, and without its answer the value before comes back.
    public func setGraphics(_ ticked: Bool) {
        guard let core, let before = graphics else { return }
        graphics?.isOn = ticked
        Task {
            do {
                let reply = try await core.send(.setGraphics(ticked))
                let stored = try reply.payload(GraphicsSetting.self)
                guard core === self.core else { return }  // a core replaced meanwhile
                graphics = stored.graphics
            } catch {
                guard core === self.core else { return }
                graphics = before
                refused(error)
            }
        }
    }
}
