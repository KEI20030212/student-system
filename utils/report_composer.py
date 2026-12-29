# utils/report_composer.py

import re
import unicodedata

REPORT_CHIP_HEADERS = [
    "カテゴリ", "対象科目", "表示ラベル", "出力文言", "並び順", "有効", "単元キーワード"
]

CAT_STUMBLE = "つまずき"
CAT_TIP = "指導のコツ"
CAT_EXERCISE = "演習の意識"
CAT_GOOD = "良かった点"
CAT_FOLLOW = "今後のフォロー"
CAT_BRING = "持ち物"
CAT_HANDOVER = "引継ぎ"

UNIT_CHIP_PREFIX = "🎯 "

# 初回自動投入用の初期セット
# 7列目「単元キーワード」が空文字 = 全単元共通 ／ 語句あり（カンマ区切り可）= 該当単元ヒット時のみ先頭表示
DEFAULT_REPORT_CHIPS = [
    # --- 🔍 つまずき（アドバイス①）：科目別・共通 ---
    [CAT_STUMBLE, "数学", "符号・計算ミス", "符号の処理や途中の計算でミスが起きやすい場面がありました。", 10, "ON", ""],
    [CAT_STUMBLE, "数学", "文章からの立式", "文章題の条件を整理して式を立てる部分に少し迷う場面がありました。", 20, "ON", ""],
    [CAT_STUMBLE, "数学", "公式の使い分け", "どの公式や解き方を使うべきか判断するのに時間がかかる場面がありました。", 30, "ON", ""],
    [CAT_STUMBLE, "数学", "図・グラフの整理", "図形やグラフの特徴を問題文から読み取って整理する部分に課題が見られました。", 40, "ON", ""],
    [CAT_STUMBLE, "数学", "途中式の省略", "頭の中で計算を進めてしまい、途中式を省いたことでケアレスミスが出る場面がありました。", 50, "ON", ""],

    [CAT_STUMBLE, "英語", "単語・スペルの定着", "基本単語の意味やスペルの定着にまだ迷う場面がありました。", 10, "ON", ""],
    [CAT_STUMBLE, "英語", "語順・語形変化", "英文の語順や動詞・名詞の形を変化させるルールに迷う場面がありました。", 20, "ON", ""],
    [CAT_STUMBLE, "英語", "時制・三単現の抜け", "時制の一致や三単現のsなど、細かな文法ルールが抜けやすい場面がありました。", 30, "ON", ""],
    [CAT_STUMBLE, "英語", "本文の根拠探し", "長文の中で答えの根拠となる一文を見つけるのに時間がかかる場面がありました。", 40, "ON", ""],
    [CAT_STUMBLE, "英語", "日本語訳の精度", "文のまとまりを捉えて自然な日本語に訳す部分に課題が見られました。", 50, "ON", ""],

    [CAT_STUMBLE, "国語", "本文の根拠探し", "設問に対して本文中のどの部分を根拠に答えるか迷う場面がありました。", 10, "ON", ""],
    [CAT_STUMBLE, "国語", "記述のキーワード不足", "記述問題で必要なキーワードを過不足なく盛り込む部分に課題が見られました。", 20, "ON", ""],
    [CAT_STUMBLE, "国語", "漢字・語句の定着", "漢字や重要な語句の意味の定着にまだ曖昧な部分が見られました。", 30, "ON", ""],

    [CAT_STUMBLE, "理科", "重要用語の暗記", "単元の重要用語を正確に覚える部分にまだ曖昧なところがありました。", 10, "ON", ""],
    [CAT_STUMBLE, "理科", "計算・グラフ問題", "実験データの読み取りや計算を伴う問題で迷う場面がありました。", 20, "ON", ""],
    [CAT_STUMBLE, "理科", "記述の理由説明", "実験の結果から理由を筋道立てて説明する記述に課題が見られました。", 30, "ON", ""],

    [CAT_STUMBLE, "社会", "用語・流れの整理", "重要語句や出来事のつながりを整理して覚える部分に課題が見られました。", 10, "ON", ""],
    [CAT_STUMBLE, "社会", "資料・地図の読み取り", "資料や地図から必要な情報を読み取る問題で迷う場面がありました。", 20, "ON", ""],
    [CAT_STUMBLE, "社会", "記述のまとめ方", "指定された語句を使って簡潔にまとめる記述問題に練習が必要な状態でした。", 30, "ON", ""],

    [CAT_STUMBLE, "共通", "基礎内容の定着", "基本事項の定着にもう一歩の反復が必要な場面がありました。", 80, "ON", ""],
    [CAT_STUMBLE, "共通", "問題文の条件確認", "問題文の細かい条件を読み飛ばしてしまい、もったいないミスが出る場面がありました。", 90, "ON", ""],
    [CAT_STUMBLE, "共通", "解くスピード・時間配分", "解き方は理解できていますが、スピードや時間配分にまだ伸びしろがありました。", 100, "ON", ""],

    # --- 🎯 単元専用サンプル（つまずき・指導のコツ） ---
    [CAT_STUMBLE, "数学", "カッコ展開・符号ミス", "カッコを外す際の符号の変化や累乗の計算でミスが出やすい場面がありました。", 5, "ON", "正負の数, 文字式, 式の計算"],
    [CAT_TIP, "数学", "カッコ前マイナスに印", "カッコの前にマイナスがあるときは符号が変わる項すべてに印をつけてから展開する手順を確認しました。", 5, "ON", "正負の数, 文字式, 式の計算"],

    [CAT_STUMBLE, "数学", "移項・分母払いのミス", "移項時の符号変えや、分数を含む式の分母を払う計算でつまずく場面がありました。", 5, "ON", "方程式, 一次方程式, 1次方程式"],
    [CAT_TIP, "数学", "全項に最小公倍数を掛ける", "分数の方程式では整数部分も含めてすべての項に最小公倍数を掛けてから移項する手順を練習しました。", 5, "ON", "方程式, 一次方程式, 1次方程式"],

    [CAT_STUMBLE, "数学", "加減法・代入法の選択", "連立方程式で係数を揃える計算や、文章から2つの式を立てる部分に迷う場面がありました。", 5, "ON", "連立方程式"],
    [CAT_TIP, "数学", "x,yの定義と表整理", "何をx・yとおくかを最初に書き出し、単位を揃えて表に整理してから2つの式を立てる手順を確認しました。", 5, "ON", "連立方程式"],

    [CAT_STUMBLE, "数学", "傾き・切片・変域の整理", "一次関数の傾き・切片の読み取りや、変域・交点座標の求め方に迷う場面がありました。", 5, "ON", "一次関数, 1次関数"],
    [CAT_TIP, "数学", "y=ax+bへ座標を代入", "分かった座標や傾きをすぐにy=ax+bへ代入し、必ず簡単なグラフの略図を描いて確認する方法を指導しました。", 5, "ON", "一次関数, 1次関数"],

    [CAT_STUMBLE, "数学", "合同・相似条件の抜け", "証明で使う合同条件・相似条件の選択や、根拠となる角・辺の書き方に迷う場面がありました。", 5, "ON", "証明, 合同, 相似"],
    [CAT_TIP, "数学", "図へ等しい印を書き込む", "仮定から分かる等しい辺や角を図に直接書き込んでから、当てはまる条件を逆算する手順を練習しました。", 5, "ON", "証明, 合同, 相似"],

    [CAT_STUMBLE, "英語", "be動詞と一般動詞の混同", "be動詞と一般動詞の使い分けや、疑問文・否定文の語順に迷う場面がありました。", 5, "ON", "be動詞, 一般動詞"],
    [CAT_TIP, "英語", "動詞の種類を先に判定", "文を作るときはまず「動作を表す一般動詞か、状態を表すbe動詞か」を確認してから語順を組み立てる手順を練習しました。", 5, "ON", "be動詞, 一般動詞"],

    [CAT_STUMBLE, "英語", "ing・過去形の変化ミス", "動詞にingをつけるルールや不規則動詞の過去形の定着にまだ迷う場面がありました。", 5, "ON", "進行形, 過去形"],
    [CAT_TIP, "英語", "原形を隣にメモして変化", "元の動詞の形を一度確認してから語尾変化（eを消す・子音を重ねる等）を行う手順を丁寧に確認しました。", 5, "ON", "進行形, 過去形"],

    [CAT_STUMBLE, "英語", "to不定詞の3用法の判別", "不定詞の3用法（名詞的・形容詞的・副詞的）の見分け方や動名詞との使い分けに迷う場面がありました。", 5, "ON", "不定詞, 動名詞"],
    [CAT_TIP, "英語", "toの後ろのかたまりを括る", "「to＋動詞の原形」をカッコで括り、文中でどの言葉を説明しているか矢印で結んで判別する方法を指導しました。", 5, "ON", "不定詞, 動名詞"],

    [CAT_STUMBLE, "英語", "過去分詞・用法の使い分け", "be動詞＋過去分詞の形や、現在完了の3用法（継続・経験・完了）の目印語句に迷う場面がありました。", 5, "ON", "受動態, 受け身, 現在完了"],
    [CAT_TIP, "英語", "目印語句に線を引いて判別", "for・since・alreadyなどの目印語句に先に線を引いて用法を判断し、過去分詞の形を確認する手順を練習しました。", 5, "ON", "受動態, 受け身, 現在完了"],

    # --- 💡 指導のコツ（アドバイス②）：科目別・共通 ---
    [CAT_TIP, "数学", "途中式を縦に揃えて書く", "途中式を省かず縦に揃えて書くことで、符号や計算ミスを自分で防ぐ手順を確認しました。", 10, "ON", ""],
    [CAT_TIP, "数学", "図・表に整理してから立式", "問題文の数値を図や表に書き出してから式を立てる手順を一緒に練習しました。", 20, "ON", ""],
    [CAT_TIP, "数学", "検算・見直しの習慣", "答えを出したあとに元の式へ代入して確かめる習慣づけを行いました。", 30, "ON", ""],

    [CAT_TIP, "英語", "主語・動詞に印をつける", "英文を読む・書く際にまず主語と動詞に印をつけて語順を確認する方法を指導しました。", 10, "ON", ""],
    [CAT_TIP, "英語", "語尾変化の手順を確認", "元の形を一度確認してから時制や複数形の変化をつける手順を丁寧に確認しました。", 20, "ON", ""],
    [CAT_TIP, "英語", "声に出して書いて反復", "単語や重要表現は発音を確認しながら書いて覚える定着方法をお伝えしました。", 30, "ON", ""],

    [CAT_TIP, "共通", "問題文の条件に線を引く", "解き始める前に問題文の重要キーワードや条件に線を引く手順を確認しました。", 70, "ON", ""],
    [CAT_TIP, "共通", "間違いに印をつけて解き直す", "間違えた問題に印をつけ、解説後に自力で最初から解き直す流れを実践しました。", 80, "ON", ""],
    [CAT_TIP, "共通", "手順を1つずつ確認する", "焦らず基本の例題と同じ手順を1つずつ踏んで解くポイントを確認しました。", 90, "ON", ""],

    # --- ✏️ 演習の意識（アドバイス③） ---
    [CAT_EXERCISE, "共通", "途中手順を省かずに書く", "次回までの宿題や演習でも、途中の手順やメモを省かずに書き出すことを意識して取り組んでみてください。", 10, "ON", ""],
    [CAT_EXERCISE, "共通", "丸付け後すぐ解き直す", "丸付けをして終わりではなく、間違えた問題をその場でもう一度自力で解き直すところまで意識してみてください。", 20, "ON", ""],
    [CAT_EXERCISE, "共通", "毎日少しずつ反復する", "まとめて行うのではなく、1日10分でも毎日少しずつ反復すると定着しやすくなります。", 30, "ON", ""],
    [CAT_EXERCISE, "共通", "基本例題を見直してから解く", "迷ったときはすぐに答えを見ず、まず基本例題の手順を見直してから再挑戦してみてください。", 40, "ON", ""],
    [CAT_EXERCISE, "共通", "時間を意識して取り組む", "慣れてきた問題は時間を計りながら、正確さとスピードの両方を意識して進めてみてください。", 50, "ON", ""],

    # --- 🌟 良かった点（保護者連絡①） ---
    [CAT_GOOD, "共通", "解説後に自力で解き直せた", "解説を聞いたあとはポイントをすぐ吸収し、自分の力で解き直すことができました。", 10, "ON", ""],
    [CAT_GOOD, "共通", "途中式・メモが丁寧", "ノートや途中式を丁寧に書きながら、落ち着いて問題に向き合えていました。", 20, "ON", ""],
    [CAT_GOOD, "共通", "自分から質問できた", "分からない箇所をそのままにせず、自分から積極的に質問できた点がとても良かったです。", 30, "ON", ""],
    [CAT_GOOD, "共通", "最後まで集中が持続", "授業の最初から最後まで集中力を切らさず、粘り強く取り組むことができました。", 40, "ON", ""],
    [CAT_GOOD, "共通", "小テストで目標達成", "小テストに向けてしっかり準備をしてきてくれており、日々の努力が結果に表れていました。", 50, "ON", ""],
    [CAT_GOOD, "共通", "前回の内容が定着", "前回学習した内容がしっかり定着しており、スムーズに次の単元へ進むことができました。", 60, "ON", ""],
    [CAT_GOOD, "共通", "解くスピードが上がった", "反復の成果が出ており、以前よりもテンポよく問題を解けるようになってきました。", 70, "ON", ""],

    # --- 🚀 今後のフォロー（保護者連絡②） ---
    [CAT_FOLLOW, "共通", "次回冒頭で類題チェック", "次回の授業冒頭で本日の類題チェックを行い、確実に自力で解ける状態まで定着させていきます。", 10, "ON", ""],
    [CAT_FOLLOW, "共通", "基礎問題から反復定着", "まずは基礎問題の正答率を安定させることを最優先に、スモールステップで反復指導してまいります。", 20, "ON", ""],
    [CAT_FOLLOW, "共通", "小テストで暗記を強化", "小テストでの反復確認を継続しながら、重要事項の抜け漏れを着実に減らしていきます。", 30, "ON", ""],
    [CAT_FOLLOW, "共通", "宿題の丸付け・直し確認", "次回も宿題の進み具合と解き直しのやり方を一緒に確認しながら、学習リズムを整えてまいります。", 40, "ON", ""],
    [CAT_FOLLOW, "共通", "テスト範囲の学校ワーク優先", "定期テストに向けて学校ワークの仕上がりを確認しつつ、苦手単元を優先的にフォローしていきます。", 50, "ON", ""],
    [CAT_FOLLOW, "共通", "応用・実践問題へステップアップ", "基礎が安定してきているため、次回以降は入試やテストを意識した実践問題にも挑戦していきます。", 60, "ON", ""],

    # --- 🎒 持ち物 ---
    [CAT_BRING, "共通", "いつものテキスト", "いつものテキスト", 10, "ON", ""],
    [CAT_BRING, "共通", "学校ワーク", "学校ワーク", 20, "ON", ""],
    [CAT_BRING, "共通", "学校の教科書", "学校の教科書", 30, "ON", ""],
    [CAT_BRING, "共通", "ノート・筆記用具", "ノート", 40, "ON", ""],
    [CAT_BRING, "共通", "過去問・プリント", "過去問・プリント", 50, "ON", ""],
    [CAT_BRING, "共通", "テスト結果表・通知表", "テスト結果表・通知表", 60, "ON", ""],

    # --- 🔒 引継ぎ（保護者非公開） ---
    [CAT_HANDOVER, "共通", "次回小テストから", "次回は冒頭で小テストから実施してください。", 10, "ON", ""],
    [CAT_HANDOVER, "共通", "テキスト続きから", "本日のテキストの続きから進めてください。", 20, "ON", ""],
    [CAT_HANDOVER, "共通", "宿題の直し優先確認", "次回は宿題の丸付けと間違い直しを最初に確認してください。", 30, "ON", ""],
    [CAT_HANDOVER, "共通", "褒め多めで対応", "自信をつけたいタイミングなので、できた点を最初に多めに褒めて進めてください。", 40, "ON", ""],
    [CAT_HANDOVER, "共通", "学校ワーク進捗確認", "定期テストに向けて学校ワークの進捗を確認してください。", 50, "ON", ""],
]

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
    return [dict(zip(REPORT_CHIP_HEADERS, row)) for row in DEFAULT_REPORT_CHIPS]


