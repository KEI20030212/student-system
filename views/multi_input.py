# views/multi_input.py

import streamlit as st
import datetime
import time
import re
import pandas as pd

from utils.g_sheets import (
    get_student_master,
    get_all_teacher_names,
    save_to_spreadsheet,
    save_logs_to_spreadsheet,
    update_student_homework_rate,
    add_new_textbook,
    get_textbook_master,
    get_textbook_page_master,
    save_quizzes_to_dedicated_sheet,
    get_quiz_master_dict,
    get_type_advice_dict,
    save_draft_to_sheet,
    load_draft_from_sheet,
    delete_draft_from_sheet,
    get_all_logs,
    save_school_work_progress_logs,
    get_report_chips_master,
)
from utils.calc_logic import (
    calculate_hw_rate,
    calculate_quiz_points,
    calculate_motivation_rank,
)
from utils.api_guard import robust_api_call
from utils.report_guard import (
    REPHRASE_GUIDE_MARKDOWN,
    REPORT_HEADING_ADVICE,
    REPORT_HEADING_PARENT,
    REPORT_HEADING_TRIAL_ADVICE,
    REPORT_HEADING_TRIAL_PARENT,
    get_parent_care_note,
    evaluate_split_report_quality,
)
from utils.report_composer import (
    CAT_STUMBLE,
    CAT_TIP,
    CAT_EXERCISE,
    CAT_GOOD,
    CAT_FOLLOW,
    CAT_BRING,
    CAT_HANDOVER,
    detect_units_from_progress,
    get_chips_for_category,
    compose_split_report,
    compose_bring_text,
    compose_handover_text,
)
from utils.ai_feedback import (
    is_ai_report_rewrite_enabled,
    rewrite_report_safely,
)


# --- 🚀 キャッシュ取得ラッパー群 ---
def cached_get_student_master():
    df = robust_api_call(get_student_master, fallback_value=pd.DataFrame())
    return df.copy() if not df.empty else df


def safe_get_teacher_names():
    lst = robust_api_call(get_all_teacher_names, fallback_value=[])
    return list(lst)


def cached_get_textbook_master():
    dct = robust_api_call(get_textbook_master, fallback_value={})
    return dict(dct)

def cached_get_textbook_page_master():
    dct = robust_api_call(get_textbook_page_master, fallback_value={})
    return dict(dct)

def cached_get_quiz_master():
    dct = robust_api_call(get_quiz_master_dict, fallback_value={})
    return dict(dct)


def cached_get_type_advice():
    dct = robust_api_call(get_type_advice_dict, fallback_value={})
    return dict(dct)


def cached_get_all_logs():
    df = robust_api_call(get_all_logs, fallback_value=pd.DataFrame())
    return df.copy() if not df.empty else df


def cached_get_report_chips():
    rows = get_report_chips_master()
    return [dict(r) for r in rows] if rows else []


# 🌟 クラウド下書き保存の対象プレフィックス（新選択式キー＋既存互換キー）
DRAFT_PREFIXES = (
    "class_date_", "class_type_",
    "sb_", "sel_student_", "new_name_", "att_", "late_", "sub_", "texts_", "new_usage_text_",
    "adv_start_", "adv_end_", "adv_unit_", "adv_ranges_num_", "adv_s_", "adv_e_",
    "q_toggle_", "num_q_", "q_name_", "q_chap_", "q_score_", "w_",
    "hw_mode_", "cont_", "hw_forgot_", "done_start_", "done_end_", "conc_", "reac_",
    "hw_texts_", "new_hw_text_", "n_start_", "n_end_", "hw_unit_",
    "advc_", "p_msg_", "next_h_", "d_s_", "d_e_", "n_s_", "n_e_", "hw_ranges_num_",
    "hw_reason_", "hw_fix_", "bring_", "sw_toggle_", "num_sw_", "sw_text_", "sw_s_", "sw_e_",
    "next_cont_", "warn_ack_",
    "chip_stumble_", "chip_tip_", "chip_ex_", "chip_good_", "chip_follow_",
    "chip_bring_", "chip_ho_", "spec_note_",
    "rpt_mode_", "rpt_sig_", "rpt_adv_final_", "rpt_par_final_",
    "rpt_undo_adv_", "rpt_undo_par_",
)

ATT_CONTINUOUS_AUTO = "出席（連続コマ・報告書省略）"

TIME_SLOTS = [
    "Aコマ目 (9:30~11:00)", "Bコマ目 (11:10~12:40)",
    "0コマ目 (13:10~14:40)", "1コマ目 (14:50~16:20)",
    "2コマ目 (16:40~18:10)", "3コマ目 (18:20~19:50)", "4コマ目 (20:00~21:30)",
]

ATTENDANCE_OPTIONS = [
    "出席（通常）",
    "出席（振替授業を消化）",
    "欠席（後日振替あり）",
    "欠席（振替なし）",
]

SUBJECT_OPTIONS = ["英語", "数学", "国語", "理科", "社会"]
CONCENTRATION_OPTIONS = ["超集中", "前向き", "疲労気味", "ムラあり", "集中できない"]
REACTION_OPTIONS = ["原因を分析した", "悔しがった", "放置しようとした", "すぐに答えを見たがった"]
HW_MODE_OPTIONS = ["✅ 全完", "📝 一部できた", "❌ 忘れた・未実施", "🔄 前回を引き継ぐ"]

REACTION_HINTS = {
    "原因を分析した": "💡 「なぜ間違えたか」を自分で気づけた姿勢を具体1行で褒めるとさらに好印象です。",
    "悔しがった": "💡 その向上心を肯定し、次回リベンジに繋げる一言を添えるのがおすすめです。",
    "放置しようとした": "💡 保護者欄は配慮表現に自動変換されます。引継ぎ欄に次回フォロー方針を残しておきましょう。",
    "すぐに答えを見たがった": "💡 ヒントから自力で考える流れを練習した旨が自動反映されます。",
}


def _is_safe_draft_value(v):
    if v is None or isinstance(v, (str, int, float, bool, datetime.date, datetime.datetime)):
        return True
    if isinstance(v, list):
        return all(isinstance(x, (str, int, float, bool)) for x in v)
    return False


def _pill_single(label: str, options: list[str], key: str, default=None):
    """1タップ単一選択（st.pills対応環境ではピルUI、旧環境では横並びラジオへフォールバック）"""
    if key in st.session_state:
        cur = st.session_state[key]
        if cur is not None and cur not in options:
            st.session_state[key] = default

    if hasattr(st, "pills"):
        if key in st.session_state:
            return st.pills(label, options, selection_mode="single", key=key)
        return st.pills(label, options, selection_mode="single", default=default, key=key)

    if key in st.session_state:
        return st.radio(label, options, horizontal=True, key=key)
    idx = options.index(default) if (default in options) else None
    return st.radio(label, options, index=idx, horizontal=True, key=key)


def _pill_multi(label: str, options: list[str], key: str, help_text: str | None = None) -> list[str]:
    """1タップ複数選択（科目切替で候補外になった選択値を自動除去してクラッシュ防止）"""
    if not options:
        return []

    if key in st.session_state:
        cur = st.session_state[key]
        if isinstance(cur, list):
            cleaned = [v for v in cur if v in options]
            if cleaned != cur:
                st.session_state[key] = cleaned
        else:
            st.session_state[key] = []

    if hasattr(st, "pills"):
        val = st.pills(label, options, selection_mode="multi", key=key, help=help_text)
        return list(val) if val else []

    val = st.multiselect(label, options, key=key, help=help_text)
    return list(val) if val else []


def _split_lines_for_guard(text: str, max_parts: int) -> list[str]:
    """手動編集／AI清書後の段落テキストを report_guard 用のスロット数へ分割する"""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    result = [""] * max_parts
    if not lines:
        return result
    for idx in range(min(len(lines), max_parts - 1)):
        result[idx] = lines[idx]
    if len(lines) >= max_parts:
        result[max_parts - 1] = "\n".join(lines[max_parts - 1:])
    return result


def _mark_report_manual(mode_key: str):
    st.session_state[mode_key] = "manual"


def _build_main_log_row(
    date_str, student_id, name, subject, text_name, advanced_p,
    teacher_name, class_type, attendance, class_slot, advice,
    parent_msg, next_handover, assigned_p, completed_p,
    motivation_rank, hw_reason, hw_fix, next_hw_text,
    next_hw_pages, late_time, concentration, reaction, next_bring,
):
    """スプレッドシートのA〜X列（24列）を統一生成する（既存フォーマット完全維持）"""
    return [
        date_str, student_id, name, subject, text_name, advanced_p,
        teacher_name, class_type, attendance, class_slot, advice,
        parent_msg, next_handover, assigned_p, completed_p,
        motivation_rank, hw_reason, hw_fix, next_hw_text,
        next_hw_pages, late_time, concentration, reaction, next_bring,
    ]


def _build_continuous_next_row(
    date_str, student_id, name, teacher_name,
    next_class_type, next_class_slot, origin_slot,
):
    """連続2コマ目用の自動レコード（24列）を生成する"""
    origin_short = origin_slot.split(" ")[0] if origin_slot else "前コマ"
    return _build_main_log_row(
        date_str=date_str,
        student_id=student_id,
        name=name,
        subject="-",
        text_name="-",
        advanced_p="-",
        teacher_name=teacher_name,
        class_type=next_class_type,
        attendance=ATT_CONTINUOUS_AUTO,
        class_slot=next_class_slot,
        advice=f"（{origin_short}からの連続コマ・報告書統合済み）",
        parent_msg="-",
        next_handover="-",
        assigned_p=0,
        completed_p=0,
        motivation_rank="",
        hw_reason="",
        hw_fix="",
        next_hw_text="-",
        next_hw_pages="-",
        late_time=0,
        concentration="-",
        reaction="-",
        next_bring="",
    )


