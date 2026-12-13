"""Structured commands (README section 20): Intent -> Structured command -> Validation -> House.

A command is one tool of the house as data: ``{"action": "resize_room", "name": "cocina",
"width_delta": 1.5}``. The actions and their arguments are the tools that change the house
(app/tools.py, ``COMMAND_SCHEMAS``: the input schema of each tool), so the MCP server, the chat
and any other client (an LLM behind an MCP client) speak the same language.

``execute`` runs a list of commands all or nothing: every command is checked against its
schema before anything runs, then they run one after the other on a copy of the house, which
is validated (``House.validate``) after each one and after the JSON round trip that Blender
gets. The first refused command stops everything, names itself, and the house does not
change. ``History`` keeps the houses before each kept change: undo and redo, a batch being
one step. Nothing here builds Blender code: the operations are blender.model.edits.
"""

import copy
import re

from blender.model import House, edits

from . import tools

KEEP = ("en", "es")


class CommandError(ValueError):
    """A refused command: why, and which one (``index`` from 0) of the list."""

    def __init__(self, reason, index=None, action=None):
        self.reason, self.index, self.action = str(reason), index, action
        super().__init__(self.text())

    def text(self, lang=0):
        reason = self.reason if lang == 0 else spanish(self.reason)
        if self.index is None:
            return reason
        return ("command %d (%s): %s", "orden %d (%s): %s")[lang] % (
            self.index + 1, self.action or "?", reason)


def check(command):
    """(action, arguments) of a command, checked against the schema of its tool."""
    if not isinstance(command, dict):
        raise CommandError("a command is an object with an action")
    action = command.get("action")
    if action not in tools.COMMAND_SCHEMAS:
        raise CommandError("unknown action %r; the actions are %s"
                           % (action, ", ".join(tools.COMMAND_TOOLS)))
    arguments = dict(command)
    tools.check_arguments(tools.COMMAND_SCHEMAS[action], arguments)
    del arguments["action"]
    return action, arguments


def run(h, action, arguments, examples):
    """One checked command on the house ``h`` (in place): the list of what changed."""
    if action in ("create_house", "modify_house"):
        if action == "create_house":
            arguments = dict(arguments, new=not arguments.get("example"))
        return edits.change_house(h, examples, **arguments)
    if action == "delete_house":
        return [edits.new_house(h)]
    if action == "set_house_json":
        loaded = House.from_dict(arguments["house"])
        loaded.validate()
        h.__dict__.update(loaded.__dict__)
        return ["loaded %s" % loaded.name]
    done = getattr(edits, action)(h, **arguments)
    return [done] if done else []


def execute(house, commands, examples):
    """Run ``commands`` (a list, or one command) on a copy of ``house``, all or nothing.

    Return (the new house, the changes of each command); the new house is ``house`` itself
    when nothing changed. Raise CommandError (and leave ``house`` as it was) if a command is
    malformed or refused, or if the house it makes is not valid."""
    if isinstance(commands, dict):
        commands = [commands]
    if not isinstance(commands, list) or not commands:
        raise CommandError("no command")
    checked = []
    for i, command in enumerate(commands):
        try:
            checked.append(check(command))
        except CommandError as error:
            raise CommandError(error.reason, i, command.get("action") if isinstance(command, dict) else None)
        except ValueError as error:
            raise CommandError(error, i, command.get("action")) from None
    work = copy.deepcopy(house)
    changes = []
    for i, (action, arguments) in enumerate(checked):
        try:
            done = run(work, action, copy.deepcopy(arguments), examples)
            if done:
                edits.snap(work)
                work.validate()
        except (ValueError, KeyError, TypeError) as error:  # ValidationError is a ValueError
            reason = error.args[0] if isinstance(error, KeyError) and error.args else error
            raise CommandError(reason, i, action) from error
        changes.append(done)
    if not any(changes):
        return house, changes
    try:  # Blender gets the JSON (rounded to 5 decimals): it must be valid too
        work = House.from_json(work.to_json())
        work.validate()
    except ValueError as error:
        raise CommandError(error, len(checked) - 1, checked[-1][0]) from error
    return work, changes


