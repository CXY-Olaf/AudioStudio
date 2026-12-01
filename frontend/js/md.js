/* Minimal markdown renderer: headings, lists, tables, code, bold, links, quotes. */
"use strict";

function esc(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function inline(text) {
  return esc(text)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}

function renderMarkdown(text) {
  const lines = text.split(/\r?\n/);
  const out = [];
  let list = null;
  let code = null;

  const closeList = () => { if (list) { out.push("</" + list + ">"); list = null; } };
  const closeCode = () => { if (code) { out.push("</code></pre>"); code = null; } };
  const isTableRow = (value) => /^\s*\|.*\|\s*$/.test(value);
  const isDivider = (value) =>
    /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(value);
  const splitRow = (value) =>
    value.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (code) {
      if (/^```/.test(line.trim())) { closeCode(); continue; }
      out.push(esc(line));
      continue;
    }
    if (/^```/.test(line.trim())) { closeList(); code = "x"; out.push("<pre><code>"); continue; }
    if (/^\s*$/.test(line)) { closeList(); closeCode(); continue; }
    if (isTableRow(line) && index + 1 < lines.length && isDivider(lines[index + 1])) {
      closeList();
      const headers = splitRow(line);
      const rows = [];
      index += 2;
      while (index < lines.length && isTableRow(lines[index])) {
        rows.push(splitRow(lines[index]));
        index += 1;
      }
      index -= 1;
      out.push('<div class="table-wrap"><table><thead><tr>' +
        headers.map((cell) => "<th>" + inline(cell) + "</th>").join("") +
        "</tr></thead><tbody>" +
        rows.map((row) => "<tr>" + row.map((cell) => "<td>" + inline(cell) + "</td>").join("") + "</tr>").join("") +
        "</tbody></table></div>");
      continue;
    }
    const h = line.match(/^(#{1,4})\s+(.*)/);
    if (h) { closeList(); out.push("<h" + h[1].length + ">" + inline(h[2]) + "</h" + h[1].length + ">"); continue; }
    const li = line.match(/^\s*[-*]\s+(.*)/);
    if (li) {
      if (list !== "ul") { closeList(); list = "ul"; out.push("<ul>"); }
      out.push("<li>" + inline(li[1]) + "</li>");
      continue;
    }
    const oli = line.match(/^\s*\d+\.\s+(.*)/);
    if (oli) {
      if (list !== "ol") { closeList(); list = "ol"; out.push("<ol>"); }
      out.push("<li>" + inline(oli[1]) + "</li>");
      continue;
    }
    const quote = line.match(/^&gt;\s?(.*)/) || line.match(/^>\s?(.*)/);
    if (quote) { closeList(); out.push("<blockquote>" + inline(quote[1]) + "</blockquote>"); continue; }
    if (/^(-{3,}|\*{3,})$/.test(line.trim())) { closeList(); out.push("<hr>"); continue; }
    closeList();
    out.push("<p>" + inline(line) + "</p>");
  }
  closeList();
  closeCode();
  return out.join("\n");
}
