import asyncio
import io
import re
import shutil
import socket
import subprocess

import docx
import openpyxl
import pptx
import pytest
from PIL import Image, ImageDraw, ImageFont

import config
import live_check
from agents import documents, sandbox
from agents.loop import wanted_files
from agents.rules import deciding_column, find_approvers, find_limits
from agents.tools import ToolError, Workspace, as_sheet, numbers_in, to_number
from assistant import about_everything
from rag.extract import tables_in_text
from rag.index import split

SOP = "Purchase rules\n\nBids above 10 lakh need approval from the GM Materials.\n\nDelivery must be within 45 days."
BIDS = "Vendor,Price (INR),Delivery days\nBharat Valves,\"8,42,000\",40\nApex Flow,\"7,95,000\",60\nKiran Industries,\"8,90,000\",30\n"


def picture(text: str) -> bytes:
    image = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(image).text((40, 60), text, fill="black", font=ImageFont.load_default(60))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def error(response, status):
    """Every error is {"detail": "a sentence"}."""
    assert response.status_code == status, response.text
    assert list(response.json()) == ["detail"] and isinstance(response.json()["detail"], str) and response.json()["detail"]


def good(response, *keys):
    """A 200 with exactly the fields in API_CONTRACT.md."""
    assert response.status_code == 200, response.text
    assert set(response.json()) == set(keys)
    return response.json()


# 1 and 2: health and models

def test_health(client, ollama):
    keys = ("status", "runtime", "model_ready", "local", "version")
    assert good(client.get("/health"), *keys) == {"status": "ok", "runtime": "ollama", "model_ready": True, "local": True, "version": "1.0.0"}
    ollama.installed.remove("qwen3.5:2b")
    assert good(client.get("/health"), *keys)["status"] == "degraded"
    ollama.down = True
    body = good(client.get("/health"), *keys)
    assert (body["status"], body["model_ready"]) == ("degraded", False)


def test_models(client, ollama):
    models = {m["id"]: m for m in good(client.get("/api/models"), "models")["models"]}
    assert list(models) == ["auto", "qwen3.5:2b", "qwen2.5-coder:1.5b"]  # the search model cannot chat, so it is left out
    assert all(set(m) == {"id", "name", "capabilities", "ready"} for m in models.values())
    assert models["qwen3.5:2b"] == {"id": "qwen3.5:2b", "name": "Qwen3.5 2B", "capabilities": ["chat", "documents", "vision", "agents"], "ready": True}
    assert models["qwen2.5-coder:1.5b"]["capabilities"] == ["chat", "documents"]
    ollama.installed.clear()
    assert client.get("/api/models").json() == {"models": []}


# 3: chat

CHAT = ("response", "model", "duration_ms")


