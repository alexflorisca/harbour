import Capacitor
import VisionKit

/// Apple's document scanner: finds the edges of each page, straightens it, and gives them all back as one PDF.
@objc(DocumentCameraPlugin)
final class DocumentCameraPlugin: CAPPlugin, CAPBridgedPlugin, VNDocumentCameraViewControllerDelegate {
    let identifier = "DocumentCameraPlugin"
    let jsName = "DocumentCamera"
    let pluginMethods: [CAPPluginMethod] = [CAPPluginMethod(name: "scan", returnType: CAPPluginReturnPromise)]

    /// A4's width in points. Pages keep their own height.
    private static let width: CGFloat = 595

    private var call: CAPPluginCall?

    /// Answers with the PDF in base64, or without one when the person cancels.
    @objc func scan(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            guard VNDocumentCameraViewController.isSupported else { return call.reject("This device can’t scan") }
            guard self.call == nil else { return call.reject("Already scanning") }
            self.call = call
            let camera = VNDocumentCameraViewController()
            camera.delegate = self
            self.bridge?.viewController?.present(camera, animated: true)
        }
    }

    func documentCameraViewController(_ controller: VNDocumentCameraViewController, didFinishWith scan: VNDocumentCameraScan) {
        let call = finish(controller)
        // Many pages take a while; the screen stays free meanwhile.
        DispatchQueue.global(qos: .userInitiated).async {
            call?.resolve(["pdf": Self.pdf(of: scan).base64EncodedString()])
        }
    }

    func documentCameraViewControllerDidCancel(_ controller: VNDocumentCameraViewController) {
        finish(controller)?.resolve()
    }

    func documentCameraViewController(_ controller: VNDocumentCameraViewController, didFailWithError error: Error) {
        finish(controller)?.reject(error.localizedDescription)
    }

    private func finish(_ controller: UIViewController) -> CAPPluginCall? {
        controller.dismiss(animated: true)
        defer { call = nil }
        return call
    }

    private static func pdf(of scan: VNDocumentCameraScan) -> Data {
        UIGraphicsPDFRenderer(bounds: CGRect(x: 0, y: 0, width: width, height: width * 1.414)).pdfData { context in
            for page in 0..<scan.pageCount {
                autoreleasepool {
                    let photo = scan.imageOfPage(at: page)
                    let bounds = CGRect(x: 0, y: 0, width: width, height: width * photo.size.height / max(photo.size.width, 1))
                    context.beginPage(withBounds: bounds, pageInfo: [:])
                    // Drawn from a JPEG, the PDF holds that rather than the photo's every pixel.
                    let small = photo.jpegData(compressionQuality: 0.7).flatMap(UIImage.init(data:))
                    (small ?? photo).draw(in: bounds)
                }
            }
        }
    }
}
