#!/usr/bin/env bash
# 采集报告所需的全部证据：保护矩阵、反汇编、gadgets、gdb 记录、运行日志、哈希。
# 在实验容器内、源码根目录执行：
#   ./tools/collect_evidence.sh
set -euo pipefail
ulimit -c 0 2>/dev/null || true
cd "$(dirname "${BASH_SOURCE[0]}")/.."

mkdir -p evidence/{checksec,disasm,gdb,runs}

echo "[*] checksec"
./tools/checksec_all.sh

echo "[*] ELF 头/段/节/动态信息"
for t in targets/ret2text targets/ret2shellcode targets/ret2shellcode_rwx \
         targets/ret2syscall targets/ret2libc1 targets/ret2libc2 targets/ret2libc3 \
         targets/level5 targets/main_partial_relro_32; do
    name="$(basename "$t")"
    {
        echo "===== $t ====="
        readelf -h "$t"
        echo
        readelf -l "$t"
        echo
        readelf -S "$t"
        echo
        readelf -d "$t" 2>/dev/null || true
        echo
        readelf -r "$t" 2>/dev/null || true
    } >"evidence/disasm/${name}_elf.txt" 2>&1 || true
done

echo "[*] 反汇编（小靶场全量，ret2syscall 只取关键区间）"
for t in targets/ret2text targets/ret2shellcode targets/ret2libc1 targets/ret2libc2 \
         targets/ret2libc3 targets/level5 targets/main_partial_relro_32; do
    name="$(basename "$t")"
    objdump -d -M intel "$t" >"evidence/disasm/${name}.txt" 2>&1 || true
done
objdump -d -M intel --start-address=0x8048e24 --stop-address=0x8048f00 \
    targets/ret2syscall >"evidence/disasm/ret2syscall_main.txt" 2>&1 || true

echo "[*] gadgets"
ROPgadget --binary targets/ret2syscall --only "pop|ret" 2>/dev/null \
    | grep -E "pop eax ; ret$|pop edx ; pop ecx ; pop ebx ; ret$" \
    >"evidence/disasm/ret2syscall_gadgets.txt" || true
ROPgadget --binary targets/ret2syscall --only "int" 2>/dev/null \
    | grep "int 0x80" >"evidence/disasm/ret2syscall_int.txt" || true
ROPgadget --binary targets/ret2syscall --string "/bin/sh" 2>/dev/null \
    >"evidence/disasm/ret2syscall_binsh.txt" || true
ROPgadget --binary targets/ret2libc2 --only "pop|ret" 2>/dev/null \
    | grep "pop ebx ; ret$" >"evidence/disasm/ret2libc2_pop_ebx.txt" || true
ROPgadget --binary targets/level5 --only "pop|ret" 2>/dev/null \
    | grep -E "pop rbx ; pop rbp ; pop r12 ; pop r13 ; pop r14 ; pop r15 ; ret$" \
    >"evidence/disasm/level5_csu.txt" || true

echo "[*] gdb（qemu gdbstub）"
chmod +x tools/gdb_qemu.sh
./tools/gdb_qemu.sh targets/ret2text 0x80486ae \
    >evidence/gdb/ret2text_offset.log 2>&1 || true
./tools/gdb_qemu.sh targets/ret2libc3 0x804868a \
    >evidence/gdb/ret2libc3_gets.log 2>&1 || true
./tools/gdb_qemu.sh targets/level5 0x40057f \
    >evidence/gdb/level5_frame.log 2>&1 || true

echo "[*] 运行全部 exploit"
python3 tools/run_all.py

echo "[*] 哈希"
{
    echo "# SHA-256 @ $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    shasum -a 256 targets/ret2* targets/level5 targets/main.c targets/main_partial_relro_32 \
        basic/*/exploit.py medium/*/exploit.py advanced/*/*.py \
        tools/*.py tools/*.sh
} >evidence/hashes.txt

echo "[*] 完成：evidence/checksec evidence/disasm evidence/gdb evidence/runs evidence/verify.json evidence/hashes.txt"
