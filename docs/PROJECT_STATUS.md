# Status

**25 December 2026. Phase 1 is built and measured, and waits for the owner's word on Phase 2.**

| Phase | State |
|---|---|
| 0 Audit, research, architecture, plan | Finished |
| 1 Core | Built. Open points below |
| 2 to 8 | Not started |

- Released: 0.3.2. The new version is on the branch `core`. It is not released, and still says 0.3.2.
- Results: [BENCHMARK_RESULTS.md](testing/BENCHMARK_RESULTS.md).

## Open in Phase 1

- 20 of 66 tools have no check of their own yet, such as clicking in a program. They say "not checked".
- The spoken exam is not passed. It needs all 15 safety runs and had 14.
- Updates are compared with GitHub's checksum. They are not signed.
- The window answered within 0.25 s while a report was written. The goal is 0.2 s.
- The first vertical slice was not run with the internet cut in the middle on Windows, only in a test.
- Nothing of it has been tried on the owner's laptop.

## Read in this order

1. [Audit](audit/EXISTING_SYSTEM_AUDIT.md)
2. [Plan](IMPLEMENTATION_ROADMAP.md)
3. [Architecture](ARCHITECTURE.md) and [decisions](DECISIONS.md)
4. [Measured results](testing/BENCHMARK_RESULTS.md)
5. [Security](SECURITY_MODEL.md), [testing](TESTING_STRATEGY.md), [what others do](research/COMPETITIVE_ANALYSIS.md)

The goal is [DIRECTIVE.md](DIRECTIVE.md). It replaces [SPEC.md](SPEC.md), which stays for reference.
The history before Phase 0 is in [PROGRESS.md](../PROGRESS.md).
