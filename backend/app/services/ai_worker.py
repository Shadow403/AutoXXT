"""AI 代做引擎。

提供可插拔的 AI Provider（Mock / OpenAI 兼容接口），以及任务编排函数
``run_assignment_task``：逐题作答 → 生成报告 → 按开关决定是否自动提交。
"""
from __future__ import annotations

import asyncio
import ast
import json
import random
import re
import shutil
import socket
import time
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.settings import get_settings
from app.core.storage import assignments_store, normalize_owner_uid, reports_store, tasks_store
from app.models.schemas import Assignment, Question, TaskStatus, WorkAttachment
from app.services.notice_processor import extract_text_from_bytes
from app.services.outbound_throttle import (
    ai_request_key,
    ai_throttle,
    parse_retry_after,
    retry_delay_seconds,
)
from app.services.report_gen import generate_report
from app.services.session import build_client, session_manager
from app.services.student_profile import (
    answer_detail_instruction,
    apply_student_placeholders,
    effective_persona_prompt,
    load_student_profile,
    normalize_answer_detail,
)
from app.services.submission_agent import (
    detect_authoritative_requirement,
    prepare_submission_files,
)
from app.services.submission_files import MIME_TYPES
from app.services.templates import list_templates, templates_material
from app.services.token_usage import record_ai_usage, set_usage_context, usage_scope
from app.utils.logger import logger


_THINK_TAGS = ("thinking", "think", "思考", "思考过程", "思路")
_ANSWER_TAGS = ("answer", "final_answer", "最终答案", "答案", "作答")
_REASON_TAGS = ("reason", "解答原因", "解析", "简要原因", "原因")


def _extract_tag_block(text: str, names: tuple[str, ...]) -> tuple[str, bool]:
    """从流式/完整文本中提取 <tag>...</tag>；未闭合时截断到下一个标签。"""
    for name in names:
        pattern = rf"<{re.escape(name)}>(.*?)(?:</{re.escape(name)}>|$)"
        m = re.search(pattern, text or "", re.S | re.I)
        if not m:
            continue
        closed = bool(re.search(rf"</{re.escape(name)}>\s*$", m.group(0), re.I))
        body = m.group(1)
        if not closed:
            body = re.split(r"</?[A-Za-z\u4e00-\u9fff][^>]*>", body, maxsplit=1)[0]
        return body.strip(), True
    return "", False


def _parse_tagged_response(raw: str) -> tuple[str, str, str]:
    """解析模型输出的 <thinking>/<answer>/<reason>，返回 (思考, 答案, 原因)。"""
    thinking, has_thinking = _extract_tag_block(raw, _THINK_TAGS)
    answer, has_answer = _extract_tag_block(raw, _ANSWER_TAGS)
    reason, has_reason = _extract_tag_block(raw, _REASON_TAGS)
    if not has_answer:
        if has_thinking:
            # 兜底：去掉思考标签段，剩余内容当答案
            tag_names = "|".join(re.escape(n) for n in _THINK_TAGS)
            leftover = re.sub(
                rf"<(?:{tag_names})>.*?(?:</(?:{tag_names})>|$)",
                "",
                raw or "",
                flags=re.S | re.I,
            )
            answer = leftover.strip()
        else:
            # 模型没按格式打标签：把整段当作答案
            answer = (raw or "").strip()
            reason = ""
    # 清理残留标签样式
    for names in (_THINK_TAGS, _ANSWER_TAGS, _REASON_TAGS):
        for name in names:
            answer = re.sub(rf"</?{re.escape(name)}>", "", answer, flags=re.I)
    return thinking.strip(), answer.strip(), reason.strip()


def _default_brief_reason(question: Question, thinking: str = "") -> str:
    if thinking:
        first = re.split(r"[。！？\n]", thinking.strip(), maxsplit=1)[0].strip()
        if first:
            return (first[:160] + ("…" if len(first) > 160 else ""))
    if question.qtype in {"single", "multi"}:
        return "根据题干与选项逐项判断，选择符合题意的答案。"
    if question.qtype == "judge":
        return "依据题干表述判断其正误。"
    if question.qtype == "fill":
        return "结合题干上下文与知识点填入对应答案。"
    return "结合题目要求、学生本人设定与参考资料整理作答。"


class AIProvider(ABC):
    """AI 作答提供方抽象。"""

    name = "base"
    persona: str = ""
    student_profile: dict[str, Any] = {}
    answer_detail: int = 2

    def set_student_context(
        self,
        persona: str = "",
        profile: dict[str, Any] | None = None,
    ) -> None:
        """注入「模拟学生本人」提示词与结构化档案。"""
        self.persona = persona or ""
        self.student_profile = profile or {}
        self.answer_detail = normalize_answer_detail(self.student_profile.get("answer_detail"))

    async def generate_persona_prompt(self, profile_text: str) -> str:
        """根据学生档案文本生成可复用的人格提示词。"""
        raise NotImplementedError

    async def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        """支持 tools 的聊天接口，返回 assistant message dict。"""
        raise NotImplementedError

    @abstractmethod
    async def answer(
        self, question: Question, context: str, material: str = ""
    ) -> tuple[str, float | None]:
        """返回 (答案文本, 置信度)。material 为附件/参考资料全文，可为空。"""

    async def answer_detailed(
        self,
        question: Question,
        context: str,
        material: str = "",
        on_update: Any = None,
    ) -> tuple[str, float | None, str]:
        """带实时思考过程回调的作答：返回 (最终答案, 置信度, 简略解答原因)。

        ``on_update(thinking, answer_preview, reason_preview)`` 会在流式生成时被调用。
        默认实现退化为一次性 answer()，不支持流式的 Provider 可复用。
        """
        text, conf = await self.answer(question, context, material)
        return text, conf, _default_brief_reason(question)

    @abstractmethod
    async def fill_docx(self, context: str, material: str) -> dict[str, Any]:
        """阅读 docx 模板 + 参考资料，由 AI 判断类型并输出统一填写协议。

        返回：
        {
          "kind": "experiment" | "qa" | "text",   # AI 判断的模板类型
          "steps": [{"text","cmd","output"}],      # experiment：实验步骤
          "summary": "...",                         # experiment：实验总结
          "answers": ["...", ...]                   # qa：逐题答案
        }
        """


class MockProvider(AIProvider):
    """本地模拟提供方：无 Key 时生成占位答案，便于联调。"""

    name = "mock"

    async def generate_persona_prompt(self, profile_text: str) -> str:
        from app.services.student_profile import build_persona_prompt, load_student_profile

        return build_persona_prompt(load_student_profile())

    async def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        return {
            "role": "assistant",
            "content": "未检测到需要单独生成提交文件的格式要求，使用在线作答文本提交。",
        }

    async def answer(
        self, question: Question, context: str, material: str = ""
    ) -> tuple[str, float | None]:
        conf = round(random.uniform(0.80, 0.99), 2)
        if question.qtype == "single":
            return (question.options[0] if question.options else "A"), conf
        if question.qtype == "multi":
            picks = question.options[:2] if question.options else ["A", "B"]
            return "、".join(picks), conf
        if question.qtype == "judge":
            return "正确", conf
        if question.qtype == "fill":
            return "（Mock 参考答案）", conf
        # short / 默认
        return (
            "这是一段由 Mock AI 生成的参考答案，用于本地联调；接入真实模型后将给出完整解答。",
            conf,
        )

    async def answer_detailed(
        self,
        question: Question,
        context: str,
        material: str = "",
        on_update: Any = None,
    ) -> tuple[str, float | None, str]:
        if callable(on_update):
            on_update("正在分析题目并组织参考答案……", "", "")
        text, conf = await self.answer(question, context, material)
        return text, conf, _default_brief_reason(question)

    async def fill_docx(self, context: str, material: str) -> dict[str, Any]:
        return {
            "kind": "experiment",
            "steps": [
                {"text": "（Mock 步骤1）", "cmd": "示例命令", "output": "示例输出"},
                {"text": "（Mock 步骤2）", "cmd": "示例命令", "output": "示例输出"},
            ],
            "summary": "（Mock 实验总结）",
        }


