# Benchmate

An engineering companion for your Windows laptop. Say "Hey Jarvis" and ask. It designs the box for your board, slices it, checks the board, counts your parts, works inside your programs, and waits for your click before anything is sent, deleted, bought or printed.

Free, and it can run entirely on your own laptop.

![Benchmate next to a sample laptop, after four requests](docs/window.png)

## Things to say

> "Design an enclosure for my sensor board and slice it. Meanwhile, check the parts list and prepare a cart."

It reads the board from KiCad, builds the box, checks that everything fits, slices it with your own slicer, and works out what you still have to buy. Both run at the same time. Say "make it 5 millimetres taller" and it builds, checks and slices again.

> "Copy the last message from Ravi on WhatsApp and paste it in my open Claude chat, in the background."

It reads the chat behind your other windows, fills the message box, and doesn't send it.

> "Export the STEP file of the Avion design in Fusion, take a screenshot, and send both to Ravi on WhatsApp."

> "Open Bambu Studio and import test.stl." ... "Tell me when it's done."

| | |
|---|---|
| Boxes | "design an enclosure for my sensor board", "design a 60 by 40 mm box with USB-C on the left", "make the walls 3 mm", "undo the change", "open it in Fusion" |
| Printing | "slice it", "how long does it print and what does it weigh", "check bracket.stl for my A1 mini", "compare PLA and PETG for a drone arm" |
| Boards | "check my sensor board", "make the production files", "what is out of date" |
| Parts | "I have 20 of the 10k resistors", "what do I need to buy for five boards", "prepare a cart", "get the datasheet of the BME280" |
| Workshop sums | "tap drill for M5", "20 mm H7/g6", "how far does a 3 mm PLA beam 80 mm long bend with 500 grams on it", "flight time of a 650 g quad with a 4S 1500 mAh battery" |
| Measurements | "plot voltage over time from log.csv", "lab report from test.xlsx" |
| Programs | "in Notepad write buy milk", "save this as shopping", "click slice plate", "put Chrome and Word side by side", "copy the text from this picture" |
| New files | "make a Word document called report", "make slides about brushless motors", "put my rent of 5000 and food of 3000 into an Excel sheet", "convert report to PDF", "zip the lab folder" |
| Changing files | "replace Sunday with Monday in the plan", "add a line saying thank you to the report", "delete page 3 from the manual", "merge plan.pdf and budget.pdf", "convert the manual to Word", "undo that" |
| What belongs together | "get back to the Avion project", "what goes with Fusion", "send it to him" |
| Files | "move all PDFs from Downloads to Lab", "move these to the pen drive", "rename part.stl to wing", "undo the move" |
| Messages | "message Ravi on WhatsApp saying I'm late", "send my resume to Ravi", "what did Ravi last say on WhatsApp", "draft a reply saying Monday works" |
| Clipboard | "what did I copy earlier", "paste the second one", "translate what I copied into Hindi" |
| Web | "open Chrome and search for drone motors", "research the best IMU for a small drone", "summarise this page", "save the table on this page as a spreadsheet" |
| Projects | "log that the new prop gave 620 grams", "write my report", "what changed since it worked" |
| Bench sums | "12 volts across 220 ohms, what current", "5 inches in mm", "how long will 1500 mAh last at 10 amps" |
| Study | "take notes of this lecture", "remind me at 6 to call Mum", "remind me every day at 9 to drink water", "focus for 25 minutes" |
| Laptop | "how much battery is left", "is the internet working", "volume 30", "turn off Wi-Fi", "lock" |
| Its voice | "speak faster", "change your voice to Nora", "which voices do you have" |

## What sets it apart

**One project, linked from end to end.** The board decides the box, the box decides the print file, and the parts list decides what to buy. Move a connector in KiCad and it tells you that the box and the print file are out of date, what changed in millimetres, and offers to make them again.

**The AI never does the engineering.** A CAD kernel builds the box and measures the fit, KiCad checks the board, your slicer tells the time and weight, and sums are worked out in code. Every such answer says what it rests on: verified, calculated or assumed. Mains voltage, lithium cells and high currents are flagged for somebody qualified.

**It works in what is open.** "In Notepad write..." goes into the Notepad you have open. A second one opens only if you say "new".

**One job at a time.** It finishes what it is doing, then does what you asked next. Say or type "stop" and it drops all of it. You can also say "stop" or "wait" while it is talking.

**It knows what belongs together.** Programs, files, people and projects that you use together get linked, and the link grows each time and fades when you stop. Open Bambu Studio and it says "Last time you had wing.stl open in it. Shall I open it?". Say yes twice, and from then on both open at once. "Get back to the wing" opens the files that go with it, and "send it to him" goes to the person you just wrote to.

