# Plan: mutación con turno, chequeo de la máquina y techos que alcancen a Docker

Estado: **decidido, listo para implementar** (decisiones del usuario: 2026-12-04, ver «Decisiones tomadas»). Integra `docs/plan-mutacion-solo-unitarias.md` (Etapa 4). Para Postgres se complementa con `docs/plan-testdb-compartido.md`.

> **Orden y alcance: ver `docs/plan-recursos-integrado.md` (2026-12-04, tarde).** Ese plan manda cuando difiere de este; la tabla «Qué cambia de los planes de origen» lista cada diferencia. Este documento queda como detalle de diseño.

## Por qué

El 2026-12-04 a las 10:47 la notebook (Ubuntu 26.04.1 LTS nativo, 8 CPU, 15 GB de RAM, SSD SATA) se congeló y hubo que apagarla a la fuerza.

**Qué corría.** En `web-artefactos`, dos subagentes lanzaron cada uno, con `nohup … &`, una corrida de `gremlins unleash -i --workers 2 -t integracion`. El patrón fue:

1. El agente escribió un script (`run_gremlins.sh`).
2. Lo lanzó con `nohup bash script.sh &`.

En total:

- Eso daba 4 `go test` de integración a la vez.
- Cada mutante levantaba su propio `postgres:17`, que escribía entre 130 y 670 MB a disco.
- Se crearon unos 177 contenedores en 17 minutos.
- Encima corrían `go test -race ./...`, go vet, Chrome y otras sesiones.

**Qué mostraba la máquina.** `sar` a las 10:40: disco al 49% de uso, iowait 9,5%, commit al 209%. No hubo OOM kill: el sistema se ahogó en I/O y memoria.

**Por qué el arnés no lo frenó:**

1. En `web-artefactos`, `HARNESS_MUTATION_CMD` era un `echo`, o sea que la mutación estaba deshabilitada. Los agentes improvisaron llamando a gremlins directo.
2. `gremlins-runner.sh` no está en el kit. Solo hay copias sueltas en 8 instalaciones de `mcp-datos*`, en dos versiones distintas.
3. Nada coordina entre corridas: el kit no usa `flock` ni lee `/proc/pressure`. `guard-mem.sh` solo pone techo a su propio scope.
4. Los contenedores de Docker viven en `system.slice`, fuera de cualquier cgroup del arnés.
5. En `init.sh`, la línea 184 (hook `Stop`) hace `eval "$HARNESS_TEST_CMD"`, sin techo ni turno.
6. `systemd-run --user --scope` lanzado desde otro scope crea un scope hermano, no uno anidado: el proceso se escapa del de afuera.
7. Al usuario solo están delegados los controladores `cpu memory pids`; `io` no está, así que hoy no se puede poner `IOWeight`.
8. Los tests de `web-artefactos` levantan Postgres con `docker run` por la CLI, sin `--memory` y sin `fsync=off`.
9. En los worktrees no está `harness-kit/`, y `CLAUDE_PROJECT_DIR` apunta al repo principal (hallazgo del 2026-11-12). El hook y el wrapper no se encuentran, y eso empuja a los agentes a improvisar.

## Etapa 1 — Turno global, cerrar el atajo y sumar gremlins (prioridad máxima)

Solo con esta etapa, el incidente no habría pasado.

### 1a. Turno global por usuario: `tools/heavy_gate.py` + `tools/heavy.sh`

- **Dónde vive el turno:** locks en `${XDG_RUNTIME_DIR}/harness-heavy/`, compartidos entre proyectos, sesiones y subagentes.
- **Cómo se reparte** (**D1: la mutación corre sola**): hay `HARNESS_HEAVY_CAPACITY` = 2 slots. La mutación pesa 2, así que excluye todo lo demás. Una suite completa pesa 1, así que pueden convivir dos suites.
- **Orden:** una cola (`queue.lock`) da un orden aproximado de llegada.
- **Sobrevive a procesos muertos:** se usa `fcntl.flock` con un descriptor heredable. Si el proceso muere, el kernel libera el lock.
- **Comandos de mantenimiento:**
  - `heavy.sh status`: muestra quién tiene el turno y quién espera.
  - `heavy.sh reap`: limpia scopes huérfanos.
