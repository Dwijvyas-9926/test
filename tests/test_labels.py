"""How sure an answer is: checked by a tool, calculated, or only from the memory of an AI."""

import pytest

from benchmate.voice import speakable
from benchmate.workshop import labels, spoken


def seen(*texts):
    evidence = labels.Evidence()
    for text in texts:
        evidence.add(text)
    return evidence


@pytest.mark.parametrize(("reply", "known", "loose"), [
    ("PETG breaks at 47 MPa.", "PETG: 47 MPa", []),
    ("PETG breaks at 47 MPa.", "", ["47 MPa"]),
    ("It weighs 1.5 kg and carries 20 N.", "1500 g, 20 N", []),
    ("About 813 mm² of copper.", "812.6 mm²", []),
    ("Use a 1,500 mAh pack at 14.8 V.", "1500 mAh", ["14.8 V"]),
    ("Print it at 220 to 240 °C with 1.2 mm walls.", "240", ["220 to 240 °C", "1.2 mm"]),
    ("Bake it for 20 minutes at 180 °C with 200 g of flour.", "", []),
    ("The meeting is at 10:30 on 12/05/2026, 3 people come.", "", []),
    ("The M5 screw needs a 4.2 mm drill.", "4.2 mm for tapping M5", []),
    ("5 V", "0.05 and 500", ["5 V"]),
])
def test_which_numbers_nobody_stands_for(reply, known, loose):
    assert labels.unchecked(reply, seen(known)) == loose


@pytest.mark.parametrize(("asked", "reply", "word"), [
    ("design a charger for my 4S LiPo pack", "Use a BQ25703.", "lithium battery"),
    ("wire a relay to switch a lamp", "Connect the 230 V line to COM.", "mains voltage"),
    ("which wire for a 60 A supply", "Take 8 AWG.", "high current"),
    ("flight time of a 4S 1500 mAh lipo", "About 7 minutes.", ""),
    ("wire an LED to an Arduino", "Use 220 ohm at 5 V.", ""),
    ("wire a lamp", "An electrician should connect the 230 V side.", ""),
])
def test_dangerous_work_is_flagged(asked, reply, word):
    said = labels.for_an_expert(asked, reply)
    assert (word in said and "switched on" in said) if word else not said


def test_an_ai_that_answers_from_memory_is_named(make_brain, ai):
    brain = make_brain()
    ai.replies.append("Nylon PA12 has a tensile strength of 48 MPa.")
    kind, said = brain.run("how strong is the nylon that my friend uses in his SLS machine")
    assert kind == "reply" and "Not checked: 48 MPa" in said
    assert "Not checked" not in speakable(said) and "have not checked" in speakable(said)


def test_the_time_does_not_stand_for_a_strength():
    evidence = labels.Evidence()
    evidence.add("It is 2026-12-24, 18:48:30 now, and the part weighs 35 g.")
    assert not evidence.holds("48") and not evidence.holds("24") and evidence.holds("35")


def test_what_a_tool_said_counts(make_brain, ai):
    brain = make_brain()
    ai.replies.append([("engineering_table", {"question": "strength of petg"})])
    ai.replies.append("PETG breaks at about 47 MPa.")
    kind, said = brain.run("I wonder whether petg would hold my camera, how strong is it really")
    assert "Not checked" not in said


def test_numbers_in_a_document_are_named_too(make_brain, ai):
    brain = make_brain()
    ai.replies.append([("write_document", {"title": "Arm", "text": "Nylon holds 48 MPa.",
                                           "format": "word"})])
    ai.replies.append("The page is saved.")
    _, said = brain.run("make a page about how strong nylon is and then tell me when it is saved")
    assert "Not checked in the document: 48 MPa" in said


def test_every_instant_answer_says_what_it_rests_on():
    for asked in ("torque for M5", "tap drill for M5", "strength of petg", "H7/g6 fit for 20 mm",
                  "wire size for 20 A over 2 m", "trace width for 3 A", "esp32 pinout",
                  "weight of a 100 x 50 x 5 mm aluminium plate", "reynolds number formula"):
        said = spoken.answer(asked)
        assert said.basis and "Basis: " in said.whole, asked
        assert "Basis" not in speakable(said.whole)
    assert "calculated" in spoken.answer("torque for M5").basis
    assert "standard table" in spoken.answer("tap drill for M5").basis
