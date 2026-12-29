import hashlib,json,subprocess,sys,tempfile,unittest,runpy
from unittest.mock import patch
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'engine'))
import adaptive, draft,stack_adaptive

class CodecTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        a=np.fromfunction(lambda y,x:(x+y*3)%253,(128,256)).astype(np.uint8)
        self.img=self.d/'source.png';Image.fromarray(a).save(self.img)
        ar=np.stack([a,a//2]);self.src=self.d/'stack.npy';np.save(self.src,ar)
    def cli(self,*args,ok=True):
        r=subprocess.run([sys.executable,'-B',*map(str,args)],capture_output=True,text=True)
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr);return r
    def ex(self):
        ex=self.d/'export';self.cli(ROOT/'engine/xyzct.py',self.src,'--axes','ZYX','--primary-channel',1,'--channel-map','1:DNA:#0000FF','--tile',256,'--out',ex);return ex
    def run_prepared(self,mode,ex=None,filter_mode='median-preserve-black'):
        r=self.d/mode
        opt=['--image',self.img] if mode=='xy' else ['--export',ex]+(['--t','1','--same-fov'] if mode=='projection' else ['--page','1'])
        self.cli(ROOT/'notebook.py',mode,r,'--target','signal','--overview-size',128,'--decode-filter',filter_mode,*opt)
        return r,r/('stack_adaptive.py' if mode=='slices' else 'adaptive.py')
    def fixture_receipt(self,spec,raw,name):
        p=self.d/(name+'.json');p.write_text(json.dumps(dict(schema='nb-generation-receipt-v1',request=spec,observed=dict(
            status='success',prompt_sha256=spec['prompt_sha256'],ordered_input_sha256=[v['sha256'] for v in spec['inputs']],
            raw_sha256=hashlib.sha256(raw.read_bytes()).hexdigest(),tool='synthetic test',call_log_ref='fixture only'))))
        return p
    def test_default_and_optional_keep_thin_black_separator(self):
        # Colors differ less than seed edge threshold; a 1px stroke is decisive.
        a=np.zeros((64,64,3),np.uint8);a[10:50,6:31]=[210,30,30];a[10:50,32:57]=[215,30,30]
        for f in draft.DECODE_FILTERS:
            lab=draft.decode(a,filter_mode=f)
            self.assertTrue((lab[:,31]==0).all());self.assertNotEqual(lab[30,12],lab[30,42])
            self.assertGreater(lab[30,12],0);self.assertGreater(lab[30,42],0)
        np.testing.assert_array_equal(draft.decode(a),draft.decode(a,filter_mode='none'))
        self.assertEqual(draft.decode_legacy(a)[30,12],draft.decode_legacy(a)[30,42])
    def test_orphan_marker_and_legacy_selfcontained(self):
        for mode in ('orphan','whitespace','missing'):
            r=self.d/mode;extra=['--marker-description','F-actin'] if mode=='orphan' else ['--marker-description',' '] if mode=='whitespace' else ['--marker',self.img]
            for script,args in ((ROOT/'notebook.py',['xy',r,'--target','signal','--image',self.img]),(ROOT/'engine/adaptive.py',['prepare',r,'--dna',self.img]),(ROOT/'engine/draft.py',['prepare',r,'--dna',self.img])):
                self.cli(script,*args,*extra,ok=False);self.assertFalse(r.exists())
        r=self.d/'legacy';self.cli(ROOT/'engine/draft.py','prepare',r,'--dna',self.img,'--decode-filter','median-preserve-black')
        self.assertTrue((r/'provenance.py').is_file());self.cli(r/'adaptive.py','init',r)
        q=json.loads(self.cli(r/'adaptive.py','receipt-spec',r).stdout)
        self.assertEqual(q['decoder'],draft.decoder_config('median-preserve-black'))
        raw=self.d/'legacyraw.png';im=Image.new('RGB',(256,256));ImageDraw.Draw(im).rectangle((25,85,50,110),fill='green');im.save(raw)
        self.cli(r/'adaptive.py','scan',r,raw,'--allow-unverified');self.cli(r/'adaptive.py','merge',r)
        self.assertEqual(json.loads((r/'adaptive/result/qc.json').read_text())['decoder'],q['decoder'])
    def test_actual_overview_geometry_all_paths(self):
        ex=self.ex()
        for mode in ('xy','projection','slices'):
            r,e=self.run_prepared(mode,ex)
            m=json.loads((r/'manifest.json').read_text());area=r if mode=='slices' else r/'adaptive';prompt=(area/'PROMPT_FULL.txt').read_text()
            self.assertIn('overview canvas is 128 x 128 pixels',prompt)
            if mode=='slices':
                with Image.open(r/'overview.png') as im:self.assertEqual(im.size,(128,128))
                for p in m['planes']:
                    x,y,z,d=p['tile_xyxy'];s=m['canvas']['size'];L=m['canvas']['left'];T=m['canvas']['top'];b=[(x+L)*128/s,(y+T)*128/s,(z+L)*128/s,(d+T)*128/s]
                    self.assertIn('actual overview box XYXY ['+', '.join(f'{v:.6g}' for v in b)+']',prompt)
            else:
                file=r/'input'/('DNA.png' if mode=='xy' else 'primary_projection.png')
                with Image.open(file) as im:self.assertEqual(im.size,(128,128))
                self.assertIn('x=0, y=32, width=128, height=64',prompt)
                self.assertIn('overview y * 256/128 - 64',prompt)
        for mode in ('legacy-xy','legacy-projection','legacy-stack'):
            r=self.d/mode
            if mode=='legacy-xy':self.cli(ROOT/'engine/adaptive.py','prepare',r,'--dna',self.img,'--overview-size',128)
            elif mode=='legacy-projection':self.cli(ROOT/'engine/projection_adaptive.py',ex,r,'--t','1','--same-fov','--overview-size',128)
            else:self.cli(ROOT/'engine/stack_adaptive.py','prepare',ex,r,'--overview-size',128)
            self.assertIn('overview canvas is 128 x 128 pixels',(r/('PROMPT_FULL.txt' if mode=='legacy-stack' else 'adaptive/PROMPT_FULL.txt')).read_text())
    def test_roi_export_preserves_decoder_sidecar_without_real_java(self):
        r=self.d/'roi';self.cli(ROOT/'engine/draft.py','prepare',r,'--dna',self.img,'--decode-filter','median-preserve-black')
        raw=self.d/'roi.png';im=Image.new('RGB',(256,256));ImageDraw.Draw(im).rectangle((20,80,50,100),fill='orange');im.save(raw)
        self.cli(r/'draft.py','decode',r,raw)
        jar=self.d/'placeholder.jar';jar.write_bytes(b'fixture')
        qc=r/'generated/qc.json';old=qc.read_text();bad=json.loads(old);bad['decoder']['filter']='none';qc.write_text(json.dumps(bad))
        self.assertIn('decoder/filter mismatch',self.cli(r/'roi_export.py',r,'--ij-jar',jar,ok=False).stderr);qc.write_text(old)
        argv=[str(r/'roi_export.py'),str(r),'--ij-jar',str(jar)]
        def mock_java(args,check):
            self.assertTrue(check)
            Path(args[-6]).write_bytes(b'synthetic converter output, not real ROI')
        with patch.object(sys,'argv',argv),patch('subprocess.run',side_effect=mock_java):
            runpy.run_path(str(r/'roi_export.py'),run_name='__main__')
        z=r/'generated/draft_rois.zip';side=z.with_name(z.name+'.provenance.json')
        record=json.loads(side.read_text());self.assertEqual(record['decoder'],draft.decoder_config('median-preserve-black'))
        self.assertEqual(record['roi_zip_sha256'],hashlib.sha256(z.read_bytes()).hexdigest())

    def test_raw_magenta_and_filter_lock_on_all_three_routes(self):
        ex=self.ex()
        for mode in ('xy','projection','slices'):
            r,e=self.run_prepared(mode,ex)
            m=json.loads((r/'manifest.json').read_text());area=r if mode=='slices' else r/'adaptive';side=m['canvas']['size']
            im=Image.new('RGB',(side,side));d=ImageDraw.Draw(im)
            if mode=='slices':
                plane,tile=next(stack_adaptive.geometry(m));x,y=tile[:2]
            else:x,y=m['canvas']['left'],m['canvas']['top']
            d.rectangle((x+25,y+25,x+45,y+45),fill='green')
            d.rectangle((x+15,y+15,x+70,y+70),outline='magenta',width=3)
            raw=self.d/(mode+'raw.png');im.save(raw)
            s=json.loads(self.cli(e,'receipt-spec',r).stdout);self.assertEqual(s['decoder'],draft.decoder_config('median-preserve-black'))
            self.cli(e,'scan',r,raw,'--receipt',self.fixture_receipt(s,raw,mode+'full'))
            self.cli(e,'select',r,'--approve','r01');child=area/'selected/r01'
            spec=json.loads(self.cli(e,'receipt-spec',r,'--route','r01').stdout)
            cm=json.loads((child/'manifest.json').read_text());self.assertEqual(cm['decoder'],spec['decoder']);n=cm['route']['size']
            # Put a thin ring exactly between sampled rows/columns.
            sampled=np.floor((np.arange(n)+.5)*1024/n).astype(int)
            def gap(lo,hi):return next(v for v in range(lo,hi) if not np.isin(np.arange(v,v+3),sampled).any())
            l,t=gap(120,400),gap(120,400);rr,b=gap(650,920)+2,gap(650,920)+2
            cropraw=self.d/(mode+'-invalid.png');im=Image.new('RGB',(1024,1024));d=ImageDraw.Draw(im)
            d.rectangle((450,450,550,550),fill='orange');d.rectangle((l,t,rr,b),outline='magenta',width=3);im.save(cropraw)
            self.assertTrue(adaptive.has_raw_magenta(im));self.assertFalse(adaptive.magenta(np.asarray(im.resize((n,n),Image.Resampling.NEAREST))).any())
            err=self.cli(e,'decode-crop',r,'r01',cropraw,'--receipt',self.fixture_receipt(spec,cropraw,mode+'invalid'),ok=False)
            self.assertIn('raw final crop before resize',err.stderr);self.assertFalse((child/'decoded').exists())
            if mode=='xy':
                self.cli(e,'merge',r);q=json.loads((area/'result/qc.json').read_text());self.assertGreater(q['unresolved_pixels'],0);self.assertEqual(q['decoder'],spec['decoder']);continue
            okraw=self.d/(mode+'valid.png');im=Image.new('RGB',(128,128));ImageDraw.Draw(im).rectangle((40,40,80,80),fill='orange');im.save(okraw)
            wrong=json.loads(json.dumps(spec));wrong['decoder']['filter']='none'
            self.cli(e,'decode-crop',r,'r01',okraw,'--receipt',self.fixture_receipt(wrong,okraw,mode+'wrong-filter'),ok=False)
            self.cli(e,'decode-crop',r,'r01',okraw,'--receipt',self.fixture_receipt(spec,okraw,mode+'valid'))
            qpath=child/'decoded/qc.json';old=qpath.read_text();q=json.loads(old);q['decoder']['filter']='none';qpath.write_text(json.dumps(q))
            self.cli(e,'merge',r,ok=False);qpath.write_text(old);self.cli(e,'merge',r)
            self.assertEqual(json.loads((area/'result/qc.json').read_text())['decoder'],spec['decoder'])
if __name__=='__main__':unittest.main()
