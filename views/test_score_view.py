# views/test_score_view.py

import streamlit as st
import pandas as pd
import altair as alt
import plotly.graph_objects as go


def _clean_str(val) -> str:
    if pd.isna(val):
        return ""
    s = str(val).strip()
    return "" if s in ("-", "nan", "None") else s


def _calc_naishin_totals(df_nai: pd.DataFrame) -> pd.DataFrame:
    """通知表DataFrameに 5科内申合計(/25) と 9科内申合計(/45) を付与する"""
    df = df_nai.copy()
    cols_5 = ["英語 内申", "数学 内申", "国語 内申", "理科 内申", "社会 内申"]
    cols_4 = ["保体 内申", "技家 内申", "美術 内申", "音楽 内申"]

    num_5 = pd.DataFrame({c: pd.to_numeric(df[c], errors="coerce") for c in cols_5 if c in df.columns})
    num_9 = pd.DataFrame({c: pd.to_numeric(df[c], errors="coerce") for c in (cols_5 + cols_4) if c in df.columns})

    df["5科内申(/25)"] = num_5.sum(axis=1, min_count=1).apply(lambda x: int(x) if pd.notna(x) else "")
    df["9科内申(/45)"] = num_9.sum(axis=1, min_count=1).apply(lambda x: int(x) if pd.notna(x) else "")
    return df