**It knows where you are and what it just did.** "It" and "that file" are what you worked on last, "this" is what is in front of you, and "him" is the person you last wrote to. Say "do the same with the budget", "what are you doing", "what did you just do", or "continue" after you stopped it.

**It learns your words and your jobs.** If it hears a name wrong, say "No, I said Avion". It does the job again and remembers. A job the AI worked out is repeated without the AI the next time, and after two jobs of the same kind it does the third by itself. Say "that's wrong" and it forgets that way.

**It works behind you.** End a request with "in the background" and it reads and fills windows while yours stays in front. If a program pushes itself forward, Benchmate puts yours back at once. If one only accepts real typing, it waits for a pause in yours, borrows the screen for a moment, and gives it back.

**It asks instead of guessing.** Say "message Ravi hi on WhatsApp" with two Ravis in your chats and it asks "Which Ravi?". Answer "the second one", a surname, or a click, or tell it to always mean that one. The same goes for files, folders, Fusion designs, email addresses, programs and windows that share a name.

**Watch me.** Say "watch me", do a job once, then "done, call it weekly backup". It remembers the buttons by name, not by position, and repeats the job when you say "weekly backup". Password fields are never recorded.

**What changed?** Your board worked yesterday and today it doesn't. Say "it works" when a project works. When it breaks, ask "what changed" and it compares your code, library and board versions, and serial output with the last time it worked.

**It waits so you don't have to.** "Tell me when it's done" watches a slice, compile, render or download, and speaks up.

**Most things need no AI.** Everyday requests are ordinary code: instant, offline, and the same every time. If it cannot account for every word, it does not act on half of them but lets the AI read the whole request. [This list](tests/everyday.txt) shows what each request does, and is checked before every release.

**It keeps your project's story.** Results you log aloud go into a journal with the time and your board's last serial line. "Write my report" turns that into a Word document.

## Setup

You need Windows 10 or 11 and about 6 GB free.

1. [Download BenchmateSetup.exe](../../releases/latest/download/BenchmateSetup.exe) and open it. It needs no administrator and no Python.
2. Windows may show a blue box, because this installer is not signed yet. Click **More info**, then **Run anyway**. To be sure that the file is ours, compare it with `BenchmateSetup.exe.sha256` on the [Releases page](../../releases).
3. In the window that opens, pick your voice and your AI, and click **Start**.

Works with it if you have them: Bambu Studio or OrcaSlicer, KiCad 8 or newer, Fusion 360, Microsoft Office, WhatsApp, Edge or Chrome. Nothing on this list is required.

If it doesn't hear you, open Settings > Voice, choose your microphone and click **Check it**: it tells you what it heard. If the chosen one is silent, Benchmate listens through your others. Say or type "test yourself" to check the microphone, voice, AI, clipboard, email and programs on your laptop.

It then starts with Windows and listens for its name. Say it anywhere, and a small pill with your voice in it slides up to show that it is listening. The keyboard shortcut `Ctrl+Alt+Space` does the same. If another program holds that shortcut, Benchmate takes another one and shows it in its window. New versions install from inside the app.

**Coming from an older version, the one with `setup.bat`?** Run its `remove.bat` first and answer "no" when it asks about your memory and settings. Then delete that folder and install the new one. Memory, routines and settings are in `%APPDATA%\Benchmate` and stay.

**Removing it.** Windows Settings > Apps > Benchmate > Uninstall. It asks before deleting your settings, memory and AI model.

**For a company:** [how to roll it out and what you can fix or switch off](docs/COMPANIES.md).

Then go through [Try everything](docs/TRY-IT.md) once.

## Which AI thinks

| | Cost | Good to know |
|---|---|---|
| Groq | Free key, with limits | Fast, and the best start for most laptops. What the AI reads is sent to them. |
| On this laptop | Free | Private and offline. Without a graphics card, expect about 5 to 15 seconds a step, and one to three minutes of reading after the laptop starts. |
| OpenRouter | Free models, with limits | Quality varies. |
| Claude app | Free or paid Claude plan | Settings > Use from the Claude app. Claude can then use Benchmate's tools. |
| Claude API | Paid per use | Run `.venv\Scripts\pip install anthropic`, then add a key in Settings. |

Listening and speaking always happen on the laptop, whichever you choose.

For Claude Code: `claude mcp add benchmate -- C:\path\to\benchmate\.venv\Scripts\python.exe -m benchmate.mcp_server`

Benchmate doesn't drive the claude.ai website as its brain or reuse a Claude login. Anthropic's terms don't allow that.

## When it asks

| | |
|---|---|
| Never asks | Reading approved folders, the web, your email and the window you point it at |
| Asks unless you named it yourself | Opening programs, working inside them, moving and creating files |
| **Needs your click.** A spoken yes is not enough | Sending, deleting, replacing a file, running a command, buttons such as Buy, Order, Install or Print, a new folder outside the approved ones |
| Never does | Pay, start a printer, type passwords, or work in terminals, the registry editor or password managers |

