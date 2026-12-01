<template>
  <div class="agent-upload">
    <div class="agent-upload-head">
      <el-icon><UploadFilled /></el-icon>
      <span>{{ card.hint || '选择或拖入要转写的音视频文件' }}</span>
    </div>

    <div class="agent-upload-row">
      <el-select v-model="asrModel" size="small" class="agent-upload-select" :disabled="busy">
        <el-option
          v-for="opt in asrOptions"
          :key="opt.value"
          :label="opt.label"
          :value="opt.value"
        />
      </el-select>
      <label class="agent-upload-btn" :class="{ 'is-busy': busy }">
        <input
          ref="inputRef"
          type="file"
          multiple
          :accept="card.accept || ''"
          :disabled="busy"
          @change="onPick"
        />
        {{ busy ? '上传中…' : '选择文件' }}
      </label>
    </div>

    <p class="agent-upload-tip">
      支持 {{ formatAccept(card.accept) }}，单文件最大 {{ card.max_file_size_mb || 5000 }} MB
    </p>

    <ul v-if="progressList.length" class="agent-upload-list">
      <li v-for="item in progressList" :key="item.taskId" class="agent-upload-item">
        <span class="agent-upload-name">{{ item.name }}</span>
        <el-progress
          :percentage="item.progress"
          :stroke-width="5"
          :show-text="false"
          class="agent-upload-progress"
        />
        <span class="agent-upload-pct">{{ item.progress }}%</span>
      </li>
    </ul>

    <p v-if="doneCount" class="agent-upload-done">
      已完成 {{ doneCount }} 个上传，转写完成后会出现在任务列表里
    </p>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import { useTaskUpload } from '../../composables/useTaskUpload'

const props = defineProps({
  card: { type: Object, required: true },
})
const emit = defineEmits(['uploaded'])

const asrOptions = computed(() => {
  const models = props.card.asr_models || []
  return models.length ? models : [{ value: 'doubao_v2', label: '豆包云端（更准）' }]
})
const asrModel = ref(props.card.default_asr_model || asrOptions.value[0].value)
const inputRef = ref(null)
const filesInFlight = reactive([])
const doneCount = ref(0)

const { uploadingTasks, uploadFiles } = useTaskUpload({
  onTaskCreated(taskId, file) {
    filesInFlight.push({ taskId, name: file.name })
  },
  onSettled(taskId, result) {
    const idx = filesInFlight.findIndex(item => item.taskId === taskId)
    if (idx >= 0) filesInFlight.splice(idx, 1)
    if (result?.ok) {
      doneCount.value += 1
      emit('uploaded', taskId)
    }
  },
})

const busy = computed(() => filesInFlight.length > 0)
const progressList = computed(() =>
  filesInFlight.map(item => ({
    ...item,
    progress: uploadingTasks[item.taskId]?.progress || 0,
  })),
)

function formatAccept(accept) {
  if (!accept) return '音视频文件'
  return accept
    .split(',')
    .filter(Boolean)
    .map(item => item.replace('.', '').toUpperCase())
    .slice(0, 8)
    .join(' / ')
}

async function onPick(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (!files.length) return
  if (!asrModel.value) {
    ElMessage.warning('请先选择转写引擎')
    return
  }
  await uploadFiles(files, { asrModel: asrModel.value, useOss: false })
}
</script>

<style scoped>
.agent-upload {
  margin-top: 8px;
  padding: 10px;
  border: 1px dashed var(--y2w-green-border);
  border-radius: var(--y2w-r-sm);
  background: var(--y2w-green-surface-soft, var(--y2w-panel-bg-soft));
}
.agent-upload-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--y2w-text);
  margin-bottom: 8px;
}
.agent-upload-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.agent-upload-select {
  flex: 1;
  min-width: 0;
}
.agent-upload-btn {
  flex: none;
  padding: 5px 12px;
  font-size: 12px;
  color: var(--y2w-on-green);
  background: var(--y2w-green);
  border-radius: var(--y2w-r-sm);
  cursor: pointer;
  transition: opacity var(--y2w-duration) var(--y2w-ease);
}
.agent-upload-btn:hover { opacity: 0.88; }
.agent-upload-btn.is-busy { opacity: 0.6; cursor: default; }
.agent-upload-btn input { display: none; }
.agent-upload-tip {
  margin: 6px 0 0;
  font-size: 11px;
  color: var(--y2w-text-muted);
  line-height: 1.5;
}
.agent-upload-list {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
}
.agent-upload-item {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
}
.agent-upload-name {
  flex: 1;
  min-width: 0;
  font-size: 11px;
  color: var(--y2w-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.agent-upload-progress { width: 70px; flex: none; }
.agent-upload-pct {
  flex: none;
  width: 32px;
  text-align: right;
  font-size: 11px;
  color: var(--y2w-text-muted);
}
.agent-upload-done {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--y2w-green);
}
</style>
