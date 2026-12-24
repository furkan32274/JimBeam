"""Liest Trading-Signale aus Telegram-Texten.

Grundsatz: lieber ein Signal ablehnen als eines falsch verstehen.
Jede Ablehnung nennt ihren Grund (ParseError), nichts wird geraten.
"""
import re
import unicodedata
from dataclasses import dataclass, field


class ParseError(ValueError):
    """Sieht wie ein Signal aus, ist aber unvollstaendig oder widerspruechlich."""


@dataclass
class Signal:
    side: str                 # "buy" | "sell"
    symbols: list             # moegliche Broker-Namen, bester zuerst
    kind: str                 # "auto" | "limit" | "stop"
    entry_lo: float           # 0 = kein Einstiegspreis genannt (Market)
    entry_hi: float
    sl: float
    tps: list = field(default_factory=list)   # 0 = "open" (ohne TP)


@dataclass
class Command:
    action: str               # "close" | "cancel" | "breakeven" | "sl" | "unclear"
    price: float = 0.0


# Grossschreibung ist egal. Erster Name = bevorzugter Name beim Broker.
SYMBOLS = {
    "XAUUSD": ["XAUUSD", "GOLD"],
    "XAGUSD": ["XAGUSD", "SILVER"],
    "US30": ["US30", "DJ30", "WS30", "DJI30"],
    "US100": ["US100", "NAS100", "USTEC", "USTECH100", "NDX100", "NQ100"],
    "US500": ["US500", "SPX500", "SP500"],
    "GER40": ["GER40", "DE40", "DAX40", "GER30", "DE30"],
    "UK100": ["UK100", "FTSE100"],
    "USOIL": ["USOIL", "XTIUSD", "WTI", "USOUSD"],
    "BTCUSD": ["BTCUSD"],
    "ETHUSD": ["ETHUSD"],
}
ALIASES = {
    "SILBER": "XAGUSD", "NASDAQ": "US100", "NAS": "US100", "NASDAQ100": "US100",
    "DOW": "US30", "DOWJONES": "US30", "DAX": "GER40", "S&P500": "US500",
    "SPX": "US500", "BITCOIN": "BTCUSD", "BTC": "BTCUSD", "BTCUSDT": "BTCUSD",
    "ETHEREUM": "ETHUSD", "ETH": "ETHUSD", "ETHUSDT": "ETHUSD", "XAU": "XAUUSD",
}
for _main, _names in SYMBOLS.items():
    for _n in _names:
        ALIASES[_n] = _main
_CCY = "EUR|USD|GBP|JPY|CHF|AUD|NZD|CAD"
_SYMBOL_RE = re.compile(
    r"(?<![A-Z0-9])(?:(?P<a>XAU|XAG|BTC|ETH|%s)\s?[/\-_]?\s?(?P<b>%s)|(?P<alias>%s))(?![A-Z0-9])"
    % (_CCY, _CCY, "|".join(sorted(map(re.escape, ALIASES), key=len, reverse=True))))
# Maerkte mit vierstelligen Kursen: "2,650" bzw. "25.430" ist hier ein Tausenderpunkt
_BIG = {"XAUUSD", "US30", "US100", "US500", "GER40", "UK100", "BTCUSD", "ETHUSD"}

_NUM = r"\d+(?:[.,]\d+)*"
_SEP = r"[\s:=@>\-]*"
_IDX = r"(?:\s*\d{1,2}(?![.,]?\d))?"
_TP = r"(?<![A-Z])(?:TP|T/P|TAKE\s*-?PROFITS?|TARGETS?|ZIEL)"
_SL = r"(?<![A-Z])(?:SL|S/L|STOP\s*-?LOSS|STOPP)"
_TP_RE = re.compile(rf"{_TP}\s*[.)]?{_SEP}({_NUM}(?:\s*(?:[/|;&-]|,\s)\s*{_NUM})*)(?!\s*(?:PIPS?|%|POINTS?|PUNKTE))")
# Nummerierung: die 1 in "TP1", aber nicht die 1 in "TP 1.0900"
_TP_INDEX_RE = re.compile(rf"({_TP})\s*\d{{1,2}}(?![.,]?\d)")
_TP_OPEN_RE = re.compile(rf"{_TP}\s*[.)]?{_SEP}(?:OPEN|OFFEN|RUNNER)")
_SL_RE = re.compile(rf"{_SL}{_SEP}({_NUM})")
_BUY = re.compile(r"\b(?:BUY|BUYSTOP|BUYLIMIT|LONG|KAUF|KAUFEN|KAUFE)\b")
_SELL = re.compile(r"\b(?:SELL|SELLSTOP|SELLLIMIT|SHORT|VERKAUF|VERKAUFEN|VERKAUFE)\b")
_KIND = re.compile(r"\b(?:BUY|SELL|LONG|SHORT)\s*-?(LIMIT|STOP)\b(?!\s*-?\s*LOSS)")
# Zahl direkt hinter diesen Woertern ist als Einstieg gemeint
_ENTRY_RE = re.compile(rf"(?:@|\b(?:ENTRY|EINSTIEG|PRICE|ZONE|AT|BEI|NOW|LIMIT|STOP|BUY|SELL|LONG|SHORT))"
                       rf"[\s:=@\-]*({_NUM})(?!\s*LOTS?)")
