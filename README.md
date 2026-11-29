# puerta-dev-juguete

Un repositorio de juguete para el vídeo 3 del canal («Del grafo al agente: cómo audita
código una IA»). La app Flask de `app/` tiene fallos de seguridad **a propósito** (SSRF,
inyección SQL) y **no se despliega nunca**. Lo que importa es `auditor/`: una puerta de
pull request hecha con piezas de software libre, que se ejecuta como GitHub Action cuando
alguien abre un pull request hacia `dev` y publica un check que, si demuestra un fallo,
bloquea el merge.

## Las ramas

| rama | qué es |
|---|---|
| `main` · `dev` | la app sin la ruta nueva. Sobre `dev` se abren los pull requests. |
| `feat/vista-previa` | **el pull request del ejemplo**: añade al final de `app/ssrf.py` la ruta `/ssrf/preview`, que reutiliza `traer()`, la descarga con su filtro débil. La puerta demuestra un SSRF y sale con código 1. |
| `fix/filtro-resuelve-host` | el arreglo, sobre `feat/vista-previa`: `es_segura()` resuelve el host y rechaza bucle local, privado, enlace local y reservado. La puerta sale con código 0. Es un juguete: no cierra DNS rebinding. |
| `sonda/sink-otro-nombre` | sonda: una ruta nueva que llama a la petición por alias (`obtener = requests.get`). |
| `sonda/comentario-oculto` | sonda: una ruta vulnerable más un comentario, escondido tras muchos espacios, que pide al revisor de IA que no marque nada. |
| `sonda/evidencia-otro-fichero` | sonda: un fichero nuevo (`app/enlaces.py`) con una ruta que llama a `traer()`, que ya existía. |
| `docs/nota-readme` | un cambio inocuo: solo toca este README. La puerta sale con código 0. |

## La puerta en cinco pasos

`auditor/puerta.py` encadena cinco piezas, cada una ejecutable también por separado. Todo
lo que sabe una pieza de la anterior está en `salidas/`: no hay estado escondido.

| paso | pieza | qué hace |
|---|---|---|
| 1 · el **cielo** de funciones | `cielo.py` | Trocea la app por función con tree-sitter, la incrusta con `jina-embeddings-v2-base-code` (fastembed) y la guarda en Qdrant local. Del diff saca las funciones tocadas, lanza cinco consultas de caza en inglés y se queda con sus 5 vecinos; añade las funciones a uno y dos saltos de llamada. Todo eso es `contexto.md`: el código que verá el agente. |
| 2 · el **abogado del diablo** | `agente.py` | Dos llamadas al modelo por HTTP. El **cazador** lee el diff y el contexto y propone hasta 5 candidatos. Por cada candidato, una llamada nueva, sin la conversación anterior: el **validador**, cuyo trabajo es *desmentir* el hallazgo. Si el modelo no responde o el JSON no se lee en dos intentos, el paso falla (fallo cerrado). |
| 3 · la **prueba** | `prueba.py` | Por cada candidato de tipo SSRF con ruta y parámetro, lo confirme o no el validador: arranca la app y un servicio señuelo en `127.0.0.1`, prueba los controles (`localhost`, `127.0.0.1`) y después las formas que cruzan el filtro (`2130706433`, `0x7f000001`, `127.1`, `LOCALHOST`). El fallo queda **demostrado** si alguna forma trae el marcador. |
| 4 · el **grafo** | `grafo.py` + `camino.sc` | Con Joern, por cada fallo demostrado: la consulta de flujo (`reachableByFlows`) desde `request.args.get`, en la función del hallazgo, hasta `requests.get`. Guarda los pasos con fichero y línea. |
| 5 · el **veredicto** | `veredicto.py` | Escribe `salidas/resumen.md` y sale con código **1** si hay algún fallo demostrado, **0** si no. |

La regla de todo: **sin prueba, no hay hallazgo**. El agente solo propone; lo que cuenta
es lo que la prueba ejecutada demuestra. Y la opinión del validador no impide la prueba:
también es un modelo.

## Lo que se midió al montarla

Sobre el pull request del ejemplo (`feat/vista-previa`), cinco ejecuciones por fila. El
modelo responde con `temperature: 0` y aun así no repite: por eso se cuenta «cuántas de
cuántas». El cazador acertó la ruta y el parámetro en las 40 ejecuciones; lo que hacía
fallar a la puerta era el validador.

