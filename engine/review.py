#!/usr/bin/env python3
"""Prepare comparable morphology QC panels and validate advisory-only Gemini review."""
import argparse, json, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
import draft

def metrics(lab,region):
    inside=lab[region]; ids,count=np.unique(inside[inside>0],return_counts=True)
    totals=np.bincount(lab.ravel())
    complete=[int(n) for i,n in zip(ids,count) if totals[i]==n]
    return {"intersecting_labels":int(len(ids)), "complete_labels":len(complete),
            "median_complete_area_px2":float(np.median(complete)) if complete else None,
            "foreground_fraction":float((inside>0).mean()) if inside.size else None}

def panel(da,labels,title,core=None,routes=None):
    im=Image.fromarray(np.stack([da]*3,-1)) if labels is None else draft.overlay(da,labels)
    # Match display scaling across panels. Coordinates and numeric metrics use native pixels.
    w,h=im.size; scale=max(1,min(3,450//max(w,h)))
    if max(w,h)>700: scale=700/max(w,h)
    size=(round(w*scale),round(h*scale))
    im=im.resize(size,Image.Resampling.NEAREST)
    out=Image.new("RGB",(size[0],size[1]+25),(20,20,20));out.paste(im,(0,25))
    d=ImageDraw.Draw(out);d.text((5,5),title,fill="white")
    if core:
        l,t,r,b=core
        d.rectangle((round(l*scale),25+round(t*scale),round(r*scale)-1,25+round(b*scale)-1),outline=(255,185,45),width=1)
    for rt in routes or []:
        l,t,r,b=rt['core_xyxy'];box=(round(l*scale),25+round(t*scale),round(r*scale)-1,25+round(b*scale)-1)
        d.rectangle(box,outline=(255,185,45),width=2)
        d.text((box[0]+2,box[1]+2),rt['id'],fill=(255,185,45),stroke_width=1,stroke_fill='black')
    return out

def sheet(panels):
    w=max(p.width for p in panels);h=max(p.height for p in panels)
    out=Image.new("RGB",(2*w,((len(panels)+1)//2)*h),(15,15,15))
    for i,p in enumerate(panels):out.paste(p,((i%2)*w,(i//2)*h))
    return out

def read_generated(folder,shape):
    f=folder/'generated/draft_labels.tif'
    if not f.is_file(): return None
    candidates=[p for p in (folder/'generated/raw.jpg',folder/'generated/raw.png') if p.is_file()]
    draft.require(len(candidates)==1,"Expected one exact raw mask for decoded labels")
    raw=candidates[0]; m=draft.check_run(folder)
    info=draft.load_json(folder/'generated/qc.json')
    draft.require(info['sha256']==draft.sha(raw),"Generated raw SHA mismatch")
    with Image.open(raw) as im:
        c=m['canvas']; h,w=shape; side=c['size']; t,l=c['top'],c['left']
        draft.check_raw_shape(im.width,im.height);draft.require(im.width==im.height,"Expected square raw mask")
        a=np.array(im.convert('RGB'));a[~draft.raw_valid(c,shape,im.width)]=0
    rawlab=draft.decode(a,filter_mode=m['decoder']['filter'])
    mapped,_,mapping=draft.map_labels(rawlab,(side,side),(l,t,l+w,t+h))
    lab=draft.read_gray(f)
    draft.require(info.get('decoder')==m['decoder'] and info.get('mapping')==mapping and lab.shape==tuple(shape)
                  and np.array_equal(lab,mapped),"Decoded labels disagree with exact raw mask or mapping")
    return lab,{"label_sha256":draft.sha(f),"raw_sha256":draft.sha(raw),"mapping":mapping}

def source_plan(run,output=None):
    m=draft.check_run(run); da=draft.read_gray(run/'source_preview/DNA.png');shape=da.shape
    ma=draft.read_gray(run/'source_preview/marker.png') if (run/'source_preview/marker.png').exists() else None
    base=draft.read_labels(run/'baseline.tif',shape)
    routes_path=run/'crops/routes.json'
    if routes_path.exists():
        routes=draft.validated_routes(draft.load_json(routes_path),shape)
    else:
        routes=[{"id":"full","x":0,"y":0,"size":None,"core_xyxy":[0,0,shape[1],shape[0]]}]
    summary={"format":"agy-fiji-advisory-review-v1","manifest_sha256":draft.sha(run/'manifest.json'),
             "baseline_sha256":draft.sha(run/'baseline.tif'),"plane_id":m['plane_id'],
             "marker_description":m['marker_description'],"baseline_method":m['baseline'],"context":m['context'],
             "whole_plane_baseline":metrics(base,np.ones(shape,bool)),"routes":[]}
    overview=panel(da,base,"Whole-plane classical baseline",routes=routes if routes_path.exists() else None)
    # Original source and baseline, so surrounding crop style can be assessed in context.
    if output is not None:
        sheet([panel(da,None,"Whole-plane DNA",routes=routes if routes_path.exists() else None),overview]+([panel(ma,None,"Whole-plane marker")] if ma is not None else [])).save(output/'whole_plane.png')
    for r in routes:
        isfull=r['id']=='full'; x,y=r['x'],r['y']; endx=shape[1] if isfull else x+r['size'];endy=shape[0] if isfull else y+r['size']
        sl=np.s_[y:endy,x:endx]; crop_shape=da[sl].shape; l,t,rr,bb=r['core_xyxy']
        mask=np.zeros(crop_shape,bool);mask[t-y:bb-y,l-x:rr-x]=True
        folder=run if isfull else run/'crops'/r['id']
        if not isfull:
            cm=draft.check_run(folder)
            draft.require(cm['route']==r and cm['source']['parent_manifest_sha256']==summary['manifest_sha256'],"Crop identity mismatch")
            draft.require(np.array_equal(draft.read_gray(folder/'source_preview/DNA.png'),da[sl]),"Crop DNA mismatch")
            if ma is not None:draft.require(np.array_equal(draft.read_gray(folder/'source_preview/marker.png'),ma[sl]),"Crop marker mismatch")
        gen=read_generated(folder,crop_shape)
        row={"id":r['id'],"route":r,"baseline_core":metrics(base[sl],mask),"status":"missing generation" if gen is None else "compare"}
        if gen is not None:
            local,hashes=gen;row.update(hashes);row["nb_core"]=metrics(local,mask)
            f0=row["baseline_core"]["foreground_fraction"];f1=row["nb_core"]["foreground_fraction"]
            row["foreground_ratio_nb_over_baseline"]=f1/f0 if f0 else None
            # The historical merge logs expose seam/relative-area warnings, not ground truth.
            if not isfull:
                _,log=draft.patch(base,local,r)
                row["existing_merge_preview"]=log
            if output is not None:
                box=(l-x,t-y,rr-x,bb-y)
                pans=[panel(da[sl],None,"DNA",box),panel(ma[sl],None,"Marker",box) if ma is not None else panel(da[sl],None,"DNA (no marker)",box),
                      panel(da[sl],base[sl],"Classical",box),panel(da[sl],local,"NB / image generator",box)]
                sheet(pans).save(output/f"{r['id']}_compare.png")
        summary["routes"].append(row)
    return summary

def prepare(run):
    dest=run/'visual_review'
    draft.require(not dest.exists(),"Review already prepared; preserve existing review and use a separate run")
    # Validate before creating the output directory.
    plan=source_plan(run)
    dest.mkdir();plan=source_plan(run,dest)
    draft.write_json(dest/'review_inputs.json',plan)
    draft.write_json(dest/'advice_template.json',{"review_input_sha256":draft.sha(dest/'review_inputs.json'),
        "regions":[{"id":r['id'],"direction":"insufficient_evidence" if r['status']!="compare" else "uncertain",
                    "difference":"","evidence":"","reproducibility_tradeoff":""} for r in plan['routes']],
        "whole_plane":{"direction":"uncertain","reason":"","suggested_classical_change":""}})
    print(f"Advisory panels: {dest}; no candidate labels modified")

REGION={"favor_classical","favor_nb","reconsider_both","uncertain","insufficient_evidence"}
GLOBAL={"keep_classical","recalibrate_classical","prefer_full_nb","keep_hybrid","uncertain"}
def validate(run,advice_path):
    dest=run/'visual_review';p=dest/'review_inputs.json'; expected=draft.load_json(p)
    draft.require(expected==source_plan(run),"Source or candidate changed since review preparation")
    a=draft.load_json(advice_path)
    draft.require(a['review_input_sha256']==draft.sha(p),"Review input SHA mismatch")
    ids=[r['id'] for r in expected['routes']];regions=a['regions']
    draft.require(len(regions)==len(ids) and sorted(r['id'] for r in regions)==sorted(ids),"Review must address each region once")
    for r in regions:
        draft.require(r['direction'] in REGION,"Unknown regional direction")
        for k in ('difference','evidence','reproducibility_tradeoff'):
            draft.require(isinstance(r[k],str) and 0<len(r[k].strip())<=3000,"Reasoned text required: "+k)
        status=next(x['status'] for x in expected['routes'] if x['id']==r['id'])
        draft.require(status=='compare' or r['direction']=='insufficient_evidence',"Missing crop cannot support a preference")
    g=a['whole_plane'];draft.require(g['direction'] in GLOBAL,"Unknown global direction")
    for k in ('reason','suggested_classical_change'):
        draft.require(isinstance(g[k],str) and 0<len(g[k].strip())<=3000,"Whole-plane rationale required")
    output=dest/'advice_validated.json';draft.require(not output.exists(),"Advice already saved")
    draft.write_json(output,{"status":"advisory only; not an approval or merge instruction","advice":a})
    print(f"Saved advisory {output}; no masks or baseline changed")
def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='cmd',required=True)
    a=s.add_parser('prepare');a.add_argument('run',type=Path)
    a=s.add_parser('validate');a.add_argument('run',type=Path);a.add_argument('advice',type=Path)
    a=p.parse_args()
    if a.cmd=='prepare':prepare(a.run)
    else:validate(a.run,a.advice)
if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,OSError,TypeError) as e:
        print("STOP:",e,file=sys.stderr);sys.exit(2)
