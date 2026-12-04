# Plan: un Postgres de test compartido por máquina (`testdb`)

Estado: **decidido, listo para implementar** (decisiones del usuario: 2026-12-04, ver «Decisiones tomadas»). Complementa `docs/plan-recursos-maquina.md` y reemplaza parte de su Etapa 4 (ver la tabla de reemplazos).

> **Orden y alcance: ver `docs/plan-recursos-integrado.md` (2026-12-04, tarde).** Ese plan manda cuando difiere de este; la tabla «Qué cambia de los planes de origen» lista cada diferencia. Este documento queda como detalle de diseño.

**Máquina de referencia:** Ubuntu 26.04.1 LTS, Docker 29.10.1, systemd 259, 8 CPU, 15 GB de RAM y SSD SATA. En `localhost:5000` hay `postgres:{16,17,18}`.

**Producción usa Postgres 16 en todos los proyectos** (dato del usuario): el servidor de test por defecto es **`harness-pg16`**, y en la práctica es el único.

## Objetivo

- Que los tests **no levanten un contenedor Postgres nuevo por cada test**.
- Que todos los proyectos compartan la misma imagen y el mismo servidor, y que cada uno cree las bases o esquemas que necesite, con tablas temporales y rollback donde alcance.
- Que quede un **registro de quién creó o tocó cada objeto**, para que un agente no saque conclusiones equivocadas por datos que dejó otro test.

## Cómo levanta Postgres cada proyecto hoy (relevado)

| Proyecto | Cómo lo levanta hoy | Aislamiento |
|---|---|---|
| `web-artefactos` | `docker run -d --rm localhost:5000/postgres:17` en cada `TestMain` (2 paquetes), y `docker exec psql -U postgres` | Base por test (`t_<hex6>`, `ident_<hex4>`) creada como superusuario |
| `mcp-datos` y sus 7 copias (`pruebas/pgprueba/pgprueba.go`) | testcontainers-go 17, **un contenedor por función de test** (unas 20 llamadas a `Levantar`), con `fsync=off`. `TESTCONTAINERS_RYUK_DISABLED=true` en `harness.config.sh` deja huérfanos si el proceso muere | **Ya clona una plantilla** (`CREATE DATABASE … TEMPLATE`). Crea los roles globales `mcp_migra/app/lectura` |
| `hacienda` ×3 (`apps/api/src/pruebas/postgres-de-prueba.ts`) | testcontainers-node `postgres:16`, uno por archivo, con unas 88 referencias | Contenedor por archivo. **Detiene y pausa el servidor** en las pruebas de resiliencia |
| `entorno-ia-campaña/chat/backend` | Contenedor fijo `bunker-pg-test` (16-alpine, puerto 55435) | **Ya usa un esquema por test** (`search_path`) |
| `v2_citizens`, `protocolo-emergencia` | No levantan Postgres de test: usan dobles, SQLite y lectura de producción | No aplica: documentarlo para que nadie lo "arregle" |
| `kit-datos` `base_prueba.sh` | Contenedores `rb-*` con imágenes variadas | Necesita un cluster propio: queda como opt-out |

**Dos casos que no pueden usar el servidor compartido:**

- Los tests que crean o alteran roles globales con nombre fijo. Por ejemplo, `web-artefactos` corre `deploy/sql/crear-esquema-archivo.sql`, que hace `CREATE ROLE archivo_app … PASSWORD`.
- Los tests que detienen o pausan el servidor, como los de resiliencia de `hacienda`.

Los dos van a **opt-out explícito**, con un contenedor descartable.

## Diseño

Un contenedor `harness-pg<major>` (por defecto y en la práctica, `harness-pg16`), levantado **a demanda** y protegido con un lock. Cada uso pide un **lease**, que crea un **rol de lease** (`LOGIN CREATEDB`, sin `CREATEROLE`, miembro del rol del proyecto). Todo lo que ese rol crea queda a su nombre. Así:

- `who` atribuye cada objeto con exactitud;
- `gc` borra solo lo que pertenece a leases muertos.

## Etapa A — Núcleo `tools/testdb.py` + `tools/testdb.sh`

