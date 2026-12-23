// Durata estesa: payload, ripristino e pannello delle clip (funzioni estratte da index.html).
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'ui', 'index.html'), 'utf8').replace(/\r\n/g, '\n');
const i18n = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'app', 'ui', 'static', 'i18n.json'), 'utf8'));
const start = html.indexOf('// ------------------------------------------------------------ durata estesa');
const end = html.indexOf('\nfunction h3M4BucketKey', start) >= 0 ? html.indexOf('\n// Le durate libere', start) : -1;
let pass = 0, fail = 0;
function check(name, cond) { if (cond) { pass++; console.log('[PASS] ' + name); } else { fail++; console.log('[FAIL] ' + name); } }

const block = html.slice(start, end);
check('blocco trovato nel markup', start > 0 && end > start);
const calls = [];
const ctx = {
  state: { genForm: { arch_mode: 'auto', duration_sec: 10 }, tier: 'T1_subject_environment', sourceVideo: null },
  LANG: 'it',
  t: (k) => { const [a, b] = k.split('.'); return (i18n[a] && i18n[a][b] && i18n[a][b].it) || k; },
  esc: (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
  h3MaxSourceFrames: () => 345,
  api: async (url, opts) => { calls.push([url, opts]); return { ok: true, json: async () => ({}) }; },
  document: { getElementById: () => null },
};
vm.createContext(ctx);
vm.runInContext(block, ctx);

check('spenta: nessun dato nella richiesta', ctx.h3ExtPayload() === undefined && !ctx.h3ExtOn());
ctx.state.genForm.extended = { enabled: true, total_sec: 45, method: 'auto', segments: [{}, { action: ' apre ', speech: '', transition: 'cut' }] };
const p = ctx.h3ExtPayload();
check('accesa: totale, metodo e clip', p.total_sec === 45 && p.method === 'auto' && p.segments.length === 2);
check('testi ripuliti e campi vuoti omessi', p.segments[1].action === 'apre' && !('speech' in p.segments[1]) && p.segments[1].transition === 'cut');
check('presentazioni: stacco predefinito', ctx.h3ExtDefaultTransition('T9_animated_slideshow') === 'cut' && ctx.h3ExtDefaultTransition('T1_x') === 'continue');
check('inquadrature per tratto di 15 s', ctx.h3ExtShotFactor() === 3 && ctx.h3TotalSec(ctx.state.genForm) === 45);

ctx.state.extPlan = { clips: [{ start_sec: 0, end_sec: 8 }, { start_sec: 8, end_sec: 45 }], total_sec: 45, overhead_pct: 12, warn_after_sec: 60, disk_needed_bytes: 1, disk_free_bytes: 5e10 };
ctx.state.genForm.extended.segments[1].action = '<img src=x>';
const panel = ctx.h3ExtPlanHtml();
check('pannello con due clip e testi protetti', panel.includes('Clip 2') && panel.includes('&lt;img src=x&gt;') && !panel.includes('<img'));
check('la prima clip non ha il passaggio', !panel.includes('data-ext-tr="0"') && panel.includes('data-ext-tr="1"'));
ctx.state.genForm.arch_mode = 'char_swap';
check('Character Swap: niente testi per clip', !ctx.h3ExtPlanHtml().includes('data-ext-action'));

ctx.h3ExtRestore({ duration_mode: 'extended', duration_sec: 45, extended: { total_sec: 45 } });
check('ripristino: acceso, clip singola a 10 s', ctx.h3ExtOn() && ctx.state.genForm.duration_sec === 10);
ctx.h3ExtRestore({ duration_mode: 'custom', duration_sec: 7 });
check('ripristino di un lavoro normale: spento', !ctx.h3ExtOn());

const job = { job_id: 'abc', status: 'failed', overrides: { duration_mode: 'extended' } };
ctx.state.historyChains = { abc: { count: 2, done: 1, final: null, clips: [
  { index: 0, status: 'completed', start_sec: 0, end_sec: 8, seed: 1, revision: 1, url: '/api/v1/jobs/abc/clips/1' },
  { index: 1, status: 'pending', start_sec: 8, end_sec: 16, seed: 2, revision: 1, url: null }] } };
const chain = ctx.h3ChainPanelHtml(job);
check('storico: riprendi e rigenera', chain.includes('data-act="chain-resume"') && chain.includes('data-act="chain-redo"') && chain.includes('/clips/1'));
job.status = 'running';
check('storico: nessuna azione mentre gira', !ctx.h3ChainPanelHtml(job).includes('chain-resume'));
check('storico: lavori normali senza pannello', ctx.h3ChainPanelHtml({ job_id: 'x', overrides: {} }) === '');
check('riga di avanzamento', ctx.h3ChainLineHtml({ count: 3, done: 1, current: 1, eta_sec: 600, clips: [] }).includes('Clip 2 di 3'));

const keys = [...html.matchAll(/t\('ext\.([a-z_]+)'\)/g)].map((m) => m[1]).filter((k) => !k.endsWith('_'));
const missing = keys.filter((k) => !(i18n.ext[k] && i18n.ext[k].it && i18n.ext[k].en));
check('tutte le stringhe tradotte in IT e EN', missing.length === 0);

console.log(`RISULTATO: ${pass} PASS, ${fail} FAIL`);
process.exit(fail ? 1 : 0);
