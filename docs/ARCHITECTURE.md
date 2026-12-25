# Architecture

**Proposal of Phase 0. It is not built until the owner approves it.** Today's structure and its faults
are in [the audit](audit/EXISTING_SYSTEM_AUDIT.md), the reasons for each choice in [DECISIONS.md](DECISIONS.md).

## The idea in one sentence

A request becomes a task on the disk, code runs its steps, a check decides the status, and the answer
is built from what was checked.

```
 Window ─┐                                      ┌─ files, documents
 Voice  ─┼─> Conversation ─> Orchestrator ──────┼─ web, research
 Other  ─┘        │          plan, states,      ├─ programs, browser     <- capabilities
 programs         │          order, locks       ├─ mail, messages
                  │              │              └─ engineering
                  │              ├─> Permissions   may it run, and who has to click
                  │              ├─> Verification  did it happen
                  │              ├─> Task store    SQLite, every event
                  │              └─> Models        only where an AI is needed
                  └──── answer built from the checked results
```

## The seven layers

| Layer | Today | Target |
|---|---|---|
| 1 Window | `ui.py`, one page | Stays (pywebview). New: list of tasks with plan, state, history, pause and cancel |
| 2 Voice | `voice.py`, several flags | The same engines, with one state machine: idle, listening, transcribing, understanding, executing, speaking |
| 3 Models | One AI, one reserve | A table: kind of work → AI. Private things only to the local one. A broken answer is asked again |
| 4 Orchestrator | `Brain.submit`, a thread | `core/tasks.py`: tasks, steps, dependencies, states, locks |
| 5 Capabilities | `Tool`, returns a sentence | `core/capability.py`: contract with input, output, risk, time limit, retry, check |
| 6 Runtime | Threads without limits | `core/runtime.py`: workers, limits on time, cancel, retry, recovery after a crash |
| 7 Specialists | `workshop/` | Stay plain code. Only research and documents get an AI loop of their own, with their own tools |

## A task

States: `created → planning → ready → running → verifying → completed`, and `waiting_for_approval`,
`blocked`, `failed`, `cancelled`, `partially_completed`. Only listed changes of state are possible. Each
one is an event in the store.

| Table | Holds |
|---|---|
| `task` | id, request, objective, state, priority, folder, times, answer |
| `step` | task, capability, input, needs (other steps), state, attempts, result, verification |
| `event` | Everything that happened, in order, only ever added to |
| `artifact` | Files with size and checksum, and which step made them |

After a crash, a step that was running is checked first. If its effect is there, it counts. If not, and
if the step may be repeated, it runs again. Everything else waits for the user. Nothing moves the mouse
by itself after a restart.

## A capability

```python
class Capability(BaseModel):
    name: str                      # "filesystem.create_folder"
    description: str
    input: type[BaseModel]
    output: type[BaseModel]
    risk: Risk                     # looks, changes, sensitive, commits (buys, sends, publishes)
    timeout: float
    retry: Retry                   # how often, on which errors, and whether repeating is harmless
    needs: tuple[Lock, ...] = ()   # screen, keyboard, a file, a program
    run: Callable
    verify: Callable | None        # a capability with an effect and without this is refused

class Outcome(BaseModel):
    status: Literal["verified", "partially_verified", "unverified", "failed", "declined", "cancelled"]
    data: BaseModel | None
    evidence: list[str]            # "C:/…/Research exists, made at 14:02:11"
    error: Error | None            # kind, message, whether to try again
```

The 65 tools move over in groups. An adapter lets old ones run in the new runtime, with the status
`unverified` until they have a check. So the app works on every day of the change.

## The answer

Code writes the facts: what was done, where the files are, what failed, what was not checked. The AI may
put them into words. A sentence that claims more than the status is replaced by the plain facts.

## Model or no model

1. Fixed command or learned way: no AI (71 % of the everyday list).
2. A known kind of job, such as "research and report": the plan is code, the AI fills in words and choices.
3. Everything else: the AI makes a plan first. It is checked against the capabilities before a step runs.

## Processes

| | Phase 1 | Later (decision in Phase 7) |
|---|---|---|
| Window, voice, core | One process, clear borders in the code | Core of its own, joined by a named pipe that only this user can open |
| Hanging tools | A worker process for tools that can hang and need no window | The same |

Two processes cost memory and time at the start and bring new faults. The border comes first in the code,
the second process only if measurements show the need.

## What stays as it is

`stopping.py`, `policy.py`, `rules.py`, `leaving.py`, the store of keys, `commands.py` with its list of
requests, the voice engines, the engineering programs, the installer.
