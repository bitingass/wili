"""Render the Eclipse Shiv directly from its supplied four-phase character sheet.

The 1536 x 1024 registered result retains master.png's handle and outline.
weapon(phase_id, state="balanced", time=0.0) accepts time in seconds.
"""
from functools import lru_cache
from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
PERIOD, FRAMES = 1.2, 30
SIZE = (1536,1024)
METAL = (192,78,735,750)
CROP = (0,45,744,950)
PREVIEW = (372,453)

PHASES = ("new","waxing_quarter","waxing_half","waxing_threequarter","full","waning_threequarter","waning_half","waning_quarter")
NAMES = ("新月","蛾眉月","上弦","盈凸月","满月","亏凸月","下弦","残月")
# The four named frames are the artist's four actual paintings, in order.
CORNERS = ("new","wax","full","wane")
MIX = ((0,0,0.),(0,1,.52),(1,1,0.),(1,2,.52),(2,2,0.),(2,3,.50),(3,3,0.),(3,0,.50))
LIGHT = (.03,.28,.56,.8,1.,.73,.42,.20)

# Crown, tip, cutting-side notches, shadow-spine hooks, phase eye and grip.
# Matching landmarks map large master pixels back to the small painted blades.
LARGE = np.array([
 (710,91),(718,256),(692,343),(585,513),(403,639),(375,744),
 (313,616),(268,647),(360,587),(257,560),(294,477),(376,418),
 (384,449),(394,373),(505,306),(519,346),(595,287),(658,225),
 (72,916),(195,679),(260,719),(501,483),(590,354),
],dtype=np.float64)
NEW = np.array([
 (1093,143),(1085,204),(1069,244),(1018,305),(952,345),(953,374),
 (914,336),(894,347),(936,322),(889,315),(905,285),(945,262),
 (952,275),(956,248),(994,224),(1001,235),(1022,220),(1050,202),
 (798,458),(859,354),(889,382),(988,302),(1029,240),
],dtype=np.float64)
WAX = NEW + np.array([
 (403,-1),(405,1),(404,2),(402,3),(401,1),(402,0),(401,-1),(401,0),
 (400,-1),(400,-1),(400,0),(403,0),(402,0),(402,-1),(403,0),(401,1),
 (403,1),(402,3),(402,0),(401,0),(401,0),(401,0),(400,0),
])
FULL = NEW + np.array([
 (3,408),(3,411),(6,410),(4,412),(2,411),(1,413),(1,414),(1,413),
 (2,413),(0,411),(2,409),(0,408),(0,409),(3,399),(4,407),(7,406),
 (6,408),(0,420),(2,419),(1,411),(1,412),(2,411),(4,411),
])
WANE=FULL + np.array([
 (400,2),(400,0),(-1+400,-1),(399,0),(399,0),(399,1),(400,0),(399,0),
 (400,1),(400,2),(400,2),(400,2),(400,2),(400,4),(400,2),(400,2),
 (397,0),(399,0),(400,0),(400,0),(400,0),(399,0),(399,0),
])

def clamp(x):
    return np.clip(x,0,1)

def ease(x):
    a=clamp(x)
    return a*a*(3-2*a)

def cel_index(seconds):
    return int(math.floor((seconds%PERIOD)/PERIOD*FRAMES+1e-7))%FRAMES

def _kernel(d):
    return d*np.log(d+1e-13)

def register(target):
    # A regularized thin-plate spline preserves the hooked silhouette while
    # following the artist's small differences in pose and facet placement.
    p=(LARGE-[448.,413.])/225.
    diff=p[:,None,:]-p[None,:,:]
    radial=_kernel(np.sum(diff*diff,axis=-1)) + np.eye(len(p))*.00062
    affine=np.c_[np.ones(len(p)),p]
    mat=np.block([[radial,affine],[affine.T,np.zeros((3,3))]])
    fit=np.linalg.solve(mat,np.vstack([target,np.zeros((3,2))]))
    x0,y0,x1,y1=METAL
    maps=[]
    for row in range(y0,y1,32):
        yy,xx=np.mgrid[row:min(row+32,y1),x0:x1]
        pts=np.column_stack((xx.ravel(),yy.ravel()))
        norm=(pts-[448.,413.])/225.
        k=_kernel(np.sum((norm[:,None,:]-p[None,:,:])**2,axis=-1))
        mapped=k@fit[:-3]+np.c_[np.ones(len(norm)),norm]@fit[-3:]
        maps.append(mapped.reshape((*xx.shape,2)).astype(np.float32))
    return np.concatenate(maps)

def sample(arr,coord):
    x,y=coord[...,0],coord[...,1]
    ix=x.astype(np.int32).clip(0,arr.shape[1]-2)
    iy=y.astype(np.int32).clip(0,arr.shape[0]-2)
    dx,dy=(x-ix)[...,None],(y-iy)[...,None]
    return ((1-dy)*((1-dx)*arr[iy,ix]+dx*arr[iy,ix+1])+
            dy*((1-dx)*arr[iy+1,ix]+dx*arr[iy+1,ix+1])).astype(np.float32)

@lru_cache(maxsize=1)
def master():
    image=Image.open(ROOT/"master.png").convert("RGBA")
    bbox=image.getchannel("A").point(lambda v:255 if v>127 else 0).getbbox()
    if image.size!=SIZE or not bbox or bbox[2]-bbox[0]<620:
        raise ValueError("Eclipse Shiv master needs its source-registered silhouette")
    return image

@lru_cache(maxsize=1)
def geometry():
    im = master().crop(METAL)
    v=np.asarray(im).astype(np.float32)
    x0,y0,x1,y1=METAL
    y,x=np.mgrid[y0:y1,x0:x1].astype(np.float32)
    rgb=v[:,:,:3];lum=rgb@np.array((.253,.60,.147),np.float32)
    # Root to tip longitudinal map. Direction is unambiguous on all facets
    # and the same registration is used for the loose shards and light slivers.
    lungo=np.clip(((x-329)*.606-(y-633)*.797)/667.,0,1)
    transverse=(x-329)*.797+(y-633)*.606
    mask=(v[:,:,3]/255.)
    eye=np.array([[264,650],[276,629],[292,610],[311,599],[332,593],[367,584],[357,607],[342,624],[321,637],[294,644]])
    eye_m=Image.new("L",im.size)
    ImageDraw.Draw(eye_m).polygon([tuple(a-[x0,y0]) for a in eye],fill=255)
    eye_m=np.asarray(eye_m.filter(ImageFilter.GaussianBlur(.8)),dtype=np.float32)/255
    guard_m=ease(((x-235)*.70-(y-657)*.72+38)/41)
    fine=lum-np.asarray(im.convert("L").filter(ImageFilter.GaussianBlur(3.3)),dtype=np.float32)
    # Physical steel faces reflect the reference lighting; the black silhouette
    # and the dark live-shadow spine retain the original drawing and its cuts.
    facet=ease((lum-45)/57)*mask*guard_m
    spine_reflect=ease((lum-19)/52)*mask*guard_m
    return rgb,lum,mask,facet,spine_reflect,eye_m,fine,lungo,transverse,x,y

@lru_cache(maxsize=1)
def registered_paint():
    board=Image.open(ROOT/"eclipse-shiv-reference.png").convert("RGB")
    # A light median lift removes duplicated tiny ink cracks from the small
    # originals. Crack structure, highlights and grain come from the master.
    broad=np.asarray(board.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(1.05)),dtype=np.float32)
    rgb,lum,mask,facet,spine,eye,fine,u,v,x,y=geometry()
    result=[]
    for j,target in enumerate((NEW,WAX,FULL,WANE)):
        mapped=sample(broad,register(target))
        # Avoid parchment fringes when registration strays across the silhouette.
        warm=(mapped[:,:,0]-mapped[:,:,2]>22)&(mapped[:,:,0]-mapped[:,:,1]>7)&(mapped[:,:,0]>142)
        neutral=np.mean(mapped,axis=2,keepdims=True)
        mapped=np.where(warm[...,None],neutral+np.array((0.,1.,-1.)),mapped)
        # Limit the dark register on a high-valued master facet: the reference
        # line is a colour guide, not a second ink outline superimposed on it.
        ref_l=mapped@np.array((.253,.60,.147),dtype=np.float32)
        floor=np.interp(lum,(30,78,108,149,192,243),(12,25,35,50,62,72)).astype(np.float32)
        if j!=0:
            floor+=(lum/255)**2 * (52 if j==2 else 22)
        mapped += np.maximum(0,floor-ref_l)[...,None]
        # Retain every line and fine scratch drawn on the large original.
        grain=np.clip(fine,-65,29)[...,None]
        mapped += grain*(.44 if j==0 else .71)
        # Different references change the inner live-shadow facets as well as
        # the bright crystal. The decorated handle/collar stays in its own art.
        interior=facet+(1-facet)*.20*spine
        # At all phases black structural ink remains black.
        interior*=ease((lum-15)/24)
        crystal=rgb+(mapped-rgb)*interior[...,None]
        # The phase eye has its own response. Restore the large iris shape
        # and tiny central glint after registering its illumination.
        eye_cols=((117,110,132),(205,218,200),(246,244,211),(166,163,168))
        ec=np.array(eye_cols[j])
        iris=np.exp(-(((x-309)/18.4)**2+((y-617)/17.5)**2)*1.55)
        catch=np.exp(-(((x-319)/5.8)**2+((y-610)/6.2)**2)*1.65)
        eyed=ec+(lum-186)[...,None]*(.33 if j==0 else .54)
        eyed-=iris[...,None]*np.array((32,36,34));eyed+=catch[...,None]*np.array((46,46,39))
        em=eye*ease((lum-62)/54)*mask
        crystal+=(eyed-crystal)*em[...,None]
        result.append(np.uint8(np.rint(np.clip(crystal,0,255))))
    return result

