# Análisis de código: Orchestra (+Herdr) integrado al craftsman-harness

Convenciones. `OK/` = `docs/propuesta-orquestador/orchestra-kit/`; `ORC/` = `OK/.claude/orchestra/`; `H/` = raíz del harness (`craftsman-harness-kit/`). Las citas `archivo:línea` se leyeron localmente el 2026-11-12. **[MEDIDO]** = medido en esta máquina (WSL2, 8 vCPU, 7,9 GB RAM, Python 3.12.3). **[INFERENCIA]** = razonamiento, no verificado en ejecución.

Parámetros del usuario: varias FEATURES en paralelo, cada una con el pipeline completo en su propio git worktree y coordinadas por craftsman_lead; agentes no-Claude (Codex, opencode) como TUIs interactivas vía Herdr; un solo usuario, local, WSL2; datos de salud.

---

## 1. Choque de taxonomías: artefactos de Orchestra vs artefactos del harness

### Takeaway
Orchestra trae su propio pipeline SDD (spec → OD → ADR → tareas), que **duplica** la mitad del harness (project-spec.md, .feature, DDR, feature_list.json) y además **contradice** algunas reglas duras: el supuesto de «seguí con un supuesto» choca con `blocked → paras`, y hay un ciclo de vida paralelo de specs y ADRs. Lo que de verdad aporta es (a) decisiones abiertas con dueño, supuesto explícito y `preflight`, (b) un log de decisiones de agentes con nivel, y (c) un log de eventos en vivo. Conviene adoptar esas tres piezas **mapeadas a los artefactos del harness** y descartar `docs/specs/NNN`, los ADR y las tareas `T-…`.

### Cited Findings
- Orchestra define tres documentos durables: ADR en `docs/decisions/NNNN-*.md`, spec en `docs/specs/NNN-*/spec.md` y OD en `docs/open-decisions.md`, con el flujo «OD → ADR → Spec → Tareas → Agentes» — [OK/GUIA.md:13-24](OK/GUIA.md)
- El harness ya tiene un artefacto por fase: `project-spec.md` (con decisiones y su porqué), `features/<name>.feature`, `docs/design/DDR-<id>-<slug>.md` (por módulo, con interfaz congelada), `docs/design/INDEX.md`, `progress/{tdd,judge,mutation}_<name>.md`, `progress/audit_*` y `audit_ledger.md`, y `feature_list.json` como máquina de estados — [H/docs/workflow.md:154-171](H/docs/workflow.md)
- `project-spec.md` ya tiene una sección «Decisiones globales» con razón y alternativa descartada — [H/project-spec.md:13-30](H/project-spec.md)
- La spec de Orchestra usa requisitos EARS y una checklist de aceptación — [OK/.claude/skills/spec/SKILL.md:36-40](OK/.claude/skills/spec/SKILL.md). En el harness, el contrato firmado son los escenarios Gherkin `@s1..@sn` — [H/docs/workflow.md:94-101](H/docs/workflow.md). Son **dos contratos de aceptación** para la misma feature.
- El ADR de Orchestra (opciones, decisión, «Reglas para agentes», inmutable una vez aceptado) — [OK/.claude/skills/adr/SKILL.md:8-12](OK/.claude/skills/adr/SKILL.md) — se solapa con el DDR del harness (opciones, descartadas, interfaz congelada, «cambiarla es volver a la puerta») — [H/CLAUDE.md](H/CLAUDE.md) (reglas duras) y [H/.claude/agents/craftsman_lead.md:368-383](H/.claude/agents/craftsman_lead.md). El DDR es **por módulo** y se hereda vía INDEX — [H/docs/workflow.md:116-119](H/docs/workflow.md).
- Las tareas `T-<spec>-N` y su estado (`add/start/done/block/todo/cancel`) — [ORC/orch.py:168-192](ORC/orch.py) — duplican el estado por feature de `feature_list.json` (`pending/spec_ready/in_progress/done/blocked`) — [H/feature_list.json:6-12](H/feature_list.json) — y el estado por fase que implica el contrato de 4 campos.
- **Contradicción de regla.** El protocolo de Orchestra le dice al subagente que ante una decisión de arquitectura haga `orch ask` «y seguí con un supuesto reversible o frená esa parte» — [OK/.claude/skills/orchestra-protocol/SKILL.md:90-91](OK/.claude/skills/orchestra-protocol/SKILL.md); [OK/install.py AGENTS_BLOCK, líneas 447](OK/install.py). El harness, en cambio, dice: «Un `blocked` del design_partner casi siempre es "esto es una decisión de infraestructura". No lo relanzas: paras y escalas al humano» — [H/.claude/agents/craftsman_lead.md:378-383](H/.claude/agents/craftsman_lead.md), y «`blocked` → paras de inmediato» — [H/.claude/agents/craftsman_lead.md:406-407](H/.claude/agents/craftsman_lead.md).
- **Contradicción de rol.** El protocolo de Orchestra hace que el orquestador «tilde la tarea en la spec `[x]` y, si cambió algo de alcance, actualice la spec» — [OK/.claude/skills/orchestra-protocol/SKILL.md:65](OK/.claude/skills/orchestra-protocol/SKILL.md). En el harness, cambiar el alcance es drift y FALLA en el Gatekeeper — [H/.claude/agents/craftsman_lead.md:360-362](H/.claude/agents/craftsman_lead.md).
- **Valor nuevo real.** OD con `Bloquea / Dueño / Fecha límite / Supuesto mientras tanto / Resolución`, numeradas con lock — [ORC/orch.py:219-246](ORC/orch.py). `preflight` sale con código 1 si una OD abierta bloquea — [ORC/orch.py:321-341](ORC/orch.py). Decisiones `D-NNN` con `options/chosen/why/level` (menor/diseño/arquitectura) — [ORC/orch.py:195-207](ORC/orch.py), [OK/.claude/skills/orchestra-protocol/SKILL.md:85-91](OK/.claude/skills/orchestra-protocol/SKILL.md).
- **Solapamiento con el plan del modo autónomo, aún sin implementar.** Ese plan ya prevé «PREGUNTA ABIERTA con el supuesto usado» (A2) y un registro append-only `progress/decisiones_autonomas.md` con «Decisiones de spec tomadas sin el responsable | Fuente | Alternativa descartada» y «Preguntas abiertas y supuesto usado» — [H/docs/plan-modo-autonomo.md:62,88,116-130](H/docs/plan-modo-autonomo.md). Son el mismo concepto que OD y D-NNN.
- `.orchestra/events.jsonl` está en `.gitignore` (no se versiona) — [OK/install.py:553-557](OK/install.py). Los artefactos `progress/*.md` del harness sí se versionan — [H/.claude/agents/craftsman_lead.md:345-349](H/.claude/agents/craftsman_lead.md).

