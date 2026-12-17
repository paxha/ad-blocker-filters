// Has WebKit, Safari's engine, compile the lists the way the app gives them to
// Safari: each by itself, then all joined. One rule Safari can't read makes it
// refuse a whole list, so nothing is published unless this passes.
//
//   swift safari/check.swift dist/safari

import Foundation
import WebKit

let folder = URL(fileURLWithPath: CommandLine.arguments[1])
// The order the extension joins them in.
let names = ["clean-cookies", "clean-prompts", "clean-newsletters", "clean-social", "blockerList"]

@MainActor func compile(_ name: String, _ json: String) async {
    let store = WKContentRuleListStore(url: FileManager.default.temporaryDirectory
        .appendingPathComponent("check-\(UUID().uuidString)"))!
    let start = Date()
    do {
        _ = try await store.compileContentRuleList(forIdentifier: name, encodedContentRuleList: json)
        print("\(name): OK in \(String(format: "%.1f", Date().timeIntervalSince(start))) s")
    } catch {
        print("\(name): Safari can't use this list: \(error)")
        exit(1)
    }
}

Task { @MainActor in
    var inner: [String] = []
    for name in names {
        // The file the app downloads, not the one it was made from.
        let packed = NSData(data: try Data(contentsOf: folder.appendingPathComponent(name + ".json.deflate")))
        let json = String(decoding: try packed.decompressed(using: .zlib) as Data, as: UTF8.self)
        await compile(name, json)
        inner.append(String(json.trimmingCharacters(in: .whitespacesAndNewlines).dropFirst().dropLast()))
    }
    await compile("all", "[" + inner.joined(separator: ",") + "]")
    exit(0)
}
RunLoop.main.run()
