"""Tests of the chat service with no Blender: a fake renderer writes the files.

    sh service/gen_proto.sh && python3 -m pytest service/tests -q

The gRPC tests talk to a real server on a free local port, over h2c.
"""

import hashlib
import json
import os
import re
import socket
import sys
import threading
import time

import grpc
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "service"))
sys.path.insert(0, REPO)

from app import chat_pb2 as pb  # noqa: E402
from app import chat_pb2_grpc as rpc  # noqa: E402
from app.architect import Architect  # noqa: E402
from app.chat import Chat  # noqa: E402
from app.render import RenderError  # noqa: E402
from app.server import make_server  # noqa: E402
from blender.model import House  # noqa: E402

SHA3 = hashlib.sha3_256(b"").digest()
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class FakeRenderer:
    def __init__(self, tmp, fail=False, glb=False):
        self.tmp, self.fail, self.glb, self.calls = tmp, fail, glb, []

    def render(self, house_json, quality="normal", progress=None, cancelled=None):
        self.calls.append((json.loads(house_json), quality))
        if self.fail:
            raise RenderError("Blender ended with code 1")
        progress(0.5, "Sample 4/8")
        run = os.path.join(self.tmp, "r%d" % len(self.calls))
        os.makedirs(run)
        paths = {k: os.path.join(run, "house." + k) for k in ("json", "blend", "png")}
        open(paths["json"], "w").write(house_json)
        open(paths["blend"], "wb").write(b"BLENDER-v405" + b"\x01" * 100)
        open(paths["png"], "wb").write(PNG)
        glb = None
        if self.glb:
            glb = os.path.join(run, "house.glb")
            open(glb, "wb").write(b"glTF\x02\x00\x00\x00" + b"\x00" * 32)
        return dict(png=paths["png"], blend=paths["blend"], json=paths["json"], glb=glb, seconds=1.5, log=[])

    def animate(self, house_json, quality="draft", progress=None, cancelled=None, speed=1.0,
                evening=True):
        self.calls.append((json.loads(house_json), "animate-" + quality))
        if self.fail:
            raise RenderError("Blender ended with code 1")
        progress(0.5, "Frame 48/96")
        run = os.path.join(self.tmp, "a%d" % len(self.calls))
        os.makedirs(run)
        paths = {k: os.path.join(run, "house." + k) for k in ("json", "mp4")}
        open(paths["json"], "w").write(house_json)
        open(paths["mp4"], "wb").write(b"\x00\x00\x00\x20ftypisom" + b"\x00" * 64)
        return dict(mp4=paths["mp4"], json=paths["json"], seconds=40.0, frames=96, fps=24, log=[])


class FakeTurn:
    """The part of chat.Turn that the architect uses."""

    def __init__(self, text):
        self.user_text, self.text, self.title, self.posts, self.status = text, "", None, [], "open"
        self.suggestions = ()

    def write(self, text):
        self.text += text

    def set_title(self, title):
        self.title = title

    def finish(self, suggestions=()):
        self.status, self.suggestions = "completed", suggestions

    def fail(self, error):
        self.status, self.error = "failed", error

    def progress(self, *a):
        pass

    def cancelled(self):
        return False

    def check(self):
        pass

    def post(self, text, files=(), suggestions=(), metadata=None):
        self.posts.append((text, files, suggestions))


@pytest.fixture
def architect(tmp_path):
    return Architect(FakeRenderer(str(tmp_path)), examples_dir=os.path.join(REPO, "examples"))


def say(architect, text):
    turn = FakeTurn(text)
    architect.answer(turn)
    return turn


# -- the architect (no gRPC) --------------------------------------------------------


def test_help_has_widget_keyboard_and_suggestions(architect):
    turn = say(architect, "help")
    assert "Blender" in turn.text and "```html" in turn.text and "```keyboard" in turn.text
    assert turn.status == "completed" and len(turn.suggestions) == 3
    assert turn.title.startswith("House 10 x 8 m")


