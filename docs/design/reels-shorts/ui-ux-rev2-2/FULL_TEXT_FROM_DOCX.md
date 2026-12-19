REELS & SHORTS EDITOR UI/UX DESIGN SPECIFICATION, REVISION 2.2
Status: Proposed, not approved. Text copy: full text and tables, taken automatically from the DOCX.

AI KINZ STUDIO

Reels & Shorts Editor

UI/UX Design Specification · Revision 2.2

How the Reels & Shorts Editor looks and behaves, from its first stage to its last. Every screen is drawn in the visual style of the approved AI Generator design. Revision 2.2 includes the corrections from the independent review of Revision 2.1.

[The figure picture is here]

Illustration. Nothing in this document is a screenshot of a finished feature.

| STATUS: PROPOSED, NOT APPROVED  This is a design document only. It does not authorise code, R1.0a, R1.0b, R1, detailed R1 planning, installs, downloads, or changes to any accepted decision. |
|---|

| Item | Value |
|---|---|
| Revision and date | 2.2, 19 December 2026 |
| Architecture baseline | Reels R0 assessment, revision 5, commit 45e96fe. R0 is authoritative if this document differs. |
| Application reference | Branch m8/impl. The M8 milestone is not yet accepted as a whole. |
| Visual reference | AI Generator UI/UX Design Specification, Revision 6 |
| Next step | Independent review, then the owner’s decision |

# Document map

| Part | Content | Page |
|---|---|---|
| 1. Status and scope | What this document is, and what it does not allow. | 3 |
| 2. Principles and user flows | Seven principles and five flows. | 4 |
| 3. Design system | Colours, type, sizes and controls. | 6 |
| 4. Screens by stage | Figures 1 to 59, from R1 to R8. | 8 |
| 5. States | Where each state is drawn, and the rules for messages. | 68 |
| 6. Small windows and accessibility | Figures 60 to 64, keyboard and contrast. | 69 |
| 7. Traceability | Every figure with its stage, R0 section and page. | 75 |
| 8. Owner decisions | Q1 to Q7, as agreed by the owner, and Q8, as asked by the owner. | 77 |
| 9. What is not drawn | Cases that are described only, or left for later. | 78 |
| 10. Revision history and checks | Changes from Revision 1, checks made and known limits. | 79 |

## Reading guide

- Each screen has one page: a figure, then its stage, purpose, visible controls, selected item, properties and result.

- The label after a figure title, such as R4, is the first stage in which that screen may exist.

- Stage names such as R4 are for planning. They never appear in the interface.

- Interface sizes are in CSS pixels (px).

| Stage | Name | Figures | Starts on page |
|---|---|---|---|
| R1 | Social canvas | 1 to 26 | 8 |
| R2 | Caption designer | 27 to 32 | 35 |
| R3 | Multitrack timeline | 33 to 34 | 41 |
| R4 | Graphics and templates | 35 to 44 | 43 |
| R5 | Audio | 45 to 49 | 53 |
| R6 | Effects and transitions | 50 to 53 | 58 |
| R7 | Export and polish | 54 to 56 | 62 |
| R8 | Video Studio integration | 57 to 59 | 65 |
| All | Small windows and accessibility | 60 to 64 | 69 |

# 1. Status and scope

This document proposes the interface of the Reels & Shorts Editor. The accepted R0 assessment decides the architecture, the stages and their limits. This design fills in how those decisions look to the user.

## 1.1 What is in scope

- The start page, the New Reel dialog, the workspace, and every tool from R1 to R8.

- Loading, empty, working, finished, failed, recovery and conflict states.

- Layouts for 1440, 1280 and 1024 px wide windows, and keyboard use.

## 1.2 What this document does not authorise

- Code, implementation, installs or downloads.

- R1.0a, R1.0b, R1 or detailed R1 planning.

- Changes to R0, to other plans, branches, tests or accepted milestones.

- Commits, pushes or merges on GitHub.

## 1.3 Fixed rules from R0

| Rule | Effect on the design | R0 |
|---|---|---|
| One shared engine and sequence | A reel is a normal sequence. There is no separate reel file and no conversion. | §4.1 (E2, E10), §5.1 |
| Two separate editors until R8 | No editor switch is drawn before Figure 57. | §6.3 |
| Fixed animation list | Only named presets with length, movement and amount. No keyframes or curves. | §5.6 |
| Honest preview | Preview differences names everything that is approximate or not shown. | §5.2.1 |
| Honest word times | Estimated times are always labelled. | §4.1 (E6) |
| Safe zones are guides | They carry a source, a date and a status, and are never exported. | §5.8 |
| Stickers without Twemoji | Only built-in stickers and pictures that the user imports. | §4.2 (P4), §5.7 |
| Credit is never burned in by itself | A credit line and credits.txt are given. A credits card is optional. | §4.2 (E14), §5.7 |
| Music from the user | No music or sound library is offered. | §4.1 (E8) |

## 1.4 Examples used in the pictures

People, projects, file names, sizes and times are invented. Platform A and Platform B in the safe zones, their margins and their sources are placeholders, not real platform values. The names in Made for (Figures 5, 5A and 41) are real services. They only describe where the user plans to post. AI Kinz Studio is not connected to these services, and no logo is used. The presenter was made with an AI image tool and is not a real person. The other scenes and the stickers were drawn for AI Kinz Studio.

# 2. Principles and user flows

## 2.1 Principles

| Principle | What it means on the screen |
|---|---|
| Show only what works | A tool that is not delivered is hidden. It is not shown as “coming soon”. |
| The picture comes first | The upright preview has the most room. Tools are on the left, and properties are on the right. |
| The original is safe | Files and wide sequences are never changed. “Duplicate as” always makes a copy. |
| Be honest | Approximate preview, estimated timing and example values are labelled in words. |
| Say what to do next | Every empty or failed state has an action that works, or an instruction. |
| Do not make the user wait | Import, transcription and export run while editing continues. |
| Fit the files as they are | The editor never asks users to split, trim or shrink their own media so that it can be used. |

## 2.2 Flow A: make a new reel

| Step | User | Figure |
|---|---|---|
| 1 | Opens Reels & Shorts and selects New Reel. | 1, 2 |
| 2 | Chooses where the video will be posted, and the shape is chosen too. Or chooses a shape directly. | 5, 5A |
| 3 | Imports videos, pictures or music. | 7, 8 |
| 4 | Places, trims and splits clips on the timeline. | 6, 16 |
| 5 | Reframes by hand or with Auto reframe. | 9 to 12 |
| 6 | Checks safe zones and Preview differences. | 14, 17 |
| 7 | Exports and downloads the video. | 18 to 20 |

## 2.3 Flow B: use a wide sequence

| Step | User | Figure |
|---|---|---|
| 1 | Opens a 16:9 sequence from the start page. | 1 |
| 2 | Chooses Continue in 16:9, or Duplicate as 9:16. | 21 |
| 3 | Reframes the clips in the new copy. | 9 to 12 |
| 4 | Exports the copy. The wide original is unchanged. | 18 to 20 |

## 2.4 Flow C: make captions

| Step | User | Figure |
|---|---|---|
| 1 | Transcribes the speech, or writes captions by hand. | 30 |
| 2 | Chooses a style and an animation. | 27, 29 |
| 3 | Checks every caption marked Estimated timing. | 28 |
| 4 | Exports with captions burned in or as a subtitle file. | 32 |

## 2.5 Flow D: start from a template

| Step | User | Figure |
|---|---|---|
| 1 | Chooses a template in New Reel, or opens Templates in a reel. | 39, 41 |
| 2 | Looks at the preview, then applies it. | 39 |
| 3 | Changes the text, stickers and clips. | 35 to 37, 40 |
| 4 | Adds the brand kit. | 42 |

## 2.6 Flow E: continue in the other editor (R8)

| Step | User | Figure |
|---|---|---|
| 1 | Selects Video Studio in the top bar. | 57 |
| 2 | Waits until the last change is saved. | 57 |
| 3 | Continues with the same sequence at the same time. | 58 |
| 4 | Selects Reels & Shorts to return. | 58 |

