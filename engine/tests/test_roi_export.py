import os,sys,subprocess,tempfile,unittest,zipfile
from pathlib import Path
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
class RoiExportTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("IMAGEJ_JAR"),"Set IMAGEJ_JAR to installed ImageJ jar")
    def test_roundtrip_hole_touch_disconnected_edge_positions(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp);a=np.zeros((64,64),np.uint16)
            a[4:18,4:16]=1;a[4:18,16:30]=2;a[23:44,8:30]=3;a[29:35,14:22]=0
            a[47:55,4:12]=4;a[48:56,20:27]=4;a[32:46,55:64]=5
            Image.fromarray(a).save(p/'labels.tif')
            cmd=[os.environ.get("JAVA","java"),"-Djava.awt.headless=true","-cp",os.pathsep.join([str(ROOT/'labels_to_rois.jar'),os.environ['IMAGEJ_JAR']]),"LabelsToRois",str(p/'labels.tif'),str(p/'rois.zip'),"0","3","2","11","17"]
            subprocess.run(cmd,check=True,capture_output=True)
            with zipfile.ZipFile(p/'rois.zip') as z:
                self.assertEqual(len(z.namelist()),5);self.assertIsNone(z.testzip())
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
if __name__=="__main__":unittest.main()