@lru_cache(maxsize=1)
def _master_structural_ink():
    """Extract only true hand-drawn black structural ink from master.png so spine/handle fills stay rich."""
    m_arr = np.asarray(master(), dtype=np.float32)
    m_alpha = m_arr[:, :, 3] / 255.0
    m_lum = m_arr[:, :, :3] @ np.array((0.253, 0.60, 0.147), dtype=np.float32)
    lum_filled = np.where(m_alpha > 0.35, m_lum, 210.0)
    lf_u8 = Image.fromarray(np.uint8(np.clip(lum_filled, 0, 255)))
    closed = np.asarray(lf_u8.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5)), dtype=np.float32)
    valley = np.clip((closed - lum_filled - 18.0) / 36.0, 0.0, 1.0) * np.clip((118.0 - lum_filled) / 55.0, 0.0, 1.0)
    deep_ink = np.clip((34.0 - m_lum) / 22.0, 0.0, 1.0)
    ink_core = np.maximum(deep_ink, valley * 0.85) * np.clip((m_alpha - 0.35) / 0.4, 0.0, 1.0)
    ink_dil = Image.fromarray(np.uint8(np.clip(ink_core * 255, 0, 255))).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(0.6))
    return (np.asarray(ink_dil, dtype=np.float32) / 255.0) * np.clip((m_alpha - 0.30) / 0.4, 0.0, 1.0)

EYE_POSES = ("center", "up", "down", "left", "right", "half_blink", "closed")
# Gaze offsets (du along blade tip axis, dv perpendicular toward cutting edge) & eyelid closure fraction (0=open, 1=shut)
EYE_POSE_PARAMS = {
    "center":     ( 0.0,  0.0, 0.00),
    "up":         (17.5, -2.0, 0.00),
    "down":       (-16.5, 2.0, 0.00),
    "left":       (-5.5, -7.8, 0.00),
    "right":      ( 5.5,  7.8, 0.00),
    "half_blink": ( 0.0,  0.0, 0.58),
    "closed":     ( 0.0,  0.0, 1.00),
}

@lru_cache(maxsize=64)
def _phase_eye_fields(j, du=0.0, dv=0.0):
    """3D spherical lunar-phase fields aligned to the almond Phase Eye on the METAL patch, with gaze offset (du, dv)."""
    _, m_lum, mask, _, _, eye_m, _, _, _, x, y = geometry()
    # Measured almond eye axis: grip corner (264,650) -> tip corner (367,584), iris center (313.5, 616.0)
    cx, cy, r_iris = 313.5, 616.0, 20.5
    ux, uy = 0.842, -0.540
    vx, vy = 0.540, 0.842
    # Local almond coordinates relative to eye socket center (for eyelids!)
    dx0, dy0 = x - cx, y - cy
    su = dx0 * ux + dy0 * uy
    sv = dx0 * vx + dy0 * vy
    # Gaze-shifted iris coordinates
    eu = (su - du) / r_iris
    ev = (sv - dv) / r_iris
    r2 = eu * eu + ev * ev
    r = np.sqrt(np.maximum(r2, 1e-8))
    nz = np.sqrt(np.maximum(0.0, 1.0 - r2))

    # Open interior of the almond eye: close the artist's thin internal iris-ring stroke inside eye_m
    # so zero ghost circle remains when the lunar iris glances up/down/left/right or eyelids close!
    raw_open = eye_m * ease((m_lum - 52.0) / 42.0) * mask
    open_u8 = Image.fromarray(np.uint8(np.clip(raw_open * 255.0, 0, 255)))
    closed_open = np.asarray(open_u8.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9)), dtype=np.float32) / 255.0
    eye_open = np.maximum(raw_open, closed_open * eye_m * mask)
    iris_disc = ease((1.03 - r) / 0.14) * eye_open
    iris_rim_dark = np.exp(-((r - 1.03) / 0.10) ** 2) * eye_open

    # Exact 8-phase lunar illumination across the spherical iris (+eu = blade-tip waxing side)
    phi = math.tau * j / 8.0
    ndotl = eu * math.sin(phi) - nz * math.cos(phi)
    lit_moon = ease((ndotl + 0.13) / 0.26) * iris_disc
    dark_moon = (1.0 - ease((ndotl + 0.13) / 0.26)) * iris_disc

    # Eclipse corona ring (most vivid on New Moon; crisp subtle highlight on crescent/half phases)
    eclipse_rim = np.exp(-((r - 0.88) / 0.17) ** 2) * iris_disc
    if j == 0:
        cu, cv = 0.55, -0.45
    elif j == 4:
        cu, cv = 0.12, -0.18
    elif j < 4:
        cu, cv = 0.48, -0.26
    else:
        cu, cv = -0.48, -0.26
    catch_spot = np.exp(-(((eu - cu) / 0.30) ** 2 + ((ev - cv) / 0.30) ** 2)) * iris_disc
    return (
        np.float32(eye_open),
        np.float32(iris_disc),
        np.float32(iris_rim_dark),
        np.float32(lit_moon),
        np.float32(dark_moon),
        np.float32(eclipse_rim),
        np.float32(catch_spot),
        np.float32(nz * iris_disc),
        np.float32(su),
        np.float32(sv),
    )

VARIANTS = ("base", "awakened")

# Base (non-awakened) Phase Eye palettes: (sclera, dark_shadow_iris, lit_moon_iris, corona_or_glow)
# Pure monochrome black & pure white — zero purple, zero cyan, zero red!
EYE_PALETTES = (
    ((98, 98, 100),   (6, 6, 7),     (6, 6, 7),       (6, 6, 7)),       # new: pure jet-black eye
    ((152, 152, 154), (12, 12, 14),  (242, 242, 244), (218, 218, 222)), # waxing_quarter
    ((188, 188, 190), (12, 12, 14),  (248, 248, 250), (228, 228, 232)), # waxing_half
    ((216, 216, 218), (14, 14, 16),  (252, 252, 254), (236, 236, 240)), # waxing_threequarter
    ((236, 236, 238), (16, 16, 18),  (255, 255, 255), (242, 242, 244)), # full: pure luminous white
    ((204, 204, 206), (14, 14, 16),  (246, 246, 248), (224, 224, 228)), # waning_threequarter
    ((172, 172, 174), (12, 12, 14),  (238, 238, 240), (212, 212, 216)), # waning_half
    ((134, 134, 136), (10, 10, 12),  (214, 214, 218), (186, 186, 190)), # waning_quarter
)

# Awakened obsidian-with-faint-Nightmare-crimson <-> opalescent pearl-white + very pale Pure Brilliance cyan-blue eye:
# (dark_socket_sclera, obsidian_dark_iris, faint_crimson_glint, opalescent_white_iris, lit_brilliance)
AWAKENED_EYE_PALETTES = (
    ((14, 14, 16), (14, 10, 11), (68, 18, 20), (228, 244, 248), 0.00), # new: pitch-black + whisper of dark Nightmare crimson
    ((18, 19, 22), (16, 11, 12), (72, 19, 21), (234, 246, 250), 0.86), # waxing_quarter
    ((22, 24, 28), (16, 11, 12), (72, 19, 21), (242, 249, 252), 0.93), # waxing_half
    ((28, 32, 36), (15, 11, 12), (66, 18, 20), (246, 252, 254), 0.98), # waxing_threequarter
    ((34, 40, 44), (14, 11, 12), (58, 17, 19), (250, 254, 255), 1.00), # full: opalescent pearl-white + very pale cyan rim
    ((26, 30, 34), (15, 11, 12), (66, 18, 20), (244, 250, 253), 0.96), # waning_threequarter
    ((20, 22, 26), (16, 11, 12), (72, 19, 21), (238, 247, 251), 0.90), # waning_half
    ((16, 17, 20), (14, 10, 11), (68, 18, 20), (226, 240, 246), 0.78), # waning_quarter
)

