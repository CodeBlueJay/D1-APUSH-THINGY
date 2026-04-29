import streamlit as st
import pandas as pd
import sqlite3
import json
import time
from pathlib import Path

st.set_page_config(page_title="Study App", page_icon="📚", layout="centered")

# ── CSS ───────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@700&family=Source+Code+Pro:wght@400;600&display=swap');

html, body, [class*="css"] { font-family: 'Source Code Pro', monospace; }
h1, h2, h3 { font-family: 'Playfair Display', serif !important; }
.stApp { background-color: #0f0f0f; color: #e8e0d0; }
section[data-testid="stSidebar"] { background-color: #1a1a1a; }

.stButton > button {
    background-color: #c9a84c;
    color: #0f0f0f;
    font-family: 'Source Code Pro', monospace;
    font-weight: 600;
    border: none;
    border-radius: 2px;
    padding: 0.5rem 1.5rem;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    transition: all 0.2s;
}
.stButton > button:hover { background-color: #e8c96a; color: #0f0f0f; }

.score-badge {
    display: inline-block;
    padding: 0.3rem 1rem;
    border-radius: 2px;
    font-family: 'Source Code Pro', monospace;
    font-weight: 600;
    font-size: 1.1rem;
    letter-spacing: 0.1em;
}
.score-pass { background: #1a3a1a; color: #4caf50; border: 1px solid #4caf50; }
.score-fail { background: #3a1a1a; color: #ef5350; border: 1px solid #ef5350; }
.score-time { background: #1a2a3a; color: #64b5f6; border: 1px solid #64b5f6; }

hr { border-color: #333 !important; }

.stTextInput > label, .stNumberInput > label, .stSelectbox > label, .stToggle > label {
    color: #a09080 !important;
    font-size: 0.8rem !important;
    letter-spacing: 0.1em !important;
    text-transform: uppercase !important;
}
.stMarkdown h1 { color: #c9a84c; border-bottom: 1px solid #333; padding-bottom: 0.5rem; }
.stMarkdown h3 { color: #a09080; }

.set-card {
    background: #1a1a1a;
    border: 1px solid #2a2a2a;
    border-left: 4px solid #c9a84c;
    border-radius: 2px;
    padding: 0.8rem 1.2rem;
    margin-bottom: 0.2rem;
    font-family: 'Source Code Pro', monospace;
}
.set-title { font-size: 1rem; font-weight: 600; color: #e8e0d0; }
.set-meta  { font-size: 0.75rem; color: #605040; margin-top: 0.2rem; }

/* Timer display */
.timer-box {
    font-family: 'Source Code Pro', monospace;
    font-size: 2rem;
    font-weight: 600;
    text-align: center;
    padding: 0.4rem 1.2rem;
    border-radius: 4px;
    letter-spacing: 0.15em;
    display: inline-block;
}
.timer-ok      { color: #4caf50; background: #1a3a1a; border: 1px solid #4caf50; }
.timer-warn    { color: #ffb300; background: #2a2000; border: 1px solid #ffb300; }
.timer-danger  { color: #ef5350; background: #3a1a1a; border: 1px solid #ef5350; }
.timer-expired { color: #888;    background: #1a1a1a; border: 1px solid #444; }

/* Settings panel */
.settings-panel {
    background: #1a1a1a;
    border: 1px solid #2a2a2a;
    border-radius: 4px;
    padding: 1.2rem 1.5rem;
    margin-bottom: 1rem;
}
.settings-title {
    font-family: 'Playfair Display', serif;
    font-size: 1.1rem;
    color: #c9a84c;
    margin-bottom: 0.8rem;
}
</style>
""", unsafe_allow_html=True)

# ── DATABASE ──────────────────────────────────────────────────────────────────
DB_PATH = Path("data.db")

def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS study_sets (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                name    TEXT NOT NULL,
                items   TEXT NOT NULL,
                created TEXT DEFAULT (datetime('now'))
            )
        """)
        conn.commit()

init_db()

def load_sets():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, name, items, created FROM study_sets ORDER BY id DESC"
        ).fetchall()
    return [{"id": r["id"], "name": r["name"],
             "items": json.loads(r["items"]), "created": r["created"]} for r in rows]

def save_set(name, items):
    with get_conn() as conn:
        conn.execute("INSERT INTO study_sets (name, items) VALUES (?, ?)",
                     (name, json.dumps(items)))
        conn.commit()

def update_set(set_id, name, items):
    with get_conn() as conn:
        conn.execute("UPDATE study_sets SET name=?, items=? WHERE id=?",
                     (name, json.dumps(items), set_id))
        conn.commit()

def delete_set(set_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM study_sets WHERE id=?", (set_id,))
        conn.commit()

# ── SESSION STATE ─────────────────────────────────────────────────────────────
defaults = {
    "mode": "home",          # home | new_set | edit_set | quiz | done
    "current_set_id": None,
    "current_set_name": "",
    "answer_key": [],
    "results": None,
    "num_rows": 5,
    "confirm_delete": None,
    # Settings (persisted across quizzes)
    "setting_answer_mode": "Fill in Years",   # "Fill in Years" | "Fill in Event" | "Fill in Both"
    "setting_timed": False,
    "setting_minutes": 5,
    # Timer state
    "quiz_start_time": None,
    "quiz_time_limit": None,   # seconds, None = no limit
    "time_expired": False,
    "elapsed_seconds": 0,      # recorded at submit
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

def go(mode, **kwargs):
    st.session_state.mode = mode
    st.session_state.results = None
    st.session_state.quiz_start_time = None
    st.session_state.time_expired = False
    for k, v in kwargs.items():
        st.session_state[k] = v
    st.rerun()

def parse_editor(df):
    items = []
    for _, row in df.iterrows():
        event = str(row["Event"]).strip()
        years = str(row["Years"]).strip()
        if years in ("", "nan", "None"):
            years = ""
        if event and event not in ("nan", "None"):
            items.append({"event": event, "years": years})
    return items

def fmt_time(seconds):
    seconds = max(0, int(seconds))
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"

def timer_class(remaining, total):
    if remaining <= 0:
        return "timer-expired"
    pct = remaining / total
    if pct > 0.4:
        return "timer-ok"
    if pct > 0.15:
        return "timer-warn"
    return "timer-danger"

# ── SETTINGS SIDEBAR ──────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Settings")
    st.divider()

    st.session_state.setting_answer_mode = st.selectbox(
        "Answer mode",
        options=["Fill in Years", "Fill in Event", "Fill in Both"],
        index=["Fill in Years", "Fill in Event", "Fill in Both"].index(
            st.session_state.setting_answer_mode
        ),
        help="Which column do you have to recall from memory?"
    )

    if st.session_state.setting_timed:
        st.session_state.setting_minutes = st.number_input(
            "Time limit (minutes)",
            min_value=1, max_value=120,
            value=st.session_state.setting_minutes,
            step=1
        )

    st.divider()
    mode_descriptions = {
        "Fill in Years": "You see the **Event**, you type the **Years**.",
        "Fill in Event": "You see the **Years**, you type the **Event**.",
        "Fill in Both":  "Both columns are blank — recall everything.",
    }
    st.markdown(
        f"<div style='font-size:0.8rem;color:#a09080;line-height:1.6'>"
        f"{mode_descriptions[st.session_state.setting_answer_mode]}</div>",
        unsafe_allow_html=True
    )

# ── HELPER: build quiz columns based on mode ──────────────────────────────────
def build_quiz_df(answer_key, results=None):
    mode = st.session_state.setting_answer_mode
    rows = []
    for r in answer_key:
        prev = next((x for x in (results or []) if x["event"] == r["event"]), {})
        if mode == "Fill in Years":
            rows.append({
                "Event":      r["event"],
                "Your Years": prev.get("student_years", ""),
            })
        elif mode == "Fill in Event":
            rows.append({
                "Years":      r["years"],
                "Your Event": prev.get("student_event", ""),
            })
        else:  # Both
            rows.append({
                "Your Event": prev.get("student_event", ""),
                "Your Years": prev.get("student_years", ""),
            })
    return pd.DataFrame(rows)

def build_column_config(mode):
    if mode == "Fill in Years":
        return {
            "Event":      st.column_config.TextColumn("Event",      disabled=True, width="large"),
            "Your Years": st.column_config.TextColumn("Your Years", width="medium"),
        }
    elif mode == "Fill in Event":
        return {
            "Years":      st.column_config.TextColumn("Years",      disabled=True, width="medium"),
            "Your Event": st.column_config.TextColumn("Your Event", width="large"),
        }
    else:
        return {
            "Your Event": st.column_config.TextColumn("Your Event", width="large"),
            "Your Years": st.column_config.TextColumn("Your Years", width="medium"),
        }

def parse_quiz_submission(answer_key, edited_df, mode):
    new_results = []
    for i, key_row in enumerate(answer_key):
        student_event = key_row["event"]   # default = correct (not being tested)
        student_years = key_row["years"]   # default = correct

        if i < len(edited_df):
            row = edited_df.iloc[i]
            if mode in ("Fill in Years", "Fill in Both"):
                val = str(row.get("Your Years", "")).strip()
                student_years = "" if val in ("", "nan", "None") else val
            if mode in ("Fill in Event", "Fill in Both"):
                val = str(row.get("Your Event", "")).strip()
                student_event = "" if val in ("", "nan", "None") else val

        new_results.append({
            "event":         key_row["event"],
            "correct_years": key_row["years"],
            "correct_event": key_row["event"],
            "student_years": student_years,
            "student_event": student_event,
        })
    return new_results

def score_results(results, mode):
    """Returns (correct_count, total_checked)."""
    total, correct = 0, 0
    for r in results:
        if mode in ("Fill in Years", "Fill in Both") and r["correct_years"] != "":
            total += 1
            if r["student_years"].strip().lower() == r["correct_years"].strip().lower():
                correct += 1
        if mode in ("Fill in Event", "Fill in Both"):
            total += 1
            if r["student_event"].strip().lower() == r["correct_event"].strip().lower():
                correct += 1
    return correct, total

# ══════════════════════════════════════════════════════════════════════════════
# HOME
# ══════════════════════════════════════════════════════════════════════════════
if st.session_state.mode == "home":
    st.markdown("# 📚 D1 APUSH Thingy")
    st.divider()
    sets = load_sets()
    if not sets:
        st.markdown(
            '<div style="color:#605040;font-family:\'Source Code Pro\',monospace;'
            'padding:2rem 0;text-align:center;">'
            'No sets yet — create your first one above.</div>',
            unsafe_allow_html=True
        )
    else:
        for s in sets:
            n = len(s["items"])
            col_info, col_study, col_edit, col_del = st.columns([5, 1.3, 1.1, 1.1])

            with col_info:
                st.markdown(
                    f'<div class="set-card">'
                    f'<div class="set-title">{s["name"]}</div>'
                    f'<div class="set-meta">{n} item{"s" if n != 1 else ""}'
                    f' &nbsp;·&nbsp; {s["created"][:10]}</div>'
                    f'</div>',
                    unsafe_allow_html=True
                )
            with col_study:
                if st.button("▶ Study", key=f"study_{s['id']}"):
                    go("quiz", current_set_id=s["id"],
                       current_set_name=s["name"], answer_key=s["items"])
            with col_edit:
                if st.button("✏ Edit", key=f"edit_{s['id']}"):
                    go("edit_set", current_set_id=s["id"],
                       current_set_name=s["name"], answer_key=s["items"],
                       num_rows=max(len(s["items"]), 5))
            with col_del:
                if st.session_state.confirm_delete == s["id"]:
                    if st.button("Sure?", key=f"confirm_{s['id']}"):
                        delete_set(s["id"])
                        st.session_state.confirm_delete = None
                        st.rerun()
                else:
                    if st.button("🗑", key=f"del_{s['id']}"):
                        st.session_state.confirm_delete = s["id"]
                        st.rerun()

# ══════════════════════════════════════════════════════════════════════════════
# NEW SET / EDIT SET
# ══════════════════════════════════════════════════════════════════════════════
elif st.session_state.mode in ("new_set", "edit_set"):
    is_edit = st.session_state.mode == "edit_set"
    st.markdown("# 📚 D1 APUSH Thingy")
    st.markdown(f"### {'Edit' if is_edit else 'New'} Study Set")

    if st.button("← Back to Sets"):
        go("home")

    st.divider()

    set_name = st.text_input(
        "Set name",
        value=st.session_state.current_set_name,
        placeholder="e.g. World War II Timeline"
    )

    col1, _ = st.columns([1, 4])
    with col1:
        num_rows = st.number_input(
            "Number of rows",
            min_value=1, max_value=100,
            value=int(st.session_state.num_rows),
            step=1
        )
        st.session_state.num_rows = num_rows

    existing = st.session_state.answer_key
    rows = []
    for i in range(num_rows):
        if i < len(existing):
            rows.append({"Event": existing[i]["event"], "Years": existing[i]["years"]})
        else:
            rows.append({"Event": "", "Years": ""})

    edited_df = st.data_editor(
        pd.DataFrame(rows),
        num_rows="fixed",
        use_container_width=True,
        column_config={
            "Event": st.column_config.TextColumn("Event", width="large"),
            "Years": st.column_config.TextColumn("Years (optional)", width="medium"),
        },
        hide_index=False,
        key=f"set_editor_{st.session_state.current_set_id}_{num_rows}"
    )

    st.divider()
    col_save, col_quiz, _ = st.columns([1.5, 1.5, 3])

    with col_save:
        if st.button("💾 Save" + (" Changes" if is_edit else " Set")):
            name = set_name.strip()
            if not name:
                st.warning("Give this set a name.")
            else:
                items = parse_editor(edited_df)
                if not items:
                    st.warning("Add at least one event.")
                else:
                    if is_edit:
                        update_set(st.session_state.current_set_id, name, items)
                        st.success("✅ Set updated!")
                    else:
                        save_set(name, items)
                        st.success("✅ Set saved!")
                    st.session_state.current_set_name = name
                    st.session_state.answer_key = items
                    st.rerun()

    with col_quiz:
        if st.button("▶ Start Quiz"):
            name = set_name.strip()
            if not name:
                st.warning("Name your set first.")
            else:
                items = parse_editor(edited_df)
                if not items:
                    st.warning("Add at least one event.")
                else:
                    if is_edit:
                        update_set(st.session_state.current_set_id, name, items)
                    else:
                        save_set(name, items)
                    go("quiz", current_set_name=name, answer_key=items)

# ══════════════════════════════════════════════════════════════════════════════
# QUIZ
# ══════════════════════════════════════════════════════════════════════════════
elif st.session_state.mode == "quiz":
    answer_key = st.session_state.answer_key
    results    = st.session_state.results
    mode       = st.session_state.setting_answer_mode
    timed      = st.session_state.setting_timed

    # Start timer on first load of a fresh quiz
    if timed and st.session_state.quiz_start_time is None and results is None:
        st.session_state.quiz_start_time  = time.time()
        st.session_state.quiz_time_limit  = st.session_state.setting_minutes * 60
        st.session_state.time_expired     = False

    st.markdown("# 📚 D1 APUSH Thingy")
    st.markdown(f"### 📖 {st.session_state.current_set_name}")

    col_back, col_edit2, _ = st.columns([1.3, 1.3, 4])
    with col_back:
        if st.button("← Sets"):
            go("home")
    with col_edit2:
        if st.button("✏ Edit Set"):
            go("edit_set",
               current_set_id=st.session_state.current_set_id,
               current_set_name=st.session_state.current_set_name,
               answer_key=answer_key,
               num_rows=max(len(answer_key), 5))

    # ── Timer display ────────────────────────────────────────────────────────
    timer_placeholder = st.empty()

    if timed and st.session_state.quiz_start_time:
        elapsed   = time.time() - st.session_state.quiz_start_time
        limit     = st.session_state.quiz_time_limit
        remaining = limit - elapsed

        if remaining <= 0 and not st.session_state.time_expired:
            st.session_state.time_expired    = True
            st.session_state.elapsed_seconds = int(limit)

        cls = timer_class(remaining, limit)
        label = "TIME'S UP" if remaining <= 0 else fmt_time(remaining)
        timer_placeholder.markdown(
            f'<div style="text-align:center;margin-bottom:0.5rem;">'
            f'<span class="timer-box {cls}">{label}</span></div>',
            unsafe_allow_html=True
        )
    elif timed and st.session_state.time_expired:
        timer_placeholder.markdown(
            '<div style="text-align:center;margin-bottom:0.5rem;">'
            '<span class="timer-box timer-expired">TIME\'S UP</span></div>',
            unsafe_allow_html=True
        )

    st.divider()

    # ── Mode badge ───────────────────────────────────────────────────────────
    mode_color = {"Fill in Years": "#c9a84c", "Fill in Event": "#64b5f6", "Fill in Both": "#ce93d8"}
    st.markdown(
        f'<div style="font-size:0.75rem;font-family:\'Source Code Pro\',monospace;'
        f'color:{mode_color.get(mode,"#aaa")};letter-spacing:0.1em;margin-bottom:0.5rem;">'
        f'MODE: {mode.upper()}</div>',
        unsafe_allow_html=True
    )

    # ── Results display ──────────────────────────────────────────────────────
    if results:
        st.markdown("#### Results")
        for r in results:
            # Determine per-field correctness
            years_tested  = mode in ("Fill in Years",  "Fill in Both") and r["correct_years"] != ""
            event_tested  = mode in ("Fill in Event",  "Fill in Both")

            years_correct = (not years_tested) or (
                r["student_years"].strip().lower() == r["correct_years"].strip().lower()
            )
            event_correct = (not event_tested) or (
                r["student_event"].strip().lower() == r["correct_event"].strip().lower()
            )
            row_correct   = years_correct and event_correct

            color  = "#1a3a1a" if row_correct else "#3a1a1a"
            border = "#4caf50" if row_correct else "#ef5350"
            icon   = "✅" if row_correct else "❌"

            # Build detail HTML
            parts = []
            if event_tested:
                ec = "#4caf50" if event_correct else "#ef5350"
                if event_correct:
                    parts.append(f"<span style='color:{ec}'><strong>{r['correct_event']}</strong></span>")
                else:
                    parts.append(
                        f"<span style='color:{ec}'>"
                        f"<s style='color:#888'>{r['student_event']}</s>"
                        f" → <strong>{r['correct_event']}</strong></span>"
                    )
            else:
                parts.append(f"<span style='color:#e8e0d0'><strong>{r['event']}</strong></span>")

            if years_tested:
                yc = "#4caf50" if years_correct else "#ef5350"
                if years_correct:
                    parts.append(f"<span style='color:{yc}'><strong>{r['correct_years']}</strong></span>")
                else:
                    parts.append(
                        f"<span style='color:{yc}'>"
                        f"<s style='color:#888'>{r['student_years']}</s>"
                        f" → <strong>{r['correct_years']}</strong></span>"
                    )
            elif r["correct_years"]:
                parts.append(f"<span style='color:#605040'>{r['correct_years']}</span>")

            detail = " &nbsp;—&nbsp; ".join(parts)

            st.markdown(
                f'<div style="background:{color};border-left:4px solid {border};'
                f'padding:0.5rem 1rem;margin-bottom:0.4rem;border-radius:2px;'
                f'font-family:\'Source Code Pro\',monospace;">'
                f'{icon}&nbsp;{detail}</div>',
                unsafe_allow_html=True
            )

        correct_count, total = score_results(results, mode)
        pct = int(correct_count / total * 100) if total > 0 else 100

        # Elapsed time badge
        if timed and st.session_state.elapsed_seconds:
            elapsed_str = fmt_time(st.session_state.elapsed_seconds)
            st.markdown(
                f'<span class="score-badge score-time" style="margin-right:0.5rem;">⏱ {elapsed_str}</span>',
                unsafe_allow_html=True
            )

        if pct == 100:
            st.markdown(
                '<span class="score-badge score-pass">🎉 100% — Perfect!</span>',
                unsafe_allow_html=True
            )
            st.session_state.mode = "done"
            st.rerun()
        else:
            st.markdown(
                f'<span class="score-badge score-fail">'
                f'Score: {correct_count}/{total} ({pct}%)</span>',
                unsafe_allow_html=True
            )

        st.divider()
        st.markdown("### Try Again — Fix the Red Ones")

    # ── Editable quiz table ──────────────────────────────────────────────────
    quiz_df      = build_quiz_df(answer_key, results)
    col_cfg      = build_column_config(mode)
    attempt_key  = f"quiz_editor_{len(results) if results else 0}_{mode}"

    # Disable all inputs if time expired
    if st.session_state.time_expired and not results:
        st.error("⏰ Time's up! Your answers have been submitted automatically.")
        # Force empty submission
        new_results = parse_quiz_submission(answer_key, quiz_df, mode)
        st.session_state.results = new_results
        st.rerun()

    edited_quiz = st.data_editor(
        quiz_df,
        num_rows="fixed",
        use_container_width=True,
        column_config=col_cfg,
        hide_index=False,
        key=attempt_key
    )

    st.divider()
    col_submit, col_restart = st.columns([1, 1])
    with col_submit:
        if st.button("✔ Submit"):
            if timed and st.session_state.quiz_start_time:
                st.session_state.elapsed_seconds = int(
                    time.time() - st.session_state.quiz_start_time
                )
            new_results = parse_quiz_submission(answer_key, edited_quiz, mode)
            st.session_state.results = new_results
            st.rerun()

    # Auto-refresh every second when timer is running
    if timed and st.session_state.quiz_start_time and not st.session_state.time_expired:
        elapsed = time.time() - st.session_state.quiz_start_time
        remaining = st.session_state.quiz_time_limit - elapsed
        if remaining > 0:
            time.sleep(1)
            st.rerun()

# ══════════════════════════════════════════════════════════════════════════════
# DONE
# ══════════════════════════════════════════════════════════════════════════════
elif st.session_state.mode == "done":
    mode = st.session_state.setting_answer_mode

    st.markdown("# 📚 D1 APUSH Thingy")
    st.markdown(f"### 🏆 {st.session_state.current_set_name}")

    # Time badge
    if st.session_state.setting_timed and st.session_state.elapsed_seconds:
        elapsed_str = fmt_time(st.session_state.elapsed_seconds)
        st.markdown(
            f'<span class="score-badge score-time" style="margin-right:0.5rem;">⏱ {elapsed_str}</span>',
            unsafe_allow_html=True
        )

    st.markdown(
        '<span class="score-badge score-pass" style="font-size:1.3rem;padding:0.6rem 2rem;">'
        '100% — You nailed it! 🎉</span>',
        unsafe_allow_html=True
    )
    st.divider()

    st.markdown("#### Full Answer Key")
    for r in st.session_state.answer_key:
        years_str = f" — {r['years']}" if r["years"] else ""
        st.markdown(f"✅ **{r['event']}**{years_str}")

    st.divider()
    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("🔄 Study Again"):
            st.session_state.results         = None
            st.session_state.quiz_start_time = None
            st.session_state.time_expired    = False
            st.session_state.elapsed_seconds = 0
            st.session_state.mode            = "quiz"
            st.rerun()
    with col2:
        if st.button("✏ Edit Set"):
            go("edit_set",
               current_set_id=st.session_state.current_set_id,
               current_set_name=st.session_state.current_set_name,
               answer_key=st.session_state.answer_key,
               num_rows=max(len(st.session_state.answer_key), 5))
    with col3:
        if st.button("← All Sets"):
            go("home")