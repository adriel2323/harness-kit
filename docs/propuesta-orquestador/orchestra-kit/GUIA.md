# Guía: ADRs, specs y decisiones abiertas con agentes en Claude Code

Esta guía explica **qué** es cada documento, **cuándo** usarlo y **cómo** encaja en un
flujo de orquestador con subagentes en paralelo. La referencia técnica del kit
(instalación, comandos, tablero) está en `README.md`.

---

## 1. Los tres documentos en una línea

| Documento | Responde | Dónde vive | Quién lo escribe |
|---|---|---|---|
| **ADR** | ¿*Por qué* está hecho así? | `docs/decisions/NNNN-*.md` | Orquestador o vos, con aprobación humana |
| **Spec** | ¿*Qué* hay que construir y cómo sé que terminó? | `docs/specs/NNN-*/spec.md` | Vos + orquestador, antes de codear |
| **Decisión abierta (OD)** | ¿Qué *todavía no sabemos*? | `docs/open-decisions.md` | Cualquiera, con `orch ask` |

Y una cuarta pieza, en vivo y no versionada:

| Registro | Responde | Dónde vive |
|---|---|---|
| **Log de orquestación** | ¿Quién está haciendo qué *ahora*? | `.orchestra/events.jsonl` (hooks + `orch`) |

```
 OD (duda) ──se resuelve──▶ ADR (por qué) ──restringe──▶ Spec (qué) ──▶ Tareas ──▶ Agentes ──▶ Código
     ▲                                                     │                         │
     └──────────── la spec o un agente descubren dudas ────┴─────────────────────────┘
```

---

## 2. ADR (Architecture Decision Record)

**Qué es.** Un documento corto e inmutable con *una* decisión significativa: contexto,
opciones, elección y consecuencias. Si la decisión cambia, se escribe otro ADR que
lo reemplaza; el historial queda completo. Lo propuso Michael Nygard (2011).

**Problema que resuelve.** El "¿por qué carajo hicimos esto?" de dentro de seis meses,
y el agente que "mejora" algo que ya se decidió no hacer.

**Vale la pena** si se cumplen dos o más: revertirlo cuesta más de un día; afecta a
más de un módulo o equipo; toca datos de personas, seguridad, integración o infra;
hubo alternativas reales.
**Es overkill** para librerías utilitarias, nombres, estilos o lo que se revierte en
un commit (eso va como decisión `menor` en el log).

**Lo distinto de este kit:** cada ADR termina con una sección **Reglas para agentes**:
lo que un agente *no* debe hacer por esa decisión. Es lo que más ahorra retrabajo.

Plantilla y flujo completo: `.claude/skills/adr/SKILL.md`.

---

## 3. Spec (spec-driven development)

**Qué es.** El documento que define una feature *antes* de implementarla: objetivo,
fuera de alcance, requisitos verificables, criterios de aceptación, restricciones
(linkeando ADRs) y tareas con ID.

**Problema que resuelve.** Que el contexto viva en un chat que se pierde; que cada
agente interprete distinto; que nadie sepa cuándo algo está terminado.

**Nivel que usamos: spec-anchored liviano.** Se escribe antes, se mantiene mientras la
feature viva y se archiva cuando muere. No pretendemos que la spec reemplace al código.

**Vale la pena** para features de varios archivos o agentes, reglas de negocio,
integraciones o trabajo de más de una sesión.
**Es overkill** para bugs puntuales, refactors internos o spikes.

**Las dos secciones que más rinden con agentes:** *Fuera de alcance* (frena la
sobre-ingeniería) y *Criterios de aceptación* (el agente no decide solo que terminó).

Plantilla y flujo: `.claude/skills/spec/SKILL.md`.

---

## 4. Decisiones abiertas (OD)

**Qué es.** El registro explícito de lo que falta decidir: la pregunta, qué bloquea,
quién decide, para cuándo y **qué supuesto se usa mientras tanto**.

**Problema que resuelve.** Dos fallas: que un agente "resuelva" una duda adivinando, y
que el proyecto se trabe sin que se sepa qué lo traba.

