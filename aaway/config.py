"""Configuracao e perfis do Adaptive Away Mode. Arquivo do usuario: ~/.config/adaptive-away/config.json"""
import copy, json, os, re

CFG_DIR = os.path.expanduser("~/.config/adaptive-away")
CFG_PATH = os.environ.get("AWAY_CFG") or os.path.join(CFG_DIR, "config.json")

# Cada perfil: ppd (power-profiles-daemon), turbo (None = nao mexe), max_perf (% intel_pstate, None = nao mexe),
# gpu ("auto"|"low"|None), cpu_quota (so jogo: limite de CPU da unidade, ex "100%")
PROFILES = {
    "idle":        {"name": "Repouso",            "icon": "weather-clear-night-symbolic",   "ppd": "power-saver", "turbo": False, "max_perf": 50,  "gpu": "low",  "cpu_quota": None,
                    "desc": "Nada relevante rodando. Consumo mínimo, rede sempre ativa."},
    "transfer":    {"name": "Transferência",      "icon": "folder-download-symbolic", "ppd": "power-saver", "turbo": False, "max_perf": 60,  "gpu": "low",  "cpu_quota": None,
                    "desc": "Downloads, sincronização ou backup: rede ocupada, CPU quase parada."},
    "light":       {"name": "Tarefas leves",      "icon": "utilities-terminal-symbolic",            "ppd": "power-saver", "turbo": False, "max_perf": 70,  "gpu": "low",  "cpu_quota": None,
                    "desc": "Scripts, serviços e agentes pequenos."},
    "moderate":    {"name": "Trabalho moderado",  "icon": "applications-engineering-symbolic", "ppd": "balanced",    "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None,
                    "desc": "Compilações e vários agentes ao mesmo tempo."},
    "heavy":       {"name": "Computação pesada",  "icon": "speedometer-symbolic", "ppd": "performance", "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None,
                    "desc": "Carga alta na CPU: libera toda a potência."},
    "gpu_compute": {"name": "IA / GPU",           "icon": "applications-science-symbolic",  "ppd": "performance", "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None,
                    "desc": "Inferência ou computação na GPU (não é jogo)."},
    "game":        {"name": "Jogo limitado",      "icon": "applications-games-symbolic",          "ppd": "power-saver", "turbo": False, "max_perf": 100, "gpu": "low",  "cpu_quota": "100%", "duty": 0.35,
                    "desc": "Jogo aberto sem ninguém jogando: roda devagar (cerca de 15 a 30 fps)."},
    "stream":      {"name": "Sunshine (stream)",  "icon": "computer-symbolic",         "ppd": "performance", "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None,
                    "desc": "Alguém está transmitindo pelo Moonlight: desempenho total."},
    "safe":        {"name": "Seguro",             "icon": "security-high-symbolic",         "ppd": "balanced",    "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None,
                    "desc": "Perfil de emergência: tudo no padrão."},
}
# ordem de "potencia" dos perfis por carga (o daemon sobe rapido e desce com cooldown)
LOAD_ORDER = ["idle", "transfer", "light", "moderate", "heavy"]

