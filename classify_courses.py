"""Classify each course into a PSD/WA-SBE credit type and compute HS credit value.

Rules:
  * 100+ level course → HS credits = quarter_credits / 5
  * Sub-100 level course → flagged for Fresh Start (Open Doors) discussion; HS value left null
  * Variable-credit courses (e.g. ABE20) → HS min/max
Credit types follow WA SBE 24-credit framework (subdivided per the Director of Research and Assessment's spec).

CLI:
  python classify_courses.py                  # reclassify the merged dataset in place
  python classify_courses.py path/to/in.json [path/to/out.json]
"""
import json
import re
import sys
from pathlib import Path

from parsers.base import parse_contact_hours

SRC = Path("ctc-courses-classified.json")  # merged dataset (default)
OUT = Path("ctc-courses-classified.json")

# ----- Credit type taxonomy -----
# Per WA SBE + the Director of Research and Assessment's clarifications.
TYPES = [
    "ELA",
    "Math",
    "Science (Lab)",
    "Science (Non-Lab)",
    "Social Studies - US History",
    "Social Studies - World History",
    "Social Studies - Washington State History",
    "Social Studies - Civics",
    "Social Studies - Elective",
    "Fine & Performing Arts",
    "World Language",
    "Health",
    "PE / Fitness",
    "CTE",
    "Elective",
]

