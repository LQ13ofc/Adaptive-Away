#!/bin/bash
# Parte de usuario (sem root): servico systemd --user e comando `away`. Reversivel: ./install-user.sh remove
set -e
D=$(cd "$(dirname "$0")" && pwd); U=$HOME/.config/systemd/user; B=$HOME/.local/bin; A=$HOME/.local/share/applications/away-suspender.desktop
sd() { [ -n "$AA_NO_SYSTEMD" ] || systemctl --user "$@"; }
case "${1:-install}" in
install)
  mkdir -p "$U" "$B" "$(dirname "$A")"
  printf '[Desktop Entry]\nType=Application\nName=Suspender (Away)\nGenericName=Suspender\nComment=Entra no modo Away: tela apagada, PC e rede continuam funcionando\nKeywords=suspender;suspend;sleep;dormir;away;\nIcon=system-suspend\nExec=%s enter\nTerminal=false\nCategories=System;\n' "$B/away" > "$A"
  sed "s|%h/adaptive-away|$D|" "$D/away-daemon.service" > "$U/away-daemon.service"
  ln -sf "$D/away-ctl" "$B/away"
  sd daemon-reload; sd enable --now away-daemon
  echo "instalado. Teste: away status   (se 'away' nao for achado, ponha $B no PATH)";;
remove)
  sd disable --now away-daemon 2>/dev/null || true
  rm -f "$U/away-daemon.service" "$B/away" "$A"; sd daemon-reload
  echo "removido";;
*) echo "uso: $0 [install|remove]"; exit 1;;
esac
