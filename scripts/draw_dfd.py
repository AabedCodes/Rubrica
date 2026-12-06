#!/usr/bin/env python3
"""Draw the M2 data-flow diagrams as SVG (B7, report §1).

Usage: python scripts/draw_dfd.py [out_dir]   (default: docs/threat-model)

Writes dfd-l0.svg, dfd-l1.svg, dfd-l2.svg and dfd-pipeline.svg. The layout
follows the M1 diagrams: the same element IDs (processes 1-8, D1-D11,
F1-F40, TB-1 to TB-14), shapes and colours. Elements added in M2 (processes
9-14, 5.1, D12-D15, F41 onward, F2.14 onward) are listed in
docs/threat-model/changes.md.

Colour = who can edit the data going into this component: teal for our team
only, orange for enrolled users, red for anyone.

Standard library only. Every coordinate is written out by hand so a diff of
this file shows exactly what moved.
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

TEAM, USERS, ANYONE = "#13806f", "#c47a1c", "#d14b35"
GREY, INK, FILL, STORE = "#5b6272", "#1f2430", "#f1f2f5", "#e8ebf1"
FONT = "Lato, 'Segoe UI', Helvetica, Arial, sans-serif"


class Diagram:
    def __init__(self, width: int, height: int, title: str):
        self.w, self.h, self.title = width, height, title
        self.back: list[str] = []  # boundaries and contexts, drawn first
        self.mid: list[str] = []  # flows
        self.front: list[str] = []  # nodes, labels, markers

    # -- shapes ---------------------------------------------------------
    def _text(self, x, y, lines, size=24, color=INK, anchor="middle", italic=False, out=None):
        out = self.front if out is None else out
        style = ' font-style="italic"' if italic else ""
        lines = [lines] if isinstance(lines, str) else lines
        top = y - (len(lines) - 1) * size * 0.6
        for i, line in enumerate(lines):
            out.append(
                f'<text x="{x}" y="{top + i * size * 1.2:.0f}" font-size="{size}" fill="{color}" '
                f'text-anchor="{anchor}" dominant-baseline="middle"{style}>{escape(line)}</text>'
            )

    def node(self, kind, x, y, w, h, color, lines):
        if kind == "ext":
            self.front.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="white" '
                f'stroke="{color}" stroke-width="3"/>'
            )
        elif kind == "proc":
            r = min(w, h) / 2
            self.front.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{FILL}" '
                f'stroke="{color}" stroke-width="3.5"/>'
            )
        else:  # store: open-ended box, lines top and bottom
            self.front.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{STORE}"/>')
            for yy in (y, y + h):
                self.front.append(
                    f'<line x1="{x}" y1="{yy}" x2="{x + w}" y2="{yy}" '
                    f'stroke="{color}" stroke-width="3"/>'
                )
        self._text(x + w / 2, y + h / 2, lines)

    def context(self, x, y, w, h, label_pos="top", dx=4):
        self.back.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="none" '
            f'stroke="{ANYONE}" stroke-width="3" stroke-dasharray="14 9"/>'
        )
        ly = y - 16 if label_pos == "top" else y + h + 24
        self.back.append(
            f'<text x="{x + dx}" y="{ly}" font-size="19" font-weight="bold" fill="{ANYONE}" '
            f'letter-spacing="3">PRIVILEGED CONTEXT</text>'
        )

    def boundary(self, points, tb, at=0):
        """Dashed classical boundary; grey TB marker on point `at`."""
        path = " ".join(f"{x},{y}" for x, y in points)
        self.back.append(
            f'<polyline points="{path}" fill="none" stroke="{GREY}" stroke-width="3" '
            f'stroke-dasharray="12 9"/>'
        )
        self.marker(*points[at], tb, GREY)

    def marker(self, x, y, n, color=ANYONE):
        self.front.append(f'<circle cx="{x}" cy="{y}" r="17" fill="{color}"/>')
        self.front.append(
            f'<text x="{x}" y="{y + 1}" font-size="17" font-weight="bold" fill="white" '
            f'text-anchor="middle" dominant-baseline="middle">{n}</text>'
        )

    def flow(self, points, color, label=None, at=None, anchor="start", both=False, tb=None):
        """Orthogonal data flow. `label` sits at `at`; `tb` = (x, y, n) marker."""
        path = " ".join(f"{x},{y}" for x, y in points)
        key = color.lstrip("#")
        start = f' marker-start="url(#s{key})"' if both else ""
        self.mid.append(
            f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2.6" '
            f'marker-end="url(#a{key})"{start}/>'
        )
        if label:
            lx, ly = at
            self._text(lx, ly, label, size=21, color=color, anchor=anchor, italic=True)
        if tb:
            self.marker(*tb)

    def note(self, x, y, text):
        self._text(x, y, text, size=21, color=GREY, anchor="start", italic=True)

    # -- output ---------------------------------------------------------
    def legend(self, y, items=("ext", "proc", "store", "flow", "colours", "tb", "ctx", "n")):
        x = 60
        parts: list[str] = []

        def label(t, dx=14):
            nonlocal x
            self._text(x + dx, y, t, size=22, color=GREY, anchor="start", out=parts)
            x += dx + int(9.6 * len(t)) + 26

        for item in items:
            if item == "ext":
                parts.append(
                    f'<rect x="{x}" y="{y - 16}" width="48" height="32" '
                    f'fill="white" stroke="{INK}" stroke-width="2.5"/>'
                )
                x += 48
                label("External entity")
            elif item == "proc":
                parts.append(
                    f'<rect x="{x}" y="{y - 16}" width="48" height="32" rx="16" '
                    f'fill="{FILL}" stroke="{INK}" stroke-width="2.5"/>'
                )
                x += 48
                label("Process")
            elif item == "store":
                for yy in (y - 16, y + 16):
                    parts.append(
                        f'<line x1="{x}" y1="{yy}" x2="{x + 48}" y2="{yy}" '
                        f'stroke="{INK}" stroke-width="2.5"/>'
                    )
                x += 48
                label("Data store")
            elif item == "flow":
                parts.append(
                    f'<line x1="{x}" y1="{y}" x2="{x + 52}" y2="{y}" stroke="{INK}" '
                    f'stroke-width="2.5" marker-end="url(#a{INK[1:]})"/>'
                )
                x += 52
                label("Data flow (F#)")
            elif item == "colours":
                self._text(
                    x,
                    y,
                    "Colour = who can edit the data going into it:",
                    size=22,
                    color=GREY,
                    anchor="start",
                    out=parts,
                )
                x += 455
                for col, name in (
                    (TEAM, "our team only"),
                    (USERS, "enrolled users"),
                    (ANYONE, "anyone"),
                ):
                    parts.append(
                        f'<rect x="{x}" y="{y - 15}" width="36" height="30" rx="6" fill="{col}"/>'
                    )
                    x += 36
                    label(name)
            elif item == "tb":
                parts.append(
                    f'<line x1="{x}" y1="{y}" x2="{x + 48}" y2="{y}" stroke="{GREY}" '
                    f'stroke-width="3" stroke-dasharray="10 7"/>'
                )
                x += 48
                label("classical boundary")
            elif item == "ctx":
                parts.append(
                    f'<rect x="{x}" y="{y - 16}" width="48" height="32" rx="8" '
                    f'fill="none" stroke="{ANYONE}" stroke-width="2.5" '
                    f'stroke-dasharray="8 5"/>'
                )
                x += 48
                label("privileged context")
            elif item == "n":
                parts.append(f'<circle cx="{x + 16}" cy="{y}" r="16" fill="{GREY}"/>')
                self._text(x + 16, y + 1, "n", size=17, color="white", out=parts)
                x += 32
                label("TB-n in the catalogue")
        self.front.extend(parts)

    def svg(self) -> str:
        defs = []
        for col in (TEAM, USERS, ANYONE, GREY, INK):
            k = col[1:]
            defs.append(
                f'<marker id="a{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" '
                f'markerHeight="9" orient="auto">'
                f'<path d="M0,1 L9,5 L0,9 z" fill="{col}"/></marker>'
            )
            defs.append(
                f'<marker id="s{k}" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="9" '
                f'markerHeight="9" orient="auto">'
                f'<path d="M10,1 L1,5 L10,9 z" fill="{col}"/></marker>'
            )
        body = "\n".join(self.back + self.mid + self.front)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" font-family="{FONT}">\n'
            f"<title>{escape(self.title)}</title>\n"
            f'<rect width="100%" height="100%" fill="white"/>\n'
            f"<defs>{''.join(defs)}</defs>\n{body}\n</svg>\n"
        )


# ---------------------------------------------------------------------------
# Level 0: the system as one process.
# ---------------------------------------------------------------------------
def level0() -> Diagram:
    d = Diagram(2700, 1100, "Rubrica DFD Level 0 (M2)")
    d.node(
        "proc", 960, 400, 760, 170, TEAM, ["0  AI-centred learning", "management system (Rubrica)"]
    )
    d.node("ext", 80, 170, 300, 100, USERS, ["E1  Student", "(browser, React app)"])
    d.node("ext", 80, 560, 300, 100, ANYONE, ["E3  Blog commenter", "(student, optional)"])
    d.node("ext", 1190, 870, 300, 100, USERS, ["E2  Instructor", "(browser, React app)"])
    d.node("ext", 1060, 40, 300, 100, ANYONE, ["E4  Public web", "(optional)"])
    d.node("ext", 1440, 40, 300, 100, TEAM, ["8  LLM API", "(provider)"])
    d.node("ext", 2320, 170, 300, 100, ANYONE, ["E6  Browser view", "(replies, grades)"])
    d.node("ext", 2320, 560, 300, 100, ANYONE, ["E5  Mail catcher", "(Mailpit)"])

    d.boundary([(470, 120), (470, 720)], 1)
    d.boundary([(1060, 830), (1600, 830)], 2)
    d.boundary([(1020, 200), (1380, 200)], 10)
    d.boundary([(1400, 250), (1780, 250)], 9, at=1)
    d.boundary([(2200, 120), (2200, 720)], 11)

    d.flow(
        [(380, 200), (800, 200), (800, 440), (960, 440)],
        USERS,
        ["F1, F18 submission, question"],
        (500, 175),
    )
    d.flow([(960, 480), (740, 480), (740, 240), (380, 240)], USERS, ["F40 assignment"], (500, 270))
    d.flow(
        [(380, 610), (800, 610), (800, 530), (960, 530)], ANYONE, ["F2 blog comment"], (500, 585)
    )
    d.flow(
        [(1290, 870), (1290, 570)],
        USERS,
        ["F3, F22, F30 uploads,", "requests, approvals"],
        (1270, 690),
        anchor="end",
    )
    d.flow(
        [(1400, 570), (1400, 870)],
        ANYONE,
        ["F23, F31 replies,", "drafts, proposed grades"],
        (1420, 690),
    )
    d.flow([(1160, 400), (1160, 140)], ANYONE, "F12, F44 page request", (1140, 300), anchor="end")
    d.flow([(1260, 140), (1260, 400)], ANYONE, "F13 web page", (1280, 330))
    d.flow(
        [(1590, 400), (1590, 140)],
        TEAM,
        ["F36–F38, F45", "prompt / completion"],
        (1610, 330),
        both=True,
    )
    d.flow(
        [(1720, 440), (1900, 440), (1900, 220), (2320, 220)],
        ANYONE,
        ["F21, F35 reply,", "released grade, feedback"],
        (1930, 160),
    )
    d.flow(
        [(1720, 530), (1900, 530), (1900, 610), (2320, 610)],
        ANYONE,
        "F34 templated email",
        (1930, 585),
    )
    d.note(
        60,
        1000,
        "New in M2: the LLM provider is reached only through process 9 (llm-proxy), "
        "the public web only through 10 (web-proxy); browsers reach the system only "
        "through 11 (edge proxy). See Level 1.",
    )
    d.legend(1060, items=("ext", "proc", "flow", "colours", "tb", "n"))
    return d


# ---------------------------------------------------------------------------
# Level 1: the processes, stores and flows.
# ---------------------------------------------------------------------------
def level1() -> Diagram:
    d = Diagram(2700, 1580, "Rubrica DFD Level 1 (M2)")
    # privileged contexts
    d.context(1420, 200, 400, 260, dx=150)
    d.context(1880, 580, 400, 180)
    d.context(1400, 1210, 440, 170, label_pos="bottom")

    # boundaries
    d.boundary([(350, 50), (350, 1380)], 1)
    d.marker(350, 665, 2, GREY)
    d.boundary([(600, 420), (980, 420)], 14)
    d.boundary([(1830, 20), (1830, 175)], 10)
    d.boundary([(2280, 425), (2660, 425)], 9)
    d.boundary([(1400, 835), (2280, 835)], 8, at=1)
    d.boundary([(1400, 1030), (1850, 1030)], 8)
    d.boundary([(2320, 1030), (2320, 1390)], 11)

    # nodes
    d.node("ext", 60, 90, 240, 90, ANYONE, ["E3  Blog commenter", "(student, optional)"])
    d.node("ext", 60, 620, 240, 90, USERS, ["E2  Instructor", "(browser, React app)"])
    d.node("ext", 60, 1180, 240, 90, USERS, ["E1  Student", "(browser, React app)"])
    d.node("proc", 400, 60, 130, 1290, ANYONE, ["11", "Edge", "proxy"])
    d.node(
        "proc",
        620,
        70,
        320,
        130,
        USERS,
        ["1  Web app and API", "(audit view,", "manual-queue screen)"],
    )
    d.node("store", 740, 280, 240, 60, USERS, "D12  Job queue")
    d.node("proc", 620, 460, 320, 90, ANYONE, ["5  Ingestion", "(chunk, embed)"])
    d.node("proc", 620, 640, 200, 90, ANYONE, ["5.1  Parser", "(no network)"])
    d.node("store", 620, 820, 280, 70, USERS, "D3  Course material index")
    d.node("store", 620, 960, 280, 70, ANYONE, "D4  Blog index")
    d.node("store", 1040, 80, 300, 90, USERS, ["D2  Assignments,", "rubrics, keys"])
    d.node("store", 1040, 260, 300, 70, USERS, "D1  Submissions")
    d.node("store", 1040, 440, 300, 80, USERS, ["D11  Manual", "grading queue"])
    d.node("store", 1040, 1080, 300, 70, ANYONE, "D6  Audit log")
    d.node("proc", 1450, 240, 330, 100, TEAM, ["2  Grading agent", "(orchestrator, assembler)"])
    d.node("proc", 1460, 50, 280, 80, ANYONE, ["10  Web egress", "proxy (web-proxy)"])
    d.node("ext", 1920, 50, 260, 90, ANYONE, ["E4  Public web", "(optional)"])
    d.node("store", 1920, 250, 260, 80, ANYONE, ["D7  Web page", "snapshots"])
    d.node("ext", 2340, 280, 280, 90, TEAM, ["8  LLM API", "(provider)"])
    d.node("proc", 2320, 480, 320, 90, TEAM, ["9  LLM egress proxy", "(llm-proxy)"])
    d.node("proc", 1910, 620, 310, 100, TEAM, ["4  Instructor", "agent"])
    d.node("proc", 1420, 860, 400, 110, ANYONE, ["6  MCP server", "(gradebook and search)"])
    d.node("store", 1920, 880, 300, 90, ANYONE, ["D5  Grades, feedback,", "appeals"])
    d.node("proc", 1920, 1060, 300, 100, ANYONE, ["7  Release", "service"])
    d.node("proc", 1440, 1250, 340, 100, TEAM, ["3  Student chat", "agent"])
    d.node("ext", 2380, 1060, 260, 90, ANYONE, ["E5  Mail catcher", "(Mailpit)"])
    d.node("ext", 2380, 1250, 260, 90, ANYONE, ["E6  Browser view", "(replies, grades)"])

    # browsers <-> edge proxy
    d.flow([(300, 135), (400, 135)], ANYONE, None)
    d.flow([(300, 650), (400, 650)], USERS, None)
    d.flow([(400, 685), (300, 685)], ANYONE, None)
    d.flow([(300, 1210), (400, 1210)], USERS, None)
    d.flow([(400, 1245), (300, 1245)], USERS, None)
    d.note(60, 205, "F2 blog comment →")
    d.note(60, 595, "→ F3, F22, F30")
    d.note(60, 740, "← F23, F31, F39")
    d.note(60, 1155, "→ F1, F18;  ← F40")
    # edge proxy -> processes
    d.flow([(530, 110), (620, 110)], ANYONE, None)
    d.flow([(620, 165), (530, 165)], USERS, None)
    d.note(540, 30, "F1–F3 in, F39, F40 out (via 11)")
    d.flow(
        [(530, 760), (1950, 760), (1950, 720)],
        ANYONE,
        "F22 request / F23 reply",
        (1050, 742),
        both=True,
    )
    d.flow(
        [(530, 1170), (2050, 1170), (2050, 1160)],
        USERS,
        "F30 approval / F31 drafts",
        (700, 1192),
        both=True,
    )
    d.flow([(530, 1300), (1440, 1300)], USERS, "F18 question", (900, 1282), tb=(1400, 1300, 4))
    # web app, job queue, ingestion
    d.flow([(940, 125), (1040, 125)], USERS, None)
    d.flow([(1040, 150), (940, 150)], USERS, None)
    d.note(945, 40, "F5 → D2;  F39 ← D2")
    d.flow([(940, 180), (990, 180), (990, 295), (1040, 295)], USERS, "F4", (985, 250), anchor="end")
    d.flow([(860, 200), (860, 280)], USERS, "F41 job", (870, 240))
    d.flow([(700, 200), (700, 460)], ANYONE, "F6, F7 uploads", (710, 385), tb=(700, 420, 14))
    d.flow(
        [(960, 340), (960, 390), (1460, 390), (1460, 340)], USERS, "F42 grading job", (1100, 372)
    )
    d.flow([(900, 340), (900, 460)], USERS, "F43", (910, 440))
    d.flow([(680, 550), (680, 640)], ANYONE, "F46 file", (672, 600), anchor="end")
    d.flow([(780, 640), (780, 550)], ANYONE, "F47 text", (790, 600))
    d.flow([(870, 550), (870, 820)], USERS, "F8 course chunks", (880, 790))
    d.flow([(920, 550), (920, 995), (900, 995)], ANYONE, "F9 blog", (930, 930))
    # grading agent
    d.flow(
        [(1340, 110), (1400, 110), (1400, 265), (1450, 265)],
        USERS,
        ["F11 rubric,", "answer key"],
        (1410, 150),
    )
    d.flow([(1340, 300), (1450, 300)], USERS, "F10 submission", (1270, 345), tb=(1420, 300, 3))
    d.flow(
        [(1540, 340), (1540, 480), (1340, 480)],
        TEAM,
        ["F2.8, F2.15", "failed / leftover"],
        (1360, 520),
    )
    d.flow([(1530, 240), (1530, 130)], ANYONE, "F12", (1540, 160))
    d.flow([(1680, 130), (1680, 240)], ANYONE, "F13", (1695, 160), tb=(1680, 200, 6))
    d.flow([(1740, 75), (1920, 75)], ANYONE, "F44", (1760, 40))
    d.flow([(1920, 112), (1740, 112)], ANYONE, None)
    d.flow([(1780, 270), (1920, 270)], ANYONE, "F14 snapshot", (1840, 230))
    d.flow([(1920, 308), (1780, 308)], ANYONE, "F15 page text", (1840, 350), tb=(1820, 308, 6))
    d.flow(
        [(1750, 340), (1750, 520), (2320, 520)],
        TEAM,
        "F36 prompt / completion",
        (1980, 500),
        both=True,
    )
    d.flow([(2470, 480), (2470, 370)], TEAM, "F45", (2485, 452), both=True)
    d.flow([(2220, 650), (2420, 650), (2420, 570)], TEAM, "F38", (2300, 630), both=True)
    d.flow(
        [(1780, 1275), (2290, 1275), (2290, 550), (2320, 550)], TEAM, "F37", (2300, 700), both=True
    )
    # MCP server
    d.flow(
        [(1600, 340), (1600, 860)],
        ANYONE,
        ["F16 proposed", "grade, search"],
        (1590, 610),
        anchor="end",
    )
    d.flow(
        [(1690, 860), (1690, 340)],
        ANYONE,
        ["F17 course", "excerpts"],
        (1700, 610),
        tb=(1690, 460, 13),
    )
    d.flow([(1950, 720), (1950, 790), (1760, 790), (1760, 860)], USERS, None)
    d.flow([(1790, 860), (1790, 810), (2010, 810), (2010, 720)], ANYONE, None, tb=(2010, 760, 7))
    d.note(1940, 745, "F24")
    d.note(2020, 778, "F25 appeals (list_appeals)")
    d.flow(
        [(900, 855), (1300, 855), (1300, 915), (1420, 915)], USERS, "F26 course chunks", (1000, 838)
    )
    d.flow(
        [(900, 1015), (1350, 1015), (1350, 945), (1420, 945)],
        ANYONE,
        "F27 blog chunks",
        (1000, 998),
    )
    d.flow([(1820, 925), (1920, 925)], ANYONE, "F28", (1840, 900), both=True)
    d.flow([(1460, 970), (1460, 1100), (1340, 1100)], ANYONE, "F29 tool-call log", (1470, 1070))
    d.flow([(1920, 1130), (1340, 1130)], ANYONE, "F50 release audit", (1760, 1150))
    d.flow(
        [(1040, 1115), (560, 1115), (560, 230), (650, 230), (650, 200)],
        ANYONE,
        "F48 audit view",
        (590, 1095),
    )
    d.flow(
        [(1040, 495), (1015, 495), (1015, 215), (900, 215), (900, 200)], USERS, "F49", (1022, 420)
    )
    d.flow([(1560, 1250), (1560, 970)], USERS, "F19 appeal, search", (1550, 1150), anchor="end")
    d.flow(
        [(1660, 970), (1660, 1250)],
        ANYONE,
        ["F20 chunks,", "own feedback"],
        (1675, 1080),
        tb=(1660, 1210, 5),
    )
    # release
    d.flow([(2000, 970), (2000, 1060)], ANYONE, "F32", (1945, 1015))
    d.flow([(2100, 1060), (2100, 970)], ANYONE, "F33 status", (2110, 1015))
    d.flow([(2220, 1090), (2380, 1090)], ANYONE, "F34 email", (2228, 1112))
    d.flow([(2220, 1145), (2345, 1145), (2345, 1275), (2380, 1275)], ANYONE, "F35", (2355, 1210))
    d.flow([(1780, 1320), (2380, 1320)], ANYONE, "F21 reply", (2100, 1345))

    d.note(
        60,
        1450,
        "Optional features: the course blog (E3, D4) and checking cited web pages "
        "(E4, D7, 10, F12–F15, F44). M2 additions: 5.1, 9, 10, 11, D11 on this "
        "level, D12, F41–F50.",
    )
    d.legend(1520)
    return d


# ---------------------------------------------------------------------------
# Level 2: inside process 2, the grading agent.
# ---------------------------------------------------------------------------
def level2() -> Diagram:
    d = Diagram(2700, 1420, "Rubrica DFD Level 2, process 2 grading agent (M2)")
    d.context(740, 60, 800, 400)
    d.context(1020, 590, 640, 540)
    d.context(1920, 60, 640, 400)

    d.boundary([(600, 240), (600, 620)], 8, at=1)
    d.boundary([(940, 175), (1180, 175)], 9)
    d.boundary([(2330, 1060), (2640, 1060)], 10)
    d.boundary([(1060, 700), (1640, 700)], 9)

    d.node("proc", 60, 230, 380, 110, ANYONE, ["6  MCP server", "(gradebook and search)"])
    d.node("store", 60, 60, 300, 70, USERS, "D12  Job queue")
    d.node("proc", 800, 230, 320, 110, TEAM, ["2.1  Orchestrator", "(tool loop, harness)"])
    d.node("store", 1250, 90, 260, 80, TEAM, ["D8  Orchestrator", "context window"])
    d.node("proc", 960, 80, 200, 70, TEAM, "9  llm-proxy")
    d.node("proc", 620, 700, 300, 110, USERS, ["2.2  Context", "assembler (code)"])
    d.node("store", 60, 700, 300, 70, USERS, "D1  Submissions")
    d.node("store", 60, 850, 300, 90, USERS, ["D2  Assignments,", "rubrics, keys"])
    d.node("proc", 1180, 600, 240, 70, TEAM, "9  llm-proxy")
    d.node("proc", 1190, 790, 300, 110, TEAM, ["2.3  Quarantined", "grader (no tools)"])
    d.node("store", 1190, 1000, 300, 80, USERS, ["D9  Grader", "context window"])
    d.node("proc", 1780, 790, 300, 110, USERS, ["2.4  Output", "validator (code)"])
    d.node("store", 1780, 1020, 300, 70, USERS, "D11  Manual grading queue")
    d.node("proc", 2230, 790, 320, 110, ANYONE, ["2.5  Sandboxed", "fetcher (code)"])
    d.node("proc", 2330, 1130, 240, 70, ANYONE, "10  web-proxy")
    d.node("ext", 2310, 1270, 280, 90, ANYONE, ["E4  Public web", "(optional)"])
    d.node("store", 2300, 560, 260, 80, ANYONE, ["D7  Web page", "snapshots"])
    d.node("proc", 1960, 230, 320, 110, TEAM, ["2.6  Evidence checker", "(no tools)"])
    d.node("proc", 2050, 80, 200, 70, TEAM, "9  llm-proxy")
    d.node("store", 2330, 230, 210, 90, ANYONE, ["D10  Checker", "context"])

    # MCP and job queue
    d.flow(
        [(440, 300), (800, 300)], ANYONE, ["F16 proposed grade", "(result IDs only)"], (610, 340)
    )
    d.flow([(800, 260), (440, 260)], TEAM, None)
    d.note(450, 222, "F2.16 tool results")
    d.flow(
        [(360, 95), (850, 95), (850, 230)], USERS, "F42 grading job", (400, 75), tb=(850, 60, 13)
    )
    # LLM
    d.flow([(1060, 230), (1060, 150)], TEAM, "F36", (1075, 200), both=True)
    d.flow([(1120, 260), (1200, 260), (1200, 125), (1250, 125)], TEAM, None)
    d.flow([(1250, 150), (1220, 150), (1220, 290), (1120, 290)], TEAM, None)
    d.note(1140, 210, "F2.1, F2.2")
    # assembler (C35: searches D3 through 6 itself)
    d.flow(
        [(880, 340), (880, 700)],
        TEAM,
        ["F2.3 grade_submission", "(submission ID only)"],
        (870, 400),
        anchor="end",
    )
    d.flow([(360, 735), (620, 735)], USERS, "F10 submission", (390, 715))
    d.flow([(360, 895), (680, 895), (680, 810)], USERS, "F11 rubric, answer key", (390, 875))
    d.flow(
        [(660, 700), (660, 520), (300, 520), (300, 340)],
        USERS,
        "F2.14 search query (C35)",
        (310, 545),
    )
    d.flow(
        [(380, 340), (380, 470), (760, 470), (760, 700)], ANYONE, "F17 course excerpts", (390, 450)
    )
    d.flow(
        [(800, 810), (800, 1040), (1190, 1040)],
        USERS,
        ["F2.4 rubric, key,", "submission"],
        (815, 960),
        tb=(1020, 1040, 3),
    )
    d.flow([(1340, 1000), (1340, 900)], USERS, "F2.5 prompt", (1355, 950))
    d.flow([(1300, 790), (1300, 670)], TEAM, "F36", (1315, 740), both=True)
    d.flow([(1490, 845), (1780, 845)], USERS, ["F2.6 raw scores,", "feedback"], (1560, 800))
    d.flow([(1930, 900), (1930, 1020)], USERS, "F2.8 failed output (2nd try)", (1945, 960))
    d.flow(
        [(1930, 790), (1930, 540), (1000, 540), (1000, 340)],
        USERS,
        "F2.7 checked scores, feedback ID",
        (1250, 520),
        tb=(1540, 540, 13),
    )
    d.flow(
        [(1100, 340), (1100, 560), (1700, 560), (1700, 1100), (1830, 1100), (1830, 1090)],
        TEAM,
        None,
    )
    d.note(1710, 1140, "F2.15 leftovers queued by the harness")
    # fetcher and checker
    d.flow([(2080, 845), (2230, 845)], USERS, ["F2.9 cited", "links, claims"], (2095, 800))
    d.flow([(2350, 900), (2350, 1130)], ANYONE, "F12", (2340, 1000), anchor="end")
    d.flow([(2470, 1130), (2470, 900)], ANYONE, "F13", (2485, 1000), tb=(2470, 1060, 6))
    d.flow([(2420, 1200), (2420, 1270)], ANYONE, "F44", (2435, 1235), both=True)
    d.flow([(2430, 790), (2430, 640)], ANYONE, "F14", (2445, 715))
    d.flow(
        [(2400, 560), (2400, 400), (2200, 400), (2200, 340)],
        ANYONE,
        "F15 page text",
        (2210, 380),
        tb=(2400, 460, 6),
    )
    d.flow(
        [(2280, 790), (2280, 600), (2080, 600), (2080, 340)],
        USERS,
        ["F2.10 claim,", "snapshot ID"],
        (2090, 640),
        tb=(2080, 460, 6),
    )
    d.flow([(2150, 230), (2150, 150)], TEAM, "F36", (2165, 200), both=True)
    d.flow([(2280, 260), (2330, 260)], ANYONE, None)
    d.flow([(2330, 300), (2280, 300)], ANYONE, None)
    d.note(2300, 355, "F2.11, F2.12")
    d.flow([(1960, 300), (1120, 300)], USERS, "F2.13 verdict", (1700, 282), tb=(1540, 300, 13))

    d.note(
        60,
        1300,
        "M2 changes: course search moved from 2.1 to 2.2 (C35, F2.14, F17); 2.1 asks "
        "2.2 for a grade by submission ID only; the harness, not the model, queues "
        "leftovers (F2.15);",
    )
    d.note(
        60,
        1335,
        "every model call goes through 9 llm-proxy (TB-9); the fetcher reaches E4 "
        "only through 10 web-proxy. 2.5, 2.6, D7, D10 and E4 are optional.",
    )
    d.legend(1390)
    return d


# ---------------------------------------------------------------------------
# Build pipeline (TB-12), promised in M1.
# ---------------------------------------------------------------------------
def pipeline() -> Diagram:
    d = Diagram(2700, 1050, "Rubrica build pipeline, TB-12 (M2)")
    d.boundary([(80, 640), (2620, 640)], 12)

    d.node("ext", 60, 80, 280, 100, TEAM, ["E7  Developer", "(team member)"])
    d.node(
        "proc",
        520,
        70,
        340,
        120,
        ANYONE,
        ["12  Coding assistant", "(CLAUDE.md, .claude/", "deny and ask rules)"],
    )
    d.node("store", 1060, 80, 360, 100, USERS, ["D13  Repository", "(branch, PR, issues)"])
    d.node(
        "proc",
        1060,
        320,
        360,
        120,
        USERS,
        ["13  CI (GitHub Actions)", "pins, admission,", "gitleaks, tests, T-nn"],
    )
    d.node("proc", 1620, 70, 340, 120, TEAM, ["14  Review gate", "(CODEOWNERS,", "1 approval)"])
    d.node("store", 2160, 80, 360, 100, TEAM, ["D14  main branch", "+ lockfiles"])
    d.node("proc", 2160, 330, 360, 110, TEAM, ["15  Build and deploy", "(compose, digests)"])
    d.node("store", 2160, 520, 360, 80, TEAM, "D15  Running images")
    d.node("ext", 340, 720, 340, 100, ANYONE, ["E8  Package registries", "(PyPI, npm)"])
    d.node("ext", 900, 720, 380, 100, ANYONE, ["E9  Action and image", "registries"])
    d.node("ext", 1500, 720, 340, 100, ANYONE, ["E10  Model hub", "(embedding weights)"])
    d.node("ext", 2060, 720, 400, 100, ANYONE, ["E11  Outside contributors", "(issues, PR text)"])

    d.flow([(340, 130), (520, 130)], TEAM, "F51 task", (370, 110))
    d.flow([(860, 110), (1060, 110)], ANYONE, "F52 proposed change", (880, 90))
    d.flow([(1060, 160), (860, 160)], ANYONE, ["F53 repo text", "(README, issues)"], (880, 200))
    d.flow([(200, 180), (200, 260), (1100, 260), (1100, 180)], TEAM, "F54 commits", (230, 240))
    d.flow([(1240, 180), (1240, 320)], USERS, "F55 PR head", (1255, 250))
    d.flow([(1420, 380), (1790, 380), (1790, 190)], TEAM, "F58 check results", (1490, 360))
    d.flow([(1420, 130), (1620, 130)], USERS, "F59 diff", (1460, 110))
    d.flow([(1960, 130), (2160, 130)], TEAM, "F60 merge", (1990, 110))
    d.flow([(2340, 180), (2340, 330)], TEAM, "F61 build", (2355, 255))
    d.flow([(2340, 440), (2340, 520)], TEAM, "F62", (2355, 480))
    d.flow(
        [(510, 720), (510, 600), (1100, 600), (1100, 440)],
        ANYONE,
        ["F56 packages", "(hash-locked, admitted)"],
        (520, 560),
        tb=(510, 640, 12),
    )
    d.flow(
        [(1090, 720), (1090, 660), (1200, 660), (1200, 440)],
        ANYONE,
        ["F57 actions, images", "(SHA, digest pins)"],
        (1215, 540),
    )
    d.flow(
        [(1670, 720), (1670, 400), (2160, 400)],
        ANYONE,
        ["F63 weights", "(checksum, C15)"],
        (1685, 560),
        tb=(1670, 640, 12),
    )
    d.flow(
        [(2260, 720), (2260, 660), (1410, 660), (1410, 180)],
        ANYONE,
        ["F64 issue and", "PR text"],
        (1425, 540),
    )
    d.note(
        60,
        900,
        "Threats on this diagram: T-15, T-16, T-17, T-18, T-36 (M1); T-38 to T-42 (M2). "
        "The coding assistant (12) is red because anyone who can write an issue or PR "
        "text can put words in front of it (F53, F64).",
    )
    d.note(
        60,
        935,
        "Gates: admission_check.py (C14), check_pins.py (C16), check_models.py (C15), "
        "gitleaks, the T-nn suite and the C17 tool snapshot run in 13; nothing reaches "
        "D14 without 14.",
    )
    d.legend(1000, items=("ext", "proc", "store", "flow", "colours", "tb", "n"))
    return d


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    out = Path(argv[0]) if argv else Path(__file__).resolve().parents[1] / "docs" / "threat-model"
    out.mkdir(parents=True, exist_ok=True)
    for name, build in (
        ("dfd-l0", level0),
        ("dfd-l1", level1),
        ("dfd-l2", level2),
        ("dfd-pipeline", pipeline),
    ):
        # LF on every OS, so regenerating on Windows leaves no diff.
        (out / f"{name}.svg").write_text(build().svg(), encoding="utf-8", newline="\n")
        print(f"wrote {out / f'{name}.svg'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