DEFAULTS = {
    "version": 1,
    "enabled": True,
    "auto_enter_minutes": 0,         # 0 = nunca entra sozinho por ociosidade (precisa do helper de input)
    "enter_delay": 20,               # s com a tela apagada POR FORA antes de entrar em Away
    "cooldown": 30,                  # s de carga menor antes de baixar de perfil
    "screen_off_method": "dpms",     # "dpms" | "disable-output" (precisa do monitor virtual)
    "wake_only_physical": True,      # sai do Away so por teclado/mouse/controle fisico (precisa do helper)
    "wake_grace": 10.0,              # s ignorados logo apos entrar (o clique em Suspender e a mao no mouse nao podem acordar)
    "sunshine_wake": True,           # Away: cliente Moonlight conectando acende o monitor ANTES do Sunshine testar a captura
    "sunshine_idle": 60.0,           # s esperando o stream comecar depois de acender a tela; sem stream, volta ao Away
    "sunshine_end": 5.0,             # s depois que o stream termina para apagar a tela (volta ao Away)
    "respect_inhibitions": True,     # auto-entrada espera apps que inibem a ociosidade (video tocando, etc.)
    "inhibit_ignore": ["claude"],    # apps (regex no caminho/motivo) cuja inibicao e ignorada
    "power_meter_url": "",           # tomada inteligente com medicao (Tasmota: http://IP/cm?cmnd=Status%208, Shelly: http://IP/rpc/Switch.GetStatus?id=0); vazio = so estimativa
    "power_model": {"other_w": 26.0, "psu_efficiency": 0.85},   # estimativa de tomada: resto do PC (placa, SSDs, ventoinhas, USB) e eficiencia da fonte
    "timer_slack": True,             # Away: timers dos processos do usuario com folga de 50 ms (acordadas se juntam; precisa da regra sudo)
    "aspm_in_away": False,           # Away: PCIe ASPM powersave (economiza ~1-3 W; em algumas placas trava a GPU: teste antes)
    "root_tweaks": True,             # SATA ALPM + runtime PM do PCI ao entrar (precisa da regra sudo)
    "virtual_monitor": {"connector": "HDMI-A-2", "mode": "1920x1080@60"},
    "thresholds": {
        "heavy_core": 80, "heavy_avg": 50, "moderate_core": 40, "moderate_avg": 15,
        "light_core": 15, "light_avg": 3, "net_kib": 512, "disk_mib": 5,
        "game_gpu": 5, "compute_gpu": 10,
    },
    "game_deny": ["plasma", "kwin", "sunshine", "anthropic", "konsole", "firefox", "chrom", "brave", "vivaldi", "mpv", "vlc"],
    "profiles": PROFILES,
}

def _merge(base, over):
    out = copy.deepcopy(base)
    if not isinstance(over, dict): return out
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k != "profiles":
            out[k] = _merge(out[k], v)
        elif k == "profiles" and isinstance(v, dict):
            for pid, p in v.items():
                if isinstance(p, dict): out["profiles"][pid] = {**out["profiles"].get(pid, {}), **p}
        elif k in base and isinstance(base[k], dict): continue      # tipo errado (ex.: thresholds: 5): mantem o padrao
        else:
            out[k] = v
    return out

def _num(v, default, lo=None, hi=None):
    try: v = float(v)
    except (TypeError, ValueError): return default
    if lo is not None: v = max(lo, v)
    if hi is not None: v = min(hi, v)
    return v

