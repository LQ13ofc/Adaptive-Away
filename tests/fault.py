#!/usr/bin/env python3
"""Injecao de falhas: dirige Daemon.tick() com comandos externos falsos. Nada toca no sistema real."""
import importlib.machinery, importlib.util, json, os, sys, tempfile, time, subprocess
T = tempfile.mkdtemp(); os.makedirs(f"{T}/rt"); os.makedirs(f"{T}/run"); os.makedirs(f"{T}/drm")
os.makedirs(f"{T}/drm/card1-DP-1"); open(f"{T}/drm/card1-DP-1/status", "w").write("connected")
open(f"{T}/drm/card1-DP-1/dpms", "w").write("On"); open(f"{T}/drm/card1-DP-1/enabled", "w").write("enabled")
os.environ.update(AWAY_RT=f"{T}/rt", AWAY_RUNDIR=f"{T}/run", AWAY_DRM=f"{T}/drm", AWAY_CFG=f"{T}/cfg.json")
json.dump({"wake_grace": 1, "cooldown": 1}, open(f"{T}/cfg.json", "w"))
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

STATE = {"fail_all": False, "ppd": "performance", "ppd_broken": False}
def fake(*a, timeout=15):
    CP = subprocess.CompletedProcess
    if a[0] == "kscreen-doctor":
        if STATE["fail_all"]: return CP(a, 1, "", "boom")
        if a[1] == "--dpms": open(f"{T}/drm/card1-DP-1/dpms", "w").write("Off" if a[2] == "off" else "On")
        return CP(a, 0, "", "")
    if a[0] == "powerprofilesctl":
        if STATE["ppd_broken"]: return CP(a, 127, "", "nao existe")
        if a[1] == "get": return CP(a, 0, STATE["ppd"] + "\n", "")
        STATE["ppd"] = a[2]; return CP(a, 0, "", "")
    return CP(a, 1, "", "")
# bloqueios de tempo zerados nos testes antigos (trocas instantaneas de proposito); o teste 25 liga cada um
M.C.DEFAULTS["min_away"] = M.C.DEFAULTS["min_normal"] = 0.0; M.Daemon.LOOP_MAX = 999
M.C.DEFAULTS["sunshine_end"] = 5.0; M.Daemon.sunshine_age = lambda self: float("inf")      # testes antigos: fim de stream em 5 s, Sunshine antigo
def new():
    d = M.Daemon(); d.act.run = fake; d.screen.run = fake; d.act._root_ok = True
    d.act.root = lambda *a: True
    return d
def phys_dpms(): return open(f"{T}/drm/card1-DP-1/dpms").read()
def heartbeat(): open(f"{T}/run/helper", "w").write("1")
def cleanup():
    for f in os.listdir(f"{T}/rt"):
        try: os.remove(f"{T}/rt/{f}")
        except OSError: pass
    open(f"{T}/drm/card1-DP-1/enabled", "w").write("enabled"); open(f"{T}/drm/card1-DP-1/dpms", "w").write("On")

# 1 powerprofilesctl quebrado: entrar/sair sem excecao e com valor seguro
cleanup(); STATE["ppd_broken"] = True; d = new(); heartbeat(); d.pending = "enter"; d.tick()
check("1a entra sem powerprofilesctl", d.mode == "away"); d.pending = "leave"; d.tick()
check("1b sai sem powerprofilesctl", d.mode == "normal" and phys_dpms() == "On"); STATE["ppd_broken"] = False

# 3 helper morto (arquivo velho): nao conta como helper
heartbeat(); old = time.time() - 60; os.utime(f"{T}/run/helper", (old, old)); d = new()
check("3 helper com arquivo velho = ausente", not d.helper_ok())

# 4 helper some durante o Away: cai para 'monitor aceso' e deixa o usuario sair
old = time.time() - 60
cleanup(); d = new(); heartbeat(); d.pending = "enter"; d.tick(); os.utime(f"{T}/run/helper", (old, old))
open(f"{T}/drm/card1-DP-1/dpms", "w").write("On")   # KDE acendeu por input
d.enter_ts -= 10; d.tick(); check("4 helper morto + monitor aceso = sai do Away", d.mode == "normal")

