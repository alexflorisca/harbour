import XCTest

/// Runs the app against a Harbour server at http://localhost:8000 holding the sample notes and a PDF called "Boiler
/// manual"; the ios job in .github/workflows/checks.yml sets that up. A test's pictures are kept with its result.
final class HarbourUITests: XCTestCase {
    private let app = XCUIApplication()
    private let phone = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    private var page: XCUIElement { app.webViews.firstMatch }

    override func setUp() {
        continueAfterFailure = false
    }

    /// From a new install: an address that won't do, one that will, and then what the app adds to the web page.
    func testNewInstall() {
        app.launch()
        tap(page.links["Set server address"])
        connect(to: "http://harbour.example.com")
        XCTAssert(app.alerts.staticTexts["That isn’t an https address, such as https://harbour.example.com."].waitForExistence(timeout: 5))
        connect(to: "http://localhost:8000/tasks")
        allowNotifications()
        openedHome()
        picture("Home")

        // The page reaches the app's own parts, which here say what address was typed.
        tap(named("Open menu"))
        tap(named("Settings"))
        tap(named("Connections"))
        XCTAssert(page.staticTexts["http://localhost:8000"].waitForExistence(timeout: 10))
        picture("Server in Settings")

        app.terminate()
        app.launch()
        openedHome()

        // A file is saved through the share sheet.
        tap(named("Notes"))
        tap(page.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Boiler manual'")).firstMatch)
        tap(named("Download"))
        let sheet = app.descendants(matching: .any)["ActivityListView"].firstMatch.waitForExistence(timeout: 20)
        picture("Saving a file")
        XCTAssert(sheet)
    }

    /// Holding the icon starts the app on what was chosen.
    func testNewTaskFromTheIcon() {
        app.launch()
        openedHome()
        app.terminate()
        XCUIDevice.shared.press(.home)
        let icon = phone.icons["Harbour"].firstMatch
        if !icon.waitForExistence(timeout: 5) || !icon.isHittable { phone.swipeLeft() }
        icon.press(forDuration: 1.5)
        let task = phone.buttons["New task"].firstMatch
        XCTAssert(task.waitForExistence(timeout: 10))
        picture("Holding the icon")
        task.tap()
        XCTAssert(page.descendants(matching: .any).matching(NSPredicate(format: "placeholderValue BEGINSWITH 'New task'")).firstMatch.waitForExistence(timeout: 30))
        picture("New task")
    }

    /// Run twice in an app built for the server: with it on, and then off.
    func testOpens() {
        app.launch()
        allowNotifications()
        openedHome()
        // Time for the page to be kept on the phone.
        sleep(8)
        picture("Opened")
    }

    /// Run with the server off, in an app built for none.
    func testCannotReach() {
        app.launch()
        XCTAssert(page.links["Change server address"].waitForExistence(timeout: 30))
        picture("Can't reach")
    }

    private func openedHome() {
        let greeting = NSPredicate(format: "label BEGINSWITH 'Good '")
        XCTAssert(page.staticTexts.matching(greeting).firstMatch.waitForExistence(timeout: 60))
    }

    private func connect(to address: String) {
        let field = app.alerts.textFields.firstMatch
        XCTAssert(field.waitForExistence(timeout: 10))
        field.tap()
        let clear = field.buttons["Clear text"]
        if clear.exists { clear.tap() }
        field.typeText(address)
        app.alerts.buttons["Connect"].tap()
    }

    private func allowNotifications() {
        let allow = phone.buttons["Allow"]
        if allow.waitForExistence(timeout: 30) { allow.tap() }
    }

    /// Something on the page by its name, whether it's a link or a button.
    private func named(_ name: String) -> XCUIElement {
        page.descendants(matching: .any)[name].firstMatch
    }

    private func tap(_ element: XCUIElement) {
        XCTAssert(element.waitForExistence(timeout: 30), "No \(element)")
        element.tap()
    }

    private func picture(_ name: String) {
        // Whatever is moving into place.
        sleep(1)
        let kept = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        kept.name = name
        kept.lifetime = .keepAlways
        add(kept)
    }
}
