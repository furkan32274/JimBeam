//+------------------------------------------------------------------+
//| JimBeamEA.mq5 - Zwei-Phasen Expert Advisor fuer MetaTrader 5      |
//| Phase 1: Scalping (Trend-Pullback)                               |
//| Phase 2: TBC-Fibonacci (Trend, Break, Confirmation)              |
//|          mit doppelter Bestaetigung (Kerze + RSI)                |
//| Jeder Trade: fester SL, TP = RiskReward x SL-Abstand             |
//| Kein Martingale, kein Grid. KEINE Gewinngarantie.                |
//+------------------------------------------------------------------+
#property copyright "JimBeam"
#property version   "1.00"

#include <Trade/Trade.mqh>

input group "=== Phasen (Kontowaehrung) ==="
input double InpPhase2Balance   = 500.0;    // Ab diesem Kontostand: Phase 2
input double InpPhase1Fallback  = 350.0;    // Darunter: zurueck zu Phase 1
input double InpGoalBalance     = 10000.0;  // Ziel: keine neuen Trades mehr

input group "=== Risiko ==="
input double InpRiskReward      = 2.0;      // Chance-Risiko-Verhaeltnis
input double InpRiskPhase1      = 5.0;      // Risiko je Trade Phase 1 (%)
input double InpRiskPhase2      = 1.5;      // Risiko je Trade Phase 2 (%)
input double InpMaxDailyLoss    = 12.0;     // Tagesverlust-Stopp (%)
input double InpMaxDrawdown     = 40.0;     // Not-Aus: Rueckgang vom Hoechststand (%)
input int    InpMaxTradesPerDay = 8;        // Max. Trades pro Tag
input double InpMaxSpreadPctSL  = 15.0;     // Max. Spread in % des SL-Abstands
input bool   InpResetState      = false;    // Not-Aus/Phase zuruecksetzen (danach wieder false!)

input group "=== Handelszeit (Serverzeit) ==="
input int    InpHourStart       = 8;        // Beginn (Stunde)
input int    InpHourEnd         = 20;       // Ende (Stunde, exklusiv)
input int    InpFridayClose     = 21;       // Freitag: alles schliessen ab Stunde

input group "=== Phase 1: Scalping ==="
input ENUM_TIMEFRAMES InpScalpTF      = PERIOD_M5;   // Einstiegs-Zeitrahmen
input ENUM_TIMEFRAMES InpScalpTrendTF = PERIOD_M15;  // Trend-Zeitrahmen
input int    InpScalpEma        = 20;       // Pullback-EMA
input double InpScalpMinSL      = 1.0;      // Min. SL (x ATR)
input double InpScalpMaxSL      = 2.5;      // Max. SL (x ATR)

input group "=== Phase 2: TBC-Fibonacci ==="
input ENUM_TIMEFRAMES InpFibTF        = PERIOD_M15;  // Einstiegs-Zeitrahmen
input ENUM_TIMEFRAMES InpFibTrendTF   = PERIOD_H1;   // Trend-Zeitrahmen
input int    InpSwingBars       = 3;        // Kerzen links/rechts eines Swings
input int    InpLookback        = 150;      // Suchbereich (Kerzen)
input double InpMinLegATR       = 3.0;      // Mindestgroesse des Impulses (x ATR)
input double InpFibUpper        = 0.500;    // Zone: Beginn
input double InpFibLower        = 0.786;    // Zone: Ende (Setup ungueltig dahinter)

input group "=== Technik ==="
input long   InpMagic           = 7403201;  // Magic Number
input int    InpSlippage        = 20;       // Max. Abweichung (Points)

CTrade   trade;
int      hScalpEma, hScalpRsi, hScalpAtr, hScalpFast, hScalpSlow;
int      hFibRsi, hFibAtr, hFibFast, hFibSlow;
int      g_phase = 1;
bool     g_halted = false;
double   g_peak = 0.0;
double   g_dayEquity = 0.0;
long     g_day = 0;
datetime g_lastBar = 0;
datetime g_lastLeg = 0;

//+------------------------------------------------------------------+
//| Zustand, der einen Neustart ueberlebt                            |
//+------------------------------------------------------------------+
string Key(string name)
  {
   return("JBEA_" + IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)) + "_" +
          IntegerToString(InpMagic) + "_" + name);
  }

