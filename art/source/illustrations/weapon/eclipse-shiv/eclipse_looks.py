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
# Zero purple anywhere; New Moon is pure jet-black iris on neutral cold slate sclera.
EYE_PALETTES = (
    ((96, 100, 104),  (8, 8, 10),    (8, 8, 10),      (8, 8, 10)),      # new: pure black eye, zero purple ring
    ((146, 162, 166), (16, 18, 20),  (226, 248, 244), (184, 238, 232)), # waxing_quarter
    ((178, 208, 204), (16, 18, 22),  (238, 254, 248), (198, 248, 240)), # waxing_half
    ((204, 232, 224), (18, 20, 24),  (246, 255, 246), (214, 252, 244)), # waxing_threequarter
    ((228, 246, 238), (22, 24, 28),  (252, 255, 248), (228, 255, 248)), # full
    ((192, 218, 218), (18, 20, 24),  (232, 248, 250), (190, 238, 246)), # waning_threequarter
    ((160, 182, 188), (16, 18, 22),  (214, 240, 246), (170, 222, 236)), # waning_half
    ((126, 136, 142), (12, 13, 16),  (188, 212, 222), (146, 186, 200)), # waning_quarter
)

# Awakened Shadow Maul (暗影槌) dark-crimson <-> moon-white eclipse eye palettes across all 8 phases:
# (dark_socket_sclera, deep_dark_crimson, muted_smolder_crimson, pure_moon_white, lit_brilliance)
AWAKENED_EYE_PALETTES = (
    ((16, 7, 9),   (94, 11, 15),  (132, 18, 22), (220, 236, 240), 0.00), # new: deepest dark Dreadstone black-red
    ((20, 10, 12), (96, 12, 16),  (134, 19, 23), (222, 238, 242), 0.78), # waxing_quarter: dark-red + crisp moon-white crescent
    ((25, 15, 17), (98, 12, 16),  (136, 20, 24), (234, 248, 250), 0.90), # waxing_half: Tai Chi half dark-red / half pure moon-white
    ((32, 23, 25), (94, 12, 16),  (128, 19, 23), (242, 252, 252), 0.96), # waxing_threequarter: moon-white gibbous + dark-red crescent
    ((38, 32, 34), (88, 12, 16),  (118, 18, 22), (248, 254, 255), 1.00), # full: pure moon-white orb in dark Shadow Maul socket + faint dark-red rim
    ((30, 21, 23), (94, 12, 16),  (128, 19, 23), (236, 248, 250), 0.94), # waning_threequarter: dark-red returning over moon-white
    ((24, 14, 16), (98, 12, 16),  (136, 20, 24), (228, 242, 246), 0.86), # waning_half: mirror Tai Chi half moon-white / half dark-red
    ((18, 9, 11),  (94, 11, 15),  (132, 18, 22), (212, 228, 234), 0.72), # waning_quarter: fading moon-white crescent into deep dark-red
)

