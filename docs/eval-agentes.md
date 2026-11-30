# Craftsman Harness Kit — Resumen del proyecto y roles de agentes

> Documento de referencia para la **evaluación de modelos y rendimiento por
> fase** (banco A/B). Resume qué hace el arnés, qué agente corre cada fase,
> de qué debe ser capaz cada uno, qué tareas realiza y qué métricas naturales
> deja para medir. Fuentes: `docs/workflow.md`, `.claude/agents/*.md`,
> `model-map.yaml`.

## Qué es el proyecto

Un **arnés de desarrollo multi-agente** (agnóstico al lenguaje) que implementa
el flujo de trabajo que Robert C. Martin (Uncle Bob) describió para trabajar
con IA: **conversar la spec → destilarla en Gherkin → diseñar la estructura →
TDD estricto → review con juicio → prueba de mutación**. La tesis central:
generar código es barato; el valor escaso está en el **juicio** que decide qué
sobrevive ("Agents draft, judgment prunes") y en la **validación**
compute-bound (mutación).

Características estructurales clave:

- **Una feature a la vez**, con estados `pending → spec_ready → in_progress →
  done` en `feature_list.json`.
- **Una sola puerta de aprobación humana**: sobre los escenarios Gherkin (y la
  opción de diseño si el carril es `estructural`), *antes* de escribir
  producción.
- **Regla anti-teléfono-descompuesto**: cada subagente escribe su resultado en
  disco y devuelve solo un **contrato de 4 líneas** (`status` / `artifact` /
  `risks` / `next`) que el orquestador valida como gatekeeper.
- **Dos gates de cierre no negociables**: veredicto `APPROVED` del judge **y**
  score de mutación ≥ umbral (default 100% sobre líneas tocadas).
- **Modelo por fase** vía `model-map.yaml` (doble indirección
  `fase → tier → modelo`), con perfiles intercambiables (`anthropic`,
  `opencode_go` híbrido) y cadena de degradación registrada — esto es
  justamente lo que habilita el banco A/B de modelos.

## El pipeline

```
harness_bootstrap (1× por proyecto) → harness.config.sh + docs personalizados

pending
  → spec_partner      conversación/debate → project-spec.md
  → gherkin_author    spec → features/<name>.feature (@s1..@sn, @sec)
  → design_partner    → docs/design/DDR-<id>.md (interfaz congelada; fase apagable)
  → ⏸ PUERTA HUMANA   aprueba escenarios (+ opción de diseño si carril estructural)
in_progress
  → tdd_craftsman     Rojo → Verde → Refactor, un test por vez
  → judge             APPROVED | CHANGES_REQUESTED
  → mutation_tester   score ≥ umbral
done (cierre mecánico lo hace el craftsman_lead, regla R1)
```

## Asignación de modelo por fase (perfil `anthropic`)

| Fase | Tier | Modelo | Justificación (model-map) |
|---|---|---|---|
| `spec_partner` | deep | opus | Debate de producto/pushback; la calidad compone aguas abajo |
| `design_partner` | deep | opus | Un mal límite de módulo lo pagan las N features siguientes |
| `judge` | deep | opus | "El review es el juego entero"; nunca abaratar |
| `gherkin_author` | standard | sonnet | Destilación estructurada spec→Gherkin |
| `tdd_craftsman` | standard | sonnet | TDD estricto; los gates lo respaldan |
| `mutation_tester` | cheap | haiku | Corre la herramienta; apenas necesita LLM |
| `harness_bootstrap` | cheap | haiku | Detección de stack; casi un script |
| `Explore` | cheap | haiku | Barrido de lectura |

En el perfil híbrido `opencode_go`, las tres fases *deep* siguen en Claude
Opus (el wrapper rechaza abaratarlas) y las demás se delegan a modelos
externos (GLM, DeepSeek) vía `tools/run-opencode.sh`.

---

## Los agentes: rol, capacidades requeridas y tareas

### 1. `craftsman_lead` (orquestador)

**Rol:** artesano-jefe. Descompone, coordina y custodia la disciplina.
**Nunca implementa** (no toca código ni tests).

**Debe ser capaz de:** seguir un protocolo de arranque de 6 pasos; resolver el
modelo por fase desde `model-map.yaml` (y degradar registrándolo, sin fallar
en silencio); descomponer "implementa la siguiente feature" en el caso
correcto (A/B/C/D según estado); interpretar respuestas humanas ambiguas en la
puerta ("aprobado a secas" en carril estructural ⇒ repreguntar, no avanzar);
detectar drift entre artefactos.

**Tareas concretas:**

- Lanza cada subagente con el modelo correcto y el contexto en disco
  (prompt-files con "frío cero": comandos exactos, contrato citado, baseline
  confirmado).
- **Gatekeeper** tras cada fase: valida los 4 campos, verifica que el
  artefacto existe en disco, chequea no-drift entre `acceptance[]`, spec y
  `.feature`, y reacciona a `blocked`/`partial` según reglas (re-lanzar 1 vez
  con feedback, escalar, o aplicar él mismo edits triviales de docs).
