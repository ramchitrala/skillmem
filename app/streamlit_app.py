"""SkillMem-RAG demo app.

Start it from the project folder, so Streamlit finds .streamlit/config.toml:
    streamlit run app/streamlit_app.py
"""
import streamlit as st

from skillmem import chat, config
from skillmem.llm.reply import ModelUnavailable
from skillmem.llm.usage import BudgetExceeded
from skillmem.memory import session_end, session_log
from skillmem.rag.retrieve import IndexMissing
from skillmem.skill import meta, store

BACKENDS = {"Local (qwen2.5:3b)": "local", "Claude (Sonnet 5.5)": "claude"}
USERS = config.load_config()["users"]
# Neutral icons instead of Streamlit's red and orange default avatars.
AVATARS = {"user": ":material/person:", "assistant": ":material/menu_book:"}

LEARNER_FAILED = ("Session ended, but the learner gave no usable answer, "
                  "so nothing was learned from this session.")

st.set_page_config(page_title="SkillMem-RAG", layout="centered")


@st.cache_resource(show_spinner="Ending old sessions...")
def end_old_sessions_once() -> dict:
    # Streamlit runs this once per app start, not once per browser tab: a new
    # tab must not end the session that another tab still uses.
    return {"done": session_end.end_old_sessions(USERS)}


def show_old_sessions(done) -> None:
    if done.ended:
        noun = "session" if done.ended == 1 else "sessions"
        st.success(f"Ended {done.ended} old {noun}. New learned rules: {done.learned}.")
    if done.learner_failed:
        st.warning(f"The learner gave no usable answer for {done.learner_failed} of them, "
                   "so nothing was learned there.")
    if done.damaged:
        st.warning("These session files are damaged and were skipped: " + ", ".join(done.damaged))
    if done.error:
        st.warning(f"Some old sessions are still open. {done.error}")


def start_session(user_id: str) -> None:
    st.session_state.user_id = user_id
    st.session_state.session_id = session_log.new_session_id(user_id)
    st.session_state.history = []       # what the model sees
    st.session_state.messages = []      # what the chat shows, with sources
    st.session_state.last_result = None


def show_message(item: dict) -> None:
    with st.chat_message(item["role"], avatar=AVATARS[item["role"]]):
        st.markdown(item["text"])
        if item.get("sources"):
            with st.expander("Sources"):
                for number, title, url in item["sources"]:
                    st.markdown(f"[{number}] [{title}]({url})")


def show_developer_panel(state) -> None:
    with st.expander("Developer panel (read-only)", expanded=True):
        st.caption("Style file")
        path = store.skill_path(state.user_id)
        st.code(path.read_text(encoding="utf-8") if path.exists() else "(no style file yet)",
                language="markdown")
        st.caption("Changelog, last 20 lines")
        log_path = store.user_dir(state.user_id) / "changelog.md"
        lines = log_path.read_text(encoding="utf-8").splitlines()[-20:] if log_path.exists() else []
        st.code("\n".join(lines) or "(no changes yet)", language=None)
        st.caption("Pending rules")
        pending = meta.load_pending(state.user_id)
        st.code("\n".join(f"{p['id']}: {p['text']}  (sessions: {', '.join(p['sessions'])})"
                          for p in pending) or "(none)", language=None)
        last = state.last_result
        uncited = [c for c in last.retrieved if c not in last.cited] if last is not None else []
        if uncited:
            st.caption("Retrieved but not cited in the last answer")
            for chunk in uncited:
                st.markdown(f"- {chunk.title} (score {chunk.score:.2f})")


old_sessions = end_old_sessions_once()   # before the first session of this start gets its number
if "user_id" not in st.session_state:
    start_session(USERS[0])
state = st.session_state
# A session with turns on disk must be ended before the user can change.
in_session = bool(session_log.read_turns(state.user_id, state.session_id))

with st.sidebar:
    chosen = st.selectbox("User", USERS, index=USERS.index(state.user_id), disabled=in_session)
    if in_session:
        st.caption("End the session to switch user.")
    elif chosen != state.user_id:
        start_session(chosen)
    backend = BACKENDS[st.radio("Answer model", list(BACKENDS))]
    end_clicked = st.button("End session", disabled=not in_session)
    developer = st.toggle("Developer panel", value=False)

st.title("SkillMem-RAG")
st.caption(f"{state.user_id}, session {state.session_id}")
if "done" in old_sessions:
    # Every tab gets the same dict, so taking the result out shows it only once.
    show_old_sessions(old_sessions.pop("done"))

if end_clicked:
    with st.spinner("Learning from this session..."):
        try:
            result = session_end.end_session(state.user_id, state.session_id)
        except (ModelUnavailable, BudgetExceeded) as error:
            st.error(str(error))   # the session stays open, so the user can try again
        else:
            learned = sum(1 for e in result.applied if e["op"] == "ADD")
            if result.learner_failed:
                state.flash_warning = LEARNER_FAILED
            else:
                state.flash = (f"Session ended. New learned rules: {learned}. "
                               f"Pending rules: {len(result.pending)}. Rejected edits: {len(result.rejected)}.")
            start_session(state.user_id)
            st.rerun()
if "flash" in state:
    st.success(state.pop("flash"))
if "flash_warning" in state:
    st.warning(state.pop("flash_warning"))

if developer:
    show_developer_panel(state)

if not state.messages:
    st.caption('Ask a question about Wix. To change how answers are written, say "remember: ...".')
for item in state.messages:
    show_message(item)

if prompt := st.chat_input("Ask a question about Wix"):
    show_message({"role": "user", "text": prompt})   # show it at once, before the slow answer
    with st.chat_message("assistant", avatar=AVATARS["assistant"]):
        with st.spinner("Writing the answer..."):
            try:
                result = chat.answer_turn(state.user_id, state.session_id, prompt, state.history, backend)
            except (ModelUnavailable, BudgetExceeded, IndexMissing) as error:
                st.error(str(error))
            else:
                state.history += [{"role": "user", "content": prompt},
                                  {"role": "assistant", "content": result.reply}]
                sources = [(result.retrieved.index(c) + 1, c.title, c.url) for c in result.cited]
                state.messages += [{"role": "user", "text": prompt},
                                   {"role": "assistant", "text": result.reply, "sources": sources}]
                state.last_result = result
                st.rerun()   # redraw from the saved state, so the sidebar locks the user picker