def _paint_phase_eye(metal_rgb, j, m_metal_lum, pose="center", variant="base"):
    """Render the living 8-phase eye, gaze direction & shadow eyelids onto the METAL patch."""
    du, dv, close_frac = EYE_POSE_PARAMS[pose]
    eye_open, iris_disc, iris_rim_dark, lit_moon, dark_moon, eclipse_rim, catch_spot, nz, su, sv = _phase_eye_fields(j, du, dv)
    u_norm0 = np.clip(su / 52.0, -1.0, 1.0)
    sock_h0 = 21.0 * np.sqrt(np.maximum(0.0, 1.0 - u_norm0 * u_norm0))
    rim_shadow = ease((np.abs(sv) - sock_h0 * 0.55) / np.maximum(sock_h0 * 0.45, 2.0))[..., None]

    if variant == "awakened":
        # Awakened Shadow Maul (暗影槌) eye: deep dark Dreadstone crimson <-> pure moon-white lunar eclipse (zero salmon-pink!)
        sclera_c, dark_red_c, smolder_c, moon_white_c, lit_bril = AWAKENED_EYE_PALETTES[j]
        sclera_c = np.array(sclera_c, dtype=np.float32)
        dark_red_c = np.array(dark_red_c, dtype=np.float32)
        smolder_c = np.array(smolder_c, dtype=np.float32)
        moon_white_c = np.array(moon_white_c, dtype=np.float32)

        eye_rgb = sclera_c * (1.0 - 0.34 * rim_shadow)
        r_iris = 20.5
        eu = (su - du) / r_iris
        ev = (sv - dv) / r_iris
        r = np.sqrt(np.maximum(eu * eu + ev * ev, 1e-8))
        # Narrow sinister vertical-almond pitch-black Shadow Maul pupil
        slit_r = np.sqrt((eu * 1.72) ** 2 + (ev * 0.90) ** 2)
        pupil_black = ease((0.44 - slit_r) / 0.14) * iris_disc
        inner_ring = np.exp(-((r - 0.54) / 0.25) ** 2) * iris_disc
        outer_dark = ease((r - 0.66) / 0.34) * iris_disc

        # Dark-moon half: deep, darker restrained Dreadstone crimson (NOT bright cherry red)
        dark_iris = dark_red_c * (0.68 + 0.30 * nz[..., None])
        dark_iris = dark_iris + (smolder_c - dark_iris) * np.clip(inner_ring * 0.65, 0.0, 1.0)[..., None]
        dark_iris = dark_iris * (1.0 - 0.66 * outer_dark[..., None]) + np.array((8.0, 3.0, 4.0), dtype=np.float32) * (0.66 * outer_dark[..., None])

        # Lit-moon half: clean luminous pure moon-white (zero red mixed into white -> zero pink!)
        moon_iris = (moon_white_c * lit_bril) * (0.86 + 0.16 * nz[..., None])
        # Subtle dark-crimson outer eclipse rim on Full Moon preserves Shadow Maul identity
        moon_iris = moon_iris * (1.0 - 0.26 * outer_dark[..., None]) + dark_red_c * (0.26 * outer_dark[..., None])

        if j == 0:
            iris_rgb = dark_iris
        elif j == 4:
            iris_rgb = moon_iris
        else:
            lit_frac = np.clip(lit_moon / np.maximum(iris_disc, 1e-5), 0.0, 1.0)
            # Darken the narrow eclipse terminator slightly through obsidian so dark-red -> moon-white never mixes into pink
            term_dark = 4.0 * lit_frac * (1.0 - lit_frac)
            iris_rgb = dark_iris * (1.0 - lit_frac[..., None]) + moon_iris * lit_frac[..., None]
            iris_rgb = iris_rgb * (1.0 - 0.42 * term_dark[..., None]) + np.array((18.0, 12.0, 14.0), dtype=np.float32) * (0.42 * term_dark[..., None])

        # Sharp pitch-black Shadow Maul vertical slit pupil
        pupil_strength = 0.88 if j == 4 else 1.0
        iris_rgb = iris_rgb * (1.0 - pupil_black[..., None] * pupil_strength) + np.array((5.0, 3.0, 4.0), dtype=np.float32) * (pupil_black[..., None] * pupil_strength)
        # Crisp specular catchlight
        glint_c = np.array((156.0, 56.0, 58.0), dtype=np.float32) if j == 0 else np.array((246.0, 253.0, 255.0), dtype=np.float32)
        iris_rgb += (glint_c - iris_rgb) * np.clip(catch_spot * 0.52, 0.0, 0.62)[..., None]

        eye_rgb = eye_rgb + (iris_rgb - eye_rgb) * iris_disc[..., None]
        eye_rgb = eye_rgb * (1.0 - iris_rim_dark[..., None] * 0.84) + np.array((6.0, 3.0, 4.0), dtype=np.float32) * (iris_rim_dark[..., None] * 0.84)
    else:
        sclera_c, shadow_c, moon_c, corona_c = [np.array(c, dtype=np.float32) for c in EYE_PALETTES[j]]
        eye_rgb = sclera_c * (1.0 - 0.14 * rim_shadow)
        if j == 0:
            # Non-awakened New Moon: 100% pure black eye, ZERO purple outer ring!
            # Only a faint neutral glass specular glint so gaze direction stays legible when the eye looks around.
            iris_rgb = shadow_c + np.array((56.0, 60.0, 64.0), dtype=np.float32) * (catch_spot * 0.55)[..., None]
        else:
            lit_frac = np.clip(lit_moon / np.maximum(iris_disc, 1e-5), 0.0, 1.0)
            moon_shaded = moon_c * (0.88 + 0.15 * nz[..., None])
            iris_rgb = shadow_c * (1.0 - lit_frac[..., None]) + moon_shaded * lit_frac[..., None]
            iris_rgb += np.array((36.0, 42.0, 42.0), dtype=np.float32) * (catch_spot * (0.55 + 0.42 * lit_frac))[..., None]
            if j != 4:
                iris_rgb += (corona_c - iris_rgb) * np.clip(eclipse_rim * (1.0 - lit_frac) * 0.14, 0.0, 0.22)[..., None]
        eye_rgb = eye_rgb + (iris_rgb - eye_rgb) * iris_disc[..., None]
        eye_rgb = eye_rgb * (1.0 - iris_rim_dark[..., None] * 0.78) + np.array((8.0, 9.0, 11.0), dtype=np.float32) * (iris_rim_dark[..., None] * 0.78)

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
            lid_rgb = np.array((28.0, 15.0, 17.0), dtype=np.float32) + lid_ridge * np.array((20.0, 9.0, 11.0), dtype=np.float32)
        else:
            lid_rgb = np.array((28.0, 30.0, 33.0), dtype=np.float32) + lid_ridge * np.array((16.0, 18.0, 20.0), dtype=np.float32)
        if close_frac >= 0.99:
            seam_ink = np.exp(-((dist_seam) / 3.4) ** 2)
        else:
            seam_ink = np.exp(-((dist_seam - open_half_h) / 2.8) ** 2)
        lid_rgb = lid_rgb * (1.0 - seam_ink[..., None] * 0.92) + np.array((6.0, 6.0, 8.0), dtype=np.float32) * (seam_ink[..., None] * 0.92)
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
    painted = painted * (1.0 - border_ink[..., None]) + np.array((7.0, 7.0, 9.0), dtype=np.float32) * border_ink[..., None]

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
    _, m_metal_lum, mask_m, facet, _, _, _, _, transverse, xx, yy = geometry()
    p_rgb = rgb[y0:y1, x0:x1].copy()
    p_lum = p_rgb @ np.array((0.253, 0.60, 0.147), dtype=np.float32)
    phase_lum = LIGHT[j]

    # Lunar crystal blade: crisp Pure Brilliance icy sea-glass / moon-silver edge
    pivot = 96.0 + 36.0 * phase_lum
    c_rgb = pivot + (p_rgb - pivot) * (1.26 if variant == "awakened" else 1.22) + (23.0 if variant == "awakened" else 20.0) * (1.35 - 0.35 * phase_lum)
    edge_rim = ease((transverse - 20.0) / 56.0) * ease((m_metal_lum - 100.0) / 80.0) * facet
    rim_tint = np.array((218.0, 252.0, 255.0), dtype=np.float32) if variant == "awakened" else np.array((232.0, 252.0, 250.0), dtype=np.float32)
    c_rgb = c_rgb + (rim_tint - c_rgb) * np.clip(edge_rim * (0.52 if variant == "awakened" else 0.44) * (0.68 + 0.32 * phase_lum), 0.0, 0.82)[..., None]
    c_gray = np.mean(c_rgb, axis=2, keepdims=True)
    c_rgb = c_gray + (c_rgb - c_gray) * (1.42 if variant == "awakened" else 1.32)
    c_rgb = c_rgb + np.array((-6.0, 7.0, 14.0), dtype=np.float32) * ease((p_lum - 60.0) / 80.0)[..., None]

    # Living shadow spine:
    # - base: pure dark charcoal-obsidian (zero purple!)
    # - awakened: Dreadstone-infused obsidian with subtle deep dark-crimson ridge depth
    guard_m = ease(((xx - 235.0) * 0.70 - (yy - 657.0) * 0.72 + 38.0) / 41.0)
    spine_mask = (1.0 - facet) * guard_m * mask_m
    s_gray = np.mean(p_rgb, axis=2, keepdims=True)
    if variant == "awakened":
        s_rgb = s_gray * 0.78 + np.array((9.0, 2.0, 3.0), dtype=np.float32)
        s_rgb = s_rgb + ease((m_metal_lum - 46.0) / 36.0)[..., None] * np.array((30.0, 7.0, 9.0), dtype=np.float32)
    else:
        s_rgb = s_gray * 0.84 + np.array((2.0, 3.0, 4.0), dtype=np.float32)
        s_rgb = s_rgb + ease((m_metal_lum - 46.0) / 36.0)[..., None] * np.array((14.0, 15.0, 17.0), dtype=np.float32)

    metal_out = p_rgb + (s_rgb - p_rgb) * spine_mask[..., None]
    metal_out = metal_out + (c_rgb - metal_out) * (facet * mask_m)[..., None]
    # Living 8-phase eye (base vs awakened Shadow Maul black-red)
    metal_out = _paint_phase_eye(metal_out, j, m_metal_lum, variant=variant)
    rgb[y0:y1, x0:x1] = np.clip(metal_out, 0.0, 255.0)

    # Wrapped handle & pommel ring: crisp sculpted contrast
    full_guard = np.zeros(alpha.shape, dtype=np.float32)
    full_guard[y0:y1, x0:x1] = guard_m
    handle_mask = (1.0 - full_guard) * alpha
    if variant == "awakened":
        h_rgb = 72.0 + (rgb - 72.0) * 1.24 + np.array((12.0, 3.0, 4.0), dtype=np.float32)
    else:
        h_rgb = 76.0 + (rgb - 76.0) * 1.22 + np.array((6.0, 6.0, 6.0), dtype=np.float32)
    rgb = rgb + (np.clip(h_rgb, 0.0, 255.0) - rgb) * handle_mask[..., None]

    # Reinforce true structural drawn ink lines to crisp DST black
    ink_mask = _master_structural_ink()
    w_ink = ink_mask[..., None] * 0.80
    rgb = rgb * (1.0 - w_ink) + np.array((7.0, 7.0, 9.0), dtype=np.float32) * w_ink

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
        # Awakened: predominantly abyssal black shadow wind with a faint, smoldering Dreadstone dark-crimson undertone (隐隐约约)
        g_poly = _ribbon_polygon(pts, widths * 1.95 + 4.8)
        if g_poly:
            ImageDraw.Draw(glow_img).polygon(g_poly, fill=(56, 28, 32, int(round(min(255.0, 162.0 * strength)))))
        # Dominant pitch-black shadow body
        b_poly = _ribbon_polygon(pts, widths)
        if b_poly:
            ImageDraw.Draw(core_img).polygon(b_poly, fill=(7, 5, 6, int(round(min(255.0, 248.0 * strength)))))
        # Whisper-subtle dark Dreadstone crimson-charcoal silk thread braided faint inside the black wind
        s1_pts = _offset_ribbon_pts(pts, widths, 0.28)
        s1_poly = _ribbon_polygon(s1_pts, widths * 0.20)
        if s1_poly:
            ImageDraw.Draw(core_img).polygon(s1_poly, fill=(104, 34, 38, int(round(min(255.0, 118.0 * strength)))))
    else:
        # Base (non-awakened): 100% PURE BLACK & NEUTRAL CHARCOAL-ASH SHADOW ENERGY — ZERO PURPLE!
        g_poly = _ribbon_polygon(pts, widths * 1.90 + 4.8)
        if g_poly:
            ImageDraw.Draw(glow_img).polygon(g_poly, fill=(48, 50, 54, int(round(min(255.0, 170.0 * strength)))))
        b_poly = _ribbon_polygon(pts, widths)
        if b_poly:
            ImageDraw.Draw(core_img).polygon(b_poly, fill=(6, 6, 8, int(round(min(255.0, 245.0 * strength)))))
        # Subtle neutral charcoal-ash silk rim so pure black wind stays sleekly readable on dark night grass
        s_pts = _offset_ribbon_pts(pts, widths, 0.34)
        s_poly = _ribbon_polygon(s_pts, widths * 0.25)
        if s_poly:
            ImageDraw.Draw(core_img).polygon(s_poly, fill=(98, 102, 108, int(round(min(255.0, 118.0 * strength)))))

