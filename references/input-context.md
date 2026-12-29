# Establish context and reuse it when it fits

## Inspect what is available

Start from the user's instructions, the original image, and the metadata that can affect this task: actual axes and series, selected channels and their biological meanings, physical units and sampling, acquisition or processing conditions, and relevant protocol/exemplars. Read available metadata locally rather than asking for values already recorded. The existing XYZCT export manifest records source shape/axes, calibration and channel mappings; check `source.calibration` (value, unit, source), not the display PNG's size. Channel mappings may be operator-supplied, not automatically extracted stain identities. When needed, inspect the original file or Fiji/Bio-Formats read-only using available tools. Do not alter the original file or claim that unsupported metadata was extracted.

Separate facts recorded in a file/protocol (**recorded**), statements confirmed by the researcher (**confirmed**), working interpretations (**inferred**) and missing or unresolved values (**unknown**). Reliable native metadata is useful evidence; an external estimate, default TIFF resolution, or a previous sample's calibration is not a substitute. Check relevant contradictions, unit/axis errors, or other suspicious values. Do not assume missing information just because it was present in a different file.

## Decide whether to carry context forward

For another field, replicate or repeated task, compare the current instructions, apparent structures, recorded acquisition/protocol, channel identities, dimensions, intended target and applicable exemplars/criteria with prior confirmed context. If the evidence supports the same conditions and no material conflict is apparent, proceed using the applicable decisions without asking the same questions again. Record why they match; label inherited values that are not directly recorded for this input as inferred. Do not infer exact physical scale, Z alignment, stain identities or biological equivalence from appearance alone.

When an inconsistency or ambiguity could materially change the outline, which structures are counted, plane selection, or measurement, ask the smallest question that resolves it before the affected step. Where available, use a short choice picker (for example: use the recorded value, ignore it for an XY-only draft, or provide a correction). Don't re-ask about immaterial missing fields. If the task can safely proceed without the value, leave it unknown; do not invent it. Consistent repeats do not expand the user's existing permissions for image generation, external transfer or spending.

## Preserve only the relevant context

Choose the matching profile and cues, or specify the target directly. Put confirmed channel mappings and dimensions in the dedicated CLI arguments; use a short `--note` only for applicable run-specific interpretation. Never dump raw metadata, private identifiers, hidden evaluator information, or unrelated experiment history into a model prompt. In a blind test, respect the input/evaluator separation.

Before generating, save a local operator note such as `runs/<run>/input-context.md` after preparation: the relevant values/decisions, their status, original source or previous run reference, scope, reason for carrying them forward (or ignoring/correcting them), and remaining uncertainty. This is a local contextual record, not a generated mask, instrument verification or an engine-validated receipt. Keep it separate from `--note`; include only necessary, sanitized guidance in the actual prompt. Review the frozen `notebook-task.json` and full prompt. Do not edit a prepared task or prompt after generation; make a new run if the context changes.

Example: another field in the confirmed same acquisition uses the same documented channel mapping, target and outline criteria. Repeat the matching profile/cue selection with `--note "Use the same enclosure criteria as the confirmed previous field; physical scale is not needed for this XY draft."` Keep the actual evidence for matching in the local operator note. If the new acquisition has a different stain or incompatible sampling, do not carry those assumptions forward.

Accumulate generalizable, source-backed cues in the notebook as described in [updating](../notebook/updating.md). Keep specimen- or acquisition-specific settings, private provenance and particular physical calibration in local run context rather than turning them into general biological rules.
