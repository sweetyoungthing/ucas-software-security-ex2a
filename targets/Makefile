# 构建 ret2dlresolve 靶场（32 位、Partial RELRO、无 PIE、无 Canary）
#
# 说明：
#   -fcf-protection=none 关闭 Ubuntu 20.04 gcc 默认的 CET 标记，
#   得到与 ctf-wiki 教程一致的经典 i386 PLT 布局；
#   即使重编译导致地址变化，exploit 也会从 ELF 动态计算地址。
CC      ?= gcc
CFLAGS  ?= -fno-stack-protector -fcf-protection=none -m32 -z relro -z lazy -no-pie

.PHONY: all clean checksec

all: main_partial_relro_32

main_partial_relro_32: main.c
	$(CC) $(CFLAGS) $< -o $@

checksec: main_partial_relro_32
	pwn checksec $<

clean:
	rm -f main_partial_relro_32
