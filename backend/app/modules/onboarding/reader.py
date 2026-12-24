"""Reads a resume's text: who it is about, what they did, and which skills it mentions, with the words that say so.

Plain rules, no AI: the same text always gives the same answer, and nothing leaves the server. A skill is
* explicit - the resume names it (or a well-known other spelling, "K8s" for Kubernetes);
* inferred - the resume names something that belongs to it ("EC2" for AWS), so a person should confirm it.
Confidence says how much the resume backs it up: named under a job or project AND in the skill list is high, under a job or
project only is medium, just in a list is low. It is never a measure of how good the person is."""
import re
from dataclasses import dataclass
from datetime import date

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w/])\+?\d[\d\s().\-]{8,16}\d(?!\w)")
CODE = re.compile(r"\b(?:employee|emp|staff)\.?\s*(?:id|code|no|number)\.?\s*[:#\-]?\s*([A-Z]{0,6}[-/]?\d{1,10})\b", re.I)
LABEL = re.compile(r"^\s*(name|full name|candidate name|location|address|city|current location)\s*[:\-]\s*(.+)$", re.I)
YEARS = re.compile(r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)\b", re.I)
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_DATE = r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*)?(?:0?[1-9]/|1[0-2]/)?(?:19|20)\d{2}"
RANGE = re.compile(rf"(?P<a>{_DATE})\s*(?:-|–|—|to|until)\s*(?P<b>{_DATE}|present|current|now|till date|today|ongoing)", re.I)
BULLET = re.compile(r"^\s*(?:[-*•●▪◦‣·–]|\d+[.)])\s+")

HEADINGS = {
    "experience": ("experience", "work experience", "professional experience", "employment", "employment history", "work history",
                   "career history", "professional background", "internship", "internships"),
    "projects": ("projects", "key projects", "project experience", "academic projects", "personal projects", "project details"),
    "skills": ("skills", "technical skills", "key skills", "core skills", "core competencies", "skill set", "skillset", "technologies",
               "tools", "tools and technologies", "technical expertise", "areas of expertise", "competencies", "technical proficiency"),
    "education": ("education", "academic background", "academics", "qualifications", "educational qualifications", "academic qualifications"),
    "certifications": ("certifications", "certification", "certificates", "licenses and certifications", "courses", "training", "trainings"),
    "summary": ("summary", "professional summary", "profile", "objective", "career objective", "about me", "about", "career summary"),
    "other": ("achievements", "awards", "languages", "interests", "hobbies", "references", "declaration", "personal details",
              "personal information", "contact", "contact details", "strengths"),
}
_HEAD = {h: k for k, hs in HEADINGS.items() for h in hs}

# Other ways to write the same skill. The left side is only used when neither spelling is in the catalogue.
ALIASES: dict[str, tuple[str, ...]] = {
    "AWS": ("amazon web services",), "Kubernetes": ("k8s",), "Docker": ("dockerized", "dockerised"), "CI/CD": ("ci cd", "cicd", "continuous integration"),
    "PostgreSQL": ("postgres", "postgre sql"), "JavaScript": ("java script",), "TypeScript": ("type script",), "Node.js": ("nodejs", "node js"),
    "Active Directory": ("ad ds",), "REST APIs": ("rest api", "restful api", "restful apis", "restful services"), "GitHub Actions": ("github action",),
    "CCTV": ("cctv cameras", "video surveillance", "surveillance cameras"), "VMS": ("video management system", "video management software"),
    "PBX": ("ip pbx", "ip-pbx", "epabx"), "SIP": ("session initiation protocol",), "VoIP": ("voice over ip",),
    "Azure": ("microsoft azure",), "Google Cloud": ("gcp", "google cloud platform"), "Machine Learning": ("ml models",),
    "Manual testing": ("manual tester", "functional testing"), "Bash": ("shell scripting", "bash scripting", "shell script"),
    "Windows Server": ("windows servers",), "Troubleshooting": ("trouble shooting", "trouble-shooting"),
}
# Skills people write that a catalogue may not have yet: HR sees them as "not in the catalogue".
KNOWN = ("AWS", "Azure", "Google Cloud", "Linux", "Docker", "Kubernetes", "Terraform", "Ansible", "Jenkins", "Git", "GitHub", "GitLab", "CI/CD",
         "Prometheus", "Grafana", "Nginx", "Apache", "Networking", "CCNA", "TCP/IP", "DNS", "DHCP", "VLAN", "VPN", "Firewall", "Routing", "Switching",
         "CCTV", "VMS", "RTSP", "ONVIF", "RTP", "NVR", "DVR", "PTZ", "Milestone", "PBX", "SIP", "VoIP", "Asterisk", "FreePBX", "IVR",
         "Testing", "Manual testing", "Selenium", "Cypress", "Playwright", "JUnit", "Pytest", "Postman", "JMeter", "JIRA", "Databases", "SQL", "MySQL",
         "PostgreSQL", "MongoDB", "Redis", "Oracle", "SQL Server", "Elasticsearch", "Kafka", "RabbitMQ", "Python", "Java", "JavaScript",
         "TypeScript", "C++", "C#", ".NET", "PHP", "Ruby", "Golang", "Rust", "Kotlin", "Swift", "React", "Angular", "Vue.js", "Node.js", "Django",
         "Flask", "FastAPI", "Spring Boot", "REST APIs", "GraphQL", "Microservices", "HTML", "CSS", "Bash", "PowerShell", "Active Directory",
         "Windows Server", "VMware", "Hyper-V", "Office 365", "Power BI", "Tableau", "Excel", "Machine Learning", "Data Analysis", "Pandas", "TensorFlow",
         "FFmpeg", "WebRTC", "Troubleshooting", "Agile", "Scrum")
