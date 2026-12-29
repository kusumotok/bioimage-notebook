#!/usr/bin/env python3
"""Notebook-driven microscopy mask drafting. No model calls, installs or network."""
import argparse, datetime, hashlib, json, re, sys, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'engine'))
import nb_semantics as nb
SLUG=r'[a-z0-9]+(?:-[a-z0-9]+)*'
VERSION=r'(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pick(key):
    if not re.fullmatch(SLUG+'(?:@'+VERSION+')?',key):raise ValueError('Expected subskill ID or ID@version')
    slug,_,v=key.partition('@');base=ROOT/'subskills'/slug
    if not v:v=(base/'CURRENT').read_text().strip()
    if not re.fullmatch(VERSION,v):raise ValueError('Invalid CURRENT version')
    p=base/(v+'.json');j=json.loads(p.read_text(encoding='utf-8'))
    if j['id']!=slug or j['version']!=v or j['status'] not in ['seed','provisional','approved']:raise ValueError('Profile metadata mismatch')
    nb.norm(j['target'])
    for c in j['cues']:
        if not re.fullmatch(SLUG,c['id']) or c['status'] not in ('provisional','approved'):raise ValueError('Invalid cue')
        for k in ('text','applies_when','exclude_when','evidence'):nb.norm(c[k])
        if not (base/c['evidence']).resolve().is_relative_to(base.resolve()) or not (base/c['evidence']).is_file():raise ValueError('Missing local evidence')
    if len(set(c['id'] for c in j['cues']))!=len(j['cues']):raise ValueError('Duplicate cue')
    return j,p
def task(q):
    cues=[];profile=None
    if q.profile:
        j,p=pick(q.profile);target=j['target']
        requested=q.cue;available={c['id']:c for c in j['cues']}
        if len(set(requested))!=len(requested) or not set(requested)<=set(available):raise ValueError('Unknown/duplicate cue')
        for k in requested:
            c=available[k];cues.append({**c,'evidence_sha256':sha(p.parent/c['evidence'])})
        profile=dict(id=j['id'],version=j['version'],status=j['status'],sha256=sha(p))
    else:
        if q.cue:raise ValueError('Select a profile before selecting a scoped cue')
        target=nb.norm(q.target)
    note=q.note or ''
    if note:nb.norm(note)
    rgb=None
    if getattr(q,'rgb_map',None):
        if q.marker or q.marker_description:raise ValueError('Precomposited XY takes one RGB image; separate marker is a different input mode')
        if q.channel_name!='primary intensity channel (identity unspecified)':raise ValueError('--rgb-map supplies all display identities; do not combine with --channel-name')
        rgb={}
        for item in q.rgb_map:
            k,sep,v=item.partition('=')
            if not sep or k not in ('R','G','B') or k in rgb:raise ValueError('Use three unique labels R=... G=... B=...; state unknown or unused explicitly')
            rgb[k]=nb.norm(v,100)
            if any(ord(x)<32 for x in rgb[k]):raise ValueError('Single-line channel label required')
    return nb.stamp(dict(**({'rgb_map':rgb} if rgb else {}),schema=1,mode=q.mode,target=target,channel_1=q.channel_name,subskill=profile,cues=cues,note=note,created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat()))
