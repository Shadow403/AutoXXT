"""学习通（超星）客户端。

封装登录（二维码 / 账号密码）、课程列表、作业列表、作业提交等能力，
并提供一个接口完全一致的 ``MockChaoxingClient`` 用于本地开发联调。

接口端点参考开源项目与公开分析（2026-10 核对）：

二维码登录：
    1. GET  https://passport2.chaoxing.com/login?fid=-1&newversion=true&refer=https://i.chaoxing.com
           解析页面中的 uuid / enc
    2. GET  https://passport2.chaoxing.com/createqr?uuid={uuid}&fid=-1
           返回二维码图片
    3. POST https://passport2.chaoxing.com/getauthstatus
           form: enc={enc}&uuid={uuid}
           返回扫码状态（未登录 / 已扫码待确认 / 已确认）

账号密码登录：
    POST https://passport2.chaoxing.com/fanyalogin
         form: fid=-1&uname={uname}&password={AES加密}&...

课程列表：
    GET https://mooc1-api.chaoxing.com/mycourse/backclazzdata?view=json&rss=1

作业列表：
    GET https://mooc1.chaoxing.com/mooc2/work/list?courseId=&classId=&cpi=&ut=s&stuenc=&enc=

说明：学习通接口存在版本差异，部分字段（enc/stuenc/cpi）需从页面或抓包获取，
不同学校/班级可能不同。代码已按模块拆分，便于按需调整。
"""
from __future__ import annotations

import asyncio
import base64
import re
import time
import uuid as uuidlib
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from app.core.settings import get_settings
from app.services.outbound_throttle import ThrottledTransport, chaoxing_throttle
from app.models.schemas import (
    Assignment,
    Course,
    Notice,
    NoticeAttachment,
    NoticeKind,
    Question,
    QrLoginResponse,
    QrStatus,
    WorkAttachment,
)
from app.services.notice_processor import parse_notice_item
from app.services.chaoxing_work import (
    build_attachment_iframe_html,
    build_form_data,
    build_submit_url,
    describe_unavailable_work_page,
    parse_work_window,
    parse_work_page,
)
from app.utils.logger import logger

PASSPORT_BASE = "https://passport2.chaoxing.com"
MOOC1_API = "https://mooc1-api.chaoxing.com"
MOOC1 = "https://mooc1.chaoxing.com"

# 登录 AES-CBC 密钥（逆向自 login.js，key == iv，16 字节）
_AES_KEY = b"u2oh6Vu^HWe4_AES"

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def encrypt_password(password: str) -> str:
    """学习通账号密码登录所需的 AES-CBC 加密（PKCS7，Base64）。

    账号与密码均使用同一算法加密（key == iv == ``u2oh6Vu^HWe4_AES``）。
    """
    cipher = AES.new(_AES_KEY, AES.MODE_CBC, iv=_AES_KEY)
    encrypted = cipher.encrypt(pad(password.encode("utf-8"), AES.block_size))
    return base64.b64encode(encrypted).decode("utf-8")


