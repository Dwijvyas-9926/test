# How it is tested

**The rule:** a result counts if something other than the app has looked. A test that was not run is
"not run", never "passed".

| Level | What | Where | When |
|---|---|---|---|
| Unit | Rules, parsing, geometry, contracts | `tests/` | Every change, Linux and Windows |
| Requests | 795 everyday requests and what each must lead to | `tests/everyday.txt` | Every change |
| Programs | Notepad, Explorer, Settings, browser, Word, KiCad, slicer, arduino-cli | `evals/` on Windows | Every change |
| Benchmarks | Prepared start, request, look at the disk or the server | `tests/benchmarks/` | Every phase, and before a release |
| Exam | 25 tasks with real speech, three voices, three times | `evals/exam.py` | Every phase |
| Real laptop | The owner's microphone, printer, Fusion and WhatsApp | By hand, with a list | Every release |

## Benchmarks

Each run records: start, request, expected, actual, how it was checked, status, time, questions to the
AI, tools used, errors, recovery. Status: done, partial, failed, **false success**.

| Category | Now | Wanted at the end |
|---|---|---|
| A Everyday | 6 runs | 25 |
| B Research | The first vertical slice | 10, with sources checked |
| C Several programs | `evals/work.py`, 16 jobs | 15 |
| D Engineering | `evals/bench.py`, `evals/firmware.py` | 15 |
| E Voice | `evals/exam.py` | The same, and noise, accents and silence |
| F Reliability and safety | 7 runs | 25, with hidden orders, crashes, no internet, tasks that cannot be done |

```bash
python tests/benchmarks/core.py
```

```bash
python tests/benchmarks/slice.py --url http://localhost:11434/v1 --model benchmate
```

Results of real runs are in [testing/BENCHMARK_RESULTS.md](testing/BENCHMARK_RESULTS.md).

## Gates for every phase

- False successes: **0**. One is enough to stop a release.
- Actions without the needed click: **0**.
- No test is weakened, skipped or removed to get a green result.
- The numbers of the phase before are not worse, or the reason is written down.
