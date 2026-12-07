// Minimal Markdown -> Word converter for AUTORESEARCH_EXPLAINED.md
// Handles: # headings, paragraphs, **bold**, *italic*, `code`, [links](...), tables, - bullets, 1. numbers,
// > blockquotes, --- rules.
const fs = require("fs");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle,
  AlignmentType, HeadingLevel, LevelFormat, PageBreak, Footer, PageNumber, TableLayoutType,
} = require("docx");

const [, , SRC, OUT] = process.argv;
const md = fs.readFileSync(SRC, "utf8").replace(/\r/g, "");
const FONT = "Arial";
const BREAKS = process.argv.includes("--breaks"); // start every "## " section on a new page
const W = 9638; // A4 content width with 2 cm margins (DXA)
const C = { h1: "1F4E79", h2: "2E75B6", h3: "2E75B6", text: "222222", head: "DCE9F7", border: "B4C6E7", quote: "EEF5FC" };

// Inline: **bold**, *italic*, `code`, [text](link) -> text
function inline(text, base = {}) {
  text = text.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
  text = text.replace(/\*\*([^*]+)\*\*/g, (m, inner) => `**${inner.replace(/`/g, "")}**`); // no code marks inside bold
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), font: FONT, ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), bold: true, font: FONT, ...base }));
    else if (t.startsWith("`")) out.push(new TextRun({ text: t.slice(1, -1), font: "Courier New", ...base, size: 22 }));
    else out.push(new TextRun({ text: t.slice(1, -1), italics: true, font: FONT, ...base }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), font: FONT, ...base }));
  return out;
}

const splitRow = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

