# Überblick

Die **MOSP** (Mobile Sensorplattform) ist ein kleines Fahrzeug mit Differentialantrieb: zwei
angetriebene Räder, ein Stützrad und mehrere Sensoren (Ultraschall, Beschleunigungssensor, Drehzahl
der Räder). Ein **Mikrocontroller** steuert die Motoren und liest die Sensoren. Er ist über eine
serielle Schnittstelle mit einem **Raspberry Pi** verbunden, auf dem diese Software läuft.

```mermaid
flowchart LR
    subgraph MOSP
        MC[Mikrocontroller<br/>Motoren, Sensoren]
        subgraph Pi[Raspberry Pi]
            C[mosp-controller]
            B[(MQTT-Broker)]
        end
        MC <-- seriell --> C
        C <--> B
    end
    subgraph PC
        G[mosp-gui]
        N[eigene Nodes]
    end
    B <-- WLAN --> G
    B <-- WLAN --> N
```

## Die Bestandteile

`mosp-controller`
: läuft auf dem Raspberry Pi. Er übersetzt zwischen dem Mikrocontroller und dem Netzwerk, überwacht
  die Sicherheit (Notstopp) und führt weitere Bausteine aus, z. B. die Hinderniserkennung.

MQTT-Broker
: läuft ebenfalls auf dem Raspberry Pi. Über ihn tauschen alle Programme Nachrichten aus - auf der
  MOSP selbst und über WLAN mit dem PC.

`mosp-gui`
: die Fernsteuerung auf dem PC: Fahren mit Joystick, Sensorwerte ansehen, Modus wählen, Notstopp.

## Wichtige Begriffe

Plattform-ID
: Name einer MOSP, z. B. `mosp01`, vom Betreuer vergeben (auch Geräte-ID). Sie ist der Hostname des
  Raspberry Pi und Teil aller Nachrichten-Adressen. So können mehrere Plattformen ein Netzwerk teilen.

MQTT, Topic, Nachricht
: MQTT ist ein Protokoll nach dem Prinzip *Publish/Subscribe*: Ein Programm *veröffentlicht*
  Nachrichten auf einem **Topic** (einer Adresse wie `mosp/mosp01/sensor/ultrasonic`), und alle
  Programme, die dieses Topic *abonniert* haben, erhalten sie. Sender und Empfänger müssen sich
  dabei nicht kennen. Alle Topics stehen in der [Topic-Referenz](../generated/topics.md).

Node
: ein Baustein der Software, der genau eine Aufgabe erledigt, z. B. Hindernisse erkennen. Ein Node
  kommuniziert nur über Nachrichten - deshalb kann er auf dem Raspberry Pi oder auf dem PC laufen.
  Eigene Nodes sind der übliche Weg, die MOSP in einem Projekt zu erweitern.

## Wie geht es weiter?

1. [Installation auf dem PC](installation.md)
2. [Raspberry Pi einrichten](raspberry_pi.md): SD-Karte beschreiben und vorbereiten, Setup-Skript ausführen
3. [Erste Fahrt](erste_fahrt.md)
4. [Sicherheit](sicherheit.md) - **bitte vor der ersten Fahrt lesen**
5. [Nächste Schritte](naechste_schritte.md): eigene Nodes entwickeln
