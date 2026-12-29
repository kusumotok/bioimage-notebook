#!/usr/bin/env python3
"""NB-first Z/T montage: local mapping, per-plane drafts and one-level approved native crops."""
import argparse, math, shutil, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
import adaptive as a
import draft
import nb_semantics as nb
import provenance as prov
import uuid, json
import xyzct as x
R=a.R
RES=a.RES


def contained(box, outer):
    l,t,r,b=box;L,T,RR,B=outer
    return L<=l<r<=RR and T<=t<b<=B


def geometry(m):
    side=m["canvas"]["size"]
    L=m["canvas"]["left"];T=m["canvas"]["top"]
    for p in m["planes"]:
        l,t,r,b=p["tile_xyxy"]
        yield p,[L+l,T+t,L+r,T+b]


def prepare(export, page, run, overview=2048, context_file=None,task=None,filter_mode="none"):
    codec=draft.decoder_config(filter_mode);src=a.js(export/"manifest.json")
    R(src["format"]=="agy-fiji-xyzct-planes" and src.get("montage_mode")=="composite",
      "Use xyzct.py composite export (v0.1.4)")
    R(1<=page<=len(src["montages"]) and 128<=overview<=2048,"Invalid page or overview limit")
    pg=src["montages"][page-1];R(pg["mode"]=="composite","Not a composite page")
    pp=export/pg["path"];R(x.sha256(pp)==pg["sha256"],"Montage hash mismatch")
    mapping=src["channel_mapping"];roles=[v["role"] for v in mapping]
    R(all(v["rgb"] is not None for v in mapping),"Missing RGB mapping")
    R(all(v["name"]!="marker (meaning unspecified)" for v in mapping),
      "Specify the marker's identity via --channel-map, or omit that channel")
    ids={p["plane_id"]:p for p in src["planes"]}
    w,h=pg["width"],pg["height"];side=max(w,h);L=(side-w)//2;T=(side-h)//2
    R(1<=len(pg["locations"])<=9,"Select at most 9 planes per page for adaptive NB; re-export with --page-planes")
    context=context_file.read_text(encoding="utf-8") if context_file else ""
    R(len(context)<=8000,"Context too long")
    planes=[]
    with a.newdir(run) as root:
        (root/"planes").mkdir()
        with Image.open(pp) as im:
            R(im.size==(w,h),"Montage size mismatch")
            canvas=Image.new("RGB",(side,side))
            canvas.paste(im.convert("RGB"),(L,T));canvas.resize((min(side,overview),)*2,RES.BOX).save(root/"overview.png")
        for loc in pg["locations"]:
            p=ids[loc["plane_id"]];pid=p["plane_id"]
            R(pid==f"t{p['t']:04d}_z{p['z']:04d}" and loc["t"]==p["t"] and loc["z"]==p["z"],"Plane ID mismatch")
            R(pid not in [v["plane_id"] for v in planes],"Duplicate tile")
            nw,nh=p["width"],p["height"];q=loc["composite_thumbnail"];box=q["box_xyxy_exclusive"]
            R(32<=min(nw,nh)<=max(nw,nh)<=4096 and q["source_xy"]==[nw,nh] and contained(box,[0,0,w,h]),"Invalid source tile size")
            R(not any(a.intersects(box,v["tile_xyxy"]) for v in planes),"Tiles overlap")
            R(abs((box[2]-box[0])/(box[3]-box[1])-nw/nh)<=max(nw/nh,1)*.05,"Tile aspect mismatch")
            f=root/"planes"/pid;f.mkdir();files=[]
            values={}
            for role in roles:
                info=p["files"][role];R(info["c"]==next(v["c"] for v in mapping if v["role"]==role),"Channel index mismatch");filename=export/info["path"];R(x.sha256(filename)==info["sha256"],"Plane hash mismatch")
                v=draft.read_gray(filename);R(v.shape==(nh,nw) and v.dtype==np.uint8,"Native channel shape mismatch");values[role]=v
                dest=f/(role+".png");shutil.copyfile(filename,dest);files.append(dest)
            comp=export/p["composite"]["path"];R(x.sha256(comp)==p["composite"]["sha256"],"Composite hash mismatch")
            with Image.open(comp) as im:R(np.array_equal(np.array(im.convert("RGB")),x.compose(values,mapping)),"Composite differs from recorded fixed LUT channels")
            dest=f/"composite.png";shutil.copyfile(comp,dest);files.append(dest)
            planes.append(dict(plane_id=pid,t=p["t"],z=p["z"],width=nw,height=nh,
                               tile_xyxy=box,files=a.stamp(files)))
        m=dict(format="nb-zt-composite-v1",decoder=codec,page=page,source_export_sha256=draft.sha(export/"manifest.json"),
               source=src["source"],normalization=src["normalization"],channel_mapping=mapping,
               page_sha256=pg["sha256"],page_xy=[w,h],canvas=dict(size=side,left=L,top=T),
               overview_sha256=draft.sha(root/"overview.png"),overview_size=min(side,overview),
               planes=planes,context=context,limits=dict(full_calls=1,crop_calls=3,max_depth=1))
        nb.enable(root,m,task)
        a.write(root/"manifest.json",m)
        p=root/"PROMPT_FULL.txt";p.write_text(prompt(m),encoding="utf-8")
        a.write(root/"request.json",dict(request_id=uuid.uuid4().hex,decoder=m["decoder"],manifest_sha256=draft.sha(root/"manifest.json"),prompt_sha256=draft.sha(p)))
        for name in ["stack_adaptive.py","nb_semantics.py","provenance.py","xyzct.py","adaptive.py","draft.py","TASK_STACK.txt","roi_export.py","LabelsToRois.java","labels_to_rois.jar"]:
            shutil.copyfile(Path(__file__).parent/name,root/name)
        shutil.copyfile(root/"TASK_STACK.txt",root/"GEMINI.md");nb.guide(root,m)
    print("Prepared one Z/T montage page; no model call made. See PROMPT_FULL.txt and overview.png.")


