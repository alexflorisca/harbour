//! The Harbour server this app shows, chosen on first launch and changeable from the menu.

use std::{fs, io, path::Path};
use tauri::Url;

const FILE: &str = "server.txt";

/// What the box starts with on first launch: the address this copy was built for, if any.
pub const SUGGESTED: &str = match option_env!("HARBOUR_SERVER_URL") {
    Some(url) if !url.is_empty() => url,
    _ => "http://localhost:8000",
};

pub fn saved(folder: &Path) -> Option<Url> {
    parse(&fs::read_to_string(folder.join(FILE)).ok()?)
}

pub fn save(folder: &Path, url: &Url) -> io::Result<()> {
    fs::create_dir_all(folder)?;
    fs::write(folder.join(FILE), url.as_str())
}

/// Reads an address as people type it, keeping only which server it is. One without http:// or https:// is taken as
/// https, unless it's this computer or a bare number, which rarely have a certificate.
pub fn parse(typed: &str) -> Option<Url> {
    let typed = typed.trim();
    let url = if typed.contains("://") {
        Url::parse(typed).ok()?
    } else {
        let https = Url::parse(&format!("https://{typed}")).ok()?;
        match https.host()? {
            url::Host::Domain(name) if name != "localhost" => https,
            _ => Url::parse(&format!("http://{typed}")).ok()?,
        }
    };
    if !matches!(url.scheme(), "http" | "https") {
        return None;
    }
    url.host_str()?;
    Url::parse(&url.origin().ascii_serialization()).ok()
}

pub fn same_origin(a: &Url, b: &Url) -> bool {
    a.origin() == b.origin()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(typed: &str) -> Option<String> {
        parse(typed).map(|u| u.to_string())
    }

    #[test]
    fn reads_addresses_as_people_type_them() {
        for (typed, url) in [
            ("https://home.example.ts.net", "https://home.example.ts.net/"),
            ("  https://home.example.ts.net/  ", "https://home.example.ts.net/"),
            ("home.example.ts.net", "https://home.example.ts.net/"),
            ("https://home.example.ts.net/tasks?x=1#y", "https://home.example.ts.net/"),
            ("https://home.example.ts.net:8443", "https://home.example.ts.net:8443/"),
            ("localhost:8000", "http://localhost:8000/"),
            ("http://localhost:8000", "http://localhost:8000/"),
            ("192.168.1.20:8000", "http://192.168.1.20:8000/"),
            ("[::1]:8000", "http://[::1]:8000/"),
            ("nas:8000", "https://nas:8000/"),
            ("https://me:secret@home.example.com", "https://home.example.com/"),
        ] {
            assert_eq!(read(typed).as_deref(), Some(url), "{typed}");
        }
    }

    #[test]
    fn refuses_what_is_not_a_web_address() {
        for typed in ["", "   ", "my server", "file:///etc/passwd", "javascript://x/%0aalert(1)", "ftp://example.com", "https://"] {
            assert_eq!(read(typed), None, "{typed}");
        }
    }

    #[test]
    fn remembers_the_address() {
        let folder = std::env::temp_dir().join(format!("harbour-test-{}", std::process::id()));
        assert_eq!(saved(&folder), None);
        let url = parse("home.example.ts.net").unwrap();
        save(&folder, &url).unwrap();
        assert_eq!(saved(&folder), Some(url));
        fs::remove_dir_all(folder).unwrap();
    }
}
