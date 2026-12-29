# v0.1.2 — optional visual review
- Adds review.py and TASK_REVIEW.txt. After generation, compare same-coordinate DNA, marker, classical and NB candidate masks, and surrounding whole-plane classical context.
- Gemini may prefer reproducible classical output when differences are minor, favor NB for substantial morphological errors, or suggest adjusting the entire classical method in a separate run. No per-cell winner requirement.
- Area and coverage are review cues, not accuracy. Advice remains separate from candidate labels, existing conservative merge, measurement and human approval.
- Full and hybrid outputs, failed generation, and advice source identity are checked. Raw output and frozen decode must match. No new model calls or automatic change to the baseline.
- Replayed the three existing relative-prompt crop outputs offline; generated all review panels, with foreground-area ratios NB/classical 1.92, 1.06 and 1.23. These are not accuracy measures. Actual Gemini review not run here.
