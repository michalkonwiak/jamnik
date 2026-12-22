//! Terminals for the user: a login shell on a pseudo-terminal, shown in the window (ADR 0038).
//! It is the one part of the shell that runs what is typed. Nothing in JAMNIK Core and no agent
//! can reach it.

use std::collections::HashMap;
use std::io::{Read, Write};
use std::path::Path;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};

use portable_pty::{native_pty_system, ChildKiller, CommandBuilder, MasterPty, PtySize};
use tauri::ipc::{Channel, Response};
use tauri::State;

/// Output sent to the window and not drawn yet. Past this the program waits, as it does for a
/// slow terminal, so `yes` cannot fill the memory.
const AHEAD: usize = 512 * 1024;

fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Bytes on their way to the window.
#[derive(Default)]
struct Flow {
    ahead: Mutex<usize>,
    drawn: Condvar,
}

struct Terminal {
    master: Box<dyn MasterPty + Send>,
    /// Apart from the rest: a program that does not read holds up whoever writes to it.
    writer: Arc<Mutex<Box<dyn Write + Send>>>,
    killer: Box<dyn ChildKiller + Send + Sync>,
    shell: Option<u32>,
    flow: Arc<Flow>,
}

#[derive(Default)]
pub struct Terminals {
    open: Arc<Mutex<HashMap<u32, Terminal>>>,
    next_id: AtomicU32,
}

fn size(cols: u16, rows: u16) -> PtySize {
    PtySize {
        cols: cols.max(2),
        rows: rows.max(1),
        ..PtySize::default()
    }
}

impl Terminals {
    /// Starts `program` in `cwd`. `output` gets what it prints, `ended` runs once after it is gone.
    fn start(
        &self,
        program: &[String],
        cwd: &str,
        at: PtySize,
        output: impl Fn(Vec<u8>) -> bool + Send + 'static,
        ended: impl FnOnce(u32) + Send + 'static,
    ) -> Result<u32, String> {
        if !Path::new(cwd).is_dir() {
            return Err(format!("{cwd} is not a folder any more"));
        }
        let pair = native_pty_system().openpty(at).map_err(text)?;
        let mut command = CommandBuilder::new(&program[0]);
        command.args(&program[1..]);
        command.cwd(cwd);
        command.env("TERM", "xterm-256color");
        command.env("COLORTERM", "truecolor");
        command.env("TERM_PROGRAM", "JAMNIK");
        // An app started from Finder has no locale, and a shell without one garbles letters.
        if ["LC_ALL", "LC_CTYPE", "LANG"]
            .iter()
            .all(|name| std::env::var_os(name).is_none())
        {
            command.env("LC_CTYPE", "UTF-8");
        }
        let mut reader = pair.master.try_clone_reader().map_err(text)?;
        let writer = Arc::new(Mutex::new(pair.master.take_writer().map_err(text)?));
        let mut child = pair.slave.spawn_command(command).map_err(text)?;
        drop(pair.slave);

        let id = self.next_id.fetch_add(1, Ordering::SeqCst) + 1;
        let flow = Arc::new(Flow::default());
        lock(&self.open).insert(
            id,
            Terminal {
                master: pair.master,
                writer,
                killer: child.clone_killer(),
                shell: child.process_id(),
                flow: flow.clone(),
            },
        );
        std::thread::spawn(move || {
            let mut buffer = [0u8; 16 * 1024];
            while let Ok(n @ 1..) = reader.read(&mut buffer) {
                let mut ahead = lock(&flow.ahead);
                while *ahead > AHEAD {
                    ahead = flow
                        .drawn
                        .wait(ahead)
                        .unwrap_or_else(PoisonError::into_inner);
                }
                *ahead += n;
                drop(ahead);
                if !output(buffer[..n].to_vec()) {
                    break;
                }
            }
        });
        // A program left in the background keeps the output open, so the shell's own end counts.
        let open = self.open.clone();
        std::thread::spawn(move || {
            let code = child.wait().map_or(1, |status| status.exit_code());
            if let Some(gone) = lock(&open).remove(&id) {
                gone.flow.release();
            }
            ended(code);
        });
        Ok(id)
    }

