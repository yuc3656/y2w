<template>
  <div id="app-layout">
    <!-- Header -->
    <header class="app-header">
      <div class="header-content">
        <div class="logo anim-fade-up" @click="$router.push('/')">
          <!-- 漩涡图标：实心叶片，倾斜效果（左深右外） -->
          <svg class="logo-vortex" viewBox="0 0 32 32" width="38" height="38">
            <defs>
              <path id="petal" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" />
            </defs>
            <g transform="rotate(-20,16,16)">
              <!-- 右侧叶片（更靠外、更亮） -->
              <use href="#petal" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)" />
              <use href="#petal" fill="#555555" opacity="0.55" transform="rotate(300,16,16)" />
              <!-- 左侧叶片（更深、更暗） -->
              <use href="#petal" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)" />
              <use href="#petal" fill="#444444" opacity="0.35" transform="rotate(120,16,16)" />
            </g>
            <!-- 中心点 -->
            <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9" />
          </svg>
          <span class="title"><span class="title-y">y</span><span class="title-rest">2w</span></span>
        </div>
      </div>
    </header>

    <!-- Main Content with page transition -->
    <main class="app-main">
      <router-view v-slot="{ Component }">
        <transition name="slide-fade" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>
  </div>
</template>

<script setup>
</script>

<style>
#app-layout {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

/* Header */
.app-header {
  background: #000000;
  border-bottom: 1px solid var(--y2w-border);
  display: flex;
  align-items: center;
  padding: 0 32px;
  height: 64px;
  position: sticky;
  top: 0;
  z-index: 10;
}

.header-content {
  display: flex;
  align-items: center;
  width: 100%;
  max-width: 1400px;
  margin: 0 auto;
}

.logo {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
  transition: opacity var(--y2w-duration) var(--y2w-ease);
}
.logo:hover {
  opacity: 0.8;
}

.title {
  font-size: 27px;
  font-weight: 700;
  color: #fff;
  letter-spacing: 3px;
}
.title-y {
  font-size: 34px;
}


/* Main */
.app-main {
  flex: 1;
  max-width: 1400px;
  margin: 0 auto;
  width: 100%;
  padding: 32px 32px 64px;
}
</style>