def _draw_lunar_wind_run(core_img, glow_img, pts, widths, strength, variant="base"):
    if strength < 0.03 or len(pts) < 3 or np.max(widths) < 0.35:
        return
    if variant == "awakened":
        # Awakened Pure Brilliance: crisper celestial aqua-cyan luminescence & pure radiant pearlescent filament
        g_poly = _ribbon_polygon(pts, widths * 2.75 + 6.8)
        if g_poly:
            ImageDraw.Draw(glow_img).polygon(g_poly, fill=(92, 232, 255, int(round(min(255.0, 212.0 * strength)))))
        b_poly = _ribbon_polygon(pts, widths * 1.15)
        if b_poly:
            ImageDraw.Draw(core_img).polygon(b_poly, fill=(184, 250, 255, int(round(min(255.0, 224.0 * strength)))))
        c_poly = _ribbon_polygon(pts, widths * 0.48)
        if c_poly:
            ImageDraw.Draw(core_img).polygon(c_poly, fill=(252, 255, 255, int(round(min(255.0, 252.0 * strength)))))
    else:
        g_poly = _ribbon_polygon(pts, widths * 2.55 + 6.2)
        if g_poly:
            ImageDraw.Draw(glow_img).polygon(g_poly, fill=(84, 220, 244, int(round(min(255.0, 188.0 * strength)))))
        b_poly = _ribbon_polygon(pts, widths * 1.10)
        if b_poly:
            ImageDraw.Draw(core_img).polygon(b_poly, fill=(174, 246, 252, int(round(min(255.0, 206.0 * strength)))))
        c_poly = _ribbon_polygon(pts, widths * 0.42)
        if c_poly:
            ImageDraw.Draw(core_img).polygon(c_poly, fill=(246, 255, 255, int(round(min(255.0, 244.0 * strength)))))