# 5 leave com excecao no meio nao prende em away
cleanup(); d = new(); heartbeat(); d.pending = "enter"; d.tick()
def boom(*a): raise RuntimeError("falha simulada")
d.act.restore = boom; d.pending = "leave"; d.tick()
check("5 restore explode e mesmo assim volta ao normal e acende tela", d.mode == "normal" and phys_dpms() == "On")

# 7 sem kscreen-doctor funcional (tudo falha): enter e leave nao quebram
cleanup(); STATE["fail_all"] = True; d = new(); heartbeat(); d.pending = "enter"; d.tick()
check("7a enter com kscreen falhando", d.mode == "away"); d.pending = "leave"; d.tick(); check("7b leave com kscreen falhando", d.mode == "normal"); STATE["fail_all"] = False

# 8 config corrompida em runtime + comando lixo
open(f"{T}/cfg.json", "w").write("{{{{"); n0 = len(LOG); d = new(); d.pending = "banana"; d.tick()
check("8 config quebrada: padrao carregado, avisado no log, comando lixo ignorado", d.mode == "normal" and d.cfg["cooldown"] == 30 and any("invalido" in m for m in LOG[n0:]) and not any("ERRO" in m for m in LOG[n0:]))

# 10 sem sudo: have_root reavalia
d = new(); d.act._root_ok = False; calls = []
d.act.run = lambda *a, **k: (calls.append(a), subprocess.CompletedProcess(a, 0, "", ""))[1]; d.act._root_t = 0
check("10 have_root reavaliado", d.act.have_root is True and len(calls) == 1)