- **Espera con tope:** `HARNESS_MUTATION_WAIT_MAX` (1800 s) y `HARNESS_SUITE_WAIT_MAX` (600 s). Al vencer, sale con **exit 75**: "no hubo turno, no es veredicto".

### 1b. Conectar el turno a los wrappers

- **`run-mutation.sh`:** pasa por `heavy.sh run --class mutation`.
  - Si `HARNESS_MUTATION_CMD` es `echo`/`true`/`off`, sale con **exit 78** ("mutación deshabilitada") en vez de 0 en silencio.
  - La raíz del proyecto sale de `git rev-parse --show-toplevel` del directorio actual, no de la ubicación del kit. Así, en un worktree muta el worktree y no el checkout principal (D8).
- **`stryker-runner.sh` y `gremlins-runner.sh`:** si los llaman sin turno, se vuelven a lanzar a sí mismos a través de `heavy.sh`.
- **`guard-mem.sh`:**
  - Si ya está adentro de un scope (`HARNESS_GUARD_ACTIVE=1`), ejecuta el comando directo, sin crear otro.
  - Suma `CPUWeight=20` y `TasksMax=4096`.
  - Suma `IOWeight` solo si `io` está delegado (hoy no lo está, ver D7).

### 1c. `tools/gremlins-runner.sh` entra al kit

- Base: la versión de `mcp-datos-archivo`. La jaula `systemd-run` propia se reemplaza por `guard-mem.sh`.
- La línea base `go test` también va con techo.
- `--workers` toma `HARNESS_EFFECTIVE_WORKERS`, y `GOFLAGS` lleva `-p=${HARNESS_GO_TEST_P:-2}`.
- **Tags pesados.** Si los tags incluyen alguno de `HARNESS_MUTATION_HEAVY_TAGS` (`integracion integration e2e`), sale con **exit 64**.
  - Excepción: `HARNESS_MUTATION_ALLOW_INTEGRATION=1`, que se habilita por proyecto. Ver la decisión P2-D6 en `plan-testdb-compartido.md`. Ahí fuerza workers=1 y `-p=1`.
- **Instalación:**
  - Agregarlo a `KIT_MACHINERY` y al `chmod` de `install.sh`.
  - En `profiles/go.sh`, apuntar `HARNESS_MUTATION_CMD` al runner.
- **Antes del `--update`:** hacer diff de las 8 copias locales para no perder nada.

### 1d. Cerrar el atajo de llamar al mutador directo (D4)

- **Hook `PreToolUse` (Bash)** en `tools/hook-heavy.sh` + `hook_heavy.py`.
  - Parte el comando y le quita los envoltorios: `nohup`, `env`, `VAR=`, `timeout`, `setsid`, `nice` y `bash -c` (recursivo).
  - **También lee los scripts que se ejecutan** (`bash archivo.sh`, `sh archivo`, `./archivo.sh`) y las líneas de los heredoc. Ese es el patrón del incidente: script escrito y lanzado con `nohup bash script.sh`.
  - **Bloquea (exit 2)** si encuentra `gremlins`, `go-mutesting`, `stryker`, `mutmut`, `cosmic-ray`, `cargo mutants`, `pitest` o `mutate.py` llamados directo, y sugiere `run-mutation.sh`. Se permiten `--help` y `--version`.
  - **Avisa sin bloquear** ante `go test -tags integracion` (o `integration`/`e2e`) directo, y ante `docker run … postgres` directo. El aviso llega al modelo como salida no bloqueante del hook y sugiere `heavy.sh run --class suite` o `testdb.sh exec`.
  - **Sin centinela:** no hay un proceso de fondo que vigile la máquina. Si `heavy_gate` empieza a registrar "mutación fuera del arnés", se reconsidera.
