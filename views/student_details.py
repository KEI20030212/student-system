# views/student_details.py

import streamlit as st
import pandas as pd
import datetime
import time
import re

from utils.g_sheets import (
    get_student_master,
    update_student_info,
    update_student_care_note,
    load_test_scores,
    get_all_logs,
    get_all_teacher_names,
    get_type_advice_dict,
    load_enrollment_records,
    save_enrollment_record,
    delete_enrollment_record,
    load_claim_records,
    save_claim_record,
    delete_claim_record,
)
from utils.api_guard import robust_api_call
from utils.report_guard import get_parent_care_note

from views.test_score_input import render_test_score_manager, filter_student_test_scores
from views.test_score_view import render_test_score_view
from views.analysis import render_analysis_page

CARE_NOTE_TEMPLATES = {
    "選択して追記...": "",
    "厳しい表現NG（褒め優先）": "厳しい言い方に敏感なご家庭。点数が低い回でも必ず「今日できた1点」を最初に書いてください。",
    "宿題の催促NG（塾フォロー中心）": "宿題未達成を強く指摘すると保護者様が気に病まれるため、家庭への催促は書かず「塾でのフォロー方針」中心で書いてください。",
    "進路・志望校の言及NG": "受験校・進路は面談調整中のため、報告書では志望校名や合否の見通しには触れないでください。",
    "丁寧な経過共有希望": "学習の細かな変化を知りたい保護者様。具体的な単元名・小テスト結果・次回の狙いを丁寧に書いてください。",
}

ENROLL_SUBJECTS = ["英語", "数学", "国語", "理科", "社会", "算数", "その他"]
COMPATIBILITY_OPTIONS = ["◎ 非常に良好", "○ 良好", "△ 要注意", "× 要変更検討"]
CLAIM_CHANNELS = ["公式LINE", "電話", "三者面談", "教室・口頭", "メール", "その他"]
CLAIM_SEVERITIES = ["高", "中", "低"]
CLAIM_CATEGORIES = ["指導・講師", "宿題・進度", "成績・テスト結果", "報告書・連絡", "日程・振替", "料金・事務", "その他"]
CLAIM_STATUSES = ["未対応", "対応中", "完了"]


def _normalize_name(val) -> str:
    return re.sub(r"[\s\u3000]+", "", str(val or "").strip())


def _safe_str(val) -> str:
    if pd.isna(val):
        return ""
    s = str(val).strip()
    return "" if s in ("-", "nan", "None", "未設定") else s


def _extract_line_id(info: dict) -> str:
    for col in ("LINEユーザーID", "LINE_ID", "LINE ID", "line_user_id", "LINEユーザーId"):
        if col in info:
            v = _safe_str(info.get(col))
            if v:
                return v
    return ""


def _filter_by_student(df: pd.DataFrame, student_id: str, student_name: str) -> pd.DataFrame:
    if df is None or df.empty or "APIエラー発生" in df.columns:
        return pd.DataFrame()
    mask = pd.Series(False, index=df.index)
    sid_str = str(student_id or "").strip()
    if sid_str and sid_str not in ("未設定", "NEW", "TRIAL") and "生徒ID" in df.columns:
        mask |= df["生徒ID"].astype(str).str.strip() == sid_str
    n_col = "生徒名" if "生徒名" in df.columns else ("名前" if "名前" in df.columns else None)
    if n_col and student_name:
        target_norm = _normalize_name(student_name)
        mask |= df[n_col].apply(_normalize_name) == target_norm
    return df[mask].copy()


@st.cache_data(ttl=600, show_spinner=False)
def cached_get_type_advice():
    return robust_api_call(get_type_advice_dict, fallback_value={})


