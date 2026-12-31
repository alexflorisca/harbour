// Draws the app icon (the favicon's "H" on Apple's icon grid) as a 1024px PNG: icon <output.png>
import AppKit

let size = 1024.0
let inset = 100.0
let side = size - inset * 2
let unit = side / 32

let image = NSImage(size: NSSize(width: size, height: size), flipped: true) { _ in
    let tile = NSBezierPath(roundedRect: NSRect(x: inset, y: inset, width: side, height: side), xRadius: 185, yRadius: 185)
    NSGradient(starting: NSColor(srgbRed: 0.50, green: 0.42, blue: 1.0, alpha: 1),
               ending: NSColor(srgbRed: 0.38, green: 0.30, blue: 0.93, alpha: 1))!.draw(in: tile, angle: 90)

    func p(_ x: Double, _ y: Double) -> NSPoint { NSPoint(x: inset + x * unit, y: inset + y * unit) }
    // Two posts joined by a wave: an H for Harbour.
    let r = NSBezierPath()
    r.move(to: p(10.5, 9.5))
    r.line(to: p(10.5, 22.5))
    r.move(to: p(21.5, 9.5))
    r.line(to: p(21.5, 22.5))
    r.move(to: p(10.5, 16.5))
    r.curve(to: p(16, 16.5), controlPoint1: p(12.33, 14.9), controlPoint2: p(14.17, 14.9))
    r.curve(to: p(21.5, 16.5), controlPoint1: p(17.83, 18.1), controlPoint2: p(19.67, 18.1))
    r.lineWidth = 2.6 * unit
    r.lineCapStyle = .round
    r.lineJoinStyle = .round
    NSColor.white.setStroke()
    r.stroke()
    return true
}

let rep = NSBitmapImageRep(data: image.tiffRepresentation!)!
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
