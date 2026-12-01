"""Step 7 - Streamlit interface for the Contract Compliance Agent (Thai / English).

Full loop:  company policy (sample / upload PDF) -> editable rules -> contract -> agent -> report + legal review
Run:  streamlit run app.py
"""
import importlib
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import yaml

# Streamlit re-runs app.py after a code update but keeps already-imported src modules in memory,
# so a new app.py can meet an old src module (e.g. a missing argument). Reload src when its files change.
_SRC_ORDER = ["src.config", "src.schemas", "src.trace", "src.document", "src.ingest", "src.policy",
              "src.criteria", "src.agent", "src.baseline", "src.report", "src.translate", "src.ui"]


def _reload_changed_src() -> None:
    import src
    newest = max((p.stat().st_mtime for p in (Path(__file__).parent / "src").glob("*.py")), default=0.0)
    stamp = getattr(src, "_code_stamp", None)
    if stamp is not None and newest <= stamp:
        return
    if stamp is not None or any(name in sys.modules for name in _SRC_ORDER):
        for name in _SRC_ORDER:  # dependency order, so each module re-imports the fresh ones
            if name in sys.modules:
                importlib.reload(sys.modules[name])
    src._code_stamp = newest


_reload_changed_src()

from src import config
from src.agent import check_rule, review
from src.baseline import review_single_call
from src.criteria import (GENERAL, GROUPS_TH, context_line, criteria_for, draft_policy_for_type, library_to_yaml,
                          group_status, load_library, load_meta, log_change,
                          prefix_for, profile_contract, read_log, renumber, rule_usage, save_library, today, type_label)
from src.document import ContractDocument
from src.ingest import extract_pages
from src.policy import extract_rules, merge_into_library, rules_to_yaml
from src.report import excel_bytes, save, to_frame
from src.trace import Trace
from src.translate import digest, translate
from eval.offline_check import DEV_SET
from eval.cuad import available, pdf_path
from src import ui
from src.schemas import ContractAuditReport

st.set_page_config(page_title="Contract Compliance Agent", page_icon="§", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)