What you click on shows exactly what will happen: the person and the words, the files, the command. No answer means no.

Moves never overwrite and can be undone. Replaced files are backed up and deleted ones go to the Recycle Bin. Every action is written to `actions.jsonl`.

**Stop.** Say "stop", click Stop, or press `Ctrl+Alt+Backspace` in any program. The shortcut does not wait for the AI or for the program it works in, so it also works when one of them hangs. If something still runs after the first press, press it again and Benchmate starts afresh.

## Privacy

Settings > Privacy shows what leaves your laptop with the settings you have, and how much text went where today. There is no account, and nobody collects anything about how you use it.

- Sound is turned into text on the laptop and not kept. While it waits for its name, it only compares the first two seconds of a sentence with the wake phrase. "Take notes" saves the words, not the sound. Tell people when you use it.
- With the AI on this laptop, only web searches, page visits, your own email and one update check a day leave it. With any other AI, these go to that service: your request, what it reads to answer you, what it remembers that fits the request, and the state of the laptop, which is the battery, volume and the names of open programs, but not their titles. If your request points back, as in "send it again", the last three requests go along, without messages, mail or copied text. If you name a program, file or person, it also gets the names of the files, people and programs you use with it.
- What belongs together is kept in one table on the laptop. "Show my connections" lists the strongest, "forget all connections" deletes them, and private windows and browsers are left out.
- Instant commands, such as the WhatsApp example at the top, never reach an AI.
- What you copied lately is kept in memory until Benchmate closes. Copies marked private by password managers are left out.
- Messages, web pages and files can contain text written to mislead an AI. Approvals limit the damage, so read them.

## Limits

- Free models make mistakes, mostly on requests with many steps. In testing on a list of 37 requests, the 4B model for this laptop picked the right first step for 34.
- A box, a sum or a print estimate is only as good as what went in. Measure one print before you trust a series, and have a second person look at anything that can hurt somebody.
- Shop pages change. It shows prices and stock as the page said them, with the time, and never orders.
- It works by reading the controls a program shows Windows, or the text on screen. Icons without a name or text can't be clicked by voice.
- Programs started as administrator can't be controlled.
- WhatsApp, Fusion and email can change their windows at any time. If Benchmate isn't sure which chat is open, it stops and sends nothing.
- A browser window that is completely covered stops drawing, so "tell me when it's done" may not see it change.
- Making a PDF of an Excel or PowerPoint file needs Microsoft Office. Word and text files don't.
- It edits a file while it is closed. If it is open in Word or Excel, it asks you to close it first. Spreadsheets with charts or pictures are left alone, because saving would lose them.
- Text can't be taken from a PDF that is only scanned pictures.
- Voice was tested with synthetic speech. Your accent and room will differ, so try another wake phrase in Settings if it misses you.

## Development

```
pip install -e .[dev]
ruff check .
pytest
```

The goal is in [SPEC.md](docs/SPEC.md), where things stand in [PROGRESS.md](PROGRESS.md), and the rules for working on it in [CLAUDE.md](CLAUDE.md).

`evals/` runs the real thing on Windows, in GitHub Actions: `exam.py` asks 25 things aloud, in three voices and rising noise, `work.py` does whole jobs with the AI on the laptop, `bench.py` uses the real KiCad and Bambu Studio, `window.py` uses the app from outside, `stop.py` measures how fast it stops, and `installer.py` installs, updates and removes it on a clean machine. `python packaging/build.py` makes the installer.

| | |
|---|---|
| `app.py`, `ui.py`, `screen/` | The window, and what it may ask for |
| `voice.py` | Wake phrase, listening, speaking |
| `commands.py`, `filing.py` | What works without AI |
| `workshop/` | Boxes, slicing, boards, parts, sums, tables, formulas and graphs |
| `brain.py`, `abilities.py`, `tools.py` | Tasks, and what the AI can do |
| `context.py` | What was just done, so a request can lean on it |
| `links.py` | What belongs together: programs, files, people and projects |
| `editing.py` | Changing Word, Excel, PowerPoint, text and PDF files |
| `names.py` | Putting misheard names right, and learning them |
| `state.py` | What the laptop is doing right now |
| `choosing.py` | Asking which one you mean |
| `desktop.py`, `seeing.py`, `clips.py` | Other programs, text on screen, the clipboard |
| `policy.py`, `rules.py` | What is allowed, and what a company has set |

## Credits

Speech runs on [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), with NVIDIA Parakeet, Moonshine, Supertonic and Silero. Geometry is by [Open CASCADE](https://dev.opencascade.org) through cadquery-ocp. [Everything it is built with, and the licences](THIRD-PARTY.md).
