"""Puts names right that speech recognition spells its own way: apps, projects and people.

Ordinary words are left alone. Only what was spoken goes through here, never what was typed."""

from __future__ import annotations

import re
from collections.abc import Callable
from difflib import SequenceMatcher

from .store import Store

# The right name, and other ways it gets heard. The name itself in any capitals always counts.
KNOWN = {
    "Bambu Studio": "bamboo studio|bambu studios|bamboo studios|bamboo's studio|bambo studio"
                    "|bumble studio|bam boo studio",
    "Bambu Lab": "bamboo lab|bamboo labs|bambu labs",
    "Fusion 360": "fusion three sixty|fusion three hundred sixty|fusion 3 60|fusion360"
                  "|fusion three hundred and sixty|fusion 3-60",
    "WhatsApp": "whats app|what's app|what sap|watsapp|whatsup app|whatapp|what's up app|vatsapp",
    "SolidWorks": "solid works|solid work|solidwork",
    "AutoCAD": "auto cad|autocad|auto cat|autocat",
    "Onshape": "onshape", "FreeCAD": "free cad", "TinkerCAD": "tinker cad",
    "OpenSCAD": "open scad|open s cad", "KiCad": "key cad|kai cad|ki cad|kicad|kycad|k i cad",
    "EasyEDA": "easy eda|easy e d a|easyeda", "Altium": "altium",
    "PrusaSlicer": "prusa slicer|pressure slicer|prussia slicer", "Cura": "cura",
    "OrcaSlicer": "orca slicer|orcas slicer", "SketchUp": "sketch up", "KeyShot": "key shot",
    "MATLAB": "mat lab|matlab", "Simulink": "simulink|sim you link|simu link",
    "LabVIEW": "lab view|labview", "Ansys": "ansys|ansis", "Arduino IDE":
        "arduino ide|arduino i d e|our dweeno ide|arduino ide|ardino ide|arduino idea",
    "Arduino": "our dweeno|ardweeno|ardino|ardwino", "PlatformIO": "platform io|platform i o",
    "ESP32": "esp 32|esp thirty two|e s p 32|e s p thirty two|esp-32",
    "ESP8266": "esp 8266|e s p 8266", "Raspberry Pi": "raspberry pie|raspberry pi|rasberry pi",
    "VS Code": "vs code|v s code|vscode|vs-code|v.s. code|bs code|visual studio code|vias code",
    "GitHub": "git hub|get hub|github", "GitLab": "git lab|gitlab", "Git Bash": "git bash",
    "PyCharm": "pie charm|py charm", "Jupyter": "jupiter notebook|jupyter",
    "Stack Overflow": "stack over flow|stackoverflow", "Docker": "docker",
    "ChatGPT": "chat gpt|chat g p t|chat gbt|chat gp t|chad gpt|chat gtp|chatgpt|chat-gpt",
    "Claude": "claud", "Gemini": "gemini",
    "Perplexity": "perplexity", "Copilot": "co pilot|co-pilot|copilot",
    "YouTube": "you tube|youtube|u tube|you-tube", "LinkedIn": "linked in|linkedin|link din",
    "Instagram": "insta gram|instagram", "Facebook": "face book|facebook",
    "Pinterest": "pinterest|pin interest", "Reddit": "reddit|read it dot com",
    "Netflix": "net flix|netflix", "Spotify": "spot ify|spotify|spotty fi|spotif",
    "Hotstar": "hot star|hotstar", "Flipkart": "flip cart|flipkart|flip kart",
    "Discord": "dis cord|discord", "Telegram": "tele gram|telegram", "Slack": "slack",
    "Microsoft Teams": "microsoft teams|ms teams|m s teams", "Zoom": "zoom",
    "Google Meet": "google meet|google meat", "Gmail": "g mail|gee mail|gmail|g-mail",
    "Google Drive": "google drive", "Google Docs": "google docs|google dogs|google dox",
    "Google Sheets": "google sheets|google sheet", "Google Maps": "google maps",
    "OneDrive": "one drive|onedrive", "OneNote": "onenote", "Dropbox": "drop box",
    "PowerPoint": "power point|powerpoint|power-point", "Excel": "excel",
    "Outlook": "outlook", "Notepad": "note pad|notepad", "PowerShell": "power shell",
    "File Explorer": "file explorer|files explorer", "Task Manager": "task manager",
    "Obsidian": "obsidian", "Notion": "notion", "Figma": "figma|fig ma",
    "Canva": "canva|can va|kanva", "Photoshop": "photo shop|photoshop",
    "Illustrator": "illustrator", "Premiere Pro": "premier pro|premiere pro|premier probe",
    "After Effects": "after effects", "DaVinci Resolve":
        "da vinci resolve|davinci resolve|da vinci's resolve|the vinci resolve",
    "CapCut": "cap cut|capcut|cab cut", "Blender": "blender", "Unity Hub": "unity hub",
    "Unreal Engine": "unreal engine|on real engine", "OBS Studio": "obs studio|o b s studio|obs",
    "VLC": "vlc|v l c", "WinRAR": "win rar|win raar", "AnyDesk": "any desk", "TeamViewer":
        "team viewer", "Thingiverse": "thing averse|thingy verse|thingiverse",
    "MakerWorld": "maker world|makerworld", "Printables": "printable's",
    "step file": "steph file|stepped file", "STL": "stl|s t l|estial|st l",
    "Wi-Fi": "wifi|wi fi|why fi", "Bluetooth": "blue tooth|bluetooth",
}
SPELLINGS = {alias: name for name, others in KNOWN.items()
             for alias in (name.lower(), *others.split("|"))}
