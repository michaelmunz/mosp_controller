# Erste Fahrt

```{warning}
Vor der ersten Fahrt bitte die Seite [Sicherheit](sicherheit.md) lesen. Für die ersten Versuche die
MOSP so aufbocken, dass die Räder frei drehen.
```

## GUI starten und Plattform wählen

```bash
uv run mosp-gui
```

Oben im Fenster steht die Auswahlliste **MOSP**. Sie zeigt alle Plattformen, die gerade am Broker
erreichbar sind. Plattformen, deren Controller nicht läuft, sind mit „(offline)“ markiert.

Erst nach der Auswahl einer Plattform sendet die GUI Befehle. Wechselt man die Plattform, wird die
vorherige zuerst angehalten.

## Fahren

- **Joystick** (links oben): nach vorne/hinten für die Geschwindigkeit, nach links/rechts zum Lenken.
- **Steuerung** (Schieberegler): dasselbe mit zwei Schiebereglern.

Die GUI rechnet die Joystick-Position in PWM-Werte für den linken und rechten Motor um. Den größten
erlaubten Wert meldet die Plattform selbst (rechts neben der Auswahlliste angezeigt).

Beim Lenken fährt das äußere Rad mit der eingestellten Geschwindigkeit, das innere wird langsamer -
es dreht aber nie rückwärts. Kleine Ausschläge lenken nur leicht, enge Kurven gibt es erst am Rand
des Joysticks. Ohne Geschwindigkeit bewegt sich die MOSP nicht: Auf der Stelle drehen ist mit dem
Joystick nicht möglich.

## Modus

| Modus | Bedeutung |
|---|---|
| Manuell | Die Plattform fährt nur nach den Befehlen der GUI. |
| Hindernisvermeidung | Zusätzlich ist die Vorwärtsfahrt gesperrt, solange ein Hindernis näher als 20 cm ist (Ultraschall). Rückwärts geht weiter; ab 25 cm Abstand ist vorwärts wieder frei. |
| Vollautonom | Noch nicht verfügbar. |

Angezeigt wird immer der Modus, den die Plattform tatsächlich hat - auch wenn ihn jemand anderes
geändert hat.

## Sensoren

Rechts zeigt die GUI die Drehzahl der Räder, den Abstand des Ultraschallsensors und die Werte des
Beschleunigungssensors. Unten werden erkannte Hindernisse aufgelistet.

## Notstopp

Der Knopf **NOTSTOP** hält die Plattform sofort an. Ein weiterer Klick gibt sie wieder frei. Der
Knopf zeigt den tatsächlichen Zustand der Plattform: Er wird auch rot, wenn die Plattform aus einem
anderen Grund gestoppt hat, z. B. vor einem Hindernis. Mehr dazu unter [Sicherheit](sicherheit.md).

## Ohne GUI: die Kommandozeile

```bash
uv run mosp-remote-cli            # zeigt die gefundenen Plattformen zur Auswahl
uv run mosp-remote-cli --id mosp01
```

Befehle: `l <pwm>` linker Motor, `r <pwm>` rechter Motor, `s` Notstopp, `f` Freigabe, `x` Ende,
`?` Hilfe.
