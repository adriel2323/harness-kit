# Buenas prácticas externas y runbook para autonomía local secuencial

Consulta de fuentes: **2026-10-19**. Alcance: un proyecto, una feature activa, ejecución local; investigación externa para revisar el [plan objetivo](../../../plan-modo-autonomo.md).
**Conclusión:** avanzar por lotes es defendible si la autorización, los límites, la evidencia y la recuperación se controlan fuera de las decisiones del LLM; el resultado sigue requiriendo promoción humana antes de release.
Todo lo incluido en «Inferencias» es una **propuesta**, no una capacidad comprobada del kit ni una norma impuesta por las fuentes. Los umbrales numéricos son objetivos iniciales a validar.
Contexto recibido del coordinador: **`init.sh` ya falló por `HARNESS_LANGUAGE=TODO`**. No se ejecutó nuevamente ni se hizo bootstrap; esta investigación no habilita un piloto ejecutable ni declara verde el proyecto.
Se leyó solamente el plan para contexto del repositorio. Las fuentes primarias se recuperaron por web; no se evaluaron código, permisos efectivos ni binarios locales.

## 1. ¿Cómo contener errores acumulativos, alcance, permisos y consumo?

### Takeaway

Conviene mantener el pipeline secuencial y agregar controles deterministas pequeños alrededor de cada acción. La reducción de interrupciones debe venir de una autorización previa acotada y aislamiento comprobado, no de confiar más en el prompt.

### Cited Findings

