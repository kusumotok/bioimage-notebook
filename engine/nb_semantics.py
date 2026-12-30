"""Optional v017 notebook semantics. Legacy callers do not select a notebook task."""
from pathlib import Path
import json, hashlib, math

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def norm(s,limit=3000):
    if not isinstance(s,str) or not s.strip() or len(s)>limit: raise ValueError('Missing or excessive target text')
    return s.strip()
def stamp(body):
    return dict(body=body,sha256=digest(body))
def checked(task,mode):
    if not isinstance(task,dict) or digest(task['body'])!=task['sha256']:raise ValueError('Notebook task fingerprint mismatch')
    b=task['body']
    if b.get('schema')!=1 or b.get('mode')!=mode:raise ValueError('Notebook task/dimensional route mismatch')
    norm(b['target']);norm(b['channel_1'])
    return b
def body(m):
    return checked(m['notebook_task'],{'nb-adaptive-native-v1':'xy','nb-adaptive-projection-v1':'projection','nb-zt-composite-v1':'slices'}[m['format']])
def enable(root,m,task):
    if task is None:return
    m['notebook_task']=task
    body(m)
    (root/'notebook-task.json').write_text(json.dumps(task,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def verify(root,m):
    # Old runs do not have a notebook snapshot. A partial removal must not result in silent fallback.
    p=root/'notebook-task.json'
    if 'notebook_task' in m or p.exists():
        body(m)
        if json.loads(p.read_text(encoding='utf-8'))!=m['notebook_task']:raise ValueError('Notebook snapshot differs from original run')
def composite_text(mapping=None,rgb=None):
    if rgb is None:
        # A nonprimary LUT (or several channels contributing to one component)
        # must never be described as if it uniquely identified a primary stain.
        terms=[];used=[False]*3
        for v in mapping:
            lut=v['rgb'];hits=[i for i,n in enumerate(lut) if n]
            used=[a or bool(b) for a,b in zip(used,lut)]
            name='RGB'[hits[0]] if len(hits)==1 and lut[hits[0]]==255 else '#%02X%02X%02X'%tuple(lut)
            terms.append(f"{name}={v['name']} (C{v['c']}, RGB {lut})")
        terms += [color+'=unused' for color,active in zip('RGB',used) if not active]
    else:
        terms=[k+'='+rgb[k] for k in 'RGB']
    # State only mixtures possible for this acquisition; the full color guide stays on disk.
    count=len(mapping) if mapping is not None else sum(rgb[k].casefold() not in ('unused','未使用','なし') for k in 'RGB')
    desc='Input display mapping (not output label colors): '+'; '.join(terms)+'.'
    if count<2:return desc
    if mapping is None:
        colors=[k for k in 'RGB' if rgb[k].casefold() not in ('unused','未使用','なし')]
    else:
        colors=['RGB'[i] for v in mapping for i in range(3) if v['rgb'][i]==255 and sum(bool(x) for x in v['rgb'])==1]
    mix={frozenset('GB'):'G+B mixes toward cyan',frozenset('RG'):'R+G mixes toward yellow',frozenset('RB'):'R+B mixes toward magenta'}.get(frozenset(colors)) if count==len(colors)==2 else None
    return desc+' '+(mix+'; ' if mix else '')+'Additive display overlap is not a new stain or proof of colocalization or depth order.'
def overview_side(m):
    return m.get("overview_side",m.get("overview_size",m["canvas"]["size"]))
def scaled(m,value):
    return f"{value*overview_side(m)/m['canvas']['size']:.6g}"
def scaled_box(m,box):
    return "["+", ".join(scaled(m,v) for v in box)+"]"
def xy_overview_text(m):
    h,w=m["shape_yx"];c=m["canvas"];o=overview_side(m)
    return (f"Image 1 actual overview canvas is {o} x {o} pixels; valid image rectangle x={scaled(m,c['left'])}, y={scaled(m,c['top'])}, "
            f"width={scaled(m,w)}, height={scaled(m,h)} (overview pixel-edge coordinates). Keep all padding black. "
            f"Native source is {w} x {h}px, centered at x={c['left']}, y={c['top']} in a padded {c['size']} x {c['size']} native canvas. "
            f"Native x = overview x * {c['size']}/{o} - {c['left']}; native y = overview y * {c['size']}/{o} - {c['top']}. "
            "Draw in the actual overview layout, not the native coordinates; scaling the output requires preserving normalized positions.")
def stack_overview_text(m):
    c=m["canvas"];o=overview_side(m);w,h=m["page_xy"];L,T=c["left"],c["top"]
    return (f"Actual overview canvas is {o} x {o} pixels; page rectangle x={scaled(m,L)}, y={scaled(m,T)}, "
            f"width={scaled(m,w)}, height={scaled(m,h)} (overview pixel-edge coordinates). "
            f"Padded montage reference canvas is {c['size']} x {c['size']}; padded montage xy = overview xy * {c['size']}/{o}. "
            "Draw in the actual overview layout, not native coordinates. Draw each independent T/Z plane in its own slot; no 3D segmentation or tracking. Keep text, unused slots, gutters and padding black.")
def stack_tile_text(m,p):
    x,y,r,b=p["tile_xyxy"];L,T=m["canvas"]["left"],m["canvas"]["top"]
    tile=[x+L,y+T,r+L,b+T]
    return f"{p['plane_id']} T={p['t']} Z={p['z']}: actual overview box XYXY {scaled_box(m,tile)}; padded montage reference box {tile}; tile maps to native {p['width']} x {p['height']}."
def renderer(m,route=None):
    b=body(m);mode=b['mode']; crop=route is not None
    text=['One pixel-aligned 2D instance label mask. Experimental target: '+b['target']]
    if b['cues']:text.append('Selected task-specific decision cues: '+' '.join(c['text'] for c in b['cues']))
    if b['note']:text.append('Experiment-specific description: '+b['note'])
    if mode=='slices':
        s=m['canvas']['size'];left=m['canvas']['left'];top=m['canvas']['top']
        if crop:
            text.append(f"Actual input is a {route['size']} x {route['size']} pixel native composite crop of {route['plane_id']}, T={route['t']}, Z={route['z']}, source XY {route['crop_xyxy']}. Output that crop including its halo, not the montage.")
        else:
            text.append(stack_overview_text(m))
            for p in m['planes']:
                text.append(stack_tile_text(m,p))
        mapping=m['channel_mapping']
    else:
        h,w=m['shape_yx'];c=m['canvas']
        text.append(f"Image 1 is the {route['size']} x {route['size']} pixel native XY crop {route['crop_xyxy']} from {w}x{h}, including halo." if crop else xy_overview_text(m))
        mapping=None
        if mode=='projection':
            p=m['projection'];mapping=p['channel_mapping']
            text.append(f"Output a single projected XY mask: channel-wise maximum across Z={p['z']} at T={p['t']}, then display composite. It has no physical Z coordinate. Image 2 IF supplied is reference only: same aligned XY and T, focus sections Z={p['reference_z']}. Use focus differences where informative; do not duplicate objects, infer true depth or reproduce the montage. Overlap in Z can be ambiguous. If absent, don't claim to have seen it.")
        else:
            if b.get('rgb_map'):text.append(composite_text(rgb=b['rgb_map']))
            else:text.append('First input (separate grayscale channel): '+b['channel_1']+'.')
            if m.get('marker_description'):text.append('Additional co-registered channel: '+m['marker_description']+'.')
    if mapping:
        text.append(composite_text(mapping=mapping))
    text.append('Do not invent unsupported instances or assume physical scale. Keep exact XY alignment. Output only solid distinct instance colors on black; separate touching instances. Fill every target instance with exactly one uniform RGB color throughout its interior. Do not reproduce internal textures, brightness variations, or substructures as separate label colors. Use red, orange, yellow, lime, green, teal, cyan or blue. Do not use pink, purple, lavender or near-magenta for instances; no text, overlay or confidence colors.')
    if crop:text.append('Final crop: NO frames, further zoom or other markup.')
    else:text.append('Return a complete best-effort mask. Only if native XY detail could resolve undersampling, add up to THREE disjoint closed hollow axis-aligned #FF00FF zoom squares inside the real image (and entirely within a single tile). Zero if adequate. Sides about 8–45% of canvas when feasible; stroke about 0.5%. Never request zoom solely because of missing evidence or depth overlap.')
    return '\n'.join(text)+'\n'
def guide(root,m):
    if 'notebook_task' not in m:return
    mode=body(m)['mode'];stack=mode=='slices';engine='stack_adaptive.py' if stack else 'adaptive.py';full='PROMPT_FULL.txt' if stack else 'adaptive/PROMPT_FULL.txt';selected='selected/' if stack else 'adaptive/selected/'
    if stack:files='overview.png'
    else:files=', '.join(e['name'] for e in m['inputs'])
    msg=f"""Notebook run; use only this run's frozen target and route. No classical fallback, silent reinterpretation or automatic prompt changes. Input files in order: {files}. Read {full} verbatim. Only if this experiment authorizes a model call, use Agy built-in image generation once; no paid API, search, third-party upload or retry. Before the call: run python {engine} receipt-spec . and preserve the JSON as the expected request. After the call: from actual tool-call arguments/log and output bytes, save a separate JSON receipt with schema nb-generation-receipt-v1, request equal to the frozen pre-call JSON, observed containing status success, ordered_input_sha256 (actual ordered files), prompt_sha256 (actual prompt), raw_sha256 (actual response bytes), tool and call_log_ref (actual call-log evidence), model_id/timing if available. Copy the decoder/filter configuration in the pre-call request unchanged; it is locked when the run is prepared. A receipt asserts consistency, not provider authentication. Do not reconstruct a receipt from the supplied mask after the fact; if actual evidence is absent, report that and require explicit manual --allow-unverified. If two-image projection input fails, stop; no implicit fallback.
Local: python {engine} scan . RAW --receipt RECEIPT.json. For review_required, stop. Check mapping_review_required and raw-to-native lost/disconnected IDs in plan/QC; present them as unresolved review issues, not correct or zero cells. Never automatically adopt a crop with mapping loss or export a mapping-review-required result. For no_zoom_requested, python {engine} merge .; otherwise review proposed squares, select only approved IDs via 'select . --approve ID ...', then at most one generation per approved crop with its PROMPT_CROP.txt in {selected}ID/. Plane XY: use its source channel crop(s); projection: primary_projection.png then reference_Z_montage.png; slices: composite.png. Before each crop call capture receipt-spec . --route ID; require its own actual receipt, then run decode-crop . ID RAW --receipt RECEIPT.json and merge .; do not present unresolved/unchecked pixels as truth. Retain raw, manifest, notebook-task.json, plans, prompt and input hashes; no Z assignment for projection. ROI/quantification requires review; further rules are proposals, not automatically approved. Existing older TASK files or docs are legacy examples; this task takes priority in notebook runs.
"""
    # Override any legacy instructions copied into this notebook-generated run.
    for p in [root/'GEMINI.md',root/'GEMINI_RUN.md',*root.glob('TASK_*.txt')]:
        p.write_text(msg,encoding='utf-8')
