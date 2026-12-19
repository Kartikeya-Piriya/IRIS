"""Decides which model does which job. Plain rules: instant, free, and easy to explain to an auditor."""
from __future__ import annotations

import re
from dataclasses import dataclass

from errors import ApiError
from models.runtime import Runtime, full_name

CODE = re.compile(
    r"```|\b(python|javascript|typescript|java|c\+\+|sql|regex|script|function|code|debug|traceback|compile|refactor)\b", re.I
)
REASON = re.compile(r"\b(compare|evaluate|analy[sz]e|recommend|plan|justify|trade-?offs?|step by step|risks?)\b", re.I)

AUTO = "auto"


@dataclass
class Route:
    model: str
    role: str
    reason: str


class Router:
    def __init__(self, runtime: Runtime, models: dict[str, str]):
        self.runtime = runtime
        self.models = {role: full_name(m) if runtime.provider == "ollama" else m for role, m in models.items()}

    @staticmethod
    def classify(text: str, has_image: bool = False) -> tuple[str, str]:
        if has_image:
            return "vision", "There is an image to look at"
        if CODE.search(text):
            return "code", "Asks for code"
        if REASON.search(text) or len(text) > 1200:
            return "reason", "Needs comparing or judging"
        return "chat", "General question"

    def using(self, model: str | None) -> "Router":
        """A router that gives the thinking and writing jobs to the model the user chose."""
        if not model or model == AUTO:
            return self
        return Router(self.runtime, {**self.models, "chat": model, "reason": model, "code": model})

    async def pick(self, role: str, reason: str = "", wanted: str | None = None) -> Route:
        """Use the model set for this role. If it is not installed, fall back to another that is."""
        installed = await self.runtime.installed()
        if wanted and wanted != AUTO:
            name = full_name(wanted) if self.runtime.provider == "ollama" else wanted
            if name not in installed:
                raise ApiError(404, f"The model {wanted} is not installed on this computer.")
            able = await self.runtime.abilities(name)
            if role == "vision" and "vision" not in able:
                raise ApiError(400, f"The model {name} cannot look at images. Choose Auto or a vision model.")
            if "completion" not in able:
                raise ApiError(400, f"The model {name} cannot hold a conversation. Choose another one.")
            return Route(name, role, "You chose this model")
        model = self.models[role]
        if model in installed:
            return Route(model, role, reason)
        # A text model cannot stand in for seeing or embedding, so those two never fall back.
        if role not in ("vision", "embed"):
            for other in ("reason", "chat", "code"):
                if self.models[other] in installed:
                    return Route(self.models[other], role, f"{reason}. {model} is not installed, so using this one")
        raise ApiError(503, f"The model {model} is not installed. Run: ollama pull {model}")

    async def describe(self) -> list[dict]:
        """Installed models people can choose, plus "auto". Search-only (embedding) models are left out."""
        listed = []
        for name in await self.runtime.installed():
            able = await self.runtime.abilities(name)
            if "completion" in able:
                can = ["chat", "documents"] + (["vision"] if "vision" in able else []) + (["agents"] if name == self.models["reason"] else [])
                listed.append({"id": name, "name": display_name(name), "capabilities": can, "ready": True})
        if listed:
            everything = [c for c in ("chat", "documents", "vision", "agents") if any(c in m["capabilities"] for m in listed)]
            listed.insert(0, {"id": AUTO, "name": "Auto (best model for each task)", "capabilities": everything, "ready": True})
        return listed


def display_name(model: str) -> str:
    """qwen2.5-coder:1.5b becomes Qwen2.5 Coder 1.5B"""
    name, _, size = model.rsplit("/", 1)[-1].partition(":")
    return " ".join([w[:1].upper() + w[1:] for w in name.split("-")] + ([size.upper()] if size and size != "latest" else []))
