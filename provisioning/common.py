"""Shared helpers of the provisioning steps on the Raspberry Pi (standard library only).

Every step must be idempotent: running it again changes nothing if everything is already set up.
The ``install_*`` and ``write_if_changed`` helpers therefore only write a file if its content
changes and return whether it changed - so a step can e.g. restart a service only when needed.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

PROVISIONING_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PROVISIONING_DIR / "templates"
FILES_DIR = PROVISIONING_DIR / "files"

# A step creates this file if a reboot is needed (one reason per line). bootstrap.py asks for the
# reboot when the setup is finished. /run is cleared at every boot.
REBOOT_FLAG = Path("/run/mosp-provision/reboot-required")


class StepError(Exception):
    """A step cannot continue. The message tells the user what is wrong and what to do."""


@dataclass(frozen=True)
class Context:
    """What the steps need to know about this Raspberry Pi, passed by provision.py.

    Attributes:
        device_id: id of this MOSP = hostname, e.g. "mosp01" (the platform id of the controller)
        user: user that owns the repository and runs the controller (the user from the Imager)
        repo_dir: the cloned repository, e.g. /opt/mosp_controller
        branch: branch or tag that was checked out
        ntfy_topic: ntfy.sh topic for the IP notification; empty: keep the stored one or generate one
    """

    device_id: str
    user: str
    repo_dir: Path
    branch: str
    ntfy_topic: str = ""

    @property
    def home(self) -> Path:
        """Home directory of the user."""
        entry = run(["getent", "passwd", self.user], capture=True).stdout
        return Path(entry.split(":")[5])

    @property
    def template_values(self) -> dict[str, str]:
        """Values of the placeholders @NAME@ in the templates."""
        return {"USER": self.user, "REPO_DIR": str(self.repo_dir), "DEVICE_ID": self.device_id}

    def run_as_user(self, command: list[str], capture: bool = False) -> subprocess.CompletedProcess[str]:
        """Run a command as the user (not as root), with the user's home directory."""
        return run(["runuser", "-u", self.user, "--", "env", f"HOME={self.home}", *command], capture=capture)


def log(message: str) -> None:
    """Print a message of a step (flush, so it appears in the journal at once)."""
    print(f"    {message}", flush=True)


def warn(message: str) -> None:
    """Print a warning of a step."""
    log(f"WARNING: {message}")


def is_root() -> bool:
    """True if the script runs as root."""
    if sys.platform == "win32":
        return False
    return os.geteuid() == 0


def run(
    command: list[str], *, capture: bool = False, check: bool = True, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a command; its output goes to the log unless capture is set.

    Raises:
        subprocess.CalledProcessError: if the command fails and check is set
    """
    sys.stdout.flush()
    return subprocess.run(
        command,
        check=check,
        text=True,
        capture_output=capture,
        env={**os.environ, **env} if env else None,
    )


def command_text(command: list[str]) -> str:
    """A command as it would be typed in a shell, for messages."""
    return shlex.join(str(part) for part in command)


# --- files -------------------------------------------------------------------------------------


def write_if_changed(path: Path, content: str | bytes, mode: int | None = 0o644) -> bool:
    """Write content to path if it differs (content or mode). Returns True if the file changed.

    Args:
        path: file to write, missing directories are created
        content: new content
        mode: file permissions; None to leave them as they are (e.g. on the FAT boot partition)
    """
    data = content.encode() if isinstance(content, str) else content
    if path.is_file() and path.read_bytes() == data and (mode is None or (path.stat().st_mode & 0o777) == mode):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    # write a temporary file and rename it, so the file is never half written.
    # The temporary name contains a ".", so cron ignores it in /etc/cron.d.
    temporary = path.with_name(path.name + ".mosp-new")
    temporary.write_bytes(data)
    if mode is not None:
        temporary.chmod(mode)
    os.replace(temporary, path)
    log(f"updated {path}")
    return True


def render_template(text: str, values: dict[str, str]) -> str:
    """Replace the placeholders @NAME@ in text by values[NAME].

    Raises:
        StepError: if the text contains a placeholder without value (e.g. a typo in a template)
    """

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in values:
            raise StepError(f"unknown placeholder @{name}@ in a template (known: {', '.join(sorted(values))})")
        return values[name]

    return re.sub(r"@([A-Z][A-Z_]*)@", replace, text)


def install_file(source: Path, destination: Path, mode: int = 0o644) -> bool:
    """Copy source to destination if it differs. Returns True if the file changed."""
    return write_if_changed(destination, source.read_bytes(), mode)


def install_template(ctx: Context, template: str, destination: Path, mode: int = 0o644) -> bool:
    """Fill in provisioning/templates/<template> and write it to destination if it differs.

    Returns:
        True if the file changed.
    """
    text = (TEMPLATES_DIR / template).read_text(encoding="utf-8")
    return write_if_changed(destination, render_template(text, ctx.template_values), mode)


def replace_marked_block(text: str, begin: str, end: str, block: list[str]) -> str:
    """Remove the block between the marker lines begin and end from text and append it anew at the end.

    So a block in a configuration file can be managed as a whole: changes of the block are applied
    on the next run, and the rest of the file stays untouched.
    """
    lines = text.splitlines()
    kept: list[str] = []
    inside = False
    for line in lines:
        if line == begin:
            inside = True
        elif line == end:
            inside = False
        elif not inside:
            kept.append(line)
    return "\n".join([*kept, begin, *block, end]) + "\n"


# --- system ------------------------------------------------------------------------------------


def package_installed(package: str) -> bool:
    """True if the Debian package is installed."""
    result = run(["dpkg-query", "-W", "-f=${Status}", package], capture=True, check=False)
    return result.returncode == 0 and "install ok installed" in result.stdout


def service_exists(unit: str) -> bool:
    """True if systemd knows the unit (e.g. "hciuart.service")."""
    result = run(["systemctl", "list-unit-files", "--no-legend", unit], capture=True, check=False)
    return bool(result.stdout.strip())


def mark_reboot_required(reason: str) -> None:
    """Remember that a reboot is needed to activate a change; bootstrap.py asks for it at the end."""
    log(f"a reboot is required: {reason}")
    REBOOT_FLAG.parent.mkdir(parents=True, exist_ok=True)
    with REBOOT_FLAG.open("a", encoding="utf-8") as f:
        f.write(reason + "\n")


def reboot_required() -> bool:
    """True if a step needs a reboot."""
    return REBOOT_FLAG.is_file()
