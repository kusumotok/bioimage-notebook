import contextlib, hashlib, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'engine'))
import adaptive,stack_adaptive as stack
class NotebookTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        self.image=self.d/'signal.png'
        ar=np.fromfunction(lambda y,x:(3*y+x)%251,(144,192)).astype(np.uint8)
        Image.fromarray(ar).save(self.image)
        self.note='Trace bright puncta only; retain touching candidates as uncertain.'
    def call(self,*args,ok=True):
        r=subprocess.run([sys.executable,'-B',*map(str,args)],capture_output=True,text=True)
        self.assertEqual(r.returncode,0 if ok else 2,r.stdout+r.stderr);return r
    def nb(self,*a,**k):return self.call(ROOT/'notebook.py',*a,**k)
    def generic(self,p):
        txt=p.read_text();self.assertIn(self.note,txt)
        self.assertIn('Fill every target instance with exactly one uniform RGB color throughout its interior. Do not reproduce internal textures, brightness variations, or substructures as separate label colors.',txt)
        for leak in ('whole-cell','whole cell','nuclear size','cytoplasm','DNA nuclei'):self.assertNotIn(leak,txt)
    def test_index_does_not_dump_cards(self):
        expected=sorted(f'{p.parent.name}@{p.read_text().strip()}' for p in (ROOT/'subskills').glob('*/CURRENT'))
        self.assertCountEqual(self.nb('list','--index').stdout.splitlines(),expected)
        self.assertIn('cell-outline@0.1.1',expected)
        self.assertIn('--cue unstained-cytoplasm',self.nb('list').stdout)
    def test_documented_provisional_card_is_discovered_but_not_injected(self):
        import re, shutil
        # Exercise the copyable schema in a private registry, never the real working tree.
        repo=self.d/'repo';repo.mkdir()
        shutil.copy2(ROOT/'notebook.py',repo/'notebook.py')
        shutil.copytree(ROOT/'engine',repo/'engine')
        shutil.copytree(ROOT/'subskills',repo/'subskills')
        def cli(*args):return self.call(repo/'notebook.py',*args)
        guide=(ROOT/'notebook/updating.md').read_text()
        j=json.loads(re.search(r'```json\s*(.*?)\s*```',guide,re.S).group(1))
        profile=j['id'];v=j['version'];cue=j['cues'][0];d=repo/'subskills'/profile
        d.mkdir();(d/'SUBSKILL.md').write_text('Synthetic peaks only; not microscopy.')
        (d/cue['evidence']).write_text('Synthetic fixture: examples/make_demo.py; flat merged peaks excluded.')
        (d/(v+'.json')).write_text(json.dumps(j));(d/'CURRENT').write_text(v+'\n')
        self.assertIn(profile+'@'+v,cli('list','--index').stdout.splitlines())
        def freeze(name,*selection):
            r=self.d/name
            cli('xy',r,'--image',self.image,'--channel-name','synthetic signal',*selection)
            return r
        def prompt(r):return (r/'adaptive/PROMPT_FULL.txt').read_text()
        def body(r):return json.loads((r/'notebook-task.json').read_text())['body']
        r=freeze('selected','--profile',profile+'@'+v,'--cue',cue['id'])
        self.assertEqual(body(r)['subskill']['status'],'provisional')
        self.assertEqual(body(r)['target'],j['target']);self.assertIn(cue['text'],prompt(r))
        snap=(r/'notebook-task.json').read_bytes(),prompt(r)
        new=json.loads(json.dumps(j));new['version']='0.1.1';newcue=new['cues'][0]
        newcue.update(text='Alternative temporary cue for the synthetic fixture.',evidence='second.md')
        (d/'second.md').write_text('Separate fixture note; not approved.')
        (d/'0.1.1.json').write_text(json.dumps(new))
        alt=freeze('new','--profile',profile+'@0.1.1','--cue',cue['id'])
        self.assertIn(newcue['text'],prompt(alt))
        base=freeze('base','--profile',profile)
        self.assertEqual(body(base)['subskill']['version'],v);self.assertEqual(body(base)['cues'],[])
        self.assertNotIn(cue['text'],prompt(base));self.assertNotIn(newcue['text'],prompt(base))
        other=freeze('unrelated','--target','Trace synthetic rings.')
        self.assertIsNone(body(other)['subskill']);self.assertNotIn(j['target'],prompt(other))
        self.assertEqual(snap,((r/'notebook-task.json').read_bytes(),prompt(r)))
    def test_seed_is_optional_and_reproducible(self):
        r1=self.d/'no-cue';r2=self.d/'with-cue'
        for run,ext in [(r1,[]),(r2,['--cue','unstained-cytoplasm'])]:
            self.nb('xy',run,'--image',self.image,'--channel-name','DNA','--profile','cell-outline@0.1.0',*ext)
        cue=json.loads((ROOT/'subskills/cell-outline/0.1.0.json').read_text())['cues'][0]['text']
        self.assertNotIn(cue,(r1/'adaptive/PROMPT_FULL.txt').read_text());self.assertIn(cue,(r2/'adaptive/PROMPT_FULL.txt').read_text())
        b=json.loads((r2/'notebook-task.json').read_text())['body']
        self.assertEqual(b['subskill']['sha256'],hashlib.sha256((ROOT/'subskills/cell-outline/0.1.0.json').read_bytes()).hexdigest())
        self.assertEqual(b['cues'][0]['evidence_sha256'],hashlib.sha256((ROOT/'subskills/cell-outline/evidence.md').read_bytes()).hexdigest())
    def test_current_whole_cell_target_infers_unstained_regions_without_cue(self):
        old=self.d/'old-cell';new=self.d/'current-cell';other=self.d/'nuclei-only'
        self.nb('xy',old,'--image',self.image,'--profile','cell-outline@0.1.0')
        self.nb('xy',new,'--image',self.image,'--profile','cell-outline')
        self.nb('xy',other,'--image',self.image,'--target','Outline nuclei only.')
        card=json.loads((ROOT/'subskills/cell-outline/0.1.1.json').read_text())
        task=json.loads((new/'notebook-task.json').read_text())['body']
        prompt=(new/'adaptive/PROMPT_FULL.txt').read_text()
        self.assertEqual(task['subskill']['version'],'0.1.1')
        self.assertEqual(task['cues'],[])
        self.assertIn(card['target'],prompt)
        self.assertIn('unstained or weakly stained regions',prompt)
        self.assertNotIn(card['cues'][0]['text'],prompt)
        self.assertNotIn(card['target'],(old/'adaptive/PROMPT_FULL.txt').read_text())
        self.assertNotIn(card['target'],(other/'adaptive/PROMPT_FULL.txt').read_text())
        self.assertNotIn('unstained or weakly stained regions',(other/'adaptive/PROMPT_FULL.txt').read_text())
    def test_generic_three_routes_full_and_selected_crops(self):
        src=self.d/'shape.npy';ar=np.fromfunction(lambda z,y,x:(z*17+y+x)%255,(2,144,192)).astype('uint8')
        np.save(src,ar);im=self.d/'img.png';Image.fromarray(ar[0]).save(im)
        ex=self.d/'export'
        self.call(ROOT/'engine/xyzct.py',src,'--axes','ZYX','--dna-channel','1','--channel-map','1:dye:#00FF00','--out',ex,'--tile','192')
        for mode,opts in [('xy',['--image',im,'--channel-name','dye']),('slices',['--export',ex]),('projection',['--export',ex,'--t','1','--same-fov'])]:
            r=self.d/mode;self.nb(mode,r,'--target',self.note,*opts)
            isstack=mode=='slices';area=r if isstack else r/'adaptive';self.generic(area/'PROMPT_FULL.txt')
            m=json.loads((r/'manifest.json').read_text());side=m['canvas']['size']
            raw=Image.new('RGB',(side,side));d=ImageDraw.Draw(raw)
            if isstack:_,b=next(stack.geometry(m));x,y=b[:2]
            else:x,y=m['canvas']['left'],m['canvas']['top']
            d.rectangle((x+26,y+26,x+70,y+70),outline='magenta',width=3);d.ellipse((x+40,y+40,x+55,y+55),fill='orange')
            f=self.d/(mode+'.png');raw.save(f);engine=r/('stack_adaptive.py' if isstack else 'adaptive.py')
            self.call(engine,'scan',r,f,'--allow-unverified');self.call(engine,'select',r,'--approve','r01')
            self.generic(area/'selected/r01/PROMPT_CROP.txt')
            # Receipt from an intentionally synthetic tool fixture; preserve exact route and input order.
            spec=json.loads(self.call(engine,'receipt-spec',r,'--route','r01').stdout)
            names=[Path(v['path']).name for v in spec['inputs']]
            self.assertEqual(names,['composite.png'] if mode=='slices' else ['primary_projection.png','reference_Z_montage.png'] if mode=='projection' else ['DNA.png'])
            ref=self.d/(mode+'-crop.png');sim=Image.new('RGB',(96,96));ImageDraw.Draw(sim).rectangle((30,30,60,60),fill='green');sim.save(ref)
            rc=self.d/(mode+'-rc.json');rc.write_text(json.dumps(dict(schema='nb-generation-receipt-v1',request=spec,observed=dict(status='success',ordered_input_sha256=[v['sha256'] for v in spec['inputs']],prompt_sha256=spec['prompt_sha256'],raw_sha256=hashlib.sha256(ref.read_bytes()).hexdigest(),tool='synthetic fixture',call_log_ref='test-only'))))
            self.call(engine,'decode-crop',r,'r01',ref,ok=False)
            self.call(engine,'decode-crop',r,'r01',ref,'--receipt',rc)

            if isstack or mode=='projection':
                for prompt in (area/'PROMPT_FULL.txt',area/'selected/r01/PROMPT_CROP.txt'):
                    txt=prompt.read_text();self.assertIn('G=dye (C1',txt);self.assertIn('B=unused',txt);self.assertNotIn('F-actin',txt);self.assertNotIn('mixes toward',txt);self.assertNotIn('colocalization',txt)
            self.assertNotIn('whole-cell',(r/'GEMINI.md').read_text())
    def test_unknown_volume_and_tampering_stop(self):
        self.nb('volume',self.d/'x','--target','puncta',ok=False)
        self.nb('xy',self.d/'y','--profile','cell-outline','--cue','nonexistent','--image',self.image,ok=False)
        self.assertFalse((self.d/'x').exists());self.assertFalse((self.d/'y').exists())
        r=self.d/'z';self.nb('xy',r,'--target',self.note,'--image',self.image)
        q=json.loads((r/'notebook-task.json').read_text());q['body']['target']='changed'
        (r/'notebook-task.json').write_text(json.dumps(q));self.nb('observe',r,'--observation','bad','--by','model','--out',self.d/'notes',ok=False)
        self.assertFalse((self.d/'notes').exists())
    def test_precomposited_xy_real_and_custom_mapping_full_crop_pixels(self):
        a=np.zeros((160,192,3),dtype=np.uint8);a[12:115,28:93,1]=177;a[26:110,60:120,2]=229
        path=self.d/'rgb.png';Image.fromarray(a).save(path)
        for i,terms in enumerate([['R=unused','G=F-actin','B=DNA (nuclei)'],['B=unknown','G=tag Q','R=probe X']]):
            r=self.d/f'composite{i}';self.nb('xy',r,'--image',path,'--target','trace visible signal','--rgb-map',*terms)
            area=r/'adaptive';np.testing.assert_array_equal(np.array(Image.open(r/'source_preview/composite.png')),a)
            np.testing.assert_array_equal(np.array(Image.open(r/'input/composite.png'))[16:176],a)
            canvas=Image.new('RGB',(192,192));d=ImageDraw.Draw(canvas);d.rectangle((42,52,88,98),outline='magenta',width=3);d.ellipse((58,66,75,87),fill='orange')
            mask=self.d/f'raw{i}.png';canvas.save(mask)
            self.call(r/'adaptive.py','scan',r,mask,'--allow-unverified');self.call(r/'adaptive.py','select',r,'--approve','r01');c=area/'selected/r01'
            x,y,X,Y=json.loads((c/'manifest.json').read_text())['route']['crop_xyxy']
            np.testing.assert_array_equal(np.array(Image.open(c/'composite.png')),a[y:Y,x:X])
            self.call(r/'adaptive.py','merge',r)
            for prompt in (area/'PROMPT_FULL.txt',c/'PROMPT_CROP.txt'):
                t=prompt.read_text()
                for term in terms:self.assertIn(term,t)
                if i:self.assertNotIn('F-actin',t);self.assertNotIn('nuclei',t)
                if not i:self.assertIn('G+B mixes toward cyan',t)
                else:self.assertNotIn('mixes toward',t)
                self.assertNotIn('whole-cell',t)
        for bad in [['R=x','R=x','B=x'],['R=x','U=x','B=x']]:
            self.nb('xy',self.d/'bad','--image',path,'--target','objects','--rgb-map',*bad,ok=False)
        self.nb('xy',self.d/'bad2','--image',self.image,'--target','objects','--rgb-map','R=x','G=y','B=z',ok=False)
        self.nb('xy',self.d/'bad3','--image',path,'--target','objects',ok=False)
    def test_notebook_observation_does_not_promote(self):
        r=self.d/'r';self.nb('xy',r,'--profile','cell-outline','--image',self.image)
        snapshot=(r/'notebook-task.json').read_bytes();p=ROOT/'subskills/cell-outline/0.1.0.json';before=p.read_bytes()
        self.nb('observe',r,'--observation','ambiguous region beside adjacent signal','--by','model','--out',self.d/'notes')
        (note,)=list((self.d/'notes').glob('*.md'));self.assertIn('proposed',note.read_text());self.assertEqual(snapshot,(r/'notebook-task.json').read_bytes());self.assertEqual(before,p.read_bytes())
if __name__=='__main__':unittest.main()