def _collect_peer_reports(b: int, current_i: int, num_students: int) -> list[dict]:
    """同コマ内の別生徒の入力済みコメント（コピペ検知用）を収集する"""
    peers = []
    for j in range(num_students):
        if j == current_i:
            continue
        if st.session_state.get(f"saved_flag_{b}_{j}", False):
            continue
        peer_att = str(st.session_state.get(f"att_{b}_{j}") or "出席（通常）")
        if "欠席" in peer_att:
            continue

        sel = st.session_state.get(f"sel_student_{b}_{j}")
        if not sel:
            continue
        if sel in ("🆕 新規登録（通常）", "🔰 新規登録（体験）"):
            peer_name = str(st.session_state.get(f"new_name_{b}_{j}", "")).strip()
            peer_is_trial = (sel == "🔰 新規登録（体験）")
        else:
            parts = str(sel).split(" - ")
            peer_name = parts[1].strip() if len(parts) > 1 else str(sel)
            peer_is_trial = False

        if not peer_name:
            continue

        if peer_is_trial:
            clean_adv = str(st.session_state.get(f"advc_{b}_{j}", "")).strip()
            clean_msg = str(st.session_state.get(f"p_msg_{b}_{j}", "")).strip()
        else:
            clean_adv = str(st.session_state.get(f"rpt_adv_final_{b}_{j}", "")).strip()
            clean_msg = str(st.session_state.get(f"rpt_par_final_{b}_{j}", "")).strip()

        if clean_adv or clean_msg:
            peers.append({
                "name": peer_name,
                "advice": clean_adv,
                "parent_msg": clean_msg,
            })
    return peers


def _get_student_tab_label(b: int, i: int) -> str:
    """生徒切替タブの見出しを現在の入力状態に応じて動的に生成する"""
    if st.session_state.get(f"saved_flag_{b}_{i}", False):
        saved_name = st.session_state.get(f"saved_name_{b}_{i}", "生徒")
        return f"✅ {i+1}人目: {saved_name}（保存済）"

    sel = st.session_state.get(f"sel_student_{b}_{i}")
    if sel == "🆕 新規登録（通常）":
        nm = str(st.session_state.get(f"new_name_{b}_{i}", "")).strip() or "新規生徒"
        return f"👤 {i+1}人目: {nm}"
    if sel == "🔰 新規登録（体験）":
        nm = str(st.session_state.get(f"new_name_{b}_{i}", "")).strip() or "体験生徒"
        return f"🔰 {i+1}人目: {nm}"
    if sel:
        parts = str(sel).split(" - ")
        nm = parts[1].strip() if len(parts) > 1 else str(sel)
        att = str(st.session_state.get(f"att_{b}_{i}") or "出席（通常）")
        if "欠席" in att:
            return f"🚫 {i+1}人目: {nm}（欠席）"
        return f"👤 {i+1}人目: {nm}"
    return f"👤 {i+1}人目（未選択）"


def add_tab():
    st.session_state["num_blocks"] = st.session_state.get("num_blocks", 1) + 1


def remove_tab():
    num_blocks = st.session_state.get("num_blocks", 1)
    if num_blocks > 1:
        b_to_delete = num_blocks - 1
        for key in list(st.session_state.keys()):
            if f"_{b_to_delete}" in key:
                del st.session_state[key]
        st.session_state["num_blocks"] = num_blocks - 1


