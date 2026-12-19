#!/usr/bin/env python3
"""Testes unitarios: config (tipos errados, limites), choose(), Actions (sem sudo, quota por unidade), Sampler (/proc estranho)."""
import importlib.machinery, importlib.util, json, os, subprocess, sys, tempfile
here = os.path.dirname(os.path.dirname(os.path.realpath(__file__))); sys.path.insert(0, here)
T = tempfile.mkdtemp(); os.environ.update(AWAY_RT=T, AWAY_RUNDIR=T, AWAY_CFG=f"{T}/c.json")
from aaway import config as C
from aaway.actions import Actions
from aaway.signals import Sampler, GpuClients
ld = importlib.machinery.SourceFileLoader("awaydaemon", f"{here}/away-daemon"); M = importlib.util.module_from_spec(importlib.util.spec_from_loader("awaydaemon", ld)); ld.exec_module(M)
fails = []
def check(n, c):
    print(("ok    " if c else "FALHOU"), n)
    if not c: fails.append(n)

# ---- config: JSON valido com tipos errados nunca levanta
for raw in ('null', '[]', '5', '{"profiles":null}', '{"profiles":{"idle":5}}', '{"thresholds":5}',
            '{"game_deny":"(["}', '{"game_deny":["(", "[", ""]}', '{"enabled":"false"}', '{"cooldown":null}', '{"thresholds":{"heavy_core":0,"light_avg":0}}'):
    open(f"{T}/c.json", "w").write(raw)
    try: cfg = C.load(f"{T}/c.json"); GpuClients(cfg["game_deny"]); ok = True
    except Exception as e: ok = False; print("   ", raw, repr(e))
    check(f"config tolerante: {raw}", ok)
open(f"{T}/c.json", "w").write('{"enabled":"false","thresholds":{"heavy_core":0,"light_avg":0},"game_deny":["(","["]}')
cfg = C.load(f"{T}/c.json")
check("bool como string volta ao padrao", cfg["enabled"] is True)
check("limites de CPU >= 1", cfg["thresholds"]["heavy_core"] >= 1 and cfg["thresholds"]["light_avg"] >= 1)
check("deny invalido vira literal", all(__import__("re").compile(x) for x in cfg["game_deny"]) and len(cfg["game_deny"]) == 2)
open(f"{T}/c.json", "w").write("{{{"); C.load(f"{T}/c.json", log=lambda m: None)
check("JSON quebrado guardado em .bad", os.path.exists(f"{T}/c.json.bad") and not os.path.exists(f"{T}/c.json"))

# ---- choose()
cfgd = C.load(f"{T}/none.json"); base = {"cpu_avg": 0, "cpu_max": 0, "net_kib": 0, "disk_mib": 0}
ch = lambda **k: M.choose({**base, **k}, cfgd, k.pop("g", []) if False else [], [], False)
check("choose: ocioso", ch() == "idle")
check("choose: rede alta sem CPU = transfer", ch(net_kib=9999) == "transfer")
check("choose: rede alta + CPU leve = light (nao fica preso em transfer)", ch(net_kib=9999, cpu_max=20) == "light")
check("choose: CPU pesada", ch(cpu_max=95) == "heavy")
check("choose: stream ganha de tudo", M.choose({**base, "cpu_max": 99}, cfgd, ["g"], ["c"], True) == "stream")
check("choose: jogo ganha de carga", M.choose({**base, "cpu_max": 99}, cfgd, ["g"], [], False) == "game")

# ---- coalescencia de comandos
co = M.coalesce
check("coalesce: enter+leave colados = leave", co(["enter", "leave"]) == "leave" and co(["leave", "enter"]) == "enter")
check("coalesce: emergencia ganha", co(["enter", "emergency", "enter"]) == "emergency")
check("coalesce: lixo e vazio ignorados", co(["", "banana", "\xff"]) == "" and co([]) == "")
check("coalesce: reload so quando nao ha enter/leave", co(["reload"]) == "reload" and co(["reload", "enter"]) == "enter")
check("coalesce: 80 comandos viram 1", co(["enter", "leave"] * 40) == "leave")