# 3. Design system

## 3.1 Colours

| Name | Colour | Value | Use |
|---|---|---|---|
| Page |  | #151A28 | Page background |
| Panel |  | #1D2435 | Panels, cards and dialogs |
| Raised |  | #252D42 | Fields and normal buttons |
| Line |  | #313A52 | Borders and dividers |
| Text |  | #E8EBF4 | Main text. 13.0:1 on Panel |
| Quiet text |  | #9DA8BB | Help text. 6.5:1 on Panel, 5.7:1 on Raised |
| Main action |  | #927CFF | Main button, selection and sliders. Dark text on it |
| Good |  | #42C8A9 | Saved, done, switched on |
| Information |  | #62B8F4 | Work in progress |
| Attention |  | #E9B75D | Estimated, approximate, waiting |
| Problem |  | #E67785 | Failed, delete |
| Keyboard focus |  | #F6D795 | Ring around the focused control |

## 3.2 Type

Inter is used everywhere in the interface, for headings and for body text. Nothing is smaller than 12 px.

| Use | Size | Weight |
|---|---|---|
| Page title | 23 px | 700 |
| Panel and dialog title | 15.5 to 18 px | 650 |
| Body, buttons and fields | 13 to 14 px | 400 to 600 |
| Help text, lane names and clip names | 12 to 12.5 px | 400 to 600 |
| Text inside the video | Set by the user, in video pixels | Set by the user |

## 3.3 Sizes of the workspace

| Part | At 1440 px | At 1280 px | At 1024 px |
|---|---|---|---|
| Main menu | 64 px, icons with names on hover | 64 px | 64 px |
| Top bar | 54 px high | 54 px | 54 px |
| Tool rail | 72 px | 72 px | 72 px |
| Tool panel | 296 px | 280 px | Drawer, 296 px |
| Properties | 336 px | 320 px | 320 px |
| Preview | 672 px | 544 px | 568 px |
| Timeline | 238 px in R1 and R2, 274 to 280 px from R3 | 238 px | 238 px |

The limits for later work are: tool panel 280 to 320 px, properties 320 to 360 px, timeline 220 to 280 px. If there are more lanes than fit, the lanes scroll and the ruler stays in place.

## 3.4 Controls

| Control | Size | Rule |
|---|---|---|
| Main button | 36 px high, 44 px on an empty page | One per view. It names the action, such as Start export. |
| Small button | 31 px high | Inside panels. |
| Text field and list | 34 to 40 px high | The label is above the field. The unit is inside it. |
| Tool | 65 × 56 px | Icon and name. The open tool has a purple edge. |
| Switch | 38 × 22 px | For settings that work at once. |
| Slider | 16 px handle | Always has its value beside it. |
| Status label | 23 px high | Always an icon and words, except on short technical labels such as Approximate. |
| Corner radius | 8 px controls, 12 px cards, 14 px dialogs | Same as the AI Generator design. |
| Space | 4, 8, 12, 16 and 24 px | Panels have 14 px inside. |

## 3.5 Timeline colours

| Lane | Colour | Shows |
|---|---|---|
| Video | Picture strip | Small pictures from the clip, with the file name |
| Captions | Amber | The words of the caption |
| Text | Purple | The words of the text |
| Graphics | Green | The name of the sticker, shape or logo |
| Voiceover | Rose | Sound wave and file name |
| Clip sound, Sounds and Music | Blue | Sound wave and file name |

## 3.6 Words

- Use short, everyday words. Use the same word for the same thing on every screen.

- Do not show stage names, version codes or internal names. The preset that is stored as tiktok_bold is shown as Bold.

- A message says what happened, what is safe, and what to do.

- A delete button names what it deletes or asks first.

# 4. Screens by stage

A stage may show only the screens, tools and lanes that it delivers. Figures 22, 23, 25 and 26 start in R1 and stay the same in later stages.

## 4.1 R1: Social canvas

A vertical reel can be created, reframed, saved and exported. Media is the only tool.

### Screen 1. Start page

[The figure picture is here]

Figure 1. Start page | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §10.2, §12 items 1 and 2 |
| Purpose | Find a reel, start a new one, or open a sequence that was made in Video Studio. |
| Visible controls | New Reel; project filter; sort order; a More menu on every reel; Open on each Video Studio sequence. |
| Selected item and properties | Nothing is selected. Reels have upright 9:16 thumbnails with their length. |
| Behaviour and result | Opening a reel goes to the workspace. This page has no Save, Undo or Export, because no reel is open. |

### Screen 2. Start page: first use

[The figure picture is here]

Figure 2. Start page: first use | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §10.2, §12 item 1 |
| Purpose | Explain the first step when there are no reels. |
| Visible controls | New Reel, once. |
| Selected item and properties | Nothing to select. |
| Behaviour and result | New Reel opens the dialog in Figure 5. No second button competes with it. |

### Screen 3. Start page: loading

[The figure picture is here]

Figure 3. Start page: loading | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §10.2 |
| Purpose | Show that reels are on their way. |
| Visible controls | New Reel stays available. |
| Selected item and properties | Grey shapes hold the places of the reels. |
| Behaviour and result | The shapes are replaced by the reels, and nothing jumps. |

### Screen 4. Start page: could not load

[The figure picture is here]

Figure 4. Start page: could not load | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §10.2 |
| Purpose | Say what happened and what to do. |
| Visible controls | Try again. |
| Selected item and properties | New Reel is hidden, because it cannot work without the local server. |
| Behaviour and result | Try again loads the page again. The message says the reels are still saved. |

### Screen 5. New Reel, with More open

[The figure picture is here]

Figure 5. New Reel, with More open | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §5.4, §10.2, §12 item 1 |
| Purpose | Create a reel in the right shape, without knowing the sizes. |
| Visible controls | Name; Project; Made for; four shapes; More; Cancel; Create reel. |
| Selected item and properties | The user has chosen TikTok video, so 9:16 Vertical, 1080 × 1920, is selected. The dialog first opens with My own choice, 9:16 and 30 frames per second. 24, 25 and 29.97 are inside More. |
| Behaviour and result | Made for chooses the shape (Figure 5A). Create reel opens an empty workspace (Figure 7). The frame rate cannot be changed later, and the dialog says so. |

### Screen 5A. New Reel: the Made for list

[The figure picture is here]

Figure 5A. New Reel: the Made for list | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §10.2, §12 item 1 |
| Purpose | Let the user choose where the video will be posted, instead of a size. |
| Visible controls | Made for list with eight kinds of post and My own choice; four shapes; Cancel; Create reel. |
| Selected item and properties | 1: the list is open. 2: Instagram post has chosen 4:5 Portrait. 3: the user chose 1:1, so Made for changed to My own choice. |
| Behaviour and result | A choice in the list selects one of the same four shapes at once. It does not change the frame rate or the safe zones, and it does not post anything. Only the shape is saved with the reel. The platform shapes are provisional suggestions and have not been checked against official platform guidance (section 8.1). Project and More are left out of this picture to save space. |

### Screen 6. Main workspace at 1440 × 900

[The figure picture is here]

Figure 6. Main workspace at 1440 × 900 | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §10.2, §12 items 4, 5 and 8 |
| Purpose | Edit a reel: place, trim, split and reframe clips. |
| Visible controls | Media tool with Import; shape picker; safe zones; playback; timeline tools; Save and Export. |
| Selected item and properties | intro-talk.mp4 is selected in the timeline, in Media and in the properties: Fit or Fill, Scale, Position, Auto reframe, Crop, Speed and Volume. |
| Behaviour and result | Media is the only tool in R1. Lanes are Video, Captions, Clip sound and Music. Preview differences appears beside Safe zones only when there is something to report (Figure 17). |

### Screen 7. New, empty reel

[The figure picture is here]

