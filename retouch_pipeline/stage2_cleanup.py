import cv2
import numpy as np
from .color import luminance, to_oklab, from_oklab
from .stage1_analysis import blur


def clean(s, analysis, config):
    base = s.base.copy()
    m = analysis.masks
    mask = np.zeros(base.shape[:2],np.uint8)
    if config.enable_cleanup:
        y = luminance(base)
        isolated = np.abs(y-cv2.medianBlur(y,5))>.04
        allowed = (m["subject"]==0)&(m["contour"]==0)&(m["highlight"]==0)&(m["reflection"]==0)
        n,labels,stats,_ = cv2.connectedComponentsWithStats(isolated.astype(np.uint8))
        budget = int(.001*y.size)
        chosen = np.zeros(n, np.uint8)
        forbidden = set(np.unique(labels[~allowed]))
        for i in range(1,n):
            area = int(stats[i,cv2.CC_STAT_AREA])
            if i not in forbidden and area<=min(12,budget):
                chosen[i],budget = 1,budget-area
        mask = chosen[labels]
        if mask.any():
            for i in range(3):
                base[...,i] = cv2.inpaint(base[...,i],mask,2,cv2.INPAINT_NS)
    # A scalar transmission correction retains chromaticity.
    y = luminance(base)
    veil = blur(base.min(2)[::4,::4],3)
    veil = cv2.resize(veil,(y.shape[1],y.shape[0]))
    base *= (1-config.dehaze_strength*np.clip(veil/(y+.015),0,1))[...,None]
    sample = base[::4,::4]
    neutral = (np.ptp(sample,axis=2)<.018)&(luminance(sample)>.06)&(luminance(sample)<.65)
    if neutral.sum()>=max(32,sample.shape[0]*sample.shape[1]*.04):
        white = np.median(sample[neutral],axis=0)
        gain = np.clip(white.mean()/white,.985,1.015)
        before, after = to_oklab(base), to_oklab(base*gain)
        angle = np.arctan2(before[...,2],before[...,1])
        delta = np.arctan2(after[...,2],after[...,1])-angle
        delta = np.arctan2(np.sin(delta),np.cos(delta))
        angle += np.clip(delta,-np.deg2rad(3),np.deg2rad(3))
        chroma = np.hypot(after[...,1],after[...,2])
        after[...,1],after[...,2] = chroma*np.cos(angle),chroma*np.sin(angle)
        base = from_oklab(after)
    return np.maximum(base,0),mask.astype(np.float32)
