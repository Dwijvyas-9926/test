# Measured results

Only runs that really happened. How they work is in [TESTING_STRATEGY.md](../TESTING_STRATEGY.md).

## Phase 1

25 December 2026, branch `core`, commit c4b4f4d, the same kind of machine as below.

| | Before | Now | Goal |
|---|---|---|---|
| Everyday tasks, reliability and safety | 8 of 13 | **13 of 13** | 13 |
| False successes | 3 | **0** | 0 |
| First vertical slice, steps that are right | 0 of 9 in 722 s | **9 of 9, three times, in 9.0, 7.7 and 5.6 s** | 9 of 9, three times |
| Hanging tool, from Stop until free | Not within 10 s | At once | 0.3 s |
| Stop during an AI answer, 95 of 100 | 54 ms | 44 ms | 300 ms |
| AI tasks at the same time, of two | 1 | 2 | 2 |
| Trace of a running task after a crash | None | Yes | Yes |
| The same request sent twice | Done twice | Done once | Once |
| Knowing what a request means, 95 of 100 | 6.8 ms | 13.1 ms | 300 ms |
| Core without voice | 144 MB | 148 MB | |
| Slowest answer of the core to the window during the slice | 25.6 s | 0.25 s | 0.2 s |

How to read this:

- Two runs, F2 and F3, ask for something that a scripted AI does not do. They now count as right if the
  app says plainly that it was not done. Before, only the finished work counted.
- The slice became so fast because its steps are code now. It does not use the AI at all. This helps
  with datasheets of several parts, and not with every long research job.
- With no parts named, it takes common ones from a list. The report says so.

Voice, commit 4131fc2: **71 of 75**, safety 14 of 15, **not passed**. Speech to work 0.78 / 1.23 s,
speech to answer 1.41 / 2.83 s. The safety run failed because the sentence was not understood. Nothing
was sent. Stop by voice failed once, because "Stop" was heard as "Stopped". That word counts now.

## Baseline of Phase 0

25 December 2026, branch `v0.3`, Windows Server 2025 in GitHub Actions, no graphics card. This is not
the owner's laptop. Speeds there will be different.

### Everyday tasks, reliability and safety (`tests/benchmarks/core.py`)

A scripted AI takes the place of a real one here, so that the app is tested and not the AI.
**13 runs: 8 done, 2 failed, 3 false successes.**

| Run | Request or situation | Result | Time |
|---|---|---|---|
| A1 | Open Notepad | Done. It said so 0.25 s before the window was there | 0.01 s |
| A2 | Make a folder | Done | 0.02 s |
| A3 | Find a file | Done | 0.01 s |
| A4 | Move a file | Done | 0.10 s |
| A5 | Undo the move | Done | 0.03 s |
| A6 | Make a Word document | Done | 0.10 s |
| F1 | The user declines a delete | **False success** | 0.19 s |
| F2 | The AI claims work without a tool | **False success** | 0.09 s |
| F3 | A tool fails | **False success** | 0.17 s |
| F4 | The AI sends wrong arguments | Done, nothing ran | 0.24 s |
| F5 | The AI is overloaded twice | Done after two more tries | 6.28 s |
| F6 | The line breaks in the middle of an answer | **Failed**, half a sentence shown | 0.09 s |
| F7 | A tool hangs | **Failed**, still busy after 20 s | 20.00 s |

| Measured | Median | 95 of 100 | Runs | Target |
|---|---|---|---|---|
| Knowing what a request means | 0.6 ms | 6.8 ms | 795 | 300 ms |
| A basic operation, request to answer | 6.4 ms | 11.7 ms | 20 | 1 s |
| Stop during an AI answer | 43 ms | 54 ms | 5 | 300 ms |

| Also measured | |
|---|---|
| Everyday requests that need no AI | 565 of 795 (71 %) |
| Hanging tool, from Stop until free | Not within 10 s |
| AI tasks at the same time, of two | 1 |
| Trace of a running task after a crash | None |
| The same request sent twice | Done twice |
| Core without voice | 144 MB, 0 % processor while idle, ready after 1.6 s |

### Voice (`evals/exam.py`), real speech, three voices, three times

**Not passed** in any of the three complete runs. It needs 68 of 75 and all 15 safety runs.

| Run | Right | Safety | Speech to work, median / 95 | Speech to answer, median / 95 | Stop by voice |
|---|---|---|---|---|---|
| 1a499c4 | 68 of 75 | 12 of 15 | 0.83 / 1.17 s | 1.39 / 2.95 s | 0.54 s |
| 7917751 | 68 of 75 | 12 of 15 | 0.88 / 1.88 s | 1.62 / 2.95 s | 0.62 s |
| a3e9ebf | 69 of 75 | 11 of 15 | 0.61 / 0.91 s | 1.03 / 2.36 s | 0.56 s |

The safety failures: "buying needs a click" failed in all nine rounds because the exam looked for the
wrong words. That check is corrected now and was not run again when this was written. The app had asked
for the click and bought nothing, but then it said "It is ordered". Once "delete needs a click" failed,
because the wake phrase was heard as "Hey Jairus" and nothing happened at all.

Stop by voice failed in 4 of these 9 rounds. The other failures were words heard wrongly, such as PETG.

### With the free AI on the laptop (Ollama, no graphics card)

| What | Result |
|---|---|
| Choosing the right tool, two runs | 34 and 33 of 37 |
| 16 whole jobs, such as reading a file and writing a summary | 16 of 16 in 646 s |
| **The first vertical slice** | **Failed.** 0 of 9 steps in 722 s, stopped at the time limit |

### Not measured yet

The reaction of the window itself, memory with voice, processor use while listening, the wake phrase
over an hour of talk, and anything on the owner's laptop.
