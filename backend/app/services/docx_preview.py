"""docx 在线预览：把实验报告 docx 解析为 HTML（图片内联为 base64）。

无需下载文件即可在网页上审阅 AI 生成的实验报告。

兼容两类图片引用：
1. DrawingML 标准图片：``<a:blip r:embed="rIdX">``
2. VML 兼容图片（WPS/旧版 Office 生成）：``<v:imagedata r:id="rIdX">``（嵌在 w:object 内）
"""
from __future__ import annotations

import base64
import html as html_lib
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from app.services.text_normalize import normalize_text


def _img_to_data_url(document: Document, r_embed: str) -> str:
    """根据关系 ID 取图片字节，转 base64 data URL。"""
    try:
        part = document.part.related_parts[r_embed]
        blob = part.blob
        content_type = part.content_type or "image/png"
        b64 = base64.b64encode(blob).decode("ascii")
        return f"data:{content_type};base64,{b64}"
    except Exception:  # noqa: BLE001
        return ""


def _collect_images(document: Document, element) -> list[str]:
    """收集元素内所有图片的 data URL（兼容 a:blip 与 v:imagedata 两种引用）。"""
    urls: list[str] = []
    # 1) DrawingML：a:blip r:embed
    for blip in element.iter(qn("a:blip")):
        rid = blip.get(qn("r:embed"))
        if rid:
            url = _img_to_data_url(document, rid)
            if url:
                urls.append(url)
    # 2) VML：v:imagedata r:id（旧版/WPS 生成的兼容图片，嵌在 w:object 内）
    #    v: 命名空间不在 docx nsmap 中，按 local-name 匹配
    VML_IMAGEDATA = "{urn:schemas-microsoft-com:vml}imagedata"
    R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    for imagedata in element.iter():
        if imagedata.tag == VML_IMAGEDATA:
            rid = imagedata.get(R_ID) or imagedata.get("id")
            if rid:
                url = _img_to_data_url(document, rid)
                if url:
                    urls.append(url)
    return urls


_FONT_FALLBACKS = {
    "宋体": "SimSun, '宋体', serif",
    "黑体": "SimHei, '黑体', sans-serif",
    "微软雅黑": "'Microsoft YaHei', sans-serif",
    "楷体": "KaiTi, '楷体', serif",
    "仿宋": "FangSong, '仿宋', serif",
}


def _run_html(run) -> str:
    if not run.text:
        return ""
    styles: list[str] = []
    if run.bold:
        styles.append("font-weight:700")
    if run.italic:
        styles.append("font-style:italic")
    if run.underline:
        styles.append("text-decoration:underline")
    if run.font.size is not None:
        styles.append(f"font-size:{run.font.size.pt:g}pt")
    font_name = run.font.name
    try:
        rpr = run._element.rPr
        if rpr is not None and rpr.rFonts is not None:
            east_asia = rpr.rFonts.get(qn("w:eastAsia"))
            if east_asia:
                font_name = east_asia
    except Exception:  # noqa: BLE001
        pass
    if font_name:
        family = _FONT_FALLBACKS.get(font_name, f"'{font_name}', sans-serif")
        styles.append(f"font-family:{family}")
    content = html_lib.escape(normalize_text(run.text)).replace("\n", "<br/>")
    if styles:
        return f'<span style="{";".join(styles)}">{content}</span>'
    return content


