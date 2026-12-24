// Minimaler MQL5-Ersatz: fuehrt den unveraenderten EA-Code auf Kerzendaten aus.
// Ersetzt weder MetaEditor noch den MT5-Strategietester.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <map>
#include <string>
#include <vector>
using std::string;
typedef long long datetime; typedef unsigned long ulong; typedef unsigned int uint;
enum ENUM_TIMEFRAMES { PERIOD_M5=5, PERIOD_M15=15, PERIOD_H1=60, PERIOD_H4=240 };
enum ENUM_ORDER_TYPE { ORDER_TYPE_BUY, ORDER_TYPE_SELL };
enum { INIT_SUCCEEDED, INIT_FAILED, INIT_PARAMETERS_INCORRECT, MODE_EMA, PRICE_CLOSE, INVALID_HANDLE=-1 };
enum { ACCOUNT_LOGIN, ACCOUNT_MARGIN_MODE, ACCOUNT_BALANCE, ACCOUNT_EQUITY, ACCOUNT_MARGIN_FREE, ACCOUNT_MARGIN_MODE_RETAIL_HEDGING };
enum { MQL_TESTER, MQL_VISUAL_MODE, POSITION_SYMBOL, POSITION_MAGIC, DEAL_MAGIC, DEAL_SYMBOL, DEAL_ENTRY, DEAL_ENTRY_IN };
enum { SYMBOL_VOLUME_STEP, SYMBOL_VOLUME_MIN, SYMBOL_VOLUME_MAX, SYMBOL_TRADE_TICK_SIZE, SYMBOL_TRADE_STOPS_LEVEL };
enum { TRADE_RETCODE_PLACED=10008, TRADE_RETCODE_DONE, TRADE_RETCODE_DONE_PARTIAL };
struct MqlRates { datetime time; double open, high, low, close; };
struct MqlTick { double bid, ask; };
struct MqlDateTime { int hour, day_of_week; };
// Series-Array mit Grenzpruefung (Index 0 = neueste Kerze)
template<class T> struct Arr { std::vector<T> v; T& operator[](int i){ return v.at(i); } };
template<class T> void ArraySetAsSeries(Arr<T>&, bool) {}
static const string _Symbol="EURUSD"; static const int _Digits=5; static const double _Point=1e-5;

struct Trade { datetime t; int phase, dir; double lots, entry, sl, tp, exit, pnl, riskPct, bal; };
struct Sim {
  std::vector<MqlRates> base; int baseMin=5; size_t cur=0; double spread=0.0001, commission=7.0;
  double balance=100; double leverage=30; bool open=false; Trade p{}; std::vector<Trade> trades;
  std::map<int,std::vector<MqlRates>> tf; std::map<int,std::vector<int>> idx; std::vector<datetime> entries;
  struct Ind { int tf; std::vector<double> v; }; std::vector<Ind> ind; std::map<string,double> gv;
  void build(int m) {
    if (tf.count(m)) return; auto& o=tf[m]; auto& ix=idx[m];
    for (auto& b:base){ datetime t=b.time/(m*60)*(m*60);
      if(o.empty()||o.back().time!=t){MqlRates n=b;n.time=t;o.push_back(n);}
      else {o.back().high=std::max(o.back().high,b.high);o.back().low=std::min(o.back().low,b.low);o.back().close=b.close;}
      ix.push_back((int)o.size()-1);} }
  double bid(){ return base[cur].open; }  // OnTick laeuft nur zur Kerzeneroeffnung
  double usd2acc(){ return 1.0/bid(); }   // EUR-Konto, EURUSD
  double floating(){ return !open?0:p.dir*((p.dir==1?bid():bid()+spread)-p.entry)*p.lots*1e5*usd2acc(); }
  void close(double px){ p.exit=px; p.pnl=(p.dir*(px-p.entry)*1e5-commission)*p.lots*usd2acc();
    balance+=p.pnl; p.bal=balance; trades.push_back(p); open=false; }
  void exits(){ if(!open) return; auto&b=base[cur]; double s=p.dir==1?0:spread;
    double o=b.open+s, adverse=p.dir==1?b.low+s:b.high+s, good=p.dir==1?b.high+s:b.low+s;
    if(p.dir*(o-p.sl)<=0) close(o); else if(p.dir*(o-p.tp)>=0) close(p.tp);
    else if(p.dir*(adverse-p.sl)<=0) close(p.sl);  // SL zuerst = pessimistisch
    else if(p.dir*(good-p.tp)>=0) close(p.tp); }
};
inline Sim S; extern int g_phase;
inline datetime TimeCurrent(){ return S.base[S.cur].time; }
inline void TimeToStruct(datetime t, MqlDateTime& d){ d.hour=t/3600%24; d.day_of_week=(t/86400+4)%7; }
inline datetime iTime(const string&, int m, int){ S.build(m); return S.tf[m][S.idx[m][S.cur]].time; }
template<class T,class V> int copyN(const std::vector<V>& src,int last,int n,Arr<T>& out){
  if(last-n+1<0) return -1; out.v.clear(); for(int i=0;i<n;i++) out.v.push_back(src[last-i]); return n; }
