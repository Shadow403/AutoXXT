"""AI 工具调用：理解作业的提交形式要求，并调用工具生成真实文件。"""
from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.settings import get_settings
from app.models.schemas import Assignment, Question
from app.services.student_profile import (
    apply_student_placeholders,
    effective_persona_prompt,
    load_student_profile,
    missing_filename_fields,
    profile_to_text,
    resolve_filename_pattern,
)
from app.services.submission_files import (
    EXTENSIONS,
    create_submission_file,
    normalize_format,
)
from app.services.templates import get_template, templates_for_script
from app.utils.logger import logger


# ---------------------------------------------------------------------------
# 工具定义（OpenAI / DeepSeek chat/completions tools 格式）
# ---------------------------------------------------------------------------

SUBMISSION_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "declare_submission_decision",
            "description": (
                "必须先调用：判断这份作业是否真的需要额外提交文件。"
                "普通在线选择题、判断题、填空题、简答题（逐题在线作答）不是文件提交任务，"
                "requires_files=false，绝不能因为“没有规定格式”就按常规生成 Word/PDF。"
                "只有题目/要求明确写了要提交、导出、上传文件，或指定文件格式/命名方式时，才 requires_files=true 并列出格式。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "requires_files": {
                        "type": "boolean",
                        "description": "这份作业是否属于需要生成并提交文件的类型。",
                    },
                    "formats": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "需要提交的文件格式（如 pdf/docx/txt/md/pptx/xlsx）；无需文件时为空数组。",
                    },
                    "reason": {
                        "type": "string",
                        "description": "简短说明判断依据（是否明确要求提交文件/格式/命名）。",
                    },
                },
                "required": ["requires_files", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_student_profile",
            "description": (
                "获取当前「模拟学生本人」的学生档案信息和人格提示词。"
                "生成提交文件命名或需要学生姓名、学号时先调用此工具。"
            ),
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_submission_file",
            "description": (
                "根据作业要求生成真实可提交的文件（内容已由系统准备好，无需传入正文）。"
                "理解到作业要求提交 PDF/Word/TXT/Markdown 文件后必须调用本工具，而不是只文字描述。"
                "若同时要求多种格式，可多次调用。若脚本先生成了 docx，可用 source_file 指向它调用本工具转成 PDF，"
                "由内置 HTML→PDF 引擎完成自然行文换行（禁止标点落行首），不要自己写粗糙逐字符换行。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "format": {
                        "type": "string",
                        "enum": ["pdf", "docx", "txt", "md"],
                        "description": "提交文件格式；Word/WPS/文档 对应 docx。",
                    },
                    "filename": {
                        "type": "string",
                        "description": (
                            "最终文件名（不含路径）。必须遵守作业中的命名要求并代入学生真实姓名/学号，"
                            "例如作业说命名为“姓名+学号”则填“测试学生202600000001.pdf”。"
                            "没有命名要求时用有意义的标题+姓名。"
                        ),
                    },
                    "title": {
                        "type": "string",
                        "description": "文件标题，通常用作业标题。",
                    },
                    "source_file": {
                        "type": "string",
                        "description": (
                            "可选：SUBMISSION_DIR 中已经生成的源文件名，如先用脚本生成“期末报告.docx”，"
                            "再填 source_file='期末报告.docx' + format='pdf' 将其转换为排版良好的 PDF；"
                            "format=docx 时则按最终命名复制该源文件。"
                        ),
                    },
                    "reason": {
                        "type": "string",
                        "description": "简短说明依据作业中的哪句提交要求选择此格式与文件名。",
                    },
                },
                "required": ["format", "filename"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_submission_script",
            "description": (
                "让 AI 现场编写一段 Python 脚本并立即执行，用于自然语言中不确定/少见的提交要求"
                "（如特殊版式、少见文件格式、需要转换/拆分/合并/重命名等），或内置 create_submission_file 无法满足时。"
                "脚本在临时目录运行，最终交付文件必须写入环境变量 SUBMISSION_DIR 指向的目录；"
                "可读取 SUBMISSION_CONTENT_PATH（已生成正文的 Markdown）、SUBMISSION_PROFILE_PATH（学生档案 JSON）、"
                "SUBMISSION_ASSIGNMENT_PATH（作业与题目 JSON）。运行结果会返回 stdout/stderr 和生成的文件列表。"
                "排版中文时禁止用逐字符直接截断的简单 wrap 函数；必须调用 app.services.cjk_layout.wrap_cjk_text(text, max_width, measure) 做禁则换行，"
                "或先生成 docx 再调用 create_submission_file(format='pdf', source_file='xxx.docx') 转 PDF。"
                "只把最终交付文件写入 SUBMISSION_DIR；中间文件（例如为转 PDF 而生成的 docx）请写到当前临时工作目录，"
                "或在转换后立即删除，不要留在 SUBMISSION_DIR，否则会被登记为多余提交文件。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                    "description": "完整可运行的 Python 3 代码。使用标准库或运行环境中已安装的库（如 python-docx、Pillow、pypdf）。",
                    },
                    "purpose": {
                        "type": "string",
                        "description": "一句话说明该脚本要满足的提交形式要求。",
                    },
                },
                "required": ["code"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# 文本整理 / 本地兜底识别
# ---------------------------------------------------------------------------

def collect_requirement_text(
    assignment: Assignment,
    questions: list[Question],
    material: str = "",
) -> str:
    parts: list[str] = [
        f"课程：{assignment.course_name}",
        f"作业标题：{assignment.title}",
    ]
    for idx, q in enumerate(questions, 1):
        parts.append(f"第 {idx} 题（类型 {q.qtype}）：{q.title}")
        if q.options:
            parts.append("选项：" + "；".join(q.options))
    if material:
        body = material if len(material) <= 20000 else material[:20000] + "\n…（后续内容已截断）"
        parts.append("附件/参考资料内容（含可能的提交要求）：\n" + body)
    return "\n".join(parts)


def compose_submission_content(
    assignment: Assignment,
    questions: list[Question],
    profile: dict[str, Any],
) -> str:
    """把 AI 作答结果整理成可写入文件的 Markdown 正文。"""
    answers = [q for q in questions if (q.answer or "").strip()]
    if not answers:
        return ""
    parts: list[str] = []
    for i, q in enumerate(answers, 1):
        answer = apply_student_placeholders(str(q.answer or ""), profile).strip()
        if len(answers) == 1:
            parts.append(answer)
        else:
            header = f"## 第 {q.index} 题"
            if q.title:
                header += f"\n\n**题目：** {q.title}"
            parts.append(f"{header}\n\n{answer}")
    return "\n\n".join(parts)


_FORMAT_RULES: list[tuple[str, str]] = [
    ("pdf", r"(?i)(?<![a-zA-Z0-9_.])pdf(?![a-zA-Z0-9_])|可移植文档"),
    ("docx", r"(?i)(?<![a-zA-Z0-9_.])word(?![a-zA-Z0-9_])|(?<![a-zA-Z0-9_.])docx?(?![a-zA-Z0-9_])|wps|文字文档"),
    ("md", r"(?i)(?<![a-zA-Z0-9_.])markdown(?![a-zA-Z0-9_])|(?<![a-zA-Z0-9_.])md(?![a-zA-Z0-9_])"),
    ("txt", r"(?i)(?<![a-zA-Z0-9_.])txt(?![a-zA-Z0-9_])|纯文本|记事本"),
]

_NEGATIVE_CONTEXT = re.compile(
    r"(不要|不用|无需|不需要|不能|不得|勿用|不是|非)\s*"
    r"(?:提交|上传|交|使用|用|导出|生成|为|是|以|采用|按照)?\s*$"
)


def _mentions_without_negative(text: str, pattern: str) -> bool:
    for m in re.finditer(pattern, text):
        before = text[max(0, m.start() - 8):m.start()]
        after = text[m.end():m.end() + 4]
        if _NEGATIVE_CONTEXT.search(before) or after.startswith("以外") or after.startswith("之外"):
            continue
        return True
    return False


def heuristic_detect_requirement(
    text: str,
    profile: dict[str, Any],
    title: str = "",
) -> dict[str, Any]:
    """AI 不可用/未调用工具时的确定性兜底（仍覆盖常见 PDF/Word 等要求）。"""
    # 文件名只代表模板/附件本身，不能把「示例模板.txt」误判成要求提交 txt
    scan_text = re.sub(
        r"^【(?:附件|学生上传的参考模板|学生上传的参考资料)：[^】\n]*】\s*$",
        "",
        text or "",
        flags=re.M,
    )
    formats: list[str] = []
    for fmt, pattern in _FORMAT_RULES:
        if _mentions_without_negative(scan_text, pattern):
            formats.append(fmt)

    pattern = ""
    name_patterns = [
        r"(?:命名为|命名成|名称为|命名为|命名|文件名为|文件名称为)\s*[“\"「『《]([^”\"」』》\n]{1,60})[”\"」』》]",
        r"(?:命名为|命名成|文件名为|文件名称为)\s*([A-Za-z0-9\u4e00-\u9fa5+＋_\-×X]{2,40})",
        r"(?:文件名|电子版名称|电子版命名为|文件命名)\s*[：:为是]\s*[“\"「『《]?([^”\"」』》，。；;\n]{1,50})",
    ]
    for pat in name_patterns:
        m = re.search(pat, scan_text)
        if m:
            candidate = m.group(1).strip()
            if candidate and not re.fullmatch(r"(?:pdf|docx?|txt|md|word)", candidate, re.I):
                pattern = candidate
                break

    if formats:
        stem_pattern = pattern or f"{title}-{profile.get('name') or '学生'}{profile.get('student_id') or ''}"
        filename_stem = resolve_filename_pattern(stem_pattern, profile, title)
        reason = "从作业原文检测到提交形式要求：" + "、".join(formats) + (
            f"；命名规则：{pattern}" if pattern else ""
        )
    else:
        filename_stem = ""
        reason = "未检测到需要单独生成提交文件的格式要求，使用在线作答文本提交。"
    return {
        "formats": formats,
        "filename_stem": filename_stem,
        "naming_rule": pattern,
        "description": reason,
    }


def detect_authoritative_requirement(
    assignment: Assignment,
    questions: list[Question],
    material: str,
    profile: dict[str, Any],
) -> dict[str, Any]:
    """优先用题目/作业正文判定提交格式，再用附件/上传资料补充。

    典型冲突：题目写「注意：以PDF形式提交」，但老师上传的 Word 模板附录写
    「电子版为Word文档（.docx）」。此时必须以题目正文的 PDF 要求为准，不能两种都生成。
    """
    core_text = collect_requirement_text(assignment, questions, "")
    core = heuristic_detect_requirement(core_text, profile, assignment.title)
    combined = heuristic_detect_requirement(
        collect_requirement_text(assignment, questions, material),
        profile,
        assignment.title,
    )
    if core["formats"]:
        # 格式以题目正文为准；题干没有命名规则时，才从模板/附件里补充命名规则
        if not core.get("filename_stem") and combined.get("filename_stem"):
            core["filename_stem"] = combined["filename_stem"]
        return core
    return combined


def _select_submission_files(
    files: list[dict[str, Any]],
    required_formats: list[str],
    preferred_stem: str = "",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """按题目明确要求的格式筛选最终交付文件，返回 (保留, 移除)。

    每个要求的格式最多保留一个最终文件：优先命名匹配的，其次取最近修改的。
    其余文件视为中间产物（例如为转 PDF 而临时生成的 docx），由调用方清理。
    """
    if not required_formats:
        return list(files), []
    selected: list[dict[str, Any]] = []
    for fmt in required_formats:
        candidates = [
            f for f in files if str(f.get("format", "")).lower() == fmt.lower()
        ]
        if not candidates:
            continue
        if preferred_stem:
            exact = [
                f
                for f in candidates
                if Path(str(f.get("filename", ""))).stem.casefold() == preferred_stem.casefold()
            ]
            if exact:
                candidates = exact
            else:
                partial = [
                    f
                    for f in candidates
                    if preferred_stem.casefold() in Path(str(f.get("filename", ""))).stem.casefold()
                ]
                if partial:
                    candidates = partial
        def _mtime(item: dict[str, Any]) -> int:
            try:
                return Path(str(item.get("path", ""))).stat().st_mtime_ns
            except OSError:
                return 0

        candidates.sort(key=_mtime, reverse=True)
        selected.append(candidates[0])
    selected_paths = {str(Path(str(f.get("path", ""))).resolve()) for f in selected}
    kept = [
        f
        for f in files
        if str(Path(str(f.get("path", ""))).resolve()) in selected_paths
    ]
    removed = [
        f
        for f in files
        if str(Path(str(f.get("path", ""))).resolve()) not in selected_paths
    ]
    return kept, removed


def apply_required_filename(files: list[dict[str, Any]], resolved_stem: str) -> None:
    """按题目明确要求的命名规则强制统一最终文件名（不信任 AI 自行拼错/漏填学号）。"""
    stem = str(resolved_stem or "").strip()
    if not stem:
        return
    from app.services.docx_report import sanitize_filename

    safe_stem = sanitize_filename(stem)
    if not safe_stem:
        return
    for meta in files:
        if not isinstance(meta, dict):
            continue
        fmt = str(meta.get("format") or "").lower()
        ext = EXTENSIONS.get(fmt)
        old_path = Path(str(meta.get("path") or ""))
        if not ext or not old_path.exists():
            continue
        expected_name = f"{safe_stem}.{ext}"
        if old_path.name == expected_name:
            continue
        new_path = old_path.with_name(expected_name)
        try:
            if new_path.exists() and new_path.resolve() != old_path.resolve():
                new_path.unlink()
            old_path.replace(new_path)
            meta["filename"] = expected_name
            meta["path"] = str(new_path)
        except OSError as exc:  # noqa: BLE001
            logger.warning("按命名要求重命名提交文件失败：{} -> {}：{}", old_path, new_path, exc)


# ---------------------------------------------------------------------------
# 工具调用循环
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """你是一个负责分析作业「提交形式要求」的执行型 AI Agent。
你必须仔细阅读题目与附件中的自然语言要求，判断老师是否要求提交特定格式/命名的文件，例如：
- “注意：以PDF形式提交”“导出为 PDF 上传”“仅接收 pdf”
- “以 Word 文档形式提交”“提交 docx”“交一份 WPS 文档”
- “以纯文本/TXT/Markdown 形式提交”
- “电子版命名为‘姓名+学号’”“文件命名为 学号-姓名-标题”

工作规则：
0. 先判断题型/性质：在调用任何文件生成工具之前，必须先调用 declare_submission_decision。普通在线选择题、判断题、填空题、简答题（逐题在线作答）属于在线作答，不是“提交文件”类作业，requires_files=false，formats=[]；不要因为“题目没有规定格式”就按常规生成 Word/PDF 文档。只有题目、提交要求或参考资料明确要求提交/导出/上传文件或指定文件格式/命名时，才 requires_files=true。
1. 只要作业要求提交文件（而不是只在学习通文本框作答），你**必须调用工具**生成真实文件，不能只在回复里描述。
2. “Word/WPS/文档”对应格式 docx；“PDF”对应 pdf；“纯文本/记事本”对应 txt；“Markdown”对应 md。要求多种格式就多次调用工具。
2.1 最终只保留题目明确要求的提交格式：例如题目写「注意：以PDF形式提交」，最终交付文件只能有 PDF，不能额外保留/生成 Word 等其他格式。为转 PDF 而生成的 docx 只能作为中间文件，转换完成后必须从 SUBMISSION_DIR 删除（或写到当前工作目录的临时位置），不能登记为提交文件。若题目正文与上传模板/参考资料里的格式说明冲突，一律以题目/作业正文的最新要求为准（如题目写 PDF、模板附录写 Word，则只交 PDF）。
3. 常规要求优先调用 create_submission_file，它已能生成 PDF/DOCX/TXT/MD 并处理常见命名规则。
4. 自然语言提交要求存在不确定性：当要求涉及少见格式/特殊版式/转换合并、或内置工具无法满足时，请使用 run_submission_script 现场编写 Python 脚本并执行。脚本运行目录是临时目录，最终交付文件要写入环境变量 SUBMISSION_DIR；可从 SUBMISSION_CONTENT_PATH 读取已准备的正文、从 SUBMISSION_PROFILE_PATH 读取学生档案、从 SUBMISSION_ASSIGNMENT_PATH 读取作业信息。脚本可用的库包括 python-docx、Pillow、pypdf 和标准库（详见运行结果，缺少某个包时先换用已安装库或标准库，不要卡在安装依赖上）。
4.0 PDF/中文排版强制要求：严禁生成把标点放在行首的 PDF。若用脚本自绘 PDF（例如 Pillow 画字），必须 `from app.services.cjk_layout import wrap_cjk_text` 并用 `wrap_cjk_text(paragraph, max_width, measure)` 得到行列表，禁止自己写 `for ch in text` 那种无禁则的逐字符硬切。更推荐：脚本只生成排版好的 docx，然后调用 create_submission_file(format='pdf', filename='...pdf', source_file='刚生成的.docx') 由内置 Edge/Chrome HTML→PDF 引擎转成可正常换行、可复制文字的 PDF；不要把 PDF 做成纯图片。若内置 PDF 转换可用，直接 create_submission_file(format='pdf',...) 即可。
4.1 如果学生上传了资料（可能是模板、示例、要求或引用的参考资料）：它们的文本已包含在参考材料中；SUBMISSION_ASSIGNMENT_PATH 指向的 JSON 中 templates 字段会给出资料原件副本的 path。主要依据模板/示例文件内的规定作答：若资料规定了固定版式、章节字段、任务步骤、截图与文字说明、示例写法或风格，必须使用 run_submission_script 读取并依据该原始资料文件（如 python-docx 打开 docx）生成最终交付文件，严格照做，不得用通用模板覆盖或擅自增删；若资料只是供引用的参考资料，请在作答与提交文件中合理参考、引用其中信息，并遵循其中的格式与内容约束。题目正文与模板附录的提交格式冲突时仍按规则 2.1 以题目正文为准。
4.2 如果系统已经把 docx 报告/模板填写完成（即输入中给出 `source_docx_path`，例如实验报告已经写入文字说明、终端/界面截图并保留模板格式）：必须直接复用这个已生成 docx 作为最终交付文件！需要 DOCX 时直接调用 create_submission_file(format='docx', filename='最终文件名.docx')，不要传 source_file，工具会自动复制 source_docx_path；严禁用 run_submission_script 重新读取原始模板或 .context/templates 重建 docx，否则会丢掉已插入的截图、图片、排版和填写内容。需要 PDF 时可调用 create_submission_file(format='pdf', source_file='...') 从该已填 docx 转换；不要从原始模板重新排版。
5. 生成文件名前，如果需要学生真实姓名、学号、学校等，先调用 get_student_profile。文件名要严格遵守命名要求，并代入真实信息；作业说“姓名+学号”通常表示拼接成“姓名学号”，不要保留加号或占位符，并带正确扩展名。
6. 文件正文已由系统根据作答准备好，内置工具会直接处理正文；你不需要在回复里重写正文。title 用作业标题或合适的报告名。
7. 如果作业没有要求任何特定提交文件格式（普通在线简答/选择/填空），不要生成文件，直接回复说明“无需生成文件，在线作答即可”。
8. 工具执行完成后，核对生成文件列表是否满足格式/命名要求，并删除所有非要求的中间文件；若脚本未产出文件或报错，要修正脚本或改用内置工具重试，然后才总结。最终用一两句中文说明判断与生成文件名，不要输出 JSON 或 markdown 代码块。
"""


def _normalize_assistant_message(message: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
    tool_calls = message.get("tool_calls")
    if tool_calls:
        out["tool_calls"] = tool_calls
    return out


def _snapshot_deliverables(out_dir: Path) -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    if not out_dir.exists():
        return snap
    for p in out_dir.rglob("*"):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(out_dir).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        try:
            st = p.stat()
            snap[str(p.resolve())] = (st.st_size, st.st_mtime_ns)
        except OSError:
            continue
    return snap


async def _execute_script_tool(arguments: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """执行 AI 现场生成的 Python 脚本，并把写入 SUBMISSION_DIR 的新文件登记为交付文件。"""
    code = str(arguments.get("code") or "")
    if not code.strip():
        return {"ok": False, "error": "脚本代码不能为空", "files": []}
    out_dir = Path(ctx["out_dir"])
    ctx["script_counter"] = int(ctx.get("script_counter", 0)) + 1
    workdir = out_dir / ".scripts" / f"run_{ctx['script_counter']}_{uuid.uuid4().hex[:6]}"
    workdir.mkdir(parents=True, exist_ok=True)
    script_path = workdir / "generate_submission.py"
    script_path.write_text(code, encoding="utf-8")

    before = _snapshot_deliverables(out_dir)
    env = os.environ.copy()
    context_dir = Path(ctx["context_dir"])
    env.update(
        {
            "SUBMISSION_DIR": str(out_dir.resolve()),
            "SUBMISSION_CONTENT_PATH": str((context_dir / "content.md").resolve()),
            "SUBMISSION_PROFILE_PATH": str((context_dir / "profile.json").resolve()),
            "SUBMISSION_ASSIGNMENT_PATH": str((context_dir / "assignment.json").resolve()),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        }
    )
    backend_root = str(Path(__file__).resolve().parents[2])
    old_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = backend_root + (os.pathsep + old_pp if old_pp else "")

    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-X",
            "utf8",
            str(script_path),
            cwd=str(workdir),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            raw_out, raw_err = await asyncio.wait_for(proc.communicate(), timeout=180)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return {
                "ok": False,
                "error": "脚本执行超时（180 秒）",
                "stdout": "",
                "stderr": "",
                "files": [],
            }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"脚本启动失败：{exc}", "files": []}

    stdout = (raw_out or b"").decode("utf-8", errors="replace")[-8000:]
    stderr = (raw_err or b"").decode("utf-8", errors="replace")[-8000:]
    returncode = proc.returncode if proc.returncode is not None else -1
    after = _snapshot_deliverables(out_dir)
    created: list[dict[str, Any]] = []
    for p_str, sig in after.items():
        if before.get(p_str) == sig:
            continue
        p = Path(p_str)
        ext = p.suffix.lower().lstrip(".")
        fmt = ext or "bin"
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        meta = {
            "format": fmt,
            "filename": p.name,
            "path": p_str,
            "size": sig[0],
            "mime": mime,
            "title": ctx["assignment"].title or "作业",
            "source": "ai_script",
            "tool_call_id": ctx.get("tool_call_id", ""),
            "created_at": datetime.now().isoformat(),
        }
        # 同一个路径可能被脚本覆盖更新：替换已有条目
        replaced = False
        for idx, existing in enumerate(ctx["files"]):
            if str(Path(existing.get("path", "")).resolve()) == p_str:
                ctx["files"][idx] = meta
                replaced = True
                break
        if not replaced:
            ctx["files"].append(meta)
        created.append(
            {
                "format": fmt,
                "filename": p.name,
                "size": sig[0],
                "mime": mime,
                "path": p_str,
            }
        )
    result: dict[str, Any] = {
        "ok": returncode == 0,
        "exit_code": returncode,
        "stdout": stdout,
        "stderr": stderr,
        "files": created,
        "submission_dir": str(out_dir.resolve()),
        "message": (
            f"脚本执行成功，生成/更新了 {len(created)} 个文件。"
            if returncode == 0
            else f"脚本退出码 {returncode}，请根据 stderr 修正后重试。"
        ),
    }
    docx_created = [c["filename"] for c in created if c.get("format") == "docx"]
    if returncode == 0 and docx_created:
        result["message"] += (
            f" 如需 PDF，请调用 create_submission_file(format='pdf', source_file='{docx_created[0]}', "
            "filename='...pdf')，由内置 HTML→PDF 引擎转换，避免标点落行首。"
        )
    if returncode != 0:
        result["error"] = (stderr.strip().splitlines()[-1] if stderr.strip() else f"脚本退出码 {returncode}")
    return result


async def _execute_tool(
    name: str,
    arguments: dict[str, Any],
    ctx: dict[str, Any],
) -> dict[str, Any]:
    profile = ctx["profile"]
    if name == "declare_submission_decision":
        requires_files = bool(arguments.get("requires_files"))
        formats: list[str] = []
        for raw in arguments.get("formats") or []:
            value = str(raw or "").strip().lower().lstrip(".")
            if not value:
                continue
            try:
                value = normalize_format(value)
            except ValueError:
                pass
            if value not in formats:
                formats.append(value)
        reason = str(arguments.get("reason") or "").strip()
        ctx["submission_decision"] = {
            "requires_files": requires_files,
            "formats": formats,
            "reason": reason,
        }
        return {
            "ok": True,
            "requires_files": requires_files,
            "formats": formats,
            "message": (
                "已记录：需要提交文件，格式为 " + ("/".join(formats) or "未指定")
                if requires_files
                else "已记录：本作业为在线题目，无需生成提交文件。"
            ),
        }
    if name in {"create_submission_file", "run_submission_script"}:
        decision = ctx.get("submission_decision")
        if decision is not None and not decision.get("requires_files"):
            return {
                "ok": False,
                "error": "已判定本作业为常规在线题目，无需提交文件；禁止生成 Word/PDF 等文件，请直接结束并说明在线作答即可。",
            }
    if name == "get_student_profile":
        return {
            "ok": True,
            "profile": {k: v for k, v in profile.items() if k not in {"prompt"} and v},
            "profile_text": profile_to_text(profile),
            "persona_prompt": effective_persona_prompt(profile),
        }
    if name == "create_submission_file":
        fmt_raw = str(arguments.get("format") or "").strip()
        fmt = normalize_format(fmt_raw)
        filename = str(arguments.get("filename") or arguments.get("file_name") or "").strip()
        title = str(arguments.get("title") or ctx["assignment"].title or "作业").strip()
        source_file = str(arguments.get("source_file") or "").strip()
        effective_source = ctx["source_docx_path"]
        if source_file:
            if fmt not in {"pdf", "docx"}:
                return {"ok": False, "error": "source_file 仅支持 format=pdf 或 docx"}
            out_root = Path(ctx["out_dir"]).resolve()
            candidate = (out_root / source_file).resolve()
            try:
                candidate.relative_to(out_root)
            except ValueError:
                return {"ok": False, "error": "source_file 必须位于当前任务 SUBMISSION_DIR 内"}
            if not candidate.exists():
                return {"ok": False, "error": f"source_file 不存在：{source_file}"}
            if fmt == "pdf" and candidate.suffix.lower() not in {".docx"}:
                return {"ok": False, "error": "将 source_file 转 PDF 目前仅支持 docx 源文件"}
            effective_source = str(candidate)
        # 若同一任务中重复调用同一文件，复用已生成的文件
        if not source_file:
            for existing in ctx["files"]:
                if existing.get("format") == fmt and existing.get("title") == title and (
                    not filename or Path(existing.get("filename", "")).stem in filename or filename in existing.get("filename", "")
                ):
                    return {
                        "ok": True,
                        "already_created": True,
                        "file": {
                            "format": existing["format"],
                            "filename": existing["filename"],
                            "size": existing["size"],
                        },
                    }
        meta = await create_submission_file(
            fmt=fmt,
            filename=filename,
            title=title,
            content=ctx["content_md"],
            profile=profile,
            out_dir=ctx["out_dir"],
            source_docx_path=effective_source,
            source="ai_tool",
            tool_call_id=ctx.get("tool_call_id", ""),
        )
        ctx["files"].append(meta)
        msg = f"已生成 {meta['format'].upper()} 文件：{meta['filename']}"
        if fmt == "docx":
            msg += (
                f"。如需 PDF，优先调用 create_submission_file(format='pdf', source_file='{meta['filename']}', "
                "filename='...pdf') 由内置引擎转换，不要逐字符自绘 PDF。"
            )
        return {
            "ok": True,
            "file": {
                "format": meta["format"],
                "filename": meta["filename"],
                "size": meta["size"],
                "path": meta["path"],
            },
            "message": msg,
        }
    if name == "run_submission_script":
        return await _execute_script_tool(arguments, ctx)
    return {"ok": False, "error": f"未知工具：{name}"}


def _resolve_arg_with_context(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """让 AI 可以选填 title，未填时用作业标题。"""
    if "format" in args and not args.get("title"):
        args = dict(args)
        args["title"] = ctx["assignment"].title or "作业"
    return args


async def prepare_submission_files(
    *,
    provider: Any,
    assignment: Assignment,
    questions: list[Question],
    task_id: str,
    material: str = "",
    source_docx_path: str = "",
    templates: list[dict[str, Any]] | None = None,
    uid: str = "legacy",
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """让 AI 理解提交形式并通过工具生成文件；返回文件和判断说明。"""
    settings = get_settings()
    profile = profile or load_student_profile(uid)
    requirement_text = collect_requirement_text(assignment, questions, material)
    content_md = compose_submission_content(assignment, questions, profile)
    out_dir = Path(settings.data_dir) / "submissions" / task_id
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    context_dir = out_dir / ".context"
    context_dir.mkdir(parents=True, exist_ok=True)
    # 读取模板完整字节（数据库中保存），把原件副本放到 .context/templates 供 AI 脚本按模板排版
    template_rows: list[dict[str, Any]] = []
    for t in templates or []:
        row = t
        if row.get("content") is None and row.get("template_id"):
            full = get_template(str(row["template_id"]), uid=uid)
            if full:
                row = full
        if row:
            template_rows.append(row)
    template_context = templates_for_script(template_rows, context_dir) if template_rows else []
    (context_dir / "content.md").write_text(content_md, encoding="utf-8")
    (context_dir / "profile.json").write_text(
        json.dumps(
            {**profile, "persona_prompt": effective_persona_prompt(profile)},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (context_dir / "assignment.json").write_text(
        json.dumps(
            {
                "assignment": assignment.model_dump(),
                "questions": [q.model_dump() for q in questions],
                "requirement_text": requirement_text,
                "content_markdown_path": str((context_dir / "content.md").resolve()),
                "templates": template_context,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    ctx: dict[str, Any] = {
        "profile": profile,
        "assignment": assignment,
        "questions": questions,
        "content_md": content_md,
        "out_dir": out_dir,
        "context_dir": context_dir,
        "source_docx_path": source_docx_path,
        "files": [],
        "tool_call_id": "",
        "script_counter": 0,
        "submission_decision": None,
    }
    tool_events: list[dict[str, Any]] = []
    errors: list[str] = []
    explanation = ""
    used_ai = False

    # 真实模型走 tools 调用；Mock 或无 tools 能力时直接进入确定性兜底
    supports_tools = provider.name != "mock" and hasattr(provider, "chat_with_tools")
    if supports_tools:
        user_prompt = (
            "请分析下面这份作业的提交形式要求，并按规定调用工具生成文件。\n\n"
            f"{requirement_text}"
        )
        if source_docx_path and Path(source_docx_path).exists():
            user_prompt += (
                "\n\n【系统已生成的完整填好的 docx 报告】\n"
                f"source_docx_path：{source_docx_path}\n"
                "这份报告已经填好全部作答文字、截图/图片并保留模板格式；"
                "最终需要 DOCX 时必须直接复用这个文件：调用 create_submission_file(format='docx', filename='最终文件名.docx')"
                "（不要传 source_file，工具会自动复制已填好的 docx）。"
                "禁止用 run_submission_script 重新读取原始模板或 .context/templates 重建 docx；需要 PDF 时从该 docx 转换。"
            )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": user_prompt,
            },
        ]
        try:
            used_ai = True
            for round_no in range(5):
                message = await provider.chat_with_tools(
                    messages=messages,
                    tools=SUBMISSION_TOOLS,
                    temperature=0.1,
                )
                if not isinstance(message, dict):
                    raise RuntimeError("AI 工具调用返回格式异常")
                messages.append(_normalize_assistant_message(message))
                tool_calls = message.get("tool_calls") or []
                if not tool_calls:
                    explanation = str(message.get("content") or "").strip()
                    break
                for tc in tool_calls:
                    tc_id = str(tc.get("id") or f"call_{round_no}_{len(tool_events)}")
                    fn = tc.get("function") or {}
                    name = str(fn.get("name") or "")
                    raw_args = fn.get("arguments")
                    try:
                        if isinstance(raw_args, dict):
                            args = raw_args
                        elif not raw_args:
                            args = {}
                        else:
                            args = json.loads(raw_args)
                        if not isinstance(args, dict):
                            args = {}
                    except Exception as exc:  # noqa: BLE001
                        args = {}
                        errors.append(f"工具参数解析失败：{exc}")
                    args = _resolve_arg_with_context(args, ctx)
                    ctx["tool_call_id"] = tc_id
                    event: dict[str, Any] = {
                        "round": round_no + 1,
                        "id": tc_id,
                        "name": name,
                        "arguments": args,
                    }
                    try:
                        result = await _execute_tool(name, args, ctx)
                        event["result"] = result
                        if not result.get("ok"):
                            errors.append(str(result.get("error") or f"工具 {name} 执行失败"))
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("提交文件工具 {} 执行失败：{}", name, exc)
                        result = {"ok": False, "error": str(exc)}
                        event["result"] = result
                        errors.append(str(exc))
                    tool_events.append(event)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc_id,
                            "content": json.dumps(result, ensure_ascii=False),
                        }
                    )
            else:
                if not explanation:
                    explanation = "AI 已完成提交形式要求分析。"
        except Exception as exc:  # noqa: BLE001
            logger.warning("AI 提交形式分析失败，转本地兜底：{}", exc)
            errors.append(f"AI 提交形式分析异常：{exc}")
            used_ai = False

    heuristic = detect_authoritative_requirement(assignment, questions, material, profile)
    naming_rule = str(heuristic.get("naming_rule") or "").strip()
    if naming_rule:
        missing_fields = missing_filename_fields(naming_rule, profile)
        if missing_fields:
            raise RuntimeError(
                f"提交要求文件命名为「{naming_rule}」，但学生档案缺少{'、'.join(missing_fields)}；"
                "请先在「模拟个人」中填写后再重新生成"
            )
    decision = ctx.get("submission_decision")
    ai_requires_files = bool(decision and decision.get("requires_files"))
    ai_formats = list(decision.get("formats") or []) if decision else []
    fallback_used = False
    removed_files: list[dict[str, Any]] = []

    # 提交文件是否必要：题目正文明确要求 > AI 判定 > 默认不需要（普通在线题目）
    if heuristic["formats"]:
        required_formats: list[str] = list(heuristic["formats"])
        allow_files = True
    elif ai_requires_files:
        required_formats = ai_formats
        allow_files = True
    else:
        required_formats = []
        allow_files = False

    # AI 判定为普通在线题目（或未判定且正文也没有文件要求）→ 丢弃任何误生成的 Word/PDF 等文件
    if not allow_files:
        removed_files = list(ctx["files"])
        ctx["files"] = []
        for extra in removed_files:
            try:
                Path(str(extra.get("path", ""))).unlink(missing_ok=True)
            except OSError:
                pass
        if removed_files:
            logger.info(
                "判定为常规在线题目，清理误生成的文件：{}",
                [f.get("filename") for f in removed_files],
            )
        explanation = (
            str(decision.get("reason") or "").strip()
            if decision and not decision.get("requires_files")
            else ""
        ) or "本作业为常规在线题目，无需生成提交文件，直接在线作答即可。"
        if explanation.startswith("这份作业"):
            explanation = "无需生成文件：" + explanation
    else:
        # 题目明确要求某格式但 AI 没有生成对应格式（未调用工具/只生成了别的中间文件）→ 兜底生成
        existing_formats = {str(f.get("format", "")).lower() for f in ctx["files"]}
        missing_formats = [
            fmt for fmt in heuristic["formats"] if fmt not in existing_formats
        ]
        if missing_formats:
            fallback_source = source_docx_path or next(
                (
                    str(f.get("path", ""))
                    for f in ctx["files"]
                    if str(f.get("format", "")).lower() == "docx"
                    and Path(str(f.get("path", ""))).exists()
                ),
                "",
            )
            for fmt in missing_formats:
                try:
                    meta = await create_submission_file(
                        fmt=fmt,
                        filename=(
                            f"{heuristic['filename_stem']}.{fmt}"
                            if heuristic.get("filename_stem")
                            else ""
                        ),
                        title=assignment.title or "作业",
                        content=content_md,
                        profile=profile,
                        out_dir=out_dir,
                        source_docx_path=(
                            fallback_source if fmt in {"pdf", "docx"} else source_docx_path
                        ),
                        source="fallback",
                    )
                    ctx["files"].append(meta)
                    tool_events.append(
                        {
                            "round": 0,
                            "id": "fallback",
                            "name": "create_submission_file",
                            "arguments": {"format": fmt, "filename": meta["filename"]},
                            "result": {"ok": True, "file": meta},
                            "fallback": True,
                        }
                    )
                    fallback_used = True
                except Exception as exc:  # noqa: BLE001
                    logger.warning("兜底生成 {} 提交文件失败：{}", fmt, exc)
                    errors.append(str(exc))
            if not explanation or not ctx["files"]:
                explanation = heuristic["description"]
        if not explanation:
            explanation = heuristic["description"]
        if heuristic["formats"] and decision and not decision.get("requires_files"):
            explanation = heuristic["description"]

        # 只保留要求的最终格式；多余格式/中间文件从文件列表和磁盘上一并清理
        if required_formats:
            ctx["files"], removed_files = _select_submission_files(
                ctx["files"], required_formats, str(heuristic.get("filename_stem") or "")
            )
            for extra in removed_files:
                try:
                    Path(str(extra.get("path", ""))).unlink(missing_ok=True)
                except OSError:
                    pass
            if removed_files:
                logger.info(
                    "按提交格式 {} 清理非要求/中间文件：{}",
                    "/".join(required_formats),
                    [f.get("filename") for f in removed_files],
                )
        # 题目明确写了命名规则时，最终文件名必须严格符合规则（例如「姓名+学号」不能漏掉学号）
        if naming_rule and heuristic.get("filename_stem"):
            apply_required_filename(ctx["files"], str(heuristic["filename_stem"]))

    attempted_file_tool = any(
        e.get("name") in {"create_submission_file", "run_submission_script"}
        for e in tool_events
    )
    # 确实需要文件/明确要求格式但最终没有文件 → 不能假装完成
    if allow_files and (required_formats or attempted_file_tool) and not ctx["files"]:
        detail = "；".join(errors[-3:]) if errors else "未生成任何文件"
        required = "/".join(required_formats) or "文件"
        raise RuntimeError(f"提交形式要求为 {required}，但文件生成失败：{detail}")

    return {
        "files": ctx["files"],
        "requirement": explanation,
        "tool_events": tool_events,
        "fallback_used": fallback_used,
        "used_ai": used_ai,
        "errors": errors,
        "removed_files": removed_files,
        "required_formats": required_formats,
    }
