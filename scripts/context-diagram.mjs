#!/usr/bin/env node
// Render docs/media/context-management-1.svg and -dark.svg with Mermaid in Chromium.
// Usage: PLAYWRIGHT_CORE=<package dir> MERMAID_JS=<mermaid.min.js> CHROMIUM=<binary> node scripts/context-diagram.mjs
import { createRequire } from 'node:module';
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const OUT = fileURLToPath(new URL('../docs/media/context-management-1', import.meta.url));
const FONT = '"Recursive Variable", arial, sans-serif';
const SOURCE = `sequenceDiagram
participant A as Agent
participant P as Proxy<br/>or plugin
participant S as Context<br/>store
participant M as Model<br/>API
A->>P: request reaches<br/>trim_at_tokens
P->>S: every message
P->>M: whole prompt +<br/>"write your scratchpad now"
M-->>A: reply: scratchpad call
A->>S: smart_compact_scratchpad:<br/>six sections
A->>P: next request
P->>M: restart: system prompt + task<br/>+ scratchpad + user's words<br/>+ files and tests + newest step
M-->>A: reply
A->>S: smart_compact_search,<br/>_sql or _get
S-->>A: older messages,<br/>full tool results
Note over A,M: No scratchpad written, or no scratchpad tool:<br/>the trim runs instead and keeps recent turns`;
const THEMES = {
  '': { theme: 'redux-color', background: 'rgb(249, 249, 251)', halo: '#f9f9fb', note: ['#ffffff', '#28253d'] },
  '-dark': { theme: 'dark', background: 'rgb(26, 27, 38)', halo: '#1a1b26', note: ['#1f2020', '#d3d3d3'] },
};

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE || 'playwright-core');
// The embedded Latin font comes from the current light SVG, so the output needs no installed font.
const fonts = readFileSync(`${OUT}.svg`, 'utf8').match(/@font-face\s*\{[^}]*\}/g).filter((f) => /U\+0-FF/.test(f));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM });
for (const [suffix, { theme, background, halo, note }] of Object.entries(THEMES)) {
  const page = await browser.newPage();
  await page.setContent(`<style>${fonts.join('')}</style><p style='font-family:${FONT}'>x</p>`);
  await page.addScriptTag({ path: process.env.MERMAID_JS });
  const svg = await page.evaluate(
    async ({ source, theme, font, halo }) => {
      await document.fonts.ready;
      window.mermaid.initialize({
        startOnLoad: false, theme, look: 'neo', fontFamily: font, themeVariables: { fontFamily: font },
        sequence: { width: 104, height: 58, actorMargin: 34, diagramMarginX: 12, messageMargin: 30, mirrorActors: false,
          actorFontSize: 17, messageFontSize: 17, noteFontSize: 17, actorFontFamily: font, messageFontFamily: font, noteFontFamily: font },
      });
      document.body.innerHTML = (await window.mermaid.render('my-svg', source)).svg;
      // A background patch keeps a label readable where a lifeline crosses it.
      for (const label of document.querySelectorAll('.messageText')) {
        const { x, y, width, height } = label.getBBox();
        const patch = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
        for (const [k, v] of Object.entries({ x: x - 4, y, width: width + 8, height, fill: halo })) patch.setAttribute(k, v);
        label.before(patch);
      }
      return new XMLSerializer().serializeToString(document.getElementById('my-svg'));
    },
    { source: SOURCE, theme, font: FONT, halo },
  );
  const css = `${fonts.join('')}#my-svg .note{fill:${note[0]}!important;stroke:${note[1]}!important;filter:none!important;}#my-svg .noteText,#my-svg .noteText>tspan{fill:${note[1]}!important;}`;
  const styled = svg
    .replace('<style>', `<style>${css}`)
    .replace(/background-color:[^;"]*;?/, '')
    .replace(/style="max-width: ([\d.]+px);\s*/, `style="max-width: $1; background-color: ${background};`);
  writeFileSync(`${OUT}${suffix}.svg`, `${styled}\n`);
  await page.close();
}
await browser.close();
