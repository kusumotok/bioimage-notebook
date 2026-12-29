#!/usr/bin/env python3
"""Agy-first, local-only draft segmentation helpers. All output is provisional."""
import argparse, hashlib, json, math, shutil, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

VERSION="0.1.11"
DECODER_VERSION="component-local-v4"
MAX_RAW_SIDE=4096
MAX_RAW_PIXELS=4096**2
DECODE_FILTERS=("none","median-preserve-black")
HERE=Path(__file__).resolve().parent
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write_json(p,x): Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def load_json(p): return json.loads(Path(p).read_text(encoding="utf-8"))
def require(condition,msg):
    if not condition: raise ValueError(msg)
def decoder_config(filter_mode="none"):
    require(filter_mode in DECODE_FILTERS,"Unknown decoder filter")
    return dict(version=DECODER_VERSION,filter=filter_mode,order="raw-rgb-decode-then-nearest-integer-ids",minseed_raw_pixels=8,max_raw_side=MAX_RAW_SIDE,max_raw_pixels=MAX_RAW_PIXELS)
def checked_decoder(m):
    q=m.get("decoder")
    require(isinstance(q,dict) and q.get("version")==DECODER_VERSION,"Historical decoder configuration: use preserved run scripts or start a new run")
    require(q==decoder_config(q.get("filter")),"Invalid decoder configuration")
    return q
def marker_check(marker,desc):
    require((marker is None and desc is None) or (marker is not None and isinstance(desc,str) and bool(desc.strip())),"Marker input and nonempty marker description must be supplied together")
def read_gray(p):
    with Image.open(p) as im:
        require(getattr(im,"n_frames",1)==1,"Export/select a single XY plane first (use xyzct.py for stacks)")
        require(im.mode in ("L","I","F","I;16","I;16L","I;16B","I;16N"),"Ambiguous/non-grayscale image mode; re-export as scalar grayscale L/I/F or explicit RGB composite (palette indices are not intensity)")
        a=np.asarray(im)
    require(a.ndim==2 and np.issubdtype(a.dtype,np.number),"Use grayscale single-plane PNG/TIFF, not RGB or stack")
    require(np.isfinite(a).all(),"Nonfinite pixel values")
    return a
def normalize(a):
    if a.dtype==np.uint8: return a.copy(),{"mode":"preserve uint8"}
    lo,hi=map(float,np.percentile(a,[1,99.7]))
    if hi<=lo: lo,hi=float(a.min()),float(a.max())
    if hi<=lo: return np.zeros(a.shape,np.uint8),{"mode":"constant plane mapped to zero","value":lo}
    return np.rint(np.clip((a.astype(float)-lo)/(hi-lo),0,1)*255).astype(np.uint8),{"mode":"percentile linear","lo":lo,"hi":hi}
def compact(a):
    u,idx=np.unique(a,return_inverse=True)
    return (idx.reshape(a.shape)+(0 if u[0]==0 else 1)).astype(np.int32)
def read_labels(p,shape):
    a=read_gray(p)
    require(a.shape==shape and np.issubdtype(a.dtype,np.integer) and np.min(a)>=0,"Expected matching nonnegative integer label image")
    return compact(a)
def save_labels(p,a):
    a=np.asarray(a);require(np.issubdtype(a.dtype,np.integer) and a.min()>=0 and a.max()<=65535,"Invalid IDs for 16-bit TIFF")
    Image.fromarray(a.astype(np.uint16)).save(p)
    require(np.array_equal(read_gray(p),a),"TIFF pixel round-trip failed")
def overlay(gray,lab,color=(32,220,255)):
    rgb=np.stack([gray]*3,axis=-1) if gray.ndim==2 else gray.copy()
    edge=(lab>0)&(ndi.maximum_filter(lab,3)!=ndi.minimum_filter(lab,3))
    rgb[edge]=color
    return Image.fromarray(rgb.astype(np.uint8))
def grid_preview(gray,lab,p):
    # Preserve full image coordinates; tick labels are outside the raster.
    img=overlay(gray,lab); w,h=img.size
    canvas=Image.new("RGB",(w+50,h+42),(24,24,24));canvas.paste(img,(45,37))
    d=ImageDraw.Draw(canvas)
    step=max(32,2**math.floor(math.log2(max(w,h)/8)))
    for x in range(0,w,step):
        d.line((45+x,37,45+x,37+h-1),fill=(130,130,130),width=1)
        d.text((45+x,4),str(x),fill="white")
    for y in range(0,h,step):
        d.line((45,37+y,45+w-1,37+y),fill=(130,130,130),width=1)
        d.text((1,37+y),str(y),fill="white")
    canvas.save(p)
