# Herdr para Orchestra: investigación, ventajas y trade-offs

- **Fecha:** 2026-11-12
- **Versión analizada:** Herdr 0.9.5 (release del 14-10-2026; último commit revisado: 29-10-2026)
- **Cómo se evaluó:** lectura del código y la documentación del repo, y pruebas con el
  binario oficial corriendo **Codex (OpenAI) y OpenCode reales** dentro de Herdr,
  conectados al tablero de Orchestra.
- **Propuesta de decisión:** [adr-propuesta-herdr.md](adr-propuesta-herdr.md) (estado *Propuesto*).

---

## 1. Qué es Herdr

Herdr es un **multiplexor de terminal pensado para agentes de código**: lo que tmux hace
con terminales, pero sabiendo qué agente corre en cada panel y en qué estado está.

- Es un binario único en Rust (~30 MB), sin Electron, que corre **dentro de tu terminal**
  (iTerm, Ghostty, Windows Terminal, la terminal de VS Code…).
- Un **servidor en segundo plano** es dueño de los procesos. Cerrás la terminal o se
  corta el SSH y los agentes siguen trabajando; `herdr` vuelve a enganchar.
- Organiza en **sesión → workspace (proyecto) → pestaña → panel**. Cada panel es una terminal real.
- Detecta el agente de cada panel y su estado: `working`, `blocked` (pide aprobación o
  te hace una pregunta), `idle`, `done` (terminó y no lo miraste) o `unknown`. La barra
  lateral suma esos estados por workspace.
- Se maneja con mouse, con teclado estilo tmux (`ctrl+b`), con una **CLI** y con un
  **socket local JSON**. Los agentes pueden usar esa CLI para abrir paneles, lanzar
  otros agentes, mandarles prompts y esperar su resultado.
- Licencia **Apache-2.0**. Antes era AGPL-3.0 (algunas reseñas viejas todavía lo dicen).
- Linux, macOS y Windows. Windows ya figura como disponible, con limitaciones documentadas.

## 2. Cómo funciona por dentro

| Pieza | Qué hace | Por qué importa para nosotros |
|---|---|---|
| Servidor + clientes | El servidor tiene los PTY; los clientes solo dibujan. | Los agentes sobreviven a cerrar la terminal; el tablero y el puente también si corren en Herdr. |
| Detección por pantalla | Encuentra el proceso del agente y compara el fondo de la pantalla con reglas (*manifests* TOML por agente). | Funciona sin instalar nada en el agente, pero es heurística (ver trade-offs). |
| Integraciones | `herdr integration install <agente>` agrega un hook al agente. | En **OpenCode, Kimi, Kilo, Pi, OMP y MastraCode** el hook reporta estado (más confiable). En Claude Code, Codex y la mayoría, solo sirve para retomar la sesión tras reiniciar. |
| Socket API | JSON por línea en `~/.config/herdr/herdr.sock` (named pipe en Windows). 102 métodos y suscripción a eventos. | Es la vía del puente con Orchestra. |
| Reportes propios | `pane report-agent` / `report-metadata` | Cualquier agente o script puede declarar su estado o mostrar datos en la barra lateral. Orchestra lo usa para mostrar la tarea actual. |
| Worktrees | `herdr worktree create --branch X` crea el checkout y lo abre como workspace agrupado. | Aislamiento por agente sin scripts propios. |
| Máquinas SSH | `herdr --machine <perfil> agent list` | Agentes corriendo en servidores del municipio, vistos desde tu máquina. |
| Plugins | Manifiesto TOML que corre comandos en eventos, en paneles o como acciones. Sin sandbox. | El puente podría empaquetarse como plugin más adelante. |

**Agentes soportados.** Claude Code, Codex (OpenAI), OpenCode, GitHub Copilot CLI,
Cursor Agent, Gemini CLI (solo estado, "menos probado"), Qwen Code, Kimi, Kilo, Devin,
Droid, Grok, Amp, Kiro, Cline, Letta, Hermes, Qoder, Antigravity y otros. "OpenAI" en
la práctica es **Codex CLI**. Para usar modelos de OpenAI con otra interfaz, OpenCode
también los soporta.

## 3. Qué probé y qué pasó

| Prueba | Resultado |
|---|---|
| `herdr agent start a1-codex --kind codex` | ✅ detectado en segundos, con nombre propio |
| `herdr agent start a2-opencode --kind opencode` | ✅ detectado y `idle` en su prompt |
| Codex en su **pantalla de login** | ⚠️ Herdr lo marcó `idle`, no `blocked`. Confirma la advertencia de la doc: un estado `idle` no significa que el agente terminó |
| Claude Code en el sandbox | ✗ no arrancó por la red del entorno de prueba (no es un problema de Herdr). Su detección no quedó probada aquí |
| `agent.list` por socket y por CLI | ✅ JSON estable con `pane_id`, `name`, `agent`, `agent_status`, `cwd` |
| `pane read --source recent-unwrapped` en TUIs | ⚠️ vuelve vacío (pantalla alternativa). `--source visible` sí funciona. El tablero usa las dos |
| `pane report-metadata --token orch=…` | ✅ el token queda en el panel (barra lateral) |
| `agent focus` desde el tablero (`f`) | ✅ cambia el foco en Herdr |
| `pane report-agent` desde un proceso que termina | ⚠️ el agente desaparece al rato. El estado tiene que reportarlo el propio proceso del agente |
| `orch dash --herdr` | ✅ crea la pestaña "orchestra" con el tablero y el puente funcionando |
| Puente → tablero | ✅ Codex y OpenCode aparecen con tipo, estado, panel, pantalla, y sus tareas y decisiones reportadas con `orch` |

