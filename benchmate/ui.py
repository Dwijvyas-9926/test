"""The window: a text box, the conversation, and an approval panel. A hotkey shows and hides it."""

from __future__ import annotations

import ctypes
import queue
import threading
import tkinter as tk
import traceback
from tkinter import messagebox, ttk

from . import windows
from .agent import AgentError
from .app import build
from .config import Config, data_dir
from .tools import Approval, printable

RESCAN_MS = 5 * 60 * 1000


class Window:
    def __init__(self, root: tk.Tk, config: Config):
        self.root = root
        self.config = config
        self.events: queue.Queue = queue.Queue()
        self.busy = False
        self.pending: tuple[threading.Event, list] | None = None
        self.agent, self.index = build(config, self._ask_approval, self._step)
        self._layout()
        self.hotkey_ok = self._start_hotkey()
        root.protocol("WM_DELETE_WINDOW", self.hide if self.hotkey_ok else self.quit)
        root.bind("<Escape>", lambda _: self.hide() if self.hotkey_ok else None)
        self._rescan()
        self._pump()
        self.entry.focus_set()

    def _layout(self) -> None:
        self.root.title("Benchmate")
        self.root.geometry("680x520")
        self.root.minsize(460, 340)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        font = ("Segoe UI", 10)

        body = ttk.Frame(self.root)
        body.grid(row=0, column=0, sticky="nsew", padx=12, pady=(12, 6))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.output = tk.Text(
            body, wrap="word", state="disabled", font=font, relief="flat", padx=10, pady=8,
            spacing3=3,
        )
        bar = ttk.Scrollbar(body, command=self.output.yview)
        self.output.configure(yscrollcommand=bar.set)
        self.output.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        self.output.tag_configure("user", font=("Segoe UI", 10, "bold"), spacing1=10)
        self.output.tag_configure("step", foreground="#6b6b6b", font=("Segoe UI", 9))
        self.output.tag_configure("error", foreground="#a32a1c")

        self.panel = ttk.LabelFrame(self.root, text="Needs your approval", padding=8)
        self.panel.columnconfigure(0, weight=1)
        self.panel_title = ttk.Label(self.panel, font=("Segoe UI", 10, "bold"))
        self.panel_title.grid(row=0, column=0, columnspan=2, sticky="w")
        self.panel_detail = tk.Text(
            self.panel, height=7, wrap="char", font=("Consolas", 9), relief="flat"
        )
        detail_bar = ttk.Scrollbar(self.panel, command=self.panel_detail.yview)
        self.panel_detail.configure(yscrollcommand=detail_bar.set)
        self.panel_detail.grid(row=1, column=0, sticky="ew", pady=6)
        detail_bar.grid(row=1, column=1, sticky="ns", pady=6)
        buttons = ttk.Frame(self.panel)
        buttons.grid(row=2, column=0, columnspan=2, sticky="e")
        # Mouse only: a key pressed while typing must never approve something.
        self.decline_button = ttk.Button(
            buttons, text="Decline", takefocus=False, command=lambda: self._answer(False)
        )
        self.approve_button = ttk.Button(
            buttons, text="Approve", takefocus=False, command=lambda: self._answer(True)
        )
        self.decline_button.pack(side="left", padx=(0, 6))
        self.approve_button.pack(side="left")

        row = ttk.Frame(self.root)
        row.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 6))
        row.columnconfigure(0, weight=1)
        self.entry = ttk.Entry(row, font=("Segoe UI", 11))
        self.entry.grid(row=0, column=0, sticky="ew", ipady=4)
        self.entry.bind("<Return>", lambda _: self.send())
        self.action = ttk.Button(row, text="Send", command=self._send_or_stop)
        self.action.grid(row=0, column=1, padx=(6, 0))
        self.new = ttk.Button(row, text="New chat", command=self.new_chat)
        self.new.grid(row=0, column=2, padx=(6, 0))

        foot = ttk.Frame(self.root)
        foot.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 10))
        foot.columnconfigure(0, weight=1)
        self.status = ttk.Label(foot, foreground="#6b6b6b")
        self.status.grid(row=0, column=0, sticky="w")
        ttk.Button(foot, text="Settings and log", command=self._open_data).grid(row=0, column=1)
        ttk.Button(foot, text="Quit", command=self.quit).grid(row=0, column=2, padx=(6, 0))

    def _start_hotkey(self) -> bool:
        try:
            windows.listen_for_hotkey(self.config.hotkey, lambda: self.events.put(("toggle", None)))
        except (OSError, ValueError) as error:
            self._write(f"Hotkey is off: {error}", "error")
            return False
        self._write(f"Press {self.config.hotkey} to show or hide this window.", "step")
        return True

    # Called on the worker thread. Tk is not thread-safe, so these only queue events.

    def _step(self, text: str) -> None:
        self.events.put(("step", text))

    def _ask_approval(self, request: Approval) -> bool:
        answered, answer = threading.Event(), []
        self.events.put(("approval", (request, answered, answer)))
        answered.wait()
        return answer == [True]

    def _work(self, text: str) -> None:
        try:
            self.events.put(("reply", self.agent.ask(text)))
        except AgentError as error:
            self.events.put(("error", str(error)))
        except Exception as error:
            traceback.print_exc()
            self.events.put(("error", f"Unexpected problem: {type(error).__name__}: {error}"))
        finally:
            self.events.put(("idle", None))

    # Everything below runs on the Tk thread.

    def _pump(self) -> None:
        try:
            while True:
                kind, value = self.events.get_nowait()
                getattr(self, f"_on_{kind}")(value)
        except queue.Empty:
            pass
        self.root.after(50, self._pump)

    def _on_toggle(self, _) -> None:
        if self.root.state() == "withdrawn" or self.root.focus_displayof() is None:
            self.show()
        else:
            self.hide()

    def _on_step(self, text: str) -> None:
        self._write(printable(text), "step")

    def _on_reply(self, text: str) -> None:
        self._write(text)

    def _on_error(self, text: str) -> None:
        self._write(text, "error")

    def _on_status(self, text: str) -> None:
        self.status.configure(text=text)

    def _on_idle(self, _) -> None:
        self.busy = False
        self.action.configure(text="Send", state="normal")
        self.new.configure(state="normal")

    def _on_approval(self, value) -> None:
        request, answered, answer = value
        self.pending = (answered, answer)
        if self.agent.stop.is_set():
            self._answer(False)
            return
        self.panel_title.configure(text=request.title)
        self.panel_detail.configure(state="normal")
        self.panel_detail.delete("1.0", "end")
        self.panel_detail.insert("1.0", printable(request.detail))
        self.panel_detail.configure(state="disabled")
        self.panel.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        self.show()

    def _answer(self, approved: bool) -> None:
        if self.pending:
            answered, answer = self.pending
            self.pending = None
            self.panel.grid_remove()
            answer.append(approved)
            answered.set()

    def send(self) -> None:
        text = self.entry.get().strip()
        if not text or self.busy:
            return
        self.entry.delete(0, "end")
        self._write(text, "user")
        self.busy = True
        self.action.configure(text="Stop")
        self.new.configure(state="disabled")
        threading.Thread(target=self._work, args=(text,), daemon=True).start()

    def _send_or_stop(self) -> None:
        if not self.busy:
            self.send()
            return
        self.agent.stop.set()
        self._answer(False)
        self.action.configure(text="Stopping", state="disabled")

    def new_chat(self) -> None:
        self.agent.reset()
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        self.entry.focus_set()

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
        self.agent.stop.set()
        self._answer(False)
        self.root.destroy()

    def _open_data(self) -> None:
        try:
            windows.open_with_default(data_dir())
        except OSError as error:
            self._write(str(error), "error")

    def _rescan(self) -> None:
        def scan():
            try:
                self.events.put(("status", f"{self.index.refresh():,} files searchable"))
            except Exception as error:
                self.events.put(("status", f"Search index problem: {error}"))
            self.events.put(("rescan", None))
        self.status.configure(text="Updating file search...")
        threading.Thread(target=scan, daemon=True).start()

    def _on_rescan(self, _) -> None:
        self.root.after(RESCAN_MS, self._rescan)

    def _write(self, text: str, tag: str = "") -> None:
        self.output.configure(state="normal")
        self.output.insert("end", text + "\n", tag)
        self.output.configure(state="disabled")
        self.output.see("end")


def main() -> None:
    if windows.IS_WINDOWS:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on scaled displays
    root = tk.Tk()
    try:
        Window(root, Config.load())
    except Exception as error:
        # pythonw has no console, so a bad config.json would otherwise fail silently.
        root.withdraw()
        messagebox.showerror("Benchmate could not start", f"{error}\n\nSettings: {data_dir()}")
        return
    root.mainloop()


if __name__ == "__main__":
    main()
