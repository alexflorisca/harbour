# Android, iPhone, Mac, Windows, Linux and Chrome

The web app works in any browser. These add what a browser can't. Each is a small shell that opens the Harbour server you already run, so set that up first, and [reach it over HTTPS](install.md#reach-it-from-your-phone) from other devices.

## Download

- [Harbour.dmg](../site/downloads/Harbour.dmg) for a Mac with macOS 13 or later. It isn't signed with an Apple Developer ID, so the first time you open it, go to **System Settings → Privacy & Security** and choose **Open Anyway**.
- [Harbour.apk](https://github.com/alexflorisca/harbour/releases/latest/download/Harbour.apk) for Android 8 or later. It doesn't come from Google Play, so Android asks you to allow your browser to install apps. If you have the app from before January 2027, which had another id, the new one installs beside it: sign in to it, add your widgets again, then remove the old one.
- **Windows** 10 or 11: [Harbour-Setup-x64.exe](../site/downloads/Harbour-Setup-x64.exe), or [arm64](../site/downloads/Harbour-Setup-arm64.exe) for a computer with an ARM processor, such as a Snapdragon. It isn't signed, so Windows says it protected your PC: choose **More info**, then **Run anyway**.
- **Ubuntu, Debian, Mint** and a **Chromebook's** Linux: [Harbour-x64.deb](../site/downloads/Harbour-x64.deb) or [arm64](../site/downloads/Harbour-arm64.deb). Ubuntu 22.04, Debian 12 or later.
- **Fedora**: [Harbour-x64.rpm](../site/downloads/Harbour-x64.rpm) or [arm64](../site/downloads/Harbour-arm64.rpm).
- **Any other Linux** (Arch, SteamOS, openSUSE): [Harbour-x64.flatpak](../site/downloads/Harbour-x64.flatpak) or [arm64](../site/downloads/Harbour-arm64.flatpak). Install it with `flatpak install Harbour-x64.flatpak`.
- **A Chromebook, or anything with Chrome or Edge**: nothing to download. Open your Harbour address in the browser and choose **Install Harbour** (in the address bar, or **Cast, save and share → Install page as app** in the menu). It gets its own icon and window, and works offline. The address has to be `https://`, or `localhost`.

There's no download for iPhone and iPad yet, as Apple only allows that through its store: [build it](#iphone-and-ipad-app) with Xcode on a Mac.

Each download asks for your server's address the first time. The rest of this page says what they do and how to build them yourself.

## Android app

`frontend/android/` is a Capacitor app that loads the UI from your Harbour server and adds a scan button (bottom right). It opens Google's document scanner (edge detection, perspective correction, cleanup, multiple pages) and uploads the result as a PDF, which the server then OCRs. Harbour also appears in Android's share sheet: share a link to save the page, or share text, photos or PDFs to add them.

It can also make a note of everything you record in the phone's own recorder app: turn on **Phone recordings** in Settings → Connections.

There are six home screen widgets:

- **Harbour**: a +, Quick add, and the pages you choose.
- **Add**: a task, a note, a journal entry and a scan, in a row.
- **+**: one button that opens those four and Quick add.
- **Quick add**: one button to say or type what you want in plain words. The Speak and AI add widgets of older versions do this now too.
- **Pages**: only the pages you choose, as many as you like.
- **Today**: your next event and the things to do today, in the order Home has them. Tap a ring to tick one off, and again within a minute to bring it back; tap anything else to open it. A taller widget shows more. With no connection it shows what it last had, and sends your ticks later.

A new task, a journal entry and Quick add open over the home screen, without starting the app. A page button or a new note opens the app there, not on Home first. You pick the pages when you add a widget, and can change them later from its settings (hold it on the home screen). Drag a widget to another size and its buttons rearrange: eight pages can be one long row, 4×2 or 2×4. The list of pages is in `Page.java`.

Signing in with Google happens in the phone's browser, which then opens Harbour again, signed in. If it doesn't, type the code it shows. The iPhone, Mac, Windows and Linux apps do the same.

The server must be reachable over HTTPS from the phone, for example with Tailscale Serve, and should have `HARBOUR_APP_TOKEN` set.

You need JDK 21 and the Android SDK. Without Android Studio, Homebrew works and needs no admin password:

```bash
brew install openjdk@21 && brew install --cask android-commandlinetools
sdkmanager "platform-tools" "platforms;android-37.0" "build-tools;37.0.0"
echo "sdk.dir=/opt/homebrew/share/android-commandlinetools" > frontend/android/local.properties
```

Then build, with `JAVA_HOME` pointing at that JDK:

```bash
cd frontend
JAVA_HOME=/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home \
  HARBOUR_SERVER_URL=https://your-server.ts.net pnpm android:apk
```

The APK is at `android/app/build/outputs/apk/debug/app-debug.apk`. It has its own id, `app.harbour.android.debug`, so it sits beside the released app rather than replacing it. Install it with `adb install -r` or copy it to the phone. `HARBOUR_SERVER_URL` is only the address a fresh install starts on: change it in the app under Settings → Connections → Server, or from the page the app shows when it can't reach the server. Leave it unset and the app asks on first launch. UI changes need no rebuild, since the app loads them from the server.

### Releasing it

GitHub builds, signs and releases the app (`.github/workflows/android.yml`). Raise `harbourVersion` in `frontend/android/app/build.gradle` along with the change; once that's on `main`, the new version is released. Every pull request that touches the app is built and tried on a pretend phone, without the signing key.

The key is made once, with `frontend/android/new-key.sh`, by whoever publishes the app. It stays on their computer and in GitHub's `android-release` environment, which only `main` can use. Android refuses an update signed with any other key, so both the file and its password need a backup.

## iPhone and iPad app

`frontend/ios/` is the same idea for iOS 16 or later. It loads the UI from your Harbour server and adds:

- Apple's document scanner behind the + button's Camera: it finds the edges of each page, and the pages arrive as one PDF.
- Notifications for tasks, bookings and the morning summary.
- The phone's own contacts on the Contacts page, if you turn that on.
- Saving files through the share sheet, and a preview for those that would open in a new window.
- **New task**, **New note**, **Quick add** and **Scan** when you hold the app's icon.

It doesn't have Android's widgets or its place in the share sheet yet. Notifications are set while the app is open, so something added on another device alerts once you've opened Harbour on the phone since.

You need a Mac with [Xcode](https://apps.apple.com/app/xcode/id497799835) and Node.js 24 or later. Then:

```bash
cd frontend
pnpm install
HARBOUR_SERVER_URL=https://your-server.ts.net pnpm ios:open
```

That opens the project in Xcode. The first time:

1. In **Xcode → Settings → Accounts**, add your Apple Account.
2. Put your team, and a bundle id of your own, in `frontend/ios/App/Local.xcconfig`. The team's ID is the ten characters under **Build Settings → Development Team** once you have picked it in **Signing & Capabilities**.

   ```
   DEVELOPMENT_TEAM = ABCDE12345
   HARBOUR_BUNDLE_ID = com.example.harbour
   ```

3. Connect the phone, turn on **Settings → Privacy & Security → Developer Mode** on it, choose it at the top of the Xcode window, and press Run.

With a free Apple Account the app stops opening after 7 days, until you press Run again. With the paid Apple Developer Program it lasts a year, and TestFlight can hand it to other people.

An app built with `HARBOUR_SERVER_URL` opens with no connection, as on Android, and works with that server only: iOS keeps pages on the phone only for addresses an app is built with. Leave it unset for an app that asks for an address on first launch and can be pointed at any server, but needs a connection to open. UI changes need no rebuild.

`pnpm ios:sync` prepares the project without opening Xcode; run it after changing Capacitor plugins. The simulator can also use a server on the same Mac, at `http://localhost:8000`.

## Mac app

`mac/` is a small native app that shows your Harbour server in its own window and adds:

- **Quick note** from anywhere with ⌃⌥N: a floating box where ⌘↵ saves and Esc dismisses. Paste a lone link to save the page.
- **Search** from anywhere with ⌃⌥K.
- **Save to Harbour** in every app's Services menu (right-click selected text or a link): text becomes a note, a link saves the page.
- A menu bar icon with both, and dropping files on the Dock icon to add them.
- Links for Shortcuts, Raycast or Alfred: `recall://capture`, `recall://search?q=boiler` and `recall://new`.

It needs only the Xcode Command Line Tools (`xcode-select --install`):

```bash
mac/build.sh
open mac/build/Harbour.app
```

It asks for the server address on first launch (change it later under **Harbour → Server Address…**). Copy `Harbour.app` to Applications to keep it. UI changes need no rebuild, since the app loads them from the server.

To make an installer to hand out, run `mac/package.sh`. It builds `mac/build/Harbour.dmg`, which opens to Harbour and an Applications folder to drag it onto. Set `HARBOUR_SERVER_URL` to have the app suggest your server's address on first launch. Without a paid Apple Developer ID the app is signed ad hoc, so on another Mac it opens after **System Settings → Privacy & Security → Open Anyway** the first time. With one, set `HARBOUR_SIGN_IDENTITY` to the "Developer ID Application" identity and `HARBOUR_NOTARY_PROFILE` to a `xcrun notarytool store-credentials` profile, and the dmg is signed, notarised and opens normally.

## Windows and Linux app

`desktop/` is one small app for both, made with [Tauri](https://tauri.app). It shows your Harbour server in its own window with the web view the system already has (Edge's on Windows, WebKitGTK on Linux), and adds:

- **Quick note** from anywhere with Ctrl+Alt+N: Ctrl+Enter saves and Esc dismisses. On Windows it's Ctrl+Alt+Shift+N where Ctrl+Alt+N types a letter, as on a Polish keyboard.
- **Search** from anywhere with Ctrl+Alt+K.
- A tray icon with both, and **Server Address…**. Closing the window leaves Harbour there. GNOME shows no tray icons without an extension, so there closing it quits.
- The same `recall://` links as the Mac app.

On Linux with Wayland, which is most desktops now, apps can't take shortcuts for themselves. Add one in your keyboard settings that runs `harbour-desktop recall://capture` (`flatpak run app.harbour.Harbour recall://capture` for the Flatpak), or right-click Harbour's icon and choose **Quick Note**.

UI changes need no new version, since the app loads them from the server. To build it you need [Rust](https://rustup.rs), Node, and Tauri's [system packages](https://tauri.app/start/prerequisites/):

```bash
desktop/build.sh                                                            # installers for this computer, in desktop/dist
desktop/linux/flatpak.sh desktop/dist/Harbour-x64.deb Harbour-x64.flatpak   # the Flatpak, from the .deb
```

The **Windows and Linux** workflow builds all of them on GitHub and tries each on a clean computer: installed, set up, signed in, used and removed (`desktop/test/`). Start it by hand after changing `desktop/`, on a branch: it commits the installers that passed to `site/downloads` there.

## Chrome extension

Saves the page you're on to Harbour. See [its README](../extension/chrome/README.md).

## Raycast extension

Add, search, ask and tick off from [Raycast](https://raycast.com) on a Mac, whatever app you're in. See [its README](../extension/raycast/README.md).