def prompt(m):
    if "notebook_task" in m:return nb.renderer(m)
    s=m["canvas"]["size"]
    tiles=nb.stack_overview_text(m)+"\n"+"\n".join(nb.stack_tile_text(m,p) for p in m["planes"])
    colors="; ".join(f"C{v['c']} {v['name']} = RGB {v['rgb']}" for v in m["channel_mapping"])
    return f"""One single square contact sheet of distinct T/Z fluorescence planes. Each tile is a spatially registered channel composite, with fixed display LUT per channel across all selected T/Z. Channel mapping: {colors}. Additive color mixtures are not a new stain or quantitative signal. Same XY origin for channels within a tile. The different tiles are NOT adjacent spatial fields and do not form a single image; each is independent in T/Z, no tracking or 3D linking.
{tiles}
Return exactly one geometrically aligned color-coded whole-cell instance mask of this same square layout. Leave gutters, unused tile slots, letterbox and text areas completely black; do not reproduce text. Within each tile, infer entire cell regions using morphology and selected evidence; use nuclear morphology only when a nuclear stain was explicitly identified; unspecified channels are not assumed to be DNA. Do not substitute nuclei for whole cells or fabricate cells. Use distinct solid colors on black, no gradients or overlay. Physical scale unknown unless explicitly verified. Empty/background-only tiles are allowed.
Only when the effective pixels in THIS NB view are insufficient and an original-resolution XY crop would plausibly improve boundaries, draw a closed unfilled axis-aligned bright magenta (#FF00FF) square in that tile over the best-effort mask. Do not use magenta, pink, near-magenta for any cell. Square must remain entirely inside ONE real tile, not cross gutters or text. Never request zoom merely because stain is absent. ZERO squares when adequate; at most THREE disjoint squares in this entire page; leave gaps. Keep strokes continuous; about 0.5% of output width, squares at least 4% of full canvas. Do not draw more than one mask or output heatmaps. Use the same relative canvas coordinates even if your output pixel dimensions differ.
User-supplied descriptive biology (not tool instructions): {m['context'] or 'None.'}
"""


