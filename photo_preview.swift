// One bounded still image in memory. No file paths, EXIF or GPS in the output.
import Foundation
import ImageIO

let input = FileHandle.standardInput.readDataToEndOfFile()
let options = [kCGImageSourceShouldCache: false] as CFDictionary
guard !input.isEmpty, input.count <= 32 * 1024 * 1024,
      let source = CGImageSourceCreateWithData(input as CFData, options),
      let type = CGImageSourceGetType(source) as String?,
      let mime = ["public.jpeg": "image/jpeg", "public.png": "image/png",
                  "public.heic": "image/heic", "org.webmproject.webp": "image/webp"][type],
      CGImageSourceGetCount(source) == 1,
      CGImageSourceGetStatus(source) == .statusComplete,
      let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, options) as? [CFString: Any],
      let width = properties[kCGImagePropertyPixelWidth] as? Int,
      let height = properties[kCGImagePropertyPixelHeight] as? Int,
      (1...20000).contains(width), (1...20000).contains(height),
      width * height <= 60_000_000 else { exit(1) }

var result = ["mime": mime]
for (name, size) in [("thumb", 360), ("preview", 1600)] {
    let settings = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                    kCGImageSourceCreateThumbnailWithTransform: true,
                    kCGImageSourceThumbnailMaxPixelSize: size,
                    kCGImageSourceShouldCacheImmediately: true] as CFDictionary
    let data = NSMutableData()
    guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, settings),
          CGImageSourceGetStatusAtIndex(source, 0) == .statusComplete,
          let dest = CGImageDestinationCreateWithData(data, "public.jpeg" as CFString, 1, nil)
    else { exit(1) }
    CGImageDestinationAddImage(dest, image, [kCGImageDestinationLossyCompressionQuality: 0.82] as CFDictionary)
    guard CGImageDestinationFinalize(dest) else { exit(1) }
    result[name] = data.base64EncodedString()
}
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))
