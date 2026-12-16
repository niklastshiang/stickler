import Foundation

// the questions that wait for their answer

extension AppModel {
    /// What saving the drum track costs, for the alert before it starts.
    public func drumTrackCost() async -> TrackCost? {
        await ask(.drumTrackCost, TrackCost.self)
    }

    /// What saving the piano track costs: usually nothing.
    public func pianoTrackCost() async -> TrackCost? {
        await ask(.pianoTrackCost, TrackCost.self)
    }

    /// The PDF's pages and title.
    public func a4Pages() async -> A4Pages? {
        await ask(.a4Pages, A4Pages.self)
    }

    /// What a backup holds and the restore's question; nil (with the core's reason as the
    /// notice) when the file is no backup.
    public func backupSummary(of path: String) async -> BackupSummary? {
        await ask(.backupSummary(src: path), BackupSummary.self)
    }

    /// What "Uninstall Stickler…" frees, for its dialog.
    public func uninstallSizes() async -> UninstallSizes? {
        await ask(.uninstallSizes, UninstallSizes.self)
    }

    /// Removes Stickler's folders through the core; true once they are gone (the core replies
    /// after it removed them), false when it refused (with its reason as the notice).
    public func uninstall(everything: Bool) async -> Bool {
        await ask(.uninstall(everything: everything), Done.self) != nil
    }

    /// What "Remove Downloaded Models…" frees, for its dialog.
    public func removalSizes() async -> RemovalSizes? {
        await ask(.removalSizes, RemovalSizes.self)
    }
}