def label(commands):
    """A short name of a change for the history: its actions."""
    if isinstance(commands, dict):
        commands = [commands]
    names = [c.get("action", "?") for c in commands]
    return names[0] if len(names) == 1 else "%s (+%d)" % (names[0], len(names) - 1)


class History:
    """Undo and redo of the house: the houses before the last ``limit`` changes."""

    def __init__(self, limit=tools.HISTORY):
        self.limit, self.undo, self.redo = limit, [], []

    def push(self, before, name):
        """A change was kept: ``before`` is the house it replaced. A new change forgets redo."""
        self.undo = (self.undo + [(before, name)])[-self.limit:]
        self.redo = []

    def back(self, current, steps=1):
        """(house, names) after undoing up to ``steps`` changes; ``current`` goes to redo."""
        names = []
        for _ in range(int(steps)):
            if not self.undo:
                break
            house, name = self.undo.pop()
            self.redo.append((current, name))
            current = house
            names.append(name)
        return current, names

    def forward(self, current, steps=1):
        names = []
        for _ in range(int(steps)):
            if not self.redo:
                break
            house, name = self.redo.pop()
            self.undo.append((current, name))
            current = house
            names.append(name)
        return current, names

    def state(self):
        return {"undo": len(self.undo), "redo": len(self.redo),
                "last": self.undo[-1][1] if self.undo else None,
                "next": self.redo[-1][1] if self.redo else None}


# -- the reasons in Spanish -----------------------------------------------------------------
# The operations explain a refusal in English (the MCP clients read it); the chat answers in
# the language of the user, so the usual reasons have a Spanish form. A reason with no entry
# stays in English.