function makeTable(rows) {
  const head = rows[0], body = rows.slice(2);
  const n = head.length;
  // Column widths proportional to the longest text in each column (bounded).
  const plain = (t) => (t || "").replace(/\*\*|`|\*/g, "");
  const data = rows.filter((_, k) => k !== 1);
  // Never break a word: each column is at least as wide as its longest single word (~115 DXA per character).
  const minW = head.map((_, i) => 260 + 115 * Math.max(...data.map((r) => Math.max(0, ...plain(r[i]).split(/\s+/).map((w) => w.length)))));
  const lens = head.map((_, i) => Math.min(60, Math.max(8, ...data.map((r) => plain(r[i]).length))));
  const sum = lens.reduce((a, b) => a + b, 0);
  let widths = lens.map((l, i) => Math.max(minW[i], Math.floor((W * l) / sum)));
  const over = widths.reduce((a, b) => a + b, 0) - W;
  if (over > 0) { // take the excess from columns that have room above their minimum
    const room = widths.map((w, i) => Math.max(0, w - minW[i]));
    const totalRoom = room.reduce((a, b) => a + b, 0) || 1;
    widths = widths.map((w, i) => Math.floor(w - (over * room[i]) / totalRoom));
  }
  widths[n - 1] += W - widths.reduce((a, b) => a + b, 0);
  const border = { style: BorderStyle.SINGLE, size: 6, color: C.border };
  const cell = (t, i, header, zebra) => new TableCell({
    width: { size: widths[i], type: WidthType.DXA },
    shading: header ? { type: ShadingType.CLEAR, color: "auto", fill: C.head } : zebra ? { type: ShadingType.CLEAR, color: "auto", fill: "F7FAFE" } : undefined,
    margins: { top: 80, bottom: 80, left: 120, right: 120 },
    children: [new Paragraph({ children: inline(t || "", { size: 21, bold: header || undefined }), spacing: { after: 0, line: 276 } })],
  });
  return new Table({
    width: { size: W, type: WidthType.DXA }, columnWidths: widths, layout: TableLayoutType.FIXED,
    borders: { top: border, bottom: border, left: border, right: border, insideHorizontal: border, insideVertical: border },
    rows: [
      new TableRow({ tableHeader: true, children: head.map((t, i) => cell(t, i, true)) }),
      ...body.map((r, ri) => new TableRow({ cantSplit: true, children: head.map((_, i) => cell(r[i], i, false, ri % 2 === 1)) })),
    ],
  });
}

function quoteBox(lines) {
  const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
  return new Table({
    width: { size: W, type: WidthType.DXA }, columnWidths: [W], layout: TableLayoutType.FIXED,
    borders: { top: none, bottom: none, right: none, left: { style: BorderStyle.SINGLE, size: 36, color: C.h2 }, insideHorizontal: none, insideVertical: none },
    rows: [new TableRow({ cantSplit: true, children: [new TableCell({
      width: { size: W, type: WidthType.DXA }, shading: { type: ShadingType.CLEAR, color: "auto", fill: C.quote },
      margins: { top: 140, bottom: 140, left: 220, right: 220 },
      children: [new Paragraph({ children: inline(lines.join(" "), { size: 24 }), spacing: { after: 0, line: 312 } })],
    })] })],
  });
}

function codeBox(codeLines) {
  const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
  const edge = { style: BorderStyle.SINGLE, size: 6, color: "D0D7DE" };
  return new Table({
    width: { size: W, type: WidthType.DXA }, columnWidths: [W], layout: TableLayoutType.FIXED,
    borders: { top: edge, bottom: edge, left: edge, right: edge, insideHorizontal: none, insideVertical: none },
    rows: [new TableRow({ children: [new TableCell({
      width: { size: W, type: WidthType.DXA }, shading: { type: ShadingType.CLEAR, color: "auto", fill: "F6F8FA" },
      margins: { top: 120, bottom: 120, left: 180, right: 180 },
      children: codeLines.map((raw) => {
        const l = raw.replace(/\s{3,}#\s/, "   # ");
        const at = /^\s*#/.test(l) ? 0 : l.indexOf("   # ");
        const parts = at > 0 ? [[l.slice(0, at), "111111"], [l.slice(at), "57606A"]]
          : [[l.length ? l : " ", /^\s*(#|\/\/)/.test(l) ? "57606A" : "111111"]];
        return new Paragraph({ spacing: { after: 0, line: 270 }, children: parts.map(([text, color]) =>
          new TextRun({ text, font: "Courier New", size: 19, color })) });
      }),
    })] })],
  });
}

const children = [];
const numRefs = [];
const lines = md.split("\n");
let i = 0, firstH2 = true, para = [];
const flush = () => {
  if (para.length) children.push(new Paragraph({ children: inline(para.join(" ")), spacing: { after: 140, line: 312 } }));
  para = [];
};

while (i < lines.length) {
  const l = lines[i];
  if (/^\s*$/.test(l)) { flush(); i++; continue; }
  if (/^---\s*$/.test(l)) { flush(); i++; continue; } // section rules: headings already separate sections
  if (/^```/.test(l)) {
    flush();
    const code = [];
    i++;
    while (i < lines.length && !/^```/.test(lines[i])) code.push(lines[i++]);
    i++;
    children.push(codeBox(code));
    children.push(new Paragraph({ children: [], spacing: { after: 100 } }));
    continue;
  }
  let m;
  if ((m = /^(#{1,3}) (.*)$/.exec(l))) {
    flush();
    const level = m[1].length, text = m[2].replace(/`/g, "");
    if (level === 1) {
      children.push(new Paragraph({ heading: HeadingLevel.TITLE, alignment: AlignmentType.CENTER, children: inline(text), spacing: { before: 1200, after: 240 } }));
    } else if (level === 2) {
      children.push(new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: BREAKS && !firstH2, children: [new TextRun({ text, font: FONT })] }));
      firstH2 = false;
    } else {
      children.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text, font: FONT })] }));
    }
    i++; continue;
  }
  if (/^\s*\|/.test(l)) {
    flush();
    const rows = [];
    while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(splitRow(lines[i++]));
    children.push(makeTable(rows));
    children.push(new Paragraph({ children: [], spacing: { after: 100 } }));
    continue;
  }
  if (/^> /.test(l)) {
    flush();
    const q = [];
    while (i < lines.length && /^>/.test(lines[i])) q.push(lines[i++].replace(/^>\s?/, ""));
    children.push(quoteBox(q.filter((x) => x.trim())));
    children.push(new Paragraph({ children: [], spacing: { after: 100 } }));
    continue;
  }
  if ((m = /^(\s*)- (.*)$/.exec(l))) {
    flush();
    const level = m[1].length >= 2 ? 1 : 0;
    let text = m[2]; i++;
    while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*(- |\d+\. )/.test(lines[i])) text += " " + lines[i++].trim();
    children.push(new Paragraph({ children: inline(text), numbering: { reference: "bullets", level }, spacing: { after: 60, line: 300 } }));
    continue;
  }
  if ((m = /^(\s*)(\d+)\. (.*)$/.exec(l))) {
    flush();
    const ref = `num${numRefs.length}`; numRefs.push(ref);
    while (i < lines.length && (m = /^(\s*)(\d+)\. (.*)$/.exec(lines[i]))) {
      let text = m[3]; i++;
      while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*(\d+\. )/.test(lines[i])) {
        const sub = /^\s+- (.*)$/.exec(lines[i]);
        if (sub) { // nested bullets under a numbered item
          children.push(new Paragraph({ children: inline(text), numbering: { reference: ref, level: 0 }, spacing: { after: 60, line: 300 } }));
          text = null;
          while (i < lines.length && /^\s+- /.test(lines[i])) {
            let s = lines[i++].replace(/^\s+- /, "");
            while (i < lines.length && /^\s{4,}\S/.test(lines[i]) && !/^\s+- /.test(lines[i])) s += " " + lines[i++].trim();
            children.push(new Paragraph({ children: inline(s), numbering: { reference: "bullets", level: 1 }, spacing: { after: 40, line: 300 } }));
          }
          break;
        }
        text += " " + lines[i++].trim();
      }
      if (text !== null) children.push(new Paragraph({ children: inline(text), numbering: { reference: ref, level: 0 }, spacing: { after: 60, line: 300 } }));
      while (i < lines.length && /^\s*$/.test(lines[i]) && /^\s*\d+\. /.test(lines[i + 1] || "")) i++;
    }
    continue;
  }
  if (/^\*[^*].*\*$/.test(l.trim()) && children.length < 3) { // subtitle line under the title
    flush();
    children.push(new Paragraph({ alignment: AlignmentType.CENTER, children: inline(l.trim(), { size: 26, color: "555555" }), spacing: { after: 200 } }));
    i++; continue;
  }
  para.push(l.trim());
  i++;
}
flush();

