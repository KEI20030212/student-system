# utils/report_composer.py

import re

REPORT_CHIP_HEADERS = ["カテゴリ", "対象科目", "表示ラベル", "出力文言", "並び順", "有効"]

CAT_STUMBLE = "つまずき"
CAT_TIP = "指導のコツ"
CAT_EXERCISE = "演習の意識"
CAT_GOOD = "良かった点"
CAT_FOLLOW = "今後のフォロー"
CAT_BRING = "持ち物"
CAT_HANDOVER = "引継ぎ"

# 初回起動時に「設定_報告書チップ」シートへ自動投入する初期セット（NG表現ゼロ・です/ます調）
DEFAULT_REPORT_CHIPS = [
    # --- 🔍 つまずき（アドバイス①） ---
    [CAT_STUMBLE, "数学", "符号・計算ミス", "符号の処理や途中の計算でミスが起きやすい場面がありました。", 10, "ON"],
    [CAT_STUMBLE, "数学", "文章からの立式", "文章題の条件を整理して式を立てる部分に少し迷う場面がありました。", 20, "ON"],
    [CAT_STUMBLE, "数学", "公式の使い分け", "どの公式や解き方を使うべきか判断するのに時間がかかる場面がありました。", 30, "ON"],
    [CAT_STUMBLE, "数学", "図・グラフの整理", "図形やグラフの特徴を問題文から読み取って整理する部分に課題が見られました。", 40, "ON"],
    [CAT_STUMBLE, "数学", "途中式の省略", "頭の中で計算を進めてしまい、途中式を省いたことでケアレスミスが出る場面がありました。", 50, "ON"],

    [CAT_STUMBLE, "英語", "単語・スペルの定着", "基本単語の意味やスペルの定着にまだ迷う場面がありました。", 10, "ON"],
    [CAT_STUMBLE, "英語", "語順・語形変化", "英文の語順や動詞・名詞の形を変化させるルールに迷う場面がありました。", 20, "ON"],
    [CAT_STUMBLE, "英語", "時制・三単現の抜け", "時制の一致や三単現のsなど、細かな文法ルールが抜けやすい場面がありました。", 30, "ON"],
    [CAT_STUMBLE, "英語", "本文の根拠探し", "長文の中で答えの根拠となる一文を見つけるのに時間がかかる場面がありました。", 40, "ON"],
    [CAT_STUMBLE, "英語", "日本語訳の精度", "文のまとまりを捉えて自然な日本語に訳す部分に課題が見られました。", 50, "ON"],

    [CAT_STUMBLE, "国語", "本文の根拠探し", "設問に対して本文中のどの部分を根拠に答えるか迷う場面がありました。", 10, "ON"],
    [CAT_STUMBLE, "国語", "記述のキーワード不足", "記述問題で必要なキーワードを過不足なく盛り込む部分に課題が見られました。", 20, "ON"],
    [CAT_STUMBLE, "国語", "漢字・語句の定着", "漢字や重要な語句の意味の定着にまだ曖昧な部分が見られました。", 30, "ON"],

    [CAT_STUMBLE, "理科", "重要用語の暗記", "単元の重要用語を正確に覚える部分にまだ曖昧なところがありました。", 10, "ON"],
    [CAT_STUMBLE, "理科", "計算・グラフ問題", "実験データの読み取りや計算を伴う問題で迷う場面がありました。", 20, "ON"],
    [CAT_STUMBLE, "理科", "記述の理由説明", "実験の結果から理由を筋道立てて説明する記述に課題が見られました。", 30, "ON"],

    [CAT_STUMBLE, "社会", "用語・流れの整理", "重要語句や出来事のつながりを整理して覚える部分に課題が見られました。", 10, "ON"],
    [CAT_STUMBLE, "社会", "資料・地図の読み取り", "資料や地図から必要な情報を読み取る問題で迷う場面がありました。", 20, "ON"],
    [CAT_STUMBLE, "社会", "記述のまとめ方", "指定された語句を使って簡潔にまとめる記述問題に練習が必要な状態でした。", 30, "ON"],

    [CAT_STUMBLE, "共通", "基礎内容の定着", "基本事項の定着にもう一歩の反復が必要な場面がありました。", 80, "ON"],
    [CAT_STUMBLE, "共通", "問題文の条件確認", "問題文の細かい条件を読み飛ばしてしまい、もったいないミスが出る場面がありました。", 90, "ON"],
    [CAT_STUMBLE, "共通", "解くスピード・時間配分", "解き方は理解できていますが、スピードや時間配分にまだ伸びしろがありました。", 100, "ON"],

    # --- 💡 指導のコツ（アドバイス②） ---
    [CAT_TIP, "数学", "途中式を縦に揃えて書く", "途中式を省かず縦に揃えて書くことで、符号や計算ミスを自分で防ぐ手順を確認しました。", 10, "ON"],
    [CAT_TIP, "数学", "図・表に整理してから立式", "問題文の数値を図や表に書き出してから式を立てる手順を一緒に練習しました。", 20, "ON"],
    [CAT_TIP, "数学", "検算・見直しの習慣", "答えを出したあとに元の式へ代入して確かめる習慣づけを行いました。", 30, "ON"],

    [CAT_TIP, "英語", "主語・動詞に印をつける", "英文を読む・書く際にまず主語と動詞に印をつけて語順を確認する方法を指導しました。", 10, "ON"],
    [CAT_TIP, "英語", "語尾変化の手順を確認", "元の形を一度確認してから時制や複数形の変化をつける手順を丁寧に確認しました。", 20, "ON"],
    [CAT_TIP, "英語", "声に出して書いて反復", "単語や重要表現は発音を確認しながら書いて覚える定着方法をお伝えしました。", 30, "ON"],

    [CAT_TIP, "共通", "問題文の条件に線を引く", "解き始める前に問題文の重要キーワードや条件に線を引く手順を確認しました。", 70, "ON"],
    [CAT_TIP, "共通", "間違いに印をつけて解き直す", "間違えた問題に印をつけ、解説後に自力で最初から解き直す流れを実践しました。", 80, "ON"],
    [CAT_TIP, "共通", "手順を1つずつ確認する", "焦らず基本の例題と同じ手順を1つずつ踏んで解くポイントを確認しました。", 90, "ON"],

    # --- ✏️ 演習の意識（アドバイス③） ---
    [CAT_EXERCISE, "共通", "途中手順を省かずに書く", "次回までの宿題や演習でも、途中の手順やメモを省かずに書き出すことを意識して取り組んでみてください。", 10, "ON"],
    [CAT_EXERCISE, "共通", "丸付け後すぐ解き直す", "丸付けをして終わりではなく、間違えた問題をその場でもう一度自力で解き直すところまで意識してみてください。", 20, "ON"],
    [CAT_EXERCISE, "共通", "毎日少しずつ反復する", "まとめて行うのではなく、1日10分でも毎日少しずつ反復すると定着しやすくなります。", 30, "ON"],
    [CAT_EXERCISE, "共通", "基本例題を見直してから解く", "迷ったときはすぐに答えを見ず、まず基本例題の手順を見直してから再挑戦してみてください。", 40, "ON"],
    [CAT_EXERCISE, "共通", "時間を意識して取り組む", "慣れてきた問題は時間を計りながら、正確さとスピードの両方を意識して進めてみてください。", 50, "ON"],

    # --- 🌟 良かった点（保護者連絡①） ---
    [CAT_GOOD, "共通", "解説後に自力で解き直せた", "解説を聞いたあとはポイントをすぐ吸収し、自分の力で解き直すことができました。", 10, "ON"],
    [CAT_GOOD, "共通", "途中式・メモが丁寧", "ノートや途中式を丁寧に書きながら、落ち着いて問題に向き合えていました。", 20, "ON"],
    [CAT_GOOD, "共通", "自分から質問できた", "分からない箇所をそのままにせず、自分から積極的に質問できた点がとても良かったです。", 30, "ON"],
    [CAT_GOOD, "共通", "最後まで集中が持続", "授業の最初から最後まで集中力を切らさず、粘り強く取り組むことができました。", 40, "ON"],
    [CAT_GOOD, "共通", "小テストで目標達成", "小テストに向けてしっかり準備をしてきてくれており、日々の努力が結果に表れていました。", 50, "ON"],
    [CAT_GOOD, "共通", "前回の内容が定着", "前回学習した内容がしっかり定着しており、スムーズに次の単元へ進むことができました。", 60, "ON"],
    [CAT_GOOD, "共通", "解くスピードが上がった", "反復の成果が出ており、以前よりもテンポよく問題を解けるようになってきました。", 70, "ON"],

    # --- 🚀 今後のフォロー（保護者連絡②） ---
    [CAT_FOLLOW, "共通", "次回冒頭で類題チェック", "次回の授業冒頭で本日の類題チェックを行い、確実に自力で解ける状態まで定着させていきます。", 10, "ON"],
    [CAT_FOLLOW, "共通", "基礎問題から反復定着", "まずは基礎問題の正答率を安定させることを最優先に、スモールステップで反復指導してまいります。", 20, "ON"],
    [CAT_FOLLOW, "共通", "小テストで暗記を強化", "小テストでの反復確認を継続しながら、重要事項の抜け漏れを着実に減らしていきます。", 30, "ON"],
    [CAT_FOLLOW, "共通", "宿題の丸付け・直し確認", "次回も宿題の進み具合と解き直しのやり方を一緒に確認しながら、学習リズムを整えてまいります。", 40, "ON"],
    [CAT_FOLLOW, "共通", "テスト範囲の学校ワーク優先", "定期テストに向けて学校ワークの仕上がりを確認しつつ、苦手単元を優先的にフォローしていきます。", 50, "ON"],
    [CAT_FOLLOW, "共通", "応用・実践問題へステップアップ", "基礎が安定してきているため、次回以降は入試やテストを意識した実践問題にも挑戦していきます。", 60, "ON"],

    # --- 🎒 持ち物 ---
    [CAT_BRING, "共通", "いつものテキスト", "いつものテキスト", 10, "ON"],
    [CAT_BRING, "共通", "学校ワーク", "学校ワーク", 20, "ON"],
    [CAT_BRING, "共通", "学校の教科書", "学校の教科書", 30, "ON"],
    [CAT_BRING, "共通", "ノート・筆記用具", "ノート", 40, "ON"],
    [CAT_BRING, "共通", "過去問・プリント", "過去問・プリント", 50, "ON"],
    [CAT_BRING, "共通", "テスト結果表・通知表", "テスト結果表・通知表", 60, "ON"],

    # --- 🔒 引継ぎ（保護者非公開） ---
    [CAT_HANDOVER, "共通", "次回小テストから", "次回は冒頭で小テストから実施してください。", 10, "ON"],
    [CAT_HANDOVER, "共通", "テキスト続きから", "本日のテキストの続きから進めてください。", 20, "ON"],
    [CAT_HANDOVER, "共通", "宿題の直し優先確認", "次回は宿題の丸付けと間違い直しを最初に確認してください。", 30, "ON"],
    [CAT_HANDOVER, "共通", "褒め多めで対応", "自信をつけたいタイミングなので、できた点を最初に多めに褒めて進めてください。", 40, "ON"],
    [CAT_HANDOVER, "共通", "学校ワーク進捗確認", "定期テストに向けて学校ワークの進捗を確認してください。", 50, "ON"],
]

