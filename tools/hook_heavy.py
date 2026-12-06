#!/usr/bin/env python3
"""Hook PreToolUse (Bash): impide mutacion directa y comandos pesados en segundo plano.

Falla abierto: cualquier error interno => exit 0. Ver docs/recursos-agentes.md.
Entrada (stdin): {"tool_name":"Bash","tool_input":{"command":...},"cwd":...,"session_id":...}
Salida: exit 2 + stderr (bloqueo) | exit 0 + JSON additionalContext (aviso) | exit 0.
"""
import json
import os
import re
import sys
import time

SHELLS = ("bash", "sh", "zsh", "dash")
EXEMPT_SCRIPTS = {"run-mutation.sh", "stryker-runner.sh", "gremlins-runner.sh", "run-tests.sh", "stop-hook.sh", "run-opencode.sh", "heavy.sh", "hook-heavy.sh"}
READERS = {"cat", "grep", "egrep", "rg", "echo", "printf", "ls", "less", "more", "head", "tail",
           "vim", "vi", "nano", "sed", "awk", "wc", "diff", "stat", "file"}
HELP = {"--help", "-h", "--version", "version", "help"}
HEAVY_RE = re.compile(
    r"\bgo test\b|run-mutation|run-tests|init\.sh|\bpytest\b|\bvitest\b|\bjest\b|npm test|npm run test"
    r"|pnpm test|pnpm vitest|mvn test|cargo test|gradle test")
HEREDOC_RE = re.compile(r"(?<!<)<<-?\s*(['\"]?)([A-Za-z_]\w*)\1")
CMD_C_RE = re.compile(r"""\b(?:bash|sh|zsh)\s+(?:-[a-zA-Z]+\s+)*-[a-zA-Z]*c\s+('[^']*'|"[^"]*")""")
QUOTED_RE = re.compile(r"""'[^']*'|"[^"]*\"""")
WARN_TAGS_RE = re.compile(r"\bgo\s+test\b.*-tags[=\s]+\S*(integracion|integration|e2e)")
WARN_DOCKER_RE = re.compile(r"\bdocker\s+run\b.*postgres")
MAX_SCRIPT = 256 * 1024


def state_dir():
    d = os.environ.get("HARNESS_HEAVY_STATE") or os.path.expanduser("~/.local/state/harness-kit/heavy")
    os.makedirs(d, exist_ok=True)
    return d


def log(fname, **kw):
    try:
        kw = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **kw}
        with open(os.path.join(state_dir(), fname), "a") as f:
            f.write(json.dumps(kw, ensure_ascii=False) + "\n")
    except Exception:
        pass


class R:
    def __init__(self):
        self.block = []   # (kind, what) kind: mut|bg
        self.warn = []
        self.heavy = []


def merge(r, ch, bg, label):
    for kind, what in ch.block:
        r.block.append((kind, what if kind != "mut" or not label else f"{what} en {label}"))
    r.warn += ch.warn
    r.heavy += ch.heavy
    if bg and ch.heavy:
        r.block.append(("bg", f"{label or 'subcomando'} contiene {ch.heavy[0]}"))


def detect_mut(tokens):
    if not tokens:
        return None
    t0 = os.path.basename(tokens[0])
    rest = tokens[1:]
    if re.match(r"python[\d.]*$", t0):
        if rest[:1] == ["-m"] and len(rest) > 1:
            tokens = rest[1:]
            t0, rest = os.path.basename(tokens[0]), tokens[1:]
        else:
            args = [x for x in rest if not x.startswith("-")]
            if args and os.path.basename(args[0]) == "mutate.py" and not HELP & set(rest):
                return "mutate.py"
            return None
    elif t0 in ("npx", "pnpx", "bunx", "pnpm", "yarn"):
        r2 = [x for x in rest if not x.startswith("-")]
        if t0 in ("pnpm", "yarn"):
            if not r2 or r2[0] not in ("dlx", "exec"):
                return None
            r2 = r2[1:]
        if not r2:
            return None
        tokens = r2
        t0, rest = os.path.basename(tokens[0]), tokens[1:]
    if t0 == "mutate.py":
        return None if HELP & set(rest) else "mutate.py"
    if t0 == "gremlins" and rest and rest[0] not in HELP:
        return "gremlins " + rest[0]
    if t0 == "go-mutesting" and not HELP & set(rest):
        return "go-mutesting"
    if t0 == "stryker" and not (rest and (rest[0] in HELP or rest[0] == "init")):
        return "stryker " + (rest[0] if rest else "run")
    if t0 == "mutmut" and rest[:1] == ["run"]:
        return "mutmut run"
    if t0 == "cosmic-ray" and rest[:1] and rest[0] in ("exec", "baseline", "init"):
        return "cosmic-ray " + rest[0]
    if t0 == "cargo" and rest[:1] == ["mutants"]:
        return "cargo mutants"
    if t0 in ("mvn", "mvnw", "gradle", "gradlew") and any("pitest" in x.lower() for x in rest):
        return t0 + " pitest"
    return None


