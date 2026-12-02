# 实验 2A 源码：栈溢出与 ROP 利用

《软件与系统安全》实验 2A。完成课堂六种基本 ROP（ret2text、ret2shellcode、ret2syscall、ret2libc1/2/3），并额外完成中级 ret2csu 与高级 ret2dlresolve。

- 报告：`report/report.md`；构建后输出 `宋禹彤_202628015059017_ex2A_report.pdf/docx`。
- 靶场：`targets/`，来源与哈希见 `targets/README.md`、`targets/SHA256SUMS`。
- 证据：`evidence/`，包括 checksec、反汇编、gdb、运行日志、`verify.json`。
- 计划仓库：https://github.com/sweetyoungthing/ucas-software-security-ex2a （待发布）。

## 快速开始

```bash
./docker/run.sh                 # 进入 Ubuntu 20.04 / glibc 2.31 容器
make -C targets main_partial_relro_32
python3 tools/run_all.py        # 8 个案例自动验证
./tools/collect_evidence.sh     # 重新采集全部证据
```

单题交互：

```bash
cd basic/ret2text && python3 exploit.py
cd advanced/ret2dlresolve && python3 exploit.py
```

## 环境

macOS arm64 + Docker Desktop，`linux/amd64` 的 Ubuntu 20.04，glibc 2.31，gcc 9.4，pwntools 4.15.1，ROPgadget 7.7，gdb 9.2，qemu-user 4.2.1。Apple Silicon 上原生 gdb 无法 ptrace，调试请用 `tools/gdb_qemu.sh`。

## 目录

```text
docker/       Dockerfile 与 run.sh
targets/      靶场二进制、源码、Makefile、下载/哈希
basic/        六个基本 ROP 的 exploit.py
medium/       ret2csu
advanced/     ret2dlresolve
tools/        gdb_qemu.sh、patch_rwx.py、run_all.py、证据采集
evidence/     checksec/disasm/gdb/runs/verify.json/hashes.txt
report/       报告源文件、插图、构建脚本
```

## 说明

- `ret2shellcode` 原始数据段为 RW，课堂环境为 RWX；`tools/patch_rwx.py` 只改 `p_flags` 生成 `ret2shellcode_rwx`，报告第 5 节有对照。
- `ret2dlresolve` 的报告与脚本会在 bss 内搜索满足 `VERSYM` 条件的 `base`，不写死教程里的固定地址。
- 所有操作仅用于本机隔离实验，未对任何真实主机或网络服务发起攻击。
