"""The engineering companion: sums with units, tables, 3D files, measurements and datasheets."""

import math

import numpy as np
import pytest
from docx import Document
from openpyxl import Workbook

from benchmate.tools import ToolError
from benchmate.voice import speakable
from benchmate.workshop import (
    advice,
    datasheets,
    flight,
    formulas,
    measure,
    quantities,
    solids,
    spoken,
    tables,
)
from benchmate.workshop.quantities import Unclear, work_out


@pytest.mark.parametrize("text, answer", [
    ("5 kg * 9.81 m/s^2 * 200 mm in Nm", "9.81 N·m"), ("3.3 V / 220 ohm", "15 mA"),
    ("1500 mAh * 14.8 V in Wh", "22.2 Wh"), ("25.4 mm + 1 cm", "35.4 mm"),
    ("10 N / 5 mm", "2 N/mm"), ("1/(2*pi*10 kohm*100 nF) in Hz", "159.2 Hz"),
    ("sqrt(2) * 10", "14.14"), ("2 MW in kW", "2,000 kW"), ("30 mm x 40 mm in cm2", "12 cm²"),
])
def test_sums_with_units(text, answer):
    assert work_out(text) == answer


@pytest.mark.parametrize("text", [
    "5 V + 3 g", "5 kg in mm", "3 blargs * 2", "(3 + 4", "1 / 0", "", "__import__('os')",
    "9 ** 9 ** 9 ** 9"])
def test_sums_that_make_no_sense(text):
    with pytest.raises((Unclear, ZeroDivisionError, OverflowError)):
        work_out(text)


def test_every_formula_has_units_that_fit():
    for formula in formulas.FORMULAS:
        given = {k: quantities.quantity(f"2 * {unit}" if unit else "2")
                 for k, (_, unit) in formula.letters.items() if k != formula.result}
        answer = quantities.quantity(formula.right, given)
        quantities.show(answer, formula.letters[formula.result][1])


def test_a_formula_is_solved_for_what_is_missing():
    given = {"F": "10 N", "L": "200 mm", "E": "steel", "I": "208.3 mm^4"}
    assert formulas.solve("cantilever deflection", given).startswith("d = 0.62")
    del given["F"]
    assert formulas.solve("deflection of a cantilever", given | {"d": "1 mm"}).startswith("F = 16")
    assert formulas.solve("rc filter", {"f": "1 kHz", "C": "100n"}).startswith("R = 1,592")
    with pytest.raises(Unclear, match="still need"):
        formulas.solve("cantilever deflection", {"F": "10 N"})
    with pytest.raises(Unclear, match="does not fit"):
        formulas.solve("cantilever deflection", {**given, "d": "5 V"})
    with pytest.raises(Unclear, match="Which one"):
        formulas.named("banana")


@pytest.mark.parametrize("question, start", [
    ("tap drill for M5", "4.2 mm"), ("what drill do I need to tap M5?", "4.2 mm"),
    ("clearance hole for an m3 screw", "3.4 mm"), ("clearance hole for m 3", "3.4 mm"),
    ("what size hole for an m4 heat set insert", "About 5.6 mm"),
    ("what size hole do I need for an M6 bolt", "6.6 mm for M6."), ("hex key for m5", "4 mm hex"),
    ("how tight should an m4 screw be", "About 3.1 N·m"), ("tell me about M8", "M8: pitch 1.25"),
    ("20 mm H7/g6", "Hole H7: 20.000 to 20.021 mm\nShaft g6: 19.980 to 19.993"),
    ("tolerance of a 12 mm h6 shaft", "Shaft h6: 11.989 to 12.000"),
    ("density of PETG", "PETG: 1.27"), ("print settings for p e t g", "PETG: nozzle 230"),
    ("how do I dry nylon", "Dry nylon at 80"), ("compare PLA and PETG", "PLA: 1.24"),
    ("weight of a 100 x 50 x 5 mm aluminium plate", "About 67.5 g"),
    ("how heavy is a steel rod 10 mm diameter 200 mm long", "About 123 g"),
    ("what wire do I need for 20 amps", "16 AWG"), ("can 18 awg wire carry 30 amps", "No."),
    ("what gauge wire for 5 amps over 2 metres at 12 volts", "16 AWG"),
    ("colour code for a 4.7k resistor", "4.7 kΩ: yellow, violet, red"),
    ("brown black red gold resistor", "1 kΩ with 5"), ("resistor code 4k7 colours", "4.7 kΩ"),
    ("what does 104 on a capacitor mean", "104 on a capacitor is 100 nF"),
    ("closest standard resistor to 2300 ohms", "2.4 kΩ in E24"),
    ("voltage divider from 12 volts to 3.3 volts", "2.4 kΩ on top and 910 Ω"),
    ("how wide should a pcb trace be for 2 amps", "0.78 mm"),
    ("how full is a 4s battery at 15.2 volts", "About 40 percent"),
    ("storage voltage of a 4s lipo", "4S LiPo: 14.8 V nominal"),
    ("size of a 608 bearing", "608: 8 mm inside"), ("which bearing is 8x22x7", "That is a 608."),
    ("i2c address of bme280", "BME280: 0x76"), ("what uses address 0x68", "0x68 is used by MPU"),
    ("can I use mpu6050 and ds3231 together", "They fit together: MPU6050 at 0x69"),
    ("can I use a vl53l0x and a tcs34725 together", "They clash"),
    ("which pins on the esp32 are safe", "ESP32 (WROOM, DevKit). Leave alone: 6 to 11"),
    ("i2c pins on arduino nano", "Arduino Uno and Nano (ATmega328P). I2C: SDA A4"),
    ("flight time of a 650 g quad with 5 inch props and a 4s 1500 mah battery",
     "Flight time: about 10 minutes"),
    ("formula for cantilever deflection", "Cantilever deflection: d = F·L³"),
    ("what's 5 kg * 9.81 m/s^2 in N", "49.05 N"),
])
def test_questions_as_people_ask_them(question, start):
    assert (spoken.answer(question) or "").startswith(start), spoken.answer(question)


