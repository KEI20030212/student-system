# utils/report_guard.py
"""
授業報告書の品質ガード・テンプレート処理・保護者向け表現変換モジュール（フェーズ1・案A確定版）
- 2枠テンプレート初期入力 ＋ 保存時の見出し自動削除（出力2）
- 入力欄ごとの警告分離（各入力欄のすぐ上に警告を表示可能）
- 必須ブロックなし（すべて警告＋確認チェックで保存可）
- 既存の授業記録スプレッドシート（24列 A〜X）と完全互換
"""

import difflib
import re
import pandas as pd

# ==========================================================
# 1. LINE・メール共通の出力見出し定数
# ==========================================================
REPORT_HEADING_ADVICE = "🗣️ 【学習アドバイス】"
REPORT_HEADING_PARENT = "📢 【本日の様子・ご連絡事項】"
REPORT_HEADING_TRIAL_ADVICE = "🗣️ 【本日の輝いていた点】"
REPORT_HEADING_TRIAL_PARENT = "📢 【今後の課題・ご提案】"

# ==========================================================
# 2. 入力テンプレート定義（S評価ログ分析ベース・案A確定）
# ==========================================================
ADVICE_HEADER_TOPIC = "【本日扱った内容と課題】"
ADVICE_HEADER_TIP = "【具体的な解き方・覚え方のコツ】"
ADVICE_HEADER_HW = "【宿題・今後の演習で意識すること】"

ADVICE_HEADERS = [
    ADVICE_HEADER_TOPIC,
    ADVICE_HEADER_TIP,
    ADVICE_HEADER_HW,
]

ADVICE_TEMPLATE = (
    f"{ADVICE_HEADER_TOPIC}\n\n"
    f"{ADVICE_HEADER_TIP}\n\n"
    f"{ADVICE_HEADER_HW}\n"
)

PARENT_HEADER_DONE = "【本日の内容とできたこと・様子】"
PARENT_HEADER_PLAN = "【課題と今後の進め方（塾での方針）】"

PARENT_HEADERS = [
    PARENT_HEADER_DONE,
    PARENT_HEADER_PLAN,
]

PARENT_MSG_TEMPLATE = (
    f"{PARENT_HEADER_DONE}\n\n"
    f"{PARENT_HEADER_PLAN}\n"
)

# 入力画面に表示する言い換え辞典（折りたたみ用）
REPHRASE_GUIDE_MARKDOWN = """
- ❌ **集中力がない／サボり** → ⭕ 後半やや疲れが見られたため、区切りを入れて切り替えました
- ❌ **もったいない／ケアレスミスばかり** → ⭕ 解法は理解できており、見直し手順の定着で大きく伸びる段階です
- ❌ **家で頑張ってください（丸投げ）** → ⭕ 次回授業の冒頭で基礎演習を組み込み、塾でも徹底フォローします
- ❌ **〜しよう／〜だね！／〜だ。（タメ口）** → ⭕ 〜しましょう／〜でした。（**です・ます調で統一**）
- 💡 **本音・実務指示（ページ数・小テスト番号等）** → 非公開の **「🔒 次回への引継ぎ事項」** へ書いてください
""".strip()

# ==========================================================
# 3. 出力側（LINE・メール共通）プルダウン4項目の自動言い換え
#    ※スプレッドシートの集計値は変更せず、送信文面だけ柔らかく変換
# ==========================================================
CONCENTRATION_PARENT_MAP = {
    "集中できない": "集中を保つのがやや難しい場面あり",
    "ムラあり": "集中に波が見られた",
}

REACTION_PARENT_MAP = {
    "放置しようとした": "解き直しに少し腰が重かった（声かけで実施）",
    "すぐに答えを見たがった": "ヒントや解答を早めに確認したがる傾向あり",
}

HW_REASON_PARENT_MAP = {
    "時間管理(サボり・多忙)": "ご家庭での学習時間の確保が難しかった",
}

