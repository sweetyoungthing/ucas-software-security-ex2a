#!/usr/bin/env python3
"""生成实验 2A 报告插图（中文、200 DPI、A4 宽度）。

在 macOS 上运行：
    python3 report/figures/make_figures.py
输出：report/figures/*.png
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parent

# ---- 字体 -----------------------------------------------------------------
# 注册 macOS 用户字体目录里的仿宋；matplotlib 默认不会扫描 ~/Library/Fonts。
_HOME = Path.home()
for _font in [
    _HOME / "Library/Fonts/仿宋GB2312.ttf",
    _HOME / "Library/Fonts/FangZhengFangSong-GBK-1.ttf",
]:
    if _font.exists():
        fm.fontManager.addfont(str(_font))


def _find_cn() -> str:
    for _name in ["FangSong_GB2312", "FZFangSong-Z02", "Songti SC"]:
        try:
            return fm.findfont(_name, fallback_to_default=False)
        except Exception:
            continue
    return "/System/Library/Fonts/Supplemental/Songti.ttc"


CN_PATH = _find_cn()
MONO_PATH = "/System/Library/Fonts/Menlo.ttc"
CN = fm.FontProperties(fname=CN_PATH) if Path(CN_PATH).exists() else fm.FontProperties(family="serif")
MONO = fm.FontProperties(fname=MONO_PATH) if Path(MONO_PATH).exists() else fm.FontProperties(family="monospace")

# ---- 配色 -----------------------------------------------------------------
BLUE = "#cfe2f3"
GREEN = "#d9ead3"
ORANGE = "#fce5cd"
RED = "#f4cccc"
TEAL = "#d0e0e3"
YELLOW = "#fff2cc"
PURPLE = "#d9d2e9"
GREY = "#efefef"
DARK = "#1f3864"
MUTED = "#555555"


def canvas(w: float, h: float):
    fig, ax = plt.subplots(figsize=(w, h), dpi=200)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    fig.patch.set_facecolor("white")
    return fig, ax


def box(
    ax,
    x: float,
    y: float,
    w: float,
    h: float,
    label: str,
    fc: str = BLUE,
    font=CN,
    fs: float = 9,
    ec: str = "#444444",
    tc: str = "#111111",
    lw: float = 0.9,
):
    ax.add_patch(
        FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.25,rounding_size=0.7",
            facecolor=fc,
            edgecolor=ec,
            linewidth=lw,
        )
    )
    ax.text(
        x + w / 2,
        y + h / 2,
        label,
        ha="center",
        va="center",
        fontproperties=font,
        fontsize=fs,
        color=tc,
        linespacing=1.2,
    )


def row(ax, y: float, items, x0: float = 3, gap: float = 1.2, h: float = 12, fs: float = 9):
    """items: [(label, width, color, font_or_None, fontsize_or_None)]"""
    x = x0
    boxes = []
    for it in items:
        label, w, color = it[0], it[1], it[2]
        font = it[3] if len(it) > 3 and it[3] is not None else CN
        size = it[4] if len(it) > 4 and it[4] is not None else fs
        box(ax, x, y, w, h, label, color, font, size)
        boxes.append((x, x + w))
        x += w + gap
    return boxes


def arrow(ax, x1, y1, x2, y2, text: str | None = None, color: str = MUTED, fs: float = 8.5):
    ax.add_patch(
        FancyArrowPatch(
            (x1, y1),
            (x2, y2),
            arrowstyle="-|>",
            mutation_scale=10,
            linewidth=1.0,
            color=color,
        )
    )
    if text:
        ax.text(
            (x1 + x2) / 2,
            (y1 + y2) / 2 + 1.5,
            text,
            ha="center",
            va="bottom",
            fontproperties=CN,
            fontsize=fs,
            color=color,
        )


def note(ax, x, y, text, fs=8.5, color=DARK, ha="left", va="center", font=CN):
    ax.text(x, y, text, ha=ha, va=va, fontproperties=font, fontsize=fs, color=color)


def save(fig, name: str):
    path = OUT / name
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", path)


# ---------------------------------------------------------------------------
# 图 1：栈帧与通用 payload
# ---------------------------------------------------------------------------
def fig01():
    fig, ax = canvas(9.2, 5.4)
    note(ax, 2, 95, "（a）正常 cdecl 栈帧：低地址 → 高地址", 10, DARK)
    row(
        ax,
        62,
        [
            ("调用者栈帧", 14, GREY, CN, 8.5),
            ("参数 arg_n … arg_1", 22, YELLOW, CN, 8.5),
            ("返回地址", 16, RED, CN, 8.5),
            ("saved ebp", 16, ORANGE, CN, 8.5),
            ("局部变量 / buffer", 22, BLUE, CN, 8.5),
        ],
        x0=2,
        gap=1.0,
        h=14,
    )
    arrow(ax, 2, 55, 97, 55, "低地址 → 高地址", fs=8)
    note(ax, 2, 46, "ebp 指向 saved ebp；esp 指向 buffer 低端；函数返回时从返回地址取指。", 8.5, MUTED)

    note(ax, 2, 38, "（b）溢出后的 payload 布局", 10, DARK)
    row(
        ax,
        16,
        [
            ("buffer 100 B", 20, BLUE, MONO, 8.5),
            ("padding 12 B", 16, GREEN, MONO, 8.5),
            ("saved ebp 4 B", 16, ORANGE, MONO, 8.5),
            ("ret 4 B", 14, RED, MONO, 8.5),
            ("arg_1 / next gadget", 24, YELLOW, CN, 8.5),
        ],
        x0=2,
        gap=1.0,
        h=14,
    )
    arrow(ax, 2, 9, 98, 9, "覆盖方向：低地址 → 高地址", fs=8)
    note(ax, 2, 2, "偏移 112 = buffer(100) + padding(12)；再写 4 字节 saved ebp，最后 4 字节覆盖返回地址。", 8.5, MUTED)
    save(fig, "fig01_stack_payload.png")


# ---------------------------------------------------------------------------
# 图 2：ret2text
# ---------------------------------------------------------------------------
def fig02():
    fig, ax = canvas(9.2, 2.9)
    note(ax, 2, 92, "ret2text：把 main 的返回地址改成 secure() 内 system(\"/bin/sh\") 的指令地址", 9.5, DARK)
    row(
        ax,
        60,
        [
            ("A × 112", 28, BLUE, MONO, 9),
            ("ret = 0x0804863a", 30, RED, MONO, 9),
            ("调用 system@plt", 26, TEAL, CN, 9),
        ],
        x0=5,
        gap=1.5,
        h=16,
    )
    arrow(ax, 5, 52, 96, 52, "低地址 → 高地址", fs=8)
    note(ax, 3, 34, "0x0804863a 是 secure()+0x3d：执行 movl $0x8048763,(%esp)，跳过 scanf/比较，直接进入 system。", 8.3, MUTED)
    note(ax, 3, 22, "checksec 仅 NX；No PIE 使 0x0804863a 固定可用；/bin/sh 字符串在 0x08048763。", 8.3, MUTED)
    note(ax, 3, 10, "payload 长度 116 字节，gets 不限制长度，saved ebp 被 4 字节覆盖。", 8.3, MUTED)
    save(fig, "fig02_ret2text.png")


# ---------------------------------------------------------------------------
# 图 3：ret2shellcode
# ---------------------------------------------------------------------------
def fig03():
    fig, ax = canvas(9.2, 4.4)
    note(ax, 2, 95, "（a）payload：shellcode 写入 buf2，返回地址指向 buf2", 10, DARK)
    row(
        ax,
        74,
        [
            ("shellcode\n44 B", 18, PURPLE, MONO, 8.5),
            ("A 填充到 112 B", 26, GREEN, CN, 8.5),
            ("ret = buf2\n0x0804a080", 20, RED, MONO, 8.5),
        ],
        x0=4,
        gap=1.5,
        h=14,
    )
    note(ax, 4, 66, "gets(buf) 读入 → strncpy(buf2, buf, 100) 复制前 100 字节 → main 返回时跳到 buf2。", 8.5, MUTED)

    note(ax, 2, 56, "（b）关键差异：数据段权限", 10, DARK)
    box(ax, 4, 34, 42, 14, "原始 ret2shellcode\nPT_LOAD flags = RW\n→ buf2 取指 SIGSEGV", RED, CN, 8.5)
    box(ax, 54, 34, 42, 14, "patch_rwx.py 后\nPT_LOAD flags = RWE\n→ shellcode 可执行", GREEN, CN, 8.5)
    arrow(ax, 46.5, 41, 53.5, 41, None, fs=8)
    note(ax, 48.5, 29, "只改 p_flags", 8.2, MUTED, ha="center")
    note(ax, 4, 22, "补丁不改变代码、数据、符号和地址；报告同时保留“原版失败 → 补丁 → 成功”的对照。", 8.5, MUTED)
    note(ax, 4, 10, "对应课堂 PPT 第 26-30 页；checksec 的 RWX 来自可执行段/GNU_STACK。", 8.5, MUTED)
    save(fig, "fig03_ret2shellcode.png")


# ---------------------------------------------------------------------------
# 图 4：ret2syscall
# ---------------------------------------------------------------------------
def fig04():
    fig, ax = canvas(9.2, 3.5)
    note(ax, 2, 92, "ret2syscall：用 gadgets 构造 execve(\"/bin/sh\", NULL, NULL)", 9.5, DARK)
    row(
        ax,
        62,
        [
            ("A × 112", 15, BLUE, MONO, 8.5),
            ("pop eax; ret\n0x080bb196", 16, TEAL, MONO, 8),
            ("0xb", 8, YELLOW, MONO, 9),
            ("pop edx; pop ecx;\npop ebx; ret\n0x0806eb90", 22, TEAL, MONO, 7.6),
            ("0, 0,\n/bin/sh", 15, YELLOW, MONO, 8),
            ("int 0x80\n0x08049421", 14, RED, MONO, 8),
        ],
        x0=1.5,
        gap=0.8,
        h=18,
    )
    arrow(ax, 2.5, 53, 97, 53, "低地址 → 高地址", fs=8)
    # registers
    note(ax, 3, 38, "执行 int 0x80 前的寄存器：", 9, DARK)
    for i, (reg, val) in enumerate(
        [("eax", "0xb (execve)"), ("ebx", "addr('/bin/sh')"), ("ecx", "0"), ("edx", "0")]
    ):
        box(ax, 4 + i * 23, 18, 20, 12, f"{reg} = {val}", YELLOW, MONO, 8.5)
    note(ax, 3, 6, "目标为静态链接的 bamboofox rop；/bin/sh 在 0x080be408，int 0x80 在 0x08049421。", 8.5, MUTED)
    save(fig, "fig04_ret2syscall.png")


# ---------------------------------------------------------------------------
# 图 5：ret2libc1/2/3
# ---------------------------------------------------------------------------
def fig05():
    fig, ax = canvas(9.2, 5.6)
    note(ax, 2, 96, "（a）ret2libc1：system@plt + 假返回地址 + \"/bin/sh\"", 9.5, DARK)
    row(
        ax,
        76,
        [("A × 112", 20, BLUE, MONO, 8.5), ("system@plt", 18, RED, MONO, 8.5), ("0xdeadbeef", 17, GREY, MONO, 8.5), ("\"/bin/sh\"", 18, YELLOW, MONO, 8.5)],
        x0=4,
        gap=1.2,
        h=12,
    )
    note(ax, 4, 68, "system 按 cdecl 读取 [esp] 返回地址、[esp+4] 参数，不知道是 call 还是 ret 进入。", 8.2, MUTED)

    note(ax, 2, 58, "（b）ret2libc2：gets 写入 \"/bin/sh\"，pop ebx 平衡栈", 9.5, DARK)
    row(
        ax,
        38,
        [("A × 112", 14, BLUE, MONO, 8.2), ("gets@plt", 14, TEAL, MONO, 8.2), ("pop ebx; ret", 15, PURPLE, MONO, 8.2), ("buf2", 12, YELLOW, MONO, 8.2), ("system@plt", 14, RED, MONO, 8.2), ("buf2", 12, YELLOW, MONO, 8.2)],
        x0=3,
        gap=1.0,
        h=12,
    )
    note(ax, 3, 30, "gets(buf2) 后 pop ebx 弹掉参数，等价 add esp,4；system 以 buf2 为参数。", 8.2, MUTED)

    note(ax, 2, 20, "（c）ret2libc3：两次劫持", 9.5, DARK)
    row(
        ax,
        2,
        [("A × 112", 12, BLUE, MONO, 8.2), ("puts@plt", 14, TEAL, MONO, 8.2), ("_start", 12, PURPLE, MONO, 8.2), ("got(__libc_start_main)", 22, YELLOW, MONO, 7.6), ("泄露 libc → 回 main\n→ system(\"/bin/sh\")", 30, GREEN, CN, 8.0)],
        x0=3,
        gap=1.0,
        h=12,
    )
    save(fig, "fig05_ret2libc.png")


# ---------------------------------------------------------------------------
# 图 6：ret2csu
# ---------------------------------------------------------------------------
def fig06():
    fig, ax = canvas(9.2, 4.2)
    note(ax, 2, 94, "ret2csu：__libc_csu_init 通用 gadget（x86-64，level5）", 9.5, DARK)
    row(
        ax,
        70,
        [
            ("A × 0x88", 14, BLUE, MONO, 8.5),
            ("csu_end\n0x40061a", 16, TEAL, MONO, 8),
            ("rbx=0, rbp=1,\nr12=write_got\nr13=8, r14=write_got\nr15=1", 28, YELLOW, MONO, 7.2),
            ("csu_front\n0x400600", 16, TEAL, MONO, 8),
            ("0x38 填充", 12, GREY, CN, 8),
            ("main\n0x400587", 12, RED, MONO, 8),
        ],
        x0=2,
        gap=0.8,
        h=20,
    )
    arrow(ax, 2, 62, 98, 62, "低地址 → 高地址", fs=8)
    note(ax, 3, 48, "csu_end 弹出 6 个寄存器；csu_front 把 r13/r14/r15d 放进 rdx/rsi/rdi，再 call [r12+rbx*8]。", 8.2, MUTED)
    note(ax, 3, 38, "三阶段（每阶段回 main 重触发）：", 9, DARK)
    for i, (t, d) in enumerate(
        [
            ("① 泄露", "write(1, write@got, 8) → 算 libc base"),
            ("② 写 bss", "read(0, bss, 16) → execve 地址 + \"/bin/sh\""),
            ("③ 执行", "execve(bss+8, NULL, NULL)"),
        ]
    ):
        box(ax, 4 + i * 31, 12, 29, 16, f"{t}\n{d}", GREEN if i < 2 else ORANGE, CN, 8)
    save(fig, "fig06_ret2csu.png")


# ---------------------------------------------------------------------------
# 图 7：ret2dlresolve
# ---------------------------------------------------------------------------
def fig07():
    fig, ax = canvas(9.2, 5.4)
    note(ax, 2, 95, "ret2dlresolve：在 bss 伪造重定位项、符号和字符串（Partial RELRO）", 9.5, DARK)
    # bss horizontal layout
    row(
        ax,
        72,
        [
            ("base+0x00\nplt0 / reloc_index\n假返回 / \"/bin/sh\"", 18, BLUE, CN, 7.4),
            ("base+0x10\nElf32_Rel\nr_offset / r_info", 18, ORANGE, CN, 7.4),
            ("base+0x18\n对齐填充", 10, GREY, CN, 7.4),
            ("base+0x24\nElf32_Sym\nst_name …", 17, GREEN, CN, 7.4),
            ("base+0x34\n\"system\\0\"", 13, PURPLE, CN, 7.4),
            ("base+0x80\n\"/bin/sh\\0\"", 14, YELLOW, CN, 7.4),
        ],
        x0=2,
        gap=0.6,
        h=16,
        fs=7.4,
    )
    arrow(ax, 1.5, 65, 99, 65, "bss 低地址 → 高地址（base = 0x0804c828）", fs=8)

    note(ax, 3, 54, "执行流：", 9, DARK)
    steps = [
        "① 第一段 ROP：read(0, base, 0x100) + leave; ret 迁移栈",
        "② 第二段：plt0 + reloc_index → _dl_runtime_resolve(link_map, reloc_index)",
        "③ 解析 fake reloc → fake sym → 字符串 \"system\" → 得到 system 地址",
        "④ 解析结果写回 write@got，并以 \"/bin/sh\" 为参数调用 system",
    ]
    for i, s in enumerate(steps):
        note(ax, 5, 47 - i * 8, s, 8.5, MUTED)
    note(ax, 3, 7, "版本表检查：VERSYM[sym_index] 必须为 0/1，使 version = NULL；脚本在 bss 内搜索满足条件的 base，不写死 0x080487c2。", 8.2, MUTED)
    save(fig, "fig07_ret2dlresolve.png")


# ---------------------------------------------------------------------------
# 图 8：环境与调试链路
# ---------------------------------------------------------------------------
def fig08():
    fig, ax = canvas(9.2, 3.2)
    note(ax, 2, 90, "实验环境：Apple Silicon 上的 amd64 容器与 qemu gdbstub", 9.5, DARK)
    items = [
        ("macOS arm64\nDocker Desktop", BLUE),
        ("linux/amd64\nubuntu:20.04\nglibc 2.31", GREEN),
        ("i386 靶场\npwntools 4.15.1", ORANGE),
        ("qemu-i386 -g\ngdbstub :1234", TEAL),
        ("gdb target remote\n断点/寄存器/栈", PURPLE),
    ]
    w = 17
    for i, (t, c) in enumerate(items):
        box(ax, 2 + i * 19.2, 48, w, 22, t, c, CN, 8)
        if i < len(items) - 1:
            arrow(ax, 2 + i * 19.2 + w, 59, 2 + (i + 1) * 19.2, 59, None)
    note(ax, 2, 34, "原生 gdb 在用户态模拟下无法 ptrace；qemu 的 gdbstub 通过 TCP 提供寄存器/内存访问。", 8.5, MUTED)
    note(ax, 2, 22, "报告中的 gdb 记录由 tools/gdb_qemu.sh 生成；ret2text 实测 ebp-eax=0x6c，返回地址偏移 0x70。", 8.5, MUTED)
    save(fig, "fig08_environment.png")


# ---------------------------------------------------------------------------
# 图 9：方法论
# ---------------------------------------------------------------------------
def fig09():
    fig, ax = canvas(9.2, 2.6)
    note(ax, 2, 86, "利用方法论：从保护/漏洞到可验证的 ROP 链", 9.5, DARK)
    steps = [
        ("① 侦察", "checksec / 反汇编\n确定保护与偏移"),
        ("② 找原语", "gadget / PLT / GOT\n/ 可写内存"),
        ("③ 构造链", "栈布局 / 迁移\n/ 对齐"),
        ("④ 验证", "gdb 断点 / 日志\n/ 标记"),
        ("⑤ 复盘", "失败原因 / 可移植性\n/ 文档"),
    ]
    for i, (t, d) in enumerate(steps):
        box(ax, 2 + i * 19.2, 34, 17, 32, f"{t}\n{d}", [BLUE, GREEN, YELLOW, ORANGE, PURPLE][i], CN, 8)
        if i < 4:
            arrow(ax, 2 + i * 19.2 + 17, 50, 2 + (i + 1) * 19.2, 50, None)
    note(ax, 2, 18, "每一题都保留“原理 → 布局 → 代码 → 运行结果 → 失败复盘”，避免只贴 exp。", 8.5, MUTED)
    save(fig, "fig09_methodology.png")



# ---------------------------------------------------------------------------
# 图 10：PLT/GOT 延迟绑定
# ---------------------------------------------------------------------------
def fig10():
    fig, ax = canvas(9.2, 4.2)
    note(ax, 2, 95, "（a）第一次调用：GOT 未解析，进入动态链接器", 10, DARK)
    items = [
        ("call printf@plt", BLUE),
        ("PLT stub\njmp *GOT[n]", TEAL),
        ("push reloc_index\njmp PLT0", YELLOW),
        ("PLT0\npush link_map\njmp GOT[2]", ORANGE),
        ("_dl_runtime_resolve\n查符号 → 写 GOT[n]", PURPLE),
    ]
    w = 16.5
    for i, (t, c) in enumerate(items):
        box(ax, 2 + i * 19.2, 64, w, 22, t, c, CN, 7.8)
        if i < len(items) - 1:
            arrow(ax, 2 + i * 19.2 + w, 75, 2 + (i + 1) * 19.2, 75, None)
    note(ax, 2, 54, "（b）解析后：GOT[n] 已填入 libc 地址，后续调用直接跳转", 10, DARK)
    box(ax, 4, 22, 24, 16, "call printf@plt", BLUE, MONO, 8.5)
    box(ax, 36, 22, 24, 16, "PLT stub\njmp *GOT[n]", TEAL, CN, 8.2)
    box(ax, 68, 22, 26, 16, "libc printf", GREEN, MONO, 8.5)
    arrow(ax, 28, 30, 36, 30, "jmp", fs=8)
    arrow(ax, 60, 30, 68, 30, "GOT[n] 已解析", fs=8)
    note(ax, 2, 10, "ret2libc1/2 用 system@plt；ret2libc3 先 puts(puts@plt, got, ...) 泄露，再二次劫持；ret2dlresolve 则伪造 reloc/sym 让解析器解析 system。", 8.2, MUTED)
    save(fig, "fig10_plt_got.png")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    fig01()
    fig02()
    fig03()
    fig04()
    fig05()
    fig06()
    fig07()
    fig08()
    fig09()
    fig10()


if __name__ == "__main__":
    main()
