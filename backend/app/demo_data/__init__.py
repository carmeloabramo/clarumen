"""Sample people for demo mode (services/demo.py::reset_demo).

Everything here is fictional. The addresses are on a `.invalid` domain, which
email validation refuses, so these accounts can never receive mail or sign in
by magic link. Content is static on purpose: a reset makes no model calls, so
it is free, instant and identical every time.

Dates are expressed as days before the reset (`days_ago`), so "what changed
since" in the coach's brief always looks fresh on the day of a demo.

Who is here and why:
  * Cora Lang — the coach. Three clients at three stages.
  * Maya Okafor — actively applying. Shares profile + job search, NOT strategy,
    so the coach sees "Maya hasn't shared this with you" on that card.
  * Tom Reyes — mid-way: positioning, Career Brief and a master CV written.
    Shares everything.
  * Priya Shah — just started: Career Base and one role. Shares profile only.
  * Alex Morgan — an independent job seeker with no coach. Also used as "the
    employee" when showing the product to a company.
"""
from __future__ import annotations

DEMO_DOMAIN = "demo.clarumen.invalid"


def addr(local: str) -> str:
    return f"{local}@{DEMO_DOMAIN}"


COACH = {
    "key": "coach",
    "email": addr("cora.lang"),
    "first_name": "Cora",
    "last_name": "Lang",
    "label": "Coach — Cora Lang",
}

_MAYA_BASE = """# Maya Okafor

Product leader with ten years in B2B SaaS, the last four running platform and
partner products at Northwind.

## What I'm good at
- Turning vague partner requests into a roadmap engineering can commit to
- Discovery: I talk to customers every week, not every quarter
- Calm in incidents; people ask for me when a launch is on fire

## What I want next
A Head of Product or Group PM role at a 200–800 person company where the
platform *is* the product. Remote-first, EU time zones.
"""

_MAYA_CV = """# Maya Okafor
Berlin · maya.okafor@example.com

## Summary
Product leader who turns partner ecosystems into revenue. Ten years in B2B
SaaS; four leading platform and API products.

## Experience
**Senior Product Manager — Northwind** · 2022 – present
- Cut partner onboarding time by 40% by redesigning the first-run flow
- Launched the partner API used by 120 integrators in its first year
- Lead a team of three PMs across platform and integrations

**Product Manager — Contoso** · 2018 – 2022
- Grew self-serve revenue 2.3× by rebuilding pricing and the upgrade path
"""

_MAYA_LETTER = """Dear hiring team,

I'm applying for the Senior Product Manager role on Globex's platform team.
At Northwind I took partner onboarding from three weeks to under ten days and
launched the API that 120 integrators now build on. Your job description talks
about turning a set of integrations into a platform — that is the work I have
been doing for the last four years, and the work I want to keep doing.

Kind regards,
Maya Okafor
"""

MAYA = {
    "key": "maya",
    "email": addr("maya.okafor"),
    "first_name": "Maya",
    "last_name": "Okafor",
    "label": "Client — Maya Okafor (actively applying)",
    "career_base": _MAYA_BASE,
    "roles": [
        {
            "company": "Northwind", "title": "Senior Product Manager",
            "start": (2022, 3), "end": None, "location": "Berlin",
            "summary": "Owns the partner platform and the public API.",
            "bullets": ["Leads a team of three PMs", "Owns the partner API roadmap"],
        },
        {
            "company": "Contoso", "title": "Product Manager",
            "start": (2018, 1), "end": (2022, 2), "location": "Amsterdam",
            "summary": "Self-serve growth and pricing.", "bullets": [],
        },
    ],
    "achievements": [
        {"title": "Cut partner onboarding time by 40%", "role": 0,
         "context": "Redesigned the first-run flow with two integrators as design partners",
         "metric": "40% faster onboarding", "skills": ["Discovery", "UX"], "days_ago": 2},
        {"title": "Launched the partner API", "role": 0,
         "context": "From spec to GA in seven months", "metric": None,
         "skills": ["Platform", "API design"], "days_ago": 3},
        {"title": "Grew self-serve revenue 2.3×", "role": 1,
         "context": "Rebuilt pricing and the in-product upgrade path",
         "metric": "2.3× self-serve revenue", "skills": ["Pricing"], "days_ago": 60},
        {"title": "Mentored two junior PMs into senior roles", "role": None,
         "context": None, "metric": None, "skills": ["Leadership"], "days_ago": 90},
    ],
    "positioning": (
        "I help B2B SaaS companies turn a pile of integrations into a platform "
        "partners want to build on."
    ),
    "career_brief": None,
    "master_cv": ("slot_1", "Platform PM", _MAYA_CV),
    "jobs": [
        {"title": "Senior Product Manager", "company": "Globex", "status": "interview",
         "applied_days_ago": 9, "cv": _MAYA_CV, "letter": _MAYA_LETTER, "fit": 82},
        {"title": "Product Lead, Integrations", "company": "Initech", "status": "applied",
         "applied_days_ago": 4, "cv": _MAYA_CV, "letter": None, "fit": 76},
        {"title": "Head of Product", "company": "Umbrella", "status": "to_assess",
         "applied_days_ago": None, "cv": None, "letter": None, "fit": None},
        {"title": "Group PM, Platform", "company": "Hooli", "status": "rejected",
         "applied_days_ago": 21, "cv": _MAYA_CV, "letter": None, "fit": 71,
         "outcome": ("after_cv", None, 3)},
        {"title": "Director of Product", "company": "Vandelay", "status": "offer",
         "applied_days_ago": 30, "cv": _MAYA_CV, "letter": _MAYA_LETTER, "fit": 79},
    ],
    "share": {"share_profile": True, "share_strategy": False, "share_search": True},
    "coach_reviewed_days_ago": 5,
    "actions": [
        # (text, due_in_days or None, resolution or None)
        ("Draft a list of three target companies", -2, None),
        ("Book a mock interview for the Globex final round", 6, None),
        ("Rewrite the CV summary around partner outcomes", None,
         ("done", "Took two evenings — sent you the new version")),
    ],
}

