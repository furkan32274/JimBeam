//+------------------------------------------------------------------+
//| JimBeamCopier.mq5 - fuehrt Telegram-Signale in MetaTrader 5 aus  |
//| Auftraege kommen von copytrader.py ueber Common\Files\JimBeamCopy|
//| Je TP eine eigene Position. Gesamtrisiko je Signal ist begrenzt. |
//| KEINE Gewinngarantie.                                            |
//+------------------------------------------------------------------+
#property copyright "JimBeam"
#property version   "1.00"

#include <Trade/Trade.mqh>

enum ENUM_MODUS
  {
   MODUS_TEST    = 0,  // TEST: nur anzeigen, nichts handeln
   MODUS_HANDELN = 1   // HANDELN: echte Orders senden
  };

input ENUM_MODUS InpModus       = MODUS_TEST; // Modus
input double InpRiskPct         = 0.5;   // Risiko je Signal (% vom Konto, alle TPs zusammen)
input double InpDailyLossPct    = 2.0;   // Tagesverlust-Stopp (%)
input int    InpMaxSignals      = 3;     // Max. gleichzeitig offene Signale
input double InpTolerancePct    = 20.0;  // Max. Abweichung vom Einstieg (% des SL-Abstands)
input double InpMaxSpreadPct    = 20.0;  // Max. Spread (% des SL-Abstands)
input int    InpPendingHours    = 24;    // Wartende Orders loeschen nach (Stunden)
input int    InpSlippage        = 30;    // Max. Slippage (Points)

#define FOLDER "JimBeamCopy\\"
#define MAGIC_MIN 77000000000000000
#define MAGIC_MAX 78000000000000000

CTrade trade;
int    g_outCount = 0;

//+------------------------------------------------------------------+
int OnInit()
  {
   if(InpRiskPct <= 0 || InpRiskPct > 5 || InpDailyLossPct <= 0 || InpMaxSignals < 1 ||
      InpTolerancePct < 0 || InpTolerancePct > 100 || InpMaxSpreadPct <= 0 || InpPendingHours < 1)
     {
      Print("Ungueltige Eingabewerte (Risiko je Signal: hoechstens 5 %).");
      return(INIT_PARAMETERS_INCORRECT);
     }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("Dieses Konto ist kein Hedging-Konto. Mehrere TPs sind damit nicht moeglich.");
      return(INIT_FAILED);
     }
   trade.SetDeviationInPoints((ulong)InpSlippage);
   if(!EventSetTimer(1))
      return(INIT_FAILED);
   string mode = (InpModus == MODUS_HANDELN ? "HANDELN" : "TEST (es wird nichts gehandelt)");
   string kind = (AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_REAL ? "ECHTGELD" : "Demo/Contest");
   Report("EA gestartet. Modus " + mode + ", Kontotyp " + kind);
   Comment("JimBeamCopier | ", mode, " | ", kind);
   return(INIT_SUCCEEDED);
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   Comment("");
  }

void OnTimer()
  {
   string name = NextFile();
   while(name != "")
     {
      // Erst wegraeumen, dann ausfuehren: ein Absturz darf nie doppelt handeln
      string done = FOLDER + "last_order.txt";
      if(!FileMove(FOLDER + name, FILE_COMMON, done, FILE_COMMON | FILE_REWRITE))
        {
         Print("Auftrag nicht lesbar, Fehler ", GetLastError());
         return;
        }
      Execute(done);
      name = NextFile();
     }
   ExpirePending();
  }

//+------------------------------------------------------------------+
//| Dateien                                                          |
//+------------------------------------------------------------------+
string NextFile()
  {
   string name = "", first = "";
   long h = FileFindFirst(FOLDER + "in_*.txt", name, FILE_COMMON);
   if(h == INVALID_HANDLE)
      return("");
   do
     {
      if(first == "" || StringCompare(name, first) < 0)
         first = name;
     }
   while(FileFindNext(h, name));
   FileFindClose(h);
   return(first);
  }

