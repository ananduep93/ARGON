"""Several steps in one answer: quicker, and as careful as one by one."""

import json

import pytest
from test_agent import PretendLaptop, Script, run, step

from assistant.actions import CHECK_SCHEMA, PLAN_SCHEMA, Action, BadAnswer
from assistant.agent import PLAN_RULES, Agent, Talk, follow_up, shows_who
from assistant.screen import Element, Screen


def plan(*steps):
    return json.dumps({"why": "test", "steps": [{"action": a, "target": t, "text": x} for a, t, x in steps]})


class Planner(Script):
    plans = True

    def answer(self, system, message, schema, picture=None):
        assert schema in (CHECK_SCHEMA, PLAN_SCHEMA)
        return super().answer(system, message, schema, picture)


def test_a_message_takes_two_questions_and_still_asks_before_sending():
    laptop, asked = PretendLaptop(), []
    brain = Planner(plan(("open_app", 0, "chat")), plan(("type", 2, "hi"), ("click", 3, ""), ("done", 0, "Sent.")))
    result = run(brain, laptop, confirm=lambda what, why: asked.append((what, why)) or True)
    assert result.done and laptop.sent == ["hi"] and len(brain.messages) == 2
    assert asked == [('Click "Send" in "Chats"', 'This may send something to other people.\nIn the box \'Type a message\': "hi"')]


def test_a_no_drops_the_rest_of_the_plan():
    laptop = PretendLaptop()
    laptop.app = "chat"
    result = run(Planner(plan(("type", 2, "hi"), ("click", 3, ""), ("press", 0, "enter"))), laptop, confirm=lambda *_: False)
    assert not result.done and laptop.sent == [] and "enter" not in laptop.did


def test_nothing_is_done_blindly_in_a_window_that_was_just_opened():
    laptop = PretendLaptop()
    brain = Planner(plan(("open_app", 0, "chat"), ("type", 2, "hi"), ("click", 3, "")), plan(("done", 0, "ok")))
    run(brain, laptop, confirm=lambda *_: True)
    assert laptop.did == ["open chat"] and len(brain.messages) == 2


def test_a_step_that_failed_ends_the_plan_and_asks_for_more_care():
    laptop = PretendLaptop()
    laptop.app, cares = "chat", []
    laptop.type = lambda element, text: "the box went away"

    class Careful(Planner):
        harder = False

        def answer(self, *args):
            cares.append(self.harder)
            return super().answer(*args)

    result = run(Careful(plan(("type", 2, "hi"), ("click", 3, "")), plan(("give_up", 0, "no"))), laptop, confirm=lambda *_: True)
    assert not result.done and laptop.sent == [] and cares == [False, True]


SEEN = Screen("Chat", "chat.exe", [Element(1, "edit", "Message", can_type=True), Element(2, "button", "Send"),
                                   Element(3, "list item", "Arun")])
TYPE, SEND = Action("type", 1, "hi"), Action("click", 2)


@pytest.mark.parametrize(("action", "previous", "now", "number"), [
    (SEND, TYPE, SEEN, 2),
    (SEND, TYPE, Screen("Chat", "chat.exe", [Element(1, "button", "Emoji"), *SEEN.elements[:1], Element(3, "button", "Send")]), 3),
    (SEND, TYPE, Screen("Chat", "chat.exe", [Element(1, "button", "Send"), Element(2, "button", "Send")]), None),  # which one?
    (SEND, TYPE, Screen("Chat", "other.exe", SEEN.elements), None),  # another app came in front
    (SEND, Action("click", 3), Screen("Arun", "chat.exe", SEEN.elements), None),  # the click opened something
    (TYPE, Action("click", 3), SEEN, None),  # never type into a chat that was opened without looking at it
    (Action("press", 0, "enter"), Action("click", 3), SEEN, None),
    (Action("open_app", 0, "x"), TYPE, SEEN, None),
])
def test_which_steps_may_follow(action, previous, now, number):
    found = follow_up(action, previous, SEEN, now)
    assert (found.target if found else None) == number


