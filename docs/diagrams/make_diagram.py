"""Build docs/diagrams/three-loops.svg with official AWS Architecture Icons.

Usage: python make_diagram.py <path to the unzipped AWS Icon-package directory>
Download the package from https://aws.amazon.com/architecture/icons/
"""
import base64
import sys
from pathlib import Path

ICONS = Path(sys.argv[1])
OUT = Path(__file__).parent


def icon(rel_glob: str) -> str:
    path = next(ICONS.glob(f"**/{rel_glob}"))
    return "data:image/svg+xml;base64," + base64.b64encode(path.read_bytes()).decode()


NAVY = "#232F3E"
C1, C2, C3 = "#1B7F3B", "#C7511F", "#8C4FFF"  # loop colours

parts: list[str] = []


def add(s: str) -> None:
    parts.append(s)


def text(x, y, s, size=13, weight="normal", fill=NAVY, anchor="middle"):
    add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{s}</text>')


def img(x, y, size, href):
    add(f'<image x="{x}" y="{y}" width="{size}" height="{size}" href="{href}"/>')


def node(x, y, glob, label, sub=""):
    img(x, y, 56, icon(glob))
    text(x + 28, y + 76, label, 13, "bold")
    if sub:
        text(x + 28, y + 92, sub, 11, fill="#545B64")