def _render_student_workspace(
    b: int,
    i: int,
    num_students: int,
    date,
    teacher_name: str,
    class_slot: str,
    actual_class_type: str,
    next_class_slot: str | None,
    next_slot_short: str,
    next_actual_class_type: str,
    student_df: pd.DataFrame,
    student_options: list[str],
    textbook_master: dict,
    textbook_page_master: dict,
    text_options: list[str],
    quiz_details: dict,
    quiz_names: list[str],
    df_all_logs: pd.DataFrame,
    type_advice_dict: dict,
    chips_rows: list[dict],
    ai_rewrite_enabled: bool,
):
    """
    生徒1名分の「左右2ペイン（左：タップ入力 ／ 右：ライブプレビュー＆保存）」を描画し、
    一括保存用の入力辞書と個別保存フラグを返す。
    """
    is_saved = st.session_state.get(f"saved_flag_{b}_{i}", False)
    saved_name = st.session_state.get(f"saved_name_{b}_{i}", "生徒")

    if is_saved:
        st.success(f"✅ {saved_name} さんの記録は保存済みです。")
        st.info("💡 修正が必要な場合は、左メニューの「🛠️ 授業記録の修正」から行ってください。")
        return None, False

    col_left, col_right = st.columns([1.35, 1.0], gap="medium")

    # ==========================================================
    # 【左ペイン】上から順にタップするだけの入力エリア
    # ==========================================================
    with col_left:
        with st.container(border=True):
            st.markdown("##### ① 生徒・出欠・科目")
            student_choices = ["🆕 新規登録（通常）", "🔰 新規登録（体験）"] + student_options
            selected_student = st.selectbox(
                "生徒名",
                student_choices,
                index=None,
                placeholder="生徒IDまたは名前で検索",
                key=f"sel_student_{b}_{i}",
            )

            student_id = None
            name = None
            is_trial = False

            if selected_student == "🆕 新規登録（通常）":
                name = st.text_input("新しい生徒の名前", key=f"new_name_{b}_{i}")
                student_id = "NEW"
            elif selected_student == "🔰 新規登録（体験）":
                name = st.text_input("体験生徒の名前", key=f"new_name_{b}_{i}")
                student_id = "TRIAL"
                is_trial = True
            elif selected_student:
                parts = selected_student.split(" - ")
                student_id = parts[0].strip()
                name = parts[1].strip() if len(parts) > 1 else selected_student

            if not name:
                st.info("👆 まず生徒を選択してください。")
                with col_right:
                    st.info("👈 左側で生徒と科目を選ぶと、ここに配慮メモとリアルタイム送信プレビューが表示されます。")
                return None, False

            att_raw = _pill_single("📅 出欠状況", ATTENDANCE_OPTIONS, key=f"att_{b}_{i}", default="出席（通常）")
            attendance = att_raw or "出席（通常）"

            c_late, c_cont = st.columns([1, 1.8], vertical_alignment="bottom")
            late_time = c_late.number_input("⏰ 遅刻 (分)", min_value=0, value=0, step=5, key=f"late_{b}_{i}")

            is_next_continuous = False
            if "欠席" not in attendance and next_class_slot:
                with c_cont:
                    is_next_continuous = st.checkbox(
                        f"🔗 次コマ（{next_slot_short}）も連続受講（報告書統合）",
                        key=f"next_cont_{b}_{i}",
                    )
                    if is_next_continuous:
                        st.caption(f"✅ 保存時に {next_class_slot} の給与記録も自動追加されます。")

            if "欠席" in attendance:
                st.warning("欠席のため、進捗・チップ入力はスキップされます。")
                with col_right:
                    care_note = get_parent_care_note(student_df, student_id=student_id or "", student_name=name)
                    if care_note:
                        st.error(f"🚨 **【保護者配慮メモ（必読・非公開）】**\n\n{care_note}")
                    st.info(f"🚫 **{name} さん：{attendance}**\n\n下部の「まとめて保存」で欠席扱いが確定します。")
                return {
                    "original_idx": i,
                    "student_id": student_id, "name": name, "subject": "-", "text_name": "-",
                    "advanced_p": "-", "advanced_p_str": "-", "quiz_records": [], "w_nums_for_sheet": "",
                    "attendance": attendance, "late_time": late_time, "concentration": "-", "reaction": "-",
                    "advice": "-", "parent_msg": "-", "next_handover": "-",
                    "assigned_p": 0, "completed_p": 0, "motivation_rank": 0,
                    "next_hw_text": "-", "next_hw_pages": "-", "is_trial": is_trial,
                    "is_next_continuous": False, "hw_reason": "", "hw_fix": "", "next_bring": "",
                    "sw_records": [], "val_warnings": [], "warn_ack": True,
                }, False

            subject = _pill_single("📚 科目", SUBJECT_OPTIONS, key=f"sub_{b}_{i}", default=None)

        if not subject:
            st.info("👆 科目を1タップすると入力欄が開きます。")
            with col_right:
                care_note = get_parent_care_note(student_df, student_id=student_id or "", student_name=name)
                if care_note:
                    st.error(f"🚨 **【保護者配慮メモ（必読・非公開）】**\n\n{care_note}")
                st.info("👈 科目を選択すると、科目専用の選択チップとリアルタイムプレビューが表示されます。")
            return None, False

        # --- 生徒タイプ＆配慮メモ取得 ---
        student_type_str = ""
        type_advices = []
        if not student_df.empty and "タイプ" in student_df.columns:
            row_m = student_df[student_df["生徒名"] == name]
            if not row_m.empty:
                student_type_str = str(row_m.iloc[0].get("タイプ", ""))
        if student_type_str and student_type_str.lower() != "nan":
            for t_key, t_adv in type_advice_dict.items():
                if t_key in student_type_str:
                    type_advices.append(f"・{t_adv}")
        student_type_advice_text = "\n".join(type_advices)
        care_note = get_parent_care_note(student_df, student_id=student_id or "", student_name=name)

        # --- テキスト候補（Myeトレは科目絞り込み） ---
        filtered_text_options = []
        for t in text_options:
            if "Myeトレ" in t:
                if subject in t:
                    filtered_text_options.append(t)
            else:
                filtered_text_options.append(t)

        # ==========================================================
        # ② 前回データ確認 ＆ 宿題チェック（ワンタップ「全完」対応）
        # ==========================================================
        assigned_p = 0
        completed_p = 0
        last_page_num = 0
        is_continuous = False
        is_hw_forgotten = False
        last_advice = ""
        last_parent_msg = ""
        last_hw_text = "なし"
        last_hw_pages = "なし"
        hw_reason_val = ""
        hw_fix_val = ""

        if not is_trial:
            last_note, last_page = "特になし", "0"
            last_teacher, last_date_str = "不明", "過去データなし"

            if not df_all_logs.empty and "APIエラー発生" not in df_all_logs.columns:
                name_col = "生徒名" if "生徒名" in df_all_logs.columns else "名前"
                df_s = df_all_logs[(df_all_logs[name_col] == name) & (df_all_logs["科目"] == subject)].copy()
                if not df_s.empty and "出欠" in df_s.columns:
                    df_s = df_s[~df_s["出欠"].astype(str).str.contains("報告書省略", na=False)]
                if not df_s.empty:
                    df_s["日時"] = pd.to_datetime(df_s["日時"], format="mixed", errors="coerce")
                    last_row = df_s.sort_values("日時", ascending=False).iloc[0]

                    last_teacher = str(last_row.get("担当講師", "不明"))
                    last_date_str = last_row["日時"].strftime("%Y/%m/%d") if pd.notna(last_row["日時"]) else "不明"

                    rn = str(last_row.get("次回への引継ぎ", ""))
                    if rn not in ("nan", "", "-"):
                        last_note = rn

                    rht = str(last_row.get("次回の宿題テキスト", ""))
                    if rht not in ("nan", "", "-"):
                        last_hw_text = rht

                    rhp = str(last_row.get("次回の宿題ページ数", ""))
                    if rhp not in ("nan", "", "-"):
                        last_hw_pages = rhp

                    rp = str(last_row.get("終了ページ", ""))
                    if rp not in ("nan", "", "-"):
                        last_page = rp

                    rla = str(last_row.get("授業アドバイス", last_row.get("アドバイス", "")))
                    last_advice = "" if rla.strip() in ("nan", "", "-") else rla.strip()

                    rlp = str(last_row.get("保護者への連絡", ""))
                    last_parent_msg = "" if rlp.strip() in ("nan", "", "-") else rlp.strip()

            # 数値ページ抽出（前回終了ページのデフォルト補完用）
            if str(last_page).isdigit():
                last_page_num = int(last_page)
            else:
                nums_lp = re.findall(r"\d+", str(last_page))
                last_page_num = int(nums_lp[-1]) if nums_lp else 0

            assigned_hw_list = []
            if str(last_hw_pages).strip() and str(last_hw_pages).strip() not in ("-", "なし"):
                for line in str(last_hw_pages).split("\n"):
                    match = re.search(r"(?:(.*?)[:：]\s*)?[P\.]*(\d+)\s*[〜~-]\s*(\d+)", line)
                    if match:
                        t_name = match.group(1) or str(last_hw_text).split("、")[0]
                        a_start, a_end = int(match.group(2)), int(match.group(3))
                        if a_end >= a_start:
                            pages = a_end - a_start + 1
                            assigned_p += pages
                            assigned_hw_list.append({
                                "text": t_name.strip(), "start": a_start, "end": a_end, "pages": pages,
                            })

            with st.container(border=True):
                st.markdown(f"##### ② 前回確認 ＆ 宿題チェック（前回: {last_date_str} / {last_teacher}先生）")
                formatted_last_page = str(last_page).replace("\n", " / ")
                formatted_last_hw_pages = str(last_hw_pages).replace("\n", " / ")
                st.info(
                    f"📖 **前回進捗:** {formatted_last_page}  \n"
                    f"📚 **前回宿題:** {last_hw_text}（{formatted_last_hw_pages}）  \n"
                    f"💬 **引継ぎ:** {last_note}"
                )

                hw_mode_raw = _pill_single(
                    "📝 今回の宿題達成状況（1タップ）",
                    HW_MODE_OPTIONS,
                    key=f"hw_mode_{b}_{i}",
                    default="✅ 全完",
                )
                hw_mode = hw_mode_raw or "✅ 全完"

                if hw_mode == "✅ 全完":
                    completed_p = assigned_p
                    if assigned_p > 0:
                        st.caption(f"✨ 指示した全 {assigned_p}P を完了として自動計上しました。")
                    else:
                        st.caption("ℹ️ 前回のページ指定宿題なし（0P/0P）。手動計上が必要なら「📝 一部できた」を選んでください。")
                elif hw_mode == "🔄 前回を引き継ぐ":
                    is_continuous = True
                    assigned_p = 0
                    completed_p = 0
                    st.caption("🔄 次回の宿題指示に前回の範囲をそのまま引き継ぎます。")
                elif hw_mode == "❌ 忘れた・未実施":
                    is_hw_forgotten = True
                    completed_p = 0
                else:
                    # 📝 一部できた（必要時のみページ入力欄を展開）
                    if not assigned_hw_list:
                        c_hw1, c_hw2 = st.columns(2)
                        done_start = c_hw1.number_input("やった開始P", min_value=0, value=0, key=f"done_start_{b}_{i}")
                        done_end = c_hw2.number_input("やった終了P", min_value=0, value=0, key=f"done_end_{b}_{i}")
                        if done_end >= done_start and done_end > 0:
                            completed_p = done_end - done_start + 1
                    else:
                        for h_idx, hw in enumerate(assigned_hw_list):
                            st.caption(f"📘 {hw['text']}（指示: P.{hw['start']}〜{hw['end']}）")
                            c_hw1, c_hw2 = st.columns(2)
                            d_start = c_hw1.number_input("やった開始P", min_value=0, value=hw["start"], key=f"d_s_{b}_{i}_{h_idx}")
                            d_end = c_hw2.number_input("やった終了P", min_value=0, value=hw["end"], key=f"d_e_{b}_{i}_{h_idx}")
                            if d_end >= d_start and d_end > 0:
                                completed_p += (d_end - d_start + 1)

                if (assigned_p > 0 and completed_p < assigned_p) or is_hw_forgotten:
                    st.warning(f"⚠️ 宿題未達成（{completed_p}P / {assigned_p}P）：原因と修正策を選択")
                    r_col1, r_col2 = st.columns(2)
                    with r_col1:
                        reason_sel = st.selectbox(
                            "未達成の理由",
                            ["", "難易度(難しかった)", "文量(多かった)", "時間管理(サボり・多忙)", "事故(体調・急用)", "その他"],
                            key=f"hw_reason_sel_{b}_{i}",
                        )
                        if reason_sel == "その他":
                            reason_other = st.text_input("理由（その他）", key=f"hw_reason_other_{b}_{i}")
                            hw_reason_val = f"その他: {reason_other}" if reason_other else "その他"
                        else:
                            hw_reason_val = reason_sel
                    with r_col2:
                        fix_sel = st.selectbox(
                            "本日の修正策",
                            ["", "文量調整(減らす)", "期限延長(スライド)", "内容変更(基礎へ戻る)", "再約束(マインドセット)", "その他"],
                            key=f"hw_fix_sel_{b}_{i}",
                        )
                        if fix_sel == "その他":
                            fix_other = st.text_input("修正策（その他）", key=f"hw_fix_other_{b}_{i}")
                            hw_fix_val = f"その他: {fix_other}" if fix_other else "その他"
                        else:
                            hw_fix_val = fix_sel

        # ==========================================================
        # ③ 今回の授業進捗（＋任意トグル：学校ワーク・小テスト）
        # ==========================================================
        with st.container(border=True):
            st.markdown("##### ③ 今回の授業進捗")
            usage_text_options = ["🆕 新規テキスト入力"] + filtered_text_options
            selected_texts = st.multiselect("使用テキスト（複数可）", usage_text_options, key=f"texts_{b}_{i}")

            if "🆕 新規テキスト入力" in selected_texts:
                new_usage_text = st.text_input("📝 新しいテキスト名を入力", key=f"new_usage_text_{b}_{i}")
                if new_usage_text:
                    robust_api_call(add_new_textbook, new_usage_text)
                    selected_texts.remove("🆕 新規テキスト入力")
                    if new_usage_text not in selected_texts:
                        selected_texts.append(new_usage_text)
                    get_textbook_master.clear()

            advanced_p_list = []
            progress_entries = []  # 🌟 ページ数→単元自動判定用の収集リスト
            if selected_texts and "🆕 新規テキスト入力" not in selected_texts:
                text_name_str = "、".join(selected_texts)
                for t_idx, text_name in enumerate(selected_texts):
                    st.caption(f"📘 {text_name}")
                    if "Myeトレ" in text_name:
                        units_raw = textbook_master.get(text_name, {})
                        if isinstance(units_raw, dict):
                            unit_options = [str(v).strip() if str(v).strip() else str(k).strip() for k, v in units_raw.items()]
                        elif isinstance(units_raw, str):
                            unit_options = [u.strip() for u in units_raw.replace("、", ",").split(",") if u.strip()]
                        elif isinstance(units_raw, list):
                            unit_options = [str(u).strip() for u in units_raw if str(u).strip()]
                        else:
                            unit_options = []
                        adv_units = st.multiselect("実施した単元（複数可）", unit_options, key=f"adv_unit_{b}_{i}_{t_idx}")
                        if adv_units:
                            advanced_p_list.append(f"{text_name}: {', '.join(adv_units)}")
                            progress_entries.append({"text": text_name, "units": adv_units})
                        else:
                            advanced_p_list.append(f"{text_name}: -")
                    else:
                        c_rng, c_s, c_e = st.columns([0.8, 1, 1])
                        num_adv_ranges = int(c_rng.number_input("範囲数", min_value=1, max_value=5, value=1, key=f"adv_ranges_num_{b}_{i}_{t_idx}"))
                        has_valid_range = False
                        for r_idx in range(num_adv_ranges):
                            default_start = last_page_num if r_idx == 0 else 0
                            if r_idx == 0:
                                adv_start = c_s.number_input("開始P", min_value=0, value=default_start, key=f"adv_s_{b}_{i}_{t_idx}_{r_idx}")
                                adv_end = c_e.number_input("終了P", min_value=0, value=default_start, key=f"adv_e_{b}_{i}_{t_idx}_{r_idx}")
                            else:
                                a_s_col, a_e_col = st.columns(2)
                                adv_start = a_s_col.number_input(f"開始P ({r_idx+1})", min_value=0, value=0, key=f"adv_s_{b}_{i}_{t_idx}_{r_idx}")
                                adv_end = a_e_col.number_input(f"終了P ({r_idx+1})", min_value=0, value=0, key=f"adv_e_{b}_{i}_{t_idx}_{r_idx}")
                            if adv_end >= adv_start and adv_end > 0:
                                advanced_p_list.append(f"{text_name}: P.{adv_start}〜{adv_end}")
                                progress_entries.append({"text": text_name, "start": adv_start, "end": adv_end})
                                has_valid_range = True
                        if not has_valid_range:
                            advanced_p_list.append(f"{text_name}: -")
                advanced_p_str = "\n".join(advanced_p_list)
            else:
                text_name_str = "-"
                advanced_p_str = "-"

            # 🌟 テキスト情報一覧のページ範囲から単元名を自動判定
            unit_detect = detect_units_from_progress(progress_entries, textbook_page_master)
            detected_units = unit_detect["all_units"]
            units_by_text = unit_detect["by_text"]
            if detected_units:
                st.success(f"🏷️ **自動判定した単元：** {' ／ '.join(detected_units)}")

            # 任意トグル（普段は閉じてスッキリさせる）
            t_col1, t_col2 = st.columns(2)
            has_sw_toggle = t_col1.toggle("🎒 学校ワークを進めた", value=False, key=f"sw_toggle_{b}_{i}")
            has_q_toggle = t_col2.toggle("💯 小テストを実施した", value=False, key=f"q_toggle_{b}_{i}")

            sw_records = []
            if has_sw_toggle:
                with st.container(border=True):
                    num_sw = int(st.number_input("登録する学校ワーク数", min_value=1, max_value=5, value=1, step=1, key=f"num_sw_{b}_{i}"))
                    for sw_idx in range(num_sw):
                        sw_text_val = st.selectbox(
                            f"ワーク {sw_idx+1}",
                            [""] + filtered_text_options,
                            key=f"sw_text_{b}_{i}_{sw_idx}",
                        )
                        c_sw1, c_sw2 = st.columns(2)
                        sw_start_val = c_sw1.number_input("開始P", min_value=0, value=0, key=f"sw_s_{b}_{i}_{sw_idx}")
                        sw_end_val = c_sw2.number_input("終了P", min_value=0, value=0, key=f"sw_e_{b}_{i}_{sw_idx}")
                        if sw_text_val and sw_end_val >= sw_start_val and sw_end_val > 0:
                            sw_records.append({"text": sw_text_val, "start": sw_start_val, "end": sw_end_val})

            quiz_records = []
            w_nums_for_sheet_list = []
            current_quiz_pts = 0
            if has_q_toggle:
                with st.container(border=True):
                    num_quizzes = int(st.number_input("小テスト実施回数", min_value=1, max_value=5, value=1, step=1, key=f"num_q_{b}_{i}"))
                    for q_idx in range(num_quizzes):
                        q_name = st.selectbox(
                            f"テスト種類 ({q_idx+1})",
                            quiz_names,
                            index=None,
                            placeholder="小テストを選択",
                            key=f"q_name_{b}_{i}_{q_idx}",
                        )
                        current_max = 100
                        if q_name:
                            matched_marks = [v["full_marks"] for k, v in quiz_details.items() if k.startswith(f"{q_name}_")]
                            if matched_marks:
                                current_max = int(pd.Series(matched_marks).mode()[0])

                        cq1, cq2, cq3 = st.columns([1, 1, 1.3])
                        target_chap = cq1.number_input("単元/回", min_value=1, value=1, step=1, key=f"q_chap_{b}_{i}_{q_idx}")
                        score = cq2.number_input(f"点数 (/{current_max})", min_value=0, max_value=current_max, value=current_max, step=1, key=f"q_score_{b}_{i}_{q_idx}")
                        w_nums = cq3.text_input("ミス番号(任意)", key=f"w_{b}_{i}_{q_idx}")

                        quiz_records.append({
                            "quiz_name": q_name or "不明",
                            "unit": target_chap,
                            "score": score,
                            "full_marks": current_max,
                        })
                        if w_nums:
                            w_nums_for_sheet_list.append(w_nums)
                        current_quiz_pts += calculate_quiz_points(score, q_name, quiz_details)

            w_nums_for_sheet = ",".join(w_nums_for_sheet_list)
            today_hw_rate = calculate_hw_rate(assigned_p, completed_p)
            motivation_rank = calculate_motivation_rank(today_hw_rate, current_quiz_pts, 0)

        # ==========================================================
        # ④ 授業の様子 ＆ ⑤ 選択式報告書チップ（体験生は専用2枠）
        # ==========================================================
        with st.container(border=True):
            st.markdown("##### ④ 授業中の様子（1タップ）")
            concentration = _pill_single("集中力", CONCENTRATION_OPTIONS, key=f"conc_{b}_{i}", default=None)
            reaction = _pill_single("ミスへの反応", REACTION_OPTIONS, key=f"reac_{b}_{i}", default=None)
            if reaction in REACTION_HINTS:
                st.caption(REACTION_HINTS[reaction])

        # 次回宿題（チップより先に有無を判定できるようここで入力／折りたたみでスッキリ）
        selected_hw_text_str = "-"
        next_hw_pages_str = "-"
        if not is_trial:
            with st.container(border=True):
                st.markdown("##### ⑤ 次回の宿題・持ち物・引継ぎ")
                if is_continuous:
                    selected_hw_text_str = str(last_hw_text)
                    next_hw_pages_str = str(last_hw_pages)
                    st.info(f"🔄 【自動引き継ぎ】 {selected_hw_text_str}（{next_hw_pages_str}）")
                else:
                    selected_hw_texts = st.multiselect("次回の宿題テキスト（複数可）", filtered_text_options, key=f"hw_texts_{b}_{i}")
                    next_hw_pages_list = []
                    if selected_hw_texts:
                        for t_idx, hw_text in enumerate(selected_hw_texts):
                            st.caption(f"📘 {hw_text} の宿題")
                            if "Myeトレ" in hw_text:
                                units_raw = textbook_master.get(hw_text, {})
                                if isinstance(units_raw, dict):
                                    unit_options = [str(v).strip() if str(v).strip() else str(k).strip() for k, v in units_raw.items()]
                                elif isinstance(units_raw, str):
                                    unit_options = [u.strip() for u in units_raw.replace("、", ",").split(",") if u.strip()]
                                elif isinstance(units_raw, list):
                                    unit_options = [str(u).strip() for u in units_raw if str(u).strip()]
                                else:
                                    unit_options = []
                                hw_units = st.multiselect("宿題単元（複数可）", unit_options, key=f"hw_unit_{b}_{i}_{t_idx}")
                                if hw_units:
                                    next_hw_pages_list.append(f"{hw_text}: {', '.join(hw_units)}")
                            else:
                                c_hr, c_hs, c_he = st.columns([0.8, 1, 1])
                                num_ranges = int(c_hr.number_input("範囲数", min_value=1, max_value=5, value=1, key=f"hw_ranges_num_{b}_{i}_{t_idx}"))
                                for r_idx in range(num_ranges):
                                    if r_idx == 0:
                                        next_start = c_hs.number_input("開始P", min_value=0, value=0, key=f"n_s_{b}_{i}_{t_idx}_{r_idx}")
                                        next_end = c_he.number_input("終了P", min_value=0, value=0, key=f"n_e_{b}_{i}_{t_idx}_{r_idx}")
                                    else:
                                        ns_c, ne_c = st.columns(2)
                                        next_start = ns_c.number_input(f"開始P ({r_idx+1})", min_value=0, value=0, key=f"n_s_{b}_{i}_{t_idx}_{r_idx}")
                                        next_end = ne_c.number_input(f"終了P ({r_idx+1})", min_value=0, value=0, key=f"n_e_{b}_{i}_{t_idx}_{r_idx}")
                                    if next_end >= next_start and next_end > 0:
                                        next_hw_pages_list.append(f"{hw_text}: P.{next_start}〜{next_end}")
                        next_hw_pages_str = "\n".join(next_hw_pages_list) if next_hw_pages_list else "-"
                        selected_hw_text_str = "、".join(selected_hw_texts)

                # 持ち物チップ＋補足
                bring_opts = [c["label"] for c in get_chips_for_category(chips_rows, CAT_BRING, subject=None)]
                sel_bring_chips = _pill_multi("🎒 次回の持ち物（チップ選択）", bring_opts, key=f"chip_bring_{b}_{i}")
                custom_bring = st.text_input("持ち物（補足・任意）", key=f"bring_{b}_{i}", placeholder="例：定期テスト過去問プリント")
                next_bring_val = compose_bring_text(sel_bring_chips, custom_bring, chips_rows=chips_rows)

                # 引継ぎチップ＋補足（保護者非公開）
                ho_opts = [c["label"] for c in get_chips_for_category(chips_rows, CAT_HANDOVER, subject=None)]
                sel_ho_chips = _pill_multi("🔒 次回への引継ぎ（保護者非公開）", ho_opts, key=f"chip_ho_{b}_{i}")
                custom_ho = st.text_area(
                    "引継ぎメモ（補足・任意／保護者非公開）",
                    height=68,
                    key=f"next_h_{b}_{i}",
                    placeholder="例：次回は小テスト2章→テキストP.46から。落ち込み気味なので最初に褒めてほしい",
                )
                next_handover = compose_handover_text(sel_ho_chips, custom_ho, chips_rows=chips_rows)
        else:
            next_bring_val = st.text_input("🎒 次回の持ち物（任意）", key=f"bring_{b}_{i}")
            next_handover = st.text_area(
                "🔒 入塾に向けた課題・特記事項（保護者非公開）",
                height=80,
                key=f"next_h_{b}_{i}",
                placeholder="例：計算は丁寧だが文章題に苦手意識あり（保護者非公開）",
            )

        has_next_hw = False if is_trial else ((selected_hw_text_str not in ("", "-")) or is_continuous)
        has_low_quiz = any(
            (q.get("full_marks", 100) > 0 and (q.get("score", 0) / q.get("full_marks", 100)) < 0.8)
            for q in quiz_records
        )
        has_hw_unmet = False if is_trial else ((assigned_p > 0 and completed_p < assigned_p) or is_hw_forgotten)

        # --- ⑥ 報告書チップ選択（通常）or 体験生2枠 ---
        composed = None
        specific_note = ""
        trial_advice = ""
        trial_parent = ""

        with st.container(border=True):
            if is_trial:
                st.markdown("##### ⑥ 体験授業コメント（保護者へ送信・です/ます調）")
                trial_advice = st.text_area("🌟 生徒の長所・褒めた点", height=95, key=f"advc_{b}_{i}")
                trial_parent = st.text_area("👪 保護者へお伝えしたいこと", height=95, key=f"p_msg_{b}_{i}")
            else:
                st.markdown(f"##### ⑥ 報告書チップ選択（{subject}用・タップで右側に自動生成）")

                stumble_items = get_chips_for_category(chips_rows, CAT_STUMBLE, subject=subject, detected_units=detected_units)
                tip_items = get_chips_for_category(chips_rows, CAT_TIP, subject=subject, detected_units=detected_units)
                ex_items = get_chips_for_category(chips_rows, CAT_EXERCISE, subject=subject, detected_units=detected_units)
                good_items = get_chips_for_category(chips_rows, CAT_GOOD, subject=subject, detected_units=detected_units)
                follow_items = get_chips_for_category(chips_rows, CAT_FOLLOW, subject=subject, detected_units=detected_units)

                unit_hit_count = sum(
                    1 for item in (stumble_items + tip_items + ex_items + good_items + follow_items)
                    if item.get("is_unit_specific")
                )
                if detected_units and unit_hit_count > 0:
                    st.caption(f"🎯 単元「{'・'.join(detected_units)}」専用のアドバイスチップが **{unit_hit_count}件** 先頭に追加されました！")
                else:
                    st.caption("必要なチップを選ぶだけで保護者向け文章が完成します。右側のプレビューで直接手直しも可能です。")

                stumble_opts = [c["display_label"] for c in stumble_items]
                tip_opts = [c["display_label"] for c in tip_items]
                ex_opts = [c["display_label"] for c in ex_items]
                good_opts = [c["display_label"] for c in good_items]
                follow_opts = [c["display_label"] for c in follow_items]

                sel_stumbles = _pill_multi("🔍 本日のつまずき・課題（アドバイス①）", stumble_opts, key=f"chip_stumble_{b}_{i}")
                sel_tips = _pill_multi("💡 指導したコツ・手順（アドバイス②）", tip_opts, key=f"chip_tip_{b}_{i}")
                ex_label = "✏️ 宿題・演習で意識すること（アドバイス③）" if has_next_hw else "✏️ 今後の演習で意識すること（任意）"
                sel_exercises = _pill_multi(ex_label, ex_opts, key=f"chip_ex_{b}_{i}")

                st.divider()
                sel_goods = _pill_multi("🌟 本日良かった点・できたこと（保護者連絡①）", good_opts, key=f"chip_good_{b}_{i}")
                follow_label = (
                    "🚀 今後の進め方・塾でのフォロー（⚠️小テスト/宿題フォロー推奨）"
                    if (has_low_quiz or has_hw_unmet)
                    else "🚀 今後の進め方・塾でのフォロー（保護者連絡②）"
                )
                sel_follows = _pill_multi(follow_label, follow_opts, key=f"chip_follow_{b}_{i}")

                specific_note = st.text_input(
                    "✍️ 今日だけの具体1行（完全任意・0文字でも保存可）",
                    key=f"spec_note_{b}_{i}",
                    placeholder="例：連立方程式のカッコを外す符号を直したら最後3問連続で正解できました！",
                )

                composed = compose_split_report(
                    subject=subject,
                    text_name=text_name_str,
                    advanced_p=advanced_p_str,
                    concentration=concentration,
                    reaction=reaction,
                    quiz_records=quiz_records,
                    assigned_p=assigned_p,
                    completed_p=completed_p,
                    is_hw_forgotten=is_hw_forgotten,
                    is_continuous=is_continuous,
                    has_next_hw=has_next_hw,
                    selected_stumbles=sel_stumbles,
                    selected_tips=sel_tips,
                    selected_exercises=sel_exercises,
                    selected_goods=sel_goods,
                    selected_follows=sel_follows,
                    specific_note=specific_note,
                    chips_rows=chips_rows,
                    detected_units=detected_units,
                    units_by_text=units_by_text,
                )

    # ==========================================================
    # 【右ペイン】配慮メモ・リアルタイム送信プレビュー・AI清書・保存
    # ==========================================================
    single_saved_now = False
    with col_right:
        # 🚨 保護者配慮メモ（最優先で常時ピン留め）
        if care_note:
            st.error(f"🚨 **【保護者配慮メモ（必読・非公開）】**\n\n{care_note}")

        # 💡 生徒タイプ別アドバイス
        if student_type_advice_text:
            st.info(f"💡 **指導アドバイス（生徒タイプ別）**\n{student_type_advice_text}")

        # 🔎 本日データ確認（誤記防止）
        ref_parts = []
        if text_name_str and text_name_str != "-":
            ref_parts.append(f"📚 {text_name_str}")
        if quiz_records:
            q_ref = " / ".join([f"{q['quiz_name']}({q['score']}/{q['full_marks']}点)" for q in quiz_records])
            ref_parts.append(f"💯 {q_ref}")
        if ref_parts:
            st.caption("🔎 本日データ：" + " ｜ ".join(ref_parts))

        with st.container(border=True):
            st.markdown("##### 📱 保護者送信プレビュー ＆ 調整")

            if is_trial:
                final_advice = trial_advice.strip()
                final_parent_msg = trial_parent.strip()
                if final_advice or final_parent_msg:
                    if final_advice:
                        st.markdown(f"**{REPORT_HEADING_TRIAL_ADVICE}**\n\n" + final_advice.replace("\n", "  \n"))
                    if final_parent_msg:
                        st.markdown(f"**{REPORT_HEADING_TRIAL_PARENT}**\n\n" + final_parent_msg.replace("\n", "  \n"))
                else:
                    st.caption("左側の体験授業コメントを入力するとここにプレビューが表示されます。")
                guard_adv_parts = ["", "", ""]
                guard_par_parts = ["", ""]
            else:
                mode_key = f"rpt_mode_{b}_{i}"
                sig_key = f"rpt_sig_{b}_{i}"
                adv_edit_key = f"rpt_adv_final_{b}_{i}"
                par_edit_key = f"rpt_par_final_{b}_{i}"
                undo_adv_key = f"rpt_undo_adv_{b}_{i}"
                undo_par_key = f"rpt_undo_par_{b}_{i}"
                pending_key = f"rpt_pending_apply_{b}_{i}"
                notice_key = f"rpt_ai_notice_{b}_{i}"

                auto_adv = composed["advice"]
                auto_par = composed["parent_msg"]
                auto_sig = f"{auto_adv}\x00{auto_par}"

                # 1) ボタン押下（AI清書／元に戻す／チップ再生成）の保留更新をウィジェット生成前に安全反映
                if pending_key in st.session_state:
                    pending = st.session_state.pop(pending_key)
                    st.session_state[adv_edit_key] = pending["advice"]
                    st.session_state[par_edit_key] = pending["parent_msg"]
                    st.session_state[mode_key] = pending["mode"]
                    st.session_state[sig_key] = auto_sig
                    if "undo_adv" in pending:
                        st.session_state[undo_adv_key] = pending["undo_adv"]
                        st.session_state[undo_par_key] = pending["undo_par"]
                    elif pending.get("clear_undo"):
                        st.session_state.pop(undo_adv_key, None)
                        st.session_state.pop(undo_par_key, None)
                    if pending.get("notice"):
                        st.session_state[notice_key] = pending["notice"]

                # 2) 初回または自動モード時のチップ変更を即座に同期
                if sig_key not in st.session_state:
                    st.session_state[mode_key] = "auto"
                    st.session_state[sig_key] = auto_sig
                    st.session_state[adv_edit_key] = auto_adv
                    st.session_state[par_edit_key] = auto_par

                chips_changed_since_edit = False
                if st.session_state.get(sig_key) != auto_sig:
                    if st.session_state.get(mode_key, "auto") == "auto":
                        st.session_state[adv_edit_key] = auto_adv
                        st.session_state[par_edit_key] = auto_par
                        st.session_state[sig_key] = auto_sig
                    else:
                        chips_changed_since_edit = True

                # ステータスバッジ表示
                cur_mode = st.session_state.get(mode_key, "auto")
                if cur_mode == "ai":
                    st.caption("✨ 状態：**AI清書済み**（そのまま編集・保存可／「↩️ AI清書前に戻す」で復元可）")
                elif cur_mode == "manual":
                    st.caption("✏️ 状態：**手動編集モード**（チップ再反映は下の「🔄 チップから再生成」を押してください）")
                else:
                    st.caption("⚡ 状態：**チップ自動生成（0秒）**（このまま直接書き直すこともできます）")

                if notice_key in st.session_state:
                    n_level, n_msg = st.session_state.pop(notice_key)
                    if n_level == "success":
                        st.success(n_msg)
                    elif n_level == "info":
                        st.info(n_msg)
                    else:
                        st.warning(n_msg)

                if chips_changed_since_edit:
                    st.info("ℹ️ 左側のチップ選択が変更されました。反映する場合は「🔄 チップから再生成」を押してください。")

                final_advice = st.text_area(
                    REPORT_HEADING_ADVICE,
                    height=135,
                    key=adv_edit_key,
                    on_change=_mark_report_manual,
                    args=(mode_key,),
                    placeholder="左側の「つまずき・指導のコツ・演習の意識」チップを選ぶと自動で入ります。",
                ).strip()

                final_parent_msg = st.text_area(
                    REPORT_HEADING_PARENT,
                    height=135,
                    key=par_edit_key,
                    on_change=_mark_report_manual,
                    args=(mode_key,),
                    placeholder="左側の「様子・良かった点・今後のフォロー」チップを選ぶと自動で入ります。",
                ).strip()

                # ✨ 任意AI清書（4重ガード付き）＋ ↩️ 元に戻す ＋ 🔄 チップ再生成
                has_undo = (undo_adv_key in st.session_state) or (undo_par_key in st.session_state)
                btn_cols = st.columns([1.4, 1.0]) if ai_rewrite_enabled else st.columns([1, 1])

                if ai_rewrite_enabled:
                    with btn_cols[0]:
                        if st.button(
                            "✨ AIで自然に整える（任意）",
                            key=f"btn_ai_rewrite_{b}_{i}",
                            use_container_width=True,
                            disabled=(not final_advice and not final_parent_msg),
                        ):
                            with st.spinner("✨ AIが表現を整えています（最大15秒）..."):
                                ok_ai, res_ai = rewrite_report_safely(
                                    student_name=name,
                                    subject=subject,
                                    draft_advice=final_advice,
                                    draft_parent_msg=final_parent_msg,
                                    parent_care_note=care_note,
                                    student_type_advice=student_type_advice_text,
                                    specific_note=specific_note,
                                    timeout_sec=15,
                                )
                            if ok_ai:
                                st.session_state[pending_key] = {
                                    "advice": res_ai["advice"],
                                    "parent_msg": res_ai["parent_msg"],
                                    "mode": "ai",
                                    "undo_adv": final_advice,
                                    "undo_par": final_parent_msg,
                                    "notice": ("success", "✨ AIで自然な表現に整えました。気に入らない場合は「↩️ AI清書前に戻す」で戻せます。"),
                                }
                                st.rerun()
                            else:
                                # 🛡️ エラー時は元の報告書を一切書き換えず、案内だけ表示
                                st.warning(f"⚠️ {res_ai}")

                    with btn_cols[1]:
                        if has_undo:
                            if st.button("↩️ AI清書前に戻す", key=f"btn_undo_ai_{b}_{i}", use_container_width=True):
                                st.session_state[pending_key] = {
                                    "advice": st.session_state.get(undo_adv_key, auto_adv),
                                    "parent_msg": st.session_state.get(undo_par_key, auto_par),
                                    "mode": "auto" if (
                                        st.session_state.get(undo_adv_key, "") == auto_adv
                                        and st.session_state.get(undo_par_key, "") == auto_par
                                    ) else "manual",
                                    "clear_undo": True,
                                    "notice": ("info", "↩️ AI清書前の文章へ戻しました。"),
                                }
                                st.rerun()
                        elif cur_mode != "auto" or chips_changed_since_edit:
                            if st.button("🔄 チップから再生成", key=f"btn_regen_{b}_{i}", use_container_width=True):
                                st.session_state[pending_key] = {
                                    "advice": auto_adv,
                                    "parent_msg": auto_par,
                                    "mode": "auto",
                                    "clear_undo": True,
                                    "notice": ("info", "🔄 選択チップから文章を再生成しました。"),
                                }
                                st.rerun()
                else:
                    if cur_mode != "auto" or chips_changed_since_edit:
                        if st.button("🔄 チップから再生成", key=f"btn_regen_{b}_{i}", use_container_width=True):
                            st.session_state[pending_key] = {
                                "advice": auto_adv,
                                "parent_msg": auto_par,
                                "mode": "auto",
                                "clear_undo": True,
                                "notice": ("info", "🔄 選択チップから文章を再生成しました。"),
                            }
                            st.rerun()

                if has_undo and (cur_mode != "auto" or chips_changed_since_edit):
                    if st.button("🔄 チップ選択から作り直す", key=f"btn_regen_sub_{b}_{i}", use_container_width=True):
                        st.session_state[pending_key] = {
                            "advice": auto_adv,
                            "parent_msg": auto_par,
                            "mode": "auto",
                            "clear_undo": True,
                            "notice": ("info", "🔄 選択チップから文章を再生成しました。"),
                        }
                        st.rerun()

                if cur_mode == "auto":
                    guard_adv_parts = [composed["adv_topic"], composed["adv_tip"], composed["adv_hw"]]
                    guard_par_parts = [composed["p_done"], composed["p_plan"]]
                else:
                    guard_adv_parts = _split_lines_for_guard(final_advice, 3)
                    guard_par_parts = _split_lines_for_guard(final_parent_msg, 2)

            # 🛡️ リアルタイム品質チェック（report_guard.py をそのまま活用）
            peer_reports = _collect_peer_reports(b, i, num_students)
            guard_res = evaluate_split_report_quality(
                adv_topic=guard_adv_parts[0],
                adv_tip=guard_adv_parts[1],
                adv_hw=guard_adv_parts[2],
                p_done=guard_par_parts[0],
                p_plan=guard_par_parts[1],
                subject=subject,
                is_trial=is_trial,
                trial_advice=trial_advice,
                trial_parent=trial_parent,
                has_next_hw=has_next_hw,
                has_low_quiz=has_low_quiz,
                has_hw_unmet=has_hw_unmet,
                last_advice=last_advice,
                last_parent_msg=last_parent_msg,
                peer_reports=peer_reports,
                is_group_class=False,
            )
            val_warnings = guard_res["all_warnings"]

            if val_warnings:
                st.warning(
                    "⚠️ **表現・内容チェック：**\n"
                    + "\n".join([f"- {w}" for w in val_warnings])
                )
                warn_ack = st.checkbox(
                    f"上記の警告（計{len(val_warnings)}件）を確認しました（このまま保存する）",
                    key=f"warn_ack_{b}_{i}",
                )
            else:
                warn_ack = True
                if final_advice or final_parent_msg:
                    st.caption("✅ 表現チェック：問題ありません")

            with st.expander("📖 NG表現 → 言い換え辞典（迷ったら確認）", expanded=False):
                st.markdown(REPHRASE_GUIDE_MARKDOWN)

        # ==========================================================
        # 👤 【個別保存】ボタン（右ペイン下部）
        # ==========================================================
        single_btn_label = (
            f"👤 {name} の記録を保存（連続2コマ分）"
            if (is_next_continuous and next_class_slot)
            else f"👤 {name} の記録だけを個別に保存"
        )
        if st.button(single_btn_label, key=f"save_single_{b}_{i}", type="secondary", use_container_width=True):
            if val_warnings and not warn_ack:
                st.warning("⚠️ 表現チェックの警告を修正するか、「上記の警告を確認しました」にチェックを入れてから保存してください。")
            else:
                with st.status(f"{name} のデータを保存中...", expanded=True) as status:
                    date_str_s = date.strftime("%Y/%m/%d") if hasattr(date, "strftime") else str(date)

                    if is_next_continuous and next_class_slot:
                        main_row = _build_main_log_row(
                            date_str_s, student_id, name, subject, text_name_str, advanced_p_str,
                            teacher_name, actual_class_type, attendance, class_slot, final_advice,
                            final_parent_msg, next_handover, assigned_p, completed_p, motivation_rank,
                            hw_reason_val, hw_fix_val, selected_hw_text_str, next_hw_pages_str,
                            late_time, concentration or "-", reaction or "-", next_bring_val,
                        )
                        cont_row = _build_continuous_next_row(
                            date_str_s, student_id, name, teacher_name,
                            next_actual_class_type, next_class_slot, class_slot,
                        )
                        success = robust_api_call(
                            save_logs_to_spreadsheet, [main_row, cont_row], fallback_value=False
                        )
                    else:
                        success = robust_api_call(
                            save_to_spreadsheet,
                            student_id=student_id, name=name, subject=subject, text_name=text_name_str,
                            advanced_p=advanced_p_str, quiz_records=[], date=date,
                            teacher_name=teacher_name, class_type=actual_class_type,
                            attendance=attendance, class_slot=class_slot, advice=final_advice,
                            parent_msg=final_parent_msg, next_handover=next_handover,
                            assigned_p=assigned_p, completed_p=completed_p, motivation_rank=motivation_rank,
                            next_hw_text=selected_hw_text_str, next_hw_pages=next_hw_pages_str,
                            late_time=late_time, concentration=concentration or "-", reaction=reaction or "-",
                            hw_reason=hw_reason_val, hw_fix=hw_fix_val, next_bring=next_bring_val,
                            fallback_value=False,
                        )

                    if success:
                        if sw_records:
                            sw_single_rows = [
                                [date_str_s, student_id, name, subject, r["text"], r["start"], r["end"], teacher_name]
                                for r in sw_records
                            ]
                            robust_api_call(save_school_work_progress_logs, sw_single_rows)

                        if quiz_records:
                            slot_short = class_slot.split(" ")[0] if class_slot else "授業内"
                            single_quiz_rows = [
                                [date_str_s, name, q["quiz_name"], q["unit"], q["score"], "", slot_short]
                                for q in quiz_records
                            ]
                            robust_api_call(save_quizzes_to_dedicated_sheet, single_quiz_rows)

                        if attendance != "欠席（振替なし）" and "欠席" not in attendance and not is_trial:
                            try:
                                robust_api_call(update_student_homework_rate, name, subject, assigned_p, completed_p)
                            except Exception:
                                pass

                        status.update(label="保存完了！", state="complete", expanded=False)
                        if is_next_continuous and next_class_slot:
                            st.success(f"✅ {name} の記録（{class_slot.split(' ')[0]} ＋ 連続 {next_slot_short}）を保存しました！")
                        else:
                            st.success(f"✅ {name} の記録を保存しました！")

                        st.session_state[f"saved_flag_{b}_{i}"] = True
                        st.session_state[f"saved_name_{b}_{i}"] = name
                        st.session_state[f"saved_att_{b}_{i}"] = attendance
                        st.session_state[f"saved_next_cont_{b}_{i}"] = is_next_continuous
                        single_saved_now = True
                    else:
                        status.update(label="保存失敗", state="error", expanded=True)
                        st.error(f"❌ {name} の保存に失敗しました。通信状況を確認して再度お試しください。")

    return {
        "original_idx": i,
        "student_id": student_id,
        "name": name,
        "subject": subject,
        "text_name": text_name_str,
        "advanced_p": advanced_p_str,
        "advanced_p_str": advanced_p_str,
        "quiz_records": quiz_records,
        "w_nums_for_sheet": w_nums_for_sheet,
        "attendance": attendance,
        "late_time": late_time,
        "concentration": concentration or "-",
        "reaction": reaction or "-",
        "advice": final_advice,
        "parent_msg": final_parent_msg,
        "next_handover": next_handover,
        "assigned_p": assigned_p,
        "completed_p": completed_p,
        "motivation_rank": motivation_rank,
        "next_hw_text": selected_hw_text_str,
        "next_hw_pages": next_hw_pages_str,
        "is_trial": is_trial,
        "is_next_continuous": is_next_continuous,
        "hw_reason": hw_reason_val,
        "hw_fix": hw_fix_val,
        "next_bring": next_bring_val,
        "sw_records": sw_records,
        "val_warnings": val_warnings,
        "warn_ack": warn_ack,
    }, single_saved_now


