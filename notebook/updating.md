# Grow a subskill without changing earlier runs

**A subskill is a named target plus optional cues, not a model or a global default.** The agent may record observations, create a provisional card, and explicitly select it on a matching task without waiting for a researcher. The CLI reads local files; it does not invent cards itself. Approval is still required to adopt a rule as reviewed, advance an existing card’s `CURRENT`, or invoke generation as described in the run guide.

## Choose the smallest useful change

- Check `python notebook.py list --index` first. Read only a plausible match’s `SUBSKILL.md`. Compare target, dimensions, channels, inclusion and exclusion criteria. A similar-looking image is not a match.
- For a one-off, use `--target` and optionally `--note`. If the target already has a card, append a separate evidence note or write a **new version** to trial a cue. Do not make a near-duplicate card for each image or each new hint.
- When the target has no match and a reusable decision is worth keeping (e.g. a recurring task or a lab convention), create a named card as below. A new target may start with `"cues": []`. Never inherit a different target’s criteria by default.

## Create a discoverable draft

Example only: a researcher wants separate bright peaks in the bundled synthetic XY demo. Do not register this example unless it is actually wanted. From the repository root:

1. Choose an unused lowercase ID consisting of letters, digits and optional single hyphens between words, here `synthetic-peaks`. Create **a new directory** `subskills/synthetic-peaks/`; if the ID exists, inspect it rather than replacing it.
2. Add `SUBSKILL.md` with the target, when it applies, what is excluded and how to review uncertain regions. Here: synthetic single-channel XY peaks; excludes real microscopy, projections, rings and unresolvable merged signals. Keep citations and optional cue details out of the index.
3. Add a local evidence file, here `demo-evidence.md`. For this example, cite the bundled `examples/make_demo.py: make_demo`: its `shapes.png` is built from the maximum of smooth synthetic peaks; rings occur in the separate composite. That documents **how the example was made**, not that a visible dip is a validated object boundary. Record the latter as a working hypothesis; a flat merged peak is a counterexample. For real cards record source/date, directly observed fact, applicable channel/image conditions, hypothesis, exceptions and what remains unverified. Check local notes first; follow [research guidance](../references/research.md) only for a decision-changing gap. Keep evidence inside the card directory; do not copy private images or blind-test answers into cards.
4. Save the following as `0.1.0.json`. IDs and versions must match the directory and filename. A trial cue needs its own ID, status, text, scope, exclusion and a relative path to a real evidence file.

```json
{
  "id": "synthetic-peaks",
  "version": "0.1.0",
  "status": "provisional",
  "target": "Outline each distinct bright peak in the synthetic XY intensity image.",
  "cues": [{
    "id": "visible-dip",
    "status": "provisional",
    "text": "Use a visible dip between neighboring peaks as a candidate separation, not as proof.",
    "applies_when": "Separate peak centers and a visible dip occur in the synthetic XY signal.",
    "exclude_when": "Peaks are unresolved, the signal is rings, or the image is real microscopy.",
    "evidence": "demo-evidence.md"
  }]
}
```

5. **For a brand-new ID only**, create its `CURRENT` file last, containing one line: `0.1.0`. This makes the ID discoverable; it does not approve the card or select it for any run. `list --index` should now show `synthetic-peaks@0.1.0`. To check and try it after the README’s demo setup, use a fresh run directory:

```sh
python notebook.py list --index
python notebook.py xy runs/peak-trial --image local-data/shapes/shapes.png --channel-name "synthetic signal" --profile synthetic-peaks@0.1.0 --cue visible-dip
```

Pin the **version** for provisional trials. Omit `--cue visible-dip` to try just the target. Check the target, card status, selected cues and hashes in `notebook-task.json`, and inspect the actual full prompt. Nothing here calls an image model. Unrelated tasks still use their own matching profile or `--target`.

## Learn without silently promoting

- To attach an observation to a finished run: `python notebook.py observe runs/peak-trial --by model --observation "Touching signals were ambiguous" --reason "The dip did not persist across the contact"`. Use `--by human` only for a person’s actual statement. The command writes a local note, not a prompt rule. Record image/ROI, channels, target/dimensions, positive and negative cases, correction and remaining uncertainty; local paths suffice. Raw observations are excluded from Git.
- Save additional source-backed knowledge in separate, immutable notes. For an existing card, copy its JSON to an unused semantic version, update the version field, keep candidate changes provisional, and give changed evidence a new path. Trial it by exact `id@version` and opt in to each relevant cue. **Leave the existing `CURRENT`, old JSON, cited evidence and run files untouched.** Explicitly compare the draft to the previous version on independent cases when possible; one generated mask, score or confident prediction is not ground truth.
- Only after human adoption, record the decision (who, when, reason, scope, counterexamples and evidence) in a new version, mark only the adopted parts approved and update `CURRENT` if that version is to be the card’s usual version. Approval does not turn the card into a fallback for unrelated tasks.
- Each run pins the card/version/SHA and selected cue evidence SHAs. Exact prompts remain in `PROMPT_FULL.txt` or `adaptive/PROMPT_FULL.txt` (and `selected/` for crops). Start a new run to compare; never rewrite a frozen one.
