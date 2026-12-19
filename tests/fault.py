#!/usr/bin/env python3
"""Injecao de falhas: dirige Daemon.tick() com comandos externos falsos. Nada toca no sistema real."""
import importlib.machinery, importlib.util, json, os, sys, tempfile, time, subprocess
T = tempfile.mkdtemp(); os.makedirs(f"{T}/rt"); os.makedirs(f"{T}/run"); os.makedirs(f"{T}/drm")
for c in ("DP-1", "HDMI-A-2"):
    os.makedirs(f"{T}/drm/card1-{c}"); open(f"{T}/drm/card1-{c}/status", "w").write("connected")
    open(f"{T}/drm/card1-{c}/dpms", "w").write("On"); open(f"{T}/drm/card1-{c}/enabled", "w").write("enabled" if c == "DP-1" else "disabled")
os.environ.update(AWAY_RT=f"{T}/rt", AWAY_RUNDIR=f"{T}/run", AWAY_DRM=f"{T}/drm", AWAY_CFG=f"{T}/cfg.json")
json.dump({"screen_off_method": "disable-output", "wake_grace": 1, "cooldown": 1}, open(f"{T}/cfg.json", "w"))
here = os.path.dirname(os.path.dirname(os.path.realpath(__file__))); sys.path.insert(0, here)
ld = importlib.machinery.SourceFileLoader("awaydaemon", f"{here}/away-daemon"); spec = importlib.util.spec_from_loader("awaydaemon", ld)
M = importlib.util.module_from_spec(spec); ld.exec_module(M)
M.log = lambda m: LOG.append(m)
PN = f"{T}/procnet"; os.makedirs(PN, exist_ok=True); M.PROCNET = PN; M.SUNLOG = f"{T}/sunshine.log"; open(M.SUNLOG, "w").write("")      # hermetico: nunca le o /proc/net real (Sunshine de verdade)
H = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
for _f in ("udp", "udp6", "tcp", "tcp6"): open(f"{PN}/{_f}", "w").write("  sl  local_address\n")
LOG = []
fails = []
def check(name, cond, extra=""):
    print(("ok    " if cond else "FALHOU"), name, extra); 
    if not cond: fails.append(name)

STATE = {"fail_enable": False, "fail_all": False, "ppd": "performance", "ppd_broken": False}
KS = {"outs": [{"name": "DP-1", "enabled": True, "currentModeId": "2", "pos": {"x": 0, "y": 0}, "size": {"width": 1920, "height": 1080}, "scale": 1, "priority": 1},
               {"name": "HDMI-A-2", "enabled": False, "currentModeId": "1", "pos": {"x": 0, "y": 0}, "size": {"width": 1920, "height": 1080}, "scale": 1, "priority": 2}]}
def fake(*a, timeout=15):
    CP = subprocess.CompletedProcess
    if STATE["fail_all"] and a[0] == "kscreen-doctor": return CP(a, 1, "", "boom")
    if a[0] == "kscreen-doctor":
        if a[1] == "-j": return CP(a, 0, json.dumps({"outputs": KS["outs"]}), "")
        if a[1] == "--dpms":
            for o in KS["outs"]: open(f"{T}/drm/card1-{o['name']}/dpms", "w").write("Off" if a[2] == "off" else "On")
            return CP(a, 0, "", "")
        if STATE["fail_enable"] and any(x.endswith(".enable") for x in a[1:]) and "DP-1" in " ".join(a): return CP(a, 1, "", "enable falhou")
        for x in a[1:]:
            p = x.split(".")
            if p[-1] in ("enable", "disable"):
                for o in KS["outs"]:
                    if o["name"] == ".".join(p[1:-1]): o["enabled"] = p[-1] == "enable"; open(f"{T}/drm/card1-{o['name']}/enabled", "w").write("enabled" if o["enabled"] else "disabled")
        return CP(a, 0, "", "")
    if a[0] == "powerprofilesctl":
        if STATE["ppd_broken"]: return CP(a, 127, "", "nao existe")
        if a[1] == "get": return CP(a, 0, STATE["ppd"] + "\n", "")
        STATE["ppd"] = a[2]; return CP(a, 0, "", "")
    return CP(a, 1, "", "")
