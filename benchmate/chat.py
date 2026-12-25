"""Talks to free AI: Ollama on this laptop, or any service with the same chat API.

Small models need help that large ones don't: fewer tools to choose from, short tool results, old
results cleared away, and a stop when they repeat themselves.
"""

from __future__ import annotations

import contextlib
import functools
import http.client
import json
import queue
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator

from . import deeds, stopping
from .agent import Agent, AgentError
from .config import Config

GROUP_WORDS = {
    "engineering": r"calculat|formula|force|torque|stress|weight|density|screw|bolt|thread|drill"
                   r"|tolerance|bearing|material|pla\b|petg|filament|print|stl|3mf|resistor|wire"
                   r"|volt|amp|current|power|battery|lipo|i2c|pins?\b|datasheet|sensor|csv|graph"
                   r"|plot|chart|measure|drone|motor|propeller|thrust|gear|spring|beam",
    "desktop": r"apps?|program|window|click|type|press|button|chrome|edge|firefox|excel|word"
               r"|powerpoint|notepad|studio|import|load|volume|brightness|mute|play|pause|lock"
               r"|sleep|shut|restart|screen|clipboard|copy|paste|command|terminal|open|settings"
               r"|minimi|maximi|close|switch|spotify",
    "web": r"search|web|online|research|price|cost|latest|news|page|https?:|download|internet|buy"
           r"|compare|datasheet|find out|look up|who|when did|what is|table|best",
    "browser": r"browser|click|log ?in|sign ?in|fill",
    "mail": r"e-?mails?|mail|inbox|reply|draft|unread|gmail|whats ?app|messag|text|tell|send",
    "project": r"project|work(s|ed|ing)|chang|broke|firmware|sketch|serial|sensor|board|esp32"
               r"|arduino|com\d|record|readings?|last good|restore|site|portfolio",
    "brain": r"every|daily|schedul|remind|routine|morning|automat|remember|forget|recall|know"
             r"|last (time|week|month)|earlier|before|yesterday|to-?dos?|list|note|task|tomorrow"
             r"|excel|sheet|table|presentation|slides?|powerpoint|pdf|zip|word|document|letter",
}


