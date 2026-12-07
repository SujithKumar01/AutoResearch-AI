// Builds the children's booklet as Word (.docx) and PDF from content.js.
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle,
  AlignmentType, HeadingLevel, LevelFormat, PageBreak, Footer, PageNumber, TableLayoutType,
} = require("docx");
const blocks = require("./content");

const OUT = process.argv[2];
const TITLE = "Meet Robo!";
const SUBTITLE = "How a computer learns to make fair guesses";
const SUB2 = "The AutoResearch AI project, explained for everyone (even children!)";
const BY = "A master's project by Ruchitha Sidde and Sujith Kumar Thangella · Teacher: Dr. Humera Noor Minhas";
const DATE = "November 2026";

const C = { h1: "1F4E79", h2: "2E75B6", text: "222222", head: "DCE9F7", border: "B4C6E7",
  yellow: ["FFF4CC", "E0B000"], blue: ["E3F0FF", "2E75B6"], green: ["E6F5E9", "2E8B57"], red: ["FDE7E7", "C0392B"] };
const FONT = "Arial";
const CONTENT_W = 9638; // A4 width 11906 minus 2 x 1134 margins (DXA)

// Split "ALL CAPS" key words so they render bold (simple emphasis for children).
function runs(text, opts = {}) {
  if (opts.plain) return [new TextRun({ text, size: opts.size, color: opts.color, font: FONT })];
  const parts = text.split(/(\b[A-Z]{2,}(?:[- ][A-Z]{2,})*\b)/g).filter(Boolean);
  return parts.map((t) => new TextRun({ text: t, bold: opts.bold || /^[A-Z]{2,}/.test(t) && t === t.toUpperCase() && !/^(UK|API|OK|DXA|SMOTE|MLflow)$/.test(t) ? true : opts.bold, size: opts.size, color: opts.color, font: FONT }));
}

function para(text, extra = {}) {
  return new Paragraph({ children: runs(text, { ...(extra.run || {}), plain: extra.plain }), spacing: { after: 140, line: 312 }, ...extra.p });
}

function cell(text, width, { header = false, fill, plain = false } = {}) {
  return new TableCell({
    width: { size: width, type: WidthType.DXA },
    shading: fill ? { type: ShadingType.CLEAR, color: "auto", fill } : undefined,
    margins: { top: 100, bottom: 100, left: 140, right: 140 },
    children: [new Paragraph({ children: runs(text, { bold: header, size: 24, plain: plain && !header }), spacing: { after: 0, line: 288 } })],
  });
}

function table(t, plain = false) {
  const border = { style: BorderStyle.SINGLE, size: 6, color: C.border };
  const borders = { top: border, bottom: border, left: border, right: border, insideHorizontal: border, insideVertical: border };
  const total = t.widths.reduce((a, b) => a + b, 0);
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: t.widths, borders, layout: TableLayoutType.FIXED,
    rows: [
      new TableRow({ tableHeader: true, children: t.head.map((h, i) => cell(h, t.widths[i], { header: true, fill: C.head })) }),
      ...t.rows.map((r, ri) => new TableRow({ cantSplit: true, children: r.map((v, i) => cell(v, t.widths[i], { fill: ri % 2 ? "F7FAFE" : undefined, plain })) })),
    ],
  });
}

function box(b) {
  const [fill, edge] = C[b.color];
  const inner = [new Paragraph({ children: [new TextRun({ text: b.title, bold: true, size: 26, color: edge, font: FONT })], spacing: { after: 80 } })];
  if (b.text) inner.push(new Paragraph({ children: runs(b.text), spacing: { after: 0, line: 312 } }));
  (b.lines || []).forEach((l) => inner.push(new Paragraph({ children: runs(l), numbering: { reference: "bullets", level: 0 }, spacing: { after: 60, line: 300 } })));
  const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
  return new Table({
    width: { size: CONTENT_W, type: WidthType.DXA }, columnWidths: [CONTENT_W], layout: TableLayoutType.FIXED,
    borders: { top: none, bottom: none, right: none, left: { style: BorderStyle.SINGLE, size: 36, color: edge }, insideHorizontal: none, insideVertical: none },
    rows: [new TableRow({ cantSplit: true, children: [new TableCell({ width: { size: CONTENT_W, type: WidthType.DXA },
      shading: { type: ShadingType.CLEAR, color: "auto", fill }, margins: { top: 160, bottom: 160, left: 240, right: 240 }, children: inner })] })],
  });
}

function spacer() { return new Paragraph({ children: [], spacing: { after: 120 } }); }