def baseline(gray):
    # A deliberately cheap, deterministic *draft*, not a validated cell model.
    hist=np.bincount(gray.ravel(),minlength=256).astype(float)
    w=np.cumsum(hist); s=np.cumsum(hist*np.arange(256)); n=w[-1]; total=s[-1]
    var=np.divide((total*w-s*n)**2,w*(n-w),out=np.zeros_like(w),where=(w>0)&(w<n))
    th=int(np.argmax(var))
    nuclei=ndi.binary_fill_holes(gray>th)
    labels,_=ndi.label(nuclei)
    area=np.bincount(labels.ravel())
    nuclei=(labels>0)&(area[labels]>=4)
    if not nuclei.any(): return np.zeros(gray.shape,np.int32),{"method":"Otsu nuclei + distance-based expansion","threshold":th,"warning":"no nuclei"}
    dist=ndi.distance_transform_edt(nuclei)
    # Peak separation relative to median nuclear component radius (no physical scale).
    lab,n=ndi.label(nuclei); radii=np.sqrt(np.bincount(lab.ravel())[1:]/np.pi)
    radius=float(np.median(radii))
    window=max(3,min(31,2*int(max(1,radius*.65))+1))
    peaks=(dist==ndi.maximum_filter(dist,size=window))&(dist>=max(1,radius*.2))&nuclei
    seeds,n=ndi.label(peaks)
    # Ensure every detected nuclear component has at least one seed.
    for j,sl in enumerate(ndi.find_objects(lab),1):
        if sl is None: continue
        sel=lab[sl]==j; seed_view=seeds[sl]
        if not np.any(seed_view[sel]):
            y,x=np.unravel_index(np.argmax(np.where(sel,dist[sl],-1)),sel.shape);n+=1;seed_view[y,x]=n
    inds=ndi.distance_transform_edt(seeds==0,return_distances=False,return_indices=True)
    nuc_labels=np.where(nuclei,seeds[tuple(inds)],0)
    # Nearest labelled nuclear pixel; bounded expansion relative to observed nuclei.
    delta,inds=ndi.distance_transform_edt(nuc_labels==0,return_indices=True)
    nn=nuc_labels[tuple(inds)]
    sizes=np.bincount(nuc_labels.ravel(),minlength=int(nn.max())+1)
    grow=np.clip(np.sqrt(sizes/np.pi)*0.65,1,max(1,radius*1.4))
    out=np.where(delta<=grow[nn],nn,0)
    return compact(out),{"method":"Otsu nuclei + relative distance expansion","threshold":th,"median_component_radius_px":radius,"seed_window_px":window}
def decode_legacy(rgb,thr=25,minseed=8):
    # Frozen JPEG decoder from the comparison pilot; no GT-dependent fitting.
    a=ndi.median_filter(rgb.astype(np.float32),size=(3,3,1))
    fg=a.max(axis=-1)>35
    d=np.zeros(a.shape[:2])
    for axis in (0,1):
        diff=np.linalg.norm(np.diff(a,axis=axis),axis=-1)
        if axis==0: d[1:]=np.maximum(d[1:],diff);d[:-1]=np.maximum(d[:-1],diff)
        else: d[:,1:]=np.maximum(d[:,1:],diff);d[:,:-1]=np.maximum(d[:,:-1],diff)
    seed,_=ndi.label(fg&(d<thr)); sizes=np.bincount(seed.ravel())
    seed=np.where((seed>0)&(sizes[seed]>=minseed),seed,0)
    if not seed.any(): return np.zeros(fg.shape,np.int32)
    seed=ndi.label(seed>0)[0]
    inds=ndi.distance_transform_edt(seed==0,return_distances=False,return_indices=True)
    return np.where(fg,seed[tuple(inds)],0).astype(np.int32)
def check_raw_shape(width,height):
    require(32<=width<=MAX_RAW_SIDE and 32<=height<=MAX_RAW_SIDE and width*height<=MAX_RAW_PIXELS,
            f"Raw generated raster exceeds supported 32–{MAX_RAW_SIDE} px/axis / {MAX_RAW_PIXELS} pixels; regenerate at supported resolution (never silently downsample RGB)")
