#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
大学配布の時間割PDFから、指定した学科の授業一覧をCSVに変換するスクリプト。

フォルダ構成(スクリプトと同じ場所に置く):
    input/   ← ここにPDFファイルを置く(複数可)
    output/  ← 変換結果のCSVがここに出力される(無ければ自動作成)

使い方:
    python3 pdf_to_courses_csv.py
    python3 pdf_to_courses_csv.py --input input --output output --depts 情シ 共通
    python3 pdf_to_courses_csv.py --exclude-prefix 再・

必要なもの:
    pip install pdfplumber

出力CSVの列:
    授業名, 学期, 曜日, 限

処理の流れ:
    1. PDFの表から、1科目ずつの行を取り出す        (extract_entries)
    2. 空欄の学期を直前の行の値で埋める             (fill_blank_terms)
    3. 学科・除外条件・学期で絞り、学期ごとに展開する (build_course_list)
    4. CSVに書き出す                                 (write_csv)

読み取りの仕組み:
    学科・曜日・限は、表のセルの値ではなく文字の座標(位置)から判定する。
    このPDFは学科・曜日・限のラベルが縦長の結合セルになっており、
    セルの値からでは行との対応が取れないため。

    表のヘッダー行が想定(EXPECTED_HEADER)と違う場合は、誤変換を避けるため
    その場で処理を止め、実際のヘッダーを表示する。

    科目ごとの罫線が少ないPDFでは、1つのセルに複数科目が入る。
    その場合は講義コード列などの縦位置で科目を分ける。
