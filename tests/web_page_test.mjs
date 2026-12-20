// Drives web/index.html in headless Chrome against a mocked knob: Wi-Fi setup
// (PW-WEB-003) and taking over entries from another knob (PW-WEB-005).
// Needs Chrome and Node 22: node tests/web_page_test.mjs [folder for screenshots]
import http from 'node:http';
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { spawn } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const OUT = process.argv[2];
const PAGE = readFileSync(new URL('../web/index.html', import.meta.url));
const wait = ms => new Promise(r => setTimeout(r, ms));
const k = { setup: true, connected: false, attempt: 'idle', reason: '', ssid: '', finish: 0, tries: 0,
  peerPin: '', imported: null, newOpen: false, catalog: [{ id: 'spotify:playlist:AAAAAAAAAAAAAAAAAAAAAA', kind: 'playlist', title: 'Schon da' }] };
const PEER = [{ id: 'spotify:playlist:AAAAAAAAAAAAAAAAAAAAAA', kind: 'playlist', title: 'Schon da' },
  { id: 'spotify:playlist:BBBBBBBBBBBBBBBBBBBBBB', kind: 'playlist', title: 'Kinderlieder <b>' },
  { id: 'radio:url:0123456789abcdef', kind: 'radio', title: 'Radio Test', stream: 'https://example.org/a.mp3' }];
let peerReads = 0;

function status() {
  return { name: 'passionwave-test', firmware: '4.1.0-test', pin_set: !k.setup, recovery_set: true, authed: true, docs: 'https://example.org/docs/',
    wifi_setup: k.setup, wifi_ip: k.connected ? '127.0.0.1:8792' : '', wifi_saved: 0, mode: 'sonos', mode_chosen: true, configured: true,
    speaker: { uuid: '', name: '', reachable: false }, sn: -1, learned_sn: -1, theme: 0, catalog: k.catalog.length, ip: '127.0.0.1', ha: '', playing: '',
    update: { latest: '', state: 'current', progress: -1 }, weather_place: '', integration: '', boot: 'poweron' };
}
function handler(isNew) {
  return (req, res) => {
    let body = '';
    req.on('data', d => body += d).on('end', () => {
      const json = (o, c = 200) => { res.writeHead(c, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
      const p = req.url;
      if (isNew && !k.newOpen) return req.socket.destroy();
      if (!p.startsWith('/api/')) { res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); return res.end(isNew ? '<h1 id=arrived>angekommen</h1>' : PAGE); }
      if (p === '/api/status') return json(status());
      if (p === '/api/wifi') return json({ connected: k.connected, ssid: k.connected ? k.ssid : '', ip: k.connected ? '127.0.0.1:8792' : '', ap: true,
        attempt: k.attempt, attempt_ssid: k.ssid, reason: k.reason, last: '', saved: [], scan: [{ ssid: 'Zuhause', rssi: -50, lock: true }], bridge: { seen: true, same: true, connected: false } });
      if (p === '/api/wifi/connect') {
        const b = JSON.parse(body); k.ssid = b.ssid; k.attempt = 'connecting'; k.reason = ''; k.tries++;
        setTimeout(() => { if (b.password === 'richtig1') { k.attempt = 'connected'; k.connected = true; } else { k.attempt = 'failed'; k.reason = 'password'; } }, 1500);
        return json({});
      }
      if (p === '/api/wifi/finish') { k.finish++; return json({}); }
      if (p === '/api/catalog') return json({ v: 1, items: k.catalog });
      if (p === '/api/peers') return json({ scanning: req.method === 'POST', peers: [{ id: 'aabbcc000002', name: 'Büro' }] });
      if (p === '/api/peers/catalog' && req.method === 'POST') { k.peerPin = JSON.parse(body).pin; peerReads = 0; return json({}); }
      if (p === '/api/peers/catalog') { if (peerReads++ < 1) return json({ loading: true, error: '', catalog: null });
        return json(k.peerPin === '1234' ? { loading: false, error: '', catalog: { v: 1, items: PEER } } : { loading: false, error: 'peer_pin', catalog: null }); }
      if (p === '/api/catalog/import') { k.imported = JSON.parse(body).items; k.catalog = k.catalog.concat(k.imported); return json({ added: k.imported.length, skipped: 0 }); }
      json({});
    });
  };
}
http.createServer(handler(false)).listen(8791, '127.0.0.1');
http.createServer(handler(true)).listen(8792, '127.0.0.1');

const profile = mkdtempSync(join(tmpdir(), 'pwpage-'));
const chrome = spawn(process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new', '--remote-debugging-port=9333',
  `--user-data-dir=${profile}`, '--no-first-run', '--window-size=420,900', 'about:blank'], { stdio: 'ignore' });
