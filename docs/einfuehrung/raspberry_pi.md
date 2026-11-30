# Raspberry Pi einrichten

Bei den MOSPs im Labor ist das meist schon erledigt. Diese Seite beschreibt, wie ein Raspberry Pi
neu eingerichtet oder aktualisiert wird.

Auf dem Raspberry Pi wird **pip** statt uv verwendet: Der Raspberry Pi Zero W hat einen älteren
Prozessor (armv6), für den einige Pakete nur auf [piwheels.org](https://www.piwheels.org) fertig
übersetzt bereitstehen.

## Neu einrichten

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

## Automatisch beim Booten starten

```bash
sudo cp mosp.service /etc/systemd/system/
sudo systemctl enable --now mosp
```

Status und Ausgaben des Controllers ansehen:

```bash
systemctl status mosp
journalctl -u mosp -f
```

## Aktualisieren

```bash
cd ~/mosp/mosp_controller
git pull
./setup_local.sh          # die gespeicherte ID wird als Vorgabe angeboten
sudo systemctl restart mosp
```

```{note}
GUI und Raspberry Pi sollten immer auf demselben Stand sein - nach einem Update also auch auf dem
PC `git pull` und `uv sync` ausführen.
```
