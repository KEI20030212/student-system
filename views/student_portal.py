# views/student_portal.py

import streamlit as st
import time
import pandas as pd
import datetime
import re

from utils.g_sheets import (
    get_student_master,
    update_student_info,
    move_student_to_inactive_sheet,
    get_all_logs,
    load_test_scores,
    load_claim_records,
    sync_self_study_settings_add,
    sync_self_study_settings_remove,
    load_system_settings,
)
from utils.api_guard import robust_api_call

from views.student_details import render_student_details_page
from views.conference_report import render_conference_report
from views.admin_tools import render_admin_tools_page


def _normalize_name(val) -> str:
    return re.sub(r"[\s\u3000]+", "", str(val or "").strip())


def _jump_to_student(option_str: str):
    """アラート一覧のボタンから対象生徒のカルテへ直接移動するコールバック"""
    st.session_state["portal_selected_student"] = option_str


def _parse_branch_map(sys_branch: str) -> dict:
    """設定シートの校舎文字列（例: 校舎A:A, 校舎B:B）を {prefix_lower: branch_name} へ変換"""
    branch_map = {}
    if not sys_branch:
        return branch_map
    for b in str(sys_branch).split(","):
        b = b.strip()
        if ":" in b:
            b_name, pref = b.split(":", 1)
            branch_map[pref.strip().lower()] = b_name.strip()
    return branch_map


def _resolve_branch_name(student_id: str, branch_map: dict) -> str:
    sid_low = str(student_id or "").strip().lower()
    if sid_low == "trial":
        return "体験授業"
    for pref, b_name in branch_map.items():
        if pref and sid_low.startswith(pref):
            return b_name
    return "その他"


def _is_target_grade_for_exam_alert(grade_str: str, include_elem: bool = False) -> bool:
    """方式Bアラートの対象学年か判定する（デフォルトは中・高校生）"""
    g = str(grade_str or "").strip()
    if not g or "卒" in g:
        return False
    if any(k in g for k in ("中", "高")):
        return True
    if include_elem and "小" in g:
        return True
    return False