# Something named in the text -> the wider skill it belongs to.
IMPLIES: dict[str, tuple[str, ...]] = {
    "AWS": ("ec2", "s3 bucket", "s3 buckets", "aws lambda", "cloudwatch", "cloudformation", "route 53", "amazon rds"),
    "Kubernetes": ("kubectl", "helm chart", "helm charts", "eks", "aks", "gke", "container orchestration"),
    "Docker": ("dockerfile", "docker-compose", "docker compose", "containerization", "containerisation", "containerized applications"),
    "Linux": ("ubuntu", "centos", "red hat", "rhel", "debian", "systemd"), "CI/CD": ("jenkins", "gitlab ci", "github actions", "build pipeline", "deployment pipelines"),
    "CCTV": ("ip camera", "ip cameras", "nvr", "dvr", "ptz camera", "hikvision", "dahua", "cp plus"), "VMS": ("milestone xprotect", "genetec", "video wall"),
    "PBX": ("asterisk", "freepbx", "3cx", "ring groups", "call queues"), "Networking": ("lan/wan", "tcp/ip", "vlan", "subnetting", "routing and switching", "cisco routers"),
    "Databases": ("mysql", "postgresql", "postgres", "mongodb", "oracle database", "sql server", "database administration"),
    "Testing": ("test cases", "test plans", "regression testing", "selenium", "bug reports", "test automation"),
}
LEVELS = ((3, r"expert(?:ise)?|advanced|strong|extensive|proficient|in-depth|deep"), (2, r"good|intermediate|working|hands-on|solid"),
          (1, r"basic|beginner|familiar(?:ity)?|exposure|elementary"))
SHORT = 3  # names this short ("SIP", "Git", "Go") must match their own capitals, so ordinary words are not taken for them


def _flat(s: str) -> str:
    return " ".join(s.split())


def _pattern(term: str) -> re.Pattern:
    body = r"[\s\-]+".join(re.escape(p) for p in term.split())
    return re.compile(rf"(?<![\w+#]){body}(?![\w+#]|\.\w)", 0 if len(term) <= SHORT and term != term.lower() else re.I)


def _spellings(term: str) -> list[tuple[re.Pattern, bool]]:
    """[(pattern, only in a list of skills)]. "Git" may be written "git" in a skill list; "Go" is only believed there."""
    out = [(_pattern(term), len(term) < SHORT)]
    if len(term) <= SHORT and term not in (term.upper(), term.lower()):
        out += [(_pattern(t), True) for t in {term.lower(), term.upper()} - {term}]
    return out


@dataclass
class Line:
    text: str
    section: str
    context: str | None


def _section(line: str) -> str | None:
    s = re.sub(r"[^a-z& ]", " ", line.casefold()).replace("&", " and ")
    s = _flat(s)
    return _HEAD.get(s) if len(s) <= 40 else None


def lines_of(text: str) -> list[Line]:
    """Every line with the section it stands in and, under work and projects, the entry it belongs to."""
    out: list[Line] = []
    section, context = "top", None
    for raw in text.splitlines():
        s = _flat(raw)
        if not s:
            continue
        found = _section(s)
        if found:
            section, context = found, None
            continue
        inline = re.match(r"^([A-Za-z &]{4,40}):\s+(.+)$", s)  # "Technical Skills: AWS, Linux"
        if inline and (k := _section(inline.group(1))) and k != "other":
            out.append(Line(inline.group(2), k, None))
            continue
        if section in ("experience", "projects") and not BULLET.match(raw) and (
                RANGE.search(s) or re.match(r"^project\s*(?:name|title|\d*)\s*[:\-]", s, re.I) or (section == "projects" and len(s) <= 90 and not s.endswith("."))):
            context = _flat(RANGE.sub("", s)).strip(" ,|()-–—")[:200] or context
        out.append(Line(s, section, context))
    return out