double LoadState(string name, double fallback)
  {
   if(!GlobalVariableCheck(Key(name)))
      return(fallback);
   return(GlobalVariableGet(Key(name)));
  }

void SaveState()
  {
   GlobalVariableSet(Key("phase"), (double)g_phase);
   GlobalVariableSet(Key("halted"), g_halted ? 1.0 : 0.0);
   GlobalVariableSet(Key("peak"), g_peak);
   GlobalVariableSet(Key("dayeq"), g_dayEquity);
   GlobalVariableSet(Key("day"), (double)g_day);
   GlobalVariableSet(Key("leg"), (double)g_lastLeg);
   GlobalVariablesFlush();
  }

ENUM_TIMEFRAMES EntryTF()
  {
   return(g_phase == 1 ? InpScalpTF : InpFibTF);
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(InpRiskReward <= 0 || InpRiskPhase1 <= 0 || InpRiskPhase1 > 20 ||
      InpRiskPhase2 <= 0 || InpRiskPhase2 > 20 ||
      InpMaxDailyLoss <= 0 || InpMaxDrawdown <= 0 || InpMaxDrawdown >= 100 ||
      InpPhase1Fallback >= InpPhase2Balance || InpPhase2Balance >= InpGoalBalance ||
      InpSwingBars < 1 || InpLookback < 30 || InpScalpMinSL <= 0 ||
      InpScalpMaxSL < InpScalpMinSL ||
      InpFibUpper <= 0 || InpFibLower <= InpFibUpper || InpFibLower >= 1)
     {
      Print("Ungueltige Eingabewerte.");
      return(INIT_PARAMETERS_INCORRECT);
     }

   hScalpEma  = iMA(_Symbol, InpScalpTF, InpScalpEma, 0, MODE_EMA, PRICE_CLOSE);
   hScalpRsi  = iRSI(_Symbol, InpScalpTF, 14, PRICE_CLOSE);
   hScalpAtr  = iATR(_Symbol, InpScalpTF, 14);
   hScalpFast = iMA(_Symbol, InpScalpTrendTF, 50, 0, MODE_EMA, PRICE_CLOSE);
   hScalpSlow = iMA(_Symbol, InpScalpTrendTF, 200, 0, MODE_EMA, PRICE_CLOSE);
   hFibRsi    = iRSI(_Symbol, InpFibTF, 14, PRICE_CLOSE);
   hFibAtr    = iATR(_Symbol, InpFibTF, 14);
   hFibFast   = iMA(_Symbol, InpFibTrendTF, 50, 0, MODE_EMA, PRICE_CLOSE);
   hFibSlow   = iMA(_Symbol, InpFibTrendTF, 200, 0, MODE_EMA, PRICE_CLOSE);
   if(hScalpEma == INVALID_HANDLE || hScalpRsi == INVALID_HANDLE ||
      hScalpAtr == INVALID_HANDLE || hScalpFast == INVALID_HANDLE ||
      hScalpSlow == INVALID_HANDLE || hFibRsi == INVALID_HANDLE ||
      hFibAtr == INVALID_HANDLE || hFibFast == INVALID_HANDLE ||
      hFibSlow == INVALID_HANDLE)
     {
      Print("Indikatoren konnten nicht geladen werden.");
      return(INIT_FAILED);
     }

   trade.SetExpertMagicNumber((ulong)InpMagic);
   trade.SetDeviationInPoints((ulong)InpSlippage);
   trade.SetTypeFillingBySymbol(_Symbol);

   g_phase = 1;
   g_halted = false;
   g_peak = 0.0;
   g_dayEquity = 0.0;
   g_day = 0;
   g_lastLeg = 0;
   bool fresh = (InpResetState || (bool)MQLInfoInteger(MQL_TESTER));
   if(InpResetState)
      Print("ACHTUNG: Zustand zurueckgesetzt. InpResetState wieder auf false stellen, sonst wirkt der Not-Aus nach Neustarts nicht.");
   if(!fresh)
     {
      g_phase     = (int)LoadState("phase", 1.0);
      g_halted    = (LoadState("halted", 0.0) > 0.5);
      g_peak      = LoadState("peak", 0.0);
      g_dayEquity = LoadState("dayeq", 0.0);
      g_day       = (long)LoadState("day", 0.0);
      g_lastLeg   = (datetime)(long)LoadState("leg", 0.0);
     }
   // Nicht mitten in einer Kerze auf ein altes Signal einsteigen
   g_lastBar = iTime(_Symbol, EntryTF(), 0);
   return(INIT_SUCCEEDED);
  }