SPANISH = [(re.compile(a), b) for a, b in [
    (r"^there is no room '([^']*)'; the rooms are (.*)$", r"no hay ninguna habitación '\1'; las habitaciones son \2"),
    (r"\(floor (\d+)\)", r"(planta \1)"),
    (r"^room '([^']*)' is on floors (.*): say which level$", r"hay una habitación '\1' en las plantas \2: di cuál"),
    (r"^room '([^']*)' is the only room of floor (\d+)$", r"'\1' es la única habitación de la planta \2"),
    (r"^room '([^']*)' would overlap room '([^']*)' on floor (\d+)$",
     r"la habitación '\1' se solaparía con '\2' en la planta \3"),
    (r"^room '([^']*)' would start at \(([^)]*)\).*$",
     r"la habitación '\1' empezaría en (\2), y la casa empieza en (0, 0)"),
    (r"^room (\S+) would be (\S+) x (\S+) m \(at least (\S+) m a side\)$",
     r"la habitación \1 quedaría de \2 x \3 m (mínimo \4 m por lado)"),
    (r"^room (\S+) has no (window|door)$", lambda m: "la habitación %s no tiene %s" % (
        m.group(1), "ventanas" if m.group(2) == "window" else "puertas")),
    (r"^floor (\d+) already has a room '([^']*)'$", r"la planta \1 ya tiene una habitación '\2'"),
    (r"^there is no floor (\S+) \(floors: (.*)\)$", r"no hay planta \1 (plantas: \2)"),
    (r"^there is no wall '([^']*)'.*$", r"no hay ninguna pared '\1'"),
    (r"^wall (\S+) has no (window|door)$", lambda m: "la pared %s no tiene %s" % (
        m.group(1), "ventanas" if m.group(2) == "window" else "puertas")),
    (r"^no room (\S+) has room for one more (window|door)$", lambda m: "no cabe %s en las paredes de %s" % (
        "otra ventana" if m.group(2) == "window" else "otra puerta", m.group(1))),
    (r"^no wall has room for one more (window|door)$", lambda m: "no cabe %s en ninguna pared" % (
        "otra ventana" if m.group(1) == "window" else "otra puerta")),
    (r"^no free part of (\S+) has room for one more (window|door)$", lambda m: "no cabe %s en %s" % (
        "otra ventana" if m.group(2) == "window" else "otra puerta", m.group(1))),
    (r"^(\S+) is an exterior wall.*$", r"\1 es una pared exterior: muévela o quita su habitación"),
    (r"^rooms (\S+) and (\S+) do not make a rectangle.*$",
     r"las habitaciones \1 y \2 no forman un rectángulo, así que no se puede quitar la pared"),
    (r"^the wall must leave (\S+) m on each side.*$", r"la pared debe dejar \1 m a cada lado"),
    (r"^the house would be (\S+) x (\S+) m; a side is at most (\S+) m$",
     r"la casa mediría \1 x \2 m, y un lado mide como mucho \3 m"),
    (r"^a side of the house is (\S+) to (\S+) m, not (\S+)$", r"un lado de la casa mide de \1 a \2 m, no \3"),
    (r"^the width of a room must be (\S+) to (\S+) m, not (\S+)$", r"el ancho de una habitación es de \1 a \2 m, no \3"),
    (r"^the depth of a room must be (\S+) to (\S+) m, not (\S+)$", r"el fondo de una habitación es de \1 a \2 m, no \3"),
    (r"^a house has 1 to (\d+) floors$", r"una casa tiene de 1 a \1 plantas"),
    (r"^a floor is (\S+) to (\S+) m high$", r"una planta mide de \1 a \2 m de alto"),
    (r"^a wall is (\S+) to (\S+) m thick$", r"una pared tiene de \1 a \2 m de grosor"),
    (r"^the roof pitch is 10 to 60 degrees$", "la pendiente del tejado es de 10 a 60 grados"),
    (r"^the overhang is 0 to 2 m$", "el alero es de 0 a 2 m"),
    (r"^the area must be (\S+) to (\S+) m2$", r"la superficie es de \1 a \2 m2"),
    (r"^1 to 8 rooms$", "de 1 a 8 habitaciones"),
    (r"^(\d+) rooms do not fit on a (\S+) m side \(each room needs (\S+) m\)$",
     r"\1 habitaciones no caben en un lado de \2 m (cada una necesita \3 m)"),
    (r"^the garden has (\d+) trees; at most (\d+)$", r"el jardín ya tiene \1 árboles; como mucho \2"),
    (r"^0 to (\d+) trees$", r"de 0 a \1 árboles"),
    (r"^0 to 500 rocks$", "de 0 a 500 rocas"),
    (r"^1 to 12 at a time$", "de 1 a 12 cada vez"),
    (r"^only (\S+) roofs exist yet, not (\S+)$", r"de momento solo hay tejados \1, no \2"),
    (r"^the styles are .*$", "los estilos son cottage, medieval y modern"),
    (r"^terrain size must be 10 to 400 m.*$", "el terreno mide de 10 a 400 m"),
    (r"^terrain relief must be 0 to 10 m.*$", "el relieve es de 0 a 10 m"),
    (r"^unknown action '([^']*)'.*$", r"acción desconocida '\1'"),
    (r"^(missing|unknown) argument: (\S+)$", lambda m: "%s: %s" % (
        "falta el argumento" if m.group(1) == "missing" else "argumento desconocido", m.group(2))),
    (r"^floor (\d+): rooms '([^']*)' and '([^']*)' overlap$", r"planta \1: las habitaciones '\2' y '\3' se solapan"),
    (r"^(window|door) on wall '([^']*)' sticks out of the wall.*$", lambda m: "%s de la pared '%s' se sale de la pared" % (
        "la ventana" if m.group(1) == "window" else "la puerta", m.group(2))),
    (r"^(window|door) on wall '([^']*)' is taller than the wall.*$", lambda m: "%s de la pared '%s' es más alta que la pared" % (
        "la ventana" if m.group(1) == "window" else "la puerta", m.group(2))),
    (r"^overlapping openings on wall '([^']*)'$", r"huecos solapados en la pared '\1'"),
]]


def spanish(reason):
    for pattern, replacement in SPANISH:
        reason = pattern.sub(replacement, reason)
    return reason
