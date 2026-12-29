"""Regression for substantial off-image coloring on ordinary rectangular XY."""
import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1]

class XYPaddingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        a=np.fromfunction(lambda y,x:(x+3*y)%250,(64,256)).astype(np.uint8)
        self.source=self.d/'source.png';Image.fromarray(a).save(self.source)
    def cli(self,*args,expected=0):
        p=subprocess.run([sys.executable,*map(str,args)],capture_output=True,text=True)
        self.assertEqual(p.returncode,expected,p.stdout+p.stderr);return p
    def prepare(self,name):
        r=self.d/name
        self.cli(ROOT/'notebook.py','xy',r,'--target','signal','--image',self.source)
        return r,r/'adaptive.py',r/'adaptive/full'
    def raw(self,name,bad=False):
        # Native 256x64 -> valid raw rows 96..159 on a square 256x256 canvas.
        im=Image.new('RGB',(256,256));draw=ImageDraw.Draw(im)
        draw.rectangle((38,108,78,144),fill='green')
        if bad:draw.rectangle((120,30,180,60),fill=(230,90,20)) # 61x31 false object in padding
        p=self.d/(name+'.png');im.save(p);return p
    def test_substantial_padding_stops_scan_and_merge(self):
        r,e,f=self.prepare('bad');raw=self.raw('badraw',True)
        self.cli(e,'scan',r,raw,'--allow-unverified',expected=3)
        plan=json.loads((f/'plan.json').read_text())
        self.assertEqual(plan['status'],'review_required');self.assertIn('substantial content in padding',' '.join(plan['issues']))
        self.assertEqual((f/'raw.png').read_bytes(),raw.read_bytes())
        self.assertFalse((f/'draft_labels.tif').exists())
        self.cli(e,'merge',r,expected=2);self.assertFalse((r/'adaptive/result').exists())
    def test_normal_rectangular_pass_and_merge_rechecks_raw(self):
        r,e,f=self.prepare('good');raw=self.raw('goodraw')
        self.cli(e,'scan',r,raw,'--allow-unverified')
        self.cli(e,'merge',r)
        q=json.loads((r/'adaptive/result/qc.json').read_text());self.assertEqual(q['draft']['label_count'],1)
        self.assertFalse(q['mapping_review_required'])
        with Image.open(r/'adaptive/result/draft_labels.tif') as im:self.assertEqual(im.size,(256,64))
        # Fixture simulates a saved pre-fix accepted plan, not a fresh scan:
        # correct hashes/provenance, same native labels, but actual raw in padding.
        r,e,f=self.prepare('old-plan')
        self.cli(e,'scan',r,raw,'--allow-unverified')
        p=f/'plan.json';plan=json.loads(p.read_text());bad=self.raw('older-badraw',True).read_bytes()
        (f/'raw.png').write_bytes(bad);h=hashlib.sha256(bad).hexdigest()
        plan['artifacts']['raw.png']=h;plan['provenance']['raw_sha256']=h;p.write_text(json.dumps(plan))
        err=self.cli(e,'merge',r,expected=2)
        self.assertIn('XY output padding mismatch',err.stderr);self.assertFalse((r/'adaptive/result').exists())
if __name__=='__main__':unittest.main()