HW_FIX_PARENT_MAP = {
    "再約束(マインドセット)": "取り組みタイミングを一緒に再確認",
}


def format_concentration_for_parent(raw_val: str) -> str:
    val = str(raw_val or "").strip()
    if val.lower() == "nan":
        return ""
    return CONCENTRATION_PARENT_MAP.get(val, val)


def format_reaction_for_parent(raw_val: str) -> str:
    val = str(raw_val or "").strip()
    if val.lower() == "nan":
        return ""
    return REACTION_PARENT_MAP.get(val, val)


def format_hw_reason_for_parent(raw_val: str) -> str:
    val = str(raw_val or "").strip()
    if val.lower() == "nan":
        return ""
    converted = HW_REASON_PARENT_MAP.get(val, val)
    return converted.replace("その他: ", "").replace("その他:", "").strip()


def format_hw_fix_for_parent(raw_val: str) -> str:
    val = str(raw_val or "").strip()
    if val.lower() == "nan":
        return ""
    converted = HW_FIX_PARENT_MAP.get(val, val)
    return converted.replace("その他: ", "").replace("その他:", "").strip()


# ==========================================================
# 4. 生徒マスタの「保護者配慮メモ」安全取得ヘルパー
# ==========================================================
CARE_NOTE_COL_CANDIDATES = (
    "保護者配慮メモ",
    "配慮メモ",
    "保護者メモ",
    "保護者注意点",
    "保護者対応メモ",
)


def get_parent_care_note(student_df: pd.DataFrame, student_id: str = "", student_name: str = "") -> str:
    """
    生徒マスタから保護者配慮メモを取得する。
    列がまだ追加されていなくてもエラーにならず空文字を返す安全設計。
    """
    if student_df is None or student_df.empty:
        return ""

    target_col = None
    for col in CARE_NOTE_COL_CANDIDATES:
        if col in student_df.columns:
            target_col = col
            break
    if not target_col:
        return ""

    matched = pd.DataFrame()
    sid_str = str(student_id or "").strip()
    if sid_str and sid_str not in ("NEW", "TRIAL") and "生徒ID" in student_df.columns:
        matched = student_df[student_df["生徒ID"].astype(str).str.strip() == sid_str]

    if matched.empty and student_name:
        name_col = "生徒名" if "生徒名" in student_df.columns else ("名前" if "名前" in student_df.columns else None)
        if name_col:
            norm_target = re.sub(r"[\s\u3000]+", "", str(student_name).strip())
            matched = student_df[
                student_df[name_col].astype(str).apply(lambda x: re.sub(r"[\s\u3000]+", "", x.strip())) == norm_target
            ]

    if matched.empty:
        return ""

    raw = matched.iloc[0].get(target_col, "")
    if pd.isna(raw):
        return ""
    val = str(raw).strip()
    if val.lower() in ("", "nan", "none", "-"):
        return ""
    return val


# ==========================================================
# 5. テンプレート抽出・見出し自動削除（出力2）
# ==========================================================
def extract_template_sections(text: str, headers: list[str]) -> dict[str, str]:
    """テンプレート内の各【...】見出しに紐づく本文を辞書で返す"""
    raw = str(text or "")
    sections = {}
    for idx, h in enumerate(headers):
        pos = raw.find(h)
        if pos == -1:
            sections[h] = ""
            continue
        start = pos + len(h)
        next_positions = [raw.find(nh, start) for nh in headers[idx + 1:] if raw.find(nh, start) != -1]
        end = min(next_positions) if next_positions else len(raw)
        body = raw[start:end].strip()
        body = re.sub(r"^[:：]\s*", "", body).strip()
        sections[h] = body
    return sections


