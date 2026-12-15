"""Run: python -m pytest tests   (or: python tests/test_upobritti.py)
The pages in tests/pages are olmOCR-style transcripts of the four form pages.
Add real olmOCR output (scans/<id>.json -> "text") here when a field is read wrongly."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import upobritti as u

PAGES = Path(__file__).parent / "pages"


def read(n):
    return u.extract((PAGES / f"page{n}.md").read_text(encoding="utf-8"))


def test_page1_student_and_parents():
    r = read(1)
    f = r["form"]
    assert r["page"] == "1"
    assert f["class"] == "6" and f["section"] == "ক" and f["roll"] == "12"
    assert f["birth_reg_no"] == "20146119527012345"  # one digit per box
    assert f["student_dob"] == "05/03/2014" and f["gender"] == "male"
    assert f["student_name_en"] == "RAHIM UDDIN" and f["student_name_bn"] == "রহিম উদ্দিন"
    assert f["father_nid"] == "6123456789012" and f["father_dob"] == "12/01/1982" and f["father_name_bn"] == "করিম উদ্দিন"
    assert f["mother_name_en"] == "RAHIMA KHATUN" and f["mother_dob"] == "03/07/1985"


def test_page2_payment():
    f = read(2)["form"]
    assert f["guardian_type"] == "father" and f["payment_holder"] == "father" and f["payment_channel"] == "mobile"
    assert f["mobile_bank_name"] == "bkash" and f["mobile_account_no"] == "01712345678"
    assert "institution_name" not in f


def test_page3_address_and_questions():
    f = read(3)["form"]
    assert f["perm_upazila"] == "ময়মনসিংহ সদর" and f["perm_union"] == "ময়মনসিংহ সিটি" and f["perm_ward"] == "07"
    assert f["pres_upazila"] == "ময়মনসিংহ সদর"
    assert (f["q01"], f["q02"], f["q03"], f["q06"]) == ("পিতা", "দুই জনই জীবিত", "মাধ্যমিক", "না")


def test_page4_table_questions_and_school():
    f = read(4)["form"]
    assert f["q15"] == "১ লক্ষ থেকে ২ লক্ষ" and f["q21"] == "সেমিপাকা"
    assert f["eiin"] == "111829" and f["board_reg_no"] == "2821812345"


def test_merged_form_passes_checks():
    form, conflicts = u.merge([read(n) for n in (1, 2, 3, 4)])
    assert conflicts == []
    assert u.check(form)["errors"] == []


def test_tick_styles():
    assert u.ticked_option("পিতা ☑ মাতা ☐ অন্যান্য ☐", ["পিতা", "মাতা", "অন্যান্য"]) == "পিতা"
    assert u.ticked_option("- [ ] হ্যাঁ\n- [x] না", ["হ্যাঁ", "না"]) == "না"
    assert u.ticked_option("☐ নিরক্ষর ☐ মাধ্যমিক ☑ উচ্চ মাধ্যমিক", ["মাধ্যমিক", "উচ্চ মাধ্যমিক"]) == "উচ্চ মাধ্যমিক"
    assert u.ticked_option("☐ হ্যাঁ ☐ না", ["হ্যাঁ", "না"]) == ""


def test_several_labels_on_one_line():
    f = u.extract("পিতার নাম: করিম মিয়া মাতার নাম: রহিমা বেগম\nশিক্ষার্থীর নাম: রহিম জন্ম তারিখ: ০১/০২/২০১৩")["form"]
    assert f == {"student_dob": "01/02/2013", "student_name_bn": "রহিম", "father_name_bn": "করিম মিয়া", "mother_name_bn": "রহিমা বেগম"}


def test_checks_catch_wrong_numbers():
    c = u.check({"birth_reg_no": "2014611952701234", "student_dob": "05/03/2014", "guardian_mobile": "0171234567"})
    assert any("জন্ম নিবন্ধন" in e for e in c["errors"]) and "guardian_mobile" in c["bad"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
