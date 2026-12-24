"""Word problems from the bench. Every number here was worked out by hand or in another way."""

import math

import pytest

from benchmate.workshop import spoken

RIGHT = [
    # d = F L³ / 3 E I with I = 20·5³/12 = 208.33 mm⁴ and E = 3500 MPa: 5·27e6/(3·3500·208.33)
    ("How much does a 30 cm long PLA beam bend at the end when it is 20 mm wide, 5 mm thick, "
     "and I hang 5 newtons on it?", ("61.7 mm", "Fixed at one end", "too soft")),
    ("how much does a 30 cm PLA beam 20 x 5 mm sag in the middle under 5 N resting on both ends",
     ("Resting on both ends", "3.86 mm")),  # a sixteenth of it
    # 47 MPa · (10·8²/6 = 106.7 mm³) / 200 mm = 25.07 N, a third of it is 8.36 N
    ("how much weight can a 20 cm PETG arm 10 mm wide and 8 mm thick hold", ("852 g", "2.56 kg")),
    # π/32·6³ = 21.2 mm³ · 235 MPa / 400 mm = 12.46 N
    ("will a 6 mm steel rod 40 cm long fixed at one end hold 10 kg", ("no, ", "1.27 kg")),
    ("will a 20 mm steel rod 20 cm long fixed at one end hold 10 kg", ("yes, ", "94.1 kg")),
    # 200 / (5000·2π/60 = 523.6) = 0.382 N·m
    ("what torque does a motor give at 200 watts and 5000 rpm", ("0.382 N·m", "3.9 kg·cm")),
    ("what power do I need for 2 Nm at 300 rpm", ("62.8 W",)),  # 2·31.42
    ("gear ratio for 20 and 60 teeth", ("3 to 1",)),
    ("if a motor turns at 3000 rpm with a 20 tooth gear and a 60 tooth gear, what is the output "
     "speed", ("3,000 rpm becomes 1,000 rpm", "3 times larger")),
    ("what is the output speed of a 5 to 1 gearbox at 1500 rpm", ("becomes 300 rpm",)),
    ("how fast does a 2300 kv motor spin on 4s", ("38,600 rpm", "16.8 V", "27,000 rpm")),
    ("tip speed of a 5 inch prop at 25000 rpm", ("166 m/s", "Mach 0.48")),  # π·0.127·416.7
    ("how fast is a robot with 65 mm wheels at 200 rpm", ("0.681 m/s", "2.45 km/h")),
    ("cutoff frequency of 10k and 100nF", ("159 Hz", "1 ms")),
    ("what resistor for a 1 kHz low pass filter with 100 nF", ("1.6 kΩ", "1.59 kΩ")),
    ("what current does a 12V 60W heater draw", ("5 A", "2.4 Ω")),
    ("voltage drop over 5 meters of 1.5 mm2 wire at 10 amps", ("1.17 V", "11.7 W")),
    ("how much heat does a regulator make from 12V to 5V at 500mA", ("3.5 W", "buck")),
    ("can an AMS1117 drop 12 V to 5 V at 800 mA", ("No: ", "5.6 W")),
    ("can an AMS1117 drop 5 V to 3.3 V at 200 mA", ("Yes. ", "0.34 W|340 mW")),
    ("hover throttle for a 1.2 kg drone with 4 motors of 800 g thrust", ("61 percent",)),
    ("centrifugal force of 10 g at 5 cm and 10000 rpm", ("548 N", "5,590 times")),
    ("how much does a 1 m aluminium bar grow from 20 to 80 degrees", ("1.42 mm", "60 degrees")),
    ("spindle speed for a 6 mm end mill in aluminium", ("13,000 rpm", "0.06 mm per tooth")),
    ("what rpm for drilling a 5 mm hole in steel", ("1,600 rpm", "HSS")),  # 25 m/min / π·5 mm
    ("feed rate for a 6 mm 2 flute end mill at 10000 rpm", ("1,200 mm/min",)),
    ("force of a 32 mm pneumatic cylinder at 6 bar", ("483 N",)),  # 804 mm² · 0.6 MPa
    ("how many steps per mm for a 1.8 degree stepper with 16 microsteps and a 2 mm pitch lead "
     "screw", ("1,600 steps per mm",)),
    ("steps per mm with a gt2 belt, 20 tooth pulley and 1/16 microstepping", ("80 steps per mm",)),
    ("what is the reynolds number of water at 2 m/s in a 20 mm pipe", ("39,900", "turbulent")),
    ("what servo torque do I need to lift 500 g at 15 cm", ("7.5 kg·cm", "15 kg·cm")),
    ("pull up resistor for i2c at 400 kHz", ("2.2 kΩ",)),
    ("what voltage is an adc reading of 512 on a 10 bit adc with 5 V", ("2.5 V",)),
    ("how long does it take to send 100 bytes at 9600 baud", ("104 ms",)),
    ("how many amps can a 1500 mAh 100c battery give", ("150 A", "90 A")),
    ("what c rating do I need for 60 amps on a 1500 mAh battery", ("40C", "60C")),
    ("press fit tolerance for a 22 mm bearing in PLA", ("22.1 mm",)),
    ("how thick should walls be for PETG", ("1.2 mm",)),
]
# These sound alike, and mean something else, or leave something out
OTHERS = """how much does a 30 cm PLA arm cost
how much does a 30 cm PLA arm bend
how much does a 30 cm arm 20 mm wide and 5 mm thick bend under 5 N
how much does a 30 cm PLA arm 20 mm wide and 5 mm thick bend under 5 N at 40 degrees
remind me to order 60 teeth gears at 3 pm
what torque does the motor of my drone give
message Ravi that the 12V 60W heater draws 5 amps
write down that the regulator makes 3.5 W of heat at 500 mA
set the volume to 30 percent
turn on the 12V heater for 60 minutes
make a box with 2 mm walls
make the walls 3 mm thick
slice it with 20 percent infill
search for a 2300 kv motor for 4s
buy a 1500 mAh 100c battery
open the file from 20 to 80 degrees
what current does a 12V 60W heater draw in India
gear ratio for 20 and 60 teeth and 3 and 4 teeth
how fast does a car go at 200 rpm
is a 30 cm PLA arm stronger than a 20 cm PETG arm
add 5 newtons to the 12 volts
play 2 songs at 30 percent
what is 5 to 1 in football""".splitlines()


