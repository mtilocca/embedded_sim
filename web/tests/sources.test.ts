import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

type Sources = typeof import('../src/sources');
type Store = typeof import('../src/store');

class FakeSocket {
  static all: FakeSocket[] = [];
  onopen?: () => void;
  onmessage?: (ev: { data: string }) => void;
  onclose?: () => void;
  onerror?: () => void;
  constructor(public url: string) {
    FakeSocket.all.push(this);
  }
  close() {
    this.onclose?.();
  }
}

let sources: Sources;
let store: Store;
let saved: Map<string, string>;

beforeEach(async () => {
  vi.useFakeTimers();
  FakeSocket.all = [];
  saved = new Map();
  vi.stubGlobal('requestAnimationFrame', () => 0);
  vi.stubGlobal('WebSocket', FakeSocket);
  vi.stubGlobal('location', { host: '192.168.1.45' });
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
  });
  vi.resetModules();
  sources = await import('../src/sources');
  store = await import('../src/store');
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('device WebSocket', () => {
  it('feeds firmware frames into the store', () => {
    sources.startDeviceSocket();
    const ws = FakeSocket.all[0];
    expect(ws.url).toBe('ws://192.168.1.45/ws');
    ws.onopen!();
    expect(store.conn.device).toBe('connected');
    ws.onmessage!({ data: '{"topic":"embedded_sim/d/pumps/flow","p":{"v":3,"t":10}}' });
    expect(store.signals.get('d/pumps/flow')?.value).toBe(3);
  });

  it('survives malformed frames', () => {
    sources.startDeviceSocket();
    const ws = FakeSocket.all[0];
    for (const data of ['', 'nope', 'null', '{}', '{"topic":5,"p":1}', '{"topic":"embedded_sim/d/s/x"}']) {
      expect(() => ws.onmessage!({ data })).not.toThrow();
    }
    expect(store.signals.size).toBe(0);
  });

  it('reconnects after the connection closes or errors', () => {
    sources.startDeviceSocket();
    FakeSocket.all[0].onerror!();
    expect(store.conn.device).toBe('disconnected');
    vi.advanceTimersByTime(2000);
    expect(FakeSocket.all).toHaveLength(2);
    expect(store.conn.device).toBe('connecting');
  });
});

describe('MQTT settings', () => {
  it('round-trips through localStorage and fills missing fields', () => {
    expect(sources.loadMqtt()).toEqual(sources.defaultMqtt);
    sources.saveMqtt({ ...sources.defaultMqtt, enabled: true, url: 'ws://broker:9001' });
    expect(sources.loadMqtt()).toMatchObject({ enabled: true, url: 'ws://broker:9001', topic: 'embedded_sim/#' });
    saved.set('embedded_sim.mqtt', '{"url":"ws://x"}');
    expect(sources.loadMqtt()).toEqual({ ...sources.defaultMqtt, url: 'ws://x' });
  });

  it('falls back to the defaults when storage is corrupt or unavailable', () => {
    saved.set('embedded_sim.mqtt', '{oops');
    expect(sources.loadMqtt()).toEqual(sources.defaultMqtt);
    vi.stubGlobal('localStorage', {
      getItem: () => { throw new Error('denied'); },
      setItem: () => { throw new Error('denied'); },
    });
    expect(sources.loadMqtt()).toEqual(sources.defaultMqtt);
    expect(() => sources.saveMqtt(sources.defaultMqtt)).not.toThrow();
  });

  it('is off when disabled or without a URL', () => {
    sources.applyMqtt({ ...sources.defaultMqtt, enabled: true, url: '' });
    expect(store.conn.mqtt).toBe('off');
  });
});