Figure 7. New, empty reel | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §10.2, §12 item 4 |
| Purpose | Lead the user to the first import. |
| Visible controls | Choose files, or drop files on the panel. |
| Selected item and properties | Nothing is selected. Properties says what to do next. |
| Behaviour and result | Export, Split, Delete and Duplicate are turned off until there is a clip. |

### Screen 8. Import, with every file state

[The figure picture is here]

Figure 8. Import, with every file state | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §3.1, §12 item 4 |
| Purpose | Show the progress of each file, and fix one file without starting again. |
| Visible controls | Cancel all; Choose another, Retry and Remove on a failed file. |
| Selected item and properties | States shown: ready, could not be read, upload stopped, uploading 62%, waiting. |
| Behaviour and result | Files upload one after another. A failed file does not stop the others. Retry sends only that file again. Editing continues during an import. |

### Screen 9. Reframe by hand

[The figure picture is here]

Figure 9. Reframe by hand | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §12 item 6 |
| Purpose | Move and scale the picture inside the frame. |
| Visible controls | Drag the picture; drag a corner to scale; Scale and Position fields; Auto reframe; Crop; Reset framing. |
| Selected item and properties | Scale is 120%. Position X is 0.0% because the picture has snapped to the centre line. Position Y is 3.0%. |
| Behaviour and result | Arrow keys move the picture 1%, and Shift with an arrow moves it 10%. Parts outside the frame are dimmed. Each change is one Undo step. |

### Screen 10. Crop

[The figure picture is here]

Figure 10. Crop | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §12 item 4 |
| Purpose | Cut the edges off a clip before it is framed. |
| Visible controls | Edge and corner handles; Left, Right, Top and Bottom; Reset crop; Cancel; Apply crop. |
| Selected item and properties | studio-wide.mp4: left 38%, right 12%, top 8%, bottom 0%. |
| Behaviour and result | Apply crop is one Undo step. Cancel changes nothing. The original file is never changed. |

### Screen 11. Auto reframe: face found

[The figure picture is here]

Figure 11. Auto reframe: face found | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §3.1, §12 item 4 |
| Purpose | Place a person in the middle of the upright frame in one step. |
| Visible controls | Undo; Crop; the normal framing fields. |
| Selected item and properties | studio-wide.mp4. Position X changed from 0 to −50.6%. |
| Behaviour and result | The green box shows the face that was found. It is a guide and is not exported. Framing can still be changed by hand. Illustration only: the face box was placed by hand, and no face detector was run. |

### Screen 12. Auto reframe: no face found

[The figure picture is here]

Figure 12. Auto reframe: no face found | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §3.1, §12 item 4 |
| Purpose | Say honestly that nothing was found. |
| Visible controls | Use Fit; Crop; the normal framing fields. |
| Selected item and properties | coast-wide.mp4. Scale and Position have not changed. |
| Behaviour and result | The framing stays as it was. The user frames the clip by hand or uses Fit. |

### Screen 13. Auto reframe: before and after

[The figure picture is here]

Figure 13. Auto reframe: before and after | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §3.1, §12 item 4 |
| Purpose | Explain the effect of Auto reframe to the reader of this document. |
| Visible controls | None. This comparison is not an app screen. |
| Selected item and properties | Dashed frame: the centre of the clip. Solid frame: the part that is shown after Auto reframe. |
| Behaviour and result | The same source file is used in both. Only the position has changed. |

### Screen 14. Safe zones on

[The figure picture is here]

Figure 14. Safe zones on | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §5.8, §12 item 7 |
| Purpose | See which parts of the picture an app may cover. |
| Visible controls | Switch; None; Platform A; Platform B; My custom zone; Adjust margins in Settings. |
| Selected item and properties | Platform A is on. Each area has its own colour, edge and name: top, right and bottom. |
| Behaviour and result | The zones are labelled “approximate interface areas”. They are guides only and are never exported. |

### Screen 15. Settings: safe zones

[The figure picture is here]

Figure 15. Settings: safe zones | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §5.8, §12 item 7 |
| Purpose | Check where each zone comes from, and adjust it. |
| Visible controls | New custom zone; four margins; Reset; two switches; Cancel; Save. |
| Selected item and properties | Platform A (example), with top 11%, right 15%, bottom 19% and left 0%. Both platforms are example data. No platform guidance has been checked. |
| Behaviour and result | A real zone shows its source, the date it was checked, and Published or Estimated. The key below the list explains both words. Settings belong to the user, not to the reel. |

### Screen 16. Timeline in detail

[The figure picture is here]

Figure 16. Timeline in detail | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §10.2, §12 item 8 |
| Purpose | Show trimming, snapping, locking and the four lanes at full size. |
| Visible controls | Split; Delete; Duplicate; Snap; Zoom; Fit; Shortcuts; show, mute and lock on each lane. |
| Selected item and properties | teapot.mp4 is selected. Its right edge snaps to the next clip at the yellow line. The Music lane is locked. |
| Behaviour and result | S splits. Delete leaves a gap, and Shift with Delete closes it. Comma and full stop move one frame. |

### Screen 17. Preview differences

[The figure picture is here]

Figure 17. Preview differences | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §5.2.1, §12 item 5 |
| Purpose | Be honest when the preview is not the same as the exported video. |
| Visible controls | Preview differences; Close. |
| Selected item and properties | A sequence from Video Studio with a transition, a colour look and a second video layer at the playhead. |
| Behaviour and result | Lists only what is active at the playhead, as Approximate or Not shown. The button is hidden when there are no differences. |

### Screen 18. Export

[The figure picture is here]

Figure 18. Export | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §11 (R1), §12 item 9 |
| Purpose | Choose how the reel is exported. |
| Visible controls | Duplicate as 1:1, 4:5 or 16:9; three caption choices; File name; Quality; Cancel; Start export. |
| Selected item and properties | 9:16 matches this reel. Captions are burned into the picture. |
| Behaviour and result | The export always uses the shape of the reel. “Duplicate as” makes a new reel, and this one does not change. A basic subtitle file (SRT) is included in R1. |

### Screen 19. Exporting

[The figure picture is here]

Figure 19. Exporting | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §12 item 9 |
| Purpose | Show progress without blocking the user. |
| Visible controls | Cancel export; Close and keep editing. |
| Selected item and properties | Version 14 of the reel, at 46%. |
| Behaviour and result | The window can be closed, and the export carries on. Later changes are not in this file. Progress is also in Processing Queue. |

### Screen 20. Export results

[The figure picture is here]

Figure 20. Export results | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §12 item 9 |
| Purpose | Give a clear end to every export. |
| Visible controls | Download; Retry; Cancel export; Close. |
| Selected item and properties | Waiting, finished, finished with a subtitle file, failed, cancelled, and interrupted. |
| Behaviour and result | Retry exports the same version again. Every message says if a file was made and that the reel is safe. Export history arrives in R7. |

### Screen 21. Open a wide sequence

[The figure picture is here]

Figure 21. Open a wide sequence | R1

| Item | Specification |
|---|---|
| Stage and R0 source | R1. R0 §6.3 |
| Purpose | Let the user choose what happens to a 16:9 sequence. |
| Visible controls | Continue in 16:9; Duplicate as 9:16; Cancel. |
| Selected item and properties | “Studio tour”, 16:9, made in Video Studio. |
| Behaviour and result | Duplicate as 9:16 makes a new sequence. The wide original is never changed. |

### Screen 22. Save states

[The figure picture is here]

Figure 22. Save states | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §5.3.2, §10.2 |
| Purpose | Show at any time if the work is saved. |
| Visible controls | Save; Save now; Load the newer version. |
| Selected item and properties | Saved, unsaved changes, saving, not saved, and changed in another tab. |
| Behaviour and result | If the server does not answer, changes stay in the tab and are saved when it answers again. |

### Screen 23. Changed in two tabs

[The figure picture is here]

Figure 23. Changed in two tabs | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §5.3.2, §5.3.5 |
| Purpose | Let the user decide which version to keep. |
| Visible controls | Load the other version; Save mine as a copy; Keep mine. |
| Selected item and properties | Version 15 was saved in another tab. This tab also has changes. |
| Behaviour and result | Nothing is merged by itself. The version that is not chosen stays in the history. |

