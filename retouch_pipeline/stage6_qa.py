from dataclasses import dataclass
import operator

import cv2
import numpy as np

from .color import luminance, srgb_to_linear
from .config import SPEC
from .stage0_baseline import gradient
from .stage1_analysis import contrast
from .stage3_coaxial import axis, curve, field_audit, line_samples, projection
from .stage5_tone import shadow_toe, tone_curve

OPS = {"<=":operator.le,">=":operator.ge,"==":operator.eq}
SEMANTIC = {"R01","R03","R07","R08"}
EXTRA_STAGE = {"global_cross_error":3,"contrast_gain":3,"min_lobe_coverage":3,
               "new_clip_fraction":5,"detail_span_retention":5,"hf_reconstruction_error":5}


@dataclass
class QAReport:
    status: str
    redlines: list
    additional_checks: list
    metrics: dict
    issues: list


def percentile(a,q):
    return float(np.percentile(a,q)) if a.size else None


def local_normalize(y):
    mean = cv2.boxFilter(y,-1,(11,11))
    variance = np.maximum(cv2.boxFilter(y*y,-1,(11,11))-mean**2,0)
    # Floor at approximately one display code to stabilize low-SNR flat fields.
    return (y-mean)/np.sqrt(variance+1e-5)


def ssim_map(a,b):
    # Structure factor of SSIM after centering and normalizing each window.
    # C3 stabilizes genuinely flat patches at a 0.1% full-scale noise floor.
    def window(v):
        return cv2.boxFilter(v,-1,(11,11))
    aa,bb = a-window(a), b-window(b)
    scale = np.sqrt(np.maximum(window(aa*aa)*window(bb*bb),0))
    return np.clip((window(aa*bb)+1e-6)/(scale+1e-6),-1,1)


def components(mask, min_area=1):
    n,_,stats,_ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return int(np.sum(stats[1:n,cv2.CC_STAT_AREA]>=min_area))


def edges(y):
    # Log luminance makes the reference invariant to multiplicative exposure.
    log = np.log2(y+.0001)
    dx,dy = gradient(log)
    return np.hypot(dx,dy), np.arctan2(dy,dx)