def _render_kpi_summary_bar(
    student_id: str,
    selected_student: str,
    info: dict,
    df_student_tests: pd.DataFrame,
    df_student_logs: pd.DataFrame,
    care_note: str,
    open_claims_count: int,
    is_admin: bool,
):
    """能力×やる気マトリクスに代わる、統合KPIサマリーバー"""
    if care_note:
        st.error(f"🚨 **【保護者配慮メモ（必読・非公開）】**\n\n{care_note}")

    if is_admin and open_claims_count > 0:
        st.warning(f"🔥 この生徒には **未対応・対応中のクレームが {open_claims_count} 件** あります。「🚨 対応・クレーム履歴」タブを確認してください。")

    # 基本情報1行サマリー
    grade = _safe_str(info.get("学年")) or "学年未設定"
    school = _safe_str(info.get("学校名")) or "学校未設定"
    target = _safe_str(info.get("志望校・目的")) or "志望校未設定"
    subjects = _safe_str(info.get("受講科目")) or "未設定"
    line_id = _extract_line_id(info)
    line_badge = "📲 LINE連携済" if line_id else "📋 LINE未連携"

    with st.container(border=True):
        st.markdown(
            f"### 👤 {selected_student}（{grade} ／ {school}）"
            f" `ID: {student_id}` `{line_badge}`"
        )
        st.caption(f"🎯 志望校・目的：**{target}** ｜ 📚 受講科目：**{subjects}**")

        # 5つのKPIを算出
        latest_reg_val, latest_reg_delta = "未登録", None
        latest_mock_val, latest_mock_delta = "未登録", None
        latest_nai_val, latest_nai_delta = "未登録", None

        if df_student_tests is not None and not df_student_tests.empty:
            df_t = df_student_tests.copy()
            df_t["日時_dt"] = pd.to_datetime(df_t["日時"], format="mixed", errors="coerce")
            df_t = df_t.sort_values("日時_dt")

            # 1. 最新定期テスト5科
            df_reg = df_t[df_t["テスト種別"].isin(["定期テスト(中間など)", "期末テスト"])]
            if not df_reg.empty and "総合" in df_reg.columns:
                cur = pd.to_numeric(df_reg.iloc[-1]["総合"], errors="coerce")
                prev = pd.to_numeric(df_reg.iloc[-2]["総合"], errors="coerce") if len(df_reg) > 1 else None
                if pd.notna(cur):
                    latest_reg_val = f"{int(cur)}点"
                    if prev is not None and pd.notna(prev):
                        latest_reg_delta = int(cur - prev)

            # 2. 最新外部模試
            df_mock = df_t[df_t["テスト種別"] == "外部模試"]
            if not df_mock.empty and "偏差値_5科" in df_mock.columns:
                cur_m = pd.to_numeric(df_mock.iloc[-1]["偏差値_5科"], errors="coerce")
                prev_m = pd.to_numeric(df_mock.iloc[-2]["偏差値_5科"], errors="coerce") if len(df_mock) > 1 else None
                judge = _safe_str(df_mock.iloc[-1].get("志望校判定"))
                if pd.notna(cur_m):
                    latest_mock_val = f"{cur_m:.1f}" + (f" ({judge})" if judge else "")
                    if prev_m is not None and pd.notna(prev_m):
                        latest_mock_delta = round(float(cur_m - prev_m), 1)

            # 3. 最新内申合計
            df_nai = df_t[df_t["テスト種別"] == "通知表（内申点）"]
            if not df_nai.empty:
                c5 = [c for c in ["英語 内申", "数学 内申", "国語 内申", "理科 内申", "社会 内申"] if c in df_nai.columns]
                c9 = c5 + [c for c in ["保体 内申", "技家 内申", "美術 内申", "音楽 内申"] if c in df_nai.columns]
                s9 = pd.DataFrame({c: pd.to_numeric(df_nai[c], errors="coerce") for c in c9}).sum(axis=1, min_count=1)
                s5 = pd.DataFrame({c: pd.to_numeric(df_nai[c], errors="coerce") for c in c5}).sum(axis=1, min_count=1)
                cur_n9 = s9.iloc[-1] if not s9.empty else None
                cur_n5 = s5.iloc[-1] if not s5.empty else None
                prev_n9 = s9.iloc[-2] if len(s9) > 1 else None
                if pd.notna(cur_n9):
                    latest_nai_val = f"9科 {int(cur_n9)}/45"
                    if prev_n9 is not None and pd.notna(prev_n9):
                        latest_nai_delta = int(cur_n9 - prev_n9)
                elif pd.notna(cur_n5):
                    latest_nai_val = f"5科 {int(cur_n5)}/25"

        # 4. 宿題履行率
        raw_hw = _safe_str(info.get("宿題履行率"))
        hw_disp = raw_hw if raw_hw else "-"
        if hw_disp != "-" and not hw_disp.endswith("%"):
            hw_disp += "%"

        # 5. 未消化振替コマ
        makeup_balance = 0
        if df_student_logs is not None and not df_student_logs.empty and "出欠" in df_student_logs.columns:
            abs_cnt = int((df_student_logs["出欠"] == "欠席（後日振替あり）").sum())
            mk_cnt = int((df_student_logs["出欠"] == "出席（振替授業を消化）").sum())
            makeup_balance = max(0, abs_cnt - mk_cnt)

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("🏫 最新 定期5科", latest_reg_val, delta=latest_reg_delta)
        k2.metric("📝 最新 模試偏差値", latest_mock_val, delta=latest_mock_delta)
        k3.metric("🔥 最新 内申合計", latest_nai_val, delta=latest_nai_delta)
        k4.metric("🏠 宿題履行率", hw_disp)
        k5.metric("🔄 未消化振替", f"{makeup_balance} コマ")


