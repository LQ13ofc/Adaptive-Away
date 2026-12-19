#!/bin/bash
# away-suspend (botao Suspender) e away power (conta de watts), com socket, sudo e leituras falsos.
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); trap 'rm -rf $T' EXIT; fail=0; mkdir -p $T/bin $T/u/1000
ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
printf '#!/bin/bash\necho "$@" >> %s/log\n' "$T" > $T/bin/logger; printf '#!/bin/bash\nshift; shift; shift; shift; shift; exec "$@"\n' > $T/bin/systemd-run; chmod +x $T/bin/*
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
# 2b) away.sock como link simbolico para outro socket: o root NAO segue
rm -f $T/got $T/u/1000/away.sock
python3 - $T/alvo.sock $T/got <<'PY' &
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.bind(sys.argv[1]); s.settimeout(3)
try: open(sys.argv[2], "w").write(s.recv(64).decode())
except OSError: pass
PY
L=$!; sleep 0.5; ln -s $T/alvo.sock $T/u/1000/away.sock; ./away-suspend send; wait $L
ok "link simbolico no lugar do away.sock: nada enviado" '[ ! -s $T/got ]'
rm -f $T/u/1000/away.sock; ./away-suspend send; ok "send sem socket vivo: registra erro" 'grep -c "nenhum away-daemon" $T/log | grep -q "^3$"'
# 3) away power: 5 W constantes, com volta do contador (max 10 J, +5 J/s)
printf '#!/bin/bash\npython3 - <<PY\nimport time\nt=int(time.time()*5e6)\nfor n,m in (("package-0",10_000_000),("dram",10_000_000)): print(n, t %% m, m)\nPY\n' > $T/bin/tune; chmod +x $T/bin/tune
printf '#!/bin/bash\nwhile [ "${1#-}" != "$1" ]; do shift; done; exec "$@"\n' > $T/bin/sudo; chmod +x $T/bin/sudo
mkdir -p $T/hw; echo 3000000 > $T/hw/p1
out=$(AWAY_TUNE=$T/bin/tune AWAY_GPU_GLOB=$T/hw/p1 HOME=$T ./away-ctl power 1); echo "$out" | sed 's/^/   /'
w=$(echo "$out" | sed -n 's/^WATTS //p')
ok "pkg = 5 W apesar da volta do contador" 'echo "$w" | sed "s/.*pkg=\([0-9.]*\).*/\1/" | awk "{exit !(\$1>4.8 && \$1<5.2)}"'
ok "gpu = 3 W (sensor falso)" 'echo "$w" | grep -q "gpu=3.00"'
ok "tomada = (5+5+3+26)/0,85 = 45,9 W" 'echo "$w" | sed "s/.*wall=\([0-9.]*\).*/\1/" | awk "{exit !(\$1>45.5 && \$1<46.3)}"'
# 4) tomada inteligente falsa (Tasmota e Shelly gen2) em 127.0.0.1
python3 - "$T" <<'PY' &
import http.server, json, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = {"StatusSNS": {"ENERGY": {"Total": 9.9, "Power": 38}}} if "cmnd" in self.path else {"id": 0, "output": True, "apower": 41.5}
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(b).encode())
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", 0), H); open(sys.argv[1] + "/port", "w").write(str(s.server_port)); s.serve_forever()
PY
SRV=$!; sleep 0.5; PORT=$(cat $T/port); mkdir -p $T/.config/adaptive-away
for u in "cm?cmnd=Status%208:38.0" "rpc/Switch.GetStatus?id=0:41.5"; do
  echo "{\"power_meter_url\": \"http://127.0.0.1:$PORT/${u%%:*}\"}" > $T/.config/adaptive-away/config.json
  out=$(AWAY_TUNE=$T/bin/tune AWAY_GPU_GLOB=$T/hw/p1 HOME=$T ./away-ctl power 1)
  ok "tomada ${u%%\?*}: wall medido ${u##*:} W" 'echo "$out" | grep -q "wall=${u##*:}" && echo "$out" | grep -q "^TOMADA (medido"'
done
kill $SRV; out=$(AWAY_TUNE=$T/bin/tune AWAY_GPU_GLOB=$T/hw/p1 HOME=$T ./away-ctl power 1)
ok "tomada fora do ar: avisa e usa a estimativa" 'echo "$out" | grep -q "sem leitura" && echo "$out" | grep -q "wall=45"'
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
