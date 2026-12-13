"""The answers of the chat: a small house architect with no AI model.

It works as the basic bot of Copa-ai/personal-nutrition (docs/chat-arquitectura.md, 2g): it
reads plain sentences in English or Spanish, changes the parametric model of this repository
(`blender.model.House`), and answers with an HTML widget (chat.md 5.4) and a keyboard form
(chat.md 5.5), both as text in a `TextContent`. A render runs the unchanged
`build_house.py` in headless Blender and posts the PNG, the house JSON and the .blend; the
construction video (README section 16) is the same with `--animate`: an MP4.

One instance is one conversation and one house (chat.md section 2, "Session"). A message goes
through the pipeline of README section 20: the intent parser (app/intents.py) turns it into
structured commands (the tools of the house, app/tools.py), the executor (app/commands.py)
checks and runs them all or nothing (`House.validate()` after each one; a refused command keeps
the old house), and the history keeps undo and redo. The answer shows the commands it ran.
"""

import html
import json
import os
import re
import tempfile

from blender.model import House, construction, edits
from blender.physics import acoustics, climate, condensation, daylight, energy, energyplus, materials
from blender.model.edits import (EXAMPLES, MAX_FLOORS, OPS, STYLES, add_window,  # noqa: F401
                                 check_side, load_example, new_house, remove_window, set_area,
                                 set_floor_count, set_floor_height, set_floors, set_name,
                                 set_pitch, set_room_count, set_rooms, set_seed, set_size,
                                 set_stone, set_style, set_trees, snap)

from . import commands as cmds
from . import intents
from .intents import PRESETS, count, fold, num  # noqa: F401
from .render import ANIMATION, QUALITY, RenderError

SPANISH = re.compile(r"\b(casa|planta|plantas|ancho|ancha|fondo|tejado|ventana|ventanas|renderiza|hola|ayuda|"
                     r"dormitorios?|habitaciones?|arboles|estilo|piedra|nueva|deshacer|deshaz|rehacer|rehaz|quita|"
                     r"anade|pon|ponle|quiero|haz|hazla|muestra|ensename|mas|metros?|con|una|dos|tres|anima|"
                     r"construccion|construyela|puerta|puertas|terreno|camino|hierba|rocas|alero|relieve|grosor|"
                     r"pared|paredes|salon|cocina|dormitorio|porche|bano|mueve|divide|entre|norte|sur|oeste|"
                     r"grande|grandes|inclinado|cual|el|la|los|las|del|al|aislamiento|fachadas?|ladrillo|hormigon|vidrio|"
                     r"zona|orientada|materiales|envolvente|tabiques|cubierta|madera|estudio|energetico|energia|"
                     r"calefaccion|refrigeracion|demanda|ejemplo|cuanta|cuanto|acustico|ruido|exporta|luz|natural|"
                     r"obstruccion|enfrente|condensaciones|humedad|moho)\b")
ENGLISH = re.compile(r"\b(the|house|floors?|render|width|depth|please|add|with|and|make|wider|bigger|"
                     r"kitchen|room|rooms|door|window|windows|redo|move|remove|steeper|it|energy|study|"
                     r"heating|cooling|insulation|walls|made|glazing|frames|zone|facing|acoustic|noise|export|"
                     r"daylight|light|obstruction|condensation|mould|mold|damp)\b")
LABELS_ES = [(r"\bfloor height\b", "altura de planta"), (r"\bfloor\(s\)", "planta(s)"),
             (r"\bno trees\b", "sin árboles"), (r"\btrees\b", "árboles"), (r"\bstyle\b", "estilo"),
             (r"\bpitch\b", "pendiente"), (r"\bstone walls on\b", "muros de piedra"),
             (r"\bstone walls off\b", "sin muros de piedra"), (r"\bseed\b", "semilla"),
             (r"\ba window on\b", "una ventana en"), (r"\bone window less\b", "una ventana menos"),
             (r"\ba door on\b", "una puerta en"), (r"\bone door less\b", "una puerta menos"),
             (r"\b(\d+) windows less\b", r"\1 ventanas menos"), (r"\b(\d+) windows\b", r"\1 ventanas"),
             (r"\bdeleted room\b", "habitación quitada"), (r"\broom (?=\S+ \S+ x)", "habitación "),
             (r"\broom (?=\S+ at \()", "habitación "), (r"\bat \(", "en ("), (r"\bmoved\b", "movidas"),
             (r"\bon floor\b", "en la planta"), (r"\bremoved\b", "quitado"), (r"\bless in\b", "menos en"),
             (r"\bwalls of floor (\d+) (\S+) m thick\b", r"paredes de la planta \1 de \2 m"),
             (r"\bwall across (\S+) at\b", r"pared que divide \1 en"), (r"\bnew room\b", "habitación nueva"),
             (r"\bdeleted wall\b", "pared quitada"), (r"\bare now\b", "ahora son"), (r"\band\b", "y"),
             (r"\boverhang\b", "alero"), (r"\bgable roof\b", "tejado a dos aguas"), (r"\bridge\b", "cumbrera"),
             (r"\bno path\b", "sin camino"), (r"\bpath\b", "camino"), (r"\bno grass\b", "sin hierba"),
             (r"\bgrass\b", "hierba"), (r"\brocks\b", "rocas"), (r"\brelief\b", "relieve"),
             (r"\bterrain\b", "terreno"), (r"\bloaded\b", "cargada"),
             (r"\bexample\b", "ejemplo"), (r"\bnew house\b", "casa nueva"), (r"\bname\b", "nombre"),
             (r"\bconstruction of\b", "construcción de"), (r"\bexterior_wall\b", "fachadas"),
             (r"\binterior_wall\b", "tabiques"), (r"\bground_floor\b", "suelo"),
             (r"\bintermediate_floor\b", "forjados"), (r"\bexterior walls\b", "fachadas"),
             (r"\binterior walls\b", "tabiques"), (r"\bwithout insulation\b", "sin aislamiento"),
             (r"\bcm of\b", "cm de"), (r"\bm thick\b", "m de espesor"), (r"\bwindows:", "ventanas:"),
             (r"\bframe\b", "marco de"), (r"\bsite:", "emplazamiento:"),
             (r"\bclimate zone\b", "zona climática"), (r"\bnorth (\S+) deg\b", r"norte a \1°"),
             (r"\bzone\b", "zona"), (r"\boutdoor noise\b", "ruido exterior"),
             (r"\bobstructions (\S+) deg\b", r"obstrucciones a \1°"),
             (r"\bwithout vapour barrier\b", "sin barrera de vapor"),
             (r"\bvapour barrier inside the\b", "barrera de vapor por dentro de"),
             (r"\broof\b", "cubierta")] + [
    (r"(?<!\w)%s(?!\w)" % re.escape(m.en.lower()), m.es.lower()) for m in materials.MATERIALS.values()] + [
    (r"(?<!\w)%s(?!\w)" % re.escape(v["en"]), v["es"]) for v in list(materials.GLAZINGS.values()) + list(materials.FRAMES.values())]
