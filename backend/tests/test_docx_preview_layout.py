"""DOCX 在线预览布局：负首行/悬挂缩进不能向左溢出表格单元格。"""
from __future__ import annotations

import io

import docx
from docx.oxml.ns import qn
from docx.shared import Pt

from app.services.docx_preview import docx_to_html


def _build_html(set_indent) -> str:
    document = docx.Document()
    table = document.add_table(rows=1, cols=1)
    paragraph = table.cell(0, 0).paragraphs[0]
    paragraph.add_run("这次实验我从给虚拟机加硬盘开始，一步步完成磁盘分区与挂载。")
    test_paragraph = table.cell(0, 0).paragraphs[0]
    set_indent(test_paragraph)
    buf = io.BytesIO()
    document.save(buf)
    return docx_to_html(buf.getvalue())


def test_negative_first_line_indent_is_not_rendered_as_negative_css() -> None:
    def set_indent(p):
        p.paragraph_format.first_line_indent = Pt(-13.65)

    html = _build_html(set_indent)
    assert "text-indent:-" not in html
    assert "这次实验我从给虚拟机加硬盘开始" in html


def test_hanging_indent_attributes_do_not_overflow_cell() -> None:
    def set_indent(p):
        pPr = p._p.get_or_add_pPr()
        ind = pPr.find(qn("w:ind"))
        if ind is None:
            ind = pPr.makeelement(qn("w:ind"), {})
            pPr.append(ind)
        ind.set(qn("w:leftChars"), "-130")
        ind.set(qn("w:left"), "0")
        ind.set(qn("w:hangingChars"), "130")
        ind.set(qn("w:hanging"), "273")

    html = _build_html(set_indent)
    assert "text-indent:-" not in html
    assert "text-indent:" not in html.split("这次实验我从", 1)[0].split("<p", 1)[-1]
    assert "overflow-wrap: anywhere" in html
    assert "padding: 6px" in html


def test_positive_first_line_indent_is_still_preserved() -> None:
    def set_indent(p):
        p.paragraph_format.first_line_indent = Pt(21)

    html = _build_html(set_indent)
    assert "text-indent:21pt" in html
