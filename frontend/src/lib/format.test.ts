import { describe, expect, it } from 'vitest';
import { formatBytes, formatDuration, formatInterval, fromLocalInput, toLocalInput } from './format';

describe('format utilities', () => {
  it('formats byte sizes without fake precision', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(1024)).toBe('1 KB');
    expect(formatBytes(1536 * 1024)).toBe('1.5 MB');
    expect(formatBytes(Number.NaN)).toBe('0 B');
  });

  it('formats durations and subscription intervals', () => {
    expect(formatDuration(90061)).toBe('1 天 1 小时');
    expect(formatDuration(120)).toBe('2 分钟');
    expect(formatInterval(300)).toBe('5 分钟');
    expect(formatInterval(86400)).toBe('1 天');
  });

  it('round-trips datetime-local values in the local timezone', () => {
    const iso = '2026-12-13T13:07:00.000Z';
    expect(fromLocalInput(toLocalInput(iso))).toBe(iso);
    expect(fromLocalInput('')).toBeNull();
  });
});