TOM = {
    "key": "tom",
    "email": addr("tom.reyes"),
    "first_name": "Tom",
    "last_name": "Reyes",
    "label": "Client — Tom Reyes (working on direction)",
    "career_base": """# Tom Reyes

Operations manager, eight years in logistics. Good at untangling processes
nobody owns. Wants to move into a strategy or operations role in a mission-
driven company — and is not yet sure which.
""",
    "roles": [
        {"company": "Fastway Logistics", "title": "Operations Manager",
         "start": (2019, 6), "end": None, "location": "Rotterdam",
         "summary": "Runs the Benelux fulfilment network.",
         "bullets": ["Network of 4 warehouses, 180 people"]},
    ],
    "achievements": [
        {"title": "Cut late deliveries from 9% to 3%", "role": 0,
         "context": "New slotting rules and a daily exceptions stand-up",
         "metric": "9% → 3% late deliveries", "skills": ["Operations"], "days_ago": 4},
        {"title": "Opened the Antwerp hub", "role": 0, "context": None,
         "metric": None, "skills": ["Project management"], "days_ago": 40},
    ],
    "positioning": (
        "I make messy operations predictable — and I want to do it where the "
        "mission matters as much as the margin."
    ),
    "career_brief": """# Career Direction Brief — Tom Reyes

## Direction
Operations or strategy roles in mission-driven organisations: climate
logistics, food distribution, health supply chains.

## What you bring
Eight years making a large physical network reliable. Comfortable with
numbers, better with people.

## Open questions
Strategy vs. hands-on operations. Two conversations planned to test it.
""",
    "master_cv": ("slot_1", "Operations lead", """# Tom Reyes
Rotterdam

## Experience
**Operations Manager — Fastway Logistics** · 2019 – present
- Cut late deliveries from 9% to 3% across four warehouses
- Opened the Antwerp hub on time and under budget
"""),
    "jobs": [
        {"title": "Operations Lead", "company": "GreenRoute", "status": "to_assess",
         "applied_days_ago": None, "cv": None, "letter": None, "fit": None},
    ],
    "share": {"share_profile": True, "share_strategy": True, "share_search": True},
    "coach_reviewed_days_ago": 7,
    "actions": [
        ("Have coffee with two people in climate logistics", 10, None),
    ],
}

PRIYA = {
    "key": "priya",
    "email": addr("priya.shah"),
    "first_name": "Priya",
    "last_name": "Shah",
    "label": "Client — Priya Shah (just started)",
    "career_base": """# Priya Shah

Five years as a data analyst in retail banking. Curious about product
analytics, unsure whether to stay in finance.
""",
    "roles": [
        {"company": "Meridian Bank", "title": "Data Analyst",
         "start": (2020, 9), "end": None, "location": "Milan",
         "summary": "Credit-risk reporting.", "bullets": []},
    ],
    "achievements": [],
    "positioning": None,
    "career_brief": None,
    "master_cv": None,
    "jobs": [],
    "share": {"share_profile": True, "share_strategy": False, "share_search": False},
    "coach_reviewed_days_ago": None,
    "actions": [],
}

ALEX = {
    "key": "alex",
    "email": addr("alex.morgan"),
    "first_name": "Alex",
    "last_name": "Morgan",
    "label": "Job seeker — Alex Morgan (no coach; also the company demo)",
    "career_base": """# Alex Morgan

Customer success lead, six years in HR software. Being made redundant in a
restructuring; looking for a customer success or account management role.
""",
    "roles": [
        {"company": "Peoplesoft Cloud", "title": "Customer Success Lead",
         "start": (2019, 2), "end": None, "location": "Remote",
         "summary": "Portfolio of 40 enterprise accounts.",
         "bullets": ["Net revenue retention 112%"]},
    ],
    "achievements": [
        {"title": "Kept net revenue retention at 112%", "role": 0,
         "context": "Across a portfolio of 40 enterprise accounts",
         "metric": "112% NRR", "skills": ["Account management"], "days_ago": 6},
    ],
    "positioning": "I keep enterprise customers long enough for them to grow.",
    "career_brief": None,
    "master_cv": ("slot_1", "Customer success", """# Alex Morgan

## Experience
**Customer Success Lead — Peoplesoft Cloud** · 2019 – present
- Kept net revenue retention at 112% across 40 enterprise accounts
"""),
    "jobs": [
        {"title": "Customer Success Manager", "company": "Acme HR", "status": "applied",
         "applied_days_ago": 2, "cv": None, "letter": None, "fit": 74},
    ],
    "share": None,
    "coach_reviewed_days_ago": None,
    "actions": [],
}

CLIENTS = (MAYA, TOM, PRIYA)
PEOPLE = (COACH, MAYA, TOM, PRIYA, ALEX)