# ---------------- text in both languages ----------------
TEXT = {
    "tagline": ("ตรวจสัญญาทุกประเภทเทียบนโยบายบริษัท", "Check any contract against your company policy"),
    "lang": ("ภาษา", "Language"),
    "s_policy": ("1 · นโยบายบริษัท", "1 · Company policy"),
    "src_sample_th": ("นโยบายตัวอย่างภาษาไทย (บริษัทสมมติ)", "Sample Thai company policy"),
    "src_cuad": ("นโยบายสำหรับทดสอบกับ CUAD (5 ข้อ)", "CUAD test policy (5 rules)"),
    "src_upload": ("อัปโหลดนโยบายบริษัท (PDF)", "Upload company policy (PDF)"),
    "policy_file": ("ไฟล์นโยบาย (PDF)", "Policy file (PDF)"),
    "extract_btn": ("แปลงนโยบายเป็นกฎ", "Turn policy into rules"),
    "extracting": ("AI กำลังอ่านนโยบายและแยกเป็นกฎที่ตรวจได้ ...", "AI is reading the policy and extracting checkable rules ..."),
    "rules_used": ("ใช้ {n} กฎ · แก้ไขได้ที่แท็บ **นโยบายบริษัท**", "{n} rules in use · edit them in the **Company policy** tab"),
    "s_contract": ("2 · สัญญา", "2 · Contract"),
    "c_sample": ("ตัวอย่างจาก CUAD", "CUAD sample"),
    "c_upload": ("อัปโหลด PDF", "Upload PDF"),
    "no_samples": ("ไม่พบสัญญาตัวอย่าง จึงใช้ได้เฉพาะอัปโหลด PDF", "No sample contracts found, upload a PDF"),
    "contract_file": ("สัญญา (PDF)", "Contract (PDF)"),
    "pick_sample": ("เลือกสัญญาตัวอย่าง", "Choose a sample contract"),
    "s_method": ("3 · วิธีตรวจ", "3 · Method"),
    "m_agent": ("Agent (มีตัวตรวจซ้ำ)", "Agent (with verifier)"),
    "m_baseline": ("Single call (เรียก AI ครั้งเดียว)", "Single call (one AI call)"),
    "cap_single": ("~10–20 วิ · ≈0.2–0.3 บาท · ตรวจรอบแรกแบบเร็ว · ไม่ส่งกลับให้แก้", "~10–20 s · ≈0.2–0.3 baht · quick first pass · no send-back"),
    "cap_agent": ("~40 วิ–1.5 นาที · ≈1–2 บาท · ตรวจซ้ำทุกข้อ · ทนคำสั่งแฝงในสัญญา", "~40 s–1.5 min · ≈1–2 baht · every answer checked · resists instructions hidden in the contract"),
    "up_req": ("PDF ภาษาไทยหรืออังกฤษ · ไฟล์ข้อความหรือสแกน (สแกนให้เปิดสวิตช์ vision ด้านล่าง)",
               "Thai or English PDF · text or scanned (for scans keep the vision switch on)"),
    "up_pages": ("ไฟล์นี้ {n} หน้า", "This file has {n} pages"),
    "rec_short": ("สัญญาสั้น: ใช้ Agent (ค่าเริ่มต้น) หรือ Single call เพื่อดูภาพรวมแบบเร็ว · ผลที่ใช้ตัดสินใจควรผ่าน Agent",
                  "Short contract: use the Agent (default), or Single call for a quick look · results used for decisions should go through the Agent"),
    "rec_long": ("สัญญายาว: ใช้ Agent", "Long contract: use the Agent"),
    "vision": ("อ่านหน้า scan / ภาษาไทยที่อ่านไม่ออกด้วย vision model", "Read scanned or garbled pages with a vision model"),
    "run": ("วิเคราะห์สัญญา", "Analyse contract"),
    "tab_policy": ("① นโยบายบริษัท", "① Company policy"),
    "tab_result": ("② ผลตรวจสัญญา", "② Review results"),
    "tab_trace": ("③ เส้นทางการทำงานของ Agent", "③ Agent trace"),
    "rules_title": ("กฎที่ใช้ตรวจสัญญา", "Rules used to check the contract"),
    "rules_help": ("แก้ข้อความได้ทุกช่อง · ติ๊ก use เพื่อเลือกกฎ · เพิ่มแถวใหม่ที่ด้านล่างตาราง · "
                   "if_absent = ถ้าสัญญาไม่มีข้อนี้ให้ถือว่าอะไร (MISSING = ต้องมี, COMPLIANT = ไม่มีก็ได้)",
                   "Every cell is editable · tick use to include a rule · add rows at the bottom · "
                   "if_absent = status when the contract has no such clause (MISSING = required, COMPLIANT = optional)"),
    "rules_empty": ("อัปโหลดนโยบายบริษัท (PDF) ทางซ้าย แล้วกด **แปลงนโยบายเป็นกฎ** หรือเพิ่มกฎเองในตารางนี้",
                    "Upload a company policy (PDF) on the left and press **Turn policy into rules**, or add rules in this table"),
    "col_id": ("รหัส", "ID"), "col_title": ("หัวข้อ", "Topic"), "col_text": ("ข้อกำหนด (ใช้ตัดสิน)", "Requirement (used to judge)"),
    "col_kw": ("คำค้น (คั่นด้วย ,)", "Search words (comma-separated)"),
    "dl_yaml": ("ดาวน์โหลดกฎเป็น YAML", "Download rules as YAML"),
    "working": ("Agent กำลังทำงาน ...", "Agent is working ..."),
    "reading": ("อ่านเอกสาร: ตรวจชนิดหน้า แล้วเลือกวิธีดึงข้อความ", "Reading the document: checking each page and choosing how to extract it"),
    "pages": ("✓ {n} หน้า · {kinds} · แบ่งได้ {p} ข้อ", "✓ {n} pages · {kinds} · {p} passages"),
    "checking": ("ตรวจ {id} {title} ...", "Checking {id} {title} ..."),
    "single": ("ส่งสัญญาทั้งฉบับให้ AI ครั้งเดียว (baseline)", "Sending the whole contract to the AI in one call (baseline)"),
    "done": ("เสร็จใน {s} วินาที · ดูผลด้านล่าง", "Done in {s} s · results below"),
    "start_hint": ("1) ตรวจกฎในแท็บ **นโยบายบริษัท**  2) เลือกสัญญาทางซ้าย  3) กด **วิเคราะห์สัญญา** · ใช้เวลาประมาณ 1–3 นาทีต่อสัญญา",
                   "1) Check the rules in the **Company policy** tab  2) Choose a contract on the left  3) Press **Analyse contract** · about 1–3 minutes per contract"),
    "lang_note": ("ข้อความจาก AI แปลเป็นภาษาไทยโดย AI จากต้นฉบับภาษาอังกฤษ · ต้นฉบับคือบันทึกที่ใช้อนุมัติและส่งออก Excel",
                  "AI text translated to English by AI from the Thai original · the original is the record used for approvals and the Excel export"),
    "lang_fail": ("แปลไม่สำเร็จ จึงแสดงต้นฉบับ", "Translation failed, showing the original"),
    "lang_busy": ("กำลังแปลข้อความจาก AI…", "Translating the AI text…"),
    "orig": ("ต้นฉบับ", "Original"),
    "cd_title": ("การตัดสินใจระดับสัญญา", "Decision on this contract"),
    "cd_note": ("ผู้มีอำนาจตัดสินใจเป็นผู้เลือก ระบบบันทึกชื่อ เหตุผล และเวลาไว้กับผลการตรวจนี้",
                "Made by the person responsible. The name, reason and time are saved with this review."),
    "cd_now": ("สถานะปัจจุบัน", "Current status"),
    "cd_by": ("โดย {by} · {at}", "by {by} · {at}"),
    "cd_pick": ("ผลการตัดสินใจ", "Decision"),
    "cd_by_in": ("ชื่อผู้ตัดสินใจ", "Decided by"),
    "cd_reason_req": ("เหตุผล (จำเป็น)", "Reason (required)"),
    "cd_reason_opt": ("หมายเหตุ (ถ้ามี)", "Note (optional)"),
    "cd_wait": ("ยังมี {n} ข้อที่รอฝ่ายกฎหมายตรวจทาน", "{n} items are still waiting for legal review"),
    "cd_override": ("ยังมีประเด็นความเสี่ยงสูงที่ยังไม่ได้แก้ไข {n} ข้อ การอนุมัติให้ลงนามต้องระบุเหตุผล",
                    "{n} high-risk issues are still unresolved. Approving for signature requires a reason."),
    "cd_no_red": ("ยังไม่มีข้อเสนอแก้ไขที่ฝ่ายกฎหมายอนุมัติ", "No redline has been approved by legal yet"),
    "cd_need_reason": ("กรุณาระบุเหตุผล", "Please give a reason"),
    "cd_need_by": ("กรุณาระบุชื่อผู้ตัดสินใจ", "Please enter the name of the person deciding"),
    "cd_save": ("บันทึกการตัดสินใจ", "Save decision"),
    "ck_title": ("สิ่งที่ต้องดำเนินการก่อนบันทึกการตัดสินใจ", "What is needed before saving a decision"),
    "ck_all": ("ทุกทางเลือก", "Every decision"),
    "ck_legal": ("ฝ่ายกฎหมายตรวจทานแล้ว {d}/{n} ข้อ", "Legal has reviewed {d} of {n} items"),
    "ck_waiting": ("รอตรวจทาน", "waiting"),
    "ck_name": ("ระบุชื่อผู้ตัดสินใจ", "Enter the name of the person deciding"),
    "ck_red": ("มีข้อเสนอแก้ไขที่ฝ่ายกฎหมายอนุมัติอย่างน้อย 1 ข้อ (ขณะนี้ {n} ข้อ)",
               "At least one redline approved by legal (now {n})"),
    "ck_all_legal": ("ฝ่ายกฎหมายตรวจทานครบทุกข้อ", "Legal has reviewed every item"),
    "ck_override": ("ยังมีความเสี่ยงสูงค้างอยู่ {n} ข้อ: ต้องระบุเหตุผลในการอนุมัติ",
                    "{n} high-risk issues remain: a reason for approving is required"),
    "ck_no_high": ("ไม่มีประเด็นความเสี่ยงสูงค้างอยู่", "No unresolved high-risk issues"),
    "ck_reason": ("ระบุเหตุผลในการปฏิเสธ", "Give the reason for rejecting"),
    "ck_where": ("ข้อที่รอตรวจทานอยู่ในส่วน \"รายละเอียดรายข้อ\" ด้านบน (ข้อที่มีตัวเลือกของฝ่ายกฎหมาย)",
                 "Items waiting for review are in \"Details by rule\" above (the ones with legal options)"),
    "cd_dl": ("ดาวน์โหลดข้อเสนอแก้ไขที่อนุมัติแล้ว ({n} ข้อ)", "Download approved redlines ({n})"),
    "dec_pending": ("รอพิจารณา", "Pending"),
    "dec_sent": ("ส่งข้อเสนอแก้ไขให้คู่สัญญาแล้ว", "Redlines sent to the other party"),
    "dec_approved": ("อนุมัติให้ลงนาม", "Approved for signing"),
    "dec_rejected": ("ปฏิเสธสัญญา", "Rejected"),
    "pv_block": ("ต้องแก้ไขก่อนลงนาม", "Fix before signing"),
    "pv_warn": ("ลงนามได้หลังเจรจา", "Sign after negotiation"),
    "pv_ok": ("ลงนามได้", "May be signed"),
    "p_ai": ("ผลจาก AI", "AI verdict"),
    "p_pages": ("หน้า", "Pages"),
    "gen_pick": ("นโยบายกลางของบริษัท (เลือกเพิ่มได้)", "Company-wide rules (optional)"),
    "gen_pick_note": ("นโยบายตามประเภทสัญญาจะใช้โดยอัตโนมัติ ส่วนนโยบายกลางด้านล่างจะใช้เฉพาะข้อที่เลือก",
                      "Rules for the contract type are always used; the company-wide rules below are added only when ticked"),
    "p_version": ("ฉบับ", "Version"),
    "kind_final": ("ตรวจรอบสุดท้าย", "Final check"),
    "kind_first": ("ตรวจครั้งแรก", "First check"),
    "kind_revised": ("ฉบับแก้ไข", "Revised version"),
    "sb_title_short": ("สถานะของสัญญา · {e}", "Contract status · {e}"),
    "sb_open_short": ("เปิด", "Open"),
    "sb_open_entry": ("เปิด {e}", "Open {e}"),
    "fc_title": ("ตรวจรอบสุดท้ายก่อนลงนาม", "Final check before signing"),
    "fc_note": ("ตรวจฉบับนี้อีกครั้งด้วยวิธี Agent (ตัวตรวจซ้ำครบทุกข้อ) ด้วยกฎชุดเดิม · ราว 1–2 นาที ≈ 2 บาท · การตัดสินใจของฝ่ายกฎหมายในข้อที่ผลไม่เปลี่ยนจะคงไว้ · บันทึกเป็นรายการใหม่ในประวัติ ผลเดิมยังอยู่",
                "Check this version again with the Agent (full verifier) and the same rules · about 1–2 min, ≈ 2 baht · legal decisions are kept where the result does not change · saved as a new entry in the history; earlier results are kept"),
    "fc_run": ("ตรวจรอบสุดท้าย", "Run final check"),
    "nx_final": ("ฝ่ายกฎหมายตรวจทานครบแล้ว · ก่อนอนุมัติให้ลงนาม ให้ตรวจรอบสุดท้ายด้วยวิธี Agent (ปุ่มด้านขวา) แล้วบันทึกการตัดสินใจด้านล่าง",
                 "Legal review is complete · before approving for signature, run the final check with the Agent (button on the right), then save the decision below"),
    "nx_newer_check": ("มีผลการตรวจที่ใหม่กว่าของฉบับนี้ เปิดรายการล่าสุดในประวัติด้านล่าง",
                       "There is a newer check of this version; open the latest entry in the history below"),
    "ck_final": ("ตรวจฉบับนี้ด้วยวิธี Agent แล้ว (ปุ่ม \"ตรวจรอบสุดท้าย\" ด้านบน)",
                 "This version has been checked with the Agent (the \"Run final check\" button above)"),
    "cmp_final_title": ("ผลตรวจรอบสุดท้าย (ฉบับที่ {v}) เทียบกับการตรวจก่อนหน้า", "Final check (version {v}) compared with the previous check"),
    "cmp_before": ("ก่อนหน้า", "Before"),
    "chf_fixed": ("ผ่านในรอบนี้", "Passes now"), "chf_better": ("เบาลง", "Less severe"),
    "chf_open": ("ยังเป็นประเด็น", "Still an issue"), "chf_new": ("พบประเด็นเพิ่ม", "New issue found"),
    "chf_worse": ("รุนแรงขึ้น", "More severe"), "chf_same": ("ผ่านทั้งสองรอบ", "Passes in both"),
    "cmp_final_note": ("เอกสารเดียวกัน ตรวจซ้ำด้วยวิธี Agent · ข้อที่ผลเปลี่ยนต้องให้ฝ่ายกฎหมายตรวจทานใหม่ ข้อที่ไม่เปลี่ยนคงการตัดสินใจเดิมไว้",
                       "Same document, checked again with the Agent · items whose result changed need a new legal review; unchanged items keep their earlier decision"),
    "sb_title": ("สถานะของสัญญา · ฉบับที่ {v} จาก {n}", "Contract status · version {v} of {n}"),
    "sb_details": ("ดูรายละเอียดและหมายเหตุด้านล่าง ↓", "See details and comments below ↓"),
    "sb_next": ("ขั้นตอนถัดไป", "Next step"),
    "sb_history": ("ประวัติฉบับและการตัดสินใจ ({n} ฉบับ)", "Versions and decision history ({n})"),
    "sb_open": ("เปิดฉบับที่ {v}", "Open version {v}"),
    "tl_here": ("ฉบับที่เปิดอยู่", "open now"),
    "nx_review": ("ฝ่ายกฎหมายตรวจทานอีก {n} ข้อในส่วนรายละเอียดรายข้อ แล้วบันทึกการตัดสินใจด้านล่าง",
                  "Legal reviews {n} more items under Details by rule, then the decision is saved below"),
    "nx_decide": ("ฝ่ายกฎหมายตรวจทานครบแล้ว ผู้มีอำนาจบันทึกการตัดสินใจด้านล่าง",
                  "Legal review is complete. The person responsible saves the decision below"),
    "nx_revise": ("รอคู่สัญญาส่งฉบับแก้ไขกลับมา แล้วอัปโหลดในช่องด้านล่างเพื่อตรวจด้วยนโยบายชุดเดิม",
                  "Wait for the other party's revised version, then upload it below to check it against the same rules"),
    "nx_rejected": ("หากคู่สัญญาส่งฉบับแก้ไขมา อัปโหลดในช่องด้านล่างเพื่อตรวจใหม่ หากไม่มี ถือว่าสิ้นสุดกระบวนการ",
                    "If the other party sends a revised version, upload it below to check again; otherwise the process ends here"),
    "nx_done": ("อนุมัติให้ลงนามแล้ว ไม่มีขั้นตอนเพิ่มเติมในระบบ", "Approved for signing. No further steps in the system"),
    "nx_old": ("ฉบับนี้ไม่ใช่ฉบับล่าสุด ฉบับล่าสุดคือฉบับที่ {v}", "This is not the latest version. The latest is version {v}"),
    "rev_title": ("อัปโหลดสัญญาฉบับแก้ไข (ฉบับที่ {v})", "Upload the revised contract (version {v})"),
    "rev_note": ("ระบบจะตรวจด้วยกฎชุดเดิม แล้วเทียบผลกับฉบับก่อนหน้าทีละข้อ ประวัติการตัดสินใจเดิมยังคงอยู่",
                 "Checked with the same rules, then compared rule by rule with the previous version. Earlier decisions are kept"),
    "rev_agent": ("ตรวจด้วยวิธี Agent (นับเป็นการตรวจรอบสุดท้ายของฉบับนี้) · ราว 1–2 นาที ≈ 2 บาท",
                  "Check with the Agent (counts as this version's final check) · about 1–2 min, ≈ 2 baht"),
    "rev_agent_note": ("ฉบับก่อนตรวจด้วย Single call ตารางเทียบจึงรวมทั้งสิ่งที่คู่สัญญาแก้และความต่างของวิธีตรวจ ให้อ่านประกอบกับข้อเสนอแก้ไขที่พบในฉบับใหม่",
                       "The previous version was checked with Single call, so the comparison mixes the other party's edits with differences between the methods; read it together with the approved redlines found in the new text"),
    "rev_up": ("ไฟล์ PDF ฉบับแก้ไข", "Revised PDF"),
    "rev_title_other": ("มีฉบับแก้ไขใหม่จากคู่สัญญา? อัปโหลดฉบับที่ {v}", "New version from the other party? Upload version {v}"),
    "rev_run": ("ตรวจฉบับที่ {v}", "Check version {v}"),
    "cmp_title": ("เทียบกับฉบับก่อนหน้า: ฉบับที่ {p} → ฉบับที่ {v}", "Compared with the previous version: v{p} → v{v}"),
    "cmp_change": ("การเปลี่ยนแปลง", "Change"),
    "cmp_redline": ("ข้อเสนอแก้ไขที่อนุมัติ", "Approved redline"),
    "cmp_note": ("คำนวณด้วยโค้ด: เทียบสถานะรายข้อ และค้นหาข้อความที่เสนอแก้ในฉบับใหม่ด้วยตัวเทียบข้อความเดียวกับตัวตรวจซ้ำ (ตรง ≥ 88/100 ในฉบับใหม่ และต้องไม่ตรงกับฉบับเดิมอยู่แล้ว จึงถือว่าพบ) · คู่สัญญาอาจปรับถ้อยคำ จึงควรให้ฝ่ายกฎหมายยืนยัน",
                 "Computed in code: status per rule, and a search for each approved redline in the new text using the verifier's quote matcher (≥ 88/100 in the new text, and not already matching the old text, counts as found) · the other party may reword it, so legal should confirm"),
    "ch_fixed": ("แก้ไขแล้ว", "Fixed"), "ch_better": ("ดีขึ้น", "Improved"), "ch_open": ("ยังไม่แก้", "Still open"),
    "ch_new": ("ประเด็นใหม่", "New issue"), "ch_worse": ("แย่ลง", "Worse"), "ch_same": ("ผ่านเหมือนเดิม", "Still compliant"),
    "rl_found": ("พบในฉบับใหม่ ({s}/100)", "found in new text ({s}/100)"),
    "rl_missing": ("ไม่พบ ({s}/100)", "not found ({s}/100)"),
    "rl_unclear": ("บอกไม่ได้: ถ้อยคำใกล้ต้นฉบับเดิม (ฉบับเดิม {s0} · ฉบับใหม่ {s}) ให้ฝ่ายกฎหมายตรวจ",
                   "Can't tell: wording close to the original (old {s0} · new {s}), legal should check"),
    "p_legal": ("ฝ่ายกฎหมายตรวจทาน", "Legal review"),
    "p_decision": ("การตัดสินใจ", "Decision"),
    "seconds": ("วินาที", "s"),
    "k_total": ("หัวข้อที่ตรวจ", "Rules checked"), "k_high": ("ความเสี่ยงสูง", "High risk"),
    "k_med": ("ความเสี่ยงปานกลาง", "Medium risk"), "k_miss": ("ข้อที่ขาดหายไป", "Missing clauses"),
    "k_ver": ("ผ่านตัวตรวจซ้ำ", "Passed verifier"),
    "summary": ("สรุปสำหรับผู้บริหาร", "Executive summary"),
    "filter": ("กรองสถานะ", "Filter by status"),
    "dl_xlsx": ("ดาวน์โหลด Excel", "Download Excel"),
    "t_rule": ("กฎ", "Rule"), "t_topic": ("หัวข้อ", "Topic"), "t_status": ("สถานะ", "Status"),
    "t_risk": ("ความเสี่ยง", "Risk"), "t_ref": ("อ้างอิงในสัญญา", "Contract reference"), "t_ver": ("ตัวตรวจซ้ำ", "Verifier"),
    "details": ("รายละเอียดรายข้อ", "Details by rule"),
    "contract_text": ("ข้อความในสัญญา", "Contract text"),
    "not_found": ("ไม่พบข้อความเกี่ยวกับหัวข้อนี้ในสัญญา", "No clause on this topic was found in the contract"),
    "ver_found": ("ตัวตรวจซ้ำ: พบข้อความนี้จริงในหน้า {p} (ตรง {s}/100)", "Verifier: quote found on page {p} (match {s}/100)"),
    "ver_missing": ("ตัวตรวจซ้ำ: อ่านข้อที่เกี่ยวข้องครบแล้วก่อนสรุปว่าไม่มี", "Verifier: relevant passages were read before concluding MISSING"),
    "ver_fail": ("ตัวตรวจซ้ำไม่ผ่าน: ต้องให้คนตรวจข้อนี้เอง", "Verifier failed: a person must check this item"),
    "ver_unchecked": ("ไม่ได้ตรวจ: วิธี Single call ไม่ได้เปิดอ่านข้อที่เกี่ยวข้องก่อนสรุปว่าสัญญาไม่มีข้อนี้ จึงยืนยันไม่ได้ ควรให้คนตรวจ หรือตรวจด้วยวิธี Agent",
                      "Not checked: Single call did not read the relevant passages before concluding there is no clause, so it cannot be confirmed. A person should check it, or use the Agent method"),
    "unchecked": ("ไม่ได้ตรวจ", "Not checked"),
    "needs_review": ("ต้องให้คนตรวจ", "Needs human review"),
    "ref_none": ("ไม่พบในสัญญา", "Not found"),
    "party_none": ("ไม่ระบุในสัญญา", "Not stated in the contract"),
    "issue": ("ประเด็น", "Issue"), "action": ("สิ่งที่ต้องทำ", "Action required"),
    "redline": ("ข้อเสนอแก้ไข (redline)", "Suggested redline"),
    "hitl": ("การตรวจทานโดยฝ่ายกฎหมาย (human-in-the-loop)", "Legal review (human-in-the-loop)"),
    "r_wait": ("รอ legal อนุมัติ", "Waiting for legal"), "r_ok": ("อนุมัติข้อเสนอแก้ไข", "Approve redline"),
    "r_back": ("ส่งกลับให้ตรวจใหม่", "Send back for re-check"),
    "hitl_summary": ("ฝ่ายกฎหมาย: อนุมัติ {ok} · ส่งกลับ {back} · รออนุมัติ {wait} (จาก {n} ข้อที่ต้องตรวจทาน) · บันทึกไว้กับผลการตรวจนี้และอยู่ใน Excel",
                     "Legal: approved {ok} · sent back {back} · waiting {wait} (of {n} items to review) · saved with this review and in the Excel"),
    "hitl_note": ("เหตุผลที่ส่งกลับ / สิ่งที่ให้ AI ตรวจเพิ่ม", "Why it is sent back / what the AI should check"),
    "hitl_note_ph": ("เช่น ข้อ 11.2 มีเรื่องกฎหมายที่ใช้บังคับ ให้อ่านข้อนั้น", "e.g. section 11.2 covers governing law, read it"),
    "recheck_btn": ("ให้ AI ตรวจข้อนี้ใหม่ตามความเห็นนี้", "Re-check this item with the comment"),
    "rechecking": ("AI กำลังตรวจข้อนี้ใหม่ตามความเห็นของฝ่ายกฎหมาย ...", "The AI is re-checking this item with the legal comment ..."),
    "rechecked": ("ตรวจใหม่แล้วตามความเห็นของฝ่ายกฎหมาย ({at}): {c} · กรุณาตรวจผลใหม่และอนุมัติ",
                  "Re-checked with the legal comment ({at}): {c} · please review the new result and approve"),
    "trace_hint": ("หลังวิเคราะห์สัญญา แท็บนี้จะแสดงทุกขั้นที่ agent ทำ: ค้นอะไร อ่านข้อไหน ส่งคำตอบกี่ครั้ง และตัวตรวจซ้ำส่งกลับเพราะอะไร",
                   "After a run, this tab shows every agent step: what it searched, which passages it read, how often it submitted, and why the verifier sent answers back"),
    "loop": ("**วงจรของ agent ต่อกฎ 1 ข้อ:** ค้น (search) → อ่าน (read) → ส่งคำตอบ (submit) → ตัวตรวจซ้ำตรวจด้วยโค้ด → ไม่ผ่านส่งกลับพร้อมเหตุผล · ผ่านเข้ารายงาน",
             "**Agent loop per rule:** search → read → submit → verifier checks with code → rejected answers go back with a reason · accepted answers go into the report"),
    "m_calls": ("AI calls ทั้งหมด", "Total AI calls"), "m_wait": ("เวลารอ AI", "Time waiting for AI"),
    "m_back": ("ถูกส่งกลับโดยตัวตรวจซ้ำ", "Sent back by verifier"), "m_retry": ("Retry เพราะ Gemini ไม่ว่าง", "Retries (Gemini busy)"),
    "trace_row": ("{id} · {cat} — {n} AI calls, ส่งกลับ {r} ครั้ง", "{id} · {cat} — {n} AI calls, sent back {r} times"),
    "tj_new": ("เจอใหม่ {n}", "{n} new"), "tj_none": ("ไม่มีข้อใหม่", "nothing new"),
    "tj_repeat": ("ซ้ำ · ไม่ค้นซ้ำ", "repeat · not re-run"), "tj_pass": ("ผ่าน", "passed"),
    "tj_back": ("ส่งกลับ", "sent back"), "tj_invalid": ("รูปแบบไม่ครบ", "invalid fields"),
    "tj_cut": ("คำตอบยาวเกิน ถูกตัด", "answer cut at the cap"),
    "tj_hint": ("ระบบแนะนำให้อ่านส่วนที่ตัวตรวจซ้ำต้องการ", "the harness pointed to the passages the verifier needs"),
    "tj_sum": ("เส้นทาง {n} ขั้น · ส่งกลับ {r} ครั้ง · ค้นแล้วไม่มีข้อใหม่ {x} ครั้ง · ค้นซ้ำ {y} ครั้ง",
               "path of {n} steps · sent back {r} · searches with nothing new {x} · repeats {y}"),
    "tj_old": ("ผลรันนี้เก่ากว่าการบันทึกเส้นทาง จึงแสดงเป็นรายการ", "This run predates path recording, so it is shown as a list"),
    "lf_search": ("ค้น", "search"), "lf_read": ("อ่าน", "read"), "lf_submit": ("ส่งคำตอบ", "submit"),
    "lf_verify": ("ตัวตรวจซ้ำ (โค้ด)", "verifier (code)"), "lf_report": ("เข้ารายงาน", "into the report"),
    "lf_back": ("ไม่ผ่าน → ส่งกลับพร้อมเหตุผล (ไม่เกิน 2 ครั้ง)", "not passed → sent back with a reason (max 2)"),
    "lf_harness": ("ระบบคุมทุกขั้น: ไม่เกิน 10 ขั้นต่อกฎ · เนื้อสัญญาเป็นข้อมูล ไม่ใช่คำสั่ง · ค้นซ้ำหรือไม่มีข้อใหม่ → เตือน · คำตอบยาวเกินถูกตัด",
                   "Harness on every step: max 10 steps per rule · contract text is data, not instructions · repeated or empty searches → warned · runaway answers cut"),
    "v_ok": ("ตัวตรวจซ้ำ: ผ่าน", "Verifier: passed"), "v_score": (" (ข้อความตรง {s}/100)", " (quote match {s}/100)"),
    "v_back": ("ตัวตรวจซ้ำ: ส่งกลับ — {f}", "Verifier: sent back — {f}"),
    "vx_title": ("ตัวตรวจซ้ำ (โค้ด ไม่ใช่ AI) ตรวจคำตอบทุกข้อด้วย 2 เกณฑ์", "The verifier (code, not AI) checks every answer against 2 criteria"),
    "vx_1": ("เกณฑ์ 1 · ข้อความที่อ้างมีอยู่จริงในสัญญา", "Criterion 1 · the quoted text really is in the contract"),
    "vx_1d": ("ใช้กับคำตอบที่อ้างข้อความ (COMPLIANT / DEVIATED / VIOLATED) · เทียบข้อความที่ AI อ้างกับข้อความในสัญญา (rapidfuzz) ต้องตรงอย่างน้อย 88/100 · ผ่านแล้วได้เลขหน้าที่พบจริงเพื่อไฮไลต์ใน PDF",
              "For answers that quote the contract (COMPLIANT / DEVIATED / VIOLATED) · the quote is matched against the contract text (rapidfuzz) and must score at least 88/100 · a pass gives the real page for the PDF highlight"),
    "vx_2": ("เกณฑ์ 2 · อ่านก่อนสรุปว่า \"ไม่มี\"", "Criterion 2 · read before concluding \"no clause\""),
    "vx_2d": ("ใช้กับคำตอบ MISSING และ COMPLIANT ที่ไม่มีข้อความอ้าง · AI ต้องเปิดอ่าน (read_passage) 3 ส่วนที่เกี่ยวกับกฎนี้มากที่สุดครบก่อน ไม่ใช่ดูแค่ผลค้นหา",
              "For MISSING answers and COMPLIANT answers without a quote · the AI must have opened (read_passage) the 3 passages most related to the rule, not just looked at search results"),
    "vx_fail": ("ไม่ผ่าน → ส่งเหตุผลกลับให้ AI แก้ได้สูงสุด 2 ครั้ง → ยังไม่ผ่าน ติดป้าย \"ต้องให้คนตรวจ\" และเข้าคิวฝ่ายกฎหมาย",
                "Not passed → the reason goes back to the AI, at most twice → still not passed: marked \"needs human review\" and queued for legal"),
    "v_ok1": ("ตัวตรวจซ้ำ: ผ่านเกณฑ์ 1 · ข้อความที่อ้างตรงกับสัญญา {s}/100", "Verifier: passed criterion 1 · quote matches the contract {s}/100"),
    "v_ok2": ("ตัวตรวจซ้ำ: ผ่านเกณฑ์ 2 · อ่านส่วนที่เกี่ยวข้องครบก่อนสรุปว่าไม่มี", "Verifier: passed criterion 2 · related passages were read before concluding no clause"),
    "v_c1": ("ตัวตรวจซ้ำ: ส่งกลับ (เกณฑ์ 1) · ข้อความที่ AI อ้างตรงกับสัญญาเพียง {s}/100 (ต้องได้อย่างน้อย 88) · ให้อ่านส่วนนั้นใหม่และคัดลอกข้อความให้ตรง",
             "Verifier: sent back (criterion 1) · the quote matches the contract only {s}/100 (88 needed) · read the passage again and copy it exactly"),
    "v_c1e": ("ตัวตรวจซ้ำ: ส่งกลับ (เกณฑ์ 1) · AI ไม่ได้อ้างข้อความจากสัญญา · ให้คัดลอกประโยคจริงมาประกอบ",
              "Verifier: sent back (criterion 1) · the AI gave no quote · it must copy the actual sentence"),
    "v_c2": ("ตัวตรวจซ้ำ: ส่งกลับ (เกณฑ์ 2) · AI สรุปว่าสัญญาไม่มีข้อนี้ แต่ยังไม่ได้เปิดอ่านส่วน {ids} · ให้อ่านก่อนแล้วค่อยสรุป",
             "Verifier: sent back (criterion 2) · the AI concluded there is no clause but has not opened passages {ids} · read them first"),
    # V9 release: the verifier has checks 3-5 on top of criteria 1-2 (criterion 5 is an AI call, so the title says so)
    "vx_title9": ("ตัวตรวจซ้ำตรวจคำตอบทุกข้อด้วย 5 เกณฑ์ · เกณฑ์ 1–4 เป็นโค้ด · เกณฑ์ 5 ถาม AI แยกอีกหนึ่งครั้ง",
                  "The verifier checks every answer against 5 criteria · 1–4 are code · 5 asks the AI once more, separately"),
    "vx_2d9": ("ใช้กับคำตอบ MISSING และ COMPLIANT ที่ไม่มีข้อความอ้าง · AI ต้องเปิดอ่าน (read_passage) ทุกส่วนที่การอ่านรอบแรกทั้งฉบับชี้ไว้ และ 3 ส่วนที่เกี่ยวกับกฎนี้มากที่สุดครบก่อน · ถ้ารอบแรกพบข้อเรื่องนี้แต่ AI ตอบว่าไม่มี จะส่งกลับให้ทบทวนหนึ่งครั้ง",
               "For MISSING answers and COMPLIANT answers without a quote · the AI must have opened (read_passage) every passage the first pass over the whole contract pointed at, plus the 3 passages most related to the rule · if the first pass found a clause on the topic but the AI says there is none, it is sent back once to reconsider"),
    "vx_3": ("เกณฑ์ 3 · ข้อความที่อ้างเป็นข้อเรื่องนี้จริงไหม (AI ระบุเอง)", "Criterion 3 · is the quote itself a clause on this topic (the AI states it)"),
    "vx_3d": ("AI ต้องระบุช่อง clause_on_topic ทุกครั้ง · ถ้าบอกว่าข้อความที่อ้างไม่ใช่ข้อเรื่องนี้ โค้ดจะลบข้อความอ้างออกและใช้สถานะ \"ไม่มีข้อนี้\" ของกฎนั้น (ไม่นับเป็นการส่งกลับ)",
              "The AI must fill clause_on_topic every time · if it says the quote is not a clause on the topic, the code removes the quote and uses the rule's \"no clause\" status (not counted as a send-back)"),
    "vx_4": ("เกณฑ์ 4 · คำตอบต้องไม่ขัดกันเอง", "Criterion 4 · the answer must not contradict itself"),
    "vx_4d": ("ถ้าตอบ MISSING (ไม่มีข้อนี้) แต่ยังอ้างข้อความจากสัญญา ถือว่าขัดกัน → ส่งกลับหนึ่งครั้ง ให้ตัดสินข้อความนั้น หรือเอาข้อความอ้างออก",
              "MISSING (no clause) together with a quote from the contract is a contradiction → sent back once: judge that clause, or remove the quote"),
    "vx_5": ("เกณฑ์ 5 · ตรวจหัวข้อแยกอีกครั้ง (AI)", "Criterion 5 · a separate topic check (AI)"),
    "vx_5d": ("เมื่อคำตอบผ่านเกณฑ์ 1–4 และมีข้อความอ้าง ระบบถาม AI แยกหนึ่งครั้งสั้น ๆ โดยส่งเฉพาะข้อความที่อ้างกับนิยามหัวข้อจาก CUAD ว่า \"ข้อความนี้เป็นข้อเรื่องนี้จริงไหม\" · ถ้าไม่ใช่ → ส่งกลับหนึ่งครั้ง",
              "When an answer passes 1–4 and has a quote, one short separate AI call sees only the quote and CUAD's topic definition: \"is this text itself a clause on the topic?\" · no → sent back once"),
    "vx_fail9": ("ไม่ผ่าน → ส่งเหตุผลกลับให้ AI แก้ได้สูงสุด 4 ครั้ง → ยังไม่ผ่าน ติดป้าย \"ต้องให้คนตรวจ\" และเข้าคิวฝ่ายกฎหมาย",
                 "Not passed → the reason goes back to the AI, at most 4 times → still not passed: marked \"needs human review\" and queued for legal"),
    "lf_verify9": ("ตัวตรวจซ้ำ (โค้ด + ตรวจหัวข้อด้วย AI)", "verifier (code + AI topic check)"),
    "lf_back9": ("ไม่ผ่าน → ส่งกลับพร้อมเหตุผล (ไม่เกิน 4 ครั้ง)", "not passed → sent back with a reason (max 4)"),
    "lf_harness9": ("ระบบคุมทุกขั้น: งบ 14–20 ขั้นต่อกฎ ตามจำนวนส่วนที่ต้องอ่าน · เนื้อสัญญาเป็นข้อมูล ไม่ใช่คำสั่ง · ค้นซ้ำหรือไม่มีข้อใหม่ → เตือน · คำตอบยาวเกินถูกตัด",
                    "Harness on every step: 14–20 steps per rule, depending on how many passages must be read · contract text is data, not instructions · repeated or empty searches → warned · runaway answers cut"),
    "v_c2f": ("ตัวตรวจซ้ำ: ส่งกลับ (เกณฑ์ 2) · การอ่านรอบแรกพบข้อเรื่องนี้ในส่วน {ids} แต่ AI ตอบว่าไม่มี · ให้ทบทวนอีกครั้ง",
              "Verifier: sent back (criterion 2) · the first pass found a clause on this topic in {ids} but the AI says there is none · reconsider"),
    "v_c4": ("ตัวตรวจซ้ำ: ส่งกลับ (เกณฑ์ 4) · AI ตอบว่าไม่มีข้อนี้ แต่ยังอ้างข้อความจากสัญญา · ให้ตัดสินข้อความนั้น หรือเอาข้อความอ้างออก",
             "Verifier: sent back (criterion 4) · the AI says there is no clause but still quotes the contract · judge that clause or remove the quote"),
    "v_c5": ("ตัวตรวจซ้ำ: ส่งกลับ (เกณฑ์ 5) · การตรวจหัวข้อแยกบอกว่าข้อความที่อ้างไม่ใช่ข้อเรื่องนี้ · ให้อ้างข้อที่ตรงหัวข้อ หรือสรุปว่าไม่มี",
             "Verifier: sent back (criterion 5) · the separate topic check says the quote is not a clause on this topic · quote the right clause or conclude there is none"),
    "tj_topic": ("ตรวจหัวข้อ (AI)", "topic check (AI)"), "tj_yes": ("ใช่ข้อเรื่องนี้", "on topic"), "tj_no": ("ไม่ใช่ข้อเรื่องนี้", "not on topic"),
    "v_sent": ("ข้อความที่ส่งให้ AI: {f}", "Message sent to the AI: {f}"),
    "log": ("Log ทุก AI call (tokens / เวลา)", "Log of every AI call (tokens / time)"),
    "pm_auto": ("อัตโนมัติ: AI ระบุประเภทสัญญา แล้วใช้นโยบายของประเภทนั้น", "Automatic: AI finds the contract type, then uses that type's policy"),
    "go_policy_lib": ("จัดการคลังนโยบาย →", "Manage policy library →"),
    "go_policy_rules": ("แก้ไขกฎ →", "Edit rules →"),
    "pm_fixed": ("กำหนดเอง: ใช้ชุดกฎเดียวกับทุกสัญญา", "Manual: one fixed rule set for every contract"),
    "lib_status": ("คลังนโยบาย: {n} ประเภทมีนโยบาย · จัดการที่แท็บ **นโยบายบริษัท**",
                   "Policy library: {n} contract types have a policy · manage it in the **Company policy** tab"),
    "lib_title": ("คลังนโยบายตามประเภทสัญญา", "Policy library by contract type"),
    "lib_help": ("Agent ระบุประเภทของสัญญาก่อน แล้วตรวจด้วยกฎ **ใช้กับทุกสัญญา** + กฎของประเภทนั้น · "
                 "ถ้าประเภทนั้นยังไม่มีนโยบาย AI จะเขียนเกณฑ์ให้ (รหัส A-xx) และบันทึกเข้าคลังได้จากแดชบอร์ด",
                 "The agent first finds the contract type, then checks **All contracts** rules + that type's rules · "
                 "if a type has no policy yet, the AI writes criteria (ids A-xx) that you can save into the library from the dashboard"),
    "lib_pick": ("เลือกประเภทสัญญาที่จะแก้ไข", "Contract type to edit"),
    "lib_count": ("{n} ข้อ", "{n} rules"), "lib_none": ("ยังไม่มีนโยบาย · ถ้าตรวจสัญญาประเภทนี้ AI จะเขียนเกณฑ์ให้และบันทึกเป็นร่าง", "No policy yet · when a contract of this type is reviewed, the AI writes criteria and saves them as a draft"),
    "lib_save": ("บันทึกคลังนโยบาย", "Save policy library"), "lib_saved": ("บันทึกแล้ว", "Saved"),
    "lib_dl": ("ดาวน์โหลดคลังนโยบาย (YAML)", "Download library (YAML)"),
    "lib_upload": ("เพิ่มนโยบายจาก PDF: AI แยกเป็นกฎและจัดเข้าประเภทสัญญาให้", "Add a policy PDF: AI extracts rules and files them by contract type"),
    "lib_merge": ("แปลงและเพิ่มเข้าคลัง", "Extract and add to library"),
    "lib_merged": ("เพิ่มแล้ว: {s}", "Added: {s}"),
    "lib_cloud": ("บน Streamlit Cloud การแก้ไขจะหายเมื่อแอปรีสตาร์ท ดาวน์โหลด YAML เก็บไว้",
                  "On Streamlit Cloud edits are lost when the app restarts. Download the YAML to keep them"),
    "pb_profile": ("ระบุประเภทสัญญาและเลือกนโยบายที่ตรงประเภท ...", "Identifying the contract type and choosing its policy ..."),
    "pb_profiled": ("{type} · ทั่วไป {g} ข้อ + {src} {p} ข้อ", "{type} · {g} general + {p} {src}"),
    "src_library": ("นโยบายของประเภทนี้", "type policy"), "src_ai": ("เกณฑ์ที่ AI เขียน", "AI-written criteria"),
    "pb_criteria": ("คลังยังไม่มีนโยบายสำหรับประเภทนี้ AI กำลังเขียนเกณฑ์ ...", "No policy for this type yet, the AI is writing criteria ..."),
    "prof_title": ("ประเภทสัญญาและนโยบายที่ใช้", "Contract type and policy used"),
    "prof_type": ("ประเภทสัญญา", "Contract type"), "prof_us": ("ฝ่ายเรา", "Our company"),
    "prof_them": ("คู่สัญญา", "Other party"),
    "prof_general": ("กฎที่ใช้กับทุกสัญญา {n} ข้อ", "{n} rules for all contracts"),
    "prof_lib": ("นโยบายของ{type} {n} ข้อ", "{type} policy · {n} rules"),
    "tag_all": ("ทุกสัญญา", "all contracts"),
    "prof_ai": ("นโยบายของ{type} {n} ข้อ (AI เขียนให้ เพราะคลังยังไม่มีนโยบายของประเภทนี้)", "{type} policy · {n} rules (written by AI: no policy for this type yet)"),
    "prof_ai_note": ("เกณฑ์ A-xx ไม่ได้มาจากนโยบายบริษัท ฝ่ายกฎหมายควรตรวจก่อนบันทึกเป็นนโยบาย",
                     "A-xx criteria are not company policy yet. Legal should review them before saving"),
    "prof_save": ("บันทึกเกณฑ์เหล่านี้เป็นนโยบายของ{type}", "Save these criteria as the {type} policy"),
    "prof_saved": ("บันทึกแล้ว สัญญาประเภทนี้ครั้งถัดไปจะใช้นโยบายนี้ แก้ไขได้ที่แท็บนโยบายบริษัท",
                   "Saved. The next contract of this type uses this policy; edit it in the Company policy tab"),
    "ai_tag": ("AI เขียน", "AI-written"),
    "col_draft": ("ร่าง AI", "AI draft"),
    "col_origin": ("ที่มา", "Origin"), "col_added": ("วันที่เพิ่ม", "Added"),
    "hist_title": ("ประวัติและการใช้งานของนโยบาย", "Policy history and usage"),
    "use_title": ("การใช้งานของกฎใน{type}", "How the {type} rules were used"),
    "use_note": ("นับจากผลตรวจที่บันทึกไว้ (แท็บสัญญาทั้งหมด) · กฎที่ไม่เคยเจอปัญหาเลย หรือเจอบ่อยจนทุกสัญญาไม่ผ่าน ควรทบทวน",
                 "Counted from saved reviews (Portfolio tab) · review rules that never find anything, or that fail every contract"),
    "use_rule": ("กฎ", "Rule"), "use_n": ("ใช้ตรวจ (ฉบับ)", "Contracts"), "use_last": ("ใช้ล่าสุด", "Last used"),
    "log_title": ("บันทึกการเปลี่ยนแปลง", "Change log"), "log_empty": ("ยังไม่มีการเปลี่ยนแปลง", "No changes yet"),
    "log_when": ("เวลา", "When"), "log_action": ("การเปลี่ยนแปลง", "Change"), "log_group": ("ประเภทสัญญา", "Contract type"),
    "log_detail": ("รายละเอียด", "Detail"),
    "act_ai_draft": ("AI ร่างนโยบาย", "AI draft"), "act_pdf_import": ("นำเข้าจาก PDF", "PDF import"),
    "act_edit": ("แก้ไข", "Edit"), "act_confirm": ("ยืนยันนโยบาย", "Confirmed"),
    "col_draft_help": ("ติ๊ก = AI เขียน ยังไม่ได้ยืนยัน · เอาติ๊กออกแล้วกดบันทึกเพื่อยืนยันเป็นนโยบาย",
                       "Ticked = written by AI, not confirmed yet · untick and save to confirm it as policy"),
    "lib_draft_note": ("ประเภทนี้มีกฎที่ AI ร่างไว้ {n} ข้อ ยังไม่ได้ยืนยัน · ตรวจ แก้ หรือลบได้ในตาราง แล้วกดยืนยัน",
                       "{n} rules for this type are AI drafts, not confirmed yet · review, edit or delete them, then confirm"),
    "lib_confirm": ("ยืนยันนโยบายของประเภทนี้", "Confirm this type's policy"),
    "lib_confirmed": ("ยืนยันแล้ว", "Confirmed"),
    "prof_drafted": ("บันทึกเกณฑ์เหล่านี้เป็นร่างนโยบายของ{type}ในคลังแล้ว สัญญาประเภทนี้ครั้งถัดไปจะใช้ร่างนี้ · ตรวจ แก้ และยืนยันได้ที่แท็บนโยบายบริษัท",
                     "These criteria were saved as a draft {type} policy. The next contract of this type uses it · review, edit and confirm in the Company policy tab"),
    "prof_lib_draft": ("นโยบายของ{type} {n} ข้อ (ร่างจาก AI ยังไม่ยืนยัน)", "{type} policy · {n} rules (AI draft, not confirmed)"),
    "go_review": ("ตรวจและยืนยันนโยบาย →", "Review and confirm the policy →"),
    "how_title": ("คลังนโยบายทำงานอย่างไร", "How the policy library works"),
    "how_steps": ("Agent ระบุประเภทของสัญญาก่อน แล้วตรวจด้วยกฎ <b>ใช้กับทุกสัญญา</b> + นโยบายของประเภทนั้น|"
                  "นโยบายมาได้ 3 ทาง: นำเข้าจาก PDF นโยบายบริษัท · AI ร่างให้ (ติดป้ายร่าง AI) · แก้หรือเพิ่มเองในตาราง|"
                  "ฝ่ายกฎหมายตรวจแล้วกดยืนยัน ระบบเก็บชื่อผู้ยืนยัน วันที่ และเวอร์ชัน · แก้หลังยืนยันจะขึ้นเวอร์ชันใหม่และรอยืนยันอีกครั้ง",
                  "The agent first finds the contract type, then checks the <b>all contracts</b> rules + that type's policy|"
                  "Policies come from: a company policy PDF · AI drafts (tagged AI draft) · your own edits in the table|"
                  "Legal reviews and confirms; the name, date and version are recorded · edits after confirmation create a new version to confirm again"),
    "tb_title": ("สถานะนโยบายแต่ละประเภท", "Policy status by contract type"),
    "tb_hint": ("คลิกแถวเพื่อเปิดแก้ไขด้านล่าง", "Click a row to edit it below"),
    "tb_type": ("ประเภทสัญญา", "Contract type"), "tb_rules": ("กฎ", "Rules"), "tb_status": ("สถานะ", "Status"),
    "tb_version": ("เวอร์ชัน", "Version"), "tb_updated": ("แก้ไขล่าสุด", "Last updated"),
    "tb_by": ("ยืนยันโดย", "Confirmed by"), "tb_when": ("วันที่ยืนยัน", "Confirmed on"), "tb_used": ("ใช้ตรวจ (ฉบับ)", "Contracts"),
    "stt_none": ("– ยังไม่มี", "– none"), "stt_draft": ("ร่าง AI · รอยืนยัน", "AI draft · pending"),
    "stt_confirmed": ("✓ ยืนยันแล้ว", "✓ confirmed"), "stt_changed": ("แก้หลังยืนยัน · รอยืนยันใหม่", "edited · re-confirm"),
    "stt_unconfirmed": ("ยังไม่ได้ยืนยัน", "not confirmed"),
    "stt_changed_note": ("นโยบายนี้ถูกแก้หลังการยืนยันครั้งล่าสุด · ตรวจแล้วกดยืนยันเวอร์ชันใหม่", "This policy changed after its last confirmation · review and confirm the new version"),
    "stt_unconfirmed_note": ("นโยบายนี้ยังไม่มีผู้ยืนยัน", "Nobody has confirmed this policy yet"),
    "confirm_by": ("ชื่อผู้ยืนยัน", "Confirmed by"), "confirm_by_default": ("ฝ่ายกฎหมาย", "Legal team"),
    "fill_all": ("ให้ AI ร่างนโยบายให้ทุกประเภทที่ยังว่าง ({n} ประเภท)", "Let AI draft a policy for every empty type ({n} types)"),
    "fill_one": ("ให้ AI ร่างนโยบายสำหรับ{type}", "Let AI draft a {type} policy"),
    "filling": ("AI กำลังร่างนโยบายของ{type} ({i}/{n}) ...", "AI is drafting the {type} policy ({i}/{n}) ..."),
    "prof_not_in_lib": ("เกณฑ์ของ{type}จากการตรวจครั้งนี้ยังไม่อยู่ในคลัง (ตรวจก่อนมีการบันทึกอัตโนมัติ หรือคลังถูกรีเซ็ตเมื่อแอปรีสตาร์ท)",
                        "The {type} criteria from this review are not in the library (reviewed before auto-save, or the library reset when the app restarted)"),
    "save_and_review": ("บันทึกเป็นร่างแล้วไปตรวจ →", "Save as draft and review →"),
}