    fn with<T>(&self, id: u32, act: impl FnOnce(&mut Terminal) -> T) -> Option<T> {
        lock(&self.open).get_mut(&id).map(act)
    }

    fn write(&self, id: u32, data: &str) -> Result<(), String> {
        let Some(writer) = self.with(id, |t| t.writer.clone()) else {
            return Ok(()); // typed while the shell was ending
        };
        let written = lock(&writer).write_all(data.as_bytes());
        written.map_err(text)
    }

    /// Whether something other than the shell itself is in the foreground.
    fn busy(&self, id: u32) -> bool {
        self.with(id, |t| match (t.master.process_group_leader(), t.shell) {
            (Some(front), Some(shell)) => u32::try_from(front) != Ok(shell),
            _ => false,
        })
        .unwrap_or(false)
    }

    fn close(&self, id: u32) {
        self.with(id, |t| {
            let _ = t.killer.kill();
            t.flow.release();
        });
    }
}

impl Flow {
    fn draw(&self, bytes: usize) {
        let mut ahead = lock(&self.ahead);
        *ahead = ahead.saturating_sub(bytes);
        self.drawn.notify_all();
    }

    fn release(&self) {
        self.draw(usize::MAX);
    }
}

fn text(e: impl std::fmt::Display) -> String {
    e.to_string()
}

#[tauri::command(async)]
pub fn terminal_open(
    cwd: String,
    cols: u16,
    rows: u16,
    output: Channel<Response>,
    ended: Channel<u32>,
    terminals: State<'_, Terminals>,
) -> Result<u32, String> {
    let shell = std::env::var("SHELL").unwrap_or_else(|_| "/bin/zsh".into());
    terminals.start(
        &[shell, "-l".into()],
        &cwd,
        size(cols, rows),
        move |bytes| output.send(Response::new(bytes)).is_ok(),
        move |code| {
            let _ = ended.send(code);
        },
    )
}

#[tauri::command(async)]
pub fn terminal_write(
    id: u32,
    data: String,
    terminals: State<'_, Terminals>,
) -> Result<(), String> {
    terminals.write(id, &data)
}

/// The window has drawn this many bytes.
#[tauri::command(async)]
pub fn terminal_drawn(id: u32, bytes: usize, terminals: State<'_, Terminals>) {
    terminals.with(id, |t| t.flow.draw(bytes));
}

#[tauri::command(async)]
pub fn terminal_resize(id: u32, cols: u16, rows: u16, terminals: State<'_, Terminals>) {
    terminals.with(id, |t| t.master.resize(size(cols, rows)));
}

#[tauri::command(async)]
pub fn terminal_busy(id: u32, terminals: State<'_, Terminals>) -> bool {
    terminals.busy(id)
}

