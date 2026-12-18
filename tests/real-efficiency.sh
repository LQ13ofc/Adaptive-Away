#!/bin/bash
# TESTE NO SISTEMA REAL (manual): (B) carga pesada nao fica lenta em Away (o perfil sobe sozinho); (C) o que o Away economiza (proxies, sem medidor de tomada).
# NAO toque no PC (~2 min). Ao final tudo volta ao normal.
cd "$(dirname "$0")/.." || exit 1
fail=0; ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
away leave >/dev/null; sleep 3
cat > /tmp/aa-burn.py <<'PY'
import multiprocessing as mp, time, sys
def w(n):
    x = 0
    for i in range(n): x += i * i % 7
    return x
if __name__ == "__main__":
    t = time.perf_counter()
    with mp.Pool(16) as p: p.map(w, [30_000_000] * 16)
    print(f"{time.perf_counter() - t:.2f}")
PY
echo "== B) carga pesada (16 processos, trabalho fixo)"
base=$(python3 /tmp/aa-burn.py); echo "   normal (performance):        ${base} s"
sleep 8; away enter >/dev/null; sleep 4
aw=$(python3 /tmp/aa-burn.py); prof=$(away status | sed -n 1p); echo "   em Away (perfil sobe sozinho): ${aw} s   [$prof]"
sleep 2; away leave >/dev/null; sleep 3
r=$(echo "$aw $base" | awk '{printf "%.2f", $1/$2}'); echo "   razao Away/normal: $r"
ok "carga pesada em Away leva no maximo 1,35x o tempo normal" '[ "$(echo $r | awk "{print (\$1<=1.35)}")" = 1 ]'
echo "== C) economia em repouso (30 s cada; proxies)"
cat > /tmp/aa-meas.py <<'PY'
import glob, sys, time
def r(p):
    try: return open(p).read().strip()
    except OSError: return ""
def idle():
    d = {}; tot = 0
    for st in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpuidle/state*"):
        name = r(st + "/name"); t = int(r(st + "/time") or 0); d[name] = d.get(name, 0) + t; tot += t
    return d
def stat():
    for l in open("/proc/stat"):
        if l.startswith("ctxt"): c = int(l.split()[1])
        if l.startswith("intr"): i = int(l.split()[1])
    return c, i
gp = glob.glob("/sys/class/drm/card*/device/hwmon/hwmon*/power1_average")
dur = float(sys.argv[1]); i0, s0, t0 = idle(), stat(), time.time(); fr, gw = [], []
while time.time() - t0 < dur:
    fr += [int(r(p)) for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq") if r(p)]
    gw += [int(r(p)) / 1e6 for p in gp if r(p)]; time.sleep(0.5)
i1, s1, dt = idle(), stat(), time.time() - t0; ncpu = len(glob.glob("/sys/devices/system/cpu/cpu[0-9]*"))
deep = sum(i1[k] - i0.get(k, 0) for k in i1 if k not in ("POLL", "C1", "C1E")) / (dt * 1e6 * ncpu) * 100
print(f"freq media {sum(fr) / len(fr) / 1000:5.0f} MHz | GPU {sum(gw) / max(len(gw), 1):4.1f} W | C-states fundos (C3+) {deep:4.1f}% do tempo | ctx {(s1[0] - s0[0]) / dt:6.0f}/s | irq {(s1[1] - s0[1]) / dt:6.0f}/s")
PY
sleep 5; n=$(python3 /tmp/aa-meas.py 30); echo "   normal: $n"
away enter >/dev/null; sleep 6; a=$(python3 /tmp/aa-meas.py 30); echo "   Away:   $a  [$(away status | sed -n 1p)]"
away leave >/dev/null; sleep 2; rm -f /tmp/aa-burn.py /tmp/aa-meas.py
fa=$(echo "$a" | sed 's/.*freq media *\([0-9]*\).*/\1/'); fn=$(echo "$n" | sed 's/.*freq media *\([0-9]*\).*/\1/')
ok "frequencia media em Away menor que no normal ($fa < $fn MHz)" '[ $fa -lt $fn ]'
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