def _normalize_unit_text(text: str) -> str:
    """一次/1次・全角半角・空白などの表記揺れを吸収する"""
    s = unicodedata.normalize("NFKC", str(text or "")).lower()
    s = re.sub(r"[\s\u3000・:：\-－_（）()「」『』]", "", s)
    # よくある漢数字の揺れ（一次関数 / 1次関数 等）を統一
    s = s.replace("一次", "1次").replace("二次", "2次").replace("三次", "3次")
    return s


def detect_units_from_progress(progress_entries: list[dict], page_master: dict | None) -> dict:
    """
    テキスト名＋開始P/終了P（またはMyeトレの選択単元）から、
    「テキスト情報一覧」のページ範囲と照合して該当単元名を自動特定する。

    progress_entries の例:
      [
        {"text": "iワーク中2数学", "start": 42, "end": 45},
        {"text": "Myeトレ英語", "units": ["現在進行形"]}
      ]

    戻り値:
      {
        "all_units": ["連立方程式の利用", ...],
        "by_text": {"iワーク中2数学": ["連立方程式の利用"]}
      }
    """
    page_master = page_master or {}
    all_units = []
    by_text = {}

    for entry in (progress_entries or []):
        t_name = str(entry.get("text", "")).strip()
        if not t_name:
            continue

        matched_for_entry = []

        # 1) Myeトレなど直接単元名が入っている場合
        direct_units = entry.get("units")
        if direct_units:
            for u in direct_units:
                u_str = str(u or "").strip()
                if u_str and u_str not in ("-", "nan"):
                    matched_for_entry.append(u_str)

        # 2) ページ範囲から「テキスト情報一覧」を照合
        s_raw = entry.get("start")
        e_raw = entry.get("end")
        if s_raw is not None and e_raw is not None:
            try:
                s_p = int(s_raw)
                e_p = int(e_raw)
            except (ValueError, TypeError):
                s_p, e_p = 0, 0

            if e_p > 0:
                if s_p <= 0:
                    s_p = e_p
                if s_p > e_p:
                    s_p, e_p = e_p, s_p

                chapters = page_master.get(t_name, [])
                for ch in chapters:
                    c_start = ch.get("start")
                    c_end = ch.get("end")
                    if c_start is None or c_end is None:
                        continue
                    # ページ区間が1ページでも重なれば該当単元と判定
                    if s_p <= c_end and e_p >= c_start:
                        u_name = str(ch.get("unit_name", "")).strip()
                        ch_label = str(ch.get("chapter", "")).strip()
                        resolved = u_name if (u_name and u_name != "-") else ch_label
                        if resolved and resolved != "-":
                            matched_for_entry.append(resolved)

        if matched_for_entry:
            by_text.setdefault(t_name, [])
            for u_name in matched_for_entry:
                if u_name not in by_text[t_name]:
                    by_text[t_name].append(u_name)
                if u_name not in all_units:
                    all_units.append(u_name)

    return {"all_units": all_units, "by_text": by_text}


