"""Read-only access to the Prototype Project Kit, and filling its task starters."""
from __future__ import annotations

import re
from pathlib import Path

from ..config import workspace_root

STARTERS = {
    "Input Manager": ("09_Input_Manager_Prompt_v1.1.md", "09_Input_Manager_Task_Starter_v1.1.txt"),
    "Transcript Intelligence": ("10_Transcript_Intelligence_Prompt_v1.1.md", "10_Transcript_Intelligence_Task_Starter_v1.1.txt"),
    "Content Intelligence": ("11_Content_Intelligence_Prompt_v1.1.md", "11_Content_Intelligence_Task_Starter_v1.1.txt"),
    "Reel Intelligence": ("12_Reel_Intelligence_Prompt_v1.1.md", "12_Reel_Intelligence_Task_Starter_v1.1.txt"),
    "Carousel Intelligence": ("13_Carousel_Intelligence_Prompt_v1.2.md", "13_Carousel_Intelligence_Task_Starter_v1.2.txt"),
    "Compilation Intelligence": ("14_Compilation_Intelligence_Prompt_v1.1.md", "14_Compilation_Intelligence_Task_Starter_v1.1.txt"),
    "Distribution Intelligence": ("15_Distribution_Intelligence_Prompt_v1.1.md", "15_Distribution_Intelligence_Task_Starter_v1.1.txt"),
    "Production Engine": ("16_Production_Engine_Prompt_v1.1.md", "16_Production_Engine_Task_Starter_v1.1.txt"),
    "Quality Control": ("Q_Quality_Control_Prompt_Doc07_v1.1.md", "Q_Quality_Control_Task_Starter_v1.0.txt"),
    "Verification Function": ("V_Verification_Function_Prompt_Doc07_v1.1.md", "V_Verification_Function_Task_Starter_v1.0.txt"),
}


def kit_dir() -> Path:
    return workspace_root() / "Prototype Project Kit"


def prompt_path(component: str) -> Path:
    return kit_dir() / "03 Component Prompts and Starters" / STARTERS[component][0]


def starter_path(component: str) -> Path:
    return kit_dir() / "03 Component Prompts and Starters" / STARTERS[component][1]


def project_instructions() -> Path:
    return next((kit_dir() / "01 Project Instructions").glob("*.md"))


def project_knowledge() -> list[Path]:
    return sorted((kit_dir() / "02 Project Knowledge").glob("*.md"))


# A label is a line at the left margin in capitals ending with a colon, e.g. "TASK ID:" or "SPK:".
LABEL = re.compile(r"^([A-Z][A-Z0-9 &/_\-—,.'’]*(?:\s*\([^)]*\))?[A-Z0-9 &/_\-—,.'’]*):\s*$")
PLACEHOLDER = re.compile(r"\[[A-Za-z][^\]\n]{2,}\]")


def fill(template: str, values: dict[str, str]) -> tuple[str, list[str]]:
    """Replace the body under each label named in values; keep everything else verbatim.

    Returns the filled text and the labels whose body still holds a [placeholder]."""
    lines = template.splitlines()
    out: list[str] = []
    unfilled: list[str] = []
    i = 0
    while i < len(lines):
        m = LABEL.match(lines[i])
        if not m:
            out.append(lines[i]); i += 1
            continue
        label = m.group(1)
        j = i + 1
        while j < len(lines) and not LABEL.match(lines[j]):
            j += 1
        body = lines[i + 1:j]
        if label in values:
            out.append(lines[i])
            out.extend(str(values[label]).rstrip("\n").splitlines())
            out.append("")
        else:
            out.append(lines[i]); out.extend(body)
            if label != "EXPECTED OUTPUT" and any(PLACEHOLDER.search(b) for b in body):
                unfilled.append(label)
        i = j
    return "\n".join(out).rstrip() + "\n", unfilled


def labels(template: str) -> list[str]:
    return [m.group(1) for l in template.splitlines() if (m := LABEL.match(l))]
