// Draw the same two-orbit mark as the board, in a macOS icon safe area.
import AppKit

let destination = URL(fileURLWithPath: CommandLine.arguments[1])
for n in [16, 32, 128, 256, 512] {
  for scale in [1, 2] {
    let pixels = n * scale
    let bitmap = NSBitmapImageRep(
      bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
      bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
      isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    let context = NSGraphicsContext(bitmapImageRep: bitmap)!
    NSGraphicsContext.current = context
    let cg = context.cgContext
    cg.scaleBy(x: CGFloat(pixels) / 1024, y: CGFloat(pixels) / 1024)
    let face = NSBezierPath(
      roundedRect: NSRect(x: 102, y: 102, width: 820, height: 820), xRadius: 180, yRadius: 180)
    NSGradient(
      starting: NSColor(srgbRed: 0.07, green: 0.33, blue: 0.29, alpha: 1),
      ending: NSColor(srgbRed: 0.05, green: 0.16, blue: 0.18, alpha: 1))!.draw(in: face, angle: -80)
    NSColor(srgbRed: 0.62, green: 0.96, blue: 0.80, alpha: 1).set()
    cg.translateBy(x: 512, y: 512)
    for sign in [-1.0, 1.0] {
      cg.saveGState()
      cg.rotate(by: sign * .pi / 4)
      let orbit = NSBezierPath(ovalIn: NSRect(x: -336, y: -152, width: 672, height: 304))
      orbit.lineWidth = 45
      orbit.stroke()
      cg.restoreGState()
    }
    NSBezierPath(ovalIn: NSRect(x: -60, y: -60, width: 120, height: 120)).fill()
    let name = "icon_\(n)x\(n)" + (scale == 2 ? "@2x" : "") + ".png"
    try bitmap.representation(using: .png, properties: [:])!.write(
      to: destination.appendingPathComponent(name))
  }
}
