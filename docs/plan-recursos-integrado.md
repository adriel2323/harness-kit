# Plan integrado: recursos de la máquina, Postgres de test y un camino cómodo para el agente

> **Para retomar:** leé primero `docs/traspaso-recursos.md` (estado, decisiones y próximos pasos).

Estado: **Fases 0, 1 y 2 hechas; Fase 3 lado kit (R3.1) hecha; `update-all` corrido en 22/22 proyectos (2026-12-04)**. Pendiente: R3.0/R3.2/R4.1 (features de `web-artefactos` y `mcp-datos`, con puerta humana), R2.7 (medición en sesiones reales) y Fase 5 (muestreo R5.1 en curso hasta el 2026-12-11).

**Este documento manda en orden y alcance.** Los dos planes de origen quedan como detalle de diseño:

- `docs/plan-recursos-maquina.md` (Plan 1): turno, admisión, vigilante, shim de Docker.
- `docs/plan-testdb-compartido.md` (Plan 2): servidor Postgres de test compartido.

Cuando este plan y uno de ellos dicen cosas distintas, vale este. La tabla «Qué cambia de los planes de origen» lista cada diferencia.

## Por qué hacía falta un tercer plan

La evaluación de los dos planes contra el código y las transcripciones del incidente encontró cinco cosas que ninguno de los dos cubría:

1. **Los agentes no improvisaron por capricho.** En `web-artefactos` (sesión `5161f925…`, `~/.claude-trabajo`), los dos subagentes hicieron:

   ```
   nohup bash $S/run_gremlins.sh > gremlins_areas.log 2>&1 &
   timeout 540 bash -c 'until grep -q ALLDONE …; do sleep 10; done'
   ```

   Chocaron con tres límites del agente:

   - una llamada a Bash dura como mucho 600 s;
   - el `sleep` en primer plano está bloqueado;
   - un subagente tiene que seguir vivo hasta tener el resultado.

   El Plan 1 prohíbe `nohup`, pero no da una alternativa. Encima, su `HARNESS_MUTATION_WAIT_MAX=1800` en primer plano supera el techo de 600 s: la herramienta corta el proceso y el agente vuelve a improvisar.
2. **Hay un deadlock por reentrada.** Si un proceso que ya tiene el turno lanza otro que pide el mismo turno, el segundo se bloquea. Comprobado con `flock` (ver «Validaciones de hoy»). En el Plan 1 eso pasa cuando un runner se relanza a sí mismo vía `heavy.sh` o cuando la mutación llama a `run-tests.sh` sin `--one`.
3. **El hook `Stop` corre al final de cada respuesta, no al cerrar la sesión.** En `web-artefactos` eso es `go test -race ./...` cada vez. Las transcripciones tienen entre ~44 y ~180 líneas con el resultado de ese hook por sesión. Es el consumo recurrente más grande, y ningún plan lo tocaba.
4. **Ya hubo un turno inventado a mano y funcionó.** En `mcp-datos`, el lead y los agentes usaron `flock -o ~/munisn/.mcp-pesado.lock` más «drivers» escritos en el scratchpad: un archivo por corrida y una lista para retomar desde donde se cortó. Ver `mcp-datos/harness-kit/progress/mutation_sql_postgres.md`. Lecciones:
   - el turno compartido sirve;
   - hace falta **reanudar lotes** sin reescribir scripts;
   - los drivers del scratchpad se pierden y no dejan rastro.
5. **La mutación solo con unitarias es la palanca más grande.** En `hacienda` llevó la mutación de más de 4 h a 2 min 7 s (`docs/plan-mutacion-solo-unitarias.md`). Va antes que `testdb`, que acelera la integración, no la mutación.

## Principios (lo que necesita el agente para no improvisar)

1. **Todo lo largo tiene un camino permitido:** `harness-heavy submit` + `harness-heavy wait`. Nunca `nohup`, `&`, `setsid` ni scripts propios.
2. **Cada wrapper termina con una línea `RESULT=` que se puede leer de forma automática.** El agente lee esa línea, no el log.
3. **Cada exit code tiene una acción definida** (tabla abajo). Ningún resultado deja al agente sin saber qué hacer.
4. **Lo pesado va de a uno.** El lead nunca lanza dos subagentes de fase pesada (mutación, suite de integración) en paralelo. El turno ordenaría las corridas igual, pero el segundo se quedaría esperando con su contexto cargado.
5. **Las protecciones fallan abiertas si se rompen ellas mismas.** Un error del hook o del turno nunca bloquea todo el Bash de todas las sesiones. Sí bloquean cuando detectan un uso prohibido.
6. **Reentrada sin turno.** Dentro de una corrida que ya tiene turno (`HARNESS_HEAVY_RUN_ID` presente), cualquier llamada pesada corre directo.
7. **Medir antes de calibrar.** Los umbrales finos (PSI, admisión) llegan después de una semana de `harness-heavy sample`, no antes.

