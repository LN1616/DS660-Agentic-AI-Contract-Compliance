"""Flowcharts (Thai) for the guide and the presentation hub, drawn as inline SVG.

Style: vertical main path, diamonds for questions, labelled arrows, and
colour by who acts: model (AI call) / code / person / outcome. Short words in the boxes, detail below.
  1. routing flow    - where a contract goes, AI calls per path
  2. decision flow   - inside one rule: how many steps, what stops the loop, who checks
  3. final decision  - sign-off: code first, people last (never the model alone)
  4. plan for failure- what the harness does when an AI call fails (built + planned)
Limits come from src.config / src.agent; measured calls per rule from outputs/versions/summary.csv.
Usage:  python -m eval.flows_html <out.html>
"""
import sys
from html import escape
from pathlib import Path

import pandas as pd

from src import agent, config
from eval.versions import VERSIONS

SUMMARY = config.ROOT / "outputs" / "versions" / "summary.csv"

CSS = """<style>
.dsvg{--n-bg:#FFFFFF;--n-line:#C9D1DD;--n-ink:#172031;--n-ink2:#5A6578;--n-edge:#7A859A;
  --n-llm:#EEEDFC;--n-llm-b:#7C74DB;--n-code:#F4F6F9;--n-code-b:#8A94A6;--n-hum:#FFF3DC;--n-hum-b:#E0A33A;
  --n-ok:#E3F4E7;--n-ok-b:#2E8B47;--n-warn:#FDF0DA;--n-warn-b:#C27C12;--n-bad:#FBE7E7;--n-bad-b:#C23B3B;
  --n-q:#FFFFFF;--n-q-b:#3F4A5C;--n-plan:#FFFFFF;--n-badge:#3F4A5C}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]) .dsvg{--n-bg:#1B2230;--n-line:#3A4557;--n-ink:#E6EAF2;--n-ink2:#AAB3C4;--n-edge:#8D98AC;
  --n-llm:#25224A;--n-llm-b:#9A93F0;--n-code:#202838;--n-code-b:#7D889C;--n-hum:#3A2D14;--n-hum-b:#E6B456;
  --n-ok:#173322;--n-ok-b:#5FC678;--n-warn:#3A2B12;--n-warn-b:#EFB35A;--n-bad:#3C1C1E;--n-bad-b:#F08080;--n-q:#1B2230;--n-q-b:#C5CEDC;--n-plan:#1B2230;--n-badge:#C5CEDC}}
:root[data-theme="dark"] .dsvg{--n-bg:#1B2230;--n-line:#3A4557;--n-ink:#E6EAF2;--n-ink2:#AAB3C4;--n-edge:#8D98AC;
  --n-llm:#25224A;--n-llm-b:#9A93F0;--n-code:#202838;--n-code-b:#7D889C;--n-hum:#3A2D14;--n-hum-b:#E6B456;
  --n-ok:#173322;--n-ok-b:#5FC678;--n-warn:#3A2B12;--n-warn-b:#EFB35A;--n-bad:#3C1C1E;--n-bad-b:#F08080;--n-q:#1B2230;--n-q-b:#C5CEDC;--n-plan:#1B2230;--n-badge:#C5CEDC}
.dsvg{display:grid;gap:8px;justify-items:center}
.dsvg svg{width:100%;max-width:780px;height:auto;display:block;font-family:inherit;color:var(--n-edge)}
.dsvg .t1{font-size:13.5px;font-weight:600;fill:var(--n-ink)} .dsvg .t2{font-size:11.5px;fill:var(--n-ink2)}
.dsvg .el{font-size:11.5px;font-weight:600;fill:var(--n-ink2)} .dsvg .elbg{fill:var(--n-bg)}
.dsvg .bd{font-size:10.5px;font-weight:600;fill:var(--n-bg)} .dsvg .bdbg{fill:var(--n-badge)}
.dsvg .edge{stroke:var(--n-edge);stroke-width:1.6;fill:none} .dsvg .edge.back{stroke-dasharray:6 4}
.dsvg .ah{fill:var(--n-edge)}
.dsvg .llm{fill:var(--n-llm);stroke:var(--n-llm-b);stroke-width:1.6} .dsvg .code{fill:var(--n-code);stroke:var(--n-code-b);stroke-width:1.4;stroke-dasharray:5 4}
.dsvg .hum{fill:var(--n-hum);stroke:var(--n-hum-b);stroke-width:1.6} .dsvg .q{fill:var(--n-q);stroke:var(--n-q-b);stroke-width:1.8}
.dsvg .ok{fill:var(--n-ok);stroke:var(--n-ok-b);stroke-width:1.8} .dsvg .warn{fill:var(--n-warn);stroke:var(--n-warn-b);stroke-width:1.8}
.dsvg .bad{fill:var(--n-bad);stroke:var(--n-bad-b);stroke-width:1.8} .dsvg .start{fill:var(--n-code);stroke:var(--n-q-b);stroke-width:1.6}
.dsvg .plan{fill:var(--n-plan);stroke:var(--n-code-b);stroke-width:1.4;stroke-dasharray:3 4}
.dsvg .lg{display:flex;flex-wrap:wrap;justify-content:center;gap:12px;font-size:12px;color:var(--n-ink2)}
.dsvg .lg i{display:inline-block;width:16px;height:11px;border-radius:3px;margin-right:5px;vertical-align:-1px}
.dsvg .notes{max-width:780px;width:100%;font-size:12.5px;color:var(--n-ink2);margin:0;padding-left:18px}
</style>"""