def cli():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='mode',required=True)
    listing=s.add_parser('list',help='List optional subskills and candidate cues');listing.add_argument('--index',action='store_true',help='Only IDs and CURRENT versions; do not load cards or evidence')
    for mode in ('xy','projection','slices','volume'):
        c=s.add_parser(mode);c.add_argument('run',type=Path)
        u=c.add_mutually_exclusive_group(required=True);u.add_argument('--profile');u.add_argument('--target')
        c.add_argument('--decode-filter',choices=('none','median-preserve-black'),default='none');c.add_argument('--cue',action='append',default=[]);c.add_argument('--note');c.add_argument('--channel-name',default='primary intensity channel (identity unspecified)')
        if mode=='xy':
            c.add_argument('--image',type=Path,required=True);c.add_argument('--rgb-map',nargs=3,metavar=('R=…','G=…','B=…'),help='Already rendered additive RGB; give actual display identities for this image (unused or unknown where appropriate)');c.add_argument('--marker',type=Path);c.add_argument('--marker-description');c.add_argument('--overview-size',type=int,default=1024)
        elif mode in ('projection','slices'):
            c.add_argument('--export',type=Path,required=True);c.add_argument('--overview-size',type=int,default=2048)
            if mode=='slices':c.add_argument('--page',type=int,default=1)
            else:c.add_argument('--t',type=int,required=True);c.add_argument('--z');c.add_argument('--reference-z');c.add_argument('--same-fov',action='store_true')
    c=s.add_parser('observe',help='Write a proposed experiment note without changing any rule')
    c.add_argument('run',type=Path);c.add_argument('--observation',required=True);c.add_argument('--reason');c.add_argument('--by',choices=['human','model'],required=True);c.add_argument('--out',type=Path,default=ROOT/'notebook'/'observations')
    q=p.parse_args()
    if q.mode=='list':
        for f in sorted((ROOT/'subskills').glob('*/CURRENT')):
            if q.index:
                print(f.parent.name+'@'+f.read_text().strip());continue
            j,_=pick(f.parent.name);print(f"{j['id']}@{j['version']} ({j['status']}): {j['target']}")
            for c in j['cues']:print('  --cue',c['id'],f"({c['status']})",c['applies_when'])
        return
    if q.mode=='volume':raise ValueError('True XYZ volume labeling / cross-Z identities not implemented; plan a dedicated volume & 3D review. Not converted to projection or independent slices.')
    if q.mode=='observe':
        import draft, adaptive, stack_adaptive
        m=draft.load_json(q.run/'manifest.json');nb.verify(q.run,m);b=nb.body(m)
        (stack_adaptive.check if b['mode']=='slices' else adaptive.check)(q.run)
        prompt=q.run/('PROMPT_FULL.txt' if b['mode']=='slices' else 'adaptive/PROMPT_FULL.txt')
        obs=nb.norm(q.observation);why=nb.norm(q.reason) if q.reason else 'not supplied'
        q.out.mkdir(parents=True,exist_ok=True);path=q.out/(datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]+'.md')
        with path.open('x',encoding='utf-8') as w:w.write(f"# Observation (not an approved rule)\n\nOrigin: {q.by} (as attributed by operator; not authenticated)\n\nTask / dimension: {b['target']} / {b['mode']}\n\nSubskill: {b['subskill']}\n\nTask SHA256: {m['notebook_task']['sha256']}\n\nInput manifest SHA256: {sha(q.run/'manifest.json')}\n\nFull prompt SHA256: {sha(prompt)}\n\nObservation: {obs}\n\nReason or human correction: {why}\n\nStatus: proposed; scope, counterexamples, generalization and accuracy not established.\n")
        print(path);return
    spec=task(q)
    if q.mode=='xy':
        import adaptive as a
        a.prepare(q.run,q.image,q.marker,q.marker_description,None,q.overview_size,task=spec,filter_mode=q.decode_filter)
    elif q.mode=='projection':
        import projection_adaptive as pr
        pr.prepare(q.export,q.run,q.t,q.z,q.reference_z,q.overview_size,None,q.same_fov,task=spec,filter_mode=q.decode_filter)
    else:
        import stack_adaptive as st
        st.prepare(q.export,q.page,q.run,q.overview_size,None,task=spec,filter_mode=q.decode_filter)
    print('Local preparation only. Frozen notebook-task.json and full prompt saved in',q.run)
if __name__=='__main__':
    try:cli()
    except (ValueError,KeyError,OSError,TypeError) as e:print('STOP:',e,file=sys.stderr);sys.exit(2)