Solo biblioteca estándar de Python. Habla con Postgres por `docker exec -i harness-pgNN psql`, así que no necesita ningún driver.

**Comandos:**

- `up` / `down [--force]` / `status [--json]`
- `acquire [--pg 16] --mode db|schema [--template auto|none] [--worker N] [--purpose …] [--format env|json|dsn]` / `release <lease>`
- **`exec [--pg 16] [--env-map A=B] -- <cmd>`**: pide el lease, exporta las variables, corre el comando y libera. Es la integración más simple, porque varios proyectos no tienen que tocar código.
- `who <objeto>` / `log [--since] [--object] [--project] [--run]` / `gc [--dry-run] [--run R]`
- `template ensure|list|drop` / `role ensure`

**Qué exporta el lease:**

- `DATABASE_URL` y `PG*`.
- `HARNESS_TESTDB_ADMIN_URL`: el rol de lease conectado a la base de mantenimiento, para el código que crea sus propias bases.
- `HARNESS_TESTDB_CONTAINER`, `HARNESS_TESTDB_LEASE`.
- `HARNESS_TESTDB_PREFIX`: opcional, ver D8.
- `application_name=<proj>/<run>/<worker>`, para ver quién está conectado en `pg_stat_activity`.

**El servidor (D1: a demanda; D2: en RAM):**

- **Arranque:** a demanda, con `flock` en `$XDG_RUNTIME_DIR/harness-testdb/pg16.lock`. No hay unidad systemd.
- **Imagen y puerto:** `localhost:5000/postgres:16`, en `127.0.0.1:55416` (`PORT_BASE` + major).
- **Labels:** `harness.testdb=1`, más `major` y `epoch`.
- **Límites:** `--restart=no --memory 3g --memory-swap 3g --cpus 2 --shm-size 256m --pids-limit 1024`.
- **PGDATA en tmpfs** (`size=2g`, cuenta contra el `--memory`): en PG16 la ruta es `/var/lib/postgresql/data`. Si algún día se usa PG18, su ruta cambió a `/var/lib/postgresql/18/docker` y hay que montar `/var/lib/postgresql`.
- **Configuración:** `fsync=off synchronous_commit=off full_page_writes=off wal_level=minimal max_wal_senders=0 max_connections=300 shared_buffers=256MB work_mem=4MB jit=off log_statement=ddl log_line_prefix='%m [%p] %u@%d %a '`.
- **Healthcheck:** `pg_isready`.
- **Credenciales:** la clave del superusuario es aleatoria y vive en `~/.local/state/harness-kit/testdb/admin.pass` (0600). Solo la usa `testdb.py`.
- **Apagado:** se apaga solo después de 30 min sin leases vivos.
- **`down`:** se niega si hay leases vivos, salvo con `--force`.
- **Si el servidor se cae** (OOM, reinicio de Docker), cambia la **epoch**: los leases viejos quedan `perdido` y se registra `server_lost` en el log. Un agente que ve "la base desapareció" lo encuentra ahí.
- **Si el servidor no levanta (D3: fallar):** `acquire` y `exec` fallan con un mensaje claro y la salida de `testdb.sh status`. **No hay fallback automático** a un contenedor dedicado: el opt-out es siempre explícito.

**Lease:**

- Archivo `~/.local/state/harness-kit/testdb/leases/<id>.json`, con:
  - `pid` + `starttime`, para no confundir PIDs reciclados;
  - `run_id` de heavy_gate, epoch, proyecto, rama/HEAD y worker.
- **Está vivo** si se cumple alguna de estas condiciones:
  - el proceso existe con el mismo `starttime`;
  - el turno de heavy_gate de ese `run_id` sigue tomado;
  - el rol del lease tiene conexiones abiertas.
- TTL duro de 6 h.

**Identidad del proyecto que funciona en worktrees:**

- `slug` = basename + `sha1(git rev-parse --git-common-dir)[:6]`.
- `install.sh --machine` instala `~/.local/bin/harness-testdb`, junto con la instalación a nivel usuario de la decisión D8 del plan de recursos.
- Los adaptadores lo buscan en este orden:
  1. variables ya exportadas;
  2. `harness-testdb` en el `PATH`;
  3. `$HARNESS_KIT_DIR/tools/testdb.sh`;
  4. error claro.

