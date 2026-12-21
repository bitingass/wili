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

# Awakened obsidian-with-faint-Dreadstone-red <-> Pure Brilliance deep cerulean-teal eclipse eye palettes:
# (dark_socket_sclera, obsidian_dark_iris, faint_dreadstone_ember, brilliance_lit_iris, lit_brilliance)
AWAKENED_EYE_PALETTES = (
    ((12, 12, 14), (20, 14, 15), (78, 22, 24), (112, 214, 228), 0.00), # new: pitch-black obsidian + whisper of Dreadstone red
    ((15, 16, 19), (22, 15, 16), (82, 23, 25), (124, 220, 234), 0.84), # waxing_quarter
    ((18, 22, 26), (22, 15, 16), (82, 23, 25), (142, 230, 240), 0.92), # waxing_half
    ((22, 30, 36), (20, 15, 16), (76, 22, 24), (162, 238, 246), 0.97), # waxing_threequarter
    ((26, 38, 46), (18, 14, 16), (68, 20, 22), (180, 246, 250), 1.00), # full: luminous Pure Brilliance blue-teal orb + dark slit pupil
    ((21, 28, 34), (20, 15, 16), (76, 22, 24), (154, 234, 242), 0.95), # waning_threequarter
    ((17, 21, 25), (22, 15, 16), (82, 23, 25), (136, 224, 236), 0.88), # waning_half
    ((14, 15, 18), (20, 14, 15), (78, 22, 24), (116, 210, 224), 0.76), # waning_quarter
)

def _paint_phase_eye(metal_rgb, j, m_metal_lum, pose="center", variant="base"):
    """Render the living 8-phase eye, gaze direction & shadow eyelids onto the METAL patch."""
    du, dv, close_frac = EYE_POSE_PARAMS[pose]
    eye_open, iris_disc, iris_rim_dark, lit_moon, dark_moon, eclipse_rim, catch_spot, nz, su, sv = _phase_eye_fields(j, du, dv)
    u_norm0 = np.clip(su / 52.0, -1.0, 1.0)
    sock_h0 = 21.0 * np.sqrt(np.maximum(0.0, 1.0 - u_norm0 * u_norm0))
    rim_shadow = ease((np.abs(sv) - sock_h0 * 0.55) / np.maximum(sock_h0 * 0.45, 2.0))[..., None]

    if variant == "awakened":
        # Awakened: obsidian-black with whisper of Dreadstone red <-> luminous Pure Brilliance cerulean-teal + dark vertical slit pupil
        sclera_c, obs_dark_c, ember_c, brill_c, lit_bril = AWAKENED_EYE_PALETTES[j]
        sclera_c = np.array(sclera_c, dtype=np.float32)
        obs_dark_c = np.array(obs_dark_c, dtype=np.float32)
        ember_c = np.array(ember_c, dtype=np.float32)
        brill_c = np.array(brill_c, dtype=np.float32)

        eye_rgb = sclera_c * (1.0 - 0.34 * rim_shadow)
        r_iris = 20.5
        eu = (su - du) / r_iris
        ev = (sv - dv) / r_iris
        r = np.sqrt(np.maximum(eu * eu + ev * ev, 1e-8))
        # Narrow sinister vertical-almond pitch-black shadow slit pupil
        slit_r = np.sqrt((eu * 1.72) ** 2 + (ev * 0.90) ** 2)
        pupil_black = ease((0.44 - slit_r) / 0.14) * iris_disc
        # Subtle inner ember ring strictly peeking inside pitch-black obsidian (never bright red!)
        inner_ring = np.exp(-((r - 0.56) / 0.22) ** 2) * iris_disc
        outer_dark = ease((r - 0.66) / 0.34) * iris_disc

        dark_iris = obs_dark_c * (0.72 + 0.28 * nz[..., None])
        dark_iris = dark_iris + (ember_c - dark_iris) * np.clip(inner_ring * 0.54, 0.0, 1.0)[..., None]
        dark_iris = dark_iris * (1.0 - 0.68 * outer_dark[..., None]) + np.array((6.0, 5.0, 6.0), dtype=np.float32) * (0.68 * outer_dark[..., None])

        # Lit-moon half: deep luminous Pure Brilliance blue-teal with darker deep-cerulean outer ring
        moon_iris = (brill_c * lit_bril) * (0.84 + 0.18 * nz[..., None])
        moon_iris = moon_iris * (1.0 - 0.34 * outer_dark[..., None]) + np.array((24.0, 96.0, 122.0), dtype=np.float32) * (0.34 * outer_dark[..., None])

        if j == 0:
            iris_rgb = dark_iris
        elif j == 4:
            iris_rgb = moon_iris
        else:
            lit_frac = np.clip(lit_moon / np.maximum(iris_disc, 1e-5), 0.0, 1.0)
            term_dark = 4.0 * lit_frac * (1.0 - lit_frac)
            iris_rgb = dark_iris * (1.0 - lit_frac[..., None]) + moon_iris * lit_frac[..., None]
            iris_rgb = iris_rgb * (1.0 - 0.44 * term_dark[..., None]) + np.array((10.0, 12.0, 14.0), dtype=np.float32) * (0.44 * term_dark[..., None])

        pupil_strength = 0.90 if j == 4 else 1.0
        iris_rgb = iris_rgb * (1.0 - pupil_black[..., None] * pupil_strength) + np.array((4.0, 4.0, 5.0), dtype=np.float32) * (pupil_black[..., None] * pupil_strength)
        glint_c = np.array((118.0, 56.0, 58.0), dtype=np.float32) if j == 0 else np.array((214.0, 250.0, 254.0), dtype=np.float32)
        iris_rgb += (glint_c - iris_rgb) * np.clip(catch_spot * 0.46, 0.0, 0.56)[..., None]

        eye_rgb = eye_rgb + (iris_rgb - eye_rgb) * iris_disc[..., None]
        eye_rgb = eye_rgb * (1.0 - iris_rim_dark[..., None] * 0.86) + np.array((5.0, 5.0, 6.0), dtype=np.float32) * (iris_rim_dark[..., None] * 0.86)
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
        if variant == "awakened":
            lid_rgb = np.array((22.0, 20.0, 22.0), dtype=np.float32) + lid_ridge * np.array((16.0, 12.0, 14.0), dtype=np.float32)
        else:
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

