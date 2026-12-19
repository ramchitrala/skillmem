"""All personal data in these tests is fake: invented names, example.com emails,
the phone library's own example numbers, a card test number, and an Aadhaar-shaped
number made up for the test with a valid check digit."""
import phonenumbers
import pytest
from phonenumbers import PhoneNumberFormat, PhoneNumberType, format_number

from skillmem.privacy import redact

# Verhoeff tables: Aadhaar numbers end in a Verhoeff check digit, and Presidio checks it.
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
      [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
      [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def fake_aadhaar() -> str:
    body = "23456789012"
    check = 0
    for i, digit in enumerate(reversed(body)):
        check = _D[check][_P[(i + 1) % 8][int(digit)]]
    number = body + str(_INV[check])
    return f"{number[:4]} {number[4:8]} {number[8:]}"


IN_MOBILE = phonenumbers.example_number_for_type("IN", PhoneNumberType.MOBILE)
US_MOBILE = phonenumbers.example_number_for_type("US", PhoneNumberType.MOBILE)
IN_DIGITS = str(IN_MOBILE.national_number)          # 10 digits, no prefix


@pytest.mark.parametrize("text, gone, tag", [
    ("My name is Priya Sharma.", "Priya", "<PERSON>"),
    ("Write to priya.sharma@example.com today.", "priya.sharma@example.com", "<EMAIL_ADDRESS>"),
    (f"Call me on {format_number(US_MOBILE, PhoneNumberFormat.NATIONAL)}.", None, "<PHONE_NUMBER>"),
    ("My card is 4111 1111 1111 1111.", "4111", "<CREDIT_CARD>"),
    ("I live at 12 MG Road, Bengaluru.", "Bengaluru", None),
    ("My PAN is ABCPE1234F.", "ABCPE1234F", None),
    (f"My Aadhaar is {fake_aadhaar()}.", fake_aadhaar(), None),
])
def test_redacts_fake_personal_data(text, gone, tag):
    out = redact.redact(text)
    assert out != text
    assert gone is None or gone not in out
    assert tag is None or tag in out


@pytest.mark.parametrize("number", [
    format_number(IN_MOBILE, PhoneNumberFormat.INTERNATIONAL),   # +91 81234 56789
    format_number(IN_MOBILE, PhoneNumberFormat.NATIONAL),        # 081234 56789
    format_number(IN_MOBILE, PhoneNumberFormat.E164),            # +918123456789
    IN_DIGITS,                                                   # 8123456789
    f"{IN_DIGITS[:5]}-{IN_DIGITS[5:]}",                          # 81234-56789
])
def test_redacts_indian_phone_formats(number):
    out = redact.redact(f"You can reach me at {number} after six.")
    assert "<PHONE_NUMBER>" in out and IN_DIGITS[-4:] not in out


@pytest.mark.parametrize("text", [
    "I am 34 years old, so skip the basics.",
    "I'm 34 years old.",
    "I’m 34 years old and new to websites.",
    "I am 34 yrs old.",
    "My mother, aged 67, uses the site.",
    "I'm 34.",
    "I am 34",
    "I'm 34, so skip the basics.",
    "I’m 34 and new to websites.",
    "im 34 btw, simpler please",
    "i'm 34 now",
    "I'm 34\nHow do I add a page?",
    "I'm 34 yo",
])
def test_age_statements_redacted(text):
    out = redact.redact(text)
    assert "<AGE>" in out and "34" not in out and "67" not in out


@pytest.mark.parametrize("text", [
    "Explain things like I'm 5.",
    "Explain it like I am 5 years old.",
    "Explain it like I am five years old.",
    "Keep answers under 150 words.",
    "Show the 3 steps in order.",
    "I'm 34 minutes away.",
    "I'm 90% sure.",
    "I'm 2.5 hours in.",
    "I'm 1,000 words in.",
    "I'm 3 steps in.",
    "I'm 2nd in line.",
    "Explain it as if I'm 5.",
    "Pretend I'm 5.",
])
def test_style_numbers_are_not_ages(text):
    assert redact.redact(text) == text


def test_style_words_survive():
    text = "Please use British English and keep answers under 2 minutes of reading."
    assert redact.redact(text) == text and not redact.contains_pii(text)


def test_plain_style_rule_has_no_pii():
    assert not redact.contains_pii("Use bullet points and explain each technical term in one line.")


def test_find_pii_returns_no_raw_text():
    found = redact.find_pii("I am Priya Sharma.")
    assert found and all(set(f) == {"type", "start", "end", "score"} for f in found)


def test_empty_text():
    assert redact.redact("") == "" and redact.find_pii("   ") == []


@pytest.mark.parametrize("text", [
    "forget the explicit rule E2",
    "delete the duplicate rule L3",
    "remove the public rule A1",
    "forget the explicit rule e2",
])
def test_app_rule_ids_are_kept(text):
    assert redact.redact(text) == text and not redact.contains_pii(text)


def test_license_number_is_still_redacted():
    assert redact.redact("My driver license is E1234567.") == "My driver license is <US_DRIVER_LICENSE>."
