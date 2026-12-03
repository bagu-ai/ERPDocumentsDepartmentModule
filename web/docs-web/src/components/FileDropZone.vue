<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

// 通用「拖进来 / 点这里选 / Ctrl+V 粘贴」的区域。
// 为什么单独写一个：文件选择框放哪儿、怎么防抖、粘贴从哪拿文件，三处需求一样；
// 上次把 input 放进 v-for 里出过「点不动」的事（同名 ref 变数组），这里只保留一份，
// 由 activePaste 决定「当前哪个区域响应粘贴」。
const props = defineProps({
  accept: { type: String, default: '' },
  hint: { type: String, default: '把文件拖进来，或点这里选择' },
  sub: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  activePaste: { type: Boolean, default: false },
})
const emit = defineEmits(['file', 'invalid'])

const input = ref(null)
const over = ref(false)
const accepted = computed(() =>
  (props.accept || '')
    .split(',')
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean)
)

function matches(file) {
  if (!accepted.value.length) return true
  const name = (file.name || '').toLowerCase()
  const type = (file.type || '').toLowerCase()
  return accepted.value.some((a) => {
    if (a.startsWith('.')) return name.endsWith(a)
    if (a.endsWith('/*')) return type.startsWith(a.slice(0, -1))
    return type === a
  })
}

function take(file) {
  if (!file) return
  if (!matches(file)) {
    emit('invalid', file)
    return
  }
  emit('file', file)
}

function onDrop(event) {
  event.preventDefault()
  over.value = false
  if (props.disabled) return
  const files = event.dataTransfer && event.dataTransfer.files
  if (files && files.length) take(files[0])
}

function onPick(event) {
  const file = event.target.files && event.target.files[0]
  event.target.value = ''
  take(file)
}

function open() {
  if (props.disabled) return
  if (input.value) input.value.click()
}

function onPaste(event) {
  if (!props.activePaste || props.disabled) return
  const data = event.clipboardData
  if (!data) return
  const files = []
  if (data.files && data.files.length) {
    for (const f of data.files) files.push(f)
  } else if (data.items) {
    for (const item of data.items) {
      if (item.kind === 'file') {
        const f = item.getAsFile()
        if (f) files.push(f)
      }
    }
  }
  const hit = files.find((f) => matches(f))
  if (!hit) return
  event.preventDefault()
  take(hit)
}

onMounted(() => window.addEventListener('paste', onPaste))
onBeforeUnmount(() => window.removeEventListener('paste', onPaste))

defineExpose({ open })
</script>

<template>
  <div
    class="drop"
    :class="{ over: over, disabled: disabled }"
    @dragenter.prevent="over = true"
    @dragover.prevent="over = true"
    @dragleave.prevent="over = false"
    @drop="onDrop"
    @click="open"
  >
    <div class="drop-hint">{{ hint }}</div>
    <div class="drop-sub" v-if="sub">{{ sub }}</div>
    <input ref="input" type="file" :accept="accept" style="display: none" @change="onPick" />
  </div>
</template>

<style scoped>
.drop {
  border: 1px dashed #c6cfdd;
  border-radius: 6px;
  background: #fbfcfe;
  padding: 10px 12px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.drop:hover { border-color: #7aa7e6; background: #f5f9ff; }
.drop.over { border-color: #2f6fd0; background: #eaf3ff; }
.drop.disabled { opacity: 0.55; cursor: not-allowed; }
.drop-hint { font-size: 12.5px; color: #3d4a5c; }
.drop-sub { font-size: 11.5px; color: #8a94a6; margin-top: 3px; }
</style>
