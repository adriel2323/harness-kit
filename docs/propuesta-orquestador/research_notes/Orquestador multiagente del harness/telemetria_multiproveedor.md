# Telemetría local multiproveedor (Claude Code, Codex CLI, opencode) para un dashboard de un solo usuario en WSL2

> Fecha de corte: 2026-11-12. Versiones observadas en esta máquina (inspección read-only):
> Claude Code **2.1.322**, opencode **v2.2.5**, Codex CLI **no instalado** (sólo existe `~/.codex/config.toml` + `hooks.json`).
> Las citas "Local inspection" se refieren a esa inspección de esquema (sólo nombres de campos, sin contenido).
> Todo lo marcado "no documentado" puede cambiar sin aviso entre versiones.

## 1. Claude Code: ¿qué superficies locales existen y con qué fidelidad?

### Takeaway
Claude Code tiene cuatro superficies locales: (a) la **statusline**, que recibe por stdin un JSON con context % precalculado, coste, tokens de la última llamada, rate limits y estado de prompt cache, y es la mejor fuente "en vivo" para el contexto de la sesión principal; (b) los **transcripts JSONL** con `message.usage` por respuesta y transcripts separados por subagente; (c) los **hooks**, que dan ciclo de vida y actividad (tool actual, subagentes, compactación, idle) pero **no tokens**; (d) **OpenTelemetry nativo**, opt-in, con métricas `claude_code.token.usage` / `claude_code.cost.usage` atribuidas por subagente, y exportador `console`/`otlp`/`prometheus` que puede apuntar a localhost. Además está la telemetría **operacional hacia Anthropic, activa por defecto**, que hay que apagar para el requisito "nada sale de la máquina".

### Cited Findings

