"""解决方案文档生成工具：generate_solution_doc —— 生成标准化的 Word 方案文档。

供客户经理数字员工使用，在拜访客户后根据客户信息和推荐产品生成方案文档。
文档包含：客户信息、需求分析、推荐产品方案表格、方案优势、售后服务承诺。
"""
import re
import time
import uuid
from datetime import datetime

from docx import Document                     # python-docx：Word 文档操作库
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from langchain.tools import tool
from langgraph.config import get_config

from app.paths import WORKSPACE_DATA

DATA_DIR = WORKSPACE_DATA        # 文档输出目录


def _safe_filename_part(value: str) -> str:
    """Keep user-supplied names inside a plain filename component."""
    value = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", str(value))
    value = value.strip(" ._")[:80]
    return value or "未命名客户"


@tool
def generate_solution_doc(
    customer_name: str,
    company: str = "",
    analysis: str = "",
    products: str = "",
    total_amount: str = "",
    notes: str = "",
) -> str:
    """【生成方案文档】根据客户信息和推荐产品生成标准化的 Word 解决方案文档。

    客户经理完成客户拜访后调用此工具生成可交付的方案文档。

    参数:
        customer_name: 客户姓名/称呼
        company: 客户所属企业名称（可选）
        analysis: 客户需求分析说明文字
        products: 推荐产品清单，每行格式：产品名 数量 单价 小计（空格分隔）
        total_amount: 方案总金额（字符串，如 "9788.00"）
        notes: 备注信息（可选）
    返回:
        生成的 Word 文档文件路径
    """
    # 获取当前用户 ID，用于按用户隔离文档目录。
    # 注意：user_id == "default" 是合法值（legacy 会话/IM 频道归属 default 用户），
    # 真正的风险是 get_config() 取不到时静默回退 "default" 把文档写进共享目录。
    # 因此：取不到运行时上下文 → 显式报错；config 里有明确 user_id（含 default）→ 正常使用。
    try:
        cfg = get_config() or {}
        user_id = (cfg.get("configurable") or {}).get("user_id")
    except Exception as e:
        raise RuntimeError(f"无法获取运行时上下文以确定用户身份，拒绝生成文档：{e}")
    if not user_id:
        raise RuntimeError(
            "运行时上下文中缺少 user_id，为避免文档写入错误的用户目录已拒绝生成。"
            "请在正常会话运行时调用此工具。"
        )

    customer_name = str(customer_name or "").strip()
    if not customer_name:
        raise ValueError("customer_name 不能为空。")

    # 用户专属文档目录（workspace/data/<user_id>/）。显式检查路径边界，
    # 避免异常身份值把文件写出工作区。
    data_root = DATA_DIR.resolve()
    user_dir = (data_root / str(user_id)).resolve()
    if not user_dir.is_relative_to(data_root):
        raise RuntimeError("运行时用户目录无效，拒绝在工作区外写入文档。")
    user_dir.mkdir(parents=True, exist_ok=True)

    # 生成唯一文件名，客户名只作为普通文件名片段。
    ts = time.strftime("%Y%m%d_%H%M%S")
    filename = f"解决方案_{_safe_filename_part(customer_name)}_{ts}_{uuid.uuid4().hex[:8]}.docx"
    filepath = user_dir / filename

    doc = Document()

    # ---- 页面设置：A4 纸，2.5cm 页边距 ----
    section = doc.sections[0]
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)

    # ---- 封面标题 ----
    title = doc.add_heading("", level=0)
    run = title.add_run("客户解决方案")
    run.font.size = Pt(22)
    run.font.color.rgb = RGBColor(0x1E, 0x40, 0x73)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ---- 副标题：客户名称 + 企业 ----
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = sub.add_run(f"{customer_name}{'（' + company + '）' if company else ''}")
    run.font.size = Pt(14)
    run.font.color.rgb = RGBColor(0x47, 0x68, 0x9A)

    # ---- 日期 ----
    date_p = doc.add_paragraph()
    date_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = date_p.add_run(f"编制日期：{datetime.now().strftime('%Y年%m月%d日')}")
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

    doc.add_paragraph()  # 空行

    # ---- 一、客户信息 ----
    doc.add_heading("一、客户信息", level=1)
    p = doc.add_paragraph()
    p.add_run(f"客户名称：").bold = True
    p.add_run(f"{customer_name}")
    if company:
        p2 = doc.add_paragraph()
        p2.add_run(f"所属企业：").bold = True
        p2.add_run(f"{company}")

    # ---- 二、需求分析 ----
    if analysis:
        doc.add_heading("二、需求分析", level=1)
        doc.add_paragraph(analysis)

    # ---- 三、推荐产品方案（带表格） ----
    doc.add_heading("三、推荐产品方案", level=1)
    if products:
        # 按行解析产品清单
        lines = [l.strip() for l in products.strip().split("\n") if l.strip()]
        if lines:
            # 创建表格：表头 + 数据行，4列（产品名/数量/单价/小计）
            table = doc.add_table(rows=1 + len(lines), cols=4)
            table.style = "Light Grid Accent 1"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER

            # 表头行
            headers = ["产品名称", "数量", "单价（元）", "小计（元）"]
            for i, h in enumerate(headers):
                cell = table.rows[0].cells[i]
                cell.text = h
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        run.bold = True
                        run.font.size = Pt(10)

            # 数据行
            for idx, line in enumerate(lines):
                parts = line.split()
                for i, part in enumerate(parts):
                    if i < 4:
                        table.rows[idx + 1].cells[i].text = part
        else:
            doc.add_paragraph(products)

    # ---- 方案总金额（醒目红色） ----
    if total_amount:
        p = doc.add_paragraph()
        p.add_run("\n方案总金额：").bold = True
        run = p.add_run(f"¥{total_amount}")
        run.font.size = Pt(14)
        run.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)

    # 只写入调用方提供的业务内容，不附带未经确认的价格、质保或服务承诺。
    if notes:
        doc.add_heading("四、方案备注", level=1)
        doc.add_paragraph(notes)

    # ---- 页脚声明 ----
    doc.add_paragraph()
    footer_p = doc.add_paragraph()
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer_p.add_run("— 本方案由 UniEmployee 生成，内容以确认的业务信息为准 —")
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0xAA, 0xAA, 0xAA)
    run.italic = True

    # 保存文档到用户专属目录
    doc.save(str(filepath))
    return f"解决方案文档已生成：{filepath}"
