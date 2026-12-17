"""实验报告填写测试：保留模板任务说明/标题、规则模板填空贴图、不规则模板追加步骤、标题纠错。"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from PIL import Image

from app.services.docx_report import (
    _clean_ocr_code_line,
    build_report_docx,
    experiment_task_brief,
    extract_experiment_label,
    get_experiment_tasks,
)


def _tiny_png(path: Path, color: str) -> str:
    Image.new("RGB", (40, 20), color).save(path)
    return str(path)


def _make_template(path: Path, *, course_label: str, project_title: str, process_paras: list[str], summary_paras: list[str]) -> None:
    d = Document()
    d.add_paragraph(course_label)
    t0 = d.add_table(rows=4, cols=2)
    labels = ["课程名称：", "班    级：", "学    号：", "姓    名："]
    for i, label in enumerate(labels):
        t0.rows[i].cells[0].text = label
    t0.rows[0].cells[1].text = "Linux操作系统"
    t1 = d.add_table(rows=7, cols=2)
    t1.rows[0].cells[0].text = "项目名称"
    t1.rows[0].cells[1].text = project_title
    t1.rows[1].cells[0].text = "实验完成时间"
    t1.rows[1].cells[1].text = "2026-12-07"
    t1.rows[2].cells[0].text = "实验目的"
    t1.rows[3].cells[0].text = "实验主要仪器、设备、材料"
    t1.rows[4].cells[0].text = "实验原理及内容概述"
    t1.rows[5].cells[0].text = "实验过程：（每一步截图并文字说明）"
    for para in process_paras:
        t1.rows[5].cells[0].add_paragraph(para)
    t1.rows[6].cells[0].text = "实验总结："
    for para in summary_paras:
        t1.rows[6].cells[0].add_paragraph(para)
    d.save(str(path))


def test_regular_experiment_keeps_template_steps_and_fills_blanks(tmp_path: Path) -> None:
    tpl = tmp_path / "linux操作系统-实验三.docx"
    _make_template(
        tpl,
        course_label="课程实验三",
        project_title="实验三：Linux操作系统常用命令（II）",
        process_paras=["查询系统中安装的所有软件包，截图。", "", "查找文件 passwd，截图。", ""],
        summary_paras=[""],
    )
    img1 = _tiny_png(tmp_path / "s1.png", "red")
    img2 = _tiny_png(tmp_path / "s2.png", "blue")
    steps = [
        {"text": "我运行 dpkg -l 查看了系统已安装的软件包。", "cmd": "dpkg -l | head", "output": "ii bash ...", "image": img1},
        {"text": "我用 find 找到了 /etc/passwd。", "cmd": "find /etc -name passwd", "output": "/etc/passwd", "image": img2},
    ]
    out = tmp_path / "report.docx"
    returned = build_report_docx(
        tpl,
        steps,
        "通过本次实验，我掌握了软件包查看和文件查找命令。",
        out_path=out,
        student_id="202600000001",
        student_name="测试学生",
        title="20261208-实验三",
    )
    assert Path(returned) == out and out.exists()

    doc = Document(str(out))
    t0, t1 = doc.tables[0], doc.tables[1]
    assert t0.rows[2].cells[1].text.strip() == "202600000001"
    assert t0.rows[3].cells[1].text.strip() == "测试学生"
    # 不应用作业标题覆盖模板里原本正确的项目名称
    assert t1.rows[0].cells[1].text.strip() == "实验三：Linux操作系统常用命令（II）"
    cell = t1.rows[5].cells[0]
    texts = [p.text.strip() for p in cell.paragraphs]
    # 模板原始任务描述必须保留，步骤说明填在描述后的空段
    assert "查询系统中安装的所有软件包，截图。" in texts
    assert "我运行 dpkg -l 查看了系统已安装的软件包。" in texts
    assert "查找文件 passwd，截图。" in texts
    assert "我用 find 找到了 /etc/passwd。" in texts
    # 两张终端截图均插入实验过程单元格
    assert len(cell._tc.xpath(".//w:drawing")) == 2
    summary = t1.rows[6].cells[0]
    assert summary.paragraphs[0].text.strip() == "实验总结："
    assert "通过本次实验" in [p.text.strip() for p in summary.paragraphs][1]


def test_irregular_experiment_preserves_original_and_fixes_title(tmp_path: Path) -> None:
    tpl = tmp_path / "linux操作系统-实验十.docx"
    _make_template(
        tpl,
        course_label="课程实验十一",
        project_title="实验十一：Shell命令脚本",
        process_paras=[
            "利用vim编写一个简单的脚本，脚本命令为pwd和ls -al，截图。",
            "",
            "定义a=123,b='123$a',利用echo 输出 a、b、c，截图。",
            "利用vim编写以下脚本a0.sh",
            'echo "姓名为: $1"',
            "请运行此脚本，截图。",
            "",
        ],
        summary_paras=[""],
    )
    img1 = _tiny_png(tmp_path / "x1.png", "green")
    img2 = _tiny_png(tmp_path / "x2.png", "black")
    steps = [
        {"text": "我用 vim 编写了包含 pwd 和 ls -al 的脚本并用 bash 运行。", "cmd": "vim example.sh; bash example.sh", "output": "/root\n...", "image": img1},
        {"text": "我定义了变量并通过 echo 验证单双引号区别。", "cmd": "echo $a; echo $b", "output": "123\n123", "image": img2},
    ]
    out = tmp_path / "report.docx"
    build_report_docx(
        tpl,
        steps,
        "通过本次实验，我掌握了 Shell 脚本编写和变量使用。",
        out_path=out,
        student_id="202600000001",
        student_name="测试学生",
        title="20261208-实验十",
        # 模型有时会把模板原标题原样回传，不应因此阻止按作业实验编号纠错
        project_title="实验十一：Shell命令脚本",
    )
    doc = Document(str(out))
    t1 = doc.tables[1]
    # 实验编号错配时按 FK_HW 的修正方式替换编号、保留主题
    assert t1.rows[0].cells[1].text.strip() == "实验十：Shell命令脚本"
    assert any(p.text.strip() == "课程实验十" for p in doc.paragraphs)
    cell = t1.rows[5].cells[0]
    texts = [p.text.strip() for p in cell.paragraphs]
    # 不规则模板：原文、代码片段完整保留，不拆成多张截图
    assert "利用vim编写一个简单的脚本，脚本命令为pwd和ls -al，截图。" in texts
    assert "利用vim编写以下脚本a0.sh" in texts
    assert 'echo "姓名为: $1"' in texts
    assert "请运行此脚本，截图。" in texts
    # 步骤与截图追加在原文之后
    assert "实验步骤与运行结果：" in texts
    assert any(t.startswith("1. 我用 vim") for t in texts)
    assert any(t.startswith("2. 我定义了变量") for t in texts)
    assert len(cell._tc.xpath(".//w:drawing")) == 2
    # 原来的空占位段已被清理（图片段落本身不含文字，不计入）
    non_image_texts = [
        p.text.strip()
        for p in cell.paragraphs
        if "<w:drawing" not in p._p.xml and "<w:pict" not in p._p.xml
    ]
    assert all(t != "" for t in non_image_texts)
    summary = t1.rows[6].cells[0]
    assert "通过本次实验" in [p.text.strip() for p in summary.paragraphs][1]


def test_extract_experiment_label() -> None:
    assert extract_experiment_label("20261208-实验十") == "实验十"
    assert extract_experiment_label("实验十一：Shell命令脚本") == "实验十一"
    assert extract_experiment_label("课程实验三") == "实验三"
    assert extract_experiment_label("Linux期末考试") == ""


def test_one_task_one_screenshot_in_place_for_irregular_template(tmp_path: Path) -> None:
    """任务说明/代码/内嵌图片混排时：每个「截图」任务就地写入文字 + 一张截图，不再堆到末尾。"""
    tpl = tmp_path / "linux操作系统-实验十.docx"
    _make_template(
        tpl,
        course_label="课程实验十",
        project_title="实验十：Shell命令脚本",
        process_paras=[
            "1、用vim编写脚本并运行，截图。",
            "",
            "2、定义变量并输出，截图。",
            "",
            "3、利用vim编写脚本，脚本内容如下",
            "",
            "请运行此脚本，截图。",
            "",
            "4、通过bc命令计算 1+1，截图。",
            "",
        ],
        summary_paras=[""],
    )
    # 在第 3 个任务的空段写入一张模拟的「模板内嵌代码截图」
    embedded = _tiny_png(tmp_path / "embedded_code.png", "orange")
    doc0 = Document(str(tpl))
    cell0 = doc0.tables[1].rows[5].cells[0]
    cell0.paragraphs[6].add_run().add_picture(embedded)
    doc0.save(str(tpl))

    tasks = get_experiment_tasks(tpl)
    assert len(tasks) == 4
    assert "模板内嵌图片" in tasks[2]["text"]
    assert "请运行此脚本，截图。" in tasks[2]["text"]
    brief = experiment_task_brief(tpl, with_ocr=False)
    assert "共 4 个任务" in brief and "任务 4" in brief

    step_imgs = [_tiny_png(tmp_path / f"shot{i}.png", c) for i, c in enumerate(["red", "blue", "green", "black"], 1)]
    steps = [
        {"text": "步骤一：我完成简单脚本。", "cmd": "vim example.sh", "output": "ok", "image": step_imgs[0]},
        {"text": "步骤二：我验证变量引号。", "cmd": "echo $a", "output": "123", "image": step_imgs[1]},
        {"text": "步骤三：我运行了脚本内容。", "cmd": "bash var.sh", "output": "OK1", "image": step_imgs[2]},
        {"text": "步骤四：我用bc完成计算。", "cmd": "echo '1+1' | bc", "output": "2", "image": step_imgs[3]},
    ]
    out = tmp_path / "out.docx"
    build_report_docx(
        tpl,
        steps,
        "通过本次实验，我掌握了 Shell 脚本。",
        out_path=out,
        student_id="202600000001",
        student_name="测试学生",
        title="20261208-实验十",
    )
    doc = Document(str(out))
    cell = doc.tables[1].rows[5].cells[0]
    texts = [p.text.strip() for p in cell.paragraphs]
    # 不再把步骤堆到末尾
    assert "实验步骤与运行结果：" not in texts
    # 模板原文与内嵌图片保留，每个任务的答案就写在对应任务之后
    markers = [
        "1、用vim编写脚本并运行，截图。",
        "2、定义变量并输出，截图。",
        "3、利用vim编写脚本，脚本内容如下",
        "4、通过bc命令计算 1+1，截图。",
    ]
    positions = [texts.index(m) for m in markers]
    assert positions == sorted(positions)
    for i, step_text in enumerate(
        ["步骤一：我完成简单脚本。", "步骤二：我验证变量引号。", "步骤三：我运行了脚本内容。", "步骤四：我用bc完成计算。"]
    ):
        pos = texts.index(step_text)
        assert positions[i] < pos
        if i + 1 < len(positions):
            assert pos < positions[i + 1]
        # 答案文字下一段紧跟该任务的截图
        next_p = cell.paragraphs[pos + 1]
        assert "<w:drawing" in next_p._p.xml
    # 1 张模板内嵌代码图 + 4 张学生步骤截图
    assert len(cell._tc.xpath(".//w:drawing")) == 5


def test_clean_ocr_code_line_restores_template_code_formatting() -> None:
    """OCR 行清理：引号内多余空格、0K→OK、顿号冒充反引号、赋值行尾噪点。"""
    assert _clean_ocr_code_line('echO " $var 0K1 "') == 'echo "$var OK1"'
    assert _clean_ocr_code_line("echO ' $var 0K2 '") == "echo '$var OK2'"
    assert _clean_ocr_code_line('echO " \\$var 0K3 "') == 'echo "\\$var OK3"'
    assert _clean_ocr_code_line('echo "/$var 0 K4 "') == 'echo "/$var OK4"'
    assert _clean_ocr_code_line("echO 、 date") == "echo `date`"
    # 模板内嵌代码原文就是 var=dteails（不是 OCR 错字），只应去掉尾部的噪点括号
    assert _clean_ocr_code_line("var=dteails]") == "var=dteails"


def test_parent_headings_are_grouped_with_subtasks_not_answered_separately(tmp_path: Path) -> None:
    """实验九模式：4、5、恢复数据库等父标题后面跟 4.1/5.1/29.1 子任务，父标题不单独作答截图。"""
    tpl = tmp_path / "linux操作系统-实验九.docx"
    _make_template(
        tpl,
        course_label="课程实验九",
        project_title="实验九：配置MySQL数据库管理系统",
        process_paras=[
            "打开物理机的网络设置，启用VMnet1和VMnet8，截图。",
            "",
            "CentOS 清理自带 mariadb（清理干净才能装官方 MySQL）。",
            "4.1 先检查是否存在 mariadb，截图。",
            "",
            "4.2 卸载 mariadb 软件包，截图。",
            "",
            "添加MySQL官方yum源。",
            "5.1 dnf install -y wget，截图。",
            "",
            "恢复数据库",
            "29.1 创建新的数据库 20261117 ，",
            "（1）登录数据库，截图。",
            "",
            "29.2 恢复db3601数据库到DB20261117。",
            "",
        ],
        summary_paras=[""],
    )
    tasks = get_experiment_tasks(tpl)
    assert len(tasks) == 6
    assert "CentOS 清理自带 mariadb" in tasks[1]["text"] and "4.1" in tasks[1]["text"]
    assert "添加MySQL官方yum源" in tasks[3]["text"] and "5.1" in tasks[3]["text"]
    assert "恢复数据库" in tasks[4]["text"] and "29.1" in tasks[4]["text"] and "（1）" in tasks[4]["text"]
    assert tasks[5]["text"].startswith("29.2")

    imgs = [_tiny_png(tmp_path / f"g{i}.png", c) for i, c in enumerate(["red", "blue", "green", "black", "orange", "purple"], 1)]
    steps = [{"text": f"步骤{i}", "cmd": "cmd", "output": "ok", "image": imgs[i - 1]} for i in range(1, 7)]
    out = tmp_path / "exp9_out.docx"
    build_report_docx(
        tpl,
        steps,
        "总结",
        out_path=out,
        student_id="202600000001",
        student_name="测试学生",
        title="20261117-实验九",
    )
    doc = Document(str(out))
    cell = doc.tables[1].rows[5].cells[0]
    texts = [p.text.strip() for p in cell.paragraphs]
    assert "实验步骤与运行结果：" not in texts
    # 父标题后不插入任何答案，答案在对应子任务之后
    def pos(s: str) -> int:
        return texts.index(s)

    assert pos("CentOS 清理自带 mariadb（清理干净才能装官方 MySQL）。") < pos("4.1 先检查是否存在 mariadb，截图。") < pos("步骤2")
    assert pos("添加MySQL官方yum源。") < pos("5.1 dnf install -y wget，截图。") < pos("步骤4")
    assert pos("恢复数据库") < pos("29.1 创建新的数据库 20261117 ，") < pos("（1）登录数据库，截图。") < pos("步骤5")
    assert pos("29.2 恢复db3601数据库到DB20261117。") < pos("步骤6")
    assert len(cell._tc.xpath(".//w:drawing")) == 6
    # 每个步骤文字下一段紧跟对应截图
    for i in range(1, 7):
        p = cell.paragraphs[pos(f"步骤{i}") + 1]
        assert "<w:drawing" in p._p.xml
