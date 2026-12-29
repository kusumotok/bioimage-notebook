import json,sys,subprocess,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import adaptive as a
import draft
import xyzct
class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.source=self.root/"source.npy";self.export=self.root/"export";self.run=self.root/"run"
        # Complementary Z foci in different C and a large T1 contribution to detect cross-T projection.
        data=np.zeros((2,3,2,144,192),np.uint16)
        data[0,:,:]=60000
        data[1,0,0,18:45,20:50]=9000;data[1,1,0,80:110,119:151]=20000
        data[1,2,0,18:45,20:50]=10000
        data[1,0,1,80:110,119:151]=8000;data[1,1,1,20:43,22:48]=24000
        data[1,2,1,90:97,100:110]=25000
        self.data=data;np.save(self.source,data)
        self.call(ROOT/"xyzct.py",self.source,"--axes","TZCYX","--dna-channel",1,"--marker-channel",2,"--channel-map","2:pH3:#00FF00","--t","1-2","--out",self.export)
    def tearDown(self):self.tmp.cleanup()
    def call(self,*args,expect=0):
        p=subprocess.run([sys.executable,*map(str,args)],capture_output=True,text=True);self.assertEqual(p.returncode,expect,p.stdout+p.stderr);return p
    def prep(self):
        self.call(ROOT/"projection_adaptive.py",self.export,self.run,"--t",2,"--z","1-3","--reference-z","1,3","--same-fov","--overview-size",128)
        return draft.load_json(self.run/"manifest.json")
    def raw(self,boxes=(),ext="png",collision=False):
        im=Image.new("RGB",(384,384));d=ImageDraw.Draw(im)
        d.ellipse((36,90,88,145),fill=(32,220,40));d.ellipse((230,205,300,265),fill=(210,145,20))
        for b in boxes:d.rectangle(b,outline=(255,0,255),width=5)
        if collision:d.ellipse((150,110,165,130),fill=(255,0,255))
        p=self.root/("full."+ext);im.save(p,quality=97,subsampling=0);return p
    def test_per_channel_max_and_reference_context(self):
        m=self.prep();p=m["projection"]
        self.assertEqual((p["t"],p["z"],p["reference_z"]),(2,[1,2,3],[1,3]))
        sm=draft.load_json(self.export/"manifest.json")
        for i,role in enumerate(["DNA","marker"]):
            expected=xyzct.to_uint8(np.max(self.data[1,:,i],axis=0),sm["normalization"][role])
            np.testing.assert_array_equal(draft.read_gray(self.run/"source_preview"/(role+".png")),expected)
            for z in [1,3]:
                source=xyzct.to_uint8(self.data[1,z-1,i],sm["normalization"][role])
                np.testing.assert_array_equal(draft.read_gray(self.run/"reference_planes"/f"t0002_z{z:04d}"/(role+".png")),source)
        with Image.open(self.run/"source_preview/composite.png") as im:
            rgb=np.array(im)
        np.testing.assert_array_equal(rgb[:,:,2],draft.read_gray(self.run/"source_preview/DNA.png"))
        np.testing.assert_array_equal(rgb[:,:,1],draft.read_gray(self.run/"source_preview/marker.png"))
        self.assertFalse(rgb[:,:,0].any())
        self.assertEqual([q["name"] for q in m["inputs"]],["input/primary_projection.png","input/reference_Z_montage.png"])
        prompt=(self.run/"adaptive/PROMPT_FULL.txt").read_text()
        self.assertIn("SAME XY",prompt);self.assertIn("DO NOT replicate",prompt)
        self.assertIn("multiple cells can overlap in Z",prompt)
        self.assertIn("not different samples",prompt)
        self.assertIn("No physical Z coordinate",prompt)
        self.assertIsNone(m["plane_id"])
    def test_require_one_t_and_confirm_aligned_same_fov(self):
        self.call(ROOT/"projection_adaptive.py",self.export,self.run,"--t",2,expect=2)
        self.call(ROOT/"projection_adaptive.py",self.export,self.run,"--t",3,"--same-fov",expect=2)
        self.call(ROOT/"projection_adaptive.py",self.export,self.run,"--t",2,"--same-fov","--z","2,3","--reference-z",1,expect=2)
        self.assertFalse(self.run.exists())
    def test_no_boxes_one_xy_mask_and_projected_roi_guard(self):
        self.prep()
        self.call(self.run/"adaptive.py","scan",self.run,self.raw())
        self.call(self.run/"adaptive.py","merge",self.run)
        folder=self.run/"adaptive"
        q=draft.load_json(folder/"result/qc.json")
        self.assertIn("no physical Z",q["coordinate_scope"])
        self.assertFalse((folder/"selected").exists())
        self.assertEqual(draft.read_gray(folder/"result/draft_labels.tif").shape,(144,192))
        np.testing.assert_array_equal(draft.read_gray(folder/"result/draft_labels.tif"),draft.read_gray(folder/"full/draft_labels.tif"))
        p=self.call(self.run/"roi_export.py",self.run,"--kind","adaptive","--z",2,"--ij-jar",self.root/"missing.jar",expect=2)
        self.assertIn("no physical Z",p.stderr)
        p=self.call(self.run/"roi_export.py",self.run,"--kind","adaptive","--projection-xy","--t",2,"--ij-jar",self.root/"missing.jar",expect=2)
        self.assertIn("no physical Z",p.stderr)
    def test_multiple_crops_native_references_and_safe_merge(self):
        m=self.prep()
        self.call(self.run/"adaptive.py","scan",self.run,self.raw([(20,65,111,156),(211,190,305,284)],"jpg"))
        self.call(self.run/"adaptive.py","select",self.run,"--approve","r01","r02")
        folder=self.run/"adaptive";j=draft.load_json(folder/"full/plan.json")
        self.assertEqual(len(j["routes"]),2)
        for r in j["routes"]:
            child=folder/"selected"/r["id"];l,t,rr,b=r["crop_xyxy"]
            with Image.open(self.run/"source_preview/composite.png") as im:expected=np.array(im.crop((l,t,rr,b)))
            np.testing.assert_array_equal(a.arr(child/"primary_projection.png"),expected)
            self.assertTrue((child/"reference_Z_montage.png").is_file())
            for ref in m["projection"]["reference_records"]:
                pid=ref["plane_id"]
                for name in ref["files"]:
                    with Image.open(self.run/"reference_planes"/pid/name) as im:expected=np.array(im.crop((l,t,rr,b)))
                    np.testing.assert_array_equal(a.arr(child/"reference_planes"/pid/name),expected)
        r=j["routes"][0];x,y,*_=r["crop_xyxy"];im=Image.new("RGB",(r["size"],r["size"]));ImageDraw.Draw(im).ellipse((19-x,21-y,43-x,48-y),fill=(15,195,55));p=self.root/"crop.png";im.save(p)
        self.call(self.run/"adaptive.py","decode-crop",self.run,"r01",p)
        self.call(self.run/"adaptive.py","merge",self.run)
        q=draft.load_json(folder/"result/qc.json")
        self.assertEqual(q["routes"][1]["status"],"missing refinement")
        l,t,rr,b=r["core_xyxy"];outside=np.ones((144,192),bool);outside[t:b,l:rr]=False
        np.testing.assert_array_equal(draft.read_gray(folder/"full/draft_labels.tif")[outside],draft.read_gray(folder/"result/draft_labels.tif")[outside])
        self.assertGreater(q["unresolved_pixels"],0)
    def test_ambiguous_reserved_color_and_tampering_refused(self):
        self.prep();self.call(self.run/"adaptive.py","scan",self.run,self.raw(collision=True),expect=3)
        self.assertEqual(draft.load_json(self.run/"adaptive/full/plan.json")["status"],"review_required")
        self.call(self.run/"adaptive.py","merge",self.run,expect=2)
        self.assertFalse((self.run/"adaptive/full/draft_labels.tif").exists())
        path=self.run/"reference_planes/t0002_z0003/composite.png"
        path.write_bytes(path.read_bytes()+b"x")
        self.call(self.run/"adaptive.py","merge",self.run,expect=2)
    def test_reference_layout_in_padding_stops(self):
        self.prep();im=Image.open(self.raw()).convert("RGB")
        ImageDraw.Draw(im).rectangle((40,5,340,35),fill=(20,220,20))
        p=self.root/"wrong_layout.png";im.save(p)
        self.call(self.run/"adaptive.py","scan",self.run,p,expect=3)
        j=draft.load_json(self.run/"adaptive/full/plan.json")
        self.assertTrue(any("layout mismatch" in issue for issue in j["issues"]))
    def test_crop_reference_tamper_stops_merge(self):
        self.prep();self.call(self.run/"adaptive.py","scan",self.run,self.raw([(20,65,111,156)]))
        self.call(self.run/"adaptive.py","select",self.run,"--approve","r01")
        f=self.run/"adaptive/selected/r01/reference_planes/t0002_z0003/DNA.png"
        img=np.array(Image.open(f));img[0,0]^=255;Image.fromarray(img).save(f)
        self.call(self.run/"adaptive.py","merge",self.run,expect=2)
if __name__=="__main__":unittest.main()
