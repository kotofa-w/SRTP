"""Local-only rendering protocol tests; integration separately uses real Windows/WSL graphics."""
import json
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import desktop_cpu_transport as wire
import desktop_render_backend as status


def packet(seq, contents=b'test'):
    return wire.HEADER.pack(wire.MAGIC,seq,len(contents))+contents


class RendererWireTests(unittest.TestCase):
    def test_fragmented_header_then_frame(self):
        reader=wire.FrameDecoder()
        data=packet(0,b'actual-backend')+packet(9,b'jpeg')
        seen=[]
        for i in range(0,len(data),3):
            seen.extend(reader.feed(data[i:i+3]))
        self.assertEqual(seen,[(0,b'actual-backend'),(9,b'jpeg')])

    def test_bad_magic_truncated_oversize_and_greeting_order(self):
        for invalid in (b'X'+packet(0)[1:],packet(1),wire.HEADER.pack(wire.MAGIC,0,wire.MAX_GREETING+1),
                        wire.HEADER.pack(wire.MAGIC,0,0)):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                wire.FrameDecoder().feed(invalid)
        self.assertEqual(wire.FrameDecoder().feed(packet(0)[:-1]),[])
        d=wire.FrameDecoder()
        d.feed(packet(0))
        with self.assertRaises(ValueError): d.feed(packet(0))
        with self.assertRaises(ValueError): d.feed(wire.HEADER.pack(wire.MAGIC,1,wire.MAX_JPEG+1))

    def test_request_finite_and_nonzero(self):
        for invalid in (0,2**32):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                wire.request_frame(invalid,0,[],[125,-26,.94])
        with self.assertRaises(ValueError):
            wire.request_frame(1,0,[float('nan')],[125,-26,.94])
        p=wire.request_frame(55,1,[1,2],[125,-26,.94])
        self.assertTrue(p.endswith(b'\n'))
        self.assertEqual(json.loads(p),dict(seq=55,t=1.,pose=[1.,2.],camera=[125.,-26.,.94]))

    def test_greeting_checks_version_shape_dimensions_software(self):
        fixture=dict(vendor='Mesa',renderer='llvmpipe',version='4.5',mujoco='3.3.6',size=[640,410],shape=[22,20,0])
        m=SimpleNamespace(nq=22,nv=20,na=0)
        with patch.dict(sys.modules,{'mujoco': SimpleNamespace(__version__='3.3.6')}):
            self.assertEqual(wire.parse_greeting(json.dumps(fixture),m),fixture)
            for changes in (dict(shape=[22,21,0]),dict(size=[640,480]),dict(mujoco='3.3.5'),
                            dict(renderer='NVIDIA GeForce RTX'),dict(vendor=None)):
                with self.subTest(changes=changes),self.assertRaises(ValueError):
                    wire.parse_greeting(json.dumps(dict(fixture,**changes)),m)

    def test_actual_context_receipt_never_takes_vendor_alone(self):
        self.assertEqual(status.classify_context('NVIDIA Corporation','NVIDIA GeForce RTX 5060 Laptop GPU'),'rtx')
        self.assertNotEqual(status.classify_context('NVIDIA Corporation','NVIDIA GeForce GTX'), 'rtx')
        self.assertEqual(status.classify_context('Mesa','llvmpipe NVIDIA RTX mimic'),'software')
        self.assertEqual(status.classify_context('Microsoft','Unknown OpenGL driver'),'unverified')
        self.assertEqual(status.classify_context(None,None),'unverified')

    def test_pending_cpu_and_clear_runtime_confirmation(self):
        with patch.object(status,'cpu_available',return_value=True):
            before=status.configure_renderer('cpu')
            self.assertEqual((before['requested'],before['launch'],before['effective']),('cpu','cpu','pending'))
            actual=status.record_context('Mesa','llvmpipe','4.5')
            self.assertEqual((actual['requested'],actual['effective']),('cpu','software'))
            self.assertIn('CPU',actual['reason'])
            status.record_context_failure()
            self.assertEqual(status.renderer_status()['effective'],'error')
        with patch.object(status,'cpu_available',return_value=False):
            self.assertEqual(status.configure_renderer('cpu')['launch'],'auto')
            self.assertFalse(status.renderer_status()['cpu_supported'])

    def test_public_launcher_is_async_and_uses_selected_distro_and_spaced_paths(self):
        model = Path('/temporary checkout/example model.mjb')
        with patch.dict(os.environ, {'SRTP_WSL_DISTRO': 'Example Ubuntu'}):
            program, args = wire.renderer_command(model)
        self.assertEqual(program, 'wsl.exe')
        self.assertEqual(args[:5], ['-d', 'Example Ubuntu', '--exec', 'bash', '-c'])
        launcher = args[5]
        self.assertIn('wslpath -a "$1"', launcher)
        self.assertIn('wslpath -a "$2"', launcher)
        self.assertEqual(args[-1], model.resolve().as_posix())
        self.assertTrue(args[-2].endswith('/desktop_cpu_renderer.py'))
        self.assertNotIn(str(model), launcher)

    def test_rtx_requests_desktop_gl_but_detects_actual_fallback(self):
        with (patch.object(status.sys,'platform','win32'),
              patch.object(status,'cpu_available',return_value=False),
              patch.dict(os.environ,{},clear=True)):
            init=status.configure_renderer('rtx')
            self.assertEqual(os.environ['QT_OPENGL'],'desktop')
            self.assertEqual(init['effective'],'pending')
            active=status.record_context('Intel','Intel Iris Xe','4.6')
            self.assertEqual(active['effective'],'hardware')
            self.assertIn('未取得',active['reason'])


    def test_cpu_runtime_failure_exposes_native_fallback_without_claiming_rtx(self):
        with patch.object(status,'cpu_available',return_value=True):
            status.configure_renderer('cpu')
            state=status.fallback_to_native('本次测试启动超时')
            self.assertEqual((state['requested'],state['launch'],state['effective']),('cpu','auto','pending'))
            self.assertIn('本次测试启动超时',state['reason'])
            actual=status.record_context('NVIDIA','NVIDIA GeForce RTX 5060','4.6')
            self.assertEqual(actual['effective'],'rtx')
            self.assertIn('本次切回自动',actual['reason'])
            self.assertEqual(status.fallback_to_native('ignored'),actual)

if __name__=='__main__':
    unittest.main()