class OpenAICompatibleProvider(AIProvider):
    """兼容 OpenAI / DeepSeek / 通义 / Moonshot 等 chat/completions 接口。"""

    name = "openai_compatible"

    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = settings.ai_base_url.rstrip("/")
        self.api_key = settings.ai_api_key
        self.model = settings.ai_model
        self.timeout = settings.ai_timeout
        self.persona = ""
        self.student_profile = {}
        self.answer_detail = 2

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def _chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("未配置 AI_API_KEY，无法调用真实模型")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if response_format:
            payload["response_format"] = response_format
        settings = get_settings()
        attempts = max(1, int(settings.ai_max_retries))
        slot_key = ai_request_key(self.base_url)
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                async with ai_throttle.slot(slot_key):
                    async with httpx.AsyncClient(timeout=self.timeout) as client:
                        resp = await client.post(
                            f"{self.base_url}/chat/completions",
                            headers=self._headers(),
                            json=payload,
                        )
                status = resp.status_code
                if status in {408, 425, 429, 500, 502, 503, 504} and attempt < attempts - 1:
                    delay = retry_delay_seconds(
                        attempt,
                        settings.ai_retry_base_delay_seconds,
                        settings.ai_retry_max_delay_seconds,
                        parse_retry_after(resp),
                    )
                    logger.warning(
                        "AI 接口返回 HTTP {}，{:.1f}s 后重试（{}/{}）",
                        status,
                        delay,
                        attempt + 1,
                        attempts - 1,
                    )
                    await asyncio.sleep(delay)
                    continue
                resp.raise_for_status()
                data = resp.json()
                message = data["choices"][0]["message"]
                record_ai_usage(
                    data.get("usage"),
                    model=self.model,
                    prompt_text=json.dumps(messages, ensure_ascii=False),
                    completion_text=str(message.get("content") or ""),
                )
                return message
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt >= attempts - 1:
                    raise
                delay = retry_delay_seconds(
                    attempt,
                    settings.ai_retry_base_delay_seconds,
                    settings.ai_retry_max_delay_seconds,
                )
                logger.warning(
                    "AI 请求网络异常（{}），{:.1f}s 后重试（{}/{}）",
                    type(exc).__name__,
                    delay,
                    attempt + 1,
                    attempts - 1,
                )
                await asyncio.sleep(delay)
        if last_error is not None:  # pragma: no cover
            raise last_error
        raise RuntimeError("AI 请求失败")  # pragma: no cover

    async def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        return await self._chat(
            messages,
            tools=tools,
            temperature=temperature,
        )

    async def generate_persona_prompt(self, profile_text: str) -> str:
        """把结构化学生档案写成自然、可复用的人格提示词。"""
        messages = [
            {
                "role": "system",
                "content": (
                    "你擅长为学生本人写「人格/口吻模拟提示词」。根据用户给出的学生档案，"
                    "写一段可直接作为系统提示词使用的中文提示词：明确以第一人称模拟该学生，"
                    "概括其身份、性格、语言风格、真实经历、兴趣与价值观。"
                    "必须严格忠于档案：档案没有提供的性格、爱好、经历、口头禅、家庭情况、价值观等一律不得虚构或猜测；"
                    "信息不足时保持中性（例如只写姓名/学号，并明确要求作答时以第一人称、不得编造档案外的个人经历）。"
                    "同时约束不得留下 ××× 等占位符、不得自称 AI。只输出提示词正文，不要标题、不要解释。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"学生档案如下（只允许使用这里明确出现的信息，未出现的信息不要编造）：\n{profile_text}"
                ),
            },
        ]
        message = await self._chat(messages, temperature=0.4)
        return str(message.get("content") or "").strip()

    def _build_prompt(
        self, question: Question, context: str, material: str = "", structured: bool = False
    ) -> str:
        opts = ""
        if question.options:
            opts = "\n".join(
                f"{chr(ord('A') + i)}. {o}" for i, o in enumerate(question.options)
            )
            opts = "\n选项：\n" + opts
        mat = ""
        if material:
            mat = (
                "\n附件/参考资料内容（其中标记为「模板」「示例」的规定必须优先遵循，"
                f"参考资料仅作知识补充）：\n{material}\n"
            )
        prompt = (
            f"课程：{context}\n"
            f"题型：{question.qtype}\n"
            f"题目：{question.title}\n"
            f"{opts}\n"
            f"{mat}\n"
        )
        if structured:
            prompt += (
                "请按要求分三段输出，三段必须严格使用以下标签，不要使用 markdown 代码块：\n"
                "<thinking>\n用 2-4 句简洁中文写出你的分析思路（客观题可 1-2 句）：如题干关键信息、涉及的考点/知识点、如何确定答案或组织答案要点。不要在这里直接给出完整最终答案。\n</thinking>\n"
                "<answer>\n只写最终答案：选择题仅返回选项字母，判断题返回“正确/错误”，简答题给出符合【答案详细度】要求的解答正文。\n</answer>\n"
                "<reason>\n用 1-2 句中文给出简略解答原因/依据（为什么是这个答案）。\n</reason>"
            )
        else:
            prompt += (
                "请直接给出最终答案（选择题仅返回选项字母，判断题返回“正确/错误”，"
                "简答题给出符合【答案详细度】要求的解答正文），不要解释过程。"
            )
        if question.qtype == "short":
            prompt += (
                "\n\n【简答题特别要求（必须遵守）】\n"
                "这是主观作答题：请以学生本人第一人称「我」作答，结合【学生真实档案事实】中的性格特点、写作风格、"
                "学习经历与真实感受来组织语言和内容，使答案带有该学生本人的语气、思维习惯和个人特点；"
                "不要写成千篇一律的教科书或 AI 模板答案，不要自称 AI，也不要提及“模拟/扮演”；"
                "只结合与题目相关的档案信息，不要生硬堆砌；不得编造档案中未提供的具体奖项、身份、经历或精确事实。\n"
                f"{answer_detail_instruction(self.answer_detail)}"
            )
        return prompt

    def _student_fact_lines(self) -> list[str]:
        """把学生档案中与主观作答风格相关的真实字段整理为提示词事实。"""
        profile = self.student_profile or {}
        specs = (
            ("personality", "性格特点"),
            ("writing_style", "写作风格"),
            ("hobbies", "兴趣爱好"),
            ("course_experience", "课程学习经历与真实感受"),
            ("growth_experience", "成长经历与重要事件（可结合使用）"),
            ("strengths", "优点与擅长"),
            ("weaknesses", "不足与困惑"),
            ("goals", "目标与规划"),
            ("extra_info", "其他补充"),
        )
        lines: list[str] = []
        for key, label in specs:
            value = str(profile.get(key) or "").strip()
            if value:
                lines.append(f"- {label}：{value}")
        return lines

    def _answer_system_prompt(self) -> str:
        system_prompt = "你是学习通作业答题助手，正在模拟学生本人完成作业，只输出最终答案。"
        system_prompt += (
            "\n\n【作答依据（最重要）】主要依据题目提供的示例/模板文件内的规定作答："
            "必须遵守示例/模板规定的结构、格式、字段、步骤、篇幅、写法与风格，"
            "不得用通用写法或模型习惯覆盖；参考资料只用于补充知识、事实与引用。"
        )
        if self.persona:
            system_prompt += (
                "\n\n【模拟学生本人设定】\n"
                f"{self.persona}\n\n"
                "请严格以上述学生本人的身份、口吻、经历和价值观作答；"
                "客观题优先保证正确，主观题使用第一人称并体现个人特点，不要自称 AI。"
            )
        facts = self._student_fact_lines()
        if facts:
            system_prompt += (
                "\n\n【学生真实档案事实（主观题必须结合使用）】\n"
                + "\n".join(facts)
                + "\n简答题等主观作答题必须结合作答者本人的性格特点、写作风格与相关学习/成长经历来组织内容与语气；"
                "客观题只需要保证正确答案。只使用与题目相关的档案信息，不得编造档案未提供的具体经历。"
            )
        system_prompt += "\n\n【答案详细度】\n" + answer_detail_instruction(self.answer_detail)
        return system_prompt

    async def answer(
        self, question: Question, context: str, material: str = ""
    ) -> tuple[str, float | None]:
        message = await self._chat(
            [
                {"role": "system", "content": self._answer_system_prompt()},
                {"role": "user", "content": self._build_prompt(question, context, material)},
            ],
            temperature=0.35 if question.qtype in {"short", "fill"} else 0.2,
        )
        text = str(message.get("content") or "").strip()
        return text, None

    async def answer_detailed(
        self,
        question: Question,
        context: str,
        material: str = "",
        on_update: Any = None,
    ) -> tuple[str, float | None, str]:
        """流式作答：实时回调 <thinking> 内容，结束时返回答案与简略原因。"""
        if not self.api_key:
            raise RuntimeError("未配置 AI_API_KEY，无法调用真实模型")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self._answer_system_prompt()},
                {
                    "role": "user",
                    "content": self._build_prompt(question, context, material, structured=True),
                },
            ],
            "temperature": 0.35 if question.qtype in {"short", "fill"} else 0.2,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        raw = ""
        raw_reasoning = ""
        usage_data: dict[str, Any] | None = None
        last_emit = 0.0
        try:
            async with ai_throttle.slot(ai_request_key(self.base_url)):
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    async with client.stream(
                        "POST",
                        f"{self.base_url}/chat/completions",
                        headers=self._headers(),
                        json=payload,
                    ) as resp:
                        resp.raise_for_status()
                        async for line in resp.aiter_lines():
                            if not line or not line.startswith("data:"):
                                continue
                            chunk = line[5:].strip()
                            if not chunk or chunk == "[DONE]":
                                if chunk == "[DONE]":
                                    break
                                continue
                            try:
                                data = json.loads(chunk)
                            except Exception:  # noqa: BLE001
                                continue
                            if isinstance(data.get("usage"), dict):
                                usage_data = data["usage"]
                            choices = data.get("choices") or []
                            if not choices:
                                continue
                            delta = choices[0].get("delta") or {}
                            rc = str(delta.get("reasoning_content") or "")
                            if rc:
                                raw_reasoning += rc
                            content = str(delta.get("content") or "")
                            if content:
                                raw += content
                            if callable(on_update) and (rc or content):
                                now = time.monotonic()
                                if now - last_emit >= 0.06:
                                    last_emit = now
                                    thinking, answer_preview, reason_preview = _parse_tagged_response(raw)
                                    if raw_reasoning:
                                        thinking = (
                                            raw_reasoning
                                            + ("\n" + thinking if thinking else "")
                                        ).strip()
                                    on_update(thinking, answer_preview, reason_preview)
        except Exception as exc:  # noqa: BLE001
            logger.warning("AI 流式作答失败，回退非流式：{}", exc)
            text, conf = await self.answer(question, context, material)
            return text, conf, _default_brief_reason(question)

        record_ai_usage(
            usage_data,
            model=self.model,
            prompt_text=json.dumps(payload["messages"], ensure_ascii=False),
            completion_text=raw + raw_reasoning,
        )

        thinking, answer, reason = _parse_tagged_response(raw)
        if raw_reasoning and not thinking:
            thinking = raw_reasoning.strip()
        if not answer:
            answer = raw.strip()
        if not reason:
            reason = _default_brief_reason(question, thinking)
        if callable(on_update):
            on_update(thinking, answer, reason)
        return answer.strip(), None, reason.strip()

    async def fill_docx(self, context: str, material: str) -> dict[str, Any]:
        """阅读 docx 模板 + 参考资料，由 AI 判断类型并输出统一填写协议。"""
        if not self.api_key:
            raise RuntimeError("未配置 AI_API_KEY，无法调用真实模型")
        persona_block = f"【模拟学生本人设定】\n{self.persona}\n\n" if self.persona else ""
        prompt = (
            f"{persona_block}课程与作业：{context}\n\n"
            f"下面是这份作业的 docx 模板全文（含表格）以及参考资料：\n{material}\n\n"
            "【作答依据优先级（最高）】主要依据题目提供的示例/模板文件内的规定作答：\n"
            "   - 模板规定报告必须包含哪些章节、字段、表格、任务顺序、步骤数量、截图与文字说明要求、"
            "排版与命名等，就严格照做；示例文件怎么填写、怎么呈现，就照样模仿其结构、篇幅、写法与风格。\n"
            "   - 模板/示例的明确规定优先于通用模板与模型习惯；不得用通用结构覆盖或擅自增删模板要求的栏目、任务与步骤。\n"
            "   - 参考资料（如指导书 PDF）只用于补充知识点、命令与事实，不能改变模板/示例规定的作答结构、格式与步骤。\n\n"
            "请先判断这份 docx 属于哪种类型，再按对应格式填写：\n"
            "1. 如果模板里有「实验过程」「实验总结」表格（实验报告类），kind 取 experiment：\n"
            "   - 仔细阅读模板「实验过程」与参考附件（如 PDF 指导书）。模板可能是规则的任务清单，"
            "也可能由自然语言任务说明、代码片段和空白填写位混排。实验过程里出现「截图」「截屏」等字样的每一处"
            "都对应一张需要的截图；一个完整任务一条 step、一张截图（一问一图），不要把同一任务的不同命令/运行方式拆成多条，"
            "也不要遗漏带「截图」字样的任务。\n"
            "   - 如果材料末尾附有【模板实验过程任务清单（一问一图：共 N 个任务）】，steps 必须恰好 N 条，"
            "严格按清单顺序与每个任务一一对应；清单中的每个任务只输出一条 step，不得拆分、合并或遗漏。\n"
            "   - 任务清单中标注【模板内嵌图片 OCR…】表示模板该处有一张内嵌的代码/示例图片，并附上了按行对齐的 OCR 文本。"
            "OCR 可能有少量错字、空格间隙或引号/反引号/转义符识别误差；你必须按 Shell 语法与上下文把它还原成图片中的准确代码，"
            "变量名、大小写、引号、转义、反引号与输出标记（如 OK1、OK2 等）以模板图片为准，绝不能套用参考资料里的其他示例（如不同的变量值、不同的输出文字）。"
            "cmd 要完整展示用 vim 编辑该脚本内容并运行的过程，output 必须是该脚本运行后的真实合理输出；仍只输出一条 step 和一张截图。\n"
            "   - 若只标注【模板内嵌图片：代码/示例】而没有 OCR 文本，则结合上下文、实验目的与参考资料推断出合理的脚本并生成对应命令输出，"
            "该任务仍然只输出一条 step 和一张截图。\n"
            "   - 每条 step 含：text（第一人称一句话，说明该任务做了什么、看到什么结果）、"
            "cmd（该任务实际执行的 Linux 命令或脚本）、output（模拟终端输出，不含命令提示符）。\n"
            "   - 禁止连接虚拟机、SSH、远程主机或真实执行命令。请依据模板、参考资料与 Linux 知识"
            "生成真实可信的命令输出；前后步骤的文件、目录、用户、主机名状态要一致，命令与输出一一对应。"
            "参考指导书里的命令写法与输出风格（如 CentOS / Ubuntu 的包管理、IP、防火墙命令差异）。\n"
            "   - 如果任务中有 ping 域名（如 ping www.gzgs.edu.cn），材料末尾会给出【可核验的域名解析结果】，"
            "必须使用其中本机 DNS 解析到的真实 IPv4 地址：PING 行、bytes from/from 行以及后续统计中的 IP 全部保持一致，不要凭空编造 IP。\n"
            "   - prompt 可选：该步骤的终端提示符，例如 root@主机名:~#（默认 root@学号:~#）；"
            "如果某一步修改了主机名，后面的步骤可使用新的主机名。\n"
            "   - exchanges 可选，但多命令 / 交互式步骤必须使用：exchanges 是按真实先后顺序排列的数组，"
            "每项 {prompt: 该行提示符, cmd: 在提示符下输入的命令, output: 这条命令立即产生的输出}。"
            "渲染器会按数组顺序交错显示「提示符+输入」和「输出」，因此多条命令、进入 bc / mysql / read / vim 等交互程序、"
            "或提示符会变化时，必须把每次输入与输出拆成独立 exchange，不能把多条交互命令全部塞进一个 cmd 再让所有输出堆到末尾。\n"
            "     示例1（bc -q）：exchange1 prompt=\"root@学号:~# \" cmd=\"bc -q\" output=\"\"；"
            "之后每条表达式各自一个 exchange：prompt=\"\"（bc 交互输入无提示符） cmd=\"255*366\" output=\"93330\"；"
            "cmd=\"quit\" output=\"\"。\n"
            "     示例2（mysql）：登录 exchange 用 shell 提示符 cmd=\"mysql -u root -p\" output=\"Enter password:\\nWelcome ...\"；"
            "进入后每条 SQL 的 exchange 用 prompt=\"mysql> \"，cmd=\"CREATE USER ...;\" output=\"Query OK...\"；"
            "输入 exit 的 exchange 用 prompt=\"mysql> \" cmd=\"exit\" output=\"Bye\"；随后在 shell 里执行的 "
            "mysql ... < file / mysqldump ... > file 必须使用 shell 提示符（root@...:~# ），不能使用 mysql> 提示符。\n"
            "     示例3（读输入/脚本运行）：bash read.sh 的 exchange 用 shell 提示符，output 里先写程序提示行和用户输入的结果；"
            "不要给脚本内部每一行都套上 root shell 提示符。\n"
            "     若一个 exchange 的 cmd 是单条多行 MySQL SQL（如 CREATE TABLE），放同一个 exchange 的 cmd 里即可，"
            "渲染器会自动对未以分号结束的续行使用 \"    -> \" 提示符，而不是每行重复 mysql>。\n"
            "   - editor 可选（模板要求用 vim 编写脚本时必须使用）：editor={\"filename\":\"脚本名.sh\",\"lines\":[\"脚本第1行\",\"脚本第2行\",...]}。"
            "lines 必须是模板给出的准确脚本内容（或根据任务要求编写的完整脚本），保留 #!/bin/bash、引号、变量、缩进与 echo 空行，"
            "不能把脚本内容当成一条条 shell 命令；渲染器会在截图上半部分画出带行号的 vim 编辑器画面，"
            "再把 exchanges 里运行该脚本的命令和输出接在下方，仍是一张完整截图。"
            "使用 editor 时，exchanges 从运行脚本的命令开始（如 bash a0.sh ... 或 ./example.sh），不要再重复 vim 文件名；"
            "例如任务4/5：editor.lines 放模板内嵌代码或 a0.sh 的完整脚本，exchanges 只放 bash var.sh / bash a0.sh <参数> 及其真实输出。"
            "如果任务只是用 shell 内置 if 或 read 命令演示，可以不使用 editor，直接在 exchanges 中输入命令与输出；"
            "若用 vim 编写了自定义脚本（如 read.sh、checkfile.sh、checkdir.sh），则把脚本全文放进 editor。\n"
            "   - 环境与版本一致性（必须检查）：如果模板/任务里出现 el8 软件包名或 mysql84-community-release-el8，"
            "整个实验环境必须是 CentOS/RHEL 8 (el8)：登录 banner 不出现 TencentOS / CentOS Stream 10，"
            "dnf 安装/卸载输出中的包后缀全部是 .el8（如 mariadb-*-*.el8.x86_64、mysql-community-*-*.el8.x86_64），"
            "禁止混用 el9 / el10；若模板没有 el8，则按参考资料/模板给出的系统版本保持所有步骤一致。"
            "前后步骤的文件名、数据库名、用户名、密码、主机名、当前所在 shell/mysql 客户端状态必须保持一致；"
            "严格使用模板明确给出的命令、路径、密码和数据库名（模板写 db3601 就不要改成 DB3601），不得随意改名或编造不存在的步骤。\n"
            "     文件状态连续性举例：前面用 vim 写好并保留的 example.sh、var.sh、a0.sh 等脚本和刚创建的 学号.txt、d学号 文件夹，"
            "在后续执行 ls 时都不能凭空消失；如果只想确认本次新建的两个对象，请用 ls -ld 202600000001.txt d202600000001 精确查看，"
            "不要用 ls -l 却只输出两个新建项而漏掉已有脚本。\n"
            "   - 算术与命令输出必须严格正确：不要心算，按 Shell / bc / expr / MySQL 的真实语义逐项计算；"
            "bash 的 $(( )) 与 expr 是整数除法（向下取整），bc 默认 scale=0，设置 scale=N 后除法保留 N 位小数。"
            "任务清单/材料末尾如给出【数值计算事实】，必须严格使用该结果。"
            "bc 中字面量 7.2 不会因 scale=6 自动补零；若题目要求体现 6 位小数，请用能真得到该结果的表达式（如 7.2/1）并输出正确结果。"
            "step.text 中不要写没有把握的中间计算结果（例如学号/2026 的商），只描述用了什么命令并写最终正确结果即可。\n"
            "   - screen 可选：默认 \"terminal\"。如果某任务是物理机 / VMware 图形界面操作"
            "（例如“打开物理机的网络设置，启用 VMnet1 和 VMnet8 两个虚拟网卡”“打开 VMware 虚拟网络编辑器”等），"
            "不要伪造 Linux 终端命令或把中文说明放进 cmd；请设 screen=\"gui\"、cmd=\"\"、"
            "gui_title（窗口标题，如“网络连接”）、gui_rows（2~6 行界面状态，如 \"VMnet1  仅主机模式  已启用\"），"
            "output 可留空或简短说明。该任务仍然只输出一条 step 和一张截图。\n"
            "   - project_title 可选：检查模板表格的项目名称是否与作业标题/实验内容明显不符"
            "（例如作业是实验十，模板却写实验十一）；只有明显错配时才给出修正后的完整项目名称，"
            "否则留空以保留模板原标题，不要简单用作业标题覆盖正确的项目名称。\n"
            "   - 另给 summary（80~150 字第一人称实验总结，结合本次实验学到的命令与收获）。\n"
            "2. 如果模板正文是若干道题、每题后面有「答：」空位（问答/论述题类），kind 取 qa：\n"
            "   - answers 按题号顺序逐题作答，答案完整、条理清晰、引用参考资料知识点。\n"
            "3. 其它情况 kind 取 text，answers 给出一段完整作答即可。\n"
            "请直接使用模拟学生本人的真实姓名、学号（如有）写入内容，不要留下 ××× 等占位符；"
            "如确需占位，学号用 {学号}、姓名用 {姓名}。\n"
            "严格只输出如下 JSON（不要任何多余文字、不要 markdown 代码块标记）：\n"
            '{"kind":"experiment","steps":[{"text":"...","cmd":"...","output":"...","prompt":"root@学号:~#","screen":"terminal","gui_title":"","gui_rows":[],"exchanges":[{"prompt":"root@学号:~# ","cmd":"...","output":"..."}],"editor":{"filename":"","lines":[]}}],"project_title":"","summary":"..."}\n'
            '或 {"kind":"qa","answers":["第1题答案...","第2题答案..."]}\n'
            '或 {"kind":"text","answers":["完整作答..."]}'
        )
        message = await self._chat(
            [
                {
                    "role": "system",
                    "content": (
                        "你是作业 docx 填写助手，正在模拟学生本人完成作业，只输出严格 JSON。"
                        "\n\n【作答依据】主要依据提供的示例/模板文件内的规定作答；"
                        "结构、字段、任务步骤、截图与文字说明、写法风格都以模板/示例为准，"
                        "参考资料仅作知识补充。"
                        + (f"\n\n【模拟学生本人设定】\n{self.persona}" if self.persona else "")
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            response_format={"type": "json_object"},
        )
        text = str(message.get("content") or "").strip()
        import json as _json
        import re as _re

        m = _re.search(r"\{.*\}", text, _re.S)
        raw = m.group(0) if m else text
        result = _json.loads(raw)
        result.setdefault("kind", "text")
        return result


def get_provider() -> AIProvider:
    settings = get_settings()
    if settings.ai_provider == "openai_compatible":
        return OpenAICompatibleProvider()
    return MockProvider()


async def _do_submit(
    session_id: str,
    assignment: Assignment,
    questions: list[Question],
    submission_files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """调用学习通客户端提交作业（统一提交入口，含禁用开关）。"""
    if not get_settings().submit_enabled:
        return {
            "ok": False,
            "message": "提交功能已禁用（当前为数据采集 / AI 写入测试模式）",
        }
    session_data = session_manager.get(session_id)
    client = build_client(session_data)
    try:
        answers = {q.index: (q.answer or "") for q in questions}
        result = await client.submit_assignment(
            assignment,
            answers,
            submission_files=submission_files or [],
        )
        result.setdefault("message", "提交成功" if result.get("ok") else "提交失败")
        return result
    finally:
        await _close_client(client)


async def _close_client(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


async def _collect_attachments(
    assignment: Assignment, session_id: str, task_id: str
) -> tuple[str, str | None]:
    """下载作业附件到磁盘，抽取文本。

    返回 (material 文本, docx 模板路径或 None)。
    文件型作业（如实验报告）的核心要求藏在附件（实验指导书 + 模板）里。
    """
    if not assignment.attachments:
        return "", None
    from app.core.settings import get_settings as _gs

    settings = _gs()
    out_dir = Path(settings.data_dir) / "attachments" / task_id
    out_dir.mkdir(parents=True, exist_ok=True)

    session_data = session_manager.get(session_id)
    client = build_client(session_data)
    parts: list[str] = []
    template_path: str | None = None
    try:
        for att in assignment.attachments:
            try:
                result = await client.download_attachment(att.objectid)
                content = result.get("content", b"")
                filename = att.name or result.get("filename", "")
                if not content:
                    continue
                safe = re.sub(r'[\\/:*?"<>|\s]+', "-", filename).strip("-") or "attachment"
                dest = out_dir / safe
                dest.write_bytes(content)
                text = extract_text_from_bytes(filename, content)
                parts.append(f"【附件：{filename}】\n{text}")
                # 记录 docx 模板（后续生成实验报告）
                if template_path is None and safe.lower().endswith(".docx"):
                    template_path = str(dest)
            except Exception as exc:  # noqa: BLE001
                logger.warning("附件 {} 处理失败：{}", att.name, exc)
                parts.append(f"【附件：{att.name}】\n（下载或抽取失败：{exc}）")
    finally:
        await _close_client(client)
    return "\n\n".join(parts), template_path


async def _build_experiment_docx(
    assignment: Assignment,
    session_id: str,
    task_id: str,
    template_path: str,
    result: dict[str, Any],
    update_progress=None,
    *,
    profile: dict[str, Any] | None = None,
    uid: str = "legacy",
) -> tuple[list[Question], str | None]:
    """实验报告：渲染 AI 生成的步骤截图 → 生成 docx。

    返回 (作答题目列表, docx 输出路径或 None)。
    result 为 AI 输出的填写协议（含 steps/summary）。
    """
    from app.services.docx_report import (
        build_report_docx,
        extract_experiment_label,
        sanitize_filename,
    )
    from app.services.terminal_render import (
        render_gui_panel,
        render_terminal,
        render_transcript,
        render_vim_session,
    )

    settings = get_settings()
    profile = profile or load_student_profile(uid)
    steps = result.get("steps", [])
    summary = result.get("summary", "")
    project_title = str(result.get("project_title") or result.get("title") or "").strip()

    student_id = str(profile.get("student_id") or settings.student_id)
    student_name = str(profile.get("name") or settings.student_name)

    # 渲染每步终端截图
    shot_dir = Path(settings.data_dir) / "attachments" / task_id / "shots"
    shot_dir.mkdir(parents=True, exist_ok=True)
    default_prompt = f"root@{student_id}:~# "
    total_steps = max(len(steps), 1)
    enforce_el8 = bool(
        re.search(
            r"(?i)(?:^|[-_.\s])el8(?:[-_.\s]|$)",
            json.dumps(steps, ensure_ascii=False),
        )
    )
    for i, st in enumerate(steps, 1):
        text = str(st.get("text", "")).replace("{学号}", student_id).replace("{姓名}", student_name)
        cmd = str(st.get("cmd", "")).replace("{学号}", student_id).replace("{姓名}", student_name)
        out = str(st.get("output", "")).replace("{学号}", student_id).replace("{姓名}", student_name)
        cmd, out = _fix_ping_domain_ips(cmd, out)
        cmd, out = _fix_arithmetic_output(cmd, out)
        if enforce_el8:
            cmd = _normalize_el8_text(cmd)
            out = _normalize_el8_text(out)
        normalized_exchanges: list[dict[str, Any]] = []
        if isinstance(st.get("exchanges"), list):
            for raw_ex in st["exchanges"]:
                if not isinstance(raw_ex, dict):
                    continue
                ex = dict(raw_ex)
                ex_cmd = str(ex.get("cmd", "") or "").replace("{学号}", student_id).replace("{姓名}", student_name)
                ex_out = str(ex.get("output", "") or "").replace("{学号}", student_id).replace("{姓名}", student_name)
                ex_cmd, ex_out = _fix_ping_domain_ips(ex_cmd, ex_out)
                ex_cmd, ex_out = _fix_arithmetic_output(ex_cmd, ex_out)
                if enforce_el8:
                    ex_cmd = _normalize_el8_text(ex_cmd)
                    ex_out = _normalize_el8_text(ex_out)
                ex["cmd"] = ex_cmd
                ex["output"] = ex_out
                if "prompt" in ex and ex.get("prompt") is not None:
                    ex["prompt"] = str(ex.get("prompt") or "").replace("{学号}", student_id).replace("{姓名}", student_name)
                normalized_exchanges.append(ex)
        math_cmd = "\n".join(
            [cmd] + [str(ex.get("cmd") or "") for ex in normalized_exchanges]
        )
        text = _fix_arithmetic_text(text, math_cmd)
        st["text"] = text
        st["cmd"] = cmd
        st["output"] = out
        if normalized_exchanges:
            st["exchanges"] = normalized_exchanges
        editor = st.get("editor") if isinstance(st.get("editor"), dict) else None
        editor_filename = ""
        editor_lines: list[str] = []
        if editor:
            editor_filename = str(editor.get("filename") or "script.sh").replace("{学号}", student_id).replace("{姓名}", student_name)
            raw_lines = editor.get("lines") or []
            if isinstance(raw_lines, str):
                raw_lines = raw_lines.splitlines()
            editor_lines = [
                str(x).replace("{学号}", student_id).replace("{姓名}", student_name)
                for x in raw_lines
            ]
            st["editor"] = {"filename": editor_filename, "lines": editor_lines}
            if normalized_exchanges:
                base_name = Path(editor_filename).name
                filtered = [
                    ex
                    for ex in normalized_exchanges
                    if not re.match(
                        rf"^\s*vim\s+(?:.*/)?{re.escape(base_name)}\s*$",
                        str(ex.get("cmd") or ""),
                    )
                ]
                normalized_exchanges = filtered
                st["exchanges"] = filtered
        img = shot_dir / f"step_{i}.png"
        prompt_text = str(st.get("prompt") or "").strip() or default_prompt
        if prompt_text and not prompt_text.endswith(" "):
            prompt_text += " "
        screen_type = str(st.get("screen") or "").strip().lower()
        gui_title = str(st.get("gui_title") or "").strip()
        gui_rows_raw = st.get("gui_rows") or []
        if isinstance(gui_rows_raw, str):
            gui_rows = [x.strip() for x in gui_rows_raw.splitlines() if x.strip()]
        elif isinstance(gui_rows_raw, list):
            gui_rows = [str(x) for x in gui_rows_raw if str(x).strip()]
        else:
            gui_rows = []
        if screen_type == "gui" or (gui_title and gui_rows):
            render_gui_panel(gui_title or (text[:28] if text else "系统设置"), gui_rows, img)
            # 记录生成的窗口文本，避免下游把空 cmd 当成错误
            if not out:
                st["output"] = "；".join(gui_rows)
        elif editor_lines:
            shell_exchanges = list(normalized_exchanges)
            if not shell_exchanges and cmd:
                shell_exchanges = [{"prompt": prompt_text, "cmd": cmd, "output": out}]
            render_vim_session(editor_filename, editor_lines, shell_exchanges, img)
        elif normalized_exchanges:
            render_transcript(normalized_exchanges, img)
        else:
            render_terminal(prompt_text, cmd, out, img)
        st["image"] = str(img)
        if update_progress:
            update_progress(
                stage="渲染截图",
                message=f"正在生成实验截图 {i}/{total_steps}",
                percent=30 + int(40 * i / total_steps),
                current=i,
                total=total_steps,
            )

    # 生成 docx（命名：学号-姓名-实验N）
    if update_progress:
        update_progress(stage="生成docx", message="正在写入实验报告 docx 文件…", percent=75)
    exp_name = (
        extract_experiment_label(assignment.title)
        or extract_experiment_label(project_title)
        or sanitize_filename(assignment.title)
        or "实验"
    )
    out_name = f"{student_id}-{student_name}-{exp_name}.docx"
    out_path = Path(settings.data_dir) / "reports" / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    build_report_docx(
        template_path,
        steps,
        summary,
        out_path=out_path,
        student_id=student_id,
        student_name=student_name,
        title=assignment.title,
        project_title=project_title,
    )
    if update_progress:
        update_progress(stage="生成docx", message="实验报告 docx 已生成", percent=85)

    # 组装作答展示（供前端报告展示）
    steps_text = "\n".join(
        f"{i}. {s['text']}" for i, s in enumerate(steps, 1)
    )
    question = Question(
        index=1,
        qtype="short",
        title=f"请根据附件完成实验报告（共 {len(steps)} 步）",
        answer=f"【实验过程】\n{steps_text}\n\n【实验总结】\n{summary}",
    )
    return [question], str(out_path)


async def _build_qa_docx(
    assignment: Assignment,
    template_path: str,
    result: dict[str, Any],
    update_progress=None,
    *,
    profile: dict[str, Any] | None = None,
    uid: str = "legacy",
) -> tuple[list[Question], str | None]:
    """问答型作业：填入「答：」段落 → 生成 docx。

    result 为 AI 输出的填写协议（含 answers）。
    """
    import docx as _docx

    from app.services.docx_report import build_qa_docx, find_qa_answer_paragraphs, sanitize_filename
    from app.services.text_normalize import strip_answer_prefix

    settings = get_settings()
    profile = profile or load_student_profile(uid)
    student_id = str(profile.get("student_id") or settings.student_id)
    student_name = str(profile.get("name") or settings.student_name)

    # 从模板提取题目（「答：」之前的非空段落，且含数字序号）
    d = _docx.Document(template_path)
    questions: list[str] = []
    for p in d.paragraphs:
        t = p.text.strip()
        if t.startswith("答"):
            continue
        if re.match(r"^\d+[、.．]", t) and len(t) > 10:
            questions.append(t)
    if not questions:
        n = len(find_qa_answer_paragraphs(template_path))
        questions = [f"第{i+1}题" for i in range(n)]

    answers = result.get("answers", [])
    # 补齐/截断到题目数量
    # AI 回答有时自带「答：」前缀；先剥离，避免模板再拼「答：」后出现「答：答：」
    answers = [
        strip_answer_prefix(answers[i]) if i < len(answers) else ""
        for i in range(len(questions))
    ]

    # 生成 docx
    if update_progress:
        update_progress(stage="生成docx", message="正在写入作业 docx 文件…", percent=75)
    exp_name = sanitize_filename(assignment.title) or "作业"
    out_name = f"{student_id}-{student_name}-{exp_name}.docx"
    out_path = Path(settings.data_dir) / "reports" / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    build_qa_docx(
        template_path,
        answers,
        out_path=out_path,
        student_id=student_id,
        student_name=student_name,
    )
    if update_progress:
        update_progress(stage="生成docx", message="作业 docx 已生成", percent=85)

    # 组装作答展示
    def _numbered_question(index: int, text: str) -> str:
        # 模板题目本身常已带「1、」「2.」等序号，只有缺序号时才补编号
        if re.match(r"^\s*\d+\s*[、.．)]", text):
            return text
        return f"{index + 1}. {text}"

    qa_text = "\n\n".join(
        f"{_numbered_question(i, questions[i])}\n答：{answers[i]}"
        for i in range(len(questions))
    )
    question = Question(
        index=1,
        qtype="short",
        title=f"请完成 {assignment.title}（共 {len(questions)} 题）",
        answer=qa_text,
    )
    return [question], str(out_path)


def _apply_placeholders_to_fill_result(result: dict[str, Any], profile: dict[str, Any]) -> None:
    """把 docx 填写协议中的占位符替换为真实学生信息。"""
    for step in result.get("steps", []) or []:
        if isinstance(step, dict):
            for key in ("text", "cmd", "output"):
                if isinstance(step.get(key), str):
                    step[key] = apply_student_placeholders(step[key], profile)
    if isinstance(result.get("summary"), str):
        result["summary"] = apply_student_placeholders(result["summary"], profile)
    if isinstance(result.get("answers"), list):
        result["answers"] = [
            apply_student_placeholders(str(a), profile) for a in result["answers"]
        ]


_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_PING_HOST_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])ping\s+(?:(?:-\S+)(?:\s+\d+)?\s+)*([A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,})"
)
_DOMAIN_IP_CACHE: dict[str, str] = {}


def _ping_hosts(text: str | None) -> list[str]:
    hosts: list[str] = []
    for match in _PING_HOST_RE.finditer(str(text or "")):
        host = match.group(1).strip().rstrip(".").lower()
        if host and host not in hosts:
            hosts.append(host)
    return hosts


def _resolve_domain_ipv4(host: str) -> str:
    """解析域名的真实 IPv4（仅查 DNS，不连接虚拟机/SSH/远程主机）。"""
    if host in _DOMAIN_IP_CACHE:
        return _DOMAIN_IP_CACHE[host]
    ip = ""
    try:
        ip = socket.gethostbyname(host)
        if not _IPV4_RE.fullmatch(ip):
            ip = ""
    except Exception:  # noqa: BLE001
        ip = ""
    _DOMAIN_IP_CACHE[host] = ip
    return ip


def _ping_dns_notes(text: str | None) -> str:
    """给 AI 的真实域名解析事实，避免凭空编造 ping 的公网 IP。"""
    notes: list[str] = []
    for host in _ping_hosts(text):
        ip = _resolve_domain_ipv4(host)
        if ip:
            notes.append(f"- {host} 的 IPv4 地址：{ip}")
    if not notes:
        return ""
    return (
        "【可核验的域名解析结果（ping 任务必须使用以下真实 IP，不得编造其他 IP）】\n"
        + "\n".join(notes)
    )


def _fix_ping_domain_ips(cmd: str, output: str) -> tuple[str, str]:
    """把 ping 输出里 AI 编造的域名 IP 更正为本机 DNS 解析到的真实 IPv4。"""
    cmd = str(cmd or "")
    output = str(output or "")
    hosts = _ping_hosts(cmd) or _ping_hosts(output)
    if not hosts:
        return cmd, output
    for host in hosts:
        ip = _resolve_domain_ipv4(host)
        if not ip:
            continue
        old_ips: set[str] = set()
        for line in output.splitlines():
            low = line.lower()
            if host in low or "icmp_seq" in low or "bytes from" in low:
                old_ips.update(_IPV4_RE.findall(line))
        old_ips.discard(ip)
        for old in old_ips:
            output = output.replace(old, ip)
            cmd = cmd.replace(old, ip)
    return cmd, output


def _eval_int_expr(expr: str) -> int | None:
    """安全计算纯整数算术表达式（Shell $(( )) / expr 语义：整数除法截断）。"""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except Exception:  # noqa: BLE001
        return None

    def eval_node(node: ast.AST) -> int:
        if isinstance(node, ast.Expression):
            return eval_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
            return int(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = eval_node(node.operand)
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp):
            left = eval_node(node.left)
            right = eval_node(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, (ast.Div, ast.FloorDiv)):
                if right == 0:
                    raise ValueError("division by zero")
                return int(left / right)  # Shell/expr 整数除法向零截断
            if isinstance(node.op, ast.Mod):
                if right == 0:
                    raise ValueError("division by zero")
                return left - int(left / right) * right
        raise ValueError("unsupported expression")

    try:
        return int(eval_node(tree))
    except Exception:  # noqa: BLE001
        return None


def _arithmetic_expected(cmd: str) -> list[str]:
    """从 echo $((...)) / expr 命令中按顺序算出真实结果。"""
    expected: list[str] = []
    for raw_line in str(cmd or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.search(r"echo\s+\$\(\(\s*(.+?)\s*\)\)", line)
        if m:
            val = _eval_int_expr(m.group(1))
            if val is not None:
                expected.append(str(val))
            continue
        m = re.match(r"^expr\s+(.+)$", line)
        if m:
            val = _eval_int_expr(m.group(1).strip())
            if val is not None:
                expected.append(str(val))
    return expected


def _fix_arithmetic_output(cmd: str, output: str) -> tuple[str, str]:
    """确定性纠正 echo $(( )) / expr 步骤的整数结果，避免模型心算出错。"""
    expected = _arithmetic_expected(cmd)
    if not expected:
        return cmd, str(output or "")
    lines = str(output or "").splitlines()
    numeric_idx = [i for i, ln in enumerate(lines) if re.fullmatch(r"\s*-?\d+\s*", ln)]
    if len(numeric_idx) == len(expected):
        for idx, val in zip(numeric_idx, expected):
            lines[idx] = val
        return cmd, "\n".join(lines)
    # 纯算术步骤的输出应只有这些数字；丢弃模型编造的错误数字
    if not lines or len(numeric_idx) == len([ln for ln in lines if ln.strip()]):
        return cmd, "\n".join(expected)
    # 如果输出中混有提示文字，只在末尾追加真实结果
    return cmd, "\n".join([*lines, *expected])


def _fix_arithmetic_text(text: str, cmd: str) -> str:
    """若步骤说明里写了错误的中间计算结果（如把学号/2026 说成 100006），改成不含错误数字的说明。"""
    expected = _arithmetic_expected(cmd)
    if not expected:
        return text
    allowed = set(re.findall(r"\d+", cmd)) | set(expected)
    suspicious = [n for n in re.findall(r"\d+", text) if n not in allowed]
    if not suspicious:
        return text
    if re.search(r"(?m)^\s*expr\b", cmd):
        return f"我用 expr 计算了题目中的表达式，结果是 {expected[-1]}。"
    return f"我用 $(( )) 算术扩展计算了题目中的表达式，并用 echo 输出结果 {expected[-1]}。"


def _arithmetic_notes(text: str, student_id: str) -> str:
    """为任务清单中带学号的算术题和 expr 题生成确定性计算结果，注入 AI 材料。"""
    sid = str(student_id or "").strip()
    notes: list[str] = []
    replaced = str(text or "").replace("你的学号", sid) if sid else str(text or "")
    for line in replaced.splitlines():
        if any(token in line for token in ("运行结果", "$(())", "算术扩展")):
            candidate = line.split("运行结果")[-1]
            candidate = re.split(r"[，,；;。]", candidate)[0]
            candidate = re.sub(r"[^0-9+\-*/%() ]", "", candidate).strip()
            if candidate and any(op in candidate for op in "+-*/%") and sid and sid in candidate:
                val = _eval_int_expr(candidate)
                if val is not None:
                    notes.append(f"{candidate} = {val}")
        for m in re.finditer(
            r"(?i)(?<![A-Za-z0-9])expr[^0-9\n]{0,12}([0-9][0-9+\-*/%() ]+)", line
        ):
            expr = m.group(1).strip()
            val = _eval_int_expr(expr)
            if val is not None:
                notes.append(f"expr {expr} = {val}")
    if not notes:
        return ""
    # 去重并保留顺序
    seen: set[str] = set()
    unique = [n for n in notes if not (n in seen or seen.add(n))]
    return "【数值计算事实（已按整数运算/precedence 精确计算，输出必须与此一致）】\n" + "\n".join(
        f"- {n}" for n in unique
    )


_EL8_KERNEL = "4.18.0-348.7.1.el8_5.x86_64"


def _environment_notes(text: str) -> str:
    """模板出现 el8 软件包时，明确告诉 AI 整个实验环境统一为 CentOS/RHEL 8。"""
    if not re.search(r"(?i)(?:^|[-_.\s])el8(?:[-_.\s]|$)", str(text or "")):
        return ""
    return (
        "【环境一致性事实（必须遵守）】模板/任务中出现 el8 软件包（例如 mysql84-community-release-el8-3.noarch.rpm），"
        "因此整个实验环境是 CentOS/RHEL 8 (el8)：登录 welcome 为 CentOS Linux 8 (Core) 或 CentOS Stream 8，"
        f"内核形如 {_EL8_KERNEL}；dnf 安装/卸载/查询输出中的软件包后缀全部是 .el8（如 mariadb-*-*.el8.x86_64、"
        "mysql-community-*-*.el8.x86_64、wget-*-*.el8.x86_64）；禁止出现 TencentOS / Tencent OS / CentOS Stream 10 / el9 / el10。"
    )


def _normalize_el8_text(text: str) -> str:
    """确定性修正 AI 混用的 CentOS 10 / TencentOS / el9 / el10 输出为 el8 环境。"""
    text = str(text or "")
    text = text.replace("CentOS Stream 10 (Tencent OS)", "CentOS Linux 8 (Core)")
    text = text.replace("CentOS Stream 10 (TencentOS)", "CentOS Linux 8 (Core)")
    text = text.replace("CentOS Stream 10", "CentOS Linux 8 (Core)")
    text = text.replace("TencentOS", "CentOS")
    text = text.replace("Tencent OS", "CentOS")
    text = re.sub(r"(?i)\bkernel\s+\S+\s+on an x86_64", f"Kernel {_EL8_KERNEL} on an x86_64", text)
    text = re.sub(r"(?<![A-Za-z0-9])el10(?![A-Za-z0-9])", "el8", text)
    text = re.sub(r"(?<![A-Za-z0-9])el9(?![A-Za-z0-9])", "el8", text)
    text = text.replace(".el10", ".el8").replace(".el9", ".el8")
    text = text.replace("-el10", "-el8").replace("-el9", "-el8")
    return text


def _ensure_generated_report_in_submission_files(
    docx_path: str | None, submission_files: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """保证最终交付的 DOCX 是包含文字/截图/模板格式的完整报告。

    提交形式分析代理有时会调用脚本重新读原始模板重建 docx，导致图片和排版丢失；
    无论代理返回的 docx 是如何生成的，这里统一用已经填好的报告文件覆盖它
    （保留代理确定的最终文件名与元数据，只替换内容并更新大小）。
    """
    if not docx_path:
        return submission_files
    src = Path(docx_path)
    if not src.exists():
        return submission_files
    for f in submission_files:
        if not isinstance(f, dict):
            continue
        if str(f.get("format") or "").lower() != "docx":
            continue
        dest = Path(str(f.get("path") or ""))
        if not str(dest) or dest.resolve() == src.resolve():
            continue
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            f["size"] = dest.stat().st_size
            f["mime"] = MIME_TYPES["docx"]
            f["source"] = "generated_report"
            logger.info("已用完整填写的实验/报告 docx 覆盖提交文件：{}", dest.name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("覆盖提交 docx 失败（{}）：{}", dest, exc)
    return submission_files


async def run_assignment_task(
    task_id: str,
    assignment: Assignment,
    session_id: str,
    auto_submit: bool,
    *,
    resume: bool = False,
) -> None:
    """后台任务：AI 逐题作答 → 生成报告 → 按开关提交。

    文件型作业（带附件）：先下载附件抽取文本，再让 AI 按附件要求生成报告内容。
    """
    provider = get_provider()
    settings = get_settings()
    started = time.perf_counter()
    session_data = session_manager.get(session_id) or {}
    uid = normalize_owner_uid(session_data.get("uid") or session_id)
    scoped_tasks = tasks_store.for_user(uid)
    scoped_reports = reports_store.for_user(uid)
    profile = load_student_profile(
        uid,
        default_name=str(session_data.get("nickname") or ""),
        default_uid=str(session_data.get("uid") or ""),
        default_school=str(session_data.get("school") or ""),
    )
    set_usage_context(
        uid, scene="answer", task_id=task_id, assignment_id=assignment.assignment_id
    )
    provider.set_student_context(effective_persona_prompt(profile), profile)

    def _update(**fields: Any) -> None:
        data = scoped_tasks.load(task_id) or {}
        data.update({"updated_at": datetime.now().isoformat(), **fields})
        scoped_tasks.save(task_id, data)

    def update_progress(**fields: Any) -> None:
        data = scoped_tasks.load(task_id) or {}
        progress = dict(data.get("progress", {}))
        progress.update(fields)
        data.update({"updated_at": datetime.now().isoformat(), "progress": progress})
        scoped_tasks.save(task_id, data)

    try:
        total = len(assignment.questions)
        _update(
            status=TaskStatus.RUNNING.value,
            total_questions=total,
            submission_files=[],
            submission_requirement="",
        )

        context = f"{assignment.course_name} · {assignment.title}"

        # 学生上传的资料（模板/示例/要求/参考资料，数据库保存）作为 AI 作答与提交形式分析的参考材料
        try:
            uploaded_templates = list_templates(assignment.assignment_id, text_limit=None, uid=uid)
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取作业模板失败：{}", exc)
            uploaded_templates = []
        uploaded_template_material = templates_material(uploaded_templates)
        if uploaded_templates:
            update_progress(
                stage="读取模板",
                message=f"已加载 {len(uploaded_templates)} 个代写资料（模板/示例/参考资料），AI 将参考它们作答…",
                percent=8,
            )

        # 下载附件并抽取文本；若含 docx 实验报告模板则走 docx 生成流程
        if assignment.attachments:
            update_progress(stage="下载附件", message="正在下载作业附件…", percent=5)
        attachment_material, template_path = await _collect_attachments(
            assignment, session_id, task_id
        )
        material = "\n\n".join(
            part for part in (uploaded_template_material, attachment_material) if part
        )
        # 提前把“题目明确要求的文件格式”写进任务，前端在文件尚未生成时就能隐藏 AI 答案并显示占位
        preliminary_formats = detect_authoritative_requirement(
            assignment, list(assignment.questions), material, profile
        ).get("formats", [])
        _update(required_formats=list(preliminary_formats or []))
        docx_path: str | None = None
        source_docx_path: str | None = None

        # 有 docx 附件时，交给 AI 判断类型并输出统一填写协议
        if template_path:
            update_progress(stage="AI思考", message="AI 正在分析文档结构并生成内容…", percent=20)
            from app.services.docx_report import experiment_task_brief, get_experiment_tasks

            task_brief = ""
            expected_tasks = 0
            try:
                expected_tasks = len(get_experiment_tasks(template_path))
                task_brief = experiment_task_brief(template_path)
            except Exception as exc:  # noqa: BLE001
                logger.warning("解析实验模板任务清单失败：{}", exc)
            fill_material = material + ("\n\n" + task_brief if task_brief else "")
            dns_notes = _ping_dns_notes(fill_material)
            if dns_notes:
                fill_material += "\n\n" + dns_notes
            arith_notes = _arithmetic_notes(
                fill_material, str(profile.get("student_id") or settings.student_id)
            )
            if arith_notes:
                fill_material += "\n\n" + arith_notes
            env_notes = _environment_notes(fill_material)
            if env_notes:
                fill_material += "\n\n" + env_notes
            with usage_scope(
                uid, "docx", task_id=task_id, assignment_id=assignment.assignment_id
            ):
                result = await provider.fill_docx(context, fill_material)
            if (
                result.get("kind") == "experiment"
                and expected_tasks
                and len(result.get("steps") or []) != expected_tasks
                and provider.name != "mock"
            ):
                got_steps = len(result.get("steps") or [])
                logger.warning(
                    "实验步骤数不匹配：模板任务 {} 条，AI 输出 {} 条，按一问一图纠正重试",
                    expected_tasks,
                    got_steps,
                )
                update_progress(
                    stage="AI思考",
                    message=f"模板共 {expected_tasks} 个任务，正在按「一问一图」重新对齐步骤…",
                    percent=25,
                )
                correction = (
                    f"\n\n【输出校验失败】模板实验过程任务清单共 {expected_tasks} 个任务，必须一问一图输出恰好 {expected_tasks} 条 steps；"
                    f"上次输出 {got_steps} 条。请严格按任务清单顺序重新输出：一个任务恰好一条 step + 一张截图，"
                    "不得把一个任务拆成多条（例如把 bash 运行和 ./ 执行拆成两条）、不得合并、不得遗漏任何任务，"
                    "包括包含【模板内嵌图片：代码/示例】的任务。"
                )
                with usage_scope(
                    uid, "docx", task_id=task_id, assignment_id=assignment.assignment_id
                ):
                    result = await provider.fill_docx(context, fill_material + correction)
            _apply_placeholders_to_fill_result(result, profile)
            kind = result.get("kind", "text")
            if kind == "experiment":
                # 实验报告：渲染步骤截图 → 生成 docx
                answered, docx_path = await _build_experiment_docx(
                    assignment, session_id, task_id, template_path, result, update_progress,
                    profile=profile, uid=uid,
                )
                source_docx_path = template_path
            elif kind == "qa":
                # 问答型：填「答：」段落 → 生成 docx
                answered, docx_path = await _build_qa_docx(
                    assignment, template_path, result, update_progress,
                    profile=profile, uid=uid,
                )
                source_docx_path = template_path
            else:
                # text：普通逐题作答（不生成 docx）
                answered = []
                answers = result.get("answers", [])
                assignment.questions = [
                    Question(
                        index=1,
                        qtype="short",
                        title="请根据附件完成本作业",
                    )
                ]
                total = 1
                _update(total_questions=total)
                q = assignment.questions[0]
                q.answer = answers[0] if answers else ""
                answered.append(q)
            update_progress(stage="作答完成", message="AI 作答完成，正在处理提交文件…", percent=90)
            _update(
                answers=[q.model_dump() for q in answered],
                total_questions=len(answered),
            )
        else:
            # 普通文件型 / 在线答题：逐题作答
            if attachment_material:
                req_parts: list[str] = []
                seen_req: set[str] = set()
                for q in assignment.questions:
                    t = q.title.strip()
                    if t and t not in seen_req:
                        seen_req.add(t)
                        req_parts.append(t)
                req_text = "；".join(req_parts) or "完成本作业"
                assignment.questions = [
                    Question(
                        index=1,
                        qtype="short",
                        title=f"请根据附件内容完成本作业。提交要求：{req_text}",
                    )
                ]
                total = 1
                _update(total_questions=total)

            answered: list[Question] = []
            if resume:
                existing_task = scoped_tasks.load(task_id) or {}
                saved_answers = existing_task.get("answers") or []
                for idx, raw in enumerate(saved_answers[: len(assignment.questions)]):
                    try:
                        saved_q = Question(**raw)
                    except Exception:  # noqa: BLE001
                        break
                    expected = assignment.questions[idx]
                    if (
                        saved_q.index != expected.index
                        or saved_q.title.strip() != expected.title.strip()
                    ):
                        break
                    answered.append(saved_q)
                if answered:
                    logger.info(
                        "任务 {} 从已保存进度恢复：已完成 {}/{} 题",
                        task_id,
                        len(answered),
                        total,
                    )
                    update_progress(
                        stage="恢复任务",
                        message=f"服务重启后继续作答：已完成 {len(answered)}/{total} 题，继续生成剩余题目…",
                        percent=20 + int(70 * len(answered) / max(total, 1)),
                        current=len(answered) or 1,
                        total=total,
                        thinking="",
                        answer_preview="",
                        reason_preview="",
                        thinking_question=0,
                        review_hold=False,
                    )
            for q in assignment.questions[len(answered):]:
                question_no = len(answered) + 1
                base_percent = 20 + int(70 * len(answered) / max(total, 1))
                update_progress(
                    stage="AI思考",
                    message=f"AI 正在作答第 {question_no}/{total} 题…",
                    percent=base_percent,
                    current=question_no,
                    total=total,
                    thinking="",
                    answer_preview="",
                    reason_preview="",
                    thinking_question=question_no,
                    review_hold=False,
                )
                last_flush = {"at": 0.0}
                stream_state = {"thinking": "", "answer_preview": "", "reason_preview": ""}

                def _on_answer_update(
                    thinking: str,
                    answer_preview: str,
                    reason_preview: str,
                ) -> None:
                    stream_state["thinking"] = thinking or ""
                    stream_state["answer_preview"] = answer_preview or ""
                    stream_state["reason_preview"] = reason_preview or ""
                    now = time.monotonic()
                    if now - last_flush["at"] < 0.18:
                        return
                    last_flush["at"] = now
                    update_progress(
                        stage="AI思考",
                        message=f"AI 正在作答第 {question_no}/{total} 题…",
                        percent=base_percent,
                        current=question_no,
                        total=total,
                        thinking=thinking,
                        answer_preview=answer_preview,
                        reason_preview=reason_preview,
                        thinking_question=question_no,
                    )

                answer_text, confidence, reason_text = await provider.answer_detailed(
                    q, context, material, _on_answer_update
                )
                answer_text = apply_student_placeholders(answer_text, profile)
                q.answer = answer_text
                q.confidence = confidence
                final_reason = apply_student_placeholders(str(reason_text or ""), profile)
                q.reason = final_reason
                # 本题完成后先完整落盘最终思考内容/解析，并停留一会儿，再进入下一题
                final_thinking = str(stream_state.get("thinking") or "").strip()
                if not final_thinking:
                    final_thinking = str(
                        stream_state.get("reason_preview") or final_reason or "已完成本题的思考与作答。"
                    ).strip()
                q.thinking = final_thinking
                answered.append(q)
                # 逐题实时写回（含完整思考过程与解答原因），供前端轮询/完成后持续展示
                _update(answers=[x.model_dump() for x in answered])
                pause_seconds = max(
                    0.0, float(getattr(settings, "question_review_pause_seconds", 2.0) or 0.0)
                )
                update_progress(
                    stage="AI思考",
                    message=(
                        f"第 {question_no}/{total} 题解析已生成，稍候进入下一题…"
                        if pause_seconds > 0
                        else f"第 {question_no}/{total} 题已完成"
                    ),
                    percent=min(89, base_percent + int(70 / max(total, 1))),
                    current=question_no,
                    total=total,
                    thinking=final_thinking,
                    answer_preview=answer_text,
                    reason_preview=final_reason,
                    thinking_question=question_no,
                    review_hold=True,
                )
                if pause_seconds > 0:
                    await asyncio.sleep(pause_seconds)

            update_progress(
                stage="作答完成",
                message="AI 作答完成，正在处理提交文件…",
                percent=90,
                thinking="",
                answer_preview="",
                reason_preview="",
                thinking_question=0,
                current=total,
                total=total,
                review_hold=False,
            )
            _update(
                answers=[q.model_dump() for q in answered],
                total_questions=len(answered),
            )

        # 理解自然语言中的提交形式要求，并通过 AI 工具生成对应格式/命名的真实文件
        update_progress(
            stage="提交形式",
            message="AI 正在理解提交要求，并在需要时调用工具生成文件…",
            percent=93,
        )
        with usage_scope(
            uid, "submission_files", task_id=task_id, assignment_id=assignment.assignment_id
        ):
            submission = await prepare_submission_files(
                provider=provider,
                assignment=assignment,
                questions=answered,
                task_id=task_id,
                material=material,
                source_docx_path=docx_path or "",
                templates=uploaded_templates,
                uid=uid,
                profile=profile,
            )
        submission_files: list[dict[str, Any]] = list(submission.get("files", []))
        if docx_path:
            # 实验报告/模板填写型 docx：最终交付文件必须是带截图的完整报告，而不是重新生成的空模板
            submission_files = _ensure_generated_report_in_submission_files(
                docx_path, submission_files
            )
        submission_requirement: str = str(submission.get("requirement") or "")
        final_required_formats: list[str] = list(
            submission.get("required_formats") or preliminary_formats or []
        )

        # 作业本身提供了文档模板时，即使没有额外格式关键词，也应把填好的 Word 文档作为提交文件
        if not submission_files and docx_path and Path(docx_path).exists():
            p = Path(docx_path)
            submission_files.append(
                {
                    "format": "docx",
                    "filename": p.name,
                    "path": str(p),
                    "size": p.stat().st_size,
                    "mime": MIME_TYPES["docx"],
                    "title": assignment.title,
                    "source": "generated_docx",
                    "tool_call_id": "",
                    "created_at": datetime.now().isoformat(),
                }
            )
            submission_requirement = "作业提供了文档模板，已生成填写后的 Word 文档作为提交文件。"

        if not final_required_formats and submission_files:
            final_required_formats = [
                str(f.get("format", "")) for f in submission_files if f.get("format")
            ]
        _update(required_formats=final_required_formats)

        update_progress(stage="完成", message="AI 代做与提交文件生成完成", percent=100)

        elapsed = time.perf_counter() - started

        effective_auto_submit = bool(auto_submit)

        # 生成报告（与目标作业一一对应）
        report = generate_report(
            assignment,
            answered,
            task_id=task_id,
            provider=provider.name,
            model=settings.ai_model if provider.name != "mock" else "mock",
            elapsed=elapsed,
            auto_submit=effective_auto_submit,
        )
        if docx_path:
            report["docx_path"] = docx_path
        if source_docx_path:
            report["source_docx_path"] = source_docx_path
        report["submission_requirement"] = submission_requirement
        report["submission_files"] = submission_files
        report["summary"]["submission_formats"] = [f.get("format", "") for f in submission_files]
        report["summary"]["required_formats"] = final_required_formats
        if submission_files:
            report["markdown"] += (
                "\n\n## 提交文件（AI 依据提交形式要求生成）\n\n"
                + "\n".join(
                    f"- {f.get('format', '').upper()}：{f.get('filename', '')}（{f.get('size', 0)} 字节）"
                    for f in submission_files
                )
                + ("\n- 提交要求理解：" + submission_requirement if submission_requirement else "")
            )
        scoped_reports.save(task_id, report)
        _update(
            answers=[q.model_dump() for q in answered],
            report_id=task_id,
            total_questions=len(answered),
            status=TaskStatus.SUBMITTING.value if effective_auto_submit else TaskStatus.DONE.value,
            required_formats=final_required_formats,
            submission_requirement=submission_requirement,
            submission_files=submission_files,
            auto_submit=effective_auto_submit,
        )

        # 自动提交：AI 完成后直接提交，无需审核
        if effective_auto_submit:
            try:
                result = await _do_submit(
                    session_id,
                    assignment,
                    answered,
                    submission_files=submission_files,
                )
                if result.get("ok"):
                    _update(status=TaskStatus.SUBMITTED.value)
                    try:
                        a_store = assignments_store.for_user(uid)
                        a_data = a_store.load(assignment.assignment_id) or {}
                        if isinstance(a_data, dict) and a_data and not any(
                            word in str(a_data.get("status") or "")
                            for word in ("已完成", "已批阅", "已批改")
                        ):
                            a_data["status"] = "待批阅"
                            a_store.save(assignment.assignment_id, a_data)
                    except Exception:  # noqa: BLE001
                        pass
                    logger.info("任务 {} 已自动提交", task_id)
                else:
                    _update(status=TaskStatus.DONE.value, error=result.get("message", "提交失败，请人工处理"))
            except Exception as exc:  # noqa: BLE001
                logger.warning("任务 {} 自动提交异常：{}", task_id, exc)
                _update(status=TaskStatus.DONE.value, error=f"自动提交异常：{exc}")

    except Exception as exc:  # noqa: BLE001
        logger.exception("任务 {} 执行失败", task_id)
        _update(status=TaskStatus.FAILED.value, error=str(exc))


def start_task(
    assignment: Assignment,
    session_id: str,
    auto_submit: bool,
    task_id: str,
    *,
    uid: str = "legacy",
) -> None:
    """登记任务并启动后台协程。

    把抓取到的题目与附件快照一并存入任务数据，供「驳回重做」时恢复完整作业，
    避免从 assignments_store 缓存读取（缓存不含题目/附件）导致重做无题可答。
    """
    now = datetime.now().isoformat()
    session_data = session_manager.get(session_id) or {}
    uid = normalize_owner_uid(uid)
    profile = load_student_profile(
        uid,
        default_name=str(session_data.get("nickname") or ""),
        default_uid=str(session_data.get("uid") or ""),
        default_school=str(session_data.get("school") or ""),
    )
    initial_formats = detect_authoritative_requirement(
        assignment,
        list(assignment.questions),
        "",
        profile,
    ).get("formats", [])
    tasks_store.for_user(uid).save(
        task_id,
        {
            "task_id": task_id,
            "assignment_id": assignment.assignment_id,
            "assignment_title": assignment.title,
            "course_name": assignment.course_name,
            "status": TaskStatus.PENDING.value,
            "auto_submit": auto_submit,
            "total_questions": len(assignment.questions),
            "answers": [],
            "report_id": None,
            "error": None,
            "submission_requirement": "",
            "submission_files": [],
            "required_formats": list(initial_formats or []),
            "completion_ack": None,
            "assignment_questions": [q.model_dump() for q in assignment.questions],
            "assignment_attachments": [a.model_dump() for a in assignment.attachments],
            "created_at": now,
            "updated_at": now,
        },
    )
    asyncio.create_task(run_assignment_task(task_id, assignment, session_id, auto_submit))


def _mark_task_interrupted(uid: str, task_id: str, data: dict[str, Any], message: str) -> None:
    now = datetime.now().isoformat()
    progress = dict(data.get("progress") or {})
    progress.update(stage="任务中断", message=message, review_hold=False)
    data.update(
        status=TaskStatus.FAILED.value,
        error=message,
        updated_at=now,
        progress=progress,
    )
    tasks_store.for_user(uid).save(task_id, data)


async def resume_interrupted_tasks() -> int:
    """服务启动时恢复上次进程遗留的 pending/running/submitting 任务。

    - 普通逐题作答任务：保留已保存的 answers，只继续生成剩余题目，再生成报告/提交文件；
    - 若题目快照缺失或当前进程没有该账号的已确认会话，则标记 failed 并给出明确提示，避免永久卡在「代做中」。
    """
    resumed = 0
    try:
        raw_keys = list(tasks_store.keys())
    except Exception as exc:  # noqa: BLE001
        logger.warning("扫描中断任务失败：{}", exc)
        return 0
    for full_key in raw_keys:
        if "__" in full_key:
            uid_raw, task_id = full_key.split("__", 1)
        else:
            uid_raw, task_id = "legacy", full_key
        uid = normalize_owner_uid(uid_raw)
        data = tasks_store.load(full_key) or {}
        if data.get("status") not in {
            TaskStatus.PENDING.value,
            TaskStatus.RUNNING.value,
            TaskStatus.SUBMITTING.value,
        }:
            continue
        assignment_id = str(data.get("assignment_id") or "")
        cached = assignments_store.for_user(uid).load(assignment_id) or {}
        question_raws = data.get("assignment_questions") or cached.get("questions") or []
        attachment_raws = data.get("assignment_attachments") or cached.get("attachments") or []
        try:
            assignment = Assignment(
                assignment_id=assignment_id,
                course_id=str(cached.get("course_id") or ""),
                course_name=str(data.get("course_name") or cached.get("course_name") or ""),
                title=str(data.get("assignment_title") or cached.get("title") or "未命名作业"),
                status=str(cached.get("status") or "未提交"),
                deadline=cached.get("deadline"),
                created_at=str(cached.get("created_at") or ""),
                url=str(cached.get("url") or ""),
                questions=[Question(**q) for q in question_raws if isinstance(q, dict)],
                attachments=[WorkAttachment(**a) for a in attachment_raws if isinstance(a, dict)],
            )
        except Exception as exc:  # noqa: BLE001
            _mark_task_interrupted(uid, task_id, data, f"服务重启导致任务中断：{exc}，请重试")
            continue
        if not assignment.questions:
            _mark_task_interrupted(
                uid, task_id, data, "服务重启导致任务中断，未找到题目快照，请重试"
            )
            continue
        session_id: str | None = None
        try:
            session_keys = list(session_manager.store.keys())
        except Exception:  # noqa: BLE001
            session_keys = []
        for sid in session_keys:
            sess = session_manager.get(sid) or {}
            if not sess.get("confirmed"):
                continue
            if normalize_owner_uid(sess.get("uid") or "") == uid:
                session_id = sid
                break
        if not session_id:
            _mark_task_interrupted(
                uid, task_id, data, "服务重启导致任务中断，请重新登录后点击重试"
            )
            continue
        progress = dict(data.get("progress") or {})
        progress.update(
            stage="恢复任务",
            message="服务重启，正在恢复上次中断的作答任务…",
            review_hold=False,
        )
        data.update(
            status=TaskStatus.PENDING.value,
            error=None,
            updated_at=datetime.now().isoformat(),
            progress=progress,
        )
        tasks_store.for_user(uid).save(task_id, data)
        try:
            asyncio.create_task(
                run_assignment_task(
                    task_id,
                    assignment,
                    session_id,
                    bool(data.get("auto_submit")),
                    resume=True,
                )
            )
            resumed += 1
            logger.info("已安排恢复中断任务：task_id={} uid={}", task_id, uid)
        except Exception as exc:  # noqa: BLE001
            _mark_task_interrupted(uid, task_id, data, f"服务重启导致任务中断：{exc}，请重试")
    return resumed
