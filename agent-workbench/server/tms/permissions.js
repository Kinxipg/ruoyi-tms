/**
 * Agent 工作台权限模型：
 * - tms:agent:use 是工作台入口权限（菜单权限点，位于 sys_menu 2091）；
 * - 每个业务工具还要匹配它实际调用的 RuoYi 按钮权限，拥有哪些权限才向模型暴露哪些工具。
 */
export const WORKBENCH_USE_PERMISSION = 'tms:agent:use';

export const TMS_TOOL_PERMISSIONS = Object.freeze({
  tms_overview: ['tms:order:list', 'tms:shipment:list', 'tms:pod:list', 'tms:carrier:list', 'tms:driver:list', 'tms:vehicle:list'],

  order_list: ['tms:order:list'],
  order_get: ['tms:order:query'],
  dispatchable_orders: ['tms:order:list', 'tms:order:query'],
  shipment_list: ['tms:shipment:list'],
  shipment_get: ['tms:shipment:query'],
  shipment_timeline: ['tms:shipment:query'],
  pod_list: ['tms:pod:list'],
  pod_get: ['tms:pod:query'],
  carrier_list: ['tms:carrier:list'],
  driver_list: ['tms:driver:list'],
  vehicle_list: ['tms:vehicle:list'],

  order_create: ['tms:order:add'],
  order_update: ['tms:order:edit'],
  order_update_details: ['tms:order:edit'],
  order_delete: ['tms:order:remove'],
  order_parse_address: ['tms:order:add'],
  order_calculate_distance: ['tms:order:add'],
  shipment_create: ['tms:shipment:add', 'tms:order:list', 'tms:shipment:query'],
  batch_dispatch: ['tms:shipment:add', 'tms:order:list', 'tms:order:query'],
  shipment_update: ['tms:shipment:edit'],
  shipment_delete: ['tms:shipment:remove'],
  shipment_accept: ['tms:shipment:edit'],
  shipment_assign: ['tms:shipment:edit'],
  shipment_pickup: ['tms:shipment:edit'],
  pod_submit: ['tms:shipment:edit'],
  pod_audit: ['tms:pod:audit'],
  pod_batch_audit: ['tms:pod:audit'],
  ops_daily_report: ['tms:order:list', 'tms:shipment:list', 'tms:pod:list'],

  carrier_get: ['tms:carrier:query'],
  carrier_create: ['tms:carrier:add'],
  carrier_update: ['tms:carrier:edit'],
  carrier_delete: ['tms:carrier:remove'],
  driver_get: ['tms:driver:query'],
  driver_create: ['tms:driver:add'],
  driver_update: ['tms:driver:edit'],
  driver_delete: ['tms:driver:remove'],
  vehicle_get: ['tms:vehicle:query'],
  vehicle_create: ['tms:vehicle:add'],
  vehicle_update: ['tms:vehicle:edit'],
  vehicle_delete: ['tms:vehicle:remove'],
});

export function hasRequiredPermissions(granted, required) {
  const list = Array.isArray(granted) ? granted : [];
  if (list.includes('*:*:*')) return true;
  return (required || []).every((permission) => list.includes(permission));
}