## Contratos nuevos

### `harness-heavy` (`tools/heavy.sh` → `tools/heavy_gate.py`)

| Comando | Qué hace | Qué imprime |
|---|---|---|
| `run --class mutation\|suite -- <cmd>` | Pide turno, corre en primer plano con `guard-mem` y suelta el turno. Para corridas que entran en 9 min | Salida del comando + `RESULT=` |
| `submit --class … [--label txt] -- <cmd>` | Crea `run_id`, se desacopla de la sesión y **adentro** espera turno, corre y escribe el estado. Vuelve al instante | `RUN=<id> state=queued log=<ruta>` |
| `wait <id> [--max 540]` | Espera hasta que termine o hasta `--max` | `RUN=<id> state=queued\|running\|done\|blocked exit=N elapsed=Ns` + la línea `RESULT=` si terminó |
| `status [--json]` | Quién tiene el turno, quién espera, corridas recientes | Una línea por corrida |
| `resume <id>` | Relanza los ítems pendientes o sin veredicto de un lote | Igual que `submit` |
| `reap` | Limpia scopes y contenedores huérfanos de corridas muertas | Qué limpió |
| `sample` | Imprime métricas de la máquina para calibrar | Una línea con las métricas |

- **Estado de cada corrida:** `~/.local/state/harness-kit/heavy/runs/<id>/` con `cmd`, `cwd`, `log`, `status.json` y, si es un lote, `items.json`. Queda en disco: es la trazabilidad de qué corrió, cuándo, dónde y con qué resultado.
- **Exit de `wait`:** el exit de la corrida si terminó; **99** si sigue en cola o corriendo.
- **Lotes reanudables:** `run-mutation.sh a.go b.go c.go` bajo `submit` registra un veredicto por archivo en `items.json`. `resume` sigue desde el primero sin veredicto. Esto reemplaza los drivers del scratchpad de `mcp-datos`.

### Línea `RESULT=`

```
[harness] RESULT=pass|fail|blocked|disabled|usage exit=N class=mutation|suite|one run=<id> dur=<s>s [campos propios]
```

En la mutación, los campos propios son `score= killed= lived= not_covered= timed_out= scope=unit|integration files=N`. La imprimen:

- `run-tests.sh` y `run-mutation.sh`;
- `gremlins-runner.sh` y `stryker-runner.sh`;
- `init.sh`;
- `testdb.sh exec`.

### Exit code → acción

| Exit | Significa | El subagente | El lead |
|---|---|---|---|
| 0 | Verde | Sigue | — |
| 1 / 3 | Sobrevivientes / evidencia truncada | `fail` (nunca PASS con 3) | Vuelve al `tdd_craftsman` |
| 2 | La suite sin mutar está roja | `blocked` | Vuelve al `tdd_craftsman` |
| 64 | Uso inválido (por ejemplo, tags pesados) | Corrige la llamada; no la repite igual | — |
| 75 | No hubo turno o se abortó por recursos | Un solo `wait`/reintento; si vuelve a dar 75, `blocked` con el motivo | Le avisa al humano; no reintenta en bucle |
| 78 | Mutación deshabilitada en la config | `blocked` | Decide el humano (habilitarla o eximir la feature) |
| 99 | `wait`: sigue corriendo | Vuelve a llamar a `wait` | — |
| 137 | El cgroup mató un proceso por memoria | Lo reporta como hallazgo (test o mutante patológico); no reintenta | Lo registra |

## Fases

Cada ítem tiene un ID para la trazabilidad: commits (`feat(heavy): R1.2 …`), entradas del historial y la tabla de estado final.

### Fase 0 — Higiene inmediata, sin infraestructura nueva

