# blender-architecture

> Un constructor procedural de casas para Blender inspirado en la experiencia visual de **Tiny Glade**, pero diseñado desde cero para ser controlable mediante IA, parámetros arquitectónicos y MCP.

## 1. Visión

El objetivo del proyecto es crear una experiencia de construcción de casas donde el usuario pueda:

1. Dibujar o definir una casa de forma visual.
2. Modificarla mediante parámetros.
3. Pedir cambios utilizando lenguaje natural.
4. Generar automáticamente paredes, puertas, ventanas, tejados y elementos decorativos.
5. Obtener una escena visualmente atractiva, con estética de diorama/maqueta.
6. Animar la construcción de los elementos.
7. Mantener una representación paramétrica de la casa para poder modificarla posteriormente.

Ejemplo:

> "Crea una casa de 120 m², con dos plantas, tres dormitorios, un salón orientado al sur y un tejado a dos aguas."

El sistema transforma esa intención en una descripción estructurada y posteriormente en geometría Blender.

---

# 2. Objetivos

## MVP

El primer objetivo NO es construir un clon completo de Tiny Glade.

El MVP debe demostrar únicamente que podemos:

* Crear paredes proceduralmente.
* Crear habitaciones.
* Generar automáticamente puertas y ventanas.
* Generar un tejado.
* Aplicar materiales estilizados.
* Generar terreno básico.
* Colocar vegetación.
* Modificar la casa mediante parámetros.
* Ejecutar las modificaciones mediante Python desde Blender.
* Guardar el estado de la casa en una estructura de datos reproducible.

Resultado esperado:

```text
                 ┌──────────────┐
                 │     TEJADO   │
                 └──────┬───────┘
                        │
             ┌──────────┴──────────┐
             │                     │
             │      CASA           │
             │                     │
             │  ┌──────┐ ┌──────┐ │
             │  │SALÓN │ │COCINA│ │
             │  └──────┘ └──────┘ │
             │                     │
             └─────────────────────┘
                    🌳    🌿
```

---

# 3. Principios de diseño

## 3.1 La casa no será una simple malla

La geometría será una representación visual de un modelo paramétrico.

Ejemplo:

```json
{
  "house": {
    "width": 12,
    "depth": 10,
    "floors": 2
  },
  "rooms": [
    {
      "name": "living_room",
      "width": 6,
      "depth": 5
    }
  ]
}
```

La geometría se podrá regenerar a partir de estos datos.

Esto permitirá modificar:

```text
Casa
  ↓
Parámetros
  ↓
Generador
  ↓
Geometría Blender
```

en lugar de modificar directamente los vértices.

---

# 4. Arquitectura

```text
                    USER
                      │
          ┌───────────┴───────────┐
          │                       │
       GUI Blender             IA / LLM
          │                       │
          │                       ▼
          │                      MCP
          │                       │
          └───────────┬───────────┘
                      ▼
                HOUSE MODEL
                      │
             ┌────────┴────────┐
             │                 │
             ▼                 ▼
        Geometry Nodes       Python
             │                 │
             └────────┬────────┘
                      ▼
                 BLENDER SCENE
                      │
          ┌───────────┼───────────┐
          ▼           ▼           ▼
       Materials   Animation   Environment
          │           │           │
          └───────────┴───────────┘
                      ▼
                 FINAL SCENE
```

---

# 5. Tecnologías

## Core

* Blender
* Python
* Geometry Nodes
* Blender Python API

## IA

* Model Context Protocol (MCP)
* LLM compatible con herramientas MCP

## Opcional posteriormente

* OpenAI API
* Claude
* otros agentes MCP
* generación de texturas
* generación de assets

---

# 6. Estructura del proyecto

```text
ai-glade/
│
├── README.md
│
├── blender/
│   ├── addon/
│   │   ├── __init__.py
│   │   ├── operators.py
│   │   ├── properties.py
│   │   ├── panels.py
│   │   └── scene_manager.py
│   │
│   ├── geometry/
│   │   ├── wall.py
│   │   ├── room.py
│   │   ├── roof.py
│   │   ├── window.py
│   │   └── door.py
│   │
│   ├── materials/
│   │   ├── stone.py
│   │   ├── wood.py
│   │   └── roof.py
│   │
│   ├── environment/
│   │   ├── terrain.py
│   │   ├── vegetation.py
│   │   └── props.py
│   │
│   └── animation/
│       ├── construction.py
│       └── vegetation.py
│
├── mcp/
│   ├── server.py
│   ├── tools/
│   │   ├── house.py
│   │   ├── rooms.py
│   │   ├── walls.py
│   │   ├── roofs.py
│   │   └── environment.py
│   │
│   └── schemas/
│       └── house_schema.json
│
├── assets/
│   ├── vegetation/
│   ├── windows/
│   ├── doors/
│   ├── props/
│   └── materials/
│
├── examples/
│   ├── small_house.json
│   ├── medieval_house.json
│   └── cottage.json
│
└── tests/
    ├── test_house.py
    ├── test_rooms.py
    └── test_geometry.py
```

---

# 7. Fase 0 — Preparación

## Objetivo

Conseguir un entorno reproducible.

### Tareas

* Instalar Blender.
* Crear repositorio Git.
* Crear estructura de carpetas.
* Crear addon mínimo.
* Crear escena de prueba.
* Configurar Python.
* Crear sistema básico de logging.
* Crear primer test.

### Resultado

Blender debe poder ejecutar:

```python
create_house({
    "width": 10,
    "depth": 8
})
```

y producir una casa básica.

---

# 8. Fase 1 — Modelo paramétrico

Esta es probablemente la fase más importante.

Crear un `HouseModel`.

## Entidades

```text
House
 ├── Floor
 │    ├── Room
 │    ├── Wall
 │    ├── Door
 │    └── Window
 │
 ├── Roof
 │
 └── Environment
```

## House

```python
House(
    width,
    depth,
    floors
)
```

## Room

```python
Room(
    name,
    x,
    y,
    width,
    depth,
    floor
)
```

## Wall

```python
Wall(
    start,
    end,
    height,
    thickness
)
```

## Roof

```python
Roof(
    type="gable",
    pitch=35
)
```

---

# 9. Fase 2 — Generador de paredes

Primera pieza visual real.

Entrada:

```python
Wall(
    start=(0, 0),
    end=(6, 0),
    height=3,
    thickness=0.4
)
```

Salida:

```text
████████████████████
████████████████████
████████████████████
```

Pero con estética estilizada:

* piedras individuales
* pequeñas irregularidades
* esquinas suavizadas
* variación de tamaño
* pequeñas imperfecciones

## Importante

No generar cada piedra mediante objetos Blender independientes.

Preferiblemente:

```text
Wall
 ↓
Geometry Nodes
 ↓
Stone distribution
 ↓
Single optimized mesh
```

Esto será fundamental para mantener rendimiento.

---

# 10. Fase 3 — Habitaciones

Implementar:

```python
create_room(
    name="living_room",
    x=0,
    y=0,
    width=6,
    depth=5
)
```

El sistema debe generar automáticamente:

* paredes
* suelo
* conexiones con otras habitaciones

Ejemplo:

```text
┌───────────────┬──────────┐
│               │          │
│     SALÓN     │  COCINA  │
│               │          │
├───────────────┴──────────┤
│                          │
│        DORMITORIO        │
│                          │
└──────────────────────────┘
```

---

# 11. Fase 4 — Puertas y ventanas

Las aperturas deben formar parte del modelo paramétrico.

Ejemplo:

```json
{
  "type": "window",
  "wall": "north_01",
  "position": 0.5,
  "width": 1.4,
  "height": 1.2
}
```

Geometry Nodes debe generar:

* apertura
* marco
* cristal
* persiana opcional

La posición debe mantenerse aunque la pared cambie de tamaño.

---

# 12. Fase 5 — Tejados

Implementar inicialmente únicamente:

### V1

* tejado a dos aguas

### V2

* cuatro aguas
* tejado plano
* torre
* tejados múltiples

Parámetros:

```python
Roof(
    type="gable",
    pitch=35,
    overhang=0.5,
    material="wood_tile"
)
```

---

# 13. Fase 6 — Estética

Aquí comienza la transformación de "modelo Blender" a "Tiny Glade-like".

## Materiales

Crear un pequeño lenguaje visual:

```text
STONE
WOOD
PLASTER
ROOF
GLASS
GROUND
GRASS
```

Cada material tendrá variaciones procedurales.

### Piedra

* diferentes tamaños
* rotación aleatoria
* pequeñas variaciones de color
* juntas visibles

### Madera

* vetas
* irregularidad
* piezas ligeramente diferentes

### Tejados

* tejas individuales o instanciadas
* pequeñas variaciones
* bordes suaves

---

# 14. Fase 7 — Terreno

Crear:

```python
Terrain(
    size=50,
    resolution=64
)
```

Características:

* terreno procedural
* pequeñas elevaciones
* caminos
* zonas de hierba
* piedras
* árboles

El terreno deberá poder modificarse sin destruir la casa.

---

# 15. Fase 8 — Vegetación procedural

La vegetación será principalmente instanciada mediante Geometry Nodes.

Tipos iniciales:

```text
Grass
Flower
Bush
Tree
Rock
Mushroom
```

Reglas:

```text
cerca de agua       → vegetación húmeda

cerca de casa       → hierba baja

zona rocosa         → poca vegetación

bosque              → árboles densos
```

Esto permitirá generar automáticamente escenas que parezcan "vivas".

---

# 16. Fase 9 — Animaciones

No intentar animar cada objeto manualmente.

Crear un sistema de eventos.

```text
BUILD_WALL
BUILD_ROOF
ADD_WINDOW
GROW_TREE
LIGHT_WINDOW
```

Ejemplo:

```python
animate(
    event="BUILD_WALL",
    object=wall,
    duration=1.5
)
```

## Construcción

Secuencia:

```text
cimientos
    ↓
paredes
    ↓
ventanas
    ↓
puertas
    ↓
tejado
    ↓
vegetación
    ↓
decoración
```

Cada elemento debe poder reproducir una animación de construcción.

---

# 17. Fase 10 — MCP

Cuando el generador local funcione, añadir MCP.

No empezar por MCP.

Primero:

```text
Python → Blender
```

Después:

```text
MCP → Python → Blender
```

Esto reduce enormemente la complejidad de depuración.

---

# 18. Herramientas MCP iniciales

El servidor debería exponer herramientas de alto nivel.

## House

```text
create_house
delete_house
get_house
modify_house
```

## Rooms

```text
create_room
delete_room
resize_room
move_room
```

## Walls

```text
create_wall
modify_wall
delete_wall
```

## Openings

```text
add_window
remove_window
add_door
remove_door
```

## Roof

```text
create_roof
modify_roof
```

## Environment

```text
create_terrain
add_tree
add_vegetation
add_path
```

---

# 19. Ejemplo de interacción con IA

Usuario:

> Quiero una casa de campo de 100 m².

IA:

```text
create_house(
    width=10,
    depth=10,
    floors=1
)
```

Usuario:

> Añade un salón grande al sur y dos dormitorios al norte.

IA:

```text
create_room("living_room", ...)
create_room("bedroom_01", ...)
create_room("bedroom_02", ...)
```

Usuario:

> Haz el tejado más inclinado.

IA:

```text
modify_roof(
    pitch=42
)
```

Usuario:

> Pon ventanas grandes en el salón.

IA:

```text
add_window(
    room="living_room",
    size="large",
    count=3
)
```

---

# 20. Fase 11 — Comprensión de lenguaje natural

Una vez que MCP funcione, introducir una capa de interpretación.

No permitir que el LLM genere directamente código Blender arbitrario.

Preferir:

```text
Lenguaje natural
       ↓
Intent
       ↓
Structured command
       ↓
Validation
       ↓
MCP
       ↓
House Model
```

Ejemplo:

```json
{
  "action": "resize_room",
  "room": "living_room",
  "width_delta": 1.5
}
```

Esto permite validar las operaciones antes de modificar la escena.

---

# 21. Fase 12 — Restricciones arquitectónicas

Una vez funcionando el sistema básico, añadir validación.

Ejemplos:

* No permitir habitaciones con dimensiones imposibles.
* Evitar paredes superpuestas.
* Detectar puertas sin acceso.
* Detectar ventanas fuera de paredes.
* Detectar escaleras imposibles.
* Mantener superficies coherentes.
* Mantener conexiones entre habitaciones.

Esto convierte el proyecto progresivamente en una herramienta arquitectónica y no solamente visual.

---

# 22. Fase 13 — UI estilo Tiny Glade

Crear una interfaz sencilla dentro de Blender.

Herramientas:

```text
┌─────────────────────────────┐
│ AI GLADE                    │
├─────────────────────────────┤
│ 🧱 Wall                     │
│ 🚪 Door                     │
│ 🪟 Window                   │
│ 🏠 Room                     │
│ 🏡 Roof                     │
│ 🌳 Vegetation               │
│                             │
│       3D VIEWPORT           │
│                             │
│                             │
└─────────────────────────────┘
```

El objetivo es ocultar progresivamente la complejidad de Blender.

---

# 23. Fase 14 — Sistema de estilos

Separar geometría y estilo.

Ejemplo:

```text
House Model
      │
      ├── Medieval
      ├── Cottage
      ├── Modern
      ├── Scandinavian
      └── Fantasy
```

Una misma casa:

```text
10 × 12 m
```

puede visualizarse con diferentes estilos.

---

# 24. Fase 15 — Rendimiento

Objetivo:

```text
100+ edificios
1000+ árboles
10000+ elementos decorativos
```

sin convertir Blender en una presentación de diapositivas.

Principios:

* Geometry Nodes.
* Instancing.
* Collections.
* LOD.
* Evitar objetos individuales innecesarios.
* Generación bajo demanda.
* Ocultar detalles lejanos.
* Cachear geometría.

---

# 25. Roadmap

## Milestone 1 — Procedural House

* [x] Addon Blender
* [x] HouseModel
* [x] Rooms
* [x] Walls
* [x] Roof
* [x] Windows
* [x] Doors

## Milestone 2 — Visual Quality

