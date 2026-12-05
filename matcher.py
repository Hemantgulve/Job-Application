"""Rule-based resume <-> job description matching (no LLM required).

Provides:
  * skill extraction from a Data Analyst-focused taxonomy
  * fit analysis (matched / missing / under-emphasised / extra skills + score)
  * grounded rule-based suggestions and cover letter (only reuse resume content)
  * a grounding check that flags skills in generated text that are NOT in the resume
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- #
# Skill taxonomy: category -> canonical skill -> aliases.
# ALL-CAPS aliases of <=3 letters (e.g. "R", "SAS", "DAX") match case-sensitively.
# --------------------------------------------------------------------------- #
SKILL_TAXONOMY: dict[str, dict[str, list[str]]] = {
    "Programming & Querying": {
        "SQL": ["sql", "t-sql", "pl/sql", "mysql", "postgresql", "postgres", "sql server"],
        "Python": ["python"],
        "R": ["R"],
        "Pandas": ["pandas"],
        "NumPy": ["numpy"],
        "Scikit-learn": ["scikit-learn", "sklearn"],
        "Matplotlib/Seaborn": ["matplotlib", "seaborn", "plotly"],
        "Jupyter": ["jupyter"],
        "VBA": ["vba", "macros"],
        "SAS": ["SAS"],
    },
    "BI & Spreadsheets": {
        "Excel": ["excel", "ms excel", "microsoft excel", "vlookup", "xlookup"],
        "Pivot Tables": ["pivot table", "pivot tables"],
        "Google Sheets": ["google sheets"],
        "Power BI": ["power bi", "powerbi"],
        "Tableau": ["tableau"],
        "Looker": ["looker", "looker studio", "data studio"],
        "Qlik": ["qlik", "qlikview", "qlik sense"],
        "DAX": ["DAX"],
        "Power Query": ["power query"],
        "Dashboarding": ["dashboard", "dashboards", "dashboarding"],
        "Reporting": ["reporting", "report automation"],
        "Business Intelligence": ["business intelligence", "bi tools"],
    },
    "Data Engineering & Platforms": {
        "ETL/ELT": ["etl", "elt", "data pipeline", "data pipelines"],
        "Data Warehousing": ["data warehouse", "data warehouses", "data warehousing"],
        "Data Modeling": ["data modeling", "data modelling", "star schema"],
        "Snowflake": ["snowflake"],
        "BigQuery": ["bigquery"],
        "Redshift": ["redshift"],
        "Databricks": ["databricks"],
        "Spark": ["spark", "pyspark"],
        "Airflow": ["airflow"],
        "dbt": ["dbt"],
        "Git": ["git", "github", "gitlab"],
        "AWS": ["aws", "amazon web services"],
        "Azure": ["azure"],
        "GCP": ["gcp", "google cloud"],
    },
    "Analytics Methods": {
        "Statistics": ["statistics", "statistical", "statistical analysis"],
        "A/B Testing": ["a/b test", "a/b tests", "a/b testing", "ab testing", "split testing", "experimentation"],
        "Hypothesis Testing": ["hypothesis testing", "hypothesis tests", "significance testing"],
        "Regression": ["regression"],
        "Forecasting": ["forecasting", "forecast", "time series"],
        "Data Cleaning": ["data cleaning", "data cleansing", "data wrangling", "data preparation", "data prep"],
        "Data Visualization": ["data visualization", "data visualisation", "visualization", "visualisation", "visualizations"],
        "KPIs & Metrics": ["kpi", "kpis", "key performance indicators"],
        "Cohort/Segmentation": ["cohort analysis", "segmentation", "customer segmentation"],
        "Exploratory Analysis": ["exploratory data analysis", "EDA"],
        "Machine Learning": ["machine learning"],
        "Data Quality": ["data quality", "data governance", "data validation"],
    },
    "Business & Collaboration": {
        "Stakeholder Management": ["stakeholder", "stakeholders", "cross-functional"],
        "Requirements Gathering": ["requirements gathering", "business requirements"],
        "Storytelling": ["data storytelling", "storytelling"],
        "Agile": ["agile", "scrum"],
    },
}

CATEGORY_OF = {s: cat for cat, skills in SKILL_TAXONOMY.items() for s in skills}


def _compile_alias(alias: str) -> re.Pattern:
    parts = [re.escape(p) for p in alias.split()]
    pattern = r"(?<![A-Za-z0-9])" + r"\s+".join(parts) + r"(?![A-Za-z0-9])"
    case_sensitive = alias.isupper() and len(alias) <= 3
    return re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)


_PATTERNS: dict[str, list[re.Pattern]] = {
    skill: [_compile_alias(a) for a in aliases]
    for skills in SKILL_TAXONOMY.values()
    for skill, aliases in skills.items()
}
_ALIAS_WORDS = {
    w.lower() for skills in SKILL_TAXONOMY.values() for al in skills.values()
    for a in al for w in re.findall(r"[A-Za-z]+", a)
}


def extract_skills(text: str) -> dict[str, int]:
    """Return {canonical_skill: mention_count} for skills found in `text`."""
    found = {}
    for skill, patterns in _PATTERNS.items():
        n = sum(len(p.findall(text)) for p in patterns)
        if n:
            found[skill] = n
    return found


# --------------------------------------------------------------------------- #
# Fit analysis
# --------------------------------------------------------------------------- #
@dataclass
class FitResult:
    score: int | None                      # 0-100, None if the JD has no recognised skills
    jd_skills: dict[str, int]
    resume_skills: dict[str, int]
    matched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    underemphasized: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)        # on resume, not requested by JD
    keyword_gaps: list[str] = field(default_factory=list)  # frequent JD words absent from resume


_STOPWORDS = set("""
about above across after also and any are been being both but can could does each etc from have has
having help into its may more most must need not our out over per such than that the their them then
these they this those through under until upon use used using want well were what when where which while
who will with within without would you your able ability strong skills skill experience experiences
team teams work working works role roles company position candidate candidates years year including
include includes responsibilities responsibility requirements required preferred plus join looking
new best great good high based related relevant ensure support provide providing across business
opportunity benefits ideal equal employer hiring apply description job
""".split())


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z][a-z+#\-]{3,}", text.lower())


def _weight(jd_count: int) -> float:
    """Skills the JD repeats count up to 2x as much as a one-off mention."""
    return 1.0 + 0.5 * min(jd_count - 1, 2)


def analyze_fit(resume: str, jd: str) -> FitResult:
    jd_skills, res_skills = extract_skills(jd), extract_skills(resume)
    matched = sorted((s for s in jd_skills if s in res_skills), key=lambda s: -jd_skills[s])
    missing = sorted((s for s in jd_skills if s not in res_skills), key=lambda s: -jd_skills[s])
    underemphasized = [s for s in matched if res_skills[s] == 1 and jd_skills[s] >= 2]
    extra = sorted(s for s in res_skills if s not in jd_skills)

    total = sum(_weight(c) for c in jd_skills.values())
    score = round(100 * sum(_weight(jd_skills[s]) for s in matched) / total) if total else None

    resume_tokens = set(_tokens(resume))
    jd_counts = Counter(t for t in _tokens(jd) if t not in _STOPWORDS and t not in _ALIAS_WORDS)
    gaps = [
        w for w, c in jd_counts.most_common(60)
        if c >= 2 and w not in resume_tokens and w.rstrip("s") not in resume_tokens
    ][:12]

    return FitResult(score, jd_skills, res_skills, matched, missing, underemphasized, extra, gaps)


def summarize_fit(fit: FitResult) -> str:
    """One-line summary stored in the tracker's match_notes column."""
    parts = [f"Match {fit.score}%" if fit.score is not None else "Match n/a"]
    if fit.matched:
        parts.append("Matched: " + ", ".join(fit.matched[:8]))
    if fit.missing:
        parts.append("Missing: " + ", ".join(fit.missing[:8]))
    return " | ".join(parts)


