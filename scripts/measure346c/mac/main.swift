// Task 346c, temporary (branch claude/measure-346c): every MP3 of a folder read as the Mac app plays
// a song (mac/Stickler/Player.swift): an AVAudioFile, and its frames scheduled on an AVAudioPlayerNode
// of an AVAudioEngine in offline rendering. Two ways, both written out as raw floats:
//   avaudiofile: the file's first `length` frames in its processing format (what scheduleSegment is given)
//   engine:      what the engine renders for the node (the app's player, without a device)
import AVFoundation
import Foundation

struct Failure: Error { let text: String }

func store(_ samples: [Float], rate: Double, channels: Int, name: String, folder: URL) throws {
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let bytes = samples.withUnsafeBufferPointer { Data(buffer: $0) }
    try bytes.write(to: folder.appendingPathComponent("\(name).f32"))
    try "\(Int(rate)) \(channels)\n".write(
        to: folder.appendingPathComponent("\(name).txt"), atomically: true, encoding: .utf8)
}

func interleave(_ buffer: AVAudioPCMBuffer, into out: inout [Float]) {
    guard let data = buffer.floatChannelData else { return }
    let channels = Int(buffer.format.channelCount)
    for frame in 0..<Int(buffer.frameLength) {
        for channel in 0..<channels {
            out.append(data[channel][frame])
        }
    }
}

func readFile(_ url: URL) throws -> (samples: [Float], rate: Double, channels: Int) {
    let file = try AVAudioFile(forReading: url)
    let format = file.processingFormat
    print("  length \(file.length) frames, file format \(file.fileFormat), processing \(format)")
    guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(file.length))
    else { throw Failure(text: "no buffer") }
    try file.read(into: buffer)
    var out: [Float] = []
    interleave(buffer, into: &out)
    return (out, format.sampleRate, Int(format.channelCount))
}

func renderEngine(_ url: URL) throws -> (samples: [Float], rate: Double, channels: Int) {
    let file = try AVAudioFile(forReading: url)
    let rate = file.processingFormat.sampleRate
    guard let output = AVAudioFormat(standardFormatWithSampleRate: rate, channels: 2)
    else { throw Failure(text: "no format") }
    let engine = AVAudioEngine()
    let node = AVAudioPlayerNode()
    try engine.enableManualRenderingMode(.offline, format: output, maximumFrameCount: 4096)
    engine.attach(node)
    engine.connect(node, to: engine.mainMixerNode, format: file.processingFormat)
    node.scheduleSegment(
        file, startingFrame: 0, frameCount: AVAudioFrameCount(file.length), at: nil,
        completionCallbackType: .dataRendered
    ) { _ in }
    engine.prepare()
    try engine.start()
    node.play()
    guard let buffer = AVAudioPCMBuffer(pcmFormat: engine.manualRenderingFormat, frameCapacity: 4096)
    else { throw Failure(text: "no render buffer") }
    let total = Int(file.length)
    var out: [Float] = []
    while out.count / 2 < total {
        let want = AVAudioFrameCount(min(4096, total - out.count / 2))
        let status = try engine.renderOffline(want, to: buffer)
        if status != .success { throw Failure(text: "render status \(status.rawValue)") }
        interleave(buffer, into: &out)
    }
    engine.stop()
    return (out, rate, 2)
}

let input = URL(fileURLWithPath: CommandLine.arguments[1])
let output = URL(fileURLWithPath: CommandLine.arguments[2])
let names = (try FileManager.default.contentsOfDirectory(atPath: input.path))
    .filter { $0.hasSuffix(".mp3") }.sorted()
for file in names {
    let name = String(file.dropLast(4))
    let url = input.appendingPathComponent(file)
    print(name)
    do {
        let read = try readFile(url)
        try store(read.samples, rate: read.rate, channels: read.channels, name: name, folder: output.appendingPathComponent("mac-avaudiofile"))
        print("  avaudiofile: \(read.samples.count / read.channels) frames at \(read.rate) Hz")
    } catch {
        print("  avaudiofile FAILED: \(error)")
    }
    do {
        let read = try renderEngine(url)
        try store(read.samples, rate: read.rate, channels: read.channels, name: name, folder: output.appendingPathComponent("mac-engine"))
        print("  engine: \(read.samples.count / read.channels) frames at \(read.rate) Hz")
    } catch {
        print("  engine FAILED: \(error)")
    }
}
