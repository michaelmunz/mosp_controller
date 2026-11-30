# Nächste Schritte: eigene Nodes

Die übliche Art, die MOSP in einem Projekt zu erweitern, ist ein **eigener Node**: ein kleines
Programm, das Nachrichten empfängt und sendet. Beispiele: einer Linie folgen, eine Karte der
Umgebung aufzeichnen, Messwerte auswerten.

Ein Node läuft auf dem PC und spricht über das WLAN mit der MOSP - genau so, als liefe er auf der
Plattform selbst. Dafür muss an der Software der MOSP nichts geändert werden.

## Ein erster Node

```python
from mosp_controller.core import Node
from mosp_controller.mqtt.mqtt_data import UltrasonicData


class AbstandsAnzeige(Node):
    node_name = "abstands_anzeige"

    def start(self) -> None:
        # bei jeder Ultraschall-Messung (UltrasonicData) on_ultrasonic aufrufen
        self.subscribe(self.topics.ULTRASONIC, self.on_ultrasonic, UltrasonicData)

    def on_ultrasonic(self, data: UltrasonicData) -> None:
        print(f"Abstand: {data.dist_mm} mm")
```

Wie man einen Node startet, testet und in die Software aufnimmt, beschreibt der Developer Guide:

- [Writing a node](../guide/writing_a_node.md) - Aufbau, Starten, Testen ohne Hardware
- [Architecture](../guide/architecture.md) - wie die Bausteine zusammenspielen
- [MQTT topics](../generated/topics.md) - welche Daten es gibt und welche Befehle die MOSP versteht

## Ein eigenes Projekt-Repository

Für ein Projekt muss das MOSP-Repository nicht kopiert werden. Ein eigenes Projekt kann die
MOSP-Software als Abhängigkeit verwenden:

```bash
uv init mein_projekt
cd mein_projekt
uv add "mosp-controller @ git+https://github.com/michaelmunz/mosp_controller"
```
