//! The JAMNIK desktop shell. It finds JAMNIK Core, runs `jamnik serve` as a child process,
//! forwards allow-listed JSON-RPC calls from the webview over the child's stdio, and turns
//! Core notifications into window events. It holds no business rules (ADR 0011). The user's own
//! terminals are in `terminal` (ADR 0038).

mod terminal;

use std::collections::HashMap;
use std::path::PathBuf;
use std::process::Stdio;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;

use serde::Serialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager, State};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::process::{ChildStdin, Command};
use tokio::sync::{oneshot, Mutex};

/// The Core methods the webview may call. Mirrors `runtime.METHODS` in Core.
const METHODS: &[&str] = &[
    "initialize",
    "doctor",
    "projects.list",
    "projects.add",
    "projects.remove",
    "route",
    "compile",
    "tree.preview",
    "budget.propose",
    "runs.start",
    "runs.list",
    "runs.open",
    "runs.search",
    "runs.show",
    "runs.cancel",
    "runs.resume",
    "runs.reply",
    "runs.check",
    "runs.diff",
    "runs.take",
    "runs.drop",
    "trust.show",
    "trust.grant",
    "trust.revoke",
    "providers.list",
    "settings.get",
    "settings.set",
    "usage.report",
    "usage.insights",
    "usage.calls",
    "usage.limits",
    "usage.export",
    "attachments.add",
    "files.search",
    "skills.list",
    "extensions.list",
    "editor.list",
    "editor.open",
    "git.status",
    "git.diff",
    "git.stage",
    "git.unstage",
    "git.discard",
    "git.put_back",
    "git.stage_hunks",
    "git.propose",
    "git.commit",
    "git.log",
    "git.show",
    "git.branches",
    "git.switch",
    "git.worktrees",
    "git.fetch",
    "git.pull",
    "git.push",
    "pulls.state",
    "pulls.list",
    "pulls.show",
    "pulls.diff",
    "pulls.propose",
    "pulls.create",
    "pulls.comment",
    "pulls.review",
    "pulls.open",
    "memory.list",
    "memory.add",
    "memory.confirm",
    "memory.reject",
    "memory.forget",
    "memory.repin",
    "memory.events",
    "memory.revert",
];
/// A model-backed compile or a slow repository scan can take minutes; a stuck Core cannot
/// hold a call forever.
const CALL_TIMEOUT: Duration = Duration::from_secs(15 * 60);
const MAX_RESTARTS: u32 = 5;
/// Lines of Core's stderr kept to explain why it stopped.
const STDERR_LINES: usize = 20;
/// The exit code of a command-line usage error (Click and Typer use 2).
const USAGE_ERROR: i32 = 2;

#[derive(Clone, Serialize)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum CoreStatus {
    Starting {
        command: String,
    },
    Ready {
        command: String,
    },
    Missing {
        tried: Vec<String>,
    },
    /// The command exists but has no `serve`: an install from before the desktop app.
    Outdated {
        command: String,
    },
    Stopped {
        command: String,
        reason: String,
    },
}

#[derive(Serialize)]
pub struct CallError {
    code: i64,
    message: String,
}

impl CallError {
    fn shell(message: impl Into<String>) -> Self {
        // -32000 marks errors raised by the shell itself rather than by Core.
        Self {
            code: -32000,
            message: message.into(),
        }
    }
}

#[derive(Default)]
pub struct Core {
    stdin: Mutex<Option<ChildStdin>>,
    pending: Mutex<HashMap<u64, oneshot::Sender<Value>>>,
    next_id: AtomicU64,
    status: Mutex<Option<CoreStatus>>,
    restarts: AtomicU64,
    supervised: AtomicBool,
}

/// The user's login-shell PATH. A macOS app started from Finder inherits a minimal PATH,
/// which would hide git, uv, and the agent CLIs from Core and its runs.
async fn login_path() -> Option<String> {
    let shell = std::env::var("SHELL").unwrap_or_else(|_| "/bin/zsh".into());
    let out = Command::new(shell)
        .args(["-lc", "printf %s \"$PATH\""])
        .output()
        .await
        .ok()?;
    out.status
        .success()
        .then(|| String::from_utf8_lossy(&out.stdout).into_owned())
}