def _render_profile_and_enrollment_tab(
    student_id: str,
    selected_student: str,
    info: dict,
    care_note: str,
    df_enroll_student: pd.DataFrame,
    is_admin: bool,
    key_scope: str,
):
    """タブ1：基本情報・保護者配慮メモ・レギュラー受講＆講師相性"""
    col_left, col_right = st.columns([1.05, 1])

    # --- 左：プロフィール＆基本情報編集 ---
    with col_left:
        with st.container(border=True):
            st.markdown("#### 📋 プロフィール情報")
            st.markdown(f"**🎓 学年**: {_safe_str(info.get('学年')) or '未設定'}")
            st.markdown(f"**🏫 学校名**: {_safe_str(info.get('学校名')) or '未設定'}（{_safe_str(info.get('学校区分')) or '区分未設定'}）")
            if _safe_str(info.get("受験区分")):
                st.markdown(f"**🔥 受験区分**: {_safe_str(info.get('受験区分'))}")
            st.markdown(f"**🎯 志望校・目的**: {_safe_str(info.get('志望校・目的')) or '未設定'}")
            st.markdown(f"**📚 受講科目**: {_safe_str(info.get('受講科目')) or '未設定'}")
            st.markdown(f"**📋 契約コース**: {_safe_str(info.get('契約コース')) or '未設定'}")
            if is_admin:
                st.markdown(f"**✉️ 保護者メール**: {_safe_str(info.get('保護者メールアドレス')) or '未設定'}")
                cur_line = _extract_line_id(info)
                st.markdown(f"**📲 LINEユーザーID**: `{cur_line}`" if cur_line else "**📲 LINEユーザーID**: 未登録")

            disp_types = _safe_str(info.get("タイプ"))
            if disp_types:
                st.markdown(f"**🎯 生徒タイプ**: {disp_types.replace('、', ' / ')}")
                type_advice_dict = cached_get_type_advice()
                advices = [f"・{t_adv}" for t_key, t_adv in type_advice_dict.items() if t_key in disp_types]
                if advices:
                    st.info("💡 **指導・面談アドバイス（生徒タイプ別）**\n\n" + "\n".join(advices))
            else:
                st.markdown("**🎯 生徒タイプ**: 未設定")

            if is_admin:
                with st.expander("✏️ 基本情報を編集する（管理者のみ）", expanded=False):
                    with st.form(f"edit_student_info_form_{key_scope}"):
                        new_grade = st.text_input("学年 (例: 中2)", value=_safe_str(info.get("学年")))

                        c_ex1, c_ex2 = st.columns(2)
                        exam_opts = ["", "受験生"]
                        cur_exam = _safe_str(info.get("受験区分"))
                        new_exam = c_ex1.selectbox("🔥 受験区分", exam_opts, index=exam_opts.index(cur_exam) if cur_exam in exam_opts else 0)

                        school_opts = ["", "公立", "私立・国立"]
                        cur_sch = _safe_str(info.get("学校区分"))
                        new_school_type = c_ex2.selectbox("🏫 学校区分", school_opts, index=school_opts.index(cur_sch) if cur_sch in school_opts else 0)

                        new_school = st.text_input("学校名", value=_safe_str(info.get("学校名")))
                        new_target = st.text_input("志望校・通塾目的", value=_safe_str(info.get("志望校・目的")))
                        new_subjects = st.text_input("受講科目 (例: 英語, 数学)", value=_safe_str(info.get("受講科目")))
                        new_parent_email = st.text_input("✉️ 保護者メールアドレス", value=_safe_str(info.get("保護者メールアドレス")))
                        new_line_id = st.text_input("📲 LINEユーザーID（複数の場合はカンマ区切り）", value=_extract_line_id(info))

                        st.markdown("##### 📋 契約コース (回数/月)")
                        raw_course = str(info.get("契約コース", ""))
                        b_match = re.search(r"Bコース[:：](\d+)", raw_course)
                        q_match = re.search(r"Qコース[:：](\d+)", raw_course)
                        cc1, cc2 = st.columns(2)
                        b_val = cc1.number_input("Bコース", min_value=0, value=int(b_match.group(1)) if b_match else 0, step=1)
                        q_val = cc2.number_input("Qコース", min_value=0, value=int(q_match.group(1)) if q_match else 0, step=1)

                        type_opts = ["充実", "訓練", "実用", "関係", "自尊", "報酬"]
                        cur_types = [t for t in _safe_str(info.get("タイプ")).split("、") if t in type_opts]
                        new_types = st.multiselect("🎯 生徒タイプ（複数選択可）", type_opts, default=cur_types)

                        if st.form_submit_button("💾 基本情報を保存", type="primary", use_container_width=True):
                            course_parts = []
                            if b_val > 0:
                                course_parts.append(f"Bコース:{b_val}")
                            if q_val > 0:
                                course_parts.append(f"Qコース:{q_val}")
                            new_contract_str = "、".join(course_parts)
                            new_type_str = "、".join(new_types)

                            with st.spinner("☁️ 基本情報を保存中..."):
                                def _upd_basic():
                                    update_student_info(
                                        student_id, selected_student, new_grade.strip(), new_school.strip(),
                                        new_target.strip(), new_subjects.strip(),
                                        info.get("能力", 3), info.get("やる気", 3),
                                        info.get("内申点", 3), info.get("最新偏差値", 50),
                                        info.get("宿題履行率", 100),
                                        new_exam, new_school_type, new_contract_str, new_type_str,
                                        parent_email=new_parent_email.strip(),
                                        line_user_id=new_line_id.strip(),
                                    )
                                    return True

                                if robust_api_call(_upd_basic, fallback_value=False):
                                    st.success("✅ 基本情報を保存しました！")
                                    time.sleep(1.0)
                                    st.rerun()
                                else:
                                    st.error("❌ 保存に失敗しました。")

    # --- 右：保護者配慮メモ クイック編集（管理者のみ） ---
    with col_right:
        with st.container(border=True):
            st.markdown("#### 🚨 保護者配慮メモ（非公開）")
            st.caption("登録すると、授業記録入力画面・LINE/メール送信画面で赤枠表示されます。")

            if is_admin:
                editor_key = f"care_editor_text_{key_scope}"
                if st.session_state.get("care_loaded_sid") != student_id:
                    st.session_state["care_loaded_sid"] = student_id
                    st.session_state[editor_key] = care_note

                tc1, tc2 = st.columns([3, 1], vertical_alignment="bottom")
                picked_tpl = tc1.selectbox("📋 定型文から追記", list(CARE_NOTE_TEMPLATES.keys()), key=f"care_tpl_{key_scope}")
                if tc2.button("＋ 追記", key=f"btn_tpl_add_{key_scope}", use_container_width=True):
                    tpl_body = CARE_NOTE_TEMPLATES.get(picked_tpl, "")
                    if tpl_body:
                        cur = st.session_state.get(editor_key, "").strip()
                        st.session_state[editor_key] = f"{cur}\n{tpl_body}".strip() if cur else tpl_body
                        st.rerun()

                edited_care = st.text_area(
                    "配慮メモ本文（1〜2行で「NG事項＋してほしい書き方」推奨）",
                    height=120,
                    key=editor_key,
                    placeholder="例：厳しい言い方に敏感なご家庭。点数が低い回でも必ず今日できた1点を最初に書いてください。",
                )

                b_save, b_clr = st.columns([2, 1])
                if b_save.button("💾 配慮メモを保存", key=f"btn_save_care_{key_scope}", type="primary", use_container_width=True):
                    with st.spinner("保存中..."):
                        ok, msg = robust_api_call(update_student_care_note, student_id, edited_care, fallback_value=(False, "通信エラー"))
                    if ok:
                        st.session_state["care_loaded_sid"] = None
                        st.success("✅ 保護者配慮メモを保存しました！")
                        time.sleep(1.0)
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

                if care_note:
                    with b_clr.popover("🗑️ 消去", use_container_width=True):
                        st.warning("配慮メモを空欄に戻しますか？")
                        if st.button("消去を実行", key=f"btn_clr_care_{key_scope}", type="primary", use_container_width=True):
                            ok, msg = robust_api_call(update_student_care_note, student_id, "", fallback_value=(False, "通信エラー"))
                            if ok:
                                st.session_state["care_loaded_sid"] = None
                                st.success("✅ 消去しました。")
                                time.sleep(1.0)
                                st.rerun()
                            else:
                                st.error(f"❌ {msg}")
            else:
                if care_note:
                    st.info(care_note)
                else:
                    st.caption("現在、登録されている配慮メモはありません（※編集は管理者のみ）。")

    st.write("")

    # --- 下部：⑥ レギュラー受講科目・週回数・担当講師・相性 ---
    with st.container(border=True):
        st.markdown("#### 📚 レギュラー受講科目・週回数 ＆ 担当講師との相性")
        if is_admin:
            st.caption("※相性評価（◎○△×）と相性メモは管理者のみ閲覧・編集できます（講師・面談モードには非表示）。")

        if df_enroll_student.empty:
            st.caption("まだレギュラー受講・担当講師の登録がありません。")
        else:
            disp_cols = ["科目", "週回数", "担当講師", "相性", "相性メモ", "更新日"] if is_admin else ["科目", "週回数", "担当講師", "更新日"]
            disp_cols = [c for c in disp_cols if c in df_enroll_student.columns]
            st.dataframe(df_enroll_student[disp_cols], hide_index=True, use_container_width=True)

        if is_admin:
            teacher_names = robust_api_call(get_all_teacher_names, fallback_value=[])
            teacher_opts = ["未定"] + list(teacher_names)

            with st.expander("➕ 受講科目・担当講師・相性を登録 / 編集する", expanded=df_enroll_student.empty):
                edit_target_opts = ["🆕 新規登録"]
                rec_map = {}
                if not df_enroll_student.empty and "レコードID" in df_enroll_student.columns:
                    for _, r in df_enroll_student.iterrows():
                        rid = str(r.get("レコードID", "")).strip()
                        lbl = f"✏️ 編集：{r.get('科目', '')} / 週{r.get('週回数', '')}回 / {r.get('担当講師', '')}（{r.get('相性', '')}） [{rid}]"
                        edit_target_opts.append(lbl)
                        rec_map[lbl] = r

                sel_enr_mode = st.selectbox("操作を選択", edit_target_opts, key=f"enr_mode_{key_scope}")
                edit_row = rec_map.get(sel_enr_mode)
                edit_rid = str(edit_row.get("レコードID", "")).strip() if edit_row is not None else None

                with st.form(f"enr_form_{key_scope}_{edit_rid or 'new'}"):
                    ec1, ec2, ec3, ec4 = st.columns([1.2, 1, 1.5, 1.5])
                    cur_sub = _safe_str(edit_row.get("科目")) if edit_row is not None else ENROLL_SUBJECTS[0]
                    e_sub = ec1.selectbox("科目", ENROLL_SUBJECTS, index=ENROLL_SUBJECTS.index(cur_sub) if cur_sub in ENROLL_SUBJECTS else 0)

                    try:
                        cur_wk = int(float(edit_row.get("週回数", 1))) if edit_row is not None else 1
                    except Exception:
                        cur_wk = 1
                    e_wk = ec2.number_input("週回数", min_value=1, max_value=7, value=max(1, min(7, cur_wk)), step=1)

                    cur_tch = _safe_str(edit_row.get("担当講師")) if edit_row is not None else "未定"
                    if cur_tch and cur_tch not in teacher_opts:
                        teacher_opts.append(cur_tch)
                    e_tch = ec3.selectbox("担当講師", teacher_opts, index=teacher_opts.index(cur_tch) if cur_tch in teacher_opts else 0)

                    cur_comp = _safe_str(edit_row.get("相性")) if edit_row is not None else COMPATIBILITY_OPTIONS[1]
                    e_comp = ec4.selectbox("相性評価", COMPATIBILITY_OPTIONS, index=COMPATIBILITY_OPTIONS.index(cur_comp) if cur_comp in COMPATIBILITY_OPTIONS else 1)

                    e_memo = st.text_input(
                        "相性メモ・指導上のポイント（任意）",
                        value=_safe_str(edit_row.get("相性メモ")) if edit_row is not None else "",
                        placeholder="例：質問しやすく相性◎。ただし雑談が長引きやすいので時間配分に注意",
                    )

                    btn_lbl = "💾 上書き保存する" if edit_rid else "➕ 受講・相性を登録する"
                    if st.form_submit_button(btn_lbl, type="primary", use_container_width=True):
                        with st.spinner("保存中..."):
                            ok = robust_api_call(
                                save_enrollment_record,
                                student_id, selected_student, e_sub, e_wk, e_tch, e_comp, e_memo,
                                record_id=edit_rid, fallback_value=False,
                            )
                        if ok:
                            st.success("✅ 受講・講師相性を保存しました！")
                            time.sleep(1.0)
                            st.rerun()
                        else:
                            st.error("❌ 保存に失敗しました。")

                if edit_rid:
                    with st.popover("🗑️ この受講レコードを削除する"):
                        st.warning("この受講・相性レコードを削除しますか？")
                        if st.button("削除を実行", key=f"btn_del_enr_{edit_rid}", type="primary", use_container_width=True):
                            if robust_api_call(delete_enrollment_record, edit_rid, fallback_value=False):
                                st.success("🗑️ 削除しました。")
                                time.sleep(1.0)
                                st.rerun()
                            else:
                                st.error("❌ 削除に失敗しました。")