## Etapa B — Aislamiento, roles y plantillas

**Roles (D5: sin `CREATEROLE`):**

- **Del proyecto:** `tp_<slug>` (NOLOGIN).
- **De lease:** `tl_<lease>` (`LOGIN CREATEDB NOCREATEROLE`, `CONNECTION LIMIT 20`, `IN ROLE tp_<slug>`), con `statement_timeout=300s` e `idle_in_transaction_session_timeout=900s` (D7).
- **Entre proyectos:** toda base nueva lleva `REVOKE CONNECT FROM PUBLIC` + `GRANT CONNECT TO tp_<slug>`, así que **un proyecto no puede conectarse a la base de otro**. Nadie fuera de `testdb` usa el superusuario.
- **Roles de aplicación con nombre fijo** (`mcp_app`, `archivo_app`): se declaran en `HARNESS_TESTDB_ROLES`. `testdb` los crea una sola vez, de forma idempotente, y registra qué proyecto los posee.
  - Si otro proyecto declara el mismo nombre, es un error, salvo que figure en `HARNESS_TESTDB_SHARED_ROLES` (caso de los clones de `mcp-datos`).
  - **Los tests que hacen `CREATE ROLE` o `ALTER ROLE` van a opt-out**, con un contenedor propio.

**Nombres** (máximo 63 bytes; se recorta el slug, nunca el `run`):

```
base:      t_<slug12>_<run6>_w<N>_<seq3>
plantilla: tpl_<slug12>_<hashmig12>_pg16
esquema:   s_<run6>_w<N>_<seq3>   (dentro de home_<slug12>)
```

**Atribución (D8: sin prefijo obligatorio).** Cada objeto se atribuye por su dueño (`pg_database.datdba` / `pg_namespace.nspowner`), que es exacto porque lo crea el rol del lease. Los adaptadores del kit aplican el prefijo solos cuando generan nombres. El código de un proyecto que nombra sus propias bases no está obligado a usarlo.

**Comentarios en cada objeto:** `COMMENT ON DATABASE/SCHEMA` con JSON `{lease, project, run_id, worker, pid, session, created, purpose}`. Así el cluster se describe a sí mismo aunque se pierdan los archivos de estado.

**Qué nivel usar en cada caso:**

| Nivel | Cuándo | Cuándo no |
|---|---|---|
| **Base por corrida o worker, clonada de la plantilla** (default) | Integración, migraciones, commits, varias conexiones, advisory locks, LISTEN/NOTIFY | — |
| Base por test | Tests que ensucian el estado global de la base. Sobre tmpfs cuesta decenas de milisegundos | — |
| Esquema por test o worker (`search_path`) | Código que no fija el esquema en el SQL (`entorno-ia`) | Código con esquema explícito, extensiones, objetos fuera del esquema |
| Transacción con rollback | Repositorios y consultas sobre una sola conexión; es lo más rápido | Código con commit propio, pools, concurrencia |
| Tablas `TEMP` | Datos de trabajo dentro de una sola sesión | Con pools: la tabla es invisible desde otra conexión |

**Mutación con N workers:** un lease por worker. El `CONNECTION LIMIT` acota el consumo.

**Extensiones:** `HARNESS_TESTDB_EXTENSIONS`. Las instala el superusuario en la plantilla y las bases clonadas las heredan. Postgis necesita otra imagen, así que la variante del servidor pasa a ser `harness-pg16-postgis`.

**Plantillas:**

- El hash sale del `sha256` de `HARNESS_TESTDB_TEMPLATE_INPUTS` (globs de migraciones), más extensiones, roles y major.
- Se construyen con `HARNESS_TESTDB_TEMPLATE_CMD`. Si está vacío, se usa base vacía y el test migra como hoy.
- **Pasos:**
  1. `flock`.
  2. Se construye en `tpl_…_building_<pid>`.
  3. `RENAME` atómico al nombre final, más `IS_TEMPLATE` y `ALLOW_CONNECTIONS false`.

  Nunca se clona una plantilla a medio hacer.