/// How to start Core: `JAMNIK_CORE` (a command line, e.g. `uv run --project ~/jamnik jamnik`),
/// then the Core bundled in the app, then the usual install locations, then whatever the login
/// shell finds. The bundled Core matches the app's version, so it comes before any install.
/// It starts isolated (`-I`), so `PYTHONPATH` and user site-packages cannot change it.
async fn resolve(path: Option<&str>, bundled: Option<PathBuf>) -> Result<Vec<String>, Vec<String>> {
    if let Ok(command) = std::env::var("JAMNIK_CORE") {
        let parts: Vec<String> = command.split_whitespace().map(String::from).collect();
        if !parts.is_empty() {
            return Ok(parts);
        }
    }
    if let Some(python) = bundled.filter(|p| p.is_file()) {
        return Ok(vec![
            python.to_string_lossy().into_owned(),
            "-I".into(),
            "-m".into(),
            "jamnik".into(),
        ]);
    }
    let home = std::env::var("HOME").map(PathBuf::from).unwrap_or_default();
    let mut tried = Vec::new();
    for candidate in [
        home.join(".local/bin/jamnik"),
        PathBuf::from("/opt/homebrew/bin/jamnik"),
        PathBuf::from("/usr/local/bin/jamnik"),
    ] {
        if candidate.is_file() {
            return Ok(vec![candidate.to_string_lossy().into_owned()]);
        }
        tried.push(candidate.to_string_lossy().into_owned());
    }
    if let Some(path) = path {
        for dir in path.split(':') {
            let candidate = PathBuf::from(dir).join("jamnik");
            if candidate.is_file() {
                return Ok(vec![candidate.to_string_lossy().into_owned()]);
            }
        }
        tried.push("jamnik on the login shell PATH".into());
    }
    Err(tried)
}

/// A path or command for display, with the home directory as `~`.
fn tildify(text: &str) -> String {
    match std::env::var("HOME") {
        Ok(home) if !home.is_empty() => text.replace(&home, "~"),
        _ => text.to_string(),
    }
}

async fn set_status(app: &AppHandle, core: &Core, status: CoreStatus) {
    *core.status.lock().await = Some(status.clone());
    let _ = app.emit("core://status", status);
}

/// Keep Core running: start it, and after it exits start it again with backoff, a few times.
async fn supervise(app: AppHandle, core: Arc<Core>) {
    if core.supervised.swap(true, Ordering::SeqCst) {
        return; // one supervisor at a time
    }
    while run_core(&app, &core).await {
        let restarts = core.restarts.fetch_add(1, Ordering::SeqCst);
        if restarts >= u64::from(MAX_RESTARTS) {
            break;
        }
        tokio::time::sleep(Duration::from_millis(500 * 2u64.pow(restarts as u32))).await;
    }
    core.supervised.store(false, Ordering::SeqCst);
}

/// Run Core once, routing its output until it exits. False when it could not start at all,
/// so retrying would not help.
async fn run_core(app: &AppHandle, core: &Core) -> bool {
    let path = login_path().await;
    let bundled = app
        .path()
        .resource_dir()
        .ok()
        .map(|dir| dir.join("core/python/bin/python3"));
    let command = match resolve(path.as_deref(), bundled).await {
        Ok(command) => command,
        Err(tried) => {
            let tried = tried.iter().map(|t| tildify(t)).collect();
            set_status(app, core, CoreStatus::Missing { tried }).await;
            return false;
        }
    };
    let shown = tildify(&command.join(" "));
    set_status(
        app,
        core,
        CoreStatus::Starting {
            command: shown.clone(),
        },
    )
    .await;
    let mut cmd = Command::new(&command[0]);
    cmd.args(&command[1..])
        .arg("serve")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true);
    if let Some(path) = &path {
        cmd.env("PATH", path);
    }
    let mut child = match cmd.spawn() {
        Ok(child) => child,
        Err(e) => {
            let reason = format!("could not start: {e}");
            set_status(
                app,
                core,
                CoreStatus::Stopped {
                    command: shown,
                    reason,
                },
            )
            .await;
            return false;
        }
    };
    let stdout = child.stdout.take().expect("stdout is piped");
    // Keep the end of Core's stderr to explain an exit, and pass it on for development logs.
    let stderr = child.stderr.take().expect("stderr is piped");
    let tail = Arc::new(Mutex::new(Vec::<String>::new()));
    let tail_writer = tail.clone();
    let stderr_task = tauri::async_runtime::spawn(async move {
        let mut lines = BufReader::new(stderr).lines();
        while let Ok(Some(line)) = lines.next_line().await {
            eprintln!("core: {line}");
            let mut tail = tail_writer.lock().await;
            tail.push(line);
            if tail.len() > STDERR_LINES {
                tail.remove(0);
            }
        }
    });
    *core.stdin.lock().await = child.stdin.take();
    set_status(
        app,
        core,
        CoreStatus::Ready {
            command: shown.clone(),
        },
    )
    .await;

    let mut answered = false;
    let mut lines = BufReader::new(stdout).lines();
    while let Ok(Some(line)) = lines.next_line().await {
        answered = true;
        let Ok(message) = serde_json::from_str::<Value>(&line) else {
            continue;
        };
        let id = message.get("id").and_then(Value::as_u64);
        match id {
            Some(id) if message.get("method").is_none() => {
                if let Some(reply) = core.pending.lock().await.remove(&id) {
                    let _ = reply.send(message);
                }
            }
            _ => {
                let _ = app.emit("core://notification", message);
            }
        }
    }

    // Core exited: fail what is waiting and report it.
    *core.stdin.lock().await = None;
    let exit = child.wait().await;
    let _ = stderr_task.await;
    for (_, reply) in core.pending.lock().await.drain() {
        let _ = reply.send(json!({"error": {"code": -32000, "message": "JAMNIK Core stopped"}}));
    }
    // A usage error before Core ever answered: this jamnik does not know `serve`.
    if !answered && matches!(&exit, Ok(s) if s.code() == Some(USAGE_ERROR)) {
        set_status(app, core, CoreStatus::Outdated { command: shown }).await;
        return false;
    }
    let mut reason = exit
        .map(|s| s.to_string())
        .unwrap_or_else(|e| e.to_string());
    if let Some(last) = tail.lock().await.last() {
        reason = format!("{reason}: {}", tildify(last));
    }
    set_status(
        app,
        core,
        CoreStatus::Stopped {
            command: shown,
            reason,
        },
    )
    .await;
    true
}

