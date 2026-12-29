import json,sys,subprocess,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import adaptive
class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.dir=Path(self.tmp.name);self.run=self.dir/'run'
        self.dna=self.dir/'dna.png';a=np.zeros((144,192),np.uint8);a[22:48,19:40]=220;a[78:113,118:150]=180;Image.fromarray(a).save(self.dna)
        self.call('prepare',self.run,'--dna',self.dna)
    def tearDown(self):self.tmp.cleanup()
    def call(self,*args,expect=0):
        r=subprocess.run([sys.executable,str(ROOT/'adaptive.py'),*map(str,args)],capture_output=True,text=True)
        self.assertEqual(r.returncode,expect,r.stdout+r.stderr);return r
    def raw(self,boxes=(),ext='png',bad=False):
        # 192-square canvas; rectangular source has 24 native pixels of top padding. 2x output.
        im=Image.new('RGB',(384,384));d=ImageDraw.Draw(im)
        d.ellipse((36,90,88,145),fill=(32,220,40));d.ellipse((230,205,300,265),fill=(210,145,20))
        for b in boxes:d.rectangle(b,outline=(255,0,255),width=5)
        if bad:d.ellipse((150,110,165,130),fill=(255,0,255))
        p=self.dir/('full.'+ext);im.save(p,quality=95);return p
    def test_no_squares_no_crop(self):
        self.call('scan',self.run,self.raw());self.call('merge',self.run);base=self.run/'adaptive'
        self.assertEqual(json.loads((base/'full/plan.json').read_text())['routes'],[])
        self.assertFalse((base/'selected').exists())
        self.assertTrue(np.array_equal(np.asarray(Image.open(base/'full/draft_labels.tif')),np.asarray(Image.open(base/'result/draft_labels.tif'))))
        self.assertNotIn('baseline.tif',[p.name for p in self.run.iterdir()])
    def test_jpeg_two_squares_selection_and_fallback(self):
        raw=self.raw([(20,65,111,156),(211,190,305,284)],'jpg');self.call('scan',self.run,raw)
        a=self.run/'adaptive';p=json.loads((a/'full/plan.json').read_text());self.assertEqual([r['id'] for r in p['routes']],['r01','r02'])
        self.assertEqual(p['routes'][0]['frame_xyxy'],[10,8,56,55])
        self.call('select',self.run,'--approve','r01','r02')
        r=p['routes'][0];x,y,rr,b=r['crop_xyxy'];c=a/'selected/r01'
        self.assertTrue(np.array_equal(np.asarray(Image.open(c/'DNA.png')),np.asarray(Image.open(self.dna))[y:b,x:rr]))
        im=Image.new('RGB',(r['size'],r['size']));ImageDraw.Draw(im).ellipse((19-x,21-y,43-x,48-y),fill=(15,195,55));out=self.dir/'refined.png';im.save(out)
        self.call('decode-crop',self.run,'r01',out);self.call('merge',self.run)
        q=json.loads((a/'result/qc.json').read_text());self.assertEqual(q['routes'][1]['status'],'missing refinement')
        l,t,rr,b=r['core_xyxy'];outside=np.ones((144,192),bool);outside[t:b,l:rr]=False
        old=np.asarray(Image.open(a/'full/draft_labels.tif'));new=np.asarray(Image.open(a/'result/draft_labels.tif'))
        self.assertTrue(np.array_equal(old[outside],new[outside]));self.assertTrue(q['unresolved_pixels']>0);self.assertTrue(q['routes'][0]['unknown_after']<q['routes'][0]['unknown_before'])
    def test_palette_collision_and_overlapping_squares_rejected(self):
        self.call('scan',self.run,self.raw(bad=True),expect=3);self.call('merge',self.run,expect=2)
        self.assertFalse((self.run/'adaptive/full/draft_labels.tif').exists())
        im=np.zeros((128,128,3),np.uint8);pil=Image.fromarray(im);d=ImageDraw.Draw(pil);d.rectangle((10,10,55,55),outline='magenta',width=3);d.rectangle((35,35,80,80),outline='magenta',width=3)
        self.assertTrue(adaptive.detect(np.asarray(pil))[1])
    def test_three_squares_and_excess(self):
        rgb=Image.new('RGB',(384,384));d=ImageDraw.Draw(rgb)
        for x in (16,112,208):d.rectangle((x,90,x+48,138),outline='magenta',width=4)
        boxes,issues,_=adaptive.detect(np.asarray(rgb));self.assertEqual(len(boxes),3);self.assertFalse(issues)
        d.rectangle((300,90,348,138),outline='magenta',width=4)
        boxes,issues,_=adaptive.detect(np.asarray(rgb));self.assertEqual(len(boxes),4);self.assertTrue(issues)
    def test_scope_and_hash_guard(self):
        self.call('scan',self.run,self.raw([(20,65,111,156)]));self.call('select',self.run,'--approve','r88',expect=2)
        self.call('select',self.run,'--approve','r01','r01',expect=2)
        self.call('select',self.run,'--approve','r01');p=self.run/'adaptive/selected/r01/DNA.png';p.write_bytes(p.read_bytes()+b'x')
        self.call('merge',self.run,expect=2)
    def test_large_native_to_overview_crop_mapping(self):
        run=self.dir/'large';im=Image.new('L',(3072,1024));ImageDraw.Draw(im).ellipse((1480,440,1580,540),fill=220);src=self.dir/'large.png';im.save(src)
        self.call('prepare',run,'--dna',src,'--overview-size',512)
        self.assertEqual(Image.open(run/'input/DNA.png').size,(512,512))
        p=Image.new('RGB',(512,512));d=ImageDraw.Draw(p);d.ellipse((247,245,265,263),fill='orange');d.rectangle((214,214,283,283),outline='magenta',width=3)
        raw=self.dir/'largehint.png';p.save(raw);self.call('scan',run,raw);self.call('select',run,'--approve','r01')
        j=json.loads((run/'adaptive/full/plan.json').read_text());r=j['routes'][0];self.assertEqual(r['frame_xyxy'],[1284,260,1704,680]);self.assertGreater(r['size'],420)
        self.assertEqual(Image.open(run/'adaptive/full/draft_labels.tif').size,(3072,1024))
        self.assertEqual(Image.open(run/'adaptive/selected/r01/DNA.png').size,(r['size'],r['size']))
    def test_low_overlap_preserved(self):
        b=np.zeros((64,64),np.int32);b[20:40,20:40]=1;u=np.zeros_like(b,bool);lo=np.zeros((48,48),np.int32);lo[12:15,12:15]=1
        q=adaptive.merge_patch(b,u,lo,dict(crop_xyxy=[8,8,56,56],core_xyxy=[12,12,52,52]))
        self.assertEqual(q['low_overlap_parent_ids'],[1]);self.assertEqual(int((b==1).sum()),400)
if __name__=='__main__':unittest.main()