| ID | Qué | Hecho cuando |
|---|---|---|
| R0.1 | `init.sh` (paso 6): la suite completa pasa por `bash tools/run-tests.sh`, que tiene techo de memoria, en vez de `eval` | `init.sh` corre dentro de un scope `run-*` (se ve en `systemctl --user list-units --type=scope`) |
| R0.2 | Log del hook `Stop` por worktree: `progress/.init-last.log` en vez de `/tmp/harness_init.log` (hallazgo del 2026-11-12) | Dos sesiones en paralelo no se pisan el log |
| R0.3 | `run-mutation.sh`: si `HARNESS_MUTATION_CMD` es `echo…`, `true`, `:` u `off`, sale con **78** y `RESULT=disabled` | `web-artefactos` con su config actual da 78 |
| R0.4 | Reglas transitorias en los agentes (`mutation_tester`, `tdd_craftsman`, `judge`, `craftsman_lead` y espejos opencode): nada de `nohup`, `&` ni scripts propios para lo pesado; una corrida por llamada, de hasta 9 min; si no alcanza, devolver `partial` con lo hecho y que el lead decida; lo pesado de a uno; el `mutation_tester` no amplía la red por su cuenta, se lo pide al lead; tabla de exit codes | `mirror-check.sh` sin drift; las reglas aparecen en los 4 agentes |
| R0.5 | `kernel.sysrq=244` en `/etc/sysctl.d/99-sysrq.conf` | Aplicado con OK del usuario (requiere `sudo`) |

### Fase 1 — Camino permitido y turno

| ID | Qué | Hecho cuando |
|---|---|---|
| R1.1 | `heavy_gate.py` + `heavy.sh`: `run`, `submit`, `wait`, `status`, `resume`, `reap`, `sample`. Turno con `fcntl.flock`, capacidad 2 (mutación=2, suite=1). Reentrada por `HARNESS_HEAVY_RUN_ID`. Sin cola FIFO aparte (ver validación V3). Línea `RESULT=` | Tests de V1, V2 y del deadlock en verde |
| R1.2 | **Solo el aborto de emergencia** del vigilante: `MemAvailable < 1G` o swap > 60% → TERM, a los 10 s KILL, limpieza y 75. No hay admisión fina todavía | Un proceso que crece 200 MB/s se aborta y no quedan huérfanos |
| R1.3 | Conectar el turno: `run-mutation.sh` (clase mutación), `run-tests.sh` sin `--one` (clase suite). `--one` y el hook `PostToolUse` quedan sin turno. Hook `Stop`: espera 60 s; si no consigue turno, avisa «NO es verde» y deja `progress/.suite-pendiente`. La raíz del proyecto sale de `git rev-parse --show-toplevel` del directorio actual | `init.sh` durante una mutación avisa, no falla y crea la marca |
| R1.4 | `tools/gremlins-runner.sh` en el kit. Base: la versión `1609e0` de `mcp-datos-archivo*`; la diferencia con la `093f3f` es solo la jaula de memoria (por el mutante de `escaner.go` que llegó a 14 GB el 2026-12-02), y esa jaula pasa a `guard-mem.sh`. `--workers` = `HARNESS_EFFECTIVE_WORKERS`; `-p=${HARNESS_GO_TEST_P:-2}`; tags pesados → **64** salvo `HARNESS_MUTATION_ALLOW_INTEGRATION=1`. Se suma a `KIT_MACHINERY`, al `chmod` y a `profiles/go.sh` | `test_gremlins_runner.py` en verde |
| R1.5 | Hook `PreToolUse` (Bash) a nivel usuario (`hook-heavy.sh` + `hook_heavy.py`):<br>**Falla abierto:** cualquier excepción → exit 0 + registro.<br>**Contexto:** toma `cwd` del JSON del hook; lee scripts ejecutados y heredocs con un tope de 256 KB.<br>**Bloquea:** mutadores directos.<br>**Bloquea y sugiere `submit`:** `nohup`/`setsid`/`&` alrededor de comandos de test o mutación.<br>**Avisa:** `-tags integracion` y `docker run … postgres` directos.<br>Deja pasar `harness-heavy …` y los wrappers | Tabla de unos 35 comandos en `test_hook_heavy.py`, que incluye el patrón exacto del incidente y un hook que se rompe (debe dar exit 0) |
| R1.6 | `install.sh --machine`, `--machine --uninstall`; `update-all.sh` refresca la copia de usuario. Hook con ruta absoluta en los 3 `settings.json` (`~/.claude`, `~/.claude-trabajo`, `~/.claude-personal`), con merge sin pisar nada. Para apagarlo: `HARNESS_GUARD=off` por sesión o `.harness-guard-off` por carpeta, siempre con registro | `test_install_machine.py` en verde; ensayo en un worktree |
| R1.7 | Los agentes pasan de la regla transitoria R0.4 al contrato `submit`/`wait`. El lead corre `harness-heavy status` al arrancar y antes de cada fase pesada | Ensayo: una mutación de más de 10 min se completa sin `nohup` |

