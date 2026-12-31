"""Frame-accurate planning and local rendering contracts."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from timeline import plan, subtitles
from renderers import graphics

ROOT = Path(__file__).resolve().parents[1]


class TimelineTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.assets = Path(scratch.name)

    def test_total_duration_no_drift(self):
        for fps in (24, 25, 30):
            p = plan({'fps': fps, 'seconds': 7.13, 'script': 'One. Two. Three.'}, self.assets)
            self.assertEqual(p['frames'], round(7.13*fps))
            self.assertEqual(sum(s['frames'] for s in p['shots']), p['frames'])
            self.assertEqual(p['shots'][2]['start'], p['shots'][0]['frames'] + p['shots'][1]['frames'])
            self.assertIn('00:00:00,000 -->', subtitles(p))

    def test_half_second_at_25_fps(self):
        p = plan({'fps':25,'seconds':1,'script':'First. Second.'}, self.assets)
        self.assertEqual([s['frames'] for s in p['shots']], [12,13])

    def test_script_to_templates(self):
        p = plan({'script':'Macro droplets. Show a bottle. Rotate. Finish.'}, self.assets)
        self.assertEqual([s['kind'] for s in p['shots']], ['macro','bottle','orbit','type'])

    def test_assets_confined(self):
        (self.assets/'safe.png').write_bytes(b'asset')
        for name in ('../safe.png', '/etc/passwd', 'safe.png/evil', 'safe.png\n'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                plan({'shots':[{'kind':'image','text':'Title','asset':name}]}, self.assets)
        with tempfile.TemporaryDirectory() as outside:
            remote = Path(outside)/'remote.png'; remote.touch()
            try:
                (self.assets/'link.png').symlink_to(remote)
            except OSError:
                return # Windows without Developer Mode
            with self.assertRaises(ValueError):
                plan({'shots':[{'kind':'image','text':'Title','asset':'link.png'}]}, self.assets)
        p=plan({'shots':[{'kind':'image','text':'Title','asset':'safe.png'}]},self.assets)
        self.assertEqual(p['shots'][0]['asset'],'safe.png')

    def test_bad_inputs(self):
        invalid = [None, {}, {'script':'A','unknown':True}, {'script':'A','fps':True},
                   {'script':'A','seconds':float('nan')}, {'script':'A','accent':'yellow'},
                   {'shots':[{'kind':'chart','text':'Bad','values':[float('inf')]}]},
                   {'script':'A','seconds':1,'shots':[]}, {'script':'A','audio':'x.wav','voice':'x.onnx'},
                   {'shots':[{'kind':'type','text':'A','seconds':121}]}]
        for req in invalid:
            with self.subTest(req=req),self.assertRaises(ValueError):
                plan(req,self.assets)

    def test_caption_ranges_and_formats(self):
        for fmt in ('vertical','wide','square'):
            p=plan({'format':fmt,'quality':'full','seconds':3,'script':'Line one. Line two.'},self.assets)
            self.assertEqual((p['width'],p['height']),{'vertical':(1080,1920),'wide':(1920,1080),'square':(1080,1080)}[fmt])
            self.assertIn('00:00:01,500 --> 00:00:03,000',subtitles(p))


class RendererTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def test_graphics_real_frames_all_ratios(self):
        from PIL import Image, ImageChops
        for fmt in ('vertical','wide','square'):
            for kind in ('type','chart'):
                with self.subTest(format=fmt,kind=kind):
                    shot = dict(kind=kind,text='A clear animated title with an unusuallylongunbrokenword',seconds=1)
                    if kind=='chart': shot['values']=[-12,0,9,20.987654321122334]
                    p=plan({'format':fmt,'shots':[shot]},self.root)
                    scene=dict(p,**p['shots'][0]);scene['frames']=3
                    d=self.root/f'{kind}-{fmt}';d.mkdir();path=d/'scene.json'
                    path.write_text(json.dumps(scene));graphics.render(path)
                    images=sorted(d.glob('f*.png'))
                    self.assertEqual(len(images),3)
                    with Image.open(images[0]) as a,Image.open(images[-1]) as b:
                        self.assertEqual(a.size,(p['width'],p['height']))
                        self.assertIsNotNone(ImageChops.difference(a.convert("RGB"),b.convert("RGB")).getbbox())

    @unittest.skipUnless(shutil.which('blender') and os.getenv('RW_TEST_BLENDER')=='1','set RW_TEST_BLENDER=1 for Blender smoke')
    def test_blender_actual_frames(self):
        from PIL import Image, ImageChops
        p=plan({'script':'Sparkling sunshine.'},self.root)
        scene=dict(p,**p['shots'][0]);scene['frames']=2
        path=self.root/'scene.json';path.write_text(json.dumps(scene))
        env=dict(os.environ); env.pop('RW_STILL',None)
        subprocess.run(['blender','-b','--factory-startup','--disable-autoexec','--python-exit-code','1','-t','2','--python',str(ROOT/'renderers'/'studio.py'),'--',str(path)],env=env,check=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
        self.assertTrue((self.root/'shot.blend').exists())
        images=sorted(self.root.glob('f*.png'))
        self.assertEqual(len(images),2)
        with Image.open(images[0]) as a,Image.open(images[-1]) as b:
            self.assertEqual(a.size,(360,640));self.assertIsNotNone(ImageChops.difference(a.convert("RGB"),b.convert("RGB")).getbbox())


if __name__=='__main__': unittest.main()
