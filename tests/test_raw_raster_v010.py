import json,subprocess,sys,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'engine'))
import adaptive,draft,stack_adaptive,xyzct,review

class RasterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        self.sq=self.d/'square.png';self.rect=self.d/'rect.png'
        g=np.fromfunction(lambda y,x:(x+2*y)%253,(256,256)).astype(np.uint8)
        Image.fromarray(g).save(self.sq);Image.fromarray(g[:128]).save(self.rect)
        self.npy=self.d/'stack.npy';np.save(self.npy,np.stack([g[:128],g[:128]//2]))
        self.ex=self.d/'export'
    def cli(self,*args,ok=True):
        r=subprocess.run([sys.executable,'-B',*map(str,args)],capture_output=True,text=True)
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr);return r
    def prep(self,mode,tag,rect=False):
        r=self.d/tag
        if mode!='xy' and not self.ex.exists():
            self.cli(ROOT/'engine/xyzct.py',self.npy,'--axes','ZYX','--primary-channel',1,'--channel-map','1:DNA:#0000FF','--tile',256,'--out',self.ex)
        opts=['--image',self.rect if rect else self.sq] if mode=='xy' else ['--export',self.ex]+(['--t','1','--same-fov'] if mode=='projection' else ['--page','1'])
        self.cli(ROOT/'notebook.py',mode,r,'--target','signal',*opts)
        return r,r/('stack_adaptive.py' if mode=='slices' else 'adaptive.py'),r if mode=='slices' else r/'adaptive'
    def draw_pair(self,im,box):
        l,t,r,b=box;mid=(l+r)//2;d=ImageDraw.Draw(im)
        d.rectangle((l+8,t+8,mid-1,b-9),fill=(15,20,220));d.rectangle((mid+1,t+8,r-9,b-9),fill=(16,20,225))
    def full_pair(self,mode,tag):
        r,e,a=self.prep(mode,tag);m=json.loads((r/'manifest.json').read_text());side=m['canvas']['size'];n=side*2
        p=self.d/(tag+'.png');im=Image.new('RGB',(n,n))
        if mode=='slices':
            plane,tile=next(stack_adaptive.geometry(m));box=[2*v for v in tile];pid=plane['plane_id']
            path=a/'full'/pid/'draft_labels.tif'
        else:
            h,w=m['shape_yx'];x,y=m['canvas']['left'],m['canvas']['top'];box=[2*x,2*y,2*(x+w),2*(y+h)]
            path=a/'full/draft_labels.tif'
        self.draw_pair(im,box);im.save(p);self.cli(e,'scan',r,p,'--allow-unverified')
        lab=draft.read_gray(path);ids=np.unique(lab[lab>0]);self.assertEqual(len(ids),2)
        self.assertNotEqual(lab[lab.shape[0]//2,lab.shape[1]//4],lab[lab.shape[0]//2,3*lab.shape[1]//4])
        q=json.loads((a/'full/plan.json').read_text())
        mapping=q['plane_qc'][pid]['mapping'] if mode=='slices' else q['mapping']
        self.assertEqual(mapping['raw_label_count'],2);self.assertEqual(mapping['native_label_count'],2);self.assertFalse(mapping['requires_review'])
        return r,e,a
    def test_512_to_256_and_padding_and_stack_native_ids(self):
        for mode in ('xy','projection','slices'):
            self.full_pair(mode,'pair-'+mode)
        # Direct reproduce historical adjacent-blue 512->256 failure.
        im=Image.new('RGB',(512,512));d=ImageDraw.Draw(im)
        d.rectangle((40,40,255,472),fill=(15,20,220));d.rectangle((257,40,471,472),fill=(16,20,225))
        rgb=np.asarray(im);old=draft.decode(np.asarray(im.resize((256,256),Image.Resampling.NEAREST)))
        self.assertEqual(len(np.unique(old[old>0])),1)
        raw=draft.decode(rgb);lab,_,q=draft.map_labels(raw,(256,256));self.assertEqual(len(np.unique(lab[lab>0])),2);self.assertFalse(q['requires_review'])
        # Legacy preview verifies against same raw raster and mapping, not resized RGB.
        run=self.d/'legacy';self.cli(ROOT/'engine/draft.py','prepare',run,'--dna',self.sq)
        p=self.d/'legacyraw.png';im.save(p);self.cli(run/'draft.py','decode',run,p)
        saved=draft.read_gray(run/'generated/draft_labels.tif')
        np.testing.assert_array_equal(saved,lab)
        read,meta=review.read_generated(run,(256,256));np.testing.assert_array_equal(read,lab);self.assertEqual(meta['mapping'],q)
    def test_raw_4k_thin_magenta_never_silently_unmarked(self):
        im=Image.new('RGB',(4096,4096));d=ImageDraw.Draw(im)
        d.rectangle((2001,2001,2512,2512),outline='magenta',width=1)
        self.assertFalse(adaptive.magenta(np.asarray(im.resize((2048,2048),Image.Resampling.BOX))).any())
        self.assertTrue(adaptive.has_raw_magenta(im))
        for mode in ('xy','projection','slices'):
            r,e,a=self.prep(mode,'thin-'+mode)
            m=json.loads((r/'manifest.json').read_text())
            raw=im.copy();dr=ImageDraw.Draw(raw)
            if mode=='slices':
                p,b=next(stack_adaptive.geometry(m));scale=4096/m['canvas']['size'];xx,yy=[int((v+10)*scale) for v in b[:2]]
            elif mode=='projection':xx,yy=100,1200
            else:xx,yy=100,100
            dr.rectangle((xx,yy,xx+60,yy+60),fill='green')
            path=self.d/('raw4k-'+mode+'.png');raw.save(path)
            result=subprocess.run([sys.executable,str(e),'scan',str(r),str(path),'--allow-unverified'],capture_output=True,text=True)
            self.assertIn(result.returncode,(0,3),result.stdout+result.stderr)
            q=json.loads((a/'full/plan.json').read_text());self.assertIn(q['status'],('zoom_proposed','review_required'))
            self.assertTrue(q['detection_boxes'] or q['issues'])
            self.assertTrue((a/'full/raw.png').exists())
    def test_palette_and_oversize_rejected_before_decode(self):
        pix=np.zeros((64,64),np.uint8);pix[12:30,12:30]=1;im=Image.fromarray(pix).convert('P');im.putpalette([0,0,0,0,255,0]+[0]*762)
        p=self.d/'indexed.png';im.save(p)
        with self.assertRaisesRegex(ValueError,'palette indices are not intensity'):draft.read_gray(p)
        r=self.d/'palette-run';err=self.cli(ROOT/'notebook.py','xy',r,'--target','test','--image',p,ok=False)
        self.assertIn('palette indices are not intensity',err.stderr);self.assertFalse(r.exists())
        t=self.d/'palette.tif';im.save(t)
        with self.assertRaisesRegex(ValueError,'[Pp]alette|Ambiguous'):xyzct.load_source(t,'YX',None)
        rgb=self.d/'actual-rgb.png';im.convert('RGB').save(rgb)
        self.cli(ROOT/'notebook.py','xy',self.d/'rgb-run','--target','test','--image',rgb,'--rgb-map','R=unused','G=signal','B=unused')
        large=self.d/'too-large.png';Image.new('RGB',(4097,4097)).save(large)
        with self.assertRaisesRegex(ValueError,'never silently downsample RGB'):adaptive.loadraw(large)
    def test_lost_and_disconnected_ids_flagged_no_recreation(self):
        tiny=np.zeros((4,4),np.int32);tiny[0,0]=2
        for pos in [(1,1),(1,2),(2,2),(2,3),(3,3)]:tiny[pos]=1
        lab,_,mapping=draft.map_labels(tiny,(2,2))
        self.assertEqual(mapping['lost_ids'],[2]);self.assertEqual(mapping['lost_raw_pixels'],1)
        self.assertEqual(mapping['native_disconnected_ids'],[1]);self.assertTrue(mapping['requires_review'])
        self.assertEqual(np.count_nonzero(lab),2)
        r,e,a=self.prep('xy','lost')
        im=Image.new('RGB',(512,512));d=ImageDraw.Draw(im);d.rectangle((40,40,200,200),fill='green');d.point((20,20),fill='orange')
        p=self.d/'lost.png';im.save(p);self.cli(e,'scan',r,p,'--allow-unverified')
        q=json.loads((a/'full/plan.json').read_text());self.assertTrue(q['mapping_review_required']);self.assertEqual(len(q['mapping']['lost_ids']),1)
        self.cli(e,'merge',r);final=json.loads((a/'result/qc.json').read_text());self.assertTrue(final['mapping_review_required'])
        jar=self.d/'dummy.jar';jar.write_bytes(b'not real')
        err=self.cli(r/'roi_export.py',r,'--kind','adaptive','--ij-jar',jar,ok=False)
        self.assertIn('mapping requires review',err.stderr)
    def test_crop_raw_integer_mapping_and_loss_skip(self):
        for mode in ('xy','projection','slices'):
            r,e,a=self.prep(mode,'crop-'+mode);m=json.loads((r/'manifest.json').read_text());s=m['canvas']['size']
            full=Image.new('RGB',(s,s));d=ImageDraw.Draw(full)
            if mode=='slices':plane,b=next(stack_adaptive.geometry(m));x,y=b[:2];pid=plane['plane_id']
            else:x,y=m['canvas']['left'],m['canvas']['top']
            d.rectangle((x+25,y+25,x+45,y+45),fill='green');d.rectangle((x+15,y+15,x+70,y+70),outline='magenta',width=3)
            f=self.d/('full-'+mode+'.png');full.save(f);self.cli(e,'scan',r,f,'--allow-unverified')
            self.cli(e,'select',r,'--approve','r01')
            c=a/'selected/r01';route=json.loads((c/'manifest.json').read_text())['route'];n=route['size']
            crop=Image.new('RGB',(2*n,2*n));self.draw_pair(crop,[0,0,2*n,2*n])
            if mode=='xy':ImageDraw.Draw(crop).point((0,0),fill='orange') # lost in nearest 2:1
            cp=self.d/('cropraw-'+mode+'.png');crop.save(cp);self.cli(e,'decode-crop',r,'r01',cp,'--allow-unverified')
            q=json.loads((c/'decoded/qc.json').read_text());self.assertEqual(q['mapping']['native_label_count'],2)
            self.assertEqual(q['mapping_review_required'],mode=='xy')
            self.cli(e,'merge',r)
            result=json.loads((a/'result/qc.json').read_text())
            if mode=='xy':
                self.assertEqual(result['routes'][0]['status'],'mapping review required; parent retained')
                self.assertGreater(result['unresolved_pixels'],0)
                self.assertTrue(result['mapping_review_required'])
if __name__=='__main__':unittest.main()
