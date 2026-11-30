# Herramientas alternativas para correr y supervisar varios agentes de código en paralelo (multi-proveedor), a 2026-11-12

> Restricciones del usuario: un solo usuario, local en WSL2, nada sale de la máquina (datos de salud), un worktree por feature, pipeline disciplinado orquestado por un "lead" de Claude Code, agentes no-Claude (Codex CLI, opencode) como TUIs interactivas observables, visibilidad de estado + tokens/contexto + tarea + archivos tocados + progreso/historial de decisiones.
>
> Nota de método: 20 llamadas de búsqueda/fetch. Lo marcado **[NO VERIFICADO]** viene de conocimiento previo o de una sola fuente secundaria y no lo confirmé con fuente primaria en esta sesión.

## Tabla comparativa (resumen)

| Herramienta | Licencia | Madurez / actividad | WSL/Linux | Multi-proveedor (Claude/Codex/opencode) | Detección de estado | Worktrees | Tokens/contexto | Egreso de red | API para un lead | Estilo |
|---|---|---|---|---|---|---|---|---|---|---|
| **Herdr** | Apache-2.0 | v0.9.5 (14-oct-2026), pre-1.0, ~456 issues abiertos, 1 desarrollador; Thoughtworks Radar "Assess" (nov-2026) | Linux sí; Windows nativo beta; WSL2 se usa (hay un bug abierto específico) | Sí, con integración de primera parte para los tres | Proceso + lectura de pantalla con manifiestos; las integraciones (hooks) tienen prioridad | Sí (`worktree.create/open/remove` en la API) | **No** | Solo chequeo de manifiestos a herdr.dev (se puede apagar) | Socket JSON local, eventos, `agent.prompt`/`agent.read` | Multiplexor terminal, orquestable por agente |
| **tmux + hooks propios** | ISC (tmux) | Maduro (18+ años) | Sí | Lo que tú cablees | Lo que tú cablees (hooks de Claude; Codex/opencode por scraping o eventos) | Manual / script | Vía OTel | Ninguno | `send-keys`/`capture-pane` | Hazlo tú mismo |
| **Claude Code agent teams** | Propietario (CLI) | Experimental, flag `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` | Sí; los paneles divididos necesitan tmux (no Windows Terminal) | **Solo Claude** | Nativo (panel de agentes, idle notifications, hooks `TeammateIdle`/`TaskCompleted`) | Worktrees nativos de Claude Code; teams sin worktree por defecto | OTel de Claude Code (por main/subagent) | API de Anthropic (inevitable con Claude) | Interno (lead = sesión principal) | Orquestado por lead |
| **Claude Squad** | AGPL-3.0 | ~8.8k★ | tmux, Linux probable (WSL no documentado) | Claude, Codex, Gemini, Aider (opencode/Amp según la descripción) | No documentado | Sí (tmux + worktree por instancia) | No | No descrito | No (TUI humana) | Gestor humano en terminal |
| **Vibe Kanban** | Apache-2.0 | Bloop cerró el 10-abr-2026; comunidad, v0.1.45 (sep-2026) | Web local (npx) | 10+ agentes | Proceso hijo / logs | Sí | Parcial [NO VERIFICADO] | Hoy "totalmente local" tras el cierre | MCP/HTTP [NO VERIFICADO] | Kanban humano |
| **Conductor** | Propietario | Activo | **Solo macOS** (Linux/Windows "planeados") | Claude, Codex, Cursor | — | Sí | — | — | — | App de escritorio humana → **descartada** |
| **Crystal → Nimbalyst** | Crystal MIT [NO VERIFICADO]; Crystal deprecado | Renombrado | Escritorio (Electron) | Claude + Codex | — | Sí | — | — | — | Escritorio humano |
| **Gas Town + beads** | [NO VERIFICADO] (Go) | Experimental, "100% vibecoded" | Linux (tmux) | Sobre todo Claude | Hooks/beads respaldados en git | Sí | No | — | CLI `gt`/`bd` | Orquestación autónoma masiva |
| **opencode serve** | MIT | Activo | Sí | Cualquier proveedor de opencode | API OpenAPI / eventos de sesión | No (uno por proyecto) | Por sesión [NO VERIFICADO en esta sesión] | Local (con auth básica opcional) | HTTP OpenAPI + `opencode attach` | Primitiva del runtime |
| **TMA1** | Apache-2.0 | Nuevo | Binario Go | Claude Code, Codex (opencode no) | N/A (observabilidad) | N/A | **Sí** (tokens, coste, tool calls) | Ninguno, sube nada | SQL | Observabilidad |
| **AI Observer** (tobilg) | [NO VERIFICADO] | — | Binario único | Claude Code, Codex, Gemini CLI | N/A | N/A | Sí; importa sesiones históricas | Local | OTel | Observabilidad |
| **OTel → Prometheus/Grafana local** | OSS | Maduro | Docker en WSL | Claude Code + Codex nativos; opencode solo con wrapper | N/A | N/A | Sí | Ninguno si es local | PromQL | Observabilidad |
| **Langfuse self-host / Arize Phoenix** | MIT / ELv2 [NO VERIFICADO] | Maduros | Docker | Vía OTel | N/A | N/A | Sí (trazas) | Local si es self-host | API | Observabilidad (más pesada) |
| Terragon, Codex cloud, Devin, etc. | — | — | — | — | — | — | — | **Nube**: excluidos por los datos de salud | — | — |