## 4. Ventajas para tu forma de trabajar

1. **Un solo lugar para todos los proveedores.** Claude orquesta y delega tareas
   acotadas en Codex u OpenCode (review, tests, migraciones), y todos se ven en el mismo
   tablero con sus tareas y decisiones de Orchestra.
2. **Te avisa cuándo te necesitan.** El estado `blocked` y las notificaciones evitan
   revisar paneles a mano; la statusline de Orchestra suma "⚠ N esperan decisión".
3. **Persistencia real.** Agentes, tablero y puente siguen corriendo si cerrás la
   terminal. Sirve para los días de home office y para el traslado.
4. **Resuelve el "panel al lado"** del tablero también en Windows, donde tmux no existe.
5. **Worktrees por agente** sin scripts propios: menos choques entre agentes en paralelo.
6. **Servidores remotos por SSH** (`--machine`): agentes cerca de los datos o del
   clúster, monitoreados desde tu notebook.
7. **Abierto y local:** Apache-2.0, sin cuenta ni telemetría. Las únicas salidas de red
   son los chequeos de versión y de manifests, y se apagan con
   `[update] version_check = false` y `manifest_check = false`. Importa cuando hay datos de salud.
8. **API pensada para automatizar:** `agent prompt --wait`, `agent wait --until blocked`,
   JSON con IDs estables. El orquestador puede coordinar a otros CLIs sin trucos de tmux.

## 5. Trade-offs y riesgos

| Riesgo | Detalle | Mitigación |
|---|---|---|
| **Proyecto joven (0.x)** | Releases cada 1–2 semanas y cambios de comportamiento entre versiones (en 0.9.5 cambió cómo se integra Codex). | Fijar versión en el equipo; el puente usa solo `agent list` y la CLI documentada. |
| **Detección heurística** | Por pantalla. Las pantallas que no reconoce las marca `idle`, y `blocked` es estricto (puede no ver un diálogo nuevo). | El protocolo exige verificar con `agent read` y criterios de aceptación antes de `task done`. En OpenCode, instalar su integración (reporta estado). |
| **Agentes que controlan agentes** | `agent prompt` y `send-keys` permiten que un agente escriba en otro, incluso aprobar diálogos. Abre la puerta a inyecciones de prompt entre agentes. | `--herdr` del instalador permite solo lecturas; arrancar, mandar prompts o teclas pide aprobación. Regla: nunca aprobar diálogos de otro agente sin el humano. |
| **Sin sandbox** | Ni los agentes ni los plugins están aislados: corren con tus permisos. | Igual que hoy; si hace falta aislamiento, wrappers (contenedor, `fence`) con `HERDR_AGENT=<agente>`. |
| **No mide tokens ni costo** | Herdr no expone contexto ni consumo. | Orchestra mide Claude Code. Codex y OpenCode quedan para la fase 2 (leer sus sesiones locales). |
| **Otra herramienta que aprender** | Atajos distintos de tmux; choca con shells que entran solos a tmux. | Arranca con mouse; poner `HERDR_ENV` en la condición del auto-attach. |
| **Rendimiento con muchos paneles** | Hay reportes de lentitud de render con más de 10 paneles. | En el piloto, 3–5 agentes. |
| **Concentración de mantenimiento** | Comunidad grande (~46k estrellas), pero el núcleo depende de pocos mantenedores. | Apache-2.0 permite hacer fork. El puente es fino: si Herdr desaparece, Orchestra sigue con sus hooks. |
| **Hooks en `~/.claude`** | `herdr integration install claude` agrega un hook global en `~/.claude/settings.json`. | Convive con los hooks de proyecto de Orchestra (se suman); es opcional, solo sirve para retomar sesiones. |
| **Doble estado** | Herdr dice cómo está el proceso; `orch` dice lo que el agente declara. Pueden no coincidir. | El tablero muestra los dos ("Estado en Herdr" y "Dice que hace"). La diferencia también es información. |

## 6. Alternativas

| Opción | Estado de agentes | Multi-proveedor | Persistencia | Windows | Comentario |
|---|---|---|---|---|---|
| **Herdr** | ✅ detección + hooks | ✅ ~25 CLIs | ✅ servidor | ✅ | La más completa para este caso |
| Subagentes nativos de Claude Code | Solo Claude (hooks) | ✗ | ✗ (viven en la sesión) | ✅ | Lo que Orchestra ya cubre |
| tmux (+ `orch dash --tmux`) | ✗ | ✅ (sin estado) | ✅ | ✗ (WSL) | Sin saber quién está bloqueado |
| Zellij | ✗ (solo campanas) | ✅ | ✅ | parcial | Pensado para una persona al teclado |
| workmux | con hooks por CLI | ✅ | vía tmux | ✗ | Depende de tmux |
| cmux | ✅ | ✅ | parcial | ✗ (solo macOS) | Descartado por plataforma |