def _compute_uncollected_alerts(
    df_students: pd.DataFrame,
    df_tests: pd.DataFrame,
    branch_map: dict,
    reg_threshold_days: int = 90,
    nai_threshold_days: int = 150,
    include_elem: bool = False,
):
    """方式B：最終入力日からの経過日数で、定期テスト・内申の未回収生徒を抽出する"""
    reg_alerts = []
    nai_alerts = []

    if df_students.empty or "生徒ID" not in df_students.columns:
        return reg_alerts, nai_alerts

    today = datetime.date.today()
    df_t = pd.DataFrame()
    if df_tests is not None and not df_tests.empty and "APIエラー発生" not in df_tests.columns:
        df_t = df_tests.copy()
        df_t["日時_dt"] = pd.to_datetime(df_t.get("日時"), format="mixed", errors="coerce")
        df_t["_norm_name"] = df_t["生徒名"].apply(_normalize_name) if "生徒名" in df_t.columns else ""
        df_t["_sid"] = df_t["生徒ID"].astype(str).str.strip() if "生徒ID" in df_t.columns else ""

    name_col = "生徒名" if "生徒名" in df_students.columns else "名前"

    for _, s_row in df_students.iterrows():
        sid = str(s_row.get("生徒ID", "")).strip()
        sname = str(s_row.get(name_col, "")).strip()
        grade = str(s_row.get("学年", "")).strip()
        if not sid or not sname or sid.lower() == "trial":
            continue
        if not _is_target_grade_for_exam_alert(grade, include_elem=include_elem):
            continue

        branch = _resolve_branch_name(sid, branch_map)
        option_str = f"{sid} - {sname}"
        s_norm = _normalize_name(sname)

        if not df_t.empty:
            s_tests = df_t[(df_t["_sid"] == sid) | (df_t["_norm_name"] == s_norm)]
        else:
            s_tests = pd.DataFrame()

        # 1. 定期テストチェック
        reg_rows = (
            s_tests[s_tests["テスト種別"].isin(["定期テスト(中間など)", "期末テスト"])].dropna(subset=["日時_dt"])
            if not s_tests.empty and "テスト種別" in s_tests.columns
            else pd.DataFrame()
        )
        if reg_rows.empty:
            reg_alerts.append({
                "sid": sid, "name": sname, "grade": grade, "branch": branch,
                "option": option_str, "days": 9999, "last_str": "未登録（0件）",
            })
        else:
            last_dt = reg_rows["日時_dt"].max().date()
            diff_days = (today - last_dt).days
            if diff_days >= reg_threshold_days:
                reg_alerts.append({
                    "sid": sid, "name": sname, "grade": grade, "branch": branch,
                    "option": option_str, "days": diff_days,
                    "last_str": f"最終: {last_dt.strftime('%Y/%m/%d')}（{diff_days}日前）",
                })

        # 2. 通知表（内申点）チェック
        nai_rows = (
            s_tests[s_tests["テスト種別"] == "通知表（内申点）"].dropna(subset=["日時_dt"])
            if not s_tests.empty and "テスト種別" in s_tests.columns
            else pd.DataFrame()
        )
        if nai_rows.empty:
            nai_alerts.append({
                "sid": sid, "name": sname, "grade": grade, "branch": branch,
                "option": option_str, "days": 9999, "last_str": "未登録（0件）",
            })
        else:
            last_dt = nai_rows["日時_dt"].max().date()
            diff_days = (today - last_dt).days
            if diff_days >= nai_threshold_days:
                nai_alerts.append({
                    "sid": sid, "name": sname, "grade": grade, "branch": branch,
                    "option": option_str, "days": diff_days,
                    "last_str": f"最終: {last_dt.strftime('%Y/%m/%d')}（{diff_days}日前）",
                })

    reg_alerts.sort(key=lambda x: (x["days"] != 9999, -x["days"], x["branch"], x["name"]))
    nai_alerts.sort(key=lambda x: (x["days"] != 9999, -x["days"], x["branch"], x["name"]))
    return reg_alerts, nai_alerts


def _compute_dropout_alerts(df_students: pd.DataFrame, df_logs: pd.DataFrame, branch_map: dict):
    """直近5回の授業ログから退塾リスクのある現役生を自動検知する（連続コマ自動行は除外）"""
    alerts = []
    if df_logs is None or df_logs.empty or "APIエラー発生" in df_logs.columns:
        return alerts

    name_col = "生徒名" if "生徒名" in df_logs.columns else "名前"
    if name_col not in df_logs.columns or "集中力" not in df_logs.columns or "ミスへの反応" not in df_logs.columns:
        return alerts

    # 現役生の名前 → (ID, オプション, 校舎) マップ
    active_map = {}
    if not df_students.empty and "生徒ID" in df_students.columns:
        s_name_col = "生徒名" if "生徒名" in df_students.columns else "名前"
        for _, r in df_students.iterrows():
            sid = str(r.get("生徒ID", "")).strip()
            sname = str(r.get(s_name_col, "")).strip()
            if sid and sname:
                active_map[_normalize_name(sname)] = {
                    "sid": sid,
                    "name": sname,
                    "option": f"{sid} - {sname}",
                    "branch": _resolve_branch_name(sid, branch_map),
                }

    df_clean = df_logs.copy()
    if "出欠" in df_clean.columns:
        df_clean = df_clean[~df_clean["出欠"].astype(str).str.contains("報告書省略", na=False)]
    df_clean["日時"] = pd.to_datetime(df_clean["日時"], format="mixed", errors="coerce")

    for student_name, group in df_clean.groupby(name_col):
        norm_n = _normalize_name(student_name)
        if active_map and norm_n not in active_map:
            continue

        recent_logs = group.sort_values("日時", ascending=False).head(5)
        if len(recent_logs) < 3:
            continue

        attitude_neg = 0
        attend_neg = 0
        for _, row in recent_logs.iterrows():
            conc = str(row.get("集中力", ""))
            reac = str(row.get("ミスへの反応", ""))
            if conc in ("疲労気味", "ムラあり", "集中できない") or reac in ("放置しようとした",):
                attitude_neg += 1

            attendance = str(row.get("出欠", ""))
            try:
                late_time = float(row.get("遅刻時間", 0))
            except (ValueError, TypeError):
                late_time = 0
            if "欠席" in attendance or late_time > 0:
                attend_neg += 1

        total = len(recent_logs)
        att_ratio = attitude_neg / total
        abs_ratio = attend_neg / total
        if att_ratio >= 0.4 or abs_ratio >= 0.4:
            reasons = []
            if att_ratio >= 0.4:
                reasons.append(f"授業態度の悪化（{attitude_neg}/{total}回）")
            if abs_ratio >= 0.4:
                reasons.append(f"遅刻・欠席の多発（{attend_neg}/{total}回）")
            meta = active_map.get(norm_n, {"sid": "", "name": student_name, "option": None, "branch": "その他"})
            alerts.append({
                "sid": meta["sid"],
                "name": meta["name"],
                "option": meta["option"],
                "branch": meta["branch"],
                "ratio": int(max(att_ratio, abs_ratio) * 100),
                "reasons": reasons,
            })

    alerts.sort(key=lambda x: x["ratio"], reverse=True)
    return alerts


