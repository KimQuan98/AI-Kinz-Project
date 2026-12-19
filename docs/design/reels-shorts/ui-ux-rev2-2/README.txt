AI KINZ STUDIO - REELS & SHORTS EDITOR UI/UX DESIGN SPECIFICATION, REVISION 2.2
Date: 19 December 2026
Status: Proposed, not approved. For independent review.

CONTENTS
  REELS_SHORTS_UI_UX_DESIGN_SPECIFICATION_REV2_2.pdf     79 pages. Start here.
  REELS_SHORTS_UI_UX_DESIGN_SPECIFICATION_REV2_2.docx    The same document, editable.
  images/     66 separate PNG pictures at full size: 65 figures and the cover.
  pages/      79 pictures, one for every page of the PDF, 1500 x 1650 pixels.
  FULL_TEXT_FROM_DOCX.md      All text and tables of the DOCX, in order.
  TEXT_BY_PAGE_FROM_PDF.txt   Text of the PDF, page by page. Table rows can look
                              out of line. The page pictures show the tables.
  SHA256SUMS.txt   Checksums of every file above and of this file.
  If the PDF is too large to open, use pages/ and the two text files.

WHAT THIS IS
  A design document with mockups. It does not authorise code, R1.0a, R1.0b, R1,
  detailed R1 planning, installs or downloads. Reels R0 assessment, revision 5,
  commit 45e96fe, is authoritative. No accepted R0 decision is changed.

CHANGES FROM REVISION 2.1
  Corrections agreed in the independent review:
  - F1 Figure 5A: "suggested shape", and "Nothing is posted". Section 8.1 calls
    the platform shapes provisional.
  - F2 Figure 15: platforms A and B are marked as examples. A key explains the
    labels Published and Estimated.
  - F3 Figure 38: the rights box starts unticked, and Import is turned off.
  - F4 Section 8.2 is new: what the subtitle file does in R1, R2 and R7. The
    stages have not changed.
  - F5 Figure 54: captions burned into the picture are selected, so the preview
    and the message agree. The text explains the SRT choice.
  Optional improvements:
  - Figures 33 and 34: the text says the items are ready-made examples.
  - Figure 59: seven of the eight kinds of lane are shown.
  - Figure 64: the message about a long caption is advice, not a limit.
  - Figure 11: a note says the face box was placed by hand.
  - Figures 6 and 59: the titles give the size, 1440 x 900.
  Figures 5A, 15, 38, 54 and 64 are drawn again. The other 60 figures and the
  cover are the same files. No figure number, figure page number or image file
  name has changed. Revision 2.1 is kept unchanged.

CHANGES FROM REVISION 2 TO 2.1
  - The list Made for in New Reel (Q8): Figures 5, 5A and 41, and section 8.1.

MAIN CHANGES FROM REVISION 1
  - Every screen is drawn again, with one example reel used throughout.
  - Media is the only tool in R1. Later tools appear only in their own stage.
  - Estimated timing at export starts in R2 and is not shown in R1.
  - Owner decisions Q1 to Q7 are included (section 8).
  - Layouts for 1440, 1280 and 1024 px, and a message for narrower windows.
  - Loading, empty, failed, cancelled, interrupted, conflict and delete states.
  - Traceability table with real page numbers and exact R0 sections.
  - Flow B numbering, the caption timing references and the m8/impl branch
    reference are corrected. Inter is used in the figures and the document.

CHECKS MADE
  - A script checked all 66 pictures for cut-off text, content leaving its
    panel, button text off centre, missing pictures and text below 12 px.
    No problem remained.
  - The five new pictures and the 17 pages with changed content were looked at.
    A picture comparison showed that the other 62 pages are the same as in
    Revision 2.1, except for the revision number at the top. Every page of
    Revision 2.1 had been looked at.
  - Page numbers in the tables were read from the finished PDF.
  - The PDF was made from the DOCX.
  - The contrast of the main colour pairs was calculated (section 6.3).
  - The ZIP was opened and every file in it was compared with its checksum.

