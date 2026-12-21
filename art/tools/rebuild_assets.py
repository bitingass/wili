"""Recompile editable art into a separate output folder; never install implicitly."""
from pathlib import Path
import argparse
import json
import shutil
import zipfile
import dst_art_pipeline as codec
from build_blink_afterimage import build_archive as build_blink_afterimage
from build_eclipse_shiv import build_archive as build_eclipse_shiv
from build_eclipse_hit_fx import build_archive as build_eclipse_hit_fx

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'art/source'

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=ROOT/'art/.work/rebuilt')
    parser.add_argument('--verify-runtime', action='store_true')
    args = parser.parse_args()
    output = args.out.resolve()
    if output == ROOT:
        raise ValueError('Choose a separate output folder; review before replacing runtime assets')
    manifest = json.loads((SOURCE/'manifest.json').read_text(encoding='utf-8'))
    checked = []
    for record in manifest['animation_builds']:
        folder = SOURCE / record['source']
        destination = output / record['archive']
        if 'source_archive' in record:
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(SOURCE/record['source_archive'],destination)
        else:
            codec.pack_archive(folder/'build.json', folder/'sprites', destination)
        if args.verify_runtime:
            with zipfile.ZipFile(destination) as compiled, zipfile.ZipFile(ROOT/record['archive']) as runtime:
                assert set(compiled.namelist()) == set(runtime.namelist()), record['archive']
                for name in runtime.namelist():
                    assert compiled.read(name) == runtime.read(name), (record['archive'], name)
        checked.append(record['archive'])
    for record in manifest.get('animation_only_archives', []):
        clip = (SOURCE / record['source']).read_bytes()
        destination = output / record['archive']
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('anim.bin', clip)
        if args.verify_runtime:
            with zipfile.ZipFile(ROOT / record['archive']) as runtime:
                assert runtime.namelist() == ['anim.bin'] and runtime.read('anim.bin') == clip, record['archive']
        checked.append(record['archive'])
    blink = manifest['blink_afterimage']['archive']
    if 'source_archive' in manifest['blink_afterimage']:
        (output/blink).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(SOURCE/manifest['blink_afterimage']['source_archive'],output/blink)
    else:
        build_blink_afterimage(output / blink)
    if args.verify_runtime:
        assert (output / blink).read_bytes() == (ROOT / blink).read_bytes(), blink
    checked.append(blink)
    shiv = manifest['eclipse_shiv']['archive']
    build_eclipse_shiv(output / shiv, variant='base')
    if args.verify_runtime:
        assert (output / shiv).read_bytes() == (ROOT / shiv).read_bytes(), shiv
    checked.append(shiv)
    if 'eclipse_shiv_awakened' in manifest:
        shiv_awk = manifest['eclipse_shiv_awakened']['archive']
        build_eclipse_shiv(output / shiv_awk, variant='awakened')
        if args.verify_runtime:
            assert (output / shiv_awk).read_bytes() == (ROOT / shiv_awk).read_bytes(), shiv_awk
        checked.append(shiv_awk)
    if 'eclipse_hit_fx' in manifest:
        hit_fx = manifest['eclipse_hit_fx']['archive']
        build_eclipse_hit_fx(output / hit_fx)
        if args.verify_runtime:
            assert (output / hit_fx).read_bytes() == (ROOT / hit_fx).read_bytes(), hit_fx
        checked.append(hit_fx)
    if 'body_fit' in manifest:
        from build_wili_body_fit import build as build_body_fit
        body_record=manifest['body_fit']
        generated=output/'body-fit-intermediate'
        build_body_fit(generated)
        destination=output/body_record['archive']
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(generated/destination.name,destination)
        if args.verify_runtime:
            with zipfile.ZipFile(destination) as built,zipfile.ZipFile(ROOT/body_record['archive']) as existing:
                assert built.read('anim.bin')==existing.read('anim.bin'),body_record['archive']
        checked.append(body_record['archive'])
    if 'eye_anim' in manifest:
        from build_wili_eye_anim import build_archive as build_eye_anim
        eye_archive = manifest['eye_anim']['archive']
        build_eye_anim(output / eye_archive)
        if args.verify_runtime:
            assert (output / eye_archive).read_bytes() == (ROOT / eye_archive).read_bytes(), eye_archive
        checked.append(eye_archive)
    for record in manifest['ui_textures']:
        destination = output / record['target']
        codec.encode_tex(SOURCE/record['source'], destination, record['format'])
        atlas = Path(record['target']).with_suffix('.xml')
        shutil.copy2(ROOT/atlas, output/atlas)
        if args.verify_runtime:
            assert destination.read_bytes() == (ROOT/record['target']).read_bytes(), record['target']
        checked.append(record['target'])
    print(json.dumps({'output':str(output),'rebuilt_art_resources':len(checked),
        'runtime_content_identical':True if args.verify_runtime else None},indent=2))

if __name__ == '__main__':
    main()
