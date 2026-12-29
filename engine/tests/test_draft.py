import json, tempfile, unittest, sys, subprocess
from pathlib import Path
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import draft
class TestDraft(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.p=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def img(self,shape=(96,128)):
        a=np.zeros(shape,np.uint8);a[20:35,20:35]=180;a[50:62,80:90]=120
        return a
    def test_rect_padding_and_decode_geometry(self):
        a=self.img();run=self.p/'r';draft.make_run(run,a)
        m=draft.check_run(run);self.assertEqual(m['canvas'],dict(size=128,left=0,top=16))
        with Image.open(run/'input/DNA.png') as im:self.assertEqual(im.size,(128,128))
        rgb=np.zeros((128,128,3),np.uint8);rgb[36:51,20:35]=[255,20,20]; rgb[66:78,80:90]=[0,200,20]
        raw=self.p/'mask.png';Image.fromarray(rgb).save(raw)
        draft.decode_result(run,raw)
        lab=draft.read_gray(run/'generated/draft_labels.tif');self.assertEqual(lab.shape,a.shape)
        self.assertEqual(np.max(lab),2);self.assertTrue(lab[28,28]>0 and lab[55,85]>0)
        self.assertTrue(lab[10,10]==0)
        with self.assertRaises(ValueError):draft.decode_result(run,raw)
    def test_input_integrity_and_no_overwrite(self):
        a=self.img();run=self.p/'r';draft.make_run(run,a)
        with self.assertRaises(ValueError):draft.make_run(run,a)
        Image.fromarray(a).save(run/'input/DNA.png')
        with self.assertRaises(ValueError):draft.check_run(run)
    def test_patch_complete_and_edge_and_unmatched(self):
        b=np.zeros((100,100),np.int32)
        # baseline 1 wholly in core, 2 touches crop seam and extends outside, 3 unmatched
        b[30:40,30:40]=1;b[32:42,10:25]=2;b[60:68,36:44]=3
        r={"x":16,"y":16,"size":64,"halo":8,"core_xyxy":[24,24,72,72]}
        q=np.zeros((64,64),np.int32)
        q[14:24,14:19]=1;q[14:24,19:24]=2  # split baseline1
        q[16:26,0:10]=3 # crossing baseline2 & core
        q[32:40,42:48]=4  # new without overlap
        out,log=draft.patch(b,q,r)
        self.assertTrue(np.all(out[b==2]==2));self.assertTrue(np.all(out[b==3]==3))
        self.assertNotIn(1,np.unique(out))
        self.assertNotEqual(out[32,32],out[32,38])
        self.assertTrue(out[50,60]>3)
        self.assertEqual(len(log['blocked_groups']),1)
    def test_severe_shrink_kept_for_manual_review(self):
        b=np.zeros((100,100),np.int32);b[30:50,30:50]=1
        r={"x":16,"y":16,"size":64,"halo":8,"core_xyxy":[24,24,72,72]}
        q=np.zeros((64,64),np.int32);q[14:24,14:29]=1
        out,log=draft.patch(b,q,r)
        self.assertTrue(np.array_equal(out,b));self.assertEqual(len(log['accepted_groups']),0)
        self.assertIn("area change",log['blocked_groups'][0]['reason'])
        self.assertAlmostEqual(log['blocked_groups'][0]['geometry']['area_ratio'],.375)
    def test_routes_invalid(self):
        for r in ([{"x":-1,"y":0,"size":48,"halo":8,"reason":"x"}],
                  [{"x":0,"y":0,"size":48,"halo":8,"reason":"x"},{"x":4,"y":4,"size":48,"halo":8,"reason":"overlap"}],
                  [{"x":0,"y":0,"size":96,"halo":4,"reason":"large"}]):
            with self.assertRaises(ValueError):draft.validated_routes(r,(96,96))
    def test_hybrid_missing_uses_baseline(self):
        a=self.img((128,128)); run=self.p/'r';draft.make_run(run,a)
        routes=self.p/'routes.json';routes.write_text(json.dumps({"routes":[{"x":8,"y":8,"size":64,"halo":8,"reason":"touching"}]}))
        draft.make_crops(run,routes);draft.merge(run)
        self.assertTrue(np.array_equal(draft.read_gray(run/'baseline.tif'),draft.read_gray(run/'hybrid/draft_labels.tif')))
        self.assertIn("missing generation",draft.load_json(run/'hybrid/qc.json')['patches'][0]['status'])
    def test_cli_entry_and_selfcontained_run(self):
        a=self.img((96,96));p=self.p/'dna.png';Image.fromarray(a).save(p)
        run=self.p/'r'
        subprocess.run([sys.executable,str(ROOT/'draft.py'),'prepare',str(run),'--dna',str(p)],check=True,capture_output=True)
        self.assertTrue((run/'draft.py').exists());self.assertTrue((run/'GEMINI.md').exists())
        rgb=np.zeros((96,96,3),np.uint8);rgb[20:35,20:35]=[255,0,0]
        raw=self.p/'mask.jpg';Image.fromarray(rgb).save(raw)
        subprocess.run([sys.executable,'draft.py','decode','.',str(raw)],cwd=run,check=True,capture_output=True)
        self.assertTrue((run/'generated/draft_labels.tif').exists())
    def test_stack_manifest_to_run(self):
        import xyzct
        a=np.zeros((2,2,2,64,96),np.uint8)
        a[1,1,0,20:35,20:35]=180;a[1,1,1,23:34,23:34]=220
        source=self.p/'a.npy';np.save(source,a);stack=self.p/'stack'
        xyzct.export_planes(source,stack,axes="TZCYX",series=None,dna_channel=1,marker_channel=2,t_selection="2",z_selection="2",tile=64)
        run=self.p/'r'
        cmd=[sys.executable,str(ROOT/'draft.py'),'prepare',str(run),'--stack-manifest',str(stack/'manifest.json'),'--plane-id','t0002_z0002','--marker-description','pH3']
        subprocess.run(cmd,check=True,capture_output=True)
        m=draft.check_run(run);self.assertEqual(m['plane_id'],'t0002_z0002')
        self.assertEqual(m['source']['plane_metadata']['plane']['z'],2)
        self.assertTrue(np.array_equal(draft.read_gray(run/'source_preview/DNA.png'),a[1,1,0]))
        self.assertTrue(np.array_equal(draft.read_gray(run/'source_preview/marker.png'),a[1,1,1]))
        Image.fromarray(a[1,1,0]*0).save(stack/'planes/t0002_z0002/DNA.png')
        cmd[3]=str(self.p/'r2')
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
    def test_hybrid_full_decode_and_merge(self):
        a=self.img((128,128));run=self.p/'r'
        b=np.zeros(a.shape,np.int32);b[26:38,26:40]=1;b[80:95,80:95]=2
        draft.make_run(run,a,baseline_labels=b)
        routes=self.p/'routes.json';routes.write_text(json.dumps({"routes":[{"x":8,"y":8,"size":64,"halo":8,"reason":"test"}]}))
        draft.make_crops(run,routes)
        rgb=np.zeros((64,64,3),np.uint8);rgb[18:30,18:25]=[220,0,0];rgb[18:30,25:32]=[0,220,0]
        raw=self.p/'mask.png';Image.fromarray(rgb).save(raw)
        draft.decode_result(run/'crops/r01',raw);draft.merge(run)
        lab=draft.read_gray(run/'hybrid/draft_labels.tif')
        self.assertTrue(np.all(lab[b==2]==2));self.assertNotEqual(lab[30,29],lab[30,37])
        self.assertNotIn(1,np.unique(lab))
    def test_constant_dna_rejected(self):
        with self.assertRaises(ValueError):draft.make_run(self.p/'r',np.zeros((64,64),np.uint8))
if __name__=='__main__':unittest.main()
