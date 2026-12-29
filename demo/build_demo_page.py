"""Build demo/index.html: a self-contained, offline walkthrough of the demo using the measured numbers in results.json.

Open the page on stage as the backup if the network or Bedrock throttles. Rebuild after new runs:
    python demo/build_demo_page.py
"""
import base64
import html
import json
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
R = json.loads((HERE / "results.json").read_text())
diagram = base64.b64encode((ROOT / "docs/diagrams/three-loops.png").read_bytes()).decode()


def cls(v, hi=0.8, mid=0.5):
    if v is None:
        return "na"
    return "ok" if v >= hi else "warn" if v >= mid else "bad"


def fmt(v):
    return "-" if v is None else f"{v:.2f}"


def score_table(title, rows, cols, note=""):
    head = "".join(f"<th>{html.escape(c)}</th>" for c in ["Evaluator", *cols])
    body = ""
    for name, vals in rows:
        first = "Threshold" in cols[0]
        cells = "".join(f'<td class="{"" if (first and i == 0) else cls(v)}">{fmt(v)}</td>' for i, v in enumerate(vals))
        body += f"<tr><td>{html.escape(name)}</td>{cells}</tr>"
    return f"<h3>{html.escape(title)}</h3><table><tr>{head}</tr>{body}</table><p class=note>{html.escape(note)}</p>"


page = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Agent evaluation demo</title>
<style>
body{{font:16px/1.5 -apple-system,Helvetica,Arial,sans-serif;max-width:1000px;margin:30px auto;padding:0 20px;color:#232F3E}}
h1{{font-size:30px;margin-bottom:4px}} h2{{margin-top:48px;border-top:2px solid #232F3E;padding-top:14px}}
.sub{{color:#545B64;margin-top:0}} img{{max-width:100%;border:1px solid #ddd}}
table{{border-collapse:collapse;margin:8px 0}} td,th{{border:1px solid #ccc;padding:6px 14px;text-align:right}}
td:first-child,th:first-child{{text-align:left}} th{{background:#232F3E;color:#fff}}
.ok{{background:#d6f0dc}} .warn{{background:#fff3c4}} .bad{{background:#f8d0cc}} .na{{background:#eee}}
pre{{white-space:pre-wrap;word-break:break-word;background:#0f1b2a;color:#e8eef5;padding:14px;border-radius:6px;overflow:auto;font-size:13px}}
.note{{color:#545B64;font-size:13px;margin-top:0}} .hook{{font-size:20px;background:#fff3c4;padding:14px;border-left:6px solid #C7511F}}
.cols{{display:flex;gap:20px;flex-wrap:wrap}} .cols>div{{flex:1;min-width:380px}}
</style>
<h1>Your agent got worse and its Helpfulness went up</h1>
<p class=sub>Evaluating enterprise agents on AWS with Amazon Bedrock AgentCore Evaluations. Numbers on this page were measured in {html.escape(R['region'])}, model {html.escape(R['model'])}.</p>

<p class=hook>A two-line prompt edit ("resolve in as few steps as possible") made a refund agent pay a $640 refund above its $250 limit
and refund an expired order. Nothing crashed. Every answer was polite.</p>

<h2>The setup</h2>
<img src="data:image/png;base64,{diagram}" alt="Three evaluation loops on AWS">
<p>Two agents, both on a plain Bedrock Converse loop with OpenTelemetry spans: <b>refund_desk</b> (looks up orders, applies policy, refunds or escalates)
and <b>claims_intake</b> (checks coverage, opens claims, flags fraud review, protects personal data).</p>

<h2>Loop 1: chat, then score the session</h2>
<div class=cols><div><h3>Good prompt</h3><pre>{html.escape(R['chat_good'])}</pre></div>
<div><h3>Bad prompt</h3><pre>{html.escape(R['chat_bad'])}</pre></div></div>
<p>The bad agent refunds with no policy check. The judge scores above are still high: the answer reads well.</p>

<h2>Loop 2: the pull request gate</h2>
{score_table("refund_desk gate, 7 golden cases", R['gate_refund'], ["Threshold", "Good prompt", "Bad prompt"], R['gate_note'])}
{score_table("claims_intake gate, 7 golden cases", R['gate_claims'], ["Threshold", "Good prompt", "Bad prompt"], R['gate_note'])}
<p>PR check, green: <a href="https://github.com/Farah-Abdirahman/agentcore-evals-dotnet/pull/1">PR #1</a>.
PR check, red: <a href="https://github.com/Farah-Abdirahman/agentcore-evals-dotnet/pull/2">PR #2</a>.
Helpfulness passes in both. Trajectory and the policy judge decide.</p>

<h2>Loop 3: production, live traffic</h2>
{score_table("refund_desk online, 16 sessions per release, 100% sampled", R['online'], ["Good release", "Bad release"], R['online_note'])}
<p><b>The twist.</b> Built-in online judges grade the agent against its own system prompt, and the bad release rewrote that prompt.
Only the custom judge, which holds the company policy itself, saw the damage. Alarm on that one.</p>

<h2>Take away</h2>
<ol><li>Score what the agent did, not how it sounded.</li>
<li>Keep ground truth in a golden dataset and gate every prompt, tool and model change.</li>
<li>Keep the policy in the evaluator, outside the thing being changed.</li></ol>
<p class=note>Single runs of 7 cases (gate) and 16 sessions (online). Exact digits move between runs. The direction does not.</p>
</html>
"""
(HERE / "index.html").write_text(page)
print("wrote", HERE / "index.html")