def _is_chip_enabled(raw_val) -> bool:
    s = str(raw_val if raw_val is not None else "").strip().upper()
    return s not in ("", "OFF", "FALSE", "0", "×", "NO", "無効")


def _parse_sort_order(raw_val) -> int:
    try:
        return int(float(str(raw_val).strip()))
    except Exception:
        return 999


def _matches_unit_keywords(raw_keywords: str, detected_units: list[str]) -> bool:
    """単元キーワード（カンマ/読点/スラッシュ区切り）が検出単元のいずれかに部分一致するか判定"""
    kw_str = str(raw_keywords or "").strip()
    if not kw_str or not detected_units:
        return False

    norm_units = [_normalize_unit_text(u) for u in detected_units if str(u or "").strip()]
    if not norm_units:
        return False

    keywords = [k.strip() for k in re.split(r"[,，、/\n|]+", kw_str) if k.strip()]
    for kw in keywords:
        norm_kw = _normalize_unit_text(kw)
        if not norm_kw:
            continue
        for nu in norm_units:
            if norm_kw in nu or nu in norm_kw:
                return True
    return False


def get_chips_for_category(
    chips_rows: list[dict],
    category: str,
    subject: str | None = None,
    detected_units: list[str] | None = None,
) -> list[dict]:
    """
    指定カテゴリ・対象科目・自動判定単元に該当する有効チップを返す。
    優先順位：単元専用ヒット（🎯付き） → 科目専用 → 全科目共通
    """
    if not chips_rows:
        chips_rows = default_report_chips_as_dicts()

    subj_clean = str(subject or "").strip()
    detected_units = [str(u).strip() for u in (detected_units or []) if str(u).strip()]

    matched = []
    seen_display = set()

    for row in chips_rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("カテゴリ", "")).strip() != category:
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

        raw_unit_kw = str(row.get("単元キーワード", "")).strip()
        is_unit_specific = False
        if raw_unit_kw:
            # 単元キーワード指定ありのチップは、該当単元にヒットした時のみ表示する
            if not _matches_unit_keywords(raw_unit_kw, detected_units):
                continue
            is_unit_specific = True

        label = str(row.get("表示ラベル", "")).strip()
        text = str(row.get("出力文言", "")).strip()
        if not label or not text:
            continue

        display_label = f"{UNIT_CHIP_PREFIX}{label}" if (is_unit_specific and not label.startswith(UNIT_CHIP_PREFIX)) else label
        if display_label in seen_display:
            continue

        seen_display.add(display_label)
        # 優先順位：0=単元専用ヒット, 1=科目専用, 2=共通
        priority = 0 if is_unit_specific else (1 if row_subj != "共通" else 2)
        matched.append({
            "label": label,
            "display_label": display_label,
            "text": text,
            "subject": row_subj,
            "is_unit_specific": is_unit_specific,
            "order": _parse_sort_order(row.get("並び順", 999)),
            "_priority": priority,
        })

    matched.sort(key=lambda x: (x["_priority"], x["order"], x["label"]))
    return matched


