import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const source = path => readFileSync(new URL(path, import.meta.url), 'utf8');

test('音频分帧保持 16 位单声道采样顺序，越界信号被限幅', () => {
  const frames = [];
  let processor;
  runInNewContext(source('../public/voice-pcm.js'), {
    AudioWorkletProcessor: class { port = { postMessage: samples => frames.push(samples) }; },
    registerProcessor(name, Processor) {
      assert.equal(name, 'voice-pcm');
      processor = new Processor();
    },
  });
  processor.process([]);
  processor.process([[Float32Array.of(-2, -0.5, 0, 0.5, 2)]]);
  assert.equal(frames.length, 0);
  for (let i = 0; i < 32; i++) processor.process([[new Float32Array(128)]]);
  assert.equal(frames.length, 2);
  assert.equal(frames[0].byteLength, 4096);
  assert.deepEqual([...frames[0].slice(0, 5)], [-32768, -16384, 0, 16383, 32767]);
  assert.notEqual(frames[0].buffer, frames[1].buffer);
});

const compiled = ts.transpileModule(source('../src/api/voiceInterview.ts'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;

function harness(handlers = {}) {
  const sockets = [];
  const timers = new Map();
  const api = {};
  class Socket {
    static OPEN = 1;
    readyState = Socket.OPEN;
    constructor() { sockets.push(this); }
    receive(data) { this.onmessage({ data: JSON.stringify(data) }); }
    send(data) { this.sent = JSON.parse(data); }
    close(code) { this.readyState = 3; this.onclose({ code }); }
  }
  runInNewContext(compiled, {
    exports: api, require: () => ({}), WebSocket: Socket, console,
    setTimeout(fn, delay) { timers.set(delay, fn); return delay; },
    clearTimeout(id) { timers.delete(id); },
  });
  const ws = api.connectWebSocket(7, 'ws://localhost/ws/voice-interview/7', handlers);
  function tick(delay) {
    const fn = timers.get(delay);
    assert.ok(fn);
    timers.delete(delay);
    fn();
  }
  return { ws, sockets, timers, tick };
}

test('以服务端欢迎消息确认连接，提交使用校对后的文本，旧连接回调失效', () => {
  let ready = 0;
  const subtitles = [];
  const { ws, sockets, tick } = harness({
    onOpen: () => ready++,
    onSubtitle: (...args) => subtitles.push(args),
  });
  assert.equal(ready, 0);
  sockets[0].receive({ type: 'control', action: 'welcome' });
  assert.equal(ready, 1);
  assert.ok(ws.sendControl('submit', { text: '校对稿' }));
  assert.equal(sockets[0].sent.data.text, '校对稿');
  sockets[0].close(1006);
  tick(2000);
  sockets[0].receive({ type: 'subtitle', text: '过期' });
  sockets[1].receive({ type: 'control', action: 'welcome' });
  sockets[1].receive({ type: 'subtitle', text: '新回答', isFinal: true });
  assert.equal(ready, 2);
  assert.deepEqual(subtitles, [['新回答', true]]);
});

test('异常断线最多重试三次，主动离开取消计时器', () => {
  const { sockets, timers, tick } = harness();
  for (const delay of [2000, 4000, 6000]) {
    sockets.at(-1).close(1006);
    tick(delay);
  }
  sockets.at(-1).close(1006);
  assert.equal(sockets.length, 4);
  assert.equal(timers.size, 0);
  const pending = harness();
  pending.sockets[0].close(1006);
  pending.ws.disconnect();
  assert.equal(pending.timers.size, 0);
});

test('旧窗口被替换和未授权时不重连', () => {
  for (const code of [1000, 1008]) {
    const { sockets, timers } = harness();
    sockets[0].close(code);
    assert.equal(timers.size, 0);
  }
});