@lru_cache(maxsize=1)
def _spine_dreadstone_fissures():
    """Extract ultra-selective hairline interior crevices on the solid obsidian spine (never alters silhouette or blade shape)."""
    _, m_lum, mask_m, facet, _, eye_m, _, lungo, transverse, xx, yy = geometry()
    guard_m = ease(((xx - 235.0) * 0.70 - (yy - 657.0) * 0.72 + 38.0) / 41.0)
    spine_mask = (1.0 - facet) * guard_m * mask_m
    lum_u8 = Image.fromarray(np.uint8(np.clip(m_lum, 0, 255)))
    local_hi = np.asarray(lum_u8.filter(ImageFilter.MaxFilter(7)), dtype=np.float32)
    # Only crisp narrow interior cracks (skip pitch-black outer ink < 17 and bright ridges > 44)
    crack = (
        ease((local_hi - m_lum - 17.0) / 14.0)
        * ease((m_lum - 17.0) / 9.0)
        * ease((44.0 - m_lum) / 14.0)
    )
    # Keep strictly inside the solid dorsal spine body (well inside outer border, clear of eye & crystal-side tree branches)
    m_inner = np.asarray(
        Image.fromarray(np.uint8((mask_m > 0.5) * 255)).filter(ImageFilter.MinFilter(13)),
        dtype=np.float32,
    ) / 255.0
    eye_pad = np.asarray(
        Image.fromarray(np.uint8(np.clip(eye_m * 255.0, 0, 255))).filter(ImageFilter.MaxFilter(25)).filter(ImageFilter.GaussianBlur(3.0)),
        dtype=np.float32,
    ) / 255.0
    dorsal_only = ease((-12.0 - transverse) / 14.0)
    # Sparse localized fissure pockets along the obsidian spine (like tiny glowing hairline cracks in black metal, ~5-7% area)
    pockets = np.clip(
        np.exp(-((lungo - 0.24) / 0.085) ** 2) * 0.95
        + np.exp(-((lungo - 0.49) / 0.095) ** 2) * 1.00
        + np.exp(-((lungo - 0.74) / 0.085) ** 2) * 0.90,
        0.0,
        1.0,
    )
    fissure = crack * spine_mask * m_inner * (1.0 - eye_pad) * dorsal_only * pockets
    fissure = np.clip((fissure - 0.14) / 0.55, 0.0, 1.0) ** 1.15
    return np.float32(fissure)