void Report(string text)
  {
   Print(text);
   g_outCount++;
   string id = IntegerToString((long)TimeLocal()) + "_" + IntegerToString(g_outCount, 6, '0') + ".txt";
   int h = FileOpen(FOLDER + "tmp_" + id, FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE)
      return;
   FileWriteString(h, text);
   FileClose(h);
   FileMove(FOLDER + "tmp_" + id, FILE_COMMON, FOLDER + "out_" + id, FILE_COMMON | FILE_REWRITE);
  }

void Execute(string path)
  {
   string action = "", side = "", symbols = "", kind = "", tps = "", source = "";
   double lo = 0, hi = 0, sl = 0, minBalance = 0, maxBalance = 0;
   long magic = 0, expires = 0;
   int h = FileOpen(path, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE)
     {
      Report("FEHLER: Auftrag nicht lesbar.");
      return;
     }
   while(!FileIsEnding(h))
     {
      string line = FileReadString(h);
      int eq = StringFind(line, "=");
      if(eq < 1)
         continue;
      string k = StringSubstr(line, 0, eq);
      string v = StringSubstr(line, eq + 1);
      if(k == "action")   action = v;
      if(k == "side")     side = v;
      if(k == "symbols")  symbols = v;
      if(k == "kind")     kind = v;
      if(k == "tps")      tps = v;
      if(k == "entry_lo") lo = StringToDouble(v);
      if(k == "entry_hi") hi = StringToDouble(v);
      if(k == "sl")       sl = StringToDouble(v);
      if(k == "source")   source = v;
      if(k == "min_balance") minBalance = StringToDouble(v);
      if(k == "max_balance") maxBalance = StringToDouble(v);
      if(k == "magic")    magic = StringToInteger(v) * 10;
      if(k == "expires")  expires = StringToInteger(v);
     }
   FileClose(h);
   if(magic < MAGIC_MIN || magic >= MAGIC_MAX)
     {
      Report("FEHLER: Auftrag ohne gueltige Kennung.");
      return;
     }
   if(action == "open")
     {
      double balance = AccountInfoDouble(ACCOUNT_BALANCE);
      if((long)TimeGMT() > expires)
         Report("NICHT gehandelt: Signal zu alt, als MT5 es abgeholt hat.");
      else
      if(balance < minBalance || (maxBalance > 0 && balance >= maxBalance))
         Report("Uebersprungen: " + source + " gilt nicht bei Kontostand " + DoubleToString(balance, 2) + ".");
      else
         OpenSignal(magic, side == "buy" ? 1 : -1, symbols, kind, lo, hi, sl, tps);
      return;
     }
   ManageSignal(magic, action, sl, tps);
  }

//+------------------------------------------------------------------+
//| Hilfsfunktionen                                                  |
//+------------------------------------------------------------------+
bool IsOurs(long magic)
  {
   return(magic >= MAGIC_MIN && magic < MAGIC_MAX);
  }

bool TradingAllowed()
  {
   return((bool)TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) && (bool)MQLInfoInteger(MQL_TRADE_ALLOWED) &&
          (bool)AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) && (bool)AccountInfoInteger(ACCOUNT_TRADE_EXPERT));
  }

bool Accepted(bool sent)
  {
   uint code = trade.ResultRetcode();
   return(sent && (code == TRADE_RETCODE_DONE || code == TRADE_RETCODE_PLACED ||
                   code == TRADE_RETCODE_DONE_PARTIAL || code == TRADE_RETCODE_NO_CHANGES));
  }

string Px(string sym, double price)
  {
   return(DoubleToString(price, (int)SymbolInfoInteger(sym, SYMBOL_DIGITS)));
  }

double RoundToTick(string sym, double price)
  {
   double tick = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
   if(tick > 0)
      price = MathRound(price / tick) * tick;
   return(NormalizeDouble(price, (int)SymbolInfoInteger(sym, SYMBOL_DIGITS)));
  }

