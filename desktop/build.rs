fn main() {
    println!("cargo:rerun-if-env-changed=HARBOUR_SERVER_URL");
    tauri_build::build()
}
