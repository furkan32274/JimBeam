import pytest
from signal_parser import ParseError, parse_command, parse_signal

OK = [
 ("XAUUSD BUY NOW 2650-2647\nSL 2640\nTP1 2655\nTP2 2660\nTP3 open", ("buy","XAUUSD","auto",2647,2650,2640,[2655,2660,0])),
 ("🔥 GOLD SELL @ 2650.50 🔥\nStop Loss: 2,660.00\nTake profit 1: 2640\nTake Profit 2: 2630", ("sell","XAUUSD","auto",2650.5,2650.5,2660,[2640,2630])),
 ("EUR/USD Long\nEinstieg: 1,0850\nSL: 1,0800\nTP: 1,0900/1,0950", ("buy","EURUSD","auto",1.085,1.085,1.08,[1.09,1.095])),
 ("Buy Gold 2650/47 sl 2640 tp 2655, 2660, 2665", ("buy","XAUUSD","auto",2647,2650,2640,[2655,2660,2665])),
 ("NAS100 sell limit 25.430 SL 25.500 TP1️⃣ 25.350 TP2️⃣ 25.200", ("sell","US100","limit",25430,25430,25500,[25350,25200])),
 ("#US30 BUY STOP 42150\nSTOP LOSS 42000\nTP 42400", ("buy","US30","stop",42150,42150,42000,[42400])),
 ("GBPJPY SELL NOW\nSL 191.500\nTP 190.200", ("sell","GBPJPY","auto",0,0,191.5,[190.2])),
 ("**BUY EURUSD**\nTP 1.0900\nTP 1.0950\nSL 1.0800", ("buy","EURUSD","auto",0,0,1.08,[1.09,1.095])),
 ("XAUUSD buy 2650\nTP1: 2655\nSL: 2640\nWhen TP1 hit move SL to BE. Risk 1%", ("buy","XAUUSD","auto",2650,2650,2640,[2655])),
 ("GOLD SELL ZONE 2698 - 2703\nSL - 2710\nTP - 2690", ("sell","XAUUSD","auto",2698,2703,2710,[2690])),
 ("Buy gold 2698/03 sl 2690 tp 2710", ("buy","XAUUSD","auto",2698,2703,2690,[2710])),
 ("XAUUSD BUY 4,325\nSL 4,310\nTP1. 4,335\nTP2. 4,350", ("buy","XAUUSD","auto",4325,4325,4310,[4335,4350])),
 ("USDJPY BUY 151,250 SL 150,900 TP 151,900", ("buy","USDJPY","auto",151.25,151.25,150.9,[151.9])),
 ("BUY 2650 SL 2640 TP 2660", ("buy","XAUUSD","auto",2650,2650,2640,[2660])),
]
@pytest.mark.parametrize("text,want", OK)
def test_ok(text, want):
    s = parse_signal(text, "XAUUSD" if text.startswith("BUY 2650") else None)
    assert (s.side, s.symbols[0], s.kind, s.entry_lo, s.entry_hi, s.sl, s.tps) == want

@pytest.mark.parametrize("text", [
 "Guten Morgen Trader! Heute NFP um 14:30", "Gold looks bullish today", "XAUUSD BUY TP1 HIT ✅ +50 pips",
 "GOLD buy closed at 2655, SL was 2640", "Join VIP now 50% off", "TP2 2660 reached on gold buy"])
def test_no_signal(text):
    assert parse_signal(text) is None

@pytest.mark.parametrize("text", [
 "XAUUSD BUY 2650 TP 2660", "XAUUSD BUY 2650 SL 2640", "XAUUSD BUY 2650 SL 2660 TP 2670",
 "XAUUSD BUY 2650 SL 2640 TP 2645", "XAUUSD SELL 2650 SL 2660 TP 2670", "EURUSD BUY SL 50 pips TP 100 pips",
 "XAUUSD BUY or SELL 2650 SL 2640 TP 2660", "XAUUSD EURUSD BUY SL 2640 TP 2660",
 "XAUUSD BUY 2650 2645 2641 SL 2640 TP 2660", "XAUUSD BUY 2650 SL 2640 TP 26600", "GOLD buy limit SL 2640 TP 2660",
 "XAUUSD BUY 26500 SL 2640 TP 2660", "XAUUSD BUY @ 265 SL 2640 TP 2660",
 "XAUUSD BUY 2650 SL 2640 SL 2630 TP 2660", "XAUUSD BUY 2650 SL 2640 TP 2655,2660"])
def test_rejected(text):
    with pytest.raises(ParseError):
        parse_signal(text)

@pytest.mark.parametrize("text,want", [
 ("Close now!", ("close",0)), ("Bitte alles schließen", ("close",0)), ("SL to BE", ("breakeven",0)),
 ("Move stop loss to breakeven", ("breakeven",0)), ("SL auf Einstieg", ("breakeven",0)),
 ("Move SL to 2652", ("sl",2652)), ("cancel this", ("cancel",0)),
 ("Close half and SL to BE", ("unclear",0)), ("don't close yet", ("unclear",0)), ("close 50%", ("unclear",0)),
 ("Close when TP1 hit", ("unclear",0))])
def test_command(text, want):
    c = parse_command(text, "XAUUSD")
    assert (c.action, c.price) == want

@pytest.mark.parametrize("text", ["TP1 hit ✅", "this will be great", "SL hit", "running nicely +40 pips"])
def test_no_command(text):
    assert parse_command(text, "XAUUSD") is None
