# Where things stood before Phase 0

**The current state is in [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md), the goal in
[docs/DIRECTIVE.md](docs/DIRECTIVE.md).** This page stays as the history.

The goal is [docs/SPEC.md](docs/SPEC.md). This page says how it is followed, what was decided and
why, what is known not to work, and what comes next.

**Now:** getting 0.4.0 ready. Phases 1 to 7 of the goal exist and are tested on real Windows
machines in GitHub Actions. They still have to prove themselves on the owner's laptop, with their
microphone, their WhatsApp, their Fusion 360 and their printer.

## The goal, section by section

| Section | What was done with it |
|---|---|
| 0 Role | Taken over: SPEC, CLAUDE and this file. |
| 1 One linked project, stays responsive, learns | Built. The board drives the box, the parts list drives the shopping list, and what is out of date is flagged. Memory is in files and lists that can be read, changed and deleted. |
| 2 Rules | All eight are in code and in tests. Before, a spoken yes was enough to send something. Now sending, deleting, running a command and anything that looks like paying need a click. |
| 3 Study first | Done for the projects that could be found, see below. The speed test of voice stacks was replaced by measuring the voice that is already in Benchmate, on Windows. |
| 4 Architecture | Most of it was there: plain code first, AI second, everything on the laptop. New: several tasks at once with locks on the screen, the keyboard and files. |
| 5 Domains | Box, slicing, board checks, parts list and shopping list are done as described there. |
| 6 Phases | Followed as an order of work, not as separate projects, because most of 1 to 4 existed. |
| 7 Gates | 25 tasks, three voices, three runs each: `evals/exam.py`. The gates "wait for my approval" were skipped, because the owner asked for work through one night without questions. |
| 8 Final demo | It is a test: `tests/test_bench.py::test_the_final_demo`, with a stand-in for the slicer. The real slicer is tested on its own. |

### Done differently, on purpose
- **Wake phrase and shortcut together, not push-to-talk first.** The wake phrase already worked and
  is what the owner uses. `Ctrl+Alt+Space` is there too.
- **No paid AI by default.** The budget line is empty, and the owner asked for something free. A
  strong paid model can be chosen in Settings.
- **No second AI that reviews the first one.** Sums, tables, the CAD kernel, KiCad and the slicer
  check the results. Those are better witnesses than a second opinion.
- **Building on Benchmate, not on another project.** See the study.
- **State after a restart:** lists, reminders, projects and memory survive. A half-finished task does
  not start again by itself, because nobody would expect the mouse to move after a restart.

### Still blank in "About me", and what was assumed
| Blank | Assumed until it is filled in |
|---|---|
| Laptop | Windows 10 or 11, no strong graphics card |
| Budget for an AI | None |
| Programs | Fusion 360, Bambu Studio, Arduino IDE, KiCad |
| Printer and its connection | A Bambu Lab printer. Benchmate slices and opens the plate, and never starts a print |
| Languages and accent | English |
| First three real tasks | Fusion export to WhatsApp, a WhatsApp message into a Claude chat, research into a report |

## What was studied

| Project | Decision |
|---|---|
| OpenSky | Young desktop agent, MIT. Nothing it does is missing here. Not used. |
| Mikuda | No project of this name was found. |
| OpenClaw | Not used: many security advisories, and harmful add-ons in its marketplace. |
| Pipecat, LiveKit Agents | Sound, free licences, made for servers and phone calls. Benchmate's own voice loop runs offline in one process. Their models for "finished speaking" are the best idea to take over next. |
| KiCad MCP servers | Several good ones. Benchmate calls KiCad's own `kicad-cli` directly, which leaves out one moving part. |

## Decisions
- Sums that people ask at a bench are done in code, with a line that says what they rest on. A small
  AI once put the density of PLA where its stiffness belongs. If a question still reaches the AI, it
  comes with the checked formula.
- An instant command has to account for every word. If it cannot, it does nothing and the AI reads
  the whole request.
- The CAD kernel, KiCad and the slicer run as separate programs, so Stop and a crash are harmless.
- The bend of a beam, the fit of a box and the time of a print are never the AI's word.

## Known limits
- Shop prices and stock were tested with saved pages, not with live shops.
- A box for a KiCad board uses its real 3D models if KiCad has them. Without them it uses usual
  sizes, and says so.
- With the free AI on the laptop, some long jobs still go wrong. See the numbers in the README.
- Printed parts are weaker across their layers than any formula here says.

## Next
1. What the owner finds on their own laptop. That comes before anything new.
2. A better sign that somebody has finished speaking.
3. Signing the installer, so Windows does not warn about it. That costs money or an application.
