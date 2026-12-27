"""Made-up school data for the demo task. No real students."""
import random

FIRST = ["Ali", "Sara", "Omar", "Ayesha", "Bilal", "Fatima", "Hamza", "Zara", "Usman",
         "Hina", "Danish", "Maryam", "Taha", "Noor", "Saad", "Iqra", "Rayan", "Laiba"]
SUBJECTS = ["math", "science", "english"]


def messy_grade_sheet(seed: int = 7) -> list[dict]:
    """Rows as a teacher's export might really look: duplicates, typos,
    blanks, out-of-range scores and text where numbers should be."""
    rnd = random.Random(seed)
    rows = []
    for i, name in enumerate(FIRST, start=1):
        sid = f"S{i:03d}"
        base = rnd.randint(48, 96)
        for sub in SUBJECTS:
            rows.append({"student_id": sid, "name": name,
                         "subject": sub, "score": str(max(0, min(100, base + rnd.randint(-15, 15))))})
    # the mess
    rows[3]["name"] = "  sara "                       # stray spaces / case
    rows[4]["subject"] = "Science "                    # inconsistent subject
    rows.append(dict(rows[7]))                         # exact duplicate row
    rows[10]["score"] = "105"                          # out of range
    rows[13]["score"] = ""                             # blank
    rows[16]["score"] = "absent"                       # text
    rows[20]["score"] = "88.5"                         # decimal
    rows.append({"student_id": "", "name": "???", "subject": "math", "score": "70"})  # no id
    return rows
