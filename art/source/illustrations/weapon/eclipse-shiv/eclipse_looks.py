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

# Awakened Phase Eye: same clean white sclera as Base, with obsidian-crimson <-> opalescent pearl-white + pale Pure Brilliance cyan-blue iris:
# (white_sclera, obsidian_dark_iris, crimson_ember_ring, opalescent_white_iris, lit_brilliance)
AWAKENED_EYE_PALETTES = (
    ((98, 98, 100),   (22, 9, 11),  (98, 19, 22),  (228, 244, 248), 0.00), # new: white sclera + dark obsidian-crimson iris
    ((152, 152, 154), (25, 10, 12), (104, 20, 23), (234, 246, 250), 0.86), # waxing_quarter
    ((188, 188, 190), (25, 10, 12), (104, 20, 23), (242, 249, 252), 0.93), # waxing_half
    ((216, 216, 218), (23, 10, 12), (96, 19, 22),  (246, 252, 254), 0.98), # waxing_threequarter
    ((236, 236, 238), (20, 10, 12), (86, 18, 20),  (250, 254, 255), 1.00), # full: white sclera + opalescent pearl-white/pale-cyan iris
    ((204, 204, 206), (23, 10, 12), (96, 19, 22),  (244, 250, 253), 0.96), # waning_threequarter
    ((172, 172, 174), (25, 10, 12), (104, 20, 23), (238, 247, 251), 0.90), # waning_half
    ((134, 134, 136), (22, 9, 11),  (98, 19, 22),  (226, 240, 246), 0.78), # waning_quarter
)

