"""The way of the AI GLADE panel to the house: the same as the command box of the web.

With an MCP server (the editor of docker-compose.yml and the Celaut service set
``AIG_HUB_URL`` and ``HUMAN_TOKEN``), every sentence, tool button, style, undo and redo of the
panel is a POST /human to it: the same parser, executor and **history** as the web page and the
agents, and the new house comes back to this Blender through the live link (blender/live.py),
as any change of the web does. Without one (a desktop Blender with the add-on), the panel works
on the house of this scene: when the repository is at hand (``REPO_DIR`` or the panel's
"Repository"), with its parser and executor (service/app), a history of its own; else only the
tool buttons, the styles and undo / redo, run by the model's edits (blender/model/edits.py).

Plain Python, no bpy (tests/test_glade.py): the operators (blender/addon/glade.py) run a request
in a thread and read its answer in a timer, so Blender keeps redrawing (and keeps answering the
live link, which the MCP server uses while it works) meanwhile.
"""

from __future__ import annotations

import copy
import importlib
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

#: The answer of one request: {"changes": [...], "error": str|None, "question": {...}|None,
#: "notes": [...], "history": {"undo", "redo", "last", "next"}, "house": {...}|None}.
Answer = Dict[str, Any]
HISTORY = 20


def hub_address(url: str = "") -> str:
    return (url or os.environ.get("AIG_HUB_URL", "")).rstrip("/")


class RemoteHub:
    """POST /human of the MCP server (mcp/server.py Handler.do_human)."""

    shared = True

    def __init__(self, url: str, token: str, timeout: float = 600.0):
        self.url, self.token, self.timeout = url.rstrip("/"), token, timeout

    def post(self, body: Dict[str, Any]) -> Answer:
        request = urllib.request.Request(self.url + "/human", data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "X-Human-Token": self.token})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as reply:
                return json.loads(reply.read().decode())
        except urllib.error.HTTPError as error:
            try:
                text = json.loads(error.read().decode()).get("error")
            except ValueError:
                text = None
            return {"error": text or "the MCP server said %d" % error.code}
        except (OSError, ValueError) as error:
            return {"error": "no MCP server at %s (%s)" % (self.url, error)}

    def say(self, text: str, house: Optional[Dict] = None) -> Answer:
        return self.post({"text": text})

    def run(self, commands: List[Dict], house: Optional[Dict] = None) -> Answer:
        out = self.post({"builder": {"commands": commands}})
        if out.get("error") is None and "problem" in out:
            out["error"] = out["problem"]
        return out

    def undo(self, house: Optional[Dict] = None, steps: int = 1) -> Answer:
        return self.post({"undo": steps})

    def redo(self, house: Optional[Dict] = None, steps: int = 1) -> Answer:
        return self.post({"redo": steps})

    def state(self) -> Answer:
        return self.post({})


class LocalHub:
    """The house of this scene, with a history of its own: the sentences need the repository
    (service/app: its parser and executor); the commands run on the model of the add-on."""

    shared = False

    def __init__(self, repo: str = ""):
        self.repo = repo or os.environ.get("REPO_DIR", "")
        self.undo_stack: List[tuple] = []
        self.redo_stack: List[tuple] = []
        self._service = None

    # -- the parser of the repository, when there is one ------------------------------------
    def service(self):
        """(intents, commands, House) of the repository, or None."""
        if self._service is None:
            self._service = False
            if self.repo and os.path.isdir(os.path.join(self.repo, "service", "app")):
                for path in (self.repo, os.path.join(self.repo, "service")):
                    if path not in sys.path:
                        sys.path.insert(0, path)
                try:
                    intents = importlib.import_module("service.app.intents")
                    commands = importlib.import_module("service.app.commands")
                    model = importlib.import_module("blender.model")
                    plan = importlib.import_module("blender.model.siteplan")

                    def load(data, model=model, plan=plan):
                        return plan.SitePlan.from_dict(data) if plan.is_site(data) else model.House.from_dict(data)
                    load.simple = model.House.simple
                    self._service = (intents, commands, load)
                except ImportError:
                    self._service = False
        return self._service or None

    # -- the history -------------------------------------------------------------------------
    def _push(self, before: Dict, name: str) -> None:
        self.undo_stack = (self.undo_stack + [(before, name)])[-HISTORY:]
        self.redo_stack = []

    def history(self) -> Dict[str, Any]:
        return {"undo": len(self.undo_stack), "redo": len(self.redo_stack),
                "last": self.undo_stack[-1][1] if self.undo_stack else None,
                "next": self.redo_stack[-1][1] if self.redo_stack else None}

    def _answer(self, **kw) -> Answer:
        out = {"changes": [], "error": None, "question": None, "notes": [], "house": None}
        out.update(kw)
        out["history"] = self.history()
        return out

    # -- the requests ------------------------------------------------------------------------
    def run(self, commands: List[Dict], house: Optional[Dict] = None) -> Answer:
        if house is None:
            return self._answer(error="there is no house in this scene: Generate House first")
        svc = self.service()
        try:
            if svc is not None:
                _, cmds, load = svc
                new, changes = cmds.execute(load(house), commands, os.path.join(self.repo, "examples"))
                data = new.to_dict()
                changes = [c for done in changes for c in done]
            else:
                data, changes = run_edits(house, commands)
        except Exception as error:  # noqa: BLE001  (the executor's CommandError, a ValueError)
            text = error.text() if hasattr(error, "text") else str(error)
            return self._answer(error=text)
        if data == house:
            return self._answer(changes=[], house=None)
        names = [c.get("action", "?") for c in commands]
        self._push(house, names[0] if len(names) == 1 else "%s (+%d)" % (names[0], len(names) - 1))
        return self._answer(changes=changes, house=data)

    def say(self, text: str, house: Optional[Dict] = None) -> Answer:
        svc = self.service()
        if svc is None:
            return self._answer(error="sentences need the MCP server (AIG_HUB_URL) or the repository "
                                      "(REPO_DIR): the tool buttons work without them")
        intents, cmds, load = svc
        lang = intents.language(text)
        try:
            loaded = load(house) if house else load.simple()
        except ValueError as error:
            return self._answer(error=str(error))
        plan = loaded if hasattr(loaded, "buildings") else None
        h = plan.house if plan is not None else loaded
        u = intents.understand(text, h, lang=lang, examples=os.path.join(self.repo, "examples"), plan=plan)
        said = u.to_dict()
        if u.undo:
            return self.undo(house, u.undo)
        if u.redo:
            return self.redo(house, u.redo)
        if said["question"]:
            return self._answer(question=said["question"], notes=said["other"].get("notes", []))
        if not u.commands:
            return self._answer(error="I did not understand it" if lang == 0 else "No lo he entendido",
                                notes=said["other"].get("notes", []))
        out = self.run(u.commands, house or load.simple().to_dict())
        out["commands"] = u.commands
        return out

    def undo(self, house: Optional[Dict] = None, steps: int = 1) -> Answer:
        names = []
        for _ in range(max(1, int(steps))):
            if not self.undo_stack:
                break
            before, name = self.undo_stack.pop()
            self.redo_stack.append((house, name))
            house, names = before, names + [name]
        if not names:
            return self._answer(error="there is nothing to undo")
        return self._answer(changes=["undone: " + ", ".join(names)], house=house)

    def redo(self, house: Optional[Dict] = None, steps: int = 1) -> Answer:
        names = []
        for _ in range(max(1, int(steps))):
            if not self.redo_stack:
                break
            after, name = self.redo_stack.pop()
            self.undo_stack.append((house, name))
            house, names = after, names + [name]
        if not names:
            return self._answer(error="there is nothing to redo")
        return self._answer(changes=["redone: " + ", ".join(names)], house=house)

    def state(self) -> Answer:
        return self._answer()


