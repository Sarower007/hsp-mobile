"""Upobritti (PMEAT/HSP stipend) form: olmOCR text -> the form's fields.

olmOCR only transcribes a page (markdown, tables as HTML). These rules find the form's
labels in that text and take the value written next to them, the ticked box of each
choice, and the ticked option of economic-status questions 01-29.
Field names, question options and checks are the same as the Chrome extension
(HSP-Upobritti-Extension/lib/columns.js and lib/validate.js), so the JSON can be used there.
"""

from __future__ import annotations

import datetime as dt
import html
import re
import unicodedata

# ------------------------------------------------------------------ columns (from lib/columns.js)

COLUMNS = ["academic_year", "board_reg_no", "class", "section", "roll", "birth_reg_no", "student_dob", "student_name_bn",
           "student_name_en", "gender", "birth_place", "nationality", "religion", "father_nid", "father_dob", "father_name_bn",
           "father_name_en", "mother_nid", "mother_dob", "mother_name_bn", "mother_name_en", "guardian_type", "guardian_mobile",
           "guardian_occupation", "payment_holder", "payment_channel", "bank_name", "bank_branch", "account_holder", "account_no",
           "mobile_bank_name", "mobile_account_no", "perm_division", "perm_district", "perm_upazila", "perm_union", "perm_ward",
           "perm_village", "pres_division", "pres_district", "pres_upazila", "pres_union", "pres_ward", "pres_village",
           "institution_name", "eiin"] + [f"q{i:02d}" for i in range(1, 30)]

LABELS = {
    "academic_year": "শিক্ষাবর্ষ", "board_reg_no": "বোর্ড রেজি.", "class": "শ্রেণি", "section": "শাখা", "roll": "রোল",
    "birth_reg_no": "জন্ম নিবন্ধন নম্বর", "student_dob": "জন্ম তারিখ", "student_name_bn": "শিক্ষার্থীর নাম (বাংলা)",
    "student_name_en": "শিক্ষার্থীর নাম (ইংরেজি)", "gender": "জেন্ডার", "birth_place": "জন্মস্থান", "nationality": "জাতীয়তা",
    "religion": "ধর্ম", "father_nid": "পিতার NID", "father_dob": "পিতার জন্ম তারিখ", "father_name_bn": "পিতার নাম (বাংলা)",
    "father_name_en": "পিতার নাম (ইংরেজি)", "mother_nid": "মাতার NID", "mother_dob": "মাতার জন্ম তারিখ",
    "mother_name_bn": "মাতার নাম (বাংলা)", "mother_name_en": "মাতার নাম (ইংরেজি)", "guardian_type": "অভিভাবক",
    "guardian_mobile": "অভিভাবকের মোবাইল", "guardian_occupation": "অভিভাবকের পেশা", "payment_holder": "টাকা কার হিসাবে",
    "payment_channel": "পেমেন্ট মাধ্যম", "bank_name": "ব্যাংকের নাম", "bank_branch": "ব্যাংকের শাখা", "account_holder": "একাউন্টধারী",
    "account_no": "একাউন্ট নম্বর", "mobile_bank_name": "মোবাইল ব্যাংকিং", "mobile_account_no": "মোবাইল ব্যাংকিং নম্বর",
    "institution_name": "প্রতিষ্ঠানের নাম", "eiin": "EIIN",
}
for _p, _n in (("perm", "স্থায়ী"), ("pres", "বর্তমান")):
    for _k, _l in (("division", "বিভাগ"), ("district", "জেলা"), ("upazila", "উপজেলা/থানা"), ("union", "ইউনিয়ন/পৌরসভা"),
                   ("ward", "ওয়ার্ড"), ("village", "গ্রাম/বাসা")):
        LABELS[f"{_p}_{_k}"] = f"{_n} ঠিকানা: {_l}"

