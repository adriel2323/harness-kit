# Plan — Mutación medida solo con pruebas unitarias del módulo puro

> Origen: medición real en el proyecto `hacienda` (Sistema de Compras, NestJS + React,
> Vitest 5 + Testcontainers + Stryker 10), feature 9 `agrupacion`, el 22/10/2026.
> Estado: **aplicado a mano en ese proyecto; propuesta para el kit**. Nada del kit
> cambió todavía.

## El problema

En proyectos con pruebas de integración pesadas (Postgres por Testcontainers en
cada archivo), la mutación con Stryker se volvió el cuello de botella del flujo:

| Corrida | Dry run | Mutantes | Duración |
|---|---|---|---|
| F7 (suite completa) | 1728 pruebas en 8 min 23 s | 568 | ≈ 1 h |
| F8 (suite completa) | 1926 pruebas en **17 min 30 s**; con el timeout de 20 min la corrida abortó | 152 | ≈ 45 min |
| F9 (suite completa) | 2239 pruebas en **24 min 44 s** | 599 | 35 % en 2 h 21 min; se estimaban 4 h más y se detuvo |
| **F9 (solo unitarias)** | **855 pruebas en 6 s** | 599 | **2 min 7 s**, score 98,66 % |

La suite crece con cada feature, y el dry run de Stryker (que corre **toda** la
suite con cobertura `perTest`) crece con ella. Además, cada mutante cubierto por
una prueba de integración paga el arranque de Postgres y las esperas de esa prueba.
Por último, la máquina compartida (8 núcleos, 7 GB) se satura y aparecen fallos
por carga.

## El cambio

1. Un config de Vitest **exclusivo de la mutación** que solo incluye las pruebas
   unitarias de los módulos puros:

   ```ts
   // vitest.mutacion.config.ts
   import { defineConfig } from "vitest/config";

   // Solo para Stryker: muta `*.reglas.ts` (lógica pura) y lo mide con sus pruebas unitarias.
   // Deja afuera las pruebas de integración, que levantan Postgres y hacen la corrida de horas.
   const soloReglas = ["src/**/*.reglas.test.ts"];

   export default defineConfig({
     test: {
       projects: [
         { extends: "./apps/api/vitest.config.ts", root: "./apps/api", test: { include: soloReglas } },
         { extends: "./apps/web/vitest.config.ts", root: "./apps/web", test: { include: soloReglas } },
         { extends: "./packages/db/vitest.config.ts", root: "./packages/db", test: { include: soloReglas } },
       ],
     },
   });
   ```

   `extends` hereda de cada proyecto los plugins (swc), los alias y el entorno.
   Solo se pisa `include`.

2. Stryker apunta a ese config:

   ```js
   // stryker.config.mjs
   vitest: { configFile: "vitest.mutacion.config.ts", related: false },
   ```

3. La suite completa **no cambia**: `init.sh`, el hook `Stop` y el judge siguen
   corriendo las 2239 pruebas. Lo único que cambia es con qué pruebas se mide la
   mutación.

Para verificar qué toma el config, sin correr nada pesado:
`vitest list --config vitest.mutacion.config.ts --filesOnly`. En `hacienda` dio
35 archivos `*.reglas.test.ts`, ninguno de integración.

## Por qué funciona (y por qué no rebaja la exigencia)

- **Qué se muta ya está acotado a lógica pura.** La convención del proyecto
  (`docs/conventions.md`) exige que la lógica de dominio viva en `*.reglas.ts`,
  sin I/O, y el umbral de mutación aplica solo a esos archivos. Un módulo puro se
  puede probar completo con pruebas unitarias: no hay nada que solo una prueba de
  integración pueda observar.
- **El dry run deja de pagar Docker.** Stryker necesita el dry run para saber qué
  prueba cubre qué mutante (`perTest`). Con solo unitarias, ese mapa se arma en
  segundos.
- **Cada mutante corre solo pruebas en memoria.** No hay contenedores, esperas de
  bloqueo ni timeouts por carga. Así desaparece además un riesgo de **score
  inflado**: un mutante que se corta por tiempo bajo carga cuenta como muerto sin
  haber sido detectado.
- **Mide con más rigor, no con menos.** Si un mutante de `*.reglas.ts` solo lo
  mataba una prueba de integración, la regla no tenía prueba propia: el
  comportamiento estaba cubierto de rebote. Ahora sobrevive y aparece como hueco,
  que es lo que el gate de mutación tiene que mostrar. Las garantías de
  integración (SQL, transacciones, concurrencia, anti-CSRF) las siguen dando la
  suite completa y el judge con mutaciones manuales.
