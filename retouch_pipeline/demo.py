import cv2
import numpy as np

from .color import quantize,save_pixels


def generate_demo_image(path=None, width=840, height=560, bits=16):
    """Return linear studio still life. Write a 16-bit TIFF or 8-bit PNG if requested."""
    y,x = np.mgrid[:height,:width].astype(np.float32)
    x = (x+.5)/width
    y = (y+.5)/height
    rng = np.random.default_rng(27)
    grain = rng.standard_normal(x.shape,dtype=np.float32)
    table = np.clip((y-.64)/.075,0,1)
    light = .027+.22*x**1.5+.022*table+.006*(1-y)
    shadow = np.exp(-((x-.46)/.19)**2-((y-.805)/.026)**2)
    light *= 1-.63*shadow
    light += .0012*grain*(.3+table)
    scene = light[...,None]*np.array([.74,.83,.86],np.float32)
    def layer(col,alpha):
        nonlocal scene
        scene = scene*(1-alpha[...,None])+col*alpha[...,None]
    def step(v,width):
        t = np.clip(.5+v/width,0,1)
        return t*t*(3-2*t)
    def rounded(cx,cy,hw,hh,r):
        dx,dy = np.abs(x-cx)-hw+r,np.abs(y-cy)-hh+r
        return np.hypot(np.maximum(dx,0),np.maximum(dy,0))+np.minimum(np.maximum(dx,dy),0)-r
    # Cast-glass shoulders and bevels, contact shadow and two softbox reflections.
    cx = .545
    shoulder = step(y-.328,.082)
    half = .050+.061*shoulder
    d = rounded(cx,.544,half,.255,.022)
    glass = step(-d,2/height)
    u = (x-cx)/half
    principal = np.exp(-((u-.66)/.17)**2)
    strip = np.exp(-((u+.78)/.075)**2)
    bevel = np.exp(-np.abs(d)/.006)
    transmission = np.maximum(0,1-u*u)*(.72+.18*np.sin(11*y))
    body = np.array([.15,.060,.022],np.float32)*(transmission+.5)[...,None]
    body += (.18*principal+.054*strip+.065*bevel)[...,None]*np.array([1,.85,.61],np.float32)
    body += (.0018*grain)[...,None]
    layer(body,glass)
    cap = step(-rounded(cx,.249,.052,.051,.007),2/height)
    cap_light = .036+.13*np.exp(-((x-cx-.02)/.016)**2)+.018*(.5+.5*np.cos(4400*x))
    cap_light += .065*np.exp(-((y-.288)/.002)**2)
    layer(cap_light[...,None]*np.array([.94,.87,.72],np.float32),cap)
    collar = step(-rounded(cx,.309,.05,.009,.003),2/height)
    layer((.25+.20*principal)[...,None]*np.array([1,.73,.41],np.float32),collar)
    label = step(-rounded(cx,.567,.083,.115,.004),2/height)
    paper = .43+.075*u+.003*grain
    layer(paper[...,None]*np.array([1,.88,.68],np.float32),label)
    for text,cy,scale in [("A T E L I E R",.523,.26),("N O I R",.576,.46),("EXTRAIT  03",.624,.23)]:
        scale *= width/840
        thick = max(1,round(width/840))
        (tw,th),_ = cv2.getTextSize(text,cv2.FONT_HERSHEY_SIMPLEX,scale,thick)
        ink = np.zeros(x.shape,np.uint8)
        cv2.putText(ink,text,(round(cx*width-tw/2),round(cy*height)),cv2.FONT_HERSHEY_SIMPLEX,
                    scale,255,thick,cv2.LINE_AA)
        layer(np.array([.058,.049,.033],np.float32),ink.astype(np.float32)/255)
    scene = np.clip(scene,0,1).astype(np.float32)
    if path is not None:
        save_pixels(path,quantize(scene,bits))
    return scene
