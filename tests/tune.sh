#!/bin/bash
# away-tune contra uma arvore /sys falsa, com falhas injetadas. Nao toca no sistema real.
cd "$(dirname "$0")/.."; T=$(mktemp -d); S=$T/sys; P=$T/proc; R=$T/run; mkdir -p $R
F=$T/pfs; export AAT_TEST=1 AAT_SYS=$S AAT_PROC=$P AAT_RUN=$R AAT_PFS=$F; fail=0
ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
mk() { mkdir -p "$(dirname $1)"; printf '%s\n' "$2" > "$1"; }
mk $S/class/scsi_host/host0/link_power_management_policy max_performance; mk $S/class/scsi_host/host1/link_power_management_policy max_performance
for d in a b c; do mkdir -p $S/bus/pci/devices/0000:00:0$d; mk $S/bus/pci/devices/0000:00:0$d/power/control on; done
mkdir -p $T/drv/ahci $T/drv/xhci_hcd; ln -s $T/drv/ahci $S/bus/pci/devices/0000:00:0a/driver; ln -s $T/drv/xhci_hcd $S/bus/pci/devices/0000:00:0b/driver   # c: sem driver
mk $S/devices/system/cpu/intel_pstate/no_turbo 0; mk $S/devices/system/cpu/intel_pstate/max_perf_pct 100
mk $P/kernel/nmi_watchdog 1; mk $P/vm/dirty_writeback_centisecs 500; mk $P/vm/dirty_expire_centisecs 3000; mk $P/vm/stat_interval 1
# classe PCI: 'd' e uma placa de rede com driver autosuspendavel: nunca pode entrar em runtime PM
mkdir -p $S/bus/pci/devices/0000:00:0d $T/drv/r8169; mk $S/bus/pci/devices/0000:00:0d/power/control on; ln -s $T/drv/r8169 $S/bus/pci/devices/0000:00:0d/driver
mk $S/bus/pci/devices/0000:00:0d/class 0x020000; mk $S/bus/pci/devices/0000:00:0a/class 0x010601
# duas placas AMD (APU + dGPU) com niveis diferentes
for c in card0:auto card1:high; do n=${c%%:*}; mk $S/class/drm/$n/device/vendor 0x1002; mk $S/class/drm/$n/device/power_dpm_force_performance_level ${c##*:}; done
mk $S/class/powercap/intel-rapl:0/name package-0; mk $S/class/powercap/intel-rapl:0/energy_uj 1000000; mk $S/class/powercap/intel-rapl:0/max_energy_range_uj 262143328850
mk $S/class/powercap/intel-rapl:0:1/name dram; mk $S/class/powercap/intel-rapl:0:1/energy_uj 500; mk $S/class/powercap/intel-rapl:0:1/max_energy_range_uj 65532610987
g() { cat "$1"; }
ok "power: lista os dominios RAPL (somente leitura)" '[ "$(./away-tune power | wc -l)" = 2 ] && ./away-tune power | grep -q "^package-0 1000000 " && ./away-tune power | grep -q "^dram 500 "'
./away-tune apply >/dev/null
ok "apply: SATA, PCI (ahci), nmi, dirty"  '[ "$(g $S/class/scsi_host/host0/link_power_management_policy)" = med_power_with_dipm ] && [ "$(g $S/bus/pci/devices/0000:00:0a/power/control)" = auto ] && [ "$(g $P/vm/dirty_writeback_centisecs)" = 1500 ] && [ "$(g $P/vm/dirty_expire_centisecs)" = 6000 ] && [ "$(g $P/vm/stat_interval)" = 10 ]'
ok "apply: xhci_hcd e sem driver intocados" '[ "$(g $S/bus/pci/devices/0000:00:0b/power/control)" = on ] && [ "$(g $S/bus/pci/devices/0000:00:0c/power/control)" = on ]'
n=$(wc -l < $R/adaptive-away.state); ./away-tune apply >/dev/null; ok "apply idempotente" '[ "$(wc -l < $R/adaptive-away.state)" = "$n" ]'
ok "placa de rede (classe 0x02) intocada" '[ "$(g $S/bus/pci/devices/0000:00:0d/power/control)" = on ]'
./away-tune gpu-low >/dev/null
ok "gpu-low nas duas placas" '[ "$(g $S/class/drm/card0/device/power_dpm_force_performance_level)" = low ] && [ "$(g $S/class/drm/card1/device/power_dpm_force_performance_level)" = low ]'
chmod 444 $S/class/drm/card1/device/power_dpm_force_performance_level; ./away-tune gpu-auto >/dev/null 2>&1; rc=$?
ok "gpu-auto parcial: erro, card0 restaurada, estado do card1 mantido" '[ $rc = 1 ] && [ "$(g $S/class/drm/card0/device/power_dpm_force_performance_level)" = auto ] && [ -f $R/adaptive-away.gpu.card1 ] && [ ! -f $R/adaptive-away.gpu.card0 ]'
chmod 644 $S/class/drm/card1/device/power_dpm_force_performance_level; ./away-tune gpu-auto >/dev/null 2>&1
ok "gpu-auto de novo restaura cada placa ao proprio valor" '[ "$(g $S/class/drm/card1/device/power_dpm_force_performance_level)" = high ] && [ "$(g $S/class/drm/card0/device/power_dpm_force_performance_level)" = auto ]'
./away-tune set-turbo 0 >/dev/null; ./away-tune set-maxperf 50 >/dev/null
ok "turbo off e maxperf 50" '[ "$(g $S/devices/system/cpu/intel_pstate/no_turbo)" = 1 ] && [ "$(g $S/devices/system/cpu/intel_pstate/max_perf_pct)" = 50 ]'
for bad in "set-turbo 2" "set-turbo" "set-maxperf 10" "set-maxperf 101" "set-maxperf abc" "set-maxperf 50;x" "banana"; do ./away-tune $bad >/dev/null 2>&1; ok "rejeita: $bad" '[ $? = 1 ]'; done
# falha injetada: arquivo vira somente-leitura antes do rollback
chmod 444 $S/class/scsi_host/host1/link_power_management_policy
./away-tune rollback >/dev/null 2>&1; rc=$?
ok "rollback parcial devolve erro e guarda estado" '[ $rc = 1 ] && [ -f $R/adaptive-away.state ]'
ok "rollback parcial restaurou o restante" '[ "$(g $S/class/scsi_host/host0/link_power_management_policy)" = max_performance ] && [ "$(g $S/devices/system/cpu/intel_pstate/no_turbo)" = 0 ]'
chmod 644 $S/class/scsi_host/host1/link_power_management_policy; ./away-tune rollback >/dev/null 2>&1
ok "segundo rollback conclui" '[ $? = 0 ] && [ ! -f $R/adaptive-away.state ] && [ "$(g $S/class/scsi_host/host1/link_power_management_policy)" = max_performance ]'
# apply com arquivo ilegivel/ausente nao quebra
rm -rf $S/class/scsi_host/host0; ./away-tune apply >/dev/null 2>&1; ok "apply com host SATA sumido" '[ $? = 0 ]'; ./away-tune rollback >/dev/null 2>&1
# fallback de boost (sem intel_pstate)
rm -rf $S/devices/system/cpu/intel_pstate; mk $S/devices/system/cpu/cpufreq/boost 1; ./away-tune set-turbo 0 >/dev/null
ok "boost generico desligado" '[ "$(g $S/devices/system/cpu/cpufreq/boost)" = 0 ]'; ./away-tune rollback >/dev/null 2>&1
ok "boost restaurado" '[ "$(g $S/devices/system/cpu/cpufreq/boost)" = 1 ]'
./away-tune set-maxperf 50 >/dev/null 2>&1; ok "sem intel_pstate: maxperf ignorado sem erro" '[ $? = 0 ]'
mk $S/block/sda/device/power/control on; mk $S/bus/pci/devices/0000:00:17.0/ata1/power/control on; ./away-tune apply >/dev/null
ok "apply: runtime PM do SSD e da porta SATA" '[ "$(g $S/block/sda/device/power/control)" = auto ] && [ "$(g $S/bus/pci/devices/0000:00:17.0/ata1/power/control)" = auto ]'
./away-tune rollback >/dev/null 2>&1; ok "rollback: SSD e porta SATA voltam a on" '[ "$(g $S/block/sda/device/power/control)" = on ] && [ "$(g $S/bus/pci/devices/0000:00:17.0/ata1/power/control)" = on ]'
# agrupamento de timers: threads de processo de usuario ganham 50 ms; rollback devolve; PID reusado nao e tocado
for x in 100 101 102; do mk $F/$x/stat "$x (a b) S 1 1 1 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 5$x 0"; mk $F/$x/timerslack_ns 50000; done
mkdir -p $F/100/task/100 $F/100/task/101 $F/102/task/102; mk $F/102/timerslack_ns 7
./away-tune slack >/dev/null
ok "slack: threads (inclusive nao-lider) com 50 ms" '[ "$(g $F/100/timerslack_ns)" = 50000000 ] && [ "$(g $F/101/timerslack_ns)" = 50000000 ] && [ "$(g $F/102/timerslack_ns)" = 50000000 ]'
mkdir -p $F/100/task/103; mk $F/103/stat "103 (x) S 1 1 1 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 9 0"; mk $F/103/timerslack_ns 50000; ./away-tune slack >/dev/null
ok "slack de novo pega thread nova sem duplicar estado" '[ "$(g $F/103/timerslack_ns)" = 50000000 ] && [ "$(wc -l < $R/adaptive-away.slack)" = 4 ]'
mkdir -p $F/100/task/104; mk $F/104/stat "104 (filho) S 1 1 1 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 77 0"; mk $F/104/timerslack_ns 50000000   # nasceu no Away: herdou a folga
mk $F/101/stat "101 (reusado) S 1 1 1 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 999 0"; mk $F/101/timerslack_ns 123; rm -rf $F/103
./away-tune rollback >/dev/null 2>&1
ok "rollback devolve o slack original (102 tinha 7), ignora thread que sumiu e PID reusado; thread nascida no Away volta ao padrao" '[ "$(g $F/100/timerslack_ns)" = 50000 ] && [ "$(g $F/102/timerslack_ns)" = 7 ] && [ "$(g $F/101/timerslack_ns)" = 123 ] && [ ! -f $R/adaptive-away.slack ] && [ "$(g $F/104/timerslack_ns)" = 50000 ]'
# audio entra em economia no apply e volta no rollback
mk $S/module/snd_hda_intel/parameters/power_save 0; ./away-tune apply >/dev/null
ok "apply: audio power_save=1" '[ "$(g $S/module/snd_hda_intel/parameters/power_save)" = 1 ]'; ./away-tune rollback >/dev/null 2>&1
ok "rollback: audio power_save=0" '[ "$(g $S/module/snd_hda_intel/parameters/power_save)" = 0 ]'
rm -rf $T; [ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
