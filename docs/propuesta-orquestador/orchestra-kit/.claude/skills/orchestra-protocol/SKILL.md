---
name: orchestra-protocol
description: Protocolo para orquestar subagentes en paralelo y que cada uno reporte tareas, estado, decisiones y preguntas abiertas con orch.py, de modo que el tablero (orch dash) y la statusline muestren qué se está haciendo. Usar SIEMPRE que el orquestador vaya a lanzar subagentes (Task/Agent), al repartir las tareas de una spec, cuando un subagente recibe en su encargo una "etiqueta de agente", o cuando delegue trabajo en Codex, OpenCode u otro CLI de agentes dentro de Herdr.
---

# Protocolo Orchestra

Objetivo: que en cualquier momento se pueda ver **quién hace qué, qué se decidió,
qué está bloqueado y qué falta**, sin leer transcripts. Los hooks registran solos
la actividad técnica (herramientas, subagentes, consolas). Este protocolo agrega
la capa de **intención**: tareas, estado declarado, decisiones y preguntas.

Comando base (desde la raíz del repo o desde un worktree):

```bash
ORCH="python3 .claude/orchestra/orch.py"
```

Todas las llamadas son baratas, no piden permiso (están en `permissions.allow`) y
son seguras en paralelo (los IDs se asignan con lock).

---

## A. Si sos el ORQUESTADOR

### Antes de lanzar agentes
1. Leer la spec y los ADRs que cita. Correr `$ORCH preflight <spec>`.
   Si sale con código 1, no lanzar las tareas bloqueadas: avisar al usuario qué OD falta resolver.
2. Registrar las tareas (una por línea de la spec) con su dueño:
   ```bash
   $ORCH task add "Endpoint GET /reclamos" --id T-014-1 --spec 014 --agent a1-backend
   ```
3. Elegir **etiquetas** cortas y estables, en minúscula: `a1-backend`, `a2-frontend`, `a3-tests`…
   (formato `[a-z][a-z0-9_-]`, máx. 32: es la misma regla que Herdr usa para nombrar agentes,
   así la etiqueta de `orch` y el nombre en Herdr coinciden).
   Reglas de partición: un agente por área de archivos; dos agentes nunca editan el
   mismo archivo; si tienen que hacerlo, usar worktrees separados.

### Al lanzar cada subagente
Incluir **siempre** este bloque al principio del prompt (completando los datos):

```text
Tu etiqueta de agente es a1-backend.
Spec: docs/specs/014-mapa-reclamos-147/spec.md — tareas a tu cargo: T-014-1, T-014-2.
ADRs a respetar: ADR-0009.
Seguí el protocolo de .claude/skills/orchestra-protocol/SKILL.md (sección B) y
reportá con: python3 .claude/orchestra/orch.py <comando> --agent a1-backend
No crees ADRs ni edites docs/open-decisions.md a mano: usá `orch ask`.
Al terminar devolvé: qué hiciste, archivos tocados, decisiones (IDs) y preguntas abiertas (IDs).
```

La frase "Tu etiqueta de agente es X" la usa el tablero para vincular el
subagente técnico (agent_id del hook) con tu etiqueta. No la cambies de formato.

### Mientras trabajan
- Revisar el tablero (`orch dash`) o `$ORCH summary` para ver bloqueos.
- Cuando aparece una OD: si podés resolverla con un ADR existente, resolverla
  (`$ORCH resolve OD-007 --answer "…" --adr ADR-0009`). Si es nueva y de
  arquitectura, **preguntarle al usuario** (puerta humana) y luego escribir el ADR (skill `adr`).
- Registrar tus propias decisiones con `--agent orquestador`.

### Al recibir el resultado de un subagente
1. Verificar contra los criterios de aceptación de la spec (no confiar en "listo").
2. `$ORCH task done T-014-1 --agent a1-backend --note "14 tests verdes"` (o `block` con motivo).
3. Tildar la tarea en la spec (`[x]`) y, si cambió algo de alcance, actualizar la spec.
4. Consolidar las decisiones de nivel `diseño`/`arquitectura` que el subagente
   registró: ¿alguna merece ADR? Si sí, puerta humana → ADR.

---

## B. Si sos un SUBAGENTE (recibiste "Tu etiqueta de agente es …")

Usá siempre `--agent <tu etiqueta>`.

