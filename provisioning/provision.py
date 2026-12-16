"""Set up the Raspberry Pi of a MOSP: run the numbered steps in steps/ one after the other.

Started by bootstrap.py as transient systemd unit "mosp-provision", so the setup keeps running when
the SSH connection drops. Watch it with:  sudo journalctl -fu mosp-provision

Runs as root with the system Python (standard library only). A step is a module
``steps/sNN_name.py`` with a function ``apply(ctx: Context)``; the steps run in the order of their
number. All steps are idempotent: running the setup again (e.g. after an update) changes only what
is not up to date. The result is written to /var/lib/mosp/provisioning-status.
"""

from __future__ import annotations

import argparse
import datetime
import importlib
import subprocess
import sys
import time
import tomllib
import traceback
from pathlib import Path

PROVISIONING_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROVISIONING_DIR))  # for "import common" and "import steps.<name>"

from common import REBOOT_FLAG, Context, StepError, command_text, is_root, run  # noqa: E402

STATUS_FILE = Path("/var/lib/mosp/provisioning-status")


def find_steps() -> list[str]:
    """Names of the step modules in steps/, sorted by their number (e.g. "s10_system")."""
    return sorted(path.stem for path in (PROVISIONING_DIR / "steps").glob("s[0-9][0-9]_*.py"))


def write_status(ctx: Context, commit: str, version: str, result: str, failed_step: str = "") -> None:
    """Write the result of the setup to STATUS_FILE."""
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(
        f"# written by {PROVISIONING_DIR / 'provision.py'}\n"
        f"result={result}\n"
        f"failed_step={failed_step}\n"
        f"finished_at={now}\n"
        f"device_id={ctx.device_id}\n"
        f"user={ctx.user}\n"
        f"repo_dir={ctx.repo_dir}\n"
        f"branch={ctx.branch}\n"
        f"commit={commit}\n"
        f"version={version}\n",
        encoding="utf-8",
    )


def run_step(name: str, ctx: Context) -> bool:
    """Run one step. Returns False (after printing the reason) if it failed."""
    try:
        importlib.import_module(f"steps.{name}").apply(ctx)
        return True
    except StepError as error:
        print(f"    ERROR: {error}", flush=True)
    except subprocess.CalledProcessError as error:
        print(f"    ERROR: command failed (exit code {error.returncode}): {command_text(error.cmd)}", flush=True)
        if error.stderr:
            print(error.stderr, flush=True)
    except Exception:
        traceback.print_exc(file=sys.stdout)
    return False


def main(argv: list[str] | None = None) -> int:
    """Run all steps; returns the exit code."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--device-id", required=True, help="id of this MOSP = hostname, e.g. mosp01")
    parser.add_argument("--user", required=True, help="user that owns the repository and runs the controller")
    parser.add_argument("--repo-dir", required=True, type=Path, help="the cloned repository")
    parser.add_argument("--branch", required=True, help="branch or tag that was checked out")
    parser.add_argument("--ntfy-topic", default="", help="ntfy.sh topic (default: keep the stored one or generate)")
    args = parser.parse_args(argv)

    if not is_root():
        print("ERROR: provision.py must run as root (it is started by bootstrap.py)", flush=True)
        return 1

    ctx = Context(
        device_id=args.device_id, user=args.user, repo_dir=args.repo_dir, branch=args.branch, ntfy_topic=args.ntfy_topic
    )
    commit = run(["git", "-C", str(ctx.repo_dir), "rev-parse", "HEAD"], capture=True, check=False).stdout.strip()
    with (ctx.repo_dir / "pyproject.toml").open("rb") as f:
        version = tomllib.load(f)["project"]["version"]

    print(f"=== MOSP setup of '{ctx.device_id}': version {version}, {ctx.branch} @ {commit[:10]}, user {ctx.user}")
    REBOOT_FLAG.unlink(missing_ok=True)

    for name in find_steps():
        print(f"\n=== [{name}] started {time.strftime('%H:%M:%S')}", flush=True)
        started = time.monotonic()
        if not run_step(name, ctx):
            write_status(ctx, commit, version, "failed", name)
            print(
                "\n==================================================================\n"
                f" SETUP FAILED in step {name}.\n"
                " The messages above show the reason. Fix the problem and run the\n"
                " setup again (setup_pi.py on your laptop); steps that are already\n"
                " done are skipped.\n"
                "==================================================================",
                flush=True,
            )
            return 1
        print(f"=== [{name}] done in {time.monotonic() - started:.0f} s", flush=True)

    write_status(ctx, commit, version, "success")
    print(f"\n=== MOSP setup of '{ctx.device_id}' finished successfully (status: {STATUS_FILE})", flush=True)
    if REBOOT_FLAG.is_file():
        print("=== A reboot is required to activate all changes.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