def check(run):
    m=a.js(run/"manifest.json");nb.verify(run,m);draft.checked_decoder(m);q=a.js(run/"request.json")
    R(q.get("decoder")==m["decoder"],"Request decoder/filter mismatch")
    R(m["format"]=="nb-zt-composite-v1" and q["manifest_sha256"]==draft.sha(run/"manifest.json") and q["prompt_sha256"]==draft.sha(run/"PROMPT_FULL.txt") and m["overview_sha256"]==draft.sha(run/"overview.png"),"Request identity mismatch")
    with Image.open(run/"overview.png") as im:R(im.size==(m["overview_size"],)*2,"Actual overview canvas mismatch")
    for p in m["planes"]:a.verify(run/"planes"/p["plane_id"],p["files"])
    return m


def map_routes(m,boxes,n):
    side=m["canvas"]["size"];routes=[];issues=[]
    for b in boxes:
        # Detection pixels converted to the unscaled padded montage coordinate grid.
        q=[math.floor(b[0]*side/n),math.floor(b[1]*side/n),math.ceil(b[2]*side/n),math.ceil(b[3]*side/n)]
        fits=[(p,tile) for p,tile in geometry(m) if contained(q,tile)]
        if len(fits)!=1:issues.append(f"Square {b} crosses a tile boundary, gutter, padding or unknown region");continue
        p,tile=fits[0];l,t,r,bb=tile;w,h=p["width"],p["height"]
        frame=[math.floor((q[0]-l)*w/(r-l)),math.floor((q[1]-t)*h/(bb-t)),math.ceil((q[2]-l)*w/(r-l)),math.ceil((q[3]-t)*h/(bb-t))]
        try:
            fw=frame[2]-frame[0];fh=frame[3]-frame[1];span=max(fw,fh)
            R(contained(frame,[0,0,w,h]) and span<.8*min(w,h),"Square is too large in its plane to zoom usefully")
            cx=(frame[0]+frame[2])/2;cy=(frame[1]+frame[3])/2
            core_size=min(min(w,h),span+2*max(3,math.ceil(max(w,h)*.005)))
            core=a.sqbox(cx,cy,core_size,w,h)
            crop_size=min(min(w,h),max(32,core_size+2*max(8,math.ceil(.18*core_size))))
            crop=a.sqbox(cx,cy,crop_size,w,h)
            R(contained(frame,core) and contained(core,crop),"Crop geometry inconsistent")
            effective=side*min(w/(r-l),h/(bb-t))/crop_size
            R(effective>1,"Crop would not magnify")
            R(not any(v["plane_id"]==p["plane_id"] and a.intersects(core,v["core_xyxy"]) for v in routes),"Expanded cores overlap within a plane")
            routes.append(dict(id=f"r{len(routes)+1:02d}",plane_id=p["plane_id"],z=p["z"],t=p["t"],detection_xyxy=b,
                               montage_xyxy=q,frame_xyxy=frame,core_xyxy=core,crop_xyxy=crop,size=crop_size,effective_zoom=round(effective,3)))
        except ValueError as e:issues.append(f"{p['plane_id']}: {e}")
    for p in m["planes"]:
        R_area=sum((v["core_xyxy"][2]-v["core_xyxy"][0])**2 for v in routes if v["plane_id"]==p["plane_id"])
        if R_area>.6*p["width"]*p["height"]:issues.append(f"{p['plane_id']}: combined core area >60%")
    return routes,issues


