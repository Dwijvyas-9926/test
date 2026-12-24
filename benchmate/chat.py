"""Talks to free AI: Ollama on this laptop, or any service with the same chat API.

Small models need help that large ones don't: fewer tools to choose from, short tool results, old
results cleared away, and a stop when they repeat themselves.
"""

from __future__ import annotations

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator

from .agent import Agent, AgentError
from .config import Config

GROUP_WORDS = {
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


class Unavailable(AgentError):
    """Offline, overloaded or over the free limit: another AI could still answer."""


class ChatClient:
    """Streams one reply at a time from a /chat/completions endpoint."""

    def __init__(
        self, config: Config, key: str = "", backup: ChatClient | None = None,
        on_switch: Callable[[str], None] = lambda text: None,
    ):
        self.config = config
        self.key = key
        self.backup = backup  # takes over when this one is offline or out of its free limit
        self.on_switch = on_switch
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
        while not self.gate.acquire(timeout=0.2):
            if stop and stop.is_set():
                return "", [], "stopped"
        try:
            if self.config.is_local and not tools:
                self.warm_for = None  # this pushes the instructions out of its memory
            response = self._open(body, stop)
            return self._collect(response, on_text, stop)
        except Unavailable as error:
            if self.backup is None or (stop and stop.is_set()):
                raise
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
            self._collect(self._open(body, None), lambda text: None, None)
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
        if not text and reason != "stopped":
            raise AgentError("The AI gave an empty answer. Try again.")
        return text

    def _open(self, body: dict, stop: threading.Event | None):
        headers = {"Content-Type": "application/json", "User-Agent": "Benchmate"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(
            f"{self.config.base_url}/chat/completions", json.dumps(body).encode(), headers
        )
        patience = 4 if self.backup else 60
        for attempt in range(4):
            try:
                return urllib.request.urlopen(request, timeout=600 if self.config.is_local else 60)
            except urllib.error.HTTPError as error:
                detail = _error_text(error)
                if error.code in (429, 500, 502, 503) and attempt < 3:
                    wait = _wait_time(error, attempt)
                    if wait <= patience:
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
                return "The AI model is not installed. Run setup.bat again."
            return f"{self.config.provider} has no model {self.config.model_name}. ({detail})"
        if code == 429:
            return "The free limit is used up for now. Wait, or switch AI in Settings."
        return f"The AI returned error {code}: {detail}"

    def _unreachable(self) -> str:
        if self.config.is_local:
            return "The AI on this laptop is not running. Start Ollama, or run setup.bat again."
        return f"Could not reach {self.config.provider}. Check your internet connection."

    def _collect(self, response, on_text, stop) -> tuple[str, list[dict], str]:
        text, calls, reason = "", {}, ""
        with response:
            for event in self._events(response):
                if stop and stop.is_set():
                    return text, [], "stopped"
                if event.get("error"):
                    raise AgentError(f"The AI stopped with an error: {event['error']}")
                for choice in event.get("choices") or []:
                    reason = choice.get("finish_reason") or reason
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        text += delta["content"]
                        on_text(delta["content"])
                    for part in delta.get("tool_calls") or []:
                        _merge(calls, part)
        return _without_thoughts(text), list(calls.values()), reason

    def _events(self, response) -> Iterator[dict]:
        try:
            for line in response:
                if line.startswith(b"data:"):
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        return
                    yield json.loads(data)
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise AgentError("The connection to the AI broke off. Try again.") from error


class ChatAgent(Agent):
    max_steps = 25

    def __init__(self, client: ChatClient, toolbox, approve, **options):
        super().__init__(toolbox, approve, **options)
        self.client = client
        # Groq's free plan refuses requests above 8,000 tokens.
        self.max_history = {"local": 28_000, "groq": 12_000}.get(client.config.provider, 200_000)
        self.messages: list[dict] = [{"role": "system", "content": self.system}]
        self.groups = {"basic"}

    def ask(self, text: str) -> str:
        self.stop.clear()
        self.done.clear()
        self.groups |= groups_for(text)
        start = len(self.messages)
        self.messages.append({"role": "user", "content": self.stamped(text)})
        try:
            return self._loop()
        except AgentError:
            del self.messages[start:]
            raise

    def _loop(self) -> str:
        # The local AI always gets the same full list, because it remembers what it has read and a
        # changed list would cost half a minute. Groq reads instantly but limits the size.
        tools = tool_list(self.toolbox, self.groups if self.client.config.provider == "groq"
                          else None)
        repeated: dict[str, int] = {}
        for step in range(self.max_steps):
            self._trim()
            text, calls, reason = self.client.send(self.messages, tools, self.on_text, self.stop)
            if self.stop.is_set():
                self.messages.append({"role": "assistant", "content": text or "Stopped."})
                return text or "Stopped."
            if reason == "length" and calls:
                raise AgentError("The AI's action was cut off. Ask for something smaller.")
            if not calls:
                if not text.strip() and step == 0:
                    continue  # small models sometimes return nothing: one more try
                self.messages.append({"role": "assistant", "content": text})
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
                    result = self.run_tool(name, arguments)
                    content = result.text if result.ok else f"NOT DONE: {result.text}"
                    if name == "research" and result.ok:
                        report = result.text
                self.messages.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": self._fit(content)}
                )
            if self.stop.is_set():
                return "Stopped."
            if report and self.client.config.is_local:
                # Shown as written. A small model retelling it drops sources and mixes up facts.
                self.messages.append({"role": "assistant", "content": "I showed the report."})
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


def tool_list(toolbox, groups: set[str] | None = None) -> list[dict]:
    return [
        {"type": "function", "function": {
            "name": t["name"], "description": t["description"], "parameters": t["input_schema"],
        }} for t in toolbox.definitions(groups)
    ]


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
