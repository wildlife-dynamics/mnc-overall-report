"""Build the overall report's spec.yaml and layout.json from the five MNC reports.

The overall report is the five MNC workflows on one dashboard, plus the Word report that
fills Mara North's template from their outputs. Rather than keep a second copy of every
step by hand, this script reads the five specs and joins them:

- A step that is the same in several reports (the form, the map layers, the time zone)
  is kept once.
- A step whose id is used by several reports for different things (each report's
  `get_events_data`, say) is renamed with the report's prefix (`wl_get_events_data`),
  and so are the references to it.
- The chart period is one setting for the whole report: patrol effort's events cover
  every event type, so its time span drives Auto, and logistics uses the same period.
- Each report's dashboard step is dropped; its widgets and files go on the one
  dashboard, in the order of the Word template.
- The Word report step gets every file the five reports save.

Run it from the repository root after changing any of the five reports, then compile:

    python dev/build_spec.py                # reads ../mnc-*/spec.yaml
    python dev/build_spec.py --workflows-dir /path/to/workflows
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Prefix, folder, title: in the order of the Word template.
SECTIONS = [
    ("wx", "mnc-weather-report", "Weather"),
    ("pe", "mnc-patrol-effort", "Patrol effort"),
    ("ls", "mnc-livestock-report", "Livestock monitoring"),
    ("wl", "mnc-wildlife-report", "Wildlife monitoring"),
    ("lg", "mnc-logistics-report", "Logistics"),
]

# Steps that differ only in wording or a skip rule that changes nothing: these reports'
# copy is kept for all.
SAME_STEP = {"groupers": "lg", "local_timezone": "lg"}

# One chart period for the report, from patrol effort's events (all event types).
SHARED_FROM = {
    "events_time_range": "pe",
    "time_frequency": "pe",
    "tick_frequency": "pe",
}
SHARED_NAMES = {"events_time_range": "Time span of the events"}

REF = re.compile(r"workflow\.([A-Za-z0-9_]+)\.return")
MAX_ID = 32

# The catalog entry: written as is at the top of the spec.
METADATA = """metadata:
  name: MNC Overall Report
  description: >-
    The five MNC reports in one run for Mara North Conservancy's EarthRanger: weather, patrol
    effort, livestock monitoring, wildlife monitoring and logistics on one dashboard, and filled
    into Mara North's Word report template. Every table is offered as a CSV, every map and chart
    as a PNG, and the report as a Word document.
  maintainers:
    - name: Tevin Temu
      email: tevin@wildlifedynamics.com
      role: owner
  outputs:
    - name: Dashboard
      type: map
      description: >-
        57 widgets in the Word template's order: 8 weather, 10 patrol effort, 8 livestock
        monitoring, 23 wildlife monitoring and 8 logistics. They are the five reports' own maps,
        charts and tables, so the figures match theirs for the same time range.
      indicators:
        - name: Conservancy operations
    - name: Word report
      type: file
      description: >-
        Mara North's report template filled from the run: its tables from the CSVs, its maps and
        charts from the PNGs, and its totals from the same tables. Saved as
        mnc_overall_report.docx, first in the Files section.
      indicators:
        - name: Conservancy operations
    - name: Files
      type: file
      description: >-
        Every table as a CSV and every map and chart as a PNG, listed in the dashboard's Files
        section after the Word report.
      indicators:
        - name: Conservancy operations
  license: BSD-3-Clause
  repository: https://github.com/wildlife-dynamics/mnc-overall-report
  documentation: https://wildlife-dynamics.github.io/mnc-overall-report/
  readme: README.md
  keywords: [report, word, weather, patrol, livestock, wildlife, logistics, mara-north, earthranger]
  thumbnail: resources/thumbnail.png
  preview_images:
    - resources/preview-word-report.png
