#!/bin/bash
# Teste com monitor fisico + virtual FALSOS (nunca toca no monitor real): entrada, saida por input fisico, queda do daemon.
cd "$(dirname "$0")/.."
cmd() { python3 -c "import socket,sys;s=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);s.sendto(sys.argv[1].encode(),sys.argv[2])" "$1" "$T/rt/away.sock"; }
T=$(mktemp -d); mkdir -p $T/drm $T/bin $T/run $T/rt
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
export PATH=$T/bin:$PATH AWAY_RT=$T/rt AWAY_RUNDIR=$T/run AWAY_DRM=$T/drm AWAY_CFG=$T/cfg.json
en() { echo "fisico=$(cat $T/drm/card1-DP-1/enabled) virtual=$(cat $T/drm/card1-HDMI-A-2/enabled)"; }
orig=$(powerprofilesctl get); touch $T/run/helper; (while sleep 3; do touch $T/run/helper; done) & HB=$!
./away-daemon > $T/d.log 2>&1 & D=$!; sleep 5
echo "1 normal:          $(en)  [fisico=enabled virtual=disabled]"
cmd enter; sleep 5; echo "2 away:            $(en)  [fisico=disabled virtual=enabled]"
kill -9 $D; sleep 1; echo "3 daemon morreu:   $(en)  (estado persistido: $(ls $T/rt | grep -c away.screen))"
./away-daemon >> $T/d.log 2>&1 & D=$!; sleep 5; echo "4 daemon voltou:   $(en)  [fisico=enabled virtual=disabled]"
cmd enter; sleep 5; echo "5 away de novo:    $(en)"
date +%s.%N > $T/run/last-input; sleep 5; echo "6 input fisico:    $(en)  [fisico=enabled virtual=disabled]"
echo '{"profiles":{"idle":{"ppd":"banana","max_perf":9999,"gpu":"xx","cpu_quota":"abc"}},"cooldown":"x","screen_off_method":"?"}' > $T/cfg.json; sleep 6
echo "7 config invalida: daemon vivo=$(kill -0 $D 2>/dev/null && echo sim || echo NAO)  $(grep -c 'ERRO' $T/d.log) erros"
kill $HB $D; sleep 1; echo "--- log"; cut -c1-120 $T/d.log; powerprofilesctl set $orig; rm -rf $T
