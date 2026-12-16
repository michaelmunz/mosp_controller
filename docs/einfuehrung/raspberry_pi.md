# Raspberry Pi einrichten

Der Raspberry Pi Zero W der MOSP wird in drei Schritten eingerichtet:

1. Mit dem **[Raspberry Pi Imager](https://www.raspberrypi.com/software/)** das offizielle Raspberry Pi OS auf die SD-Karte schreiben.
2. Die SD-Karte auf dem PC **vorbereiten**: Danach meldet der Raspberry Pi schon beim ersten Start
   seine IP-Adresse über [ntfy](https://ntfy.sh).
3. Auf dem eigenen PC das **Setup-Skript** mit dieser IP-Adresse starten. Es verbindet sich per SSH
   mit dem Raspberry Pi und richtet dort alles ein: Pakete, serielle Schnittstelle, MQTT-Broker,
   Controller als Service.

Voraussetzungen:

- Die [Installation auf dem PC](installation.md) ist erledigt: uv ist installiert und das Repository
  geklont, siehe [uv installieren und Projekt einrichten](installation.md#1-uv-installieren-und-projekt-einrichten).
  Die Skripte der Schritte 2 und 3 liegen im Repository.
- Vom Betreuer die **Geräte-ID** der MOSP, z. B. `mosp01`.
- Ein **WLAN mit 2,4 GHz**, in dem PC und Raspberry Pi sind. Der Raspberry Pi Zero W kann kein
  5 GHz und kein eduroam (WPA2-Enterprise) - z. B. das Labor-WLAN, WLAN zuhause oder ein Hotspot.

## 1. SD-Karte beschreiben

Den Raspberry Pi Imager von der Download-Seite <https://www.raspberrypi.com/software/> herunterladen, installieren und starten:

| Auswahl | Einstellung |
|---|---|
| Gerät | **Raspberry Pi Zero** (der Zero W gehört dazu) |
| Betriebssystem | Raspberry Pi OS (other) → **Raspberry Pi OS Lite (32-bit)**, die aktuelle Version (Debian Trixie), nicht „Legacy“ |
| Speicher | die SD-Karte |

Danach fragt der Imager nach den **Einstellungen** (Anpassung). Dort eintragen:

| Einstellung | Wert |
|---|---|
| Hostname | die **Geräte-ID**, z. B. `mosp01` |
| Benutzername | **`pi`** |
| Passwort | frei wählen - und merken |
| WLAN | Name (SSID), Passwort und Land `DE` des 2,4-GHz-WLANs |
| Zeitzone / Tastatur | `Europe/Berlin` / `de` |
| SSH | **aktivieren**, Anmeldung mit Passwort |

```{important}
Der Hostname **ist** die Geräte-ID: Unter diesem Namen meldet sich die MOSP später in der GUI
(Topics `mosp/<geräte-id>/...`). Erlaubt sind nur Kleinbuchstaben, Ziffern und `-` (nicht am Anfang
oder Ende), **kein** `_`. Eine falsche ID lässt sich nur durch neues Beschreiben der SD-Karte oder mit
`sudo raspi-config` ändern - danach das Setup erneut ausführen.
```

Dann die SD-Karte schreiben lassen. Der Imager wirft sie danach aus - sie kommt aber noch **nicht**
in den Raspberry Pi.

## 2. SD-Karte vorbereiten

Die SD-Karte wieder in den PC stecken. Sie erscheint als Laufwerk **`bootfs`**.

```{warning}
Windows meldet eventuell, dass ein weiteres Laufwerk formatiert werden muss. Das ist die
Linux-Partition der SD-Karte, die Windows nicht lesen kann: **Abbrechen**, auf keinen Fall formatieren.
```

Im Projektordner `mosp_controller` zuerst den aktuellen Stand holen, dann das Skript starten:

```bash
git pull
uv run provisioning/prepare_sd.py
```

Das Skript sucht das Laufwerk `bootfs` selbst. Findet es keins oder mehrere, das Laufwerk angeben,
z. B. `uv run provisioning/prepare_sd.py E:` (Windows), `/Volumes/bootfs` (macOS) oder
`/media/<benutzer>/bootfs` (Linux). Es liest die Geräte-ID aus den Einstellungen des Imagers und gibt
den **ntfy-Link** aus:

```text
======================================================================
 IP notification:  https://ntfy.sh/thu-mosp-mosp01-3f9a1c7b2e4d

 WRITE DOWN THIS LINK and open it in the browser or subscribe to it in the
 ntfy app. A few minutes after switching it on, the Pi sends 'Neue IP: ...'.
 ...
```

**Den Link abschreiben** und im Browser öffnen oder in der App [ntfy](https://ntfy.sh) abonnieren.
Der Link ist geheim: Wer ihn kennt, sieht die IP-Adressen - nicht weitergeben.

Dann die SD-Karte **sicher auswerfen**, in den Raspberry Pi stecken und ihn einschalten. Der **erste
Start dauert mehrere Minuten**. Danach kommt über den ntfy-Link die Nachricht „Neue IP: ...“.

```{note}
Das Skript verändert das Image nicht. Es legt nur eine zusätzliche Datei `vendor-data` auf die
SD-Karte, die beim ersten Start die IP-Benachrichtigung einrichtet. Wurde der Schritt vergessen,
geht es trotzdem weiter: Die IP-Adresse steht dann in der Geräteliste des Routers oder Hotspots
(siehe [IP-Adresse finden](#ip-adresse-finden)), und das Setup richtet die Benachrichtigung ein.
```

## 3. Setup-Skript ausführen

Das Setup-Skript braucht die **IP-Adresse** aus der ntfy-Nachricht. Im Projektordner
`mosp_controller` starten - `<IP-Adresse>` durch die echte Adresse ersetzen, z. B. `192.168.1.23`:

```bash
uv run provisioning/setup_pi.py <IP-Adresse>
```

Das funktioniert gleich unter **Windows** (PowerShell), **macOS** und **Linux**. Das Skript

1. wartet, bis der Raspberry Pi per SSH erreichbar ist (bis zu 15 Minuten, falls der erste Start
   noch nicht fertig ist),
2. verbindet sich als Benutzer `pi` - dabei wird nach dem **Passwort aus dem Imager** gefragt,
   eventuell ein zweites Mal (für `sudo`),
3. lädt das Setup auf den Raspberry Pi und zeigt seine Ausgaben an.

Das Setup dauert auf dem Raspberry Pi Zero W **15 bis 30 Minuten**. Am Ende steht eine Zusammenfassung:

```text
======================================================================
 MOSP 'mosp01' is set up.

   IP address:       192.168.1.23
   Hostname:         mosp01.local   (does not work in every network)
   IP notification:  https://ntfy.sh/thu-mosp-mosp01-3f9a1c7b2e4d

 WRITE DOWN THIS LINK. ...
======================================================================
>>> Press Enter to reboot now (n + Enter: reboot later with 'sudo reboot'):
```

Der ntfy-Link ist derselbe wie aus Schritt 2 (falls Schritt 2 ausgelassen wurde: **jetzt
abschreiben**). Dann mit Enter den Neustart bestätigen.
Nach dem Neustart läuft der Controller automatisch. Weiter geht es mit
[Verbindung zur MOSP einstellen](installation.md#2-verbindung-zur-mosp-einstellen) und der
[ersten Fahrt](erste_fahrt.md).

In Netzen, die mDNS erlauben, geht statt der IP-Adresse auch die Geräte-ID:
`uv run provisioning/setup_pi.py mosp01` (das Skript hängt `.local` an). Alle Optionen zeigt
`uv run provisioning/setup_pi.py --help`.

## IP-Adresse finden

Das Setup-Skript und die GUI brauchen die IP-Adresse des Raspberry Pi. Sie kann sich nach jedem
Neustart oder in einem anderen WLAN ändern. Möglichkeiten, sie herauszufinden:

- **ntfy-Link** von `prepare_sd.py` (bzw. aus der Zusammenfassung des Setups): im Browser öffnen
  oder in der App [ntfy](https://ntfy.sh) abonnieren. Der Raspberry Pi schickt nach jedem Start und
  bei jeder Änderung eine Nachricht „Neue IP: ...“. Der Link ist geheim: Wer ihn kennt, sieht die
  IP-Adressen - nicht weitergeben.
- **Router oder Hotspot**: Die Liste der verbundenen Geräte zeigt den Raspberry Pi mit seinem
  Hostnamen (= Geräte-ID).
- **Hostname**: `ping mosp01.local`. Funktioniert nur, wenn das Netz mDNS erlaubt - in Hochschulnetzen
  oft nicht.

## Typische Probleme

Keine ntfy-Nachricht „Neue IP: ...“
: Der erste Start dauert mehrere Minuten, bei falscher Uhrzeit des Raspberry Pi (er hat keine
  eingebaute Uhr) noch etwas länger - bis zu 10 Minuten warten. Kommt nichts: Sind die WLAN-Daten
  im Imager richtig, und ist es ein 2,4-GHz-WLAN mit Internetzugang? Wurde `prepare_sd.py` vor dem
  ersten Start ausgeführt (danach wirkt es nicht mehr)? Die IP-Adresse steht auch in der Geräteliste
  des Routers oder Hotspots.

`no SD card with the partition 'bootfs' found` (`prepare_sd.py`)
: Die SD-Karte nach dem Schreiben noch einmal einstecken - der Imager wirft sie aus. Hilft das
  nicht, das Laufwerk angeben, z. B. `uv run provisioning/prepare_sd.py E:`.

`no user-data` / `no hostname in user-data` (`prepare_sd.py`)
: Im Imager wurden keine Einstellungen eingetragen, oder es wurde nicht Raspberry Pi OS Trixie
  gewählt. SD-Karte neu beschreiben, siehe [SD-Karte beschreiben](#1-sd-karte-beschreiben).

`The name 'mosp01.local' cannot be resolved`
: Es wurde die Geräte-ID statt der IP-Adresse angegeben, und das Netz leitet mDNS (`.local`) nicht
  weiter - oder PC und Raspberry Pi sind in verschiedenen Netzen. Die IP-Adresse verwenden (siehe
  [IP-Adresse finden](#ip-adresse-finden)). Unter Linux braucht `.local` die
  Pakete `avahi-daemon` und `libnss-mdns`.

`The Pi does not answer`
: IP-Adresse richtig? Raspberry Pi eingeschaltet? Erster Start noch nicht fertig? WLAN-Daten im Imager richtig, und ist
  es ein 2,4-GHz-WLAN? Bei falschen WLAN-Daten die SD-Karte neu beschreiben.

`The Pi answers, but refuses SSH connections`
: SSH wurde im Imager nicht aktiviert - SD-Karte neu beschreiben. Kurz nach dem Einschalten kann das
  auch noch der erste Start sein: einige Minuten warten und erneut versuchen.

`The host key of '<IP-Adresse>' has changed`
: Normal nach dem Neubeschreiben der SD-Karte: Der Raspberry Pi hat einen neuen Schlüssel. Den alten
  entfernen und das Skript erneut starten:

  ```bash
  ssh-keygen -R <IP-Adresse>
  ```

  Wurde die Geräte-ID verwendet, entsprechend `ssh-keygen -R mosp01.local`.

`Permission denied` bei der Passwortabfrage
: Benutzername oder Passwort stimmen nicht mit den Einstellungen im Imager überein. Der Benutzername
  ist `pi`; ein anderer kann als zweites Argument angegeben werden:
  `uv run provisioning/setup_pi.py <IP-Adresse> meinname`.

`the hostname '...' is not a valid device id`
: Im Imager wurde ein ungültiger Hostname eingetragen (z. B. mit `_` oder mit `-` am Anfang oder Ende).
  SD-Karte mit der richtigen Geräte-ID neu beschreiben.

Verbindung während des Setups abgebrochen
: Das Setup läuft auf dem Raspberry Pi weiter. Das Skript einfach erneut starten - es zeigt dann die
  Ausgaben des laufenden Setups an. Oder direkt: `ssh -t pi@<IP-Adresse> sudo journalctl -fu mosp-provision`.

`SETUP FAILED in step ...`
: Die Zeilen davor nennen den Grund. Nach der Behebung das Skript erneut starten: Was schon
  eingerichtet ist, wird übersprungen. Hilft das nicht, die Ausgabe an den Betreuer schicken.

## Aktualisieren

Ein Update der Software auf dem Raspberry Pi ist dasselbe wie das Einrichten: auf dem PC

```bash
git pull
uv run provisioning/setup_pi.py <IP-Adresse>
```

Das Setup holt den neuesten Stand aus dem Repository und ändert nur, was nicht mehr aktuell ist.

```{note}
GUI und Raspberry Pi sollten immer auf demselben Stand sein - nach einem Update also auch auf dem
PC `uv sync` ausführen.
```

## Auf dem Raspberry Pi

Anmelden mit `ssh pi@<IP-Adresse>`. Die Software liegt unter
`/opt/mosp_controller`.

### Der Controller als Service

Der Controller läuft als **Service** `mosp`: Er startet beim Booten von selbst und nach einem Absturz
neu.

```bash
systemctl status mosp                 # läuft er?
journalctl -u mosp -f                 # Ausgaben live verfolgen, beenden mit Strg+C
sudo systemctl stop mosp              # anhalten (bis zum nächsten Booten)
sudo systemctl start mosp             # wieder starten
sudo systemctl restart mosp           # neu starten
```

### Von Hand starten

Zum Testen und Fehlersuchen den Controller direkt im Terminal starten:

```bash
sudo systemctl stop mosp
cd /opt/mosp_controller
./run.sh --loglevel DEBUG
```

Beenden mit `Strg+C`.

```{warning}
Die serielle Schnittstelle kann immer nur von **einem** Programm benutzt werden. Läuft der Service,
bricht `./run.sh` mit einem Fehler ab, weil der serielle Port schon belegt ist. Vor dem Start von
Hand also den Service anhalten (siehe oben).

Welches Programm den Port belegt, zeigt `sudo lsof /dev/serial0`.
```

### Was das Setup einrichtet

- Pakete `git`, `curl`, `python3-venv`, `mosquitto`, `cron` (kein Upgrade der übrigen Pakete)
- serielle Schnittstelle `/dev/serial0` für den Mikrocontroller; **Bluetooth ist dafür abgeschaltet**
- Python-Umgebung und Plattform-ID (= Hostname) unter `/opt/mosp_controller`
- MQTT-Broker Mosquitto, erreichbar aus dem Netzwerk (Port 1883, ohne Anmeldung)
- die Services `mosp` und `mosquitto` sowie die IP-Benachrichtigung über ntfy

```{note}
Mosquitto nimmt Verbindungen von jedem im Netzwerk ohne Anmeldung an - jeder im selben WLAN kann
die MOSP steuern. Das ist für das Labornetz gedacht, nicht für offene Netze.
```

Wie das Setup aufgebaut ist und wie man es erweitert, beschreibt der Developer Guide unter
[Provisioning](../guide/provisioning.md).