## 7. Cómo encaja con Orchestra

Cada herramienta tiene un rol distinto, por eso conviven:

```
            HERDR (runtime)                         ORCHESTRA (intención y memoria)
  dónde corre cada agente y en qué estado    qué tarea tiene, qué decidió, qué falta decidir
  ─────────────────────────────────────      ───────────────────────────────────────────────
  paneles, workspaces, worktrees, SSH         tareas, decisiones, OD, ADRs, specs
  working / blocked / idle / done             contexto y uso de Claude Code (hooks + transcripts)
  notificaciones, foco, leer pantalla         tablero, statusline, roadmap
          │                                                   ▲
          └── herdr_bridge.py (agent list cada 1 s) ──────────┘
          ◄── orch.py dentro de un panel: manda HERDR_PANE_ID y muestra la tarea en la barra lateral
```

Lo que ya quedó implementado en el kit (v0.2):

- `herdr_bridge.py` / `orch bridge`: estado de todos los agentes de Herdr hacia el
  `.orchestra/` de cada proyecto, según el directorio de su panel (también desde worktrees).
- `orch dash --herdr`: pestaña "orchestra" en Herdr con el tablero y el puente.
- Unión automática **etiqueta ↔ panel**: un `orch … --agent a3-codex` dentro de un panel
  vincula ese agente aunque no lo hayas nombrado en Herdr.
- Tablero: bloque "Herdr" (tipo, estado, panel, directorio), **pantalla actual del
  agente** y `f` para saltar a su panel. Statusline con agentes bloqueados y para revisar.
- `AGENTS.md` con el protocolo para Codex, OpenCode y el resto (Claude sigue con CLAUDE.md y skills).
- Skill `orchestra-protocol`, sección C: cómo delegar desde Claude en otro CLI vía Herdr
  y qué no hacer.
- Etiquetas en minúscula (`a1-backend`): es la regla de nombres de Herdr.

## 8. Recomendación y plan

**Recomendación: adoptarlo en piloto, no todavía como estándar del equipo.** La
ventaja es grande (multi-proveedor, avisos de bloqueo, persistencia, Windows) y el
acople es bajo (un puente de ~200 líneas que se puede apagar). El riesgo principal
es la madurez (0.x) y la detección heurística, y los dos se acotan con versión fija y
con el protocolo.

| Fase | Qué | Criterio para avanzar |
|---|---|---|
| **0 · Piloto personal (1–2 semanas)** | Herdr con chequeos de red apagados. Claude como orquestador más 1 Codex u OpenCode en tareas acotadas (tests, review de diffs). `orch dash --herdr`. | Menos de 1 falso `idle`/`blocked` relevante por día; ningún incidente por `send-keys`; te ahorra revisar paneles. |
| **1 · Puente por polling** | ✅ hecho en este kit. | — |
| **2 · Más señal** | `events.subscribe` para avisos inmediatos; tokens y contexto de Codex y OpenCode desde sus sesiones locales; puente como plugin de Herdr. | El piloto lo justifica. |
| **3 · Equipo y remoto** | Versión fijada para el equipo; agentes en servidores municipales con `--machine`; guía corta para el equipo. | El piloto salió bien y hay casos reales en servidores. |

**Señales para abandonarlo:** cambios que rompan `agent list` o la CLI sin aviso, la
detección falla seguido con tus agentes, o el rendimiento se degrada con 5 o más paneles.
Como Orchestra no depende de Herdr, volver atrás es apagar el puente.

**Decisiones abiertas** que deja (para cargar con `orch ask` cuando arranque el piloto):

1. ¿Qué agente no-Claude se usa primero: Codex (cuentas OpenAI) u OpenCode (varios proveedores)?
2. ¿Los agentes delegados trabajan en worktree propio siempre, o solo cuando tocan más de N archivos?
3. ¿Se permite que el orquestador mande `agent prompt` sin aprobación en tareas de solo lectura (review)?

## 9. Fuentes

- Repositorio: https://github.com/herdrdev/herdr (README, CHANGELOG, `docs/next/website/src/content/docs/*`, `skills/herdr/SKILL.md`, `distribution/agent-guide.md`)
- Documentación: https://herdr.dev/docs/ (agents, integrations, socket-api, agent-automation, plugins, cli-reference)
- Reseña con pros y contras: https://www.bitdoze.com/herdr-agent-multiplexer/
- Comparación de alternativas: https://flaviocopes.com/herdr-alternatives/
- Otras reseñas: https://dev.to/andrew-ooo/herdr-review-the-agent-multiplexer-your-terminal-needed-li1 · https://jacar.es/en/herdr-terminal-agent-multiplexer/