@pytest.mark.parametrize("text", [
    "abs", "steel", "open the pla folder", "send the m5 file to ravi", "play m83", "12 volts",
    "find m5 screws on amazon", "what's the weight of my drone", "buy a 608 bearing", "h7",
    "write a report on aluminium", "is the esp32 connected", "remind me to dry the petg",
    "search drone frame weight", "message ravi the tap drill for m5", "what is 5 + 5",
    "open the nano sketch", "how strong is the wifi", "M5 meeting tomorrow", "5 s",
])
def test_what_is_no_engineering_question(text):
    assert spoken.answer(text) is None


def test_the_next_question_goes_on_from_the_last():
    assert spoken.next_one("and for M6?", "tap drill for M5").startswith("5 mm")
    assert spoken.next_one("what about petg", "density of pla").startswith("PETG: 1.27")
    assert spoken.next_one("and 30 amps", "what wire for 20 amps").startswith("14 AWG")
    assert spoken.next_one("open chrome", "tap drill for M5") is None
    assert spoken.next_one("and 30 volts", "what wire for 20 amps") is None


def test_fits_and_threads_that_do_not_exist():
    for wrong in (lambda: tables.fit(20, "H7", "z9"), lambda: tables.fit(500, "H7"),
                  lambda: tables.thread("M7"), lambda: tables.lipo(4, 30),
                  lambda: tables.bearing("9999"), lambda: tables.board("esp99")):
        with pytest.raises(Unclear):
            wrong()
    assert "press fit" in tables.fit(20, "H7", "p6") and "7 mm" in tables.thread("M8x1")


def test_a_drone_is_sized():
    text = flight.about(650, 5, 4, 4, 1500, thrust=1400, current=30, rating=100)
    assert "8.6 to 1, a racer" in text and "120 A, so the battery needs 80C" in text
    assert "enough" in text
    # Twice the weight needs 2.8 times the power
    assert math.isclose(flight.hover(1300, 5) / flight.hover(650, 5), 2 ** 1.5)


@pytest.fixture
def plate(tmp_path):
    path = tmp_path / "plate.stl"
    solids.write(solids.box(100, 60, 5), path)
    return path


def test_a_3d_file_is_checked(plate, tmp_path):
    said = solids.report(plate, "petg", "A1 mini", price=1500, money="rupees")
    assert "100 x 60 x 5 mm" in said and "38 g solid" in said and "closed" in said
    assert "fits the A1 Mini" in said and "prints without support" in said and "rupees" in said
    tee = np.concatenate([solids.box(10, 10, 30) + [25, 0, 0], solids.box(60, 10, 5) + [0, 0, 30]])
    solids.write(tee, tmp_path / "tee.stl")
    said = solids.report(tmp_path / "tee.stl")
    assert "need support" in said and "Better lay it on its" in said and "2 separate" in said
    solids.write(solids.box(100, 60, 5)[:-1], tmp_path / "open.stl")
    assert "has holes: 3 open edges" in solids.report(tmp_path / "open.stl")
    solids.write(solids.box(.1, .06, .005), tmp_path / "metres.stl")
    assert "drawn in metres" in solids.report(tmp_path / "metres.stl")
    solids.write(solids.box(300, 60, 5), tmp_path / "long.stl")
    assert "too large for the A1 Mini" in solids.report(tmp_path / "long.stl", "", "a1 mini")