_PIPS = re.compile(rf"(?:{_TP}|{_SL}){_IDX}{_SEP}{_NUM}\s*(?:PIPS?|POINTS?|PUNKTE|%)")
# Erfolgsmeldungen ("TP1 HIT"), aber nicht Anweisungen ("when TP1 hit, move SL")
_REPORT = re.compile(
    rf"(?<!WHEN )(?<!AFTER )(?<!ONCE )(?<!IF )(?<!NACH )(?<!WENN )"
    rf"(?:{_TP}|{_SL}){_IDX}{_SEP}(?:{_NUM})?\s*(?:HIT|REACHED|DONE|SMASHED|ERREICHT|GETROFFEN)"
    r"|\b(?:CLOSED|GESCHLOSSEN|RUNNING IN PROFIT|PIPS PROFIT|PIPS IN PROFIT)\b")


def normalize(text):
    text = re.sub("[\ufe0f\u20e3\u200b-\u200f\u2060]", "", text)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub("[\u2010-\u2015\u2212]", "-", text)
    return re.sub(r"[*_`~#]", " ", text).upper()


def find_symbols(text):
    found = []
    for m in _SYMBOL_RE.finditer(text):
        if m["alias"]:
            name = ALIASES[m["alias"]]
        elif m["a"] == m["b"]:
            continue
        else:
            name = m["a"] + m["b"]
        if name not in found:
            found.append(name)
    return found


def to_price(raw, symbol):
    """Deutsche und englische Schreibweise. ParseError, wenn nicht eindeutig."""
    seps = re.findall(r"[.,]", raw)
    if len(set(seps)) == 2:                       # 2,650.50 / 2.650,50
        dec = seps[-1]
        if seps.count(dec) > 1:
            raise ParseError(f"Zahl nicht lesbar: {raw}")
        return float(raw.replace("," if dec == "." else ".", "").replace(dec, "."))
    if not seps:
        return float(raw)
    parts = re.split(r"[.,]", raw)
    if len(seps) > 1:                             # 1.234.567
        if any(len(p) != 3 for p in parts[1:]):
            raise ParseError(f"Zahl nicht lesbar: {raw}")
        return float("".join(parts))
    whole, frac = parts
    if symbol in _BIG:
        if len(frac) == 3 and len(whole) <= 3:
            return float(whole + frac)
        if len(frac) > 3:
            raise ParseError(f"Zahl nicht lesbar: {raw}")
    return float(whole + "." + frac)


def _expand(first, raw, value):
    """2650/47 -> 2647: verkuerzte zweite Zahl ergaenzen (naechstliegender Wert)."""
    if not raw.isdigit() or value >= first / 10 or len(raw) < 2:
        return value
    step = 10 ** len(raw)
    base = int(first) // step * step
    return float(min((base + k * step + value for k in (-1, 0, 1)), key=lambda v: abs(v - first)))