def export_cookies(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """导出 Cookie 列表，便于持久化到会话存储。"""
    out: list[dict[str, Any]] = []
    for cookie in client.cookies.jar:
        out.append(
            {
                "name": cookie.name,
                "value": cookie.value,
                "domain": cookie.domain,
                "path": cookie.path or "/",
            }
        )
    return out


def import_cookies(client: httpx.AsyncClient, cookies: list[dict[str, Any]]) -> None:
    """将持久化的 Cookie 恢复到客户端。"""
    for c in cookies:
        try:
            client.cookies.set(
                c["name"],
                c["value"],
                domain=c.get("domain"),
                path=c.get("path") or "/",
            )
        except Exception:  # noqa: BLE001 - 忽略无法恢复的单条 cookie
            continue


class ChaoxingClientBase(ABC):
    """学习通客户端抽象接口。"""

    @abstractmethod
    async def create_qr(self, session_id: str) -> QrLoginResponse: ...

    @abstractmethod
    async def poll_qr(self, uuid: str, enc: str) -> dict[str, Any]: ...

    @abstractmethod
    async def login_password(self, username: str, password: str) -> dict[str, Any]: ...

    @abstractmethod
    async def get_profile(self) -> dict[str, Any]: ...

    @abstractmethod
    async def list_courses(self) -> list[Course]: ...

    @abstractmethod
    async def list_assignments(self, course: Course | None = None) -> list[Assignment]: ...

    @abstractmethod
    async def list_notices(self) -> list[Notice]: ...

    @abstractmethod
    async def get_work_detail(self, url: str) -> dict[str, Any]: ...

    @abstractmethod
    async def download_attachment(self, objectid: str) -> dict[str, Any]: ...

    @abstractmethod
    async def submit_assignment(
        self,
        assignment: Assignment,
        answers: dict[int, str],
        submission_files: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]: ...


def extract_avatar_url(html: str, uid: str = "") -> str:
    """从学习通个人主页 HTML 中提取头像地址；找不到时回退到按 UID 拼接头像 URL。"""
    for match in re.finditer(r"<img\b[^>]*>", html or "", re.IGNORECASE | re.DOTALL):
        tag = match.group(0)
        src_m = re.search(r'src=["\']([^"\']+)["\']', tag, re.IGNORECASE)
        if not src_m:
            continue
        cls_m = re.search(r'class=["\']([^"\']*)["\']', tag, re.IGNORECASE)
        cls = cls_m.group(1) if cls_m else ""
        if re.search(r"(icon-head|head-img|avatar|head)", cls, re.IGNORECASE):
            url = src_m.group(1).strip()
            if url.startswith("//"):
                url = "https:" + url
            if url:
                return url
    m = re.search(r'(?:https?:)?//photo\.chaoxing\.com/p/[^"\'\s<>]+', html or "", re.IGNORECASE)
    if m:
        url = m.group(0)
        return "https:" + url if url.startswith("//") else url
    if uid:
        return f"https://photo.chaoxing.com/p/{uid}_100"
    return ""


class ChaoxingClient(ChaoxingClientBase):
    """真实学习通客户端（基于 httpx）。"""

    def __init__(self, throttle_key: str = "anonymous") -> None:
        settings = get_settings()
        transport = ThrottledTransport(
            httpx.AsyncHTTPTransport(retries=1),
            chaoxing_throttle,
            throttle_key,
            max_retries=settings.chaoxing_retry_max_attempts,
        )
        self._client = httpx.AsyncClient(
            transport=transport,
            headers={
                "User-Agent": _UA,
                "Referer": "https://i.chaoxing.com",
            },
            timeout=30.0,
            follow_redirects=True,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _warmup_session(self) -> None:
        """登录后访问主页，触发 SSO 会话 Cookie 建立（mooc1/notice 等子域）。"""
        try:
            await self._client.get(
                "https://i.chaoxing.com/base",
                params={"ws": "1", "t": str(int(time.time() * 1000))},
            )
        except Exception:  # noqa: BLE001
            logger.warning("会话预热（i.chaoxing.com/base）失败")

    # ---- 登录 ----

    async def create_qr(self, session_id: str) -> QrLoginResponse:
        login_page = f"{PASSPORT_BASE}/login?fid=-1&newversion=true&refer=https://i.chaoxing.com"
        resp = await self._client.get(login_page)
        html = resp.text

        uuid = self._extract_input(html, "uuid")
        enc = self._extract_input(html, "enc")

        # 获取二维码图片
        qr_resp = await self._client.get(
            f"{PASSPORT_BASE}/createqr", params={"uuid": uuid, "fid": "-1"}
        )
        if qr_resp.headers.get("content-type", "").startswith("image"):
            qr_bytes = qr_resp.content
            # 按魔数判定真实图片类型（服务端 content-type 可能标错为 image/jpeg）
            mime = "image/png" if qr_bytes[:8] == b"\x89PNG\r\n\x1a\n" else qr_resp.headers.get("content-type", "image/png")
        else:
            # 部分版本返回 JSON，其中 img 为图片地址
            try:
                data = qr_resp.json()
                img_url = data.get("img", "")
                if img_url.startswith("/"):
                    img_url = f"{PASSPORT_BASE}{img_url}"
                img = await self._client.get(img_url)
                qr_bytes = img.content
                mime = img.headers.get("content-type", "image/png")
            except Exception:
                qr_bytes = qr_resp.content
                mime = "image/png"

        qr_b64 = base64.b64encode(qr_bytes).decode("utf-8")
        return QrLoginResponse(
            session_id=session_id,
            uuid=uuid,
            enc=enc,
            qr_image=f"data:{mime};base64,{qr_b64}",
        )

    async def poll_qr(self, uuid: str, enc: str) -> dict[str, Any]:
        resp = await self._client.post(
            f"{PASSPORT_BASE}/getauthstatus",
            data={"enc": enc, "uuid": uuid},
        )
        text = resp.text

        # 解析 JSON（实测返回格式：未登录 {"mes":"未登录","type":"3","status":false}；
        # 已扫码待确认 status=false 且带 uid/nickname；已确认 status=true）
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            data = None

        if isinstance(data, dict):
            if data.get("status") is True:
                await self._warmup_session()
                profile = await self.get_profile()
                return {
                    "status": QrStatus.CONFIRMED,
                    "uid": profile.get("uid") or str(data.get("uid", "")),
                    "nickname": profile.get("nickname") or data.get("nickname", ""),
                    "cookies": export_cookies(self._client),
                }
            # status=False：根据是否有 uid/nickname 区分「已扫码待确认」与「未登录」
            if data.get("uid") or data.get("nickname"):
                return {
                    "status": QrStatus.SCANNED,
                    "uid": str(data.get("uid", "")),
                    "nickname": data.get("nickname", ""),
                }

        # 文本/兜底判断（旧版接口返回 HTML/文本）
        if "未登录" in text or "参数为空" in text:
            return {"status": QrStatus.WAITING}
        if "已扫描" in text or "确认登录" in text or "扫码" in text:
            return {"status": QrStatus.SCANNED}

        return {"status": QrStatus.WAITING}

    async def login_password(self, username: str, password: str) -> dict[str, Any]:
        resp = await self._client.post(
            f"{PASSPORT_BASE}/fanyalogin",
            data={
                "fid": "-1",
                "uname": encrypt_password(username),
                "password": encrypt_password(password),
                "refer": "https://i.chaoxing.com",
                "t": "true",
                "forbidotherlogin": "0",
                "validate": "",
                "doubleFactorLogin": "0",
                "independentId": "0",
            },
        )
        if resp.status_code >= 400 or "登录失败" in resp.text or not self._client.cookies.get("UID"):
            # 尝试 JSON 判断
            try:
                j = resp.json()
                if not j.get("result", j.get("status")):
                    return {"ok": False, "message": j.get("msg", "登录失败")}
            except Exception:  # noqa: BLE001
                return {"ok": False, "message": "登录失败，请检查账号密码"}
        await self._warmup_session()
        profile = await self.get_profile()
        return {"ok": True, "profile": profile, "cookies": export_cookies(self._client)}

    async def get_profile(self) -> dict[str, Any]:
        uid = self._client.cookies.get("UID") or self._client.cookies.get("_uid") or ""
        # 注意：uf cookie 是加密 token 不是昵称，不能直接拿来显示。
        # 真实姓名从个人主页解析（aria-label="账号:X" / name="uname" 等）。
        nickname = ""
        school = ""
        avatar = ""
        try:
            resp = await self._client.get("https://i.chaoxing.com/base")
            html = resp.text
            for pat in (
                r'aria-label=["\']账号[:：]\s*([^"\']+)["\']',
                r'name=["\']uname["\'][^>]*value=["\']([^"\']*)["\']',
                r'class=["\']uname["\'][^>]*>([^<]*)<',
            ):
                m = re.search(pat, html)
                if m and m.group(1).strip():
                    nickname = m.group(1).strip()
                    break
            # 学校名在 <h3 id="siteName" title="示例大学">示例大学</h3>
            sm = re.search(
                r'<h3[^>]*id=["\']siteName["\'][^>]*title=["\']([^"\']+)["\']',
                html,
            )
            if not sm:
                sm = re.search(
                    r'<h3[^>]*id=["\']siteName["\'][^>]*>([^<]+)</h3>',
                    html,
                )
            if sm:
                school = sm.group(1).strip()
            avatar = extract_avatar_url(html, uid)
        except Exception:  # noqa: BLE001
            pass
        if not avatar and uid:
            avatar = f"https://photo.chaoxing.com/p/{uid}_100"
        return {
            "uid": uid,
            "nickname": nickname or "学习通用户",
            "school": school,
            "avatar": avatar,
        }

    # ---- 业务 ----

    async def list_courses(self) -> list[Course]:
        resp = await self._client.get(
            f"{MOOC1_API}/mycourse/backclazzdata", params={"view": "json", "rss": "1"}
        )
        courses: list[Course] = []
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            data = {}
        channels = data.get("channelList") or []
        for ch in channels:
            content = ch.get("content", {})
            courses.append(
                Course(
                    course_id=str(content.get("course", {}).get("data", [{}])[0].get("id", ""))
                    if content.get("course", {}).get("data")
                    else str(content.get("key", "")),
                    name=str(
                        (content.get("course", {}).get("data", [{}])[0].get("name", ""))
                        if content.get("course", {}).get("data")
                        else content.get("coursename", "")
                    ),
                    teacher=content.get("teacherfactor", ""),
                    class_id=str(content.get("id", "")),
                )
            )
        return courses

    async def list_assignments(self, course: Course | None = None) -> list[Assignment]:
        # 「我的作业」页按 pageNum 分页（每页约 20 条），必须遍历所有页才能拿到完整作业列表；
        # data URL 已带 enc，无需再解 work/list 的加密参数。
        url = "https://mooc1-api.chaoxing.com/mooc-ans/mooc2/work/all-task"
        assignments: list[Assignment] = []
        seen: set[str] = set()
        total_pages: int | None = None
        for page in range(1, 51):  # 防止异常分页导致死循环
            resp = await self._client.get(url, params={"pageNum": page})
            html = resp.text
            if page == 1:
                match = re.search(r"pageNum\s*:\s*(\d+)", html)
                if match:
                    total_pages = max(1, int(match.group(1)))
            items = self._parse_all_task(html)
            if not items:
                break
            added = 0
            for a in items:
                key = str(a.assignment_id or "").strip()
                if not key:
                    continue
                if key in seen:
                    continue
                seen.add(key)
                assignments.append(a)
                added += 1
            if total_pages is not None and page >= total_pages:
                break
            if page > 1 and added == 0:
                # 服务端忽略 pageNum / 重复返回上一页时停止
                break
        if course is not None:
            assignments = [a for a in assignments if a.course_id == course.course_id]
        return assignments

    async def resolve_missing_deadlines(
        self,
        assignments: list[Assignment],
        known_deadlines: dict[str, str] | None = None,
    ) -> None:
        """为缺少截止时间的未提交/待重做作业，从作业详情页的「作答时间」补全截止时间。

        学习通 all-task 列表只对仍有剩余时间的作业显示截止倒计时；已截止的作业
        不显示时间，必须读取详情页/预览页的「作答时间」才能判断是否已被截止。
        """
        known = known_deadlines or {}
        targets = [
            a for a in assignments
            if not str(a.deadline or "").strip()
            and a.status in {"未提交", "待重做"}
            and str(a.url or "").startswith("http")
        ]
        # 先复用历史已解析的截止时间，避免每次刷新都重复请求几十个作业详情页
        unresolved: list[Assignment] = []
        for assignment in targets:
            cached_deadline = str(known.get(str(assignment.assignment_id)) or "").strip()
            if cached_deadline:
                assignment.deadline = cached_deadline
            else:
                unresolved.append(assignment)
        targets = unresolved
        if not targets:
            return
        semaphore = asyncio.Semaphore(max(2, int(get_settings().chaoxing_max_concurrency)))

        async def fill(assignment: Assignment) -> None:
            async with semaphore:
                try:
                    resp = await self._client.get(assignment.url)
                    window = parse_work_window(resp.text)
                    if window.get("end"):
                        assignment.deadline = window["end"]
                except Exception:  # noqa: BLE001
                    return

        await asyncio.gather(*(fill(a) for a in targets))

    async def get_work_grade(self, assignment: Assignment) -> dict[str, Any]:
        """读取已提交作业的学习通查看详情页，解析成绩、逐题批阅与审批进度。"""
        from app.services.chaoxing_grade import parse_work_grade_page

        resp = await self._client.get(assignment.url)
        resp.raise_for_status()
        return parse_work_grade_page(
            resp.text, str(resp.url), status_hint=assignment.status
        )

    @staticmethod
    def _parse_all_task(html: str) -> list[Assignment]:
        """解析「我的作业」页 HTML，抽取作业条目。

        每个条目形如：
        <li onclick="goTask(this);" data=".../work/task?courseId=&classId=&cpi=&workId=&answerId=&enc=">
            <p class="overHidden2 fl">标题</p>
            <span class="stuStatus ...">状态</span>
            <span class="courseName">《课程名》</span>
            <div class="time ...">剩余XX</div>
        </li>
        """
        assignments: list[Assignment] = []
        for m in re.finditer(r'<li[^>]*data="([^"]+)"[^>]*>(.*?)</li>', html, re.S):
            url, seg = m.group(1), m.group(2)
            query = parse_qs(urlsplit(url).query)
            work_id = (query.get("workId") or [""])[0].strip()
            # 新账号里的「实训项目/小组作业」等 mobilelearn 活动链接没有 workId，
            # 不是标准 work/task 作业；跳过，避免用空 assignment_id 写库触发 500。
            if not work_id:
                logger.debug("跳过无 workId 的非标准作业条目：{}", url[:200])
                continue
            qs = {k: (v[0] if v else "") for k, v in query.items()}
            title = ChaoxingClient._re_group(seg, r'<p class="overHidden2[^"]*">([^<]*)</p>')
            status = ChaoxingClient._re_group(seg, r'<span class="stuStatus[^"]*">([^<]*)</span>')
            course_name = ChaoxingClient._re_group(
                seg, r'<span class="courseName">[^<]*《([^》]*)》'
            )
            remaining = ChaoxingClient._re_group(seg, r'剩余([^<]*)')
            assignments.append(
                Assignment(
                    assignment_id=work_id,
                    course_id=qs.get("courseId", ""),
                    course_name=course_name,
                    title=title,
                    status=status or "未提交",
                    deadline=ChaoxingClient._parse_deadline(remaining),
                    url=url,
                )
            )
        return assignments

    @staticmethod
    def _parse_deadline(remaining: str) -> str:
        """把「480小时38分钟」等剩余时长换算为实际到期时间。

        学习通作业列表只给剩余时长，用 当前时间 + 剩余时长 反推到期时间。
        无剩余信息（已结束等）时返回空串。
        """
        if not remaining:
            return ""
        days = hours = minutes = 0
        m = re.search(r"(\d+)\s*天", remaining)
        if m:
            days = int(m.group(1))
        m = re.search(r"(\d+)\s*小时", remaining)
        if m:
            hours = int(m.group(1))
        m = re.search(r"(\d+)\s*分钟", remaining)
        if m:
            minutes = int(m.group(1))
        if not (days or hours or minutes):
            return ""
        from datetime import datetime, timedelta

        deadline = datetime.now() + timedelta(days=days, hours=hours, minutes=minutes)
        return deadline.strftime("%Y-%m-%d %H:%M")

    @staticmethod
    def _re_group(text: str, pattern: str) -> str:
        m = re.search(pattern, text, re.S)
        return m.group(1).strip() if m else ""

    async def list_notices(self) -> list[Notice]:
        """获取收件箱通知列表（分页游标翻页）。

        接口：POST https://notice.chaoxing.com/pc/notice/getNoticeList
        form: type=2, year=当前年份, lastValue=游标（首次为空，后续用 notices.lastGetId）
        """
        from datetime import datetime

        year = str(datetime.now().year)
        notices: list[Notice] = []
        last_value = ""
        for _ in range(10):  # 最多翻 10 页，防止异常死循环
            resp = await self._client.post(
                "https://notice.chaoxing.com/pc/notice/getNoticeList",
                data={"type": "2", "year": year, "lastValue": last_value},
            )
            try:
                data = resp.json()
            except Exception:  # noqa: BLE001
                logger.warning("收件箱接口返回非 JSON")
                break
            block = data.get("notices", {}) or {}
            items = block.get("list") or []
            for it in items:
                if isinstance(it, dict):
                    notices.append(parse_notice_item(it))
            last_page = bool(block.get("lastPage"))
            last_value = str(block.get("lastGetId", "") or "")
            if last_page or not items:
                break
        return notices

    async def get_work_detail(self, url: str) -> dict[str, Any]:
        """进入作业详情页（work/task -> dowork），解析题目与附件。"""
        resp = await self._client.get(url)
        return {
            "questions": self._parse_questions(resp.text),
            "attachments": self._parse_attachments(resp.text),
        }

    @staticmethod
    def _parse_attachments(html: str) -> list[WorkAttachment]:
        """解析 dowork 页中的附件 iframe。

        <iframe ... objectid="..." filename="..." filetype="docx" ...>
        """
        attachments: list[WorkAttachment] = []
        seen: set[str] = set()
        for m in re.finditer(
            r'<iframe[^>]*objectid="([^"]+)"[^>]*filename="([^"]*)"[^>]*filetype="([^"]*)"',
            html,
        ):
            oid, name, ftype = m.group(1), m.group(2), m.group(3)
            if not oid or oid in seen:
                continue
            seen.add(oid)
            attachments.append(
                WorkAttachment(name=name or oid, filetype=ftype, objectid=oid)
            )
        return attachments

    async def download_attachment(self, objectid: str) -> dict[str, Any]:
        """下载附件文件内容。

        cldisk 的签名下载地址绑定请求会话，浏览器直接打开会被拦截，
        因此由后端代理下载：先经 ananas 换签名地址，再取文件字节。
        """
        import time as _time

        ts = str(int(_time.time() * 1000))
        resp = await self._client.get(
            f"https://mooc1.chaoxing.com/ananas/status/{objectid}",
            params={"flag": "normal", "_dc": ts},
        )
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            data = {}
        filename = data.get("filename", "") or f"{objectid}.bin"
        url = data.get("download", "")
        if not url:
            return {"filename": filename, "content": b""}
        dl = await self._client.get(url)
        return {"filename": filename, "content": dl.content}

    @staticmethod
    def _clean_text(s: str) -> str:
        s = re.sub(r"<[^>]+>", "", s or "")
        s = re.sub(r"&nbsp;", " ", s)
        return re.sub(r"\s+", " ", s).strip()

    @staticmethod
    def _parse_questions(html: str) -> list[Question]:
        """解析 dowork 页 HTML 中的题目。"""
        qtype_map = {
            "单选题": "single",
            "多选题": "multi",
            "判断题": "judge",
            "填空题": "fill",
            "简答题": "short",
            "论述题": "short",
            "问答题": "short",
            "报告": "short",
        }
        questions: list[Question] = []
        pattern = re.compile(
            r'<div class="[^"]*questionLi[^"]*"[^>]*typeName="([^"]*)"[^>]*data="([^"]*)"[^>]*>'
            r'(.*?)(?=<div class="[^"]*questionLi[^"]*"[^>]*typeName=|$)',
            re.S,
        )
        for m in pattern.finditer(html):
            type_name, seg = m.group(1), m.group(3)
            # 题干
            title = ""
            hm = re.search(r'<h3[^>]*class="[^"]*mark_name[^"]*"[^>]*>(.*?)</h3>', seg, re.S)
            if hm:
                inner = re.sub(r"<span[^>]*>\([^<]*\)</span>", "", hm.group(1), flags=re.S)
                inner = re.sub(r"^\s*\d+\.\s*", "", inner)
                title = ChaoxingClient._clean_text(inner)
            # 选项
            options: list[str] = []
            for om in re.finditer(r'<span[^>]*data="([A-Z])"[^>]*class="[^"]*num_option[^"]*"[^>]*>', seg):
                letter = om.group(1)
                tail = seg[om.end():]
                tm = re.search(r'class="[^"]*answer_p[^"]*"[^>]*>\s*<p>(.*?)</p>', tail, re.S)
                text = ChaoxingClient._clean_text(tm.group(1)) if tm else ""
                options.append(f"{letter}. {text}")
            if not title and not options:
                continue
            questions.append(
                Question(
                    index=len(questions) + 1,
                    qtype=qtype_map.get(type_name, "short"),
                    title=title,
                    options=options,
                )
            )
        return questions

    async def _upload_ueditor_attachment(
        self,
        page_url: str,
        parsed: dict[str, Any],
        file_meta: dict[str, Any],
    ) -> dict[str, Any]:
        """按 UEditor attachmentNew.js 的协议上传附件到学习通。"""
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        upload = parsed.get("upload", {})
        base_url = str(upload.get("url") or "")
        if not base_url:
            raise RuntimeError("未解析到学习通附件上传地址")
        parts = urlsplit(base_url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query.update(
            {
                "source": "1",
                "enc2": str(upload.get("enc") or ""),
                "t": str(upload.get("time") or ""),
                "uid": str(upload.get("uid") or ""),
            }
        )
        upload_url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
        )
        path = Path(str(file_meta.get("path") or ""))
        if not path.exists():
            raise RuntimeError(f"待上传文件不存在：{path}")
        filename = str(file_meta.get("filename") or path.name)
        mime = str(file_meta.get("mime") or "application/octet-stream")
        resp = await self._client.post(
            upload_url,
            files={"upfile": (filename, path.read_bytes(), mime)},
            headers={"Referer": page_url, "Origin": "https://mooc1-api.chaoxing.com"},
        )
        resp.raise_for_status()
        try:
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"附件上传返回非 JSON：{resp.text[:200]}") from exc
        if not isinstance(data, dict) or data.get("state") != "SUCCESS":
            raise RuntimeError(f"附件上传失败：{data}")
        return data

    async def submit_assignment(
        self,
        assignment: Assignment,
        answers: dict[int, str],
        submission_files: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """真实提交学习通作业。

        1. 重新抓取 doWork 页，解析 submitForm 的 action、隐藏字段和题目 qid；
        2. 有生成文件时先按 UEditor 协议上传，并把附件 iframe 写入答案 HTML；
        3. 按页面 JS 规则 POST 到 addStudentWorkNewWeb 完成提交。
        """
        from pathlib import Path as _Path

        if not assignment.url:
            return {"ok": False, "message": "该作业缺少答题链接，无法提交"}
        try:
            page_resp = await self._client.get(assignment.url)
            page_resp.raise_for_status()
            page_html = page_resp.text
            page_url = str(page_resp.url)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"读取学习通提交页失败：{exc}"}
        try:
            parsed = parse_work_page(page_html)
        except ValueError as exc:
            reason = describe_unavailable_work_page(page_html)
            return {"ok": False, "message": reason or f"读取学习通提交页失败：{exc}"}

        questions_meta = parsed.get("questions", [])
        if not questions_meta:
            return {"ok": False, "message": "提交页未解析到题目，无法构造提交表单"}
        # 若缓存里的题目顺序与页面不一致，按页面 qid 顺序消费答案列表
        ordered_answers = {i + 1: (answers.get(i + 1) or "") for i in range(len(questions_meta))}

        uploaded_info: list[dict[str, Any]] = []
        attachment_html: list[str] = []
        # 只上传实际存在于磁盘的生成文件；若调用方声明了文件却缺失，明确失败
        for f in submission_files or []:
            fpath = str(f.get("path") or "")
            if not fpath or not _Path(fpath).exists():
                return {"ok": False, "message": f"提交文件不存在：{fpath or f.get('filename', '')}"}
            try:
                upload_resp = await self._upload_ueditor_attachment(page_url, parsed, f)
                attachment_html.append(
                    build_attachment_iframe_html(
                        upload_resp,
                        fallback_filename=str(f.get("filename") or ""),
                        fallback_format=str(f.get("format") or ""),
                    )
                )
                uploaded_info.append(
                    {
                        "filename": f.get("filename", ""),
                        "objectid": upload_resp.get("url", ""),
                        "response": upload_resp,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "message": f"提交文件上传失败：{exc}"}

        form_data = build_form_data(
            parsed,
            ordered_answers,
            attachment_html,
            py_flag="",
        )
        submit_url = build_submit_url(parsed.get("action", ""), page_url, py_flag="")
        try:
            resp = await self._client.post(
                submit_url,
                data=form_data,
                headers={
                    "Referer": page_url,
                    "Origin": "https://mooc1-api.chaoxing.com",
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"提交请求异常：{exc}"}
        if resp.status_code >= 400:
            return {
                "ok": False,
                "message": f"提交接口 HTTP {resp.status_code}：{resp.text[:200]}",
            }
        try:
            result = resp.json()
        except Exception:  # noqa: BLE001
            return {"ok": False, "message": f"提交接口返回非 JSON：{resp.text[:300]}"}
        if not isinstance(result, dict):
            return {"ok": False, "message": f"提交接口返回异常：{result}"}
        ok_value = result.get("status")
        ok = ok_value is True or str(ok_value).lower() in {"1", "true"}
        message = str(result.get("msg") or result.get("message") or ("提交成功" if ok else "提交失败"))
        return {
            "ok": ok,
            "message": message,
            "raw": result,
            "uploaded_attachments": [
                {"filename": x["filename"], "url": x["objectid"]} for x in uploaded_info
            ],
        }

    @staticmethod
    def _extract(text: str, pattern: str) -> str:
        m = re.search(pattern, text)
        return m.group(1) if m else ""

    @staticmethod
    def _extract_input(html: str, input_id: str) -> str:
        """从登录页 HTML 中提取 ``<input ... id="X" .../>`` 的 value（属性顺序无关）。"""
        m = re.search(
            r'<input[^>]*id=["\']' + re.escape(input_id) + r'["\'][^>]*/?>',
            html,
            re.IGNORECASE,
        )
        if m:
            v = re.search(r'value=["\']([^"\']*)["\']', m.group(0), re.IGNORECASE)
            if v:
                return v.group(1)
        return ""


class MockChaoxingClient(ChaoxingClientBase):
    """Mock 学习通客户端：无需真实账号即可跑通前后端流程。"""

    def __init__(self) -> None:
        self._confirmed = False
        self._uid = "mock_uid"
        self._nickname = "Mock 用户"

    async def create_qr(self, session_id: str) -> QrLoginResponse:
        # 1x1 透明 PNG，作为占位二维码
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        )
        return QrLoginResponse(
            session_id=session_id,
            uuid=str(uuidlib.uuid4()),
            qr_image="data:image/png;base64," + base64.b64encode(png).decode(),
        )

    async def poll_qr(self, uuid: str, enc: str) -> dict[str, Any]:
        # Mock 场景：直接视为已确认，便于联调
        self._confirmed = True
        return {
            "status": QrStatus.CONFIRMED,
            "uid": self._uid,
            "nickname": self._nickname,
            "cookies": [{"name": "UID", "value": self._uid, "domain": "chaoxing.com", "path": "/"}],
        }

    async def login_password(self, username: str, password: str) -> dict[str, Any]:
        self._confirmed = True
        self._nickname = username
        return {
            "ok": True,
            "profile": {"uid": self._uid, "nickname": self._nickname},
            "cookies": [{"name": "UID", "value": self._uid, "domain": "chaoxing.com", "path": "/"}],
        }

    async def get_profile(self) -> dict[str, Any]:
        return {"uid": self._uid, "nickname": self._nickname, "school": "Mock 大学", "avatar": ""}

    async def list_courses(self) -> list[Course]:
        return [
            Course(course_id="1001", name="高等数学", teacher="张老师", class_id="2001"),
            Course(course_id="1002", name="大学英语", teacher="李老师", class_id="2002"),
            Course(course_id="1003", name="计算机基础", teacher="王老师", class_id="2003"),
        ]

    async def list_assignments(self, course: Course | None = None) -> list[Assignment]:
        courses = [course] if course else await self.list_courses()
        result: list[Assignment] = []
        for i, c in enumerate(courses):
            result.append(
                Assignment(
                    assignment_id=f"work_{c.course_id}",
                    course_id=c.course_id,
                    course_name=c.name,
                    title=f"{c.name} 第 3 章课后作业",
                    status="未提交",
                    deadline="2026-11-05 23:59",
                    questions=[
                        Question(
                            index=1,
                            qtype="single",
                            title="函数 f(x)=x^2 在 x=1 处的导数为？",
                            options=["0", "1", "2", "3"],
                        ),
                        Question(
                            index=2,
                            qtype="judge",
                            title="连续函数必可导。",
                            options=["正确", "错误"],
                        ),
                        Question(
                            index=3,
                            qtype="short",
                            title="简述拉格朗日中值定理的内容。",
                        ),
                    ],
                )
            )
        return result

    async def list_notices(self) -> list[Notice]:
        """Mock 收件箱：覆盖文件型作业与在线答题两类，便于联调。"""
        return [
            Notice(
                notice_id="notice_1",
                kind=NoticeKind.FILE,
                raw_type="1",
                type_name="作业",
                title="课程论文（提交 Word 文档）",
                content="请阅读附件中的论文要求，完成一篇不少于 800 字的课程论文。",
                creator="张老师",
                course_name="高等数学",
                complete_time="2026-10-30 18:00",
                is_read=False,
                attachments=[
                    NoticeAttachment(
                        name="论文要求.txt",
                        url="mock://attachments/论文要求.txt",
                    )
                ],
            ),
            Notice(
                notice_id="notice_2",
                kind=NoticeKind.ONLINE,
                raw_type="1",
                type_name="作业",
                title="第 3 章在线测验",
                content="请完成第 3 章在线测验，共 3 题，答完提交。",
                creator="李老师",
                course_name="大学英语",
                complete_time="2026-10-31 12:00",
                is_read=False,
                url="mock://work/online_quiz",
            ),
            Notice(
                notice_id="notice_3",
                kind=NoticeKind.OTHER,
                raw_type="3",
                type_name="通知",
                title="期中考试安排",
                content="期中考试将于下周一进行。",
                creator="教务处",
                course_name="",
                complete_time="2026-10-29 09:00",
                is_read=True,
            ),
        ]

    async def get_work_detail(self, url: str) -> dict[str, Any]:
        return {
            "questions": [
                Question(
                    index=1,
                    qtype="single",
                    title="函数 f(x)=x^2 在 x=1 处的导数为？",
                    options=["0", "1", "2", "3"],
                ),
                Question(index=2, qtype="judge", title="连续函数必可导。", options=["正确", "错误"]),
                Question(index=3, qtype="short", title="简述拉格朗日中值定理的内容。"),
            ],
            "attachments": [WorkAttachment(name="实验要求.docx", filetype="docx", objectid="mock_oid")],
        }

    async def download_attachment(self, objectid: str) -> dict[str, Any]:
        return {"filename": "mock.docx", "content": b"mock attachment content"}

    async def submit_assignment(
        self,
        assignment: Assignment,
        answers: dict[int, str],
        submission_files: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return {"ok": True, "raw": "mock submit ok"}


def get_client(mock: bool | None = None) -> ChaoxingClientBase:
    """客户端工厂：默认按配置 ``chaoxing_mock`` 选择 mock / 真实客户端。

    与 AI provider 解耦：学习通客户端是否 mock 由 ``CHAOXING_MOCK`` 控制，
    AI 代做是否 mock 由 ``AI_PROVIDER`` 控制。
    """
    settings = get_settings()
    use_mock = mock if mock is not None else settings.chaoxing_mock
    return MockChaoxingClient() if use_mock else ChaoxingClient()