# ----- Prefix → credit-type mapping (universal across colleges) -----
# The 5-tier resolution precedence (most specific wins):
#   1. SPECIFIC_OVERRIDES[(institution, code)]
#   2. COMMON_COURSE_OVERRIDES[common_code]       (any college, &-prefix only)
#   3. PREFIX_DIRECT_BY_INSTITUTION[institution][prefix]
#   4. PREFIX_DIRECT_UNIVERSAL[prefix]            (was PREFIX_DIRECT)
#   5. fallback Elective with low confidence
PREFIX_DIRECT_UNIVERSAL = {
    # Core academic
    "ENGL":  ("ELA",                 0.95, []),
    "ENGLC": ("ELA",                 0.85, ["Co-req for ENGL&101 — sub-100"]),
    "WRITE": ("ELA",                 0.85, []),
    "MATH":  ("Math",                0.95, []),

    # Social Studies (default; HIST/POLS get refined below)
    "HIST":  ("Social Studies - Elective", 0.70, ["Refine into US/World History"]),
    "POLS":  ("Social Studies - Elective", 0.70, ["Refine into Civics for POLS&202"]),
    "ECON":  ("Social Studies - Elective", 0.90, []),
    "ANTH":  ("Social Studies - Elective", 0.90, []),
    "SOC":   ("Social Studies - Elective", 0.90, []),
    "PSYC":  ("Social Studies - Elective", 0.85, []),
    "GEOG":  ("Social Studies - Elective", 0.85, []),

    # Communication Studies → WA allows Public Speaking (CMST&220) to satisfy 1 ELA credit
    "CMST":  ("Elective",            0.70, ["CMST&220 may substitute for ELA per OSPI; review"]),

    # Sciences (lab vs non-lab decided by components)
    "BIOL":  ("Science (Lab)",       0.95, []),
    "CHEM":  ("Science (Lab)",       0.95, []),
    "PHYS":  ("Science (Lab)",       0.95, []),
    "GEOL":  ("Science (Lab)",       0.95, []),
    "ENVS":  ("Science (Lab)",       0.95, []),
    "OCEA":  ("Science (Lab)",       0.95, []),
    "ASTR":  ("Science (Lab)",       0.95, []),
    "BOT":   ("Science (Lab)",       0.90, []),
    "ATMS":  ("Science (Lab)",       0.90, []),
    "SCI":   ("Science (Non-Lab)",   0.70, ["Generic SCI prefix — review"]),
    "NUTR":  ("Science (Non-Lab)",   0.75, ["Nutrition — may count as Science or Health"]),

    # Engineering → typically not Science for HS; OSPI guidance varies
    "ENGR":  ("CTE",                 0.60, ["WA OSPI: Engineering may count as Math/Science equivalency; review"]),

    # Arts
    "ART":   ("Fine & Performing Arts", 0.95, []),
    "MUSC":  ("Fine & Performing Arts", 0.95, []),
    "HUM":   ("Fine & Performing Arts", 0.75, ["Humanities — review for Arts vs Elective"]),

    # World languages — ASL would go here if TCC offered it (currently not in catalog)
    "SPAN":  ("World Language",      0.95, []),
    "FREN":  ("World Language",      0.95, []),
    "JAPN":  ("World Language",      0.95, []),
    "CHIN":  ("World Language",      0.95, []),
    "GER":   ("World Language",      0.95, []),
    "ASL":   ("World Language",      0.95, []),

    # PE / Health
    "PE":    ("PE / Fitness",        0.95, []),
    "PHED":  ("PE / Fitness",        0.95, []),
    # NOTE: CHP / CHPM / CHRC are TCC-specific Community Health prefixes.
    # The OSPI-standards audit (2026-05-29) showed they're workforce-track,
    # not K-12 personal health literacy. Moved to PREFIX_DIRECT_BY_INSTITUTION["tcc"]
    # with CTE default. Other colleges using these prefixes would need their
    # own rules added.

    # CTE (flag every CTE entry — WA state CTE alignment rules need review)
    "ACCT":  ("CTE", 0.85, ["CTE — WA state CTE crosswalk review"]),
    "BUS":   ("CTE", 0.85, ["CTE — WA state CTE crosswalk review"]),
    "CS":    ("CTE", 0.85, ["CTE — programming, NOT a World Language"]),
    "IT":    ("CTE", 0.85, ["CTE — programming/IT, NOT a World Language"]),
    "ITC":   ("CTE", 0.85, ["CTE — IT"]),
    "CU":    ("CTE", 0.85, ["CTE — Computer User"]),
    "HIM":   ("CTE", 0.85, ["CTE — Health Information Management"]),
    "HIT":   ("CTE", 0.85, ["CTE — Health Information Technology"]),
    "NAC":   ("CTE", 0.85, ["CTE — Nursing Assistant Certified"]),
    "NURS":  ("CTE", 0.85, ["CTE — Nursing"]),
    "EMS":   ("CTE", 0.85, ["CTE — Emergency Medical Services"]),
    "CT":    ("CTE", 0.85, ["CTE — Computed Tomography"]),
    "DMS":   ("CTE", 0.85, ["CTE — Diagnostic Medical Sonography"]),
    "RS":    ("CTE", 0.85, ["CTE — Radiologic Science"]),
    "RC":    ("CTE", 0.85, ["CTE — Respiratory Care"]),
    "MO":    ("CTE", 0.85, ["CTE — Medical Office"]),
    "PLST":  ("CTE", 0.85, ["CTE — Paralegal Studies"]),
    "ECED":  ("CTE", 0.85, ["CTE — Early Childhood Education"]),
    "ECE":   ("CTE", 0.85, ["CTE — Early Childhood Education"]),
    "HFL":   ("CTE", 0.85, ["CTE — Home & Family Life"]),
    "LOG":   ("CTE", 0.80, ["CTE — Logistics"]),
    "AH":    ("CTE", 0.80, ["CTE — Allied Health intro"]),

    # Adult/Basic Ed & Fresh Start → leave as Elective (and flagged by sub-100 rule)
    "ABE":   ("Elective", 0.60, ["Adult Basic Ed — Fresh Start program; HS credit unclear"]),
    "ELA":   ("ELA",      0.70, ["English Language Acquisition — sub-100; review"]),
    "EAP":   ("ELA",      0.70, ["English for Academic Purposes — sub-100; review"]),
    "FRSH":  ("Elective", 0.60, ["Fresh Start program"]),
    "IBEST": ("Elective", 0.60, ["Integrated Basic Education Skills Training"]),

    # Misc → Elective
    "HD":    ("Elective", 0.80, []),
    "HUMDV": ("Elective", 0.75, []),
    "HSP":   ("Elective", 0.80, ["Human Services"]),
    "COL":   ("Elective", 0.90, ["College success — typically elective"]),
    "EDUC":  ("Elective", 0.85, ["Education — review for CTE alignment"]),
    "LS":    ("Elective", 0.80, ["Library Science"]),
    "SOCSC": ("Social Studies - Elective", 0.75, []),
    "PHIL":  ("Elective", 0.75, ["Philosophy — may count as ELA or Elective"]),
}