@pytest.mark.parametrize(("asked", "said"), RIGHT)
def test_worked_out(asked, said):
    told = spoken.answer(asked)
    assert told and all(any(w in told for w in s.split("|")) for s in said), told
    assert told.basis  # and it says how sure that is


@pytest.mark.parametrize("asked", OTHERS)
def test_left_to_others(asked):
    assert spoken.answer(asked) is None


def test_a_beam_checked_by_adding_up_slices():
    """The same bend from the curve of 20,000 short pieces instead of the formula."""
    e, i, length, force = 3500, 20 * 5 ** 3 / 12, 300, 5
    step = length / 20_000
    slope = bend = 0.0
    for n in range(20_000):
        slope += force * (length - (n + .5) * step) / (e * i) * step
        bend += slope * step
    told = spoken.answer("how much does a 30 cm PLA arm 20 mm wide and 5 mm thick bend under 5 N")
    assert math.isclose(bend, 61.71, rel_tol=1e-3) and "61.7 mm" in told


def test_an_ai_is_told_which_formula_is_checked(make_brain, ai):
    from benchmate.workshop import formulas
    asked = ("I want a 25 cm arm out of nylon, 18 mm wide and 6 mm thick, for a camera of 200 g. "
             "Tell me if it will bend a lot and what you would change.")
    assert 'name "cantilever deflection"' in formulas.meant(asked)
    for other in ("Message Ravi at 5 about the 3 motors", "What is on my list for 5 and 6 pm?",
                  "Open report 2 and copy page 3 into it"):
        assert formulas.meant(other) == "", other
    brain = make_brain()
    ai.replies.append("It bends.")
    brain.run(asked)
    assert "Do not write your own" in str(ai.seen[-1])