let failed = 0;
const check = (name, ok, info = '') => { console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' ' + JSON.stringify(info)}`); if (!ok) failed++; };
try {
  let targets;
  for (let i = 0; i < 40 && !targets; i++) { await wait(250); targets = await fetch('http://127.0.0.1:9333/json').then(r => r.json()).catch(() => null); }
  const ws = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl);
  await new Promise(r => ws.onopen = r);
  let id = 0; const open = new Map(); const errors = [];
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id) open.get(m.id)?.(m.result); else if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); };
  const send = (method, params = {}) => new Promise(r => { open.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
  const js = async expression => (await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result?.value;
  const until = async (expression, ms = 15000) => { for (const end = Date.now() + ms; Date.now() < end; await wait(150)) if (await js(expression)) return true; return false; };
  const shot = async name => OUT && writeFileSync(join(OUT, name), Buffer.from((await send('Page.captureScreenshot')).data, 'base64'));
  await send('Page.enable'); await send('Runtime.enable');

  await send('Page.navigate', { url: 'http://127.0.0.1:8791/' });
  check('setup page lists the network', await until(`document.querySelector('#wsScan button')`));
  const connect = async pass => { await js(`document.querySelector('#wsScan button')?.click();document.querySelector('#wsPass').value='${pass}';document.querySelector('#wsGo').click()`); };
  await connect('falsch123');
  check('wrong password is named', await until(`document.querySelector('#wsState').textContent.includes('Das Passwort stimmt nicht')`), await js(`document.querySelector('#wsState').textContent`));
  check('button works again after the failure', await js(`!document.querySelector('#wsGo').disabled`));
  await shot('wifi-failed.png');
  await connect('richtig1');
  check('success names network and address', await until(`document.querySelector('#wsState').textContent.includes('Verbunden mit Zuhause')&&!document.querySelector('#wsNext').classList.contains('hidden')`), await js(`document.querySelector('#wsState').textContent`));
  await shot('wifi-done.png');
  await wait(4500);
  check('no jump while the new address does not answer', await js(`location.port==='8791'`));
  k.newOpen = true;
  check('page moves to the new address on its own', await until(`location.port==='8792'&&!!document.querySelector('#arrived')`));

  k.setup = false; k.connected = true;
  await send('Page.navigate', { url: 'http://127.0.0.1:8791/' });
  check('settings open', await until(`document.querySelector('#peerBtn')&&!document.querySelector('#app').classList.contains('hidden')`));
  await js(`document.querySelector('#nav button[data-tab=content]').click();document.querySelector('#peerBtn').click()`);
  check('other knob is listed', await until(`document.querySelector('#peers button')`));
  await js(`document.querySelector('#peers button').click()`);
  const pin = async p => js(`document.querySelector('#peerPin').value='${p}';document.querySelector('#peerLoad').click()`);
  await pin('9999');
  check('wrong PIN is named', await until(`document.querySelector('#peerText').textContent.includes('PIN des anderen Knopfs stimmt nicht')`), await js(`document.querySelector('#peerText').textContent`));
  await wait(300); await pin('1234');
  check('entries are listed', await until(`document.querySelectorAll('#peerItems li').length===3`));
  check('known entry is locked', await js(`document.querySelector('#peer-0').disabled`));
  check('titles are escaped', await js(`document.querySelectorAll('#peerItems b').length===0`));
  check('nothing is preselected', await js(`document.querySelector('#peerAdd').disabled`));
  await js(`document.querySelector('#peer-1').click()`);
  check('button counts', await js(`document.querySelector('#peerAdd').textContent==='1 übernehmen'`), await js(`document.querySelector('#peerAdd').textContent`));
  await js(`document.querySelector('#peerCard').scrollIntoView()`); await shot('peer-pick.png');
  await js(`document.querySelector('#peerAdd').click()`);
  check('only the ticked entry is taken over', await until(`document.querySelector('#peerText').textContent.includes('1 von Büro übernommen')`) && k.imported?.length === 1 && k.imported[0].title === 'Kinderlieder <b>' && !('have' in k.imported[0]), k.imported);
  check('PIN field is empty', await js(`document.querySelector('#peerPin').value===''`));
  // PW-WEB-006: help and bug report open on the website with version and mode filled in.
  await js(`document.querySelector('#nav button[data-tab=device]').click();document.querySelector('#helpBug').scrollIntoView()`);
  check('manual link', await js(`document.querySelector('#helpDocs').href==='https://example.org/docs/'`), await js(`document.querySelector('#helpDocs').href`));
  check('bug report link', await js(`document.querySelector('#helpBug').href==='https://example.org/support/?v=4.1.0-test&mode=sonos#melden'`), await js(`document.querySelector('#helpBug').href`));
  await shot('help.png');
  check('no script errors', errors.length === 0, errors);
} catch (e) { check('run', false, String(e)); } finally {
  const gone = new Promise(r => chrome.once('exit', r)); chrome.kill(); await Promise.race([gone, wait(5000)]);
  rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
}
process.exit(failed ? 1 : 0);
