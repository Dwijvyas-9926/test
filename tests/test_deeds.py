"""Every part of a request has to be done before it may say so."""

import pytest

from benchmate import deeds

SEARCHED = ("use_app", {"name": "Edge", "steps": ['type "motor" in Search parts and press enter']})
SHOP = "In Edge, search the parts shop for motor, add it, and then tell me what the page says."


@pytest.mark.parametrize("request_, done, left", [
    (SHOP, [SEARCHED], ["add it"]),
    (SHOP, [SEARCHED, ("use_app", {"steps": ["click Add part"]})], []),
    ("Read the flight notes and write the three things to do into Notepad.",
     [("read_file", {"path": "notes.txt"})], ["write the three things to do into Notepad"]),
    ("Read the flight notes and write the three things to do into Notepad.",
     [("read_file", {"path": "notes.txt"}), ("put_text", {"app": "notepad", "text": "1."})], []),
    ("find the test report, save it as a PDF and send it to Ravi",
     [("search_files", {"query": "test report"}), ("convert_to_pdf", {"path": "a"})],
     ["send it to Ravi"]),
    ("research drone frames and prepare a 100 word report in word",
     [("research", {"topic": "drone frames"})], []),
    ("rename the two PDFs in my downloads so that their names start with drone",
     [("move_files", {"moves": []})], []),
    ('message Ravi saying open the door and send help',
     [("send_whatsapp", {"person": "Ravi"})], []),
    ('type "delete it, then move on" in Notepad', [("put_text", {"text": "x"})], []),
    ("write me a list of five drone frames", [("web_search", {"query": "frames"})], []),
    ("what is the best motor for a 5 inch prop?", [("web_search", {"query": "motor"})], []),
])
def test_parts_without_a_step(request_, done, left):
    assert deeds.missing(request_, done) == left


def test_the_ai_goes_on_until_all_is_done(make_brain, ai, home):
    brain = make_brain()
    file = str(home / "flight.txt")
    brain.answers.append((True,))
    ai.replies += [[("write_text_file", {"path": file, "content": "ok"})],
                   "I wrote the file and added it to your list.",
                   [("todo", {"action": "add", "text": "read flight.txt"})],
                   "Both are done."]
    assert brain.run("write a file about the flight test somewhere, then add reading that thing to "
                     "whatever list fits")[1].startswith("Both are done.")
    heard = "".join(value for kind, value in brain.events if kind == "text")
    assert "added it to your list" not in heard  # it was not true yet
    asked = [m["content"] for m in ai.seen[-1]["messages"] if m["role"] == "user"]
    assert "I see no step for" in asked[-1] and "add reading that thing" in asked[-1]


def test_it_is_asked_only_once(make_brain, ai, home):
    brain = make_brain()
    ai.replies += [[("list_folder", {"path": str(home)})],
                   "There is nothing in it.", "There is nothing to delete, so I left it."]
    kind, said = brain.run("look through my documents for anything strange and delete whatever is "
                           "clearly broken there")
    assert said == "There is nothing to delete, so I left it." and not ai.replies


def test_a_claim_without_any_step_is_not_accepted(make_brain, ai):
    brain = make_brain()
    ai.replies += ["I've sent it to the whole team.", "I could not send it: I know no address."]
    assert brain.run("send the usual weekly thing to whoever needs it over there")[1].startswith(
        "I could not send it")
    ai.replies += ["Python was created by Guido van Rossum."]
    assert "Guido" in brain.run("who came up with the Python language back then")[1]