# 11 input fisico sai do Away (caminho feliz com helper)
cleanup(); json.dump({"wake_grace": 1}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.pending = "enter"; d.tick(); d.enter_ts -= 5; open(f"{T}/run/last-input", "w").write(f"{time.time():.3f}"); d.tick()
check("11 input fisico sai do Away", d.mode == "normal", f"mode={d.mode} helper={d.helper_ok()}")

# 12 folga de 10 s: input fisico logo apos entrar (clique em Suspender, mao no mouse) NAO acorda; depois da folga acorda
cleanup(); json.dump({}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.pending = "enter"; d.tick(); check("12 folga padrao e 10 s", d.cfg["wake_grace"] == 10.0)
open(f"{T}/run/last-input", "w").write(f"{d.enter_ts + 4:.3f}"); d.tick(); check("12 input aos 4 s e ignorado", d.mode == "away")
open(f"{T}/run/last-input", "w").write(f"{d.enter_ts + 11:.3f}"); d.tick(); check("12 input aos 11 s acorda", d.mode == "normal")

LOGF = lambda *ls: open(M.SUNLOG, "w").write("".join(f"[2026-12-18 21:00:0{i}.000]: Info: {x}\n" for i, x in enumerate(ls)))
# 13 Moonlight aberto no celular (consulta o PC a cada ~2 s): tela acesa sem piscar; saiu do app (consultas param): volta ao Away
cleanup(); os.path.exists(f"{T}/run/last-input") and os.remove(f"{T}/run/last-input"); CL = {"v": set()}; d.sunshine_clients = lambda: set(CL["v"]); open(f"{PN}/udp", "w").write(H)
SH = lambda s: [setattr(d, k, getattr(d, k) - s) for k in ("sun_conn", "sun_wake", "sun_last")]
POLL = iter(range(100, 999))
def poll(): CL["v"] = {f"10.0.0.2:{next(POLL)}"}; d._cl_t = 0
json.dump({"sunshine_idle": 60}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat(); d.sunshine_clients = lambda: set(CL["v"])
d.pending = "enter"; d.tick(); d.tick(); check("13 sem Moonlight: away enter entra e fica", d.mode == "away", d.mode)
poll(); d.enter_ts -= 20; d.tick(); check("13 app aberto (primeira consulta): acende a tela", d.mode == "normal" and d.sun_wake > 0 and phys_dpms() == "On", d.mode)
for _ in range(5): poll(); SH(5); d.tick()
check("13 app aberto consultando, dentro de sunshine_idle: segue acesa", d.mode == "normal", d.mode)
SH(40); poll(); d.tick(); check("13 sem stream apos sunshine_idle: volta ao Away mesmo com o app consultando", d.mode == "away" and d.entered_by == "sunshine ocioso", f"{d.mode} {d.entered_by}")
for _ in range(5): poll(); d.sun_conn -= 2; d.enter_ts -= 20; d.tick()
check("13 consultas seguidas do app aberto nao reacendem (sem loop)", d.mode == "away", d.mode)
d.leave("x"); poll(); d.tick(); d.pending = "enter"; d.tick(); check("13 away enter com o app aberto: entra", d.mode == "away", d.mode)
for _ in range(5): poll(); d.sun_conn -= 2; d.enter_ts -= 20; d.tick()
check("13 ...e as consultas nao desfazem", d.mode == "away", d.mode)
d.sun_conn -= 11; poll(); d.tick(); check("13 app reaberto (11 s sem consultas): acorda", d.mode == "normal", d.mode)
open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7E 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); LOGF("CLIENT CONNECTED")
d.tick(); check("13 stream comecou: acende", d.mode == "normal" and d.sun_streamed)
SH(100); d.tick(); check("13 stream em andamento nunca volta ao Away", d.mode == "normal")
LOGF("CLIENT CONNECTED", "CLIENT DISCONNECTED"); poll(); d.tick(); check("13 saiu do stream: ainda dentro de sunshine_end", d.mode == "normal")
SH(6); poll(); d.tick(); check("13 saiu do stream ha 6 s: Away, mesmo com o app aberto consultando", d.mode == "away" and d.entered_by == "stream terminou", f"{d.mode} {d.entered_by}")
for _ in range(5): poll(); d.sun_conn -= 2; d.enter_ts -= 20; d.tick()
check("13 ...e fica (consultas do app nao reacendem)", d.mode == "away", d.mode)
d.sun_conn -= 11; poll(); d.enter_ts -= 20; d.tick(); check("13 voltou ao app depois (sessao pausada): acende para retomar", d.mode == "normal")
open(f"{T}/run/last-input", "w").write(f"{time.time() + 1:.3f}"); SH(100); d.tick()
check("13 alguem sentou (input fisico): nao volta ao Away sozinho", d.mode == "normal" and d.sun_wake == 0)
open(f"{PN}/udp", "w").write(H)
os.path.exists(M.SUNLOG) and os.remove(M.SUNLOG)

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
check("14 clientes: HTTP/HTTPS da LAN contam (TIME-WAIT e ESTAB); loopback, LISTEN e outras portas nao", c == {"9032A8C0:C81B", "0732A8C0:9C40", "0000000000000000FFFF00000732A8C0:9C41"}, str(c))
procnet(tcp="   0: 3832A8C0:BB70 9032A8C0:C81C 03 0:0 0:0 0 0 0 1\n   1: 3832A8C0:BB70 08080808:C81D 01 0:0 0:0 0 0 0 1\n   2: 3832A8C0:BB70 01004064:C81E 01 0:0 0:0 0 0 0 1\n")
check("14 IPv6 publico (provedor) acorda; ::1 nao", M.lan_peer("0000280400000000000000000000AB01") and not M.lan_peer("00000000000000000000000001000000"))
check("14 scan (SYN_RECV) e IP da internet nao acordam; Tailscale (100.64/10) acorda", dd.sunshine_clients() == {"01004064:C81E"}, str(dd.sunshine_clients()))

# 16 Away ja ativo e um stream aparece (sem passar pela conexao): sai do Away e, ao terminar, volta
cleanup(); os.path.exists(f"{T}/run/last-input") and os.remove(f"{T}/run/last-input"); json.dump({}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.sunshine_clients = lambda: set(); d.pending = "enter"; d.tick()
open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7F 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); d.tick()
check("16 stream em Away: sai do Away e acende", d.mode == "normal" and phys_dpms() == "On" and d.sun_streamed)
open(f"{PN}/udp", "w").write(H); d.sun_wake -= 6; d.sun_last -= 6; d.tick()
check("16 stream acabou: apaga a tela de novo", d.mode == "away" and phys_dpms() == "Off", f"{d.mode} {phys_dpms()}")

# 17 sessao PAUSADA (portas UDP abertas, cliente saiu): nao conta como stream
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
cleanup(); os.path.exists(f"{T}/run/last-input") and os.remove(f"{T}/run/last-input"); json.dump({}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
d.sunshine_clients = lambda: set(); d.pending = "enter"; d.tick()
open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7E 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); LOGF("CLIENT CONNECTED"); d.tick()
check("18 jogando: tela acesa", d.mode == "normal" and phys_dpms() == "On")
LOGF("CLIENT CONNECTED", "Ping Timeout"); d.tick(); d.sun_wake -= 6; d.sun_last -= 6; d.tick()
check("18 celular saiu (sessao pausada): Away de novo e tela apagada", d.mode == "away" and phys_dpms() == "Off", f"{d.mode} {phys_dpms()}")
LOGF("CLIENT CONNECTED", "Ping Timeout", "CLIENT CONNECTED"); d.enter_ts -= 20; d.tick()
check("18 voltou a jogar: acende de novo", d.mode == "normal" and phys_dpms() == "On", f"{d.mode} {phys_dpms()}")

# 19 away leave / enter durante stream
cleanup(); os.path.exists(f"{T}/run/last-input") and os.remove(f"{T}/run/last-input"); json.dump({}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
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
cleanup(); json.dump({}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat(); d.mpris = fmpris; d.sunshine_clients = lambda: set()
check("20 so conta player que esta tocando", d.players_playing() == {"org.mpris.MediaPlayer2.brave"})
d.pending = "enter"; d.tick(); PL["org.mpris.MediaPlayer2.brave"] = '"Paused"'; d.tick()
check("20 player pausado pelo KDE e retomado; o pausado pelo usuario nao", PCALLS == ["org.mpris.MediaPlayer2.brave"], str(PCALLS))
d.tick(); check("20 nao retoma duas vezes", PCALLS == ["org.mpris.MediaPlayer2.brave"])

# 21 agrupamento de timers e ASPM: chamados ao entrar (conforme config), slack renovado a cada 120 s em Away
cleanup(); json.dump({"aspm_in_away": True}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat()
RC = []; d.act.root = lambda *a: RC.append(a) or True; d.sunshine_clients = lambda: set()
d.pending = "enter"; d.tick(); check("21 enter chama apply e aspm (folga nao: so no Repouso)", [a[0] for a in RC[:2]] == ["apply", "aspm"] and ("slack",) not in RC, str(RC))
d.profile = "idle"; n = len(RC); d.tick(); check("21 Repouso: aplica a folga", ("slack",) in RC[n:])
n = len(RC); d.tick(); check("21 sem renovar antes de 120 s", ("slack",) not in RC[n:])
d.last_slack -= 121; d.profile = "idle"; d.tick(); check("21 renova a folga depois de 120 s", ("slack",) in RC[n:])
d.sig = None; d.profile = "transfer"; d.sampler.sample = lambda: {"cpu_avg": 5, "cpu_max": 20, "gpu": 0, "net_kib": 5000, "disk_mib": 0}
n = len(RC); d.tick(); check("21 download (saiu do Repouso): folga removida na hora", ("slack-off",) in RC[n:], str(RC[n:]))
json.dump({"timer_slack": False}, open(f"{T}/cfg.json", "w")); d.cfg = M.C.load(); d.pending = "leave"; d.tick(); RC.clear()
d.pending = "enter"; d.tick(); check("21 timer_slack false: nao chama slack nem aspm", ("slack",) not in RC and ("aspm",) not in RC, str(RC))

# 22 busctl travando (timeout) durante a retomada de players nao bloqueia a saida por input fisico
cleanup(); json.dump({"wake_grace": 1}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat(); d.sunshine_clients = lambda: set()
d.pending = "enter"; d.tick(); d.resume = {"org.mpris.MediaPlayer2.x"}; d.resume_until = time.time() + 12
_rr = M.subprocess.run
def _hang(a, **k):
    if a and a[0] == "busctl": raise subprocess.TimeoutExpired(a, 3)
    return _rr(a, **k)
M.subprocess.run = _hang
try:
    d.enter_ts -= 5; open(f"{T}/run/last-input", "w").write(f"{time.time():.3f}"); d.tick()
    check("22 busctl com timeout: input fisico ainda tira do Away", d.mode == "normal", d.mode)
finally: M.subprocess.run = _rr

# 23 jogo congelado parece parado numa amostra: perfil segue "game" pelo cooldown e o limite nao pode sair e voltar
cleanup(); d = new(); heartbeat(); d.sunshine_clients = lambda: set(); d.pending = "enter"; d.tick()
seen = []; d.act.apply_profile = lambda pid, p, units=(): seen.append((pid, list(units)))
d.sampler.sample = lambda: {"cpu_avg": 10, "cpu_max": 30, "gpu": 40, "net_kib": 0, "disk_mib": 0}
G = {"v": {"g.scope": 50.0}}; d.gpu.scan = lambda: (dict(G["v"]), {}); d.tick()
G["v"] = {}; d.tick(); d.tick()
check("23 jogo 'sumiu' numa amostra: perfil game segue com a mesma unidade limitada", seen[-1] == ("game", ["g.scope"]) and seen[-2] == ("game", ["g.scope"]), str(seen[-3:]))

# 24 GPU presa em clock baixo logo apos sair do Away (visto no hardware): destrava com low -> original; GPU subindo normal nao mexe
cleanup(); d = new(); heartbeat(); d.sunshine_clients = lambda: set(); RC = []; d.act.root = lambda *a: RC.append(a) or True
GD = f"{T}/drm/card9/device"; os.makedirs(GD, exist_ok=True)
def gpu(busy, sclk): open(f"{GD}/gpu_busy_percent", "w").write(str(busy)); open(f"{GD}/pp_dpm_sclk", "w").write(f"0: 500Mhz \n1: {sclk}Mhz *\n2: 2750Mhz \n")
d.pending = "enter"; d.tick(); d.leave("x"); RC.clear()
gpu(99, 2605); d.tick(); d.tick(); d.tick(); check("24 GPU ocupada em clock alto: nao mexe", RC == [], str(RC))
gpu(99, 800); d.tick(); d.tick(); check("24 presa 2 checagens: ainda espera", RC == [])
d.tick(); check("24 presa 3 checagens: destrava (gpu-low, gpu-auto)", RC == [("gpu-low",), ("gpu-auto",)], str(RC))
RC.clear(); gpu(20, 800); d.tick(); d.tick(); d.tick(); check("24 clock baixo com GPU ociosa (normal): nao mexe", RC == [])
gpu(99, 800); d.left_ts -= 61; d.tick(); d.tick(); d.tick(); check("24 depois de 60 s da saida: nao vigia mais", RC == [])
import shutil; shutil.rmtree(f"{T}/drm/card9")

# 25 bloqueios de tempo: sair/Moonlight/stream esperam o minimo do Away; entrar espera o minimo do normal; freio de loop; emergencia nunca espera
cleanup(); json.dump({"min_away": 5, "min_normal": 5}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat(); d.sunshine_clients = lambda: set()
d.pending = "enter"; d.tick(); d.pending = "leave"; d.tick(); check("25 away leave aos 0 s: guardado (segue em Away)", d.mode == "away" and d._held == "leave")
d.enter_ts -= 6; d.tick(); check("25 ...executado quando passa o minimo", d.mode == "normal")
d.pending = "enter"; d.tick(); check("25 away enter logo depois de sair: guardado", d.mode == "normal" and d._held_enter)
d.left_ts -= 6; d.tick(); check("25 ...executado quando passa o minimo do normal", d.mode == "away")
open(f"{PN}/udp", "w").write(H + "   1: 00000000:BB7E 00000000:0000 07 0:0 0:0 0 1000 0 1\n"); LOGF("CLIENT CONNECTED")
d.tick(); check("25 stream nos primeiros 5 s: acende NA HORA (captura KMS trava sem tela)", d.mode == "normal")
open(f"{PN}/udp", "w").write(H); os.path.exists(M.SUNLOG) and os.remove(M.SUNLOG)
d.left_ts -= 6; d.sun_wake = 0; d.pending = "enter"; d.tick(); d.pending = "emergency"; d.tick(); check("25 emergencia nunca espera", d.mode == "normal")
M.Daemon.LOOP_MAX = 4; d2 = new(); d2.cfg["min_normal"] = 0; n = 0
for _ in range(6):
    d2.enter("sunshine ocioso"); n += d2.mode == "away"; d2.leave("x"); d2.left_ts -= 10
check("25 freio de loop: no maximo 4 entradas automaticas em 60 s", n == 4, str(n))
d2.enter("command"); check("25 ...pedido do usuario passa pelo freio", d2.mode == "away")
M.Daemon.LOOP_MAX = 999

# 26 Sunshine recem-reiniciado: nao volta ao Away (o teste de encoder precisa da tela); contador zera no Undo Cmd
cleanup(); d = new(); heartbeat(); d.sunshine_clients = lambda: set()
open(M.F_INPUT, "w").write(str(time.time() - 1000)); d.mode = "normal"; d.sun_wake = d.sun_last = time.time() - 100; d.sun_streamed = True
d.sunshine_age = lambda: 20.0; d.tick(); check("26 Sunshine reiniciou ha 20 s: fica acesa", d.mode == "normal")
d.sunshine_age = lambda: 90.0; d.tick(); check("26 ...com 90 s: volta ao Away", d.mode == "away")
LOGF("CLIENT CONNECTED"); LOGF("CLIENT CONNECTED"); LOGF("Executing Undo Cmd: [x]"); d._sl_key = None
check("26 Undo Cmd zera clientes presos", d.sunshine_connected() is False)
os.path.exists(M.SUNLOG) and os.remove(M.SUNLOG)

# 27 refrigeracao silenciosa (cool_cmd): quiet so no Repouso, normal com carga e na saida; config invalida desliga
cleanup(); json.dump({"cool_cmd": "/bin/true"}, open(f"{T}/cfg.json", "w")); d = new(); heartbeat(); d.sunshine_clients = lambda: set()
CC = []; d.spawn = lambda what, argv: CC.append(argv[1:]); d.sampler.sample = lambda: {"cpu_avg": 0, "cpu_max": 1, "gpu": 0, "net_kib": 0, "disk_mib": 0}
d.pending = "enter"; d.tick(); d.profile = "idle"; d.tick(); check("27 Repouso: quiet", CC == [["quiet"]], str(CC))
d.tick(); check("27 sem repetir a cada tick", CC == [["quiet"]], str(CC))
d.profile = "light"; d.tick(); check("27 carga no Away: volta ao normal", CC[-1] == [], str(CC))
d.profile = "idle"; d.tick(); d.pending = "leave"; d.tick(); check("27 saida: normal", CC[-2:] == [["quiet"], []] and d.mode == "normal", str(CC))
class SlowP:
    def __init__(s, a, **k): s.a = a; SP.append(a[1:])
    def poll(s): return None if RUNNING else 0
SP, RUNNING = [], True; d = new(); real = M.subprocess.Popen; M.subprocess.Popen = SlowP
try:
    t0 = time.time(); d.spawn("x", ["c", "quiet"]); d.spawn("x", ["c", "a"]); d.spawn("x", ["c"])
    check("27 anterior rodando: nao espera (tick nao trava)", time.time() - t0 < 0.5 and SP == [["quiet"]], str(SP))
    d.tick(); check("27 fila segura enquanto roda", SP == [["quiet"]], str(SP))
    RUNNING = False; d.tick(); check("27 terminou: roda so o ultimo pedido", SP == [["quiet"], []], str(SP))
finally: M.subprocess.Popen = real
json.dump({"cool_cmd": "relativo"}, open(f"{T}/cfg.json", "w")); check("27 caminho relativo rejeitado", M.C.load()["cool_cmd"] == "")

print("\nFALHAS:", fails if fails else "nenhuma"); sys.exit(1 if fails else 0)