def test_readme_example_in_spanish(architect):
    turn = say(architect, "Crea una casa de 120 m², con dos plantas, tres dormitorios y un tejado a dos aguas")
    h = architect.house
    h.validate()
    assert len(h.floors) == 2 and abs(h.area - 120) < 1.0
    assert [r.name for r in h.floors[0].rooms] == ["salon", "cocina"]
    assert len(h.floors[1].rooms) == 3
    assert turn.text.startswith("Hecho: casa nueva, 2 planta(s)") and turn.title.startswith("Casa ")
    assert (h.width, h.depth) == (8.7, 6.9)  # 0.1 m, the step of the sliders
    assert 'value="8.7"' in turn.text and 'step="0.1"' in turn.text


def test_structured_change_is_the_chat_change(tmp_path):
    """Architect.change (the MCP tools) and a sentence of the chat make the same house."""
    examples = os.path.join(REPO, "examples")
    by_text, by_tool = (Architect(FakeRenderer(str(tmp_path)), examples_dir=examples) for _ in range(2))
    say(by_text, "A house of 120 m2 with two floors and three bedrooms, pitch 40, style medieval, "
                 "stone walls on, 8 trees, seed 4, add a window")
    by_tool.change(floors=2, area=120, bedrooms=3, roof_pitch=40, style="medieval", stone_walls=True,
                   trees=8, seed=4, add_windows=1)
    assert by_tool.house.to_dict() == by_text.house.to_dict()
    with pytest.raises(ValueError):
        by_tool.change(floors=9)
    with pytest.raises(ValueError):
        by_tool.change(colour="red")
    assert by_tool.house.to_dict() == by_text.house.to_dict()  # a failed change keeps the house
    assert by_tool.revert() and len(by_tool.house.floors) == 1 and not by_tool.revert()


def test_layouts_survive_the_json_round_trip(architect):
    """Blender reads the JSON: 3 rooms of 8.66 m / 3 must not overlap after its rounding."""
    for text in ("Crea una casa de 120 m2 con dos plantas, tres dormitorios",
                 "Width 14, depth 10, 2 floors", "5 rooms", "width 13.33", "bigger", "3 floors"):
        say(architect, text)
        House.from_json(architect.house.to_json()).validate()
    assert len(architect.house.floors) == 3 and len(architect.house.floors[0].rooms) == 5


def test_edits_in_english_and_undo(architect):
    say(architect, "12 x 9, pitch 40, style medieval, stone walls on, 8 trees, seed 4")
    h = architect.house
    assert (h.width, h.depth, h.roof.pitch, h.style, h.stone_walls, h.tree_count, h.seed) == \
        (12.0, 9.0, 40.0, "medieval", True, 8, 4)
    say(architect, "add a floor")
    assert len(architect.house.floors) == 2
    architect.house.validate()
    say(architect, "undo")
    assert len(architect.house.floors) == 1


def test_keyboard_apply_line_round_trips(architect):
    say(architect, "Width 14, depth 10, 3 floors, pitch 30, style modern, 0 trees, stone walls off, render")
    h = architect.house
    assert (h.width, h.depth, len(h.floors), h.roof.pitch, h.style, h.tree_count, h.stone_walls) == \
        (14.0, 10.0, 3, 30.0, "modern", 0, False)
    assert architect.renderer.calls[-1][1] == "normal"


def test_invalid_change_keeps_the_house(architect):
    before = architect.house.to_dict()
    turn = say(architect, "width 200")
    assert "cannot" in turn.text and architect.house.to_dict() == before
    turn = say(architect, "9 rooms")
    assert architect.house.to_dict() == before


def test_flat_roof_is_refused_honestly(architect):
    turn = say(architect, "flat roof please")
    assert "gable" in turn.text


def test_unknown_text_gets_help(architect):
    turn = say(architect, "qwerty zzz")
    assert "did not understand" in turn.text


def test_json_round_trip(architect):
    turn = say(architect, "json")
    raw = turn.text[turn.text.index("```json") + 7:turn.text.index("```", turn.text.index("```json") + 7)]
    house = House.from_json(raw)
    say(architect, "20 x 12")
    turn = say(architect, raw)
    assert "Loaded" in turn.text and architect.house.width == house.width