def parse_signal(message, default_symbol=None):
    """Signal, None (kein Signal) oder ParseError (Signal, aber nicht handelbar)."""
    text = normalize(message)
    buy, sell = bool(_BUY.search(text)), bool(_SELL.search(text))
    has_sl = bool(re.search(_SL, text))
    has_tp = bool(re.search(_TP, text))
    symbols = find_symbols(text)
    if not (buy or sell) or not (symbols or default_symbol) or not (has_sl or has_tp or re.search(r"\d", text)):
        return None
    if _REPORT.search(text):
        return None
    if buy and sell:
        raise ParseError("Kauf und Verkauf in einer Nachricht")
    if len(symbols) > 1:
        raise ParseError("mehrere Maerkte in einer Nachricht: " + ", ".join(symbols))
    symbol = symbols[0] if symbols else default_symbol.upper()
    text = _TP_INDEX_RE.sub(r"\1 ", text)
    if _PIPS.search(text):
        raise ParseError("SL/TP in Pips statt als Kurs angegeben")

    sls = {to_price(m[1], symbol) for m in _SL_RE.finditer(text)}
    if not sls:
        raise ParseError("kein Stop-Loss angegeben")
    if len(sls) > 1:
        raise ParseError("mehrere Stop-Loss-Werte")
    sl = sls.pop()
    if sl <= 0:
        raise ParseError("Stop-Loss ist 0")

    tps = []
    for m in _TP_RE.finditer(text):
        for raw in re.findall(_NUM, m[1]):
            tps.append(_expand(sl, raw, to_price(raw, symbol)))
    tps = list(dict.fromkeys(tps))
    if _TP_OPEN_RE.search(text):
        tps.append(0.0)
    if not tps:
        raise ParseError("kein Take-Profit angegeben")
    if len(tps) > 9:
        raise ParseError("mehr als 9 Take-Profits")

    # Was uebrig bleibt, darf nur noch den Einstieg als plausible Kurse enthalten
    rest = _SL_RE.sub(" ", _TP_RE.sub(" ", _TP_OPEN_RE.sub(" ", text)))
    rest = _SYMBOL_RE.sub(" ", rest)
    entries = []
    for raw in re.findall(_NUM, rest):
        try:
            value = to_price(raw, symbol)
        except ParseError:
            continue
        if entries:
            value = _expand(entries[0], raw, value)
        if abs(value / sl - 1) <= 0.2:
            entries.append(value)
    entries = sorted(set(entries))
    if _ENTRY_RE.search(rest) and not entries:
        raise ParseError("Einstiegspreis passt nicht zum SL (Zahl falsch gelesen?)")
    if len(entries) > 2:
        raise ParseError("Einstieg nicht eindeutig: " + ", ".join(f"{e:g}" for e in entries))
    lo, hi = (entries[0], entries[-1]) if entries else (0.0, 0.0)

    kind_match = _KIND.search(text)
    kind = kind_match[1].lower() if kind_match else "auto"
    if kind != "auto" and not entries:
        raise ParseError(f"{kind.upper()}-Order ohne Einstiegspreis")

    d = 1 if buy else -1
    real_tps = [t for t in tps if t]
    if any(abs(t / sl - 1) > 0.5 for t in real_tps):
        raise ParseError("TP und SL passen nicht zusammen (Zahl falsch gelesen?)")
    if any(d * (t - sl) <= 0 for t in real_tps):
        raise ParseError("TP liegt auf der falschen Seite vom SL")
    if entries:
        if d * ((lo if buy else hi) - sl) <= 0:
            raise ParseError("SL liegt auf der falschen Seite vom Einstieg")
        if any(d * (t - (hi if buy else lo)) <= 0 for t in real_tps):
            raise ParseError("TP liegt auf der falschen Seite vom Einstieg")
    # Reihenfolge: naechster TP zuerst, "open" zuletzt
    real_tps.sort(reverse=not buy)
    return Signal("buy" if buy else "sell", SYMBOLS.get(symbol, [symbol]), kind,
                  lo, hi, sl, real_tps + ([0.0] if 0.0 in tps else []))


_NEGATION = re.compile(r"\b(?:DON'?T|DONT|DO NOT|NOT|NICHT|NOCH NICHT|WAIT|KEIN)\b")
_PARTIAL = re.compile(r"\b(?:HALF|HAELFTE|HÄLFTE|PARTIALS?|PARTIALLY|TEILWEISE|TEILGEWINNE?|SOME)\b|\d\s*%")
_CLOSE = re.compile(r"\b(?:CLOSE|EXIT|SCHLIE(?:SS|ß)EN?|SCHLIE(?:SS|ß)T|RAUS)\b", re.I)
_CANCEL = re.compile(r"\b(?:CANCEL|CANCELLED|CANCELED|DELETE|LÖSCHEN|STORNIEREN|STORNIERT|UNGÜLTIG|INVALID)\b")
_BE = re.compile(r"\b(?:BREAK\s*-?\s*EVEN|B/E)\b|(?:\b(?:SL|STOP|STOPP|SET|MOVE)\b.*)\bBE\b|^\s*BE\s*[!.]*\s*$"
                 rf"|{_SL}\s*(?:TO|AUF|AT|ZUM)\s*(?:ENTRY|EINSTIEG)")
_MOVE_SL = re.compile(rf"{_SL}[^\d\n]{{0,20}}({_NUM})(?!\s*(?:PIPS?|%|POINTS?|PUNKTE))")
_CONDITION = re.compile(r"\b(?:WHEN|IF|ONCE|AFTER|WENN|SOBALD|FALLS)\b")


def parse_command(message, symbol):
    """Anweisung in einer Antwort auf ein Signal, oder None."""
    text = normalize(message)
    hits = []
    if _CLOSE.search(text):
        hits.append(Command("close"))
    if _CANCEL.search(text):
        hits.append(Command("cancel"))
    if _BE.search(text):
        hits.append(Command("breakeven"))
    else:
        m = _MOVE_SL.search(text)
        if m and not re.search(rf"{_SL}{_SEP}(?:{_NUM})?\s*(?:HIT|GETROFFEN)", text):
            try:
                hits.append(Command("sl", to_price(m[1], symbol)))
            except ParseError:
                hits.append(Command("unclear"))
    if not hits:
        return None
    if len(hits) > 1 or _NEGATION.search(text) or _PARTIAL.search(text) or _CONDITION.search(text):
        return Command("unclear")
    return hits[0]