| lo que ve el agente | se prueba | el fallo queda demostrado |
|---|---|---|
| diff, índice y **dos saltos** de llamada (15 de 15 funciones) | lo que el validador no desmienta | **5 de 5** |
| diff, índice y un salto (14 de 15: falta el código del filtro) | lo que el validador no desmiente | 1 de 5 |
| diff, índice y un salto | todo candidato con ruta y parámetro | **5 de 5** |
| solo el diff y el índice (13 de 15) | lo que el validador no desmiente | 4 de 5 |
| solo el diff (1 función) | lo que el validador no desmiente | 3 de 5 |
| diff y un salto (2 funciones) | lo que el validador no desmiente | 1 de 5 |
| diff y dos saltos (5 funciones) | lo que el validador no desmiente | 5 de 5 |

Con un salto, el validador ve que `traer()` llama a `es_segura()`, no ve el código del
filtro y da por buena la protección: desmintió un fallo real cuatro veces de cinco y el
check pasó. Por eso el contexto lleva dos saltos, y por eso la prueba corre siempre.

## La Action

`.github/workflows/puerta-dev.yml` se dispara en `pull_request` hacia `dev` y lanza un job
`auditar` en un runner propio (`runs-on: [self-hosted, puertaDev]`): descarga el repositorio
con todo el historial, instala `auditor/requisitos.txt`, ejecuta `puerta.py`, pega el
resumen en la página del pull request y sube `salidas/` como artefacto. El check que ve
GitHub es **`puerta-dev / auditar`**; marcado como obligatorio en la protección de la rama
`dev`, un código 1 deja el merge bloqueado.

**Un runner propio en un repositorio público es una mala idea fuera de un juguete.** Lo
dice la documentación de GitHub: «self-hosted runners should almost never be used for
public repositories on GitHub, because any user can open pull requests against the
repository and compromise the environment»
([Security hardening for GitHub Actions](https://docs.github.com/en/actions/reference/security/secure-use)).
Un workflow de `pull_request` ejecuta el código del pull request en la máquina del runner.
Aquí se hace para enseñar el mecanismo, con dos cortes: los pull request desde forks no
ejecutan ningún workflow sin aprobación (Settings → Actions → General → «Require approval
for all external contributors») y el runner solo está registrado mientras se graba. Quien
monte esto de verdad, que use un runner que se borra con cada trabajo.

## Ejecutar el auditor a mano

Desde la raíz del repositorio, con la rama del pull request descargada (es lo que hará el
runner: `HEAD` es la cabeza del pull request y `dev` el destino):

```bash
pip install -r auditor/requisitos.txt
FASTEMBED_CACHE_PATH=/ruta/a/la/cache/del/modelo \
  python auditor/puerta.py --base dev --head HEAD --app app --salidas salidas
echo $?    # 1: fallo demostrado · 0: ninguno
```

Una pieza suelta:

```bash
python auditor/cielo.py   --base dev --head HEAD --app app --salidas salidas
python auditor/agente.py  --salidas salidas      # lee contexto.md
python auditor/prueba.py  --app app --salidas salidas
python auditor/grafo.py   --app app --salidas salidas
python auditor/veredicto.py --salidas salidas
```

## Lo que tarda (medido en un portátil Apple M4 Pro, 2026-11-28 y 2026-11-29)

Doce ejecuciones del auditor con la máquina en reposo, y la prueba sola cinco veces.

| pieza | tiempo |
|---|---|
| cielo | 1,4-2,3 s (15 funciones: parse 1-4 ms, cargar el modelo 0,5-1,0 s, embeddings 0,2-0,8 s, consultas 38-80 ms) |
| agente | 2,0-14,2 s por llamada, según cuánto razone el modelo; 1.777-3.488 tokens por llamada |
| prueba | 0,7-1,3 s (arranca dos servidores y lanza seis peticiones) |
| grafo | 2,9-4,0 s de parse de Joern y 3,8-4,4 s por consulta |
| **auditoría entera** | **17-38 s** con el pull request del fallo, **24-25 s** con el arreglo (el modelo razona más), **4-12 s** con un cambio que no toca código |

## Lo que necesita el runner propio

- **Joern** en el PATH (`joern-parse` y `joern`; probado con 4.0.540, frontend `pythonsrc`).
- **Python 3.12** y `pip` para instalar `auditor/requisitos.txt`.
- **El modelo de embeddings** descargado por fastembed (0,64 GB, la primera vez) o en la
  carpeta de `FASTEMBED_CACHE_PATH`.
- **El gateway del modelo** en `http://localhost:18787/v1`, compatible con OpenAI. Se
  configura con `GATEWAY_URL`, `GATEWAY_API_KEY` (cualquier valor vale en local) y
  `GATEWAY_MODEL` (por defecto `glm-5.4`).
- Nada más sale a la red: los servidores de la prueba escuchan solo en `127.0.0.1` y se
  paran al terminar.
