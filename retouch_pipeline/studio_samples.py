"""Deterministic, locally generated camera-like study scenes."""
import cv2
import numpy as np

from .color import srgb_to_linear
from .demo import generate_demo_image


def landscape(w, h):
    rng = np.random.default_rng(34)
    y, x = np.mgrid[:h, :w].astype(np.float32)
    x, y = x/(w-1), y/(h-1)
    def color(values):
        return np.array(values, np.float32)
    def noise(nx, ny):
        grid = rng.random((ny, nx), dtype=np.float32)
        return cv2.resize(grid, (w, h), interpolation=cv2.INTER_CUBIC)-.5
    def mix(im, target, mask):
        return im+(target-im)*np.clip(mask, 0, 1)[..., None]
    cloud = .52*noise(9, 5)+.30*noise(29, 14)+.13*noise(72, 36)+.05*noise(190, 96)
    sky = mix(np.broadcast_to(color([.24,.47,.65]), (h,w,3)), color([1,.76,.55]), (y/.61)**1.3)
    sky = mix(sky, color([.97,.88,.76]), np.clip((cloud+.10)*2,0,1)*.63)
    sun = np.exp(-((x-.70)**2+((y-.41)*h/w)**2)/.017)
    sky = mix(sky, color([1,.92,.75]), .60*sun)
    scene = sky
    ridges = [(.49,.24,[.52,.53,.56]),(.55,.23,[.37,.43,.48]),(.59,.18,[.24,.33,.36])]
    for i,(base, amp, tint) in enumerate(ridges):
        ridge = np.zeros(w, np.float32)
        for n, weight in [(6,.53),(13,.27),(34,.13),(89,.05),(200,.02)]:
            ridge += weight*np.interp(x[0], np.linspace(0,1,n), rng.random(n))
        ridge = base-amp*(ridge+.42*np.cos(6.5*x[0]+i*.56))
        depth = np.maximum(0,y-ridge)
        # Ravines curve downhill from the ridge rather than extending a
        # one-dimensional ridgeline derivative through the entire mountain.
        flow = x + depth*(.42+.26*np.sin(x*16+i)) + .009*cloud
        ravines = np.sin(104*flow + 1.8*np.sin(31*flow))
        facets = np.clip(.34*ravines + .16*np.sin(227*flow) + .40*cloud,-.6,.6)
        rock = color(tint)*(1+.16*facets[...,None])+cloud[...,None]*.032
        snow = np.clip((base-y-.055)*8,0,.6)*np.clip(.55-facets+cloud,0,1)
        rock = mix(rock, color([.91,.84,.76]), snow if i<2 else snow*.12)
        scene = mix(scene, rock, (y-ridge)*h*.8+.5)
    horizon = .605
    mirror = np.clip(np.rint((2*horizon-y)*h+3*noise(12,h//2)),0,h-1).astype(np.int32)
    reflection = scene[mirror,np.arange(w)[None,:]]*color([.74,.85,.91])
    ripple = noise(24, h//2)*.075+noise(80,h)*.027
    lake = mix(reflection, color([.30,.49,.56]), .27+.45*np.clip(y-horizon,0,1))
    scene = mix(scene, lake+ripple[...,None], (y-horizon)*h)
    shore = .88+.11*np.sin(3*x)-.24*np.exp(-x*6)+.025*noise(18, 8)
    earth = color([.15,.22,.15])+cloud[...,None]*color([.15,.20,.09])
    scene = mix(scene, earth, (y-shore)*h)
    # Tapered pine silhouettes of varying height follow the near shore.
    for cx in np.r_[rng.uniform(0,.19,85),rng.uniform(.84,1,35)]:
        ix = min(w-1,int(cx*w))
        foot = int(np.clip(shore[int(h*.8),ix]*h,0,h-1))
        tree = int(h*rng.uniform(.025,.15))
        half = max(1, int(tree*.16))
        points = [(ix,foot-tree)]
        for t in range(1,9):
            points.extend([(ix+int(half*t/8),foot-tree+int(tree*t/8)),
                           (ix+int(half*t/16),foot-tree+int(tree*t/8))])
        points += [(2*ix-px,py) for px,py in points[:0:-1]]
        cv2.fillPoly(scene,[np.array(points,np.int32)],(.11+cx*.03,.19,.16))
    return srgb_to_linear(np.clip(scene,0,1))


def portrait(w, h):
    rng = np.random.default_rng(87)
    y,x = np.mgrid[:h,:w].astype(np.float32)
    x,y = x/w,y/h
    grain = rng.standard_normal((h,w),dtype=np.float32)
    def bell(cx,cy,rx,ry):
        return np.exp(-((x-cx)/rx)**2-((y-cy)/ry)**2)
    def ellipse(cx,cy,rx,ry):
        return np.clip((1-((x-cx)/rx)**2-((y-cy)/ry)**2)*min(h,w)*.16+.5,0,1)
    def col(c):
        return np.array(c,np.float32)
    light = .26+.42*bell(.28,.35,.55,.73)
    scene = light[...,None]*col([.82,.71,.60])+grain[...,None]*.002
    def paint(color, alpha):
        nonlocal scene
        scene += (color-scene)*alpha[...,None]
    hair = ellipse(.49,.43,.174,.36)
    locks = np.arctan2((x-.487)/.18, (y-.12)/.39)
    strands = .075*np.sin(690*locks+4*np.sin(12*y))+.043*np.sin(272*locks)+.012*grain
    paint((.63+.76*bell(.385,.34,.042,.28)+strands)[...,None]*col([.23,.155,.104]),hair)
    neck = ellipse(.497,.678,.085,.21)
    paint((.67+.32*bell(.45,.75,.06,.12))[...,None]*col([.84,.60,.47]),neck)
    clothes = ellipse(.505,1.03,.31,.32)
    pleat = .8+.18*np.cos(38*x+7*y)+.018*grain
    paint(pleat[...,None]*col([.20,.30,.31]),clothes)
    u=(x-.49)/.135
    v=(y-.403)/.249
    jaw = 1-.30*np.clip(v-.18,0,1)
    radius=np.maximum(0,1-(u/jaw)**2-v*v)
    z=np.sqrt(radius)
    # Anatomical relief under one broad left-hand softbox.
    relief = .20*z
    relief += .075*bell(.491,.425,.016,.064)+.088*bell(.489,.457,.019,.018)
    relief += .038*bell(.47,.462,.009,.010)+.038*bell(.509,.462,.009,.010)
    relief += .034*bell(.426,.452,.037,.026)+.033*bell(.552,.454,.034,.026)
    relief += .027*bell(.49,.568,.036,.021)+.018*bell(.49,.518,.040,.019)
    for cx in (.438,.538):
        relief += .025*bell(cx,.356,.038,.015)-.034*bell(cx,.389,.044,.025)
    gy,gx=np.gradient(relief)
    nx,ny=-gx*w*.47,-gy*h*.25
    diffuse=np.clip((-.59*nx-.30*ny+.74)/np.sqrt(1+nx*nx+ny*ny),0,1)
    shade=.43+.52*diffuse+.09*z-.06*u
    skin=shade[...,None]*col([1,.749,.614])+grain[...,None]*.006
    freckles=(grain>2.12)*bell(.49,.443,.095,.028)
    skin -= freckles[...,None]*col([.046,.052,.039])
    blush=bell(.42,.458,.034,.039)+bell(.564,.458,.034,.039)
    skin[...,0]+=.040*blush
    paint(skin,np.clip(radius*min(w,h)*.20,0,1))
    for cx in (.438,.538):
        # Layer sockets, almond-shaped sclera, iris, lid, lashes and catchlight.
        paint(col([.34,.21,.17]), .32*bell(cx,.387,.041,.025))
        dx=(x-cx)/.033
        eyelid=.39+.003*dx+.003*dx*dx
        opening=np.clip((1-dx*dx-np.abs((y-eyelid)/.011))*10,0,1)
        paint(col([.82,.75,.66]),opening)
        paint(col([.26,.25,.17]),ellipse(cx,.390,.009,.013)*opening)
        paint(col([.10,.08,.07]),ellipse(cx,.390,.004,.008)*opening)
        paint(col([.99,.93,.80]),ellipse(cx-.003,.386,.0025,.003))
        lash=np.exp(-((y-eyelid+.011*(1-dx*dx))/.0024)**2)*np.clip(1-dx*dx,0,1)
        paint(col([.18,.12,.10]),lash)
        brow=np.exp(-((y-.348-.009*dx**2-.003*dx)/.006)**2)*np.clip(1-dx**2/1.4,0,1)
        paint(col([.26,.17,.13]),.83*brow)
    paint(col([.97,.74,.60]),.46*bell(.481,.438,.010,.045))
    for cx in (.481,.502):
        paint(col([.30,.16,.13]),.62*bell(cx,.468,.006,.003))
    mouth=(x-.491)/.035
    seam=.522+.003*np.cos(5*mouth)-.003*mouth
    lips=np.clip(1-mouth*mouth-((y-seam)/.012)**2,0,1)
    paint(col([.69,.34,.29]),.88*lips)
    paint(col([.36,.17,.16]),np.exp(-((y-seam)/.002)**2)*np.clip(1-mouth*mouth,0,1))
    hairline=.227+.039*np.sin(12*x+1.7)+.083*np.abs(u)**1.8+.002*np.sin(650*x)
    fringe=np.clip((hairline-y)*h,0,1)*hair
    paint((.78+strands+.59*bell(.42,.22,.052,.17))[...,None]*col([.23,.155,.104]),fringe)
    # Individual curved strands catch the rim light along the hairline.
    for _ in range(130):
        side=rng.choice([-1,1]); t=np.linspace(0,1,30)
        breadth=rng.uniform(.10,.17)
        px=.486+side*breadth*np.sin(1.7*t)+.007*np.sin(6*t)*t
        py=.11+rng.uniform(-.018,.018)+.13*t+rng.uniform(.13,.40)*t*t
        pts=np.stack((px*w,py*h),-1).astype(np.int32)
        value=rng.uniform(.11,.22) if side>0 else rng.uniform(.14,.26)
        cv2.polylines(scene,[pts],False,(value,value*.71,value*.51),1,cv2.LINE_AA)
    return srgb_to_linear(np.clip(scene,0,1))


GENERATORS = {"landscape": landscape, "portrait": portrait, "commercial": generate_demo_image}


def sample(kind, width=1280):
    if kind == "commercial":
        return generate_demo_image(width=min(width, 840), height=round(min(width, 840)*2/3))
    return GENERATORS[kind](width, round(width*2/3))