KNOWN_AS = re.compile(r"(?<![\w.])(?:%s)(?![\w-]|\.\w)" % "|".join(
    re.escape(a) for a in sorted(SPELLINGS, key=len, reverse=True)), re.I)
# Two words that ran into each other, only where a name follows that settles it
RUN_ON = (
    (re.compile(r"\.sdl\b", re.I), ".stl"),
    # Nobody tells it what they did: "Moved the report" was "move the report"
    (re.compile(r"^(move|rename|close|export|minimize|maximize)d (?=the |my |all |this )", re.I),
     r"\1 "),
    (re.compile(r"^(open)ed (?=the |my |this )", re.I), r"\1 "),
    (re.compile(r"\b(?:in|en)[ -]?fusion (?:360|three sixty)\b", re.I), "in Fusion 360"),
    (re.compile(r"\b(?:han|hian|hyon|hy on|hi and|highland|high(?: on| and| in)?)"
                r" what'?s ?app\b", re.I), "hi on WhatsApp"),
    (re.compile(r"\bhigh (on|in|via) what'?s ?app\b", re.I), r"hi \1 WhatsApp"),
)
# After these comes the name of a program, project or person
BEFORE_NAME = re.compile(
    r"\b(?:open|start|launch|close|quit|exit|switch to|go to|bring up|use|in|into|onto|on|with"
    r"|using|to|from|minimi[sz]e|maximi[sz]e|of|for) (?:the |my )?", re.I)
BEFORE_PERSON = re.compile(
    r"\b(?P<sure>message|text|whatsapp|e-?mail|mail|call|tell|ping)? ?"
    r"(?(sure)|\b(?:to|from) )(?P<name>[A-Za-z]{3,})\b", re.I)
COMMON = set("""the a an it this that these those my your our their his her me him them us you all
any some one two new old last next first file files folder folders document documents download
downloads desktop picture pictures photo photos video videos music report message messages mail
email letter page tab window screen app apps program browser chrome edge word excel paint notes
note list calendar clock time timer reminder reminders report review work home back front left
right up down top bottom here there now today tomorrow morning evening night monday tuesday
wednesday thursday friday saturday sunday settings store camera search find open close send make
create copy paste move rename delete save print write read type show tell call ask say said what
when where who how why which and or but not with from into about hello thanks thank please sure yes
no okay everyone everybody someone anyone team mum mom dad bro sir call called name names text
design other thing model project part parts test meeting class lecture""".split())
VERBS = set("open close start send make create copy move rename delete search find play show "
            "message call email set turn take export import go".split())
SPELLED = re.compile(r"\b(?:[A-Za-z][ .-]+){2,}[A-Za-z]\b\.?")
MEANT = re.compile(
    r"(?:(?:no|nope|sorry|actually|wait)[,. ]+)*(?:(?:i|we) (?:said|meant)|(?<=[ ,.])i mean"
    r"|i was saying"
    r"|it(?:'s| is) (?:called|spelled|spelt)|the name is) (?P<right>.+?)"
    r"(?:,? not (?P<wrong>.+))?", re.I)
