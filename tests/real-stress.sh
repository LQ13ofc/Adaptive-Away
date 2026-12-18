#!/bin/bash
# TESTE NO SISTEMA REAL (manual, nao roda no CI): estressa o daemon instalado. Pisca o monitor por ~2 min; NAO toque no PC durante o teste.
# Requer: ./install-user.sh e away-root install. Ao final tudo volta ao estado inicial.
fail=0; ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
snap() { echo "$(cat /sys/class/drm/card1-DP-1/dpms)/$(cat /sys/class/drm/card1-DP-1/enabled) ppd=$(powerprofilesctl get) gpu=$(cat /sys/class/drm/card1/device/power_dpm_force_performance_level) nt=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo) mp=$(cat /sys/devices/system/cpu/intel_pstate/max_perf_pct) sata=$(cat /sys/class/scsi_host/host*/link_power_management_policy | sort -u | tr '\n' ',') wb=$(cat /proc/sys/vm/dirty_writeback_centisecs)"; }
mode() { away status | head -1; }
wait_mode() { for _ in $(seq 60); do mode | grep -q "$1" && return 0; sleep 0.25; done; return 1; }
away leave >/dev/null; sleep 1.5; BASE=$(snap); echo "base: $BASE"
ok "daemon ativo" 'systemctl --user is-active --quiet away-daemon'
# a) ciclos rapidos
bad=0; for i in $(seq 10); do away enter >/dev/null; wait_mode away || bad=1; sleep 2.5; away leave >/dev/null; wait_mode normal || bad=1; sleep 1.2; [ "$(snap)" = "$BASE" ] || { bad=1; echo "   ciclo $i: $(snap)"; }; done
ok "10 ciclos enter/leave voltam sempre ao estado base" '[ $bad = 0 ]'
# b) comandos fora de ordem
away leave >/dev/null; away emergency >/dev/null; sleep 1; ok "leave/emergency em modo normal nao quebram" '[ "$(snap)" = "$BASE" ] && wait_mode normal'
away enter >/dev/null; away enter >/dev/null; wait_mode away; sleep 2; away leave >/dev/null; wait_mode normal; sleep 1.5; ok "enter duplo + leave = base" '[ "$(snap)" = "$BASE" ]'
# c) corrida: enter e leave colados
for i in 1 2 3; do away enter >/dev/null; away leave >/dev/null; sleep 1.5; done; wait_mode normal; sleep 2; ok "enter+leave colados (x3) terminam em base" '[ "$(snap)" = "$BASE" ]'
# d) jogo (GPU real) durante o Away
vblank_mode=0 systemd-run --user --scope --quiet --unit=app-away-teste.scope glxgears >/dev/null 2>&1 &
GP=$!; sleep 2; away enter >/dev/null; got=""
for _ in $(seq 40); do sleep 0.5; away status | grep -q "perfil game\|jogo limitado: \['app-away-teste" && { got=1; break; }; done
echo "   $(away status | sed -n '1p;4p' | tr '\n' ' ')"
ok "glxgears em Away detectado como jogo e limitado" '[ -n "$got" ]'
q=$(systemctl --user show app-away-teste.scope -p CPUQuotaPerSecUSec --value 2>/dev/null); ok "CPUQuota aplicada na unidade ($q)" '[ -n "$q" ] && [ "$q" != infinity ]'
CGP=/sys/fs/cgroup$(systemctl --user show app-away-teste.scope -p ControlGroup --value)
ok "limitador ativo (jogo em ciclo de congelamento)" 'grep -q "^frozen [01]" $CGP/cgroup.events && away status --json 2>/dev/null; [ "$(python3 -c "import json,os;print(json.load(open(os.environ[\"XDG_RUNTIME_DIR\"]+\"/away.status\")).get(\"frozen\",0))")" -ge 1 ]'
# kill -9 com o jogo possivelmente congelado: apos o restart nada pode ficar congelado
systemctl --user kill -s KILL away-daemon; sleep 5; ok "kill -9 com jogo em Away: nada fica congelado" '[ "$(cat $CGP/cgroup.freeze)" = 0 ] && grep -q "^frozen 0" $CGP/cgroup.events'
away enter >/dev/null; sleep 3
pkill -x glxgears; sleep 1; wait $GP 2>/dev/null; away leave >/dev/null; wait_mode normal; sleep 1.5; ok "apos jogo+leave: estado base" '[ "$(snap)" = "$BASE" ]'
# e) daemon morto com kill -9 em Away: o systemd reinicia e o daemon restaura
away enter >/dev/null; wait_mode away; sleep 1; systemctl --user kill -s KILL away-daemon; sleep 6
ok "kill -9 em Away: daemon volta e restaura tudo" 'systemctl --user is-active --quiet away-daemon && [ "$(snap)" = "$BASE" ] && wait_mode normal'
# f) custo do daemon
P=$(systemctl --user show away-daemon -p MainPID --value); a=$(awk '{print $14+$15}' /proc/$P/stat); w0=$(awk '/^voluntary/{print $2}' /proc/$P/status); sleep 30
tk=$(( $(awk '{print $14+$15}' /proc/$P/stat) - a )); wk=$(( ($(awk '/^voluntary/{print $2}' /proc/$P/status) - w0) )); rss=$(awk '/VmRSS/{print $2}' /proc/$P/status)
echo "   daemon (normal, 30 s): $tk ticks de CPU, $wk acordadas, RSS ${rss} kB"
ok "daemon leve (RSS < 40 MB, < 1 s de CPU em 30 s)" '[ $rss -lt 40000 ] && [ $tk -lt 100 ]'
ok "nenhuma unidade presa com limite" '[ "$(away status | grep -c "jogo limitado: -")" = 1 ]'
away leave >/dev/null; [ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
