#!/usr/bin/env bash
# 用 qemu-user 的 gdbstub 调试 i386/x86_64 靶场。
#
# 为什么不用原生 gdb：本实验在 Apple Silicon 的 Docker Desktop 里运行 amd64
# 容器，用户态模拟不支持 ptrace，gdb 直接 run/attach 会报
# "Couldn't get registers: Input/output error"。qemu-user 自带 gdbstub，
# 通过 TCP 连接即可正常断点、看寄存器和栈。
#
# 用法：
#   tools/gdb_qemu.sh targets/ret2text 0x80486ae
#   tools/gdb_qemu.sh targets/level5 0x40057f
#   GDB_INPUT=/tmp/in.bin tools/gdb_qemu.sh targets/ret2libc3 0x804868a
#
# 额外 gdb 命令可通过环境变量 GDB_COMMANDS 传入（分号分隔），例如：
#   GDB_COMMANDS='x/8wx $esp;info proc mappings' tools/gdb_qemu.sh ...
set -euo pipefail
ulimit -c 0 2>/dev/null || true

if [[ $# -lt 2 ]]; then
    echo "用法：$0 <binary> <breakpoint> [extra gdb args...]" >&2
    exit 2
fi

BIN="$1"
BP="$2"
shift 2
PORT="${GDB_PORT:-1234}"

if [[ ! -f "$BIN" ]]; then
    echo "[!] 找不到 $BIN" >&2
    exit 2
fi
chmod +x "$BIN" 2>/dev/null || true

CLASS="$(readelf -h "$BIN" | awk -F: '/Class:/{gsub(/ /,"",$2); print $2}')"
if [[ "$CLASS" == "ELF64" ]]; then
    QEMU="qemu-x86_64"
    REGS=("rbp" "rsp" "rip")
    SP="rsp"
else
    QEMU="qemu-i386"
    REGS=("ebp" "eax" "esp")
    SP="esp"
fi

GDB_OUT="$(mktemp)"
QEMU_OUT="$(mktemp)"
cleanup() {
    [[ -n "${QEMU_PID:-}" ]] && kill "$QEMU_PID" 2>/dev/null || true
    rm -f "$GDB_OUT" "$QEMU_OUT"
}
trap cleanup EXIT

# 启动 qemu gdbstub。GDB_INPUT 可用于给 read/gets 喂输入。
if [[ -n "${GDB_INPUT:-}" ]]; then
    "$QEMU" -g "$PORT" "$BIN" <"$GDB_INPUT" >"$QEMU_OUT" 2>&1 &
else
    "$QEMU" -g "$PORT" "$BIN" >"$QEMU_OUT" 2>&1 &
fi
QEMU_PID=$!

# 等 gdbstub 就绪。注意：不要用 /dev/tcp 探活，qemu 的 gdbstub 只接受
# 一个连接，探活会把真正的 gdb 挡在门外。固定短暂等待后直接连接。
sleep 0.5

GDB_CMD=(
    gdb -q -batch
    -ex "set pagination off"
    -ex "set confirm off"
    -ex "target remote 127.0.0.1:$PORT"
    -ex "break *$BP"
    -ex "continue"
    -ex "info registers ${REGS[*]}"
    -ex "x/8wx \$${SP}"
    -ex "bt"
)
if [[ -n "${GDB_COMMANDS:-}" ]]; then
    IFS=';' read -r -a __cmds <<<"$GDB_COMMANDS"
    for c in "${__cmds[@]}"; do
        GDB_CMD+=(-ex "$c")
    done
fi
GDB_CMD+=(-ex "detach")

"${GDB_CMD[@]}" "$BIN" "$@" 2>&1 | tee "$GDB_OUT"