def test_text_stl_obj_and_3mf(tmp_path):
    corners = solids.box(10, 20, 30)
    text = "solid x\n" + "".join("facet normal 0 0 0\nouter loop\n" + "".join(
        f"vertex {x} {y} {z}\n" for x, y, z in face) + "endloop\nendfacet\n" for face in corners)
    (tmp_path / "a.stl").write_text(text + "endsolid x")
    points = corners.reshape(-1, 3)
    (tmp_path / "b.obj").write_text("".join(f"v {x} {y} {z}\n" for x, y, z in points) + "".join(
        f"f {i + 1}/1 {i + 2}/1 {i + 3}/1\n" for i in range(0, len(points), 3)))
    model = (
        '<model unit="centimeter" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'
        '<object id="1"><mesh><vertices>'
        + "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in points)
        + "</vertices><triangles>" + "".join(
            f'<triangle v1="{i}" v2="{i + 1}" v3="{i + 2}"/>' for i in range(0, len(points), 3))
        + '</triangles></mesh></object><object id="2"><components><component objectid="1"/>'
        '</components></object></resources><build><item objectid="2" '
        'transform="1 0 0 0 1 0 0 0 1 5 5 0"/></build></model>')
    import zipfile
    with zipfile.ZipFile(tmp_path / "c.3mf", "w") as archive:
        archive.writestr("3D/3dmodel.model", model)
    for name, size in (("a.stl", 1), ("b.obj", 1), ("c.3mf", 10)):
        solid = solids.read(tmp_path / name)
        assert solid.size.tolist() == [10 * size, 20 * size, 30 * size], name
        assert solid.volume == pytest.approx(6000 * size ** 3) and not solid.open_edges()


def test_3d_files_that_are_broken(tmp_path):
    for name, body in (("a.stl", b""), ("b.stl", b"hello"), ("c.3mf", b"PK no"),
                       ("d.obj", b"f 1 2"),
                       ("e.step", b"x"), ("f.stl", b"\0" * 80 + b"\xff\xff\xff\x7f" + b"\0" * 60)):
        (tmp_path / name).write_bytes(body)
        with pytest.raises(solids.NoSolid):
            solids.read(tmp_path / name)


def test_measurements_in_all_kinds_of_files(tmp_path):
    times = [f"2026-12-24 10:00:{i:02d}" for i in range(30)]
    (tmp_path / "log.csv").write_text("when,battery (V),temp (C)\n" + "\n".join(
        f"{t},{12 - i / 10:.1f},{20 + i}" for i, t in enumerate(times)))
    data = measure.load(tmp_path / "log.csv")
    assert list(data.columns) == ["when (s)", "battery (V)", "temp (C)"]
    assert data.clock == "when (s)" and data.columns["when (s)"][-1] == 29
    said = " ".join(measure.findings(data))
    assert "covers 29 s" in said and "battery (V): 9.1 to 12" in said
    # Semicolons and decimal commas, as Excel writes them in much of Europe
    (tmp_path / "eu.csv").write_text(
        "Weg;Kraft\n" + "\n".join(f"{i},5;{i * 2},25" for i in range(9)))
    assert measure.load(tmp_path / "eu.csv").columns["Kraft"].tolist()[:2] == [0.25, 2.25]
    # Names and units in two lines, columns made with spaces
    (tmp_path / "test.txt").write_text("Strain Stress\n(%) (MPa)\n0.1 35\n0.2 70\n0.3 105\n0.4 140")
    data = measure.load(tmp_path / "test.txt")
    assert list(data.columns) == ["Strain (%)", "Stress (MPa)"]
    book = Workbook()
    for row in (["rpm", "thrust (g)"], [1000, 50], [2000, 200], [3000, None], [4000, 800]):
        book.active.append(row)
    book.save(tmp_path / "motor.xlsx")
    data = measure.load(tmp_path / "motor.xlsx")
    assert data.column("thrust") == "thrust (g)" and "1 cells were empty" in data.notes[0]
    with pytest.raises(measure.NoData, match="It has: rpm"):
        data.column("banana")
    for name, body in (("a.csv", ""), ("b.csv", "just words\nand more"), ("c.xlsx", "no")):
        (tmp_path / name).write_text(body)
        with pytest.raises(measure.NoData):
            measure.load(tmp_path / name)


