/**
 * 阿里云验证码2.0 工具
 *
 * 使用 getInstance 回调获取验证码实例，通过 captcha.show() 直接弹出，
 * 避免按钮绑定时序问题。
 */
let _cfg = null
let _sdkPromise = null
let _captcha = null   // 验证码实例（由 getInstance 回调获取）
let _resolve = null   // 当前 showCaptcha 的 resolve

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

/** 修补验证码弹窗样式 */
function _patchCaptchaStyles() {
  // 标题栏间距
  const titleBar = document.querySelector('.aliyunCaptcha-top')
  if (titleBar) {
    titleBar.style.setProperty('padding', '9px 16px', 'important')
    titleBar.style.setProperty('height', 'auto', 'important')
  }
  // 滑块容器布局修复
  const slidingBody = document.getElementById('aliyunCaptcha-sliding-body')
  if (slidingBody) {
    slidingBody.style.setProperty('display', 'flex', 'important')
    slidingBody.style.setProperty('align-items', 'center', 'important')
    slidingBody.style.setProperty('flex-wrap', 'nowrap', 'important')
  }
  // 滑块按钮：液态玻璃效果 + 中心图标
  const slider = document.getElementById('aliyunCaptcha-sliding-slider')
  if (slider && !slider.dataset.y2wPatched) {
    slider.dataset.y2wPatched = '1'
    slider.style.setProperty('background', 'var(--y2w-bg-5)', 'important')
    slider.style.setProperty('border', '1px solid var(--y2w-border-strong)', 'important')
    slider.style.setProperty('border-radius', '8px', 'important')
    slider.style.setProperty('box-shadow',
      'inset 0 1px 0 var(--y2w-inset-hi), ' +
      'inset 0 -1px 0 var(--y2w-border-faint), ' +
      'inset 1px 0 0 var(--y2w-border-faint), ' +
      'inset -1px 0 0 var(--y2w-border-faint), ' +
      '0 1px 3px var(--y2w-shadow-soft)', 'important')
    slider.style.setProperty('position', 'relative', 'important')
    slider.style.setProperty('overflow', 'hidden', 'important')
    slider.style.setProperty('flex-shrink', '0', 'important')
    // 漩涡花瓣图标
    const icon = document.createElement('div')
    icon.className = 'y2w-slider-icon'
    icon.innerHTML = `<svg viewBox="0 0 32 32" width="20" height="20" xmlns="http://www.w3.org/2000/svg">
      <defs><path id="p" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16"/></defs>
      <g transform="rotate(-20,16,16)">
        <use href="#p" style="fill: var(--y2w-green)" opacity="0.9" transform="rotate(30,16,16)"/>
        <use href="#p" style="fill: var(--y2w-control-off)" opacity="0.55" transform="rotate(300,16,16)"/>
        <use href="#p" style="fill: var(--y2w-green)" opacity="0.5" transform="rotate(210,16,16)"/>
        <use href="#p" style="fill: var(--y2w-border-light)" opacity="0.35" transform="rotate(120,16,16)"/>
      </g>
      <circle cx="16" cy="16" r="2.5" style="fill: var(--y2w-green)" opacity="0.9"/>
    </svg>`
    icon.style.cssText = 'position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);display:flex;align-items:center;justify-content:center;pointer-events:none;'
    slider.appendChild(icon)
  }
}

/** 初始化验证码实例（可重复调用，失败后重试） */
function _initCaptcha() {
  const btnId = '_y2w_captcha_btn'
  if (!document.getElementById(btnId)) {
    const btn = document.createElement('button')
    btn.id = btnId
    btn.style.display = 'none'
    document.body.appendChild(btn)
  }

  window.initAliyunCaptcha({
    SceneId: _cfg.scene_id,
    prefix: _cfg.app_key,
    mode: 'popup',
    button: '#' + btnId,
    slideStyle: { width: 360, height: 40 },
    rem: 1,
    captchaVerifyCallback(captchaVerifyParam) {
      if (_resolve) {
        const r = _resolve
        _resolve = null
        r(captchaVerifyParam)
      }
      return new Promise((r) => r({ captchaResult: true }))
    },
    closeCallback() {
      if (_resolve) {
        const r = _resolve
        _resolve = null
        r('')
      }
    },
    getInstance(instance) {
      _captcha = instance
    },
    language: 'cn',
  })
}

export async function loadCaptchaConfig() {
  try {
    const api = (await import('./api')).default
    _cfg = await api.get('/auth/captcha')
    if (_cfg.app_key && !_cfg.disabled) {
      window.AliyunCaptchaConfig = { region: 'cn', prefix: _cfg.app_key }
    }
    await _sdkPromise
  } catch {
    _cfg = { disabled: true }
    return
  }

  if (!_cfg || _cfg.disabled) return

  _initCaptcha()
}

/**
 * 触发验证码弹窗，返回 captchaVerifyParam。
 */
export function showCaptcha() {
  if (!_cfg || _cfg.disabled) return Promise.resolve('')

  return new Promise(async (resolve, reject) => {
    await _sdkPromise

    if (!_cfg || _cfg.disabled) {
      resolve('')
      return
    }

    _resolve = resolve

    if (_captcha) {
      // 在弹窗出现前就开始监听，第一时间修补样式
      const observer = new MutationObserver(() => {
        const popup = document.getElementById('aliyunCaptcha-window-popup')
        if (popup && popup.style.display !== 'none') {
          observer.disconnect()
          _patchCaptchaStyles()
        }
      })
      observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['style', 'class'] })
      _captcha.show()
    } else {
      // 实例未就绪，重新初始化（首次失败后重试）
      _initCaptcha()
    }

    setTimeout(() => {
      if (_resolve === resolve) {
        _resolve = null
        reject(new Error('验证码超时'))
      }
    }, 3000)
  })
}
