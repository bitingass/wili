"""Retain Wilson's animation names/timing while adjusting Wili's visual proportions.

The body is 1.10x; head artwork and held objects retain their dimensions.
Normal held idle/running closes the elbow five degrees and shortens its forearm 6%.
Worn hats (swap_hat frames 0-2) use Wili's face, profile and rear-hair anchors.
Special idle and gait variants are maintained by wili_hat_fit.py.
Frontal lunacy idle clips keep the face anchored inside Wili's skin opening between bangs and mask.
"""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import argparse,hashlib,json,math,re,struct
import numpy as np

import render_workshop_native as rig
from build_wili_scimitar_attack import serialize
from wili_hat_fit import HAT_BACK_LOCAL_X_OFFSET, HAT_FRONT_LOCAL_X_OFFSET, HAT_LOCAL_Y_OFFSET

ROOT=Path(__file__).resolve().parents[2]
BANK='wili_body_fit'
BODY_SCALE=1.10
CARRY_ANGLE=5.
CARRY_FOREARM_SCALE=.94
FRONT_HEAD_OFFSET=-3.5
REST_CLIPS={'idle_loop','run_pre','run_loop','run_pst'}
LUNACY_FACE_CLIPS={'idle_lunacy_pre','idle_lunacy_loop','idle_inaction_lunacy'}
LUNACY_FACE_ANCHOR=np.array((5.45,-63.20))
CLIPS_LUA=ROOT/'scripts/wili_body_fit_clips.lua'
HEAD={'headbase','headbase_hat','face','cheeks','hair','hair_hat','hairfront','hairpigtails',
      'beard','beard_skin','swap_hat','swap_face','swap_hat_helmet','swap_hat_top'}
BODY={'torso','torso_skin','torso_pelvis','arm_upper','arm_upper_skin','arm_lower',
      'arm_lower_skin','arm_lower_cuff','hand','hand_skin','leg','leg_skin','foot',
      'foot_skin','swap_body','swap_body_tall','swap_backpack','swap_shoulder','swap_arm'}


def scan(data):
    """Read the clip catalog without constructing every element dictionary."""
    magic,version,_,_,_,count=struct.unpack_from('<4s5I',data)
    assert magic==b'ANIM' and version==4
    p=24;rows=[]
    for index in range(count):
        n,=struct.unpack_from('<I',data,p);p+=4
        name=data[p:p+n].decode('utf8');p+=n
        facing,root,fps,frames=struct.unpack_from('<BIfI',data,p);p+=13
        for _ in range(frames):
            p+=16
            events,=struct.unpack_from('<I',data,p);p+=4+events*4
            elems,=struct.unpack_from('<I',data,p);p+=4+elems*40
        rows.append((index,name,facing,root,fps,frames))
    return rows


def source_order():
    wanted=rig.pipeline.hash_name('wilson');available=[]
    for path in sorted(rig.GAME.glob('*.zip')):
        with ZipFile(path) as z:
            if 'anim.bin' not in z.namelist():continue
            if any(row[3]==wanted for row in scan(z.read('anim.bin'))):available.append(path.name)
    # Native general-player declarations take precedence over unused authoring
    # reference cels and older duplicate useitem drawings in specialty packs.
    primary=[]
    with ZipFile(rig.GAME.parent/'databundles/scripts.zip') as z:
        for script in ('scripts/prefabs/global.lua','scripts/prefabs/player_common.lua'):
            s=re.sub(r'--[^\n]*','',z.read(script).decode('utf8'))
            primary.extend(re.findall(r'Asset\(\s*"ANIM"\s*,\s*"anim/([^\"]+)"\s*\)',s))
    paths=[rig.GAME/n for n in available if n not in primary]
    paths += [rig.GAME/n for n in dict.fromkeys(primary) if n in available]
    paths.append(ROOT/'anim/wili_scimitar_attack.zip')
    return paths


def xy(e):return np.asarray(e['matrix'][4:6],dtype=float)


def basis(e):
    a,b,c,d=e['matrix'][:4]
    return np.array(((a,c),(b,d)))


def store(e,b,p):e['matrix'][:6]=[b[0,0],b[1,0],b[0,1],b[1,1],p[0],p[1]]


def head_symbol(name):
    return name in HEAD or name.startswith(('swap_hat_','swap_face_','beard_','hair_'))