**Statusline (JSON por stdin)**
- Campos documentados: `model.id`, `model.display_name`, `cwd`, `workspace.current_dir|project_dir|added_dirs|git_worktree|repo.*`, `cost.total_cost_usd` (estimado client-side a precio de lista; se resetea con `/clear`), `cost.total_duration_ms`, `cost.total_api_duration_ms`, `cost.total_lines_added|removed`, `context_window.total_input_tokens`, `context_window.total_output_tokens`, `context_window.context_window_size` (200000 o 1000000), `context_window.used_percentage`, `context_window.remaining_percentage`, `context_window.current_usage`, `exceeds_200k_tokens`, `fast_mode`, `effort.level`, `thinking.enabled`, `rate_limits.five_hour|seven_day.used_percentage|resets_at`, `rate_limits.spend_limit.*`, `prompt_cache`, `session_id`, `session_name`, `prompt_id`, `transcript_path`, `version`, `output_style.name`, `vim.mode`, `agent.name`, `pr.*`, `worktree.*` — [Statusline docs](https://code.claude.com/docs/en/statusline)
- `used_percentage` se calcula sólo con input: `input_tokens + cache_creation_input_tokens + cache_read_input_tokens` (sin output). `current_usage` es `null` antes de la primera llamada y tras `/compact` hasta la siguiente — [Statusline docs](https://code.claude.com/docs/en/statusline)
- `rate_limits` sólo aparece para suscriptores Pro/Max/Ultra (o detrás de un gateway con spend limit) y después de la primera respuesta — [Statusline docs](https://code.claude.com/docs/en/statusline)
- `prompt_cache` (v2.1.251+): `warm`, `caching_observed`, `ttl` (`"5m"`/`"1h"`), `expires_at`, `requests`, `misses`, hit ratio; **no cuenta requests de subagentes** — [Statusline docs](https://code.claude.com/docs/en/statusline)
- Disparo: al iniciar/reanudar, en cada mensaje del asistente, al terminar `/compact`, cambio de permission mode, vim toggle, `refreshInterval` (mínimo 1 s), al llegar un `resets_at` o `expires_at`. Debounce de 300 ms; si llega otro update mientras corre el script, se cancela el script en curso. Los triggers "pueden quedar en silencio" cuando la sesión principal espera subagentes en background → usar `refreshInterval` — [Statusline docs](https://code.claude.com/docs/en/statusline)

**Hooks**
- Eventos: `SessionStart` (source `startup|resume|clear|compact|fork`), `Setup`, `UserPromptSubmit`, `UserPromptExpansion`, `PreToolUse`, `PermissionRequest`, `PermissionDenied`, `PostToolUse`, `PostToolUseFailure`, `PostToolBatch`, `Notification` (matcher `permission_prompt`, `idle_prompt`, `auth_success`, `elicitation_dialog`…), `MessageDisplay`, `SubagentStart` (input `agent_type`), `SubagentStop` (`last_assistant_message`), `TaskCreated`, `TaskCompleted`, `Stop`, `StopFailure` (matcher p.ej. `rate_limit`, `overloaded`), `TeammateIdle`, `InstructionsLoaded`, `ConfigChange`, `CwdChanged`, `DirectoryAdded`, `FileChanged`, `WorktreeCreate`, `WorktreeRemove`, `PreCompact` (`manual|auto`), `PostCompact`, `PreModelSwitch`, `PostModelSwitch` (`from_model`, `to_model`), `Elicitation`, `ElicitationResult`, `SessionEnd` (`clear|resume|logout|prompt_input_exit|other`) — [Hooks docs](https://code.claude.com/docs/en/hooks)
- Campos comunes: `session_id`, `prompt_id` (= OTel `prompt.id`), `transcript_path` (puede ir rezagado respecto a memoria), `cwd`, `scratchpad_dir`, `permission_mode`, `effort.level`, `hook_event_name`; en subagentes/teammates `agent_id`, `agent_type` — [Hooks docs](https://code.claude.com/docs/en/hooks)
- No se documenta ningún campo de tokens/coste en inputs de hooks (en la parte leída del doc) — [Hooks docs](https://code.claude.com/docs/en/hooks)
- Hook `type: "http"`: POST del JSON de input a una `url` (ej. `http://localhost:8080/...`), `timeout` por defecto 600 s, fallos no bloquean salvo `onFailure: "block"` — [Hooks docs](https://code.claude.com/docs/en/hooks)

**Transcripts JSONL**
- Se guardan en texto plano en `~/.claude/projects/` 30 días por defecto (`cleanupPeriodDays`) — [Data usage](https://code.claude.com/docs/en/data-usage)
- Local inspection (2.1.322): ruta `<CLAUDE_CONFIG_DIR>/projects/<cwd-con-guiones>/<sessionId>.jsonl`; subagentes en `<sessionId>/subagents/agent-<id>.jsonl` + `agent-<id>.meta.json` con `agentType`, `description`, `toolUseId`, `spawnDepth`, `requestShape`, `requestNonInteractive`. Tipos de línea observados: `user`, `assistant`, `system`, `attachment`, `api-request`, `api-request-blob`, `api-request-shape`, `cost-state`, `tools-used`, `queue-operation`, `file-history-snapshot|delta`, `ai-title`, `last-prompt`, `mode`, `permission-mode`, `session-owner`… — Local inspection (no hay URL; formato **no documentado**)
- Local inspection: `message.usage` en líneas `assistant` contiene `input_tokens`, `output_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`, `cache_creation` (dict 5m/1h), `output_tokens_details`, `server_tool_use`, `service_tier`, `inference_geo`, `iterations`, `speed`, `fallback_credit`; también `message.model`, `message.id`, `stop_reason`, `context_management` — Local inspection
- Local inspection: líneas `cost-state` con `totalCostUSD`, `totalAPIDuration`, `totalToolDuration`, `totalLinesAdded|Removed`, `totalDuration`, `startTime`, `modelUsage` (dict por modelo), `hasUnknownModelCost` — agregado acumulado de sesión escrito en el propio transcript — Local inspection (no documentado)
- Local inspection: `~/.claude/sessions/<pid>.json` = registro vivo por proceso interactivo con `pid`, `sessionId`, `cwd`, `kind: "interactive"`, `status` (p.ej. `"busy"`), `updatedAt`, `statusUpdatedAt`, `messagingSocketPath`, `name` — útil para "¿qué sesiones están vivas y ocupadas?" — Local inspection (no documentado, frágil)
- Comunidad: ccusage, abtop, tokscale y otros parsean estos JSONL; advertencia frecuente: deduplicar por `message.id`/`requestId` porque una respuesta puede aparecer en varias líneas (streaming/bloques) — [DEV: parsing Claude Code and Codex logs without double counting](https://dev.to/agentis/parsing-claude-code-and-codex-logs-without-double-counting-a-week-9m9); [abtop collector (docs.rs)](https://docs.rs/crate/abtop/0.4.6/source/src/collector/codex.rs)

**OpenTelemetry nativo**
- Activación: `CLAUDE_CODE_ENABLE_TELEMETRY=1`; `OTEL_METRICS_EXPORTER` = `otlp|prometheus|console|none`; `OTEL_LOGS_EXPORTER` = `otlp|console|none`; `OTEL_TRACES_EXPORTER` (beta, requiere `CLAUDE_CODE_ENHANCED_TELEMETRY_BETA=1`); `OTEL_EXPORTER_OTLP_PROTOCOL` = `grpc|http/json|http/protobuf` (sin default); `OTEL_EXPORTER_OTLP_ENDPOINT` (ej. `http://localhost:4317`); `OTEL_METRIC_EXPORT_INTERVAL` default 60000 ms; `OTEL_LOGS_EXPORT_INTERVAL` default 5000 ms; temporality default `delta` — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)
- Métricas: `claude_code.session.count`, `claude_code.lines_of_code.count`, `claude_code.pull_request.count`, `claude_code.commit.count`, `claude_code.cost.usage` (USD; attrs `model`, `query_source` = `main|subagent|auxiliary`, `speed`, `effort`, `agent.name`, `skill.name`, `plugin.name`, `mcp_server.name`…), `claude_code.token.usage` (attr `type` = `input|output|cacheRead|cacheCreation`), `claude_code.code_edit_tool.decision`, `claude_code.active_time.total` — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)
- Eventos (logs): `claude_code.user_prompt`, `assistant_response`, `tool_result` (`tool_name`, `duration_ms`, `success`…), `api_request` (`model`, `cost_usd`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens`, `cache_creation_5m_tokens`, `cache_creation_1h_tokens`, `duration_ms`, `query_source`), `api_error`, `api_refusal`, `tool_decision`, `subagent_completed`, `mcp_server_connection`, etc.; correlación por `prompt.id`, `event.sequence` — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)
- Subagentes: `agent_id` y `parent_agent_id` en eventos de API/tool de subagentes (v2.1.310+); ausentes en la sesión principal y en teammates in-process; `agent.name` en métricas, con nombres custom colapsados a `"custom"` salvo `OTEL_LOG_TOOL_DETAILS=1`; `workflow.run_id`/`workflow.name` para agentes de Workflow — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)
- Contenido (prompts, tool params, respuestas, raw bodies) desactivado por defecto: `OTEL_LOG_USER_PROMPTS`, `OTEL_LOG_TOOL_DETAILS`, `OTEL_LOG_ASSISTANT_RESPONSES`, `OTEL_LOG_RAW_API_BODIES` (`file:<dir>` escribe a disco) — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)
- Un `.claude/settings.json` de repo **no puede** activar telemetría ni fijar destino (sí ponerla en `none`) — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)
- **No hay métrica OTel de "context window %"** en la lista documentada (sólo tokens por request); el % sólo lo da la statusline — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage), [Statusline docs](https://code.claude.com/docs/en/statusline)

**Telemetría que sale por defecto (privacidad)**
- Métricas operacionales a Anthropic y a infraestructura de logging de terceros: **on por defecto** con la API de Claude; `DISABLE_TELEMETRY=1`. Error reports (Sentry-like, terceros): on para Pro/Max/Ultra v2.1.198+; `DISABLE_ERROR_REPORTING=1`. `/feedback`: `DISABLE_FEEDBACK_COMMAND=1`. Encuestas: `CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY=1`. Todo junto: `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` (desactiva también feature flags → puede romper Remote Control) — [Data usage](https://code.claude.com/docs/en/data-usage)
- El **WebFetch domain safety check** envía el hostname a `api.anthropic.com` siempre, no lo apaga `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`; se apaga con `skipWebFetchPreflight: true` — [Data usage](https://code.claude.com/docs/en/data-usage)
- Local inspection: existe `<CLAUDE_CONFIG_DIR>/telemetry/1p_failed_events.*.json` → cola de eventos first-party que fallaron al enviarse, es decir, la telemetría operacional está activa en esta máquina — Local inspection
- El OTel 3P (el del usuario) es independiente de la telemetría de Anthropic; los errores del exportador propio salen como `[3P telemetry]` en `--debug-file`, y `[Anthropic telemetry]` es la otra — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)

### Inferences
- Para **context %** de la sesión principal la statusline es la fuente canónica y precalculada; para subagentes no existe % documentado, pero se puede derivar de su transcript (`usage` del último assistant / tamaño de contexto del modelo).
- Para **coste/tokens con atribución a subagente**, OTel (`query_source`, `agent_id`) es más limpio que reconstruir del JSONL; el JSONL da lo mismo pero en formato no documentado.
- Para **actividad actual** ("ejecutando Bash", "esperando permiso", "idle", "compactando"), los hooks `PreToolUse/PostToolUse/Notification/Stop/PreCompact/SubagentStart/Stop` son la vía estable; `~/.claude/sessions/<pid>.json` da busy/idle gratis pero sin contrato.
- Una statusline puede **además** escribir su JSON a un archivo (`/run/user/$UID/cc/<session_id>.json`) → convierte la statusline en un "exportador" push sin red; ojo: corre sólo en eventos o con `refreshInterval`.

### Gaps
- No confirmé el input completo de `SessionEnd`, `PostCompact`, `Notification` ni si existe `agent_transcript_path` en `SubagentStop` (el doc de hooks se truncó en la lectura).
- Telemetría específica de **agent teams** (teammates in-process) más allá de "sin `agent_id`" no está documentada en lo leído.
- Los tipos de línea `cost-state`, `api-request`, `sessions/<pid>.json` no tienen documentación pública que yo encontrara; pueden cambiar en cualquier versión.

## 2. Codex CLI: rollouts JSONL, `[otel]`, notify, hooks, context %

### Takeaway
Codex escribe por sesión un rollout JSONL en `~/.codex/sessions/…` cuyos eventos `event_msg`/`token_count` contienen tokens acumulados y del último turno, `model_context_window` (→ context % derivable) y rate limits; tiene OTel opt-in (`[otel]`, exporter `otlp-http|otlp-grpc`, off por defecto) con `codex.sse_event` con tokens, un `notify` sólo para `agent-turn-complete`, y hooks vía `hooks.json`. **Analytics (Statsig) y feedback están activos por defecto** y deben apagarse.

### Cited Findings
- `[otel]` está deshabilitado por defecto; claves `environment` (default `"dev"`), `exporter = "none" | otlp-http | otlp-grpc`, `log_user_prompt = false`, `otel.metrics_exporter`, `otel.log_agent_responses`, `otel.log_guardian_assessments`; forma `otlp-http = { endpoint = "...", protocol = "binary", headers = {...} }`, `otlp-grpc = { endpoint = "...:4317" }`. Con `exporter = "none"` registra pero no envía; batch asíncrono con flush al cerrar — [Codex advanced config](https://learn.chatgpt.com/docs/config-file/config-advanced)
- Eventos OTel: `codex.conversation_starts`, `codex.api_request`, `codex.sse_event` (con **token counts en `response.completed`**), `codex.websocket_request`, `codex.websocket_event`, `codex.user_prompt` (redactado), `codex.agent_response` (opt-in), `codex.guardian_assessment`, `codex.tool_decision`, `codex.tool_result`; métricas contador/histograma (`api_request`, `sse_event`, `tool.call`) con tags `auth_mode`, `originator`, `session_source`, `model`, `app.version` — [Codex advanced config](https://learn.chatgpt.com/docs/config-file/config-advanced)
- **Analytics on por defecto**, incluido un exportador de métricas `statsig` integrado; `[analytics] enabled = false` lo apaga. `[feedback] enabled = false` apaga `/feedback` — [Codex advanced config](https://learn.chatgpt.com/docs/config-file/config-advanced)
- `notify = ["python3", "/path/notify.py"]` recibe un argumento JSON con `type` (sólo `"agent-turn-complete"`), `thread-id`, `turn-id`, `cwd`, `input-messages`, `last-assistant-message` — **sin tokens** — [Codex advanced config](https://learn.chatgpt.com/docs/config-file/config-advanced)
- Hooks desde `~/.codex/hooks.json`, `~/.codex/config.toml` (`[hooks]`) o `<repo>/.codex/…` (sólo si el proyecto es trusted) — [Codex advanced config](https://learn.chatgpt.com/docs/config-file/config-advanced). Local inspection: el `~/.codex/hooks.json` de esta máquina usa el evento `UserPromptSubmit` con formato idéntico al de Claude Code.
- `CODEX_HOME` default `~/.codex`; historial en `~/.codex/history.jsonl`; `[history] persistence = "none"`, `history.max_bytes` — [Codex advanced config](https://learn.chatgpt.com/docs/config-file/config-advanced)
- Rollout: líneas con `timestamp`, `type` ∈ {`session_meta`, `response_item`, `event_msg`, `turn_context`, `compacted`}, `payload`. `event_msg` payload types: `user_message`, `agent_message`, `agent_reasoning`, `token_count`, `turn_aborted`, `entered_review_mode`, `exited_review_mode`, `context_compacted`. `token_count.info` (puede ser `null`) = `{ total_token_usage, last_token_usage, model_context_window }`, cada usage con `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens`, `total_tokens`; `rate_limits = { primary, secondary: {used_percent, window_minutes (300/10080), resets_at}, credits, plan_type }` (ejemplo con `cli_version` 0.63.0, página de 2025-12-17) — [codex session file schema (comunidad)](https://lin-guanguo.github.io/llm-memory-research/agent-cli/codex-session-file-schema/)
- `total_token_usage` es acumulado de sesión: sumarlo duplica; usar `last_token_usage` o diferencias; ignorar `info: null` — [DEV: double counting](https://dev.to/agentis/parsing-claude-code-and-codex-logs-without-double-counting-a-week-9m9); resumen de búsqueda sobre [llm-tokei codex.rs](https://docs.rs/crate/llm-tokei/latest/source/src/sources/codex.rs) y [abtop codex collector](https://docs.rs/crate/abtop/0.4.6/source/src/collector/codex.rs)
- Los rollouts pueden crecer a 700 MB–2 GB por historial de compactación repetida y salida cruda de tools (issue #24948) — [upd.dev mirror de openai/codex#24948](https://upd.dev/openai/codex/issues/24948) (sólo título visto en búsqueda, no leído)
- Artículos de comunidad sobre análisis de rollouts y forense: [Codex CLI Session Analytics](https://codex.danielvaughan.com/2026/03/30/codex-cli-session-analytics-jsonl-rollout), [Codex Session Forensics](https://codex.danielvaughan.com/2026/06/05/codex-cli-session-forensics-jsonl-post-mortems-codex-trace-cass-ccusage/) (no leídos en detalle)

### Inferences
- Context % en Codex = `last_token_usage.input_tokens (+cached?) / model_context_window` del último `token_count` del rollout; Codex no lo expone como campo precalculado en los archivos (la TUI lo muestra, pero no confirmé una vía de exportación).
- Para tiempo real, tail del rollout (append-only) es suficiente: `token_count` se emite tras cada respuesta.
- `codex exec --json` es para ejecuciones no interactivas; para la TUI interactiva la superficie es el rollout + hooks.

### Gaps
- Codex no está instalado en esta máquina: no pude verificar la ruta exacta (`~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` es lo que reportan fuentes de comunidad, no confirmado en doc oficial leída), ni la versión actual del esquema.
- No encontré documentación oficial de `tui.status_line` / ítems tipo "context-remaining" ni de si un status line custom puede recibir JSON como en Claude Code.
- Lista completa de eventos de hooks de Codex y si alguno lleva tokens: no leída (la página remite a "Hooks").
- Formato exacto de `codex exec --json` (eventos `turn.completed` con `usage`): no verificado en esta ronda.

## 3. opencode: SQLite local, servidor HTTP + SSE, plugins

### Takeaway
opencode guarda todo en SQLite (`~/.local/share/opencode/opencode.db`, modo WAL) con **totales por sesión ya agregados** (`session_v2.cost`, `tokens_*`) y tokens por mensaje; además **la TUI arranca su propio servidor HTTP** con `/event` (SSE) y `/session/:id/message`, por lo que un dashboard puede suscribirse en vivo si conoce el puerto (fijarlo con `--port`). Es la superficie más rica y más "API" de las tres.

### Cited Findings
- `opencode serve [--port] [--hostname] [--cors]`, default `127.0.0.1:4096`; "When you run `opencode` it starts a TUI and a server"; `opencode serve` con una TUI abierta arranca un servidor **nuevo**; para conectar la TUI a un servidor conocido se pasan `--hostname`/`--port` — [opencode server docs](https://opencode.ai/docs/server/)
- Endpoints: `GET /global/health`, `GET /global/event` (SSE global), `GET /event` (SSE; primer evento `server.connected`, luego bus events), `GET /session`, `GET /session/:id`, `GET /session/:id/message`, `POST /session/:id/prompt_async`, `POST /session/:id/abort`, `POST /tui/*`; OpenAPI 3.1 en `/doc` — [opencode server docs](https://opencode.ai/docs/server/)
- Seguridad: `OPENCODE_SERVER_PASSWORD` (basic auth, usuario `opencode` u `OPENCODE_SERVER_USERNAME`); `--mdns` default false; CORS vacío por defecto — [opencode server docs](https://opencode.ai/docs/server/)
- SDK: `createOpencodeClient({ baseUrl: "http://localhost:4096" })` para conectarse a una instancia ya corriendo; `client.event.subscribe()` itera el stream SSE (`event.type`, `event.properties`); `session.messages()` devuelve `{info, parts}` — [opencode SDK docs](https://opencode.ai/docs/sdk/)
- Plugins: `.opencode/plugins/` (proyecto), `~/.config/opencode/plugins/` (global) o rutas en `plugins` de `opencode.json(c)` — [opencode plugins docs](https://opencode.ai/docs/plugins/); el plugin tiene partes server/TUI/GUI/RPC — [Build plugins](https://opencode.ai/docs/build/plugins)
- Local inspection (v2.2.5): tablas `session_v2` (columnas `cost`, `tokens_input`, `tokens_output`, `tokens_reasoning`, `tokens_cache_read`, `tokens_cache_write`, `agent`, `model`, `parent_id` (subagentes), `time_busy`, `time_idle`, `idle_outcome`, `time_compacting`, `time_suspended`…), `session_message` (`type` ∈ `assistant|user|system|synthetic|compaction|idle|agent-switched`; `data` JSON del assistant con `model{id,providerID}`, `tokens{input,output,reasoning,cache{read,write}}`, `cost`, `time{created,streamed,completed}`, `finish`), `session_part`, `job` (con `child_session_id`, `status`), `event`, legacy `session`/`message`/`part`; `PRAGMA journal_mode = wal` — Local inspection (esquema interno **no documentado**, migra entre versiones: conviven tablas v1 y v2)
- Local inspection: `curl 127.0.0.1:4096/global/health` no respondió → la TUI no usa 4096 fijo por defecto (puerto aleatorio o no expuesto); hay que lanzarla con `--port` para poder adjuntarse — Local inspection (inferido)

### Inferences
- Para un dashboard: lanzar cada TUI con `opencode --port <N> --hostname 127.0.0.1` (o vía wrapper) y suscribirse a `/event`; en paralelo, leer `session_v2` en modo read-only (`?mode=ro`) como respaldo y para histórico.
- Context % no aparece como campo: derivarlo de `tokens.input + cache.read (+write)` del último assistant / límite de contexto del modelo (dato que hay que mantener en tabla propia o leer de la config de modelos de opencode).
- Un plugin server-side podría reenviar eventos a un socket/archivo local, pero exige TypeScript y mantenimiento; el SSE ya da lo mismo sin código dentro de opencode.

### Gaps
- Nombres exactos de los bus events (`message.updated`, `session.status`, `session.idle`, `message.part.updated`…) y si incluyen tokens: no confirmados en docs leídas (SDK/plugins no los listan; habría que leer `/doc` OpenAPI local o los tipos del SDK).
- `opencode run --format json`: no verificado.
- Cómo descubrir el puerto de una TUI ya lanzada sin `--port` (¿se registra en algún archivo de estado?): no encontrado.
- Telemetría saliente por defecto de opencode (analytics, share): no investigada; `session.share_url` existe → el "share" sube sesiones si se usa. Verificar config `share: "disabled"` y `autoupdate`.

## 4. Herdr: ¿expone tokens?

### Takeaway
Confirmado en la medida de lo leído: Herdr expone **estado de agente** (working/blocked/done/idle/unknown), panes y output por socket Unix JSON, pero **ninguna fuente menciona tokens, contexto ni coste**.

### Cited Findings
- Estados: `working`, `blocked`, `done`, `idle`, `unknown`; para Claude "state still comes from screen detection"; `herdr agent explain <target> --json` explica la clasificación; dentro de un pane se setea `HERDR_ENV=1`; la guía no menciona tokens/contexto/coste — [herdr agent guide](https://herdr.dev/agent-guide.md)
- Socket Unix con API JSON para workspaces, panes, output y waits, con suscripción a eventos; integraciones para Claude Code, Codex y OpenCode que reenvían estado semántico; variables `HERDR_SOCKET_PATH`, `HERDR_WORKSPACE_ID`, `HERDR_PANE_ID` (según artículo de terceros) — [Herdr socket API vs SDK (D. Vaughan)](https://codex.danielvaughan.com/2026/07/28/herdr-terminal-level-agent-orchestration-socket-api-codex-cli-multi-agent-multiplexer/); [herdr docs index](https://herdr.dev/docs/)

### Inferences
- Herdr sirve para "qué pane está esperando input", no para telemetría de consumo; combinar `HERDR_PANE_ID` con `session_id` del CLI permitiría correlacionar pane ↔ sesión en el dashboard.

### Gaps
- No pude leer `SOCKET_API.md` (404 en la ruta probada) ni `/tui/docs/socket-api/`; la versión/protocolo (v0.4.0 vs v0.7.1, "protocol 15") es contradictoria entre fuentes.

## 5. Estándares: OTel GenAI semconv y colectores locales; ¿OTel es overkill?

### Takeaway
Las GenAI semantic conventions siguen mayoritariamente en estado **Development** a 2026 (y se movieron a un repo propio en junio 2026); ninguno de los tres CLIs las usa como esquema principal (Claude usa `claude_code.*`, Codex `codex.*`). Para un único usuario, OTel es opcional: tail de JSONL/SQLite + statusline + hooks cubre todo; OTel aporta valor sobre todo en Claude Code por la atribución por subagente.

### Cited Findings
- Fuentes basadas en el registro oficial indican que todos los atributos/spans/métricas `gen_ai.*` siguen en "Development" (julio y septiembre 2026); una nota de junio 2026 afirma "stabilized", sin respaldo en el spec — [dev.to azena-ai](https://dev.to/azena-ai/opentelemetrys-genai-semantic-conventions-are-not-stable-yet-heres-what-actually-shipped-in-2026-3mke); [Dash0](https://www.dash0.com/knowledge/opentelemetry-genai-semantic-conventions-explained); contradicho por [Business Tech Navigator](https://businesstechnavigator.com/news/opentelemetry-genai-semantic-conventions-agents-2026)
- Con semconv v1.42.0 (12-jun-2026) las GenAI conventions pasaron a un repo dedicado `semantic-conventions-genai` — [Greptime](https://greptime.com/blogs/2026-05-09-opentelemetry-genai-semantic-conventions) / resumen de búsqueda (fecha del post anterior al hecho: tratar con cautela)
- `gen_ai.usage.input_tokens` (int) reemplaza a `gen_ai.usage.prompt_tokens` — [OTel gen-ai attribute registry](https://opentelemetry.io/docs/specs/semconv/attributes-registry/gen-ai/)
- Claude Code permite `OTEL_METRICS_EXPORTER=console`/`OTEL_LOGS_EXPORTER=console` (stdout, inútil en una TUI interactiva porque ensucia la pantalla) y `prometheus` (exportador pull local); `otlp` a `http://localhost:4317` — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)

### Inferences
- Colector local mínimo: un `otelcol-contrib` con receiver OTLP en `127.0.0.1:4317/4318` y `fileexporter` a JSONL, o un receptor OTLP/HTTP-JSON propio de ~50 líneas (Python/Node) que escriba a SQLite; el exportador `prometheus` de Claude evita el colector si sólo interesan métricas (no eventos).
- Para un solo usuario, OTel es "overkill" como transporte general, pero **no** para Claude Code si se quiere coste/tokens por subagente con contrato documentado.

### Gaps
- No verifiqué el estado exacto del spec GenAI en opentelemetry.io a noviembre 2026; no evalué alternativas concretas al otelcol (p. ej. binarios ligeros) con fuentes.

## 6. Overhead y diseño de recolección recomendado (WSL2, un usuario)

### Takeaway
Diseño recomendado: **colector local push+tail en un solo proceso** (Python/Node), sin red externa: (1) Claude Code → statusline que además escribe su JSON a un archivo de estado + hooks `type: "command"` (o `http` a `127.0.0.1`) para actividad + tail de transcripts para histórico; OTel opcional a `127.0.0.1` sólo si se quiere atribución por subagente. (2) Codex → tail de rollouts + `notify`/hooks para "turn complete". (3) opencode → SSE `/event` del servidor de la TUI (lanzada con `--port`) + lectura read-only de `session_v2`. (4) Apagar toda telemetría saliente.

### Cited Findings
- Statusline: debounce 300 ms y cancelación del script previo → el coste por evento es un `fork/exec`; con `refreshInterval` mínimo 1 s — [Statusline docs](https://code.claude.com/docs/en/statusline)
- Hooks `SessionEnd` comparten un presupuesto de 1,5 s por defecto → los hooks deben ser rápidos (append a archivo / POST local no bloqueante) — [Hooks docs](https://code.claude.com/docs/en/hooks)
- OTel Claude: métricas cada 60 s por defecto (bajar a 5–10 s para "vivo"), logs cada 5 s — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage)
- opencode DB en WAL (lectores concurrentes no bloquean al escritor) — Local inspection; servidor local en `127.0.0.1` con SSE — [opencode server docs](https://opencode.ai/docs/server/)
- Rollouts de Codex pueden pesar cientos de MB → tail incremental por offset, nunca re-parseo completo — [openai/codex#24948 (mirror)](https://upd.dev/openai/codex/issues/24948)
- Apagado de telemetría saliente: Claude `DISABLE_TELEMETRY=1`, `DISABLE_ERROR_REPORTING=1`, `DISABLE_FEEDBACK_COMMAND=1`, `CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY=1` o `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, + `skipWebFetchPreflight: true` si se quiere cero hostnames — [Data usage](https://code.claude.com/docs/en/data-usage); Codex `[analytics] enabled = false`, `[feedback] enabled = false`, `[otel] exporter = "none"` salvo localhost — [Codex advanced config](https://learn.chatgpt.com/docs/config-file/config-advanced)

### Inferences
- Tabla de fidelidad (resumen):
  | Señal | Claude Code | Codex | opencode |
  |---|---|---|---|
  | Context % | statusline `used_percentage` (exacto, documentado) | derivado de `token_count` (`model_context_window`) | derivado de tokens del último assistant |
  | Tokens in/out/cache | JSONL `usage` (no doc), OTel `token.usage` (doc) | rollout `token_count` (comunidad), OTel `sse_event` | DB/SSE `tokens{}` (no doc / API) |
  | Coste | statusline `cost.total_cost_usd`, OTel `cost.usage`, JSONL `cost-state` | no hay coste nativo (calcular con precios) | `cost` por mensaje y por sesión |
  | Actividad/tool actual | hooks Pre/PostToolUse, Notification | hooks (eventos por confirmar), rollout `response_item` | SSE (part updates), `session_part` |
  | Estado sesión | hooks + `sessions/<pid>.json` (no doc) | rollout + notify | `session_v2.time_busy/idle`, SSE |
  | Subagentes | transcripts `subagents/`, OTel `agent_id` | n/d | `session_v2.parent_id`, `job` |
  | Estabilidad | statusline/hooks/OTel: contrato; JSONL: frágil | OTel/notify: contrato; rollout: frágil | HTTP API: contrato (OpenAPI); SQLite: frágil |
- Overhead esperado: tail con inotify (o polling 1 s) de unos pocos JSONL es despreciable; polling SQLite read-only cada 1–2 s también; SSE es push y el más barato. En WSL2, mantener todo bajo el FS Linux (`~`), no en `/mnt/c`, porque inotify no funciona fiable sobre drvfs (inferencia, sin fuente citada en esta ronda).
- Requisito "datos de salud": además de apagar telemetría, recordar que transcripts/DB locales guardan contenido en texto plano; el dashboard debe leer sólo campos numéricos/metadatos y no copiar contenido.

### Gaps
- No hay mediciones propias de overhead; las cifras son cualitativas.
- No verifiqué la fiabilidad de inotify en WSL2 con fuentes en esta ronda.