# ----- Per-institution prefix overrides -----
# Use this when a college's local prefix means something different from the
# universal-prefix default. Populated as concrete conflicts emerge through
# decision-making and audit workflows.
_PFX_FLAG = ["Prefix mapping — manual review 2026-06"]
PREFIX_DIRECT_BY_INSTITUTION: dict[str, dict[str, tuple]] = {
    "tcc": {
        # OSPI-standards audit (2026-05-29) confirmed these are workforce/
        # professional-track programs, not K-12 personal health literacy.
        "CHP":  ("CTE", 0.75, ["Community Health — OSPI audit reclassified from Health; verify per-course"]),
        "CHPM": ("CTE", 0.80, ["Community Health Promotion / EMS — workforce track"]),
        "CHRC": ("CTE", 0.85, ["Community Health Resource Coordination — workforce track"]),
    },
    # Prefix mappings from the 2026-06 manual classification review of all six
    # colleges. Confidence 0.85; see prefix-decisions.txt for the source decisions.
    "olympic": {
        "BSTEC": ("CTE", 0.85, _PFX_FLAG),
        "COS":   ("CTE", 0.85, _PFX_FLAG),
        "CIS":   ("CTE", 0.85, _PFX_FLAG),
        "FILM":  ("CTE", 0.85, _PFX_FLAG),
        "NURSE": ("CTE", 0.85, _PFX_FLAG),
        "PEFSP": ("PE / Fitness", 0.85, _PFX_FLAG),
        "MEDA":  ("CTE", 0.85, _PFX_FLAG),
        "RADT":  ("CTE", 0.85, _PFX_FLAG),
        "ELECT": ("CTE", 0.85, _PFX_FLAG),
        "IE":    ("ELA", 0.85, _PFX_FLAG),
        "PTA":   ("CTE", 0.85, _PFX_FLAG),
        "EM":    ("CTE", 0.85, _PFX_FLAG),
        "PNURS": ("CTE", 0.85, _PFX_FLAG),
        "VLBSN": ("CTE", 0.85, _PFX_FLAG),
        "TSABE": ("Elective", 0.85, _PFX_FLAG),
        "ADESL": ("Elective", 0.85, _PFX_FLAG),
        "CULIN": ("CTE", 0.85, _PFX_FLAG),
        "IS":    ("CTE", 0.85, _PFX_FLAG),
        "WELD":  ("CTE", 0.85, _PFX_FLAG),
        "ASUDP": ("CTE", 0.85, _PFX_FLAG),
        "INTRN": ("CTE", 0.85, _PFX_FLAG),
        "AEGS":  ("Social Studies - Elective", 0.85, _PFX_FLAG),
        "BNURS": ("CTE", 0.85, _PFX_FLAG),
        "ST":    ("CTE", 0.85, _PFX_FLAG),
        "BH":    ("CTE", 0.85, _PFX_FLAG),
        "HUMAN": ("Social Studies - Elective", 0.85, _PFX_FLAG),
        "LBM":   ("CTE", 0.85, _PFX_FLAG),
        "HS":    ("CTE", 0.85, _PFX_FLAG),
    },
    "greenriver": {
        "BTAC":   ("CTE", 0.85, _PFX_FLAG),
        "ELL":    ("ELA", 0.85, _PFX_FLAG),
        "AVIA":   ("CTE", 0.85, _PFX_FLAG),
        "NATRS":  ("Science (Lab)", 0.85, _PFX_FLAG),
        "CRC":    ("Elective", 0.85, _PFX_FLAG),
        "OTA":    ("CTE", 0.85, _PFX_FLAG),
        "PTA":    ("CTE", 0.85, _PFX_FLAG),
        "TS":     ("Elective", 0.85, _PFX_FLAG),
        "BNURSE": ("CTE", 0.85, _PFX_FLAG),
        "JOURN":  ("CTE", 0.85, _PFX_FLAG),
        "MGMT":   ("CTE", 0.85, _PFX_FLAG),
        "SDEV":   ("CTE", 0.85, _PFX_FLAG),
        "CJ":     ("CTE", 0.85, _PFX_FLAG),
        "DRMA":   ("Fine & Performing Arts", 0.85, _PFX_FLAG),
        "PNURSE": ("CTE", 0.85, _PFX_FLAG),
        "ATECH":  ("CTE", 0.85, _PFX_FLAG),
        "MFG":    ("CTE", 0.85, _PFX_FLAG),
        "CARP":   ("CTE", 0.85, _PFX_FLAG),
        "FLT":    ("CTE", 0.85, _PFX_FLAG),
        "WELD":   ("CTE", 0.85, _PFX_FLAG),
    },
    "pierce": {
        "DHYG":  ("CTE", 0.85, _PFX_FLAG),
        "BTECA": ("CTE", 0.85, _PFX_FLAG),
        "EM":    ("CTE", 0.85, _PFX_FLAG),
        "VT":    ("CTE", 0.85, _PFX_FLAG),
        "MNGT":  ("CTE", 0.85, _PFX_FLAG),
        "FSLM":  ("CTE", 0.85, _PFX_FLAG),
        "CIS":   ("CTE", 0.85, _PFX_FLAG),
        "PCADE": ("Elective", 0.85, _PFX_FLAG),
        "CONST": ("CTE", 0.85, _PFX_FLAG),
        "PCADA": ("Elective", 0.85, _PFX_FLAG),
        "CJ":    ("CTE", 0.85, _PFX_FLAG),
        "CNE":   ("CTE", 0.85, _PFX_FLAG),
        "KINS":  ("CTE", 0.85, _PFX_FLAG),
        "DDSGN": ("CTE", 0.85, _PFX_FLAG),
        "ESL":   ("ELA", 0.85, _PFX_FLAG),
    },
    "cloverpark": {
        "MEC":   ("CTE", 0.85, _PFX_FLAG),
        "DSN":   ("CTE", 0.85, _PFX_FLAG),
        "AVP":   ("CTE", 0.85, _PFX_FLAG),
        "AMT":   ("CTE", 0.85, _PFX_FLAG),
        "CONST": ("CTE", 0.85, _PFX_FLAG),
        "MET":   ("CTE", 0.85, _PFX_FLAG),
        "NOS":   ("CTE", 0.85, _PFX_FLAG),
        "UPH":   ("CTE", 0.85, _PFX_FLAG),
        "ENV":   ("Science (Non-Lab)", 0.85, _PFX_FLAG),
        "WLD":   ("CTE", 0.85, _PFX_FLAG),
        "DED":   ("CTE", 0.85, _PFX_FLAG),
        "ES":    ("CTE", 0.85, _PFX_FLAG),
        "COSMO": ("CTE", 0.85, _PFX_FLAG),
        "LINE":  ("CTE", 0.85, _PFX_FLAG),
        "GTC":   ("CTE", 0.85, _PFX_FLAG),
        "SURG":  ("CTE", 0.85, _PFX_FLAG),
        "CPW":   ("CTE", 0.85, _PFX_FLAG),
        "MASST": ("CTE", 0.85, _PFX_FLAG),
        "ARC":   ("CTE", 0.85, _PFX_FLAG),
        "HS":    ("CTE", 0.85, _PFX_FLAG),
        "HAC":   ("CTE", 0.85, _PFX_FLAG),
        "AUT":   ("CTE", 0.85, _PFX_FLAG),
        "DAS":   ("CTE", 0.85, _PFX_FLAG),
        "NDT":   ("CTE", 0.85, _PFX_FLAG),
        "ACT":   ("CTE", 0.85, _PFX_FLAG),
        "CUL":   ("CTE", 0.85, _PFX_FLAG),
        "RBM":   ("CTE", 0.85, _PFX_FLAG),
        "ACTG":  ("CTE", 0.85, _PFX_FLAG),
        "EFS":   ("CTE", 0.85, _PFX_FLAG),
        "MAP":   ("CTE", 0.85, _PFX_FLAG),
        "PT":    ("CTE", 0.85, _PFX_FLAG),
        "ARCF":  ("CTE", 0.85, _PFX_FLAG),
    },
    "bates": {
        "WELD":  ("CTE", 0.85, _PFX_FLAG),
        "DNTU":  ("CTE", 0.85, _PFX_FLAG),
        "FIRES": ("CTE", 0.85, _PFX_FLAG),
        "DENLB": ("CTE", 0.85, _PFX_FLAG),
        "ARWC":  ("CTE", 0.85, _PFX_FLAG),
        "AUTOM": ("CTE", 0.85, _PFX_FLAG),
        "ELCON": ("CTE", 0.85, _PFX_FLAG),
        "HVAC":  ("CTE", 0.85, _PFX_FLAG),
        "SHME":  ("CTE", 0.85, _PFX_FLAG),
        "DIESL": ("CTE", 0.85, _PFX_FLAG),
        "EEST":  ("CTE", 0.85, _PFX_FLAG),
        "AUTOB": ("CTE", 0.85, _PFX_FLAG),
        "BROAD": ("CTE", 0.85, _PFX_FLAG),
        "CARTS": ("CTE", 0.85, _PFX_FLAG),
        "AMA":   ("CTE", 0.85, _PFX_FLAG),
        "CVT":   ("CTE", 0.85, _PFX_FLAG),
        "CARPT": ("CTE", 0.85, _PFX_FLAG),
        "FACM":  ("CTE", 0.85, _PFX_FLAG),
        "ECS":   ("CTE", 0.85, _PFX_FLAG),
        "OTA":   ("CTE", 0.85, _PFX_FLAG),
        "PLMB":  ("CTE", 0.85, _PFX_FLAG),
        "REFR":  ("CTE", 0.85, _PFX_FLAG),
        "STMF":  ("CTE", 0.85, _PFX_FLAG),
        "BMST":  ("CTE", 0.85, _PFX_FLAG),
        "DIGIT": ("CTE", 0.85, _PFX_FLAG),
        "MRI":   ("CTE", 0.85, _PFX_FLAG),
        "POW":   ("CTE", 0.85, _PFX_FLAG),
        "TRON":  ("CTE", 0.85, _PFX_FLAG),
        "ESL":   ("ELA", 0.85, _PFX_FLAG),
        "MET":   ("CTE", 0.85, _PFX_FLAG),
        "CSPS":  ("CTE", 0.85, _PFX_FLAG),
        "DNTA":  ("CTE", 0.85, _PFX_FLAG),
        "MACH":  ("CTE", 0.85, _PFX_FLAG),
        "PNUR":  ("CTE", 0.85, _PFX_FLAG),
        "CEET":  ("CTE", 0.85, _PFX_FLAG),
        "ETRIC": ("CTE", 0.85, _PFX_FLAG),
        "INFO":  ("CTE", 0.85, _PFX_FLAG),
        "SOFT":  ("CTE", 0.85, _PFX_FLAG),
    },
}