// Nur abgeschlossene Kerzen: Abbruch bei Blick in die Zukunft
inline void closedOnly(int s){ if(s<1){ fprintf(stderr,"Zugriff auf unfertige Kerze\n"); abort(); } }
inline int CopyRates(const string&, int m, int s, int n, Arr<MqlRates>& o){ closedOnly(s); S.build(m); return copyN(S.tf[m],S.idx[m][S.cur]-s,n,o); }
inline int CopyBuffer(int h,int,int s,int n,Arr<double>& o){ closedOnly(s); auto& i=S.ind.at(h); int last=S.idx[i.tf][S.cur]-s; if(last<250) return -1; return copyN(i.v,last,n,o); }
inline int addInd(int m,std::vector<double> v){ S.ind.push_back({m,v}); return S.ind.size()-1; }
inline int iMA(const string&,int m,int n,int,int,int){ S.build(m); std::vector<double> v; double e=0; for(auto&b:S.tf[m]){ e=v.empty()?b.close:e+(b.close-e)*2/(n+1); v.push_back(e);} return addInd(m,v); }
inline int iRSI(const string&,int m,int n,int){ S.build(m); std::vector<double> v; double u=0,d=0,pc=0; for(auto&b:S.tf[m]){ double c=v.empty()?0:b.close-pc; pc=b.close; u+=(std::max(c,0.)-u)/n; d+=(std::max(-c,0.)-d)/n; v.push_back(u+d>0?100*u/(u+d):50);} return addInd(m,v); }
inline int iATR(const string&,int m,int n){ S.build(m); std::vector<double> v,tr; double sum=0,pc=0; for(auto&b:S.tf[m]){ double t=tr.empty()?b.high-b.low:std::max(b.high,pc)-std::min(b.low,pc); pc=b.close; tr.push_back(t); sum+=t; if((int)tr.size()>n) sum-=tr[tr.size()-1-n]; v.push_back(sum/n);} return addInd(m,v); }
inline long AccountInfoInteger(int w){ return w==ACCOUNT_MARGIN_MODE?(long)ACCOUNT_MARGIN_MODE_RETAIL_HEDGING:1; }
inline double AccountInfoDouble(int w){ return w==ACCOUNT_BALANCE?S.balance:S.balance+S.floating(); }
inline long MQLInfoInteger(int w){ return w==MQL_TESTER; }
inline int PositionsTotal(){ return S.open; } inline ulong PositionGetTicket(int){ return 1; }
inline string PositionGetString(int){ return _Symbol; } inline long InpMagicOf(); 
inline long PositionGetInteger(int){ return InpMagicOf(); }
inline bool HistorySelect(datetime a,datetime){ S.entries.erase(std::remove_if(S.entries.begin(),S.entries.end(),[&](datetime t){return t<a;}),S.entries.end()); return true; }
inline int HistoryDealsTotal(){ return S.entries.size(); } inline ulong HistoryDealGetTicket(int i){ return i+1; }
inline long HistoryDealGetInteger(ulong,int w){ return w==DEAL_MAGIC?InpMagicOf():(long)DEAL_ENTRY_IN; }
inline string HistoryDealGetString(ulong,int){ return _Symbol; }
inline double SymbolInfoDouble(const string&,int w){ return w==SYMBOL_VOLUME_MAX?100:w==SYMBOL_TRADE_TICK_SIZE?1e-5:0.01; }
inline long SymbolInfoInteger(const string&,int){ return 0; }
inline bool SymbolInfoTick(const string&,MqlTick& t){ t.bid=S.bid(); t.ask=t.bid+S.spread; return true; }
inline bool OrderCalcProfit(int ty,const string&,double l,double a,double b,double& r){ r=(ty==ORDER_TYPE_BUY?1:-1)*(b-a)*1e5*l*S.usd2acc(); return true; }
inline bool OrderCalcMargin(int,const string&,double l,double,double& r){ r=1e5*l/S.leverage; return true; }
inline bool GlobalVariableCheck(const string& k){ return S.gv.count(k); } inline double GlobalVariableGet(const string& k){ return S.gv[k]; }
inline void GlobalVariableSet(const string& k,double v){ S.gv[k]=v; } inline void GlobalVariablesFlush(){}
inline string IntegerToString(long v){ return std::to_string(v); } inline string DoubleToString(double v,int){ return std::to_string(v); }
inline double MathMin(double a,double b){return std::min(a,b);} inline double MathMax(double a,double b){return std::max(a,b);}
inline double MathAbs(double a){return std::fabs(a);} inline double MathFloor(double a){return std::floor(a);} inline double MathRound(double a){return std::round(a);}
inline double NormalizeDouble(double v,int d){ double f=std::pow(10,d); return std::round(v*f)/f; }
template<class...A> void Print(A...){} template<class...A> void Comment(A...){}
struct CTrade {
  void SetExpertMagicNumber(ulong){} void SetDeviationInPoints(ulong){} void SetTypeFillingBySymbol(const string&){}
  uint ResultRetcode(){ return TRADE_RETCODE_DONE; } string ResultRetcodeDescription(){ return ""; }
  bool send(int d,double l,double px,double sl,double tp){ if(S.open) abort();
    double risk=std::fabs(px-sl)*1e5*l*S.usd2acc()/S.balance*100;
    S.p={TimeCurrent(),g_phase,d,l,px,sl,tp,0,0,risk,0}; S.open=true; S.entries.push_back(TimeCurrent()); return true; }
  bool Buy(double l,const string&,double px,double sl,double tp,const string&){ return send(1,l,px,sl,tp); }
  bool Sell(double l,const string&,double px,double sl,double tp,const string&){ return send(-1,l,px,sl,tp); }
  bool PositionClose(ulong){ S.close(S.p.dir==1?S.bid():S.bid()+S.spread); return true; }
};
