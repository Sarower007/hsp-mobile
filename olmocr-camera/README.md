# olmOCR ক্যামেরা → কম্পিউটারে JSON

মোবাইলের ক্যামেরা কাগজের দিকে ধরুন → ছবি কম্পিউটারে যায় → [allenai/olmocr](https://github.com/allenai/olmocr) (olmOCR-2 মডেল) লেখা পড়ে →
ফলাফল **JSON** হয়ে কম্পিউটারের `scans/` ফোল্ডারে জমা হয় আর কম্পিউটারের পাতায় সাথে সাথে দেখায়।

```
মোবাইল (https://<কম্পিউটারের-IP>:8443)  ──ছবি──▶  server.py  ──▶  olmOCR (vLLM বা API)
                                                     │
                       কম্পিউটারের পাতা /desk  ◀──JSON──┤──▶  scans/*.json, scans/all.jsonl
```

## ১. olmOCR মডেল চালু করুন (যেকোনো একটা)

**ক) নিজের GPU থাকলে** (NVIDIA, অন্তত 12 GB VRAM, Linux/WSL):
```bash
pip install olmocr[gpu] --extra-index-url https://download.pytorch.org/whl/cu128
vllm serve allenai/olmOCR-2-7B-1025-FP8 --max-model-len 16384 --port 8000
```

**খ) GPU না থাকলে** — olmOCR চালায় এমন সার্ভিসের API key নিন (DeepInfra / Parasail / Cirrascale, প্রতি পাতা খুব কম খরচ)। ধাপ ২-এ `--server` আর `--api_key` দিন।

## ২. এই সার্ভার চালু করুন (কম্পিউটারে)

```bash
cd olmocr-camera
pip install -r requirements.txt

# নিজের GPU (ধাপ ১-ক):
python server.py --pin 4321

# অথবা DeepInfra:
python server.py --server https://api.deepinfra.com/v1/openai --model allenai/olmOCR-2-7B-1025 --api_key <KEY> --pin 4321
```

টার্মিনালে দুইটা ঠিকানা দেখাবে:
- `computer: https://localhost:8443/desk?pin=4321` — কম্পিউটারের ব্রাউজারে খুলুন
- `phone: https://192.168.x.x:8443/?pin=4321` — মোবাইলে খুলুন (মোবাইল আর কম্পিউটার **একই Wi-Fi**-তে)

প্রথমবার ব্রাউজার "Not secure" বলবে → **Advanced → Proceed** চাপুন (সার্টিফিকেটটা আপনার কম্পিউটার নিজেই বানিয়েছে; মোবাইলে ক্যামেরা চালাতে https লাগে)।
Windows-এ Firewall জিজ্ঞেস করলে **Allow** দিন।

## ৩. ব্যবহার

মোবাইলে **ক্যামেরা চালু করুন** → পাতাটা ফ্রেমে রাখুন → **ছবি তুলুন ও পড়ুন**।
"হাত স্থির হলে নিজে ছবি তুলবে" টিক দিলে প্রতিটা নতুন পাতা ধরলেই নিজে ছবি নেয়।

## JSON দেখতে কেমন

```json
{
  "id": "20261215-172625-b7fac2",
  "time": "2026-12-15T17:26:25",
  "image": "20261215-172625-b7fac2.jpg",
  "text": "ছাত্রের নাম: রহিম উদ্দিন\nRoll: 12\n<table>...</table>",
  "fields": { "ছাত্রের নাম": "রহিম উদ্দিন", "Roll": "12" },
  "tables": [[ { "Subject": "Bangla", "Marks": "80" } ]],
  "olmocr": { "primary_language": "bn", "is_rotation_valid": true, "rotation_applied": 0,
              "is_table": false, "is_diagram": false, "complete": true, "tokens": { "input": 900, "output": 100 } }
}
```

- `text` — olmOCR যা পড়েছে (markdown; টেবিল HTML-এ)
- `fields` — `নাম: মান` ধরনের লাইন থেকে বানানো
- `tables` — টেবিলের প্রতিটা সারি; হেডার থাকলে `{হেডার: মান}`

## উপবৃত্তি ফরমের ঘর আলাদা করে (`upobritti.py`)

ডিফল্টভাবে চালু (`--form upobritti`; বন্ধ করতে `--form none`)। olmOCR পুরো পাতার লেখা দেয়, আর `upobritti.py` সেই লেখা থেকে
ফরমের ঘরগুলো বের করে। ঘরের নাম, ২৯টা প্রশ্নের অপশন আর ভুল ধরার নিয়ম Chrome এক্সটেনশনের সাথে হুবহু এক
(`lib/columns.js`, `lib/validate.js`), তাই এই JSON এক্সটেনশনেও কাজে লাগবে।

**এক ছাত্রের সব পাতা = একটা ফরম।** মোবাইলে উপরে "ছাত্র/ছাত্রী নং ১" দেখায়। ওই ছাত্রের পাতা ১–৫ (চাইলে জন্ম নিবন্ধন / NID-এর কপিও)
তুলুন, তারপর **পরের ছাত্র →** চাপুন। কম্পিউটারের পাতায় প্রতিটা ছাত্রের একটা কার্ড আসে: সব ঘর ভাগ করে দেখায়, না-পাওয়া জরুরি
ঘর লাল, ভুল নম্বর লাল লেখায়। ভুল ছবি হলে পাতার ছবির ওপরের **×** চেপে সেই পাতা বাদ দেওয়া যায়।