- **Invalidación:** si cambia una migración, cambia el hash y se crea otra plantilla. `gc` conserva las 2 últimas por proyecto.
- **En RAM las plantillas se pierden al reiniciar.** Se reconstruyen solas en el primer `acquire`; son segundos por proyecto.
- **Clonado:** `CREATE DATABASE … TEMPLATE … STRATEGY wal_log`. Medir también `file_copy`.

## Etapa C — Registro de auditoría y reglas para los agentes

- **Ubicación:** `~/.local/state/harness-kit/testdb/audit.jsonl`. Solo se agrega, con `O_APPEND` + `flock`; rota a los 10 MB y guarda 3. Queda en disco, así que sobrevive a los reinicios aunque el servidor esté en RAM.

  ```json
  {"ts":"2026-12-04T11:02:13Z","event":"acquire","server":"pg16","epoch":"…","object":"t_webartef_3fa2c1_r9k2m1_w0_007","kind":"database","lease":"r9k2m1-w0","project":"/home/…/web-artefactos","branch":"feat/p08","head":"213c4be","run_id":"r9k2m1","worker":0,"pid":41234,"session":"…","agent":"mutation_tester","purpose":"gremlins internal/almacen"}
  ```
- **Eventos:** `server_up/down/lost`, `template_build/hit/drop`, `role_ensure`, `acquire`, `release`, `create`, `drop`, `gc_drop`, `lease_lost`, `denied`.
- **DDL:** `log_statement=ddl`, que se lee con `testdb.sh log --pg`.
  - pgaudit no viene en la imagen oficial: queda descartado.
  - Un event trigger queda apagado por defecto: mete un esquema `_harness` que rompe tests como `TestMigrarEsIdempotenteYNoSaleDelSchema`.
- **`who <objeto>`** muestra:
  - dueño (lease → proyecto, run, worker, sesión);
  - si el lease está vivo o muerto;
  - conexiones activas;
  - eventos del log sobre ese objeto;
  - plantilla de origen.
- **Regla para los agentes** (en `CLAUDE.md`, `AGENTS.md`, `judge.md`, `tdd_craftsman.md` y `mutation_tester.md`, y en sus espejos opencode):

  > Si ves datos, bases o esquemas inesperados en una base de test, corré `testdb.sh who <objeto>` y `testdb.sh log --object <objeto>` **antes de sacar conclusiones**. Nunca toques objetos que no sean de tu lease. No uses el superusuario. Ante errores de conexión, mirá `testdb.sh status` (¿cambió la epoch?).
- **El `judge`** suma un chequeo: los tests de integración no dependen de estado global del cluster (roles, `ALTER SYSTEM`).
- **El hook `PreToolUse` del plan de recursos** avisa (no bloquea) ante un `docker run … postgres` directo.

## Etapa D — Limpieza y conexión con heavy_gate

- **`gc` borra solo** lo que cumple tres condiciones: el dueño es un rol de lease, el lease está muerto y no hay conexiones. En ese caso:
  1. `DROP DATABASE … WITH (FORCE)`;
  2. `DROP OWNED BY` en `home_<slug>`;
  3. `DROP ROLE`.

  Los leases de otra epoch se dan por muertos. **Nunca toca un lease vivo**; el `--dry-run` lo muestra.
- **Al terminar cada corrida** (también tras abort), `heavy_gate` llama a `testdb.sh gc --run $RUN_ID`.
- **Admisión y vigilante:** excluyen `harness.testdb` del conteo de contenedores de test, pero su memoria sigue contando en `MemAvailable`. El `reap` por label nunca toca `harness.testdb`.

## Qué reemplaza de la Etapa 4 del plan de recursos