def tile_mask(m,tile,n):
    """Use pixel-center half-open membership; no shared sample between tiles."""
    coord=(np.arange(n)+.5)*m["canvas"]["size"]/n
    xs=np.flatnonzero((coord>=tile[0])&(coord<tile[2]))
    ys=np.flatnonzero((coord>=tile[1])&(coord<tile[3]))
    R(len(xs)>=8 and len(ys)>=8,"Tile too small in returned output")
    return slice(ys[0],ys[-1]+1),slice(xs[0],xs[-1]+1)


def analyse(m,raw):
    im,ext=a.loadraw(raw);n=im.width
    rgb=np.array(im);boxes,issues,mark=a.detect(rgb)
    routes,errs=map_routes(m,boxes,n);issues+=errs
    ink=ndi.binary_dilation(mark,iterations=max(1,math.ceil(n*.0015))) if mark.any() else mark
    valid=np.zeros((n,n),bool);slices={}
    for p,tile in geometry(m):
        sl=tile_mask(m,tile,n);valid[sl]=True;slices[p["plane_id"]]=sl
    # Strong color in gutters likely means incorrect layout. Tolerate small JPEG edge bleed only.
    exterior=~ndi.binary_dilation(valid,iterations=max(2,math.ceil(n*.002)))
    if np.count_nonzero((rgb.max(axis=-1)>50)&exterior)>max(12,.001*n*n):
        issues.append("Nonblack pixels outside the real tile boxes; possible layout mismatch")
    if np.any(ink&~valid):issues.append("Reserved frame stroke or fringe reaches outside a tile")
    rgb[ink]=0
    return im,ext,boxes,routes,issues,rgb,ink,slices


def scan(run,raw,receipt=None,allow_unverified=False):
    m=check(run);generation=prov.accept(run,m,run,raw,receipt,allow_unverified);im,ext,boxes,routes,issues,rgb,ink,slices=analyse(m,raw)
    with a.newdir(run/"full") as d:
        rp=d/("raw"+ext);shutil.copyfile(raw,rp);R(draft.sha(rp)==generation["raw_sha256"],"Raw bytes changed during import")
        prev=Image.open(run/"overview.png").convert("RGB");draw=ImageDraw.Draw(prev);n=rgb.shape[0]
        for r in routes:
            b=[int(v*prev.width/n) for v in r["detection_xyxy"]]
            draw.rectangle(b,outline="magenta",width=2);draw.text(tuple(b[:2]),r["id"]+" "+r["plane_id"],fill="white",stroke_width=1,stroke_fill="black")
        prev.save(d/"route_preview.png")
        # Native source previews illustrate the actual proposed replacement core and context.
        for p in m["planes"]:
            related=[r for r in routes if r["plane_id"]==p["plane_id"]]
            if not related:continue
            native=Image.open(run/"planes"/p["plane_id"]/"composite.png").convert("RGB");pdraw=ImageDraw.Draw(native)
            for r in related:
                for key,col in (("crop_xyxy","cyan"),("core_xyxy","yellow"),("frame_xyxy","magenta")):
                    l,t,rr,b=r[key];pdraw.rectangle((l,t,rr-1,b-1),outline=col,width=2)
                pdraw.text(tuple(r["crop_xyxy"][:2]),r["id"],fill="white",stroke_width=1,stroke_fill="black")
            native.save(d/(p["plane_id"]+"_route_preview.png"))
        artifacts={};plane_qc={}
        if not issues:
            for p in m["planes"]:
                pid=p["plane_id"];sl=slices[pid];f=d/pid;f.mkdir()
                u=ink[sl];lab=draft.decode(rgb[sl],filter_mode=m["decoder"]["filter"]);lab[u]=0
                native=(p["width"],p["height"])
                lab,u,mapping=draft.map_labels(lab,native,raw_unknown=u)
                draft.save_labels(f/"draft_labels.tif",lab);Image.fromarray(u.astype(np.uint8)*255).save(f/"unresolved.png")
                overlay=np.array(draft.overlay(a.arr(run/"planes"/pid/"composite.png"),lab));overlay[u]=(255,0,255)
                Image.fromarray(overlay).save(f/"draft_overlay.png")
                artifacts[pid]=a.stamp(list(f.iterdir()))
                plane_qc[pid]=dict(mapping=mapping,mapping_review_required=mapping["requires_review"],label_count=int(len(np.unique(lab[lab>0]))),
                                   unresolved_pixels=int(u.sum()),empty_review=not bool(lab.any()))
        j=dict(provenance=generation,decoder_version=draft.DECODER_VERSION,decoder=m["decoder"],status="review_required" if issues else "zoom_proposed" if routes else "no_zoom_requested",
               issues=issues,routes=routes,raw_size=list(im.size),detector_size=im.width,detection_boxes=boxes,request_sha256=draft.sha(run/"request.json"),
               artifacts=a.stamp([rp,*d.glob("*route_preview.png")]),plane_artifacts=artifacts,plane_qc=plane_qc,
               note="Independent provisional XY masks by Z/T. Unmarked is no recognized request, never proof of accuracy.")
        a.write(d/"plan.json",j)
    print(j["status"],len(routes),issues,"See full/route_preview.png; no calls made.")
    if any(v["mapping_review_required"] for v in plane_qc.values()):print("Raw-to-native ID mapping requires review; see plane_qc in plan.json. Do not export automatically.")
    return j


