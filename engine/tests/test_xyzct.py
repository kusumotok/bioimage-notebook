import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import xyzct


class XYZCTTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_arbitrary_order_axes_exact_pixel_mapping_and_pages(self):
        # Non-square shape and distinct values make axis transposition mistakes visible.
        canonical = np.fromfunction(lambda t,z,c,y,x: t*80+z*20+c*8+y*2+x,
                                    (2,3,2,4,5),dtype=int).astype(np.uint8)
        axes = "YXTCZ"
        array = np.transpose(canonical, [xyzct.AXES.index(a) for a in axes])
        path = self.root/"input.npy"
        np.save(path,array)
        out=self.root/"planes"
        manifest=xyzct.export_planes(path,out,axes=axes,series=None,dna_channel=1,marker_channel=2,
                                     t_selection="2",z_selection="3,1",page_planes=1,tile=64)
        self.assertEqual(manifest["canonical_shape"],[2,3,2,4,5])
        self.assertEqual([p["plane_id"] for p in manifest["planes"]],["t0002_z0001","t0002_z0003"])
        self.assertEqual(len(manifest["montages"]),2)
        self.assertEqual(manifest["source"]["sha256"],hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(manifest["source"]["calibration"],{})
        for plane in manifest["planes"]:
            t,z=plane["t"],plane["z"]
            self.assertEqual((plane["width"],plane["height"]),(5,4))
            for role,ch in (("DNA",1),("marker",2)):
                info=plane["files"][role]
                self.assertEqual(info["c"],ch)
                png=out/info["path"]
                with Image.open(png) as im:
                    np.testing.assert_array_equal(np.array(im),canonical[t-1,z-1,ch-1])
                self.assertEqual(info["sha256"],hashlib.sha256(png.read_bytes()).hexdigest())
        self.assertEqual(json.loads((out/"manifest.json").read_text()),manifest)
        for sheet in manifest["montages"]:
            with Image.open(out/sheet["path"]) as im:
                self.assertEqual(im.size,(sheet["width"],sheet["height"]))

    def test_single_plane_16bit_normalization_and_missing_axes(self):
        image=np.arange(75,dtype=np.uint16).reshape(5,15)*500
        path=self.root/"a.npy"; np.save(path,image)
        out=self.root/"a"
        manifest=xyzct.export_planes(path,out,axes="YX",series=None,dna_channel=1,marker_channel=None,tile=64)
        self.assertEqual(manifest["canonical_shape"],[1,1,1,5,15])
        self.assertEqual(len(manifest["planes"]),1)
        self.assertEqual(set(manifest["planes"][0]["files"]),{"DNA"})
        png=out/"planes/t0001_z0001/DNA.png"
        with Image.open(png) as im:
            expected=xyzct.to_uint8(image,manifest["normalization"]["DNA"])
            np.testing.assert_array_equal(np.array(im),expected)
            self.assertEqual(im.size,(15,5))
        self.assertEqual(manifest["spatial_transform"]["resampling"],False)

    def test_normalization_shared_across_selected_planes(self):
        a=np.array([[[0, 100], [200, 300]], [[300,400],[500,600]]],dtype=np.uint16)
        path=self.root/"z.npy"; np.save(path,a)
        m=xyzct.export_planes(path,self.root/"z",axes="ZYX",series=None,dna_channel=1,marker_channel=None,tile=64)
        # The repeated 300 value must map to identical output intensity.
        with Image.open(self.root/"z/planes/t0001_z0001/DNA.png") as p1, Image.open(self.root/"z/planes/t0001_z0002/DNA.png") as p2:
            self.assertEqual(np.array(p1)[1,1],np.array(p2)[0,0])
        self.assertEqual(m["normalization"]["DNA"]["scope"],"same channel across selected Z/T planes")

    def test_invalid_axes_indices_and_no_overwrite(self):
        path=self.root/"input.npy"; np.save(path,np.ones((2,3,4),np.uint8))
        base=dict(source=path,axes="CYX",series=None,dna_channel=1,marker_channel=None,tile=64)
        for kwargs in ({"axes":None},{"axes":"YYX"},{"axes":"XYZQ"},{"marker_channel":1},{"dna_channel":0},
                       {"z_selection":"2"},{"t_selection":"0"},{"marker_channel":3}):
            out=self.root/"bad"
            with self.assertRaises(ValueError):
                xyzct.export_planes(out=out,**{**base,**kwargs})
            self.assertFalse(out.exists())
        out=self.root/"existing";out.mkdir()
        marker=out/"keep.txt";marker.write_text("preserve")
        with self.assertRaises(ValueError):
            xyzct.export_planes(out=out,**base)
        self.assertEqual(marker.read_text(),"preserve")

    def test_nonfinite_refused_before_destination_creation(self):
        path=self.root/"nan.npy"; np.save(path,np.array([[0.,float("nan")]]))
        out=self.root/"bad"
        with self.assertRaises(ValueError):
            xyzct.export_planes(path,out,axes="YX",series=None,dna_channel=1,marker_channel=None,tile=64)
        self.assertFalse(out.exists())

    def test_ome_metadata_dimension_guard_and_no_guessed_units(self):
        xml='''<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06"><Image><Pixels SizeX="5" SizeY="4" SizeZ="3" SizeT="2" SizeC="2" PhysicalSizeX="0.25" PhysicalSizeXUnit="µm" PhysicalSizeY="0.25" PhysicalSizeZ="-1" PhysicalSizeZUnit="µm" TimeIncrement="2" TimeIncrementUnit="s"/></Image></OME>'''
        m=xyzct.ome_calibration(xml,0,"TZCYX",(2,3,2,4,5))
        self.assertEqual(set(m),{"X","T"})
        self.assertEqual(m["X"]["value"],0.25)
        self.assertEqual(xyzct.ome_calibration(xml,0,"TZCYX",(2,3,2,4,6)),{})
        self.assertEqual(xyzct.ome_calibration("<broken",0,"TZCYX",(2,3,2,4,5)),{})

    def test_all_channels_keep_original_positions(self):
        a=np.stack([np.full((5,8),c,np.uint8) for c in range(4)])
        source=self.root/"a.npy";np.save(source,a)
        out=self.root/"all"
        m=xyzct.export_planes(source,out,axes="CYX",series=None,dna_channel=3,marker_channel=1,
                              all_channels=True,tile=64,montage_mode="separate")
        self.assertEqual(m["selected"]["channels"],{"DNA":3,"marker":1,"C2":2,"C4":4})
        for role,c in m["selected"]["channels"].items():
            info=m["planes"][0]["files"][role]
            self.assertEqual(info["c"],c)
            with Image.open(out/info["path"]) as im:
                np.testing.assert_array_equal(np.array(im),a[c-1])
        loc=m["montages"][0]["locations"][0]["channel_thumbnails"]
        self.assertEqual(set(loc),{"DNA","marker","C2","C4"})

    def test_plain_tiff_gray_cli(self):
        image=np.arange(32,dtype=np.uint8).reshape(4,8)
        source=self.root/"single.tif"
        Image.fromarray(image).save(source)
        out=self.root/"tiff-export"
        call=subprocess.run([sys.executable,str(ROOT/"xyzct.py"),str(source),"--dna-channel","1",
                             "--out",str(out),"--tile","64"],capture_output=True,text=True)
        self.assertEqual(call.returncode,0,call.stderr)
        with Image.open(out/"planes/t0001_z0001/DNA.png") as im:
            np.testing.assert_array_equal(np.array(im),image)

    def test_optional_tifffile_hyperstack(self):
        try:
            import tifffile
        except ImportError:
            self.skipTest("tifffile is an optional dependency, not installed")
        array=np.fromfunction(lambda t,z,c,y,x:t*80+z*20+c*8+y+x,(2,3,2,4,5),dtype=int).astype(np.uint8)
        source=self.root/"a.ome.tif"
        tifffile.imwrite(source,array,ome=True,metadata={"axes":"TZCYX","PhysicalSizeX":0.4,
                                                        "PhysicalSizeXUnit":"µm",
                                                        "PhysicalSizeY":0.4,"PhysicalSizeYUnit":"µm"},
                         photometric="minisblack")
        out=self.root/"ome"
        m=xyzct.export_planes(source,out,axes=None,series=None,dna_channel=1,marker_channel=2,
                              t_selection="2",z_selection="3",tile=64)
        p=m["planes"][0]
        self.assertEqual((p["z"],p["t"]),(3,2))
        with Image.open(out/p["files"]["marker"]["path"]) as im:
            np.testing.assert_array_equal(np.array(im),array[1,2,1])
        self.assertEqual(m["source"]["calibration"]["X"]["value"],0.4)


if __name__=="__main__":
    unittest.main()
