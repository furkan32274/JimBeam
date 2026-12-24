#!/usr/bin/env python3
"""Telegram -> MetaTrader 5 Copytrader.

  python copytrader.py setup          einmalige Einrichtung
  python copytrader.py start          Signale mitlesen und an MT5 geben
  python copytrader.py check "TEXT"   nur zeigen, wie ein Text verstanden wird

Dieses Programm handelt nicht selbst. Es legt Auftraege als Dateien im
gemeinsamen MT5-Ordner ab; der Expert Advisor JimBeamCopier fuehrt sie aus.
"""
import asyncio
import getpass
import json
import logging
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

from signal_parser import ParseError, parse_command, parse_signal

HERE = Path(__file__).resolve().parent
CONFIG, STATE = HERE / "config.json", HERE / "state.json"
BRIDGE = "JimBeamCopy"
PREFIX = "[Copytrader]"
DEFAULTS = {
    "max_signal_age_sec": 60,     # aeltere Signale nicht mehr eroeffnen
    "edit_window_sec": 600,       # so lange darf ein Signal per Bearbeitung vollstaendig werden
    "report_to_telegram": True,   # Meldungen an "Gespeicherte Nachrichten"
}
log = logging.getLogger("copytrader")


def save_json(path, data):
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def magic_base(chat_id, msg_id):
    """Eindeutige Kennung je Signal; der EA haengt die TP-Nummer (0-8) an."""
    return 7_700_000_000_000_000 + (abs(chat_id) % 1_000_000) * 100_000_000 + msg_id % 100_000_000


class Bridge:
    def __init__(self, folder):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.count = 0

    def send(self, magic, action, **fields):
        self.count += 1
        name = f"in_{time.time_ns() // 1_000_000}_{self.count % 1000:03d}.txt"
        lines = {"action": action, "magic": magic, **fields}
        tmp = self.dir / f"tmp_{name}"
        tmp.write_text("".join(f"{k}={v}\n" for k, v in lines.items()), encoding="ascii")
        os.replace(tmp, self.dir / name)          # EA sieht nur vollstaendige Dateien
        return self.dir / name

    def results(self):
        for path in sorted(self.dir.glob("out_*.txt")):
            text = path.read_text(encoding="ascii", errors="replace").strip()
            path.unlink()
            yield text


class Copier:
    """Entscheidet, was mit einer Nachricht passiert. Kennt Telegram nicht."""

    def __init__(self, cfg, bridge, state_path=STATE):
        self.cfg, self.bridge, self.state_path = {**DEFAULTS, **cfg}, bridge, state_path
        self.state = json.loads(state_path.read_text("utf-8")) if state_path.exists() else {}

    def _remember(self, key, sig):
        self.state[key] = asdict(sig)
        while len(self.state) > 2000:
            self.state.pop(next(iter(self.state)))
        save_json(self.state_path, self.state)

    def handle(self, chat_id, msg_id, text, sent_at, reply_to=None, edited=False, now=None):
        """Gibt eine Meldung fuer den Nutzer zurueck oder None."""
        now = time.time() if now is None else now
        key = f"{chat_id}:{msg_id}"
        old = self.state.get(key)
        channel = self.cfg.get("channels", {}).get(str(chat_id), {})

        parent = self.state.get(f"{chat_id}:{reply_to}") if reply_to else None
        try:
            sig = parse_signal(text, channel.get("default_symbol"))
        except ParseError as e:
            if parent and (cmd := parse_command(text, parent["symbols"][0])):
                return self._command(chat_id, reply_to, parent, cmd, text)
            if old:
                return f"ACHTUNG: Signal wurde bearbeitet, ist aber nicht lesbar ({e}). Trade unveraendert:\n{text}"
            if edited and now - sent_at > self.cfg["edit_window_sec"]:
                return None
            return f"NICHT gehandelt: {e}\n{text}"
        if sig is None:
            if parent and not edited and (cmd := parse_command(text, parent["symbols"][0])):
                return self._command(chat_id, reply_to, parent, cmd, text)
            return None

        if old:
            return self._edited(chat_id, msg_id, key, old, sig)
        age = now - sent_at
        limit = self.cfg["edit_window_sec"] if edited else self.cfg["max_signal_age_sec"]
        if age > limit:
            return None if edited else f"NICHT gehandelt: Signal ist schon {age:.0f} s alt\n{text}"

        # Erst merken, dann senden: im Zweifel kein Trade statt doppelter Trade
        self._remember(key, sig)
        self.bridge.send(
            magic_base(chat_id, msg_id), "open", side=sig.side, symbols=",".join(sig.symbols),
            kind=sig.kind, entry_lo=sig.entry_lo, entry_hi=sig.entry_hi, sl=sig.sl,
            tps=",".join(map(str, sig.tps)),
            expires=int(now + self.cfg["max_signal_age_sec"]))
        return "Signal erkannt: " + describe(sig)

    def _edited(self, chat_id, msg_id, key, old, sig):
        if (sig.sl, sig.tps) == (old["sl"], old["tps"]) and sig.side == old["side"]:
            return None
        if sig.side != old["side"] or sig.symbols != old["symbols"]:
            return "ACHTUNG: Richtung oder Markt wurde nachtraeglich geaendert. Bitte selbst pruefen: " + describe(sig)
        if len(sig.tps) != len(old["tps"]):
            return "ACHTUNG: Anzahl der TPs wurde geaendert. Bitte selbst pruefen: " + describe(sig)
        self._remember(key, sig)
        self.bridge.send(magic_base(chat_id, msg_id), "modify", sl=sig.sl, tps=",".join(map(str, sig.tps)))
        return "Signal bearbeitet, neue Werte: " + describe(sig)

    def _command(self, chat_id, reply_to, parent, cmd, text):
        if cmd.action == "unclear":
            return f"ACHTUNG: Anweisung nicht eindeutig, bitte selbst pruefen ({parent['symbols'][0]}):\n{text}"
        fields = {}
        if cmd.action == "sl":
            fields["sl"] = cmd.price
        self.bridge.send(magic_base(chat_id, reply_to), cmd.action, **fields)
        return f"Anweisung erkannt ({parent['symbols'][0]}): {cmd.action} {cmd.price or ''}".strip()