# ----- Common Course Number overrides -----
# WA Common Course Numbers (`&`-suffix prefixes) are statewide-equivalent.
# Decisions about a CCN apply at every college that offers it.
COMMON_COURSE_OVERRIDES = {
    "HIST&126": ("Social Studies - World History", 0.95, []),
    "HIST&127": ("Social Studies - World History", 0.95, []),
    "HIST&128": ("Social Studies - World History", 0.95, []),
    "HIST&136": ("Social Studies - US History", 0.95, []),
    "HIST&137": ("Social Studies - US History", 0.95, []),
    "HIST&138": ("Social Studies - US History", 0.95, []),
    "HIST&146": ("Social Studies - US History", 0.95, []),
    "HIST&147": ("Social Studies - US History", 0.95, []),
    "HIST&148": ("Social Studies - US History", 0.95, []),
    "HIST&214": ("Social Studies - Washington State History", 0.95, ["Pacific NW History — satisfies WA State History"]),
    "HIST&215": ("Social Studies - US History", 0.85, []),
    "HIST&219": ("Social Studies - US History", 0.85, []),
    "HIST&220": ("Social Studies - US History", 0.85, []),
    "POLS&101": ("Social Studies - Civics", 0.85, ["Intro Political Science — may count as Civics or SS"]),
    "POLS&202": ("Social Studies - Civics", 0.95, ["US Government — Civics"]),
    "POLS&201": ("Social Studies - Elective", 0.85, []),
    "POLS&203": ("Social Studies - Elective", 0.85, []),
    "CMST&101": ("ELA", 0.75, ["Intro to Communication — decided ELA at every college offering it (2026-06-11)"]),
    "CMST&210": ("ELA", 0.75, ["Interpersonal Communication — ELA at every college (2026-09-01)"]),
    "CMST&220": ("ELA", 0.75, ["Public Speaking — WA OSPI allows substitute for 1 ELA credit"]),
    "CMST&230": ("ELA", 0.75, ["Small Group Communication — ELA at every college (2026-09-01)"]),
    "CMST&240": ("ELA", 0.75, ["Argumentation — ELA at every college (2026-09-01)"]),
    "ANTH&205": ("Science (Non-Lab)", 0.85, ["Biological Anthropology — natural-science content; also carries SS Elective"]),
    "DRMA&101": ("Fine & Performing Arts", 0.90, ["Intro to Theatre — Fine & Performing Arts"]),
    "NUTR&101": ("Health", 0.85, ["Nutrition — Health primary, Science (Non-Lab) secondary (2026-09-01)"]),
    # Statewide answers for CCNs that Bates joined the dataset with on 2026-09-02.
    # Bates publishes no contact hours for these, so without an override its
    # records fall to the generic prefix rule and diverge from the other five
    # colleges. Each value below is what every other college already resolves to.
    "BIOL&241": ("Science (Lab)", 0.90, ["Human Anatomy & Physiology I — lab course at all five other colleges"]),
    "BIOL&242": ("Science (Lab)", 0.90, ["Human Anatomy & Physiology II — lab course at all five other colleges"]),
    "CMST&102": ("ELA", 0.75, ["Intro to Mass Media — decided ELA at every other college"]),
    "EDUC&115": ("CTE", 0.85, ["Child Development — decided CTE at every other college"]),
    "EDUC&130": ("CTE", 0.85, ["Guiding Behavior — decided CTE at every other college"]),
    "EDUC&136": ("CTE", 0.85, ["School-Age Care — decided CTE at every other college"]),
    "EDUC&150": ("CTE", 0.85, ["Child, Family and Community — decided CTE at every other college"]),
    "EDUC&204": ("CTE", 0.85, ["Inclusive Education / Exceptional Child — decided CTE at every other college"]),
    # Statewide answers for CCNs that TCC joined the dataset with on 2026-09-02
    # when it moved from the PDF to the live Coursedog catalog.
    "EDUC&240": ("CTE", 0.85, ["Diversity in Education — decided CTE at every other college"]),
    "ENVS&101": ("Science (Lab)", 0.90, ["Intro Environmental Science — lab course at Olympic and Pierce"]),
    # Engineering CCNs normalized across colleges (2026-09-01). ENGR&204 carries a
    # lab at every college that publishes components (6 credits, Lecture + Lab);
    # ENGR&215/224 are 5-credit lecture-only.
    "ENGR&204": ("Science (Lab)", 0.85, ["Electrical Circuits — lecture + lab"]),
    "ENGR&215": ("Science (Non-Lab)", 0.85, ["Dynamics — lecture only"]),
    "ENGR&224": ("Science (Non-Lab)", 0.85, ["Thermodynamics — lecture only"]),
    "ENGR&225": ("Elective", 0.70, ["Mechanics of Materials — Engineering"]),
    "CS&141": ("CTE", 0.85, ["Computer Science I — CTE primary, Math secondary"]),
}