"""


@dataclass
class Step:
    section: str
    id: str
    task: str
    comments: list[str]
    text: str  # the step itself, from "  - name:" to its last line

    def refs(self) -> set[str]:
        return set(REF.findall(self.text))


@dataclass
class Section:
    key: str
    folder: str
    title: str
    text: str
    steps: list[Step] = field(default_factory=list)
    layout: list[dict] = field(default_factory=list)


def parse_steps(key: str, spec: str) -> list[Step]:
    body = spec.split("\nworkflow:\n", 1)[1]
    steps: list[Step] = []
    pending: list[str] = []
    lines: list[str] | None = None

    def close() -> None:
        if lines is None:
            return
        text = "\n".join(lines).rstrip()
        steps.append(
            Step(
                section=key,
                id=re.search(r"^    id: (\S+)", text, re.M).group(1),
                task=re.search(r"^    task: (\S+)", text, re.M).group(1),
                comments=pending_for_step,
                text=text,
            )
        )

    pending_for_step: list[str] = []
    for line in body.split("\n"):
        if line.startswith("  - name:"):
            close()
            pending_for_step, pending = pending, []
            lines = [line]
        elif line.startswith("  #"):
            # A comment at step level belongs to the step after it.
            pending.append(line)
        elif lines is not None:
            lines.append(line)
    close()
    return steps


def top_block(spec: str, key: str) -> str:
    """A top-level block (`rjsf-overrides:` ...) up to the next top-level key."""
    m = re.search(rf"^{re.escape(key)}:\n(.*?)(?=^\S)", spec, re.M | re.S)
    return m.group(0).rstrip() if m else ""


def load(workflows: Path) -> list[Section]:
    sections = []
    for key, folder, title in SECTIONS:
        text = (workflows / folder / "spec.yaml").read_text()
        s = Section(key, folder, title, text, parse_steps(key, text))
        s.layout = json.loads((workflows / folder / "layout.json").read_text())
        sections.append(s)
    return sections


def rename_text(text: str, names: dict[str, str]) -> str:
    text = re.sub(
        r"^(    id: )(\S+)",
        lambda m: m.group(1) + names.get(m.group(2), m.group(2)),
        text,
        flags=re.M,
    )
    return REF.sub(
        lambda m: f"workflow.{names.get(m.group(1), m.group(1))}.return", text
    )


def plan_names(sections: list[Section]) -> dict[str, dict[str, str]]:
    """Each report's id -> the id in the overall spec."""
    by_id: dict[str, dict[str, Step]] = defaultdict(dict)
    for s in sections:
        for step in s.steps:
            if step.task != "gather_dashboard":
                by_id[step.id][s.key] = step
    names = {s.key: {} for s in sections}
    fixed = set(SAME_STEP) | set(SHARED_FROM)
    while True:
        changed = False
        for sid, copies in by_id.items():
            if len(copies) < 2 or sid in fixed:
                continue
            # Compare the copies as they will read once their references are renamed.
            texts = {k: rename_text(step.text, names[k]) for k, step in copies.items()}
            if len(set(texts.values())) > 1:
                for k in copies:
                    if names[k].get(sid) != f"{k}_{sid}":
                        names[k][sid] = f"{k}_{sid}"
                        changed = True
        if not changed:
            break
    too_long = [n for m in names.values() for n in m.values() if len(n) > MAX_ID]
    if too_long:
        raise SystemExit(f"ids over {MAX_ID} characters: {too_long}")
    return names


def files_of(step: Step) -> list[str]:
    """The refs a create_files_single_view step offers."""
    part = step.text.split("    partial:\n", 1)[1]
    return sorted(set(REF.findall(part)), key=part.index)


def list_refs(dashboard: Step, key: str) -> list[str]:
    m = re.search(
        rf"^      {key}:\n((?:        - .*\n?)+)", dashboard.text + "\n", re.M
    )
    return REF.findall(m.group(1)) if m else []


def refs_yaml(ids: list[str], indent: int = 8) -> str:
    pad = " " * indent
    return "\n".join(f"{pad}- ${{{{ workflow.{i}.return }}}}" for i in ids)


