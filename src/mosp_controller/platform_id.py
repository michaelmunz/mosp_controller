"""Id of a MOSP platform, e.g. "mosp01" - part of all its MQTT topics."""

import re

# A platform id is the hostname of its Raspberry Pi (set in the Raspberry Pi Imager, read by the provisioning), so it
# follows the rules of a hostname label, in lowercase: letters, digits and "-", not at the start or end, at most 63
# characters. "/", "+" and "#" would also break the topic schema and MQTT wildcards.
PLATFORM_ID_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def validate_platform_id(platform_id: str) -> str:
    """Return platform_id if it is valid, raise ValueError otherwise."""
    if not isinstance(platform_id, str) or not PLATFORM_ID_PATTERN.match(platform_id):
        raise ValueError(
            f"Invalid platform id '{platform_id}': "
            "only lowercase letters, digits and '-' (not at the start or end) are allowed (e.g. 'mosp01')"
        )
    return platform_id