def describe(sig):
    entry = "sofort" if not sig.entry_lo else f"{sig.entry_lo:g}" + (
        f"-{sig.entry_hi:g}" if sig.entry_hi != sig.entry_lo else "")
    kind = "" if sig.kind == "auto" else " " + sig.kind.upper()
    tps = " / ".join(f"{t:.10g}" if t else "open" for t in sig.tps)
    return f"{sig.side.upper()}{kind} {sig.symbols[0]} | Einstieg {entry} | SL {sig.sl:.10g} | TP {tps}"


# ---------------------------------------------------------------- Einrichtung

def find_common_folders():
    home, found = Path.home(), []
    if os.environ.get("APPDATA"):
        found.append(Path(os.environ["APPDATA"]) / "MetaQuotes/Terminal/Common/Files")
    support = home / "Library/Application Support"
    found += support.glob("*/drive_c/users/*/AppData/Roaming/MetaQuotes/Terminal/Common/Files")
    found += support.glob("*/Bottles/*/drive_c/users/*/AppData/Roaming/MetaQuotes/Terminal/Common/Files")
    found += home.glob(".wine/drive_c/users/*/AppData/Roaming/MetaQuotes/Terminal/Common/Files")
    return [p for p in found if p.is_dir()]


def is_store_python(prefix):
    return "windowsapps" in prefix.lower()


def make_client(cfg):
    from telethon import TelegramClient
    return TelegramClient(str(HERE / "telegram"), cfg["api_id"], cfg["api_hash"])


async def setup():
    cfg = json.loads(CONFIG.read_text("utf-8")) if CONFIG.exists() else {}
    print("API-Zugang von https://my.telegram.org ('API development tools').")
    if not cfg.get("api_id"):
        cfg["api_id"] = int(input("api_id: ").strip())
        cfg["api_hash"] = getpass.getpass("api_hash (Eingabe unsichtbar): ").strip()
        save_json(CONFIG, cfg)
    client = make_client(cfg)
    await client.start()                          # fragt Nummer, Code und ggf. 2FA-Passwort ab
    session = HERE / "telegram.session"
    if session.exists():
        os.chmod(session, 0o600)
    dialogs = [d async for d in client.iter_dialogs(limit=200)]
    for i, d in enumerate(dialogs, 1):
        print(f"{i:4}  {d.name}")
    picks = input("\nNummern der Signal-Chats (mit Komma getrennt): ").split(",")
    cfg["channels"] = {}
    for n in picks:
        n = int(n)
        if not 1 <= n <= len(dialogs):
            sys.exit(f"Nummer {n} gibt es nicht.")
        d = dialogs[n - 1]
        default = input(f"{d.name}: Markt, falls keiner im Signal steht (z. B. XAUUSD, sonst Enter): ").strip()
        cfg["channels"][str(d.id)] = {"name": d.name, **({"default_symbol": default.upper()} if default else {})}
    await client.disconnect()

    folders = find_common_folders()
    if len(folders) == 1:
        folder = folders[0]
    else:
        print("\nMT5: Datei > Datenordner oeffnen, dann zwei Ebenen hoch: Terminal/Common/Files")
        for f in folders:
            print("  gefunden:", f)
        folder = Path(input("Pfad zu Common/Files: ").strip().strip('"\'')).expanduser()
        if not folder.is_dir():
            sys.exit(f"Ordner gibt es nicht: {folder}")
    cfg["bridge_folder"] = str(folder / BRIDGE)
    Bridge(cfg["bridge_folder"])
    save_json(CONFIG, cfg)
    print(f"\nFertig. MT5-Ordner: {folder}\nJetzt den EA in MT5 starten, dann: python copytrader.py start")