def _brilliance_color_ramp(t_val):
    """Map normalized luminance [0..1] directly to official DST Pure Brilliance (deep sapphire-blue shadows -> rich deep blue-teal body -> pearlescent ice gleam)."""
    knots = np.array((0.00, 0.26, 0.52, 0.78, 0.93, 1.00), dtype=np.float32)
    r_k = np.array(( 6.0,  14.0,  26.0,  78.0, 156.0, 212.0), dtype=np.float32)
    g_k = np.array((38.0,  86.0, 134.0, 182.0, 218.0, 236.0), dtype=np.float32)
    b_k = np.array((92.0, 124.0, 148.0, 188.0, 224.0, 242.0), dtype=np.float32)
    flat = np.clip(t_val, 0.0, 1.0).ravel()
    out = np.empty((flat.size, 3), dtype=np.float32)
    out[:, 0] = np.interp(flat, knots, r_k)
    out[:, 1] = np.interp(flat, knots, g_k)
    out[:, 2] = np.interp(flat, knots, b_k)
    return out.reshape(t_val.shape + (3,))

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

    # Strictly isolate crystal_facet to the cutting-edge crystal blade & guard tooth so ZERO blue/white leaks onto the black dorsal spine!
    blade_side = np.maximum(
        ease((transverse + 22.0) / 14.0),
        ease((0.20 - lungo) / 0.05) * ease((transverse + 2.0) / 10.0),
    )
    crystal_facet = facet * blade_side * (1.0 - eye_m)
    edge_rim = ease((transverse - 18.0) / 56.0) * ease((m_metal_lum - 96.0) / 80.0) * crystal_facet

    if variant == "awakened":
        # Awakened blade crystal: deeper, richer official DST Pure Brilliance (deep sapphire-blue with a touch of teal-green)
        val = (p_lum - 22.0) / 216.0
        val = np.clip(val * (0.58 + 0.30 * phase_lum) + 0.06 * phase_lum, 0.0, 0.94)
        c_rgb = _brilliance_color_ramp(val)
        # Subtle pearlescent ice-teal facet gleam strictly along razor edge (keeps main blade body deep Pure Brilliance blue-teal)
        rim_tint = np.array((176.0, 224.0, 234.0), dtype=np.float32)
        c_rgb = c_rgb + (rim_tint - c_rgb) * np.clip(edge_rim * (0.36 + 0.22 * phase_lum), 0.0, 0.60)[..., None]
        # Deep sapphire-blue facet shadows along internal crystal cracks (authentic Pure Brilliance dark-cobalt facet borders!)
        crack_dark = ease((78.0 - m_metal_lum) / 38.0)
        c_rgb = c_rgb * (1.0 - 0.58 * crack_dark[..., None]) + np.array((8.0, 32.0, 76.0), dtype=np.float32) * (0.58 * crack_dark[..., None])
    else:
        # Base (non-awakened) blade crystal: 100% PURE MONOCHROME WHITE & SILVER-GRAY (zero blue, zero cyan, zero purple!)
        pivot = 96.0 + 36.0 * phase_lum
        c_val = np.clip(pivot + (p_lum - pivot) * 1.24 + 22.0 * (1.32 - 0.32 * phase_lum), 0.0, 255.0)
        c_rgb = np.repeat(c_val[..., None], 3, axis=2)
        rim_tint = np.array((252.0, 252.0, 254.0), dtype=np.float32)
        c_rgb = c_rgb + (rim_tint - c_rgb) * np.clip(edge_rim * 0.46 * (0.68 + 0.32 * phase_lum), 0.0, 0.84)[..., None]

    # Living shadow spine:
    # - base: 100% pure matte black / neutral dark charcoal-obsidian
    # - awakened: pure cold Dreadstone obsidian-black + hairline Dreadstone crimson crevices peeking inside deep cracks
    guard_m = ease(((xx - 235.0) * 0.70 - (yy - 657.0) * 0.72 + 38.0) / 41.0)
    spine_mask = (1.0 - crystal_facet) * guard_m * mask_m
    s_gray = np.mean(p_rgb, axis=2, keepdims=True)
    if variant == "awakened":
        s_rgb = s_gray * 0.70 + np.array((2.0, 2.0, 3.0), dtype=np.float32)
        s_rgb = s_rgb + ease((m_metal_lum - 46.0) / 36.0)[..., None] * np.array((11.0, 11.0, 12.0), dtype=np.float32)
        fissures = _spine_dreadstone_fissures()
        # Sampled directly from official DST Dreadstone crimson veins [100..120, 32..40, 32..40]
        dread_red = np.array((118.0, 32.0, 32.0), dtype=np.float32)
        s_rgb = s_rgb + (dread_red - s_rgb) * np.clip(fissures * 0.74, 0.0, 0.80)[..., None]
    else:
        s_rgb = s_gray * 0.76 + np.array((2.0, 2.0, 3.0), dtype=np.float32)
        s_rgb = s_rgb + ease((m_metal_lum - 46.0) / 36.0)[..., None] * np.array((11.0, 11.0, 12.0), dtype=np.float32)

    metal_out = p_rgb + (s_rgb - p_rgb) * spine_mask[..., None]
    metal_out = metal_out + (c_rgb - metal_out) * (crystal_facet * mask_m)[..., None]
    metal_out = _paint_phase_eye(metal_out, j, m_metal_lum, variant=variant)
    rgb[y0:y1, x0:x1] = np.clip(metal_out, 0.0, 255.0)

    # Wrapped handle & pommel ring: crisp neutral dark sculpted contrast (preserve blade/handle form 100%)
    full_guard = np.zeros(alpha.shape, dtype=np.float32)
    full_guard[y0:y1, x0:x1] = guard_m
    handle_mask = (1.0 - full_guard) * alpha
    h_gray = np.mean(rgb, axis=2, keepdims=True)
    if variant == "awakened":
        h_base = rgb * 0.55 + h_gray * 0.45
        h_rgb = 68.0 + (h_base - 68.0) * 1.24 + np.array((2.0, 4.0, 7.0), dtype=np.float32)
    else:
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