# 授業中の様子（集中力・ミス反応）の保護者向け配慮マッピング
_CONC_SAFE_PHRASES = {
    "超集中": "授業中は大変高い集中力で取り組めていました。",
    "前向き": "授業中は前向きな姿勢で学習に取り組めていました。",
    "疲労気味": "少し疲れが見える場面もありましたが、声をかけながら最後まで取り組み切ることができました。",
    "ムラあり": "集中力に波がある場面もありましたが、こまめに目標を区切ることでペースを立て直して取り組めました。",
    "集中できない": "集中を保つのが難しい場面もありましたが、問題を小分けにして取り組むことで一歩ずつ進めることができました。",
}

_REAC_SAFE_PHRASES = {
    "原因を分析した": "間違えた問題についても、なぜ間違えたのかを自分で振り返る良い姿勢が見られました。",
    "悔しがった": "間違いを悔しがる向上心があり、次の問題で挽回しようとする前向きな姿が印象的でした。",
    "放置しようとした": "間違えた問題の解き直しに少し抵抗がある様子でしたが、一緒に確認することでやり切る流れを作りました。",
    "すぐに答えを見たがった": "すぐに答えを確認したくなる場面もありましたが、まずはヒントをもとに自分で考える手順を一緒に練習しました。",
}


def default_report_chips_as_dicts() -> list[dict]:
    """初期チップ定義を辞書リスト形式へ変換する"""
    result = []
    for row in DEFAULT_REPORT_CHIPS:
        result.append(dict(zip(REPORT_CHIP_HEADERS, row)))
    return result