| Pieza de la Etapa 4 | Con el servidor compartido |
|---|---|
| `HARNESS_DOCKER_PG_FAST` | **Reemplazado** para los proyectos migrados. Queda solo para opt-out |
| `HARNESS_DOCKER_PG_TMPFS` | **Eliminado**: pasa a `HARNESS_TESTDB_STORAGE` |
| `HARNESS_DOCKER_MAX_CONTAINERS` | **Simplificado**: con Postgres ya no hay un contenedor por test. Se conserva para opt-out y para mysql/oracle |
| `reap` por labels | **Simplificado**: lo cubre `testdb gc`. Queda para opt-out y excluye `harness.testdb` |
| Proxy de socket por testcontainers | **Descartado** (decisión D5 del plan de recursos) |
| Mutación sin `-tags integracion` | Se mantiene por defecto (D6) |
| Shim de Docker con `--memory`/`--cpus` | Se mantiene para el resto de contenedores |

## Etapa E — Adaptadores y migración (cambio mínimo por proyecto)

**Adaptadores** en `adapters/`, como plantillas para copiar, sin dependencias nuevas (`-mod=vendor` sin red):

- **Go:** `Adquirir() (Lease, liberar)` y `Dedicado()`.
- **Node:** `globalSetup` de vitest y `DATABASE_URL`/`search_path` para Sequelize.
- **Python:** fixture de sesión para el lease y fixture de función con transacción y rollback.

**Proyecto por proyecto:**

1. **`web-artefactos` (piloto):**
   - **Primero, pasar de 17 a 16:** correr la suite de integración contra `postgres:16`, porque producción usa 16. Revisar si las migraciones o el SQL usan algo exclusivo de 17, como `JSON_TABLE` o `MERGE … RETURNING`.
   - `HARNESS_TESTDB=on`, `HARNESS_INTEGRATION_CMD='… testdb.sh exec -- go test -count=1 -tags integracion ./...'`.
   - En los 2 `TestMain`: si existe `HARNESS_TESTDB_ADMIN_URL`, usarlo y saltear `levantarPostgres()`. `psqlEnContenedor` pasa a usar `$PGUSER`.
   - `identidad_escritura_integracion_test.go` queda en opt-out, porque crea roles globales.
2. **`entorno-ia-campaña`:** sin cambios de código. Basta con `testdb.sh exec --env-map APP_DATABASE_URL_TEST=DATABASE_URL -- pnpm vitest run …` y retirar `bunker-pg-test`. **Riesgo:** pasar de alpine (musl) a debian (glibc) puede cambiar el orden de `ORDER BY` sobre texto. Correr la suite antes de adoptarlo.
3. **`mcp-datos` y sus clones:**
   - **Pasar de 17 a 16**, con la misma revisión que en `web-artefactos`.
   - `pgprueba.Levantar` usa el servidor compartido si existe la variable; si no, testcontainers como hoy.
   - `HARNESS_TESTDB_ROLES` y `SHARED_ROLES` con `mcp_migra mcp_app mcp_lectura`.
   - `pruebas/contenedores/postgres_test.go`, que verifica las imágenes 17/18 del registro, es opt-out por naturaleza.
   - MySQL y Oracle no cambian.
4. **`hacienda` ×3 (último, es el cambio más grande):**
   - Ya usa 16.
   - `levantarPostgres()` usa el lease.
   - `detener`, `reanudar`, `pausar` y `despausar` exigen `levantarPostgresDedicado()`.

## Etapa F — Tests del kit y despliegue

**Tests:**

- `tools/tests/test_testdb.py`, unitarios con un docker falso:
  - nombres (63 bytes, determinismo);
  - hash de plantilla;
  - vida del lease (pid + `starttime`, epoch, `run_id`);
  - que `gc` nunca elija algo vivo;
  - JSONL y rotación;
  - `env-map`;
  - que el servidor caído hace fallar `acquire`, sin fallback;
  - que el rol de lease no tiene `CREATEROLE`.
- `tools/tests/test_testdb_docker.py`, de integración, solo con `HARNESS_KIT_DOCKER_TESTS=1`. Contenedor `harness-pg16-kittest` en otro puerto. Verifica:
  - un proyecto no puede conectarse a la base de otro;
  - la atribución en `who` sin prefijo;
  - `kill -9` del dueño seguido de `gc` limpia, sin tocar un lease vivo en paralelo;
  - dos `acquire` simultáneos construyen la plantilla una sola vez;
  - una migración cambiada genera otra plantilla;
  - `docker restart` produce `server_lost`;
  - un `CREATE ROLE` con el rol de lease da `permission denied`.

