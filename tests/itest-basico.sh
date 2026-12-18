#!/bin/bash
cd ~/adaptive-away
cmd() { python3 -c "import socket,sys;s=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);s.sendto(sys.argv[1].encode(),sys.argv[2])" "$1" "$T/rt/away.sock"; }
T=$(mktemp -d); mkdir -p $T/drm/card1-DP-1 $T/bin $T/run $T/rt
echo connected > $T/drm/card1-DP-1/status; echo On > $T/drm/card1-DP-1/dpms; echo enabled > $T/drm/card1-DP-1/enabled
cat > $T/bin/kscreen-doctor <<EOF
#!/bin/bash
[ "\$1" = "--dpms" ] && { if [ "\$2" = off ]; then echo Off > $T/drm/card1-DP-1/dpms; else echo On > $T/drm/card1-DP-1/dpms; fi; }
EOF
chmod +x $T/bin/kscreen-doctor
printf '{"thresholds":{"game_gpu":0.3},"wake_grace":1,"cooldown":4}' > $T/cfg.json
export PATH=$T/bin:$PATH AWAY_RT=$T/rt AWAY_RUNDIR=$T/run AWAY_DRM=$T/drm AWAY_CFG=$T/cfg.json
orig=$(powerprofilesctl get); powerprofilesctl set performance
./away-daemon > $T/d.log 2>&1 & D=$!; sleep 5
st() { python3 -c "import json;d=json.load(open('$T/rt/away.status'));print(d['mode'],d['profile'],d['entered_by'])"; }
echo "1 normal: $(st) ppd=$(powerprofilesctl get)"
cmd enter; sleep 6; echo "2 away: $(st) dpms=$(cat $T/drm/card1-DP-1/dpms) ppd=$(powerprofilesctl get) [away power-saver, dpms Off]"
echo On > $T/drm/card1-DP-1/dpms; sleep 5; echo "3 sem helper, KDE acende: $(st) [normal]"
(while sleep 3; do touch $T/run/helper; done) & HB=$!; touch $T/run/helper; cmd enter; sleep 6; echo On > $T/drm/card1-DP-1/dpms; sleep 9; echo "4 helper + input virtual acende tela: $(st) dpms=$(cat $T/drm/card1-DP-1/dpms) [away, Off de novo]"
date +%s.%N > $T/run/last-input; sleep 5; echo "5 input fisico: $(st) ppd=$(powerprofilesctl get) [normal performance]"
cmd enter; sleep 5; systemd-run --user --scope --unit=app-away-jogo.scope -q glxgears >/dev/null 2>&1 & sleep 9; echo "6 jogo: $(st) quota=$(systemctl --user show app-away-jogo.scope -p CPUQuotaPerSecUSec --value) [game 1s]"
cmd emergency; sleep 5; echo "7 emergencia: $(st) quota=$(systemctl --user show app-away-jogo.scope -p CPUQuotaPerSecUSec --value) [normal infinity]"
echo "--- 8 entrada externa (tela apagada por fora) + sair por monitor aceso"; kill $HB; rm -f $T/run/helper
echo Off > $T/drm/card1-DP-1/dpms; sleep 28; echo "externa: $(st)"; echo On > $T/drm/card1-DP-1/dpms; sleep 5; echo "acendeu: $(st)"
kill $D; pkill glxgears; sleep 1; cat $T/d.log | cut -c1-140; powerprofilesctl set $orig; rm -rf $T
