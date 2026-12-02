import { beforeEach, describe, expect, it, vi } from 'vitest';

type Store = typeof import('../src/store');

let store: Store;
let frames: FrameRequestCallback[];
const flush = () => frames.splice(0).forEach((f) => f(0));

// The store is a module-level singleton: load a fresh copy for every test.
beforeEach(async () => {
  frames = [];
  vi.stubGlobal('requestAnimationFrame', (f: FrameRequestCallback) => frames.push(f));
  vi.resetModules();
  store = await import('../src/store');
});

const TOPIC = 'embedded_sim/stm32-01/sensors/demo_temp';
const sample = (v: number, t: number, extra: object = {}) =>
  JSON.stringify({ v, u: 'degC', q: 'good', t, ...extra });
const only = () => [...store.signals.values()][0];

describe('telemetry', () => {
  it('creates a signal from the topic and payload', () => {
    store.ingest(TOPIC, sample(21.5, 1000), 'device');
    expect(only()).toMatchObject({
      key: 'stm32-01/sensors/demo_temp', device: 'stm32-01', sim: 'sensors', signal: 'demo_temp',
      value: 21.5, unit: 'degC', quality: 'good', t: 1000, ys: [21.5],
    });
  });

  it('defaults unit and quality', () => {
    store.ingest(TOPIC, '{"v":1,"t":5}', 'mqtt');
    expect(only()).toMatchObject({ unit: '', quality: 'good' });
  });

  it('keeps one copy of a sample that arrives from both sources', () => {
    store.ingest(TOPIC, sample(1, 1000), 'device');
    store.ingest(TOPIC, sample(1, 1000), 'mqtt');
    store.ingest(TOPIC, sample(2, 1500), 'mqtt');
    store.ingest(TOPIC, sample(1, 1000), 'device'); // late straggler
    expect(only().ys).toEqual([1, 2]);
    expect(only().value).toBe(2);
  });

  it('resumes after the device reboots and its uptime starts again', () => {
    store.ingest(TOPIC, sample(1, 3_600_000), 'device');
    store.ingest(TOPIC, sample(2, 800), 'device');
    store.ingest(TOPIC, sample(3, 1300), 'device');
    expect(only()).toMatchObject({ value: 3, t: 1300, ys: [1, 2, 3] });
  });

  it('bounds the history', () => {
    for (let i = 1; i <= 700; i++) store.ingest(TOPIC, sample(i, i * 500), 'device');
    expect(only().ys).toHaveLength(600);
    expect(only().xs).toHaveLength(600);
    expect(only().ys[0]).toBe(101);
  });

  it.each([
    ['not JSON', TOPIC, '{v:'],
    ['JSON null', TOPIC, 'null'],
    ['a bare number', TOPIC, '12'],
    ['a string value', TOPIC, '{"v":"12","t":1}'],
    ['no value', TOPIC, '{"t":1}'],
    ['a foreign root', 'other/dev/sim/sig', sample(1, 1)],
    ['a short topic', 'embedded_sim/dev/sim', sample(1, 1)],
    ['a long topic (command)', `${TOPIC}/set`, sample(1, 1)],
    ['a null status', 'embedded_sim/dev/status', 'null'],
  ])('ignores %s', (_name, topic, text) => {
    expect(() => store.ingest(topic, text, 'mqtt')).not.toThrow();
    expect(store.signals.size).toBe(0);
    expect(store.devices.size).toBe(0);
  });
});

describe('device status', () => {
  it('records and updates the state, including the last will', () => {
    store.ingest('embedded_sim/esp32-01/status', '{"state":"online","board":"esp32","uptime_ms":42}', 'mqtt');
    expect(store.devices.get('esp32-01')).toMatchObject({ state: 'online', board: 'esp32', uptime_ms: 42 });
    store.ingest('embedded_sim/esp32-01/status', '{"state":"offline"}', 'mqtt');
    expect(store.devices.get('esp32-01')).toMatchObject({ state: 'offline', board: '', uptime_ms: 0 });
  });
});

describe('log, pause and notification', () => {
  it('logs every message, bounded', () => {
    for (let i = 0; i < 350; i++) store.ingest('junk', String(i), 'mqtt');
    expect(store.log).toHaveLength(300);
    expect(store.log[0].payload).toBe('50');
  });

  it('while paused freezes log and history but keeps the latest value', () => {
    store.ingest(TOPIC, sample(1, 1000), 'device');
    store.setPaused(true);
    expect(store.isPaused()).toBe(true);
    store.ingest(TOPIC, sample(2, 2000), 'device');
    expect(store.log).toHaveLength(1);
    expect(only()).toMatchObject({ value: 2, ys: [1] });
  });

  it('coalesces notifications into one animation frame', () => {
    const fn = vi.fn();
    store.subscribe(fn);
    store.ingest(TOPIC, sample(1, 1000), 'device');
    store.ingest(TOPIC, sample(2, 2000), 'device');
    store.setConn('mqtt', 'connected');
    expect(frames).toHaveLength(1);
    flush();
    expect(fn).toHaveBeenCalledTimes(1);
    expect(store.conn.mqtt).toBe('connected');
  });

  it('does not notify for ignored messages', () => {
    store.ingest(TOPIC, 'garbage', 'device');
    expect(frames).toHaveLength(0);
  });
});