- **Evidencia en `hacienda`.** Los sobrevivientes de `estado.reglas.ts` en F9
  (solo unitarias) son exactamente los mismos que en F7 (suite completa). La
  corrida lenta de F9 llevaba 1 sobreviviente a los 170 mutantes, y la rápida
  terminó con un único sobreviviente nuevo, una guarda de invariante equivalente.

## Cuándo NO aplicarlo

- Si se mutan módulos **con I/O** (repositorios, servicios, controladores): ahí la
  prueba que mata al mutante es justamente la de integración. En ese caso el
  config de mutación tiene que incluirlas, o usar un config aparte por módulo (ver
  «Varios configs: `--config`» en `mutation-testing.md`).
- Si el proyecto no separa la lógica pura en archivos propios: el patrón
  `*.reglas.test.ts` no tiene qué seleccionar.
- Si un archivo puro se prueba solo indirectamente (por ejemplo, reglas de
  pantalla cubiertas por la prueba del componente): esos mutantes van a aparecer
  como `NoCoverage`. Es correcto marcarlos, pero conviene saberlo antes de leer
  el score.

## Cómo llevarlo al harness

### 1. Config (`harness.config.sh`)

Agregar una variable que describa el **selector de pruebas para la mutación**,
análoga a `HARNESS_MUTATION_TEST_CMD` (que ya existe para Python con `-x`):

```bash
# HARNESS_MUTATION_TEST_GLOB: pruebas con las que se mide la mutación.
# Vacío = la suite completa (comportamiento actual). Con módulos puros
# separados por convención, apuntar a sus pruebas unitarias.
HARNESS_MUTATION_TEST_GLOB=""          # p. ej. "src/**/*.reglas.test.ts"
```

- **JS/TS + Vitest:** `harness_bootstrap` genera `vitest.mutacion.config.ts`
  (plantilla de arriba, con un `projects` por cada workspace detectado) y escribe
  `vitest.configFile` en el config de Stryker.
- **JS/TS + Jest:** el equivalente es `jest: { config: { testMatch: [...] } }` en
  Stryker.
- **Python:** `HARNESS_MUTATION_TEST_CMD="pytest -x -m 'not integration' {scope}"`
  o `pytest -x tests/unit`. No hace falta un archivo nuevo.

### 2. `harness_bootstrap`

- Detectar si `docs/conventions.md` define módulos puros (`*.reglas.*`,
  `domain/`, `core/`).
- Si los define y la suite tiene pruebas de integración (Testcontainers, docker,
  marcadores `integration`), proponer el config de mutación y registrarlo en
  `docs/mutation-testing.md` del proyecto.
- Verificar la selección con `vitest list --config … --filesOnly` y guardar el
  conteo en el reporte de bootstrap.

### 3. `docs/mutation-testing.md` (kit)

Agregar una sección «Medir con las pruebas unitarias del módulo puro», con la
tabla de tiempos, el razonamiento de arriba y la lista de «Cuándo NO
aplicarlo». Referenciarla desde «Tres cosas que muerden al configurarlo», porque
evita la mordida 2 (los handles abiertos inflan el score) y alivia la 3
(concurrencia).

### 4. `mutation_tester` (agente)

- En el reporte, declarar con qué selector de pruebas se midió (glob o config) y
  el tiempo del dry run.
- Clasificar los `NoCoverage` de archivos puros como «falta la prueba unitaria»,
  no como equivalentes.
- Si el dry run supera unos minutos con el selector activo, avisar: algo pesado
  se coló en la selección.

### 5. `conventions.md` (plantilla)

Hacer explícita la regla que hace válido el cambio: **cada `*.reglas.ts` tiene
su `*.reglas.test.ts`**. Sin esa regla, el selector deja mutantes sin cobertura.

### 6. Complementos (opcionales, independientes)

- **Concurrencia:** sin Docker en la mutación, `concurrency` puede subir de 1 a
  `cpus/2`. En `hacienda` sigue en 1 y ya tarda 2 minutos.
- **`dryRunTimeoutMinutes`:** con el selector, vuelve a ser irrelevante. En
  `hacienda` había subido de 20 a 40 por la suite completa.
- **Modo incremental de Stryker** (`--incremental`): reutiliza resultados entre
  corridas. Sirve para rondas de corrección sobre la misma feature.

## Validación al implementarlo en el kit

1. En un proyecto de ejemplo con integración pesada, correr la mutación de una
   feature con la suite completa y con el selector, y comparar score,
   sobrevivientes y tiempo.
2. Aceptar el cambio si los sobrevivientes con el selector incluyen a todos los
   de la suite completa. Los nuevos tienen que ser huecos reales de prueba
   unitaria o equivalentes documentados.
3. Confirmar que `init.sh` sigue corriendo la suite completa y que el hook
   `Stop` no cambió.