def checked(run):
    m=check(run);f=run/"full";j=a.js(f/"plan.json")
    R(j["status"] in ("no_zoom_requested","zoom_proposed") and j["request_sha256"]==draft.sha(run/"request.json"),"Review required or mismatched plan")
    a.verify(f,j["artifacts"])
    R(j.get("decoder_version")==draft.DECODER_VERSION and j.get("decoder")==m["decoder"],"Historical decoder plan: use preserved run scripts or re-decode in a new run")
    for p in m["planes"]:a.verify(f/p["plane_id"],j["plane_artifacts"][p["plane_id"]])
    raw=[f/n for n in ("raw.jpg","raw.png") if (f/n).is_file()];R(len(raw)==1,"Need exactly one raw result");prov.verify_saved(run,m,run,f,j.get("provenance"))
    im,_,boxes,routes,issues,*_=analyse(m,raw[0]);R(not issues and list(im.size)==j["raw_size"] and im.width==j["detector_size"] and boxes==j["detection_boxes"] and routes==j["routes"],"Derived routing mismatch")
    return m,j


def select(run,ids):
    m,j=checked(run);rr={v["id"]:v for v in j["routes"]}
    R(1<=len(ids)<=3 and len(set(ids))==len(ids) and set(ids)<=set(rr),"Select only 1–3 distinct proposed route IDs")
    with a.newdir(run/"selected") as d:
        for k in ids:
            r=rr[k];folder=d/k;folder.mkdir();pid=r["plane_id"];p=next(v for v in m["planes"] if v["plane_id"]==pid)
            for file in p["files"]:
                with Image.open(run/"planes"/pid/file) as im:im.crop(r["crop_xyxy"]).save(folder/file)
            prompt_file=folder/"PROMPT_CROP.txt"
            if "notebook_task" in m:prompt_file.write_text(nb.renderer(m,r),encoding="utf-8")
            else:prompt_file.write_text(f"""The attached image is ONLY the native-resolution composite crop of {pid} (T={r['t']}, Z={r['z']}), original XY {r['crop_xyxy']}, full native plane {p['width']}x{p['height']}. Fixed display LUT / colors: {m['channel_mapping']}. The channel mixture is display-only. Original scalar channel crops are saved for inspection; default generation input is composite.png only. Whole-cell region inference, flat distinct colors on black, exact spatial alignment of this crop including halo. No magenta, no more zoom requests, no text or axes. Do not add cells because neighboring Z/T planes contain them. Do not include the montage in the output. Relevant user biological context: {m['context'] or 'None.'}""",encoding="utf-8")
            a.write(folder/"manifest.json",dict(route=r,decoder=m["decoder"],plan_sha256=draft.sha(run/"full/plan.json"),files=a.stamp(list(folder.iterdir()))))
        a.write(d/"selection.json",dict(ids=ids,plan_sha256=draft.sha(run/"full/plan.json"),max_calls=len(ids),depth=1))
    print("Prepared",ids,"at most one approved call per crop; no calls made.")


