# Ergonomics workbench: scope and science boundary

The 3D editor's near/outer discs and Python module represent an **illustrative reach and work-height screening** for fictional humans. They deliberately do **not** calculate REBA/RULA or claim machinery/workplace standards conformance.

## Inputs

- Human avatar: standing or seated, adjustable nominal height 1.48–2.02 m in Godot; Python evaluator supports 1.25–2.20 m for sensitivity studies.
- Work-surface / target point height: 0.55–1.42 m in editor.
- Target reach: horizontal forward distance 0.10–1.10 m.
- Task mass: 0–25 kg in editor; task frequencies and duration in Python report.

## Explicit approximations (not population percentiles)

- Standing elbow height ≈ 0.62 × simulated body height.
- Seated elbow height ≈ 0.45 m + 0.17 × body height.
- Comfortable reach radius ≈ 0.23 × height, expanded radius ≈ 0.36 × height.
- Screen for height difference above 0.10 m / 0.20 m, reach outside near/max zones, handled loads above 5 / 10 kg, >12 motions/min, and >6 hours continuously standing.

These numerical thresholds are **our own conceptual defaults**, not specified thresholds in a cited ergonomic standard. They are useful for relative what-if visualization only and must be replaced by verified anthropometric/task measurements for real workplaces. Do not treat lack of warnings as evidence that a workstation is safe.

## Independent external reference reading

- OSHA Technical Manual, Section VII Chapter 1: ergonomic job analysis, task geometry, reduction of awkward posture and high-force tasks: https://www.osha.gov/otm/section-7-ergonomics/chapter-1
- OSHA Workstations — Work Height and Angle (OSHA 3213): https://www.osha.gov/sites/default/files/publications/OSHA3213.pdf
- Bosch Rexroth, Ergonomics in production: https://www.boschrexroth.com/en/us//c/ergonomics/
- EN ISO 14738 / anthropometric requirements of machinery workstations: consult the full licensed standard and qualified ergonomics personnel for final designs.

## What real ergonomic planning still needs

Task observations, anthropometric percentiles and accommodation, shoulder/back/wrist postures, continuous work cycles, frequency and recovery, grip and hand coupling, floor friction and footwear, PPE and environmental loads, safe material handling analysis, accessibility, and independent occupational-ergonomics sign-off.

**No biometric tracking or employee surveillance is included.** All avatars are fictional.
