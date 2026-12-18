#!/bin/bash
# away-tune contra uma arvore /sys falsa, com falhas injetadas. Nao toca no sistema real.
cd "$(dirname "$0")/.."; T=$(mktemp -d); S=$T/sys; P=$T/proc; R=$T/run; mkdir -p $R
export AAT_TEST=1 AAT_SYS=$S AAT_PROC=$P AAT_RUN=$R; fail=0
ok() { if eval "$2"; then echo "ok     $1"; else echo "FALHOU $1"; fail=1; fi; }
mk() { mkdir -p "$(dirname $1)"; printf '%s\n' "$2" > "$1"; }
mk $S/class/scsi_host/host0/link_power_management_policy max_performance; mk $S/class/scsi_host/host1/link_power_management_policy max_performance
for d in a b c; do mkdir -p $S/bus/pci/devices/0000:00:0$d; mk $S/bus/pci/devices/0000:00:0$d/power/control on; done
mkdir -p $T/drv/ahci $T/drv/xhci_hcd; ln -s $T/drv/ahci $S/bus/pci/devices/0000:00:0a/driver; ln -s $T/drv/xhci_hcd $S/bus/pci/devices/0000:00:0b/driver   # c: sem driver
mk $S/devices/system/cpu/intel_pstate/no_turbo 0; mk $S/devices/system/cpu/intel_pstate/max_perf_pct 100
mk $P/kernel/nmi_watchdog 1; mk $P/vm/dirty_writeback_centisecs 500
g() { cat "$1"; }
./away-tune apply >/dev/null
ok "apply: SATA, PCI (ahci), nmi, dirty"  '[ "$(g $S/class/scsi_host/host0/link_power_management_policy)" = med_power_with_dipm ] && [ "$(g $S/bus/pci/devices/0000:00:0a/power/control)" = auto ] && [ "$(g $P/kernel/nmi_watchdog)" = 0 ] && [ "$(g $P/vm/dirty_writeback_centisecs)" = 1500 ]'
ok "apply: xhci_hcd e sem driver intocados" '[ "$(g $S/bus/pci/devices/0000:00:0b/power/control)" = on ] && [ "$(g $S/bus/pci/devices/0000:00:0c/power/control)" = on ]'
n=$(wc -l < $R/adaptive-away.state); ./away-tune apply >/dev/null; ok "apply idempotente" '[ "$(wc -l < $R/adaptive-away.state)" = "$n" ]'
./away-tune set-turbo 0 >/dev/null; ./away-tune set-maxperf 50 >/dev/null
ok "turbo off e maxperf 50" '[ "$(g $S/devices/system/cpu/intel_pstate/no_turbo)" = 1 ] && [ "$(g $S/devices/system/cpu/intel_pstate/max_perf_pct)" = 50 ]'
for bad in "set-turbo 2" "set-turbo" "set-maxperf 10" "set-maxperf 101" "set-maxperf abc" "set-maxperf 50;x" "banana"; do ./away-tune $bad >/dev/null 2>&1; ok "rejeita: $bad" '[ $? = 1 ]'; done
# falha injetada: arquivo vira somente-leitura antes do rollback
chmod 444 $S/class/scsi_host/host1/link_power_management_policy
./away-tune rollback >/dev/null 2>&1; rc=$?
ok "rollback parcial devolve erro e guarda estado" '[ $rc = 1 ] && [ -f $R/adaptive-away.state ]'
ok "rollback parcial restaurou o restante" '[ "$(g $S/class/scsi_host/host0/link_power_management_policy)" = max_performance ] && [ "$(g $P/kernel/nmi_watchdog)" = 1 ] && [ "$(g $S/devices/system/cpu/intel_pstate/no_turbo)" = 0 ]'
chmod 644 $S/class/scsi_host/host1/link_power_management_policy; ./away-tune rollback >/dev/null 2>&1
ok "segundo rollback conclui" '[ $? = 0 ] && [ ! -f $R/adaptive-away.state ] && [ "$(g $S/class/scsi_host/host1/link_power_management_policy)" = max_performance ]'
# apply com arquivo ilegivel/ausente nao quebra
rm -rf $S/class/scsi_host/host0; ./away-tune apply >/dev/null 2>&1; ok "apply com host SATA sumido" '[ $? = 0 ]'; ./away-tune rollback >/dev/null 2>&1
# fallback de boost (sem intel_pstate)
rm -rf $S/devices/system/cpu/intel_pstate; mk $S/devices/system/cpu/cpufreq/boost 1; ./away-tune set-turbo 0 >/dev/null
ok "boost generico desligado" '[ "$(g $S/devices/system/cpu/cpufreq/boost)" = 0 ]'; ./away-tune rollback >/dev/null 2>&1
ok "boost restaurado" '[ "$(g $S/devices/system/cpu/cpufreq/boost)" = 1 ]'
./away-tune set-maxperf 50 >/dev/null 2>&1; ok "sem intel_pstate: maxperf ignorado sem erro" '[ $? = 0 ]'
rm -rf $T; [ $fail = 0 ] && echo "TUDO OK" || { echo "HA FALHAS"; exit 1; }
