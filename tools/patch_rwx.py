#!/usr/bin/env python3
"""把包含指定虚拟地址的 PT_LOAD 段标记为可执行（PF_X）。

背景：ctf-wiki/ctf-challenges 仓库里的 ret2shellcode 二进制，其数据段
（.bss 所在 PT_LOAD）只有 RW 权限；而课堂幻灯片和 ctf-wiki 教程默认
该段为 RWX。为了让 buf2 处的 shellcode 可执行，本脚本只修改该 PT_LOAD
的 p_flags，不改动任何代码、数据或地址。

用法：
    python3 tools/patch_rwx.py targets/ret2shellcode targets/ret2shellcode_rwx \
        --contains 0x804a080
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

PT_LOAD = 1
PF_X = 0x1
PF_W = 0x2
PF_R = 0x4


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def patch(input_path: Path, output_path: Path, contains: int) -> int:
    data = bytearray(input_path.read_bytes())
    if data[:4] != b"\x7fELF" or data[4] != 1:
        raise SystemExit(f"[!] {input_path} 不是 ELF32 文件")
    if data[5] != 1:
        raise SystemExit(f"[!] {input_path} 不是小端 ELF")

    e_phoff = struct.unpack_from("<I", data, 0x1C)[0]
    e_phentsize = struct.unpack_from("<H", data, 0x2A)[0]
    e_phnum = struct.unpack_from("<H", data, 0x2C)[0]

    target = None
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = (
            struct.unpack_from("<IIIIIIII", data, off)
        )
        if p_type != PT_LOAD:
            continue
        if p_vaddr <= contains < p_vaddr + p_memsz:
            target = (i, off, p_type, p_offset, p_vaddr, p_filesz, p_memsz, p_flags)
            break

    if target is None:
        raise SystemExit(f"[!] 没有 PT_LOAD 覆盖虚拟地址 {contains:#x}")

    i, off, p_type, p_offset, p_vaddr, p_filesz, p_memsz, p_flags = target
    print(
        f"[*] PT_LOAD[{i}]: vaddr={p_vaddr:#x} filesz={p_filesz:#x} "
        f"memsz={p_memsz:#x} flags={p_flags:#x} "
        f"({'R' if p_flags & PF_R else '-'}{'W' if p_flags & PF_W else '-'}"
        f"{'X' if p_flags & PF_X else '-'})"
    )
    if p_flags & PF_X:
        print("[*] 该段已经是可执行，无需修改")
    else:
        new_flags = p_flags | PF_X
        struct.pack_into("<I", data, off + 24, new_flags)
        print(f"[*] p_flags: {p_flags:#x} -> {new_flags:#x} (RWE)")

    output_path.write_bytes(data)
    print(f"[*] 输入 SHA-256: {_sha256(input_path.read_bytes())}")
    print(f"[*] 输出 SHA-256: {_sha256(bytes(data))}")
    print(f"[*] 已写入 {output_path}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument(
        "--contains",
        type=lambda s: int(s, 0),
        required=True,
        help="需要可执行的虚拟地址，如 0x804a080（buf2）",
    )
    args = ap.parse_args(argv)
    return patch(args.input, args.output, args.contains)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