### Fase 2 — Menos trabajo repetido

| ID | Qué | Hecho cuando |
|---|---|---|
| R2.1 | **Caché del hook `Stop` (decisión E1).** La huella es `sha1` de: HEAD + `git diff HEAD --binary` + hash de los archivos sin trackear (no ignorados) + `harness.config.sh` + `HARNESS_TEST_CMD`. Si coincide con `progress/.suite-verde`, imprime «suite ya verde para este estado (huella X)» y no la vuelve a correr. Si hay `.suite-pendiente`, la suite corre siempre | Dos `Stop` seguidos sin cambios: el segundo tarda menos de 1 s. Se mide la tasa de aciertos durante una semana |
| R2.2 | **Mutación solo con unitarias en el kit** (`plan-mutacion-solo-unitarias.md`). Go: build tags. Python: `-m 'not integration'`. Vitest: config de mutación aparte. El `mutation_tester` informa `scope=unit\|integration` | Perfiles go/python/node con el knob; el `mutation_tester` lo reporta |
| R2.3 | Lotes reanudables (`items.json` + `resume`) | Cortar un lote a la mitad y reanudarlo sin repetir lo que ya tiene veredicto |
| R2.4 | Línea `RESULT=` en todos los wrappers | Cada wrapper la imprime; tests de formato |
| R2.5 | **Sobre + cuerpo** en la entrega de cada subagente: `progress/.handoff/<fase>-<feature>.json`, escrito por la herramienta `harness handoff`, con los campos mecánicos y `next_action` de valores fijos. La prosa sigue igual. Ver `docs/propuesta-comunicacion-agentes.md` | El Gatekeeper valida el sobre contra el `RESULT=` del run; un `score_raw` bajo el umbral salta solo |
| R2.6 | Si falta el `SubagentHandback`, el lead lee el sobre del disco antes de mandar un `SendMessage` | Se mide: `SendMessage` + `TaskStop` de recuperación de ~76 a menos de 20 por cada 6 sesiones |
| R2.7 | Medir que `harness-heavy status` (R1.1) reemplaza la vigilancia a mano | Llamadas `docker`/`pgrep` del lead: de ~128 a menos de 15 por cada 6 sesiones |
| R2.8 | `harness state`: el estado del trabajo en un vistazo (feature activa, puerta, último `RESULT` por fase, sobres, `.suite-pendiente`, corridas vivas). El lead lo corre al arrancar | Lecturas de `progress/` para reconstruir estado: de ~36k a menos de 8k tokens por cada 6 sesiones |

### Fase 3 — `testdb` v1 recortado, piloto en `web-artefactos`

| ID | Qué | Hecho cuando |
|---|---|---|
| R3.0 | `web-artefactos` pasa de Postgres 17 a 16, porque producción usa 16. **Va como feature de ese proyecto**, por su propio flujo (`tdd_craftsman` en modo refactor), no como edición a mano. Es independiente de `testdb` | Integración en verde contra `postgres:16` |
| R3.1 | `testdb.py` + `testdb.sh` **v1**: `up`, `down`, `status`, `acquire`, `release`, `exec`, `who`, `log`, `gc`; **solo modo `db`**, con plantilla; roles sin `CREATEROLE`; `audit.jsonl`; epoch. La vida del lease es pid + `starttime` + epoch + TTL, **sin depender del turno de heavy_gate**. `gc` además exige que no haya conexiones | `test_testdb.py` (docker falso) y `test_testdb_docker.py` en verde |
| R3.2 | Adaptador Go + piloto: los 2 `TestMain` de `web-artefactos` usan el lease si existe `HARNESS_TESTDB_ADMIN_URL`. Va como feature del proyecto, igual que R3.0. `identidad_escritura_integracion_test.go` queda en opt-out | Medición antes y después (bytes escritos, contenedores creados, tiempo; mediana de 3) |
| R3.3 | Decidir P2-D6 (`ALLOW_INTEGRATION`) con la medición de R3.2 | Decisión registrada en el historial |

### Fase 4 — `testdb` en `mcp-datos`

| ID | Qué | Hecho cuando |
|---|---|---|
| R4.1 | `mcp-datos` y sus clones: pasar de 17 a 16; `pgprueba.Levantar` usa el lease si existe la variable; roles fijos declarados en `HARNESS_TESTDB_ROLES`/`SHARED_ROLES`. **Esto también resuelve los contenedores huérfanos**, sin tocar Ryuk (ver E4). Como feature de ese proyecto | 0 contenedores `org.testcontainers.lang=go` después de una corrida de integración cortada con `kill -9` |