def _draw_shadow_wind_run(core_img, glow_img, pts, widths, strength, variant="base"):
    if strength < 0.03 or len(pts) < 3 or np.max(widths) < 0.4:
        return
    if variant == "awakened":
        # Awakened black sword-aura: 92% pitch-black ink with a whisper-subtle Dreadstone red glint inside (黑里面透一点点红)
        g_poly = _ribbon_polygon(pts, widths * 1.85 + 4.2)
        if g_poly:
            ImageDraw.Draw(glow_img).polygon(g_poly, fill=(44, 15, 17, int(round(min(255.0, 146.0 * strength)))))
        # Dominant pure pitch-black shadow body
        b_poly = _ribbon_polygon(pts, widths)
        if b_poly:
            ImageDraw.Draw(core_img).polygon(b_poly, fill=(5, 4, 5, int(round(min(255.0, 248.0 * strength)))))
        # Hairline smoldering Dreadstone dark-red filament buried inside the black wind (never bright red!)
        s1_pts = _offset_ribbon_pts(pts, widths, 0.24)
        s1_poly = _ribbon_polygon(s1_pts, widths * 0.16)
        if s1_poly:
            ImageDraw.Draw(core_img).polygon(s1_poly, fill=(108, 24, 26, int(round(min(255.0, 114.0 * strength)))))
    else:
        # Base (non-awakened): 100% PURE BLACK & NEUTRAL CHARCOAL INK — ZERO PURPLE, ZERO RED!
        g_poly = _ribbon_polygon(pts, widths * 1.80 + 4.2)
        if g_poly:
            ImageDraw.Draw(glow_img).polygon(g_poly, fill=(38, 38, 40, int(round(min(255.0, 154.0 * strength)))))
        b_poly = _ribbon_polygon(pts, widths)
        if b_poly:
            ImageDraw.Draw(core_img).polygon(b_poly, fill=(5, 5, 6, int(round(min(255.0, 248.0 * strength)))))
        # Subtle neutral dark-ash silk rim so pure black wind stays crisp against dark dusk/night grass
        s_pts = _offset_ribbon_pts(pts, widths, 0.32)
        s_poly = _ribbon_polygon(s_pts, widths * 0.22)
        if s_poly:
            ImageDraw.Draw(core_img).polygon(s_poly, fill=(92, 92, 96, int(round(min(255.0, 112.0 * strength)))))

def _draw_lunar_wind_run(core_img, glow_img, pts, widths, strength, variant="base"):
    if strength < 0.03 or len(pts) < 3 or np.max(widths) < 0.35:
        return
    if variant == "awakened":
        # Awakened Pure Brilliance sword-aura: official deep sapphire-blue -> deep blue-teal -> pearlescent ice core
        g_poly = _ribbon_polygon(pts, widths * 2.45 + 5.8)
        if g_poly:
            ImageDraw.Draw(glow_img).polygon(g_poly, fill=(14, 92, 134, int(round(min(255.0, 214.0 * strength)))))
        b_poly = _ribbon_polygon(pts, widths * 1.12)
        if b_poly:
            ImageDraw.Draw(core_img).polygon(b_poly, fill=(34, 146, 168, int(round(min(255.0, 228.0 * strength)))))
        c_poly = _ribbon_polygon(pts, widths * 0.42)
        if c_poly:
            ImageDraw.Draw(core_img).polygon(c_poly, fill=(176, 224, 236, int(round(min(255.0, 248.0 * strength)))))
    else:
        # Base (non-awakened): 100% PURE LUMINOUS WHITE — ZERO CYAN, ZERO BLUE!
        g_poly = _ribbon_polygon(pts, widths * 2.35 + 5.4)
        if g_poly:
            ImageDraw.Draw(glow_img).polygon(g_poly, fill=(214, 216, 220, int(round(min(255.0, 178.0 * strength)))))
        b_poly = _ribbon_polygon(pts, widths * 1.08)
        if b_poly:
            ImageDraw.Draw(core_img).polygon(b_poly, fill=(240, 241, 244, int(round(min(255.0, 214.0 * strength)))))
        c_poly = _ribbon_polygon(pts, widths * 0.42)
        if c_poly:
            ImageDraw.Draw(core_img).polygon(c_poly, fill=(255, 255, 255, int(round(min(255.0, 250.0 * strength)))))

def _draw_brilliance_crystal(core_img, glow_img, center_fx, angle, length, width, strength, shimmer=1.0, variant="base"):
    """Render a compact, jewel-like 4-facet crystalline diamond shard (pure white on Base, official Pure Brilliance on Awakened)."""
    if strength < 0.04 or length < 2.2:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    c, s = math.cos(angle), math.sin(angle)
    ax = np.array((c, s))
    nx = np.array((-s, c))

    gr = max(4.0, length * (1.45 if variant == "awakened" else 1.32))
    ga = int(round(min(255.0, (206.0 if variant == "awakened" else 168.0) * strength * (0.75 + 0.25 * shimmer))))
    ImageDraw.Draw(glow_img).ellipse(
        (cx - gr, cy - gr, cx + gr, cy + gr),
        fill=(22, 122, 154, ga) if variant == "awakened" else (222, 224, 228, ga),
    )

    tip = (cx + ax[0] * length, cy + ax[1] * length)
    tail = (cx - ax[0] * length * 0.92, cy - ax[1] * length * 0.92)
    left = (cx + nx[0] * width, cy + nx[1] * width)
    right = (cx - nx[0] * width, cy - nx[1] * width)
    apex = (cx + ax[0] * length * 0.14 + nx[0] * width * 0.14, cy + ax[1] * length * 0.14 + nx[1] * width * 0.14)

    dr = ImageDraw.Draw(core_img)
    a_hi = int(round(min(255.0, 252.0 * strength)))
    a_mid = int(round(min(255.0, 238.0 * strength)))
    a_low = int(round(min(255.0, 224.0 * strength)))
    if variant == "awakened":
        dr.polygon([tip, left, tail, right], outline=(8, 42, 92, int(round(176 * strength))))
        dr.polygon([tip, left, apex], fill=(192, 226, 238, a_hi))
        dr.polygon([tip, apex, right], fill=(56, 158, 178, a_mid))
        dr.polygon([left, tail, apex], fill=(28, 118, 144, a_mid))
        dr.polygon([apex, tail, right], fill=(14, 72, 116, a_low))
    else:
        dr.polygon([tip, left, tail, right], outline=(78, 80, 84, int(round(142 * strength))))
        dr.polygon([tip, left, apex], fill=(255, 255, 255, a_hi))
        dr.polygon([tip, apex, right], fill=(236, 237, 240, a_mid))
        dr.polygon([left, tail, apex], fill=(214, 216, 220, a_mid))
        dr.polygon([apex, tail, right], fill=(182, 184, 190, a_low))
    if shimmer > 0.28:
        sr = max(1.4, width * (0.44 if variant == "awakened" else 0.38) * shimmer)
        spark_col = (224, 242, 248) if variant == "awakened" else (255, 255, 255)
        dr.ellipse((apex[0] - sr, apex[1] - sr, apex[0] + sr, apex[1] + sr),
                   fill=(*spark_col, int(round(min(255.0, 255.0 * strength * shimmer)))))