def _draw_brilliance_crystal(core_img, glow_img, center_fx, angle, length, width, strength, shimmer=1.0, variant="base"):
    """Render a compact, jewel-like 4-facet Pure Brilliance crystalline diamond shard."""
    if strength < 0.04 or length < 2.2:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    c, s = math.cos(angle), math.sin(angle)
    ax = np.array((c, s))
    nx = np.array((-s, c))

    gr = max(4.0, length * (1.45 if variant == "awakened" else 1.35))
    ga = int(round(min(255.0, (202.0 if variant == "awakened" else 180.0) * strength * (0.75 + 0.25 * shimmer))))
    ImageDraw.Draw(glow_img).ellipse(
        (cx - gr, cy - gr, cx + gr, cy + gr),
        fill=(102, 236, 255, ga) if variant == "awakened" else (96, 230, 248, ga),
    )

    tip = (cx + ax[0] * length, cy + ax[1] * length)
    tail = (cx - ax[0] * length * 0.92, cy - ax[1] * length * 0.92)
    left = (cx + nx[0] * width, cy + nx[1] * width)
    right = (cx - nx[0] * width, cy - nx[1] * width)
    apex = (cx + ax[0] * length * 0.14 + nx[0] * width * 0.14, cy + ax[1] * length * 0.14 + nx[1] * width * 0.14)

    dr = ImageDraw.Draw(core_img)
    a_hi = int(round(min(255.0, 252.0 * strength)))
    a_mid = int(round(min(255.0, 234.0 * strength)))
    a_low = int(round(min(255.0, 216.0 * strength)))
    dr.polygon([tip, left, tail, right], outline=(36, 98, 122, int(round(138 * strength))))
    dr.polygon([tip, left, apex], fill=(252, 255, 255, a_hi))
    dr.polygon([tip, apex, right], fill=(172, 252, 255, a_mid))
    # Awakened crystals catch a faint Pure Brilliance / Opal-prism ice-blue refraction on lower facet
    dr.polygon([left, tail, apex], fill=((186, 238, 255, a_mid) if variant == "awakened" else (194, 232, 248, a_mid)))
    dr.polygon([apex, tail, right], fill=(112, 224, 244, a_low))
    if shimmer > 0.28:
        sr = max(1.4, width * (0.46 if variant == "awakened" else 0.40) * shimmer)
        dr.ellipse((apex[0] - sr, apex[1] - sr, apex[0] + sr, apex[1] + sr),
                   fill=(255, 255, 255, int(round(min(255.0, 255.0 * strength * shimmer)))))

