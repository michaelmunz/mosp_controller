# Sicherheit

Die MOSP ist klein, aber ein fahrendes Gerät. Diese Regeln gelten für alle Versuche:

- Erste Versuche mit **aufgebockter** Plattform (Räder frei).
- Nur auf dem Boden fahren, nicht auf Tischen.
- Den **Notstopp** in der GUI immer im Blick haben.

## Was die Software zum Schutz tut

Notstopp
: Der Knopf NOTSTOP in der GUI (oder `s` in der Kommandozeile) stoppt die Motoren sofort. Die
  Plattform bleibt gestoppt, bis jemand sie ausdrücklich wieder freigibt - auch wenn der Grund
  inzwischen weg ist.

Verbindungsüberwachung (Heartbeat)
: Solange die GUI eine Plattform steuert, sendet sie fünfmal pro Sekunde ein Lebenszeichen. Kommt
  länger als eine Sekunde keines an - etwa weil das WLAN abbricht oder die GUI abstürzt -, hält die
  Plattform von selbst an. Danach muss sie in der GUI wieder freigegeben werden.

Hindernisvermeidung
: Im Modus „Hindernisvermeidung“ sperrt die Plattform die Vorwärtsfahrt, sobald ein Hindernis näher
  als 20 cm ist; fährt sie gerade vorwärts, hält sie an. Rückwärts und vom Hindernis weg kann sie
  weiterfahren. Frei wird die Vorwärtsfahrt erst wieder, wenn der Sensor mindestens 25 cm misst -
  kommen keine Messwerte mehr (z. B. weil der Sensor ausfällt), bleibt sie gesperrt. Die GUI zeigt
  die Sperre unter „Hindernisse“ an. Die Hindernisvermeidung ersetzt nicht die Aufmerksamkeit beim
  Fahren: Der Ultraschallsensor sieht nur nach vorne und erkennt nicht jedes Hindernis.

Motoren beim Start aus
: Startet der Controller auf dem Raspberry Pi (neu), werden zuerst beide Motoren auf 0 gesetzt.

```{warning}
Stürzt der Raspberry Pi während der Fahrt ab, kann die Software nicht mehr eingreifen. Dann hilft
nur noch der Hauptschalter der MOSP.
```

Wie das technisch umgesetzt ist, beschreibt der Abschnitt [Safety](../guide/safety.md) des
Developer Guide.