def new():
    d = M.Daemon(); d.act.run = fake; d.screen.run = fake; d.act._root_ok = True
    d.act.root = lambda *a: True
    return d
def phys_dpms(): return open(f"{T}/drm/card1-DP-1/dpms").read()
def phys(): return open(f"{T}/drm/card1-DP-1/enabled").read()
def heartbeat(): open(f"{T}/run/helper", "w").write("1")
def cleanup():
    for f in os.listdir(f"{T}/rt"):
        try: os.remove(f"{T}/rt/{f}")
        except OSError: pass
    for o in KS["outs"]: o["enabled"] = o["name"] == "DP-1"
    for c in ("DP-1", "HDMI-A-2"): open(f"{T}/drm/card1-{c}/enabled", "w").write("enabled" if c == "DP-1" else "disabled"); open(f"{T}/drm/card1-{c}/dpms", "w").write("On")

# 1 powerprofilesctl quebrado: entrar/sair sem excecao e com valor seguro
cleanup(); STATE["ppd_broken"] = True; d = new(); heartbeat(); d.pending = "enter"; d.tick()
check("1a entra sem powerprofilesctl", d.mode == "away"); d.pending = "leave"; d.tick()
check("1b sai sem powerprofilesctl", d.mode == "normal" and phys() == "enabled"); STATE["ppd_broken"] = False

# 2 acender o monitor fisico falha: estado mantido e nova tentativa depois
cleanup(); d = new(); heartbeat(); d.pending = "enter"; d.tick(); check("2a fisico desligado no away", phys() == "disabled")
STATE["fail_enable"] = True; d.pending = "leave"; d.tick()
check("2b leave falha: modo normal mas estado guardado", d.mode == "normal" and d.screen.saved is not None and os.path.exists(f"{T}/rt/away.screen"))
STATE["fail_enable"] = False; d.last_reoff = 0; d.tick()
check("2c nova tentativa acende o monitor", phys() == "enabled" and d.screen.saved is None)

# 3 helper morto (arquivo velho): nao conta como helper
heartbeat(); old = time.time() - 60; os.utime(f"{T}/run/helper", (old, old)); d = new()
check("3 helper com arquivo velho = ausente", not d.helper_ok())

# 4 helper some durante o Away: cai para 'monitor aceso' e deixa o usuario sair
old = time.time() - 60
cleanup(); d = new(); heartbeat(); d.pending = "enter"; d.tick(); os.utime(f"{T}/run/helper", (old, old))
for o in KS["outs"]: open(f"{T}/drm/card1-{o['name']}/dpms", "w").write("On")   # KDE acendeu por input
open(f"{T}/drm/card1-DP-1/enabled", "w").write("enabled"); KS["outs"][0]["enabled"] = True
d.enter_ts -= 10; d.tick(); check("4 helper morto + monitor aceso = sai do Away", d.mode == "normal")

# 5 leave com excecao no meio nao prende em away
cleanup(); d = new(); heartbeat(); d.pending = "enter"; d.tick()
def boom(*a): raise RuntimeError("falha simulada")
d.act.restore = boom; d.pending = "leave"; d.tick()
check("5 restore explode e mesmo assim volta ao normal e acende tela", d.mode == "normal" and phys() == "enabled")

# 6 arquivo de estado de tela corrompido (varios formatos)
for bad in ("{", "[]", '{"a":1}', '[1,2]', '[{"name":"DP-1"}]'):
    open(f"{T}/rt/away.screen", "w").write(bad)
    try: d = new(); ok = d.screen.saved is None
    except Exception as e: ok = False
    check(f"6 estado corrompido {bad!r}", ok)
os.remove(f"{T}/rt/away.screen")

# 7 sem kscreen-doctor funcional (tudo falha): enter nao quebra, cai para dpms, sai limpo
cleanup(); STATE["fail_all"] = True; d = new(); heartbeat(); d.pending = "enter"; d.tick()
check("7a enter com kscreen falhando", d.mode == "away"); d.pending = "leave"; d.tick(); check("7b leave com kscreen falhando", d.mode == "normal"); STATE["fail_all"] = False

