// Minimaler MQL5-Ersatz mit simuliertem Broker, um den EA-Code auf Linux/macOS zu testen.
// Ersetzt weder MetaEditor noch ein Demokonto.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>
using std::string;
typedef long long datetime; typedef unsigned long ulong; typedef unsigned int uint; typedef unsigned short ushort;
template<class T> struct Arr { std::vector<T> v; T& operator[](int i){ return v.at(i); } };
template<class T> int ArrayResize(Arr<T>& a,int n){ a.v.resize(n); return n; }

enum { INIT_SUCCEEDED, INIT_FAILED, INIT_PARAMETERS_INCORRECT, INVALID_HANDLE=-1 };
enum { ACCOUNT_MARGIN_MODE, ACCOUNT_TRADE_MODE, ACCOUNT_BALANCE, ACCOUNT_EQUITY, ACCOUNT_MARGIN_FREE, ACCOUNT_CURRENCY,
       ACCOUNT_TRADE_ALLOWED, ACCOUNT_TRADE_EXPERT };
enum { ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=2, ACCOUNT_TRADE_MODE_REAL=2 };
enum { TERMINAL_TRADE_ALLOWED, MQL_TRADE_ALLOWED };
enum { FILE_READ=1, FILE_WRITE=2, FILE_TXT=4, FILE_ANSI=8, FILE_COMMON=16, FILE_REWRITE=32 };
enum ENUM_ORDER_TYPE { ORDER_TYPE_BUY, ORDER_TYPE_SELL, ORDER_TYPE_BUY_LIMIT, ORDER_TYPE_SELL_LIMIT, ORDER_TYPE_BUY_STOP, ORDER_TYPE_SELL_STOP };
enum { ORDER_TIME_GTC };
enum { POSITION_TYPE_BUY, POSITION_TYPE_SELL };
enum { SYMBOL_DIGITS, SYMBOL_TRADE_MODE, SYMBOL_TRADE_MODE_FULL=4 };
enum { SYMBOL_TRADE_TICK_SIZE, SYMBOL_VOLUME_STEP, SYMBOL_VOLUME_MIN, SYMBOL_VOLUME_MAX };
enum { POSITION_MAGIC, POSITION_TYPE, POSITION_SYMBOL, POSITION_VOLUME, POSITION_PRICE_CURRENT, POSITION_PRICE_OPEN, POSITION_SL, POSITION_TP };
enum { ORDER_MAGIC, ORDER_TYPE, ORDER_SYMBOL, ORDER_VOLUME_CURRENT, ORDER_PRICE_OPEN, ORDER_SL, ORDER_TP, ORDER_TIME_SETUP };
enum { DEAL_TYPE, DEAL_TYPE_BUY=0, DEAL_TYPE_SELL=1 };
enum { DEAL_PROFIT, DEAL_SWAP, DEAL_COMMISSION, DEAL_FEE };
enum { TRADE_RETCODE_PLACED=10008, TRADE_RETCODE_DONE, TRADE_RETCODE_DONE_PARTIAL, TRADE_RETCODE_INVALID_STOPS=10016, TRADE_RETCODE_NO_CHANGES=10025 };
struct MqlTick { double bid, ask; };

struct Item { ulong ticket; long magic; string sym; int type; double lots, open, sl, tp; datetime t; };
struct Broker {
  double bid=2650, ask=2650.2, balance=10000, today=0; bool allowed=true; long shift=0; int rejectAfter=-1;
  string dir; std::vector<string> symbols{"EURUSD","XAUUSDT","XAUUSD.r","XAUUSD.raw"};
  std::vector<Item> pos, ord, hist; ulong next=1; size_t p=0,o=0;
  double contract=100;                          // Gold: 100 Unzen je Lot, Konto in USD
  double cur(const Item& i){ return i.type==0?bid:ask; }
  double pnl(const Item& i){ return (i.type==0?1:-1)*(cur(i)-i.open)*i.lots*contract; }
  double equity(){ double e=balance; for(auto&i:pos) e+=pnl(i); return e; }
};
inline Broker B;

