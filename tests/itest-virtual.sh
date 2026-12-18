#!/bin/bash
# Daemon REAL (processo) contra monitor fisico + virtual FALSOS: entrada, saida por input fisico, queda do daemon, config invalida.
# Falha (exit 1) se qualquer expectativa nao se cumprir. Nunca toca no monitor real.
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); mkdir -p $T/drm $T/bin $T/run $T/rt; fail=0; PIDS=""
trap 'kill $PIDS 2>/dev/null; rm -rf $T' EXIT
for c in DP-1 HDMI-A-2; do mkdir $T/drm/card1-$c; echo connected > $T/drm/card1-$c/status; echo On > $T/drm/card1-$c/dpms; done
echo enabled > $T/drm/card1-DP-1/enabled; echo disabled > $T/drm/card1-HDMI-A-2/enabled
cat > $T/bin/kscreen-doctor <<EOF
#!/usr/bin/env python3
import sys, json, os
S="$T/ks.json"; D="$T/drm"
st=json.load(open(S)) if os.path.exists(S) else {"outputs":[
 {"name":"DP-1","enabled":True,"currentModeId":"2","pos":{"x":0,"y":0},"size":{"width":1920,"height":1080},"scale":1,"priority":1},
 {"name":"HDMI-A-2","enabled":False,"currentModeId":"1","pos":{"x":0,"y":0},"size":{"width":1920,"height":1080},"scale":1,"priority":2}]}
a=sys.argv[1:]
if a[:1]==["-j"]: print(json.dumps(st)); sys.exit(0)
if a[:1]==["--dpms"]:
    for o in st["outputs"]: open(f"{D}/card1-{o['name']}/dpms","w").write("Off" if a[1]=="off" else "On")
else:
    for x in a:
        p=x.split(".")
        if p[0]=="output" and p[-1] in ("enable","disable"):
            n=".".join(p[1:-1]); en=p[-1]=="enable"
            for o in st["outputs"]:
                if o["name"]==n: o["enabled"]=en
            open(f"{D}/card1-{n}/enabled","w").write("enabled" if en else "disabled")
json.dump(st,open(S,"w"))
EOF
chmod +x $T/bin/kscreen-doctor
printf '{"screen_off_method":"disable-output","wake_grace":1,"cooldown":4}' > $T/cfg.json
# sudo e away-tune FALSOS: o teste nunca toca no sistema real (so registra o que o daemon pediu)
printf '#!/bin/bash\necho "$@" >> %s/tune.log\n' "$T" > $T/bin/away-tune
printf '#!/bin/bash\nwhile [ "${1#-}" != "$1" ]; do [ "$1" = -l ] && exit 0; shift; done; exec "$@"\n' > $T/bin/sudo; chmod +x $T/bin/away-tune $T/bin/sudo
export AWAY_TUNE=$T/bin/away-tune
mkdir -p $T/pn; for f in udp udp6 tcp tcp6; do echo "  sl  local_address" > $T/pn/$f; done; export AWAY_PROCNET=$T/pn   # sem Sunshine/rede reais no teste
export PATH=$T/bin:$PATH AWAY_RT=$T/rt AWAY_RUNDIR=$T/run AWAY_DRM=$T/drm AWAY_CFG=$T/cfg.json
cmd() { python3 -c "import socket,sys;s=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);s.sendto(sys.argv[1].encode(),sys.argv[2])" "$1" "$T/rt/away.sock"; }
phys() { cat $T/drm/card1-DP-1/enabled; }; virt() { cat $T/drm/card1-HDMI-A-2/enabled; }
# espera ate 12 s por uma condicao (sem sleep fixo)
wait_for() { for _ in $(seq 60); do eval "$1" && return 0; sleep 0.2; done; return 1; }
ok() { if wait_for "$2"; then echo "ok     $1"; else echo "FALHOU $1  (fisico=$(phys) virtual=$(virt))"; fail=1; fi; }
touch $T/run/helper; (while sleep 3; do touch $T/run/helper; done) & PIDS="$!"
./away-daemon > $T/d.log 2>&1 & D=$!; PIDS="$PIDS $D"
wait_for '[ -S $T/rt/away.sock ]'
ok "1 normal: fisico aceso, virtual apagado" '[ "$(phys)" = enabled ] && [ "$(virt)" = disabled ]'
cmd enter; ok "2 away: fisico desativado, virtual ativo" '[ "$(phys)" = disabled ] && [ "$(virt)" = enabled ]'
kill -9 $D; sleep 0.5
ok "3 daemon morto: estado da tela persistido" '[ -f $T/rt/away.screen ]'
./away-daemon >> $T/d.log 2>&1 & D=$!; PIDS="$PIDS $D"
ok "4 daemon volta e acende o fisico" '[ "$(phys)" = enabled ] && [ "$(virt)" = disabled ]'
wait_for '[ -S $T/rt/away.sock ]'; cmd enter; ok "5 away de novo" '[ "$(phys)" = disabled ]'
sleep 1.5; date +%s.%N > $T/run/last-input
ok "6 input fisico sai do away" '[ "$(phys)" = enabled ] && [ "$(virt)" = disabled ]'
echo '{"profiles":{"idle":{"ppd":"banana","max_perf":9999,"gpu":"xx","cpu_quota":"abc"}},"cooldown":"x","screen_off_method":"?"}' > $T/cfg.json
ok "7 config invalida: daemon recarrega e segue vivo" 'grep -q "configuracao recarregada" $T/d.log && kill -0 $D'
echo '{{{' > $T/cfg.json
ok "8 JSON quebrado: guardado em .bad, daemon vivo" '[ -f $T/cfg.json.bad ] && kill -0 $D'
cmd enter; ok "9 enter apos config quebrada (padrao = dpms): tela apaga" '[ "$(cat $T/drm/card1-DP-1/dpms)" = Off ]'
kill -TERM $D; ok "10 parar o servico durante o away acende a tela" '[ "$(cat $T/drm/card1-DP-1/dpms)" = On ]'
ok "11 ajustes de root passaram so pelo away-tune falso (apply e rollback pedidos)" 'grep -q "^apply" $T/tune.log && grep -q "^rollback" $T/tune.log'
echo "--- log"; cut -c1-110 $T/d.log | tail -12
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