def build(workflows: Path) -> tuple[str, list[dict]]:
    sections = load(workflows)
    names = plan_names(sections)

    emitted: set[str] = set()
    body: list[str] = []
    widgets: list[str] = []
    files: list[str] = []
    saved: list[str] = []  # what each file step offers, for the Word report
    layout: list[dict] = []
    y0 = 0

    keep = {
        sid: next(st for s in sections if s.key == k for st in s.steps if st.id == sid)
        for sid, k in SAME_STEP.items()
    }

    for s in sections:
        rn = names[s.key]
        dashboard = next(st for st in s.steps if st.task == "gather_dashboard")
        body.append(
            f"  # ==================== {s.title} ({s.folder}) ===================="
        )
        for step in s.steps:
            if step is dashboard:
                continue
            if step.id in SAME_STEP:
                # Placed where it first appears, in the wording of the report it is kept from.
                step = keep[step.id]
            if step.id in SHARED_FROM and SHARED_FROM[step.id] != s.key:
                continue
            new_id = rn.get(step.id, step.id)
            if new_id in emitted:
                continue
            text = rename_text(step.text, rn)
            if step.id in SHARED_NAMES:
                text = re.sub(
                    r"^  - name: .*",
                    f"  - name: {SHARED_NAMES[step.id]}",
                    text,
                    count=1,
                    flags=re.M,
                )
            if step.task == "create_files_single_view":
                saved.extend(files_of(Step(s.key, new_id, step.task, [], text)))
            body.extend(step.comments)
            body.append(text)
            body.append("")
            emitted.add(new_id)

        offset = len(widgets)
        own = list_refs(dashboard, "widgets")
        if sorted(int(e["i"]) for e in s.layout) != list(range(len(own))):
            raise SystemExit(
                f"{s.folder}/layout.json does not match its {len(own)} widgets"
            )
        widgets.extend(rn.get(w, w) for w in own)
        files.extend(rn.get(f, f) for f in list_refs(dashboard, "files"))
        for e in s.layout:
            n = int(e["i"]) + offset
            layout.append({**e, "i": str(n), "widget_id": n, "y": e["y"] + y0})
        y0 = max(e["y"] + e["h"] for e in layout)

    missing = {r for st in body for r in REF.findall(st)} - emitted
    if missing:
        raise SystemExit(
            f"references to steps that are not in the spec: {sorted(missing)}"
        )
    layout.sort(key=lambda e: (e["y"], e["x"]))

    word = f"""  # ==================== Word report ====================
  # Mara North's own template ships with ext-mnc, as given (fonts included). The report task
  # fills it from the files above: tables from the CSVs, maps and charts from the PNGs. A
  # section with no data leaves its tables empty and its pictures out.
  - name: Report template
    id: report_template_file
    task: load_mnc_file
    partial:
      filename: mara_north_event_template.docx

  - name: MNC overall report (Word)
    id: mnc_word_report
    task: generate_mnc_report
    skipif:
      conditions:
        - never
    partial:
      template_path: ${{{{ workflow.report_template_file.return }}}}
      files:
{refs_yaml(saved)}
      root_path: ${{{{ env.ECOSCOPE_WORKFLOWS_RESULTS }}}}
      time_range: ${{{{ workflow.time_range.return }}}}
      filename: mnc_overall_report.docx

  - name: MNC overall report file
    id: word_report_file
    task: create_files_single_view
    skipif:
      conditions:
        - never
    partial:
      files: ${{{{ workflow.mnc_word_report.return }}}}

  - name: MNC overall report dashboard
    id: mnc_overall_report_dashboard
    task: gather_dashboard
    skipif:
      conditions:
        - never
    partial:
      details: ${{{{ workflow.workflow_details.return }}}}
      widgets:
{refs_yaml(widgets)}
      time_range: ${{{{ workflow.time_range.return }}}}
      groupers: ${{{{ workflow.groupers.return }}}}
      files:
{refs_yaml(["word_report_file", *files])}
"""

    pe = next(s for s in sections if s.key == "pe")
    overrides = top_block(pe.text, "rjsf-overrides")
    for s in sections:
        own = top_block(s.text, "rjsf-overrides")
        extra = [ln for ln in own.splitlines() if ln.strip() and ln not in overrides]
        if extra:
            raise SystemExit(
                f"{s.folder} has form overrides the patrol effort ones lack: {extra}"
            )

    header = f"""# GENERATED by dev/build_spec.py from the five MNC reports: weather, patrol effort, livestock,
# wildlife and logistics. Change those, then run `python dev/build_spec.py`; edits made here are
# lost on the next build.
id: mara_north_event_report

{METADATA}
requirements:
  - name: ecoscope-platform
    version: ==2.52.0
    channel: https://repo.prefix.dev/ecoscope-workflows/

  - name: ecoscope-workflows-ext-custom
    version: "0.4.2.*"
    channel: https://repo.prefix.dev/ecoscope-workflows-custom/

  # The Mara North map layers, the Word template and the report task ship with ext-mnc, with the
  # patrol details, herd-size cluster map and bands.
  # LOCAL BUILD until ext-mnc 2.0.0 is released: switch the channel to
  # https://repo.prefix.dev/ecoscope-workflows-custom/ then.
  - name: ecoscope-workflows-ext-mnc
    version: "2.0.0.*"
    channel: file:///tmp/ecoscope-workflows-custom/release/artifacts/

  # ext-custom needs pydeck 0.9.2, which only conda-forge has; listing it here is what lets the
  # solver take it from conda-forge.
  - name: pydeck
    version: ==0.9.2
    channel: conda-forge

{overrides}

task-instance-defaults:
  skipif:
    conditions:
      - any_is_empty_df
      - any_dependency_skipped

workflow:
"""
    return header + "\n".join(body) + "\n" + word, layout


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--workflows-dir", type=Path, default=REPO.parent)
    ap.add_argument("--out", type=Path, default=REPO)
    args = ap.parse_args()
    spec, layout = build(args.workflows_dir)
    (args.out / "spec.yaml").write_text(spec)
    (args.out / "layout.json").write_text(json.dumps(layout, indent=2) + "\n")
    n_steps = spec.count("\n  - name:")
    print(f"spec.yaml: {n_steps} steps, {len(layout)} widgets; layout.json written")


if __name__ == "__main__":
    main()