### Screen 24. Made with a newer editor

[The figure picture is here]

Figure 24. Made with a newer editor | R2 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R2 onward. R0 §5.3.4, §5.3.6 |
| Purpose | Protect a sequence when the open page is out of date. |
| Visible controls | Reload page; Back to Reels & Shorts. |
| Selected item and properties | The sequence is not shown. |
| Behaviour and result | Reload page fetches the current editor. Nothing can be saved from the old page, so nothing is lost. |

### Screen 25. Delete a reel

[The figure picture is here]

Figure 25. Delete a reel | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §10.2 |
| Purpose | Prevent a reel from being deleted by mistake. |
| Visible controls | Cancel; Delete. |
| Selected item and properties | “Balloon morning”. |
| Behaviour and result | The reel is removed from the project, and the media files stay. The existing app has no Undo for this, so it asks first. |

### Screen 26. Delete a file that is in use

[The figure picture is here]

Figure 26. Delete a file that is in use | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §3.1 |
| Purpose | Explain the two ways to delete, and protect a reel that uses the file. |
| Visible controls | Remove; Delete permanently; Cancel. |
| Selected item and properties | teapot.mp4, used in one sequence. |
| Behaviour and result | Remove hides the file, and it can be restored. Delete permanently is turned off while a sequence uses the file. |

## 4.2 R2: Caption designer

Captions get word times, styles and fixed animations. Video Studio shows them as read-only.

### Screen 27. Caption designer: style

[The figure picture is here]

Figure 27. Caption designer: style | R2

| Item | Specification |
|---|---|
| Stage and R0 source | R2. R0 §6.2, §11 (R2) |
| Purpose | Give captions a style, for all of them or for one. |
| Visible controls | Seven presets; Font; Size; Text colour; Highlight; two switches; Use this style for. |
| Selected item and properties | The Karaoke preset. The second caption is selected, and “morning” is highlighted. |
| Behaviour and result | The preview changes at once. Changing a preset by hand makes it Custom. One caption is marked Estimated timing. |

### Screen 28. Caption designer: word times

[The figure picture is here]

Figure 28. Caption designer: word times | R2

| Item | Specification |
|---|---|
| Stage and R0 source | R2. R0 §4.1 (E6), §6.2 |
| Purpose | Show and correct when each word is highlighted. |
| Visible controls | Speech recognition; Set by hand; Estimated; start and end of every word. |
| Selected item and properties | “Pour slowly, then wait”. The times are estimated, and “Pour” is highlighted. |
| Behaviour and result | Estimated times are always labelled and never shown as checked. Changing a time by hand sets the source to Set by hand. |

### Screen 29. Caption designer: animation

[The figure picture is here]

Figure 29. Caption designer: animation | R2

| Item | Specification |
|---|---|
| Stage and R0 source | R2. R0 §5.6, §6.2 |
| Purpose | Choose one of the fixed caption animations. |
| Visible controls | Word by word; Karaoke fill; Pop word; Typewriter; None; Length; Movement; Play preview; Reset. |
| Selected item and properties | Word by word, 0.30 s, slows down at the end. |
| Behaviour and result | The list is fixed. There are no keyframes, curves or timing graphs. |

### Screen 30. Caption states

[The figure picture is here]

Figure 30. Caption states | R2

| Item | Specification |
|---|---|
| Stage and R0 source | R2. R0 §4.1 (E6), §11 (R2) |
| Purpose | Cover the other states of the Captions panel. |
| Visible controls | Transcribe speech; Write a caption; Cancel; Try again; Unlock the lane; Save. |
| Selected item and properties | Empty, working, no speech found, failed, loading, estimated timing, lane locked, and input mistake. |
| Behaviour and result | A failed transcription never changes the captions. An input mistake names the problem beside the field. |

### Screen 31. Captions in Video Studio

[The figure picture is here]

Figure 31. Captions in Video Studio | R2 to R7

| Item | Specification |
|---|---|
| Stage and R0 source | R2 to R7. R0 §6.3 |
| Purpose | Show new caption features safely in Video Studio. |
| Visible controls | The normal Video Studio controls. Caption fields have no controls. |
| Selected item and properties | The second caption, marked Read-only. |
| Behaviour and result | “Edit in Reels & Shorts” is a label with an instruction. It is not a button or a switch. Direct switching arrives in R8. |

### Screen 32. Export with estimated timing

[The figure picture is here]

Figure 32. Export with estimated timing | R2

| Item | Specification |
|---|---|
| Stage and R0 source | R2. R0 §4.1 (E6), §11 (R2) |
| Purpose | Tell the user before export which captions may not match the voice. |
| Visible controls | The controls of Figure 18, and Check the words. |
| Selected item and properties | 1 of 5 captions has estimated timing. |
| Behaviour and result | Check the words goes to that caption (Figure 28). Export is still allowed. This part does not exist in R1. |

## 4.3 R3: Multitrack timeline

Text and graphics get their own lanes.

### Screen 33. Text and Graphics lanes

[The figure picture is here]

Figure 33. Text and Graphics lanes | R3

| Item | Specification |
|---|---|
| Stage and R0 source | R3. R0 §11 (R3) |
| Purpose | Arrange several elements on their own lanes. |
| Visible controls | Starts and Ends; move a lane up or down; show and lock on each lane. |
| Selected item and properties | The text “Morning tea ritual”, 0:00.4 to 0:05.4. |
| Behaviour and result | A lane that is higher in the list is drawn on top. Captions are always on top. The text and graphics are ready-made examples that show timeline editing. The tools to create them arrive in R4, so they are not shown. |

### Screen 34. Timeline with all lanes

[The figure picture is here]

Figure 34. Timeline with all lanes | R3

| Item | Specification |
|---|---|
| Stage and R0 source | R3. R0 §11 (R3) |
| Purpose | Show ordering, snapping, locking and keyboard use across lanes. |
| Visible controls | The same timeline tools as R1. |
| Selected item and properties | cup.png is selected with the keyboard and snaps to the start of a caption. |
| Behaviour and result | Captions is locked, and Clip sound is muted. Trim, split, snap, lock and hide work the same way on every lane. The text and graphics are ready-made examples, as in Figure 33. |

## 4.4 R4: Graphics and templates

Text, graphics, stickers, templates and brand kits arrive as tools.

### Screen 35. Text

[The figure picture is here]

Figure 35. Text | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §6.2, §11 (R4) |
| Purpose | Add and style words on the picture. |
| Visible controls | Six styles; Add text; Font; Weight; Size; Colour; Opacity; Position; Shadow. |
| Selected item and properties | “Morning tea ritual”, 132 px, white, at X 50% and Y 62%. |
| Behaviour and result | The text can be dragged in the preview or typed as numbers. A new text starts at the playhead. |

### Screen 36. Graphics, button and logo

[The figure picture is here]

Figure 36. Graphics, button and logo | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §6.2, §11 (R4) |
| Purpose | Add shapes, a call to action and a logo. |
| Visible controls | Four shapes; two button styles; Import a logo; Words; two colours; Size; Opacity; Position. |
| Selected item and properties | The button “Save this recipe”, at X 50% and Y 93%. |
| Behaviour and result | The panel says that viewers cannot press the button in an exported video. |

### Screen 37. Stickers

[The figure picture is here]

Figure 37. Stickers | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §4.1 (E7), §5.7 |
| Purpose | Add a small picture from a safe set. |
| Visible controls | Built in; My stickers; Import; Size; Turn; Opacity; Position; Replace; Flip. |
| Selected item and properties | The cup sticker, size 25%, at X 83% and Y 41%. |
| Behaviour and result | Built-in stickers are made for AI Kinz Studio. “No credit is needed” is shown for the selected sticker. |

### Screen 38. Import a sticker or logo

[The figure picture is here]