# These say themselves what they did. If that was the whole request, the AI need not be asked a
# second time only to repeat it, which saves half of the time and half of the free limit.
SAYS_IT_ALL = {
    "start_app", "open_url", "open_path", "open_settings", "control_laptop", "open_file_in_app",
    "remind", "note", "schedule", "tell_me_when", "send_email", "send_whatsapp", "draft_email",
    "write_document", "write_spreadsheet", "make_presentation", "write_text_file", "put_text",
    "research", "make_folder", "edit_pdf", "check_3d_file", "analyse_data",
}
MORE_TO_DO = re.compile(r"\b(?:and|then|after|also|plus|before|when|if|every|each)\b|[,;?]", re.I)
CORE = ("find_tool", "ask_user", "search_files", "web_search", "use_app")
HINTS = {  # words that point at one tool, when neither its name nor its description has them
    "start_app": r"open|start|launch|run", "open_url": r"open|go to|website|site|\.com|youtube",
    "sort_folder": r"organi[sz]e|tidy|mess|sort|clean", "recycle_files": r"delete|remove|trash",
    "open_path": r"open|show", "read_file": r"read|datasheet|tell me|what does|say",
    "laptop_status": r"space|battery|memory|slow|laptop", "check_email": r"e-?mails?|inbox",
    "run_command": r"port|process|command|ip address|version", "windows": r"windows?|which|side",
    "control_laptop": r"dark|bright|volume|loud|screen|screenshot|lock|sleep|shut",
    "tell_me_when": r"shout|when .* (?:done|finished|ready|through)|let me know",
    "remind": r"remind|forget|don't let|in (?:an?|half|\d+) (?:hour|min)|tomorrow",
    "todo": r"to-?do|keep track|still have to|buy|list", "journal": r"log|journal|diary",
    "send_whatsapp": r"whats ?app|tell|let \w+ know|messag|send", "read_chat": r"messag|whats ?app",
    "draft_email": r"draft|e-?mail|reply", "send_email": r"e-?mail|mail|send",
    "write_document": r"word|document|report|letter|pdf|essay|page", "put_text": r"add|write|put|"
    r"notepad", "write_spreadsheet": r"excel|sheet|table|expenses|total|csv", "make_presentation":
    r"slides?|presentation|powerpoint|deck", "research": r"re?sea?rch|report|best|compare|which",
    "read_web_page": r"https?:|page|article", "save_web_tables": r"table", "download_file":
    r"download", "browser_open": r"book|sign up|form|log ?in", "schedule": r"every|daily|at \d",
    "record_serial": r"com\d|serial|readings?|board", "what_changed": r"stopped|broke|different",
    "check_websites": r"website|portfolio|site", "move_files": r"move|rename|copy|live in",
    "make_folder": r"folder|director(?:y|ies)",
    "clipboard": r"clipboard|copied|copy|paste", "write_text_file": r"\.\w{2,4}\b|file|code",
    "open_file_in_app": r"import|load|slicer|studio|print", "fusion": r"fusion|design|export",
    "recall": r"last|before|earlier|yesterday|did (?:we|i|you)", "edit_file": r"change|replace|add",
    "convert_to_pdf": r"pdf", "edit_pdf": r"pdf|merge|pages?", "zip_files": r"zip|pack|compress",
    "calculate": r"calculat|how much|\d ?(?:mm|cm|kg|g|v|a|w|n|nm|mpa|rpm"
    r"|volts?|amps?|watts?|ohms?)\b", "formula": r"formula|calculat|force|torque|stress|bend",
    "engineering_table": r"screw|bolt|thread|drill|bearing|material|resistor|wire|pins?|i2c",
    "check_3d_file": r"stl|3mf|print|filament|slice", "analyse_data": r"csv|graph|plot|chart|data",
    "datasheet": r"datasheet|sensor|chip",
    "list_folder": r"folder|downloads|documents|files", "note": r"note", "remember": r"remember",
}
HINTS["move_files"] += r"|put .*(?:folder|documents|downloads|desktop)"
HINTS["windows"] += r"|close (?:all|every)|except"
QUIET = 8  # seconds without a word from the AI, before the user is told what it waits for
FEW = 11  # tools for an AI with a small free limit, where every one of them costs
# The AI on the laptop reads slowly, but remembers what it has read as long as that stays the same.
# So it always gets these, and what else fits a request is described in the request itself.
STEADY = ("find_tool", "ask_user", "search_files", "read_file", "open_path", "start_app",
          "open_url", "use_app", "web_search", "research", "put_text", "write_document",
          "calculate")
EXTRA = 8
OTHER_TOOL = {"type": "function", "function": {
    "name": "other_tool",
    "description": "Calls one of the more tools that a request or find_tool lists.",
    "parameters": {"type": "object", "properties": {
        "tool": {"type": "string", "description": "Its name."},
        "input": {"type": "object", "description": "What goes in the brackets, by name."},
    }, "required": ["tool", "input"]}}}


END = {"end": True}  # the service says itself that the answer is complete


class Unavailable(AgentError):
    """Offline, overloaded or over the free limit: another AI could still answer."""


class Broken(Unavailable):
    """The line ended in the middle of an answer. Half an answer is none."""