LEGEND = """<div class="lg"><span><i style="background:var(--n-llm);border:1.5px solid var(--n-llm-b)"></i>AI ตัดสิน (ใช้ call)</span>
<span><i style="background:var(--n-code);border:1.5px dashed var(--n-code-b)"></i>โค้ดตัดสิน (ไม่ใช้ call)</span>
<span><i style="background:var(--n-hum);border:1.5px solid var(--n-hum-b)"></i>คนตัดสิน</span>
<span><i style="background:var(--n-q);border:1.8px solid var(--n-q-b);transform:rotate(45deg) scale(.8)"></i>คำถาม</span>
<span><i style="border:1.5px dotted var(--n-code-b)"></i>แผน ยังไม่ได้สร้าง</span></div>"""

COLW, ROWH, PAD = 245, 100, 30
NODE = {"w": 196, "h": 56}
DIA = {"w": 224, "h": 82}


class Flow:
    def __init__(self, cols=3):
        self.cols, self.nodes, self.edges = cols, {}, []

    def n(self, key, col, row, kind, line1, line2="", badge="", shape=None):
        shape = shape or ("dia" if kind == "q" else "pill" if kind in ("start", "ok", "warn", "bad") else "rect")
        self.nodes[key] = dict(col=col, row=row, kind=kind, l1=line1, l2=line2, badge=badge, shape=shape)
        return self

    def e(self, a, b, label="", how="auto", side="R"):
        self.edges.append((a, b, label, how, side))
        return self

    # geometry
    def c(self, k):
        nd = self.nodes[k]
        return PAD + 40 + nd["col"] * COLW + COLW / 2, PAD + nd["row"] * ROWH + DIA["h"] / 2

    def size(self, k):
        nd = self.nodes[k]
        return (DIA["w"], DIA["h"]) if nd["shape"] == "dia" else (NODE["w"], NODE["h"])

    def pt(self, k, side):
        x, y = self.c(k)
        w, h = self.size(k)
        return {"T": (x, y - h / 2), "B": (x, y + h / 2), "L": (x - w / 2, y), "R": (x + w / 2, y)}[side]

    def svg(self, label):
        rows = max(n["row"] for n in self.nodes.values()) + 1
        W, H = PAD * 2 + 80 + self.cols * COLW, PAD * 2 + (rows - 1) * ROWH + DIA["h"]
        out = [f'<svg viewBox="0 0 {W:.0f} {H:.0f}" role="img" aria-label="{escape(label)}">',
               '<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
               'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="ah"/></marker></defs>']
        labels = []
        lane = {"R": 0, "L": 0}
        for a, b, lab, how, side in self.edges:
            ax, ay = self.c(a); bx, by = self.c(b)
            na, nb = self.nodes[a], self.nodes[b]
            cls = "edge"
            if how == "back":  # loop back up, outside the boxes
                lane[side] += 1
                s, d = self.pt(a, side), self.pt(b, side)
                off = 26 + 14 * (lane[side] - 1)
                lx = (max(s[0], d[0]) + off) if side == "R" else (min(s[0], d[0]) - off)
                path = f"M{s[0]:.0f},{s[1]:.0f} H{lx:.0f} V{d[1]:.0f} H{d[0]:.0f}"
                cls += " back"
                lp = (lx - 6, (s[1] + d[1]) / 2, "end") if side == "R" else (lx - 6, (s[1] + d[1]) / 2, "end")
            elif na["col"] == nb["col"]:
                s, d = self.pt(a, "B"), self.pt(b, "T")
                path = f"M{s[0]:.0f},{s[1]:.0f} V{d[1]:.0f}"
                lp = (s[0] + 8, s[1] + 16, "start")
            elif na["row"] == nb["row"]:
                sd = "R" if bx > ax else "L"
                s, d = self.pt(a, sd), self.pt(b, "L" if sd == "R" else "R")
                path = f"M{s[0]:.0f},{s[1]:.0f} H{d[0]:.0f}"
                lp = ((s[0] + d[0]) / 2, s[1] - 7, "middle")
            elif na["shape"] == "dia":
                sd = "R" if bx > ax else "L"
                s, d = self.pt(a, sd), self.pt(b, "T")
                path = f"M{s[0]:.0f},{s[1]:.0f} H{d[0]:.0f} V{d[1]:.0f}"
                lp = ((s[0] + d[0]) / 2, s[1] - 7, "middle")
            else:  # join into another column further down
                s, d = self.pt(a, "B"), self.pt(b, "T")
                mid = d[1] - 18
                path = f"M{s[0]:.0f},{s[1]:.0f} V{mid:.0f} H{d[0]:.0f} V{d[1]:.0f}"
                lp = (s[0] + 8, s[1] + 16, "start")
            out.append(f'<path d="{path}" class="{cls}" marker-end="url(#ah)"/>')
            if lab:
                labels.append(lp + (lab,))
        for k, nd in self.nodes.items():
            x, y = self.c(k)
            w, h = self.size(k)
            if nd["shape"] == "dia":
                out.append(f'<polygon points="{x},{y - h / 2} {x + w / 2},{y} {x},{y + h / 2} {x - w / 2},{y}" class="{nd["kind"]}"/>')
            else:
                rx = h / 2 if nd["shape"] == "pill" else 10
                out.append(f'<rect x="{x - w / 2:.0f}" y="{y - h / 2:.0f}" width="{w}" height="{h}" rx="{rx:.0f}" class="{nd["kind"]}"/>')
            if nd["l2"]:
                out.append(f'<text x="{x:.0f}" y="{y - 3:.0f}" text-anchor="middle" class="t1">{escape(nd["l1"])}</text>')
                out.append(f'<text x="{x:.0f}" y="{y + 14:.0f}" text-anchor="middle" class="t2">{escape(nd["l2"])}</text>')
            else:
                out.append(f'<text x="{x:.0f}" y="{y + 5:.0f}" text-anchor="middle" class="t1">{escape(nd["l1"])}</text>')
            if nd["badge"]:
                bw = 12 + 6.4 * len(nd["badge"])
                bx, by = x + w / 2 - bw + 8, y - h / 2 - 9
                if nd["shape"] == "dia":
                    bx = x + 20
                out.append(f'<rect x="{bx:.0f}" y="{by:.0f}" width="{bw:.0f}" height="18" rx="9" class="bdbg"/>'
                           f'<text x="{bx + bw / 2:.0f}" y="{by + 13:.0f}" text-anchor="middle" class="bd">{escape(nd["badge"])}</text>')
        for x, y, anchor, lab in labels:
            pw = 10 + 7 * len(lab)
            rx = x - pw / 2 if anchor == "middle" else (x - 3 if anchor == "start" else x - pw + 3)
            out.append(f'<rect x="{rx:.0f}" y="{y - 12:.0f}" width="{pw:.0f}" height="16" rx="4" class="elbg"/>'
                       f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}" class="el">{escape(lab)}</text>')
        out.append("</svg>")
        return "".join(out)