def _draw_brilliance_star(core_img, glow_img, center_fx, radius, strength, tilt=0.0):
    """Render a delicate miniature 4-point Pure Brilliance celestial star sparkle."""
    if strength < 0.05 or radius < 1.8:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    gr = radius * 1.25
    ImageDraw.Draw(glow_img).ellipse(
        (cx - gr, cy - gr, cx + gr, cy + gr),
        fill=(108, 238, 255, int(round(min(255.0, 178.0 * strength)))),
    )
    pts = []
    waist = radius * 0.18
    for k in range(8):
        ang = tilt + k * (math.pi / 4.0)
        r = radius if (k % 2 == 0) else waist
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    dr = ImageDraw.Draw(core_img)
    dr.polygon(pts, fill=(230, 254, 255, int(round(min(255.0, 248.0 * strength)))))
    cr = max(1.2, radius * 0.25)
    dr.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=(255, 255, 255, int(round(min(255.0, 255.0 * strength)))))

def _draw_brilliance_mote(core_img, glow_img, center_fx, radius, strength):
    """Render a fine glowing Pure Brilliance stardust pinpoint."""
    if strength < 0.05 or radius < 0.9:
        return
    cx, cy = float(center_fx[0]), float(center_fx[1])
    gr = radius * 2.25
    ImageDraw.Draw(glow_img).ellipse(
        (cx - gr, cy - gr, cx + gr, cy + gr),
        fill=(102, 234, 252, int(round(min(255.0, 170.0 * strength)))),
    )
    ImageDraw.Draw(core_img).ellipse(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        fill=(246, 255, 255, int(round(min(255.0, 250.0 * strength)))),
    )

def _draw_shadow_wisp_curl(core_img, glow_img, center_fx, tangent, length, width, strength, variant="base"):
    """Render a curling dark ink-wind tendril for New Moon & shadow-heavy phases."""
    if strength < 0.04 or length < 3.0:
        return
    tan = tangent / max(float(np.linalg.norm(tangent)), 1e-6)
    nm = np.array((-tan[1], tan[0]))
    ts = np.linspace(0.0, 1.0, 11)
    pts = np.empty((11, 2), dtype=np.float64)
    ws = np.empty(11, dtype=np.float64)
    for i, s in enumerate(ts):
        curl = math.sin(math.pi * s * 1.55) * width * 0.95
        pts[i] = center_fx + tan * ((s - 0.5) * length) + nm * curl
        ws[i] = width * (math.sin(math.pi * s) ** 0.72) * (0.45 + 0.55 * (1.0 - s))
    _draw_shadow_wind_run(core_img, glow_img, pts, ws, strength, variant=variant)

# Per-phase Tai Chi balance profiles across all 8 moon phases:
# (flow_dir, shadow_amp, lunar_amp, shadow_streams, lunar_streams, crystal_count, star_count, dust_count, nerve_beat_amp, full_orbit)
PHASE_VFX = (
    # new: 100% pure flowing shadow wind energy, zero lunar particles, strongest Shadow Atrium nerve pulsation
    (+1, 1.00, 0.00, 6, 0, 0,  0,  0, 1.00, False),
    # waxing_quarter: strong shadow wind + emerging Pure Brilliance stardust & gossamer light thread
    (+1, 0.88, 0.50, 4, 2, 3,  5, 11, 0.90, False),
    # waxing_half: classic 50/50 Plan-C Tai Chi Yin-Yang equilibrium
    (+1, 0.78, 0.82, 3, 2, 5,  8, 16, 0.84, False),
    # waxing_threequarter: ascending brilliance leading sleek shadow wind counter-current
    (+1, 0.64, 0.94, 2, 3, 6, 10, 20, 0.76, False),
    # full: lively continuous Tai Chi circulation (NEVER static!), radiant Pure Brilliance + Yin-within-Yang shadow wind
    (+1, 0.58, 1.00, 2, 3, 8, 12, 24, 0.70, True),
    # waning_threequarter: returning Tai Chi flow, brilliance softening as shadow wind gathers
    (-1, 0.74, 0.82, 3, 2, 5,  8, 16, 0.82, False),
    # waning_half: shadow-leaning Tai Chi return
    (-1, 0.86, 0.62, 4, 2, 4,  6, 12, 0.88, False),
    # waning_quarter: rich returning shadow wind with fading Pure Brilliance embers
    (-1, 0.94, 0.36, 5, 1, 2,  4,  8, 0.94, False),
)