QUESTIONS = {
    "q01": ["পড়ালেখার খরচ কে বহন করে", ["পিতা", "মাতা", "অন্যান্য অভিভাবক"]],
    "q02": ["পিতা-মাতা কি জীবিত", ["দুই জনই জীবিত", "শুধু মা জীবিত", "শুধু বাবা জীবিত", "কেউ জীবিত নেই"]],
    "q03": ["পিতার শিক্ষাগত যোগ্যতা", ["নিরক্ষর", "প্রাথমিক", "মাধ্যমিক", "উচ্চ মাধ্যমিক", "স্নাতক ও তদূর্ধ্ব"]],
    "q04": ["মাতার শিক্ষাগত যোগ্যতা", ["নিরক্ষর", "প্রাথমিক", "মাধ্যমিক", "উচ্চ মাধ্যমিক", "স্নাতক ও তদূর্ধ্ব"]],
    "q05": ["কত জন ভাই/বোন পড়ে", ["১ জন", "২ জন", "২ জনের অধিক", "কেউ না"]],
    "q06": ["অন্য উৎস থেকে উপবৃত্তি পায়", ["হ্যাঁ", "না"]],
    "q07": ["আবেদনকারীর প্রতিবন্ধিতার কার্ড", ["হ্যাঁ", "না"]],
    "q08": ["আবেদনকারী দীর্ঘমেয়াদী রোগে ভুগছে", ["হ্যাঁ", "না"]],
    "q09": ["পিতা/মাতা/অভিভাবকের প্রতিবন্ধিতার কার্ড", ["হ্যাঁ", "না"]],
    "q10": ["পিতা/মাতা/অভিভাবক দীর্ঘমেয়াদী রোগে ভুগছেন", ["হ্যাঁ", "না"]],
    "q11": ["পরিবারের অন্য সদস্য রোগে ভুগছেন", ["হ্যাঁ", "না"]],
    "q12": ["পিতা/মাতা/অভিভাবকের পেশা", ["চাকুরি", "কৃষি", "ব্যবসা", "অন্যান্য", "কর্মহীন"]],
    "q13": ["বিদেশে কর্মরত", ["হ্যাঁ", "না"]],
    "q14": ["আয়ের উৎস কোথায়", ["শহরে", "গ্রামে"]],
    "q15": ["পরিবারের বার্ষিক আয়", ["১ লক্ষের নিম্নে", "১ লক্ষ থেকে ২ লক্ষ", "২ লক্ষ থেকে ৩ লক্ষ", "৩ লক্ষের অধিক"]],
    "q16": ["উপার্জনকারী সদস্য", ["০১ জন", "০২ জন", "০৩ জন", "০৩ জনের অধিক"]],
    "q17": ["পরিবারের সদস্য সংখ্যা", ["৩ জন", "৪ জন", "৫ জন", "৬ জন"]],
    "q18": ["শিক্ষা প্রতিষ্ঠানের এলাকা", ["পাহাড়ি", "হাওড়", "চর", "উপকূলীয়", "সমতল"]],
    "q19": ["ক্ষুদ্র নৃ-গোষ্ঠী", ["হ্যাঁ", "না"]],
    "q20": ["বসতঘরে কক্ষ", ["একটি", "দুইটি", "তিনটি", "তিনের অধিক"]],
    "q21": ["বসতঘরের ধরন", ["পাকা", "সেমিপাকা", "টিন", "কাঁচা"]],
    "q22": ["টয়লেটের ধরন", ["পাকা", "সেমি পাকা", "কাঁচা"]],
    "q23": ["ইলেকট্রনিক দ্রব্য", ["ল্যাপটপ/কম্পিউটার", "টিভি", "ফ্রিজ", "কোনটি না"]],
    "q24": ["খাবার পানির উৎস", ["সাপ্লাই", "টিউবওয়েল", "অন্যান্য উৎস"]],
    "q25": ["পরিবারের বার্ষিক ব্যয়", ["১ লক্ষের নিম্নে", "১ লক্ষ থেকে ২ লক্ষ", "২ লক্ষ থেকে ৩ লক্ষ", "৩ লক্ষের অধিক"]],
    "q26": ["জমির পরিমাণ", ["ভূমিহীন", "১-৫ শতাংশ", "৬-১০ শতাংশ", "১০ শতাংশের অধিক"]],
    "q27": ["ক্ষুদ্র ঋণ/কিস্তি", ["হ্যাঁ", "না"]],
    "q28": ["পিতা/মাতার কার্ড", ["ভিজিডি কার্ড", "ভিজিএফ কার্ড", "বয়স্ক ভাতার কার্ড", "বিধবা ভাতার কার্ড", "স্বামী পরিত্যক্তা কার্ড", "কোনো কার্ড নেই"]],
    "q29": ["বীর মুক্তিযোদ্ধার সন্তান", ["হ্যাঁ", "না"]],
}
for _q, (_t, _o) in QUESTIONS.items():
    LABELS[_q] = f"প্রশ্ন {_q[1:].translate(str.maketrans('0123456789', '০১২৩৪৫৬৭৮৯'))}: {_t}"

# ------------------------------------------------------------------ text helpers

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


def ascii_digits(s: str) -> str:
    return nfc(s).translate(BN_DIGITS)


def only_digits(s: str) -> str:
    return re.sub(r"\D", "", ascii_digits(s))


def R(p: str) -> re.Pattern:
    return re.compile(nfc(p), re.I)


# Marks olmOCR writes for a ticked / empty box
TICK = r"(?:☑|☒|✅|✓|✔|✗|✘|■|▣|⊠|⊗|●|◉|\[[xX✓✔✗]\]|\([xX✓✔]\))"
BOX = r"(?:☐|□|▢|○|◯|\[\s?\]|\(\s?\))"
TICK_RE, BOX_RE = R(TICK), R(BOX)

