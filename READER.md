# Local reader

Open [Cited References](http://127.0.0.1:8000/) with the server running. The home screen starts blank. Only the local development reader shows **Cache**, a menu of cached editions. Opening a shared link requests its specific edition, which may require online retrieval.

## Reading privacy

Regular reading uses the shared document cache. Cited References keeps no personal reading list and removes its former Library and last-edition entries on regular startup. Reload older tabs to stop the previous reader from writing them. Browser history and bookmarks can still show document URLs. Reopening a document URL restores the linked view.

Custom citation names and personal figure labels deliberately associate data with documents in this browser. Click the brand to return home and choose **Clear saved personalizations** to remove all of them after confirmation. This preserves appearance, citation format, browser access and shared documents.

## Appearance

Open the palette in the header. Choose Classic (default), Paper, Soft Gray, Dark, Midnight or High Contrast. System follows the device’s light or dark preference and responds to changes while you read.

Choose Original (default), Warm paper, Dimmed or Inverted independently for PDF and Drawings. Return to Original when checking photographs, colors or shading. Filters affect the display only. The browser remembers your choices independently of shared links and reading history. Private tabs inherit them and discard changes on reload or exit.

## Working with a document

When processing takes a few seconds, the reader displays a waiting message. If the server is busy, your current document stays open. Use **Retry** after a few seconds to repeat the original request. Private reading allows four sessions per server process.

- Enter a US number or Google Patents URL. The Offline indicator means upstream retrieval is disabled. An unsuccessful lookup leaves the current record open.
- Click **Cited References** in the upper left to return home. Regular tabs show the formatted edition in the tab title. Private tabs keep document numbers out of the title and return to a fresh private session.
- Under the bibliography, open **Related applications** and choose a publication number. The list distinguishes editions of the same filing, direct parents and children, and other family members. In a regular tab, use Back to return or open a link in a new tab. Private links open inside the same private session. Google Patents may omit family members. Confirm the relationships against the original documents.
- Expand **Related applications** below the filing details to see the family tree derived from the opening cross-reference. Read each branch from the current edition toward earlier filings. Expand **Original paragraph** below the tree to check wording and any omitted relationships. **View in description** jumps to the original passage. If no drawer appears, check the description and PDF for other layouts.
- Choose **Claims** and expand **Claim dependency tree**. Select any claim number to jump to its source. Indented claims refer to the claim above their branch. **References** lists multiple parents. **Independent** means the reader found no explicit claim reference. Verify uncertain links against the claim text.
- Under the title, **+N more** expands the inventor list. **Show less** restores the first inventor. “Applicant (filed by)” identifies the party named in the source’s filing event. Check the cover for the exact applicant designation. “Not listed” means the available record did not establish the field.
- **Random** (shuffle icon) fills the number box and runs Open once. Hosted online reading draws from the public sample without inspecting the shared cache. Local online reading favors documents outside the local cache from a [test pool](web/src/randomEditions.json) of 1,910 published US applications and 400 grants. With all groups available, each click has a 50% chance of a grant, 40% of a [recent application](web/src/latestApplications.json) and 10% of another application. Recent means within 35 days of the newest verified application in this snapshot (December 3, 2026). When a group runs out, Random draws from the remaining eligible groups. Publication records establish existence. Live availability and complete retrieval can still vary. A failed lookup leaves the number in the box for retry. Offline, Random chooses a different saved edition and is disabled when none is available.
- The copy icon beside the edition number copies it as displayed, including commas or the publication year slash and the kind code. Hover over the number for the compact identifier. **Google Patents** opens the current edition in a new tab.
- On a new online open, start reading in the usual text pane while drawings load beside it. Select **PDF** as soon as the reader verifies the edition. Read or navigate the original pages while drawings finish. Text remains provisional until checks complete. Wait for citation tools before citing. An expired early request retries with the completed document.
- Documents open with Text on the left (60%) and Drawings on the right (40%). Select **PDF** to display the original document alongside them. Use Text, Drawings and PDF to show or hide panes. Drag a divider or focus it and press the left or right arrow key. On narrow displays, hide panes to make room or scroll horizontally.
- **No drawing sheets in this edition** means the PDF has been reviewed or the reader corroborated a printed “No Drawings” declaration. If the drawing sequence is uncertain, check the full PDF.
- If the reader cannot verify a scan’s header, the PDF pane says **Unverified PDF preview**. Check the printed number and date yourself before relying on the scan. The warning identifies the publication date from the electronic record and what could not be checked. No drawing extraction or printed citation mapping uses a preview. If only drawing extraction fails, use the verified PDF beside the text.
- Use Abstract, Description and Claims above the text. The arrow beside Description lists the document’s headings in order when available. Click Description itself to return to the section start. The arrow beside Claims jumps to a source label, including grouped cancellations. Text opens at 16 px. Aa cycles through 18, 20 and 22 px and back to 16 px. Ordinary browser selection works across paragraphs.
- Click an underlined number in the description, or focus it and press Enter or Space. Matching references turn gold. Drawings opens and scans the current sheet first. **Next match** cycles through matching sheets. Click the number again, press Escape or choose **Clear** to stop. Plain text references are recognized from source callouts, common component names and lists such as “contacts 44 and 46”. Matches are suggestions. Verify the label and leader line in the drawing. Unmarked numbers and missed detections can still refer to the same part.
- Drawings starts on the first verified sheet or the sheet in your link. When the reader identifies the **Representative figure** from the PDF cover, it moves there automatically unless you followed a drawing link or already interacted with the pane. A star marks its existing number and the dropdown identifies it. Back and Next follow the dropdown order, including multiple figures on one sheet. If only the sheet can be identified, the caption says so. With no clear match, Drawings starts on the first sheet without a badge.
- In Drawings and PDF, click the last figure or page, its already selected number, or **Next** to return to the first. **Back** on the first goes to the last. The right and left arrow keys wrap the same way. Other numbered buttons jump directly to their targets.
- In Drawings, click the image to advance one dropdown entry. Use the large arrows to go back or forward. The left and right keys work when a drawing button has focus. Choose a number or use the dropdown to open the sheet containing that figure. Click an underlined figure reference in the text or focus it and press Enter to open Drawings at that figure. References without a unique match stay plain. The caption identifies the sheet and PDF page.
- **Fit** centers the selected figure when the reader can separate it from other drawings on its sheet. Choose **Sheet** to see the original page. When bounds are uncertain, Fit shows the whole sheet. It follows pane resizing. With the reader window active, hover over the drawing and scroll up to zoom in or down to zoom out. You can also use + and −. Drag the sheet at any zoom level, including 100%. Click Fit to recenter it. Release to stop. A click without dragging still advances. Changing sheets restores Fit. The external link opens the corresponding cached PDF page.
- Figure labels come from a [manually checked index](web/src/figureLabels.ts) keyed by PDF digest and page. While “Reading labels…” is visible, local recognition checks other sheets and shared figures. “Detected Fig.” means an automatic reading that may be wrong. Check the printed label before relying on it. Automatic text links become available after scanning finishes. Unrecognized sheets keep their sheet numbers. Use the pencil on an unindexed sheet to save your own figures, separated by spaces or commas. These appear as “My Fig.” in the dropdown and stay in this browser for the current document revision. Personal labels override detection on that sheet. Clear the field and save to restore automatic results.
- In **PDF**, click the page to advance, use Back and Next, pick a numbered button or dropdown entry, or type a page number and press Return. Left and right arrow keys change pages when the viewer or its buttons have focus. Scroll in the gray margin or use the scrollbar for continuous reading.
- Drag a PDF page to pan, even at 100%. With the reader focused, use the wheel over the page to zoom around the pointer. The direction matches Drawings. The + and − buttons zoom between 50% and 400% and follow a visible citation highlight. **Fit** centers the entire page. Click the percentage to fit the page width instead. Page changes preserve the zoom level.
- Green labels indicate high-confidence matches. Gray **≈** labels mean the passage is located but the printed number may be off by one line. You can jump to these passages and copy a citation with the ≈ qualifier. If a marker falls between rows, lookup shows both. Check the printed PDF before using an approximate reference.
- The toolbar counts high-confidence printed lines, approximate printed lines and gaps separately. A gap is a passage of reader text and may span multiple lines. Click the circled **i** beside the counts for page coverage and a visual key to the margin. If a printed line or page is unresolved but no specific text gap can be located, the toolbar shows **Partial coverage**. Amber bars in the text margin mark passages that lack reliable printed coordinates. Hover over a circled exclamation mark for a short explanation or click it to highlight the passage. **Previous gap** and **Next gap** move through the gaps and wrap at either end. Navigation restores the Text pane and margin labels if hidden. Press Escape or click outside to close the explanation.
- Click the circled **i** beside **Col. / line** for usage examples. Paste one continuous reference into **Col. / line** and press Return. Try `col. 3, ll. 45-47`, `C3L45–47`, `lines 45 through 47 of column 3`, `col. 4, l. 12-col. 5, l. 7` or `4:12 to 5:7`. The reader selects the matching text. If the PDF is open, it jumps to the cited lines and highlights them. Check **Auto-open PDF** beside **Margin labels** to open the pane on each successful lookup, or click **Show in PDF** for one lookup. Auto-open starts off for each document. Use ⌘C or Ctrl+C to copy the passage, or **Copy citation** for the reference. The lookup itself leaves the clipboard alone. For separate citations, enter each one individually.
- **Margin labels** starts checked on each mapped grant. In the description and claims, **3:45** marks the displayed row containing the start of printed column 3, line 45. A tinted label marks the first mapped line in a new column. The label position is approximate because the text reflows. Use the citation field for an exact range and verify it against the PDF.
- Check warnings before relying on a source. The PDF pane displays scanned pages. It does not supply specification or claim text. Folio checks supported scanned grants automatically on first open and saves the result locally. This may take several seconds. No manual header setup is required. An unsupported page layout may leave some or all citations unavailable. For supported grants, select description or claim text to see its citation. Use **Copy citation** or **Show in PDF**. Enter a range such as `1:19-20` in **Col. / line** and press Return to highlight both views. Check [Folio coverage and limitations](FOLIO.md) before relying on a match.

## Select and copy

Drag over patent text and release the mouse to copy the highlighted passage automatically. Double-clicking a word also copies it. The highlight stays in place. Plain clicks, canceled drags and keyboard selections do not trigger automatic copying.

Choose **Copy all** in the text toolbar to paste the document into a language model or plain text editor. The copy starts with the publication identifier, title, available dates, application number, inventors and applicants. Section headings separate the abstract, description and claims. This copies the available text only. Check the PDF for drawings, chemical structures and equation formatting. Nothing goes to a model unless you paste it there. If the clipboard is blocked, use the selected text in the manual copy field.

Click **Copy** beside Abstract, Description or Claims to copy the entire section regardless of any highlight. The copy icon beside a paragraph or claim copies just that paragraph or claim, including its printed number when available.

Section headings and reader controls are excluded. Internal headings, paragraph numbers, claim numbers and breaks are retained. All claims runs from the first numbered claim through the last, excluding any introductory preamble. Grouped cancellations stay together. A claim cross-reference remains inline.

One copy provides plain text and formatted HTML. The receiving editor chooses the format. HTML carries subscripts, superscripts, emphasis, table spans and MathML equations. Plain text uses parentheses to separate fraction terms and marks equation scripts with underscores and carets. Check complex equations against the PDF before relying on a paste, especially in apps that discard MathML.

If only plain text can be written, the reader warns that formatting was lost. If clipboard access fails, it selects the target for manual copying with ⌘C or Ctrl+C. The clipboard warning also offers **Copy bug report**.

### Copy with citation

Highlight a passage and choose **Copy with citation** in the text toolbar (the quotation mark icon in narrow panes). This replaces the ordinary copy with the selected text in quotation marks followed by a citation. The default **First inventor** format gives you citations such as “using artificial intelligence” Jain, col. 1, l. 20. and “This invention relates to a collapsible garment and a method for using the same.” Holland, [0001].

Open the arrow beside the button to check the automatic name. The reader infers the surname from the first listed inventor’s full name. Verify name order and compound surnames before relying on the result. The reader uses the document number if it cannot infer a name. Enter a **Custom citation name** such as Holland II to override the name for that edition. Clear the field to restore the automatic choice.

You can add ¶, include the document number, toggle quotation marks, show a kind code such as B2 or A1, or hyperlink the citation. Standard and Compact retain their parenthetical formats. Regular tabs remember these choices and names locally. Private tabs ignore saved settings, keep changes in memory and disable links.

Rich text links open the cited lines, abstract, or first paragraph or claim of a range. Plain text contains no URL. Approximate lines require confirmation, retain ≈ and omit the link. If the reader cannot identify a reliable location, the button leaves the clipboard alone. Try a narrower selection or check the PDF.

## Build and restart

Use the [Python setup](LOCAL_API.md) and Node.js 24. Run these commands from the repository root. The Vite build includes the PDF.js worker, image decoders and fonts. FastAPI serves the build on the same loopback origin. Restart after the first build.

```sh
(cd web && npm ci && npm run build)
PATENT_READER_CACHE=runs/m3-pair PATENT_READER_OFFLINE=1 OMP_THREAD_LIMIT=1 \
  .venv/bin/python -m uvicorn patent_reader.api:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Use Control-C to stop a foreground server. Keep the local cache and generated assets out of Git. The optional online behavior and public endpoints are described in [LOCAL_API.md](LOCAL_API.md). ODP remains disabled.

## Reproduce the browser checks

With the original snapshot available, populate the fixture cache using the following command. The additional related application from M3 is optional. Run the browser tests with Google Chrome installed. Playwright starts an offline server on port 8153 and uses a temporary browser profile. The tests expect the six listed records and no cached US1A.

```sh
OMP_THREAD_LIMIT=1 .venv/bin/python -m patent_reader.replay runs/20261212T193126Z \
  evidence/2026-12-12 runs/m3-pair US12500000B2 US20010000001A1 US20020000001A1 \
  US20040000001A1 US20050000001A1 US20260100000A1
(cd web && npm run build && npm test)
OMP_THREAD_LIMIT=1 .venv/bin/python -m pytest -q
```

The December 12 run passed four [Chrome tests](web/tests/reader.spec.ts) and 71 Python tests with four subtests. Checks include cross-paragraph selection, section and claim jumps, page and drawing order, decoded PDF pixels, independent scrolling, dragging, keyboard resizing, zoom, source labels, chemical subscripts, fractions, table spans, grouped cancellations, aliases and cache misses. Other browsers and large-scale document coverage remain unverified.

The [M5 browser tests](web/tests/reuse.spec.ts) capture ClipboardItem payloads in a private clipboard and insert them into a Chrome text area and rich editing surface. Checks include whitespace-folded hashes of claim blocks from US20010000001A1, section bodies from US20040000001A1, explicit line breaks, grouped cancellations, chemical notation, table spans, equation structures and denied access. The superscript and underline test also requires US8734792B2. System clipboard transfer and desktop editor compatibility are unverified.

## PDF rendering recovery

The PDF pane uses the PDF.js compatibility build. If rendering a page fails, the reader requests that page as a PNG from the local server. The server uses Poppler on the same checksum-verified cached PDF revision. No additional provider request or text recognition is involved. If both methods fail, the pane links to the corresponding page of the original PDF.

The regression suite simulates a canvas failure on the 26-page sample. When US8734792B2 is cached, it also checks underlined CHOP initials and decoded pixels on pages 1 and 58. The original browser-specific failure was not reproduced in standalone Chrome.

## Reporting a reader problem

Use **Submit a bug report** in the footer to describe a problem even when no warning appears. Choose a category and review the description before sending. The current publication number is optional in regular mode. Keep confidential information out of the description. When email is unavailable, **Copy report** copies the draft locally. Cancel discards it.

On the configured online local reader, the home screen explains automatic reporting. Choose **Learn more** or **Privacy** for details. A visible **Copy bug report** button triggers a background submission of the diagnostics described below. A small **Report submitted** line shows the email reference after acceptance. Identical issues on the same revision are suppressed for 24 hours, including across restarts. Private and offline sessions skip automatic reporting. Delivery failures leave the copy button usable.

Click **Copy bug report** next to a warning or error, then paste it where you want to report the issue. The button shows **Copied** on success. One report covers all the warnings in that banner. If clipboard permission is blocked, the reader selects the report for manual copying. Copying only writes to your clipboard.

The report identifies the affected document, so treat it as potentially sensitive. It includes available cache and processor identifiers, sample source locations, diagnostic counts, the attempted action and the observed and expected behavior. A failed lookup uses the attempted identifier instead of the document still visible. URL queries, patent prose and unrelated library entries are excluded.

The [US20230008565A1 regression](NORMALIZATION.md#radar-publication-regression) tests both the archived warning report and the corrected edition. The original revision is retained. The corrected reader uses the verified printed labels [0294] and [0295] only for the reviewed source pair.

The US20230176187A1 regression verifies [list numbering across two PDF pages](NORMALIZATION.md#multi-page-list-regression), repeated definitions and paragraphs split around equations. This check uses the saved publication when present.

## Private reading

Choose **Private** in the top bar or bookmark `/?private=1`. The purple header identifies a private tab. Enter an edition directly. Online opens contact public sources again, even for a saved document. Offline opens require an already saved edition. Opening a different edition replaces the current one. Figure labels last only while viewing that document. External links are hidden.

**End private session** returns to normal reading. Reload starts blank. The session expires after 30 minutes without a document request, even if you are scrolling through loaded text. The shared cache does not record private opens. Browser admission stays active. Private mouse selections do not copy automatically. Explicit copies and bug reports reach the system clipboard and remain outside this protection. Public providers can see online requests.

## Share a reader view

In a regular tab, choose **Share** beside the edition number to copy the current reader URL. If clipboard access is blocked, copy the selected link manually. A link uses the current site's address. Loopback links require a local reader at the same address. A hosted link requires reader access and never grants admission.

To share a printed passage, select mapped text or enter a column and line range and press **Go**. Choose **Share citation** beside a high-confidence result. A link such as `/#US7417077B2?cite=4:3-5:1` selects the full printed lines, even if you selected only a word. An open PDF follows the passage. After a successful high-confidence lookup, **Share** also includes the citation until you move away. For a text selection, use **Share citation** explicitly.

The reader checks the current mapping when the link opens. Verify the passage against the PDF, especially if the reader shows ≈ or reports a gap. Approximate results and private tabs do not offer citation links.

For example, `/#US20040000001A1?page=6&drawing=3&text=paragraph-12&view=text,drawings,pdf` opens PDF page 6, the drawing on PDF page 3 and paragraph [0012]. The drawing reference uses the PDF source page. On shared sheets, a unique reviewed or detected figure adds a separate label. For example, `drawing=2&figure=1` and `drawing=2&figure=2` distinguish both figures on page 2 of US20250213434A1. A drawing link without a figure opens the matching representative figure when identifiable on that sheet. Choose Sheet to include `sheet=full` and reopen the entire page. Personal labels stay local. The default layout omits the view field. Text positions use section names, paragraph or claim numbers, or block order when labels are unavailable. Block order is a reading aid and can change after reprocessing. Links open the current edition revision. They omit zoom, rotation, selections and private labels.

Opening a new edition adds a browser history entry. Moving within the edition updates that entry. Regular links may remain in browser history even after clearing Cited References data. Private tabs omit Share and keep the edition and position out of the URL.
