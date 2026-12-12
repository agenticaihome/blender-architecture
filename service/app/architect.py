"""The answers of the chat: a small house architect with no AI model.

It works as the basic bot of Copa-ai/personal-nutrition (docs/chat-arquitectura.md, 2g): it
reads plain sentences in English or Spanish, changes the parametric model of this repository
(`blender.model.House`), and answers with an HTML widget (chat.md 5.4) and a keyboard form
(chat.md 5.5), both as text in a `TextContent`. A render runs the unchanged
`build_house.py` in headless Blender and posts the PNG, the house JSON and the .blend; the
construction video (README section 16) is the same with `--animate`: an MP4.

One instance is one conversation and one house (chat.md section 2, "Session"). Each change
is checked by `House.validate()` before it is kept; a change that fails keeps the old house.
"""

import copy
import html
import json
import os
import re
import unicodedata

from blender.model import House, ValidationError, edits
# The changes of the whole house (create_house / modify_house) are in blender.model.edits,
# with the other operations of README section 18.
from blender.model.edits import (EXAMPLES, MAX_FLOORS, MIN_ROOM, OPS, STYLES,  # noqa: F401
                                 add_window, check_side, load_example, new_house, remove_window,
                                 set_area, set_floor_count, set_floor_height, set_floors,
                                 set_name, set_pitch, set_room_count, set_rooms, set_seed,
                                 set_size, set_stone, set_style, set_trees, snap)

from .render import ANIMATION, QUALITY, RenderError

NUM = r"(\d+(?:[.,]\d+)?)"
WORDS = {
    "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "uno": 1, "una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
}
COUNT = r"(\d+|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")"
PRESETS = {"small": "small_house", "pequena": "small_house", "cottage": "cottage",
           "medieval": "medieval_house"}
SPANISH = re.compile(r"\b(casa|planta|plantas|ancho|fondo|tejado|ventana|renderiza|hola|ayuda|"
                     r"dormitorios?|habitaciones?|arboles|estilo|piedra|nueva|deshacer|quita|"
                     r"anade|pon|quiero|haz|muestra|ensename|mas|metros|con|una|dos|tres|anima|construccion|"
                     r"construyela|puerta|terreno|camino|hierba|rocas|alero|relieve|grosor|pared|paredes)\b")
LABELS_ES = [(r"\bfloor height\b", "altura de planta"), (r"\bfloor\(s\)", "planta(s)"),
             (r"\bno trees\b", "sin árboles"), (r"\btrees\b", "árboles"), (r"\bstyle\b", "estilo"),
             (r"\bpitch\b", "pendiente"), (r"\bstone walls on\b", "muros de piedra"),
             (r"\bstone walls off\b", "sin muros de piedra"), (r"\bseed\b", "semilla"),
             (r"\ba window on\b", "una ventana en"), (r"\bone window less\b", "una ventana menos"),
             (r"\ba door on\b", "una puerta en"), (r"\bone door less\b", "una puerta menos"),
             (r"\bdeleted room\b", "habitación quitada"), (r"\broom (?=\S+ \S+ x)", "habitación "),
             (r"\bon floor\b", "en la planta"), (r"\bremoved\b", "quitado"),
             (r"\bwalls of floor (\d+) (\S+) m thick\b", r"paredes de la planta \1 de \2 m"),
             (r"\boverhang\b", "alero"), (r"\bgable roof\b", "tejado a dos aguas"),
             (r"\bno path\b", "sin camino"), (r"\bpath\b", "camino"), (r"\bno grass\b", "sin hierba"),
             (r"\bgrass\b", "hierba"), (r"\brocks\b", "rocas"), (r"\brelief\b", "relieve"),
             (r"\bterrain\b", "terreno"),
             (r"\bexample\b", "ejemplo"), (r"\bnew house\b", "casa nueva"), (r"\bname\b", "nombre")]
MAX_SIDE = edits.MAX_SIDE

