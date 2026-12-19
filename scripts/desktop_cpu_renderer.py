"""WSL llvmpipe rendering only. Never opens a robot, controller or action channel."""
from contextlib import contextmanager
import json
from pathlib import Path
import sys

import cv2
import mujoco as mj
import numpy as np
from OpenGL import GL

from desktop_route_overlay import draw_overlay, prepare_overlay, route_camera_shift
from desktop_cpu_transport import HEADER, MAGIC, MAX_JPEG, SIZE

REQUEST_LIMIT=32*1024


def send(seq, data):
    sys.stdout.buffer.write(HEADER.pack(MAGIC,seq,len(data)))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


@contextmanager
def offscreen(model, width, height):
    """MuJoCo framebuffer on the worker-owned compatibility context."""
    gl = mj.GLContext(width, height)
    con = None
    try:
        gl.make_current()
        con = mj.MjrContext(model, mj.mjtFontScale.mjFONTSCALE_150)
        mj.mjr_setBuffer(mj.mjtFramebuffer.mjFB_OFFSCREEN, con)
        yield con
    finally:
        if con is not None:
            con.free()
        gl.free()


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
    object_geom=mj.mj_name2id(m,mj.mjtObj.mjOBJ_GEOM,'object')
    rect,scene,opt=mj.MjrRect(0,0,w,h),mj.MjvScene(m,maxgeom=2000),mj.MjvOption()
    pixels=np.empty((h,w,3),np.uint8)
    with offscreen(m,w,h) as con:
        mj.mjv_updateScene(m,d,opt,None,cam,mj.mjtCatBit.mjCAT_ALL,scene)
        mj.mjr_render(rect,scene,con)
        gl={n:GL.glGetString(getattr(GL,'GL_'+n)).decode(errors='replace')
            for n in ('VENDOR','RENDERER','VERSION')}
        if 'llvmpipe' not in gl['RENDERER'].lower():
            raise RuntimeError('The renderer did not select verified llvmpipe CPU OpenGL')
        send(0,json.dumps(dict(vendor=gl['VENDOR'],renderer=gl['RENDERER'],version=gl['VERSION'],
                             mujoco=mj.__version__,size=list(SIZE),shape=[m.nq,m.nv,m.na])).encode('ascii'))
        prior=0
        route_message=overlay=None
        shift=np.zeros(3)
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
            aim=d.xpos[plate]+[.06,0,.05]
            if req.get("route") != route_message:
                route_message = req.get("route")
                overlay = prepare_overlay(route_message)
                if overlay is None or route_message.get("reframe", True):
                    shift = route_camera_shift(aim, overlay)
            cam.lookat[:]=aim if overlay is None else aim+shift
            mj.mjv_updateScene(m,d,opt,None,cam,mj.mjtCatBit.mjCAT_ALL,scene)
            scene.flags[mj.mjtRndFlag.mjRND_REFLECTION]=0
            mj.mjr_render(rect,scene,con)
            if overlay is not None:
                center=d.geom_xpos[object_geom] if object_geom >= 0 else None
                draw_overlay(rect,scene,overlay,center)
            mj.mjr_readPixels(pixels,None,rect,con)
            rgb=pixels[::-1]
            ok,img=cv2.imencode('.jpg',cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR),
                              [cv2.IMWRITE_JPEG_QUALITY,90])
            if not ok or not 0<img.size<=MAX_JPEG:
                raise RuntimeError('Renderer could not encode a bounded image')
            send(seq,img.tobytes())


if __name__=='__main__':
    run(sys.argv[1])
