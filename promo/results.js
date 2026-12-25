// Results table shared by scene.html and terminal.html. Source: docs/benchmarks.md, bench/recall and bench/longrun results.tsv.
const RESULTS = [
  { name: "Smarter Compact", note: "0.15.0", cells: [288, 0.22, 286, 0.21], smart: true },
  { name: "Claude Code", note: "250K window", cells: [89, 1.01, 288, 0.82] },
  { name: "Claude Code", note: "under 100K", cells: [14, 0.18, 262, 0.17] },
];
const COLUMNS = [
  { head: "Right, of 288", max: 288, best: Math.max },
  { head: "Cost a session", max: 1.01, best: Math.min, money: true },
  { head: "Fixed, of 298", max: 298, best: Math.max },
  { head: "Cost a session", max: 1.01, best: Math.min, money: true },
];
const TESTS = [
  { head: "Recall questions", note: "ContextBench tasks, no file or shell tools" },
  { head: "Bug fixing", note: "Long sessions, code stays in files" },
];
const LIMITS = "Claude Code with Haiku 5.5, one session per setup and task (12 recall, 8 bug fixing), list price. Both Claude Code windows were set for the test; its default compacts near 400K tokens.";
const EARLY_STOP = "One bug-fixing session under 100K stopped early with 27 bugs open.";
const OTHER_BAR = "#6c7086";

// size: x and width of each column, positions and font sizes; grow(i) scales the bars only, so a paused frame shows no false number
function resultsTable(size, grow = () => 1, shown = () => 1) {
  const { cols, top, rowTop, rowH, label, num, head, note, mark: markSize = note } = size;
  const at = (x, y, style, text) => `<div style="position:absolute;left:${x}px;top:${y}px;white-space:nowrap;${style}">${text}</div>`;
  let html = "";
  TESTS.forEach((t, i) => {
    const x = cols[i * 2][0];
    html += at(x, top, `font-size:${head}px;font-weight:700;opacity:${shown(0)}`, t.head);
    html += at(x, top + head * 1.35, `font-size:${note}px;color:var(--muted);opacity:${shown(0)}`, t.note);
  });
  COLUMNS.forEach((c, i) => { html += at(cols[i][0], rowTop - note * 1.9, `font-size:${note}px;color:var(--muted);opacity:${shown(0)}`, c.head); });
  RESULTS.forEach((r, j) => {
    const y = rowTop + j * rowH, g = grow(j), color = r.smart ? "var(--smart)" : OTHER_BAR;
    html += `<div style="position:absolute;left:56px;right:56px;top:${y}px;border-top:1px solid var(--line);opacity:${shown(j)}"></div>`;
    html += at(56, y + rowH * 0.14, `font-size:${label}px;font-weight:700;line-height:1.2;color:${r.smart ? "var(--smart)" : "var(--ink)"};opacity:${shown(j)}`,
      `${r.name}<div style="font-size:${label * 0.78}px;font-weight:500;color:var(--muted)">${r.note}</div>`);
    COLUMNS.forEach((c, i) => {
      const v = r.cells[i], best = v === c.best(...RESULTS.map((o) => o.cells[i]));
      const text = c.money ? `$${v.toFixed(2)}` : String(v);
      const mark = best ? `<span style="font-family:Inter,sans-serif;font-size:${markSize}px;font-weight:600;margin-left:8px;letter-spacing:0">best</span>` : "";
      html += at(cols[i][0], y + rowH * 0.12, `font-family:var(--mono);font-size:${num}px;font-weight:700;line-height:1.15;letter-spacing:-0.02em;color:${best ? "var(--good)" : "var(--ink)"};opacity:${shown(j)}`, text + mark);
      html += `<div style="position:absolute;left:${cols[i][0]}px;top:${y + rowH * 0.76}px;height:${rowH * 0.12}px;width:${cols[i][1] * (v / c.max) * g}px;border-radius:2px;background:${color}"></div>`;
    });
  });
  return html;
}

const WIDE = { cols: [[290, 230], [550, 130], [750, 230], [1010, 130]], top: 176, rowTop: 262, rowH: 70, label: 19, num: 32, head: 21, note: 14.5 };
function resultsScene(u, still = false) {
  if (still) u = 99;
  const f = (a, d = 0.45) => easeOut(seg(u, a, a + d));
  const cmd = "npm install -g smarter-compact";
  const typed = cmd.slice(0, Math.round(cmd.length * seg(u, 3.0, 3.8)));
  const caret = !still && Math.floor(u * 2.5) % 2 ? "▍" : "";
  return `
    ${brand("github.com/bcmyguest/smarter-compact")}
    <div class="headline" style="top:96px;font-size:44px;white-space:nowrap;opacity:${f(0)}"><em>288 of 288</em> recall questions right, at $0.22 a session</div>
    ${resultsTable(WIDE, (j) => ease(seg(u, 0.7 + j * 0.35, 1.5 + j * 0.35)), (j) => f(0.4 + j * 0.35))}
    <div class="install" style="top:500px;opacity:${f(2.8, 0.3)}"><span class="p">$</span>${typed}<span style="position:absolute;color:var(--good)">${caret}</span></div>
    <div class="foot" style="opacity:${f(2.0)}">${LIMITS} ${EARLY_STOP}</div>`;
}