| Momento | Comando |
|---|---|
| Al arrancar | `$ORCH task start T-014-1 --agent a1-backend` |
| Cada vez que cambiás de foco (no en cada paso) | `$ORCH status a1-backend "Escribiendo tests del endpoint"` |
| Tomás una decisión con alternativas reales | `$ORCH decide "Paginación" --agent a1-backend --chosen cursor --options "offset;cursor" --why "lista que cambia en vivo" --level diseño --task T-014-1` |
| Encontrás algo que no te toca decidir | `$ORCH ask "¿…?" --agent a1-backend --blocks "T-014-2" --assume "…"` |
| Te bloqueás | `$ORCH task block T-014-2 --agent a1-backend --note "espera OD-005"` |
| Terminás una tarea | `$ORCH task done T-014-1 --agent a1-backend --note "qué quedó y cómo se verificó"` |
| Aparece trabajo nuevo necesario | `$ORCH task add "…" --spec 014 --agent a1-backend` (y mencionarlo en tu resultado) |

### Niveles de decisión

- **trivial** (nombres, formato, orden de funciones) → no registrar.
- **menor** (elección local, reversible en minutos) → `decide --level menor`.
- **diseño** (contrato de un módulo, patrón, librería relevante) → `decide --level diseño`.
- **arquitectura** (datos, integración, seguridad, infraestructura, contradice un ADR)
  → **no decidir**: `orch ask` y seguir con un supuesto reversible o frenar esa parte.

### Reglas

- Respetá las *Reglas para agentes* de los ADRs citados. Si una te parece mal, `orch ask`.
- No toques archivos fuera de tu área sin avisarlo en tu resultado.
- No resuelvas preguntas abiertas de otros agentes.
- Si te quedás sin contexto o el trabajo es más grande de lo previsto, cerrá lo que
  tengas, registrá el estado con `task block`/`status` y devolvé el resultado parcial.

---

## C. Agentes de otros proveedores con Herdr (Codex, OpenCode, Gemini, Copilot…)

Solo aplica si estás dentro de Herdr (`test "$HERDR_ENV" = 1`). Los subagentes de
Claude Code (Task/Agent) siguen igual; esto es para delegar en **otro CLI**.

1. **Panel hermano** (no robar el foco del usuario):
   ```bash
   herdr pane split --current --direction right --cwd "$PWD" --no-focus   # → .result.pane.pane_id
   ```
   Para trabajo que toca muchos archivos, mejor un worktree propio:
   `herdr worktree create --branch a3-codex --no-focus` (abre un workspace aparte).
2. **Arrancar el agente con su etiqueta como nombre:**
   ```bash
   herdr agent start a3-codex --kind codex --pane <pane_id>      # kinds: herdr agent
   ```
3. **Encargo:** el mismo bloque de la sección A (etiqueta, spec, tareas, ADRs) más:
   "Reportá con `python3 .claude/orchestra/orch.py … --agent a3-codex`; las reglas
   están en AGENTS.md". Enviarlo y esperar:
   ```bash
   herdr agent prompt a3-codex "<encargo>" --wait --timeout 1800000
   ```
4. **Si vuelve `blocked`:** leer la pantalla (`herdr agent read a3-codex --lines 60`) y
   **preguntarle al usuario**. Nunca aprobar diálogos de otro agente con `send-keys`
   por tu cuenta: es una decisión humana (permisos, comandos destructivos, gastos).
5. **`idle` no significa "terminó bien":** Herdr marca `idle` también ante pantallas que
   no reconoce (por ejemplo, el login de Codex). Verificar con `herdr agent read` y
   contra los criterios de aceptación antes de `orch task done`.
6. **Cerrar:** cuando la tarea está verificada, salir del agente (`herdr agent send-keys
   a3-codex ctrl+c` o su comando de salida) para liberar el panel.

El puente (`orch bridge`, o `orch dash --herdr` que lo abre solo) hace que estos
agentes aparezcan en el tablero con su estado de Herdr y lo que dicen hacer por `orch`.

---

## Qué ve cada uno

- **Statusline de Claude Code** (abajo de la consola): contexto, uso del plan,
  agentes activos, tareas, bloqueos y OD abiertas.
- **Tablero** (`orch dash`, `orch dash --herdr` o en otra terminal): árbol desplegable
  orquestador → agentes → tareas/decisiones/preguntas/actividad, roadmap con línea
  de tiempo, contexto por agente y con qué está ocupado, procesos y consolas, log en vivo.
- **Texto** (`orch summary`): para que el orquestador relea el estado tras compactar.