def _draw_brilliance_star(core_img, glow_img, center_fx, radius, strength, tilt=0.0, variant="base"):
    """Render a delicate miniature 4-point star sparkle (pure white on Base, Pure Brilliance blue-teal on Awakened)."""
    if strength < 0.05 or radius < 1.8:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    gr = radius * 1.25
    glow_rgb = (24, 134, 166) if variant == "awakened" else (228, 230, 234)
    body_rgb = (164, 218, 232) if variant == "awakened" else (246, 247, 250)
    core_rgb = (224, 244, 250) if variant == "awakened" else (255, 255, 255)
    ImageDraw.Draw(glow_img).ellipse(
        (cx - gr, cy - gr, cx + gr, cy + gr),
        fill=(*glow_rgb, int(round(min(255.0, 184.0 * strength)))),
    )
    pts = []
    waist = radius * 0.18
    for k in range(8):
        ang = tilt + k * (math.pi / 4.0)
        r = radius if (k % 2 == 0) else waist
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    dr = ImageDraw.Draw(core_img)
    dr.polygon(pts, fill=(*body_rgb, int(round(min(255.0, 248.0 * strength)))))
    cr = max(1.2, radius * 0.25)
    dr.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=(*core_rgb, int(round(min(255.0, 255.0 * strength)))))

def _draw_brilliance_mote(core_img, glow_img, center_fx, radius, strength, variant="base"):
    """Render a fine glowing stardust pinpoint (pure white on Base, deep Pure Brilliance blue-teal on Awakened)."""
    if strength < 0.05 or radius < 0.9:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    gr = radius * 2.25
    glow_rgb = (24, 128, 162) if variant == "awakened" else (224, 226, 230)
    core_rgb = (182, 228, 240) if variant == "awakened" else (255, 255, 255)
    ImageDraw.Draw(glow_img).ellipse(
        (cx - gr, cy - gr, cx + gr, cy + gr),
        fill=(*glow_rgb, int(round(min(255.0, 174.0 * strength)))),
    )
    ImageDraw.Draw(core_img).ellipse(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        fill=(*core_rgb, int(round(min(255.0, 250.0 * strength)))),
    )

def _draw_shadow_wisp_curl(core_img, glow_img, center_fx, tangent, length, width, strength, variant="base"):
    """Render a sleek wind-swept dark shadow tendril flowing parallel to the blade contour."""
    if strength < 0.04 or length < 3.0:
        return
    tan = tangent / max(float(np.linalg.norm(tangent)), 1e-6)
    nm = np.array((-tan[1], tan[0]))
    ts = np.linspace(0.0, 1.0, 11)
    pts = np.empty((11, 2), dtype=np.float64)
    ws = np.empty(11, dtype=np.float64)
    for i, s in enumerate(ts):
        curl = math.sin(math.pi * s * 1.35) * width * 0.72
        pts[i] = center_fx + tan * ((s - 0.5) * length) + nm * curl
        ws[i] = width * (math.sin(math.pi * s) ** 0.72) * (0.45 + 0.55 * (1.0 - s))
    _draw_shadow_wind_run(core_img, glow_img, pts, ws, strength, variant=variant)

# Per-phase laminar contour-flow profiles across all 8 moon phases:
# (flow_dir, shadow_amp, lunar_amp, shadow_streams, lunar_streams, crystal_count, star_count, dust_count, nerve_beat_amp, is_full)
PHASE_VFX = (
    # new: 100% pure flowing shadow wind along spine & edge contours, zero white/lunar particles
    (+1, 1.00, 0.00, 5, 0, 0,  0,  0, 1.00, False),
    # waxing_quarter: shadow wind along spine + emerging luminous aura & crystals streaming guard -> tip
    (+1, 0.88, 0.52, 3, 2, 4,  5, 11, 0.90, False),
    # waxing_half: balanced yin-yang laminar flow along spine (dark) & cutting edge (light) guard -> tip
    (+1, 0.78, 0.84, 3, 2, 5,  8, 15, 0.84, False),
    # waxing_threequarter: strong luminous cutting-edge flow + sleek spine shadow wind guard -> tip
    (+1, 0.64, 0.94, 2, 3, 6, 10, 18, 0.76, False),
    # full: lively continuous laminar flow guard -> tip (NEVER static!), luminous aura along blade + sleek spine shadow
    (+1, 0.56, 1.00, 2, 3, 8, 11, 22, 0.70, True),
    # waning_threequarter: smooth receding laminar flow tip -> guard
    (-1, 0.74, 0.82, 3, 2, 5,  8, 15, 0.82, False),
    # waning_half: shadow-leaning laminar return tip -> guard
    (-1, 0.86, 0.62, 3, 2, 4,  6, 12, 0.88, False),
    # waning_quarter: rich returning shadow wind with fading luminous particles tip -> guard
    (-1, 0.94, 0.36, 4, 1, 2,  4,  8, 0.94, False),
)

