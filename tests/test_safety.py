import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'engine'))
import draft,stack_adaptive,xyzct

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()

class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        self.im=self.d/'signal.png';a=np.fromfunction(lambda y,x:(x+2*y)%251,(144,192)).astype(np.uint8);Image.fromarray(a).save(self.im)
    def cli(self,*args,ok=True):
        r=subprocess.run([sys.executable,'-B',*map(str,args)],capture_output=True,text=True)
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr);return r
    def prepare_xy(self,name='xy'):
        run=self.d/name
        self.cli(ROOT/'notebook.py','xy',run,'--target','bright objects','--image',self.im,'--channel-name','unknown','--marker',self.im,'--marker-description','other unknown')
        return run
    def spec(self,engine,run,route=None):
        return json.loads(self.cli(engine,'receipt-spec',run,*(['--route',route] if route else [])).stdout)
    def receipt(self,spec,raw,name):
        # Synthetic test stand-in for an actual observed tool call. Never used in real runs.
        val=dict(schema='nb-generation-receipt-v1',request=spec,
            observed=dict(status='success',prompt_sha256=spec['prompt_sha256'],
                          ordered_input_sha256=[x['sha256'] for x in spec['inputs']],
                          raw_sha256=digest(raw),tool='synthetic test',call_log_ref='fixture only'))
        p=self.d/(name+'.json');p.write_text(json.dumps(val));return p
    def mask(self,name,s=384,boxes=True):
        p=self.d/(name+'.png');im=Image.new('RGB',(s,s));d=ImageDraw.Draw(im)
        if boxes:
            d.ellipse((36,90,88,145),fill=(32,220,40));d.ellipse((230,205,300,265),fill=(210,145,20))
            for b in [(20,65,111,156),(211,190,305,284)]:d.rectangle(b,outline='magenta',width=5)
        else:d.rectangle((25,25,50,50),fill='green')
        im.save(p);return p
    def test_seedless_and_disconnected_candidates(self):
        a=np.zeros((96,128,3),np.uint8)
        a[8:34,8:34]=(255,0,0);a[64:67,82:85]=(0,255,0)
        old=draft.decode_legacy(a);self.assertEqual(old[20,20],old[65,83])
        new=draft.decode(a);self.assertNotEqual(new[20,20],new[65,83]);self.assertGreater(new[65,83],0)
        self.assertEqual(draft.qc(new)['disconnected_ids'],[])
        a[64:67,82:85]=(255,0,0);a[5,125]=(0,255,0) # isolated noise median removed
        same=draft.decode(a);self.assertNotEqual(same[20,20],same[65,83]);self.assertGreater(same[5,125],0)
        self.assertEqual(draft.decode(a,filter_mode="median-preserve-black")[5,125],0)
        tiny=np.zeros_like(a);tiny[64:67,82:85]=(0,255,0);self.assertGreater(draft.decode(tiny)[65,83],0)
        p=self.d/'noise.jpg';Image.fromarray(a).save(p,quality=95,subsampling=0)
        j=draft.decode(np.array(Image.open(p)));self.assertGreater(j[20,20],0);self.assertGreater(j[65,83],0)
        self.assertNotEqual(j[20,20],j[65,83]);self.assertEqual(draft.qc(j)['disconnected_ids'],[])
    def test_receipt_swap_missing_stale_duplicate_and_tamper(self):
        r=self.prepare_xy();e=r/'adaptive.py';r2=self.prepare_xy('same-source-second-run');e2=r2/'adaptive.py'
        raw=self.mask('full');spec=self.spec(e,r);spec2=self.spec(e2,r2)
        self.assertNotEqual(spec['request_sha256'],spec2['request_sha256'])
        receipt=self.receipt(spec,raw,'full-receipt')
        self.cli(e,'scan',r,raw,ok=False)
        self.cli(e2,'scan',r2,raw,'--receipt',receipt,ok=False)
        wrong=self.mask('wrong',s=192,boxes=False);self.cli(e,'scan',r,wrong,'--receipt',receipt,ok=False)
        bad=json.loads(receipt.read_text());bad['observed']['prompt_sha256']='bad'
        bp=self.d/'bad.json';bp.write_text(json.dumps(bad))
        self.cli(e,'scan',r,raw,'--receipt',bp,ok=False)
        self.cli(e,'scan',r,raw,'--receipt',receipt)
        self.cli(e,'select',r,'--approve','r01','r02')
        c=self.mask('crop',s=96,boxes=False);s1=self.spec(e,r,'r01');s2=self.spec(e,r,'r02');c1=self.receipt(s1,c,'r01receipt')
        self.cli(e,'decode-crop',r,'r01',c,ok=False)
        self.cli(e,'decode-crop',r,'r02',c,'--receipt',c1,ok=False)
        self.cli(e,'decode-crop',r,'r01',c,'--receipt',c1)
        c2=self.receipt(s2,c,'r02receipt')
        self.assertIn('Duplicate raw output',self.cli(e,'decode-crop',r,'r02',c,'--receipt',c2,ok=False).stderr)
        # Even manual bypass cannot import identical bytes in a second route.
        self.assertIn('Duplicate raw output',self.cli(e,'decode-crop',r,'r02',c,'--allow-unverified',ok=False).stderr)
        self.assertFalse((r/'adaptive/selected/r02/decoded').exists())
        q=r/'adaptive/selected/r01/decoded/qc.json';saved=q.read_text();bad=json.loads(saved);bad['provenance']['receipt']['request']['route']='r02';q.write_text(json.dumps(bad))
        self.cli(e,'merge',r,ok=False);q.write_text(saved);self.cli(e,'merge',r)
        self.assertFalse((r2/'adaptive/full').exists())
    def test_projection_stack_actual_composite_and_receipt(self):
        src=self.d/'stack.npy';data=np.fromfunction(lambda z,c,y,x:(z*17+c*37+y+x)%251,(2,2,144,192)).astype(np.uint8);np.save(src,data)
        ex=self.d/'export';self.cli(ROOT/'engine/xyzct.py',src,'--axes','ZCYX','--primary-channel',1,'--marker-channel',2,'--channel-map','2:tag:#00FF00','--tile',192,'--out',ex)
        m=json.loads((ex/'manifest.json').read_text());self.assertEqual(m['channel_mapping'][0]['name'],'primary signal (meaning unspecified)')
        for mode in ('projection','slices'):
            r=self.d/mode;opts=['--t','1','--same-fov'] if mode=='projection' else ['--page','1']
            self.cli(ROOT/'notebook.py',mode,r,'--export',ex,'--target','bright objects',*opts)
            e=r/('adaptive.py' if mode=='projection' else 'stack_adaptive.py')
            man=json.loads((r/'manifest.json').read_text());size=man['canvas']['size'];raw=self.d/(mode+'raw.png');im=Image.new('RGB',(size,size));d=ImageDraw.Draw(im)
            if mode=='projection':
                x,y=man['canvas']['left'],man['canvas']['top'];d.rectangle((x+30,y+30,x+55,y+55),fill='orange')
                folder=r/'adaptive';overlay=folder/'result/draft_overlay.png';source=r/'source_preview/composite.png'
            else:
                for p,b in stack_adaptive.geometry(man):
                    x,y=b[:2];d.rectangle((x+30,y+30,x+55,y+55),fill='orange')
                pid=man['planes'][0]['plane_id'];folder=r;overlay=r/'result'/pid/'draft_overlay.png';source=r/'planes'/pid/'composite.png'
            im.save(raw)
            spec=self.spec(e,r);rec=self.receipt(spec,raw,mode)
            self.cli(e,'scan',r,raw,ok=False)
            self.cli(e,'scan',r,raw,'--receipt',rec)
            self.cli(e,'merge',r)
            # untouched display pixel must be identical RGB, not grayscale DNA
            np.testing.assert_array_equal(np.array(Image.open(overlay))[4,4],np.array(Image.open(source))[4,4])
            self.assertNotEqual(int(np.array(Image.open(source))[4,4,1]),int(np.array(Image.open(source))[4,4,2]))
            full=folder/'full/plan.json';self.assertEqual(json.loads(full.read_text())['provenance']['status'],'receipt_consistent_not_authenticated')
    def test_roi_disconnected_guard_before_java(self):
        r=self.d/'legacy';r.mkdir();(r/'manifest.json').write_text('{}');g=r/'generated';g.mkdir()
        lab=np.zeros((64,64),np.uint16);lab[5:10,5:10]=1;lab[40:50,40:50]=1
        Image.fromarray(lab).save(g/'draft_labels.tif')
        jar=self.d/'placeholder.jar';jar.write_bytes(b'not a jar')
        p=self.cli(ROOT/'engine/roi_export.py',r,'--ij-jar',jar,ok=False)
        self.assertIn('Disconnected candidate IDs',p.stderr);self.assertFalse((g/'draft_rois.zip').exists())
if __name__=='__main__':unittest.main()
