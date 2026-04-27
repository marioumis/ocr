from docx import Document
from docx.shared import Cm
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.table import WD_ROW_HEIGHT_RULE
import io

# Usable width on a default python-docx Letter page (8.5 in − 2 × 1 in margins)
PAGE_WIDTH_CM = 16.51


class DocumentService:

    def build_docx(self, pages_elements: list) -> bytes:
        doc = Document()

        for page_idx, elements in enumerate(pages_elements):
            if page_idx > 0:
                doc.add_page_break()
            for elem in elements:
                if elem["type"] == "text":
                    self._add_text_block(doc, elem["words"])
                elif elem["type"] == "text_columns":
                    self._add_text_columns(
                        doc, elem["columns"], elem.get("img_width_px")
                    )
                elif elem["type"] == "table":
                    self._add_table(
                        doc,
                        elem["rows"],
                        elem.get("col_widths_px"),
                        elem.get("row_heights_px"),
                        elem.get("img_width_px"),
                    )

        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    # ------------------------------------------------------------------
    # Plain text block
    # ------------------------------------------------------------------

    def _add_text_block(self, doc, words: list):
        for line_words in self._group_into_lines(words):
            p           = doc.add_paragraph()
            sorted_line = sorted(line_words, key=lambda w: w["x"])
            for i, word in enumerate(sorted_line):
                run           = p.add_run(word["text"])
                run.bold      = bool(word.get("is_field"))
                run.underline = bool(word.get("underline"))
                if i < len(sorted_line) - 1:
                    gap = sorted_line[i + 1]["x"] - (word["x"] + word["w"])
                    p.add_run("\t" if gap > word["w"] * 2 else " ")

    def _group_into_lines(self, words: list, threshold: int = 15) -> list:
        if not words:
            return []
        sorted_words = sorted(words, key=lambda w: w["y"])
        lines, current = [], [sorted_words[0]]
        for word in sorted_words[1:]:
            if abs(word["y"] - current[0]["y"]) <= threshold:
                current.append(word)
            else:
                lines.append(current)
                current = [word]
        lines.append(current)
        return lines

    # ------------------------------------------------------------------
    # Multi-column text block (header area: Facturé à / Envoyé à / …)
    # ------------------------------------------------------------------

    def _add_text_columns(self, doc, columns: list, img_width_px=None):
        """
        Render side-by-side text columns as a borderless Word table.
        Each column becomes one cell containing multiple paragraphs.
        """
        if not columns:
            return

        num_cols = len(columns)
        table    = doc.add_table(rows=1, cols=num_cols)

        for j, col_words in enumerate(columns):
            cell  = table.cell(0, j)
            cell.text = ""
            lines = self._group_into_lines(col_words)
            para  = cell.paragraphs[0]

            for k, line_words in enumerate(lines):
                if k > 0:
                    para = cell.add_paragraph()
                sorted_line = sorted(line_words, key=lambda w: w["x"])
                for i, word in enumerate(sorted_line):
                    run           = para.add_run(word["text"])
                    run.bold      = bool(word.get("is_field"))
                    run.underline = bool(word.get("underline"))
                    if i < len(sorted_line) - 1:
                        para.add_run(" ")

            self._set_cell_no_borders(cell)

        # Equal column widths (proportional to page)
        col_w_cm    = PAGE_WIDTH_CM / num_cols
        width_twips = int(Cm(col_w_cm) / 635)
        for j in range(num_cols):
            for cell in table.columns[j].cells:
                tc   = cell._tc
                tcPr = tc.get_or_add_tcPr()
                for old in tcPr.findall(qn("w:tcW")):
                    tcPr.remove(old)
                tcW = OxmlElement("w:tcW")
                tcW.set(qn("w:w"),    str(width_twips))
                tcW.set(qn("w:type"), "dxa")
                tcPr.append(tcW)

        # Add breathing room below this block
        doc.add_paragraph()

    # ------------------------------------------------------------------
    # Table with borders and proportional dimensions
    # ------------------------------------------------------------------

    def _add_table(
        self,
        doc,
        rows: list,
        col_widths_px=None,
        row_heights_px=None,
        img_width_px=None,
    ):
        if not rows:
            return
        num_cols = max(len(row) for row in rows)
        table    = doc.add_table(rows=len(rows), cols=num_cols)
        table.style = "Table Grid"

        # ---- column widths ----
        col_widths_cm = None
        if col_widths_px and img_width_px:
            scale         = PAGE_WIDTH_CM / img_width_px
            col_widths_cm = [max(0.3, px * scale) for px in col_widths_px]
            while len(col_widths_cm) < num_cols:
                col_widths_cm.append(PAGE_WIDTH_CM / num_cols)
            self._apply_column_widths(table, col_widths_cm)

        # ---- rows ----
        for i, row_cells in enumerate(rows):
            # Row height
            if row_heights_px and img_width_px and i < len(row_heights_px):
                scale         = PAGE_WIDTH_CM / img_width_px
                row_height_cm = max(0.4, row_heights_px[i] * scale)
                tr            = table.rows[i]
                tr.height     = Cm(row_height_cm)
                tr.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST

            for j in range(num_cols):
                cell      = table.cell(i, j)
                cell.text = ""
                if j < len(row_cells):
                    run           = cell.paragraphs[0].add_run(row_cells[j]["text"])
                    run.bold      = bool(row_cells[j].get("is_field"))
                    run.underline = bool(row_cells[j].get("underline", False))
                # Borders LAST — cell.text="" wipes paragraph XML
                self._set_cell_borders(cell)

    def _apply_column_widths(self, table, col_widths_cm: list):
        # 1 twip (dxa) = 635 EMU;  Cm(x) returns EMU
        for j, width_cm in enumerate(col_widths_cm):
            if j >= len(table.columns):
                break
            width_twips = int(Cm(width_cm) / 635)
            for cell in table.columns[j].cells:
                tc   = cell._tc
                tcPr = tc.get_or_add_tcPr()
                for old in tcPr.findall(qn("w:tcW")):
                    tcPr.remove(old)
                tcW = OxmlElement("w:tcW")
                tcW.set(qn("w:w"),    str(width_twips))
                tcW.set(qn("w:type"), "dxa")
                tcPr.append(tcW)

    # ------------------------------------------------------------------
    # Cell border helpers
    # ------------------------------------------------------------------

    def _set_cell_borders(self, cell):
        tc   = cell._tc
        tcPr = tc.get_or_add_tcPr()
        for old in tcPr.findall(qn("w:tcBorders")):
            tcPr.remove(old)
        borders = OxmlElement("w:tcBorders")
        for edge in ("top", "left", "bottom", "right"):
            el = OxmlElement(f"w:{edge}")
            el.set(qn("w:val"),   "single")
            el.set(qn("w:sz"),    "6")
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "000000")
            borders.append(el)
        tcPr.append(borders)

    def _set_cell_no_borders(self, cell):
        tc   = cell._tc
        tcPr = tc.get_or_add_tcPr()
        for old in tcPr.findall(qn("w:tcBorders")):
            tcPr.remove(old)
        borders = OxmlElement("w:tcBorders")
        for edge in ("top", "left", "bottom", "right"):
            el = OxmlElement(f"w:{edge}")
            el.set(qn("w:val"),   "none")
            el.set(qn("w:sz"),    "0")
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "auto")
            borders.append(el)
        tcPr.append(borders)