class Line:
    """The connection to the AI. Stop cuts it, which also ends the work on the other side."""

    def __init__(self):
        self.socket: socket.socket | None = None
        self.over = False

    def open(self, request: urllib.request.Request, timeout: float):
        def noted(kind):
            def make(*given, **options):
                connection = kind(*given, **options)
                connect = connection.connect

                def and_note():
                    connect()
                    self._hold(connection.sock)
                connection.connect = and_note
                return connection
            return make

        class Plain(urllib.request.HTTPHandler):
            def http_open(self, asked):
                return self.do_open(noted(http.client.HTTPConnection), asked)

        class Secure(urllib.request.HTTPSHandler):
            def https_open(self, asked):
                return self.do_open(noted(http.client.HTTPSConnection), asked, context=_trust())
        return urllib.request.build_opener(Plain, Secure).open(request, timeout=timeout)

    def _hold(self, open_socket: socket.socket) -> None:
        self.socket = open_socket
        if self.over:
            self.cut()

    def cut(self) -> None:
        self.over = True
        if self.socket:
            with contextlib.suppress(OSError, ValueError):
                self.socket.shutdown(socket.SHUT_RDWR)


@functools.cache
def _trust() -> ssl.SSLContext:
    return ssl.create_default_context()


class ChatClient:
    """Streams one reply at a time from a /chat/completions endpoint."""

    def __init__(
        self, config: Config, key: str = "", backup: ChatClient | None = None,
        on_switch: Callable[[str], None] = lambda text: None,
        on_wait: Callable[[str], object] = lambda text: None,
    ):
        self.config = config
        self.key = key
        self.backup = backup  # takes over when this one is offline or out of its free limit
        self.on_switch = on_switch
        self.on_wait = on_wait  # told when nothing will happen for a while, and why
        self.warm_for: tuple | None = None  # what the local AI has already read
        # A laptop runs one reply at a time. Tasks beyond that wait their turn.
        self.gate = threading.Semaphore(1 if config.is_local else 3)

    def send(
        self, messages: list[dict], tools: list[dict] | None = None,
        on_text: Callable[[str], None] = lambda t: None,
        stop: threading.Event | None = None, limit: int = 0,
    ) -> tuple[str, list[dict], str]:
        """Returns the text, the tool calls and the finish reason."""
        small = self.config.is_local or self.config.provider == "groq"
        body = {
            "model": self.config.model_name, "messages": messages, "stream": True,
            "temperature": 0.2, "max_tokens": limit or (2048 if small else 8192),
        }
        if tools:
            body["tools"] = tools
        if self.config.is_local:
            body["reasoning_effort"] = "none"  # thinking aloud takes minutes on a laptop
        elif "gpt-oss" in self.config.model_name:
            body["reasoning_effort"] = "low"
        while not self.gate.acquire(timeout=stopping.LOOK):
            if stop and stop.is_set():
                return "", [], "stopped"
        try:
            if self.config.is_local and not tools:
                self.warm_for = None  # this pushes the instructions out of its memory
            try:
                return self._answer(body, on_text, stop)
            except Broken:
                if stop and stop.is_set():
                    return "", [], "stopped"
                # Once more, and quietly: the start of the answer was shown already
                return self._answer(body, lambda piece: None, stop)
        except Unavailable as error:
            if self.backup is None or (stop and stop.is_set()):
                raise
            if self.backup.config.is_local:
                self.on_switch(f"{error} Using the AI on this laptop. Its first answer can take "
                               "a minute or two.")
            else:
                self.on_switch(f"{error} Using {self.backup.config.model_name} instead.")
        finally:
            self.gate.release()
        return self.backup.send(messages, tools, on_text, stop, limit)

    def warm(self, system: str, tools: list[dict]) -> None:
        """Let the local AI read its instructions ahead of time. That takes most of a minute on a
        laptop, and afterwards each request only costs its own few words."""
        if self.warm_for == (system, len(tools)):
            self._keep_loaded()
            return
        if not self.gate.acquire(blocking=False):
            return  # busy with a request, which warms it up as well
        try:
            messages = [{"role": "system", "content": system}, {"role": "user", "content": "hi"}]
            body = {
                "model": self.config.model_name, "messages": messages, "tools": tools,
                "stream": True, "max_tokens": 1, "reasoning_effort": "none", "temperature": 0.2,
            }
            self._answer(body, lambda text: None, None)
            self.warm_for = (system, len(tools))
        finally:
            self.gate.release()
        self._keep_loaded()

    def _keep_loaded(self) -> None:
        """Ollama forgets a model after five quiet minutes. Ask it to stay for half an hour."""
        root = self.config.base_url.removesuffix("/v1")
        body = json.dumps({"model": self.config.model_name, "keep_alive": "30m"}).encode()
        request = urllib.request.Request(
            f"{root}/api/generate", body, {"Content-Type": "application/json"}
        )
        try:
            urllib.request.urlopen(request, timeout=60).close()
        except OSError:
            pass  # another local server than Ollama

    def ask(self, prompt: str, stop: threading.Event | None = None) -> str:
        # Small models sometimes ramble on for minutes, so cut them off.
        limit = 900 if self.config.is_local else 0
        messages = [{"role": "user", "content": prompt}]
        text, _, reason = self.send(messages, stop=stop, limit=limit)
        if reason == "length" and "\n" in text:
            text = text[:text.rindex("\n")]
        if reason == "stopped":
            raise stopping.Stopped
        if not text:
            raise AgentError("The AI gave an empty answer. Try again.")
        return text

    def _patience(self) -> float:
        """How many seconds to wait for a free limit before the next AI is asked instead."""
        if self.backup is None:
            return 60
        # Starting the AI on the laptop takes longer than most waits, so that comes last.
        return 35 if self.backup.config.is_local and not self.backup.warm_for else 3

    def _open(self, body: dict, stop: threading.Event | None, line: Line, say: Callable):
        headers = {"Content-Type": "application/json", "User-Agent": "Benchmate"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(
            f"{self.config.base_url}/chat/completions", json.dumps(body).encode(), headers
        )
        patience = self._patience()
        for attempt in range(4):
            try:
                return line.open(request, 600 if self.config.is_local else 30)
            except urllib.error.HTTPError as error:
                detail = _error_text(error)
                if error.code in (429, 500, 502, 503) and attempt < 3:
                    wait = _wait_time(error, attempt)
                    if wait <= patience:
                        if wait > 2:
                            say(f"The free limit of the AI is used up for the moment. It goes on "
                                f"in {wait:.0f} seconds.")
                        patience -= wait
                        if (stop or threading.Event()).wait(wait):
                            raise AgentError("Stopped.") from error
                        continue
                kind = Unavailable if error.code in (413, 429, 500, 502, 503) else AgentError
                raise kind(self._explain(error.code, detail)) from error
            except (OSError, http.client.HTTPException) as error:
                raise Unavailable(self._unreachable()) from error
        raise AssertionError("unreachable")

    def _explain(self, code: int, detail: str) -> str:
        if code in (401, 403):
            return f"{self.config.provider} refused the key. Check it in Settings. ({detail})"
        if code == 404:
            if self.config.is_local:
                return "The AI is not installed. Click Install in Settings > AI."
            return f"{self.config.provider} has no model {self.config.model_name}. ({detail})"
        if code == 429:
            return "The free limit is used up for now. Wait, or switch AI in Settings."
        return f"The AI returned error {code}: {detail}"

    def _unreachable(self) -> str:
        if self.config.is_local:
            return ("The AI on this laptop is not running. Start Ollama, or click Install in "
                    "Settings > AI.")
        return f"Could not reach {self.config.provider}. Check your internet connection."

    def _answer(self, body: dict, on_text, stop) -> tuple[str, list[dict], str]:
        """One reply. It is read on a thread of its own: the first word can take a minute, and
        Stop must not have to wait for it."""
        line, events = Line(), queue.SimpleQueue()

        def read() -> None:
            try:
                with self._open(body, stop, line, events.put) as response:
                    for event in self._events(response):
                        events.put(event)
                events.put(None)
            except BaseException as error:
                events.put(error)
        threading.Thread(target=read, daemon=True, name="ai").start()
        text, calls, reason, quiet, came = "", {}, "", time.monotonic() + QUIET, False
        ended = False
        while True:
            try:
                event = events.get(timeout=stopping.LOOK)
                quiet = time.monotonic() + QUIET
            except queue.Empty:
                event = {}
                if time.monotonic() > quiet:
                    quiet += 86400
                    event = f"Waiting for the AI ({self.config.model_name})."
            if stop and stop.is_set():
                line.cut()
                return text, [], "stopped"
            if event is None:
                if not came:  # a login page of the Wi-Fi, for example, or a service that is closed
                    raise Unavailable(f"{self.config.provider.capitalize()} sent no answer.")
                if not reason and not ended:
                    raise Broken("The connection to the AI broke off in the middle of an answer.")
                return _without_thoughts(text), list(calls.values()), reason
            if isinstance(event, str):
                self.on_wait(event)
                continue
            if isinstance(event, BaseException):
                raise event
            if event == END:
                ended = True
                continue
            if event.get("error"):
                raise AgentError(f"The AI stopped with an error: {event['error']}")
            came = came or "choices" in event
            for choice in event.get("choices") or []:
                reason = choice.get("finish_reason") or reason
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    text += delta["content"]
                    on_text(delta["content"])
                for part in delta.get("tool_calls") or []:
                    _merge(calls, part)

    def _events(self, response) -> Iterator[dict]:
        try:
            for line in response:
                if line.startswith(b"data:"):
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        yield END
                        return
                    yield json.loads(data)
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise Broken("The connection to the AI broke off in the middle of an answer. Try "
                         "again.") from error


class ChatAgent(Agent):
    max_steps = 25

    def __init__(self, client: ChatClient, toolbox, approve, **options):
        super().__init__(toolbox, approve, **options)
        self.client = client
        # Groq's free plan refuses requests above 8,000 tokens.
        self.max_history = {"local": 28_000, "groq": 12_000}.get(client.config.provider, 200_000)
        self.messages: list[dict] = [{"role": "system", "content": self.system}]
        self.few: list[str] = []  # the tools it is shown, where the free limit is small

    def ask(self, text: str) -> str:
        self.done.clear()
        self.steps.clear()
        self.lasting, self.declined = True, False
        start = len(self.messages)
        self.messages.append({"role": "user", "content": self.stamped(text)})
        if self.client.config.is_local:
            self._offer_more(text)
        else:
            self.few = pick_tools(self.toolbox, text, self.few)
        try:
            return self._loop(text)
        except AgentError:
            del self.messages[start:]
            raise

    def _tools(self) -> list[dict]:
        """Groq reads instantly but limits the size. Others get everything there is."""
        if self.client.config.is_local:
            return laptop_tools(self.toolbox)
        return tool_list(self.toolbox, self.few if self.client.config.provider == "groq" else None)

    def _offer_more(self, request: str) -> None:
        """Describe the tools that fit this request and that the AI on the laptop has not seen."""
        names = [n for n in pick_tools(self.toolbox, request, most=len(CORE) + EXTRA + 6)
                 if n not in STEADY and n not in self.few][:EXTRA]
        self.few += names
        if names:
            message, tools = self.messages[-1], self.toolbox.tools
            stamp, rest = message["content"].split("\n", 1)
            message["content"] = "\n".join([
                stamp, "More tools that may fit, for other_tool:",
                *(f"- {in_short(tools[n])}" for n in names), rest])

    def _loop(self, request: str) -> str:
        repeated: dict[str, int] = {}
        tools, asked = self._tools(), False
        request, _, begun = request.partition("\n\n[You began")
        before = [("before", begun)] if begun else []
        for step in range(self.max_steps):
            self._trim()
            # An answer that comes before everything is done is not shown and not read aloud
            early = not asked and deeds.missing(request, [*self.done, *before])
            text, calls, reason = self.client.send(
                self.messages, tools, (lambda piece: None) if early else self.on_text, self.stop)
            if self.stop.is_set():
                self.messages.append({"role": "assistant", "content": text or "Stopped."})
                return text or "Stopped."
            if reason == "length" and calls:
                raise AgentError("The AI's action was cut off. Ask for something smaller.")
            if not calls:
                if not text.strip() and step == 0:
                    continue  # small models sometimes return nothing: one more try
                if not text.strip() and not self.done:
                    raise AgentError("The AI gave an empty answer, so nothing was done. Try "
                                     "again, or choose another AI in Settings.")
                self.messages.append({"role": "assistant", "content": text})
                if not asked and not self.declined and (
                        left := deeds.reminder(request, [*self.done, *before], text)
                        or self.doubt(request, text)):
                    asked = True
                    self.messages.append({"role": "user", "content": left})
                    continue
                return text.strip() or "Done."

            self.messages.append({"role": "assistant", "content": text, "tool_calls": calls})
            report = ""
            for call in calls:
                name, raw = call["function"]["name"], call["function"]["arguments"]
                key = f"{name} {raw}"
                repeated[key] = repeated.get(key, 0) + 1
                if repeated[key] > 2:
                    content = "You already did this. Answer the user with what you have."
                else:
                    try:
                        arguments = json.loads(raw or "{}")
                    except ValueError:
                        arguments = raw  # rejected with a clear message by the tool check
                    if name == "other_tool" and isinstance(arguments, dict):
                        name, arguments = _unpacked(arguments)
                    result = self.run_tool(name, arguments)
                    content = result.text if result.ok else f"NOT DONE: {result.text}"
                    if name == "find_tool" and result.ok:
                        self.few += [n for n in re.findall(r"^(\w+)\(", result.text, re.M)
                                     if n not in self.few]
                        tools = self._tools()
                    if result.ok and (name == "research" or len(calls) == 1 and step == 0
                                      and name in SAYS_IT_ALL and not MORE_TO_DO.search(request)):
                        report = result.text
                self.messages.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": self._fit(content)}
                )
            if self.stop.is_set():
                return "Stopped."
            if report:
                # Shown as written. A small model retelling a report drops sources.
                self.messages.append({"role": "assistant", "content": report[:300]})
                return report
            if max(repeated.values()) > 4:
                break
        raise AgentError(
            "The AI went in circles and did not finish. Try a smaller step, or a stronger AI in "
            "Settings."
        )

    def _fit(self, text: str) -> str:
        limit = self.toolbox.read_chars + 500
        if len(text) <= limit:
            return text
        return f"{text[:limit]}\n[{len(text) - limit} more characters not shown]"

    def _trim(self) -> None:
        """Keep the conversation inside the model's memory by clearing the oldest tool results."""
        def size() -> int:
            return sum(len(m.get("content") or "") for m in self.messages)

        for message in self.messages[1:-2]:
            if size() <= self.max_history:
                return
            if message["role"] == "tool" and len(message["content"]) > 200:
                message["content"] = message["content"][:150] + " [older result cleared]"
        while size() > self.max_history:  # still too long: drop the oldest whole exchange
            later = [i for i, m in enumerate(self.messages) if i > 1 and m["role"] == "user"]
            if not later:
                return
            del self.messages[1:later[0]]


