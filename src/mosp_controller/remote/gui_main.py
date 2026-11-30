"""Start of the GUI: command `mosp-gui`."""

import argparse
import logging

from mosp_controller import config
from mosp_controller.remote.gui.app import GuiApp


def main(loglevel, config_filename):
    """Start the GUI and run it until the window is closed."""
    logging.basicConfig(level=loglevel)
    logger = logging.getLogger(__name__)
    logger.debug("Starting GUI controller...")

    remote_config = config.RemoteConfiguration(config_filename)

    app = GuiApp(remote_config)
    app.mainloop()


def cli():
    """Entry point of the command `mosp-gui` (see [project.scripts] in pyproject.toml)."""
    parser = argparse.ArgumentParser(description="MOSP remote GUI")
    parser.add_argument(
        "--loglevel", type=str, default="INFO", help="Logging level (e.g., DEBUG, INFO, WARNING, ERROR)"
    )
    parser.add_argument(
        "--config", type=str, default=config.REMOTE_CONFIG_FILE, help="Path to the MQTT config INI file"
    )

    args = parser.parse_args()
    loglevel = getattr(logging, args.loglevel.upper())
    main(loglevel=loglevel, config_filename=args.config)


if __name__ == "__main__":
    cli()
