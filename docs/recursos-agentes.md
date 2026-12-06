# Recursos de la máquina: reglas para los agentes

> Vigente desde 2026-12-04 (Fase 0 de `docs/plan-recursos-integrado.md`) y
> en la Fase 1: el turno global (`harness-heavy`) y el contrato `submit`/`wait`
> son la forma oficial de correr lo pesado. No es una regla transitoria.

## Por qué

El 2026-12-04 la máquina se colgó y hubo que apagarla a la fuerza. Dos subagentes lanzaron cada uno, con `nohup … &`, una mutación con tests de integración: unos 177 contenedores Postgres en 17 minutos. No lo hicieron por capricho: la mutación estaba deshabilitada con un `echo` en la config, una llamada a Bash dura como mucho 10 minutos y no había un camino del arnés para algo más largo. Estas reglas son ese camino.

## Reglas

1. **Lo pesado solo pasa por los wrappers:**
   - `tools/run-mutation.sh` para la mutación;
   - `tools/run-tests.sh` para la suite;
   - `./init.sh` para la verificación.

   Nunca llames al mutador directo (`gremlins`, `stryker`, `mutmut`, `go-mutesting`, `cargo mutants`, `pitest`, `mutate.py`).
2. **Nunca `nohup`, `&`, `setsid` ni scripts propios** (`run_gremlins.sh`, drivers en el scratchpad) para correr tests o mutación.
3. **Corridas largas: `submit`/`wait`.** Lo que entra en ~9 min va con el wrapper normal (`bash tools/run-mutation.sh <archivo>`): pide turno solo y espera hasta 240 s; si no hay turno, sale 75. Lo que no entra, va desacoplado:

   ```bash
   harness-heavy status                                                            # quién tiene el turno (antes de lanzar)
   harness-heavy submit --class mutation -- bash tools/run-mutation.sh <archivo>   # devuelve RUN=<id> state=queued
   harness-heavy wait <id> --max 540                                               # exit 99 = sigue: volvé a llamar a wait
   ```

   - `wait` espera hasta 9 min y, si la corrida terminó, imprime `[harness] RESULT=…`. Exit 99 = sigue corriendo → volvé a llamar a `wait`. **No uses `sleep` ni bucles.**
   - Suite larga: igual con `--class suite -- bash tools/run-tests.sh`.
   - `harness-heavy` y `bash <kit>/tools/heavy.sh` son lo mismo.
   - Si un archivo no entra aun así, corré menos a la vez (un archivo por corrida).
4. **Lo pesado va de a uno.** El lead nunca lanza dos subagentes de fase pesada (mutación, suite de integración) en paralelo. El subagente no lanza dos corridas pesadas a la vez.
5. **Mutación solo con pruebas unitarias.** Nunca agregues tags de integración (`-tags integracion`, `integration`, `e2e`) a una mutación, salvo que el proyecto tenga `HARNESS_MUTATION_ALLOW_INTEGRATION=1`.
6. **No amplíes la corrida por tu cuenta.** Si un scope angosto da sobrevivientes raros y querés correr la suite entera o la integración, **pedíselo al lead** en `next`. No lo hagas vos.
7. **Leé la última línea, no el log.** Los wrappers terminan con una línea `[harness] RESULT=…`, y el hook `Stop` deja su log en `progress/.init-last.log`. Abrí el log solo si `RESULT` no alcanza para decidir.
8. **Nunca crees `.harness-guard-off` ni pongas `HARNESS_GUARD=off`** al lanzar Claude, ni apagues protecciones (`HARNESS_MEM_MAX=off`, etc.). Apagar el hook de usuario es solo decisión del humano.
9. **Mirá el turno antes de algo pesado.** Corré `harness-heavy status` antes de lanzar una corrida pesada: muestra quién tiene el turno y quién espera.
10. **Postgres de test: el compartido, no uno propio.** Si el proyecto ya usa `testdb` (`HARNESS_TESTDB_ADMIN_URL` en el entorno), no levantes un `docker run postgres` ni un testcontainer: pedí una base con `harness-testdb exec -- <cmd>`. Si algo quedó colgado, `harness-testdb who <base>` dice de quién es y `harness-testdb gc` limpia solo lo muerto. No borres bases ajenas a mano.
11. **Si un helper de pruebas levanta un contenedor propio** (testcontainers, `docker run`), que lleve la etiqueta `harness.run=$HARNESS_HEAVY_RUN_ID` cuando esa variable exista: `harness-heavy` borra esos contenedores al terminar la corrida, aunque el test muera con `kill -9`. Y que su base de datos corra en tmpfs con la durabilidad apagada (Postgres: `fsync=off`, `synchronous_commit=off`, `full_page_writes=off`): es lo que más ahorra disco y tiempo. Ojo: con tmpfs, `docker stop` borra los datos; los tests que detienen y reanudan el servidor necesitan un contenedor en disco.

## Exit code → acción

| Exit | Significa | El subagente | El lead |
|---|---|---|---|
| 0 | Verde | Sigue | — |
| 1 / 3 | Sobrevivientes / evidencia truncada | `partial` (nunca PASS con 3) | Vuelve al `tdd_craftsman` o corre sin `--max` |
| 2 | La suite sin mutar está roja | `blocked` | Vuelve al `tdd_craftsman` |
| 64 | Uso inválido | Corrige la llamada; no la repite igual | — |
| 75 | No hubo turno o se abortó por recursos | Un solo reintento; si vuelve a dar 75, `blocked` con el motivo | Le avisa al humano; no reintenta en bucle |
| 78 | Mutación deshabilitada en la config | `blocked`; **no** llames al mutador directo | Decide el humano: habilitarla o eximir la feature |
| 99 | `wait`: la corrida sigue | Nada: volvé a llamar a `wait` | — |
| 124 | La herramienta cortó la llamada por tiempo (no debería pasar con submit/wait) | `partial`: qué corrió y qué falta (regla 3) | Parte la corrida o la posterga |
| 137 | El cgroup mató un proceso por memoria | Hallazgo (test o mutante patológico); no reintentes igual | Lo registra |