def _paint_phase_eye(metal_rgb, j, m_metal_lum, pose="center", variant="base"):
    """Render the living 8-phase eye, gaze direction & shadow eyelids onto the METAL patch."""
    du, dv, close_frac = EYE_POSE_PARAMS[pose]
    eye_open, iris_disc, iris_rim_dark, lit_moon, dark_moon, eclipse_rim, catch_spot, nz, su, sv = _phase_eye_fields(j, du, dv)
    u_norm0 = np.clip(su / 52.0, -1.0, 1.0)
    sock_h0 = 21.0 * np.sqrt(np.maximum(0.0, 1.0 - u_norm0 * u_norm0))
    rim_shadow = ease((np.abs(sv) - sock_h0 * 0.55) / np.maximum(sock_h0 * 0.45, 2.0))[..., None]

    if variant == "awakened":
        # Awakened: obsidian-black with whisper of dark crimson <-> opalescent pearl-white + very pale cyan-blue rim
        sclera_c, obs_dark_c, ember_c, opal_c, lit_bril = AWAKENED_EYE_PALETTES[j]
        sclera_c = np.array(sclera_c, dtype=np.float32)
        obs_dark_c = np.array(obs_dark_c, dtype=np.float32)
        ember_c = np.array(ember_c, dtype=np.float32)
        opal_c = np.array(opal_c, dtype=np.float32)

        eye_rgb = sclera_c * (1.0 - 0.32 * rim_shadow)
        r_iris = 20.5
        eu = (su - du) / r_iris
        ev = (sv - dv) / r_iris
        r = np.sqrt(np.maximum(eu * eu + ev * ev, 1e-8))
        inner_ring = np.exp(-((r - 0.62) / 0.20) ** 2) * iris_disc
        outer_dark = ease((r - 0.68) / 0.32) * iris_disc

        # Dark-moon half: jet pitch-black with only a whisper-faint ~5% Nightmare-Fuel crimson inner thread
        dark_iris = obs_dark_c * (0.72 + 0.28 * nz[..., None])
        dark_iris = dark_iris + (ember_c - dark_iris) * np.clip(inner_ring * 0.46, 0.0, 1.0)[..., None]
        dark_iris = dark_iris * (1.0 - 0.68 * outer_dark[..., None]) + np.array((6.0, 5.0, 6.0), dtype=np.float32) * (0.68 * outer_dark[..., None])

        # Lit-moon half: luminous opalescent pearl-white with a whisper-pale Pure Brilliance cyan-blue rim
        moon_iris = (opal_c * lit_bril) * (0.88 + 0.14 * nz[..., None])
        # Subtle pastel pearl-iridescent kiss across the lit iris
        opal_ang = eu * 2.6 - ev * 1.8
        opal_tint = np.stack((np.cos(opal_ang) * 8.0, np.cos(opal_ang - 2.1) * 7.0, np.cos(opal_ang - 4.2) * 9.0), axis=-1)
        moon_iris = np.clip(moon_iris + opal_tint * lit_bril, 0.0, 255.0)
        moon_iris = moon_iris * (1.0 - 0.30 * outer_dark[..., None]) + np.array((172.0, 224.0, 238.0), dtype=np.float32) * (0.30 * outer_dark[..., None])

        if j == 0:
            iris_rgb = dark_iris
        elif j == 4:
            iris_rgb = moon_iris
        else:
            lit_frac = np.clip(lit_moon / np.maximum(iris_disc, 1e-5), 0.0, 1.0)
            term_dark = 4.0 * lit_frac * (1.0 - lit_frac)
            iris_rgb = dark_iris * (1.0 - lit_frac[..., None]) + moon_iris * lit_frac[..., None]
            iris_rgb = iris_rgb * (1.0 - 0.36 * term_dark[..., None]) + np.array((14.0, 16.0, 18.0), dtype=np.float32) * (0.36 * term_dark[..., None])

        glint_c = np.array((102.0, 48.0, 50.0), dtype=np.float32) if j == 0 else np.array((246.0, 252.0, 255.0), dtype=np.float32)
        iris_rgb += (glint_c - iris_rgb) * np.clip(catch_spot * 0.48, 0.0, 0.58)[..., None]

        eye_rgb = eye_rgb + (iris_rgb - eye_rgb) * iris_disc[..., None]
        eye_rgb = eye_rgb * (1.0 - iris_rim_dark[..., None] * 0.84) + np.array((6.0, 6.0, 7.0), dtype=np.float32) * (iris_rim_dark[..., None] * 0.84)
    else:
        sclera_c, shadow_c, moon_c, corona_c = [np.array(c, dtype=np.float32) for c in EYE_PALETTES[j]]
        eye_rgb = sclera_c * (1.0 - 0.14 * rim_shadow)
        if j == 0:
            # Non-awakened New Moon: 100% pure black eye, neutral glass glint only
            iris_rgb = shadow_c + np.array((54.0, 54.0, 56.0), dtype=np.float32) * (catch_spot * 0.52)[..., None]
        else:
            lit_frac = np.clip(lit_moon / np.maximum(iris_disc, 1e-5), 0.0, 1.0)
            moon_shaded = moon_c * (0.88 + 0.14 * nz[..., None])
            iris_rgb = shadow_c * (1.0 - lit_frac[..., None]) + moon_shaded * lit_frac[..., None]
            iris_rgb += np.array((36.0, 36.0, 38.0), dtype=np.float32) * (catch_spot * (0.52 + 0.42 * lit_frac))[..., None]
            if j != 4:
                iris_rgb += (corona_c - iris_rgb) * np.clip(eclipse_rim * (1.0 - lit_frac) * 0.14, 0.0, 0.22)[..., None]
        eye_rgb = eye_rgb + (iris_rgb - eye_rgb) * iris_disc[..., None]
        eye_rgb = eye_rgb * (1.0 - iris_rim_dark[..., None] * 0.80) + np.array((7.0, 7.0, 8.0), dtype=np.float32) * (iris_rim_dark[..., None] * 0.80)

    # Dark living-shadow eyelids closing symmetrically across the almond socket during half_blink / closed!
    if close_frac > 0.0:
        u_norm = np.clip(su / 52.0, -1.0, 1.0)
        socket_half_h = 21.0 * np.sqrt(np.maximum(0.0, 1.0 - u_norm * u_norm))
        open_half_h = socket_half_h * (1.0 - close_frac)
        seam_center = 1.8 * (1.0 - u_norm * u_norm)
        dist_seam = np.abs(sv - seam_center)
        lid_cover = ease((dist_seam - open_half_h + 1.5) / 3.0) if close_frac < 0.99 else np.ones_like(dist_seam)
        lid_ridge = ease((18.0 - dist_seam) / 14.0)[..., None]
        lid_rgb = np.array((24.0, 24.0, 26.0), dtype=np.float32) + lid_ridge * np.array((14.0, 14.0, 15.0), dtype=np.float32)
        if close_frac >= 0.99:
            seam_ink = np.exp(-((dist_seam) / 3.4) ** 2)
        else:
            seam_ink = np.exp(-((dist_seam - open_half_h) / 2.8) ** 2)
        lid_rgb = lid_rgb * (1.0 - seam_ink[..., None] * 0.92) + np.array((6.0, 6.0, 7.0), dtype=np.float32) * (seam_ink[..., None] * 0.92)
        eye_rgb = eye_rgb * (1.0 - lid_cover[..., None]) + lid_rgb * lid_cover[..., None]

    return metal_rgb + (np.clip(eye_rgb, 0.0, 255.0) - metal_rgb) * eye_open[..., None]

