"""实验报告 docx 生成。

读取实验报告模板 docx（学习通附件），填充：
- 学号 / 姓名
- 实验过程（每一步：文字说明 + 终端截图）
- 实验总结
输出到数据目录，命名为「学号-姓名-实验N.docx」。
模板结构与 FK_HW 一致：表格0（课程/班级/学号/姓名）+ 表格1（项目名/时间/目的/仪器/原理/过程/总结）。
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm
from docx.text.paragraph import Paragraph

from app.core.settings import get_settings
from app.services.text_normalize import normalize_text, strip_answer_prefix
from app.utils.logger import logger


_WIN_OCR_PS = r"""
param([string]$Dir)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($WinRtTask, $ResultType) {
  $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
  $netTask = $asTask.Invoke($null, @($WinRtTask))
  $netTask.Wait(-1) | Out-Null
  $netTask.Result
}
$null=[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.DataWriter,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$files = Get-ChildItem -LiteralPath $Dir -Filter '*.png' | Sort-Object Name
foreach($f in $files){
  $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
  $writer = New-Object Windows.Storage.Streams.DataWriter($stream)
  $bytes = [System.IO.File]::ReadAllBytes($f.FullName)
  $writer.WriteBytes($bytes)
  [void](Await ($writer.StoreAsync()) ([uint32]))
  $writer.DetachStream() | Out-Null
  [void]$stream.Seek(0)
  $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  foreach($line in $result.Lines){
    $words = @($line.Words)
    $top = ($words | ForEach-Object { $_.BoundingRect.Top } | Measure-Object -Minimum).Minimum
    $left = ($words | ForEach-Object { $_.BoundingRect.Left } | Measure-Object -Minimum).Minimum
    Write-Output ("{0}`t{1}`t{2}`t{3}" -f $f.Name,[math]::Round($top),[math]::Round($left),$line.Text)
  }
}
"""

# 按图片内容哈希缓存 OCR 结果，避免同一内嵌图片在一次任务中重复调用 PowerShell
_OCR_CACHE: dict[str, str] = {}


def _clean_ocr_code_line(line: str) -> str:
    """清理代码 OCR 的常见系统性误差（引号内空格、顿号冒充反引号等）。"""
    line = re.sub(r"\b0\s*K\s*(\d)\b", r"OK\1", line)
    line = line.replace("echO", "echo")
    # OCR 常把命令替换的反引号识别成顿号「、」或「'」
    line = re.sub(r"、\s*([A-Za-z_][\w-]*)\s*、?", lambda m: "`" + m.group(1) + "`", line)
    # 赋值行末尾的孤立右方括号/竖线多为 OCR 噪点
    line = re.sub(r"^(\s*[A-Za-z_]\w*=[A-Za-z0-9_./-]+)[\]|]\s*$", r"\1", line)
    # 去掉成对引号内部首尾的多余空格（OCR 常在 " 与内容之间插入空格）
    out: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch in "\"'":
            j = i + 1
            buf: list[str] = []
            while j < n and line[j] != ch:
                buf.append(line[j])
                j += 1
            if j < n:
                out.append(ch + "".join(buf).strip() + ch)
                i = j + 1
                continue
        out.append(ch)
        i += 1
    return "".join(out).strip()


def _ocr_image_bytes(blob: bytes) -> str:
    """用 Windows 内置 OCR 读取模板内嵌图片文字。

    先按水平像素投影切出每一行代码，再逐行放大识别，避免整图识别时把
    「echo」和后面的字符串拆成两行或混淆引号；同一张图片只 OCR 一次并缓存。
    """
    key = hashlib.sha256(blob).hexdigest()
    if key in _OCR_CACHE:
        return _OCR_CACHE[key]
    text = ""
    try:
        if os.name == "nt":
            ps = shutil.which("powershell.exe")
            if ps:
                from PIL import Image, ImageOps

                img = Image.open(io.BytesIO(blob)).convert("RGB")
                width, height = img.size
                px = img.load()
                bg = px[0, 0]

                def is_ink(x: int, y: int) -> bool:
                    r, g, b = px[x, y]
                    return max(abs(r - bg[0]), abs(g - bg[1]), abs(b - bg[2])) > 18

                row_has_ink = [
                    any(is_ink(x, y) for x in range(width)) for y in range(height)
                ]
                bands: list[tuple[int, int]] = []
                start: int | None = None
                for y, has_ink in enumerate(row_has_ink):
                    if has_ink and start is None:
                        start = y
                    elif not has_ink and start is not None:
                        if y - start >= 4:
                            bands.append((start, y))
                        start = None
                if start is not None and height - start >= 4:
                    bands.append((start, height))

                with tempfile.TemporaryDirectory(prefix="xxt_ocr_") as td:
                    td_path = Path(td)
                    if bands:
                        for idx, (y0, y1) in enumerate(bands, 1):
                            xs = [
                                x
                                for x in range(width)
                                if any(is_ink(x, y) for y in range(y0, y1))
                            ]
                            if not xs:
                                continue
                            crop = img.crop(
                                (
                                    max(0, min(xs) - 4),
                                    max(0, y0 - 3),
                                    min(width, max(xs) + 5),
                                    min(height, y1 + 3),
                                )
                            )
                            gray = ImageOps.grayscale(crop).point(
                                lambda p: 0 if p < 235 else 255
                            )
                            scale = 4
                            scaled = gray.resize(
                                (gray.width * scale, gray.height * scale),
                                Image.Resampling.LANCZOS,
                            )
                            scaled.save(td_path / f"line_{idx:03d}.png")
                    else:
                        # 没有检测到明显行带时退回整图识别
                        gray = ImageOps.grayscale(img).point(
                            lambda p: 0 if p < 235 else 255
                        )
                        scale = 3
                        scaled = gray.resize(
                            (gray.width * scale, gray.height * scale),
                            Image.Resampling.LANCZOS,
                        )
                        scaled.save(td_path / "line_001.png")
                    ps_path = td_path / "ocr.ps1"
                    ps_path.write_text(_WIN_OCR_PS, encoding="utf-8")
                    proc = subprocess.run(
                        [
                            ps,
                            "-NoProfile",
                            "-ExecutionPolicy",
                            "Bypass",
                            "-File",
                            str(ps_path),
                            str(td_path),
                        ],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=25,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                if proc.returncode == 0 and proc.stdout.strip():
                    raw_by_file: dict[str, list[tuple[float, float, str]]] = {}
                    for ln in proc.stdout.splitlines():
                        parts = ln.split("\t", 3)
                        if len(parts) != 4:
                            continue
                        try:
                            top = float(parts[1])
                            left = float(parts[2])
                        except ValueError:
                            continue
                        word_text = parts[3].strip()
                        if word_text:
                            raw_by_file.setdefault(parts[0], []).append(
                                (top, left, word_text)
                            )
                    lines: list[str] = []
                    for fname in sorted(raw_by_file):
                        raw = sorted(raw_by_file[fname], key=lambda item: (item[0], item[1]))
                        # 同一代码行里不同颜色的词（如 echo 和后面的字符串）用纵坐标合并
                        tolerance = 28.0
                        groups: list[list[Any]] = []
                        for top, left, word_text in raw:
                            if not groups or abs(top - groups[-1][0]) > tolerance:
                                groups.append([top, [(left, word_text)]])
                            else:
                                groups[-1][1].append((left, word_text))
                        for _, items in groups:
                            line = " ".join(
                                t for _, t in sorted(items, key=lambda x: x[0])
                            ).strip()
                            # 常见 OCR 混淆修正，其余错字交给 AI 结合 Shell 语法还原
                            line = _clean_ocr_code_line(line)
                            if line:
                                lines.append(line)
                    text = "\n".join(line for line in lines if line)
                else:
                    logger.debug("内嵌图片 OCR 未返回结果：{}", (proc.stderr or "")[:200])
    except Exception as exc:  # noqa: BLE001
        logger.debug("内嵌图片 OCR 失败：{}", exc)
    _OCR_CACHE[key] = text
    return text


def _ocr_paragraph_image(p: Paragraph) -> str:
    texts: list[str] = []
    try:
        for blip in p._p.xpath(".//a:blip"):
            rid = blip.get(qn("r:embed"))
            if not rid:
                continue
            part = p.part.related_parts.get(rid)
            blob = getattr(part, "blob", None)
            if not blob:
                continue
            ocr = _ocr_image_bytes(blob)
            if ocr.strip():
                texts.append(ocr.strip())
    except Exception as exc:  # noqa: BLE001
        logger.debug("读取模板内嵌图片失败：{}", exc)
    return "\n".join(texts)


def _set_para_text(p: Paragraph, text: str) -> None:
    text = normalize_text(text)
    runs = p.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r.text = ""
    else:
        p.add_run(text)


def _fill_cell_text(cell: Any, text: str) -> None:
    _set_para_text(cell.paragraphs[0], text)


def _insert_image_after(par: Paragraph, img_path: str, width_cm: float = 15.0) -> Paragraph:
    new_p = OxmlElement("w:p")
    par._p.addnext(new_p)
    np = Paragraph(new_p, par._parent)
    run = np.add_run()
    run.add_picture(img_path, width=Cm(width_cm))
    return np


def _clear_cell_paragraphs(cell: Any, keep_first: bool = True) -> None:
    """清空单元格内段落（保留首段作为占位），便于重新填充。"""
    paras = cell.paragraphs
    if len(paras) <= 1:
        return
    for p in paras[1:]:
        p._p.getparent().remove(p._p)
    if keep_first and paras:
        _set_para_text(paras[0], paras[0].text)


def _find_row_by_label(table: Any, label: str) -> Any:
    for r in table.rows:
        if r.cells[0].text.strip().startswith(label):
            return r
    return None


def extract_experiment_label(text: str) -> str:
    """从「实验十：Shell命令脚本」「20261208-实验十」等文本提取「实验N」。"""
    m = re.search(r"实验\s*([0-9一二三四五六七八九十百零〇两]+)", text or "")
    return f"实验{m.group(1)}" if m else ""


def _has_drawing(p: Paragraph) -> bool:
    xml = p._p.xml
    return "<w:drawing" in xml or "<w:pict" in xml


def _remove_empty_paragraphs(cell: Any, keep_first: bool = True) -> None:
    """移除正文中的空白占位段落（保留首段标题及含图片的段落）。"""
    paras = list(cell.paragraphs)
    for p in paras[1 if keep_first else 0:]:
        if p.text.strip() or _has_drawing(p):
            continue
        p._p.getparent().remove(p._p)


def _add_text_paragraph(cell: Any, text: str, *, bold: bool = False) -> Paragraph:
    p = cell.add_paragraph()
    _set_para_text(p, text)
    if bold and p.runs:
        p.runs[0].bold = True
    return p


def _fill_student_fields(d: Any, student_id: str, student_name: str) -> None:
    if not d.tables:
        return
    t0 = d.tables[0]
    for row in t0.rows:
        label = row.cells[0].text.strip()
        if label.startswith("学") and len(row.cells) > 1:
            _fill_cell_text(row.cells[1], student_id)
        elif label.startswith("姓") and len(row.cells) > 1:
            _fill_cell_text(row.cells[1], student_name)


def _sync_project_title(
    d: Any,
    assignment_title: str,
    project_title: str,
) -> str:
    """保留模板项目原标题；仅在明确冲突时按作业实验编号或 AI 建议修正。"""
    t1 = d.tables[1]
    title_row = t1.rows[0]
    if len(title_row.cells) < 2:
        return ""
    original = title_row.cells[1].text.strip()
    resolved = original
    explicit = str(project_title or "").strip()
    assignment_label = extract_experiment_label(assignment_title)
    template_label = extract_experiment_label(original)
    has_label_conflict = bool(
        assignment_label and template_label and assignment_label != template_label
    )
    if explicit and explicit != original:
        resolved = explicit
        # AI 给出的标题若仍带着冲突的模板编号，则同步替换为作业的实验编号
        if (
            has_label_conflict
            and template_label in resolved
            and assignment_label not in resolved
        ):
            resolved = resolved.replace(template_label, assignment_label, 1)
    elif has_label_conflict:
        # FK_HW 的人工修正方式：只替换实验编号，保留原标题的实验主题
        resolved = original.replace(template_label, assignment_label, 1)
    if resolved and resolved != original:
        _fill_cell_text(title_row.cells[1], resolved)

    # 课程标题段落如「课程实验十一」与作业实验编号不一致时同步修正
    resolved_label = extract_experiment_label(resolved) or assignment_label
    if resolved_label:
        for p in d.paragraphs:
            text = p.text.strip()
            if re.fullmatch(r"课程实验\s*[0-9一二三四五六七八九十百零〇两]+", text):
                target = f"课程{resolved_label}"
                if text != target:
                    _set_para_text(p, target)
    return resolved


def _get_process_cell(d: Any) -> Any:
    if len(getattr(d, "tables", [])) < 2:
        return None
    row = _find_row_by_label(d.tables[1], "实验过程")
    return row.cells[0] if row is not None else None


def _is_screenshot_marker(text: str) -> bool:
    return any(token in (text or "") for token in ("截图", "截屏", "屏幕截图"))


def _is_numbered_task_start(text: str) -> bool:
    return bool(re.match(r"^\s*(?:\d+|[一二三四五六七八九十]+)\s*[、.．)）]", text or ""))


def _regular_descriptions(cell: Any) -> list[str] | None:
    """规则模板（每条描述后紧跟空填写位）返回描述列表；否则返回 None。"""
    paras = cell.paragraphs[1:]
    descs = [p for p in paras if p.text.strip()]
    if not descs:
        return None
    blanks = sum(1 for p in paras if not p.text.strip() and not _has_drawing(p))
    adjacency = 0
    for i, p in enumerate(paras[:-1]):
        nxt = paras[i + 1]
        if p.text.strip() and not nxt.text.strip() and not _has_drawing(nxt):
            adjacency += 1
    if blanks >= len(descs) and adjacency / len(descs) >= 0.8:
        return [p.text.strip() for p in descs]
    return None


def _extract_process_tasks_from_cell(
    cell: Any, *, with_ocr: bool = False
) -> list[dict[str, Any]]:
    """把不规则模板的「实验过程」切成逻辑任务。

    切分规则（适配实验十这类任务说明、代码片段、内嵌图片混排的模板）：
    - 一段以「截图 / 截屏」收尾，视为一个任务结束（一问一图）；
    - 遇到「8、…」「9、…」等编号开头且当前已有任务内容时，开始新任务；
    - 任务内部的代码片段、说明行、内嵌图片归入同一任务。
    """
    paras = cell.paragraphs
    tasks: list[dict[str, Any]] = []
    current: list[int] = []

    def flush() -> None:
        nonlocal current
        if not current:
            return
        texts: list[str] = []
        for idx in current:
            text = paras[idx].text.strip()
            if text:
                texts.append(text)
            elif _has_drawing(paras[idx]):
                ocr = _ocr_paragraph_image(paras[idx]) if with_ocr else ""
                if ocr:
                    texts.append(
                        "【模板内嵌图片 OCR（按行对齐，可能有 OCR 错字；这是模板给出的代码/示例，"
                        "请按 Shell 语法还原准确代码，不要套用其他示例）】\n" + ocr
                    )
                else:
                    texts.append("【模板内嵌图片：代码/示例，需结合上下文与参考资料理解】")
        tasks.append({"paragraph_indexes": list(current), "text": "\n".join(texts)})
        current = []

    for idx in range(1, len(paras)):
        p = paras[idx]
        text = p.text.strip()
        has_img = _has_drawing(p)
        if not text and not has_img:
            continue
        if text and _is_numbered_task_start(text) and current:
            # 「4.1 / 5.1 / 29.1」这类子编号前的「4、CentOS 清理…」「5、添加源…」
            # 「恢复数据库」是父级小标题，没有要求单独截图：归入下面的第一个子任务，
            # 不要给父标题单独生成一条作答与截图。整数编号（8、）才是新的大任务。
            is_sub_item = bool(re.match(r"^\d+\.\d+", text))
            if not is_sub_item:
                flush()
        current.append(idx)
        if text and _is_screenshot_marker(text):
            flush()
    flush()
    return tasks


def get_experiment_tasks(
    template_path: str | Path, *, with_ocr: bool = False
) -> list[dict[str, Any]]:
    """读取实验模板过程并返回逻辑任务列表（供 AI 对齐与 docx 回填共用）。"""
    try:
        d = docx.Document(str(template_path))
    except Exception:  # noqa: BLE001
        return []
    cell = _get_process_cell(d)
    if cell is None:
        return []
    regular = _regular_descriptions(cell)
    if regular is not None:
        return [{"paragraph_indexes": [], "text": t} for t in regular]
    return _extract_process_tasks_from_cell(cell, with_ocr=with_ocr)


def experiment_task_brief(template_path: str | Path, *, with_ocr: bool = True) -> str:
    """生成给 AI 的任务清单，强制「一问一图、一个任务一条 step」。"""
    tasks = get_experiment_tasks(template_path, with_ocr=with_ocr)
    if not tasks:
        return ""
    lines = [
        f"【模板实验过程任务清单（一问一图：共 {len(tasks)} 个任务，steps 必须恰好 {len(tasks)} 条且按顺序一一对应）】"
    ]
    for i, task in enumerate(tasks, 1):
        lines.append(f"任务 {i}（1 条 step + 1 张截图）：")
        for part in str(task.get("text") or "").splitlines():
            if part.strip():
                lines.append("  " + part.strip())
    return "\n".join(lines)


def _fill_process_cell(cell: Any, steps: list[dict[str, Any]]) -> None:
    """按 FK_HW 的方式填写实验过程，同时兼容任务/代码/多空行混排模板。

    - 规则模板（每个任务描述后紧跟一个空段，且描述数 == 步骤数）：
      保留模板描述，在空段写入步骤说明，并在其后插入终端截图；
    - 纯空白模板（实验一）：直接把步骤文字 + 截图写入空段；
    - 不规则模板（如任务、代码片段、内嵌图片混排）：按「截图 / 截屏」等任务结束语
      切成逻辑任务；当步骤数 == 逻辑任务数时，逐个任务就地填写文字 + 截图（一问一图）；
      若模型输出与任务清单仍不一致，才兜底追加到末尾，避免丢失模板原文。
    """
    paras = cell.paragraphs
    if not paras:
        for i, st in enumerate(steps, 1):
            text = f"{i}. {st.get('text', '')}".strip()
            np = _add_text_paragraph(cell, text)
            img = st.get("image", "")
            if img and Path(img).exists():
                _insert_image_after(np, img)
        return

    content = paras[1:]
    descs = [p for p in content if p.text.strip()]
    empties = [p for p in content if not p.text.strip()]

    if descs and len(descs) == len(steps):
        # 规则模板：FK_HW render_docx.py 的逐项填空方式
        for desc, st in zip(descs, steps):
            nxt_el = desc._p.getnext()
            target = None
            if nxt_el is not None and nxt_el.tag == qn("w:p"):
                np = Paragraph(nxt_el, desc._parent)
                if not np.text.strip():
                    target = np
            if target is None:
                blank = OxmlElement("w:p")
                desc._p.addnext(blank)
                target = Paragraph(blank, desc._parent)
            _set_para_text(target, str(st.get("text", "")))
            img = st.get("image", "")
            if img and Path(img).exists():
                _insert_image_after(target, img)
        return

    if not descs and empties and len(steps) <= len(empties):
        # 纯空白模板（实验一）：保留首段标题，空段直接填编号文字 + 截图
        for i, st in enumerate(steps):
            target = empties[i]
            _set_para_text(target, f"{i + 1}. {st.get('text', '')}")
            img = st.get("image", "")
            if img and Path(img).exists():
                _insert_image_after(target, img)
        return

    # 不规则模板：先按任务结束语就地回填（一问一图，不把步骤堆到末尾）
    tasks = _extract_process_tasks_from_cell(cell)
    if tasks and len(tasks) == len(steps):
        used_targets: set[Any] = set()
        for task, st in zip(tasks, steps):
            anchor = paras[task["paragraph_indexes"][-1]]
            target = None
            nxt_el = anchor._p.getnext()
            if nxt_el is not None and nxt_el.tag == qn("w:p"):
                cand = Paragraph(nxt_el, anchor._parent)
                if not cand.text.strip() and not _has_drawing(cand):
                    target = cand
            if target is None:
                blank = OxmlElement("w:p")
                anchor._p.addnext(blank)
                target = Paragraph(blank, anchor._parent)
            used_targets.add(target._p)
            _set_para_text(target, str(st.get("text", "")))
            img = st.get("image", "")
            if img and Path(img).exists():
                _insert_image_after(target, img)
        # 清理未被使用的多余空段（保留模板内嵌图片与已填写的答案/截图）
        for p in list(cell.paragraphs)[1:]:
            if not p.text.strip() and not _has_drawing(p) and p._p not in used_targets:
                p._p.getparent().remove(p._p)
        return

    # 兜底：保留原任务说明/代码，清掉多余空白后追加作答步骤与截图
    _remove_empty_paragraphs(cell, keep_first=True)
    _add_text_paragraph(cell, "实验步骤与运行结果：", bold=True)
    for i, st in enumerate(steps, 1):
        text = f"{i}. {st.get('text', '')}".strip()
        np = _add_text_paragraph(cell, text)
        img = st.get("image", "")
        if img and Path(img).exists():
            _insert_image_after(np, img)


def _fill_summary_cell(cell: Any, summary: str) -> None:
    """保留模板总结标题，在第一个空段填入总结；没有空段则新增段落。"""
    paras = cell.paragraphs
    header_idx = 0
    for i, p in enumerate(paras):
        if p.text.strip():
            header_idx = i
            break
    target = next((p for p in paras[header_idx + 1:] if not p.text.strip()), None)
    if target is None:
        target = cell.add_paragraph()
    _set_para_text(target, summary)


def build_report_docx(
    template_path: str | Path,
    steps: list[dict[str, Any]],
    summary: str,
    *,
    out_path: str | Path,
    student_id: str,
    student_name: str,
    title: str = "",
    project_title: str = "",
) -> str:
    """根据模板生成实验报告 docx。

    steps: [{"text": 步骤文字, "cmd": 命令, "output": 输出, "image": 截图路径}, ...]
    title 为作业标题（用于校正模板中明显错配的实验编号）；project_title 为 AI 建议的项目名称。
    """
    d = docx.Document(str(template_path))

    # 表格0：按标签填写学号 / 姓名
    _fill_student_fields(d, student_id, student_name)

    # 表格1：保留/校正项目名，再填实验过程与总结
    resolved_title = _sync_project_title(d, title, project_title)
    t1 = d.tables[1]

    process_row = _find_row_by_label(t1, "实验过程")
    summary_row = _find_row_by_label(t1, "实验总结")

    if process_row is None or summary_row is None:
        raise ValueError("模板结构异常：未找到「实验过程」或「实验总结」行")

    # ---- 实验过程：按模板结构填写（保留任务描述/代码示例，插入文字 + 截图）----
    process_cell = process_row.cells[0]
    _fill_process_cell(process_cell, steps)

    # ---- 实验总结 ----
    summary_cell = summary_row.cells[0]
    _fill_summary_cell(summary_cell, summary)

    d.save(str(out_path))
    return str(out_path)


def sanitize_filename(name: str) -> str:
    """清理文件名中的非法字符。"""
    return re.sub(r'[\\/:*?"<>|\s]+', "-", name).strip("-")


def find_qa_answer_paragraphs(docx_path: str | Path) -> list[Paragraph]:
    """在问答型 docx 模板中定位「答：」段落（用于填答案）。

    问答型模板结构：题目段落 + 「答：」段落（其后可能跟空段），
    学号/姓名在表格0。区别于实验报告模板（含「实验过程」表格）。
    """
    d = docx.Document(str(docx_path))
    answers: list[Paragraph] = []
    for p in d.paragraphs:
        if p.text.strip().startswith("答"):
            answers.append(p)
    return answers


def build_qa_docx(
    template_path: str | Path,
    answers: list[str],
    *,
    out_path: str | Path,
    student_id: str,
    student_name: str,
) -> str:
    """根据问答型模板生成作业 docx：填学号/姓名 + 在「答：」后填答案。

    answers 顺序与模板中「答：」段落一一对应。
    """
    d = docx.Document(str(template_path))

    # 学号 / 姓名（表格0）
    if d.tables:
        t0 = d.tables[0]
        # 找到「学号」「姓名」所在行
        for row in t0.rows:
            label = row.cells[0].text.strip()
            if label.startswith("学"):
                _fill_cell_text(row.cells[1], student_id)
            elif label.startswith("姓"):
                _fill_cell_text(row.cells[1], student_name)

    # 在「答：」段落后填答案（用当前文档对象 d 的段落，保证保存的是同一个对象）
    answer_paras = [p for p in d.paragraphs if p.text.strip().startswith("答")]
    for i, p in enumerate(answer_paras):
        if i >= len(answers):
            break
        ans = strip_answer_prefix(answers[i])
        # 「答：」段落已有文字「答：」，在其后追加答案
        _set_para_text(p, f"答：{ans}")

    d.save(str(out_path))
    return str(out_path)