def test_the_formula_behind_the_points():
    x = np.linspace(1, 10, 20)
    assert measure.fit(x, 3 * x + 2).text == "y = 3·x + 2"
    assert measure.fit(x, 2 * x ** 2 - x).kind == "quadratic"
    assert measure.fit(x, 5 * np.exp(-0.5 * x)).kind == "exponential"
    assert measure.fit(x, x * 0) is None


def test_asking_for_a_graph_and_a_report(make_brain, home):
    brain = make_brain()
    (home / "thrust test.csv").write_text("throttle,thrust (g)\n" + "\n".join(
        f"{i},{i * i * 3}" for i in range(1, 15)))
    brain.index.refresh()
    said = brain.quick("plot thrust test.csv")
    assert "3·x^2, a power fit with R² = 1.0000" in said and ".png" in said
    assert "Saved" in brain.quick("plot thrust against throttle from the thrust test data")
    with pytest.raises(ToolError, match="It has: throttle"):
        brain.quick("plot voltage from thrust test.csv")
    said = brain.quick("make a lab report from thrust test.csv")
    path = next(line[6:] for line in said.splitlines() if line.startswith("Saved"))
    document = Document(path)
    assert document.inline_shapes and document.tables
    assert any("power fit" in p.text for p in document.paragraphs)


def test_asking_about_a_3d_file(make_brain, home):
    brain = make_brain()
    solids.write(solids.box(100, 60, 5), home / "bracket.stl")
    brain.index.refresh()
    assert "PLA: about" in brain.quick("check bracket.stl")
    assert "PETG: about" in brain.quick("how much filament does bracket.stl need in PETG")
    assert "fits the A1 Mini" in brain.quick("will bracket.stl fit on my A1 mini")
    brain.memory.remember("My printer is a Bambu P1S and a kg of filament costs 1200 rupees")
    said = brain.quick("is bracket.stl ready to print")
    assert "fits the P1S" in said and "rupees" in said


def test_engineering_questions_need_no_ai(make_brain):
    brain = make_brain()
    assert brain.quick("Hey, what's the tap drill for M5?").startswith("4.2 mm")
    assert brain.quick("and for M6?").startswith("5 mm")
    assert brain.quick("tap drill for m five").startswith("4.2 mm")


def pdf(pages):
    """A small real PDF with these lines on its pages."""
    out, places = [b"%PDF-1.4\n"], []

    def add(body):
        places.append(sum(map(len, out)))
        out.append(b"%d 0 obj\n%s\nendobj\n" % (len(places), body))
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))).encode()
    add(b"<</Type/Catalog/Pages 2 0 R>>")
    add(b"<</Type/Pages/Count %d/Kids[%s]>>" % (len(pages), kids))
    add(b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>")
    for i, text in enumerate(pages):
        add(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Resources<</Font<</F 3 0 R>>>>"
            b"/Contents %d 0 R>>" % (5 + 2 * i))
        stream = b"BT /F 12 Tf 50 700 Td (%s) Tj ET" % text.encode()
        add(b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream))
    start = sum(map(len, out))
    out.append(b"xref\n0 %d\n0000000000 65535 f \n" % (len(places) + 1))
    out += [b"%010d 00000 n \n" % p for p in places]
    out.append(b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(places) + 1, start))
    return b"".join(out)


SHEET = pdf(["XY1234 pressure sensor datasheet", "Pin configuration SDA SCL VDD GND",
             "Absolute maximum ratings: supply voltage VDD 4.25 V", "Package dimensions 2.5 mm"])


def test_a_datasheet_on_the_laptop(make_brain, home, ai):
    brain = make_brain()
    (home / "xy-1234 rev2.pdf").write_bytes(SHEET)
    brain.index.refresh()
    pages = datasheets.pages_for(home / "xy-1234 rev2.pdf", "what is the maximum supply voltage")
    assert pages[0][0] in (2, 3) and any("4.25 V" in text for _, text in pages)
    ai.replies.append("The supply may be at most 4.25 V (page 3).")
    said = brain.quick("what does the XY1234 datasheet say about the maximum supply voltage")
    assert said.startswith("The supply may be at most 4.25 V (page 3).") and "xy-1234" in said