Figure 38. Import a sticker or logo | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §5.7 |
| Purpose | Make the user’s responsibility clear before import. |
| Visible controls | Sticker or Logo; confirmation; Cancel; Import. |
| Selected item and properties | my-leaf-sticker.png, 800 × 800, with a clear background. The window has just opened, so the confirmation is not ticked. |
| Behaviour and result | Import stays turned off until the user ticks the confirmation. It is never ticked in advance. Only PNG pictures are accepted. |

### Screen 39. Template preview

[The figure picture is here]

Figure 39. Template preview | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §11 (R4) |
| Purpose | Try a template before it changes anything. |
| Visible controls | Template gallery; Apply template; Close preview. |
| Selected item and properties | “Morning routine”. Its list of needed clips is complete. |
| Behaviour and result | The preview says Not applied yet, and the timeline is unchanged. Close preview returns to the reel. |

### Screen 40. Template applied

[The figure picture is here]

Figure 40. Template applied | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §11 (R4) |
| Purpose | Show what the template added, and let the user change it. |
| Visible controls | Undo; Change; Replace on every clip; a link to every added item. |
| Selected item and properties | Five added items: text, two stickers, a button and a caption style. |
| Behaviour and result | Undo removes the whole template in one step. Everything on the new lanes is a normal, editable item. |

### Screen 41. New Reel with a template

[The figure picture is here]

Figure 41. New Reel with a template | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §10.2, §11 (R4) |
| Purpose | Start from a template instead of an empty reel. |
| Visible controls | The controls of Figure 5, with Made for, and Start with. |
| Selected item and properties | “Morning routine”. Empty reel is always the first choice. |
| Behaviour and result | Start with appears in this dialog only from R4. |

### Screen 42. Brand kit

[The figure picture is here]

Figure 42. Brand kit | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §11 (R4) |
| Purpose | Use the same logo, colours and fonts in every reel. |
| Visible controls | New; choose a kit; four “Apply it to” boxes; Apply brand kit. |
| Selected item and properties | “Morning Tea”, applied to one text and five captions. |
| Behaviour and result | The user chooses what the kit may change. One Undo takes it back. |

### Screen 43. Template, brand kit and sticker states

[The figure picture is here]

Figure 43. Template, brand kit and sticker states | R4

| Item | Specification |
|---|---|
| Stage and R0 source | R4. R0 §5.7, §11 (R4) |
| Purpose | Cover the other states of the R4 panels. |
| Visible controls | Try again; Create a brand kit; Import; Restore the file; Replace; Delete from the reel. |
| Selected item and properties | Eight states, from loading to a missing sticker file. |
| Behaviour and result | An export does not start while a used file is missing. The message says how to fix it. |

### Screen 44. Export with a credit

[The figure picture is here]

Figure 44. Export with a credit | R4, only if needed

| Item | Specification |
|---|---|
| Stage and R0 source | R4, only if needed. R0 §4.2 (E14), §5.7 |
| Purpose | Help the user give credit when an item requires it. |
| Visible controls | Copy; credits card switch; Cancel; Start export. |
| Selected item and properties | One example item with an example licence. The credits card is off. |
| Behaviour and result | credits.txt is always included when a credit is needed. Nothing is added to the video unless the user turns it on. This part is hidden when no item needs a credit. |

## 4.5 R5: Audio

A simple mix, voiceover and imported sounds.

### Screen 45. Audio mix

[The figure picture is here]

Figure 45. Audio mix | R5

| Item | Specification |
|---|---|
| Stage and R0 source | R5. R0 §4.1 (E8), §11 (R5) |
| Purpose | Balance the voice, the clips and the music. |
| Visible controls | Three volumes with mute; Lower the music when someone speaks; Fade in; Fade out; Replace. |
| Selected item and properties | soft-guitar.mp3, −14 dB, with fades of 0.5 s and 1.5 s. |
| Behaviour and result | Music comes only from files that the user imports. The same mixer is used by Video Studio. |

### Screen 46. Voiceover: recording

[The figure picture is here]

Figure 46. Voiceover: recording | R5

| Item | Specification |
|---|---|
| Stage and R0 source | R5. R0 §11 (R5) |
| Purpose | Record a voice while the reel plays. |
| Visible controls | Stop; microphone list. |
| Selected item and properties | A recording that started at 0:06.4 and is now at 0:10.4. |
| Behaviour and result | The reel plays during the recording, and the new clip grows on the Voiceover lane. |

### Screen 47. Voiceover states

[The figure picture is here]

Figure 47. Voiceover states | R5

| Item | Specification |
|---|---|
| Stage and R0 source | R5. R0 §11 (R5) |
| Purpose | Cover permission, problems and the finished recording. |
| Visible controls | Record; Start recording; Play; Record again; Discard; Use recording; Try again; Import a recording. |
| Selected item and properties | Before the first recording, waiting for permission, ready, stopped, blocked, and no microphone. |
| Behaviour and result | A recording is kept as normal project media. Nothing leaves the computer. |

### Screen 48. Sounds

[The figure picture is here]

Figure 48. Sounds | R5

| Item | Specification |
|---|---|
| Stage and R0 source | R5. R0 §11 (R5) |
| Purpose | Add short sounds that the user has imported. |
| Visible controls | Search; Import; play a sound; Volume; Fade in; Fade out; Starts; Ends. |
| Selected item and properties | pour-water.wav on the Sounds lane, 0:10.9 to 0:13.9. |
| Behaviour and result | Sounds can be heard before they are added. No online sound library is offered. |

### Screen 49. Sounds: other states

[The figure picture is here]

Figure 49. Sounds: other states | R5

| Item | Specification |
|---|---|
| Stage and R0 source | R5. R0 §11 (R5) |
| Purpose | Cover loading, empty and error states. |
| Visible controls | Import sounds; Try again. |
| Selected item and properties | Loading, empty, could not load, and import failed. |
| Behaviour and result | A failed file does not affect the others, and the message names a format that works. |

## 4.6 R6: Effects and transitions

A fixed list of movements, transitions and a constant blur. There is no keyframe editor.

### Screen 50. Text motion, in and out

[The figure picture is here]

Figure 50. Text motion, in and out | R6

| Item | Specification |
|---|---|
| Stage and R0 source | R6. R0 §5.6, §6.2 |
| Purpose | Make an element arrive and leave with a fixed movement. |
| Visible controls | Eight choices; In, While shown and Out; Animation; Length; Movement; Play preview. |
| Selected item and properties | Text “Morning tea ritual”, Slide up, 0.40 s, slows down at the end. |
| Behaviour and result | Length is from 0.1 to 2 s. Out plays the same movement in reverse. The faint copy and the arrow are guides. |

### Screen 51. Slow zoom

[The figure picture is here]

Figure 51. Slow zoom | R6

| Item | Specification |
|---|---|
| Stage and R0 source | R6. R0 §5.6, §6.2 |
| Purpose | Add a gentle movement to a clip. |
| Visible controls | Slow zoom; Pan left; Pan right; Amount; Play preview. |
| Selected item and properties | cup-closeup.mp4, amount 1.12. The allowed amount is 1.0 to 1.3. |
| Behaviour and result | The yellow frame shows the start size. Only these three named movements exist. |

### Screen 52. Transition

[The figure picture is here]

Figure 52. Transition | R6

| Item | Specification |
|---|---|
| Stage and R0 source | R6. R0 §5.2.1, §11 (R6) |
| Purpose | Join two clips with a transition. |
| Visible controls | None; Fade; two wipes; Slide up; Circle; Length; Remove transition. |
| Selected item and properties | Fade, 0.50 s, between teapot.mp4 and cup-closeup.mp4. |
| Behaviour and result | Preview differences opens with “Transition: Approximate”. The exported video is the correct version. |

### Screen 53. Blur

[The figure picture is here]

Figure 53. Blur | R6

| Item | Specification |
|---|---|
| Stage and R0 source | R6. R0 §5.2.1, §11 (R6) |
| Purpose | Blur a clip, for example behind a title. |
| Visible controls | On and off; Amount; Reset. |
| Selected item and properties | tea-table.png, on, 35%. |
| Behaviour and result | The amount is the same from start to end. Blur is never animated. The preview is approximate. |