st.session_state.setdefault("lang", "th")
st.session_state.setdefault("policy_source", None)
st.session_state.setdefault("rules_df", None)
if "library" not in st.session_state:
    st.session_state.library = load_library()


def current_library() -> dict:
    """The library as edited on screen (per-type tables), falling back to the saved file."""
    lib = {}
    for g in GROUPS_TH:
        df = st.session_state.get(f"libdf_{g}")
        lib[g] = df_to_rules(df) if df is not None else st.session_state.library.get(g, [])
    return {g: v for g, v in lib.items() if v}


def reset_library_tables(lib: dict) -> None:
    st.session_state.library = lib
    for k in [k for k in st.session_state if str(k).startswith(("libdf_", "lib_editor_"))]:
        del st.session_state[k]


def t(key: str, **kw) -> str:
    s = TEXT[key][0 if st.session_state.lang == "th" else 1]
    return s.format(**kw) if kw else s


STATUS_COLOR = {"COMPLIANT": "green", "DEVIATED": "orange", "VIOLATED": "red", "MISSING": "gray"}
RISK_COLOR = {"HIGH": "red", "MEDIUM": "orange", "LOW": "gray"}
STATUS_ICON = {"COMPLIANT": "✅", "DEVIATED": "🟠", "VIOLATED": "🔴", "MISSING": "⚪"}
POLICY_SOURCES = {"src_sample_th": config.ROOT / "data" / "sample_company_policy_th.yaml", "src_upload": None}
COLS = ["use", "draft", "id", "title_th", "title", "text", "if_absent", "keywords", "origin", "added"]


def rules_to_df(rules: list[dict]) -> pd.DataFrame:
    rows = [{"use": True, "draft": bool(r.get("draft")), "id": r["id"], "title_th": r.get("title_th", ""), "title": r.get("title", ""),
             "text": " ".join(str(r.get("text", "")).split()), "if_absent": r.get("if_absent", "MISSING"),
             "keywords": ", ".join(r.get("keywords", [])), "origin": r.get("origin", ""), "added": r.get("added", "")}
            for r in rules]
    return pd.DataFrame(rows, columns=COLS)


EDITED = "เพิ่มเองในแอป"
LONG_PAGES = 30  # above this, the agent is suggested (single call was tested up to ~15 pages)


@st.cache_data(show_spinner=False, max_entries=8)
def page_count(data: bytes) -> int:
    import pymupdf
    try:
        return len(pymupdf.open(stream=data, filetype="pdf"))
    except Exception:
        return 0


def df_to_rules(df: pd.DataFrame) -> list[dict]:
    out = []
    for _, r in df.iterrows():
        if not r["use"] or not str(r["text"]).strip():
            continue
        out.append({"id": str(r["id"]).strip() or f"P-{len(out) + 1:02d}", "title": str(r["title"] or r["title_th"]),
                    "title_th": str(r["title_th"] or r["title"]), "text": str(r["text"]),
                    "if_absent": r["if_absent"] if r["if_absent"] in ("MISSING", "COMPLIANT") else "MISSING",
                    "keywords": [k.strip() for k in str(r["keywords"]).split(",") if k.strip()],
                    "origin": str(r.get("origin") or "") if str(r.get("origin") or "") not in ("", "nan", "None") else EDITED,
                    "added": str(r.get("added") or "") if str(r.get("added") or "") not in ("", "nan", "None") else today()}
                   | ({"draft": True} if r.get("draft") is True or r.get("draft") == 1 else {}))
    return out


def label_fn(lang: str):
    """Option-label function fixed to one language (so a widget's labels never change under it)."""
    i = 0 if lang == "th" else 1
    return lambda key: TEXT[key][i]


def pick(widget, name: str, options: list, **kw):
    """A choice that survives a language switch: the widget is per-language, the choice is stored separately."""
    saved = st.session_state.get(f"choice_{name}")
    idx = options.index(saved) if saved in options else 0
    val = widget(name, options, index=idx, key=f"{name}_{st.session_state.lang}", **kw)
    st.session_state[f"choice_{name}"] = val
    return val


def rule_title(r: dict) -> str:
    return r.get("title_th") if st.session_state.lang == "th" and r.get("title_th") else r.get("title", "")


# ================= sidebar =================
SIDEBAR_CSS = """<style>
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding-top: 0.75rem; padding-bottom: 0.5rem; }
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.7rem; }
section[data-testid="stSidebar"] .sbh { font-weight: 700; font-size: 1rem; margin: 0.9rem 0 0.15rem; padding-top: 0.6rem; border-top: 1px solid rgba(128,128,128,0.18); }
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] { padding: 0.5rem 0.75rem; }
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzoneInstructions"] small { display: none; }
section[data-testid="stSidebar"] [data-testid="stExpander"] summary { padding-top: 0.3rem; padding-bottom: 0.3rem; }
</style>"""
TEXT.update({  # short sidebar labels; the long ones stay for history, reports and the start tab
    "pm_auto_s": ("อัตโนมัติ", "Automatic"), "pm_fixed_s": ("กำหนดเอง", "Manual"),
    "pm_help": ("อัตโนมัติ: AI ระบุประเภทสัญญา แล้วใช้นโยบายของประเภทนั้น · กำหนดเอง: ใช้ชุดกฎเดียวกับทุกสัญญา",
                "Automatic: AI finds the contract type and uses that type's policy · Manual: one fixed rule set for every contract"),
    "m_agent_s": ("Agent", "Agent"), "m_baseline_s": ("Single call", "Single call"),
    "vision_s": ("อ่านหน้า scan ด้วย vision", "Read scanned pages (vision)"),
    "up_label": ("ไฟล์ PDF ไทยหรืออังกฤษ", "PDF in Thai or English"),
    "gen_short": ("นโยบายกลาง (เลือกเพิ่ม)", "Company-wide rules (optional)"),
})