**Regla de oro con agentes:** una OD abierta *no se resuelve en el código*. El agente
sigue con el supuesto si es reversible, o frena esa parte. `orch preflight <spec>`
impide lanzar tareas bloqueadas.

**Ciclo de vida:**
```
orch ask  →  abierta (con o sin supuesto)  →  vos decidís  →  orch resolve [--adr ADR-NNNN]
```
Si la respuesta es arquitectónica, se vuelve ADR. Si es menor, queda en la resolución.

---

## 5. El flujo diario con el orquestador

### A. Arrancar una feature
1. *"Armá la spec para X"* → el orquestador usa la skill `spec`, crea
   `docs/specs/NNN-*/spec.md` y registra las dudas con `orch ask`.
2. Vos revisás la spec y respondés las OD (en el chat; el orquestador corre `orch resolve`).
   Si alguna es de arquitectura, pasa por la puerta humana de `aposd-design` /
   `arch-review` y termina en un ADR (skill `adr`).
3. Spec en estado **Lista**.

### B. Implementar en paralelo
4. *"Implementá la spec NNN con agentes"* → el orquestador:
   - corre `orch preflight NNN`;
   - registra tareas (`orch task add … --agent a1-…`);
   - lanza subagentes con el bloque del protocolo ("Tu etiqueta de agente es …").
5. Cada subagente reporta: `task start`, `status`, `decide`, `ask`, `task done`.
6. Vos mirás:
   - la **statusline** dentro de Claude Code (contexto, uso, agentes, bloqueos, OD);
   - el **tablero** en otra terminal/panel (`orch dash`) para desplegar detalles.

### C. Cerrar
7. El orquestador verifica criterios, marca tareas, tilda la spec y consolida
   decisiones de diseño/arquitectura (¿alguna pide ADR?).
8. Spec en **Implementada**. El log en vivo queda en `.orchestra/` (no versionado);
   lo durable quedó en `docs/`.

### Prompts útiles
- *"Antes de seguir, corré `orch summary` y decime qué está bloqueado."*
- *"¿Qué decisiones tomaron los agentes que merecen ADR?"*
- *"Resolvé OD-005: polling cada 5 s en v1, y dejalo como ADR."*
- *"Retomá desde el tablero: qué tareas quedaron en curso y quién las tenía."*

---

## 6. Cómo ayuda esto a los agentes (resumen)

| Problema típico con agentes | Lo resuelve |
|---|---|
| Rehace algo que ya se descartó | ADR → *Opciones consideradas* + *Reglas para agentes* |
| Inventa trabajo de más | Spec → *Fuera de alcance* |
| Declara "listo" sin estarlo | Spec → *Criterios de aceptación* |
| Adivina ante una duda | OD + `preflight` + supuesto explícito |
| Dos agentes pisan los mismos archivos | Protocolo → partición por área + worktrees |
| No sabés qué está pasando | Hooks + `orch` → statusline y tablero |
| Se pierde el hilo al compactar | `orch summary` y los docs, que sobreviven al contexto |

---

## 7. Fuentes para profundizar

- Michael Nygard, *Documenting Architecture Decisions* (2011): https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions
- Martin Fowler, *Architecture Decision Record*: https://www.martinfowler.com/bliki/ArchitectureDecisionRecord.html
- MADR (plantillas Markdown): https://github.com/adr/madr · Hub ADR: https://adr.github.io
- Plantillas y ejemplos: https://github.com/joelparkerhenderson/architecture-decision-record
- Birgitta Böckeler, *Understanding Spec-Driven Development: Kiro, spec-kit, and Tessl*: https://www.martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html
- GitHub Spec Kit: https://github.com/github/spec-kit
- Claude Code: memoria y CLAUDE.md: https://docs.claude.com/en/docs/claude-code/memory · statusline: https://code.claude.com/docs/en/statusline · hooks: https://docs.anthropic.com/en/docs/claude-code/hooks
