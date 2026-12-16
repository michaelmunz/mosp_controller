# Provisioning

How the Raspberry Pi of a MOSP is set up. The students' view (Imager settings, running the script,
typical problems) is described in [Raspberry Pi einrichten](../einfuehrung/raspberry_pi.md).

## Idea

There is **no own image**. Students flash the official **Raspberry Pi OS Lite (32-bit)** with the
[Raspberry Pi Imager](https://www.raspberrypi.com/software/) (the Pi Zero W is armv6, no 64 bit) and enter there:

- hostname = **device id** assigned by the supervisor, e.g. `mosp01`
- user `pi` with a password of their choice, WLAN, SSH enabled

Everything else is in this repository, versioned in `provisioning/`. A change of the setup is a
commit - no new image. No secrets are in the repository (it is public): passwords and WLAN data
only exist in the Imager, the ntfy topic is generated on the PC (`prepare_sd.py`) or on the Pi.

The **device id is the hostname**: the bootstrap reads it once and passes it to `setup_local.sh`,
which stores it as `platform_id` in `cfg/config_local.ini`. The controller reads only this file,
never the hostname. Therefore `PLATFORM_ID_PATTERN` (`src/mosp_controller/platform_id.py`) follows
the rules of a hostname: lowercase letters, digits and `-`, not at the start or end, no `_`.

## Flow

```mermaid
sequenceDiagram
    participant S as PC: prepare_sd.py
    participant L as PC: setup_pi.py
    participant P as Pi: bootstrap.py (sudo)
    participant U as Pi: unit mosp-provision
    S->>S: vendor-data on the SD card, show ntfy link
    Note over P: first boot: cloud-init runs vendor-data, the Pi sends its IP via ntfy
    L->>P: wait for SSH (BatchMode probe)
    L->>P: ssh -t: curl bootstrap.py, sudo python3 bootstrap.py
    P->>P: wait for cloud-init, network, clock
    P->>P: git clone / fetch to /opt/mosp_controller
    P->>U: systemd-run provision.py
    U->>U: steps/s10_system.py ... s40_services.py
    P-->>L: journal of the unit (live)
    P->>L: summary (IP, ntfy link), confirm reboot
```

| File | Runs on | Purpose |
|---|---|---|
| `provisioning/prepare_sd.py` | PC | before the first boot: writes `vendor-data` (IP notification) to the SD card, shows the ntfy link |
| `provisioning/setup_pi.py` | PC | waits for SSH, explains typical errors, downloads and starts `bootstrap.py` |
| `provisioning/bootstrap.py` | Pi, root | waits for the first boot, clones/updates the repository, starts `provision.py`, shows the log, asks to reboot |
| `provisioning/provision.py` | Pi, root, systemd unit `mosp-provision` | runs the steps, writes the status |
| `provisioning/common.py` | Pi | helpers of the steps (idempotent file installation, templates, reboot flag) |
| `provisioning/steps/sNN_*.py` | Pi | the steps, in the order of their number |
| `provisioning/templates/` | Pi | files with placeholders `@USER@`, `@REPO_DIR@`, `@DEVICE_ID@` |
| `provisioning/files/` | Pi | files installed as they are (e.g. `mosp-notify-ip.sh`) |

All provisioning code uses only the Python standard library: on the Pi it runs with the system
Python before any virtual environment exists, on the PC it needs nothing but Python and `ssh`.

Some details:

- **Download:** `bootstrap.py` is saved first and then run with `sudo` (no `curl | sudo`), via
  `ssh -t`, so `sudo` can ask for the password. It is downloaded from the branch given with
  `--branch`, from `raw.githubusercontent.com`.
- **Clock:** the Pi Zero has no real time clock and starts with the time of the image. With a wrong
  time HTTPS and git fail. The bootstrap waits for NTP; if NTP is blocked (some university
  networks), it takes the time from the `Date` header of a plain HTTP answer. The download command
  of `setup_pi.py` does the same if the first download fails.
- **SSH drops:** `provision.py` runs as transient systemd unit (`systemd-run --remain-after-exit`),
  so it does not depend on the SSH session. `bootstrap.py` only shows its journal. Running
  `setup_pi.py` again while the unit runs shows the log again instead of starting a second run.
- **Reboot:** a step calls `mark_reboot_required()` (e.g. after changing `config.txt`). The reboot
  happens at the end, after the student confirmed it - the ntfy link has to be written down first.
- **Repository:** `/opt/mosp_controller`, owned by the user, so `./run.sh` and `git` work without
  `sudo`. An update is `git fetch --depth 1` + `checkout --force --detach`; local changes of
  tracked files stop the update unless `--force` is given. Untracked files (`.venv`,
  `config_local.ini`) are kept.

## First boot: IP notification from the SD card

Without mDNS the student needs the IP address of the Pi before the setup can connect. Therefore
`prepare_sd.py` prepares the freshly flashed SD card, without changing the image:

- It reads hostname (= device id) and user name from `user-data` on the partition `bootfs`, which
  the Imager writes for cloud-init. The Imager's files are never changed.
- It generates the topic `thu-mosp-<device id>-<random>` (same as `new_topic()` in `s30_config`)
  and shows the link at once, so the student can subscribe before the Pi starts.
- It writes `vendor-data`, a shell script: Raspberry Pi OS reads its cloud-init seed from
  `/boot/firmware` (NoCloud, `seedfrom`, package `rpi-cloud-init-mods`) and runs vendor-data scripts
  once, on the first boot. A script instead of a `#cloud-config` because the user-data of the Imager
  has its own `runcmd`, which would replace a `runcmd` of vendor-data.
- The script installs exactly the files of `s30_config` and `s40_services` (`/etc/mosp/ntfy-topic`,
  `/usr/local/bin/mosp-notify-ip`, `/etc/cron.d/mosp-notify-ip`). The setup later finds them up to
  date and keeps the topic. Without cron in the image, a transient systemd timer runs the
  notification until the next reboot.
- Running `prepare_sd.py` again keeps the topic of its own `vendor-data`; a foreign `vendor-data`
  is not overwritten.

The first message can take a few minutes: the clock of the Pi is wrong until NTP synchronizes, so
the HTTPS request of `mosp-notify-ip` fails until then; cron retries every minute. Logs on the Pi:
`/var/log/cloud-init-output.log`, `sudo cloud-init status --long`.

## What the steps do

| Step | Does |
|---|---|
| `s10_system` | time zone `Europe/Berlin`; installs missing packages (`git curl python3-venv mosquitto cron`). **No `apt upgrade`**: the MOSPs keep the packages of the image. |
| `s15_serial` | `enable_uart=1` and `dtoverlay=disable-bt` in `config.txt` (own marked block), removes the serial console from `cmdline.txt`, disables `hciuart`, user in group `dialout` |
| `s20_app` | `setup_local.sh --id <device id>` as the user: `.venv` (pip + piwheels) and `config_local.ini` |
| `s30_config` | `/etc/mosquitto/conf.d/mosp.conf` (listener 1883, anonymous); ntfy topic in `/etc/mosp/ntfy-topic` (kept if it exists, e.g. from `prepare_sd.py`) |
| `s40_services` | services `mosquitto` and `mosp` (from `templates/mosp.service`); IP notification `/usr/local/bin/mosp-notify-ip` with `/etc/cron.d/mosp-notify-ip` |

Why `disable-bt`: on the Pi Zero W, Bluetooth normally uses the PL011 UART and `/dev/serial0` is the
mini UART, which has a small FIFO and a clock tied to the GPU core clock. With `disable-bt`,
`/dev/serial0` is the PL011 - fewer lost bytes on the busy single core. Bluetooth is not needed.

The result of the last run is in `/var/lib/mosp/provisioning-status` (`result`, `failed_step`,
`commit`, `version`, time, ...).

## Adding or changing a step

1. Create `provisioning/steps/sNN_name.py`. The number decides the order; leave gaps (e.g. `s25_`).
2. Write a module docstring (what and why) and a function `apply(ctx: Context) -> None`.
   `ctx` has `device_id`, `user`, `home`, `repo_dir`, `branch`, `ntfy_topic` and `run_as_user()`.
3. **Make it idempotent**: check first, change only if needed. Use the helpers of `common.py`:
   `install_file()`, `install_template()` and `write_if_changed()` write only changed files and
   return whether something changed (e.g. to restart a service only then), `package_installed()`,
   `mark_reboot_required()`.
4. Report with `log()` / `warn()`. To stop with a clear message, raise `StepError("what is wrong,
   what to do")`. A failing command (`run(..., check=True)`) stops the setup as well.
5. Put pure logic (parsing, text changes) into functions without side effects and test them in
   `tests/test_provisioning.py` - the tests run without a Pi, also on Windows.

```python
"""Example: what this step does and why."""

from pathlib import Path

from common import Context, install_template, log, run


def apply(ctx: Context) -> None:
    """Install the example configuration and restart the service if it changed."""
    if install_template(ctx, "example.conf", Path("/etc/example.conf")):
        run(["systemctl", "restart", "example"])
    else:
        log("example configuration is up to date")
```

A new package goes into `PACKAGES` in `s10_system.py`. Files in `templates/` and `files/` always
have LF line endings (`.gitattributes`).

## Testing a change

Run the setup of a branch on a Pi before merging:

```bash
uv run provisioning/setup_pi.py <IP address> --branch my-branch
```

The bootstrap is downloaded from the same branch. Run it **twice**: the second run must report
everything as up to date and must not ask for a reboot.

## Running the setup again

- From the PC: `uv run provisioning/setup_pi.py <IP address>` (update to `main`), options
  `--branch`, `--ntfy-topic`, `--force` (overwrite local changes in `/opt/mosp_controller`).
- On the Pi, with the bootstrap of the clone: `sudo python3 /opt/mosp_controller/provisioning/bootstrap.py`
- Only the steps, without updating the repository:

  ```bash
  sudo systemd-run --unit=mosp-provision --remain-after-exit /usr/bin/python3 -u \
      /opt/mosp_controller/provisioning/provision.py --device-id mosp01 --user pi \
      --repo-dir /opt/mosp_controller --branch main
  sudo journalctl -fu mosp-provision
  ```

  (first `sudo systemctl stop mosp-provision; sudo systemctl reset-failed mosp-provision` if the
  unit of an earlier run still exists)

Logs: `sudo journalctl -u mosp-provision` (last run), status: `cat /var/lib/mosp/provisioning-status`.

## Raspberry Pi OS Trixie only

The controller needs Python >= 3.13, so only Raspberry Pi OS Trixie is supported (see
[Decisions](decisions.md)). `bootstrap.py` stops with a clear message if the system Python is
older, e.g. on a Bookworm ("Legacy") image. What the setup relies on in Trixie:

| | Trixie |
|---|---|
| Imager settings applied by | cloud-init (the bootstrap waits with `cloud-init status --wait`) |
| Network | Netplan → NetworkManager (the bootstrap waits with `nm-online`) |
| Python | 3.13 (used for the `.venv`) |
| `/tmp` | tmpfs (RAM), cleared at boot |
| Boot files | `/boot/firmware` |

`s15_serial` edits the boot files directly instead of calling `raspi-config nonint`, whose
function names change between releases.