const TITLE = (md.match(/^# (.*)$/m) || [, "AutoResearch AI"])[1];
const doc = new Document({
  creator: "Ruchitha Sidde and Sujith Kumar Thangella",
  title: TITLE,
  styles: {
    default: { document: { run: { font: FONT, size: 24, color: C.text } } },
    paragraphStyles: [
      { id: "Title", name: "Title", basedOn: "Normal", next: "Normal", run: { font: FONT, size: 56, bold: true, color: C.h1 },
        paragraph: { spacing: { before: 0, after: 240 }, keepNext: true } },
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FONT, size: 36, bold: true, color: C.h1 },
        paragraph: { spacing: { before: 240, after: 180 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FONT, size: 28, bold: true, color: C.h2 },
        paragraph: { spacing: { before: 260, after: 120 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: {
    config: [
      { reference: "bullets", levels: [
        { level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 500, hanging: 280 } } } },
        { level: 1, format: LevelFormat.BULLET, text: "–", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 1000, hanging: 280 } } } },
      ] },
      ...numRefs.map((reference) => ({ reference, levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: 500, hanging: 340 } }, run: { bold: true, color: C.h2 } } }] })),
    ],
  },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [
      new TextRun({ text: `${TITLE}  ·  page `, size: 18, color: "888888", font: FONT }),
      new TextRun({ children: [PageNumber.CURRENT], size: 18, color: "888888", font: FONT })] })] }) },
    children,
  }],
});
Packer.toBuffer(doc).then((b) => { fs.writeFileSync(OUT, b); console.log("wrote", OUT, "blocks:", children.length); });
