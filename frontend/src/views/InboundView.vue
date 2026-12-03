<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { listItems, listLocations, recordInbound } from '@/api/inventory'
import { auth } from '@/stores/auth'

const allowed = computed(() => auth.user?.can_record_inbound)
const storageKey = 'pending-inbound:' + auth.user?.username
const form = reactive({ source_type: 'opening', item_id: '', location_id: '', quantity: '' })
const search = ref('')
const items = ref([])
const locations = ref([])
const page = ref(1)
const hasNext = ref(false)
const loading = ref(false)
const ready = ref(false)
const saving = ref(false)
const error = ref('')
const message = ref('')
const pending = ref(null)
const selected = computed(() => items.value.find((item) => item.id === form.item_id))

async function searchItems(targetPage = 1) {
  const data = await listItems({ q: search.value, page: targetPage })
  items.value = data.results
  page.value = data.page
  hasNext.value = data.page * data.page_size < data.count
  if (!selected.value) form.item_id = ''
}

async function load(targetPage = 1) {
  if (loading.value) return
  loading.value = true
  ready.value = false
  error.value = ''
  try {
    const [result] = await Promise.all([listLocations(), searchItems(targetPage)])
    locations.value = result.results.filter((location) => location.is_active)
    ready.value = true
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

function forgetRequest() {
  sessionStorage.removeItem(storageKey)
  pending.value = null
}

async function submit() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  message.value = ''
  try {
    if (!pending.value) {
      const body = { ...form, request_id: crypto.randomUUID() }
      const label =
        selected.value.name +
        ' · ' +
        locations.value.find((loc) => loc.id === form.location_id).name
      sessionStorage.setItem(storageKey, JSON.stringify({ body, label }))
      pending.value = { body, label }
    }
    const { body, label } = pending.value
    const result = await recordInbound(body)
    message.value =
      label + '，已登记 ' + result.quantity + (result.created ? '。' : '（已确认此前的请求）。')
    forgetRequest()
    form.quantity = ''
    form.source_type = 'direct'
    if (!ready.value) await load()
  } catch (e) {
    error.value = e.message
    if ([400, 403, 409].includes(e.status)) {
      forgetRequest()
      if (!ready.value) await load()
      error.value = e.message
    }
  } finally {
    saving.value = false
  }
}
onMounted(() => {
  if (!allowed.value) return
  const saved = sessionStorage.getItem(storageKey)
  if (saved) pending.value = JSON.parse(saved)
  if (!pending.value) load()
})
</script>
<template>
  <div class="page-heading">
    <h1>入库登记</h1>
    <RouterLink to="/inventory" class="text-button">查看库存</RouterLink>
  </div>
  <p v-if="!allowed" class="alert">当前账号仅可查询库存。请联系管理员分配入库登记权限。</p>
  <section v-else class="form-panel">
    <p v-if="message" class="alert success" role="status">{{ message }}</p>
    <p v-if="error" class="alert error" role="alert">{{ error }}</p>
    <template v-if="pending">
      <p>
        待确认{{ pending.body.source_type === 'opening' ? '期初' : '后续' }}入库：{{
          pending.label
        }}，数量 {{ pending.body.quantity }}。
      </p>
      <button class="button" :disabled="saving" @click="submit">
        {{ saving ? '正在登记…' : '重试同一笔登记' }}
      </button>
    </template>
    <template v-else>
      <form class="search-form" @submit.prevent="load(1)">
        <input v-model="search" aria-label="查找物品" placeholder="名称或编号" maxlength="100" />
        <button class="button secondary small" :disabled="loading">查找物品</button>
      </form>
      <p v-if="loading" role="status">正在读取物品和库位…</p>
      <form v-if="ready" @submit.prevent="submit">
        <div class="form-grid">
          <label>
            入库类型
            <select v-model="form.source_type">
              <option value="opening">期初入库</option>
              <option value="direct">后续入库</option>
            </select>
          </label>
          <label>
            物品
            <select v-model="form.item_id" required>
              <option disabled value="">请选择物品</option>
              <option v-for="item in items" :key="item.id" :value="item.id">
                {{ item.code }} · {{ item.name }}
              </option>
            </select>
          </label>
          <label>
            库位
            <select v-model="form.location_id" required>
              <option disabled value="">请选择库位</option>
              <option v-for="loc in locations" :key="loc.id" :value="loc.id">
                {{ loc.code }} · {{ loc.name }}
              </option>
            </select>
          </label>
          <label>
            {{ form.source_type === 'opening' ? '启用前盘点数量' : '本次新增数量' }}
            {{ selected?.unit }}
            <input
              v-model="form.quantity"
              type="number"
              min="0.01"
              max="99999999.99"
              step="0.01"
              required
            />
          </label>
        </div>
        <div v-if="page > 1 || hasNext" class="pagination">
          <button type="button" :disabled="page === 1" @click="load(page - 1)">上一页物品</button>
          <span>第 {{ page }} 页</span>
          <button type="button" :disabled="!hasNext" @click="load(page + 1)">下一页物品</button>
        </div>
        <p v-if="form.source_type === 'opening' && selected" class="page-note">
          旧台账参考：{{ selected.quantity }} {{ selected.unit }}，{{
            selected.location || '位置未登记'
          }}。请填写本库位实际盘点数量。
        </p>
        <p v-if="!items.length">没有匹配物品。可在库存查询页新增物品档案。</p>
        <p v-if="!locations.length">暂无启用的库位，请管理员先在管理后台添加库位。</p>
        <div class="form-actions">
          <button class="button" :disabled="saving || !items.length || !locations.length">
            确认入库
          </button>
        </div>
      </form>
    </template>
  </section>
</template>
