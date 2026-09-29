"""Meeting memory demo: ask how a decision was reached across a project's meetings.

Run with:  ./run.sh memory
"""

import tempfile
from pathlib import Path

import streamlit as st

import meeting_memory as mm

st.set_page_config(page_title="Meeting memory (demo)", layout="wide")


def mmss(seconds):
    return f"{int(seconds // 60):02d}:{int(seconds % 60):02d}"


# Sidebar: projects

st.sidebar.title("Meeting memory")
st.sidebar.caption("Demo. Runs entirely on this machine. Audio is deleted once transcribed.")

projects = mm.list_projects()
if st.sidebar.button("Load AMI example project", width="stretch",
                     help="Four design meetings from the AMI corpus, transcribed by this system"):
    try:
        st.session_state.project = mm.import_ami_example()
        st.rerun()
    except FileNotFoundError as e:
        st.sidebar.error(str(e))

new_name = st.sidebar.text_input("New project name")
if st.sidebar.button("Create project", disabled=not new_name.strip(), width="stretch"):
    st.session_state.project = mm.create_project(new_name)
    st.rerun()

if not projects:
    st.info("Create a project or load the AMI example from the sidebar to begin.")
    st.stop()

default = projects.index(st.session_state.get("project")) if st.session_state.get("project") in projects else 0
project = st.sidebar.selectbox("Project", projects, index=default)
meetings = mm.list_meetings(project)
st.sidebar.markdown(f"**{len(meetings)} meeting(s)**")
for m in meetings:
    st.sidebar.caption(f"{m['date']}  ·  {m['title']}")

ask_tab, meetings_tab, add_tab = st.tabs(["Ask", "Meetings", "Add a meeting"])

# Ask

with ask_tab:
    st.subheader("How was it decided?")
    question = st.text_input("Ask about any decision in this project",
                             placeholder="e.g. How did we end up with a kinetic battery?")
    if st.button("Ask", type="primary", disabled=not question.strip() or not meetings):
        with st.spinner("Checking whether the meetings discuss this, then reading them in date order..."):
            st.session_state.answer = mm.ask(project, question)

    answer = st.session_state.get("answer")
    if answer:
        if not answer.found:
            st.info(f"**Not discussed** in the {len(answer.meetings_searched)} meeting(s) searched "
                    f"({answer.seconds}s). Nothing in them is about this topic, so no answer was "
                    f"generated.")
            st.caption("Searched: " + "; ".join(answer.meetings_searched)
                       + f"  ·  best relevance {answer.gate_score} (needs {mm.GATE})")
        else:
            st.warning("**Unreviewed AI trace.** Each step shows the transcript lines it rests on; "
                       "check them before relying on it. Speakers and 'agreed' come from the "
                       "transcript, not from the AI.")
            st.caption(f"{len(answer.events)} step(s) in {answer.seconds}s")
            for e in answer.events:
                with st.container(border=True):
                    badge = ":green[agreed]" if e["status"] == "agreed" else ":gray[stated]"
                    st.markdown(f"**{e['date']}  ·  {e['meeting']}  ·  {mmss(e['time'])}**  ·  "
                                f"{', '.join(e['speakers'])}  ·  {badge}")
                    st.write(e["statement"])
                    st.markdown(f"> {e['quote']}")
                    with st.expander("Transcript lines"):
                        for line in e["lines"]:
                            st.text(line)

# Meetings

with meetings_tab:
    if not meetings:
        st.info("No meetings yet. Add one in the next tab.")
    else:
        titles = {f"{m['date']}  ·  {m['title']}": m for m in meetings}
        chosen = titles[st.selectbox("Meeting", list(titles))]
        st.caption(f"Source: {chosen['source']}  ·  {len(chosen['segments'])} transcript lines")

        st.markdown("#### Draft decisions")
        drafts = chosen.get("draft_decisions")
        if drafts is None:
            if st.button("Draft decisions for this meeting (AI, about a minute)"):
                with st.spinner("Reading the meeting..."):
                    mm.draft_decisions(project, chosen["id"])
                st.rerun()
        else:
            st.caption("AI draft. Approve only what the meeting actually settled.")
            changed = False
            for k, d in enumerate(drafts):
                ok = st.checkbox(f"{d.get('time', '')}  {d['statement']}",
                                 value=d["status"] == "approved", key=f"{chosen['id']}-{k}")
                status = "approved" if ok else "unreviewed"
                if status != d["status"]:
                    d["status"], changed = status, True
            if changed:
                mm.update_meeting(project, chosen["id"], draft_decisions=drafts)

        st.markdown("#### Transcript")
        st.dataframe([{"time": mmss(s["start"]), "speaker": s["speaker"], "text": s["text"]}
                      for s in chosen["segments"]], width="stretch", hide_index=True, height=420)

# Add a meeting

with add_tab:
    st.subheader("Add a meeting")
    title = st.text_input("Title", placeholder="Design review, battery options")
    date = st.date_input("Date")
    files = st.file_uploader("Recording: one file for the whole room, or one file per person",
                             type=["wav", "mp3", "m4a", "ogg", "flac", "mp4", "mkv", "webm"],
                             accept_multiple_files=True)
    names = []
    if files and len(files) > 1:
        st.caption("One file per person: name each speaker. Speech picked up by the wrong "
                   "microphone is removed.")
        for f in files:
            names.append(st.text_input(f"Speaker for {f.name}", value=Path(f.name).stem, key=f"spk-{f.name}"))
    elif files:
        names = ["Room"]
    if st.button("Transcribe and add", type="primary", disabled=not (files and title.strip())):
        with tempfile.TemporaryDirectory(prefix="upload_") as tmp:
            paths = []
            for f, name in zip(files, names):
                p = Path(tmp) / f.name
                p.write_bytes(f.getbuffer())
                paths.append((name, p))
            bar = st.progress(0.0, text="Transcribing...")
            segments = mm.transcribe_meeting(
                paths, on_progress=lambda k, n, spk: bar.progress(k / n, text=f"Transcribing {spk}..."))
            bar.progress(1.0, text="Done")
        mm.save_meeting(project, title.strip(), date.isoformat(), segments, "uploaded recording")
        st.success(f"Added '{title}' with {len(segments)} transcript lines. The audio has been deleted.")
