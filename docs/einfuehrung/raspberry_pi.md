# Raspberry Pi einrichten

Bei den MOSPs im Labor ist das meist schon erledigt. Diese Seite beschreibt, wie ein Raspberry Pi
neu eingerichtet oder aktualisiert wird.

Auf dem Raspberry Pi wird **pip** statt uv verwendet: Der Raspberry Pi Zero W hat einen älteren
Prozessor (armv6), für den einige Pakete nur auf [piwheels.org](https://www.piwheels.org) fertig
übersetzt bereitstehen.

## Neu einrichten

Voraussetzung ist **Python 3.11 oder neuer** (Raspberry Pi OS ab Bookworm). Prüfen mit
`python3 --version`.

```bash
sudo apt install git python3-venv mosquitto
mkdir -p ~/mosp && cd ~/mosp
git clone https://github.com/michaelmunz/mosp_controller.git
cd mosp_controller
./setup_local.sh
```

`setup_local.sh` fragt nach der **Plattform-ID** (z. B. `mosp01`) und legt die Python-Umgebung an.
Die ID wird in `src/mosp_controller/cfg/config_local.ini` gespeichert. Jede MOSP braucht eine
eigene ID.

Ohne Nachfrage, z. B. in einem Skript:

```bash
./setup_local.sh --id mosp01
```

Das Skript kann jederzeit erneut aufgerufen werden. Eine vorhandene Python-Umgebung `.venv`, die
unvollständig ist (z. B. weil ein früherer Aufruf abgebrochen wurde) oder zu einer anderen
Python-Version gehört, wird automatisch gelöscht und neu angelegt.

## MQTT-Broker

Der Broker Mosquitto läuft auf dem Raspberry Pi. Ab Version 2 nimmt er nach der Installation nur
Verbindungen vom Raspberry Pi selbst an. Damit sich die GUI vom PC aus verbinden kann, die Datei
`/etc/mosquitto/conf.d/mosp.conf` anlegen:

```text
listener 1883
allow_anonymous true
```

und Mosquitto neu starten: `sudo systemctl restart mosquitto`.

```{note}
`allow_anonymous true` erlaubt jedem im Netzwerk, die MOSP zu steuern. Das ist für das Labornetz
gedacht, nicht für offene Netze.
```

## Von Hand starten

Zum Testen und Fehlersuchen den Controller direkt im Terminal starten:

```bash
./run.sh --loglevel DEBUG
```

Beenden mit `Strg+C`.

## Automatisch beim Booten starten

Der Controller kann als **Service** laufen: Er startet dann beim Booten von selbst und nach einem
Absturz neu. Die Datei `mosp.service` erwartet den Code unter `/home/pi/mosp/mosp_controller` und
den Benutzer `pi` - bei einem anderen Ordner oder Benutzer vorher `WorkingDirectory`, `ExecStart`
und `User` in der Datei anpassen.

```bash
sudo cp mosp.service /etc/systemd/system/
sudo systemctl daemon-reload          # systemd liest die geänderte Datei neu ein
sudo systemctl enable --now mosp      # beim Booten starten und jetzt sofort starten
```

Status und Ausgaben des Controllers ansehen:

```bash
systemctl status mosp
journalctl -u mosp -f                 # Ausgaben live verfolgen, beenden mit Strg+C
```

Weitere Befehle:

```bash
sudo systemctl stop mosp              # anhalten (bis zum nächsten Booten)
sudo systemctl start mosp             # wieder starten
sudo systemctl restart mosp           # neu starten, z. B. nach einem Update
sudo systemctl disable mosp           # beim Booten nicht mehr starten
```

```{warning}
Die serielle Schnittstelle kann immer nur von **einem** Programm benutzt werden. Läuft der Service,
bricht `./run.sh` mit einem Fehler ab, weil der serielle Port schon belegt ist. Vor dem Start von
Hand also den Service anhalten: `sudo systemctl stop mosp`.

Welches Programm den Port belegt, zeigt `sudo lsof /dev/serial0`. Ist dort ein anderer Service
zu sehen (z. B. von einer älteren Installation), zeigt `systemctl list-units --type=service`
alle laufenden Services.
```

## Aktualisieren

```bash
cd ~/mosp/mosp_controller
git pull
./setup_local.sh          # die gespeicherte ID wird als Vorgabe angeboten
sudo systemctl restart mosp
```

Hat sich `mosp.service` geändert, die Datei wie oben erneut kopieren und
`sudo systemctl daemon-reload` ausführen.

```{note}
GUI und Raspberry Pi sollten immer auf demselben Stand sein - nach einem Update also auch auf dem
PC `git pull` und `uv sync` ausführen.
```