যেভাবে পড়ে:
- **লেবেল আর মান**: `পিতার নাম: করিম`, এক লাইনে কয়েকটা (`শ্রেণি: ৬ষ্ঠ  শাখা: ক  রোল: ১২`), বা টেবিলের পাশাপাশি ঘর
- **অংশ দেখে ঠিক করা**: "পিতার তথ্য"-র নিচের `নাম` → `father_name_bn`; "স্থায়ী ঠিকানা"-র নিচের `জেলা` → `perm_district`;
  "মোবাইল ব্যাংকিং"-এর নিচের `একাউন্ট নম্বর` → `mobile_account_no`
- **টিক চিহ্ন** (☑ ✓ ✔ ☒ [x] …): জেন্ডার, অভিভাবক, টাকা কার হিসাবে, পেমেন্ট মাধ্যম, আর প্রশ্ন ০১–২৯-এর টিক দেওয়া অপশন
- **ঘরে ঘরে লেখা অঙ্ক** (জন্ম নিবন্ধনের ১৭ ঘর) জোড়া লাগায়; বাংলা অঙ্ক → ইংরেজি; তারিখ → `dd/mm/yyyy`; `৬ষ্ঠ` → `6`; `বিকাশ` → `bkash`
- **যাচাই**: জন্ম নিবন্ধন ১৭ অঙ্ক কিনা আর প্রথম ৪ অঙ্ক জন্ম সাল কিনা, NID ১০/১৩/১৭ অঙ্ক, মোবাইল 01X… ১১ অঙ্ক, বোর্ড রেজি. ১০ অঙ্ক, EIIN ৬ অঙ্ক,
  বাবা-মায়ের বয়স, শ্রেণি অনুযায়ী বয়স, দুই পাতায় একই ঘরে আলাদা মান

ফাইল:
- `scans/students/<ছাত্র>.json`: এক ছাত্রের পুরো ফরম (`form`), সমস্যা (`check.errors`, `check.warnings`), পাতাগুলো
- `scans/students.csv`: সব ছাত্র, প্রতি লাইনে একজন (Excel-এ খোলে)
- `scans/<id>.json`-এর `upobritti`: শুধু ওই পাতা থেকে যা পাওয়া গেছে

```json
{ "student": "20261215-qnqqa", "filled": "44/75",
  "form": { "student_name_bn": "রহিম উদ্দিন", "class": "6", "roll": "12", "birth_reg_no": "20146119527012345",
            "gender": "male", "payment_channel": "mobile", "mobile_bank_name": "bkash", "q01": "পিতা", "...": "..." },
  "check": { "errors": [], "warnings": [] }, "conflicts": [] }
```

**নিয়ম ঠিক করা:** কোনো ঘর ভুল পড়লে সেই পাতার `scans/<id>.json` থেকে `text` নিয়ে `tests/pages/`-এ রাখুন, `tests/test_upobritti.py`-তে
ঠিক মানটা লিখুন, তারপর `upobritti.py`-র `column_for` (লেবেল → ঘর) বা `CHOICES` (টিকের অপশন) বদলান। পরীক্ষা: `python tests/test_upobritti.py`।

## অন্য প্রোগ্রামে JSON পাঠানো

- ফাইল: `scans/<id>.json`, আর সবগুলো এক লাইনে একটা করে `scans/all.jsonl`
- লাইভ: `GET /api/events?pin=…` (Server-Sent Events)
- নিজের প্রোগ্রামে POST: `python server.py --forward http://localhost:5000/receive`
- সব ফলাফল: `GET /api/scans?pin=…`, সব ছাত্রের ফরম: `GET /api/students?pin=…`

## অপশন

| অপশন | মানে |
|---|---|
| `--server` | olmOCR সার্ভার (ডিফল্ট `http://localhost:8000/v1`) |
| `--model` | মডেলের নাম (ডিফল্ট `allenai/olmOCR-2-7B-1025-FP8`) |
| `--api_key` | প্রোভাইডারের key |
| `--pin` | মোবাইলে PIN লাগবে (একই Wi-Fi-র অন্যরা যেন না পাঠাতে পারে) |
| `--port` | ডিফল্ট 8443 |
| `--out` | JSON/ছবি রাখার ফোল্ডার (ডিফল্ট `scans/`) |
| `--forward` | প্রতিটা JSON এই URL-এ POST করবে |
| `--form` | `upobritti` (ডিফল্ট): ফরমের ঘর আলাদা করে; `none`: শুধু লেখা/টেবিল |
| `--parallel` | একসাথে কয়টা পাতা পড়বে (ডিফল্ট 4) |

olmOCR-এর নিজের নিয়মেই পড়া হয়: একই prompt, ছবির লম্বা দিক 1288px, ঘোরানো ছবি হলে মডেলের কথামতো ঘুরিয়ে আবার পড়া, ব্যর্থ হলে বেশি temperature দিয়ে আবার চেষ্টা।