void OnDeinit(const int reason)
  {
   SaveState();
   Comment("");
  }

//+------------------------------------------------------------------+
//| Positionen                                                       |
//+------------------------------------------------------------------+
bool HasPosition()
  {
   bool netting = (AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || PositionGetString(POSITION_SYMBOL) != _Symbol)
         continue;
      // Netting: fremde Position im selben Symbol nicht anfassen
      if(netting || PositionGetInteger(POSITION_MAGIC) == InpMagic)
         return(true);
     }
   return(false);
  }

void CloseOwnPositions(string why)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || PositionGetString(POSITION_SYMBOL) != _Symbol ||
         PositionGetInteger(POSITION_MAGIC) != InpMagic)
         continue;
      Print("Schliesse Position: ", why);
      if(!trade.PositionClose(ticket))
         Print("Schliessen fehlgeschlagen: ", trade.ResultRetcodeDescription());
     }
  }

int TradesToday()
  {
   datetime dayStart = (datetime)(g_day * 86400);
   if(!HistorySelect(dayStart, TimeCurrent() + 60))
      return(InpMaxTradesPerDay);
   int n = 0;
   for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
     {
      ulong deal = HistoryDealGetTicket(i);
      if(deal > 0 && HistoryDealGetInteger(deal, DEAL_MAGIC) == InpMagic &&
         HistoryDealGetString(deal, DEAL_SYMBOL) == _Symbol &&
         HistoryDealGetInteger(deal, DEAL_ENTRY) == DEAL_ENTRY_IN)
         n++;
     }
   return(n);
  }

//+------------------------------------------------------------------+
//| Phase, Tagesstart, Hoechststand, Not-Aus                         |
//+------------------------------------------------------------------+
void UpdateState()
  {
   double balance = AccountInfoDouble(ACCOUNT_BALANCE);
   double equity  = AccountInfoDouble(ACCOUNT_EQUITY);
   if(balance <= 0 || equity <= 0)
      return; // Konto noch nicht synchronisiert
   bool changed = false;

   long day = (long)TimeCurrent() / 86400;
   if(day != g_day)
     {
      g_day = day;
      g_dayEquity = equity;
      changed = true;
     }
   if(equity > g_peak)
      g_peak = equity; // wird bei der naechsten Zustandsaenderung/Beenden gespeichert

   int phase = g_phase;
   if(phase == 1 && balance >= InpPhase2Balance)
      phase = 2;
   else
      if(phase == 2 && balance < InpPhase1Fallback)
         phase = 1;
   if(phase != g_phase)
     {
      g_phase = phase;
      g_lastBar = iTime(_Symbol, EntryTF(), 0);
      Print("Wechsel in Phase ", g_phase, " bei Kontostand ", DoubleToString(balance, 2));
      changed = true;
     }
   if(!g_halted && equity <= g_peak * (1.0 - InpMaxDrawdown / 100.0))
     {
      g_halted = true;
      changed = true;
      Print("NOT-AUS: maximaler Rueckgang erreicht. Handel gestoppt.");
     }
   if(changed)
      SaveState();
  }

//+------------------------------------------------------------------+
//| Hilfsfunktionen fuer Signale (nur abgeschlossene Kerzen)         |
//+------------------------------------------------------------------+
bool GetBuffer(int handle, int count, double &out[])
  {
   ArraySetAsSeries(out, true);
   return(CopyBuffer(handle, 0, 1, count, out) == count);
  }

bool GetRates(ENUM_TIMEFRAMES tf, int count, MqlRates &out[])
  {
   ArraySetAsSeries(out, true);
   return(CopyRates(_Symbol, tf, 1, count, out) == count);
  }