def test_a_datasheet_from_the_web(make_brain, server, monkeypatch):
    brain = make_brain()
    server.pages["/other.pdf"] = (200, "application/pdf", pdf(["Quite another part"]))
    server.pages["/xy1234.pdf"] = (200, "application/pdf", SHEET)

    def search(query, limit=6):
        found = [{"url": f"{server.url}/{n}.pdf", "title": n, "text": ""}
                 for n in ("other", "xy1234")]
        brain.web.known.update(f["url"] for f in found)
        return found
    monkeypatch.setattr(brain.web, "search", search)
    monkeypatch.setattr("benchmate.web.clean", lambda url: url)  # this server is on the laptop
    said = brain.quick("get the datasheet of the XY1234")
    assert said.startswith("Here is the datasheet of the XY1234.") and "xy1234.pdf" in said
    path = brain.config.output_dir / "Datasheets" / "XY1234 datasheet.pdf"
    assert path.read_bytes() == SHEET
    assert "laptop" in brain.tool("datasheet", {"part": "XY1234"})  # not loaded a second time


def test_tools_for_the_ai(make_brain, home):
    brain = make_brain()
    assert brain.tool("calculate", {"expression": "12 V * 2 A", "unit": "W"}) == "24 W"
    assert "F: force" in brain.tool("formula", {"name": "cantilever deflection"})
    assert "ohms law" in brain.tool("formula", {}).lower().replace("'", "")
    assert brain.tool("engineering_table", {"question": "tap drill M5"}).startswith("4.2 mm")
    from benchmate.chat import pick_tools
    with pytest.raises(ToolError, match="They hold"):
        brain.tool("engineering_table", {"question": "price of eggs"})
    for request, name in (("how much does a 30 cm PLA beam bend under 5 N", "formula"),
                          ("make a graph from flight.csv", "analyse_data"),
                          ("is bracket.stl good for printing", "check_3d_file"),
                          ("what drill for an M5 thread", "engineering_table"),
                          ("max voltage of the BME280 from its datasheet", "datasheet")):
        assert name in pick_tools(brain.toolbox, request), request


@pytest.mark.parametrize("text, aloud", [
    ("4.2 mm for M5, with 0.8 mm.", "4.2 millimetres for M5, with 0.8 millimetres."),
    ("PETG: 1.27 g/cm³, 9 N·m", "PETG: 1.27 grams per cubic centimetre, 9 newton metres."),
    ("1 kg and 1 N·m, 11 mm", "1 kilogram and 1 newton metre, 11 millimetres."),
    ("T = K·F·d", "T = K times F times d."), ("force (kN)", "force in kilonewtons."),
    ("5 A. M. and 3 C files", "5 amps. M. and 3 C files."), ("25 °C", "25 degrees."),
    (r"Saved C:\Users\me\Graphs\log.png", "Saved log.png."), ("4k7", "4k7."),
])
def test_units_are_said_as_words(text, aloud):
    assert speakable(text) == aloud


@pytest.mark.parametrize("name, values, expected", [
    ("cantilever deflection", {"force": "5 N", "length": "30 cm", "width": "20 mm",
                               "thickness": "5 mm", "material": "PLA"}, "d = 61.71 mm"),
    ("cantilever deflection", {"load": "10 N", "L": "150 mm", "d": "1 mm", "material": "aluminium",
                               "width": 20}, "With a width of 20 mm it has to be 4.61 mm thick."),
    ("cantilever deflection", {"F": "10 N", "L": "150 mm", "d": "1 mm", "youngs_modulus": "69 GPa"},
     "a square bar of 6.65 mm, or a round rod of 7.59 mm"),
    ("cantilever bending stress", {"F": "50 N", "L": "200 mm", "diameter": "10 mm"}, "101.9 MPa"),
    ("tensile stress", {"force": "1 kN", "outer diameter": "8 mm", "wall": "1 mm"}, "45.47 MPa"),
    ("simply supported beam deflection", {"length": "1 m", "F": "100 N", "side": "20 mm",
                                          "material": "steel"}, "d = 0.7"),
])
def test_a_beam_is_told_by_its_width_and_thickness(make_brain, name, values, expected):
    asked = {"name": name, "values": values}
    result = make_brain().toolbox.execute("formula", asked, lambda a: False)
    assert result.ok and expected in result.text, result.text


