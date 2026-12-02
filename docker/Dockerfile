# 实验 2A 靶场环境：Ubuntu 20.04 / glibc 2.31 / i386 多架构
# 在 Apple Silicon 上通过 Docker Desktop 的 amd64 模拟运行。
FROM ubuntu:20.04

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TERM=xterm-256color

RUN dpkg --add-architecture i386 \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        binutils \
        file \
        gcc-multilib \
        gdb \
        git \
        less \
        libc6:i386 \
        libc6-dbg:i386 \
        make \
        netcat-openbsd \
        patchelf \
        python3 \
        python3-pip \
        qemu-user \
        vim-tiny \
    && rm -rf /var/lib/apt/lists/*

# 固定版本，保证 exploit 与报告中的工具行为可复现。
RUN python3 -m pip install --no-cache-dir \
        pwntools==4.15.1 \
        ROPgadget==7.7

WORKDIR /lab

# 容器默认进入 bash；docker/run.sh 会挂载源码目录并覆盖工作目录。
CMD ["bash"]
