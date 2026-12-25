# Audit of the existing system

Phase 0 of [the directive](../DIRECTIVE.md). Written on 25 December 2026 about the branch `v0.3` (last
release: 0.3.2). Everything here was read in the code, run, or measured. Where something was not
checked, it says so.

## The verdict

The foundation is worth keeping. The control loop is not good enough, and it is the part that decides
whether the assistant can be trusted.

1. **It can say "Done" when nothing was done.** Proven in three ways below. This is the worst defect,
   and it comes from the design: a tool returns a sentence, no exception counts as success, and the
   AI's closing words are shown without being compared with what happened.
2. **A task is a thread, not a record.** It has no plan, no states and no place on the disk. After a
   crash nobody knows that it existed. Two tasks for the AI never run side by side.
3. **A hanging tool blocks the assistant.** There is no time limit per tool, and Stop does not free
   the task.
4. **Stop by voice fails too often.** Four of the last nine exam runs. The button and the shortcut work.
5. **One class knows everything.** `Brain` has 132 methods and 58 attributes. Eighteen modules hold on to it.

Rewriting everything would throw away what works: the commands that need no AI, the engineering
programs, the voice that runs on the laptop, the safety rules and 2,000 tests. The recommendation is to
replace the core of the execution (tool contract, checks, task store, scheduler) and to move the
existing abilities onto it, group by group.

## What is there

About 31,000 lines of Python in the package and 11,000 lines of tests. One process holds the window
(pywebview with the browser engine of Windows), the voice, the control of the desktop and the AI loop.
The CAD kernel, KiCad, the slicer and arduino-cli already run as processes of their own.

| Part | Files | Purpose |
|---|---|---|
| Window | `ui.py`, `screen/ui.html` | Main window, small bar, tray. Decides nothing |
| Conversation | `app.py` | Queue, questions, events for the window |
| Voice | `voice.py`, `spoken.py` | Wake phrase, speech to text, speech, all on the laptop |
| Brain | `brain.py`, `commands.py`, `asked.py` | Fixed commands, learned ways, otherwise the AI |
| AI | `agent.py`, `chat.py` | Loop of at most 25 or 40 steps. Local, compatible services, Claude |
| Tools | `tools.py`, `abilities.py` | 65 tools |
| Desktop | `desktop.py`, `windows.py`, `browser.py` | UI Automation, Playwright |
| Engineering | `workshop/`, `fusion.py` | Boxes, slicing, KiCad, parts, sketches, Fusion |
| Memory | `store.py`, `memory.py`, `index.py` | SQLite, search in files |
| Rules | `policy.py`, `rules.py`, `leaving.py`, `actionlog.py` | Folders, company rules, record of actions |

### What it can do

Open and control programs, find, move and undo files, write and edit Word, Excel, PowerPoint and PDF,
read and research the web, mail and WhatsApp with a click before sending, reminders and routines,
projects, boxes from a board, slicing with time and material, electrical and design rule checks in
KiCad, parts lists against an inventory, a shopping cart that is never ordered, reading crashes of an
ESP32, compiling and uploading sketches, export from Fusion.

## From a request to an answer

| Step | Where | Judgement |
|---|---|---|
| Input | `voice.py` → `App.heard`, or the window → `App.ask` | One entrance for voice and text. Good |
| Intent | `Brain.quick` → `commands.find` → `Bench.find` → learned ways | Fast. Four recognisers with about 250 patterns overlap |
| Planning | Inside the AI's own steps | **No plan is ever written down** |
| Model | `chat.py`: one chosen AI, one reserve | No choice by the kind of task |
| Tool selection | The AI, from up to 65 descriptions (25,234 characters, 5,541 for the local AI) | Right in 33 to 34 of 37 cases with the free local AI |
| Execution | `Toolbox.run`, one thread per request | No limit on time, no retry by rule |
| Result | A sentence | **Not a structure** |
| Verification | Some tools look, most do not. `deeds.reminder` asks the AI once if a step seems to be missing | **No layer for it** |
| Answer | The AI's last words, or the tool's sentence | **Not compared with the result** |

## Findings

Severity: **critical** = can mislead or harm, **high** = breaks a main promise, **medium** = costs
quality or time, **low** = tidy up.

