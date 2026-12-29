# Bioimage Notebook

*[日本語版 README](README_JA.md)*

**Tune bioimage segmentation with plain-language lab notes instead of model fine-tuning.**

A toolkit for turning a researcher's microscopy judgment ("what to outline, why, and where to stop") into versioned knowledge cards, generating draft contours with Antigravity (Agy; e.g. Nano Banana 3), and curating them in Fiji.

Instead of relying on one-off prompts, Bioimage Notebook separates biological context, lab-specific criteria, and counterexamples into small cards, then handles preprocessing, prompt assembly, generation receipt verification, coordinate-safe decoding, and optional ImageJ ROI ZIP export.

## How It Works

1. **Grow knowledge cards**: Record target definitions, optional cues, and failure cases under `subskills/` (starts with [cell-outline](subskills/cell-outline/SUBSKILL.md)).
2. **Draft and decode**: `notebook.py` prepares inputs, a focused prompt, and per-run helper scripts; the generated scripts inside each run directory then decode Agy's mask back into the original pixel coordinates with safety checks.
3. **Review and finalize**: Export to an ImageJ ROI ZIP when needed, and verify or edit contours manually in Fiji before downstream measurement.

## Requirements (Fiji Is Optional)

| Workflow Step | Required Environment |
| :--- | :--- |
| Preprocessing, prompt assembly, decoding | Python 3.10+ |
| Draft mask generation in Agy | Python 3.10+, Agy (explicit run permission required) |
| ImageJ ROI ZIP export | Java + `ij.jar` (no GUI required) |
| Raw image import, classical baselines, manual editing, measurement | Fiji / Bio-Formats (optional; [Fiji-Macro-Bridge](https://github.com/kusumotok/Fiji-Macro-Bridge) if driving Fiji from an agent, live GUI automation not yet verified) |

## Quickstart (5 Minutes, No Image Generation)

Try the full prompt-building pipeline locally on synthetic shapes without calling external models:

```sh
python -m pip install -r requirements.txt
python examples/make_demo.py local-data/shapes
mkdir runs
python notebook.py list --index
python notebook.py xy runs/first \
  --image local-data/shapes/shapes.png \
  --channel-name "synthetic signal" \
  --target "Outline each bright shape individually. Exclude dark background."
```

Open `runs/first/adaptive/PROMPT_FULL.txt` to inspect the exact prompt assembled for the model.

## Using with Agy

1. Open this repository in Agy and instruct it to follow [SKILL.md](SKILL.md), specifying what you want to outline and in which dimensions.
2. Select a matching card by ID and version, or use `--target` for a one-off. If a new target needs reusable criteria, Agy can [draft and register a new subskill](notebook/updating.md) during the task. The bundled whole-cell example is not a fallback.
3. When invoking image generation, specify the target image and run count explicitly before approving execution.

See [RUN_IN_AGY.md](RUN_IN_AGY.md) for concrete CLI recipes covering single-channel XY, pre-composited RGB, and XYZCT projections/slices.

## Documentation

*(Specs under `docs/`, knowledge cards under `subskills/`, and experiment reports are currently written in Japanese.)*

- **Usage & Specs**: [Agy Guide](RUN_IN_AGY.md) / [Agent Skill Definition](SKILL.md) / [Generation Receipt](docs/generation-receipt.md) / [Decoder Specification](docs/decoder.md)
- **Knowledge Cards**: [Cell Outline Card](subskills/cell-outline/SUBSKILL.md) / [Updating & Versioning Cards](notebook/updating.md)
- **Demos & Reports**: [Demo Reproduction](docs/demos.md) / [Experiment Reports](reports/README.md) / [Local Validation Scope](VALIDATION.md) / [Changelog](CHANGELOG.md)

## Tests

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s engine/tests -v
```

To include the ImageJ ROI round-trip test, point `IMAGEJ_JAR` to your local `ij.jar`. The test suite runs offline without invoking image-generation models or Fiji GUI.

## Current Scope and Limitations

- **Research prototype for editable drafts**: Not a dedicated cell-detection model or a validated automated measurement tool. Always review and correct contours manually before quantitative analysis.
- **Supported dimensions**: Single XY, same-FOV Z projections (`projection`), and independent 2D masks per Z/T plane (`slices`). Matching colors across Z planes do not imply 3D object tracking; true 3D volume labeling is not yet implemented.
- **Draft freely; promote deliberately**: The agent may record evidence, create a provisional subskill, and try it by explicit selection on a matching task. Recording a note never injects it into a prompt. Changing an existing card’s `CURRENT` or approving a cue needs human review; frozen runs are never rewritten.

## License

- Released under the [MIT License](LICENSE).
- See [NOTICE.md](NOTICE.md) for Fiji ROI helper build notes and upstream benchmark citations (no raw microscopy images, ground-truth masks, or third-party figures are bundled in this repository).
