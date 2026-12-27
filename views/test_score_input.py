# views/test_score_input.py

import streamlit as st
import pandas as pd
import datetime
import time
import re

from utils.g_sheets import (
    load_test_scores,
    save_test_score,
    update_test_score_data,
    delete_test_score_data,
)
from utils.api_guard import robust_api_call

TEST_TYPE_OPTIONS = [
    "定期テスト(中間など)",
    "期末テスト",
    "外部模試",
    "通知表（内申点）",
    "その他",
]

MOCK_NAME_PRESETS = [
    "進研テスト",
    "Vもぎ",
    "首都模試",
    "代ゼミ模試",
    "Wもぎ",
    "駿台模試",
    "河合模試",
    "全統模試",
    "その他（手入力）",
]


def _normalize_name(val) -> str:
    return re.sub(r"[\s\u3000]+", "", str(val or "").strip())


def filter_student_test_scores(df_all: pd.DataFrame, student_id: str = "", student_name: str = "") -> pd.DataFrame:
    """
    生徒ID（優先）または生徒名（スペース無視）で該当生徒の成績行を抽出する。
    ※スプレッドシート行番号（index + 2）を保持するため reset_index は行わない。
    """
    if df_all is None or df_all.empty or "APIエラー発生" in df_all.columns:
        return pd.DataFrame()

    mask = pd.Series(False, index=df_all.index)
    sid_str = str(student_id or "").strip()
    if sid_str and sid_str not in ("未設定", "NEW", "TRIAL") and "生徒ID" in df_all.columns:
        mask |= df_all["生徒ID"].astype(str).str.strip() == sid_str

    target_norm = _normalize_name(student_name)
    if target_norm and "生徒名" in df_all.columns:
        mask |= df_all["生徒名"].apply(_normalize_name) == target_norm

    return df_all[mask].copy()


def _safe_num(row, col, cast_fn=int, min_v=None, max_v=None):
    v = row.get(col)
    if pd.isna(v) or str(v).strip() in ("", "-", "nan", "None"):
        return None
    try:
        num = cast_fn(float(str(v).strip()))
        if min_v is not None and num < min_v:
            num = min_v
        if max_v is not None and num > max_v:
            num = max_v
        return num
    except Exception:
        return None


def _safe_str(row, col) -> str:
    v = row.get(col)
    if pd.isna(v):
        return ""
    s = str(v).strip()
    return "" if s in ("-", "nan", "None") else s


def _att_idx(val: str) -> int:
    opts = ["", "A", "B", "C"]
    return opts.index(val) if val in opts else 0