- **opencode:** en `.opencode/agents/mutation_tester.md` y `tdd_craftsman.md`, poner `deny` a los mutadores.
- **Reglas en los agentes:** en `CLAUDE.md`, `AGENTS.md`, `mutation_tester.md`, `craftsman_lead.md`, `tdd_craftsman.md` y `judge.md`:
  - La mutación corre solo por `run-mutation.sh`, nunca con `nohup … &` ni desde scripts propios.
  - Nunca dos `mutation_tester` en paralelo.
  - Exit 75 o 78 significa `blocked`: no es PASS ni FAIL, y no se improvisa.
  - Nunca tags de integración en la mutación, salvo con `ALLOW_INTEGRATION` habilitado en el proyecto.
  - Nunca crear `.harness-guard-off` (ver 1e).

### 1e. Instalación a nivel usuario, con opción de apagarla (D8)

- **`install.sh --machine`:**
  - Copia las herramientas a `~/.local/share/harness-kit/` (`heavy_gate.py`, `heavy.sh`, `hook-heavy.sh`, `hook_heavy.py` y, del plan de Postgres, `testdb.py`).
  - Crea los atajos `~/.local/bin/harness-heavy` y `~/.local/bin/harness-testdb`.
  - Registra el hook `PreToolUse` con **ruta absoluta** en el `settings.json` de **las tres configuraciones de Claude**: `~/.claude`, `~/.claude-trabajo` y `~/.claude-personal`. Recorre `~/.claude*/` y hace un merge del JSON, sin pisar lo que ya haya.
- **Así cubre los worktrees y cualquier proyecto**, con o sin kit instalado. No depende de `CLAUDE_PROJECT_DIR`: el proyecto se identifica por el directorio actual.
- **Cómo apagarla en una ocasión puntual:**
  - **Por sesión:** lanzar con `HARNESS_GUARD=off claude`. El hook no hace nada y `heavy_gate` corre sin turno ni chequeos, dejándolo registrado. La variable la hereda el proceso de Claude Code, así que un agente no la puede cambiar desde adentro de la sesión.
  - **Por carpeta:** un archivo `.harness-guard-off` en la raíz del repo o en una carpeta superior. El hook lo respeta y deja registrado cada uso. Los agentes tienen prohibido crearlo.
  - **Desinstalar:** `install.sh --machine --uninstall` saca el hook de los tres `settings.json` y borra las copias.
- **Actualización:** `update-all.sh` también refresca la copia de usuario, para que no quede una versión vieja.

## Etapa 2 — Chequear la máquina antes de arrancar y ajustar workers

Después de conseguir el turno y antes de lanzar, `heavy_gate.py` mide:

- `MemAvailable` y swap usada, de `/proc/meminfo`.
- PSI de memoria, io y cpu, de `/proc/pressure/*`.
- Load por CPU.
- Cantidad de contenedores corriendo: `docker ps`, con timeout. Si falla, el dato queda "desconocido" y no bloquea. El contenedor `harness.testdb` no cuenta.
- Procesos pesados ajenos: `go test`, `*.test`, `gremlins`, `stryker`, `jest`, `vitest`, `pytest`, `cargo test`.
  - Si encuentra un mutador fuera de un scope `harness-heavy-*`, lo registra como "mutación fuera del arnés".

**De dónde salen los umbrales (D6):** solo de `~/.config/harness-kit/machine.conf`. `heavy_gate` **ignora** cualquier `HARNESS_ADMIT_*` o `HARNESS_WATCH_*` que llegue por el entorno o por `harness.config.sh`, para que un proyecto (o un agente que edite su config) no pueda relajarlos. Por proyecto solo se ajustan los workers, los timeouts y el techo de memoria de su propia corrida.

**Qué decide:**

- Si todo está bajo umbral, admite.
- Si no, suelta el turno y espera con backoff de 15 a 60 s. Al vencer el tope, sale con 75 y el motivo.

