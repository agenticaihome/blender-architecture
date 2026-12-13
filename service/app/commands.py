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

from blender.model import House, edits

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
