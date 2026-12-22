"""Portable PNG -> OpenGL KTEX BC3 encoder (Pillow with DDS/DXT5 support).

Usage:
    python art/tools/encode_ktex.py --input atlas.png --out atlas.tex
    python art/tools/encode_ktex.py --self-test

``encode_tex(png, output, texture_format="bc3")`` has the existing pipeline's
signature; importing this module does not change that pipeline. Compression is
lossy and is NOT byte-identical to Klei's Squish/FreeImage implementation.

Format evidence:
* Current runtime KTEX files use the post-caves 4/5/4/5/2-bit header layout,
  all-one flag/reserved bits, OpenGL=0, BC3=2, and 2D=1. For example the 12-level
  2048x2048 character atlas has flags 0xfffd8220 and first pitch 8192.
* Klei's original source confirms BC3=Dxt5, ceil(width/4)*16 pitch, vertical
  flipping for OpenGL, round(rgb*alpha/255), and halving mip dimensions to 1.
  https://github.com/kleientertainment/ds_mod_tools/blob/master/src/lib/texturelib/converters/PixelFormatConverter.cpp
  https://github.com/kleientertainment/ds_mod_tools/blob/master/src/lib/texturelib/converters/TextureOpenGL.cpp
  https://github.com/kleientertainment/ds_mod_tools/blob/master/src/lib/texturelib/InputImage.cpp
  https://github.com/kleientertainment/ds_mod_tools/blob/master/src/app/textureconverter/main.cpp
  Its public repository omits renderlib/BaseTexture.h, so the full header layout
  is checked against this project's existing files/decoder rather than claimed
  to be present in that public source.

Like Klei's converter, each mip is resized from the original straight-alpha
image, then premultiplied and flipped. Channels are resized independently to
avoid Pillow silently premultiplying RGBA during resize. Pillow's Lanczos and
BC3 encoder can differ from FreeImage/Squish; the container layout is identical.
"""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
import struct
import tempfile

from PIL import Image


HEADER = struct.Struct("<4sI")
MIP_HEADER = struct.Struct("<HHHI")
MIP_COUNT_MASK = 31 << 13
COMPRESSION_MASK = 31 << 4
# Preserve the two flags and twelve reserved bits found in current game assets.
COMMON_FLAGS = 0xFFFC0000 | (1 << 9)
BASE_FLAGS = COMMON_FLAGS | (2 << 4)
FORMAT_TO_COMP = {
    "bc3": 2,
    "dxt5": 2,
    "argb": 4,
    "rgba": 4,
}


def _normalize_format(texture_format: str) -> int:
    key = texture_format.lower()
    if key not in FORMAT_TO_COMP:
        raise ValueError(f"Unsupported KTEX texture format: {texture_format!r}")
    return FORMAT_TO_COMP[key]