# ----- Course-specific overrides (institution-aware) -----
# Keyed by (institution, code). For local-prefix courses unique to one college.
SPECIFIC_OVERRIDES: dict[tuple[str, str], tuple] = {
    ("tcc", "HIST210"):  ("Social Studies - World History", 0.85, []),
    ("tcc", "HIST211"):  ("Social Studies - World History", 0.85, []),
    ("tcc", "HIST230"):  ("Social Studies - World History", 0.85, []),
    ("tcc", "HIST224"):  ("Social Studies - US History", 0.85, []),
    ("tcc", "HIST231"):  ("Social Studies - US History", 0.80, []),
    ("tcc", "HIST240"):  ("Social Studies - US History", 0.80, []),
    ("tcc", "HIST244"):  ("Social Studies - US History", 0.80, []),

    # Bates high-school-completion Social Studies. The generic HIST/GOVT prefix
    # rules leave these as SS Elective / Elective; the courses are the specific
    # subject areas by title. Decided 2026-06-11.
    ("bates", "HIST90"):  ("Social Studies - US History", 0.90, []),
    ("bates", "HIST92"):  ("Social Studies - US History", 0.90, []),
    ("bates", "HIST96"):  ("Social Studies - Washington State History", 0.90, []),
    ("bates", "GOVT95"):  ("Social Studies - Civics", 0.90, []),

    # Clover Park local math prefix (MAT, distinct from the transfer MATH&
    # sequence). Only the two courses on the PSD equivalency worksheet are
    # promoted to Math; the rest of the MAT prefix stays Elective pending
    # review. Decided 2026-06-11.
    ("cloverpark", "MAT99"):   ("Math", 0.85, []),
    ("cloverpark", "MAT103"):  ("Math", 0.85, []),

    # Olympic Digital Media Arts. DMA136/DMA236 (photography) were already
    # decided Fine & Performing Arts; the Photoshop pair matches them.
    # Decided 2026-09-01.
    ("olympic", "DMA120"):  ("Fine & Performing Arts", 0.85, []),
    ("olympic", "DMA220"):  ("Fine & Performing Arts", 0.85, []),

    # CCFE (College & Career / Financial Education) row on the PSD equivalency
    # worksheet. PSD counts these under the existing Career & Technical credit
    # type rather than a separate CCFE category. Only the courses the worksheet
    # actually names are promoted — the rest of the COLL / HD college-success
    # prefixes stay Elective. Decided 2026-09-02.
    ("olympic", "COLL133"): ("CTE", 0.85, ["CCFE — Running Start and Beyond"]),
    ("tcc", "COL101"):      ("CTE", 0.85, ["CCFE — College 101"]),
}