def _build_tai_chi_layers(phase_id, n, variant="base"):
    """Render compact Plan-C back & front Tai Chi wind ribbons and Pure Brilliance particles in FXBOX coords."""
    j = PHASES.index(phase_id)
    t = n / FRAMES
    (flow_dir, shadow_amp, lunar_amp, n_sh, n_lu, n_crys, n_star, n_dust, beat_amp, is_full) = PHASE_VFX[j]
    is_awk = (variant == "awakened")
    if is_awk and lunar_amp > 0.01:
        # Awakened absorbs Pure Brilliance + Brightshade: crisper sparkle density within identical compact footprint
        n_crys += 2
        n_star += 2
        n_dust += 4

    size = (FXBOX[2] - FXBOX[0], FXBOX[3] - FXBOX[1])
    back_core = Image.new("RGBA", size, (0, 0, 0, 0))
    back_glow = Image.new("RGBA", size, (0, 0, 0, 0))
    front_core = Image.new("RGBA", size, (0, 0, 0, 0))
    front_glow = Image.new("RGBA", size, (0, 0, 0, 0))

    # Couple shadow wind subtly to the spine's Shadow Atrium heartbeat
    hb = _scalar_atrium_pulse(t)
    wind_pulse = 1.0 + 0.12 * beat_amp * hb

    def emit_ribbon(is_lunar, u_center, span, phase_off, turns, margin_sp, margin_ed, max_w, alpha_mul, flutter_amp, flutter_freq, side_bias=0.0):
        samples = 32
        s_grid = np.linspace(0.0, 1.0, samples)
        pts = np.empty((samples, 2), dtype=np.float64)
        ws = np.empty((samples,), dtype=np.float64)
        zs = np.empty((samples,), dtype=np.float64)

        for idx, s in enumerate(s_grid):
            u_raw = u_center + (s - 0.5) * span
            if u_raw < 0.04 or u_raw > 1.04:
                ws[idx] = 0.0
                u_eval = min(max(u_raw, 0.04), 1.04)
            else:
                u_eval = u_raw
            ang = math.tau * (turns * u_eval - flow_dir * t * 1.0) + phase_off
            flutter = flutter_amp * math.sin(math.tau * (flutter_freq * s - t * 2.0) + phase_off) * math.sin(math.pi * s)
            lat = math.sin(ang) * (1.0 - abs(side_bias) * 0.30) + side_bias
            lat = max(-1.12, min(1.12, lat))
            z = math.cos(ang)

            pos, tan, n_edge = _tai_chi_point(u_eval, lat, margin_spine=margin_sp, margin_edge=margin_ed)
            pos = pos + n_edge * flutter - FXOR
            pts[idx] = pos
            zs[idx] = z

            u_win = math.sin(math.pi * np.clip((u_eval - 0.04) / 1.00, 0.0, 1.0)) ** 0.48
            seg_taper = (math.sin(math.pi * s) ** 0.80) * (0.76 + 0.24 * math.sin(math.pi * s * 2.0 + 0.4))
            ws[idx] = max_w * seg_taper * u_win

        # 4-pass Laplacian smoothing removes any blade-notch kinks for liquid-silk curves
        for _ in range(4):
            pts[1:-1] = 0.25 * pts[:-2] + 0.50 * pts[1:-1] + 0.25 * pts[2:]

        for is_front, r_pts, r_ws in _split_depth_runs(pts, ws, zs):
            if np.max(r_ws) < 0.35:
                continue
            c_dst = front_core if is_front else back_core
            g_dst = front_glow if is_front else back_glow
            if is_lunar:
                _draw_lunar_wind_run(c_dst, g_dst, r_pts, r_ws, alpha_mul, variant=variant)
            else:
                _draw_shadow_wind_run(c_dst, g_dst, r_pts, r_ws, alpha_mul, variant=variant)

    # 1. Flowing Wind-Like Shadow Energy Ribbons (Yin)
    if j == 0:
        # New Moon: 100% pure flowing shadow wind wrapping lushly around BOTH spine & cutting edge
        sh_configs = (
            (0.10, 0.00, 0.72, 1.05, 30.0, 24.0, 12.2, -0.42, 8.0),
            (0.10, 0.50, 0.72, 1.05, 30.0, 24.0, 11.4, -0.42, 8.0),
            (2.45, 0.25, 0.68, 1.15, 24.0, 28.0, 10.6, +0.42, 7.2),
            (2.45, 0.75, 0.68, 1.15, 24.0, 28.0, 10.0, +0.42, 7.2),
            (4.40, 0.14, 0.60, 0.95, 34.0, 22.0,  8.8, -0.60, 8.5),
            (1.55, 0.64, 0.58, 1.20, 22.0, 26.0,  8.4, +0.18, 6.8),
        )
        for ph_o, t_o, spn, trn, msp, med, mw, sb, fl in sh_configs:
            prog = (t + t_o) % 1.0
            uc = 0.06 + 0.94 * prog
            env = (math.sin(math.pi * prog) ** 0.45) * shadow_amp * wind_pulse
            emit_ribbon(False, uc, spn, ph_o, trn, msp, med, mw, min(1.0, env), fl, 1.6, side_bias=sb)
        for k in range(8):
            prog = (t + (k * 0.125 + 0.06)) % 1.0
            u = 0.10 + 0.88 * prog
            side = -1.0 if (k % 2 == 0) else 1.0
            pos, tan, n_edge = _tai_chi_point(u, side * (0.96 + 0.10 * math.sin(math.tau * prog)), 33.0, 27.0)
            pos = pos + n_edge * (math.sin(math.tau * (prog * 1.5 + k * 0.2)) * 5.5) - FXOR
            env = (math.sin(math.pi * prog) ** 0.60) * 0.88 * wind_pulse
            _draw_shadow_wisp_curl(back_core, back_glow, pos, tan, 28.0 + 10.0 * (k % 2), 5.2 + 1.4 * (k % 2), env, variant=variant)
    else:
        for k in range(n_sh):
            t_o = (k / max(n_sh, 1) + 0.06) % 1.0
            prog = (t + t_o) % 1.0
            if is_full:
                uc = 0.98 - 0.92 * prog
                env = (math.sin(math.pi * prog) ** 0.44) * shadow_amp * wind_pulse
                mw = 9.0 if k == 0 else 7.2
                emit_ribbon(False, uc, 0.70, math.pi + k * 2.2, 1.12, 29.0, 20.0, mw, min(1.0, env), 6.5, 1.5, side_bias=-0.38)
            else:
                uc = (0.06 + 0.94 * prog) if flow_dir > 0 else (0.98 - 0.94 * prog)
                env = (math.sin(math.pi * prog) ** 0.45) * shadow_amp * wind_pulse
                side_b = -0.44 if (k % 2 == 0) else -0.14
                mw = (11.2 if k % 2 == 0 else 8.8) * (0.76 + 0.24 * shadow_amp)
                emit_ribbon(False, uc, 0.70 - 0.05 * (k % 2), math.pi + k * 1.75, 1.08, 31.0, 21.0, mw, min(1.0, env), 7.0, 1.6, side_bias=side_b)

        if shadow_amp >= 0.76:
            n_curls = 5 if j == 7 else 4
            for k in range(n_curls):
                prog = (t + k / n_curls + 0.19) % 1.0
                u = (0.12 + 0.84 * prog) if flow_dir > 0 else (0.94 - 0.84 * prog)
                pos, tan, n_edge = _tai_chi_point(u, -1.0, 32.0, 20.0)
                pos = pos + n_edge * (math.sin(math.tau * prog + k) * 4.5) - FXOR
                env = (math.sin(math.pi * prog) ** 0.60) * shadow_amp * 0.78 * wind_pulse
                _draw_shadow_wisp_curl(back_core, back_glow, pos, tan * flow_dir, 24.0, 4.6, env, variant=variant)

    # 2. Gossamer Pure Brilliance Lunar Light-Mist Ribbons (Yang — exact 180 deg Tai Chi counterpart!)
    if lunar_amp > 0.01:
        for k in range(n_lu):
            t_o = (k / max(n_lu, 1) + 0.50) % 1.0
            prog = (t + t_o) % 1.0
            if is_full:
                if k < 2:
                    uc = 0.06 + 0.94 * prog
                    emit_ribbon(True, uc, 0.72, k * 0.6, 1.12, 23.0, 29.0, 8.0 - 1.2 * k, (math.sin(math.pi * prog) ** 0.42) * lunar_amp, 6.0, 1.7, side_bias=+0.32)
                else:
                    uc = 0.96 - 0.90 * prog
                    emit_ribbon(True, uc, 0.64, 2.25, 1.20, 27.0, 25.0, 6.2, (math.sin(math.pi * prog) ** 0.45) * lunar_amp * 0.88, 5.5, 1.9, side_bias=-0.10)
            else:
                uc = (0.06 + 0.94 * prog) if flow_dir > 0 else (0.98 - 0.94 * prog)
                env = (math.sin(math.pi * prog) ** 0.44) * lunar_amp * (1.0 if k == 0 else 0.84)
                side_b = +0.40 if (k % 2 == 0) else +0.10
                mw = (7.8 if k % 2 == 0 else 5.8) * (0.72 + 0.28 * lunar_amp)
                emit_ribbon(True, uc, 0.70 - 0.06 * (k % 2), k * 1.8, 1.08, 22.0, 28.0, mw, env, 5.8, 1.7, side_bias=side_b)

        # 3. Compact Pure Brilliance Faceted Jewel Micro-Crystals (flowing continuously on ALL phases!)
        for k in range(n_crys):
            seed_o = (k * 0.381966 + 0.11) % 1.0
            prog = (t + seed_o) % 1.0
            if is_full:
                asc = (k % 3 != 2)
                u = (0.06 + 0.95 * prog) if asc else (0.97 - 0.88 * prog)
                ang = math.tau * (1.12 * u - (1.0 if asc else -1.0) * t) + (0.20 if asc else 2.55) + k * 0.58
            else:
                u = (0.07 + 0.93 * prog) if flow_dir > 0 else (0.97 - 0.91 * prog)
                ang = math.tau * (1.08 * u - flow_dir * t) + 0.18 + k * 0.74
            lat = math.sin(ang) * 0.74 + (0.36 if not is_full else (0.24 if k % 2 == 0 else -0.18))
            lat = max(-1.05, min(1.08, lat))
            z = math.cos(ang)
            pos, tan, n_edge = _tai_chi_point(u, lat, margin_spine=26.0, margin_edge=30.0)
            drift = math.sin(math.tau * (prog * 2.0 + k * 0.37)) * 6.5
            pos = pos + n_edge * drift - FXOR
            env = (math.sin(math.pi * prog) ** 0.48) * (0.68 + 0.32 * lunar_amp)
            shimmer = 0.55 + 0.45 * math.sin(math.tau * (t * 2.0 + k * 0.29))
            c_len = (9.6 + 6.2 * ((k * 3) % 4) / 3.0) * (0.80 + 0.20 * lunar_amp) * (0.76 + 0.24 * math.sin(math.pi * prog))
            c_wid = c_len * 0.50
            base_ang = math.atan2(tan[1], tan[0]) + 0.26 * math.sin(math.tau * prog + k)
            c_dst = front_core if z >= 0.0 else back_core
            g_dst = front_glow if z >= 0.0 else back_glow
            _draw_brilliance_crystal(c_dst, g_dst, pos, base_ang, c_len, c_wid, env, shimmer, variant=variant)

        # 4. Miniature Twinkling 4-Point Pure Brilliance Celestial Star-Glints
        for k in range(n_star):
            seed_o = (k * 0.618034 + 0.04) % 1.0
            prog = (t + seed_o) % 1.0
            if is_full:
                asc = (k % 2 == 0)
                u = (0.08 + 0.92 * prog) if asc else (0.96 - 0.86 * prog)
                ang = math.tau * (1.18 * u - (1.0 if asc else -1.0) * t) + k * 1.15
            else:
                u = (0.08 + 0.91 * prog) if flow_dir > 0 else (0.96 - 0.89 * prog)
                ang = math.tau * (1.08 * u - flow_dir * t) + k * 1.25
            lat = math.sin(ang) * 0.86 + (0.28 if not is_full else 0.08)
            lat = max(-1.08, min(1.10, lat))
            z = math.cos(ang)
            pos, _, n_edge = _tai_chi_point(u, lat, margin_spine=29.0, margin_edge=34.0)
            pos = pos + n_edge * (math.cos(math.tau * prog + k) * 5.8) - FXOR
            twinkle = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(math.tau * (t * 2.0 + k * 0.41))) ** 1.5
            env = (math.sin(math.pi * prog) ** 0.50) * lunar_amp * twinkle
            s_rad = (6.0 + 4.8 * (k % 3) / 2.0) * (0.74 + 0.26 * twinkle)
            c_dst = front_core if z >= -0.15 else back_core
            g_dst = front_glow if z >= -0.15 else back_glow
            _draw_brilliance_star(c_dst, g_dst, pos, s_rad, env, tilt=0.20 * (k % 3))

        # 5. Fine Flowing Pure Brilliance Stardust Pinpoints
        for k in range(n_dust):
            seed_o = (k * 0.271828 + 0.17) % 1.0
            prog = (t + seed_o) % 1.0
            if is_full:
                asc = (k % 3 != 0)
                u = (0.05 + 0.96 * prog) if asc else (0.98 - 0.90 * prog)
                ang = math.tau * (1.30 * u - (1.0 if asc else -1.0) * t) + k * 0.83
            else:
                u = (0.06 + 0.94 * prog) if flow_dir > 0 else (0.97 - 0.91 * prog)
                ang = math.tau * (1.22 * u - flow_dir * t) + k * 0.91
            lat = math.sin(ang) * 0.90 + (0.30 if not is_full else 0.04)
            lat = max(-1.12, min(1.12, lat))
            z = math.cos(ang)
            pos, _, n_edge = _tai_chi_point(u, lat, margin_spine=31.0, margin_edge=36.0)
            pos = pos + n_edge * (math.sin(math.tau * (prog * 2.0 + k * 0.23)) * 7.5) - FXOR
            twinkle = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(math.tau * (t * 3.0 + k * 0.33)))
            env = (math.sin(math.pi * prog) ** 0.50) * lunar_amp * twinkle * 0.96
            d_rad = 1.9 + 1.8 * ((k * 5) % 4) / 3.0
            c_dst = front_core if z >= 0.0 else back_core
            g_dst = front_glow if z >= 0.0 else back_glow
            _draw_brilliance_mote(c_dst, g_dst, pos, d_rad, env)

    back_layer = back_glow.filter(ImageFilter.GaussianBlur(5.2))
    back_layer.alpha_composite(back_core)
    front_layer = front_glow.filter(ImageFilter.GaussianBlur(4.6))
    front_layer.alpha_composite(front_core)

    # Keep front-crossing ribbons/glows softly clear of the living eye socket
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
    """Apply pure physical Shadow Atrium elastic pulsation to tree-branch nerves (ZERO red flash!) + lunar shimmer."""
    j = PHASES.index(phase_id)
    t = n / FRAMES
    _, _, lunar_amp, _, _, _, _, _, beat_amp, is_full = PHASE_VFX[j]
    col = patch_rgb.astype(np.float32)

    # 1. Pure Brilliance flowing internal crystal shimmer (ZERO on New Moon; continuous on Full Moon!)
    if lunar_amp > 0.01:
        u, lanes = pulse_geometry(phase_id)
        beam = np.zeros_like(u)
        for k, ink_lane in enumerate(lanes):
            p = (t + (0.0, 0.37, 0.71)[k]) % 1.0
            center = (1.0 - p) if j >= 5 else p
            band = np.exp(-((u - center) / (0.095 if is_full else 0.072)) ** 2)
            beam += band * ink_lane * (math.sin(math.pi * p) ** 0.35)
        brilliance_tint = np.array((196.0, 250.0, 255.0), dtype=np.float32) if j <= 4 else np.array((174.0, 236.0, 248.0), dtype=np.float32)
        strength = (0.70 if variant == "awakened" else 0.58) * lunar_amp
        col += (brilliance_tint - col) * np.clip(beam * strength, 0.0, 0.86)[..., None]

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
    vessel_black = np.array((9.0, 9.0, 11.0), dtype=np.float32) if variant == "base" else np.array((10.0, 8.0, 9.0), dtype=np.float32)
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