@lru_cache(maxsize=128)
def eye_patch(phase_id, pose="center", variant="base"):
    """Registered 1536x1024 transparent RGBA patch containing ONLY the Phase Eye in the requested pose."""
    j = PHASES.index(phase_id)
    base_surf = surface(phase_id, variant=variant)
    arr = np.asarray(base_surf, dtype=np.float32).copy()
    x0, y0, x1, y1 = METAL
    _, m_metal_lum, mask_m, _, _, eye_m, _, _, _, _, _ = geometry()
    p_rgb = arr[y0:y1, x0:x1, :3].copy()
    painted = _paint_phase_eye(p_rgb, j, m_metal_lum, pose=pose, variant=variant)

    eye_outer = np.asarray(
        Image.fromarray(np.uint8(np.clip(eye_m * 255, 0, 255))).filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(1.0)),
        dtype=np.float32,
    ) / 255.0
    eye_alpha = np.clip(eye_outer * mask_m, 0.0, 1.0)
    ink_full = _master_structural_ink()[y0:y1, x0:x1]
    eye_open = _phase_eye_fields(j, 0.0, 0.0)[0]
    border_ink = ink_full * (1.0 - eye_open) * 0.80
    painted = painted * (1.0 - border_ink[..., None]) + np.array((6.0, 6.0, 7.0), dtype=np.float32) * border_ink[..., None]

    out = np.zeros((SIZE[1], SIZE[0], 4), dtype=np.uint8)
    out[y0:y1, x0:x1, :3] = np.clip(np.rint(painted), 0, 255).astype(np.uint8)
    out[y0:y1, x0:x1, 3] = np.clip(np.rint(eye_alpha * 255.0), 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")

@lru_cache(maxsize=16)
def surface(phase_id, variant="base"):
    j=PHASES.index(phase_id); l,r,t=MIX[j]
    views=registered_paint()
    rgb_metal=views[l] if l==r else np.rint(views[l].astype(np.float32)*(1-t)+views[r]*t).astype(np.uint8)
    im=master().copy()
    patch=np.asarray(im.crop(METAL)).copy();patch[:,:,:3]=rgb_metal
    im.paste(Image.fromarray(patch),METAL[:2])

    arr = np.asarray(im, dtype=np.float32).copy()
    alpha = arr[:, :, 3] / 255.0
    rgb = arr[:, :, :3]
    x0, y0, x1, y1 = METAL
    _, m_metal_lum, mask_m, facet, _, eye_m, _, lungo, transverse, xx, yy = geometry()
    p_rgb = rgb[y0:y1, x0:x1].copy()
    p_lum = p_rgb @ np.array((0.253, 0.60, 0.147), dtype=np.float32)
    phase_lum = LIGHT[j]

    # Strictly isolate crystal_facet to the cutting-edge crystal blade & guard tooth so ZERO tint leaks onto the black spine
    blade_side = np.maximum(
        ease((transverse + 22.0) / 14.0),
        ease((0.20 - lungo) / 0.05) * ease((transverse + 2.0) / 10.0),
    )
    crystal_facet = facet * blade_side * (1.0 - eye_m)
    edge_rim = ease((transverse - 18.0) / 56.0) * ease((m_metal_lum - 96.0) / 80.0) * crystal_facet

    # Crisp luminous white crystal foundation for both variants
    pivot = 96.0 + 36.0 * phase_lum
    c_val = np.clip(pivot + (p_lum - pivot) * 1.24 + 22.0 * (1.32 - 0.32 * phase_lum), 0.0, 255.0)
    c_rgb = np.repeat(c_val[..., None], 3, axis=2)

    if variant == "awakened":
        # Awakened lunar crystal: "淡淡的五彩斑斓白 + 一点纯粹辉煌的非常淡的青蓝色"
        # 1. Delicate mother-of-pearl / Opal Precious Gem iridescent shimmer across the luminous white facets
        opal_theta = lungo * 8.6 + (transverse / 82.0) * 3.1 + (m_metal_lum / 128.0) * 1.9
        opal_env = ease((c_val - 92.0) / 86.0) * (0.56 + 0.44 * phase_lum)
        opal_shift = np.stack((
            np.cos(opal_theta) * 15.0 + np.cos(opal_theta * 1.65 + 1.0) * 6.0,
            np.cos(opal_theta - 2.12) * 14.0 + np.cos(opal_theta * 1.65 - 0.9) * 6.0,
            np.cos(opal_theta - 4.18) * 16.0 + np.cos(opal_theta * 1.65 + 2.3) * 6.0,
        ), axis=-1)
        c_rgb = c_rgb + opal_shift * opal_env[..., None]
        # 2. Whisper-pale Pure Brilliance cyan-blue kiss on shadowed facet planes & razor cutting edge
        pale_cyan_shadow = ease((176.0 - c_val) / 86.0) * ease((c_val - 44.0) / 48.0) * (0.50 + 0.50 * phase_lum)
        c_rgb = c_rgb + np.array((-20.0, 10.0, 24.0), dtype=np.float32) * pale_cyan_shadow[..., None]
        rim_tint = np.array((214.0, 246.0, 254.0), dtype=np.float32)
        c_rgb = c_rgb + (rim_tint - c_rgb) * np.clip(edge_rim * 0.52 * (0.64 + 0.36 * phase_lum), 0.0, 0.72)[..., None]
        c_rgb = np.clip(c_rgb, 0.0, 255.0)
    else:
        # Base (non-awakened) blade crystal: 100% pure clean moon-white & neutral silver
        rim_tint = np.array((252.0, 252.0, 254.0), dtype=np.float32)
        c_rgb = c_rgb + (rim_tint - c_rgb) * np.clip(edge_rim * 0.46 * (0.68 + 0.32 * phase_lum), 0.0, 0.84)[..., None]

    # Living shadow spine: clean deep matte obsidian-black (5% crimson belongs strictly inside Awakened Nightmare-Fuel smoke)
    guard_m = ease(((xx - 235.0) * 0.70 - (yy - 657.0) * 0.72 + 38.0) / 41.0)
    spine_mask = (1.0 - crystal_facet) * guard_m * mask_m
    s_gray = np.mean(p_rgb, axis=2, keepdims=True)
    s_rgb = s_gray * 0.76 + np.array((2.0, 2.0, 3.0), dtype=np.float32)
    s_rgb = s_rgb + ease((m_metal_lum - 46.0) / 36.0)[..., None] * np.array((11.0, 11.0, 12.0), dtype=np.float32)

    metal_out = p_rgb + (s_rgb - p_rgb) * spine_mask[..., None]
    metal_out = metal_out + (c_rgb - metal_out) * (crystal_facet * mask_m)[..., None]
    metal_out = _paint_phase_eye(metal_out, j, m_metal_lum, variant=variant)
    rgb[y0:y1, x0:x1] = np.clip(metal_out, 0.0, 255.0)

    # Wrapped handle & pommel ring: crisp neutral dark sculpted contrast
    full_guard = np.zeros(alpha.shape, dtype=np.float32)
    full_guard[y0:y1, x0:x1] = guard_m
    handle_mask = (1.0 - full_guard) * alpha
    h_gray = np.mean(rgb, axis=2, keepdims=True)
    h_base = rgb * 0.25 + h_gray * 0.75
    h_rgb = 72.0 + (h_base - 72.0) * 1.22 + np.array((2.0, 2.0, 2.0), dtype=np.float32)
    rgb = rgb + (np.clip(h_rgb, 0.0, 255.0) - rgb) * handle_mask[..., None]

    # Reinforce true structural drawn ink lines to crisp DST pure black
    ink_mask = _master_structural_ink()
    w_ink = ink_mask[..., None] * 0.80
    rgb = rgb * (1.0 - w_ink) + np.array((6.0, 6.0, 7.0), dtype=np.float32) * w_ink

    arr[:, :, :3] = np.clip(rgb, 0.0, 255.0)
    return Image.fromarray(np.rint(arr).astype(np.uint8), "RGBA")

def arc_polyline(points,u):
    p=np.asarray(points,dtype=np.float64)
    distance=np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))]
    ratio=np.clip(u,0,1)*distance[-1]
    j=np.searchsorted(distance,ratio,side="right")-1
    j=min(max(0,j),len(p)-2)
    tangent=p[j+1]-p[j];tangent=tangent/np.linalg.norm(tangent)
    result=p[j]+tangent*(ratio-distance[j])
    return result,tangent

SPINE=((230,593),(263,540),(308,491),(364,428),(412,379),(484,322),(540,291),(588,267),(641,225),(683,171),(710,101))
EDGE=((368,646),(417,606),(468,558),(521,527),(581,508),(622,442),(660,360),(690,330),(712,251),(720,180),(711,101))
OFF=(.07,.61,.31,.84,.46,.95,.17,.70)
SEA=(167,201,179); IVORY=(242,240,209)
VIOLET=(111,102,122); VOID=(42,37,41)
FXBOX=(72,12,852,800)
FXOR=np.array(FXBOX[:2],dtype=float)
PARTICLE_SCALE=1.45

@lru_cache(maxsize=2)
def cut_flake(pale):
    # Kept intact for build_eclipse_hit_fx.py compatibility.
    board=Image.open(ROOT/"eclipse-shiv-reference.png").convert("RGBA")
    if pale:
        points=np.array(((893.8,672.1),(897.2,651.6),(919.1,637.8),(912.0,658.7)))
    else:
        points=np.array(((1048.4,304.2),(1051.7,294.0),(1064.1,287.4),(1059.8,298.0)))
    box=(math.floor(points[:,0].min())-2,math.floor(points[:,1].min())-2,
         math.ceil(points[:,0].max())+3,math.ceil(points[:,1].max())+3)
    area=board.crop(box)
    mat=Image.new("L",(area.width*4,area.height*4))
    ImageDraw.Draw(mat).polygon([tuple((q-box[:2])*4) for q in points],fill=255)
    area.putalpha(mat.resize(area.size,Image.Resampling.LANCZOS))
    center=(points[0]+points[2])*.5-np.array(box[:2])
    axis=points[2]-points[0]
    half=np.linalg.norm(axis)*.5;axis/=2*half
    return area.convert("RGBa"),center,axis,half

# ---------------------------------------------------------------------------
# Redesigned Plan-C Compact Tai Chi Blade VFX + Shadow Atrium Nerve Heartbeat
# ---------------------------------------------------------------------------

def _smooth_polyline(points, samples=96):
    """Catmull-Rom smooth resampling of a blade contour polyline."""
    p = np.asarray(points, dtype=np.float64)
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    d /= d[-1]
    u_grid = np.linspace(0.0, 1.0, samples)
    out = np.empty((samples, 2), dtype=np.float64)
    n = len(p)
    for idx, u in enumerate(u_grid):
        seg = int(np.searchsorted(d, u, side="right")) - 1
        seg = max(0, min(n - 2, seg))
        t = (u - d[seg]) / max(d[seg + 1] - d[seg], 1e-8)
        p0 = p[max(0, seg - 1)]
        p1 = p[seg]
        p2 = p[seg + 1]
        p3 = p[min(n - 1, seg + 2)]
        t2, t3 = t * t, t * t * t
        out[idx] = 0.5 * (
            (2.0 * p1)
            + (-p0 + p2) * t
            + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
            + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
        )
    return out

@lru_cache(maxsize=1)
def _blade_guides():
    sp = _smooth_polyline(SPINE, 128)
    ed = _smooth_polyline(EDGE, 128)
    sp_d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(sp, axis=0), axis=1))]
    ed_d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(ed, axis=0), axis=1))]
    sp_d /= sp_d[-1]
    ed_d /= ed_d[-1]
    return sp, sp_d, ed, ed_d

def _sample_guide(pts, dists, u):
    u = float(np.clip(u, 0.0, 1.0))
    idx = int(np.searchsorted(dists, u, side="right")) - 1
    idx = max(0, min(len(pts) - 2, idx))
    frac = (u - dists[idx]) / max(dists[idx + 1] - dists[idx], 1e-8)
    pos = pts[idx] * (1.0 - frac) + pts[idx + 1] * frac
    tan = pts[idx + 1] - pts[idx]
    tan_n = np.linalg.norm(tan)
    tan = tan / tan_n if tan_n > 1e-8 else np.array((0.62, -0.78))
    return pos, tan

