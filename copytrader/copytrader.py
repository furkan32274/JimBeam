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
import shutil
import subprocess
import sys
import time
import unicodedata
from dataclasses import asdict
from pathlib import Path

from signal_parser import ParseError, parse_command, parse_signal

# Wessen Signale gelten bei welchem Kontostand (min <= Kontostand < max, 0 = ohne Grenze)
GROUP = "Beyond Signals"
ROUTES = [
    {"name": "Golden Zone", "min_balance": 0, "max_balance": 5000},
    {"name": "QuantX", "min_balance": 5000, "max_balance": 0},
]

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

    def _remember(self, key, sig, source):
        self.state[key] = {**asdict(sig), "source": source}
        while len(self.state) > 2000:
            self.state.pop(next(iter(self.state)))
        save_json(self.state_path, self.state)

    def source_for(self, chat_id, topic, text, msg_id, reply_to):
        """Zu welcher Quelle (Golden Zone / QuantX) gehoert die Nachricht?"""
        hits = []
        for src in self.cfg.get("sources", []):
            if src["chat_id"] != chat_id or src.get("topic_id") not in (None, topic):
                continue
            if src.get("by_text"):
                known = self.state.get(f"{chat_id}:{msg_id}") or self.state.get(f"{chat_id}:{reply_to}")
                if plain(src["name"]) not in plain(text) and (known or {}).get("source") != src["name"]:
                    continue
            hits.append(src)
        return hits[0] if len(hits) == 1 else None

    def handle(self, chat_id, msg_id, text, sent_at, reply_to=None, edited=False, now=None, source=None):
        """Gibt eine Meldung fuer den Nutzer zurueck oder None."""
        now = time.time() if now is None else now
        key = f"{chat_id}:{msg_id}"
        old = self.state.get(key)
        source = source or {}

        parent = self.state.get(f"{chat_id}:{reply_to}") if reply_to else None
        try:
            sig = parse_signal(text, source.get("default_symbol"))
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
        self._remember(key, sig, source.get("name"))
        self.bridge.send(
            magic_base(chat_id, msg_id), "open", side=sig.side, symbols=",".join(sig.symbols),
            kind=sig.kind, entry_lo=sig.entry_lo, entry_hi=sig.entry_hi, sl=sig.sl,
            tps=",".join(map(str, sig.tps)),
            source=ascii_name(source.get("name", "")), min_balance=source.get("min_balance", 0),
            max_balance=source.get("max_balance", 0), expires=int(now + self.cfg["max_signal_age_sec"]))
        return f"Signal erkannt ({source.get('name', '?')}): " + describe(sig)

    def _edited(self, chat_id, msg_id, key, old, sig):
        if (sig.sl, sig.tps) == (old["sl"], old["tps"]) and sig.side == old["side"]:
            return None
        if sig.side != old["side"] or sig.symbols != old["symbols"]:
            return "ACHTUNG: Richtung oder Markt wurde nachtraeglich geaendert. Bitte selbst pruefen: " + describe(sig)
        if len(sig.tps) != len(old["tps"]):
            return "ACHTUNG: Anzahl der TPs wurde geaendert. Bitte selbst pruefen: " + describe(sig)
        self._remember(key, sig, old.get("source"))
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


def plain(text):
    """Nur Buchstaben und Ziffern, klein: 'Quant-X' == 'QuantX'"""
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if c.isalnum())


def ascii_name(text):
    return text.encode("ascii", "ignore").decode()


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
        terminal = Path(os.environ["APPDATA"]) / "MetaQuotes/Terminal"
        if terminal.is_dir():
            (terminal / "Common/Files").mkdir(parents=True, exist_ok=True)
        found.append(terminal / "Common/Files")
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