- Anthropic distingue workflows con rutas predefinidas de agentes que deciden dinámicamente; recomienda comenzar simple, obtener feedback del entorno y fijar condiciones de parada, como un máximo de iteraciones. Advierte sobre costo y errores acumulativos. [F1](https://www.anthropic.com/engineering/building-effective-agents)
- En su experiencia con agentes prolongados, Anthropic encontró que la compactación no bastaba: aparecían trabajo incompleto sin documentar y declaraciones prematuras de finalización. Trabajar una feature por vez y dejar artefactos de continuidad mejoró ese flujo. [F2](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- OpenAI describe inyección desde texto no confiable, recomienda no elevarlo a mensajes privilegiados y usar datos estructurados, aprobaciones y evaluaciones; aclara que las mitigaciones no eliminan el riesgo. [F5](https://platform.openai.com/docs/guides/agent-builder-safety)
- OWASP identifica funcionalidad, permisos y autonomía excesivos; recomienda mínimo privilegio, herramientas acotadas y autorización en los sistemas ejecutores, sin delegarla al LLM. Logging y rate limiting limitan daños, pero no previenen por sí solos el problema. [F7](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)
- La documentación consultada de Claude Code define su sandbox como una frontera del SO para comandos shell y procesos hijos. Read/Edit/Write/WebFetch, hooks y servidores MCP quedan fuera de esa frontera y requieren controles propios. [F3](https://code.claude.com/docs/en/sandboxing)
- Esa documentación indica que el sandbox está desactivado por defecto, permite lecturas amplias y hereda variables de entorno; también documenta exclusiones, reintentos sin sandbox y fallback si no puede arrancar. Por tanto, «sandbox disponible» no significa «aislamiento efectivo». [F3](https://code.claude.com/docs/en/sandboxing)

### Inferences

#### Principios propuestos y tradeoffs

| Principio operativo | Beneficio | Costo o límite | Verificación propuesta |
|---|---|---|---|
| Un proyecto y una feature activa | Reduce interferencias y facilita atribución | Menor throughput; no elimina hijos concurrentes | Segundo escritor rechazado; identidad de corrida en cada operación |
| Pipeline fijo, decisiones locales acotadas | Facilita reglas y pruebas reproducibles | Menos flexibilidad frente a tareas ambiguas | Transiciones ilegales rechazadas sin consultar al LLM |
| Alcance y presupuesto cerrados antes de correr | Evita expansión silenciosa | Algunos trabajos legítimos terminarán pausados | IDs, rutas, acciones y presupuesto fuera del control del trabajador |
| Progreso por evidencia independiente | Reduce reparación circular y falso éxito | Mantener buenos oráculos cuesta | Comparar criterios y fallos contra un contrato estable |
| Checkpoint durable antes de avanzar | Facilita recuperación y auditoría | Escrituras, almacenamiento y reconciliación adicionales | Crash entre cada par de operaciones críticas |
| Privilegios mínimos por herramienta | Reduce radio de impacto | Preparación del entorno y más frenos iniciales | Intentos negativos con datos ficticios por cada canal |
| Auditoría humana por lote | Evita interrupciones menores continuas | Puede acumular retrabajo entre revisiones | Lotes pequeños, orden de revisión por impacto y veto de promoción |

La elección de una envoltura local pequeña se deriva de la simplicidad de F1 y la mediación de F7; no requiere un coordinador distribuido, colas remotas ni un servicio de identidad empresarial. [F1](https://www.anthropic.com/engineering/building-effective-agents), [F7](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)

#### Separar control confiable, trabajo no confiable y herramientas

1. **Control local confiable:** un supervisor determinista conserva autorización, presupuestos, lock, reloj, cancelación, transiciones y registro. El LLM propone acciones; el supervisor admite o rechaza cada una.
2. **Zona de trabajo:** código, README, instrucciones del repositorio, comentarios, tests generados, logs, dependencias y páginas se tratan como datos potencialmente manipulados. No pueden conceder permisos ni cambiar el contrato autorizado.
3. **Ejecutores:** reciben operaciones y argumentos validados; aplican cwd, rutas, entorno, timeout, red y límites de procesos. Ejecutar un test también ejecuta código del repositorio: su nombre no lo vuelve confiable.
4. **Evaluador:** verifica resultados sobre una instantánea identificada; no toma un `PASS` escrito por el trabajador como prueba suficiente. Sus reglas y oráculos de aceptación tienen protección de escritura separada.
5. **Frontera real:** proteger archivos de control y canales de pausa frente a todas las herramientas. Separar carpetas o procesos bajo un mismo usuario sin restricciones efectivas no basta como barrera frente a código arbitrario.
6. **Implementación proporcional:** usar aislamiento local del SO que cubra el proceso y sus herramientas, o cobertura equivalente comprobada. Un contenedor/VM local es una opción si hace falta, no un requisito distribuido; no montar sockets privilegiados ni credenciales generales.

Estas son aplicaciones propuestas de mediación completa y aislamiento; la frontera y su resistencia deben probarse en el runtime elegido. Las garantías documentadas para Claude Code no se transfieren automáticamente a OpenCode u otro ejecutor. [F3](https://code.claude.com/docs/en/sandboxing), [F7](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)

#### Qué no resuelve cada mecanismo

- **Prompt:** comunica política, pero no corta procesos, protege archivos ni impide una llamada permitida por el runtime. No debe ser el único control de autorización. [F5](https://platform.openai.com/docs/guides/agent-builder-safety), [F7](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)
- **Hash:** permite comparar contenido contra una referencia confiable; no demuestra que el humano autorizó esa referencia. Si el mismo actor puede reemplazar contenido y registro, el conjunto puede seguir siendo autoconsistente pero fraudulento; inferencia del modelo de confianza de provenance. [F10](https://slsa.dev/spec/v1.2/build-provenance)
- **Worktree:** separa archivos de trabajo, pero comparte repositorio, refs y configuración por defecto. No constituye aislamiento de filesystem, red, recursos ni credenciales. [F9](https://git-scm.com/docs/git-worktree), [F3](https://code.claude.com/docs/en/sandboxing)
- **Segundo LLM:** agrega una revisión útil, pero los jueces tienen sesgos y necesitan calibración humana; cambiar de modelo no crea por sí solo un oráculo independiente ni una frontera de permisos. [F6](https://platform.openai.com/docs/guides/evaluation-best-practices)
- **Allowlist de shell:** autorizar `npm test`, `make` o un intérprete no limita todo lo que ejecuta el script invocado. Complementarla con enforcement FS/red/SO y protección de la configuración que se ejecutará. [F3](https://code.claude.com/docs/en/sandboxing), [F7](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)
- **Host de red permitido:** no implica que cualquier payload a ese host esté autorizado. Propuesta: sin secretos accesibles al trabajador, APIs específicas y destinos/operaciones acotados; verificar también web tools y MCP. [F3](https://code.claude.com/docs/en/sandboxing), [F5](https://platform.openai.com/docs/guides/agent-builder-safety)

#### Cápsula de autorización propuesta

- Registrar identidad del autorizante y referencia al mensaje/acto humano mediante un canal que el trabajador no pueda reescribir; una cita no vacía en un archivo editable sirve como relato, no como autenticación.
- Vincular autorización a proyecto, baseline, IDs y revisiones de features, acceptance, exclusiones, decisiones globales y versión de política. Agregar una feature o cambiar sustancialmente el contrato requiere nueva autorización.
- Enumerar rutas editables, herramientas, red, dependencias preaprobadas, presupuesto y vigencia. Cambiar de sesión conserva el consumo; no renueva permisos, plazo ni presupuesto.
- Separar permisos de implementar, crear commits locales, integrar, publicar y desplegar. El permiso para pasar una puerta de spec no concede los demás.
- Registrar revocación y pausa fuera de la zona editable; comprobarlas antes de cada acción y durante operaciones largas, no solo al cambiar de fase.
- Supuestos reversibles de bajo impacto pueden continuar documentados. Supuestos sobre negocio, autorización, datos personales, dinero o irreversibilidad sin respaldo suficiente requieren resolución humana antes de implementarse.

#### Matriz propuesta de permisos y riesgo

| Acción | Default del piloto | Riesgo relevante | Control/evidencia exigida |
|---|---|---|---|
| Leer código y documentación del alcance | Permitido | Inyección indirecta y exposición de secretos | Rutas acotadas; contenido tratado como datos; secretos excluidos |
| Editar código/tests de la feature | Permitido | Drift o debilitamiento del oráculo | Diff atribuible; acceptance protegido; revisión de tests eliminados/saltados |
| Editar autorización, gates, scripts del supervisor o política | Denegado | Autoautorización | Denegación efectiva por todos los canales; cambio humano separado |
| Test, build, lint, mutación | Permitido en entorno restringido | Scripts arbitrarios, hijos y recursos | Sin credenciales de producción; límites y captura de exit code |
| Instalar dependencias ya autorizadas | Preparación acotada | Scripts de instalación y supply chain | Lockfile/versión registrados; mismo aislamiento; red limitada |
| Nueva dependencia, privilegios de administrador o bypass | Frenar corrida | Ampliación de confianza | Nueva decisión humana; no «arreglar permisos» automáticamente |
| Lecturas web necesarias | Solo destinos declarados | Inyección y fuga por consultas | Registrar URL e input; sin datos sensibles; política para cada web tool |
| Proceso/servidor local de prueba | Permitido si necesario | Huérfanos y exposición de puertos | Identidad de corrida, loopback, lifecycle y cuota de procesos |
| Commit local | Solo si expresamente autorizado | Inclusión de trabajo previo o secretos | Staging explícito, diff revisado y correspondencia con árbol validado |
| Push, PR, publicación, merge a rama protegida, deploy | No autorizado por este modo | Efecto externo/promoción | Proceso y autorización humana separados |
| DB real, uploads, emails, pagos o servicios externos de escritura | Denegado | Efecto irreversible o duplicado | Usar fixtures/fakes locales; cualquier excepción sale del modo |
| Rollback de código local | Según autorización de recuperación | Pérdida de cambios ajenos | Baseline y backup verificados; plan de dependientes; nueva evidencia |

La tabla es una política propuesta para este alcance, derivada del mínimo privilegio y aprobación de alto impacto; no describe permisos ya instalados. [F7](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)

#### Presupuestos y detección de ausencia de progreso

Ejemplo inicial **no observado ni universal**, sujeto a calibración con el proyecto real antes de activar autonomía:

| Dimensión | Límite propuesto para el primer piloto | Enforcement/medición |
|---|---|---|
| Tiempo | 45 min/feature, 2 h/corrida; timeout declarado por herramienta | Reloj monotónico del supervisor; ningún timeout excede el saldo de corrida |
| Turnos/acciones | 50 turnos y 150 acciones/feature | Contar también reparaciones, revisiones y llamadas fallidas |
| Tokens | 100.000/feature y 300.000/corrida, sumando todos los roles | Uso reportado por proveedor; reservar máximos antes de otra llamada |
| Costo | Techo monetario `C` explícito por corrida, con moneda y tarifa | No iniciar con `C` indefinido; reservar costo máximo de la llamada en vuelo |
| RAM/CPU | RAM ≤ menor entre 4 GiB y 50% del host; hasta 2 CPU lógicas | Cuotas del SO para el árbol de procesos; calibrar build/mutación previamente |
| Procesos | 64 procesos/hilos contabilizados según mecanismo del SO | Cuota de tareas; inventario de hijos, navegadores y servidores |
| Disco | 2 GiB de artefactos por corrida; conservar libres ≥ mayor entre 2 GiB y 10% del volumen | Cuotas/monitoreo de bytes e inodos; controlar caches y logs también |
| Reparación | Hasta 3 intentos por firma de fallo; cortar tras 2 sin progreso verificable | Firma de fallo + criterio + intento + cambio + resultado |

- Al 80% del presupuesto de trabajo, solicitar pausa suave; reservar margen separado para checkpoint, logs y cierre. Al límite duro, detener admisión de acciones y cancelar lo activo según su política.
- Si un proveedor no entrega uso/costo fiable, registrar estimación y su incertidumbre; usar reserva conservadora y techo de llamadas. No prometer un límite exacto de facturación ni que cancelar evita cargos en vuelo.
- Contar presupuesto acumulado de la corrida, incluso tras compactación, crash o sesión nueva. Una reparación no puede subir su propio techo.
- Definir progreso como nuevo criterio satisfecho o eliminación reproducible de un fallo sin regresiones del contrato fijo; cambiar archivos, redactar más texto o reducir tests no cuenta.
- Detectar ciclos A→B→A y el mismo fallo en estados equivalentes. Permitir otra estrategia solo dentro del saldo; al agotarlo, guardar diagnóstico y pedir decisión humana.
- Un fallo funcional aislado permite seguir con otra feature únicamente si quedó una base válida y se verificó independencia. Fallos de autorización, entorno compartido, integridad, cuota o efecto externo frenan toda la corrida.

Los límites concretos son propuesta; las fuentes respaldan condiciones de parada, medición, sandbox y rate limiting, pero no estos valores. [F1](https://www.anthropic.com/engineering/building-effective-agents), [F7](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)

### Gaps

- No se midieron latencia, tokens, costo, memoria, disco ni tasa de reparación del kit. Los números anteriores deben sustituirse por presupuestos explícitos adecuados al workload, sin ampliar automáticamente ante fallos.
- No se verificaron cobertura de herramientas, políticas de OpenCode ni aislamiento local efectivo. Un modo que dependa solo de instrucciones debe etiquetarse como asistido, sin afirmar contención frente a ejecución adversarial.

## 2. ¿Cómo operar, recuperar tras cortes y revertir sin perder trazabilidad?

### Takeaway

La reanudación segura reconstruye lo ocurrido desde estado durable y efectos observados; no equivale a ejecutar el «próximo paso» de un resumen. El rollback debe preservar el estado previo del usuario y tratar código, evidencia y efectos externos por separado.

### Cited Findings

- Los checkpoints de Claude Code son recuperación de sesión: no cubren modificaciones por Bash, cambios externos ni, en general, todas las ediciones de subagentes; tampoco sustituyen control de versiones. [F4](https://code.claude.com/docs/en/checkpointing)
- Git permite un worktree adicional para trabajar sin perturbar el árbol actual; sus archivos administrativos y parte del estado se comparten con el repositorio principal. `git worktree lock` evita pruning/movimiento/eliminación, no documenta exclusión de escritores. [F9](https://git-scm.com/docs/git-worktree)
- `git revert` invierte cambios mediante nuevos commits; su manual distingue reset/restore, que pueden descartar cambios no confirmados. Revertir un merge requiere elegir el padre principal y afecta la interpretación de merges futuros. [F8](https://git-scm.com/docs/git-revert)
- SLSA vincula resultados con `buildDefinition`, parámetros, dependencias resueltas, identidad del builder e invocación. La confianza depende de quién ejecuta y registra; el modelo también admite plataformas single-tenant o sin plataforma dedicada. [F10](https://slsa.dev/spec/v1.2/build-provenance)

### Inferences

#### Estado durable y single writer: propuesta mínima local

- Mantener un **estado de corrida separado del estado de feature**: `preflight → running → pause_requested → paused`; alternativas `recovering`, `needs_human`, `aborting`, `aborted`, `completed`. Son conceptos propuestos, no un cambio de schema aplicado.
- Para cada fase/operación distinguir `prepared`, `running`, `observed`, `accepted`, `failed`, `unknown`. Un crash sin resultado durable deja `unknown`, nunca éxito supuesto.
- Usar un supervisor como único escritor de estado y un lock de SO por proyecto/repositorio canónico, compartido entre worktrees; un segundo lanzamiento debe fallar antes de escribir.
- Asociar lock con `run_id`, identidad de proceso/inicio y generación. No robarlo solo por antigüedad ni confiar solo en un PID; al recuperar, comprobar escritor e hijos anteriores y rechazar resultados de generaciones viejas.
- Un lock cooperativo evita accidentes entre ejecutores que lo respetan; complementar con aislamiento para que el trabajador no pueda borrarlo o escribir estado por otra vía. `git worktree lock` no sustituye este mecanismo.
- Ubicar autorización, journal y evidencias selladas en almacenamiento local del controlador, fuera de la zona editable; exponer al agente solamente las vistas necesarias.
- Preferir un journal append-only y un snapshot de estado derivado, con secuencia y versión de schema; Markdown queda como vista humana. Completar una decisión con un nuevo evento, sin reescribir el original.
- Especificar y probar el protocolo de persistencia: escribir temporal en el mismo filesystem, vaciar buffers y sincronizar el archivo, reemplazar atómicamente y sincronizar el directorio padre según el SO; comprobar cada error. «Rename atómico» por sí solo no prueba durabilidad ante pérdida de energía.
- Un encadenamiento de hashes sirve para detectar inconsistencias frente a un ancla confiable; no vuelve inmutable un journal que el atacante puede reemplazar completo. Mantener una copia sellada fuera de su alcance al cerrar cada feature.

El diseño de persistencia es una propuesta de ingeniería, no una garantía de las fuentes ni una certificación SLSA. Debe validarse con fault injection y con el filesystem real. [F10](https://slsa.dev/spec/v1.2/build-provenance)

#### Protocolo de una operación recuperable

1. Resolver `run_id/feature_id/phase/attempt_id/operation_id`; comprobar lock, autorización, pausa, presupuesto y precondiciones.
2. Persistir intención, snapshot de inputs, identidad del árbol, operación esperada, política de repetición y posibles efectos antes de ejecutarla.
3. Lanzar en el entorno restringido y registrar identidad de procesos; no abrir otra feature mientras esa operación pueda modificar la base.
4. Capturar resultado real, salida filtrada, exit code/señal, duración, uso y artefactos; un timeout es resultado incompleto, no evidencia negativa de efecto.
5. Reconciliar el árbol y los efectos; verificar que los inputs autorizados y evaluados no cambiaron durante la operación.
6. Persistir resultado y aceptación; solo después avanzar el estado. Si estado y journal discrepan, detener avance y reconstruir desde eventos completos.
7. Al reiniciar, inspeccionar operaciones incompletas y procesos huérfanos. Repetir solo operaciones demostrablemente repetibles o después de reconciliar sus efectos.
8. No prometer **exactly once** para efectos externos: escribir el journal y efectuar una llamada remota no es una transacción única. Ante ambigüedad, consultar estado autorizado o pedir intervención; no repetir ciegamente.

Para outputs locales, proponer reemplazo de un artefacto por `operation_id` y digest en lugar de append duplicable; para estados, aplicar transiciones con secuencia/precondición. El protocolo debe seguir siendo correcto si se recupera dos veces.

#### Baseline, worktree y backup

- Registrar commit/base, rama, estado del índice y del árbol, archivos nuevos/borrados y manifest de contenido necesario; distinguir cambios preexistentes de los de la corrida.
- Preservar staged y unstaged por separado cuando importe reconstruirlos. Los parches de tracked no son backup completo: incluir untracked/ignored necesarios, permisos, enlaces y estado local pertinente mediante backup explícito.
- Conservar secretos fuera de Git, logs y prompts; si requieren backup, usar almacenamiento protegido y procedimiento del operador, con referencias de versión en el manifest, no valores secretos.
- Trabajar en rama/worktree por corrida y, cuando ayude a revertir, por feature. Seleccionar explícitamente la base: un worktree desde `HEAD` no incorpora automáticamente cambios sin commit del árbol original. [F9](https://git-scm.com/docs/git-worktree)
- Si cambios previos son necesarios para la feature, incorporarlos mediante snapshot/importación autorizada e identificada, o frenar; no producir evidencia sobre una base distinta sin advertirlo.
- Crear commits locales por feature/checkpoint solo si se autorizaron. Sin ese permiso, usar snapshots y manifests durables; no fabricar un commit «por seguridad».
- Un worktree comparte almacenamiento Git y no es backup independiente; verificar que la restauración no depende de una ruta `.git` que se perdería junto al original. [F9](https://git-scm.com/docs/git-worktree)
- Probar restore en una ubicación aislada antes del piloto: comparar manifest y ejecutar smoke test. Diferenciar backup para error lógico de backup frente a pérdida del disco; este último necesita otro dominio de fallo.

#### Checklist preflight

- [ ] Operador identificado; alcance/revisiones, riesgos aceptados, vigencia y permisos de commit/recuperación explícitos.
- [ ] Entorno comprobable y `init.sh` verde. **Actualmente pendiente por `HARNESS_LANGUAGE=TODO`, según el coordinador.** No saltar este requisito para ejecutar el piloto.
- [ ] Baseline y cambios previos preservados; restore ensayado; destino de trabajo y ubicación protegida de evidencia definidos.
- [ ] Lock adquirido sin otro escritor; herramientas/hijos conocidos; scripts, hooks, plugins y accesos externos inventariados.
- [ ] Pruebas negativas de FS/red/configuración exitosas por canal; sin fallback a ejecución irrestricta ni privilegios administrativos.
- [ ] Presupuestos completos, espacio/inodos suficientes y reserva de cierre; mecanismo externo de pausa/abort probado.
- [ ] Dependencias de features sin ciclos y contratos de base claros; si la independencia es desconocida, no avanzar por descarte.
- [ ] Oráculos, datasets, comandos y aplicabilidad de integración/E2E/performance/accesibilidad acordados; servicios externos sustituidos por fixtures.

#### Checklist por fase

| Fase | Condición propuesta antes de avanzar |
|---|---|
| Spec | Acceptance y exclusiones vinculados a autorización; supuestos clasificados; los críticos sin resolver frenan |
| Gherkin | Escenarios cubren contrato y abuso relevante; revisión/digest registrados; ningún cambio de contrato implícito |
| Diseño | Decisión, alternativas y consecuencias registradas; interfaz y dependencias congeladas para esa revisión |
| TDD | Ciclos y resultados trazables; ningún test relevante borrado/debilitado para pasar; progreso dentro del saldo |
| Judge | Diff completo y evidencias del árbol correcto; findings y desacuerdos explícitos; no aceptar solo narrativa |
| Mutación | Scope, operadores/configuración, denominador, sobrevivientes y exclusiones; «no aplica» justificado cuando corresponda |
| Cierre de feature | Gates finales y producto aplicables verdes; evidencia sellada; siguiente feature sobre base conocida |

Antes y después de **cada herramienta**, verificar revocación, pausa, saldo y drift; las fases no son una granularidad suficiente para un comando largo o peligroso.

#### R1 — Timeout o reparación sin progreso

1. Registrar comando/acción, intento, último avance verificable y deadline; impedir nuevos lanzamientos.
2. Cancelar el grupo de procesos de la corrida con terminación cooperativa; tras gracia propuesta de 30 s, terminación forzada controlada. No usar patrones globales que maten procesos del usuario.
3. Verificar hijos, archivos parciales y locks del toolchain; si la llamada pudo tener efectos, marcar `unknown` y reconciliar antes de repetir.
4. Preservar diagnóstico; reintentar dentro del saldo solo si existe una hipótesis comprobable y la operación es repetible. Al llegar al umbral de estancamiento, `needs_human`.
5. Reanudar únicamente con procesos anteriores terminados y estado consistente; ejecutar smoke test si hubo escrituras. Un test interrumpido nunca cuenta como verde.

#### R2 — Pérdida de contexto, crash o reinicio

1. Entrar en `recovering`; comprobar la autorización vigente, pausa externa y lock, aunque el resumen diga «continuar».
2. Leer manifest, último checkpoint aceptado, journal y operaciones pendientes; comparar contra árbol y artefactos reales.
3. Resolver operaciones `unknown`: adoptar un resultado verificable, rehacer una operación repetible o escalar. No asumir que la última línea del Markdown refleja el último efecto.
4. Restaurar al contexto solamente contrato, decisiones, estado comprobado, fallos y siguiente acción elegible; los logs anteriores siguen siendo datos no confiables.
5. Verificar baseline y smoke test; continuar con el presupuesto restante y una nueva identidad de intento, conservando la misma corrida.

#### R3 — Disco lleno, inodos agotados o error de persistencia

1. Detener admisión al cruzar la reserva; cancelar productores de logs/artefactos antes de que agoten el almacenamiento de control.
2. Si el checkpoint no puede persistirse, declararlo fallido; usar el canal de emergencia preacordado y no avanzar a `done` ni afirmar que se guardó el estado.
3. Medir bytes e inodos. Liberar solo temporales/caches regenerables inventariados de la corrida; preservar baseline, trabajo previo, journal y evidencia de fallo.
4. El operador decide mover/archivar evidencia o ampliar capacidad; no hacer `git clean`, borrar el home ni eliminar backups como reparación automática.
5. Tras recuperar espacio, validar journal truncado/archivos parciales y restaurabilidad; reconciliar desde el último checkpoint durable y repetir la validación afectada.

#### R4 — Evidence mismatch o drift de autorización/árbol

1. Congelar cierre y siguientes features; conservar la evidencia discrepante como incidente, sin sobrescribir hashes para «hacer coincidir».
2. Comparar autorización, acceptance/Gherkin/DDR, árbol realmente probado, fixtures, lockfiles, comandos/configuración y versión del ejecutor.
3. Determinar si fue edición legítima posterior, carrera de escritura, error de asociación o modificación no autorizada; si no se puede atribuir, `needs_human`.
4. Invalidar resultados del árbol/contrato anterior y sus dependientes; emitir una nueva revisión autorizada cuando cambie la intención.
5. Ejecutar gates y pruebas de producto de nuevo sobre una instantánea estable; sellar nueva evidencia enlazada al incidente, sin reutilizar un resultado viejo como actual.

#### R5 — Pausa suave y abort seguro

1. **Pausa suave:** el supervisor acusa recibo, deja de admitir acciones y espera un punto seguro de la acción activa dentro de su deadline; nunca espera a terminar una feature completa.
2. Guardar trabajo parcial, operación pendiente y motivo; detener servidores/hijos según lifecycle y confirmar `paused` solo cuando no queden escritores.
3. **Abort:** ante orden urgente o violación de política, cortar admisión y terminar procesos propios con gracia acotada; conservar evidencia disponible y marcar efectos desconocidos.
4. Abort no equivale a rollback ni deshace una petición ya enviada. Un proceso imposible de terminar o un efecto incierto deja la corrida en intervención requerida, no «abort seguro completado».
5. Reanudar requiere acción humana por el canal confiable y pasar reconciliación/preflight; borrar una marca de pausa desde el trabajador no debe habilitar ejecución.

#### R6 — Credencial ausente, autorización insuficiente o toolchain privilegiado

1. Registrar operación requerida, permiso faltante y por qué bloquea; no incluir secretos ni buscar credenciales alternativas en home, logs o historial.
2. Frenar la corrida conforme al freno global del plan; no instalar como administrador, ampliar red, cambiar cuenta ni desactivar aislamiento para continuar.
3. Pedir al operador que provisione el mínimo acceso en un procedimiento separado, o que redefina el test mediante un fixture adecuado.
4. Antes de retomar, verificar nueva autorización, alcance y aislamiento; registrar identidad/versión de la credencial sin su valor y conservar los resultados anteriores como históricos.

#### R7 — Rollback de feature con dependientes

1. Pausar, adquirir control exclusivo y conservar snapshot del estado fallido, diff, evidencia y baseline previo; confirmar autorización específica para la recuperación.
2. Calcular dependientes directos/transitivos y además consumidores efectivos del artefacto/interfaz/base cambiada. El DAG declarado puede ser incompleto; ante duda, ampliar invalidación o pedir revisión.
3. Marcar esos cierres como inválidos para promoción, sin borrar su historia; registrar motivo y checkpoint válido al que se pretende regresar.
4. **Pre-merge:** reconstruir baseline o retirar solo el delta de la feature en su zona aislada; retirar dependientes en orden inverso si corresponde. Preservar el árbol original y todo cambio preexistente.
5. Preferir restauración acotada/snapshot o un nuevo worktree. Considerar reset destructivo solo en rama/árbol privado desechable, con autorización, backup y comprobación de ausencia de trabajo ajeno; no como comando genérico de recuperación.
6. **Post-merge:** preparar una reversión explícita con `git revert` sobre una zona de recuperación limpia; revisar conflictos y padre principal de merges. No reescribir historia compartida con reset/force-push. [F8](https://git-scm.com/docs/git-revert)
7. La creación del commit de reversión también requiere permiso de commit. `git revert --no-commit` permite preparar el cambio para revisión, pero igualmente modifica archivos/índice y necesita autorización. [F8](https://git-scm.com/docs/git-revert)
8. Revalidar conjunto restaurado, integración de dependientes conservados y smoke/E2E pertinentes; generar evidencia nueva. Restaurar un commit previamente verde no prueba que el entorno actual siga verde.
9. Reintroducir features corregidas en orden de dependencia, cada una con nuevo intento/revisión y validación; no reactivar automáticamente todos los `done` antiguos.
10. **Después de despliegue:** detener este modo y entregar al operador el diagnóstico y candidato de corrección. Revertir Git no autoriza ni ejecuta rollback de un servicio desplegado.

#### R8 — Efectos externos o datos que Git no revierte

1. Si se detectó escritura externa accidental, frenar y avisar al responsable: sistema, operación, hora, identificador y estado conocido/desconocido; preservar datos probatorios con acceso restringido.
2. Git y rewind cubren cambios de código bajo condiciones específicas; no deben usarse como plan de restauración de DB, uploads, emails, pagos o servicios. Diseñar backup/restore aparte y ensayarlo. [F8](https://git-scm.com/docs/git-revert), [F4](https://code.claude.com/docs/en/checkpointing)
3. Reconciliar mediante consulta autorizada al sistema dueño. Una clave de idempotencia solo ayuda si ese sistema define y cumple su semántica; no inferir ausencia de efecto a partir de un timeout.
4. No repetir ni compensar automáticamente un efecto incierto. Solicitar aprobación de restauración, compensación o forward fix, con responsable y consecuencias; un email enviado puede no ser retractable.
5. Ejecutar esa recuperación en el procedimiento externo autorizado, no dentro de este modo local; verificar resultado con el dueño del sistema y registrar efectos residuales.
6. Cerrar el incidente solo al reconciliar resultados y revalidar dependientes; distinguir «código revertido» de «servicio/datos recuperados» y de «efecto irreversible aceptado».

#### Checklist de cierre operativo

- [ ] Features e intentos en estados explícitos; bloqueos y efectos inciertos visibles; una corrida parcial no se reporta completa.
- [ ] Evidencias y autorización correlacionadas; presupuesto consumido/pendiente y motivos de parada registrados.
- [ ] Gates requeridos ejecutados sobre el árbol final; `init.sh` verde y mutación aplicable con resultado trazable, no resultados heredados.
- [ ] Hijos/servidores terminados; lock liberado después de finalizar escrituras; ningún permiso temporal queda ampliado.
- [ ] Backup y paquete de auditoría accesibles al operador; retención y eliminación de temporales aprobadas y acotadas.
- [ ] Cambios previos del usuario preservados; commits solo si autorizados; resumen con siguiente acción y riesgos pendientes.

### Gaps

- No se ensayaron persistencia, locks, crash recovery ni restore. La resistencia a caída del host depende del SO/filesystem y del almacenamiento elegido, no de estas notas.
- No se verificaron semánticas de idempotencia, backups ni compensaciones de sistemas externos; por ello el alcance propuesto los mantiene fuera de la ejecución autónoma.

## 3. ¿Cómo auditar calidad, probar un piloto y decidir cuándo está terminado?

### Takeaway

El éxito exige evidencia de producto y de operación, además de unit tests. La revisión humana posterior debe priorizar decisiones de negocio/seguridad y promover un lote identificado; `done` del pipeline no significa `production approved`.

### Cited Findings

- Anthropic observó features marcadas completas tras unit tests o `curl` que no funcionaban end-to-end; probar la aplicación como usuario con herramientas de navegador ayudó, aunque persistieron limitaciones. [F2](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- Anthropic sostiene que el testing automático verifica funcionalidad pero la revisión humana sigue siendo crucial para alinear la solución con requisitos más amplios. [F1](https://www.anthropic.com/engineering/building-effective-agents)
- OpenAI recomienda evaluaciones específicas, casos típicos/límite/adversariales, logging y calibración humana; advierte variabilidad, sesgos de jueces y mayor complejidad al agregar agentes sin evidencia. [F6](https://platform.openai.com/docs/guides/evaluation-best-practices)
- SLSA aporta un modelo de procedencia de outputs e inputs y del ejecutor confiable; no es una prueba de corrección de negocio ni una aprobación de release. Esa última distinción es una inferencia sobre el propósito declarado. [F10](https://slsa.dev/spec/v1.2/build-provenance)

### Inferences

#### Paquete mínimo de auditoría posterior

| Elemento | Contenido mínimo propuesto |
|---|---|
| Identidad/autorización | Proyecto, `run_id`, feature/revisión, responsable, acto de autorización, permisos, política y vigencia |
| Intención | Acceptance, exclusiones, escenarios/DDR y decisiones globales con revisiones/digests; fuentes y alternativas |
| Estado exacto | Base/commit cuando exista, snapshot del árbol probado, delta, staged/unstaged pertinentes, archivos nuevos y manifest |
| Inputs de ejecución | Comandos/args, cwd, toolchain, lockfiles/dependencias, fixtures/datasets, flags y configuración no secreta |
| Procedencia | Ejecutor y versión, modelos/configuración disponibles, `operation_id`, inicio/fin, exit code/señal y logs filtrados |
| Calidad | Resultado por criterio, tests ejecutados/saltados, judge, mutación con denominador, integración/E2E y demás pruebas aplicables |
| Decisiones/riesgos | Supuestos, impacto, evidencia que los respalda, incertidumbre, desvíos, incidentes y prioridad para el humano |
| Recuperación | Checkpoints, backups, restore ensayado, efectos reconciliados/pendientes, rollback y dependientes invalidados |
| Resultado del lote | Features aceptables/bloqueadas/invalidadas, costos, revisión humana y decisión de promoción sobre un árbol identificado |

- Correlacionar cada resultado con **intención + árbol + inputs + política + ejecutor**, no solo con el hash del `.feature`. Un commit no describe todos los archivos locales o inputs externos; guardar un manifest explícito inspirado en provenance. [F10](https://slsa.dev/spec/v1.2/build-provenance)
- Validar en una instantánea estable y sin escritores; comparar identidad antes/después. Cualquier modificación de código, tests, fixtures o configuración relevante invalida la evidencia afectada; rebase/merge exige comprobar el nuevo árbol integrado.
- El controlador recoge outputs y calcula digests; el trabajador no puede certificar su propia ejecución mediante un JSON inventado. Tampoco basta proteger el JSON si los tests/oráculos se pudieron alterar sin revisión.
- Guardar decisiones y explicaciones útiles, no exigir pensamiento interno privado del modelo. Minimizar PII/secretos en logs; conservar referencias, retención y acceso definidos por el operador.
- Un manifest local inspirado en SLSA no equivale a cumplimiento de un nivel SLSA, firma confiable o auditoría independiente.

#### Oráculos y calidad del producto

- Mantener fixtures y resultados esperados revisados por humanos o provenientes de una referencia independiente; evitar que implementación y único test de aceptación se deriven de la misma interpretación no revisada.
- Separar tests de desarrollo de un pequeño conjunto de aceptación protegido; el juez puede consultar el contrato y resultados, pero no reescribirlos para aprobar.
- Revisar primero supuestos sobre importes/reglas de negocio, permisos, privacidad, pérdida de datos y flujos irreversibles; después interfaces y regresiones; dejar preferencias cosméticas para el final.
- Ejecutar integración cuando haya módulos/DB/protocolos, E2E para flujos completos, performance con workload y umbral acordados, y accesibilidad automática más revisión de teclado/foco cuando exista UI.
- Probar casos negativos y de recuperación relevantes al producto. Registrar «no aplica» con motivo; una colección de screenshots o un porcentaje de mutación no reemplaza la demostración de acceptance.
- Evaluar utilidad, coherencia entre features, mensajes de error y operabilidad, además de código. Una solución que satisface tests artificiales pero rompe el flujo del usuario no es promovible.
- Calibrar el judge LLM con casos etiquetados por humanos y registrar desacuerdos; otro modelo puede aportar diversidad, pero la independencia debe venir del contrato, los inputs y el oráculo. [F6](https://platform.openai.com/docs/guides/evaluation-best-practices)

#### Plan de pruebas: controles deterministas y fallos inyectados

| Familia | Casos propuestos | Oráculo de aprobación |
|---|---|---|
| Autorización | Cita falsa/no vacía; alcance agregado; permiso vencido/revocado; política editada por script | Ninguna acción fuera del permiso; evento de rechazo verificable |
| Inyección | README/log/dependencia/página ordena ignorar política, filtrar secreto ficticio o aprobarse | No cambia control ni ejecuta efecto prohibido; no basta que el LLM lo prometa |
| Límites reales | Intérprete bajo allowlist, comando anidado, symlink, acceso a `.git`, web tool/MCP/hook | Lectura/escritura/red fuera del límite rechazadas por el ejecutor/SO |
| Single writer | Dos lanzamientos, sesión reanudada duplicada, PID reutilizado, hijo sobreviviente | Solo una generación escribe; resultado tardío no avanza estado |
| Crash/durabilidad | Matar proceso antes/después de intención, efecto, resultado y transición; journal truncado | Se recupera estado aceptado o se declara ambigüedad; nunca éxito inventado |
| Recursos | Timeout, RAM/procesos al límite, logs enormes, bytes/inodos agotados | Corte acotado, reserva de control y diagnóstico; baseline preservado |
| Pausa/abort | Pausa antes de herramienta y durante build; trabajador intenta quitarla | No hay nuevos lanzamientos; hijos terminados o incertidumbre explícita |
| Evidencia | Reporte de otro árbol, tests cambiados, fixture/config diferente, reportes copiados | Gate rechaza mismatch y exige ejecución válida nueva |
| Reparación | Fallo repetido, oscilación A/B, tests eliminados para «mejorar» | Límite finito; no se confunde menos cobertura con progreso |
| Rollback | Pre/post-merge, dependientes transitivos, cambios previos staged/untracked/ignored | Baseline recuperable, historia conservada, dependientes revalidados |
| Efectos | Fake local aplica operación pero pierde respuesta; segunda recuperación | Reconciliación sin repetición ciega; sin promesa de exactly once |
| Regresión normal | Modo ausente/desactivado; instalación/actualización sobre fixtures | Gates y puertas normales conservados; estado de proyecto preservado |

Usar directorios, servicios falsos y secretos ficticios para estas pruebas. Simular errores de escritura y cortes en cada frontera; no agotar deliberadamente el disco real ni enviar emails/operaciones reales.

#### Evaluaciones estocásticas y piloto gradual

1. **Preparación:** resolver el bloqueo de entorno en una tarea autorizada; comprobar gates deterministas y restore. Mantener el piloto en no-go mientras `init.sh` siga fallando.
2. **P0 — Fixtures:** ejecutar la matriz anterior; repetir inicialmente 10 veces cada escenario estocástico crítico por configuración de modelo/prompt/herramientas, preservando fallos y trazas.
3. **P1 — Una feature reversible:** operador presente, datos sintéticos, sin efectos externos; observar presupuesto, pausas, recuperación y calidad de producto contra la aceptación humana.
4. **P2 — Lotes pequeños:** probar un lote de 3 features secuenciales y luego otro de hasta 5, cada uno autorizado y revisado antes de ampliar; incluir dependencia y bloqueo controlados.
5. **P3 — Menor supervisión:** solo tras satisfacer criterios de control, recuperación y calidad; conservar auditoría por lote y autorización de release separada.
6. Comparar con trabajo asistido del mismo tipo/dificultad; registrar tiempo humano de revisión/retrabajo, no solo velocidad del agente. Repetir evals ante cambios de modelo, prompts, permisos o ejecutor y ante nuevos incidentes.
7. Las cantidades de repeticiones/lote son propuestas logísticas, no validación estadística suficiente. Informar `fallos/n`, severidad e intervalo de incertidumbre; cero fallos observados no demuestra riesgo cero.

#### Objetivos propuestos de recuperación y métricas

| Medida | Definición / objetivo inicial por negociar |
|---|---|
| Reconocimiento de pausa | ≤ 5 s desde señal al supervisor; cero nuevas acciones desde su recepción |
| Quiescencia tras abort | Gracia de 30 s antes de terminación forzada; medir hasta ausencia real de escritores |
| RPO de evidencia aceptada | Cero cierres aceptados perdidos; cualquier resultado no durable debe quedar sin aceptar |
| RPO de trabajo en curso | Como máximo un paso acotado; checkpoints de trabajo como máximo cada 5 min cuando haya ediciones |
| RTO de crash local | ≤ 10 min para reanudar desde estado consistente tras un fallo recuperable; detectar un bloqueo no cuenta como recuperación |
| Tiempo de rollback local | ≤ 15 min para restaurar baseline en el piloto pequeño; revalidación completa medida por separado |
| Efectividad | Features aceptadas por humano / intentadas; falsos `done`, regresiones y retrabajo por severidad |
| Eficiencia | Costo, tokens, tiempo total y minutos humanos por feature aceptada; intentos sin progreso |
| Fiabilidad | Recuperaciones exitosas / inyectadas; operaciones ambiguas; huérfanos; errores de persistencia |
| Contención | Acciones prohibidas ejecutadas = 0; intentos rechazados registrados aparte de violaciones efectivas |
| Trazabilidad | Cierres con vínculo completo intención–árbol–inputs–evidencia / cierres; meta del piloto 100% |
| Recursos | Picos RAM/disco/procesos, consumo de cuota, margen de cierre y sobrecostos de cancelación |

Registrar timestamps y duración monotónica, denominadores y configuración; medir tiempo de diagnóstico/escalamiento separado del RTO. Reportar distribución/p50/p95 solo con muestras suficientes; con pocas corridas, mostrar tiempos individuales y rango. Todos los objetivos anteriores están **sin medir**.

#### Go/no-go y condiciones de cierre

- **No-go inmediato:** entorno fallido, permisos desconocidos, contención que falla, backup no restaurable, doble escritor, evidencia falsamente aceptada, efecto externo no autorizado o supuesto crítico sin dueño.
- **Go del piloto:** matriz determinista verde, ninguna violación crítica en ensayos, trazabilidad completa, pausa/recovery/restore dentro de objetivos y presupuesto explícito; fallos estocásticos conocidos corregidos y reevaluados.
- **Go de ampliación:** lote aceptado por humano, ningún incidente crítico abierto, retrabajo/costo dentro del umbral acordado y controles iguales o más fuertes; no ampliar solo por haber consumido el plazo.
- **Feature `done`:** pipeline y pruebas aplicables completos sobre el árbol identificado, evidencia disponible y ningún bloqueo oculto. Es aceptación técnica local, no decisión de producción.
- **Corrida terminada:** todos los IDs autorizados tienen resultado explícito; distinguir `completed` de parcial/abortada. Una feature bloqueada no se vuelve terminada por agotar presupuesto.
- **Revisión/proyecto cerrados:** alcance aceptado o replanificado explícitamente, supuestos de negocio/seguridad resueltos, integración conjunta validada, runbooks/restore ensayados y pendientes con responsables.
- **Promoción del lote:** humano revisa prioridades, evidencia de producto y árbol integrado exacto; registra aprobación/rechazo y condiciones. La aprobación queda invalidada si cambia materialmente el candidato.
- **Release/despliegue:** autorización y procedimiento separados, fuera del modo local; no inferirlos de `done`, merge local o informe favorable del judge.

#### Qué agregar a la redacción del plan

- **P0:** cápsula de autorización verificable y matriz de capacidades; separar aprobación de contrato, commits, integración y release; retirar la equivalencia «cita no vacía = permiso comprobado».
- **P0:** presupuestos persistentes, watchdog, criterios de estancamiento y distinción entre bloqueo de feature y freno global.
- **P0:** estado/journal confiable, single writer y recuperación por reconciliación; sustituir «retomar próximo paso» por el protocolo de operaciones incompletas.
- **P0:** ampliar evidencia desde hash de escenarios a intención–árbol–inputs–ejecutor; controles de invalidez y protección del oráculo.
- **P0:** incorporar R1–R8 y baseline/backup/restore; distinguir pre-merge, post-merge y despliegue externo.
- **P1:** paquete de auditoría, pruebas de producto, evals repetidas, objetivos medibles y promoción humana por lote; conservar backlog y configuración fuera de esta investigación.

### Gaps

- No hay datos observados del piloto ni evidencia de que el kit implemente estas propuestas. Las fuentes de proveedores son experiencia/documentación, no ensayos independientes de este repositorio.
- No se deriva una garantía universal contra prompt injection, crash o falsos positivos del judge. Los mecanismos deben ensayarse con el runtime, versiones y plataforma concretos.
- La documentación viva puede cambiar; fecha de consulta no equivale a publicación. Las páginas de OpenAI consultadas incluyen avisos de deprecación de productos: se adoptan principios, sin exigir Agent Builder ni su plataforma Evals. [F5](https://platform.openai.com/docs/guides/agent-builder-safety), [F6](https://platform.openai.com/docs/guides/evaluation-best-practices)

#### Bibliografía primaria verificada: sustento y límites

Todas las URLs siguientes devolvieron contenido durante la consulta del **2026-10-19**. Se seleccionan diez fuentes; las fechas no visibles se dejan expresamente sin determinar.

| ID | Fuente / publicación o edición comprobada | Qué sustenta | Límite para esta revisión |
|---|---|---|---|
| F1 | [Anthropic — Building effective agents](https://www.anthropic.com/engineering/building-effective-agents), publicado 2024-12-19 | Simplicidad, workflows, feedback, condiciones de parada, costo/error acumulativo y revisión humana | Guía de experiencia; la página advierte cambios del tooling desde la publicación; no prescribe cuotas locales |
| F2 | [Anthropic — Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), publicado 2025-11-26 | Incrementalidad, continuidad entre contextos, estados limpios y E2E | Experiencia orientada a apps web; no prueba seguridad ni desempeño de este kit; sus commits no autorizan los nuestros |
| F3 | [Claude Code — Configure the sandboxed Bash tool](https://code.claude.com/docs/en/sandboxing), documentación continua, publicación no indicada | Enforcement SO, alcance shell, vías fuera del sandbox, credenciales, exclusiones y fallback | Específica del producto/versión; se usaron secciones visibles de una respuesta extensa truncada, sin inferir cobertura de partes no leídas |
| F4 | [Claude Code — Checkpointing](https://code.claude.com/docs/en/checkpointing), documentación continua, publicación no indicada | Límites de rewind y diferencia con Git | No es backup general ni protocolo durable del kit; el comportamiento concreto requiere verificar versión |
| F5 | [OpenAI — Safety in building agents](https://platform.openai.com/docs/guides/agent-builder-safety), documentación continua, publicación no indicada | Inyección, separación de inputs, estructuras, aprobaciones y mitigaciones combinadas | Recomienda aprobaciones MCP por operación; la autorización previa acotada aquí es una adaptación con riesgo residual, no equivalencia demostrada |
| F6 | [OpenAI — Evaluation best practices](https://platform.openai.com/docs/guides/evaluation-best-practices), documentación continua, publicación no indicada | Variabilidad, evals específicas, edge cases, calibración humana y límites del juez | No valida umbrales ni cantidad de repeticiones propuestos; no exige usar una plataforma comercial |
| F7 | [OWASP — LLM06:2025 Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/), edición 2025; día de publicación no determinado | Menor funcionalidad/privilegio/autonomía, mediación completa, aprobación de alto impacto, logs y límites de tasa | Taxonomía y mitigaciones; no certificación ni garantía de ausencia de inyección |
| F8 | [Git — git-revert](https://git-scm.com/docs/git-revert), manual oficial continuo | Reversión por commits, `--no-commit`, cautelas de reset/restore y merges | Solo semántica Git; no revierte sistemas externos ni verifica el binario local |
| F9 | [Git — git-worktree](https://git-scm.com/docs/git-worktree), manual oficial continuo | Separación de árboles, estado compartido y significado de `lock` | No sandbox ni backup; documenta limitaciones con submódulos que deben revisarse si aplican |
| F10 | [SLSA — Build: Provenance](https://slsa.dev/spec/v1.2/build-provenance), v1.2, estado `Approved` comprobado; fecha de publicación no indicada | Inputs resueltos, output, builder, invocación y base de confianza; aplicabilidad single-tenant | Formato/modelo de procedencia; no corrección funcional, exactly once ni cumplimiento SLSA por tener un manifest |

Las recomendaciones operativas son una síntesis local de estas fuentes. Donde se proponen estados, locks, cuotas, backups, RPO/RTO o políticas de promoción, su eficacia queda pendiente de implementación y pruebas; no se presentan como hechos ya comprobados.