**Quedan fuera de `testdb` hasta nuevo aviso (E3):**

- `hacienda` ×3: ya usa 16; tiene unas 88 referencias a testcontainers y tests que pausan el servidor. Se reconsidera solo si el piloto muestra una ganancia grande.
- `entorno-ia-campaña`: ya tiene un contenedor fijo con un esquema por test, y funciona.
- `kit-datos`: opt-out por naturaleza.

### Fase 5 — Calibración (solo con datos)

| ID | Qué | Cuándo |
|---|---|---|
| R5.1 | `harness-heavy sample` cada 5 min durante una semana de trabajo normal (timer de usuario o hook) | Al cerrar la Fase 1 |
| R5.2 | Admisión antes de arrancar (memoria, PSI `full`, swap, contenedores) y workers `auto`, con los umbrales sacados de R5.1 y leídos solo de `machine.conf` (P1-D6) | Con una semana de muestras |
| R5.3 | Vigilante de presión sostenida (2 muestras) | Ídem |
| R5.4 | Shim de Docker | **Solo si** la medición muestra contenedores de corrida sin límites después de las Fases 3 y 4. Mientras tanto, los límites van en `Dedicado()` de los adaptadores |

## Qué cambia de los planes de origen

| Pieza | Antes | Ahora |
|---|---|---|
| P1 1a, cola `queue.lock` | Cola FIFO aparte | Se quita en la v1: `flock` atendió en orden en 20/20 corridas (V3). Se reconsidera si `status` muestra corridas que se saltean el orden |
| P1 1a, espera de 1800 s | En primer plano | Adentro de `submit`; en primer plano, `run` solo para lo que entra en 9 min |
| P1 1b, relanzarse con turno | Sin regla de reentrada | Reentrada por `HARNESS_HEAVY_RUN_ID` (V1) |
| P1 1d, hook | Bloquea mutadores | Además: falla abierto, `cwd` del JSON, bloquea `nohup`/`&` de comandos pesados y sugiere `submit` |
| P1 Etapa 2, admisión | Fase 2 del plan original | Fase 5, con datos |
| P1 Etapa 3, vigilante | Presión sostenida + emergencia | Emergencia en la Fase 1; presión sostenida en la Fase 5 |
| P1 Etapa 4, shim | Siempre | Condicional (R5.4) |
| P1, hook `Stop` | Turno + 60 s | Lo mismo **+ caché por huella** (R2.1) + log por worktree (R0.2) |
| P2, modos | `db`, esquema, rollback, TEMP | `db` en la v1. El rollback y TEMP son de cada proyecto, no del tool |
| P2, vida del lease | pid, turno de heavy_gate o conexiones | pid + `starttime` + epoch + TTL; las conexiones solo como guarda de `gc` |
| P2, orden de adopción | `web-artefactos` → `entorno-ia` → `mcp-datos` → `hacienda` | `web-artefactos` → `mcp-datos`; `entorno-ia` y `hacienda` fuera |
| P2, 17 → 16 | Dentro del piloto | Feature propia de cada proyecto, antes del piloto |
| P2, cambios en tests de cada proyecto | Sin dueño | Por el flujo del arnés de ese proyecto (`tdd_craftsman`), no editados a mano |

Todo lo demás de los planes de origen se mantiene: P1 D1 a D8, P2 D1 a D8, knobs, nombres, roles, auditoría y verificación.

## Decisiones (usuario, 2026-12-04, tarde)

| | Decisión | Qué implica |
|---|---|---|
| E1 | **Caché del hook `Stop` aceptada** | R2.1: si el árbol no cambió desde la última suite verde, no se repite |
| E2 | **Orden aceptado:** mutación solo con unitarias antes de `testdb`; shim y admisión fina postergados | Fases 2, 3 y 5 |
| E3 | **`hacienda` (y `entorno-ia`) fuera de `testdb`** por ahora | Fase 4 solo con `mcp-datos` |
| E4 | **Ryuk sigue desactivado en `mcp-datos`** (investigado; ver «Validaciones de hoy», V5) | Los huérfanos los resuelve `testdb` (R4.1); mientras tanto, `harness-heavy reap` limpia `org.testcontainers.lang=go` de corridas muertas |

## Validaciones de hoy (2026-12-04)