T = {
    "help": (
        "I design a small house and render it with Blender (Cycles, on the CPUs of the node).\n\n"
        "Tell me what you want, for example:\n"
        "- *A house of 120 m2 with two floors and three bedrooms, then render*\n"
        "- *12 x 9*, *3 floors*, *pitch 40*, *style medieval*, *stone walls on*, *8 trees*\n"
        "- *add a window*, *add a door*, *bigger*, *another layout*, *undo*, *json*\n"
        "- *add a room 4 x 3*, *remove room bedroom_2*, *wall thickness 0.3*, *overhang 0.8*\n"
        "- *terrain 60*, *relief 1.5*, *no path*, *no grass*, *20 rocks*, *add 2 trees*\n"
        "- *example cottage* or *example medieval*, or paste a house JSON\n"
        "- *render* (or *render draft* / *render high*)\n"
        "- *animate the construction*: a short video of the house being built (MP4)",
        "Diseño una casa pequeña y la renderizo con Blender (Cycles, en las CPU del nodo).\n\n"
        "Dime lo que quieres, por ejemplo:\n"
        "- *Una casa de 120 m2 con dos plantas y tres dormitorios, y renderiza*\n"
        "- *12 x 9*, *3 plantas*, *pendiente 40*, *estilo medieval*, *muros de piedra*, *8 árboles*\n"
        "- *añade una ventana*, *añade una puerta*, *más grande*, *otra variación*, *deshacer*, *json*\n"
        "- *añade una habitación de 4 x 3*, *quita la habitación dormitorio_2*, *grosor de pared 0.3*, *alero 0.8*\n"
        "- *terreno 60*, *relieve 1.5*, *sin camino*, *sin hierba*, *20 rocas*, *añade 2 árboles*\n"
        "- *ejemplo cottage* o *ejemplo medieval*, o pega un JSON de casa\n"
        "- *renderiza* (o *renderiza borrador* / *renderiza alta*)\n"
        "- *anima la construcción*: un vídeo corto de la casa construyéndose (MP4)"),
    "unknown": ("I did not understand that. Here is what I can do.",
                "No lo he entendido. Esto es lo que sé hacer."),
    "changed": ("Done: %s.", "Hecho: %s."),
    "nochange": ("The house did not change.", "La casa no ha cambiado."),
    "invalid": ("I cannot do that: %s. The house stays as it was.",
                "No puedo hacerlo: %s. La casa se queda como estaba."),
    "roof": ("Only a gable roof exists for now (hip and flat roofs come later).",
             "Solo hay tejado a dos aguas en el Milestone 1 (a cuatro aguas y plano llegan después)."),
    "undo": ("Undone. ", "Deshecho. "),
    "noundo": ("There is nothing to undo.", "No hay nada que deshacer."),
    "loaded": ("Loaded the house JSON: %s.", "He cargado el JSON de la casa: %s."),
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


def fold(text):
    """Lower case with no accents, for the matching only."""
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c)).replace("²", "2")


def num(value):
    return float(value.replace(",", "."))


def count(value):
    return WORDS[value] if value in WORDS else int(value)


