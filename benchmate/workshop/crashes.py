"""Why a board stopped or started again: reads what it said last, explains it in plain words and,
with the program that is on the board, names the function and the line."""

from __future__ import annotations

import hashlib
import re
import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .. import stopping
from ..windows import NO_WINDOW

NULL = "Something is used before it was set up, or its setup failed and nobody looked."
FEED = ("Take long waits out of the function that it names, and put delay(1) or yield() into every "
        "loop that waits for something.")
# What the board says, what that means, and what to do. The first one that fits counts, so the
# exact ones come first.
KINDS: list[tuple[str, str, list[str]]] = [
    (r"brownout detector was triggered|BROWN_?OUT_RST", "The supply voltage fell too low.", [
        "Put 470 µF or more across the supply, next to the board.",
        "Give motors, servos and LED strips their own supply, with the grounds connected.",
        "Try a shorter and thicker USB cable."]),
    (r"stack canary watchpoint triggered|stack overflow in task|Stack smashing",
     "A task ran out of its stack: the memory for the variables inside its functions.", [
         "Move large arrays out of the function, or write static in front of them.",
         "Look for a function that calls itself.",
         "For your own task, give xTaskCreate a larger stack."]),
    (r"CORRUPT HEAP|heap_caps_free|multi_heap|heap_poisoning|free\(\): invalid",
     "The memory was overwritten: something wrote past the end of an array, or gave memory back "
     "twice.", [
         "Check every index into an array, above all the last one: an array of 10 ends at 9.",
         "Leave room for the 0 at the end of each text.",
         "Use snprintf in place of sprintf."]),
    (r"Interrupt wdt timeout", "An interrupt took too long, or interrupts were off for too long.", [
        "Do nothing in the interrupt but set a flag, and do the work in loop().",
        "No delay(), no Serial.print() and no I2C in an interrupt."]),
    (r"Task watchdog got triggered|(?:TG[01]WDT_SYS|TASK_WDT|SW_WDT)\w*RES?E?T?|Soft WDT reset"
     r"|\bwdt reset", "The program was stuck in one place for seconds.", [
         FEED, "Look for a while() that waits for a sensor or the Wi-Fi without giving up."]),
    (r"Cache disabled but cached memory region accessed|Cache error",
     "An interrupt ran while the flash was busy, and its code or data was in the flash.", [
         "Write IRAM_ATTR in front of the interrupt function and of all that it calls.",
         "Do nothing in the interrupt but set a flag."]),
    (r"IntegerDivideByZero|divide by zero", "It divided by zero.", [
        "Check the value below the line of the division before you divide."]),
    (r"(?:LoadProhibited|StoreProhibited|Load access fault|Store access fault|LoadStoreError"
     r"|Exception \((?:28|29)\))",
     "It used an address that is not allowed.", [
         "Check that begin() or init() worked before you use the sensor or display.",
         "Check pointers for nullptr, and every index into an array."]),
    (r"InstrFetchProhibited|IllegalInstruction|Illegal instruction|Instruction access fault"
     r"|Exception \((?:0|20)\)",
     "It jumped to a place where there is no code.", [
         "Check that every function that should return a value does so.",
         "Check callbacks for nullptr before they are called.",
         "Look for an array that is written past its end."]),
    (r"LoadStoreAlignment|misaligned|Exception \(9\)",
     "It read a number from an address that is not a multiple of its size.", [
         "Use memcpy() to take numbers out of a buffer of bytes, not a cast of the pointer."]),
    (r"assert failed: .*(?:xQueue|pxQueue|xSemaphore)|assert failed: .*queue\.c",
     "A queue or semaphore was used before it was made.", [
         "Make it in setup() before the task or interrupt that uses it starts.",
         "Check that it is not nullptr after it was made."]),
    (r"assert failed: (?P<what>.+)", "A check in the program failed.", [
        "The text after \"assert failed\" says which one."]),
    (r"terminate called|std::bad_alloc|std::\w+", "C++ code raised an error that nobody caught.", [
        "bad_alloc means that the memory is full. Print ESP.getFreeHeap() to watch it."]),
    (r"abort\(\) was called", "The program gave up by itself. The line before says why.", [
        "Read the line just above. A failed ESP_ERROR_CHECK looks like this."]),
    (r"HardFault|hard fault|MbedOS Fault|BusFault|UsageFault",
     "It used an address or an instruction that is not allowed.", [
         "Check pointers and array indexes.", "Check that begin() worked before you use a part."]),
    (r"flash read err|invalid header: 0x|No bootable app|invalid magic byte",
     "The flash is empty, or the board can't read it.", [
         "Upload the sketch again, for the exact board that you have.",
         "On an ESP32, take everything off GPIO 12: if it is high at the start, the flash gets the "
         "wrong voltage."]),
    (r"waiting for download|DOWNLOAD(?:_BOOT|\()|boot mode:\s*\(1,",
     "It waits for an upload and does not run your program.", [
         "Press EN or RESET.",
         "Take everything off GPIO 0 (GPIO 9 on a C3): it has to be high at the start."]),
    (r"Guru Meditation|panic'ed|Backtrace:|Exception \(", "It crashed.", [
        "Look at what changed since it last worked: ask me \"what changed\"."]),
]
SIGNS = [(re.compile(sign, re.I), why, steps) for sign, why, steps in KINDS]
# A sensor at address 0, and a little after it for the parts of an object
AT = re.compile(r"(?:EXCVADDR|MTVAL)\s*:\s*0x([0-9a-f]+)|excvaddr=0x([0-9a-f]+)", re.I)
TRACE = re.compile(r"Backtrace:?\s*((?:0x[0-9a-f]{6,8}:0x[0-9a-f]{6,8}[ \t]*(?:\|<-\w+)?)+)",
                   re.I)
