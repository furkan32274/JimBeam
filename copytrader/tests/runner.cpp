// Steuert den EA ueber stdin; test_ea.py schickt Kurse und liest den Kontostand
#include "mql5_shim.h"
void Report(string text); void Execute(string path); string NextFile(); void ExpirePending();
void OpenSignal(long,int,string,string,double,double,double,string); void ManageSignal(long,string,double,string);
#include "ea.inc"
int main(int, char** a) {
  B.dir = a[1]; if (string(a[2]) == "live") InpModus = MODUS_HANDELN;
  if (OnInit() != INIT_SUCCEEDED) return 1;
  string c;
  while (std::cin >> c) {
    if (c == "tick") std::cin >> B.bid >> B.ask;
    if (c == "balance") std::cin >> B.balance;
    if (c == "today") std::cin >> B.today;
    if (c == "allowed") std::cin >> B.allowed;
    if (c == "reject") std::cin >> B.rejectAfter;
    if (c == "shift") std::cin >> B.shift;
    if (c == "run") {
      OnTimer();
      for (auto* l : {&B.pos, &B.ord}) for (auto& x : *l)
        printf("%s %s %d %.2f %.2f %.2f %.2f\n", l == &B.pos ? "pos" : "ord", x.sym.c_str(), x.type, x.lots, x.open, x.sl, x.tp);
      printf("end\n"); fflush(stdout);
    }
  }
}