def render_test_score_manager(student_id: str, student_name: str, df_student_tests: pd.DataFrame | None = None):
    """
    【統合版】テスト・模試・内申点の新規登録 ＋ 登録済みデータの修正・削除
    """
    if df_student_tests is None:
        df_all = robust_api_call(load_test_scores, fallback_value=pd.DataFrame())
        df_student_tests = filter_student_test_scores(df_all, student_id=student_id, student_name=student_name)

    key_scope = re.sub(r"[^a-zA-Z0-9_]", "_", str(student_id or student_name or "s"))

    # ==========================================================
    # 1. 新規登録エリア
    # ==========================================================
    with st.container(border=True):
        st.markdown(f"#### ✍️ {student_name} さんの成績を新しく登録")

        c1, c2 = st.columns(2)
        test_date = c1.date_input("📅 実施日", datetime.date.today(), key=f"ts_in_date_{key_scope}")
        test_type = c2.selectbox("📝 テスト種別", TEST_TYPE_OPTIONS, key=f"ts_in_type_{key_scope}")

        # ▼ A. 通知表（内申点）の登録
        if test_type == "通知表（内申点）":
            with st.form(f"naishin_input_form_{key_scope}"):
                st.caption("各科目の評定（1〜5）と学習態度（A〜C）を入力してください。")
                n1, n2, n3, n4, n5 = st.columns(5)
                n_eng = n1.number_input("英語 内申", 1, 5, value=None, step=1)
                att_eng = n1.selectbox("英語 態度", ["", "A", "B", "C"], index=0)

                n_math = n2.number_input("数学 内申", 1, 5, value=None, step=1)
                att_math = n2.selectbox("数学 態度", ["", "A", "B", "C"], index=0)

                n_jpn = n3.number_input("国語 内申", 1, 5, value=None, step=1)
                att_jpn = n3.selectbox("国語 態度", ["", "A", "B", "C"], index=0)

                n_sci = n4.number_input("理科 内申", 1, 5, value=None, step=1)
                att_sci = n4.selectbox("理科 態度", ["", "A", "B", "C"], index=0)

                n_soc = n5.number_input("社会 内申", 1, 5, value=None, step=1)
                att_soc = n5.selectbox("社会 態度", ["", "A", "B", "C"], index=0)

                st.divider()
                nb1, nb2, nb3, nb4 = st.columns(4)
                n_pe = nb1.number_input("保体 内申", 1, 5, value=None, step=1)
                att_pe = nb1.selectbox("保体 態度", ["", "A", "B", "C"], index=0)

                n_gika = nb2.number_input("技家 内申", 1, 5, value=None, step=1)
                att_gika = nb2.selectbox("技家 態度", ["", "A", "B", "C"], index=0)

                n_art = nb3.number_input("美術 内申", 1, 5, value=None, step=1)
                att_art = nb3.selectbox("美術 態度", ["", "A", "B", "C"], index=0)

                n_mus = nb4.number_input("音楽 内申", 1, 5, value=None, step=1)
                att_mus = nb4.selectbox("音楽 態度", ["", "A", "B", "C"], index=0)

                memo_naishin = st.text_input(
                    "🗒️ 学期・所見メモ（任意）",
                    placeholder="例：2学期通知表。提出物改善で英語が3→4にアップ"
                )

                submit_naishin = st.form_submit_button("💾 内申点を登録する", type="primary", use_container_width=True)

                if submit_naishin:
                    with st.spinner("☁️ 保存中..."):
                        def _save_naishin():
                            save_test_score(
                                test_date, student_name, test_type,
                                n_eng, n_math, n_jpn, n_sci, n_soc,
                                None, None, None, None, None, None, None,
                                n_pe, n_gika, None, n_mus, n_art, is_naishin=True,
                                att_eng=att_eng, att_math=att_math, att_jpn=att_jpn,
                                att_sci=att_sci, att_soc=att_soc, att_pe=att_pe,
                                att_gika=att_gika, att_art=att_art, att_mus=att_mus,
                                student_id=student_id, memo=memo_naishin,
                            )
                            return True

                        if robust_api_call(_save_naishin, fallback_value=False):
                            load_test_scores.clear()
                            st.success("✅ 内申点を登録しました！")
                            time.sleep(1.2)
                            st.rerun()
                        else:
                            st.error("❌ 通信エラーが発生しました。もう一度お試しください。")

        # ▼ B. 定期テスト・期末テスト・外部模試・その他の登録
        else:
            # 満点設定（フォーム外に置くことで session_state に安定保持され、即時反映される）
            with st.expander("⚙️ 各教科の満点設定（100点以外の模試・副教科用）", expanded=False):
                mc1, mc2, mc3, mc4, mc5 = st.columns(5)
                m_eng = int(mc1.number_input("英 満点", 10, 500, 100, step=10, key=f"m_eng_{key_scope}_{test_type}"))
                m_math = int(mc2.number_input("数 満点", 10, 500, 100, step=10, key=f"m_math_{key_scope}_{test_type}"))
                m_jpn = int(mc3.number_input("国 満点", 10, 500, 100, step=10, key=f"m_jpn_{key_scope}_{test_type}"))
                m_sci = int(mc4.number_input("理 満点", 10, 500, 100, step=10, key=f"m_sci_{key_scope}_{test_type}"))
                m_soc = int(mc5.number_input("社 満点", 10, 500, 100, step=10, key=f"m_soc_{key_scope}_{test_type}"))

                m_pe, m_tech, m_home, m_art, m_mus = 50, 50, 50, 50, 50
                if test_type == "期末テスト":
                    mc6, mc7, mc8, mc9, mc10 = st.columns(5)
                    m_pe = int(mc6.number_input("保 満点", 10, 500, 50, step=10, key=f"m_pe_{key_scope}"))
                    m_tech = int(mc7.number_input("技 満点", 10, 500, 50, step=10, key=f"m_tech_{key_scope}"))
                    m_home = int(mc8.number_input("家 満点", 10, 500, 50, step=10, key=f"m_home_{key_scope}"))
                    m_art = int(mc9.number_input("美 満点", 10, 500, 50, step=10, key=f"m_art_{key_scope}"))
                    m_mus = int(mc10.number_input("音 満点", 10, 500, 50, step=10, key=f"m_mus_{key_scope}"))

            # 外部模試の模試名選択（手入力切替のためフォーム外に配置）
            mock_name_final = ""
            if test_type == "外部模試":
                mk1, mk2 = st.columns([1.2, 1.8])
                mock_sel = mk1.selectbox("🏷️ 模試名", MOCK_NAME_PRESETS, key=f"mk_sel_{key_scope}")
                if mock_sel == "その他（手入力）":
                    mock_name_final = mk2.text_input(
                        "模試名を入力",
                        placeholder="例：第2回 ベネッセ総合学力テスト",
                        key=f"mk_custom_{key_scope}"
                    )
                else:
                    mock_round = mk2.text_input(
                        "実施回・補足（任意）",
                        placeholder="例：10月号 / 第3回",
                        key=f"mk_round_{key_scope}"
                    )
                    mock_name_final = f"{mock_sel} {mock_round}".strip() if mock_round.strip() else mock_sel

            with st.form(f"test_score_input_form_{key_scope}"):
                st.markdown("##### 💯 5教科の点数")
                sc1, sc2, sc3, sc4, sc5 = st.columns(5)
                eng = sc1.number_input(f"英語 (/{m_eng})", 0, m_eng, value=None, step=1)
                math_score = sc2.number_input(f"数学 (/{m_math})", 0, m_math, value=None, step=1)
                jpn = sc3.number_input(f"国語 (/{m_jpn})", 0, m_jpn, value=None, step=1)
                sci = sc4.number_input(f"理科 (/{m_sci})", 0, m_sci, value=None, step=1)
                soc = sc5.number_input(f"社会 (/{m_soc})", 0, m_soc, value=None, step=1)

                dev_eng = dev_math = dev_jpn = dev_sci = dev_soc = None
                dev_3 = dev_5 = None
                target_judge = ""
                result_url = ""

                if test_type == "外部模試":
                    st.divider()
                    st.markdown("##### 📊 偏差値・志望校判定")
                    d1, d2, d3, d4, d5 = st.columns(5)
                    dev_eng = d1.number_input("英語 偏差値", 0.0, 95.0, value=None, step=0.1)
                    dev_math = d2.number_input("数学 偏差値", 0.0, 95.0, value=None, step=0.1)
                    dev_jpn = d3.number_input("国語 偏差値", 0.0, 95.0, value=None, step=0.1)
                    dev_sci = d4.number_input("理科 偏差値", 0.0, 95.0, value=None, step=0.1)
                    dev_soc = d5.number_input("社会 偏差値", 0.0, 95.0, value=None, step=0.1)

                    dc1, dc2, dc3 = st.columns([1, 1, 2])
                    dev_3 = dc1.number_input("公式 3科偏差値（空欄で自動平均）", 0.0, 95.0, value=None, step=0.1)
                    dev_5 = dc2.number_input("公式 5科偏差値（空欄で自動平均）", 0.0, 95.0, value=None, step=0.1)
                    target_judge = dc3.text_input("🎯 志望校判定（任意）", placeholder="例：上野 B判定 / 豊島 A判定")
                    result_url = st.text_input("📂 結果票Drive URL（任意）", placeholder="https://drive.google.com/...")

                pe = tech = home = art = mus = None
                if test_type == "期末テスト":
                    st.divider()
                    st.markdown("##### 🎨 副教科の点数")
                    sc6, sc7, sc8, sc9, sc10 = st.columns(5)
                    pe = sc6.number_input(f"保体 (/{m_pe})", 0, m_pe, value=None, step=1)
                    tech = sc7.number_input(f"技術 (/{m_tech})", 0, m_tech, value=None, step=1)
                    home = sc8.number_input(f"家庭科 (/{m_home})", 0, m_home, value=None, step=1)
                    art = sc9.number_input(f"美術 (/{m_art})", 0, m_art, value=None, step=1)
                    mus = sc10.number_input(f"音楽 (/{m_mus})", 0, m_mus, value=None, step=1)

                memo_val = st.text_input(
                    "🗒️ テスト名・振り返りメモ（任意）",
                    placeholder="例：2学期期末テスト。関数は満点、計算ミスで-8点"
                )

                submit_test = st.form_submit_button("💾 この成績を登録する", type="primary", use_container_width=True)

                if submit_test:
                    with st.spinner("☁️ 保存中..."):
                        def _save_test():
                            save_test_score(
                                test_date, student_name, test_type,
                                eng, math_score, jpn, sci, soc,
                                dev_eng, dev_math, dev_jpn, dev_sci, dev_soc,
                                dev_3, dev_5,
                                pe, tech, home, mus, art, is_naishin=False,
                                student_id=student_id,
                                mock_name=mock_name_final,
                                target_judge=target_judge,
                                result_url=result_url,
                                memo=memo_val,
                            )
                            return True

                        if robust_api_call(_save_test, fallback_value=False):
                            load_test_scores.clear()
                            st.success("✅ 成績を登録しました！")
                            time.sleep(1.2)
                            st.rerun()
                        else:
                            st.error("❌ 通信エラーが発生しました。もう一度お試しください。")

    st.write("")

    # ==========================================================
    # 2. 登録済みデータの修正・削除エリア（同画面に統合）
    # ==========================================================
    with st.container(border=True):
        st.markdown(f"#### 🛠️ 登録済みデータの修正・削除（計 {len(df_student_tests)} 件）")

        if df_student_tests.empty:
            st.caption("まだ登録済みの成績データはありません。")
            return

        df_edit = df_student_tests.copy()
        df_edit["日時_dt"] = pd.to_datetime(df_edit["日時"], format="mixed", errors="coerce")
        df_edit = df_edit.sort_values("日時_dt", ascending=False)

        options = ["選択してください"]
        idx_mapping = {}
        for idx, row in df_edit.iterrows():
            date_disp = row["日時_dt"].strftime("%Y/%m/%d") if pd.notna(row["日時_dt"]) else str(row.get("日時", ""))
            t_type = _safe_str(row, "テスト種別") or "不明"
            m_name = _safe_str(row, "模試名")
            memo_short = _safe_str(row, "メモ")[:18]
            extra = f"【{m_name}】" if m_name else (f"（{memo_short}）" if memo_short else "")
            opt_label = f"{date_disp} ｜ {t_type} {extra} (行:{int(idx) + 2})"
            options.append(opt_label)
            idx_mapping[opt_label] = idx

        selected_opt = st.selectbox(
            "修正・削除するデータを選択",
            options,
            key=f"ts_edit_sel_{key_scope}"
        )

        if selected_opt == "選択してください":
            return

        sel_idx = idx_mapping[selected_opt]
        target_row = df_edit.loc[sel_idx]
        sheet_row_idx = int(sel_idx) + 2

        test_type_e = _safe_str(target_row, "テスト種別") or "定期テスト(中間など)"
        default_date = target_row["日時_dt"].date() if pd.notna(target_row["日時_dt"]) else datetime.date.today()

        ec1, ec2 = st.columns([1.2, 2])
        edit_date = ec1.date_input("📅 実施日を修正", default_date, key=f"ts_ed_date_{sheet_row_idx}")
        ec2.info(f"テスト種別：**{test_type_e}** （※種別を変更したい場合は一度削除して再登録してください）")

        if test_type_e == "通知表（内申点）":
            with st.form(f"naishin_edit_form_{sheet_row_idx}"):
                n1, n2, n3, n4, n5 = st.columns(5)
                n_eng = n1.number_input("英語 内申", 1, 5, value=_safe_num(target_row, "英語 内申", int, 1, 5), step=1)
                att_eng = n1.selectbox("英語 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "英語 態度")))

                n_math = n2.number_input("数学 内申", 1, 5, value=_safe_num(target_row, "数学 内申", int, 1, 5), step=1)
                att_math = n2.selectbox("数学 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "数学 態度")))

                n_jpn = n3.number_input("国語 内申", 1, 5, value=_safe_num(target_row, "国語 内申", int, 1, 5), step=1)
                att_jpn = n3.selectbox("国語 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "国語 態度")))

                n_sci = n4.number_input("理科 内申", 1, 5, value=_safe_num(target_row, "理科 内申", int, 1, 5), step=1)
                att_sci = n4.selectbox("理科 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "理科 態度")))

                n_soc = n5.number_input("社会 内申", 1, 5, value=_safe_num(target_row, "社会 内申", int, 1, 5), step=1)
                att_soc = n5.selectbox("社会 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "社会 態度")))

                st.divider()
                nb1, nb2, nb3, nb4 = st.columns(4)
                n_pe = nb1.number_input("保体 内申", 1, 5, value=_safe_num(target_row, "保体 内申", int, 1, 5), step=1)
                att_pe = nb1.selectbox("保体 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "保体 態度")))

                n_gika = nb2.number_input("技家 内申", 1, 5, value=_safe_num(target_row, "技家 内申", int, 1, 5), step=1)
                att_gika = nb2.selectbox("技家 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "技家 態度")))

                n_art = nb3.number_input("美術 内申", 1, 5, value=_safe_num(target_row, "美術 内申", int, 1, 5), step=1)
                att_art = nb3.selectbox("美術 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "美術 態度")))

                n_mus = nb4.number_input("音楽 内申", 1, 5, value=_safe_num(target_row, "音楽 内申", int, 1, 5), step=1)
                att_mus = nb4.selectbox("音楽 態度", ["", "A", "B", "C"], index=_att_idx(_safe_str(target_row, "音楽 態度")))

                edit_memo = st.text_input("🗒️ 学期・所見メモ", value=_safe_str(target_row, "メモ"))

                if st.form_submit_button("💾 内申点の修正を上書き保存する", type="primary", use_container_width=True):
                    with st.spinner("☁️ 更新中..."):
                        def _upd_n():
                            update_test_score_data(
                                sheet_row_idx, edit_date, student_name, test_type_e,
                                n_eng, n_math, n_jpn, n_sci, n_soc,
                                None, None, None, None, None,
                                n_pe, n_gika, None, n_mus, n_art, is_naishin=True,
                                att_eng=att_eng, att_math=att_math, att_jpn=att_jpn,
                                att_sci=att_sci, att_soc=att_soc, att_pe=att_pe,
                                att_gika=att_gika, att_art=att_art, att_mus=att_mus,
                                student_id=student_id, memo=edit_memo,
                            )
                            return True

                        if robust_api_call(_upd_n, fallback_value=False):
                            load_test_scores.clear()
                            st.success("✅ 内申点の修正を保存しました！")
                            time.sleep(1.2)
                            st.rerun()
                        else:
                            st.error("❌ 通信エラーが発生しました。")
        else:
            with st.form(f"test_edit_form_{sheet_row_idx}"):
                edit_mock_name = ""
                edit_judge = ""
                edit_url = ""
                if test_type_e == "外部模試":
                    mc_a, mc_b = st.columns(2)
                    edit_mock_name = mc_a.text_input("🏷️ 模試名", value=_safe_str(target_row, "模試名"))
                    edit_judge = mc_b.text_input("🎯 志望校判定", value=_safe_str(target_row, "志望校判定"))
                    edit_url = st.text_input("📂 結果票URL", value=_safe_str(target_row, "結果票URL"))

                st.markdown("##### 📊 点数の修正（0〜500点対応）")
                sc1, sc2, sc3, sc4, sc5 = st.columns(5)
                eng = sc1.number_input("英語", 0, 500, value=_safe_num(target_row, "英語", int, 0, 500), step=1)
                math_score = sc2.number_input("数学", 0, 500, value=_safe_num(target_row, "数学", int, 0, 500), step=1)
                jpn = sc3.number_input("国語", 0, 500, value=_safe_num(target_row, "国語", int, 0, 500), step=1)
                sci = sc4.number_input("理科", 0, 500, value=_safe_num(target_row, "理科", int, 0, 500), step=1)
                soc = sc5.number_input("社会", 0, 500, value=_safe_num(target_row, "社会", int, 0, 500), step=1)

                dev_eng = dev_math = dev_jpn = dev_sci = dev_soc = None
                dev_3 = dev_5 = None
                if test_type_e == "外部模試":
                    st.divider()
                    st.markdown("##### 📊 偏差値の修正")
                    d1, d2, d3, d4, d5 = st.columns(5)
                    dev_eng = d1.number_input("英語 偏差値", 0.0, 95.0, value=_safe_num(target_row, "英語 偏差値", float, 0.0, 95.0), step=0.1)
                    dev_math = d2.number_input("数学 偏差値", 0.0, 95.0, value=_safe_num(target_row, "数学 偏差値", float, 0.0, 95.0), step=0.1)
                    dev_jpn = d3.number_input("国語 偏差値", 0.0, 95.0, value=_safe_num(target_row, "国語 偏差値", float, 0.0, 95.0), step=0.1)
                    dev_sci = d4.number_input("理科 偏差値", 0.0, 95.0, value=_safe_num(target_row, "理科 偏差値", float, 0.0, 95.0), step=0.1)
                    dev_soc = d5.number_input("社会 偏差値", 0.0, 95.0, value=_safe_num(target_row, "社会 偏差値", float, 0.0, 95.0), step=0.1)

                    dc1, dc2 = st.columns(2)
                    dev_3 = dc1.number_input("公式 3科偏差値", 0.0, 95.0, value=_safe_num(target_row, "偏差値_3科", float, 0.0, 95.0), step=0.1)
                    dev_5 = dc2.number_input("公式 5科偏差値", 0.0, 95.0, value=_safe_num(target_row, "偏差値_5科", float, 0.0, 95.0), step=0.1)

                pe = tech = home = art = mus = None
                if test_type_e == "期末テスト":
                    st.divider()
                    st.markdown("##### 🎨 副教科の点数修正")
                    sc6, sc7, sc8, sc9, sc10 = st.columns(5)
                    pe = sc6.number_input("保体", 0, 500, value=_safe_num(target_row, "保体", int, 0, 500), step=1)
                    tech = sc7.number_input("技術", 0, 500, value=_safe_num(target_row, "技術", int, 0, 500), step=1)
                    home = sc8.number_input("家庭科", 0, 500, value=_safe_num(target_row, "家庭", int, 0, 500), step=1)
                    art = sc9.number_input("美術", 0, 500, value=_safe_num(target_row, "美術", int, 0, 500), step=1)
                    mus = sc10.number_input("音楽", 0, 500, value=_safe_num(target_row, "音楽", int, 0, 500), step=1)

                edit_memo = st.text_input("🗒️ テスト名・振り返りメモ", value=_safe_str(target_row, "メモ"))

                if st.form_submit_button("💾 修正を上書き保存する", type="primary", use_container_width=True):
                    with st.spinner("☁️ 更新中..."):
                        def _upd_t():
                            update_test_score_data(
                                sheet_row_idx, edit_date, student_name, test_type_e,
                                eng, math_score, jpn, sci, soc,
                                dev_eng, dev_math, dev_jpn, dev_sci, dev_soc,
                                pe, tech, home, mus, art, is_naishin=False,
                                dev_3=dev_3, dev_5=dev_5,
                                student_id=student_id,
                                mock_name=edit_mock_name,
                                target_judge=edit_judge,
                                result_url=edit_url,
                                memo=edit_memo,
                            )
                            return True

                        if robust_api_call(_upd_t, fallback_value=False):
                            load_test_scores.clear()
                            st.success("✅ 成績の修正を保存しました！")
                            time.sleep(1.2)
                            st.rerun()
                        else:
                            st.error("❌ 通信エラーが発生しました。")

        # 削除（誤操作防止ポップオーバー）
        with st.popover("🗑️ この成績データを削除する"):
            st.warning(f"本当に **{selected_opt}** を削除しますか？この操作は取り消せません。")
            if st.button("削除を実行する", key=f"btn_del_ts_{sheet_row_idx}", type="primary", use_container_width=True):
                with st.spinner("削除中..."):
                    if robust_api_call(delete_test_score_data, sheet_row_idx, fallback_value=False):
                        load_test_scores.clear()
                        st.success("🗑️ 成績データを削除しました。")
                        time.sleep(1.2)
                        st.rerun()
                    else:
                        st.error("❌ 削除に失敗しました。")


def render_test_score_input(selected_student: str, student_id: str = "", df_student_tests: pd.DataFrame | None = None):
    """既存の student_details.py からの呼び出しを壊さない互換ラッパー"""
    render_test_score_manager(
        student_id=student_id,
        student_name=selected_student,
        df_student_tests=df_student_tests,
    )