# ----- Secondary credit types -----
# Universal (keyed by &-CCN) and per-institution (keyed by (inst, code)).
SECONDARY_TYPES_COMMON: dict[str, list[str]] = {
    "BUS&201":  ["Social Studies - Elective"],                       # Business Law
    # ECON&201/202 CTE secondaries REMOVED 2026-05-29 — CTE audit found these are
    # academic-transfer Social Studies, not CTE. SS Elective is the primary.
    "ANTH&205": ["Social Studies - Elective"],                       # Biological Anthropology — dual science/SS
    "CS&141":   ["Math"],                                            # Computer Science I — CTE + Math
    "NUTR&101": ["Science (Non-Lab)"],                               # Nutrition — Health + college science
    "HIST&214": ["Social Studies - US History"],                     # Pacific NW also satisfies US Hist
    # NUTR&101 Health secondary REMOVED 2026-05-29 — Health audit found most
    # college nutrition courses lean college-science. Per-institution audit
    # decisions add Health back where appropriate.
    # CMST&220 CTE secondary REMOVED 2026-05-29 — CTE audit found Public Speaking
    # is general-ed ELA equivalent, not CTE pathway.
}
SECONDARY_TYPES_BY_INSTITUTION: dict[tuple[str, str], list[str]] = {
    # Clover Park digital-imaging courses stay CTE (graphic-technology program)
    # but also carry art credit per the PSD equivalency worksheet's ART row.
    # Decided 2026-09-01. "Digital Illustration" was renumbered GTC130 -> GTC131
    # in the 2026-2027 catalog; GTC130 no longer exists.
    ("cloverpark", "GTC131"): ["Fine & Performing Arts"],
    ("cloverpark", "GTC132"): ["Fine & Performing Arts"],
}

