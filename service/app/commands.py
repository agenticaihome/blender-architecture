"""Structured commands (README section 20): Intent -> Structured command -> Validation -> House.

A command is one tool of the house as data: ``{"action": "resize_room", "name": "cocina",
"width_delta": 1.5}``. The actions and their arguments are the tools that change the house
(app/tools.py, ``COMMAND_SCHEMAS``: the input schema of each tool), so the MCP tools, the
natural language parser (app/intents.py) and any MCP client (an LLM) speak the same language.

``execute`` runs a list of commands all or nothing: every command is checked against its
schema before anything runs, then they run one after the other on a copy of the house, which
is validated (``House.validate``) after each one and after the JSON round trip that Blender
gets. The first refused command stops everything, names itself, and the house does not
change. ``History`` keeps the houses before each kept change: undo and redo, a batch being
one step. Nothing here builds Blender code: the operations are blender.model.edits.
"""

import copy
import json

from blender.model import House, Terrain, edits, siteplan
from blender.model.construction import Site
from blender.model.siteplan import SitePlan

from . import tools

KEEP = ("en", "es")


class CommandError(ValueError):
    """A refused command: why, and which one (``index`` from 0) of the list."""

    def __init__(self, reason, index=None, action=None):
        self.reason, self.index, self.action = str(reason), index, action
        super().__init__(self.text())

    def text(self):
        if self.index is None:
            return self.reason
        return "command %d (%s): %s" % (self.index + 1, self.action or "?", self.reason)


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


#: The environment commands: in a site of several buildings they change the shared ground.
GROUND_ACTIONS = ("create_terrain", "add_tree", "remove_tree", "move_tree", "add_vegetation",
                  "add_path", "set_site")
#: The changes of create_house / modify_house that are the ground's in a site.
GROUND_OPS = ("trees", "seed")


def run_on(plan, action, arguments, examples, touched):
    """One checked command on the site plan ``plan`` (in place): the list of what changed.
    ``touched`` collects the ids of the buildings it changed (they are validated)."""
    if action in siteplan.SITE_EDITS:
        ref = arguments.get("building")
        before = {b.id: b for b in plan.buildings}
        moved = plan.building(ref).id if action in ("move_building", "rotate_building") else None
        if action == "add_building":
            done = siteplan.add_building(plan, examples, **arguments)
        else:
            done = siteplan.SITE_EDITS[action](plan, **arguments)
        plan.normalize()
        touched.update(b.id for b in plan.buildings if b.id not in before or before[b.id] is not b)
        if moved:
            touched.add(moved)
        if action == "remove_building" and plan.single:
            touched.add(plan.buildings[0].id)
        return [done] if done else []
    if action == "set_house_json" and siteplan.is_site(arguments["house"]):
        loaded = SitePlan.from_dict(arguments["house"])
        loaded.validate()
        plan.buildings, plan.active, plan.name, plan.ground = (
            loaded.buildings, loaded.active, loaded.name, loaded.ground)
        if plan.ground is not None:
            plan.ground.plan = plan
        touched.update(b.id for b in plan.buildings)
        return ["loaded site %s (%d buildings)" % (plan.name, len(plan.buildings))]
    b = plan.building(arguments.pop("building", None))
    done = []
    if not plan.single:
        if action in GROUND_ACTIONS:
            text = run(plan.ground, action, arguments, examples)
            plan.ground.validate()
            return text
        if action in ("create_house", "modify_house"):
            for k in GROUND_OPS:
                if arguments.get(k) is not None:
                    done.append((edits.set_trees if k == "trees" else edits.set_seed)(plan.ground, arguments[k]))
                arguments.pop(k, None)
            plan.ground.validate()
            if not [k for k, v in arguments.items() if v is not None]:
                return [c for c in done if c]
    done += run(plan.own(b), action, arguments, examples)
    if done:
        edits.snap(b.house)
        dx, dy = b.house.__dict__.pop("_shift", (0.0, 0.0))
        if not plan.single and (dx or dy):
            b.absorb_shift(dx, dy)
        touched.add(b.id)
        plan.normalize()
    return [c for c in done if c]


def execute(house, commands, examples):
    """Run ``commands`` (a list, or one command) on a copy of ``house``, all or nothing.

    ``house`` is a House or a SitePlan (docs/MULTI_BUILDING.md): a command names its building
    (``building``) or works on the active one. Return (the new house or site plan, the changes
    of each command); it is ``house`` itself when nothing changed; a House stays a House while
    the site has one building. Raise CommandError (and leave ``house`` as it was) if a command
    is malformed or refused, or if the house / site it makes is not valid."""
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
    plain = isinstance(house, House)
    work = (SitePlan.of(house) if plain else house).shallow()
    changes, touched = [], set()
    for i, (action, arguments) in enumerate(checked):
        try:
            now = set()
            done = run_on(work, action, copy.deepcopy(arguments), examples, now)
            if done:
                work.validate(only=now)
            touched |= now
        except (ValueError, KeyError, TypeError) as error:  # ValidationError is a ValueError
            reason = error.args[0] if isinstance(error, KeyError) and error.args else error
            raise CommandError(reason, i, action) from error
        changes.append(done)
    if not any(changes):
        return house, changes
    try:  # Blender gets the JSON (rounded to 5 decimals): it must be valid too
        work = round_trip(work, touched)
    except ValueError as error:
        raise CommandError(error, len(checked) - 1, checked[-1][0]) from error
    return (work.house if plain and work.single else work), changes


def round_trip(plan, touched=None):
    """The plan after its JSON (5 decimals), validated: of a site, the ground and the buildings
    in ``touched`` (None: all) go through it; the others are kept as they are."""
    if plan.single:
        h = House.from_json(plan.buildings[0].house.to_json())
        h.validate()
        return SitePlan.of(h)
    g = plan.ground
    terrain = Terrain.from_dict(json.loads(json.dumps(g.terrain.to_dict())))
    site = Site.from_dict(json.loads(json.dumps(g.site.to_dict()))) if g.site is not None else None
    ground = siteplan.Ground(terrain, len(terrain.trees) if terrain.trees is not None else int(g.tree_count),
                             int(g.seed), round(float(g.terrain_margin), 5), site)
    buildings = []
    for b in plan.buildings:
        if touched is None or b.id in touched:
            h = House.from_dict(json.loads(json.dumps(siteplan.building_house(b.house))))
            siteplan._blank_environment(h)
            b = siteplan.Building(b.id, h, round(float(b.x), 5), round(float(b.y), 5),
                                  round(float(b.rotation), 5))
        buildings.append(b)
    again = SitePlan(buildings, plan.active, ground, plan.name)
    again.validate(only=touched)
    return again


def label(commands, plan=None):
    """A short name of a change for the history: its actions (in a site of several buildings,
    with the building of the first one: ``b2: create_room``)."""
    if isinstance(commands, dict):
        commands = [commands]
    names = [c.get("action", "?") for c in commands]
    text = names[0] if len(names) == 1 else "%s (+%d)" % (names[0], len(names) - 1)
    if plan is not None and not plan.single and names[0] not in siteplan.SITE_EDITS \
            and names[0] not in GROUND_ACTIONS:
        try:
            text = "%s: %s" % (plan.building(commands[0].get("building")).id, text)
        except ValueError:
            pass
    return text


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