def strip_template_headers(text: str, headers: list[str]) -> str:
    """
    保存用テキスト生成（出力2）：
    【...】の見出し行だけを削除し、自然な段落文章に整形する。
    - 見出しのすぐ右に続けて本文を書いた場合でも本文は残す
    - 見出ししか残っていない（実質未入力）場合は空文字 "" を返す
    """
    raw = str(text or "")
    if not raw.strip():
        return ""

    cleaned_lines = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        for h in headers:
            if stripped == h:
                stripped = ""
                break
            if stripped.startswith(h):
                remainder = stripped[len(h):].strip()
                stripped = re.sub(r"^[:：]\s*", "", remainder).strip()
                break

        if stripped:
            cleaned_lines.append(stripped)

    return "\n".join(cleaned_lines).strip()


def combine_split_sections(parts: list[str]) -> str:
    """互換用：空でない枠だけを改行結合する"""
    cleaned = [str(p or "").strip() for p in parts if str(p or "").strip()]
    return "\n".join(cleaned)


# ==========================================================
# 6. 品質チェック辞書（実ログ分析ベース・誤検知回避パターン付き）
# ==========================================================
NG_PATTERN_RULES = [
    (r"サボ", "サボり", "「学習ペースが乱れていた」「切り替えに時間がかかった」など客観表現へ"),
    (r"やる気がない|やる気が見えない", "やる気がない", "「やや疲れが見られた」「取り組み始めに時間がかかった」へ"),
    (r"ダメ", "ダメ", "「まだ定着途中」「伸びしろがある」へ"),
    (r"無理(?!をせず|せず|なく|のない)", "無理", "「現時点では難度が高かった」「基礎から段階を踏む必要がある」へ"),
    (r"全然できない|全くできない|まったくできない", "全然できない", "「基礎パターンの反復が必要な段階」へ"),
    (r"勿体無|もったいな", "もったいない", "「ここを押さえれば一気に得点アップできる（伸びしろ）」へ"),
    (r"叩き込|たたき込", "叩き込む", "「基礎から丁寧に反復指導した」へ"),
    (r"放置(?!せず|しない|してきても)", "放置", "「解き直しまで手が回っていなかった」へ"),
    (r"逃げず|逃げ始め|逃げている", "逃げる", "「難しい問題に戸惑う場面もあったが一緒に取り組んだ」へ"),
    (r"最悪|ひどい", "強い否定語", "感情的な評価は避け、具体的な事実や点数のみで表現してください"),
    (r"ヤバ|やば", "ヤバい", "「早めの対策が必要」「重点的に復習したい」へ"),
    (r"(?:（|\()?\s*笑\s*(?:）|\))?(?![顔いっう])", "笑（ネット表現）", "保護者向け報告書では削除してください"),
]

COMMON_TYPO_RULES = [
    (r"大門", "大門 → 「大問」の変換ミスの可能性があります"),
    (r"感じ(?:の)?テスト|感じテスト", "感じテスト → 「漢字テスト」の変換ミスの可能性があります"),
    (r"万店", "万店 → 「満点」の変換ミスの可能性があります"),
    (r"けさんミス", "けさんミス → 「計算ミス」の誤字の可能性があります"),
    (r"ぢゅご", "ぢゅご → 「主語」の誤字の可能性があります"),
    (r"普段どうり", "普段どうり → 「普段通り」の誤字の可能性があります"),
    (r"きそりょく", "きそりょく → 「基礎力」へ漢字変換してください"),
    (r"一門一門", "一門一門 → 「一問一問」の変換ミスの可能性があります"),
    (r"求めれる", "求めれる → 「求められる」が自然です"),
    (r"答えれる", "答えれる → 「答えられる」が自然です"),
    (r"問題文いついて", "問題文いついて → 「問題文について」の誤字の可能性があります"),
    (r"内心(?=(?:点|が|を|と|なら|は))", "内心 → 成績の意味なら「内申」の変換ミスの可能性があります"),
]

