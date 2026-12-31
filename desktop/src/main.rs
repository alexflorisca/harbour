//! Harbour for Windows and Linux: a small native shell around the Harbour server's own pages, as `mac/` is for macOS.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod server;

use std::sync::{
    atomic::{AtomicBool, Ordering},
    Mutex,
};
use tauri::{
    menu::{Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    webview::{DownloadEvent, NewWindowResponse, PermissionKind, PermissionResponse},
    AppHandle, LogicalSize, Manager, PhysicalPosition, Url, Webview, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
    WindowEvent,
};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};
use tauri_plugin_opener::OpenerExt;
use tauri_plugin_window_state::{StateFlags, WindowExt};

const MAIN: &str = "main";
const CAPTURE: &str = "capture";
const LINUX: bool = cfg!(target_os = "linux");

#[derive(Default)]
struct State {
    server: Mutex<Option<Url>>,
    /// The page has said it takes its own links to other sites, so others heard of are frames' (Linux; see page.js).
    frames: AtomicBool,
}

fn server_url(app: &AppHandle) -> Option<Url> {
    app.state::<State>().server.lock().unwrap().clone()
}

// --- Windows ---------------------------------------------------------------------------------------------------------

/// A window for the server's pages, with what an app's window needs: other sites open in the browser, downloads,
/// and the microphone.
fn window(app: &AppHandle, label: &str) -> tauri::Result<WebviewWindow> {
    let script = include_str!("page.js")
        .replace("__VERSION__", &format!("{:?}", app.package_info().version.to_string()))
        .replace("__CAPTURE__", if label == CAPTURE { "true" } else { "false" })
        .replace("__LINUX__", if LINUX { "true" } else { "false" });
    let (a, b, c) = (app.clone(), app.clone(), app.clone());
    let from = label.to_string();
    let mut builder = WebviewWindowBuilder::new(app, label, WebviewUrl::External("about:blank".parse().unwrap()))
        .title("Harbour")
        .visible(false)
        .initialization_script(script)
        .zoom_hotkeys_enabled(true)
        // Files dropped on the window belong to the page, which adds them.
        .disable_drag_drop_handler()
        .on_navigation(move |url| navigated(&a, &from, url))
        .on_new_window(move |url, _| {
            match server_url(&b) {
                Some(home) if server::same_origin(&url, &home) => load(&b, url),
                _ => open_outside(&b, &url),
            }
            NewWindowResponse::Deny
        })
        .on_download(downloaded)
        .on_permission_request(move |webview, kind| {
            let ours = webview.url().is_ok_and(|at| server_url(&c).is_some_and(|home| server::same_origin(&at, &home)));
            match kind {
                // Windows asks about a second download the page starts by itself, such as an email's attachments.
                PermissionKind::Microphone | PermissionKind::AutomaticDownloads if ours => PermissionResponse::Allow,
                _ => PermissionResponse::Default,
            }
        });
    builder = if label == CAPTURE {
        builder.title("Quick note").inner_size(560.0, 240.0).decorations(false).always_on_top(true).skip_taskbar(true)
    } else {
        builder.inner_size(1280.0, 820.0).min_inner_size(480.0, 400.0).center()
    };
    let window = builder.build()?;
    #[cfg(target_os = "linux")]
    window.with_webview(|view| {
        use webkit2gtk::{SettingsExt, WebViewExt};
        // Off unless asked for, and without it a page can't use the microphone.
        if let Some(settings) = WebViewExt::settings(&view.inner()) {
            settings.set_enable_media_stream(true);
            settings.set_enable_mediasource(true);
        }
    })?;
    Ok(window)
}

/// Decides whether a window may go to an address. Harbour's own pages may; other sites open in the browser, since
/// sign-in pages such as Google's refuse to be shown inside an app.
fn navigated(app: &AppHandle, window: &str, url: &Url) -> bool {
    match url.scheme() {
        "harbour-app" => {
            let (app, window, url) = (app.clone(), window.to_string(), url.clone());
            // Later, as a window can't be changed while it is asking this.
            tauri::async_runtime::spawn(async move { page_sent(&app, &window, &url) });
            false
        }
        "about" | "blob" | "data" | "tauri" => true,
        "http" | "https" => {
            let home = server_url(app).is_some_and(|home| server::same_origin(url, &home));
            // The one kind of page from elsewhere that Harbour's own show inside them.
            let video = LINUX
                && matches!(url.host_str(), Some("www.youtube.com" | "www.youtube-nocookie.com"))
                && url.path().starts_with("/embed/");
            let frame = video || app.state::<State>().frames.load(Ordering::Relaxed);
            if home || frame || url.host_str() == Some("tauri.localhost") {
                return true;
            }
            open_outside(app, url);
            false
        }
        _ => {
            open_outside(app, url);
            false
        }
    }
}

