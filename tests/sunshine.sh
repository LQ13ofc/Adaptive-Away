#!/bin/bash
# `away sunshine on|off|status` contra um sunshine.conf temporario (varias formas de global_prep_cmd).
cd "$(dirname "$0")/.." || exit 1
D=$(mktemp -d); trap 'rm -rf $D' EXIT; export SUNSHINE_CONF=$D/s.conf; fail=0
ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
printf 'foo = 1\nglobal_prep_cmd = [\n {"do":"x","undo":"y"}\n]\nbar = 2\n' > $SUNSHINE_CONF
ok "status inicial: nao integrado" '[ "$(./away-ctl sunshine status)" = "nao integrado" ]'
./away-ctl sunshine on >/dev/null
ok "on: uma unica linha global_prep_cmd, entradas do usuario preservadas" '[ "$(grep -c "^global_prep_cmd" $SUNSHINE_CONF)" = 1 ] && grep -q "\"do\":\"x\"" $SUNSHINE_CONF && grep -q "bar = 2" $SUNSHINE_CONF'
ok "status: integrado" '[ "$(./away-ctl sunshine status)" = integrado ]'
./away-ctl sunshine on >/dev/null; ok "on duas vezes nao duplica" '[ "$(grep -o away-stream $SUNSHINE_CONF | wc -l)" = 2 ]'
./away-ctl sunshine off >/dev/null; ok "off remove so o nosso" '! grep -q away-stream $SUNSHINE_CONF && grep -q "\"do\":\"x\"" $SUNSHINE_CONF'
ok "backup criado" 'ls $D/s.conf.bak-* >/dev/null 2>&1'
printf 'global_prep_cmd = [oops\n' > $SUNSHINE_CONF; cp $SUNSHINE_CONF $D/bad
./away-ctl sunshine on >/dev/null 2>&1; ok "JSON invalido: recusa e nao altera" '[ $? != 0 ] || cmp -s $SUNSHINE_CONF $D/bad'; cmp -s $SUNSHINE_CONF $D/bad || fail=1
rm -f $SUNSHINE_CONF; ./away-ctl sunshine status >/dev/null 2>&1; ok "sem sunshine.conf: erro amigavel (rc 1)" '[ $? = 1 ]'
./away-ctl sunshine banana >/dev/null 2>&1; ok "subcomando invalido: rc 2" '[ $? = 2 ]'
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
