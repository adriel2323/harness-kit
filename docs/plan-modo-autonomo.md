# Plan · Modo autónomo con auditoría posterior

> Origen: proyecto Sistema de Compras de Hacienda (MSN), 19/10/2026. El
> responsable autorizó correr 15 features sin puerta humana, con las
> decisiones registradas para auditar después. Se implementó **a mano** en ese
> proyecto (`~/munisn/hacienda/harness-kit/docs/modo-autonomo.md` + notas al
> tope de tres agentes). Este plan lo lleva al kit como feature de primera
> clase, genérico y reutilizable.

## Problema

El arnés tiene **una** puerta humana por feature (escenarios + opción de
diseño). Es el punto de máximo apalancamiento y no se discute como default.
Pero hay proyectos donde:

- el alcance ya está especificado de antemano (backlog con `acceptance`,
  `out_of_scope`, decisiones globales y contexto de negocio escrito);
- el plazo no admite una parada por feature (15 features en 13 días hábiles);
- el responsable prefiere **auditar después** y pedir cambios como features
  nuevas.

Hoy la única salida es editar los agentes a mano, y eso:

1. **se pierde con `install.sh --update`**, que reemplaza `.claude/agents/*`
   (maquinaria); solo `feature_list.json`, `project-spec.md`, `progress/` y los
   docs personalizados se preservan;
2. no deja un **registro verificable** de qué se aprobó sin humano;
3. no tiene forma estándar de **pausar y retomar** una corrida larga;
4. depende de que cada orquestador interprete el permiso igual.

## Objetivo

Un interruptor `rules.modo` en `feature_list.json` que, encendido por el
humano para un **alcance explícito de features**, reemplaza la puerta humana
por una aprobación registrada, hace avanzar el pipeline de feature en feature,
respeta una pausa en disco y deja un registro que `init.sh` puede verificar.

## Lo que NO se toca

- El pipeline: spec → Gherkin → diseño → TDD → judge → mutación, una feature a
  la vez. El modo saca **solo la parada humana**, no fases.
- Los gates mecánicos: judge aprobado **y** mutación sobre el umbral para
  cerrar (R1). El gatekeeper del `craftsman_lead` igual.
- La lente de red flags del `judge`.
- El default: sin `rules.modo`, o con `estado: "normal"`, el arnés se comporta
  **byte a byte como hoy**.

## Diseño

### 1. Configuración (estado del proyecto, se preserva en `--update`)

```json
"rules": {
  "modo": {
    "estado": "autonomo",
    "alcance": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
    "autorizado": {
      "por": "responsable del proyecto",
      "fecha": "2026-10-19",
      "cita": "No es necesario que pases por la puerta humana, está todo especificado…"
    },
    "registro": "progress/decisiones_autonomas.md"
  }
}
```

- `estado`: `"normal"` (default si falta la clave, mismo patrón que
  `design_default`) | `"autonomo"`.
- `alcance`: lista explícita de ids. **Nunca** `"todas"`: una feature agregada
  después no hereda el permiso. Fuera del alcance rige la puerta normal.
- `autorizado.cita`: texto literal del humano. `init.sh` exige que no esté
  vacío. Un agente **no** puede encender el modo: pasar de `normal` a
  `autonomo` es una edición que hace el humano (o el orquestador citando un
  mensaje literal del humano en la sesión). Lo verifica el `judge` (§5).

Campo nuevo opcional por feature: **`depende_de: [ids]`**. Si una feature queda
`blocked`, el orquestador sigue con la siguiente cuyo `depende_de` no la
incluya (directa o transitivamente).

### 2. Protocolo (`docs/modo-autonomo.md`, maquinaria)

Doc nuevo del kit, agregado a `HARNESS_DOCS` en `install.sh` (se reemplaza en
`--update`). Contenido genérico, tomado del de Hacienda sin lo específico:

