"""Asks for one approval in its own small window: python -m benchmate.popup

Used when Claude is the one asking, since the main window may not be open. Reads the question as
JSON on standard input. Exit code 0 means approved, 3 means always, anything else means declined.
"""

import json
import sys
import tkinter as tk
from tkinter import ttk

from .tools import printable


def main() -> None:
    question = json.load(sys.stdin)
    root = tk.Tk()
    root.title("Benchmate needs your approval")
    root.attributes("-topmost", True)
    answer = [1]

    def choose(code: int) -> None:
        answer[0] = code
        root.destroy()

    frame = ttk.Frame(root, padding=14)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=question["title"], font=("Segoe UI", 11, "bold")).pack(anchor="w")
    detail = tk.Text(frame, width=80, height=12, wrap="char", font=("Consolas", 9))
    detail.insert("1.0", printable(question["detail"]))
    detail.configure(state="disabled")
    detail.pack(fill="both", expand=True, pady=10)
    ttk.Button(frame, text="Approve", takefocus=False, command=lambda: choose(0)).pack(side="right")
    if question["remember"]:
        ttk.Button(
            frame, text="Always allow", takefocus=False, command=lambda: choose(3)
        ).pack(side="right", padx=6)
    ttk.Button(frame, text="Decline", takefocus=False, command=lambda: choose(1)).pack(side="right")
    root.mainloop()
    sys.exit(answer[0])


if __name__ == "__main__":
    main()
