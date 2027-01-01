import { createApp } from 'vue'
import { installUi } from './ui'
import './styles/tokens.css'
import './style.css'
import App from './App.vue'
import './styles/river.css'
import router from './router'
import { initTheme } from './utils/theme'

// 账号配置在路由确认用户后合并读取，首帧沿用缓存主题。
initTheme()

const app = createApp(App)

installUi(app)
app.use(router)
app.mount('#app')