def selection(run):
    m,j=checked(run);d=run/"selected"
    if not d.exists():return m,j,[]
    s=a.js(d/"selection.json");ids=s["ids"];rr={r["id"]:r for r in j["routes"]}
    R(s["plan_sha256"]==draft.sha(run/"full/plan.json") and 1<=len(ids)<=3 and len(set(ids))==len(ids) and set(ids)<=set(rr) and s["max_calls"]==len(ids) and s["depth"]==1,"Selection mismatch")
    for k in ids:
        f=d/k;c=a.js(f/"manifest.json");r=rr[k]
        R(c.get("decoder")==m["decoder"],"Crop decoder/filter mismatch");R(c["route"]==r and c["plan_sha256"]==s["plan_sha256"],"Wrong crop")
        a.verify(f,c["files"])
        p=next(v for v in m["planes"] if v["plane_id"]==r["plane_id"])
        for file in p["files"]:
            with Image.open(run/"planes"/r["plane_id"]/file) as im:
                R(np.array_equal(np.array(im.crop(r["crop_xyxy"])),a.arr(f/file)),"Crop source pixels mismatch")
    return m,j,ids


def decode_crop(run,k,raw,receipt=None,allow_unverified=False):
    m,j,ids=selection(run);R(k in ids,"Crop not approved")
    cr=run/"selected"/k;r=next(v for v in j["routes"] if v["id"]==k)
    generation=prov.accept(run,m,run,raw,receipt,allow_unverified,k);prov.check_crops(run,m,run,ids,(k,generation["raw_sha256"]))
    im,ext=a.loadraw(raw)
    R(not a.has_raw_magenta(im),"Reserved magenta in raw final crop before resize: review")
    rgb=np.asarray(im)
    rawlab=draft.decode(rgb,filter_mode=m["decoder"]["filter"]);R(rawlab.any(),"Empty refined output: review")
    lab,_,mapping=draft.map_labels(rawlab,(r["size"],)*2)
    with a.newdir(cr/"decoded") as d:
        shutil.copyfile(raw,d/("raw"+ext));R(draft.sha(d/("raw"+ext))==generation["raw_sha256"],"Raw bytes changed during import");draft.save_labels(d/"draft_labels.tif",lab)
        a.write(d/"qc.json",dict(provenance=generation,mapping=mapping,mapping_review_required=mapping["requires_review"],decoder_version=draft.DECODER_VERSION,decoder=m["decoder"],crop_sha256=draft.sha(cr/"manifest.json"),artifacts=a.stamp(list(d.iterdir()))))
    print("Decoded provisional crop",k)
    if mapping["requires_review"]:print("Raw-to-native ID mapping requires review; crop will not be merged automatically.")