def _paragraph_style(p: Paragraph) -> str:
    styles: list[str] = []
    if p.alignment == WD_ALIGN_PARAGRAPH.CENTER:
        styles.append("text-align:center")
    elif p.alignment == WD_ALIGN_PARAGRAPH.RIGHT:
        styles.append("text-align:right")
    elif p.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY:
        styles.append("text-align:justify")
    pPr = p._p.pPr
    indent = pPr.find(qn("w:ind")) if pPr is not None else None
    first_chars = indent.get(qn("w:firstLineChars")) if indent is not None else None
    first_twips = indent.get(qn("w:firstLine")) if indent is not None else None
    if first_chars and str(first_chars).isdigit() and int(first_chars) > 0:
        styles.append(f"text-indent:{int(first_chars) / 100:g}em")
    elif first_twips and str(first_twips).isdigit() and int(first_twips) > 0:
        styles.append(f"text-indent:{int(first_twips) / 20:g}pt")
    elif p.paragraph_format.first_line_indent is not None:
        indent_pt = p.paragraph_format.first_line_indent.pt
        # 只渲染正的首行缩进；悬挂缩进/负缩进（w:hanging、firstLine<0）不能直接转成
        # CSS 负 text-indent，否则表格单元格里的首行会向左溢出边框（实验总结等段落）。
        if indent_pt > 0:
            styles.append(f"text-indent:{indent_pt:g}pt")
    return ";".join(styles)


def _render_paragraph(document: Document, p: Paragraph) -> str:
    """渲染一个段落：保留字号/字体/加粗/对齐/首行缩进 + 内嵌图片。"""
    parts: list[str] = []
    # 图片优先放文字之后
    imgs = _collect_images(document, p._p)
    for run in p.runs:
        html = _run_html(run)
        if html:
            parts.append(html)
    text = "".join(parts)
    img_html = "".join(
        f'<img src="{u}" style="max-width:100%;"/>' for u in imgs
    )
    style = _paragraph_style(p)
    style_attr = f' style="{style}"' if style else ""
    if text.strip() or img_html:
        return f"<p{style_attr}>{text}{img_html}</p>"
    return f"<p{style_attr}>&nbsp;</p>"


def _render_table(document: Document, table: Table) -> str:
    rows: list[str] = []
    for row in table.rows:
        cells: list[str] = []
        seen_cells: set[str] = set()
        for cell in row.cells:
            # 合并单元格会被 row.cells 重复返回，用底层 tc 元素 id 去重
            tc_id = id(cell._tc)
            if tc_id in seen_cells:
                continue
            seen_cells.add(tc_id)
            cell_html = "".join(_render_paragraph(document, p) for p in cell.paragraphs)
            cells.append(f"<td>{cell_html}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return '<table border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse;width:100%;">' + "".join(rows) + "</table>"


def docx_to_html(docx_path: str | Path | bytes | bytearray) -> str:
    """把 docx 渲染为完整 HTML 字符串（含内嵌图片 base64）。

    支持传入文件路径，或直接传入 docx 字节（用于数据库里保存的模板预览）。
    """
    if isinstance(docx_path, (bytes, bytearray)):
        import io

        document = Document(io.BytesIO(bytes(docx_path)))
    else:
        document = Document(str(docx_path))

    # 按文档 body 顺序遍历段落与表格，保持原始顺序
    body = document.element.body
    blocks: list[str] = []
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            blocks.append(_render_paragraph(document, Paragraph(child, document)))
        elif child.tag == qn("w:tbl"):
            blocks.append(_render_table(document, Table(child, document)))

    content = "\n".join(blocks)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<style>
  body {{ font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 14px;
         color: #303133; line-height: 1.7; margin: 0; padding: 16px; background: #fff;
         line-break: strict; word-break: normal; overflow-wrap: break-word; }}
  * {{ box-sizing: border-box; }}
  table {{ margin: 12px 0; width: 100%; max-width: 100%; }}
  td, th {{ vertical-align: top; text-align: left; padding: 6px; max-width: 100%;
            overflow-wrap: anywhere; word-break: break-word; }}
  p {{ margin: 6px 0; max-width: 100%; line-break: strict; word-break: normal;
       overflow-wrap: anywhere; }}
  img {{ display: block; margin: 8px auto; border: 1px solid #ebeef5; border-radius: 4px; }}
</style>
</head>
<body>
{content}
</body>
</html>"""