| | Qué | Resultado |
|---|---|---|
| V1 | Un proceso con el turno lanza un hijo que pide el mismo `flock` con otro descriptor | El hijo **queda bloqueado** (timeout 124). Confirma el deadlock: hace falta la reentrada |
| V2 | Un hijo desacoplado (`setsid`) hereda el descriptor y el padre muere | El hijo **retiene el turno** hasta terminar y lo libera al morir. Es lo que necesita `submit`. Contracara: un proceso ajeno que herede el fd lo retiene (por eso existen `status` y `reap`) |
| V3 | 6 esperando sobre el mismo `flock`, 20 repeticiones | Atendidos en orden de llegada 20/20. La nota de `mcp-datos` («flock no atiende en orden») venía de esperas con reintento, no del kernel |
| V4 | Costo de la huella del árbol (R2.1) sobre `mcp-datos` | **12 ms** |
| V5 | ¿Por qué Ryuk está desactivado en `mcp-datos`? | Es a propósito: DDR-002 (entorno sin red). Ryuk se pide a un registro y se descartó espejarlo porque su tag lo fija la versión de testcontainers-go. Además, `pruebas/contenedores/postgres_test.go:39` y el paso godog @s14 **exigen** que esté desactivado: reactivarlo sería un cambio de spec. Costo observado: el contenedor huérfano `sweet_montalcini` en `judge_sql_postgres.md:184`. (La imagen `testcontainers/ryuk:0.14.0` está en la máquina, pero es de otro proyecto.) |
| V6 | Copias de `gremlins-runner.sh` | 8 copias en 2 versiones: `093f3f` (`mcp-datos`, `-sql`, `-oracle`) y `1609e0` (`mcp-datos-archivo*`). La única diferencia es la jaula `systemd-run` con 6G |
| V7 | Cantidad de corridas del hook `Stop` | Entre ~44 y ~181 líneas con su resultado por sesión en `web-artefactos` y `mcp-datos` |
| V8 | Controladores delegados y PSI | `cpu memory pids` (sin `io`); `/proc/pressure/*` disponible; swap de 3 GB |

## Riesgos

- **`submit` también es un proceso en segundo plano.** Si el hook deja pasar `harness-heavy submit`, un agente podría envolver cualquier cosa. Mitigación: `submit` solo acepta clases conocidas y registra el comando en `status.json`; `status` lo muestra.
- **La caché del `Stop` puede tapar una dependencia externa que cambió** (otra base o servicio). Mitigación: la huella incluye config y comando; el lead corre la suite sin caché antes de cerrar una feature (`init.sh --no-cache`).
- **El hook a nivel usuario afecta sesiones que no son del arnés** (trabajo de datos). Mitigación: falla abierto, solo bloquea mutadores y `nohup` de comandos pesados, y se apaga con `HARNESS_GUARD=off`.
- **Mientras dure la regla transitoria (R0.4), las corridas de más de 9 min quedan `partial`.** Es incómodo pero seguro, y dura solo hasta R1.7.
- Los riesgos de los planes de origen siguen valiendo.

## Trazabilidad

- **Dónde queda cada cosa:**
  - las corridas, en `~/.local/state/harness-kit/heavy/runs/<id>/` (`harness-heavy status`);
  - `testdb`, en `~/.local/state/harness-kit/testdb/audit.jsonl`;
  - las decisiones y cierres, en `iteraciones/HISTORIAL.local.md`;
  - los commits citan el ID (`R1.4`).
- **Al cerrar cada ítem:** marcarlo en esta tabla con la fecha y el commit, y sumar una línea al historial.

