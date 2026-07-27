import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// API 代理目标端口：开发环境默认 8001，可通过环境变量 VITE_API_PORT 覆盖
const apiPort = process.env.VITE_API_PORT || 8001
// 开发服务端口：默认 3001（避免与生产端口 3000 冲突），可通过环境变量 VITE_DEV_PORT 覆盖
const devPort = parseInt(process.env.VITE_DEV_PORT) || 3001

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '0.0.0.0',
    port: devPort,
    allowedHosts: true,
    proxy: {
      '/api': {
        target: `http://127.0.0.1:${apiPort}`,
        changeOrigin: true,
      },
    },
  },
})