def hat_offset(element,symbol_name,offset_y=HAT_LOCAL_Y_OFFSET,offset_x=HAT_FRONT_LOCAL_X_OFFSET,
               back_x=HAT_BACK_LOCAL_X_OFFSET):
    """Seat each worn cel in its own basis, including mirrored back views."""
    if symbol_name=='swap_hat' and element['frame'] in (0,1,2):
        dx=(offset_x,0.,back_x)[element['frame']]
        return basis(element)@np.array((dx,offset_y))
    return np.zeros(2)


def head_anchors(frames,names):
    # A few native disappearance/jump cels omit headbase while retaining a
    # face, hair or hat cel. Continue the same head-root translation through
    # those cels instead of suddenly dropping the offset to zero.
    found={}
    for i,frame in enumerate(frames):
        head=next((e for e in frame['elements'] if names[e['symbol']].lower()=='headbase'),None)
        if head is None:head=next((e for e in frame['elements'] if names[e['symbol']].lower()=='headbase_hat'),None)
        if head:found[i]=xy(head)
    if not found:return [None]*len(frames)
    keys=list(found);values=np.array(list(found.values()));times=np.arange(len(frames))
    return np.column_stack([np.interp(times,keys,values[:,j]) for j in range(2)])


def head_offsets(frames,names):
    """Shift the frontal drawing and its attachments without redrawing the face."""
    found={}
    for i,frame in enumerate(frames):
        head=next((e for e in frame['elements'] if names[e['symbol']].lower()=='headbase'),None)
        if head is None:head=next((e for e in frame['elements'] if names[e['symbol']].lower()=='headbase_hat'),None)
        if head:
            found[i]=basis(head)@np.array((FRONT_HEAD_OFFSET,0.)) if head['frame'] in (0,3) else np.zeros(2)
    if not found:return np.zeros((len(frames),2))
    keys=list(found);values=np.array(list(found.values()));times=np.arange(len(frames))
    return np.column_stack([np.interp(times,keys,values[:,j]) for j in range(2)])


def transform(frame,names,anchor,close_elbow=False,head_anchor=None,head_offset=None):
    elements=frame['elements']
    def symbol(e):return names[e['symbol']].lower()
    def layer(e):return names[e['layer']].lower()
    head=next((e for e in elements if symbol(e)=='headbase'),None)
    if head is None:head=next((e for e in elements if symbol(e)=='headbase_hat'),None)
    head_at=xy(head) if head else head_anchor
    head_delta=(BODY_SCALE-1)*(head_at-anchor) if head_at is not None else np.zeros(2)
    if head_offset is not None:head_delta+=head_offset
    for e in elements:
        b,p=basis(e),xy(e)
        if head_symbol(symbol(e)):
            # Quantize head-group translation to float32 before adding hat_offset so
            # patching an existing wili_body_fit.zip stays bit-for-bit identical to
            # a full rebuild from native DST sources.
            p_head=np.asarray(p+head_delta,dtype=np.float32).astype(float)
            store(e,b,p_head+hat_offset(e,symbol(e)))
        elif symbol(e)=='swap_object' or layer(e)=='lantern_overlay':
            grip=np.array((0.,3. if e['frame']>=5 else 0.))
            store(e,b,anchor+BODY_SCALE*(p+b@grip-anchor)-b@grip)
        elif symbol(e) in BODY or symbol(e).startswith('swap_body_'):
            store(e,BODY_SCALE*b,anchor+BODY_SCALE*(p-anchor))
        else:
            # Instruments, books, shields, remotes and visual overlays are
            # attachments, not anatomy: their texture dimensions stay native.
            store(e,b,anchor+BODY_SCALE*(p-anchor))
    if close_elbow:
        arm={symbol(e):e for e in elements if layer(e)=='arm_carry'}
        if {'arm_upper','arm_lower','hand'}.issubset(arm):
            s,e,w=(xy(arm[k]) for k in ('arm_upper','arm_lower','hand'))
            u,v=s-e,w-e
            if min(np.linalg.norm(u),np.linalg.norm(v))>1e-7:
                angle=math.atan2(u[0]*v[1]-u[1]*v[0],np.dot(u,v))
                change=-math.copysign(min(math.radians(CARRY_ANGLE),abs(angle)),angle)
                c,si=math.cos(change),math.sin(change)
                turn=np.array(((c,-si),(si,c)))
                for element in elements:
                    if ((layer(element)=='arm_carry' and symbol(element) in {'arm_lower','arm_lower_cuff','hand','swap_object'})
                        or layer(element)=='lantern_overlay'):
                        store(element,turn@basis(element),e+turn@(xy(element)-e))
                # Shorten only the longitudinal elbow-to-wrist span. Keep the
                # sleeve width, fist and object scale, and translate the whole
                # grasp with its lantern/follower socket as one rigid unit.
                forearm=turn@v
                axis=forearm/np.linalg.norm(forearm)
                shorten=np.eye(2)+(CARRY_FOREARM_SCALE-1)*np.outer(axis,axis)
                wrist_shift=(CARRY_FOREARM_SCALE-1)*forearm
                for element in elements:
                    if layer(element)=='arm_carry' and symbol(element) in {'arm_lower','arm_lower_cuff'}:
                        store(element,shorten@basis(element),e+shorten@(xy(element)-e))
                    elif ((layer(element)=='arm_carry' and symbol(element) in {'hand','swap_object'})
                          or layer(element)=='lantern_overlay'):
                        store(element,basis(element),xy(element)+wrist_shift)
    # Conservative bounds; these do not change the physical position or hitbox.
    x,y,w,h=frame['bbox'];mid=anchor+BODY_SCALE*(np.array((x,y))-anchor)
    frame['bbox']=[mid[0],mid[1],w*BODY_SCALE+24,h*BODY_SCALE+24]


