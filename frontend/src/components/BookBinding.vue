<template>
  <span class="binding" :class="'edition-' + (bookId % 8)" aria-hidden="true">
    <span class="painting"></span>
    <svg viewBox="0 0 88 120" fill="none" stroke="currentColor" stroke-width=".7">
      <path d="M13 6H82V114H13ZM16 9H79M16 111H79" opacity=".65"/>
      <path d="M13 15Q22 15 22 6M73 6Q73 15 82 15M13 105Q22 105 22 114M73 114Q73 105 82 105" />
      <path d="M40 21H55M45 25H50" />
      <path v-for="n in 9" :key="n" :d="'M14 ' + (92 + n * 1.8) + ' q13 -8 31 -3 t36 -5'" opacity=".5"/>
    </svg>
  </span>
</template>
<script setup>
defineProps({ bookId: { type: Number, required: true } })
</script>
<style scoped>
.binding {
  display:block; flex:0 0 var(--binding-width,84px); position:relative; isolation:isolate;
  aspect-ratio:88/120; border-radius:3px 7px 7px 3px;
  color:var(--foil); background:var(--cloth,var(--y2w-ink));
  box-shadow:1px 1px var(--y2w-paper),2px 2px var(--line),3px 3px var(--y2w-paper),4px 4px var(--line),3px 7px 12px -3px var(--y2w-shadow-mid);
  transition:transform .45s cubic-bezier(.2,.8,.2,1);
}
.painting,.binding::after,.binding svg { position:absolute; inset:0; width:100%; height:100%; border-radius:inherit }
.painting {
  background:var(--cover,url('/river-moon.webp')) var(--crop,98%) 47% / auto 90% no-repeat;
  mask-image:linear-gradient(transparent 8%,#000 38%,#000 63%,transparent 89%);
  opacity:.91;
}
.binding::after {
  content:''; background:linear-gradient(90deg,#18150555,#fff3 4%,transparent 7%,#170b0166 9%,#fff3 11%,transparent 14%,transparent 96%,#100d0126);
  box-shadow:inset 0 0 0 1px var(--y2w-border-faint);
}
.edition-1 { --cloth:#95482b; --cover:url('/river-dawn.webp'); --crop:80% }
.edition-2 { --cloth:#284866; --cover:url('/river-voice.webp'); --crop:89% }
.edition-7 { --cloth:#664540; --cover:url('/river-dawn.webp'); --crop:58% }
.edition-4 { --cloth:#15364f; --crop:63% }
.edition-5 { --cloth:#235340; --cover:url('/river-dawn.webp'); --crop:97% }
.edition-6 { --cloth:var(--y2w-slate); --cover:url('/river-voice.webp'); --crop:68% }
.edition-0 { --cloth:var(--y2w-ochre); --cover:url('/river-dawn.webp'); --crop:99% }
:is(.volume,.library-card):is(:hover,:focus-visible) .binding { transform:perspective(350px) rotateY(-11deg) translateY(-4px) }
</style>
