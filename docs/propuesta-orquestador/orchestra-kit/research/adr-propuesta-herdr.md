# ADR-NNNN: Herdr como runtime de agentes no-Claude (piloto)

- **Estado:** Propuesto
- **Fecha:** 2026-11-12
- **Decisores:** Adriel
- **Relacionado:** research/herdr.md · OD sobre agente inicial, worktrees y prompts sin aprobación

> Para usarlo: copialo a `docs/decisions/` con `orch adr new "Herdr como runtime de agentes no-Claude"`
> y pegá este contenido. Pasalo a *Aceptado* solo después del piloto.

## Contexto
Orchestra muestra tareas, decisiones y contexto de Claude Code y sus subagentes. Queremos
delegar también en otros CLIs (Codex de OpenAI, OpenCode, Gemini) y verlos en el mismo
tablero, saber cuándo esperan una decisión humana y que el trabajo sobreviva a cerrar la terminal.

## Opciones consideradas
1. **Solo subagentes de Claude Code** — ya funciona, pero no incluye otros proveedores.
2. **tmux + scripts propios** — multi-proveedor, pero sin estado de agentes y sin Windows.
3. **Herdr + puente a Orchestra** ← propuesta.
4. **Plataformas con interfaz propia (bb, T3 Code)** — reemplazan la vista de cada agente; demasiado cambio.

## Decisión
Adoptar Herdr **en piloto** como runtime para agentes que no son Claude Code. Orchestra
sigue siendo la fuente de tareas, decisiones, OD, ADRs y specs. Herdr aporta estado,
persistencia, worktrees y control de los paneles. Se unen con `herdr_bridge.py`.

## Consecuencias
- ✅ Todos los agentes visibles en un tablero, con alertas de bloqueo.
- ✅ Persistencia y "panel al lado" también en Windows.
- ⚠️ Herdr está en 0.x: hay que fijar la versión y revisar el CHANGELOG antes de actualizar.
- ⚠️ El estado sale de leer la pantalla: `idle` no prueba que el agente terminó.
- ⚠️ Sin tokens ni contexto para agentes no-Claude hasta la fase 2.
- ❓ Agente inicial, política de worktrees y prompts sin aprobación → OD a abrir.

## Reglas para agentes
- Ningún agente aprueba diálogos de otro agente (`herdr agent send-keys`) sin el humano.
- `idle` en Herdr no es "terminado": verificar con `herdr agent read` y con los criterios de la spec.
- Nombres y etiquetas en minúscula (`a3-codex`), iguales en Herdr y en `orch`.
- Crear workspaces, pestañas o worktrees en Herdr solo si la tarea lo pide; por defecto, panel hermano con `--no-focus`.
- Chequeos de red de Herdr apagados (`[update] version_check = false`, `manifest_check = false`) en máquinas con datos de salud.