**Workers automáticos.** Con `HARNESS_MUTATION_WORKERS=auto`:

`clamp(1, (MemAvailable − ADMIT_MIN_MEM) / WORKER_MEM_EST, nproc/4)`

El resultado se exporta como `HARNESS_EFFECTIVE_WORKERS`.

**Calibración.** `heavy.sh sample` imprime las métricas para ajustar los umbrales en un día normal de trabajo.

**La suite completa también con turno:**

- `run-tests.sh` sin `--one` pasa a usar `--class suite`. `--one` y el hook `PostToolUse` quedan sin turno, para no frenar el ciclo de TDD.
- En `init.sh`, la línea 184 llama a `bash tools/run-tests.sh` en vez del `eval`.
- **Si no hay turno en el hook `Stop` (D3: avisar y seguir):**
  - El hook `Stop` espera turno solo `HARNESS_STOP_SUITE_WAIT_MAX` (60 s), no los 600 s, para que cerrar sesión no se trabe.
  - Si no lo consigue, **avisa** con "suite NO corrida: máquina ocupada (esto NO es verde)" y **no falla**: el exit code no cambia.
  - Para que el aviso no se pierda, deja la marca `progress/.suite-pendiente` con la fecha y el motivo.
  - El `craftsman_lead`, antes de cerrar una feature (R1), si existe la marca, corre la suite completa y borra la marca solo si pasa.

## Etapa 3 — Vigilante durante la corrida (D2: abortar, sin pausas)

`heavy_gate.py` queda afuera del scope `harness-heavy-<run_id>` y lo muestrea cada 5 s.

- **Aborta** con TERM y, a los 10 s, KILL, más la limpieza de contenedores, en dos casos:
  - **Presión sostenida:** cualquiera de estas condiciones durante `HARNESS_WATCH_ABORT_SAMPLES` muestras seguidas (2, o sea unos 10 s):
    - `MemAvailable < 2G`;
    - PSI de memoria `full avg10 > 10`;
    - PSI de io `full avg10 > 30`;
    - swap por encima del 40%.
  - **Emergencia**, al instante: `MemAvailable < 1G` o swap por encima del 60%.
- **Sale con 75** y una línea `[harness-heavy] RESULT=aborted reason=… metrics=…`. El `mutation_tester` lo reporta como `blocked`, no como PASS ni FAIL, y se reintenta cuando la máquina se libere.
- **Sin pausas:** no hay freezer, `docker pause`, histéresis ni la regla de "pausa + verde". Abortar libera la memoria al instante y el resultado nunca queda contaminado por timeouts estirados.
- **Al final siempre** (también tras error o abort):
  - borra los contenedores con `harness.run=<run_id>` y los de `HARNESS_DOCKER_REAP_LABELS` (nunca `harness.testdb`);
  - llama a `testdb.sh gc --run <run_id>`;
  - detiene el scope si quedó vivo.

## Etapa 4 — Docker y mutación solo con unitarias

> **Ver `docs/plan-testdb-compartido.md`.** Para Postgres, el servidor de test compartido (`testdb`) reemplaza `PG_FAST` y `PG_TMPFS` y simplifica el límite de contenedores y el `reap`. Esta etapa sigue valiendo para los contenedores en opt-out y para MySQL/Oracle.

- **Shim `tools/shims/docker`**, primero en el PATH durante las corridas. Solo actúa sobre `run` y `create`; ante cualquier duda de parseo, deja pasar el comando sin tocar.
  - Agrega `--label harness.run=…`.
  - Si el comando no los trae: `--memory 768m`, `--memory-swap` con el mismo valor, `--cpus 1` y `--pids-limit 512`.
  - **Postgres en opt-out:** `POSTGRES_INITDB_ARGS=--no-sync`, y `-c fsync=off -c synchronous_commit=off -c full_page_writes=off` si no hay comando después de la imagen.
  - **Como mucho 2 contenedores de corrida vivos a la vez:** el siguiente espera.
