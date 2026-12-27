// Run from the private album directory with the album's timeline index as argument.
import Foundation
import CryptoKit
import ImageIO

let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
let timeline = URL(fileURLWithPath: CommandLine.arguments[1]).standardizedFileURL
let index = try JSONSerialization.jsonObject(with: Data(contentsOf: timeline)) as! [String: Any]
let source = index["source"] as! [String: String]
precondition(source["kind"] == "album")
let manifest = root.appendingPathComponent("inventory/manifest.json")
precondition(timeline.deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent(source["source"]!).standardizedFileURL.path == manifest.path)
let originals = root.appendingPathComponent("originals").resolvingSymlinksInPath()
let rows = try JSONSerialization.jsonObject(with: Data(contentsOf: manifest)) as! [[String: Any]]
var points = [String: [Double]]()
var flagged = 0
for row in rows where row["gps"] as? Bool == true {
    flagged += 1
    let url = originals.appendingPathComponent(row["file"] as! String).resolvingSymlinksInPath()
    precondition(url.path.hasPrefix(originals.path + "/"))
    let data = try Data(contentsOf: url)
    let digest = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    precondition(digest == row["sha"] as? String)
    guard let image = CGImageSourceCreateWithData(data as CFData, nil),
          let props = CGImageSourceCopyPropertiesAtIndex(image, 0, nil) as? [String: Any],
          let gps = props["{GPS}"] as? [String: Any],
          let lat = gps["Latitude"] as? Double, (0...90).contains(lat),
          let lon = gps["Longitude"] as? Double, (0...180).contains(lon),
          let ns = gps["LatitudeRef"] as? String, ["N","S"].contains(ns),
          let ew = gps["LongitudeRef"] as? String, ["E","W"].contains(ew),
          lat != 0 || lon != 0 else { continue }
    let id = row["id"] as! String
    points["item/\(id)/"] = [(lat * 1000).rounded() / (ns == "N" ? 1000 : -1000),
                             (lon * 1000).rounded() / (ew == "E" ? 1000 : -1000)]
}
let payload: [String: Any] = ["identity": index["identity"]!, "source": source, "points": points]
let output = timeline.deletingPathExtension().appendingPathExtension("locations.json")
umask(0o077)
try JSONSerialization.data(withJSONObject: payload).write(to: output, options: .atomic)
print(flagged, "GPS flags,", points.count, "mapped,", Set(points.values).count, "rounded positions")
