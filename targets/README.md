# 靶场来源与构建说明

本目录保存实验 2A 使用的靶场二进制。除 `ret2shellcode_rwx` 与
`main_partial_relro_32` 外，均直接来自 CTF-wiki 的
[ctf-challenges](https://github.com/ctf-wiki/ctf-challenges) 仓库，仅用于
本地课程实验。

| 文件 | 来源（相对 ctf-challenges 仓库） | 说明 |
| --- | --- | --- |
| `ret2text` | `pwn/linux/user-mode/stackoverflow/ret2text/bamboofox-ret2text/ret2text` | 课堂 ret2text 例题 |
| `ret2shellcode` | `pwn/linux/user-mode/stackoverflow/ret2shellcode/ret2shellcode-example/ret2shellcode` | 原始数据段为 RW |
| `ret2shellcode_rwx` | 由 `ret2shellcode` 经 `tools/patch_rwx.py` 生成 | 仅把数据段 PT_LOAD 改为 RWE |
| `ret2syscall` | `pwn/linux/user-mode/stackoverflow/ret2syscall/bamboofox-ret2syscall/rop` | 静态链接 |
| `ret2libc1` | `pwn/linux/user-mode/stackoverflow/ret2libc/ret2libc1/ret2libc1` | Partial RELRO |
| `ret2libc2` | `pwn/linux/user-mode/stackoverflow/ret2libc/ret2libc2/ret2libc2` | 无 `/bin/sh` |
| `ret2libc3` | `pwn/linux/user-mode/stackoverflow/ret2libc/ret2libc3/ret2libc3` | 无 `system`/`/bin/sh` |
| `level5` | `pwn/linux/user-mode/stackoverflow/ret2__libc_csu_init/hitcon-level5/level5` | 中级 ret2csu，x86-64 |
| `main.c` | `pwn/linux/user-mode/stackoverflow/ret2dlresolve/2015-xdctf-pwn200/main.c` | 高级 ret2dlresolve 源码 |

## 为什么需要 `ret2shellcode_rwx`

`ret2shellcode` 的源码把 `gets` 读到的内容 `strncpy` 到 `.bss` 的 `buf2`
（`0x804a080`），随后返回。课堂幻灯片假设 `buf2` 所在页可执行。但当前
ctf-challenges 仓库中的二进制，其第二个 `PT_LOAD` 只有 `RW`：

```text
LOAD off 0x00000f08 vaddr 0x08049f08 ... flags rw-
```

在 Ubuntu 20.04 上直接运行会因 `buf2` 不可执行而崩溃。为复现课堂场景，
`tools/patch_rwx.py` 只把该 `PT_LOAD` 的 `p_flags` 加上 `PF_X`，生成
`ret2shellcode_rwx`。代码、数据、符号地址与布局完全不变。报告第 5 节
保留“原版失败 → 补丁 → 成功”的对照，并把这一差异作为实验环境分析的一部分。

## 重新下载与校验

```bash
./targets/fetch_targets.sh          # 需要网络，重新下载到 targets/
shasum -a 256 -c targets/SHA256SUMS # 校验
```

`main_partial_relro_32` 由 `targets/Makefile` 编译：

```bash
make -C targets main_partial_relro_32
```

固定参数：`-fno-stack-protector -fcf-protection=none -m32 -z relro -z lazy -no-pie`。
`-fcf-protection=none` 用于关闭 Ubuntu 20.04 gcc 默认的 CET 标记，得到与
ctf-wiki 教程一致的经典 i386 PLT 布局；exploit 仍会从 ELF 动态计算地址。