# --------------------------------------------------------------------------- #
# Grounded content from the resume (rule-based mode)
# --------------------------------------------------------------------------- #
_BULLET_RE = re.compile(r"^\s*(?:[-\u2022*\u25aa\u25cf\u25e6\u2013\u00b7]|\d+[.)])\s+(.*\S)")


def extract_resume_bullets(resume: str) -> list[str]:
    """Pull bullet-like achievement lines out of the resume (verbatim)."""
    bullets, seen = [], set()
    for line in resume.splitlines():
        m = _BULLET_RE.match(line)
        candidate = m.group(1).strip() if m else (
            line.strip() if len(line.split()) >= 8 and not line.isupper() else ""
        )
        if candidate and candidate.lower() not in seen:
            seen.add(candidate.lower())
            bullets.append(candidate)
    return bullets


def rank_bullets(resume: str, jd: str, fit: FitResult, top_n: int = 5) -> list[tuple[str, list[str]]]:
    """Rank existing resume bullets by relevance to the JD. Returns [(bullet, skills)]."""
    jd_words = {t for t in _tokens(jd) if t not in _STOPWORDS}
    scored = []
    for b in extract_resume_bullets(resume):
        relevant = sorted(s for s in extract_skills(b) if s in fit.jd_skills)
        score = (2 * sum(fit.jd_skills[s] for s in relevant)
                 + 0.3 * len(set(_tokens(b)) & jd_words)
                 + (0.5 if re.search(r"\d", b) else 0))   # quantified results get a nudge
        if score > 0:
            scored.append((score, b, relevant))
    scored.sort(key=lambda x: -x[0])
    return [(b, rel) for _, b, rel in scored[:top_n]]


