// Asks macOS itself (Launch Services) what the built app's "Open With" declaration does (SPEC.md,
// module `mac-shell`, "Open With in the Finder"): Stickler is offered for every format it reads
// and is the default program for none of them. Run on GitHub's runner, after a build:
//
//   swift scripts/mac_open_with.swift <Stickler.app> <extension>...
import AppKit
import UniformTypeIdentifiers

let arguments = CommandLine.arguments.dropFirst()
guard let path = arguments.first, let app = Bundle(path: path)?.bundleIdentifier,
    arguments.count > 1
else {
    print("usage: mac_open_with.swift <app> <extension>...")
    exit(2)
}

func identifier(_ url: URL) -> String? { Bundle(url: url)?.bundleIdentifier }

/// What is wrong for one extension, or nil.
func problem(_ suffix: String) -> String? {
    guard let type = UTType(filenameExtension: suffix) else { return "no type" }
    let standard = NSWorkspace.shared.urlForApplication(toOpen: type)
    let offered = NSWorkspace.shared.urlsForApplications(toOpen: type)
    print("\(suffix): \(type.identifier), default \(standard?.lastPathComponent ?? "none")")
    if !offered.contains(where: { identifier($0) == app }) { return "\(suffix): not offered" }
    if standard.flatMap(identifier) == app { return "\(suffix): the default program" }
    return nil
}

let problems = arguments.dropFirst().compactMap(problem)
problems.forEach { print("wrong: \($0)") }
exit(problems.isEmpty ? 0 : 1)