def short_label(key: str) -> str:
    return t({"pm_auto": "pm_auto_s", "pm_fixed": "pm_fixed_s", "m_agent": "m_agent_s", "m_baseline": "m_baseline_s"}[key])


def sb_head(key: str):
    st.markdown(f'<div class="sbh">{t(key)}</div>', unsafe_allow_html=True)


with st.sidebar:
    # compact layout (22 Nov): everything fits one screen; long explanations moved to help tooltips and captions
    st.markdown(SIDEBAR_CSS, unsafe_allow_html=True)
    st.radio(t("lang"), ["th", "en"], horizontal=True, key="lang", label_visibility="collapsed",
             format_func=lambda x: {"th": "ไทย", "en": "English"}[x])

    sb_head("s_policy")
    policy_mode = pick(st.radio, "policy_mode", ["pm_auto", "pm_fixed"], format_func=short_label,
                       label_visibility="collapsed", horizontal=True, help=t("pm_help"))
    auto = policy_mode == "pm_auto"
    general_picked = []
    if auto:
        n_types = sum(bool(v) for g, v in current_library().items() if g != GENERAL)
        gen_rules = current_library().get(GENERAL, [])
        # company-wide rules, library status and the library link in one collapsed expander; title shows the count picked
        n_gen = sum(bool(st.session_state.get(f"gen_{r['id']}")) for r in gen_rules)
        with st.expander(f"{t('gen_short')} · {n_gen}/{len(gen_rules)}" if gen_rules else t("go_policy_lib"), expanded=False):
            st.caption(t("lib_status", n=n_types))
            if gen_rules:
                st.caption(t("gen_pick_note"))
                general_picked = [r["id"] for r in gen_rules
                                  if st.checkbox(f"{r['id']} · {rule_title(r)}", key=f"gen_{r['id']}", value=False)]
            st.button(t("go_policy_lib"), width="stretch", on_click=lambda: st.session_state.__setitem__("goto", "policy"))
        n_rules = 1  # the library (or the AI) always provides criteria
    else:
        src_key = pick(st.selectbox, "policy", list(POLICY_SOURCES), format_func=label_fn(st.session_state.lang), label_visibility="collapsed")
        if st.session_state.policy_source != src_key:
            path = POLICY_SOURCES[src_key]
            st.session_state.rules_df = (rules_to_df(yaml.safe_load(path.read_text(encoding="utf-8"))["rules"])
                                         if path else pd.DataFrame(columns=COLS))
            st.session_state.policy_source = src_key
        if POLICY_SOURCES[src_key] is None:
            pol = st.file_uploader(t("policy_file"), type="pdf", key="policy_pdf")
            if st.button(t("extract_btn"), disabled=pol is None, width="stretch"):
                tmp = Path(tempfile.mkdtemp()) / pol.name
                tmp.write_bytes(pol.getvalue())
                with st.spinner(t("extracting")):
                    try:
                        st.session_state.rules_df = rules_to_df(extract_rules(tmp))
                    except Exception as e:
                        st.error(f"{type(e).__name__}: {str(e)[:200]}")
        n_rules = int(st.session_state.rules_df["use"].sum()) if len(st.session_state.rules_df) else 0
        st.caption(t("rules_used", n=n_rules))
        st.button(t("go_policy_rules"), width="stretch", on_click=lambda: st.session_state.__setitem__("goto", "policy"))

    sb_head("s_contract")
    source, sample = "c_upload", None
    upload = st.file_uploader(t("up_label"), type="pdf", key="contract_pdf", help=t("up_req"))
    n_pages = page_count(upload.getvalue()) if upload is not None else 0
    if upload is not None:
        st.caption(t("up_pages", n=n_pages) + " · " + t("rec_long" if n_pages > LONG_PAGES else "rec_short"))

    sb_head("s_method")
    # Agent first = default: on 20 Nov it matched or beat single call on accuracy and was not fooled by planted
    # instructions (0/15 vs 5/15 rules), at ~38 s and under 1 baht per short contract (guide, test log tab)
    mode = pick(st.radio, "method", ["m_agent", "m_baseline"], format_func=short_label,
                label_visibility="collapsed", horizontal=True,
                help=f"Agent: {t('cap_agent')}  \nSingle call: {t('cap_single')}")
    st.caption(t("cap_agent" if mode == "m_agent" else "cap_single"))
    vision = st.toggle(t("vision_s"), value=True, help=t("vision"))
    st.caption(f"{config.MODEL} · harness {config.release_name()}")
    run = st.button(t("run"), type="primary", width="stretch",
                    disabled=n_rules == 0 or (source == "c_upload" and upload is None))


TEXT.update({
    "tab_start": ("① เริ่มต้น", "① Start"),
    "tab_dash": ("③ แดชบอร์ด", "③ Dashboard"),
    "tab_view": ("③ เปิดดูสัญญา", "③ Contract viewer"),
    "tab_trace": ("⑤ เส้นทาง Agent", "⑤ Agent trace"),
    "tab_port": ("② สัญญาทั้งหมด", "② Portfolio"),
    "tab_policy4": ("④ นโยบายบริษัท", "④ Company policy"),
    "ws_title": ("สัญญาและข้อค้นพบ", "Contract and findings"),
    "vd_block": ("ไม่แนะนำให้ลงนามจนกว่าจะแก้ไข", "Not recommended for signature until revised"),
    "vd_block_sub": ("พบประเด็นความเสี่ยงสูงที่ต้องแก้ไขก่อนลงนาม {n} ข้อ จากประเด็นที่ไม่สอดคล้องกับนโยบายทั้งหมด {m} ข้อ", "{n} high-risk issues must be resolved before signing, out of {m} issues in total"),
    "vd_warn": ("ลงนามได้ภายหลังการเจรจาแก้ไข", "May be signed after negotiated revisions"),
    "vd_warn_sub": ("พบประเด็นที่ไม่สอดคล้องกับนโยบาย {n} ข้อ โดยไม่มีประเด็นความเสี่ยงสูงที่ขัดหรือขาดหาย", "{n} issues found, none of them high-risk violations or missing clauses"),
    "vd_ok": ("สามารถลงนามได้", "May be signed"), "vd_ok_sub": ("ทุกข้อสอดคล้องกับนโยบายของบริษัท", "All rules comply with company policy"),
    "vd_unver": ("มี {n} ข้อที่ตัวตรวจซ้ำยืนยันข้อความไม่ได้ ควรให้เจ้าหน้าที่ตรวจสอบ", "{n} items could not be confirmed by the verifier and should be checked by staff"),
    "vd_fix": ("ประเด็นที่ต้องแก้ไข เรียงตามระดับความเสี่ยง", "Issues to resolve, by risk level"),
    "vd_more": ("และอีก {n} ข้อ ดูได้ในตารางด้านล่าง", "{n} more in the table below"),
    "summary_ai": ("สรุปสำหรับผู้บริหาร (เขียนโดย AI)", "Executive summary (written by AI)"),
    "run_meta": ("{mode} · {s} วินาที · {calls} AI calls · {tok} tokens · ต้นทุน ${cost} · {model}",
                 "{mode} · {s} s · {calls} AI calls · {tok} tokens · cost ${cost} · {model}"),
    "app_sub": ("ตรวจสัญญาทุกประเภทเทียบนโยบายบริษัทตามประเภทสัญญา", "Contract review against your company policy for each contract type"),
    "hdr_open": ("สัญญาที่เปิดอยู่: {name}", "Open contract: {name}"),
    "st_policy": ("นโยบาย", "Policy"), "st_contract": ("สัญญา", "Contract"),
    "st_ai": ("AI ตรวจ", "AI review"), "st_legal": ("ฝ่ายกฎหมาย", "Legal review"),
    "k_score": ("คะแนนความสอดคล้อง", "Compliance score"),
    "k_score_help": ("สัดส่วนกฎที่ผ่าน (COMPLIANT)", "Share of rules that are COMPLIANT"),
    "k_cost": ("ต้นทุนต่อสัญญา", "Cost per contract"),
    "split_title": ("ผลตรวจแยกตามสถานะ", "Findings by status"),
    "map_title": ("แผนที่สัญญา: ข้อที่ตรวจอยู่หน้าไหน", "Contract map: where each finding sits"),
    "map_note": ("แต่ละช่องคือ 1 หน้า จุดสีคือข้อที่พบในหน้านั้น ชี้เมาส์เพื่อดูชื่อ", "Each tile is a page; a dot is a finding on that page. Hover for its name"),
    "effort_title": ("แรงที่ agent ใช้ต่อกฎ", "Agent effort per rule"),
    "effort_note": ("จำนวน AI calls ต่อกฎ · ↺ = ตัวตรวจซ้ำส่งกลับ", "AI calls per rule · ↺ = sent back by the verifier"),
    "sent_back": ("ครั้งที่ถูกส่งกลับ", "send-backs"),
    "findings": ("ผลตรวจรายข้อ", "Findings"),
    "open_viewer": ("ดูในสัญญา →", "Open in contract →"),
    "v_pick": ("เลือกข้อที่ต้องการดู", "Choose a finding"),
    "v_page": ("หน้า", "Page"),
    "v_all": ("ไฮไลต์ทุกข้อในหน้านี้", "Highlight every finding on this page"),
    "v_nohl": ("ไม่พบตำแหน่งข้อความในหน้านี้ (เช่น MISSING หรือเอกสารสแกน)", "No highlight on this page (e.g. MISSING, or a scanned page)"),
    "v_none": ("วิเคราะห์สัญญาก่อน แล้วเปิดดูสัญญาพร้อมไฮไลต์ได้ที่นี่", "Analyse a contract first, then view it here with highlights"),
    "p_title": ("สัญญาที่ตรวจแล้วทั้งหมด", "All reviewed contracts"),
    "p_note": ("รวมจากทุกครั้งที่กดวิเคราะห์ (โฟลเดอร์ outputs)", "Every run saved in the outputs folder"),
    "p_empty": ("ยังไม่มีสัญญาที่ตรวจแล้ว", "No reviewed contracts yet"),
    "p_contract": ("สัญญา", "Contract"), "p_when": ("เมื่อ", "When"), "p_mode": ("วิธี", "Method"),
    "p_split": ("สถานะ", "Status split"), "p_high": ("เสี่ยงสูง", "High"), "p_miss": ("ขาด", "Missing"),
    "p_ver": ("ผ่านตัวตรวจซ้ำ", "Verified"),
    "status_names": ("ผ่าน|เบี่ยงเล็กน้อย|ขัดนโยบาย|ไม่มีข้อนี้", "Compliant|Deviated|Violated|Missing"),
    "pb_title": ("Agent กำลังตรวจสัญญา", "Agent is reviewing the contract"),
    "pb_read": ("อ่านเอกสาร: {n} หน้า · {kinds} · แบ่งได้ {p} ข้อ", "Read {n} pages · {kinds} · {p} passages"),
    "pb_reading": ("กำลังอ่านเอกสารและเลือกวิธีดึงข้อความ ...", "Reading the document and choosing how to extract each page ..."),
    "pb_wait": ("รอคิว", "waiting"), "pb_run": ("กำลังตรวจ", "checking"),
    "pb_calls": ("{n} AI calls · ส่งกลับ {r}", "{n} AI calls · sent back {r}"),
    "pb_summary": ("กำลังเขียนสรุปสำหรับผู้บริหาร ...", "Writing the executive summary ..."),
    "pb_single": ("Single call: ส่งสัญญาทั้งฉบับให้ AI ครั้งเดียว ...", "Single call: sending the whole contract in one AI call ..."),
    "xc_title": ("ข้อสังเกตข้ามข้อ ({n}) · ผลบางข้อขัดกันเอง ควรให้คนตรวจ", "Cross-check notes ({n}) · some findings disagree, a person should check"),
    "xc_note": ("AI ตรวจผลทุกข้อพร้อมกันหลังตรวจครบ โค้ดเก็บเฉพาะข้อสังเกตที่อ้างผลอย่างน้อย 2 ข้อที่มีอยู่จริง · ไม่เปลี่ยนผลตัดสิน",
                "An AI reads all findings together after the review; code keeps only notes citing at least two real findings · verdicts are not changed"),
    "resume_hint": ("กดวิเคราะห์อีกครั้งได้เลย ระบบเก็บผลของกฎที่ตรวจเสร็จแล้วไว้ จะตรวจต่อเฉพาะกฎที่เหลือ",
                    "Press analyse again: finished rules were saved, so only the remaining rules are checked."),
    "skel_hint": ("ผลจะแสดงที่นี่หลังกด **วิเคราะห์สัญญา** · ระหว่างทำงานจะเห็นความคืบหน้าของ agent ทีละข้อ",
                  "Results appear here after **Analyse contract** · while it runs you see the agent's progress rule by rule"),
    "p_open": ("ดูแดชบอร์ด", "Open dashboard"),
    "p_open_pdf": ("เปิดดูสัญญา", "View contract"),
    "p_no_pdf": ("ไม่พบไฟล์ PDF ของสัญญานี้ (อาจถูกลบเมื่อแอปรีสตาร์ท)", "The PDF for this contract was not found (it may have been removed when the app restarted)"),
    "p_pick": ("เลือกผลการวิเคราะห์เก่า", "Choose a previous review"),
    "p_search": ("ค้นหา", "Search"),
    "p_search_ph": ("ชื่อสัญญา ประเภท วิธี หรือวันที่", "Contract name, type, method or date"),
    "p_click": ("คลิกแถวเพื่อเปิด", "Click a row to open"),
    "p_type": ("ประเภท", "Type"),
    "p_policy": ("นโยบายที่ใช้", "Policy used"),
    "pol_company": ("นโยบายบริษัท", "company policy"),
    "pol_company_edit": ("นโยบายบริษัท + คนแก้", "company policy + human edits"),
    "pol_ai_draft": ("AI ร่าง (ยังไม่ยืนยัน)", "AI draft (not confirmed)"),
    "pol_ai_human": ("AI + คนตรวจแล้ว", "AI + human confirmed"),
    "pol_manual": ("ชุดกำหนดเอง", "manual rule set"),
    "pol_manual_old": ("กฎชุดเดียวทุกสัญญา", "one rule set for all"),
    "p_legend": ("คลิกที่แถวเพื่อเปิดทันที · สถานะ: {s}", "Click a row to open it · status: {s}"),
    "v_prev": ("หน้าก่อน", "Previous page"), "v_next": ("หน้าถัดไป", "Next page"),
    "v_of": ("หน้า {p} / {n}", "Page {p} / {n}"),
})
VIEWS = {"start": "tab_start", "port": "tab_port", "dash": "tab_dash", "policy": "tab_policy4", "trace": "tab_trace"}


def status_labels() -> dict:
    return dict(zip(STATUS_COLOR, t("status_names").split("|")))


def finding_page(r) -> int | None:
    if r.verified_page:
        return r.verified_page
    m = re.search(r"(?:page|หน้า|p\.)\s*(\d+)", r.finding.clause_reference, re.I)
    return int(m.group(1)) if m else None


def md_safe(s, keep_format: bool = False) -> str:
    """AI text for st.markdown. Contracts contain redactions like [***] that markdown reads as bold/italic.
    keep_format=True (executive summary) only escapes bracketed asterisks and keeps the AI's lists and bold."""
    s = s or ""
    if keep_format:
        return re.sub(r"\[(\*+)\]", lambda m: "\\[" + "\\*" * len(m.group(1)) + "\\]", s)
    return re.sub(r"([\\`*_\[\]#~|<>])", r"\\\1", s)


def short_title(title: str, n: int = 60) -> str:
    """CUAD file names end in '_EX-10.x_<id>_EX-10.x_<name>'; keep the company/date part."""
    return re.split(r"[-_]EX-", title or "")[0][:n]


def verifier_reason(v: dict) -> str:
    """Plain-language reason for a send-back, naming which of the verifier's 2 criteria failed.
    The raw feedback is English because it is written for the AI; it is shown separately."""
    fb = v.get("feedback") or ""
    if fb.startswith("A first pass"):
        ids = re.search(r"\[([^\]]*)\]", fb)
        return t("v_c2f", ids=ids.group(1).replace("'", "").replace('"', "") if ids else "")
    if fb.startswith("MISSING means"):
        return t("v_c4")
    if fb.startswith("An independent check"):
        return t("v_c5")
    if fb.startswith("Before concluding"):
        ids = re.search(r"\[([^\]]*)\]", fb)
        return t("v_c2", ids=ids.group(1).replace("'", "").replace('"', "") if ids else "")
    if fb.startswith("extracted_text is empty"):
        return t("v_c1e")
    if v.get("score") is not None:
        return t("v_c1", s=f"{v['score']:.0f}")
    return t("v_back", f=fb)


def ref_text(f) -> str:
    """Contract reference in the UI language; the model writes 'Not found' in English when there is no clause."""
    ref = (f.clause_reference or "").strip()
    return t("ref_none") if not ref or re.fullmatch(r"(?i)(not\s*found|n/?a|none|-)\.?", ref) else ref


def party_text(s) -> str:
    """Party name, or 'not stated' when the contract only has a template placeholder such as [ชื่อบริษัท / องค์กร]."""
    s = (s or "").strip()
    return t("party_none") if not s or re.fullmatch(r"[\[(<{].*[\])>}]|_+|\.+", s) else s


def review_chip(r) -> str:
    """Extra chip when the verifier failed, so a green COMPLIANT never stands alone on an unchecked finding."""
    return "" if r.verified else (" <span class='cc-chip' style='background:#fbe6e6'><i style='background:#d03b3b'>!</i>"
                                  f"{ui.esc(t('needs_review'))}</span>")


@st.cache_data(show_spinner=False, max_entries=64)
def page_png(pdf: str, page: int, highlights: tuple) -> bytes:
    return ui.render_page(pdf, page, highlights)


def saved_reports() -> list[Path]:
    files = [f for f in config.OUTPUT_DIR.glob("*.json") if not f.name.endswith(".meta.json")]
    return sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)