def blade_frame(u):
    """Return spine point, edge point, center, root->tip tangent, cutting-edge normal."""
    sp, sp_d, ed, ed_d = _blade_guides()
    p_sp, t_sp = _sample_guide(sp, sp_d, u)
    p_ed, t_ed = _sample_guide(ed, ed_d, u)
    center = 0.5 * (p_sp + p_ed)
    tan = 0.5 * (t_sp + t_ed)
    tan = tan / max(np.linalg.norm(tan), 1e-8)
    # In image coords (+x right, +y down), (-tan_y, tan_x) points toward cutting edge (EDGE)
    n_edge = np.array((-tan[1], tan[0]), dtype=np.float64)
    return p_sp, p_ed, center, tan, n_edge

def _tai_chi_point(u, lat, margin_spine=26.0, margin_edge=24.0):
    """Map longitudinal u in [0, 1.05] and lateral lat in [-1, 1] tightly around blade."""
    u_clamped = min(max(u, 0.0), 1.0)
    p_sp, p_ed, center, tan, n_edge = blade_frame(u_clamped)
    if u > 1.0:
        over = (u - 1.0) * 620.0
        p_sp = p_sp + tan * over
        p_ed = p_ed + tan * over
        center = center + tan * over
    # Taper margins softly near guard and tip so aura stays compact like Plan C
    end_taper = math.sin(math.pi * min(max(u_clamped, 0.02), 0.98)) ** 0.42
    m_sp = margin_spine * (0.42 + 0.58 * end_taper)
    m_ed = margin_edge * (0.42 + 0.58 * end_taper)
    left_pt = p_sp - n_edge * m_sp
    right_pt = p_ed + n_edge * m_ed
    # Smoothly interpolate across blade width; slight bow over mid-blade
    w = 0.5 * (lat + 1.0)
    pos = left_pt * (1.0 - w) + right_pt * w
    return pos, tan, n_edge

def _edt_within(mask_bool, max_r):
    """Exact small-radius Euclidean distance transform outside mask_bool (pure NumPy)."""
    h, w = mask_bool.shape
    dist = np.full((h, w), float(max_r + 1), dtype=np.float32)
    dist[mask_bool] = 0.0
    for dy in range(-max_r, max_r + 1):
        for dx in range(-max_r, max_r + 1):
            d = math.hypot(dx, dy)
            if d == 0.0 or d > max_r:
                continue
            sy0, sy1 = max(0, -dy), h - max(0, dy)
            sx0, sx1 = max(0, -dx), w - max(0, dx)
            ty0, ty1 = max(0, dy), h - max(0, -dy)
            tx0, tx1 = max(0, dx), w - max(0, -dx)
            hit = mask_bool[sy0:sy1, sx0:sx1]
            sub = dist[ty0:ty1, tx0:tx1]
            np.minimum(sub, np.where(hit, d, float(max_r + 1)), out=sub)
    return dist