def ground_planes():
    table=rig.frame_lookup(rig.native_build((ROOT/'anim/wili.zip').resolve()))
    idle=rig.anim_archive('player_idles.zip')
    result={}
    for clip in idle['anims']:
        if clip['name']!='idle_loop':continue
        bottoms=[]
        for e in clip['frames'][0]['elements']:
            if idle['names'][e['symbol']]!='foot':continue
            rec=rig.get_frame(table,e['symbol'],e['frame']);im=rec['image']
            yy,xx=np.where(np.asarray(im.getchannel('A'))>=128)
            pts=np.vstack(((xx+.5)*rec['w']/im.width+rec['x']-rec['w']/2,
                          (yy+.5)*rec['h']/im.height+rec['y']-rec['h']/2))
            bottoms.append(float((basis(e)[1]@pts).max()+xy(e)[1]))
        result[clip['facing']]=max(bottoms)
    return result


def stabilize_lunacy_face(frame,names,clip_name,facing):
    """Keep frontal lunacy eye placement inside Wili's bangs-and-mask skin opening.

    Vanilla DST's frontal lunacy clips shift the face bone -4.1 units up in
    idle_lunacy_loop and oscillate +3.0 right / +9.1 down in idle_inaction_lunacy.
    On Wili's anime headbase (where bangs and mask are baked tightly around the
    eyes), those shifts push the eyes onto her hair, hands, and mask.
    """
    if facing!=8 or clip_name not in LUNACY_FACE_CLIPS:return False
    elements=frame['elements']
    hb=next((e for e in elements if names[e['symbol']].lower()=='headbase'),None)
    fc=next((e for e in elements if names[e['symbol']].lower()=='face'),None)
    if hb is None or fc is None:return False
    Bh=basis(hb)
    if abs(np.linalg.det(Bh))<1e-7:return False
    loc=np.linalg.solve(Bh,xy(fc)-xy(hb))
    if clip_name=='idle_inaction_lunacy':
        dx=float(np.clip(0.20*(loc[0]-LUNACY_FACE_ANCHOR[0]),-0.6,0.6))
        dy=float(np.clip(0.15*(loc[1]-LUNACY_FACE_ANCHOR[1]),-0.6,1.2))
        target=np.array((LUNACY_FACE_ANCHOR[0]+dx,LUNACY_FACE_ANCHOR[1]+dy))
    else:
        target=LUNACY_FACE_ANCHOR
    store(fc,basis(fc),xy(hb)+Bh@target)
    return True


def export_clip_manifest(source_zip,out_lua=CLIPS_LUA):
    """Write the exact set of clip names present in wili_body_fit.zip for Lua bank fallback."""
    source_zip=Path(source_zip);out_lua=Path(out_lua)
    with ZipFile(source_zip) as z:raw=z.read('anim.bin')
    clip_names=sorted({row[1] for row in scan(raw)})
    lines=[
        '-- Auto-generated by art/tools/build_wili_body_fit.py from anim/wili_body_fit.zip.',
        '-- Exact set of animation clip names present in the wili_body_fit bank.',
        'return {',
    ]
    for name in clip_names:
        lines.append(f'    [{json.dumps(name)}] = true,')
    lines.append('}')
    lines.append('')
    out_lua.parent.mkdir(parents=True,exist_ok=True)
    out_lua.write_text('\n'.join(lines),encoding='utf8')
    return len(clip_names)