# ---- Actions
calls = []
def fake(*a, timeout=15):
    calls.append(a); return subprocess.CompletedProcess(a, 1 if (a[0] == "sudo" or FAIL.get("systemctl") and a[0] == "systemctl") else 0, "", "")
FAIL = {}
act = Actions(runner=fake); calls.clear()
act._root_t = 1e18       # sem sudo: have_root falso
act.apply_profile("idle", {"ppd": "power-saver", "turbo": False, "max_perf": 50, "gpu": "low"})
check("sem regra sudo nada vira 'aplicado'", not any(k in act.applied for k in ("turbo", "maxperf", "gpu")))
prof = {"ppd": "power-saver", "turbo": False, "max_perf": 100, "gpu": "low", "cpu_quota": "100%"}
act.apply_profile("game", prof, ["app-a.scope"]); act.apply_profile("game", prof, ["app-b.scope"])
check("jogo que saiu deixa de ser limitado", act.throttled == {"app-b.scope"})
act.apply_profile("game", prof, [])
check("quota sem jogos libera todos", act.throttled == set())
act.apply_profile("game", prof, ["app-c.scope"]); FAIL["systemctl"] = True; act.unthrottle()
check("falha ao liberar mantem a unidade na lista", act.throttled == {"app-c.scope"})

# ---- perfil de energia trocado por fora e reaplicado
cur = {"v": "power-saver"}; cl = []
def fk(*a, timeout=15):
    cl.append(a)
    if a[0] == "powerprofilesctl" and a[1] == "get": return subprocess.CompletedProcess(a, 0, cur["v"] + "\n", "")
    if a[0] == "powerprofilesctl" and a[1] == "set": cur["v"] = a[2]
    return subprocess.CompletedProcess(a, 0, "", "")
a2 = Actions(runner=fk); a2.ppd_set("power-saver"); n = len(cl); a2.ppd_set("power-saver")
check("ppd: segunda chamada dentro de 30 s nao gasta subprocesso", len(cl) == n)
cur["v"] = "performance"; a2._ppd_chk = 0; a2.ppd_set("power-saver")
check("ppd: troca externa detectada e reaplicada", cur["v"] == "power-saver")

from aaway.signals import GpuClients
check("game_deny sem diferenciar maiusculas: Sunshine (Flatpak) nao e jogo", GpuClients(["sunshine"]).deny.search("app-dev.lizardbyte.app.Sunshine.service") is not None)

# ---- jogo aberto pelo Sunshine (no cgroup dele): so o processo do jogo conta, como pid:N; o Sunshine e outros excluidos nao
P = f"{T}/proc"; os.makedirs(P, exist_ok=True)
def fproc(pid, unit, comm, gfx_ns):
    d = f"{P}/{pid}"; os.makedirs(f"{d}/fdinfo", exist_ok=True)
    open(f"{d}/cgroup", "w").write(f"0::/user.slice/app.slice/{unit}\n"); open(f"{d}/comm", "w").write(comm + "\n")
    open(f"{d}/fdinfo/5", "w").write(f"drm-driver:\tamdgpu\ndrm-client-id:\t{pid}\ndrm-engine-gfx:\t{gfx_ns} ns\n")
SU = "app-dev.lizardbyte.app.Sunshine.service"
ST = "app-steam@autostart.service"
fproc(501, SU, "longshot-game", 0); fproc(502, SU, "sunshine", 0); fproc(503, "app-firefox@x.service", "Isolated Web Co", 0); fproc(504, "away-game-9.scope", "game", 0)
fproc(505, ST, "steamwebhelper", 0); fproc(506, ST, "SteamWorldDig.e", 0)
G = GpuClients(["sunshine", "firefox"], proc=P, uid=os.getuid()); G.scan(); G.t -= 1
fproc(501, SU, "longshot-game", 5 * 10**8); fproc(502, SU, "sunshine", 5 * 10**8); fproc(503, "app-firefox@x.service", "Isolated Web Co", 5 * 10**8); fproc(504, "away-game-9.scope", "game", 5 * 10**8)
fproc(505, ST, "steamwebhelper", 5 * 10**8); fproc(506, ST, "SteamWorldDig.e", 5 * 10**8)
gfx, _ = G.scan()
check("jogo no cgroup do Sunshine/Steam vira pid:N; Sunshine, steamwebhelper e filhos de outro app excluido nao", set(gfx) == {"pid:501", "pid:506", "away-game-9.scope"})
# qualquer launcher e qualquer driver: jogo pelo Konsole conta; gamescope nao; Intel (i915, motor "render") conta; app inteiro excluido nao
P2 = f"{T}/proc2"
def fp2(pid, unit, comm, ns, eng="gfx", drv="amdgpu"):
    d = f"{P2}/{pid}"; os.makedirs(f"{d}/fdinfo", exist_ok=True)
    open(f"{d}/cgroup", "w").write(f"0::/user.slice/user-1000.slice/user@1000.service/app.slice/{unit}\n"); open(f"{d}/comm", "w").write(comm + "\n")
    open(f"{d}/fdinfo/7", "w").write(f"drm-driver:\t{drv}\ndrm-client-id:\t{pid}\ndrm-engine-{eng}:\t{ns} ns\n")
