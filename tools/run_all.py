#!/usr/bin/env python3
"""在实验容器内运行全部 exploit（AUTO 模式），生成 evidence/verify.json。

用法（容器内，源码根目录）：
    python3 tools/run_all.py
"""

from __future__ import annotations

import json
import os
import resource
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
RUNS = EVIDENCE / "runs"

CASES = [
    ("ret2text", "basic/ret2text/exploit.py", "PWNED_ret2text"),
    ("ret2shellcode", "basic/ret2shellcode/exploit.py", "PWNED_ret2shellcode"),
    ("ret2syscall", "basic/ret2syscall/exploit.py", "PWNED_ret2syscall"),
    ("ret2libc1", "basic/ret2libc1/exploit.py", "PWNED_ret2libc1"),
    ("ret2libc2", "basic/ret2libc2/exploit.py", "PWNED_ret2libc2"),
    ("ret2libc3", "basic/ret2libc3/exploit.py", "PWNED_ret2libc3"),
    ("ret2csu", "medium/ret2csu/exploit.py", "PWNED_ret2csu"),
    ("ret2dlresolve", "advanced/ret2dlresolve/exploit.py", "PWNED_ret2dlresolve"),
]

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def sh(cmd: list[str]) -> str:
    try:
        return subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True).strip()
    except Exception as exc:  # noqa: BLE001 - 环境信息允许缺失
        return f"<unavailable: {exc}>"


def environment() -> dict:
    try:
        import pwn  # noqa: F401
        pwntools = pwn.version  # type: ignore[attr-defined]
    except Exception:
        pwntools = "<unavailable>"
    return {
        "uname": " ".join(platform.uname()),
        "python": platform.python_version(),
        "pwntools": pwntools,
        "gcc": sh(["gcc", "--version"]).splitlines()[0] if sh(["gcc", "--version"]).strip() else "?",
        "ld": sh(["ld", "--version"]).splitlines()[0] if sh(["ld", "--version"]).strip() else "?",
        "libc": sh(["ldd", "--version"]).splitlines()[0] if sh(["ldd", "--version"]).strip() else "?",
        "qemu": sh(["qemu-i386", "--version"]).splitlines()[0] if sh(["qemu-i386", "--version"]).strip() else "?",
    }


def ensure_target() -> None:
    target = ROOT / "targets" / "main_partial_relro_32"
    if not target.exists():
        print("[*] main_partial_relro_32 不存在，执行 make")
        subprocess.run(
            ["make", "-C", str(ROOT / "targets"), "main_partial_relro_32"],
            check=True,
        )


def main() -> int:
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ValueError, OSError):
        pass
    EVIDENCE.mkdir(exist_ok=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    ensure_target()

    env = os.environ.copy()
    env.update({"AUTO": "1", "LOG_LEVEL": "info", "TERM": "dumb"})

    cases = []
    for name, rel, marker in CASES:
        script = ROOT / rel
        cmd = [sys.executable, script.name, "AUTO"]
        print(f"[*] {name:15s} {rel}")
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(script.parent),
                env=env,
                capture_output=True,
                text=True,
                timeout=45,
            )
            raw = (proc.stdout or "") + (proc.stderr or "")
            rc = proc.returncode
        except subprocess.TimeoutExpired as exc:
            raw = (exc.stdout or "") + (exc.stderr or "") if isinstance(exc.stdout, str) else ""
            rc = 124
        clean = ANSI.sub("", raw)
        log_path = RUNS / f"{name}.log"
        log_path.write_text(
            f"$ cd {rel.rsplit('/', 1)[0]} && AUTO=1 python3 {script.name}\n"
            f"# returncode={rc}\n\n{clean}\n",
            encoding="utf-8",
        )
        passed = rc == 0 and marker in clean
        cases.append(
            {
                "name": name,
                "script": rel,
                "marker": marker,
                "returncode": rc,
                "passed": passed,
                "log": str(log_path.relative_to(ROOT)),
            }
        )
        print(f"    -> rc={rc} passed={passed}")

    result = {
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "environment": environment(),
        "cases": cases,
        "all_passed": all(c["passed"] for c in cases),
    }
    (EVIDENCE / "verify.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print("\n===== 汇总 =====")
    for c in cases:
        print(f"{'PASS' if c['passed'] else 'FAIL'}  {c['name']:15s} rc={c['returncode']}")
    print(f"\nverify.json: {EVIDENCE / 'verify.json'}")
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