// Name beim Broker: exakt, sonst mit Endung wie XAUUSD.r, XAUUSDm, US100.cash
string FindSymbol(string list)
  {
   string names[];
   int n = StringSplit(list, ',', names);
   for(int i = 0; i < n; i++)
     {
      bool custom = false;
      if(SymbolExist(names[i], custom) && !custom)
         return(names[i]);
     }
   for(int i = 0; i < n; i++)
     {
      string best = "";
      bool unclear = false;
      int len = StringLen(names[i]);
      for(int s = 0; s < SymbolsTotal(false); s++)
        {
         string sym = SymbolName(s, false);
         if(StringLen(sym) <= len || StringSubstr(sym, 0, len) != names[i])
            continue;
         ushort c = StringGetCharacter(sym, len);
         if((c >= 'A' && c <= 'Z' && StringSubstr(sym, len) != "Cash") || (c >= '0' && c <= '9'))
            continue; // anderer Markt, z. B. BTCUSDT
         if(SymbolInfoInteger(sym, SYMBOL_TRADE_MODE) != SYMBOL_TRADE_MODE_FULL)
            continue;
         if(best == "" || StringLen(sym) < StringLen(best))
           {
            best = sym;
            unclear = false;
           }
         else
            if(StringLen(sym) == StringLen(best))
               unclear = true;
        }
      if(best != "" && !unclear)
         return(best);
     }
   return("");
  }

bool GetTick(string sym, MqlTick &t)
  {
   if(!SymbolSelect(sym, true))
      return(false);
   for(int i = 0; i < 20; i++)
     {
      if(SymbolInfoTick(sym, t) && t.ask > 0 && t.bid > 0)
         return(true);
      Sleep(100);
     }
   return(false);
  }

// Heutiges Ergebnis inkl. offener Trades (Serverzeit, ganzes Konto)
bool TodayResult(double &result)
  {
   datetime now = TimeTradeServer();
   if(!HistorySelect(now - now % 86400, now + 86400))
      return(false);
   result = AccountInfoDouble(ACCOUNT_EQUITY) - AccountInfoDouble(ACCOUNT_BALANCE);
   for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
     {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0)
         return(false);
      long type = HistoryDealGetInteger(d, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL)
         continue; // Ein- und Auszahlungen
      result += HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) +
                HistoryDealGetDouble(d, DEAL_COMMISSION) + HistoryDealGetDouble(d, DEAL_FEE);
     }
   return(true);
  }

