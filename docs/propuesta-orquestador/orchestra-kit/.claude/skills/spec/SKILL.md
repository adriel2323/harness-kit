---
name: spec
description: Escribir y usar specs (spec-driven development) en docs/specs/NNN-slug/spec.md antes de implementar con agentes. Usar cuando el usuario pide una feature nueva o un cambio que toca varios archivos, reglas de negocio o integraciones; cuando dice "armá la spec", "especificá", "SDD", "antes de codear"; o cuando el orquestador va a repartir trabajo entre subagentes.
---

# Spec — spec-driven development

Una spec dice **qué** tiene que hacer una feature y **cómo sabemos que está
terminada**. Es la fuente de verdad que comparten el usuario, el orquestador y
cada subagente. El *por qué* estructural vive en los ADRs; lo que todavía no
sabemos vive en `docs/open-decisions.md`.

Nivel que usamos: **spec-anchored liviano**. La spec se escribe antes de codear,
se actualiza cuando la feature cambia y se archiva (Estado: Archivada) cuando la
feature muere. No es "spec-as-source": el código se sigue revisando.

## ¿Hace falta spec?

| Sí | No (overkill) |
|---|---|
| Feature con más de ~3 archivos o más de un agente | Bug puntual con causa clara |
| Reglas de negocio no obvias (municipales, de salud, de Hacienda) | Refactor interno sin cambio de comportamiento |
| Integraciones (FHIR, X-Road, padrones, WhatsApp) | Spike exploratorio (se tira) |
| Trabajo que va a durar más de una sesión | Cambio de texto, estilo o config |

## Flujo

### 1. Crear
```bash
python3 .claude/orchestra/orch.py spec new "Mapa en tiempo real de reclamos 147" --owner Adriel
```
Crea `docs/specs/014-mapa-en-tiempo-real-de-reclamos-147/spec.md` desde la plantilla.

### 2. Redactar (con el usuario)
- **Objetivo**: una o dos frases, qué cambia para quién.
- **Fuera de alcance**: lo que NO se hace. Es la sección que más frena a los agentes
  de inventar trabajo. Nunca dejarla vacía.
- **Requisitos** con forma verificable (EARS): "Cuando X, el sistema debe Y en < Z".
- **Criterios de aceptación**: checklist que se pueda probar (test, comando, captura).
- **Restricciones**: linkear ADRs ("lee de la réplica — ADR-0009"), no repetirlos.
- **Diseño**: lo mínimo para implementar (contratos, datos, componentes).
- **Tareas**: una línea por tarea con ID `T-<spec>-<n>`; cada una asignable a un solo agente.

### 3. Sacar las dudas a la luz
Cada ambigüedad que aparezca **no se resuelve adivinando**. Se registra:
```bash
python3 .claude/orchestra/orch.py ask "¿WebSocket o polling para el mapa?" --agent orquestador \
  --blocks "spec-014, T-014-3" --owner Adriel --options "WebSocket|Polling 5 s" \
  --assume "polling 5 s (reversible)" --context "El 147 no emite eventos"
```
- Si hay un supuesto razonable y **reversible**, anotarlo con `--assume` y seguir.
- Si no lo hay, dejar `--assume` vacío: lo que bloquea se frena.
- En la sección *Preguntas abiertas* de la spec, listar solo los IDs (OD-005).

### 4. Revisión humana (definition of ready)
La spec está lista para implementar cuando:
- [ ] Objetivo, Fuera de alcance y Criterios de aceptación están completos.
- [ ] Cada tarea tiene ID, es asignable a un agente y tiene un criterio de terminado.
- [ ] `orch preflight <spec>` no muestra decisiones abiertas bloqueantes (o tienen supuesto aceptado).
- [ ] El usuario la aprobó → `Estado: Lista`.

### 5. Implementar con agentes
El orquestador:
1. Corre `python3 .claude/orchestra/orch.py preflight 014`. Si sale con código 1, **no lanza** las tareas bloqueadas.
2. Registra las tareas: `orch task add "…" --id T-014-1 --spec 014 --agent a1-backend`.
3. Lanza los subagentes siguiendo la skill `orchestra-protocol` (cada uno recibe
   la ruta de la spec, sus IDs de tarea y su etiqueta).

### 6. Mantener viva
- Marcar las tareas en la spec: `[ ]` pendiente · `[~]` en curso · `[!]` bloqueada · `[x]` hecha.
- Si durante la implementación cambia un requisito, **primero se cambia la spec** y
  después el código. Un agente que encuentra que la spec está mal lo reporta con `orch ask`.
- Al terminar: `Estado: Implementada`, criterios tildados, y links a PR/commits.

## Plantilla

```markdown
# Spec: Mapa en tiempo real de reclamos 147

- **Estado:** Borrador        <!-- Borrador | Lista | En implementación | Implementada | Archivada -->
- **ID:** 014
- **Dueño:** Adriel
- **Relacionado:** ADRs: ADR-0009 · Decisiones abiertas: OD-005

## Objetivo
Que el coordinador vea reclamos abiertos y cuadrillas activas en un mapa que se actualiza solo.

## Fuera de alcance
- Asignación automática de cuadrillas
- Histórico mayor a 30 días

## Requisitos
- **R1:** Cuando un reclamo cambia de estado, el mapa se actualiza en < 10 s.
- **R2:** Si la última posición de una cuadrilla tiene > 15 min, se muestra "sin señal".

## Criterios de aceptación
- [ ] Test e2e: crear reclamo → aparece en el mapa en < 10 s
- [ ] 2.000 reclamos abiertos cargan en < 2 s

## Restricciones
- Solo lectura desde la réplica (ADR-0009)

## Diseño (lo mínimo para implementar)
API `GET /reclamos?cursor=` · stream de cambios · capa de mapa PixiJS.

## Tareas
- [x] T-014-1 · Endpoint GET /reclamos con paginación
- [~] T-014-2 · Stream de cambios de estado
- [!] T-014-3 · Capa de mapa con actualización en vivo (espera OD-005)
- [ ] T-014-4 · Tests e2e reclamo → mapa

## Preguntas abiertas
- OD-005
```

## Cómo ayuda a los agentes

- Les da un criterio de terminado verificable: no deciden solos cuándo terminaron.
- *Fuera de alcance* les impide agrandar el trabajo.
- Los IDs de tarea permiten repartir trabajo en paralelo sin solapamientos y verlo
  avanzar en el tablero (`orch dash`, pestaña Roadmap).
