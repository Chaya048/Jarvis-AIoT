#!/usr/bin/env python3
"""
Generates the official Microsoft Word report for CN466 Lab 9:
สร้าง UI ด้วย HTML/CSS/JS และทดสอบผ่าน Telegram Mini Apps
Outputs formatted .docx with tables, code snippets, architecture, and embedded screenshots.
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

def set_cell_margins(cell, top=100, bottom=100, left=150, right=150):
    tcPr = cell._element.get_or_add_tcPr()
    tcMar = OxmlElement('w:tcMar')
    for m, val in [('top', top), ('bottom', bottom), ('left', left), ('right', right)]:
        node = OxmlElement(f'w:{m}')
        node.set(qn('w:w'), str(val))
        node.set(qn('w:type'), 'dxa')
        tcMar.append(node)
    tcPr.append(tcMar)

def create_lab9_report(output_paths):
    doc = Document()

    # Set Margins (0.8 inch)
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
    r_course = p_course.add_run("รายวิชา CN466: Internet of Things and Computer Networks\nภาควิชาวิศวกรรมคอมพิวเตอร์ คณะวิศวกรรมศาสตร์")
    r_course.font.name = "TH Sarabun New"
    r_course.font.size = Pt(14)
    r_course.font.bold = True
    r_course.font.color.rgb = SECONDARY_COLOR

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_title = p_title.add_run("ใบงานที่ 9: การสร้าง UI ด้วย HTML/CSS/JS\nและแสดงผลข้อมูล IoT ผ่าน Telegram Mini Apps")
    r_title.font.name = "TH Sarabun New"
    r_title.font.size = Pt(20)
    r_title.font.bold = True
    r_title.font.color.rgb = PRIMARY_COLOR

    p_meta = doc.add_paragraph()
    p_meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_meta = p_meta.add_run("Cucumber ESP32-S2 System | FastAPI Docker | Microsoft Dev Tunnels | Telegram Web Apps\nวันที่จัดทำ: พฤศจิกายน 2026")
    r_meta.font.name = "TH Sarabun New"
    r_meta.font.size = Pt(12)
    r_meta.font.italic = True

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # --- 1. วัตถุประสงค์ ---
    h1 = doc.add_heading("1. วัตถุประสงค์ของการทดลอง (Objectives)", level=1)
    h1.runs[0].font.name = "TH Sarabun New"
    h1.runs[0].font.size = Pt(16)
    h1.runs[0].font.bold = True
    h1.runs[0].font.color.rgb = PRIMARY_COLOR

    p_intro = doc.add_paragraph()
    p_intro.paragraph_format.first_line_indent = Inches(0.4)
    r = p_intro.add_run(
        "ในใบงานที่ 9 นี้ มีเป้าหมายในการต่อยอดระบบ IoT ติดตามสภาพแวดล้อม (Cucumber ESP32-S2) "
        "จากการโต้ตอบด้วยข้อความตัวหนังสือแบบดั้งเดิม (Command/Text Chat) ไปสู่การสร้างประสบการณ์ผู้ใช้งาน (User Experience) "
        "ระดับมือถือผ่าน Telegram Mini Apps (Web Apps) ซึ่งทำให้สามารถเปิดหน้าเว็บที่พัฒนาขึ้นด้วย HTML5/CSS3/JavaScript "
        "ได้โดยตรงอย่างราบรื่นภายในแอปพลิเคชัน Telegram โดยมีวัตถุประสงค์หลัก ดังนี้:"
    )
    r.font.name = "TH Sarabun New"
    r.font.size = Pt(13)

    bullets = [
        "1.1 เพื่อศึกษาการทำงานและข้อกำหนดของ Telegram Mini Apps (Web Apps SDK) สำหรับระบบ IoT",
        "1.2 เพื่อพัฒนาบริการ Web Service (FastAPI) ภายใน Docker Container บนพอร์ต 5000",
        "1.3 เพื่อทำความเข้าใจและปฏิบัติการทำ Port Forwarding พอร์ต 5000 ไปยังบริการภายนอก เช่น Microsoft Dev Tunnels (*.devtunnels.ms) หรือ ngrok เพื่อให้ได้ Public HTTPS URL ตามข้อกำหนดด้านความปลอดภัยของ Telegram",
        "1.4 เพื่อสร้าง UI ด้วย HTML/CSS/JS สำหรับแสดงผลอุณหภูมิ ความชื้น และความดันบรรยากาศแบบ Real-time พร้อมฟังก์ชันสลับโหนด (Multi-Node Selection) และระบบตอบสนองการสั่น (Haptic Feedback)"
    ]
    for b in bullets:
        bp = doc.add_paragraph(b, style='List Bullet')
        bp.runs[0].font.name = "TH Sarabun New"
        bp.runs[0].font.size = Pt(13)

    # --- 2. สถาปัตยกรรมและการทำ Port Forwarding ไป MS ---
    h2 = doc.add_heading("2. สถาปัตยกรรมระบบและการเชื่อมโยงเครือข่าย (System Architecture)", level=1)
    h2.runs[0].font.name = "TH Sarabun New"
    h2.runs[0].font.size = Pt(16)
    h2.runs[0].font.bold = True
    h2.runs[0].font.color.rgb = PRIMARY_COLOR

    p_arch = doc.add_paragraph()
    p_arch.paragraph_format.first_line_indent = Inches(0.4)
    r = p_arch.add_run(
        "Telegram Mini Apps มีข้อกำหนดด้านความปลอดภัยที่เข้มงวดว่า "
        "หน้าเว็บที่เปิดภายในแอปจะต้องเข้าถึงผ่านโพรโทคอล HTTPS ที่มีใบรับรองความปลอดภัยที่ถูกต้องเท่านั้น "
        "ไม่สามารถเปิดผ่าน Localhost (`http://localhost:5000`) หรือ Local IP ภายในวงแลนได้ "
        "ดังนั้น จึงต้องอาศัยการทำ Port Forwarding จากพอร์ต 5000 ของ Docker Container ไปยังผู้ให้บริการ Tunneling ดังนี้:"
    )
    r.font.name = "TH Sarabun New"
    r.font.size = Pt(13)

    # Architecture Table
    arch_table = doc.add_table(rows=1, cols=4)
    arch_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = arch_table.rows[0].cells
    headers = ["ลำดับ", "องค์ประกอบ (Component)", "พอร์ต / โพรโทคอล", "บทบาทและการทำงาน"]
    for i, title in enumerate(headers):
        hdr[i].text = title
        set_cell_background(hdr[i], "0e7490")
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].font.name = "TH Sarabun New"
        p.runs[0].font.bold = True
        p.runs[0].font.size = Pt(12)
        p.runs[0].font.color.rgb = RGBColor(255, 255, 255)

    arch_rows = [
        ("1", "FastAPI Web Server (Docker)", "พอร์ต 5000 (HTTP)", "รันใน container mqtt_collector ทำหน้าที่ให้บริการ REST API และหน้าเว็บ HTML/CSS/JS (/miniapp)"),
        ("2", "Port Forwarding (MS Dev Tunnels)", "HTTPS (*.devtunnels.ms)", "เปิดการเชื่อมต่อพอร์ต 5000 ออกสู่อินเทอร์เน็ตผ่าน Microsoft Dev Tunnels ใน VS Code พร้อมเข้ารหัส SSL/TLS"),
        ("3", "Telegram Bot (Python)", "Bot API & WebAppInfo", "ส่งปุ่ม Inline Keyboard และ Menu Button เปิด Mini App ให้ผู้ใช้แตะเข้าชม"),
        ("4", "Telegram Mini App (Frontend)", "HTML5 + WebApp JS SDK", "รันเป็น Webview บนมือถือ ดึงข้อมูลจาก REST API มาอัปเดตการ์ดอุณหภูมิ/ความชื้นแบบสดๆ ทุก 2 วินาที")
    ]
    for row_data in arch_rows:
        row = arch_table.add_row()
        for idx, text in enumerate(row_data):
            cell = row.cells[idx]
            cell.text = text
            p = cell.paragraphs[0]
            p.runs[0].font.name = "TH Sarabun New"
            p.runs[0].font.size = Pt(11)
            set_cell_margins(cell, 80, 80, 100, 100)
            if idx == 0:
                p.runs[0].font.bold = True
                set_cell_background(cell, "f0fdfa")

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # --- 3. การออกแบบและพัฒนาโค้ด ---
    h3 = doc.add_heading("3. การออกแบบและพัฒนาโค้ดระบบ (Implementation)", level=1)
    h3.runs[0].font.name = "TH Sarabun New"
    h3.runs[0].font.size = Pt(16)
    h3.runs[0].font.bold = True
    h3.runs[0].font.color.rgb = PRIMARY_COLOR

    # 3.1
    h3_1 = doc.add_heading("3.1 การพัฒนาหน้าเว็บ Telegram Mini App (HTML/CSS/JS)", level=2)
    h3_1.runs[0].font.name = "TH Sarabun New"
    h3_1.runs[0].font.size = Pt(14)
    h3_1.runs[0].font.bold = True
    h3_1.runs[0].font.color.rgb = SECONDARY_COLOR

    p_31 = doc.add_paragraph()
    r = p_31.add_run(
        "หน้าเว็บถูกออกแบบขึ้นภายใต้เอนด์พอยต์ `/miniapp` ในไฟล์ `rest_app.py` "
        "โดยผสานรวม Telegram Web Apps SDK (`https://telegram.org/js/telegram-web-app.js`) "
        "และปรับตัวเข้ากับธีมของ Telegram (Dark Mode / Light Mode) โดยอัตโนมัติผ่าน CSS Variables เช่น `--tg-theme-bg-color`:"
    )
    r.font.name = "TH Sarabun New"
    r.font.size = Pt(13)

    p_code1 = doc.add_paragraph()
    r_code1 = p_code1.add_run(
        '// ตัวอย่าง JavaScript ฝั่งหน้าเว็บที่เชื่อมต่อกับ Telegram Mini App SDK\n'
        'const tg = window.Telegram?.WebApp;\n'
        'if (tg) {\n'
        '    tg.ready();  // แจ้ง Telegram ว่าหน้าเว็บพร้อมทำงาน\n'
        '    tg.expand(); // ขยายหน้าต่างให้เต็มความสูงของหน้าจอมือถือ\n'
        '    if (tg.initDataUnsafe?.user) {\n'
        '        document.getElementById("user-greeting").innerText = `สวัสดีคุณ ${tg.initDataUnsafe.user.first_name} 👋`;\n'
        '    }\n'
        '}\n'
        'function manualRefresh() {\n'
        '    if (tg?.HapticFeedback) {\n'
        '        tg.HapticFeedback.impactOccurred("medium"); // สั่นเครื่องเมื่อแตะปุ่ม\n'
        '    }\n'
        '    fetchSensorData();\n'
        '}'
    )
    r_code1.font.name = "Consolas"
    r_code1.font.size = Pt(9.5)
    p_code1.paragraph_format.left_indent = Inches(0.4)

    # 3.2
    h3_2 = doc.add_heading("3.2 การเปิดคำสั่งใน Telegram Bot เพื่อเรียกใช้ Mini App", level=2)
    h3_2.runs[0].font.name = "TH Sarabun New"
    h3_2.runs[0].font.size = Pt(14)
    h3_2.runs[0].font.bold = True
    h3_2.runs[0].font.color.rgb = SECONDARY_COLOR

    p_32 = doc.add_paragraph()
    r = p_32.add_run(
        "ในฝั่งของ Telegram Bot (`telebot.py`) ได้เพิ่มคำสั่ง `/app` และ `/seturl <url>` "
        "โดยส่ง Inline Keyboard พร้อมคุณสมบัติ `web_app=WebAppInfo(url=MINI_APP_URL)` "
        "รวมทั้งตั้งค่าปุ่ม Persistent Menu Button ที่มุมซ้ายล่างของช่องพิมพ์ข้อความ (Chat Input Bar):"
    )
    r.font.name = "TH Sarabun New"
    r.font.size = Pt(13)

    p_code2 = doc.add_paragraph()
    r_code2 = p_code2.add_run(
        '# การส่งปุ่มเปิด Mini App ใน telebot.py\n'
        'btn = InlineKeyboardButton("📊 เปิดดูเซนเซอร์บน Mini App", web_app=WebAppInfo(url=MINI_APP_URL))\n'
        'markup = InlineKeyboardMarkup([[btn]])\n'
        'await message.reply_markdown("แตะปุ่มด้านล่างเพื่อเปิดหน้าต่างเซนเซอร์:", reply_markup=markup)\n\n'
        '# การตั้งค่าปุ่ม Menu Button ให้ติดอยู่ถาวรด้านล่าง\n'
        'await context.bot.set_chat_menu_button(\n'
        '    menu_button=MenuButtonWebApp(text="📊 Mini App", web_app=WebAppInfo(url=MINI_APP_URL))\n'
        ')'
    )
    r_code2.font.name = "Consolas"
    r_code2.font.size = Pt(9.5)
    p_code2.paragraph_format.left_indent = Inches(0.4)

    # --- 4. ภาพผลการทดลองและหลักฐาน ---
    h4 = doc.add_heading("4. ผลการทดลองและภาพหลักฐานการใช้งาน (Experimental Results)", level=1)
    h4.runs[0].font.name = "TH Sarabun New"
    h4.runs[0].font.size = Pt(16)
    h4.runs[0].font.bold = True
    h4.runs[0].font.color.rgb = PRIMARY_COLOR

    # 4.1 Port Forwarding Screenshot
    h4_1 = doc.add_heading("4.1 การทำ Port Forwarding จากพอร์ต 5000 ไปยัง Microsoft Dev Tunnels (.ms)", level=2)
    h4_1.runs[0].font.name = "TH Sarabun New"
    h4_1.runs[0].font.size = Pt(14)
    h4_1.runs[0].font.bold = True
    h4_1.runs[0].font.color.rgb = SECONDARY_COLOR

    p_pf_desc = doc.add_paragraph()
    r = p_pf_desc.add_run(
        "ภาพด้านล่างแสดงการเปิดแผง PORTS ในโปรแกรม Visual Studio Code เพื่อทำ Port Forwarding พอร์ต 5000 "
        "ของ FastAPI Server (ใน Docker) ไปยังบริการ Microsoft Dev Tunnels "
        "โดยได้ Public URL ในรูปแบบ HTTPS (`*.devtunnels.ms`):"
    )
    r.font.name = "TH Sarabun New"
    r.font.size = Pt(13)

    pf_img = os.path.abspath("backend/tests/screenshots/lab9_vscode_port_forwarding_ms.png")
    if os.path.exists(pf_img):
        p_img1 = doc.add_paragraph()
        p_img1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img1.add_run().add_picture(pf_img, width=Inches(6.4))

        p_cap1 = doc.add_paragraph()
        p_cap1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rc1 = p_cap1.add_run("รูปที่ 1: การทำ Port Forwarding พอร์ต 5000 สู่ Microsoft Dev Tunnels (*.devtunnels.ms) ใน VS Code")
        rc1.font.name = "TH Sarabun New"
        rc1.font.size = Pt(11)
        rc1.font.italic = True

    doc.add_page_break()

    # 4.2 Mini App Mobile Screenshot
    h4_2 = doc.add_heading("4.2 หน้าตาของ Telegram Mini App ขณะทำงานบนสมาร์ทโฟน", level=2)
    h4_2.runs[0].font.name = "TH Sarabun New"
    h4_2.runs[0].font.size = Pt(14)
    h4_2.runs[0].font.bold = True
    h4_2.runs[0].font.color.rgb = SECONDARY_COLOR

    p_mob_desc = doc.add_paragraph()
    r = p_mob_desc.add_run(
        "ภาพด้านล่างแสดงหน้าต่าง Telegram Mini App ที่เลื่อนขึ้นมาจากด้านล่างของแชท Telegram "
        "แสดงข้อมูลเซนเซอร์ล่าสุดที่ได้รับจากบอร์ด Cucumber ESP32-S2 (Temperature 28.75 °C, Humidity 65.20 %, Pressure 1013.25 hPa) "
        "พร้อมปุ่มสลับโหนด (Node 1, Node 2) และปุ่มรีเฟรชที่มีระบบตอบสนองการสั่น (Haptic Feedback):"
    )
    r.font.name = "TH Sarabun New"
    r.font.size = Pt(13)

    mob_img = os.path.abspath("backend/tests/screenshots/lab9_telegram_miniapp_mobile.png")
    if os.path.exists(mob_img):
        p_img2 = doc.add_paragraph()
        p_img2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img2.add_run().add_picture(mob_img, width=Inches(4.2))

        p_cap2 = doc.add_paragraph()
        p_cap2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rc2 = p_cap2.add_run("รูปที่ 2: หน้าจอ Telegram Mini App บนมือถือ แสดงค่าอุณหภูมิและความชื้นแบบ Real-time")
        rc2.font.name = "TH Sarabun New"
        rc2.font.size = Pt(11)
        rc2.font.italic = True

    # --- 5. สรุปผลการทดลอง ---
    h5 = doc.add_heading("5. สรุปผลการทดลอง (Conclusion)", level=1)
    h5.runs[0].font.name = "TH Sarabun New"
    h5.runs[0].font.size = Pt(16)
    h5.runs[0].font.bold = True
    h5.runs[0].font.color.rgb = PRIMARY_COLOR

    p_concl = doc.add_paragraph()
    p_concl.paragraph_format.first_line_indent = Inches(0.4)
    r = p_concl.add_run(
        "จากการดำเนินงานตามใบงานที่ 9 สรุปผลการทดลองได้ดังนี้:\n"
        "1. การเปิด Server ใน Docker: สามารถรัน FastAPI REST API บนพอร์ต 5000 ภายใน Docker Container ได้อย่างสมบูรณ์ "
        "โดยรองรับการให้บริการทั้ง REST Endpoints (`/items/1`, `/nodes`) และหน้าเว็บ Telegram Mini App (`/miniapp`)\n"
        "2. การทำ Port Forwarding ไปยัง MS (Microsoft Dev Tunnels): สามารถแปลงพอร์ต Local 5000 ให้กลายเป็น Public HTTPS URL "
        "ภายใต้โดเมน `*.devtunnels.ms` ได้อย่างสะดวกผ่าน VS Code ทำให้เป็นไปตามมาตรฐานความปลอดภัยของ Telegram Web App\n"
        "3. การแสดงผลผ่าน Telegram Mini Apps: ผู้ใช้งานสามารถเปิดดูข้อมูลเซนเซอร์บนมือถือได้โดยตรงแบบ Native In-App "
        "ไม่ต้องสลับไปยังแอป Browser ภายนอก โดยระบบสามารถดึงข้อมูลแบบ Real-time, รองรับการสลับโหนด และมีระบบตอบสนอง Haptic Feedback ที่สมบูรณ์แบบ"
    )
    r.font.name = "TH Sarabun New"
    r.font.size = Pt(13)

    for path in output_paths:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        doc.save(path)
        print(f"[Lab 9 Report] Saved successfully to: {path}")

if __name__ == "__main__":
    targets = [
        os.path.abspath("ใบงาน_9_สร้าง_UI_ด้วย_HTML_Telegram_Mini_Apps.docx"),
        r"c:\Users\user\Downloads\ใบงาน_9_สร้าง_UI_ด้วย_HTML_Telegram_Mini_Apps.docx"
    ]
    create_lab9_report(targets)