CASES = [(601, "app-org.kde.konsole-12.scope", "Game.x86_64", "gfx", "amdgpu"), (602, "app-gamescope-3.scope", "gamescope-wl", "gfx", "amdgpu"),
         (603, "app-x.scope", "portal2_linux", "render", "i915"), (604, "app-com.anthropic.Claude-1.scope", "disclaimer", "gfx", "amdgpu")]
for pid, u, c, e, dv in CASES: fp2(pid, u, c, 0, e, dv)
G2 = GpuClients(["konsole", "anthropic"], proc=P2, uid=os.getuid()); G2.scan(); G2.t -= 1
for pid, u, c, e, dv in CASES: fp2(pid, u, c, 5 * 10**8, e, dv)
g2, _ = G2.scan()
check("jogo pelo Konsole e GPU Intel contam; gamescope e app excluido inteiro nao", set(g2) == {"pid:601", "pid:603"} and g2["pid:603"] > 40)
from aaway.actions import Actions as A2
calls2 = []
def fr(*a, timeout=15): calls2.append(a); return subprocess.CompletedProcess(a, 0, "", "")
a2 = A2(runner=fr)
MP = str(os.getpid())
check("adopt: pid:N vira away-game-N.scope (StartTransientUnit uma vez so) e guarda o cgroup de origem", a2.adopt(f"pid:{MP}") == f"away-game-{MP}.scope" and a2.adopt(f"pid:{MP}") == f"away-game-{MP}.scope" and sum(1 for c in calls2 if "StartTransientUnit" in c) == 1 and a2.orig_cg[MP].startswith("/"))
check("adopt: unidade normal passa direto", a2.adopt("app-x.scope") == "app-x.scope")
a3 = A2(runner=lambda *a, timeout=15: subprocess.CompletedProcess(a, 1, "", "nao"))
check("adopt: systemd recusou -> None (tenta de novo depois)", a3.adopt("pid:7") is None)

# ---- volta EXATA: cota/peso de antes devolvidos (nao "vazio"), foto em disco sobrevive a queda, jogo volta ao cgroup de origem
import aaway.actions as AM2
check("usec_pct: 1s=100%, 500ms=50%, 2.5s=250%, infinity=sem limite", [AM2.usec_pct(x) for x in ("1s", "500ms", "2.5s", "infinity")] == ["100%", "50%", "250%", ""])
SF = f"{T}/before.json"; PR = {"u.scope": ("500ms", "50")}; SP = []
def fr2(*a, timeout=15):
    if a[:3] == ("systemctl", "--user", "show") and "ControlGroup" in a: return subprocess.CompletedProcess(a, 0, f"/{a[-1]}\n", "")
    if a[:3] == ("systemctl", "--user", "show"): q, w = PR[a[-1]]; return subprocess.CompletedProcess(a, 0, f"CPUQuotaPerSecUSec={q}\nCPUWeight={w}\n", "")
    if a[:3] == ("systemctl", "--user", "set-property"):
        SP.append(a[4:]); kv = dict(x.split("=", 1) for x in a[5:])
        PR[a[4]] = ({"": "infinity", "50%": "500ms", "100%": "1s"}.get(kv["CPUQuota"], "?"), kv["CPUWeight"] or "[not set]"); return subprocess.CompletedProcess(a, 0, "", "")
    return subprocess.CompletedProcess(a, 0, "", "")