- **testcontainers (D5):** solo se documenta; el proxy del socket queda descartado.
  - Ryuk activo.
  - Un contenedor por paquete.
  - Límites vía `HostConfigModifier`.

  La admisión cuenta `org.testcontainers=true`. Para Postgres, el caso desaparece con `testdb`.
- **Solo unitarias**, integrando `plan-mutacion-solo-unitarias.md`:
  - Go: build tags (punto 1c).
  - Python: `-m 'not integration'`.
  - Vitest: config de mutación aparte.
  - El `mutation_tester` informa con qué conjunto de pruebas midió.

## Etapa 5 — Defensas de la máquina (D7: solo lo indispensable)

Van documentadas en `docs/recursos-maquina.md`. El kit nunca corre `sudo`: `install.sh --machine` solo imprime los comandos.

- **A aplicar (lo único indispensable):** `kernel.sysrq=244` en `/etc/sysctl.d/99-sysrq.conf`. Es el freno de emergencia: Alt+ImprPant+F mata al proceso que más memoria usa, y REISUB reinicia de forma segura, sin apagar a la fuerza. No tiene costo. Requiere `sudo`: se ejecuta con OK del usuario al implementar.
- **No se aplica por ahora** (documentado como opcional, para reconsiderar con mediciones):
  - **earlyoom:** no se instala; `systemd-oomd` ya está activo y competirían. En esta máquina (26.04), `user@.service` trae `ManagedOOMMemoryPressure=kill` al 50% y `-.slice` tiene `ManagedOOMSwap=auto` (no `kill`): oomd no actúa por swap ni mira io o `system.slice`.
  - `vm.dirty_background_bytes` / `vm.dirty_bytes`.
  - Delegar `io` al usuario.
  - `harness-test.slice`.
  - Centinela (ver D4).

## Etapa 6 — Tests del kit y despliegue

- **Tests nuevos** en `tools/tests/`:
  - `test_heavy_gate.py`: `/proc` falso, locks, SIGKILL del dueño, timeout 75, workers automáticos, abort por presión sostenida (N muestras) y por emergencia, umbrales leídos solo de `machine.conf` (los del entorno se ignoran), y `HARNESS_GUARD=off`.
  - `test_hook_heavy.py`: tabla de unos 30 comandos con resultado bloquea/avisa/permite. Incluye scripts ejecutados con mutadores adentro, heredocs, `.harness-guard-off` y `HARNESS_GUARD=off`.
  - `test_docker_shim.py`.
  - `test_gremlins_runner.py`.
  - La prueba de `guard-mem` que no anida.
  - `test_install_machine.py`: merge del hook en varios `settings.json` sin pisar hooks existentes, y `--uninstall`.
- **Todos los defaults viven en `heavy_gate.py`**, así que la protección llega con `--update` aunque el proyecto no toque su config.
- **Orden de despliegue:**
  1. Kit con tests en verde.
  2. `--update` de prueba en `web-artefactos` y en un `mcp-datos-archivo`.
  3. Diff de las copias de `gremlins-runner.sh`.
  4. `install.sh --machine` (hook de usuario en las 3 configuraciones).
  5. Ensayo.
  6. Commit.
  7. `update-all.sh --dry-run` y después `update-all.sh`.
  8. En `web-artefactos`, `HARNESS_DOCKER_REAP_LABELS="archivo-almacen-integracion=1"`.
  9. Aplicar `kernel.sysrq=244`, con OK del usuario.

## Knobs (defaults para 8 CPU / 15 GB)

**De máquina** (`~/.config/harness-kit/machine.conf`, **el único lugar donde se leen**):

