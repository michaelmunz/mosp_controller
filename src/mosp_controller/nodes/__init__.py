"""The nodes of the MOSP software.

Every node in NODES can be started on its own (e.g. on the PC) with

    mosp-node obstacle_avoidance --id mosp01

A new node is added by writing a subclass of Node and adding it to NODES.
"""

import typing

from ..core.node import Node
from .obstacle_avoidance import ObstacleAvoidance
from .obstacle_detector import ObstacleDetector

# all available nodes: name -> class
NODES: typing.Dict[str, typing.Type[Node]] = {
    ObstacleDetector.node_name: ObstacleDetector,
    ObstacleAvoidance.node_name: ObstacleAvoidance,
}

__all__ = ["NODES", "ObstacleAvoidance", "ObstacleDetector"]
