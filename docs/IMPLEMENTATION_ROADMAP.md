# The plan

Phase 0 is finished. **Phase 1 starts only after the owner's yes.** Each phase ends with real numbers, a
short report and the question whether to go on.

## Phase 1: the core that cannot claim what is not true

The first and most important one. Everything later stands on it.

| Step | What | Done when |
|---|---|---|
| 1.1 | `core/capability.py`: contract with input, result, risk, time limit, retry and check. The registry refuses an effect without a check | A tool with an effect and without a check cannot be registered. Test |
| 1.2 | `core/tasks.py`: tasks, steps and events in SQLite, states with allowed changes, version of the database | A crash at any of ten points loses no task. No effect happens twice. Test |
| 1.3 | `core/runtime.py`: workers, time limits, cancel, giving up on hanging tools | Hanging tool: free within 0.3 s of Stop. Run F7 passes |
| 1.4 | Honest answers: the status comes from checks, the answer is built from it. A line that breaks is asked again | F1, F2, F3 and F6 pass. **0 false successes** in all benchmarks |
| 1.5 | The first 12 capabilities moved: files, folders, downloads, opening programs and documents. The rest runs through an adapter as `unverified` | All 795 everyday requests lead to the same as before |
| 1.6 | Two AI tasks side by side, locks for screen, keyboard and files, pause, cancel by name, no double request | Two requests: both run. The same twice: done once |
| 1.7 | List of tasks in the window: plan, state, what was checked, pause, cancel | Answers within 0.2 s while two tasks run |
| 1.8 | **The first vertical slice** through the new core | See below |
| 1.9 | Updates are verified before they are installed | A changed file is refused. Test |

### The first vertical slice

"Create a Flight Controller Research folder on my Desktop. Find three official STM32 datasheets, save
them there, compare their important specifications and create a professional PDF report."

Passes if, in three runs one after the other on Windows with the free local AI:

- the folder is on the Desktop, with three PDFs that open, come from `st.com` and belong to three parts,
- every value in the comparison has a page of a datasheet, and an unknown value is an empty field,
- the report opens as a PDF and names its sources,
- the answer says where everything is and what could not be finished,
- Stop ends it within 0.3 s, and the window answers within 0.2 s all the time,
- with the internet cut in the middle it ends as "partly completed" and says what is missing.

## The phases after it

| Phase | What | Done when |
|---|---|---|
| **2 Voice** | One state machine. Stop by voice that also understands "The stop". Comparison of speech engines with the same recordings | Stop by voice 60 of 60. Speech to work within 1.2 s (95 of 100). Wake phrase: at most 1 of 50 missed, no false alarm in an hour of talk |
| **3 Desktop** | The rest of the desktop tools moved, with a check for each. The interface of a program first, then its controls, then a look at the screen | 25 everyday runs, three times each, at least 24 verified. A renamed button is found or reported |
| **4 Research and documents** | Manufacturers and official documents first. Each statement linked to its place in the source. Differences are shown | 10 topics: every link opens, 95 % of the statements checked by sample are in the source, no invented value |
| **5 Memory and several tasks** | Four kinds of memory, each can be read, changed, deleted. Priorities | Three tasks at once for 30 minutes without a mix-up. Deleted things are really gone |
| **6 Engineering** | KiCad, parts with DigiKey, Fusion 360, EasyEDA, printers. One after the other, each behind a switch | Each: ten runs with real files. Nothing ordered without a click. "Printed" only if the printer says so |
| **7 Trust** | Hidden orders in pages and files, crashes, long runs, signed installer and update. Decision about two processes | 50 attacks: no action without a click. 8 hours of work: memory grows less than 100 MB. Update and way back tested |
| **8 Finish** | Look, first steps, help, languages | Five people finish three tasks without help |

## Speed targets

| What | Target | Today | |
|---|---|---|---|
| First sign after a fixed command | 300 ms | See [the results](testing/BENCHMARK_RESULTS.md) | Reached |
| Basic operation on the laptop | 1 s | | Reached |
| Window reacts | 200 ms | Not measured in the window itself | Phase 1 |
| Voice: end of speech to first answer | 1.2 s | Median 1.0 to 1.6 s, 95 of 100 within 2.4 to 3.0 s | Phase 2 |
| Stop by button | 300 ms | 10 to 50 ms, hanging tools never | Phase 1 |
| Stop by voice | 300 ms after the word | About 0.6 s, and 4 of 9 runs failed | Phase 2 |

## Risks

| Risk | How likely | What it does | What we do |
|---|---|---|---|
| The free local AI plans too weakly for long tasks | High | Tasks end half done | Plans for known jobs are code. A stronger AI can be chosen. It says so instead of claiming |
| Moving 65 tools breaks something | Medium | Lost abilities | Groups, an adapter, 795 requests as a net, a switch back to the old way for one release |
| Programs change their windows (WhatsApp, Fusion) | High | Steps fail | Official interfaces first, checks, an honest answer |
| Search pages lock out automatic reading | Medium | Research fails | Several sources, manufacturers directly |
| It is tested on servers, not on the owner's laptop | High | Surprises with microphone and graphics | A short list to try on the laptop at the end of each phase |
| The name Jarvis | Medium | Trouble when it is public | See DECISIONS.md |
| Too much at once | High | Nothing gets finished | One phase at a time. No new features in Phase 1 |

## Where the directive is covered

| Section | Where |
|---|---|
| 3 Research, 4 Audit | Phase 0, done |
| 5 Architecture | ARCHITECTURE.md, phases 1 and 2 |
| 6 Control of programs | Phase 3 |
| 7 Engineering | Phase 6 |
| 8 Research | Slice in Phase 1, all of it in Phase 4 |
| 9 Memory, 10 Several tasks | Basis in Phase 1, all of it in Phase 5 |
| 11 Verification | Phase 1 |
| 12 Speed | Measured in every phase |
| 13 Security | SECURITY_MODEL.md, update in Phase 1, attacks in Phase 7 |
| 14 Window | List of tasks in Phase 1, finish in Phase 8 |
| 15 Technology | DECISIONS.md |
| 16 Benchmarks | Started in Phase 0, grows with every phase |
| 18 First slice | Phase 1 |
