# Traspaso — plan de recursos de la máquina (para quien siga)

> Escrito el 2026-12-06 para que otra sesión o cuenta de Claude retome sin depender de la conversación
> anterior. **Leé esto primero**, después `docs/plan-recursos-integrado.md` (el plan que manda, con la tabla
> de seguimiento al final) y, si existe, `iteraciones/HISTORIAL.local.md` (bitácora local; las entradas del
> 2026-12-04 cuentan cada fase con su porqué). Rama del kit: `feat/recursos-maquina` (sin push; nada mergeado a `main`).

## 1. De qué se trata

La máquina se colgaba cuando varios agentes corrían a la vez suites, mutación y contenedores de Postgres
(cuelgue del 2026-12-04: ~177 contenedores en 17 min). Se unificaron dos planes
(`docs/plan-recursos-maquina.md` y `docs/plan-testdb-compartido.md`) en **`docs/plan-recursos-integrado.md`**,
con Fases 0–5 e ítems R0.1…R5.4.

En este repo **actuás como `craftsman_lead`** (ver `CLAUDE.md`). Los archivos del kit (`tools/`, `docs/`,
`install.sh`…) sí los editás vos; el código y los tests de los **proyectos** los escribe el `tdd_craftsman`, los
aprueba el `judge` (Opus) y vos cerrás (R1).

## 2. Qué está hecho

| Fase | Estado | Qué quedó |
|---|---|---|
| 0 | hecho | techo a la suite, log del Stop por worktree, exit 78 (mutación deshabilitada), reglas para agentes. R0.5 (sysrq=244) hecho por el usuario |
| 1 | hecho | turno global `harness-heavy` (`tools/heavy_gate.py`): `run`/`submit`/`wait`/`status`/`resume`; hook de usuario `PreToolUse(Bash)` (`tools/hook_heavy.py`) que bloquea mutación directa y pesado en segundo plano y **avisa** de lo demás; `gremlins-runner.sh`; `install.sh --machine` |
| 2 | hecho | caché del Stop (`progress/.suite-verde`, `./init.sh --no-cache` para cerrar), línea `[harness] RESULT=` en todos los wrappers, lotes reanudables (`submit --each`, `resume`), mutación solo unitarias, sobre de entrega (`tools/harness.sh handoff|handoff-show|state`, `docs/handoff.md`) |
| 3 | hecho | `testdb` v1 (`tools/testdb.py`, comando `harness-testdb`); R3.0 y R3.2 en `web-artefactos` (ver §4); R3.3 decidido |
| 4 | **pendiente** | R4.1 `mcp-datos` y clones |
| 5 | **en curso** | R5.1 muestreo; R5.2–R5.4 esperan datos |

Commits del kit, del más nuevo al más viejo: `e52245b` R3.3 · `3f1f13b` R3.2 · `9e6e015` fix hook + handoff ·
`fe6372f` R3.0 · `7bc8d5b` update-all · `ee0a085` R5.1 · `0797db9` Fase 3 · `8d834bb` Fase 2 · `d45b5c4` Fase 1 ·
`d20ef74` Fase 0. Tests del kit: `python3 -m unittest discover -s tools/tests` (126 OK, ~60 s; 4 usan Docker real)
y `bash tools/mirror-check.sh`.

## 3. Estado vivo de la máquina (no está en git)

- **Instalación de usuario** (`bash install.sh --machine`): `~/.local/share/harness-kit/`,
  `~/.local/bin/harness-heavy`, `~/.local/bin/harness-testdb`, y el hook en `~/.claude`, `~/.claude-personal` y
  `~/.claude-trabajo` (`settings.json`, backups `settings.json.bak-harness`). **Otra cuenta de Claude en esta
  máquina ya tiene el hook** si usa uno de esos tres directorios; si usa otro, correr `bash install.sh --machine`
  (o agregar su directorio). Umbrales en `~/.config/harness-kit/machine.conf`.
- **Estado**: `~/.local/state/harness-kit/heavy/` (runs, `events.log`, `samples.jsonl`) y
  `~/.local/state/harness-kit/testdb/` (`audit.jsonl`, leases, `admin.pass`).
- **Servidor `harness-pg16`** (Postgres 16 en tmpfs, puerto 127.0.0.1:55416): se levanta solo en el primer
  `acquire`/`exec`; puede estar detenido, no es un problema. `harness-testdb status | gc | who <base> | log`.
- **Timer `harness-sample.timer`** (systemd de usuario, cada 5 min → `samples.jsonl`). Quitar:
  `systemctl --user disable --now harness-sample.timer`. **Ojo:** solo muestrea con la máquina encendida (estuvo
  apagada del 2026-12-04 14:08 al 2026-12-06 14:18). La revisión de R5.2/R5.3 no va por fecha sino por cantidad:
  apuntar a ~500 muestras (≈ una semana de trabajo); `wc -l ~/.local/state/harness-kit/heavy/samples.jsonl`.
- **22 proyectos** con el kit actualizado por `update-all.sh` a `ee0a085` (registro en `.harness-installs`).

## 4. `web-artefactos` (`/home/adriel2323/munisn/web-artefactos`, rama `feat/p08-archivo-mvp`)

- Feature 8 `postgres_16` (R3.0): integración de Postgres 17 a 16. Merge `efc8a26`.
- Feature 9 `testdb_piloto` (R3.2): con `HARNESS_TESTDB_ADMIN_URL` usa el lease; los tests con superusuario
  levantan un contenedor propio bajo demanda; todo contenedor propio en tmpfs + fsync=off. Merge `de3474c`.
  Medianas de 3 (pass=479 skip=1 en todos): antes 2 contenedores/391 MB/24 s · sin lease 2/101 MB/5 s · con
  lease 1/13 MB/6 s. **El grueso del ahorro es tmpfs + fsync=off, no el lease.**