PLACE = re.compile(r"\b(PC|MEPC|RA|epc1)\s*[:=]\s*0x([0-9a-f]{6,8})", re.I)
SAME = re.compile(r"ELF file SHA256:\s*([0-9a-f]{8,64})", re.I)
AGAIN = re.compile(r"rst:0x|rst cause:|Reset reason", re.I)
CODE = 0x40000000, 0x43000000  # where an ESP keeps its program


@dataclass
class Crash:
    line: str  # what the board said
    why: str
    steps: list[str]
    count: int = 1
    null: bool = False
    places: list[int] = field(default_factory=list)  # the newest call first
    program: str = ""  # the first digits of the checksum of the program that crashed


@dataclass
class Frame:
    function: str
    file: str
    line: int


def read(lines: list[str]) -> Crash | None:
    """The last crash in what the board said. Several signs belong to one crash, so the most exact
    one counts."""
    text = [line.strip() for line in lines]
    hits = [i for i, line in enumerate(text) if any(s.search(line) for s, *_ in SIGNS)]
    if not hits:
        return None
    first = last = hits[-1]
    while first > 0 and last - first < 60 and not AGAIN.search(text[first - 1]):
        first -= 1  # up to the start before it
    part = text[first:last + 25]
    found = next((line, why, steps) for sign, why, steps in SIGNS
                 for line in part if sign.search(line))
    crash = Crash(*found)
    crash.count = max(1, Counter(re.sub(r"0x[0-9a-f]+|\d+", "#", t, flags=re.I) for t in text)[
        re.sub(r"0x[0-9a-f]+|\d+", "#", crash.line, flags=re.I)])
    whole = "\n".join(part)
    if at := AT.search(whole):
        crash.null = int(at[1] or at[2], 16) < 0x400 and "address that is not allowed" in crash.why
    if trace := TRACE.search(whole):
        places = [int(p, 16) for p in re.findall(r"(?<!:)0x([0-9a-f]{6,8})", trace[1], re.I)]
    else:  # RA is where it goes on after the call, so one byte before is the call
        places = [int(at, 16) - (name.upper() == "RA") for name, at in PLACE.findall(whole)]
    crash.places = [p for p in dict.fromkeys(places) if CODE[0] <= p < CODE[1]][:20]
    if same := SAME.search(whole):
        crash.program = "" if set(same[1]) == {"0"} else same[1].lower()
    return crash


# The line


