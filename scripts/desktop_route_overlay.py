"""World-projected advisory graphics, composited above both native renderers."""
import math
import mujoco as mj
import numpy as np

LINE_RGBA = (.32, .94, .97, 1.)
RING_RGBA = (.50, .98, 1., 1.)
CUBE_RGBA = (1., .82, .44, 1.)
HALO_RGBA = (.04, .14, .21, .88)
_CIRCLE = np.c_[np.cos(np.linspace(0., 2*np.pi, 25)),
                np.sin(np.linspace(0., 2*np.pi, 25))]
EMPTY = np.zeros(3)


def overlay_from_route(route):
    if not route:
        return None
    return {'xy': route.get('reference_xy_m'), 'z': route.get('floor_z_m'),
            'radius': route.get('goal_radius_m')}


def prepare_overlay(value):
    """Validate bounded transport data, then prepare render-only world coordinates."""
    if not isinstance(value, dict):
        return None
    try:
        xy, z, radius = np.asarray(value['xy'], float), float(value['z']), float(value['radius'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if (xy.ndim != 2 or xy.shape[1] != 2 or not 2 <= len(xy) <= 241
            or not np.isfinite(xy).all() or not math.isfinite(z) or not 0. < radius <= .05):
        return None
    t = np.linspace(0., 2*np.pi, 41)
    ring = xy[-1] + radius*np.c_[np.cos(t), np.sin(t)]
    return np.c_[xy, np.full(len(xy), z + .003)], np.c_[ring, np.full(len(ring), z + .004)]


def project_pixels(scene, points, width, height):
    """Project using MuJoCo's mono camera; return bottom-left pixels, NaN if clipped in depth."""
    points = np.atleast_2d(points)
    result = np.full((len(points), 2), np.nan)
    if width <= 0 or height <= 0 or scene.enabletransform:
        return result
    camera = mj.mjv_averageCamera(scene.camera[0], scene.camera[1])
    forward = np.asarray(camera.forward, dtype=float)
    forward /= np.linalg.norm(forward) or 1.
    right = np.cross(forward, camera.up)
    right /= np.linalg.norm(right) or 1.
    up = np.cross(right, forward)
    rel = points - camera.pos
    depth = rel @ forward
    valid = (depth >= camera.frustum_near) & (depth <= camera.frustum_far)
    vertical = camera.frustum_top - camera.frustum_bottom
    # mjvisualize.h: frustum_width is not used for native rasterization.
    horizontal = vertical * width / height
    if not np.any(valid) or vertical <= 0 or horizontal <= 0:
        return result
    factor = 1. if camera.orthographic else camera.frustum_near / depth[valid]
    x = (rel[valid] @ right)*factor
    y = (rel[valid] @ up)*factor
    result[valid, 0] = (0.5 + (x - camera.frustum_center)/horizontal)*width
    result[valid, 1] = (y - camera.frustum_bottom)/vertical*height
    return result


def _stroke(points, width):
    """Two pixel-space triangles per segment, including slight join overlap."""
    p, q = points[:-1], points[1:]
    delta = q-p
    length = np.linalg.norm(delta,axis=1)
    good = np.isfinite(length) & (length > 1e-6)
    p, q = p[good],q[good]
    direction = delta[good]/length[good,None]
    side = np.c_[-direction[:,1], direction[:,0]]*(.5*width)
    p = p-.38*direction
    q = q+.38*direction
    return np.stack((p+side,p-side,q+side,q+side,p-side,q-side),axis=1).reshape(-1,2)


def _disk(center, size):
    ring = center + size*_CIRCLE
    return np.stack((np.broadcast_to(center, ring[:-1].shape),ring[:-1],ring[1:]),axis=1).reshape(-1,2)


def _onscreen(point, w, h, edge):
    return bool(np.isfinite(point).all() and -edge <= point[0] <= w+edge and -edge <= point[1] <= h+edge)


def draw_overlay(viewport, scene, paths, cube_center=None, *, pixel_ratio=1.):
    """Composite above opaque robot/box without touching the simulation or depth buffer."""
    if paths is None or viewport.width <= 0 or viewport.height <= 0:
        return
    from OpenGL import GL as gl
    w,h = viewport.width,viewport.height
    route,ring = paths
    parts = (route, ring) if cube_center is None else (route, ring, np.atleast_2d(cube_center))
    points = project_pixels(scene, np.vstack(parts), w, h)
    route_px, ring_px = points[:len(route)], points[len(route):len(route)+len(ring)]
    goal_px = route_px[-1]
    s = max(.5,float(pixel_ratio))
    lines = [(_stroke(route_px, 4.0*s), HALO_RGBA), (_stroke(ring_px, 4.0*s), HALO_RGBA),
             (_stroke(route_px, 1.8*s), LINE_RGBA), (_stroke(ring_px, 1.9*s), RING_RGBA)]
    if _onscreen(goal_px,w,h,9*s):
        rim=goal_px+5.7*s*_CIRCLE
        lines.extend(((_stroke(rim,3.7*s), HALO_RGBA), (_stroke(rim,1.7*s), RING_RGBA),
                      (_disk(goal_px,1.55*s), RING_RGBA)))
    if cube_center is not None:
        cube_px=points[-1]
        if _onscreen(cube_px,w,h,6*s):
            lines.extend(((_disk(cube_px,3.65*s), HALO_RGBA), (_disk(cube_px,2.45*s), CUBE_RGBA)))
    flags = gl.GL_ENABLE_BIT | gl.GL_CURRENT_BIT | gl.GL_COLOR_BUFFER_BIT | gl.GL_TRANSFORM_BIT | gl.GL_VIEWPORT_BIT
    array_buffer = int(gl.glGetIntegerv(gl.GL_ARRAY_BUFFER_BINDING))
    program = int(gl.glGetIntegerv(gl.GL_CURRENT_PROGRAM))
    gl.glPushAttrib(flags)
    gl.glPushClientAttrib(gl.GL_CLIENT_VERTEX_ARRAY_BIT)
    try:
        if array_buffer:
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER,0)
        if program:
            gl.glUseProgram(0)
        gl.glViewport(viewport.left,viewport.bottom,w,h)
        for item in (gl.GL_DEPTH_TEST,gl.GL_LIGHTING,gl.GL_TEXTURE_2D,gl.GL_FOG,gl.GL_CULL_FACE,
                     gl.GL_STENCIL_TEST,gl.GL_ALPHA_TEST,gl.GL_SCISSOR_TEST):
            gl.glDisable(item)
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_SRC_ALPHA,gl.GL_ONE_MINUS_SRC_ALPHA)
        gl.glMatrixMode(gl.GL_PROJECTION)
        gl.glPushMatrix()
        gl.glLoadIdentity()
        gl.glOrtho(0,w,0,h,-1,1)
        gl.glMatrixMode(gl.GL_MODELVIEW)
        gl.glPushMatrix()
        gl.glLoadIdentity()
        try:
            for kind in (gl.GL_COLOR_ARRAY,gl.GL_NORMAL_ARRAY,gl.GL_TEXTURE_COORD_ARRAY):
                gl.glDisableClientState(kind)
            gl.glEnableClientState(gl.GL_VERTEX_ARRAY)
            for coordinates,rgba in lines:
                if len(coordinates):
                    gl.glColor4f(*rgba)
                    gl.glVertexPointer(2,gl.GL_FLOAT,0,np.ascontiguousarray(coordinates,dtype=np.float32))
                    gl.glDrawArrays(gl.GL_TRIANGLES,0,len(coordinates))
        finally:
            gl.glPopMatrix()
            gl.glMatrixMode(gl.GL_PROJECTION)
            gl.glPopMatrix()
    finally:
        gl.glPopClientAttrib()
        gl.glPopAttrib()
        if array_buffer:
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER,array_buffer)
        if program:
            gl.glUseProgram(program)


def route_camera_shift(robot_lookat, paths):
    """One fixed world-space adjustment at route selection; never a steering loop."""
    if paths is None:
        return EMPTY
    xy = paths[0][:, :2]
    center = .5 * (xy.min(axis=0) + xy.max(axis=0))
    nudge = .48 * (center - robot_lookat[:2])
    length = np.linalg.norm(nudge)
    return np.r_[nudge * min(1., .24 / max(length, 1e-12)), 0.]
