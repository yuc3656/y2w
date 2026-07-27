/**
 * 阿里云验证码2.0 工具
 */
let _cfg = null
let _sdkPromise = null

// 模块加载时立即开始加载 SDK，不等配置
_sdkPromise = new Promise((resolve) => {
  if (typeof window.initAliyunCaptcha !== 'undefined') {
    resolve()
    return
  }
  const s = document.createElement('script')
  s.src = 'https://o.alicdn.com/captcha-frontend/aliyunCaptcha/AliyunCaptcha.js'
  s.onload = () => { resolve() }
  s.onerror = () => resolve()
  document.head.appendChild(s)
})

export async function loadCaptchaConfig() {
  try {
    const api = (await import('./api')).default
    _cfg = await api.get('/auth/captcha')
    if (_cfg.app_key && !_cfg.disabled) {
      window.AliyunCaptchaConfig = { region: 'cn', prefix: _cfg.app_key }
    }
    // 确保 SDK 已加载
    await _sdkPromise
  } catch {
    _cfg = { disabled: true }
  }
}

export function showCaptcha() {
  if (!_cfg || _cfg.disabled) return Promise.resolve('')

  return new Promise(async (resolve) => {
    // 等待 SDK 就绪
    await _sdkPromise

    const id = '_y2w_captcha_btn'
    let btn = document.getElementById(id)
    if (!btn) {
      btn = document.createElement('button')
      btn.id = id
      btn.style.display = 'none'
      document.body.appendChild(btn)
    }

    window.initAliyunCaptcha({
      SceneId: _cfg.scene_id,
      prefix: _cfg.app_key,
      mode: 'popup',
      language: 'cn',
      button: '#' + id,
      captchaVerifyCallback(captchaVerifyParam) {
        resolve(captchaVerifyParam)
        return new Promise((r) => r({ captchaResult: true }))
      },
    })

    setTimeout(() => document.getElementById(id)?.click(), 300)
  })
}