NOT_THIS = re.compile(r"(?:no[,. ]+)?not (?P<wrong>[^,]+?)(?:,| but) (?:it's |but )?(?P<right>.+)",
                      re.I)
CORRECTS = re.compile(f"(?:{MEANT.pattern})|(?:{NOT_THIS.pattern})".replace("?P<right>", "?:")
                      .replace("?P<wrong>", "?:"), re.I)
WHEN_I_SAY = re.compile(r"when i say (?P<wrong>.+?),? (?:i mean|it means|that means|write)"
                        r" (?P<right>.+)", re.I)


# Words that speech recognition writes for a number. They only count where a number has to be.
FOR_NUMBERS = {"won": 1, "too": 2, "to": 2, "tree": 3, "free": 3, "for": 4, "fore": 4, "sex": 6,
               "heaven": 7, "ate": 8, "nein": 9, "tin": 10, "tan": 10, "tenty": 20, "twendy": 20,
               "dirty": 30, "thirsty": 30, "fourty": 40, "fitty": 50, "fifthy": 50, "fiddy": 50,
               "stee": 60, "sixtee": 60, "sticks": 60, "seventee": 70, "ad": 80, "a.d": 80,
               "eddy": 80, "addy": 80, "ady": 80, "eighte": 80, "ninetie": 90, "nighty": 90}
WRONG_NUMBER = "|".join(sorted(map(re.escape, FOR_NUMBERS), key=len, reverse=True))
NEEDS_NUMBER = re.compile(
    rf"(?:(?<=% of )|(?<=percent of )|(?<=volume to )|(?<=brightness to )|(?<=timer for )"
    rf"|(?<=remind me in ))(?P<a>{WRONG_NUMBER})"
    r"(?=\W*$|\.? (?:percent|seconds?|minutes?|hours?)\b)", re.I)


def sound(text: str) -> str:
    """Roughly how a name sounds. Names that are often mixed up come out the same."""
    text = re.sub(r"[^a-z]", "", text.lower())
    for old, new in (("ph", "f"), ("ck", "k"), ("sch", "s"), ("sh", "s"), ("x", "ks"), ("q", "k"),
                     ("c", "k"), ("z", "s"), ("d", "t"), ("v", "b"), ("p", "b"), ("g", "j")):
        text = text.replace(old, new)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouhyw]", "", text))


def alike(one: str, other: str) -> float:
    return SequenceMatcher(None, _squash(one), _squash(other)).ratio()


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def unspelled(text: str) -> str:
    """A-V-I-O-N and "A V I O N" as Avion."""
    def word(m: re.Match) -> str:
        letters = re.sub(r"[^A-Za-z]", "", m[0])
        return letters.capitalize() if len(letters) > 3 else letters.upper()
    return SPELLED.sub(word, text)