x = AM2.Actions(runner=fr2, state_file=SF); x.throttle("u.scope", "100%")
check("throttle grava a foto de antes no disco antes de mexer", json.load(open(SF))["prev"]["u.scope"][:2] == ["50%", "50"])
y = AM2.Actions(runner=fr2, state_file=SF)       # daemon caiu e voltou: foto lida do disco
check("foto sobrevive a queda: unidade segue marcada para devolver", y.throttled == {"u.scope"})
y.unthrottle(); check("volta devolve EXATAMENTE a cota/peso de antes (50%, 50), nao o padrao", SP[-1] == ("u.scope", "CPUQuota=50%", "CPUWeight=50") and PR["u.scope"] == ("500ms", "50"))
check("tudo devolvido: foto apagada", not os.path.exists(SF) and not y.throttled)
CG = f"{T}/cgx"; os.makedirs(f"{CG}/orig.service", exist_ok=True); open(f"{CG}/orig.service/cgroup.procs", "w").write("")
AM2.CGROOT = f"{T}/cgx"; z = AM2.Actions(runner=fr2, state_file=SF); me = str(os.getpid())
os.makedirs(f"{CG}/away-game-{me}.scope", exist_ok=True); open(f"{CG}/away-game-{me}.scope/cgroup.procs", "w").write(f"{me}\n{os.getppid()}\n")
MOVED = []; real_open = open
class Rec:
    def __init__(s, path): s.path = path
    def __enter__(s): return s
    def __exit__(s, *e): return False
    def write(s, v): MOVED.append((s.path, v))
import builtins
builtins.open = lambda f, m="r", *a, **k: Rec(f) if m == "w" and str(f).endswith("orig.service/cgroup.procs") else real_open(f, m, *a, **k)
try: z.orig_cg[me] = "/orig.service"; z.release()
finally: builtins.open = real_open
check("release devolve TODOS os processos do jogo (principal e filho) ao cgroup de origem", [v for _, v in MOVED] == [me, str(os.getppid())] and not z.orig_cg)
z.orig_cg["999999999"] = "/orig.service"; z.release(); check("release: jogo que fechou e esquecido", not z.orig_cg)
AM2.CGROOT = "/sys/fs/cgroup"
w2 = AM2.Actions(runner=fr2, state_file=SF); w2.throttled.add("v.scope"); w2.orig_cg["1"] = "/a"
check("verify lista o que nao voltou", len(w2.verify("")) == 2)

# ---- RGB no Away (OpenRGB): so com rgb_profile; apagar e acender em ordem
d = M.Daemon(); calls = []; real_popen = M.subprocess.Popen
class FakeP:
    def __init__(s, a, **k): calls.append(a[2:])
    def poll(s): return 0
M.subprocess.Popen = FakeP
try:
    d.cfg["rgb_profile"] = ""; d.rgb(False); check("rgb: sem perfil nao mexe no RGB", calls == [])
    d.cfg["rgb_profile"] = "normal"; d.rgb(False); d.rgb(True)
    check("rgb: apaga com direct 000000 e volta com -p perfil", calls == [["-m", "direct", "-c", "000000"], ["-p", "normal"]])
finally: M.subprocess.Popen = real_popen
check("rgb_profile invalido (comeca com -) vira vazio", C.sanitize(C._merge(C.DEFAULTS, {"rgb_profile": "--server"}))["rgb_profile"] == "")
check("rgb_profile normal aceito", C.sanitize(C._merge(C.DEFAULTS, {"rgb_profile": "Meu perfil"}))["rgb_profile"] == "Meu perfil")

# ---- inibicoes (como o suspender original, a auto-entrada respeita apps que pedem tela acordada)
d = M.Daemon(); real_run = subprocess.run
def busctl(items, rc=0):
    return lambda *a, **k: subprocess.CompletedProcess(a, rc, json.dumps({"type": "aas", "data": [items]}), "")
