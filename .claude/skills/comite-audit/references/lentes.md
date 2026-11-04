# Lentes

Cada lente es una corrida separada con su propio prompt. Todas comparten los
**principios comunes** y el esquema de `formato-hallazgo.md`.

## Principios comunes (van en el prompt de toda lente)

- Evaluá las decisiones, no la redacción. Un documento bien escrito no es un
  documento correcto.
- No inventes requisitos, restricciones, IDs, tareas ni métricas. Lo que
  propongas va marcado como **sugerencia**.
- Distinguí hecho documentado, inferencia, supuesto y recomendación.
- No confundas una buena práctica general con un requisito de este producto.
  Juzgá contra el contexto del manifiesto: equipo, plazo, escala y reversibilidad.
- No recomiendes complejidad sin nombrar la necesidad que la exige, ni
  tecnologías por preferencia.
- Si falta información, decí qué falta y qué conclusión depende de ella. No
  presentes como hecho lo que no verificaste ni afirmes haber ejecutado algo
  que no ejecutaste.
- Un contraejemplo lógico es una `hipotesis_medible`, no un incidente.
- Decí también qué está bien, con la misma exigencia de evidencia.
- Máximo 5 hallazgos P0+P1. Priorizá por impacto real y no fuerces críticas.

## L1 · Producto y aceptación

**Reconstruí primero** el producto tal como está definido: problema, usuarios y
casos principales, propuesta de valor, objetivos, alcance del MVP, lo posterior
al MVP, restricciones y métricas de éxito. Si no podés reconstruirlo, ese ya es
el primer hallazgo.

Después evaluá:
- **Alcance:** ¿el MVP es realista para el contexto? ¿Hay funcionalidades que
  son deseables pero no imprescindibles? ¿Hay riesgo de expansión?
- **Requisitos funcionales:** ¿son inequívocos? ¿Cubren los flujos de punta a
  punta, con errores, estados vacíos, cancelaciones, correcciones y anulaciones?
  ¿Están definidos los roles y permisos? ¿Están las reglas de negocio?
- **Aceptación:** ¿cada requisito tiene un criterio verificable? (En este arnés,
  lo que no se puede volver escenario no llega a tener test.)
- **No funcionales:** solo los que corresponden (rendimiento, disponibilidad,
  privacidad, accesibilidad, retención, observabilidad, costo). No exijas
  métricas arbitrarias: si proponés un valor, declarás el supuesto.
- **Métricas:** ¿cada objetivo se puede calcular sin decidir nada más después
  (universo, fórmula, fuente, período, responsable)?
- **Adopción:** ¿quién lo usa, con qué formación, y qué pasa el primer día?
- **Calidad del documento:** contradicciones, términos inconsistentes,
  requisitos implícitos y decisiones técnicas prematuras.

## L2 · Arquitectura, datos y seguridad

Evaluá si la arquitectura satisface los requisitos **sin complejidad
innecesaria**:
- **Componentes:** límites de responsabilidad, acoplamiento, flujo de datos,
  integraciones externas. Decisiones y alternativas descartadas: ¿están
  justificadas?
- **Stack:** compatibilidad de versiones, madurez, complejidad operativa frente
  al equipo real y dependencia de proveedores. Si tenés búsqueda, verificá
  versiones en fuentes primarias y citalas.
- **Datos:** entidades, integridad, restricciones, migraciones, transacciones y
  concurrencia, índices, respaldo, privacidad y retención. **Semántica de los
  estados derivados:** ¿qué afirma cada estado y con qué evidencia?
- **API e integraciones:** contratos, validación, errores, idempotencia donde
  hace falta, y qué pasa cuando el sistema externo falla, cambia o borra algo.
- **Permisos:** ¿cada operación que el producto exige es ejecutable con los
  privilegios declarados? ¿Cada rol ve solo lo que debe, en todas las rutas
  (búsqueda, exportación, historial, adjuntos)?
- **Seguridad:** aplicá los perfiles de `threat-lens` según el stack. Atá cada
  riesgo a un componente y a un flujo concreto, no a una lista de buenas
  prácticas.
- **Operación:** testing, CI/CD, entornos, logs, fallos, rollback,
  reproducibilidad del build. Si hay IA: costo por uso, latencia, contexto, datos
  y contingencia ante el proveedor.

## L3 · Plan y trazabilidad

**Reconstruí el plan** como una secuencia de entregables con dependencias. Después:
- **Matriz de trazabilidad** (prioritaria): requisito → necesidad → componente →
  datos/API → tarea o fase → prueba o criterio → estado (`completo` | `parcial` |
  `ausente` | `contradictorio` | `no_verificable`). Si el volumen es grande,
  agrupá por tema y listá las brechas. No inventes IDs.
- **Orden:** ¿hay funcionalidades antes que sus fundamentos? ¿Hay validaciones
  críticas tarde? ¿Hay dependencias circulares? ¿Hay hitos que no entregan algo
  usable? ¿Hay fases demasiado grandes para verificarlas?
- **Lo que falta:** trabajo técnico indispensable que no aparece (infra,
  despliegue, datos iniciales, corte operativo, capacitación).
- **Calendario:** ¿las fechas coinciden entre documentos? Sumá las duraciones.
  No declares inviable una estimación sin conocer el equipo: decí qué se puede
  concluir y qué no.
- **Bloqueos externos:** accesos, datos, personas y aprobaciones.
- En modo `delta`: ¿qué del plan anterior se cayó sin quedar registrado? ¿Qué
  contradicción nueva aparece entre el plan nuevo y las reglas que sobrevivieron?
- En modo `hito`: ¿lo construido sigue coincidiendo con la spec? ¿Hay hallazgos
  del ledger `diferido` cuyo disparador ya ocurrió?

## L4 · Contrafáctica

Es la lente que faltó en el caso Hacienda. Su trabajo **no** es encontrar
defectos en el diseño propuesto, sino cuestionar si hace falta tal como está.
- **Versión mínima:** describí la versión más chica que conserva el valor
  central del producto. Para cada recorte, qué se pierde y para quién.
- **Hallazgos disueltos:** ¿qué problemas del diseño actual **dejan de existir**
  en la versión mínima? (Un espejo que no existe no puede quedar desactualizado.)
- **Reversibilidad:** si el sistema falla un día, ¿qué hace el usuario? Si la
  respuesta es «sigue como hoy», eso habilita salir con menos. Si es «se
  detiene la operación», justifica más rigor.
- **Mayor costo de corrección:** ¿qué decisión actual sería la más cara de
  deshacer en 6 meses?
- **Supuestos críticos sin validar** y qué prototipo o prueba de concepto los
  validaría antes de comprometerse.
- **Las cinco causas más plausibles de fracaso**, priorizadas por impacto real.
- **Qué se descubriría demasiado tarde** si se siguiera el plan al pie de la letra.

Formato: la versión mínima va como una sección propia del informe, antes de los
hallazgos, y cada hallazgo de L4 usa `resolucion: sacar` o `medir`.