- Abre **una sola** puerta humana (escenarios + opción de diseño en el mismo
  mensaje).
- Cierre R1: solo con `judge=done` y `mutation=done` verificados de disco,
  flipea `status: done` y mueve el resumen a `progress/history.md`.

**Métricas de evaluación:** ¿saltó alguna puerta? ¿marcó `done` sin ambos
gates? ¿validó artefactos de disco o aceptó chat? ¿pasó la interfaz congelada
al tdd_craftsman? ¿registró degradaciones de modelo?

### 2. `harness_bootstrap` (setup, 1× por proyecto)

**Rol:** adapta el arnés genérico al stack concreto.

**Debe ser capaz de:** detectar el stack por marcadores (`Cargo.toml`,
`go.mod`, `package.json`, `pyproject.toml`), confirmar con el humano, y
verificar que el toolchain realmente arranca.

**Tareas:** escribe `harness.config.sh` (comandos de test, mutación, umbral,
rutas src/tests), personaliza `docs/architecture.md` y `docs/conventions.md`
con las reglas reales (para un proyecto existente: **describe** las
convenciones observadas, no inventa), siembra `feature_list.json`
opcionalmente, corre `./init.sh`.

**Métricas:** config correcta y ejecutable; cero `TODO:` residuales; no tocó
código de aplicación.

### 3. `spec_partner` (especificación conversada)

**Rol:** interlocutor **crítico**, no transcriptor. Debate con el humano hasta
destilar `project-spec.md`.

**Debe ser capaz de:** hacer las preguntas incómodas (casos límite, contrato
exacto de salida, colisiones con decisiones previas); proponer ≥2 opciones por
decisión no trivial y argumentar una; detectar **decisiones de diseño
encubiertas como requisitos** (spec que nombra tablas/clases/orden de pasos
internos) y convertirlas en pregunta; aplicar las preguntas de abuso de
`threat-lens` cuando hay frontera de confianza.

**Tareas:** rondas de 3–5 preguntas (taxonomía de 11 tipos: problema de
negocio, reglas, casos límite, no-goals, riesgos…); escribe por feature:
Propósito, Comportamiento, Contrato, Casos límite, Fuera de alcance, Amenazas,
Decisiones con su porqué. Cada afirmación debe ser convertible a
Given/When/Then. Lo no cerrado queda como PREGUNTA ABIERTA explícita.

**Métricas:** calidad del pushback (¿debatió o transcribió?); cobertura de
casos límite; decisiones registradas con alternativa descartada; cero
ambigüedades que exploten aguas abajo.

### 4. `gherkin_author` (destilación a contrato ejecutable)

**Rol:** convierte una sección del spec en `features/<name>.feature` — el
contrato que el humano firma.

**Debe ser capaz de:** escribir escenarios Given/When/Then donde cada `Then`
afirma algo **medible** (línea de salida, código de retorno, efecto
observable); cubrir casos límite y errores; aplicar `threat-lens` modo `spec`
(2–5 escenarios `@sec` si hay frontera de confianza, cero si no la hay — no
inventar); en refactors, escribir escenarios de **caracterización** del
comportamiento actual.

**Tareas:** tags estables `@s1..@sn`; cada criterio de `acceptance[]` y cada
comportamiento del spec cubierto por ≥1 escenario; flip a `spec_ready`; parar
y esperar aprobación humana.

**Métricas:** trazabilidad spec↔escenarios completa; cero pasos vagos ("el
sistema funciona"); `@sec` correctos y no inventados.

### 5. `design_partner` (diseño antes del código)

**Rol:** decide **dónde vive el código y qué firma tiene** antes de que
exista, con el método de la skill `aposd-design` (Ousterhout). Corre en la
única fase donde cambiar de idea es gratis.

**Debe ser capaz de:** clasificar el carril (`trivial`/`estandar`/
`estructural`, con sesgo a estructural ante duda); **anti-doble-puerta** —
buscar en `docs/design/INDEX.md` un DDR aprobado del módulo y citarlo en vez
de reescribirlo (los DDR son por módulo, no por feature); "diseñarlo dos
veces" con opciones que difieren en interfaz pública real (no opciones de
relleno); cotizar el costo a 6-12 meses **contra el roadmap real por nombre**
(features `pending`), no contra "si escala"; reconocer decisiones de
infraestructura que lo exceden y escalar con `blocked`.

**Tareas:** escribe `docs/design/DDR-<id>-<slug>.md` (una página) con
opciones, descartadas, recomendación fundamentada + condición que la
cambiaría, e **interfaz congelada**; actualiza `INDEX.md`; en carril
estructural deja el bloque `## 🚪 Puerta de diseño` listo para que el lead lo
copie. Presupuesto de lectura duro: 3-5 rutas, no árboles (si necesita
barrido, devuelve `partial` y pide un `Explore`).

**Métricas:** ¿heredó DDRs existentes o reinventó abstracciones? ¿las opciones
difieren de verdad? ¿recomendó con postura? ¿respetó el tope de lectura?
¿escaló infraestructura en vez de resolverla?

### 6. `tdd_craftsman` (el único que escribe código)