* [x] Stone (ver [Materiales](#materiales-milestone-2))
* [x] Wood
* [x] Roof tiles
* [x] Terrain (ver [Terreno, vegetación e iluminación](#terreno-vegetación-e-iluminación-milestone-2))
* [x] Grass
* [x] Trees
* [x] Lighting

## Milestone 3 — Animation

* [x] Wall construction (ver [Animación de la construcción](#animación-de-la-construcción-milestone-3))
* [x] Roof construction
* [x] Window construction
* [x] Vegetation growth
* [x] Lighting effects

## Milestone 4 — AI

* [x] MCP server (mínimo: `mcp/server.py`, ver [Servidor MCP](#servidor-mcp))
* [x] House tools (`create_house`, `delete_house`, `get_house`, `modify_house`, `render_house`, `export_house`)
* [x] Room tools (`create_room`, `delete_room`, `resize_room`, `move_room`)
* [x] Wall tools (`create_wall`, `modify_wall`, `delete_wall`; y las de huecos: `add_window`, `remove_window`, `add_door`, `remove_door`)
* [x] Roof tools (`create_roof`, `modify_roof`)
* [x] Environment tools (`create_terrain`, `add_tree`, `add_vegetation`, `add_path`)

## Milestone 5 — Natural Language

* [x] Intent parser (ver [Lenguaje natural](#lenguaje-natural-milestone-5); reglas en español e inglés, sin LLM)
* [x] Structured commands (las herramientas MCP como datos: `{"action": …}`)
* [x] Validation (esquema de la herramienta + `House.validate()` tras cada orden; los motivos en el idioma del usuario)
* [x] Undo/rollback (un lote es todo o nada; deshacer / rehacer de varios pasos)

## Milestone 6 — UX

* [ ] Custom Blender UI
* [ ] Drag & drop walls
* [ ] Visual room creation
* [ ] AI chat panel
* [ ] Style selector

---

# 26. Primer MVP concreto

El primer prototipo debe ser deliberadamente pequeño.

### Input

```python
create_house(
    width=10,
    depth=8,
    height=3,
    roof="gable"
)
```

### Output

Una casa que tenga:

```text
       /────────\
      /          \
     /   ROOF     \
    ┌──────────────┐
    │              │
    │     🪟       │
    │              │
    │  🚪          │
    │              │
    └──────────────┘
```

Con:

* paredes de piedra estilizadas
* tejado procedural
* puerta
* dos ventanas
* suelo
* iluminación
* cámara de diorama

### Segundo paso

Permitir:

```python
resize_house(
    width=12,
    depth=10
)
```

y que **toda la casa se regenere correctamente**.

### Tercer paso

Permitir:

```python
add_room(...)
```

### Cuarto paso

Conectar MCP.

---

# 27. Criterio de éxito del MVP

El MVP será considerado funcional cuando podamos hacer:

> "Crea una casa de 12 × 10 metros con dos habitaciones, salón, cocina, tejado a dos aguas y tres ventanas."

y obtener automáticamente una escena Blender coherente.

Posteriormente:

> "Haz el salón un 20% más grande y mueve la cocina al lado este."

sin tener que volver a modelar manualmente la casa.

---

# 28. Filosofía del proyecto

El objetivo no es hacer:

> **"IA que genera modelos 3D."**

El objetivo es hacer:

> **"Un sistema paramétrico de construcción 3D que una IA puede entender y manipular."**

Esa diferencia es fundamental.

Una IA que genera una malla puede producir algo bonito.

Una IA que entiende:

```text
Casa
 ├── planta
 ├── habitaciones
 ├── paredes
 ├── puertas
 ├── ventanas
 ├── tejado
 └── entorno
```

puede **razonar sobre la casa y modificarla**.

---

# 29. Objetivo final

La experiencia final debería parecerse conceptualmente a:

```text
              ┌───────────────────────┐
              │      AI GLade         │
              │                       │
              │ "Añade una terraza    │
              │  orientada al sur"    │
              └───────────┬───────────┘
                          │
                          ▼
                   ┌─────────────┐
                   │     MCP     │
                   └──────┬──────┘
                          │
                          ▼
                  ┌───────────────┐
                  │ HOUSE MODEL   │
                  └───────┬───────┘
                          │
              ┌───────────┴───────────┐
              ▼                       ▼
       Geometry Nodes             Animation
              │                       │
              └───────────┬───────────┘
                          ▼
                    🏡 WORLD
```

El usuario no debería tener que pensar en vértices, topology, modifiers o nodes.

Debería pensar:

> **"Quiero construir esta casa."**

Y el sistema debería encargarse del resto.

---

# 30. Orden recomendado de implementación

**No intentar desarrollar todas las características simultáneamente.**

Orden estricto:

```text
1. HouseModel
       ↓
2. Walls
       ↓
3. Rooms
       ↓
4. Doors + Windows
       ↓
5. Roof
       ↓
6. Materials
       ↓
7. Terrain
       ↓
8. Vegetation
       ↓
9. Animation
       ↓
10. Python API
       ↓
11. MCP
       ↓
12. Natural Language
       ↓
13. UI
       ↓
14. Architectural constraints
       ↓
15. Performance
```

La prioridad inicial es conseguir **una casa procedural bonita y completamente regenerable**.

Una vez que eso funcione, añadir IA será relativamente sencillo.

## Prioridad inmediata: entorno de desarrollo con docker-compose

**Hacer cuanto antes**, en paralelo al orden anterior: poder probar todo en local
con `docker compose`, sin empaquetar ni ejecutar el servicio en un nodo Celaut
(el servicio Celaut sigue siendo el modo de despliegue, como ya se hace).

```text
docker-compose.yml
 ├── blender   → Blender 5.1 headless + servidor de chat (service/app), puerto 50051
 │               (misma imagen base que .service/Dockerfile; código montado como volumen
 │               para recargar sin reconstruir)
 └── web       → visor en el navegador, puerto 8080
                 habla con el chat y muestra los resultados
```

Requisitos:

* `blender-headless` en un contenedor: generar la casa, regenerarla y renderizar
  (borrador y final) sin pantalla, igual que en el microVM.
* Ver los resultados **en el navegador**: un servicio `web` pequeño que hable con
  el chat gRPC (los navegadores no hablan gRPC directo: pasarela HTTP/WebSocket o
  grpc-web) y muestre el historial, los render PNG, el progreso del render y
  enlaces de descarga de `house.blend` / JSON. Idealmente también un visor 3D de
  un export glTF (`<model-viewer>` o three.js), que se ve mejor que un PNG fijo.
* Volumen compartido (`./out`) con los archivos generados, para abrirlos también
  desde fuera del contenedor.
* Un solo comando: `docker compose up` y abrir `http://localhost:8080`.
* Los tests (`service/tests`, `tests`) se ejecutan con
  `docker compose run --rm blender pytest`.
* Sin GPU: render con CPU, igual que en el nodo.
* Opcional: añadir el addon de Blender y un servidor MCP al compose para probar
  también ese camino.

Hecho: ver [Entorno de desarrollo](#entorno-de-desarrollo-docker-compose), incluidos el
addon (`docker compose run --rm addon`) y el [servidor MCP](#servidor-mcp) (servicio `mcp`).

---

## Licencia

Inicialmente utilizar una licencia que permita experimentar con el proyecto y cambiarla posteriormente si se decide publicar el sistema.

---

## Estado

**🚧 Alpha — Milestones 1 a 5 implementados**

El **Milestone 1 (Procedural House)** ya funciona: modelo paramétrico, rooms,
walls, roof, windows, doors y el addon de Blender. El **Milestone 2 (Visual
Quality)** también: piedra, madera y tejas; terreno, hierba, árboles e iluminación. Y el
**Milestone 3 (Animation)**: la construcción en vídeo (cimientos, muros, ventanas, puertas
y tejado), el jardín que crece sobre la tierra de la obra y la primera tarde, con el sol
que se pone y las ventanas que se encienden, con la cámara en una órbita lenta alrededor de
la casa; un MP4 desde el chat, el MCP y la línea de órdenes. Y el **Milestone 4 (AI)**: el
servidor MCP con todas las herramientas de §18 (casa, habitaciones, paredes, huecos, tejado y
entorno), que también entiende el chat. Y el **Milestone 5 (Natural Language)**: una frase se
convierte en intenciones y en órdenes estructuradas (las herramientas como datos), que se
validan antes de tocar la casa y se aplican todo o nada, con deshacer y rehacer. Y empieza la
**física del edificio** con el Código Técnico de la Edificación (CTE) como referencia: de qué
está hecha la casa (capas de cada muro, cubierta y suelo; ventanas; emplazamiento y zona
climática) y sus [estudios](#estudios) (estimaciones, no una herramienta certificada del CTE).

| Milestone 1 | Estado |
|---|---|
| Addon Blender | ✅ panel N `AI GLADE` + 4 operadores |
| HouseModel | ✅ `blender/model/` (Python puro, sin `bpy`) |
| Rooms | ✅ rectangulares, las paredes se derivan de ellas |
| Walls | ✅ una malla por pared, paredes compartidas deduplicadas |
| Roof | ✅ dos aguas (gable) con pitch + overhang |
| Windows | ✅ hueco booleano + marco + cristal |
| Doors | ✅ hueco booleano + jamba + hoja |

| Milestone 2 | Estado |
|---|---|
| Stone | ✅ muros de piedra con Geometry Nodes (`stone_walls`), una malla por pared; material `STONE` dibujado en los demás |
| Wood | ✅ vetas, cada pieza distinta; puerta de tablas, dinteles, alféizares, entramado en los hastiales |
| Roof tiles | ✅ tejas una a una con Geometry Nodes, con variaciones, bordes suaves y caballete |
| Terrain | ✅ `Terrain(size=50, resolution=64)` en el modelo: colinas, explanada bajo la casa, camino desde la puerta, zonas |
| Grass | ✅ matas de hierba y flores instanciadas con Geometry Nodes según las zonas |
| Trees | ✅ árboles redondos y pinos, arbustos, rocas, setas y el bosque, instanciados con Geometry Nodes |
| Lighting | ✅ sol cálido de sombras suaves, cielo en degradado, AgX, Cycles rápido en CPU |

| Milestone 3 | Estado |
|---|---|
| Wall construction | ✅ los muros suben hilada a hilada (piedra a piedra con `stone_walls`), con sus huecos |
| Roof construction | ✅ los hastiales suben, los faldones se entablan y se tejan desde el alero, luego el caballete |
| Window construction | ✅ ventanas y puertas aparecen enteras (marco, vidrio, alféizar, dintel) |
| Vegetation growth | ✅ la tierra de la obra se cubre de hierba y flores, crecen árboles y arbustos, luego las piedras del camino y las setas |
| Lighting effects | ✅ atardecer: el sol baja y se calienta, el cielo pasa al crepúsculo y las ventanas se encienden una a una |

| Milestone 5 | Estado |
|---|---|
| Intent parser | ✅ reglas en español e inglés (`service/app/intents.py`): frase → cláusulas → intenciones → órdenes; valores relativos, habitaciones por su nombre o su tipo, varios pasos, preguntas cuando es ambigua; sin LLM (enchufable) |
| Structured commands | ✅ `{"action": <herramienta>, …}`: el esquema de cada orden es el de su herramienta MCP (`service/app/tools.py`) |
| Validation | ✅ esquema + `House.validate()` tras cada orden y tras el JSON; una orden rechazada no cambia la casa y dice por qué, en el idioma del usuario |
| Undo/rollback | ✅ un lote es todo o nada y un solo paso de deshacer; deshacer / rehacer (20 pasos) en el chat, el MCP y el visor web |

| Física del edificio (CTE) | Estado |
|---|---|
| Construcción | ✅ capas (material + espesor) de fachadas, tabiques, cubierta, solera y forjados; ventanas (vidrio, marco, U, g); emplazamiento (zona climática DB-HE por provincia y altitud, norte, n50); el grosor de los muros sale de sus capas; U de cada elemento (DA DB-HE/1) |
| Energía (CTE DB-HE, mensual) | ✅ envolvente leída del modelo (U·A + puentes térmicos ψ·L medidos), ventilación DB-HS 3 + infiltración n50, demanda mensual de calefacción y refrigeración (UNE-EN ISO 13790, clima de referencia del CTE, Anejo D) y comprobaciones DB-HE (U, K, q_sol;jul, n50) |
| Exportación a EnergyPlus | ✅ `house.idf` (una zona, construcciones de las capas, ventanas, Anejo D, cargas ideales) + EPW del clima de referencia del CTE; perfil opcional `energyplus` de compose que lo simula y compara con el método mensual |
| Acústica (CTE DB-HR) | ✅ R_A de cada elemento (ley de masa del DB-HR + doble hoja por UNE-EN ISO 12354-1), D2m,nT,Atr de fachada y cubierta de cada habitación frente a la tabla 2.1 (ruido exterior Ld del emplazamiento), tabiquería ≥ 33 dBA, tiempo de reverberación por habitación (Sabine) |
| Luz natural | ✅ factor de luz diurna medio de cada habitación (fórmula de BRE 209 / BS 8206-2: área de vidrio, transmisión luminosa, ángulo de cielo con las obstrucciones del emplazamiento, reflectancias) frente a 2 / 1,5 / 1 % (cocina / estancia / dormitorio) |
| Condensaciones | ✅ superficiales (f_Rsi frente a f_Rsi,min del DA DB-HE/2) e intersticiales (Glaser en enero y balance mensual de UNE-EN ISO 13788: dónde, cuánta agua, si se seca); orden `set_vapour_barrier` |

**Todavía NO**: agua (y su vegetación húmeda), tejados a cuatro aguas o en L, un LLM detrás del
analizador (es opcional y está por decidir). El MCP (§17) es una capa fina sobre el código del
chat ([Servidor MCP](#servidor-mcp)).

![small_house](docs/preview_small_house.png)
![cottage](docs/preview_cottage.png)
![medieval_house](docs/preview_medieval_house.png)
![construcción del cottage](docs/preview_construction.gif)

---

## Getting started

### Requisitos

* Blender **4.2+** (desarrollado y probado con 5.1.0)
* Python 3.9+ en el sistema, solo para los tests del modelo

### Generar una casa desde la línea de comandos

```bash
blender --background --python build_house.py -- examples/small_house.json \
    --out out/small_house.blend --render out/small_house.png
```

Opciones útiles:

```bash
# cambiar el tamaño y regenerar toda la casa (README §26, "segundo paso")
blender --background --python build_house.py -- examples/cottage.json \
    --resize 18 15 --render out/cottage_grande.png

# primer plano, cámara baja (para ver las piedras y las tejas)
blender --background --python build_house.py -- examples/cottage.json \
    --zoom 1.9 --camera-angle 12 --engine CYCLES --render out/cottage_cerca.png

# render rápido con Workbench, sin entorno
blender --background --python build_house.py -- examples/cottage.json \
    --engine WORKBENCH --no-environment --render out/rapido.png

# la construcción en vídeo (§16): el borrador del chat, 480×360, 4 muestras, 24 fps
blender --background --python build_house.py -- examples/cottage.json \
    --animate out/cottage.mp4 --fps 24 --engine CYCLES --samples 4 --width 480 --height 360

# algunos fotogramas en PNG para mirarlos (uno de cada 10)
blender --background --python build_house.py -- examples/cottage.json \
    --animate out/cottage_frames --frames 1-150:10 --engine CYCLES --samples 8
```

### Instalar el addon

El addon es el paquete `blender/` entero (`blender/addon/` es solo su interfaz: los
operadores usan `blender/geometry` y `blender/model`). `blender/__init__.py` tiene
`bl_info` (sistema clásico) y `blender/blender_manifest.toml` el manifiesto de las
extensiones de 4.2+. El zip lo hace el propio Blender:

```bash
docker compose run --rm addon     # -> out/addon/ai_glade_house-0.1.0.zip (y lo prueba)
# o, con Blender instalado:
blender --command extension build --source-dir blender --output-dir out/addon
```

En Blender: `Edit > Preferences > Get Extensions > Install from Disk…` y elige el zip.
(Instalar la carpeta `blender/addon/` sola no funciona: Blender 5.1 falla con
`attempted relative import beyond top-level package`.)

El panel aparece en el viewport 3D, barra lateral `N`, pestaña **AI GLADE**:
ajusta ancho/fondo/plantas/pitch y pulsa **Generate House**. `Load JSON`
permite cargar modelos con varias habitaciones, que el panel por sí solo no
puede describir.

### Tests

Dos suites. La del modelo no necesita Blender:

```bash
python3 -m pytest tests/test_house.py tests/test_rooms.py tests/test_environment.py \
    tests/test_animation.py -v
# 99 passed
```

La de geometría (y la de la animación, `tests/test_animation_blender.py`) se ejecuta
dentro de Blender:

```bash
blender --background --python tests/run_in_blender.py
# 67 passed, 0 failed
```

### Validar un modelo contra el esquema

```bash
pip install check-jsonschema
check-jsonschema --schemafile mcp/schemas/house_schema.json examples/*.json
```

---

## Entorno de desarrollo (docker compose)

Todo en local, sin empaquetar ni ejecutar el servicio en un nodo:

```bash
docker compose up          # la primera vez construye la imagen (unos minutos)
# abre http://localhost:8080
```

```text
docker-compose.yml
 ├── celaut     solo construye la imagen del servicio Celaut (.service/Dockerfile, sin cambios)
 ├── blender    esa imagen + pytest y grpcio-tools (dev/Dockerfile): servidor de chat en :50051
 ├── web        la misma imagen: pasarela HTTP del chat y visor en :8080 (web/)
 ├── mcp        la misma imagen: servidor MCP (mcp/server.py) en http://localhost:8765/mcp
 ├── mcp-stdio  (perfil stdio) el mismo servidor por stdio: docker compose run --rm -T mcp-stdio
 ├── addon      (perfil addon) construye el addon, lo instala en Blender sin pantalla y usa sus
 │              operadores: docker compose run --rm addon
 └── editor     (perfil editor) la ventana entera de Blender en el navegador, con el chat al lado:
                docker compose --profile editor up → http://localhost:8080/editor
```

* **blender**: Blender 5.1.2 sin pantalla y el servidor de chat (`service/app`), con
  Cycles en la CPU como en el microVM. El repositorio se monta en `/src`: al guardar un
  `.py` de `service/` o `blender/` el servidor se reinicia solo (`dev/reload.py`), sin
  reconstruir. Un reinicio empieza una conversación nueva (el historial está en memoria,
  como en el nodo). `build_house.py` se lee en cada render, así que sus cambios no
  necesitan reinicio. El puerto 50051 queda abierto para cualquier cliente de
  `chat.proto` (`python3 client/chat_client.py localhost:50051 "hola"`).
* **web**: el navegador no habla gRPC, así que `web/gateway.py` (biblioteca estándar de
  Python + grpcio) mantiene un `Connect` con el chat y le da a la página un flujo
  Server-Sent Events y un `POST` para enviar. La página (`web/index.html`, HTML y JS sin
  compilar) muestra el historial, la tabla (`html`) y el formulario (`keyboard`) de cada
  respuesta, las sugerencias, el progreso del render, los PNG, los enlaces de descarga de
  `house.png`, `house.json`, `house.blend` y `house.glb` (por `FileService.DownloadFile`)
  y un visor 3D del glTF (`<model-viewer>` 4.0.0, copiado en `web/vendor/model-viewer/`
  con su licencia y servido por la pasarela: la página funciona sin red).
* **./out**: cada arranque del servidor escribe en `out/<fecha-hora>/render-NNN/`
  (`house.png`, `house.json`, `house.blend`, `house.glb`). La página lo lista en
  `http://localhost:8080/out/`. Los archivos son del usuario dueño del repositorio, no de
  root.
* Los stubs de `chat.proto` se generan al arrancar en `service/app/` (no se versionan).
* **mcp**: el [servidor MCP](#servidor-mcp) con las herramientas de la casa. Usa el mismo
  código que el chat (`service/app/architect.py` y `render.py`), se reinicia al guardar un
  `.py` como el chat y deja sus render en `out/mcp/<fecha-hora>/`. Solo escucha en
  `127.0.0.1` (las herramientas ejecutan Blender).
* **addon** (`docker compose run --rm addon`, `dev/addon.sh`): el camino del addon de
  Blender, sin pantalla. Construye la extensión con `blender --command extension build`
  (`out/addon/ai_glade_house-0.1.0.zip`, la que se instala en un Blender de escritorio), la
  valida, la instala en un Blender limpio como lo haría un usuario y usa sus operadores
  (`dev/addon.py`): valores del panel → **Generate House**, **Save JSON**, **Load JSON**
  (`examples/cottage.json` y el JSON guardado), un render borrador con Cycles y **Clear**.
  Deja `addon_house.json`, `.png`, `.blend` y el log en `out/addon/<fecha-hora>/`.

![visor web](docs/preview_compose_web.png)

Tests, con Blender de verdad:

```bash
docker compose run --rm blender pytest
# service/tests, tests, web/tests y mcp/tests: 124 passed, incluidos los 59 tests de
# geometría dentro de Blender (tests/test_in_blender.py), un render borrador real con glTF
# (service/tests/test_blender_render.py), el addon construido e instalado en Blender
# (tests/test_addon_in_blender.py) y un render del servidor MCP; sin Blender esos se saltan
```

Otras órdenes útiles:

```bash
docker compose run --rm blender blender --background --python build_house.py -- \
    examples/cottage.json --engine CYCLES --render /out/cottage.png --gltf /out/cottage.glb
docker compose run --rm -p 50052:50051 celaut     # la imagen Celaut tal cual, como en un nodo
CHAT_ADDR=localhost:9000 python3 web/gateway.py   # el visor contra un servicio en un nodo (nodo tunnel)
```

### Editor: Blender en el navegador, con el chat al lado

```bash
docker compose --profile editor up      # la primera vez construye también la imagen del editor
# abre http://localhost:8080/editor      (Blender + chat)
#   o  http://localhost:6080/vnc.html?autoconnect=1&resize=remote   (solo Blender)
```

![editor](docs/preview_editor.png)

El servicio `editor` (`dev/editor/`) es la **misma imagen** de Blender 5.1.2 (la de desarrollo,
construida sobre la del servicio Celaut) con la interfaz completa de Blender en una pantalla
virtual, sin GPU:

```text
navegador ── noVNC (websockify, :6080) ── Xvnc :1 (TigerVNC) ── Blender GUI (OpenGL en la CPU: Mesa llvmpipe)
                                                                  ├── addon AI GLADE (zip construido desde blender/)
                                                                  ├── Home Builder 5 (extensión, sha256 fijado)
                                                                  └── enlace en vivo :9876 (blender/live.py)
chat (blender:50051) ─┐
mcp  (:8765)        ──┴── live.Pusher ──── {"cmd": "set_house", "house": {...}} ────┘
```

* Al arrancar instala el addon desde su zip (como un usuario), activa Home Builder 5, abre
  `EDITOR_HOUSE` (por defecto `examples/cottage.json`, o un `.blend` con `EDITOR_BLEND`) y
  la encuadra en sombreado sólido con los colores de los materiales.
* **El chat y el MCP cambian la casa abierta**: cada casa nueva del chat o de una herramienta
  MCP (también deshacer / rehacer) se manda al Blender del editor, que la reconstruye en la
  misma escena (~0,4 s el cottage). Antes de cambiar la casa, el chat y el MCP toman la del
  editor si no es la suya (la que abrió, o la que el usuario cambió en Blender con el panel
  AI GLADE o *Load JSON*), como un paso más de deshacer. Sin el perfil `editor` no pasa nada:
  el chat funciona igual.
* El enlace (`blender/live.py`) es TCP con una línea JSON por petición (`ping`, `get_house`,
  `set_house`); solo viajan casas, nunca código. Blender solo se toca desde su hilo principal:
  los hilos del socket encolan y un `bpy.app.timers` las ejecuta cada 0,1 s. En un Blender
  de escritorio con el addon: panel *Model I/O* → **Start live link**.
* noVNC no tiene contraseña: compose lo publica solo en `127.0.0.1`. El enlace :9876 no se
  publica (solo lo ven `blender` y `mcp` en la red de compose).
* Medido en el Alienware (12 hilos, sin GPU, cottage con jardín, 1600×900):
  tecla → píxeles en el navegador **~83 ms** (mediana); orbitar **~10 imágenes/s**; Blender
  dibuja la vista 3D en **108 ms** (sólido, escena entera; 85 ms solo la casa), así que el
  límite es llvmpipe, no el VNC. Una frase del chat → casa reconstruida en Blender: **~1,4 s**.
  `docker compose --profile editor exec editor sh dev/editor/bench.sh` lo mide en otra máquina.
* GPU: no se usa. En WSL el driver `d3d12` de Mesa con `/dev/dxg` dejó Blender colgado al
  arrancar; con Linux nativo y NVIDIA Container Toolkit se puede probar `gpus: all` en el
  servicio (EGL de NVIDIA). Ver la sección del PR.

#### Home Builder 5

[Home Builder 5](https://extensions.blender.org/add-ons/home-builder-5/) (Andrew Peel,
GPL-3.0-or-later) viene activado en el editor: menú *Home Builder* y pestaña del panel lateral.
Qué hace con nuestra casa y cómo integrarlo: [docs/HOME_BUILDER.md](docs/HOME_BUILDER.md).

### Servidor MCP

`mcp/server.py` expone la casa del chat como herramientas MCP. Es una capa fina (§17:
`MCP → Python → Blender`): las herramientas llaman al código del servicio de chat, no a una
copia. Las herramientas se describen una sola vez, en `service/app/tools.py` (para este
servidor y para el chat), y toda herramienta que cambia la casa es una **orden estructurada**
que ejecuta el ejecutor del chat (`service/app/commands.py`, ver
[Lenguaje natural](#lenguaje-natural-milestone-5)): las mismas reglas, límites e historial de
deshacer que una frase del chat, con las operaciones de `blender/model/edits.py`;
`service/app/render.py` ejecuta `build_house.py` en Blender
sin pantalla. Solo la biblioteca estándar de Python: JSON-RPC 2.0 de MCP por stdio o por
Streamable HTTP (respuestas JSON, sin flujo SSE del servidor; `GET /mcp` da 405).

| Herramienta | Qué hace |
|---|---|
| `get_house` | resumen y JSON de la casa (`mcp/schemas/house_schema.json`) |
| `energy_study` | estudio energético: demanda mensual de calefacción y refrigeración, pérdidas por elemento y comprobaciones del DB-HE con ✔/✘. Ver [Energía](#energía-cte-db-he-método-mensual) |
| `condensation_study` | condensaciones superficiales e intersticiales de muros, cubierta y solera, mes a mes. Ver [Condensaciones](#condensaciones) |
| `daylight_study` | luz natural: factor de luz diurna medio de cada habitación con su mínimo y la iluminancia con cielo cubierto. Ver [Luz natural](#luz-natural) |
| `acoustic_study` | estudio acústico: R_A de cada elemento, fachada y cubierta de cada habitación (D2m,nT,Atr con su límite del DB-HR), tabiquería y tiempo de reverberación. Ver [Acústica](#acústica-cte-db-hr) |
| `export_energyplus` | `house.idf` (y el EPW de su zona si están los ficheros climáticos del CTE); `run: true` lo simula si EnergyPlus está instalado y compara con `energy_study`. Ver [EnergyPlus](#exportación-a-energyplus) |
| `get_construction` | capas de cada elemento con su R y su U, ventanas (Uw, g), puertas y emplazamiento (zona climática); `materials: true` añade la biblioteca de materiales. Ver [Construcción](#construcción-y-emplazamiento) |
| `create_house` | casa nueva (10 × 8 m) o un ejemplo (`small_house`, `cottage`, `medieval_house`) + cambios |
| `modify_house` | `width`, `depth`, `area`, `floors`, `rooms`, `bedrooms` (+ `language`: nombres de las habitaciones en `en` o `es`), `floor_height`, `roof_pitch`, `style`, `stone_walls`, `trees`, `seed`, `add_windows`, `remove_windows`, `name`; si un cambio no valida, la casa no cambia y la herramienta da error |
| `delete_house` | tira la casa y vuelve a la de por defecto (`undo` la recupera) |
| `set_house_json` | carga un JSON de casa |
| `undo`, `redo` | deshace / rehace el último cambio (de cualquier herramienta; un lote de `execute_commands` es un solo paso), o los últimos `steps`; el historial guarda 20 |
| `execute_commands` | una lista de órdenes estructuradas (§20), todo o nada: ver [Lenguaje natural](#lenguaje-natural-milestone-5) |
| `interpret` | lo que el chat entiende de una frase (español o inglés), sin cambiar la casa: intenciones, órdenes o la pregunta que haría |
| `render_house` | render `draft` / `normal` / `high` (Cycles, CPU): rutas de `house.png`, `.json`, `.blend`, `.glb` y el PNG en la respuesta |
| `animate_house` | vídeo de la construcción (§16), `draft` / `normal` / `high`, `speed` y `evening` (la tarde, por defecto sí): rutas de `house.mp4` y `house.json`, fotogramas y fps |
| `export_house` | `json` (sin Blender), `blend` y `glb` (de un render borrador) |
| `set_assembly`, `set_insulation`, `set_structure`, `set_vapour_barrier`, `set_windows`, `set_site` | la construcción y el emplazamiento (órdenes como las demás: validadas, todo o nada, deshacer): ver [Construcción](#construcción-y-emplazamiento) |

**Las herramientas de §18 (Milestone 4).** Habitaciones, paredes, huecos, tejado y entorno.
Cada una es una operación de `blender/model/edits.py` (Python puro): la misma función que
usan las frases del chat, sin una segunda copia. Corre como una orden estructurada sobre una
copia de la casa, que solo se guarda si `House.validate()` pasa (y su JSON también); si no,
la herramienta da error y la casa no cambia, y `undo` deshace herramienta a herramienta.
Todas devuelven el resumen, la casa (`house`), sus paredes (`walls`: `id`, planta, exterior o
no, habitaciones, longitud, extremos, ventanas y puertas) y la lista de cambios. Con `render`
(`draft` / `normal` / `high`) además renderizan la casa cambiada y devuelven el PNG.

| Herramienta | Argumentos | Qué hace |
|---|---|---|
| `create_room` | `name`, `level`, `x`, `y`, `width`, `depth`, `side` | habitación rectangular nueva; sin `x`/`y`, adosada a un lado de su planta (`side`: `east` por defecto, `north`; con `south` / `west` toda la casa se desplaza para dejarle sitio); la planta de la casa crece para contenerla |
| `delete_room` | `name`, `level` | quita una habitación (no la última de su planta) con los huecos de las paredes que desaparecen |
| `resize_room` | `name`, `width`, `depth` o `width_delta`, `depth_delta`, `push`, `level` | nuevo tamaño (o tantos metros más / menos); la esquina suroeste se queda; con `push`, las habitaciones al este (ancho) o al norte (fondo) se desplazan con su pared en vez de estorbar |
| `move_room` | `name`, `x`, `y` o `dx`, `dy`, `level` | mueve una habitación |
| `create_wall` | `room`, `x` o `y`, `name`, `level` | un tabique que parte la habitación en dos (la parte este / norte es una habitación nueva) |
| `modify_wall` | `wall`, `offset`, `thickness`, `height` | mueve la pared (las habitaciones de los dos lados la siguen, y el resto de la pared recta de la que forma parte); grosor y altura son los de toda su planta |
| `delete_wall` | `wall` | quita una pared interior: sus dos habitaciones se unen (deben formar un rectángulo) |
| `add_window`, `add_door` | `wall` o `room`, `position`, `width`, `height` (`sill`); ventanas: `size` (`small`, `medium`, `large`) y `count` | sin pared, en el tramo libre más largo de una pared exterior (de `room` si se da; la puerta, en la planta baja, o de esa habitación: al exterior si puede, si no a una vecina) |
| `remove_window`, `remove_door` | `wall` o `room`, `position`; ventanas: `count` | el hueco de esa pared más cercano a `position`; de esa habitación, el último; sin pared ni habitación, el último |
| `create_roof`, `modify_roof` | `type`, `pitch`, `overhang`, `thickness`, `ridge_axis` | tejado nuevo (valores por defecto para lo que falte) o cambiado; de momento solo a dos aguas |
| `create_terrain` | `size`, `resolution`, `relief`, `path`, `grass`, `rocks`, `garden` | terreno nuevo (§14) |
| `add_tree` | `count` | más árboles en el jardín (máx. 60; dónde, lo decide la semilla) |
| `add_vegetation` | `grass`, `rocks`, `trees` | hierba y flores sí o no, cuántas rocas y árboles |
| `add_path` | `path` | el camino desde la puerta (`false` lo quita) |

Las paredes salen de las habitaciones (`Floor.walls`), así que las herramientas de paredes
cambian habitaciones. Los huecos se quedan donde estaban: en el mismo punto si sigue habiendo
una pared ahí (una habitación que crece o se parte no mueve sus ventanas), si no en la misma
posición relativa de su pared (si la pared se movió); una ventana que queda dentro de la casa,
o un hueco cuya pared desaparece, se quita y el cambio lo dice. Una planta que no es un
rectángulo lleva un solo tejado a dos aguas sobre todo su rectángulo (los tejados en L o a
cuatro aguas llegan después).

Una casa por cliente: por stdio hay una; por HTTP cada sesión (`Mcp-Session-Id`) tiene la
suya. Las rutas de los archivos son las del contenedor: `/out/…` es `./out/…`.

Conectar un cliente MCP, con `docker compose up` en marcha:

```jsonc
// Streamable HTTP
{ "mcpServers": { "blender-architecture": { "type": "http", "url": "http://localhost:8765/mcp" } } }

// stdio: el cliente arranca el servidor en un contenedor (no hace falta `up`)
{ "mcpServers": { "blender-architecture": {
    "command": "docker",
    "args": ["compose", "--project-directory", "/ruta/a/blender-architecture",
             "run", "--rm", "-T", "mcp-stdio"] } } }
```

Sin Docker, con Blender en el `PATH` (o `BLENDER_BIN`): `python3 mcp/server.py` (stdio) o
`python3 mcp/server.py --http 127.0.0.1:8765`; los render van a `out/mcp/` (o `WORK_DIR`).

Requisitos: Docker con Compose v2 y buildx 0.17 o más reciente (la imagen `blender` se
construye encima de la del servicio con `additional_contexts: service:celaut`).
Blender solo publica binarios Linux x86_64, así que en un Mac con Apple Silicon la imagen
corre emulada (más lenta).

---

## Cómo encaja (Milestone 1)

```text
examples/*.json
      ↓  House.from_dict()  +  House.validate()
HouseModel            ← Python puro, sin bpy, testeable con pytest
      ↓  Floor.walls()      ← las paredes se DERIVAN de las habitaciones
Walls / Openings
      ↓  generate_house()   ← borra la colección y reconstruye (idempotente)
Escena Blender
```

El modelo se guarda como JSON en la propia escena (`scene["aig_house"]`), así
que un `.blend` conserva su descripción paramétrica y se puede regenerar.

## Materiales (Milestone 2)

README §9 y §13. Todo sale del modelo, como la geometría: `generate_house` crea los
materiales y los modificadores, y regenerar la casa los vuelve a crear iguales (las
semillas salen de los ids de las paredes, no de `hash()`).

```text
Wall  →  Geometry Nodes (AIG_StoneWall)  →  piedras en hiladas  →  una sola malla
Roof  →  Geometry Nodes (AIG_RoofTiles)  →  tejas en filas      →  una sola malla
```

* **Piedra.** Con `stone_walls: true` cada pared exterior lleva el modificador
  `AIG_StoneWall`: piedras redondeadas en hiladas sobre la cara de fuera (y en los
  extremos, las esquinas), de distintos tamaños, algo giradas, cada una de un tono
  (`aig_tint`) y con algo de ruido en la superficie; la pared de debajo es el mortero
  de las juntas. Las aberturas no necesitan nada especial: una piedra solo se queda
  donde los rayos tocan la pared, así que no hay piedras en los huecos. Las piedras se
  realizan dentro del modificador: sigue habiendo **un objeto por pared** y si la pared
  cambia, las piedras se regeneran. Sin `stone_walls`, los estilos `cottage` y
  `medieval` tienen el material `STONE`: piedras y juntas dibujadas por el shader.
* **Madera.** Un shader para todas las piezas (suelos, puerta, marcos, dinteles,
  alféizares, vigas, tablero del tejado): vetas, irregularidad y cada pieza con su tono
  y su veta (atributo `aig_piece`; `aig_grain` para las piezas verticales). La puerta
  es de tablas, cada una un poco distinta, con los cantos suavizados. Las paredes de
  piedra llevan un dintel de madera sobre cada hueco.
* **Tejas.** Cada faldón lleva el modificador `AIG_RoofTiles`: filas de tejas
  redondeadas desde el alero hasta la cumbrera, cada fila desplazada media teja y cada
  teja un poco distinta (ancho, inclinación, giro, tono). Un caballete redondeado cierra
  la cumbrera. El faldón es el tablero de madera (se ve bajo el alero).

![materiales](docs/preview_materials.png)

El estilo (`style`) decide los colores y algunos detalles:

| `style` | Paredes | Tejas | Hastiales | Ventanas |
|---|---|---|---|---|
| `cottage` | piedra (arenisca) | terracota | entramado de madera | con cruz |
| `medieval` | piedra (gris) | pizarra | entramado de madera | con cruz |
| `modern` | revoco | gris oscuro | revoco | de un paño |
| `scandinavian` | revoco | casi negras | revoco | con cruz |
| `fantasy` | revoco | azules | entramado de madera | con cruz |

El glTF del visor web se exporta con las piedras y las tejas sin subdividir
(`Detail` 0) y cada material con su color medio (glTF no tiene texturas procedurales).

## Terreno, vegetación e iluminación (Milestone 2)

README §14, §15 y §25. El terreno es parte del modelo (`"terrain"` en el JSON, opcional;
sin él se usan los valores por defecto):

```json
"terrain": { "size": 50, "resolution": 64, "relief": 0.8, "path": true, "grass": true, "rocks": 10 }
```

```text
HouseModel + Terrain + seed
      ↓  environment/layout.py   ← Python puro: alturas, camino, zonas, dónde va cada cosa
      ↓  terrain.py              ← malla del terreno (+ zonas en los vértices), camino, suelo lejano
      ↓  vegetation.py           ← Geometry Nodes: AIG_Props (árboles, arbustos, rocas, piedras
                                    del camino, setas) y AIG_Grass (hierba y flores)
Escena Blender
```

* **Terreno.** Una malla de `size` × `size` m y `resolution` celdas por lado con colinas
  suaves (`relief`), una explanada plana bajo la casa y bordes que bajan a un suelo
  lejano que llega al horizonte. El **camino** sale de la puerta principal y serpentea
  hasta el borde: tierra y piedras pasaderas. Las alturas, el camino y las zonas salen
  de `environment/layout.py`, Python puro (se prueba sin Blender) y determinista con
  `seed`. **El terreno se cambia sin destruir la casa**: `generate_environment(house)`
  reconstruye solo el entorno (paredes y tejado siguen siendo los mismos objetos).
* **Vegetación (§15)**, instanciada con Geometry Nodes, sin un objeto por planta. Tipos:
  hierba, flores, arbustos, árboles (dos redondos y un pino), rocas y setas, hechos en
  código (`environment/assets.py`) con formas blandas. Reglas:
  `cerca de casa → hierba baja` (y arbustos junto a las paredes), `zona rocosa → poca
  vegetación` (rocas, tierra), `bosque → árboles densos` (y setas bajo ellos), nada en el
  camino ni bajo la casa. `tree_count` son los árboles del jardín, exactos; más allá, el
  bosque rodea el jardín. Ningún árbol tapa la casa ni la explanada desde ningún punto de
  la órbita de la cámara (un claro en anillo alrededor de la casa, más ancho para los
  árboles altos: `Layout.hides_house`), así que tampoco desde la vista estática. Sin agua
  todavía, no hay vegetación húmeda.
* **Iluminación.** Sol cálido algo bajo con sombras suaves, cielo en degradado (el
  mismo color de horizonte al que se funde el suelo con la distancia), AgX con algo más
  de contraste. Cycles en CPU con pocos rebotes, muestreo adaptativo, sin mapa de
  importancia para el cielo y el denoiser rápido en borrador y normal (en alta, el de
  máxima calidad).
* **glTF.** El visor recibe el suelo recortado al jardín (y su camino), sin el suelo
  lejano, el bosque ni la hierba (instancias): la casa se ve grande y el archivo es
  ligero (0,7–1,6 MB).

Tiempos de render con Cycles en CPU (Alienware, 12 hilos; la orden del servicio, con
`.blend` y glTF):

| | borrador 640×480, 8 spp | normal 1024×768, 24 spp | alta 1600×1200, 64 spp |
|---|---|---|---|
| Antes (Milestone 1) | 2,0–2,3 s | 5,3–5,5 s | 19,6 s |
| Materiales | 2,3–2,6 s | 6,3–6,4 s | 25,7–25,9 s |
| Materiales + entorno + iluminación | 2,4–2,6 s | 8,3–9,3 s | 39,7–41,2 s |
| Ídem con `stone_walls` | 3,1 s | 9,7 s | 40,4 s |

Ahora toda la imagen es escena (antes la mitad era cielo plano): el render normal
cuesta unos 3 s más; el borrador sigue igual de rápido.

### Próximo objetivo

**Milestone 3 — Animation**: ver [Animación de la construcción](#animación-de-la-construcción-milestone-3).

---

## Animación de la construcción (Milestone 3)

README §16 y §25. No se anima nada a mano: un **sistema de eventos** sale del modelo y
cada evento pone unos pocos fotogramas clave.

```text
HouseModel
      ↓  animation/timeline.py   ← Python puro: qué se construye y cuándo (segundos)
      ↓  animation/animate.py    ← fotogramas clave en el modificador AIG_Build de cada objeto
Escena Blender (frame 1: el solar vacío … la casa y el jardín … la primera tarde)
```

* **Eventos** (`timeline.plan(house)`), en el orden de §16 "Construcción", planta a
  planta: `BUILD_FOUNDATION` (los suelos de la planta) → `BUILD_WALL` (todas las paredes
  a la vez, un poco desfasadas, como una cuadrilla) → `ADD_WINDOW` → `ADD_DOOR` → y al
  final `BUILD_ROOF` (hastiales, faldones, caballete); después la vegetación y la
  decoración (`GROW_GRASS`, `GROW_TREE`, `ADD_DECORATION`) y la tarde (`SUNSET` y un
  `LIGHT_WINDOW` por ventana, en un orden estable con `seed`). Cada paso puede empezar
  antes de que acabe el anterior (`overlap`). El generador marca cada objeto con su destino
  (`aig_target`: `wall:L0_main:south`, `opening:0:2`, `roof:slab`…), así que cada pared,
  ventana o puerta del modelo tiene su evento y sus objetos.
* **Un solo modificador.** Cada objeto de la casa recibe, el último, el grupo de Geometry
  Nodes `AIG_Build`. `Build` 0 → 1 barre un plano en una dirección: lo que queda más allá
  desaparece y cada pieza (una isla de la malla: una piedra, una teja) aparece entera
  cuando el plano llega a su punto más bajo, con un poco de azar (`Jitter`) y un retraso
  para las piezas del segundo material (`Lag`: las piedras detrás del núcleo del muro, las
  tejas detrás de las tablas). Lo que el plano corta se aplasta sobre él: un muro de
  revoco *sube* con sus huecos, un hastial crece como un trapecio. `Scale` 0 → 1 hace
  crecer una ventana o una puerta desde su centro (todas sus piezas a la vez, con un
  pequeño rebote).

  | Evento | Dirección | Qué se ve |
  |---|---|---|
  | `BUILD_FOUNDATION` | horizontal, a lo largo del solar | se tienden los suelos de madera |
  | `BUILD_WALL` | vertical | los muros suben hilada a hilada; con `stone_walls`, piedra a piedra |
  | `ADD_WINDOW`, `ADD_DOOR` | crecen desde su centro | marco, vidrio, barrotes, alféizar, dintel y hoja |
  | `BUILD_ROOF` | vertical / por la pendiente / por el caballete | hastiales; tablas y tejas fila a fila desde el alero; caballete |

* **Vegetación (§15) y luz, sin objetos nuevos.** Los grupos del Milestone 2 tienen
  ahora entradas con 1 por defecto (la escena estática no cambia): `Grow` en
  `AIG_Grass` (matas y flores) y `Grow`/`Decorate` en `AIG_Props` (árboles y arbustos;
  piedras del camino y setas; las rocas están siempre). Cada planta tiene su retraso al
  azar y crece con una curva suave. El material del suelo lee `aig_bare` del terreno
  (0 si no existe): tierra pisada alrededor de la casa durante la obra, que `GROW_GRASS`
  vuelve hierba. `SUNSET` anima el sol (dirección, energía, color), el cielo (nodos
  `AIG_SkyTint` y `AIG_Sky`) y la exposición; `LIGHT_WINDOW` anima `aig_light` del
  vidrio, que el material `GLASS` convierte en luz cálida (0 si no existe). El bosque
  de alrededor no se anima.

  | Evento | Qué se ve |
  |---|---|
  | `GROW_GRASS` | la tierra de la obra se vuelve hierba; las matas y las flores crecen |
  | `GROW_TREE` | crecen los árboles y los arbustos del jardín |
  | `ADD_DECORATION` | aparecen las piedras del camino y las setas |
  | `SUNSET` | el sol baja y se vuelve naranja, el cielo pasa al crepúsculo |
  | `LIGHT_WINDOW` | una ventana se enciende |

* **Regenerable (§3).** `Build` = 1, `Scale` = 1 y `Grow` = 1 dejan la geometría tal
  cual: en el último fotograma la casa y el jardín son los estáticos (los tests lo
  comparan vértice a vértice y mata a mata) y, antes de la tarde, también la luz.
  `animate_house(house)` quita antes todo modificador y fotograma clave anterior, así que
  repetirla da la misma animación, y `generate_house` (que vuelve a crear los objetos) no
  deja ninguno (tampoco en el sol, el cielo ni la exposición). El terreno, sus rocas y el
  bosque de alrededor están desde el primer fotograma.
* **La cámara orbita despacio** alrededor de la casa durante todo el vídeo (construcción,
  jardín y tarde): a velocidad constante (`Timing.orbit`, 10° por segundo de vídeo, de
  75° a 100° según la casa; `--orbit 0` deja la cámara fija), a la misma distancia y
  altura que la del render estático, así que la casa entera queda siempre en el encuadre,
  en sentido antihorario. Acaba exactamente
  en la vista del render estático: el último fotograma es la imagen de `renderiza`. La
  cámara cuelga de un vacío en el centro de la casa (`AIG_CameraOrbit`) con dos
  fotogramas clave lineales; `clear_animation` lo quita y deja la cámara en su sitio.
* **Tiempos** (`timeline.Timing`): `fps`, `speed` (2 = el doble de rápido, la mitad de
  fotogramas), `growth` y `evening` (`--no-growth`, `--no-evening`), `orbit` y la
  duración de cada paso en segundos. Por defecto, de 7,5 a 10 s de vídeo: `small_house`
  181 fotogramas a 24 fps, `cottage` 200, `medieval_house` (dos plantas) 245; sin jardín
  ni tarde, 115, 134 y 176.
* **La animación está fuera del modelo de la casa.** `Timing` es un argumento de quien
  pide el vídeo (`animate_house(house, timing=…)`, `build_house.py --fps --speed --orbit
  --no-growth --no-evening`, `speed` y `evening` en el chat y el MCP), no un campo de
  `House`: `house.json` y `mcp/schemas/house_schema.json` no lo llevan, y la misma casa
  se puede animar de muchas maneras.
* **Salida.** `build_house.py --animate x.mp4` (H.264; o un directorio para PNG,
  `--frames` para unos pocos), Cycles en CPU con `use_persistent_data`. El `.blend`
  guardado lleva la animación y se abre en el último fotograma.

Tiempos de Blender del Milestone 3 (Alienware, 12 hilos, cámara fija):

| | fotogramas | borrador 480×360, 4 spp | normal 640×480, 8 spp |
|---|---|---|---|
| `small_house` | 181 | 58 s (0,32 s/fotograma) | — |
| `cottage` con `stone_walls` | 200 | 78 s (0,39 s/fotograma) | 210 s (1,05 s/fotograma) |
| `medieval_house` | 245 | 80 s (0,33 s/fotograma) | — |
| solo la construcción (`--no-growth --no-evening`) | 126 / 146 / 191 | 41 / 58 / 65 s | 125 / 155 / — s |

**El vídeo del chat en el servicio Celaut.** El servicio pide **8 CPU** (y 3 GiB, ver
[Empaquetado](#servicio-celaut-chat)). El vídeo borrador entero (construcción, jardín y
tarde, con la órbita), medido de punta a punta en un contenedor limitado como el del nodo
(`docker run --cpus N`, `blender -t N`; Alienware, Ryzen 5 5600X de 6 núcleos / 12 hilos):

| CPU | `small_house` (181 f) | `cottage` (200 f) | `medieval_house` (245 f) |
|---|---|---|---|
| 4 | 103 s | 133 s | 137 s |
| 8 | 74 s | 94 s | 97 s |

Con 2 CPU eran de 3 a 4 minutos; con 8, alrededor de minuto y medio. `--fps 12` o
`--speed 2` lo dejan en la mitad.

### Próximo objetivo

**Milestone 6 — UX**: ver el roadmap (§25).

---

## Lenguaje natural (Milestone 5)

Lo que pide §20: el lenguaje natural nunca genera código de Blender; pasa por intenciones y
órdenes estructuradas que se validan antes de tocar la casa.

```text
"añade un porche al sur y ponle una puerta"          (chat, o interpret por MCP)
       ↓  service/app/intents.py: cláusulas → intenciones
[add_room {kind: porch, side: south}] [add_door {room: «le» = el porche}]
       ↓  se resuelven sobre una copia de la casa: nombres, valores relativos, «le»
[{"action": "create_room", "name": "porche", "width": 4.0, "depth": 2.0, "side": "south"},
 {"action": "add_door", "room": "porche"}]                (o execute_commands por MCP)
       ↓  service/app/commands.py: esquema de cada orden + House.validate() tras cada una
blender/model/edits.py sobre una copia → todo o nada → un paso de deshacer
       ↓
House Model (y el render / la animación cuando se piden)
```

**Las órdenes.** Una orden es una herramienta MCP como datos: `{"action": <nombre>,
<argumentos de esa herramienta>}`, por ejemplo la de §20:

```json
{"action": "resize_room", "name": "cocina", "width_delta": 1.5, "push": true}
```

Las acciones son las herramientas que cambian la casa (`create_house`, `modify_house`,
`delete_house`, `set_house_json`, `create_room` … `add_path`), y el JSON Schema de cada orden
es el `inputSchema` de su herramienta (sin `render`) más `action`: se deriva de
`service/app/tools.py` (`COMMAND_SCHEMAS`), no hay una segunda lista. `execute_commands` lo
publica en su `inputSchema` (`items.oneOf`). Para que las frases tengan órdenes donde caer, el
Milestone 5 añade argumentos a algunas herramientas: `create_room.side`,
`resize_room.width_delta` / `depth_delta` / `push`, `add_window.room` / `count` / `size`,
`add_door.room`, `remove_window.room` / `count`, `remove_door.room`, `modify_house.language`
(y `add_vegetation` ya no enciende la hierba si no se dice `grass`).

**El ejecutor** (`commands.execute`) comprueba todas las órdenes contra su esquema antes de
empezar; luego las aplica una a una sobre una copia de la casa y la valida tras cada una
(`House.validate()`), y al final también el JSON que recibe Blender. La primera que falla
para todo: la casa no cambia y el error dice qué orden y por qué (`orden 2 (add_window): no
cabe otra ventana en las paredes de porche`). Las razones de `edits.py` están en inglés (las
leen los clientes MCP) y el chat las traduce (`commands.spanish`). Un lote que sí valida es
**un solo paso** del historial (`commands.History`, 20 pasos): `deshacer`, `deshaz 3`,
`rehacer` en el chat; `undo` / `redo` con `steps` por MCP; los botones **Deshacer** /
**Rehacer** del teclado; y la tabla de la casa muestra cuántos pasos hay de cada uno.

**El analizador** (`intents.RuleParser`, sin modelo de IA ni red, como el resto del servicio):

| Frase | Órdenes |
|---|---|
| `Quiero una casa de campo de 100 m²` | `create_house {style: cottage, area: 100}` |
| `Añade un salón grande al sur y dos dormitorios al norte` | 3 × `create_room` (el salón al sur desplaza la casa; los dormitorios en fila al norte) |
| `Haz el tejado más inclinado` / `10 grados más inclinado` | `modify_roof {pitch: +5}` / `+10` |
| `Pon 3 ventanas grandes en el salón` | `add_window {room: salon, size: large, count: 3}` |
| `make the kitchen 1.5 m wider`, `haz la cocina un metro más ancha` | `resize_room {width_delta, push: true}` |
| `añade un porche y ponle una puerta` | `create_room` + `add_door {room: porche}` (un lote) |
| `quita la pared entre la cocina y el salón`, `divide el dormitorio` | `delete_wall` / `create_wall` en el centro |
| `mueve la cocina 1 m al norte`, `quita las ventanas del salón` | `move_room {dy: 1}` / `remove_window {count: todas}` |
| `terreno 60, relieve 1.5, sin hierba, 20 rocas` | `create_terrain` + `add_vegetation` |

La frase se corta en cláusulas (comas, `y`, `and`, `luego`, `then`…); un verbo (`añade`,
`quita`…) vale para las cláusulas que le siguen (`añade una puerta y dos ventanas`). Las
habitaciones se nombran por su nombre (`dormitorio_2`) o por su tipo (`la cocina`, `el
segundo dormitorio`, `the kitchen`); `le` / `it` es la última habitación de la que se habló
(también en el mensaje siguiente). Los cambios de toda la casa de un mensaje van en una sola
orden `create_house` / `modify_house` (así `120 m² con dos plantas` reparte la superficie).
Las cláusulas se leen en orden sobre una copia de la casa, así que una puede usar lo que hizo
la anterior.

**Cuando la frase es ambigua, pregunta en vez de adivinar**: `haz el dormitorio más ancho`
con dos dormitorios → `¿Cuál: dormitorio_1, dormitorio_2?`; `pon ventanas en el salón` →
`¿Cuántas ventanas?`; una habitación que no existe → `¿Qué habitación quieres decir?`. Las
respuestas llegan como botones del teclado y como sugerencias, y cada una es la frase
completa con la respuesta dentro (`Pon 2 ventanas grandes en el salón`), así que se entiende
sin contexto. La casa no cambia hasta la respuesta.

**Transparencia.** Cada respuesta del chat lleva las órdenes que ejecutó (o rechazó) en un
bloque plegable (`<details>` dentro del bloque `html`). Por MCP, `interpret` devuelve las
intenciones, las órdenes o la pregunta de una frase sin cambiar nada, y `execute_commands`
ejecuta una lista de órdenes. En el chat también se puede pegar una orden o una lista de
órdenes en JSON.

**Un LLM, opcional.** No hay ninguno: el servicio Celaut no tiene red, y las reglas cubren
las frases de §19. El analizador es enchufable (`intents.Parser`: `understand(text, house,
lang)` → `Understanding`; `Architect(parser=…)`), y todo lo que devuelva pasa por el mismo
ejecutor, así que un LLM no puede hacer más que las herramientas. Un LLM fuera del servicio
ya puede usar el camino estructurado hoy: es un cliente MCP que llama a `execute_commands`.

```bash
docker compose run --rm blender pytest service/tests/test_intents.py service/tests/test_commands.py
```

---

## Construcción y emplazamiento

`blender/model/construction.py` (Python puro) dice de qué está hecha la casa, dentro del mismo
modelo (`House.construction`, `House.site`; en el JSON, `construction` y `site`, opcionales):

* **Elementos** (`exterior_wall`, `interior_wall`, `roof`, `ground_floor`,
  `intermediate_floor`): una lista de capas `{material, thickness}` de **fuera (o abajo) a
  dentro (o arriba)**. La suma de las capas de las fachadas **es** el grosor de los muros
  exteriores en la geometría (`Floor.wall_thickness`), y la de los tabiques el de los interiores
  (`Floor.interior_wall_thickness`, nuevo); `House.validate()` lo comprueba y el JSON lo
  respeta al cargarse. Una casa sin construcción (todas las de antes) no cambia: sus estudios
  usan la construcción por defecto de su estilo con la capa principal ajustada al grosor que ya
  tienen sus muros; el primer cambio de la construcción parte de ahí.
* **Ventanas** (`window`): vidrio (`single`, `double`, `double_low_e`, `triple_low_e`), marco
  (`wood`, `pvc`, `aluminium`, `aluminium_rpt`), fracción de marco, o la `u` y la `g` medidas del
  producto; `door_u` para las puertas.
* **Emplazamiento** (`site`): la zona climática del CTE (`D3`, `alfa3`...) o una provincia y su
  altitud (tabla a-Anejo B del DB-HE 2019; sin altitud, la de referencia de la capital del
  DB-HE 2013); `north` (acimut del eje +y del modelo desde el norte) o hacia dónde mira la
  fachada principal; la estanqueidad (`n50` o `q50`). Sin `site`, Madrid (D3).
* **Biblioteca de materiales** (`blender/physics/materials.py`): λ, ρ, c y μ típicos de piedras,
  ladrillos, hormigón, morteros, yeso, aislantes (lana mineral, EPS, XPS, PUR, fibra de madera),
  maderas, tejas, baldosas y láminas, del Catálogo de Elementos Constructivos del CTE y de la
  UNE-EN ISO 10456 (cada material dice su fuente). Son valores genéricos: un proyecto real usa
  los declarados por el fabricante.
* **Estilos**: `modern` = SATE (8 cm de EPS sobre 24 cm de ladrillo perforado), forjados de
  hormigón y ventanas de PVC con doble vidrio bajo emisivo; `cottage` = 25 cm de piedra con
  trasdosado de 8 cm de lana mineral y ladrillo hueco, forjados de madera; `medieval` = 50 cm
  de piedra con revoco de cal **sin aislamiento** (un muro tradicional), cubierta de teja sobre
  tablas. `set_assembly(preset=…)` aplica la de un estilo.

Desde el chat (español o inglés) y el MCP, con el camino de §20 (frase → intenciones → órdenes
→ validación → casa, deshacer incluido):

```text
pon 8 cm de aislamiento en las fachadas        → set_insulation(element=exterior_wall, thickness=0.08)
set the walls to brick with mineral wool       → set_structure(brick_perforated) + set_insulation(mineral_wool)
10 cm de lana mineral en el tejado             → set_insulation(element=roof, thickness=0.1, material=mineral_wool)
muros de hormigón de 20 cm · sin aislamiento en el suelo
ventanas de triple vidrio con carpintería de PVC · double glazing with wooden frames
la casa está en Burgos a 900 m · zona climática D3, orientada al norte · n50 de 3
¿de qué está hecha? / what is it made of?      → tabla de capas, espesores y U
```

`muros de piedra` sigue siendo las piedras del render (`stone_walls`); `set_structure` con una
piedra en las fachadas las enciende, y con otro material las apaga.

---

## Estudios

Los estudios leen la construcción y la geometría del modelo y calculan en Python puro
(`blender/physics/`), sin Blender. **Son estimaciones para decidir en el diseño, no una
herramienta certificada de cumplimiento del CTE** (para eso están HULC y los programas
reconocidos): simplifican la geometría, usan valores genéricos de los materiales y dicen
cuándo una regla del CTE no se aplica entera.

### Transmitancia térmica (U) de la construcción

`blender/physics/thermal.py`, `get_construction` (MCP) y *¿de qué está hecha?* (chat; la fila
*Envolvente U* del widget). Según el **DA DB-HE/1** del CTE:

* Muros y cubierta: `U = 1 / (Rsi + Σ e/λ + Rse)` con las resistencias superficiales de la
  tabla 1 (muros: 0,13 + 0,04; cubierta, flujo ascendente: 0,10 + 0,04) y de la tabla 6 para
  tabiques y forjados interiores. Cámaras de aire sin ventilar: tabla 2 (interpolada).
* Solera: tabla 3 con la longitud característica `B' = A / (P/2)` (área de la planta baja y
  longitud de sus muros exteriores) y la resistencia del aislante `Ra`; columnas `Ra = 0` y
  `D ≥ 1,5 m` (aislamiento continuo), interpolación lineal; por encima de `Ra = 2,5` se suma en
  serie (extrapolación nuestra).
* Ventanas: UNE-EN ISO 10077-1, `Uw = (Ag·Ug + Af·Uf + lg·ψg) / Aw`, con un marco de ancho
  constante según la fracción de marco y ψg de la tabla 10 del DA DB-HE/1; `g` del vidrio de la
  tabla 11.

Comprobado a mano (`tests/test_construction.py`): fachada `modern` (1 cm de mortero, 8 cm de
EPS, 24 cm de ladrillo perforado, 1,5 cm de yeso) R = 2,726 m²K/W → **U = 0,367 W/m²K**; solera
de 10 × 8 m (B' = 4,44) con 5 cm de XPS (Ra = 1,47) → **U = 0,537 W/m²K**; ventana de referencia
1,23 × 1,48 m, doble bajo emisivo (Ug 1,3) en PVC (Uf 1,8), 25 % de marco → **Uw = 1,63 W/m²K**.

Datos: los climas de referencia del CTE (los ficheros `zonaXX.met` del DB-HE, 32 zonas, el
[zip oficial](https://www.codigotecnico.org/pdf/Documentos/HE/CTEdatosMET_20140418.zip)), con
la temperatura y la humedad medias de cada mes y la radiación mensual por orientación
(calculada por R. Villar, IETcc-CSIC, en `cteenergymodel`, licencia MIT), compactados en
`blender/physics/climate_data.py` por `dev/make_cte_climate.py`.

```bash
docker compose run --rm blender pytest tests/test_construction.py
```

### Energía (CTE DB-HE, método mensual)

`blender/physics/envelope.py` + `energy.py`, `energy_study` (MCP) y *estudio energético* /
*¿cuánta energía gasta?* / *energy study* (chat: totales, un gráfico mensual en texto, las
pérdidas por elemento y la tabla de comprobaciones).

* **Envolvente, del modelo**: una sola zona calefactada (todas las habitaciones y el bajo
  cubierta, porque las cubiertas por defecto se aíslan en los faldones). Muros exteriores de
  cada planta (longitud × altura menos huecos), orientados por el lado de su habitación y
  girados por `site.north` (8 orientaciones); los dos hastiales; la cubierta (planta superior /
  cos(pendiente)); lo que una planta no cubre de la de abajo es cubierta plana y lo que vuela,
  suelo al exterior; la solera (tabla 3 del DA DB-HE/1); ventanas (Uw de cada tamaño) y puertas.
* **Puentes térmicos**: método simplificado 3.2.1 del DA DB-HE/3: las **longitudes se miden en
  el modelo** (esquinas, encuentro con la solera, frentes de forjado, alero, contorno de huecos,
  tabiques que llegan a fachada) y cada tipo tiene una ψ representativa según dónde está el
  aislante de la fachada (por fuera, por dentro o sin él; un forjado de madera no lo corta).
  Son valores del orden de los de UNE-EN ISO 14683 y del atlas de puentes térmicos del CTE,
  elegidos por nosotros (`envelope.PSI`), no un cálculo 2D.
* **Ventilación e infiltración**: caudal mínimo de la tabla 2.1 del DB-HS 3 (12 / 24 / 33 l/s
  con 0-1 / 2 / 3+ dormitorios: las habitaciones que se llaman dormitorio o bedroom) +
  infiltración n50/20, con `n50` del emplazamiento, de `q50`, o el de referencia del Anejo H
  (`n50 = 0,629 (Co·Ao + Ch·Ah) / V`, Co = 16, Ch = 9 en C/D/E y 27 en α/A/B).
* **Demanda mensual**: UNE-EN ISO 13790 (método mensual cuasiestacionario): pérdidas
  `(H_tr + H_ve)(θ_int − θ_e)·t`, ganancias internas + solares, factores de utilización con la
  constante de tiempo `τ = C_m / H` (C_m: capas interiores hasta 10 cm o hasta el aislante,
  UNE-EN ISO 13786). Condiciones del **Anejo D** (residencial): calefacción de octubre a mayo a
  19 °C de media diaria (20 °C de día, 17 °C de noche), refrigeración de junio a septiembre a
  26 °C (media de las horas en que funciona), ganancias internas sensibles 4,81 W/m² (media
  semanal de la tabla b). Clima: el de referencia de la zona (temperatura media mensual,
  radiación mensual por orientación). Ganancia solar por ventana: `0,9·g⊥·(1 − marco)·A·H_sol`.
* **Comprobaciones del DB-HE 2019** (edificio nuevo residencial): U de cada elemento (tabla
  3.1.1.a), `K = H_tr / A` frente a `K_lim` interpolado en V/A (3.1.1.b), `q_sol;jul` ≤ 2,00
  kWh/m²·mes (3.1.2) y `n50` (3.1.3.b, solo si la superficie útil pasa de 120 m²). El DB-HE
  2019 no limita la demanda (limita la energía primaria, HE0, que necesita las instalaciones):
  la demanda se da, no se comprueba.

**Limitaciones**: una zona; sin sombras de obstáculos ni del alero, sin persianas ni toldos
(el modelo no los tiene todavía), sin ganancias solares en los opacos ni pérdidas al cielo; el
terreno a la temperatura exterior del mes; refrigeración sin intermitencia (algo por encima);
materiales genéricos. El [export a EnergyPlus](#estudios) (siguiente PR) da una segunda opinión
horaria.

Comprobado a mano (`tests/test_energy.py`): la **casa caja** `House.simple(10, 8)` con la
construcción `modern` en D3: muros 95,55 m² × 0,3668 = 35,05 W/K, hastiales 22,41 m² → 8,22,
cubierta 97,66 m² × 0,2584 = 25,24, solera 80 m² × 0,5116 = 40,93, ventanas 3,36 m² × 1,640 =
5,51, puerta 4,16, puentes 18,31 → **H_tr = 137,41 W/K**, A = 300,87 m², **K = 0,457 W/m²K**
(K_lim 0,487 en D3 ✔); V = 336,0 m³; n50 (Anejo H) 6,55 h⁻¹. Con eso, calefacción **25 / 103 /
135 kWh/m²·año** en A3 / D3 / E1 y refrigeración 7,7 kWh/m²·año en D3. También a mano: el
método mensual sin ganancias (`H·Δθ·t`) y con ganancias iguales a las pérdidas (η = a/(a+1)),
las consignas (19 y 26 °C) y las ganancias internas (4,81 W/m²) del Anejo D.

```bash
docker compose run --rm blender pytest tests/test_energy.py
```

### Exportación a EnergyPlus

`blender/physics/energyplus.py` + `weather.py`, `export_energyplus` (MCP) y *exporta a
EnergyPlus* (chat: adjunta `house.idf`). El IDF se escribe en Python puro; EnergyPlus **no** es
una dependencia del servicio Celaut. Un perfil opcional de compose (`dev/energyplus/Dockerfile`:
EnergyPlus 26.2 para CPU y el zip oficial de climas del CTE, ambos con sha256 fijado, 740 MB) lo
simula:

```bash
docker compose --profile energyplus run --rm energyplus            # tests/test_energyplus.py, con las simulaciones
docker compose --profile energyplus run --rm energyplus python3 -m blender.physics.energyplus examples/cottage.json /out/energyplus/cottage --run
```

* **Modelo**: una zona (como el método mensual). Muros exteriores de cada planta con sus
  ventanas y puertas en su sitio, los dos faldones y los hastiales, el suelo de cada habitación
  de la planta baja, y las partes sin planta encima o debajo como celdas; tabiques y forjados
  como `InternalMass` (cuentan su inercia). Construcciones de las capas (`Material`,
  `Material:AirGap`); los puentes térmicos del estudio mensual (Σψ·L) se suman a los muros
  subiendo la conductividad de todas sus capas por un factor (mismo H_tr, misma masa); la
  solera tiene la U de la tabla 3 del DA DB-HE/1 y el terreno la temperatura exterior del mes.
  Ventanas `SimpleGlazingSystem` (Uw de cada ventana, SHGC = g·(1 − marco)). Termostato y
  ganancias internas **hora a hora** del Anejo D (laborables y fines de semana), ventilación +
  infiltración como en el método mensual, `IdealLoadsAirSystem`: su calor y frío sensibles
  son la demanda.
* **Clima**: el fichero `zonaXX.met` del CTE pasado a EPW (punto de rocío, radiación normal
  directa, infrarroja del cielo; está en hora solar: el EPW lleva la zona horaria longitud/15
  para que el sol caiga donde lo tienen los datos).

**Comparación** (`out/energyplus/compare-*.json`, kWh/m²·año, calefacción / refrigeración):

| Casa | Método mensual | EnergyPlus | Diferencia |
|---|---|---|---|
| caja `modern` 10 × 8, D3 | 103,4 / 7,7 | 77,4 / 13,9 | +34 % / −45 % |
| caja, E1 | 134,5 / 0,0 | 103,7 / 1,5 | +30 % / — |
| caja, B4 | 40,4 / 12,5 | 25,5 / 20,7 | +59 % / −40 % |
| `cottage`, D3 | 96,6 / 10,1 | 71,9 / 18,3 | +34 % / −45 % |

No se fuerza el acuerdo. La mayor parte de la diferencia en calefacción es **la radiación solar
que absorben muros y cubierta**, que el método mensual no cuenta: con la absortividad solar de
los opacos a 0,01, EnergyPlus da 98,9 kWh/m²·año de calefacción para el cottage en D3 (el
mensual, 96,6: −2 %) y 4,9 de refrigeración. La refrigeración del mensual queda por encima de
ese caso (no tiene la parada de la mañana del Anejo D) y por debajo del caso real (le faltan
esas ganancias). Sumar las ganancias solares de los opacos al método mensual (UNE-EN ISO 13790,
11.3.4) es el siguiente paso natural.

```bash
docker compose run --rm blender pytest tests/test_energyplus.py   # sin EnergyPlus: IDF y EPW
```

### Acústica (CTE DB-HR)

`blender/physics/acoustics.py`, `acoustic_study` (MCP) y *estudio acústico* / *ruido exterior de
68 dBA* / *acoustic study* (chat: tabla de elementos y de habitaciones). Una casa es **una sola
unidad de uso**: el DB-HR le pide la tabiquería y las fachadas; los forjados y medianerías solo
tienen límites entre viviendas distintas (se dan como información).

* **Aislamiento a ruido aéreo de cada elemento, R_A**: la **ley de masa** del DB-HR (Anejo A,
  ec. A.15 `16,6·lg m + 5` si m ≥ 150 kg/m², A.16 `36,5·lg m − 38,5` si no) con la masa de
  todas las capas; si una capa aislante o de aire separa dos hojas, es un sistema
  masa-muelle-masa: `f0 = 160·√(s'·(1/m1 + 1/m2))` y la mejora (o pérdida) **ΔR** de los
  trasdosados de **UNE-EN ISO 12354-1, anexo D** (tabla D.1). `s'` = 111/d (d en mm) para lana
  mineral, fibra de madera o aire; EPS 30, XPS 100, PUR 60 MN/m³ (valores típicos pegados).
  Por eso un SATE de EPS bajo un revoco fino pierde algún dB y un trasdosado de lana mineral
  gana. Por debajo de ~50 kg/m² la ley de masa se queda corta: se marca *ligero*.
* **Fachada y cubierta de cada habitación protegida** (dormitorios y estancias; no cocinas,
  baños, pasillos): `D2m,nT,Atr = R_A,tr + 10·lg(V / (6·T0·S))` (ec. 3.17 del DB-HR, sin
  transmisiones indirectas ni forma de fachada), con el R_A,tr de muro (R_A − 4), ventanas
  (sencillo 24, doble 28, bajo emisivo 29, triple 31 dBA) y puertas (20) combinado por áreas.
  Límite de la **tabla 2.1** según el ruido exterior `Ld` del emplazamiento (`set_site ld`; sin
  dato, 60 dBA como dice el DB-HR): 30/32/37/42/47 dBA en dormitorios, 30/30/32/37/42 en estancias.
* **Tabiquería**: R_A ≥ 33 dBA (DB-HR 2.1.1 a.i).
* **Tiempo de reverberación** de cada habitación vacía (Sabine, ec. 3.25): `T = 0,16·V/A` con
  los coeficientes de absorción medios del acabado interior de suelo, techo, paredes, ventanas
  y puertas. El DB-HR no lo limita en viviendas (solo aulas 0,7 s y comedores 0,9 s, que se
  muestran como referencia); una habitación vacía de acabados duros da ~2 s, amueblada ~0,5 s.
* **Impacto** de forjados macizos: `L_n,w = 164 − 35·lg m` (ec. A.26), información.

**Limitaciones**: sin transmisiones indirectas (flancos) ni ensayos; aproximaciones de C y Ctr;
coeficientes de absorción típicos; habitaciones vacías.

Comprobado a mano (`tests/test_acoustics.py`): 200 kg/m² → 43,20 dBA, 100 kg/m² → 34,50; 24 cm
de ladrillo macizo enlucido (555,3 kg/m²) → **50,56 dBA**; 15 cm de hormigón + 5 cm de lana
mineral + PYL: f0 = **68,9 Hz**, ΔR = +11,07 → **R_A = 58,93 dBA**; la fachada y el T de la casa
caja, término a término.

```bash
docker compose run --rm blender pytest tests/test_acoustics.py
```

### Luz natural

`blender/physics/daylight.py`, `daylight_study` (MCP) y *¿cuánta luz natural tiene?* / *luz
natural* / *daylight study* (chat: una fila por habitación). El CTE no exige luz natural en
viviendas, así que la referencia son las recomendaciones habituales.

* **Factor de luz diurna medio** de cada habitación con cielo cubierto (BRE 209 "Site layout
  planning for daylight and sunlight", 2011, y BS 8206-2:2008):
  `DF = T·A_w·θ / (A·(1 − R²))` (%), con `A_w` el área de vidrio de sus ventanas (sin marco),
  `T` la transmisión luminosa del vidrio (UNE-EN 410, valores típicos: sencillo 0,90, doble
  0,81, bajo emisivo 0,78, triple 0,70) × 0,91 (difusa) × 0,92 (suciedad), `θ` el ángulo de
  cielo visible desde el centro de la ventana (90° menos las obstrucciones del emplazamiento:
  nuevo `site.obstruction`, *edificios enfrente a 20 grados*), `A` el área de todas sus
  superficies y `R` su reflectancia media según el acabado interior (yeso pintado claro 0,7,
  baldosa 0,4, madera 0,3–0,4, vidrio 0,1…).
* **Mínimos** de BS 8206-2: cocinas 2 %, estancias 1,5 %, dormitorios 1 % (baños, pasillos,
  trasteros: ninguno; el tipo sale del nombre de la habitación). UNE-EN 17037 (que sustituyó a
  BS 8206-2) pide una iluminancia en una parte de la habitación y de las horas de luz que
  depende del clima del lugar; el factor medio es su primera aproximación habitual. La
  iluminancia media con 10 000 lx fuera se da como orientación.

**Limitaciones**: un valor por habitación (sin distribución, uniformidad ni línea de no-cielo),
cielo cubierto, sin la sombra del alero ni del grosor del muro, sin simulación (un render de
Cycles de iluminancia queda para más adelante).

Comprobado a mano (`tests/test_daylight.py`): la casa caja (80 m², dos ventanas de 1,4 × 1,2 m
con doble bajo emisivo): T = 0,653, A_w = 2,52 m², A = 260,8 m², R = 0,597 → **DF = 0,88 %**
(< 1,5 %: le faltan ventanas); con obstrucciones a 45° el DF se reduce a la mitad.

```bash
docker compose run --rm blender pytest tests/test_daylight.py
```

### Condensaciones

`blender/physics/condensation.py`, `condensation_study` (MCP) y *¿tiene riesgo de
condensaciones?* / *condensation risk* (chat: dos tablas y, si hace falta, la frase que lo
arregla). Según el **DA DB-HE/2** del CTE: dentro 20 °C y 55 % (vivienda, higrometría 3);
fuera la media mensual de temperatura y humedad del clima de referencia de la zona.

* **Superficiales**: `f_Rsi = 1 − 0,25·U` (ec. 9) de fachadas, cubierta y solera frente al
  `f_Rsi,min` de la tabla 1 (0,42 / 0,50 / 0,52 / 0,56 / 0,61 / 0,64 en α / A / B / C / D / E).
  Los puentes térmicos necesitan un cálculo 2D (UNE-EN ISO 10211): no están.
* **Intersticiales** (método de Glaser, 4.2, y balance mensual de **UNE-EN ISO 13788**): la
  temperatura cae con la resistencia de cada capa (ec. 14-16) y la presión de vapor con su
  espesor de aire equivalente `Sd = e·μ` (ec. 17-18); donde la recta superaría la presión de
  saturación, el agua condensa en esa interfaz, el perfil pasa a ser la línea más baja bajo las
  presiones de saturación y la tasa es `g = δ0·(pendiente que entra − la que sale)`, δ0 =
  2·10⁻¹⁰ kg/(m·s·Pa). Mes a mes el agua se acumula y se seca (una interfaz mojada se queda a
  saturación); dos años desde octubre, se informa el segundo. No se comprueban las soleras (el
  DA lo dice). **Criterio**: sin agua, o con agua que se seca en el año y no junto a un aislante
  (el DA no la admite en los aislantes).
* **Barrera de vapor**: `set_vapour_barrier` (*pon barrera de vapor en la cubierta*) mete una
  lámina de polietileno de 1 mm por dentro del aislante. Las cubiertas por defecto (lana mineral
  bajo un tablero) y el trasdosado del `cottage` condensan sin ella: el estudio lo dice y la
  frase lo arregla. *usa los materiales del estilo modern* aplica las capas de un estilo.

**Limitaciones**: régimen estacionario mes a mes, sin capilaridad ni humedad inicial de obra,
sin puentes térmicos, sin lluvia ni radiación; propiedades genéricas (μ de cada material).

Comprobado a mano (`tests/test_condensation.py`): 15 cm de hormigón + 8 cm de lana mineral +
PYL en E1 (2,9 °C en enero): la interfaz hormigón | lana está a **3,753 °C**, p_sat **798,8 Pa**,
muy por debajo de la recta de vapor: condensa allí `δ0·((p_i − 798,8)/0,14 − (798,8 − p_e)/12)`
cada segundo (más de 1 kg/m² en el invierno); con barrera de vapor, < 5 g/m². Un SATE no
condensa en ninguna zona.

```bash
docker compose run --rm blender pytest tests/test_condensation.py
```

---

## Servicio Celaut (chat)

El repositorio es también un servicio Celaut: un microVM con Blender 5.1 sin
pantalla y un servidor de chat que sigue la interfaz **chat** de superapp
(`celaut-project/superapp` → `docs/celaut/chat.md`, revisión 6; gRPC sobre HTTP/2
en claro). Se habla con él desde la app superapp o desde cualquier cliente de
`chat.proto`. Usa widgets ```` ```html ````, formularios ```` ```keyboard ````
y archivos por hash SHA3-256.

```text
superapp ──gRPC h2c──▶ slot :50051 (http2 / grpc / chat)
                       service/app/server.py    ChatService + FileService
                       service/app/chat.py      historial, secuencia, eventos de Connect, archivos
                       service/app/architect.py la frase → intents.py → commands.py → House → widget + teclado
                       service/app/render.py    blender --background … build_house.py (Cycles, CPU)
```

**Un turno.** El usuario escribe en inglés o en español; no hay modelo de IA
ni red: un analizador convierte la frase en órdenes estructuradas
([Lenguaje natural](#lenguaje-natural-milestone-5)) que cambian el modelo paramétrico
(`blender.model`), y `House.validate()` decide. Un cambio que no valida no se guarda y la
respuesta dice por qué; una frase ambigua recibe una pregunta. La respuesta muestra las
órdenes en un bloque plegable. Cada respuesta lleva una tabla (bloque `html`), un
formulario (bloque `keyboard`: ancho, fondo, plantas, pendiente, estilo,
árboles, muros de piedra y **Aplicar y renderizar**) y 3 sugerencias. El título
de la conversación es el tamaño de la casa.

| El usuario dice | Qué hace |
|---|---|
| `Crea una casa de 120 m² con dos plantas y tres dormitorios` | 2 plantas, 60 m² por planta, salón + cocina abajo y 3 dormitorios arriba |
| `12 x 9`, `ancho 14`, `fondo 10`, `más grande`, `más ancha` | Cambia la planta con `House.resize()` (los huecos guardan su posición) |
| `3 plantas`, `añade una planta`, `quita una planta` | Copia la planta de arriba (la puerta pasa a ser ventana) o quita la última |
| `4 habitaciones`, `3 dormitorios` | Rehace las plantas como una fila de habitaciones con puerta y ventanas |
| `pendiente 40`, `estilo medieval`, `muros de piedra`, `8 árboles`, `semilla 3`, `otra variación` | Campos del `House` y del `Roof` |
| `añade una ventana`, `quita una ventana` | Ventana en el hueco libre más grande de una pared exterior |
| `añade una puerta`, `quita una puerta` | Puerta en el tramo libre más largo de una pared exterior de la planta baja |
| `añade una habitación de 4 x 3`, `quita la habitación dormitorio_2` | `create_room` (adosada al este) y `delete_room` |
| `grosor de pared 30 cm`, `alero 0,8` | Grosor de las paredes de cada planta y alero del tejado |
| `terreno 60`, `relieve 1.5`, `sin camino`, `sin hierba`, `20 rocas`, `añade 2 árboles` | El entorno (`create_terrain`, `add_path`, `add_vegetation`, `add_tree`) |
| `ejemplo cottage`, `ejemplo medieval`, `nueva casa`, un JSON pegado | Carga `examples/*.json`, la casa por defecto o el JSON (validado) |
| `añade un porche al sur y ponle una puerta`, `haz la cocina un metro más ancha`, `pon 2 ventanas grandes en el salón`, `quita la pared entre la cocina y el salón` | Habitaciones por su nombre o su tipo, valores relativos, varios pasos en un lote (ver [Lenguaje natural](#lenguaje-natural-milestone-5)) |
| `json`, `deshacer`, `deshaz 3`, `rehacer`, `ayuda` | Muestra el modelo, deshace / rehace (hasta 20 pasos), ayuda |
| `renderiza` / `renderiza borrador` / `renderiza alta` | Render 1024×768 / 640×480 / 1600×1200 |
| `anima la construcción`, `vídeo`, `time-lapse` (`… normal` / `… alta`) | Vídeo MP4 de la construcción, 480×360 (640×480 / 960×720), 24 fps |

Solo existe el tejado a dos aguas (Milestone 1): `tejado plano` o `a cuatro
aguas` reciben esa respuesta.

**Un render.** La respuesta crece mientras Cycles renderiza (texto y eventos
`MessageProgress` con las muestras). Un mensaje abierto no puede recibir partes
que no son texto (chat.md 5.2), así que los archivos llegan en un segundo
mensaje del asistente con el mismo `reply_to_message_id`: `image/png` (el
render), `application/json` (el modelo, `house.json`) y
`application/x-blender` (la escena, `house.blend`), y `model/gltf-binary` (la escena
en glTF, `house.glb`, para un visor 3D) si Blender lo pudo exportar. El cliente los descarga
con `FileService.DownloadFile` por su hash SHA3-256.

**Un vídeo.** `anima la construcción` (o el botón **Vídeo de la construcción** del
teclado) ejecuta `build_house.py --animate`: el progreso son los fotogramas
(`Frame n/N`) y el segundo mensaje trae `video/mp4` (`construction.mp4`, 0,4–0,6 MB) y
`house.json`. chat.proto no tiene una parte de vídeo, así que va como `FileReference`;
el visor web lo muestra en un `<video>` (la pasarela sirve rangos de bytes). **De momento el
vídeo es solo para la web**: no se propone una parte de vídeo para chat.md, y un cliente
de chat que no lo muestre lo ve como un archivo más. El usuario solo envía
texto: `accepted_mime_types` está vacío y una subida recibe `unsupported_media`.

**Empaquetado.** `.service/` en la raíz:
`service.json` (slot `http2`/`grpc`/`chat` en el puerto 50051, `linux/amd64`,
8 CPU, 3 GiB, 4 GiB de disco, sin red ni variables; con 8 CPU el vídeo borrador del chat
tarda alrededor de minuto y medio, y un render `alta` llega a unos 2 GiB de memoria), `pack_config.json` (lista
`include`) y el `Dockerfile` (Blender 5.1.2 oficial comprobado por sha256, sin
los kernels de GPU; los stubs de `chat.proto` se generan en una etapa de
construcción; un render de 1 muestra en la construcción comprueba las
bibliotecas). Blender no publica binarios Linux arm64, así que no hay variante
arm64.

```bash
nodo pack .                          # en un nodo x86_64 con KVM
nodo execute <service_id>            # el slot del chat sale en Instance.uri_slot
python3 client/chat_client.py <host:puerto> "Crea una casa de 120 m2 con dos plantas" "renderiza borrador"
```

**Tests** (sin Blender: un renderizador falso escribe los archivos):

```bash
python3 -m venv .venv && .venv/bin/pip install -r service/requirements-dev.txt
PATH=$PWD/.venv/bin:$PATH sh service/gen_proto.sh
.venv/bin/python -m pytest -q service/tests tests
```

`service/proto/chat.proto` es una copia de `docs/celaut/chat.proto` de superapp
(master 9e5501f0, el archivo cambió por última vez en a495fbb6); si la especificación
cambia, se copia el archivo entero. Esa copia ya trae la ronda 12 de chat.md (§5.9,
**propuesta, pendiente de revisión**): las partes `contract` (`ContractCard`) y `service`
(`ServiceCard`) de un mensaje del asistente. Es un añadido puro (campos 8 y 9 de
`ContentPart` y mensajes nuevos), así que no cambia nada en el cable: el servicio no las
envía y rechaza un mensaje de usuario que las traiga (como cualquier parte que un cliente
no puede enviar), y el visor web las ignora, como pide chat.md a un cliente que no las
conoce. Si la ronda 12 cambia al aceptarse, se vuelve a copiar.
