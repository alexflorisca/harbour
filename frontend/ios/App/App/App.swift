import Capacitor
import SwiftUI

@main
struct HarbourApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) var appDelegate
    @ObservedObject private var server = ServerAddress.shared

    var body: some Scene {
        WindowGroup {
            HarbourView()
                // A new number makes a new web view, which starts on the address in use now.
                .id(server.restarts)
                .ignoresSafeArea()
                .background(Color("Launch").ignoresSafeArea())
        }
    }
}

struct HarbourView: UIViewControllerRepresentable {
    func makeUIViewController(context: Context) -> HarbourViewController {
        HarbourViewController()
    }

    func updateUIViewController(_ controller: HarbourViewController, context: Context) {}
}