@lru_cache(maxsize=1)
def _nerve_anatomy():
    """Strictly isolate crystal-embedded tree-branch nerves and precompute outward elastic-warp normals."""
    x0, y0, x1, y1 = METAL
    _, lum, mask, facet, _, eye_m, _, lungo, transverse, x, y = geometry()
    ink = _master_structural_ink()[y0:y1, x0:x1]
    guard_m = ease(((x - 235.0) * 0.70 - (y - 657.0) * 0.72 + 38.0) / 41.0)
    h, w = facet.shape

    # Pure bright lunar crystal interior (strictly excluding dorsal spine-hook highlights)
    pure_crystal = (facet > 0.42) & (transverse > -32.0) & (mask > 0.5) & (lungo > 0.08)
    dist_to_crystal = _edt_within(pure_crystal, 14)

    # Close pure_crystal to define strictly the crystal interior & tree-branch nerves embedded inside it
    f_u8 = Image.fromarray(np.uint8(pure_crystal * 255))
    f_closed = f_u8.resize((w // 2, h // 2), Image.Resampling.BILINEAR)
    f_closed = f_closed.filter(ImageFilter.MaxFilter(25)).filter(ImageFilter.MinFilter(21))
    f_closed = np.asarray(f_closed.resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0

    # Keep well inside blade silhouette and clear of Phase Eye, spine plate & lower guard tooth
    m_inner = np.asarray(
        Image.fromarray(np.uint8((mask > 0.5) * 255)).filter(ImageFilter.MinFilter(19)),
        dtype=np.float32,
    ) / 255.0
    eye_pad = np.asarray(
        Image.fromarray(np.uint8(np.clip(eye_m * 255.0, 0, 255)))
        .filter(ImageFilter.MaxFilter(25))
        .filter(ImageFilter.GaussianBlur(3.5)),
        dtype=np.float32,
    ) / 255.0
    no_guard_tooth = 1.0 - ease((0.18 - lungo) / 0.05) * ease((transverse - 6.0) / 22.0)
    above_collar = ease((lungo - 0.12) / 0.05)
    branch_side = ease((transverse + 28.0) / 14.0)
    near_crystal = ease((11.0 - dist_to_crystal) / 3.0)

    branch_zone = f_closed * m_inner * guard_m * (1.0 - eye_pad) * no_guard_tooth * above_collar * branch_side * near_crystal
    dark_vein = np.clip((1.0 - facet) * 1.15 + ink * 0.95, 0.0, 1.0) * ease((110.0 - lum) / 42.0)
    nerve_mask = np.clip(dark_vein * branch_zone, 0.0, 1.0)

    # Exact Euclidean distance outside the black tree-branches (up to 12px for C1-smooth elastic bulge!)
    solid = nerve_mask > 0.34
    dist_out = _edt_within(solid, 12)
    dist_smooth = np.asarray(
        Image.fromarray(np.uint8(np.clip(dist_out * (255.0 / 13.0), 0, 255))).filter(ImageFilter.GaussianBlur(2.0)),
        dtype=np.float32,
    ) * (13.0 / 255.0)
    # Outward unit normal pointing perpendicularly away from every branch wall into the surrounding crystal
    gy, gx = np.gradient(dist_smooth)
    gmag = np.sqrt(gx * gx + gy * gy + 0.18)
    nx = (gx / gmag).astype(np.float32)
    ny = (gy / gmag).astype(np.float32)

    # Smooth spatial envelope for elastic wall displacement (tightly hugs tree-branch walls, zero at outer silhouette & eye)
    swell_allow = np.clip(f_closed * m_inner * guard_m * (1.0 - eye_pad) * no_guard_tooth * above_collar * branch_side, 0.0, 1.0)
    warp_ring = np.exp(-((dist_smooth - 2.2) / 3.4) ** 2).astype(np.float32) * swell_allow
    # Local pixel coordinates for fast inverse bilinear displacement sampling
    local_y, local_x = np.mgrid[0:h, 0:w].astype(np.float32)

    # Peristaltic cardiac wave propagation from spine root outward down each tree-branch fork to twig tips
    branch_travel = np.clip(0.50 * lungo + 0.50 * np.clip((transverse + 28.0) / 100.0, 0.0, 1.0), 0.0, 1.0)

    # Soft eye mask in FXBOX coords so front ribbons keep the living eye crisp
    eye_fx = np.zeros((FXBOX[3] - FXBOX[1], FXBOX[2] - FXBOX[0]), dtype=np.float32)
    ey_off_x, ey_off_y = x0 - FXBOX[0], y0 - FXBOX[1]
    eye_fx[ey_off_y:ey_off_y + h, ey_off_x:ey_off_x + w] = eye_pad
    return (
        np.float32(dist_out),
        np.float32(nx),
        np.float32(ny),
        np.float32(warp_ring),
        np.float32(branch_travel),
        np.float32(swell_allow),
        np.float32(local_x),
        np.float32(local_y),
        np.float32(eye_fx),
    )

def _asym_bump(phase_arr, center, rise_w, fall_w):
    """Smooth asymmetric muscular thump (swift elastic swell, gradual organic exhale), seamless on [0, 1)."""
    d = (phase_arr - center + 0.5) % 1.0 - 0.5
    w = np.where(d < 0.0, rise_w, fall_w)
    return np.exp(-((d / w) ** 2))

def _atrium_pulse(phase_arr):
    """Authentic Shadow Atrium (附身暗影心房) organic elastic pulsation: muscular lub-dub + smooth exhale."""
    lub = _asym_bump(phase_arr, 0.18, 0.068, 0.125)
    dub = 0.72 * _asym_bump(phase_arr, 0.44, 0.062, 0.165)
    # Gentle continuous living muscle tone so branches breathe fluidly without abrupt strobe-like flashing
    breath = 0.08 * (0.5 + 0.5 * np.sin(math.tau * phase_arr - 0.8))
    return np.clip(np.maximum(lub, dub) + breath * (1.0 - np.maximum(lub, dub)), 0.0, 1.0)

def _scalar_atrium_pulse(t):
    def ab(center, rw, fw):
        d = (t - center + 0.5) % 1.0 - 0.5
        w = rw if d < 0.0 else fw
        return math.exp(-((d / w) ** 2))
    m = max(ab(0.18, 0.068, 0.125), 0.72 * ab(0.44, 0.062, 0.165))
    return min(1.0, m + 0.08 * (0.5 + 0.5 * math.sin(math.tau * t - 0.8)) * (1.0 - m))

def _ribbon_polygon(pts, widths):
    n = len(pts)
    if n < 3:
        return None
    left, right = [], []
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        ln = float(np.linalg.norm(t))
        t = t / ln if ln > 1e-6 else np.array((1.0, 0.0))
        nm = np.array((-t[1], t[0]))
        w = float(widths[i])
        p = pts[i]
        left.append((float(p[0] + nm[0] * w), float(p[1] + nm[1] * w)))
        right.append((float(p[0] - nm[0] * w), float(p[1] - nm[1] * w)))
    return left + right[::-1]

def _split_depth_runs(pts, widths, depths):
    """Split a 3D ribbon into back (z < 0) and front (z >= 0) runs with 1-sample overlap."""
    runs = []
    n = len(pts)
    if n < 3:
        return runs
    cur_front = depths[0] >= 0.0
    start = 0
    for i in range(1, n):
        is_front = depths[i] >= 0.0
        if is_front != cur_front:
            end = min(n, i + 1)
            if end - start >= 3:
                runs.append((cur_front, pts[start:end], widths[start:end]))
            start = max(0, i - 1)
            cur_front = is_front
    if n - start >= 3:
        runs.append((cur_front, pts[start:n], widths[start:n]))
    return runs

def _offset_ribbon_pts(pts, widths, shift_ratio):
    out = pts.copy()
    n = len(pts)
    for i in range(n):
        t = pts[min(n - 1, i + 1)] - pts[max(0, i - 1)]
        ln = float(np.linalg.norm(t))
        if ln > 1e-6:
            nm = np.array((-t[1], t[0])) / ln
            out[i] = pts[i] + nm * (widths[i] * shift_ratio)
    return out

def _draw_nightmare_smoke_filament(core_img, glow_img, pts, widths, strength, variant="base", has_crimson=False):
    """Render a velvety, wispy Nightmare-Fuel ink-smoke filament (100% pure black on Base; ~95% pure black + ~5% crimson nested inside on Awakened)."""
    if strength < 0.03 or len(pts) < 4 or np.max(widths) < 0.45:
        return
    # Soft dark charcoal smoke haze (velvety dark ink veil so smoke stays pure black rather than gray-outlined!)
    g_poly = _ribbon_polygon(pts, widths * 2.05 + 3.8)
    if g_poly:
        ImageDraw.Draw(glow_img).polygon(g_poly, fill=(52, 54, 58, int(round(min(255.0, 138.0 * strength)))))
    # Primary filamentous pure black ink-smoke body
    b_poly = _ribbon_polygon(pts, widths)
    if b_poly:
        ImageDraw.Draw(core_img).polygon(b_poly, fill=(4, 4, 5, int(round(min(255.0, 246.0 * strength)))))
    # Ultra-subtle smoky edge highlight (restrained so filaments read as silky pure black smoke, not gray lines)
    rim_pts = _offset_ribbon_pts(pts, widths, 0.42)
    rim_poly = _ribbon_polygon(rim_pts, widths * 0.20)
    if rim_poly:
        ImageDraw.Draw(core_img).polygon(rim_poly, fill=(80, 82, 86, int(round(min(255.0, 76.0 * strength)))))

    # Awakened ONLY: ~5% Nightmare-Fuel dark crimson thread strictly buried INSIDE the pitch-black smoke heart
    if variant == "awakened" and has_crimson and len(pts) >= 10:
        n = len(pts)
        i0, i1 = int(n * 0.12), int(n * 0.64)
        if i1 - i0 >= 4:
            sub_pts = _offset_ribbon_pts(pts[i0:i1], widths[i0:i1], 0.05)
            sub_s = np.linspace(0.0, 1.0, i1 - i0)
            sub_w = widths[i0:i1] * 0.34 * (np.sin(np.pi * sub_s) ** 0.66)
            c_poly = _ribbon_polygon(sub_pts, np.maximum(sub_w, 0.65))
            if c_poly:
                ImageDraw.Draw(core_img).polygon(c_poly, fill=(134, 22, 26, int(round(min(255.0, 198.0 * strength)))))
            cg_poly = _ribbon_polygon(sub_pts, sub_w * 1.45)
            if cg_poly:
                ImageDraw.Draw(glow_img).polygon(cg_poly, fill=(96, 16, 20, int(round(min(255.0, 124.0 * strength)))))

def _draw_smoke_mote(core_img, glow_img, center_fx, radius, strength, variant="base", is_crimson_ember=False):
    """Render a tiny dissipating ink-smoke droplet near the wispy tip of a Nightmare-Fuel filament."""
    if strength < 0.05 or radius < 0.8:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    gr = radius * 2.1
    if variant == "awakened" and is_crimson_ember:
        ImageDraw.Draw(glow_img).ellipse((cx - gr, cy - gr, cx + gr, cy + gr), fill=(78, 20, 22, int(round(130 * strength))))
        ImageDraw.Draw(core_img).ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(124, 22, 26, int(round(200 * strength))))
    else:
        ImageDraw.Draw(glow_img).ellipse((cx - gr, cy - gr, cx + gr, cy + gr), fill=(58, 60, 65, int(round(125 * strength))))
        ImageDraw.Draw(core_img).ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(5, 5, 6, int(round(238 * strength))))

# Delicate opalescent rainbow-white ("淡淡的五彩斑斓白") + very pale Pure Brilliance cyan-blue stardust palette for Awakened
OPAL_STARDUST_PALETTE = (
    ((255, 242, 248), (242, 214, 228)),  # whisper pearl-blush white
    ((224, 248, 255), (168, 232, 248)),  # very pale Pure Brilliance cyan-blue
    ((244, 240, 255), (218, 210, 246)),  # whisper pearl-lavender white
    ((236, 254, 246), (196, 242, 226)),  # whisper pearl-mint white
    ((255, 250, 238), (242, 232, 204)),  # whisper warm-ivory pearl white
    ((216, 246, 254), (158, 226, 246)),  # very pale Pure Brilliance ice-cyan
)

def _draw_brilliance_star(core_img, glow_img, center_fx, radius, strength, tilt=0.0, variant="base", palette_idx=0):
    """Render an ultra-delicate miniature 4-point lunar star sparkle (pure white on Base; opalescent white / pale cyan on Awakened)."""
    if strength < 0.05 or radius < 1.6:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    gr = radius * 1.30
    if variant == "awakened":
        body_rgb, glow_rgb = OPAL_STARDUST_PALETTE[palette_idx % len(OPAL_STARDUST_PALETTE)]
        core_rgb = (255, 255, 255)
    else:
        glow_rgb, body_rgb, core_rgb = (224, 226, 230), (246, 247, 250), (255, 255, 255)
    ImageDraw.Draw(glow_img).ellipse(
        (cx - gr, cy - gr, cx + gr, cy + gr),
        fill=(*glow_rgb, int(round(min(255.0, 162.0 * strength)))),
    )
    pts = []
    waist = radius * 0.18
    for k in range(8):
        ang = tilt + k * (math.pi / 4.0)
        r = radius if (k % 2 == 0) else waist
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    dr = ImageDraw.Draw(core_img)
    dr.polygon(pts, fill=(*body_rgb, int(round(min(255.0, 246.0 * strength)))))
    cr = max(1.2, radius * 0.25)
    dr.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=(*core_rgb, int(round(min(255.0, 252.0 * strength)))))

def _draw_brilliance_mote(core_img, glow_img, center_fx, radius, strength, variant="base", palette_idx=0):
    """Render a tiny airy glowing stardust pinpoint (pure white on Base; opalescent white / very pale Pure Brilliance cyan on Awakened)."""
    if strength < 0.05 or radius < 0.8:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    gr = radius * 2.3
    if variant == "awakened":
        core_rgb, glow_rgb = OPAL_STARDUST_PALETTE[palette_idx % len(OPAL_STARDUST_PALETTE)]
    else:
        core_rgb, glow_rgb = (255, 255, 255), (226, 228, 232)
    ImageDraw.Draw(glow_img).ellipse(
        (cx - gr, cy - gr, cx + gr, cy + gr),
        fill=(*glow_rgb, int(round(min(255.0, 158.0 * strength)))),
    )
    ImageDraw.Draw(core_img).ellipse(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        fill=(*core_rgb, int(round(min(255.0, 248.0 * strength)))),
    )

# Exact measured blade-crack anchor points inside master.png's crystal veins (full 1024x1024 coords):
# (anchor_x, anchor_y, drift_out_sign, length, max_width, t_offset, phase_offset, has_crimson_trace)
BLADE_CRACK_EMITTERS = (
    (442.0, 543.0, +0.46, 114.0, 5.8, 0.04, 0.4, True),
    (488.0, 492.0, +0.58, 122.0, 5.4, 0.31, 1.9, False),
    (509.0, 452.0, -0.44, 112.0, 5.2, 0.58, 3.2, True),
    (546.0, 350.0, -0.56, 124.0, 5.8, 0.17, 4.7, True),
    (586.0, 356.0, +0.56, 112.0, 5.2, 0.74, 0.9, False),
    (632.0, 318.0, +0.58, 102.0, 4.8, 0.43, 2.6, True),
    (692.0, 244.0, +0.46,  86.0, 4.2, 0.86, 5.1, False),
)

