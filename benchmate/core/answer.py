"""The answer must not claim more than what happened.

The AI may put the result into words. Whether something worked is decided here, by comparing its
sentences with the steps that were carried out. A sentence that nothing stands for is not said.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from .contracts import CONTRACTS, Risk, Status
from .tasks import State


@dataclass
class Step:
    """One tool that was used, or that the AI tried to use."""

    tool: str
    given: dict = field(default_factory=dict)
    status: Status = Status.VERIFIED
    text: str = ""  # what it said, or what went wrong
    evidence: list[str] = field(default_factory=list)

    @property
    def acts(self) -> bool:
        about = CONTRACTS.get(self.tool)
        return bool(about) and about.risk is not Risk.LOOKS and not self._only_looked()

    def _only_looked(self) -> bool:
        """use_app and the like without steps only show what is there."""
        return self.tool in ("use_app", "browser_open") and not self.given.get("steps")

    def words(self) -> str:
        """For comparing: the tool, and what was clicked or run with it."""
        how = " ".join(str(self.given[k]) for k in ("steps", "action", "command", "label")
                       if self.given.get(k))
        return f"{self.tool} {how}".lower()


HANDS = r"use_app|browser_open|app_step|run_routine"  # these can do anything, so look closer
# The deed: how a request asks for it, how an answer claims it, and which step stands for it. The
# strict ones need just that step. For the others any step that changed something will do.
DEEDS: tuple[tuple[str, str, str, bool], ...] = (
    (r"delete|remove|erase|recycle|get rid of|clear|throw", r"deleted|removed|erased|recycled",
     rf"recycl|delet|remov|clear|edit_|todo|journal|(?:{HANDS}|run_command).*(?:delet|remov|clear)"
     r"|run_command.*uninstall", True),
    (r"send|e-?mail|message|forward|share|reply|text|tell", r"sent|e-?mailed|messaged|forwarded",
     rf"send_|draft_email|(?:{HANDS}).*(?:send|enter|post|submit|share|reply)", True),
    (r"buy|order|purchase|pay|book|check ?out|reserve",
     r"ordered|bought|purchased|paid(?: for)?|booked|reserved",
     rf"(?:{HANDS}).*(?:buy|order|pay|book|check ?out|purchase|reserve|confirm|place)", True),
    (r"move|put|tidy|sort|organi[sz]e|rename", r"moved|renamed|sorted|tidied|organi[sz]ed",
     rf"move_|sort_|edit_|(?:{HANDS}).*(?:drag|move|rename|sort)|workbench", True),
    (r"install|uninstall|update", r"installed|uninstalled|updated",
     rf"run_command|workbench|edit_|todo|note|remember|write_|(?:{HANDS})", True),
    (r"print", r"printed", rf"workbench|(?:{HANDS}).*print|control_laptop", True),
    (r"upload|publish|post", r"uploaded|published|posted",
     rf"run_command|workbench|(?:{HANDS})", True),
    (r"download", r"downloaded", rf"download|datasheet|save_web|(?:{HANDS})|workbench", True),
    (r"remind|schedule", r"scheduled|reminded", r"remind|schedule|todo|send_|(?:use_app)", True),
    (r"make|create|prepare|set up|build|write|type|add|note|save|export|convert|copy|zip|change"
     r"|replace|fix|open|start|launch|close|turn|play|click|press",
     r"made|created|prepared|set up|built|written|wrote|typed|added|noted|saved|exported"
     r"|converted|copied|zipped|changed|replaced|fixed|opened|started|launched|closed|turned"
     r"|played|clicked|pressed", "", False),
)
SOON = r"(?: just| now| also| already| successfully| all| both| then)*"
FIRST = re.compile(
    rf"\bI(?: have|['\u2019]ve)?{SOON} ({'|'.join(d[1] for d in DEEDS)})\b", re.I)
PASSIVE = re.compile(
    rf"\b(?:is|are|was|were|been|it['\u2019]s|got){SOON} ({'|'.join(d[1] for d in DEEDS)})\b", re.I)
START = re.compile(rf"^(?:done[,.:! ]+|okay[,. ]+|all )?({'|'.join(d[1] for d in DEEDS)})\b", re.I)
DONE = re.compile(r"^(?:(?:okay|ok|all right|great)[,. ]+)?(?:it['\u2019]s |it is |that['\u2019]s "
                  r"|all |everything is )?(?:done|finished|all set|completed?|taken care of)\b",
                  re.I)
MAYBE = re.compile(r"\b(?:if|once|when|unless|before|after|until|would|could|should|can|will"
                   r"|want me to|shall i|do you|please|need|needs)\b", re.I)
NOT = re.compile(r"\b(?:not|never|no longer|nothing|without|failed to|yet to be)\b|n['\u2019]t\b",
                 re.I)
ADMITS = re.compile(r"\b(?:not|nothing|failed|fails|unable|declined|cancell?ed|stopped|only"
                    r"|except|left (?:it|them|that)|missing|instead)\b|n['\u2019]t\b", re.I)
# "I made a list" may be the answer itself. A folder is not.
THING = re.compile(r"\b(?:folders?|files?|documents?|reports?|pdfs?|spreadsheets?|sheets?|slides"
                   r"|presentations?|notes?|reminders?|events?|models?|sketch(?:es)?|drafts?"
                   r"|e-?mails?|messages?|desktop|downloads|notepad|word|excel|calendar|to-?do"
                   r"|page|app|window|program|browser|volume|brightness|entry)\b", re.I)
ABOUT_BEFORE = re.compile(r"(?:did|have|has|had|was|were|when|what|which|who|where|is|are|how)\b",
                          re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


def _deed(verb: str) -> tuple[str, str, str, bool]:
    return next(d for d in DEEDS if re.fullmatch(d[1], verb, re.I))


def _asks_for(deed: tuple, request: str) -> bool:
    return bool(re.search(rf"\b(?:{deed[0]})\b", request, re.I))


def _stands(deed: tuple, steps: Iterable[Step]) -> bool:
    """Whether some step that worked is what this claim is about."""
    worked = [s for s in steps if s.status.done]
    if deed[3]:
        return any(re.search(deed[2], s.words()) for s in worked)
    return any(s.acts or re.search(r"find|look|read|show|datasheet|open", s.tool) for s in worked)


def unresolved(steps: list[Step]) -> list[Step]:
    """What did not work and was not done in another try either."""
    out = []
    for n, step in enumerate(steps):
        if not step.acts or step.status.done:
            continue
        if step.status is Status.DECLINED or not any(
                later.tool == step.tool and later.status.done for later in steps[n + 1:]):
            out.append(step)
    kept: dict[str, Step] = {f"{s.tool} {s.status}": s for s in out}  # five tries are one problem
    return list(kept.values())


def false_claim(sentence: str, request: str, steps: list[Step],
                before: Callable[[], list[Step]] = list) -> bool:
    """Whether this sentence says that something was done which was not."""
    sentence = sentence.strip()
    if not sentence or sentence.endswith("?"):
        return False
    bad = unresolved(steps)
    for claim, own in ((FIRST, True), (START, False), (PASSIVE, False)):
        for match in claim.finditer(sentence):
            ahead = sentence[:match.start()]
            if MAYBE.search(ahead) or not own and NOT.search(ahead + sentence[
                    match.start():match.start(1)]):
                continue
            verb = match[1]
            deed = _deed(verb)
            if not own and not _asks_for(deed, request) and not any(
                    re.search(deed[2] or "$^", s.words()) for s in bad):
                continue  # something it read about, or a state that was asked for
            if not deed[3] and own and not THING.search(sentence):
                continue
            if _stands(deed, steps):
                continue
            if ABOUT_BEFORE.match(request) and _stands(deed, before()):
                continue
            return True
    if DONE.match(sentence) and not MAYBE.search(sentence):
        acted = any(s.acts and s.status.done for s in steps)
        wanted = any(_asks_for(d, request) for d in DEEDS)
        return bool(bad) or wanted and not acted and not steps
    return False


def doubts(request: str, reply: str, steps: list[Step],
           before: Callable[[], list[Step]] = list) -> list[str]:
    return [s for s in SENTENCE.split(reply) if false_claim(s, request, steps, before)]


def _name(step: Step) -> str:
    from ..agent import describe
    return describe(step.tool, step.given)


def _reason(step: Step) -> str:
    first = next((line for line in step.text.splitlines() if line.strip()), "").strip()
    return first[:200].rstrip(".")


def plainly(steps: list[Step]) -> str:
    """What happened, in words that no AI wrote."""
    good = [s for s in steps if s.acts and s.status.done]
    bad, out = unresolved(steps), []
    refused = [s for s in bad if s.status is Status.DECLINED]
    if refused and len(refused) == len(bad) and not good:
        return "You said no, so I left it as it was."
    for step in bad:
        if step.status is Status.DECLINED:
            out.append(f"Not done, because you said no: {_name(step)}.")
        elif step.status is Status.PARTLY:
            out.append(f"Only partly done: {_name(step)}. {_reason(step)}.")
        else:
            out.append(f"Not done: {_name(step)}. {_reason(step)}.")
    if good:
        shown = [e for s in good for e in s.evidence[:3]] or [_name(s) for s in good]
        out.append(f"Done: {'; '.join(list(dict.fromkeys(shown))[:6])}.")
    return "\n".join(out) or ("That was not done. I did not take any step for it. Try saying it in "
                              "other words, or one part at a time.")


def honest(request: str, reply: str, steps: list[Step],
           before: Callable[[], list[Step]] = list) -> str:
    """The reply if it holds, or what really happened."""
    if doubts(request, reply, steps, before):
        return plainly(steps)
    bad = unresolved(steps)
    if bad and not ADMITS.search(reply):  # it is not wrong, but it hides something
        return f"{reply.rstrip()}\n{plainly(bad)}"
    return reply


def outcome(request: str, reply: str, steps: list[Step]) -> State:
    """How the task ended, from its steps and not from its words."""
    good = any(s.acts and s.status.done for s in steps)
    bad = unresolved(steps)
    if any(s.status is Status.PARTLY for s in bad) or bad and good:
        return State.PARTLY
    if bad:
        return State.CANCELLED if all(s.status is Status.DECLINED for s in bad) else State.FAILED
    if reply == plainly([]):
        return State.FAILED
    return State.COMPLETED


def checked(steps: list[Step]) -> str:
    """For a small mark next to the answer: verified, unverified, or empty if nothing was done."""
    acted = [s for s in steps if s.acts and s.status.done]
    if not acted:
        return ""
    return "verified" if all(s.status is Status.VERIFIED for s in acted) else "unverified"


class Telling:
    """Shows an answer while it is written, sentence by sentence, as long as each one holds."""

    def __init__(self, show: Callable[[str], None], wrong: Callable[[str], bool]):
        self.show, self.wrong = show, wrong
        self.kept, self.shown, self.quiet = "", "", False

    def feed(self, piece: str) -> None:
        self.kept += piece
        while not self.quiet and (end := re.search(r"[.!?](?=\s)|\n", self.kept)):
            sentence, self.kept = self.kept[:end.end()], self.kept[end.end():]
            if self.wrong(sentence):
                self.quiet = True
                return
            self._out(sentence)

    def fresh(self) -> None:
        """Another step begins. What it wrote before was not the answer."""
        self.kept, self.shown, self.quiet = "", "", False

    def finish(self, reply: str) -> None:
        """The rest of the final answer. If it became another one, all of it."""
        if not self.shown:
            return
        said, whole = " ".join(self.shown.split()), " ".join(reply.split())
        if whole == said:
            return
        if whole.startswith(said):
            at = reply.rfind(self.shown.rstrip()[-20:]) + len(self.shown.rstrip()[-20:])
            self._out(reply[at:])
        else:
            self._out(f"\n{reply}")

    def _out(self, text: str) -> None:
        if text:
            self.shown += text
            self.show(text)