# ------------------------------------------------------------------------------------- who and what

def _name(rows: list[Line], email: str | None) -> str | None:
    for r in rows[:25]:
        m = LABEL.match(r.text)
        if m and "name" in m.group(1).lower() and 1 < len(m.group(2)) <= 80:
            return m.group(2).strip().title() if m.group(2).isupper() else m.group(2).strip()
    for r in rows[:8]:
        s = re.split(r"\s[|•·]\s|\s{3,}|,", r.text)[0].strip()
        words = s.split()
        if 2 <= len(words) <= 5 and len(s) <= 60 and all(re.match(r"^[^\W\d_][^\W\d_.'\-]*\.?$|^[^\W\d_][\w.'\-]*$", w) for w in words) \
                and not re.search(r"resume|curriculum|vitae|engineer|developer|manager|profile|address|specialist|administrator", s, re.I):
            return s.title() if s.isupper() or s.islower() else s
    return None


def _month(s: str, end: bool, today: date) -> int | None:
    s = s.strip().lower()
    y = re.search(r"(?:19|20)\d{2}", s)
    if not y:
        return today.year * 12 + today.month
    m = next((n for k, n in MONTHS.items() if s.startswith(k)), None) or (int(x.group(1)) if (x := re.match(r"(\d{1,2})/", s)) else None)
    return int(y.group()) * 12 + (m or (12 if end else 1))


def _years(rows: list[Line], text: str, today: date) -> float | None:
    """Years of experience: what the resume states, else the months its jobs cover (overlaps counted once)."""
    for m in YEARS.finditer(text):
        if "experience" in text[max(0, m.start() - 40):m.end() + 60].lower() and float(m.group(1)) <= 50:
            return float(m.group(1))
    spans = []
    for r in rows:
        if r.section == "experience" and (m := RANGE.search(r.text)):
            a, b = _month(m["a"], False, today), _month(m["b"], True, today)
            if a and b and a <= b <= today.year * 12 + 12:
                spans.append((a, b))
    total, last = 0, 0
    for a, b in sorted(spans):
        a = max(a, last + 1)
        if b >= a:
            total, last = total + b - a + 1, b
    return round(total / 12, 1) if total else None


def _jobs(rows: list[Line]) -> list[dict]:
    """Entries of the experience section. The heading line is split into title and organisation only when it says so."""
    out: list[dict] = []
    prev = None
    for r in rows:
        if r.section != "experience":
            continue
        m = RANGE.search(r.text)
        if m:
            head = _flat(r.text[:m.start()] + " " + r.text[m.end():]).strip(" ,|()-–—") or (prev or "")
            parts = [p.strip(" ,|()-–—") for p in re.split(r"\s+at\s+|\s+@\s+|\s*\|\s*|\s+[–—-]\s+|,\s+", head, maxsplit=1)]
            out.append({"title": parts[0][:150] or None, "organisation": parts[1][:150] if len(parts) > 1 and parts[1] else None,
                        "period": _flat(m.group())[:60], "responsibilities": []})
        elif out and len(out[-1]["responsibilities"]) < 8 and len(r.text) > 15:
            out[-1]["responsibilities"].append(BULLET.sub("", r.text)[:300])
        prev = r.text
    return out[:15]


def _listed(rows: list[Line], section: str, limit: int) -> list[str]:
    return [BULLET.sub("", r.text)[:250] for r in rows if r.section == section][:limit]


_ROLE = re.compile(r"^(?:info|hr|jobs?|careers?|contact|support|sales|admin|office|enquir(?:y|ies)|no-?reply|hello|recruit\w*)\b", re.I)


def addresses(text: str, name: str | None) -> list[str]:
    """Every e-mail address in the text, the most likely one of the person first: near the top, like their name, not a department's.
    A resume also names referees and employers, so with more than one a person has to choose."""
    parts = [p.casefold() for p in re.findall(r"[^\W\d_]{3,}", name or "")]
    found: dict[str, float] = {}
    for i, m in enumerate(EMAIL.finditer(text)):
        mail = m.group().lower().rstrip(".")
        if mail not in found:
            local = mail.split("@")[0]
            found[mail] = 3 * any(p in local for p in parts) - 3 * bool(_ROLE.match(local)) + (m.start() < 600) - i / 100
    return sorted(found, key=lambda k: -found[k])[:10]


