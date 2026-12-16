# Installation auf dem PC

Auf dem PC läuft die Fernsteuerung `mosp-gui`. Die Installation funktioniert unter Windows, Linux
und macOS.

## 1. uv installieren und Projekt einrichten

Das Projekt verwendet [uv](https://docs.astral.sh/uv/) für Python und alle benötigten Pakete.
uv installiert bei Bedarf auch die passende Python-Version. Zuerst uv installieren:

```bash
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Linux / macOS
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Danach ein **neues Terminal** öffnen, damit der Befehl `uv` gefunden wird. Dort das Projekt
herunterladen und einrichten:

```bash
git clone https://github.com/michaelmunz/mosp_controller.git
cd mosp_controller
uv sync
```

`uv sync` legt im Projektordner eine virtuelle Umgebung `.venv` an und installiert alles, was
gebraucht wird - auch die Befehle `mosp-gui`, `mosp-remote-cli` und `mosp-node`.

## 2. Verbindung zur MOSP einstellen

Die GUI muss wissen, unter welcher IP-Adresse der Raspberry Pi der MOSP erreichbar ist:

1. Die Datei `src/mosp_controller/cfg/config_remote_example.ini` kopieren nach
   `src/mosp_controller/cfg/config_remote.ini`.
2. In der Kopie bei `host` die IP-Adresse des Raspberry Pi eintragen (wie man sie findet, steht
   unter [Raspberry Pi einrichten](raspberry_pi.md#ip-adresse-finden)):

   ```ini
   [MQTT]
   host = 192.168.1.235
   port = 1883
   ```

Die Datei `config_remote.ini` ist nur für den eigenen PC gedacht und wird nicht in git eingecheckt.

## 3. GUI starten

```bash
uv run mosp-gui
```

PC und MOSP müssen dafür im selben Netzwerk sein. Wie es weitergeht, steht unter
[Erste Fahrt](erste_fahrt.md).
