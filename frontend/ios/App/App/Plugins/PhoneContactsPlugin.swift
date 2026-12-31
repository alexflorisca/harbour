import Capacitor
import Contacts

/// Reads the phone's contacts for the Contacts page. Nothing here changes them.
@objc(PhoneContactsPlugin)
final class PhoneContactsPlugin: CAPPlugin, CAPBridgedPlugin {
    let identifier = "PhoneContactsPlugin"
    let jsName = "PhoneContacts"
    let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "device", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "read", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "openSettings", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "checkPermissions", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "requestPermissions", returnType: CAPPluginReturnPromise),
    ]

    private let store = CNContactStore()

    /// Which phone this is: an id that stays the same for this app on this phone, and its name.
    @objc func device(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            let device = UIDevice.current
            guard let id = device.identifierForVendor?.uuidString else { return call.reject("Unlock the phone and try again") }
            call.resolve(["id": id, "name": device.name])
        }
    }

    @objc override func checkPermissions(_ call: CAPPluginCall) {
        call.resolve(["contacts": Self.state])
    }

    @objc override func requestPermissions(_ call: CAPPluginCall) {
        store.requestAccess(for: .contacts) { _, _ in call.resolve(["contacts": Self.state]) }
    }

    @objc func openSettings(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            if let settings = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(settings) }
            call.resolve()
        }
    }

    /// Everyone in the phone's contacts, or those the person chose to share.
    @objc func read(_ call: CAPPluginCall) {
        guard Self.state == "granted" else { return call.reject("Harbour isn’t allowed to read this phone’s contacts") }
        let keys = [
            CNContactIdentifierKey, CNContactGivenNameKey, CNContactFamilyNameKey, CNContactNicknameKey,
            CNContactOrganizationNameKey, CNContactJobTitleKey, CNContactPhoneNumbersKey, CNContactEmailAddressesKey,
        ].map { $0 as CNKeyDescriptor } + [CNContactFormatter.descriptorForRequiredKeys(for: .fullName)]
        let request = CNContactFetchRequest(keysToFetch: keys)
        // The same order each time, so the list is only sent again when something in it has changed.
        request.sortOrder = .givenName
        var people: [JSObject] = []
        do {
            try store.enumerateContacts(with: request) { person, _ in people.append(Self.entry(person)) }
            call.resolve(["people": people])
        } catch {
            call.reject("Couldn’t read this phone’s contacts", nil, error)
        }
    }

    private static func entry(_ person: CNContact) -> JSObject {
        var entry: JSObject = [
            "id": person.identifier,
            "name": CNContactFormatter.string(from: person, style: .fullName) ?? person.organizationName,
            "phones": person.phoneNumbers.map(\.value.stringValue) as JSArray,
            "emails": person.emailAddresses.map { $0.value as String } as JSArray,
        ]
        let details = [
            "given": person.givenName, "family": person.familyName, "nickname": person.nickname,
            "org": person.organizationName, "title": person.jobTitle,
        ]
        for (key, value) in details where !value.isEmpty { entry[key] = value }
        return entry
    }

    private static var state: String {
        let status = CNContactStore.authorizationStatus(for: .contacts)
        if #available(iOS 18.0, *), status == .limited { return "granted" }
        switch status {
        case .authorized: return "granted"
        case .notDetermined: return "prompt"
        default: return "denied"
        }
    }
}