def read(text: str, today: date) -> dict:
    """Personal and professional details. What the resume does not say stays empty; nothing is guessed."""
    rows = lines_of(text)
    first = (m.group().lower().rstrip(".") if (m := EMAIL.search(text)) else None)
    name = _name(rows, first)
    emails = addresses(text, name)
    email = emails[0] if emails else None
    phone = next((_flat(m.group()) for m in PHONE.finditer(EMAIL.sub(" ", text[:3000]))
                  if 10 <= len(re.sub(r"\D", "", m.group())) <= 15 and not RANGE.search(m.group())), None)
    location = next((m.group(2).strip()[:150] for r in rows[:40] if (m := LABEL.match(r.text)) and "name" not in m.group(1).lower()), None)
    projects = list(dict.fromkeys(r.context for r in rows if r.section == "projects" and r.context))
    code = CODE.search(text)
    return {"full_name": name, "email": email, "emails": emails,
            "email_status": "missing" if not emails else "found" if len(emails) == 1 else "several", "phone": phone, "location": location,
            "employee_code": code.group(1) if code else None, "experience_years": _years(rows, text, today), "jobs": _jobs(rows),
            "projects": [re.sub(r"^project\s*(?:name|title|\d*)\s*[:\-]\s*", "", p, flags=re.I)[:200] for p in projects][:15],
            "education": _listed(rows, "education", 8), "certifications": _listed(rows, "certifications", 12)}


# ------------------------------------------------------------------------------------- skills

def _level(term: re.Pattern, line: str) -> int | None:
    """The level the resume itself states right beside the skill ("Advanced Linux", "AWS (expert)", "Docker - 5 years")."""
    m = term.search(line)
    if not m:
        return None
    before = line[max(0, m.start() - 34):m.start()]
    after = re.match(r"\s*[(:\-–]\s*([^,;)|]{1,24})", line[m.end():])
    for level, words in LEVELS:
        if re.search(rf"\b(?:{words})(?:\s+(?:knowledge|experience|skills?|understanding))?(?:\s+(?:of|in|with))?\s*$", before, re.I):
            return level
        if after and re.search(rf"\b(?:{words})\b", after.group(1), re.I):
            return level
    if after and (y := YEARS.search(after.group(1))):
        return 3 if float(y.group(1)) >= 5 else 2 if float(y.group(1)) >= 2 else 1
    return None


def find_skills(text: str, catalogue: dict[str, int]) -> list[dict]:
    """[{name, skill_id, source, evidence, context, level, confidence}] for every skill the text mentions.
    `catalogue` is {skill name: id}; a name found there always wins over other spellings."""
    rows = lines_of(text)
    by_key = {n.casefold(): n for n in catalogue}
    terms: dict[str, list[str]] = {n: [n] for n in catalogue}
    for name in KNOWN:
        terms.setdefault(by_key.get(name.casefold(), name), [name])
    for name, others in ALIASES.items():
        spellings = [name, *others]
        known = next((by_key[s.casefold()] for s in spellings if s.casefold() in by_key), name)
        terms.setdefault(known, [known]).extend(spellings)
    out: dict[str, dict] = {}

    def look(name: str, words: list[str], source: str) -> None:
        hits = []
        pats = [p for w in dict.fromkeys(words) for p in _spellings(w)]
        for r in rows:
            p = next((p for p, lists_only in pats if (r.section == "skills" or not lists_only) and p.search(r.text)), None)
            if p is not None:
                hits.append((r, p))
        if not hits:
            return
        worked = [h for h in hits if h[0].section in ("experience", "projects")]
        listed = any(h[0].section in ("skills", "certifications", "summary", "top") for h in hits)
        best = max(worked or hits, key=lambda h: min(len(h[0].text), 160))
        confidence = "low" if not worked else "high" if listed and source == "explicit" else "medium"
        out[name] = {"name": name, "skill_id": catalogue.get(name), "source": source, "evidence": BULLET.sub("", best[0].text)[:400],
                     "context": best[0].context, "confidence": confidence,
                     "level": next((lv for r, p in hits if (lv := _level(p, r.text))), None) if source == "explicit" else None}

    for name, words in terms.items():
        look(name, words, "explicit")
    for name, words in IMPLIES.items():
        name = by_key.get(name.casefold(), name)
        if name not in out:
            look(name, list(words), "inferred")
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(out.values(), key=lambda s: (s["source"] != "explicit", order[s["confidence"]], s["name"].casefold()))
