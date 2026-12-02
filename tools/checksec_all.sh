#!/usr/bin/env bash
# 采集所有靶场的 checksec 保护矩阵。
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

OUT="evidence/checksec"
mkdir -p "$OUT"

TARGETS=(
    targets/ret2text
    targets/ret2shellcode
    targets/ret2shellcode_rwx
    targets/ret2syscall
    targets/ret2libc1
    targets/ret2libc2
    targets/ret2libc3
    targets/level5
    targets/main_partial_relro_32
)

{
    echo "# checksec @ $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "# uname: $(uname -a)"
    echo
    for t in "${TARGETS[@]}"; do
        echo "===== $t ====="
        pwn checksec "$t" 2>&1 || true
        echo
    done
} | tee "$OUT/all.txt"

for t in "${TARGETS[@]}"; do
    name="$(basename "$t")"
    pwn checksec "$t" >"$OUT/$name.txt" 2>&1 || true
done

echo "[*] 写入 $OUT/"