def render_multi_input_page():
    user_id = st.session_state.get("user_id", st.session_state.get("username", "default_user"))

    # ==========================================================
    # サイドバー：クラウド下書き保存 ＋ チップ設定再読込
    # ==========================================================
    with st.sidebar:
        st.header("☁️ クラウド下書き保存")
        st.caption("サーバーがスリープしても、データはスプレッドシートに守られます！")

        last_saved_time = st.session_state.get("last_saved_time", None)
        if last_saved_time:
            st.success(f"🕒 最終保存: {last_saved_time}")
        else:
            st.caption("最終保存日時: 未取得（またはデータなし）")

        c1, c2 = st.columns(2)
        if c1.button("☁ 保存", use_container_width=True):
            draft = {}
            for k, v in st.session_state.items():
                if (k == "num_blocks" or k.startswith(DRAFT_PREFIXES)) and _is_safe_draft_value(v):
                    draft[k] = v

            if not draft or len(draft) < 3:
                st.error("⚠️ 入力データがないため保存をキャンセルしました。")
            else:
                with st.spinner("クラウドへ保存中..."):
                    success, saved_time = robust_api_call(
                        save_draft_to_sheet, username=user_id, draft_data=draft, fallback_value=(False, None)
                    )
                    if success:
                        st.session_state["last_saved_time"] = saved_time
                        st.success("✅ クラウド保存完了！")
                        time.sleep(1.2)
                        st.rerun()
                    else:
                        st.error("保存に失敗しました。")

        if c2.button("📂 復元", use_container_width=True):
            with st.spinner("クラウドから復元中..."):
                draft, saved_time = robust_api_call(load_draft_from_sheet, username=user_id, fallback_value=(None, None))
                if draft:
                    for k, v in draft.items():
                        st.session_state[k] = v
                    st.session_state["last_saved_time"] = saved_time
                    st.success("✅ 復元しました！")
                    time.sleep(1.2)
                    st.rerun()
                else:
                    st.warning("クラウドに保存データがありません")

        if st.button("🗑️ 保存データを削除", use_container_width=True):
            with st.spinner("削除中..."):
                success = robust_api_call(delete_draft_from_sheet, username=user_id, fallback_value=False)
                if success:
                    st.session_state["last_saved_time"] = None
                    st.success("✅ 削除しました！")
                    time.sleep(1.2)
                    st.rerun()
                else:
                    st.error("削除に失敗しました")

        st.divider()
        if st.button("🔄 報告書チップ設定を再読込", use_container_width=True):
            get_report_chips_master.clear()
            get_textbook_page_master.clear()
            st.success("✅ スプレッドシートの最新チップを読み込みます。")
            time.sleep(0.8)
            st.rerun()

        st.divider()
        st.warning("🚨 **【重要】離席時の注意**\n\n一定時間でサーバーがスリープします。**入力途中で離席する際は必ず「☁️ 保存」を押してください！**")

    if last_saved_time:
        st.error("⚠️ **前回中断した入力データがクラウドに残っています！** 続きから入力する場合は、左メニューの「📂 復元」を先に押してください。")

    # --- マスタデータ一括読み込み（キャッシュ済みで高速） ---
    student_df = cached_get_student_master()
    if not student_df.empty:
        student_options = (student_df["生徒ID"].astype(str) + " - " + student_df["生徒名"]).tolist()
    else:
        student_options = []
        st.warning("生徒データが取得できませんでした。")

    teacher_names = safe_get_teacher_names()
    textbook_master = cached_get_textbook_master()
    textbook_page_master = cached_get_textbook_page_master()
    text_options = list(textbook_master.keys())

    quiz_details = cached_get_quiz_master()
    quiz_names = []
    for key in quiz_details.keys():
        if "_" in key:
            q_name = key.split("_", 1)[0]
            if q_name not in quiz_names:
                quiz_names.append(q_name)
    if not quiz_names:
        quiz_names = ["設定なし"]

    df_all_logs = cached_get_all_logs()
    type_advice_dict = cached_get_type_advice()
    chips_rows = cached_get_report_chips()
    ai_rewrite_enabled = is_ai_report_rewrite_enabled()

    st.write("### 🗂️ 授業コマの管理（選択式・高速入力）")
    st.caption("💡 チップをタップすると右側に保護者向け文章が自動生成されます。2コマ連続の生徒は「🔗 次コマも連続受講」にチェックを入れてください。")
    num_blocks = st.session_state.get("num_blocks", 1)

    col_add, col_del, _ = st.columns([2, 2, 6])
    with col_add:
        st.button("➕ 新しいコマ（タブ）を追加", use_container_width=True, on_click=add_tab)
    with col_del:
        if num_blocks > 1:
            st.button("➖ 最後のタブを削除", use_container_width=True, on_click=remove_tab)

    tabs = st.tabs([f"📝 コマ {b+1}" for b in range(num_blocks)])

    single_save_triggered = None
    all_save_triggered = None

    for b in range(num_blocks):
        with tabs[b]:
            with st.container(border=True):
                c1, c2, c3, c4 = st.columns([1.4, 1.5, 1.6, 2.0])
                date = c1.date_input("授業日", datetime.date.today(), key=f"class_date_{b}")
                teacher_name = c2.selectbox("👨‍🏫 担当講師", teacher_names, index=None, placeholder="講師を選択", key=f"sb_teacher_{b}")
                class_type = c3.radio("👥 授業形態", ["1:1", "1:2", "1:3", "1:1(Q)"], horizontal=True, key=f"class_type_{b}")
                class_slot = c4.selectbox("⏰ 授業コマ", TIME_SLOTS, index=None, placeholder="コマを選択", key=f"sb_class_slot_{b}")

            if not teacher_name or not class_slot:
                st.info(f"👆 コマ {b+1} の「担当講師」と「授業コマ」を選択してください。")
                continue

            slot_idx = TIME_SLOTS.index(class_slot) if class_slot in TIME_SLOTS else -1
            next_class_slot = TIME_SLOTS[slot_idx + 1] if 0 <= slot_idx < len(TIME_SLOTS) - 1 else None
            next_slot_short = next_class_slot.split(" ")[0] if next_class_slot else ""

            num_students = int(class_type.split(":")[1].replace("(Q)", ""))

            actual_attendees = 0
            next_cont_attendees = 0
            for temp_i in range(num_students):
                if st.session_state.get(f"saved_flag_{b}_{temp_i}", False):
                    att_status = str(st.session_state.get(f"saved_att_{b}_{temp_i}", "出席") or "出席")
                    cont_flag = st.session_state.get(f"saved_next_cont_{b}_{temp_i}", False)
                else:
                    att_status = str(st.session_state.get(f"att_{b}_{temp_i}") or "出席（通常）")
                    cont_flag = st.session_state.get(f"next_cont_{b}_{temp_i}", False)
                if "欠席" not in att_status:
                    actual_attendees += 1
                    if next_class_slot and cont_flag:
                        next_cont_attendees += 1

            is_quality = "(Q)" in class_type
            q_suffix = "(Q)" if is_quality else ""
            actual_class_type = f"1:{actual_attendees}{q_suffix}" if actual_attendees > 0 else class_type
            next_actual_class_type = f"1:{max(1, next_cont_attendees)}{q_suffix}"

            input_data_list = []

            # 🌟 1:1は即2ペイン、1:2・1:3は全幅の生徒切替タブで1人ずつ広く表示（切替時の値消失ゼロ）
            if num_students == 1:
                data_item, saved_now = _render_student_workspace(
                    b, 0, num_students, date, teacher_name, class_slot, actual_class_type,
                    next_class_slot, next_slot_short, next_actual_class_type,
                    student_df, student_options, textbook_master, textbook_page_master, text_options,
                    quiz_details, quiz_names, df_all_logs, type_advice_dict,
                    chips_rows, ai_rewrite_enabled,
                )
                if data_item is not None:
                    input_data_list.append(data_item)
                if saved_now:
                    single_save_triggered = True
            else:
                status_badges = [_get_student_tab_label(b, i) for i in range(num_students)]
                st.markdown(" ｜ ".join(status_badges))

                stu_tab_labels = [f"👤 生徒 {i+1}" for i in range(num_students)]
                stu_tabs = st.tabs(stu_tab_labels)
                for i in range(num_students):
                    with stu_tabs[i]:
                        data_item, saved_now = _render_student_workspace(
                            b, i, num_students, date, teacher_name, class_slot, actual_class_type,
                            next_class_slot, next_slot_short, next_actual_class_type,
                            student_df, student_options, textbook_master, textbook_page_master, text_options,
                            quiz_details, quiz_names, df_all_logs, type_advice_dict,
                            chips_rows, ai_rewrite_enabled,
                        )
                        if data_item is not None:
                            input_data_list.append(data_item)
                        if saved_now:
                            single_save_triggered = True

            st.divider()

            # ==========================================================
            # 🚀 【全員まとめて保存】完全バルク対応版（既存仕様100%維持）
            # ==========================================================
            if len(input_data_list) > 0:
                if actual_attendees < num_students and actual_attendees > 0:
                    st.info(f"💡 タブ内に欠席者がいるため、実際の授業形態は「{actual_class_type}」として記録されます。")

                if next_class_slot and next_cont_attendees > 0:
                    st.info(f"🔗 **連続コマ自動登録あり**: 保存時に **{next_class_slot}** に **{next_cont_attendees}名（{next_actual_class_type}）** 分の給与カウント用記録が自動追加されます。")

                btn_label = (
                    f"🚀 コマ {b+1} の全員の記録をまとめて保存する"
                    if len(input_data_list) == num_students
                    else f"🚀 コマ {b+1} の【未保存の {len(input_data_list)}名】をまとめて保存する"
                )

                if st.button(btn_label, type="primary", key=f"save_all_{b}", use_container_width=True):
                    unacked_students = []
                    for data in input_data_list:
                        idx_chk = data["original_idx"]
                        if st.session_state.get(f"saved_flag_{b}_{idx_chk}", False) or "欠席" in data.get("attendance", ""):
                            continue
                        if data.get("val_warnings") and not data.get("warn_ack", True):
                            unacked_students.append(f"{data['name']}（警告{len(data['val_warnings'])}件が未確認）")

                    if unacked_students:
                        st.warning(
                            "⚠️ 表現チェックが未確認の生徒がいるため一括保存を待機しました。右ペインの警告を修正するか、確認チェックを入れてから再度押してください：\n- "
                            + "\n- ".join(unacked_students)
                        )
                    else:
                        with st.status("データを保存中...", expanded=True) as status:
                            all_main_log_rows = []
                            all_continuous_next_rows = []
                            all_class_quiz_rows = []
                            all_school_work_rows = []
                            pending_updates = []
                            absent_indices = []

                            date_str = date.strftime("%Y/%m/%d") if hasattr(date, "strftime") else str(date)

                            for data in input_data_list:
                                options_idx = data["original_idx"]
                                if st.session_state.get(f"saved_flag_{b}_{options_idx}", False):
                                    continue

                                if "欠席" in data.get("attendance", ""):
                                    absent_indices.append((options_idx, data.get("name", "生徒"), data.get("attendance", "")))
                                    continue

                                all_main_log_rows.append(_build_main_log_row(
                                    date_str,
                                    data.get("student_id", ""),
                                    data.get("name", ""),
                                    data.get("subject", ""),
                                    data.get("text_name", ""),
                                    data.get("advanced_p_str", ""),
                                    teacher_name,
                                    actual_class_type,
                                    data.get("attendance", ""),
                                    class_slot,
                                    data.get("advice", ""),
                                    data.get("parent_msg", ""),
                                    data.get("next_handover", ""),
                                    data.get("assigned_p", 0),
                                    data.get("completed_p", 0),
                                    data.get("motivation_rank", ""),
                                    data.get("hw_reason", ""),
                                    data.get("hw_fix", ""),
                                    data.get("next_hw_text", ""),
                                    data.get("next_hw_pages", ""),
                                    data.get("late_time", ""),
                                    data.get("concentration", ""),
                                    data.get("reaction", ""),
                                    data.get("next_bring", ""),
                                ))

                                if next_class_slot and data.get("is_next_continuous"):
                                    all_continuous_next_rows.append(_build_continuous_next_row(
                                        date_str=date_str,
                                        student_id=data.get("student_id", ""),
                                        name=data.get("name", ""),
                                        teacher_name=teacher_name,
                                        next_class_type=next_actual_class_type,
                                        next_class_slot=next_class_slot,
                                        origin_slot=class_slot,
                                    ))

                                if data.get("quiz_records"):
                                    slot_short = class_slot.split(" ")[0] if class_slot else "授業内"
                                    for q in data["quiz_records"]:
                                        all_class_quiz_rows.append([
                                            date_str, data["name"], q["quiz_name"], q["unit"], q["score"], "", slot_short
                                        ])

                                if data.get("sw_records"):
                                    for sw_rec in data["sw_records"]:
                                        all_school_work_rows.append([
                                            date_str, data["student_id"], data["name"], data["subject"],
                                            sw_rec["text"], sw_rec["start"], sw_rec["end"], teacher_name,
                                        ])

                                pending_updates.append(data)

                            rows_to_send = all_main_log_rows + all_continuous_next_rows
                            all_success = True

                            if rows_to_send:
                                status.write("📝 全員のメイン記録（連続コマ分含む）を一括送信中...")
                                if not robust_api_call(save_logs_to_spreadsheet, rows_to_send, fallback_value=False):
                                    all_success = False

                            if all_success and all_class_quiz_rows:
                                status.write("💯 全員の小テスト記録を一括送信中...")
                                if not robust_api_call(save_quizzes_to_dedicated_sheet, all_class_quiz_rows, fallback_value=False):
                                    all_success = False

                            if all_success and all_school_work_rows:
                                status.write("🎒 学校ワークの進捗を送信中...")
                                if not robust_api_call(save_school_work_progress_logs, all_school_work_rows, fallback_value=False):
                                    all_success = False

                            if all_success:
                                for options_idx, abs_name, abs_att in absent_indices:
                                    st.session_state[f"saved_flag_{b}_{options_idx}"] = True
                                    st.session_state[f"saved_name_{b}_{options_idx}"] = abs_name
                                    st.session_state[f"saved_att_{b}_{options_idx}"] = abs_att
                                    st.session_state[f"saved_next_cont_{b}_{options_idx}"] = False

                                for data in pending_updates:
                                    options_idx = data["original_idx"]
                                    if "欠席" not in data["attendance"] and not data.get("is_trial"):
                                        try:
                                            robust_api_call(
                                                update_student_homework_rate,
                                                data["name"], data["subject"], data["assigned_p"], data["completed_p"],
                                            )
                                        except Exception:
                                            pass
                                    st.session_state[f"saved_flag_{b}_{options_idx}"] = True
                                    st.session_state[f"saved_name_{b}_{options_idx}"] = data["name"]
                                    st.session_state[f"saved_att_{b}_{options_idx}"] = data.get("attendance", "")
                                    st.session_state[f"saved_next_cont_{b}_{options_idx}"] = data.get("is_next_continuous", False)

                                status.update(label="保存完了！", state="complete", expanded=False)
                                if all_continuous_next_rows:
                                    st.success(f"✅ コマ {b+1}（{actual_attendees}名）＋ 連続 {next_slot_short}（{len(all_continuous_next_rows)}名）の記録を保存しました！")
                                else:
                                    st.success(f"✅ コマ {b+1}（{actual_attendees}名）の記録を保存しました！")
                                st.session_state["last_saved_time"] = None
                                all_save_triggered = (b, num_students)
                            else:
                                status.update(label="一部の保存に失敗しました", state="error", expanded=True)
                                st.error("🚨 通信エラーが発生しました。時間を置いてからやり直してください。")

            saved_count = sum(1 for idx in range(num_students) if st.session_state.get(f"saved_flag_{b}_{idx}", False))
            if saved_count == num_students and num_students > 0 and not all_save_triggered:
                st.success("🎉 このコマの全員の入力が完了しました！画面をリセットします...")
                all_save_triggered = (b, num_students)

    # --- コマ完了後の状態クリーンアップ ---
    if all_save_triggered:
        b_idx, students_count = all_save_triggered
        for k in ["class_date", "sb_teacher", "class_type", "sb_class_slot"]:
            st.session_state.pop(f"{k}_{b_idx}", None)

        target_prefixes = [
            "sel_student", "new_name", "att", "late", "sub", "hw_mode", "cont", "hw_forgot",
            "done_start", "done_end", "texts", "new_usage_text", "adv_start", "adv_end",
            "q_toggle", "num_q", "q_name", "q_chap", "q_score", "w",
            "conc", "reac", "hw_texts", "new_hw_text", "hw_ranges_num",
            "n_s", "n_e", "advc", "p_msg", "next_h", "d_s", "d_e",
            "saved_flag", "saved_name", "saved_att", "saved_next_cont",
            "hw_reason", "hw_fix", "bring", "adv_unit", "hw_unit",
            "adv_ranges_num", "adv_s", "adv_e",
            "sw_toggle", "num_sw", "sw_text", "sw_s", "sw_e", "next_cont", "warn_ack",
            "chip_stumble", "chip_tip", "chip_ex", "chip_good", "chip_follow",
            "chip_bring", "chip_ho", "spec_note",
            "rpt_mode", "rpt_sig", "rpt_adv_final", "rpt_par_final",
            "rpt_undo_adv", "rpt_undo_par", "rpt_ai_notice", "rpt_pending_apply",
        ]
        for i_idx in range(students_count):
            for key in list(st.session_state.keys()):
                for p in target_prefixes:
                    if key == f"{p}_{b_idx}_{i_idx}" or key.startswith(f"{p}_{b_idx}_{i_idx}_"):
                        del st.session_state[key]
                        break

        time.sleep(1.2)
        st.rerun()

    elif single_save_triggered:
        time.sleep(1.2)
        st.rerun()