# Measured dorsal spine emitters along SPINE (u_anchor, out_bias, length, max_width, t_offset, phase_offset, has_crimson_trace)
SPINE_SMOKE_EMITTERS = (
    (0.14, 0.42, 136.0, 7.2, 0.00, 0.2, True),
    (0.24, 0.48, 146.0, 6.8, 0.50, 1.7, False),
    (0.35, 0.44, 152.0, 7.4, 0.19, 3.1, True),
    (0.47, 0.50, 148.0, 7.0, 0.69, 4.4, True),
    (0.58, 0.44, 140.0, 6.4, 0.36, 0.9, False),
    (0.69, 0.40, 128.0, 6.0, 0.84, 2.5, True),
    (0.79, 0.36, 114.0, 5.4, 0.12, 3.9, False),
    (0.89, 0.30,  96.0, 4.6, 0.61, 5.3, False),
)

# Per-phase restrained Nightmare-Fuel smoke & minimalist lunar stardust profiles across all 8 moon phases:
# (flow_dir, smoke_amp, lunar_amp, spine_smoke_n, crack_smoke_n, star_count, dust_count, nerve_beat_amp, is_full)
PHASE_VFX = (
    # new: richest Nightmare-Fuel filamentous smoke from both spine & blade cracks; ZERO lunar stardust
    (+1, 1.00, 0.00, 8, 7, 0,  0, 1.00, False),
    # waxing_quarter: rich shadow smoke + minimal emerging lunar stardust
    (+1, 0.90, 0.48, 7, 6, 2,  7, 0.92, False),
    # waxing_half: balanced filamentous shadow smoke + delicate sparse lunar stardust
    (+1, 0.84, 0.78, 6, 5, 3, 10, 0.86, False),
    # waxing_threequarter: refined shadow smoke + airy lunar stardust streaming guard -> tip
    (+1, 0.72, 0.92, 5, 5, 4, 12, 0.78, False),
    # full: lively continuous lunar stardust drift (NEVER static!) + sleek living smoke wisps from spine & cracks
    (+1, 0.64, 1.00, 5, 4, 5, 14, 0.72, True),
    # waning_threequarter: receding stardust tip -> guard as shadow smoke gathers
    (-1, 0.78, 0.80, 6, 5, 3, 10, 0.84, False),
    # waning_half: deepening filamentous shadow smoke + soft fading stardust
    (-1, 0.88, 0.58, 7, 6, 2,  8, 0.90, False),
    # waning_quarter: rich returning shadow smoke + last faint stardust specks
    (-1, 0.94, 0.34, 7, 6, 1,  5, 0.96, False),
)

def _contour_point(u, side, offset):
    """Sample a clean point hugging SPINE (side=-1) or EDGE (side=+1) at outward offset."""
    u_clamped = min(max(u, 0.0), 1.0)
    p_sp, p_ed, _, tan, n_edge = blade_frame(u_clamped)
    if u > 1.0:
        over = (u - 1.0) * 620.0
        p_sp = p_sp + tan * over
        p_ed = p_ed + tan * over
    if side < 0:
        pos = p_sp - n_edge * offset
        out_n = -n_edge
    else:
        pos = p_ed + n_edge * offset
        out_n = n_edge
    return pos, tan, out_n

def _build_tai_chi_layers(phase_id, n, variant="base"):
    """Render Nightmare-Fuel filamentous black ink smoke (+5% crimson on Awakened) from spine & blade cracks + restrained lunar stardust."""
    j = PHASES.index(phase_id)
    t = n / FRAMES
    (flow_dir, smoke_amp, lunar_amp, n_sp_sm, n_cr_sm, n_star, n_dust, beat_amp, is_full) = PHASE_VFX[j]

    size = (FXBOX[2] - FXBOX[0], FXBOX[3] - FXBOX[1])
    back_core = Image.new("RGBA", size, (0, 0, 0, 0))
    back_glow = Image.new("RGBA", size, (0, 0, 0, 0))
    front_core = Image.new("RGBA", size, (0, 0, 0, 0))
    front_glow = Image.new("RGBA", size, (0, 0, 0, 0))

    # Couple smoke exhalation subtly to the Shadow Atrium tree-branch heartbeat
    hb = _scalar_atrium_pulse(t)
    smoke_pulse = 1.0 + 0.16 * beat_amp * hb

    def emit_smoke_plume(origin_xy, drift_dir, perp_dir, length, max_w, prog, phase_off, alpha_mul, dst_core, dst_glow, has_crimson, dual_strand=True):
        """Emit an organic curling Nightmare-Fuel filamentous smoke wisp drifting smoothly from origin_xy."""
        life_env = (math.sin(math.pi * prog) ** 0.50) * alpha_mul
        if life_env < 0.04:
            return
        head_dist = length * (0.30 + 0.88 * prog)
        tail_dist = length * max(0.0, (prog - 0.38) * 0.78)
        if head_dist - tail_dist < 14.0:
            return

        samples = 24
        s_grid = np.linspace(0.0, 1.0, samples)
        pts = np.empty((samples, 2), dtype=np.float64)
        ws = np.empty((samples,), dtype=np.float64)

        for idx, s in enumerate(s_grid):
            d = tail_dist + s * (head_dist - tail_dist)
            frac = d / max(length, 1.0)
            # Graceful wind-swept rising Nightmare-Fuel smoke curl
            curl1 = math.sin(math.tau * (1.05 * frac - prog * 1.0) + phase_off) * (5.5 + 13.5 * (frac ** 1.12))
            curl2 = math.sin(math.tau * (2.15 * frac - prog * 1.0) + phase_off * 1.7) * (2.0 + 3.8 * frac)
            pos = origin_xy + drift_dir * d + perp_dir * (curl1 + curl2) - FXOR
            pts[idx] = pos
            # Tapered filamentous ink profile: slender root -> smoky heart -> razor-thin curling hair tip
            shape_w = (math.sin(math.pi * s) ** 0.66) * (1.08 - 0.72 * s)
            ws[idx] = max_w * shape_w * (0.85 + 0.15 * (1.0 - prog))

        for _ in range(3):
            pts[1:-1] = 0.25 * pts[:-2] + 0.50 * pts[1:-1] + 0.25 * pts[2:]

        _draw_nightmare_smoke_filament(dst_core, dst_glow, pts, ws, min(1.0, life_env), variant=variant, has_crimson=has_crimson)

        # Delicate gossamer hair-thin secondary split tendril for authentic Nightmare Fuel wispy texture
        if dual_strand and max_w >= 4.2:
            pts2 = pts.copy()
            for idx, s in enumerate(s_grid):
                split = math.sin(math.pi * s) * (4.2 + 7.5 * s) * (1.0 if (int(phase_off * 10) % 2 == 0) else -1.0)
                pts2[idx] = pts[idx] + perp_dir * split + drift_dir * (5.0 * s)
            ws2 = ws * 0.44
            _draw_nightmare_smoke_filament(dst_core, dst_glow, pts2, ws2, min(1.0, life_env * 0.80), variant=variant, has_crimson=False)

        # Tiny dissipating ink mote detaching near the wispy tip
        if prog > 0.32 and prog < 0.92:
            tip_mote = pts[-2] + drift_dir * (5.0 + 9.0 * prog) + perp_dir * (math.sin(phase_off + prog * 5.0) * 4.5)
            m_env = math.sin(math.pi * ((prog - 0.32) / 0.60)) * life_env * 0.88
            _draw_smoke_mote(dst_core, dst_glow, tip_mote, 1.8 + 1.0 * (max_w / 7.4), m_env,
                             variant=variant, is_crimson_ember=(has_crimson and (int(phase_off * 7) % 3 == 0)))

    # 1. Dorsal Spine Nightmare-Fuel Filamentous Ink Smoke (刀背飘出细丝状纯黑墨烟)
    for k in range(n_sp_sm):
        u_anc, out_b, slen, mw, t_o, pho, has_cr = SPINE_SMOKE_EMITTERS[k]
        prog = (t + t_o) % 1.0
        p_sp, _, _, tan, n_edge = blade_frame(u_anc)
        out_sp = -n_edge
        # Swept gracefully along the blade spine contour & softly peeling outward like real rising ink smoke
        drift = tan * (0.90 if flow_dir > 0 else 0.68) + out_sp * out_b
        drift = drift / max(float(np.linalg.norm(drift)), 1e-6)
        perp = np.array((-drift[1], drift[0]), dtype=np.float64)
        orig = p_sp - out_sp * 2.5
        env = smoke_amp * smoke_pulse * (0.96 if k % 2 == 0 else 0.84)
        emit_smoke_plume(orig, drift, perp, slen * (0.88 + 0.20 * smoke_amp), mw, prog, pho, env,
                         back_core, back_glow, has_crimson=has_cr, dual_strand=(k % 2 == 0))

    # 2. Blade-Crack Nightmare-Fuel Filamentous Ink Smoke (刀身裂纹处同时飘出细丝状墨烟)
    for k in range(n_cr_sm):
        cx, cy, out_s, slen, mw, t_o, pho, has_cr = BLADE_CRACK_EMITTERS[k]
        prog = (t + t_o) % 1.0
        u_est = min(max(0.18 + k * 0.10, 0.15), 0.85)
        _, _, _, tan, n_edge = blade_frame(u_est)
        drift = tan * 0.78 + n_edge * out_s
        drift = drift / max(float(np.linalg.norm(drift)), 1e-6)
        perp = np.array((-drift[1], drift[0]), dtype=np.float64)
        orig = np.array((cx, cy), dtype=np.float64)
        env = smoke_amp * smoke_pulse * 0.90
        emit_smoke_plume(orig, drift, perp, slen * (0.88 + 0.20 * smoke_amp), mw, prog, pho, env,
                         front_core, front_glow, has_crimson=has_cr, dual_strand=(k % 2 == 0))

    # 3. Minimalist Restrained Drifting Lunar Stardust along cutting EDGE (刀周极少量细微流光星尘, ZERO on New Moon)
    if lunar_amp > 0.01:
        for k in range(n_star):
            seed_o = (k * 0.618034 + 0.07) % 1.0
            prog = (t + seed_o) % 1.0
            u = (0.10 + 0.86 * prog) if flow_dir > 0 else (0.94 - 0.84 * prog)
            spread = (15.0 + 12.0 * (k % 3)) * (0.28 + 0.72 * ((1.0 - prog) ** 0.68)) + math.cos(math.tau * prog + k) * 3.8
            spread *= 0.64 + 0.36 * (1.0 - u)
            pos, _, _ = _contour_point(u, +1, max(5.0, spread))
            twinkle = 0.40 + 0.60 * (0.5 + 0.5 * math.sin(math.tau * (t * 2.0 + k * 0.41))) ** 1.5
            env = (math.sin(math.pi * prog) ** 0.52) * lunar_amp * twinkle * 0.90
            s_rad = (4.8 + 2.8 * (k % 3) / 2.0) * (0.76 + 0.24 * twinkle)
            c_dst = front_core if (k % 2 == 0) else back_core
            g_dst = front_glow if (k % 2 == 0) else back_glow
            _draw_brilliance_star(c_dst, g_dst, pos - FXOR, s_rad, env, tilt=0.22 * (k % 3), variant=variant, palette_idx=k)

        for k in range(n_dust):
            seed_o = (k * 0.271828 + 0.15) % 1.0
            prog = (t + seed_o) % 1.0
            u = (0.08 + 0.90 * prog) if flow_dir > 0 else (0.95 - 0.88 * prog)
            spread = (10.0 + 16.0 * ((k * 5) % 4) / 3.0) * (0.24 + 0.76 * ((1.0 - prog) ** 0.68)) + math.sin(math.tau * (prog * 1.5 + k * 0.27)) * 4.2
            spread *= 0.66 + 0.34 * (1.0 - u)
            pos, _, _ = _contour_point(u, +1, max(4.0, spread))
            twinkle = 0.44 + 0.56 * (0.5 + 0.5 * math.sin(math.tau * (t * 3.0 + k * 0.33)))
            env = (math.sin(math.pi * prog) ** 0.50) * lunar_amp * twinkle * 0.88
            d_rad = 1.6 + 1.3 * ((k * 5) % 4) / 3.0
            c_dst = front_core if (k % 2 == 0) else back_core
            g_dst = front_glow if (k % 2 == 0) else back_glow
            _draw_brilliance_mote(c_dst, g_dst, pos - FXOR, d_rad, env, variant=variant, palette_idx=k)

    # Crisp restrained smoke mist blur (avoids muddying fine Nightmare-Fuel filaments!)
    back_layer = back_glow.filter(ImageFilter.GaussianBlur(3.4))
    back_layer.alpha_composite(back_core)
    front_layer = front_glow.filter(ImageFilter.GaussianBlur(3.0))
    front_layer.alpha_composite(front_core)

    # Keep front-layer crack smoke cleanly clear of the living eye socket
    eye_fx = _nerve_anatomy()[8]
    if np.any(eye_fx > 0.01):
        f_arr = np.asarray(front_layer, dtype=np.float32).copy()
        f_arr[:, :, 3] *= (1.0 - np.clip(eye_fx * 0.92, 0.0, 1.0))
        front_layer = Image.fromarray(np.rint(np.clip(f_arr, 0, 255)).astype(np.uint8), "RGBA")

    return back_layer, front_layer

