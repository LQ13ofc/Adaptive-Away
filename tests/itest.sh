#!/bin/bash
# Daemon REAL (processo) contra monitor FALSO (sysfs + kscreen-doctor): entrada, saida por input fisico, queda do daemon, config invalida.
# Falha (exit 1) se qualquer expectativa nao se cumprir. Nunca toca no monitor real.
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); mkdir -p $T/drm/card1-DP-1 $T/bin $T/run $T/rt; fail=0; PIDS=""
trap 'kill $PIDS 2>/dev/null; rm -rf $T' EXIT
echo connected > $T/drm/card1-DP-1/status; echo On > $T/drm/card1-DP-1/dpms; echo enabled > $T/drm/card1-DP-1/enabled
printf '#!/bin/bash\n[ "$1" = --dpms ] && { [ "$2" = off ] && echo Off > %s/drm/card1-DP-1/dpms || echo On > %s/drm/card1-DP-1/dpms; }\nexit 0\n' "$T" "$T" > $T/bin/kscreen-doctor
printf '{"wake_grace":1,"cooldown":4}' > $T/cfg.json
# sudo e away-tune FALSOS: o teste nunca toca no sistema real (so registra o que o daemon pediu)
printf '#!/bin/bash\necho "$@" >> %s/tune.log\n' "$T" > $T/bin/away-tune
printf '#!/bin/bash\nwhile [ "${1#-}" != "$1" ]; do [ "$1" = -l ] && exit 0; shift; done; exec "$@"\n' > $T/bin/sudo; chmod +x $T/bin/*
export AWAY_TUNE=$T/bin/away-tune
mkdir -p $T/pn; for f in udp udp6 tcp tcp6; do echo "  sl  local_address" > $T/pn/$f; done; export AWAY_PROCNET=$T/pn   # sem Sunshine/rede reais no teste
export PATH=$T/bin:$PATH AWAY_RT=$T/rt AWAY_RUNDIR=$T/run AWAY_DRM=$T/drm AWAY_CFG=$T/cfg.json
cmd() { python3 -c "import socket,sys;s=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);s.sendto(sys.argv[1].encode(),sys.argv[2])" "$1" "$T/rt/away.sock"; }
dpms() { cat $T/drm/card1-DP-1/dpms; }
# espera ate 12 s por uma condicao (sem sleep fixo)
wait_for() { for _ in $(seq 60); do eval "$1" && return 0; sleep 0.2; done; return 1; }
ok() { if wait_for "$2"; then echo "ok     $1"; else echo "FALHOU $1  (dpms=$(dpms))"; fail=1; fi; }
touch $T/run/helper; (while sleep 3; do touch $T/run/helper; done) & PIDS="$!"
./away-daemon > $T/d.log 2>&1 & D=$!; PIDS="$PIDS $D"
wait_for '[ -S $T/rt/away.sock ]'
ok "1 normal: monitor aceso" '[ "$(dpms)" = On ]'
cmd enter; ok "2 away: monitor apagado" '[ "$(dpms)" = Off ]'
kill -9 $D; sleep 0.5
ok "3 daemon morto: marca de Away fica (para recuperar)" '[ -f $T/rt/away.orig ]'
./away-daemon >> $T/d.log 2>&1 & D=$!; PIDS="$PIDS $D"
ok "4 daemon volta, recupera e acende o monitor" '[ "$(dpms)" = On ] && [ ! -f $T/rt/away.orig ]'
wait_for '[ -S $T/rt/away.sock ]'; cmd enter; ok "5 away de novo" '[ "$(dpms)" = Off ]'
sleep 1.5; date +%s.%N > $T/run/last-input
ok "6 input fisico sai do away" '[ "$(dpms)" = On ]'
echo '{"profiles":{"idle":{"ppd":"banana","max_perf":9999,"gpu":"xx","cpu_quota":"abc"}},"cooldown":"x"}' > $T/cfg.json
ok "7 config invalida: daemon recarrega e segue vivo" 'grep -q "configuracao recarregada" $T/d.log && kill -0 $D'
echo '{{{' > $T/cfg.json
ok "8 JSON quebrado: guardado em .bad, daemon vivo" '[ -f $T/cfg.json.bad ] && kill -0 $D'
cmd enter; ok "9 enter apos config quebrada: tela apaga" '[ "$(dpms)" = Off ]'
kill -TERM $D; ok "10 parar o servico durante o away acende a tela" '[ "$(dpms)" = On ]'
ok "11 ajustes de root passaram so pelo away-tune falso (apply e rollback pedidos)" 'grep -q "^apply" $T/tune.log && grep -q "^rollback" $T/tune.log'
echo "--- log"; cut -c1-110 $T/d.log | tail -8
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
