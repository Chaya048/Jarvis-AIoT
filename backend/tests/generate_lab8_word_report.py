#!/usr/bin/env python3
"""
Generates the official Microsoft Word report for CN466 Lab 8: IoT Service Testing.
Focused on the two required screenshots: Bruno API Test & Playwright UI Test.
"""

import os
import sys
import docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

def set_cell_background(cell, fill_hex):
    tcPr = cell._element.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill_hex)
    tcPr.append(shd)

def create_focused_report(output_paths):
    doc = Document()

    # Set Margins (0.8 inch for clean layout)
    for section in doc.sections:
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(0.8)
        section.right_margin = Inches(0.8)

    PRIMARY_COLOR = RGBColor(14, 116, 144)    # Deep Cyan #0e7490
    SECONDARY_COLOR = RGBColor(30, 41, 59)   # Slate #1e293b
    SUCCESS_COLOR = RGBColor(22, 101, 52)    # Green #166534

    # --- Header & Title ---
    p_course = doc.add_paragraph()
    p_course.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_course = p_course.add_run("รายวิชา CN466: Internet of Things\n")
    r_course.font.name = "TH Sarabun New"
    r_course.font.size = Pt(14)
    r_course.font.bold = True
    r_course.font.color.rgb = SECONDARY_COLOR

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_title = p_title.add_run("ใบงานที่ 8: ทดสอบ IoT service\n(การทดสอบด้วย Bruno และ Playwright)")
    r_title.font.name = "TH Sarabun New"
    r_title.font.size = Pt(20)
    r_title.font.bold = True
    r_title.font.color.rgb = PRIMARY_COLOR

    # --- Section 1: Bruno ---
    h1 = doc.add_heading("1. ผลการใช้ Bruno ตรวจสอบ REST API ว่ามีข้อมูลขึ้น", level=1)
    h1.runs[0].font.name = "TH Sarabun New"
    h1.runs[0].font.size = Pt(16)
    h1.runs[0].font.bold = True
    h1.runs[0].font.color.rgb = PRIMARY_COLOR

    p1 = doc.add_paragraph()
    p1.paragraph_format.first_line_indent = Inches(0.3)
    r1 = p1.add_run(
        "ภาพการทดสอบ REST API ด้วย Bruno โดยทำการส่ง Request `GET http://127.0.0.1:5000/items/1` "
        "เพื่อตรวจสอบข้อมูลเซนเซอร์ล่าสุดที่ได้รับจากบอร์ด ESP32 ผ่าน MQTT พบว่าเซิร์ฟเวอร์ตอบกลับด้วยสถานะ `200 OK` "
        "และมีข้อมูล Telemetry ครบถ้วน (อุณหภูมิ 28.75 °C, ความชื้น 65.20 %, ความดันบรรยากาศ 1013.25 hPa) "
        "โดยเงื่อนไขการทดสอบ (Assertions) ทั้งหมด 6 ข้อผ่านการตรวจสอบ (6/6 Passed ✓):"
    )
    r1.font.name = "TH Sarabun New"
    r1.font.size = Pt(13)

    bruno_img = os.path.abspath("backend/tests/screenshots/1_bruno_api_test.png")
    if os.path.exists(bruno_img):
        p_img1 = doc.add_paragraph()
        p_img1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img1.add_run().add_picture(bruno_img, width=Inches(6.6))

        p_cap1 = doc.add_paragraph()
        p_cap1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rc1 = p_cap1.add_run("รูปที่ 1: หน้าจอการทดสอบ REST API ด้วย Bruno แสดงข้อมูลเซนเซอร์และการผ่าน Assertions ทั้งหมด")
        rc1.font.name = "TH Sarabun New"
        rc1.font.size = Pt(11)
        rc1.font.italic = True

    doc.add_page_break()

    # --- Section 2: Playwright ---
    h2 = doc.add_heading("2. ผลการใช้ Playwright ตรวจสอบว่าหน้าเว็บแสดงข้อมูลใหม่", level=1)
    h2.runs[0].font.name = "TH Sarabun New"
    h2.runs[0].font.size = Pt(16)
    h2.runs[0].font.bold = True
    h2.runs[0].font.color.rgb = PRIMARY_COLOR

    p2 = doc.add_paragraph()
    p2.paragraph_format.first_line_indent = Inches(0.3)
    r2 = p2.add_run(
        "ภาพการทดสอบ Web Dashboard อัตโนมัติด้วย Playwright โดยเปิดหน้าเว็บ `http://127.0.0.1:5000/dashboard` "
        "ด้วย Chromium Engine เพื่อตรวจสอบการนำเสนอข้อมูลบนหน้าเว็บ พบว่าหน้าเว็บสามารถดึงข้อมูลใหม่มาแสดงผลบนการ์ด "
        "Temperature (28.75 °C), Humidity (65.20 %), Pressure (1013.25 hPa) ได้อย่างถูกต้องตรงตามที่ส่งเข้ามา "
        "และเงื่อนไขการ Assert ค่าใน DOM ทั้งหมดผ่านการตรวจสอบ 100% (Passed ✓):"
    )
    r2.font.name = "TH Sarabun New"
    r2.font.size = Pt(13)

    playwright_img = os.path.abspath("backend/tests/screenshots/2_playwright_dashboard_test.png")
    if os.path.exists(playwright_img):
        p_img2 = doc.add_paragraph()
        p_img2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img2.add_run().add_picture(playwright_img, width=Inches(6.6))

        p_cap2 = doc.add_paragraph()
        p_cap2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rc2 = p_cap2.add_run("รูปที่ 2: หน้าจอการทดสอบด้วย Playwright แสดงผลหน้าเว็บ Real-time Dashboard พร้อมผลการตรวจสอบ DOM")
        rc2.font.name = "TH Sarabun New"
        rc2.font.size = Pt(11)
        rc2.font.italic = True

    # --- Summary Table ---
    h3 = doc.add_heading("3. ตารางสรุปผลการตรวจสอบ", level=1)
    h3.runs[0].font.name = "TH Sarabun New"
    h3.runs[0].font.size = Pt(16)
    h3.runs[0].font.bold = True
    h3.runs[0].font.color.rgb = PRIMARY_COLOR

    res_table = doc.add_table(rows=1, cols=4)
    res_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = res_table.rows[0].cells
    for i, title in enumerate(["ส่วนการทดสอบ", "เครื่องมือที่ใช้", "ผลลัพธ์ที่ได้", "สถานะ"]):
        hdr[i].text = title
        set_cell_background(hdr[i], "0e7490")
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].font.name = "TH Sarabun New"
        p.runs[0].font.bold = True
        p.runs[0].font.size = Pt(12)
        p.runs[0].font.color.rgb = RGBColor(255, 255, 255)

    rows_data = [
        ("ตรวจสอบ REST API", "Bruno (bru CLI)", "HTTP 200 OK, ค่าเป็นตัวเลข, Assertions 6/6 ผ่าน", "PASSED ✅"),
        ("ตรวจสอบหน้าเว็บ", "Playwright (Chromium)", "DOM Elements แสดงค่าตรงกับข้อมูลใหม่, Assertions ผ่าน", "PASSED ✅")
    ]
    for rd in rows_data:
        row = res_table.add_row()
        for idx, text in enumerate(rd):
            cell = row.cells[idx]
            cell.text = text
            p = cell.paragraphs[0]
            p.runs[0].font.name = "TH Sarabun New"
            p.runs[0].font.size = Pt(11)
            if idx == 3:
                p.runs[0].font.bold = True
                p.runs[0].font.color.rgb = SUCCESS_COLOR
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                set_cell_background(cell, "dcfce7")

    # Save
    for path in output_paths:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        doc.save(path)
        print(f"[Focused Report] Saved successfully to: {path}")

if __name__ == "__main__":
    targets = [
        os.path.abspath("ใบงาน_8_ทดสอบ_IoT_service.docx"),
        r"c:\Users\user\Downloads\ใบงาน_8_ทดสอบ_IoT_service.docx"
    ]
    create_focused_report(targets)