inline double MathAbs(double x){return std::fabs(x);} inline double MathMin(double a,double b){return std::min(a,b);}
inline double MathFloor(double x){return std::floor(x);} inline double MathRound(double x){return std::round(x);}
inline double NormalizeDouble(double x,int d){ double p=std::pow(10,d); return std::round(x*p)/p; }
inline string DoubleToString(double x,int d){ char b[64]; snprintf(b,64,"%.*f",d,x); return b; }
inline string IntegerToString(long x,int w=0,char f=' '){ string s=std::to_string(x); while((int)s.size()<w) s=string(1,f)+s; return s; }
inline double StringToDouble(const string&s){ return atof(s.c_str()); } inline long StringToInteger(const string&s){ return atol(s.c_str()); }
inline int StringLen(const string&s){ return (int)s.size(); } inline int StringCompare(const string&a,const string&b){ return a.compare(b); }
inline int StringFind(const string&s,const string&f){ auto p=s.find(f); return p==string::npos?-1:(int)p; }
inline string StringSubstr(const string&s,int a,int n=-1){ return s.substr(a,n<0?string::npos:n); }
inline ushort StringGetCharacter(const string&s,int i){ return s.at(i); }
inline int StringSplit(const string&s,ushort c,Arr<string>&o){ o.v.clear(); std::stringstream ss(s); string t; while(std::getline(ss,t,(char)c)) o.v.push_back(t); return (int)o.v.size(); }
template<class...A> void Print(A...){ } template<class...A> void Comment(A...){ }
inline bool EventSetTimer(int){return true;} inline void EventKillTimer(){} inline int GetLastError(){return 0;} inline void Sleep(int){}
inline datetime TimeGMT(){return time(nullptr)+B.shift;} inline datetime TimeLocal(){return TimeGMT();} inline datetime TimeTradeServer(){return TimeGMT();}

inline string P(string f){ std::replace(f.begin(),f.end(),'\\','/'); return B.dir+"/"+f; }
inline std::vector<string> found; inline size_t foundAt;
inline bool FileFindNext(long,string&n){ if(foundAt>=found.size()) return false; n=found[foundAt++]; return true; }
inline long FileFindFirst(const string& pat,string&n,int){ found.clear(); foundAt=0;
  for(auto&e:std::filesystem::directory_iterator(P(pat.substr(0,pat.find('\\'))))){ string f=e.path().filename(); if(f.rfind("in_",0)==0) found.push_back(f);}
  return FileFindNext(0,n)?1:INVALID_HANDLE; }
inline void FileFindClose(long){}
inline bool FileMove(const string&a,int,const string&b,int){ std::error_code e; std::filesystem::rename(P(a),P(b),e); return !e; }
inline std::fstream F;
inline int FileOpen(const string&f,int m){ F.close(); F.clear(); F.open(P(f),(m&FILE_WRITE)?std::ios::out:std::ios::in); return F?1:INVALID_HANDLE; }
inline bool FileIsEnding(int){ return F.peek()==EOF; } inline string FileReadString(int){ string s; std::getline(F,s); return s; }
inline void FileWriteString(int,const string&s){ F<<s; } inline void FileClose(int){ F.close(); }

inline long AccountInfoInteger(int k){ return k==ACCOUNT_MARGIN_MODE||k==ACCOUNT_TRADE_MODE?2:1; }
inline double AccountInfoDouble(int k){ return k==ACCOUNT_BALANCE?B.balance:B.equity(); }
inline string AccountInfoString(int){ return "USD"; }
inline long TerminalInfoInteger(int){return B.allowed;} inline long MQLInfoInteger(int){return 1;}
inline int SymbolsTotal(bool){return (int)B.symbols.size();} inline string SymbolName(int i,bool){return B.symbols[i];}
inline bool SymbolExist(const string&s,bool&c){ c=false; return std::count(B.symbols.begin(),B.symbols.end(),s)>0; }
inline bool SymbolSelect(const string&,bool){return true;} inline bool SymbolInfoTick(const string&,MqlTick&t){ t={B.bid,B.ask}; return true; }
inline long SymbolInfoInteger(const string&,int k){ return k==SYMBOL_DIGITS?2:4; }
inline double SymbolInfoDouble(const string&,int k){ return k==SYMBOL_VOLUME_MAX?50:0.01; }
inline bool OrderCalcProfit(ENUM_ORDER_TYPE t,const string&,double l,double a,double b,double&r){ r=(t==0?1:-1)*(b-a)*l*B.contract; return true; }
inline bool OrderCalcMargin(ENUM_ORDER_TYPE,const string&,double l,double p,double&r){ r=p*l*B.contract/30; return true; }

