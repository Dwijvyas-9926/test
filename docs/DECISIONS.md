# Decisions

**Proposed** ones wait for the approval of the owner.

| # | Decision | Why | State |
|---|---|---|---|
| 1 | Keep the code, replace the core of the execution | Commands, engineering, voice and safety work and are tested. The faults are in the loop | Proposed |
| 2 | Own small orchestrator, not LangGraph | About ten states and one database. Testable to the last line, no new dependency | Proposed |
| 3 | Pydantic for inputs and results | Already installed through two other packages. Schemas for the AI and for MCP come for free | Proposed |
| 4 | SQLite with plain SQL and a version number, not SQLAlchemy | One writer, four new tables. The present store works | Proposed |
| 5 | Threads with limits, not a rewrite in asyncio | Automation of Windows, audio and CAD block by nature. Mixing both costs more than it gives | Proposed |
| 6 | Stay with pywebview, not PySide6 | The window works, tests and installer exist. PySide6 means writing every page again and has the conditions of the [LGPL](https://pypi.org/project/PySide6/). Look again in Phase 8 if a measurement speaks against it | Proposed |
| 7 | Stay with sherpa-onnx, Parakeet and Supertonic | Measured on Windows, no PyTorch. faster-whisper and openWakeWord get a comparison with the same recordings in Phase 2. [Piper](https://github.com/OHF-Voice/piper1-gpl) is under the GPL | Proposed |
| 8 | Stay with Ollama and one small local AI, any other AI by choice | Free. 33 to 34 of 37 tools chosen right, 16 of 16 whole jobs | Proposed |
| 9 | Playwright and UI Automation, no pywinauto | Both work today. pywinauto would be a second way to do the same | Proposed |
| 10 | Standard logging with JSON lines, not structlog | The record of actions is there already | Proposed |
| 11 | One process first, two later if measured | See ARCHITECTURE.md | Proposed |
| 12 | Wiring of parts is parked | Finished and tested, not released. No new features before the approval | Done |

## For the owner

| Question | My advice |
|---|---|
| Name | "Jarvis" as the wake phrase and in private is fine. As the name of a public product it can collide with the rights to the film character. That needs a lawyer, not me. Keep Benchmate as the name in public |
| Licence | Without one, nobody may use the code. Apache 2.0 protects against patent claims, MIT is shorter. I advise Apache 2.0 |
| Release 0.4.0 first? | No. It would carry the false success. Fix that in Phase 1, then release |