def run_edits(house: Dict, commands: List[Dict]):
    """Commands on a house JSON with the model of the add-on alone (no repository): the edits
    of blender/model/edits.py, the house validated after each one, all or nothing."""
    from ..model import House, edits
    from ..model.siteplan import SitePlan, is_site

    if is_site(house):
        raise ValueError("a site of several buildings needs the MCP server or the repository")
    h = House.from_dict(copy.deepcopy(house))
    done = []
    for i, command in enumerate(commands):
        args = dict(command)
        action = args.pop("action", None)
        try:
            if action in ("create_house", "modify_house"):
                if action == "create_house":
                    args["new"] = not args.get("example")
                changes = edits.change_house(h, "", **args)
            else:
                fn = getattr(edits, str(action), None)
                if fn is None or action.startswith("_"):
                    raise ValueError("unknown action %r" % action)
                one = fn(h, **args)
                changes = [one] if one else []
            edits.snap(h)
            h.validate()
        except (ValueError, TypeError) as error:
            raise ValueError("command %d (%s): %s" % (i + 1, action, error)) from None
        done += changes
    return h.to_dict(), done


def make(url: str = "", token: str = "", repo: str = ""):
    """The hub of the panel: the MCP server when there is an address, else this scene's own."""
    address = hub_address(url)
    if address:
        return RemoteHub(address, token or os.environ.get("HUMAN_TOKEN", ""))
    return LocalHub(repo)


class Job:
    """One request in a thread; ``done`` / ``answer`` read by a timer of Blender."""

    def __init__(self, fn: Callable[[], Answer], what: str):
        self.what, self.answer, self.done = what, None, False
        self.thread = threading.Thread(target=self._run, args=(fn,), daemon=True)
        self.thread.start()

    def _run(self, fn):
        try:
            self.answer = fn()
        except Exception as error:  # noqa: BLE001
            self.answer = {"error": "%s: %s" % (type(error).__name__, error)}
        self.done = True


def lines(answer: Optional[Answer], limit: int = 6) -> List[tuple]:
    """What the panel shows of an answer: (icon, text) lines."""
    if not answer:
        return []
    out = []
    if answer.get("error"):
        out.append(("ERROR", str(answer["error"])))
    question = answer.get("question")
    if question:
        text = question.get("text")
        if isinstance(text, (list, tuple)):
            text = text[0]
        out.append(("QUESTION", str(text)))
        for option in question.get("options", [])[:4]:
            out.append(("DOT", str(option.get("say") or option.get("label"))))
    for change in answer.get("changes") or []:
        out.append(("CHECKMARK", str(change)))
    for note in answer.get("notes") or []:
        out.append(("INFO", str(note[0] if isinstance(note, (list, tuple)) else note)))
    for w in answer.get("warnings") or []:
        out.append(("ERROR" if w.get("severity") == "error" else "INFO", str(w.get("message"))))
    return out[:limit]
