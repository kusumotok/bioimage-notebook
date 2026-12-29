#!/usr/bin/env python3
"""Export selected, axis-labelled fluorescence planes and Agy contact sheets.

Coordinates are unchanged in the exported per-plane PNGs. Montage is an
inspection-only image, never a quantitative input or a reconstruction of Z/T.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

AXES = "TZCYX"
VERSION = 2


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def validate_axes(axes: str, ndim: int) -> str:
    axes = axes.strip().upper()
    if len(axes) != ndim or len(set(axes)) != ndim or set(axes) - set(AXES):
        raise ValueError(f"Axis order {axes!r} must contain exactly {ndim} distinct letters from XYZCT")
    if not {"X", "Y"} <= set(axes):
        raise ValueError("Both X and Y axes must be supplied")
    return axes


def canonical_view(array: np.ndarray, axes: str) -> np.ndarray:
    axes = validate_axes(axes, array.ndim)
    if any(n <= 0 for n in array.shape):
        raise ValueError("Empty dimensions are unsupported")
    if array.dtype.kind not in "buif":
        raise ValueError("Expected real scalar intensity data, not complex/object data")
    existing = [a for a in AXES if a in axes]
    view = np.transpose(array, [axes.index(a) for a in existing])
    for i, a in enumerate(AXES):
        if a not in existing:
            view = np.expand_dims(view, i)
    return view


def _known_axes(axes: str, ndim: int) -> bool:
    try:
        validate_axes(axes, ndim)
        return True
    except ValueError:
        return False


def _positive(value):
    try:
        val = float(value)
        return val if math.isfinite(val) and val > 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def ome_calibration(xml: str | None, series: int, axes: str, shape: tuple) -> dict:
    """Accept explicit OME physical size values only if image dimensions agree.

    This verifies the correspondence to the source array, not instrument
    calibration accuracy. Do not invent any omitted units.
    """
    if not xml:
        return {}
    try:
        root = ET.fromstring(xml)
        images = root.findall("{*}Image")
        if series >= len(images):
            return {}
        pixels = images[series].find("{*}Pixels")
        if pixels is None:
            return {}
        sizes = dict(zip(axes, shape))
        if any(int(pixels.attrib[f"Size{axis}"]) != sizes.get(axis, 1)
               for axis in "XYZCT"):
            return {}
        result = {}
        for axis in "XYZ":
            key = f"PhysicalSize{axis}"
            val, unit = _positive(pixels.attrib.get(key)), pixels.attrib.get(key + "Unit")
            if val is not None and unit:
                result[axis] = {"value": val, "unit": unit, "source": "OME XML"}
        val, unit = _positive(pixels.attrib.get("TimeIncrement")), pixels.attrib.get("TimeIncrementUnit")
        if val is not None and unit:
            result["T"] = {"value": val, "unit": unit, "source": "OME XML"}
        return result
    except (ET.ParseError, KeyError, ValueError):
        return {}


def load_source(path: Path, axes: str | None, series: int | None):
    """Return (array, source axes, metadata). No implicit TIFF axis guessing."""
    suf = path.suffix.lower()
    if suf == ".npy":
        if series is not None:
            raise ValueError("--series is only for TIFF")
        if axes is None:
            raise ValueError("--axes is required for NPY, in ndarray dimension order")
        array = np.load(path, mmap_mode="r", allow_pickle=False)
        return array, validate_axes(axes, array.ndim), {"kind": "npy", "calibration": {}}
    if suf not in {".tif", ".tiff"}:
        raise ValueError("Use an explicit-axis .npy or TIFF (.tif/.tiff) input")
    try:
        import tifffile
    except ImportError:
        # Base install still supports an ordinary 2-D grayscale TIFF. Never
        # guess multidimensional order or stitch multiple pages in Pillow.
        if series not in (None, 0):
            raise ValueError("Install tifffile to select a TIFF series")
        with Image.open(path) as im:
            description = str(im.tag_v2.get(270, ""))
            if im.n_frames != 1 or "ImageJ=" in description or "<?xml" in description or "<OME" in description:
                raise ValueError("Install tifffile for ImageJ/OME/multipage TIFF hyperstacks")
            if im.mode not in ("L","I","F","I;16","I;16L","I;16B","I;16N"):
                raise ValueError("Ambiguous/non-grayscale TIFF; re-export explicit scalar grayscale (palette indices are not intensity)")
            array = np.array(im)
        if array.ndim != 2:
            raise ValueError("A grayscale 2-D TIFF is required without tifffile; install tifffile for XYZCT")
        source_axes = validate_axes(axes or "YX", array.ndim)
        if source_axes != "YX":
            raise ValueError("Ordinary TIFF is stored in YX order")
        return array, source_axes, {"kind": "tiff-pillow-2d", "series": 0, "calibration": {}}

    with tifffile.TiffFile(path) as tf:
        if series is None:
            if len(tf.series) != 1:
                raise ValueError(f"TIFF has {len(tf.series)} series; select one with --series (0-based)")
            series = 0
        if not 0 <= series < len(tf.series):
            raise ValueError(f"Invalid TIFF series {series}")
        s = tf.series[series]
        for page in s.pages:
            if page is None:continue
            photometric=getattr(page,"photometric",None)
            if photometric is None:photometric=getattr(getattr(page,"keyframe",None),"photometric",None)
            if photometric is not None and int(photometric)==3:
                raise ValueError("Palette TIFF is ambiguous; re-export explicit scalar grayscale/NPY")
        detected = str(s.axes).upper()
        # A known metadata axis order (e.g. TZCYX) must not be silently changed.
        if _known_axes(detected, len(s.shape)):
            if axes and validate_axes(axes, len(s.shape)) != detected:
                raise ValueError(f"--axes disagrees with TIFF metadata {detected!r}")
            source_axes = detected
        else:
            if not axes:
                raise ValueError(f"Ambiguous TIFF axes {detected!r}; provide --axes in ndarray order")
            source_axes = validate_axes(axes, len(s.shape))
        array = s.asarray()
        calibration = ome_calibration(tf.ome_metadata, series, source_axes, array.shape)
        if not calibration and tf.is_imagej:
            # ImageJ hyperstacks often have a trusted acquisition unit together
            # with pixels-per-unit TIFF resolution tags. Do not use ordinary DPI
            # tags or default unitless metadata as microscopy calibration.
            md = tf.imagej_metadata or {}
            unit = str(md.get("unit", ""))
            length_units = {"um", "µm", "μm", "micron", "microns", "nm", "mm", "cm", "m"}
            if unit.lower() in length_units:
                page = s.pages[0]
                ru = page.tags.get("ResolutionUnit")
                # TIFF NONE: ImageJ explicitly defines units in image metadata.
                if ru is None or int(ru.value) == 1:
                    for axis, tag in [("X", "XResolution"), ("Y", "YResolution")]:
                        res = page.tags.get(tag)
                        if res is not None:
                            try:
                                num, den = res.value
                                value = _positive(float(den) / float(num))
                                if value is not None:
                                    calibration[axis] = {"value": value, "unit": unit,
                                                         "source": "ImageJ metadata + TIFF resolution"}
                            except (TypeError, ValueError, ZeroDivisionError):
                                pass
                spacing = _positive(md.get("spacing"))
                if spacing is not None:
                    calibration["Z"] = {"value": spacing, "unit": unit, "source": "ImageJ metadata"}
            interval, tunit = _positive(md.get("finterval")), md.get("tunit")
            if interval is not None and tunit:
                calibration["T"] = {"value": interval, "unit": str(tunit), "source": "ImageJ metadata"}
    return array, source_axes, {"kind": "tiff", "series": series,
                                "detected_axes": detected, "calibration": calibration}


def parse_selection(spec: str | None, length: int, axis: str) -> list[int]:
    if spec is None or spec.strip().lower() == "all":
        return list(range(1, length + 1))
    selected = set()
    for term in spec.split(","):
        term = term.strip()
        try:
            if "-" in term:
                start, end = map(int, term.split("-"))
                if not 1 <= start <= end <= length:
                    raise ValueError
                selected.update(range(start, end + 1))
            else:
                val = int(term)
                if not 1 <= val <= length:
                    raise ValueError
                selected.add(val)
        except ValueError:
            raise ValueError(f"Invalid {axis} selection {term!r}; indices are in 1..{length}")
    if not selected:
        raise ValueError(f"Empty {axis} selection")
    return sorted(selected)


def normalization(view: np.ndarray, channel: int, ts: list[int], zs: list[int]) -> dict:
    if view.dtype == np.uint8:
        return {"method": "identity_uint8", "lower": 0.0, "upper": 255.0}
    if view.dtype.kind == "b":
        return {"method": "linear_bool", "lower": 0.0, "upper": 1.0}
    # Exact extrema over selected planes; bounded deterministic sample for
    # percentiles. Sampling is per plane to avoid loading a full copied stack.
    sample_parts = []
    total_min, total_max = math.inf, -math.inf
    per_plane = max(1, 1_000_000 // (len(ts) * len(zs)))
    for t in ts:
        for z in zs:
            plane = view[t-1, z-1, channel-1]
            if not np.isfinite(plane).all():
                raise ValueError(f"Non-finite values in C{channel}, Z{z}, T{t}")
            total_min, total_max = min(total_min, float(np.min(plane))), max(total_max, float(np.max(plane)))
            n = plane.size
            # Evenly spaced flat indices, deterministic, not random.
            idx = np.linspace(0, n-1, min(n, per_plane), dtype=np.int64)
            sample_parts.append(plane.flat[idx].astype(np.float64))
    sample = np.concatenate(sample_parts)
    lo, hi = map(float, np.percentile(sample, [1, 99.7]))
    method = "linear_sampled_percentile_1_99.7"
    if hi <= lo:
        lo, hi = total_min, total_max
        method = "linear_minmax_fallback"
    if hi <= lo:
        method = "constant_to_zero"
    return {"method": method, "lower": lo, "upper": hi, "sample_count": int(sample.size),
            "observed_min": total_min, "observed_max": total_max,
            "scope": "same channel across selected Z/T planes"}


def to_uint8(plane: np.ndarray, rule: dict) -> np.ndarray:
    if rule["method"] == "identity_uint8":
        return np.asarray(plane)
    lo, hi = rule["lower"], rule["upper"]
    if not hi > lo:
        return np.zeros(plane.shape, np.uint8)
    return np.rint(np.clip((plane.astype(np.float64) - lo) / (hi-lo), 0, 1)*255).astype(np.uint8)


def _font():
    try:
        return ImageFont.truetype("DejaVuSans.ttf", 15)
    except OSError:
        return ImageFont.load_default()


def contact_sheets(root: Path, planes: list[dict], tile: int, cols: int,
                   page_planes: int, channels: list[tuple[str, int]]) -> list[dict]:
    sheets = []
    font = _font()
    nchan = len(channels)
    # Two channel images are side by side for each plane; no pseudocolor or
    # projection; each thumbnail maintains aspect ratio.
    gap, top, header = 10, 22, 28
    cell_w = nchan * tile + (nchan+1)*gap
    cell_h = tile + 58
    if cell_w > 16_384:
        raise ValueError("Selected channels are too wide for montage; reduce --tile or channel count")
    # Keep a montage comfortable to upload and open, regardless of channel count.
    cols = min(cols, max(1, (16_384-gap)//cell_w))
    for start in range(0, len(planes), page_planes):
        group = planes[start:start+page_planes]
        number = len(sheets)+1
        used_cols = min(cols, len(group))
        rows = math.ceil(len(group)/used_cols)
        width, height = max(420,used_cols*cell_w+gap), top+rows*cell_h+gap
        if width*height > 80_000_000:
            raise ValueError("Montage exceeds 80 million pixels; reduce --tile, --columns or --page-planes")
        canvas = Image.new("RGB", (width,height), (20, 24, 31))
        draw = ImageDraw.Draw(canvas)
        draw.text((gap, 4), f"Montage {number} | Fiji C/Z/T: 1-based | inspection only",
                  fill="#d7e0eb", font=font)
        locations = []
        for i, plane in enumerate(group):
            x0 = gap + (i%used_cols)*cell_w
            y0 = top + (i//used_cols)*cell_h
            draw.text((x0+gap, y0+4), f"{plane['plane_id']}  Z{plane['z']} T{plane['t']}",
                      fill="white", font=font)
            channel_locations = {}
            for j, (role, c) in enumerate(channels):
                x = x0+gap+j*(tile+gap)
                y = y0+header
                with Image.open(root / plane["files"][role]["path"]) as source:
                    im = source.convert("L")
                    # Never upsample tiny sources; center within a fixed tile.
                    im.thumbnail((tile, tile), resample=Image.Resampling.BILINEAR)
                px, py = x+(tile-im.width)//2, y+(tile-im.height)//2
                canvas.paste(im.convert("RGB"), (px,py))
                draw.rectangle([x-1,y-1,x+tile,y+tile], outline="#49627a")
                draw.text((x, y+tile+5), f"{role}  C{c}" if role in {"DNA", "marker"} else f"C{c}", fill="#a4dcef", font=font)
                channel_locations[role] = {"box_xyxy_exclusive": [px, py, px+im.width, py+im.height],
                                           "source_xy": [plane["width"], plane["height"]]}
            locations.append({"plane_id": plane["plane_id"], "channel_thumbnails": channel_locations})
        filename = f"montage_{number:03d}.png"
        canvas.save(root/filename)
        sheets.append({"path": filename, "width": canvas.width, "height": canvas.height,
                       "inspection_only": True, "locations": locations})
    return sheets


def channel_mapping(channels, specs, mode):
    """Explicit channel identities and display-only additive RGB LUTs."""
    roles = {c: role for role,c in channels}
    mapping = {
        c: {"c": c, "role": role,
            "name": "primary signal (meaning unspecified)" if role == "DNA" else "marker (meaning unspecified)" if role == "marker" else f"C{c} (meaning unspecified)",
            "rgb": [0,0,255] if role == "DNA" else [0,255,0] if role == "marker" else None}
        for role,c in channels
    }
    seen=set()
    for spec in specs or []:
        try:
            index,name,hexcolor=spec.split(":",2)
            c=int(index)
            if c not in roles or c in seen or not name.strip() or len(name)>100 or any(ord(ch)<32 for ch in name):
                raise ValueError
            if len(hexcolor)!=7 or hexcolor[0]!="#":
                raise ValueError
            rgb=[int(hexcolor[i:i+2],16) for i in (1,3,5)]
            if not any(rgb): raise ValueError
        except ValueError:
            raise ValueError("Use --channel-map '3:Actin:#FF0000' for a selected C index, unique nonempty biological name and nonblack RGB")
        mapping[c].update(name=name.strip(),rgb=rgb)
        seen.add(c)
    if mode == "composite":
        missing=[c for c,v in mapping.items() if v["rgb"] is None]
        if missing:
            raise ValueError(f"Extra channels {missing} need --channel-map C:name:#RRGGBB, or --montage-mode separate")
        colors=[tuple(v["rgb"]) for v in mapping.values()]
        if len(colors)!=len(set(colors)):
            raise ValueError("Composite colors must differ; overlapping colors may still obscure individual signals")
    return [mapping[c] for role,c in channels]


def compose(planes, mapping):
    """Each input is fixed-LUT uint8; RGB addition is display only."""
    values=[np.asarray(planes[e["role"]]) for e in mapping]
    if not values or any(v.ndim!=2 or v.dtype!=np.uint8 or v.shape!=values[0].shape for v in values):
        raise ValueError("Composite requires same-XY uint8 scalar planes")
    rgb=np.zeros((*values[0].shape,3),np.uint32)
    for plane,e in zip(values,mapping):
        rgb+=(plane.astype(np.uint32)[...,None]*np.array(e["rgb"],np.uint32)+127)//255
    return np.minimum(rgb,255).astype(np.uint8)


def composite_sheets(root, planes, tile, cols, page_planes, mapping):
    sheets=[];gap=12;title=44;cell_w=tile+gap;cell_h=tile+34+gap
    font=_font()
    for start in range(0,len(planes),page_planes):
        group=planes[start:start+page_planes];n=len(sheets)+1
        used=min(cols,len(group));rows=math.ceil(len(group)/used)
        width=max(420,used*cell_w+gap);height=title+rows*cell_h+gap
        if width*height>80_000_000:raise ValueError("Composite montage too large")
        canvas=Image.new("RGB",(width,height),(20,24,31));d=ImageDraw.Draw(canvas)
        d.text((gap,4),f"Z/T composite montage {n} | 1-based | display only",font=font,fill="white")
        d.text((gap,23),"  ".join(f"C{v['c']}:{v['name']}" for v in mapping),font=font,fill="white")
        loc=[]
        for i,p in enumerate(group):
            x=gap+(i%used)*cell_w;y=title+(i//used)*cell_h
            d.text((x,y),f"Z{p['z']} T{p['t']} {p['plane_id']}",font=font,fill="white")
            with Image.open(root/p["composite"]["path"]) as f:
                im=f.convert("RGB");im.thumbnail((tile,tile),Image.Resampling.LANCZOS)
            left=x+(tile-im.width)//2;top=y+25+(tile-im.height)//2
            canvas.paste(im,(left,top))
            loc.append({"plane_id":p["plane_id"],"z":p["z"],"t":p["t"],
                        "composite_thumbnail":{"box_xyxy_exclusive":[left,top,left+im.width,top+im.height],
                                               "source_xy":[p["width"],p["height"]]}})
        filename=f"montage_{n:03d}.png";canvas.save(root/filename)
        sheets.append({"path":filename,"width":width,"height":height,
                       "mode":"composite","inspection_only":True,"locations":loc,
                       "sha256":sha256(root/filename)})
    return sheets


def export_planes(source: Path, out: Path, *, axes: str | None, series: int | None,
                  dna_channel: int, marker_channel: int | None, extra_channels: list[int] | None = None,
                  all_channels: bool = False, z_selection: str | None = None,
                  t_selection: str | None = None, tile: int = 224, columns: int = 3,
                  page_planes: int = 9, max_planes: int = 200,
                  montage_mode: str = "composite", channel_specs: list[str] | None = None) -> dict:
    source = Path(source)
    out = Path(out)
    if not source.is_file():
        raise ValueError(f"Input is not a file: {source}")
    if out.exists() or out.is_symlink():
        raise ValueError(f"Output already exists: {out}")
    if not out.parent.is_dir():
        raise ValueError(f"Output parent must exist: {out.parent}")
    if not (64 <= tile <= 1024 and 1 <= columns <= 8 and 1 <= page_planes <= 40):
        raise ValueError("Montage requires tile 64..1024, columns 1..8, page-planes 1..40")
    if max_planes <= 0:
        raise ValueError("--max-planes must be positive")
    array, source_axes, metadata = load_source(source, axes, series)
    view = canonical_view(array, source_axes)
    nt, nz, nc, ny, nx = view.shape
    if nx*ny > 100_000_000:
        raise ValueError("An individual plane exceeds 100 million pixels; export a smaller source region first")
    if not 1 <= dna_channel <= nc:
        raise ValueError(f"DNA channel is out of range 1..{nc}")
    if marker_channel is not None and (not 1 <= marker_channel <= nc or marker_channel == dna_channel):
        raise ValueError("Marker channel must be a different valid channel (1-based)")
    ts, zs = parse_selection(t_selection, nt, "T"), parse_selection(z_selection, nz, "Z")
    if len(ts)*len(zs) > max_planes:
        raise ValueError("Too many selected planes; restrict --z/--t or explicitly raise --max-planes")
    selected_channels = [("DNA", dna_channel)]
    if marker_channel is not None:
        selected_channels.append(("marker", marker_channel))
    if all_channels and extra_channels:
        raise ValueError("Choose --all-channels or --extra-channel, not both")
    used = {c for _,c in selected_channels}
    extras = list(range(1,nc+1)) if all_channels else list(extra_channels or [])
    for c in sorted(set(extras)):
        if not 1 <= c <= nc:
            raise ValueError(f"Extra channel {c} is out of range 1..{nc}")
        if c not in used:
            selected_channels.append((f"C{c}",c))
    if len(selected_channels)>16:
        raise ValueError("At most 16 channels per montage; select a subset")
    if montage_mode not in ("composite","separate"):raise ValueError("Invalid montage mode")
    mapping=channel_mapping(selected_channels,channel_specs,montage_mode)
    rules = {role: normalization(view,c,ts,zs) for role,c in selected_channels}
    manifest = {
        "format": "agy-fiji-xyzct-planes", "version": VERSION,
        "source": {"filename": source.name, "sha256": sha256(source),
                   "shape": list(array.shape), "axes": source_axes, "dtype": str(array.dtype), **metadata},
        "canonical_axes": AXES, "canonical_shape": list(view.shape),
        "indices": "Fiji positions T/Z/C are 1-based; XY top-left 0-based",
        "calibration_note": "Recorded from explicit source metadata only; instrument calibration not independently checked. Missing values remain unknown.",
        "selected": {"Z": zs, "T": ts, "channels": {role: c for role,c in selected_channels}},
        "normalization": rules,
        "montage_mode": montage_mode, "channel_mapping": mapping,
        "composite_rule": "fixed shared per-channel 8-bit LUT, additive RGB clipped at 255; mixtures are display colors not a physical signal",
        "spatial_transform": {"type": "identity", "x_origin": 0, "y_origin": 0,
                              "width": nx, "height": ny, "rotation": 0, "resampling": False},
        "planes": [],
        "montages": [],
        "warning": "PNG planes are display intensities only, not quantitative originals. No 3D/T tracking or volume measurement. Montage is only for selecting planes."
    }
    stage = Path(tempfile.mkdtemp(prefix=f".{out.name}-", dir=out.parent))
    try:
        for t in ts:
            for z in zs:
                plane_id = f"t{t:04d}_z{z:04d}"
                folder = stage/"planes"/plane_id
                folder.mkdir(parents=True)
                plane_record = {"plane_id": plane_id, "t": t, "z": z, "width": nx, "height": ny,
                                "files": {}}
                for role,c in selected_channels:
                    png = folder/f"{role}.png"
                    intensity = to_uint8(view[t-1,z-1,c-1], rules[role])
                    Image.fromarray(intensity).save(png)
                    plane_record["files"][role] = {"path": png.relative_to(stage).as_posix(),
                                                    "c": c, "sha256": sha256(png)}
                if montage_mode=="composite":
                    values={}
                    for role,_ in selected_channels:
                        with Image.open(stage/plane_record["files"][role]["path"]) as im:values[role]=np.array(im)
                    rgb=compose(values,mapping);png=folder/"composite.png"
                    Image.fromarray(rgb).save(png)
                    plane_record["composite"]={"path":png.relative_to(stage).as_posix(),"sha256":sha256(png)}
                manifest["planes"].append(plane_record)
        manifest["montages"] = (composite_sheets(stage,manifest["planes"],tile,columns,page_planes,mapping)
                                if montage_mode=="composite" else contact_sheets(stage,manifest["planes"],tile,columns,page_planes,selected_channels))
        for page in manifest["montages"]:
            page["sha256"]=sha256(stage/page["path"]);page["mode"]=montage_mode
        (stage/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        # Refuse overwrite even if the destination appeared during export.
        if out.exists() or out.is_symlink():
            raise FileExistsError(out)
        os.rename(stage,out)
    except BaseException:
        shutil.rmtree(stage,ignore_errors=True)
        raise
    return manifest


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path,help="axis-labelled TIFF or NPY")
    p.add_argument("--axes",help="ndarray order, e.g. TZCYX (required for NPY; TIFF normally derives from metadata)")
    p.add_argument("--series",type=int,help="TIFF series, zero-based; required if multiple series")
    p.add_argument("--primary-channel","--dna-channel",dest="dna_channel",type=int,required=True,help="Primary Fiji C position (1-based); stain unknown unless --channel-map specifies it. --dna-channel is a legacy alias.")
    p.add_argument("--marker-channel",type=int,help="optional second scalar channel, 1-based")
    p.add_argument("--extra-channel",type=int,action="append",help="include an additional scalar channel in montage (repeatable)")
    p.add_argument("--all-channels",action="store_true",help="include remaining scalar channels in montage")
    p.add_argument("--montage-mode",choices=["composite","separate"],default="composite",help="Z/T tiles contain a channel composite by default; separate is legacy grayscale channel thumbnails")
    p.add_argument("--channel-map",action="append",help="C:name:#RRGGBB, e.g. '2:pH3:#00FF00'; primary blue, marker green, extras require explicit map; identity must be supplied")
    p.add_argument("--z",help="Z positions, e.g. 1,3-5; defaults all")
    p.add_argument("--t",help="T positions, e.g. 1-3; defaults all")
    p.add_argument("--out",type=Path,required=True,help="new output directory")
    p.add_argument("--tile",type=int,default=224)
    p.add_argument("--columns",type=int,default=3)
    p.add_argument("--page-planes",type=int,default=9)
    p.add_argument("--max-planes",type=int,default=200)
    args = p.parse_args(argv)
    try:
        manifest = export_planes(args.source,args.out,axes=args.axes,series=args.series,
                                 dna_channel=args.dna_channel,marker_channel=args.marker_channel,
                                 extra_channels=args.extra_channel,all_channels=args.all_channels,
                                 z_selection=args.z,t_selection=args.t,tile=args.tile,
                                 columns=args.columns,page_planes=args.page_planes,max_planes=args.max_planes,
                                 montage_mode=args.montage_mode,channel_specs=args.channel_map)
    except (ValueError, OSError, ImportError) as exc:
        p.exit(2,f"xyzct: {exc}\n")
    print(f"Exported {len(manifest['planes'])} plane(s), {len(manifest['montages'])} montage page(s) to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
