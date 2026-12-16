"""Application: Python virtual environment with all dependencies and the platform id.

Both are done by setup_local.sh - the same script as for a manual setup. The platform id is the
device id, i.e. the hostname; it is stored in src/mosp_controller/cfg/config_local.ini.
Runs as the user, so .venv and config_local.ini belong to the user. Installing the packages with
pip takes several minutes on the Pi Zero W.
"""

from common import Context


def apply(ctx: Context) -> None:
    """Create or update .venv and config_local.ini with setup_local.sh."""
    ctx.run_as_user([str(ctx.repo_dir / "setup_local.sh"), "--id", ctx.device_id])
