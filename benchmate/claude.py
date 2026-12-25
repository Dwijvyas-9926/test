"""The paid option: the Claude API, for people who want the strongest results."""

from __future__ import annotations

import anthropic

from . import stopping
from .agent import Agent, AgentError, describe
from .config import Config

FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = ("claude-opus-5", "claude-fable-5", "claude-sonnet-5-5", "claude-sonnet-5-6")


class ClaudeClient:
    def __init__(self, config: Config, key: str = ""):
        self.config = config
        self.api = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()

    def create(self, **request):
        if self.config.model_name.startswith(FALLBACK_MODELS):
            # If a safety filter declines the request, the API retries it on another model.
            request |= {"fallbacks": "default", "betas": [FALLBACK_BETA]}
        try:
            return stopping.unless(lambda: self.api.beta.messages.create(
                model=self.config.model_name, max_tokens=16000, thinking={"type": "adaptive"},
                output_config={"effort": self.config.effort}, **request,
            ))
        except anthropic.AuthenticationError as error:
            raise AgentError("The Claude key or sign-in was rejected. See Settings.") from error
        except anthropic.RateLimitError as error:
            raise AgentError("Too many requests right now. Wait a minute and try again.") from error
        except anthropic.APIStatusError as error:
            raise AgentError(f"The Claude API returned an error: {error.message}") from error
        except anthropic.APIConnectionError as error:
            raise AgentError("Could not reach the Claude API. Check your connection.") from error
        except TypeError as error:
            if "authentication" not in str(error):
                raise
            raise AgentError("No Claude key or sign-in found. See Settings.") from error

    def ask(self, prompt: str, stop=None) -> str:
        response = self.create(messages=[{"role": "user", "content": prompt}])
        if response.stop_reason != "end_turn":
            raise AgentError(f"The AI did not finish ({response.stop_reason}).")
        return reply_text(response)


class ClaudeAgent(Agent):
    def __init__(self, client: ClaudeClient, toolbox, approve, **options):
        super().__init__(toolbox, approve, **options)
        self.client = client
        # Always every tool, in one order: the API ties its thinking to an unchanged tool list.
        self.tools = toolbox.definitions()
        # Only ever appended to, or cut back to an earlier point. The API rejects edited history.
        self.messages: list[dict] = []
        self._unfinished = False

    def ask(self, text: str) -> str:
        self.done.clear()
        self.steps.clear()
        self.lasting, self.declined = True, False
        start = len(self.messages)
        self._unfinished = False
        self.messages.append({"role": "user", "content": self.stamped(text)})
        try:
            return self._loop(text)
        finally:
            # Left on a half-finished turn, the API would reject every later request in this chat,
            # so forget this request instead.
            if self._unfinished:
                del self.messages[start:]

    def _loop(self, request: str) -> str:
        asked = False
        for _ in range(self.max_steps):
            response = self.client.create(
                system=self.system, tools=self.tools, messages=self.messages,
                cache_control={"type": "ephemeral"},
            )
            reason = response.stop_reason
            self._unfinished = reason != "end_turn"
            if reason == "end_turn":
                self.messages.append({"role": "assistant", "content": response.content})
                if not asked and (left := self.doubt(request, reply_text(response))):
                    asked, self._unfinished = True, True
                    self.messages.append({"role": "user", "content": left})
                    continue
                return reply_text(response)
            if reason == "tool_use":
                self.messages.append({"role": "assistant", "content": response.content})
                results = [self._answer(b) for b in response.content if b.type == "tool_use"]
                self.messages.append({"role": "user", "content": results})
                self._unfinished = False
                if self.stop.is_set():
                    return "Stopped."
                continue
            if reason == "refusal":
                raise AgentError("The model declined this request. Try wording it differently.")
            if reason == "model_context_window_exceeded":
                raise AgentError("This chat is too long. Start a new task.")
            raise AgentError(f"The reply was cut off ({reason}). Try a smaller request.")
        raise AgentError(f"Stopped after {self.max_steps} steps without finishing.")

    def _answer(self, call) -> dict:
        """The API needs a result for every tool call, including stopped and failed ones."""
        result = self.run_tool(call.name, call.input)
        return {
            "type": "tool_result", "tool_use_id": call.id,
            "content": result.text or describe(call.name, call.input), "is_error": not result.ok,
        }


def reply_text(response) -> str:
    return "".join(b.text for b in response.content if b.type == "text").strip() or "Done."
