// Reads text from an image with Apple's on-device Vision framework. No network, no model download.
// Usage: iris-ocr image.png
import CoreGraphics
import Foundation
import ImageIO
import Vision

guard CommandLine.arguments.count == 2,
      let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL, nil),
      let image = CGImageSourceCreateImageAtIndex(source, 0, nil)
else {
    FileHandle.standardError.write(Data("cannot open image\n".utf8))
    exit(2)
}
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true
do {
    try VNImageRequestHandler(cgImage: image).perform([request])
} catch {
    FileHandle.standardError.write(Data("\(error)\n".utf8))
    exit(1)
}

struct Word { let text: String; let box: CGRect }
let words = (request.results ?? []).compactMap { r in
    r.topCandidates(1).first.map { Word(text: $0.string, box: r.boundingBox) }
}.sorted { $0.box.midY > $1.box.midY }

// Put words that sit on the same line back together, with " | " between them, so table rows stay rows.
var lines: [[Word]] = []
for word in words {
    if let first = lines.last?.first, abs(first.box.midY - word.box.midY) < min(first.box.height, word.box.height) * 0.5 {
        lines[lines.count - 1].append(word)
    } else {
        lines.append([word])
    }
}
for line in lines {
    print(line.sorted { $0.box.minX < $1.box.minX }.map(\.text).joined(separator: " | "))
}