def test_which_beam_is_not_guessed():
    with pytest.raises(Unclear, match="one end fixed.*both ends"):
        formulas.solve("beam deflection", {"F": "5 N"})
    with pytest.raises(Unclear, match="give the width and the height"):
        formulas.solve("cantilever deflection", {"F": "5 N"})
    with pytest.raises(Unclear, match="should be a length"):
        formulas.solve("cantilever deflection", {"F": "5 N", "width": "3 kg"})


def test_every_tool_takes_what_it_describes(make_brain):
    from benchmate.chat import in_short
    from benchmate.tools import validate

    def example(schema):
        if "enum" in schema:
            return schema["enum"][0]
        return {"string": "x", "integer": 1, "boolean": True,
                "array": [example(schema["items"])] if "items" in schema else None,
                "object": {k: example(v) for k, v in schema.get("properties", {}).items()} or {
                    "any": "thing"}}[schema["type"]]
    for tool in make_brain().toolbox.tools.values():
        schema = tool.definition()["input_schema"]
        validate({k: example(v) for k, v in tool.properties.items()}, schema)
        assert in_short(tool).startswith(f"{tool.name}(")


# Which material for what


@pytest.mark.parametrize(("said", "first"), [
    ("Compare PLA, PETG and ASA for a drone arm", "PETG"), ("PLA or PETG for an enclosure", "PETG"),
    ("which is better for a drone arm, PLA or PETG", "PETG"),
    ("PLA vs TPU for a phone case", "TPU"),
    ("what is the best filament for outdoor use", "PETG"), ("best material for a gear", "PETG"),
    ("should I print the bracket in PLA?", "PLA"),
    ("compare aluminium 6061 and carbon fibre for a drone frame", "carbon fibre plate"),
])
def test_which_material(said, first):
    told = advice.answer(said, "My printer is a Bambu Lab A1")
    assert f"I would take {first}" in told and "test one first" in told


def test_a_closed_printer_changes_the_choice():
    said = "compare PLA, PETG and ASA for a drone arm"
    assert "take ASA, then PETG" in advice.answer(said, "I have a Bambu P1S")
    assert "ASA would warp on your A1, which is open" in advice.answer(said, "my printer is an A1")
    assert "With an open one, take PETG" in advice.answer(said)


@pytest.mark.parametrize("said", [
    "what's the best phone for my mother", "best material for a bridge over the Thames",
    "which is better for my health, tea or coffee", "compare Ravi and Priya for a job",
    "best book for engineering"])
def test_other_advice_is_left_to_the_ai(said):
    assert advice.answer(said) is None


def test_an_answer_on_paper(make_brain, home):
    brain = make_brain()
    kind, said = brain.run("Compare PLA, PETG and ASA for a drone arm and save it as a word file.")
    file = home / "Benchmate" / "Documents" / "Compare PLA PETG and ASA for a drone arm.docx"
    assert kind == "reply" and file.exists(), said
    from docx import Document
    page = Document(file)
    assert [c.text for c in page.tables[0].rows[1].cells][:3] == ["ASA", "1.07", "2.1"]
    assert "my judgement" in page.paragraphs[-1].text


@pytest.mark.parametrize(("said", "words"), [
    ("Is the bracket good to print on an A1 mini, and what would it weigh in PETG?",
     ("Yes", "Weight in PETG", "fits the A1 Mini")),
    ("can I print the bracket on my Bambu Lab A1 mini", ("Yes", "fits the A1 Mini")),
    ("what would the bracket weigh in PETG", ("Weight in PETG",)),
    ("does the bracket need supports?", ("without support",)),
    ("how much filament does the bracket need", ("m of filament",)),
    ("can I print the long rail on an A1 mini?", ("Not in one piece", "too large")),
])
def test_questions_about_a_print(make_brain, home, said, words):
    solids.write(solids.box(80, 40, 5), home / "bracket.stl")
    solids.write(solids.box(300, 20, 5), home / "long rail.stl")
    brain = make_brain()
    brain.index.refresh()
    kind, told = brain.run(said)
    assert kind == "reply" and all(w in told for w in words), told


@pytest.mark.parametrize("said", [
    "is the bracket good to print on paper", "what would the parcel weigh in total",
    "can I print the report", "is the bracket good to print and how do I tell my boss",
    "what would the bracket weigh in unobtainium"])
def test_other_questions_about_a_print_are_for_the_ai(make_brain, home, said):
    from benchmate import commands
    solids.write(solids.box(80, 40, 5), home / "bracket.stl")
    brain = make_brain()
    brain.index.refresh()
    assert commands._printable(brain, said) is None