def _join(items: list[str]) -> str:
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def guess_candidate_name(resume: str) -> str | None:
    """Best-effort: first non-empty line if it looks like a short name."""
    for line in resume.splitlines():
        line = line.strip()
        if not line:
            continue
        cleaned = re.sub(r"[ .'\-]", "", line)
        if 1 < len(line.split()) <= 4 and cleaned.isalpha():
            return line.title() if line.isupper() else line
        return None
    return None


def build_rule_based_suggestions(resume: str, jd: str, fit: FitResult, role: str, company: str) -> str:
    """Tailoring advice that only re-uses text already in the resume."""
    ranked = rank_bullets(resume, jd, fit)
    out = [f"TAILORING SUGGESTIONS for {role or 'this role'}" + (f" @ {company}" if company else ""), ""]

    out.append("1) LEAD WITH THESE EXISTING BULLETS (copied verbatim - adjust wording, keep facts unchanged):")
    if ranked:
        for i, (bullet, skills) in enumerate(ranked, 1):
            why = f"shows {_join(skills)}, requested in the posting" if skills else "overlaps with posting language"
            out += [f"  {i}. {bullet}", f"     -> Why: {why}"]
    else:
        out.append("  (No bullets in your resume clearly overlap with this posting.)")

    if fit.underemphasized:
        out += ["", "2) GIVE MORE EMPHASIS (in your resume, but only mentioned once while the JD repeats them):"]
        bullets = extract_resume_bullets(resume)
        for skill in fit.underemphasized:
            host = next((b for b in bullets if skill in extract_skills(b)), None)
            snippet = (host[:110] + "...") if host and len(host) > 110 else host
            out.append(f"  - {skill}" + (f"  (currently in: \"{snippet}\")" if snippet else ""))
        out.append("  Consider moving these higher up, into the summary, or a Skills line.")

    out += ["", "3) NOT FOUND IN YOUR RESUME - only mention if you can honestly back it up:"]
    out.append("  " + (", ".join(fit.missing) if fit.missing else "Nothing - all requested skills appear in your resume."))
    if fit.keyword_gaps:
        out.append("  Other frequent JD terms absent from your resume: " + ", ".join(fit.keyword_gaps))
    return "\n".join(out)


def build_rule_based_cover_letter(resume: str, jd: str, fit: FitResult, role: str, company: str) -> str:
    """Short template letter using only skills/bullets present in the resume."""
    name = guess_candidate_name(resume) or "[Your Name]"
    role_s, company_s = role or "[Role]", company or "[Company]"
    ranked = rank_bullets(resume, jd, fit, top_n=2)
    top_skills = fit.matched[:5]

    lines = [f"Dear Hiring Team{' at ' + company if company else ''},", "",
             f"I'm excited to apply for the {role_s} position at {company_s}."]
    if top_skills:
        lines.append(f"Your posting emphasizes skills such as {_join(top_skills)}, "
                     "which are central to my recent work.")
    if ranked:
        lines += ["", "A few examples from my background:"] + [f"- {b}" for b, _ in ranked]
    lines += ["", f"I'd welcome the chance to discuss how I can contribute to {company_s}'s data and analytics work. "
                  "Thank you for your time and consideration.", "", "Sincerely,", name]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Grounding check
# --------------------------------------------------------------------------- #
def find_ungrounded_skills(generated: str, resume: str) -> list[str]:
    """Skills named in generated text that never appear in the resume."""
    resume_skills = extract_skills(resume)
    return sorted(s for s in extract_skills(generated) if s not in resume_skills)
