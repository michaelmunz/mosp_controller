"""Id of a MOSP platform, e.g. "mosp01" - part of all its MQTT topics."""

import re

# characters allowed in a platform id. "/", "+" and "#" would break the topic schema and MQTT wildcards.
PLATFORM_ID_PATTERN = re.compile(r"^[a-z0-9_-]+$")


def validate_platform_id(platform_id: str) -> str:
    """Return platform_id if it is valid, raise ValueError otherwise."""
    if not isinstance(platform_id, str) or not PLATFORM_ID_PATTERN.match(platform_id):
        raise ValueError(
            f"Invalid platform id '{platform_id}': only lowercase letters, digits, '_' and '-' are allowed (e.g. 'mosp01')"
        )
    return platform_id
