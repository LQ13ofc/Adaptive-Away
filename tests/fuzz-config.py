#!/usr/bin/env python3
"""Fuzz do config.json: valores aleatorios de qualquer tipo nunca podem derrubar load() nem gerar config invalida."""
import json, os, random, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from aaway import config as C
T = tempfile.mkdtemp(); os.environ["AWAY_CFG"] = f"{T}/c.json"
import importlib; importlib.reload(C)
random.seed(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
def junk(depth=0):
    r = random.random()
    if r < .12: return None
    if r < .22: return random.choice([True, False])
    if r < .40: return random.choice([0, 1, -1, 99, 1e9, -1e9, 0.5, float("inf") if False else 1e308, 2**70])
    if r < .58: return random.choice(["", "x", "100%", "0%", "[", "(", "performance", "\x00", "a" * 300, "1e9", "-5"])
    if r < .75 and depth < 3: return [junk(depth + 1) for _ in range(random.randint(0, 3))]
    if depth < 3: return {random.choice(["a", "enabled", "profiles", "game", "thresholds", "cpu_quota", "duty"]): junk(depth + 1) for _ in range(random.randint(0, 3))}
    return 1
keys = list(C.DEFAULTS) + ["profiles", "junk"]; bad = 0
for i in range(3000):
    cfg = {k: junk() for k in random.sample(keys, random.randint(1, len(keys)))}
    if random.random() < .5 and isinstance(cfg.get("profiles"), dict):
        for pid in list(cfg["profiles"])[:3]: cfg["profiles"][pid] = junk()
    try: json.dump(cfg, open(os.environ["AWAY_CFG"], "w"))
    except (TypeError, ValueError): continue
    try:
        c = C.load(log=lambda m: None)
        assert isinstance(c["thresholds"], dict) and isinstance(c["profiles"], dict)
        for k in ("auto_enter_minutes", "enter_delay", "cooldown", "wake_grace", "sunshine_idle"): assert isinstance(c[k], (int, float)) and not isinstance(c[k], bool), k
        for k in ("enabled", "wake_only_physical", "root_tweaks", "respect_inhibitions", "sunshine_wake"): assert isinstance(c[k], bool), (k, c[k])
        for pid, p in c["profiles"].items():
            assert p.get("ppd") in ("power-saver", "balanced", "performance"), (pid, p.get("ppd"))
            if p.get("duty") is not None: assert 0.05 <= p["duty"] <= 1.0, (pid, p["duty"])
            assert 20 <= p["max_perf"] <= 100, (pid, p["max_perf"])
            assert not p.get("cpu_quota") or str(p["cpu_quota"]).endswith("%"), (pid, p["cpu_quota"])
        for k, v in c["thresholds"].items(): assert isinstance(v, (int, float)) and v >= 0, k
    except Exception as e:
        bad += 1; print("FALHOU caso", i, repr(e)[:160], json.dumps(cfg)[:200])
        if bad > 5: break
print("FALHAS:", bad if bad else "nenhuma"); sys.exit(1 if bad else 0)
