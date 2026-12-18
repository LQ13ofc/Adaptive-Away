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
d.sun_wake -= 11; d.sun_last -= 11; d.tick(); check("13 cliente ainda conectado: nao volta ao Away", d.mode == "normal")
CL["v"] = set(); d.sun_wake -= 11; d.sun_last -= 11; d.tick(); check("13 sem stream, sem cliente e sem input apos sunshine_idle: volta ao Away", d.mode == "away" and d.sun_wake == 0)
CL["v"] = {"10.0.0.2:40009"}; d.enter_ts -= 20; d.tick(); check("13 novo cliente acorda de novo", d.mode == "normal")
open(f"{T}/run/last-input", "w").write(f"{time.time() + 1:.3f}"); d.sun_wake -= 11; d.tick()
check("13 se alguem sentou (input fisico) nao volta ao Away", d.mode == "normal" and d.sun_wake == 0)

# 14 parse do ss (streaming e clientes) com saidas reais e estranhas
def with_ss(out, rc=0):
    real = M.subprocess.run
    M.subprocess.run = lambda a, **k: subprocess.CompletedProcess(a, rc, out, "") if a[0] == "ss" else real(a, **k)
    return real
dd = M.Daemon.__new__(M.Daemon)
real = with_ss('UNCONN 0 0 0.0.0.0:47998 0.0.0.0:* users:(("sunshine",pid=1,fd=9))\nUNCONN 0 0 [::]:47999 [::]:* users:(("sunshine",pid=1,fd=10))\n'); r1 = dd.streaming(); M.subprocess.run = real
check("14 sessao UDP do sunshine = streaming", r1 is True)
real = with_ss('UNCONN 0 0 0.0.0.0:47998 0.0.0.0:* users:(("other",pid=1,fd=9))\nUNCONN 0 0 0.0.0.0:5353 0.0.0.0:* users:(("sunshine",pid=1,fd=3))\n'); r2 = dd.streaming(); M.subprocess.run = real
check("14 porta certa de outro processo / sunshine em outra porta = nao streaming", r2 is False)
real = with_ss("lixo\n\n   \nUNCONN\n"); r3 = dd.streaming(); M.subprocess.run = real
check("14 saida do ss malformada nao levanta", r3 is False)
real = with_ss("TIME-WAIT 0 0 192.168.50.56:47989 192.168.50.144:51227\nESTAB 0 0 192.168.50.56:47984 [::ffff:192.168.50.7]:40000\nESTAB 0 0 127.0.0.1:47989 127.0.0.1:5000\nESTAB 0 0 [::1]:47989 [::1]:5001\nLISTEN 0 4096 0.0.0.0:47989 0.0.0.0:*\nESTAB 0 0 [::ffff:127.0.0.1]:47989 [::ffff:127.0.0.1]:7\n"); c = dd.sunshine_clients(); M.subprocess.run = real
check("14 clientes: LAN conta (ip:porta, v4 e v6-mapeado); loopback e LISTEN nao", c == {"192.168.50.144:51227", "[::ffff:192.168.50.7]:40000"}, str(c))

print("\nFALHAS:", fails if fails else "nenhuma"); sys.exit(1 if fails else 0)