// Offene Signale zaehlen; seen = dieses Signal ist schon im Konto
// openRisk = Verlust, wenn alle eigenen Trades und Orders in den SL laufen
bool ScanAccount(long magic, int &signals, bool &seen, double &openRisk)
  {
   long groups[];
   signals = 0;
   seen = false;
   openRisk = 0;
   int total = PositionsTotal() + OrdersTotal();
   for(int i = 0; i < total; i++)
     {
      long m = 0;
      double loss = 0;
      if(i < PositionsTotal())
        {
         if(PositionGetTicket(i) == 0)
            return(false);
         m = PositionGetInteger(POSITION_MAGIC);
         if(!IsOurs(m))
            continue;
         ENUM_ORDER_TYPE t = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
         if(!OrderCalcProfit(t, PositionGetString(POSITION_SYMBOL), PositionGetDouble(POSITION_VOLUME),
                             PositionGetDouble(POSITION_PRICE_CURRENT), PositionGetDouble(POSITION_SL), loss))
            return(false);
        }
      else
        {
         if(OrderGetTicket(i - PositionsTotal()) == 0)
            return(false);
         m = OrderGetInteger(ORDER_MAGIC);
         if(!IsOurs(m))
            continue;
         long ot = OrderGetInteger(ORDER_TYPE);
         ENUM_ORDER_TYPE t = (ot == ORDER_TYPE_BUY_LIMIT || ot == ORDER_TYPE_BUY_STOP ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
         if(!OrderCalcProfit(t, OrderGetString(ORDER_SYMBOL), OrderGetDouble(ORDER_VOLUME_CURRENT),
                             OrderGetDouble(ORDER_PRICE_OPEN), OrderGetDouble(ORDER_SL), loss))
            return(false);
        }
      if(loss < 0)
         openRisk -= loss;
      long group = m / 10;
      if(group == magic / 10)
         seen = true;
      bool known = false;
      for(int g = 0; g < signals; g++)
         if(groups[g] == group)
            known = true;
      if(!known)
        {
         ArrayResize(groups, signals + 1);
         groups[signals] = group;
         signals++;
        }
     }
   if(!HistorySelect(TimeTradeServer() - 7 * 86400, TimeTradeServer() + 86400))
      return(false);
   for(int i = HistoryOrdersTotal() - 1; i >= 0; i--)
     {
      ulong o = HistoryOrderGetTicket(i);
      if(o != 0 && HistoryOrderGetInteger(o, ORDER_MAGIC) / 10 == magic / 10)
         seen = true;
     }
   return(true);
  }

//+------------------------------------------------------------------+
//| Signal eroeffnen                                                 |
//+------------------------------------------------------------------+
void OpenSignal(long magic, int dir, string symbols, string kind, double lo, double hi, double sl, string tpList)
  {
   string sym = FindSymbol(symbols);
   string no = "NICHT gehandelt (" + (dir == 1 ? "BUY " : "SELL ") + (sym == "" ? symbols : sym) + "): ";
   if(sym == "")
     {
      Report(no + "Markt beim Broker nicht gefunden.");
      return;
     }
   if(InpModus == MODUS_HANDELN && !TradingAllowed())
     {
      Report(no + "Algo-Trading ist in MT5 ausgeschaltet.");
      return;
     }
   MqlTick t;
   if(!GetTick(sym, t))
     {
      Report(no + "kein Kurs verfuegbar.");
      return;
     }
   double market = (dir == 1 ? t.ask : t.bid);
   if(sl <= 0 || MathAbs(sl / market - 1) > 0.2 || (lo > 0 && MathAbs(lo / market - 1) > 0.2))
     {
      Report(no + "Kurse im Signal passen nicht zum Markt (" + Px(sym, market) + ").");
      return;
     }

   // Einstieg: Markt, wenn der Kurs passt, sonst wartende Order am genannten Preis
   double near = (dir == 1 ? hi : lo);           // Rand der Zone, den der Kurs zuerst erreicht
   double far  = (dir == 1 ? lo : hi);
   double price = market;
   ENUM_ORDER_TYPE type = (dir == 1 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   bool pending = false;
   if(lo > 0)
     {
      double tol = InpTolerancePct / 100.0 * MathAbs(near - sl);
      double above = dir * (market - near);      // > 0: Kurs schlechter als genannt
      double below = dir * (far - market);       // > 0: Kurs hat Einstieg noch nicht erreicht
      if(kind == "limit")
         pending = (above > 0);
      else
         if(kind == "stop")
           {
            pending = (below > 0);
            if(!pending && above > tol)
              {
               Report(no + "Kurs ist schon zu weit ueber den Stop-Einstieg gelaufen.");
               return;
              }
           }
         else
            pending = (above > tol || below > tol);
      if(pending && above > 0)
        {
         price = near;
         type = (dir == 1 ? ORDER_TYPE_BUY_LIMIT : ORDER_TYPE_SELL_LIMIT);
        }
      if(pending && above <= 0)
        {
         price = far;
         type = (dir == 1 ? ORDER_TYPE_BUY_STOP : ORDER_TYPE_SELL_STOP);
        }
     }
   price = RoundToTick(sym, price);
   sl = RoundToTick(sym, sl);
   double dist = dir * (price - sl);
   double spread = t.ask - t.bid;
   if(dist <= 0 || (!pending && dist <= spread))
     {
      Report(no + "Kurs ist schon am oder hinter dem SL.");
      return;
     }
   if(spread > dist * InpMaxSpreadPct / 100.0)
     {
      Report(no + "Spread zu hoch (" + Px(sym, spread) + ").");
      return;
     }

   string parts[];
   int n = StringSplit(tpList, ',', parts);
   double tps[];
   if(n < 1 || n > 9)
     {
      Report(no + "TPs nicht lesbar.");
      return;
     }
   ArrayResize(tps, n);
   for(int i = 0; i < n; i++)
     {
      tps[i] = StringToDouble(parts[i]);
      if(tps[i] == 0)
         continue;
      tps[i] = RoundToTick(sym, tps[i]);
      if(dir * (tps[i] - price) <= 0 || (!pending && dir * (tps[i] - market) <= 0))
        {
         Report(no + "Kurs hat TP " + Px(sym, tps[i]) + " schon erreicht.");
         return;
        }
     }

   int signals = 0;
   bool seen = false;
   double openRisk = 0, today = 0;
   if(!ScanAccount(magic, signals, seen, openRisk) || !TodayResult(today))
     {
      Report(no + "Kontodaten nicht lesbar.");
      return;
     }
   if(seen)
     {
      Report(no + "dieses Signal wurde bereits gehandelt.");
      return;
     }
   if(signals >= InpMaxSignals)
     {
      Report(no + "schon " + IntegerToString(signals) + " Signale offen.");
      return;
     }

   // Lotgroesse aus dem Risiko
   double balance = MathMin(AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY));
   double risk = balance * InpRiskPct / 100.0;
   if(today - openRisk - risk < -AccountInfoDouble(ACCOUNT_BALANCE) * InpDailyLossPct / 100.0)
     {
      Report(no + "Tagesverlust-Stopp (heute " + DoubleToString(today, 2) + ", offenes Risiko " +
             DoubleToString(openRisk, 2) + ").");
      return;
     }
   ENUM_ORDER_TYPE base = (dir == 1 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   double loss = 0, margin = 0;
   if(!OrderCalcProfit(base, sym, 1.0, price, sl, loss) || loss >= 0 ||
      !OrderCalcMargin(base, sym, 1.0, price, margin))
     {
      Report(no + "Risiko nicht berechenbar.");
      return;
     }
   double step = SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP);
   double minLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN);
   double maxLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_MAX);
   double total = risk / -loss;
   if(margin > 0)
      total = MathMin(total, 0.8 * AccountInfoDouble(ACCOUNT_MARGIN_FREE) / margin);
   if(step <= 0 || total < minLot - 1e-9)
     {
      Report(no + "Mindestlot " + DoubleToString(minLot, 2) + " waere mehr Risiko als erlaubt (" +
             DoubleToString(risk, 2) + ").");
      return;
     }
   int legs = (int)MathMin(n, MathFloor(total / minLot + 1e-9));
   double lots = NormalizeDouble(MathMin(maxLot, MathFloor(total / legs / step + 1e-9) * step), 8);

   string what = (dir == 1 ? "BUY " : "SELL ") + sym + (pending ? " wartend @ " : " @ ") + Px(sym, price) +
                 ", SL " + Px(sym, sl) + ", " + IntegerToString(legs) + "x " + DoubleToString(lots, 2) + " Lot, Risiko ca. " +
                 DoubleToString(-loss * lots * legs, 2) + " " + AccountInfoString(ACCOUNT_CURRENCY);
   if(legs < n)
      what += " (Konto zu klein fuer alle " + IntegerToString(n) + " TPs, nur die ersten " + IntegerToString(legs) + ")";
   if(InpModus != MODUS_HANDELN)
     {
      Report("TEST, nicht gehandelt: " + what);
      return;
     }

   trade.SetTypeFillingBySymbol(sym);
   int ok = 0;
   string errors = "";
   for(int i = 0; i < legs; i++)
     {
      trade.SetExpertMagicNumber((ulong)(magic + i));
      string note = "JBCopy TP" + IntegerToString(i + 1);
      bool sent = false;
      if(pending)
         sent = trade.OrderOpen(sym, type, lots, 0, price, sl, tps[i], ORDER_TIME_GTC, 0, note);
      else
         sent = trade.PositionOpen(sym, type, lots, price, sl, tps[i], note);
      if(Accepted(sent))
         ok++;
      else
         errors += " TP" + IntegerToString(i + 1) + ": " + trade.ResultRetcodeDescription() + ".";
     }
   if(ok == legs)
      Report("EROEFFNET: " + what);
   else
      Report("ACHTUNG, nur " + IntegerToString(ok) + " von " + IntegerToString(legs) + " Orders angenommen: " + what + "." + errors);
  }

