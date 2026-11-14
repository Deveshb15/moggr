"""Rewrites the libonnxruntime.so symbol version an ONNX Runtime JNI library asks for (VERS_1.28.0 -> VERS_1.28.2).

The app ships one libonnxruntime.so: sherpa-onnx's 1.28.2. onnxruntime-android's Java glue is only published as 1.28.0
and asks for VERS_1.28.0 symbols, so Android refuses to load it. Both speak ONNX Runtime C API 28, so the version
label is the only mismatch. Usage: python3 patch-ort-jni.py in.so out.so OLD NEW (OLD and NEW the same length).
"""
import struct, sys


def elf_hash(name: bytes) -> int:
    h = 0
    for c in name:
        h = ((h << 4) + c) & 0xFFFFFFFF
        g = h & 0xF0000000
        if g: h ^= g >> 24
        h &= ~g & 0xFFFFFFFF
    return h


def patch(data: bytearray, old: bytes, new: bytes) -> int:
    assert data[:5] == b"\x7fELF\x02" and data[5] == 1, "64-bit little-endian ELF only"
    assert len(old) == len(new)
    shoff, = struct.unpack_from("<Q", data, 0x28)
    shentsize, shnum = struct.unpack_from("<HH", data, 0x3A)
    sh = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    done = 0
    for _, typ, _, _, off, _, link, info, _, _ in sh:
        if typ != 0x6FFFFFFE: continue  # SHT_GNU_verneed
        stroff = sh[link][4]
        vn = off
        for _ in range(info):
            _, cnt, _, aux, nxt = struct.unpack_from("<HHIII", data, vn)
            a = vn + aux
            for _ in range(cnt):
                _, _, _, name, anext = struct.unpack_from("<IHHII", data, a)
                s = stroff + name
                if data[s:s + len(old) + 1] == old + b"\0":
                    data[s:s + len(new)] = new
                    struct.pack_into("<I", data, a, elf_hash(new))
                    done += 1
                a += anext
            vn += nxt
            if not nxt: break
    return done


if __name__ == "__main__":
    assert elf_hash(b"printf") == 0x077905A6  # known SysV ELF hash
    src, dst, old, new = sys.argv[1:5]
    data = bytearray(open(src, "rb").read())
    n = patch(data, old.encode(), new.encode())
    assert n == 1, f"expected one {old} requirement, found {n}"
    open(dst, "wb").write(data)
    print(f"{dst}: {old} -> {new}")
