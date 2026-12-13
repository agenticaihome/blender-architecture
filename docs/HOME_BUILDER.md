# Home Builder 5 y nuestra casa

[Home Builder 5](https://extensions.blender.org/add-ons/home-builder-5/) de Andrew Peel
(creativedesigner3d.com): diseño de interiores en Blender — paredes, habitaciones, puertas y
ventanas que cortan las paredes, muebles de cocina, baño y armarios paramétricos, escaleras,
molduras y vistas 2D (planta, alzados, vista 3D) con cotas, exportables a PDF.

## La extensión

| | |
|---|---|
| Licencia | **GPL-3.0-or-later** (`blender_manifest.toml` y `LICENSE` del zip; extensions.blender.org exige GPL). Igual que nuestro addon. |
| Versión instalada | **5.2.4**, `blender_version_min = "5.1.0"`: vale para nuestro Blender 5.1.2 (la 5.1.0 pide ≥ 5.0.0 y también vale; la 5.2.4 trae más: escaleras, armarios, superficies). |
| Archivo | `add-on-home-builder-5-v5.2.4-linux-x64.zip`, 44 031 026 bytes, sha256 `298d8ddcd943e5149897db770e4f13afdf75e6a3b26a513f6a71ff56fe07879a` (fijado en `.service/Dockerfile`: está en la imagen del servicio Celaut y, por tanto, en las de compose). Lleva la rueda de Pillow cp313 para Linux (exportar PDF). |
| Descarga | La URL de la API de extensiones `https://extensions.blender.org/download/sha256:<hash>/<archivo>` responde **302** a `/media/files/…`: hay que seguir la redirección (`curl -L`, `urllib`). No dio 403 (a diferencia de download.blender.org). |
| Registro | Sin ventana (`--background`): se instala y registra en 1,5–2,2 s; sus operadores existen y un muro se crea desde Python (`tests/test_homebuilder_in_blender.py`). Con ventana: menú *Home Builder* y pestaña del panel lateral en el editor. |

## Qué hay dentro (leído en su código, 5.2.4)

* **Muro** = un objeto malla con un modificador Geometry Nodes `GeoNodeWall` (entradas
  `Length`, `Height`, `Thickness`, `Left/Right Angle`, materiales) y la marca `IS_WALL_BP`; un
  hijo `obj_x` en el extremo; origen en el inicio, a lo largo de +X, **cara interior en Y=0**
  y el grosor hacia +Y. Las esquinas: restricciones `COPY_LOCATION` entre muros encadenados o
  extremos que coinciden (0,01 m), y ángulos de inglete (`update_all_wall_miters`).
* **Habitación** = una **escena** de Blender (`IS_ROOM_SCENE`); el suelo y el techo salen de
  cadenas cerradas de muros.
* **Puerta / ventana** = una caja `GeoNodeCage` (`IS_ENTRY_DOOR_BP` / `IS_WINDOW_BP`) hija de un
  muro de Home Builder, con un cortador y un booleano EXACT en ese muro.
* **Muebles**: se colocan contra muros de Home Builder (leen `Length`/`Thickness` del
  modificador); contra cualquier otra malla caen sueltos al suelo.
* **Vistas 2D**: cada vista es una escena nueva (`IS_LAYOUT_VIEW`) con cámara ortográfica,
  Workbench y Freestyle / Line Art. La planta solo recoge objetos `IS_WALL_BP` y sus hijos;
  los alzados necesitan un muro. Cotas automáticas solo de anchos de muebles en alzados; las
  demás cotas y textos son herramientas con ratón.
* **Casi todo es modal** (ratón): dibujar muros, poner puertas, ventanas, muebles, escaleras,
  cotas. Lo que no: `GeoNodeWall` desde Python, los operadores `update_*`, las vistas (con
  ventana: usan `context.window`, fallan con `--background`), `create_stair_mesh(...)`.
* Unidades internas en metros; por defecto muestra pulgadas (muros de 6", techo de 96"):
  hay que poner la escena en métrico.

## La prueba (`dev/editor/homebuilder_spike.sh`)

```bash
docker compose --profile editor exec editor sh dev/editor/homebuilder_spike.sh   # → out/homebuilder/
```

En un Blender con ventana: nuestra casa (`cottage.json`) con nuestro generador; cada pared de la
planta baja **rehecha como muro de Home Builder** desde nuestro modelo (largo, grosor, alto,
posición: nuestra línea es el centro del muro, la suya la cara interior), nuestras paredes
ocultas; luego su **vista de planta** + `generate_2d_plan` y un **alzado**, renderizados.

Resultado:

* ✅ 10 muros de Home Builder, todos con geometría, en su sitio (planta correcta, incluidos
  los tabiques).
* ✅ Su planta (`plan.png`, Workbench + Freestyle) y su alzado salen de nuestra casa.
* ❌ Sin huecos: nuestras ventanas y puertas quedan flotando delante de sus muros sin cortar,
  y la planta no tiene sus cortes; para eso habría que crear sus `GeoNodeCage` (el código
  de su operador modal, unas 100 líneas por copiar).
* ❌ Esquinas sin inglete (`Left Angle` = 0): sus cadenas se reconocen por extremos que
  coinciden y nuestros segmentos no están orientados ni desplazados como los suyos.
* ❌ Los textos del cajetín salen como cuadrados (falta la fuente que usa en el contenedor).
* Tejado, terreno, materiales: no son cosa suya; siguen siendo los nuestros.

![planta de Home Builder de nuestro cottage](preview_homebuilder_plan.png)

*La vista de planta de Home Builder (`create_plan_view` + `generate_2d_plan`) de los muros
rehechos desde `cottage.json`: sin huecos ni ingletes todavía.*

## Recomendación

1. **Ahora (este PR)**: Home Builder instalado en el editor, sin integración. Sirve tal cual
   para dibujar un interior a mano sobre nuestra casa (sus muros nuevos, sus muebles) y para
   ver lo que ofrece.
2. **Paso "interior"** (siguiente PR, si interesa): un operador / orden
   `interior_from_house` que, después de nuestro generador, crea **una escena-habitación de
   Home Builder por cada habitación nuestra** con sus muros (como en la prueba, pero en cadena
   cerrada y en sentido horario para tener ingletes y suelo/techo) y sus puertas y ventanas
   como `GeoNodeCage` en la misma posición que las nuestras; nuestras paredes se ocultan en
   esas escenas. Entonces el usuario coloca muebles con sus herramientas, y sus plantas y
   alzados con cotas salen solos. Hay que regenerarlo cuando cambia nuestro modelo (los
   muebles se perderían, o se guardan aparte con su posición relativa al muro).
3. **No** marcar nuestras mallas como `IS_WALL_BP`: todo Home Builder lee las entradas del
   modificador `GeoNodeWall`; fallaría o las ignoraría.
4. Riesgo: usamos funciones internas (`hb_types.GeoNodeWall`, `operators.walls`), no una API
   publicada; fijar la versión (como ahora con el sha256) y probarla en CI
   (`tests/test_homebuilder_in_blender.py`).
5. Para la planta con cotas **sin** Home Builder: nuestra propia vista 2D (Freestyle o
   Grease Pencil desde el modelo, que ya conoce habitaciones, huecos y medidas) es
   alternativa más estable; decidir si merece la pena depender de él.