# Prefix-level secondaries (keyed by (institution, prefix)) — applies the dual
# credit type to every course under the prefix. From the 2026-06 review; the
# per-course audit (recommended_types) refines these where a specific course
# doesn't carry the academic content.
SECONDARY_TYPES_BY_PREFIX: dict[tuple[str, str], list[str]] = {
    ("olympic", "FILM"): ["Fine & Performing Arts"],
    ("greenriver", "AVIA"): ["Science (Non-Lab)"],
    ("pierce", "KINS"): ["Science (Non-Lab)"],
    ("bates", "MRI"): ["Science (Non-Lab)"],
}


def _resolve_primary(institution: str, code: str, is_common: bool, common_code):
    """Five-tier resolution. Returns (ctype, confidence, rule_flags, rule_label)."""
    # 1. SPECIFIC_OVERRIDES[(institution, code)]
    key = (institution, code)
    if key in SPECIFIC_OVERRIDES:
        ctype, conf, fl = SPECIFIC_OVERRIDES[key]
        return ctype, conf, fl, f"specific:{institution}:{code}"

    # 2. COMMON_COURSE_OVERRIDES[common_code]
    if is_common and common_code in COMMON_COURSE_OVERRIDES:
        ctype, conf, fl = COMMON_COURSE_OVERRIDES[common_code]
        return ctype, conf, fl, f"common-course:{common_code}"

    # 3. PREFIX_DIRECT_BY_INSTITUTION[institution][prefix]
    prefix_match = re.match(r"([A-Z]+)", code)
    prefix = prefix_match.group(1) if prefix_match else ""
    inst_map = PREFIX_DIRECT_BY_INSTITUTION.get(institution, {})
    if prefix in inst_map:
        ctype, conf, fl = inst_map[prefix]
        return ctype, conf, fl, f"prefix:{institution}:{prefix}"

    # 4. PREFIX_DIRECT_UNIVERSAL[prefix]
    if prefix in PREFIX_DIRECT_UNIVERSAL:
        ctype, conf, fl = PREFIX_DIRECT_UNIVERSAL[prefix]
        return ctype, conf, fl, f"prefix:{prefix}"

    # 5. fallback
    return "Elective", 0.30, [f"Unmapped prefix '{prefix}' — review"], "fallback"


def _resolve_secondaries(institution: str, code: str, is_common: bool, common_code, primary: str):
    secondaries = []
    if is_common and common_code in SECONDARY_TYPES_COMMON:
        secondaries.extend(SECONDARY_TYPES_COMMON[common_code])
    inst_secondaries = SECONDARY_TYPES_BY_INSTITUTION.get((institution, code), [])
    secondaries.extend(inst_secondaries)
    prefix_match = re.match(r"([A-Z]+)", code)
    prefix = prefix_match.group(1) if prefix_match else ""
    secondaries.extend(SECONDARY_TYPES_BY_PREFIX.get((institution, prefix), []))
    # Dedupe and drop primary
    seen = set()
    out = []
    for t in secondaries:
        if t != primary and t not in seen:
            seen.add(t)
            out.append(t)
    return out


# Title-based lab evidence, used only when a parser gives us no components.
# Matches "w/Lab", "w/ Lab", "with Lab" — not a bare trailing "Lab".
_LAB_TITLE_RE = re.compile(r"\bw/\s*lab|\bwith\s+lab", re.I)