def g(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


class Architect:
    """`answer(turn)` for `chat.Chat`. Keeps the house of the instance."""

    def __init__(self, renderer, examples_dir=None):
        self.renderer = renderer
        self.examples = examples_dir or os.environ.get(
            "EXAMPLES_DIR", os.path.join(os.environ.get("REPO_DIR", "/opt/blender-architecture"), "examples"))
        self.house = House.simple(width=10.0, depth=8.0, floors=1, name="house")
        self.house.validate()
        self.undo = []
        self.lang = 0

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
        ]
        cells = "".join("<tr><th>%s</th><td>%s</td></tr>" % (html.escape(a), html.escape(b)) for a, b in rows)
        return "```html\n<div><h4>%s</h4><table>%s</table></div>\n```" % (html.escape(h.name), cells)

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
            '<button data-say="%s">%s</button> <button data-say="%s">%s</button></div>'
            % (e(self.t("say_render")), e(self.t("k_render")), e(self.t("say_draft")), e(self.t("k_draft")),
               e(self.t("say_animate")), e(self.t("k_animate")),
               e(self.t("say_window")), e(self.t("k_window")), e(self.t("say_undo")), e(self.t("k_undo"))),
            "```",
        ])

    # -- the turn ---------------------------------------------------------------

    def answer(self, turn):
        text = turn.user_text.strip()
        low = fold(text)
        if SPANISH.search(low):
            self.lang = 1
        elif re.search(r"\b(the|house|floors?|render|width|depth|please|add|with|and)\b", low):
            self.lang = 0
        plan = self.read(text, low)
        lines = []
        if plan.get("help"):
            if plan.get("unknown"):
                lines.append(self.t("unknown"))
            lines.append(self.t("help"))
        for note in plan.get("notes", []):
            lines.append(note)
        if plan.get("json"):
            lines.append(self.t("json"))
            lines.append("```json\n%s\n```" % self.house.to_json())
        turn.set_title(self.title())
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
        """Change the house for the text. Return a plan: help, notes, json, render."""
        plan = {"notes": []}
        if re.fullmatch(r"\s*(help|ayuda|hola|hi|hello|hey|start|menu|\?|que puedes hacer\??|what can you do\??)\s*", low):
            plan["help"] = True
            return plan
        if re.fullmatch(r"\s*(undo|deshacer|deshaz)\s*\.?", low):
            if self.revert():
                plan["notes"].append(self.t("undo") + self.t("changed", self.summary()))
            else:
                plan["notes"].append(self.t("noundo"))
            return plan
        if "{" in text and "}" in text:
            return self.load_json(text[text.index("{"):text.rindex("}") + 1], plan)
        if re.search(r"\b(json|modelo|model)\b", low):
            plan["json"] = True
        if re.search(r"\b(render\w*|dibuja\w*|draw|picture|imagen|preview|vista previa|show me|ensename|ensenamela)\b", low):
            plan["render"] = "normal"
            if re.search(r"\b(draft|borrador|quick|rapido|rapida|fast)\b", low):
                plan["render"] = "draft"
            elif re.search(r"\b(high|alta|hd|detail\w*|detalle)\b", low):
                plan["render"] = "high"
        if re.search(r"\b(anima\w*|video|videos|time[ -]?lapse|construccion|construction|build it|"
                     r"construyela|watch it (?:being )?built)\b", low):
            plan.pop("render", None)
            plan["animate"] = "draft"
            if re.search(r"\b(high|alta|hd)\b", low):
                plan["animate"] = "high"
            elif re.search(r"\b(normal|better|mejor)\b", low):
                plan["animate"] = "normal"
        if re.search(r"\b(flat|plano|hip|cuatro aguas|tower|torre)\b", low):
            plan["notes"].append(self.t("roof"))
        try:
            changes = self.apply(lambda work: self.edit(work, low))
        except (ValidationError, ValueError) as error:
            plan["notes"].append(self.t("invalid", str(error)))
            return plan
        if changes:
            plan["notes"].append(self.t("changed", self.local(", ".join(changes))))
        elif not plan.get("render") and not plan.get("animate") and not plan.get("json") \
                and not plan["notes"]:
            plan["help"] = plan["unknown"] = True
        return plan

    # -- the changes of the house: the chat (text) and mcp/server.py (tools) ------

    def apply(self, edit):
        """Run `edit(work)` on a copy of the house; keep the copy if it changed and is valid.

        `edit` returns the list of changes. A ValueError (ValidationError is one) keeps the
        old house. The kept house survives the JSON round trip that Blender gets."""
        work = copy.deepcopy(self.house)
        changes = edit(work)
        if changes:
            snap(work)
            work.validate()
            # Blender gets the JSON, so the JSON (rounded to 5 decimals) must be valid too.
            work = House.from_json(work.to_json())
            work.validate()
            self.undo = (self.undo + [self.house])[-20:]
            self.house = work
        return changes

    def change(self, **ops):
        """The structured form of a change (the tools of the MCP server). The names are the
        ones of `OPS`; the order of the changes is the one of the chat (`edit`)."""
        unknown = sorted(set(ops) - set(OPS))
        if unknown:
            raise ValueError("unknown change: %s" % ", ".join(unknown))
        ops = {k: v for k, v in ops.items() if v is not None}

        def edit(h):
            done = []
            if ops.get("example"):
                done.append(load_example(h, self.examples, ops["example"]))
            elif ops.get("new"):
                done.append(new_house(h))
            if ops.get("name"):
                done.append(set_name(h, ops["name"]))
            if "floors" in ops:
                done.append(set_floor_count(h, ops["floors"]))
            if "width" in ops or "depth" in ops:
                done.append(set_size(h, ops.get("width", h.width), ops.get("depth", h.depth)))
            elif "area" in ops:
                done.append(set_area(h, ops["area"]))
            if "rooms" in ops or "bedrooms" in ops:
                bedrooms = "bedrooms" in ops
                n = ops["bedrooms" if bedrooms else "rooms"]
                done.append(set_room_count(h, n, bedrooms, self.lang))
            if "floor_height" in ops:
                done.append(set_floor_height(h, ops["floor_height"]))
            if "roof_pitch" in ops:
                done.append(set_pitch(h, ops["roof_pitch"]))
            if "style" in ops:
                done.append(set_style(h, ops["style"]))
            if "stone_walls" in ops:
                done.append(set_stone(h, ops["stone_walls"]))
            if "trees" in ops:
                done.append(set_trees(h, ops["trees"]))
            if "seed" in ops:
                done.append(set_seed(h, ops["seed"]))
            for _ in range(int(ops.get("add_windows", 0))):
                done.append(add_window(h))
            for _ in range(int(ops.get("remove_windows", 0))):
                done.append(remove_window(h))
            return [c for c in done if c]

        return self.apply(edit)

    def revert(self):
        """Undo the last change. False if there is none."""
        if not self.undo:
            return False
        self.house = self.undo.pop()
        return True

    def load(self, data):
        """Replace the house by a house dict (the JSON of `House.to_dict`), if it is valid."""
        house = House.from_dict(data)
        house.validate()
        self.undo = (self.undo + [self.house])[-20:]
        self.house = house

    def local(self, text):
        """The change list in the language of the user (it is made in English)."""
        if self.lang == 0:
            return text
        for en, es in LABELS_ES:
            text = re.sub(en, es, text)
        return text

    def load_json(self, raw, plan):
        try:
            self.load(json.loads(raw))
        except (ValueError, KeyError, TypeError) as error:  # ValidationError is a ValueError
            plan["notes"].append(self.t("badjson", str(error)[:300]))
            return plan
        plan["notes"].append(self.t("loaded", self.summary()))
        return plan

    def edit_parts(self, h, low, done):
        """The sentences of the room, door, wall, roof and terrain tools (blender.model.edits).
        Return the sentence without the parts that were read."""
        def cut(m):
            return low[:m.start()] + " " + low[m.end():]

        room = r"(?:room|habitacion|cuarto)"
        m = re.search(r"\b(?:add|anade|another|otra|otro|pon|crea|create|new|nueva|nuevo)\s+"
                      r"(?:a |an |una |un |otra |otro |another |new |nueva |nuevo )?" + room + r"\b"
                      r"(?:\s*(?:de|of)?\s*" + NUM + r"\s*(?:m)?\s*(?:x|×|por|by)\s*" + NUM + r"\s*m?\b)?", low)
        if m:
            size = (num(m.group(1)), num(m.group(2))) if m.group(1) else (4.0, 3.0)
            done.append(edits.create_room(h, width=size[0], depth=size[1]))
            low = cut(m)
        m = re.search(r"\b(?:remove|delete|quita|elimina|borra)\s+(?:the |la |el )?" + room +
                      r"\s+([a-z][a-z0-9_-]*)", low)
        if m and m.group(1) not in WORDS:
            names = {r.name.lower(): r.name for f in h.floors for r in f.rooms}
            done.append(edits.delete_room(h, names.get(m.group(1), m.group(1))))
            low = cut(m)
        if re.search(r"\b(add|another|one more|anade|otra|pon|mas)\b.{0,10}\b(door|puerta)s?\b", low):
            done.append(edits.add_door(h))
        elif re.search(r"\b(remove|delete|one less|quita|elimina|borra)\b.{0,10}\b(door|puerta)s?\b", low):
            done.append(edits.remove_door(h))
        thickness = value_after(low, r"wall thickness|walls? (?:are |is )?thick|grosor de (?:las |los )?"
                                     r"(?:paredes|pared|muros|muro)|espesor de (?:las |los )?(?:paredes|pared|muros|muro)")
        if thickness:
            thickness = thickness / 100.0 if thickness > 1 else thickness  # "30 cm"
            for f in sorted(h.floors, key=lambda f: f.level):
                done.append(edits.modify_wall(h, f.walls()[0].id, thickness=thickness))
        overhang = value_after(low, r"overhang|eaves|alero|aleros|voladizo")
        if overhang is not None:
            done.append(edits.modify_roof(h, overhang=overhang))
        terrain = {"size": value_after(low, r"terrain|terreno"),
                   "relief": value_after(low, r"relief|hills|relieve|colinas")}
        terrain = {k: v for k, v in terrain.items() if v is not None}
        if terrain:
            values = dict(h.terrain.to_dict(), **terrain)
            done.append(edits.create_terrain(h, **values))
        if re.search(r"\b(no path|without (?:a )?path|sin camino|quita el camino)\b", low):
            done.append(edits.add_path(h, False))
        elif re.search(r"\b(add a path|with a path|con camino|anade un camino|pon un camino)\b", low):
            done.append(edits.add_path(h, True))
        if re.search(r"\b(no grass|without grass|sin hierba|sin cesped)\b", low):
            done.append(edits.add_vegetation(h, grass=False))
        elif re.search(r"\b(add grass|with grass|con hierba|anade hierba|pon hierba)\b", low):
            done.append(edits.add_vegetation(h, grass=True))
        m = re.search(COUNT + r"\s+(?:rocks?|rocas?)\b", low)
        if m:
            done.append(edits.add_vegetation(h, grass=None, rocks=count(m.group(1))))
        m = re.search(r"\b(?:add|anade|plant|planta|one more|otro)\s+" + COUNT + r"?\s*(?:more |mas )?"
                      r"(?:trees?|arboles?)\b", low)
        if m:
            done.append(edits.add_tree(h, count(m.group(1)) if m.group(1) else 1))
            low = cut(m)
        return low

    def edit(self, h, low):
        """Apply every change that the text names, in a fixed order. Return the change list."""
        done = []
        m = re.search(r"\b(?:example|ejemplo|preset|plantilla|load|carga)\s+(?:de\s+|the\s+|la\s+)?(small|pequena|cottage|medieval)", low)
        if m:
            done.append(load_example(h, self.examples, PRESETS[m.group(1)]))
        elif re.search(r"\b(new house|nueva casa|reset|empezar de nuevo|start again)\b", low):
            done.append(new_house(h))
        # Rooms, doors, walls, roof and terrain (the MCP tools of README 18): read first and
        # cut out of the sentence, so "add a room 4 x 3" is not also a 4 x 3 house.
        low = self.edit_parts(h, low, done)

        m = re.search(r"\b(?:name|nombre|call it|llamala)\s*[:=]?\s*\"?([a-z0-9][a-z0-9 _-]{0,39})", low)
        if m and re.search(r"\b(name|nombre|call it|llamala)\b", low):
            done.append(set_name(h, m.group(1)))

        # Floors before rooms and size, so "2 floors and 120 m2" splits the area in 2.
        floors = None
        m = re.search(COUNT + r"\s+(?:floors?|storeys?|stories|levels?|plantas?|pisos?|niveles?|alturas)\b", low) \
            or re.search(r"\b(?:floors?|storeys?|plantas?|pisos?)\s*[:=]?\s*(\d+)\b", low)
        if re.search(r"\b(add|another|one more|anade|otra|pon)\b.{0,12}\b(floor|storey|planta|piso)\b", low):
            floors = len(h.floors) + 1
        elif re.search(r"\b(remove|delete|one less|quita|elimina|borra)\b.{0,12}\b(floor|storey|planta|piso)\b", low):
            floors = len(h.floors) - 1
        elif m:
            floors = count(m.group(1))
        if floors is not None:
            done.append(set_floor_count(h, floors))

        m = re.search(r"\b" + NUM + r"\s*(?:m)?\s*(?:x|×|por|by)\s*" + NUM + r"\b", low)
        if m:
            done.append(set_size(h, num(m.group(1)), num(m.group(2))))
        else:
            m = re.search(r"\b" + NUM + r"\s*(?:m2|m 2|sq ?m|square met\w*|metros cuadrados|metros2)", low)
            if m:
                done.append(set_area(h, num(m.group(1))))
            width = value_after(low, r"width|wide|ancho|anchura")
            depth = value_after(low, r"depth|deep|fondo|profundidad|long|largo")
            if width or depth:
                done.append(set_size(h, width or h.width, depth or h.depth))
            scale = None
            if re.search(r"\b(bigger|larger|mas grande)\b", low):
                scale = (1.2, 1.2)
            elif re.search(r"\b(smaller|mas pequena|mas pequeno|mas chica)\b", low):
                scale = (0.8, 0.8)
            elif re.search(r"\b(wider|mas ancha|mas ancho)\b", low):
                scale = ((float(h.width) + 2) / float(h.width), 1.0)
            elif re.search(r"\b(narrower|mas estrecha|mas estrecho)\b", low):
                scale = ((float(h.width) - 2) / float(h.width), 1.0)
            elif re.search(r"\b(deeper|mas profunda|mas profundo)\b", low):
                scale = (1.0, (float(h.depth) + 2) / float(h.depth))
            if scale:
                done.append(set_size(h, round(float(h.width) * scale[0] * 2) / 2,
                                     round(float(h.depth) * scale[1] * 2) / 2))

        m = re.search(COUNT + r"\s+(rooms?|bedrooms?|habitaciones?|dormitorios?|cuartos?)\b", low)
        if m:
            n = count(m.group(1))
            set_room_count(h, n, m.group(2).startswith(("bed", "dorm")), self.lang)
            done.append("%d %s" % (n, m.group(2)))

        height = value_after(low, r"floor height|ceiling|altura de planta|altura")
        if height:
            done.append(set_floor_height(h, height))

        pitch = value_after(low, r"pitch|slope|pendiente|inclinacion|angulo")
        if pitch is None and re.search(r"\b(steeper|mas inclinado|mas pendiente)\b", low):
            pitch = float(h.roof.pitch) + 5
        elif pitch is None and re.search(r"\b(flatter|menos inclinado|menos pendiente)\b", low):
            pitch = float(h.roof.pitch) - 5
        if pitch is not None:
            done.append(set_pitch(h, pitch))

        m = re.search(r"\b(?:style|estilo)\s*[:=]?\s*(cottage|rustic|rustico|rustica|medieval|modern|moderno|moderna)\b", low) \
            or re.search(r"\b(medieval|modern|moderno|moderna|rustic|rustico|rustica)\b", low)
        if m:
            done.append(set_style(h, STYLES[m.group(1)]))

        m = re.search(r"\b(?:stone walls?|muros? de piedra|paredes de piedra)\s*[:=]?\s*(on|off|yes|no|si)?\b", low)
        if m or re.search(r"\b(sin piedra|no stone)\b", low):
            done.append(set_stone(h, bool(m) and (m.group(1) or "on") in ("on", "yes", "si")))

        m = re.search(COUNT + r"\s+(?:trees?|arboles?)\b", low) or re.search(r"\b(?:trees?|arboles?)\s*[:=]?\s*(\d+)\b", low)
        if re.search(r"\b(no trees|sin arboles)\b", low):
            h.tree_count = 0
            done.append("no trees")
        elif m:
            done.append(set_trees(h, count(m.group(1))))

        m = re.search(r"\b(?:seed|semilla)\s*[:=]?\s*(\d+)\b", low)
        if m:
            done.append(set_seed(h, int(m.group(1))))
        elif re.search(r"\b(another layout|other layout|otra variacion|otra version|shuffle|baraja)\b", low):
            done.append(set_seed(h, int(h.seed) + 1))

        if re.search(r"\b(add|another|one more|anade|otra|pon|mas)\b.{0,10}\b(window|ventana)s?\b", low):
            done.append(add_window(h))
        elif re.search(r"\b(remove|delete|one less|quita|elimina|borra)\b.{0,10}\b(window|ventana)s?\b", low):
            done.append(remove_window(h))
        return [c for c in done if c]


def value_after(low, names):
    m = re.search(r"\b(?:" + names + r")\b\s*(?:of|de|a|to|=|:|is|es)?\s*" + NUM, low) \
        or re.search(NUM + r"\s*m?\s+(?:" + names + r")\b", low)
    return num(m.group(1)) if m else None