SUBJECT_TYPO_RULES = {
    "数学": [
        (r"掃除", "掃除 → 数学では「相似」の変換ミスの可能性があります"),
        (r"錯覚", "錯覚 → 図形では「錯角」の変換ミスの可能性があります"),
        (r"移行(?!し|でき)", "移行 → 方程式では「移項」の変換ミスの可能性があります"),
        (r"面積費", "面積費 → 「面積比」の変換ミスの可能性があります"),
    ],
    "英語": [
        (r"関節疑問文", "関節疑問文 → 「間接疑問文」の変換ミスの可能性があります"),
        (r"疑問視", "疑問視 → 「疑問詞」の変換ミスの可能性があります"),
        (r"分子", "分子 → 英語文法では「分詞」の変換ミスの可能性があります"),
        (r"動詞の原型|原型に", "原型 → 英語文法では「原形」の変換ミスの可能性があります"),
    ],
    "国語": [
        (r"装飾語", "装飾語 → 国語文法では「修飾語」の変換ミスの可能性があります"),
    ],
}

CASUAL_ENDING_PATTERN = re.compile(
    r"(?<!しま)(?:しよう|いこう|行こう|頑張ろう|がんばろう|取り組もう|みよう|見よう|"
    r"気をつけよう|意識しよう|徹底しよう|確認しよう|解こう|直そう|覚えよう|書こう|考えよう|作ろう|復習しよう|目指そう|"
    r"頑張れ|がんばって|頑張って|だった|である|すること|おくこと|注意する|覚えておく|"
    r"たね|だね|るよ|だよ|てね|ってね|してね)"
    r"(?=[。！!？?\n]|$)"
)

LOW_VALUE_ONLY_TEXTS = {
    "特になし", "特になし。", "なし", "なし。", "頑張りました", "頑張りました。",
    "よく頑張りました", "よく頑張りました。", "よくできました", "よくできました。",
    "問題なし", "問題なし。", "特に問題なし", "特に問題なし。",
}


def _normalize_compare_text(text: str) -> str:
    return re.sub(r"[\s\u3000、。,.・!！?？\n]+", "", str(text or ""))


def _is_similar(text_a: str, text_b: str, threshold: float = 0.85, min_len: int = 20) -> bool:
    norm_a = _normalize_compare_text(text_a)
    norm_b = _normalize_compare_text(text_b)
    if len(norm_a) < min_len or len(norm_b) < min_len:
        return False
    return difflib.SequenceMatcher(None, norm_a, norm_b).ratio() >= threshold


def _check_single_box_text(text: str, subject: str = "") -> list[str]:
    """1つの入力欄テキストに対して NG表現・誤字・タメ口をチェックする"""
    warnings = []
    if not text:
        return warnings

    # 1. NGワード検知（言い換え提案つき）
    for pattern, label, suggestion in NG_PATTERN_RULES:
        if re.search(pattern, text):
            warnings.append(f"🚨 NG表現「{label}」 → {suggestion}")

    # 2. 塾あるある誤字・変換ミス検知
    for pattern, msg in COMMON_TYPO_RULES:
        if re.search(pattern, text):
            warnings.append(f"誤字・表記チェック：{msg}")

    for pattern, msg in SUBJECT_TYPO_RULES.get(str(subject or "").strip(), []):
        if re.search(pattern, text):
            warnings.append(f"誤字・表記チェック（{subject}）：{msg}")

    # 3. タメ口・常体文末検知
    casual_hits = CASUAL_ENDING_PATTERN.findall(text)
    if casual_hits:
        sample = " / ".join(dict.fromkeys([h.strip() for h in casual_hits]))[:40]
        warnings.append(f"口調チェック：タメ口・常体（{sample}）が含まれています。「です・ます調」への統一がおすすめです。")

    return warnings