def _ensure_period(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    if s[-1] in ("。", "！", "!", "？", "?", "」", "）", ")"):
        return s
    return s + "。"


def _format_units_suffix(units: list[str]) -> str:
    clean = [str(u).strip() for u in (units or []) if str(u or "").strip()]
    if not clean:
        return ""
    if len(clean) <= 3:
        return "・".join(clean)
    return "・".join(clean[:3]) + " 等"


def _format_progress_intro(
    subject: str,
    text_name: str,
    advanced_p: str,
    units_by_text: dict[str, list[str]] | None = None,
) -> str:
    """当日のテキスト・進捗＋自動特定された単元名から導入1文を自動生成する"""
    adv_clean = str(advanced_p or "").strip()
    txt_clean = str(text_name or "").strip()
    units_by_text = units_by_text or {}

    if adv_clean and adv_clean != "-":
        lines = []
        used_text_units = set()
        for raw_line in adv_clean.splitlines():
            line = raw_line.strip()
            if not line or line == "-":
                continue
            if line.endswith(": -") or line.endswith("：-"):
                t_part = re.sub(r"[:：]\s*-$", "", line).strip()
                u_suffix = _format_units_suffix(units_by_text.get(t_part, []))
                formatted = f"{t_part}（{u_suffix}）" if (u_suffix and u_suffix not in t_part) else t_part
            elif ":" in line:
                left, right = line.split(":", 1)
                t_part = left.strip()
                p_part = right.strip()
                u_list = units_by_text.get(t_part, [])
                u_suffix = _format_units_suffix(u_list)
                # Myeトレ等で既に単元名が p_part に含まれている場合は重複させない
                if u_suffix and t_part not in used_text_units and u_suffix not in p_part:
                    formatted = f"{t_part}（{p_part}：{u_suffix}）"
                    used_text_units.add(t_part)
                else:
                    formatted = f"{t_part}（{p_part}）"
            else:
                formatted = line
            if formatted:
                lines.append(formatted)
        if lines:
            return f"本日は「{'・'.join(lines)}」に取り組みました。"

    if txt_clean and txt_clean != "-":
        return f"本日は「{txt_clean}」に取り組みました。"

    if subject:
        return f"本日は{subject}の学習に取り組みました。"
    return ""


def _lookup_texts(
    selected_labels: list[str],
    chips_rows: list[dict],
    category: str,
    subject: str | None,
    detected_units: list[str] | None = None,
) -> list[str]:
    if not selected_labels:
        return []
    available = get_chips_for_category(chips_rows, category, subject=subject, detected_units=detected_units)
    label_to_text = {}
    for c in available:
        label_to_text[c["display_label"]] = c["text"]
        label_to_text[c["label"]] = c["text"]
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
    detected_units: list[str] | None = None,
    units_by_text: dict[str, list[str]] | None = None,
) -> dict:
    """
    選択された事実データ・自動判定単元・チップ・任意の具体1行から、
    0秒で5枠と結合済み文面を組み立てる。
    """
    chips_rows = chips_rows or default_report_chips_as_dicts()
    detected_units = detected_units or []

    stumble_texts = _lookup_texts(selected_stumbles or [], chips_rows, CAT_STUMBLE, subject, detected_units)
    intro_sentence = _format_progress_intro(subject, text_name, advanced_p, units_by_text=units_by_text)

    topic_parts = []
    if intro_sentence and (stumble_texts or selected_tips or selected_exercises or specific_note.strip() or detected_units):
        topic_parts.append(intro_sentence)
    topic_parts.extend(stumble_texts)
    adv_topic = "".join(topic_parts).strip()

    tip_texts = _lookup_texts(selected_tips or [], chips_rows, CAT_TIP, subject, detected_units)
    adv_tip = "".join(tip_texts).strip()

    exercise_texts = _lookup_texts(selected_exercises or [], chips_rows, CAT_EXERCISE, subject, detected_units)
    adv_hw = "".join(exercise_texts).strip()

    good_texts = _lookup_texts(selected_goods or [], chips_rows, CAT_GOOD, subject, detected_units)
    p_done_parts = []
    conc_phrase = _CONC_SAFE_PHRASES.get(str(concentration or "").strip(), "")
    reac_phrase = _REAC_SAFE_PHRASES.get(str(reaction or "").strip(), "")
    if conc_phrase:
        p_done_parts.append(conc_phrase)
    if good_texts:
        p_done_parts.extend(good_texts)
    elif reac_phrase:
        p_done_parts.append(reac_phrase)

    clean_specific = _ensure_period(specific_note)
    if clean_specific:
        p_done_parts.append(clean_specific)
    p_done = "".join(p_done_parts).strip()

    follow_texts = _lookup_texts(selected_follows or [], chips_rows, CAT_FOLLOW, subject, detected_units)
    p_plan = "".join(follow_texts).strip()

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
    chips_rows = chips_rows or default_report_chips_as_dicts()
    items = _lookup_texts(selected_labels or [], chips_rows, CAT_BRING, subject=None)
    custom = str(custom_text or "").strip()
    if custom:
        items.append(custom)
    return "、".join(list(dict.fromkeys([x for x in items if x])))


def compose_handover_text(selected_labels: list[str], custom_text: str, chips_rows: list[dict] | None = None) -> str:
    chips_rows = chips_rows or default_report_chips_as_dicts()
    lines = _lookup_texts(selected_labels or [], chips_rows, CAT_HANDOVER, subject=None)
    custom = str(custom_text or "").strip()
    if custom:
        lines.append(custom)
    return "\n".join([x for x in lines if x]).strip()