"""The Settings window."""

from __future__ import annotations

import dataclasses
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import vault, windows
from .agent import AgentError
from .chat import ChatClient
from .config import PROVIDERS, Config, data_dir

ABOUT_AI = {
    "local": "Runs on this laptop. Free, private and works offline. Slower on simple laptops.",
    "groq": "Free plan with daily limits, fast. Needs a key from console.groq.com. What the AI "
            "reads is sent to Groq.",
    "openrouter": "Free models with daily limits. Needs a key from openrouter.ai. What the AI "
                  "reads is sent to them.",
    "claude": "Paid for each use, strongest. Needs a key from platform.claude.com.",
}


class SettingsWindow:
    def __init__(self, parent: tk.Tk, config: Config, save: Callable[[Config], None]):
        self.config, self.on_save = config, save
        self.box = box = tk.Toplevel(parent)
        box.title("Benchmate settings")
        box.transient(parent)
        box.grab_set()
        tabs = ttk.Notebook(box)
        tabs.pack(fill="both", expand=True, padx=12, pady=12)
        self._ai_tab(tabs)
        self._folders_tab(tabs)
        self._watch_tab(tabs)
        self._general_tab(tabs)
        buttons = ttk.Frame(box)
        buttons.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(buttons, text="Save", command=self._save).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=box.destroy).pack(side="right", padx=6)

    @staticmethod
    def _tab(tabs: ttk.Notebook, title: str) -> ttk.Frame:
        frame = ttk.Frame(tabs, padding=14)
        frame.columnconfigure(1, weight=1)
        tabs.add(frame, text=title)
        return frame

    @staticmethod
    def _field(frame, row: int, label: str, value: str, secret: bool = False) -> tk.StringVar:
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 10))
        variable = tk.StringVar(value=value)
        ttk.Entry(frame, textvariable=variable, width=48, show="*" if secret else "").grid(
            row=row, column=1, sticky="ew", pady=4
        )
        return variable

    @staticmethod
    def _lines(frame, row: int, label: str, values: list[str], browse: bool = True) -> tk.Text:
        head = ttk.Frame(frame)
        head.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(8, 2))
        ttk.Label(head, text=label).pack(side="left")
        text = tk.Text(frame, height=4, width=66, font=("Consolas", 9))
        text.insert("1.0", "\n".join(values))
        text.grid(row=row + 1, column=0, columnspan=2, sticky="ew")

        def add():
            folder = filedialog.askdirectory(parent=frame)
            if folder:
                start = "" if text.get("1.0", "end").strip() == "" else "\n"
                text.insert("end-1c", start + str(Path(folder)))
        if browse:
            ttk.Button(head, text="Add folder", command=add).pack(side="right")
        return text

    def _ai_tab(self, tabs) -> None:
        frame = self._tab(tabs, "AI")
        ttk.Label(frame, text="Which AI").grid(row=0, column=0, sticky="w")
        self.provider = tk.StringVar(value=self.config.provider)
        choice = ttk.Combobox(
            frame, textvariable=self.provider, values=list(PROVIDERS), state="readonly"
        )
        choice.grid(row=0, column=1, sticky="w", pady=4)
        choice.bind("<<ComboboxSelected>>", lambda _: self._provider_changed(clear=True))
        self.about = ttk.Label(frame, wraplength=440, foreground="#6b6b6b")
        self.about.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.key = self._field(frame, 2, "Key (kept in Windows)", "", secret=True)
        self.model = self._field(frame, 3, "Model (empty: default)", self.config.model)
        self.url = self._field(frame, 4, "Address (empty: default)", self.config.url)
        self.result = ttk.Label(frame, wraplength=440)
        self.result.grid(row=6, column=0, columnspan=2, sticky="w")
        self.test_button = ttk.Button(frame, text="Test this AI", command=self._test)
        self.test_button.grid(row=5, column=1, sticky="w", pady=8)
        self._provider_changed(clear=False)

    def _provider_changed(self, clear: bool) -> None:
        self.about.configure(text=ABOUT_AI[self.provider.get()])
        self.key.set(vault.get(self.provider.get()))
        if clear:
            self.model.set("")
            self.url.set("")

    def _test(self) -> None:
        config = dataclasses.replace(
            self.config, provider=self.provider.get(), model=self.model.get().strip(),
            url=self.url.get().strip(),
        )
        key = self.key.get().strip()
        self.result.configure(text="Asking it to say hello. The first time can take a minute...")
        self.test_button.configure(state="disabled")
        answer: list[str] = []

        def work():
            try:
                if config.provider == "claude":
                    from .claude import ClaudeClient
                    client = ClaudeClient(config, key)
                else:
                    client = ChatClient(config, key)
                answer.append(f"It works: {client.ask('Say hello in five words.')}")
            except (AgentError, ImportError, ValueError) as error:
                answer.append(str(error))

        def show():
            if not self.box.winfo_exists():
                return
            if answer:
                self.result.configure(text=answer[0][:300])
                self.test_button.configure(state="normal")
            elif not thread.is_alive():
                self.result.configure(text="The test failed unexpectedly.")
                self.test_button.configure(state="normal")
            else:
                self.box.after(200, show)
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        show()

    def _folders_tab(self, tabs) -> None:
        frame = self._tab(tabs, "Folders")
        self.folders = self._lines(
            frame, 0, "Folders Benchmate may use, one per line", self.config.folders
        )
        self.blocked = self._lines(
            frame, 2, "Private folders inside those, always off-limits",
            self.config.blocked_folders,
        )
        self.projects = self._lines(
            frame, 4, "Projects to watch, so it can say what changed", self.config.projects
        )

    def _watch_tab(self, tabs) -> None:
        frame = self._tab(tabs, "Email and websites")
        self.address = self._field(frame, 0, "Email address", self.config.email_address)
        self.password = self._field(frame, 1, "App password", vault.get("email"), secret=True)
        self.server = self._field(frame, 2, "IMAP server", self.config.email_server)
        ttk.Label(
            frame, wraplength=440, foreground="#6b6b6b",
            text="Gmail needs an app password from myaccount.google.com/apppasswords, not your "
                 "normal one. Benchmate only reads email and saves drafts. It cannot send.",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.websites = self._lines(
            frame, 4, "Your websites to keep an eye on, one per line", self.config.websites, False
        )

    def _general_tab(self, tabs) -> None:
        frame = self._tab(tabs, "General")
        self.hotkey = self._field(frame, 0, "Hotkey (after restart)", self.config.hotkey)
        self.output = self._field(
            frame, 1, "Save reports and logs in", str(self.config.output_dir)
        )
        ttk.Label(frame, text="Browser to work in").grid(row=6, column=0, sticky="w")
        self.browser = tk.StringVar(value=self.config.browser)
        ttk.Combobox(
            frame, textvariable=self.browser, values=["edge", "chrome"], state="readonly"
        ).grid(row=6, column=1, sticky="w", pady=6)
        self.web = tk.BooleanVar(value=self.config.web)
        ttk.Checkbutton(frame, text="Allow web search and browsing", variable=self.web).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=6
        )
        self.startup = tk.BooleanVar(value=windows.starts_with_windows())
        ttk.Checkbutton(
            frame, text="Start with Windows, hidden", variable=self.startup
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=6)
        ttk.Button(
            frame, text="Open data folder and action log",
            command=lambda: windows.open_with_default(data_dir()),
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=6)
        ttk.Button(frame, text="Use from the Claude app", command=self._connect_claude).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=6
        )

    def _connect_claude(self) -> None:
        from . import mcp_server

        if messagebox.askokcancel(
            "Claude app", "This adds Benchmate to the Claude desktop app, so Claude can use this "
            "laptop through it. What it reads for Claude is sent to Anthropic. Your approval is "
            "still needed for anything risky.", parent=self.box,
        ):
            try:
                messagebox.showinfo("Claude app", mcp_server.connect(), parent=self.box)
            except (OSError, ValueError) as error:
                messagebox.showerror("Claude app", f"Could not connect: {error}", parent=self.box)

    def _save(self) -> None:
        def lines(text: tk.Text) -> list[str]:
            return [x.strip() for x in text.get("1.0", "end").splitlines() if x.strip()]

        named = lines(self.folders) + lines(self.projects)
        missing = [p for p in named if not Path(p).expanduser().is_dir()]
        if missing:
            messagebox.showerror(
                "Settings", "These folders do not exist:\n" + "\n".join(missing), parent=self.box
            )
            return
        try:
            windows.parse_hotkey(self.hotkey.get())
        except ValueError as error:
            messagebox.showerror("Settings", str(error), parent=self.box)
            return
        output = self.output.get().strip()
        config = dataclasses.replace(
            self.config, provider=self.provider.get(), model=self.model.get().strip(),
            url=self.url.get().strip(), folders=lines(self.folders),
            blocked_folders=lines(self.blocked), projects=lines(self.projects),
            email_address=self.address.get().strip(), email_server=self.server.get().strip(),
            websites=lines(self.websites), hotkey=self.hotkey.get().strip(), web=self.web.get(),
            browser=self.browser.get(),
            output_folder="" if output == str(self.config.output_dir) else output,
        )
        if output == str(self.config.output_dir):
            config.output_folder = self.config.output_folder
        try:
            if config.provider != "local":
                vault.save(config.provider, self.key.get().strip())
            vault.save("email", self.password.get().replace(" ", ""))
            if windows.IS_WINDOWS:
                windows.start_with_windows(self.startup.get())
        except Exception as error:  # keyring backends raise many different types
            messagebox.showerror("Settings", f"Could not save: {error}", parent=self.box)
            return
        config.save()
        self.box.destroy()
        self.on_save(config)