KNOWN LIMITS
  - The DOCX was checked with LibreOffice only. Microsoft Word was not
    available. The PDF is the reference for layout.
  - The page size is 10 x 11 inches, so that the figures are large.
  - Pictures inside the PDF and DOCX are JPEG, up to 2400 pixels wide. The
    images folder has the full-size PNG files.
  - No user test, screen reader test or automatic accessibility test was made.
  - The person is synthetic. The pictures were made with ChatGPT and supplied
    by the owner. The face box was placed by hand, and no face detector was run.
  - The shapes in the Made for list are provisional suggestions. They were not
    checked against the published guidance of each service. That belongs to R1 planning.
  - Platform A and B, safe-zone margins, file sizes, times and licences are
    examples, not real or measured values.
  - Section 9 of the document lists what is not drawn.

FIGURES
  Cover      page  1  cover
  Figure 1   page  8  R1: Start page
  Figure 2   page  9  R1: Start page: first use
  Figure 3   page 10  R1: Start page: loading
  Figure 4   page 11  R1: Start page: could not load
  Figure 5   page 12  R1: New Reel, with More open
  Figure 5A  page 13  R1: New Reel: the Made for list
  Figure 6   page 14  R1: Main workspace at 1440 × 900
  Figure 7   page 15  R1: New, empty reel
  Figure 8   page 16  R1: Import, with every file state
  Figure 9   page 17  R1: Reframe by hand
  Figure 10  page 18  R1: Crop
  Figure 11  page 19  R1: Auto reframe: face found
  Figure 12  page 20  R1: Auto reframe: no face found
  Figure 13  page 21  R1: Auto reframe: before and after
  Figure 14  page 22  R1: Safe zones on
  Figure 15  page 23  R1: Settings: safe zones
  Figure 16  page 24  R1: Timeline in detail
  Figure 17  page 25  R1: Preview differences
  Figure 18  page 26  R1: Export
  Figure 19  page 27  R1: Exporting
  Figure 20  page 28  R1: Export results
  Figure 21  page 29  R1: Open a wide sequence
  Figure 22  page 30  R1 onward: Save states
  Figure 23  page 31  R1 onward: Changed in two tabs
  Figure 24  page 32  R2 onward: Made with a newer editor
  Figure 25  page 33  R1 onward: Delete a reel
  Figure 26  page 34  R1 onward: Delete a file that is in use
  Figure 27  page 35  R2: Caption designer: style
  Figure 28  page 36  R2: Caption designer: word times
  Figure 29  page 37  R2: Caption designer: animation
  Figure 30  page 38  R2: Caption states
  Figure 31  page 39  R2 to R7: Captions in Video Studio
  Figure 32  page 40  R2: Export with estimated timing
  Figure 33  page 41  R3: Text and Graphics lanes
  Figure 34  page 42  R3: Timeline with all lanes
  Figure 35  page 43  R4: Text
  Figure 36  page 44  R4: Graphics, button and logo
  Figure 37  page 45  R4: Stickers
  Figure 38  page 46  R4: Import a sticker or logo
  Figure 39  page 47  R4: Template preview
  Figure 40  page 48  R4: Template applied
  Figure 41  page 49  R4: New Reel with a template
  Figure 42  page 50  R4: Brand kit
  Figure 43  page 51  R4: Template, brand kit and sticker states
  Figure 44  page 52  R4, only if needed: Export with a credit
  Figure 45  page 53  R5: Audio mix
  Figure 46  page 54  R5: Voiceover: recording
  Figure 47  page 55  R5: Voiceover states
  Figure 48  page 56  R5: Sounds
  Figure 49  page 57  R5: Sounds: other states
  Figure 50  page 58  R6: Text motion, in and out
  Figure 51  page 59  R6: Slow zoom
  Figure 52  page 60  R6: Transition
  Figure 53  page 61  R6: Blur
  Figure 54  page 62  R7: Export with social presets
  Figure 55  page 63  R7: Export history
  Figure 56  page 64  R7: Export history: other states
  Figure 57  page 65  R8: Switch to Video Studio
  Figure 58  page 66  R8: The same reel in Video Studio
  Figure 59  page 67  R8: Complete workspace at 1440 × 900
  Figure 60  page 69  R1 onward: Workspace at 1280 × 900
  Figure 61  page 70  R1 onward: Workspace at 1024 × 900, tool panel closed
  Figure 62  page 71  R1 onward: Workspace at 1024 × 900, tool panel open
  Figure 63  page 72  R1 onward: Window narrower than 1024
  Figure 64  page 73  R1 onward: Keyboard, long text and turned-off controls
