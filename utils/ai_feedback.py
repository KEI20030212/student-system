import google.generativeai as genai
import streamlit as st
import json
import os
import tempfile
import time

def generate_ai_feedback(student_name, subject, homework_status, concentration, report_text):
    """
    授業ログからAIフィードバック(Y列)とスコア(Z列)を自動生成する関数
    """
    try:
        genai.configure(api_key=st.secrets["GEMINI_API_KEY"])
    except Exception as e:
        return "B", f"APIキー設定エラー: {str(e)}"

    ai_model_name = st.secrets.get("GEMINI_MODEL_NAME", "gemini-3.6-flash")
    model = genai.GenerativeModel(ai_model_name)
    
    prompt = f"""
    あなたは学習塾で多数の講師を育成してきた、指導力とコミュニケーション能力に優れた「ベテラン教室長」です。
    以下の講師が作成した授業報告書（ログ）を読み、講師のモチベーションを高めつつ、報告書の質を底上げするための「フィードバック」と「品質スコア」を出力してください。

    【今回の授業情報】
    ・生徒名: {student_name}
    ・科目: {subject}
    ・宿題の実施状況: {homework_status}
    ・授業中の様子: {concentration}
    ・講師の報告コメント: {report_text}

    【評価基準（スコア）】
    S (最高): 生徒の「具体的なつまずき箇所」と「それに対する指導内容（どう教えたか）」、さらに「次回の改善策・引継ぎ」がセットで明確に書かれている。
    A (良好): 指導内容は書かれているが、やや抽象的（例：「二次関数が苦手でした」のみで、どう教えたかの記載が薄い等）。あと一歩でS。
    B (改善が必要): 事実の羅列（「〇〇ページまで進みました」「集中していました」）のみで、講師の考察や指導内容が書かれていない。
    C (要指導): 文字数が極端に少ない。または、「全然やってきませんでした」などネガティブな事実のみで、改善に向けた講師からのアプローチがない。

    【フィードバックの書き方（超重要）】
    以下の構成で、温かみのある先輩のようなトーンで書いてください（150〜250文字程度）。
    1. 承認: まずは「お疲れ様です！」と労い、報告内容の中で良かった点（具体的に書けている点や、生徒への向き合い方）を必ず1つ見つけて褒める。
    2. 助言: スコアがA以下の場合は、「次回はこうすると、保護者や次の担当講師にさらに伝わりやすくなりますよ！」という前向きなアドバイスを添える。
    3. 例文の提示: スコアがBまたはCの場合、単に注意するのではなく、「例えば『〜〜』のように一言添えてもらえると助かります！」と、具体的なお手本（例文）をAI自身が考えて提示する。
    4. 禁止事項: 「分析します」「提案します」「〜と推測されます」といったAI特有の機械的な表現は絶対に使わず、チャットツールで人間が送るような自然な言葉遣いにすること。

    【出力形式】
    以下のJSON形式でのみ出力してください。JSON以外の挨拶や解説は絶対に含めないでください。
    {{
        "score": "S, A, B, Cのいずれか",
        "comment": "講師へのフィードバックコメント"
    }}
    """
    
    try:
        # AIに考えてもらう
        response = model.generate_content(prompt)
        response_text = response.text.strip()
        
        # 🌟 改善：AIが余計な文字をつけてきても、データ部分だけを抜き取る処理
        clean_text = response_text
        if "```json" in clean_text:
            clean_text = clean_text.split("```json")[1].split("```")[0].strip()
        elif "```" in clean_text:
            clean_text = clean_text.split("```")[1].strip()
            
        try:
            # データをシステムで使える形に変換
            result = json.loads(clean_text)
            return str(result.get("score", "B")), str(result.get("comment", response_text))
            
        except json.JSONDecodeError:
            # 🌟 失敗した場合、AIが何を喋ったのかをそのままスプレッドシートに書き込む（原因特定用）
            return "B", f"【AI回答の形式エラー】{response_text}"
            
    except Exception as e:
        # 🌟 APIの通信そのものに失敗した場合、本当のエラー理由を書き込む
        error_msg = str(e)
        if "403" in error_msg or "API_KEY_INVALID" in error_msg:
            return "B", "APIキーが間違っているか、有効になっていません。(認証エラー)"
        else:
            return "B", f"API通信エラー: {error_msg}"
        

