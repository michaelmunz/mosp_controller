"""Runs the checks of the CI (.github/workflows/ci.yml and docs.yml) locally. Run it before pushing.

    uv run python scripts/check.py           all checks, integration tests with a temporary
                                             Mosquitto broker in Docker (if Docker is running)
    uv run python scripts/check.py --quick   without integration tests

On Windows simply run check.bat (same options). Not covered locally: other Python versions
and operating systems - this is done by the CI.
"""

import argparse
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent


def free_port() -> int:
    """Return a free TCP port on this computer."""
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


# temporary broker: own name and free port per run, so neither a broker running on 1883
# nor a second check running at the same time interferes
BROKER_NAME = f"mosp-check-broker-{os.getpid()}"
BROKER_PORT = free_port()


class CheckFailed(Exception):
    """A check failed; stops the remaining checks."""

    pass


def step(description: str, command: list[str], env: dict[str, str] | None = None) -> None:
    """Run one check; raise CheckFailed if it fails."""
    print(f"\n=== {description} ===", flush=True)
    result = subprocess.run(command, cwd=ROOT, env=env)
    if result.returncode != 0:
        raise CheckFailed(description)


def check_requirements_pi() -> None:
    """requirements-pi.txt must match uv.lock (otherwise run export_requirements.bat)."""
    description = "requirements-pi.txt up to date"
    print(f"\n=== {description} ===", flush=True)
    exported = subprocess.run(
        ["uv", "export", "--no-default-groups", "--no-hashes", "--no-header", "--quiet"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    current = (ROOT / "requirements-pi.txt").read_text(encoding="utf-8")
    if exported.split() != current.split():  # ignores line endings
        print("requirements-pi.txt is outdated: run export_requirements.bat and commit the file")
        raise CheckFailed(description)
    print("ok")


def docker_available() -> bool:
    """True if Docker is installed and running (needed for the integration tests)."""
    if shutil.which("docker") is None:
        print("WARNING: docker not found - running without integration tests.")
        return False
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        print("WARNING: Docker is not running - running without integration tests.")
        return False
    return True


def start_broker() -> None:
    """Start a temporary Mosquitto broker in Docker for the integration tests."""
    print(f"\n=== Starting temporary Mosquitto broker on port {BROKER_PORT} ===", flush=True)
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            BROKER_NAME,
            "-p",
            f"{BROKER_PORT}:1883",
            "eclipse-mosquitto:2",
            "mosquitto",
            "-c",
            "/mosquitto-no-auth.conf",
        ],
        check=True,
        capture_output=True,
    )
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("localhost", BROKER_PORT), timeout=1).close()
            print("ok")
            return
        except OSError:
            time.sleep(0.3)
    raise CheckFailed("Mosquitto broker did not start")


def stop_broker() -> None:
    """Stop the temporary broker."""
    subprocess.run(["docker", "stop", BROKER_NAME], capture_output=True)


def main() -> int:
    """Run all checks; returns the exit code."""
    parser = argparse.ArgumentParser(description="Run the CI checks locally")
    parser.add_argument("--quick", action="store_true", help="skip the integration tests (no Docker needed)")
    args = parser.parse_args()

    broker_started = False
    try:
        step("ruff check (lint)", ["uv", "run", "--locked", "ruff", "check"])
        step(
            "ruff format --check (formatting, fix with: uv run ruff format)",
            ["uv", "run", "--locked", "ruff", "format", "--check"],
        )
        step("mypy (type checking)", ["uv", "run", "--locked", "mypy"])
        step(
            "shellcheck (shell scripts, via the pre-commit hook)",
            ["uv", "run", "--locked", "pre-commit", "run", "shellcheck", "--all-files"],
        )
        step("uv lock --check (uv.lock matches pyproject.toml)", ["uv", "lock", "--check"])
        check_requirements_pi()
        step(
            "documentation (Sphinx, warnings are errors)",
            [
                "uv",
                "run",
                "--locked",
                "--group",
                "docs",
                "sphinx-build",
                "-W",
                "--keep-going",
                "-q",
                "-b",
                "html",
                "docs",
                "docs/_build/html",
            ],
        )

        env = dict(os.environ)
        env.pop("MOSP_TEST_BROKER", None)
        with_integration = not args.quick and docker_available()
        if with_integration:
            start_broker()
            broker_started = True
            env["MOSP_TEST_BROKER"] = f"localhost:{BROKER_PORT}"
            step("pytest (unit and integration tests)", ["uv", "run", "--locked", "pytest"], env=env)
        else:
            step("pytest (unit tests only)", ["uv", "run", "--locked", "pytest"], env=env)
    except CheckFailed as e:
        print(f"\n{'=' * 60}\n  FAILED: {e}\n{'=' * 60}")
        return 1
    finally:
        if broker_started:
            stop_broker()

    note = "" if with_integration else " (without integration tests)"
    print(f"\n{'=' * 60}\n  All checks passed{note}.\n{'=' * 60}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