Mencionadas pero **no investigadas** en esta sesión (sin datos verificados): Sculptor (Imbue), uzi, workmux, cmux, ccmanager, opcode / Claude Code UI, Superset, Orca, T3 Code, Paseo, plugins de Zellij, la app multiagente de OpenAI Codex. Thoughtworks cita T3 Code, Orca y Paseo como alternativas con GUI a Herdr ([Thoughtworks Radar](https://www.thoughtworks.com/radar/tools/herdr)).

---

## ¿Hay alguna herramienta que ya muestre "estado + tokens + tarea + archivos tocados" en local para Claude, Codex y opencode?

### Takeaway
No. No encontré ninguna herramienta que junte las cuatro dimensiones para los tres agentes. Herdr cubre el **estado**, y desde la v0.9 los **worktrees**, pero no muestra tokens. Los stacks OTel locales (TMA1, AI Observer, Grafana) cubren **tokens/coste/tool calls** de Claude Code y Codex, pero no de opencode de forma nativa. La **tarea** y el **historial de decisiones** tendrían que salir de los artefactos propios del arnés (`feature_list.json`, `progress/*.md`), y los **archivos tocados**, de `git diff` por worktree.

### Cited Findings
- La documentación de agentes de Herdr no habla de tokens LLM ni de ventanas de contexto. "Token" solo aparece como metadato de pane de solo visualización (`--token summary=indexing`) — [Herdr docs: agents](https://herdr.dev/tui/docs/agents/)
- Las notas de release de Herdr hasta la v0.9.5 no mencionan mostrar tokens ni uso — [Herdr releases](https://github.com/herdrdev/herdr/releases)
- Claude Code exporta métricas OTel de tokens por tipo (input/output/cacheRead/cacheCreation), modelo y `query_source` (main/subagent/auxiliary) — [developertoolkit.ai](https://developertoolkit.ai/en/ecosystem/observability/agent-telemetry/) (fuente secundaria)
- Grafana tiene un dashboard comunitario (ID 25645) que cubre Claude Code, Codex CLI y Gemini CLI con tokens, coste estimado, latencia y errores, y otro específico para Codex (ID 24202) — [Grafana 25645](https://grafana.com/grafana/dashboards/25645-ai-cli-tools-overview/)
- TMA1 es un binario Go con base de datos embebida que guarda en `~/.tma1/` y "no sube nada". Recibe OTLP en `localhost:14318` y soporta Claude Code (métricas + logs) y Codex (logs + trazas + métricas). opencode no figura, y la página no menciona archivos tocados. Licencia Apache-2.0 — [blog.fnil.net](https://blog.fnil.net/local-observability-tool-for-coding-agents); repo [tma1-ai/tma1](https://github.com/tma1-ai/tma1)
- AI Observer es un backend OTel de binario único que soporta Claude Code, Gemini CLI y Codex CLI e importa archivos de sesión históricos — [awesome.ecosyste.ms](https://awesome.ecosyste.ms/projects/github.com%2Ftobilg%2Fai-observer) (fuente secundaria)
- No encontré export OTel nativo confirmado en opencode. Una referencia sugiere envolver el proceso con un hook OTel como workaround — síntesis de búsqueda; ver [o11y-dev skill](https://tessl.io/registry/o11y-dev/opentelemetry-skill/0.5.3/files/references/ai-agents.md)
- opencode expone `opencode serve`, un servidor HTTP con especificación OpenAPI al que se pueden conectar varios clientes (incluida la TUI con `opencode attach http://localhost:4096 --session <id>`). Puerto 4096 por defecto y auth básica opcional con `OPENCODE_SERVER_PASSWORD` — [opencode docs: server](https://opencode.ai/docs/server/), [opencode CLI](https://opencode.ai/docs/en/cli)
- Agent teams de Claude Code tiene una lista de tareas compartida con estados pending / in progress / completed y dependencias. Se guarda en `~/.claude/tasks/{team-name}/` — [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams)

### Inferences
- La composición más realista para un entorno 100 % local sería:
  1. Herdr (o tmux) para el estado y las TUIs observables.
  2. OTel local (TMA1, o Collector + Prometheus/Grafana) para los tokens de Claude y Codex.
  3. opencode medido por su API de sesión (`opencode serve`) o por los logs de su proveedor.
  4. "Archivos tocados" calculados con `git diff --stat` por worktree.
  5. Tarea y decisiones leídas de los archivos `progress/` del arnés.

  Una vista unificada exigiría un pequeño agregador propio que lea las cinco fuentes.
- El contexto consumido por sesión (no solo los tokens acumulados) es lo más difícil de conseguir de forma uniforme. Claude Code lo da por la statusline/hooks. Para Codex y opencode habría que leer sus logs o su API de sesión.

### Gaps
- No verifiqué si `opencode serve` expone tokens o contexto por sesión en su OpenAPI. Hay que revisar `/doc` en una instancia local.
- No verifiqué si Vibe Kanban (comunidad) muestra tokens, ni su política de telemetría actual.
- No encontré ninguna herramienta que muestre "archivos tocados por agente" en vivo, salvo las vistas de diff por worktree de las apps de escritorio (Conductor, Nimbalyst), que no cumplen las restricciones.

---

## ¿Qué aporta Herdr que tmux + hooks no da, y viceversa? ¿Cuáles son sus fallos reales?

### Takeaway
Herdr aporta, ya hecho:
- detección de estado working / blocked / idle / done para unos 14+ agentes, con integraciones de primera parte para Claude Code, Codex y opencode;
- una API de socket JSON con eventos (`pane.agent_status_changed`) y primitivas para el lead (`agent.start`, `agent.prompt`, `agent.read`, `worktree.create`);
- persistencia de sesiones y reanudación nativa.

tmux aporta madurez, estabilidad, ecosistema y control total. Además, Claude Code agent teams ya usa tmux para sus paneles divididos.

Los riesgos de Herdr:
- pre-1.0, con cambios incompatibles (la v0.9.2 rompió una API);
- un solo desarrollador (bus factor 1);
- 456 issues abiertos;
- detección por pantalla que puede devolver `idle` ante prompts desconocidos;
- eventos no durables;
- un bug abierto de WSL2 con rutas `/mnt/c`;
- no muestra tokens.

### Cited Findings
- Herdr es un binario Rust único, "the runtime your coding agents live on", licencia Apache-2.0, y soporta Claude Code, Codex, Cursor, opencode y Grok sin envolverlos ("doesn't wrap or replace them") — [GitHub herdrdev/herdr](https://github.com/herdrdev/herdr). La página mostraba unas 50.5k estrellas, mientras otras fuentes citan entre 19k y 38k: el número es inconsistente entre fuentes — [búsqueda: linuxlinks/bitdoze/otros](https://www.linuxlinks.com/herdr-terminal-based-agent-multiplexer/)
- **Versión**: v0.9.5 publicada el 14-oct-2026 (hotfix de la v0.9.4 del 13-oct). La v0.9.3 es del 29-sep. Hay builds "Preview" intermedios. La v0.9.2 es la única marcada como rompedora: "The Herdr-specific pane graphics API is gone" — [Herdr releases](https://github.com/herdrdev/herdr/releases). La afirmación "v0.9.x" **queda verificada**.
- **Detección de estado**: Herdr localiza el proceso del agente en el pane y "reads their state from what they draw on screen". Unos manifiestos de detección mapean lo que ve a idle / working / blocked. Si hay integración, sus reportes sustituyen la lectura de pantalla. Los manifiestos se actualizan de forma remota desde herdr.dev y admiten overrides locales en `~/.config/herdr/agent-detection/<agent>.toml` — [Herdr docs: agents](https://herdr.dev/tui/docs/agents/)
- **Integraciones**: `claude`, `codex` y `opencode` existen como integraciones, y opencode también reporta estado — [Herdr docs: agents](https://herdr.dev/tui/docs/agents/). Se instalan con `herdr integration install <agent>`; la de Claude usa hooks como `SessionStart` — [bitdoze review](https://www.bitdoze.com/herdr-agent-multiplexer/)
- **Fallos de detección documentados por el propio proyecto**:
  - `blocked` solo se marca si la pantalla coincide con una UI de aprobación conocida; si no, cae a `idle`. Prompts nuevos pueden verse como `idle`, y una automatización que confíe en `idle` "could type into an approval dialog".
  - Los wrappers ocultan el proceso real. Se puede usar `HERDR_AGENT=<agent>`, pero no funciona si solo se fija dentro de una VM o un contenedor.
  - No inspecciona tmux anidado.
  - Algunos agentes muestran `idle` con trabajo en segundo plano.

  Fuente: [Herdr docs: agents](https://herdr.dev/tui/docs/agents/)
- **Socket API**:
  - JSON delimitado por líneas sobre socket Unix (`~/.config/herdr/herdr.sock`), o named pipe en Windows.
  - Métodos: `pane.split`, `agent.start`, `pane.send_keys`, `pane.send_text`, `agent.prompt`, `pane.read`, `agent.read`, `pane.wait_for_output`, `events.subscribe`, `session.snapshot`, `agent.list`.
  - Eventos: `pane.agent_status_changed`, `pane.agent_detected`, `pane.output_matched`, `worktree.created/opened/removed`.
  - **Los eventos no son durables**: si el suscriptor se atrasa, recibe `events_lost` y debe reconciliar con `session.snapshot`.
  - No documenta autenticación, más allá de ser un socket local.

  Fuente: [Herdr docs: socket API](https://herdr.dev/tui/docs/socket-api/)
- **Worktrees**: `worktree.create` crea el checkout y devuelve workspace, tab, pane raíz y registro. `worktree.remove` ejecuta `git worktree remove` sin borrar la rama — [Herdr docs: socket API](https://herdr.dev/tui/docs/socket-api/). La v0.9.4 añadió que los grupos de worktrees sobreviven a checkouts temporalmente no disponibles — [Herdr releases](https://github.com/herdrdev/herdr/releases). Afirmación **verificada**.
- **SSH / máquinas remotas**: admite máquinas SSH guardadas combinadas con trabajo local, con "a combined agent list and independent reconnects" — [GitHub herdr](https://github.com/herdrdev/herdr). Afirmación **verificada**.
- **WSL**: ni la documentación ni las releases tienen notas específicas de WSL. Windows nativo está en beta. Hay un issue abierto (#5925): "WSL2 drops the `/mnt/c` prefix from saved pane directories, so panes show as unavailable after restart", lo que confirma que se usa en WSL2 pero con aristas — [Herdr issues](https://github.com/herdrdev/herdr/issues). El soporte WSL queda **parcialmente verificado** (funciona, pero sin soporte documentado).
- **Otros issues abiertos relevantes** (primera página; 456 abiertos en total):
  - #4649: el daemon compartido de Codex 0.157 rompe las sesiones por pane y las variables `HERDR_*` (pendiente de upstream). **Esto afecta directamente a Codex.**
  - #5910: el límite de pegado antes de Enter solo funciona para Codex, así que los prompts largos a otros agentes quedan sin enviar. **Afecta a `agent.prompt` hacia opencode.**
  - #5935: el cliente deja de repintar durante segundos tras peticiones de foco por la API.
  - #5966 / #5934: fallos de detección con agentes menos comunes.

  Fuente: [Herdr issues](https://github.com/herdrdev/herdr/issues)
- **Egreso de red**: la única salida documentada es el chequeo de actualizaciones de manifiestos a herdr.dev, que se apaga con `[update] manifest_check = false` — [Herdr docs: agents](https://herdr.dev/tui/docs/agents/). No encontré mención de telemetría de uso en la documentación ni en las releases.
- **Persistencia**: tras reiniciar el servidor o la máquina, restaura el layout y puede reanudar sesiones de los agentes soportados, pero los procesos originales no sobreviven — [GitHub herdr](https://github.com/herdrdev/herdr)
- **Review independiente** ([bitdoze](https://www.bitdoze.com/herdr-agent-multiplexer/), jul-sep 2026):
  - en contra: pre-1.0, "breaking changes are possible", "Bus factor is 1", "text rendering delay with many panes open" (reportado en HN), sin sandboxing ("Agents run with your user permissions"), sin equivalente a tmux-resurrect ni plantillas tipo tmuxinator, precio comercial solo por email;
  - a favor: llama a la barra lateral de estado "the killer feature tmux and Zellij can't match", y reconoce a tmux su estabilidad y ecosistema.
- **Thoughtworks Technology Radar Vol. 35 (4-nov-2026)**: Herdr en **Assess**. "Teams managing parallel agents should assess Herdr if they want persistent sessions" — [Thoughtworks Radar](https://www.thoughtworks.com/radar/tools/herdr)
- **Plugins**: "local executable workflow plugins with manifest actions and event hooks" — [Herdr docs](https://herdr.dev/docs/)

### Inferences
- **Lo que Herdr ahorra frente a tmux + hooks**:
  - mantener scrapers de pantalla para Codex y opencode;
  - un bus de eventos de estado;
  - crear worktrees ligados a un workspace;
  - `agent.prompt` / `agent.read` con espera incorporada.

  Con tmux, el estado de Claude es fiable por sus hooks, pero el de Codex y opencode habría que inferirlo leyendo `capture-pane`, que es justo el trabajo que Herdr ya mantiene en sus manifiestos.
- **Lo que tmux da y Herdr no**:
  - estabilidad probada;
  - ningún proceso de terceros entre el lead y las TUIs;
  - compatibilidad directa con el modo split-pane de agent teams de Claude Code (que requiere tmux o iTerm2; Herdr no figura);
  - cero riesgo de cambios rompedores.
- **Para un lead automatizado, el fallo más peligroso** es el falso `idle` ante un diálogo de aprobación desconocido, porque el lead podría escribir dentro de una aprobación. Mitigación: usar siempre las integraciones (hooks) para Claude, Codex y opencode, y no automatizar respuestas basándose solo en `idle`.
- La no-durabilidad de los eventos obliga a que el lead reconcilie con `session.snapshot`. El estado de verdad del pipeline debe seguir en archivos (`feature_list.json`, `progress/`), no en Herdr.
- Los issues #4649 y #5910 son específicos de Codex y de prompts largos. Hay que probarlos en el piloto antes de comprometerse.

### Gaps
- No pude confirmar si Herdr tiene telemetría de uso (analytics) más allá del chequeo de manifiestos. Habría que auditar el código o el tráfico, por ejemplo con `ss` / `tcpdump` durante un piloto.
- No encontré hilos de HN o Reddit primarios. Las críticas de rendimiento vienen citadas de segunda mano por bitdoze.
- El número real de estrellas es inconsistente entre fuentes (19k, 38k, 50.5k).
- No sé si el modo split-pane de agent teams puede funcionar dentro de Herdr.

---

## ¿Qué herramientas son kanban o están guiadas por un humano, y cuáles encajan con un pipeline orquestado por un agente lead?

### Takeaway
Las herramientas de escritorio y kanban (Conductor, Nimbalyst/Crystal, Vibe Kanban) y Claude Squad están pensadas para que un humano lance y revise tareas. Encajan mal con un lead que dirige fases y puertas.

Las que exponen una API para que un agente orqueste son Herdr (socket API), opencode serve (HTTP OpenAPI), Claude Code (subagentes, agent teams, Agent SDK y worktrees nativos) y tmux (`send-keys`). Gas Town es orquestación autónoma, pero experimental y de filosofía opuesta a la disciplina con puerta humana.

### Cited Findings
- **Claude Code agent teams**:
  - experimental, desactivado por defecto (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`);
  - un lead más teammates, lista de tareas compartida con file locking, mailboxes JSON en `~/.claude/teams/.../inboxes/`;
  - hooks `TeammateIdle`, `TaskCreated` y `TaskCompleted` para quality gates (exit 2 bloquea);
  - "Spawning teammates also requires an interactive session": no funciona con `-p` ni con el Agent SDK;
  - limitaciones: sin reanudación de teammates in-process, el estado de tareas puede retrasarse, un solo equipo por sesión, sin equipos anidados, sin permisos por teammate al lanzarlo;
  - el modo split-pane requiere tmux o iTerm2 y "isn't supported in VS Code's integrated terminal, Windows Terminal, or Ghostty";
  - los teammates son instancias de Claude Code: **no hay teammates Codex u opencode**.

  Fuente: [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams)
- Con agent teams activado, un subagente que Claude nombra se lanza como teammate, así que pueden formarse equipos sin pedirlos — [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams). Esto **interfiere con el modelo actual del arnés**, que lanza subagentes nombrados.
- **Worktrees nativos de Claude Code**: flag `--worktree` / `-w` (desde ~feb-2026 según blogs) — [fast.io](https://fast.io/resources/claude-code-multi-agent-orchestration/), [verdent](https://www.verdent.ai/guides/how-to-run-parallel-claude-code-agents) (secundarias; fechas y versiones sin verificar)
- **Conductor**: app nativa de macOS de Melty Labs para Claude Code, Codex y Cursor en worktrees, con flujo de revisión, merge y PR. Windows y Linux "planeados" — [superset.sh](https://superset.sh/compare/conductor-vs-crystal) (vendedor competidor). **No sirve en WSL.**
- **Crystal**: renombrado y con desarrollo dirigido a Nimbalyst. Solo Claude Code y Codex. Listado como escritorio deprecado — [superset.sh](https://superset.sh/compare/conductor-vs-crystal), [agentsroom](https://agentsroom.dev/blog/best-multi-agent-coding-tools) (fuentes de vendedores)
- **Claude Squad**: AGPL-3.0, unas 8.8k estrellas. Cada agente va en su propia sesión tmux con worktree propio. Soporta Claude (por defecto), Codex, Gemini y Aider. `--autoyes` es experimental. Requiere tmux y `gh`. No describe API ni detección de estado — [GitHub smtg-ai/claude-squad](https://github.com/smtg-ai/claude-squad)
- **Vibe Kanban**: Bloop anunció el cierre el 10-abr-2026, con servicios remotos 30 días más y luego arquitectura "totalmente local". Desde la v0.1.44 (24-abr-2026) los proyectos muestran "Project functionality has been retired" con exportación. Hubo una release comunitaria 0.1.45 en sep-2026 y commits en octubre, pero sin roadmap publicado — [vibekanban.com/shutdown](https://vibekanban.com/shutdown), [Nimbalyst blog](https://nimbalyst-website.pages.dev/blog/vibe-kanban-after-bloop-whats-next/) (este último es de un competidor)
- **Gas Town + beads (Yegge)**:
  - orquestador para 10+ agentes; beads persiste el estado de trabajo en git — [pkg.go.dev](https://pkg.go.dev/github.com/steveyegge/gastown);
  - críticas: diseño pobre ([Maggie Appleton](https://maggieappleton.com/gastown)); código "100% vibecoded" que el autor no ha revisado ([second-brain-nuxt](https://second-brain-nuxt.vercel.app/gas-towns-agent-patterns)); coste de API de miles de dólares al mes ([lavx](https://news.lavx.hu/article/gas-town-a-chaotic-blueprint-for-the-future-of-agentic-software-development)); la verificación y la revisión se vuelven el cuello de botella ([engineeredintelligence](https://engineeredintelligence.substack.com/p/orchestrate-to-survive-the-speed)); seis workers saturaron un MacBook ([lakshminp](https://lakshminp.substack.com/p/6-ai-agents-coding-experiment)).
- **Herdr**: "A CLI lets agents create panes, exchange prompts, and coordinate work" — [Thoughtworks Radar](https://www.thoughtworks.com/radar/tools/herdr). `agent.start` y `agent.prompt` permiten que un agente lead conduzca otros agentes — [Herdr socket API](https://herdr.dev/tui/docs/socket-api/)
- **opencode serve**: servidor HTTP con OpenAPI al que la TUI se puede adjuntar, compartiendo sesión y contexto. Esto permite que el lead envíe prompts por HTTP mientras el humano mira la TUI — [opencode docs: server](https://opencode.ai/docs/server/)
- Las comparativas más citadas (agentsroom, superset, codeagentswarm, crystl) **son de vendedores de herramientas competidoras**. No encontré un benchmark neutral — síntesis de búsqueda ([agentsroom](https://agentsroom.dev/blog/best-multi-agent-coding-tools), [superset](https://superset.sh/compare/conductor-alternative))

### Inferences
- **Clasificación**:
  - *Guiadas por humano / kanban*: Vibe Kanban, Conductor, Nimbalyst/Crystal, Claude Squad, y probablemente ccmanager, opcode y Claude Code UI [NO VERIFICADO].
  - *Orquestables por un agente*: Herdr, tmux, opencode serve, Claude Code (subagentes, teams, SDK).
  - *Autónomas a gran escala*: Gas Town.
- **Encaje con el pipeline del arnés** (lead de Claude Code, fases spec → … → mutación, puerta humana, multi-proveedor, TUIs observables):
  - **Herdr**: es la única herramienta encontrada que junta las cuatro cosas: TUIs interactivas multi-proveedor, estado detectado, API para el lead y worktrees. Hay que aceptar que es pre-1.0 y no muestra tokens.
  - **Alternativa conservadora**: tmux más scripts propios (`run-opencode.sh` ya existe en el kit), más hooks de Claude, más `opencode serve` y `opencode attach` para opencode, más OTel local. Exige mantener la detección de estado de Codex.
  - **Agent teams de Claude Code** sirve como mecanismo interno solo para fases de Claude, pero no cubre Codex ni opencode. Además, convierte los subagentes nombrados en teammates. Si se activa, hay que revisar cómo lanza el `craftsman_lead` a sus subagentes.
- **Recomendación provisional para el redactor del informe** (inferencia, no hecho):
  - Herdr como runtime de TUIs y estado, con las integraciones activadas para Claude, Codex y opencode, `manifest_check = false` para egreso cero, y la verdad del pipeline en archivos.
  - TMA1 o OTel con Grafana local como capa de tokens.
  - Un agregador propio mínimo para tarea, archivos tocados y decisiones.
  - Mantener tmux como plan B, porque el contrato del lead (spawn, prompt, read, wait) se puede abstraer sobre ambos.

### Gaps
- No investigué Sculptor (Imbue), uzi, workmux, cmux, ccmanager, opcode / Claude Code UI, Superset, Orca, T3 Code, Paseo, plugins de Zellij ni la app multiagente de Codex por límite de llamadas. Sus licencias, soporte de WSL y APIs quedan sin verificar.
- No verifiqué en fuente primaria la licencia ni el estado de Nimbalyst, ni la licencia de Gas Town.
- No verifiqué Langfuse self-hosted ni Arize Phoenix en esta sesión. Son conocidos como backends OTel autoalojables, pero sin detalles confirmados aquí.
- No encontré evidencia de nadie que haya conectado un pipeline con puerta humana (spec, Gherkin, aprobación, TDD, mutación) sobre Herdr. Sería territorio nuevo.
