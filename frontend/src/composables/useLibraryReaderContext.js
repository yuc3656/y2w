import { computed, ref, watch } from 'vue'
import api from '../utils/api.js'

const VALID_SORTS = new Set(['created', 'title', 'custom'])

function firstQueryValue(value) {
  return Array.isArray(value) ? value[0] : value
}

export function useLibraryReaderContext(route, router) {
  const library = ref(null)
  const items = ref([])
  const loading = ref(false)
  const error = ref('')
  let requestSequence = 0

  const libId = computed(() => firstQueryValue(route.query.lib_id) || null)
  const itemId = computed(() => firstQueryValue(route.query.item_id) || null)
  const sortBy = computed(() => {
    const value = firstQueryValue(route.query.sort_by)
    return VALID_SORTS.has(value) ? value : 'title'
  })
  const taskId = computed(() => String(route.params.taskId || ''))
  const requested = computed(() => Boolean(libId.value))

  const currentItem = computed(() => {
    if (!items.value.length) return null
    if (itemId.value) {
      const exact = items.value.find(item => String(item.item_id) === String(itemId.value))
      return exact?.task_id === taskId.value ? exact : null
    }
    return items.value.find(item => item.task_id === taskId.value) || null
  })
  const currentIndex = computed(() => currentItem.value
    ? items.value.findIndex(item => item.item_id === currentItem.value.item_id)
    : -1)
  const previousItem = computed(() => currentIndex.value > 0 ? items.value[currentIndex.value - 1] : null)
  const nextItem = computed(() => currentIndex.value >= 0 && currentIndex.value < items.value.length - 1
    ? items.value[currentIndex.value + 1]
    : null)
  const active = computed(() => requested.value && !loading.value && !error.value && Boolean(currentItem.value))

  async function loadDirectory() {
    const currentRequest = ++requestSequence
    library.value = null
    items.value = []
    error.value = ''
    if (!libId.value) {
      loading.value = false
      return
    }

    loading.value = true
    try {
      const data = await api.get(`/documents/libraries/${libId.value}/reader-items`, {
        params: { sort_by: sortBy.value },
      })
      if (currentRequest !== requestSequence) return
      library.value = data.library
      items.value = data.items || []

      const match = itemId.value
        ? items.value.find(item => String(item.item_id) === String(itemId.value) && item.task_id === taskId.value)
        : items.value.find(item => item.task_id === taskId.value)
      if (!match) {
        error.value = '当前文档不在该文档集中'
        return
      }

      if (!itemId.value || sortBy.value !== firstQueryValue(route.query.sort_by)) {
        await router.replace({
          path: route.path,
          query: { ...route.query, item_id: String(match.item_id), sort_by: sortBy.value },
          hash: route.hash,
        })
      }
    } catch (loadError) {
      if (currentRequest !== requestSequence) return
      error.value = loadError.message || '文档目录加载失败'
    } finally {
      if (currentRequest === requestSequence) loading.value = false
    }
  }

  function routeForItem(item) {
    return {
      path: `/task/${item.task_id}`,
      query: {
        lib_id: String(libId.value),
        item_id: String(item.item_id),
        sort_by: sortBy.value,
        ...(route.query.tab ? { tab: firstQueryValue(route.query.tab) } : {}),
      },
    }
  }

  watch([libId, sortBy], loadDirectory, { immediate: true })

  return {
    requested,
    active,
    loading,
    error,
    library,
    items,
    libId,
    itemId,
    sortBy,
    currentItem,
    currentIndex,
    previousItem,
    nextItem,
    routeForItem,
    reloadDirectory: loadDirectory,
  }
}
