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
        export: Bool = false, exportSheet: Bool = false, exportTrack: Bool = false,
        agree: Bool = false, notNow: Bool = false, retrySetup: Bool = false,
        removeModels: Bool = false, showInstrument: Bool = false
    ) {
        self.open = open
        self.cancel = cancel
        self.retry = retry
        self.close = close
        self.export = export
        self.exportSheet = exportSheet
        self.exportTrack = exportTrack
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

    /// Every field is sent (`docs/bridge.md`): a state without one is unreadable.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.init(
            open: try container.decode(Bool.self, forKey: .open),
            cancel: try container.decode(Bool.self, forKey: .cancel),
            retry: try container.decode(Bool.self, forKey: .retry),
            close: try container.decode(Bool.self, forKey: .close),
            export: try container.decode(Bool.self, forKey: .export),
            exportSheet: try container.decode(Bool.self, forKey: .exportSheet),
            exportTrack: try container.decode(Bool.self, forKey: .exportTrack),
            agree: try container.decode(Bool.self, forKey: .agree),
            notNow: try container.decode(Bool.self, forKey: .notNow),
            retrySetup: try container.decode(Bool.self, forKey: .retrySetup),
            removeModels: try container.decode(Bool.self, forKey: .removeModels),
            showInstrument: try container.decode(Bool.self, forKey: .showInstrument))
    }
}
