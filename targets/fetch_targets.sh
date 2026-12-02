#!/usr/bin/env bash
# 重新下载 ctf-wiki/ctf-challenges 中的靶场（用于复现/校验）。
# 已存在的二进制不会被覆盖，除非传入 --force。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="https://raw.githubusercontent.com/ctf-wiki/ctf-challenges/master/pwn/linux/user-mode/stackoverflow"
FORCE=0
[[ "${1:-}" == "--force" ]] && FORCE=1

fetch() {
    local rel="$1" out="$2"
    if [[ -f "$HERE/$out" && "$FORCE" != "1" ]]; then
        echo "[=] 已存在：$out"
        return
    fi
    echo "[*] 下载 $rel -> $out"
    curl -fsSL "$BASE/$rel" -o "$HERE/$out"
}

fetch "ret2text/bamboofox-ret2text/ret2text"                     "ret2text"
fetch "ret2text/bamboofox-ret2text/ret2text.c"                   "ret2text.c"
fetch "ret2shellcode/ret2shellcode-example/ret2shellcode"        "ret2shellcode"
fetch "ret2shellcode/ret2shellcode-example/ret2shellcode.c"      "ret2shellcode.c"
fetch "ret2syscall/bamboofox-ret2syscall/rop"                    "ret2syscall"
fetch "ret2syscall/bamboofox-ret2syscall/rop.c"                  "ret2syscall.c"
fetch "ret2libc/ret2libc1/ret2libc1"                             "ret2libc1"
fetch "ret2libc/ret2libc1/ret2libc1.c"                           "ret2libc1.c"
fetch "ret2libc/ret2libc2/ret2libc2"                             "ret2libc2"
fetch "ret2libc/ret2libc2/ret2libc.c"                            "ret2libc2.c"
fetch "ret2libc/ret2libc3/ret2libc3"                             "ret2libc3"
fetch "ret2libc/ret2libc3/ret2libcGOT.c"                         "ret2libc3.c"
fetch "ret2__libc_csu_init/hitcon-level5/level5"                 "level5"
fetch "ret2__libc_csu_init/hitcon-level5/level5.c"               "level5.c"
fetch "ret2dlresolve/2015-xdctf-pwn200/main.c"                   "main.c"

chmod +x "$HERE"/ret2text "$HERE"/ret2shellcode "$HERE"/ret2syscall \
         "$HERE"/ret2libc1 "$HERE"/ret2libc2 "$HERE"/ret2libc3 "$HERE"/level5 2>/dev/null || true

# 重新生成 RWX 版本
python3 "$HERE/../tools/patch_rwx.py" "$HERE/ret2shellcode" "$HERE/ret2shellcode_rwx" \
    --contains 0x804a080

echo "[*] 完成。校验："
( cd "$HERE" && shasum -a 256 -c SHA256SUMS ) || true
