"""WSL llvmpipe rendering only. Never opens a robot, controller or action channel."""
import json
from pathlib import Path
import sys

import cv2
import mujoco as mj
import numpy as np
from OpenGL import GL

from desktop_cpu_transport import HEADER, MAGIC, MAX_JPEG, SIZE

REQUEST_LIMIT=32*1024


def send(seq, data):
    sys.stdout.buffer.write(HEADER.pack(MAGIC,seq,len(data)))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def run(model_path):
    w,h=SIZE
    m=mj.MjModel.from_binary_path(str(Path(model_path)))
    d=mj.MjData(m)
    m.vis.global_.offwidth=w
    m.vis.global_.offheight=h
    m.vis.quality.offsamples=0
    m.vis.quality.shadowsize=1024
    m.mat_reflectance[:]=0
    cv2.setNumThreads(1)
    cam=mj.MjvCamera()
    plate=m.body('base_plate_layer_2_link').id
    with mj.Renderer(m,height=h,width=w) as r:
        r.update_scene(d)
        r.render()
        gl={n:GL.glGetString(getattr(GL,'GL_'+n)).decode(errors='replace')
            for n in ('VENDOR','RENDERER','VERSION')}
        if 'llvmpipe' not in gl['RENDERER'].lower():
            raise RuntimeError('The renderer did not select verified llvmpipe CPU OpenGL')
        send(0,json.dumps(dict(vendor=gl['VENDOR'],renderer=gl['RENDERER'],version=gl['VERSION'],
                             mujoco=mj.__version__,size=list(SIZE),shape=[m.nq,m.nv,m.na])).encode('ascii'))
        prior=0
        read=sys.stdin.buffer.readline
        while line:=read(REQUEST_LIMIT+1):
            if len(line)>REQUEST_LIMIT or not line.endswith(b'\n'):
                raise ValueError('Renderer request exceeds limit')
            req=json.loads(line)
            seq=req['seq']
            p=np.asarray(req['pose'],dtype=float)
            cam_data=np.asarray(req['camera'],dtype=float)
            t=float(req['t'])
            if (type(seq) is not int or not prior<seq<=0xffffffff or not np.isfinite(t)
                    or cam_data.shape!=(3,) or not np.isfinite(cam_data).all()
                    or not -89<=cam_data[1]<=-2 or not .22<=cam_data[2]<=3.
                    or p.shape!=(m.nq+m.nv+m.na,) or not np.isfinite(p).all()):
                raise ValueError('Renderer frame, pose or camera is invalid')
            prior=seq
            d.time=t
            d.qpos[:]=p[:m.nq]
            d.qvel[:]=p[m.nq:m.nq+m.nv]
            d.act[:]=p[m.nq+m.nv:]
            mj.mj_forward(m,d)
            cam.azimuth=float(cam_data[0])%360
            cam.elevation=float(cam_data[1])
            cam.distance=float(cam_data[2])
            cam.lookat[:]=d.xpos[plate]+[.06,0,.05]
            r.update_scene(d,camera=cam)
            r.scene.flags[mj.mjtRndFlag.mjRND_REFLECTION]=0
            rgb=r.render()
            ok,img=cv2.imencode('.jpg',cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR),
                              [cv2.IMWRITE_JPEG_QUALITY,90])
            if not ok or not 0<img.size<=MAX_JPEG:
                raise RuntimeError('Renderer could not encode a bounded image')
            send(seq,img.tobytes())


if __name__=='__main__':
    run(sys.argv[1])
