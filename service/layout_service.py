import cv2
import numpy as np
import easyocr
import re
from config.settings import settings
from exception.ocr_exception import LayoutDetectionException


class LayoutService:

    def __init__(self):
        self._reader = easyocr.Reader([settings.ocr_language], gpu=False)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract_structure(self, pil_img) -> list:
        try:
            img  = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            h, w = gray.shape

            # Run OCR exactly once on the full page
            _, binary  = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
            underlines = self._detect_underlines(binary, w)
            all_words  = self._full_page_ocr(img, underlines)

            # Detect table grid lines
            row_ys, col_xs = self._detect_table_grid(binary, w, h)

            elements = []

            if len(row_ys) >= 2:
                table_top    = row_ys[0]
                table_bottom = row_ys[-1]

                # If the top border was missed, the header row is sitting above
                # row_ys[0].  Detect and recover it.
                row_ys    = self._recover_header_row(all_words, row_ys, w)
                table_top = row_ys[0]

                # Zone split — words entirely above / within / below the table
                pre_words  = [wd for wd in all_words
                              if wd["y"] + wd["h"] <= table_top]
                tab_words  = [wd for wd in all_words
                              if wd["y"] < table_bottom
                              and wd["y"] + wd["h"] > table_top]
                post_words = [wd for wd in all_words
                              if wd["y"] >= table_bottom]

                # Pre-table: detect multi-column layout (Facturé à / Envoyé à / …)
                if pre_words:
                    groups = self._split_x_columns(pre_words, w)
                    if len(groups) >= 2:
                        elements.append({
                            "type":         "text_columns",
                            "columns":      groups,
                            "img_width_px": w,
                        })
                    else:
                        elements.append({
                            "type":         "text",
                            "words":        pre_words,
                            "img_width_px": w,
                        })

                # Table
                rows, col_widths_px, row_heights_px = self._build_table(
                    tab_words, row_ys, col_xs, w
                )
                if rows:
                    elements.append({
                        "type":           "table",
                        "rows":           rows,
                        "col_widths_px":  col_widths_px,
                        "row_heights_px": row_heights_px,
                        "img_width_px":   w,
                    })

                # Post-table (totals block)
                if post_words:
                    groups = self._split_x_columns(post_words, w)
                    if len(groups) >= 2:
                        elements.append({
                            "type":         "text_columns",
                            "columns":      groups,
                            "img_width_px": w,
                        })
                    else:
                        elements.append({
                            "type":         "text",
                            "words":        post_words,
                            "img_width_px": w,
                        })

            else:
                # No table — render everything with column awareness
                if all_words:
                    groups = self._split_x_columns(all_words, w)
                    if len(groups) >= 2:
                        elements.append({
                            "type":         "text_columns",
                            "columns":      groups,
                            "img_width_px": w,
                        })
                    else:
                        elements.append({
                            "type":         "text",
                            "words":        all_words,
                            "img_width_px": w,
                        })

            return elements

        except Exception as e:
            raise LayoutDetectionException(f"OCR failed on page: {str(e)}")

    def inject_placeholders(self, elements: list, mappings: list) -> list:
        return [self._process_element(e, mappings) for e in elements]

    # ------------------------------------------------------------------
    # Full-page OCR (single pass)
    # ------------------------------------------------------------------

    def _full_page_ocr(self, img, underlines: list) -> list:
        words = []
        for (box, text, confidence) in self._reader.readtext(img):
            if confidence < settings.min_confidence or not text.strip():
                continue
            x  = int(min(p[0] for p in box))
            y  = int(min(p[1] for p in box))
            x2 = int(max(p[0] for p in box))
            y2 = int(max(p[1] for p in box))
            ww = x2 - x
            wh = y2 - y
            words.append({
                "text":      text.strip(),
                "x":         x,
                "y":         y,
                "w":         ww,
                "h":         wh,
                "is_field":  False,
                "underline": self._is_underlined(x, y, ww, wh, underlines),
            })
        return words

    # ------------------------------------------------------------------
    # Table grid detection
    # ------------------------------------------------------------------

    def _detect_table_grid(self, binary, w, h):
        dil = np.ones((3, 3), np.uint8)

        # w//10 kernel catches thinner lines than the previous w//8
        h_kernel  = cv2.getStructuringElement(cv2.MORPH_RECT, (w // 10, 1))
        h_lines   = cv2.morphologyEx(binary, cv2.MORPH_OPEN, h_kernel)
        h_lines   = cv2.dilate(h_lines, dil, iterations=1)   # 1 instead of 2
        h_cnts, _ = cv2.findContours(h_lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        v_kernel  = cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 10))
        v_lines   = cv2.morphologyEx(binary, cv2.MORPH_OPEN, v_kernel)
        v_lines   = cv2.dilate(v_lines, dil, iterations=1)
        v_cnts, _ = cv2.findContours(v_lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        print(f"[TABLE DETECT] h_cnts={len(h_cnts)} v_cnts={len(v_cnts)} image={w}x{h}")

        if len(h_cnts) < 2:
            print("[TABLE DETECT] No horizontal lines — plain text mode")
            return [], []

        raw_ys = sorted(cv2.boundingRect(c)[1] for c in h_cnts)
        row_ys = self._merge_close(raw_ys, gap=10)

        col_xs = []
        if len(v_cnts) >= 2:
            raw_xs = sorted(cv2.boundingRect(c)[0] for c in v_cnts)
            col_xs = self._merge_close(raw_xs, gap=10)

        print(f"[TABLE DETECT] row_ys={row_ys}  col_xs={col_xs}")
        return row_ys, col_xs

    def _merge_close(self, values: list, gap: int) -> list:
        """Merge sorted integers that are within `gap` of each other (average them)."""
        if not values:
            return []
        merged = [values[0]]
        for v in values[1:]:
            if v - merged[-1] <= gap:
                merged[-1] = (merged[-1] + v) // 2
            else:
                merged.append(v)
        return merged

    # ------------------------------------------------------------------
    # Header row recovery
    # ------------------------------------------------------------------

    def _recover_header_row(self, all_words: list, row_ys: list, w: int) -> list:
        """
        When the table's top border is not detected, the header row ends up
        above row_ys[0].  If we find text there that spans the table width
        and has multiple x-clusters (i.e. looks like column headers), we
        insert a synthetic boundary above it so it becomes a proper first row.
        """
        if len(row_ys) < 2:
            return row_ys

        table_top = row_ys[0]

        # Estimate a typical row height from the first few intervals
        n         = min(4, len(row_ys) - 1)
        avg_row_h = (row_ys[n] - row_ys[0]) / n if n > 0 else 30

        # Candidate words: in the band just above the first detected line
        band_top  = max(0, table_top - int(avg_row_h * 1.8))
        candidate = [wd for wd in all_words
                     if band_top <= wd["y"] < table_top]

        if len(candidate) < 2:
            return row_ys

        x_min = min(wd["x"]             for wd in candidate)
        x_max = max(wd["x"] + wd["w"]   for wd in candidate)
        span  = x_max - x_min

        # Must span at least 35% of the image and have multiple x-clusters
        if span < w * 0.35:
            return row_ys

        sorted_xs  = sorted(wd["x"] for wd in candidate)
        big_gaps   = [b - a for a, b in zip(sorted_xs, sorted_xs[1:]) if b - a > w // 8]
        if not big_gaps:
            return row_ys

        new_top = max(0, min(wd["y"] for wd in candidate) - 4)
        print(f"[HEADER RECOVERY] Header row detected above y={table_top}; "
              f"inserting boundary at y={new_top}")
        return [new_top] + row_ys

    # ------------------------------------------------------------------
    # Table building — global column inference
    # ------------------------------------------------------------------

    def _build_table(self, tab_words: list, row_ys: list, col_xs: list, w: int):
        """
        Assign OCR words to (row, col) buckets using:
        - row_ys (detected horizontal lines) for row boundaries
        - global x-occupancy histogram for column boundaries
        """
        if col_xs and len(col_xs) >= 2:
            # Use detected vertical line positions directly
            col_boundaries = list(col_xs)
            if col_boundaries[0] > 10:
                col_boundaries = [0] + col_boundaries
            if col_boundaries[-1] < w - 10:
                col_boundaries = col_boundaries + [w]
        else:
            col_boundaries = self._infer_col_boundaries(tab_words, w)

        num_cols = max(1, len(col_boundaries) - 1)
        rows, row_heights_px = [], []

        for i in range(len(row_ys) - 1):
            y1 = row_ys[i]
            y2 = row_ys[i + 1]
            if y2 - y1 < 6:
                continue
            row_heights_px.append(y2 - y1)

            # Words whose vertical centre falls in [y1, y2)
            row_words = [
                wd for wd in tab_words
                if y1 <= wd["y"] + wd["h"] // 2 < y2
            ]

            row = [{"text": "", "is_field": False} for _ in range(num_cols)]
            for wd in sorted(row_words, key=lambda r: r["x"]):
                x_center = wd["x"] + wd["w"] // 2
                idx      = self._col_idx(x_center, col_boundaries)
                existing = row[idx]["text"]
                row[idx]["text"] = (
                    (existing + " " + wd["text"]).strip() if existing else wd["text"]
                )
            rows.append(row)

        col_widths_px = [
            col_boundaries[j + 1] - col_boundaries[j] for j in range(num_cols)
        ]
        return rows, col_widths_px, row_heights_px

    def _infer_col_boundaries(self, words: list, w: int) -> list:
        """
        Build an x-axis occupancy histogram from ALL table words and find
        clear gaps — those gaps become column separators.
        """
        if not words:
            return [0, w]

        occ = np.zeros(w, dtype=np.float32)
        for wd in words:
            x1 = max(0, wd["x"])
            x2 = min(w - 1, wd["x"] + wd["w"])
            occ[x1:x2 + 1] += 1.0

        # Smooth to bridge tiny intra-word gaps
        k   = max(3, w // 60)
        occ = np.convolve(occ, np.ones(k) / k, mode="same")

        # Find contiguous zero-runs wider than min_gap_w
        min_gap_w  = max(10, w // 18)
        boundaries = [0]
        in_gap     = False
        gap_start  = 0

        for x in range(w):
            if occ[x] < 0.3 and not in_gap:
                in_gap    = True
                gap_start = x
            elif occ[x] >= 0.3 and in_gap:
                in_gap = False
                if x - gap_start >= min_gap_w:
                    boundaries.append((gap_start + x) // 2)

        boundaries.append(w)

        # Guard: cap at 10 columns
        if len(boundaries) - 1 > 10:
            print("[COL INFER] Too many columns detected — falling back to single column")
            return [0, w]

        print(f"[COL INFER] {len(boundaries)-1} col(s): {boundaries}")
        return boundaries

    def _col_idx(self, x: int, boundaries: list) -> int:
        for i in range(len(boundaries) - 1):
            if boundaries[i] <= x < boundaries[i + 1]:
                return i
        return len(boundaries) - 2

    # ------------------------------------------------------------------
    # Pre/post-table column splitting
    # ------------------------------------------------------------------

    def _split_x_columns(self, words: list, w: int) -> list:
        """
        Split a word list into vertical column groups by finding large x-gaps.
        Returns a list of word-lists; falls back to [words] if no gap is found.
        """
        if not words:
            return [words]

        occ = np.zeros(w, dtype=np.float32)
        for wd in words:
            x1 = max(0, wd["x"])
            x2 = min(w - 1, wd["x"] + wd["w"])
            occ[x1:x2 + 1] += 1.0

        k   = max(3, w // 80)
        occ = np.convolve(occ, np.ones(k) / k, mode="same")

        # Use a larger minimum gap here — we only split on real column breaks
        min_gap_w  = max(30, w // 8)
        splits     = []
        in_gap     = False
        gap_start  = 0

        for x in range(w):
            if occ[x] < 0.3 and not in_gap:
                in_gap    = True
                gap_start = x
            elif occ[x] >= 0.3 and in_gap:
                in_gap = False
                if x - gap_start >= min_gap_w:
                    splits.append((gap_start + x) // 2)

        if not splits:
            return [words]

        boundaries = [0] + splits + [w]
        groups     = [[] for _ in range(len(boundaries) - 1)]
        for wd in words:
            x_center = wd["x"] + wd["w"] // 2
            idx      = self._col_idx(x_center, boundaries)
            groups[idx].append(wd)

        groups = [g for g in groups if g]
        return groups if len(groups) >= 2 else [words]

    # ------------------------------------------------------------------
    # Underline detection
    # ------------------------------------------------------------------

    def _detect_underlines(self, binary, w: int) -> list:
        h_kernel  = cv2.getStructuringElement(cv2.MORPH_RECT, (w // 10, 1))
        h_lines   = cv2.morphologyEx(binary, cv2.MORPH_OPEN, h_kernel)
        cnts, _   = cv2.findContours(h_lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        result = []
        for cnt in cnts:
            ux, uy, uw, _ = cv2.boundingRect(cnt)
            if w // 10 <= uw <= w * 2 // 3:
                result.append((ux, uy, uw))
        return result

    def _is_underlined(self, wx, wy, ww, wh, underlines) -> bool:
        bottom = wy + wh
        for (ux, uy, uw) in underlines:
            if abs(uy - bottom) <= 8 and min(wx + ww, ux + uw) - max(wx, ux) > ww * 0.4:
                return True
        return False

    # ------------------------------------------------------------------
    # Placeholder injection
    # ------------------------------------------------------------------

    def _process_element(self, elem: dict, mappings: list) -> dict:
        elem = elem.copy()
        if elem["type"] == "text":
            elem["words"] = [self._replace_word(w, mappings) for w in elem["words"]]
        elif elem["type"] == "text_columns":
            elem["columns"] = [
                [self._replace_word(w, mappings) for w in col]
                for col in elem["columns"]
            ]
        elif elem["type"] == "table":
            elem["rows"] = [
                [self._replace_cell(c, mappings) for c in row]
                for row in elem["rows"]
            ]
        return elem

    def _replace_word(self, word, mappings):
        word = word.copy()
        word["text"], word["is_field"] = self._apply(word["text"], mappings)
        return word

    def _replace_cell(self, cell, mappings):
        cell = cell.copy()
        cell["text"], cell["is_field"] = self._apply(cell["text"], mappings)
        return cell

    def _apply(self, text, mappings):
        is_field = False
        for m in mappings:
            pattern  = re.compile(re.escape(m["word"].strip()), re.IGNORECASE)
            new_text = pattern.sub("{{" + m["replacement"] + "}}", text)
            if new_text != text:
                text     = new_text
                is_field = True
        return text, is_field