def nearest_edges(source, proof, roi):
    vals = source[roi]
    if not vals.size or vals.max()<.015:
        return None
    threshold = max(.015,float(np.percentile(vals,85)))
    a,b = (source>=threshold)&roi,(proof>=threshold)&roi
    if not a.any() or not b.any():
        return None
    distances = []
    for first,second in [(a,b),(b,a)]:
        dist = cv2.distanceTransform((~first).astype(np.uint8),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
        distances.append(dist[second])
    return percentile(np.concatenate(distances),95)


def halo_metric(s, matched, y):
    # At each strong source edge sample both sides along its recorded normal.
    # A halo is an excursion outside the source-side luminance envelope.
    limit = max(.001,float(np.percentile(s.edge,95)))
    yy,xx = np.where(s.edge>=limit)
    if not yy.size:
        return None
    stride = max(1,yy.size//12000)
    yy,xx = yy[::stride],xx[::stride]
    phi = s.direction[yy,xx]
    dx,dy = np.cos(phi),np.sin(phi)
    def positions(offset):
        return (np.clip(np.rint(yy+dy*offset).astype(int),0,y.shape[0]-1),
                np.clip(np.rint(xx+dx*offset).astype(int),0,y.shape[1]-1))
    refs = np.stack([y[positions(d)] for d in range(-12,13)])
    low,high = refs.min(0),refs.max(0)
    step = np.maximum(high-low,.005)
    excess = np.zeros_like(step)
    for d in (*range(-12,-1),*range(2,13)):
        v = matched[positions(d)]
        excess = np.maximum(excess,np.maximum(low-v,v-high)/step)
    return percentile(excess,99)


def assess(s, a, clean, cleanup, g, sculpt, tone, cfg, shoulder=.72):
    m,th = a.masks,a.plan.theta_deg
    y,base = luminance(s.linear),luminance(s.base)
    proof = srgb_to_linear(tone.proof16.astype(np.float32)/65535)
    py = luminance(proof)
    source_y = luminance(clean)
    graded_y = source_y*np.exp2(g+sculpt)
    nominal_y = shadow_toe(tone_curve(graded_y,cfg.midtone_compress_pct,shoulder),a,g,cfg)
    nominal_rgb = clean*(nominal_y/np.maximum(source_y,1e-9))[...,None]
    nominal_rgb = np.clip(nominal_rgb,np.minimum(s.base,1e-5-s.texture),
                          np.maximum(s.base,1-1e-5-s.texture))
    predicted_low = luminance(nominal_rgb)
    expected = nominal_rgb+s.texture
    # Output-only defects must also appear in field and edge inspection.
    # Use the candidate or decoded TIFF, whichever deviates more locally.
    pred = luminance(expected)
    dy = luminance(tone.candidate)-pred
    decoded_delta = py-pred
    dy = np.where(np.abs(decoded_delta)>np.abs(dy)+3e-5,decoded_delta,dy)
    discrepancy = np.log2(np.maximum(pred+dy,1e-6)/np.maximum(pred,1e-6))
    field = g+sculpt+discrepancy
    t = projection(y.shape,th)
    model = curve(t,cfg)
    residual = field-model
    # Same-t probes: evaluate analytically at the subpixel coordinates and
    # interpolate only the raster's deviation from the prescribed curve. This
    # removes interpolation curvature that is present even on a perfect field.
    ux,uy = axis(th)
    h,w = y.shape
    levels = np.linspace(0,1,64)
    span = abs(ux)*(w-1)+abs(uy)*(h-1)
    across = np.linspace(-.5,.5,97)*min(h,w)
    along = (levels[:,None]-.5)*span
    px = along*ux-across*uy
    py_coord = along*uy+across*ux
    same_t = .5+(px*ux+py_coord*uy)/max(span,1e-12)
    analytic_spread = np.max(np.ptp(curve(same_t,cfg),axis=1))
    cross_error = max(analytic_spread,np.max(np.ptp(line_samples(g-model,th,levels),axis=1)))
    spread,rev = field_audit(field,th,t)
    gs,gr = field_audit(g,th,t)
    # Independently predict the luminance change from exposure and the tone
    # curve, without subtracting the delivered low-frequency image from proof.
    matched = py-(predicted_low-base)
    norm_src,norm_out = local_normalize(y),local_normalize(matched)
    structural = ssim_map(y,py)
    subject = m["subject"]>.5
    border = cv2.morphologyEx(subject.astype(np.uint8),cv2.MORPH_GRADIENT,np.ones((3,3),np.uint8)).astype(bool)
    rois = {"主体":subject,"环境":~subject,"关键轮廓":border}
    structure = {k:float(structural[mask].mean()) for k,mask in rois.items() if mask.any()}
    source_edge,_ = edges(y)
    proof_edge,_ = edges(np.maximum(matched,0))
    protected = (m["highlight"]>.3)|(m["reflection"]>.3)|border
    pair_roi = subject|protected
    edge_distance = nearest_edges(source_edge,proof_edge,pair_roi)
    inside_dist = cv2.distanceTransform((~subject).astype(np.uint8),cv2.DIST_L2,5) if subject.any() else np.zeros_like(y)
    ring = (inside_dist>=3)&(inside_dist<=12)
    by,bx = np.where(border)
    gx,gy = gradient(m["subject"])
    length = np.maximum(np.hypot(gx[by,bx],gy[by,bx]),1e-6)
    ox,oy = np.rint(3*gx[by,bx]/length).astype(int),np.rint(3*gy[by,bx]/length).astype(int)
    h,w = y.shape
    boundary = np.abs(residual[np.clip(by+oy,0,h-1),np.clip(bx+ox,0,w-1)]-
                      residual[np.clip(by-oy,0,h-1),np.clip(bx-ox,0,w-1)])
    side = max(1,round(min(h,w)*.1))
    corners = [residual[row,col] for row in (slice(0,side),slice(-side,None)) for col in (slice(0,side),slice(-side,None))]
    z = (field-cfg.dark_ev)/(cfg.bright_ev-cfg.dark_ev)
    bright,dark = z>=.8,z<=.2
    nb,nd = components(bright),components(dark)
    e = tone.candidate-tone.low
    rms = lambda v: np.sqrt(np.mean(np.square(v),dtype=np.float64))
    # Account for the maximum half-code 16-bit decoding uncertainty when
    # comparing the exported proof independently of the float candidate.
    proof_hf = np.maximum(np.abs(proof-tone.low)-1.8e-5,0)
    energy = float(max(rms(e),rms(proof_hf))/max(rms(s.texture),1e-12))
    new_edges = (proof_edge-source_edge>.15)&(np.abs(norm_out-norm_src)>.3)
    new_bright = (py>.72)&(y<.6)&(matched-y>.035)
    area = max(4,round(.00004*y.size))
    clipped = ((tone.proof16==0)&(s.linear>1e-6))|((tone.proof16==65535)&(s.linear<.99998))|(tone.candidate< -1e-7)|(tone.candidate>1+1e-7)
    source_span = np.percentile(norm_src[protected],[10,90]) if protected.any() else [0,0]
    span = source_span[1]-source_span[0]
    detail = float(np.ptp(np.percentile(norm_out[protected],[10,90]))/span) if span>.005 else None
    reflection_edges = new_edges&((m["reflection"]>.25)|(m["material"]>.5))
    mirror = cv2.dilate(reflection_edges.astype(np.uint8),np.ones((7,3),np.uint8))>0
    paired = np.zeros_like(mirror)
    paired[6:] = mirror[:-6]&reflection_edges[6:]
    vals = dict(new_emitters=components(new_bright,area),max_reversal=max(rev,gr),
        new_floor_reflections=components(new_edges&(m["ground"]>.5)&(m["reflection"]<.3),area),
        positive_gain_fraction=float(100*np.mean(luminance(tone.low)>luminance(clean)*2**.1)),
        structure_ssim=min(structure.values()),boundary_step_p95=percentile(boundary,95),
        new_shadow_edges=components(new_edges&(matched<y-.01),area),
        new_reflection_pairs=components(paired,area),
        corner_deficit=float(max(0,*[-c.mean() for c in corners])),extra_bright_components=max(0,nb-1),
        transverse_spread=max(spread,gs),halo_overshoot=halo_metric(s,matched,y),hf_energy_ratio=energy,
        edge_distance_p95=edge_distance,components_per_side=max(nb,nd) if min(nb,nd)>0 else 0,
        min_lobe_coverage=float(100*min(bright.mean(),dark.mean())),
        global_cross_error=float(cross_error),abs_mean_subject_residual=abs(float(sculpt[subject].mean())) if subject.any() else None,
        outside_ring_residual_p95=percentile(np.abs(residual[ring]),95),new_clip_fraction=float(clipped.any(2).mean()*100),
        hf_reconstruction_error=float(np.max(np.abs(e-s.texture))),detail_span_retention=detail,
        contrast_gain=contrast(py,a.roi)-a.plan.source_contrast_ev if a.roi.any() else None)
    vals["global_formula_error"] = float(np.max(np.abs(g-model)))
    floor_roi = m["ground"]>.5
    mirror_roi = (m["reflection"]>.25)|(m["material"]>.5)
    dark_roi = (~subject)&(m["highlight"]<.1)&(m["reflection"]<.1)&(t<.2)
    vals["dark_display_p10_pct"] = percentile(luminance(tone.proof16.astype(np.float32)/65535)[dark_roi]*100,10)
    masks_by_metric = {"new_floor_reflections":floor_roi,"new_reflection_pairs":mirror_roi,
                       "boundary_step_p95":border,"outside_ring_residual_p95":ring,
                       "abs_mean_subject_residual":subject,"edge_distance_p95":pair_roi,
                       "detail_span_retention":protected,"contrast_gain":a.roi}
    def bounds(mask):
        rows,cols = np.flatnonzero(mask.any(1)),np.flatnonzero(mask.any(0))
        return [int(cols[0]),int(rows[0]),int(cols[-1]),int(rows[-1])] if rows.size else []
    bounds_by_metric = {k:bounds(v) for k,v in masks_by_metric.items()}
    counts = dict(structure_ssim=y.size,boundary_step_p95=by.size,
        outside_ring_residual_p95=int(ring.sum()),abs_mean_subject_residual=int(subject.sum()),
        detail_span_retention=int(protected.sum()),edge_distance_p95=int(pair_roi.sum()),
        contrast_gain=int(a.roi.sum()),corner_deficit=4*side*side,transverse_spread=62*97)
    counts.update({key:int(mask.sum()) for key,mask in masks_by_metric.items()})
    for metric in ("new_floor_reflections","new_reflection_pairs"):
        if not counts[metric]:
            vals[metric] = None
    def item(rule):
        key = rule["metric"]
        value,limit = vals[key],rule["value"]
        if key=="abs_mean_subject_residual":
            limit = cfg.subject_bias_limit_ev
        ok = value is not None and OPS[rule["op"]](value,limit)
        semantic = rule.get("id") in SEMANTIC
        return dict(id=rule.get("id",key),name=rule["name"],metric=key,value=value,op=rule["op"],threshold=limit,
            unit=rule["unit"],passed=bool(ok),status="pass" if ok else "review" if semantic or value is None else "fail",
            kind="自动初筛" if semantic else "数值门禁",stage=rule.get("feedback",{}).get("stage",EXTRA_STAGE.get(key,4)),
            valid_pixels=int(counts.get(key,y.size)),region=rule["measurement"],
            roi_bbox_xyxy=bounds_by_metric.get(key,[0,0,w-1,h-1]),
            note=("有效区域不足" if value is None else
                  ("未检出疑似结构" if ok else "疑似新增结构，须人工核对") if semantic else ""))
    reds = [item(r) for r in SPEC["qa"]["redlines"]]
    extras = [item(r) for r in SPEC["qa"]["additional_checks"]]
    issues = [r["id"] for r in reds+extras if not r["passed"]]
    if vals["global_formula_error"]>1e-5:
        issues.append("global_formula_error")
    if a.plan.auto_angle and a.plan.confidence<.75:
        issues.append("direction_confidence")
    if np.any(cleanup*(np.abs(luminance(s.texture))>.025)):
        issues.append("cleanup_texture")
    vals.update(structure_by_region=structure,bright_components=nb,dark_components=nd,
        max_residual_xy=list(map(int,np.unravel_index(np.argmax(np.abs(residual)),y.shape)[::-1])))
    return QAReport("review" if issues else "pass",reds,extras,vals,issues)
