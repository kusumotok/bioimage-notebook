"""Receipt consistency checks; no model calls or proof of provider-side behavior."""
from pathlib import Path
import json, hashlib

SCHEMA='nb-generation-receipt-v1'
def R(ok,msg):
    if not ok: raise ValueError(msg)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))

def expected(run,m,area,route=None):
    from draft import checked_decoder
    decoder=checked_decoder(m)
    stack=m.get('format')=='nb-zt-composite-v1'
    if route is None:
        req=area/'request.json';p=area/'PROMPT_FULL.txt'
        names=['overview.png'] if stack else [v['name'] for v in m['inputs']]
        inputs=[run/n for n in names]
    else:
        folder=area/'selected'/route;req=folder/'manifest.json';p=folder/'PROMPT_CROP.txt'
        if stack or m.get('notebook_task',{}).get('body',{}).get('rgb_map'):names=['composite.png']
        elif m.get('format')=='nb-adaptive-projection-v1':names=['primary_projection.png','reference_Z_montage.png']
        else:
            # The actual call must use primary then marker, never alphabetical/manifest order.
            names=[n for n in ('DNA.png','marker.png') if (folder/n).is_file()]
        inputs=[folder/n for n in names]
    R(bool(inputs),'Missing generation inputs')
    return dict(route=route or 'full',decoder=decoder,request_sha256=sha(req),prompt_sha256=sha(p),
                inputs=[dict(path=str(f.relative_to(run)).replace('\\','/'),sha256=sha(f)) for f in inputs])

def validate(receipt,spec,raw_hash):
    R(isinstance(receipt,dict) and receipt.get('schema')==SCHEMA,'Invalid receipt schema')
    R(receipt.get('request')==spec,'Generation receipt refers to a different run, route, prompt or inputs')
    obs=receipt.get('observed',{})
    R(obs.get('status')=='success' and obs.get('prompt_sha256')==spec['prompt_sha256'] and
      obs.get('ordered_input_sha256')==[v['sha256'] for v in spec['inputs']] and obs.get('raw_sha256')==raw_hash,
      'Observed receipt inputs, prompt or raw output mismatch')
    R(all(isinstance(obs.get(k),str) and bool(obs[k].strip()) for k in ('tool','call_log_ref')),
      'Record actual tool and actual call-log reference')
    return receipt

def accept(run,m,area,raw,receipt=None,allow_unverified=False,route=None):
    raw_hash=sha(raw);spec=expected(run,m,area,route)
    if receipt is not None:
        val=validate(read(receipt),spec,raw_hash)
        return dict(status='receipt_consistent_not_authenticated',receipt=val,raw_sha256=raw_hash)
    R(allow_unverified or 'notebook_task' not in m,
      'Notebook requires actual generation receipt; for deliberate manual imports use --allow-unverified')
    return dict(status='provenance_unverified',manual_opt_in=bool(allow_unverified),raw_sha256=raw_hash)

def verify_saved(run,m,area,folder,record,route=None):
    raws=[folder/n for n in ('raw.png','raw.jpg') if (folder/n).is_file()]
    R(len(raws)==1,'Expected exactly one retained raw mask')
    raw_hash=sha(raws[0]);spec=expected(run,m,area,route)
    if record is None:
        R('notebook_task' not in m,'Notebook output lacks provenance record')
        return raw_hash # previously prepared legacy run
    R(record.get('raw_sha256')==raw_hash,'Retained raw bytes changed')
    if record.get('status')=='receipt_consistent_not_authenticated':
        validate(record.get('receipt'),spec,raw_hash)
    else:
        R(record.get('status')=='provenance_unverified' and (record.get('manual_opt_in') is True or 'notebook_task' not in m),
          'Missing receipt or manual opt-in')
    return raw_hash

def check_crops(run,m,area,ids,pending=None):
    from draft import DECODER_VERSION
    seen={}
    for route in ids:
        path=area/'selected'/route/'decoded'
        if not path.exists():continue
        qc=read(path/'qc.json');R(qc.get('decoder_version')==DECODER_VERSION and qc.get('decoder')==m['decoder'],'Historical crop decoder: use preserved run scripts or re-decode in a new run');h=verify_saved(run,m,area,path,qc.get('provenance'),route)
        R(h not in seen,'Duplicate raw output bytes for distinct crops: '+str(seen.get(h))+' and '+route)
        seen[h]=route
    if pending is not None:
        route,h=pending
        R(h not in seen,'Duplicate raw output bytes for distinct crops: '+str(seen.get(h))+' and '+route)