def figure(fid, title, sub, flow, alt, notes):
    li = "".join(f"<li>{n}</li>" for n in notes)
    return (f'<div class="fig" id="{fid}"><div class="fig-title"><h3>{title}</h3><span class="small">{sub}</span></div>'
            f'<div class="dsvg">{LEGEND}{flow.svg(alt)}<ul class="notes">{li}</ul></div></div>')


def measured():
    if not SUMMARY.exists():
        return None
    sm = pd.read_csv(SUMMARY).set_index("version")
    for vid in reversed([v for v in VERSIONS if v.startswith("V")]):
        if vid in sm.index and sm.loc[vid, "runs"] >= 3 and pd.notna(sm.loc[vid].get("steps")):
            r = sm.loc[vid]
            return vid, r["steps"], r.get("budget_hits"), r["sec"]
    return None


V9_RESULTS = config.ROOT / "outputs" / "eval_v9" / "v9_results.json"


def measured_v9():
    """V9 on the last unseen test set (3 runs): calls, steps, topic checks and send-backs from the saved traces."""
    import glob, json, re, statistics as st, collections
    traces = glob.glob(str(config.ROOT / "outputs" / "eval_v9" / "agent" / "run*" / "traces" / "*.json"))
    if not traces:
        return None
    per_contract, steps, topic = [], [], collections.Counter()
    for f in traces:
        recs = json.load(open(f, encoding="utf-8"))["records"]
        labs = [r["label"] for r in recs if r["type"] == "llm"]
        per_contract.append(len(labs))
        steps += list(collections.Counter(re.match(r"(\S+) step", l).group(1) for l in labs if re.match(r"\S+ step \d+", l)).values())
        topic.update(r["on_topic"] for r in recs if r["type"] == "topic_check")
    rej = [x["rejections"] for f in glob.glob(str(config.ROOT / "outputs" / "eval_v9" / "agent" / "run*" / "*.json"))
           for x in json.load(open(f, encoding="utf-8"))["report"]["findings"]]
    sec = json.loads(V9_RESULTS.read_text(encoding="utf-8"))["summary"]["last|V9 agent"]["pooled"]["sec"] if V9_RESULTS.exists() else None
    return {"calls": st.mean(per_contract), "steps": st.mean(steps), "max_steps": max(steps), "topic_yes": topic[True],
            "topic_no": topic[False], "sendback_share": sum(r > 0 for r in rej) / len(rej), "sec": sec}