- **Sin push** (en ese repo `main` dispara el deploy; decide el usuario). Commits **sin trailers de
  co-autoría** (el repo los quitó a propósito). La feature 7 `areas_jerarquia` sigue `in_progress` y no es nuestra.
- `init.sh` de ese proyecto falla si hay 2 features `in_progress`: trabajar en worktree y cerrar antes de mergear.
- Mutación deshabilitada en el proyecto (D-7); el usuario declaró «no aplicable» para las features 8 y 9.

## 5. Decisiones tomadas (no re-litigar)

- **E1** caché del Stop: sí. **E2** orden de fases: el del plan. **E3** `hacienda` fuera de `testdb`.
  **E4** Ryuk sigue deshabilitado; los huérfanos se resuelven con `testdb`/R4.1.
- **P2-D3** `testdb` nunca hace fallback a un contenedor dedicado: si no levanta, falla claro.
- **P2-D6 / R3.3** (2026-12-04): mutación **solo unitarias** por defecto; `ALLOW_INTEGRATION=1` por proyecto solo si
  su integración corre con Postgres en RAM y tarda < ~10 s por paquete.
- **Comunicación entre agentes:** híbrida. Prosa obligatoria + sobre JSON corto (`harness.sh handoff`) que el lead
  valida contra el disco (`docs/propuesta-comunicacion-agentes.md`). R2.7 mide si sirve.
- **Modelos por fase:** `model-map.yaml` (spec/design/judge = opus; gherkin/tdd = sonnet; mutation/bootstrap = haiku).

## 6. Pendiente, en orden sugerido

1. **R4.1 `mcp-datos`** (`/home/adriel2323/munisn/mcp-datos`). Al 2026-12-06 existen además `mcp-datos-archivo`,
   `mcp-datos-archivo-37…40`, `mcp-datos-local`, `mcp-datos-oracle` y `mcp-datos-sql`: casi todos son **worktrees** de
   `mcp-datos` con features en curso (`feat/archivo-e1*`, `feat/18-sql-oracle`, `fix/15-cancelacion-pg`);
   `mcp-datos-local` es otro repo. Confirmar con el usuario cuáles siguen vivos. El cambio va en una rama propia
   de `mcp-datos`; los worktrees lo reciben cuando sus ramas se actualicen:
   1. Medir la línea base de la integración con `tools/medir.sh` (3 corridas, siempre dentro de `harness-heavy`).
   2. Feature del proyecto (por su flujo, con `tdd_craftsman` en worktree): Postgres de prueba de 17 a 16 y en
      tmpfs + fsync=off (`pgprueba.Levantar`). Es lo barato y lo que más ahorra.
   3. Después, el lease de `testdb` si existe la variable; roles fijos en `HARNESS_TESTDB_ROLES` y
      `HARNESS_TESTDB_SHARED_ROLES` (`mcp_app`, `archivo_app`…, compartidos con `web-artefactos`).
   4. Medir de nuevo y anotar en la tabla del plan.
   Antes de lanzar: preguntar al usuario el enfoque si aparecen tests que necesiten superusuario (en
   `web-artefactos` eligió «mixto»).
2. **Commits del kit en los proyectos:** `update-all` dejó archivos del kit modificados sin commitear en cada repo
   (ej. `ia_muni_frontend` 47, `protocolo-emergencia` 24, `mcp-datos` 21, `web-artefactos` 20). No commitear en
   repos ajenos sin OK del usuario.
3. **Nuevo `./update-all.sh`** (pedir OK al usuario): lleva a los proyectos el fix `9e6e015` de `harness.sh handoff`
   (resuelve la raíz desde el cwd, incluido el layout `harness-kit/`). El hook ya está al día (es de máquina).
   Probar antes con `--dry-run`.
4. **R2.7:** medir la comunicación entre agentes sobre 6 sesiones reales (depende del punto 3).
5. **Fase 5:** con ~500 muestras, sacar umbrales para R5.2 (admisión) y R5.3 (vigilante); R5.4 (shim de Docker)
   solo si la medición muestra contenedores sin límites.
6. **Del kit, cuando se pueda:** `HARNESS_MUTATION_TEST_GLOB` está documentado en los perfiles pero ningún script lo
   lee aún; la receta de Rust (`cargo mutants -- --lib`) no está validada; `stryker-runner` no informa
   `killed`/`lived`.

## 7. Cómo trabajar sin colgar la máquina (resumen de `docs/recursos-agentes.md`)

- Todo lo pesado va por el turno: `harness-heavy submit --class suite|mutation [--label T] [--each I…] -- CMD` y
  después `harness-heavy wait <id> --max 540` (exit 99 = sigue; volver a llamar). Nunca `&`, `nohup` ni mutador
  directo (el hook lo bloquea).
- Leer la línea `RESULT=`/`ITEMS`, no el log entero. Exit 75 = sin turno o abortado; 78 = mutación deshabilitada
  (decide el humano); 64 = uso.
- Una cosa pesada a la vez; `harness-heavy status` antes de lanzar.
- Postgres de prueba: `harness-testdb exec --template none -- <cmd>`, no `docker run postgres`.
- Al terminar cada fase: actualizar la tabla de `docs/plan-recursos-integrado.md`, agregar entrada a
  `iteraciones/HISTORIAL.local.md` (si existe en tu copia), commit con
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` en este repo. No commitear `.env` ni
  `progress/current.md` (tiene cambios del usuario) ni los docs sin trackear que no son de este plan.