def generate_conference_summary(student_name, target_goal, hw_rate, attendance_rate, total_quiz, weak_points_text):
    """
    面談レポート用の総合学習アドバイスを生成する関数
    """
    try:
        genai.configure(api_key=st.secrets["GEMINI_API_KEY"])
    except Exception as e:
        return f"APIキー設定エラー: {str(e)}"

    # ※モデル名は最新の軽量高速モデル gemini-1.5-flash を推奨します
    ai_model_name = st.secrets.get("GEMINI_MODEL_NAME", "gemini-1.5-flash")
    model = genai.GenerativeModel(ai_model_name)
    
    prompt = f"""
    あなたは学習塾のベテラン教室長です。
    面談に向けて、以下の生徒の学習データを分析し、保護者と生徒に向けた温かく前向きな「総合学習アドバイス」を作成してください。

    【生徒情報】
    ・生徒名: {student_name}
    ・目標/志望校: {target_goal}
    ・宿題実施率: {hw_rate}
    ・出席率: {attendance_rate}
    ・小テスト実施回数: {total_quiz}回
    ・苦手傾向の単元（直近）: {weak_points_text}

    【作成の条件（重要）】
    1. 構成: まずは生徒の頑張り（宿題や出席、小テストの回数など）を具体的に数字を挙げて褒めてください。
    2. 課題へのアプローチ: 「苦手傾向の単元」がある場合は、それをどう克服していくか、塾での対策を含めた前向きなアドバイスを書いてください。（「特になし」の場合は、今のペースを維持することの重要性を伝えてください）
    3. 目標への道筋: 志望校や目標に向けて、今後ご家庭と塾でどのように連携していくかを示してください。
    4. トーン: 保護者に安心感を与え、生徒のモチベーションが上がるような、丁寧で温かみのある「です・ます」調にしてください。AI特有の機械的な表現（「分析します」「提案します」など）は禁止です。
    5. 文字数: 300〜400文字程度で、段落を適度に分けて読みやすくしてください。
    """
    
    try:
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        error_msg = str(e)
        if "403" in error_msg or "API_KEY" in error_msg:
            return "APIキーが間違っているか、有効になっていません。(認証エラー)"
        else:
            return f"AI生成エラー: {error_msg}"


def _extract_json_object(raw_text: str) -> dict:
    """AI出力テキストからJSONオブジェクトを安全に取り出す"""
    clean = str(raw_text or "").strip()
    if "```json" in clean:
        clean = clean.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in clean:
        clean = clean.split("```", 1)[1].split("```", 1)[0].strip()
    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        start = clean.find("{")
        end = clean.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(clean[start:end + 1])
        raise