MAX_SIDE = edits.MAX_SIDE


def language(text, current=0):
    """0 (English) or 1 (Spanish): the one with more of its words; a tie keeps ``current``."""
    low = fold(text)
    es, en = len(SPANISH.findall(low)), len(ENGLISH.findall(low))
    return 1 if es > en else 0 if en > es else current

T = {
    "help": (
        "I design a small house and render it with Blender (Cycles, on the CPUs of the node).\n\n"
        "Tell me what you want, for example:\n"
        "- *A house of 120 m2 with two floors and three bedrooms, then render*\n"
        "- *12 x 9*, *3 floors*, *pitch 40*, *style medieval*, *stone walls on*, *8 trees*\n"
        "- *add a window*, *add a door*, *bigger*, *another layout*, *undo*, *redo*, *json*\n"
        "- *add a kitchen to the north and give it a door*, *make the kitchen 1.5 m wider*\n"
        "- *put 2 large windows in the living room*, *remove the wall between the kitchen and the living room*\n"
        "- *add a room 4 x 3*, *remove room bedroom_2*, *wall thickness 0.3*, *overhang 0.8*\n"
        "- *terrain 60*, *relief 1.5*, *no path*, *no grass*, *20 rocks*, *add 2 trees*\n"
        "- *example cottage* or *example medieval*, or paste a house JSON\n"
        "- *render* (or *render draft* / *render high*)\n"
        "- *animate the construction*: a short video of the house being built (MP4)\n"
        "- *8 cm of insulation on the walls*, *set the walls to brick with mineral wool*, *triple glazing*, "
        "*PVC frames*, *in Burgos at 900 m*, *climate zone D3*, *facing north*, *n50 3*, *what is it made of?*",
        "Diseño una casa pequeña y la renderizo con Blender (Cycles, en las CPU del nodo).\n\n"
        "Dime lo que quieres, por ejemplo:\n"
        "- *Una casa de 120 m2 con dos plantas y tres dormitorios, y renderiza*\n"
        "- *12 x 9*, *3 plantas*, *pendiente 40*, *estilo medieval*, *muros de piedra*, *8 árboles*\n"
        "- *añade una ventana*, *añade una puerta*, *más grande*, *otra variación*, *deshacer*, *rehacer*, *json*\n"
        "- *añade un porche al sur y ponle una puerta*, *haz la cocina un metro más ancha*\n"
        "- *pon 2 ventanas grandes en el salón*, *quita la pared entre la cocina y el salón*\n"
        "- *añade una habitación de 4 x 3*, *quita la habitación dormitorio_2*, *grosor de pared 0.3*, *alero 0.8*\n"
        "- *terreno 60*, *relieve 1.5*, *sin camino*, *sin hierba*, *20 rocas*, *añade 2 árboles*\n"
        "- *ejemplo cottage* o *ejemplo medieval*, o pega un JSON de casa\n"
        "- *renderiza* (o *renderiza borrador* / *renderiza alta*)\n"
        "- *anima la construcción*: un vídeo corto de la casa construyéndose (MP4)\n"
        "- *pon 8 cm de aislamiento en las fachadas*, *paredes de ladrillo con lana mineral*, *triple vidrio*, "
        "*carpintería de PVC*, *en Burgos a 900 m*, *zona climática D3*, *orientada al norte*, *n50 de 3*, "
        "*¿de qué está hecha?*"),
    "unknown": ("I did not understand that. Here is what I can do.",
                "No lo he entendido. Esto es lo que sé hacer."),
    "changed": ("Done: %s.", "Hecho: %s."),
    "nochange": ("The house did not change.", "La casa no ha cambiado."),
    "invalid": ("I cannot do that: %s. The house stays as it was.",
                "No puedo hacerlo: %s. La casa se queda como estaba."),
    "roof": ("Only a gable roof exists for now (hip and flat roofs come later).",
             "Solo hay tejado a dos aguas en el Milestone 1 (a cuatro aguas y plano llegan después)."),
    "undo": ("Undone (%s). ", "Deshecho (%s). "),
    "noundo": ("There is nothing to undo.", "No hay nada que deshacer."),
    "redo": ("Redone (%s). ", "Rehecho (%s). "),
    "noredo": ("There is nothing to redo.", "No hay nada que rehacer."),
    "understood": ("Understood: %d command(s)", "Entendido: %d orden(es)"),
    "refused": ("Refused: %d command(s)", "Rechazado: %d orden(es)"),
    "k_redo": ("Redo", "Rehacer"), "say_redo": ("Redo", "Rehacer"),
    "w_history": ("Undo / redo", "Deshacer / rehacer"),
    "w_shell": ("Envelope U (W/m2K)", "Envolvente U (W/m2K)"),
    "shell": ("walls %s · roof %s · windows %s · zone %s", "fachadas %s · cubierta %s · ventanas %s · zona %s"),
    "c_title": ("Construction of the house%s", "Construcción de la casa%s"),
    "c_default": (" (defaults of the style: say what it is made of to change them)",
                  " (la del estilo, por defecto: di de qué está hecha para cambiarla)"),
    "c_head": (("Element", "Layers (outside → inside)", "cm", "U W/m2K"),
               ("Elemento", "Capas (exterior → interior)", "cm", "U W/m2K")),
    "e_title": ("Energy study (CTE DB-HE, monthly method) — climate zone %s",
                "Estudio energético (CTE DB-HE, método mensual) — zona climática %s"),
    "e_total": ("Heating %s kWh/m2·year (%s kWh) · cooling %s kWh/m2·year (%s kWh) · %s m2 useful, V/A %s",
                "Calefacción %s kWh/m²·año (%s kWh) · refrigeración %s kWh/m²·año (%s kWh) · %s m² útiles, V/A %s"),
    "e_chart": ("Month  heating ▇ / cooling ░ (kWh)", "Mes    calefacción ▇ / refrigeración ░ (kWh)"),
    "e_h": ("Heat transfer: envelope %s W/K (%s) + ventilation and infiltration %s W/K (n50 %s/h, %s)",
            "Transmisión: envolvente %s W/K (%s) + ventilación e infiltración %s W/K (n50 %s/h, %s)"),
    "e_parts": ({"wall": "walls", "roof": "roof", "ground": "floor", "window": "windows", "door": "doors",
                 "bridges": "thermal bridges"},
                {"wall": "muros", "roof": "cubierta", "ground": "suelo", "window": "ventanas", "door": "puertas",
                 "bridges": "puentes térmicos"}),
    "e_head": (("CTE check", "Value", "Limit", ""), ("Comprobación CTE", "Valor", "Límite", "")),
    "e_na": (" (does not apply: 120 m2 or less)", " (no se aplica: 120 m² o menos)"),
    "e_note": ("An estimate (UNE-EN ISO 13790 with the CTE reference climate and the conditions of DB-HE "
               "Anejo D), not a certified DB-HE check. Say where the house is (\"in Burgos\", \"zone C2\") "
               "and what it is made of to refine it.",
               "Es una estimación (UNE-EN ISO 13790 con el clima de referencia del CTE y las condiciones del "
               "Anejo D del DB-HE), no una verificación certificada del DB-HE. Di dónde está la casa (\"en "
               "Burgos\", \"zona C2\") y de qué está hecha para afinarla."),
    "ep_done": ("EnergyPlus model of the house (climate zone %s): one zone, the constructions of its "
                "assemblies, the thermostat and gains of CTE DB-HE Anejo D, ideal loads. Run it with "
                "EnergyPlus 26.2 (`docker compose --profile energyplus run --rm energyplus python3 -m "
                "blender.physics.energyplus house.json --run` compares it with the monthly study).",
                "Modelo de EnergyPlus de la casa (zona climática %s): una zona, las construcciones de sus "
                "capas, el termostato y las ganancias del Anejo D del DB-HE, cargas ideales. Se simula con "
                "EnergyPlus 26.2 (`docker compose --profile energyplus run --rm energyplus python3 -m "
                "blender.physics.energyplus house.json --run` lo compara con el estudio mensual)."),
    "ep_noepw": ("The weather file (EPW) comes from the CTE climate file of the zone; it is not in this "
                 "service (the compose profile energyplus has them).",
                 "El fichero de clima (EPW) sale del fichero climático del CTE de la zona; no está en este "
                 "servicio (el perfil energyplus de compose los tiene)."),
    "ep_files": ("EnergyPlus files of %s.", "Ficheros de EnergyPlus de %s."),
    "a_title": ("Acoustic study (CTE DB-HR) — outdoor noise Ld %s dBA", "Estudio acústico (CTE DB-HR) — ruido exterior Ld %s dBA"),
    "a_elems": (("Element", "kg/m2", "R_A dBA", "double leaf: f0 → ΔR"),
                ("Elemento", "kg/m²", "R_A dBA", "doble hoja: f0 → ΔR")),
    "a_rooms": (("Room", "Facade D2m,nT,Atr (limit)", "Roof", "T empty (s)"),
                ("Habitación", "Fachada D2m,nT,Atr (límite)", "Cubierta", "T vacía (s)")),
    "a_np": ("not protected", "no protegido"),
    "a_floor": ("Floors between storeys: R_A %s dBA, impact L_n,w %s dB (information: DB-HR only limits them "
                "between different dwellings).",
                "Forjados entre plantas: R_A %s dBA, impacto L_n,w %s dB (información: el DB-HR solo los limita "
                "entre viviendas distintas)."),
    "a_note": ("An estimate (DB-HR mass law, UNE-EN ISO 12354-1 simplified, Sabine), not a certified DB-HR check. "
               "DB-HR limits the reverberation time only in classrooms and restaurants (%s s, a reference); "
               "furniture, rugs and curtains bring an empty room of 2 s down to about 0.5 s. Say the outdoor "
               "noise (\"outdoor noise 68 dBA\") to check the facades.",
               "Es una estimación (ley de masa del DB-HR, UNE-EN ISO 12354-1 simplificada, Sabine), no una "
               "verificación certificada del DB-HR. El DB-HR solo limita el tiempo de reverberación en aulas y "
               "restaurantes (%s s, como referencia); muebles, alfombras y cortinas bajan una sala vacía de 2 s "
               "a unos 0,5 s. Di el ruido exterior (\"ruido exterior de 68 dBA\") para comprobar las fachadas."),
    "d_title": ("Natural light (average daylight factor, overcast sky)%s",
                "Luz natural (factor de luz diurna medio, cielo cubierto)%s"),
    "d_obst": (" — obstructions %s°", " — obstrucciones a %s°"),
    "d_head": (("Room", "Windows m2 (% of floor)", "DF % (minimum)", "lux at 10 klx outside"),
               ("Habitación", "Ventanas m² (% del suelo)", "DF % (mínimo)", "lux con 10 klx fuera")),
    "d_kind": ({"kitchen": "kitchen", "living": "living", "bedroom": "bedroom", "other": "no minimum"},
               {"kitchen": "cocina", "living": "estancia", "bedroom": "dormitorio", "other": "sin mínimo"}),
    "d_note": ("An estimate with the BRE 209 / BS 8206-2 formula (glazing light transmittance %s with dirt, "
               "sky angle, room reflectances), minimums of BS 8206-2: kitchens 2 %%, living rooms 1.5 %%, "
               "bedrooms 1 %%. Not a simulation nor a UNE-EN 17037 check. Bigger or more windows, lighter "
               "finishes and fewer obstructions (\"obstructions 25°\") change it.",
               "Es una estimación con la fórmula de BRE 209 / BS 8206-2 (transmisión luminosa del vidrio %s "
               "con suciedad, ángulo de cielo, reflectancias de la habitación), mínimos de BS 8206-2: cocinas "
               "2 %%, estancias 1,5 %%, dormitorios 1 %%. No es una simulación ni una verificación de "
               "UNE-EN 17037. Ventanas mayores o más, acabados más claros y menos obstrucciones "
               "(\"obstrucción de 25 grados\") la cambian."),
    "k_title": ("Condensation risk (CTE DA DB-HE/2) — climate zone %s, January %s °C / %s %%, inside 20 °C / 55 %%",
                "Riesgo de condensaciones (CTE DA DB-HE/2) — zona climática %s, enero %s °C / %s %%, dentro 20 °C / 55 %%"),
    "k_surface": (("Surface", "U W/m2K", "f_Rsi (minimum)"), ("Superficial", "U W/m²K", "f_Rsi (mínimo)")),
    "k_inter": (("Interstitial (Glaser)", "January g/m2", "most held g/m2", "where", "dries out"),
                ("Intersticial (Glaser)", "enero g/m²", "máximo acumulado g/m²", "dónde", "se seca")),
    "k_fix": ("Water gathers by the insulation of: %s. A vapour barrier on the warm side fixes it "
              "(\"add a vapour barrier to the roof\").",
              "Se acumula agua junto al aislante de: %s. Una barrera de vapor en la cara caliente lo evita "
              "(\"pon barrera de vapor en la cubierta\")."),
    "k_note": ("An estimate (DA DB-HE/2: f_Rsi and the Glaser method; monthly balance of UNE-EN ISO 13788) "
               "with the CTE reference climate; not a certified check, no thermal bridges.",
               "Es una estimación (DA DB-HE/2: f_Rsi y método de Glaser; balance mensual de UNE-EN ISO 13788) "
               "con el clima de referencia del CTE; no es una verificación certificada, sin puentes térmicos."),
    "yes_no": (("yes", "no"), ("sí", "no")),
    "c_window": ("Windows", "Ventanas"), "c_door": ("Doors", "Puertas"),
    "c_site": ("Site: climate zone %s%s, north at %s°. These U values follow CTE DA DB-HE/1 and are "
               "estimates, not a certified CTE compliance check.",
               "Emplazamiento: zona climática %s%s, norte a %s°. Las U siguen el DA DB-HE/1 del CTE y son "
               "estimaciones, no una comprobación certificada del CTE."),
    "loaded": ("Loaded the house JSON: %s.", "He cargado el JSON de la casa: %s."),
    "from_editor": ("I took the house of the Blender editor: %s.",
                    "He tomado la casa del editor de Blender: %s."),
    "badjson": ("That JSON is not a house I can build: %s.", "Ese JSON no es una casa que pueda construir: %s."),
    "rendering": ("Rendering %s (%s, %dx%d, %d samples)...\n", "Renderizando %s (%s, %dx%d, %d muestras)...\n"),
    "rendered": ("Rendered in %.0f s.", "Renderizado en %.0f s."),
    "result": ("Your house: %s. The image, the house JSON and the Blender scene (.blend) are attached.",
               "Tu casa: %s. Van adjuntos la imagen, el JSON de la casa y la escena de Blender (.blend)."),
    "renderfail": ("The render failed: %s", "El render ha fallado: %s"),
    "animating": ("Building %s in a video (%s, %dx%d, %d fps)...\n",
                  "Construyendo %s en un vídeo (%s, %dx%d, %d fps)...\n"),
    "animated": ("%d frames (%.1f s of video) rendered in %.0f s.",
                 "%d fotogramas (%.1f s de vídeo) renderizados en %.0f s."),
    "anim_result": ("Your house being built, its garden growing and its first evening: %s. "
                    "The video (MP4) and the house JSON are attached.",
                    "Tu casa construyéndose, su jardín creciendo y su primera tarde: %s. "
                    "Van adjuntos el vídeo (MP4) y el JSON de la casa."),
    "json": ("The model of the house (send it back as text to load it again):",
             "El modelo de la casa (envíalo de nuevo como texto para cargarlo):"),
    "form": ("Change the house", "Cambia la casa"),
    "apply": ("Apply and render", "Aplicar y renderizar"),
    "say_apply": ("Width {w}, depth {d}, {f} floors, pitch {p}, style {s}, {t} trees, stone walls {stone}, render",
                  "Ancho {w}, fondo {d}, {f} plantas, pendiente {p}, estilo {s}, {t} árboles, muros de piedra {stone}, renderiza"),
    "f_w": ("Width (m)", "Ancho (m)"), "f_d": ("Depth (m)", "Fondo (m)"), "f_f": ("Floors", "Plantas"),
    "f_p": ("Roof pitch (deg)", "Pendiente del tejado (grados)"), "f_s": ("Style", "Estilo"),
    "f_t": ("Trees", "Árboles"), "f_stone": ("Stone walls", "Muros de piedra"),
    "k_render": ("Render", "Renderizar"), "say_render": ("Render", "Renderiza"),
    "k_draft": ("Quick draft", "Borrador rápido"), "say_draft": ("Render draft", "Renderiza borrador"),
    "k_animate": ("Construction video", "Vídeo de la construcción"),
    "say_animate": ("Animate the construction", "Anima la construcción"),
    "k_undo": ("Undo", "Deshacer"), "say_undo": ("Undo", "Deshacer"),
    "k_window": ("Add a window", "Añadir ventana"), "say_window": ("Add a window", "Añade una ventana"),
    "sug": (("Render", "Add a floor", "Another layout"), ("Renderiza", "Añade una planta", "Otra variación")),
    "sug_after": (("Render high", "Animate the construction", "Add a window"),
                  ("Renderiza alta", "Anima la construcción", "Añade una ventana")),
    "sug_anim": (("Render", "Add a floor", "Undo"), ("Renderiza", "Añade una planta", "Deshacer")),
    "title": ("House %s x %s m, %d floor(s)", "Casa %s x %s m, %d planta(s)"),
    "w_size": ("Footprint", "Planta"), "w_floors": ("Floors", "Plantas"), "w_rooms": ("Rooms", "Habitaciones"),
    "w_area": ("Built area", "Superficie"), "w_roof": ("Roof", "Tejado"), "w_style": ("Style", "Estilo"),
    "w_open": ("Doors / windows", "Puertas / ventanas"), "w_env": ("Trees / seed", "Árboles / semilla"),
    "gable": ("gable, %g deg", "a dos aguas, %g grados"),
}