inline int PositionsTotal(){return (int)B.pos.size();} inline int OrdersTotal(){return (int)B.ord.size();}
inline ulong PositionGetTicket(int i){ B.p=i; return B.pos.at(i).ticket; } inline ulong OrderGetTicket(int i){ B.o=i; return B.ord.at(i).ticket; }
inline long PositionGetInteger(int k){ auto&x=B.pos.at(B.p); return k==POSITION_MAGIC?x.magic:x.type; }
inline string PositionGetString(int){ return B.pos.at(B.p).sym; }
inline double PositionGetDouble(int k){ auto&x=B.pos.at(B.p); return k==POSITION_VOLUME?x.lots:k==POSITION_PRICE_CURRENT?B.cur(x):k==POSITION_PRICE_OPEN?x.open:k==POSITION_SL?x.sl:x.tp; }
inline long OrderGetInteger(int k){ auto&x=B.ord.at(B.o); return k==ORDER_MAGIC?x.magic:k==ORDER_TYPE?x.type:x.t; }
inline string OrderGetString(int){ return B.o<B.ord.size()?B.ord[B.o].sym:"XAUUSD.r"; }
inline double OrderGetDouble(int k){ auto&x=B.ord.at(B.o); return k==ORDER_VOLUME_CURRENT?x.lots:k==ORDER_PRICE_OPEN?x.open:k==ORDER_SL?x.sl:x.tp; }
inline bool HistorySelect(datetime,datetime){return true;}
inline int HistoryDealsTotal(){return 1;} inline ulong HistoryDealGetTicket(int){return 1;} inline long HistoryDealGetInteger(ulong,int){return 0;}
inline double HistoryDealGetDouble(ulong,int k){ return k==DEAL_PROFIT?B.today:0; }
inline int HistoryOrdersTotal(){return (int)B.hist.size();} inline ulong HistoryOrderGetTicket(int i){return i+1;}
inline long HistoryOrderGetInteger(ulong t,int){ return B.hist.at(t-1).magic; }

// Prueft Orders so streng wie ein Broker: SL/TP und Preis muessen auf der richtigen Seite liegen
struct CTrade { long magic=0; uint rc=0;
  bool R(uint c){ rc=c; return c==TRADE_RETCODE_DONE||c==TRADE_RETCODE_PLACED; }
  void SetDeviationInPoints(ulong){} void SetTypeFillingBySymbol(const string&){} void SetExpertMagicNumber(ulong m){ magic=(long)m; }
  uint ResultRetcode(){return rc;} string ResultRetcodeDescription(){ return rc==TRADE_RETCODE_INVALID_STOPS?"invalid stops":"code "+std::to_string(rc); }
  static bool stops(int d,double p,double sl,double tp){ return (!sl||d*(p-sl)>0)&&(!tp||d*(tp-p)>0); }
  bool PositionOpen(const string&s,ENUM_ORDER_TYPE t,double l,double,double sl,double tp,const string&){
    int d=t==0?1:-1; if(B.rejectAfter==0) return R(10019); if(B.rejectAfter>0) B.rejectAfter--;
    if(!stops(d,t==0?B.bid:B.ask,sl,tp)) return R(TRADE_RETCODE_INVALID_STOPS);
    B.pos.push_back({B.next++,magic,s,(int)t,l,t==0?B.ask:B.bid,sl,tp,TimeGMT()}); B.hist.push_back(B.pos.back()); return R(TRADE_RETCODE_DONE); }
  bool OrderOpen(const string&s,ENUM_ORDER_TYPE t,double l,double,double p,double sl,double tp,int,datetime,const string&){
    int d=(t==ORDER_TYPE_BUY_LIMIT||t==ORDER_TYPE_BUY_STOP)?1:-1;
    bool side=t==ORDER_TYPE_BUY_LIMIT?p<B.ask:t==ORDER_TYPE_BUY_STOP?p>B.ask:t==ORDER_TYPE_SELL_LIMIT?p>B.bid:p<B.bid;
    if(!side) return R(10015); if(!stops(d,p,sl,tp)) return R(TRADE_RETCODE_INVALID_STOPS);
    B.ord.push_back({B.next++,magic,s,(int)t,l,p,sl,tp,TimeGMT()}); return R(TRADE_RETCODE_PLACED); }
  bool PositionClose(ulong k){ for(size_t i=0;i<B.pos.size();i++) if(B.pos[i].ticket==k){ double x=B.pnl(B.pos[i]); B.balance+=x; B.today+=x; B.pos.erase(B.pos.begin()+i); return R(TRADE_RETCODE_DONE);} return R(10036); }
  bool PositionModify(ulong k,double sl,double tp){ for(auto&x:B.pos) if(x.ticket==k){ if(!stops(x.type==0?1:-1,B.cur(x),sl,tp)) return R(TRADE_RETCODE_INVALID_STOPS); x.sl=sl;x.tp=tp; return R(TRADE_RETCODE_DONE);} return R(10036); }
  bool OrderDelete(ulong k){ for(size_t i=0;i<B.ord.size();i++) if(B.ord[i].ticket==k){ B.hist.push_back(B.ord[i]); B.ord.erase(B.ord.begin()+i); return R(TRADE_RETCODE_DONE);} return R(10036); }
  bool OrderModify(ulong k,double p,double sl,double tp,int,datetime){ for(auto&x:B.ord) if(x.ticket==k){ x.open=p;x.sl=sl;x.tp=tp; return R(TRADE_RETCODE_DONE);} return R(10036); }
};