# ==========================================================
# 7. メイン品質チェック関数（入力欄ごとに警告を分離して返す）
# ==========================================================
def evaluate_report_quality_by_field(
    advice_raw: str,
    parent_raw: str,
    subject: str = "",
    is_trial: bool = False,
    has_next_hw: bool = False,
    has_low_quiz: bool = False,
    has_hw_unmet: bool = False,
    last_advice: str = "",
    last_parent_msg: str = "",
    peer_reports: list[dict] | None = None,
    is_group_class: bool = False,
) -> dict:
    """
    入力欄ごとに整形テキストと警告リストを分離して返す。
    - advice_warnings : 「学習アドバイス」欄のすぐ上に出す警告
    - parent_warnings : 「本日の様子・ご連絡事項」欄のすぐ上に出す警告
    - common_warnings : 両欄にまたがる警告（欄同士の丸コピーなど）
    - all_warnings    : 全警告の結合リスト（確認チェック表示・保存時チェック用）
    """
    if is_trial:
        clean_advice = str(advice_raw or "").strip()
        clean_parent = str(parent_raw or "").strip()
    else:
        clean_advice = strip_template_headers(advice_raw, ADVICE_HEADERS)
        clean_parent = strip_template_headers(parent_raw, PARENT_HEADERS)

    # 両方とも実質空欄ならチェックをスキップ（引継ぎのみ記録する運用を邪魔しない）
    if not clean_advice and not clean_parent:
        return {
            "advice": "",
            "parent_msg": "",
            "advice_warnings": [],
            "parent_warnings": [],
            "common_warnings": [],
            "all_warnings": [],
        }

    advice_warnings = []
    parent_warnings = []
    common_warnings = []

    # ----------------------------------------------------------
    # 1. 「学習アドバイス」欄のチェック
    # ----------------------------------------------------------
    if clean_advice:
        # NGワード・誤字・タメ口を最優先で上に表示
        advice_warnings.extend(_check_single_box_text(clean_advice, subject))

        if not is_trial:
            adv_secs = (
                extract_template_sections(advice_raw, ADVICE_HEADERS)
                if any(h in str(advice_raw) for h in ADVICE_HEADERS)
                else None
            )
            if clean_advice in LOW_VALUE_ONLY_TEXTS or len(clean_advice) < 15:
                advice_warnings.append("内容が短めです（具体的な解き方やコツを一言添えると質が上がります）。")
            elif adv_secs is not None:
                if len(adv_secs.get(ADVICE_HEADER_TOPIC, "")) < 5:
                    advice_warnings.append(f"{ADVICE_HEADER_TOPIC} が未記入または短めです。")
                if len(adv_secs.get(ADVICE_HEADER_TIP, "")) < 10:
                    advice_warnings.append(f"{ADVICE_HEADER_TIP} を具体的に書くと保護者満足度が上がります。")
                if has_next_hw and len(adv_secs.get(ADVICE_HEADER_HW, "")) < 5:
                    advice_warnings.append(f"次回の宿題が出ているため、{ADVICE_HEADER_HW} も一言添えるのがおすすめです。")

            if _is_similar(clean_advice, last_advice, threshold=0.85, min_len=20):
                advice_warnings.append("コピペ注意：前回のアドバイスとほぼ同一です。本日の具体内容に合わせて微調整してください。")
        else:
            if len(clean_advice) < 15:
                advice_warnings.append("体験授業の「生徒の長所・褒めた点」が短めです。")

        if not is_group_class and peer_reports:
            for peer in peer_reports:
                if _is_similar(clean_advice, peer.get("advice", ""), threshold=0.90, min_len=25):
                    p_name = peer.get("name", "他の生徒")
                    advice_warnings.append(f"同コマ重複注意：同じコマの {p_name} さんとほぼ同一の内容です。")
                    break

    # ----------------------------------------------------------
    # 2. 「本日の様子・ご連絡事項」欄のチェック
    # ----------------------------------------------------------
    if clean_parent:
        # NGワード・誤字・タメ口を最優先で上に表示
        parent_warnings.extend(_check_single_box_text(clean_parent, subject))

        if not is_trial:
            par_secs = (
                extract_template_sections(parent_raw, PARENT_HEADERS)
                if any(h in str(parent_raw) for h in PARENT_HEADERS)
                else None
            )
            if clean_parent in LOW_VALUE_ONLY_TEXTS or len(clean_parent) < 15:
                parent_warnings.append("内容が短めです（今日できたこと＋今後の進め方を添えると安心感が高まります）。")
            elif par_secs is not None:
                if len(par_secs.get(PARENT_HEADER_DONE, "")) < 10:
                    parent_warnings.append(f"{PARENT_HEADER_DONE} が未記入または短めです。")
                plan_text = par_secs.get(PARENT_HEADER_PLAN, "")
                if (has_low_quiz or has_hw_unmet) and len(plan_text) < 10:
                    parent_warnings.append(f"小テストの課題または宿題未達成があるため、{PARENT_HEADER_PLAN} に塾でのフォロー方針を添えるのがおすすめです。")
                elif len(plan_text) < 5:
                    parent_warnings.append(f"{PARENT_HEADER_PLAN} が未記入です（順調な回も「次回は応用・次単元へ進みます」と添えると丁寧です）。")

            if _is_similar(clean_parent, last_parent_msg, threshold=0.85, min_len=20):
                parent_warnings.append("コピペ注意：前回の保護者連絡とほぼ同一です。本日の様子に合わせて微調整してください。")
        else:
            if len(clean_parent) < 15:
                parent_warnings.append("体験授業の「保護者へお伝えしたいこと」が短めです。")

        if not is_group_class and peer_reports:
            for peer in peer_reports:
                if _is_similar(clean_parent, peer.get("parent_msg", ""), threshold=0.90, min_len=25):
                    p_name = peer.get("name", "他の生徒")
                    parent_warnings.append(f"同コマ重複注意：同じコマの {p_name} さんとほぼ同一の内容です。")
                    break

    # ----------------------------------------------------------
    # 3. 両欄にまたがるチェック
    # ----------------------------------------------------------
    if _is_similar(clean_advice, clean_parent, threshold=0.85, min_len=20):
        common_warnings.append("コピペ注意：「学習アドバイス」と「保護者連絡」の内容がほぼ同一です（アドバイス＝解き方のコツ／保護者連絡＝様子と今後の進め方に書き分けると丁寧です）。")

    all_warnings = advice_warnings + parent_warnings + common_warnings
    return {
        "advice": clean_advice,
        "parent_msg": clean_parent,
        "advice_warnings": advice_warnings,
        "parent_warnings": parent_warnings,
        "common_warnings": common_warnings,
        "all_warnings": all_warnings,
    }


def evaluate_report_quality(
    advice_raw: str,
    parent_raw: str,
    subject: str = "",
    is_trial: bool = False,
    has_next_hw: bool = False,
    has_low_quiz: bool = False,
    has_hw_unmet: bool = False,
    last_advice: str = "",
    last_parent_msg: str = "",
    peer_reports: list[dict] | None = None,
    is_group_class: bool = False,
    input_mode: str = "template",
    split_advice_sections: dict[str, str] | None = None,
    split_parent_sections: dict[str, str] | None = None,
) -> tuple[str, str, list[str]]:
    """既存呼び出しとの互換ラッパー"""
    res = evaluate_report_quality_by_field(
        advice_raw=advice_raw,
        parent_raw=parent_raw,
        subject=subject,
        is_trial=is_trial,
        has_next_hw=has_next_hw,
        has_low_quiz=has_low_quiz,
        has_hw_unmet=has_hw_unmet,
        last_advice=last_advice,
        last_parent_msg=last_parent_msg,
        peer_reports=peer_reports,
        is_group_class=is_group_class,
    )
    return res["advice"], res["parent_msg"], res["all_warnings"]