def test_rooms_doors_walls_roof_and_terrain_from_sentences(architect):
    """The sentences of the MCP tools of README 18 (blender.model.edits), in both languages."""
    say(architect, "ejemplo cottage")
    h = architect.house
    turn = say(architect, "Añade una habitación de 4 x 3")
    assert "Hecho" in turn.text and "habitación room_4 4 x 3 m" in turn.text
    assert (architect.house.width, architect.house.depth) == (16, 10)  # not a 4 x 3 house
    assert architect.house.floors[0].room("room_4").bounds == (12, 0, 16, 3)
    doors = len(architect.house.floors[0].doors)
    say(architect, "añade una puerta")
    assert len(architect.house.floors[0].doors) == doors + 1
    say(architect, "quita la habitación room_4")
    assert "room_4" not in [r.name for r in architect.house.floors[0].rooms]
    say(architect, "grosor de pared 30 cm, alero 0,8")
    assert (architect.house.floors[0].wall_thickness, architect.house.roof.overhang) == (0.3, 0.8)
    say(architect, "terreno 60, relieve 1.5, sin camino, sin hierba, 20 rocas")
    t = architect.house.terrain
    assert (t.size, t.relief, t.path, t.grass, t.rocks) == (60, 1.5, False, False, 20)
    trees = architect.house.tree_count
    say(architect, "añade 2 árboles")
    assert architect.house.tree_count == trees + 2
    say(architect, "8 árboles")  # a number of trees is still the number of trees
    assert architect.house.tree_count == 8
    say(architect, "add a room, remove a door, overhang 0.5, terrain 50, with a path")
    h = architect.house
    assert "room_4" in [r.name for r in h.floors[0].rooms] and h.terrain.path
    assert (h.roof.overhang, h.terrain.size, len(h.floors[0].doors)) == (0.5, 50, doors)
    turn = say(architect, "quita la habitación nada")
    assert "No puedo hacerlo" in turn.text and "no hay ninguna habitación 'nada'" in turn.text
    for _ in range(9):
        say(architect, "deshacer")
    architect.house.validate()


def commands_of(turn):
    """The structured commands shown in the answer (the folded block)."""
    import html as _html
    m = re.search(r"<pre>(.*?)</pre>", turn.text, re.S)
    return [json.loads(line) for line in _html.unescape(m.group(1)).splitlines()] if m else []


def test_the_answer_shows_the_commands_it_ran(architect):
    say(architect, "ejemplo cottage")
    turn = say(architect, "añade un porche al sur y ponle una puerta")
    assert "<details><summary>Entendido: 2 orden(es)</summary>" in turn.text
    assert commands_of(turn) == [
        {"action": "create_room", "name": "porche", "width": 4.0, "depth": 2.0, "side": "south"},
        {"action": "add_door", "room": "porche"}]
    h = architect.house
    assert h.floor(0).room("porche").bounds == (0, 0, 4, 2)
    assert any(d.wall.startswith("L0_porche:") for d in h.floor(0).doors)
    turn = say(architect, "make the kitchen 1.5 m wider")
    assert commands_of(turn) == [{"action": "resize_room", "name": "cocina", "width_delta": 1.5, "push": True}]
    assert architect.house.floor(0).room("cocina").width == 6.5 and "Understood: 1 command(s)" in turn.text


def test_a_refused_batch_changes_nothing_and_says_why_in_spanish(architect):
    say(architect, "ejemplo cottage")
    before = architect.house.to_dict()
    turn = say(architect, "añade un porche al norte y pon 12 ventanas grandes en el porche")
    assert "No puedo hacerlo: orden 2 (add_window): no cabe otra ventana en las paredes de porche" in turn.text
    assert '"room": "porche"' in turn.text.replace("&quot;", '"')
    assert "Rechazado: 2 orden(es)" in turn.text and architect.house.to_dict() == before
    assert len(architect.history.undo) == 1  # only the example


def test_an_ambiguous_sentence_gets_a_question(architect):
    say(architect, "ejemplo cottage")
    before = architect.house.to_dict()
    turn = say(architect, "Pon ventanas grandes en el dormitorio")
    assert turn.text.startswith("¿Cuántas ventanas") and architect.house.to_dict() == before
    assert turn.suggestions == ["Pon 1 ventana grande en el dormitorio", "Pon 2 ventanas grandes en el dormitorio",
                                "Pon 3 ventanas grandes en el dormitorio"]
    assert '<button data-say="Pon 2 ventanas grandes en el dormitorio" data-send>2</button>' in turn.text
    windows = len(architect.house.floor(0).windows)
    say(architect, turn.suggestions[0])  # the answer is one of the suggestions
    assert len(architect.house.floor(0).windows) == windows + 1