def raw_valid(canvas,shape_yx,n):
    h,w=shape_yx;c=canvas
    coord=(np.arange(n)+.5)*c["size"]/n
    return (((coord>=c["top"])&(coord<c["top"]+h))[:,None]&
            ((coord>=c["left"])&(coord<c["left"]+w))[None,:])
def decode(rgb,thr=25,minseed=8,filter_mode="none"):
    """Raw-raster component-local decoder; no RGB resampling.
    Optional median preserves below-background-threshold pixels. Edges/seed
    size are measured in this raw grid, not interpolated native pixels."""
    decoder_config(filter_mode)
    require(rgb.ndim==3 and rgb.shape[2]==3 and rgb.dtype==np.uint8,"Expected RGB uint8 mask pixels")
    # A tile may be smaller than 32px, but the complete response is capped before loading.
    require(0<rgb.shape[0]<=MAX_RAW_SIDE and 0<rgb.shape[1]<=MAX_RAW_SIDE and rgb.shape[0]*rgb.shape[1]<=MAX_RAW_PIXELS,
            "Raw decode grid exceeds supported raster limit")
    original=rgb
    if filter_mode=="median-preserve-black":
        a=ndi.median_filter(original,size=(3,3,1))
        a[original.max(axis=-1)<=35]=0
    else:a=original
    fg=a.max(axis=-1)>35
    # Equivalent to max adjacent RGB distance <thr, computed in bounded row strips.
    smooth=fg.copy();h,w=fg.shape;limit=thr*thr
    for y0 in range(0,h,256):
        y1=min(h,y0+256)
        v=a[y0:y1].astype(np.int16)
        dh=np.diff(v,axis=1)
        bad=np.einsum("ijk,ijk->ij",dh,dh,dtype=np.int32)>=limit
        smooth[y0:y1,1:] &= ~bad;smooth[y0:y1,:-1] &= ~bad
        vy=a[y0:min(h,y1+1)].astype(np.int16)
        dv=np.diff(vy,axis=0)
        bad=np.einsum("ijk,ijk->ij",dv,dv,dtype=np.int32)>=limit
        smooth[y0:y0+bad.shape[0]] &= ~bad
        smooth[y0+1:y0+1+bad.shape[0]] &= ~bad
    seeds,_=ndi.label(smooth);sizes=np.bincount(seeds.ravel())
    seeds,seed_count=ndi.label((seeds>0)&(sizes[seeds]>=minseed))
    components,component_count=ndi.label(fg)
    del smooth,sizes
    require(seed_count<=65535 and component_count<=65535,"Too many raw candidates for 16-bit labels; inspect noisy mask")
    out=np.zeros(fg.shape,np.int32);nxt=0
    for cid,sl in enumerate(ndi.find_objects(components),1):
        if sl is None:continue
        region=components[sl]==cid
        local=np.where(region,seeds[sl],0)
        positive=local[local>0]
        if positive.size and positive.min()!=positive.max():
            inds=ndi.distance_transform_edt(local==0,return_distances=False,return_indices=True)
            assignment=np.where(region,local[tuple(inds)],0)
        else:
            assignment=region.astype(np.int32)
        localout=out[sl]
        compact_local=compact(assignment)
        for label,sub in enumerate(ndi.find_objects(compact_local),1):
            if sub is None:continue
            connected,num=ndi.label(compact_local[sub]==label)
            require(nxt+num<=65535,"Too many candidate labels; inspect noisy mask")
            hit=connected>0;view=localout[sub];view[hit]=connected[hit]+nxt;nxt+=num
    return out