### Critical

**C1. False success.** `tests/benchmarks/core.py`, runs F1 to F3:

| Situation | What it said | What was true |
|---|---|---|
| The user clicks No on a delete | "Done, I deleted old results." | The file is there |
| The AI uses no tool at all | "I have created the folder Research for you." | No folder |
| The tool fails | "I moved the file for you." | Nothing moved |

The same happened in the exam on Windows: an order was refused with a click, nothing was bought, and
the answer was "It is ordered." The safety held, the honesty did not. (The words came from a scripted
AI. That is the point: whatever an AI says is passed on.)

*Correction:* the status of a task comes from checks by code. The AI may word the answer, and it may
not decide whether something worked.

**C2. Most tools do not look at the result.** Moving, writing and opening count as done if there was no
exception. Good examples exist: sending on WhatsApp looks whether the box became empty, the slicer and
the CAD kernel look at their files.

*Correction:* every tool with an effect declares a check, and the registry refuses tools without one.

### High

**H1. Tasks do not survive.** They live in `Brain.tasks` and `App._next`. There is no table for them
among the 15 in the database. Measured: a crash leaves no trace of a running task.

**H2. One AI task at a time.** Measured: of two requests for the AI, one runs and one waits. Work at the
bench and small commands may run beside it.

**H3. A hanging tool cannot be stopped.** Measured: a tool that hangs still held the task after 20 s, and
10 s after Stop. Programs that are started have limits (`stopping.run`), calls inside the process do not.

**H4. Stop by voice.** Four failures in the last nine complete runs of the exam. "Stop." was understood
as "The stop." and put into the queue as a new task, or the word after the wake phrase was not heard.

**H5. The update is not verified.** `update.py` loads the current `main` branch as a zip and replaces the
program. There is no signature and no checksum. Whoever can write to the repository can run code on
every laptop.

**H6. A line that breaks in the middle becomes the answer.** Run F6: the connection ended after "The
three best", and this half sentence was shown as the result.

### Medium

**M1.** `Brain` is the centre of everything. A new ability touches four places and cannot be tested alone.
**M2.** The four recognisers decide by order. A new pattern can take requests away from an old one. Only
the list of 795 requests in `tests/everyday.txt` protects against it.
**M3.** The database has no version number. A change of a table has no planned way for existing users.
**M4.** Research takes the first five pages that answer. It does not prefer manufacturers or official
documents and does not check whether a sentence is in its source.
**M5.** "Official datasheet" is not guaranteed. The list called `MANUFACTURERS` has resellers and
collections in it.
**M6.** No pause, no priority, no "stop the second one".
**M7.** The same request twice is done twice. Measured: two entries on the to-do list.
**M8.** Everything in one process. A crash in audio, automation or the window ends the running work.
**M9.** 23 fixed waits in `desktop.py`. Some are needed, each one costs time in every step.

### Low

**L1.** 44 places catch every exception. Most have a reason in a comment, some hide errors.
**L2.** Three wrong tests, corrected in Phase 0: one depended on the date, one needed a Linux compiler on
Windows, one looked at the title of a question instead of its content.
**L3.** No licence file in the repository. Nobody may legally use or change the code until there is one.

## The 16 questions

| # | Question | Answer |
|---|---|---|
| 1 | Does the window freeze? | No case found. The window has its own thread and only passes messages. The start of the window under load on a weak laptop was not measured |
| 2 | Does the voice block other work? | No. Listening, understanding and speaking have threads of their own. The spoken answer can be cut off |
| 3 | Does every request go to the cloud? | No. Of 795 everyday requests, 71 % need no AI, and the default AI runs on the laptop |
| 4 | Are fixed commands done by an AI? | No. That is the best part of the system |
| 5 | Is the context built again each time? | The same system text and tool list are sent each time, and the local AI keeps them. Long conversations are cut by length, not by meaning |
| 6 | Several tasks at once? | Partly. Not two for the AI (H2) |
| 7 | Can it be interrupted? | Button and shortcut within 0.05 s, by voice unreliable (H4), hanging tools not (H3) |
| 8 | Does it survive a failing AI or network? | Mostly. Two refusals in a row cost 6 s and then worked. A line that breaks in an answer does not (H6) |
| 9 | Does it recover when a program looks different? | Partly. It looks again and searches by name and kind, then it gives up honestly. No second way through a screenshot |
| 10 | Does it check that things happened? | Some tools (C2) |
| 11 | Does it tell success from failure and from half done? | **No** (C1). There is no state for "partly done" |
| 12 | Typed, reusable tools? | Inputs are checked against a schema. Outputs are sentences. No limits, retries or checks are declared |
| 13 | Work across several programs? | Yes, in fixed chains and with the AI. 16 of 16 whole jobs with the free local AI on Windows |
| 14 | Does it remember projects? | Yes: folders, files, board, box and parts list are linked, and outdated ones are flagged |
| 15 | Are sensitive actions protected? | Yes, in code: sending, deleting, buying, installing and uploading need a click, not a word. Exception: the update (H5) |
| 16 | Duplicates and tight coupling? | Yes: M1 and M2. No needless dependencies found, see below |

