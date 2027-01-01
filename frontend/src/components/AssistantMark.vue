<template>
  <svg class="quill" viewBox="0 0 36 36" aria-hidden="true" focusable="false">
    <path fill="currentColor" d="M6 28.6C12.5 8 19.4 6 31.7 4.1c-1.2 6.2-3.2 10.7-6.9 13.9l-6 .6 3.8 1.3c-3 2.4-7.6 3.6-11.1 4.1L27 8.6C19.1 14 13.3 19.8 8.1 29.1a1.15 1.15 0 0 1-2.1-.5Z"/>
    <g fill="var(--foil)">
      <path class="spark" d="M10 2c.5 4 1 5.2 5.4 6.1C11 9 10.5 10.2 10 14.2 9.4 10.2 9 9 4.5 8.1 9 7.2 9.4 6 10 2Z"/>
      <path d="M10.4 30c8.3-2.7 17.7-3.1 21.7-.8-6.9-1-15.5 1.7-20.4 2.4-1.7.2-2.2-1.1-1.3-1.6Z"/>
    </g>
  </svg>
</template>
<style scoped>
svg.quill { width:64%; height:64%; stroke:none; flex:none; overflow:visible }
.spark { transform-origin:10px 8px }
@media (prefers-reduced-motion:no-preference) {
  button:hover .spark, .is-busy .spark { animation:wink 1.6s ease-in-out infinite }
}
@keyframes wink { 50% { transform:scale(.68) rotate(90deg); opacity:.68 } }
</style>