def project_flows() -> str:
    S, R, T = config.MAX_STEPS, config.MAX_REJECTIONS, agent.QUOTE_THRESHOLD
    R9 = R + 2  # V9: two more send-backs (consistency, topic check)
    m = measured_v9()
    meas = (f"วัดจริง (V9 · ชุดทดสอบสุดท้าย 33 ฉบับ · 3 รอบ): {m['steps']:.1f} call ต่อกฎ (สูงสุด {m['max_steps']}) · "
            f"{m['calls']:.0f} call และ {m['sec']:.0f} วินาทีต่อฉบับ · {100 * m['sendback_share']:.0f}% ของกฎถูกส่งกลับอย่างน้อย 1 ครั้ง"
            if m else "ยังไม่มีผลวัด 3 รอบ")

    f1 = (Flow()
          .n("pdf", 1, 0, "start", "📄 PDF สัญญา")
          .n("read", 1, 1, "code", "อ่าน + แบ่งเป็นข้อ", "pdfplumber · TF-IDF", "0 call")
          .n("q1", 1, 2, "q", "ชื่อสัญญาบอกประเภทไหม?")
          .n("title", 0, 3, "code", "ใช้ทุกประเภทที่ชื่อบอก", "เช่น Manufacturing + Supply", "0 call")
          .n("ai", 2, 3, "llm", "AI บอกประเภทด้วยคำของตัวเอง", "แล้วเลือก 1–3 ประเภทในคลัง")
          .n("party", 1, 4, "llm", "ระบุคู่สัญญา + เรื่อง", "เราอยู่ฝั่งไหน", "1 call")
          .n("q2", 1, 5, "q", "คลังมีนโยบายของประเภทเหล่านี้?")
          .n("lib", 0, 6, "code", "รวมกฎของทุกประเภท", "ไม่ซ้ำหัวข้อ + นิยามหัวข้อ", "0 call")
          .n("draft", 2, 6, "llm", "AI ร่างเกณฑ์ 6 ข้อ", "เป็นร่าง รอคนยืนยัน", "1 call")
          .n("q3", 1, 7, "q", "เลือกวิธีตรวจ")
          .n("single", 0, 8, "llm", "Single call", "ทุกกฎในครั้งเดียว", "1 call")
          .n("first", 2, 8, "llm", "First pass", "อ่านทั้งฉบับ ชี้ passage ทุกกฎ", "1 call")
          .n("agent", 2, 9, "llm", "Agent · ทุกกฎพร้อมกัน", "กฎละ ~7 call → ผัง 2")
          .n("sum", 1, 10, "llm", "สรุปผู้บริหาร", "", "1 call")
          .n("end", 1, 11, "start", "⚖️ ผลตัดสินการลงนาม → ผัง 3")
          .e("pdf", "read").e("read", "q1").e("q1", "title", "ใช่").e("q1", "ai", "ไม่")
          .e("title", "party").e("ai", "party").e("party", "q2")
          .e("q2", "lib", "มี").e("q2", "draft", "ไม่มี").e("lib", "q3").e("draft", "q3")
          .e("q3", "single", "เร็ว · ถูก").e("q3", "first", "ตรวจละเอียด").e("first", "agent").e("single", "sum").e("agent", "sum").e("sum", "end"))
    n1 = [f"ต่อฉบับ: single call 2 call · agent V9 ~{m['calls']:.0f} call" if m else "ต่อฉบับ: single call 2 call",
          "ชื่อสัญญาบอกประเภท: โค้ดตัดสิน 494 จาก 510 ฉบับใน CUAD ถูก 97.2% · ชื่อที่บอกหลายประเภทได้กฎของทุกประเภท · ชื่อที่ไม่บอก AI บอกประเภทด้วยคำของตัวเอง ไม่ถูกบังคับให้อยู่ใน 25 ประเภท",
          "จำนวนกฎตามประเภท: ซื้อขาย บริการ จ้างภายนอก บำรุงรักษา ประเภทละ 7 ข้อ · ประเภทอื่น 6 ข้อ (ร่าง AI รอยืนยัน) · เฉลี่ย 7.4 กฎต่อฉบับในชุดทดสอบสุดท้าย",
          meas]

    f2 = (Flow()
          .n("rule", 1, 0, "start", "📋 กฎ 1 ข้อ + นิยามหัวข้อ", "+ passage ผู้สมัครจาก first pass")
          .n("pick", 1, 1, "llm", "AI เลือก tool", "หาข้อก่อน แล้วจึงตัดสิน", "1 call")
          .n("q1", 1, 2, "q", "เลือกอะไร?")
          .n("tool", 0, 2, "code", "ค้น / อ่านสัญญา", "ตัวจับการค้นไม่คืบหน้า")
          .n("q2", 1, 3, "q", "ตัวตรวจซ้ำ (โค้ด) ผ่านไหม?")
          .n("qt", 1, 4, "q", "ตรวจหัวข้อ (AI): ใช่ข้อนี้?")
          .n("ok", 1, 5, "ok", "✅ ได้ผลของกฎนี้")
          .n("q3", 2, 4, "q", f"ตีกลับครบ {R9} ครั้ง?")
          .n("flag", 2, 5, "bad", "⚠️ เก็บไว้ · ให้คนตรวจ")
          .n("cap", 0, 4, "warn", "⏱ ครบงบ: บังคับส่ง", f"{S}–16 call + {R9} สำหรับส่งกลับ")
          .e("rule", "pick").e("pick", "q1").e("q1", "tool", "ค้น / อ่าน")
          .e("tool", "pick", "ผลห่อเป็นข้อมูล", "back", "L")
          .e("q1", "q2", "ส่งคำตอบ").e("q2", "qt", "ผ่าน").e("q2", "q3", "ไม่ผ่าน")
          .e("qt", "ok", "ใช่ / ไม่มี quote").e("qt", "q3", "ไม่ใช่")
          .e("q3", "flag", "ครบ").e("q3", "pick", "ยัง: ส่งเหตุผลกลับ", "back", "R")
          .e("tool", "cap", "ครบงบ"))
    tc = (f" · ในชุดทดสอบสุดท้ายตรวจหัวข้อ {m['topic_yes'] + m['topic_no']} ครั้ง ตอบว่าไม่ใช่ {m['topic_no']} ครั้ง" if m else "")
    n2 = [f"ตัวตรวจซ้ำ (โค้ด): ① quote ต้องตรงกับ PDF ≥ {T}/100 ② ตอบว่าไม่มีข้อนี้ได้เมื่ออ่านทุก passage ผู้สมัคร + 3 ส่วนที่เกี่ยวที่สุดครบ "
          "③ first pass เจอข้อแต่ agent ตอบว่าไม่มี → ส่งกลับ 1 ครั้ง ④ ตอบ MISSING แต่มี quote → ส่งกลับ 1 ครั้ง "
          "⑤ agent บอกว่าข้อความที่ยกมาไม่ใช่ข้อในหัวข้อนี้ (clause_on_topic = false) → โค้ดล้าง quote และใช้สถานะของกรณีไม่มีข้อ",
          "ตรวจหัวข้อ (AI · 1 call ต่อกฎที่พบข้อ): ถามเฉพาะว่าข้อความที่ยกมาเป็นข้อในหัวข้อนี้ตามนิยาม CUAD หรือไม่ ไม่ตัดสินเรื่องนโยบาย · ไม่ใช่ → ส่งกลับ 1 ครั้ง" + tc,
          "ตัวจับการค้นไม่คืบหน้า (โค้ด): ค้นซ้ำไม่รันซ้ำ · ค้นแล้วไม่เจอส่วนใหม่จะเตือน · 2 ครั้งติดบอกส่วนที่ต้องอ่าน",
          f"หยุดได้ 3 ทาง: ผ่าน · ตีกลับครบ {R9} ครั้ง · ครบงบ (call สุดท้ายเรียกได้เฉพาะ submit_finding แล้วตรวจซ้ำเหมือนเดิม)",
          f"call ละไม่เกิน {config.CALL_TIMEOUT_MS // 1000} วินาที · ทุกกฎเดินผังนี้แยกกันและพร้อมกัน · {meas}"]

    f3 = (Flow()
          .n("all", 1, 0, "start", "📑 ผลของทุกกฎ")
          .n("q1", 1, 1, "q", "เสี่ยงสูง + ผิด/ไม่มีข้อ?")
          .n("red", 2, 1, "bad", "🔴 ไม่แนะนำให้ลงนาม")
          .n("q2", 1, 2, "q", "มีข้อไม่สอดคล้องไหม?")
          .n("amber", 2, 2, "warn", "🟠 ลงนามได้หลังแก้ไข")
          .n("green", 1, 3, "ok", "🟢 ลงนามได้")
          .n("legal", 1, 4, "hum", "👩‍⚖️ ฝ่ายกฎหมายพิจารณา", "ข้อเสี่ยงสูง + ข้อเสนอแก้ไข")
          .n("q3", 1, 5, "q", "อนุมัติข้อเสนอแก้ไข?")
          .n("again", 0, 5, "llm", "AI ตรวจใหม่", "พร้อมความเห็นของฝ่ายกฎหมาย")
          .n("final", 1, 6, "code", "ตรวจรอบสุดท้ายด้วย Agent", "ข้อเสี่ยงที่ยังค้างต้องมีเหตุผล")
          .n("rec", 1, 7, "hum", "✍️ บันทึกการตัดสินใจ", "ลงนาม · ส่งแก้ · ปฏิเสธ")
          .e("all", "q1").e("q1", "red", "ใช่").e("q1", "q2", "ไม่").e("q2", "amber", "ใช่").e("q2", "green", "ไม่")
          .e("green", "legal").e("red", "legal", "", "back", "R").e("amber", "legal", "", "back", "R")
          .e("legal", "q3").e("q3", "again", "ส่งกลับ").e("again", "legal", "", "back", "L")
          .e("q3", "final", "อนุมัติ").e("final", "rec"))
    n3 = ["สองคำถามแรกเป็นโค้ด (verdict_level) ไม่ใช่ AI · AI ไม่ได้ตัดสินว่าลงนามได้หรือไม่",
          "ส่งกลับได้หลายรอบ ทุกรอบบันทึกความเห็นและผลใหม่ไว้ · คนเป็นผู้ตัดสินสุดท้ายเสมอ"]

    f4 = (Flow()
          .n("fail", 1, 0, "bad", "⚡ AI call ล้ม", "")
          .n("retry", 1, 1, "code", "🔁 Retry สูงสุด 4 ครั้ง", "รอ 5 → 10 → 20 → 40 วิ")
          .n("q1", 1, 2, "q", "ยังล้มอยู่ไหม?")
          .n("go", 2, 2, "ok", "✅ ทำงานต่อ")
          .n("fallback", 1, 3, "code", "🔀 Model สำรอง", "V5 · retry 2 ครั้งแล้วสลับ")
          .n("stop", 0, 3, "warn", "⛔ หยุด แจ้ง error", "เมื่อ model สำรองก็ล้ม")
          .n("save", 0, 4, "code", "💾 ผลกฎที่เสร็จถูกเก็บไว้", "V5 · รันใหม่ทำต่อเฉพาะกฎที่ค้าง")
          .e("fail", "retry").e("retry", "q1").e("q1", "go", "หาย").e("q1", "fallback", "ยังล้ม")
          .e("fallback", "go", "ตอบได้").e("fallback", "stop", "ยังล้ม").e("stop", "save"))
    n4 = ["มีครบตั้งแต่ V5: retry 4 ครั้งแบบ backoff + jitter · timeout 120 วิต่อ call · model สำรอง (บันทึกทุกครั้งที่สลับ) · บันทึกผลทีละกฎ รันใหม่ไม่จ่ายซ้ำกฎที่เสร็จ",
          "ทดสอบแบบไม่ใช้ API: call ล้ม 10% รันจบ 100% · model หลักล้มทุก call model สำรองตอบแทน · ล้มกลางทางแล้วรันใหม่ ผลเหมือนรันรวดเดียว",
          "ตอนวัดผลปิด model สำรอง (ชุด H) เพื่อไม่ให้ผลรอบเดียวปน 2 model · ทุกรอบที่วัด model สำรองตอบ 0 call",
          "ตัวรันเวอร์ชันหยุดรันที่ค้างเกิน 30 นาที ลบผลครึ่งทางแล้วรันใหม่ 1 ครั้ง (เพิ่ม 21 พ.ย. หลังพบ call ค้าง 2.5 ชั่วโมง)"]

    return CSS + "".join([
        figure("fig-routeflow", "ผัง 1 · Routing flow: สัญญาไปทางไหน และใช้กี่ call", "ระบบเลือกนโยบายและวิธีตรวจอย่างไร",
               f1, "routing flow ของระบบตรวจสัญญา", n1),
        figure("fig-decisionflow", "ผัง 2 · Decision flow ใน 1 กฎ (V9): agent เดินได้กี่ขั้น อะไรหยุดมัน", "ทุกกฎเดินผังนี้พร้อมกัน",
               f2, "decision flow ภายในหนึ่งกฎ", n2),
        figure("fig-finalflow", "ผัง 3 · Final decision: โค้ดตัดสินก่อน คนตัดสินสุดท้าย", "AI ไม่ได้ตัดสินการลงนาม",
               f3, "ผังการตัดสินใจลงนาม", n3),
        figure("fig-failflow", "ผัง 4 · Plan for failure: เมื่อ AI call ล้ม", "",
               f4, "ผังจัดการความล้มเหลว", n4)])


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(project_flows(), encoding="utf-8")
    print("written", sys.argv[1])