def atmosphere(phase_id, n, variant="base"):
    """Combined FXBOX atmosphere preview (back + front merged)."""
    back_l, front_l = _build_tai_chi_layers(phase_id, n, variant=variant)
    back_l.alpha_composite(front_l)
    return back_l

@lru_cache(maxsize=8)
def pulse_geometry(phase_id):
    _,_,_,facet,_,eye,_,u,norm,x,y=geometry()
    gu=np.array((.0,.12,.22,.37,.53,.69,.84,1.))
    center=np.interp(u,gu,(-9,4,7,-2,0,1,-5,0))
    lane=norm-center
    widths=(4.8,5.8,4.2)
    mid=(17+12*np.sin(u*5.2),55-18*u,-19+8*np.sin(5.5*u+.5))
    veins=[np.exp(-((lane-m)/w)**2)*facet*ease((u-.035)/.07)*ease((1.0-u)/.07) for m,w in zip(mid,widths)]
    return u,[np.float32(v) for v in veins]

def _apply_blade_living_surface(patch_rgb, phase_id, n, variant="base"):
    """Preserve pure physical Shadow Atrium elastic tree-branch pulsation + subtle living opalescent/white lunar sheen."""
    j = PHASES.index(phase_id)
    t = n / FRAMES
    _, _, lunar_amp, _, _, _, _, beat_amp, is_full = PHASE_VFX[j]
    col = patch_rgb.astype(np.float32)

    # 1. Flowing internal crystal sheen (pure moon-white on Base; living delicate opalescent pearl-white + pale Pure Brilliance cyan on Awakened)
    if lunar_amp > 0.01:
        u, lanes = pulse_geometry(phase_id)
        beam = np.zeros_like(u)
        for k, ink_lane in enumerate(lanes):
            p = (t + (0.0, 0.37, 0.71)[k]) % 1.0
            center = (1.0 - p) if j >= 5 else p
            band = np.exp(-((u - center) / (0.095 if is_full else 0.072)) ** 2)
            beam += band * ink_lane * (math.sin(math.pi * p) ** 0.35)
        if variant == "awakened":
            # Subtle living pearl-opal rainbow shift + whisper of very pale Pure Brilliance cyan-blue
            ang = u * 7.2 - math.tau * t * (1.0 if j <= 4 else -1.0)
            shimmer_rgb = np.stack((
                238.0 + 16.0 * np.cos(ang),
                244.0 + 12.0 * np.cos(ang - 2.15),
                250.0 + 12.0 * np.cos(ang - 4.10),
            ), axis=-1)
            strength = 0.56 * lunar_amp
            col += (np.clip(shimmer_rgb, 0.0, 255.0) - col) * np.clip(beam * strength, 0.0, 0.78)[..., None]
        else:
            white_tint = np.array((252.0, 252.0, 254.0), dtype=np.float32) if j <= 4 else np.array((240.0, 241.0, 243.0), dtype=np.float32)
            strength = 0.50 * lunar_amp
            col += (white_tint - col) * np.clip(beam * strength, 0.0, 0.78)[..., None]

    # 2. Pure physical Shadow Atrium (附身暗影心房) elastic pulsation on tree-branch black nerves!
    # ZERO red glow, ZERO color flashing — pure physical elastic vein bulging + peristaltic thickening!
    dist_out, nx, ny, warp_ring, branch_travel, swell_allow, local_x, local_y, _ = _nerve_anatomy()
    beat = _atrium_pulse(t - 0.24 * branch_travel) * beat_amp

    # (a) True 2D inverse elastic warp: physically expands the drawn black branch walls & flexes adjacent crystal
    disp = 4.8 * beat * warp_ring
    coord = np.stack((local_x - nx * disp, local_y - ny * disp), axis=-1)
    warped = sample(col, coord)
    # Blend smoothly strictly inside swell_allow so outer blade outline, spine plate & eye stay pixel-locked
    col = col + (warped - col) * swell_allow[..., None]

    # (b) Pure matte-black capillary reinforcement so razor-thin tree-branch twigs visibly thicken smoothly too
    swell_radius = 3.1 * beat
    swell_alpha = ease((swell_radius - dist_out) / 1.85) * (dist_out > 0.0) * swell_allow
    vessel_black = np.array((7.0, 7.0, 8.0), dtype=np.float32)
    col = col * (1.0 - swell_alpha[..., None]) + vessel_black * swell_alpha[..., None]

    return np.uint8(np.rint(np.clip(col, 0.0, 255.0)))

@lru_cache(maxsize=12)
def _weapon(phase_id, n, variant="base"):
    surface_im = surface(phase_id, variant=variant)
    back_layer, front_layer = _build_tai_chi_layers(phase_id, n, variant=variant)

    base = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    base.alpha_composite(back_layer, FXBOX[:2])

    patch = np.array(surface_im.crop(METAL))
    patch[:, :, :3] = _apply_blade_living_surface(patch[:, :, :3], phase_id, n, variant=variant)
    im = surface_im.copy()
    im.paste(Image.fromarray(patch), METAL[:2])
    base.alpha_composite(im)

    base.alpha_composite(front_layer, FXBOX[:2])
    return base

def weapon(phase_id, state="balanced", time=0.0, variant="base"):
    """Registered independent frame, natural lunar influence, seconds, variant ('base' or 'awakened')."""
    if state not in ("balanced", "natural", None):
        raise ValueError("This reference has one natural allegiance per moon phase")
    return _weapon(phase_id, cel_index(time), variant=variant).copy()


