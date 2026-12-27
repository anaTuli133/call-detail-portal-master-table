/* "Download Excel" on the Voice tab: the Calls sheet + a Summary sheet (top 5 serving sites per searched number).
   An .xlsx file is a zip of XML files; it is built here so no extra library is needed. */
window.VoiceXlsx = (() => {
  const enc = new TextEncoder();
  const CRC = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
  const crc = (b) => { let c = 0xffffffff; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const le = (...p) => new Uint8Array(p.flatMap(([v, n]) => Array.from({ length: n }, (_, i) => (v >>> (8 * i)) & 255)));
  function zip(files) {                                   // stored (uncompressed) zip
    const parts = [], dir = []; let at = 0;
    for (const [name, text] of files) {
      const nm = enc.encode(name), data = enc.encode(text);
      const meta = [[20, 2], [0, 2], [0, 2], [0, 2], [33, 2], [crc(data), 4], [data.length, 4], [data.length, 4], [nm.length, 2], [0, 2]];
      parts.push(le([0x04034b50, 4], ...meta), nm, data);
      dir.push(le([0x02014b50, 4], [20, 2], ...meta, [0, 2], [0, 2], [0, 2], [0, 4], [at, 4]), nm);
      at += 30 + nm.length + data.length;
    }
    const size = dir.reduce((a, d) => a + d.length, 0);
    return new Blob([...parts, ...dir, le([0x06054b50, 4], [0, 4], [files.length, 2], [files.length, 2], [size, 4], [at, 4], [0, 2])],
      { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  }
  const x = (s) => String(s ?? "").replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const col = (i) => (i >= 26 ? col(Math.floor(i / 26) - 1) : "") + String.fromCharCode(65 + (i % 26));
  const NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"', REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  // style numbers: 1 header, 2 cell, 3 centred, 4 shaded cell, 5 shaded centred
  const sheet = (rows, widths, merges = []) => `<worksheet ${NS}><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
    <cols>${widths.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("")}</cols><sheetData>${rows.map((r, y) =>
      `<row r="${y + 1}">${r.map(([v, s], i) => typeof v === "number" ? `<c r="${col(i)}${y + 1}" s="${s}"><v>${v}</v></c>`
        : `<c r="${col(i)}${y + 1}" s="${s}" t="inlineStr"><is><t>${x(v)}</t></is></c>`).join("")}</row>`).join("")}</sheetData>${merges.length ? `<mergeCells count="${merges.length}">${merges.map((m) => `<mergeCell ref="${m}"/>`).join("")}</mergeCells>` : ""}</worksheet>`;
  const fill = (c) => `<fill><patternFill patternType="solid"><fgColor rgb="${c}"/></patternFill></fill>`;
  const xf = (font, f, h) => `<xf fontId="${font}" fillId="${f}" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"${h ? ' horizontal="center"' : ""}/></xf>`;
  const STYLES = `<styleSheet ${NS}><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>
    <fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>${fill("FF3F8A1D")}${fill("FFEAF6E2")}</fills>
    <borders count="2"><border/><border>${["left", "right", "top", "bottom"].map((s) => `<${s} style="thin"><color rgb="FFC5D3BC"/></${s}>`).join("")}</border></borders>
    <cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="6"><xf/>${xf(1, 2, true)}${xf(0, 0)}${xf(0, 0, true)}${xf(0, 3)}${xf(0, 3, true)}</cellXfs></styleSheet>`;

  function build({ cols, rows, owner, ownerLabel, site, numCols, countLabel = "Number of Calls", sheetName = "Calls" }) {
    const iOwner = cols.indexOf(owner), iSite = cols.indexOf(site), iAddr = cols.indexOf("SITE_ADDRESS"), by = new Map(), addr = new Map();
    for (const r of rows) {
      const o = String(r[iOwner]), s = String(r[iSite] ?? "") || "Unknown";
      if (iAddr >= 0 && r[iAddr] && !addr.has(s)) addr.set(s, String(r[iAddr]));
      if (!by.has(o)) by.set(o, new Map());
      by.get(o).set(s, (by.get(o).get(s) || 0) + 1);
    }
    const summary = [[[ownerLabel, 1], [sheetName === "Calls" ? "Maximum Serving Call Sites" : "Maximum Serving Data Sites", 1], [countLabel, 1], ["Site Address", 1]]], merges = [];
    [...by].forEach(([o, sites], k) => {
      const top = [...sites].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 5), first = summary.length + 1;
      const s = k % 2 ? 4 : 2;
      top.forEach(([name, n], j) => summary.push([[j ? "" : o, s + 1], [name, s], [n, s + 1], [addr.get(name) || "", s]]));
      if (top.length > 1) merges.push(`A${first}:A${first + top.length - 1}`);
    });
    const calls = [cols.map((c) => [c.replace(/_/g, " "), 1])].concat(rows.map((r) =>
      r.map((v, i) => [cols[i] in numCols && v !== "" && v !== null && isFinite(v) ? +v : String(v ?? ""), 2])));
    const sheets = [["Summary", sheet(summary, [22, 32, 18, 70], merges)], [sheetName, sheet(calls, cols.map((c) => (c === "SITE_ADDRESS" ? 50 : 22)))]];
    const head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
    const rel = (list) => `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${list.map(([type, target], i) => `<Relationship Id="rId${i + 1}" Type="${REL}/${type}" Target="${target}"/>`).join("")}</Relationships>`;
    const ct = "application/vnd.openxmlformats-officedocument.spreadsheetml";
    return zip([
      ["[Content_Types].xml", `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="${ct}.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="${ct}.styles+xml"/>${sheets.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="${ct}.worksheet+xml"/>`).join("")}</Types>`],
      ["_rels/.rels", rel([["officeDocument", "xl/workbook.xml"]])],
      ["xl/workbook.xml", `<workbook ${NS} xmlns:r="${REL}"><sheets>${sheets.map(([n], i) => `<sheet name="${n}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("")}</sheets></workbook>`],
      ["xl/_rels/workbook.xml.rels", rel([...sheets.map((_, i) => ["worksheet", `worksheets/sheet${i + 1}.xml`]), ["styles", "styles.xml"]])],
      ["xl/styles.xml", STYLES],
      ...sheets.map(([, body], i) => [`xl/worksheets/sheet${i + 1}.xml`, body]),
    ].map(([n, t]) => [n, head + t]));
  }
  return { build };
})();
