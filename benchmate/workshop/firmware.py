"""The program of a board: compiles a sketch, says in plain words what is wrong with it, and puts
it on the board. Works with what comes with the Arduino IDE, or with PlatformIO, without their
windows. The board is always replaced by a click, which the bench asks for."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from difflib import get_close_matches
from pathlib import Path

from .. import stopping
from ..windows import NO_WINDOW

# What people call a board, and its name in the Arduino IDE
USUAL = {"uno": "Arduino Uno", "nano": "Arduino Nano", "mega": "Arduino Mega or Mega 2560",
         "leonardo": "Arduino Leonardo", "micro": "Arduino Micro", "esp32": "ESP32 Dev Module",
         "esp32 s3": "ESP32S3 Dev Module", "esp32 c3": "ESP32C3 Dev Module",
         "esp32 s2": "ESP32S2 Dev Module", "esp32 c6": "ESP32C6 Dev Module",
         "esp32 cam": "AI Thinker ESP32-CAM", "nodemcu": "NodeMCU 1.0 (ESP-12E Module)",
         "esp8266": "NodeMCU 1.0 (ESP-12E Module)", "d1 mini": "LOLIN(WEMOS) D1 R2 & mini",
         "pico": "Raspberry Pi Pico", "pico w": "Raspberry Pi Pico W",
         "blue pill": "Generic STM32F1 series"}
MOTORS = re.compile(r"\b(?:Servo|ESC|DShot|BLDC|AFMotor|L298N?|throttle|motor)", re.I)
FAILED = re.compile(r"^(?P<file>.+?):(?P<line>\d+):(?:\d+:)? (?:fatal )?error: (?P<why>.+)$",
                    re.M)
LINKING = re.compile(r"undefined reference to [`'\"](?P<name>[^`'\"]+)['\"`]")
TOO_BIG = re.compile(r"(?:text|data) section exceeds|sketch too big|overflowed by"
                     r"|not enough memory|will not fit in region", re.I)
KINDS = (".ino", ".cpp", ".c", ".h", ".hpp")


class FirmwareError(ValueError):
    """Why it did not work, in plain words."""


@dataclass
class Port:
    address: str
    board: str = ""  # the name, if the board tells it. Most ESP32 boards do not
    kind: str = ""  # what the tools call that board


@dataclass
class Built:
    sketch: Path
    board: str
    kind: str
    folder: Path | None = None  # where the finished program is
    flash: tuple[int, int] = (0, 0)  # used, there is
    ram: tuple[int, int] = (0, 0)
    problems: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return called(self.sketch)


def called(sketch: Path) -> str:
    return sketch.parent.name if sketch.name == "platformio.ini" else sketch.stem


# The tools


def arduino() -> Path:
    if found := shutil.which("arduino-cli"):
        return Path(found)
    for root in ("LOCALAPPDATA", "ProgramFiles"):
        base = Path(os.environ.get(root, "C:/Program Files"))
        for place in (base / "Programs" / "Arduino IDE", base / "Arduino IDE",
                      base / "Arduino CLI"):
            if place.is_dir() and (cli := next(place.rglob("arduino-cli.exe"), None)):
                return cli
    raise FirmwareError("The Arduino IDE is not installed on this laptop. It is free, from "
                        "arduino.cc/en/software. I use its compiler.")


def platformio() -> Path:
    if found := shutil.which("pio"):
        return Path(found)
    for place in ("Scripts/pio.exe", "bin/pio"):
        if (program := Path.home() / ".platformio" / "penv" / place).is_file():
            return program
    raise FirmwareError("This is a PlatformIO project, and PlatformIO is not installed on this "
                        "laptop.")


def _run(program: Path, *given, seconds: float) -> tuple[bool, str, str]:
    try:
        done = stopping.run([str(program), *map(str, given)], seconds, creationflags=NO_WINDOW,
                            stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise FirmwareError(f"It took more than {seconds / 60:.0f} minutes, so I stopped it."
                            ) from None
    return not done.returncode, *(
        t.decode("utf-8", "replace").replace("\r\n", "\n") for t in (done.stdout, done.stderr))


def _ask(*given, seconds: float = 60) -> dict | list:
    """arduino-cli with the settings of the IDE, so that it knows the same boards."""
    settings = Path.home() / ".arduinoIDE" / "arduino-cli.yaml"
    use = ["--config-file", settings] if settings.is_file() else []
    fine, out, wrong = _run(arduino(), *given, "--json", *use, seconds=seconds)
    try:
        answer = json.loads(out)
    except ValueError:
        answer = {}
    if not fine and isinstance(answer, dict):
        answer.setdefault("error", wrong.strip() or out.strip() or "no reason given")
    return answer


# Boards and ports


def boards() -> dict[str, str]:
    """The boards that are set up in the IDE: their names, and what the tools call them."""
    found = _ask("board", "listall")
    listed = found.get("boards") if isinstance(found, dict) else None
    return {b["name"]: b["fqbn"] for b in listed or () if b.get("name") and b.get("fqbn")}


def plugged() -> list[Port]:
    """Where boards are connected. The names are those that a board tells about itself."""
    found = _ask("board", "list")
    listed = found.get("detected_ports", ()) if isinstance(found, dict) else found
    out = []
    for each in listed or ():
        port = each.get("port") or each
        if port.get("protocol", "serial") != "serial" or not port.get("address"):
            continue
        # A built-in or Bluetooth port has no USB number
        if not (port.get("properties") or {}).get("vid"):
            continue
        fits = [b for b in each.get("matching_boards") or () if b.get("fqbn")]
        out.append(Port(port["address"], *((fits[0]["name"], fits[0]["fqbn"]) if fits else ())))
    return out


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+\d*|\d+", re.sub(r"(?<=esp)[- ](?=\d)|(?<=\d)[- ](?=[sc]\d)", "",
                                                   text.lower())))


def meant(said: str, known: dict[str, str]) -> list[str]:
    """The boards that "esp32" or "the nano" can be. The usual one alone, if it is set up."""
    plain = re.sub(r"\b(?:the|my|an?|board|arduino|module|dev|raspberry pi)\b", " ", said.lower())
    plain = re.sub(r"\s+", " ", re.sub(r"[-_]", " ", plain)).strip()
    plain = re.sub(r"^esp (?=\d)", "esp", plain)
    plain = re.sub(r"^(esp32)(?=[sc]\d)", r"\1 ", plain)
    if usual := [n for n in known if n.lower() == USUAL.get(plain, "").lower()]:
        return usual[:1]  # "Arduino Uno" in one version of the IDE, "Arduino UNO" in another
    same = [n for n in known if n.lower() == said.lower().strip()]
    wanted = _words(plain)
    return same or ([n for n in known if wanted <= _words(n)] if wanted else [])


def common(known: dict[str, str]) -> list[str]:
    """The boards to choose from when nobody said which one."""
    usual = [name.lower() for name in dict.fromkeys(USUAL.values())]
    return sorted((n for n in known if n.lower() in usual), key=lambda n: usual.index(n.lower()))


def hinted(sketch: Path, known: dict[str, str]) -> str:
    """Which board the code itself gives away, as "esp32"."""
    text = read(sketch)
    if re.search(r"#include *<(?:ESP8266\w+|user_interface)\.h>", text):
        return "esp8266"
    if re.search(r"#include *<(?:WiFi|BluetoothSerial|esp_\w+|Preferences|ESP32\w*|BLEDevice)\.h>"
                 r"|\bledc\w+\(", text):
        return "esp32"
    return ""


def fixed(sketch: Path) -> str:
    """The board that is written down with the sketch."""
    with_it = sketch.parent / "sketch.yaml"
    if with_it.is_file():
        found = re.search(r"^default_fqbn: *[\"']?([\w:.=,-]+)", read(with_it), re.M)
        return found[1] if found else ""
    return ""


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:400_000]
    except OSError:
        return ""


def drives_motors(sketch: Path) -> bool:
    files = [sketch] if sketch.suffix == ".ino" else list((sketch.parent / "src").glob("*.c*"))
    return any(MOTORS.search(read(f)) for f in files)


# Compiling


def build(sketch: Path, board: str, kind: str, out: Path) -> Built:
    built = Built(sketch, board, kind)
    if sketch.name == "platformio.ini":
        return _platformio(built)
    out.mkdir(parents=True, exist_ok=True)
    with _folder(sketch) as folder:
        answer = _ask("compile", "--fqbn", kind, "--build-path", out, folder, seconds=1200)
    if not isinstance(answer, dict):
        raise FirmwareError("The Arduino compiler gave an answer that I can't read.")
    wrong = f"{answer.get('compiler_err') or ''}\n{answer.get('error') or ''}"
    result = answer.get("builder_result") or {}
    for part in result.get("executable_sections_size") or ():
        size = int(part.get("size") or 0), int(part.get("max_size") or 0)
        if part.get("name") == "text":
            built.flash = size
        elif part.get("name") == "data":
            built.ram = size
    if not answer.get("success"):
        built.problems = explain(wrong, sketch, built)
    else:
        built.folder = out
    return built


def _platformio(built: Built, *more) -> Built:
    fine, out, wrong = _run(platformio(), "run", "-d", built.sketch.parent, *more, seconds=1800)
    for name, size in (("RAM", "ram"), ("Flash", "flash")):
        if found := re.search(rf"^{name}: .*used (\d+) bytes from (\d+) bytes", out, re.M):
            setattr(built, size, (int(found[1]), int(found[2])))
    if not fine:
        built.problems = explain(f"{wrong}\n{out}", built.sketch, built)
    else:
        built.folder = built.sketch.parent / ".pio"
    return built


class _folder:
    """The IDE wants blink.ino in a folder called blink. One from the downloads gets one."""

    def __init__(self, sketch: Path):
        self.sketch, self.room = sketch, None

    def __enter__(self) -> Path:
        if self.sketch.parent.name == self.sketch.stem:
            return self.sketch.parent
        self.room = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        folder = Path(self.room.name) / self.sketch.stem
        folder.mkdir()
        for file in self.sketch.parent.iterdir():
            if file == self.sketch or file.suffix.lower() in KINDS[1:]:
                shutil.copy2(file, folder / file.name)
        return folder

    def __exit__(self, *_):
        if self.room:
            self.room.cleanup()


# What went wrong


def explain(said: str, sketch: Path, built: Built) -> list[str]:
    """The first mistakes in plain words, each with its line. One mistake often causes more."""
    out, seen = [], set()
    for match in FAILED.finditer(said):
        file, line, why = Path(match["file"].replace("\\", "/")), int(match["line"]), match["why"]
        if (file.name, line) in seen:
            continue
        seen.add((file.name, line))
        code = read(sketch if file.name == sketch.name else sketch.parent / file.name
                    if (sketch.parent / file.name).is_file() else sketch.parent / file)
        lines = code.splitlines()
        shown = lines[line - 1].strip()[:120] if 0 < line <= len(lines) else ""
        out.append(f"Line {line} of {file.name}: {plain(why, code)}"
                   + (f"\n    {shown}" if shown else ""))
    if out:
        return out
    for match in LINKING.finditer(said):
        name = match["name"].split("(")[0]
        text = (f"The sketch has no {name}(). Every sketch needs a setup() and a loop()."
                if name in ("setup", "loop") else
                f"{name} is used, but what it does is written nowhere.")
        if text not in out:
            out.append(text)
    if out:
        return out
    if TOO_BIG.search(said):
        return [f"It is too big for the {built.board}. Leave out libraries you do not need, put "
                "long texts into flash with F(\"...\"), or use a board with more memory."]
    if re.search(r"platform .*not installed|unknown (?:package|platform)|board .*not found", said,
                 re.I):
        return [f"The support for the {built.board or built.kind} is not installed. In the "
                "Arduino IDE open Tools > Board > Boards Manager and install it there."]
    last = [line.strip() for line in said.splitlines() if line.strip()
            and not re.match(r"error during build: exit status", line.strip(), re.I)]
    return [last[-1][:300] if last else "The compiler stopped without a reason."]


def plain(why: str, code: str = "") -> str:
    why = re.sub(r"[\u2018\u2019`]", "'", why).strip()
    if m := re.search(r"'([\w:~]+)' was not declared in this scope", why):
        names = set(re.findall(r"\b[A-Za-z_]\w{2,}\b", code)) - {m[1]}
        near = re.search(r"(?:did you mean|suggested alternative:?) '([^']+)'", why)
        close = near[1] if near else next(iter(get_close_matches(m[1], names, 1, 0.75)), "")
        return f"{m[1]} is not known here." + (
            f" Did you mean {close}?" if close else
            " It is misspelt, declared further down or in another function, or its library is not "
            "included.")
    if m := re.search(r"([\w./+-]+): No such file or directory", why):
        library = Path(m[1]).stem.replace("_", " ")
        return (f"the library with {m[1]} is not installed. In the Arduino IDE open Tools > Manage "
                f"Libraries and search for {library}.")
    if m := re.search(r"expected '([;,(){}])' (?:before|at end)", why):
        if m[1] == "}" or "end of input" in why:
            return "a } is missing. Some { above is never closed."
        return f"a {m[1]} is missing before this, often at the end of the line above."
    if m := re.search(r"'([^']+)' does not name a type", why):
        return (f"{m[1]} is not a type that it knows. Its library may not be included, or this "
                "line belongs inside a function.")
    if m := re.search(r"redefinition of '([^']+)'", why):
        return f"{m[1]} is written twice."
    if m := re.search(r"no matching function for call to '([^'(]+)", why):
        return f"{m[1]} is called with the wrong number or kind of values."
    if m := re.search(r"too (few|many) arguments to function '([^']+)'", why):
        return f"{m[2]} gets too {m[1]} values."
    if m := re.search(r"'([^']+)' has no member named '([^']+)'", why):
        return f"{m[1]} has no {m[2]}. Check the spelling and the version of the library."
    if re.search(r"invalid conversion|cannot convert", why):
        return f"the wrong kind of value: {why}."
    return why.rstrip(".") + "."


# Onto the board


def upload(built: Built, port: str) -> None:
    if built.sketch.name == "platformio.ini":
        done = _platformio(Built(built.sketch, built.board, built.kind), "-t", "upload",
                           "--upload-port", port)
        said = "\n".join(done.problems)
    else:
        answer = _ask("upload", "--fqbn", built.kind, "-p", port, "--input-dir", built.folder,
                      seconds=300)
        said = ""
        if isinstance(answer, dict) and answer.get("error"):
            said = "\n".join(str(answer.get(k) or "") for k in (
                "stdout", "stderr", "error")) + str(answer.get("upload_result") or "")
            said = said.strip() or "no reason given"
    if said:
        raise FirmwareError(refused(said, port))


def refused(said: str, port: str) -> str:
    low = said.lower()
    if re.search(r"access is denied|permission denied|port is busy|resource busy|could not open "
                 r"port|port .*doesn't exist", low):
        return (f"{port} is in use by another program, such as the Serial Monitor of the Arduino "
                "IDE, or the board was unplugged. Close that and ask me again.")
    if re.search(r"wrong boot mode|failed to connect to esp|timed out waiting for packet", low):
        return ("The board does not go into its upload mode. Hold its BOOT button, ask me again, "
                "and let go when it starts writing.")
    if re.search(r"not in sync|programmer is not responding|stk500|butterfly_recv", low):
        return (f"The board on {port} does not answer. Check that it is the right board and port. "
                "Many cheap Nanos need the \"Old Bootloader\" choice in the Arduino IDE.")
    if re.search(r"chip id|wrong chip|this chip is", low):
        line = next((x.strip() for x in said.splitlines() if re.search(r"chip", x, re.I)), "")
        return f"This is another chip than the sketch was compiled for. {line[:200]}"
    last = [x.strip() for x in said.splitlines() if x.strip()]
    return f"Putting it on the board failed: {last[-1][:300]}"