def render_test_score_view(df_student_tests: pd.DataFrame):
    """テスト・模試・内申点の統合ダッシュボード（種別ごとの正確な色分け対応）"""
    if df_student_tests is None or df_student_tests.empty or "APIエラー発生" in df_student_tests.columns:
        st.info("まだ成績データがありません。「テスト・模試・内申の入力/修正」から登録してください。")
        return

    df_view = df_student_tests.copy()
    df_view["日時_dt"] = pd.to_datetime(df_view["日時"], format="mixed", errors="coerce")
    df_view = df_view.sort_values("日時_dt")

    score_cols = ["英語", "数学", "国語", "理科", "社会", "総合"]
    for col in score_cols:
        if col in df_view.columns:
            df_view[col + "_num"] = pd.to_numeric(df_view[col], errors="coerce")

    df_regular = df_view[df_view["テスト種別"].isin(["定期テスト(中間など)", "期末テスト"])].copy()
    df_mock = df_view[df_view["テスト種別"] == "外部模試"].copy()
    df_naishin = df_view[df_view["テスト種別"] == "通知表（内申点）"].copy()

    st.subheader("📊 成績ダッシュボード")

    # ==========================================================
    # 1. 最上部：3大指標の最新ハイライト（定期・模試・内申）
    # ==========================================================
    top_c1, top_c2, top_c3 = st.columns(3)

    with top_c1:
        if not df_regular.empty:
            lat_r = df_regular.iloc[-1]
            prev_r = df_regular.iloc[-2] if len(df_regular) > 1 else None
            tot_val = lat_r.get("総合_num")
            prev_tot = prev_r.get("総合_num") if prev_r is not None else None
            delta_tot = int(tot_val - prev_tot) if (pd.notna(tot_val) and pd.notna(prev_tot)) else None
            val_str = f"{int(tot_val)}点" if pd.notna(tot_val) else "集計不可"
            d_str = lat_r["日時_dt"].strftime("%Y/%m/%d") if pd.notna(lat_r["日時_dt"]) else ""
            st.metric(f"🏫 最新 定期テスト5科 ({d_str})", val_str, delta=delta_tot)
        else:
            st.metric("🏫 最新 定期テスト5科", "未登録")

    with top_c2:
        if not df_mock.empty:
            lat_m = df_mock.iloc[-1]
            prev_m = df_mock.iloc[-2] if len(df_mock) > 1 else None
            dev5_cur = pd.to_numeric(lat_m.get("偏差値_5科"), errors="coerce")
            dev5_prev = pd.to_numeric(prev_m.get("偏差値_5科"), errors="coerce") if prev_m is not None else None
            delta_dev = round(float(dev5_cur - dev5_prev), 1) if (pd.notna(dev5_cur) and pd.notna(dev5_prev)) else None
            m_label = _clean_str(lat_m.get("模試名")) or "外部模試"
            judge_str = _clean_str(lat_m.get("志望校判定"))
            val_str = f"偏差値 {dev5_cur:.1f}" if pd.notna(dev5_cur) else "偏差値なし"
            if judge_str:
                val_str += f" ({judge_str})"
            st.metric(f"📝 最新 外部模試 ({m_label})", val_str, delta=delta_dev)
        else:
            st.metric("📝 最新 外部模試", "未登録")

    with top_c3:
        if not df_naishin.empty:
            df_nai_tot = _calc_naishin_totals(df_naishin)
            lat_n = df_nai_tot.iloc[-1]
            prev_n = df_nai_tot.iloc[-2] if len(df_nai_tot) > 1 else None
            n9_cur = pd.to_numeric(lat_n.get("9科内申(/45)"), errors="coerce")
            n5_cur = pd.to_numeric(lat_n.get("5科内申(/25)"), errors="coerce")
            n9_prev = pd.to_numeric(prev_n.get("9科内申(/45)"), errors="coerce") if prev_n is not None else None
            delta_n9 = int(n9_cur - n9_prev) if (pd.notna(n9_cur) and pd.notna(n9_prev)) else None
            if pd.notna(n9_cur):
                val_str = f"9科 {int(n9_cur)}/45" + (f" (5科 {int(n5_cur)})" if pd.notna(n5_cur) else "")
            elif pd.notna(n5_cur):
                val_str = f"5科 {int(n5_cur)}/25"
            else:
                val_str = "未入力"
            st.metric("🔥 最新 内申点合計", val_str, delta=delta_n9)
        else:
            st.metric("🔥 最新 内申点合計", "未登録")

    st.divider()

    # ==========================================================
    # 2. 最新 定期テストの5教科バランス（KPI＋レーダーチャート）
    # ==========================================================
    if not df_regular.empty:
        st.markdown("#### 🌟 最新の定期テスト詳細")
        latest = df_regular.iloc[-1]
        prev = df_regular.iloc[-2] if len(df_regular) > 1 else None

        metrics = [
            ("英語", "英語_num"), ("数学", "数学_num"), ("国語", "国語_num"),
            ("理科", "理科_num"), ("社会", "社会_num"), ("総合", "総合_num"),
        ]
        m_cols = st.columns(6)
        for i, (label, col_name) in enumerate(metrics):
            if col_name in latest and pd.notna(latest[col_name]):
                val = int(latest[col_name])
                delta = None
                if prev is not None and col_name in prev and pd.notna(prev[col_name]):
                    delta = int(val - int(prev[col_name]))
                m_cols[i].metric(label=label, value=f"{val}点", delta=delta)
            else:
                m_cols[i].metric(label=label, value="-")

        st.write("")
        r_col1, r_col2 = st.columns([1.2, 1])
        with r_col1:
            categories = ["英語", "数学", "国語", "理科", "社会"]
            scores = [float(latest[f"{c}_num"]) if (f"{c}_num" in latest and pd.notna(latest[f"{c}_num"])) else 0.0 for c in categories]
            if any(s > 0 for s in scores):
                fig = go.Figure(data=go.Scatterpolar(
                    r=scores + [scores[0]],
                    theta=categories + [categories[0]],
                    fill="toself",
                    marker=dict(color="#FF4B4B"),
                    name="最新成績",
                ))
                fig.update_layout(
                    polar=dict(radialaxis=dict(visible=True, range=[0, 100])),
                    showlegend=False,
                    margin=dict(l=30, r=30, t=20, b=20),
                    height=270,
                )
                st.plotly_chart(fig, use_container_width=True)

        with r_col2:
            d_str = latest["日時_dt"].strftime("%Y/%m/%d") if pd.notna(latest["日時_dt"]) else str(latest.get("日時", ""))
            memo_r = _clean_str(latest.get("メモ"))
            memo_line = f"\n🗒️ **メモ**: {memo_r}" if memo_r else ""
            st.info(
                f"📅 **実施日**: {d_str}\n\n"
                f"📝 **種別**: {latest.get('テスト種別', '-')}{memo_line}\n\n"
                "💡 **面談・指導のヒント**\n"
                "・緑色の数字（↑）は前回からの伸びです。面談時はまずここを承認しましょう。\n"
                "・レーダーチャートが凹んでいる科目が、次回テスト対策や講習提案の優先候補です。"
            )
    else:
        st.info("定期テストのデータが登録されると、ここに5教科KPIとレーダーチャートが表示されます。")

    st.divider()

    # ==========================================================
    # 3. 成績推移チャート（種別別）
    # ==========================================================
    st.markdown("#### 📈 成績推移チャート")
    tab_reg, tab_mock, tab_nai = st.tabs(["🏫 定期テスト推移", "📝 外部模試・偏差値推移", "🔥 内申点・学習態度推移"])

    with tab_reg:
        if not df_regular.empty:
            plot_reg = df_regular.dropna(subset=["日時_dt"]).copy()
            cols_exist = [f"{c}_num" for c in ["英語", "数学", "国語", "理科", "社会"] if f"{c}_num" in plot_reg.columns]
            plot_data = plot_reg.set_index("日時_dt")[cols_exist].dropna(how="all")
            if not plot_data.empty:
                plot_data.columns = [c.replace("_num", "") for c in plot_data.columns]
                st.line_chart(plot_data)
            else:
                st.caption("グラフ表示できる教科の点数がありません。")
        else:
            st.caption("定期テストのデータがありません。")

    with tab_mock:
        if not df_mock.empty:
            mock_mode = st.radio(
                "表示する偏差値",
                ["総合（5科・3科）", "科目別（英・数・国・理・社）"],
                horizontal=True,
                key="view_mock_chart_mode"
            )
            df_m_plot = df_mock.dropna(subset=["日時_dt"]).copy()
            if "模試名" not in df_m_plot.columns:
                df_m_plot["模試名"] = "外部模試"
            if "志望校判定" not in df_m_plot.columns:
                df_m_plot["志望校判定"] = "-"

            target_cols = (
                [c for c in ["偏差値_5科", "偏差値_3科"] if c in df_m_plot.columns]
                if mock_mode == "総合（5科・3科）"
                else [c for c in ["英語 偏差値", "数学 偏差値", "国語 偏差値", "理科 偏差値", "社会 偏差値"] if c in df_m_plot.columns]
            )
            if target_cols:
                melted = df_m_plot.melt(
                    id_vars=["日時_dt", "模試名", "志望校判定"],
                    value_vars=target_cols,
                    var_name="区分",
                    value_name="偏差値",
                )
                melted["偏差値"] = pd.to_numeric(melted["偏差値"], errors="coerce")
                melted = melted.dropna(subset=["偏差値"])
                if not melted.empty:
                    y_min = max(20, int(melted["偏差値"].min() // 5 * 5 - 5))
                    y_max = min(90, int(melted["偏差値"].max() // 5 * 5 + 10))
                    chart_m = alt.Chart(melted).mark_line(point=True).encode(
                        x=alt.X("日時_dt:T", title="実施日"),
                        y=alt.Y("偏差値:Q", scale=alt.Scale(domain=[y_min, y_max])),
                        color=alt.Color("区分:N"),
                        tooltip=[
                            alt.Tooltip("日時_dt:T", title="実施日", format="%Y/%m/%d"),
                            alt.Tooltip("模試名:N", title="模試名"),
                            alt.Tooltip("区分:N", title="区分"),
                            alt.Tooltip("偏差値:Q", title="偏差値", format=".1f"),
                            alt.Tooltip("志望校判定:N", title="判定"),
                        ],
                    ).properties(height=300)
                    st.altair_chart(chart_m, use_container_width=True)
                else:
                    st.caption("グラフ表示できる偏差値データがありません。")
            else:
                st.caption("偏差値列が見つかりません。")
        else:
            st.caption("外部模試のデータがありません。")

    with tab_nai:
        if df_naishin.empty:
            st.caption("内申点・態度のデータがまだ登録されていません。")
        else:
            subjects = ["英語", "数学", "国語", "理科", "社会", "保体", "技家", "美術", "音楽"]
            selected_subs = st.multiselect("表示する科目を選択", subjects, default=["英語", "数学", "国語"], key="view_nai_subs")

            df_n_plot = df_naishin.dropna(subset=["日時_dt"]).copy()
            col_n, col_a = st.columns(2)
            with col_n:
                st.markdown("**🏫 内申点 (1〜5) 推移**")
                plot_data_n = pd.DataFrame({"日時": df_n_plot["日時_dt"]})
                for sub in selected_subs:
                    col_name = f"{sub} 内申"
                    if col_name in df_n_plot.columns:
                        plot_data_n[sub] = pd.to_numeric(df_n_plot[col_name], errors="coerce")
                melted_n = plot_data_n.melt("日時", var_name="科目", value_name="内申").dropna(subset=["内申"])
                if not melted_n.empty:
                    chart_n = alt.Chart(melted_n).mark_line(point=True).encode(
                        x=alt.X("日時:T", title="日付"),
                        y=alt.Y("内申:Q", scale=alt.Scale(domain=[1, 5]), axis=alt.Axis(values=[1, 2, 3, 4, 5])),
                        color="科目:N",
                        tooltip=["日時:T", "科目:N", "内申:Q"],
                    ).properties(height=280)
                    st.altair_chart(chart_n, use_container_width=True)
                else:
                    st.caption("選択科目の内申データがありません。")

            with col_a:
                st.markdown("**🔥 学習態度 (A〜C) 推移**")
                att_map = {"A": 3, "B": 2, "C": 1}
                plot_data_a = pd.DataFrame({"日時": df_n_plot["日時_dt"]})
                for sub in selected_subs:
                    col_name = f"{sub} 態度"
                    if col_name in df_n_plot.columns:
                        plot_data_a[sub] = df_n_plot[col_name].astype(str).str.strip().map(att_map)
                melted_a = plot_data_a.melt("日時", var_name="科目", value_name="値").dropna(subset=["値"])
                if not melted_a.empty:
                    chart_a = alt.Chart(melted_a).mark_line(point=True).encode(
                        x=alt.X("日時:T", title="日付"),
                        y=alt.Y(
                            "値:Q",
                            scale=alt.Scale(domain=[1, 3]),
                            axis=alt.Axis(values=[1, 2, 3], labelExpr="datum.value == 3 ? 'A' : datum.value == 2 ? 'B' : 'C'"),
                        ),
                        color="科目:N",
                        tooltip=["日時:T", "科目:N"],
                    ).properties(height=280)
                    st.altair_chart(chart_a, use_container_width=True)
                else:
                    st.caption("選択科目の態度データがありません。")

    st.divider()

    # ==========================================================
    # 4. 種別ごとの成績履歴詳細（適正な色分けヒートマップ）
    # ==========================================================
    st.markdown("#### 📋 成績履歴詳細")
    h_tab_reg, h_tab_mock, h_tab_nai = st.tabs([
        f"🏫 定期テスト ({len(df_regular)}件)",
        f"📝 外部模試 ({len(df_mock)}件)",
        f"🔥 通知表・内申 ({len(df_naishin)}件)",
    ])

    with h_tab_reg:
        if df_regular.empty:
            st.caption("定期テストの履歴はありません。")
        else:
            reg_cols = [
                c for c in ["日時", "テスト種別", "英語", "数学", "国語", "理科", "社会", "総合",
                            "保体", "技術", "家庭", "美術", "音楽", "9科総合", "メモ"]
                if c in df_regular.columns
            ]
            disp_reg = df_regular.sort_values("日時_dt", ascending=False)[reg_cols].fillna("").astype(str)
            sub_score_cols = [c for c in ["英語", "数学", "国語", "理科", "社会", "保体", "技術", "家庭", "美術", "音楽"] if c in disp_reg.columns]

            def _style_reg_score(val):
                try:
                    v = float(val)
                    if v >= 80:
                        return "background-color: #d1e7dd; color: #0f5132; font-weight: bold;"
                    if v < 50:
                        return "background-color: #f8d7da; color: #842029; font-weight: bold;"
                except Exception:
                    pass
                return ""

            st.dataframe(
                disp_reg.style.map(_style_reg_score, subset=sub_score_cols),
                hide_index=True,
                use_container_width=True,
            )

    with h_tab_mock:
        if df_mock.empty:
            st.caption("外部模試の履歴はありません。")
        else:
            mock_cols = [
                c for c in ["日時", "模試名", "志望校判定", "偏差値_5科", "偏差値_3科",
                            "英語 偏差値", "数学 偏差値", "国語 偏差値", "理科 偏差値", "社会 偏差値",
                            "英語", "数学", "国語", "理科", "社会", "総合", "結果票URL", "メモ"]
                if c in df_mock.columns
            ]
            disp_mock = df_mock.sort_values("日時_dt", ascending=False)[mock_cols].fillna("").astype(str)
            dev_cols = [c for c in ["偏差値_5科", "偏差値_3科", "英語 偏差値", "数学 偏差値", "国語 偏差値", "理科 偏差値", "社会 偏差値"] if c in disp_mock.columns]

            def _style_dev(val):
                try:
                    v = float(val)
                    if v >= 60:
                        return "background-color: #d1e7dd; color: #0f5132; font-weight: bold;"
                    if v < 45:
                        return "background-color: #f8d7da; color: #842029; font-weight: bold;"
                except Exception:
                    pass
                return ""

            col_cfg = {}
            if "結果票URL" in disp_mock.columns:
                disp_mock["結果票URL"] = disp_mock["結果票URL"].apply(lambda u: u if str(u).startswith("http") else "")
                col_cfg["結果票URL"] = st.column_config.LinkColumn("結果票", display_text="📂 開く")

            st.dataframe(
                disp_mock.style.map(_style_dev, subset=dev_cols),
                column_config=col_cfg,
                hide_index=True,
                use_container_width=True,
            )

    with h_tab_nai:
        if df_naishin.empty:
            st.caption("通知表（内申点）の履歴はありません。")
        else:
            df_nai_disp_base = _calc_naishin_totals(df_naishin.sort_values("日時_dt", ascending=False))
            nai_cols = [
                c for c in ["日時", "9科内申(/45)", "5科内申(/25)",
                            "英語 内申", "数学 内申", "国語 内申", "理科 内申", "社会 内申",
                            "保体 内申", "技家 内申", "美術 内申", "音楽 内申",
                            "英語 態度", "数学 態度", "国語 態度", "理科 態度", "社会 態度",
                            "保体 態度", "技家 態度", "美術 態度", "音楽 態度", "メモ"]
                if c in df_nai_disp_base.columns
            ]
            disp_nai = df_nai_disp_base[nai_cols].fillna("").astype(str)
            grade_cols = [c for c in disp_nai.columns if c.endswith("内申")]
            att_cols = [c for c in disp_nai.columns if c.endswith("態度")]

            def _style_naishin(val):
                try:
                    v = int(float(val))
                    if v >= 4:
                        return "background-color: #d1e7dd; color: #0f5132; font-weight: bold;"
                    if v <= 2:
                        return "background-color: #f8d7da; color: #842029; font-weight: bold;"
                except Exception:
                    pass
                return ""

            def _style_att(val):
                if val == "A":
                    return "background-color: #d1e7dd; color: #0f5132; font-weight: bold;"
                if val == "C":
                    return "background-color: #f8d7da; color: #842029; font-weight: bold;"
                return ""

            styler_nai = disp_nai.style.map(_style_naishin, subset=grade_cols).map(_style_att, subset=att_cols)
            st.dataframe(styler_nai, hide_index=True, use_container_width=True)