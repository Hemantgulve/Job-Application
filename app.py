"""Data Analyst Job Application Assistant  -  run with:  streamlit run app.py

Human-in-the-loop by design: this app never submits anything to a job board.
"""
from __future__ import annotations

import streamlit as st

import config
import llm
import matcher
import resume_parser
import resume_store
import tracker

st.set_page_config(page_title="DA Application Assistant", page_icon="📊", layout="wide")


# --------------------------------------------------------------------------- #
# Session state
# --------------------------------------------------------------------------- #
def init_state() -> None:
    saved_text, meta = resume_store.load_resume()
    defaults = {
        "resume_editor": saved_text,            # live text-area content
        "resume_source": meta.get("source", ""),
        "last_upload_sig": None,
        "upload_error": None,
        "upload_notice": None,
        "fit": None, "fit_sig": None, "draft_mode": None, "draft_warnings": [],
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


init_state()
if st.session_state.pop("flash", None):
    st.toast(st.session_state.pop("flash_msg", "Done"), icon="✅")


def chips(items: list[str]) -> str:
    return "  ".join(f"`{i}`" for i in items) if items else "_none_"


# --------------------------------------------------------------------------- #
# Sidebar: resume upload, saved-resume status, LLM settings
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.header("📄 Resume Manager")
    uploaded = st.file_uploader("Upload resume (.pdf, .docx, .txt)", type=["pdf", "docx", "txt"])

    if uploaded is None:
        st.session_state.last_upload_sig = None
        st.session_state.upload_error = st.session_state.upload_notice = None
    else:
        sig = (uploaded.name, uploaded.size)
        if sig != st.session_state.last_upload_sig:      # parse once per new file
            st.session_state.last_upload_sig = sig
            try:
                text = resume_parser.extract_text(uploaded.name, uploaded.getvalue())
                st.session_state.resume_editor = text    # loaded into editor, NOT yet saved
                st.session_state.resume_source = uploaded.name
                st.session_state.upload_error = None
                st.session_state.upload_notice = f"Loaded **{uploaded.name}**. Review it, then click *Save / Update Resume*."
            except resume_parser.ResumeParseError as exc:
                st.session_state.upload_error, st.session_state.upload_notice = str(exc), None
        if st.session_state.upload_error:
            st.error(st.session_state.upload_error)
        elif st.session_state.upload_notice:
            st.info(st.session_state.upload_notice)

    saved_text, saved_meta = resume_store.load_resume()
    st.divider()
    if saved_text:
        st.markdown("**Saved resume**")
        st.caption(f"Updated: {saved_meta.get('updated_at', 'unknown').replace('T', ' ')}")
        st.caption(f"{saved_meta.get('word_count', 0):,} words · {saved_meta.get('char_count', 0):,} characters")
        if saved_meta.get("source"):
            st.caption(f"Source: {saved_meta['source']}")
        if st.session_state.resume_editor.strip() != saved_text.strip():
            st.warning("Unsaved edits in the editor.")
    else:
        st.warning("No resume saved yet.")

    st.divider()
    st.header("🤖 LLM Settings")
    st.text_input("Anthropic API key (optional)", type="password", key="api_key_input",
                  help="Leave blank to use the ANTHROPIC_API_KEY environment variable. Never stored on disk.")
    st.text_input("Model", value=config.DEFAULT_MODEL, key="model_input")
    api_key = llm.resolve_api_key(st.session_state.api_key_input)
    if api_key:
        st.success("Claude mode: API key detected")
    else:
        st.info("Mock / rule-based mode: no API key. Keyword matching, tracker and resume saving still work.")

# --------------------------------------------------------------------------- #
# Main area
# --------------------------------------------------------------------------- #
st.title("📊 Data Analyst Application Assistant")
st.caption("Analyze fit, draft tailored materials, and track applications. You review and apply manually.")

tab_resume, tab_fit, tab_tracker = st.tabs(["📄 Resume", "🎯 Job Fit & Tailoring", "📋 Tracker"])

# ---- Tab 1: Resume editor -------------------------------------------------- #
with tab_resume:
    st.subheader("Resume")
    st.text_area("Edit or paste your resume text", key="resume_editor", height=460,
                 help="Upload a file in the sidebar or paste text here. Plain text works best for matching.")
    current = st.session_state.resume_editor
    stats = resume_store.text_stats(current)
    m1, m2, m3 = st.columns(3)
    m1.metric("Words", f"{stats['word_count']:,}")
    m2.metric("Characters", f"{stats['char_count']:,}")
    m3.metric("Last saved", saved_meta.get("updated_at", "never").replace("T", " "))

    if st.button("💾 Save / Update Resume", type="primary", disabled=not current.strip()):
        try:
            resume_store.save_resume(current, source=st.session_state.resume_source or "pasted")
            st.session_state.flash, st.session_state.flash_msg = True, "Resume saved."
            st.rerun()
        except OSError as exc:
            st.error(f"Could not save resume: {exc}")

# ---- Tab 2: Job fit workspace --------------------------------------------- #
with tab_fit:
    st.subheader("Job Fit & Tailoring Workspace")
    resume_text, _ = resume_store.load_resume()

    if not resume_text.strip():
        st.warning("Save a resume first - the analysis always uses your *saved* resume.")
    else:
        if st.session_state.resume_editor.strip() != resume_text.strip():
            st.info("You have unsaved resume edits. Analysis uses the last saved version.")

        c1, c2, c3 = st.columns([2, 2, 3])
        c1.text_input("Job Title", key="job_title", placeholder="Data Analyst")
        c2.text_input("Company Name", key="job_company")
        c3.text_input("Job URL (optional)", key="job_url", placeholder="https://...")
        st.text_area("Job Description", key="job_desc", height=240, placeholder="Paste the full job description here")

        b1, b2, _ = st.columns([1, 2, 4])
        analyze_clicked = b1.button("🔍 Analyze match")
        draft_clicked = b2.button("✍️ Analyze + draft bullets & cover letter", type="primary")

        jd = st.session_state.job_desc
        role, company, url = st.session_state.job_title, st.session_state.job_company, st.session_state.job_url

        if analyze_clicked or draft_clicked:
            if not jd.strip():
                st.error("Paste a job description first.")
            else:
                st.session_state.fit = matcher.analyze_fit(resume_text, jd)
                st.session_state.fit_sig = (jd.strip(), resume_text)
                if draft_clicked:
                    with st.spinner("Drafting..."):
                        result = llm.generate_drafts(resume_text, jd, role, company,
                                                     st.session_state.fit, api_key, st.session_state.model_input)
                    st.session_state.draft_bullets = result.bullets
                    st.session_state.draft_cover = result.cover_letter
                    st.session_state.draft_mode = result.mode
                    st.session_state.draft_warnings = result.warnings

        fit: matcher.FitResult | None = st.session_state.fit
        if fit:
            st.divider()
            if st.session_state.fit_sig != (jd.strip(), resume_text):
                st.warning("Job description or resume changed since this analysis - re-run to refresh.")

            if fit.score is None:
                st.info("No recognised Data Analyst skills were found in this job description.")
            else:
                st.metric("Keyword match", f"{fit.score}%",
                          help="Share of recognised JD skills (weighted by repetition) that appear in your resume.")
                st.progress(fit.score / 100)

            col_a, col_b = st.columns(2)
            with col_a:
                st.markdown("**✅ Matching skills**")
                st.markdown(chips(fit.matched))
                st.markdown("**⚠️ Under-emphasized** (JD repeats them, resume mentions once)")
                st.markdown(chips(fit.underemphasized))
            with col_b:
                st.markdown("**❌ Missing from resume**")
                st.markdown(chips(fit.missing))
                st.markdown("**🔎 Other frequent JD terms not in resume**")
                st.markdown(chips(fit.keyword_gaps))
            with st.expander("On your resume but not requested in this posting"):
                st.markdown(chips(fit.extra))
            st.caption("Missing skills are gaps to be honest about - only add them if you genuinely have the experience.")

        if st.session_state.get("draft_bullets") is not None and st.session_state.draft_mode:
            st.divider()
            st.markdown(f"### Drafts  ·  mode: `{st.session_state.draft_mode}`")
            for warning in st.session_state.draft_warnings:
                st.warning(warning)
            st.text_area("Tailored bullet suggestions (grounded in your resume)", key="draft_bullets", height=320)
            st.text_area("Cover letter / application note", key="draft_cover", height=300)
            st.download_button("⬇️ Download cover letter (.txt)", st.session_state.draft_cover,
                               file_name="cover_letter.txt")
            st.caption("Always proofread: confirm every claim is true before sending anything.")

        if fit:
            st.divider()
            st.markdown("### Save to tracker")
            s1, s2 = st.columns([1, 3])
            status = s1.selectbox("Status", config.STATUSES, index=0, key="save_status")
            notes = s2.text_input("Notes", key="save_notes")
            t1, t2, _ = st.columns([1, 1, 4])
            if t1.button("💾 Save to tracker"):
                if not (company.strip() and role.strip()):
                    st.error("Enter a company and job title first.")
                else:
                    tracker.add_application(company, role, url, matcher.summarize_fit(fit), status, notes)
                    st.success("Saved to data/applications.csv")
            if url.strip().lower().startswith(("http://", "https://")):
                t2.link_button("🔗 Open job posting", url.strip())

# ---- Tab 3: Tracker -------------------------------------------------------- #
with tab_tracker:
    st.subheader("Application Tracker")
    df = tracker.load_applications()

    if df.empty:
        st.info("No applications yet. Analyze a role and click *Save to tracker*.")
    else:
        counts = df["status"].value_counts()
        cols = st.columns(len(config.STATUSES))
        for col, status_name in zip(cols, config.STATUSES):
            col.metric(status_name, int(counts.get(status_name, 0)))

        f1, f2 = st.columns([2, 2])
        status_filter = f1.multiselect("Filter by status", config.STATUSES, default=config.STATUSES)
        query = f2.text_input("Search company / role / notes")

        mask = df["status"].isin(status_filter)
        if query.strip():
            hay = (df["company"] + " " + df["role"] + " " + df["notes"] + " " + df["match_notes"]).str.lower()
            mask &= hay.str.contains(query.strip().lower(), regex=False)

        view = df[mask].copy()
        view["delete"] = False
        edited = st.data_editor(
            view, key="tracker_editor", hide_index=True, num_rows="fixed",
            disabled=["timestamp"],
            column_config={
                "status": st.column_config.SelectboxColumn("status", options=config.STATUSES, required=True),
                "url": st.column_config.LinkColumn("url"),
                "delete": st.column_config.CheckboxColumn("🗑 delete"),
            },
        )
        a1, a2, _ = st.columns([1, 1, 4])
        if a1.button("💾 Save changes", type="primary"):
            to_drop = edited.index[edited["delete"]]
            df.loc[edited.index, tracker.COLUMNS] = edited[tracker.COLUMNS]   # aligned on original row index
            tracker.save_applications(df.drop(index=to_drop))
            st.session_state.flash, st.session_state.flash_msg = True, "Tracker updated."
            st.rerun()
        a2.download_button("⬇️ Export CSV", df.to_csv(index=False), file_name="applications.csv")
