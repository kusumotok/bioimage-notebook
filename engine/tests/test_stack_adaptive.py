import json, subprocess, sys, tempfile, unittest
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import xyzct
import stack_adaptive as st
import adaptive
import draft

class StackAdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.d=Path(self.tmp.name)
        # Distinct values and two times/two z's. Repeated intensity on distinct planes.
        self.array=np.fromfunction(lambda t,z,c,y,x:(t*33+z*21+c*19+y+x)%255,(2,2,3,128,192),dtype=int).astype(np.uint8)
        self.src=self.d/'a.npy';np.save(self.src,self.array)
    def tearDown(self):self.tmp.cleanup()
    def cmd(self,*args,expected=0):
        p=subprocess.run([sys.executable,*map(str,args)],cwd=ROOT,text=True,capture_output=True)
        self.assertEqual(p.returncode,expected,p.stdout+'\n'+p.stderr);return p
    def prepare(self):
        self.export=self.d/'stack';self.run=self.d/'run'
        self.cmd('xyzct.py',self.src,'--axes','TZCYX','--dna-channel',1,'--marker-channel',2,
                 '--channel-map','2:pH3:#00FF00','--extra-channel',3,'--channel-map','3:Actin:#FF0000',
                 '--out',self.export,'--tile',192,'--columns',2)
        self.cmd('stack_adaptive.py','prepare',self.export,self.run,'--overview-size',1024)
        return draft.load_json(self.run/'manifest.json')
    def raw(self,m,frames,filename='raw.png'):
        side=m['canvas']['size'];im=Image.new('RGB',(side,side));dr=ImageDraw.Draw(im)
        tiles=list(st.geometry(m))
        for p,b in tiles:
            l,t,r,bb=b;dr.rectangle((l+20,t+20,l+35,t+35),fill=(0,220,60))
            dr.rectangle((l+50,t+45,l+65,t+59),fill=(230,20,10))
        for b in frames:dr.rectangle(b,outline=(255,0,255),width=3)
        path=self.d/filename;im.save(path,quality=98,subsampling=0);return path
    def test_composite_colors_and_axes(self):
        m=self.prepare();exp=draft.load_json(self.export/'manifest.json')
        self.assertEqual(m['channel_mapping'][1]['name'],'pH3')
        self.assertEqual([p['plane_id'] for p in m['planes']],['t0001_z0001','t0001_z0002','t0002_z0001','t0002_z0002'])
        for p in m['planes']:
            f=self.run/'planes'/p['plane_id'];rgb=np.array(Image.open(f/'composite.png'))
            expected=self.array[p['t']-1,p['z']-1][[2,1,0]].transpose(1,2,0)
            np.testing.assert_array_equal(rgb,expected)
        self.assertEqual(exp['normalization']['DNA']['lower'],0)
        self.assertEqual(exp['normalization']['DNA']['upper'],255)
    def test_fixed_16bit_composite_lut_and_overlap(self):
        arr=np.fromfunction(lambda z,c,y,x: (z*1200+c*800+y*50+x*10),(2,2,40,48),dtype=int).astype(np.uint16)
        arr[1,0,0,0]=arr[0,0,1,1]=1234
        p=self.d/"u16.npy";np.save(p,arr)
        out=self.d/"u16"
        m=xyzct.export_planes(p,out,axes="ZCYX",series=None,dna_channel=1,marker_channel=2,
                              channel_specs=["2:pH3:#00FFFF"],tile=64)
        values=[]
        for pl in m["planes"]:
            with Image.open(out/pl["files"]["DNA"]["path"]) as im:values.append(np.array(im))
            with Image.open(out/pl["composite"]["path"]) as im:rgb=np.array(im)
            dna=xyzct.to_uint8(arr[pl["z"]-1,0],m["normalization"]["DNA"])
            marker=xyzct.to_uint8(arr[pl["z"]-1,1],m["normalization"]["marker"])
            expected=np.stack([np.zeros_like(dna),marker,np.minimum(dna.astype(int)+marker,255).astype(np.uint8)],axis=-1)
            np.testing.assert_array_equal(rgb,expected)
        self.assertEqual(values[0][1,1],values[1][0,0])

    def test_no_boxes_and_separate_plane_results(self):
        m=self.prepare()
        raw=self.raw(m,[])
        self.cmd('stack_adaptive.py','scan',self.run,raw)
        self.assertEqual(draft.load_json(self.run/'full/plan.json')['status'],'no_zoom_requested')
        self.cmd('stack_adaptive.py','merge',self.run)
        self.assertFalse((self.run/'selected').exists())
        for p in m['planes']:
            f=self.run/'result'/p['plane_id']
            self.assertEqual(draft.read_gray(f/'draft_labels.tif').shape,(128,192))
            self.assertFalse((draft.read_gray(f/'unresolved.png')>0).any())
    def test_multiple_tiles_jpeg_mapping_native_crops_and_merge_missing(self):
        m=self.prepare();tiles=list(st.geometry(m))
        frames=[]
        for i in (0,3):
            _,b=tiles[i];l,t,*_=b;frames.append([l+40,t+30,l+92,t+82])
        raw=self.raw(m,frames,'raw.jpg');self.cmd('stack_adaptive.py','scan',self.run,raw)
        j=draft.load_json(self.run/'full/plan.json');r1,r2=j['routes']
        self.assertEqual([r1['plane_id'],r2['plane_id']],['t0001_z0001','t0002_z0002'])
        self.cmd('stack_adaptive.py','select',self.run,'--approve','r01','r02')
        for r in [r1,r2]:
            x0,y0,x1,y1=r['crop_xyxy'];v=np.array(Image.open(self.run/'selected'/r['id']/'composite.png'))
            full=np.array(Image.open(self.run/'planes'/r['plane_id']/'composite.png'))
            np.testing.assert_array_equal(v,full[y0:y1,x0:x1])
        # A valid crop returned for r01, missing r02; never update another plane.
        side=r1['size'];im=Image.new('RGB',(side,side));dr=ImageDraw.Draw(im);dr.rectangle([side//3,side//3,side//2,side//2],fill=(0,200,60));p=self.d/'crop.png';im.save(p)
        self.cmd('stack_adaptive.py','decode-crop',self.run,'r01',p);self.cmd('stack_adaptive.py','merge',self.run)
        for pid in ('t0001_z0002','t0002_z0001','t0002_z0002'):
            np.testing.assert_array_equal(draft.read_gray(self.run/'full'/pid/'draft_labels.tif'),draft.read_gray(self.run/'result'/pid/'draft_labels.tif'))
            np.testing.assert_array_equal(draft.read_gray(self.run/'full'/pid/'unresolved.png'),draft.read_gray(self.run/'result'/pid/'unresolved.png'))
        q=self.cmd('roi_export.py',self.run,'--kind','stack-adaptive','--plane-id','t0002_z0002','--ij-jar',self.d/'missing.jar',expected=2)
        self.assertIn("Unresolved annotation pixels",q.stderr)
        base=draft.read_gray(self.run/'full'/r1['plane_id']/'draft_labels.tif');new=draft.read_gray(self.run/'result'/r1['plane_id']/'draft_labels.tif')
        keep=np.ones(base.shape,bool);l,t,r,b=r1['core_xyxy'];keep[t:b,l:r]=False;np.testing.assert_array_equal(base[keep],new[keep])
    def test_cross_tile_frame_and_corrupt_source_refused(self):
        m=self.prepare();p,b=list(st.geometry(m))[0];l,t,r,bb=b
        self.cmd('stack_adaptive.py','scan',self.run,self.raw(m,[[r-25,t+40,r+25,t+90]]),expected=3)
        self.assertEqual(draft.load_json(self.run/'full/plan.json')['status'],'review_required')
        self.cmd('stack_adaptive.py','select',self.run,'--approve','r01',expected=2)
        (self.run/'planes'/p['plane_id']/'DNA.png').write_bytes(b'wrong')
        with self.assertRaises(ValueError):st.check(self.run)
    def test_legacy_separate_and_explicit_extra_mapping(self):
        kw=dict(axes='TZCYX',series=None,dna_channel=1,marker_channel=2,extra_channels=[3],tile=64)
        with self.assertRaises(ValueError):xyzct.export_planes(self.src,self.d/'bad',**kw)
        m=xyzct.export_planes(self.src,self.d/'old',**kw,montage_mode='separate')
        self.assertIn('channel_thumbnails',m['montages'][0]['locations'][0])

if __name__=='__main__':unittest.main()