def test_strange_plans():
    assert [a.kind for a in Action.all_from_json(plan(("click", 1, ""), ("click", 0, ""), ("done", 0, "")))] == ["click"]
    for wrong in ('{"steps": []}', '{"steps": [3]}', plan(("type", 0, "x"))):
        with pytest.raises(BadAnswer):
            Action.all_from_json(wrong)
    assert "ONE next step" not in PLAN_RULES and "in small steps" in PLAN_RULES


def test_the_clock_holds_no_words():
    laptop, heard = PretendLaptop(), []
    laptop.app = "chat"
    Agent(Planner(plan(("type", 2, "secret words"), ("done", 0, "ok"))), laptop, Talk(), settle=0,
          clock=lambda what, seconds: heard.append(what)).run("private request")
    assert heard == ["look", "AI", "type", "AI"]


def test_the_list_of_times(monkeypatch, tmp_path):
    from assistant import times
    monkeypatch.setattr(times, "path", lambda: tmp_path / "times.txt")
    for _ in range(times.KEPT + 5):
        t = times.Times()
        t.add("look", 0.12)
        t.save()
    lines = (tmp_path / "times.txt").read_text("utf-8").splitlines()
    assert len(lines) == times.KEPT and lines[0].endswith("look 0.1 | in all 0.0")


def test_a_message_never_goes_out_unseen_into_an_unnamed_chat():
    laptop, asked = PretendLaptop(), []
    laptop.app, laptop.who = "chat", "Family group"
    write = plan(("type", 2, "hi"), ("click", 3, ""), ("done", 0, "Sent."))
    brain = Planner(write, plan(("click", 3, "")), plan(("done", 0, "ok")))
    run(brain, laptop, confirm=lambda what, why: asked.append(why) and False)
    assert laptop.sent == [] and "doesn't show whose chat it is" in brain.messages[1]
    assert len(asked) == 1 and "I can't see whose chat this is" in asked[0]  # if the model insists, the user hears about it


def test_enter_on_a_page_is_not_a_message():
    page = Screen("Notes", "notepad.exe", [Element(1, "document", "Text editor", "milk", can_type=True, has_focus=True)])
    laptop, asked = PretendLaptop(), []
    laptop.screen = lambda: page
    brain = Planner(plan(("press", 0, "enter")), plan(("give_up", 0, "no")))
    run(brain, laptop, "write a list", confirm=lambda *a: asked.append(a) or True)
    assert "enter" in laptop.did and "whose chat" not in asked[0][1]


def chat_window(title="WhatsApp", texts=(), box="Type a message", value="", people=("Arun K", "Amma")):
    return Screen(title, "WhatsApp.exe", [*[Element(i, "list item", p) for i, p in enumerate(people, 1)],
                                          Element(8, "edit", box, value, can_type=True), Element(9, "button", "Send")], list(texts))


@pytest.mark.parametrize(("request_", "screen", "shown"), [
    ("Message Arun that I am late", chat_window(value="I am late"), False),
    ("Message Arun that I am late", chat_window(value="Arun, I am late"), False),
    ("Message Arun that I am late", chat_window(texts=["Arun K", "online"], value="I am late"), True),
    ("Message Arun that I am late", chat_window(texts=["Amma"], value="I am late"), False),
    ("Whatsappil ammakku njan ethi ennu message ayakku", chat_window(box="Type to Amma", value="njan ethi"), True),
    ("വാട്സാപ്പിൽ മീരയ്ക്ക് നാളെ വരാം എന്ന് മെസ്സേജ് അയക്കൂ", chat_window(texts=["Meera"], value="നാളെ വരാം"), True),
    ("send it", chat_window(), True),
])
def test_does_the_window_show_who_gets_it(request_, screen, shown):
    assert shows_who(request_, screen) is shown


def test_the_model_is_told_what_a_switch_and_a_send_did():
    laptop = PretendLaptop()
    laptop.app, laptop.message = "chat", "hi"
    brain = Planner(plan(("click", 3, "")), plan(("done", 0, "ok")))
    run(brain, laptop, confirm=lambda *_: True)
    assert "ok, and the text left the box" in brain.messages[1]


def test_an_app_that_is_already_in_front_is_not_a_failure():
    laptop = PretendLaptop()
    laptop.app = "chats"
    brain = Script(step("open_app", text="chats"), step("done", text="ok"))
    run(brain, laptop)
    assert "Open chats: ok" in brain.messages[1]