def unwrap(tokens):
    """Quita envoltorios. Devuelve (tokens, bg, indices de -c)."""
    bg, children = False, []
    while tokens:
        t = tokens[0]
        if t in ("nohup", "setsid"):
            bg = True
            tokens = tokens[1:]
        elif t in ("time", "exec", "command", "!", "do", "then", "else", "if", "while", "until", "{", "(", "sudo"):
            tokens = tokens[1:]
        elif re.match(r"^[A-Za-z_]\w*=", t):
            tokens = tokens[1:]
        elif t in ("env", "stdbuf", "ionice", "nice", "timeout"):
            tokens = tokens[1:]
            while tokens and tokens[0].startswith("-"):
                opt = tokens.pop(0)
                if tokens and ((t == "timeout" and opt in ("-s", "-k")) or (t == "nice" and opt == "-n")
                               or (t == "ionice" and opt in ("-c", "-n", "-p", "-t"))
                               or (t == "stdbuf" and len(opt) == 2)):
                    tokens.pop(0)
            if t == "timeout" and tokens and re.match(r"^\d", tokens[0]):
                tokens = tokens[1:]
        elif os.path.basename(t) in SHELLS:
            i = 1
            while i < len(tokens) and tokens[i].startswith("-"):
                i += 1
            if i < len(tokens) and re.match(r"^__C\d+__$", tokens[i]) and i > 1:
                children.append(int(tokens[i][3:-2]))
                tokens = tokens[i + 1:]
            else:
                break
        else:
            break
    return tokens, bg, children


def script_path(tokens, cwd):
    if not tokens:
        return None
    t0 = os.path.basename(tokens[0])
    cand = None
    if t0 in SHELLS or t0 in ("source", "."):
        for x in tokens[1:]:
            if x[0] in "-<>" or x.startswith("__C"):
                continue
            cand = x
            break
    elif tokens[0].startswith("./") or tokens[0].endswith(".sh"):
        cand = tokens[0]
    if not cand or "$" in cand or "`" in cand:
        return None
    p = os.path.expanduser(cand)
    if not os.path.isabs(p):
        p = os.path.join(cwd, p)
    return p


def read_script(p):
    try:
        if os.path.isfile(p) and os.path.getsize(p) <= MAX_SCRIPT:
            with open(p, errors="replace") as f:
                return f.read()
    except OSError:
        pass
    return None


def scan_line(raw, cwd, depth, is_script, r):
    cs = []

    def sub_c(m):
        cs.append(m.group(1)[1:-1])
        return m.group(0)[: m.start(1) - m.start(0)] + "__C%d__" % (len(cs) - 1)

    line = CMD_C_RE.sub(sub_c, raw)
    if not is_script:
        line = QUOTED_RE.sub('""', line)
    line = re.sub(r"\d*>&(\d+|-)?|&>", " RDR ", line)
    # $(…) y `…` abren un comando propio: se tratan como separadores para ver su primer token.
    line = re.sub(r"\$\(|`|\)", " ; ", line)
    parts = re.split(r"(&&|\|\||;|\||&)", line)
    for i in range(0, len(parts), 2):
        bg_term = i + 1 < len(parts) and parts[i + 1] == "&"
        tokens, bg, children = unwrap(parts[i].split())
        bg = bg or bg_term
        for ci in children:
            ch = scan(cs[ci], cwd, depth, False)
            merge(r, ch, bg, "")
        if not tokens:
            continue
        joined = " ".join(tokens)
        base0 = os.path.basename(tokens[0])
        # Lo que ya pasa por el turno (o por un lease de testdb) no se avisa.
        if base0 == "harness-heavy" or "heavy.sh" in joined:
            continue
        if base0 in ("harness-testdb", "testdb.sh") or (len(tokens) > 1 and os.path.basename(tokens[1]) == "testdb.sh"):
            continue
        if WARN_TAGS_RE.search(joined):
            r.warn.append("go test con tags de integracion")
        if WARN_DOCKER_RE.search(joined):
            r.warn.append("docker run con postgres")
        mut = detect_mut(tokens)
        if mut:
            r.block.append(("mut", mut))
        elif os.path.basename(tokens[0]) not in READERS and HEAVY_RE.search(joined):
            r.heavy.append(HEAVY_RE.search(joined).group(0))
            if bg:
                r.block.append(("bg", joined[:80]))
        if depth < 2:
            p = script_path(tokens, cwd)
            if p and os.path.basename(p) not in EXEMPT_SCRIPTS:
                txt = read_script(p)
                if txt is not None:
                    merge(r, scan(txt, cwd, depth + 1, True), bg, os.path.basename(p))