def _render_claims_tab(
    student_id: str,
    selected_student: str,
    care_note: str,
    df_claims_student: pd.DataFrame,
    key_scope: str,
):
    """タブ4（管理者専用）：⑤ 不満足・クレーム対応履歴"""
    st.subheader("🚨 不満足・クレーム対応履歴（管理者限定・保護者非公開）")
    st.caption("保護者様・生徒様からのご不満やご要望を記録し、再発防止策や「保護者配慮メモ」へ連動させます。")

    current_staff = st.session_state.get("username", st.session_state.get("user_id", "教室長"))

    # --- 新規登録 ---
    with st.expander("➕ 新しい不満足・クレーム履歴を登録する", expanded=df_claims_student.empty):
        with st.form(f"new_claim_form_{key_scope}"):
            c1, c2, c3, c4 = st.columns([1.2, 1.2, 1, 1.4])
            cl_date = c1.date_input("発生日", datetime.date.today())
            cl_channel = c2.selectbox("経路", CLAIM_CHANNELS)
            cl_severity = c3.selectbox("深刻度", CLAIM_SEVERITIES, index=1)
            cl_category = c4.selectbox("カテゴリ", CLAIM_CATEGORIES)

            cl_content = st.text_area(
                "ご不満・ご要望の内容（事実ベースで記録）",
                height=90,
                placeholder="例：授業報告書に「集中力がない」と書かれており、保護者様から表現がきついとのご指摘あり。",
            )
            c5, c6 = st.columns([1, 2])
            cl_status = c5.selectbox("現在の対応状況", CLAIM_STATUSES, index=0)
            cl_staff = c6.text_input("対応担当者", value=str(current_staff))
            cl_plan = st.text_area(
                "対応策・再発防止メモ",
                height=75,
                placeholder="例：当日中にお電話で謝罪・説明。担当講師へ共有し、保護者配慮メモへ追記。",
            )

            if st.form_submit_button("💾 履歴を登録する", type="primary", use_container_width=True):
                if not cl_content.strip():
                    st.error("❌ 内容を入力してください。")
                else:
                    with st.spinner("保存中..."):
                        ok = robust_api_call(
                            save_claim_record,
                            cl_date, student_id, selected_student,
                            cl_channel, cl_severity, cl_category,
                            cl_content, cl_status, cl_plan, cl_staff,
                            fallback_value=False,
                        )
                    if ok:
                        st.success("✅ クレーム・不満足履歴を登録しました。")
                        time.sleep(1.0)
                        st.rerun()
                    else:
                        st.error("❌ 登録に失敗しました。")

    st.divider()

    # --- 登録済み一覧＆ステータス更新・配慮メモ転記 ---
    if df_claims_student.empty:
        st.success("✅ この生徒に関する不満足・クレーム履歴はまだありません。")
        return

    df_disp = df_claims_student.copy()
    df_disp["_dt"] = pd.to_datetime(df_disp.get("発生日"), format="mixed", errors="coerce")
    df_disp = df_disp.sort_values("_dt", ascending=False)

    for _, row in df_disp.iterrows():
        cid = str(row.get("履歴ID", "")).strip()
        c_date = _safe_str(row.get("発生日"))
        c_sev = _safe_str(row.get("深刻度")) or "中"
        c_cat = _safe_str(row.get("カテゴリ"))
        c_stat = _safe_str(row.get("対応状況")) or "未対応"
        c_chan = _safe_str(row.get("経路"))
        c_cont = _safe_str(row.get("内容"))
        c_plan = _safe_str(row.get("対応策・再発防止"))
        c_staff = _safe_str(row.get("担当者"))

        sev_icon = "🔴" if c_sev == "高" else ("🟡" if c_sev == "中" else "🔵")
        stat_badge = "✅ 完了" if c_stat == "完了" else f"🔥 {c_stat}"

        with st.expander(f"{sev_icon} [{stat_badge}] {c_date} ｜ {c_cat}（{c_chan}）｜ 深刻度:{c_sev}", expanded=(c_stat != "完了")):
            st.markdown(f"**📝 内容：**\n{c_cont}")
            if c_plan:
                st.info(f"**🛠️ 現在の対応策・再発防止：**\n{c_plan}")

            with st.form(f"upd_claim_form_{cid}"):
                u1, u2, u3 = st.columns([1.2, 1, 1.4])
                new_stat = u1.selectbox("対応状況", CLAIM_STATUSES, index=CLAIM_STATUSES.index(c_stat) if c_stat in CLAIM_STATUSES else 0)
                new_sev = u2.selectbox("深刻度", CLAIM_SEVERITIES, index=CLAIM_SEVERITIES.index(c_sev) if c_sev in CLAIM_SEVERITIES else 1)
                new_staff = u3.text_input("担当者", value=c_staff)
                new_plan = st.text_area("対応策・再発防止を更新", value=c_plan, height=70)

                if st.form_submit_button("💾 対応状況を更新する", type="primary", use_container_width=True):
                    with st.spinner("更新中..."):
                        ok = robust_api_call(
                            save_claim_record,
                            c_date, student_id, selected_student,
                            c_chan, new_sev, c_cat, c_cont,
                            new_stat, new_plan, new_staff,
                            claim_id=cid, fallback_value=False,
                        )
                    if ok:
                        st.success("✅ 更新しました！")
                        time.sleep(1.0)
                        st.rerun()
                    else:
                        st.error("❌ 更新に失敗しました。")

            act_c1, act_c2 = st.columns([2, 1])
            with act_c1:
                if st.button("🚨 この内容を保護者配慮メモへ追記する", key=f"copy_care_{cid}", use_container_width=True):
                    snippet = f"【{c_date} {c_cat}】{c_plan or c_cont[:60]}"
                    merged = f"{care_note}\n{snippet}".strip() if care_note else snippet
                    ok, msg = robust_api_call(update_student_care_note, student_id, merged, fallback_value=(False, "通信エラー"))
                    if ok:
                        st.session_state["care_loaded_sid"] = None
                        st.success("✅ 保護者配慮メモへ追記しました！（次回入力・送信画面で赤枠表示されます）")
                        time.sleep(1.2)
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")
            with act_c2:
                with st.popover("🗑️ 削除", use_container_width=True):
                    st.warning("このクレーム履歴を削除しますか？")
                    if st.button("削除を実行", key=f"del_claim_{cid}", type="primary", use_container_width=True):
                        if robust_api_call(delete_claim_record, cid, fallback_value=False):
                            st.success("🗑️ 削除しました。")
                            time.sleep(1.0)
                            st.rerun()
                        else:
                            st.error("❌ 削除に失敗しました。")


