// 仅注册模板使用的组件，保留服务式消息框与全局中文语言包。
import {
  ElButton, ElCard, ElDatePicker, ElDescriptions, ElDescriptionsItem,
  ElDialog, ElDropdown, ElDropdownItem, ElDropdownMenu, ElEmpty,
  ElForm, ElFormItem, ElIcon, ElInput, ElInputNumber,
  ElOption, ElPageHeader, ElPagination, ElPopconfirm, ElPopover,
  ElProgress, ElRadio, ElRadioGroup, ElSelect, ElSwitch,
  ElTable, ElTableColumn, ElTag, ElTimeline, ElTimelineItem,
  ElTooltip, ElUpload,
  ElLoading, provideGlobalConfig,
} from 'element-plus'
import zhCn from 'element-plus/dist/locale/zh-cn.mjs'
import 'element-plus/es/components/base/style/css'
import 'element-plus/es/components/loading/style/css'
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import 'element-plus/es/components/button/style/css'
import 'element-plus/es/components/card/style/css'
import 'element-plus/es/components/date-picker/style/css'
import 'element-plus/es/components/descriptions/style/css'
import 'element-plus/es/components/dialog/style/css'
import 'element-plus/es/components/dropdown/style/css'
import 'element-plus/es/components/dropdown-menu/style/css'
import 'element-plus/es/components/dropdown-item/style/css'
import 'element-plus/es/components/empty/style/css'
import 'element-plus/es/components/form/style/css'
import 'element-plus/es/components/form-item/style/css'
import 'element-plus/es/components/icon/style/css'
import 'element-plus/es/components/input/style/css'
import 'element-plus/es/components/input-number/style/css'
import 'element-plus/es/components/page-header/style/css'
import 'element-plus/es/components/pagination/style/css'
import 'element-plus/es/components/popconfirm/style/css'
import 'element-plus/es/components/popover/style/css'
import 'element-plus/es/components/progress/style/css'
import 'element-plus/es/components/radio/style/css'
import 'element-plus/es/components/radio-group/style/css'
import 'element-plus/es/components/select/style/css'
import 'element-plus/es/components/switch/style/css'
import 'element-plus/es/components/table/style/css'
import 'element-plus/es/components/table-column/style/css'
import 'element-plus/es/components/tag/style/css'
import 'element-plus/es/components/timeline/style/css'
import 'element-plus/es/components/timeline-item/style/css'
import 'element-plus/es/components/tooltip/style/css'
import 'element-plus/es/components/upload/style/css'

export function installUi(app) {
  provideGlobalConfig({ locale: zhCn }, app, true)
  app.use(ElLoading)
  const components = [
    ElButton, ElCard, ElDatePicker, ElDescriptions, ElDescriptionsItem,
    ElDialog, ElDropdown, ElDropdownItem, ElDropdownMenu, ElEmpty,
    ElForm, ElFormItem, ElIcon, ElInput, ElInputNumber,
    ElOption, ElPageHeader, ElPagination, ElPopconfirm, ElPopover,
    ElProgress, ElRadio, ElRadioGroup, ElSelect, ElSwitch,
    ElTable, ElTableColumn, ElTag, ElTimeline, ElTimelineItem,
    ElTooltip, ElUpload,
  ]
  for (const component of components) app.component(component.name, component)
}
