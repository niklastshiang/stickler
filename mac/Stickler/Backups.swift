import Foundation
import SticklerCore

/// Stickler › "Back Up…" and "Restore Backup…" (SPEC.md "Release 10 (proposed): keep and
/// remove", scope A): where to save, which file, the question with what it holds; the core
/// writes and restores the zip, as in the GTK app.
@MainActor
enum Backups {
    /// Where to save, under the name the core proposes (`backup_name`).
    static func backUp(_ model: AppModel) async {
        guard let name = await model.backupName(),
            let dest = Ask.reader.saveLocation(named: name, endings: ["zip"])
        else { return }
        model.backUp(to: dest.path)
    }

    static func restore(_ model: AppModel) async {
        guard let src = Ask.reader.backup(),
            let summary = await model.backupSummary(of: src.path),
            Ask.reader.restore(summary.text)
        else { return }
        model.restore(from: src.path)
    }
}