# ------------------------------------------------------------------ label -> column (same idea as filler.js columnFor)

FATHER, MOTHER, GUARD = R(r"পিতা|বাবা|father"), R(r"মাতা|\bমা\b|mother"), R(r"অভিভাবক|guardian")
PERM, PRES = R(r"স্থায়ী|permanent"), R(r"বর্তমান|present|mailing")
EDU = R(r"শিক্ষা প্রতিষ্ঠান|প্রতিষ্ঠানের|institution|school")
MFS = R(r"মোবাইল ব্যাংকিং|মোবাইল ব্যাংক|mobile bank|mfs|wallet|বিকাশ|নগদ|রকেট")
BANK = R(r"ব্যাংক হিসাব|ব্যাংক একাউন্ট|ব্যাংকের তথ্য|bank account|স্কুল ব্যাংকিং|এজেন্ট ব্যাংকিং")
STUDENT = R(r"শিক্ষার্থী|ছাত্র|ছাত্রী|আবেদনকারী|student|applicant")

Q_RE = [R(p) for p in (
    r"খরচ.*বহন", r"জীবিত", r"পিতার শিক্ষাগত", r"মাতার শিক্ষাগত", r"ভাই.*বোন", r"অন্য কোন.*উৎস.*উপবৃত্তি|অন্য উৎস",
    r"আবেদনকারীর.*প্রতিবন্ধ", r"আবেদনকারী.*(জন্মগত|দীর্ঘমেয়াদী)", r"অভিভাবকের.*প্রতিবন্ধ", r"অভিভাবক.*(জন্মগত|দীর্ঘমেয়াদী)",
    r"অন্য.*সদস্য.*রোগ", r"পেশা কি", r"বিদেশ", r"আয়ের উৎস", r"বার্ষিক আয়", r"উপার্জন", r"সদস্য সংখ্যা", r"কোন্? এলাকা|প্রতিষ্ঠানের এলাকা",
    r"নৃ.?গোষ্ঠী", r"কক্ষ", r"বসতঘর.*ধরন", r"টয়লেট", r"ইলেকট্র", r"খাবার পানি", r"বার্ষিক ব্যয়", r"জমি", r"ঋণ|কিস্তি",
    r"কার্ড আছে|ধরনের কার্ড|ভিজিডি|ভাতা", r"মুক্তিযোদ্ধা")]


def who_of(lab: str, sec: str) -> str:
    for text in (lab, sec):
        if FATHER.search(text):
            return "father"
        if MOTHER.search(text):
            return "mother"
        if GUARD.search(text):
            return "guardian"
        if STUDENT.search(text):
            return "student"
    return "student"


def addr_of(lab: str, sec: str) -> str | None:
    if PERM.search(lab):
        return "perm"
    if PRES.search(lab):
        return "pres"
    if PERM.search(sec):
        return "perm"
    if PRES.search(sec):
        return "pres"
    return None