def render_student_portal_page():
    col_title, col_toggle = st.columns([3, 1])

    with col_title:
        st.header("🏫 生徒個別ポータル")

    with col_toggle:
        st.markdown("<br>", unsafe_allow_html=True)
        is_conference_mode = st.toggle("👨‍👩‍👦 面談モード", value=False, key="portal_conference_mode")

    if is_conference_mode:
        st.caption("✅ 面談モードON（読取専用・内部メモ非表示）※保護者様と一緒に画面を見るためのモードです。")

    with st.spinner("生徒データを読み込み中..."):
        df_students = robust_api_call(get_student_master, fallback_value=pd.DataFrame())
        if not df_students.empty and "生徒ID" in df_students.columns and "生徒名" in df_students.columns:
            student_options = (
                df_students["生徒ID"].astype(str).str.strip()
                + " - "
                + df_students["生徒名"].astype(str).str.strip()
            ).tolist()
        else:
            student_options = []

    # 削除・退塾等で選択済み生徒がリストから消えていたら安全にリセット
    cur_sel = st.session_state.get("portal_selected_student")
    if cur_sel is not None and cur_sel not in student_options:
        st.session_state["portal_selected_student"] = None

    selected_student = st.selectbox(
        "👤 対象の生徒を選択してください",
        student_options,
        index=None,
        placeholder="-- 生徒ID または 生徒名で検索 --",
        key="portal_selected_student",
    )

    if is_conference_mode:
        st.sidebar.success("✅ 面談モードON（読取専用）")
        st.sidebar.caption("※クレーム履歴・講師相性・配慮メモは自動で隠れます。")
    else:
        st.sidebar.info("✏️ 通常モード（入力・編集）")

    is_admin = st.session_state.get("role") in ("admin", "owner", "head_teacher")

    # ==========================================================
    # A. 生徒が未選択のとき：教室長・オーナー コックピット
    # ==========================================================
    if selected_student is None:
        if is_admin and not is_conference_mode:
            if "flash_success_msg" in st.session_state:
                st.success(st.session_state["flash_success_msg"])
                del st.session_state["flash_success_msg"]

            st.divider()

            settings = robust_api_call(load_system_settings, fallback_value={})
            sys_branch = settings.get("メイン校舎名", "")
            branch_map = _parse_branch_map(sys_branch)

            # コックピット用データを一括取得
            with st.spinner("教室長コックピットを集計中..."):
                df_tests_all = robust_api_call(load_test_scores, fallback_value=pd.DataFrame())
                df_claims_all = robust_api_call(load_claim_records, fallback_value=pd.DataFrame())
                df_logs_all = robust_api_call(get_all_logs, fallback_value=pd.DataFrame())

            # ----------------------------------------------------------
            # 🚨 1. アクション必須アラートボード
            # ----------------------------------------------------------
            st.subheader("🚨 教室長・オーナー アラートコックピット")

            # 校舎フィルタ＆方式Bしきい値設定
            f_col1, f_col2, f_col3, f_col4 = st.columns([1.4, 1, 1, 1.1], vertical_alignment="bottom")
            branch_filter_opts = ["全校舎"] + list(branch_map.values()) + ["その他"]
            selected_branch_filter = f_col1.selectbox("🏫 校舎で絞り込み", branch_filter_opts, key="alert_branch_filter")
            reg_days = int(f_col2.number_input("定期テスト未回収(日)", min_value=30, max_value=365, value=90, step=15, key="alert_reg_days"))
            nai_days = int(f_col3.number_input("内申点未回収(日)", min_value=30, max_value=365, value=150, step=15, key="alert_nai_days"))
            include_elem = f_col4.checkbox("小学生も対象に含める", value=False, key="alert_include_elem")

            reg_alerts, nai_alerts = _compute_uncollected_alerts(
                df_students, df_tests_all, branch_map,
                reg_threshold_days=reg_days,
                nai_threshold_days=nai_days,
                include_elem=include_elem,
            )
            dropout_alerts = _compute_dropout_alerts(df_students, df_logs_all, branch_map)

            # 未対応・対応中クレームの抽出
            open_claims = []
            if df_claims_all is not None and not df_claims_all.empty and "対応状況" in df_claims_all.columns:
                df_open = df_claims_all[df_claims_all["対応状況"].astype(str).str.strip() != "完了"].copy()
                sev_rank = {"高": 0, "中": 1, "低": 2}
                df_open["_rank"] = df_open["深刻度"].astype(str).map(lambda x: sev_rank.get(x.strip(), 9))
                df_open = df_open.sort_values(["_rank", "発生日"], ascending=[True, False])
                for _, r in df_open.iterrows():
                    sid = str(r.get("生徒ID", "")).strip()
                    sname = str(r.get("生徒名", "")).strip()
                    branch = _resolve_branch_name(sid, branch_map)
                    opt_match = f"{sid} - {sname}"
                    open_claims.append({
                        "sid": sid,
                        "name": sname,
                        "branch": branch,
                        "option": opt_match if opt_match in student_options else None,
                        "date": str(r.get("発生日", "")),
                        "severity": str(r.get("深刻度", "中")),
                        "category": str(r.get("カテゴリ", "")),
                        "status": str(r.get("対応状況", "未対応")),
                        "content": str(r.get("内容", ""))[:60],
                    })

            if selected_branch_filter != "全校舎":
                reg_alerts = [x for x in reg_alerts if x["branch"] == selected_branch_filter]
                nai_alerts = [x for x in nai_alerts if x["branch"] == selected_branch_filter]
                dropout_alerts = [x for x in dropout_alerts if x["branch"] == selected_branch_filter]
                open_claims = [x for x in open_claims if x["branch"] == selected_branch_filter]

            # KPIサマリー4枚
            ak1, ak2, ak3, ak4 = st.columns(4)
            ak1.metric("🔥 未対応・対応中クレーム", f"{len(open_claims)} 件")
            ak2.metric("📝 定期テスト 未回収", f"{len(reg_alerts)} 名")
            ak3.metric("📋 内申点（通知表）未回収", f"{len(nai_alerts)} 名")
            ak4.metric("⚠️ 退塾予備軍アラート", f"{len(dropout_alerts)} 名")

            # 1-1. 未対応・対応中クレーム（最優先表示）
            if open_claims:
                with st.container(border=True):
                    st.error(f"🔥 **【最優先】未対応・対応中のクレーム・不満足履歴（{len(open_claims)}件）**")
                    for idx, cl in enumerate(open_claims):
                        c_info, c_btn = st.columns([4.5, 1], vertical_alignment="center")
                        sev_icon = "🔴" if cl["severity"] == "高" else ("🟡" if cl["severity"] == "中" else "🔵")
                        c_info.markdown(
                            f"{sev_icon} **[{cl['severity']} / {cl['status']}] {cl['name']}**（{cl['branch']} / {cl['date']} / {cl['category']}）  \n"
                            f" {cl['content']}"
                        )
                        if cl["option"]:
                            c_btn.button(
                                "開く ➡",
                                key=f"jump_claim_{idx}_{cl['sid']}",
                                use_container_width=True,
                                on_click=_jump_to_student,
                                args=(cl["option"],),
                            )

            # 1-2. 定期テスト・内申 未回収アラート（方式B）
            with st.container(border=True):
                st.markdown("#### 📢 定期テスト・内申点 未回収アラート（方式B：最終入力からの経過日数）")
                t_reg_a, t_nai_a = st.tabs([
                    f"📝 定期テスト未回収 ({len(reg_alerts)}名)",
                    f"📋 内申点（通知表）未回収 ({len(nai_alerts)}名)",
                ])

                with t_reg_a:
                    if not reg_alerts:
                        st.success(f"✅ 対象生徒は全員、直近 {reg_days} 日以内に定期テストが登録されています！")
                    else:
                        st.warning(f"最終登録から **{reg_days}日以上** 経過、または未登録の生徒です。結果表を回収して入力してください。")
                        for idx, item in enumerate(reg_alerts):
                            c_info, c_btn = st.columns([4.5, 1], vertical_alignment="center")
                            c_info.markdown(
                                f"- 👤 **{item['name']}**（{item['grade']} / {item['branch']}） ➡ `{item['last_str']}`"
                            )
                            c_btn.button(
                                "入力へ ➡",
                                key=f"jump_reg_{idx}_{item['sid']}",
                                use_container_width=True,
                                on_click=_jump_to_student,
                                args=(item["option"],),
                            )

                with t_nai_a:
                    if not nai_alerts:
                        st.success(f"✅ 対象生徒は全員、直近 {nai_days} 日以内に通知表（内申点）が登録されています！")
                    else:
                        st.warning(f"最終登録から **{nai_days}日以上** 経過、または未登録の生徒です。通知表の回収・入力を確認してください。")
                        for idx, item in enumerate(nai_alerts):
                            c_info, c_btn = st.columns([4.5, 1], vertical_alignment="center")
                            c_info.markdown(
                                f"- 👤 **{item['name']}**（{item['grade']} / {item['branch']}） ➡ `{item['last_str']}`"
                            )
                            c_btn.button(
                                "入力へ ➡",
                                key=f"jump_nai_{idx}_{item['sid']}",
                                use_container_width=True,
                                on_click=_jump_to_student,
                                args=(item["option"],),
                            )

            # 1-3. 退塾予備軍アラート（連続コマ除外・現役生限定）
            if dropout_alerts:
                with st.container(border=True):
                    st.error(f"⚠️ **【退塾予備軍アラート】最近の様子に変化が見られる生徒（{len(dropout_alerts)}名）**")
                    st.caption("直近5回の通常授業ログから「ネガティブな態度」や「遅刻・欠席の多発」が40%以上の現役生を検知しています。")
                    for idx, ast in enumerate(dropout_alerts):
                        c_info, c_btn = st.columns([4.5, 1], vertical_alignment="center")
                        reason_text = " / ".join(ast["reasons"])
                        c_info.markdown(
                            f"- 👤 **{ast['name']}**（{ast['branch']} / 危険度: **{ast['ratio']}%**） ➡ {reason_text}"
                        )
                        if ast["option"]:
                            c_btn.button(
                                "カルテ ➡",
                                key=f"jump_drop_{idx}_{ast['sid']}",
                                use_container_width=True,
                                on_click=_jump_to_student,
                                args=(ast["option"],),
                            )

            st.divider()

            # ----------------------------------------------------------
            # 2. 折りたたみ管理ツール（新入生登録・新年度一括処理）
            # ----------------------------------------------------------
            branch_opts = {b_name: pref for pref, b_name in branch_map.items()}
            branch_opts["プレフィックスなし (数字のみ)"] = ""

            form_placeholder = st.empty()
            with form_placeholder.container():
                with st.expander("🆕 新入生アカウントを新しく登録する", expanded=False):
                    with st.form("add_new_student_form"):
                        st.markdown("##### 📝 基本情報の入力")
                        selected_branch_key = st.selectbox("🏫 所属校舎（生徒IDの頭文字になります）", list(branch_opts.keys()), index=0)

                        if not df_students.empty and "生徒ID" in df_students.columns:
                            existing_ids = pd.to_numeric(df_students["生徒ID"].astype(str).str.extract(r"(\d+)")[0], errors="coerce").dropna()
                            next_num = int(existing_ids.max() + 1) if not existing_ids.empty else 1
                        else:
                            next_num = 1

                        st.caption(f"🤖 生徒IDは自動で振られます ➡ **【 (校舎頭文字) + {next_num:03d} 】** （例: A{next_num:03d}）")

                        new_name = st.text_input("生徒名（必須）", placeholder="例: 山田 太郎")
                        new_grade = st.text_input("学年", placeholder="例: 中3 / 高1")

                        c_mail, c_line = st.columns(2)
                        new_parent_email = c_mail.text_input("✉️ 保護者メールアドレス", placeholder="例: sample@example.com")
                        new_line_id = c_line.text_input("📲 LINEユーザーID（任意）", placeholder="Uから始まるID（後から登録可）")

                        c_ex1, c_ex2 = st.columns(2)
                        new_exam = c_ex1.selectbox("🔥 受験区分", ["", "受験生"], index=0)
                        new_school_type = c_ex2.selectbox("🏫 学校区分", ["", "公立", "私立・国立"], index=0)

                        new_school = st.text_input("学校名", placeholder="例: ○○中学校")
                        new_target = st.text_input("志望校・通塾目的", placeholder="例: ○○高校合格 / 定期テスト対策")
                        new_subjects = st.text_input("受講科目", placeholder="例: 英語, 数学")

                        st.divider()
                        st.markdown("##### 📋 契約コースの設定 (回数/月)")
                        cc1, cc2 = st.columns(2)
                        b_val = cc1.number_input("Bコース", min_value=0, value=0, step=1)
                        q_val = cc2.number_input("Qコース", min_value=0, value=0, step=1)

                        st.divider()
                        st.markdown("##### 🎯 生徒タイプ ＆ 🚨 保護者配慮メモ（初期設定）")
                        type_opts = ["充実", "訓練", "実用", "関係", "自尊", "報酬"]
                        new_types = st.multiselect("生徒タイプ（複数選択可）", type_opts)
                        new_care_note = st.text_area(
                            "🚨 保護者配慮メモ（非公開・任意）",
                            height=70,
                            placeholder="例：厳しい言い方に敏感なご家庭。必ずできた点を最初に伝える。",
                        )

                        submit_new_student = st.form_submit_button("🚀 新入生をシステムに登録する", type="primary")

            if submit_new_student:
                if not new_name.strip():
                    st.error("❌ 生徒名を入力してください。")
                else:
                    branch_prefix = branch_opts[selected_branch_key]
                    final_student_id = f"{branch_prefix}{next_num:03d}" if branch_prefix else str(next_num)

                    course_parts = []
                    if b_val > 0:
                        course_parts.append(f"Bコース:{b_val}")
                    if q_val > 0:
                        course_parts.append(f"Qコース:{q_val}")
                    new_contract_str = "、".join(course_parts)
                    new_type_str = "、".join(new_types)

                    with st.spinner("スプレッドシートに登録中..."):
                        def _create_student():
                            update_student_info(
                                student_id=final_student_id,
                                name=new_name.strip(),
                                grade=new_grade.strip(),
                                school=new_school.strip(),
                                target=new_target.strip(),
                                subjects=new_subjects.strip(),
                                ability=3,
                                motivation=3,
                                naishin=3,
                                dev_score=50,
                                hw_rate=100,
                                exam_status=new_exam,
                                school_type=new_school_type,
                                contract_course=new_contract_str,
                                student_type=new_type_str,
                                parent_email=new_parent_email.strip(),
                                parent_care_note=new_care_note.strip(),
                                line_user_id=new_line_id.strip(),
                            )
                            return True

                        if robust_api_call(_create_student, fallback_value=False):
                            robust_api_call(
                                sync_self_study_settings_add,
                                student_id=final_student_id,
                                name=new_name.strip(),
                                grade_raw=new_grade.strip(),
                                fallback_value=(False, ""),
                            )
                            st.cache_data.clear()
                            form_placeholder.empty()
                            st.session_state["flash_success_msg"] = (
                                f"🎉 新入生「{new_name}」さんのシステム登録が完了しました！（生徒ID: {final_student_id}）"
                            )
                            st.success("✅ 登録成功！画面を更新します...")
                            time.sleep(1.2)
                            st.rerun()
                        else:
                            st.error("通信エラーにより登録できませんでした。もう一度お試しください。")

            st.write("")
            render_admin_tools_page()
            st.divider()

        st.info("👆 上のリスト（またはアラート横のボタン）から生徒を選択すると、統合カルテが開きます。")
        return

    # ==========================================================
    # B. 生徒が選択されているとき
    # ==========================================================
    if is_conference_mode:
        # すでに取得済みの df_students から info を直接渡す（余分なAPI通信を削減）
        target_sid = selected_student.split(" - ")[0].strip() if " - " in selected_student else ""
        info = {}
        if not df_students.empty and target_sid and "生徒ID" in df_students.columns:
            m = df_students[df_students["生徒ID"].astype(str).str.strip() == target_sid]
            if not m.empty:
                info = m.iloc[0].to_dict()
        render_conference_report(selected_student, info)
    else:
        # 🌟 二重階層ラジオボタンを廃止し、統合5タブカルテを直接表示
        render_student_details_page(selected_student, df_students=df_students)

        # 退塾・アーカイブ手続き（管理者限定）
        if is_admin:
            st.write("")
            st.divider()
            target_id = selected_student.split(" - ")[0].strip()
            target_name = selected_student.split(" - ")[1].strip()

            with st.expander(f"🚨 【管理者限定】{target_name} さんの退塾・アーカイブ手続き", expanded=False):
                st.warning(f"この操作を行うと、{target_name} さんのデータは「退塾生情報」シートに移動し、現役生リストから即座に除外されます。")
                confirm_archive = st.checkbox(
                    f"本当に {target_name} さんの生徒データをアーカイブ（退塾処理）してよろしいですか？",
                    key=f"chk_archive_{target_id}",
                )
                if st.button(f"🚀 {target_name} さんの退塾処理を実行する", key=f"btn_archive_{target_id}", type="primary", use_container_width=True):
                    if not confirm_archive:
                        st.error("⚠️ 処理を実行するには、上記のチェックボックスにチェックを入れてください。")
                    else:
                        with st.spinner("データベースの引っ越し処理を実行中..."):
                            success, err_msg = robust_api_call(move_student_to_inactive_sheet, target_id, fallback_value=(False, "通信タイムアウト"))
                            if success:
                                robust_api_call(
                                    sync_self_study_settings_remove,
                                    student_id=target_id,
                                    name=target_name,
                                    fallback_value=(False, ""),
                                )
                                st.cache_data.clear()
                                st.session_state["portal_selected_student"] = None
                                st.session_state["flash_success_msg"] = f"✅ {target_name} さんの退塾アーカイブ処理が正常に完了しました。"
                                st.success("処理が完了しました！画面を更新します...")
                                time.sleep(1.2)
                                st.rerun()
                            else:
                                st.error(f"❌ 処理に失敗しました。理由: {err_msg}")