"""Monte-Carlo: Wie wahrscheinlich ist 100 -> 500 -> 10.000 EUR bei 2:1 CRV?
Annahmen: 5 % / 1,5 % Risiko, Not-Aus bei -40 %, Kosten 0,1 R je Trade, max. 5000 Trades."""
import numpy as np

rng = np.random.default_rng(1)
N = 20000
print("Trefferquote  500 EUR erreicht  10.000 EUR erreicht  Not-Aus  Median Trades bis 500 / 10.000")
for p in (0.33, 0.367, 0.40, 0.45, 0.50):
    bal = np.full(N, 100.0); peak = bal.copy(); phase2 = np.zeros(N, bool)
    alive = np.ones(N, bool); t500 = np.zeros(N); t10k = np.zeros(N); halted = np.zeros(N, bool)
    for t in range(1, 5001):
        r = np.where(rng.random(N) < p, 2.0, -1.0) - 0.1
        bal = np.where(alive, bal * (1 + np.where(phase2, 0.015, 0.05) * r), bal)
        peak = np.maximum(peak, bal)
        t500[(t500 == 0) & (bal >= 500)] = t
        phase2 = (phase2 & (bal >= 350)) | (bal >= 500)
        t10k[(t10k == 0) & (bal >= 10000)] = t
        halted |= alive & (bal <= 0.6 * peak)
        alive &= ~halted & (bal < 10000)
    med = lambda x: f"{np.median(x[x > 0]):.0f}" if (x > 0).any() else "-"
    print(f"{p:11.1%} {np.mean(t500 > 0):17.1%} {np.mean(t10k > 0):20.1%} {halted.mean():8.1%}  {med(t500)} / {med(t10k)}")