// 1 = Aufwaertstrend, -1 = Abwaertstrend, 0 = kein klarer Trend
int TrendDirection(ENUM_TIMEFRAMES tf, int hFast, int hSlow)
  {
   MqlRates bar[];
   double fast[];
   double slow[];
   if(!GetRates(tf, 1, bar) || !GetBuffer(hFast, 1, fast) || !GetBuffer(hSlow, 1, slow))
      return(0);
   if(fast[0] > slow[0] && bar[0].close > slow[0])
      return(1);
   if(fast[0] < slow[0] && bar[0].close < slow[0])
      return(-1);
   return(0);
  }

//+------------------------------------------------------------------+
//| Phase 1: Ruecksetzer an die EMA in Trendrichtung                 |
//+------------------------------------------------------------------+
int ScalpSignal(double &sl, double &minDist, double &maxDist)
  {
   int dir = TrendDirection(InpScalpTrendTF, hScalpFast, hScalpSlow);
   if(dir == 0)
      return(0);
   MqlRates r[];
   double ema[];
   double rsi[];
   double atr[];
   if(!GetRates(InpScalpTF, 2, r) || !GetBuffer(hScalpEma, 2, ema) ||
      !GetBuffer(hScalpRsi, 2, rsi) || !GetBuffer(hScalpAtr, 1, atr) || atr[0] <= 0)
      return(0);
   minDist = InpScalpMinSL * atr[0];
   maxDist = InpScalpMaxSL * atr[0];
   if(dir == 1)
     {
      bool touched = (r[0].low <= ema[0] || r[1].low <= ema[1]);
      if(touched && r[0].close > ema[0] && r[0].close > r[0].open &&
         r[0].close > r[1].high && rsi[0] > 50 && rsi[0] > rsi[1])
        {
         sl = MathMin(r[0].low, r[1].low) - 0.3 * atr[0];
         return(1);
        }
     }
   else
     {
      bool touched = (r[0].high >= ema[0] || r[1].high >= ema[1]);
      if(touched && r[0].close < ema[0] && r[0].close < r[0].open &&
         r[0].close < r[1].low && rsi[0] < 50 && rsi[0] < rsi[1])
        {
         sl = MathMax(r[0].high, r[1].high) + 0.3 * atr[0];
         return(-1);
        }
     }
   return(0);
  }

//+------------------------------------------------------------------+
//| Preise werden mit dir multipliziert: so gilt fuer Short dieselbe |
//| Logik wie fuer Long (Hoch und Tief tauschen die Rollen).         |
//+------------------------------------------------------------------+
double Hi(const MqlRates &b, int dir) { return(dir == 1 ? b.high : -b.low); }
double Lo(const MqlRates &b, int dir) { return(dir == 1 ? b.low : -b.high); }

bool IsPivotHigh(MqlRates &r[], int i, int dir)
  {
   for(int k = 1; k <= InpSwingBars; k++)
      if(Hi(r[i - k], dir) > Hi(r[i], dir) || Hi(r[i + k], dir) >= Hi(r[i], dir))
         return(false);
   return(true);
  }

bool IsPivotLow(MqlRates &r[], int i, int dir)
  {
   for(int k = 1; k <= InpSwingBars; k++)
      if(Lo(r[i - k], dir) < Lo(r[i], dir) || Lo(r[i + k], dir) <= Lo(r[i], dir))
         return(false);
   return(true);
  }