def transcribe_interview_audio(file_bytes, file_name, mime_type, student_name="", participants=""):
    """
    三者面談の音声データをGemini Files APIへ一時アップロードし、
    話者ラベル付きの日本語文字起こし全文を生成する。
    """
    try:
        genai.configure(api_key=st.secrets["GEMINI_API_KEY"])
    except Exception as e:
        return False, f"APIキー設定エラー: {e}"

    ai_model_name = st.secrets.get("GEMINI_MODEL_NAME", "gemini-2.5-flash")
    _, ext = os.path.splitext(str(file_name or "audio.m4a"))
    if not ext:
        ext = ".m4a"

    tmp_path = None
    uploaded_file = None

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name

        uploaded_file = genai.upload_file(path=tmp_path, mime_type=mime_type or "audio/mp4")

        # 音声ファイルが ACTIVE になるまで待機（最大3分）
        waited = 0
        while getattr(uploaded_file, "state", None) and uploaded_file.state.name == "PROCESSING":
            if waited >= 180:
                return False, "音声ファイルの処理がタイムアウトしました。ファイルを短く分割してお試しください。"
            time.sleep(3)
            waited += 3
            uploaded_file = genai.get_file(uploaded_file.name)

        if getattr(uploaded_file, "state", None) and uploaded_file.state.name == "FAILED":
            return False, "Gemini側で音声ファイルの読み込みに失敗しました（対応形式: m4a / mp3 / wav / ogg）。"

        model = genai.GenerativeModel(ai_model_name)
        prompt = f"""
あなたは学習塾の書記担当者です。添付した三者面談の音声を、正確かつ読みやすい日本語で文字起こししてください。

【面談メタ情報】
・生徒名: {student_name or '不明'}
・同席者: {participants or '教室長・保護者・生徒'}

【文字起こしルール】
1. 話者を文脈から判別し、発言ごとに「教室長:」「保護者:」「生徒:」（判別不能時は「話者:」）のようにラベルを付けて改行する。
2. 重要な数値（点数・内申・偏差値・志望校名・科目名・日時・回数・金額など）は省略せず正確に書き起こす。
3. 「えー」「あのー」などの不要なフィラーは適度に整えつつ、保護者の感情・不満・不安のニュアンスは消さずに残す。
4. 要約や感想は書かず、文字起こし本文のみを出力する。
""".strip()

        response = model.generate_content([uploaded_file, prompt])
        transcript = (response.text or "").strip()
        if not transcript:
            return False, "文字起こし結果が空でした。音声が録音されているかご確認ください。"
        return True, transcript

    except Exception as e:
        return False, f"文字起こしエラー: {e}"

    finally:
        if uploaded_file is not None:
            try:
                genai.delete_file(uploaded_file.name)
            except Exception:
                pass
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


def summarize_interview_transcript(
    transcript_text,
    student_name,
    interview_type="定期三者面談",
    participants="",
    student_context="",
):
    """
    三者面談の文字起こし（または手書きメモ）から、
    教室運営・Phase 3のAI対応に直結する構造化JSONを生成する。
    """
    try:
        genai.configure(api_key=st.secrets["GEMINI_API_KEY"])
    except Exception as e:
        return False, f"APIキー設定エラー: {e}"

    ai_model_name = st.secrets.get("GEMINI_MODEL_NAME", "gemini-2.5-flash")
    model = genai.GenerativeModel(ai_model_name)

    prompt = f"""
あなたは学習塾のベテラン教室長・運営責任者です。
以下の三者面談の記録（文字起こしまたはメモ）を読み、教室長・担当講師・保護者対応に必要な情報を抜け漏れなく構造化してください。

【面談情報】
・生徒名: {student_name}
・面談種別: {interview_type}
・同席者: {participants or '不明'}
・生徒の基本背景: {student_context or '特記なし'}

【面談記録】
{transcript_text}

【リスク判定の基準】
- "高": 退塾・転塾の示唆、講師・指導・報告書・料金への明確な不満やクレーム、強い不信感がある
- "中": 成績停滞・宿題負荷・志望校への強い不安や、指導方針の微調整要望がある
- "低": 概ね前向き・順調で、通常の学習相談や進捗確認にとどまる

【出力形式】
必ず以下のJSON形式のみで出力してください。該当項目がない場合は空文字 "" を入れてください。複数ある項目は改行区切りの箇条書き（・〜）にしてください。
{{
  "summary": "面談全体の要約（3〜5行、結論と雰囲気を含める）",
  "parent_requests": "保護者からの具体的な要望（指導・進度・宿題・志望校・連絡方法など）",
  "concerns": "保護者・生徒が抱えている不安や悩み",
  "decisions": "面談で合意した決定事項（科目・回数・講習・学習方針・次回予定など）",
  "action_manager": "教室長が対応すべき次回アクション（期限があれば併記）",
  "action_teacher": "担当講師へ共有・指示する指導ポイント",
  "action_family": "生徒本人・ご家庭で取り組む約束ごと",
  "care_note_draft": "今後の報告書作成や接し方で全講師が注意すべき『保護者配慮メモ』追記案（1〜2行。特になければ空文字）",
  "risk_level": "高, 中, 低 のいずれか1文字",
  "risk_reason": "リスク判定の根拠（1〜2行）"
}}
""".strip()

    try:
        try:
            response = model.generate_content(
                prompt,
                generation_config={"response_mime_type": "application/json"},
            )
        except Exception:
            response = model.generate_content(prompt)

        parsed = _extract_json_object(response.text)

        def _as_str(val):
            if isinstance(val, list):
                return "\n".join([f"・{str(x).lstrip('・- ')}" for x in val if str(x).strip()])
            return str(val or "").strip()

        risk_raw = _as_str(parsed.get("risk_level", "低"))
        risk_clean = "高" if "高" in risk_raw else ("中" if "中" in risk_raw else "低")

        return True, {
            "summary": _as_str(parsed.get("summary")),
            "parent_requests": _as_str(parsed.get("parent_requests")),
            "concerns": _as_str(parsed.get("concerns")),
            "decisions": _as_str(parsed.get("decisions")),
            "action_manager": _as_str(parsed.get("action_manager")),
            "action_teacher": _as_str(parsed.get("action_teacher")),
            "action_family": _as_str(parsed.get("action_family")),
            "care_note_draft": _as_str(parsed.get("care_note_draft")),
            "risk_level": risk_clean,
            "risk_reason": _as_str(parsed.get("risk_reason")),
        }
    except Exception as e:
        return False, f"構造化要約エラー: {e}"
    
