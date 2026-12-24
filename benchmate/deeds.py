"""Whether every part of a request was really done. A small AI likes to stop after the first part
and to say that all of it is done, so this compares its steps with the words of the request."""

from __future__ import annotations

import re

# What a part of a request starts with, and what the name of a tool or a step in a program for it
# has in it
DEEDS = {
    r"add|append|insert|put": r"add|put|append|insert|todo|edit|move|\bnote|paste|plus",
    r"send|message|e-?mail|forward|share|reply to": r"send|mail|message|share|reply",
    r"note|jot|log": r"note|jot|log|todo|journal|writ|put_text|edit|remember|document",
    # "Write me a poem" is answered by the words themselves, "write it into Notepad" is not
    r"(?:write|type|draft)(?= .*\b(?:in|into|to|as|on)\b.*\b(?:notepad|word|excel|docs?|document"
    r"|file|pdf|notes?|list|sheet|powerpoint|slides|journal|clipboard|page|chat|field|box|report"
    r"|e-?mail|whatsapp)\b)": r"writ|type|put_text|note|todo|journal|edit|draft|document|sheet"
                              r"|presentation|send|clipboard",
    r"save|export": r"save|export|writ|document|sheet|presentation|pdf|download|convert|screenshot"
                    r"|move|put_text",
    r"open|start|launch": r"open|start|use_app|browser|click|control",
    r"search|google": r"search|type|find|research|read|browser",
    r"click|press|tick": r"click|press|open|tick|select",
    r"move": r"move|drag|sort",
    r"rename": r"rename|move",
    r"delete|remove": r"delet|remov|recycl|edit|clear|forget|done",
    r"copy": r"copy|copied|clipboard|read|put|paste|move|type",
    r"paste": r"paste|put_text|type|ctrl\+v",
    r"download": r"download|save",
    r"remind": r"remind|schedul",
    r"convert": r"convert|writ|edit",
    r"zip": r"zip", r"close": r"clos|alt\+f4|ctrl\+w", r"play": r"play|control|open|click",
    r"(?:take|make) a screenshot": r"screenshot|control|capture",
    r"(?:make|create|prepare)(?= .*\b(?:report|document|sheet|slides?|presentation|pdf|word|excel"
    r"|folder|file)\b)": r"make|creat|writ|document|sheet|presentation|pdf|move|folder|save"
                              r"|research|report|analys|convert|todo|note",
}
QUOTED = r"\"[^\"]*\"|\u201c[^\u201d]*\u201d"
_PARTS = re.compile(r"[,;.!?](?=\s|$)|\b(?:and then|then|and|after that|also)\b", re.I)
_BEFORE = re.compile(r"\s*(?:(?:please|now|also|next|finally|just|can you|could you|would you"
                     r"|i want you to|you|to|it and)\s+)*", re.I)
CLAIM = re.compile(
    r"\bI(?: have|'ve|\u2019ve)?(?: just| now| also)? (?:added|sent|saved|moved|renamed|deleted"
    r"|removed|opened|copied|pasted|downloaded|converted|closed|scheduled|typed|clicked)\b", re.I)


def missing(request: str, done: list[tuple[str, object]]) -> list[str]:
    """The parts of a request for which no step was made, in its own words."""
    steps = " ".join(_step(name, given) for name, given in done)
    out = []
    for part in _parts(request):
        for verb, evidence in DEEDS.items():
            if re.match(rf"(?:{verb})\b", part, re.I):
                if not re.search(evidence, steps, re.I):
                    out.append(part)
                break
    return out


def _step(name: str, given) -> str:
    """What was done, without the names and texts it was done with: "notes.txt" is no note."""
    if not isinstance(given, dict):
        return f"{name} {given}"
    how = " ".join(str(given[k]) for k in ("steps", "action", "command") if given.get(k))
    return f"{name} {re.sub(QUOTED, '', how)}"


def _parts(request: str) -> list[str]:
    """Without what is in quotes, because that is what to write and not what to do."""
    request = re.sub(rf"{QUOTED}|\b(?:saying|that says)\b.*", "", request)
    return [part for piece in _PARTS.split(request)
            if (part := _BEFORE.sub("", piece, count=1).strip())]


def reminder(request: str, done: list, answer: str) -> str:
    """What to tell the AI before its answer counts, or '' if nothing seems to be left."""
    left = missing(request, done)
    if not done and CLAIM.search(answer) and left:
        return ("You have not used any tool for this, so nothing was done yet. Do it now, or say "
                "plainly that it was not done.")
    if not left or not done:
        return ""
    listed = " and ".join(f'"{part}"' for part in left[:3])
    return (f"Before you answer: I see no step for {listed}. If that is still open, do it now. If "
            "it is done already or cannot be done, answer the user again and say so.")
