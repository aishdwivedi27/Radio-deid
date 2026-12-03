"""Command line: ``python -m app <command>`` (SPEC §15.4)."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable

from app.config import ConfigError, load_settings


def _serve() -> int:
    import uvicorn

    from app.server import build_app

    settings = load_settings()
    uvicorn.run(build_app(settings), host=settings.bind_address, port=settings.port, log_level="info")
    return 0


def _doctor() -> int:
    from pathlib import Path

    from app.services.maintenance import doctor

    return doctor.main(load_settings(), Path(__file__).resolve().parent.parent)


def _reconcile() -> int:
    """Repair missing output rows/folders from the DB (SPEC §5.3 step 7). Prints counts only."""
    from app.services.startup import run_reconcile

    report = run_reconcile(load_settings())
    print(" ".join(f"{k}={v}" for k, v in report.as_dict().items()))
    for line in report.mismatches:
        print(f"MISMATCH {line}")
    return 1 if report.mismatches else 0


def _admin_reset(args: argparse.Namespace) -> int:
    """Unlock a user and set a temporary password (printed once), for when no admin can sign in to unlock
    it. Audited as ``user.admin_reset`` by ``cli``. Whoever can run this already controls the app folder
    and the database file."""
    from app.auth.errors import AppError
    from app.services.auth.users import admin_reset
    from app.services.context import ServiceContext
    from app.services.startup import install_log_filter

    if not args.username:
        print("admin-reset needs --username", file=sys.stderr)
        return 2
    install_log_filter()
    ctx = ServiceContext.from_settings(load_settings())
    try:
        temporary = admin_reset(ctx, args.username)
    except AppError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    finally:
        ctx.db.dispose()
    print("Account unlocked. Temporary password (shown once; must be changed at next login):")
    print(temporary)
    return 0


def _backup(args: argparse.Namespace) -> int:
    from app import cli_backup

    return cli_backup.backup(args)


def _restore(args: argparse.Namespace) -> int:
    from app import cli_backup

    return cli_backup.restore(args)


def _demo_figures(args: argparse.Namespace) -> int:
    """Before/after PNGs from the generated sample inbox only (SPEC §11). Exit 2 when refused."""
    from pathlib import Path

    from app.services.maintenance.demo_figures import make_figures

    if not args.input or not args.out:
        print("demo-figures needs --input <sample inbox> and --out <folder>", file=sys.stderr)
        return 2
    try:
        settings = load_settings()
        forbidden: tuple[Path, ...] = (settings.output_root, settings.app_data_dir)
    except ConfigError:
        forbidden = ()
    result = make_figures(Path(args.input), Path(args.out), forbidden)
    return 0 if result.ok else 2


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "serve": lambda _a: _serve(),
    "doctor": lambda _a: _doctor(),
    "reconcile": lambda _a: _reconcile(),
    "admin-reset": _admin_reset,
    "backup": _backup,
    "restore": _restore,
    "demo-figures": _demo_figures,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app")
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--username", help="admin-reset: account to unlock; backup/restore: the Custodian")
    parser.add_argument("--to", help="backup: the folder to save the encrypted backup in (a USB drive)")
    parser.add_argument("--from", dest="from_file", help="restore: the .deidbak file to restore")
    parser.add_argument("--input", help="demo-figures: the generated synthetic sample inbox")
    parser.add_argument("--out", help="demo-figures: folder for the PNGs (not output/ or app_data/)")
    parser.add_argument("--key-only", action="store_true", help="backup: the key only (key backup USB)")
    args = parser.parse_args(argv)
    try:
        return int(COMMANDS[args.command](args))
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