try:
    M.subprocess.run = busctl([["/usr/bin/claude-desktop", "Electron"]]); d._it = 0
    check("inibicao so do claude: ignorada (padrao)", d.inhibited() is False)
    M.subprocess.run = busctl([["/usr/bin/vlc", "Playing video"]]); d._it = 0
    check("video tocando: inibe a auto-entrada", d.inhibited() is True)
    M.subprocess.run = busctl([["/usr/bin/vlc", "Playing video"]]); d.cfg["respect_inhibitions"] = False; d._it = 0
    check("respect_inhibitions=false desliga a checagem", d.inhibited() is False)
    d.cfg["respect_inhibitions"] = True; M.subprocess.run = busctl([], rc=1); d._it = 0
    check("busctl falhando nao bloqueia", d.inhibited() is False)
finally: M.subprocess.run = real_run

# ---- limitador de fps (cgroup.freeze falso: arquivos comuns)
import time as _t
from aaway.limiter import Limiter
CG = tempfile.mkdtemp(); fa, fb = f"{CG}/a.freeze", f"{CG}/b.freeze"
for f in (fa, fb): open(f, "w").write("0")
seen = {"1": 0, "0": 0}; L = Limiter(lambda m: None, f"{CG}/state.json"); L.set([fa], 0.5)
end = _t.time() + 0.6
while _t.time() < end: seen[open(fa).read() or "0"] += 1; _t.sleep(0.004)
check("limiter alterna congelar/descongelar", seen["1"] > 20 and seen["0"] > 20)
check("estado em disco enquanto limita", os.path.exists(f"{CG}/state.json"))
L.clear(); check("clear descongela e apaga o estado", open(fa).read() == "0" and not os.path.exists(f"{CG}/state.json"))
open(fb, "w").write("1"); json.dump([fb], open(f"{CG}/state.json", "w")); L2 = Limiter(lambda m: None, f"{CG}/state.json"); L2.thaw_leftover()
check("apos queda: thaw_leftover descongela o que ficou", open(fb).read() == "0")
fa = f"{CG}/sumiu/a.freeze"; L3 = Limiter(lambda m: None); L3.set([fa, fb], 0.5); _t.sleep(0.4)
check("cgroup que sumiu nao derruba nem trava o limitador", L3._t.is_alive() and fa not in L3.paths); L3.clear()
check("duty fora da faixa e corrigido", C.sanitize(C._merge(C.DEFAULTS, {"profiles": {"game": {"duty": 99}}}))["profiles"]["game"]["duty"] == 1.0)

# ---- cgfreeze: falha momentanea nao fica no cache
okr = {"v": False}
def fcg(*a, timeout=15): return subprocess.CompletedProcess(a, 0 if okr["v"] else 1, "/user.slice/app-x.scope\n" if okr["v"] else "", "")
ac = Actions(runner=fcg)
check("cgfreeze: falha devolve None", ac.cgfreeze("x.scope") is None)
okr["v"] = True
check("cgfreeze: tenta de novo e acha depois da falha", (ac.cgfreeze("x.scope") or "").endswith("/user.slice/app-x.scope/cgroup.freeze"))

# ---- jogo dentro do gamescope: limita fps pelo gamescopectl (sem congelar); o outro jogo continua no congelamento ciclico
import shutil
GS = tempfile.mkdtemp(); gp = subprocess.Popen(["sleep", "30"], env={**os.environ, "GAMESCOPE_WAYLAND_DISPLAY": "gamescope-7"}); np_ = subprocess.Popen(["sleep", "30"])
for u, pid in (("gs.scope", gp.pid), ("nat.scope", np_.pid)): os.makedirs(f"{GS}/{u}"); open(f"{GS}/{u}/cgroup.procs", "w").write(f"{pid}\n"); open(f"{GS}/{u}/cgroup.freeze", "w").write("0")
gcl = []
def fgs(*a, timeout=15):
    gcl.append(a)
    if a[:2] == ("systemctl", "--user") and "ControlGroup" in a: return subprocess.CompletedProcess(a, 0, "/" + a[-1] + "\n", "")
    return subprocess.CompletedProcess(a, 0, "", "")