**Despliegue:**

1. `KIT_MACHINERY` y `chmod` incluyen `testdb.py`, `testdb.sh`, `adapters/**` y `docs/testdb.md`.
2. `install.sh --machine` instala `~/.local/bin/harness-testdb`.
3. Como `HARNESS_TESTDB=off` es el default, `update-all.sh` reparte la herramienta **sin cambiar ningún comportamiento**.
4. Orden de adopción: piloto `web-artefactos` (pasando a 16) con medición → `entorno-ia` → `mcp-datos` (pasando a 16) → `hacienda`.

## Knobs

**De máquina** (`~/.config/harness-kit/machine.conf`; los defaults viven en `testdb.py`):

| Knob | Default |
|---|---|
| `HARNESS_TESTDB_IMAGE_PREFIX` | `localhost:5000/postgres` |
| `HARNESS_TESTDB_PORT_BASE` | 55400 (puerto = base + major → 55416) |
| `HARNESS_TESTDB_STORAGE` / `HARNESS_TESTDB_TMPFS_SIZE` | `tmpfs` / `2g` |
| `HARNESS_TESTDB_MEM` / `HARNESS_TESTDB_CPUS` | `3g` / 2 |
| `HARNESS_TESTDB_MAX_CONNECTIONS` / `HARNESS_TESTDB_SHARED_BUFFERS` | 300 / 256MB |
| `HARNESS_TESTDB_IDLE_STOP` / `HARNESS_TESTDB_LEASE_TTL` | 1800 / 21600 s |
| `HARNESS_TESTDB_TEMPLATE_KEEP` / `HARNESS_TESTDB_CLONE_STRATEGY` | 2 / `wal_log` |
| `HARNESS_TESTDB_STATE_DIR` / `HARNESS_TESTDB_LOG_MAX` | `~/.local/state/harness-kit/testdb` / 10M |
| `HARNESS_TESTDB_DDL_LOG` | `statement` (`event` \| `off`) |

**De proyecto** (`harness.config.sh`):

| Knob | Default |
|---|---|
| `HARNESS_TESTDB` | `off` |
| `HARNESS_TESTDB_PG` | **16** |
| `HARNESS_TESTDB_MODE` | `db` |
| `HARNESS_TESTDB_TEMPLATE_INPUTS` / `HARNESS_TESTDB_TEMPLATE_CMD` | vacío |
| `HARNESS_TESTDB_ROLES` / `HARNESS_TESTDB_SHARED_ROLES` / `HARNESS_TESTDB_EXTENSIONS` / `HARNESS_TESTDB_ENV_MAP` | vacío |
| `HARNESS_TESTDB_LEASE_CONN_LIMIT` | 20 |
| `HARNESS_TESTDB_STATEMENT_TIMEOUT` / `HARNESS_TESTDB_IDLE_TX_TIMEOUT` | 300s / 900s |

Quedaron afuera por las decisiones: `HARNESS_TESTDB_FALLBACK` (D3: no hay fallback) y `HARNESS_TESTDB_CREATEROLE` (D5: nunca).

## Decisiones tomadas (usuario, 2026-12-04)

| | Decisión | Qué implica en el plan |
|---|---|---|
| D1 | **A demanda** | Arranque con `flock` dentro de `acquire`/`exec`; apagado a los 30 min sin uso; sin unidad systemd |
| D2 | **En RAM** (tmpfs) | Cero escritura a disco de Postgres; las plantillas se reconstruyen tras reiniciar; el log de auditoría queda en disco |
| D3 | **Fallar** si el servidor no levanta | Sin fallback automático; el opt-out es siempre explícito |
| D4 | **La misma versión que producción: 16 en todos** | Un solo servidor `harness-pg16`; `web-artefactos` y `mcp-datos` pasan de 17 a 16 (verificarlo en el piloto) |
| D5 | **Sin `CREATEROLE`** | Roles fijos declarados en la config; los tests que crean o alteran roles van a opt-out |
| D6 | **Solo unitarias** en la mutación por defecto | `ALLOW_INTEGRATION=1` se habilita por proyecto solo si su integración corre con Postgres en RAM (tmpfs + fsync=off) y tarda < ~10 s por paquete. **Decidido 2026-12-04** con la medición del piloto (R3.2/R3.3) |
| D7 | Sigue a P1-D2 (abortar, sin pausas) | `idle_in_transaction` en 900 s, independiente del vigilante |
| D8 | **Sin prefijo obligatorio** | Atribución por dueño (`datdba`/`nspowner`); los adaptadores ponen el prefijo cuando generan nombres |