def column_for(lab: str, sec: str, form: dict) -> str | None:
    L = nfc(lab).strip(" *_#.-:।")
    if not L or len(L) > 70:
        return None
    has = lambda p: R(p).search(L) is not None
    if has(r"eiin"):
        return "eiin"
    if has(r"শিক্ষাবর্ষ|সেশন|session|academic year"):
        return "academic_year"
    if has(r"বোর্ড|board"):
        return "board_reg_no"
    if has(r"জন্ম ?(নিবন্ধন|সনদ)|birth ?(reg|certificate)|brn") and not FATHER.search(L) and not MOTHER.search(L):
        return "birth_reg_no"
    if has(r"রোল|roll"):
        return "roll"
    if has(r"শ্রেণি|শ্রেণী|class"):
        return "class"
    if MFS.search(sec) and has(r"প্রতিষ্ঠান|ধরন|সেবা|ব্যাংকের নাম|^নাম$"):
        return "mobile_bank_name"
    if has(r"প্রতিষ্ঠানের নাম|বিদ্যালয়ের নাম|মাদ্রাসার নাম|institution name|school name"):
        return "institution_name"
    if has(r"একাউন্টধারী|হিসাবধারীর নাম|account holder|account name"):
        return "account_holder"
    if has(r"কার (নামে|হিসাবে)|হিসাবধারী|account owner"):
        return "payment_holder"
    if has(r"পেমেন্ট মাধ্যম|পেমেন্টের মাধ্যম|টাকা (গ্রহণ|উত্তোলন)ের মাধ্যম|payment (mode|type|method|channel)"):
        return "payment_channel"
    if MFS.search(L) and has(r"নম্বর|নং|number|\bno\b|একাউন্ট|হিসাব"):
        return "mobile_account_no"
    if MFS.search(L) and has(r"নাম|name|প্রতিষ্ঠান|provider|ধরন|সেবা"):
        return "mobile_bank_name"
    if has(r"ব্যাংকের নাম|bank name"):
        return "mobile_bank_name" if MFS.search(sec) else "bank_name"
    if has(r"শাখার নাম|branch") or (has(r"^শাখা$") and BANK.search(sec)):
        return "bank_branch"
    if has(r"একাউন্ট (নম্বর|নং)|হিসাব (নম্বর|নং)|account (no|number)"):
        return "mobile_account_no" if MFS.search(sec) else "account_no"
    if has(r"^শাখা$|^section$|সেকশন"):
        return "section"
    if has(r"অভিভাবক কে|অভিভাবকের ধরন|guardian type|সম্পর্ক"):
        return "guardian_type"
    if has(r"মোবাইল|mobile|phone|ফোন"):
        return "mobile_account_no" if MFS.search(sec) else "guardian_mobile"
    if has(r"পেশা|occupation|profession"):
        return None if who_of(L, sec) == "student" else "guardian_occupation"
    if has(r"জেন্ডার|লিঙ্গ|gender|\bsex\b"):
        return "gender"
    if has(r"ধর্ম|religion"):
        return "religion"
    if has(r"জন্মস্থান|birth ?place"):
        return "birth_place"
    if has(r"জাতীয়তা|nationality"):
        return "nationality"
    p = who_of(L, sec)
    if p == "guardian":
        p = "mother" if form.get("guardian_type") == "mother" else "father"
    if has(r"এনআইডি|\bnid\b|জাতীয় পরিচয়|national id"):
        return "mother_nid" if p == "mother" else "father_nid"
    if has(r"জন্ম ?তারিখ|date of birth|\bdob\b|birth ?date"):
        return "student_dob" if p == "student" else f"{p}_dob"
    if has(r"নাম|name"):
        lang = "en" if has(r"ইংরেজি|english|\(en\)|capital|in english|ইংরেজীতে|ইংরেজিতে") else "bn"
        if lang == "bn" and has(r"বাংলা"):
            lang = "bn"
        return f"{p}_name_{lang}"
    a = addr_of(L, sec)
    if a:
        if has(r"উপজেলা|থানা|upazila|thana"):
            return a + "_upazila"
        if has(r"জেলা|district|zila"):
            return a + "_district"
        if has(r"বিভাগ|division"):
            return a + "_division"
        if has(r"ইউনিয়ন|পৌরসভা|সিটি|union|municipal|pourashava"):
            return a + "_union"
        if has(r"ওয়ার্ড|ward"):
            return a + "_ward"
        if has(r"গ্রাম|বাসা|মহল্লা|রাস্তা|village|house|road|holding"):
            return a + "_village"
    return None


# ------------------------------------------------------------------ value cleaning

DIGIT_COLS = {"board_reg_no", "roll", "birth_reg_no", "father_nid", "mother_nid", "guardian_mobile", "mobile_account_no",
              "account_no", "eiin", "perm_ward", "pres_ward"}