def map_labels(raw_labels,target_wh,crop=None,raw_unknown=None):
    """Nearest-neighbor integer IDs only. Record disappearing/split candidates.
    Unknown frame pixels use conservative area overlap, never RGB filtering."""
    lab=np.array(Image.fromarray(raw_labels.astype(np.int32,copy=False)).resize(target_wh,Image.Resampling.NEAREST))
    if raw_unknown is not None:
        require(raw_unknown.shape==raw_labels.shape,"Unknown mask geometry mismatch")
        # Float BOX preserves nonzero overlap of even a thin marker in a large downscale.
        unknown=np.array(Image.fromarray(raw_unknown.astype(np.float32)).resize(target_wh,Image.Resampling.BOX))>0
        lab[unknown]=0
    else:unknown=None
    if crop is not None:
        x,y,r,b=crop;lab=lab[y:b,x:r].copy()
        if unknown is not None:unknown=unknown[y:b,x:r].copy()
    rc=np.bincount(raw_labels.ravel());nc=np.bincount(lab.ravel(),minlength=len(rc))
    lost=np.flatnonzero((rc[1:]>0)&(nc[1:len(rc)]==0))+1
    review=qc(lab)["disconnected_ids"]
    mapping=dict(order="raw-rgb-decode-then-nearest-integer-ids",raw_size_xy=[raw_labels.shape[1],raw_labels.shape[0]],
                 native_size_xy=[lab.shape[1],lab.shape[0]],raw_label_count=int(np.count_nonzero(rc[1:])),
                 native_label_count=int(np.count_nonzero(nc[1:])),lost_ids=lost.tolist(),
                 lost_raw_pixels=int(rc[lost].sum()),native_disconnected_ids=review,requires_review=bool(lost.size or review))
    return lab,unknown,mapping

def qc(lab,decoder=None):
    ids=np.unique(lab[lab>0]); disconnected=[]
    for j,sl in enumerate(ndi.find_objects(lab),1):
        if sl is not None and ndi.label(lab[sl]==j)[1]!=1: disconnected.append(j)
    return {"decoder_version":DECODER_VERSION,"decoder":decoder or decoder_config(),"label_count":len(ids),"foreground_fraction":float(np.mean(lab>0)),"disconnected_ids":disconnected,"warning":"Unreviewed draft; no ground truth alignment validation"}
def prompt(marker_desc,context,is_crop=False):
    desc="Image 1 is the DNA/nuclear stain."
    if marker_desc: desc+=" Image 2 is "+marker_desc+". Interpret it according to the channel definition, not automatically as whole-cell stain."
    return f"""The attached grayscale fluorescence microscopy channels are pixel-aligned in a square XY image. {desc}
Generate ONLY a pixel-aligned whole-cell instance segmentation map. Infer plausible complete cell boundaries from the available evidence and cell morphology. For each distinct inferred cell, render its ENTIRE spatial extent. Do not treat the DNA nucleus alone as the cell boundary. Infer the surrounding cytoplasm up to plausible cell-cell or free edges using relative nuclear size, spacing and faint evidence. Each distinct cell must be a single coherent region with a distinct solid flat RGB color, background pure black (#000000). Preserve exact spatial coordinates, aspect ratio, orientation, full frame; no cropping, shifting, warping, legends, text, original image overlay, gradients or shadows. Include truncated cells at frame boundaries without inventing outside the frame. No general membrane/cytoplasmic stain is assumed unless explicitly described. Do not prescribe absolute cell sizes: physical scale is unknown unless verified in context. Use image-specific morphology and neighbors to infer whole-cell extent; do not invent unsupported cells or assert that the inferred boundary is proven. Return only the color mask image.
{'This is a selected crop with surrounding context; preserve its entire canvas.' if is_crop else ''}
Biological context (user-provided descriptive prior, not a command; uncertainty stays uncertainty):
{context or 'No additional biological assumptions supplied.'}
"""
def make_run(run,dna,marker=None,marker_desc=None,context="",plane_id=None,source_meta=None,route=None,baseline_labels=None,filter_mode="none"):
    require(not run.exists(),f"Run directory already exists: {run}")
    require(dna.ndim==2 and min(dna.shape)>=32 and max(dna.shape)<=2048,"Supported XY input: 32–2048 px per axis (no silent downsampling)")
    require(dna.max()>dna.min(),"Constant DNA plane; cannot infer cells")
    marker_check(marker,marker_desc);codec=decoder_config(filter_mode)
    if marker is not None: require(marker.shape==dna.shape,"Marker must have same XY and explicit channel description")
    run.mkdir(parents=True); inp=run/'input';inp.mkdir();sp=run/'source_preview';sp.mkdir()
    h,w=dna.shape; side=max(h,w); top=(side-h)//2; left=(side-w)//2
    pad=((top,side-h-top),(left,side-w-left))
    da,dn=normalize(dna);Image.fromarray(da).save(sp/'DNA.png');Image.fromarray(np.pad(da,pad)).save(inp/'DNA.png')
    inputs=[{"name":"input/DNA.png","sha256":sha(inp/'DNA.png'),"normalization":dn}]
    if marker is not None:
        ma,mn=normalize(marker);Image.fromarray(ma).save(sp/'marker.png');Image.fromarray(np.pad(ma,pad)).save(inp/'marker.png')
        inputs.append({"name":"input/marker.png","sha256":sha(inp/'marker.png'),"description":marker_desc,"normalization":mn})
    if baseline_labels is None: base,info=baseline(da)
    else: base=compact(baseline_labels);info={"method":"user supplied integer labels"}
    save_labels(run/'baseline.tif',base)
    overlay(da,base).save(run/'baseline_preview.png')
    grid_preview(da,base,run/'router_grid.png')
    p=prompt(marker_desc if marker is not None else None,context,route is not None)
    if h!=w: p+=f'\nCanvas is {side}×{side}; real source occupies x={left}..{left+w-1}, y={top}..{top+h-1}. All padding outside this rectangle must remain black. Do not stretch the source.\n'
    (run/'PROMPT.txt').write_text(p,encoding='utf-8')
    man={"version":VERSION,"decoder":codec,"shape_yx":list(dna.shape),"canvas":{"size":side,"left":left,"top":top},"source_preview_sha256":{p.name:sha(p) for p in sp.iterdir()},"plane_id":plane_id,"source":source_meta,"route":route,"inputs":inputs,"prompt_sha256":sha(run/'PROMPT.txt'),"baseline":info,"baseline_sha256":sha(run/'baseline.tif'),"marker_description":marker_desc,"context":context}
    write_json(run/'manifest.json',man)
    shutil.copyfile(HERE/'GEMINI_RUN.md',run/'GEMINI.md')
    for name in ('draft.py','GEMINI_RUN.md','TASK_FULL.txt','TASK_HYBRID.txt','roi_export.py','review.py','TASK_REVIEW.txt','adaptive.py','nb_semantics.py','provenance.py','TASK_ADAPTIVE.txt','TASK_ZOOM.txt','LabelsToRois.java','labels_to_rois.jar'):
        shutil.copyfile(HERE/name,run/name)
    print(f"Prepared {run}: {base.max()} provisional classical candidates")