def _is_chip_enabled(raw_val) -> bool:
    s = str(raw_val if raw_val is not None else "").strip().upper()
    if s in ("", "OFF", "FALSE", "0", "×", "NO", "無効"):
        return False
    return True


def _parse_sort_order(raw_val) -> int:
    try:
        return int(float(str(raw_val).strip()))
    except Exception:
        return 999


def get_chips_for_category(chips_rows: list[dict], category: str, subject: str | None = None) -> list[dict]:
    """
    指定カテゴリ・対象科目に該当する有効チップを並び順どおりに返す。
    科目専用チップを先に、共通チップを後に並べる。
    """
    if not chips_rows:
        chips_rows = default_report_chips_as_dicts()

    subj_clean = str(subject or "").strip()
    matched = []
    seen_labels = set()

    for row in chips_rows:
        if not isinstance(row, dict):
            continue
        cat = str(row.get("カテゴリ", "")).strip()
        if cat != category:
            continue
        if not _is_chip_enabled(row.get("有効", "ON")):
            continue

        row_subj = str(row.get("対象科目", "共通")).strip() or "共通"
        if subj_clean:
            if row_subj != subj_clean and row_subj != "共通":
                continue
        else:
            if row_subj != "共通":
                continue

        label = str(row.get("表示ラベル", "")).strip()
        text = str(row.get("出力文言", "")).strip()
        if not label or not text or label in seen_labels:
            continue

        seen_labels.add(label)
        is_common = 1 if row_subj == "共通" else 0
        matched.append({
            "label": label,
            "text": text,
            "subject": row_subj,
            "order": _parse_sort_order(row.get("並び順", 999)),
            "_is_common": is_common,
        })

    matched.sort(key=lambda x: (x["_is_common"], x["order"], x["label"]))
    return matched


