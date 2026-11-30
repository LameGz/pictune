import numpy as np


def axis(theta):
    r = np.deg2rad(theta)
    return float(np.cos(r)), float(np.sin(r))


def projection(shape, theta):
    h,w = shape
    ux,uy = axis(theta)
    extent = abs(ux)*(w-1)+abs(uy)*(h-1)
    px = (np.arange(w,dtype=np.float32)-(w-1)/2)*ux
    py = (np.arange(h,dtype=np.float32)-(h-1)/2)*uy
    return np.clip(.5+(py[:,None]+px)/max(extent,1e-12),0,1)


def curve(t, config):
    width = config.feather_width_pct/100
    z = np.clip((t-(1-width)/2)/width,0,1)
    return config.dark_ev+(config.bright_ev-config.dark_ev)*z*z*(3-2*z)


def global_field(shape, theta, config):
    return curve(projection(shape,theta),config)


def line_samples(field, theta, levels, count=97):
    # Clip every same-projection line to the rectangle, then bilinearly sample.
    h,w = field.shape
    ux,uy = axis(theta)
    span = abs(ux)*(w-1)+abs(uy)*(h-1)
    p = (np.asarray(levels)-.5)*span
    x,y = (w-1)/2+p*ux,(h-1)/2+p*uy
    lo,hi = np.full(len(p),-np.inf),np.full(len(p),np.inf)
    for origin,vec,maximum in [(x,-uy,w-1),(y,ux,h-1)]:
        if abs(vec)>1e-12:
            a,b = -origin/vec,(maximum-origin)/vec
            lo,hi = np.maximum(lo,np.minimum(a,b)),np.minimum(hi,np.maximum(a,b))
    k = lo[:,None]+(hi-lo)[:,None]*np.linspace(0,1,count)
    xx,yy = np.clip(x[:,None]-k*uy,0,w-1),np.clip(y[:,None]+k*ux,0,h-1)
    ix,iy = xx.astype(int),yy.astype(int)
    jx,jy = np.minimum(ix+1,w-1),np.minimum(iy+1,h-1)
    fx,fy = xx-ix,yy-iy
    return ((1-fy)*((1-fx)*field[iy,ix]+fx*field[iy,jx])+
            fy*((1-fx)*field[jy,ix]+fx*field[jy,jx]))


def field_audit(field, theta, t):
    samples = line_samples(field,theta,np.linspace(0,1,64)[1:-1])
    spread = float(np.max(np.percentile(samples,95,axis=1)-np.percentile(samples,5,axis=1)))
    # Exact projection band medians; sorting by band avoids 64 full-frame scans.
    bins = np.minimum((t*64).astype(np.uint8),63).ravel()
    order = np.argsort(bins,kind="stable")
    parts = np.split(field.ravel()[order],np.cumsum(np.bincount(bins,minlength=64))[:-1])
    meds = np.array([np.median(a) for a in parts if a.size])
    return spread,float(max(0,np.max(-np.diff(meds),initial=0)))
