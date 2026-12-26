/** 业务字典与精简映射：减少大字段、把状态码翻译成中文，控制模型上下文体积。 */

export const ORDER_DISPATCH_STATUS = { 0: '待调度', 1: '部分调度', 2: '完全调度' };
export const SHIPMENT_STATUS = { 20: '待提货', 30: '运输中', 40: '已签收' };
export const POD_AUDIT_STATUS = { 0: '待审核', 1: '审核通过', 2: '审核驳回' };
export const TRANSPORT_TYPE = { 1: '整车', 2: '零担', 3: '拼车' };
export const SOURCE_TYPE = { 0: '手工录入', 1: '客户下单', 2: '接口接入' };

export function textOf(map, value) {
  if (value === null || value === undefined || value === '') return '';
  return map[String(value)] || String(value);
}

function joinAddress(...parts) {
  return parts.filter(Boolean).join('');
}

function numberOrNull(value) {
  if (value === null || value === undefined || value === '') return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : value;
}

export function orderBrief(order = {}) {
  return {
    orderId: order.orderId,
    orderNo: order.orderNo,
    customerName: order.customerName,
    contactPerson: order.contactPerson,
    contactPhone: order.contactPhone,
    status: order.dispatchStatus,
    statusText: textOf(ORDER_DISPATCH_STATUS, order.dispatchStatus),
    totalPlanQty: numberOrNull(order.totalPlanQty),
    totalDispatchedQty: numberOrNull(order.totalDispatchedQty),
    distanceKm: numberOrNull(order.distanceKm),
    shipAddress: joinAddress(order.shipProvince, order.shipCity, order.shipDistrict, order.shipAddress),
    recvAddress: joinAddress(order.recvProvince, order.recvCity, order.recvDistrict, order.recvAddress),
    createTime: order.createTime,
  };
}

export function detailBrief(detail = {}) {
  const plan = Number(detail.planQty || 0);
  const dispatched = Number(detail.dispatchedQty || 0);
  const remain = detail.remainQty !== undefined && detail.remainQty !== null ? Number(detail.remainQty) : plan - dispatched;
  return {
    orderDetailId: detail.detailId,
    orderId: detail.orderId,
    goodsName: detail.goodsName,
    materialCode: detail.materialCode,
    packageType: detail.packageType,
    unit: detail.unit,
    planQty: numberOrNull(detail.planQty),
    dispatchedQty: numberOrNull(detail.dispatchedQty),
    remainQty: Number.isFinite(remain) ? remain : null,
  };
}

export function orderDetail(order = {}) {
  const details = order.orderDetailList || order.orderDetails || [];
  return { ...orderBrief(order), details: details.map(detailBrief) };
}

export function shipmentBrief(shipment = {}) {
  return {
    shipmentId: shipment.shipmentId,
    shipmentNo: shipment.shipmentNo,
    status: shipment.status,
    statusText: textOf(SHIPMENT_STATUS, shipment.status),
    carrierId: shipment.carrierId,
    carrierName: shipment.carrierName,
    transportType: shipment.transportType,
    transportTypeText: textOf(TRANSPORT_TYPE, shipment.transportType),
    driverId: shipment.driverId,
    driverName: shipment.driverName,
    driverPhone: shipment.driverPhone,
    plateNo: shipment.plateNo,
    planShipQty: numberOrNull(shipment.planShipQty),
    planTotalWeight: numberOrNull(shipment.planTotalWeight),
    signQty: numberOrNull(shipment.signQty),
    shipTime: shipment.shipTime,
    signTime: shipment.signTime,
    auditStatus: shipment.auditStatus,
    createTime: shipment.createTime,
  };
}

export function shipmentDetail(payload = {}) {
  // 后端详情接口返回 { shipment, carrierName, loadList, pod } 的聚合结构
  const shipment = payload.shipment || payload;
  const loads = (payload.loadList || shipment.loadList || []).map((load) => ({
    loadId: load.loadId,
    orderId: load.orderId,
    orderNo: load.orderNo,
    orderDetailId: load.orderDetailId,
    goodsName: load.goodsName,
    loadQty: numberOrNull(load.loadQty),
    unit: load.unit,
  }));
  return {
    ...shipmentBrief(shipment),
    loads,
    ...(payload.pod ? { pod: podBrief(payload.pod) } : {}),
  };
}

export function podBrief(pod = {}) {
  return {
    podId: pod.podId,
    shipmentId: pod.shipmentId,
    shipmentNo: pod.shipmentNo,
    customerName: pod.customerName,
    carrierName: pod.carrierName,
    driverName: pod.driverName,
    plateNo: pod.plateNo,
    signQty: numberOrNull(pod.signQty),
    companyPodNo: pod.companyPodNo,
    submitTime: pod.submitTime,
    status: pod.auditStatus,
    statusText: textOf(POD_AUDIT_STATUS, pod.auditStatus),
    auditRemark: pod.auditRemark,
    auditBy: pod.auditBy,
    auditTime: pod.auditTime,
    hasSignPhoto: Boolean(pod.signPhoto),
    hasReweightPhoto: Boolean(pod.reweightPhoto),
    signPhoto: pod.signPhoto,
    reweightPhoto: pod.reweightPhoto,
  };
}

export function carrierBrief(carrier = {}) {
  return {
    carrierId: carrier.carrierId,
    carrierName: carrier.carrierName,
    carrierCode: carrier.carrierCode,
    contactPerson: carrier.contactPerson,
    contactPhone: carrier.contactPhone,
    status: carrier.status,
    driverCount: carrier.driverCount,
    vehicleCount: carrier.vehicleCount,
    settleType: carrier.settleType,
  };
}

export function driverBrief(driver = {}) {
  return {
    driverId: driver.driverId,
    carrierId: driver.carrierId,
    carrierName: driver.carrierName,
    driverName: driver.driverName,
    phone: driver.phone,
    licenseNo: driver.licenseNo,
    licenseType: driver.licenseType,
    licenseExpire: driver.licenseExpire,
    defaultVehicleId: driver.defaultVehicleId,
    defaultPlateNo: driver.defaultPlateNo,
    status: driver.status,
  };
}

export function vehicleBrief(vehicle = {}) {
  return {
    vehicleId: vehicle.vehicleId,
    carrierId: vehicle.carrierId,
    carrierName: vehicle.carrierName,
    plateNo: vehicle.plateNo,
    plateType: vehicle.plateType,
    vehicleType: vehicle.vehicleType,
    loadTon: numberOrNull(vehicle.loadTon),
    lengthM: numberOrNull(vehicle.lengthM),
    insuranceExpire: vehicle.insuranceExpire,
    status: vehicle.status,
  };
}

export const DICTIONARY = {
  orderStatus: ORDER_DISPATCH_STATUS,
  shipmentStatus: SHIPMENT_STATUS,
  podAuditStatus: POD_AUDIT_STATUS,
  transportType: TRANSPORT_TYPE,
  sourceType: SOURCE_TYPE,
};
