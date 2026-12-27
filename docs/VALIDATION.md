# Verification & Acceptance Evidence (P00-E)

## Reproducible tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Initial automated run (Linux, Python 3.13.5) completed **101 tests passed**. Tests are implemented with Python's `unittest` and do not require pytest or another dependency.

Test categories:

| Category | Checks |
|---|---|
| Factory model | Production completion, determinism, fault stops, recoveries, sensor quality |
| Inventory accounting | Per-tick conservation; unique part locations |
| Replay/store | Unique event IDs, deduplication, snapshot selection, persistence and run listing |
| Runtime services | Reset, virtual step, comparison independence, isolated commissioning |
| Planning | Dijkstra shortest path and invalid input handling |
| HTTP | Health, static files, state, CSV, replay, comparison, commands and validation |
| Basic security | Foreign browser origin, unexpected host headers, restricted commands, token mode |

A headless Chromium rendering smoke test was also run with local requests bridged into its restricted sandbox. The page displayed eleven equipment entries and completed interactions in all four workspaces with no JavaScript page errors. **This is not a substitute for a browser compatibility matrix, full automated UI suite or production security audit.**

## Reference commissioning fixtures

| Test | Expected result |
|---|---|
| Normal operation | Parts delivered and inventory conserved |
| CNC failure | New part completion prevented when faulted from time zero |
| Outfeed jam | No downstream delivery while jam is active |
| Robot failure/recovery | Transfer blocked during fault, resumes after clearing |
| Sensor stuck ON | Injected reading diverges from known empty buffer |
| Determinism | Two identical inputs produce identical events and states |
| No physical write transport | Design inspection confirms no physical PLC write adapter/API exists |

The last test is a **design assertion**, not a penetration test or certified guarantee.

## Unverified acceptance criteria

The following targets from Phase 0 have **not** been demonstrated:

- 50 events/s sustained and 500/s burst under a defined industrial reference workload.
- p95 telemetry-to-render latency of 1 second on reference deployment hardware.
- Median 30 FPS on all proposed client devices and resolutions.
- 24-hour unattended soak and restart/backup/restore certification.
- Cross-platform test matrix covering Windows 10/11, Ubuntu LTS and enterprise browsers.
- Commercial license audit of all external production dependencies and deployment images.
- IEC 61131-3 conformance, vendor PLC compatibility, real-world physics validation and OT security.

Acceptance sign-off for a production facility remains **open**, and should not be inferred from the green pilot unit tests.


## v0.2.0 evidence

See `TEST_RESULTS.txt` for 101 tests, wheel install, JavaScript syntax checks and a headless Chromium interaction check through a local request bridge. The browser UI preview has not been tested on all target machines.
