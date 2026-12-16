//! Desktop shell: floating window, menu-bar indicator, global shortcuts, and the
//! lifetime of the local Python backend (started on launch, killed on quit).

use std::net::TcpListener;
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;

use serde::Serialize;
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    AppHandle, Emitter, Manager, RunEvent, State, WindowEvent,
};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

const TRAY_ID: &str = "main";
const WINDOW_LABEL: &str = "main";

#[derive(Clone, Serialize)]
struct BackendInfo {
    port: u16,
    token: String,
}

struct Backend {
    info: BackendInfo,
    child: Mutex<Option<Child>>,
    error: Option<String>,
}

/// Port and per-launch token for the UI's WebSocket connection.
#[tauri::command]
fn backend_info(state: State<'_, Backend>) -> Result<BackendInfo, String> {
    match &state.error {
        Some(err) => Err(err.clone()),
        None => Ok(state.info.clone()),
    }
}

/// Shows "● REC" next to the menu-bar icon whenever capture is running.
#[tauri::command]
fn set_capture_indicator(app: AppHandle, active: bool) -> Result<(), String> {
    if let Some(tray) = app.tray_by_id(TRAY_ID) {
        let title: Option<&str> = if active { Some("● REC") } else { None };
        tray.set_title(title).map_err(|e| e.to_string())?;
        let tip = if active {
            "Interview Coach: capturing"
        } else {
            "Interview Coach: not capturing"
        };
        tray.set_tooltip(Some(tip)).map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn new_token() -> String {
    format!(
        "{}{}",
        uuid::Uuid::new_v4().simple(),
        uuid::Uuid::new_v4().simple()
    )
}

fn free_loopback_port() -> std::io::Result<u16> {
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    Ok(listener.local_addr()?.port())
}

/// The frozen backend inside a packaged app:
/// Interview Coach.app/Contents/Resources/backend/interview-coach-backend
fn bundled_backend() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let bin = exe
        .parent()? // Contents/MacOS
        .parent()? // Contents
        .join("Resources/backend/interview-coach-backend");
    bin.is_file().then_some(bin)
}

/// Packaged app: the bundled backend binary. Development layout:
/// <repo>/backend/.venv/bin/python -m app (IC_BACKEND_PYTHON overrides the interpreter).
fn backend_command() -> Result<Command, String> {
    if std::env::var_os("IC_BACKEND_PYTHON").is_none() {
        if let Some(bin) = bundled_backend() {
            let mut cmd = Command::new(&bin);
            if let Some(dir) = bin.parent() {
                cmd.current_dir(dir);
            }
            return Ok(cmd);
        }
    }
    let backend_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../backend");
    let python = std::env::var_os("IC_BACKEND_PYTHON")
        .map(PathBuf::from)
        .unwrap_or_else(|| backend_dir.join(".venv/bin/python"));
    if !python.exists() {
        return Err(format!(
            "Backend Python not found at {}. Run scripts/setup-dev.sh first.",
            python.display()
        ));
    }
    let mut cmd = Command::new(python);
    cmd.args(["-m", "app"]).current_dir(&backend_dir);
    Ok(cmd)
}

fn start_backend() -> Backend {
    let token = new_token();
    let port = match free_loopback_port() {
        Ok(p) => p,
        Err(e) => {
            return Backend {
                info: BackendInfo { port: 0, token },
                child: Mutex::new(None),
                error: Some(format!("No free local port: {e}")),
            }
        }
    };
    let info = BackendInfo {
        port,
        token: token.clone(),
    };
    let spawned = backend_command().and_then(|mut cmd| {
        cmd.env("IC_TOKEN", &token)
            .env("IC_PORT", port.to_string())
            .env("IC_PARENT_PID", std::process::id().to_string())
            .spawn()
            .map_err(|e| format!("Could not start backend: {e}"))
    });
    match spawned {
        Ok(child) => Backend {
            info,
            child: Mutex::new(Some(child)),
            error: None,
        },
        Err(err) => Backend {
            info,
            child: Mutex::new(None),
            error: Some(err),
        },
    }
}

fn stop_backend(app: &AppHandle) {
    if let Some(state) = app.try_state::<Backend>() {
        if let Ok(mut guard) = state.child.lock() {
            if let Some(mut child) = guard.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

fn toggle_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(WINDOW_LABEL) {
        if window.is_visible().unwrap_or(false) {
            let _ = window.hide();
        } else {
            let _ = window.show();
            let _ = window.set_focus();
        }
    }
}

pub fn run() {
    let backend = start_backend();

    tauri::Builder::default()
        .manage(backend)
        .invoke_handler(tauri::generate_handler![
            backend_info,
            set_capture_indicator
        ])
        .setup(|app| {
            // Menu-bar icon: always present while the app runs, shows capture state.
            let toggle_item =
                MenuItem::with_id(app, "toggle-window", "Show / Hide", true, None::<&str>)?;
            let quit_item =
                MenuItem::with_id(app, "quit", "Quit Interview Coach", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&toggle_item, &quit_item])?;
            let icon = app
                .default_window_icon()
                .cloned()
                .ok_or("missing app icon")?;
            TrayIconBuilder::with_id(TRAY_ID)
                .icon(icon)
                .tooltip("Interview Coach: not capturing")
                .menu(&menu)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "toggle-window" => toggle_window(app),
                    "quit" => app.exit(0),
                    _ => {}
                })
                .build(app)?;

            // Global shortcuts: Cmd+Shift+Space start/pause/resume, Cmd+Shift+X stop,
            // Cmd+Shift+H show/hide the window, Cmd+Shift+2 answer a selected screen area.
            let toggle = Shortcut::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::Space);
            let stop = Shortcut::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyX);
            let show = Shortcut::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyH);
            let solve = Shortcut::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::Digit2);
            let (t, s, h, v) = (toggle, stop, show, solve);
            app.handle().plugin(
                tauri_plugin_global_shortcut::Builder::new()
                    .with_handler(move |app, shortcut, event| {
                        if event.state() != ShortcutState::Pressed {
                            return;
                        }
                        if shortcut == &t {
                            let _ = app.emit("shortcut", "toggle");
                        } else if shortcut == &s {
                            let _ = app.emit("shortcut", "stop");
                        } else if shortcut == &h {
                            toggle_window(app);
                        } else if shortcut == &v {
                            let _ = app.emit("shortcut", "solve");
                        }
                    })
                    .build(),
            )?;
            let shortcuts = app.global_shortcut();
            for sc in [toggle, stop, show, solve] {
                // Another app may already own a combination; keep running without it.
                if let Err(e) = shortcuts.register(sc) {
                    eprintln!("interview-coach: shortcut {sc:?} unavailable: {e}");
                }
            }
            Ok(())
        })
        // The close button hides the window to the menu bar; Quit (menu or Cmd+Q) exits.
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == WINDOW_LABEL {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("failed to build Interview Coach")
        .run(|app, event| match event {
            RunEvent::Exit => stop_backend(app),
            // Clicking the Dock icon brings a hidden window back.
            #[cfg(target_os = "macos")]
            RunEvent::Reopen { .. } => {
                if let Some(window) = app.get_webview_window(WINDOW_LABEL) {
                    let _ = window.show();
                    let _ = window.set_focus();
                }
            }
            _ => {}
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tokens_are_long_unique_hex() {
        let a = new_token();
        let b = new_token();
        assert_eq!(a.len(), 64);
        assert!(a.chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(a, b);
    }

    #[test]
    fn picks_a_usable_loopback_port() {
        let port = free_loopback_port().expect("port");
        assert!(port >= 1024);
        TcpListener::bind(("127.0.0.1", port)).expect("port should be free again");
    }
}