# ==========================================================
# ✨ 授業報告書の任意AI清書（4重ガード付き：エラー時は一切反映しない）
# ==========================================================

_AI_NG_OUTPUT_MARKERS = (
    "429",
    "quota",
    "resourceexhausted",
    "apiキー",
    "apiエラー",
    "traceback",
    "exception",
    "申し訳ありませんが",
    "承知いたしました",
    "以下に書き換え",
    "json",
)


def is_ai_report_rewrite_enabled() -> bool:
    """
    Secretsのスイッチ（ENABLE_AI_REPORT_REWRITE）とAPIキー有無を確認する。
    無料枠がすぐ枯渇する場合は Secrets に ENABLE_AI_REPORT_REWRITE = false を書くだけで隠せる。
    """
    try:
        api_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
        if not api_key:
            return False
        raw_flag = st.secrets.get("ENABLE_AI_REPORT_REWRITE", True)
        if isinstance(raw_flag, bool):
            return raw_flag
        return str(raw_flag).strip().lower() not in ("false", "0", "off", "no")
    except Exception:
        return False


def _parse_json_safely(raw_text: str) -> dict:
    clean = str(raw_text or "").strip()
    if "```json" in clean:
        clean = clean.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in clean:
        clean = clean.split("```", 1)[1].split("```", 1)[0].strip()
    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        start = clean.find("{")
        end = clean.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(clean[start:end + 1])
        raise


def _validate_rewritten_field(original: str, rewritten: str) -> bool:
    """AI出力が空・異常短縮・エラー文混入していないかを検証する"""
    orig = str(original or "").strip()
    new = str(rewritten or "").strip()

    # 元が空なら空でもOK
    if not orig:
        return len(new) <= 1000

    # 元に内容があったのに消えた／極端に短すぎる／長すぎる場合は拒否
    if not new:
        return False
    if len(new) < 15 and len(orig) >= 25:
        return False
    if len(new) > 1500:
        return False

    low = new.lower()
    for marker in _AI_NG_OUTPUT_MARKERS:
        if marker in low:
            return False
    return True


