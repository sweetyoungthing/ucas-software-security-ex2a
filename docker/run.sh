#!/usr/bin/env bash
# 启动实验 2A 环境。用法：
#   ./docker/run.sh              # 进入容器 shell
#   ./docker/run.sh <command>    # 在容器内执行命令后退出
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${LAB2A_IMAGE:-lab2a:latest}"

if ! docker info >/dev/null 2>&1; then
    cat >&2 <<'EOF'
[!] Docker 未运行。
    macOS 请先执行：open -a Docker
    等待 Docker Desktop 启动完成后重新运行本脚本。
EOF
    exit 1
fi

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "[*] 未找到镜像 $IMAGE，开始构建（首次约 3-6 分钟）..."
    docker build --platform linux/amd64 -t "$IMAGE" "$SRC_DIR/docker"
fi

# --cap-add=SYS_PTRACE / seccomp=unconfined 为 gdb 与 qemu-user 留出余地；
# Apple Silicon 上的用户态模拟仍可能无法原生 ptrace，调试请优先用 tools/gdb_qemu.sh。
exec docker run --rm -it \
    --platform linux/amd64 \
    --cap-add=SYS_PTRACE \
    --ulimit core=0:0 \
    --security-opt seccomp=unconfined \
    -e TERM=xterm-256color \
    -e LANG=C.UTF-8 \
    -v "$SRC_DIR:/lab" \
    -w /lab \
    "$IMAGE" "$@"
