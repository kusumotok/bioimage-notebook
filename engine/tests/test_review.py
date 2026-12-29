import tempfile, unittest, json, sys
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import draft,review
class ReviewTest(unittest.TestCase):
    def setup_run(self,root,hybrid=False):
        a=np.zeros((128,128),np.uint8);a[24:36,24:36]=200;a[82:95,82:95]=120
        run=root/'r';draft.make_run(run,a)
        folder=run
        if hybrid:
            routes=root/'routes.json';routes.write_text(json.dumps({'routes':[{'x':8,'y':8,'size':64,'halo':8,'reason':'test'}]}))
            draft.make_crops(run,routes);folder=run/'crops/r01'
        d=draft.read_gray(folder/'source_preview/DNA.png');rgb=np.zeros((*d.shape,3),np.uint8);rgb[d>0]=(240,20,20)
        raw=root/'mask.png';Image.fromarray(rgb).save(raw);draft.decode_result(folder,raw)
        return run
    def test_full_review_preserves_labels_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=self.setup_run(Path(tmp));before=draft.sha(run/'generated/draft_labels.tif')
            review.prepare(run);dest=run/'visual_review'
            self.assertTrue((dest/'full_compare.png').exists())
            a=draft.load_json(dest/'advice_template.json')
            a['regions'][0].update(direction='favor_classical',difference='small',evidence='nuclear position',reproducibility_tradeoff='minor')
            a['whole_plane'].update(direction='keep_classical',reason='similar',suggested_classical_change='none')
            draft.write_json(dest/'advice.json',a);review.validate(run,dest/'advice.json')
            self.assertEqual(before,draft.sha(run/'generated/draft_labels.tif'))
            self.assertFalse((run/'hybrid').exists())
    def test_hybrid_review_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=self.setup_run(Path(tmp),True);review.prepare(run);dest=run/'visual_review'
            self.assertTrue((dest/'r01_compare.png').exists())
            a=draft.load_json(dest/'advice_template.json')
            a['regions'][0].update(direction='favor_nb',difference='large',evidence='visual',reproducibility_tradeoff='tradeoff')
            a['whole_plane'].update(direction='recalibrate_classical',reason='may be systematic',suggested_classical_change='compare candidate')
            draft.write_json(dest/'advice.json',a)
            with (run/'crops/r01/generated/raw.png').open('ab') as f:f.write(b'x')
            with self.assertRaises(ValueError):review.validate(run,dest/'advice.json')
    def test_missing_generation_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp)/'r';a=np.zeros((64,64),np.uint8);a[20:30,20:30]=180
            draft.make_run(r,a);review.prepare(r)
            self.assertEqual(draft.load_json(r/'visual_review/review_inputs.json')['routes'][0]['status'],'missing generation')
if __name__=='__main__':unittest.main()