def rewrite_report_safely(
    student_name: str,
    subject: str,
    draft_advice: str,
    draft_parent_msg: str,
    parent_care_note: str = "",
    student_type_advice: str = "",
    specific_note: str = "",
    timeout_sec: int = 15,
):
    """
    選択チップで組み立てた授業報告書を自然な日本語へ整える任意リライト関数。

    【4重ガード】
    1. Secretsスイッチ確認（OFF時は即スキップ）
    2. リトライなし・短タイムアウト（待ち時間で現場を止めない）
    3. 通信エラー・429時は (False, メッセージ) を返し、元の報告書を一切書き換えない
    4. 出力バリデーションで空文字・異常短縮・エラー文混入をブロック
    """
    # ガード1：Secretsスイッチ確認
    if not is_ai_report_rewrite_enabled():
        return False, "現在AI清書機能はオフになっています（チップ作成済みの文章をそのままご利用ください）。"

    orig_adv = str(draft_advice or "").strip()
    orig_par = str(draft_parent_msg or "").strip()
    if not orig_adv and not orig_par:
        return False, "清書する元の文章がまだありません。先にチップを選択するかメモを入力してください。"

    try:
        genai.configure(api_key=st.secrets["GEMINI_API_KEY"])
    except Exception:
        return False, "AI設定を読み込めなかったため、元の文章をそのまま維持しました。"

    ai_model_name = st.secrets.get("GEMINI_MODEL_NAME", "gemini-2.5-flash")
    model = genai.GenerativeModel(ai_model_name)

    prompt = f"""
あなたは個別指導塾の丁寧な教室長です。
以下の「選択チップから自動組み立てした授業報告書の下書き」を、定型文らしさ（つなぎ目の不自然さ）を取り除いた自然で温かみのある保護者向け文章へ整えてください。

【絶対ルール】
1. 元の下書きに書かれていない事実（点数・ページ数・テキスト名・小テスト結果・宿題内容・予定など）は絶対に捏造・追加しない。
2. 元の下書きにある固有名詞・ページ数・具体的なエピソードは省略せず残す。
3. 丁寧な「です・ます」調で書く。生徒を否定する表現や保護者への強い催促表現は避け、前向きな表現にする。
4. 元の「学習アドバイス」が空なら "advice" も空文字、元の「本日の様子・ご連絡事項」が空なら "parent_msg" も空文字のままにする。
5. 各欄とも元の文字数から大きく増減させない（目安：1〜1.2倍、読みやすい段落構成にする）。

【参考情報（文章のトーン調整のみに使用し、配慮メモ自体は保護者へ引用しないこと）】
・生徒名: {student_name}
・科目: {subject}
・生徒タイプ別方針: {student_type_advice or '特記なし'}
・保護者配慮メモ（最優先で順守）: {parent_care_note or '特記なし'}
・講師が添えた具体1行: {specific_note or 'なし'}

【元の下書き：学習アドバイス】
{orig_adv}

【元の下書き：本日の様子・ご連絡事項】
{orig_par}

【出力形式】
必ず以下のJSON形式のみで出力してください。前置きや解説は不要です。
{{
  "advice": "整えた学習アドバイス",
  "parent_msg": "整えた本日の様子・ご連絡事項"
}}
""".strip()

    # ガード2 & 3：リトライなし・短タイムアウトで1回のみ実行
    try:
        try:
            response = model.generate_content(
                prompt,
                generation_config={"response_mime_type": "application/json"},
                request_options={"timeout": timeout_sec},
            )
        except TypeError:
            # 古いSDKで request_options / generation_config 未対応の場合のみ通常呼び出し
            response = model.generate_content(prompt)

        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            return False, "AIから空の応答が返ったため、元の文章をそのまま維持しました。"

        parsed = _parse_json_safely(raw_text)
        if not isinstance(parsed, dict):
            return False, "AI応答の形式が不正だったため、元の文章をそのまま維持しました。"

        new_adv = str(parsed.get("advice", "")).strip() if orig_adv else ""
        new_par = str(parsed.get("parent_msg", "")).strip() if orig_par else ""

        # ガード4：中身バリデーション
        if not _validate_rewritten_field(orig_adv, new_adv) or not _validate_rewritten_field(orig_par, new_par):
            return False, "AI出力の安全性チェックを通過できなかったため、元の文章をそのまま維持しました。"

        return True, {
            "advice": new_adv,
            "parent_msg": new_par,
        }

    except Exception as e:
        err_low = str(e).lower()
        if "429" in err_low or "quota" in err_low or "resourceexhausted" in err_low:
            return False, "現在AIが混み合っている（無料枠上限）ため、チップ作成済みの文章をそのまま維持しました。"
        if "timeout" in err_low or "deadline" in err_low:
            return False, "AIの応答に時間がかかったため中断し、元の文章をそのまま維持しました。"
        return False, "AI通信エラーが発生したため、元の文章をそのまま維持しました。"