def g(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


class Architect:
    """`answer(turn)` for `chat.Chat`. Keeps the house of the instance."""

    def __init__(self, renderer, examples_dir=None, parser=None, editor=None):
        self.renderer = renderer
        # the live editor (docker compose --profile editor; blender/live.py): a live.Pusher that
        # gets every new house. main.py and mcp/server.py pass one when $EDITOR_ADDR is set.
        self.editor = editor
        self.examples = examples_dir or os.environ.get(
            "EXAMPLES_DIR", os.path.join(os.environ.get("REPO_DIR", "/opt/blender-architecture"), "examples"))
        # not through the setter: a new conversation does not replace the house of the editor;
        # it takes the editor's house before its first change (from_editor)
        self._house = House.simple(width=10.0, depth=8.0, floors=1, name="house")
        self._house.validate()
        self.history = cmds.History()
        self.parser = parser or intents.RuleParser()  # see intents.Parser: another one plugs in here
        self.focus = None  # the room the conversation was last about ("ponle una puerta")
        self.lang = 0

    @property
    def house(self):
        return self._house

    @house.setter
    def house(self, value):
        # every change of the house goes through here (execute, undo, redo): the editor follows
        self._house = value
        if self.editor is not None:
            self.editor.push(value.to_dict())

    def from_editor(self):
        """Adopt the house of the live editor when it is not the one we sent (the house it opened
        with, or the user changed it there: the add-on panel, Load JSON): one undo step, before
        the chat or a tool changes the house again.
        Return True if the house changed."""
        if self.editor is None:
            return False
        theirs = self.editor.pull()
        if theirs is None:
            return False
        self.editor.adopted(theirs)  # no need to send it back
        try:
            self.execute([{"action": "set_house_json", "house": theirs}])
        except cmds.CommandError:
            return False
        return True

    # -- text helpers ---------------------------------------------------------

    def t(self, key, *args):
        text = T[key][self.lang]
        return text % args if args else text

    def title(self):
        h = self.house
        return self.t("title", g(h.width), g(h.depth), len(h.floors))

    def summary(self):
        h = self.house
        rooms = sum(len(f.rooms) for f in h.floors)
        return "%s x %s m, %d %s, %d %s, %s" % (
            g(h.width), g(h.depth), len(h.floors), ("floor(s)", "planta(s)")[self.lang],
            rooms, ("room(s)", "habitación(es)")[self.lang], h.style)

    def widget(self):
        h = self.house
        doors = sum(len(f.doors) for f in h.floors)
        windows = sum(len(f.windows) for f in h.floors)
        rows = [
            (self.t("w_size"), "%s x %s m" % (g(h.width), g(h.depth))),
            (self.t("w_floors"), "%d x %s m" % (len(h.floors), g(h.floors[0].height))),
            (self.t("w_rooms"), ", ".join("%d: %s" % (f.level, " / ".join(r.name for r in f.rooms)) for f in h.floors)),
            (self.t("w_area"), "%.1f m2" % h.area),
            (self.t("w_roof"), self.t("gable", h.roof.pitch)),
            (self.t("w_style"), h.style + (" + stone" if h.stone_walls else "")),
            (self.t("w_open"), "%d / %d" % (doors, windows)),
            (self.t("w_env"), "%d / %d" % (h.tree_count, h.seed)),
            (self.t("w_history"), "%d / %d" % (len(self.history.undo), len(self.history.redo))),
            (self.t("w_shell"), self.shell()),
        ]
        cells = "".join("<tr><th>%s</th><td>%s</td></tr>" % (html.escape(a), html.escape(b)) for a, b in rows)
        return "```html\n<div><h4>%s</h4><table>%s</table></div>\n```" % (html.escape(h.name), cells)

    def shell(self):
        """The U values of the envelope in one line (the widget)."""
        r = construction.report(self.house)
        e = r["elements"]
        return self.t("shell", "%.2f" % e["exterior_wall"]["u"], "%.2f" % e["roof"]["u"],
                      "%.2f" % r["window"]["u_window"], r["site"]["zone_label"])

    # -- the studies (a question about the house, answered with a table) ----------------------

    def study(self, kind):
        return getattr(self, "study_" + kind)()

    def study_construction(self):
        """The layers of each element and its U value (construction.report)."""
        r = construction.report(self.house)
        e = html.escape
        lang = self.lang
        rows = []
        for element in construction.ELEMENTS:
            data = r["elements"][element]
            layers = " + ".join("%s %s" % (("%.1f" % (l["thickness"] * 100)).rstrip("0").rstrip("."),
                                           l["name"].lower() if lang else
                                           (materials.MATERIALS[l["material"]].en.lower()
                                            if l["material"] in materials.MATERIALS else "air gap"))
                                for l in data["layers"])
            rows.append((construction.ELEMENT_NAMES[element][lang], layers,
                         ("%.1f" % (data["thickness"] * 100)).rstrip("0").rstrip("."), "%.2f" % data["u"]))
        w = r["window"]
        rows.append((self.t("c_window"), w["description"] if lang else
                     construction.effective(self.house).window.describe(0), "", "%.2f" % w["u_window"]))
        rows.append((self.t("c_door"), "", "", "%.2f" % r["door_u"]))
        head = "".join("<th>%s</th>" % e(h) for h in T["c_head"][lang])
        body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % e(str(v)) for v in row) for row in rows)
        site = r["site"]
        where = ""
        if site.get("province"):
            where = " (%s%s)" % (site["province"], ", %g m" % site["altitude"] if site.get("altitude") is not None else "")
        title = self.t("c_title", "" if r["explicit"] else self.t("c_default"))
        return "```html\n<div><h4>%s</h4><table><tr>%s</tr>%s</table><p>%s</p></div>\n```" % (
            e(title), head, body, e(self.t("c_site", site["zone_label"], where, "%g" % site["north"])))

    def export_energyplus(self, turn):
        """house.idf (and the EPW of the zone when the CTE climate files are here) as files."""
        base = getattr(self.renderer, "work", None) or getattr(self.renderer, "tmp", None) or tempfile.gettempdir()
        folder = tempfile.mkdtemp(prefix="energyplus-", dir=base if os.path.isdir(base) else None)
        files = energyplus.export(self.house, folder)
        zone = climate.label(energy.study(self.house)["zone"])
        turn.write(self.t("ep_done", zone) + ("" if "epw" in files else " " + self.t("ep_noepw")))
        turn.finish()
        posted = [("file", files["idf"], "text/plain", "house.idf", {})]
        if "epw" in files:
            posted.append(("file", files["epw"], "text/plain", os.path.basename(files["epw"]), {}))
        turn.post(self.t("ep_files", self.summary()), posted, suggestions=T["sug"][self.lang])

    def study_condensation(self):
        """The condensation study (blender/physics/condensation.py): surface and interstitial."""
        r = condensation.study(self.house)
        e = html.escape
        lang = self.lang
        num = lambda v, d=1: ("%%.%df" % d % v).replace(".", ",") if lang else "%%.%df" % d % v  # noqa: E731
        names = lambda k: construction.ELEMENT_NAMES[k][lang]  # noqa: E731
        head = lambda cols: "<tr>%s</tr>" % "".join("<th>%s</th>" % e(c) for c in cols)  # noqa: E731
        surface = "".join("<tr><td>%s</td><td>%s</td><td>%s (%s)%s</td></tr>" % (
            e(names(s["element"])), e(num(s["u"], 2)), e(num(s["f_rsi"], 2)), e(num(s["f_rsi_min"], 2)),
            " ✔" if s["pass"] else " ✘") for s in r["surface"])
        yes, no = T["yes_no"][lang]
        inter, bad = [], []
        for element, d in r["interstitial"].items():
            label = lambda k: (materials.MATERIALS[k].es if lang else materials.MATERIALS[k].en).lower() \
                if k in materials.MATERIALS else k  # noqa: E731
            where = ", ".join(" | ".join(label(k) for k in i.split(" | ")) for i in d["interfaces"]) or "–"
            inter.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s%s</td></tr>" % (
                e(names(element)), e(num(d["january"]["condensation_g_m2_month"], 0)), e(num(d["max_g_m2"], 0)),
                e(where), e(yes if d["dries_out"] else no), " ✔" if d["pass"] else " ✘"))
            if not d["pass"] and d["in_insulation"]:
                bad.append(names(element))
        fix = "<p>%s</p>" % e(self.t("k_fix", ", ".join(bad))) if bad else ""
        jan = r["january"]
        return ("```html\n<div><h4>%s</h4><table>%s%s</table><table>%s%s</table>%s<p>%s</p></div>\n```" % (
            e(self.t("k_title", r["zone_label"], num(jan["t"]), "%d" % jan["rh"])),
            head(T["k_surface"][lang]), surface, head(T["k_inter"][lang]), "".join(inter), fix,
            e(self.t("k_note"))))

    def study_daylight(self):
        """The daylight study (blender/physics/daylight.py): one row per room."""
        r = daylight.study(self.house)
        e = html.escape
        lang = self.lang
        num = lambda v, d=1: ("%%.%df" % d % v).replace(".", ",") if lang else "%%.%df" % d % v  # noqa: E731
        kinds = T["d_kind"][lang]
        rows = []
        for room in r["rooms"]:
            target = kinds["other"] if room["target"] is None else "%s, %s" % (num(room["target"]), kinds[room["kind"]])
            mark = "" if room["pass"] is None else (" ✔" if room["pass"] else " ✘")
            rows.append("<tr><td>%s</td><td>%s (%s %%)</td><td>%s (%s)%s</td><td>%s</td></tr>" % (
                e(room["room"]), e(num(room["window_area"])), e(num(room["window_floor_pct"], 0)),
                e(num(room["df"], 2)), e(target), mark, e("%d" % room["illuminance_lux"])))
        head = "".join("<th>%s</th>" % e(c) for c in T["d_head"][lang])
        title = self.t("d_title", self.t("d_obst", num(r["obstruction"], 0)) if r["obstruction"] else "")
        return "```html\n<div><h4>%s</h4><table><tr>%s</tr>%s</table><p>%s</p></div>\n```" % (
            e(title), head, "".join(rows), e(self.t("d_note", num(r["transmittance"], 2))))

    def study_acoustic(self):
        """The acoustic study (blender/physics/acoustics.py): elements, rooms, checks."""
        r = acoustics.study(self.house)
        e = html.escape
        lang = self.lang
        num = lambda v: "–" if v is None else (("%.1f" % v).replace(".", ",") if lang else "%.1f" % v)  # noqa: E731
        ok = lambda p: "" if p is None else (" ✔" if p else " ✘")  # noqa: E731
        head = lambda cols: "<tr>%s</tr>" % "".join("<th>%s</th>" % e(c) for c in cols)  # noqa: E731
        rows = []
        for element in construction.ELEMENTS:
            d = r["elements"][element]
            f0 = "" if d["f0"] is None else "%s Hz → %+.0f dB" % (num(d["f0"]).split(",")[0].split(".")[0], d["gain"])
            mark = ok(d["r_a"] >= acoustics.PARTITION_LIMIT) if element == "interior_wall" else ""
            if d.get("light"):
                f0 = (f0 + " · " if f0 else "") + ("light: rough", "ligero: aproximado")[lang]
            rows.append("<tr><td>%s</td><td>%s</td><td>%s%s</td><td>%s</td></tr>" % (
                e(construction.ELEMENT_NAMES[element][lang]), e("%.0f" % d["mass"]), e(num(d["r_a"])), mark, e(f0)))
        rooms = []
        for room in r["rooms"]:
            fac, roof = room.get("facade"), room.get("roof")
            cell = lambda p: "–" if not p else "%s (%s)%s" % (num(p["d2m_nt_atr"]), num(p["limit"]), ok(p["pass"]))  # noqa: E731
            name = room["room"] + ("" if room["protected"] else " (%s)" % self.t("a_np"))
            rooms.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                e(name), e(cell(fac)), e(cell(roof)), e(num(room["t"]))))
        floor = r["intermediate_floor"]
        extra = "<p>%s</p>" % e(self.t("a_floor", num(floor["r_a"]), num(floor["ln_w"]))) if len(self.house.floors) > 1 else ""
        return ("```html\n<div><h4>%s</h4><table>%s%s</table><table>%s%s</table>%s<p>%s</p></div>\n```" % (
            e(self.t("a_title", num(r["ld"]))), head(T["a_elems"][lang]), "".join(rows),
            head(T["a_rooms"][lang]), "".join(rooms), extra, e(self.t("a_note", num(r["t_reference"])))))

    def study_energy(self):
        """The energy study (blender/physics/energy.py): totals, a monthly chart, the CTE checks."""
        r = energy.study(self.house)
        e = html.escape
        lang = self.lang
        def n(v, digits=1):
            text = ("%%.%df" % digits % v).rstrip("0").rstrip(".") if "." in "%%.%df" % digits % v \
                else "%%.%df" % digits % v
            return text.replace(".", ",") if lang else text

        def fixed(v, digits):
            text = "%%.%df" % digits % v
            return text.replace(".", ",") if lang else text
        top = max([1.0] + [max(m["heating_kwh"], m["cooling_kwh"]) for m in r["monthly"]])
        lines = [self.t("e_chart")]
        for i, m in enumerate(r["monthly"]):
            bar = "▇" * int(round(20 * m["heating_kwh"] / top)) + "░" * int(round(20 * m["cooling_kwh"] / top))
            value = m["heating_kwh"] or m["cooling_kwh"]
            lines.append("%-6s %s %s" % (energy.MONTHS[i][lang], bar or "·", n(value) if value else ""))
        parts = T["e_parts"][lang]
        breakdown = ", ".join("%s %s" % (parts[k], n(v)) for k, v in sorted(
            r["h_breakdown"].items(), key=lambda kv: -kv[1]))
        air = r["airtightness"]
        rows = []
        for c in r["checks"]:
            mark = "✔" if c["pass"] else "✘"
            label = c["check"] + (self.t("e_na") if c.get("applies") is False else "")
            if c.get("applies") is False:
                mark = "–"
            rows.append("<tr><td>%s</td><td>%s %s</td><td>%s</td><td>%s</td></tr>" % (
                e(label), e(fixed(c["value"], 3 if c["unit"] == "W/m2K" else 2)), e(c["unit"]),
                e(fixed(c["limit"], 2)), mark))
        head = "".join("<th>%s</th>" % e(h) for h in T["e_head"][lang])
        return "```html\n<div><h4>%s</h4><p>%s</p><pre>%s</pre><p>%s</p><table><tr>%s</tr>%s</table><p>%s</p></div>\n```" % (
            e(self.t("e_title", r["zone_label"])),
            e(self.t("e_total", n(r["heating_kwh_m2"]), n(r["heating_kwh"]), n(r["cooling_kwh_m2"]),
                     n(r["cooling_kwh"]), n(r["floor_area"]), n(r["compactness"]))),
            e("\n".join(lines)),
            e(self.t("e_h", n(r["h_tr"]), breakdown, n(r["h_ve"]), n(air["n50"]), air["source"])),
            head, "".join(rows), e(self.t("e_note")))

    def keyboard(self):
        h = self.house
        e = html.escape

        def options(name, values, chosen):
            return "".join('<option value="%s"%s>%s</option>' % (v, " selected" if v == chosen else "", label)
                           for v, label in values)

        styles = options("s", [("cottage", "cottage"), ("medieval", "medieval"), ("modern", "modern")], h.style)
        floors = options("f", [(str(n), str(n)) for n in range(1, MAX_FLOORS + 1)], str(len(h.floors)))
        on = (" checked" if h.stone_walls else "")
        return "\n".join([
            "```keyboard",
            "<p>%s</p>" % e(self.t("form")),
            '<div><input data-name="w" type="range" min="5" max="40" step="0.1" value="%s" placeholder="%s"></div>'
            % (g(h.width), e(self.t("f_w"))),
            '<div><input data-name="d" type="range" min="5" max="40" step="0.1" value="%s" placeholder="%s"></div>'
            % (g(h.depth), e(self.t("f_d"))),
            '<div><select data-name="f" placeholder="%s">%s</select></div>' % (e(self.t("f_f")), floors),
            '<div><input data-name="p" type="range" min="10" max="60" step="1" value="%s" placeholder="%s"></div>'
            % (g(min(60, max(10, round(h.roof.pitch)))), e(self.t("f_p"))),
            '<div><select data-name="s" placeholder="%s">%s</select></div>' % (e(self.t("f_s")), styles),
            '<div><input data-name="t" type="range" min="0" max="60" step="1" value="%d" placeholder="%s"></div>'
            % (min(60, h.tree_count), e(self.t("f_t"))),
            '<div><input data-name="stone" type="checkbox" value="on" data-off="off"%s placeholder="%s"></div>'
            % (on, e(self.t("f_stone"))),
            '<div><button data-say="%s" data-send>%s</button></div>' % (e(self.t("say_apply")), e(self.t("apply"))),
            '<div><button data-say="%s" data-send>%s</button> <button data-say="%s" data-send>%s</button> '
            '<button data-say="%s" data-send>%s</button> '
            '<button data-say="%s">%s</button> <button data-say="%s" data-send>%s</button> '
            '<button data-say="%s" data-send>%s</button></div>'
            % (e(self.t("say_render")), e(self.t("k_render")), e(self.t("say_draft")), e(self.t("k_draft")),
               e(self.t("say_animate")), e(self.t("k_animate")),
               e(self.t("say_window")), e(self.t("k_window")), e(self.t("say_undo")), e(self.t("k_undo")),
               e(self.t("say_redo")), e(self.t("k_redo"))),
            "```",
        ])

    # -- the turn ---------------------------------------------------------------

    def answer(self, turn):
        text = turn.user_text.strip()
        low = fold(text)
        self.lang = language(text, self.lang)
        taken = self.summary() if self.from_editor() else None  # the editor's house, before the change
        plan = self.read(text, low)
        if taken:
            plan.setdefault("notes", []).insert(0, self.t("from_editor", taken))
        lines = []
        if plan.get("question"):
            q = plan["question"]
            turn.set_title(self.title())
            turn.write("\n\n".join(plan["notes"] + [q.text[self.lang], self.choices(q)]))
            turn.finish(suggestions=[say for _, say in q.options[:3]])
            return
        if plan.get("help"):
            if plan.get("unknown"):
                lines.append(self.t("unknown"))
            lines.append(self.t("help"))
        for note in plan.get("notes", []):
            lines.append(note)
        if plan.get("commands"):
            lines.append(self.commands_block(plan["commands"], plan.get("refused")))
        if plan.get("study"):
            lines.append(self.study(plan["study"]))
        if plan.get("json"):
            lines.append(self.t("json"))
            lines.append("```json\n%s\n```" % self.house.to_json())
        turn.set_title(self.title())
        if plan.get("export") == "energyplus":
            if lines:
                turn.write("\n\n".join(lines) + "\n\n")
            return self.export_energyplus(turn)
        if plan.get("animate"):
            if lines:
                turn.write("\n\n".join(lines) + "\n\n")
            return self.animate(turn, plan["animate"])
        if plan.get("render"):
            if lines:
                turn.write("\n\n".join(lines) + "\n\n")
            return self.render(turn, plan["render"])
        lines.append(self.widget())
        lines.append(self.keyboard())
        turn.write("\n\n".join(lines))
        turn.finish(suggestions=T["sug"][self.lang])

    def render(self, turn, quality):
        width, height, samples = QUALITY[quality]
        turn.write(self.t("rendering", self.summary(), quality, width, height, samples))
        turn.progress(0.05, "Blender")
        try:
            result = self.renderer.render(self.house.to_json(), quality,
                                          progress=turn.progress, cancelled=turn.cancelled)
        except RenderError as error:
            turn.check()
            turn.fail(self.t("renderfail", error))
            return
        turn.check()
        turn.write(self.t("rendered", result["seconds"]))
        turn.finish()
        files = [("image", result["png"], "image/png", "house.png",
                  {"alt_text": "Render of %s" % self.summary()}),
                 ("file", result["json"], "application/json", "house.json", {})]
        if os.path.getsize(result["blend"]) <= (32 << 20):
            files.append(("file", result["blend"], "application/x-blender", "house.blend", {}))
        glb = result.get("glb")
        if glb and os.path.getsize(glb) <= (32 << 20):
            files.append(("file", glb, "model/gltf-binary", "house.glb", {}))
        turn.post(self.t("result", self.summary()) + "\n\n" + self.keyboard(), files,
                  suggestions=T["sug_after"][self.lang],
                  metadata={"render_seconds": "%.1f" % result["seconds"], "quality": quality})

    def animate(self, turn, quality):
        """The construction video (README 16): build_house.py --animate, an MP4."""
        width, height, samples, fps = ANIMATION[quality]
        turn.write(self.t("animating", self.summary(), quality, width, height, fps))
        turn.progress(0.05, "Blender")
        try:
            result = self.renderer.animate(self.house.to_json(), quality,
                                           progress=turn.progress, cancelled=turn.cancelled)
        except RenderError as error:
            turn.check()
            turn.fail(self.t("renderfail", error))
            return
        turn.check()
        frames = result["frames"] or 0
        turn.write(self.t("animated", frames, frames / float(result["fps"]), result["seconds"]))
        turn.finish()
        files = [("file", result["mp4"], "video/mp4", "construction.mp4", {}),
                 ("file", result["json"], "application/json", "house.json", {})]
        turn.post(self.t("anim_result", self.summary()) + "\n\n" + self.keyboard(), files,
                  suggestions=T["sug_anim"][self.lang],
                  metadata={"render_seconds": "%.1f" % result["seconds"], "quality": quality,
                            "frames": str(frames), "fps": str(result["fps"])})

    # -- reading the user ---------------------------------------------------------

    def read(self, text, low):
        """Understand the text (intents -> structured commands) and run the commands.

        Return a plan for the answer: help, notes, question, commands, json, render, animate."""
        u = self.parser.understand(text, self.house, lang=self.lang, focus=self.focus,
                                   examples=self.examples)
        plan = {"notes": [n[self.lang] for n in u.notes], "understood": u}
        if u.help:
            plan["help"] = True
            return plan
        if u.undo or u.redo:
            names = self.undo_steps(u.undo) if u.undo else self.redo_steps(u.redo)
            if names:
                key = "undo" if u.undo else "redo"
                plan["notes"].append(self.t(key, ", ".join(names)) + self.t("changed", self.summary()))
            else:
                plan["notes"].append(self.t("noundo" if u.undo else "noredo"))
            return plan
        if u.question:
            plan["question"] = u.question
            return plan
        plan.update((k, getattr(u, k)) for k in ("json", "render", "animate", "study", "export") if getattr(u, k))
        if u.commands:
            plan["commands"] = u.commands
            try:
                changes = self.execute(u.commands)
            except cmds.CommandError as error:
                plan["refused"] = True
                plan["notes"].append(self.t("invalid", error.text(self.lang)))
                return plan
            self.focus = u.focus
            if changes and u.intents and u.intents[0].name == "load_json":
                plan["notes"].insert(0, self.t("loaded", self.summary()))
            elif changes:
                plan["notes"].insert(0, self.t("changed", self.local(", ".join(changes))))
            else:
                plan["notes"].append(self.t("nochange"))
        elif not any(plan.get(k) for k in ("render", "animate", "json", "study", "export")) \
                and not plan["notes"]:
            plan["help"] = plan["unknown"] = True
        return plan

    def commands_block(self, commands, refused=False):
        """The structured commands that the message became (README section 20), folded."""
        shown = [dict(c, house="{...}") if c.get("action") == "set_house_json" else c
                 for c in commands if isinstance(c, dict)]
        body = "\n".join(json.dumps(c, ensure_ascii=False) for c in shown)
        title = self.t("refused" if refused else "understood", len(shown))
        return "```html\n<details><summary>%s</summary><pre>%s</pre></details>\n```" % (
            html.escape(title), html.escape(body))

    def choices(self, question):
        """The answers of a question as the buttons of a keyboard (chat.md 5.5)."""
        e = html.escape
        buttons = " ".join('<button data-say="%s" data-send>%s</button>' % (e(say), e(label))
                           for label, say in question.options)
        return "```keyboard\n<div>%s</div>\n```" % buttons if buttons else ""

    # -- the changes of the house: the chat and mcp/server.py (tools) both run commands ------

    def execute(self, commands):
        """Run structured commands, all or nothing (app/commands.py); one undo step.
        Return the list of changes; raise CommandError (the house stays) if one is refused."""
        house, changes = cmds.execute(self.house, commands, self.examples)
        if house is not self.house:
            self.history.push(self.house, cmds.label(commands))
            self.house = house
        return [c for done in changes for c in done]

    def change(self, **ops):
        """modify_house (create_house with example or new) as a command."""
        ops = {k: v for k, v in ops.items() if v is not None}
        new = ops.pop("new", False)
        action = "create_house" if new or ops.get("example") else "modify_house"
        return self.execute([dict(ops, action=action)])

    def undo_steps(self, steps=1):
        self.house, names = self.history.back(self.house, steps)
        return names

    def redo_steps(self, steps=1):
        self.house, names = self.history.forward(self.house, steps)
        return names

    def revert(self):
        """Undo the last change. False if there is none."""
        return bool(self.undo_steps(1))

    def load(self, data):
        """Replace the house by a house dict (the JSON of `House.to_dict`), if it is valid."""
        self.execute([{"action": "set_house_json", "house": data}])

    def local(self, text):
        """The change list in the language of the user (it is made in English)."""
        if self.lang == 0:
            return text
        for en, es in LABELS_ES:
            text = re.sub(en, es, text)
        return text
