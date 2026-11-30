# Mecánica de ejecución paralela de features en una sola máquina (git worktrees + agentes IA)

Alcance: un solo desarrollador, WSL2, un "lead" de Claude Code coordinando N features
(spec → Gherkin → puerta humana → DDR → TDD → judge → mutación → cierre), proveedores
mezclados (Claude, Codex, opencode) como TUIs, todo local. Fecha de corte: 2026-11-12.
Unas 14 llamadas de herramienta; donde no hubo fuente primaria se marca en Gaps.

## 1. Git worktrees: costo de setup, colisiones, caches, hooks/.claude, limpieza, problemas conocidos por herramienta

### Takeaway
Los worktrees aíslan **archivos y HEAD/index**, nada más: puertos, bases de datos, proyectos de Docker Compose, caches y dependencias (node_modules/.venv) siguen compartidos o hay que duplicarlos. Claude Code tiene soporte nativo con reglas importantes (`.claude/worktrees/<name>`, `.worktreeinclude`, `${CLAUDE_PROJECT_DIR}` que NO sigue al worktree, aprobaciones de permisos compartidas, barrido de limpieza con locks) que la capa de coordinación tiene que respetar.

### Cited Findings
**Qué es compartido y qué es por worktree (git)**
- La config del repositorio es compartida por defecto: "By default, the repository `config` file is shared across all worktrees"; para config por worktree hay que activar `extensions.worktreeConfig` y escribir con `git config --worktree` (el archivo `config.worktree` se lee después de `.git/config`) — [git-worktree docs](https://git-scm.com/docs/git-worktree)
- Refs: "all pseudo refs are per-worktree and all refs starting with `refs/` are shared", salvo `refs/bisect`, `refs/worktree` y `refs/rewritten`; HEAD e index son por worktree — [git-worktree docs](https://git-scm.com/docs/git-worktree)
- `git worktree add` se niega a hacer checkout de una rama que ya está activa en otro worktree salvo con `--force`; `--detach` lo evita — [git-worktree docs](https://git-scm.com/docs/git-worktree)
- Si un worktree se borra sin `git worktree remove`, sus archivos administrativos se eliminan eventualmente (`gc.worktreePruneExpire`) o con `git worktree prune`; `git worktree lock --reason` evita el prune/move/remove; `git worktree repair` arregla enlaces tras mover directorios; `worktree.useRelativePaths` sirve si el repo y los worktrees se mueven juntos — [git-worktree docs](https://git-scm.com/docs/git-worktree)

**Comportamiento de Claude Code con worktrees (docs oficiales)**
- `claude --worktree <name>` crea `.claude/worktrees/<name>/` en una rama nueva `worktree-<name>`; se recomienda añadir `.claude/worktrees/` al `.gitignore`. Las ejecuciones interactivas requieren confianza en el workspace; `-p` se salta el chequeo — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- Base de la rama: `worktree.baseRef` = `"fresh"` (por defecto: rama por defecto del remoto, con fetch limitado a 5 s si no hubo fetch en 24 h) o `"head"` (HEAD local actual, incluidos commits sin pushear). No admite un nombre de rama; para partir de una rama concreta hay que usar `git worktree add` a mano — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- `.worktreeinclude` (sintaxis de `.gitignore`) copia al worktree nuevo archivos **ignorados por git** como `.env`; se aplica a `--worktree`, a los worktrees de subagentes y a la app de escritorio, pero NO cuando un hook `WorktreeCreate` reemplaza la lógica por defecto — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- "Hook paths don't follow the worktree": `${CLAUDE_PROJECT_DIR}` sigue apuntando al checkout principal donde arrancó la sesión; el campo `cwd` del JSON de entrada del hook sí es la raíz del worktree — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- Lo que comparten con el checkout principal: el `.git` (los commits escriben en el `.git` común; fuera del sandbox, correr `claude` en un subdirectorio del worktree puede fallar con `index.lock`), los plugins de proyecto, las **aprobaciones de permisos** ("Yes, don't ask again" se guarda en `.claude/settings.local.json` del checkout principal y vale para todos los worktrees) y las skills/agents/commands no trackeados (si el worktree no tiene `.claude/skills`, se cargan los del checkout principal; requiere v2.1.277+) — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- Un subagente con `isolation: worktree` toma sus archivos de instrucciones de la conversación principal, no de su worktree, y no carga el `CLAUDE.md`/`.claude/rules/` de la raíz del worktree aunque difieran en esa rama — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- Garantías de aislamiento: bloquea Edit/Write en el checkout principal, Bash con cwd en el principal, redirecciones de git (`git -C`, `GIT_DIR`, ...) y comandos cuya forma no puede verificar; pero "None of them tracks which files a shell command writes", así que un `cp` o una redirección de shell hacia el checkout principal NO se bloquea — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- Limpieza: al salir de una sesión interactiva, un worktree limpio sin nombre se elimina con su rama; con trabajo pendiente se pregunta. Las ejecuciones `-p` NO limpian y dejan su lock hasta un barrido posterior. Un barrido periódico elimina los worktrees de subagentes/sesiones en background más viejos que `cleanupPeriodDays` salvo que tengan trabajo; mientras un agente corre, Claude Code mantiene un `git worktree lock` sobre su worktree — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- Git LFS instalado con `--local` (o cualquier filter driver de `.git/config`) NO se ejecuta en los worktrees que crea Claude Code (quedan archivos puntero; hay que correr `git lfs pull`); `includeIf` en `.git/config` impide crear el worktree — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- Hooks `WorktreeCreate`/`WorktreeRemove` reemplazan la creación/limpieza por defecto (útil para poner los worktrees fuera de `.claude/worktrees/`) y deben imprimir la ruta creada; el directorio debe quedar fuera de cualquier repo — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)

**Otras herramientas**
- La app de Codex ejecuta "setup scripts" automáticamente al crear un worktree para cada thread nuevo (instalar dependencias, build), con variantes por plataforma y "actions" (dev server, tests); la config se guarda en una carpeta `.codex` que se puede commitear — [OpenAI Codex: Local environments](https://developers.openai.com/codex/app/local-environments)
- Según fuentes secundarias (sin verificar), Codex crea los worktrees en `$CODEX_HOME/worktrees` con HEAD detached y limpia automáticamente pasado un límite (~15) — [Daniel Vaughan: Codex worktree lifecycle](https://codex.danielvaughan.com/2026/04/11/codex-app-worktree-lifecycle-local-environments/); [Verdent guide](https://www.verdent.ai/guides/codex-app-worktrees-explained)
- Conductor usa `conductor.json` con `scripts.setup` al crear un workspace (mención secundaria; no encontré la doc oficial) — [Verdent guide](https://www.verdent.ai/guides/codex-app-worktrees-explained)

**Costos y colisiones en tiempo de ejecución (practicantes)**
- "Git worktrees solve filesystem isolation but not runtime isolation (port conflicts, shared databases, .env collisions)" — [Upsun: git worktrees for parallel AI coding agents](https://developer.upsun.com/posts/ai/git-worktrees-for-parallel-ai-coding-agents)
- Lista de lo que no se aísla: gems, node_modules, nombres de bases, bases de Redis, puertos, `tmp/` y archivos PID, logs; dos worktrees comparten el espacio de nombres de proyecto de Docker Compose y los contenedores se pisan — [Evergreen worktrees](https://personal-site-f28.pages.dev/writing/evergreen-worktrees); [dev.to rohansx](https://dev.to/rohansx/every-ai-agent-tool-creates-git-worktrees-none-of-them-make-worktrees-actually-work-3ae9)
- Arreglos citados: puerto determinista = puerto base + hash del nombre del worktree; `DB_NAME` por worktree; `COMPOSE_PROJECT_NAME` único; un `done` que para contenedores, libera el puerto y borra el worktree — [dev.to rohansx](https://dev.to/rohansx/every-ai-agent-tool-creates-git-worktrees-none-of-them-make-worktrees-actually-work-3ae9)
- Disco: 5 worktrees × 2 GB de node_modules ≈ 10 GB; un usuario de Cursor reportó 9,82 GB en 20 minutos; con symlinks a directorios pesados el autor estima ~12 GB → ~3,5 GB y el setup baja de 3-5 min a <10 s (cifras del propio autor) — [dev.to rohansx](https://dev.to/rohansx/every-ai-agent-tool-creates-git-worktrees-none-of-them-make-worktrees-actually-work-3ae9)
- **Contradicción**: otras fuentes desaconsejan symlinkear node_modules porque los agentes terminan compartiendo el árbol de dependencias y la resolución se rompe cuando uno cambia `package.json` — [búsqueda: noqta / Upsun / mindstudio](https://noqta.tn/en/blog/git-worktrees-parallel-ai-coding-agents-guide-2026)
- Higiene: worktrees de vida corta (crear → agente → merge → borrar), auditar con `git worktree list` y `git worktree prune` — [noqta guide 2026](https://noqta.tn/en/blog/git-worktrees-parallel-ai-coding-agents-guide-2026)
- Huecos por herramienta: Claude Squad crea worktrees sin instalar dependencias, Agent Deck no copia `.env` y los agent teams de Claude Code no symlinkean node_modules — [dev.to rohansx](https://dev.to/rohansx/every-ai-agent-tool-creates-git-worktrees-none-of-them-make-worktrees-actually-work-3ae9)

### Inferences
- Para este arnés: un script `worktree-up <feature>` idempotente (equivalente a `WorktreeCreate` o al setup script de Codex) que (a) cree el worktree desde una rama base explícita, (b) copie `.env`/config ignorada, (c) instale dependencias o haga hardlink (p. ej. pnpm store / `uv` cache) en lugar de symlinkear el directorio, (d) asigne PORT/DB_NAME/COMPOSE_PROJECT_NAME por hash y los escriba en un `.env.local` del worktree. Y un `worktree-down` simétrico.
- Usar caches compartidos con almacenamiento direccionado por contenido (store de pnpm, cache de uv/pip) en lugar de symlinkear `node_modules`/`.venv` resuelve la contradicción: se ahorra disco sin compartir el árbol mutable. (Inferencia: la ruta de pnpm/uv no se verificó en esta investigación).
- Los hooks del arnés (PostToolUse por test, Stop con la suite) deben leer `cwd` del JSON de entrada, no `${CLAUDE_PROJECT_DIR}`, o correrán los tests del checkout principal. Este es probablemente el bug más fácil de cometer.
- Las aprobaciones de permisos compartidas implican que un "don't ask again" concedido en un worktree vale para todos: conviene una allowlist curada en settings en vez de aprobaciones ad hoc.
- Los hooks de git (`$GIT_COMMON_DIR/hooks`) y `core.hooksPath` son comunes a todos los worktrees porque la config es compartida (inferencia a partir de que la config es compartida; la doc de git-worktree no lo dice explícitamente).
- Con mezcla de proveedores, cada uno pone los worktrees en otro lugar (`.claude/worktrees`, `$CODEX_HOME/worktrees`). El lead debería crear él mismo el worktree con `git worktree add` en una ruta canónica y arrancar cada TUI dentro, en lugar de depender del manejo de worktrees de cada herramienta.
- WSL2: conviene mantener repos y worktrees en el filesystem ext4 de Linux (no en `/mnt/c`) por rendimiento de I/O (conocimiento general; no verificado en esta sesión).

### Gaps
- No encontré documentación oficial sobre cómo opencode maneja los worktrees (ni si tiene un equivalente a `.worktreeinclude`).
- No hay mediciones independientes del costo en disco y tiempo de setup; las cifras son estimaciones de blogueros.
- No verifiqué la doc oficial de Conductor ni la de Vibe Kanban sobre su diseño de setup/run scripts.

## 2. Estado compartido entre pipelines paralelos (feature_list.json / progress)

### Takeaway
Un JSON único reescrito por N agentes es la peor opción (riesgo de lost updates y conflictos de merge entre ramas). Los diseños probados separan la **fuente de verdad del coordinador** (un único lugar fuera de los worktrees, con escritor serializado o lock) de los **artefactos por feature** (que viajan en la rama de la feature). SQLite en WAL o JSONL de solo-append con lock son las dos opciones locales razonables; Beads usa un híbrido.

### Cited Findings
- Beads (Yegge): la fuente de verdad es `.beads/issues.jsonl` commiteado en git; cada máquina tiene un SQLite local ignorado por git como cache; SQLite → JSONL tras cada operación CRUD (debounce de 5 s) y JSONL → SQLite cuando el JSONL es más nuevo (p. ej. tras un `git pull`) — [beads (pkg.go.dev)](https://pkg.go.dev/github.com/steveyegge/beads@v0.24.3); [VirtusLab: Beads give AI memory](https://virtuslab.com/blog/ai/beads-give-ai-memory/)
- La justificación de Beads es "branch not only code, but also the state of work (tasks)", pero el propio Yegge lo describe como "a crummy architecture (by pre-AI standards) that requires AI in order to work around all its edge cases", y los conflictos de merge del JSONL se resuelven con ayuda de IA — [VirtusLab](https://virtuslab.com/blog/ai/beads-give-ai-memory/); [Morph: Beads agent memory](https://www.morphllm.com/beads-agent-memory)
- El port a Rust (`br`) mantiene SQLite + JSONL pero quita las operaciones automáticas de git y el daemon en background — [beads_rust docs](https://docs.rs/crate/beads_rust/0.5.12)
- Agent teams de Claude Code: la lista de tareas compartida vive en `~/.claude/tasks/{team-name}/` (fuera del repo) y "Task claiming uses file locking to prevent race conditions"; los buzones son JSON por agente en `~/.claude/teams/{team}/inboxes/`; hay dependencias entre tareas con desbloqueo automático. Limitación: "Task status can lag", los compañeros a veces no marcan completadas sus tareas y bloquean a las dependientes — [Claude Code: Agent teams](https://code.claude.com/docs/en/agent-teams.md)
- SQLite WAL: "readers do not block writers and a writer does not block readers", pero "there can only be one writer at a time"; hay que estar preparado para `SQLITE_BUSY`; todos los procesos deben estar en el mismo host ("WAL does not work over a network filesystem") porque usa memoria compartida — [SQLite WAL](https://www.sqlite.org/wal.html)
- Append a archivos: O_APPEND garantiza que el seek al final y el write sean atómicos (los appenders concurrentes no se sobrescriben), pero la regla de no intercalado de PIPE_BUF (4096 bytes en Linux) es formalmente para pipes; para archivos regulares "often works, especially on Linux, this is not correct". Los lectores pueden ver escrituras rotas en ext4. Para garantías estrictas: `flock` entre procesos y registros autodelimitados (una línea por registro, bastante menos de 4 KB) — [nullprogram](https://nullprogram.com/blog/2016/08/03/); [Paul Khuong](https://pvk.ca/Blog/2021/01/22/appending-to-a-log-an-introduction-to-the-linux-dark-arts/); [two events, one mangled line](https://blog-570662.gitlab.io/two-events-one-mangled-line/)
- Gas Town: Beads gestiona todas las tareas; los "Convoys" agrupan tareas para los workers ("polecats"), el Mayor coordina y el Witness vigila el ciclo de vida de los polecats — [Gas Town repo](https://github.com/gastownhall/gastown); [cloudnativenow](https://cloudnativenow.com/features/gas-town-what-kubernetes-for-ai-coding-agents-actually-looks-like/)

### Inferences
- Recomendación para el arnés: **dos capas**.
  1. *Registro del coordinador* (qué features existen, fase, worktree, rama, dueño, locks de recursos), en el checkout principal o en `~/.harness/<repo>/`, escrito **solo por el lead** o vía un CLI con `flock`. Como formato: un `events.jsonl` de solo-append (feature_id, fase, estado, ts, actor), con `feature_list.json` derivado como vista materializada que regenera el lead. Así se audita fácilmente y nunca hay escrituras parciales en el estado actual.
  2. *Artefactos por feature* (`features/<name>.feature`, `progress/tdd_<name>.md`, `judge_`, `mutation_`, DDR) en la rama/worktree de la feature: tienen nombre propio, así que no generan conflictos al mergear y viajan con el código que justifican.
- Cuándo pasar a SQLite: si varios procesos (hooks, CLI de distintos proveedores) escriben el estado con frecuencia y se quieren consultas (p. ej. "qué features tocan `src/x`"). WAL más `busy_timeout` alcanza para un solo host. JSONL alcanza mientras el lead sea el único escritor real.
- Mover `progress/current.md` a uno por feature (`progress/<feature>/current.md`) elimina el hotspot de conflictos de merge. Un `progress/current.md` global sería un índice regenerado por el lead.
- git-notes: no encontré fuentes de practicantes que lo usen para estado de agentes; parece frágil (las notas no viajan con push/fetch por defecto, conocimiento general). No recomendado salvo para anotar commits con el veredicto del judge/mutación.

### Gaps
- No encontré benchmarks de SQLite frente a JSONL para este patrón concreto de agentes.
- No verifiqué el comportamiento de `flock` sobre el filesystem 9p/DrvFs de WSL (si el estado viviera en `/mnt/c`); en ext4 de WSL debería funcionar como en Linux (inferencia).

## 3. Integración: orden de merge, rebase, merge queue local, predicción de conflictos, DAG

### Takeaway
Hay que detectar los conflictos **antes** de que los agentes terminen (`git merge-tree --write-tree` entre pares de ramas, o herramientas como Grove), mergear por una cola serializada (estilo Bors/Refinery: rebase sobre main → gates → fast-forward) y serializar las features que tocan los mismos archivos o la misma interfaz congelada.

### Cited Findings
- `git merge-tree` hace un merge sin crear commits y sin leer ni escribir el working tree ni el index; `--quiet` sale temprano al primer conflicto; el modo `--write-tree` requiere git 2.38+. **Las fuentes difieren en el significado de los exit codes**, así que hay que verificarlo en la versión instalada — [git-merge-tree man](https://man7.org/linux/man-pages/man1/git-merge-tree.1.html); [cflx merge.rs](https://docs.rs/crate/cflx/0.6.20/source/src/vcs/git/commands/merge.rs)
- Conflux (cflx), un orquestador paralelo sobre worktrees, usa `git merge-tree --write-tree --merge-base` para simular merges — [cflx](https://docs.rs/crate/cflx/0.6.20/source/src/vcs/git/commands/merge.rs)
- Grove vigila los worktrees y analiza continuamente solapamientos por pares a nivel de archivo, hunk, símbolo, dependencia y esquema, y avisa qué ramas van a entrar en conflicto — [Grove](https://awesome.ecosyste.ms/projects/github.com%2Fnathandrake2406%2Fgrove)
- Gas Town "Refinery": una cola de merges por rig que agrupa merge requests, corre gates de verificación y mergea a main con una cola tipo Bors con bisección; los merges fallidos se aíslan y se corrigen o se re-despachan, y los conflictos se resuelven lanzando polecats nuevos — [Gas Town repo](https://github.com/gastownhall/gastown); [búsqueda: pyshine / heise](https://pyshine.com/Gas-Town-Multi-Agent-AI-Coding-Orchestration/)
- Claude Code reabre un worktree reutilizado reseteado a la rama por defecto solo si no tiene cambios ni commits propios o si su PR ya fue mergeado y la rama remota borrada — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- Agent teams: "Two teammates editing the same file leads to overwrites. Break the work so each teammate owns a different set of files"; para "sequential tasks, same-file edits, or work with many dependencies" es mejor una sola sesión — [Claude Code: Agent teams](https://code.claude.com/docs/en/agent-teams.md)

### Inferences
- Cola de merge local para el arnés (un proceso, un mutex): para la feature F con judge y mutación aprobados → `git rebase main` en su worktree → rerun de la suite completa (gate del Stop hook) → `git merge --ff-only` en main → marcar `done` → notificar a las demás features activas para que hagan rebase. Si el rebase da conflicto, la feature vuelve a TDD (no lo resuelve el lead).
- Re-mutar tras el rebase es caro; se puede limitar al diff de la feature (el `stryker-runner.sh` del repo ya trae scope por git diff) o saltear si el rebase no tocó archivos de la feature.
- Predicción barata y temprana: tras el DDR, la feature declara `owns: [glob...]` y `touches_interface: [...]`; el lead intersecta antes de lanzar TDD. Durante TDD, `git diff --name-only main...feature` por par, cada N minutos o en cada commit, más `git merge-tree` por par como alarma dura.
- Regla de serialización: si dos features comparten un archivo de una interfaz congelada por DDR, o una depende de la interfaz de la otra (arista del DAG), la dependiente no entra a TDD hasta que la otra se mergee. Lo demás puede ir en paralelo.

### Gaps
- No encontré documentación primaria detallada del algoritmo de Refinery (solo resúmenes secundarios).
- No hay datos empíricos de tasas de conflicto en función del número de agentes en paralelo.

## 4. Contención de recursos en una máquina: CPU/RAM, mutación, WSL2, límites de API

### Takeaway
La mutación es el trabajo dominante: Stryker por defecto usa casi todos los núcleos (`n-1`), así que dos corridas simultáneas saturan la VM de WSL2, que por defecto tiene solo el 50 % de la RAM de Windows. Hace falta un semáforo global para trabajos pesados (mutación = 1 a la vez, con `concurrency` explícito), timeouts más largos bajo carga y, en el plano de la API, considerar que todas las sesiones de Claude consumen el mismo cupo de 5 h/semanal.

### Cited Findings
- Stryker `concurrency` por defecto: `cpuCoreCount <= 4 ? cpuCoreCount : cpuCoreCount - 1`; `maxTestRunnerReuse` (reinicia cada worker tras n corridas, útil contra fugas de memoria; 0 = infinito); `timeoutMS` 5000 ("if you run Stryker on a busy machine"...) y `timeoutFactor` 1.5; `incremental` con `incrementalFile`; `tempDirName` `.stryker-tmp`; `inPlace` false — [StrykerJS configuration](https://stryker-mutator.io/docs/stryker-js/configuration/)
- mutmut 3: config en `[tool.mutmut]` (`paths_to_mutate`, `tests_dir`); guarda estado y mutantes en el directorio `mutants/`; la única fuente concreta de paralelismo encontrada es el flag `--max-children` (sin doc oficial detallada) — [mutmut PyPI](https://pypi.org/project/mutmut/); [mutmut docs](https://mutmut.readthedocs.io)
- WSL2 `.wslconfig` `[wsl2]`: `memory` por defecto = "50% of total memory on Windows"; `processors` = todos los lógicos; `swap` = 25 % de la memoria; `[experimental] autoMemoryReclaim` por defecto `dropCache` (también `gradual`/`disabled`); `sparseVhd`; aplica a todas las distros y requiere reiniciar la VM (`wsl --shutdown`, "regla de los 8 segundos") — [Microsoft Learn: wsl-config](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)
- `isolateDistroCgroup` (por defecto true, cgroup v2) — [Microsoft Learn: wsl-config](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)
- Límites de Claude: dos ventanas superpuestas (5 horas móviles + tope semanal de 7 días); Claude Code, claude.ai y Desktop consumen del mismo pool; las sesiones paralelas lo consumen más rápido; `/usage` muestra uso y resets. Son fuentes de terceros; Anthropic habría duplicado los límites en mayo de 2026 (sin verificar) — [Portkey: Claude Code limits](https://portkey.ai/blog/claude-code-limits); [claude-monitor guide (Oct 2026)](https://claude-monitor.com/claude-code-usage-limits); [verdent: limits doubled May 2026](https://fenji.verdent.ai/guides/claude-code-limits-doubled-may-2026)
- Los agent teams usan "significantly more tokens"; el costo crece linealmente con los compañeros activos; se recomiendan 3-5 compañeros y 5-6 tareas por compañero; la cache de prompts de un compañero in-process dura 5 min por defecto (`subagentPromptCacheTtl` = `1h` la extiende) — [Claude Code: Agent teams](https://code.claude.com/docs/en/agent-teams.md)

### Inferences
- Semáforo de recursos: un `flock` en `~/.harness/locks/mutation.lock` (1 slot) y `tests-heavy.lock` (k slots, con `flock` sobre k archivos o `sem` de GNU parallel). El `mutation_tester` adquiere el lock antes de lanzar Stryker/mutmut; los demás quedan en la cola con estado `waiting:mutation`.
- Fijar `concurrency` de Stryker explícitamente a ~`floor(processors/2)` cuando hay otros pipelines en TDD, y subir `timeoutMS` para evitar falsos "timeout = killed" bajo carga. Fijar `maxTestRunnerReuse` para contener la memoria.
- Dimensionar `.wslconfig` (`memory=`, `processors=`) con margen para Windows y para las TUIs; con `autoMemoryReclaim=gradual` o `dropCache` la VM devuelve la cache al host. Ver "memoria disponible" y abortar el lanzamiento de una mutación si está por debajo de un umbral (el `stryker-runner.sh` del repo ya trae techos de memoria según el commit 48909af).
- El `.stryker-tmp`/`mutants/` vive dentro de cada worktree: hay que añadirlos al barrido de limpieza; el modo incremental por worktree evita repetir todo tras un rebase.
- Presupuesto de API: el lead debería llevar un contador de sesiones activas por proveedor y no lanzar nuevas fases opus si `/usage` (u otro equivalente) está cerca del tope; repartir las fases baratas (gherkin/tdd/mutación) hacia opencode/Codex, como ya hace `model-map.yaml` en modo híbrido, es la palanca principal.

### Gaps
- No encontré cifras oficiales de Anthropic de los límites vigentes a nov-2026 ni de cómo se cuentan los subagentes frente a las sesiones paralelas.
- No encontré la doc oficial del paralelismo de mutmut 3 (`--max-children`, valor por defecto).
- No hay datos sobre el consumo real de RAM de Stryker por worker.

## 5. La puerta humana como cuello de botella: lotes, notificaciones, límites de WIP

### Takeaway
Por la ley de Little (WIP = throughput × tiempo de ciclo), si la capacidad de aprobación humana es fija, agregar agentes solo infla la cola y el tiempo de ciclo. El límite de WIP debe salir de la tasa de la etapa humana: `WIP_max = λ_humano × W_objetivo`, y el despacho de agentes se bloquea cuando la cola de aprobaciones pendientes llega al tope.

### Cited Findings
- Tiempo de ciclo = WIP / throughput; añadir código sin capacidad de review sube el WIP y estira cada PR — [dev.to pickuma](https://dev.to/pickuma/why-ai-wont-make-your-engineering-processes-faster-and-what-actually-does-59o2)
- Mecanismo concreto: contar los items pendientes de aprobación y bloquear el despacho de agentes cuando el conteo llega al tope — [developertoolkit.ai: review queue](https://developertoolkit.ai/en/teams/review-queue/)
- Dimensionar el tope desde la capacidad aguas abajo: `WIP_max = λ_review × W_target` (ej.: 6 cambios/día con objetivo de 1 día) — [antigravitylab: WIP cap design](https://antigravitylab.net/en/articles/agents/antigravity-cli-speedup-review-bottleneck-wip-cap-design)
- SDD ayuda si mejora el "review packet" y detecta la dirección equivocada antes del código; recomiendan que los agentes preparen paquetes de review, resalten riesgos y partan en lotes pequeños — [scrum.org: AI coding made code review the bottleneck](https://www.scrum.org/resources/blog/ai-coding-made-code-review-bottleneck-now-what)
- Dos modos de falla: todo rebota a revisión humana, o todo avanza sin supervisión — [scrum.org](https://www.scrum.org/resources/blog/ai-coding-made-code-review-bottleneck-now-what)
- Se reporta que el review promedio pasó de 7,03 a 10,48 días (paper atribuido a Harvard, sin verificar contra la fuente primaria) — [TechRadar](https://techradar.com/pro/ai-agents-are-great-at-writing-new-code-but-then-the-human-bottleneck-slows-everything-down)
- Agent teams: las peticiones de permisos de los compañeros suben al lead y generan fricción; se recomienda preaprobar operaciones comunes — [Claude Code: Agent teams](https://code.claude.com/docs/en/agent-teams.md)

### Inferences
- En este pipeline hay una sola puerta humana dura (Gherkin + opción de diseño estructural, en un mismo mensaje). Es la etapa con λ más baja. Regla: no lanzar `spec_partner` para una feature nueva si ya hay ≥ K features en `awaiting_approval` (K ≈ 2-3 para un solo humano).
- Agrupar aprobaciones: el lead junta en un solo "paquete de aprobación" las features listas (por feature: escenarios, diff respecto al spec, riesgos, opción de diseño) y notifica una vez (notificación de escritorio de Windows vía `powershell.exe`/toast, o el hook `Notification` de Claude Code). Esto reduce los cambios de contexto del humano.
- Mientras una feature espera aprobación, su worktree no consume CPU ni API: aceptable como cola. El costo real es la deriva respecto a main; conviene crear el worktree **después** de la aprobación (spec/Gherkin pueden vivir en main o en una rama ligera).
- Pull en lugar de push: el lead solo arranca TDD de la siguiente feature cuando se libera un slot de WIP de implementación (Kanban), no cuando llega la aprobación.

### Gaps
- No encontré literatura primaria (Reinertsen, "Principles of Product Development Flow") consultada directamente en esta sesión; la aplicación de la ley de Little viene de blogs de practicantes.
- No hay datos empíricos de un WIP óptimo para un solo desarrollador con agentes.

## 6. "En qué parte del proyecto trabaja cada agente": mapas de archivos tocados, ownership, detección temprana de solapamiento

### Takeaway
La forma confiable es combinar **ownership declarado** (globs del DDR o la spec, antes de codear) con **observación real** (diff por rama, o hooks PostToolUse de Edit/Write que registran rutas) y **simulación de merge** por pares. Las herramientas existentes (Grove, cflx) hacen el análisis por pares; los docs de Claude Code recomiendan particionar por archivos.

### Cited Findings
- "Avoid file conflicts. Two teammates editing the same file leads to overwrites. Break the work so each teammate owns a different set of files" — [Claude Code: Agent teams](https://code.claude.com/docs/en/agent-teams.md)
- Grove: solapamientos por pares a nivel de archivo, hunk, símbolo, dependencia y esquema entre worktrees, de forma continua — [Grove](https://awesome.ecosyste.ms/projects/github.com%2Fnathandrake2406%2Fgrove)
- Patrón de ownership e isolation por worktree con propiedad explícita de archivos — [codeongrass: worktree isolation ownership](https://codeongrass.com/blog/parallel-coding-agents-worktree-isolation-ownership/); [dev.to sahil_kat](https://dev.to/sahil_kat/how-to-keep-parallel-coding-agents-from-stepping-on-each-other-e5g)
- Las comprobaciones de aislamiento de Claude Code no rastrean los archivos que escribe un comando de shell (cp, redirecciones) — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)
- El JSON de entrada de los hooks incluye `cwd` (raíz del worktree) — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)

### Inferences
- Mapa en vivo barato: un hook PostToolUse (matcher Edit|Write|NotebookEdit) que hace append de `{feature, path, ts}` a `~/.harness/touches.jsonl` (líneas cortas, O_APPEND + flock). El lead (o un comando `harness overlap`) cruza ese archivo con los `owns:` declarados y alerta si alguien escribe fuera de su partición. Como los comandos de shell escapan al hook, hay que complementarlo con `git diff --name-only main...<rama>` (incluye archivos no trackeados vía `git status --porcelain` en el worktree).
- Para Codex/opencode, que no comparten los hooks de Claude, la fuente común es git: diff por rama y `git merge-tree` por pares. Es agnóstico al proveedor.
- El DDR ya "congela la interfaz": añadirle un campo `files_owned` y `files_read_only` da la partición declarada gratis y la puede verificar el judge.

### Gaps
- No pude revisar en detalle el código de Grove (solo el README vía un agregador); no sé su madurez.

## 7. Gestión de contexto de un lead de larga vida que coordina muchas features

### Takeaway
El lead debe ser "delgado": no leer el detalle de las features, solo punteros a archivos y el estado del registro. Los docs de Claude Code y la experiencia de Gas Town convergen en esto: los workers tienen su propio contexto, el estado vive en disco y el coordinador se puede reiniciar sin pérdida.

### Cited Findings
- Los compañeros "don't inherit the lead's conversation history"; reciben el prompt de spawn y cargan CLAUDE.md/MCP/skills; las notificaciones de idle llevan la respuesta final del compañero al lead — [Claude Code: Agent teams](https://code.claude.com/docs/en/agent-teams.md)
- Limitaciones: `/resume` no restaura a los compañeros in-process; el lead es fijo; "The lead can stop early too"; a veces el lead implementa en vez de esperar — [Claude Code: Agent teams](https://code.claude.com/docs/en/agent-teams.md)
- Los subagentes leen en su propia ventana de contexto y devuelven un resumen para mantener limpio el contexto principal — [Claude Code: Common workflows](https://code.claude.com/docs/en/common-workflows)
- Gas Town separa roles: el Mayor coordina, el Witness vigila el ciclo de vida de los workers y el Deacon hace patrullas en background; los polecats son efímeros — [Gas Town repo](https://github.com/gastownhall/gastown); [cloudnativenow](https://cloudnativenow.com/features/gas-town-what-kubernetes-for-ai-coding-agents-actually-looks-like/)
- Al reanudar una sesión que terminó dentro de un worktree, Claude Code la devuelve a ese worktree y verifica su identidad git; con `-p` y el SDK aborta en lugar de seguir sin aislamiento — [Claude Code: Worktrees](https://code.claude.com/docs/en/worktrees.md)

### Inferences
- Patrón para el arnés: el lead solo conserva en contexto (a) el registro/vista de `feature_list` (una línea por feature: fase, worktree, bloqueo), (b) la cola de eventos no procesados. Todo lo demás son rutas. Cada evento de un worker es un contrato de 4 campos (`status/artifact/risks/next`) que ya define el Gatekeeper; el lead nunca lee el artefacto completo salvo que haya `blocked`.
- Hacer el lead **reiniciable**: si el estado completo está en `events.jsonl` y en los artefactos, un `/clear` o una sesión nueva reconstruye todo leyendo la vista. Esto es más robusto que confiar en la compactación.
- Separar la función de "Witness" (vigilar procesos y worktrees, locks huérfanos, tiempo sin progreso) en un script o `/loop` barato (haiku) en lugar de gastar contexto opus del lead en polling.
- Con TUIs interactivas de distintos proveedores, el lead no puede "esperar" a un TUI de Codex; el contrato tiene que ser un archivo (el worker escribe `progress/<feature>/status.json` al terminar) y el lead lo observa (Monitor o hook). El patrón de buzón JSON de agent teams (`~/.claude/teams/.../inboxes/*.json`) es el precedente oficial.

### Gaps
- No encontré guías oficiales específicas sobre la compactación de un lead de muy larga duración con muchos workers.
- No verifiqué la doc de "cross-session messaging" de Claude Code (podría ser el canal nativo entre la sesión lead y sesiones en worktrees).
