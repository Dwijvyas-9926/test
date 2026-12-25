"""Records a board's serial output to a text file and a spreadsheet, and spots crashes."""

from __future__ import annotations

import csv
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports

CRASHES = (
    "guru meditation", "brownout detector", "backtrace:", "abort() was called", "hardfault",
    "hard fault", "stack smashing", "watchdog got triggered", "exception (", "wdt reset",
    "kernel panic", "panic'ed",
)
PAIR = re.compile(r"([A-Za-z_][\w %/()°.-]{0,30}?)\s*[:=]\s*(-?\d+(?:\.\d+)?)(?![\w.])")
NUMBERS = re.compile(r"\s*-?\d+(?:\.\d+)?(?:\s*[,;\t]\s*-?\d+(?:\.\d+)?)+\s*")


def ports() -> list[tuple[str, str]]:
    return [(p.device, p.description) for p in sorted(list_ports.comports())]


def on_usb(port: str) -> bool:
    """A real cable. Not one of the ports that Windows makes for Bluetooth."""
    return any(p.device == port and p.vid is not None for p in list_ports.comports())


def readings(line: str) -> dict[str, str]:
    """'temp: 23.5 hum=40' -> {'temp': '23.5', 'hum': '40'}; '1,2' -> {'value 1': '1', ...}"""
    pairs = {name.strip(" ,;"): value for name, value in PAIR.findall(line)}
    if pairs:
        return pairs
    if NUMBERS.fullmatch(line):
        values = re.split(r"[,;\t]", line.strip())
        return {f"value {i}": v.strip() for i, v in enumerate(values, 1)}
    return {}


def table_from_log(log: Path) -> Path | None:
    """Turn a recorded log into a CSV next to it. None if it holds no readings."""
    rows, columns = [], {}
    with log.open(encoding="utf-8") as f:
        for line in f:
            stamp, _, text = line.rstrip("\n").partition("  ")
            found = readings(text)
            if found:
                rows.append({"time": stamp, **found})
                columns |= dict.fromkeys(found)
    if not rows:
        return None
    target = log.with_suffix(".csv")
    with target.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, ["time", *columns])
        writer.writeheader()
        writer.writerows(rows)
    return target


class SerialLogger:
    def __init__(self, folder: Path, on_crash: Callable[[str], None] = lambda line: None):
        self.folder = folder
        self.on_crash = on_crash
        self.recent: deque[str] = deque(maxlen=300)
        self.port, self.baud = "", 0
        self.log: Path | None = None
        self._stop = threading.Event()
        self._connection = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self, port: str, baud: int = 115200) -> str:
        if self.running:
            return f"Already recording {self.port}. Stop that first."
        # Opened here so that a busy or missing port is reported straight away.
        try:
            connection = self._open(port, baud)
        except (serial.SerialException, OSError, ValueError) as error:
            return f"Could not open {port}. Is another serial monitor using it? ({error})"
        self.folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        self.log = self.folder / f"{stamp} {re.sub(r'[^A-Za-z0-9]+', '-', port).strip('-')}.txt"
        self.log.touch()
        self.port, self.baud, self._connection = port, baud, connection
        self.recent.clear()
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._record, args=(connection, baud), daemon=True, name="serial"
        )
        self._thread.start()
        return f"Recording {port} at {baud} baud to {self.log}."

    def stop(self) -> str:
        if not self._thread:
            return "Nothing is being recorded."
        self._stop.set()
        self._thread.join(5)
        self._thread = None
        table = table_from_log(self.log)
        return f"Stopped. Saved {self.log}" + (f" and the readings in {table}." if table else ".")

    def send(self, text: str) -> None:
        try:
            self._connection.write(f"{text}\n".encode())
        except (serial.SerialException, OSError, AttributeError) as error:
            raise ValueError(f"{self.port} does not take it. Is the board still plugged in? "
                             f"({error})") from error

    @staticmethod
    def _open(port: str, baud: int):
        connection = serial.serial_for_url(port, baud, timeout=0.5, do_not_open=True)
        connection.dtr = connection.rts = False  # or opening the port would reset the board
        connection.open()
        return connection

    def _record(self, connection, baud: int) -> None:
        pending = b""
        last_crash, waiting = float("-inf"), ""  # the clock of a laptop just started is near 0
        with self.log.open("a", encoding="utf-8") as log:
            while not self._stop.is_set():
                try:
                    pending += connection.read(max(1, connection.in_waiting))
                except (serial.SerialException, OSError):
                    connection.close()
                    connection = self._connection = self._reconnect(baud)
                    if connection is None:
                        break
                    continue
                # Its registers and calls come right after, and only then it can be explained
                if waiting and time.monotonic() - last_crash > 1.5:
                    self.on_crash(waiting)
                    waiting = ""
                *lines, pending = pending.split(b"\n")
                if len(pending) > 4096:  # wrong baud rate gives endless noise without line ends
                    lines, pending = [pending], b""
                for raw in lines:
                    line = raw.decode("utf-8", "replace").rstrip("\r")
                    self.recent.append(line)
                    stamp = datetime.now().isoformat(sep=" ", timespec="milliseconds")
                    log.write(f"{stamp}  {line}\n")
                    crashed = any(sign in line.lower() for sign in CRASHES)
                    if crashed and time.monotonic() - last_crash > 60:
                        last_crash, waiting = time.monotonic(), line
                if lines:
                    log.flush()
        if waiting:
            self.on_crash(waiting)
        if connection:
            connection.close()

    def _reconnect(self, baud: int):
        """Boards vanish while being unplugged, reset or flashed. Wait for this one to return."""
        while not self._stop.wait(1):
            try:
                return self._open(self.port, baud)
            except (serial.SerialException, OSError):
                continue
        return None