def tool_list(toolbox, names: list[str] | None = None) -> list[dict]:
    """All tools, or only these."""
    chosen = toolbox.definitions() if names is None else [
        t.definition() for t in toolbox.tools.values() if t.name in names]
    return [
        {"type": "function", "function": {
            "name": t["name"], "description": t["description"], "parameters": t["input_schema"],
        }} for t in chosen
    ]


def laptop_tools(toolbox) -> list[dict]:
    return [*tool_list(toolbox, STEADY), OTHER_TOOL]


def in_short(tool) -> str:
    """A tool in one line: remind(when: Such as "in 10 minutes", text): Reminds the user..."""
    def kind(schema: dict) -> str:
        if "enum" in schema:
            return "|".join(map(str, schema["enum"]))
        if schema["type"] == "array":
            return f"[{kind(schema['items'])}]"
        if schema.get("properties"):
            return "{" + ", ".join(f"{k}: {kind(v)}" for k, v in schema["properties"].items()) + "}"
        told = schema.get("description", "").rstrip(".")
        return told if schema["type"] == "string" else f"{schema['type']} {told}".strip()

    inputs = []
    for key, schema in tool.properties.items():
        about = kind(schema)
        inputs.append(key + ("" if key in tool.required else "?") + (f": {about}" if about else ""))
    return f"{tool.name}({', '.join(inputs)}): {tool.description}"


