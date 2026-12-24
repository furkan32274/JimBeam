# JimBeamEA – Trading-Bot für MetaTrader 5

> **Keine Gewinngarantie.** Ein Vorteil am Markt ist für diesen Bot nicht nachgewiesen.
> Erst Strategietester, dann Demokonto, dann höchstens Geld, dessen Verlust du verkraftest.

## Was der Bot macht

| | Phase 1 (ab 100 €) | Phase 2 (ab 500 €) |
|---|---|---|
| Methode | Scalping M5, Trend M15 | TBC-Fibonacci M15, Trend H1 |
| Einstieg | Rücksetzer an EMA 20, starke Schlusskerze, RSI über/unter 50 | siehe unten |
| Risiko je Trade | 5 % | 1,5 % |
| Ziel | 2 × Stop-Abstand | 2 × Stop-Abstand |

**TBC** ist kein einheitlich definierter Begriff. Umgesetzt ist:

- **T**rend: EMA 50/200 auf H1
- **B**reak: Das letzte Swing-Hoch bricht das vorherige (Short umgekehrt)
- **C**onfirmation: Rücksetzer in die Zone 50–78,6 %, dann **beide** Bestätigungen:
  1. Umkehrkerze (Engulfing oder Pin Bar)
  2. RSI dreht in Trendrichtung

Unter 350 € geht es zurück in Phase 1. Ab 10.000 € werden keine neuen Trades eröffnet.

**Schutz:** immer fester Stop-Loss, eine Position gleichzeitig, kein Martingale/Grid,
Tagesverlust-Stopp 12 %, Not-Aus bei 40 % Rückgang, max. 8 Trades/Tag, Spread-Filter,
Schließen vor dem Wochenende (dabei kann ein Trade vor 2:1 enden).
Nachrichtentermine erkennt der Bot nicht. Kurslücken können den Verlust über den Stop hinaus vergrößern.

## Installation

1. MT5: *Datei → Dateiordner öffnen* → `MQL5/Experts`, dort `JimBeamEA.mq5` ablegen.
2. Datei im MetaEditor öffnen, **F7** drücken (kompilieren).
3. **Strategietester** (Strg+R): EURUSD, M5, „Jeder Tick anhand realer Ticks“, Startkapital 100 EUR, mehrere Jahre.
4. Nur bei überzeugendem Ergebnis: Demokonto. EA auf einen EURUSD-Chart ziehen und *Algo-Trading* einschalten.

Die Handelszeiten gelten in **Serverzeit** des Brokers. Ein- und Auszahlungen verändern Höchststand
und Tageswert; danach einmal `InpResetState = true` setzen und anschließend wieder auf `false`.

## Testergebnisse

Der Code wurde mit einer C++-Testumgebung (`tests/`) ausgeführt, **nicht** mit MetaEditor oder dem MT5-Tester.

- EURUSD **H1**, Apr. 2017 – Feb. 2018 (inkl. 1 Pip Spread, 7 $/Lot Kommission):
  Phase 1: 100 → 104,87 €, 97 Trades. Phase 2: 1000 → 1048,27 €, 7 Trades.
  Zu wenig Daten und nicht die vorgesehenen Zeitrahmen, also **kein Beleg für Profitabilität**.
- Zufallskurse (M5, ca. 2 Jahre, 6 Läufe): Phase 1 endet jedes Mal im Not-Aus (61–70 € übrig).
  Ohne echten Marktvorteil verliert der Bot also durch die Kosten, wie jeder andere.

Monte-Carlo (`tests/chancen.py`, Kosten 0,1 R je Trade, max. 5000 Trades):

| Trefferquote bei 2:1 | 500 € erreicht | 10.000 € erreicht | Not-Aus |
|---|---|---|---|
| 33 % | 0,1 % | 0 % | 100 % |
| 36,7 % (Gewinnschwelle) | 2,4 % | 0 % | 100 % |
| 40 % | 11 % | 4 % | 96 % |
| 45 % | 45 % | 44 % | 56 % |
| 50 % | 77 % | 77 % | 23 % |

Die Tabelle nimmt volle 5 % Risiko an. Mit Hebel 1:30 und 100 € reicht die Margin auf EURUSD aber
nur für rund 0,02 Lot, bei 10 Pips Stop also etwa 2 % Risiko. Das Wachstum ist dann deutlich langsamer.

Tests ausführen:

```bash
tests/run.sh
```
