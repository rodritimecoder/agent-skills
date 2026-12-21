from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HOOK_NAMES = (
    "applypatch-msg",
    "commit-msg",
    "post-applypatch",
    "post-checkout",
    "post-commit",
    "post-merge",
    "post-rewrite",
    "pre-applypatch",
    "pre-auto-gc",
    "pre-commit",
    "pre-merge-commit",
    "pre-push",
    "pre-rebase",
    "prepare-commit-msg",
    "push-to-checkout",
    "reference-transaction",
)


def install(hooks_dir: Path, config: bool = True) -> list[str]:
    source = Path(__file__).resolve().with_name("git_hook_dispatch.py")
    if not source.is_file():
        raise SystemExit(f"install: dispatcher missing at {source}")
    os.chmod(source, 0o755)
    hooks_dir.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    for name in HOOK_NAMES:
        target = hooks_dir / name
        if target.is_symlink() and target.resolve() == source:
            continue
        if target.exists() or target.is_symlink():
            raise SystemExit(
                f"install: refusing to overwrite foreign hook {target}; move it away and rerun"
            )
        target.symlink_to(source)
        installed.append(name)
    if config:
        subprocess.run(
            ["git", "config", "--global", "core.hooksPath", str(hooks_dir)],
            check=True,
        )
    return installed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install the global drift-guard hook dispatcher for every git repository "
        "(symlinks in ~/.config/git/hooks + git config --global core.hooksPath)."
    )
    parser.add_argument(
        "--hooks-dir",
        default=str(Path("~/.config/git/hooks").expanduser()),
        help="global hooks directory (default: ~/.config/git/hooks)",
    )
    parser.add_argument(
        "--no-config",
        action="store_true",
        help="install symlinks without changing git config core.hooksPath",
    )
    args = parser.parse_args(argv)
    hooks_dir = Path(args.hooks_dir).expanduser().resolve()
    installed = install(hooks_dir, config=not args.no_config)
    if args.no_config:
        print(f"drift-guard: installed {len(installed)} hook symlink(s) in {hooks_dir}")
    else:
        print(
            f"drift-guard: installed {len(installed)} hook symlink(s) in {hooks_dir} "
            "and set global core.hooksPath"
        )
    if installed:
        print("   hooks: " + ", ".join(installed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