//+------------------------------------------------------------------+
//| Phase 2: T = Trend, B = Break of Structure, C = Confirmation     |
//+------------------------------------------------------------------+
int FibSignal(double &sl, double &minDist, double &maxDist, datetime &legTime)
  {
   // T: uebergeordneter Trend
   int dir = TrendDirection(InpFibTrendTF, hFibFast, hFibSlow);
   if(dir == 0)
      return(0);
   MqlRates r[];
   double rsi[];
   double atr[];
   if(!GetRates(InpFibTF, InpLookback, r) || !GetBuffer(hFibRsi, 3, rsi) ||
      !GetBuffer(hFibAtr, 1, atr) || atr[0] <= 0)
      return(0);

   // B: letztes Swing-Hoch muss das vorherige Swing-Hoch gebrochen haben
   int last = InpLookback - 1 - InpSwingBars;
   int iHigh = -1;
   int iLow = -1;
   int iPrev = -1;
   for(int i = InpSwingBars; i <= last && iPrev < 0; i++)
     {
      if(iHigh < 0)
        {
         if(IsPivotHigh(r, i, dir))
            iHigh = i;
        }
      else
         if(iLow < 0)
           {
            if(IsPivotLow(r, i, dir))
               iLow = i;
           }
         else
            if(IsPivotHigh(r, i, dir))
               iPrev = i;
     }
   if(iPrev < 0)
      return(0);
   double high = Hi(r[iHigh], dir);
   double low  = Lo(r[iLow], dir);
   double leg  = high - low;
   if(high <= Hi(r[iPrev], dir) || leg < InpMinLegATR * atr[0])
      return(0);
   legTime = r[iHigh].time;
   if(legTime == g_lastLeg)
      return(0); // pro Impuls nur ein Trade

   // Ruecksetzer in die Fibonacci-Zone, ohne sie zu durchbrechen
   double zoneTop = high - InpFibUpper * leg;
   double zoneEnd = high - InpFibLower * leg;
   double pullback = Lo(r[0], dir);
   for(int i = 0; i < iHigh; i++)
     {
      if(Hi(r[i], dir) > high)
         return(0);
      pullback = MathMin(pullback, Lo(r[i], dir));
     }
   if(pullback < zoneEnd)
      return(0);
   if(MathMin(Lo(r[0], dir), Lo(r[1], dir)) > zoneTop)
      return(0);

   // C1: Umkehrkerze (Engulfing oder Pin Bar)
   double o0 = dir * r[0].open;
   double c0 = dir * r[0].close;
   double o1 = dir * r[1].open;
   double c1 = dir * r[1].close;
   double range = r[0].high - r[0].low;
   if(range <= 0 || c0 <= o0)
      return(0);
   bool engulfing = (c1 < o1 && c0 >= o1 && o0 <= c1 + 0.1 * atr[0]);
   bool pinBar    = (o0 - Lo(r[0], dir) >= 0.5 * range && Hi(r[0], dir) - c0 <= 0.25 * range);
   if(!engulfing && !pinBar)
      return(0);

   // C2: RSI dreht in Trendrichtung
   double m0 = dir * (rsi[0] - 50.0);
   double m1 = dir * (rsi[1] - 50.0);
   double m2 = dir * (rsi[2] - 50.0);
   if(!(m0 > m1 && m0 > m2 && MathMin(m1, m2) < 0))
      return(0);

   sl = dir * (MathMin(pullback, zoneEnd) - 0.2 * atr[0]);
   minDist = 0.5 * atr[0];
   maxDist = leg;
   return(dir);
  }

//+------------------------------------------------------------------+
//| Lotgroesse aus Risiko; 0 = Trade nicht erlaubt                   |
//+------------------------------------------------------------------+
double CalcLots(ENUM_ORDER_TYPE type, double price, double sl, double riskPct)
  {
   double lossPerLot = 0;
   if(!OrderCalcProfit(type, _Symbol, 1.0, price, sl, lossPerLot) || lossPerLot >= 0)
      return(0);
   double step   = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double minLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(step <= 0)
      return(0);
   double base = MathMin(AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY));
   double lots = base * riskPct / 100.0 / -lossPerLot;

   // Hoechstens 80 % der freien Margin binden
   double marginPerLot = 0;
   if(!OrderCalcMargin(type, _Symbol, 1.0, price, marginPerLot))
      return(0);
   if(marginPerLot > 0)
      lots = MathMin(lots, 0.8 * AccountInfoDouble(ACCOUNT_MARGIN_FREE) / marginPerLot);

   lots = MathMin(maxLot, MathFloor(lots / step + 1e-9) * step);
   if(lots < minLot - 1e-9)
     {
      Print("Trade ausgelassen: Mindestlot waere fuer dieses Konto zu riskant.");
      return(0);
     }
   return(NormalizeDouble(lots, 8));
  }

double RoundToTick(double price)
  {
   double tick = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   if(tick > 0)
      price = MathRound(price / tick) * tick;
   return(NormalizeDouble(price, _Digits));
  }

