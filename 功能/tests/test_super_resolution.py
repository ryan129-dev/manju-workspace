"""Exercise frame timing and output geometry without a cloud service or shared assets."""
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest

from server import super_resolution as sr
from server.store import Problem
from server.video_quality import check_video


class SizingTests(unittest.TestCase):
    def test_fit(self):
        for source,target in [((854,480),(1920,1080)),((480,854),(1080,1920)),
                              ((992,432),(1920,836)),((1280,720),(1920,1080)),
                              ((720,720),(1080,1080)),((640,480),(1440,1080))]:
            self.assertEqual(sr.output_size(*source),target)
        for dims in [(1920,1080),(1080,1920),(1920,800),(1080,1080),(0,480),(None,20)]:
            with self.assertRaises(Problem):
                sr.output_size(*dims)

    def test_preserve_cadence(self):
        for fps,label in [(24,'24'),(60,'60'),(24000/1001,'24000/1001')]:
            times=[round(i/fps,6) for i in range(10)]
            self.assertEqual(sr._clock(times,round(10/fps,6),None),(label,'',[]))
        with tempfile.TemporaryDirectory() as folder:
            data=sr._clock([0,.041667,.125,.166667],.208333,Path(folder))
            self.assertIn('fsync',data[1])
            self.assertIn('2 125000 1/1000000',(Path(folder)/'timeline.txt').read_text())


class SystemScaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            sr.engine()
        except Problem as e:
            raise unittest.SkipTest(str(e)) from e

    def clip(self,size,*,combined=False,silent=False,fps=24,vfr=False):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            src=root/'source.mp4'
            ff=shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
            args=[ff,'-v','error','-nostdin','-f','lavfi','-i',f'testsrc2=s={size}:r={fps}:d=0.5']
            if not silent:
                args+=['-f','lavfi','-i','sine=frequency=420:duration=0.5','-f','lavfi','-i',
                       'sine=frequency=880:duration=0.5','-map','0:v','-map','1:a','-map','2:a','-c:a','aac',
                       '-metadata:s:a:0','handler_name=Original','-metadata:s:a:1','handler_name=Alternate']
            if vfr:
                args+=['-vf',"select='not(eq(n,3))'",'-fps_mode','vfr']
            sp.run([*args,'-c:v','libx264','-pix_fmt','yuv420p',src],check=True)
            info,metrics=sr.enhance(src,root,lambda *_:None,fps60=combined)
            qc=check_video(root/'video.mp4',src)
            self.assertEqual((info['width'],info['height']),sr.output_size(*map(int,size.split('x'))))
            self.assertEqual(qc['frames'],30 if combined else fps//2-int(vfr))
            self.assertEqual(qc['audioTracks'],0 if silent else 2)
            self.assertEqual(qc['constantCadence'],not vfr)
            self.assertTrue(qc['sameAudio'])
            if not silent:
                names=sp.check_output([shutil.which('ffprobe') or '/opt/homebrew/bin/ffprobe',
                    '-v','error','-select_streams','a','-show_entries','stream_tags=handler_name',
                    '-of','csv=p=0',root/'video.mp4'],text=True)
                self.assertEqual(names.splitlines(),['Original','Alternate'])
            self.assertIn(metrics['scaleFactor'],[1.5,2])
            self.assertTrue((root/'poster.jpg').is_file())
            return metrics

    def test_hd_landscape(self):
        self.clip('854x480')

    def test_wide_and_portrait(self):
        self.clip('992x432',fps=60,silent=True)
        self.clip('480x854',silent=True)

    def test_irregular_intervals(self):
        self.clip('1280x720',vfr=True)

    def test_combined(self):
        self.assertGreater(self.clip('854x480',combined=True)['insertedFrames'],0)
