#!/usr/bin/env node
// Capture native-size reference canvases from the supplied Orbit simulator.
import {spawn} from "node:child_process";
import {once} from "node:events";
import {mkdir, mkdtemp, readFile, rm, writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join, resolve} from "node:path";
import {pathToFileURL} from "node:url";
import {setTimeout as delay} from "node:timers/promises";

const destination = resolve(process.argv[2] ?? ".release-pipeline/orbit-reference");
const chromium = process.env.ORBIT_CHROME ??
  (process.platform === "darwin" ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" : "chromium");
const source = pathToFileURL(resolve("assets/orbit/reference.html")).href;
const profile = await mkdtemp(join(tmpdir(), "orbit-chrome-"));
const browser = spawn(chromium, [
  "--headless", "--no-first-run", "--disable-gpu",
  "--disable-background-networking", "--remote-debugging-port=0",
  `--user-data-dir=${profile}`, "about:blank",
], {stdio: "ignore"});

async function ready() {
  for (let attempt = 0; attempt < 160; attempt++) {
    if (browser.exitCode !== null) throw new Error("Chrome stopped before opening DevTools");
    try {
      return (await readFile(join(profile, "DevToolsActivePort"), "utf8")).split("\n")[0];
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
      await delay(50);
    }
  }
  throw new Error("Chrome did not open a DevTools port");
}

let socket;
try {
  const port = await ready();
  const tabs = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  socket = new WebSocket(tabs.find(tab => tab.type === "page").webSocketDebuggerUrl);
  await once(socket, "open");
  const pending = new Map();
  let nextId = 0;
  socket.addEventListener("message", event => {
    const reply = JSON.parse(event.data);
    const callback = pending.get(reply.id);
    if (callback) {
      pending.delete(reply.id);
      if (reply.error) callback.reject(new Error(reply.error.message));
      else callback.resolve(reply.result);
    }
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++nextId;
    pending.set(id, {resolve, reject});
    socket.send(JSON.stringify({id, method, params}));
  });
  const evaluate = async expression => {
    const result = await call("Runtime.evaluate", {expression, awaitPromise: true, returnByValue: true});
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? result.exceptionDetails.text);
    return result.result.value;
  };

  const fonts = [
    ["Inter", "glass", [300, 400, 500]],
    ["Barlow Semi Condensed", "drive", [500, 600]],
    ["IBM Plex Sans", "precision", [400, 500]],
    ["Manrope", "hearth", [500, 600]],
    ["Fredoka", "kids", [500, 600]],
  ];
  const inlineFonts = [];
  for (const [family, theme, weights] of fonts) {
    for (const weight of weights) {
      const file = await readFile(`esphome/orbit/fonts/${theme}-${weight}.ttf`);
      inlineFonts.push([family, weight, file.toString("base64")]);
    }
  }
  // Serve the reference with only the exact fonts embedded in the firmware.
  // Removing the external stylesheet prevents a browser font download from
  // changing a baseline halfway through the capture.
  let html = await readFile(new URL(source), "utf8");
  html = html.replace(/<link[^>]*fonts\.googleapis\.com[^>]*>/g, "");
  html = html.replace(/<link[^>]*fonts\.gstatic\.com[^>]*>/g, "");
  const fixture = join(profile, "orbit.html");
  await writeFile(fixture, html);
  await call("Page.navigate", {url: pathToFileURL(fixture).href + "#compare"});
  for (let attempt = 0; attempt < 160; attempt++) {
    if (await evaluate("Boolean(window.__orbit && document.querySelector('#cmp canvas'))")) break;
    await delay(50);
  }
  await evaluate(`Promise.all(${JSON.stringify(inlineFonts)}.map(async ([name, weight, data]) => {
    const font = await new FontFace(name, 'url(data:font/ttf;base64,' + data + ')', {weight: String(weight)}).load();
    document.fonts.add(font);
  }))`);
  await mkdir(destination, {recursive: true});
  let count = 0;
  for (const mode of ["night", "day"]) {
    const images = await evaluate(`(() => {
      document.querySelector('#c-mode [data-v="${mode}"]').click();
      const output = document.createElement('canvas');
      output.width = output.height = 360;
      const ctx = output.getContext('2d', {willReadFrequently: true});
      const images = {};
      for (const view of document.querySelectorAll('#cmp canvas')) {
        ctx.clearRect(0, 0, 360, 360);
        ctx.drawImage(view, 0, 0, 360, 360);
        const bitmap = ctx.getImageData(0, 0, 360, 360);
        for (let i = 0; i < bitmap.data.length; i += 4) {
          bitmap.data[i] &= 248;
          bitmap.data[i + 1] &= 252;
          bitmap.data[i + 2] &= 248;
        }
        ctx.putImageData(bitmap, 0, 0);
        images[view.dataset.t + '-' + view.dataset.s] = output.toDataURL().split(',')[1];
      }
      return images;
    })()`);
    if (Object.keys(images).length !== 40) throw new Error("Orbit comparison matrix is incomplete");
    for (const [name, content] of Object.entries(images)) {
      await writeFile(join(destination, `${mode}-${name}.png`), Buffer.from(content, "base64"));
      count++;
    }
  }
  console.log(`Rendered ${count} RGB565 reference views in ${destination}`);
} finally {
  socket?.close();
  if (browser.exitCode === null) {
    const exited = once(browser, "exit");
    browser.kill();
    await exited;
  }
  await rm(profile, {recursive: true, force: true, maxRetries: 3});
}
