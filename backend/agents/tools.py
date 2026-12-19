"""The agent's allowlist. If a tool is not in TOOLS, the agent cannot do it."""
from __future__ import annotations

import asyncio
import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

import pypdfium2 as pdfium

from agents import documents, sandbox
from agents.rules import MONEY, find_approvers, ranking_choices, same_word, word_list
from models.router import Router
from rag import extract
from rag.index import Index
from rag.vision import look
from store import Store, new_id

READ_LIMIT = 2600
KIND_NAMES = {"docx": "Word document", "pptx": "PowerPoint deck", "xlsx": "Excel workbook", "code": "Python script"}


# "the only vendor that meets", "the sole compliant supplier". Not "only compliant vendors are considered", which is true.
_ONE = r"(?:vendor|supplier|bidder|bid|offer|proposal|quote|quotation|tender|submission|choice|option|candidate|one)"
_FITS = r"(?:fully |technically )?(?:compliant|qualif\w+|eligible|valid)"
ONLY = re.compile(rf"\b(?:the )?(?:sole|only) (?=(?:{_FITS} (?!\w+s\b)[a-z]+\b|{_ONE} (?:that|to|who|which|meet\w*|with|satisf\w*)\b))", re.I)
EXTREME = re.compile(r"(?<!second )(?<!second-)(?<!third )(?<!fourth )(?<!fifth )(?<!next )\b(?:(highest|longest|greatest|largest)|(lowest|cheapest|shortest|fastest|quickest|smallest))\b", re.I)
COUNTS = ["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
COUNT = re.compile(rf"\b({'|'.join(COUNTS)})\b(?= (?:\w+ )?(?:vendors?|bids|bidders|suppliers|quotes|quotations|proposals|offers)\b)", re.I)


class ToolError(Exception):
    """A problem the agent can read and fix."""


def to_number(value) -> float | int | None:
    if documents.is_number(value):
        return value
    text = re.sub(r"^(rs\.?|inr|₹|\$|€|£)\s*|\s*(/-|%|days?|rs\.?|inr)$", "", str(value or "").strip(), flags=re.I).replace(",", "")
    if not re.fullmatch(r"-?\d+(\.\d+)?", text):
        return None
    return float(text) if "." in text else int(text)


def numbers_in(text: str) -> set[float]:
    """Numbers big or exact enough to matter. Also reads '8.42 lakh' as 842000 and '842K' as 842000."""
    found = set()
    for digits, unit in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|crores?|lac|cr\b|k\b|thousand)?", text, re.I):
        value = float(digits.replace(",", "").rstrip(".") or 0)
        if unit:
            value *= {"c": 1e7, "l": 1e5}.get(unit[0].lower(), 1e3)
        if value >= 100 or "." in digits:
            found.add(value)
    return found


def flatten(value) -> str:
    if isinstance(value, dict):
        return "\n".join(flatten(v) for v in value.values())
    return "\n".join(map(flatten, value)) if isinstance(value, list) else str(value)


@dataclass
class Sheet:
    columns: list[str]
    rows: list[list]

    @property
    def number_columns(self) -> list[str]:
        return [c for i, c in enumerate(self.columns) if any(documents.is_number(r[i]) for r in self.rows)]