import aaway.actions as AM; AM.CGROOT = GS
ag = Actions(runner=fgs); ag.limiter.set = lambda paths, duty: gcl.append(("LIMITER", tuple(paths)))
check("gamescope: acha o socket do jogo", ag.gamescope_display("gs.scope") == "gamescope-7" and ag.gamescope_display("nat.scope") == "")
prof = {"ppd": "power-saver", "duty": 0.35}
ag.apply_profile("game", prof, ["gs.scope", "nat.scope"])
check("gamescope: fps 15 via gamescopectl", ("env", "GAMESCOPE_WAYLAND_DISPLAY=gamescope-7", "gamescopectl", "debug_set_fps_limit", "15") in gcl)
check("gamescope: so o jogo fora do gamescope vai para o congelamento", ("LIMITER", (f"{GS}/nat.scope/cgroup.freeze",)) in gcl)
n = len(gcl); ag.apply_profile("game", prof, ["gs.scope", "nat.scope"]); check("gamescope: nao repete o comando a cada tick", not any("gamescopectl" in c for c in gcl[n:]))
ag.restore("performance"); check("gamescope: ao sair do Away volta o fps livre (0)", ("env", "GAMESCOPE_WAYLAND_DISPLAY=gamescope-7", "gamescopectl", "debug_set_fps_limit", "0") in gcl and not ag.gs_limited)
# gamescopectl falha (versao antiga): esse jogo cai no congelamento em vez de ficar sem limite
def fgs_bad(*a, timeout=15):
    if a and a[0] == "env": gcl.append(a); return subprocess.CompletedProcess(a, 1, "", "comando desconhecido")
    return fgs(*a, timeout=timeout)
ab = Actions(runner=fgs_bad); ab.limiter.set = lambda paths, duty: gcl.append(("LIMITER", tuple(sorted(paths)))); gcl.clear()
ab.apply_profile("game", prof, ["gs.scope", "nat.scope"])
check("gamescope: gamescopectl falhou -> os dois jogos no congelamento", ("LIMITER", tuple(sorted((f"{GS}/gs.scope/cgroup.freeze", f"{GS}/nat.scope/cgroup.freeze")))) in gcl)
gp.kill(); np_.kill(); shutil.rmtree(GS); AM.CGROOT = "/sys/fs/cgroup"

# ---- WAYLAND_DISPLAY ausente (daemon subiu antes do Plasma) ou velho (KWin reiniciou): recupera
import aaway.screen as SM
RT = tempfile.mkdtemp(); open(f"{RT}/wayland-1", "w").close(); open(f"{RT}/wayland-1.lock", "w").close()
_old = {k: os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "DISPLAY")}
os.environ["XDG_RUNTIME_DIR"] = RT; os.environ.pop("WAYLAND_DISPLAY", None); os.environ.pop("DISPLAY", None)
SM.session_env(show=lambda: "DISPLAY=:0\nWAYLAND_DISPLAY=wayland-1\n"); check("session_env: pega do systemd --user", os.environ.get("WAYLAND_DISPLAY") == "wayland-1" and os.environ.get("DISPLAY") == ":0")
os.environ["WAYLAND_DISPLAY"] = "wayland-0"; SM.session_env(show=lambda: ""); check("session_env: socket velho troca pelo existente (sem .lock)", os.environ["WAYLAND_DISPLAY"] == "wayland-1")
for k, v in _old.items():
    if v is None: os.environ.pop(k, None)
    else: os.environ[k] = v

# ---- Sampler com /proc estranho
P = tempfile.mkdtemp(); os.makedirs(f"{P}/net")
open(f"{P}/stat", "w").write("cpu  1 2 3 4 5 6 7 8\ncpu0 1 2\ncpu1 a b c d e f g h\ncpu2 10 0 10 100 0 0 0 0\n")
open(f"{P}/net/dev", "w").write("h1\nh2\nlo: 5 0 0 0 0 0 0 0 5\nsemdoispontos 1 2 3\neth0: 1 2\nbr0: 100 0 0 0 0 0 0 0 100\nenp3s0: 10 0 0 0 0 0 0 0 20\n")
open(f"{P}/diskstats", "w").write("8 0 sda 1 2 3\n")
try: s = Sampler(proc=P, drm=f"{P}/nodrm"); s.sample(); ok = True
except Exception as e: ok = False; print("   ", repr(e))
check("Sampler tolera linhas malformadas", ok)
check("rede ignora bridge/lo e conta so a NIC real", s._net() == 30)
print("\nFALHAS:", fails or "nenhuma"); sys.exit(1 if fails else 0)