### Inferences
- Unificación propuesta [INFERENCIA]:
  - Orchestra `docs/specs/NNN/spec.md` → **descartar**; el harness ya tiene `project-spec.md` + `features/<name>.feature`. Si se quiere una «Fuera de alcance» por feature, ya existe `out_of_scope[]` en `feature_list.json` — [H/feature_list.json:17,30-32](H/feature_list.json).
  - ADR → **descartar como artefacto separado**: el DDR es el ADR del harness. Lo único útil es la sección «Reglas para agentes», que puede agregarse a `docs/design/PLANTILLA-DDR.md`. Para decisiones globales no ligadas a un módulo, usar `project-spec.md §Decisiones globales`.
  - OD → **adoptar, renombradas al harness**: `progress/open-decisions.md` (o una sección de `project-spec.md`) con el campo `Bloquea: F<id>` en vez de `spec-NNN`, para que `preflight` sea un chequeo del Gatekeeper antes de lanzar `tdd_craftsman`. Unificarlo con la «PREGUNTA ABIERTA + supuesto» de A2 del modo autónomo, para no tener dos registros.
  - Decisiones D-NNN → **adoptar como log versionado** (`progress/decisions.md` o filas en `decisiones_autonomas.md`). El `level: arquitectura` debe traducirse a «blocked + escalar», no a «supuesto y seguir».
  - Tareas T-… → **descartar**; derivarlas de `feature_list.json` × fase actual (spec/gherkin/design/tdd/judge/mutation). Una tarea del harness es «feature F en fase P».
  - `events.jsonl` → **adoptar como telemetría no normativa** (observabilidad), nunca como fuente de verdad del estado. La fuente de verdad sigue siendo disco versionado + Gatekeeper.
- Hay un problema de ubicación: `orch ask/adr/spec` escriben en `docs/` del **repo principal** aunque se ejecuten desde un worktree (ver §4). Con el mapeo propuesto, las OD de una feature quedarían fuera de la rama de esa feature: hay que decidir explícitamente si las OD/decisiones son estado global (main) o estado por rama.

### Gaps
- No se probó la convivencia real de las skills `spec`/`adr` de Orchestra con `spec_partner`/`design_partner`: las descripciones de ambas skills se disparan con «SDD», «antes de codear» y «documentá esta decisión» — [OK/.claude/skills/spec/SKILL.md:3](OK/.claude/skills/spec/SKILL.md) — y podrían competir por el mismo turno [INFERENCIA].

---

## 2. Estado autodeclarado (`orch status/task/decide`): costo, confiabilidad y relación con el Gatekeeper

### Takeaway
El estado que los agentes «dicen» depende de que sigan el protocolo, y el propio README lo admite. El harness ya obtiene un estado más confiable de forma mecánica: el contrato de 4 campos más la verificación de artefactos en disco. La mayor parte de `orch task/status` puede **derivarse** de hooks, del contrato de 4 campos y de `feature_list.json` sin gastar tokens. Solo `decide`/`ask` aportan información que no existe en otro lado.