"""

import argparse
import csv
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, replace
from typing import Optional

import pdfplumber

# ---------------- 設定(ここを変えれば挙動が変わる) ----------------
INPUT_DIR = "input"                 # PDFを置くフォルダ
OUTPUT_DIR = "output"               # CSVの出力先
TARGET_DEPTS = ["情シ", "共通"]     # 取り出す学科
EXCLUDE_PREFIXES = ["再・"]         # この文字で始まる科目名は除外(再履修クラス)
# ---------------------------------------------------------------------

# ---------------- PDFの形式に関する定数 ----------------
KNOWN_DEPTS = ["環創", "環経", "社メ", "情シ", "デ科", "共通"]
DAY_LABELS = ["月", "火", "水", "木", "金", "土"]
PERIOD_LABELS = ["1", "2", "3", "4", "5"]

# 表の列の位置(0始まり)。ヘッダー行のx座標範囲を、座標判定に使う。
COLUMN_INDEX = {
    "dept": 0,
    "day": 1,
    "period": 2,
    "term": 3,
    "name": 6,
    "code": 8,     # 講義コード(1科目につき1行。複数科目が入るセルの分割に使う)
    "target": 10,  # 受講対象(講義コードが無い科目の区切りに補助的に使う)
}

# 照合する期待ヘッダー(先頭9列。教室以降は使わないので見ない)
EXPECTED_HEADER = ["学科", "曜", "限", "学期", "年", "クラス", "科目名", "担当者", "講義コード"]

# PDFの「学期」表記 → システム上の学期番号(1〜4)。
# 前期・後期のように2つの学期にまたがるものは、複数の番号に展開する。
# ここに無い表記(集中など)は対象外として無視する。
TERM_MAP = {
    "前期前": [1],
    "前期後": [2],
    "後期前": [3],
    "後期後": [4],
    "前期":   [1, 2],
    "後期":   [3, 4],
}

# ---------------- 座標判定の許容幅(単位はpt) ----------------
COLUMN_TOLERANCE = 1       # 列のx範囲の左右の許容
LABEL_TOLERANCE = 1        # ラベルが行の上端より少し下にあっても、その行のものとみなす幅
SAME_LINE_TOLERANCE = 1.5  # この幅以内の縦位置は、同じ行の目印とみなす
BAND_MARGIN = 0.5          # 科目の境界は、次の科目の目印の少し手前にする
FOOTER_MARGIN = 40         # ページ下端からこの幅は、フッター(ページ番号など)として無視する

# ---------------- 集計用の除外理由 ----------------
SKIP_OTHER_DEPT = "他学科"
SKIP_NO_NAME = "科目名なし"
SKIP_EXCLUDED = "除外接頭辞"
SKIP_NO_TERM = "学期対象外(集中など)"
SKIP_NO_SLOT = "曜日・限が判定不可"
SKIP_DUPLICATE = "重複"
SKIP_REASONS = [SKIP_OTHER_DEPT, SKIP_NO_NAME, SKIP_EXCLUDED,
                SKIP_NO_TERM, SKIP_NO_SLOT, SKIP_DUPLICATE]


class HeaderMismatch(Exception):
    """表のヘッダーが想定と違うときに投げる。"""


@dataclass
class Entry:
    """PDFの表から取り出した、1科目ぶんの情報。"""
    dept: Optional[str]
    day: Optional[str]
    period: Optional[str]
    term: Optional[str]
    name: str


@dataclass
class Position:
    """いま読んでいる位置の学科・曜日・限。ページや表をまたいで引き継ぐ。"""
    dept: Optional[str] = None
    day: Optional[str] = None
    period: Optional[str] = None

    def move_to(self, labels, top):
        """縦位置 top より上にある、最も近いラベルに更新する。"""
        self.dept = latest_label(labels["dept"], top, self.dept)
        self.day = latest_label(labels["day"], top, self.day)
        self.period = latest_label(labels["period"], top, self.period)


# ======================================================================
# 文字列の整形
# ======================================================================

def clean_name(name):
    """
    科目名セル内の改行を処理する。
    改行の前後が両方とも半角英数字の場合はスペースを入れて繋げる(英語の単語区切り)。
    それ以外はスペースを入れずに繋げる(日本語の単語途中の折り返し)。
    """
    if name is None:
        return ""

    def join_at_newline(m):
        left, right = m.group(1), m.group(2)
        if re.match(r"[A-Za-z0-9]", left) and re.match(r"[A-Za-z0-9]", right):
            return left + " " + right
        return left + right

    joined = re.sub(r"(.)\n(.)", join_at_newline, name)
    joined = joined.replace("\n", "")
    joined = re.sub(r"[ \t]+", " ", joined)
    return joined.strip()


def join_words_by_line(words):
    """語を縦位置ごとの行にまとめ、行の中は空白区切り、行どうしは改行で繋ぐ。"""
    lines = {}
    for w in words:
        lines.setdefault(round(w["top"], 1), []).append(w)
    return "\n".join(
        " ".join(w["text"] for w in sorted(line, key=lambda w: w["x0"]))
        for _, line in sorted(lines.items())
    )


def column_text(words, x_range, top, bottom):
    """指定した列・縦範囲の文字を空白区切りで繋げる。無ければ None。"""
    in_range = words_in_column(words, x_range, top, bottom)
    ordered = sorted(in_range, key=lambda w: (w["top"], w["x0"]))
    return " ".join(w["text"] for w in ordered) or None


# ======================================================================
# 座標の取得(列の範囲・ラベル)
# ======================================================================

def column_x_range(table, col_index):
    """表のヘッダー行から、指定した列のx座標範囲を取得する。"""
    header_cells = table.rows[0].cells
    if len(header_cells) <= col_index or header_cells[col_index] is None:
        return None
    x0, _, x1, _ = header_cells[col_index]
    return x0, x1


def column_ranges(table):
    """COLUMN_INDEX の各列について、x座標範囲を取得する。"""
    return {key: column_x_range(table, index) for key, index in COLUMN_INDEX.items()}


def words_in_column(words, x_range, top=float("-inf"), bottom=float("inf")):
    """指定した列(x範囲)・縦範囲にある語を返す。縦範囲は語の中心位置で判定する。"""
    if x_range is None:
        return []
    x_min, x_max = x_range
    return [w for w in words
            if x_min - COLUMN_TOLERANCE <= w["x0"] <= x_max + COLUMN_TOLERANCE
            and top <= (w["top"] + w["bottom"]) / 2 < bottom]


def chars_in_column(page, x_range):
    """指定した列(x範囲)にある文字を返す。"""
    if x_range is None:
        return []
    x_min, x_max = x_range
    return [c for c in page.chars
            if x_min - COLUMN_TOLERANCE <= c["x0"] <= x_max + COLUMN_TOLERANCE]


def find_dept_labels(page, x_range):
    """
    学科名(2文字)のラベルの位置を集める。
    同じ縦位置にある文字をまとめて2文字にしてから、既知の学科名と照合する。
    戻り値: [(top, '情シ'), ...] を top昇順で返す
    """
    lines = {}
    for c in chars_in_column(page, x_range):
        lines.setdefault(round(c["top"], 1), []).append(c)

    labels = []
    for top, chars in lines.items():
        text = "".join(c["text"] for c in sorted(chars, key=lambda c: c["x0"]))
        if text in KNOWN_DEPTS:
            labels.append((top, text))
    return sorted(labels, key=lambda label: label[0])


def find_char_labels(page, x_range, allowed):
    """
    1文字のラベル(曜日、時限)の位置を集める。
    戻り値: [(top, '火'), ...] を top昇順で返す
    """
    labels = [(c["top"], c["text"]) for c in chars_in_column(page, x_range)
              if c["text"] in allowed]
    return sorted(labels, key=lambda label: label[0])


def latest_label(labels, row_top, current):
    """row_top より上にある最も近いラベルを返す(無ければ current のまま)。"""
    for label_top, label in labels:
        if label_top > row_top + LABEL_TOLERANCE:
            break
        current = label
    return current


# ======================================================================
# 表の読み取り
# ======================================================================

def check_header(header_row, page_no):
    """ヘッダー行の先頭の列が EXPECTED_HEADER と一致するか確認する。"""
    cells = (header_row or [])[:len(EXPECTED_HEADER)]
    actual = [re.sub(r"\s+", "", cell or "") for cell in cells]
    if actual != EXPECTED_HEADER:
        raise HeaderMismatch(
            f"{page_no}ページ目の表ヘッダーが想定と違います。\n"
            f"  想定: {EXPECTED_HEADER}\n"
            f"  実際: {actual}\n"
            "PDFの列の並びや表記が変わった可能性があります。"
            "このスクリプトの COLUMN_INDEX と EXPECTED_HEADER を見直してください。"
        )


def find_course_starts(words, top, bottom, cols):
    """
    セル内の各科目の先頭の縦位置を返す。
    講義コード列は1科目につき1行なので、その位置を使う。
    講義コードが無い科目のため、受講対象列の「対象[…]」の位置も加える。
    """
    tops = [w["top"] for w in words_in_column(words, cols["code"], top, bottom)]
    tops += [w["top"] for w in words_in_column(words, cols["target"], top, bottom)
             if w["text"].startswith("対象[")]

    starts = []
    for t in sorted(tops):
        if not starts or t - starts[-1] > SAME_LINE_TOLERANCE:
            starts.append(t)
    return starts


def split_names(words, cell, fallback_name, cols):
    """
    科目名セルに複数の科目が入っている場合、科目ごとの名前のリストに分ける。
    (罫線が少ないPDFでは、複数科目が1つのセルにまとまって読み取られるため)
    cell は (上端, 下端)。科目の先頭が1つ以下なら、分割せず fallback_name を返す。
    """
    if cell is None or cols["code"] is None or cols["name"] is None:
        return [fallback_name]
    top, bottom = cell

    starts = find_course_starts(words, top, bottom, cols)
    if len(starts) < 2:
        return [fallback_name]

    # 各科目の範囲: 最初の科目はセルの上端から、以降は自分の先頭の少し手前から
    bounds = [top] + [t - BAND_MARGIN for t in starts[1:]] + [bottom]
    name_words = words_in_column(words, cols["name"], top, bottom)
    names = []
    for lo, hi in zip(bounds[:-1], bounds[1:]):
        band = [w for w in name_words if lo <= w["top"] < hi]
        names.append(clean_name(join_words_by_line(band)))
    return names


def read_framed_rows(words, table, rows, cols, labels, position):
    """表として検出された行を、1科目ずつの Entry にして返す(ヘッダー行は除く)。"""
    name_index = COLUMN_INDEX["name"]
    entries = []
    for row_obj, row in zip(table.rows, rows):
        if row and row[COLUMN_INDEX["dept"]] == EXPECTED_HEADER[0]:
            continue
        if row_obj.bbox is None:
            continue

        position.move_to(labels, row_obj.bbox[1])

        name_cell = row_obj.cells[name_index] if len(row_obj.cells) > name_index else None
        cell = (name_cell[1], name_cell[3]) if name_cell is not None else None
        names = split_names(words, cell, clean_name(row[name_index]), cols)

        term = row[COLUMN_INDEX["term"]]
        entries += [Entry(position.dept, position.day, position.period, term, name)
                    for name in names]
    return entries


def read_unframed_last_row(page, words, table, cols, labels, position):
    """
    表の下端の罫線が欠けていて、最終行が表として検出されない場合の補完。
    表の下端より下にある講義コードを手がかりに、最終行を組み立てる。
    """
    table_bottom = table.bbox[3]
    codes = words_in_column(words, cols["code"], table_bottom, page.height - FOOTER_MARGIN)
    if not codes:
        return []
    last_bottom = max(w["bottom"] for w in codes) + 1

    position.move_to(labels, table_bottom)

    name_words = words_in_column(words, cols["name"], table_bottom, last_bottom)
    fallback_name = clean_name(join_words_by_line(name_words))
    names = split_names(words, (table_bottom, last_bottom), fallback_name, cols)
    term = column_text(words, cols["term"], table_bottom, last_bottom)
    return [Entry(position.dept, position.day, position.period, term, name)
            for name in names]


def read_table(page, words, table, page_no, position):
    """1つの表から Entry の一覧を取り出す。"""
    rows = table.extract()
    check_header(rows[0], page_no)

    cols = column_ranges(table)
    labels = {
        "dept": find_dept_labels(page, cols["dept"]),
        "day": find_char_labels(page, cols["day"], DAY_LABELS),
        "period": find_char_labels(page, cols["period"], PERIOD_LABELS),
    }

    entries = read_framed_rows(words, table, rows, cols, labels, position)
    entries += read_unframed_last_row(page, words, table, cols, labels, position)
    return entries


def extract_entries(pdf_path):
    """PDF全ページの表から、1科目ずつの Entry を取り出す。"""
    entries = []
    position = Position()
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            words = page.extract_words()
            for table in page.find_tables():
                entries += read_table(page, words, table, page_no, position)
    return entries


# ======================================================================
# 授業一覧への変換
# ======================================================================

def fill_blank_terms(entries):
    """結合セルで空欄になっている学期を、直前の行の値で埋める。"""
    filled = []
    last_term = None
    for entry in entries:
        if entry.term in (None, ""):
            entry = replace(entry, term=last_term)
        else:
            last_term = entry.term
        filled.append(entry)
    return filled


def resolve_terms(term_text):
    """PDFの学期表記を、システム上の学期番号のリストに変換する。"""
    if term_text is None:
        return []
    return TERM_MAP.get(term_text.strip(), [])


def skip_reason(entry, depts, exclude_prefixes):
    """取り込まない科目ならその理由を、取り込むなら None を返す。"""
    if entry.dept not in depts:
        return SKIP_OTHER_DEPT
    if not entry.name:
        return SKIP_NO_NAME
    if any(entry.name.startswith(prefix) for prefix in exclude_prefixes):
        return SKIP_EXCLUDED
    if not resolve_terms(entry.term):
        return SKIP_NO_TERM
    if not entry.day or not entry.period:
        return SKIP_NO_SLOT
    return None


def build_course_list(entries, depts, exclude_prefixes):
    """
    指定学科の科目から (授業名, 学期, 曜日, 限) の一覧を作る。重複は除く。
    戻り値: (一覧, 除外理由ごとの件数)
    """
    skipped = Counter()
    seen = set()
    courses = []
    for entry in entries:
        reason = skip_reason(entry, depts, exclude_prefixes)
        if reason:
            skipped[reason] += 1
            continue
        for term in resolve_terms(entry.term):
            course = (entry.name, term, entry.day, entry.period)
            if course in seen:
                skipped[SKIP_DUPLICATE] += 1
                continue
            seen.add(course)
            courses.append(course)
    return courses, skipped


# ======================================================================
# 入出力
# ======================================================================

def write_csv(csv_path, courses):
    """授業一覧をCSVに書き出す(Excelで開けるようBOM付きUTF-8)。"""
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["授業名", "学期", "曜日", "限"])
        writer.writerows(courses)


def process_pdf(pdf_path, csv_path, depts, exclude_prefixes):
    """1つのPDFを読み込み、CSVに変換して、件数を表示する。"""
    print(f"PDFを読み込み中: {pdf_path}")
    entries = fill_blank_terms(extract_entries(pdf_path))
    courses, skipped = build_course_list(entries, depts, exclude_prefixes)
    write_csv(csv_path, courses)

    print(f"  読み取った行数: {len(entries)}")
    for reason in SKIP_REASONS:
        print(f"  {reason}: {skipped[reason]}")
    print(f"  出力件数(学期展開後): {len(courses)}(学科: {'・'.join(depts)})")
    print(f"  出力しました: {csv_path}")


def parse_args():
    parser = argparse.ArgumentParser(description="時間割PDFを授業一覧CSVに変換する")
    parser.add_argument("--input", default=INPUT_DIR,
                        help=f"PDFのフォルダ(既定: {INPUT_DIR})")
    parser.add_argument("--output", default=OUTPUT_DIR,
                        help=f"CSVの出力先(既定: {OUTPUT_DIR})")
    parser.add_argument("--depts", nargs="+", default=TARGET_DEPTS,
                        help=f"取り出す学科(既定: {' '.join(TARGET_DEPTS)})")
    parser.add_argument("--exclude-prefix", nargs="*", default=EXCLUDE_PREFIXES,
                        help=f"この文字で始まる科目名を除外(既定: {' '.join(EXCLUDE_PREFIXES)})")
    return parser.parse_args()


def main():
    args = parse_args()

    if not os.path.isdir(args.input):
        print(f"「{args.input}」フォルダが見つかりません。作成してPDFを置くか、--input で指定してください。")
        sys.exit(1)

    pdf_files = sorted(f for f in os.listdir(args.input) if f.lower().endswith(".pdf"))
    if not pdf_files:
        print(f"「{args.input}」フォルダの中にPDFファイルが見つかりませんでした。")
        sys.exit(1)

    os.makedirs(args.output, exist_ok=True)

    for pdf_name in pdf_files:
        pdf_path = os.path.join(args.input, pdf_name)
        csv_path = os.path.join(args.output, os.path.splitext(pdf_name)[0] + ".csv")
        try:
            process_pdf(pdf_path, csv_path, args.depts, args.exclude_prefix)
        except HeaderMismatch as e:
            print(f"[停止] {pdf_name}\n{e}")
            sys.exit(2)
        print("-" * 40)


if __name__ == "__main__":
    main()
