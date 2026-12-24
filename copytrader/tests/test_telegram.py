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
                                                      "channels": {"-100": {"name": "Test"}}}))
    sent = []

    class Client:
        handlers = []
        async def start(self): pass
        async def send_message(self, to, text, parse_mode): sent.append((to, text))
        async def get_permissions(self, chat, user): return NS(is_admin=user == 7)
        def add_event_handler(self, f, e): self.handlers.append(f)
        async def run_until_disconnected(self):
            new, edit = self.handlers
            def ev(id, text, group=False, sender=None):
                return NS(raw_text=text, id=id, chat_id=-100, is_group=group, sender_id=sender,
                          message=NS(date=datetime.datetime.now(datetime.timezone.utc), reply_to_msg_id=None))
            await new(ev(1, GOLD))
            await new(ev(2, GOLD, True, 8))       # normales Mitglied: ignorieren
            await new(ev(3, GOLD, True, 7))       # Admin
            await new(ev(4, "[Copytrader] " + GOLD))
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
