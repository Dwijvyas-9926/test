"""What can be asked, by topic: for the Help page, "help" and "what can you do with KiCad"."""

from __future__ import annotations

import re

# Topic, other words for it, and for each ability: what to say, and what it does
TOPICS: list[tuple[str, str, list[tuple[str, str]]]] = [
    ("Boxes, CAD and 3D printing",
     "print printing printer bambu bambu studio slicer stl step cad enclosure case box 3d fusion "
     "fusion 360 orca filament", [
         ("design an enclosure for a 60 by 40 mm board, 12 mm tall, with USB-C on the left",
          "a real CAD model with a picture, STEP and STL"),
         ("make it 5 mm taller", "changes the last box and checks that everything still fits"),
         ("check bracket.stl for my A1 mini", "size, weight, cost and problems before you print"),
         ("slice it in PETG", "time and material from your own slicer. Printing needs a click"),
         ("why is my print stringing", "the usual causes, the likeliest first"),
         ("import test.stl into Bambu Studio", "opens the program and loads the file"),
     ]),
    ("Electronics and code",
     "kicad pcb board circuit electronics arduino esp32 sketch firmware code serial resistor "
     "programming platformio parts components", [
         ("check my sensor board", "KiCad's electrical and design rules, in plain words"),
         ("export the gerbers", "the files for the board maker, only if the checks pass"),
         ("what do I need to buy for 5 sensor boards", "your parts list against your stock"),
         ("I have 20 10k 0805 resistors", "keeps your stock"),
         ("prepare a cart", "a shopping list with links. You order yourself"),
         ("compile my sketch", "errors in plain words, with the line"),
         ("upload blink to the ESP32", "after a click"),
         ("what does the board say", "listens to its serial port and keeps a log"),
         ("why did my board crash", "the reason in plain words, and the line of your sketch"),
         ("resistor for a red LED at 5 V", "the sums and the nearest value you can buy"),
         ("get the datasheet of the BME280", "finds the PDF and answers with the page number"),
     ]),
    ("Drones", "drone drones quad quadcopter fpv flying uav motor motors esc lipo", [
        ("flight time of a 650 g quad with 5 inch props and a 4S 1500 mAh battery",
         "worked out, with what it is based on"),
        ("can I fly tomorrow in Pune", "wind, gusts and rain by the hour"),
        ("why do my motors get hot", "the usual causes, the likeliest first"),
        ("what KV for a 5 inch quad on 6S", "typical builds"),
        ("how long to charge a 1500 mAh battery at 1C", "time and current"),
    ]),
    ("Sums and workshop tables",
     "mechanical engineering sums math maths calculation calculator units screws formulas "
     "conversions tolerances", [
         ("5 inches in mm", "units"),
         ("5 kg * 9.81 m/s^2 in N", "sums that know their units"),
         ("tap drill for M5", "threads, holes and heads"),
         ("20 mm H7/g6", "fits with their limits"),
         ("will a 6 mm steel rod 40 cm long fixed at one end hold 10 kg",
          "stress, bending and the safety margin"),
         ("formula for bolt torque", "with what each letter means"),
         ("compare PLA and PETG", "from the tables, and save it as a PDF if you like"),
     ]),
    ("Data and reports", "data graph graphs plot csv excel lab report word documents pdf", [
        ("plot voltage over time from log.csv", "a graph and what is in it"),
        ("lab report from test.xlsx", "as a Word document"),
        ("log the new arm broke at 40 N", "your project's journal"),
        ("write my report", "a Word report made from the journal"),
        ("make a table of my motors in Excel", "new Word, Excel, PowerPoint and PDF files"),
        ("replace draft with final in report.docx", "changes a file, and undo takes it back"),
        ("merge a.pdf and b.pdf", "works on PDFs"),
    ]),
    ("Files", "file files folder folders explorer downloads documents", [
        ("find the motor datasheet", "by its name or by what is in it"),
        ("move all PDFs from Downloads to Lab", "and \"undo the move\" takes it back"),
        ("open the last screenshot", "files, folders, programs and websites"),
        ("what goes with the drone project", "the files, people and programs that belong to it"),
        ("get back to the drone project", "opens them"),
    ]),
    ("Programs and the browser",
     "program programs app apps window windows chrome edge browser internet web google youtube", [
         ("open Chrome and search for brushless motors", "in the browser you name"),
         ("in Notepad write the parts I need", "in the window that is already open"),
         ("click Export, type hello, press Ctrl+S", "works in the window in front"),
         ("put Chrome on the left and Notepad on the right", "arranges windows"),
         ("summarise this", "reads the page or document in front"),
         ("explain this error", "what it means and how to fix it"),
         ("research carbon fibre frames", "several sources, with links"),
     ]),
    ("Messages and email", "whatsapp message messages mail email gmail outlook people", [
        ("message Ravi on WhatsApp saying I am late", "sent after you click"),
        ("send bracket.step to Ravi on WhatsApp", "also a file or a screenshot"),
        ("copy the last message from Ravi and paste it into Claude", "between programs"),
        ("check my email", "what is new"),
    ]),
    ("Reminders, lists and the day",
     "reminder reminders list lists todo todos notes calendar day timer time weather planning", [
         ("remind me in 20 minutes to check the print", "also \"timer 5 minutes\""),
         ("shut down at 11 pm", "one thing, once, at a later time"),
         ("every day at 8:00 briefing", "on a schedule"),
         ("add buy solder to my list", "\"my list\" shows it"),
         ("where was I", "what you had open and worked on"),
         ("what did I do today", "from what you asked and used"),
         ("weather tomorrow", "in your town"),
         ("focus 25", "holds all notices while you work"),
     ]),
    ("The laptop", "laptop computer pc windows settings volume brightness battery wifi", [
        ("volume 30, dark mode, lock", "also brightness, Wi-Fi, Bluetooth and music"),
        ("why is my laptop slow", "what is using it, and what helps"),
        ("what did I copy earlier", "the clipboard, now and before"),
        ("take a screenshot", "and \"read the text in this picture\""),
        ("tell me when it's done", "watches a print, compile or download"),
    ]),
    ("Me", "yourself you benchmate jarvis voice", [
        ("change your voice to Maya, speak faster", "how I sound"),
        ("remember that my printer is an A1 mini", "kept for later. \"What do you know\" shows it"),
        ("watch me", "shows me a job once. \"Done, call it export\" keeps it"),
        ("take notes", "writes down a lecture and sums it up"),
        ("stop", "stops at once. So does the Stop button"),
        ("what leaves my laptop", "what is sent where, and what was sent today"),
        ("test yourself", "checks every part of me on this laptop"),
    ]),
]


def everything() -> str:
    parts = ["Ask in your own words, by voice or typed. Some things to try:"]
    for topic, _, rows in TOPICS:
        parts.append(f"{topic}\n" + "\n".join(f"- {say}: {does}" for say, does in rows))
    return "\n\n".join(parts)


def rows() -> list[dict]:
    """For the page."""
    return [{"topic": topic, "others": others, "tries": tries} for topic, others, tries in TOPICS]


def about(what: str) -> str:
    """What can be done with KiCad, for my drone, in Excel. Empty if there is nothing about it."""
    words = re.sub(r"^(?:the|my|a|an|this) ", "", what.lower().strip(" .?!"))
    for topic, others, tries in TOPICS:
        if words == topic.lower() or re.search(rf"\b{re.escape(words)}\b", others):
            first = [t for t in tries if words in " ".join(t).lower()]
            shown = [*first, *(t for t in tries if t not in first)]
            return f"{topic}. You can say:\n" + "\n".join(f"- {s}: {d}" for s, d in shown)
    return ""
