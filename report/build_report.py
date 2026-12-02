#!/usr/bin/env python3
"""构建实验 2A 报告：report.md -> HTML -> PDF（WeasyPrint）+ DOCX（pandoc）。

用法（在 report/ 目录）：
    python3 build_report.py
需要：pandoc（系统）、weasyprint、python-docx、PyMuPDF（建议放在 .venv-report）。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
OUT = HERE.parents[1]
BASENAME = "宋禹彤_202628015059017_ex2A_report"
PDF = OUT / f"{BASENAME}.pdf"
DOCX = OUT / f"{BASENAME}.docx"
BUILD_MD = HERE / "report.build.md"
HTML = HERE / "report.html"
MD = HERE / "report.md"
CSS = HERE / "report.css"
REF = HERE / "reference.docx"

TITLE = "栈溢出与 ROP 利用"
SUBTITLE = "《软件与系统安全》实验 2A"
AUTHOR = "宋禹彤　202628015059017"
DATE = "2026-12-02"


def run(cmd: list[str], **kw) -> None:
    print("[*]", " ".join(str(c) for c in cmd))
    subprocess.run(cmd, check=True, **kw)


def source_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(SRC), "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "未提交"


def prepare_markdown() -> None:
    text = MD.read_text(encoding="utf-8")
    text = text.replace("{{SOURCE_COMMIT}}", source_commit())
    BUILD_MD.write_text(text, encoding="utf-8")


def ensure_reference_docx() -> None:
    """生成/刷新 pandoc 的 reference.docx（A4、中文样式、页脚页码）。"""
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.2)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(1.9)
    sec.right_margin = Cm(1.9)

    def set_font(style, ascii_font: str, ea_font: str, size: float | None, bold=None, color=None):
        style.font.name = ascii_font
        if size is not None:
            style.font.size = Pt(size)
        if bold is not None:
            style.font.bold = bold
        if color:
            style.font.color.rgb = RGBColor.from_string(color)
        rpr = style.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.append(rfonts)
        for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            key = qn(f"w:{attr}")
            if key in rfonts.attrib:
                del rfonts.attrib[key]
        rfonts.set(qn("w:ascii"), ascii_font)
        rfonts.set(qn("w:hAnsi"), ascii_font)
        rfonts.set(qn("w:cs"), ascii_font)
        rfonts.set(qn("w:eastAsia"), ea_font)

    def get_style(name: str, kind=WD_STYLE_TYPE.PARAGRAPH):
        try:
            return doc.styles[name]
        except KeyError:
            return doc.styles.add_style(name, kind)

    # docDefaults 也要改：否则 Compact/Table 等继承主题字体的样式会漏成 Calibri/等线。
    styles_el = doc.styles.element
    doc_defaults = styles_el.find(qn("w:docDefaults"))
    if doc_defaults is not None:
        rpr_default = doc_defaults.find(qn("w:rPrDefault"))
        if rpr_default is not None:
            rpr = rpr_default.find(qn("w:rPr"))
            if rpr is None:
                rpr = OxmlElement("w:rPr")
                rpr_default.append(rpr)
            rfonts = rpr.find(qn("w:rFonts"))
            if rfonts is None:
                rfonts = OxmlElement("w:rFonts")
                rpr.append(rfonts)
            for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                key = qn(f"w:{attr}")
                if key in rfonts.attrib:
                    del rfonts.attrib[key]
            rfonts.set(qn("w:ascii"), "Times New Roman")
            rfonts.set(qn("w:hAnsi"), "Times New Roman")
            rfonts.set(qn("w:cs"), "Times New Roman")
            rfonts.set(qn("w:eastAsia"), "仿宋")

    normal = get_style("Normal")
    set_font(normal, "Times New Roman", "仿宋", 11)
    normal.paragraph_format.line_spacing = 1.4
    normal.paragraph_format.space_after = Pt(6)

    for name, size, color in [
        ("Body Text", 11, "000000"),
        ("First Paragraph", 11, "000000"),
        ("Compact", 11, "000000"),
    ]:
        st = get_style(name)
        set_font(st, "Times New Roman", "仿宋", size, color=color)
        st.paragraph_format.line_spacing = 1.4
        st.paragraph_format.space_after = Pt(6)

    h1 = get_style("Heading 1")
    set_font(h1, "Times New Roman", "仿宋", 17, bold=True, color="1F3864")
    h1.paragraph_format.page_break_before = True
    h1.paragraph_format.space_before = Pt(12)
    h1.paragraph_format.space_after = Pt(6)

    h2 = get_style("Heading 2")
    set_font(h2, "Times New Roman", "仿宋", 13, bold=True, color="1F3864")
    h2.paragraph_format.space_before = Pt(12)
    h2.paragraph_format.space_after = Pt(4)

    h3 = get_style("Heading 3")
    set_font(h3, "Times New Roman", "仿宋", 11.5, bold=True, color="333333")

    title = get_style("Title")
    set_font(title, "Times New Roman", "仿宋", 26, bold=True, color="000000")
    title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    subtitle = get_style("Subtitle")
    set_font(subtitle, "Times New Roman", "仿宋", 15, bold=False, color="333333")
    subtitle.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    author = get_style("Author")
    set_font(author, "Times New Roman", "仿宋", 12)
    author.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    date = get_style("Date")
    set_font(date, "Times New Roman", "仿宋", 10.5, color="555555")
    date.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    for name in ["Caption", "Image Caption", "Table Caption"]:
        st = get_style(name)
        set_font(st, "Times New Roman", "仿宋", 9.5, color="555555")
        st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    code = get_style("Source Code")
    set_font(code, "Menlo", "仿宋", 8.5)
    code.paragraph_format.line_spacing = 1.05
    code.paragraph_format.space_after = Pt(0)

    verb = get_style("Verbatim Char", WD_STYLE_TYPE.CHARACTER)
    set_font(verb, "Times New Roman", "仿宋", None)

    doc.save(REF)
    print("[*] reference.docx 已生成", REF)


def build_pdf() -> None:
    if sys.platform == "darwin" and Path("/opt/homebrew/lib").exists():
        os.environ.setdefault("DYLD_FALLBACK_LIBRARY_PATH", "/opt/homebrew/lib")
    from weasyprint import HTML as WHTML

    WHTML(filename=str(HTML)).write_pdf(str(PDF))
    print("[*] PDF:", PDF)


def build_docx() -> None:
    ensure_reference_docx()
    run(
        [
            "pandoc",
            str(BUILD_MD),
            "-o",
            str(DOCX),
            "--reference-doc",
            str(REF),
            "--no-highlight",
            "--metadata",
            f"title={TITLE}",
            "--metadata",
            f"subtitle={SUBTITLE}",
            "--metadata",
            f"author={AUTHOR}",
            "--metadata",
            f"date={DATE}",
            "--metadata",
            "lang=zh-CN",
        ],
        cwd=HERE,
    )
    postprocess_docx()
    print("[*] DOCX:", DOCX)


def postprocess_docx() -> None:
    import copy

    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = Document(str(DOCX))

    # ---- 封面：单独一节，垂直居中；标题黑色 ----
    body = doc.element.body
    final_sect = body.find(qn("w:sectPr"))
    date_para = next((p for p in doc.paragraphs if p.style.name == "Date"), None)
    if final_sect is not None and date_para is not None:
        ppr = date_para._p.get_or_add_pPr()
        for old in ppr.findall(qn("w:sectPr")):
            ppr.remove(old)
        cover_sect = copy.deepcopy(final_sect)
        type_el = OxmlElement("w:type")
        type_el.set(qn("w:val"), "nextPage")
        # schema order: header/footer refs, then type, then pgSz
        pg_sz = cover_sect.find(qn("w:pgSz"))
        if pg_sz is not None:
            pg_sz.addprevious(type_el)
        else:
            cover_sect.insert(0, type_el)
        v_align = OxmlElement("w:vAlign")
        v_align.set(qn("w:val"), "center")
        doc_grid = cover_sect.find(qn("w:docGrid"))
        if doc_grid is not None:
            doc_grid.addprevious(v_align)
        else:
            cover_sect.append(v_align)
        ppr.append(cover_sect)
        # 封面不显示页眉/页脚（与 PDF 的 @page :first 一致）
        cover_section = next(
            s for s in doc.sections if s._sectPr.getparent().tag == qn("w:pPr")
        )
        cover_section.different_first_page_header_footer = True
        for part in (cover_section.first_page_header, cover_section.first_page_footer):
            part.is_linked_to_previous = False
            for para in part.paragraphs:
                para.text = ""
        # 下一节从第 2 页开始，因此第一个 Heading 1 不再额外强制分页
        for p in doc.paragraphs:
            if p.style.name == "Heading 1":
                p.paragraph_format.page_break_before = False
                break

    def add_field(paragraph) -> None:
        run = paragraph.add_run()
        fld1 = OxmlElement("w:fldChar")
        fld1.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = " PAGE "
        fld2 = OxmlElement("w:fldChar")
        fld2.set(qn("w:fldCharType"), "end")
        run._r.append(fld1)
        run._r.append(instr)
        run._r.append(fld2)

    for sec in doc.sections:
        footer = sec.footer
        footer.is_linked_to_previous = False
        p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for r in list(p.runs):
            r._element.getparent().remove(r._element)
        r0 = p.add_run("第 ")
        add_field(p)
        r1 = p.add_run(" 页")
        for r in (r0, r1):
            r.font.size = Pt(9)
            r.font.name = "Times New Roman"
            r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "仿宋")

        header = sec.header
        header.is_linked_to_previous = False
        hp = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
        hp.text = ""
        hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        hr = hp.add_run("《软件与系统安全》实验 2A")
        hr.font.size = Pt(9)
        hr.font.name = "Times New Roman"
        hr._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "仿宋")

    for table in doc.tables:
        try:
            table.style = "Table Grid"
        except Exception:
            pass
        if not table.rows:
            continue
        for cell in table.rows[0].cells:
            tc_pr = cell._tc.get_or_add_tcPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), "D9E2F3")
            tc_pr.append(shd)
        tr_pr = table.rows[0]._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:tblHeader"))

    # 代码块内 pandoc 会给 run 附加 VerbatimChar；移除该字符样式以保留 Source Code 的 Menlo 8.5pt
    for p_el in body.iter(qn("w:p")):
        p_style = p_el.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
        if p_style is not None and p_style.get(qn("w:val")) == "SourceCode":
            for r_el in p_el.findall(qn("w:r")):
                rpr = r_el.find(qn("w:rPr"))
                if rpr is not None:
                    for rs in rpr.findall(qn("w:rStyle")):
                        if rs.get(qn("w:val")) == "VerbatimChar":
                            rpr.remove(rs)

    doc.save(str(DOCX))


def page_count() -> str:
    try:
        import fitz

        with fitz.open(PDF) as d:
            return str(len(d))
    except Exception as exc:  # noqa: BLE001
        return f"<unknown: {exc}>"


def main() -> int:
    for tool in ("pandoc",):
        if shutil.which(tool) is None:
            raise SystemExit(f"[!] 缺少 {tool}")
    prepare_markdown()

    run(
        [
            "pandoc",
            str(BUILD_MD),
            "-o",
            str(HTML),
            "--standalone",
            "--toc",
            "--toc-depth=2",
            "--no-highlight",
            "--css",
            str(CSS.name),
            "--metadata",
            f"title={TITLE}",
            "--metadata",
            f"subtitle={SUBTITLE}",
            "--metadata",
            f"author={AUTHOR}",
            "--metadata",
            f"date={DATE}",
            "--metadata",
            "lang=zh-CN",
        ],
        cwd=HERE,
    )
    build_pdf()
    build_docx()

    print(f"[*] PDF 页数: {page_count()}")
    print(f"[*] PDF 大小: {PDF.stat().st_size / 1024:.1f} KiB")
    print(f"[*] DOCX 大小: {DOCX.stat().st_size / 1024:.1f} KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