function docxChildren() {
  const out = [];
  // Cover
  out.push(new Paragraph({ children: [], spacing: { before: 2600 } }));
  out.push(new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: TITLE, bold: true, size: 80, color: C.h1, font: FONT })], spacing: { after: 240 } }));
  out.push(new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: SUBTITLE, size: 40, color: C.h2, font: FONT })], spacing: { after: 200 } }));
  out.push(new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: SUB2, size: 28, italics: true, font: FONT, color: "555555" })], spacing: { after: 1200 } }));
  out.push(new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "[ o_o ]", bold: true, size: 72, font: "Courier New", color: C.h2 })], spacing: { after: 120 } }));
  out.push(new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "\"Hi, I'm Robo. Let me show you how I think!\"", size: 28, font: FONT, color: C.text })], spacing: { after: 1600 } }));
  out.push(new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: BY, size: 22, font: FONT, color: "555555" })], spacing: { after: 80 } }));
  out.push(new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: DATE, size: 22, font: FONT, color: "555555" })] }));
  out.push(new Paragraph({ children: [new PageBreak()] }));
  // Contents (plain list, no field codes to update)
  out.push(new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: "What's inside", font: FONT })] }));
  blocks.filter((b) => b.h1).forEach((b) => out.push(new Paragraph({ children: runs(b.h1, { size: 28 }), spacing: { after: 120 } })));
  out.push(new Paragraph({ children: [new PageBreak()] }));

  let first = 0;
  for (const b of blocks) {
    if (b.h1) out.push(new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: !first++ ? false : true, children: [new TextRun({ text: b.h1, font: FONT })] }));
    else if (b.h2) out.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text: b.h2, font: FONT })] }));
    else if (b.p) out.push(para(b.p, { plain: b.plain }));
    else if (b.bullets) b.bullets.forEach((t) => out.push(new Paragraph({ children: runs(t), numbering: { reference: "bullets", level: 0 }, spacing: { after: 80, line: 312 } })));
    else if (b.numbers) {
      const ref = `num${out.length}`;
      numberingRefs.push(ref);
      b.numbers.forEach((t) => out.push(new Paragraph({ children: runs(t), numbering: { reference: ref, level: 0 }, spacing: { after: 80, line: 312 } })));
    } else if (b.table) { out.push(table(b.table, b.plain)); out.push(spacer()); }
    else if (b.box) { out.push(box(b.box)); out.push(spacer()); }
    else if (b.pagebreak) out.push(new Paragraph({ children: [new PageBreak()] }));
  }
  return out;
}

const numberingRefs = [];

async function buildDocx(file) {
  const children = docxChildren();
  const doc = new Document({
    creator: "Ruchitha Sidde and Sujith Kumar Thangella",
    title: `${TITLE} ${SUBTITLE}`,
    description: "AutoResearch AI explained for children",
    styles: {
      default: { document: { run: { font: FONT, size: 26, color: C.text } } },
      paragraphStyles: [
        { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { font: FONT, size: 40, bold: true, color: C.h1 }, paragraph: { spacing: { before: 360, after: 200 }, keepNext: true, outlineLevel: 0 } },
        { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { font: FONT, size: 30, bold: true, color: C.h2 }, paragraph: { spacing: { before: 280, after: 140 }, keepNext: true, outlineLevel: 1 } },
      ],
    },
    numbering: {
      config: [
        { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 540, hanging: 300 } } } }] },
        ...numberingRefs.map((ref) => ({ reference: ref, levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 540, hanging: 360 } }, run: { bold: true, color: C.h2 } } }] })),
      ],
    },
    sections: [{
      properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
      footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
        children: [new TextRun({ text: "Meet Robo!  ·  page ", size: 18, color: "888888", font: FONT }),
                   new TextRun({ children: [PageNumber.CURRENT], size: 18, color: "888888", font: FONT })] })] }) },
      children,
    }],
  });
  fs.writeFileSync(file, await Packer.toBuffer(doc));
}

// ---------------------------------------------------------------- HTML -> PDF
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const em = (s) => esc(s).replace(/\b([A-Z]{2,}(?:[- ][A-Z]{2,})*)\b/g, (m) => (/^(UK|API|OK|SMOTE)$/.test(m) ? m : `<strong>${m}</strong>`));