#[tauri::command]
async fn core_call(
    method: String,
    params: Option<Value>,
    core: State<'_, Arc<Core>>,
) -> Result<Value, CallError> {
    if !METHODS.contains(&method.as_str()) {
        return Err(CallError::shell(format!(
            "{method} is not a JAMNIK Core method"
        )));
    }
    let id = core.next_id.fetch_add(1, Ordering::SeqCst) + 1;
    let (tx, rx) = oneshot::channel();
    core.pending.lock().await.insert(id, tx);
    let request = json!({"jsonrpc": "2.0", "id": id, "method": method, "params": params.unwrap_or(json!({}))});
    {
        let mut stdin = core.stdin.lock().await;
        let Some(stdin) = stdin.as_mut() else {
            core.pending.lock().await.remove(&id);
            return Err(CallError::shell("JAMNIK Core is not running"));
        };
        let line = format!("{request}\n");
        if let Err(e) = stdin.write_all(line.as_bytes()).await {
            core.pending.lock().await.remove(&id);
            return Err(CallError::shell(format!(
                "could not reach JAMNIK Core: {e}"
            )));
        }
        let _ = stdin.flush().await;
    }
    let reply = match tokio::time::timeout(CALL_TIMEOUT, rx).await {
        Ok(Ok(reply)) => reply,
        Ok(Err(_)) => return Err(CallError::shell("JAMNIK Core stopped")),
        Err(_) => {
            core.pending.lock().await.remove(&id);
            return Err(CallError::shell(format!(
                "{method} took longer than 15 minutes"
            )));
        }
    };
    if let Some(error) = reply.get("error") {
        return Err(CallError {
            code: error.get("code").and_then(Value::as_i64).unwrap_or(-32603),
            message: error
                .get("message")
                .and_then(Value::as_str)
                .unwrap_or("error")
                .into(),
        });
    }
    Ok(reply.get("result").cloned().unwrap_or(Value::Null))
}

#[tauri::command]
async fn core_status(core: State<'_, Arc<Core>>) -> Result<Option<CoreStatus>, CallError> {
    Ok(core.status.lock().await.clone())
}

#[tauri::command]
async fn core_restart(app: AppHandle, core: State<'_, Arc<Core>>) -> Result<(), CallError> {
    core.restarts.store(0, Ordering::SeqCst);
    // A running Core exits when its stdin closes, and its supervisor starts it again.
    core.stdin.lock().await.take();
    tauri::async_runtime::spawn(supervise(app, core.inner().clone()));
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let core = Arc::new(Core::default());
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_window_state::Builder::default().build())
        .manage(core.clone())
        .manage(terminal::Terminals::default())
        .setup(move |app| {
            tauri::async_runtime::spawn(supervise(app.handle().clone(), core));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            core_call,
            core_status,
            core_restart,
            terminal::terminal_open,
            terminal::terminal_write,
            terminal::terminal_drawn,
            terminal::terminal_resize,
            terminal::terminal_busy,
            terminal::terminal_close
        ])
        .run(tauri::generate_context!())
        .expect("error while running the JAMNIK desktop app");
}