### Cited Findings
- El README de Orchestra lo reconoce: «Lo que los agentes "dicen que hacen" depende de que sigan el protocolo» — [OK/README.md:170-171](OK/README.md).
- El protocolo pide, por subagente: `task start` al arrancar, `status` «cada vez que cambiás de foco», `decide` por decisión, `ask`, `task block` y `task done` — [OK/.claude/skills/orchestra-protocol/SKILL.md:75-83](OK/.claude/skills/orchestra-protocol/SKILL.md). Además hay un bloque de 6 líneas obligatorio al principio de cada prompt de subagente — [OK/.claude/skills/orchestra-protocol/SKILL.md:42-50](OK/.claude/skills/orchestra-protocol/SKILL.md).
- Cada llamada `orch` es un turno de herramienta Bash y su salida es corta (`ok`, el ID o la ruta) — [ORC/orch.py:157-207](ORC/orch.py). Además dispara la pareja de hooks Pre/PostToolUse de Orchestra (≈38 ms cada uno, ver §3).
- El harness ya define el **contrato de 4 campos** (`status/artifact/risks/next`) y lo valida mecánicamente: conformidad, existencia del artefacto, no-drift y coherencia de cierre — [H/.claude/agents/craftsman_lead.md:351-366](H/.claude/agents/craftsman_lead.md). También lo extrae de opencode headless — [H/tools/run-opencode.sh:145-165](H/tools/run-opencode.sh).
- Los hooks ya capturan, sin colaboración del agente: inicio y fin de subagente (`SubagentStart/Stop` con `agent_id`/`agent_type`), cada herramienta y cada archivo editado — [ORC/orchestra_core.py:633-725](ORC/orchestra_core.py). La documentación de Claude Code confirma que `PreToolUse/PostToolUse` de un subagente llevan `agent_id` y `agent_type` — [Claude Code hooks](https://code.claude.com/docs/en/hooks).
- El vínculo entre etiqueta y agente es **heurístico**: con un regex sobre el prompt («Tu etiqueta de agente es X») o sobre comandos Bash que contengan `--agent X` — [ORC/orchestra_core.py:704-709, 686-688](ORC/orchestra_core.py). El emparejamiento de los spawns pendientes toma el primero con el mismo `agent_type` «o el último» — [ORC/orchestra_core.py:701](ORC/orchestra_core.py).
- La asignación de IDs relee **todo** `events.jsonl` dentro del lock (`load_state`) — [ORC/orch.py:172-174, 197-199, 223-225](ORC/orch.py), [ORC/orchestra_core.py:878-882](ORC/orchestra_core.py).

### Inferences
- **Costo en tokens por llamada** [INFERENCIA, no medido]: unos 60-150 tokens de salida del modelo (el comando con `--why`/`--options`), más el resultado mínimo y el overhead de un turno de herramienta. Pero cada turno extra re-procesa el contexto acumulado: aunque esté cacheado, con un tdd_craftsman a 80-120k tokens de contexto cada `orch status` cuesta lecturas de caché de ese tamaño. Con 6-10 llamadas por fase × 6 fases × N features, el overhead deja de ser «barato» como dice la skill — [OK/.claude/skills/orchestra-protocol/SKILL.md:19-20](OK/.claude/skills/orchestra-protocol/SKILL.md).
- **Confiabilidad con features en paralelo** [INFERENCIA]: tres `tdd_craftsman` del mismo `agent_type` lanzados casi a la vez caen en la heurística FIFO de `pending_spawns` (línea 701) y pueden recibir el prompt o la etiqueta equivocados si el regex de la etiqueta falla. El riesgo baja si la etiqueta es determinista (`F<id>-<fase>`) y la escribe el lead en el prompt.
- **Derivación** [INFERENCIA]. Sin tokens extra se puede derivar:
  - `task start` = SubagentStart del `agent_type` de la fase con el feature id en el prompt;
  - `task done/block` = el `status` del contrato de 4 campos, que el lead ya recibe y que el Gatekeeper podría registrar como evento (`orch` llamado **solo por el lead**, una vez por fase);
  - `status` declarado = última herramienta o último archivo tocado según los hooks.

  Solo `decide` y `ask` justifican pedirle algo al subagente, y podrían ir como campos extra del contrato (`decisions:`/`questions:`) en vez de llamadas CLI sueltas. Así se mantiene la regla anti-teléfono-descompuesto (todo a disco, el lead valida).
- **Conflicto con el Gatekeeper** [INFERENCIA]: si un subagente hace `orch task done` y el lead luego rechaza el artefacto, el tablero muestra «hecho» con un gate fallado. El estado autodeclarado debe estar **subordinado** al veredicto del Gatekeeper; si no, contradice «No aceptar resultados por chat sin referencia a archivo» — [H/.claude/agents/craftsman_lead.md:416](H/.claude/agents/craftsman_lead.md).
- Para TUIs no-Claude (Codex/opencode interactivos) no hay contrato de 4 campos por stdout: el wrapper actual es headless (`opencode run --auto --format json`) — [H/tools/run-opencode.sh:87,99](H/tools/run-opencode.sh). Hay que exigir que el agente escriba el contrato **en un archivo** (`progress/contract_<fase>_<name>.md`) para que el Gatekeeper siga siendo mecánico. Leerlo de la pantalla con `herdr agent read` es frágil, y el propio Orchestra advierte que `idle` ≠ terminado — [OK/.claude/skills/orchestra-protocol/SKILL.md:127-129](OK/.claude/skills/orchestra-protocol/SKILL.md).

### Gaps
- No se midió el costo real en tokens de `orch` dentro de una sesión: haría falta comparar transcripts con y sin protocolo.

---

## 3. Rendimiento: hooks, log, statusline, tablero y puente

### Takeaway
El hook por llamada es barato (≈38 ms) y corre en paralelo con los hooks del harness. Sin embargo, como es síncrono, agrega latencia a **cada** herramienta: puede volverse `async: true`. El problema real es que **la statusline y toda asignación de ID releen `events.jsonl` completo**: O(N), ≈0,48 s al acercarse a la rotación de 25 MB. Además, los Stop hooks de los worktrees compiten por el mismo archivo `/tmp` y lanzan suites completas en paralelo en una máquina de 8 vCPU / 7,9 GB.

### Cited Findings
- **[MEDIDO]** Arranque de `python3 -c pass`: ≈20 ms (20 corridas en 0,41 s); con `-I -S`, ≈10 ms.
- **[MEDIDO]** `hook.py` con un payload PreToolUse: ≈38 ms por invocación (20 en 0,77 s). Desde un worktree hermano sin `.orchestra/` ancestro, que obliga a llamar `git rev-parse`: ≈33 ms (20 en 0,67 s). El evento cayó correctamente en `.orchestra/` del repo principal.
- El README declara «unos 35 ms» por hook — [OK/README.md:151-153](OK/README.md). Coincide con lo medido.
- Orchestra registra 11 eventos de hook, Pre/Post/PostToolUseFailure con `matcher: "*"` y `timeout: 5` — [OK/install.py:423-425, 497-505](OK/install.py). **Cada** herramienta paga dos invocaciones de Python.
- Los hooks del mismo evento corren **en paralelo**. También existe `async: true`, que «runs in the background without blocking» — [Claude Code hooks](https://code.claude.com/docs/en/hooks). El instalador de Orchestra no usa `async` — [OK/install.py:501](OK/install.py).
- Hooks del harness: PostToolUse `Edit|Write` → `tools/test-affected.sh` (un solo test), y Stop → `./init.sh > /tmp/harness_init.log` (suite completa) — [H/.claude/settings.json:4-26](H/.claude/settings.json), [H/tools/test-affected.sh:1-13](H/tools/test-affected.sh).
- **[MEDIDO]** Con un `events.jsonl` sintético de 23,5 MB (60 000 eventos):
  - `statusline.py`: 0,48 s en caliente y 1,9 s en frío;
  - `load_state()`: 0,475 s;
  - el estado en memoria guarda 15 000 «shells», porque el dict `shells` no tiene tope — [ORC/orchestra_core.py:661-665](ORC/orchestra_core.py).
- `statusline.py` llama `load_state(root)` en cada render — [ORC/statusline.py:83](ORC/statusline.py). `load_state` crea un `JsonlTail` nuevo y lee desde el byte 0 — [ORC/orchestra_core.py:878-882](ORC/orchestra_core.py).
- La statusline se recalcula por eventos con un debounce de 300 ms. «If a new update triggers while your script is still running, Claude Code cancels the in-flight script». Hay además `refreshInterval` opcional — [Claude Code statusline](https://code.claude.com/docs/en/statusline).
- La rotación solo ocurre en `SessionStart` con `source == "startup"` y > 25 MB. Los archivos rotados `events-<stamp>.jsonl` **nunca se borran** — [ORC/hook.py:78-85](ORC/hook.py).
- `append_event` escribe una línea con `open(..., "a")` **sin lock** — [ORC/orchestra_core.py:149-158](ORC/orchestra_core.py). Solo las asignaciones de ID usan `FileLock` (O_EXCL, timeout 8 s; un lock con más de 30 s se considera viejo y se borra) — [ORC/orchestra_core.py:175-203](ORC/orchestra_core.py).
- El tablero refresca cada 1 s (`set_interval`) — [ORC/dashboard.py:342, 1007](ORC/dashboard.py). Cada tick lee `events.jsonl` de forma incremental (JsonlTail persistente) — [ORC/dashboard.py:126,134-137](ORC/dashboard.py). Re-parsea `docs/` cada 3 s — [ORC/dashboard.py:139-144](ORC/dashboard.py). Actualiza el transcript de **cada** agente, incluidos los terminados — [ORC/dashboard.py:145-146](ORC/dashboard.py). Re-renderiza tarjetas, árbol, detalle y log en cada tick; las pestañas pesadas (procesos con psutil) solo si están activas — [ORC/dashboard.py:396-416](ORC/dashboard.py).
- Si el transcript de un subagente no está en la ruta esperada, `subagent_transcript` hace `glob("**/agent-<id>.jsonl", recursive=True)` bajo el directorio de proyecto de transcripts — [ORC/orchestra_core.py:426-438](ORC/orchestra_core.py). Mientras no lo encuentra, eso se repite en cada tick y para cada agente.
- `herdr_bridge` hace polling de `agent.list` cada 1 s por socket Unix, con fallback a un subprocess `herdr agent list` — [ORC/herdr_bridge.py:84-92, 120-160](ORC/herdr_bridge.py). Solo escribe cuando hay cambios — [ORC/herdr_bridge.py:136-151](ORC/herdr_bridge.py). La pantalla de un agente (`herdr agent read`) se cachea 3 s y solo para el agente seleccionado — [ORC/dashboard.py:792-800](ORC/dashboard.py).
- `orch status/task` dentro de Herdr lanza además un subprocess `herdr pane report-metadata` (timeout 3 s) — [ORC/orch.py:142-154](ORC/orch.py).
- El arnés ya documenta que la mutación es «compute-bound» y «reejecuta la suite por cada mutante» — [H/docs/workflow.md:136-142](H/docs/workflow.md). Existe `tools/guard-mem.sh` (techos de memoria) — [H/tools/](H/tools/).
- **[MEDIDO]** Máquina: 8 vCPU, 7 942 MB de RAM total, ≈4,8 GB disponibles en el momento de la medición.

### Inferences
- **Latencia por herramienta** [INFERENCIA desde lo medido]: el PreToolUse síncrono suma ≈38 ms antes de cada herramienta y el PostToolUse ≈38 ms después. Con ≈500-1 000 llamadas por feature, son ≈40-75 s de reloj por feature: tolerable. Con `async: true` en Pre y Post, el costo de reloj baja casi a cero, y el log sigue siendo útil porque el hook nunca bloquea — [ORC/hook.py:9-12](ORC/hook.py).
- **El O(N) de la statusline es el cuello real**: con 4 pipelines en paralelo, `events.jsonl` crece unas 4× más rápido. Pasado ~10-15 MB, la statusline (0,2-0,5 s) puede ser cancelada repetidamente por el debounce de 300 ms en ráfagas de herramientas, y quedar desactualizada o en blanco. Arreglo: un snapshot plegado (`state.json`) que mantenga el puente o el hook, o un tail incremental con offset persistido.
- **Contención del lock de IDs**: `decide/ask/task add` retienen `ids.lock` mientras hacen `load_state` (≈0,5 s a 25 MB). Con varios agentes decidiendo a la vez, las esperas se acumulan hacia el timeout de 8 s. La regla de «lock viejo a los 30 s» puede romper un lock legítimo si una lectura en WSL2 frío se alarga (el arranque en frío medido de la statusline fue de 1,9 s).
- **Escrituras concurrentes sin lock**: en ext4 (el repo está en `/home`, no en `/mnt/c`), las escrituras `O_APPEND` de una línea < unos KB son atómicas en la práctica. Una línea con un prompt de 4 000 caracteres más 20 campos de 400 puede superar los 8 KB del buffer de Python; aun así suele salir en un solo `write()`. Si el repo se moviera a `/mnt/c` (drvfs/9p), esa garantía se pierde. Mantener el repo en el filesystem Linux.
- **Choques entre hooks del harness con worktrees en paralelo** (independiente de Orchestra, pero lo agrava el paralelismo):
  - el Stop hook de **todas** las sesiones escribe en el mismo `/tmp/harness_init.log`, que se pisa entre worktrees — [H/.claude/settings.json:21](H/.claude/settings.json);
  - cada Stop corre la suite completa, así que N sesiones son N suites a la vez;
  - si coincide con un `mutation_tester` (que reejecuta la suite por mutante), 8 vCPU / 7,9 GB se saturan.

  Hace falta un **semáforo global de cómputo** (p. ej., como máximo 1 mutación y 2 suites a la vez) y logs por worktree. Ni Orchestra ni el harness lo cubren.
- **Textual**: el refresco de 1 s que re-renderiza cuatro widgets es aceptable para un solo proceso [INFERENCIA]. No hubo tiempo de medir el CPU de `dashboard.py` con Textual en WSL2; queda como gap.

### Gaps
- No se midió el CPU ni la RAM de `dashboard.py` (Textual + psutil) ni de `herdr_bridge` en reposo: requiere instalar Textual y Herdr.
- No se verificó en la documentación si Claude Code ejecuta un hook `async` con orden garantizado. Si el orden se pierde, Pre/Post de la misma herramienta podrían llegar invertidos al log [INFERENCIA]; el plegado de estado tolera eventos fuera de orden solo parcialmente.

---

## 4. Corrección con varios worktrees

### Takeaway
`find_root` resuelve bien el repo principal desde un worktree (verificado), así que hay **un solo `.orchestra/` compartido**. El modelo de estado, en cambio, asume **una sola sesión de orquestador**. `orch ask/adr/spec` escriben en el `docs/` del checkout principal, fuera de la rama de la feature. Y `feature_list.json`/`progress/current.md`, que son singulares y viajan con cada rama, chocan con «varias features en paralelo». El harness hoy declara `one_feature_at_a_time: true`.

### Cited Findings
- Orden de `find_root`: `$ORCH_ROOT` → primer ancestro con `.orchestra/` → `git rev-parse --git-common-dir` (repo principal) → `$CLAUDE_PROJECT_DIR` → cwd — [ORC/orchestra_core.py:96-123](ORC/orchestra_core.py). **[MEDIDO]** Desde un worktree hermano, el evento se escribió en el `.orchestra/` del repo principal.
- `orch ask` escribe `docs/open-decisions.md` bajo `root` (el repo principal) — [ORC/orch.py:219-232](ORC/orch.py). `orch adr new` crea `docs/decisions/NNNN-*.md` en el principal — [ORC/orch.py:273-293](ORC/orch.py). `orch spec new` hace lo mismo con `docs/specs/` — [ORC/orch.py:297-311](ORC/orch.py). Las rutas se arman con `docs_paths(root)` — [ORC/orchestra_core.py:140-146](ORC/orchestra_core.py).
- `OrchestraState` tiene **un** `session` y **un** `orch`. Cualquier `UserPromptSubmit`/`Stop`/`Notification` cambia el estado de ese único orquestador sin mirar `session_id`. Un `SessionStart` con `source=startup` reemplaza la sesión — [ORC/orchestra_core.py:537-541, 633-655](ORC/orchestra_core.py).
- `statusline.py` escribe `.orchestra/status.json` (único) con el JSON de la sesión que la invoca — [ORC/statusline.py:47-53](ORC/statusline.py). El tablero lo usa como contexto «exacto» del orquestador — [ORC/dashboard.py:172-180](ORC/dashboard.py).
- En una sesión en worktree, `CLAUDE_PROJECT_DIR` «stays put: it still points at the project root where the session started», mientras que `cwd` sigue al worktree — [Claude Code hooks](https://code.claude.com/docs/en/hooks). El JSON de la statusline incluye `workspace.git_worktree` y `worktree.*` — [Claude Code statusline](https://code.claude.com/docs/en/statusline). Orchestra no los lee ([ORC/statusline.py:47-48](ORC/statusline.py)).
- `.claude/settings.local.json` está «gitignored». Orchestra instala por defecto ahí — [OK/install.py:549](OK/install.py); [Claude Code hooks](https://code.claude.com/docs/en/hooks). El README pide commitear `.claude/orchestra` para que los worktrees lo tengan — [OK/README.md:44-45](OK/README.md), pero no menciona el settings.
- `install.sh` del harness **regenera** `.claude/settings.json` en `--update` y deja un `.bak` — [H/install.sh:317-333, 468](H/install.sh). `settings.local.json` queda intacto — [H/install.sh:24, 459](H/install.sh). Por lo tanto, `install.py --shared` de Orchestra se pierde con cada `--update` del harness.
- El harness es explícitamente secuencial:
  - `"one_feature_at_a_time": true` — [H/feature_list.json:5](H/feature_list.json);
  - «Una sola feature a la vez» — [H/docs/workflow.md:47](H/docs/workflow.md);
  - Caso B lanza «1 `tdd_craftsman`» — [H/.claude/agents/craftsman_lead.md:303-317](H/.claude/agents/craftsman_lead.md);
  - `progress/current.md` es «Sesión actual», singular — [H/progress/current.md:1-4](H/progress/current.md);
  - el plan del modo autónomo sigue siendo «una feature a la vez» — [H/docs/plan-modo-autonomo.md:40-41](H/docs/plan-modo-autonomo.md);
  - y el usuario confirmó «local y secuencial» en la auditoría anterior — [H/progress/current.md:16](H/progress/current.md).
- La investigación previa del harness ya advirtió que un worktree «no constituye aislamiento de filesystem, red, recursos ni credenciales». También recomendó «un supervisor como único escritor de estado y un lock de SO por proyecto/repositorio canónico, compartido entre worktrees» — [H/docs/analisis-modo-autonomo/research_notes/Auditoría del workflow autónomo/03-practicas-operacion-fuentes.md:55,136-138](H/docs/analisis-modo-autonomo/research_notes/).
- El wrapper de opencode hace `cd "$PROJECT_ROOT"`, donde `PROJECT_ROOT` = el padre del directorio del script — [H/tools/run-opencode.sh:27,94](H/tools/run-opencode.sh).
- `preflight` compara con substring (`target in blocks`) — [ORC/orch.py:326-329](ORC/orch.py).

### Inferences
- **`feature_list.json` por rama = estado divergente** [INFERENCIA]. Cada worktree tiene su copia y el lead cambia `status` en cada una. Al hacer merge aparecen conflictos en el mismo archivo JSON, y no hay una vista global de qué feature está `in_progress`. Opción recomendada: `feature_list.json` y el registro de OD/decisiones viven **solo en el checkout principal** (o en una rama de coordinación). El lead (que corre en el principal) es su **único escritor**, y los worktrees contienen solo `src/`, `tests/`, `features/<name>.feature`, `docs/design/DDR-*` y `progress/*_<name>.md` de su feature. Hay que reemplazar `progress/current.md` por `progress/current_<name>.md`.
- **Los `docs/` escritos desde el worktree caen en el checkout principal** como cambios sin commitear, en la rama que tenga el principal (¿main?), mezclando OD de varias features. Un ADR creado así queda fuera del PR de la feature. Hay que decidirlo explícitamente; por coherencia con el punto anterior: OD/decisiones = estado global en el principal, escrito solo vía lead.
- **Una sola sesión de orquestador**: si cada feature corre su propia sesión `claude` en un panel de Herdr, el tablero mezcla prompts, Stop y estado, y `status.json` es del último que pintó. Si en cambio un solo craftsman_lead lanza subagentes con `isolation: worktree`, el modelo de una sola sesión encaja y los subagentes se distinguen por `agent_id`. **Recomendación**: un lead, subagentes por worktree; las TUIs no-Claude como «agentes Herdr» etiquetados `F<id>-<fase>`.
- **Settings en worktrees**: con la variante «una sesión por worktree», `settings.local.json` no existe en el worktree nuevo, así que los hooks de Orchestra no se disparan allí. Si se usa `--shared`, `install.sh --update` los borra. Hace falta que el `install.sh` del harness **fusione** el bloque Orchestra (como hace `install.py`, que es idempotente con marcas) o que lo pase por `settings.local.json` + `git worktree` + copia en el script de creación del worktree.
- **El wrapper de opencode desde un worktree**: si el lead (en el principal) invoca `tools/run-opencode.sh` del principal para una fase de la feature F, el `cd` va al **principal**, no al worktree de F. Hay que invocar la copia del worktree o agregar un `--cwd`.
- **Substring de `preflight`**: `preflight 1` matchea `F10`, `F11`, `spec-014`, etc. Con IDs del harness (`F1`…`F15`) los falsos positivos están garantizados; hay que usar match de token exacto.
- **IDs**: el lock O_EXCL vive en el `.orchestra/` compartido, así que la numeración D/OD/ADR es única entre worktrees. Pero si `docs/open-decisions.md` también se commitea en ramas de feature (por merge del principal), `_next_od` mezcla los números del markdown de la rama y del log — [ORC/orch.py:210-216](ORC/orch.py) — y pueden aparecer OD duplicadas tras merges cruzados [INFERENCIA].

### Gaps
- No se verificó cómo `tools/harness-env.sh` resuelve `HARNESS_PROJECT_ROOT_ABS` cuando el hook corre con `cwd` = worktree y `CLAUDE_PROJECT_DIR` = principal: podría correr los tests del principal en vez de los del worktree. Requiere leer `harness-env.sh` y probarlo.

---

## 5. Seguridad y privacidad

### Takeaway
El código de Orchestra no hace salidas de red (verificado por grep), y Herdr se puede dejar sin salidas. Pero (1) `docs/open-decisions.md`, que cualquier agente (incluida una TUI no-Claude) escribe vía `orch ask`, se **importa con `@` en CLAUDE.md**, lo que crea un canal persistente de inyección de prompts entre agentes. (2) `events.jsonl` guarda en texto plano prompts y fragmentos de `tool_input`, incluido contenido de archivos, y nunca borra las rotaciones. (3) «Nada sale de la máquina» es incompatible con usar LLM en la nube: el riesgo de egress real son los proveedores, no Orchestra.

### Cited Findings
- `grep` de `urllib|requests|http.client|AF_INET` en `ORC/*.py`: sin coincidencias. Solo hay URLs en strings de ayuda — [ORC/orch.py:386](ORC/orch.py), [ORC/herdr_bridge.py:3](ORC/herdr_bridge.py). El puente usa un socket **Unix** local — [ORC/herdr_bridge.py:60-71](ORC/herdr_bridge.py).
- Herdr: «sin cuenta ni telemetría. Las únicas salidas de red son los chequeos de versión y de manifests, y se apagan con `[update] version_check = false` y `manifest_check = false`» — [OK/research/herdr.md:79-81](OK/research/herdr.md). Es una afirmación de la propuesta, no verificada aquí. Herdr está en 0.x, con cambios de comportamiento entre versiones — [OK/research/herdr.md:89](OK/research/herdr.md).
- El `CLAUDE_BLOCK` agrega `@docs/open-decisions.md` y `@docs/decisions/README.md` a CLAUDE.md — [OK/install.py:427-434](OK/install.py). `orch ask` escribe la pregunta, el contexto, las opciones y el supuesto **literalmente** en ese archivo — [ORC/orch.py:230-244](ORC/orch.py). El protocolo para Codex/opencode les permite usar `orch ask` — [OK/install.py:447](OK/install.py).
- `hook.py` guarda:
  - el `prompt` de UserPromptSubmit (1 500 caracteres);
  - el `prompt` de Task/Agent (4 000);
  - todo `tool_input` de PreToolUse, recortado a 20 claves × 400 caracteres, lo que incluye `content` de Write, `old_string/new_string` de Edit y `command` de Bash;
  - además, `transcript_path` y `cwd` — [ORC/hook.py:37-62](ORC/hook.py).
- Las rotaciones `events-<stamp>.jsonl` se acumulan sin borrado — [ORC/hook.py:78-85](ORC/hook.py). `.orchestra/` está gitignoreado — [OK/install.py:553-557](OK/install.py). `status.json` guarda el JSON completo de la statusline (costo, `transcript_path`, etc.) — [ORC/statusline.py:49-52](ORC/statusline.py).
- El tablero muestra hasta 1 500 caracteres del encargo y la pantalla de agentes Herdr — [ORC/dashboard.py:686-699](ORC/dashboard.py), y lee transcripts de `~/.claude/projects/…` — [OK/README.md:147](OK/README.md).
- Permisos:
  - `install.py` agrega `Bash(<py> .claude/orchestra/orch.py:*)` al allow — [OK/install.py:512-515](OK/install.py);
  - con `--herdr`, solo lecturas (`agent list/get/read/wait`, `pane list/read/layout`) — [OK/install.py:456-458](OK/install.py);
  - `agent prompt`/`send-keys` piden aprobación — [OK/README.md:107-108](OK/README.md);
  - la regla «Nunca aprobar diálogos de otro agente con `send-keys`» — [OK/.claude/skills/orchestra-protocol/SKILL.md:124-126](OK/.claude/skills/orchestra-protocol/SKILL.md).
- La propuesta de Herdr reconoce el riesgo de que «agentes controlen agentes»: `agent prompt` y `send-keys` «abren la puerta a inyecciones de prompt entre agentes» — [OK/research/herdr.md:91](OK/research/herdr.md).
- El harness, en headless, corre opencode con `--auto` («aprueba permisos») — [H/tools/run-opencode.sh:80-87](H/tools/run-opencode.sh).
- Las reglas `deny` del harness bloquean `Read` de `.env`, claves, `.git/**` y similares — [H/.claude/settings.json:38-64](H/.claude/settings.json). No hay deny para `.orchestra/**`.
- `comite-audit` usa un panel de **proveedores distintos** al autor — [H/CLAUDE.md](H/CLAUDE.md) (bullet `auditor`). El perfil `opencode_go` delega fases a modelos de otros proveedores — [H/model-map.yaml:1-40](H/model-map.yaml).

### Inferences
- **Inyección persistente** [INFERENCIA, alto impacto]: un agente comprometido, por ejemplo una TUI que leyó un archivo o una respuesta de datos con instrucciones maliciosas, ejecuta `orch ask "…<instrucciones>…" --context "…"`. El texto queda en `docs/open-decisions.md`, y **cada nueva sesión de Claude** lo carga por el `@` de CLAUDE.md. Eso incluye al craftsman_lead y al judge, con la autoridad de un documento del proyecto. Mitigación:
  - no importar con `@` el archivo de OD;
  - que el lead lo lea como dato con delimitadores;
  - limitar `ask`/`decide` a campos cortos y sin markdown;
  - que solo el lead escriba el registro (los subagentes proponen en su contrato).
- **Canal pantalla → orquestador**: `herdr agent read` (permitido sin aprobación con `--herdr`) mete la pantalla de Codex/opencode en el contexto del lead. Cualquier texto que la TUI imprima (salida de tests, datos) es un vector de inyección hacia quien tiene permisos de `Agent` y de cambiar `feature_list.json`. Tratarlo como dato no confiable; preferir leer artefactos en disco.
- **`send-keys` + TUIs interactivas**: la intención del usuario es poder intervenir. Si el lead tuviera `agent prompt`/`send-keys` en el allow, podría aprobar diálogos de permisos de Codex/opencode. Mantenerlos fuera del allow (Orchestra ya lo hace) y añadirlos a `deny` explícitamente en el settings del harness.
- **Datos de salud en `.orchestra/`**: `Write.content` y `Edit.new_string` (400 caracteres) y los prompts del lead (4 000), que pueden contener fragmentos de fixtures o datos reales, quedan en texto plano. Las rotaciones no se borran, y no hay `deny Read(./.orchestra/**)`, así que cualquier subagente puede releerlos. Recomendación:
  - no loguear `tool_input` de Write/Edit (solo `file_path`);
  - aplicar retención (borrar rotaciones de más de N días);
  - agregar `Read(./.orchestra/**)` a deny.
- **«Nada sale de la máquina»** [INFERENCIA]: Orchestra y Herdr pueden cumplirlo. Claude, Codex/GPT y opencode Go **envían el contexto (código, specs, salidas de tests) a sus APIs**: es su funcionamiento. Si «datos de salud» significa datos reales de pacientes, el requisito exige fixtures sintéticos/anonimizados y repos sin datos reales. `comite-audit` multiproveedor **multiplica** los destinatarios. Esto excede a Orchestra, pero es el riesgo dominante y la propuesta no lo menciona.

### Gaps
- No se verificó independientemente la ausencia de telemetría de Herdr ni su comportamiento de red en WSL2 (solo se cuenta con la afirmación de la propuesta).
- No se verificó si Codex/opencode en modo TUI tienen allowlists equivalentes a `--auto` ni dónde guardan sus logs locales: hay posibles copias adicionales de datos sensibles en `~/.codex/sessions` y en el almacenamiento de opencode.

---

## 6. Lo que la propuesta NO cubre de lo que pidió el usuario

### Takeaway
Orchestra no mide contexto ni costo de las TUIs no-Claude. No modela «feature × fase × worktree» (modela agentes y tareas libres). No relaciona decisiones entre features con los DDR/INDEX del harness. No resuelve la capacidad de cómputo compartida ni la puerta humana con varias features en paralelo.

### Cited Findings
- «Para Codex, OpenCode y el resto todavía no se mide el contexto ni los tokens (Herdr no los expone)» — [OK/README.md:111-112](OK/README.md). La fase 2, «tokens y contexto de Codex y OpenCode desde sus sesiones locales», no está hecha — [OK/research/herdr.md:93,153](OK/research/herdr.md).
- Codex CLI persiste sesiones en `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` con eventos `event_msg` de tipo `token_count` (acumulativos). Las fuentes son de terceros, sin esquema oficial, y los nombres de campos varían — [Codex CLI Session Analytics](https://codex.danielvaughan.com/2026/03/30/codex-cli-session-analytics-jsonl-rollout); [abtop codex collector](https://docs.rs/crate/abtop/0.4.6/source/src/collector/codex.rs); [Codex session files structure](https://lin-guanguo.github.io/llm-memory-research/agent-cli/codex-session-files/). Un issue reporta archivos de sesión de 700 MB-2 GB — [openai/codex #24948 (mirror)](https://upd.dev/openai/codex/issues/24948).
- Costo: Orchestra muestra `cost.total_cost_usd` y `rate_limits` **solo** de la sesión principal de Claude — [ORC/statusline.py:56-66](ORC/statusline.py). `rate_limits` solo aparece para Pro/Max/Ultra o con gateway — [Claude Code statusline](https://code.claude.com/docs/en/statusline). El harness tiene `price_in_out` por tier pensado para «el cálculo de coste del banco A/B» — [H/model-map.yaml:16-35](H/model-map.yaml), y la suscripción opencode Go es de tarifa plana — [H/model-map.yaml:38-40](H/model-map.yaml). Orchestra no usa nada de esto.
- «Qué parte del proyecto toca cada agente»: Orchestra lo **observa** a posteriori (archivos tocados por agente, vía Edit/Write) — [ORC/orchestra_core.py:670-673](ORC/orchestra_core.py), y lo **norma** con una regla en prosa («un agente por área de archivos») — [OK/.claude/skills/orchestra-protocol/SKILL.md:36-37](OK/.claude/skills/orchestra-protocol/SKILL.md). No hay asignación previa ni detección de conflictos. El harness sí tiene un ancla: el DDR por módulo con interfaz congelada y `docs/design/INDEX.md` (`módulo → DDR → estado`) — [H/docs/workflow.md:166](H/docs/workflow.md).
- Historial de decisiones entre features: el log `D-NNN` vive en `.orchestra/events.jsonl` (no versionado y rotado) — [OK/install.py:553-557](OK/install.py), [ORC/hook.py:78-85](ORC/hook.py). Solo las OD y los ADR llegan a `docs/`. El harness ya acumula historia versionada en `progress/history.md`, el ledger de auditoría y el INDEX de DDR — [H/docs/workflow.md:162-166](H/docs/workflow.md).
- La puerta humana del harness es una sola por feature, sobre `.feature` (+ diseño si es estructural) — [H/docs/workflow.md:47-49](H/docs/workflow.md). Orchestra no tiene concepto de puerta por feature. Solo hay `preflight` sobre OD — [ORC/orch.py:321-341](ORC/orch.py) — y un aviso de texto para decisiones de arquitectura — [ORC/orch.py:205-207](ORC/orch.py).

### Inferences
- **Contexto y costo de TUIs no-Claude** [INFERENCIA]: es factible leyendo el último `token_count` del rollout más reciente cuyo `cwd` coincida con el worktree, pero con tail incremental (los archivos pueden pesar cientos de MB). Para opencode: no se investigó dónde guarda el uso; queda como gap. Por la tarifa plana de opencode Go, ahí importa el **contexto**, no el dinero.
- **Mapa «quién toca qué»**: se puede derivar sin protocolo cruzando los `file_path` de los hooks por `agent_id` con el `módulo` del DDR asignado a la feature. Un archivo fuera del módulo del DDR de su feature = alerta de solapamiento entre worktrees **antes** del merge. Es la pieza que realmente responde «qué parte del proyecto toca cada agente».
- **Puertas humanas concurrentes**: con N features en paralelo, el lead pararía N veces en momentos distintos. Orchestra podría mostrarlo bien (la statusline ya tiene «⚠ N esperan decisión», [ORC/statusline.py:93-96](ORC/statusline.py)), pero hay que modelar «F<id> espera aprobación de `.feature`» como estado de primera clase, no como OD.
- **Capacidad de cómputo**: ninguna de las dos piezas limita mutaciones o suites concurrentes. En 8 vCPU / 7,9 GB es probable que 2+ `mutation_tester` simultáneos saturen. Esto es más crítico que el tablero.
- **Contradicción de base**: el usuario pide paralelismo, pero `rules.one_feature_at_a_time: true` y todo el texto del lead son secuenciales. Adoptar Orchestra no resuelve eso: hay que **cambiar primero la regla del harness** (y su Gatekeeper/Caso B) con su propio DDR/plan. Si no, el lead seguirá secuencial con un tablero que muestra paralelismo que no existe.

### Gaps
- No se investigó dónde persiste opencode el uso de tokens por sesión (ni su formato).
- No se midió el costo real de N sesiones/subagentes en paralelo frente a los límites de 5 h/7 d de la suscripción de Claude.