def _rx(x):
    """Regex valida (sem aviso de 'conjunto aninhado' etc.) ou o texto literal escapado."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try: re.compile(x); return x
        except (re.error, Warning): return re.escape(x)
def sanitize(cfg):
    """Valor invalido em config.json nunca derruba o daemon: volta ao padrao daquele campo."""
    cfg["profiles"] = {k: v for k, v in cfg["profiles"].items() if k in PROFILES}      # id desconhecido (so poderia faltar campo) e descartado
    for pid, p in cfg["profiles"].items():
        d = PROFILES.get(pid, {})
        if p.get("ppd") not in ("power-saver", "balanced", "performance"): p["ppd"] = d.get("ppd", "balanced")
        if p.get("duty") is not None: p["duty"] = _num(p["duty"], d.get("duty", 1.0), 0.05, 1.0)
        if p.get("max_perf") is not None: p["max_perf"] = int(_num(p["max_perf"], 100, 20, 100))
        if p.get("gpu") not in (None, "low", "auto"): p["gpu"] = None
        if not (p.get("turbo") is None or isinstance(p.get("turbo"), bool)): p["turbo"] = None
        if p.get("cpu_quota") and not re.fullmatch(r"\d{1,4}%", str(p["cpu_quota"])): p["cpu_quota"] = "100%"
    D = DEFAULTS
    for k, lo, hi in (("auto_enter_minutes", 0, 1440), ("enter_delay", 1, 3600), ("cooldown", 1, 3600), ("wake_grace", 0, 30), ("sunshine_idle", 10, 3600), ("sunshine_end", 1, 600)):
        cfg[k] = _num(cfg.get(k), D[k], lo, hi)
    for k, dv in D["thresholds"].items():
        cpu = k.endswith(("_core", "_avg")); cfg["thresholds"][k] = _num(cfg["thresholds"].get(k), dv, 1 if cpu or k.endswith("_gpu") else 0, 100 if cpu or k.endswith("_gpu") else 1e7)
    cfg["thresholds"] = {k: cfg["thresholds"][k] for k in D["thresholds"]}      # chaves desconhecidas saem
    th = cfg["thresholds"]
    for a, b in (("heavy", "moderate"), ("moderate", "light")):       # ordem coerente: pesado > moderado > leve
        for m in ("core", "avg"):
            if th[f"{a}_{m}"] <= th[f"{b}_{m}"]: th[f"{a}_{m}"] = D["thresholds"][f"{a}_{m}"]; th[f"{b}_{m}"] = D["thresholds"][f"{b}_{m}"]
    for k in ("enabled", "wake_only_physical", "root_tweaks", "respect_inhibitions", "sunshine_wake", "timer_slack", "aspm_in_away"):
        if not isinstance(cfg.get(k), bool): cfg[k] = D[k]
    if not (isinstance(cfg.get("power_meter_url"), str) and re.fullmatch(r"https?://[^\s]{1,300}", cfg["power_meter_url"])): cfg["power_meter_url"] = ""
    if cfg.get("screen_off_method") not in ("dpms", "disable-output"): cfg["screen_off_method"] = "dpms"
    vm = cfg["virtual_monitor"]
    if not re.fullmatch(r"[A-Za-z0-9-]+", str(vm.get("connector", ""))): vm["connector"] = D["virtual_monitor"]["connector"]
    if not re.fullmatch(r"\d+x\d+(@\d+)?", str(vm.get("mode", ""))): vm["mode"] = D["virtual_monitor"]["mode"]
    if not isinstance(cfg.get("game_deny"), list): cfg["game_deny"] = list(D["game_deny"])
    ok = []
    for x in cfg["game_deny"]:
        x = str(x).strip()
        x = _rx(x)       # regex invalida vira texto literal
        if x: ok.append(x)
    cfg["game_deny"] = ok
    if not isinstance(cfg.get("inhibit_ignore"), list): cfg["inhibit_ignore"] = list(D["inhibit_ignore"])
    ig = []
    for x in cfg["inhibit_ignore"]:
        x = str(x).strip()
        x = _rx(x)
        if x: ig.append(x)
    cfg["inhibit_ignore"] = ig
    return cfg

def load(path=CFG_PATH, log=None):
    """Nunca levanta: arquivo ausente/ilegivel/estranho => padrao. JSON quebrado e guardado em .bad para nao ser sobrescrito sem aviso."""
    try:
        with open(path) as f: raw = json.load(f)
    except OSError: return copy.deepcopy(DEFAULTS)
    except ValueError:
        try: os.replace(path, path + ".bad")
        except OSError: pass
        if log: log(f"config.json invalido: guardado em {path}.bad; usando padrao")
        return copy.deepcopy(DEFAULTS)
    try: return sanitize(_merge(DEFAULTS, raw))
    except Exception as e:
        if log: log(f"config.json com valores inesperados ({e!r}); usando padrao")
        return copy.deepcopy(DEFAULTS)

def save(cfg, path=CFG_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w") as f: json.dump(cfg, f, indent=2, ensure_ascii=False); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)   # troca atomica: o daemon nunca le arquivo pela metade

def mtime(path=CFG_PATH):
    try: return os.stat(path).st_mtime
    except OSError: return 0.0