/// What a page asks of the app. Any page can, so nothing here saves or changes anything by itself.
fn page_sent(app: &AppHandle, window: &str, url: &Url) {
    match url.host_str() {
        Some("frames") => app.state::<State>().frames.store(true, Ordering::Relaxed),
        Some("open") => {
            if let Some((_, to)) = url.query_pairs().find(|(k, _)| k == "url") {
                if let Ok(to) = Url::parse(&to) {
                    open_outside(app, &to);
                }
            }
        }
        Some("unreachable") if window == MAIN => show_own_page(app, "unreachable"),
        Some("unreachable") => {
            // Start again next time, once the main window has said what's wrong.
            close_capture(app);
            show_main(app);
        }
        Some("server") => ask_server(app),
        Some("quit") => app.exit(0),
        Some(done @ ("saved" | "close")) if window == CAPTURE => {
            if let Some(w) = app.get_webview_window(CAPTURE) {
                let _ = w.hide();
            }
            if done == "saved" {
                send(app, MAIN, "recall:refresh");
            }
        }
        _ => {}
    }
}

/// Hands a link to the default browser, mail or phone app. Nothing else, so a page can't open a file on the computer
/// or start an app through a link of its own.
fn open_outside(app: &AppHandle, url: &Url) {
    if matches!(url.scheme(), "http" | "https" | "mailto" | "tel") {
        let _ = app.opener().open_url(url.as_str(), None::<&str>);
    }
}

fn load(app: &AppHandle, url: Url) {
    if let Some(w) = app.get_webview_window(MAIN) {
        let _ = w.navigate(url);
    }
}