def _contour_point(u, side, offset):
    """Sample a clean non-spiral point hugging SPINE (side=-1) or EDGE (side=+1) at outward offset."""
    u_clamped = min(max(u, 0.0), 1.0)
    p_sp, p_ed, _, tan, n_edge = blade_frame(u_clamped)
    if u > 1.0:
        over = (u - 1.0) * 620.0
        p_sp = p_sp + tan * over
        p_ed = p_ed + tan * over
    if side < 0:
        # Outward from SPINE (-n_edge)
        pos = p_sp - n_edge * offset
        out_n = -n_edge
    else:
        # Outward from EDGE (+n_edge)
        pos = p_ed + n_edge * offset
        out_n = n_edge
    return pos, tan, out_n

def _build_tai_chi_layers(phase_id, n, variant="base"):
    """Render sleek non-spiral contour-following sword-aura ribbons & crystalline particles in FXBOX coords."""
    j = PHASES.index(phase_id)
    t = n / FRAMES
    (flow_dir, shadow_amp, lunar_amp, n_sh, n_lu, n_crys, n_star, n_dust, beat_amp, is_full) = PHASE_VFX[j]
    is_awk = (variant == "awakened")
    if is_awk and lunar_amp > 0.01:
        n_crys += 2
        n_star += 2
        n_dust += 4

    size = (FXBOX[2] - FXBOX[0], FXBOX[3] - FXBOX[1])
    back_core = Image.new("RGBA", size, (0, 0, 0, 0))
    back_glow = Image.new("RGBA", size, (0, 0, 0, 0))
    front_core = Image.new("RGBA", size, (0, 0, 0, 0))
    front_glow = Image.new("RGBA", size, (0, 0, 0, 0))

    hb = _scalar_atrium_pulse(t)
    wind_pulse = 1.0 + 0.12 * beat_amp * hb

    def emit_contour_ribbon(side, is_lunar, u_center, span, base_off, tip_ratio, max_w, alpha_mul, sway_amp, sway_freq, phase_off, is_front=False):
        """Emit a smooth laminar wind ribbon strictly parallel to SPINE (side=-1) or EDGE (side=+1) — ZERO spiral loops!"""
        samples = 28
        s_grid = np.linspace(0.0, 1.0, samples)
        pts = np.empty((samples, 2), dtype=np.float64)
        ws = np.empty((samples,), dtype=np.float64)

        for idx, s in enumerate(s_grid):
            u_raw = u_center + (s - 0.5) * span
            if u_raw < 0.04 or u_raw > 1.03:
                ws[idx] = 0.0
                u_eval = min(max(u_raw, 0.04), 1.03)
            else:
                u_eval = u_raw
            # Taper outward distance cleanly as u approaches tip (mirrors original main convergence & stays crisp in KTEX)
            u_prog = min(max((u_eval - 0.04) / 0.96, 0.0), 1.0)
            off = base_off * (tip_ratio + (1.0 - tip_ratio) * ((1.0 - u_prog) ** 0.72))
            sway = sway_amp * math.sin(math.tau * (sway_freq * u_eval - flow_dir * t) + phase_off) * (math.sin(math.pi * s) ** 0.65)
            pos, _, out_n = _contour_point(u_eval, side, max(2.0, off + sway))
            pts[idx] = pos - FXOR

            u_win = math.sin(math.pi * u_prog) ** 0.45
            seg_taper = (math.sin(math.pi * s) ** 0.85) * (0.80 + 0.20 * math.sin(math.pi * s * 2.0 + 0.3))
            ws[idx] = max_w * seg_taper * u_win

        for _ in range(4):
            pts[1:-1] = 0.25 * pts[:-2] + 0.50 * pts[1:-1] + 0.25 * pts[2:]

        if np.max(ws) < 0.35:
            return
        c_dst = front_core if is_front else back_core
        g_dst = front_glow if is_front else back_glow
        if is_lunar:
            _draw_lunar_wind_run(c_dst, g_dst, pts, ws, alpha_mul, variant=variant)
        else:
            _draw_shadow_wind_run(c_dst, g_dst, pts, ws, alpha_mul, variant=variant)

    # 1. Flowing Shadow Wind Sword-Aura along SPINE (and EDGE on New Moon) — pure laminar, NO spiral!
    if j == 0:
        # New Moon: 100% pure flowing shadow wind streaming smoothly along BOTH spine & edge contours
        sh_configs = (
            (-1, 0.00, 0.66, 20.0, 0.24, 11.2, 5.5, 1.35, 0.2, False),
            (-1, 0.50, 0.66, 26.0, 0.20,  9.6, 6.2, 1.45, 2.1, False),
            (-1, 0.25, 0.54, 11.0, 0.30,  7.4, 4.0, 1.60, 4.0, True),
            (+1, 0.18, 0.62, 18.0, 0.22,  9.4, 5.0, 1.40, 1.1, False),
            (+1, 0.68, 0.60, 23.0, 0.20,  8.2, 5.5, 1.50, 3.6, False),
        )
        for sd, t_o, spn, boff, trat, mw, swa, swf, pho, frt in sh_configs:
            prog = (t + t_o) % 1.0
            uc = 0.07 + 0.91 * prog
            env = (math.sin(math.pi * prog) ** 0.44) * shadow_amp * wind_pulse
            emit_contour_ribbon(sd, False, uc, spn, boff, trat, mw, min(1.0, env), swa, swf, pho, is_front=frt)
        for k in range(7):
            prog = (t + (k / 7.0 + 0.08)) % 1.0
            u = 0.10 + 0.86 * prog
            sd = -1 if (k % 3 != 1) else +1
            spread = (26.0 if sd < 0 else 20.0) * (0.28 + 0.72 * ((1.0 - prog) ** 0.68)) + 4.0 * math.sin(math.tau * prog + k)
            pos, tan, _ = _contour_point(u, sd, spread)
            env = (math.sin(math.pi * prog) ** 0.58) * 0.88 * wind_pulse
            _draw_shadow_wisp_curl(back_core, back_glow, pos - FXOR, tan, 26.0 + 8.0 * (k % 2), 4.8 + 1.2 * (k % 2), env, variant=variant)
    else:
        for k in range(n_sh):
            t_o = (k / max(n_sh, 1) + 0.06) % 1.0
            prog = (t + t_o) % 1.0
            uc = (0.07 + 0.91 * prog) if flow_dir > 0 else (0.96 - 0.90 * prog)
            env = (math.sin(math.pi * prog) ** 0.44) * shadow_amp * wind_pulse
            boff = 15.0 + 9.0 * (k % 2)
            mw = (9.6 if k % 2 == 0 else 7.4) * (0.76 + 0.24 * shadow_amp)
            emit_contour_ribbon(-1, False, uc, 0.62 - 0.06 * (k % 2), boff, 0.24, mw, min(1.0, env), 4.8, 1.45, k * 1.9, is_front=(k == 2))

        if shadow_amp >= 0.76:
            n_curls = 5 if j == 7 else 4
            for k in range(n_curls):
                prog = (t + k / n_curls + 0.18) % 1.0
                u = (0.12 + 0.83 * prog) if flow_dir > 0 else (0.94 - 0.83 * prog)
                spread = 24.0 * (0.30 + 0.70 * ((1.0 - prog) ** 0.68)) + 3.5 * math.sin(math.tau * prog + k)
                pos, tan, _ = _contour_point(u, -1, spread)
                env = (math.sin(math.pi * prog) ** 0.58) * shadow_amp * 0.78 * wind_pulse
                _draw_shadow_wisp_curl(back_core, back_glow, pos - FXOR, tan * flow_dir, 23.0, 4.4, env, variant=variant)

    # 2. Luminous White (Base) / Deep Pure Brilliance (Awakened) Sword-Aura Ribbons hugging cutting EDGE (NO spiral!)
    if lunar_amp > 0.01:
        for k in range(n_lu):
            t_o = (k / max(n_lu, 1) + 0.34) % 1.0
            prog = (t + t_o) % 1.0
            uc = (0.07 + 0.91 * prog) if flow_dir > 0 else (0.96 - 0.90 * prog)
            env = (math.sin(math.pi * prog) ** 0.44) * lunar_amp * (1.0 if k == 0 else 0.82)
            # On Full Moon, the 3rd light stream gracefully skims the upper outer spine while 2 primary streams flow along EDGE
            if is_full and k == 2:
                emit_contour_ribbon(-1, True, uc, 0.56, 26.0, 0.22, 5.4, env * 0.76, 4.5, 1.55, 2.4, is_front=False)
            else:
                boff = 12.0 + 9.0 * (k % 2)
                mw = (7.2 if k % 2 == 0 else 5.2) * (0.76 + 0.24 * lunar_amp)
                emit_contour_ribbon(+1, True, uc, 0.64 - 0.06 * (k % 2), boff, 0.20, mw, env, 4.4, 1.55, k * 2.1, is_front=(k == 1))

        # 3. Compact 4-Facet Diamond Micro-Crystals flowing smoothly along blade contours (original main pattern, dynamic on Full Moon!)
        for k in range(n_crys):
            seed_o = (k * 0.381966 + 0.11) % 1.0
            prog = (t + seed_o) % 1.0
            u = (0.06 + 0.92 * prog) if flow_dir > 0 else (0.96 - 0.90 * prog)
            # Match original contour distribution: primarily along EDGE, plus upper SPINE flank on gibbous/full
            side = +1 if (not is_full and k % 4 != 3) or (is_full and k % 3 != 1) else -1
            base_sp = (30.0 if side > 0 else 34.0) + 10.0 * (k % 3)
            spread = base_sp * (0.20 + 0.80 * ((1.0 - prog) ** 0.72)) + math.sin(math.tau * (prog * 1.5 + k * 0.31)) * 4.5
            if side > 0:
                spread *= 0.58 + 0.42 * (1.0 - u)
            pos, tan, _ = _contour_point(u, side, max(6.0, spread))
            env = (math.sin(math.pi * prog) ** 0.48) * (0.68 + 0.32 * lunar_amp)
            shimmer = 0.55 + 0.45 * math.sin(math.tau * (t * 2.0 + k * 0.29))
            c_len = (9.2 + 5.6 * ((k * 3) % 4) / 3.0) * (0.80 + 0.20 * lunar_amp) * (0.76 + 0.24 * math.sin(math.pi * prog))
            c_wid = c_len * 0.48
            base_ang = math.atan2(tan[1] * flow_dir, tan[0] * flow_dir) + 0.16 * math.sin(math.tau * prog + k)
            c_dst = front_core if (k % 3 == 0) else back_core
            g_dst = front_glow if (k % 3 == 0) else back_glow
            _draw_brilliance_crystal(c_dst, g_dst, pos - FXOR, base_ang, c_len, c_wid, env, shimmer, variant=variant)

        # 4. Delicate Twinkling 4-Point Celestial Star-Glints drifting along blade contours
        for k in range(n_star):
            seed_o = (k * 0.618034 + 0.04) % 1.0
            prog = (t + seed_o) % 1.0
            u = (0.08 + 0.90 * prog) if flow_dir > 0 else (0.95 - 0.88 * prog)
            side = +1 if (k % 3 != 2 or not is_full) else -1
            spread = (20.0 + 14.0 * (k % 3)) * (0.26 + 0.74 * ((1.0 - prog) ** 0.70)) + math.cos(math.tau * prog + k) * 4.8
            if side > 0:
                spread *= 0.62 + 0.38 * (1.0 - u)
            pos, _, _ = _contour_point(u, side, max(5.0, spread))
            twinkle = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(math.tau * (t * 2.0 + k * 0.41))) ** 1.5
            env = (math.sin(math.pi * prog) ** 0.50) * lunar_amp * twinkle
            s_rad = (5.6 + 4.4 * (k % 3) / 2.0) * (0.74 + 0.26 * twinkle)
            c_dst = front_core if (k % 2 == 0) else back_core
            g_dst = front_glow if (k % 2 == 0) else back_glow
            _draw_brilliance_star(c_dst, g_dst, pos - FXOR, s_rad, env, tilt=0.20 * (k % 3), variant=variant)

        # 5. Fine Flowing Luminous Stardust Pinpoints along blade contours
        for k in range(n_dust):
            seed_o = (k * 0.271828 + 0.17) % 1.0
            prog = (t + seed_o) % 1.0
            u = (0.06 + 0.93 * prog) if flow_dir > 0 else (0.96 - 0.90 * prog)
            side = +1 if (k % 4 != 3 or lunar_amp < 0.75) else -1
            spread = (14.0 + 18.0 * ((k * 5) % 4) / 3.0) * (0.24 + 0.76 * ((1.0 - prog) ** 0.68)) + math.sin(math.tau * (prog * 1.5 + k * 0.23)) * 5.2
            if side > 0:
                spread *= 0.65 + 0.35 * (1.0 - u)
            pos, _, _ = _contour_point(u, side, max(4.0, spread))
            twinkle = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(math.tau * (t * 3.0 + k * 0.33)))
            env = (math.sin(math.pi * prog) ** 0.50) * lunar_amp * twinkle * 0.94
            d_rad = 1.8 + 1.6 * ((k * 5) % 4) / 3.0
            c_dst = front_core if (k % 2 == 0) else back_core
            g_dst = front_glow if (k % 2 == 0) else back_glow
            _draw_brilliance_mote(c_dst, g_dst, pos - FXOR, d_rad, env, variant=variant)

    back_layer = back_glow.filter(ImageFilter.GaussianBlur(4.8))
    back_layer.alpha_composite(back_core)
    front_layer = front_glow.filter(ImageFilter.GaussianBlur(4.2))
    front_layer.alpha_composite(front_core)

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
    """Apply pure physical Shadow Atrium elastic pulsation to tree-branch nerves (ZERO red flash!) + variant-matched crystal shimmer."""
    j = PHASES.index(phase_id)
    t = n / FRAMES
    _, _, lunar_amp, _, _, _, _, _, beat_amp, is_full = PHASE_VFX[j]
    col = patch_rgb.astype(np.float32)

    # 1. Flowing internal crystal shimmer (pure white on Base; deep Pure Brilliance blue-teal on Awakened; ZERO on New Moon)
    if lunar_amp > 0.01:
        u, lanes = pulse_geometry(phase_id)
        beam = np.zeros_like(u)
        for k, ink_lane in enumerate(lanes):
            p = (t + (0.0, 0.37, 0.71)[k]) % 1.0
            center = (1.0 - p) if j >= 5 else p
            band = np.exp(-((u - center) / (0.095 if is_full else 0.072)) ** 2)
            beam += band * ink_lane * (math.sin(math.pi * p) ** 0.35)
        if variant == "awakened":
            brilliance_tint = np.array((116.0, 224.0, 238.0), dtype=np.float32) if j <= 4 else np.array((92.0, 202.0, 222.0), dtype=np.float32)
            strength = 0.64 * lunar_amp
        else:
            brilliance_tint = np.array((252.0, 252.0, 254.0), dtype=np.float32) if j <= 4 else np.array((238.0, 240.0, 242.0), dtype=np.float32)
            strength = 0.56 * lunar_amp
        col += (brilliance_tint - col) * np.clip(beam * strength, 0.0, 0.84)[..., None]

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


