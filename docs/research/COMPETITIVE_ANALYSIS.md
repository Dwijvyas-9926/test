# What others do, and what to take from it

Phase 0 of [the directive](../DIRECTIVE.md), December 2026. **Facts** were read at the linked source.
**For us** is my own recommendation. Numbers are the authors' own, on their own tests, and do not
predict how this product will do. What could not be read is marked **not verified**.

## The lessons that count

1. **Not checking is what makes agents fail.** In [OSWorld 2.0](https://arxiv.org/html/2606.29537v1)
   the best agent finished 20.6 % of 108 long tasks. The authors say the failures are not about clicking
   or coding: agents drop conditions, guess instead of asking, and skip the check.
2. **The official way beats the screen.** UFO² prefers an interface of the program over its window, and
   needs fewer steps that way.
3. **Keep the state outside the AI.** OpenHands writes every event to a log. OSWorld 2.0 names state that
   exists only in the AI's text as a reason for failures.
4. **Safety belongs in code.** Every serious project separates "how risky is this" from "who has to say yes".

## Agents for the desktop

### Microsoft UFO² and UFO³
| | |
|---|---|
| Sources | [Paper](https://arxiv.org/html/2504.14603), [code](https://github.com/microsoft/UFO) (MIT, Python 3.10+, Windows 10+) |
| Architecture | One agent splits the task, one agent per program works on it. States as a machine, one of them waits for a yes |
| Capabilities | UI Automation together with pictures of the screen, interfaces of programs first, several steps predicted and each checked before it runs |
| Strengths | Predicted steps cut the number of AI questions by up to 51.5 % at a similar success rate |
| Weaknesses | About 10 s of AI time per step, tasks take 1 to 2 minutes, 27.9 % success on Windows Agent Arena with GPT-4o. Over 62 % of the failures there came from controls that were not found |
| For us | **Adopt:** the check before each predicted step (we have a start of it), the state that waits for a yes, reading a program's own interface first. **Don't copy:** an AI question for every click. The separate desktop is announced as in development, so don't build on it |
| Priority | High |

### Anthropic computer use
| | |
|---|---|
| Source | [Documentation](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool) |
| Architecture | The AI looks at screenshots and gives mouse and keyboard steps |
| Strengths | Works with any program, also without controls |
| Weaknesses | The documentation itself warns: slow for some uses, sometimes assumes a step worked without looking, and text on the screen can give it orders. It asks for a separate machine, few rights and a human yes for steps with consequences |
| For us | **Adopt:** as the last way for programs that show no controls, with a look after every step. **Don't copy:** as the normal way |
| Priority | Low, Phase 3 at the earliest |

### Open Interpreter
| | |
|---|---|
| Sources | [Code](https://github.com/OpenInterpreter/open-interpreter), [documentation](https://www.openinterpreter.com/docs/desktop/install) |
| Architecture | Today a program in Rust that grew out of OpenAI Codex (Apache). The old Python project lives on elsewhere |
| Capabilities | One chosen folder it may use, a sandbox of the system on Windows too, any AI, a voice that runs on the laptop |
| Weaknesses | Built for code. An open shell is its strength and its risk |
| For us | **Adopt:** one folder per task as the only place to write. **Don't copy:** the open shell. The directive forbids it for good reason |
| Priority | Medium |

### Perplexity Computer
| | |
|---|---|
| Source | [Product page](https://www.perplexity.ai/hub/products/computer) (the maker's own words, closed code) |
| Architecture | Plan, then a fitting AI for each step, side by side where possible, then a review of the result. A sandbox per task |
| Strengths | Shows the plan, delivers finished work, asks "once or never" |
| Weaknesses | Cloud, paid, cannot be inspected |
| For us | **Adopt:** a visible plan, and the review before delivery. **Don't copy:** hundreds of connections. A few that work are worth more |
| Priority | High for plan and review |

## Agents for software

### OpenHands
| | |
|---|---|
| Sources | [Paper about its SDK](https://arxiv.org/html/2511.03690), [code](https://github.com/OpenHands/OpenHands) (MIT), [documentation](https://docs.openhands.dev) |
| Architecture | Actions and results have types (Pydantic). One log of events, only added to, from which the state can be built again |
| Strengths | Judging the risk is separate from asking for a yes. After a rewrite of the core, failures caused by the system fell by 61 % |
| Weaknesses | Meant for code in containers. Running without a container gives it all files |
| For us | **Adopt almost as it is:** typed actions and results, the log of events, risk and yes as two parts. **Don't copy:** the container and the server for many users |
| Priority | Highest. It is the model for Phase 1 |

### LangGraph
A library for steps with stored states. Its current licence and storage were **not verified** in this
round. **For us:** our tasks need about ten states and one database file. That is a few hundred lines
that we can test completely. A library would add dependencies and a second way of doing things. Not now.

## Connecting tools: Model Context Protocol

The [version of 28 July 2026](https://modelcontextprotocol.io/specification/2026-07-28) has no session
any more, long tasks are an extension that is asked for its state, and tools may describe their output
with a schema. It says that a user must agree before a tool runs.

**For us:** the new contract for tools should have the same fields (name, description, input and output
schema), so that each tool can be offered to other programs without extra work. Tools of others get our
own risk level, never the one they claim. Priority: high for the shape, medium for connecting.

## Engineering programs

| Program | Facts | For us |
|---|---|---|
| **KiCad** | The [command line](https://docs.kicad.org/master/en/cli/cli.html) checks boards and schematics with exit codes, exports parts lists, netlists, drill files and models, and runs job files. The [interface for a running KiCad](https://dev-docs.kicad.org/en/apis-and-binding/ipc-api/) can time out while KiCad is busy | Command line first, as today. The running interface only to show something |
| **Fusion 360** | Autodesk offers a tool server inside Fusion, and one in the cloud. Read only in search results, because the help pages need a browser: **not verified** | Check on a laptop with Fusion before Phase 6. If it holds, it replaces most of our add-in |
| **EasyEDA Pro** | There is an [official command line](https://prodocs.easyeda.com/en/api/guide/cli.html) from client 4.1.70. It controls the running editor and is marked as beta | Phase 6, behind a switch |
| **DigiKey** | [Official interface](https://developer.digikey.com) with sign-in and limits per minute and day | First choice for stock, price and state of a part. Needs a free key of the user |
| **Nexar (Octopart)** | [Free plan](https://nexar.com/api) of 100 parts. State of a part and datasheets cost extra | Not first |
| **Mouser** | The page refuses automatic reading: **not verified** | Only with the user's own key |
| **LCSC** | Sources contradict each other: **not verified** | Prepare a cart in the browser, as today |
| **OctoPrint** | The [job interface](https://docs.octoprint.org/en/main/api/job.html) gives state and progress | The first printer that can prove "the print is complete" |
| **Bambu Studio and printers** | No official open interface was found in this round | Slice and open the file. Don't claim anything about the print |

## Voice

| Part | Now | Candidate in the directive | Judgement |
|---|---|---|---|
| Speech to text | Parakeet and Moonshine through sherpa-onnx | faster-whisper | Compare both with the same recordings before a change. The present one gives a text about 0.6 to 0.9 s after the last word |
| Wake phrase | Own spotting through sherpa-onnx | [openWakeWord](https://github.com/dscripka/openWakeWord) | The licence of its ready models was **not verified**. Compare misses and false alarms first |
| Speech | Supertonic | [Piper](https://github.com/OHF-Voice/piper1-gpl) | Piper's maintained version is under the GPL. That decides about the licence of the whole product. Stay |

## Tests for agents

| Test | Facts | For us |
|---|---|---|
| [OSWorld](https://arxiv.org/abs/2404.07972) | Each task has a prepared start and a function that looks at the real result. People managed 72 % | The model for `tests/benchmarks`: prepare, ask, look |
| [OSWorld 2.0](https://arxiv.org/html/2606.29537v1) | Long tasks with 27 checkpoints on average. Counts side effects such as leaked keys | Count half done and side effects, not only success |
| [WebArena](https://arxiv.org/abs/2307.13854) | Has tasks that cannot be done, to see whether the agent says so | Add such tasks. They find false success |

## Order of what to adopt

1. Structured results with checks, and a log of events (OpenHands, OSWorld).
2. States that wait for a yes, and a visible plan (UFO², Perplexity).
3. The official interface of a program first (UFO², KiCad, DigiKey).
4. One folder per task (Open Interpreter).
5. Tools in the shape of the Model Context Protocol.
6. Looking at the screen as the last way (computer use).