def _ensure_period(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    if s[-1] in ("。", "！", "!", "？", "?", "」", "）", ")"):
        return s
    return s + "。"


def _format_progress_intro(subject: str, text_name: str, advanced_p: str) -> str:
    """当日のテキスト・進捗から自然な導入1文を自動生成する"""
    adv_clean = str(advanced_p or "").strip()
    txt_clean = str(text_name or "").strip()

    if adv_clean and adv_clean != "-":
        lines = []
        for raw_line in adv_clean.splitlines():
            line = raw_line.strip()
            if not line or line == "-":
                continue
            # 「テキスト名: -」の場合はテキスト名だけにする
            if line.endswith(": -") or line.endswith("：-"):
                line = re.sub(r"[:：]\s*-$", "", line).strip()
            elif ":" in line:
                left, right = line.split(":", 1)
                line = f"{left.strip()}（{right.strip()}）"
            if line:
                lines.append(line)
        if lines:
            joined = "・".join(lines)
            return f"本日は「{joined}」に取り組みました。"

    if txt_clean and txt_clean != "-":
        return f"本日は「{txt_clean}」に取り組みました。"

    if subject:
        return f"本日は{subject}の学習に取り組みました。"
    return ""


def _lookup_texts(selected_labels: list[str], chips_rows: list[dict], category: str, subject: str | None) -> list[str]:
    if not selected_labels:
        return []
    available = get_chips_for_category(chips_rows, category, subject=subject)
    label_to_text = {c["label"]: c["text"] for c in available}
    return [label_to_text[lbl] for lbl in selected_labels if lbl in label_to_text]


def compose_split_report(
    subject: str,
    text_name: str = "-",
    advanced_p: str = "-",
    concentration: str | None = None,
    reaction: str | None = None,
    quiz_records: list[dict] | None = None,
    assigned_p: int = 0,
    completed_p: int = 0,
    is_hw_forgotten: bool = False,
    is_continuous: bool = False,
    has_next_hw: bool = False,
    selected_stumbles: list[str] | None = None,
    selected_tips: list[str] | None = None,
    selected_exercises: list[str] | None = None,
    selected_goods: list[str] | None = None,
    selected_follows: list[str] | None = None,
    specific_note: str = "",
    chips_rows: list[dict] | None = None,
) -> dict:
    """
    選択された事実データ・チップ・任意の具体1行から、
    0秒で5枠（adv_topic / adv_tip / adv_hw / p_done / p_plan）と結合済み文面を組み立てる。
    """
    chips_rows = chips_rows or default_report_chips_as_dicts()
    quiz_records = quiz_records or []

    # --- 1. 学習アドバイス①：本日扱った内容と課題 ---
    stumble_texts = _lookup_texts(selected_stumbles or [], chips_rows, CAT_STUMBLE, subject)
    intro_sentence = _format_progress_intro(subject, text_name, advanced_p)
    topic_parts = []
    if intro_sentence and (stumble_texts or selected_tips or selected_exercises or specific_note.strip()):
        topic_parts.append(intro_sentence)
    topic_parts.extend(stumble_texts)
    adv_topic = "".join(topic_parts).strip()

    # --- 2. 学習アドバイス②：具体的な解き方・覚え方のコツ ---
    tip_texts = _lookup_texts(selected_tips or [], chips_rows, CAT_TIP, subject)
    adv_tip = "".join(tip_texts).strip()

    # --- 3. 学習アドバイス③：宿題・今後の演習で意識すること ---
    exercise_texts = _lookup_texts(selected_exercises or [], chips_rows, CAT_EXERCISE, subject)
    adv_hw = "".join(exercise_texts).strip()

    # --- 4. 保護者連絡①：本日の内容とできたこと・様子（＋任意の具体1行） ---
    good_texts = _lookup_texts(selected_goods or [], chips_rows, CAT_GOOD, subject)
    p_done_parts = []

    conc_phrase = _CONC_SAFE_PHRASES.get(str(concentration or "").strip(), "")
    reac_phrase = _REAC_SAFE_PHRASES.get(str(reaction or "").strip(), "")
    if conc_phrase:
        p_done_parts.append(conc_phrase)
    if good_texts:
        p_done_parts.extend(good_texts)
    elif reac_phrase:
        p_done_parts.append(reac_phrase)

    # 具体1行（完全任意・入力がある場合のみ自然に追記）
    clean_specific = _ensure_period(specific_note)
    if clean_specific:
        p_done_parts.append(clean_specific)

    p_done = "".join(p_done_parts).strip()

    # --- 5. 保護者連絡②：課題と今後の進め方・塾でのフォロー ---
    follow_texts = _lookup_texts(selected_follows or [], chips_rows, CAT_FOLLOW, subject)
    p_plan_parts = []

    # 小テスト80%未満 or 宿題未達成があるのにフォローチップ未選択でも、最低限のフォロー文を補完しない
    # （講師の選択を尊重し、選んだフォローチップをそのまま出す）
    if follow_texts:
        p_plan_parts.extend(follow_texts)
    else:
        # 宿題達成が100%で小テストも順調な場合かつp_doneがあるときのみ、必要に応じて空欄のまま返す
        pass

    p_plan = "".join(p_plan_parts).strip()

    advice = "\n".join([p for p in (adv_topic, adv_tip, adv_hw) if p]).strip()
    parent_msg = "\n".join([p for p in (p_done, p_plan) if p]).strip()

    return {
        "adv_topic": adv_topic,
        "adv_tip": adv_tip,
        "adv_hw": adv_hw,
        "p_done": p_done,
        "p_plan": p_plan,
        "advice": advice,
        "parent_msg": parent_msg,
    }


def compose_bring_text(selected_labels: list[str], custom_text: str, chips_rows: list[dict] | None = None) -> str:
    """持ち物チップと手入力欄を重複なく結合する"""
    chips_rows = chips_rows or default_report_chips_as_dicts()
    items = _lookup_texts(selected_labels or [], chips_rows, CAT_BRING, subject=None)
    custom = str(custom_text or "").strip()
    if custom:
        items.append(custom)
    # 順序を保って重複除去
    unique_items = list(dict.fromkeys([x for x in items if x]))
    return "、".join(unique_items)


def compose_handover_text(selected_labels: list[str], custom_text: str, chips_rows: list[dict] | None = None) -> str:
    """引継ぎチップ（社内非公開）と手入力欄を結合する"""
    chips_rows = chips_rows or default_report_chips_as_dicts()
    lines = _lookup_texts(selected_labels or [], chips_rows, CAT_HANDOVER, subject=None)
    custom = str(custom_text or "").strip()
    if custom:
        lines.append(custom)
    return "\n".join([x for x in lines if x]).strip()