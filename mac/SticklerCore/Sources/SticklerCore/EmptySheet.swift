/// A sheet without notes (`docs/bridge.md`, "A sheet without notes"; SPEC.md "Say why a sheet
/// is empty"): why, and the page that says so in the sheet's place, its texts translated by
/// the core as a `failed` state's are.
public struct EmptySheet: Decodable, Equatable, Sendable {
    /// `no_drums` (no hit was heard), `no_piano` (no note, or only a few from other
    /// instruments) or `no_beat` (hits or notes, but no beat to write them on). The app draws
    /// only the texts, so a reason of a newer core is shown as well.
    public var reason: String
    public var title: String
    public var description: String

    public init(reason: String, title: String, description: String) {
        self.reason = reason
        self.title = title
        self.description = description
    }
}