def load_saved(fp: Path) -> dict | None:
    """Rebuild a result (report, trace, PDF) from files written by an earlier run."""
    import pymupdf
    try:
        rep = ContractAuditReport.model_validate_json(fp.read_text(encoding="utf-8"))
    except Exception:
        return None
    meta_fp = fp.with_name(fp.stem + ".meta.json")
    meta = json.loads(meta_fp.read_text(encoding="utf-8")) if meta_fp.exists() else {}
    pdf = meta.get("pdf")
    if not pdf or not Path(pdf).exists():
        try:
            pdf = str(pdf_path(rep.contract_title + ".pdf"))
        except KeyError:
            pdf = None
    if pdf and not meta:  # runs saved before page attribution was fixed
        doc = ContractDocument(Path(pdf).stem, extract_pages(Path(pdf), use_vision=False))
        for r in rep.findings:
            if r.finding.extracted_text.strip():
                r.verified_page, r.quote_score = doc.find_quote(r.finding.extracted_text)
    trace_fp = Path(meta["trace"]) if meta.get("trace") else next(iter(sorted(config.TRACE_DIR.glob(f"*{fp.stem}*.json"))[-1:]), None)
    data = json.loads(trace_fp.read_text(encoding="utf-8")) if trace_fp and trace_fp.exists() else {}
    records = data.get("records", [])
    xlsx = fp.with_suffix(".xlsx")
    return {"report": rep, "records": records,
            "totals": data.get("totals", {"llm_calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0}),
            "xlsx": xlsx.read_bytes() if xlsx.exists() else b"", "xlsx_name": xlsx.name,
            "mode": meta.get("mode", "m_baseline" if fp.stem.endswith("baseline") else "m_agent"),
            "seconds": meta.get("seconds", sum(x.get("sec", 0) for x in records if x["type"] == "llm")),
            "lang": meta.get("lang", "th"), "pdf": pdf,
            "profile": meta.get("profile"), "criteria": meta.get("criteria") or [], "origin": meta.get("origin", ""),
            "path": str(fp), "hitl": meta.get("hitl") or {}, "decision": meta.get("decision") or {},
            "decision_log": meta.get("decision_log") or [],
            "thread": meta.get("thread") or fp.stem, "version": meta.get("version", 1),
            "parent": meta.get("parent"), "compare": meta.get("compare") or [],
            "kind": meta.get("kind", "review"), "created": meta.get("created"),
            "n_pages": meta.get("n_pages") or (len(pymupdf.open(pdf)) if pdf else 1)}


def save_hitl(res: dict, pid: str, decision: str, comment: str = "") -> None:
    """Store a legal decision with the saved run, so it survives reopening and goes into the Excel."""
    meta_fp = Path(res["path"]).with_name(Path(res["path"]).stem + ".meta.json")
    meta = json.loads(meta_fp.read_text(encoding="utf-8")) if meta_fp.exists() else {}
    meta.setdefault("hitl", {})[pid] = {"decision": decision, "comment": comment,
                                        "at": time.strftime("%Y-%m-%d %H:%M")}
    meta_fp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    res["hitl"] = meta["hitl"]


DECISION_STYLE = {"pending": ("⏳", "#6b7184", "#f1f3f8"), "sent": ("📤", "#2a54d6", "#e8eefc"),
                  "approved": ("✅", "#0a7d0a", "#e6f6e6"), "rejected": ("⛔", "#b42d2d", "#fbe6e6")}
VERDICT_ICON = {"block": "🔴", "warn": "🟠", "ok": "🟢"}


def decision_label(key: str) -> str:
    return f"{DECISION_STYLE[key][0]} {t('dec_' + key)}"


def decision_badge(key: str) -> str:
    icon, ink, bg = DECISION_STYLE[key]
    return (f"<span class='cc-chip' style='background:{bg};color:{ink};font-size:13px;padding:4px 12px'>"
            f"{icon} {ui.esc(t('dec_' + key))}</span>")


def needs_legal_one(r) -> bool:
    """A person must review: high risk, not confirmed by the verifier, or there is a redline to approve or send back."""
    f = r.finding
    return (f.risk_level == "HIGH" or not r.verified
            or (f.compliance_status != "COMPLIANT" and bool(f.suggested_redline.strip())))


def needs_legal(findings) -> list[str]:
    """Policy ids of the findings that need a legal decision."""
    return [r.finding.policy_id for r in findings if needs_legal_one(r)]


def save_decision(res: dict, decision: str, by: str, reason: str) -> None:
    """Contract-level decision by a person, saved with the run; earlier decisions are kept in a log."""
    meta_fp = Path(res["path"]).with_name(Path(res["path"]).stem + ".meta.json")
    meta = json.loads(meta_fp.read_text(encoding="utf-8")) if meta_fp.exists() else {}
    entry = {"decision": decision, "by": by, "reason": reason, "at": time.strftime("%Y-%m-%d %H:%M")}
    meta["decision"] = entry
    meta.setdefault("decision_log", []).append(entry)
    meta_fp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    res["decision"] = entry
    res["decision_log"] = meta["decision_log"]


def read_meta(fp: Path) -> dict:
    mf = fp.with_name(fp.stem + ".meta.json")
    try:
        return json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {}
    except Exception:
        return {}


def thread_versions(thread: str) -> list[tuple[int, Path, dict]]:
    """All saved versions of one contract (v1, revised v2, ...), oldest first."""
    out = [(m.get("version", 1), fp, m) for fp in saved_reports()
           for m in [read_meta(fp)] if (m.get("thread") or fp.stem) == thread]
    return sorted(out, key=lambda x: (x[0], created_at(x[1], x[2])))


def created_at(fp: Path, meta: dict) -> str:
    return meta.get("created") or time.strftime("%Y-%m-%d %H:%M", time.localtime(fp.stat().st_mtime))


def entry_label(v: int, meta: dict) -> str:
    """v1 · first check / v1 · final check / v2 · revised version."""
    if meta.get("kind") == "final":
        return f"v{v} · {t('kind_final')}"
    return f"v{v} · {t('kind_first') if v == 1 else t('kind_revised')}"


SEVERITY = {"COMPLIANT": 0, "DEVIATED": 1, "MISSING": 2, "VIOLATED": 2}


def compare_versions(old_rep, old_hitl: dict, new_rep, new_doc, old_doc=None) -> list[dict]:
    """Per rule: status in the previous version -> status now, and whether each redline legal approved
    now appears in the new text (same quote matcher as the verifier). Computed in code, saved with the run.
    A redline that already matched the OLD text (wording close to the original) cannot show adoption,
    so it is reported as unclear instead of found."""
    new_by = {r.finding.policy_id: r for r in new_rep.findings}
    rows = []
    for o in old_rep.findings:
        pid = o.finding.policy_id
        n = new_by.get(pid)
        if n is None:
            continue
        a, b = SEVERITY.get(o.finding.compliance_status, 1), SEVERITY.get(n.finding.compliance_status, 1)
        change = ("fixed" if a and not b else "better" if b < a else "open" if a and a == b
                  else "new" if not a and b else "worse" if b > a else "same")
        red, score, old_score = o.finding.suggested_redline.strip(), None, None
        if red and (old_hitl.get(pid) or {}).get("decision") == "r_ok":
            score = round(new_doc.find_quote(red)[1])
            old_score = round(old_doc.find_quote(red)[1]) if old_doc is not None else None
        rows.append({"id": pid, "topic": n.finding.clause_category, "old": o.finding.compliance_status,
                     "new": n.finding.compliance_status, "change": change, "redline_score": score, "redline_old_score": old_score})
    return rows


def redline_letter(res: dict, items) -> bytes:
    """Approved redlines as a plain list to send to the other party (in the contract's language, English)."""
    lines = [f"Proposed amendments: {res['report'].contract_title}", f"Date: {time.strftime('%d %B %Y')}", ""]
    for i, r in enumerate(items, 1):
        f = r.finding
        ref = f.clause_reference if ref_text(f) != t("ref_none") else "New clause"
        lines += [f"{i}. {f.clause_category} ({ref})", "   Proposed wording:", f"   {f.suggested_redline.strip()}", ""]
    return "\n".join(lines).encode("utf-8")


def ensure_translation(res: dict, lang: str) -> None:
    """When the UI language differs from the run's, translate the AI text once and cache it with the run.
    Only items that are new or changed (e.g. after a send-back re-check) are sent."""
    if res.get("lang", "th") == lang or not res.get("path"):
        return
    meta_fp = Path(res["path"]).with_name(Path(res["path"]).stem + ".meta.json")
    meta = json.loads(meta_fp.read_text(encoding="utf-8")) if meta_fp.exists() else {}
    cache = meta.setdefault("tr", {}).setdefault(lang, {})
    src = {"summary": res["report"].executive_summary}
    for r in res["report"].findings:
        src[f"{r.finding.policy_id}.issue"] = r.finding.issue_description
        src[f"{r.finding.policy_id}.action"] = r.finding.action_required
    todo = {k: v for k, v in src.items() if v and cache.get(k, {}).get("src") != digest(v)}
    if todo:
        trace = Trace(f"translate_{lang}_{time.strftime('%m%d-%H%M%S')}")
        with st.spinner(t("lang_busy")):
            out = translate(todo, lang, trace)
        trace.save()
        for k, v in out.items():
            cache[k] = {"src": digest(todo[k]), "text": v}
        meta_fp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    res["tr"] = {k: v["text"] for k, v in cache.items() if v.get("src") == digest(src.get(k, ""))}


def ai_text(res: dict, key: str, original: str) -> tuple[str, bool]:
    """Translated text for the current UI language if there is one, else the original."""
    if res.get("lang", "th") != st.session_state.lang and key in (res.get("tr") or {}):
        return res["tr"][key], True
    return original, False


def show_ai(res: dict, key: str, label: str, original: str) -> None:
    text, translated = ai_text(res, key, original)
    st.markdown(f"**{label}**  \n{md_safe(text)}")
    if translated:
        with st.popover(f"{t('orig')} ({'ไทย' if res.get('lang', 'th') == 'th' else 'English'})"):
            st.markdown(md_safe(original))


def on_decision(pid: str) -> None:
    res_ = st.session_state.get("result")
    if res_ and res_.get("path"):
        save_hitl(res_, pid, st.session_state[f"hitl_{pid}"], st.session_state.get(f"hitl_note_{pid}", ""))


def recheck_rule(res: dict, pid: str, comment: str) -> None:
    """Send one finding back: the agent checks that rule again, with the legal reviewer's comment as guidance."""
    rule = next((c for c in res.get("criteria", []) if c.get("id") == pid and c.get("text")), None)
    if rule is None or not res.get("pdf"):
        raise ValueError("rule or PDF not available for this run")
    doc = ContractDocument(Path(res["pdf"]).stem, extract_pages(Path(res["pdf"]), use_vision=False))
    prof = res.get("profile")
    context = ((f"Contract type: {prof['contract_type']}. Our company: {prof['our_party']}. "
                f"Other party: {prof['counterparty']}.\n") if prof else "")
    context += f"Our legal reviewer sent the previous answer back with this comment, follow it: {comment}"
    trace = Trace(f"recheck_{pid}_{time.strftime('%m%d-%H%M%S')}")
    new = check_rule(rule, doc, trace, res.get("lang", "th"), context=context)
    trace.save()
    report = res["report"]
    report.findings = [new if x.finding.policy_id == pid else x for x in report.findings]
    fp = Path(res["path"])
    save(report, fp.parent, fp.stem)
    save_hitl(res, pid, "rechecked", comment)


if "demo" in st.query_params and "result" not in st.session_state:
    for _fp in saved_reports():
        _demo = load_saved(_fp)
        if _demo and _demo["pdf"]:
            st.session_state.result = _demo
            break

res = None  # set after a run or from session

# ================= header with progress =================
_res = st.session_state.get("result")
_legal_done = bool(_res) and all(
    st.session_state.get(f"hitl_{r.finding.policy_id}",
                         (_res.get("hitl") or {}).get(r.finding.policy_id, {}).get("decision")) == "r_ok"
    for r in _res["report"].findings if needs_legal_one(r))
_steps = [(t("st_policy"), "done" if n_rules else "now"),
          (t("st_contract"), "done" if _res else ("now" if n_rules else "")),
          (t("st_ai"), "done" if _res else ""),
          (t("st_legal"), "done" if _legal_done else ("now" if _res else ""))]
# the system name stays as the title; the open contract is shown underneath
_sub = t("hdr_open", name=short_title(_res["report"].contract_title)) if _res else t("app_sub")
st.html(ui.header("Contract Compliance Agent", _sub, _steps))

_lang = st.session_state.lang
_nav_key = f"view_{_lang}"
if run or st.session_state.get("goto"):
    st.session_state[_nav_key] = {"view": "dash"}.get(st.session_state.get("goto"), st.session_state.get("goto")) or "dash"
    st.session_state.pop("goto", None)
if st.session_state.get("choice_view") not in VIEWS:
    st.session_state.choice_view = "start"
if _nav_key not in st.session_state or st.session_state[_nav_key] not in VIEWS:
    st.session_state[_nav_key] = st.session_state.get("choice_view", "start")
_fmt = label_fn(_lang)
view = st.segmented_control("nav", list(VIEWS), key=_nav_key, label_visibility="collapsed",
                            format_func=lambda v: _fmt(VIEWS[v]))
view = view or st.session_state.get("choice_view", "start")
st.session_state.choice_view = view

# ================= tab 1: start (intro + how to use) =================
START = {
    "th": {
        "hero": "ตรวจสัญญาเทียบนโยบายบริษัทด้วย AI agent",
        "lead": "อัปโหลดสัญญา PDF แล้วระบบจะระบุประเภทสัญญา เลือกนโยบายที่ตรงประเภท ตรวจทีละข้อ "
                "และบอกว่าควรลงนามหรือไม่ พร้อมไฮไลต์ข้อความจริงในสัญญาทุกข้อ",
        "stats": "สัญญาที่ตรวจแล้ว {n} ฉบับ · คลังนโยบายมี {k} ประเภท",
        "what": [("ระบุประเภทสัญญา", "AI อ่านต้นสัญญา บอกประเภท (จาก 25 ประเภทของ CUAD) ฝ่ายเรา และคู่สัญญา แล้วดึงนโยบายของประเภทนั้นจากคลัง"),
                 ("ตรวจทีละข้อ", "Agent ค้นและอ่านสัญญาเฉพาะส่วนที่เกี่ยวกับกฎแต่ละข้อ ตัวตรวจซ้ำ (โค้ด) ยืนยันว่าข้อความที่อ้างมีอยู่จริง"),
                 ("สรุปให้ตัดสินใจ", "ลงนามได้ไหม · สิ่งที่ต้องแก้เรียงตามความเสี่ยง · PDF พร้อมไฮไลต์ · ฝ่ายกฎหมายอนุมัติข้อเสี่ยงสูง")],
        "how_title": "วิธีใช้ 5 ขั้น",
        "how": [("เลือกภาษา", "แถบซ้ายบนสุด ผลที่ AI เขียนจะเป็นภาษานั้น"),
                ("เลือกนโยบาย", "<b>อัตโนมัติ</b> (แนะนำ): ใช้คลังนโยบายตามประเภทสัญญา · <b>กำหนดเอง</b>: ใช้กฎชุดเดียวกับทุกสัญญา · แก้ไขได้ที่แท็บ ④"),
                ("อัปโหลดสัญญา", "PDF ภาษาไทยหรืออังกฤษ ถ้าเป็นไฟล์สแกนหรือข้อความไทยอ่านไม่ออก ให้เปิดสวิตช์ vision"),
                ("เลือกวิธีตรวจ", "<b>Agent</b>: ตรวจละเอียดและยืนยันทุกข้อ ประมาณ 1–2 นาที · <b>Single call</b>: เรียก AI ครั้งเดียว เร็วกว่าแต่ไม่ได้ตรวจซ้ำ"),
                ("กดวิเคราะห์สัญญา", "ระหว่างทำงานจะเห็น agent ตรวจทีละข้อ เสร็จแล้วไปที่แดชบอร์ดเอง · ดาวน์โหลด Excel ได้")],
        "tabs_title": "แต่ละแท็บใช้ทำอะไร",
        "tabs": [("② สัญญาทั้งหมด", "ผลที่เคยตรวจ ค้นหาและคลิกแถวเพื่อเปิด"),
                 ("③ แดชบอร์ด", "ประเภทสัญญาและนโยบายที่ใช้ → ผลตัดสิน → สิ่งที่ต้องแก้ → สรุป → PDF ไฮไลต์ → อนุมัติ"),
                 ("④ นโยบายบริษัท", "คลังนโยบายตามประเภทสัญญา แก้ไขกฎ หรืออัปโหลด PDF นโยบายให้ AI แยกเป็นกฎ"),
                 ("⑤ เส้นทาง Agent", "ทุกขั้นที่ agent ค้น อ่าน ส่งคำตอบ และถูกตีกลับ พร้อม tokens เวลา ต้นทุน")],
        "status_title": "อ่านผลอย่างไร",
        "status": {"COMPLIANT": "เป็นไปตามนโยบาย", "DEVIATED": "มีแต่ต่างจากนโยบาย ควรเจรจา",
                   "VIOLATED": "ขัดนโยบาย ต้องแก้ก่อนลงนาม", "MISSING": "ไม่มีข้อที่นโยบายกำหนดให้ต้องมี"},
        "note": "ผลจาก AI เป็นการตรวจรอบแรก ข้อเสี่ยงสูงต้องให้ฝ่ายกฎหมายยืนยันก่อนใช้จริง",
    },
    "en": {
        "hero": "Check contracts against company policy with an AI agent",
        "lead": "Upload a contract PDF. The system finds the contract type, picks the matching policy, checks it rule by rule "
                "and tells you whether to sign, with every quote highlighted in the contract.",
        "stats": "{n} contracts reviewed · policy library covers {k} contract types",
        "what": [("Find the contract type", "The AI reads the start of the contract, names its type (one of CUAD's 25), our company and the other party, and loads that type's policy"),
                 ("Check rule by rule", "The agent searches and reads only the parts relevant to each rule. A verifier (code) confirms every quote exists"),
                 ("Decide", "Sign or not · what to fix, most severe first · highlighted PDF · legal approves high-risk items")],
        "how_title": "How to use it in 5 steps",
        "how": [("Pick a language", "Top of the sidebar. AI-written text follows it"),
                ("Choose the policy", "<b>Automatic</b> (recommended): the policy library by contract type · <b>Manual</b>: one rule set for every contract · edit in tab ④"),
                ("Upload the contract", "Thai or English PDF. For scans or unreadable Thai text, keep the vision switch on"),
                ("Choose the method", "<b>Agent</b>: thorough, every finding verified, about 1–2 minutes · <b>Single call</b>: one AI call, faster, not verified"),
                ("Press Analyse contract", "You see the agent work rule by rule, then the dashboard opens · Excel download available")],
        "tabs_title": "What each tab is for",
        "tabs": [("② Portfolio", "Every past review. Search, click a row to open it"),
                 ("③ Dashboard", "Contract type and policy → verdict → what to fix → summary → highlighted PDF → approval"),
                 ("④ Company policy", "Policy library by contract type. Edit rules or upload a policy PDF for the AI to split into rules"),
                 ("⑤ Agent trace", "Every search, read, submission and send-back, with tokens, time and cost")],
        "status_title": "How to read the results",
        "status": {"COMPLIANT": "Meets the policy", "DEVIATED": "Present but differs, negotiate",
                   "VIOLATED": "Breaks the policy, fix before signing", "MISSING": "A required clause is absent"},
        "note": "AI results are a first review. Legal must confirm high-risk items before relying on them.",
    },
}

if view == "start":
    S = START[st.session_state.lang]
    n_runs = len(saved_reports())
    n_types = sum(bool(v) for g, v in current_library().items() if g != GENERAL)
    cards = "".join(f"<div class='cc-card'><div style='font-weight:700;margin-bottom:4px'>{i}. {a}</div>"
                    f"<div class='cc-muted'>{b}</div></div>" for i, (a, b) in enumerate(S["what"], 1))
    steps = "".join(f"<div class='cc-how'><div class='cc-hown'>{i}</div><div><b>{a}</b><div class='cc-muted'>{b}</div></div></div>"
                    for i, (a, b) in enumerate(S["how"], 1))
    tabs = "".join(f"<div class='cc-iss' style='grid-template-columns:150px 1fr'><b>{a}</b><span class='cc-muted'>{b}</span></div>"
                   for a, b in S["tabs"])
    stat = "".join(f"<div style='display:flex;gap:10px;align-items:center;padding:4px 0'>{ui.chip(k)}<span>{v}</span></div>"
                   for k, v in S["status"].items())
    st.html(f"""
<div class='cc-card' style='padding:24px 26px'>
  <div style='font-size:26px;font-weight:700;line-height:1.3'>{S['hero']}</div>
  <div class='cc-muted' style='font-size:15px;margin-top:6px;max-width:820px'>{S['lead']}</div>
  <div style='margin-top:10px;font-size:13px;color:#2a54d6;font-weight:600'>{S['stats'].format(n=n_runs, k=n_types)}</div>
</div>
<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin-top:12px'>{cards}</div>
<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:12px;margin-top:12px'>
  <div class='cc-card'><div class='cc-label' style='margin-bottom:8px'>{S['how_title']}</div>{steps}</div>
  <div style='display:grid;gap:12px;align-content:start'>
    <div class='cc-card'><div class='cc-label' style='margin-bottom:4px'>{S['tabs_title']}</div>{tabs}</div>
    <div class='cc-card'><div class='cc-label' style='margin-bottom:6px'>{S['status_title']}</div>{stat}
      <div class='cc-muted' style='margin-top:8px'>{S['note']}</div></div>
  </div>
</div>""")
    b1, b2, _ = st.columns([1, 1, 2])
    b1.button(t("tab_port"), width="stretch", on_click=lambda: st.session_state.__setitem__("goto", "port"))
    b2.button(t("tab_policy4"), width="stretch", on_click=lambda: st.session_state.__setitem__("goto", "policy"))

# ================= tab 4: policy =================
def rules_editor(df: pd.DataFrame, key: str) -> pd.DataFrame:
    return st.data_editor(
        df, num_rows="dynamic", hide_index=True, width="stretch", key=key,
        column_config={
            "use": st.column_config.CheckboxColumn("use", width="small", default=True),
            "draft": st.column_config.CheckboxColumn(t("col_draft"), width="small", default=False, help=t("col_draft_help")),
            "id": st.column_config.TextColumn(t("col_id"), width="small"),
            "title_th": st.column_config.TextColumn(t("col_title") + " (TH)", width="medium"),
            "title": st.column_config.TextColumn(t("col_title") + " (EN)", width="medium"),
            "text": st.column_config.TextColumn(t("col_text"), width="large"),
            "if_absent": st.column_config.SelectboxColumn("if_absent", options=["MISSING", "COMPLIANT"], width="small"),
            "keywords": st.column_config.TextColumn(t("col_kw"), width="medium"),
            "origin": st.column_config.TextColumn(t("col_origin"), width="medium", disabled=True),
            "added": st.column_config.TextColumn(t("col_added"), width="small", disabled=True),
        })


if view == "policy" and auto:
    st.subheader(t("lib_title"))
    lib_now = current_library()
    _lang = st.session_state.lang
    st.html("<div class='cc-card'><div class='cc-label' style='margin-bottom:6px'>" + t("how_title") + "</div>"
            + "".join(f"<div class='cc-how'><div class='cc-hown'>{i}</div><div class='cc-muted'>{x}</div></div>"
                      for i, x in enumerate(t("how_steps").split("|"), 1)) + "</div>")
    meta_all = load_meta()
    runs_by_type = {}
    for _m in config.OUTPUT_DIR.glob("*.meta.json"):
        try:
            _ct = (json.loads(_m.read_text(encoding="utf-8")).get("profile") or {}).get("contract_type")
        except Exception:
            _ct = None
        if _ct:
            runs_by_type[_ct] = runs_by_type.get(_ct, 0) + 1
    status_txt = {"none": t("stt_none"), "draft": t("stt_draft"), "confirmed": t("stt_confirmed"),
                  "changed": t("stt_changed"), "unconfirmed": t("stt_unconfirmed")}
    groups = list(GROUPS_TH)
    table = pd.DataFrame([{
        t("tb_type"): type_label(g, _lang), t("tb_rules"): len(lib_now.get(g, [])),
        t("tb_status"): status_txt[group_status(lib_now.get(g, []), meta_all.get(g, {}))],
        t("tb_version"): (f"v{meta_all[g]['version']}" if g in meta_all and lib_now.get(g) else "–"),
        t("tb_updated"): meta_all.get(g, {}).get("updated", "–") if lib_now.get(g) else "–",
        t("tb_by"): meta_all.get(g, {}).get("confirmed_by", "–"),
        t("tb_when"): (meta_all[g].get("confirmed_at", "–") + (f" (v{meta_all[g]['confirmed_version']})"
                       if meta_all[g].get("confirmed_version") else "")) if g in meta_all and meta_all[g].get("confirmed_at") else "–",
        t("tb_used"): runs_by_type.get(g, 0) if g != GENERAL else sum(runs_by_type.values()),
    } for g in groups])
    st.markdown(f"**{t('tb_title')}**")
    st.caption(t("tb_hint"))
    st.session_state.setdefault("libtab_ver", 0)
    ev = st.dataframe(table, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                      key=f"libtab_{st.session_state.libtab_ver}", height=min(36 * (len(groups) + 1), 420))
    if ev and ev.selection and ev.selection.rows:
        st.session_state["choice_lib_group"] = groups[ev.selection.rows[0]]
        for _k in ("lib_group_th", "lib_group_en"):
            st.session_state.pop(_k, None)
        st.session_state.libtab_ver += 1
        st.rerun()
    empty = [g for g in GROUPS_TH if g not in (GENERAL, "Other") and not lib_now.get(g)]
    if empty and st.button(t("fill_all", n=len(empty))):
        bar = st.progress(0.0)
        lib = current_library()
        tr = Trace(f"policy_drafts_{time.strftime('%m%d-%H%M%S')}")
        for i, g in enumerate(empty, 1):
            bar.progress(i / len(empty), text=t("filling", type=type_label(g, _lang), i=i, n=len(empty)))
            try:
                lib[g] = draft_policy_for_type(g, lib, tr, _lang)
                log_change("ai_draft", g, f"{len(lib[g])} ข้อ · ร่างล่วงหน้า")
            except Exception as e:
                st.warning(f"{type_label(g, _lang)}: {type(e).__name__}")
        save_library(lib)
        reset_library_tables(lib)
        st.rerun()
    st.markdown(f"**{t('lib_pick')}**")
    group = pick(st.selectbox, "lib_group", list(GROUPS_TH), format_func=(lambda g, _l=_lang: type_label(g, _l)),
                 label_visibility="collapsed")
    if not lib_now.get(group):
        e1, e2 = st.columns([3, 1], vertical_alignment="center")
        e1.caption(t("lib_none"))
        if group != GENERAL and e2.button(t("fill_one", type=type_label(group, _lang)), width="stretch"):
            with st.spinner(t("filling", type=type_label(group, _lang), i=1, n=1)):
                lib = current_library()
                lib[group] = draft_policy_for_type(group, lib, Trace("policy_draft"), _lang)
                log_change("ai_draft", group, f"{len(lib[group])} ข้อ · ร่างล่วงหน้า")
                save_library(lib)
                reset_library_tables(lib)
            st.rerun()
    n_draft = sum(bool(r.get("draft")) for r in lib_now.get(group, []))
    g_status = group_status(lib_now.get(group, []), meta_all.get(group, {}))
    if g_status in ("draft", "changed", "unconfirmed"):
        n1, n2, n3 = st.columns([3, 1.3, 1], vertical_alignment="bottom")
        n1.warning(t("lib_draft_note", n=n_draft) if n_draft else t(f"stt_{g_status}_note"))
        by = n2.text_input(t("confirm_by"), value=t("confirm_by_default"), key=f"confirm_by_{group}")
        if n3.button(t("lib_confirm"), width="stretch", disabled=not by.strip()):
            lib = current_library()
            lib[group] = [{k: v for k, v in r.items() if k != "draft"} for r in lib.get(group, [])]
            lib = {g: renumber(v, prefix_for(g)) for g, v in lib.items()}
            save_library(lib, confirm=(group, by.strip()))
            log_change("confirm", group, f"{len(lib.get(group, []))} ข้อ · v{load_meta().get(group, {}).get('version', 1)} · โดย {by.strip()}")
            reset_library_tables(lib)
            st.toast(t("lib_confirmed"))
            st.rerun()
    key = f"libdf_{group}"
    if key not in st.session_state:
        st.session_state[key] = rules_to_df(st.session_state.library.get(group, []))
    st.session_state[key] = rules_editor(st.session_state[key], f"lib_editor_{group}")
    c1, c2 = st.columns(2)
    if c1.button(t("lib_save"), type="primary", width="stretch"):
        before = st.session_state.library
        lib = {g: renumber(v, prefix_for(g)) for g, v in current_library().items()}
        for g in sorted(set(before) | set(lib)):
            old = {r.get("title"): r for r in before.get(g, [])}
            new = {r.get("title"): r for r in lib.get(g, [])}
            added, removed = set(new) - set(old), set(old) - set(new)
            changed = [k for k in set(new) & set(old)
                       if {x: new[k].get(x) for x in ("text", "if_absent", "keywords", "draft")}
                       != {x: old[k].get(x) for x in ("text", "if_absent", "keywords", "draft")}]
            if added or removed or changed:
                log_change("edit", g, " · ".join(x for x in (
                    f"เพิ่ม {len(added)}: {', '.join(sorted(added))[:80]}" if added else "",
                    f"ลบ {len(removed)}: {', '.join(sorted(removed))[:80]}" if removed else "",
                    f"แก้ {len(changed)}: {', '.join(sorted(changed))[:80]}" if changed else "") if x))
        save_library(lib)
        reset_library_tables(lib)
        st.toast(t("lib_saved"))
        st.rerun()
    c2.download_button(t("lib_dl"), library_to_yaml(current_library()), "policy_library.yaml", width="stretch")
    st.caption(t("lib_cloud"))
    with st.expander(t("lib_upload")):
        pol = st.file_uploader(t("policy_file"), type="pdf", key="lib_policy_pdf")
        if st.button(t("lib_merge"), disabled=pol is None):
            tmp = Path(tempfile.mkdtemp()) / pol.name
            tmp.write_bytes(pol.getvalue())
            with st.spinner(t("extracting")):
                try:
                    new = [r | {"origin": f"PDF: {pol.name[:40]}", "added": today()} for r in extract_rules(tmp)]
                    lib = merge_into_library(current_library(), new)
                    save_library(lib)
                    reset_library_tables(lib)
                    added = {}
                    for r in new:
                        for g in (r.get("applies_to") or [GENERAL]):
                            added[g] = added.get(g, 0) + 1
                    for g, n in added.items():
                        log_change("pdf_import", g, f"{n} ข้อ จาก {pol.name[:40]}")
                    st.session_state.lib_msg = t("lib_merged", s=", ".join(f"{type_label(g, _lang)} {n}" for g, n in added.items()))
                    st.rerun()
                except Exception as e:
                    st.error(f"{type(e).__name__}: {str(e)[:200]}")
        if st.session_state.get("lib_msg"):
            st.success(st.session_state.lib_msg)

    st.subheader(t("hist_title"))
    st.markdown(f"**{t('use_title', type=type_label(group, _lang))}**")
    usage = rule_usage(group, lib_now.get(group, []))
    if usage:
        st.dataframe(pd.DataFrame([{
            t("use_rule"): u["title"], t("use_n"): u["n"], t("use_last"): u["last"] or "–",
            "✕ VIOLATED": u["VIOLATED"], "∅ MISSING": u["MISSING"], "~ DEVIATED": u["DEVIATED"], "✓ COMPLIANT": u["COMPLIANT"],
        } for u in usage]), hide_index=True, width="stretch")
        st.caption(t("use_note"))
    st.markdown(f"**{t('log_title')}**")
    log = read_log()
    if not log:
        st.caption(t("log_empty"))
    else:
        st.dataframe(pd.DataFrame([{
            t("log_when"): x["time"].replace("T", " "), t("log_action"): t(f"act_{x['action']}") if f"act_{x['action']}" in TEXT else x["action"],
            t("log_group"): type_label(x["group"], _lang), t("log_detail"): x.get("detail", ""),
        } for x in log]), hide_index=True, width="stretch")

if view == "policy" and not auto:
    st.subheader(t("rules_title"))
    st.caption(t("rules_help"))
    if len(st.session_state.rules_df) == 0:
        st.info(t("rules_empty"))
    edited = rules_editor(st.session_state.rules_df, "rules_editor")
    st.session_state.rules_df = edited
    st.download_button(t("dl_yaml"), rules_to_yaml(df_to_rules(edited)), "company_policy_rules.yaml")

# ================= run: live progress board =================
revise = st.session_state.pop("revise", None)  # revised version uploaded from the dashboard
if run or revise:
    parent_fp, parent_meta = None, {}
    if revise:
        pdf = Path(tempfile.mkdtemp()) / revise["name"]
        pdf.write_bytes(revise["bytes"])
        parent_fp = Path(revise["parent"])
        parent_meta = read_meta(parent_fp)
        # same rules as the previous check; a final check always uses the Agent (full verifier)
        mode = ("m_agent" if revise.get("kind") == "final" or revise.get("agent")
                else parent_meta.get("mode", mode))
        active = parent_meta.get("criteria") or []
    elif upload is not None:
        pdf = Path(tempfile.mkdtemp()) / upload.name
        pdf.write_bytes(upload.getvalue())
        active = [] if auto else df_to_rules(st.session_state.rules_df)
    else:
        pdf = pdf_path(sample)
        active = [] if auto else df_to_rules(st.session_state.rules_df)
    lang = st.session_state.lang
    trace = Trace(f"{re.sub(r'[^A-Za-z0-9]+', '_', pdf.stem)[:28]}_{time.strftime('%m%d-%H%M%S')}"
                  f"_{'agent' if mode == 'm_agent' else 'baseline'}")
    t0 = time.time()
    board = st.empty()
    prog = {"read": t("pb_reading"), "foot": "",
            "rows": {r["id"]: {"title": rule_title(r), "state": "wait", "tools": [], "chip": "", "note": t("pb_wait")}
                     for r in active}}

    def draw():
        board.html(ui.progress_board(t("pb_title"), prog["read"], list(prog["rows"].items()), prog["foot"],
                                     time.time() - t0))

    def on_step(rule):
        prog["rows"][rule["id"]].update(state="run", note=t("pb_run"))
        draw()

    def on_tool(rule, call):
        prog["rows"][rule["id"]]["tools"].append(call)
        draw()

    def on_done(rule, r):
        row = prog["rows"][rule["id"]]
        row.update(state="done", chip=ui.chip(r.finding.compliance_status) + " " + ui.risk_chip(r.finding.risk_level),
                   note=t("pb_calls", n=r.steps, r=r.rejections))
        if all(v["state"] == "done" for v in prog["rows"].values()):  # rules finish in any order (parallel)
            prog["foot"] = t("pb_summary")
        draw()

    try:
        draw()
        pages = extract_pages(pdf, use_vision=vision, trace=trace)
        doc = ContractDocument(pdf.stem, pages)
        kinds = {k: sum(p.kind == k for p in pages) for k in ("text", "table", "scan", "pymupdf", "vision")}
        prog["read"] = t("pb_read", n=len(pages), kinds=", ".join(f"{k} {v}" for k, v in kinds.items() if v),
                         p=len(doc.passages))
        draw()
        profile, origin, context = None, "", ""
        if revise:
            pp = parent_meta.get("profile")
            origin = parent_meta.get("origin", "")
            if pp:
                context = (f"Contract type: {pp['contract_type']}. Our company: {pp['our_party']}. "
                           f"Other party: {pp['counterparty']}.")
        elif auto:
            prog["foot"] = t("pb_profile")
            draw()
            profile = profile_contract(doc, trace, lang)
            lib = current_library()
            if not lib.get(profile.contract_type):
                prog["foot"] = t("pb_criteria")
                draw()
            active, origin = criteria_for(profile, lib, trace, lang, general_ids=general_picked)
            if origin == "ai":  # keep them as a DRAFT policy for this type; a person confirms or edits later
                src_name = doc.title.split("-EX-")[0][:40]
                lib[profile.contract_type] = renumber(
                    [{k: r[k] for k in ("title", "title_th", "text", "if_absent", "keywords")}
                     | {"draft": True, "origin": f"AI ร่างจากสัญญา {src_name}", "added": today()}
                     for r in active if r["source"] == "ai"], prefix_for(profile.contract_type))
                save_library(lib)
                log_change("ai_draft", profile.contract_type,
                           f"{len(lib[profile.contract_type])} ข้อ จากสัญญา {src_name}")
                reset_library_tables(lib)
            context = context_line(profile)
            prog["read"] += " · " + t("pb_profiled", type=type_label(profile.contract_type, lang),
                                      g=sum(r["source"] == "general" for r in active),
                                      p=sum(r["source"] != "general" for r in active), src=t(f"src_{origin}"))
            prog["rows"] = {r["id"]: {"title": rule_title(r) + (f" · {t('ai_tag')}" if r["source"] == "ai" else ""),
                                      "state": "wait", "tools": [], "chip": "", "note": t("pb_wait")} for r in active}
            prog["foot"] = ""
            draw()
        if mode == "m_agent":
            report = review(doc, active, trace, lang=lang, on_step=on_step, on_tool=on_tool, on_done=on_done,
                            context=context, resume=True)  # stopped by an outage: running again skips finished rules
        else:
            prog["foot"] = t("pb_single")
            draw()
            report = review_single_call(pdf, doc, active, trace, lang=lang, context=context)
    except Exception as e:
        st.error(f"{type(e).__name__}: {str(e)[:300]}")
        if mode == "m_agent":
            st.info(t("resume_hint"))
        st.stop()
    seconds = time.time() - t0
    js, xlsx = save(report, config.OUTPUT_DIR, trace.run_name)
    trace_fp = trace.save()
    (config.OUTPUT_DIR / "pdfs").mkdir(exist_ok=True)
    kept_pdf = config.OUTPUT_DIR / "pdfs" / f"{trace.run_name}.pdf"
    shutil.copy(pdf, kept_pdf)
    version_info = {"thread": trace.run_name, "version": 1}
    if revise:
        parent_rep = ContractAuditReport.model_validate_json(parent_fp.read_text(encoding="utf-8"))
        old_doc = (ContractDocument("prev", extract_pages(Path(parent_meta["pdf"]), use_vision=False))
                   if parent_meta.get("pdf") and Path(parent_meta["pdf"]).exists() else None)
        if revise.get("kind") == "final":
            # same document, checked again with the Agent: same version number, recorded as its own entry.
            # Legal decisions carry over only where the finding's status did not change.
            prev_status = {r.finding.policy_id: r.finding.compliance_status for r in parent_rep.findings}
            carried = {pid: {**h, "carried": True} for pid, h in (parent_meta.get("hitl") or {}).items()
                       if any(r.finding.policy_id == pid and r.finding.compliance_status == prev_status.get(pid)
                              for r in report.findings)}
            version_info = {"thread": parent_meta.get("thread") or parent_fp.stem,
                            "version": parent_meta.get("version", 1), "parent": str(parent_fp), "kind": "final",
                            "compare": compare_versions(parent_rep, {}, report, doc), "hitl": carried}
        else:
            version_info = {"thread": parent_meta.get("thread") or parent_fp.stem,
                            "version": parent_meta.get("version", 1) + 1, "parent": str(parent_fp),
                            "compare": compare_versions(parent_rep, parent_meta.get("hitl") or {}, report, doc,
                                                        old_doc=old_doc)}
    (config.OUTPUT_DIR / f"{trace.run_name}.meta.json").write_text(json.dumps(
        {"mode": mode, "lang": lang, "seconds": seconds, "n_pages": len(pages), "pdf": str(kept_pdf),
         "trace": str(trace_fp), "model": config.MODEL, "created": time.strftime("%Y-%m-%d %H:%M"),
         "profile": profile.model_dump() if profile else parent_meta.get("profile"), "origin": origin,
         "policy_name": parent_meta.get("policy_name") if revise else (
             type_label(profile.contract_type, "th") if profile else t(st.session_state.policy_source or "src_upload")),
         "criteria": active} | version_info,
        ensure_ascii=False), encoding="utf-8")
    for k in [k for k in st.session_state if str(k).startswith(("hitl_", "vp_", "cd_"))]:
        del st.session_state[k]
    st.session_state.result = load_saved(js)
    st.session_state.scroll_top = True
    st.rerun()

res = st.session_state.get("result")


def scroll_to_top_once() -> None:
    """Streamlit keeps the scroll position across reruns; after a run or opening a contract, start at the top."""
    if st.session_state.pop("scroll_top", False):
        components.html("<script>const d = window.parent.document;"
                        "[d.querySelector('[data-testid=\"stMain\"]'), d.querySelector('section.main'),"
                        " d.scrollingElement].forEach(e => e && e.scrollTo({top: 0}));</script>", height=0)


def open_run(fp: Path) -> None:
    loaded = load_saved(fp)
    if loaded:
        for k in [k for k in st.session_state if str(k).startswith(("hitl_", "vp_", "cd_"))]:
            del st.session_state[k]
        st.session_state.result = loaded
        st.session_state.scroll_top = True


def status_box(res: dict, findings) -> None:
    """Right-hand panel at the top of the dashboard: decision, next step, the one action that fits, and history."""
    versions = thread_versions(res["thread"])
    latest = max([v for v, _, _ in versions] or [res["version"]])
    cur = res.get("decision") or {}
    key = cur.get("decision", "pending")
    icon, ink, bg = DECISION_STYLE[key]
    hitl = res.get("hitl") or {}
    waiting = sum((hitl.get(p) or {}).get("decision") not in ("r_ok", "r_back") for p in needs_legal(findings))
    is_last = not versions or str(versions[-1][1]) == res["path"]
    agent_checked = res.get("kind") == "final" or res.get("mode") == "m_agent"
    if res["version"] < latest:
        nxt = t("nx_old", v=latest)
    elif not is_last:
        nxt = t("nx_newer_check")
    elif key == "pending" and not waiting and not agent_checked:
        nxt = t("nx_final")
    else:
        nxt = {"pending": t("nx_review", n=waiting) if waiting else t("nx_decide"),
               "sent": t("nx_revise"), "rejected": t("nx_rejected"), "approved": t("nx_done")}[key]
    who = (f"<div class='cc-muted' style='margin-top:4px'>{ui.esc(t('cd_by', by=cur['by'], at=cur['at']))}</div>"
           if cur else "")
    why = (f"<div style='margin-top:6px;padding:8px 12px;background:#fff;border-radius:8px'>“{ui.esc(cur['reason'])}”</div>"
           if cur.get("reason") else "")
    st.html(f"<div class='cc-card' style='border-left:6px solid {ink};background:{bg};margin-bottom:8px'>"
            f"<div class='cc-label'>{t('sb_title_short', e=entry_label(res['version'], res))}</div>"
            f"<div style='margin:8px 0 0'>{decision_badge(key)}</div>{who}{why}"
            f"<div style='margin-top:10px'><b>{t('sb_next')}:</b> {ui.esc(nxt)}</div>"
            f"<div style='margin-top:6px'><a href='#decision' style='font-size:13px'>{t('sb_details')}</a></div></div>")

    # the one action that fits where the contract is
    can_revise = is_last and key in ("sent", "rejected")
    can_final = is_last and key == "pending" and not waiting and not agent_checked \
        and bool(res.get("pdf")) and Path(res["pdf"]).exists()
    if can_final:
        with st.container(border=True):
            st.markdown(f"**{t('fc_title')}**")
            st.caption(t("fc_note"))
            if st.button(t("fc_run"), type="primary", key="final_check"):
                # name the file after the contract, not the stored copy, so the title stays the contract's own
                st.session_state.revise = {"bytes": Path(res["pdf"]).read_bytes(),
                                           "name": f"{res['report'].contract_title}.pdf",
                                           "parent": res["path"], "kind": "final"}
                st.rerun()
    def revised_upload(title: bool) -> None:
        if title:
            st.markdown(f"**{t('rev_title', v=latest + 1)}**")
        st.caption(t("rev_note"))
        up = st.file_uploader(t("rev_up"), type="pdf", key=f"rev_pdf_{res['thread']}", label_visibility="collapsed")
        use_agent = st.checkbox(t("rev_agent"), value=True, key=f"rev_agent_{res['thread']}")
        if use_agent and res.get("mode") != "m_agent":
            st.caption(t("rev_agent_note"))
        if st.button(t("rev_run", v=latest + 1), type="primary", disabled=up is None):
            st.session_state.revise = {"bytes": up.getvalue(), "name": up.name, "parent": res["path"],
                                       "agent": use_agent}
            st.rerun()

    if can_revise:  # after "rejected" / "redlines sent" the revised version is the expected next step
        with st.container(border=True):
            revised_upload(title=True)
    elif is_last and key == "pending":  # the other party may send a new version before a decision is made
        with st.expander(t("rev_title_other", v=latest + 1)):
            revised_upload(title=False)

    # history: newest first, one line per check, open any earlier one
    with st.expander(t("sb_history", n=len(versions)), expanded=False):
        for i, (v, fp, m) in reversed(list(enumerate(versions))):
            d = (m.get("decision") or {}).get("decision", "pending")
            try:
                lvl = ui.verdict_level(ContractAuditReport.model_validate_json(fp.read_text(encoding="utf-8")).findings)
                verdict = f"{VERDICT_ICON[lvl]} {t('pv_' + lvl)}"
            except Exception:
                verdict = ""
            mode_l = "Agent" if m.get("mode") == "m_agent" else "Single call"
            here = str(fp) == res["path"]
            log = m.get("decision_log") or []
            hist = "".join(f"<div class='cc-muted' style='margin-left:14px'>{DECISION_STYLE[e['decision']][0]} "
                           f"{ui.esc(t('dec_' + e['decision']))} · {ui.esc(e['by'])} · {ui.esc(e['at'])}"
                           + (f" · “{ui.esc(e['reason'])}”" if e.get("reason") else "") + "</div>" for e in log)
            h1, h2 = st.columns([4, 1], vertical_alignment="center")
            h1.html(f"<div><b>{ui.esc(entry_label(v, m))}</b>"
                    + (f" <span style='color:{ink};font-weight:600'>◀ {t('tl_here')}</span>" if here else "")
                    + f"<div class='cc-muted'>{ui.esc(created_at(fp, m))} · {mode_l} · {ui.esc(verdict)} · "
                    f"{DECISION_STYLE[d][0]} {ui.esc(t('dec_' + d))}</div>{hist}</div>")
            if not here:
                h2.button(t("sb_open_short"), key=f"open_entry_{i}", on_click=open_run, args=(fp,), width="stretch")


CHANGE_STYLE = {"fixed": ("✅", "#0a7d0a"), "better": ("⬆", "#2a54d6"), "open": ("🔁", "#c2410c"),
                "new": ("🆕", "#b42d2d"), "worse": ("⬇", "#b42d2d"), "same": ("·", "#8a8f9c")}


def compare_section(res: dict) -> None:
    rows = res["compare"]
    final = res.get("kind") == "final"
    prev = res["version"] if final else res["version"] - 1
    cnt = {k: sum(r["change"] == k for r in rows) for k in CHANGE_STYLE}
    pre = "chf_" if final else "ch_"  # same document: the check changed, not the contract
    head = " · ".join(f"{CHANGE_STYLE[k][0]} {t(pre + k)} {cnt[k]}" for k in CHANGE_STYLE if cnt[k])
    body = ""
    for r in rows:
        ic, ink = CHANGE_STYLE[r["change"]]
        s = r["redline_score"]
        s0 = r.get("redline_old_score")
        red = ("–" if s is None else
               f"<span style='color:#8a5a00'>? {t('rl_unclear', s=s, s0=s0)}</span>" if s0 is not None and s0 >= 88 else
               f"<span style='color:#0a7d0a'>✓ {t('rl_found', s=s)}</span>" if s >= 88 else
               f"<span style='color:#c2410c'>✕ {t('rl_missing', s=s)}</span>")
        body += (f"<tr><td><b>{ui.esc(r['id'])}</b></td><td>{ui.esc(r['topic'])}</td><td>{ui.chip(r['old'])}</td>"
                 f"<td>{ui.chip(r['new'])}</td><td style='color:{ink};font-weight:600'>{ic} {t(pre + r['change'])}</td>"
                 f"<td>{red}</td></tr>")
    title = t("cmp_final_title", v=res["version"]) if final else t("cmp_title", p=prev, v=res["version"])
    c_old, c_new = (t("cmp_before"), t("kind_final")) if final else (f"v{prev}", f"v{res['version']}")
    red_head = "" if final else f"<th>{t('cmp_redline')}</th>"
    if final:
        body = body.replace("<td>–</td></tr>", "</tr>")
    st.html(f"<div class='cc-card' style='margin-bottom:10px'><div class='cc-label'>{title}</div>"
            f"<div style='margin:6px 0 8px'>{head}</div><table class='cc-table'><tr><th>{t('t_rule')}</th>"
            f"<th>{t('t_topic')}</th><th>{c_old}</th><th>{c_new}</th><th>{t('cmp_change')}</th>"
            f"{red_head}</tr>{body}</table>"
            f"<div class='cc-muted' style='margin-top:6px'>{t('cmp_final_note') if final else t('cmp_note')}</div></div>")


# ================= contract workspace (PDF + findings), shown inside the dashboard =================
def contract_workspace(res: dict) -> None:
    if not res.get("pdf") or not Path(res["pdf"]).exists():
        st.caption(t("p_no_pdf"))
        return
    findings = res["report"].findings
    n_pages = res.get("n_pages") or 1
    left, mid, right = st.columns([1.05, 3.1, 1.45])
    with left:
        ids = [r.finding.policy_id for r in findings]
        sel = st.radio(t("v_pick"), ids, key="viewer_pick",
                       format_func=lambda i: next(f"{STATUS_ICON[r.finding.compliance_status]} {i} · "
                                                  f"{r.finding.clause_category}" for r in findings
                                                  if r.finding.policy_id == i))
        chosen = next(r for r in findings if r.finding.policy_id == sel)
        default_page = finding_page(chosen) or 1
        pkey = f"vp_{sel}"
        st.session_state.setdefault(pkey, min(default_page, n_pages))
        b1, b2, b3 = st.columns([1, 2.2, 1], vertical_alignment="center")
        b1.button("‹", key="pg_prev", help=t("v_prev"), disabled=st.session_state[pkey] <= 1, width="stretch",
                  on_click=lambda: st.session_state.__setitem__(pkey, st.session_state[pkey] - 1))
        b3.button("›", key="pg_next", help=t("v_next"), disabled=st.session_state[pkey] >= n_pages, width="stretch",
                  on_click=lambda: st.session_state.__setitem__(pkey, st.session_state[pkey] + 1))
        page = st.session_state[pkey]
        b2.html(f"<div style='text-align:center;font-weight:600'>{t('v_of', p=page, n=n_pages)}</div>")
        show_all = st.toggle(t("v_all"), value=True)
    with mid:
        targets = [r for r in findings if finding_page(r) == page and (show_all or r is chosen)]
        hl = tuple((r.finding.extracted_text, r.finding.compliance_status, r.finding.policy_id) for r in targets)
        st.image(page_png(res["pdf"], int(page), hl), width="stretch")
        if not any(h[0] for h in hl):
            st.caption(t("v_nohl"))
    with right:
        f = chosen.finding
        st.html(f"<div class='cc-card'><div class='cc-label'>{ui.esc(f.policy_id)} · {ui.esc(f.clause_category)}</div>"
                f"<div style='margin:8px 0'>{ui.chip(f.compliance_status)} {ui.risk_chip(f.risk_level)}{review_chip(chosen)}</div>"
                f"<div class='cc-muted'>{ui.esc(ref_text(f))}</div></div>")
        show_ai(res, f"{f.policy_id}.issue", t("issue"), f.issue_description)
        show_ai(res, f"{f.policy_id}.action", t("action"), f.action_required)
        if f.suggested_redline:
            st.markdown(f"**{t('redline')}**")
            st.code(f.suggested_redline, language=None, wrap_lines=True)



# ================= tab 2: dashboard =================
if view == "dash":
    if not res:
        st.html(ui.skeleton([t("k_score"), t("k_high"), t("k_miss"), t("k_ver"), t("k_cost")],
                            [t("split_title"), t("map_title"), t("effort_title")]))
        st.info(t("skel_hint"))
    else:
        report, totals = res["report"], res["totals"]
        c = report.counts
        findings = report.findings
        n = len(findings) or 1
        if res.get("lang", "th") != st.session_state.lang:
            try:
                ensure_translation(res, st.session_state.lang)
                st.caption("🌐 " + t("lang_note"))
            except Exception:
                res["tr"] = {}
                st.warning(t("lang_fail"), icon="🌐")
        scroll_to_top_once()
        ai_ids = {x["id"] for x in res.get("criteria", []) if x.get("source") == "ai"}
        prof = res.get("profile")
        top_l, top_r = st.columns([3, 2], gap="medium") if prof else (st.container(), st.container())
        with top_r:
            status_box(res, findings)
        with top_l:
            if prof:
                _l = st.session_state.lang
                th = _l == "th"
                name = lambda x: (x.get("title_th") if th and x.get("title_th") else x.get("title")) or ""
                ctype = prof["contract_type"]
                tname = type_label(ctype, _l)
                crit = res.get("criteria", [])
                gen = [x for x in crit if x.get("source") == "general"]
                spec = [x for x in crit if x.get("source") in ("library", "ai")]
                items = lambda xs, note, tag="": "".join(
                    f"<li><b>{ui.esc(x['id'])}</b> {ui.esc(name(x))}"
                    + (f" <span class='cc-tagall'>{tag}</span>" if tag else "")
                    + (f" — <span class='cc-muted'>{ui.esc(x.get('why') or '')}</span>" if note else "") + "</li>" for x in xs)
                n_all = len(spec) + len(gen)
                spec_head = (t("prof_ai", type=tname, n=n_all) if res.get("origin") == "ai"
                             else t("prof_lib_draft", type=tname, n=n_all) if any(x.get("draft") for x in spec)
                             else t("prof_lib", type=tname, n=n_all))
                st.html(
                    f"<div class='cc-card'><div class='cc-label'>{t('prof_title')}</div>"
                    f"<div style='display:flex;flex-wrap:wrap;gap:6px 28px;margin:6px 0 4px'>"
                    f"<div><span class='cc-muted'>{t('prof_type')}</span><br><b>{ui.esc(tname)}</b></div>"
                    f"<div><span class='cc-muted'>{t('prof_us')}</span><br><b>{ui.esc(party_text(prof['our_party']))}</b></div>"
                    f"<div><span class='cc-muted'>{t('prof_them')}</span><br><b>{ui.esc(party_text(prof['counterparty']))}</b></div></div>"
                    f"<div class='cc-muted' style='margin-bottom:8px'>{ui.esc(prof['subject'])}</div>"
                    f"<div><b>{spec_head}</b><ul style='margin:4px 0;columns:2 340px;column-gap:28px'>"
                    f"{items(spec, res.get('origin') == 'ai')}{items(gen, False, t('tag_all'))}</ul>"
                    + (f"<div class='cc-muted'>{t('prof_ai_note')}</div>" if res.get("origin") == "ai" else "")
                    + "</div></div>")
                if res.get("origin") == "ai" or any(x.get("draft") for x in spec):
                    in_library = bool(current_library().get(ctype))
                    d1, d2 = st.columns([3, 1], vertical_alignment="center")
                    if in_library:
                        d1.info(t("prof_drafted", type=tname) if res.get("origin") == "ai" else t("lib_draft_note", n=len(spec)))
                        go = d2.button(t("go_review"), width="stretch")
                    else:
                        # e.g. a run from before auto-save, or the cloud app restarted and reset the library
                        d1.warning(t("prof_not_in_lib", type=tname))
                        go = d2.button(t("save_and_review"), type="primary", width="stretch")
                        if go:
                            lib = current_library()
                            src_name = res["report"].contract_title.split("-EX-")[0][:40]
                            lib[ctype] = renumber(
                                [{k: x[k] for k in ("title", "title_th", "text", "if_absent", "keywords") if k in x}
                                 | {"draft": True, "origin": f"AI ร่างจากสัญญา {src_name}", "added": today()} for x in spec],
                                prefix_for(ctype))
                            save_library(lib)
                            reset_library_tables(lib)
                            log_change("ai_draft", ctype, f"{len(spec)} ข้อ จากสัญญา {src_name} (บันทึกจากแดชบอร์ด)")
                    if go:
                        st.session_state["choice_lib_group"] = ctype
                        for _k in ("lib_group_th", "lib_group_en"):  # let pick() re-create the dropdown on this type
                            st.session_state.pop(_k, None)
                        st.session_state.goto = "policy"
                        st.rerun()

        counts = {s: sum(r.finding.compliance_status == s for r in findings) for s in STATUS_COLOR}
        level = ui.verdict_level(findings)
        open_issues = [r for r in findings if r.finding.compliance_status != "COMPLIANT"]
        n_block = sum(r.finding.risk_level == "HIGH" and r.finding.compliance_status in ("VIOLATED", "MISSING")
                      for r in findings)
        sub = {"block": t("vd_block_sub", n=n_block, m=len(open_issues)),
               "warn": t("vd_warn_sub", n=len(open_issues)), "ok": t("vd_ok_sub")}[level]
        unverified = c["total"] - c["verified"]
        if unverified:
            sub += " · " + t("vd_unver", n=unverified)
        st.html(ui.verdict_panel(
            level, t(f"vd_{level}"), sub, counts, status_labels(),
            [(r.finding.policy_id, r.finding.clause_category, r.finding.compliance_status, r.finding.risk_level,
              ai_text(res, f"{r.finding.policy_id}.action", r.finding.action_required)[0], ref_text(r.finding))
             for r in open_issues],
            t("vd_fix"), t("vd_more")))
        if res.get("compare"):  # after the verdict: the verdict is what people must see first
            compare_section(res)
        with st.expander(t("summary_ai"), expanded=True):
            summ, summ_tr = ai_text(res, "summary", report.executive_summary)
            st.markdown(md_safe(summ, keep_format=True))
            if summ_tr:
                with st.popover(t("orig")):
                    st.markdown(md_safe(report.executive_summary, keep_format=True))
        if getattr(report, "cross_checks", None):  # V6 cross-check reviewer: shown, never changes a verdict
            with st.expander(t("xc_title", n=len(report.cross_checks)), expanded=True):
                st.caption(t("xc_note"))
                for n in report.cross_checks:
                    st.markdown(f"- **{' ↔ '.join(n.finding_ids)}** · {md_safe(n.problem)}")
        st.caption(t("run_meta", mode=t(res["mode"]), s=f"{res['seconds']:.0f}", calls=totals["llm_calls"],
                     tok=f"{totals['tokens_in'] + totals['tokens_out']:,}", cost=f"{totals['cost_usd']:.3f}",
                     model=config.MODEL))
        st.subheader(t("ws_title"))
        contract_workspace(res)

        counts = {s: sum(r.finding.compliance_status == s for r in findings) for s in STATUS_COLOR}
        a, b = st.columns([1, 1])
        a.html(ui.status_split(counts, status_labels(), t("split_title")))
        a.html(ui.effort_bars([(f"{r.finding.policy_id} {r.finding.clause_category}"[:34], r.steps, r.rejections)
                               for r in findings], t("effort_title"), t("effort_note"), t("sent_back")))
        marks = [(finding_page(r), r.finding.compliance_status, f"{r.finding.policy_id} {r.finding.clause_category}")
                 for r in findings if finding_page(r)]
        b.html(ui.page_map(res.get("n_pages") or max([m[0] for m in marks] + [1]), marks, t("map_title"), t("map_note")))

        st.subheader(t("findings"))
        f1, f2 = st.columns([3, 1])
        show = f1.multiselect(t("filter"), list(STATUS_COLOR), default=list(STATUS_COLOR))
        f2.download_button(t("dl_xlsx"), excel_bytes(res["report"], res.get("hitl"), res), res["xlsx_name"], width="stretch")  # noqa
        rows = "".join(
            f"<tr><td><b>{ui.esc(r.finding.policy_id)}</b></td><td>{ui.esc(r.finding.clause_category)}"
            f"{' <span class=cc-muted>· ' + t('ai_tag') + '</span>' if r.finding.policy_id in ai_ids else ''}</td>"
            f"<td>{ui.chip(r.finding.compliance_status)}{review_chip(r)}</td><td>{ui.risk_chip(r.finding.risk_level)}</td>"
            f"<td class='cc-muted'>{ui.esc(ref_text(r.finding))}</td>"
            f"<td>{'✓ p.' + str(r.verified_page) if r.verified and r.verified_page else ('✓' if r.verified else ('– ' + t('unchecked') if r.unchecked else '✕'))}</td></tr>"
            for r in findings if r.finding.compliance_status in show)
        st.html(f"<div class='cc-card'><table class='cc-table'><tr><th>{t('t_rule')}</th><th>{t('t_topic')}</th>"
                f"<th>{t('t_status')}</th><th>{t('t_risk')}</th><th>{t('t_ref')}</th><th>{t('t_ver')}</th></tr>{rows}</table></div>")

        st.subheader(t("details"))
        need = needs_legal(findings)
        for pid in need:  # restore saved decisions before the widgets are created
            saved = (res.get("hitl") or {}).get(pid, {})
            if f"hitl_{pid}" not in st.session_state and saved:
                st.session_state[f"hitl_{pid}"] = "r_wait" if saved["decision"] == "rechecked" else saved["decision"]
                st.session_state[f"hitl_note_{pid}"] = saved.get("comment", "")
        dec = [st.session_state.get(f"hitl_{pid}", "r_wait") for pid in need]
        if need:
            st.info(t("hitl_summary", ok=dec.count("r_ok"), back=dec.count("r_back"), wait=dec.count("r_wait"), n=len(need)))
        for r in findings:
            f = r.finding
            if f.compliance_status not in show:
                continue
            icon = STATUS_ICON[f.compliance_status] if r.verified else "⚠️"
            flag = "" if r.verified else f" · {t('needs_review')}"
            with st.expander(f"{icon} {f.policy_id} · {f.clause_category} — "
                             f"{f.compliance_status} / {f.risk_level}{flag}", expanded=f.risk_level == "HIGH"):
                left, right = st.columns(2)
                with left:
                    st.html(ui.chip(f.compliance_status) + " " + ui.risk_chip(f.risk_level) + review_chip(r))
                    st.markdown(f"**{t('contract_text')}** · {ref_text(f)}")
                    st.html(f"<div class='cc-quote'>{ui.esc(f.extracted_text or t('not_found'))}</div>")
                    if r.verified and r.verified_page:
                        st.success(t("ver_found", p=r.verified_page, s=f"{r.quote_score:.0f}"))
                    elif r.verified:
                        st.success(t("ver_missing"))
                    elif r.unchecked:
                        st.warning(t("ver_unchecked"))
                    else:
                        st.error(t("ver_fail"))
                with right:
                    show_ai(res, f"{f.policy_id}.issue", t("issue"), f.issue_description)
                    show_ai(res, f"{f.policy_id}.action", t("action"), f.action_required)
                    if f.suggested_redline:
                        st.markdown(f"**{t('redline')}**")
                        st.code(f.suggested_redline, language=None, wrap_lines=True)
                    if needs_legal_one(r):
                        pid = f.policy_id
                        saved = (res.get("hitl") or {}).get(pid, {})
                        if saved.get("decision") == "rechecked":
                            st.success(t("rechecked", at=saved.get("at", ""), c=saved.get("comment", "")))
                        st.radio(t("hitl"), ["r_wait", "r_ok", "r_back"], format_func=label_fn(st.session_state.lang),
                                 horizontal=True, key=f"hitl_{pid}", on_change=on_decision, args=(pid,))
                        if st.session_state.get(f"hitl_{pid}") == "r_back":
                            st.text_area(t("hitl_note"), key=f"hitl_note_{pid}", placeholder=t("hitl_note_ph"),
                                         on_change=on_decision, args=(pid,))
                            if st.button(t("recheck_btn"), key=f"recheck_{pid}", type="primary",
                                         disabled=not st.session_state.get(f"hitl_note_{pid}", "").strip()):
                                with st.spinner(t("rechecking")):
                                    try:
                                        recheck_rule(res, pid, st.session_state[f"hitl_note_{pid}"])
                                    except Exception as e:
                                        st.error(f"{type(e).__name__}: {str(e)[:200]}")
                                        st.stop()
                                st.session_state.result = load_saved(Path(res["path"]))
                                for k in (f"hitl_{pid}", f"hitl_note_{pid}"):
                                    st.session_state.pop(k, None)
                                st.rerun()

        # ---- contract-level decision, made by a person ----
        st.subheader(t("cd_title"), anchor="decision")
        st.caption(t("cd_note"))
        cur = res.get("decision") or {}
        if cur:
            st.html(f"<div class='cc-card' style='margin-bottom:10px'>{decision_badge(cur['decision'])} "
                    f"<span class='cc-muted'>{ui.esc(t('cd_by', by=cur['by'], at=cur['at']))}</span>"
                    + (f"<div style='margin-top:6px'>{ui.esc(cur['reason'])}</div>" if cur.get("reason") else "")
                    + "</div>")
        _hitl = res.get("hitl") or {}
        legal_of = lambda pid: st.session_state.get(f"hitl_{pid}") or _hitl.get(pid, {}).get("decision", "r_wait")
        waiting = sum(legal_of(pid) not in ("r_ok", "r_back") for pid in need)
        approved_red = [r for r in findings if r.finding.suggested_redline.strip()
                        and r.finding.policy_id in need and legal_of(r.finding.policy_id) == "r_ok"]
        pending_ids = [pid for pid in need if legal_of(pid) not in ("r_ok", "r_back")]
        choice = st.session_state.get("cd_choice")
        by_now = st.session_state.get("cd_by", "").strip()
        reason_now = st.session_state.get("cd_reason", "").strip()
        need_reason = choice == "rejected" or (choice == "approved" and n_block > 0)
        # requirements per decision: (decision or None for all, met?, text)
        reqs = [
            (None, not waiting, t("ck_legal", d=len(need) - waiting, n=len(need))
             + (f" · {t('ck_waiting')}: {', '.join(pending_ids)}" if pending_ids else "")),
            ("sent", bool(approved_red), t("ck_red", n=len(approved_red))),
            ("approved", not waiting, t("ck_all_legal")),
            ("approved", res.get("kind") == "final" or res.get("mode") == "m_agent", t("ck_final")),
            ("approved", not n_block or bool(reason_now), t("ck_override", n=n_block) if n_block else t("ck_no_high")),
            ("rejected", bool(reason_now), t("ck_reason")),
            (None, bool(by_now), t("ck_name")),
        ]
        groups = [(None, t("ck_all"))] + [(k, decision_label(k)) for k in ("sent", "approved", "rejected")]
        html = ""
        for key, title in groups:
            items = [(ok, txt) for k, ok, txt in reqs if k == key]
            on = key is None or key == choice
            html += (f"<div style='padding:8px 12px;border-radius:10px;margin-bottom:6px;"
                     f"background:{'#eef3ff' if key and key == choice else 'transparent'};opacity:{1 if on else .55}'>"
                     f"<b>{ui.esc(title)}</b>" + "".join(
                         f"<div style='margin-top:3px'><span style='color:{'#0a7d0a' if ok else '#c2410c'};font-weight:700'>"
                         f"{'✓' if ok else '○'}</span> {ui.esc(txt)}</div>" for ok, txt in items) + "</div>")
        st.html(f"<div class='cc-card' style='margin-bottom:12px'><div class='cc-label' style='margin-bottom:6px'>"
                f"{t('ck_title')}</div>{html}</div>")
        if pending_ids:
            st.caption(t("ck_where"))

        c1, c2 = st.columns([2, 3])
        with c1:
            choice = st.radio(t("cd_pick"), ["sent", "approved", "rejected"], format_func=decision_label,
                              key="cd_choice", index=None)
            by = st.text_input(t("cd_by_in"), key="cd_by")
        with c2:
            reason = st.text_area(t("cd_reason_req") if need_reason else t("cd_reason_opt"), key="cd_reason")
            if choice == "approved" and n_block:
                st.warning(t("cd_override", n=n_block))
            if approved_red:
                st.download_button(t("cd_dl", n=len(approved_red)), redline_letter(res, approved_red),
                                   f"{Path(res['path']).stem}_redlines.txt")
        ready = choice is not None and all(ok for k, ok, _ in reqs if k == choice) and bool(by.strip()) \
            and (not need_reason or bool(reason.strip()))
        if c1.button(t("cd_save"), type="primary", disabled=not ready):
            save_decision(res, choice, by.strip(), reason.strip())
            st.rerun()

# ================= tab 4: agent trace =================
TJ_CSS = """<style>
.tj { display:flex; flex-wrap:wrap; align-items:center; gap:6px 4px; margin:4px 0 8px; }
.tj .c { border:1px solid #d6dbe6; background:#f4f6fa; border-radius:8px; padding:4px 9px; font-size:13px; line-height:1.35; }
.tj .c small { display:block; color:#6b7184; font-size:11.5px; }
.tj .c.read { background:#fff; }
.tj .c.none, .tj .c.repeat { background:#fdf3dc; border-color:#e7b65a; }
.tj .c.pass { background:#e5f5e5; border-color:#3f9b48; }
.tj .c.back, .tj .c.invalid, .tj .c.cut { background:#fbe7e7; border-color:#d05c5c; }
.tj .a { color:#9aa0b0; font-size:13px; }
.lf { display:flex; flex-wrap:wrap; align-items:center; gap:6px; font-size:13.5px; }
.lf .s { border:1px solid #d6dbe6; border-radius:8px; padding:4px 10px; background:#fff; }
.lf .s.code { border-style:dashed; } .lf .s.ok { background:#e5f5e5; border-color:#3f9b48; }
.lf-back { color:#b42f2f; font-size:12.5px; margin-top:4px; } .lf-h { color:#6b7184; font-size:12.5px; margin-top:6px; }
</style>"""


def v9_verifier() -> bool:
    """The trace tab explains checks 3-5 only when the release runs them (V9=0 shows the V5 + H wording)."""
    return config.V9_TOPIC_FLAG and config.V9_CONSISTENCY and config.V9_TOPIC_CHECK


def criterion_of(fb: str) -> str:
    """Which verifier criterion a send-back message belongs to (messages are English, written for the AI)."""
    if fb.startswith(("Before concluding", "A first pass")):
        return "2"
    if fb.startswith("MISSING means"):
        return "4"
    if fb.startswith("An independent check"):
        return "5"
    return "1"


def trajectory_html(path: list[dict]) -> str:
    """One chip per step, in order; the verifier's verdict sits on the submission it judged."""
    chips = []
    for e in path:
        ev, tool, arg = e.get("event"), e.get("tool"), ui.esc(str(e.get("arg", ""))[:40])
        if ev == "output_cut":
            chips.append(f"<span class='c cut'>✂ {t('tj_cut')}<small>step {e['step']}</small></span>")
        elif tool == "search_contract":
            cls, sub = ("repeat", t("tj_repeat")) if ev == "repeat" else \
                       ("none", t("tj_none")) if ev == "no_new" else ("", t("tj_new", n=e.get("new", 0)))
            chips.append(f"<span class='c {cls}'>🔍 {arg}<small>{sub}</small></span>")
        elif tool in ("read_passage", "follow_reference", "lookup_definition"):
            icon = {"read_passage": "📖", "follow_reference": "↪", "lookup_definition": "📚"}[tool]
            cls = "repeat" if ev == "repeat" else "read"
            sub = t("tj_repeat") if ev == "repeat" else f"step {e['step']}"
            chips.append(f"<span class='c {cls}'>{icon} {arg}<small>{sub}</small></span>")
        elif tool == "submit_finding":
            if ev == "pass":
                sc = f" · {e['score']:.0f}/100" if e.get("score") else ""
                chips.append(f"<span class='c pass'>📤 {arg} ✓<small>{t('tj_pass')}{sc}</small></span>")
            elif ev == "sent_back":
                crit = criterion_of(str(e.get("feedback", "")))
                chips.append(f"<span class='c back'>📤 {arg} ✕<small>{t('tj_back')} · {'เกณฑ์' if st.session_state.lang == 'th' else 'criterion'} {crit}</small></span>")
            else:
                chips.append(f"<span class='c invalid'>📤 ✕<small>{t('tj_invalid')}</small></span>")
        elif tool == "topic_check":
            yes = e.get("arg") == "yes"
            chips.append(f"<span class='c {'pass' if yes else 'back'}'>🔎 {t('tj_topic')}"
                         f"<small>{t('tj_yes') if yes else t('tj_no')}</small></span>")
    return TJ_CSS + "<div class='tj'>" + "<span class='a'>→</span>".join(chips) + "</div>"


def loop_flow_html() -> str:
    return (TJ_CSS + "<div class='cc-card' style='margin-bottom:10px'><div class='lf'>"
            f"<span class='s'>🔍 {t('lf_search')}</span>→<span class='s'>📖 {t('lf_read')}</span>→"
            f"<span class='s'>📤 {t('lf_submit')}</span>→<span class='s code'>{t('lf_verify9' if v9_verifier() else 'lf_verify')}</span>→"
            f"<span class='s ok'>✓ {t('lf_report')}</span></div>"
            f"<div class='lf-back'>↺ {t('lf_back9' if v9_verifier() else 'lf_back')}</div>"
            f"<div class='lf-h'>{t('lf_harness9' if v9_verifier() else 'lf_harness')}</div></div>")


if view == "trace":
    if not res:
        st.info(t("trace_hint"))
    else:
        recs = res["records"]
        llm = [x for x in recs if x["type"] == "llm"]
        st.html(loop_flow_html())
        v9 = v9_verifier()
        crit = [("vx_1", "vx_1d"), ("vx_2", "vx_2d9" if v9 else "vx_2d")]
        if v9:
            crit += [("vx_3", "vx_3d"), ("vx_4", "vx_4d"), ("vx_5", "vx_5d")]
        st.html(f"<div class='cc-card' style='margin-bottom:10px'><div class='cc-label'>{t('vx_title9' if v9 else 'vx_title')}</div>"
                f"<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:8px'>"
                + "".join(f"<div><b>{t(h)}</b><div class='cc-muted'>{t(d)}</div></div>" for h, d in crit) + "</div>"
                f"<div class='cc-muted' style='margin-top:8px'>{t('vx_fail9' if v9 else 'vx_fail')}</div></div>")
        m = st.columns(4)
        m[0].metric(t("m_calls"), len(llm))
        m[1].metric(t("m_wait"), f"{sum(x['sec'] for x in llm):.0f} {t('seconds')}")
        m[2].metric(t("m_back"), sum(1 for x in recs if x["type"] == "verify" and not x["ok"]))
        m[3].metric(t("m_retry"), sum(1 for x in recs if x["type"] == "retry"))
        for r in res["report"].findings:
            f = r.finding
            with st.expander(t("trace_row", id=f.policy_id, cat=f.clause_category, n=r.steps, r=r.rejections)):
                path = getattr(r, "trajectory", None) or []
                if path:
                    st.html(trajectory_html(path))
                    st.caption(t("tj_sum", n=r.steps, r=r.rejections,
                                 x=sum(e.get("event") == "no_new" for e in path),
                                 y=sum(e.get("event") == "repeat" for e in path)))
                else:
                    st.caption(t("tj_old"))
                    for i, call in enumerate(r.tool_calls, 1):
                        st.markdown(f"`{i:>2}` {call}")
                for v in [x for x in recs if x["type"] == "verify" and x["rule"] == f.policy_id]:
                    if v["ok"]:
                        st.success(t("v_ok1", s=f"{v['score']:.0f}") if v.get("score") else t("v_ok2"))
                    else:
                        st.warning(verifier_reason(v))
                        st.caption(t("v_sent", f=v["feedback"]))
        with st.expander(t("log")):
            st.dataframe(pd.DataFrame(llm), hide_index=True, width="stretch")

# ================= tab 5: portfolio =================
def policy_label(meta: dict, lang: str) -> str:
    """Which policy a saved run used, and where its type-specific rules came from."""
    prof, crit = meta.get("profile"), meta.get("criteria") or []
    if not prof:
        return f"{meta.get('policy_name') or t('pol_manual_old')} · {t('pol_manual')}"
    name = type_label(prof["contract_type"], lang)
    spec = [c for c in crit if c.get("source") in ("library", "ai")]
    origins = [str(c.get("origin") or "") for c in spec]
    if meta.get("origin") == "ai" or any(c.get("draft") for c in spec):
        kind = t("pol_ai_draft")
    elif any(o.startswith("AI") for o in origins):
        kind = t("pol_ai_human")
    elif any(o == EDITED for o in origins):
        kind = t("pol_company_edit")
    else:
        kind = t("pol_company")
    return f"{name} · {kind}"



if view == "port":
    st.subheader(t("p_title"))
    st.caption(t("p_note"))
    _l = st.session_state.lang
    rows, paths, entries = [], [], []
    for fp in saved_reports():
        try:
            rep = ContractAuditReport.model_validate_json(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        meta_fp = fp.with_name(fp.stem + ".meta.json")
        try:
            meta = json.loads(meta_fp.read_text(encoding="utf-8")) if meta_fp.exists() else {}
        except Exception:
            meta = {}
        prof = meta.get("profile")
        cnt = {s: sum(r.finding.compliance_status == s for r in rep.findings) for s in STATUS_COLOR}
        n = max(len(rep.findings), 1)
        need_p = needs_legal(rep.findings)
        done_p = sum((meta.get("hitl") or {}).get(pid, {}).get("decision") in ("r_ok", "r_back") for pid in need_p)
        level_p = ui.verdict_level(rep.findings)
        entries.append((meta.get("thread") or fp.stem, (meta.get("version", 1), created_at(fp, meta)), fp, {
            t("p_contract"): short_title(rep.contract_title, 48),
            t("p_version"): entry_label(meta.get("version", 1), meta),
            t("p_ai"): f"{VERDICT_ICON[level_p]} {t('pv_' + level_p)}",
            t("p_legal"): f"{'✅' if done_p == len(need_p) else '⏳'} {done_p}/{len(need_p)}",
            t("p_decision"): decision_label((meta.get("decision") or {}).get("decision", "pending")),
            t("p_type"): type_label(prof["contract_type"], _l) if prof else "–",
            t("p_pages"): meta.get("n_pages"),
            t("p_when"): time.strftime("%d %b %H:%M", time.localtime(fp.stat().st_mtime)),
            t("p_mode"): "Single call" if fp.stem.endswith("baseline") else "Agent",
            t("p_policy"): policy_label(meta, _l),
            t("k_score"): 100 * cnt["COMPLIANT"] / n,
            t("p_split"): "  ".join(f"{STATUS_ICON[s]} {cnt[s]}" for s in STATUS_COLOR),
            t("p_high"): rep.counts["high"], t("p_miss"): rep.counts["missing"],
            t("p_ver"): f"{rep.counts['verified']}/{rep.counts['total']}",
        }))
    # one row per contract: keep the latest version of each thread (older versions open from its status box)
    top = {}
    for thr, ver, _, _ in entries:
        top[thr] = max(top.get(thr, (0, "")), ver)
    for thr, ver, fp, row in entries:
        if ver == top[thr]:
            paths.append(fp)
            rows.append(row)
    if not rows:
        st.info(t("p_empty"))
    else:
        query = st.text_input(t("p_search"), placeholder=t("p_search_ph"), key="port_q")
        target = "dash"
        df = pd.DataFrame(rows)
        df["_i"] = range(len(df))
        if query.strip():
            q = query.strip().lower()
            df = df[df.drop(columns="_i").astype(str).apply(lambda r: q in " ".join(r).lower(), axis=1)]
        st.caption(t("p_legend", s=" · ".join(f"{STATUS_ICON[s]} {lbl}" for s, lbl in status_labels().items())))
        st.session_state.setdefault("port_ver", 0)
        count_ink = lambda ink: (lambda v: f"color:{ink};font-weight:700" if v > 0 else "color:#b4b9c6")
        styled = (df.drop(columns="_i").style
                  .map(count_ink("#d03b3b"), subset=[t("p_high")])     # high risk: red
                  .map(count_ink("#c2410c"), subset=[t("p_miss")])     # missing clause: dark orange
                  .format({t("p_pages"): lambda v: "–" if pd.isna(v) else f"{int(v)}"}))  # old runs have no page count
        event = st.dataframe(
            styled, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            key=f"port_table_{st.session_state.port_ver}",
            column_config={t("k_score"): st.column_config.ProgressColumn(t("k_score"), format="%.0f%%",
                                                                         min_value=0, max_value=100)})
        sel = event.selection.rows if event and event.selection else []
        if sel:
            loaded = load_saved(paths[int(df.iloc[sel[0]]["_i"])])
            st.session_state.port_ver += 1  # fresh table next time, so the old click does not reopen
            if loaded:
                for k in [k for k in st.session_state if str(k).startswith(("hitl_", "vp_", "cd_"))]:
                    del st.session_state[k]
                st.session_state.result = loaded
                st.session_state.goto = target
                st.session_state.scroll_top = True
                st.rerun()