| Knob | Default |
|---|---|
| `HARNESS_HEAVY_CAPACITY` | 2 (mutación=2, suite=1) |
| `HARNESS_ADMIT_MIN_MEM_AVAIL` / `HARNESS_ADMIT_MAX_SWAP_PCT` | 4G / 25 |
| `HARNESS_ADMIT_MAX_PSI_MEM` / `HARNESS_ADMIT_MAX_PSI_IO` (avg60) | 10 / 10 (a calibrar con `sample`) |
| `HARNESS_ADMIT_MAX_LOAD_PER_CPU` / `HARNESS_ADMIT_MAX_CONTAINERS` / `HARNESS_ADMIT_MAX_HEAVY_PROCS` | 0.9 / 8 / 2 |
| `HARNESS_WATCH_INTERVAL` | 5 s |
| `HARNESS_WATCH_ABORT_MEM_AVAIL` / `HARNESS_WATCH_ABORT_SWAP_PCT` | 2G / 40 |
| `HARNESS_WATCH_ABORT_PSI_MEM` / `HARNESS_WATCH_ABORT_PSI_IO` (full avg10) | 10 / 30 |
| `HARNESS_WATCH_ABORT_SAMPLES` | 2 |
| `HARNESS_WATCH_HARD_MEM_AVAIL` / `HARNESS_WATCH_HARD_SWAP_PCT` (abort inmediato) | 1G / 60 |

**De proyecto** (`harness.config.sh`, con `${VAR:-default}`):

| Knob | Default |
|---|---|
| `HARNESS_HEAVY_GATE` | `on` (`off` \| `warn`) |
| `HARNESS_MUTATION_WAIT_MAX` / `HARNESS_SUITE_WAIT_MAX` / `HARNESS_STOP_SUITE_WAIT_MAX` | 1800 / 600 / 60 s |
| `HARNESS_MUTATION_WORKERS` / `HARNESS_WORKER_MEM_EST` | `auto` / 1536M |
| `HARNESS_DOCKER_SHIM` / `HARNESS_DOCKER_MEM` / `HARNESS_DOCKER_CPUS` / `HARNESS_DOCKER_MAX_CONTAINERS` | `on` / 768m / 1 / 2 |
| `HARNESS_DOCKER_PG_FAST` | `on` (solo para opt-out de testdb) |
| `HARNESS_DOCKER_REAP_LABELS` | vacío |
| `HARNESS_MUTATION_HEAVY_TAGS` / `HARNESS_MUTATION_ALLOW_INTEGRATION` | `integracion integration e2e` / 0 |
| `HARNESS_GREMLINS_WORKERS` / `HARNESS_GO_TEST_P` | 2 / 2 |
| `HARNESS_MUTATION_MEM_MAX` | 4G (Stryker), 6G (gremlins) |

**De sesión o carpeta:** `HARNESS_GUARD=off` (al lanzar Claude) o el archivo `.harness-guard-off` (en el repo).

**Exit codes nuevos:**

- 75: no corrió o se abortó por recursos.
- 78: mutación deshabilitada en la config.
- 64: uso inválido (tags pesados).

## Decisiones tomadas (usuario, 2026-12-04)

| | Decisión | Qué implica en el plan |
|---|---|---|
| D1 | La mutación corre **sola** | Capacidad 2 y la mutación pesa 2 (1a) |
| D2 | **Abortar**, no pausar | Etapa 3 sin freezer, `docker pause` ni histéresis; abort por presión sostenida o emergencia |
| D3 | **Avisar y seguir** si el hook `Stop` no consigue turno | Espera de 60 s, aviso explícito "NO es verde", marca `progress/.suite-pendiente` que el lead resuelve antes de cerrar una feature |
| D4 | **Avisar sin bloquear** la integración directa; **sin centinela** | El hook bloquea solo los mutadores directos (también dentro de scripts que se ejecutan) y avisa ante `-tags integracion` y `docker run postgres` |
| D5 | **Documentar** testcontainers; sin proxy de socket | Etapa 4; para Postgres lo resuelve testdb |
| D6 | Umbrales **solo en `machine.conf`** | `heavy_gate` ignora umbrales del entorno o del proyecto |
| D7 | **Solo lo indispensable** | Solo `kernel.sysrq=244`, con OK del usuario al implementar; todo lo demás queda opcional sin aplicar |
| D8 | **Instalación a nivel usuario**, con opción de apagarla | 1e: `install.sh --machine`, hook en los 3 `settings.json`, `HARNESS_GUARD=off` por sesión, `.harness-guard-off` por carpeta y `--uninstall`. Raíz por `git rev-parse` del directorio actual |