# -------------------------------------------------------------------- Betrieb

async def sender_allowed(client, event):
    """In Gruppen zaehlen nur Admins, sonst koennte jedes Mitglied Trades ausloesen."""
    if not event.is_group:
        return True
    if event.sender_id in (None, event.chat_id):  # anonymer Admin
        return True
    try:
        return bool((await client.get_permissions(event.chat_id, event.sender_id)).is_admin)
    except Exception as e:                        # noqa: BLE001 - im Zweifel nicht handeln
        log.warning("Admin-Pruefung fehlgeschlagen: %s", e)
        return False


async def start():
    from telethon import events
    if not CONFIG.exists():
        sys.exit("Noch nicht eingerichtet: python copytrader.py setup")
    cfg = json.loads(CONFIG.read_text("utf-8"))
    if not cfg.get("channels") or not cfg.get("bridge_folder"):
        sys.exit("Einrichtung unvollstaendig: python copytrader.py setup")
    bridge = Bridge(cfg["bridge_folder"])
    copier = Copier(cfg, bridge)
    client = make_client(cfg)
    await client.start()

    async def report(text):
        log.info(text)
        if copier.cfg["report_to_telegram"]:
            try:
                await client.send_message("me", f"{PREFIX} {text}", parse_mode=None)
            except Exception as e:                # noqa: BLE001
                log.warning("Meldung an Telegram fehlgeschlagen: %s", e)

    async def on_message(event, edited=False):
        text = event.raw_text or ""
        if not text or text.startswith(PREFIX):
            return
        try:
            if not await sender_allowed(client, event):
                return
            note = copier.handle(event.chat_id, event.id, text, event.message.date.timestamp(),
                                 event.message.reply_to_msg_id, edited)
        except Exception as e:                    # noqa: BLE001 - weiterlaufen, aber laut melden
            log.exception("Fehler bei Nachricht %s", event.id)
            note = f"FEHLER, nicht gehandelt: {e}"
        if note:
            await report(note)

    chats = [int(c) for c in cfg["channels"]]
    client.add_event_handler(on_message, events.NewMessage(chats=chats))

    async def on_edit(event):
        await on_message(event, edited=True)
    client.add_event_handler(on_edit, events.MessageEdited(chats=chats))

    async def watch_mt5():
        warned = set()
        while True:
            await asyncio.sleep(1)
            try:
                for text in bridge.results():
                    await report("MT5: " + text)
                waiting = {p for p in bridge.dir.glob("in_*.txt") if time.time() - p.stat().st_mtime > 10}
                if waiting - warned:
                    await report("ACHTUNG: MT5 holt Auftraege nicht ab. Laeuft der EA JimBeamCopier?")
                warned = waiting
            except OSError as e:
                log.warning("MT5-Ordner: %s", e)

    names = ", ".join(c["name"] for c in cfg["channels"].values())
    await report(f"gestartet. Ich lese mit: {names}")
    watcher = asyncio.create_task(watch_mt5())
    try:
        await client.run_until_disconnected()
    finally:
        watcher.cancel()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        logging.StreamHandler(), logging.FileHandler(HERE / "copytrader.log", encoding="utf-8")])
    logging.getLogger("telethon").setLevel(logging.WARNING)
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "check" and len(sys.argv) > 2:
        try:
            sig = parse_signal(" ".join(sys.argv[2:]).replace("\\n", "\n"))
            print(describe(sig) if sig else "Kein Signal erkannt.")
        except ParseError as e:
            print("Wuerde NICHT gehandelt:", e)
    elif cmd in ("setup", "start"):
        if is_store_python(sys.base_prefix):
            sys.exit("Python aus dem Microsoft Store geht hier nicht: Windows leitet dessen Dateien um, MT5 sieht sie nicht.\n"
                     "Bitte deinstallieren und den 'Windows installer (64-bit)' von python.org nehmen.")
        try:
            asyncio.run(setup() if cmd == "setup" else start())
        except KeyboardInterrupt:
            print("Beendet. Offene Trades laufen in MT5 mit SL/TP weiter.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