def _mip_pitch_size(width: int, height: int, compression: int) -> tuple[int, int]:
    if compression == 2:
        pitch = ((width + 3) // 4) * 16
        return pitch, pitch * ((height + 3) // 4)
    if compression == 4:
        pitch = width * 4
        return pitch, pitch * height
    raise ValueError(f"Unsupported KTEX compression id: {compression}")


def mip_sizes(width: int, height: int, compression: int = 2):
    """Yield the complete mip chain through 1x1."""
    if not (1 <= width <= 65535 and 1 <= height <= 65535):
        raise ValueError("KTEX width and height must fit nonzero uint16 fields")
    pitch, _ = _mip_pitch_size(width, height, compression)
    if pitch > 65535:
        raise ValueError("KTEX row pitch exceeds uint16 field")
    while True:
        yield width, height
        if (width, height) == (1, 1):
            break
        width, height = max(1, width // 2), max(1, height // 2)


def tex_info(data: bytes) -> dict:
    """Strictly validate this encoder's KTEX layout (BC3 or RGBA), including all mip payloads."""
    if len(data) < HEADER.size:
        raise ValueError("Truncated KTEX header")
    magic, flags = HEADER.unpack_from(data)
    compression = (flags >> 4) & 31
    if magic != b"KTEX" or compression not in (2, 4) or (flags & ~(MIP_COUNT_MASK | COMPRESSION_MASK)) != COMMON_FLAGS:
        raise ValueError("Expected current OpenGL/2D BC3 or RGBA KTEX header")
    count = (flags >> 13) & 31
    offset = HEADER.size + count * MIP_HEADER.size
    if not count or len(data) < offset:
        raise ValueError("Missing or truncated mip descriptors")
    mips = [MIP_HEADER.unpack_from(data, HEADER.size + i * MIP_HEADER.size)
            for i in range(count)]
    expected_sizes = list(mip_sizes(*mips[0][:2], compression=compression))
    if [m[:2] for m in mips] != expected_sizes:
        raise ValueError("Expected a complete, ordered mip chain through 1x1")
    for width, height, pitch, size in mips:
        expected_pitch, expected_size = _mip_pitch_size(width, height, compression)
        if pitch != expected_pitch or size != expected_size:
            raise ValueError("Incorrect KTEX mip pitch or payload size")
    if offset + sum(m[3] for m in mips) != len(data):
        raise ValueError("KTEX payload is truncated or has trailing bytes")
    return {"flags": flags, "compression": compression, "mips": mips}


def _bc3_payload(image: Image.Image) -> bytes:
    buffer = BytesIO()
    try:
        image.save(buffer, format="DDS", pixel_format="DXT5")
    except (OSError, ValueError) as error:
        raise RuntimeError("Pillow with DDS/DXT5 encoding support is required") from error
    dds = buffer.getvalue()
    # DXT5 uses the classic 128-byte DDS header, without a DX10 extension.
    if (len(dds) < 128 or dds[:4] != b"DDS "
            or struct.unpack_from("<I", dds, 4)[0] != 124
            or dds[84:88] != b"DXT5"):
        raise RuntimeError("Pillow did not produce a classic DXT5 DDS")
    height, width = struct.unpack_from("<II", dds, 12)
    expected_size = ((width + 3) // 4) * ((height + 3) // 4) * 16
    if (width, height) != image.size or len(dds) != 128 + expected_size:
        raise RuntimeError("Unexpected DXT5 dimensions or block payload length")
    return dds[128:]


def _rgba_payload(image: Image.Image) -> bytes:
    return image.convert("RGBA").tobytes()


def encode_image(image: Image.Image, texture_format: str = "bc3") -> bytes:
    """Encode straight-alpha artwork into KTEX (BC3/DXT5 or lossless uncompressed ARGB/RGBA)."""
    compression = _normalize_format(texture_format)
    sizes = list(mip_sizes(*image.size, compression=compression))
    original = image.convert("RGBA")
    # Premultiply once at full resolution before generating mips so transparent
    # neighbors do not double-darken fine bright particles/edges at mip levels >= 1.
    base_premul = Image.frombytes("RGBA", original.size, original.convert("RGBa").tobytes())
    premul_channels = base_premul.split()
    descriptors, payloads = [], []
    for size in sizes:
        if size == original.size:
            premultiplied = base_premul
        else:
            r, g, b, a = [channel.resize(size, Image.Resampling.LANCZOS) for channel in premul_channels]
            # Clamp Lanczos overshoot so premultiplied RGB never exceeds alpha.
            from PIL import ImageChops
            r = ImageChops.darker(r, a)
            g = ImageChops.darker(g, a)
            b = ImageChops.darker(b, a)
            premultiplied = Image.merge("RGBA", (r, g, b, a))
        flipped = premultiplied.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        payload = _bc3_payload(flipped) if compression == 2 else _rgba_payload(flipped)
        pitch, _ = _mip_pitch_size(size[0], size[1], compression)
        descriptors.append(MIP_HEADER.pack(*size, pitch, len(payload)))
        payloads.append(payload)
    flags = COMMON_FLAGS | (compression << 4) | (len(sizes) << 13)
    data = HEADER.pack(b"KTEX", flags) + b"".join(descriptors) + b"".join(payloads)
    tex_info(data)
    return data


def encode_tex(png, output, texture_format="bc3"):
    """Drop-in explicit callable for BC3 or lossless ARGB/RGBA KTEX conversion."""
    _normalize_format(texture_format)
    source, destination = Path(png), Path(output)
    if source.resolve() == destination.resolve():
        raise ValueError("Input and output must be different files")
    with Image.open(source) as image:
        data = encode_image(image, texture_format=texture_format)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return tex_info(data)


def decode_mip(data: bytes, level: int = 0, *, unpremultiply: bool = True):
    """Decode one mip with Pillow, returning top-down pixels for inspection."""
    info = tex_info(data)
    mips = info["mips"]
    if not 0 <= level < len(mips):
        raise ValueError("Mip level is outside the chain")
    width, height, _, size = mips[level]
    offset = HEADER.size + MIP_HEADER.size * len(mips) + sum(m[3] for m in mips[:level])
    raw = data[offset:offset + size]
    if info["compression"] == 2:
        image = Image.frombytes("RGBA", (width, height), raw, "bcn", (3,))
    else:
        image = Image.frombytes("RGBA", (width, height), raw)
    image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if unpremultiply:
        image = Image.frombytes("RGBa", image.size, image.tobytes()).convert("RGBA")
    return image


def self_test() -> dict:
    """Exercise header, transparency, orientation, small/NPOT mips, lossless RGBA, and file I/O."""
    image = Image.new("RGBA", (16, 16))
    swatches = [(255, 0, 0, 255), (0, 255, 0, 128),
                (0, 0, 255, 0), (255, 255, 0, 255)]
    for color, box in zip(swatches, [(0, 0, 8, 8), (8, 0, 16, 8),
                                      (0, 8, 8, 16), (8, 8, 16, 16)]):
        image.paste(color, box)
    data = encode_image(image, "bc3")
    info = tex_info(data)
    # Literal expected header, independent of the writer's shifts/constants.
    assert data[:8] == bytes.fromhex("4b54455820a2fcff")
    assert info["mips"] == [(16, 16, 64, 256), (8, 8, 32, 64),
                            (4, 4, 16, 16), (2, 2, 16, 16), (1, 1, 16, 16)]
    raw = decode_mip(data, unpremultiply=False)
    expected = [(255, 0, 0, 255), (0, 128, 0, 128),
                (0, 0, 0, 0), (255, 255, 0, 255)]
    for xy, color in zip([(2, 2), (10, 2), (2, 10), (10, 10)], expected):
        assert max(abs(a - b) for a, b in zip(raw.getpixel(xy), color)) <= 4
    restored = decode_mip(data)
    assert restored.getpixel((10, 2))[1] >= 250  # no double premultiplication
    assert encode_image(image, "bc3") == data

    # Lossless uncompressed ARGB/RGBA round-trip (comp=4)
    rgba_data = encode_image(image, "argb")
    rgba_info = tex_info(rgba_data)
    assert rgba_info["compression"] == 4
    assert rgba_data[:8] == bytes.fromhex("4b54455840a2fcff")
    assert rgba_info["mips"] == [(16, 16, 64, 1024), (8, 8, 32, 256),
                                 (4, 4, 16, 64), (2, 2, 8, 16), (1, 1, 4, 4)]
    rgba_raw = decode_mip(rgba_data, unpremultiply=False)
    for xy, color in zip([(2, 2), (10, 2), (2, 10), (10, 10)], expected):
        assert rgba_raw.getpixel(xy) == color
    # Verify 128x128 ARGB header matches Klei's images/modicon.tex (0xfffd0240)
    modicon_like = encode_image(Image.new("RGBA", (128, 128), (12, 34, 56, 255)), "argb")
    assert tex_info(modicon_like)["flags"] == 0xFFFD0240

    tested_sizes = [(1, 1), (2, 2), (3, 5), (7, 9), (1, 16), (16, 1), (32, 8)]
    for fmt in ("bc3", "argb"):
        for size in tested_sizes:
            candidate = encode_image(Image.new("RGBA", size, (64, 128, 192, 128)), fmt)
            mip_info = tex_info(candidate)["mips"]
            for index, mip in enumerate(mip_info):
                assert decode_mip(candidate, index).size == mip[:2]
            assert mip_info[-1][:2] == (1, 1)
    for invalid in [data[:7], data[:-1], data + b"\0"]:
        try:
            tex_info(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("Malformed KTEX was accepted")
    with tempfile.TemporaryDirectory(prefix="wili_ktex_test_") as temp:
        source, output = Path(temp) / "input.png", Path(temp) / "output.tex"
        image.save(source)
        assert encode_tex(source, output, "bc3") == info
        assert output.read_bytes() == data
        assert encode_tex(source, output, "argb") == rgba_info
        assert output.read_bytes() == rgba_data
    return {"passed": True, "swatch_size": image.size, "mips": len(info["mips"]),
            "additional_sizes": tested_sizes, "checked": ["header", "pitch", "mip chain",
            "BC3 decode", "lossless RGBA/ARGB", "vertical orientation", "premultiplied alpha",
            "determinism", "truncated input rejection", "file round trip"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--format", choices=["bc3", "dxt5", "argb", "rgba"], default="bc3")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        if args.input or args.out:
            parser.error("Use --self-test separately from --input/--out")
        result = self_test()
    else:
        if args.input is None or args.out is None:
            parser.error("Both --input and --out are required")
        result = encode_tex(args.input, args.out, args.format)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