def build(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    root=rig.pipeline.hash_name('wilson');selected={};sources=[]
    for path in source_order():
        with ZipFile(path) as z:data=z.read('anim.bin')
        rows=[row for row in scan(data) if row[3]==root]
        sources.append({'path':str(path),'sha256':hashlib.sha256(data).hexdigest()})
        for row in rows:selected[row[1],row[2]]=(path,row[0])
    groups={}
    for key,(path,index) in selected.items():groups.setdefault(path,set()).add(index)
    names={};records=bytearray();num_frames=num_elements=num_events=num_anims=0
    planes=ground_planes();catalog=[];newroot=rig.pipeline.hash_name(BANK)
    for path,indices in groups.items():
        bank=rig.anim_archive(path.name,path.parent);names.update(bank['names'])
        for index,c in enumerate(bank['anims']):
            if index not in indices:continue
            original=hashlib.sha256(serialize([c],{})).hexdigest()
            face=c['facing'];plane=planes.get(face,planes.get(5) if face in (1,4) else planes[8])
            anchors=head_anchors(c['frames'],bank['names'])
            offsets=head_offsets(c['frames'],bank['names'])
            for f,head_at,head_offset in zip(c['frames'],anchors,offsets):
                transform(f,bank['names'],np.array((0.,plane)),c['name'] in REST_CLIPS,head_at,head_offset)
                stabilize_lunacy_face(f,bank['names'],c['name'],face)
                num_frames+=1;num_elements+=len(f['elements']);num_events+=len(f['events'])
            c['root']=newroot
            records.extend(serialize([c],{})[24:-4]);num_anims+=1
            catalog.append({'name':c['name'],'facing':face,'fps':c['fps'],'frames':len(c['frames']),
                            'source':path.name,'source_record_sha256':original})
    names[newroot]=BANK
    payload=struct.pack('<4s5I',b'ANIM',4,num_elements,num_frames,num_events,num_anims)+records+serialize([],names)[24:]
    (out/'anim.bin').write_bytes(payload)
    out_zip=out/(BANK+'.zip')
    with ZipFile(out_zip,'w',ZIP_DEFLATED) as z:z.writestr('anim.bin',payload)
    export_clip_manifest(out_zip)
    manifest={'bank':BANK,'body_factor':BODY_SCALE,'head_size_factor':1.,'weapon_size_factor':1.,
              'held_elbow_degrees':CARRY_ANGLE,'held_forearm_scale':CARRY_FOREARM_SCALE,
              'frontal_head_local_x_offset':FRONT_HEAD_OFFSET,
              'hat_local_y_offset':HAT_LOCAL_Y_OFFSET,
              'hat_front_local_x_offset':HAT_FRONT_LOCAL_X_OFFSET,
              'hat_back_local_x_offset':HAT_BACK_LOCAL_X_OFFSET,
              'lunacy_face_anchor':LUNACY_FACE_ANCHOR.tolist(),
              'lunacy_face_clips':sorted(LUNACY_FACE_CLIPS),
              'elbow_clips':sorted(REST_CLIPS),'ground_planes':planes,
              'clips':num_anims,'frames':num_frames,'elements':num_elements,'catalog':catalog,'sources':sources}
    (out/'build-report.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    print(BANK,num_anims,'clips',num_frames,'frames',len(payload),'bytes',flush=True)


def patch_hat_offset(source_zip,out_zip,offset_y=HAT_LOCAL_Y_OFFSET,offset_x=0.):
    """Apply worn swap_hat local-Y (frames 0-2) and/or frontal local-X (frame 0) offset directly to wili_body_fit.zip."""
    source_zip=Path(source_zip);out_zip=Path(out_zip)
    with ZipFile(source_zip) as z:raw=z.read('anim.bin')
    bank=rig.parse_anim(raw)
    names=bank['names']
    patched=0;patched_front_x=0;skipped_ground=0
    for clip in bank['anims']:
        for frame in clip['frames']:
            for e in frame['elements']:
                sym=names[e['symbol']].lower()
                if sym!='swap_hat':continue
                if e['frame'] in (0,1,2):
                    delta=hat_offset(e,sym,offset_y,offset_x,back_x=0.)
                    if np.any(delta!=0.):
                        store(e,basis(e),xy(e)+delta)
                        patched+=1
                        if e['frame']==0 and offset_x!=0.:
                            patched_front_x+=1
                else:
                    skipped_ground+=1
    payload=serialize(bank['anims'],names)
    out_zip.parent.mkdir(parents=True,exist_ok=True)
    tmp=out_zip.with_suffix(out_zip.suffix+'.tmp')
    with ZipFile(tmp,'w',ZIP_DEFLATED) as z:z.writestr('anim.bin',payload)
    tmp.replace(out_zip)
    return {
        'clips':len(bank['anims']),
        'frames':sum(len(c['frames']) for c in bank['anims']),
        'patched_swap_hat':patched,
        'patched_front_swap_hat_x':patched_front_x,
        'skipped_non_worn_swap_hat':skipped_ground,
        'anim_bin_bytes':len(payload),
        'anim_bin_sha256':hashlib.sha256(payload).hexdigest(),
        'zip_sha256':hashlib.sha256(out_zip.read_bytes()).hexdigest(),
    }


def patch_lunacy_face(source_zip,out_zip):
    """Stabilize frontal lunacy face anchors directly on an existing wili_body_fit.zip."""
    source_zip=Path(source_zip);out_zip=Path(out_zip)
    with ZipFile(source_zip) as z:raw=z.read('anim.bin')
    bank=rig.parse_anim(raw)
    names=bank['names']
    patched_frames=0;patched_clips=set()
    for clip in bank['anims']:
        for frame in clip['frames']:
            if stabilize_lunacy_face(frame,names,clip['name'],clip['facing']):
                patched_frames+=1
                patched_clips.add((clip['name'],clip['facing']))
    payload=serialize(bank['anims'],names)
    out_zip.parent.mkdir(parents=True,exist_ok=True)
    tmp=out_zip.with_suffix(out_zip.suffix+'.tmp')
    with ZipFile(tmp,'w',ZIP_DEFLATED) as z:z.writestr('anim.bin',payload)
    tmp.replace(out_zip)
    clip_count=export_clip_manifest(out_zip)
    return {
        'clips':len(bank['anims']),
        'unique_clip_names':clip_count,
        'patched_lunacy_clips':sorted(f'{n}:f{f}' for n,f in patched_clips),
        'patched_lunacy_frames':patched_frames,
        'anim_bin_bytes':len(payload),
        'anim_bin_sha256':hashlib.sha256(payload).hexdigest(),
        'zip_sha256':hashlib.sha256(out_zip.read_bytes()).hexdigest(),
    }


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,default=ROOT/'art/.work/body-scale-fit/build')
    parser.add_argument('--patch-hat-from',type=Path,default=None,
                        help='Patch an existing wili_body_fit.zip with --hat-offset / --hat-x-offset instead of rebuilding from DST.')
    parser.add_argument('--hat-offset',type=float,default=HAT_LOCAL_Y_OFFSET)
    parser.add_argument('--hat-x-offset',type=float,default=0.)
    parser.add_argument('--patch-lunacy-face-from',type=Path,default=None,
                        help='Stabilize frontal lunacy face placement on an existing wili_body_fit.zip.')
    parser.add_argument('--export-clips',type=Path,default=None,
                        help='Only export scripts/wili_body_fit_clips.lua from the specified zip.')
    args=parser.parse_args()
    if args.export_clips is not None:
        count=export_clip_manifest(args.export_clips)
        print(json.dumps({'clips_lua':str(CLIPS_LUA),'unique_clip_names':count},indent=2),flush=True)
    elif args.patch_lunacy_face_from is not None:
        target=args.out if args.out.suffix=='.zip' else args.out/(BANK+'.zip')
        report=patch_lunacy_face(args.patch_lunacy_face_from,target)
        print(json.dumps(report,indent=2),flush=True)
    elif args.patch_hat_from is not None:
        target=args.out if args.out.suffix=='.zip' else args.out/(BANK+'.zip')
        report=patch_hat_offset(args.patch_hat_from,target,args.hat_offset,args.hat_x_offset)
        print(json.dumps(report,indent=2),flush=True)
    else:
        build(args.out)