## 4.7 R7: Export and polish

Social presets, export history and recovery.

### Screen 54. Export with social presets

[The figure picture is here]

Figure 54. Export with social presets | R7

| Item | Specification |
|---|---|
| Stage and R0 source | R7. R0 §11 (R7) |
| Purpose | Use a ready preset for a social post. |
| Visible controls | Four presets; Duplicate as; three caption choices; Quality; Loudness; Export history; Start export. |
| Selected item and properties | Vertical reel matches this reel. Captions are burned into the picture. 1 of 5 captions has estimated timing. |
| Behaviour and result | Presets never change the shape of the reel. The separate subtitle file (SRT) is the same choice as in R1. When it is selected, the small preview shows no captions, and the message says: “Estimated timing affects word highlighting in burned-in captions only. The SRT file contains caption text and cue start/end times, without word highlighting.” Platform names are not used here, because no export limits of any platform have been checked. |

### Screen 55. Export history

[The figure picture is here]

Figure 55. Export history | R7

| Item | Specification |
|---|---|
| Stage and R0 source | R7. R0 §11 (R7) |
| Purpose | Find, retry, cancel and download exports of this reel. |
| Visible controls | Cancel; Download; Retry; select; Clear selection; Delete selected; New export; Close. |
| Selected item and properties | Two old entries are selected. Exports that are still running cannot be selected. |
| Behaviour and result | Cancelling one export does not affect another. Newest is first. Every entry names its version. |

### Screen 56. Export history: other states

[The figure picture is here]

Figure 56. Export history: other states | R7

| Item | Specification |
|---|---|
| Stage and R0 source | R7. R0 §11 (R7) |
| Purpose | Cover the states of the list and of one entry. |
| Visible controls | Export this reel; Try again; Retry; Go to the clip; Download; Export again. |
| Selected item and properties | Loading, empty, could not load, failed, done, and file removed later. |
| Behaviour and result | A failed export names the cause and the next step. The number of estimated captions is kept with the result. |

## 4.8 R8: Video Studio integration

The user can switch between the two editors.

### Screen 57. Switch to Video Studio

[The figure picture is here]

Figure 57. Switch to Video Studio | R8

| Item | Specification |
|---|---|
| Stage and R0 source | R8. R0 §6.3, §11 (R8) |
| Purpose | Move the open reel to the other editor. |
| Visible controls | Editor switch; Stay here. |
| Selected item and properties | The last change is being saved. |
| Behaviour and result | The change is saved first. If it cannot be saved, the user stays here and nothing is lost. The switch does not exist before R8. |

### Screen 58. The same reel in Video Studio

[The figure picture is here]

Figure 58. The same reel in Video Studio | R8

| Item | Specification |
|---|---|
| Stage and R0 source | R8. R0 §6.3, §11 (R8) |
| Purpose | Continue with the same sequence in Video Studio. |
| Visible controls | Editor switch; the normal Video Studio controls. |
| Selected item and properties | The same text is still selected, at 0:03.12. |
| Behaviour and result | Nothing is converted or copied, because both editors use one sequence. The switch leads back in the same way. |

### Screen 59. Complete workspace at 1440 × 900

[The figure picture is here]

Figure 59. Complete workspace at 1440 × 900 | R8

| Item | Specification |
|---|---|
| Stage and R0 source | R8. R0 §10.2, §11 (R8) |
| Purpose | Show the finished editor with every stage delivered. |
| Visible controls | Nine tools; editor switch; seven of the eight kinds of lane. |
| Selected item and properties | The cup sticker, with Pop, 0.30 s. |
| Behaviour and result | This picture is the end state. The eighth lane, Sounds, appears when the reel has sounds (Figure 48). No earlier stage may show tools that are not yet delivered. |

# 5. States

Each state below is drawn in the figure named beside it. A state that is only described is listed in section 9.

| State | Figures | Rule |
|---|---|---|
| Loading | 3, 30, 43, 49, 56 | Grey shapes in the final layout. Other parts of the page stay usable. |
| Empty | 2, 7, 30, 43, 49, 56 | One sentence and one action that works. |
| Working | 8, 19, 30, 46, 55 | Progress in words and numbers. Editing continues. |
| Could not load | 4, 43, 49, 56 | Try again, and say that the work is safe. |
| Failed | 8, 20, 30, 49, 55, 56 | Name the file and the cause. Give the next step. |
| Cancelled and interrupted | 20, 55 | Say that no file was made. Offer Retry. |
| Saved, unsaved, saving, not saved | 22 | Always in the same place in the top bar. |
| Changed in another tab | 22, 23 | A quiet bar if nothing can be lost. A question if both tabs have changes. |
| Page is out of date | 24 | Show only Reload page and the way back. |
| Delete | 25, 26 | Say what is deleted and what is kept. Block it when it would break a reel. |
| Turned off | 7, 8, 30, 64 | Keep the control in place and give the reason in words. |
| Input mistake | 30, 64 | Red edge, icon and one sentence beside the field. |
| Estimated timing | 27, 28, 30, 32, 54, 56 | Label it in the list, in the properties and at export. |
| Missing file | 26, 43 | Offer Restore or Replace. Do not start an export. |
| Long names and long text | 64 | Keep the start and the end of a file name. Show the full name on hover and focus. |
| Keyboard focus | 34, 64 | A 3 px yellow ring with a 2 px gap. |

## 5.1 Undo

Every change to a reel is one Undo step, including Auto reframe, a template and a brand kit. Deleting a whole reel, and deleting a file permanently, cannot be undone. Both ask first.

## 5.2 Reload and recovery

After a reload, the last saved version opens. If a change could not be saved, the app says so before the page is closed. Exports carry on when the page is closed, and are marked Interrupted if the app itself stops.

# 6. Small windows and accessibility

| Window width | Layout | Figure |
|---|---|---|
| 1440 px and wider | All panels are open. Extra space goes to the preview and the timeline. | 6 |
| 1280 to 1439 px | All panels are open, with the smaller panel widths. | 60 |
| 1024 to 1279 px | The tool panel is a drawer over the preview. Properties stay open. | 61, 62 |
| Below 1024 px | A message asks for a wider window. The reel stays saved. | 63 |

### Screen 60. Workspace at 1280 × 900

[The figure picture is here]

Figure 60. Workspace at 1280 × 900 | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §10.2 |
| Purpose | Keep all panels visible on a smaller screen. |
| Visible controls | The same controls as Figure 6. |
| Selected item and properties | Tool panel 280 px, properties 320 px, preview 544 px wide. |
| Behaviour and result | The panels become narrower. No control is removed and no text is smaller than 12 px. |

### Screen 61. Workspace at 1024 × 900, tool panel closed

[The figure picture is here]

Figure 61. Workspace at 1024 × 900, tool panel closed | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §10.2 |
| Purpose | Give the preview the most room. |
| Visible controls | Media opens the tool panel. |
| Selected item and properties | intro-talk.mp4. No tool is open, so none is highlighted. |
| Behaviour and result | Below 1280 px the tool panel is a drawer. Properties and the timeline stay in place. |

### Screen 62. Workspace at 1024 × 900, tool panel open

[The figure picture is here]

Figure 62. Workspace at 1024 × 900, tool panel open | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §10.2 |
| Purpose | Reach the media without leaving the workspace. |
| Visible controls | Close the panel; Import; filters. |
| Selected item and properties | Media is open over the left part of the preview. The picture moves to the free space. |
| Behaviour and result | Selecting Media again, or Escape, closes the drawer. Keyboard focus returns to Media. |

### Screen 63. Window narrower than 1024

[The figure picture is here]

Figure 63. Window narrower than 1024 | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §10.2 |
| Purpose | Explain why the editor is not shown. |
| Visible controls | Back to Reels & Shorts. |
| Selected item and properties | The window in this example is 900 px wide. |
| Behaviour and result | The editor returns by itself when the window is wide enough. The reel is saved. |

### Screen 64. Keyboard, long text and turned-off controls

