#!/bin/bash
# away-root / away-boot em modo simulado (AAROOT=dir): nada fora do diretorio temporario e tocado, nenhum root necessario.
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); trap 'rm -rf $T' EXIT; export AAROOT=$T AAUSER=tester; fail=0
ok() { if eval "$2" >/dev/null 2>&1; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
mkdir -p $T/etc/default; printf '# limine\nKERNEL_CMDLINE[default]="quiet splash"\nOTHER=1\n' > $T/etc/default/limine; cp $T/etc/default/limine $T/orig
R=./away-root
$R install >/dev/null 2>&1; ok "install cria libs, units e sudoers" '[ -x $T/usr/local/lib/adaptive-away/away-tune ] && [ -f $T/etc/systemd/system/adaptive-away-input.service ] && [ -f $T/etc/sudoers.d/adaptive-away ]'
ok "sudoers sem curinga e com maxperf enumerado" '! grep -q "\*" $T/etc/sudoers.d/adaptive-away && grep -q "set-maxperf 50" $T/etc/sudoers.d/adaptive-away && grep -q "set-turbo 1" $T/etc/sudoers.d/adaptive-away'
ok "unit do input endurecida" 'grep -q "Restart=always" $T/etc/systemd/system/adaptive-away-input.service && grep -q NoNewPrivileges $T/etc/systemd/system/adaptive-away-input.service'
AAUSER='bad user' $R install >/dev/null 2>&1; ok "usuario invalido recusado" '[ $? != 0 ] || ! AAUSER="a b" $R install'
$R stage-suspend away >/dev/null; ./away-boot; ok "suspend away: drop-in criado" '[ -f $T/etc/systemd/system/systemd-suspend.service.d/10-adaptive-away.conf ] && grep -q away-suspend $T/etc/systemd/system/systemd-suspend.service.d/10-adaptive-away.conf'
$R stage-suspend original >/dev/null; ./away-boot; ok "suspend original: drop-in removido" '[ ! -f $T/etc/systemd/system/systemd-suspend.service.d/10-adaptive-away.conf ]'
$R stage-suspend banana >/dev/null 2>&1; ok "stage-suspend invalido recusado" '[ $? != 0 ] || ! $R stage-suspend banana'
# stage-virtual off (so desfaz a 1.0.0): tira o bloco; on e recusado; sem bloco nao mexe
echo "virtual=on" >> $T/etc/adaptive-away/desired; $R install >/dev/null 2>&1
ok "install apaga a chave virtual= da 1.0.0" '! grep -q "^virtual=" $T/etc/adaptive-away/desired'
{ cat $T/orig; printf '# >>> adaptive-away (monitor virtual) >>>\nKERNEL_CMDLINE[default]+=" video=X:1x1e"\n# <<< adaptive-away <<<\n'; } > $T/etc/default/limine
$R stage-virtual on >/dev/null 2>&1; ok "stage-virtual on recusado" '[ $? != 0 ] || ! $R stage-virtual on'
$R stage-virtual off >/dev/null 2>&1; ok "stage-virtual off: Limine volta ao original" 'cmp -s $T/etc/default/limine $T/orig'
$R stage-virtual off >/dev/null 2>&1; ok "stage-virtual off sem bloco: nada muda" 'cmp -s $T/etc/default/limine $T/orig'
# sobra do monitor virtual da 1.0.0 no Limine: marcador final ausente => uninstall nao apaga ate o fim do arquivo
printf '# limine\n# >>> adaptive-away (monitor virtual) >>>\nKERNEL_CMDLINE[default]+=" video=X:1x1e"\nIMPORTANTE=1\n' > $T/etc/default/limine
$R uninstall >/dev/null 2>&1; ok "uninstall aborta sem remover nada se o Limine nao puder ser limpo" '[ -d $T/usr/local/lib/adaptive-away ] && [ -f $T/etc/sudoers.d/adaptive-away ]'
{ cat $T/orig; printf '# >>> adaptive-away (monitor virtual) >>>\nKERNEL_CMDLINE[default]+=" video=X:1x1e"\n# <<< adaptive-away <<<\n'; } > $T/etc/default/limine
$R uninstall >/dev/null 2>&1; ok "uninstall remove tudo e limpa a sobra do Limine" '[ ! -d $T/usr/local/lib/adaptive-away ] && [ ! -f $T/etc/sudoers.d/adaptive-away ] && cmp -s $T/etc/default/limine $T/orig'
[ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
