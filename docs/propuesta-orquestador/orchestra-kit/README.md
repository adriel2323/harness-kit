# Orchestra — ADRs, specs, decisiones abiertas y tablero de agentes para Claude Code

Un kit para ver **qué hace cada agente, qué decidió, qué está bloqueado y cuánto
contexto y uso queda**, mientras el orquestador trabaja con subagentes en paralelo.

- **Dentro de Claude Code**, una statusline de 2 líneas con el pulso del proyecto.
- **Al lado**, en otra terminal o panel, un tablero interactivo con árbol desplegable,
  roadmap con línea de tiempo, contexto por agente, procesos, consolas y log en vivo.
- **En el repo**, los documentos durables: ADRs, specs y decisiones abiertas, con
  skills que le enseñan a Claude cuándo y cómo usarlos.

Conceptos y flujo de trabajo: **[GUIA.md](GUIA.md)**.

![Tablero](assets/tablero-orquestacion.png)

```
Statusline (abajo de Claude Code)
◆ Opus 5.5 │ ctx █████░░░░░ 47% 94k/200k │ 5h 32%↻2h12m 7d 61% │ $1.84 │ ⏱ 46m00s
⚙ agentes 4/5 │ ✔ tareas 1/6 ▶3 │ ⊘ 1 bloq │ ❓ OD 2 │ ◆ 4 dec │ ▣ 2 consolas │ ⚠ permiso pendiente
```

---

## Instalación

Requisitos: Python 3.9+ y Claude Code. Para el tablero: `pip install textual psutil`.

```bash
python3 install.py /ruta/a/tu/proyecto            # settings personales (.claude/settings.local.json)
python3 install.py /ruta/a/tu/proyecto --shared   # o en .claude/settings.json para todo el equipo
```

El instalador es idempotente (se puede volver a correr para actualizar) y:

| Agrega | Para qué |
|---|---|
| `.claude/orchestra/*.py` | hook, CLI `orch`, statusline, tablero y demo |
| `.claude/skills/{adr,spec,orchestra-protocol}` | cuándo y cómo escribir ADRs y specs, y cómo reportan los agentes |
| `docs/decisions/`, `docs/specs/_template/`, `docs/open-decisions.md` | plantillas (no pisa lo que exista) |
| hooks + `statusLine` + permiso `Bash(python3 .claude/orchestra/orch.py:*)` | se fusionan con tu settings (hace `.bak`) |
| `.orchestra/` en `.gitignore` | el log en vivo no se versiona |
| bloque corto en `CLAUDE.md` | punteros a ADRs, OD y skills (dentro de marcas `orchestra:start/end`) |

Después: **reiniciá Claude Code** en el proyecto y **commiteá** `.claude/orchestra`,
`.claude/skills` y `docs/`, así los worktrees de los agentes también los tienen.

Windows: el instalador usa `python` en lugar de `python3` (cambiable con `--python`).
Claude Code en Windows ejecuta los hooks con Git Bash, así que `${CLAUDE_PROJECT_DIR}` funciona.

### Probarlo sin una sesión real

```bash
python3 .claude/orchestra/orch.py demo /tmp/orchestra-demo --live   # genera actividad cada 1,5 s
python3 .claude/orchestra/dashboard.py --root /tmp/orchestra-demo     # en otra terminal
```

---

## El tablero

```bash
python3 .claude/orchestra/orch.py dash           # en esta terminal
python3 .claude/orchestra/orch.py dash --tmux    # dentro de tmux: abre un panel a la derecha
```

En Windows Terminal: `Alt+Shift++` para dividir el panel y correr `python .claude\orchestra\orch.py dash`.

| Tecla | Pestaña / acción |
|---|---|
| `1` | **Orquestación**: árbol orquestador → agentes → Tareas / Decisiones / Preguntas / Actividad. `↑↓` navega, `Enter`/`→` despliega, el panel derecho muestra el detalle: encargo, contexto con desglose, tareas, decisiones, últimas herramientas, archivos tocados y último mensaje |
| `2` | **Roadmap**: specs con barra de progreso y bloqueos + línea de tiempo por agente (◆ decisión, ? pregunta, ✔ tarea hecha, ⊘ bloqueada) |
| `3` | **Decisiones**: OD abiertas/resueltas, registro de decisiones de los agentes, ADRs |
| `4` | **Contexto**: ventana de cada agente, usado/libre y **con qué está ocupada** (base del sistema, lecturas, salida de Bash, ediciones, web, MCP, resultados de subagentes…) |
| `5` | **Procesos**: procesos de Claude Code y sus hijos (CPU, RAM, antigüedad) + consolas lanzadas por cada agente (normal / 2º plano, estado, duración) |
| `6` | **Eventos**: log en vivo |
| `t` `e` `c` `p` `q` | ocultar terminados · expandir todo · colapsar · pausa · salir |

Arriba siempre: contexto del orquestador, uso del plan (5 h / 7 d, con reinicio),
costo y duración de la sesión, líneas +/−, CPU/RAM/disco y el pulso del proyecto
(agentes, tareas, OD, decisiones, ADRs, avisos de permiso pendiente).

---

## Con Herdr: Codex, OpenCode, Gemini y otros agentes