def render_student_details_page(selected_student_option, df_students: pd.DataFrame | None = None):
    if selected_student_option and " - " in selected_student_option:
        student_id = selected_student_option.split(" - ")[0].strip()
        selected_student = selected_student_option.split(" - ")[1].strip()
    else:
        student_id = "未設定"
        selected_student = str(selected_student_option or "").strip()

    is_admin = st.session_state.get("role") in ("admin", "owner", "head_teacher")

    with st.spinner("統合カルテデータを読み込み中..."):
        if df_students is None or df_students.empty:
            df_students = robust_api_call(get_student_master, fallback_value=pd.DataFrame())
        df_test_all = robust_api_call(load_test_scores, fallback_value=pd.DataFrame())
        df_logs_all = robust_api_call(get_all_logs, fallback_value=pd.DataFrame())
        df_enroll_all = robust_api_call(load_enrollment_records, fallback_value=pd.DataFrame())
        df_claims_all = robust_api_call(load_claim_records, fallback_value=pd.DataFrame()) if is_admin else pd.DataFrame()

    # 生徒プロフィール行を取得
    info = {}
    if not df_students.empty:
        matched = pd.DataFrame()
        if student_id != "未設定" and "生徒ID" in df_students.columns:
            matched = df_students[df_students["生徒ID"].astype(str).str.strip() == student_id]
        if matched.empty and "生徒名" in df_students.columns:
            matched = df_students[df_students["生徒名"].apply(_normalize_name) == _normalize_name(selected_student)]
        if not matched.empty:
            info = matched.iloc[0].to_dict()
            if student_id == "未設定" and "生徒ID" in info:
                student_id = str(info["生徒ID"]).strip()

    care_note = get_parent_care_note(df_students, student_id=student_id, student_name=selected_student)
    df_student_tests = filter_student_test_scores(df_test_all, student_id=student_id, student_name=selected_student)
    df_student_logs = _filter_by_student(df_logs_all, student_id=student_id, student_name=selected_student)
    df_enroll_student = _filter_by_student(df_enroll_all, student_id=student_id, student_name=selected_student)
    df_claims_student = _filter_by_student(df_claims_all, student_id=student_id, student_name=selected_student) if is_admin else pd.DataFrame()

    open_claims_count = 0
    if is_admin and not df_claims_student.empty and "対応状況" in df_claims_student.columns:
        open_claims_count = int((df_claims_student["対応状況"].astype(str).str.strip() != "完了").sum())

    # 1. 常時表示：KPIサマリーバー＆保護者配慮メモ
    _render_kpi_summary_bar(
        student_id=student_id,
        selected_student=selected_student,
        info=info,
        df_student_tests=df_student_tests,
        df_student_logs=df_student_logs,
        care_note=care_note,
        open_claims_count=open_claims_count,
        is_admin=is_admin,
    )

    key_scope = re.sub(r"[^a-zA-Z0-9_]", "_", f"{student_id}_{selected_student}")

    # 2. 横1列の統合タブ（管理者は5タブ／一般講師はクレームタブ非表示の4タブ）
    if is_admin:
        claim_tab_label = f"🚨 対応・クレーム履歴 ({open_claims_count}件)" if open_claims_count > 0 else "🚨 対応・クレーム履歴"
        tab_prof, tab_dash, tab_edit, tab_claim, tab_hist = st.tabs([
            "👤 プロフィール・配慮メモ・受講相性",
            "📈 成績ダッシュボード",
            "✍️ テスト・模試・内申の入力/修正",
            claim_tab_label,
            "📚 授業・振替・LINE履歴",
        ])
    else:
        tab_prof, tab_dash, tab_edit, tab_hist = st.tabs([
            "👤 プロフィール・受講科目",
            "📈 成績ダッシュボード",
            "✍️ テスト・模試・内申の入力/修正",
            "📚 授業・振替・LINE履歴",
        ])
        tab_claim = None

    with tab_prof:
        _render_profile_and_enrollment_tab(
            student_id=student_id,
            selected_student=selected_student,
            info=info,
            care_note=care_note,
            df_enroll_student=df_enroll_student,
            is_admin=is_admin,
            key_scope=key_scope,
        )

    with tab_dash:
        render_test_score_view(df_student_tests)

    with tab_edit:
        render_test_score_manager(
            student_id=student_id,
            student_name=selected_student,
            df_student_tests=df_student_tests,
        )

    if is_admin and tab_claim is not None:
        with tab_claim:
            _render_claims_tab(
                student_id=student_id,
                selected_student=selected_student,
                care_note=care_note,
                df_claims_student=df_claims_student,
                key_scope=key_scope,
            )

    with tab_hist:
        render_analysis_page(
            selected_student_option,
            df_history_preloaded=df_student_logs,
        )