# 8 config corrompida em runtime + comando lixo
open(f"{T}/cfg.json", "w").write("{{{{"); n0 = len(LOG); d = new(); d.pending = "banana"; d.tick()
check("8 config quebrada: padrao carregado, avisado no log, comando lixo ignorado", d.mode == "normal" and d.cfg["cooldown"] == 30 and any("invalido" in m for m in LOG[n0:]) and not any("ERRO" in m for m in LOG[n0:]))

# 9 virtual some do KDE entre tick e enter (cache): cai para dpms sem perder tela
cleanup(); json.dump({"screen_off_method": "disable-output"}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
KS["outs"].pop(); d.pending = "enter"; d.tick()
check("9 virtual inexistente: usa dpms, fisico segue habilitado", phys() == "enabled" and d.mode == "away"); d.pending = "leave"; d.tick()

# 10 sem sudo: have_root reavalia
d = new(); d.act._root_ok = False; calls = []
d.act.run = lambda *a, **k: (calls.append(a), subprocess.CompletedProcess(a, 0, "", ""))[1]; d.act._root_t = 0
check("10 have_root reavaliado", d.act.have_root is True and len(calls) == 1)

# 11 input fisico sai do Away (caminho feliz com helper)
cleanup(); json.dump({"screen_off_method": "disable-output", "wake_grace": 1}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.pending = "enter"; d.tick(); d.enter_ts -= 5; open(f"{T}/run/last-input", "w").write(f"{time.time():.3f}"); d.tick()
check("11 input fisico sai do Away", d.mode == "normal", f"mode={d.mode} helper={d.helper_ok()} virtual={d.virtual_mode()}")

# 12 folga de 10 s: input fisico logo apos entrar (clique em Suspender, mao no mouse) NAO acorda; depois da folga acorda
cleanup(); json.dump({"screen_off_method": "disable-output"}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.pending = "enter"; d.tick(); check("12 folga padrao e 10 s", d.cfg["wake_grace"] == 10.0)
open(f"{T}/run/last-input", "w").write(f"{d.enter_ts + 4:.3f}"); d.tick(); check("12 input aos 4 s e ignorado", d.mode == "away")
open(f"{T}/run/last-input", "w").write(f"{d.enter_ts + 11:.3f}"); d.tick(); check("12 input aos 11 s acorda", d.mode == "normal")

# 13 cliente Moonlight conectando em Away: acende o monitor antes da captura; sem stream nem input volta ao Away
cleanup(); os.path.exists(f"{T}/run/last-input") and os.remove(f"{T}/run/last-input"); json.dump({"screen_off_method": "dpms", "sunshine_idle": 10}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
CL = {"v": {"10.0.0.2:40000"}}; d.sunshine_clients = lambda: set(CL["v"])
d.pending = "enter"; d.tick(); check("13 conexao ja existente ao entrar nao acorda", d.mode == "away"); d.tick(); check("13 ...nem no tick seguinte", d.mode == "away", f"mode={d.mode} log={LOG[-3:]}")
CL["v"] = {"10.0.0.2:40000", "10.0.0.2:40001"}; d.tick()
check("13 conexao nova do MESMO cliente (porta nova) acorda e acende o monitor", d.mode == "normal" and d.sun_wake > 0 and phys_dpms() == "On", f"mode={d.mode}")
d.tick(); check("13 logo depois continua acordado", d.mode == "normal")
d.sun_wake -= 5; d.sun_last -= 5; d.tick(); check("13 cliente so consultando (sem stream) dentro de sunshine_idle: segue acordado", d.mode == "normal")
d.sun_wake -= 70; d.sun_last -= 70; d.tick(); check("13 sem stream apos sunshine_idle: volta ao Away", d.mode == "away" and d.sun_wake == 0)
CL["v"] = {"10.0.0.2:40007"}; d.enter_ts -= 20; d.tick(); check("13 nova conexao acorda", d.mode == "normal" and d.sun_wake > 0)
open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7E 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); d.tick(); check("13 stream comecou: segue acordado", d.mode == "normal" and d.sun_streamed)
d.sun_wake -= 100; d.sun_last -= 100; d.tick(); check("13 stream em andamento nunca volta ao Away (mesmo apos 100 s)", d.mode == "normal")
open(f"{PN}/udp", "w").write(H); d.tick(); check("13 stream acabou: ainda dentro de sunshine_end", d.mode == "normal")
d.sun_wake -= 6; d.sun_last -= 6; d.tick(); check("13 stream acabou ha mais de 5 s: apaga a tela (Away)", d.mode == "away" and d.entered_by == "stream terminou", f"{d.mode} {d.entered_by}")
d.enter_ts -= 20; CL["v"] = {"10.0.0.2:40099"}; d.tick(); check("13 novo cliente acorda de novo", d.mode == "normal")
open(f"{T}/run/last-input", "w").write(f"{time.time() + 1:.3f}"); d.sun_wake -= 11; d.tick()
check("13 se alguem sentou (input fisico) nao volta ao Away", d.mode == "normal" and d.sun_wake == 0)

# 14 parse de /proc/net (streaming e clientes) com linhas reais e estranhas
def procnet(**files):
    for f in ("udp", "udp6", "tcp", "tcp6"): open(f"{PN}/{f}", "w").write(H + files.get(f, ""))
dd = M.Daemon.__new__(M.Daemon)
procnet(udp="   1: 00000000:BB7E 00000000:0000 07 00000000:00000000 00:00000000 00000000  1000        0 1\n"); check("14 UDP 47998 aberta = streaming", dd.streaming() is True)
procnet(udp6="   1: 00000000000000000000000000000000:BB80 00000000000000000000000000000000:0000 07 0:0 0:0 0 1000 0 1\n"); check("14 UDP6 48000 aberta = streaming", dd.streaming() is True)
procnet(udp="   1: 00000000:14E9 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); check("14 outra porta UDP (5353) = nao streaming", dd.streaming() is False)
procnet(udp="lixo\n\n   \n   1: sem_dois_pontos\n"); check("14 /proc/net malformado nao levanta", dd.streaming() in (True, False))
procnet(tcp="   0: 3832A8C0:BB75 9032A8C0:C81B 06 0:0 0:0 0 0 0 1\n   1: 3832A8C0:BB70 0732A8C0:9C40 01 0:0 0:0 0 0 0 1\n   2: 0100007F:BB75 0100007F:1388 01 0:0 0:0 0 0 0 1\n   3: 00000000:BB75 00000000:0000 0A 0:0 0:0 0 0 0 1\n   4: 0100007F:1F90 0100007F:1389 01 0:0 0:0 0 0 0 1\n",
        tcp6="   0: 00000000000000000000000001000000:BB75 00000000000000000000000001000000:1 01 0:0 0:0 0 0 0 1\n   1: 0000000000000000FFFF00003832A8C0:BB70 0000000000000000FFFF00000732A8C0:9C41 06 0:0 0:0 0 0 0 1\n")
c = dd.sunshine_clients()
check("14 clientes: LAN conta (TIME-WAIT e ESTAB); loopback v4/v6, LISTEN e outras portas nao", c == {"9032A8C0:C81B", "0732A8C0:9C40", "0000000000000000FFFF00000732A8C0:9C41"}, str(c))
procnet(tcp="   0: 3832A8C0:BB75 9032A8C0:C81C 03 0:0 0:0 0 0 0 1\n   1: 3832A8C0:BB75 08080808:C81D 01 0:0 0:0 0 0 0 1\n   2: 3832A8C0:BB75 01004064:C81E 01 0:0 0:0 0 0 0 1\n")
check("14 IPv6 publico (provedor) acorda; ::1 nao", M.lan_peer("0000280400000000000000000000AB01") and not M.lan_peer("00000000000000000000000001000000"))
check("14 scan (SYN_RECV) e IP da internet nao acordam; Tailscale (100.64/10) acorda", dd.sunshine_clients() == {"01004064:C81E"}, str(dd.sunshine_clients()))

# 15 monitor virtual ligado ao lado do fisico fora do Away: desliga em poucos segundos; sem fisico aceso nao mexe
cleanup(); json.dump({"screen_off_method": "disable-output"}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
if len(KS["outs"]) < 2: KS["outs"].append({"name": "HDMI-A-2", "enabled": False, "currentModeId": "1", "pos": {"x": 0, "y": 0}, "size": {"width": 1920, "height": 1080}, "scale": 1, "priority": 2})
KS["outs"][1]["enabled"] = True; open(f"{T}/drm/card1-HDMI-A-2/enabled", "w").write("enabled"); d.last_hide = 0; d.tick()
check("15 virtual ligado com fisico aceso e desligado", open(f"{T}/drm/card1-HDMI-A-2/enabled").read() == "disabled", open(f"{T}/drm/card1-HDMI-A-2/enabled").read())
open(f"{T}/drm/card1-DP-1/enabled", "w").write("disabled"); KS["outs"][0]["enabled"] = False; KS["outs"][1]["enabled"] = True; open(f"{T}/drm/card1-HDMI-A-2/enabled", "w").write("enabled"); d.last_hide = 0; d.tick()
check("15 so o virtual aceso (fisico apagado): nao mexe", open(f"{T}/drm/card1-HDMI-A-2/enabled").read() == "enabled")

# 16 Away ja ativo e um stream aparece (sem passar pela conexao): sai do Away e, ao terminar, volta
cleanup(); os.path.exists(f"{T}/run/last-input") and os.remove(f"{T}/run/last-input"); json.dump({"screen_off_method": "dpms"}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.sunshine_clients = lambda: set(); d.pending = "enter"; d.tick()
open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7F 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); d.tick()
check("16 stream em Away: sai do Away e acende", d.mode == "normal" and phys_dpms() == "On" and d.sun_streamed)
open(f"{PN}/udp", "w").write(H); d.sun_wake -= 6; d.sun_last -= 6; d.tick()
check("16 stream acabou: apaga a tela de novo", d.mode == "away" and phys_dpms() == "Off", f"{d.mode} {phys_dpms()}")

# 17 sessao PAUSADA (portas UDP abertas, cliente saiu): nao conta como stream
LOGF = lambda *ls: open(M.SUNLOG, "w").write("".join(f"[2026-12-18 21:00:0{i}.000]: Info: {x}\n" for i, x in enumerate(ls)))
open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7E 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); dd = M.Daemon.__new__(M.Daemon)
LOGF("CLIENT CONNECTED"); check("17 cliente conectado = streaming", dd.streaming() is True)
LOGF("CLIENT CONNECTED", "192.168.50.144: Ping Timeout"); check("17 Ping Timeout (celular saiu, sessao pausada) = NAO streaming", dd.streaming() is False)
LOGF("CLIENT CONNECTED", "CLIENT DISCONNECTED"); check("17 CLIENT DISCONNECTED = NAO streaming", dd.streaming() is False)
LOGF("CLIENT CONNECTED", "Ping Timeout", "CLIENT CONNECTED"); check("17 reconectou depois do timeout = streaming", dd.streaming() is True)
LOGF("Info qualquer"); check("17 log sem eventos: vale as portas", dd.streaming() is True)
LOGF("CLIENT CONNECTED", "CLIENT CONNECTED", "192.168.50.144: Ping Timeout"); check("17 dois clientes, um caiu: o outro segue transmitindo", dd.streaming() is True)
LOGF("CLIENT CONNECTED", "CLIENT DISCONNECTED", "Ping Timeout"); check("17 evento de fim duplicado nao fica negativo", dd.streaming() is False)
os.remove(M.SUNLOG); check("17 log ausente: vale as portas", dd.streaming() is True)
open(M.SUNLOG, "w").write(""); open(f"{PN}/udp", "w").write(H)

# 18 fluxo completo: Away -> streaming (acende) -> celular sai (pausado) -> apaga em 5 s
cleanup(); os.path.exists(f"{T}/run/last-input") and os.remove(f"{T}/run/last-input"); json.dump({"screen_off_method": "dpms"}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.sunshine_clients = lambda: set(); d.pending = "enter"; d.tick()
open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7E 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); LOGF("CLIENT CONNECTED"); d.tick()
check("18 jogando: tela acesa", d.mode == "normal" and phys_dpms() == "On")
LOGF("CLIENT CONNECTED", "Ping Timeout"); d.tick(); d.sun_wake -= 6; d.sun_last -= 6; d.tick()
check("18 celular saiu (sessao pausada): Away de novo e tela apagada", d.mode == "away" and phys_dpms() == "Off", f"{d.mode} {phys_dpms()}")
LOGF("CLIENT CONNECTED", "Ping Timeout", "CLIENT CONNECTED"); d.enter_ts -= 20; d.tick()
check("18 voltou a jogar: acende de novo", d.mode == "normal" and phys_dpms() == "On", f"{d.mode} {phys_dpms()}")

# 19 away leave / enter durante stream
cleanup(); os.path.exists(f"{T}/run/last-input") and os.remove(f"{T}/run/last-input"); json.dump({"screen_off_method": "dpms"}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.sunshine_clients = lambda: set(); LOGF("CLIENT CONNECTED"); open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7E 00000000:0000 07 0:0 0:0 0 1000 0 1\n")
d.pending = "enter"; d.tick(); check("19 enter durante stream: nao apaga a tela", d.mode == "normal" and phys_dpms() == "On" and d.sun_wake > 0)
open(f"{PN}/udp", "w").write(H); d.sun_wake -= 6; d.sun_last -= 6; d.tick(); check("19 ...e entra no Away quando o stream termina", d.mode == "away")
d.pending = "leave"; d.tick(); check("19 away leave manual", d.mode == "normal")
d.sun_wake = time.time() - 100; d.sun_streamed = True; d.pending = "leave"; d.tick(); d.tick()
check("19 away leave manual cancela o retorno automatico ao Away", d.mode == "normal" and d.sun_wake == 0, f"{d.mode} {d.sun_wake}")

# 20 players MPRIS: o que tocava e o KDE pausou ao suspender volta a tocar; o que o usuario pausou antes nao
PL = {"org.mpris.MediaPlayer2.brave": '"Playing"', "org.mpris.MediaPlayer2.spotify": '"Paused"'}; PCALLS = []
def fmpris(*a):
    if a[0] == "list": return "".join(f"{n} 123 x user :1.5 - -\n" for n in PL) + "org.freedesktop.DBus 1 x\n"
    if a[0] == "get-property": return f"s {PL[a[1]]}\n"
    if a[0] == "call": PCALLS.append(a[1]); PL[a[1]] = '"Playing"'; return ""
    return ""
cleanup(); json.dump({"screen_off_method": "dpms"}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat(); d.mpris = fmpris; d.sunshine_clients = lambda: set()
check("20 so conta player que esta tocando", d.players_playing() == {"org.mpris.MediaPlayer2.brave"})
d.pending = "enter"; d.tick(); PL["org.mpris.MediaPlayer2.brave"] = '"Paused"'; d.tick()
check("20 player pausado pelo KDE e retomado; o pausado pelo usuario nao", PCALLS == ["org.mpris.MediaPlayer2.brave"], str(PCALLS))
d.tick(); check("20 nao retoma duas vezes", PCALLS == ["org.mpris.MediaPlayer2.brave"])

# 21 agrupamento de timers e ASPM: chamados ao entrar (conforme config), slack renovado a cada 120 s em Away
cleanup(); json.dump({"screen_off_method": "dpms", "aspm_in_away": True}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
RC = []; d.act.root = lambda *a: RC.append(a) or True; d.sunshine_clients = lambda: set()
d.pending = "enter"; d.tick(); check("21 enter chama apply, slack e aspm", [a[0] for a in RC[:3]] == ["apply", "slack", "aspm"], str(RC))
n = len(RC); d.tick(); check("21 sem renovar antes de 120 s", ("slack",) not in RC[n:])
d.last_slack -= 121; d.tick(); check("21 renova o slack depois de 120 s", ("slack",) in RC[n:])
json.dump({"screen_off_method": "dpms", "timer_slack": False}, open(f"{T}/cfg.json", "w")); d.cfg = M.C.load(); d.pending = "leave"; d.tick(); RC.clear()
d.pending = "enter"; d.tick(); check("21 timer_slack false: nao chama slack nem aspm", ("slack",) not in RC and ("aspm",) not in RC, str(RC))

print("\nFALHAS:", fails if fails else "nenhuma"); sys.exit(1 if fails else 0)