DATE_COLS = {"student_dob", "father_dob", "mother_dob"}
CLASS_WORDS = {"প্রথম": 1, "দ্বিতীয়": 2, "তৃতীয়": 3, "চতুর্থ": 4, "পঞ্চম": 5, "ষষ্ঠ": 6, "সপ্তম": 7, "অষ্টম": 8, "নবম": 9,
               "দশম": 10, "একাদশ": 11, "দ্বাদশ": 12, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
CHOICES = {
    "gender": {"male": ["ছেলে", "ছাত্র", "পুরুষ", "male", "boy"], "female": ["মেয়ে", "ছাত্রী", "মহিলা", "নারী", "female", "girl"],
               "third": ["তৃতীয় লিঙ্গ", "হিজড়া", "third", "other"]},
    "guardian_type": {"father": ["পিতা", "বাবা", "father"], "mother": ["মাতা", "মা", "mother"], "other": ["অন্যান্য", "অন্য", "other"]},
    "payment_holder": {"father": ["পিতা", "বাবা", "father"], "mother": ["মাতা", "মা", "mother"],
                       "self": ["শিক্ষার্থী", "নিজ", "নিজের", "স্কুল ব্যাংকিং", "self", "student"]},
    "payment_channel": {"mobile": ["মোবাইল ব্যাংকিং", "মোবাইল", "mobile", "mfs"], "agent": ["এজেন্ট ব্যাংকিং", "এজেন্ট", "agent"],
                        "bank": ["ব্যাংক", "স্কুল ব্যাংকিং", "bank"]},
    "mobile_bank_name": {"bkash": ["বিকাশ", "bkash", "b-kash"], "nagad": ["নগদ", "nagad"], "rocket": ["রকেট", "rocket", "dbbl"],
                         "upay": ["উপায়", "upay"], "tap": ["ট্যাপ", "tap"]},
    "religion": {"ইসলাম": ["ইসলাম", "islam", "মুসলিম"], "হিন্দু": ["হিন্দু", "সনাতন", "hindu"], "বৌদ্ধ": ["বৌদ্ধ", "buddh"],
                 "খ্রিস্টান": ["খ্রিস্টান", "খ্রিষ্টান", "christian"]},
}


def pick_choice(col: str, value: str) -> str:
    """Ticked option if there are boxes, else the option word written there."""
    opts = CHOICES[col]
    flat = [(key, w) for key, words in opts.items() for w in sorted(words, key=len, reverse=True)]
    hit = ticked_option(value, [w for _, w in flat])
    if hit:
        return next(k for k, w in flat if w == hit)
    if BOX_RE.search(value) and not TICK_RE.search(value):
        return ""  # boxes printed, none ticked
    v = nfc(value).lower()
    best = None
    for key, w in flat:
        i = v.find(nfc(w).lower())
        if i >= 0 and (best is None or i < best[0]):
            best = (i, key)
    if best:
        return best[1]
    return value.strip() if col in ("mobile_bank_name", "religion") else ""


def clean(col: str, value: str) -> str:
    v = html.unescape(nfc(value)).strip(" \t*_|:।,;")
    v = re.sub(r"\s+", " ", v)
    if not v or re.fullmatch(r"[.\-_…\s]+", v):
        return ""
    if col in CHOICES:
        return pick_choice(col, v)
    if col in DIGIT_COLS:
        return only_digits(v)
    if col in DATE_COLS:
        return to_date(v)
    if col == "class":
        d = only_digits(v)
        if d:
            return str(int(d))
        for w, n in CLASS_WORDS.items():
            if nfc(w) in v.lower():
                return str(n)
        return ""
    if col == "academic_year":
        return only_digits(v)[:4]
    return v


def to_date(v: str) -> str:
    s = ascii_digits(v)
    m = re.search(r"(\d{1,2})\s*[/.\-\s]\s*(\d{1,2})\s*[/.\-\s]\s*(\d{4})", s)
    if not m:
        d = only_digits(s)
        if len(d) == 8:  # written in boxes: ddmmyyyy
            m = re.match(r"(\d\d)(\d\d)(\d{4})", d)
    if not m:
        return ""
    day, mon, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{day:02d}/{mon:02d}/{year}"


def ticked_option(text: str, options: list[str]) -> str:
    """The option next to a tick mark. Each mark belongs to the text after it ("☑ পিতা ☐ মাতা"),
    or to the text before it when the marks come after the options ("পিতা ☑ মাতা ☐")."""
    t = nfc(text)
    marks = [(m.start(), m.end(), bool(TICK_RE.fullmatch(m.group(0))))
             for m in re.finditer(TICK + "|" + BOX, t, flags=re.I)]
    if not any(tick for _, _, tick in marks):
        return ""
    opts = sorted({nfc(o) for o in options}, key=len, reverse=True)
    first_opt = min((m.start() for o in opts for m in re.finditer(re.escape(o), t, flags=re.I)), default=len(t))
    before = marks[0][0] <= first_opt  # marks are written before their options
    for i, (s0, e0, tick) in enumerate(marks):
        if not tick:
            continue
        if before:
            seg = t[e0: marks[i + 1][0] if i + 1 < len(marks) else len(t)]
        else:
            seg = t[marks[i - 1][1] if i else 0: s0]
        found = [(len(o), -seg.lower().find(o.lower()), o) for o in opts if o.lower() in seg.lower()]
        if found:
            hit = max(found)[2]
            return next(o for o in options if nfc(o) == hit)
    return ""


# ------------------------------------------------------------------ text -> lines of cells

def to_lines(text: str) -> list[list[str]]:
    """Each line as a list of cells (table rows keep their cells, other lines are one cell)."""
    text = nfc(text)

    def table(m):
        rows = []
        for tr in re.findall(r"<tr.*?</tr>", m.group(0), flags=re.S | re.I):
            cells = [re.sub(r"<[^>]+>", " ", c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, flags=re.S | re.I)]
            rows.append(" ‖ ".join(re.sub(r"\s+", " ", html.unescape(c)).strip() for c in cells))
        return "\n" + "\n".join(rows) + "\n"

    text = re.sub(r"<table.*?</table>", table, text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or re.fullmatch(r"\|?[\s:|-]+\|?", s):
            continue
        if s.startswith("|"):
            s = s.strip("|").replace("|", " ‖ ")
        s = re.sub(r"^\s*(?:[-*•]\s+|#+\s*)", "", s)
        out.append([c.strip() for c in s.split("‖")])
    return out


LABEL_WORD = R(r"পিতার|মাতার|শিক্ষার্থীর|অভিভাবকের|আবেদনকারীর|স্থায়ী|বর্তমান|জন্ম|মোবাইল|ব্যাংকের|একাউন্ট|হিসাব|বোর্ড|"
                r"জাতীয়|father'?s?|mother'?s?|student'?s?|date|of|bank|account|mobile|board")


def split_pairs(cell: str, sec: str, form: dict) -> list[tuple[str, str]]:
    """'শ্রেণি: ৬ষ্ঠ শাখা: ক রোল: ১২' -> [(শ্রেণি, ৬ষ্ঠ), (শাখা, ক), (রোল, ১২)]"""
    parts = re.split(r"\s*[:：]\s*", cell)
    if len(parts) < 2:
        return []
    pairs, label = [], parts[0]
    for i, part in enumerate(parts[1:], 1):
        if i == len(parts) - 1:
            pairs.append((label, part))
            break
        gap = re.split(r"\s{2,}|\t|,\s*|;\s*", part.strip())
        if len(gap) > 1 and column_for(gap[-1], sec, form):  # "ময়মনসিংহ সদর   ইউনিয়ন/পৌরসভা"
            pairs.append((label, " ".join(gap[:-1])))
            label = gap[-1]
            continue
        words = part.split()
        cut = None
        for j in range(len(words) - 1, 0, -1):  # shortest label at the end ...
            if column_for(" ".join(words[j:]), sec, form):
                cut = j
                break
        if cut is None:
            cut = len(words) - 1 if len(words) > 1 else len(words)
        while cut > 1 and LABEL_WORD.fullmatch(words[cut - 1]):  # ... with the words that belong to it ("পিতার নাম")
            cut -= 1
        pairs.append((label, " ".join(words[:cut])))
        label = " ".join(words[cut:])
    return pairs


# ------------------------------------------------------------------ the extraction

def extract(text: str) -> dict:
    """olmOCR text of one page -> {"page", "form": {column: value}, "found": [...]}."""
    form: dict[str, str] = {}
    lines = to_lines(text)
    sec = ""

    def put(col: str | None, raw: str):
        if not col or col in form:
            return
        v = clean(col, raw)
        if v:
            form[col] = v

    q_blocks: dict[str, str] = {}
    current_q = None
    for cells in lines:
        joined = " ".join(cells)
        # economic-status questions: "০১. ... ☑ পিতা ☐ মাতা" (options may continue on the next lines)
        m = re.match(r"^\(?\s*([0-9০-৯]{1,2})\s*[.।)]\s*(.*)", ascii_digits(cells[0]))
        if m and 1 <= int(m.group(1)) <= 29 and len(joined) > 6:
            n = int(m.group(1))
            q = f"q{n:02d}"
            if Q_RE[n - 1].search(joined) or not any(Q_RE[i].search(joined) for i in range(29)):
                current_q = q
            else:  # the number was misread: trust the question text
                current_q = next(f"q{i + 1:02d}" for i in range(29) if Q_RE[i].search(joined))
            q_blocks[current_q] = q_blocks.get(current_q, "") + " " + joined
            continue
        if current_q and not any(":" in c or "：" in c for c in cells) and (TICK_RE.search(joined) or BOX_RE.search(joined)) \
                and not any(column_for(c, sec, form) for c in cells):
            q_blocks[current_q] += " " + joined
            continue
        current_q = None

        # a heading (no value on the line) sets the section: পিতার তথ্য, স্থায়ী ঠিকানা, মোবাইল ব্যাংকিং ...
        if len(cells) == 1 and ":" not in joined and "：" not in joined and len(joined) < 60 and not TICK_RE.search(joined):
            if any(r.search(joined) for r in (FATHER, MOTHER, GUARD, PERM, PRES, MFS, BANK, STUDENT, EDU)):
                sec = joined

        i = 0
        while i < len(cells):
            c = cells[i]
            pairs = split_pairs(c, sec, form)
            if pairs:
                for lab, val in pairs:
                    put(column_for(lab, sec, form), val)
                i += 1
                continue
            col = column_for(c, sec, form)
            if col and i + 1 < len(cells) and not column_for(cells[i + 1], sec, form):
                vals, j = [], i + 1  # value cells; one digit per box cell gets joined
                while j < len(cells) and not column_for(cells[j], sec, form):
                    vals.append(cells[j])
                    j += 1
                if len(vals) > 1 and all(len(only_digits(v)) <= 2 and len(v) <= 3 for v in vals if v):
                    put(col, "".join(vals))
                else:
                    put(col, vals[0] if vals[0] else " ".join(vals))
                i = j
                continue
            # a choice written with boxes but no label pair: "☑ ছাত্র ☐ ছাত্রী"
            if TICK_RE.search(c):
                for choice in ("gender", "guardian_type", "payment_holder", "payment_channel", "mobile_bank_name"):
                    lab_ok = column_for(re.sub(TICK + "|" + BOX, " ", c), sec, form) == choice
                    if choice not in form and (lab_ok or choice in ("gender", "mobile_bank_name")):
                        v = ticked_option(c, [w for ws in CHOICES[choice].values() for w in ws])
                        if v:
                            put(choice, v)
            i += 1

    for q, block in q_blocks.items():
        opts = QUESTIONS[q][1]
        hit = ticked_option(block, opts)
        if not hit:  # olmOCR may write the answer as text: "উত্তর: পিতা"
            m = re.search(r"(?:উত্তর|answer)\s*[:：]\s*(.+)", block)
            if m:
                hit = next((o for o in sorted(opts, key=len, reverse=True) if nfc(o) in nfc(m.group(1))), "")
        if hit:
            form[q] = hit

    # numbers that sit without a label (birth certificate / NID copies): only when unambiguous
    all_text = ascii_digits(text)
    if "eiin" not in form:
        m = re.search(r"EIIN\D{0,12}(\d{6})\b", all_text, flags=re.I)
        if m:
            form["eiin"] = m.group(1)

    return {"page": page_of(text, form), "form": {c: form[c] for c in COLUMNS if c in form}}


def page_of(text: str, form: dict) -> str:
    t = ascii_digits(text)
    m = re.search(r"পৃষ্ঠা\s*[-:]?\s*(\d)\b", nfc(t))
    if m:
        return m.group(1)
    if re.search(nfc(r"জন্ম নিবন্ধন সনদ|birth registration certificate"), nfc(t), flags=re.I):
        return "birth"
    if re.search(nfc(r"জাতীয় পরিচয়পত্র|national id card"), nfc(t), flags=re.I):
        return "nid"
    qs = [int(q[1:]) for q in form if q.startswith("q")]
    if qs:
        return "3" if max(qs) <= 10 else "4"
    if any(k in form for k in ("mobile_account_no", "payment_channel", "guardian_type")):
        return "2"
    if any(k in form for k in ("student_name_bn", "father_name_bn", "birth_reg_no")):
        return "1"
    return ""


# ------------------------------------------------------------------ several pages -> one student

def merge(pages: list[dict]) -> tuple[dict, list[str]]:
    """Pages of one student, in order. First value wins; a different value on a later page is reported."""
    form, notes = {}, []
    for p in pages:
        for k, v in p["form"].items():
            if k not in form:
                form[k] = v
            elif form[k] != v and not (k in DIGIT_COLS and only_digits(form[k]) == only_digits(v)):
                notes.append(f"{LABELS.get(k, k)}: এক পাতায় \"{form[k]}\", অন্য পাতায় \"{v}\"")
    return {c: form[c] for c in COLUMNS if c in form}, notes


# ------------------------------------------------------------------ checks (same as lib/validate.js)

REQUIRED = ["birth_reg_no", "student_dob", "student_name_bn", "student_name_en", "gender", "class", "roll",
            "father_name_bn", "mother_name_bn", "guardian_type", "guardian_mobile", "payment_holder", "payment_channel", "eiin",
            "pres_division", "pres_district", "pres_upazila"]
MOBILE_BANKS = {"bkash", "nagad", "rocket", "upay", "tap", "m-cash", "mcash", "ok wallet"}
MOBILE = re.compile(r"^01[3-9]\d{8}$")


def bn(n) -> str:
    return str(n).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))