@dataclass
class Workspace:
    """Everything one run knows."""

    run: dict
    docs: dict[str, dict]
    index: Index
    store: Store
    router: Router
    keep_code: bool = False
    opened: set = field(default_factory=set)
    tables: dict[str, dict] = field(default_factory=dict)
    sheets: dict[str, dict[str, Sheet]] = field(default_factory=dict)
    known: set = field(default_factory=set)
    unproven: set = field(default_factory=set)
    warned: set = field(default_factory=set)
    best: str | None = None  # the name in the top row of the latest ranking
    qualified: int = 0  # how many rows of that ranking meet every condition
    compared: int = 0  # how many rows it has
    ranking: tuple = ((), (), ())  # its columns, all its rows, and the rows that meet every condition
    doubtful: list = field(default_factory=list)  # claims the model kept although the table says otherwise
    approver: str | None = None  # who the rules say must approve the best row's price
    not_approvers: list = field(default_factory=list)
    used: tuple[str, str] | None = None  # (role, model) when a tool used a model of its own

    async def prepare(self) -> None:
        self.known |= numbers_in(self.run["task"])
        for label, doc in self.docs.items():
            self.known |= numbers_in(self.index.text(doc["document_id"]))
            if doc["kind"] in ("xlsx", "csv"):
                raw = await asyncio.to_thread(extract.read_tables, Path(doc["path"]), doc["kind"])
            elif doc["kind"] in ("pdf", "docx", "pptx", "html", "image"):
                raw = extract.tables_in_text(self.index.text(doc["document_id"]))
            else:
                raw = {}
            if raw:
                if sheets := {name: s for name, rows in raw.items() if (s := as_sheet(rows)) and s.number_columns}:
                    self.sheets[label] = sheets

    def of_kind(self, *kinds) -> list[str]:
        return [label for label, d in self.docs.items() if d["kind"] in kinds]

    @property
    def unopened(self) -> list[str]:
        return [label for label in self.docs if label not in self.opened]

    @property
    def written(self) -> list[str]:
        """Documents that can hold rules. A PDF may hold the rules and the table to compare, so it counts too."""
        return [d["document_id"] for d in self.docs.values() if d["kind"] not in ("xlsx", "csv")]

    def check_numbers(self, tool: str, args: dict) -> None:
        """Stop made-up figures. The agent gets one chance to fix them; after that they are reported to the user."""
        missing = {n for n in numbers_in(flatten(args)) if not 1900 <= n <= 2100 and not any(abs(n - k) <= abs(k) * 0.005 for k in self.known)}
        if missing and tool not in self.warned:
            self.warned.add(tool)
            listed = ", ".join(f"{n:,.10g}" for n in sorted(missing))
            raise ToolError(f"These numbers are not in the files or results: {listed}. Use only numbers you have seen, or leave them out.")
        self.unproven |= missing

    def check_choice(self, tool: str, text: str) -> None:
        """A recommendation has to agree with the ranking."""
        if self.best and self.best.lower() not in text.lower() and f"{tool} choice" not in self.warned:
            self.warned.add(f"{tool} choice")
            raise ToolError(f"The ranking puts {self.best} first, but your text does not say so. Recommend {self.best} and give the reasons.")

    def fix_only(self, value):
        """Correct claims about the ranking that the model often gets wrong: "the only vendor" when there are more, and how many were compared."""
        if not self.compared:
            return value
        if isinstance(value, dict):
            return {k: self.fix_only(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.fix_only(v) for v in value]
        if not isinstance(value, str):
            return value
        if self.qualified > 1:
            value = ONLY.sub(lambda m: "A " if m[0][0].isupper() else "a ", value)
        true = {self.compared, self.qualified, self.compared - self.qualified}
        return COUNT.sub(lambda m: m[0] if COUNTS.index(m[1].lower()) + 2 in true or self.compared > 10 else COUNTS[self.compared - 2], value)

    def wrong_extreme(self, text: str) -> str | None:
        """Find a claim such as "the highest score (88)" that the table disproves, and say what is true."""
        columns, rows, valid = self.ranking
        for sentence in re.split(r"(?<=[.;!?])\s+|\n+", text):
            for sign in EXTREME.finditer(sentence):
                after = word_list(sentence[sign.start() :])[:5]
                for i, column in enumerate(columns):
                    if not any(same_word(w, x) for w in after for x in word_list(column)):
                        continue
                    pick = max if sign[1] else min
                    groups = [[r[i] for r in group if documents.is_number(r[i])] for group in (rows, valid)]
                    true = {pick(g) for g in groups if g}
                    values = {float(v) for g in groups for v in g}
                    said = {n for d in re.findall(r"\d[\d,]*(?:\.\d+)?", sentence) if (n := float(d.replace(",", ""))) in values}
                    about_best = self.best and (self.best.lower() in sentence.lower() or re.match(r"(this|the (selected|chosen|recommended)) ", sentence, re.I))
                    if not said and about_best:
                        said = {r[i] for r in valid[:1]}
                    if said and true and not said & true:
                        return f'"{sentence.strip()[:160]}" is wrong: the {sign[0].lower()} {column} is {documents.show(pick(groups[1] or groups[0]))} among the valid rows, not {documents.show(min(said))}.'
                    break
        return None

    def check_extremes(self, tool: str, args: dict) -> None:
        problem = self.wrong_extreme(flatten(args))
        if problem and f"{tool} extreme" not in self.warned:
            self.warned.add(f"{tool} extreme")
            raise ToolError(f"{problem} Correct it or leave it out.")
        if problem:
            self.doubtful.append(problem)

    def fix_approver(self, args: dict) -> dict:
        """The rules decide who approves, not the model."""
        if not self.approver:
            return args
        text = args["recommendation"]
        for name in self.not_approvers:
            text = re.sub(rf"\b{re.escape(name)}\b", self.approver, text)
        return {**args, "to": self.approver, "recommendation": text}

    def add_file(self, title: str, kind: str, build: Callable[[Path], None], verified: bool | None = None) -> str:
        file_id = new_id("file")
        extension = "py" if kind == "code" else kind
        folder = self.store.outputs / self.run["run_id"]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{file_id}.{extension}"
        build(path)
        ok = documents.verify(path, kind) if verified is None else verified
        if not ok:
            path.unlink(missing_ok=True)
            raise ToolError("The file did not open correctly after it was written. Try again with simpler content.")
        name = f"{re.sub(r'[^A-Za-z0-9]+', '_', title).strip('_')[:60] or 'IRIS'}.{extension}"
        taken = {f["filename"] for f in self.run["files"]}
        stem, n = name.rsplit(".", 1)[0], 2
        while name in taken:
            name, n = f"{stem}_{n}.{extension}", n + 1
        size = path.stat().st_size
        self.store.run(("INSERT INTO files VALUES(?,?,?,?,?,?,?)", (file_id, self.run["run_id"], name, kind, size, 1, str(path))))
        self.run["files"].append({"file_id": file_id, "filename": name, "kind": kind, "size_bytes": size})
        return name


def as_sheet(rows: list[list]) -> Sheet | None:
    """Find the heading row (the first with two or more text cells) and turn text numbers into numbers."""
    for i, row in enumerate(rows[:15]):
        if sum(isinstance(c, str) and bool(c.strip()) and to_number(c) is None for c in row) >= 2 and len(rows) > i + 1:
            width = max(j for j, c in enumerate(row) if c not in (None, "")) + 1
            columns = [str(c).strip() if c not in (None, "") else f"Column {j + 1}" for j, c in enumerate(row[:width])]
            body = [list(r[:width]) + [None] * (width - len(r)) for r in rows[i + 1 :]]
            return Sheet(columns, [[n if (n := to_number(c)) is not None else c for c in r] for r in body])
    return None


# Reading

async def read_document(ws: Workspace, args: dict) -> str:
    doc = ws.docs[args["document"]]
    text = ws.index.text(doc["document_id"])
    ws.opened.add(args["document"])
    if len(text) <= READ_LIMIT:
        return text or "There is no readable text in this file."
    hits = await ws.index.search(args.get("looking_for") or ws.run["task"], [doc["document_id"]], 3)
    parts = [f"[{'page ' + str(h['page']) if h['page'] else 'part'}] {h['snippet']}" for h in hits]
    return f"This file is long. These are the parts that match best:\n" + "\n---\n".join(parts)


async def search_documents(ws: Workspace, args: dict) -> str:
    hits = await ws.index.search(args["query"], [d["document_id"] for d in ws.docs.values()], 4)
    return "\n---\n".join(f"[{h['filename']}{', page ' + str(h['page']) if h['page'] else ''}] {h['snippet']}" for h in hits) or "Nothing found."


async def look_at_image(ws: Workspace, args: dict) -> str:
    doc = ws.docs[args["document"]]

    def load():
        if doc["kind"] == "image":
            return extract.open_image(Path(doc["path"]).read_bytes())
        with extract._pdf_lock:
            pdf = pdfium.PdfDocument(doc["path"])
            try:
                return pdf[0].render(scale=2).to_pil().convert("RGB")
            finally:
                pdf.close()

    seen = await look(ws.router, ws.index.ocr, await asyncio.to_thread(load), args["question"])
    ws.opened.add(args["document"])
    ws.used = ("vision", seen["model"])
    return f"{seen['answer']}\n\nText in the image:\n{seen['ocr_text'][:1500] or 'none'}"


# Working things out

def _meets(value, test: str, wanted: str) -> bool:
    a, b = to_number(value), to_number(wanted)
    if test == "equals" or a is None or b is None:
        return a == b if a is not None and b is not None else str(value).strip().lower() == str(wanted).strip().lower()
    return a >= b if test == "at least" else a <= b


async def choose_ranking(ws: Workspace, ask) -> dict:
    label = next(iter(ws.sheets))
    if len(ws.sheets) > 1:
        answer, _ = await ask(f"TASK: {ws.run['task']}\n\nWhich spreadsheet has the options to compare?", obj(document=one_of(ws.sheets)), 60)
        label = answer["document"]
    sheet = max(ws.sheets[label].values(), key=lambda s: len(s.rows))
    rules = "\n".join(map(ws.index.text, ws.written))
    if len(rules) > 6000:
        hits = await ws.index.search(f"limits and rules for {', '.join(sheet.number_columns)}", ws.written, 6)
        rules = "\n".join(h["snippet"] for h in hits)
    return {"document": label, **await ranking_choices(ask, ws.run["task"], rules, sheet.number_columns)}


async def rank_table(ws: Workspace, args: dict) -> str:
    label = args["document"]
    sheet = max(ws.sheets[label].values(), key=lambda s: (args["sort_by"] in s.columns, len(s.rows)))

    def column(name: str) -> int:
        if name in sheet.columns:
            return sheet.columns.index(name)
        close = difflib.get_close_matches(name.lower(), [c.lower() for c in sheet.columns], 1, 0.5)
        if not close:
            raise ToolError(f"There is no column called {name} in {label}. The columns are: {', '.join(sheet.columns)}.")
        return [c.lower() for c in sheet.columns].index(close[0])

    by = column(args["sort_by"])
    rows = [r for r in sheet.rows if documents.is_number(r[by])]
    if not rows:
        raise ToolError(f"The column {sheet.columns[by]} has no numbers to sort by.")
    tests = list(dict.fromkeys((column(c["column"]), c["test"], c["value"]) for c in args["conditions"]))
    for i, test, value in tests:
        if test != "equals" and to_number(value) is None:
            raise ToolError(f"The limit for {sheet.columns[i]} must be a plain number, not {value!r}.")
    failed = {id(r): [f"{sheet.columns[i]} not {t} {v}" for i, t, v in tests if not _meets(r[i], t, v)] for r in rows}
    low_first = args["order"] == "lowest first"
    rows.sort(key=lambda r: (bool(failed[id(r)]), r[by] if low_first else -r[by]))
    columns = ["Rank", *sheet.columns] + (["Meets conditions"] if tests else [])
    out, place = [], 0
    for r in rows:
        place += not failed[id(r)]
        out.append(["-" if failed[id(r)] else place, *r] + ([("No: " + "; ".join(failed[id(r)])) if failed[id(r)] else "Yes"] if tests else []))
    name = f"{Path(label).stem} by {sheet.columns[by]}"
    ws.tables[name] = {"title": name.replace("_", " "), "columns": columns, "rows": out}
    ws.opened.add(label)

    lines = [f"Table saved as \"{name}\". Ranked by {sheet.columns[by]}, {args['order']}:"]
    lines += [", ".join(f"{c}: {documents.show(v)}" for c, v in zip(columns, r)) for r in out[:12]]
    good = [r for r in rows if not failed[id(r)]]
    label_at = next((i for i, v in enumerate(rows[0]) if isinstance(v, str)), None)
    ws.best, ws.qualified = str(good[0][label_at]) if good and label_at is not None else None, len(good)
    ws.compared = len(rows) if len(rows) > 1 else 0
    ws.ranking = ([c if c in sheet.number_columns else "" for c in sheet.columns], rows, good)
    if not good:
        lines.append("RESULT: no row meets every condition.")
    elif ws.best:
        lines.append(f"RESULT: the best choice is {ws.best}, with {sheet.columns[by]} {documents.show(good[0][by])}. It is the first row that meets every condition.")
    price = next((i for i, c in enumerate(sheet.columns) if set(re.findall(r"[a-z]+", c.lower())) & MONEY), None)
    if good and price is not None and documents.is_number(good[0][price]):
        ws.approver, ws.not_approvers = find_approvers("\n".join(map(ws.index.text, ws.written)), good[0][price])
        if ws.approver:
            lines.append(f"APPROVAL: {documents.show(good[0][price])} must be approved by {ws.approver}.")
    if tests and good and label_at is not None:
        lines.append(f"{len(good)} of {len(rows)} rows meet every condition: {', '.join(str(r[label_at]) for r in good[:12])}.")
    if args.get("unmatched"):
        lines.append("Limits in the files that match no column, so they were not used: " + " | ".join(args["unmatched"][:5]))
    if len(good) > 1:
        a, b = good[0][by], good[1][by]
        lines.append(f"First and second differ by {documents.show(abs(b - a))}" + (f" ({abs(b - a) / abs(a) * 100:.1f}%)." if a else "."))
    return "\n".join(lines)


CODE_RULES = (
    "Write one complete Python 3 script. Use only the standard library and openpyxl. There is no internet. "
    "pandas and numpy are not installed. Open files by name from the current folder. Print the result with a short label. Reply with one Python code block only."
)


async def run_python(ws: Workspace, args: dict) -> str:
    route = await ws.router.pick("code", "Writing code")
    ws.used = ("code", route.model)
    files = {label: Path(d["path"]) for label, d in ws.docs.items()}
    preview = "\n".join(f"{label}:\n{ws.index.text(d['document_id'])[:500]}" for label, d in ws.docs.items() if d["kind"] in ("xlsx", "csv", "text"))
    messages = [
        {"role": "system", "content": CODE_RULES},
        {"role": "user", "content": f"Goal: {args['goal']}\n\nFiles: {', '.join(files) or 'none'}\n{preview[:2500]}"},
    ]
    result = None
    for attempt in range(3):
        reply = await ws.router.runtime.chat(route.model, messages, temperature=0.1 + attempt * 0.2, max_tokens=1200)
        block = re.search(r"```(?:python|py)?\s*\n(.*?)(?:```|$)", reply, re.S)
        code = (block[1] if block else reply).strip()
        result = await asyncio.to_thread(sandbox.run, code, files)
        if result.ok and result.output:
            if ws.keep_code:
                ws.add_file(args["goal"][:50], "code", lambda p: p.write_text(code + "\n", encoding="utf-8"), verified=True)
            return f"The code ran without errors. It printed:\n{result.output[:2000]}"
        problem = result.output[-900:] or "It printed nothing."
        messages = messages[:2] + [{"role": "assistant", "content": f"```python\n{code}\n```"}, {"role": "user", "content": f"That did not work:\n{problem}\nFix it and send the whole script again."}]
    raise ToolError(f"The code still failed after 3 tries. Last message:\n{result.output[-500:] or 'It printed nothing.'}")


# Making files

def _table(ws: Workspace, args: dict) -> dict | None:
    return ws.tables.get(args.get("table") or "")


async def write_word(ws: Workspace, args: dict) -> str:
    args = ws.fix_approver(ws.fix_only(args))
    ws.check_numbers("write_word", args)
    ws.check_extremes("write_word", args)
    ws.check_choice("write_word", args["recommendation"])
    reference = f"IRIS/{ws.run['created_at'][:10].replace('-', '')}/{ws.run['run_id'][-4:].upper()}"
    name = await asyncio.to_thread(ws.add_file, args["title"], "docx", lambda p: documents.word(
        p, title=args["title"], to=args["to"], subject=args["subject"], sections=args["sections"],
        recommendation=args["recommendation"], table=_table(ws, args), reference=reference))
    return f"Made {name} and opened it again to check it."


async def write_slides(ws: Workspace, args: dict) -> str:
    args = ws.fix_only(args)
    ws.check_numbers("write_slides", args)
    ws.check_extremes("write_slides", args)
    name = await asyncio.to_thread(ws.add_file, args["title"], "pptx", lambda p: documents.slides(
        p, title=args["title"], subtitle=args["subtitle"], pages=args["slides"], table=_table(ws, args)))
    return f"Made {name} and opened it again to check it."


async def write_excel(ws: Workspace, args: dict) -> str:
    tables = list(ws.tables.values())
    if not tables:
        ws.check_numbers("write_excel", args)
        width = len(args["columns"])
        rows = [[n if (n := to_number(c)) is not None else c for c in [*r, *[""] * width][:width]] for r in args["rows"]]
        if not width or not rows:
            raise ToolError("The table needs at least one column and one row.")
        tables = [{"title": args["title"], "columns": args["columns"], "rows": rows}]
    name = await asyncio.to_thread(ws.add_file, args["title"], "xlsx", lambda p: documents.excel(p, title=args["title"], tables=tables))
    return f"Made {name} and opened it again to check it."


async def finish(ws: Workspace, args: dict) -> str:
    args = ws.fix_only(args)
    ws.check_numbers("finish", args)
    ws.check_extremes("finish", args)
    ws.check_choice("finish", args["answer"])
    return args["answer"]


# What the model is told about each tool, and the exact shape its arguments must have

S = {"type": "string"}


def obj(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def one_of(values) -> dict:
    return {"type": "string", "enum": list(values)}


@dataclass
class Tool:
    about: str
    run: Callable[[Workspace, dict], Awaitable[str]]
    args: Callable[[Workspace], dict] | None
    makes: str | None = None
    fill: Callable[..., Awaitable[dict]] | None = None  # works out the arguments in smaller questions


def _with_table(ws: Workspace, **properties) -> dict:
    return obj(**properties, **({"table": one_of([*ws.tables, "none"])} if ws.tables else {}))


TOOLS: dict[str, Tool] = {
    "read_document": Tool("Read a file.", read_document, lambda ws: obj(document=one_of([d for d in ws.unopened if d not in ws.of_kind("image")] or ws.docs), looking_for=S)),
    "search_documents": Tool("Find a fact, rule or limit across all the files.", search_documents, lambda ws: obj(query=S)),
    "look_at_image": Tool("Look at a picture, drawing or scan and answer a question about it.", look_at_image,
                          lambda ws: obj(document=one_of([d for d in ws.of_kind("image") if d in ws.unopened] or ws.of_kind("image", "pdf")), question=S)),
    "rank_table": Tool("Sort a spreadsheet to find the best row that meets the limits in the rules, and save the result as a table.",
                       rank_table, None, fill=choose_ranking),
    "run_python": Tool("Have a script written and run to calculate something. Say exactly what to calculate and from which file.", run_python, lambda ws: obj(goal=S)),
    "write_word": Tool(
        "Make the Word document. Write 3 sections of 2 or 3 full sentences each: why this is needed, what was compared, which rules apply. Use the facts from every file. "
        "'to' is the person the rules say must approve. The table is added for you. The recommendation must follow RESULT.", write_word,
        lambda ws: _with_table(ws, title=S, to=S, subject=S, sections={"type": "array", "items": obj(heading=S, text=S)}, recommendation=S), makes="docx"),
    "write_slides": Tool(
        "Make the PowerPoint deck. Write 3 or 4 slides with 2 to 4 short bullets each: the need, the comparison, the recommendation. The table gets its own slide.", write_slides,
        lambda ws: _with_table(ws, title=S, subtitle=S, slides={"type": "array", "items": obj(title=S, bullets={"type": "array", "items": S})}), makes="pptx"),
    "write_excel": Tool("Make the Excel workbook. Saved tables are put in for you.", write_excel,
                        lambda ws: obj(title=S) if ws.tables else obj(title=S, columns={"type": "array", "items": S}, rows={"type": "array", "items": {"type": "array", "items": S}}), makes="xlsx"),
    "finish": Tool("Give the user the final answer in 2 to 4 sentences.", finish, lambda ws: obj(answer=S)),
}


def describe(tool: str, args: dict) -> str:
    """One line for the user about what a step does, taken from what it really does."""
    if tool == "rank_table":
        limits = "; ".join(f"{c['column']} {c['test']} {c['value']}" for c in args["conditions"])
        return f"Rank {args['document']} by {args['sort_by']}, {args['order']}" + (f", with {limits}" if limits else "")
    return {
        "read_document": "Read {document}", "search_documents": "Search the files for: {query}", "look_at_image": "Look at {document}: {question}",
        "run_python": "Write and run code: {goal}", "write_word": "Write the Word document: {title}", "write_slides": "Build the slides: {title}",
        "write_excel": "Build the Excel workbook: {title}", "finish": "Give the final answer",
    }[tool].format(**args)


def signature(tool: str, args: dict) -> str:
    return tool + json.dumps({k: v for k, v in args.items() if k not in ("looking_for", "how_to_choose", "unmatched")}, sort_keys=True).lower()