[The figure picture is here]

Figure 64. Keyboard, long text and turned-off controls | R1 onward

| Item | Specification |
|---|---|
| Stage and R0 source | R1 onward. R0 §10.2, §12 (Keyboard/axe test) |
| Purpose | Set one rule for each of these cases. |
| Visible controls | Focus ring on a button, a text box and a timeline item; shortcuts. |
| Selected item and properties | Keyboard focus, long file name, long text, turned-off controls, input mistakes, and status messages. |
| Behaviour and result | Every turned-off control has a reason. Every status has an icon and words, not colour alone. The message about a long caption is advice, not a limit. |

## 6.1 Keyboard

| Key | Action |
|---|---|
| Tab and Shift + Tab | Move through the top bar, tools, tool panel, preview, properties and timeline, in that order |
| Ctrl + arrow keys | Move between items and lanes on the timeline |
| Space | Play or pause |
| S | Split at the playhead |
| Delete, Shift + Delete | Delete and leave a gap, delete and close the gap |
| Comma and full stop | Move the selected item one frame |
| Arrow keys, Shift + arrow keys | Move the picture 1% or 10%, when the preview has focus |
| Ctrl + Z, Ctrl + Shift + Z | Undo, redo |
| Ctrl + S | Save |
| Escape | Close a dialog, a list or the drawer. Focus returns to the control that opened it |
| ? | Show all shortcuts |

## 6.2 Other rules

- Text has a contrast of at least 4.5:1, except text on turned-off controls. Every turned-off control also has a reason in normal text.

- Every drag has another way: number fields, arrow keys or buttons.

- Icon buttons have a name for screen readers and a hint on hover and on focus.

- A dialog keeps keyboard focus inside it, and starts on the safest useful control.

- Progress, saved states and errors are announced without moving focus.

- If the user asks for less motion, animations in the interface stop. The video itself does not change.

## 6.3 Contrast of the main colours

| Text | Background | Contrast |
|---|---|---|
| Main text #E8EBF4 | Panel #1D2435 | 13.0:1 |
| Quiet text #9DA8BB | Panel #1D2435 | 6.5:1 |
| Quiet text #9DA8BB | Raised #252D42 | 5.7:1 |
| Tool name #B9C1D2 | Tool rail #131826 | 9.8:1 |
| Button text #151A28 | Main action #927CFF | 5.4:1 |
| Problem text #F39AA6 | Panel #1D2435 | 7.4:1 |

These values were calculated from the colour values in the design. Text over video depends on the video, so captions and titles have an outline or a shadow.

# 7. Traceability

Every figure with its stage, its exact section in R0 revision 5, and its page in this document.

| Figure | Screen | Stage | R0 revision 5 | Page |
|---|---|---|---|---|
| 1 | Start page | R1 | §10.2, §12 items 1 and 2 | 8 |
| 2 | Start page: first use | R1 | §10.2, §12 item 1 | 9 |
| 3 | Start page: loading | R1 | §10.2 | 10 |
| 4 | Start page: could not load | R1 | §10.2 | 11 |
| 5 | New Reel, with More open | R1 | §5.4, §10.2, §12 item 1 | 12 |
| 5A | New Reel: the Made for list | R1 | §10.2, §12 item 1 | 13 |
| 6 | Main workspace at 1440 × 900 | R1 | §10.2, §12 items 4, 5 and 8 | 14 |
| 7 | New, empty reel | R1 | §10.2, §12 item 4 | 15 |
| 8 | Import, with every file state | R1 | §3.1, §12 item 4 | 16 |
| 9 | Reframe by hand | R1 | §12 item 6 | 17 |
| 10 | Crop | R1 | §12 item 4 | 18 |
| 11 | Auto reframe: face found | R1 | §3.1, §12 item 4 | 19 |
| 12 | Auto reframe: no face found | R1 | §3.1, §12 item 4 | 20 |
| 13 | Auto reframe: before and after | R1 | §3.1, §12 item 4 | 21 |
| 14 | Safe zones on | R1 | §5.8, §12 item 7 | 22 |
| 15 | Settings: safe zones | R1 | §5.8, §12 item 7 | 23 |
| 16 | Timeline in detail | R1 | §10.2, §12 item 8 | 24 |
| 17 | Preview differences | R1 | §5.2.1, §12 item 5 | 25 |
| 18 | Export | R1 | §11 (R1), §12 item 9 | 26 |
| 19 | Exporting | R1 | §12 item 9 | 27 |
| 20 | Export results | R1 | §12 item 9 | 28 |
| 21 | Open a wide sequence | R1 | §6.3 | 29 |
| 22 | Save states | R1 onward | §5.3.2, §10.2 | 30 |
| 23 | Changed in two tabs | R1 onward | §5.3.2, §5.3.5 | 31 |
| 24 | Made with a newer editor | R2 onward | §5.3.4, §5.3.6 | 32 |
| 25 | Delete a reel | R1 onward | §10.2 | 33 |
| 26 | Delete a file that is in use | R1 onward | §3.1 | 34 |
| 27 | Caption designer: style | R2 | §6.2, §11 (R2) | 35 |
| 28 | Caption designer: word times | R2 | §4.1 (E6), §6.2 | 36 |
| 29 | Caption designer: animation | R2 | §5.6, §6.2 | 37 |
| 30 | Caption states | R2 | §4.1 (E6), §11 (R2) | 38 |
| 31 | Captions in Video Studio | R2 to R7 | §6.3 | 39 |
| 32 | Export with estimated timing | R2 | §4.1 (E6), §11 (R2) | 40 |
| 33 | Text and Graphics lanes | R3 | §11 (R3) | 41 |
| 34 | Timeline with all lanes | R3 | §11 (R3) | 42 |
| 35 | Text | R4 | §6.2, §11 (R4) | 43 |
| 36 | Graphics, button and logo | R4 | §6.2, §11 (R4) | 44 |
| 37 | Stickers | R4 | §4.1 (E7), §5.7 | 45 |
| 38 | Import a sticker or logo | R4 | §5.7 | 46 |
| 39 | Template preview | R4 | §11 (R4) | 47 |
| 40 | Template applied | R4 | §11 (R4) | 48 |
| 41 | New Reel with a template | R4 | §10.2, §11 (R4) | 49 |
| 42 | Brand kit | R4 | §11 (R4) | 50 |
| 43 | Template, brand kit and sticker states | R4 | §5.7, §11 (R4) | 51 |
| 44 | Export with a credit | R4, only if needed | §4.2 (E14), §5.7 | 52 |
| 45 | Audio mix | R5 | §4.1 (E8), §11 (R5) | 53 |
| 46 | Voiceover: recording | R5 | §11 (R5) | 54 |
| 47 | Voiceover states | R5 | §11 (R5) | 55 |
| 48 | Sounds | R5 | §11 (R5) | 56 |
| 49 | Sounds: other states | R5 | §11 (R5) | 57 |
| 50 | Text motion, in and out | R6 | §5.6, §6.2 | 58 |
| 51 | Slow zoom | R6 | §5.6, §6.2 | 59 |
| 52 | Transition | R6 | §5.2.1, §11 (R6) | 60 |
| 53 | Blur | R6 | §5.2.1, §11 (R6) | 61 |
| 54 | Export with social presets | R7 | §11 (R7) | 62 |
| 55 | Export history | R7 | §11 (R7) | 63 |
| 56 | Export history: other states | R7 | §11 (R7) | 64 |
| 57 | Switch to Video Studio | R8 | §6.3, §11 (R8) | 65 |
| 58 | The same reel in Video Studio | R8 | §6.3, §11 (R8) | 66 |
| 59 | Complete workspace at 1440 × 900 | R8 | §10.2, §11 (R8) | 67 |
| 60 | Workspace at 1280 × 900 | R1 onward | §10.2 | 69 |
| 61 | Workspace at 1024 × 900, tool panel closed | R1 onward | §10.2 | 70 |
| 62 | Workspace at 1024 × 900, tool panel open | R1 onward | §10.2 | 71 |
| 63 | Window narrower than 1024 | R1 onward | §10.2 | 72 |
| 64 | Keyboard, long text and turned-off controls | R1 onward | §10.2, §12 (Keyboard/axe test) | 73 |