def test_the_pronoun_of_the_next_message(architect):
    say(architect, "añade un porche")
    turn = say(architect, "ponle una ventana")
    assert commands_of(turn) == [{"action": "add_window", "room": "porche"}]


def test_undo_and_redo_several_steps(architect):
    sizes = []
    for text in ("12 x 9", "3 floors", "pitch 45", "add a room"):
        say(architect, text)
        sizes.append(architect.house.to_dict())
    turn = say(architect, "undo 2")
    assert architect.house.to_dict() == sizes[1] and "Undone (create_room, modify_roof)" in turn.text
    assert "<td>2 / 2</td>" in turn.text  # the widget: undo / redo
    say(architect, "redo")
    assert architect.house.to_dict() == sizes[2]
    say(architect, "rehacer")
    assert architect.house.to_dict() == sizes[3]
    assert "No hay nada que rehacer" in say(architect, "rehacer").text
    say(architect, "deshaz")
    say(architect, "add a door")  # a new change forgets redo
    assert "nothing to redo" in say(architect, "redo").text


def test_a_structured_command_in_the_chat(architect):
    turn = say(architect, '[{"action": "create_room", "name": "shed", "width": 3, "depth": 3}, '
                          '{"action": "add_door", "room": "shed"}]')
    assert "Done: room shed 3 x 3 m" in turn.text
    turn = say(architect, '{"action": "modify_roof", "pitch": 99}')
    assert "cannot do that: command 1 (modify_roof): the roof pitch is 10 to 60 degrees" in turn.text


def test_examples_load_and_windows(architect):
    say(architect, "example medieval")
    assert architect.house.name == "medieval_house"
    n = sum(len(f.windows) for f in architect.house.floors)
    say(architect, "add a window")
    assert sum(len(f.windows) for f in architect.house.floors) == n + 1
    architect.house.validate()


def test_render_posts_three_files(architect):
    turn = say(architect, "render draft")
    assert turn.status == "completed" and "Rendered" in turn.text
    text, files, suggestions = turn.posts[0]
    assert [f[2] for f in files] == ["image/png", "application/json", "application/x-blender"]
    assert "```keyboard" in text and suggestions
    assert architect.renderer.calls[0][1] == "draft"


def test_render_posts_the_gltf_when_blender_exported_it(tmp_path):
    a = Architect(FakeRenderer(str(tmp_path), glb=True), examples_dir=os.path.join(REPO, "examples"))
    text, files, suggestions = say(a, "render draft").posts[0]
    assert [f[2] for f in files] == ["image/png", "application/json", "application/x-blender",
                                     "model/gltf-binary"]
    assert files[-1][3] == "house.glb"


@pytest.mark.parametrize("text,quality,lang", [
    ("Anima la construcción", "draft", "es"),
    ("animate the construction", "draft", "en"),
    ("renderiza el vídeo de la construcción en alta", "high", "es"),
    ("build it, time-lapse please", "draft", "en"),
])
def test_animation_posts_the_construction_video(architect, text, quality, lang):
    turn = say(architect, text)
    assert turn.status == "completed", getattr(turn, "error", "")
    assert architect.renderer.calls == [(architect.house.to_dict(), "animate-" + quality)]
    assert ("96 fotogramas" if lang == "es" else "96 frames") in turn.text
    text, files, suggestions = turn.posts[0]
    assert [(f[2], f[3]) for f in files] == [("video/mp4", "construction.mp4"),
                                             ("application/json", "house.json")]
    assert "```keyboard" in text and len(suggestions) == 3


def test_designing_a_house_does_not_start_the_video(architect):
    say(architect, "Construye una casa de 120 m2 con dos plantas")
    say(architect, "render draft")
    assert [c[1] for c in architect.renderer.calls] == ["draft"]


def test_keyboard_has_the_construction_video_button(architect):
    turn = say(architect, "ayuda")
    assert 'data-say="Anima la construcción"' in turn.text


