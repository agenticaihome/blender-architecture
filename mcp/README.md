# MCP

`server.py` es la interfaz de los agentes: un servidor MCP mínimo con las herramientas de la
casa (las personas usan la web: Blender en el navegador). El README principal lo explica en
[Servidor MCP](../README.md#servidor-mcp): herramientas, cómo conectar un cliente y el
servicio `mcp` de `docker-compose.yml`.

Sigue el orden de §17: `MCP → Python → Blender`. El servidor es una capa fina: el transporte
(JSON-RPC 2.0 por stdio o Streamable HTTP, solo biblioteca estándar), la comprobación de los
argumentos y la casa de cada sesión (`HouseSession`: la casa, su historial y el enlace en vivo
con el Blender del editor). Las herramientas se describen en `service/app/tools.py`, y cada
herramienta que cambia la casa es una orden estructurada (§20) que corre
`service/app/commands.py` → `blender/model/edits.py`, con el historial de deshacer / rehacer;
`interpret` es `service/app/intents.py`; el render es `service/app/render.py` → `build_house.py`.

```text
herramienta MCP (mcp/server.py, comprueba los argumentos con su inputSchema)
    ↓  {"action": "create_room", …}  ← una orden estructurada (o las de una frase: interpret)
commands.execute (app/commands.py) → blender/model/edits.py, sobre una copia de la casa
    ↓  House.validate() + JSON    ← todo o nada: un cambio que no valida no se guarda
History (undo / redo)          → live.Pusher: el Blender del editor reconstruye la casa ($EDITOR_ADDR)
Renderer.render()                 ← blender --background … build_house.py (Cycles, CPU)
```

```bash
python3 mcp/server.py                        # stdio
python3 mcp/server.py --http 127.0.0.1:8765  # http://127.0.0.1:8765/mcp
docker compose run --rm blender pytest mcp   # tests (stdio, HTTP, sesiones, editor en vivo, render real)
```

## `schemas/house_schema.json`

Un JSON Schema (draft 2020-12) del modelo de la casa: el mismo documento que lee y escribe
`blender/model/house.py`, y el que devuelven `get_house` y las demás herramientas en `house`.

```bash
pip install check-jsonschema
check-jsonschema --schemafile mcp/schemas/house_schema.json examples/*.json
```

## Herramientas

Las de la casa (`get_house`, `create_house`, `delete_house`, `modify_house`,
`set_house_json`, `undo`, `redo`, `render_house`, `animate_house`, `export_house`), las del
lenguaje natural (`execute_commands`: varias órdenes, todo o nada; `interpret`: qué órdenes
salen de una frase) y las de §18:
habitaciones, paredes, huecos, tejado y entorno (`create_room` … `add_path`). La tabla con sus
argumentos está en el [README principal](../README.md#servidor-mcp).

`check_house` (1.3.0) revisa la casa con las reglas de arquitectura (blender/model/rules.py):
los problemas con su gravedad y dónde; las herramientas que cambian la casa traen `warnings`
(lo que el cambio añadió). Ver [Reglas de arquitectura](../README.md#reglas-de-arquitectura-revisar-la-casa).