# 8. Owner decisions

The owner agreed to the answers Q1 to Q7, and asked for Q8, on 19 December 2026. Approval of this document is a separate decision and has not been given.

| No. | Question | Decision | Figures |
|---|---|---|---|
| Q1 | Is “Edit in Reels & Shorts” a button before R8? | No. R0 §6.3 answers this. It is a read-only label with an instruction from R2 to R7. | 31 |
| Q2 | What happens when an export needs another shape? | An export keeps the shape of the reel. “Duplicate as” makes a new reel. The original is never changed. | 18, 54 |
| Q3 | When does the subtitle file arrive? | A basic SRT file is in R1 (R0 §12 item 9). Export history and polish are in R7. Section 8.2 has the details. | 18, 20, 32, 54, 55 |
| Q4 | How does blur work? | On or off, with a separate amount. The amount is constant and never animated. | 53 |
| Q5 | What is the name of the bold caption preset? | The user sees Bold. The internal name tiktok_bold does not change. | 27 |
| Q6 | What is the smallest supported width? | 1024 CSS px. Below that, a clear message asks for a wider window. | 61 to 63 |
| Q7 | Which pictures may the design use? | Scenes and products are drawn for this project. Pictures of people are synthetic and were supplied by the owner. | All |
| Q8 | Must the user know the right size for each platform? | No. The owner asked for a list in New Reel where the user chooses TikTok, Instagram and so on. The list then chooses the shape. | 5, 5A, 41 |

## 8.1 The Made for list (Q8)

| Choice | Shape it selects | Size |
|---|---|---|
| TikTok video | 9:16 Vertical | 1080 × 1920 |
| Instagram Reel, Instagram Story | 9:16 Vertical | 1080 × 1920 |
| Instagram post | 4:5 Portrait | 1080 × 1350 |
| YouTube Shorts | 9:16 Vertical | 1080 × 1920 |
| YouTube video | 16:9 Wide | 1920 × 1080 |
| Facebook Reel | 9:16 Vertical | 1080 × 1920 |
| Facebook post | 4:5 Portrait | 1080 × 1350 |
| My own choice | The shape that the user selects | Any of the four |

- These are provisional suggested shapes, not a list of every shape that a service accepts. They have not been checked against official platform guidance. Before it is built, the list is checked against the guidance of each service, with its source and date, during R1 planning. This is the same rule that R0 §5.8 has for safe zones.

- R0 §10.2 has the four shapes but no list of services, so this field is an addition. It needs no new size, export setting or saved data.

- The social export presets of R7 (Figure 54) are separate and stay in R7.

- If the user selects a shape by hand, Made for changes to My own choice. A message says so.

- The list works with the keyboard: arrow keys move, Enter chooses, and Escape closes it without a change.

## 8.2 The subtitle file in each stage (Q3)

| Stage | What the user can do | Figures |
|---|---|---|
| R1 | Choose captions burned into the picture, a separate subtitle file (SRT), or no captions. The SRT choice gives the video and one basic file with the caption text and the start and end time of each caption. | 18, 20 |
| R2 | The same three choices. New: the export window shows how many captions have estimated word timing. | 32 |
| R7 | The same three choices. New: social presets, export history, and better recovery after an error. SRT is not new in R7. | 54, 55, 56 |

R0 §11 also names an SRT option in R7. Decision Q3 settles this: the basic file is in R1 and stays the same in R7. Estimated timing affects word highlighting in burned-in captions only. An SRT file has no word highlighting.

## 8.3 Decisions that stay open in R0

- Safe-zone values: during R1 planning (R0 §4.3).

- A larger sticker set and its licence: during R4 planning (R0 §4.3).

- The tolerance for text position: with the M7 measurements (R0 §4.3).

# 9. What is not drawn

These cases are part of the design but have no figure of their own. They are not claimed as complete.

| Case | Stage | Rule until it is drawn |
|---|---|---|
| The More menu on a reel | R1 | Open, Rename, Duplicate and Delete. Delete opens Figure 25. |
| List of shapes in the workspace | R1 | Offers “Duplicate as” for the other shapes, like Figure 18. |
| The window of all shortcuts | R1 | The existing window of Video Studio, with the keys in section 6.1. |
| Workspaces in 1:1, 4:5 and 16:9 | R1 | The same layout. The picture fits the preview area. Figure 21 shows 16:9 behind its dialog. |
| Preset, Files and caption list tabs in full | R2 | The existing caption file import and export stay available under Files. |
| Creating and editing a brand kit | R4 | Name, logo, colours and two fonts in one dialog. Delete asks first. |
| Properties of shapes | R4 | Colour, edge, Size, Opacity and Position. |
| Credits end card in the video | R4 | The small preview in Figure 44 shows its content. It is drawn in full if a set that needs credit is approved. |
| Out tab, pans and every transition | R6 | The same panel as Figures 50 to 52 with other values. |
| Later tools at 1280 and 1024 px | R2 to R8 | The same rules as Figures 60 to 62. The tool rail scrolls if it is too short. |
| Switch that cannot save | R8 | The user stays in the editor, with the Not saved bar from Figure 22. |
| Phone and tablet layouts | None | Not planned. Below 1024 px, Figure 63 is shown. |

# 10. Revision history and checks

| Revision | Date | Change |
|---|---|---|
| 1 | December 2026 | First proposal, with 24 figures. |
| 2 | 19 December 2026 | Every screen drawn again. 64 figures and a cover. Owner decisions Q1 to Q7 included. |
| 2.1 | 19 December 2026 | The owner asked for Made for in New Reel (Q8). Figures 5 and 41 changed, Figure 5A added, section 8.1 added. The other figures and all figure numbers are the same. |
| 2.2 | 19 December 2026 | Corrections from the independent review. Figures 5A, 15, 38, 54 and 64 drawn again. Text of Figures 5A, 6, 11, 15, 33, 34, 38, 54, 59 and 64 updated. Section 8.2 added. The other 60 figures and all figure numbers are the same. |

## 10.1 Main corrections to Revision 1

| Point | Now | Where |
|---|---|---|
| Simple drawings | Complete screens with pictures, real controls and one continuous example. | All figures |
| Tools shown too early | Media is the only tool in R1. Each later stage adds its own tools. | Figures 6, 27, 35, 45, 50 |
| Text, font and sizes | Inter in the interface and in this document. Interface sizes in px, and no interface text below 12 px. | Section 3 |
| Estimated timing at export | The count starts in R2. It is not shown in R1. | Figures 18 and 32 |
| Caption timing source | Refers to R0 §4.1 (E6) and §6.2. | Figure 28 |
| Flow B numbering | Starts again at 1. | Section 2.3 |
| Traceability | Real page numbers and exact R0 sections. | Section 7 |
| Windows of different sizes | Composed separately for 1440, 1280 and 1024 px. | Figures 6, 60 to 63 |
| States | Drawn, or listed openly as not drawn. | Sections 5 and 9 |
| Application reference | The branch m8/impl is named. | Page 1 |

## 10.2 Checks made

- Every figure was checked by a script for cut-off text, overlaps inside panels, button text that is off centre, missing pictures and text below 12 px. No problem remained.

- Every figure and every page of the PDF was looked at.

- Page numbers in the tables were read from the finished PDF.

- The PDF was made from the DOCX, so both have the same content.

## 10.3 Known limits

- The DOCX was made and laid out with LibreOffice. Microsoft Word was not available, so page breaks may differ there. The PDF is the reference for layout.

- These are pictures, not a working product. No user test, screen reader test or automatic accessibility test was made.

- The face box in Figure 11 and the positions in Figures 11 and 13 were drawn by hand. No face detector was run.

- The platform shapes in Made for are provisional suggestions, and were not checked against official platform guidance.

- Sizes, times, margins, sound levels and licences in the figures are examples, not measurements.