//+------------------------------------------------------------------+
//| Anweisungen zu einem laufenden Signal                            |
//+------------------------------------------------------------------+
void ManageSignal(long magic, string action, double sl, string tpList)
  {
   string parts[];
   int n = (tpList == "" ? 0 : StringSplit(tpList, ',', parts));
   int found = 0, ok = 0;
   string errors = "", sym = "";
   if(InpModus != MODUS_HANDELN)
     {
      Report("TEST, nicht ausgefuehrt: " + action);
      return;
     }
   if(action != "close" && action != "cancel" && action != "breakeven" && action != "sl" && action != "modify")
     {
      Report("FEHLER: unbekannte Anweisung " + action);
      return;
     }
   for(int i = PositionsTotal() - 1; i >= 0 && action != "cancel"; i--)
     {
      ulong ticket = PositionGetTicket(i);
      long m = PositionGetInteger(POSITION_MAGIC);
      if(ticket == 0 || m / 10 != magic / 10)
         continue;
      found++;
      sym = PositionGetString(POSITION_SYMBOL);
      int leg = (int)(m % 10);
      double newSl = (action == "breakeven" ? PositionGetDouble(POSITION_PRICE_OPEN) : sl);
      double newTp = (action == "modify" && leg < n ? StringToDouble(parts[leg]) : PositionGetDouble(POSITION_TP));
      trade.SetTypeFillingBySymbol(sym);
      bool sent = (action == "close" ? trade.PositionClose(ticket)
                   : trade.PositionModify(ticket, RoundToTick(sym, newSl), RoundToTick(sym, newTp)));
      if(Accepted(sent))
         ok++;
      else
         errors += " " + trade.ResultRetcodeDescription() + ".";
     }
   for(int i = OrdersTotal() - 1; i >= 0 && action != "breakeven"; i--)
     {
      ulong ticket = OrderGetTicket(i);
      long m = OrderGetInteger(ORDER_MAGIC);
      if(ticket == 0 || m / 10 != magic / 10)
         continue;
      found++;
      sym = OrderGetString(ORDER_SYMBOL);
      int leg = (int)(m % 10);
      double newTp = (action == "modify" && leg < n ? StringToDouble(parts[leg]) : OrderGetDouble(ORDER_TP));
      bool sent = (action == "close" || action == "cancel" ? trade.OrderDelete(ticket)
                   : trade.OrderModify(ticket, OrderGetDouble(ORDER_PRICE_OPEN), RoundToTick(sym, sl),
                                       RoundToTick(sym, newTp), ORDER_TIME_GTC, 0));
      if(Accepted(sent))
         ok++;
      else
         errors += " " + trade.ResultRetcodeDescription() + ".";
     }
   if(found == 0)
      Report("Anweisung '" + action + "': kein passender offener Trade.");
   else
      Report((ok == found ? "AUSGEFUEHRT: " : "ACHTUNG, nicht alles ausgefuehrt: ") + action + " " + sym + ", " +
             IntegerToString(ok) + " von " + IntegerToString(found) + "." + errors);
  }

void ExpirePending()
  {
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0 || !IsOurs(OrderGetInteger(ORDER_MAGIC)))
         continue;
      if(TimeTradeServer() - OrderGetInteger(ORDER_TIME_SETUP) < InpPendingHours * 3600)
         continue;
      if(Accepted(trade.OrderDelete(ticket)))
         Report("Wartende Order abgelaufen und geloescht: " + OrderGetString(ORDER_SYMBOL));
     }
  }
//+------------------------------------------------------------------+
