"""The few things the model is allowed to ask for. Anything else is an error."""

import json
from dataclasses import dataclass

KINDS = {
    "open_app": "open an app; text = its name",
    "open_site": "open a web page; text = its address",
    "click": "click a control; target = its number",
    "type": "type into a box; target = its number, text = what to type",
    "press": "press a key; text = one of the allowed keys",
    "scroll": "scroll the window; text = up or down",
    "wait": "wait for the window to load",
    "look": "ask for a picture of the window, when the list has no control that fits",
    "ask": "ask the user something you need to know; text = the question",
    "done": "the task is finished, or it was a question; text = one short sentence for the user",
    "give_up": "you cannot do it; text = why",
}
KEYS = {
    "enter", "tab", "backspace", "delete", "up", "down", "left", "right", "home", "end", "page up", "page down",
    "ctrl+a", "ctrl+f", "ctrl+l", "ctrl+n", "ctrl+t", "ctrl+z", "ctrl+s", "ctrl+w", "alt+left", "f5",
}

SCHEMA = {
    "type": "object",
    "properties": {
        "why": {"type": "string", "description": "a few words on why this is the next step"},
        "action": {"type": "string", "enum": list(KINDS)},
        "target": {"type": "integer", "description": "the control's number, or 0"},
        "text": {"type": "string"},
    },
    "required": ["why", "action", "target", "text"],
    "additionalProperties": False,
}
# Several steps in one answer, for models that are far away: every question to them costs a wait.
MOST_AT_ONCE = 6
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "why": {"type": "string", "description": "a few words: what is done, what is missing, what comes next"},
        "steps": {"type": "array", "description": f"1 to {MOST_AT_ONCE} steps, in order", "items": {
            "type": "object",
            "properties": {k: v for k, v in SCHEMA["properties"].items() if k != "why"},
            "required": ["action", "target", "text"], "additionalProperties": False}},
    },
    "required": ["why", "steps"],
    "additionalProperties": False,
}
CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "proof": {"type": "string", "description": "the step or the words in the window that show the last part of the task is done"},
        "missing": {"type": "string", "description": "the next thing still to do, or empty"},
        "finished": {"type": "boolean"},
    },
    "required": ["proof", "missing", "finished"], "additionalProperties": False,
}
POINT_SCHEMA = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "x": {"type": "integer", "description": "0 is the left edge, 1000 the right edge"},
        "y": {"type": "integer", "description": "0 is the top edge, 1000 the bottom edge"},
        "label": {"type": "string", "description": "the words on the thing at that point"},
    },
    "required": ["found", "x", "y", "label"],
    "additionalProperties": False,
}


class BadAnswer(ValueError):
    """The model answered with something that is not one of our actions."""


@dataclass(frozen=True)
class Action:
    kind: str
    target: int = 0
    text: str = ""
    why: str = ""

    @classmethod
    def from_json(cls, raw: str) -> "Action":
        return cls.all_from_json(raw)[0]

    @classmethod
    def all_from_json(cls, raw: str) -> list["Action"]:
        """One step, or several. A wrong one at the front is an error. A wrong one later ends the list there."""
        try:
            data = json.loads(raw)
            steps = data["steps"] if "steps" in data else [data]
            first = cls._made({"why": data.get("why"), **steps[0]})
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
            raise error if isinstance(error, BadAnswer) else BadAnswer(f"not a valid action: {error}") from error
        found = [first]
        for step in steps[1:MOST_AT_ONCE]:
            try:
                found.append(cls._made(step))
            except (BadAnswer, TypeError):
                break
        return found

    @classmethod
    def _made(cls, data: dict) -> "Action":
        try:
            action = cls(str(data["action"]), int(data.get("target") or 0), str(data.get("text") or ""),
                         str(data.get("why") or ""))
        except (ValueError, KeyError, TypeError) as error:
            raise BadAnswer(f"not a valid action: {error}") from error
        if action.kind not in KINDS:
            raise BadAnswer(f"unknown action {action.kind!r}")
        if action.kind in ("click", "type") and action.target < 1:
            raise BadAnswer(f"{action.kind} needs the number of a control")
        if action.kind in ("type", "open_app", "open_site", "ask") and not action.text.strip():
            raise BadAnswer(f"{action.kind} needs text")
        if action.kind == "press" and action.text.lower().strip() not in KEYS:
            raise BadAnswer(f"{action.text!r} is not an allowed key")
        return action