def _unpacked(arguments: dict) -> tuple[str, object]:
    """The tool that is meant by a call of other_tool."""
    given = dict(arguments)
    name = str(given.pop("tool", "")).split("(")[0].strip()
    inside = given.pop("input", None)
    if isinstance(inside, str):
        with contextlib.suppress(ValueError):
            inside = json.loads(inside)
    return name, inside if inside and not given else {**given, **inside} if isinstance(
        inside, dict) else given


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{3,}", text.lower())} - {
        "the", "and", "for", "with", "that", "this", "from", "into", "user", "one", "can", "use"}


def pick_tools(toolbox, text: str, before: list[str] = (), most: int = FEW) -> list[str]:
    """The tools that fit a request best. What was shown before stays, as the talk goes on."""
    groups, words = groups_for(text), _stems(text)
    scores = {}
    for tool in toolbox.tools.values():
        name, hint = _stems(tool.name.replace("_", " ")), HINTS.get(tool.name)
        scores[tool.name] = (
            (3 if tool.group in groups else 0) + 3 * len(words & name)
            + len(words & _stems(tool.description))
            + (9 if hint and re.search(rf"\b(?:{hint})", text, re.I) else 0))
    best = sorted(scores, key=lambda name: -scores[name])
    kept = [n for n in before if n in scores][-most:]
    return list(dict.fromkeys([*(n for n in CORE if n in scores), *kept, *best]))[
        :max(most, len(kept) + most // 2) if kept else most]


def groups_for(text: str) -> set[str]:
    found = {
        group for group, words in GROUP_WORDS.items() if re.search(rf"\b({words})", text, re.I)
    }
    return found or {"web", "desktop"}


def _merge(calls: dict, part: dict) -> None:
    """Tool calls arrive in pieces. Some services leave out the index, so fall back to the id."""
    key = part.get("index")
    if key is None:
        key = part.get("id") or (list(calls)[-1] if calls else 0)
    call = calls.setdefault(
        key, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
    )
    call["id"] = part.get("id") or call["id"] or f"call_{len(calls)}_{time.time_ns()}"
    function = part.get("function") or {}
    call["function"]["name"] += function.get("name") or ""
    arguments = function.get("arguments") or ""
    if not isinstance(arguments, str):
        arguments = json.dumps(arguments)
    call["function"]["arguments"] += arguments


def _without_thoughts(text: str) -> str:
    return re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.S).strip()


def _error_text(error: urllib.error.HTTPError) -> str:
    try:
        found = json.loads(error.read(20_000))["error"]
        return str(found["message"] if isinstance(found, dict) else found)[:300]
    except (ValueError, KeyError, TypeError, OSError):
        return error.reason or "no details"


def _wait_time(error: urllib.error.HTTPError, attempt: int) -> float:
    try:
        return float(error.headers.get("Retry-After", ""))
    except ValueError:
        return 2.0 * 2 ** attempt