## Riesgos

- **El shim parsea la CLI de Docker, que es frágil.** Mitigación: lista blanca de subcomandos y, ante cualquier duda, dejar pasar el comando sin tocar.
- **El hook se esquiva** con un intérprete distinto de bash (Python, Make) o con un script generado y ejecutado de otra forma. Mitigaciones:
  - el hook lee los scripts de shell que se ejecutan;
  - `heavy_gate` registra la "mutación fuera del arnés";
  - el wrapper se vuelve a lanzar a sí mismo con turno.

  Si aparecen registros, se reconsidera el centinela.
- **`.harness-guard-off` es una puerta trasera** si un agente lo crea. Mitigación: la regla en los agentes, el registro de cada uso y que el archivo se ve en `git status`.
- **Con D3 (avisar y seguir) puede cerrarse una sesión sin suite.** Mitigación: la marca `.suite-pendiente` y el chequeo del lead antes de cerrar una feature.
- **Abortar pierde lo avanzado** de una corrida larga. Mitigación: la admisión no deja arrancar con la máquina cargada.
- **Un descriptor heredado puede retener el turno.** Mitigación: `heavy.sh status` y `heavy.sh reap`.
- **El PSI de io depende de la máquina:** `some avg10` ronda 15 en reposo. Por eso se usa `full` y se calibra con `sample`.
- **Las instalaciones sin actualizar no participan del turno.** La admisión igual cuenta sus procesos, y el hook de usuario las cubre igual.

## Verificación

`tools/tests/drill-saturation.sh` corre cada escenario dentro de un `systemd-run --user --scope -p MemoryMax=…` y con umbrales relativos al estado actual, así el ensayo no puede tumbar la máquina.

- **Etapa 1:**
  - Dos proyectos con `HARNESS_MUTATION_CMD="sleep 40"`: el segundo queda en cola.
  - `kill -9` al primero: el segundo arranca enseguida.
  - El hook con `nohup gremlins … &` da 2. Un script con `gremlins unleash` lanzado con `nohup bash x.sh &` también da 2.
  - `go test -tags integracion ./...` directo pasa, con aviso.
  - Tags de integración en `gremlins-runner` dan 64.
  - `web-artefactos` con la config actual da 78.
  - En un worktree, el hook de usuario funciona y `run-mutation.sh` muta el worktree.
  - Con `HARNESS_GUARD=off claude` y con `.harness-guard-off`, el hook no bloquea y deja el registro.
- **Etapa 2:**
  - Con el umbral de memoria imposible en `machine.conf`, espera y sale con 75. El mismo umbral puesto en `harness.config.sh` se ignora.
  - Reteniendo 3 GB de RAM, bajan los workers.
  - `init.sh` durante una mutación espera 60 s, avisa "NO es verde", sale sin fallar y crea `progress/.suite-pendiente`.
- **Etapa 3:**
  - Un proceso que crece 200 MB/s se aborta con 75 a las 2 muestras, y no quedan huérfanos ni contenedores.
  - Una ráfaga de `dd` con `oflag=direct`, con el umbral de io bajado, aborta.
- **Etapa 4:**
  - 4 `docker run` de Postgres en opt-out: `inspect` muestra límites, label y `fsync=off`.
  - Nunca más de 2 vivos a la vez, y 0 restos al terminar.
- **Repetición controlada del incidente:** dos `run-mutation.sh` con gremlins más `go test -race`, grabando con `sar -dqr 5`.
  - Esperado: la segunda espera; iowait por debajo del 5%; disco por debajo del 30%; el swap no crece; el escritorio responde normal.