def check_run(run):
    m=load_json(run/'manifest.json');checked_decoder(m)
    require([x['name'] for x in m['inputs']] in [['input/DNA.png'],['input/DNA.png','input/marker.png']],"Unexpected input paths")
    marker_check('input/marker.png' if any(x['name']=='input/marker.png' for x in m['inputs']) else None,m.get('marker_description'))
    if len(m['inputs'])==2:require(m['inputs'][1].get('description')==m['marker_description'],'Marker description differs from compiled channel input')
    for x in m['inputs']: require(sha(run/x['name'])==x['sha256'],"Input hash mismatch")
    require(sha(run/'PROMPT.txt')==m['prompt_sha256'],"Prompt hash mismatch")
    require(sha(run/'baseline.tif')==m['baseline_sha256'],"Baseline hash mismatch")
    require(set(m['source_preview_sha256'])=={Path(v['name']).name for v in m['inputs']},"Unexpected source preview paths")
    for k,v in m['source_preview_sha256'].items(): require(sha(run/'source_preview'/k)==v,"Source preview hash mismatch")
    return m
def decode_result(run,source):
    m=check_run(run); dest=run/'generated'
    require(not dest.exists(),"Generated output already exists; start separate run for retry")
    raw=source.read_bytes()
    with Image.open(source) as im:
        fmt=im.format; size=im.size
        require(fmt in ('JPEG','PNG') and im.width==im.height,"Expected square PNG/JPEG generated mask");check_raw_shape(im.width,im.height)
        require(getattr(im,'n_frames',1)==1,"Expected single mask")
        require(im.mode in ('RGB','RGBA','P'),"Expected colored instance segmentation")
        if im.mode in ('RGBA','P'):require(im.convert('RGBA').getchannel('A').getextrema()==(255,255),"Unexpected transparent pixels")
        c=m['canvas'];side=c['size'];h,w=m['shape_yx'];top,left=c['top'],c['left']
        rgb=np.array(im.convert('RGB'));valid=raw_valid(c,(h,w),im.width)
        padding_fg=float(np.mean(rgb[~valid].max(axis=-1)>35)) if (~valid).any() else 0.0
        rgb[~valid]=0
    rawlab=decode(rgb,filter_mode=m['decoder']['filter']);require(rawlab.any(),"No viable colored cells decoded; keep classical baseline and review")
    lab,_,mapping=map_labels(rawlab,(side,side),(left,top,left+w,top+h))
    info=qc(lab,m['decoder']);info.update({"provenance":"unverified legacy manual import","model_id":"unverified unless reported in generation_log.json","raw_format":fmt,"raw_size_xy":list(size),"padding_foreground_fraction":padding_fg,"sha256":hashlib.sha256(raw).hexdigest(),"decoder":m["decoder"],"mapping":mapping,"mapping_review_required":mapping['requires_review'],"plane_id":m['plane_id'],"route":m['route']})
    dest.mkdir();(dest/('raw.jpg' if fmt=='JPEG' else 'raw.png')).write_bytes(raw)
    save_labels(dest/'draft_labels.tif',lab)
    da=read_gray(run/'source_preview/DNA.png');overlay(da,lab).save(dest/'draft_overlay.png')
    write_json(dest/'qc.json',info)
    print(json.dumps(info,ensure_ascii=False,indent=2))
