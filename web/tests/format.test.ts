import { afterEach, describe, expect, it, vi } from 'vitest';
import { ago, fmt, uptime } from '../src/dom';

afterEach(() => vi.useRealTimers());

describe('formatting', () => {
  it.each([
    [0, '0.000'], [1.23456, '1.235'], [-12.345678, '-12.35'], [1234.56, '1234.6'],
    [123456, '1.23e+5'], [0.0001234, '1.23e-4'],
  ])('fmt(%d) = %s', (v, want) => expect(fmt(v)).toBe(want));

  it.each([[0, '0:00:00'], [61_999, '0:01:01'], [90_061_000, '25:01:01']])(
    'uptime(%d) = %s', (ms, want) => expect(uptime(ms)).toBe(want));

  it('describes age relative to now', () => {
    vi.useFakeTimers({ now: 1_000_000 });
    expect(ago(999_000)).toBe('now');
    expect(ago(1_005_000)).toBe('now'); // clock skew never goes negative
    expect(ago(970_000)).toBe('30s ago');
    expect(ago(400_000)).toBe('10m ago');
  });
});
