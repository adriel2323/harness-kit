#!/usr/bin/env python3
"""Fusiona el .claude/settings.json del kit con el del proyecto (install.sh --update).

Uso: merge_settings.py PROYECTO KIT_GENERADO > SALIDA

- Hooks: los del kit (los que mencionan harness-kit/, tools/ o init.sh) se reemplazan por los nuevos;
  los propios del proyecto se conservan. Si el proyecto protegía los suyos con `[ -x …`/`[ -f …`
  (arnés local-only con settings versionado), los nuevos se protegen igual.
- Permisos: unión; primero los del proyecto (ninguna denegación se pierde), después lo nuevo del kit.
- Claves propias (enabledMcpjsonServers, comentarios…) se conservan; lo del proyecto manda.
"""
import json
import re
import sys

_KIT_CMD = re.compile(r"harness-kit/|(^|[\s;&|])(bash\s+)?(\./)?(tools/|init\.sh)")
_GUARD = re.compile(r"^\s*\[\s+-[xf]\s")
_SCRIPT = re.compile(r"((?:\S+/)?(?:tools/[\w.-]+|init\.sh))")


def _es_del_kit(cmd):
    return bool(_KIT_CMD.search(cmd))


def _proteger(cmd):
    if _GUARD.match(cmd):
        return cmd
    m = _SCRIPT.search(cmd)
    return f"[ -f {m.group(1)} ] || exit 0; {cmd}" if m else cmd


def _hooks(proyecto, kit):
    viejos = proyecto.get("hooks", {})
    protegia = any(_GUARD.match(h.get("command", "")) for ev in viejos.values() for m in ev
                   for h in m.get("hooks", []) if _es_del_kit(h.get("command", "")))
    out = {}
    for ev, matchers in kit.get("hooks", {}).items():
        out[ev] = []
        for m in matchers:
            m = json.loads(json.dumps(m))
            for h in m.get("hooks", []):
                if protegia and "command" in h:
                    h["command"] = _proteger(h["command"])
            out[ev].append(m)
    for ev, matchers in viejos.items():
        for m in matchers:
            propios = [h for h in m.get("hooks", []) if not _es_del_kit(h.get("command", ""))]
            if not propios:
                continue
            nuevo = dict(m, hooks=propios)
            if nuevo not in out.setdefault(ev, []):
                out[ev].append(nuevo)
    return out


def _permisos(proyecto, kit):
    pp, pk = proyecto.get("permissions", {}), kit.get("permissions", {})
    out = dict(pk)
    out.update(pp)
    for k, v in pk.items():
        if isinstance(v, list):
            base = list(pp.get(k, []))
            out[k] = base + [x for x in v if x not in base]
    return out


def merge(proyecto, kit):
    out = dict(kit)
    out.update(proyecto)
    out["hooks"] = _hooks(proyecto, kit)
    out["permissions"] = _permisos(proyecto, kit)
    return out


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        proyecto = json.load(f)
    with open(sys.argv[2], encoding="utf-8") as f:
        kit = json.load(f)
    json.dump(merge(proyecto, kit), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
