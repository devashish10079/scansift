"""Generate an original, image-only demo PDF in memory."""

from textwrap import wrap

import pymupdf

from engine import PDF_LOCK

PAGES = [
    ("Studio access", [
        "The Northline Print Studio opens at 9:30 a.m. on weekdays. The front desk closes at 6:00 p.m. and the last equipment booking starts at 5:00 p.m.",
        "First-time members collect a badge from the front desk. Bring a photo ID and your booking confirmation. A lost badge costs 150 credits to replace.",
    ]),
    ("Resin printer bookings", [
        "Reserve a resin printer at least 24 hours before your session. Each booking lasts up to two hours and includes time for cleanup.",
        "Cancel a resin printer reservation at least four hours before the start to restore your booking credit. Late cancellations use one credit.",
    ]),
    ("Equipment support", [
        "If a vinyl cutter shows error VC-204, pause the job and check that the media is aligned with both pinch rollers. Ask a technician to clear a recurring error.",
        "Report an equipment fault using the blue maintenance tag at the workstation. Include the machine number, the error code, and the time of the fault.",
    ]),
    ("Project storage", [
        "Unfinished projects can stay on the collection shelf for seven calendar days. Label each project with your name and the date you placed it on the shelf.",
        "Store unused paper in the flat-file drawers. Large-format rolls belong in the rack next to the cutting table.",
    ]),
]


def demo_pdf():
    with PDF_LOCK, pymupdf.open() as original, pymupdf.open() as scanned:
        for title, paragraphs in PAGES:
            page = original.new_page(width=540, height=650)
            page.insert_text((48, 56), "NORTHLINE PRINT STUDIO", fontsize=11, fontname="hebo")
            page.insert_text((48, 103), title, fontsize=24, fontname="hebo")
            for index, paragraph in enumerate(paragraphs):
                box = pymupdf.Rect(48, 144 + index * 116, 490, 253 + index * 116)
                page.insert_textbox(box, "\n".join(wrap(paragraph, 64)), fontsize=13)
            image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
            target = scanned.new_page(width=540, height=650)
            target.insert_image(target.rect, pixmap=image)
        return scanned.tobytes(garbage=4, deflate=True)


EXAMPLES = [
    "How early should I reserve a resin printer?",
    "What should I do if a vinyl cutter shows VC-204?",
    "How long can unfinished projects stay on the collection shelf?",
]