def test_stiff_enough_and_what_to_change():
    """By hand: I = 18·6³/12 = 324 mm⁴, 1.961 N · 250³ / (3 · 1800 MPa · 324) = 17.5 mm."""
    said = spoken.answer("I want an arm out of nylon for a 200 gram camera, 25 cm long, 18 mm wide "
                         "and 6 mm thick. Is that stiff enough, and if not, what should I change?")
    assert said.startswith("No, it is too soft") and "17.5 mm" in said
    assert "11.5 mm thick" in said and "9 cm long" in said and "aluminium" in said
    # and it is true: with 11.5 mm it bends less than 1 percent
    again = spoken.answer("is a 25 cm nylon arm 18 mm wide and 11.5 mm thick stiff enough for a "
                          "200 g camera")
    assert again.startswith("Yes.") and "2.49 mm" in again
    assert spoken.answer("Is a 30 cm aluminium bracket 20 mm wide and 5 mm thick strong enough to "
                         "hold 2 kg?").startswith("Strong enough, but soft")
    assert spoken.answer("is a 40 cm PLA beam 10 mm wide and 5 mm thick strong enough to carry "
                         "1 kg").startswith("No, it breaks")
    assert spoken.answer("is my arm stiff enough for the 200 g camera") is None
    assert spoken.answer("is a 25 cm nylon arm 18 mm wide and 6 mm thick stiff enough for a 200 g "
                         "camera at 90 degrees celsius") is None  # it does not know that


@pytest.mark.parametrize("question, parts", [
    ("what resistor for a red LED on 5V", ["330 Ω", "9.1 mA", "150 Ω"]),  # 3 V / 330 Ω
    ("which resistor do I need for a white LED at 12 V with 20 mA", ["470 Ω", "19 mA"]),
    ("resistor for a blue led on 3.3 V", ["too little"]),
    ("how much thrust per motor for a 900 gram quad", ["450 g per motor", "1.8 kg in all"]),
    ("thrust needed for a 1.2 kg hexacopter", ["400 g per motor", "6 motors"]),
    ("stress in a 10 mm rod with 500 N", ["6.37 MPa", "78.5 mm²"]),  # 500 / (π/4 · 10²)
    ("stress in a 20 x 5 mm PLA bar with 800 N", ["8 MPa", "16 percent"]),
    ("moment of inertia of a 20 mm rod", ["7,854 mm⁴", "785.4 mm³", "15,710 mm⁴"]),
    ("second moment of area of a 20 x 5 mm bar", ["208.3 mm⁴", "83.33 mm³"]),  # 20 · 5³ / 12
    ("how much current does an SG90 servo need", ["700 mA", "own 5 V supply"]),
    ("how much current do 60 WS2812B LEDs draw", ["3.6 A", "18 W", "4.3 A"]),
    ("what is the torque of an MG996R", ["9.4 kg·cm"]),
    ("what tolerance for a press fit bearing 22 mm", ["22.1 mm", "P7"]),
])
def test_first_sizes(question, parts):
    said = spoken.answer(question)
    assert said and all(p in said for p in parts), said
    assert said.basis


@pytest.mark.parametrize("question", [
    "how do i connect a red led to 5 v", "what resistor for 3 red leds on 12 V",
    "torque of an sg90 in the rain", "thrust needed for my quad", "stress of a 900 g quad",
    "stress in a bent 10 mm rod with 500 N", "what current does my esp32 draw on pin 5"])
def test_first_sizes_left_to_the_ai(question):
    assert spoken.answer(question) is None
