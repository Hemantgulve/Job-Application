# Data Analyst Application Assistant

A local Streamlit app to manage your resume, check fit against Data Analyst job descriptions,
draft grounded tailoring suggestions + a cover letter, and track applications.
**It never submits applications anywhere** - you review and apply manually.

## Run
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Optional: Claude mode
```bash
export ANTHROPIC_API_KEY="sk-ant-..."     # or paste into the sidebar (never saved to disk)
export ANTHROPIC_MODEL="claude-sonnet-5-5" # optional override
```
Without a key the app runs in **mock / rule-based mode**: resume saving, keyword matching,
rule-based bullets/cover letter and the tracker all still work.

## Layout
| File | Purpose |
|---|---|
| `app.py` | Streamlit UI (sidebar + 3 tabs) |
| `config.py` | Paths, statuses, constants |
| `resume_parser.py` | PDF / DOCX / TXT -> clean text, with friendly errors |
| `resume_store.py` | Persist `data/resume.txt` + `data/resume_meta.json` |
| `matcher.py` | Skill taxonomy, fit analysis, rule-based drafts, grounding check |
| `llm.py` | Anthropic call with strict no-fabrication prompt; falls back to mock mode |
| `tracker.py` | CSV tracker `data/applications.csv` |

## Anti-fabrication design
- The LLM prompt forbids inventing facts and requires gaps to be listed separately.
- After generation, any skill in the draft that isn't in your resume is flagged.
- Rule-based mode only copies existing resume bullets verbatim.
- Resume and JD content is sent to the Anthropic API only in Claude mode.
