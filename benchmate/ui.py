"""The window: tasks on the left, the conversation on the right, and an approval panel."""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from . import windows
from .brain import HELP, Brain, Question
from .config import Config, data_dir
from .settings import SettingsWindow
from .tools import ToolError, printable

GREY = "#6b6b6b"
HOME = 0


class Window:
    def __init__(self, root: tk.Tk, config: Config):
        self.root = root
        self.config = config
        self.events: queue.Queue = queue.Queue()
        self.shown = HOME
        self.texts: dict[int, list[tuple[str, str]]] = {HOME: []}
        self.streamed: dict[int, str] = {}
        self.questions: list[Question] = []
        self.toast: tk.Toplevel | None = None
        self._layout()
        self.hotkey_ok = self._start_hotkey()
        self._add(HOME, HELP + "\n", "")
        self.brain = Brain(config, self._emit)
        self.brain.start()
        root.protocol("WM_DELETE_WINDOW", self.hide if self.hotkey_ok else self.quit)
        root.bind("<Escape>", lambda _: self.hide() if self.hotkey_ok else None)
        self._refresh_tasks()
        self._pump()
        self.entry.focus_set()

    def _emit(self, kind: str, task_id: int, value) -> None:
        """Called from worker threads. Tk is not thread-safe, so this only queues."""
        self.events.put((kind, task_id, value))

    # Layout

    def _layout(self) -> None:
        self.root.title("Benchmate")
        self.root.geometry("900x600")
        self.root.minsize(640, 420)
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(1, weight=1)

        bar = ttk.Frame(self.root)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=(10, 0))
        for label, command in (
            ("It works", self._it_works), ("What changed?", lambda: self._send("what changed")),
            ("Briefing", lambda: self._send("briefing")),
        ):
            ttk.Button(bar, text=label, command=command).pack(side="left", padx=(0, 6))
        self.record = ttk.Button(bar, text="Record board", command=self._toggle_serial)
        self.record.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Quit", command=self.quit).pack(side="right")
        ttk.Button(bar, text="Settings", command=self._settings).pack(side="right", padx=(0, 6))

        side = ttk.Frame(self.root)
        side.grid(row=1, column=0, rowspan=3, sticky="ns", padx=(12, 0), pady=10)
        side.rowconfigure(0, weight=1)
        self.list = tk.Listbox(
            side, width=26, font=("Segoe UI", 10), relief="flat", activestyle="none",
            exportselection=False, highlightthickness=0,
        )
        self.list.grid(row=0, column=0, sticky="ns")
        self.list.bind("<<ListboxSelect>>", self._select)
        ttk.Button(side, text="New task", command=lambda: self._show(HOME)).grid(
            row=1, column=0, sticky="ew", pady=(6, 0)
        )

        body = ttk.Frame(self.root)
        body.grid(row=1, column=1, sticky="nsew", padx=12, pady=(10, 6))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.output = tk.Text(
            body, wrap="word", state="disabled", font=("Segoe UI", 10), relief="flat", padx=12,
            pady=10, spacing3=3, tabs="200p",
        )
        scroll = ttk.Scrollbar(body, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        self.output.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.output.tag_configure("user", font=("Segoe UI", 10, "bold"), spacing1=12)
        self.output.tag_configure("step", foreground=GREY, font=("Segoe UI", 9))
        self.output.tag_configure("error", foreground="#a32a1c")
        self.output.tag_configure("notice", foreground="#8a5a00")

        self._approval_panel()

        row = ttk.Frame(self.root)
        row.grid(row=3, column=1, sticky="ew", padx=12, pady=(0, 10))
        row.columnconfigure(0, weight=1)
        self.entry = ttk.Entry(row, font=("Segoe UI", 11))
        self.entry.grid(row=0, column=0, sticky="ew", ipady=4)
        self.entry.bind("<Return>", lambda _: self._send_typed())
        self.action = ttk.Button(row, text="Send", command=self._send_or_stop)
        self.action.grid(row=0, column=1, padx=(6, 0))
        self.save = ttk.Button(row, text="Save as routine", command=self._save_routine)
        self.save.grid(row=0, column=2, padx=(6, 0))
        self.status = ttk.Label(row, foreground=GREY)
        self.status.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

    def _approval_panel(self) -> None:
        self.panel = ttk.LabelFrame(self.root, text="Needs your approval", padding=8)
        self.panel.columnconfigure(0, weight=1)
        self.panel_title = ttk.Label(self.panel, font=("Segoe UI", 10, "bold"))
        self.panel_title.grid(row=0, column=0, columnspan=2, sticky="w")
        self.panel_detail = tk.Text(
            self.panel, height=7, wrap="char", font=("Consolas", 9), relief="flat"
        )
        scroll = ttk.Scrollbar(self.panel, command=self.panel_detail.yview)
        self.panel_detail.configure(yscrollcommand=scroll.set)
        self.panel_detail.grid(row=1, column=0, sticky="ew", pady=6)
        scroll.grid(row=1, column=1, sticky="ns", pady=6)
        buttons = ttk.Frame(self.panel)
        buttons.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.always = tk.BooleanVar()
        self.always_box = ttk.Checkbutton(
            buttons, text="Always allow this one", variable=self.always, takefocus=False
        )
        # Mouse only: a key pressed while typing must never approve something.
        self.approve_button = ttk.Button(
            buttons, text="Approve", takefocus=False, command=lambda: self._answer(True)
        )
        self.approve_button.pack(side="right")
        self.decline_button = ttk.Button(
            buttons, text="Decline", takefocus=False, command=lambda: self._answer(False)
        )
        self.decline_button.pack(side="right", padx=(0, 6))

    def _start_hotkey(self) -> bool:
        try:
            windows.listen_for_hotkey(
                self.config.hotkey, lambda: self._emit("toggle", HOME, None)
            )
        except (OSError, ValueError) as error:
            self._add(HOME, f"Hotkey is off: {error}\n", "error")
            return False
        self._add(HOME, f"Press {self.config.hotkey} to show or hide this window.\n", "step")
        return True

    # Events from the brain

    def _pump(self) -> None:
        try:
            while True:
                kind, task_id, value = self.events.get_nowait()
                getattr(self, f"_on_{kind}")(task_id, value)
        except queue.Empty:
            pass
        self.root.after(50, self._pump)

    def _on_toggle(self, *_) -> None:
        if self.root.state() == "withdrawn" or self.root.focus_displayof() is None:
            self.show()
        else:
            self.hide()

    def _on_busy(self, task_id: int, text: str) -> None:
        self.texts.setdefault(task_id, [])
        self._add(task_id, text + "\n", "user")
        self._refresh_tasks()

    def _on_text(self, task_id: int, piece: str) -> None:
        self.streamed[task_id] = self.streamed.get(task_id, "") + piece
        self._add(task_id, piece, "")

    def _end_stream(self, task_id: int) -> str:
        text = self.streamed.pop(task_id, "")
        if text and not text.endswith("\n"):
            self._add(task_id, "\n", "")
        return text

    def _on_step(self, task_id: int, text: str) -> None:
        self._end_stream(task_id)
        self._add(task_id, printable(text) + "\n", "step")

    def _on_reply(self, task_id: int, text: str) -> None:
        if self._end_stream(task_id).strip() != text.strip():
            self._add(task_id, text + "\n", "")

    def _on_error(self, task_id: int, text: str) -> None:
        self._end_stream(task_id)
        self._add(task_id, text + "\n", "error")

    def _on_idle(self, *_) -> None:
        self._refresh_tasks()

    def _on_status(self, _, text: str) -> None:
        self.status.configure(text=text)

    def _on_notice(self, _, text: str) -> None:
        self._add(HOME, text + "\n", "notice")
        self._pop_up(text)

    def _on_approval(self, _, question: Question) -> None:
        self.questions.append(question)
        self._show_question()
        self.show()

    def _on_withdraw(self, _, question: Question) -> None:
        if question in self.questions:
            self.questions.remove(question)
        self._show_question()

    def _show_question(self) -> None:
        if not self.questions:
            self.panel.grid_remove()
            return
        question = self.questions[0]
        waiting = f" ({len(self.questions)} waiting)" if len(self.questions) > 1 else ""
        self.panel_title.configure(text=question.request.title + waiting)
        self.panel_detail.configure(state="normal")
        self.panel_detail.delete("1.0", "end")
        self.panel_detail.insert("1.0", printable(question.request.detail))
        self.panel_detail.configure(state="disabled")
        self.always.set(False)
        if question.request.remember:
            self.always_box.pack(side="left")
        else:
            self.always_box.pack_forget()
        self.panel.grid(row=2, column=1, sticky="ew", padx=12, pady=(0, 6))
        if question.task_id in self.brain.tasks:
            self._show(question.task_id)

    def _answer(self, approved: bool) -> None:
        if self.questions:
            self.questions.pop(0).answer(approved, self.always.get())
            self._show_question()

    # Things the user does

    def _send_typed(self) -> None:
        text = self.entry.get().strip()
        task = self.brain.tasks.get(self.shown)
        if text and not (task and task.busy):
            self.entry.delete(0, "end")
            self._send(text, self.shown)

    def _send(self, text: str, task_id: int = HOME) -> None:
        task = self.brain.submit(text, task_id or None)
        self.texts.setdefault(task.id, [])
        self._show(task.id)

    def _send_or_stop(self) -> None:
        task = self.brain.tasks.get(self.shown)
        if task and task.busy:
            self.brain.stop(task.id)
            self.action.configure(text="Stopping", state="disabled")
        else:
            self._send_typed()

    def _it_works(self) -> None:
        note = simpledialog.askstring(
            "It works", "What works? (optional, for example: motors spin, after new power cable)",
            parent=self.root,
        )
        if note is not None:
            self._send(f"it works, {note}" if note.strip() else "it works")

    def _toggle_serial(self) -> None:
        """Opening a port can take a second, so it happens off the window's thread."""
        def work():
            try:
                recording = self.brain.serial.running
                text = self.brain.serial.stop() if recording else self.brain.start_serial()
                self._emit("notice", HOME, text)
            except (ToolError, OSError) as error:
                self._emit("notice", HOME, str(error))
        threading.Thread(target=work, daemon=True).start()

    def _save_routine(self) -> None:
        task = self.brain.tasks.get(self.shown)
        if not task or task.busy or not task.steps:
            messagebox.showinfo(
                "Save as routine",
                "Open a finished task that did something repeatable, such as opening programs, "
                "tidying a folder or checking email.", parent=self.root,
            )
            return
        steps = "\n".join(
            f"- {name.replace('_', ' ')} {', '.join(map(str, given.values()))}"
            for name, given in task.steps
        )
        name = simpledialog.askstring(
            "Save as routine",
            f"This will repeat, without AI and without asking again:\n\n{printable(steps)}\n\n"
            "Name it:", parent=self.root,
        )
        if name:
            self._add(task.id, self.brain.save_routine(name, task.steps) + "\n", "step")

    def _settings(self) -> None:
        if any(t.busy for t in self.brain.tasks.values()):
            messagebox.showinfo("Settings", "Wait for running tasks to finish.", parent=self.root)
            return
        SettingsWindow(self.root, self.config, self._apply_settings)

    def _apply_settings(self, config: Config) -> None:
        self.brain.close()
        self.config = config
        self.brain = Brain(config, self._emit)
        self.brain.start()
        self.texts = {HOME: self.texts[HOME]}
        self._add(HOME, "Settings saved.\n", "step")
        self._refresh_tasks()
        self._show(HOME)

    # Drawing

    def _refresh_tasks(self) -> None:
        self.ids = [HOME, *reversed(self.brain.tasks)]
        self.list.delete(0, "end")
        self.list.insert("end", "Home")
        for task_id in self.ids[1:]:
            task = self.brain.tasks[task_id]
            self.list.insert("end", ("... " if task.busy else "") + printable(task.title))
        if self.shown in self.ids:
            self.list.selection_set(self.ids.index(self.shown))
        task = self.brain.tasks.get(self.shown)
        busy = bool(task and task.busy)
        self.action.configure(text="Stop" if busy else "Send", state="normal")
        self.save.configure(state="normal" if task and task.steps and not busy else "disabled")
        self.record.configure(
            text="Stop recording" if self.brain.serial.running else "Record board"
        )

    def _select(self, _) -> None:
        chosen = self.list.curselection()
        if chosen:
            self._show(self.ids[chosen[0]])

    def _show(self, task_id: int) -> None:
        self.shown = task_id
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        for text, tag in self.texts.get(task_id, []):
            self.output.insert("end", text, tag)
        self.output.configure(state="disabled")
        self.output.see("end")
        self._refresh_tasks()
        self.entry.focus_set()

    def _add(self, task_id: int, text: str, tag: str) -> None:
        self.texts.setdefault(task_id, []).append((text, tag))
        if task_id == self.shown:
            self.output.configure(state="normal")
            self.output.insert("end", text, tag)
            self.output.configure(state="disabled")
            self.output.see("end")

    def _pop_up(self, text: str) -> None:
        """A small note in the corner of the screen that goes away by itself."""
        if self.toast:
            self.toast.destroy()
        self.toast = box = tk.Toplevel(self.root)
        box.overrideredirect(True)
        box.attributes("-topmost", True)
        ttk.Label(box, text=printable(text), wraplength=340, padding=14).pack()
        box.update_idletasks()
        x = box.winfo_screenwidth() - box.winfo_width() - 20
        box.geometry(f"+{x}+{box.winfo_screenheight() - box.winfo_height() - 70}")
        box.bind("<Button-1>", lambda _: (box.destroy(), self.show(), self._show(HOME)))
        box.after(9000, box.destroy)
        self._refresh_tasks()

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(200, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()
        self.entry.focus_set()

    def hide(self) -> None:
        self.root.withdraw()

    def quit(self) -> None:
        self.brain.close()
        self.root.destroy()


def main() -> None:
    if windows.IS_WINDOWS:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on scaled displays
    root = tk.Tk()
    try:
        window = Window(root, Config.load())
    except Exception as error:
        # pythonw has no console, so a bad config.json would otherwise fail silently.
        root.withdraw()
        messagebox.showerror("Benchmate could not start", f"{error}\n\nSettings: {data_dir()}")
        return
    if "--hidden" in sys.argv and window.hotkey_ok:  # started together with Windows
        window.hide()
    root.mainloop()


if __name__ == "__main__":
    main()