function html() {
  const body = [];
  body.push(`<section class="cover"><h1 class="title">${TITLE}</h1><p class="sub">${SUBTITLE}</p><p class="sub2">${esc(SUB2)}</p>
    <div class="robo">[ o_o ]</div><p class="say">"Hi, I'm Robo. Let me show you how I think!"</p>
    <p class="by">${esc(BY)}<br>${DATE}</p></section>`);
  body.push(`<section class="break"><h1>What's inside</h1>${blocks.filter((b) => b.h1).map((b) => `<p class="toc">${esc(b.h1)}</p>`).join("")}</section>`);
  let open = false, chap = 0;
  for (const b of blocks) {
    const E = b.plain ? esc : em;
    if (b.pagebreak) { body.push(`<div class="pb"></div>`); continue; }
    if (b.h1) body.push(`<h1 class="${chap++ ? "chapter" : ""}">${esc(b.h1)}</h1>`);
    else if (b.h2) body.push(`<h2>${esc(b.h2)}</h2>`);
    else if (b.p) body.push(`<p>${E(b.p)}</p>`);
    else if (b.bullets) body.push(`<ul>${b.bullets.map((t) => `<li>${em(t)}</li>`).join("")}</ul>`);
    else if (b.numbers) body.push(`<ol>${b.numbers.map((t) => `<li>${em(t)}</li>`).join("")}</ol>`);
    else if (b.table) {
      const total = b.table.widths.reduce((a, c) => a + c, 0);
      body.push(`<table><colgroup>${b.table.widths.map((w) => `<col style="width:${(100 * w / total).toFixed(1)}%">`).join("")}</colgroup>
        <thead><tr>${b.table.head.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead>
        <tbody>${b.table.rows.map((r) => `<tr>${r.map((c) => `<td>${E(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
    } else if (b.box) {
      const [fill, edge] = C[b.box.color];
      body.push(`<div class="box" style="background:#${fill};border-left-color:#${edge}"><p class="bt" style="color:#${edge}">${esc(b.box.title)}</p>
        ${b.box.text ? `<p>${em(b.box.text)}</p>` : ""}${b.box.lines ? `<ul>${b.box.lines.map((l) => `<li>${em(l)}</li>`).join("")}</ul>` : ""}</div>`);
    }
  }
  void open;
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>${TITLE} ${SUBTITLE}</title><style>
    @page { size: A4; margin: 20mm 20mm 22mm 20mm; }
    body { font-family: Arial, Helvetica, sans-serif; font-size: 13pt; line-height: 1.55; color: #${C.text}; }
    h1 { color: #${C.h1}; font-size: 20pt; margin: 18pt 0 10pt; break-after: avoid; }
    h2 { color: #${C.h2}; font-size: 15pt; margin: 14pt 0 7pt; break-after: avoid; }
    p { margin: 0 0 8pt; }
    ul, ol { margin: 0 0 10pt; padding-left: 22pt; } li { margin-bottom: 4pt; }
    ol li::marker { color: #${C.h2}; font-weight: bold; }
    table { width: 100%; border-collapse: collapse; margin: 6pt 0 14pt; font-size: 12pt; table-layout: fixed; }
    th { background: #${C.head}; text-align: left; } th, td { border: 1px solid #${C.border}; padding: 6pt 8pt; vertical-align: top; }
    tbody tr:nth-child(even) td { background: #F7FAFE; } tr { break-inside: avoid; }
    .box { border-left: 6px solid; padding: 10pt 14pt; margin: 8pt 0 14pt; border-radius: 4px; break-inside: avoid; }
    .box p:last-child, .box ul:last-child { margin-bottom: 0; } .bt { font-weight: bold; font-size: 13.5pt; margin-bottom: 4pt; }
    .pb, .break, h1.chapter { break-before: page; }
    h1.chapter { margin-top: 0; }
    .cover { text-align: center; padding-top: 50mm; break-after: page; }
    .title { font-size: 40pt; margin: 0 0 8pt; } .sub { font-size: 20pt; color: #${C.h2}; margin: 0 0 6pt; }
    .sub2 { font-style: italic; color: #555; font-size: 14pt; margin-bottom: 30mm; }
    .robo { font-family: "Courier New", monospace; font-weight: bold; font-size: 36pt; color: #${C.h2}; }
    .say { font-size: 14pt; margin-bottom: 40mm; } .by { color: #555; font-size: 11pt; }
    .toc { font-size: 14pt; margin-bottom: 6pt; }
  </style></head><body>${body.join("\n")}</body></html>`;
}

async function buildPdf(file) {
  const { chromium } = require("@playwright/test");
  const b = await chromium.launch();
  const page = await b.newPage();
  await page.setContent(html(), { waitUntil: "load" });
  await page.pdf({ path: file, format: "A4", printBackground: true, displayHeaderFooter: true,
    headerTemplate: "<span></span>",
    footerTemplate: `<div style="width:100%;text-align:center;font-family:Arial;font-size:8pt;color:#888">Meet Robo! · page <span class="pageNumber"></span> of <span class="totalPages"></span></div>`,
    margin: { top: "20mm", bottom: "22mm", left: "20mm", right: "20mm" } });
  await b.close();
}

(async () => {
  const base = path.join(OUT, "Meet_Robo_AutoResearch_AI_Explained_for_Everyone");
  await buildDocx(`${base}.docx`);
  await buildPdf(`${base}.pdf`);
  fs.writeFileSync(path.join(__dirname, "preview.html"), html());
  console.log("wrote", `${base}.docx`, "and", `${base}.pdf`);
})();
