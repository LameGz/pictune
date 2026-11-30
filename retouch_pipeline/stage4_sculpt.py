import cv2
import numpy as np
from .stage1_analysis import blur
from .stage3_coaxial import axis, field_audit, projection


def sculpt(a, global_ev, config):
    m = a.masks
    theta = a.plan.theta_deg
    ux,uy = axis(theta)
    sub = m["subject"]
    distance = cv2.distanceTransform((sub>.5).astype(np.uint8),cv2.DIST_L2,3)
    taper = np.clip((distance-3)/max(5,min(sub.shape)*.025),0,1)
    protect = np.maximum.reduce([m["highlight"],m["reflection"],m["contour"]])
    w = sub*taper*(1-np.clip(protect*2,0,1))
    diffuse = a.normals[...,0]*ux+a.normals[...,1]*uy
    shape = blur(diffuse*(.55+.45*m["material"])-.18*(1-m["material"])*(1-a.depth),2)
    residual = w*(shape-(w*shape).sum(dtype=np.float64)/max(w.sum(dtype=np.float64),1e-10))
    residual = residual.astype(np.float32)
    residual *= min(1.,config.sculpt_limit_ev/max(1e-9,float(np.max(np.abs(residual)))))
    inside = sub>.5
    if inside.any():
        bias = max(abs(float(residual[inside].mean())),abs(float(np.sum(residual*sub)/max(sub.sum(),1))))
        if bias>config.subject_bias_limit_ev:
            residual *= config.subject_bias_limit_ev/bias
    t = projection(sub.shape,theta)
    for _ in range(8):
        spread, reversal = field_audit(global_ev+residual,theta,t)
        if spread<=.08 and reversal<=.02 and np.max(np.abs(residual[distance<=4]),initial=0)<=.12:
            return residual
        residual *= .5
    return np.zeros_like(residual)
