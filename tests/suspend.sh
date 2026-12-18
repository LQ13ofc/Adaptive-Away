#!/bin/bash
# away-suspend (botao Suspender) e away power (conta de watts), com socket, sudo e leituras falsos.
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); trap 'rm -rf $T' EXIT; fail=0; mkdir -p $T/bin $T/u/1000
ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
printf '#!/bin/bash\necho "$@" >> %s/log\n' "$T" > $T/bin/logger; printf '#!/bin/bash\nshift; shift; shift; shift; exec "$@"\n' > $T/bin/systemd-run; chmod +x $T/bin/*
export PATH=$T/bin:$PATH AWAY_USERRT=$T/u
# 1) sem daemon: falha e registra o erro (nada de "silencio")
./away-suspend; rc=$?; ok "sem away-daemon: unidade falha (rc=$rc)" '[ $rc != 0 ]'; ok "sem away-daemon: erro registrado" 'grep -q "nenhum away-daemon" $T/log'
# 2) com daemon: o comando enter chega ao socket
python3 - $T/u/1000/away.sock $T/got <<'PY' &
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.bind(sys.argv[1]); s.settimeout(8)
open(sys.argv[2], "w").write(s.recv(64).decode())
PY
L=$!; sleep 0.5; ./away-suspend send; rc=$?; wait $L
ok "com away-daemon: socket recebe 'enter' e rc=0" '[ "$(cat $T/got)" = enter ] && [ $rc = 0 ]'
rm -f $T/u/1000/away.sock; ./away-suspend send; ok "send sem socket vivo: registra erro" 'grep -c "nenhum away-daemon" $T/log | grep -q "^2$"'
# 3) away power: 5 W constantes, com volta do contador (max 10 J, +5 J/s)
printf '#!/bin/bash\npython3 - <<PY\nimport time\nt=int(time.time()*5e6)\nfor n,m in (("package-0",10_000_000),("dram",10_000_000)): print(n, t %% m, m)\nPY\n' > $T/bin/tune; chmod +x $T/bin/tune
printf '#!/bin/bash\nwhile [ "${1#-}" != "$1" ]; do shift; done; exec "$@"\n' > $T/bin/sudo; chmod +x $T/bin/sudo
mkdir -p $T/hw; echo 3000000 > $T/hw/p1
out=$(AWAY_TUNE=$T/bin/tune AWAY_GPU_GLOB=$T/hw/p1 HOME=$T ./away-ctl power 1); echo "$out" | sed 's/^/   /'
w=$(echo "$out" | sed -n 's/^WATTS //p')
ok "pkg = 5 W apesar da volta do contador" 'echo "$w" | sed "s/.*pkg=\([0-9.]*\).*/\1/" | awk "{exit !(\$1>4.8 && \$1<5.2)}"'
ok "gpu = 3 W (sensor falso)" 'echo "$w" | grep -q "gpu=3.00"'
ok "tomada = (5+5+3+26)/0,85 = 45,9 W" 'echo "$w" | sed "s/.*wall=\([0-9.]*\).*/\1/" | awk "{exit !(\$1>45.5 && \$1<46.3)}"'
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