def test_animation_failure_fails_the_answer(tmp_path):
    a = Architect(FakeRenderer(str(tmp_path), fail=True), examples_dir=os.path.join(REPO, "examples"))
    turn = say(a, "animate the construction")
    assert turn.status == "failed" and "code 1" in turn.error


def test_render_failure_fails_the_answer(tmp_path):
    a = Architect(FakeRenderer(str(tmp_path), fail=True), examples_dir=os.path.join(REPO, "examples"))
    turn = say(a, "render")
    assert turn.status == "failed" and "code 1" in turn.error


# -- the gRPC interface ------------------------------------------------------------


@pytest.fixture
def stub(tmp_path):
    architect = Architect(FakeRenderer(str(tmp_path)), examples_dir=os.path.join(REPO, "examples"))
    chat = Chat(architect)
    chat.set_title(architect.title())
    server, port = make_server(chat, host="127.0.0.1", port=0)
    server.start()
    channel = grpc.insecure_channel("127.0.0.1:%d" % port)
    yield rpc.ChatServiceStub(channel), rpc.FileServiceStub(channel), chat
    channel.close()
    server.stop(0)
    chat.close()


def send(chat_stub, text, key=None):
    return chat_stub.SendMessage(pb.SendMessageRequest(
        content=[pb.ContentPart(text=pb.TextContent(text=text))], idempotency_key=key), timeout=10)