| # | Regla |
|---|---|
| A1 | Sin puerta humana para features en `alcance`: el `craftsman_lead` aprueba y registra. Con carril `estructural`, elige la opción **recomendada** por el DDR; estado del DDR `aprobado en modo autónomo` |
| A2 | El `spec_partner` **decide desde las fuentes** (orden de precedencia declarado en `project-spec.md` → «Fuentes»), elige lo más simple que cumpla `acceptance`, registra fuente y alternativa descartada, y deja PREGUNTA ABIERTA con el supuesto usado. Nunca agrega alcance |
| A3 | Avance continuo por orden de `id` dentro del alcance |
| A4 | Bloqueo no frena todo: `blocked` + seguir con la siguiente no dependiente |
| A5 | Features `sdd: false`: `tdd_craftsman` con `acceptance` como contrato, `judge`, cierre con evidencia por criterio; mutación solo si tocan código mutado |
| A6 | Pausa en disco (§3) |
| A7 | Registro (§4) |
| A8 | **Frena aunque esté en modo autónomo** (para y avisa, sin `blocked`): la feature exige algo irreversible o externo (escribir en un sistema de terceros, desplegar a producción, publicar), credenciales ausentes, contradecir una decisión global, una dependencia fuera de las permitidas, o un toolchain que pide permisos de administrador. Cada proyecto puede **agregar** casos en `project-spec.md` → «Frenos del modo autónomo»; no quitar |

Lo específico de cada proyecto (criterios para las preguntas abiertas del
bootstrap, fuentes, frenos extra) va en `project-spec.md`, que es estado.

### 3. Pausa y reanudación

- Archivo `progress/PAUSA` (texto: fecha y motivo). Lo crea el orquestador
  cuando el humano dice «frená/pausa/pará», o el humano a mano
  (`touch harness-kit/progress/PAUSA`).
- **Antes de lanzar cada subagente** el orquestador verifica que no exista.
- «seguí/continuá/retomá» → borra el archivo, lee `progress/current.md` y
  retoma desde el **próximo paso** registrado.
- Sesión nueva: con `PAUSA` → informa y espera; sin `PAUSA` y una feature
  `in_progress` en alcance → retoma sola (reemplaza el Caso D, que pregunta).
- «volvé al modo normal» → `estado: "normal"`.
- `progress/current.md` se actualiza en **cada cambio de fase** (hoy el
  lifecycle lo pide «mientras trabajas»; en modo autónomo es obligatorio,
  porque es lo único que permite retomar tras un corte de contexto).
- Opcional: `tools/pausa.sh on|off|status [motivo]`, con regla `allow` en
  `.claude/settings.json`.

### 4. Registro auditable (`progress/decisiones_autonomas.md`)

Append-only. Una entrada por feature, escrita **al aprobar** y completada
**al cerrar**:

```markdown
## F<id> · <name> — <fecha>

- **Escenarios aprobados en modo autónomo:** features/<name>.feature (@s1…@sn), sha256 <hash>
- **Diseño:** DDR-<id> · carril · opción · por qué (o «fase apagada»)
- **Decisiones de spec tomadas sin el responsable:**
  | Decisión | Fuente | Alternativa descartada |
- **Preguntas abiertas y supuesto usado:** …
- **Desvíos respecto del contexto o de acceptance:** ninguno | …
- **Cierre:** tests N · judge … · mutación X % (umbral U) | no aplica · commit <hash>
- **Para revisar primero:** …
```

Al terminar el alcance (o al pausar): **resumen para auditoría** al final
(cerradas, bloqueadas, todas las preguntas abiertas con supuesto, desvíos).

El **sha256 del `.feature` al aprobar** es la pieza que hace verificable el
modo: si después alguien edita los escenarios sin pasar por el registro,
`init.sh` lo detecta (§6).

### 5. Cambios por agente

| Archivo | Cambio |
|---|---|
| `craftsman_lead.md` | Protocolo de arranque: leer `rules.modo` y cachearlo, como `design_default`. Caso A paso 4: en alcance + autónomo → aprobar, escribir la entrada del registro con el hash, actualizar DDR/INDEX y seguir al Caso B. Caso C: no aplica en alcance. Caso D: retomar solo. Nueva sección «Pausa» (chequeo antes de cada `Agent`/`run-opencode.sh`). Gatekeeper: tras el cierre R1, completar la entrada del registro. Bloqueo → `depende_de`. Lista A8 en «Qué NO haces» |
| `spec_partner.md` | Sección «Modo autónomo»: decide desde las fuentes (A2), no pregunta. La taxonomía de preguntas se usa igual, pero cada pregunta se **responde** con una fuente o queda como PREGUNTA ABIERTA con supuesto |
| `design_partner.md` | En autónomo y carril `estructural`: igual presenta las opciones en el DDR, marca la **recomendada** y no deja `Estado: propuesto` esperando; el orquestador la aprueba |
| `harness_bootstrap.md` | En autónomo no confirma con el humano: usa `project-spec.md` → decisiones globales; lo que no esté ahí va como PREGUNTA ABIERTA con el default del perfil |
| `judge.md` | Check nuevo para features en alcance autónomo: existe la entrada del registro, el hash coincide con el `.feature` actual, cada decisión de spec tiene fuente, y ningún requisito fuera de `acceptance` entró sin estar en «Desvíos» |
| `gherkin_author.md`, `tdd_craftsman.md`, `mutation_tester.md` | Sin cambios |
| `.opencode/agents/harness_bootstrap.md` | Espejo del cambio de bootstrap (`tools/mirror-check.sh` compara encabezados) |
| `docs/design/INDEX.md` (semilla) y plantilla DDR | Estado nuevo `aprobado en modo autónomo` |
| `docs/workflow.md` | Recuadro «Modo autónomo» bajo la puerta humana: qué cambia, qué no, y el link al protocolo |
| `AGENTS.md` | Fila nueva en el mapa: `docs/modo-autonomo.md`, `progress/decisiones_autonomas.md`, `progress/PAUSA` |
| `CHECKPOINTS.md` | C8 (abajo) |
| `install.sh` | `modo-autonomo` en `HARNESS_DOCS`; el registro **no** se siembra (se crea al activar) |
| `init.sh` | Validaciones de §6 |