#[tauri::command(async)]
pub fn terminal_close(id: u32, terminals: State<'_, Terminals>) {
    terminals.close(id);
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc::{channel, Receiver};
    use std::time::{Duration, Instant};

    struct Shown {
        id: u32,
        output: Receiver<Vec<u8>>,
        ended: Receiver<u32>,
    }

    fn start(terminals: &Terminals) -> Shown {
        let (send, output) = channel();
        let (end, ended) = channel();
        let shell = ["/bin/sh".to_string()];
        let id = terminals
            .start(
                &shell,
                "/usr",
                size(80, 24),
                move |b| send.send(b).is_ok(),
                move |code| {
                    let _ = end.send(code);
                },
            )
            .expect("a shell starts");
        Shown { id, output, ended }
    }

    fn until(shown: &Shown, wanted: &str) -> String {
        let mut seen = String::new();
        while !seen.contains(wanted) {
            let bytes = shown
                .output
                .recv_timeout(Duration::from_secs(10))
                .unwrap_or_else(|_| panic!("no {wanted:?} in {seen:?}"));
            seen.push_str(&String::from_utf8_lossy(&bytes));
        }
        seen
    }

    fn eventually(what: &str, check: impl Fn() -> bool) {
        let start = Instant::now();
        while !check() {
            assert!(start.elapsed() < Duration::from_secs(10), "{what}");
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    #[test]
    fn a_shell_runs_what_is_typed_in_its_folder_and_size() {
        let terminals = Terminals::default();
        let shown = start(&terminals);
        terminals
            .write(shown.id, "echo at:$PWD; stty size\n")
            .unwrap();
        until(&shown, "at:/usr");
        until(&shown, "24 80");
        terminals.write(shown.id, "exit 3\n").unwrap();
        assert_eq!(shown.ended.recv_timeout(Duration::from_secs(10)), Ok(3));
    }

    #[test]
    fn a_running_program_is_noticed_and_ends_with_the_terminal() {
        let terminals = Terminals::default();
        let shown = start(&terminals);
        terminals.write(shown.id, "echo ready\n").unwrap();
        until(&shown, "ready\r\n");
        eventually("the shell waits", || !terminals.busy(shown.id));
        terminals.write(shown.id, "sleep 613\n").unwrap();
        eventually("sleep is in front", || terminals.busy(shown.id));
        terminals.close(shown.id);
        assert!(shown.ended.recv_timeout(Duration::from_secs(10)).is_ok());
        assert!(!terminals.busy(shown.id));
        let left = || {
            let found = std::process::Command::new("pgrep")
                .args(["-f", "^sleep 613"])
                .output();
            found.is_ok_and(|out| !out.stdout.is_empty())
        };
        eventually("sleep ends too", || !left());
    }

    #[test]
    fn a_program_waits_for_the_window_to_draw() {
        let terminals = Terminals::default();
        let shown = start(&terminals);
        terminals.write(shown.id, "yes\n").unwrap();
        std::thread::sleep(Duration::from_millis(700));
        let sent: usize = shown.output.try_iter().map(|b| b.len()).sum();
        assert!(sent <= AHEAD + 16 * 1024, "{sent} bytes were not held back");
        terminals.with(shown.id, |t| t.flow.draw(sent));
        assert!(shown.output.recv_timeout(Duration::from_secs(5)).is_ok());
        terminals.close(shown.id);
        assert!(shown.ended.recv_timeout(Duration::from_secs(10)).is_ok());
    }

    #[test]
    fn a_long_paste_and_its_echo_do_not_wait_for_each_other() {
        let terminals = Arc::new(Terminals::default());
        let shown = start(&terminals);
        terminals.write(shown.id, "stty -icanon; cat\n").unwrap();
        let (typing, id) = (terminals.clone(), shown.id);
        let paste = std::thread::spawn(move || typing.write(id, &"x\n".repeat(400_000)));
        let mut seen = 0;
        while seen < 1_000_000 {
            let bytes = shown.output.recv_timeout(Duration::from_secs(10)).unwrap();
            seen += bytes.len();
            terminals.with(shown.id, |t| t.flow.draw(bytes.len()));
        }
        while !paste.is_finished() {
            if let Ok(bytes) = shown.output.recv_timeout(Duration::from_millis(50)) {
                terminals.with(shown.id, |t| t.flow.draw(bytes.len()));
            }
        }
        assert_eq!(paste.join().unwrap(), Ok(()));
        terminals.close(shown.id);
    }

    #[test]
    fn a_folder_that_is_gone_is_named() {
        let gone = Terminals::default().start(
            &["/bin/sh".to_string()],
            "/nowhere/run-1",
            size(80, 24),
            |_| true,
            |_| {},
        );
        assert_eq!(gone, Err("/nowhere/run-1 is not a folder any more".into()));
    }
}
