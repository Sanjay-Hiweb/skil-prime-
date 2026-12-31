"""A local Manim template using Unicode text and animated geometry, no LaTeX."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from manim import (AnimationGroup, Circle, Create, FadeIn, Scene, Text, UP, VGroup, tempconfig)


def render(path):
    spec = json.loads(path.read_text(encoding='utf8'))
    duration = spec['frames'] / spec['fps']

    class Motion(Scene):
        def construct(self):
            w = self.camera.frame_width
            h = self.camera.frame_height
            brand = Text(spec['brand'], font_size=26, color='#F4F6F9')
            brand.scale_to_fit_width(min(w*.76, brand.width))
            brand.to_edge(UP, buff=.6)
            # Wrap long literals on the generated canvas without interpreting markup.
            import textwrap
            words = '\n'.join(textwrap.wrap(spec['text'], width=23 if w<h else 44))
            title = Text(words, font_size=42, color='#F4F6F9')
            title.scale_to_fit_width(min(w*.8, title.width))
            if title.height > h*.32:
                title.scale_to_fit_height(h*.32)
            title.move_to([0,-h*.29,0])
            rings = VGroup(*[Circle(radius=.35+i*.25, color=spec['accent'], stroke_width=2+i*.35)
                             for i in range(6)])
            rings.scale_to_fit_width(min(w*.72, h*.38))
            rings.move_to([0,h*.1,0])
            self.add(brand)
            self.play(AnimationGroup(*[Create(c) for c in rings], FadeIn(title),lag_ratio=.1),
                      run_time=duration*.7)
            self.wait(duration*.3)

    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        with tempconfig(dict(pixel_width=spec['width'],pixel_height=spec['height'],
                             frame_rate=spec['fps'],frame_width=8*spec['width']/spec['height'],
                             frame_height=8,media_dir=tmp,output_file='motion',format='mp4',
                             background_color='#101929',disable_caching=True,write_to_movie=True,
                             preview=False,verbosity='WARNING')):
            s = Motion()
            s.render()
            video = s.renderer.file_writer.movie_file_path
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(video),'-vf',
                        f"fps={spec['fps']},tpad=stop_mode=clone:stop_duration=1",
                        '-frames:v',str(spec['frames']),str(path.parent/'f%04d.png')],check=True)


if __name__ == '__main__':
    render(Path(sys.argv[1]).resolve())
