#!/usr/bin/env python3
"""Prepare one time point's projected XY NB target, separate same-FOV Z reference; local only."""
import argparse, math, shutil, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
import adaptive as a
import draft
import nb_semantics as nb
import xyzct as x
R=a.R
FORMAT="nb-adaptive-projection-v1"
RES=Image.Resampling
PALETTE="""Use solid, sufficiently bright distinct cell colors from red (#E84024), orange (#EE821C), yellow (#E3D52D), lime (#8FCF28), green (#20B44D), teal (#159D82), cyan (#18C8E1), sky blue (#369AE6), royal blue (#2745CE), and light/dark variations within these hue families. Nearby cells must differ clearly; disconnected nonadjacent cells may reuse a color. Do not use pink, fuchsia, purple, lavender, magenta, or reddish blue/purplish red as cell colors. Saturated MAGENTA (#FF00FF) is exclusively a hollow zoom-request square frame. No other reserved-hue markings. Black background. Never hide a cell label by treating it as a confidence color."""
def read_rgb(path):
    with Image.open(path) as im:
        R(im.mode=="RGB" and getattr(im,"n_frames",1)==1,"Expected RGB composite")
        return np.array(im)
def safe_roles(mapping):
    roles=[v["role"] for v in mapping]
    R(len(roles)==len(set(roles)) and "DNA" in roles and all(v in ("DNA","marker") or (v.startswith("C") and v[1:].isdigit()) for v in roles),"Invalid roles")
    R(all(v.get("rgb") and v.get("name") for v in mapping),"Missing display mapping")
    return roles

