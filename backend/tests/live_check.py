"""Full check with the real models. Start Ollama and the backend first, then:

    python tests/live_check.py

It checks all nine endpoints against API_CONTRACT.md, makes sample files in backend/samples (all names and figures are invented) and runs the demo story.
"""
import io
import re
import sys
import textwrap
from pathlib import Path

import docx
import httpx
import openpyxl
import pptx
from PIL import Image, ImageDraw, ImageFont

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
HERE = Path(__file__).resolve().parent.parent / "samples"
REPORT = [
    "COASTAL DEMO REFINERY", "INSPECTION REPORT  IR-2047", "", "Unit: Crude Unit 2", "Equipment: Feed pump P-101 discharge valves",
    "Inspected: 4 December 2026", "", "Findings", "1. Gate valves V-12, V-13 and V-14 leak past the seat.",
    "2. Body wall thickness is 7.1 mm. The minimum is 8.0 mm.", "3. The valves are past their 12 year service life.", "",
    "Action needed", "Replace all 3 valves before the shutdown", "ends on 28 February 2027.",
]
RULES = [
    ("Who approves", "Purchases up to INR 5,00,000 are approved by the Section Head. Purchases above INR 5,00,000 and up to INR 25,00,000 are approved by the GM Materials. Anything higher goes to the Board."),
    ("Technical limits", "A vendor must have a technical score of at least 75 out of 100. Vendors below 75 are rejected, whatever their price."),
    ("Delivery", "Delivery for shutdown jobs must be at most 45 days."),
    ("Choosing the vendor", "The contract goes to the lowest price among the vendors that meet both the technical and the delivery limits."),
]
BIDS = [
    ["Vendor", "Price (INR)", "Technical score", "Delivery (days)"],
    ["Apex Flow Controls", 795000, 68, 30], ["Bharat Demo Valves", 842000, 88, 40], ["Coromandel Fittings", 810000, 81, 70],
    ["Deccan Process Equip", 918000, 91, 35], ["Eastern Valve Works", 876500, 79, 45],
]


def samples() -> dict[str, Path]:
    HERE.mkdir(exist_ok=True)
    page = Image.new("L", (1240, 1754), 250)
    draw = ImageDraw.Draw(page)
    for i, line in enumerate(REPORT):
        draw.text((110, 130 + i * 62), line, fill=35, font=ImageFont.load_default(42 if i < 2 else 32))
    pack = [page.rotate(0.6, fillcolor=250)]
    pack[0].save(HERE / "inspection_report_scan.pdf", resolution=150)
    sop = docx.Document()
    sop.add_heading("Purchase SOP (sample)", 0)
    for heading, text in RULES:
        sop.add_heading(heading, 1)
        sop.add_paragraph(text)
    sop.save(str(HERE / "purchase_sop.docx"))
    book = openpyxl.Workbook()
    for row in BIDS:
        book.active.append(row)
    book.save(HERE / "vendor_bids.xlsx")
    # The same rules and bids as PDFs, for a file picker that only takes PDFs
    def printed(name: str, lines: list) -> None:
        sheet = Image.new("L", (1240, 1754), 255)
        pen, y = ImageDraw.Draw(sheet), 120
        for line in lines:
            cells, size = (line, 26) if isinstance(line, list) else ([line], 30)
            for x, cell in zip((100, 480, 700, 940), cells):
                for part in textwrap.wrap(f"{cell:,}" if isinstance(cell, int) else cell, 66) or [""]:
                    pen.text((x, y), part, fill=0, font=ImageFont.load_default(size))
                    y += 44 * (len(cells) == 1)
            y += 64 if len(cells) > 1 else 14
        sheet.save(HERE / name, resolution=150)
        pack.append(sheet)

    printed("purchase_sop.pdf", ["PURCHASE SOP (SAMPLE)", *(x for rule in RULES for x in ("", *rule))])
    printed("vendor_bids.pdf", ["VENDOR BIDS FOR P-101 VALVES", "", *BIDS])
    # All three in one file, for a frontend that gives the agent one document
    pack[0].save(HERE / "bid_pack.pdf", save_all=True, append_images=pack[1:], resolution=150)
    gauge = Image.new("RGB", (900, 600), "white")
    draw = ImageDraw.Draw(gauge)
    draw.ellipse((300, 60, 600, 360), outline="black", width=8)
    draw.line((450, 210, 540, 130), fill="red", width=8)
    draw.text((340, 390), "PI-101", fill="black", font=ImageFont.load_default(54))
    draw.text((340, 470), "4.2 bar", fill="black", font=ImageFont.load_default(54))
    gauge.save(HERE / "pressure_gauge.png")
    return {p.name: p for p in HERE.iterdir() if p.suffix in (".pdf", ".docx", ".xlsx", ".png")}