| ID | Estado | Fecha | Commit / nota |
|---|---|---|---|
| R0.1 | **hecho** | 2026-12-04 | `init.sh` paso 6: las dos ramas con `guard-mem` (la suite por `run-tests.sh`). Sin commit |
| R0.2 | **hecho** | 2026-12-04 | `tools/stop-hook.sh`: log en `progress/.init-last.log`, salida `RESULT=` de una línea en verde y fallas sin color en rojo. Sin commit |
| R0.3 | **hecho** | 2026-12-04 | `run-mutation.sh`: `echo`/`true`/`:`/`off`/`false`/`printf` → 78 + `RESULT=disabled`. Sin commit |
| R0.4 | **hecho** | 2026-12-04 | `docs/recursos-agentes.md` + sección «Recursos de la máquina» en lead, `tdd_craftsman`, `judge`, `mutation_tester` (y espejos opencode) + `CLAUDE.md`/`AGENTS.md`; el `mutation_tester` le pide al lead escalar la red. Sin commit |
| R0.5 | **hecho** | 2026-12-04 | `/etc/sysctl.d/99-sysrq.conf` con `kernel.sysrq=244` (corrido por el usuario); verificado en `/proc/sys/kernel/sysrq` |
| R1.1 | **hecho** | 2026-12-04 | `tools/heavy_gate.py` + `heavy.sh`: run/submit/wait/status/reap/sample, turno con capacidad, reentrada; 22 tests (`test_heavy_gate.py`). `resume` queda para R2.3 |
| R1.2 | **hecho** | 2026-12-04 | Aborto de emergencia (1G / 60%, solo de `machine.conf`), TERM + KILL al grupo, limpieza de contenedores `harness.run=<id>` |
| R1.3 | **hecho** | 2026-12-04 | `harness_heavy_wrap` en `harness-env.sh`; run-mutation (después del 78), run-tests sin `--one`, stryker/gremlins-runner; init.sh 75 + `.suite-pendiente`; stop-hook espera 60 s y no falla; raíz del worktree desde el cwd. Bug encontrado por los tests: bucle con `HARNESS_GUARD=off` (corregido). 9 tests (`test_recursos_fase1.py`) |
| R1.4 | **hecho** | 2026-12-04 | `tools/gremlins-runner.sh` (base `1609e0`, jaula → guard-mem, exit 64 con tags pesados, línea `RESULT=`), `profiles/go.sh`; 10 tests. Agente Sonnet |
| R1.5 | **hecho** | 2026-12-04 | `tools/hook_heavy.py` + `hook-heavy.sh`: falla abierto, ~22 ms, 39+ casos (`test_hook_heavy.py`). Agente Sonnet |
| R1.6 | **hecho** | 2026-12-04 | `install.sh --machine` / `--uninstall` (merge sin pisar, backup, idempotente; uninstall borra solo archivos conocidos), `update-all.sh` refresca; 3 tests con HOME temporal. Agente Sonnet |
| R1.7 | **hecho** | 2026-12-04 | Agentes, `CLAUDE.md`, `AGENTS.md` y `docs/recursos-agentes.md` con `submit`/`wait`, `status` y `.suite-pendiente` (agente Haiku). **Despliegue:** `install.sh --machine` aplicado (hook activo en las 3 configs; verificado en vivo bloqueando `cargo mutants`). `update-all.sh` a los 22 proyectos registrados: **pendiente de OK del usuario** (sobrescribe la maquinaria de cada uno, que no está en git). Ensayo de una mutación real de más de 10 min: en el primer uso real |
| R2.1 | **hecho** | 2026-12-04 | `init.sh` usa `progress/.suite-verde` (huella HEAD + diff + sin trackear + config + comando); `--no-cache` para el cierre del lead; `.suite-pendiente` fuerza correr; Stop marca `cached=1`. Agente Sonnet |
| R2.2 | **hecho** | 2026-12-04 | `docs/mutation-testing.md` (sección de módulo puro con recetas por stack), knob `HARNESS_MUTATION_TEST_GLOB` en perfiles (por ahora declarativo: lo aplican las recetas de cada stack y en Go los tags del runner), `harness_bootstrap` lo detecta y propone, `mutation_tester` informa el «Conjunto de pruebas». Agente Sonnet. Validación en un proyecto real: pendiente |
| R2.3 | **hecho** | 2026-12-04 | `harness-heavy submit --each … -- CMD {}` (lote bajo un solo turno, veredicto por ítem en `status.json`), `wait` con resumen compacto (solo los fallos), `resume [--include-failed]`; 4 tests nuevos |
| R2.4 | **hecho** | 2026-12-04 | `RESULT=` en run-tests (suite/one), init.sh, mutate.py (score/killed/lived/total/timed_out/scope) y stryker-runner (score parseado; killed/lived `?`). 17 tests en `test_recursos_fase2.py`. Agente Sonnet |
| R2.5 | **hecho** | 2026-12-04 | `tools/harness_state.py` + `harness.sh handoff` (valida enums y artifact, cruza con el `RESULT=` del run: `mismatch` → exit 65; `warning` si `score_raw` < umbral), `docs/handoff.md`, regla en `tdd_craftsman`, `judge` y `mutation_tester` (+ espejos). Agente Sonnet |
| R2.6 | **hecho** | 2026-12-04 | Gatekeeper del lead: si no llega el informe, `harness.sh handoff-show` antes de `SendMessage`. Agente Sonnet |
| R2.7 | pendiente: medir sobre 6 sesiones reales. `update-all` ya corrido (2026-12-04): 22/22 proyectos en `ee0a085`, 0 fallidas | | |
| R2.8 | **hecho** | 2026-12-04 | `harness.sh state` (feature activa, sobres, marcas de suite, corridas vivas, último `RESULT` del Stop), en el arranque del lead. La aprobación de escenarios no tiene marca en el arnés: `state` remite a `progress/current.md`. Agente Sonnet |
| R3.0 | **hecho** | 2026-12-04 | Feature 8 `postgres_16` de `web-artefactos`, rama `chore/postgres-16` (973d521 + cierre dcd89c5, sin merge ni push: decide el usuario). Integración verde contra 16 (run r62qnac, 41 s); judge aprobado; mutación no aplicable (decisión del usuario) |
| R3.1 | **hecho** (v1) | 2026-12-04 | `tools/testdb.py` + `testdb.sh` (`harness-testdb`): up/down/status/acquire/release/exec/who/log/gc, plantilla por hash de migraciones, rol por lease sin CREATEROLE, REVOKE CONNECT entre proyectos y **barrido** de las bases que el código crea por su cuenta, epoch **dentro del cluster** (un `docker restart` sobre tmpfs conserva los labels pero no los datos). 4 tests con Docker real (`test_testdb.py`, ~16 s). Desvío: no hay variante con docker falso; los casos de borde se probaron contra el contenedor real |
| R3.2 | **hecho** | 2026-12-04 | Merge de3474c en `feat/p08-archivo-mvp` (sin push). Judge aprobado; mutación no aplicable (decisión del usuario). Feature 9 `testdb_piloto` de `web-artefactos`, enfoque mixto (decisión del usuario), rama `feat/testdb-piloto` (e8975e2). Medianas de 3, mismo conteo de tests (pass=479 skip=1): **antes** 2 contenedores / 391 MB / 24 s; **sin lease** (tmpfs+fsync=off) 2 / 101 MB / 5 s; **con lease** 1 / 13 MB / 6 s. La mayor parte del ahorro sale de tmpfs+fsync=off, no del lease |
| R3.3 | **hecho** (decisión) | 2026-12-04 | P2-D6 decidido por el usuario: la mutación sigue **solo con unitarias** por defecto. `ALLOW_INTEGRATION=1` se habilita por proyecto solo si su integración corre con Postgres en RAM (tmpfs + fsync=off) y tarda menos de ~10 s por paquete. `web-artefactos` cumple, pero tiene la mutación deshabilitada (D-7): hoy no cambia nada |
| R4.1 | **hecho** | 2026-12-06 | Feature 48 `contenedores_en_ram` de `mcp-datos` (worktree `mcp-datos-r41`, rama `feat/48-pg-prueba-en-ram`, merge `cba68c4` en `feat/publicar-archivo`, sin push; judge APPROVED ronda 2; mutación no aplicable). Enfoque (humano): sin lease ni roles fijos (los tests usan superusuario) y la imagen sigue en 17 (producción 15; matriz DDR-002 17/18). Postgres con `PGDATA=/var/lib/postgresql/ram` en tmpfs (en tmpfs sobre `/data` rompe 18; sobre `/var/lib/postgresql` el `VOLUME` de 17 lo tapa con un volumen en disco: lo cazaron el judge y `medir.sh` por imagen); MySQL en tmpfs; `LevantarDetenible` en disco para Detener/Reanudar; etiqueta `harness.run` en los tres helpers; Oracle en disco. **Medianas de 3:** base 13 contenedores/3044 MB/122 s (pass=2415) → 15/2175 MB/97 s (pass=2427): −29 % disco, −20 % tiempo. Lo que queda es casi todo Oracle. **Criterio:** `kill -9` a mitad de `pgprueba` deja 1 contenedor etiquetado y `harness-heavy` lo borra al cerrar la corrida: 0 huérfanos. **Lección:** los tests de la infraestructura de pruebas costaban más de lo que ahorraban (12 contenedores extra, 4.5 GB); presupuesto de 1 contenedor por helper |
| R5.1 | **en curso** | 2026-12-04 | timer de usuario `harness-sample.timer` (cada 5 min, `harness-heavy sample --log` → `~/.local/state/harness-kit/heavy/samples.jsonl`). Quitar: `systemctl --user disable --now harness-sample.timer`. Revisar el 2026-12-11 para R5.2/R5.3 |
| R5.2 | pendiente (con datos) | | |
| R5.3 | pendiente (con datos) | | |
| R5.4 | condicional | | |