fn send(app: &AppHandle, label: &str, event: &str) {
    if let Some(w) = app.get_webview_window(label) {
        let _ = w.eval(format!("window.dispatchEvent(new Event('{event}'))"));
    }
}

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(MAIN) {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

/// The app's own page (ui/index.html), about the server's address.
fn show_own_page(app: &AppHandle, hash: &str) {
    let base = if cfg!(windows) { "http://tauri.localhost/index.html" } else { "tauri://localhost/index.html" };
    load(app, Url::parse(&format!("{base}#{hash}")).unwrap());
}

fn ask_server(app: &AppHandle) {
    show_own_page(app, "setup");
    show_main(app);
}

// --- Quick note and search -------------------------------------------------------------------------------------------

fn show_capture(app: &AppHandle) {
    let app = app.clone();
    // Not on the thread that heard of it: Windows can't make a web view while it is still handing over a message.
    std::thread::spawn(move || open_capture(&app));
}

fn open_capture(app: &AppHandle) {
    let Some(home) = server_url(app) else { return show_main(app) };
    let window = match app.get_webview_window(CAPTURE) {
        Some(w) => w,
        None => {
            let Ok(w) = window(app, CAPTURE) else { return };
            let _ = w.navigate(home.join("/capture").unwrap());
            w
        }
    };
    if !window.is_visible().unwrap_or(false) {
        place_capture(&window);
    }
    let _ = window.show();
    let _ = window.set_focus();
    send(app, CAPTURE, "recall:focus");
}

/// Upper middle of the screen the mouse is on.
fn place_capture(window: &WebviewWindow) {
    let mouse = window.cursor_position().unwrap_or_default();
    let under_mouse = window.monitor_from_point(mouse.x, mouse.y).ok().flatten();
    let Some(screen) = under_mouse.or_else(|| window.primary_monitor().ok().flatten()) else { return };
    let size = LogicalSize::new(560.0, 240.0).to_physical::<i32>(screen.scale_factor());
    let area = screen.work_area();
    let _ = window.set_position(PhysicalPosition::new(
        area.position.x + (area.size.width as i32 - size.width) / 2,
        area.position.y + (area.size.height as i32 - size.height) / 4,
    ));
}

fn close_capture(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(CAPTURE) {
        let _ = w.destroy();
    }
}

fn show_search(app: &AppHandle) {
    show_main(app);
    send(app, MAIN, "recall:search");
}

/// recall://capture, recall://search?q=… and recall://new, for launchers and the desktop's own shortcuts. They only
/// open windows, never save anything, since any web page can open a recall:// link.
fn open_link(app: &AppHandle, link: &str) {
    let Ok(url) = Url::parse(link) else { return show_main(app) };
    match url.host_str() {
        Some("capture") => show_capture(app),
        Some("search") => match (url.query_pairs().find(|(k, v)| k == "q" && !v.is_empty()), server_url(app)) {
            (Some((_, q)), Some(mut to)) => {
                to.query_pairs_mut().append_pair("q", &q);
                load(app, to);
                show_main(app);
            }
            _ => show_search(app),
        },
        Some("new") => {
            show_main(app);
            if let Some(w) = app.get_webview_window(MAIN) {
                let _ = w.eval("window.dispatchEvent(new KeyboardEvent('keydown', {code: 'KeyN', key: 'n', altKey: true}))");
            }
        }
        _ => show_main(app),
    }
}

/// The recall:// link the app was started with, if any.
fn link_in(args: &[String]) -> Option<&str> {
    args.iter().skip(1).map(String::as_str).find(|a| a.starts_with("recall://"))
}

/// Ctrl+Alt+N and Ctrl+Alt+K, as on the Mac. On Windows Ctrl+Alt is also AltGr, so where that types a letter (ń in
/// Polish), Shift is added rather than taking the letter away.
fn shortcut(letter: char) -> String {
    #[cfg(windows)]
    {
        use windows_sys::Win32::UI::Input::KeyboardAndMouse::{GetKeyboardLayout, ToUnicodeEx, VK_CONTROL, VK_MENU};
        let mut keys = [0u8; 256];
        keys[VK_CONTROL as usize] = 0x80;
        keys[VK_MENU as usize] = 0x80;
        let mut typed = [0u16; 8];
        // Flag 4 leaves the keyboard's own state alone.
        let types = unsafe {
            ToUnicodeEx(letter as u32, 0, keys.as_ptr(), typed.as_mut_ptr(), typed.len() as i32, 4, GetKeyboardLayout(0))
        };
        if types != 0 && typed[0] >= 0x20 {
            return format!("Ctrl+Alt+Shift+{letter}");
        }
    }
    format!("Ctrl+Alt+{letter}")
}

// --- Downloads -------------------------------------------------------------------------------------------------------

/// Takes only what comes from the Harbour server, including what its pages made themselves, and shows it once it's
/// there. The web view puts it in Downloads, under a new name if there's one like it.
fn downloaded(webview: Webview, event: DownloadEvent<'_>) -> bool {
    let app = webview.app_handle();
    match event {
        DownloadEvent::Requested { url, .. } => {
            let from = if url.scheme() == "blob" { Url::parse(url.path()).ok() } else { Some(url) };
            from.zip(server_url(app)).is_some_and(|(from, home)| server::same_origin(&from, &home))
        }
        DownloadEvent::Finished { path: Some(path), success: true, .. } => {
            let _ = app.opener().reveal_item_in_dir(path);
            true
        }
        _ => true,
    }
}

// --- The app's own page asks these. Pages from a server can't: Tauri answers only pages that come with the app. ------

#[derive(serde::Serialize)]
struct Address {
    address: String,
    saved: bool,
}

#[tauri::command]
fn server(app: AppHandle) -> Address {
    let url = server_url(&app);
    Address {
        saved: url.is_some(),
        address: url.map_or(server::SUGGESTED.into(), |u| u.as_str().trim_end_matches('/').into()),
    }
}

#[tauri::command]
fn connect(app: AppHandle, address: &str) -> Result<(), String> {
    let url = server::parse(address)
        .ok_or("That doesn’t look like a web address. It should be like https://my-computer.example.com")?;
    let folder = app.path().app_config_dir().map_err(|e| e.to_string())?;
    server::save(&folder, &url).map_err(|e| format!("The address couldn’t be saved: {e}"))?;
    app.state::<State>().server.lock().unwrap().replace(url.clone());
    app.state::<State>().frames.store(false, Ordering::Relaxed);
    close_capture(&app);
    load(&app, url);
    Ok(())
}

// --- Starting --------------------------------------------------------------------------------------------------------

fn make_tray(app: &AppHandle, capture_keys: Option<&str>, search_keys: Option<&str>) -> tauri::Result<()> {
    let menu = Menu::with_items(
        app,
        &[
            &MenuItem::with_id(app, "capture", "Quick Note", true, capture_keys)?,
            &MenuItem::with_id(app, "search", "Search", true, search_keys)?,
            &MenuItem::with_id(app, "open", "Open Harbour", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "server", "Server Address…", true, None::<&str>)?,
            &MenuItem::with_id(app, "quit", "Quit Harbour", true, None::<&str>)?,
        ],
    )?;
    TrayIconBuilder::with_id("harbour")
        .icon(app.default_window_icon().unwrap().clone())
        .tooltip("Harbour")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "capture" => show_capture(app),
            "search" => show_search(app),
            "open" => show_main(app),
            "server" => ask_server(app),
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                show_main(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}

/// Whether the desktop shows tray icons. GNOME doesn't without an extension, so there a closed window would leave the app
/// running with nothing to show for it.
fn has_tray() -> bool {
    #[cfg(target_os = "linux")]
    {
        let asked = zbus::blocking::Connection::session().and_then(|bus| {
            bus.call_method(
                Some("org.freedesktop.DBus"),
                "/org/freedesktop/DBus",
                Some("org.freedesktop.DBus"),
                "NameHasOwner",
                &"org.kde.StatusNotifierWatcher",
            )
        });
        asked.is_ok_and(|reply| reply.body().deserialize().unwrap_or(false))
    }
    #[cfg(not(target_os = "linux"))]
    true
}

fn main() {
    #[cfg(target_os = "linux")]
    if std::path::Path::new("/proc/driver/nvidia").exists() && std::env::var_os("WEBKIT_DISABLE_DMABUF_RENDERER").is_none() {
        // NVIDIA's driver and WebKitGTK's faster drawing often leave the window blank.
        std::env::set_var("WEBKIT_DISABLE_DMABUF_RENDERER", "1");
    }

    tauri::Builder::default()
        // First, so a second copy hands over what it was asked for and goes.
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            let app = app.clone();
            // Off this thread, as Windows won't let the web view be spoken to while the other copy waits for an answer.
            std::thread::spawn(move || match link_in(&args) {
                Some(link) => open_link(&app, link),
                None => show_main(&app),
            });
        }))
        .plugin(tauri_plugin_deep_link::init())
        // It would otherwise take the clicks on links to other sites, and pages from a server may not ask it anything.
        .plugin(tauri_plugin_opener::Builder::new().open_js_links_on_click(false).build())
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(
            tauri_plugin_window_state::Builder::new()
                .with_state_flags(StateFlags::SIZE | StateFlags::POSITION | StateFlags::MAXIMIZED)
                .with_denylist(&[CAPTURE])
                .build(),
        )
        .manage(State::default())
        .invoke_handler(tauri::generate_handler![server, connect])
        .setup(|app| {
            let app = app.handle();
            #[cfg(target_os = "linux")]
            if app.path().download_dir().is_err() {
                // Where the desktop hasn't said which folder is Downloads, files are saved in the current one.
                let folder = app.path().home_dir()?.join("Downloads");
                std::fs::create_dir_all(&folder)?;
                std::env::set_current_dir(folder)?;
            }
            *app.state::<State>().server.lock().unwrap() = server::saved(&app.path().app_config_dir()?);

            let main = window(app, MAIN)?;
            let _ = main.restore_state(StateFlags::SIZE | StateFlags::POSITION | StateFlags::MAXIMIZED);
            match server_url(app) {
                Some(home) => load(app, home),
                None => show_own_page(app, "setup"),
            }

            let (n, k) = (shortcut('N'), shortcut('K'));
            let keys = app.global_shortcut();
            // Another app may have one already; the menu then leaves it out.
            let press = |keys: &str, action: fn(&AppHandle)| {
                app.global_shortcut()
                    .on_shortcut(keys, move |app, _, event| {
                        if event.state() == ShortcutState::Pressed {
                            action(app);
                        }
                    })
                    .is_ok()
            };
            press(&n, show_capture);
            press(&k, show_search);
            let taken = |k: &str| keys.is_registered(k).then(|| k.to_string());
            make_tray(app, taken(&n).as_deref(), taken(&k).as_deref())?;

            let args: Vec<String> = std::env::args().collect();
            match link_in(&args) {
                Some(link) => open_link(app, link),
                None => show_main(app),
            }
            Ok(())
        })
        .on_window_event(|window, event| match event {
            WindowEvent::CloseRequested { api, .. } if window.label() == MAIN => {
                if has_tray() {
                    // Hidden, so the shortcuts and the page's state survive.
                    api.prevent_close();
                    let _ = window.hide();
                } else {
                    window.app_handle().exit(0);
                }
            }
            WindowEvent::Focused(false) if window.label() == CAPTURE => {
                let _ = window.hide();
            }
            _ => {}
        })
        .run(tauri::generate_context!())
        .expect("Harbour couldn't start");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_recall_links_are_taken_from_the_command_line() {
        let args = |a: &[&str]| a.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        assert_eq!(link_in(&args(&["harbour-desktop", "recall://capture"])), Some("recall://capture"));
        assert_eq!(link_in(&args(&["harbour-desktop", "--flag", "https://example.com"])), None);
        assert_eq!(link_in(&args(&["recall://capture"])), None);
    }
}
