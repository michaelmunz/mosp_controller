import argparse
import logging
import os

from mosp_controller import config
from remote.gui.app import GuiApp


def main(loglevel, config_filename):
    logging.basicConfig(level=loglevel)
    logger = logging.getLogger(__name__)
    logger.debug("Starting GUI controller...")

    config.Configuration.load_from_file(config_filename)

    app = GuiApp()
    app.mainloop()


if __name__ == "__main__":
    #default_config = os.path.join(os.path.dirname(__file__), "config_remote.ini")
    default_config = os.path.join(os.path.dirname(__file__), "config.ini")

    parser = argparse.ArgumentParser()
    parser.add_argument('--loglevel', type=str, default='INFO', help='Logging level (e.g., DEBUG, INFO, WARNING, ERROR)')
    parser.add_argument('--config', type=str, default=default_config, help='Path to the MQTT config INI file')

    args = parser.parse_args()
    loglevel = getattr(logging, args.loglevel.upper())
    main(loglevel=loglevel, config_filename=args.config)