class Names:
    def __init__(self, store: Store, own: Callable[[], list[str]] = list):
        self.store = store
        self.own = own  # programs and projects on this laptop

    # What was learned

    def learned(self) -> dict[str, str]:
        return dict(self.store.rows("SELECT wrong, right FROM words"))

    def learn(self, wrong: str, right: str) -> bool:
        """False for ordinary words. Those mean something else the next time."""
        wrong = " ".join(wrong.lower().split()).strip(" .,!?")
        words = wrong.split()
        if not words or len(wrong) < 3 or wrong == right.lower() or all(
                w in COMMON for w in words):
            return False
        self.store.run("INSERT OR REPLACE INTO words VALUES (?,?)", wrong, right.strip(" .,!?"))
        return True

    def met(self, person: str) -> None:
        """Somebody the user really wrote to."""
        if re.fullmatch(r"[^\W\d_][\w .'-]{1,40}", person):
            self.store.run("INSERT OR IGNORE INTO people VALUES (?)", person)

    def whole(self, person: str) -> str:
        """"Ravi" is Ravi Kumar, if only one Ravi is known."""
        fits = [p for p in self.people() if p.lower().split()[:1] == person.lower().split()
                or p.lower() == person.lower()]
        return fits[0] if len(fits) == 1 else person

    def people(self) -> list[str]:
        return [name for (name,) in self.store.rows("SELECT name FROM people")]

    # Putting right what was heard

    def fix(self, text: str) -> str:
        text = unspelled(text)
        for pattern, right in RUN_ON:
            text = pattern.sub(right, text)
        for wrong, right in sorted(self.learned().items(), key=lambda pair: -len(pair[0])):
            text = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", lambda m, r=right: r, text,
                          flags=re.I)
        text = KNOWN_AS.sub(lambda m: SPELLINGS[m[0].lower()], text)
        text = NEEDS_NUMBER.sub(lambda m: str(FOR_NUMBERS[m["a"].lower()]), text)
        return self._people(self._own(text))

    def _own(self, text: str) -> str:
        names = {n for n in self.own() if len(_squash(n)) >= 5}
        if not names:
            return text
        at = 0
        while found := BEFORE_NAME.search(text, at):
            at = found.end()
            words = list(re.finditer(r"[\w'.+-]+", text[at:at + 80]))[:4]
            for count in range(len(words), 0, -1):
                start, end = at + words[0].start(), at + words[count - 1].end()
                heard = text[start:end].rstrip(".")
                if name := self._closest(heard, names):
                    text = text[:start] + name + text[start + len(heard):]
                    at = start + len(name)
                    break
        return text

    @staticmethod
    def _closest(heard: str, names: set[str]) -> str:
        if heard in names or SPELLINGS.get(heard.lower()) == heard or all(
                w in COMMON for w in heard.lower().split()):
            return ""
        best = max(names, key=lambda n: alike(heard, n))
        close = alike(heard, best)
        words, right = heard.lower().split(), {_squash(w) for w in best.split()}
        if close < 1 and any(_squash(w) not in right and (w in COMMON or w in VERBS)
                             for w in (words[0], words[-1])):
            return ""  # "Notepad add" is Notepad, and then something to add
        if any(_squash(" ".join(words[:n])) in map(_squash, names) for n in range(1, len(words))):
            return ""
        return best if close == 1 or close >= 0.78 and sound(heard) == sound(best) else ""

    def _people(self, text: str) -> str:
        first = {p.split()[0].lower(): p.split()[0] for p in self.people()}

        def right(m: re.Match) -> str:
            name = m["name"]
            if name.lower() in first or name.lower() in COMMON or not (
                    m["sure"] or name[0].isupper()) or name.lower() in SPELLINGS:
                return m[0]
            same = [n for n in first.values()
                    if sound(n) == sound(name) and n[0].lower() == name[0].lower()]
            return m[0][:-len(name)] + same[0] if len(same) == 1 else m[0]
        return BEFORE_PERSON.sub(right, text) if first else text

    # "No, I said Avion"

    def correction(self, text: str, last: str) -> tuple[str, str] | None:
        """If the user corrects a word: what to do now ("" for nothing), and what to answer."""
        said = unspelled(" ".join(text.split())).strip(" .!?")
        if m := WHEN_I_SAY.fullmatch(said):
            if self.learn(m["wrong"], m["right"]):
                return "", f"Okay. When I hear \"{m['wrong']}\", I'll take it as {m['right']}."
            return "", f"\"{m['wrong']}\" is too common a word to always mean something else."
        if not last or not (m := MEANT.fullmatch(said) or NOT_THIS.fullmatch(said)):
            return None
        right, wrong = m["right"].strip(" ,\"'"), (m["wrong"] or "").strip(" ,\"'")
        words = right.split()
        if len(words) > 4:
            return right, ""  # the whole request once more
        if len(words) > 1 and words[0].lower() in VERBS:
            return right, ""
        if all(w.lower() in COMMON for w in words):
            return None  # "I meant the other one" is about something else
        wrong = wrong if wrong and wrong.lower() in last.lower() else self._misheard(last, right)
        if not wrong:
            return (right, "") if len(words) > 1 else None
        if wrong.lower() == right.lower():
            return "", (f"I heard \"{right}\" again. Spell it for me, letter by letter, or type "
                        f"\"I meant\" and the name.")
        again = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", lambda m: right, last, flags=re.I)
        kept = self.learn(wrong, right)
        return again, f"\"{wrong}\" means {right} from now on" if kept else ""

    @staticmethod
    def _misheard(last: str, right: str) -> str:
        """The words of the last request that sound most like the right ones."""
        words, best = re.findall(r"[\w'.-]+", last), (0.0, "")
        size = len(right.split())
        for count in {max(1, size - 1), size, size + 1}:
            for i in range(len(words) - count + 1):
                heard = " ".join(words[i:i + count])
                score = alike(heard, right) + 0.3 * (sound(heard) == sound(right) != "")
                best = max(best, (score, heard))
        return best[1] if best[0] >= 0.55 else ""