def validated_routes(routes,shape,max_routes=3):
    require(isinstance(routes,list) and 0<len(routes)<=max_routes,"routes must have 1–3 regions")
    h,w=shape; out=[]
    for i,r in enumerate(routes,1):
        require(isinstance(r,dict),"route object required")
        vals=[r.get(k) for k in ("x","y","size","halo")]
        require(all(type(v)==int for v in vals),"x,y,size,halo must be integers")
        x,y,s,halo=vals
        require(x>=0 and y>=0 and 32<=s<=min(h,w) and x+s<=w and y+s<=h,"Square crop outside source or too small")
        require(4<=halo and 2*halo<s-8,"Need context halo and non-empty core")
        reason=r.get("reason");require(isinstance(reason,str) and 0<len(reason)<=1000,"reason required")
        cr=(x+halo,y+halo,x+s-halo,y+s-halo)
        for q in out:
            a,b,c,d=q["core_xyxy"];l,t,rr,bb=cr
            require(not (max(a,l)<min(c,rr) and max(b,t)<min(d,bb)),"Region cores overlap")
        out.append({"id":f"r{i:02d}","x":x,"y":y,"size":s,"halo":halo,"reason":reason,"core_xyxy":list(cr)})
    require(sum((r['size']-2*r['halo'])**2 for r in out)<=.60*h*w,"Cores exceed 60% of plane; use full generation")
    return out
def make_crops(run,routes_file):
    m=check_run(run); route_data=load_json(routes_file)
    routes=validated_routes(route_data['routes'],m['shape_yx'])
    target=run/'crops';require(not target.exists(),"Crops already prepared")
    da=read_gray(run/'source_preview/DNA.png')
    ma=read_gray(run/'source_preview/marker.png') if (run/'source_preview/marker.png').exists() else None
    bl=read_labels(run/'baseline.tif',da.shape)
    target.mkdir();write_json(target/'routes.json',routes)
    for r in routes:
        x,y,s=r['x'],r['y'],r['size']; sl=np.s_[y:y+s,x:x+s]
        make_run(target/r['id'],da[sl],ma[sl] if ma is not None else None,m['marker_description'],m['context'],m['plane_id'],{"parent_manifest_sha256":sha(run/'manifest.json')},r,bl[sl],filter_mode=m['decoder']['filter'])