def install_ea():
    """Windows: EA in jedes MT5 kopieren und kompilieren. Gibt Meldungen zurueck."""
    notes = []
    root = Path(os.environ.get("APPDATA", "")) / "MetaQuotes/Terminal"
    for origin in root.glob("*/origin.txt") if os.environ.get("APPDATA") else []:
        experts = origin.parent / "MQL5/Experts"
        program = Path(origin.read_text("utf-16").strip())
        editor = next((program / n for n in ("metaeditor64.exe", "MetaEditor64.exe") if (program / n).exists()), None)
        if not experts.is_dir() or not editor:
            continue                              # z. B. MT4 oder deinstalliert
        target, built = experts / "JimBeamCopier.mq5", experts / "JimBeamCopier.ex5"
        shutil.copyfile(HERE / "JimBeamCopier.mq5", target)
        built.unlink(missing_ok=True)
        try:
            subprocess.run([str(editor), f"/compile:{target}", "/log"], timeout=120, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("MetaEditor: %s", e)
        notes.append(f"{program}: EA " + ("installiert." if built.exists() else
                     f"kopiert, aber nicht kompiliert. Bitte in MetaEditor oeffnen und F7 druecken: {target}"))
    return notes


def choose(options, what):
    if len(options) == 1:
        return options[0]
    print(f"\nMehrere Treffer fuer {what}:")
    for i, (label, _) in enumerate(options, 1):
        print(f"{i:3}  {label}")
    n = int(input("Nummer: "))
    if not 1 <= n <= len(options):
        sys.exit("Diese Nummer gibt es nicht.")
    return options[n - 1]


async def forum_topics(client, dialog):
    from telethon.tl import functions
    api = functions.messages if hasattr(functions.messages, "GetForumTopicsRequest") else functions.channels
    peer = "peer" if api is functions.messages else "channel"
    result = await client(api.GetForumTopicsRequest(
        **{peer: dialog.input_entity}, offset_date=None, offset_id=0, offset_topic=0, limit=100))
    return [t for t in result.topics if getattr(t, "title", None)]


async def find_sources(client):
    """Golden Zone und QuantX suchen: als Thema der Gruppe, als eigener Chat oder als Stichwort im Text."""
    dialogs = [d async for d in client.iter_dialogs()]
    groups = [d for d in dialogs if plain(GROUP) in plain(d.name or "")]
    topics = []
    for g in groups:
        if getattr(g.entity, "forum", False):
            topics += [(g, t) for t in await forum_topics(client, g)]
    sources = []
    for route in ROUTES:
        key = plain(route["name"])
        options = [(f"{g.name} > {t.title}", {"chat_id": g.id, "topic_id": t.id}) for g, t in topics if key in plain(t.title)]
        options = options or [(d.name, {"chat_id": d.id}) for d in dialogs if key in plain(d.name or "")]
        if not options:
            for g in groups:
                async for m in client.iter_messages(g.id, limit=300):
                    if key in plain(m.raw_text or ""):
                        options.append((f"{g.name} (Nachrichten mit '{route['name']}')", {"chat_id": g.id, "by_text": True}))
                        break
        if not options:
            print(f"\n'{route['name']}' nicht gefunden. Gruppen mit '{GROUP}': {[g.name for g in groups] or 'keine'}")
            print("Themen:", [t.title for _, t in topics] or "keine")
            sys.exit("Bitte diese Ausgabe an Claude schicken.")
        label, place = choose(options, route["name"])
        print(f"Gefunden: {label}")
        sources.append({**route, **place})
    return sources


async def preview(client, src):
    """Letzte Signale der Quelle anzeigen, damit man das Format pruefen kann."""
    print(f"\n--- {src['name']}: so lese ich die letzten Nachrichten ---")
    shown = 0
    async for m in client.iter_messages(src["chat_id"], limit=100, reply_to=src.get("topic_id")):
        text = m.raw_text or ""
        if src.get("by_text") and plain(src["name"]) not in plain(text):
            continue
        try:
            sig = parse_signal(text)
            line = "OK     " + describe(sig) if sig else None
        except ParseError as e:
            line = f"NICHT  {e}: {' '.join(text.split())[:100]}"
        if line:
            print(line)
            shown += 1
        if shown == 8:
            break
    if not shown:
        print("Kein lesbares Signal in den letzten 100 Nachrichten. Bitte ein paar Signale als Text an Claude schicken.")


async def setup():
    cfg = json.loads(CONFIG.read_text("utf-8")) if CONFIG.exists() else {}
    if not cfg.get("api_id"):
        print("API-Zugang von https://my.telegram.org ('API development tools').")
        cfg["api_id"] = int(input("api_id: ").strip())
        cfg["api_hash"] = getpass.getpass("api_hash (Eingabe unsichtbar): ").strip()
        save_json(CONFIG, cfg)
    client = make_client(cfg)
    await client.start()                          # fragt Nummer, Code und ggf. 2FA-Passwort ab
    session = HERE / "telegram.session"
    if session.exists():
        os.chmod(session, 0o600)
    cfg["sources"] = await find_sources(client)
    for src in cfg["sources"]:
        await preview(client, src)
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
    print()
    for note in install_ea() or ["EA bitte von Hand installieren (siehe README.md)."]:
        print(note)
    print("Fertig. Jetzt in MT5 den EA 'JimBeamCopier' auf einen Chart ziehen und Algo-Trading einschalten.")


# -------------------------------------------------------------------- Betrieb

def topic_of(message):
    """Themen-Nummer in Gruppen mit Themen, sonst 1 (Allgemein)."""
    head = getattr(message, "reply_to", None)
    if not getattr(head, "forum_topic", False):
        return 1
    return head.reply_to_top_id or head.reply_to_msg_id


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
    if not cfg.get("sources") or not cfg.get("bridge_folder"):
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

    strangers = set()

    async def on_message(event, edited=False):
        text = event.raw_text or ""
        if not text or text.startswith(PREFIX):
            return
        try:
            reply_to = event.message.reply_to_msg_id
            source = copier.source_for(event.chat_id, topic_of(event.message), text, event.id, reply_to)
            if not source:
                return
            if not await sender_allowed(client, event):
                if event.sender_id not in strangers:
                    strangers.add(event.sender_id)
                    log.info("Ignoriert, kein Admin in %s: Absender %s", source["name"], event.sender_id)
                return
            note = copier.handle(event.chat_id, event.id, text, event.message.date.timestamp(),
                                 reply_to, edited, source=source)
        except Exception as e:                    # noqa: BLE001 - weiterlaufen, aber laut melden
            log.exception("Fehler bei Nachricht %s", event.id)
            note = f"FEHLER, nicht gehandelt: {e}"
        if note:
            await report(note)

    chats = list({s["chat_id"] for s in cfg["sources"]})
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

    names = ", ".join(s["name"] for s in cfg["sources"])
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
    elif cmd == "ready":                          # fuer start_windows.bat
        cfg = json.loads(CONFIG.read_text("utf-8")) if CONFIG.exists() else {}
        sys.exit(0 if cfg.get("sources") and cfg.get("bridge_folder") else 1)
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