def main() -> int:
    api = httpx.Client(base_url=URL, timeout=600, trust_env=False)
    problems = []

    def check(name: str, ok: bool, note: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {note}", flush=True)
        if not ok:
            problems.append(name)

    def call(name: str, response, keys: str) -> dict:
        """The answer must be a 200 with exactly the contract's fields."""
        body = response.json()
        check(f"{name} matches the contract", response.status_code == 200 and set(body) == set(keys.split()), "" if response.status_code == 200 else str(body))
        return body

    health = call("1 health", api.get("/health"), "status runtime model_ready local version")
    check("health is ok", health.get("status") == "ok" and health["model_ready"], str(health))
    models = call("2 models", api.get("/api/models"), "models")["models"]
    check("models include auto and a real one", len(models) > 1 and models[0]["id"] == "auto", "; ".join(f"{m['id']} {m['capabilities']}" for m in models))

    r = call("3 chat", api.post("/api/chat", json={"message": "And what is it made of, in one sentence?", "model": "auto", "history": [
        {"role": "user", "content": "What is a gate valve?"}, {"role": "assistant", "content": "A valve that opens by lifting a flat gate out of the flow."}]}), "response model duration_ms")
    check("chat", len(r["response"]) > 20, f"{r['model']} {r['duration_ms']} ms: {r['response']}")
    r = api.post("/api/chat", json={"message": "Write a Python function that adds two numbers.", "model": "auto"}).json()
    check("auto uses the code model for code", "coder" in r["model"] and "def " in r["response"], f"{r['model']} {r['duration_ms']} ms")

    files, ids = samples(), {}
    for name in ("inspection_report_scan.pdf", "purchase_sop.docx", "vendor_bids.xlsx", "purchase_sop.pdf", "vendor_bids.pdf"):
        doc = call(f"4 upload {name}", api.post("/api/documents/upload", files={"file": (name, files[name].read_bytes())}), "document_id filename pages chunks status")
        ids[name] = doc["document_id"]
    r = call("5 query", api.post("/api/documents/query", json={"document_id": ids["purchase_sop.docx"], "question": "Who approves a purchase of INR 8,42,000?", "model": "auto"}), "response model sources duration_ms")
    check("document question", "GM Materials" in r["response"] and "[1]" in r["response"], f"{r['duration_ms']} ms: {r['response']}")
    r = api.post("/api/documents/query", json={"document_id": ids["inspection_report_scan.pdf"], "question": "Which pump was inspected, and how thick is the valve wall?", "model": "auto"}).json()
    check("question about a scan", "7.1" in r["response"] and "P-101" in r["response"] and "not find" not in r["response"], f"{r['duration_ms']} ms: {r['response']}")
    r = call("6 image", api.post("/api/images/analyze", files={"file": ("g.png", files["pressure_gauge.png"].read_bytes())}, data={"prompt": "What is the instrument tag and what does it read?", "model": "auto"}), "response model duration_ms")
    check("image", "4.2" in r["response"] and "101" in r["response"], f"{r['duration_ms']} ms: {r['response']!r}")

    task = "Read the inspection report and the purchase SOP, compare the vendor bids, and prepare an approval note in Word, a short PowerPoint and an Excel sheet."
    run = call("7 agent", api.post("/api/agents/run", json={"task": task, "model": "auto", "document_ids": [ids[n] for n in ids if n.endswith(".pdf")], "output_format": "docx"}), "response model status steps artifacts duration_ms")
    for step in run["steps"]:
        print(f"      {step['status']:9} {step['name'][:150]}\n                {step['detail'][:160]!r}")
    check("agent finished", run["status"] == "completed", f"{run['duration_ms'] / 1000:.0f} s. {run['response']}")
    ranked = next((x["name"] for x in run["steps"] if x["name"].startswith("Rank ")), "")
    check("agent used exactly the two limits in the SOP", ranked.endswith("lowest first, with Technical score at least 75; Delivery (days) at most 45"), ranked)
    made = {}
    for a in run["artifacts"]:
        file = api.get(f"/api/artifacts/{a['id']}")
        made[a["filename"].rsplit(".", 1)[-1]] = file.content
        check(f"8 artifact {a['filename']}", file.headers["content-type"] == a["mime_type"] and a["filename"] in file.headers["content-disposition"] and len(file.content) == a["size_bytes"])
    check("agent made all three files", set(made) == {"docx", "pptx", "xlsx"})
    if "docx" in made:
        note = docx.Document(io.BytesIO(made["docx"]))
        words = "\n".join(p.text for p in note.paragraphs)
        check("note picks the right vendor", "Bharat" in words.split("Recommendation")[-1], words)
        check("note names the right approver", "Section Head" not in words.split("Recommendation")[-1] and any("GM Materials" in c.text for c in note.tables[0].columns[1].cells))
        check("note does not say only one vendor qualifies", not re.search(r"\b(sole|only)( \w+)? (compliant|qualif\w*|vendor (that|to|who|meeting|which))", words, re.I))
    if "pptx" in made:
        check("deck has slides", len(pptx.Presentation(io.BytesIO(made["pptx"])).slides) >= 4)
    out = HERE.parent / "data" / "live_check"
    out.mkdir(parents=True, exist_ok=True)
    for a in run["artifacts"]:
        (out / a["filename"]).write_bytes(made[a["filename"].rsplit(".", 1)[-1]])
    audit = call("9 audit", api.get("/api/audit"), "scope source started_at observed_outbound_requests blocked_outbound_requests verified events limitations")
    check("no outbound connection was seen", audit["observed_outbound_requests"] == 0 and len(audit["events"]) > 5 and "lsof" in audit["source"], f"{len(audit['events'])} events. {audit['source']}")
    print(f"\n{len(problems)} problem(s): {', '.join(problems) or 'none'}\nFiles are in {out}")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
