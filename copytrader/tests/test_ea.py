"""Ganze Kette: Telegram-Text -> Copier -> Datei -> EA-Code -> simulierter Broker."""
import re, shutil, subprocess, time
from pathlib import Path
import pytest
from copytrader import BRIDGE, Bridge, Copier

HERE = Path(__file__).parent
CHAT = -1001234567890
GOLD = "XAUUSD BUY 2650\nSL 2640\nTP1 2655\nTP2 2660"
BUY, SELL, BUY_LIMIT, SELL_LIMIT, BUY_STOP, SELL_STOP = range(6)

@pytest.fixture(scope="session")
def binary(tmp_path_factory):
    if not shutil.which("g++"):
        pytest.skip("g++ fehlt")
    d = tmp_path_factory.mktemp("ea")
    src = (HERE.parent / "JimBeamCopier.mq5").read_text()
    src = re.sub(r"^#(property|include).*$", "", src, flags=re.M)
    src = re.sub(r"^input ", "", src, flags=re.M)
    src = re.sub(r"\b(string|double|long) (\w+)\[\];", r"Arr<\1> \2;", src)
    src = re.sub(r'"(?:[^"\\]|\\.)*"', lambda m: f"string({m[0]})", src)
    (d / "ea.inc").write_text(src)
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Wno-misleading-indentation", "-Werror", f"-I{HERE}", f"-I{d}",
                    str(HERE / "runner.cpp"), "-o", str(d / "r")], check=True)
    return d / "r"