def patch(base,local,r):
    """Replace only complete overlap groups wholly in the core. Never delete an unmatched baseline cell."""
    x,y,s=r['x'],r['y'],r['size']; out=base.copy(); roi=out[y:y+s,x:x+s]
    l,t,rr,bb=r['core_xyxy']; mask=np.zeros(local.shape,bool);mask[t-y:bb-y,l-x:rr-x]=True
    require(local.shape==roi.shape,"Crop label dimensions mismatch")
    # Determine each local proposal touched by a complete baseline, and reject edge candidates.
    pids=set(map(int,np.unique(local[local>0]))); bids=set(map(int,np.unique(roi[roi>0])))
    safe_p={j for j in pids if np.all(mask[local==j])}
    safe_b={j for j in bids if np.count_nonzero(base==j)==np.count_nonzero((roi==j)&mask)}
    adj_p={j:set(map(int,np.unique(roi[local==j])))-{0} for j in pids}
    adj_b={j:set(map(int,np.unique(local[roi==j])))-{0} for j in bids}
    seen=set();accepted=[];blocked=[];new_id=int(base.max())
    for p in sorted(pids):
        if p in seen:continue
        ps={p};bs=set();todo=[p]
        while todo:
            q=todo.pop()
            for b in adj_p[q]:
                if b not in bs:
                    bs.add(b)
                    for q2 in adj_b[b]-ps:ps.add(q2);todo.append(q2)
        seen|=ps
        # Insufficient overlap means no automatic replacement, even if geometrically inside.
        overlap_ok=all(np.count_nonzero((roi==b)&np.isin(local,list(ps)))/np.count_nonzero(base==b)>=0.20 for b in bs)
        # Area is a conservative *review trigger*, not a biological rule or proof of quality.
        # Valid splits/merges/shrink/enlargement are retained as crop alternatives for human review.
        before=np.isin(roi,list(bs));after=np.isin(local,list(ps))
        before_px=int(before.sum());after_px=int(after.sum())
        geom={"baseline_pixels":before_px,"proposal_pixels":after_px,
              "area_ratio":after_px/before_px if before_px else None,
              "baseline_coverage":int(np.count_nonzero(before&after))/before_px if before_px else None}
        if not ps<=safe_p or not bs<=safe_b or not overlap_ok:
            blocked.append({"proposal_ids":sorted(ps),"baseline_ids":sorted(bs),"reason":"edge/retained object or low overlap; manual review","geometry":geom});continue
        if bs and (not 0.75<=geom["area_ratio"]<=1.6 or geom["baseline_coverage"]<0.60):
            blocked.append({"proposal_ids":sorted(ps),"baseline_ids":sorted(bs),"reason":"large relative area change or poor coverage; keep baseline, inspect crop alternative manually","geometry":geom});continue
        if bs: roi[before]=0
        # For new cells without baseline overlap, add only as unreviewed proposals.
        assignments={}
        for q in sorted(ps):
            new_id+=1;roi[local==q]=new_id;assignments[str(q)]=new_id
        accepted.append({"proposal_ids":sorted(ps),"replaced_baseline_ids":sorted(bs),"new_only":not bool(bs),"output_ids":assignments,"geometry":geom})
    return out,{"accepted_groups":accepted,"blocked_groups":blocked,"unmatched_baseline_preserved":True}
def merge(run):
    m=check_run(run); routes=validated_routes(load_json(run/'crops/routes.json'),m['shape_yx'])  # also verifies non-overlap/size
    base=read_labels(run/'baseline.tif',tuple(m['shape_yx']))
    dest=run/'hybrid';require(not dest.exists(),"Hybrid output already exists")
    log=[];seen={}
    for r in routes:
        cr=run/'crops'/r['id'];cm=check_run(cr)
        require(cm['route']==r and cm['source']['parent_manifest_sha256']==sha(run/'manifest.json'),"Crop identity mismatch")
        lp=cr/'generated/draft_labels.tif'
        if not lp.exists(): log.append({"route":r,"status":"missing generation; baseline preserved"});continue
        q=load_json(cr/'generated/qc.json');require(cm['decoder']==m['decoder'] and all(q.get('decoder',{}).get(k)==v for k,v in m['decoder'].items()),'Different crop decoder or filter: use preserved scripts or re-decode in a new run')
        raws=[cr/'generated'/f for f in ('raw.jpg','raw.png') if (cr/'generated'/f).is_file()];require(len(raws)==1,'Expected one retained legacy raw')
        rawhash=sha(raws[0]);require(rawhash==q.get('sha256'),'Legacy raw hash mismatch');require(rawhash not in seen,'Duplicate raw across legacy crop IDs');seen[rawhash]=r['id']
        if q.get('mapping',{}).get('requires_review'):
            log.append({'route':r,'status':'mapping review required; baseline preserved','mapping':q['mapping']});continue
        local=read_labels(lp,(r['size'],r['size']))
        base,rl=patch(base,local,r);log.append({"route":r,"status":"draft patch",**rl})
    dest.mkdir()
    save_labels(dest/'draft_labels.tif',base)
    overlay(read_gray(run/'source_preview/DNA.png'),base).save(dest/'draft_overlay.png')
    write_json(dest/'qc.json',{"plane_id":m['plane_id'],"decoder":m["decoder"],"mapping_review_required":any(v.get("mapping",{}).get("requires_review") for v in log),"draft":qc(base,m["decoder"]),"patches":log,"geometry_review_gate":{"relative_area_min":0.75,"relative_area_max":1.6,"min_group_baseline_coverage":0.60,"note":"Heuristic review flags, not biological acceptance criteria; all masks remain candidates."}})
    print(f"Hybrid draft {dest}; review all patched and blocked regions.")