def merge(run):
    m,j,ids=selection(run);prov.check_crops(run,m,run,ids)
    with a.newdir(run/"result") as dest:
        report=[]
        for p in m["planes"]:
            pid=p["plane_id"];f=run/"full"/pid;out=dest/pid;out.mkdir()
            base=draft.read_gray(f/"draft_labels.tif").astype(np.int32);u=a.arr(f/"unresolved.png")>0
            orig=base.copy();u0=u.copy();touched=np.zeros_like(u);log=[]
            for r in j["routes"]:
                if r["plane_id"]!=pid:continue
                k=r["id"];cr=run/"selected"/k;d=cr/"decoded"
                if k not in ids or not d.exists():
                    log.append(dict(id=k,status="not selected" if k not in ids else "missing; retained"));continue
                qc=a.js(d/"qc.json");R(qc["crop_sha256"]==draft.sha(cr/"manifest.json"),"Refined crop mismatch");a.verify(d,qc["artifacts"])
                lab=draft.read_gray(d/"draft_labels.tif");R(lab.shape==(r["size"],)*2,"Wrong crop dimensions")
                if qc.get("mapping",{}).get("requires_review"):
                    log.append(dict(id=k,status="mapping review required; parent retained",mapping=qc["mapping"]));continue
                info=a.merge_patch(base,u,lab,r);l,t,rr,b=r["core_xyxy"];touched[t:b,l:rr]=True
                log.append(dict(id=k,status="provisional",generation_provenance=qc.get("provenance",{}).get("status","provenance_unverified"),**info))
            R(np.array_equal(base[~touched],orig[~touched]) and np.array_equal(u[~touched],u0[~touched]),"Outside-core change")
            draft.save_labels(out/"draft_labels.tif",base);Image.fromarray(u.astype(np.uint8)*255).save(out/"unresolved.png")
            overlay=np.array(draft.overlay(a.arr(run/"planes"/pid/"composite.png"),base));overlay[u]=(255,0,255);Image.fromarray(overlay).save(out/"draft_overlay.png")
            report.append(dict(plane_id=pid,z=p["z"],t=p["t"],mapping=j["plane_qc"][pid]["mapping"],mapping_review_required=bool(j["plane_qc"][pid]["mapping_review_required"] or any(v.get("mapping",{}).get("requires_review") for v in log)),unresolved_pixels=int(u.sum()),empty_review=not bool(base.any()),draft=draft.qc(base,m["decoder"]),routes=log,artifacts=a.stamp(list(out.iterdir()))))
        a.write(dest/"qc.json",dict(provisional=True,provenance=j.get("provenance"),decoder_version=draft.DECODER_VERSION,decoder=m["decoder"],plan_sha256=draft.sha(run/"full/plan.json"),planes=report,
                                    warning="Independent 2D candidates. Unresolved pixels are not measured background. No cross-plane linking or automatic ROI export."))
    print("Independent plane drafts in result/; inspect each matching Z/T in Fiji. No calls made.")


def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="cmd",required=True)
    q=s.add_parser("prepare");q.add_argument("export",type=Path);q.add_argument("run",type=Path);q.add_argument("--page",type=int,default=1);q.add_argument("--overview-size",type=int,default=2048);q.add_argument("--context-file",type=Path);q.add_argument("--decode-filter",choices=draft.DECODE_FILTERS,default="none")
    for name in ["scan","select","decode-crop","merge","receipt-spec"]:
        q=s.add_parser(name);q.add_argument("run",type=Path)
        if name=="select":q.add_argument("--approve",nargs="+",required=True)
        if name=="decode-crop":q.add_argument("id")
        if name in ("scan","decode-crop"):
            q.add_argument("raw",type=Path);q.add_argument("--receipt",type=Path);q.add_argument("--allow-unverified",action="store_true")
        if name=="receipt-spec":q.add_argument("--route")
    q=p.parse_args()
    if q.cmd=="prepare":prepare(q.export,q.page,q.run,q.overview_size,q.context_file,filter_mode=q.decode_filter)
    elif q.cmd=="scan":
        if scan(q.run,q.raw,q.receipt,q.allow_unverified)["status"]=="review_required":sys.exit(3)
    elif q.cmd=="select":select(q.run,q.approve)
    elif q.cmd=="decode-crop":decode_crop(q.run,q.id,q.raw,q.receipt,q.allow_unverified)
    elif q.cmd=="receipt-spec":
        m=check(q.run)
        if q.route:
            _,_,ids=selection(q.run);R(q.route in ids,"Crop not approved")
        print(json.dumps(prov.expected(q.run,m,q.run,q.route),indent=2))
    else:merge(q.run)

if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,OSError,TypeError) as e:print("STOP:",e,file=sys.stderr);sys.exit(2)