### 6. Validación en `init.sh`

Solo si `rules.modo.estado == "autonomo"`:

- `alcance` es una lista no vacía de ids existentes; `autorizado.cita` no vacía.
- `registro` existe.
- Cada feature del alcance en `in_progress` o `done` con `sdd: true` tiene su
  sección `## F<id>` en el registro, y el **sha256 registrado coincide** con el
  `.feature` actual. Si no coincide: `[FAIL] F<id>: escenarios editados después
  de la aprobación autónoma`.
- `depende_de` (si existe): ids válidos y **sin ciclos**.
- `progress/PAUSA` presente → `[WARN] modo autónomo en pausa desde <fecha>`
  (no falla).

Con `estado: "normal"` o sin la clave: ninguna validación nueva (salida de
`init.sh` idéntica a hoy).

### 7. CHECKPOINTS · C8 — Modo autónomo auditado

- [ ] Si `rules.modo.estado` es `autonomo`, `autorizado.cita` es texto literal
      del humano y `alcance` es una lista explícita.
- [ ] Toda feature cerrada en modo autónomo tiene entrada completa en el
      registro (aprobación con hash + cierre).
- [ ] Ningún `.feature` cambió después de su aprobación autónoma sin una
      entrada nueva que lo explique.
- [ ] El registro termina con el resumen para auditoría si el alcance terminó
      o el modo está en pausa.
- [ ] Ninguna feature fuera de `alcance` pasó sin puerta humana.

## Feature para el `feature_list.json` del kit

```json
{
  "id": <siguiente>,
  "name": "modo_autonomo",
  "title": "Modo autónomo con auditoría posterior (rules.modo)",
  "description": "Interruptor rules.modo en feature_list.json que, encendido por el humano para un alcance explícito de features, reemplaza la puerta humana por una aprobación registrada con hash del .feature, encadena features, respeta progress/PAUSA y deja un registro que init.sh verifica. Ver docs/plan-modo-autonomo.md.",
  "acceptance": [
    "Sin rules.modo, o con estado normal, el comportamiento y la salida de init.sh son idénticos a los de hoy.",
    "Con estado autonomo, una feature en alcance pasa de spec_ready a in_progress sin parada humana y deja su entrada en el registro con el sha256 del .feature.",
    "Una feature fuera de alcance se detiene en la puerta humana como siempre.",
    "Con progress/PAUSA presente, el orquestador no lanza ningún subagente y lo informa; al borrarlo retoma desde el próximo paso de progress/current.md.",
    "Una sesión nueva sin PAUSA y con una feature in_progress en alcance la retoma sin preguntar.",
    "init.sh falla si el .feature de una feature autónoma in_progress o done no coincide con el hash registrado.",
    "init.sh falla si alcance está vacío, autorizado.cita está vacía o depende_de tiene ciclos o ids inexistentes.",
    "Una feature blocked no detiene la corrida: se sigue con la siguiente cuyo depende_de no la incluya.",
    "El judge rechaza una feature autónoma sin entrada de registro o con decisiones de spec sin fuente.",
    "install.sh --update reemplaza docs/modo-autonomo.md y los agentes, y preserva rules.modo y el registro."
  ],
  "out_of_scope": [
    "Modo autónomo sin alcance explícito ('todas').",
    "Saltear judge, mutación o cualquier gate mecánico.",
    "Que un agente encienda el modo por su cuenta.",
    "Notificaciones externas (mail, chat) al terminar o bloquearse."
  ],
  "sdd": true,
  "status": "pending"
}
```

