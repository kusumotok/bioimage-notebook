#!/usr/bin/env python3
"""NB-first square routing. LOCAL FILES ONLY: never invokes a model, sends data or authorizes a call."""
import argparse, hashlib, json, math, shutil, sys, tempfile
from contextlib import contextmanager
from pathlib import Path
import numpy as np
from scipy import ndimage as ndi
from PIL import Image,ImageDraw
import draft
import nb_semantics as nb
import provenance as prov
import uuid
R=draft.require
MAX_BOXES=3
RES=Image.Resampling
def sqbox(x,y,size,w,h):
    R(size<=min(w,h),"square cannot fit the native source")
    l=int(np.clip(round(x-size/2),0,w-size)); t=int(np.clip(round(y-size/2),0,h-size))
    return [l,t,l+size,t+size]
def intersects(a,b):
    return max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3])
def arr(p):return np.asarray(Image.open(p))
def stamp(files):return {p.name:draft.sha(p) for p in files}
@contextmanager
def newdir(dest):
    R(not dest.exists(),"Output already exists: "+str(dest))
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        t=Path(tmp)/'new';t.mkdir();yield t
        R(not dest.exists(),"Output already exists");t.rename(dest)
def js(p):return draft.load_json(p)
def write(p,x):draft.write_json(p,x)
def verify(folder,ledger):
    for name,h in ledger.items():
        R(Path(name).name==name and draft.sha(folder/name)==h,"Artifact identity mismatch: "+name)