def arrow(points, colour, dashed=False, marker="a"):
    pts = " ".join(f"{x},{y}" for x, y in points)
    dash = ' stroke-dasharray="7 5"' if dashed else ""
    add(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2.4"{dash} marker-end="url(#{marker})"/>')


def label(x, y, s, colour, size=12, weight="normal", anchor="middle"):
    w = int(len(s) * size * 0.55) + 10
    x0 = x - w / 2 if anchor == "middle" else x - 5
    add(f'<rect x="{x0}" y="{y - size - 1}" width="{w}" height="{size + 7}" fill="#fff" fill-opacity="0.92"/>')
    text(x, y, s, size, weight, colour, anchor)


def badge(x, y, n, colour):
    add(f'<circle cx="{x}" cy="{y}" r="13" fill="{colour}"/>')
    text(x, y + 5, str(n), 14, "bold", "#fff")


W, H = 1700, 940
add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">')
add("<defs>")
for mid, col in (("a1", C1), ("a2", C2), ("a3", C3), ("a0", NAVY)):
    add(f'<marker id="{mid}" viewBox="0 0 10 10" markerWidth="10" markerHeight="10" markerUnits="userSpaceOnUse" refX="8" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{col}"/></marker>')
add("</defs>")
add(f'<rect width="{W}" height="{H}" fill="#fff"/>')
text(30, 34, "Evaluating an enterprise agent on AWS: three loops, one set of spans", 20, "bold", anchor="start")

# ---- your side
add('<rect x="30" y="70" width="400" height="800" fill="none" stroke="#7D8998" stroke-width="1.5" stroke-dasharray="6 4"/>')
text(50, 95, "Your side", 14, "bold", "#545B64", "start")
node(70, 130, "Res_Users_48_Light.svg", "Developer", "edits prompt, tools")
add(f'<rect x="215" y="330" width="190" height="150" rx="6" fill="#F2F3F3" stroke="{NAVY}" stroke-width="1.5"/>')
text(310, 360, "Agent (Python)", 14, "bold")
text(310, 382, "Bedrock Converse loop", 11, fill="#545B64")
text(310, 400, "4 tools, OpenTelemetry spans", 11, fill="#545B64")
text(310, 428, "usecases/refund_desk", 11, "bold")
text(310, 446, "usecases/claims_intake", 11, "bold")
add(f'<rect x="60" y="640" width="190" height="90" rx="6" fill="#F2F3F3" stroke="{NAVY}" stroke-width="1.5"/>')
text(155, 672, "GitHub Actions", 14, "bold")
text(155, 692, "pull request check", 11, fill="#545B64")
text(155, 710, "agent-evals gate", 11, "bold")

# ---- AWS cloud + region
add(f'<rect x="520" y="70" width="1150" height="800" fill="none" stroke="{NAVY}" stroke-width="1.5"/>')
img(520, 70, 32, icon("AWS-Cloud_32.svg"))
add('<rect x="545" y="120" width="1100" height="725" fill="none" stroke="#00A4A6" stroke-width="1.5" stroke-dasharray="6 4"/>')
img(545, 120, 32, icon("Region_32.svg"))
text(590, 142, "us-east-1", 14, "bold", "#00A4A6", "start")
node(600, 230, "Arch_Amazon-Bedrock_64.svg", "Amazon Bedrock", "agent + judge models")
node(1000, 230, "Arch_Amazon-Bedrock-AgentCore_64.svg", "AgentCore Evaluations", "Evaluate API (on demand)")
node(1360, 230, "Arch_Amazon-Bedrock-AgentCore_64.svg", "Online evaluation", "sampling, evaluators")
node(600, 560, "Arch_AWS-Identity-and-Access-Management_64.svg", "IAM", "OIDC role")
node(1000, 560, "Arch_Amazon-CloudWatch_64.svg", "CloudWatch spans", "Transaction Search")
node(1360, 560, "Arch_Amazon-CloudWatch_64.svg", "CloudWatch results", "scores, metrics, alarm")

# invoke model (dashed)
arrow([(405, 420), (560, 420), (560, 258), (595, 258)], NAVY, True, "a0")
label(482, 412, "invoke model", "#545B64", 11)

# loop 1
arrow([(130, 215), (130, 300), (310, 300), (310, 325)], C1, marker="a1")
arrow([(405, 365), (500, 365), (500, 175), (1020, 175), (1020, 225)], C1, marker="a1")
badge(500, 270, 1, C1)
label(760, 169, "spans in memory, built-in evaluators", C1)

# loop 2
arrow([(155, 635), (155, 560), (250, 560), (310, 485)], C2, marker="a2")
badge(155, 598, 2, C2)
label(300, 575, "replay golden cases", C2, anchor="start")
arrow([(405, 395), (520, 395), (520, 195), (1046, 195), (1046, 225)], C2, marker="a2")
label(760, 189, "spans in memory + golden answers", C2)
arrow([(250, 700), (570, 700), (570, 590), (595, 590)], C2, True, "a2")
label(410, 722, "OIDC role, no stored keys", C2)
label(800, 360, "golden dataset = answer key", C2, weight="bold", anchor="start")
label(800, 378, "expected reply, rules, tool order", C2, anchor="start")
label(800, 396, "below threshold: the PR check fails", C2, anchor="start")

# loop 3
arrow([(405, 450), (470, 450), (470, 800), (960, 800), (960, 588), (995, 588)], C3, marker="a3")
badge(470, 640, 3, C3)
label(750, 794, "production traffic: OTLP, SigV4-signed", C3)
arrow([(1056, 590), (1200, 590), (1200, 258), (1355, 258)], C3, marker="a3")
label(1200, 430, "reads", C3, 11)
label(1200, 446, "sampled sessions", C3, 11)
arrow([(1388, 332), (1388, 555)], C3, marker="a3")
label(1400, 440, "writes scores", C3, 11, anchor="start")
label(1388, 700, "alarm: policy-compliance drop", C3, weight="bold")

# legend
add(f'<rect x="30" y="900" width="12" height="12" fill="{C1}"/>')
text(50, 911, "1  Develop: chat, then /eval", 12, anchor="start")
add(f'<rect x="300" y="900" width="12" height="12" fill="{C2}"/>')
text(320, 911, "2  Gate: every pull request", 12, anchor="start")
add(f'<rect x="570" y="900" width="12" height="12" fill="{C3}"/>')
text(590, 911, "3  Monitor: live sessions", 12, anchor="start")
add("</svg>")
(OUT / "three-loops.svg").write_text("\n".join(parts))
print("wrote", OUT / "three-loops.svg")