### Escenarios sugeridos (para el `gherkin_author`)

- `@s1` modo ausente → puerta humana intacta (regresión).
- `@s2` autónomo, feature en alcance → aprobación registrada con hash, sin
  parada.
- `@s3` autónomo, feature fuera de alcance → para en la puerta.
- `@s4` `PAUSA` presente → no se lanza subagente; `seguí` → retoma.
- `@s5` sesión nueva con `in_progress` en alcance → retoma sin preguntar.
- `@s6` `.feature` editado después de aprobar → `init.sh` FAIL.
- `@s7` `depende_de` con ciclo → `init.sh` FAIL.
- `@s8` feature bloqueada → sigue con la siguiente no dependiente.
- `@s9` carril estructural en autónomo → DDR con opción recomendada,
  `aprobado en modo autónomo`.
- `@sec1` un agente cambia `estado` de `normal` a `autonomo` sin cita literal
  → `judge` rechaza / `init.sh` FAIL.
- `@sec2` el modo no habilita acciones de A8: la feature que exige escribir en
  un sistema externo para y avisa.

## Cómo se prueba

El kit no tiene suite propia de unidad para la prosa de los agentes, así que:

1. **`init.sh`** — fixtures en un directorio temporal: `feature_list.json` con
   y sin `rules.modo`, registro con hash correcto e incorrecto, `depende_de`
   con ciclo, `PAUSA` presente. Cada caso afirma la línea exacta `[OK]`,
   `[FAIL]` o `[WARN]` y el código de salida. (Python embebido de `init.sh`,
   mismo patrón que la validación actual de `feature_list.json`.)
2. **`install.sh`** — instalar en un proyecto temporal, encender el modo,
   correr `--update` y verificar que `rules.modo` y el registro siguen y que
   `docs/modo-autonomo.md` se actualizó.
3. **Eval de agentes** (`docs/eval-agentes.md`) — sobre el proyecto de ejemplo
   `notes-cli`: dos features triviales en alcance y una afuera. Afirmar: dos
   entradas de registro con hash, cero paradas en las de alcance, parada en la
   tercera; luego `PAUSA` a mitad de la segunda y reanudación.
4. **Regresión** — con el modo ausente, correr el eval existente y comparar:
   misma cantidad de paradas humanas.

## Riesgos y cómo se cubren

| Riesgo | Cobertura |
|---|---|
| El permiso se extiende a features nuevas sin que nadie lo decida | `alcance` explícito; `"todas"` prohibido |
| Escenarios cambiados después de aprobar, sin rastro | sha256 en el registro + `init.sh` FAIL |
| El `spec_partner` inventa requisitos para «completar» la spec | A2: nunca agrega alcance; el `judge` cruza contra `acceptance` y «Desvíos» |
| Corrida larga que se corta (contexto, sesión) | `current.md` obligatorio por fase + Caso D automático |
| Un agente se autoriza a sí mismo | cita literal obligatoria + check `@sec1` |
| Acciones irreversibles «porque estaba en modo autónomo» | A8 no se puede quitar por proyecto, solo ampliar |
| El clasificador del modo auto de Claude Code bloquea escribir el protocolo (pasó en Hacienda el 19/10) | Es correcto que la activación pida aprobación explícita del humano; documentarlo en `INSTALL.md`: el humano aprueba la escritura o agrega una regla de permiso |

## Migración de Hacienda después de implementarlo

1. `install.sh ~/munisn/hacienda --update` → reemplaza los agentes (se van las
   notas manuales del tope de `craftsman_lead.md`, `spec_partner.md` y
   `harness_bootstrap.md`) y trae `docs/modo-autonomo.md` genérico.
2. En `feature_list.json`, adaptar `rules.modo` al esquema: `alcance` como
   lista de ids y `autorizado.cita` con la cita literal.
3. Mover lo específico del `docs/modo-autonomo.md` local (criterios del
   bootstrap, frenos de RAFAM y datos personales) a `project-spec.md` →
   «Decisiones globales» y «Frenos del modo autónomo».
4. `init.sh` en verde con las validaciones nuevas; el registro existente
   (`progress/decisiones_autonomas.md`) se conserva.

## Estado

- [ ] Aprobación del plan.
- [ ] Implementación en el kit (rama propia; el árbol del kit tiene cambios sin
      commitear en `install.sh`, `model-map.yaml`, `README.md`,
      `tools/stryker-runner.sh` y `update-all.sh` que no son de este plan).
- [ ] Eval y regresión.
- [ ] Migración de Hacienda.