def test_chat_with_history(client, ollama):
    history = [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": "Hi"}]
    body = good(client.post("/api/chat", json={"message": "Explain gravity", "model": "qwen3.5:2b", "history": history}), *CHAT)
    assert (body["response"], body["model"]) == ("Hello from the test model.", "qwen3.5:2b")
    assert [m["content"] for m in ollama.requests[-1]["messages"]][1:] == ["Hello", "Hi", "Explain gravity"]


def test_auto_picks_the_model_for_the_job(client, ollama):
    ask = {"message": "Write a Python function", "model": "auto"}
    assert good(client.post("/api/chat", json=ask), *CHAT)["model"] == "qwen2.5-coder:1.5b"
    assert good(client.post("/api/chat", json={"message": "Hi"}), *CHAT)["model"] == "qwen3.5:2b"
    assert good(client.post("/api/chat", json={**ask, "model": "qwen3.5:2b"}), *CHAT)["model"] == "qwen3.5:2b"
    ollama.installed.remove("qwen2.5-coder:1.5b")
    assert good(client.post("/api/chat", json=ask), *CHAT)["model"] == "qwen3.5:2b"


def test_errors(client, ollama):
    error(client.post("/api/chat", json={}), 422)
    error(client.post("/api/chat", json={"message": "Hi", "history": [{"role": "system", "content": "x"}]}), 422)
    error(client.post("/api/chat", json={"message": "Hi", "model": "nope"}), 404)
    error(client.post("/api/chat", json={"message": "Hi", "model": "nomic-embed-text"}), 400)
    error(client.get("/nope"), 404)
    ollama.down = True  # no model means an error, never a made-up answer
    for response in (client.post("/api/chat", json={"message": "Hi"}), client.get("/api/models"), client.post("/api/agents/run", json={"task": "Write a memo"})):
        error(response, 503)


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_the_frontend_may_call(client, origin):
    ask = {"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    assert client.options("/api/chat", headers=ask).headers["access-control-allow-origin"] == origin
    assert client.post("/api/chat", json={}, headers={"Origin": origin}).headers["access-control-allow-origin"] == origin  # errors too


def test_other_sites_may_not_call(client):
    assert "access-control-allow-origin" not in client.get("/health", headers={"Origin": "http://evil.example"}).headers
    assert client.get("/health", headers={"Host": "evil.example"}).status_code == 400


# 4 and 5: documents

UPLOAD = ("document_id", "filename", "pages", "chunks", "status")
QUERY = ("response", "model", "sources", "duration_ms")


def test_upload_and_query(client, upload, ollama):
    doc = good(upload("sop.txt", SOP), *UPLOAD)
    assert (doc["filename"], doc["pages"], doc["chunks"], doc["status"]) == ("sop.txt", 1, 1, "ready")
    ollama.answer = "The GM Materials must approve [1], see also [9]."
    body = good(client.post("/api/documents/query", json={"document_id": doc["document_id"], "question": "Who approves?", "model": "qwen3.5:2b"}), *QUERY)
    assert body["response"] == "The GM Materials must approve [1], see also."  # source 9 does not exist
    assert set(body["sources"][0]) == {"page", "snippet"} and body["sources"][0]["page"] == 1
    assert "GM Materials" in body["sources"][0]["snippet"]
    error(client.post("/api/documents/query", json={"document_id": "nope", "question": "Anything?"}), 404)


@pytest.mark.parametrize("with_embeddings", [True, False])
def test_long_documents_are_searched(client, upload, ollama, with_embeddings):
    if not with_embeddings:
        ollama.installed.remove("nomic-embed-text:latest")
    filler = "\n\n".join(f"Section {i}. Pumps and pipes are checked every week by the maintenance crew." for i in range(300))
    doc = upload("manual.txt", f"{filler}\n\nThe canteen serves lunch at noon.\n\n{filler}").json()
    good(client.post("/api/documents/query", json={"document_id": doc["document_id"], "question": "When is lunch in the canteen?"}), *QUERY)
    sent = ollama.requests[-1]["messages"][-1]["content"]
    assert "lunch at noon" in sent and len(sent) < 8000


def test_explain_this_covers_a_whole_long_document(client, upload, ollama):
    text = "\n\n".join(f"Part {i}. " + f"Topic{i} is described here in some detail for the reader. " * 8 for i in range(60))
    doc = upload("lecture.txt", text).json()
    ask = lambda q: client.post("/api/documents/query", json={"document_id": doc["document_id"], "question": q}) and ollama.requests[-1]["messages"][-1]["content"]
    sent = ask("explain me this")
    parts = [int(n) for n in re.findall(r"Topic(\d+) ", sent)]
    assert min(parts) == 0 and max(parts) == 59 and len(set(parts)) >= 8 and len(sent) < 11000
    assert "Topic31 " in ask("What is Topic31?")
    assert about_everything("What are the main findings?") and not about_everything("Explain escape sequences")


def test_source_numbers_match_the_list(client, upload, ollama):
    doc = upload("long.txt", "\n\n".join(f"Fact {i}. " + f"Word{i} " * 110 for i in range(5))).json()
    ollama.answer = "First [2]. Then [4]. First again [2]."
    body = client.post("/api/documents/query", json={"document_id": doc["document_id"], "question": "Explain this"}).json()
    assert body["response"] == "First [1]. Then [2]. First again [1]." and len(body["sources"]) == 2


def make(kind: str) -> bytes:
    out = io.BytesIO()
    if kind == "pptx":
        deck = pptx.Presentation()
        for words in ("Cover", "Pump P-101 trips at 9 bar"):
            deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = words
        deck.save(out)
    else:
        Image.open(io.BytesIO(picture("Pump P-101"))).save(out, kind)
    return out.getvalue()


@pytest.mark.parametrize("name,data", [
    ("deck.pptx", lambda: make("pptx")), ("page.html", b"<style>x{}</style><h1>Pump</h1><p>P-101 trips</p><script>bad()</script>"),
    ("script.py", b"print('P-101')"), ("settings.weird", b"pump = P-101"), ("README", b"Pump P-101"), ("data.json", b'{"pump": "P-101"}'),
    ("photo.webp", lambda: make("WEBP")), ("photo.tiff", lambda: make("TIFF")),
    ("old.rtf", rb"{\rtf1\ansi Pump P-101 trips at 9 bar.}"),
])
def test_many_kinds_of_file(client, upload, ollama, name, data):
    if name == "old.rtf" and not shutil.which("textutil") or name.startswith("photo") and not client.app.state.ocr.engine:
        pytest.skip("needs a tool this computer does not have")
    doc = good(upload(name, data() if callable(data) else data), *UPLOAD)
    client.post("/api/documents/query", json={"document_id": doc["document_id"], "question": "Which pump?"})
    sent = ollama.requests[-1]["messages"][-1]["content"]
    assert "P-101" in sent and "bad()" not in sent


@pytest.mark.skipif(not shutil.which("sips"), reason="needs macOS")
def test_iphone_photos(client, tmp_path):
    (tmp_path / "a.png").write_bytes(picture("4.2 bar"))
    if subprocess.run(["sips", "-s", "format", "heic", str(tmp_path / "a.png"), "--out", str(tmp_path / "a.heic")], capture_output=True).returncode:
        pytest.skip("this Mac cannot write HEIC")
    good(client.post("/api/images/analyze", files={"file": ("a.heic", (tmp_path / "a.heic").read_bytes())}, data={"prompt": "Read it"}), *CHAT)


@pytest.mark.parametrize("name,data,status", [
    ("a.zip", b"PK", 415), ("a.mp4", b"x", 415), ("a.key", b"\x00\x01\x02", 415), ("a.pptx", b"PK not a zip", 400),
    ("a.exe", b"MZ", 415), ("a.pdf", b"not a pdf", 400), ("a.docx", b"PK not a zip", 400), ("a.png", b"not an image", 400),
    ("a.txt", b"", 400), ("a.txt", b"x" * (26 * 1024 * 1024), 413),
])
def test_bad_uploads_are_refused(client, upload, tmp_path, name, data, status):
    error(upload(name, data), status)
    assert not list((tmp_path / "uploads").iterdir())


def test_uploaded_names_cannot_escape_the_folder(upload, tmp_path):
    assert upload("../../evil.txt", SOP).json()["filename"] == "evil.txt"
    assert [p.name.startswith("doc_") for p in (tmp_path / "uploads").iterdir()] == [True]


def test_scanned_pdfs_are_read(client, upload):
    if not client.app.state.ocr.engine:
        pytest.skip("no text recognition on this computer")
    scan = io.BytesIO()
    pages = [Image.open(io.BytesIO(picture(t))) for t in ("Cover page of the report", "Pump P-101 pressure 4.2 bar")]
    pages[0].save(scan, "PDF", save_all=True, append_images=pages[1:])
    doc = good(upload("scan.pdf", scan.getvalue()), *UPLOAD)
    assert doc["pages"] == 2
    body = good(client.post("/api/documents/query", json={"document_id": doc["document_id"], "question": "pump pressure"}), *QUERY)
    assert any("4.2" in x["snippet"] and x["page"] == 2 for x in body["sources"])


# 6: images

def test_images(client, ollama):
    png = {"file": ("g.png", picture("4.2 bar"))}
    body = good(client.post("/api/images/analyze", files=png, data={"prompt": "Read it", "model": "auto"}), *CHAT)
    assert body["model"] == "qwen3.5:2b" and ollama.requests[-1]["messages"][-1]["images"]
    error(client.post("/api/images/analyze", files=png, data={"prompt": "Read it", "model": "qwen2.5-coder:1.5b"}), 400)  # cannot see
    error(client.post("/api/images/analyze", files={"file": ("a.pdf", b"%PDF-")}, data={"prompt": "x"}), 415)


# 7 and 8: agent and artifacts

RUN = ("response", "model", "status", "steps", "artifacts", "duration_ms")


def step(tool, args):
    """What the model says: which tool, then its details."""
    return [{"tool": tool}, {"args": args}]


NOTE = {
    "title": "Approval Note", "to": "GM Materials", "subject": "Valves", "table": "bids by Price (INR)",
    "sections": [{"heading": "Background", "text": "Three bids came in.\n- All were opened."}], "recommendation": "Approve Bharat Valves at INR 8,42,000.",
}
# The SOP's limit is read by plain code. Nothing says how to choose, so the model is asked that.
RANK = [{"how_to_choose": "Lowest price", "sort_by": "Price (INR)", "order": "lowest first"}]
PLAN = {"steps": ["Read", "Rank", "Write"], "files_to_make": []}


def test_agent_makes_a_word_file(client, upload, ollama):
    ids = [upload(n, d).json()["document_id"] for n, d in (("sop.txt", SOP), ("bids.csv", BIDS))]
    made_up, wrong = {**NOTE, "recommendation": "Approve at INR 5,55,555."}, {**NOTE, "recommendation": "Approve Apex Flow."}
    # While there are files to read, then bids to rank, only one tool makes sense, so IRIS does not ask which.
    ollama.script = [
        PLAN, step("read_document", {"document": "sop.txt", "looking_for": "limits"})[1], step("read_document", {"document": "bids.csv", "looking_for": "prices"})[1],
        *RANK, *step("write_word", made_up), *step("write_word", wrong), *step("write_word", NOTE), step("finish", {"answer": "Bharat Valves is the best valid bid."})[1],
    ]
    body = good(client.post("/api/agents/run", json={"task": "Compare the bids", "model": "auto", "document_ids": ids, "output_format": "docx"}), *RUN)
    assert (body["status"], body["response"], body["model"]) == ("completed", "Bharat Valves is the best valid bid.", "qwen3.5:2b")
    steps = body["steps"]
    assert all(set(x) == {"name", "status", "detail"} for x in steps)
    assert [x["status"] for x in steps] == ["completed"] * 4 + ["failed", "failed"] + ["completed"] * 2
    assert steps[3]["name"] == "Rank bids.csv by Price (INR), lowest first, with Delivery days at most 45"
    ranking = steps[3]["detail"].splitlines()
    assert "Bharat Valves" in ranking[1] and "Apex Flow" in ranking[3] and "Delivery days not at most 45" in ranking[3]
    assert "2 of 3 rows meet every condition: Bharat Valves, Kiran Industries." in ranking
    assert "555,555" in steps[4]["detail"] and "puts Bharat Valves first" in steps[5]["detail"]  # both mistakes were caught

    [artifact] = body["artifacts"]
    assert set(artifact) == {"id", "filename", "mime_type", "size_bytes"} and artifact["filename"] == "Approval_Note.docx"
    file = client.get(f"/api/artifacts/{artifact['id']}")
    assert file.headers["content-type"] == artifact["mime_type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert "Approval_Note.docx" in file.headers["content-disposition"] and len(file.content) == artifact["size_bytes"]
    cells = [c.text for t in docx.Document(io.BytesIO(file.content)).tables for r in t.rows for c in r.cells]
    assert "842,000" in cells and "Approved by" in cells
    error(client.get("/api/artifacts/nope"), 404)


def test_agent_finds_rules_and_bids_in_one_document(client, upload, ollama):
    if not client.app.state.ocr.engine:
        pytest.skip("no text recognition on this computer")
    live_check.samples()
    document_id = upload("bid_pack.pdf", (live_check.HERE / "bid_pack.pdf").read_bytes()).json()["document_id"]
    ollama.script = [
        PLAN, step("read_document", {"document": "bid_pack.pdf", "looking_for": "all"})[1],
        *step("write_word", {**NOTE, "to": "Section Head", "table": "bid_pack by Price (INR)", "recommendation": "Approve Bharat Demo Valves."}),
        step("finish", {"answer": "Bharat Demo Valves."})[1],
    ]
    body = client.post("/api/agents/run", json={"task": "Compare the bids", "document_ids": [document_id], "output_format": "docx"}).json()
    assert body["status"] == "completed", body
    assert body["steps"][2]["name"] == "Rank bid_pack.pdf by Price (INR), lowest first, with Technical score at least 75; Delivery (days) at most 45"
    assert "must be approved by GM Materials" in body["steps"][2]["detail"] and "best choice is Bharat Demo Valves" in body["steps"][2]["detail"]
    note = docx.Document(io.BytesIO(client.get(f"/api/artifacts/{body['artifacts'][0]['id']}").content))
    assert "GM Materials" in [c.text for c in note.tables[0].columns[1].cells]


def test_agent_text_answer_makes_no_files(client, ollama):
    ollama.script = [{**PLAN, "files_to_make": ["docx"]}, *step("finish", {"answer": "Done."})]
    body = good(client.post("/api/agents/run", json={"task": "Explain what a purchase note is", "output_format": "text"}), *RUN)
    assert (body["status"], body["response"], body["artifacts"]) == ("completed", "Done.", [])


def test_agent_fails_honestly(client, ollama, monkeypatch):
    ollama.answer = "not json"
    body = good(client.post("/api/agents/run", json={"task": "Write a memo"}), *RUN)
    assert body["status"] == "failed" and "usable answer" in body["response"] and body["artifacts"] == []
    monkeypatch.setattr(config, "AGENT_TIMEOUT", 0.2)
    client.app.state.runtime.turn = Stuck()
    assert "too long" in good(client.post("/api/agents/run", json={"task": "Write a memo"}), *RUN)["response"]
    client.app.state.agent._busy = True
    error(client.post("/api/agents/run", json={"task": "Another one"}), 409)
    error(client.post("/api/agents/run", json={"task": "Write it", "output_format": "pdf"}), 422)


class Stuck:
    """A model that never gets to answer."""

    async def __aenter__(self):
        await asyncio.sleep(60)

    async def __aexit__(self, *_):
        pass


def test_which_files_to_make():
    assert wanted_files("Make a Word note, a PowerPoint and an Excel sheet") == ["docx", "pptx", "xlsx"]
    assert wanted_files("Prepare approval note slides", "pptx") == ["pptx"]
    assert wanted_files("Prepare a note in Word and an Excel sheet", "docx") == ["docx", "xlsx"]
    assert wanted_files("Write a memo", "text") == [] and wanted_files("Evaluate the vendors") is None


# Files, numbers, text

def test_office_files(tmp_path):
    table = {"title": "Bids / 2026", "columns": ["Vendor", "Price"], "rows": [["=HYPERLINK(1)", 842000], ["B\x00ad", 1.5]]}
    documents.word(tmp_path / "a.docx", title="T\x01", to="", subject="S", sections=[{"heading": "1. H", "text": "**x**"}], table=table)
    documents.slides(tmp_path / "a.pptx", title="T", pages=[{"title": "P", "bullets": ["one", "two"]}], table=table)
    documents.excel(tmp_path / "a.xlsx", title="T", tables=[table])
    assert all(documents.verify(tmp_path / f"a.{k}", k) for k in ("docx", "pptx", "xlsx"))
    assert len(pptx.Presentation(tmp_path / "a.pptx").slides) == 3
    sheet = openpyxl.load_workbook(tmp_path / "a.xlsx").worksheets[0]
    assert sheet["A4"].data_type == "s" and sheet["B4"].value == 842000  # text, not a live formula


def test_numbers():
    assert to_number("₹ 8,42,000") == 842000 and to_number("45 days") == 45 and to_number("P-101") is None
    assert numbers_in("8.42 lakh, 12 items, INR 7,95,000") == {842000.0, 795000.0}
    assert numbers_in("795K, 876.5k and 2 thousand, 88 kg") == {795000.0, 876500.0, 2000.0}
    sheet = as_sheet([["Tender 12"], ["Vendor", "Price"], ["A", "1,000"]])
    assert sheet.columns == ["Vendor", "Price"] and sheet.rows == [["A", 1000]]


@pytest.mark.parametrize("sentence,test,value", [
    ("A score of at least 75 out of 100 is needed.", "at least", 75),
    ("Vendors below 75 are rejected, whatever their price.", "at least", 75),
    ("Delivery must be at most 45 days.", "at most", 45),
    ("Tread life may not be under 50,000 km.", "at least", 50000),
    ("Noise must not exceed 80 dB.", "at most", 80),
    ("Rent is capped at 5 lakh.", "at most", 500000),
    ("Sites more than 30 km away are excluded.", "at most", 30),
    ("Each needs 16 GB of memory or better.", "at least", 16),
])
def test_limits_in_rules(sentence, test, value):
    assert find_limits(sentence) == [(sentence, test, value)]


def test_sentences_that_are_not_limits():
    assert find_limits("Purchases up to INR 5,00,000 are approved by the Section Head. Tea is at 4 pm. Call the office.") == []


def test_choosing_the_winner_from_the_rules():
    columns = ["Price (INR)", "Technical score", "Delivery (days)"]
    rule = "The contract goes to the lowest price among the vendors that meet both the technical and the delivery limits."
    assert deciding_column(f"{rule} Score at least 75.", columns) == (rule, "Price (INR)", "lowest first")
    assert deciding_column("Pick the cheapest.", columns)[1:] == ("Price (INR)", "lowest first")
    assert deciding_column("The highest technical score wins.", columns)[1:] == ("Technical score", "highest first")
    assert deciding_column("Compare the bids. Delivery must be at most 45 days.", columns) is None


def test_false_only_claims_are_corrected():
    ws = Workspace({"task": ""}, {}, None, None, None, qualified=2, compared=5)
    said = {"text": ["It is the only vendor meeting all criteria.", "The sole compliant vendor is A.", "Only 2 bids came in."]}
    assert ws.fix_only(said) == {"text": ["It is a vendor meeting all criteria.", "A compliant vendor is A.", "Only 2 bids came in."]}
    assert ws.fix_only("Bharat is selected as the sole compliant offer.") == "Bharat is selected as a compliant offer."
    assert ws.fix_only("Bharat is the sole compliant winner with a score of 88.") == "Bharat is a compliant winner with a score of 88."
    for true in ("Only compliant vendors are considered.", "Only compliant offers are considered.", "We chose A as the sole vendor for this job."):
        assert ws.fix_only(true) == true
    ws.qualified = 1
    assert ws.fix_only(said) == said
    assert ws.fix_only("The three vendor bids were opened. Four vendors failed two limits.") == "The five vendor bids were opened. Four vendors failed two limits."


def test_claims_of_highest_and_lowest_are_checked():
    ws = Workspace({"task": ""}, {}, None, None, None, best="Bharat", ranking=(
        ["", "Price (INR)", "Technical score", "Delivery (days)"],
        [["Bharat", 842000, 88, 40], ["Deccan", 918000, 91, 35], ["Apex", 795000, 68, 30]], [["Bharat", 842000, 88, 40], ["Deccan", 918000, 91, 35]]))
    for wrong in ("This vendor offers the highest technical score (88).", "Bharat has the shortest delivery time among compliant options."):
        assert "is wrong" in ws.wrong_extreme(wrong)
    for right in ("Bharat offers the lowest price at INR 842,000 among valid bids.", "Apex has the fastest delivery at 30 days.", "Deccan has the highest technical score, 91.",
                  "The rules favour the lowest price.", "The second lowest price is 918,000.", "Deccan has the third lowest price (918,000).", "Bharat scored 88."):
        assert ws.wrong_extreme(right) is None, right
    with pytest.raises(ToolError):
        ws.check_extremes("finish", {"answer": "This vendor offers the highest technical score (88)."})


def test_the_rules_decide_who_approves():
    rules = ("Purchases up to INR 5,00,000 are approved by the Section Head. Purchases above INR 5,00,000 and up to INR 25,00,000 are approved\n"
             "by the GM Materials. Purchases above 25 lakh are approved by the Board.")
    assert find_approvers(rules, 842000) == ("GM Materials", ["Section Head", "Board"])
    assert find_approvers(rules, 500000)[0] == "Section Head" and find_approvers(rules, 2600000)[0] == "Board"
    assert find_approvers("Tea is at 4 pm.", 5) == (None, [])
    ws = Workspace({"task": ""}, {}, None, None, None, approver="GM Materials", not_approvers=["Section Head"])
    fixed = ws.fix_approver({"to": "Vendor", "recommendation": "The Section Head approves A."})
    assert fixed == {"to": "GM Materials", "recommendation": "The GM Materials approves A."}


def test_tables_in_pdfs():
    text = "BIDS\nVendor | Price (INR) | Days\nA | 7,95,000 | 30\nB | 842,000 | 40\nNote: a | b"
    assert tables_in_text(text) == {"Table 1": [["Vendor", "Price (INR)", "Days"], ["A", "7,95,000", "30"], ["B", "842,000", "40"]]}


def test_split_keeps_every_word():
    text = " ".join(f"word{i}" for i in range(2000))
    assert {w for piece in split(text) for w in piece.split()} == set(text.split())


# Staying offline

def test_audit(client):
    client.post("/api/chat", json={"message": "Hi"})
    with pytest.raises(PermissionError):
        socket.create_connection(("1.1.1.1", 443), 2)
    with pytest.raises(PermissionError):
        socket.getaddrinfo("example.com", 443)
    body = good(client.get("/api/audit"), "scope", "source", "started_at", "observed_outbound_requests", "blocked_outbound_requests", "verified", "events", "limitations")
    assert body["observed_outbound_requests"] == 0 and body["verified"] is False and "audit hook" in body["source"]
    assert all(set(e) == {"timestamp", "action", "destination", "disposition"} for e in body["events"])
    seen = {(e["action"], e["destination"], e["disposition"]) for e in body["events"]}
    assert ("model inference", "127.0.0.1:11434", "local") in seen and ("iris-backend tried to connect", "1.1.1.1:443", "blocked") in seen


@pytest.mark.skipif(not sandbox.engine(), reason="no sandbox on this computer")
@pytest.mark.parametrize("code", [
    "import socket; socket.create_connection(('1.1.1.1', 443), 2)",
    "import socket; socket.create_connection(('127.0.0.1', 22), 2)",
    f"print(open({str(__file__)!r}).read())",
    "open('/private/tmp/iris-escape', 'w')",
    "import subprocess; subprocess.run(['/bin/ls'])",
])
def test_sandbox_blocks(code):
    result = sandbox.run(code)
    assert not result.ok and "Error" in result.output


@pytest.mark.skipif(not sandbox.engine(), reason="no sandbox on this computer")
def test_sandbox_runs_and_stops_code(tmp_path):
    (tmp_path / "a.csv").write_text("5")
    assert sandbox.run("print(int(open('a.csv').read()) * 2)", {"a.csv": tmp_path / "a.csv"}).output == "10"
    assert "too long" in sandbox.run("while True: pass", timeout=1).output
