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

## অন্য প্রোগ্রামে JSON পাঠানো

- ফাইল: `scans/<id>.json`, আর সবগুলো এক লাইনে একটা করে `scans/all.jsonl`
- লাইভ: `GET /api/events?pin=…` (Server-Sent Events)
- নিজের প্রোগ্রামে POST: `python server.py --forward http://localhost:5000/receive`
- সব ফলাফল: `GET /api/scans?pin=…`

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
| `--parallel` | একসাথে কয়টা পাতা পড়বে (ডিফল্ট 4) |

olmOCR-এর নিজের নিয়মেই পড়া হয়: একই prompt, ছবির লম্বা দিক 1288px, ঘোরানো ছবি হলে মডেলের কথামতো ঘুরিয়ে আবার পড়া, ব্যর্থ হলে বেশি temperature দিয়ে আবার চেষ্টা।
