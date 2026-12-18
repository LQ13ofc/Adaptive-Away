#!/bin/bash
# away-stream stop: so apaga a tela se ninguem sentou no PC durante o stream. kscreen-doctor falso.
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); trap 'rm -rf $T' EXIT; mkdir $T/run $T/rt $T/drm; fail=0
printf '#!/bin/bash\necho "$@" >> %s/ks.log\n' "$T" > $T/ks; chmod +x $T/ks
run() { rm -f $T/ks.log; AWAY_RT=$T/rt AWAY_RUNDIR=$T/run DRM_DIR=$T/drm KSCREEN=$T/ks STOP_GRACE=1 ./away-stream stop; sleep 2.5; cat $T/ks.log 2>/dev/null; }
ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
flag() { echo "$1" > $T/rt/away.stream; touch -d "-100 sec" $T/rt/away.stream; }
flag woke; echo "$(( $(date +%s) - 500 )).0" > $T/run/last-input; ok "sem input fisico durante o stream: apaga a tela" '[ "$(run)" = "--dpms off" ]'
flag woke; echo "$(( $(date +%s) - 10 )).0" > $T/run/last-input; ok "com input fisico durante o stream: tela fica acesa" '[ -z "$(run)" ]'
flag woke; rm -f $T/run/last-input; ok "sem helper: apaga (comportamento antigo)" '[ "$(run)" = "--dpms off" ]'
flag virtual; ok "stream em monitor virtual: nunca mexe na tela" '[ -z "$(run)" ]'
flag plain; ok "tela ja estava acesa antes do stream: nao apaga" '[ -z "$(run)" ]'
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
