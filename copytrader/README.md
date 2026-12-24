# Telegram-Copytrader für MetaTrader 5

Liest die Signale der Telegram-Gruppe **Beyond Signals** und führt sie in MT5 aus:

- Kontostand **unter 5.000**: nur **Golden Zone**
- Kontostand **ab 5.000**: nur **QuantX**

Zählt der Kontostand beim Eintreffen des Signals. Ändern: `ROUTES` in `copytrader.py`, danach `setup`.

```
Telegram  ->  copytrader.py  ->  Datei-Ordner  ->  JimBeamCopier (EA in MT5)  ->  Broker
```

**Risiko:** Automatischer Handel mit Echtgeld kann dein Geld vernichten. Der Copytrader
macht ein schlechtes Signal nicht besser. Keine Anlageberatung, keine Gewinngarantie.

## Einrichtung

Python 3.9+ und MT5 müssen auf demselben Rechner laufen (Windows, Mac oder Windows-VPS).
Das Konto muss ein Hedging-Konto sein. Unter Windows heißt der Befehl `python` statt `python3`.

**Windows-Kurzweg:** Python von python.org installieren ("Windows installer (64-bit)", nicht aus dem
Microsoft Store), dann `start_windows.bat` doppelklicken. Das ersetzt die Schritte 1, 3 und 5.

1. **Pakete installieren** (im Ordner `copytrader`):
   ```bash
   python3 -m pip install -r requirements.txt
   ```
2. **Telegram-Zugang holen:** Auf <https://my.telegram.org> einloggen, "API development tools",
   App anlegen. Du bekommst `api_id` und `api_hash`.
3. **Einrichten:** Login, dann sucht das Programm Golden Zone und QuantX, zeigt die
   letzten Signale zur Kontrolle und installiert unter Windows den EA.
   ```bash
   python3 copytrader.py setup
   ```
4. **EA installieren** (nur falls Schritt 3 es nicht konnte): In MT5 *Datei > Datenordner öffnen*, `JimBeamCopier.mq5` nach
   `MQL5/Experts` kopieren, im MetaEditor öffnen und mit F7 kompilieren (0 Fehler).
   In jedem Fall: EA auf **einen** beliebigen Chart ziehen, *Algo-Trading* einschalten.
5. **Starten:**
   ```bash
   python3 copytrader.py start
   ```

`config.json` und `telegram.session` sind der Schlüssel zu deinem Telegram-Konto.
Niemals weitergeben oder hochladen (sie stehen in `.gitignore`).

## Vom Test zum Echtgeld

1. Der EA startet im Modus **TEST**: Er meldet, was er handeln würde, sendet aber nichts.
2. Demokonto, Modus **HANDELN**: ein paar Tage mit den echten Signalen vergleichen.
3. Echtgeldkonto, Modus **HANDELN**.

## Was genau passiert

| Im Signal | Ausführung |
|---|---|
| Kein Preis / "NOW" | sofort zum Marktpreis |
| Preis oder Zone | Markt, wenn der Kurs dort ist (Toleranz 20 % des SL-Abstands), sonst wartende Order |
| LIMIT / STOP | wartende Order am genannten Preis |
| Mehrere TPs | je TP eine eigene Position, "open" = ohne TP |
| Signal bearbeitet | SL/TP werden angepasst (bei gleicher Anzahl TPs) |
| Antwort auf das Signal: "close", "cancel", "SL to BE", "SL 2650" | wird ausgeführt |

**Lotgröße:** wird aus deinem Risiko berechnet (`InpRiskPct`, 0,5 % je Signal für alle TPs zusammen).
Lot-Angaben im Signal werden ignoriert, sie passen zum Konto des Anbieters und nicht zu deinem.

**Nicht gehandelt** wird bei: fehlendem SL oder TP, SL/TP in Pips, widersprüchlichen Zahlen,
Signalen älter als 60 s, zu hohem Spread, mehr als 3 offenen Signalen, erreichtem
Tagesverlust-Stopp (2 %, offenes Risiko zählt mit). In Gruppen zählen nur Nachrichten von Admins.
Jede Ablehnung wird dir in "Gespeicherte Nachrichten" mit Grund gemeldet.

**Nicht unterstützt:** Signale als Bild, Signale auf mehrere Nachrichten verteilt, Teilschließungen
("close half") und Anweisungen ohne Antwort-Bezug. Unklare Antworten auf ein Signal werden dir gemeldet.

So prüfst du, wie ein Text verstanden wird:

```bash
python3 copytrader.py check "XAUUSD BUY 2650 SL 2640 TP 2660"
```

## Gut zu wissen

- Rechner, MT5 und `copytrader.py` müssen durchgehend laufen. Offene Trades behalten SL/TP auch ohne sie,
  aber neue Anweisungen kommen dann nicht an.
- Slippage: Der echte Einstieg kann vom Signal abweichen, der Verlust am SL kann größer als geplant sein.
- Prop-Firmen (z. B. FTMO) haben eigene Regeln zu Copytrading und EAs: vorher dort nachlesen.

## Tests

```bash
python3 -m pytest
```

Der EA-Code läuft dabei gegen einen simulierten Broker (g++ nötig). Das ersetzt weder
MetaEditor noch das Demokonto.
