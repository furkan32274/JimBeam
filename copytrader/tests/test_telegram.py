"""start() mit einem Ersatz-Client: Verdrahtung, Admin-Pruefung, keine Endlosschleife."""
import asyncio, datetime, json
from types import SimpleNamespace as NS
import copytrader

GOLD = "XAUUSD BUY 2650\nSL 2640\nTP 2655"

def test_start(tmp_path, monkeypatch):
    monkeypatch.setattr(copytrader, "CONFIG", tmp_path / "config.json")
    real = copytrader.Copier
    monkeypatch.setattr(copytrader, "Copier", lambda c, b: real(c, b, tmp_path / "state.json"))
    (tmp_path / "config.json").write_text(json.dumps({"api_id": 1, "api_hash": "x", "bridge_folder": str(tmp_path / "b"),
                                                      "sources": [{"name": "Golden Zone", "chat_id": -100, "topic_id": 5, "max_balance": 5000}]}))
    sent = []

    class Client:
        handlers = []
        async def start(self): pass
        async def send_message(self, to, text, parse_mode): sent.append((to, text))
        async def get_permissions(self, chat, user): return NS(is_admin=user == 7)
        def add_event_handler(self, f, e): self.handlers.append(f)
        async def run_until_disconnected(self):
            new, edit = self.handlers
            def ev(id, text, group=False, sender=None, topic=5):
                return NS(raw_text=text, id=id, chat_id=-100, is_group=group, sender_id=sender,
                          message=NS(date=datetime.datetime.now(datetime.timezone.utc), reply_to_msg_id=topic,
                                     reply_to=NS(forum_topic=True, reply_to_top_id=None, reply_to_msg_id=topic)))
            await new(ev(1, GOLD))
            await new(ev(2, GOLD, True, 8))       # normales Mitglied: ignorieren
            await new(ev(3, GOLD, True, 7))       # Admin
            await new(ev(4, "[Copytrader] " + GOLD))
            await new(ev(6, GOLD, topic=9))       # anderes Thema
            await edit(ev(1, GOLD.replace("2640", "2641")))
    monkeypatch.setattr(copytrader, "make_client", lambda cfg: Client())
    asyncio.run(copytrader.start())
    files = [f.read_text() for f in sorted((tmp_path / "b").glob("in_*"))]
    assert [f.split("\n")[0] for f in files] == ["action=open", "action=open", "action=modify"]
    assert "magic=7700010000000001\n" in files[0]
    assert all(to == "me" and t.startswith("[Copytrader]") for to, t in sent) and len(sent) == 4


def test_store_python():
    assert copytrader.is_store_python(r"C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.13_x64")
    assert not copytrader.is_store_python(r"C:\Users\me\AppData\Local\Programs\Python\Python313")


class Dialogs:
    """Ersatz-Client fuer die Suche nach Golden Zone / QuantX."""
    def __init__(self, dialogs, topics=(), messages=()):
        self.dialogs, self.topics, self.messages = dialogs, topics, messages
    async def iter_dialogs(self):
        for d in self.dialogs: yield d
    async def iter_messages(self, chat, limit, reply_to=None):
        for m in self.messages: yield NS(raw_text=m)
    async def __call__(self, request): return NS(topics=self.topics)

def dialog(id, name, forum=False):
    from telethon.tl.types import InputPeerChannel
    return NS(id=id, name=name, entity=NS(forum=forum), input_entity=InputPeerChannel(1, 1))

def test_find_topics():
    c = Dialogs([dialog(-1, "Familie"), dialog(-2, "BEYOND SIGNALS 💎", True)],
                [NS(id=3, title="🏆 Golden Zone"), NS(id=8, title="Quant X"), NS(id=1, title="General")])
    a, b = asyncio.run(copytrader.find_sources(c))
    assert (a["topic_id"], a["max_balance"], b["topic_id"], b["min_balance"]) == (3, 5000, 8, 5000)

def test_find_chats_and_text():
    c = Dialogs([dialog(-2, "Beyond Signals"), dialog(-5, "Golden Zone VIP")], messages=["QUANTX: BUY GOLD"])
    a, b = asyncio.run(copytrader.find_sources(c))
    assert a["chat_id"] == -5 and b["chat_id"] == -2 and b["by_text"]

def test_by_text_routing(tmp_path):
    src = [{"name": n, "chat_id": 1, "by_text": True} for n in ("Golden Zone", "QuantX")]
    c = copytrader.Copier({"sources": src}, None, tmp_path / "s.json")
    assert c.source_for(1, 1, "QUANT X\n" + GOLD, 1, None)["name"] == "QuantX"
    assert c.source_for(1, 1, GOLD, 1, None) is None
    c.state["1:1"] = {"source": "QuantX"}
    assert c.source_for(1, 1, "Close", 2, 1)["name"] == "QuantX"

def test_preview(capsys):
    c = Dialogs([], messages=[GOLD, "Hallo", "GOLD BUY 2650 TP 2660"])
    asyncio.run(copytrader.preview(c, {"name": "QuantX", "chat_id": 1}))
    out = capsys.readouterr().out
    assert "OK     BUY XAUUSD" in out and "kein Stop-Loss" in out

def test_install_ea(tmp_path, monkeypatch):
    mt5 = tmp_path / "MT5"; mt5.mkdir(); (mt5 / "metaeditor64.exe").touch()
    data = tmp_path / "MetaQuotes/Terminal/ABC"; (data / "MQL5/Experts").mkdir(parents=True)
    (data / "origin.txt").write_text(str(mt5), "utf-16")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    def compile_(args, **kw): (data / "MQL5/Experts/JimBeamCopier.ex5").touch()
    monkeypatch.setattr(copytrader.subprocess, "run", compile_)
    assert "installiert" in copytrader.install_ea()[0]
    monkeypatch.setattr(copytrader.subprocess, "run", lambda *a, **k: None)
    assert "nicht kompiliert" in copytrader.install_ea()[0]
    assert copytrader.find_common_folders()[0].is_dir()
