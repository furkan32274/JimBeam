#include "mql5_shim.h"
#include "ea.inc"
#include <cassert>
#include <random>
inline long InpMagicOf(){ return InpMagic; }
// runner csv <datei> <startkapital> | runner random <seed> <startkapital>
int main(int c,char**a){
  assert(c==4); string mode=a[1]; S.balance=atof(a[3]);
  if(mode=="csv"){ FILE*f=fopen(a[2],"r"); assert(f); char l[256]; assert(fgets(l,256,f)); int y,m,d,H; double o,h,lo,cl;
    while(fgets(l,256,f)) if(sscanf(l,"%d-%d-%d %d:00:00,%lf,%lf,%lf,%lf",&y,&m,&d,&H,&o,&h,&lo,&cl)==8){
      struct tm t{}; t.tm_year=y-1900;t.tm_mon=m-1;t.tm_mday=d;t.tm_hour=H; S.base.push_back({(datetime)timegm(&t),o,h,lo,cl}); }
    fclose(f); InpScalpTF=InpFibTF=PERIOD_H1; InpScalpTrendTF=InpFibTrendTF=PERIOD_H4; InpHourStart=0; InpHourEnd=24;
  } else { std::mt19937 g(atoi(a[2])); std::normal_distribution<double> n(0,0.00014); double p=1.1; datetime t=1704067200;
    for(int i=0;i<210000;i++,t+=300){ int w=(t/86400+4)%7; if(w==0||w==6) continue;
      MqlRates b{t,p,p,p,p}; for(int k=0;k<5;k++){p+=n(g); b.high=std::max(b.high,p); b.low=std::min(b.low,p);} b.close=p; S.base.push_back(b);} }
  assert(OnInit()==INIT_SUCCEEDED);
  int sw=0,ph=g_phase; for(S.cur=0;S.cur<S.base.size();S.cur++){ OnTick(); if(g_phase!=ph){sw++;ph=g_phase;} S.exits(); }
  int n[3]={},w[3]={}; double R[3]={}; long day=-1; int perDay=0;
  for(auto&t:S.trades){ double lim=t.phase==1?InpRiskPhase1:InpRiskPhase2;
    assert(t.riskPct<=lim+1e-6); assert(t.lots>=0.01);
    assert(t.dir*(t.entry-t.sl)>0); assert(std::fabs(std::fabs(t.tp-t.entry)/std::fabs(t.entry-t.sl)-InpRiskReward)<0.02);
    if(t.t/86400!=day){day=t.t/86400;perDay=0;} assert(++perDay<=InpMaxTradesPerDay);
    n[t.phase]++; w[t.phase]+=t.pnl>0; R[t.phase]+=t.pnl/(std::fabs(t.entry-t.sl)*1e5*t.lots/t.entry); }
  printf("%s %s start=%s ende=%.2f phasenwechsel=%d notaus=%d | P1 n=%d treffer=%.1f%% R/trade=%.3f | P2 n=%d treffer=%.1f%% R/trade=%.3f\n",
    a[1],mode=="csv"?"EURUSD-H1":a[2],a[3],S.balance,sw,g_halted,n[1],n[1]?100.*w[1]/n[1]:0,n[1]?R[1]/n[1]:0,n[2],n[2]?100.*w[2]/n[2]:0,n[2]?R[2]/n[2]:0);
}
