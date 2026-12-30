# Running in Antigravity (Agy)

Open this repository in Antigravity (Agy) and start with:

> "Follow `SKILL.md` to outline `<target>` in `<dimensions>` with `<criteria>`."

All scripts perform local file I/O only—they do not alter your environment, send data externally, or invoke image-generation models automatically.

## Setup

```sh
python -m pip install -r requirements.txt
python examples/make_demo.py local-data/shapes
mkdir runs
```

## Before preparation

Inspect available input information and relevant prior experiment context using [input context and repeat runs](references/input-context.md). Carry forward matching decisions, not every assumption. Keep run-specific provenance local and pass only relevant, sanitized guidance via explicit arguments or `--note`. This does not authorize extra model calls.

## CLI Recipes

### 1. Single-Channel (Grayscale) XY Image

**Using the cell-outline card to draft the entire cell contour, including plausible unstained regions:**

```sh
python notebook.py xy runs/run01   --image local-data/shapes/shapes.png   --channel-name "primary signal"   --profile cell-outline@0.1.1
```

The default target already includes estimating incomplete or unstained portions of the outer contour. Add `--cue unstained-cytoplasm` only when its specific criteria apply.

**Without a card, specifying the target directly (e.g. nuclei only):**

```sh
python notebook.py xy runs/run02   --image local-data/shapes/shapes.png   --channel-name DNA   --target "Fluorescent nuclei only. Separate each nucleus and exclude dark background."
```

To add a secondary channel image, pass `--marker FILE --marker-description NAME`.

### 2. Pre-Composited RGB Image (8-bit / Multi-Channel)

For pre-composited RGB images, use `--rgb-map` instead of `--channel-name` to state the exact channel-to-color mapping (use `unknown` rather than `unused` if a channel's identity is not confirmed):

```sh
python notebook.py xy runs/runRGB   --image local-data/shapes/composite.png   --rgb-map "R=unused" "G=F-actin" "B=DNA (nuclei)"   --profile cell-outline
```

### 3. XYZCT Stacks (Z Projection / Independent Slices)

First export selected T/Z planes, channels, and fixed LUTs using `engine/xyzct.py` (see [XYZCT.md](engine/docs/XYZCT.md)):

```sh
python engine/xyzct.py <input_stack>   --primary-channel 1 --marker-channel 2   --channel-map "1:DNA (nuclei):#0000FF"   --channel-map "2:F-actin:#00FF00"   --out export_dir
```

Then choose the mode matching your task:

```sh
# Same-FOV aligned Z projection (processed as a single XY target)
python notebook.py projection runs/run03   --export export_dir --t 1 --same-fov   --target "Outline each marker-positive region individually on the projected XY plane."

# Independent 2D masks per T/Z plane (no cross-plane 3D ID tracking)
python notebook.py slices runs/run04   --export export_dir --page 1   --profile cell-outline
```

- Pass `--same-fov` **only** when you have confirmed the Z stack covers the same field of view and is already aligned.
- Pass `--note "..."` to add a one-off hint for a single run.
- `volume` (true 3D volume labeling) is not yet implemented and exits safely.

## Generation & Decoding Rules

- **Image generation**: Run Agy's built-in image generation only when explicitly requested by the user, without modifying the prepared prompt, and verify it against [docs/generation-receipt.md](docs/generation-receipt.md) (one overview pass; crops only when explicitly selected).
- **Decoder filtering**: No median filter is applied by default. Pass `--decode-filter median-preserve-black` during preparation only when small-speckle removal is explicitly needed (see [docs/decoder.md](docs/decoder.md)).
- **Non-invasive to Fiji**: Scripts never modify [Fiji-Macro-Bridge](https://github.com/kusumotok/Fiji-Macro-Bridge) or your Fiji installation. Java + `ij.jar` is used only when exporting ImageJ ROI ZIPs.