class World:
    def __init__(self, binary, tmp, mode="live"):
        self.bridge = Bridge(tmp / BRIDGE)
        self.copier = Copier({}, self.bridge, tmp / "state.json")
        self.p = subprocess.Popen([str(binary), str(tmp), mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.n = 0
        self.run()
    def cmd(self, s):
        self.p.stdin.write(s + "\n"); self.p.stdin.flush()
    def run(self):
        self.cmd("run"); rows = []
        while (l := self.p.stdout.readline().split()) != ["end"]:
            assert l, "EA abgestuerzt"
            rows.append((l[0], l[1], int(l[2]), *map(float, l[3:])))
        self.out = list(self.bridge.results())
        return rows
    def msg(self, text, id=None, age=0, **kw):
        self.n += 1
        self.note = self.copier.handle(CHAT, id or self.n, text, time.time() - age, **kw)
        return self.run()

@pytest.fixture
def w(binary, tmp_path):
    x = World(binary, tmp_path); yield x; x.p.kill()

def test_market_split_and_risk(w):
    rows = w.msg(GOLD)   # Risiko 50 $, SL-Abstand 10.2 -> 0.049 Lot -> 2 x 0.02
    assert rows == [("pos","XAUUSD.r",BUY,.02,2650.2,2640,2655), ("pos","XAUUSD.r",BUY,.02,2650.2,2640,2660)]
    assert "EROEFFNET" in w.out[0]

def test_test_mode(binary, tmp_path):
    x = World(binary, tmp_path, "test")
    assert x.msg(GOLD) == [] and "TEST, nicht gehandelt: BUY XAUUSD.r" in x.out[0]
    x.p.kill()

@pytest.mark.parametrize("text,type_,price", [
    ("GOLD BUY 2645 SL 2635 TP 2655", BUY_LIMIT, 2645),
    ("GOLD BUY 2660 SL 2650 TP 2670", BUY_STOP, 2660),
    ("GOLD SELL 2655-2658 SL 2665 TP 2640", SELL_LIMIT, 2655),
    ("GOLD SELL 2640 SL 2648 TP 2630", SELL_STOP, 2640),
    ("GOLD SELL LIMIT 2651 SL 2660 TP 2640", SELL_LIMIT, 2651),
    ("GOLD BUY LIMIT 2649.9 SL 2640 TP 2660", BUY_LIMIT, 2649.9)])
def test_pending(w, text, type_, price):
    (r,) = w.msg(text); assert (r[0], r[2], r[4]) == ("ord", type_, price)

def test_zone_and_open_tp(w):
    rows = w.msg("GOLD SELL 2648-2652 SL 2660 TP1 2640 TP2 OPEN")
    assert [(r[0], r[2], r[6]) for r in rows] == [("pos", SELL, 2640), ("pos", SELL, 0)]

@pytest.mark.parametrize("setup,text,why", [
    ("", "GOLD BUY SL 2655 TP 2670", "hinter dem SL"),
    ("", "GOLD BUY SL 2640 TP1 2650.1 TP2 2660", "schon erreicht"),
    ("", "GOLD BUY SL 1640 TP 1660", "passen nicht zum Markt"),
    ("", "GOLD BUY STOP 2640 SL 2630 TP 2660", "zu weit"),
    ("", "GBPUSD BUY SL 1.20 TP 1.30", "nicht gefunden"),
    ("tick 2650 2653", GOLD, "Spread"),
    ("balance 1000", GOLD, "Mindestlot"),
    ("today -160", GOLD, "Tagesverlust"),
    ("allowed 0", GOLD, "ausgeschaltet"),
    ("shift 120", GOLD, "zu alt")])
def test_ea_rejects(w, setup, text, why):
    if setup: w.cmd(setup)
    assert w.msg(text) == [] and why in w.out[0], w.out

def test_small_account_fewer_legs(w):
    w.cmd("balance 2100")
    assert len(w.msg(GOLD)) == 1 and "nur die ersten 1" in w.out[0]

def test_no_duplicates(w, tmp_path):
    w.msg(GOLD, id=5)
    assert len(w.msg(GOLD, id=5)) == 2
    w.copier.state.clear()                       # verlorene state.json: EA erkennt es trotzdem
    assert len(w.msg(GOLD, id=5)) == 2 and "bereits gehandelt" in w.out[0]
    assert Copier({}, w.bridge, tmp_path / "state.json").state

def test_max_signals(w):
    for _ in range(3): w.msg(GOLD)
    assert len(w.msg(GOLD)) == 6 and "schon 3 Signale" in w.out[0]

def test_partial_failure_is_reported(w):
    w.cmd("reject 1"); assert len(w.msg(GOLD)) == 1 and "nur 1 von 2" in w.out[0]

def test_commands(w):
    w.msg(GOLD, id=1); w.msg(GOLD, id=2)
    w.cmd("tick 2654 2654.2")
    rows = w.msg("SL to BE", reply_to=1)
    assert [r[5] for r in rows] == [2650.2, 2650.2, 2640, 2640]
    assert [r[5] for r in w.msg("Move SL to 2645", reply_to=2)] == [2650.2, 2650.2, 2645, 2645]
    assert len(w.msg("Close now", reply_to=1)) == 2
    assert len(w.msg("Close now")) == 2          # ohne Antwort-Bezug: nichts tun
    w.msg("close half", reply_to=2); assert "nicht eindeutig" in w.note

def test_cancel_pending(w):
    w.msg("GOLD BUY 2645 SL 2635 TP 2655", id=1)
    assert w.msg("cancel", reply_to=1) == []

def test_pending_expires(w):
    w.msg("GOLD BUY 2645 SL 2635 TP 2655"); w.cmd("shift 90000")
    assert w.run() == [] and "abgelaufen" in w.out[0]

def test_edits(w):
    assert w.msg("GOLD BUY 2650", id=1) == [] and "kein Stop-Loss" in w.note
    assert len(w.msg(GOLD, id=1, edited=True, age=120)) == 2
    w.msg(GOLD + " ", id=1, edited=True); assert w.note is None
    rows = w.msg(GOLD.replace("2640", "2642").replace("2660", "2665"), id=1, edited=True)
    assert [r[5:] for r in rows] == [(2642, 2655), (2642, 2665)]
    w.msg(GOLD.replace("BUY", "SELL").replace("2640","2670").replace("2655","2645").replace("2660","2641"), id=1, edited=True)
    assert "selbst pruefen" in w.note

def test_old_messages(w):
    assert w.msg(GOLD, age=90) == [] and "schon 90 s alt" in w.note
    assert w.msg(GOLD, age=90000, edited=True) == [] and w.note is None

@pytest.mark.parametrize("balance,golden,quant", [(4999.99, 2, 0), (5000, 0, 2), (10000, 0, 2)])
def test_balance_routing(w, balance, golden, quant):
    from copytrader import ROUTES
    w.cmd(f"balance {balance}")
    n = 0
    for route, want in zip(ROUTES, (golden, quant)):
        rows = w.msg(GOLD, source=route)
        assert len(rows) - n == want, w.out
        assert want or f"{route['name']} gilt nicht" in w.out[0]
        n = len(rows)