def scan(text, cwd, depth, is_script):
    r = R()
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        raw = lines[i]
        i += 1
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        scan_line(raw, cwd, depth, is_script, r)
        m = HEREDOC_RE.search(raw)
        if m:
            body = []
            while i < len(lines) and lines[i].strip() != m.group(2):
                body.append(lines[i])
                i += 1
            i += 1
            if re.match(r"\s*(?:(?:nohup|setsid|exec|sudo|env|time)\s+)*(?:bash|sh|zsh|dash)\b", raw) \
                    or re.search(r">\s*\S+\.sh", raw):
                merge(r, scan("\n".join(body), cwd, depth, True), False, "heredoc")
    return r


MSG_MUT = ("[harness-heavy] BLOQUEADO: mutación directa ({w}). Usá: bash <kit>/tools/run-mutation.sh <archivo>  "
           "(o harness-heavy submit --class mutation -- bash <kit>/tools/run-mutation.sh <archivo>). "
           "Ver docs/recursos-agentes.md")
MSG_BG = ("[harness-heavy] BLOQUEADO: comando pesado en segundo plano ({w}). Usá: "
          "harness-heavy submit --class mutation|suite -- <cmd>  y luego  harness-heavy wait <id>. "
          "Ver docs/recursos-agentes.md")
MSG_WARN = ("[harness-heavy] AVISO: {w}. Considerá harness-heavy run --class suite -- <cmd> "
            "o testdb.sh exec para no saturar la máquina. Ver docs/recursos-agentes.md")


def evaluar(command, cwd):
    r = scan(command, cwd or os.getcwd(), 0, False)
    for kind, what in r.block:
        if kind == "mut":
            return "block", MSG_MUT.format(w=what)
    for kind, what in r.block:
        return "block", MSG_BG.format(w=what)
    if r.warn:
        return "warn", MSG_WARN.format(w="; ".join(sorted(set(r.warn))))
    return "allow", ""


def guard_off_file(cwd):
    d = os.path.abspath(cwd)
    while True:
        f = os.path.join(d, ".harness-guard-off")
        if os.path.exists(f):
            return f
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def main():
    try:
        data = json.loads(sys.stdin.read())
        if data.get("tool_name") != "Bash":
            return 0
        cmd = (data.get("tool_input") or {}).get("command") or ""
        cwd = data.get("cwd") or os.getcwd()
        base = {"cwd": cwd, "cmd": cmd[:300]}
        if os.environ.get("HARNESS_GUARD") == "off":
            log("hook.log", event="guard_off_env", **base)
            return 0
        f = guard_off_file(cwd)
        if f:
            log("hook.log", event="guard_off_file", file=f, **base)
            return 0
        verdict, msg = evaluar(cmd, cwd)
        if verdict == "block":
            log("hook.log", event="blocked", reason=msg, **base)
            sys.stderr.write(msg + "\n")
            return 2
        if verdict == "warn":
            log("hook.log", event="warned", reason=msg, **base)
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "additionalContext": msg}}, ensure_ascii=False))
        return 0
    except Exception as e:  # falla abierto
        try:
            log("hook-errors.log", error=repr(e))
        except Exception:
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main())