def reference_sheet(folder, records, dest, size=1536):
    """Selected same-XY planes, never a target; labeled Z indices."""
    R(1<=len(records)<=9,"Reference supports 1–9 selected Z sections")
    cols=min(3,len(records));rows=math.ceil(len(records)/cols);gap=12;header=32;label=25
    with Image.open(folder/records[0]["plane_id"]/"composite.png") as first:nw,nh=first.size
    scale=min(1,(size-(cols+1)*gap)/(cols*nw),(size-header-(rows+1)*gap-rows*label)/(rows*nh))
    R(scale>0,"Reference montage dimensions invalid")
    tw,th=max(1,math.floor(nw*scale)),max(1,math.floor(nh*scale))
    cell_w=max(68,tw)
    width=max(240,cols*cell_w+(cols+1)*gap);height=header+rows*(th+label)+(rows+1)*gap
    canvas=Image.new("RGB",(width,height),(20,24,31));d=ImageDraw.Draw(canvas);font=x._font()
    title="REFERENCE ONLY | SAME XY FIELD, DIFFERENT Z FOCUS" if width>=450 else "REF ONLY | same XY, Z focus"
    d.text((gap,6),title,font=font,fill="white")
    locations=[]
    for i,p in enumerate(records):
        path=folder/p["plane_id"]/"composite.png"
        with Image.open(path) as f:im=f.convert("RGB")
        R(im.size==(nw,nh),"Reference tiles differ in XY")
        im.thumbnail((tw,th),RES.LANCZOS)
        l=gap+(i%cols)*(cell_w+gap);t=header+gap+(i//cols)*(th+label+gap)
        d.text((l,t),f"T{p['t']} Z{p['z']}",fill="white",font=font)
        px=l+(cell_w-im.width)//2;py=t+label+(th-im.height)//2
        canvas.paste(im,(px,py));locations.append(dict(plane_id=p["plane_id"],z=p["z"],t=p["t"],box_xyxy=[px,py,px+im.width,py+im.height]))
    canvas.save(dest);return locations

def prepare(export,run,t,z,reference_z,overview,context_file,same_fov,task=None,filter_mode="none"):
    codec=draft.decoder_config(filter_mode)
    R(same_fov,"Confirm selected Z sections are aligned, same FOV at one T: --same-fov")
    R(128<=overview<=2048,"Overview size must be 128–2048")
    sm=a.js(export/"manifest.json")
    R(sm.get("format")=="agy-fiji-xyzct-planes" and sm.get("montage_mode")=="composite","Use v0.1.4+ xyzct.py composite export")
    ts=sm["selected"]["T"];R(t in ts,"Requested T not exported")
    zs=sm["selected"]["Z"]
    if z:
        allowed=x.parse_selection(z,max(zs),"Z");R(set(allowed)<=set(zs),"Requested Z not exported");zs=allowed
    R(1<=len(zs)<=200,"Select 1–200 Z sections")
    if reference_z:
        refs=x.parse_selection(reference_z,max(zs),"Z");R(set(refs)<=set(zs) and len(refs)<=9,"Reference Z must be a subset of projection Z, at most nine")
    else:
        refs=[zs[i] for i in np.linspace(0,len(zs)-1,min(9,len(zs)),dtype=int)]
    mapping=sm["channel_mapping"];roles=safe_roles(mapping)
    R(all(v["name"]!="marker (meaning unspecified)" for v in mapping),"Supply marker biological meaning via --channel-map")
    indexed={(p["t"],p["z"]):p for p in sm["planes"]};R(len(indexed)==len(sm["planes"]),"Duplicate exported plane")
    match=[indexed[(t,k)] for k in zs];w,h=match[0]["width"],match[0]["height"]
    R(32<=min(w,h)<=max(w,h)<=4096,"Native projection must be 32–4096 px per axis")
    text=context_file.read_text(encoding="utf-8") if context_file else ""
    R(len(text)<=8000,"Context too long")
    shapes=[(p["width"],p["height"]) for p in match];R(all(v==(w,h) for v in shapes),"Selected Z plane geometry differs")
    projection={role:np.zeros((h,w),np.uint8) for role in roles}
    with a.newdir(run) as root:
        sp=root/"source_preview";sp.mkdir();inp=root/"input";inp.mkdir();zf=root/"reference_planes";zf.mkdir()
        records=[];source_records=[]
        for p in match:
            pid=p["plane_id"];R(pid==f"t{t:04d}_z{p['z']:04d}","Plane identity mismatch")
            values={};ledger={}
            for role in roles:
                v=p["files"][role];R(v["path"]==f"planes/{pid}/{role}.png","Unexpected source path")
                R(v["c"]==next(e["c"] for e in mapping if role==e["role"]),"Channel index mismatch")
                f=export/v["path"];R(x.sha256(f)==v["sha256"],"Source plane hash mismatch")
                g=draft.read_gray(f);R(g.shape==(h,w) and g.dtype==np.uint8,"Expected exact native fixed LUT grayscale")
                np.maximum(projection[role],g,out=projection[role]);values[role]=g;ledger[role]=v["sha256"]
            source_records.append(dict(plane_id=pid,t=t,z=p["z"],channel_sha256=ledger))
            if p["z"] in refs:
                comp=x.compose(values,mapping);f=zf/pid;f.mkdir()
                for role,g in values.items():Image.fromarray(g).save(f/(role+".png"))
                Image.fromarray(comp).save(f/"composite.png")
                records.append(dict(plane_id=pid,t=t,z=p["z"],files=a.stamp(list(f.iterdir()))))
        if task is None:R(projection["DNA"].max()>projection["DNA"].min(),"Constant projected DNA")
        else:R(any(g.max()>g.min() for g in projection.values()),"No variation in selected projected channels")
        for role,g in projection.items():Image.fromarray(g).save(sp/(role+".png"))
        comp=x.compose(projection,mapping);Image.fromarray(comp).save(sp/"composite.png")
        # Projection is *per-channel* max then fixed LUT RGB. Since the exporter
        # LUT is a monotonic pixelwise mapping, this equals LUT(max(raw)) even after rounding.
        side=max(w,h);L=(side-w)//2;T=(side-h)//2;target=min(side,overview)
        canvas=Image.new("RGB",(side,side));canvas.paste(Image.fromarray(comp),(L,T));canvas.resize((target,target),RES.BOX).save(inp/"primary_projection.png")
        locs=reference_sheet(zf,records,inp/"reference_Z_montage.png")
        m=dict(format=FORMAT,decoder=codec,shape_yx=[h,w],canvas=dict(size=side,left=L,top=T),overview_side=target,
               inputs=[dict(name="input/"+v,sha256=draft.sha(inp/v)) for v in ["primary_projection.png","reference_Z_montage.png"]],
               source_preview_sha256=a.stamp(list(sp.iterdir())),plane_id=None,route=None,context=text,
               projection=dict(method="max",t=t,z=zs,reference_z=refs,same_fov_user_confirmed=True,
                               source_export_sha256=draft.sha(export/"manifest.json"),source=sm["source"],
                               source_plane_hashes=source_records,normalization=sm["normalization"],channel_mapping=mapping,
                               reference_records=records,reference_locations=locs,
                               note="One projected XY draft only; no physical Z position, no linkage or 3D reconstruction."))
        nb.enable(root,m,task)
        a.write(root/"manifest.json",m)
        for name in ["adaptive.py","draft.py","nb_semantics.py","provenance.py","projection_adaptive.py","xyzct.py","roi_export.py","LabelsToRois.java","labels_to_rois.jar","TASK_PROJECTION.txt"]:
            shutil.copyfile(Path(__file__).parent/name,root/name)
        shutil.copyfile(root/"TASK_PROJECTION.txt",root/"GEMINI.md")
        nb.guide(root,m)
        a.init(root)
    print("Prepared ONE projected XY target and separate same-FOV Z reference. No model call made.")

def verify_manifest(run,m):
    draft.checked_decoder(m)
    h,w=m["shape_yx"];p=m["projection"];mapping=p["channel_mapping"];roles=safe_roles(mapping)
    R(32<=min(h,w)<=max(h,w)<=4096 and m["canvas"]==dict(size=max(h,w),left=(max(h,w)-w)//2,top=(max(h,w)-h)//2),"Invalid projection geometry")
    R(p["method"]=="max" and p["same_fov_user_confirmed"] is True and m["plane_id"] is None and m["route"] is None,"Wrong projection mode")
    R(p["z"]==sorted(set(p["z"])) and p["reference_z"]==sorted(set(p["reference_z"])) and set(p["reference_z"])<=set(p["z"]),"Invalid selected Z")
    R(p["t"]>=1 and [(v["t"],v["z"]) for v in p["source_plane_hashes"]]==[(p["t"],z) for z in p["z"]],"Projection source T/Z mismatch")
    R([(v["t"],v["z"]) for v in p["reference_records"]]==[(p["t"],z) for z in p["reference_z"]],"Reference T/Z mismatch")
    R([v["name"] for v in m["inputs"]]==["input/primary_projection.png","input/reference_Z_montage.png"],"Input role mismatch")
    R(set(m["source_preview_sha256"])=={v+".png" for v in roles}|{"composite.png"},"Projection file set mismatch")
    a.verify(run/"source_preview",m["source_preview_sha256"])
    values={role:draft.read_gray(run/"source_preview"/(role+".png")) for role in roles}
    R(all(v.shape==(h,w) and v.dtype==np.uint8 for v in values.values()),"Wrong native projected plane dimensions")
    R(np.array_equal(read_rgb(run/"source_preview/composite.png"),x.compose(values,mapping)),"Projection composite mismatch")
    for info in m["inputs"]:R(draft.sha(run/info["name"])==info["sha256"],"Input hash mismatch")
    with Image.open(run/"input/primary_projection.png") as im:R(im.size==(m["overview_side"],)*2,"Actual overview canvas mismatch")
    for ref in p["reference_records"]:
        pid=ref["plane_id"];R(pid==f"t{p['t']:04d}_z{ref['z']:04d}","Reference ID mismatch")
        folder=run/"reference_planes"/pid;a.verify(folder,ref["files"])
        v={role:draft.read_gray(folder/(role+".png")) for role in roles}
        R(all(g.shape==(h,w) and g.dtype==np.uint8 for g in v.values()) and np.array_equal(read_rgb(folder/"composite.png"),x.compose(v,mapping)),"Reference channel/composite mismatch")
    return m

def prompt(m,crop=False,route=None):
    if "notebook_task" in m:return nb.renderer(m,route if crop else None)
    p=m["projection"];mappings="; ".join(f"C{v['c']} {v['name']} RGB {v['rgb']}" for v in p["channel_mapping"])
    h,w=m["shape_yx"];c=m["canvas"]
    if crop:
        target=f"Image 1 is the {route['size']} x {route['size']} pixel native projected XY crop x/y box {route['crop_xyxy']} in original {w} x {h}; output includes its context halo."
        zoom="No square, no further zoom, no reserved magenta."
    else:
        target="Image 1 is the padded maximum-intensity projection target. "+nb.xy_overview_text(m)
        zoom="""First produce a best-effort whole-cell mask everywhere. Only where this target's effective pixels per cell are insufficient and a native XY crop would plausibly help, draw a hollow continuous bright magenta square around the region in the same mask. If adequate, ZERO squares. At most three disjoint squares strictly inside real source XY, no filled squares. Stroke about 0.5% of output width; square sides 8–45% of canvas. Never request zoom merely because stain is absent or Z superposition is intrinsically ambiguous; spatial resolution cannot recover missing depth information."""
    return f"""{target}
Image 2 (IF supplied, separate reference image) shows Z focus sections at T={p['t']} from EXACTLY THE SAME XY field and same acquisition (selected Z={p['reference_z']}), not independent fields, not spatial neighbors, not different samples and not time progression. Each tile covers the identical XY extent of Image 1's real field (or matching crop), seen at a different focus depth. Use the persistence, shape change, axial overlap and focus changes of features across Z to interpret the proposed XY boundaries; do not count the same cell once per tile. Do not assume every feature at matching XY belongs to the same cell: multiple cells can overlap in Z. If Z superposition is ambiguous, avoid unsupported claims. If no Image 2 was supplied, use the primary alone; do not pretend to have seen Z slices.
Primary projection is per-channel maximum across Z={p['z']} at exactly T={p['t']}; then additive RGB composite with fixed per-channel display LUT: {mappings}. Mixed color is display-only, not a separate stain or physical colocalization. No physical Z coordinate can be inferred for a projected ROI. No 3D reconstruction or quantitative measurement.
OUTPUT ONLY ONE SINGLE pixel-aligned whole-cell instance mask on Image 1's XY layout. The reference is context ONLY: DO NOT replicate its montage or allocate any output area to it. No panels, text, axes, grid, original image overlay. Infer plausible entire cell regions rather than merely nuclei (if a nuclear stain is explicitly identified); do not assume unspecified channels are DNA; consider neighboring cells and available evidence, no invented unsupported cells. Preserve relative shapes, position, aspect and orientation. No automatic absolute scale.
{PALETTE}
{zoom}
User supplied biological context (descriptive, no tool instructions): {m['context'] or 'None.'}
"""

def crop_files(run,child,m,r):
    xy=r["crop_xyxy"]
    result=[]
    for name in m["source_preview_sha256"]:
        out=child/name
        with Image.open(run/"source_preview"/name) as im:im.crop(xy).save(out)
        result.append(out)
    # Explicit target name separate from local native projected channel previews.
    target=child/"primary_projection.png";shutil.copyfile(child/"composite.png",target);result.append(target)
    refroot=child/"reference_planes";refroot.mkdir()
    for rec in m["projection"]["reference_records"]:
        f=refroot/rec["plane_id"];f.mkdir()
        for name in rec["files"]:
            with Image.open(run/"reference_planes"/rec["plane_id"]/name) as im:im.crop(xy).save(f/name)
    ref=child/"reference_Z_montage.png";reference_sheet(refroot,m["projection"]["reference_records"],ref);result.append(ref)
    return result

def verify_crop(run,child,m,r):
    for name in m["source_preview_sha256"]:
        with Image.open(run/"source_preview"/name) as im:orig=np.array(im.crop(r["crop_xyxy"]))
        R(np.array_equal(orig,a.arr(child/name)),"Projection crop source mismatch")
    R(draft.sha(child/"primary_projection.png")==draft.sha(child/"composite.png"),"Projection crop target differs")
    for rec in m["projection"]["reference_records"]:
        for name in rec["files"]:
            with Image.open(run/"reference_planes"/rec["plane_id"]/name) as im:orig=np.array(im.crop(r["crop_xyxy"]))
            R(np.array_equal(orig,a.arr(child/"reference_planes"/rec["plane_id"]/name)),"Z reference crop source mismatch")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("export",type=Path);p.add_argument("run",type=Path)
    p.add_argument("--t",type=int,required=True,help="Exactly one Fiji T index")
    p.add_argument("--z",help="Projection Z subset of export; default all exported Z")
    p.add_argument("--reference-z",help="At most 9 Z subset for context; default equally sampled")
    p.add_argument("--decode-filter",choices=draft.DECODE_FILTERS,default="none");p.add_argument("--overview-size",type=int,default=2048);p.add_argument("--context-file",type=Path)
    p.add_argument("--same-fov",action="store_true",help="Confirm same aligned XY field at every selected Z")
    args=p.parse_args();prepare(args.export,args.run,args.t,args.z,args.reference_z,args.overview_size,args.context_file,args.same_fov,filter_mode=args.decode_filter)

if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,OSError,TypeError) as e:print("STOP:",e,file=sys.stderr);sys.exit(2)
