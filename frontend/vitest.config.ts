import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
    // Serial workers also avoid temporary-transform races on brokered Windows filesystems.
    minWorkers: 1,
    maxWorkers: 1,
  },
});
