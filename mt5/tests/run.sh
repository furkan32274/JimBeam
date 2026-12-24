#!/bin/bash
# Fuehrt den EA-Code in einer C++-Testumgebung aus (Linux/macOS, g++ noetig).
# Aufruf: tests/run.sh [EURUSD-H1.csv]
set -euo pipefail
cd "$(dirname "$0")"
B=$(mktemp -d); trap 'rm -rf "$B"' EXIT
sed -E -e '/^#(property|include)/d' -e '/^input group/d' -e 's/^input +//' \
  -e 's/(double|MqlRates) &([a-zA-Z]+)\[\]/Arr<\1> \&\2/g' \
  -e 's/^( *)(double|MqlRates) ([a-zA-Z]+)\[\];/\1Arr<\2> \3;/' ../JimBeamEA.mq5 > "$B/ea.inc"
g++ -std=c++17 -O2 -Wall -Wextra -Wno-unused-parameter -Wno-misleading-indentation -I. -I"$B" runner.cpp -o "$B/runner"
if [ $# -ge 1 ]; then for k in 100 1000; do "$B/runner" csv "$1" $k; done; fi
for s in 1 2 3 4 5 6; do "$B/runner" random $s 100; "$B/runner" random $s 1000; done