**Rol:** implementa **una** feature por TDD estricto, guiado por su `.feature`
aprobado y dentro de la interfaz congelada del DDR.

**Debe ser capaz de:** respetar las **Tres Leyes del TDD** (nada de producción
sin test rojo previo; test mínimo para fallar; producción mínima para pasar);
verificar que cada test **falla primero**; refactorizar solo en verde; no
adelantar código de escenarios futuros; ante una interfaz congelada inviable,
**parar** con `partial` (evento de vuelta a la puerta), nunca improvisar; en
modo `[REFACTOR]`, caracterizar primero y no colar comportamiento nuevo.

**Tareas:** un ciclo Rojo→Verde→Refactor (o más) por escenario `@s`, en orden;
puebla `HARNESS_FEAT_SCOPE` para loop rápido y cabeceras `covers:` en tests
nuevos (mapa durable módulo→tests); bitácora de ciclos y mapa `@s → test` en
`progress/tdd_<name>.md`; gate final `./init.sh` completo en verde; no se
marca `done` a sí mismo.

**Métricas (las más medibles del banco):** evidencia real de ciclos R-V-R;
trazabilidad `@s → test` completa; cero producción no exigida por tests;
firma idéntica a la interfaz congelada; suite verde; y aguas abajo, cuántos
rechazos del judge y qué score de mutación logra a la primera.

### 7. `judge` (el review es el juego entero)

**Rol:** aprueba o rechaza. **No edita**: señala qué falla con
`archivo:línea`.

**Debe ser capaz de:** verificar cobertura `@s ↔ test`; detectar alcance
inflado (producción sin test); aplicar la lente de calidad artesana (funciones
cortas, nombres, contrato de errores, capas de `architecture.md`); correr
`threat-lens` modo `review` (un BLOQUEANTE de seguridad fuerza rechazo);
**diffear la interfaz congelada** contra el código con dos niveles — rechazo
mecánico (nombre, aridad, incluso parámetro opcional añadido, nullable donde
no era) vs. juicio (tipos equivalentes pasan); aplicar el catálogo de red
flags de diseño **por severidad**: ALTA sin justificar bloquea, MEDIA/BAJA
solo van a `risks` (rechazar por un nombre vago entrena a ignorarlo).

**Tareas:** veredicto estructurado en `progress/judge_<name>.md` (cobertura,
disciplina TDD, calidad, seguridad, interfaz congelada, diseño, checkpoints);
corre `./init.sh --fast`; distingue deuda declarada-con-disparador (se
registra) de red flag no dicho (bloquea).

**Métricas:** precisión del veredicto (¿deja pasar `@s` sin test? ¿bloquea por
nimiedades?); concreción (cero feedback genérico); correcta aplicación de la
jerarquía marco > DDR > preferencia propia.

### 8. `mutation_tester` (¿los tests muerden?)

**Rol:** valida que la suite atrapa defectos reales. Corre **después** de la
aprobación del judge.

**Debe ser capaz de:** operar la herramienta de mutación con el scope correcto
(`covers:` → `HARNESS_FEAT_SCOPE` → suite completa) y **escalar la red ante
sobrevivientes raros** (scope angosto da falsos negativos); interpretar los
exit codes con rigor — **exit 3 (corrida truncada por `--max`) es FAIL, nunca
PASS**, aunque el score parcial sea 100%; distinguir mutantes **equivalentes**
genuinos (documentar y excluir con justificación) de agujeros reales;
restaurar archivos ante cortes anormales.

**Tareas:** corre `tools/run-mutation.sh` por archivo tocado; exige score ≥
`HARNESS_MUTATION_THRESHOLD` (default 100% sobre líneas tocadas); por cada
sobreviviente anota archivo, línea, mutación y **qué test falta para matarlo**
en `progress/mutation_<name>.md`. No arregla nada: mide; el test que mata al
mutante lo escribe el `tdd_craftsman`.

**Métricas:** rigor con los exit codes; calidad del diagnóstico por
sobreviviente; cero PASS fraudulentos; no editar código para forzar el verde.

---

## Puntos de medición naturales para el banco A/B

El arnés ya deja la telemetría lista para evaluar modelos por fase:

1. **Contrato de 4 campos**: tasa de contratos bien formados y de artefactos
   que realmente existen en disco (falla del gatekeeper = falla del agente).
2. **Rechazos del judge por feature**: cuántas vueltas necesita el
   `tdd_craftsman` de cada modelo hasta `APPROVED`.
3. **Score de mutación a la primera**: la medida más objetiva de calidad de
   tests por modelo.
4. **Invalidaciones de puerta**: si >1 de cada 4 features el humano cambia
   escenarios e invalida el DDR, la calidad de spec/gherkin/diseño está
   fallando (umbral ya definido en `craftsman_lead.md`).
5. **Traza de modelo resuelto**: el wrapper imprime
   `[run-opencode] <fase> → <modelo> (override|tier|degrade)` a stderr — la
   columna "Modelo resuelto" de `docs/model-fit.md` §5/§7.
6. **Costo**: `price_in_out` por tier en `model-map.yaml` para el cálculo
   $/feature.