bool OpenTrade(int dir, double sl, double minDist, double maxDist)
  {
   MqlTick t;
   if(!SymbolInfoTick(_Symbol, t) || t.ask <= 0 || t.bid <= 0)
      return(false);
   double price = (dir == 1 ? t.ask : t.bid);
   double dist  = dir * (price - sl);
   if(dist <= 0 || dist > maxDist)
      return(false);
   dist = MathMax(dist, minDist);

   double spread = t.ask - t.bid;
   if(spread > dist * InpMaxSpreadPctSL / 100.0)
     {
      Print("Trade ausgelassen: Spread zu hoch im Verhaeltnis zum Stop.");
      return(false);
     }
   double stopLevel = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point;
   if(dist - spread <= stopLevel)
      return(false);

   sl = RoundToTick(price - dir * dist);
   double tp = RoundToTick(price + dir * InpRiskReward * MathAbs(price - sl));
   ENUM_ORDER_TYPE type = (dir == 1 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   double lots = CalcLots(type, price, sl, g_phase == 1 ? InpRiskPhase1 : InpRiskPhase2);
   if(lots <= 0)
      return(false);

   string note = (g_phase == 1 ? "JB Scalp" : "JB TBC-Fib");
   bool sent = (dir == 1 ? trade.Buy(lots, _Symbol, price, sl, tp, note)
                : trade.Sell(lots, _Symbol, price, sl, tp, note));
   uint code = trade.ResultRetcode();
   if(!sent || (code != TRADE_RETCODE_DONE && code != TRADE_RETCODE_PLACED &&
                code != TRADE_RETCODE_DONE_PARTIAL))
     {
      Print("Order fehlgeschlagen: ", trade.ResultRetcodeDescription());
      return(false);
     }
   return(true);
  }

//+------------------------------------------------------------------+
void ShowStatus(string status)
  {
   if((bool)MQLInfoInteger(MQL_TESTER) && !(bool)MQLInfoInteger(MQL_VISUAL_MODE))
      return;
   Comment("JimBeamEA | Phase ", g_phase, g_phase == 1 ? " (Scalping)" : " (TBC-Fibonacci)",
           "\nKontostand: ", DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2),
           " | Hoechststand: ", DoubleToString(g_peak, 2),
           "\nStatus: ", status);
  }

void OnTick()
  {
   UpdateState();

   MqlDateTime now;
   TimeToStruct(TimeCurrent(), now);
   bool weekend = (now.day_of_week == 0 || now.day_of_week == 6 ||
                   (now.day_of_week == 5 && now.hour >= InpFridayClose));
   if(g_halted)
     {
      CloseOwnPositions("Not-Aus");
      ShowStatus("NOT-AUS (InpResetState zum Freigeben)");
      return;
     }
   if(weekend)
     {
      CloseOwnPositions("Wochenende");
      ShowStatus("Wochenende");
      return;
     }
   if(AccountInfoDouble(ACCOUNT_BALANCE) >= InpGoalBalance)
     {
      ShowStatus("Ziel erreicht");
      return;
     }

   // Signale nur einmal pro neuer Kerze pruefen
   datetime bar = iTime(_Symbol, EntryTF(), 0);
   if(bar == 0 || bar == g_lastBar)
      return;
   g_lastBar = bar;

   if(now.hour < InpHourStart || now.hour >= InpHourEnd)
     {
      ShowStatus("Ausserhalb der Handelszeit");
      return;
     }
   if(AccountInfoDouble(ACCOUNT_EQUITY) <= g_dayEquity * (1.0 - InpMaxDailyLoss / 100.0))
     {
      ShowStatus("Tagesverlust-Limit erreicht");
      return;
     }
   if(HasPosition())
     {
      ShowStatus("Position offen");
      return;
     }
   if(TradesToday() >= InpMaxTradesPerDay)
     {
      ShowStatus("Max. Trades pro Tag erreicht");
      return;
     }
   ShowStatus("Warte auf Signal");

   double sl = 0;
   double minDist = 0;
   double maxDist = 0;
   if(g_phase == 1)
     {
      int dir = ScalpSignal(sl, minDist, maxDist);
      if(dir != 0)
         OpenTrade(dir, sl, minDist, maxDist);
     }
   else
     {
      datetime legTime = 0;
      int dir = FibSignal(sl, minDist, maxDist, legTime);
      if(dir != 0 && OpenTrade(dir, sl, minDist, maxDist))
        {
         g_lastLeg = legTime;
         SaveState();
        }
     }
  }
//+------------------------------------------------------------------+
