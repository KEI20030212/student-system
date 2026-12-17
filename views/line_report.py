import streamlit as st
from views.line_report_generate import render_report_generation_tab
from views.line_report_reply import render_parent_reply_tab
from views.line_parent_reply_dashboard import render_parent_reply_dashboard
from views.line_monthly_report import render_monthly_visual_report_tab
from views.email_report_generate import render_email_report_tab
from utils.line_api import get_line_message_quota

LINE_BRANCHES = ["田端新町校", "東十条駅前校"]


def render_branch_quota_cards(warn_threshold: int = 20):
    """田端新町校・東十条駅前校の今月のLINE残り通数を横並びで表示"""
    cols = st.columns(len(LINE_BRANCHES))

    for col, branch_name in zip(cols, LINE_BRANCHES):
        with col:
            with st.container(border=True):
                st.markdown(f"**🏫 {branch_name}（今月のLINE通数）**")
                info = get_line_message_quota(branch_name)

                if not info.get("ok"):
                    st.caption(f"⚠️ 取得不可：{info.get('error')}")
                    continue

                used = info["used"]
                limit = info["limit"]
                remaining = info["remaining"]

                if limit is None:
                    st.metric("今月の送信済", f"{used:,} 通", help="上限設定なしのプランです")
                    st.caption("月間上限：設定なし")
                    continue

                m1, m2 = st.columns(2)
                m1.metric("残り通数", f"{remaining:,} 通")
                m2.metric("送信済 / 上限", f"{used:,} / {limit:,} 通")

                ratio = min(used / limit, 1.0) if limit > 0 else 1.0
                st.progress(ratio, text=f"消化率 {ratio * 100:.1f}%")

                if remaining == 0:
                    st.error("上限到達：月末までコピペ手動送信へ切替")
                elif remaining <= warn_threshold:
                    st.warning(f"残り {remaining} 通です（上限間近）")


def render_line_report_page():
    col_h, col_r = st.columns([0.8, 0.2])
    with col_h:
        st.header("📱 LINE用 授業報告レポート管理")
    with col_r:
        if st.button("🔄 データを更新", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    user_role = st.session_state.get('role', '')

    can_use_report = user_role in ['admin', 'owner', 'am', 'head_teacher']
    can_use_reply = user_role in ['admin', 'owner', 'am']

    # 送信権限があるユーザーのみ、上部に両校舎の残り通数を横並び表示
    if can_use_report:
        render_branch_quota_cards(warn_threshold=20)

    if can_use_reply:
        main_tab1, main_tab2, main_tab3, main_tab4, main_tab5 = st.tabs([
            "📱 LINEレポート一括生成",
            "📧 メール送信用レポート生成",
            "💬 保護者返信・ファン化度記録",
            "📂 過去の返信アーカイブ",
            "🖼️ 月末ビジュアルレポート生成"
        ])

        with main_tab1:
            render_report_generation_tab(can_use_report)
        with main_tab2:
            render_email_report_tab(can_use_report)
        with main_tab3:
            render_parent_reply_tab()
        with main_tab4:
            render_parent_reply_dashboard()
        with main_tab5:
            render_monthly_visual_report_tab()
    else:
        render_report_generation_tab(can_use_report)