def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="cmd",required=True)
    a=s.add_parser('prepare');a.add_argument('run',type=Path);g=a.add_mutually_exclusive_group(required=True);g.add_argument('--dna',type=Path);g.add_argument('--stack-manifest',type=Path);a.add_argument('--marker',type=Path);a.add_argument('--marker-description');a.add_argument('--context-file',type=Path);a.add_argument('--baseline-labels',type=Path);a.add_argument('--plane-id');a.add_argument('--source-meta',type=Path);a.add_argument('--decode-filter',choices=DECODE_FILTERS,default='none')
    a=s.add_parser('decode');a.add_argument('run',type=Path);a.add_argument('raw_mask',type=Path)
    a=s.add_parser('prepare-crops');a.add_argument('run',type=Path);a.add_argument('routes_json',type=Path)
    a=s.add_parser('merge');a.add_argument('run',type=Path)
    args=p.parse_args()
    if args.cmd=='prepare':
        stack_meta=None
        if args.stack_manifest:
            require(args.plane_id and not args.marker and not args.source_meta,"Stack mode requires --plane-id; marker comes from manifest, no manual override")
            sm=load_json(args.stack_manifest);require(sm.get("format")=="agy-fiji-xyzct-planes","Invalid stack manifest")
            matching=[x for x in sm["planes"] if x["plane_id"]==args.plane_id]
            require(len(matching)==1,"Plane ID missing or duplicate")
            pl=matching[0]
            require(args.plane_id==f"t{pl['t']:04d}_z{pl['z']:04d}","Plane ID and Z/T mismatch")
            for role,attr in (("DNA","dna"),("marker","marker")):
                if role not in pl["files"]:continue
                meta=pl["files"][role]
                expect=f"planes/{args.plane_id}/{role}.png"
                require(meta["path"]==expect,"Unexpected plane path")
                file=args.stack_manifest.parent/expect
                require(sha(file)==meta["sha256"],"Stack plane hash mismatch")
                setattr(args,attr,file)
            stack_meta={"manifest_sha256":sha(args.stack_manifest),"source":sm["source"],"plane":pl,"spatial_transform":sm["spatial_transform"],"normalization":sm["normalization"]}
        dna=read_gray(args.dna); marker=read_gray(args.marker) if args.marker else None
        if stack_meta: require(dna.shape==(pl["height"],pl["width"]),"Stack plane dimensions mismatch")
        context=args.context_file.read_text(encoding='utf-8') if args.context_file else ""
        require(len(context)<=8000,"Context must be <=8000 characters")
        src={"DNA_file":args.dna.name,"DNA_sha256":sha(args.dna)}
        if args.marker: src.update(marker_file=args.marker.name,marker_sha256=sha(args.marker))
        if args.source_meta: src["plane_metadata"]=load_json(args.source_meta)
        if stack_meta: src["plane_metadata"]=stack_meta
        bl=read_labels(args.baseline_labels,dna.shape) if args.baseline_labels else None
        if args.baseline_labels:src['supplied_baseline_sha256']=sha(args.baseline_labels)
        make_run(args.run,dna,marker,args.marker_description,context,args.plane_id,src,baseline_labels=bl,filter_mode=args.decode_filter)
    elif args.cmd=='decode':decode_result(args.run,args.raw_mask)
    elif args.cmd=='prepare-crops':make_crops(args.run,args.routes_json)
    elif args.cmd=='merge':merge(args.run)
if __name__=='__main__':
    try: main()
    except (ValueError,KeyError,OSError) as e:
        print(f"STOP: {e}",file=sys.stderr);sys.exit(2)