def wait_final(chat_stub, count, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        messages = list(chat_stub.GetMessages(pb.GetMessagesRequest(), timeout=10))
        if len(messages) >= count and all(m.status in (pb.MESSAGE_STATUS_COMPLETED, pb.MESSAGE_STATUS_FAILED)
                                          for m in messages):
            return messages
        time.sleep(0.05)
    raise AssertionError("not final: %s" % messages)


def test_grpc_capabilities_and_title(stub):
    chat_stub, _, _ = stub
    caps = chat_stub.GetCapabilities(pb.GetCapabilitiesRequest(), timeout=10)
    assert list(caps.accepted_mime_types) == [] and caps.supports_cancel and not caps.supports_fork
    conv = chat_stub.GetConversation(pb.GetConversationRequest(), timeout=10)
    assert conv.title.startswith("House")


def test_grpc_render_and_download(stub):
    chat_stub, file_stub, _ = stub
    user = send(chat_stub, "two floors and render", key="k1")
    assert user.sequence == 1 and user.idempotency_key == "k1"
    again = send(chat_stub, "two floors and render", key="k1")
    assert again.message_id == user.message_id
    messages = wait_final(chat_stub, 3)
    assert [m.sequence for m in messages] == [1, 2, 3]
    files = messages[2]
    assert files.reply_to_message_id == user.message_id and len(files.suggestions) == 3
    image = next(p.image.file for p in files.content if p.WhichOneof("kind") == "image")
    sha3 = next(h for h in image.hashes if h.type == SHA3)
    data = b"".join(c.chunk for c in file_stub.DownloadFile(pb.DownloadFileRequest(hash=sha3), timeout=10))
    assert data == PNG and hashlib.sha3_256(data).digest() == sha3.value
    found = list(file_stub.QueryFiles(iter([pb.QueryFilesRequest(hash=sha3)]), timeout=10))
    assert found[0].available


def test_grpc_attachment_is_unsupported_media(stub):
    chat_stub, _, _ = stub
    ref = pb.FileReference(hashes=[pb.Hash(type=SHA3, value=b"\x01" * 32)], mime_type="image/png", size_bytes=10)
    with pytest.raises(grpc.RpcError) as info:
        chat_stub.SendMessage(pb.SendMessageRequest(content=[pb.ContentPart(image=pb.ImageContent(file=ref))]),
                              timeout=10)
    assert info.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    assert dict(info.value.trailing_metadata())["chat-reason"] == "unsupported_media"


@pytest.mark.parametrize("part", [
    pb.ContentPart(contract=pb.ContractCard(artifact_id="c1", title="Pay", reduced_tx=b"\x01")),
    pb.ContentPart(service=pb.ServiceCard(artifact_id="s1", title="Run",
                                          service=pb.Hash(type=SHA3, value=b"\x02" * 32))),
])
def test_grpc_user_cannot_send_assistant_cards(stub, part):
    """chat.md 5.9 (round 12): contract and service are parts of an assistant message only."""
    chat_stub, _, _ = stub
    with pytest.raises(grpc.RpcError) as info:
        chat_stub.SendMessage(pb.SendMessageRequest(
            content=[pb.ContentPart(text=pb.TextContent(text="hi")), part]), timeout=10)
    assert info.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    assert list(chat_stub.GetMessages(pb.GetMessagesRequest(), timeout=10)) == []


def test_grpc_connect_streams_events(stub):
    chat_stub, _, _ = stub
    import queue
    out = queue.Queue()

    def requests():
        yield pb.ClientEvent(subscribe=pb.SubscribeRequest(after_sequence=0))
        yield pb.ClientEvent(event_id="e1", send_message=pb.SendMessageRequest(
            content=[pb.ContentPart(text=pb.TextContent(text="hello"))], idempotency_key="c1"))
        out.get()

    kinds = []
    for event in chat_stub.Connect(requests(), timeout=10):
        kind = event.WhichOneof("event")
        kinds.append(kind)
        if kind == "message_status_changed" and event.message_status_changed.status == pb.MESSAGE_STATUS_COMPLETED:
            out.put(None)
            break
    assert kinds[0] == "subscription_ready" and "message_created" in kinds and "message_delta" in kinds


def test_construction_from_the_chat_and_its_table(architect):
    turn = say(architect, "pon 12 cm de aislamiento en las fachadas y ventanas de triple vidrio")
    assert turn.text.startswith("Hecho: fachadas:") and "12 cm de lana mineral" in turn.text
    assert "triple bajo emisivo" in turn.text
    h = architect.house
    assert h.floors[0].wall_thickness == pytest.approx(h.construction.exterior_wall.thickness)
    turn = say(architect, "la casa está en Burgos a 900 m, orientada al norte")
    assert "zona climática E1" in turn.text and "norte a 180°" in turn.text
    turn = say(architect, "¿de qué está hecha?")
    assert "Construcción de la casa</h4>" in turn.text and "<td>fachadas</td>" in turn.text
    assert "zona climática E1 (Burgos, 900 m)" in turn.text and "Envolvente U" in turn.text
    turn = say(architect, "deshacer 2")
    assert architect.house.site is None
    turn = say(architect, "what is it made of?")
    assert "<h4>Construction of the house (defaults of the style" in turn.text


def test_energy_study_in_the_chat(architect):
    say(architect, "ejemplo cottage")
    turn = say(architect, "la casa está en Burgos, ¿cuánta energía gasta?")
    assert "Hecho: emplazamiento: Burgos" in turn.text
    assert "Estudio energético (CTE DB-HE, método mensual) — zona climática E1" in turn.text
    assert "Calefacción" in turn.text and "<pre>Mes" in turn.text and "Comprobación CTE" in turn.text
    assert "no una verificación certificada" in turn.text
    turn = say(architect, "energy study")
    assert "Energy study" in turn.text and "<td>K</td>" in turn.text


def test_export_to_energyplus_from_the_chat(architect):
    turn = say(architect, "exporta la casa a EnergyPlus")
    assert "Modelo de EnergyPlus de la casa (zona climática D3)" in turn.text
    text, files, _ = turn.posts[-1]
    assert [f[3] for f in files] == ["house.idf"] and text.startswith("Ficheros de EnergyPlus")
    assert open(files[0][1]).read().startswith("Version,")


def test_acoustic_study_in_the_chat(architect):
    say(architect, "ejemplo cottage")
    turn = say(architect, "ruido exterior de 68 dBA y haz el estudio acústico")
    assert "ruido exterior Ld 68 dBA" in turn.text
    assert "Estudio acústico (CTE DB-HR) — ruido exterior Ld 68,0 dBA" in turn.text
    assert "<td>tabiques</td>" in turn.text and "dormitorio" in turn.text and "T vacía (s)" in turn.text
    assert "no una verificación certificada del DB-HR" in turn.text


def test_daylight_study_in_the_chat(architect):
    say(architect, "ejemplo cottage")
    turn = say(architect, "edificios enfrente a 20 grados, ¿cuánta luz natural tiene?")
    assert "obstrucciones a 20°" in turn.text
    assert "Luz natural (factor de luz diurna medio, cielo cubierto) — obstrucciones a 20°" in turn.text
    assert "<td>dormitorio</td>" in turn.text and "no es una simulación" in turn.text.lower()
    turn = say(architect, "daylight study")
    assert "Natural light (average daylight factor" in turn.text


def test_condensation_study_in_the_chat(architect):
    say(architect, "ejemplo cottage")
    say(architect, "usa los materiales del estilo modern")
    turn = say(architect, "¿tiene riesgo de condensaciones?")
    assert "Riesgo de condensaciones (CTE DA DB-HE/2) — zona climática D3" in turn.text
    assert "pon barrera de vapor en la cubierta" in turn.text
    turn = say(architect, "pon barrera de vapor en la cubierta y mira las condensaciones")
    assert "barrera de vapor por dentro de" in turn.text and "pon barrera de vapor" not in turn.text.split("</h4>")[1]
    turn = say(architect, "condensation risk")
    assert "Condensation risk" in turn.text


# -- the live editor (blender/live.py): the chat rebuilds the house in a running Blender ----------


class EditorBlender:
    """A live link whose requests a thread runs (in Blender: a timer on the main thread)."""

    def __init__(self, house=None):
        from blender import live

        self.house, self.sets = house, 0
        self.listener = live.Listener(self.handle, "127.0.0.1", 0, timeout=5.0).start()
        self.address = "127.0.0.1:%d" % self.listener.address[1]
        self.running = True
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while self.running:
            self.listener.pump()
            time.sleep(0.01)

    def handle(self, data):
        if data["cmd"] == "get_house":
            return {"ok": True, "house": self.house}
        House.from_dict(data["house"]).validate()
        self.house, self.sets = data["house"], self.sets + 1
        return {"ok": True, "summary": "", "objects": 0, "seconds": 0.0}

    def close(self):
        self.running = False
        self.listener.stop()


def windows(house_dict):
    return sum(len(f.get("windows", [])) for f in house_dict["floors"])


def test_the_chat_changes_the_house_of_the_live_editor(tmp_path):
    from blender import live

    opened = House.load(os.path.join(REPO, "examples", "cottage.json")).to_dict()
    editor = EditorBlender(opened)
    pusher = live.Pusher(editor.address)
    try:
        a = Architect(FakeRenderer(str(tmp_path)), examples_dir=os.path.join(REPO, "examples"),
                      editor=pusher)
        assert editor.sets == 0  # a new conversation does not replace the editor's house
        turn = say(a, "añade una ventana")
        # the chat took the house the editor opened with, then added the window to it
        assert turn.text.startswith("He tomado la casa del editor de Blender: 12 x 10 m")
        assert a.house.name == House.from_dict(opened).name == "cottage"
        assert windows(a.house.to_dict()) == windows(opened) + 1
        # one rebuild in Blender: the window (the adopted house is not sent back)
        assert pusher.wait(10) and editor.house == a.house.to_dict() and editor.sets == 1
        say(a, "deshacer")  # undo is a change too
        assert pusher.wait(10) and windows(editor.house) == windows(opened)
        # the user loads another house in Blender: the next sentence starts from it
        editor.house = House.load(os.path.join(REPO, "examples", "small_house.json")).to_dict()
        turn = say(a, "add a window")
        assert "Blender editor" in turn.text and a.house.name == House.from_dict(editor.house).name
        assert pusher.wait(10) and windows(editor.house) == windows(
            House.load(os.path.join(REPO, "examples", "small_house.json")).to_dict()) + 1
        say(a, "undo")  # back to the house of Blender, then to the chat's own house
        say(a, "undo")
        assert pusher.wait(10) and House.from_dict(editor.house).name == "cottage"
    finally:
        pusher.close()
        editor.close()


def test_without_an_editor_the_chat_works_as_before(tmp_path):
    from blender import live

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    pusher = live.Pusher("127.0.0.1:%d" % port)
    try:
        a = Architect(FakeRenderer(str(tmp_path)), examples_dir=os.path.join(REPO, "examples"),
                      editor=pusher)
        started = time.monotonic()
        turn = say(a, "add a window")
        assert time.monotonic() - started < 2 and turn.status == "completed"
        assert "Blender editor" not in turn.text and windows(a.house.to_dict()) >= 1
    finally:
        pusher.close()