## Riesgos

- **Cambio de 17 a 16 en `web-artefactos` y `mcp-datos`:** si usan algo exclusivo de 17, hay que ajustar los tests o las migraciones. Igualmente es lo correcto: producción es 16, así que esos usos ya serían un bug latente. Se verifica primero en el piloto.
- **Estado global del cluster** (roles y sus atributos, `ALTER SYSTEM`, slots de replicación): se mitiga con roles declarados, sin `CREATEROLE`, sin superusuario y con opt-out. Secuencias, extensiones, advisory locks y NOTIFY son por base: no se filtran en el modo `db`, sí en el modo `schema`.
- **Punto único de falla:** un OOM de un backend reinicia las conexiones de todos los proyectos. Mitigaciones:
  - `--memory`, `work_mem` bajo, `CONNECTION LIMIT` y `statement_timeout`;
  - recreación automática;
  - epoch + `server_lost`, para que nadie interprete la caída como un bug propio.

  Con D3, si no levanta, los tests fallan de forma visible en vez de volver al patrón del incidente.
- **RAM:** el servidor (hasta 3 GB, tmpfs incluido) queda fuera del cgroup de heavy_gate. Para la admisión cuenta como carga fija. Un proyecto con muchos datos podría llenar los 2 GB del tmpfs: en ese caso, `HARNESS_TESTDB_STORAGE=disk` para ese servidor.
- **Collation:** alpine y debian ordenan texto distinto (afecta a `entorno-ia`).

## Verificación

**Por etapa:**

- **A:**
  - Dos repos corren `testdb.sh exec -- psql -c 'select current_user, current_database(), version()'`. Resultado esperado: el mismo contenedor `harness-pg16`, roles distintos, `who` correcto y 4 eventos en el log.
  - `docker restart harness-pg16` con un lease abierto hace que `status` y `log` muestren `server_lost`.
  - Con Docker parado, `acquire` falla con un mensaje claro y no crea ningún contenedor dedicado.
- **B:**
  - El proyecto A intenta conectarse a la base del proyecto B y recibe `permission denied`.
  - `CREATE ROLE` con el rol de lease da `permission denied`.
  - Una migración cambiada genera otra plantilla.
  - Dos `acquire` simultáneos producen un solo `template_build`.
- **C y D:** `kill -9` de un `go test` en medio de la corrida. `gc --dry-run` lista solo esas bases, y un lease vivo en paralelo queda intacto.

**Medición antes y después** (`web-artefactos`, máquina en reposo, 3 repeticiones, mediana):

- **Bytes escritos:** delta del campo 7 de `/sys/block/sda/stat` × 512, más `docker stats` (BlockIO).
- **Contenedores creados:** `docker events --filter event=create --since T0 --until T1 | wc -l`.
- **Tiempo:** de pared de `go test -count=1 -tags integracion ./internal/almacen/ ./cmd/archivo/`.
- **Mutación:** `gremlins-runner` con `ALLOW_INTEGRATION=1` sobre un paquete chico. Es solo la medición que decide D6.
- **Referencias del incidente:** 130–670 MB escritos por contenedor y unos 177 contenedores en 17 minutos. Esperado:
  - escrituras a disco de Postgres ≈ 0;
  - 0 o 1 contenedor por sesión;
  - menos tiempo por paquete.

  Grabar `iostat -dxk 5` y `sar -d` durante ambas corridas.