[Herdr](https://herdr.dev) es un multiplexor de terminal para agentes: corre cada CLI
(Claude Code, Codex, OpenCode, Gemini, Copilot, Cursor, Kimi…) en un panel persistente
y detecta si está trabajando, bloqueado o esperando. Orchestra lo usa como fuente de
estado para los agentes que no son Claude Code. Análisis completo y trade-offs:
[research/herdr.md](research/herdr.md).

```bash
# dentro de Herdr, en la raíz del proyecto:
python3 .claude/orchestra/orch.py dash --herdr     # pestaña "orchestra": tablero + puente
python3 .claude/orchestra/orch.py bridge           # o solo el puente, en cualquier panel
```

- El **puente** (`herdr_bridge.py`) lee `agent list` de Herdr cada segundo y escribe en
  `.orchestra/events.jsonl` de cada proyecto según el directorio del panel.
- Cada `orch …` ejecutado dentro de un panel de Herdr lleva el ID del panel, así la
  etiqueta (`--agent a3-codex`) se une sola con el agente que ve Herdr; y la tarea o
  estado actual aparece como token `orch` en la barra lateral de Herdr.
- En el tablero, los agentes de Herdr muestran su panel, estado, directorio y **la
  pantalla actual del agente**; `f` lleva el foco a ese panel.
- La statusline avisa cuántos agentes están **esperando una decisión** y cuántos
  están **listos para revisar**.
- `install.py --herdr` permite sin preguntar solo los comandos de *lectura* de Herdr;
  arrancar, enviar prompts o teclas a otro agente sigue pidiendo aprobación.
- Los agentes que no son Claude leen el protocolo desde `AGENTS.md` (lo escribe el instalador).

Límite: para Codex, OpenCode y el resto todavía no se mide el contexto ni los tokens
(Herdr no los expone); se ve su estado, su pantalla, y lo que reportan con `orch`.

---

## La CLI `orch` (la usan el orquestador y los subagentes)

```bash
ORCH="python3 .claude/orchestra/orch.py"
$ORCH agent  a1-backend --desc "API de reclamos"
$ORCH status a1-backend "Escribiendo tests"                  # qué está haciendo (declarado)
$ORCH task add "Endpoint GET /reclamos" --id T-014-1 --spec 014 --agent a1-backend
$ORCH task start|done|block|todo|cancel T-014-1 --agent a1-backend [--note "…"]
$ORCH decide "Paginación" --agent a1-backend --chosen cursor --options "offset;cursor" \
     --why "…" --level menor|diseño|arquitectura [--task T-014-1] [--adr ADR-0009]
$ORCH ask "¿WebSocket o polling?" --agent a2-front --blocks "spec-014, T-014-3" \
     --owner Adriel --options "WebSocket;Polling" --assume "polling 5 s"   # → OD-NNN en docs/open-decisions.md
$ORCH resolve OD-005 --answer "Polling 5 s en v1" [--adr ADR-0009]
$ORCH adr new "Título"   |   $ORCH spec new "Título"
$ORCH preflight 014      # sale con código 1 si una OD abierta bloquea la spec
$ORCH summary [--all]    # foto en texto, útil para que el orquestador retome tras compactar
$ORCH bridge [--here]    # puente Herdr → Orchestra · $ORCH dash --herdr: pestaña con tablero + puente
```

Los IDs (`D-NNN`, `OD-NNN`, `ADR-NNNN`, `T-…`) se asignan con lock, así varios agentes
en paralelo no chocan. Desde un git worktree, `orch` encuentra solo el repo principal.

---

## Cómo funciona

```
Claude Code ──hooks──▶ hook.py ──┐
                                 ├──▶ .orchestra/events.jsonl ──▶ dashboard.py / statusline.py / orch summary
agentes ──── orch.py ────────────┘
Claude Code ──statusline JSON──▶ statusline.py ──▶ .orchestra/status.json (contexto, costo, límites)
transcripts de Claude Code (~/.claude/projects/…) ──▶ dashboard.py (contexto y actividad por subagente)
docs/ (ADRs, specs, open-decisions.md) ──▶ dashboard.py / orch preflight
```

- **Hooks registrados:** SessionStart/End, UserPromptSubmit, Pre/PostToolUse,
  PostToolUseFailure, SubagentStart/Stop, Stop, PreCompact y Notification. El hook
  nunca bloquea (sale siempre con 0) y tarda unos 35 ms.
- **Vínculo agente ↔ etiqueta:** el tablero lo hace solo cuando el prompt del
  subagente contiene "Tu etiqueta de agente es X" (lo exige el protocolo) o cuando el
  subagente llama a `orch … --agent X`.
- **Rotación:** al iniciar una sesión nueva, si `events.jsonl` supera 25 MB se renombra.
- **Desactivar temporalmente:** `ORCH_DISABLE=1`.

## Límites honestos

- **El tablero no puede ir *dentro* de la consola de Claude Code**: Claude Code no
  permite incrustar interfaces interactivas. Adentro va la statusline; el tablero va
  en un panel al lado (tmux, Windows Terminal, o la terminal integrada del editor).
- **El desglose de contexto es una estimación** (≈4 caracteres por token, escalada al
  total real). El porcentaje total del orquestador sí es exacto (viene de la statusline);
  el de cada subagente sale de su transcript.
- **Los límites de 5 h / 7 d** solo aparecen en planes Pro/Max y cuando Claude Code los
  incluye en el JSON de la statusline; si faltan, el tablero lo dice.
- **Lo que los agentes "dicen que hacen"** depende de que sigan el protocolo. Lo que
  *hacen* (herramientas, archivos, consolas) se registra igual por hooks y transcripts.
- Las consolas en 2º plano figuran como activas hasta que termina el turno o la sesión;
  para el estado real del proceso, mirá la pestaña **Procesos**.