def _paint_phase_eye(metal_rgb, j, m_metal_lum, pose="center", variant="base"):
    """Render the living 8-phase eye, gaze direction & shadow eyelids onto the METAL patch."""
    du, dv, close_frac = EYE_POSE_PARAMS[pose]
    eye_open, iris_disc, iris_rim_dark, lit_moon, dark_moon, eclipse_rim, catch_spot, nz, su, sv = _phase_eye_fields(j, du, dv)
    u_norm0 = np.clip(su / 52.0, -1.0, 1.0)
    sock_h0 = 21.0 * np.sqrt(np.maximum(0.0, 1.0 - u_norm0 * u_norm0))
    rim_shadow = ease((np.abs(sv) - sock_h0 * 0.55) / np.maximum(sock_h0 * 0.45, 2.0))[..., None]

    if variant == "awakened":
        # Awakened: white sclera (same as Base) + obsidian-crimson <-> opalescent pearl-white/pale-cyan iris
        sclera_c, obs_dark_c, ember_c, opal_c, lit_bril = AWAKENED_EYE_PALETTES[j]
        sclera_c = np.array(sclera_c, dtype=np.float32)
        obs_dark_c = np.array(obs_dark_c, dtype=np.float32)
        ember_c = np.array(ember_c, dtype=np.float32)
        opal_c = np.array(opal_c, dtype=np.float32)

        eye_rgb = sclera_c * (1.0 - 0.14 * rim_shadow)
        r_iris = 20.5
        eu = (su - du) / r_iris
        ev = (sv - dv) / r_iris
        r = np.sqrt(np.maximum(eu * eu + ev * ev, 1e-8))
        inner_ring = np.exp(-((r - 0.60) / 0.22) ** 2) * iris_disc
        outer_dark = ease((r - 0.68) / 0.32) * iris_disc

        # Dark-moon half: deep pitch-black obsidian with +10% richer Nightmare-Fuel dark crimson inner glow
        dark_iris = obs_dark_c * (0.72 + 0.28 * nz[..., None])
        dark_iris = dark_iris + (ember_c - dark_iris) * np.clip(inner_ring * 0.56, 0.0, 1.0)[..., None]
        dark_iris = dark_iris * (1.0 - 0.66 * outer_dark[..., None]) + np.array((6.0, 5.0, 6.0), dtype=np.float32) * (0.66 * outer_dark[..., None])

        # Lit-moon half: luminous opalescent pearl-white with a whisper-pale Pure Brilliance cyan-blue rim
        moon_iris = (opal_c * lit_bril) * (0.88 + 0.14 * nz[..., None])
        # Subtle pastel pearl-iridescent kiss across the lit iris
        opal_ang = eu * 2.6 - ev * 1.8
        opal_tint = np.stack((np.cos(opal_ang) * 9.5, np.cos(opal_ang - 2.1) * 8.5, np.cos(opal_ang - 4.2) * 10.5), axis=-1)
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

        glint_c = np.array((128.0, 46.0, 50.0), dtype=np.float32) if j == 0 else np.array((246.0, 252.0, 255.0), dtype=np.float32)
        iris_rgb += (glint_c - iris_rgb) * np.clip(catch_spot * 0.50, 0.0, 0.60)[..., None]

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
        # Awakened lunar crystal: "淡淡的五彩斑斓白 (+5%) + 一点纯粹辉煌的非常淡的青蓝色"
        # 1. Delicate mother-of-pearl / Opal Precious Gem iridescent shimmer across the luminous white facets
        opal_theta = lungo * 8.6 + (transverse / 82.0) * 3.1 + (m_metal_lum / 128.0) * 1.9
        opal_env = ease((c_val - 88.0) / 84.0) * (0.64 + 0.36 * phase_lum)
        opal_shift = np.stack((
            np.cos(opal_theta) * 23.0 + np.cos(opal_theta * 1.65 + 1.0) * 8.0,
            np.cos(opal_theta - 2.12) * 21.0 + np.cos(opal_theta * 1.65 - 0.9) * 8.0,
            np.cos(opal_theta - 4.18) * 24.0 + np.cos(opal_theta * 1.65 + 2.3) * 8.0,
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

# Exact orthonormal DST held-screen basis in 1536x1024 master coords (verified against build_eclipse_shiv.MATRIX):
# SCREEN_UP_MASTER -> (0, -1) screen UP; SCREEN_LEFT_MASTER -> (-1, 0) screen LEFT (outward from black dorsal spine)
SCREEN_UP_MASTER = np.array((-0.8089, 0.5880), dtype=np.float64)
SCREEN_LEFT_MASTER = np.array((-0.5880, -0.8089), dtype=np.float64)

# Tight sub-crops inside FXBOX covering the black dorsal spine flames and the cutting-edge moonlight aura
FLAME_SUB = (38, 128, 608, 724)  # relative to FXBOX[:2] -> master x in [110, 680], y in [140, 736]
EDGE_SUB = (218, 28, 738, 728)   # relative to FXBOX[:2] -> master x in [290, 810], y in [40, 740]

# Exact user-confirmed widened 3 recessed dorsal spine flame channels ("刀背上的窄长内槽，被两处凸起的黑刃隔开"):
# Flames ignite strictly along these 3 recessed channel seams; the 2 protruding black dorsal fins
# (Fin 1 & Fin 2) spawn ZERO flames and cleanly occlude in front in 3D perspective.
SPINE_SLOT_LINES = (
    # Slot 1: collar bevel beside Phase Eye -> widened Bay 1 concave trough (stops at Fin 1)
    (
        (208, 672), (230, 646), (254, 610), (286, 570), (316, 536),
        (340, 506), (346, 484), (336, 466), (312, 456),
    ),
    # Slot 2: widened Bay 2 deep C-trough between Fin 1 and Fin 2 (stops at Fin 2)
    (
        (354, 424), (352, 446), (366, 462), (392, 464), (422, 450),
        (448, 424), (466, 392), (466, 366), (448, 349), (418, 350),
    ),
    # Slot 3: widened Bay 3 concave trough past Fin 2
    (
        (470, 314), (470, 338), (486, 354), (514, 355), (542, 344), (568, 323),
    ),
)

# Front-facing blade cheek + Phase Eye + crystal blade + BOTH protruding raised black dorsal fins (Fin 1 & Fin 2).
# Everything inside this polygon sits in front of the 3 recessed flame channels and cleanly occludes rising flames.
SPINE_OCCLUDER_POLY = (
    ((165, 720), (192, 688))
    + SPINE_SLOT_LINES[0]
    + ((302, 470), (291, 478), (308, 450), (336, 428), (378, 415))  # Raised Fin 1 protruding in front
    + SPINE_SLOT_LINES[1]
    + ((402, 366), (391, 375), (412, 344), (446, 320), (508, 303))  # Raised Fin 2 protruding in front
    + SPINE_SLOT_LINES[2]
    + ((592, 286), (640, 220), (760, 80), (800, 350), (650, 620), (420, 800), (140, 840))
)

def _exact_edt_2d(mask_bool, max_r=64):
    """Fast separable exact 2D Euclidean Distance Transform outside mask_bool (pure NumPy)."""
    inf = float((max_r + 2) ** 2)
    d2_y = np.where(mask_bool, 0.0, inf).astype(np.float32)
    for dy in range(1, max_r + 1):
        dy2 = float(dy * dy)
        np.minimum(d2_y[dy:, :], np.where(mask_bool[:-dy, :], dy2, inf), out=d2_y[dy:, :])
        np.minimum(d2_y[:-dy, :], np.where(mask_bool[dy:, :], dy2, inf), out=d2_y[:-dy, :])
    d2 = d2_y.copy()
    for dx in range(1, max_r + 1):
        dx2 = float(dx * dx)
        np.minimum(d2[:, dx:], d2_y[:, :-dx] + dx2, out=d2[:, dx:])
        np.minimum(d2[:, :-dx], d2_y[:, dx:] + dx2, out=d2[:, :-dx])
    return np.sqrt(np.minimum(d2, float((max_r + 1) ** 2))).astype(np.float32)

@lru_cache(maxsize=1)
def _spine_flame_grid():
    """Precompute exact 3D-perspective distance field covering 100% of the 3 user-widened dorsal spine channels."""
    sx0, sy0, sx1, sy1 = FLAME_SUB
    x0, y0, x1, y1 = FXBOX[0] + sx0, FXBOX[1] + sy0, FXBOX[0] + sx1, FXBOX[1] + sy1
    sh, sw = y1 - y0, x1 - x0
    m_crop = master().crop((x0, y0, x1, y1))
    sub_alpha = np.asarray(m_crop.getchannel("A"), dtype=np.float32) / 255.0
    sub_solid = sub_alpha > 0.5

    # Front face + BOTH protruding black dorsal fins (Fin 1 & Fin 2) strictly occlude flames in front.
    occ_im = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(occ_im).polygon([(px - x0, py - y0) for px, py in SPINE_OCCLUDER_POLY], fill=255)
    occ_bool = np.asarray(occ_im) > 127
    occ_soft = np.asarray(occ_im.filter(ImageFilter.GaussianBlur(0.9)), dtype=np.float32) / 255.0

    my, mx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    lungo = ((mx - 329.0) * 0.606 - (my - 633.0) * 0.797) / 667.0
    collar_cut = ((mx - 204.0) * 0.629 - (my - 672.0) * 0.778) > -8.0
    tip_cut = lungo < 0.618

    # Exact pixel mask of the 3 user-marked dorsal spine troughs (100% covered in solid burning fire!)
    trough_bool = sub_solid & (~occ_bool) & collar_cut & tip_cut
    seam_im = Image.new("L", (sw, sh), 0)
    for seg in SPINE_SLOT_LINES:
        ImageDraw.Draw(seam_im).line([(px - x0, py - y0) for px, py in seg], fill=255, width=3)
    seam_bool = np.asarray(seam_im) > 127

    # Emitter = 100% of the 3 troughs so dist_trough == 0 across the entire marked zone (zero gaps!)
    # and outside flames grow cleanly at the original compact flame reach.
    emitter_bool = trough_bool | (seam_bool & (~occ_bool))
    dist_trough = _exact_edt_2d(emitter_bool, max_r=64)
    dist_into_occ = _exact_edt_2d(~occ_bool, max_r=6)
    dist_seam = _exact_edt_2d(seam_bool, max_r=32)

    # Screen-aligned orthonormal coordinates (pix_up increases strictly UPWARD in-game; pix_left increases LEFTWARD!)
    ref_x, ref_y = 390.0, 410.0
    dx = mx - ref_x
    dy = my - ref_y
    pix_up = (dx * float(SCREEN_UP_MASTER[0]) + dy * float(SCREEN_UP_MASTER[1])).astype(np.float32)
    pix_left = (dx * float(SCREEN_LEFT_MASTER[0]) + dy * float(SCREEN_LEFT_MASTER[1])).astype(np.float32)

    # Normalize vertical span across the 3 active troughs (0 = lower Slot 3, 1 = upper Slot 1 beside eye)
    r_ups = pix_up[trough_bool]
    u_lo, u_hi = float(r_ups.min()), float(r_ups.max())
    U_up = ((pix_up - u_lo) / max(u_hi - u_lo, 1.0)).astype(np.float32)

    # Strictly occluded in front by front face + Fin 1 + Fin 2 (+ tiny 1.6px anti-alias weld on the 3 inner seams).
    occ_guard = np.maximum(
        1.0 - occ_soft,
        ease((1.6 - dist_into_occ) / 1.4) * ease((2.5 - dist_seam) / 1.8),
    )
    collar_allow = ease(((mx - 204.0) * 0.629 - (my - 672.0) * 0.778 + 10.0) / 14.0)
    tip_allow = ease((0.635 - lungo) / 0.045)
    trough_soft = np.asarray(
        Image.fromarray(np.uint8(trough_bool * 255)).filter(ImageFilter.GaussianBlur(0.8)),
        dtype=np.float32,
    ) / 255.0
    dorsal_allow = (np.maximum(trough_soft, collar_allow * tip_allow) * occ_guard).astype(np.float32)

    loc_y, loc_x = np.mgrid[0:sh, 0:sw].astype(np.float32)
    return dist_trough, dist_seam, U_up, pix_left, dorsal_allow, trough_soft, loc_x, loc_y

def _render_spine_torch_flame(t, flame_amp, beat_amp, variant="base"):
    """Synthesize compact shadow flames fully covering the 3 dorsal spine troughs and rising off the spine."""
    dist_trough, dist_seam, U_up, pix_left, dorsal_allow, trough_soft, loc_x, loc_y = _spine_flame_grid()
    hb = _scalar_atrium_pulse(t) if variant == "awakened" else 0.0
    flame_scale = (0.84 + 0.20 * flame_amp) * (1.0 + 0.10 * beat_amp * hb)
    strength = min(1.0, 0.96 * (0.85 + 0.15 * flame_amp))

    u_coord = U_up
    l_coord = pix_left / 140.0

    # Original compact wind breeze (no artificial outward push)
    wind_breeze = 6.0 * math.sin(math.tau * t + 0.35) + 2.5 * math.sin(math.tau * 2.0 * t + 1.9)

    p1 = math.tau * (4.0 * u_coord - 1.3 * l_coord - 1.0 * t) + 0.5
    p2 = math.tau * (7.2 * u_coord - 2.2 * l_coord - 2.0 * t) + 2.2
    p3 = math.tau * (11.0 * u_coord + 2.8 * l_coord - 2.0 * t) + 4.1
    p4 = math.tau * (6.2 * u_coord + 2.0 * l_coord - 3.0 * t) + 1.3

    # ZERO advection inside trough_bool (dist_trough == 0 -> 100% seamless coverage of the 3 marked troughs);
    # outside trough_bool, compact short tongues lift upward & flutter naturally in the wind!
    d_norm = np.clip(dist_trough / 34.0, 0.0, 1.8)
    lift_w = ease((dist_trough - 0.8) / 10.0) * ease((54.0 - dist_trough) / 22.0)
    shear_curve = np.maximum(0.0, d_norm) ** 1.32
    up_shift = (19.0 * shear_curve + (4.2 * np.sin(p1) + 2.6 * np.cos(p2)) * lift_w) * flame_scale
    left_shift = (wind_breeze * shear_curve + (4.8 * np.sin(p2) + 2.8 * np.cos(p3)) * lift_w) * flame_scale

    src_x = loc_x - (up_shift * float(SCREEN_UP_MASTER[0]) + left_shift * float(SCREEN_LEFT_MASTER[0]))
    src_y = loc_y - (up_shift * float(SCREEN_UP_MASTER[1]) + left_shift * float(SCREEN_LEFT_MASTER[1]))
    dist_adv = sample(dist_trough[..., None], np.stack((src_x, src_y), axis=-1))[..., 0]
    adv_mix = ease((dist_trough - 0.8) / 12.0) * 0.84
    d_fire = dist_trough * (1.0 - adv_mix) + dist_adv * adv_mix

    # Original compact short flame reach outside the 3 covered troughs
    u_shear = u_coord - (0.095 + 0.022 * math.sin(math.tau * t + 0.35)) * shear_curve
    w1 = 0.5 + 0.5 * np.sin(math.tau * (4.8 * u_shear - 0.7 * l_coord - 1.0 * t) + 0.4)
    w2 = 0.5 + 0.5 * np.sin(math.tau * (8.2 * u_shear - 1.2 * l_coord - 2.0 * t) + 2.5)
    w3 = 0.5 + 0.5 * np.cos(math.tau * (12.0 * u_shear + 1.4 * l_coord - 3.0 * t) + 1.1)
    end_taper = ease((u_coord + 0.04) / 0.10) * ease((1.04 - u_coord) / 0.11)
    reach_px = (
        6.2
        + 17.0 * (w1 ** 2.20)
        + 11.0 * (w2 ** 2.45)
        + 4.8 * (w3 ** 2.25)
    ) * flame_scale * (0.34 + 0.66 * end_taper)

    wisp_n = (0.5 + 0.5 * np.sin(math.tau * (6.0 * u_shear - 2.4 * l_coord - 2.0 * t) + 0.9)) * (0.5 + 0.5 * np.cos(p4))
    wisp_band = np.exp(-((d_fire - (reach_px + 4.5)) / 3.8) ** 2)
    crest_wisps = ease((wisp_n - 0.49) / 0.28) * wisp_band * end_taper * 0.48

    # Guarantee 100% solid fire density inside the 3 marked troughs + compact flickering tongues outside
    raw_d = ((reach_px - d_fire) / 9.8) + crest_wisps
    density = np.maximum(trough_soft * 1.15, np.clip(raw_d, 0.0, 1.4)) * dorsal_allow

    outer_halo = ease((density - 0.02) / 0.20) * 0.65
    flame_body = ease((density - 0.14) / 0.22)
    alpha = np.clip(np.maximum(np.maximum(outer_halo, flame_body) * strength, trough_soft * dorsal_allow * 0.98), 0.0, 0.98)

    # Velvety pitch-black fire body + subtle animated charcoal-smoke heat folds inside the covered troughs & tongues
    eddy = (0.5 + 0.5 * np.sin(math.tau * (6.5 * u_shear - 2.2 * l_coord - 2.0 * t) + 1.4)) * (0.5 + 0.5 * np.cos(p3 - 0.8))
    internal_fold = (
        ease((eddy - 0.48) / 0.34)
        * ease((density - 0.22) / 0.24)
        * (0.55 * trough_soft + ease((0.92 - density) / 0.36) * ease((dist_trough - 1.5) / 6.0))
    )
    rim_w = np.clip(outer_halo * (1.0 - flame_body * 0.88), 0.0, 1.0)
    r = 4.0 + rim_w * 90.0 + internal_fold * 34.0
    g = 4.0 + rim_w * 94.0 + internal_fold * 36.0
    b = 5.0 + rim_w * 101.0 + internal_fold * 41.0

    # Awakened ONLY: deep understated Nightmare-Fuel crimson calibrated to exact -30% vs prior build (70.4% px / 70.5% energy)
    if variant == "awakened":
        heart_band = ease((dist_seam - 1.0) / 3.0) * ease((15.0 - dist_seam) / 6.5) * ease((density - 0.60) / 0.25) * end_taper
        ember_wave = (
            0.55 * (0.5 + 0.5 * np.sin(math.tau * (4.8 * u_shear - 1.1 * l_coord - 2.0 * t) + 0.6))
            + 0.45 * (0.5 + 0.5 * np.cos(math.tau * (8.4 * u_shear + 1.4 * l_coord - 1.0 * t) + 2.3))
        )
        crimson_m = ease((ember_wave * heart_band - 0.670) / 0.16) * 0.80
        crimson_hot = ease((ember_wave * heart_band - 0.760) / 0.13)
        r = r * (1.0 - crimson_m) + (108.0 + 30.0 * crimson_hot) * crimson_m
        g = g * (1.0 - crimson_m) + (14.0 + 8.0 * crimson_hot) * crimson_m
        b = b * (1.0 - crimson_m) + (18.0 + 8.0 * crimson_hot) * crimson_m

    front_rgba = np.zeros((*dist_trough.shape, 4), dtype=np.uint8)
    front_rgba[:, :, 0] = np.clip(np.rint(r), 0, 255).astype(np.uint8)
    front_rgba[:, :, 1] = np.clip(np.rint(g), 0, 255).astype(np.uint8)
    front_rgba[:, :, 2] = np.clip(np.rint(b), 0, 255).astype(np.uint8)
    front_rgba[:, :, 3] = np.clip(np.rint(alpha * 255.0), 0, 255).astype(np.uint8)
    front_flame = Image.fromarray(front_rgba, "RGBA")
    back_flame = Image.new("RGBA", front_flame.size, (0, 0, 0, 0))
    return back_flame, front_flame

@lru_cache(maxsize=1)
def _edge_moonlight_grid():
    """Precompute exact pixel-true 2D distance field along the curved cutting-edge blade & tip for soft moonlight aura."""
    sx0, sy0, sx1, sy1 = EDGE_SUB
    x0, y0, x1, y1 = FXBOX[0] + sx0, FXBOX[1] + sy0, FXBOX[0] + sx1, FXBOX[1] + sy1
    m_crop = master().crop((x0, y0, x1, y1))
    sub_alpha = np.asarray(m_crop.getchannel("A"), dtype=np.float32) / 255.0
    solid = sub_alpha > 0.5

    my, mx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    lungo = ((mx - 329.0) * 0.606 - (my - 633.0) * 0.797) / 667.0
    transverse = (mx - 329.0) * 0.797 + (my - 633.0) * 0.606
    guard_m = ease(((mx - 235.0) * 0.70 - (my - 657.0) * 0.72 + 38.0) / 41.0)

    # Exact pixel-true cutting-edge crystal blade mask (excludes handle, eye & black dorsal spine hooks)
    edge_solid = solid & (guard_m > 0.42) & (lungo >= 0.06) & ((transverse > -4.0) | (lungo > 0.73))
    dist_out = _exact_edt_2d(edge_solid, max_r=44)
    dist_in = _exact_edt_2d(~solid, max_r=12)

    # Strictly keep moonlight aura radiating along the cutting edge & curved white tip (ZERO leak onto black dorsal spine!)
    edge_side = np.maximum(
        ease((transverse + 2.0) / 18.0),
        ease((lungo - 0.72) / 0.11),
    )
    edge_allow = (
        edge_side
        * ease((guard_m - 0.28) / 0.20)
        * ease((lungo - 0.04) / 0.12)
    ).astype(np.float32)
    return dist_out, dist_in, lungo.astype(np.float32), transverse.astype(np.float32), edge_allow, sub_alpha

def _render_edge_moonlight_aura(t, flow_dir, lunar_amp, variant="base"):
    """Render a soft, serene moonlight glow radiating gently from the cutting blade edge (pure white on Base; opalescent rainbow-white on Awakened)."""
    dist_out, dist_in, lungo, transverse, edge_allow, sub_alpha = _edge_moonlight_grid()

    # Smooth living moonlight breath & silk-like phase wave (continuous on full moon too — never frozen!)
    breath = 0.88 + 0.12 * math.sin(math.tau * t + 0.5)
    flow_w1 = 0.5 + 0.5 * np.sin(math.tau * (1.8 * lungo - flow_dir * 1.0 * t) + 0.3)
    flow_w2 = 0.5 + 0.5 * np.sin(math.tau * (3.2 * lungo - flow_dir * 2.0 * t) + 2.1)
    shimmer = 0.74 + 0.26 * (0.65 * flow_w1 + 0.35 * flow_w2)

    # Subtle, refined moonlight reach: ~16-24px soft halo on 1536x1024 (~6-9px soft glow in-game — ethereal & restrained!)
    reach = (15.5 + 4.5 * flow_w1) * (0.82 + 0.22 * lunar_amp) * breath
    # Combine crisp near-edge moonlight bloom + smooth airy moonbeam halo falloff
    inner_bloom = np.exp(-((dist_out / 5.2) ** 1.15)) * 0.56
    outer_veil = np.exp(-((dist_out / np.maximum(reach, 4.0)) ** 1.40)) * 0.44
    # Fade smoothly to clean zero before the 44px EDT border so no hard cutoff exists
    far_fade = ease((38.0 - dist_out) / 14.0)
    halo_a = np.clip((inner_bloom + outer_veil) * far_fade * edge_allow * shimmer * lunar_amp * 0.86, 0.0, 0.80)

    # Color of radiating moonlight:
    if variant == "awakened":
        # Luminous opalescent rainbow-white ("刀身五彩斑斓白的白光") + whisper of pale Pure Brilliance ice-cyan
        opal_ang = lungo * 8.4 - flow_dir * math.tau * t + (transverse / 90.0) * 1.4 + dist_out * 0.032
        core_w = np.exp(-((dist_out / 4.2) ** 1.25))
        r = 232.0 + 24.0 * np.cos(opal_ang) + 8.0 * np.cos(opal_ang * 1.65 + 1.0)
        g = 236.0 + 20.0 * np.cos(opal_ang - 2.12) + 8.0 * np.cos(opal_ang * 1.65 - 0.9)
        b = 244.0 + 20.0 * np.cos(opal_ang - 4.18) + 7.0 * np.cos(opal_ang * 1.65 + 2.3)
        # Whisper of pale Pure Brilliance cyan-white in the soft outer moonlight veil
        cyan_k = ease((dist_out - 5.0) / 15.0) * 0.24
        r = r * (1.0 - cyan_k) + 210.0 * cyan_k
        g = g * (1.0 - cyan_k) + 246.0 * cyan_k
        b = b * (1.0 - cyan_k) + 255.0 * cyan_k
        # Crisp pearlescent white kiss right along the immediate razor bevel
        r = r + (255.0 - r) * (core_w * 0.26)
        g = g + (255.0 - g) * (core_w * 0.26)
        b = b + (255.0 - b) * (core_w * 0.26)
    else:
        # Base (non-awakened): 100% pure clean moonlight white ("纯白的白光")
        core_w = np.exp(-((dist_out / 5.5) ** 1.2))
        r = 244.0 + 11.0 * core_w
        g = 246.0 + 9.0 * core_w
        b = 250.0 + 5.0 * core_w

    back_rgba = np.zeros((*dist_out.shape, 4), dtype=np.uint8)
    back_rgba[:, :, 0] = np.clip(np.rint(r), 0, 255).astype(np.uint8)
    back_rgba[:, :, 1] = np.clip(np.rint(g), 0, 255).astype(np.uint8)
    back_rgba[:, :, 2] = np.clip(np.rint(b), 0, 255).astype(np.uint8)
    back_rgba[:, :, 3] = np.clip(np.rint(halo_a * 255.0), 0, 255).astype(np.uint8)
    back_glow = Image.fromarray(back_rgba, "RGBA")

    # Delicate luminous moonlight rim sheen softly kissing the outer ~5px bevel of the cutting blade itself
    rim_a = np.clip(sub_alpha * ease((6.0 - dist_in) / 4.2) * edge_allow * shimmer * lunar_amp * 0.26, 0.0, 0.30)
    front_rgba = np.zeros((*dist_out.shape, 4), dtype=np.uint8)
    front_rgba[:, :, 0] = back_rgba[:, :, 0]
    front_rgba[:, :, 1] = back_rgba[:, :, 1]
    front_rgba[:, :, 2] = back_rgba[:, :, 2]
    front_rgba[:, :, 3] = np.clip(np.rint(rim_a * 255.0), 0, 255).astype(np.uint8)
    front_glow = Image.fromarray(front_rgba, "RGBA")

    return back_glow, front_glow

# Per-phase ignited dorsal shadow-flame & soft cutting-edge moonlight aura profiles across all 8 moon phases:
# (flow_dir, flame_amp, lunar_amp, unused_a, unused_b, unused_c, nerve_beat_amp, is_full)
PHASE_VFX = (
    # new: richest ignited short shadow flames on black dorsal spine; ZERO cutting-edge moonlight glow
    (+1, 1.00, 0.00, 0, 0, 0, 1.00, False),
    # waxing_quarter: strong ignited spine flames + whisper-soft emerging moonlight along cutting edge
    (+1, 0.92, 0.44, 0, 0, 0, 0.92, False),
    # waxing_half: balanced ignited spine flames + gentle serene moonlight aura along cutting edge
    (+1, 0.86, 0.72, 0, 0, 0, 0.86, False),
    # waxing_threequarter: sleek ignited spine flames + luminous flowing moonlight glow guard -> tip
    (+1, 0.76, 0.88, 0, 0, 0, 0.78, False),
    # full: serene, breathing & continuously flowing moonlight aura (NEVER static!) + sleek dorsal shadow flame
    (+1, 0.68, 1.00, 0, 0, 0, 0.72, True),
    # waning_threequarter: receding moonlight glow tip -> guard as spine flame deepens
    (-1, 0.82, 0.76, 0, 0, 0, 0.84, False),
    # waning_half: rich ignited spine flames + soft fading moonlight glow
    (-1, 0.90, 0.54, 0, 0, 0, 0.90, False),
    # waning_quarter: intense ignited spine flames + faint dying moonlight rim
    (-1, 0.96, 0.30, 0, 0, 0, 0.96, False),
)

def _build_tai_chi_layers(phase_id, n, variant="base"):
    """Render exact-contour ignited dorsal spine flames + soft moonlight cutting-edge aura (no scattered particles)."""
    j = PHASES.index(phase_id)
    t = n / FRAMES
    (flow_dir, flame_amp, lunar_amp, _, _, _, beat_amp, is_full) = PHASE_VFX[j]

    size = (FXBOX[2] - FXBOX[0], FXBOX[3] - FXBOX[1])
    back_layer = Image.new("RGBA", size, (0, 0, 0, 0))
    front_layer = Image.new("RGBA", size, (0, 0, 0, 0))

    # 1. Exact-contour ignited short shadow flames along the black dorsal spine
    back_flame, front_flame = _render_spine_torch_flame(t, flame_amp, beat_amp, variant=variant)
    back_layer.alpha_composite(back_flame, FLAME_SUB[:2])
    front_layer.alpha_composite(front_flame, FLAME_SUB[:2])

    # 2. Soft radiating moonlight aura strictly along the cutting blade edge (ZERO on New Moon)
    if lunar_amp > 0.01:
        back_moon, front_moon = _render_edge_moonlight_aura(t, flow_dir, lunar_amp, variant=variant)
        back_layer.alpha_composite(back_moon, EDGE_SUB[:2])
        front_layer.alpha_composite(front_moon, EDGE_SUB[:2])

    # Keep front-layer glows cleanly clear of the living eye socket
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
    _, _, lunar_amp, _, _, _, beat_amp, is_full = PHASE_VFX[j]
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
            # Subtle living pearl-opal rainbow shift (+5%) + whisper of very pale Pure Brilliance cyan-blue
            ang = u * 7.2 - math.tau * t * (1.0 if j <= 4 else -1.0)
            shimmer_rgb = np.stack((
                235.0 + 21.0 * np.cos(ang),
                241.0 + 16.0 * np.cos(ang - 2.15),
                248.0 + 16.0 * np.cos(ang - 4.10),
            ), axis=-1)
            strength = 0.58 * lunar_amp
            col += (np.clip(shimmer_rgb, 0.0, 255.0) - col) * np.clip(beam * strength, 0.0, 0.78)[..., None]
        else:
            white_tint = np.array((252.0, 252.0, 254.0), dtype=np.float32) if j <= 4 else np.array((240.0, 241.0, 243.0), dtype=np.float32)
            strength = 0.50 * lunar_amp
            col += (white_tint - col) * np.clip(beam * strength, 0.0, 0.78)[..., None]

    # 2. Pure physical Shadow Atrium (附身暗影心房) elastic pulsation on tree-branch black nerves — Awakened ONLY!
    # Base (non-awakened) keeps still static black veins; Awakening brings the shadow nerves to life!
    if variant == "awakened":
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


MOON_EDGE_FRAMES = 15


@lru_cache(maxsize=64)
def moon_edge_bloom_cel(n, flow_dir=+1, variant="base"):
    """Direct straight-alpha cutting-edge moonlight cel tailored for DST native GPU SetSymbolBloom (zero light_overlay noise)."""
    dist_out, dist_in, lungo, transverse, edge_allow, sub_alpha = _edge_moonlight_grid()
    t = (n % MOON_EDGE_FRAMES) / float(MOON_EDGE_FRAMES)

    breath = 0.86 + 0.14 * math.sin(math.tau * t + 0.4)
    flow_w1 = 0.5 + 0.5 * np.sin(math.tau * (1.7 * lungo - flow_dir * 1.0 * t) + 0.3)
    flow_w2 = 0.5 + 0.5 * np.sin(math.tau * (3.1 * lungo - flow_dir * 2.0 * t) + 2.0)
    shimmer = 0.72 + 0.28 * (0.65 * flow_w1 + 0.35 * flow_w2)

    # Crisp clean luminous ribbon hugging the cutting bevel + tight soft outer veil;
    # DST's native GPU SetSymbolBloom shader expands this smoothly at native screen resolution!
    reach = (11.5 + 3.5 * flow_w1) * breath
    outer_a = (
        np.exp(-((dist_out / 3.8) ** 1.15)) * 0.62
        + np.exp(-((dist_out / np.maximum(reach, 3.5)) ** 1.45)) * 0.38
    ) * ease((26.0 - dist_out) / 10.0) * (1.0 - sub_alpha * 0.65)
    inner_a = sub_alpha * ease((6.5 - dist_in) / 4.2) * 0.44
    alpha = np.clip(np.maximum(outer_a, inner_a) * edge_allow * shimmer * 0.90, 0.0, 0.88)

    if variant == "awakened":
        opal_ang = lungo * 8.2 - flow_dir * math.tau * t + (transverse / 90.0) * 1.3 + dist_out * 0.03
        core_w = np.exp(-((dist_out / 3.8) ** 1.25))
        r = 228.0 + 26.0 * np.cos(opal_ang) + 8.0 * np.cos(opal_ang * 1.6 + 1.0)
        g = 236.0 + 19.0 * np.cos(opal_ang - 2.12) + 7.0 * np.cos(opal_ang * 1.6 - 0.9)
        b = 246.0 + 18.0 * np.cos(opal_ang - 4.18) + 6.0 * np.cos(opal_ang * 1.6 + 2.3)
        cyan_k = ease((dist_out - 3.5) / 12.0) * 0.28
        r = r * (1.0 - cyan_k) + 198.0 * cyan_k
        g = g * (1.0 - cyan_k) + 245.0 * cyan_k
        b = b * (1.0 - cyan_k) + 255.0 * cyan_k
        r = r + (255.0 - r) * (core_w * 0.28)
        g = g + (255.0 - g) * (core_w * 0.28)
        b = b + (255.0 - b) * (core_w * 0.28)
    else:
        core_w = np.exp(-((dist_out / 4.5) ** 1.2))
        r = 246.0 + 9.0 * core_w
        g = 248.0 + 7.0 * core_w
        b = 252.0 + 3.0 * core_w

    rgba = np.zeros((*dist_out.shape, 4), dtype=np.uint8)
    rgba[:, :, 0] = np.clip(np.rint(r), 0, 255).astype(np.uint8)
    rgba[:, :, 1] = np.clip(np.rint(g), 0, 255).astype(np.uint8)
    rgba[:, :, 2] = np.clip(np.rint(b), 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(np.rint(alpha * 255.0), 0, 255).astype(np.uint8)

    full = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    full.paste(Image.fromarray(rgba, "RGBA"), (FXBOX[0] + EDGE_SUB[0], FXBOX[1] + EDGE_SUB[1]))
    return full


@lru_cache(maxsize=32)
def nerve_pulse_cel(n):
    """Direct straight-alpha Shadow Atrium pure matte-black tree-branch pulsation overlay (Awakened only, zero noise)."""
    dist_out, _, _, _, branch_travel, swell_allow, _, _, _ = _nerve_anatomy()
    t = (n % FRAMES) / float(FRAMES)
    beat = _atrium_pulse(t - 0.24 * branch_travel)

    # Pure matte-black capillary wall swell expanding smoothly outward along every crystal-embedded nerve fork
    swell_radius = 4.6 * beat
    swell_alpha = ease((swell_radius - dist_out) / 2.15) * (dist_out > 0.0) * swell_allow
    # Keep gentle living tone on existing black branch cores at diastolic rest so every frame has a clean stable bbox
    core_pulse = ease((1.8 - dist_out) / 1.4) * swell_allow * (0.08 + 0.35 * beat)
    alpha = np.clip(np.maximum(swell_alpha, core_pulse), 0.0, 0.96)

    rgba = np.zeros((*dist_out.shape, 4), dtype=np.uint8)
    rgba[:, :, 0] = 7
    rgba[:, :, 1] = 7
    rgba[:, :, 2] = 9
    rgba[:, :, 3] = np.clip(np.rint(alpha * 255.0), 0, 255).astype(np.uint8)

    full = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    full.paste(Image.fromarray(rgba, "RGBA"), METAL[:2])
    return full


SPINE_FLAME_FRAMES = FRAMES  # 30 unique frames @ 25fps (1.2s seamless loop)


@lru_cache(maxsize=64)
def spine_flame_cel(n, variant="base"):
    """Direct straight-alpha dorsal shadow flame cel (exact original 3-slot silhouette, calm unhurried breeze, zero smoke blobs)."""
    dist_trough, dist_seam, U_up, pix_left, dorsal_allow, trough_soft, loc_x, loc_y = _spine_flame_grid()
    t = (n % SPINE_FLAME_FRAMES) / float(SPINE_FLAME_FRAMES)
    hb = _scalar_atrium_pulse(t) if variant == "awakened" else 0.0
    flame_amp = 0.92
    beat_amp = 0.88
    flame_scale = (0.84 + 0.20 * flame_amp) * (1.0 + 0.09 * beat_amp * hb)
    strength = min(1.0, 0.96 * (0.85 + 0.15 * flame_amp))

    u_coord = U_up
    l_coord = pix_left / 140.0

    # Calm, graceful breeze sway (unified unhurried upward glide across all harmonics — never frantic or wriggling)
    wind_breeze = 5.8 * math.sin(math.tau * t + 0.35) + 1.8 * math.sin(math.tau * 2.0 * t + 1.9)

    p1 = math.tau * (4.0 * u_coord - 1.3 * l_coord - 1.0 * t) + 0.5
    p2 = math.tau * (7.2 * u_coord - 2.2 * l_coord - 1.0 * t) + 2.2
    p3 = math.tau * (11.0 * u_coord + 2.8 * l_coord - 2.0 * t) + 4.1
    p4 = math.tau * (6.2 * u_coord + 2.0 * l_coord - 2.0 * t) + 1.3

    d_norm = np.clip(dist_trough / 34.0, 0.0, 1.8)
    lift_w = ease((dist_trough - 0.8) / 10.0) * ease((54.0 - dist_trough) / 22.0)
    shear_curve = np.maximum(0.0, d_norm) ** 1.32
    up_shift = (19.0 * shear_curve + (4.2 * np.sin(p1) + 2.4 * np.cos(p2)) * lift_w) * flame_scale
    left_shift = (wind_breeze * shear_curve + (4.5 * np.sin(p2) + 2.4 * np.cos(p3)) * lift_w) * flame_scale

    src_x = loc_x - (up_shift * float(SCREEN_UP_MASTER[0]) + left_shift * float(SCREEN_LEFT_MASTER[0]))
    src_y = loc_y - (up_shift * float(SCREEN_UP_MASTER[1]) + left_shift * float(SCREEN_LEFT_MASTER[1]))
    dist_adv = sample(dist_trough[..., None], np.stack((src_x, src_y), axis=-1))[..., 0]
    adv_mix = ease((dist_trough - 0.8) / 12.0) * 0.84
    d_fire = dist_trough * (1.0 - adv_mix) + dist_adv * adv_mix

    # Exact original pointed short flame silhouette outside the 3 covered dorsal spine troughs
    u_shear = u_coord - (0.095 + 0.020 * math.sin(math.tau * t + 0.35)) * shear_curve
    w1 = 0.5 + 0.5 * np.sin(math.tau * (4.8 * u_shear - 0.7 * l_coord - 1.0 * t) + 0.4)
    w2 = 0.5 + 0.5 * np.sin(math.tau * (8.2 * u_shear - 1.2 * l_coord - 1.0 * t) + 2.5)
    w3 = 0.5 + 0.5 * np.cos(math.tau * (12.0 * u_shear + 1.4 * l_coord - 2.0 * t) + 1.1)
    end_taper = ease((u_coord + 0.04) / 0.10) * ease((1.04 - u_coord) / 0.11)
    reach_px = (
        6.2
        + 17.0 * (w1 ** 2.20)
        + 11.0 * (w2 ** 2.45)
        + 4.8 * (w3 ** 2.25)
    ) * flame_scale * (0.34 + 0.66 * end_taper)

    wisp_n = (0.5 + 0.5 * np.sin(math.tau * (6.0 * u_shear - 2.4 * l_coord - 1.0 * t) + 0.9)) * (0.5 + 0.5 * np.cos(p4))
    wisp_band = np.exp(-((d_fire - (reach_px + 4.5)) / 3.8) ** 2)
    crest_wisps = ease((wisp_n - 0.49) / 0.28) * wisp_band * end_taper * 0.48

    raw_d = ((reach_px - d_fire) / 9.8) + crest_wisps
    density = np.maximum(trough_soft * 1.15, np.clip(raw_d, 0.0, 1.4)) * dorsal_allow

    outer_halo = ease((density - 0.02) / 0.20) * 0.65
    flame_body = ease((density - 0.14) / 0.22)
    alpha = np.clip(np.maximum(np.maximum(outer_halo, flame_body) * strength, trough_soft * dorsal_allow * 0.98), 0.0, 0.98)

    eddy = (0.5 + 0.5 * np.sin(math.tau * (6.5 * u_shear - 2.2 * l_coord - 1.0 * t) + 1.4)) * (0.5 + 0.5 * np.cos(p3 - 0.8))
    internal_fold = (
        ease((eddy - 0.48) / 0.34)
        * ease((density - 0.22) / 0.24)
        * (0.55 * trough_soft + ease((0.92 - density) / 0.36) * ease((dist_trough - 1.5) / 6.0))
    )
    rim_w = np.clip(outer_halo * (1.0 - flame_body * 0.88), 0.0, 1.0)
    r = 4.0 + rim_w * 90.0 + internal_fold * 34.0
    g = 4.0 + rim_w * 94.0 + internal_fold * 36.0
    b = 5.0 + rim_w * 101.0 + internal_fold * 41.0

    # Awakened ONLY: calibrated understated Nightmare-Fuel dark crimson heart tucked inside the dorsal flame
    if variant == "awakened":
        heart_band = ease((dist_seam - 1.0) / 3.0) * ease((15.0 - dist_seam) / 6.5) * ease((density - 0.60) / 0.25) * end_taper
        ember_wave = (
            0.55 * (0.5 + 0.5 * np.sin(math.tau * (4.8 * u_shear - 1.1 * l_coord - 1.0 * t) + 0.6))
            + 0.45 * (0.5 + 0.5 * np.cos(math.tau * (8.4 * u_shear + 1.4 * l_coord - 1.0 * t) + 2.3))
        )
        crimson_m = ease((ember_wave * heart_band - 0.670) / 0.16) * 0.80
        crimson_hot = ease((ember_wave * heart_band - 0.760) / 0.13)
        r = r * (1.0 - crimson_m) + (108.0 + 30.0 * crimson_hot) * crimson_m
        g = g * (1.0 - crimson_m) + (14.0 + 8.0 * crimson_hot) * crimson_m
        b = b * (1.0 - crimson_m) + (18.0 + 8.0 * crimson_hot) * crimson_m

    rgba = np.zeros((*dist_trough.shape, 4), dtype=np.uint8)
    rgba[:, :, 0] = np.clip(np.rint(r), 0, 255).astype(np.uint8)
    rgba[:, :, 1] = np.clip(np.rint(g), 0, 255).astype(np.uint8)
    rgba[:, :, 2] = np.clip(np.rint(b), 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(np.rint(alpha * 255.0), 0, 255).astype(np.uint8)

    full = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    full.paste(Image.fromarray(rgba, "RGBA"), (FXBOX[0] + FLAME_SUB[0], FXBOX[1] + FLAME_SUB[1]))
    return full