def classify(course):
    code = course["code"]
    institution = course.get("institution", "tcc")
    is_common = course.get("is_common_course", False)
    common_code = course.get("common_code")
    # Carry through flags the ingest stage already attached (e.g. a record
    # retained from a prior scrape because the college unpublished the page).
    flags = list(course.get("review_flags") or [])

    # Level check
    num_match = re.match(r"[A-Z]+&?(\d+)", code)
    level = int(num_match.group(1)) if num_match else 0
    is_sub_100 = level < 100
    if is_sub_100:
        flags.append("Sub-100 — Fresh Start (Open Doors) review")

    # HS credit conversion (5 quarter credits = 1.0 HS credit)
    ct = course.get("credits_total")
    hs_credits = None
    if ct is None:
        hs_credits = None
    elif isinstance(ct, dict):
        hs_credits = {
            "min": round(ct["min"] / 5, 2),
            "max": round(ct["max"] / 5, 2),
        }
    else:
        hs_credits = round(ct / 5, 2)

    # 5-tier primary credit-type resolution
    ctype, conf, rule_flags, rule = _resolve_primary(institution, code, is_common, common_code)
    flags.extend(rule_flags)

    # Science lab/non-lab refinement: prefer structured components, fall back to
    # the title. Some catalogs (Clover Park / SmartCatalog) publish no component
    # breakdown at all, so a component-only test silently demoted every Clover
    # Park lab science to Non-Lab even when the title says "w/Lab". The title
    # pattern is deliberately narrow ("w/ Lab" / "with Lab") so a course merely
    # *named* "...Lab" (e.g. Bates MRI123 "Clinical Techniques Lab") is not
    # mistaken for a science lab. Only runs when the primary is already Science.
    if ctype.startswith("Science"):
        # Lab evidence, strongest first:
        #   1. An explicit "<Type> Contact Hours <N>" table in the description.
        #      Authoritative both ways — Pierce declares "Lab Contact Hours 0"
        #      for its lecture-only sections, and records scraped before
        #      parsers/base.py was hardened carry a phantom "Lab" component
        #      inferred from that very line. Re-deriving here corrects the
        #      existing dataset without a re-scrape.
        #   2. Stored components from the parser.
        #   3. A "w/ Lab" / "with Lab" title (catalogs that publish no
        #      components at all, e.g. Clover Park / SmartCatalog).
        #   4. Nothing at all: keep what an explicit CCN / course-specific
        #      override said rather than silently demoting it. Green River's
        #      ENGR&204 record has no components, no credits and no contact
        #      hours; every other college shows it as lecture + lab.
        declared = parse_contact_hours(course.get("description") or "")
        components = course.get("components", [])
        explicit = rule.startswith(("specific:", "common-course:"))
        if declared is not None:
            has_lab = declared.get("Lab", 0) > 0
        elif explicit:
            # An override naming Lab/Non-Lab is a deliberate statewide decision.
            # Only declared contact hours may overturn it — NOT the components
            # list, which for several catalogs is keyword-inferred from prose
            # and produces phantom entries (TCC's ENVS&101 infers "Field" and
            # nothing else, which would silently demote it to Non-Lab).
            has_lab = ctype == "Science (Lab)"
        elif components:
            has_lab = any("Lab" in c.get("type", "") for c in components)
        else:
            has_lab = bool(_LAB_TITLE_RE.search(course.get("title") or ""))
        ctype = "Science (Lab)" if has_lab else "Science (Non-Lab)"

    # Sub-100 World Language → not transferable as HS World Language unless review
    if is_sub_100 and ctype == "World Language":
        flags.append("Sub-100 World Language — verify HS credit eligibility")

    # Secondary credit types
    secondaries = _resolve_secondaries(institution, code, is_common, common_code, ctype)
    credit_types = [ctype, *secondaries]

    # classify() is run repeatedly over its own output (classify_courses.py
    # reads and rewrites ctc-courses-classified.json in place), and it now
    # inherits ingest-stage flags from the incoming record. Without a dedupe,
    # every rerun appends another copy of each rule flag. Order-preserving so
    # the first occurrence wins.
    flags = list(dict.fromkeys(flags))

    return {
        **course,
        "level": level,
        "is_sub_100": is_sub_100,
        "hs_credits": hs_credits,
        "credit_type": ctype,                 # deprecated alias
        "credit_types": credit_types,
        "primary_credit_type": ctype,
        "classification_rule": rule,
        "confidence": conf,
        "review_flags": flags,
    }


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else (src if src == SRC else src.with_name(src.stem + "-classified.json"))
    courses = json.loads(src.read_text())
    classified = [classify(c) for c in courses]
    out.write_text(json.dumps(classified, indent=2))
    print(f"Read {len(courses)} from {src}; wrote classified → {out}")

    # Summary
    from collections import Counter
    ct = Counter(c["credit_type"] for c in classified)
    print()
    print("Credit-type distribution:")
    for t in TYPES:
        n = ct.get(t, 0)
        print(f"  {n:>4}  {t}")
    other = {k: v for k, v in ct.items() if k not in TYPES}
    for k, v in other.items():
        print(f"  {v:>4}  {k}  (unexpected!)")

    sub_100 = sum(1 for c in classified if c["is_sub_100"])
    has_flags = sum(1 for c in classified if c["review_flags"])
    low_conf = sum(1 for c in classified if c["confidence"] < 0.70)
    print(f"\nSub-100 courses (Fresh Start review): {sub_100}")
    print(f"Courses with any review flag:         {has_flags}")
    print(f"Courses with confidence < 0.70:       {low_conf}")


if __name__ == "__main__":
    main()
