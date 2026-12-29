# views/analysis.py

import streamlit as st
import pandas as pd
import re

from utils.g_sheets import (
    get_all_logs,
    load_line_history,
)
from utils.api_guard import robust_api_call


def _normalize_name(val) -> str:
    return re.sub(r"[\s\u3000]+", "", str(val or "").strip())


def render_analysis_page(selected_student=None, df_history_preloaded: pd.DataFrame | None = None):
    if selected_student and " - " in selected_student:
        student_id = selected_student.split(" - ")[0].strip()
        name = selected_student.split(" - ")[1].strip()
    else:
        name = str(selected_student or "").strip()
        student_id = "未設定"

    if df_history_preloaded is not None:
        df_history = df_history_preloaded.copy()
    else:
        with st.spinner("📊 履歴データを取得中..."):
            df_all_logs = robust_api_call(get_all_logs, fallback_value=pd.DataFrame())
        df_history = pd.DataFrame()
        if not df_all_logs.empty and "APIエラー発生" not in df_all_logs.columns:
            mask = pd.Series(False, index=df_all_logs.index)
            if student_id != "未設定" and "生徒ID" in df_all_logs.columns:
                mask |= df_all_logs["生徒ID"].astype(str).str.strip() == student_id
            n_col = "名前" if "名前" in df_all_logs.columns else ("生徒名" if "生徒名" in df_all_logs.columns else None)
            if n_col and name:
                mask |= df_all_logs[n_col].apply(_normalize_name) == _normalize_name(name)
            df_history = df_all_logs[mask].copy()

    # --- 振替授業の残高バナー ---
    if not df_history.empty and "出欠" in df_history.columns:
        absent_count = int((df_history["出欠"] == "欠席（後日振替あり）").sum())
        makeup_count = int((df_history["出欠"] == "出席（振替授業を消化）").sum())
        balance = absent_count - makeup_count
        if balance > 0:
            st.error(f"⚠️ **未消化の振替授業が【 {balance} コマ 】残っています！** （欠席: {absent_count}回 ／ 振替消化: {makeup_count}回）")
        else:
            st.success(f"✅ 現在、未消化の振替授業はありません。（欠席: {absent_count}回 ／ 振替消化: {makeup_count}回）")

    sub_logs, sub_line, sub_prog = st.tabs([
        "📚 過去の授業ログ",
        "💬 LINE送受信履歴",
        "📖 テキスト進捗グラフ",
    ])

    # ----------------------------------------------------------
    # 1. 過去の授業ログ（検索・科目絞り込み付き）
    # ----------------------------------------------------------
    with sub_logs:
        if df_history.empty:
            st.info(f"「授業ログ統合」シートに {name} さんの履歴は見つかりませんでした。")
        else:
            df_disp = df_history.copy()
            df_disp["_dt"] = pd.to_datetime(df_disp["日時"], format="mixed", errors="coerce")

            fc1, fc2 = st.columns([2, 1], vertical_alignment="bottom")
            sub_opts = ["全科目"] + sorted([str(s) for s in df_disp["科目"].dropna().unique() if str(s).strip() not in ("", "-")]) if "科目" in df_disp.columns else ["全科目"]
            sel_sub = fc1.selectbox("科目で絞り込み", sub_opts, key=f"ana_sub_{student_id}_{name}")
            hide_cont = fc2.checkbox("連続コマ省略行を隠す", value=True, key=f"ana_hide_cont_{student_id}_{name}")

            if sel_sub != "全科目" and "科目" in df_disp.columns:
                df_disp = df_disp[df_disp["科目"].astype(str) == sel_sub]
            if hide_cont and "出欠" in df_disp.columns:
                df_disp = df_disp[~df_disp["出欠"].astype(str).str.contains("報告書省略", na=False)]

            df_disp = df_disp.sort_values("_dt", ascending=False).drop(columns=["_dt"])
            st.caption(f"表示件数：{len(df_disp)} 件（修正は左メニューの「🛠️ 授業記録の修正」から行えます）")
            st.dataframe(df_disp, use_container_width=True, hide_index=True)

    # ----------------------------------------------------------
    # 2. LINE送受信履歴（Phase 1：送信ログ自動蓄積 ／ Phase 2：GAS受信ログ対応）
    # ----------------------------------------------------------
    with sub_line:
        df_line_all = robust_api_call(load_line_history, fallback_value=pd.DataFrame())
        if df_line_all.empty:
            st.info("まだLINE送受信履歴はありません。公式LINEから授業報告を送信すると自動でここに蓄積されます。")
        else:
            mask_l = pd.Series(False, index=df_line_all.index)
            if student_id != "未設定" and "生徒ID" in df_line_all.columns:
                mask_l |= df_line_all["生徒ID"].astype(str).str.strip() == student_id
            if "生徒名" in df_line_all.columns and name:
                mask_l |= df_line_all["生徒名"].apply(_normalize_name) == _normalize_name(name)
            df_line_s = df_line_all[mask_l].copy()

            if df_line_s.empty:
                st.info(f"{name} さんのLINE送受信履歴はまだありません。")
            else:
                df_line_s["_dt"] = pd.to_datetime(df_line_s["日時"], format="mixed", errors="coerce")
                df_line_s = df_line_s.sort_values("_dt", ascending=False)
                st.caption(f"累計 **{len(df_line_s)} 件** のLINE履歴（新しい順）")

                for l_idx, row in df_line_s.head(30).iterrows():
                    dt_str = str(row.get("日時", ""))
                    direction = str(row.get("方向", "送信"))
                    msg_type = str(row.get("種別", ""))
                    staff = str(row.get("担当者", ""))
                    body = str(row.get("本文", ""))
                    dir_icon = "📤" if direction == "送信" else "📥"
                    first_line = body.splitlines()[0][:28] if body else ""

                    with st.expander(f"{dir_icon} [{direction}] {dt_str} ｜ {msg_type}（{staff}） {first_line}...", expanded=False):
                        st.text(body)

    # ----------------------------------------------------------
    # 3. テキスト進捗グラフ（連続コマ自動行を除外して綺麗に描画）
    # ----------------------------------------------------------
    with sub_prog:
        if df_history.empty:
            st.info("進捗データがありません。")
        else:
            df_p = df_history.copy()
            if "出欠" in df_p.columns:
                df_p = df_p[~df_p["出欠"].astype(str).str.contains("報告書省略", na=False)]
            df_p["日時"] = pd.to_datetime(df_p["日時"], format="mixed", errors="coerce")

            def _parse_page_data(row):
                val = row.get("終了ページ")
                if pd.isna(val):
                    return None, None
                s = str(val).strip()
                if not s or s == "-":
                    return None, None

                text_name = row.get("テキスト", "")
                text_name = "" if pd.isna(text_name) else str(text_name).strip()
                page_str = s

                if ":" in s:
                    parts = s.split(":", 1)
                    text_name = parts[0].strip()
                    page_str = parts[1].strip()

                if "〜" in page_str:
                    target = page_str.split("〜")[-1]
                elif "-" in page_str:
                    target = page_str.split("-")[-1]
                else:
                    target = page_str

                nums = re.findall(r"\d+", target)
                page_num = int(nums[-1]) if nums else None
                if page_num is None:
                    all_nums = re.findall(r"\d+", page_str)
                    if all_nums:
                        page_num = int(all_nums[-1])

                if not text_name:
                    sub = row.get("科目", "その他")
                    text_name = "その他" if pd.isna(sub) or not str(sub).strip() else str(sub).strip()

                return text_name, page_num

            res = df_p.apply(_parse_page_data, axis=1, result_type="expand")
            df_p["グラフ用テキスト"] = res[0]
            df_p["グラフ用ページ"] = res[1]
            df_chart = df_p.dropna(subset=["日時", "グラフ用ページ"]).sort_values("日時")

            if df_chart.empty:
                st.info("グラフ表示できる有効なページデータがありません。")
            else:
                for t_name in df_chart["グラフ用テキスト"].unique():
                    if not str(t_name).strip():
                        continue
                    df_sub = df_chart[df_chart["グラフ用テキスト"] == t_name]
                    if not df_sub.empty:
                        st.markdown(f"##### 📘 {t_name}")
                        st.line_chart(data=df_sub, x="日時", y="グラフ用ページ")