#!/bin/bash
# TESTE NO SISTEMA REAL (manual): os processos de fundo seguem funcionando e com desempenho normal durante o Away.
# Roda cargas (tick, disco, TCP local, CPU leve) + ping + Sunshine; 10 s normal, 40 s em Away, 10 s normal. NAO toque no PC (~70 s).
cd "$(dirname "$0")/.." || exit 1
D=$(mktemp -d); trap 'rm -rf $D' EXIT; fail=0; GW=$(ip route | awk '/default/{print $3; exit}')
ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
away leave >/dev/null; sleep 2
SPID=$(pgrep -x sunshine | head -1); SPORT=$(ss -ltn 2>/dev/null | grep -c ':47990')
python3 tests/workload.py $D/w.log 62 & W=$!
ping -n -i 0.5 -c 130 $GW > $D/ping.log 2>&1 &
sleep 10; T1=$(date +%s.%N); away enter >/dev/null; sleep 40; T2=$(date +%s.%N); away leave >/dev/null; wait $W; sleep 3
python3 - "$D/w.log" "$T1" "$T2" > $D/res <<'PY'
import json, sys, statistics as st
rows = [json.loads(l) for l in open(sys.argv[1])]; t1, t2 = float(sys.argv[2]), float(sys.argv[3])
ph = {"normal antes": [r for r in rows if r["t"] < t1 - 0.5], "AWAY": [r for r in rows if t1 + 3 < r["t"] < t2 - 0.5], "normal depois": [r for r in rows if r["t"] > t2 + 3]}
gaps = [b["t"] - a["t"] for a, b in zip(rows, rows[1:])]
print("maior intervalo entre ticks: %.2f s" % max(gaps))
for k, v in ph.items():
    if v: print(f"{k:14s} disco {st.mean(r['disk'] for r in v):7.0f} MB/s | tcp {st.mean(r['tcp'] for r in v):7.0f} msg/s | cpu {st.mean(r['cpu'] for r in v):8.0f} it/s  (n={len(v)})")
a, n = ph["AWAY"], ph["normal antes"]
for k in ("disk", "tcp", "cpu"): print(f"RATIO {k} {st.mean(r[k] for r in a) / st.mean(r[k] for r in n):.2f}")
print(f"MAXGAP {max(gaps):.2f}")
PY
cat $D/res | grep -v "^RATIO\|^MAXGAP"
r() { grep "^RATIO $1" $D/res | awk '{print $3}'; }
ok "tick sem travar (maior intervalo < 1.6 s)" '[ "$(grep MAXGAP $D/res | awk "{print (\$2<1.6)}")" = 1 ]'
ok "disco em Away >= 60% do normal ($(r disk))" '[ "$(r disk | awk "{print (\$1>=0.6)}")" = 1 ]'
ok "TCP local em Away >= 60% do normal ($(r tcp))" '[ "$(r tcp | awk "{print (\$1>=0.6)}")" = 1 ]'
ok "CPU leve em Away >= 60% do normal ($(r cpu))" '[ "$(r cpu | awk "{print (\$1>=0.6)}")" = 1 ]'
sleep 2; ok "ping ao roteador sem perda" 'grep -q " 0% packet loss" $D/ping.log || tail -2 $D/ping.log | grep -qE "[0-9]+ received" && [ "$(grep -o "[0-9.]*% packet loss" $D/ping.log | tr -d "%a-z ")" = 0 ]'
ok "Sunshine: mesmo processo e UI ainda escutando" '[ "$(pgrep -x sunshine | head -1)" = "$SPID" ] && [ "$(ss -ltn | grep -c :47990)" = "$SPORT" ]'
ok "PipeWire vivo" 'pgrep -x pipewire >/dev/null'
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