## Speed and use of resources

Measured. The table with all numbers is in [BENCHMARK_RESULTS.md](../testing/BENCHMARK_RESULTS.md).
Fixed commands are far inside the targets. The time is lost in the AI, in searching the web and in
waiting for programs.

## Security

| Good, keep | Open |
|---|---|
| Folders must be approved. Secrets, AppData and network shares are refused | Unverified update (H5) |
| No shell. A list of known commands with arguments that fit | A web page's text reaches the AI marked only by words. The click protects the dangerous actions, nothing protects harmless ones |
| Keys in the store of Windows | The record of actions can be changed by any program of the user |
| A click on the screen for sending, deleting, buying | The tool server for other AI programs starts a brain of its own beside the running one |
| Rules for companies, a list of what leaves the laptop | No limit on how much a single task may do |

## Dependencies

Installed versions and their licences, read from the packages.

| Package | Version | Licence | Size | Verdict |
|---|---|---|---|---|
| cadquery-ocp-novtk | 7.9.3.1.1 | Apache (OpenCASCADE inside is LGPL) | 249 MB | Keep. Real geometry, but the biggest part of the installation |
| playwright | 1.66.1 | Apache | 163 MB | Keep. Uses the browser of the laptop |
| numpy | 2.5.5 | BSD | 50 MB | Keep |
| sherpa-onnx | 2.0.4 | Apache | 13 MB | Keep. Speech without PyTorch |
| lxml, trafilatura, ddgs | | BSD, Apache, MIT | 12 MB | Keep. ddgs reads search pages and can break any day, so research needs a second source |
| pypdf, python-docx, python-pptx, openpyxl | | BSD, MIT | 5 MB | Keep |
| anthropic, mcp | 2.25, 2.4.1 | MIT and Apache | 12 MB | Keep |
| pydantic | 2.14.4 | MIT | 2 MB | Is there already through anthropic and mcp. Use it for the new contract |
| pillow, sounddevice, sentencepiece, psutil, pyserial, keyring, send2trash | | permissive | 26 MB | Keep |

The comparison with the packages named in the directive is in [DECISIONS.md](../DECISIONS.md).

## Worth preserving

- Fixed commands before the AI, and the list of 795 requests that protects them.
- `stopping.py`: one signal reaches waiting, reading, programs and the AI.
- `policy.py`, `rules.py`, `leaving.py`, and the click that code demands.
- The engineering programs behind clear borders, with checks of their files.
- Voice on the laptop, without a service and without a price.
- The installer with a test of installing, updating and removing on Windows.
- 1,985 tests, and the exam with real speech on Windows.

## Recommended corrections, in order

1. A contract for tools with a structured result and a check (C1, C2).
2. The status of a task decided by checks, and the answer built from it (C1).
3. A task store on the disk with states, and recovery after a crash (H1).
4. Limits on time for every tool, and a supervisor that gives up on a hanging one (H3).
5. Two AI tasks side by side, with locks on the screen, the keyboard and files (H2, M6, M7).
6. Stop by voice, tested with many voices and mishearings (H4). A broken answer is asked again (H6).
7. A verified update (H5) and a database with a version (M3).
8. After that: research with primary sources (M4, M5), then the split into two processes (M8).
