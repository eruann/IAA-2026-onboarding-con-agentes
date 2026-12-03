# Evaluación

La propuesta promete números, no impresiones. Acá viven los sets fijos contra los
que se mide.

| Archivo | Qué mide | Titular |
|---|---|---|
| `rag_questions.yaml` | precisión y recall del retrieval | RAG |
| `informal_network_ground_truth.yaml` | cobertura de la red informal: el grafo que tendría que quedar después de leer las conversaciones de prueba (escrito por otro modelo, GPT) | Grafo |
| `informal_network_conversations.yaml` | las conversaciones de prueba de esa cobertura, en orden | Grafo |
| `knowledge_capture_benchmark.yaml` | qué captura el agente `extract_knowledge` (precisión, recall, criticidad) | Grafo |
| `knowledge_capture_benchmark_gpt.yaml` | lo mismo, con casos escritos por otro modelo (GPT) | Grafo |
| `routing_messages.yaml` | a qué nodo manda el coordinador cada mensaje, según la pantalla | Agentes |
| `baseline/` | el mismo onboarding hecho a mano, con horas registradas | PM |

## Reglas

1. **Los sets se definen antes de correr el experimento.** Si se ajustan después
   de ver los resultados, la medición no vale.
2. El retrieval se mide **aparte** de la calidad de la respuesta: así se puede
   distinguir "no encontró el documento" de "encontró y respondió mal".
3. Las corridas escriben en `eval/runs/` (ignorada por git). En el repo se
   versiona el resumen, no la corrida completa.
4. Estas corridas **gastan plata**: usan un modelo real. No corren en CI; los
   tests marcados `@pytest.mark.llm` quedan afuera a propósito.

## Métricas del TP

- Horas-persona de la organización por ingresante, contra el baseline manual.
- Días simulados hasta completar un conjunto fijo de hitos.
- Precisión/recall del retrieval.
- Cobertura del grafo: nodos y relaciones capturadas contra el ground truth. La
  diferencia con el benchmark de captura: el benchmark prueba la extracción caso
  por caso; la cobertura pasa todas las conversaciones de prueba, en orden, por el
  agente completo (extracción, personas, guardado) y compara el grafo que queda:
  precisión, recall y F1 de las relaciones (una relación guardada dos veces cuenta
  la segunda copia como error). Se mide en el taller de Grafo, "Medir la cobertura"
  (`run_ground_truth`). El seed (`onboarding.seed`) usa el mismo grafo esperado para
  sembrar el grafo informal de la base; la medición no cambia, porque corre sobre un
  grafo aparte que arranca vacío.
- Costo y latencia por interacción (sale de la tabla `llm_calls`).
