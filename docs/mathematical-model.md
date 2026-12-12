# Modelo matemático implementado

## Conjunto de pares elegibles

Para una convocatoria se selecciona una instantánea persistida de matching por cada vacante actualmente publicada y perteneciente a una empresa activa. El matching determinista genera una puntuación de compatibilidad `s_ij` en `[0, 100]` y un estado de elegibilidad para cada pareja estudiante-vacante. La optimización conserva únicamente las parejas cuyo estado guardado es `eligible`; las que requieren revisión manual o son no elegibles no entran al modelo.

La puntuación no es una probabilidad de contratación. Los datos de compatibilidad y su explicación se leen desde las ejecuciones de matching seleccionadas, no se recalculan durante la optimización. Si en una ejecución anterior de la misma convocatoria el estudiante o la empresa rechazó una pareja, esa pareja se excluye de la siguiente optimización manual y se informa en los parámetros/resumen guardados.

## Variables y restricciones

Para cada pareja elegible `(i, j)`, se define una variable binaria:

`x_ij ∈ {0, 1}`,

que vale uno si el modelo propone asignar al estudiante `i` a la vacante `j`. Se imponen las restricciones:

`sum_j x_ij <= 1` para cada estudiante `i`,

`sum_i x_ij <= capacity_j` para cada vacante `j`.

La cobertura es `C = sum_(i,j) x_ij`; la suma de compatibilidad es `Q = sum_(i,j) s_ij * x_ij`. El límite superior teórico de asignaciones es `U = min(número de estudiantes de la convocatoria, suma de capacidades de las vacantes disponibles)`.

## Métodos de optimización

### Lexicográfico

1. Maximizar `C`.
2. Solo si la primera fase demuestra optimalidad, fijar `C` a la cobertura óptima encontrada y maximizar `Q` con el tiempo restante del mismo límite global.

Si la primera fase no demuestra optimalidad, no se ejecuta la segunda. Si la segunda fase no completa, se conserva la solución de cobertura óptima de la primera fase; el estado informa que la optimización de compatibilidad no se completó. Una interrupción nunca se presenta como óptima.

### Suma ponderada

Se maximiza:

`w_c * (C / U) + w_s * (Q / (100 * U))`,

donde `w_c` es el peso de cobertura, `w_s` el de compatibilidad, ambos están en `[0, 1]` y deben sumar exactamente uno. Los pesos se guardan con los parámetros de ejecución. Si no existen pares elegibles, el sistema devuelve una solución vacía óptima sin invocar el solver.

## Ejecución y límites

El modelo es de programación lineal entera binaria implementado con Pyomo y el solver HiGHS `appsi_highs`. El límite de tiempo solicitado es de 1 a 120 segundos; el servicio limita la ejecución síncrona a 50.000 pares elegibles. La ejecución persiste método, parámetros, solver, objetivos, estado, asignaciones y las instantáneas de entrada necesarias para consulta histórica.

Los estados distinguen soluciones óptimas, factibles, interrumpidas por tiempo, no factibles y errores/no resolución. Un estado factible o de límite de tiempo no garantiza optimalidad. Las asignaciones son propuestas preliminares y no equivalen a aceptación del estudiante o de la empresa ni a confirmación institucional.

## Frontera de Pareto

El análisis independiente de Pareto optimiza compatibilidad para cada valor entero de cobertura `C`, sujeto a `sum x_ij = C`, y conserva únicamente puntos no dominados en los objetivos `(C, Q)`. Es un análisis exploratorio persistido; no crea asignaciones operativas ni altera la ejecución más reciente.

El análisis usa las instantáneas de matching seleccionadas, capacidades vigentes y exclusiones de parejas rechazadas del optimizador. Solo devuelve puntos certificados como óptimos; si el límite global de tiempo o el tope de niveles impide resolver todos los valores, se guarda como `incomplete` y el frontend lo identifica explícitamente. Las convocatorias con asignaciones confirmadas no admiten este análisis.

## Sensibilidad empírica de pesos

El análisis de sensibilidad recorre entre 2 y 21 valores equiespaciados del peso de cobertura `w_c` en `[0, 1]`, usando `w_s = 1 - w_c`, con la función normalizada de suma ponderada definida arriba. Guarda por punto los pesos, estado del solver, cobertura, suma de compatibilidad, objetivo normalizado y cambios de asignaciones frente al punto anterior certificado.

El análisis es un barrido empírico de preferencias discretas para un modelo entero; no calcula precios sombra ni derivadas marginales. Se marca `complete` solo si todos los puntos muestreados son óptimos. Los puntos factibles o interrumpidos se etiquetan por separado y el análisis incompleto no afirma optimalidad global.

## Comparación de escenarios ponderados

La comparación permite entre 2 y 10 escenarios con nombres y pares de pesos definidos por el usuario. En todos se mantienen fijas las instantáneas de matching seleccionadas, participantes, capacidades, reglas de elegibilidad y parejas rechazadas; solo varían `w_c` y `w_s`, que deben sumar uno. Cada escenario resuelve el mismo objetivo ponderado y reporta estado, objetivos, asignaciones, y cambios simétricos respecto del escenario anterior certificado. Es una comparación exploratoria, se persiste para auditoría y no modifica las asignaciones operativas. El análisis global solo es `complete` si todos los escenarios alcanzan optimalidad.

## Alcance no implementado

CBC no está implementado como solver alternativo. Una vez que alguna asignación de la convocatoria se confirma institucionalmente, se bloquean nuevas optimizaciones y análisis exploratorios para no sugerir alternativas a una decisión final.
