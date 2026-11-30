# Writing a node

A node is a subclass of {py:class}`~mosp_controller.core.node.Node`. It subscribes to topics in
`start()` and publishes messages in its handlers:

```python
from mosp_controller.core import Node
from mosp_controller.mqtt.mqtt_data import ObstacleData, UltrasonicData


class ObstacleDetector(Node):
    node_name = "obstacle_detector"

    def __init__(self, bus, topics, threshold_mm: int = 400, name=None):
        super().__init__(bus, topics, name)
        self.threshold_mm = threshold_mm

    def start(self) -> None:
        # call on_ultrasonic for every message on the ultrasonic topic - its type
        # (UltrasonicData) is declared in Topics, so it does not need to be repeated here
        self.subscribe(self.topics.ULTRASONIC, self.on_ultrasonic)

    def on_ultrasonic(self, data: UltrasonicData) -> None:
        if data.dist_mm < self.threshold_mm:
            self.publish(self.topics.OBSTACLE, ObstacleData(distance_mm=data.dist_mm, sources=["ultrasonic"]))
```

Rules:

- **Everything the node needs comes in through the constructor** (dependency injection): the
  message bus, the topics of its platform and its parameters. A node never connects to a broker
  itself and uses no global variables.
- **Only messages and topics:** a node does not call other nodes. If it needs a state of another
  node (e.g. the mode of the platform), it subscribes to the retained state topic.
- **Handlers must be short:** with the `MqttBus` all handlers run one after the other in one thread.
- **Periodic tasks** (e.g. checking a timeout) use `self.every(interval_s, task)`. They run in a
  thread of their own, so data shared with the handlers needs a lock.

## Running a node

Register the node in `NODES` in `src/mosp_controller/nodes/__init__.py`. Then it can

- run on the Raspberry Pi: add its name to `[NODES] run` in `cfg/config.ini`
- run on a PC, connected to a platform via WLAN:

  ```bash
  uv run mosp-node obstacle_detector --id mosp01      # broker from cfg/config_remote.ini
  ```

Do not run the same node on the Raspberry Pi and on a PC at the same time, otherwise it works twice.

In an own project (with `mosp-controller` as dependency), a node can also be started from a script:

```python
from mosp_controller.core import MqttBus
from mosp_controller.topics import Topics

bus = MqttBus("192.168.1.235", 1883, client_id="my-project")
node = ObstacleDetector(bus, Topics("mosp01"))
node.start()
bus.connect()
```

## Testing a node

With an {py:class}`~mosp_controller.core.in_memory_bus.InMemoryBus` a node is tested without broker
and without hardware. Messages are delivered immediately, so the test can check the result right
after publishing:

```python
from mosp_controller.core import InMemoryBus
from mosp_controller.topics import Topics


def test_obstacle_is_reported():
    bus, topics = InMemoryBus(), Topics("test")
    ObstacleDetector(bus, topics).start()

    bus.publish(topics.ULTRASONIC, UltrasonicData(timestamp=1, code=0x601, tof_us=1160, dist_mm=200))

    assert bus.messages(topics.OBSTACLE) == [ObstacleData(distance_mm=200, sources=["ultrasonic"])]
```

More examples are in `tests/test_nodes.py` and `tests/test_safety.py`.