def contour_prompt(m):
    if "notebook_task" in m:return nb.renderer(m)
    if m.get('format')=='nb-adaptive-projection-v1':
        import projection_adaptive as projection
        return projection.prompt(m)
    h,w=m['shape_yx'];c=m['canvas']
    return draft.prompt(m.get('marker_description'),m.get('context',''))+f"""
ADAPTIVE NB FIRST PASS. One single full-canvas cell instance mask, not two panels, not a heatmap. Draw each whole-cell region in a distinct flat solid color; use black for background. Reserve saturated MAGENTA (#FF00FF) solely for zoom-request square outlines: NEVER use pink, purple-magenta or near-magenta for any cell. No other markup, labels or text. Preserve relative morphology. {nb.xy_overview_text(m)}
First attempt a complete best-effort whole-cell mask EVERYWHERE. Only if the number of pixels available per cell at this field of view prevents separating or delineating cells and a native-image crop at higher effective resolution would plausibly help, overdraw a closed, axis-aligned, unfilled, bright magenta square around that region. The question is whether THIS NB view is sufficient; do not judge a classical segmentation. If adequate: ZERO squares. Missing biological stain, intrinsically invisible boundaries, or simple low confidence alone are NOT reasons to zoom. No per-cell scores. At most three disjoint squares, leave clear gaps between them, keep inside the real source, avoid cutting cells with the frame if practical. Square sides ideally 8–45% of canvas; stroke approximately 0.5% of output width, visibly continuous. These boxes are coordinates only: do NOT change labels or fill inside. Output just this single image."""
def source_manifest(run):
    m=js(run/'manifest.json');nb.verify(run,m);draft.checked_decoder(m)
    if m.get('format')=='nb-adaptive-projection-v1':
        import projection_adaptive as projection
        return projection.verify_manifest(run,m)
    if m.get('format')!='nb-adaptive-native-v1':return draft.check_run(run)
    h,w=m['shape_yx']; R(32<=min(h,w) and max(h,w)<=4096,'Native source exceeds 4096 px/axis')
    R(m['canvas']==dict(size=max(h,w),left=(max(h,w)-w)//2,top=(max(h,w)-h)//2),'Invalid native geometry')
    inp=m['inputs']; rgb=m.get('notebook_task',{}).get('body',{}).get('rgb_map')
    paths=[v['name'] for v in inp]
    R(paths==['input/composite.png'] if rgb else paths in (['input/DNA.png'],['input/DNA.png','input/marker.png']),'Bad input channel paths')
    draft.marker_check('input/marker.png' if 'input/marker.png' in paths else None,m.get('marker_description'))
    R(set(m['source_preview_sha256'])=={Path(v['name']).name for v in inp},'Native planes mismatch')
    verify(run/'source_preview',m['source_preview_sha256'])
    for v in inp:
        R(draft.sha(run/v['name'])==v['sha256'],'Overview input hash mismatch')
        with Image.open(run/v['name']) as im:R(im.size==(m['overview_side'],)*2,'Actual overview canvas mismatch')
    return m
def prepare(run,dna,marker,desc,context,overview,task=None,filter_mode='none'):
    """Adaptive native XY: preserve native pixels for refinement, cap first-pass overview only."""
    R(128<=overview<=2048,'Overview size must be 128–2048');draft.marker_check(marker,desc);codec=draft.decoder_config(filter_mode)
    def plane(path):
        with Image.open(path) as img:R(max(img.size)<=4096 and min(img.size)>=32,'Adaptive source: 32–4096 px/axis; choose native XY plane first')
        return draft.normalize(draft.read_gray(path))[0]
    rgb=task is not None and nb.checked(task,'xy').get('rgb_map')
    if rgb:
        R(not marker and not desc,'Separate marker and pre-rendered composite cannot be combined')
        with Image.open(dna) as image:
            R(max(image.size)<=4096 and min(image.size)>=32 and image.mode=='RGB' and getattr(image,'n_frames',1)==1,'--rgb-map requires a single native 8-bit RGB XY image, 32–4096 px/axis; no implicit conversion')
            da=np.array(image)
    else:da=plane(dna)
    if task is None:R(da.max()>da.min(),'Constant DNA plane')
    ma=plane(marker) if marker else None
    if marker:R(ma.shape==da.shape and desc,'Specify marker meaning and same XY')
    if task is not None:R(any(v.max()>v.min() for v in (da,ma) if v is not None),'No variation in selected channels')
    text=context.read_text(encoding='utf-8') if context else ''
    R(len(text)<=8000,'Context too long')
    h,w=da.shape[:2];side=max(h,w);l=(side-w)//2;t=(side-h)//2;target=min(side,overview)
    with newdir(run) as root:
        inp=root/'input';inp.mkdir();src=root/'source_preview';src.mkdir();files=[]
        for name,plane_ in [('composite.png' if rgb else 'DNA.png',da),('marker.png',ma)]:
            if plane_ is None:continue
            orig=Image.fromarray(plane_);orig.save(src/name);im=Image.new(orig.mode,(side,side));im.paste(orig,(l,t))
            im.resize((target,target),RES.BOX).save(inp/name);files.append(dict(name='input/'+name,sha256=draft.sha(inp/name)))
        m=dict(format='nb-adaptive-native-v1',decoder=codec,shape_yx=[h,w],canvas=dict(size=side,left=l,top=t),overview_side=target,
               inputs=files,source_preview_sha256=stamp(list(src.iterdir())),plane_id=None,route=None,marker_description=desc,context=text,
               source=({'composite_sha256':draft.sha(dna)} if rgb else {'DNA_sha256':draft.sha(dna),'marker_sha256':draft.sha(marker) if marker else None}))
        nb.enable(root,m,task)
        write(root/'manifest.json',m)
        for name in ('adaptive.py','draft.py','nb_semantics.py','provenance.py','TASK_ADAPTIVE.txt','TASK_ZOOM.txt','GEMINI_RUN.md','roi_export.py','LabelsToRois.java','labels_to_rois.jar'):
            shutil.copyfile(Path(__file__).parent/name,root/name)
        shutil.copyfile(root/'GEMINI_RUN.md',root/'GEMINI.md')
        nb.guide(root,m)
        init(root)
    print('Prepared NB-first source with no classical segmentation; native and overview sizes:',[w,h],target)
def init(run):
    m=source_manifest(run);R(m.get('route') is None,'Start at a complete XY plane, not a legacy crop')
    a=run/'adaptive'
    with newdir(a) as t:
        p=t/'PROMPT_FULL.txt';p.write_text(contour_prompt(m),encoding='utf-8')
        write(t/'request.json',dict(format='nb-full-plus-zoom-squares-v1',decoder=m['decoder'],request_id=uuid.uuid4().hex,parent_sha256=draft.sha(run/'manifest.json'),prompt_sha256=draft.sha(p),inputs=m['inputs'],max_full_calls=1,max_crop_calls=3,max_refinement_depth=1))
    print('Ready: use adaptive/PROMPT_FULL.txt and the parent input channels. No model call made.')
def check(run):
    m=source_manifest(run);a=run/'adaptive';q=js(a/'request.json')
    R(q.get('decoder')==m['decoder'],'Request decoder/filter mismatch')
    R(q['parent_sha256']==draft.sha(run/'manifest.json') and q['prompt_sha256']==draft.sha(a/'PROMPT_FULL.txt') and q['inputs']==m['inputs'],'Wrong adaptive request or inputs')
    return m,a
def loadraw(p):
    with Image.open(p) as im:
        R(im.format in ('PNG','JPEG') and im.width==im.height and getattr(im,'n_frames',1)==1,"Expected a square PNG/JPEG result");draft.check_raw_shape(im.width,im.height)
        R(im.mode in ('RGB','RGBA','P'),'Expected a color mask')
        if im.mode in ('RGBA','P'):
            R(im.convert('RGBA').getchannel('A').getextrema()==(255,255),'Transparent output not supported')
        return im.convert('RGB'),('.jpg' if im.format=='JPEG' else '.png')
def magenta(rgb):
    x=rgb.astype(np.int16);r,g,b=x[:,:,0],x[:,:,1],x[:,:,2]
    return (r>=163)&(b>=163)&(g<=115)&(r-g>=88)&(b-g>=88)
def has_raw_magenta(im):
    # Check every original response pixel in bounded strips, before any resampling.
    return any(magenta(np.asarray(im.crop((0,y,im.width,min(y+256,im.height))))).any() for y in range(0,im.height,256))
def detect(rgb):
    """Only classify hollow nearly square geometry. Unexplained magenta => stop, *not* erased."""
    mark=magenta(rgb);n=mark.shape[0]; issues=[];boxes=[]
    labels,num=ndi.label(mark,np.ones((3,3)))
    # Guard against scenery, text or dithered markers. No costly iteration through noisy images.
    if num>160:return [],['Too many disconnected reserved-color components; review raw image.'],np.zeros_like(mark)
    recognized=np.zeros_like(mark); unexplained=0
    for i,sl in enumerate(ndi.find_objects(labels),1):
        if sl is None:continue
        y,x=sl;t,l=y.start,x.start;b,r=y.stop,x.stop;w,h=r-l,b-t
        o=labels[sl]==i;area=int(o.sum())
        if area<3:unexplained+=area;continue
        band=max(2,int(math.ceil(min(w,h)*.11)))
        ring=np.zeros_like(o);ring[:band]=ring[-band:]=1;ring[:,:band]=ring[:,-band:]=1
        supported=min(o[:band].any(0).mean(),o[-band:].any(0).mean(),o[:,:band].any(1).mean(),o[:,-band:].any(1).mean())
        ok=(min(w,h)>=max(12,n*.035) and max(w,h)/min(w,h)<=1.18 and supported>=.83 and (o & ~ring).sum()<=.015*area and area/(w*h)<.47)
        if ok:
            boxes.append([l,t,r,b]);recognized[sl]|=o
        else:
            issues.append(f"Reserved color is not an unambiguous hollow square near detection XY ({l},{t}), span {w}x{h}.")
    if unexplained:issues.append(f"{unexplained} isolated reserved-color pixels; review rather than guessing.")
    if len(boxes)>MAX_BOXES:issues.append("More than three requested boxes.")
    return sorted(boxes,key=lambda b:(b[1],b[0])),issues,recognized
def mapbox(box,n,m):
    h,w=m['shape_yx'];c=m['canvas'];rat=c['size']/n
    l,t,r,b=box
    l,t=math.floor(l*rat)-c['left'],math.floor(t*rat)-c['top']
    r,b=math.ceil(r*rat)-c['left'],math.ceil(b*rat)-c['top']
    R(0<=l<r<=w and 0<=t<b<=h,"Square crosses padding or source edge")
    s=max(r-l,b-t);R(s<=min(h,w) and s<c['size']*.80,"Box too large for useful local magnification")
    center=((l+r)/2,(t+b)/2)
    # Include frame and a safety rim in the replacement core; surrounding source is input-only halo.
    core_size=min(min(h,w),s+2*max(3,int(math.ceil(c['size']*.005))))
    core=sqbox(*center,core_size,w,h)
    side=min(min(h,w),max(32,core_size+2*max(8,math.ceil(.18*core_size))))
    crop=sqbox(*center,side,w,h)
    R(all([crop[0]<=core[0]<=l,r<=core[2]<=crop[2],crop[1]<=core[1]<=t,b<=core[3]<=crop[3]]),"Box cannot be mapped with context")
    R(side<c['size'],"Crop would not magnify the source")
    return {"frame_xyxy":[l,t,r,b],"core_xyxy":core,"crop_xyxy":crop,"size":side,"effective_zoom":round(c['size']/side,3)}
def padding_mismatch(rgb,m):
    """Existing projection tolerance, shared by all padded XY full masks."""
    h,w=m['shape_yx']
    if h==w:return False
    n=rgb.shape[0]
    valid=draft.raw_valid(m['canvas'],(h,w),n)
    exterior=~ndi.binary_dilation(valid,iterations=max(2,math.ceil(n*.002)))
    return np.count_nonzero((rgb.max(axis=-1)>50)&exterior)>max(12,.001*n*n)

def scan(run,raw,receipt=None,allow_unverified=False):
    m,a=check(run);generation=prov.accept(run,m,a,raw,receipt,allow_unverified); h,w=m['shape_yx']; c=m['canvas'];im,ext=loadraw(raw);n=im.width
    det=np.array(im);boxes,issues,recognized=detect(det)
    if padding_mismatch(det,m):
        if m.get('format')=='nb-adaptive-projection-v1':
            issues.append("Projection-only output has substantial content in padding; possible reference montage or layout mismatch. Review raw.")
        else:
            issues.append("XY output has substantial content in padding; possible layout mismatch. Review raw.")
    routes=[]
    for b in boxes:
        try:
            route=mapbox(b,n,m)
            R(not any(intersects(route['core_xyxy'],r['core_xyxy']) for r in routes),"Overlapping expanded cores")
            routes.append(dict(id='r%02d'%(len(routes)+1),**route))
        except ValueError as e:issues.append(str(e))
    if sum((r['core_xyxy'][2]-r['core_xyxy'][0])**2 for r in routes)>.6*w*h:issues.append("Combined cores exceed 60% of plane")
    side=c['size'];l,t=c['left'],c['top']
    # Decode and classify reservation ink at original response raster.
    rgb=det;valid=draft.raw_valid(c,(h,w),n);rgb[~valid]=0
    with newdir(a/'full') as dest:
        rawp=dest/('raw'+ext);shutil.copyfile(raw,rawp);R(draft.sha(rawp)==generation['raw_sha256'],'Raw bytes changed during import')
        if 'composite.png' in m['source_preview_sha256']:
            with Image.open(run/'source_preview/composite.png') as preview_src:prev=preview_src.convert('RGB')
        else:
            prev=draft.overlay(draft.read_gray(run/'source_preview/DNA.png'),np.zeros((h,w),int))
        d=ImageDraw.Draw(prev)
        for r in routes:
            for key,col in [('crop_xyxy','cyan'),('core_xyxy','yellow'),('frame_xyxy','magenta')]:
                x1,y1,x2,y2=r[key];d.rectangle((x1,y1,x2-1,y2-1),outline=col,width=1)
            d.text(tuple(r['crop_xyxy'][:2]),r['id'],fill='white',stroke_width=1,stroke_fill='black')
        prev.save(dest/'route_preview.png')
        status='review_required' if issues else ('zoom_proposed' if routes else 'no_zoom_requested')
        files=[rawp,dest/'route_preview.png'];mapping=None
        if not issues:
            # Mark all overwritten band pixels as UNKNOWN, not real background. Dilation catches JPEG fringe.
            ink=ndi.binary_dilation(recognized,iterations=max(1,math.ceil(n*.0015))) if recognized.any() else recognized
            rgb[ink]=0;rawlab=draft.decode(rgb,filter_mode=m['decoder']['filter']);rawlab[ink]=0
            lab,u,mapping=draft.map_labels(rawlab,(side,side),(l,t,l+w,t+h),ink)
            if not lab.any():issues.append("No viable native cell instances decoded; inspect the raw mask and mapping QC.");status='review_required'
            # Retain even a completely lost candidate map as a review artifact.
            if rawlab.any():
                draft.save_labels(dest/'draft_labels.tif',lab);Image.fromarray(u.astype(np.uint8)*255).save(dest/'unresolved.png')
                display_overlay(run,m,lab).save(dest/'draft_overlay.png')
                files +=[dest/'draft_labels.tif',dest/'unresolved.png',dest/'draft_overlay.png']
        out=dict(provenance=generation,mapping=mapping,mapping_review_required=bool(mapping and mapping['requires_review']),decoder_version=draft.DECODER_VERSION,decoder=m['decoder'],status=status,issues=issues,routes=routes,raw_size=im.size,detector_size=n,detection_boxes=boxes,request_sha256=draft.sha(a/'request.json'),artifacts=stamp(files),note='Unmarked means no recognized request, not a calibrated guarantee. For review_required: no automatic routing/merge; keep original raw. Unknown frame pixels are NOT background.')
        write(dest/'plan.json',out)
    print(status,';',len(routes),'proposed;',issues,'; see adaptive/full/raw.* and route_preview.png; no calls made.')
    if mapping and mapping['requires_review']:print('Raw-to-native ID mapping requires review; see plan.json. Do not export automatically.')
    return out
def checked_plan(run):
    m,a=check(run);f=a/'full';j=js(f/'plan.json')
    R(j['request_sha256']==draft.sha(a/'request.json'),'Full result identity mismatch');verify(f,j['artifacts'])
    R(j.get('decoder_version')==draft.DECODER_VERSION and j.get('decoder')==m['decoder'],'Historical decoder plan: use preserved run scripts or re-decode in a new run')
    R(j['status'] in ['no_zoom_requested','zoom_proposed'],'Malformed/ambiguous full result: inspect raw; do not merge automatically')
    raws=[f/n for n in ('raw.jpg','raw.png') if (f/n).exists()]
    R(len(raws)==1,'Expected one full raw file');prov.verify_saved(run,m,a,f,j.get('provenance'));im,_=loadraw(raws[0]);n=im.width
    det=np.asarray(im);boxes,issues,_=detect(det)
    R(not padding_mismatch(det,m),'Projection output padding mismatch' if m.get('format')=='nb-adaptive-projection-v1' else 'XY output padding mismatch')
    expected=[dict(id='r%02d'%(i+1),**mapbox(b,n,m)) for i,b in enumerate(boxes)]
    R(not issues and len(expected)<=3 and expected==j['routes'] and j['detection_boxes']==boxes and j['detector_size']==n,'Derived full-image routing does not match raw output')
    R(all(not intersects(r['core_xyxy'],q['core_xyxy']) for i,r in enumerate(expected) for q in expected[i+1:]),'Overlapping cores')
    hh,ww=m['shape_yx'];R(sum((r['core_xyxy'][2]-r['core_xyxy'][0])**2 for r in expected)<=.6*hh*ww,'Over-budget native core area')
    return m,a,j
def display_overlay(run,m,labels):
    # Preserve RGB for precomposited XY review; retain the v016 overlay for other routes.
    if 'composite.png' in m['source_preview_sha256']:
        rgb=arr(run/'source_preview/composite.png').copy()
        rgb[(labels>0)&(ndi.maximum_filter(labels,3)!=ndi.minimum_filter(labels,3))]=(255,160,32)
        return Image.fromarray(rgb)
    return draft.overlay(draft.read_gray(run/'source_preview/DNA.png'),labels)
def start_crops(run,ids):
    m,a,j=checked_plan(run)
    R(0<len(ids)<=3 and len(set(ids))==len(ids) and set(ids)<=set(x['id'] for x in j['routes']),"Approve 1–3 distinct proposed IDs only")
    with newdir(a/'selected') as dest:
        for r in j['routes']:
            if r['id'] not in ids:continue
            child=dest/r['id'];child.mkdir();x,y,rr,b=r['crop_xyxy']
            if m.get('format')=='nb-adaptive-projection-v1':
                import projection_adaptive as projection
                files=projection.crop_files(run,child,m,r)
                p=child/'PROMPT_CROP.txt';p.write_text(projection.prompt(m,crop=True,route=r),encoding='utf-8')
            else:
                files=[]
                for name in m['source_preview_sha256']:
                    src=run/'source_preview'/name
                    if src.exists():
                        p=child/name
                        with Image.open(src) as im:im.crop((x,y,rr,b)).save(p)
                        files.append(p)
                if 'notebook_task' in m:
                    p=child/'PROMPT_CROP.txt';p.write_text(nb.renderer(m,r),encoding='utf-8')
                else:
                    p=child/'PROMPT_CROP.txt';p.write_text(draft.prompt(m.get('marker_description'),m.get('context',''),True)+f"""
    FINAL refinement of a selected region. Only the attached native-source crop channels define your output coordinates; the first is DNA. Its origin in the original {m['shape_yx'][1]} x {m['shape_yx'][0]} field is x={x}, y={y}; crop side={r['size']} native pixels. Consider the entire crop including its surrounding context halo. Infer the ENTIRE spatial extent of each whole cell relative to local nuclear size, spacing, density and the approved context above; do not just outline each DNA nucleus. No physical scale may be assumed. No pink/magenta, no square frames, no instructions to zoom further. Output only one geometrically registered cell-instance mask; no global image in the output.""",encoding='utf-8')
            files.append(p);write(child/'manifest.json',dict(route=r,decoder=m['decoder'],plan_sha256=draft.sha(a/'full/plan.json'),inputs_and_prompt=stamp(files)))
        write(dest/'selection.json',dict(approved_ids=ids,plan_sha256=draft.sha(a/'full/plan.json'),calls_budget=len(ids),max_depth=1))
    print('Prepared native crops:',ids,'; at most one approved call per ID; no call made.')
def selection(run):
    m,a,j=checked_plan(run);folder=a/'selected'
    if not folder.exists():return m,a,j,[]
    q=js(folder/'selection.json');ids=q['approved_ids'];rr={r['id']:r for r in j['routes']}
    R(q['plan_sha256']==draft.sha(a/'full/plan.json') and 1<=len(ids)<=3 and len(set(ids))==len(ids) and q['calls_budget']==len(ids) and set(ids)<=set(rr),'Selection mismatch')
    for k in ids:
        cr=folder/k;cj=js(cr/'manifest.json');R(cj.get('decoder')==m['decoder'],'Crop decoder/filter mismatch');R(cj['route']==rr[k] and cj['plan_sha256']==q['plan_sha256'],'Selected crop mismatch')
        verify(cr,cj['inputs_and_prompt'])
        x,y,right,bottom=rr[k]['crop_xyxy']
        if m.get('format')=='nb-adaptive-projection-v1':
            import projection_adaptive as projection
            projection.verify_crop(run,cr,m,rr[k])
        else:
            for name in m['source_preview_sha256']:
                with Image.open(run/'source_preview'/name) as im: original=np.asarray(im.crop((x,y,right,bottom)))
                R(np.array_equal(original,arr(cr/name)),'Crop no longer corresponds to original XY')
    return m,a,j,ids
def decode_crop(run,k,raw,receipt=None,allow_unverified=False):
    m,a,j,ids=selection(run);R(k in ids,'Crop has not been selected');cr=a/'selected'/k
    generation=prov.accept(run,m,a,raw,receipt,allow_unverified,k);prov.check_crops(run,m,a,ids,(k,generation['raw_sha256']))
    r=js(cr/'manifest.json')['route'];im,ext=loadraw(raw);n=r['size']
    R(not has_raw_magenta(im),'Reserved magenta in raw final crop before resize: hold, no further zoom')
    rgb=np.asarray(im)
    rawlab=draft.decode(rgb,filter_mode=m['decoder']['filter']);R(rawlab.any(),'Empty refined mask; keep parent draft and flag for review')
    lab,_,mapping=draft.map_labels(rawlab,(n,n))
    with newdir(cr/'decoded') as dest:
        rawp=dest/('raw'+ext);shutil.copyfile(raw,rawp);R(draft.sha(rawp)==generation['raw_sha256'],'Raw bytes changed during import')
        lp=dest/'draft_labels.tif';draft.save_labels(lp,lab)
        write(dest/'qc.json',dict(provenance=generation,mapping=mapping,mapping_review_required=mapping['requires_review'],decoder_version=draft.DECODER_VERSION,decoder=m['decoder'],crop_manifest_sha256=draft.sha(cr/'manifest.json'),artifacts=stamp([rawp,lp]),draft=draft.qc(lab,m['decoder'])))
    print('Refinement decoded:',k,'; no extra generation.')
    if mapping['requires_review']:print('Raw-to-native ID mapping requires review; crop will not be merged automatically.')
def merge_patch(base,unknown,loc,r):
    x,y,rr,bb=r['crop_xyxy'];l,t,right,bottom=r['core_xyxy'];roi=base[y:bb,x:rr];old=roi.copy()
    core=np.zeros(loc.shape,bool);core[t-y:bottom-y,l-x:right-x]=True
    # Protect any label that reaches outside core (including rest of original plane); propagate through overlap graph.
    bs=set(map(int,np.unique(old[core])))-{0};ps=set(map(int,np.unique(loc[core])))-{0}
    bc=np.bincount(base.ravel());inside=np.bincount(old[core],minlength=len(bc))
    blockb={i for i in bs if inside[i]!=bc[i]}
    support=np.bincount(old[core & (loc>0)],minlength=len(bc))
    weak={i for i in bs if support[i] and support[i]<.20*bc[i]}
    blockb.update(weak)
    blockp=set(map(int,np.unique(loc[~core])))-{0}
    pairs=np.unique(np.stack([old[core],loc[core]],axis=1),axis=0)
    edges=[(int(b),int(p)) for b,p in pairs if b and p]
    while True:
        n=len(blockb)+len(blockp)
        blockb.update(b for b,p in edges if p in blockp);blockp.update(p for b,p in edges if b in blockb)
        if len(blockb)+len(blockp)==n:break
    mapping={b for b,p in edges};safe_b=(bs-blockb)&mapping;safe_p=ps-blockp
    # Ratios of connected replacement groups avoid mistaking a split for multiple enlargements.
    pb={p:set() for p in safe_p};bp={b:set() for b in safe_b}
    for b,p in edges:
        if b in safe_b and p in safe_p:pb[p].add(b);bp[b].add(p)
    lc=np.bincount(loc.ravel());seen=set();warnings=[]
    for p0 in sorted(safe_p):
        if p0 in seen:continue
        stack=[p0];gp=set();gb=set()
        while stack:
            p=stack.pop()
            if p in gp:continue
            gp.add(p)
            for b in pb[p]-gb:gb.add(b);stack.extend(bp[b]-gp)
        seen.update(gp)
        if gb:
            ratio=sum(int(lc[p]) for p in gp)/sum(int(bc[b]) for b in gb)
            if not .65<=ratio<=1.7:warnings.append(dict(parent_ids=sorted(gb),local_ids=sorted(gp),area_ratio=round(ratio,4)))
    # A cell missing completely from the crop is uncertain rather than silently deleted.
    retained=bs-safe_b; retainedmask=np.isin(old,list(retained)); blockedlocal=np.isin(loc,list(blockp))
    nxt=int(base.max());roi[np.isin(old,list(safe_b))&core]=0
    for p in sorted(safe_p):
        sel=(loc==p)&core;R(not (sel&retainedmask).any(),"Retained-label collision")
        nxt+=1;R(nxt<=65535,"16-bit label limit");roi[sel]=nxt
    u=unknown[y:bb,x:rr];orig_unknown=int(u[core].sum())
    # A clean crop explicitly supplies even background in reconciled areas; ambiguous seams stay unknown.
    # If a parent label simply ends at the box stroke and has no new match, also protect adjacent unknowns.
    protect=ndi.binary_dilation(retainedmask|blockedlocal,iterations=2)
    u[core&~protect]=False
    return dict(low_overlap_parent_ids=sorted(weak),large_area_change_review=warnings,replaced_parent_ids=sorted(safe_b),adopted_local_ids=sorted(safe_p),retained_parent_ids=sorted(retained),edge_blocked_local_ids=sorted(ps&blockp),unknown_before=orig_unknown,unknown_after=int(u[core].sum()))
def merge(run):
    m,a,j,ids=selection(run);prov.check_crops(run,m,a,ids);base=draft.read_gray(a/'full/draft_labels.tif').astype(np.int32)
    orig=base.copy();u=arr(a/'full/unresolved.png')>0;unknown0=u.copy()
    log=[]; touched=np.zeros_like(u)
    for r in j['routes']:
        k=r['id'];cr=a/'selected'/k;d=cr/'decoded'
        if k not in ids or not d.exists():
            log.append(dict(id=k,status='not selected' if k not in ids else 'missing refinement',unresolved_frame='retained'));continue
        cj=js(d/'qc.json');R(cj['crop_manifest_sha256']==draft.sha(cr/'manifest.json'),'Decoded crop identity mismatch');verify(d,cj['artifacts'])
        lab=draft.read_gray(d/'draft_labels.tif');R(lab.shape==(r['size'],r['size']),'Refined size mismatch')
        if cj.get('mapping',{}).get('requires_review'):
            log.append(dict(id=k,status='mapping review required; parent retained',mapping=cj['mapping']));continue
        info=merge_patch(base,u,lab,r);l,t,rr,b=r['core_xyxy'];touched[t:b,l:rr]=True
        log.append(dict(id=k,status='review draft',generation_provenance=cj.get('provenance',{}).get('status','provenance_unverified'),**info))
    R(np.array_equal(base[~touched],orig[~touched]) and np.array_equal(u[~touched],unknown0[~touched]),'Outside-core change')
    with newdir(a/'result') as d:
        draft.save_labels(d/'draft_labels.tif',base);Image.fromarray(u.astype(np.uint8)*255).save(d/'unresolved.png')
        img=np.array(display_overlay(run,m,base));img[u]=(255,0,255);Image.fromarray(img).save(d/'draft_overlay.png')
        write(d/'qc.json',dict(provisional=True,mapping=j.get('mapping'),mapping_review_required=bool(j.get('mapping_review_required') or any(v.get('mapping',{}).get('requires_review') for v in log)),decoder_version=draft.DECODER_VERSION,decoder=m['decoder'],draft=draft.qc(base,m['decoder']),provenance=j.get('provenance'),base='full NB mask; never classical',plan_sha256=draft.sha(a/'full/plan.json'),unresolved_pixels=int(u.sum()),routes=log,artifacts=stamp([d/'draft_labels.tif',d/'unresolved.png']),coordinate_scope='projected XY only; no physical Z' if m.get('format')=='nb-adaptive-projection-v1' else 'single plane XY',note='Unresolved pixels are not measured background. Inspect seams, splits, merges, lost islands and failed crops. No automatic measurement.'))
    print('Draft: adaptive/result; unresolved frame pixels:',int(u.sum()),'; compare overlays before ROI use.')
def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='cmd',required=True)
    q=s.add_parser('prepare');q.add_argument('run',type=Path);q.add_argument('--dna',type=Path,required=True);q.add_argument('--marker',type=Path);q.add_argument('--marker-description');q.add_argument('--context-file',type=Path);q.add_argument('--overview-size',type=int,default=1024);q.add_argument('--decode-filter',choices=draft.DECODE_FILTERS,default='none')
    for name in ('init','scan','select','decode-crop','merge','receipt-spec'):
        q=s.add_parser(name);q.add_argument('run',type=Path)
        if name=='select':q.add_argument('--approve',nargs='+',required=True)
        if name=='decode-crop':q.add_argument('id')
        if name in ('scan','decode-crop'):
            q.add_argument('raw',type=Path);q.add_argument('--receipt',type=Path);q.add_argument('--allow-unverified',action='store_true')
        if name=='receipt-spec':q.add_argument('--route')
    q=p.parse_args()
    if q.cmd=='prepare':prepare(q.run,q.dna,q.marker,q.marker_description,q.context_file,q.overview_size,filter_mode=q.decode_filter)
    elif q.cmd=='init':init(q.run)
    elif q.cmd=='scan':
        j=scan(q.run,q.raw,q.receipt,q.allow_unverified)
        if j['status']=='review_required':sys.exit(3)
    elif q.cmd=='select':start_crops(q.run,q.approve)
    elif q.cmd=='decode-crop':decode_crop(q.run,q.id,q.raw,q.receipt,q.allow_unverified)
    elif q.cmd=='receipt-spec':
        m,a=check(q.run)
        if q.route:
            _,_,_,ids=selection(q.run);R(q.route in ids,'Crop not approved')
        print(json.dumps(prov.expected(q.run,m,a,q.route),indent=2))
    else:merge(q.run)
if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,OSError,TypeError) as e:print('STOP:',e,file=sys.stderr);sys.exit(2)
