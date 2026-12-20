import { defineConfig } from 'umi';

const backend = 'http://127.0.0.1:7788';

export default defineConfig({
  npmClient: 'npm',
  title: 'Browser Script Studio · 多步脚本工作台',
  routes: [{ path: '/', component: './Studio' }],
  mfsu: false,
  hash: true,
  outputPath: '../app/static',
  publicPath: process.env.NODE_ENV === 'production' ? '/assets/' : '/',
  proxy: {
    '/api': { target: backend },
    '/ws': { target: backend, ws: true },
    '/vnc': { target: backend, ws: true },
  },
});
