"""Configuracao e perfis do Adaptive Away Mode. Arquivo do usuario: ~/.config/adaptive-away/config.json"""
import copy, json, os, re

CFG_DIR = os.path.expanduser("~/.config/adaptive-away")
CFG_PATH = os.environ.get("AWAY_CFG") or os.path.join(CFG_DIR, "config.json")

# Cada perfil: ppd (power-profiles-daemon), turbo (None = nao mexe), max_perf (% intel_pstate, None = nao mexe),
# gpu ("auto"|"low"|None), cpu_quota (so jogo: limite de CPU da unidade, ex "100%"), duty (so jogo: fracao do tempo rodando)
PROFILES = {
    # sem teto de CPU fora do jogo: o processador sobe sob demanda e desce sozinho (EPP + C-states); teto/turbo off deixava downloads lentos
    "idle":        {"name": "Repouso",   "ppd": "power-saver", "turbo": True,  "max_perf": 100, "gpu": "low",  "cpu_quota": None},
    "transfer":    {"name": "Transferência", "ppd": "balanced", "turbo": True, "max_perf": 100, "gpu": "low",  "cpu_quota": None},
    "light":       {"name": "Tarefas leves",            "ppd": "power-saver", "turbo": True,  "max_perf": 100, "gpu": "low",  "cpu_quota": None},
    "moderate":    {"name": "Trabalho moderado", "ppd": "balanced",    "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None},
    "heavy":       {"name": "Computação pesada", "ppd": "performance", "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None},
    "gpu_compute": {"name": "IA / GPU",  "ppd": "performance", "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None},
    "game":        {"name": "Jogo limitado",          "ppd": "power-saver", "turbo": False, "max_perf": 100, "gpu": "low",  "cpu_quota": "100%", "duty": 0.35},
    "stream":      {"name": "Sunshine (stream)",         "ppd": "performance", "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None},
    "safe":        {"name": "Seguro",         "ppd": "balanced",    "turbo": True,  "max_perf": 100, "gpu": "auto", "cpu_quota": None},
}
# ordem de "potencia" dos perfis por carga (o daemon sobe rapido e desce com cooldown)
LOAD_ORDER = ["idle", "transfer", "light", "moderate", "heavy"]

DEFAULTS = {
    "enabled": True,
    "auto_enter_minutes": 0,         # 0 = nunca entra sozinho por ociosidade (precisa do helper de input)
    "enter_delay": 20,               # s com a tela apagada POR FORA antes de entrar em Away
    "cooldown": 30,                  # s de carga menor antes de baixar de perfil
    "wake_only_physical": True,      # sai do Away so por teclado/mouse/controle fisico (precisa do helper)
    "min_away": 5.0,                 # s minimos em Away: sair, Moonlight e stream esperam (pedido guardado, nao perdido); emergencia nao espera
    "min_normal": 5.0,               # s minimos fora do Away antes de entrar de novo (pedido guardado)
    "wake_grace": 10.0,              # s ignorados logo apos entrar (o clique em Suspender e a mao no mouse nao podem acordar)
    "sunshine_wake": True,           # Away: cliente Moonlight conectando acende o monitor ANTES do Sunshine testar a captura
    "sunshine_idle": 60.0,           # s com a tela acesa pelo Moonlight aberto, sem stream, antes de voltar ao Away
    "sunshine_end": 30.0,            # s depois que o stream termina para apagar a tela (volta ao Away); curto demais apaga na reconexao do Moonlight (resume nao roda o prep-cmd) e trava a captura
    "respect_inhibitions": True,     # auto-entrada espera apps que inibem a ociosidade (video tocando, etc.)
    "inhibit_ignore": ["claude"],    # apps (regex no caminho/motivo) cuja inibicao e ignorada
    "power_meter_url": "",           # tomada inteligente com medicao (Tasmota: http://IP/cm?cmnd=Status%208, Shelly: http://IP/rpc/Switch.GetStatus?id=0); vazio = so estimativa
    "power_model": {"other_w": 26.0, "psu_efficiency": 0.85},   # estimativa de tomada: resto do PC (placa, SSDs, ventoinhas, USB) e eficiencia da fonte
    "timer_slack": True,             # Away: timers dos processos do usuario com folga de 50 ms (acordadas se juntam; precisa da regra sudo)
    "aspm_in_away": False,           # Away: PCIe ASPM powersave (economiza ~1-3 W; em algumas placas trava a GPU: teste antes)
    "cool_cmd": "",                  # Away: comando de refrigeracao; recebe 'quiet' no Repouso e nada ao voltar (ex.: ~/.local/bin/aio-cool). Vazio = nao mexe
    "rgb_profile": "",               # Away: RGB apagado (OpenRGB); ao sair carrega este perfil salvo no OpenRGB. Vazio = nao mexe no RGB
    "root_tweaks": True,             # SATA ALPM + runtime PM do PCI ao entrar (precisa da regra sudo)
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
    for k, lo, hi in (("auto_enter_minutes", 0, 1440), ("enter_delay", 1, 3600), ("cooldown", 1, 3600), ("wake_grace", 0, 30), ("min_away", 0, 60), ("min_normal", 0, 60), ("sunshine_idle", 10, 3600), ("sunshine_end", 1, 600)):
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
    if not (isinstance(cfg.get("cool_cmd"), str) and (not cfg["cool_cmd"] or (os.path.isabs(cfg["cool_cmd"]) and os.access(cfg["cool_cmd"], os.X_OK)))): cfg["cool_cmd"] = ""
    if not (isinstance(cfg.get("rgb_profile"), str) and re.fullmatch(r"|[\w][\w .-]{0,63}", cfg["rgb_profile"])): cfg["rgb_profile"] = ""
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

def mtime(path=CFG_PATH):
    try: return os.stat(path).st_mtime
    except OSError: return 0.0
