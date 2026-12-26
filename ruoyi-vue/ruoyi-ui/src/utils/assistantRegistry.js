/**
 * AI 填报助手 —— 页面表单注册中心
 *
 * 页面通过 assistantFillMixin 注册自己的表单描述，助手组件据此判断
 * “当前是否有可用表单”“表单是否已打开”“如何写入并高亮”。
 * 只做登记与查询，不含任何网络或业务逻辑。
 */

const forms = {}

function normalize(descriptor) {
  return Object.assign(
    {
      formKey: '',
      title: '',
      routePath: '',
      open: () => {},
      isOpen: () => false,
      getValues: () => ({}),
      setValues: () => {},
      setRevision: () => ({ applied: [] }),
      highlight: () => {}
    },
    descriptor || {}
  )
}

export function registerForm(descriptor) {
  const item = normalize(descriptor)
  if (!item.formKey) {
    return
  }
  forms[item.formKey] = item
}

export function unregisterForm(formKey) {
  if (formKey && forms[formKey]) {
    delete forms[formKey]
  }
}

export function getForm(formKey) {
  return (formKey && forms[formKey]) || null
}

/** 当前已经打开的表单（同一时刻最多一个） */
export function getOpenForm() {
  return Object.keys(forms).map(key => forms[key]).find(item => item.isOpen()) || null
}

export function listForms() {
  return Object.keys(forms).map(key => forms[key])
}

export default { registerForm, unregisterForm, getForm, getOpenForm, listForms }
