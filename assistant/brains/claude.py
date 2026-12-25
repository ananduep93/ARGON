"""An optional brain: Claude, with the user's own API key. Better at long tasks, but paid.

With this brain, the task, the names and texts of the controls in the window in
front, and sometimes a picture of that window go to Anthropic. The settings window
says so before it can be switched on.
"""

import base64

from . import BrainError
from .cloud import CloudAway


class Claude:
    def __init__(self, api_key: str, model: str = "claude-opus-5-6"):
        import anthropic  # loaded only when this brain is used

        self.name, self.model = "Claude", model
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=api_key, timeout=90)

    def check(self) -> str:
        try:
            self._client.models.retrieve(self.model)
        except self._anthropic.AuthenticationError as error:
            raise BrainError("Claude didn't accept this key.") from error
        except self._anthropic.APIError as error:
            raise BrainError("I couldn't check the key with Claude right now.") from error
        return "Works."

    def answer(self, system: str, message: str, schema: dict, picture: bytes | None = None) -> str:
        content: list[dict] = [{"type": "text", "text": message}]
        if picture:
            data = base64.standard_b64encode(picture).decode("ascii")
            content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}})
        api = self._anthropic
        try:
            reply = self._client.beta.messages.create(
                model=self.model, max_tokens=16000, system=system,
                messages=[{"role": "user", "content": content}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            )
        except api.AuthenticationError as error:
            raise BrainError("Claude didn't accept the API key. Check it in Settings.") from error
        except api.RateLimitError as error:
            raise CloudAway("Claude's limit for your key is reached for now.") from error
        except api.APIStatusError as error:
            raise BrainError(f"Claude had a problem: {error.message}") from error
        except api.APIConnectionError as error:
            raise CloudAway("I can't reach Claude right now.") from error
        if reply.stop_reason == "refusal":
            raise BrainError("Claude declined this task.")
        if reply.stop_reason != "end_turn":
            return ""  # the agent treats an empty answer as unusable and asks again
        return next((block.text for block in reversed(reply.content) if block.type == "text"), "")
