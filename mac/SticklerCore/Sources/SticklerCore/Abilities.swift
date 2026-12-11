/// The `can_*` fields: which buttons and menu items are enabled.
public struct Abilities: Decodable, Equatable, Sendable {
    public var open = false
    public var cancel = false
    public var retry = false
    public var close = false
    public var export = false
    /// The sheet's own exports, its PDF and MusicXML: not for a sheet without notes.
    public var exportSheet = false
    /// The drum or piano track: not while the piano is being written.
    public var exportTrack = false
    public var agree = false
    public var notNow = false
    public var retrySetup = false
    public var removeModels = false
    /// The switch "Drums, Piano".
    public var showInstrument = false

    public init(
        open: Bool = false, cancel: Bool = false, retry: Bool = false, close: Bool = false,
        export: Bool = false, exportSheet: Bool? = nil, exportTrack: Bool? = nil,
        agree: Bool = false, notNow: Bool = false, retrySetup: Bool = false,
        removeModels: Bool = false, showInstrument: Bool = false
    ) {
        self.open = open
        self.cancel = cancel
        self.retry = retry
        self.close = close
        self.export = export
        self.exportSheet = exportSheet ?? export
        self.exportTrack = exportTrack ?? export
        self.agree = agree
        self.notNow = notNow
        self.retrySetup = retrySetup
        self.removeModels = removeModels
        self.showInstrument = showInstrument
    }

    private enum CodingKeys: String, CodingKey {
        case open = "canOpen", cancel = "canCancel", retry = "canRetry", close = "canClose"
        case export = "canExport", exportSheet = "canExportSheet", exportTrack = "canExportTrack"
        case agree = "canAgree", notNow = "canNotNow"
        case retrySetup = "canRetrySetup", removeModels = "canRemoveModels"
        case showInstrument = "canShowInstrument"
    }

    /// A field the core does not send means "not allowed": a button stays disabled rather
    /// than offer a command the core may refuse. Only `can_export_sheet`, which came with
    /// `empty-sheet`, and `can_export_track`, which came with `piano-app`, follow `can_export`
    /// when missing: an older core's sheets have notes, and it writes no piano.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        func flag(_ key: CodingKeys) throws -> Bool {
            try container.decodeIfPresent(Bool.self, forKey: key) ?? false
        }
        self.init(
            open: try flag(.open), cancel: try flag(.cancel), retry: try flag(.retry),
            close: try flag(.close), export: try flag(.export),
            exportSheet: try container.decodeIfPresent(Bool.self, forKey: .exportSheet),
            exportTrack: try container.decodeIfPresent(Bool.self, forKey: .exportTrack),
            agree: try flag(.agree), notNow: try flag(.notNow), retrySetup: try flag(.retrySetup),
            removeModels: try flag(.removeModels), showInstrument: try flag(.showInstrument))
    }
}