def parse_date(s: str):
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", ascii_digits(s or "").strip())
    if not m:
        return None
    try:
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def check(row: dict) -> dict:
    E, W, bad = [], [], set()

    def err(cols, msg):
        bad.update([cols] if isinstance(cols, str) else cols)
        E.append(msg)

    g = lambda c: (row.get(c) or "").strip()
    for c in REQUIRED:
        if not g(c):
            err(c, f"{LABELS[c]} — পাওয়া যায়নি")
    br, dob = only_digits(g("birth_reg_no")), parse_date(g("student_dob"))
    if br and len(br) != 17:
        err("birth_reg_no", f"জন্ম নিবন্ধন নম্বর {bn(len(br))} অঙ্কের (১৭ অঙ্ক হতে হবে)")
    if g("student_dob") and not dob:
        err("student_dob", "শিক্ষার্থীর জন্ম তারিখ ঠিক নেই (দিন/মাস/বছর)")
    board = only_digits(g("board_reg_no"))
    if not board:
        err("board_reg_no", "বোর্ড রেজিস্ট্রেশন নম্বর পাওয়া যায়নি (HSP-MIS-এ ১০ অঙ্ক লাগবে)")
    elif len(board) != 10:
        err("board_reg_no", f"বোর্ড রেজিস্ট্রেশন নম্বর {bn(len(board))} অঙ্কের (১০ অঙ্ক হতে হবে)")
    if len(br) == 17 and dob and br[:4] != str(dob.year):
        err(["birth_reg_no", "student_dob"], f"জন্ম নিবন্ধনের প্রথম ৪ অঙ্ক ({bn(br[:4])}) আর জন্ম সাল ({bn(dob.year)}) মেলে না")
    for who, name in (("father", "পিতার"), ("mother", "মাতার")):
        nid, pd = only_digits(g(f"{who}_nid")), parse_date(g(f"{who}_dob"))
        if nid and len(nid) not in (10, 13, 17):
            err(f"{who}_nid", f"{name} NID {bn(len(nid))} অঙ্কের (১০/১৩/১৭ হতে হবে)")
        if g(f"{who}_dob") and not pd:
            err(f"{who}_dob", f"{name} জন্ম তারিখ ঠিক নেই (দিন/মাস/বছর)")
        if pd and dob and dob.year - pd.year < 14:
            err(f"{who}_dob", f"{name} জন্ম তারিখ সম্ভব না (সন্তানের চেয়ে ১৪ বছরও বড় না)")
        if len(nid) == 17 and pd and nid[:4] != str(pd.year):
            W.append(f"{name} NID-এর প্রথম ৪ অঙ্ক জন্ম সালের সাথে মেলে না")
        if len(nid) == 13 and not 1 <= int(nid[:2]) <= 64:
            W.append(f"{name} NID-এর প্রথম ২ অঙ্ক ({bn(nid[:2])}) কোনো জেলার কোড নয়")
        if nid and nid == br:
            err(f"{who}_nid", f"{name} NID আর শিক্ষার্থীর জন্ম নিবন্ধন নম্বর একই — ভুল ঘরে বসেছে")
    for c in ("student_name_en", "father_name_en", "mother_name_en"):
        if g(c) and not re.fullmatch(r"[A-Za-z .\-']+", g(c)):
            err(c, f"{LABELS[c]} — ইংরেজি ছাড়া অন্য অক্ষর আছে")
    mob = only_digits(g("guardian_mobile"))
    if mob and not MOBILE.match(mob):
        err("guardian_mobile", "অভিভাবকের মোবাইল নম্বর ১১ অঙ্কের 01X… নয়")
    gt, holder, ch = g("guardian_type"), g("payment_holder"), g("payment_channel")
    if gt == "other" and holder and holder != "self":
        err("payment_holder", "অন্যান্য অভিভাবক হলে শিক্ষার্থীর নিজের স্কুল ব্যাংকিং হিসাব লাগবে")
    if gt in ("father", "mother") and holder in ("father", "mother") and holder != gt:
        W.append("অভিভাবক আর যার হিসাবে টাকা যাবে আলাদা — HSP-MIS-এ NID মিলতে হবে")
    if ch == "mobile":
        if g("mobile_bank_name").lower() not in MOBILE_BANKS:
            err("mobile_bank_name", f"মোবাইল ব্যাংকিং \"{g('mobile_bank_name')}\" — bkash / nagad / rocket / upay নয়")
        if not MOBILE.match(only_digits(g("mobile_account_no"))):
            err("mobile_account_no", "মোবাইল ব্যাংকিং নম্বর ১১ অঙ্কের নয়")
    if ch in ("bank", "agent"):
        if not g("bank_name") or not g("account_holder"):
            err(["bank_name", "account_holder"], "ব্যাংকের নাম / একাউন্টধারী খালি")
        n = len(only_digits(g("account_no")))
        if n < 13 or n > 17:
            err("account_no", "একাউন্ট নম্বর ১৩-১৭ অঙ্কের হতে হবে")
    cls = int(only_digits(g("class")) or 0)
    if dob and 1 <= cls <= 12:
        age, usual = dt.date.today().year - dob.year, cls + 5
        if age < usual - 2 or age > usual + 4:
            W.append(f"{bn(cls)} শ্রেণিতে বয়স {bn(age)} বছর — জন্ম তারিখ মিলিয়ে দেখুন")
    if only_digits(g("father_nid")) and only_digits(g("father_nid")) == only_digits(g("mother_nid")):
        err(["father_nid", "mother_nid"], "পিতা আর মাতার NID একই")
    eiin = only_digits(g("eiin"))
    if eiin and len(eiin) != 6:
        err("eiin", "EIIN ৬ অঙ্কের হতে হবে")
    return {"errors": E, "warnings": W, "bad": sorted(bad)}