def program(folder: Path) -> Path | None:
    """The finished program with its names and lines, as the compiler left it."""
    found = [p for p in folder.rglob("*.elf") if "bootloader" not in p.name.lower()]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def is_same(crash: Crash, elf: Path) -> bool | None:
    """Whether this is the program that crashed. None if the board does not tell."""
    if not crash.program:
        return None
    return hashlib.sha256(elf.read_bytes()).hexdigest().startswith(crash.program)


def finder(elf: Path, roots: list[Path]) -> Path | None:
    """The tool that comes with the compiler and knows the line of an address."""
    kind = int.from_bytes(elf.read_bytes()[18:20], "little")
    wanted = {94: r"xtensa-.*addr2line", 243: r"riscv32-.*addr2line", 83: r"avr-addr2line",
              40: r"arm-none-eabi-addr2line"}.get(kind)
    if kind in (3, 62):  # this laptop itself
        return Path(found) if (found := shutil.which("addr2line")) else None
    if not wanted:
        return None
    for root in roots:
        if root.is_dir():
            fits = [p for shape in ("*/tools/*/*/bin/*addr2line*", "*/bin/*addr2line*")
                    for p in root.glob(shape) if re.fullmatch(wanted + r"(?:\.exe)?", p.name)]
            if fits:  # any of the Xtensa ones can read the lines of the others
                return max(fits, key=lambda p: p.stat().st_mtime)
    return None


def where(elf: Path, places: list[int], tool: Path) -> list[Frame]:
    """The functions and lines of these addresses."""
    done = stopping.run([str(tool), "-f", "-C", "-i", "-a", "-e", str(elf), *map(hex, places)], 60,
                        creationflags=NO_WINDOW)
    out, lines = [], done.stdout.decode("utf-8", "replace").splitlines()
    for name, at in zip(lines, lines[1:], strict=False):
        if name.startswith("0x") or not (m := re.fullmatch(
                r"(.+?):(\d+|\?)(?: \(discriminator \d+\))?", at.strip())) or name[1:2] == ":":
            continue
        if m[2] not in ("?", "0") and m[1] != "??":
            out.append(Frame(name.split("(")[0], m[1].replace("\\", "/"), int(m[2])))
    return out


def own_file(frame: Frame, sketch: Path) -> Path | None:
    """The file of the user that a line belongs to. The compiler glues all .ino files of a sketch
    together, so its tool may name the glue instead of the file."""
    path = Path(frame.file)
    if path.name not in (sketch.name, f"{sketch.name}.cpp"):
        here = sketch.parent
        inside = frame.file.lower().startswith(
            str(here).replace("\\", "/").lower().rstrip("/") + "/")
        # A library that is part of a PlatformIO project is not where to look first
        return path if inside and not {".pio", "libdeps"} & set(path.parts) else None
    best, place = 0, sketch
    begins = re.compile(rf"\b{re.escape(frame.function.split('::')[-1])}\s*\([^;{{]*\)\s*\{{")
    for file in sorted(sketch.parent.glob("*.ino")):
        text = file.read_text(encoding="utf-8", errors="replace")
        for m in begins.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            if best < line <= frame.line:
                best, place = line, file
    return place


def told(crash: Crash, frames: list[Frame], sketch: Path | None, unchanged: bool = True) -> str:
    """The answer in words. frames: from where(). unchanged: the files are as they were then."""
    said = [crash.why + (f" {NULL}" if crash.null else "")]
    if crash.count > 2:
        said[0] += f" It happened {crash.count} times."
    own = next(((f, file) for f in frames if sketch and (file := own_file(f, sketch))), None)
    if own:
        frame, file = own
        try:
            text = file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            text = []
        shown = text[frame.line - 1].strip() if unchanged and frame.line <= len(text) else ""
        said.append(f"Line {frame.line} of {file.name}, in {frame.function}()."
                    + (f"\n    {shown}" if shown else ""))
        if frames[0] is not frame:
            said.append(f"The crash itself was in {frames[0].function}(), which that line calls.")
    elif frames:
        said.append(f"It happened inside {frames[0].function}(), in {Path(frames[0].file).name}. "
                    "That is a library, called with something it can't use.")
    said += [f"{n}. {step}" for n, step in enumerate(crash.steps, 1)]
    said.append(f"The board said: {crash.line[:160]}")
    return "\n".join(said)
