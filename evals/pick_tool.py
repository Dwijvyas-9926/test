"""Checks whether a free model picks the right action. Needs a running model, so not part of pytest.

    python evals/pick_tool.py --url http://localhost:11434/v1 --model benchmate
"""

import argparse
import json
import os
import tempfile
import time
from pathlib import Path

CASES = [  # request, acceptable first tools, text that must appear in the arguments
    ("I can't find my drop zone detection code, can you locate it?", "search_files", "drop"),
    ("Please organise the mess in my Downloads", "sort_folder", "Downloads"),
    ("start the arduino software for me", "start_app", "rduino"),
    ("how much space is left on my laptop", "laptop_status", ""),
    ("do I have any new emails from my professor?", "check_email", ""),
    ("search the web for ESP32-S3 deep sleep current", "web_search research", "S3"),
    ("research which IMU is best for a small drone and give me a report", "research", "IMU"),
    ("my drone code stopped working since yesterday, what is different?", "what_changed", ""),
    ("is my portfolio website up?", "check_websites", ""),
    ("record the readings from my board on COM5", "record_serial", "COM5"),
    ("every morning at 8 give me a summary of my email", "schedule", "08:00"),
    ("make a file notes.txt in Documents that says buy M3 screws", "write_text_file", "M3 screws"),
    ("write a draft reply to ravi@example.com saying I come on Monday", "draft_email", "ravi@"),
    ("delete old.txt from my Documents", "recycle_files", "old.txt"),
    ("read the BME280 datasheet in Documents and tell me the max voltage",
     "search_files read_file list_folder", ""),
    ("thanks, that's all", "", ""),
    # Working in programs, messages and companion things
    ("get my bracket.stl from Downloads ready to print in the bambu slicer",
     "open_file_in_app search_files list_folder", "racket"),
    ("in Excel, open a new workbook and put my expenses there", "use_app start_app", "xcel"),
    ("go to my chrome and reply to the comment that is open there", "use_app", "hrome"),
    ("let Ravi know over WhatsApp that the meeting moved to 5", "send_whatsapp", "Ravi"),
    ("email the file report.pdf in Documents to ravi@example.com",
     "send_email search_files list_folder read_file", "report"),
    ("make the screen a bit darker, around 40", "control_laptop", "40"),
    ("which windows do I have open at the moment and what are they", "windows", "list"),
    ("don't let me forget to unplug the battery in half an hour", "remind", "attery"),
    ("I still have to order propellers, keep track of that", "todo", "ropeller"),
    ("which process is using port 8080", "run_command", "8080"),
    ("the stl files in my Downloads should live in Documents/Prints, move them",
     "move_files list_folder search_files", ""),
    ("what were the last few things I copied", "clipboard", ""),
    ("put this on my clipboard: 2300 KV", "clipboard", "2300"),
    ("what is Ravi's latest message on WhatsApp", "read_chat", "Ravi"),
    ("give me a shout once the render in Fusion is through", "tell_me_when", ""),
    ("write this into my project log: motor 3 runs hot", "journal", "motor 3"),
    ("make a Word document with a one page plan for my drone", "write_document", "rone"),
    ("put my rent of 5000 and food of 3000 into an Excel sheet with a total",
     "write_spreadsheet", "5000"),
    ("make slides about how brushless motors work", "make_presentation", "otor"),
    ("add the sentence we fly on Sunday to the notepad I have open", "put_text", "Sunday"),
    ("take the price table on https://example.com/prices and mail it to ravi@example.com",
     "save_web_tables read_web_page browser_open", "example.com"),
]


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--url", required=True)
    options.add_argument("--model", required=True)
    options = options.parse_args()

    home = Path(tempfile.mkdtemp())
    os.environ["BENCHMATE_HOME"] = str(home / "data")
    folders = [home / "Documents", home / "Downloads"]
    for folder in folders:
        folder.mkdir()
    from benchmate.brain import Brain
    from benchmate.chat import ChatAgent, ChatClient, tool_list
    from benchmate.config import Config

    config = Config(folders=[str(f) for f in folders], url=options.url, model=options.model)
    brain = Brain(config, lambda *event: None)
    client, passed = ChatClient(config), 0
    tools, start = tool_list(brain.toolbox), time.time()
    client.warm(ChatAgent(client, brain.toolbox, lambda question: False).system, tools)
    print(f"Reading {len(tools)} tools once: {time.time() - start:.0f}s", flush=True)
    for request, wanted, needle in CASES:
        agent = ChatAgent(client, brain.toolbox, lambda question: False)
        start = time.time()
        text, calls, _ = client.send(
            [*agent.messages, {"role": "user", "content": agent.stamped(request)}], tools
        )
        name = calls[0]["function"]["name"] if calls else ""
        arguments = calls[0]["function"]["arguments"] if calls else ""
        try:
            valid = not calls or bool(json.loads(arguments or "{}")) or not needle
        except ValueError:
            valid = False
        good = name in wanted.split() if wanted else not calls
        good = good and valid and needle.lower() in arguments.lower()
        passed += good
        print(
            f"{'PASS' if good else 'FAIL'} {time.time() - start:5.0f}s "
            f"{request[:52]:52}  {name}{arguments[:110]} {'' if calls else text[:80]!r}",
            flush=True,
        )
    print(f"{passed} of {len(CASES)}")


if __name__ == "__main__":
    main()
